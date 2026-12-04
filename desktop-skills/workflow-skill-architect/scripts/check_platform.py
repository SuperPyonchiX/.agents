#!/usr/bin/env python3
"""作ったスキルが、載せ先（claude.ai / Microsoft 365 Copilot）の制約に収まるかを検査する（デスクトップ版だけにある）。

validate_skill.py は Agent Skills の仕様と構造を見る。こちらは載せ先ごとの上限と、M365 の
サンドボックスで動かないスクリプトの書き方を見る。値の出典は references/platform-constraints.md。

使い方:
    python check_platform.py <スキルディレクトリ> --target claude-ai|m365|both

検査項目:
  共通
    ERROR NAME      name が 1〜64 字の小文字英数とハイフンでない（連続・先頭・末尾のハイフンも不可）
  claude-ai
    ERROR DESC      description が 200 字を超える
  m365
    ERROR DESC      description が 1,024 字を超える
    ERROR BODY      SKILL.md の本文（frontmatter を除く）が 20,000 字以上
    ERROR DEPTH     フォルダの階層が 3 を超える（SKILL.md のある場所を 0 と数える）
    ERROR FILES     ファイルが 350 個を超える
    ERROR SIZE      1 ファイルが 25MB を超える、または合計が 50MB を超える
    WARN  EXT       受け付けない拡張子のファイルがある（LICENSE・NOTICE は zip 化のときに .txt を付けるので除く）
    WARN  IMPORT    Python スクリプトが、標準ライブラリにも M365 の preinstalled 一覧にも無いパッケージを import している
    WARN  NETWORK   スクリプトが通信やインストールをしている形跡がある（requests、urllib の request、pip や npm でのインストールなど）

終了コード: 0 = ERROR なし（WARN のみも 0）/ 1 = ERROR あり / 2 = 引数の誤り・SKILL.md が無い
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
CLAUDE_AI_DESC_MAX = 200
M365_DESC_MAX = 1024
M365_BODY_MAX = 20000
M365_DEPTH_MAX = 3
M365_FILES_MAX = 350
M365_FILE_BYTES_MAX = 25 * 1024 * 1024
M365_TOTAL_BYTES_MAX = 50 * 1024 * 1024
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


def check(skill_dir, target):
    errors, warns = [], []
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    name, desc = fm.get("name", ""), fm.get("description", "")

    if not NAME.match(name) or len(name) > 64:
        errors.append(("NAME", f"name「{name}」は 1〜64 字の小文字英数とハイフンにする"))
    if target in ("claude-ai", "both") and len(desc) > CLAUDE_AI_DESC_MAX:
        errors.append(("DESC", f"description が {len(desc)} 字。claude.ai の上限は {CLAUDE_AI_DESC_MAX} 字"))
    if target in ("m365", "both"):
        if len(desc) > M365_DESC_MAX:
            errors.append(("DESC", f"description が {len(desc)} 字。M365 の上限は {M365_DESC_MAX} 字"))
        if len(body) >= M365_BODY_MAX:
            errors.append(("BODY", f"本文が {len(body)} 字。M365 は {M365_BODY_MAX} 字未満。references/ へ分ける"))
        files = list(files_of(skill_dir))
        if len(files) > M365_FILES_MAX:
            errors.append(("FILES", f"ファイルが {len(files)} 個。上限は {M365_FILES_MAX} 個"))
        total = 0
        std, local = stdlib_names(), local_modules(skill_dir)
        for p, rel in files:
            size = p.stat().st_size
            total += size
            if size > M365_FILE_BYTES_MAX:
                errors.append(("SIZE", f"{rel.as_posix()} が {size // 1024 // 1024}MB。1 ファイル 25MB まで"))
            if len(rel.parts) - 1 > M365_DEPTH_MAX:
                errors.append(("DEPTH", f"{rel.as_posix()} の階層が {len(rel.parts) - 1}。上限は {M365_DEPTH_MAX}"))
            if rel.name not in RENAMED_ON_PACK and rel.suffix.lower() not in M365_EXT:
                warns.append(("EXT", f"{rel.as_posix()} は M365 が受け付ける拡張子にない（.md か .txt などに変える）"))
            if p.suffix == ".py":
                for mod in sorted(imports_of(p) - std - local - M365_PY_PACKAGES):
                    warns.append(("IMPORT", f"{rel.as_posix()} が {mod} を import している。M365 には無く、入れられない"))
            if p.suffix in (".py", ".js", ".cjs", ".mjs", ".ts", ".sh", ".bash", ".md"):
                try:
                    src = p.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    continue
                if p.suffix != ".md" or rel.as_posix() == "SKILL.md":
                    m = NETWORK.search(src)
                    if m:
                        warns.append(("NETWORK", f"{rel.as_posix()} に「{m.group(0).strip()}」がある。M365 は実行時に通信できない"))
        if total > M365_TOTAL_BYTES_MAX:
            errors.append(("SIZE", f"合計 {total // 1024 // 1024}MB。zip は 50MB まで"))
    return errors, warns


def main(argv=None):
    ap = argparse.ArgumentParser(description="載せ先（claude.ai / M365 Copilot）の制約を検査する")
    ap.add_argument("skill_dir", type=Path)
    ap.add_argument("--target", choices=("claude-ai", "m365", "both"), required=True)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if not (a.skill_dir / "SKILL.md").is_file():
        print(f"ERROR  {a.skill_dir}: SKILL.md が無い")
        return 2
    errors, warns = check(a.skill_dir, a.target)
    for code, msg in errors:
        print(f"ERROR  {code:8} {msg}")
    for code, msg in warns:
        print(f"WARN   {code:8} {msg}")
    print(f"載せ先 {a.target}: ERROR {len(errors)} 件 / WARN {len(warns)} 件")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
