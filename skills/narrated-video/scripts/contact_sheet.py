#!/usr/bin/env python3
"""静止画のフォルダから、ファイル名つきの一覧画像（コンタクトシート）を1枚作る。

使い方: python contact_sheet.py <静止画フォルダ> <出力.png> [--cols 3]
  フォルダ内の f*.png（stills.mjs の出力。名前はコマ番号）を順に並べる。各コマは半分の大きさにする
終了コード: 0 = 作った / 1 = 静止画が無い / 2 = 引数の誤り・Pillow が無い
依存: Pillow（pip install pillow）
"""
import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:
    print("Pillow が要る: pip install pillow", file=sys.stderr)
    sys.exit(2)

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("src")
ap.add_argument("out")
ap.add_argument("--cols", type=int, default=3)
a = ap.parse_args()
src = Path(a.src)
if not src.is_dir():
    print(f"フォルダが無い: {src}", file=sys.stderr)
    sys.exit(2)
files = sorted(src.glob("f*.png"))
if not files:
    print(f"静止画が無い: {src}", file=sys.stderr)
    sys.exit(1)
ims = [Image.open(f) for f in files]
w2, h2 = ims[0].size[0] // 2, ims[0].size[1] // 2
rows = (len(ims) + a.cols - 1) // a.cols
sheet = Image.new("RGB", (a.cols * w2, rows * (h2 + 24)), "white")
d = ImageDraw.Draw(sheet)
for i, (f, im) in enumerate(zip(files, ims)):
    x, y = (i % a.cols) * w2, (i // a.cols) * (h2 + 24)
    sheet.paste(im.resize((w2, h2)), (x, y + 24))
    d.text((x + 6, y + 4), f.stem, fill="black")
sheet.save(a.out)
print(f"{len(files)} 枚 → {a.out}")
