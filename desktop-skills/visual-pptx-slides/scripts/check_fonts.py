#!/usr/bin/env python3
"""画像で確かめる前に、theme のフォントがこの環境で描けるかを調べる（デスクトップ版だけにある）。

claude.ai や Microsoft 365 Copilot のサンドボックスは Linux で、theme のフォント
（BIZ UDPGothic / BIZ UDGothic）はまず入っていない。render.py は fontconfig の別名で
近い和文フォントに差し替えて描くが、和文フォントが1つも無いと文字が豆腐（□）になり、
画像での目視が意味をなさない。どちらの状態かを先に決めておく。

使い方:
    python check_fonts.py [--theme <theme.json>] [--json <出力.json>]

標準出力の1行目は「fonts: exact」「fonts: substitute」「fonts: none」のどれか。

終了コード:
    0  exact       theme のフォントがそのまま入っている。画像の文字幅は PowerPoint とほぼ同じ
    1  substitute  theme のフォントは無いが和文フォントがある。画像は描けるが文字幅がずれる
    2  none        和文フォントが無く同梱フォントも使えない、または fc-list / fc-match が無くて調べられない。
                   画像での文字の確認はできない（配置と色だけ見る）

和文フォントが1つも無いときは、ja_font.py で同梱の Noto Sans JP（assets/fonts/。SIL OFL 1.1）を
~/.local/share/fonts/ に入れてから判定する。入れられれば substitute になる。

依存は標準ライブラリのみ。fontconfig（fc-list・fc-match）を使う。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ja_font  # noqa: E402

DEFAULT_THEME = os.path.join(HERE, "..", "assets", "themes", "navy.json")

# render.py の FONT_ALIASES と同じ候補。差し替え先として使われる順
SUBSTITUTES = ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "IPAPGothic"]


def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def theme_fonts(theme_path):
    with open(theme_path, encoding="utf-8") as f:
        theme = json.load(f)
    fonts = [theme.get("font"), theme.get("mono_font")]
    return [f for f in fonts if f]


def installed_families():
    """入っているフォントのファミリー名（別名を含む）の集合。"""
    out = _run(["fc-list", ":", "family"])
    if out is None:
        return None
    names = set()
    for line in out.splitlines():
        for name in line.split(","):
            if name.strip():
                names.add(name.strip())
    return names


def japanese_families():
    out = _run(["fc-list", ":lang=ja", "family"])
    if out is None:
        return None
    return sorted({line.split(",")[0].strip() for line in out.splitlines() if line.strip()})


def main(argv=None):
    ap = argparse.ArgumentParser(description="theme のフォントがこの環境で描けるかを調べる")
    ap.add_argument("--theme", default=DEFAULT_THEME, help="theme の JSON（既定: assets/themes/navy.json）")
    ap.add_argument("--json", help="結果を JSON で書き出す先")
    args = ap.parse_args(argv)

    if not (shutil.which("fc-list") and shutil.which("fc-match")):
        status, detail = "none", "fc-list / fc-match が無く、フォントを調べられない"
        families, ja = None, None
        wanted = []
    else:
        try:
            wanted = theme_fonts(args.theme)
        except (OSError, ValueError) as e:
            print(f"ERROR  theme を読めない: {e}", file=sys.stderr)
            return 2
        # 和文フォントが1つも無ければ、同梱の Noto Sans JP を ~/.local/share/fonts/ に入れる（substitute になる）
        bundled = ja_font.ensure()
        if bundled["status"] == "bundled":
            print("INFO: " + bundled["detail"], file=sys.stderr)
        families = installed_families() or set()
        ja = japanese_families() or []
        missing = [f for f in wanted if f not in families]
        if not missing:
            status, detail = "exact", "theme のフォントがすべて入っている"
        elif ja:
            subs = [s for s in SUBSTITUTES if s in families]
            used = subs[0] if subs else ja[0]
            status = "substitute"
            detail = (f"{', '.join(missing)} が無い。和文は {used} で描かれる"
                      "（文字幅が PowerPoint とずれる）")
        else:
            status, detail = "none", "和文フォントが1つも無い。画像の和文は豆腐（□）になる"

    print(f"fonts: {status}")
    print(detail)
    if ja:
        print("和文フォント: " + ", ".join(ja[:8]) + (" ほか" if len(ja) > 8 else ""))

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"status": status, "detail": detail, "theme_fonts": wanted,
                       "japanese_fonts": ja or []}, f, ensure_ascii=False, indent=1)

    return {"exact": 0, "substitute": 1, "none": 2}[status]


if __name__ == "__main__":
    sys.exit(main())
