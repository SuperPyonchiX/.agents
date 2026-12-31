#!/usr/bin/env python3
"""作ったスキルが、載せ先（claude.ai / Microsoft 365 Copilot / Gemini アプリ / ChatGPT）の制約に収まるかを検査する（デスクトップ版だけにある）。

validate_skill.py は Agent Skills の仕様と構造を見る。こちらは載せ先ごとの上限と、通信できない
サンドボックスで動かないスクリプトの書き方を見る。値の出典は references/platform-constraints.md。

使い方:
    python check_platform.py <スキルディレクトリ> --target <載せ先> [<載せ先> ...]
    載せ先は claude-ai / m365 / gemini / chatgpt。both は claude-ai と m365、all は4つすべて

検査項目（上限は LIMITS）:
    ERROR NAME      name が 1〜64 字の小文字英数とハイフンでない（連続・先頭・末尾のハイフンも不可）
    ERROR DESC      description が長い
    ERROR BODY      SKILL.md の本文（frontmatter を除く）が長い
    ERROR DEPTH     フォルダの階層が深い（SKILL.md のある場所を 0 と数える）
    ERROR FILES     ファイルが多い
    ERROR SIZE      1 ファイルか合計が大きい
    ERROR EXT       gemini が受け付けない拡張子（.ts・.sql・.zip など）
    WARN  EXT       m365 が受け付けない拡張子（LICENSE・NOTICE は zip 化のときに .txt を付けるので除く）。
                    gemini の .cjs・.mjs は受け付けないので zip に入らない
    WARN  IMPORT    Python スクリプトが、標準ライブラリにも m365 の preinstalled 一覧にも無いパッケージを import している
    WARN  NETWORK   実行時に通信できない載せ先（m365・gemini・chatgpt）で、スクリプトが通信やインストールをしている形跡がある
                    （requests、urllib の request、pip や npm でのインストールなど）

終了コード: 0 = ERROR なし（WARN のみも 0）/ 1 = ERROR あり / 2 = 引数の誤り・SKILL.md が無いか読めない
依存は標準ライブラリのみ。
"""
import argparse
import ast
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TARGETS = ("claude-ai", "m365", "gemini", "chatgpt")
GROUPS = {"both": ("claude-ai", "m365"), "all": TARGETS}
LIMITS = {
    "claude-ai": {"desc": 200},
    "m365": {"desc": 1024, "body": 20000, "depth": 3, "files": 350, "file_mb": 25, "total_mb": 50},
    "gemini": {"desc": 1024, "files": 100, "total_mb": 100},
    "chatgpt": {"files": 500, "file_mb": 25, "total_mb": 50},
}
OFFLINE = ("m365", "gemini", "chatgpt")  # スクリプトの実行時に通信できない
GEMINI_REJECTED = {
    ".cs", ".kt", ".kts", ".php", ".r", ".rb", ".scala", ".swift", ".ts", ".jsx", ".tsx", ".sql",
    ".doc", ".xls", ".ppt", ".raw", ".zip", ".tar", ".7z", ".rar", ".gz", ".tgz", ".skill",
}
GEMINI_LEFT_OUT = {".cjs", ".mjs"}  # pack_desktop_skill.py が入れない（形式で弾かれる）
M365_EXT = {
    ".json", ".xml", ".yaml", ".yml", ".ini", ".config", ".utf8",
    ".docx", ".doc", ".docm", ".pdf", ".txt", ".rtf", ".md",
    ".ppt", ".pptx", ".ppsm", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv",
    ".html", ".htm", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".log",
    ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash",
}
RENAMED_ON_PACK = {"LICENSE", "NOTICE", "COPYING"}
# M365 のサンドボックスに入っている Python パッケージ（import 名）。Microsoft Learn の一覧（2026-11）から
M365_PY_PACKAGES = {
    "docx", "pptx", "openpyxl", "xlsxwriter", "pypdf", "fitz", "pymupdf", "pdfplumber", "reportlab",
    "numpy", "pandas", "scipy", "sklearn", "matplotlib", "plotly", "seaborn", "PIL", "pytesseract",
    "ocrmypdf", "playwright", "lxml",
}
# 自分自身のこの定義に引っかからないよう、語を分けて書く
NETWORK = re.compile(r"\b(requests\.(get|post|put|delete|Session)|urllib" r"\.request|url" r"open\(|http" r"\.client|"
                     r"socket\.create_connection|pip" r" install|npm" r" install|np" r"x |cu" r"rl |wg" r"et )")
MB = 1024 * 1024
EXCLUDE = {"__pycache__", ".git", "evals", "local", "feedback.md", ".DS_Store"}


def split_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, text
    fm = {}
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return fm, "\n".join(lines[end + 1:])


def files_of(skill_dir):
    for p in sorted(skill_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(skill_dir)
            if any(part in EXCLUDE for part in rel.parts) or p.suffix == ".pyc":
                continue
            yield p, rel


def stdlib_names():
    names = set(getattr(sys, "stdlib_module_names", ()))
    return names or {"os", "sys", "re", "json", "argparse", "pathlib", "subprocess", "shutil", "math"}


def local_modules(skill_dir):
    """スキルに同梱したモジュール（.py のファイル名と、.py を含むフォルダ名）。"""
    mods = set()
    for p, rel in files_of(skill_dir):
        if p.suffix == ".py":
            mods.add(p.stem)
            mods |= set(rel.parts[:-1])
    return mods


def imports_of(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module.split(".")[0])
    return out


def check(skill_dir, targets):
    errors, warns = [], []
    fm, body = split_frontmatter((skill_dir / "SKILL.md").read_text(encoding="utf-8"))
    name, desc = fm.get("name", ""), fm.get("description", "")
    if not NAME.match(name) or len(name) > 64:
        errors.append(("NAME", f"name「{name}」は 1〜64 字の小文字英数とハイフンにする"))

    files = [(p, rel, p.stat().st_size) for p, rel in files_of(skill_dir)]
    total = sum(size for _, _, size in files)
    for t in targets:
        lim = LIMITS[t]

        def over(key, value, unit=1):
            return key in lim and value > lim[key] * unit

        if over("desc", len(desc)):
            errors.append(("DESC", f"{t}: description が {len(desc)} 字。上限は {lim['desc']} 字"))
        if "body" in lim and len(body) >= lim["body"]:
            errors.append(("BODY", f"{t}: 本文が {len(body)} 字。{lim['body']} 字未満にする。references/ へ分ける"))
        if over("files", len(files)):
            errors.append(("FILES", f"{t}: ファイルが {len(files)} 個。上限は {lim['files']} 個"))
        if over("total_mb", total, MB):
            errors.append(("SIZE", f"{t}: 合計 {total // MB}MB。{lim['total_mb']}MB まで"))
        for p, rel, size in files:
            where, ext = rel.as_posix(), rel.suffix.lower()
            if over("file_mb", size, MB):
                errors.append(("SIZE", f"{t}: {where} が {size // MB}MB。1 ファイル {lim['file_mb']}MB まで"))
            if over("depth", len(rel.parts) - 1):
                errors.append(("DEPTH", f"{t}: {where} の階層が {len(rel.parts) - 1}。上限は {lim['depth']}"))
            if t == "m365" and rel.name not in RENAMED_ON_PACK and ext not in M365_EXT:
                warns.append(("EXT", f"m365: {where} は受け付ける拡張子にない（.md か .txt などに変える）"))
            if t == "gemini" and ext in GEMINI_REJECTED:
                errors.append(("EXT", f"gemini: {where} は受け付けない拡張子（.py・.js・.sh・.md・.txt などに変える）"))
            if t == "gemini" and ext in GEMINI_LEFT_OUT:
                warns.append(("EXT", f"gemini: {where} は弾かれるので zip に入らない（.js にするか、無くても動く手順にする）"))

    if "m365" in targets:
        known = stdlib_names() | local_modules(skill_dir) | M365_PY_PACKAGES
        for p, rel, _ in files:
            for mod in sorted(imports_of(p) - known) if p.suffix == ".py" else []:
                warns.append(("IMPORT", f"m365: {rel.as_posix()} が {mod} を import している。M365 には無く、入れられない"))
    offline = [t for t in targets if t in OFFLINE]
    for p, rel, _ in files if offline else []:
        if p.suffix in (".py", ".js", ".cjs", ".mjs", ".ts", ".sh", ".bash") or rel.as_posix() == "SKILL.md":
            m = NETWORK.search(p.read_text(encoding="utf-8", errors="replace"))
            if m:
                warns.append(("NETWORK", f"{rel.as_posix()} に「{m.group(0).strip()}」がある。{'・'.join(offline)} は実行時に通信できない"))
    return errors, warns


def main(argv=None):
    ap = argparse.ArgumentParser(description="載せ先（claude.ai / M365 Copilot / Gemini / ChatGPT）の制約を検査する")
    ap.add_argument("skill_dir", type=Path)
    ap.add_argument("--target", nargs="+", choices=(*TARGETS, *GROUPS), required=True)
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code
    if not (a.skill_dir / "SKILL.md").is_file():
        print(f"ERROR  {a.skill_dir}: SKILL.md が無い")
        return 2
    chosen = {t for x in a.target for t in GROUPS.get(x, (x,))}
    targets = [t for t in TARGETS if t in chosen]
    try:
        errors, warns = check(a.skill_dir, targets)
    except UnicodeDecodeError as e:
        print(f"ERROR  SKILL.md が UTF-8 で読めない。UTF-8 で保存し直す（{e}）")
        return 2
    for code, msg in errors:
        print(f"ERROR  {code:8} {msg}")
    for code, msg in warns:
        print(f"WARN   {code:8} {msg}")
    print(f"載せ先 {'・'.join(targets)}: ERROR {len(errors)} 件 / WARN {len(warns)} 件")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
