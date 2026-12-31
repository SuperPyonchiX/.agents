#!/usr/bin/env python3
"""作ったスキルを、載せ先（claude.ai / Microsoft 365 Copilot / Gemini アプリ / ChatGPT）にアップロードできる zip にする（デスクトップ版だけにある）。

zip の形は載せ先で違う。
  claude-ai・chatgpt: zip のルート直下に <name>/、その中に SKILL.md（name はフォルダ名と同じにする）
  m365・gemini      : zip のルート直下に SKILL.md（外側のフォルダを入れない）。拡張子の無い LICENSE・NOTICE・COPYING は
                      .txt を付けて入れる（拡張子で受け付けを決めるため。中身は変えない）。gemini には .cjs・.mjs を入れない
evals/・feedback.md・__pycache__・*.pyc・local/ は入れない（使う側には要らない）。

使い方:
    python pack_desktop_skill.py <スキルディレクトリ> --target <載せ先> [<載せ先> ...] [-o 出力ディレクトリ]
    載せ先は claude-ai / m365 / gemini / chatgpt。both は claude-ai と m365、all は4つすべて

出力: <出力ディレクトリ>/<name>-<載せ先>.zip（既定の出力先はカレントディレクトリ。スキルのフォルダの中には出せない）
先に check_platform.py を同じ --target で通しておく。こちらは制約を検査しない。

終了コード: 0 = 作った / 2 = 引数の誤り・SKILL.md が無い・出力先がスキルのフォルダの中・
            name とフォルダ名が違う（claude-ai・chatgpt のとき）
依存は標準ライブラリのみ。
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

EXCLUDE = {"__pycache__", ".git", "evals", "local", "feedback.md", ".DS_Store"}
RENAME_TO_TXT = {"LICENSE", "NOTICE", "COPYING"}
TARGETS = ("claude-ai", "m365", "gemini", "chatgpt")
GROUPS = {"both": ("claude-ai", "m365"), "all": TARGETS}
SKILL_MD_AT_ROOT = ("m365", "gemini")
GEMINI_LEFT_OUT = {".cjs", ".mjs"}


def skill_name(skill_md):
    for line in skill_md.read_text(encoding="utf-8").splitlines()[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"^name:\s*(.+)$", line)
        if m:
            return m.group(1).strip().strip('"').strip("'")
    return None


def files_of(skill_dir):
    for p in sorted(skill_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(skill_dir)
            if any(part in EXCLUDE for part in rel.parts) or p.suffix == ".pyc":
                continue
            yield p, rel


def pack(skill_dir, name, target, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}-{target}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p, rel in files_of(skill_dir):
            if target == "gemini" and rel.suffix.lower() in GEMINI_LEFT_OUT:
                continue
            arc = rel.as_posix()
            if target in SKILL_MD_AT_ROOT:
                if rel.name in RENAME_TO_TXT and not rel.suffix:
                    arc = rel.with_name(rel.name + ".txt").as_posix()
            else:
                arc = f"{name}/{arc}"
            zf.write(p, arc)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="スキルを claude.ai / M365 Copilot / Gemini / ChatGPT 用の zip にする")
    ap.add_argument("skill_dir", type=Path)
    ap.add_argument("--target", nargs="+", choices=(*TARGETS, *GROUPS), required=True)
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("."))
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code
    skill_md = a.skill_dir / "SKILL.md"
    if not skill_md.is_file():
        print(f"ERROR  {a.skill_dir}: SKILL.md が無い")
        return 2
    name = skill_name(skill_md)
    if not name:
        print("ERROR  frontmatter に name が無い")
        return 2
    chosen = {t for x in a.target for t in GROUPS.get(x, (x,))}
    targets = [t for t in TARGETS if t in chosen]
    folder, out = a.skill_dir.resolve(), a.out_dir.resolve()
    if out == folder or folder in out.parents:
        print(f"ERROR  出力先（{out}）がスキルのフォルダの中にある。zip が次の zip に入るので、-o で外を指定する")
        return 2
    if folder.name != name and not set(targets) <= set(SKILL_MD_AT_ROOT):
        print(f"ERROR  claude.ai・ChatGPT は name（{name}）とフォルダ名（{folder.name}）が同じでないと読み込まない。"
              "フォルダ名を name に合わせる")
        return 2
    for t in targets:
        print(f"OK     {t}: {pack(a.skill_dir, name, t, a.out_dir)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
