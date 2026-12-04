#!/usr/bin/env python3
"""作ったスキルを、載せ先（claude.ai / Microsoft 365 Copilot）にアップロードできる zip にする（デスクトップ版だけにある）。

zip の形は載せ先で違う。
  claude-ai: zip のルート直下に <name>/、その中に SKILL.md（name はフォルダ名と同じにする）
  m365     : zip のルート直下に SKILL.md（外側のフォルダを入れない）。拡張子の無い LICENSE・NOTICE・COPYING は
             .txt を付けて入れる（M365 は拡張子で受け付けを決める。中身は変えない）
evals/・feedback.md・__pycache__・*.pyc・local/ は入れない（使う側には要らない）。

使い方:
    python pack_desktop_skill.py <スキルディレクトリ> --target claude-ai|m365|both [-o 出力ディレクトリ]

出力: <出力ディレクトリ>/<name>-claude-ai.zip / <name>-m365.zip（既定の出力先はカレントディレクトリ）
先に check_platform.py を同じ --target で通しておく。こちらは制約を検査しない。

終了コード: 0 = 作った / 2 = 引数の誤り・SKILL.md が無い・name とフォルダ名が違う（claude-ai のとき）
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
            arc = rel.as_posix()
            if target == "m365":
                if rel.name in RENAME_TO_TXT and not rel.suffix:
                    arc = rel.with_name(rel.name + ".txt").as_posix()
            else:
                arc = f"{name}/{arc}"
            zf.write(p, arc)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="スキルを claude.ai / M365 Copilot 用の zip にする")
    ap.add_argument("skill_dir", type=Path)
    ap.add_argument("--target", choices=("claude-ai", "m365", "both"), required=True)
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("."))
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    skill_md = a.skill_dir / "SKILL.md"
    if not skill_md.is_file():
        print(f"ERROR  {a.skill_dir}: SKILL.md が無い")
        return 2
    name = skill_name(skill_md)
    if not name:
        print("ERROR  frontmatter に name が無い")
        return 2
    targets = ["claude-ai", "m365"] if a.target == "both" else [a.target]
    if "claude-ai" in targets and a.skill_dir.resolve().name != name:
        print(f"ERROR  claude.ai は name（{name}）とフォルダ名（{a.skill_dir.resolve().name}）が同じでないと読み込まない。"
              "フォルダ名を name に合わせる")
        return 2
    for t in targets:
        print(f"OK     {t}: {pack(a.skill_dir, name, t, a.out_dir)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
