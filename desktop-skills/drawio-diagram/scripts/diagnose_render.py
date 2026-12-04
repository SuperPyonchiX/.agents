#!/usr/bin/env python3
"""確認用 PNG の文字が出ないときの切り分け（デスクトップ版だけにある）。

この環境で使える描画手段（Pillow・rsvg-convert・inkscape・magick・convert・LibreOffice）ごとに、
日本語と英数字の小さな SVG を PNG にし、文字の部分に画素が描かれたか（インクの割合）を数えて
1行ずつ出す。和文フォントの状況（fc-list・fc-match・同梱フォント）と Python・OS も出す。
出力をそのままユーザーに見せる。直しの判断材料にするので、要約しない。

使い方:
    python diagnose_render.py [--keep <dir>]

  --keep  手段ごとの PNG と SVG を <dir> に残す（目で見るとき）

終了コード: 0 = どれか1つの手段で日本語が描けた / 1 = どの手段でも日本語が描けなかった
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ja_font  # noqa: E402
import raster  # noqa: E402
from render_preview import FONT, text_width, to_png  # noqa: E402

SAMPLES = [("設計レビュー開始", 14), ("ABC review 123", 14)]


def sample_svg(font_family):
    body = []
    for i, (s, size) in enumerate(SAMPLES):
        body.append(f'<text x="20" y="{40 + i * 40}" font-family="{font_family}" font-size="{size}" '
                    f'fill="#000000" text-anchor="start">{s}</text>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="260" height="110" viewBox="0 0 260 110">'
            '<rect x="0" y="0" width="260" height="110" fill="#ffffff"/>' + "".join(body) + "</svg>")


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
        return (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"（実行できない: {e}）"


def single(svg_path, png_path, name):
    """to_png の中の1手段だけを試す。"""
    exe = shutil.which(name)
    if not exe:
        return "なし"
    cmds = {
        "rsvg-convert": [exe, "-z", "2", "-o", png_path, svg_path],
        "inkscape": [exe, svg_path, "--export-type=png", f"--export-filename={png_path}", "--export-dpi=192"],
        "magick": [exe, "-density", "192", svg_path, png_path],
        "convert": [exe, "-density", "192", svg_path, png_path],
    }
    try:
        r = subprocess.run(cmds[name], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"失敗: {e}"
    if r.returncode != 0 or not os.path.exists(png_path):
        return "失敗: " + r.stderr.decode("utf-8", "replace").strip()[:200]
    return None


def ink_line(svg, png_path):
    """(表示する1行, 日本語の行が描けたか)。"""
    try:
        res = raster.text_ink(svg, png_path, text_width)
    except Exception as e:  # noqa: BLE001
        return f"PNG を読めない: {e}", False
    line = " / ".join(f"「{s}」インク {r:.1%}{'（描かれていない）' if r < raster.INK_MIN_RATIO else ''}"
                      for s, r in res)
    ja_ok = any(s == SAMPLES[0][0] and r >= raster.INK_MIN_RATIO for s, r in res)
    return line, ja_ok


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="確認用 PNG の文字が出ないときの切り分け")
    ap.add_argument("--keep")
    a = ap.parse_args()
    out = a.keep or tempfile.mkdtemp(prefix="diag-render-")
    os.makedirs(out, exist_ok=True)

    print("== 環境")
    print(f"Python {sys.version.split()[0]} / {platform.platform()} / HOME={os.path.expanduser('~')}"
          f" / FONTCONFIG_FILE={os.environ.get('FONTCONFIG_FILE', '')}")
    print(f"Pillow: {'あり' if raster.pillow_available() else 'なし'}")
    for name in ("fc-list", "fc-match", "rsvg-convert", "inkscape", "magick", "convert", "soffice", "libreoffice"):
        print(f"{name}: {shutil.which(name) or 'なし'}")
    print("== フォント（変更前）")
    print("fc-list :lang=ja → " + (run(["fc-list", ":lang=ja", "family"]).replace("\n", " | ")[:400]
                                   if shutil.which("fc-list") else "fc-list なし"))
    if shutil.which("fc-match"):
        for fam in ("BIZ UDPGothic", "sans-serif", ":lang=ja"):
            print(f"fc-match {fam} → " + run(["fc-match", fam]))
    print("ja_font.ensure() → " + str(ja_font.ensure("設計")))
    print("ja_font.font_file() → " + str(ja_font.font_file()))

    print("== 描画手段ごとの結果（設計レビュー開始 / ABC review 123）")
    ok_ja = False
    for fam_label, fam in (("スキルの指定", FONT), ("sans-serif だけ", "sans-serif")):
        svg = sample_svg(fam)
        svg_path = os.path.join(out, f"sample-{len(fam)}.svg")
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg)
        methods = ["pillow", "rsvg-convert", "inkscape", "magick", "convert", "render_preview の既定(to_png)"]
        for m in methods:
            png = os.path.join(out, f"{m.split('(')[0].replace(' ', '_')}-{len(fam)}.png")
            if m == "pillow":
                ffile = ja_font.font_file()
                if not raster.pillow_available() or not ffile:
                    print(f"[{fam_label}] pillow: 使えない（Pillow {'あり' if raster.pillow_available() else 'なし'}"
                          f"、フォント {ffile}）")
                    continue
                try:
                    raster.draw_png(svg, png, 2, ffile)
                except Exception as e:  # noqa: BLE001
                    print(f"[{fam_label}] pillow: 失敗: {e}")
                    continue
            elif m.startswith("render_preview"):
                used = to_png(svg_path, png, 2)
                if not used:
                    print(f"[{fam_label}] {m}: 変換できる道具が無い")
                    continue
                m = f"{m} → {used}"
            else:
                err = single(svg_path, png, m)
                if err:
                    print(f"[{fam_label}] {m}: {err}")
                    continue
            line, ja_ok = ink_line(svg, png)
            ok_ja = ok_ja or ja_ok
            print(f"[{fam_label}] {m}: {line}")
    print(f"== 画像の置き場: {out}")
    return 0 if ok_ja else 1


if __name__ == "__main__":
    sys.exit(main())
