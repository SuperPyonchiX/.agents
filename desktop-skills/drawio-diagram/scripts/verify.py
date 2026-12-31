#!/usr/bin/env python3
"""D2 の機械検査（構造検査 → 確認用の SVG → 配置検査 → 確認用の PNG）を1回の実行で通す。

CLI 版の verify.py と同じ流れで、書き出しだけ draw.io の代わりに render_preview.py を使う。
構造検査に ERROR があっても、XML として読めれば配置検査まで続けて、直す点を1度に全部出す。
PNG は、全部の検査に ERROR が無いときだけ描く（ERROR が残る図を見た目で合格にしないため）。

使い方:
  python verify.py <file.drawio> [--spec <file.spec.json>] [--base <直す前.drawio>] [--scale 2]

  --spec      spec 経由の図で、要件（箱・置き場所・線・並び順）とも照合する
  --base      既にある図を直したとき。直す前からある指摘は「直す前から:」と付けて合否から外し、
              足した・変えた・消した部品を出す。直す前の図で箱を載せていた四角は、container でなくても枠とみなす
  --scale     PNG の拡大率（既定 2）

出力: 各検査の ERROR・WARN・INFO と、合格なら描いた PNG のパス（<名前>-<ページ番号>.png）
終了コード: 0 = ERROR なし（WARN はあってよい。--base を付けたら、直す前からある ERROR もあってよい）。PNG を描いた /
          1 = ERROR あり。PNG は描いていない /
          2 = 引数の誤り・ファイルが読めない・SVG と座標を対応づけられない /
          3 = 検査は合格だが、PNG の文字が描けていない（NO_TEXT。文字は目視できない） /
          4 = 検査は合格だが、PNG に変換できる道具が無い（目視はできない）
依存: 標準ライブラリのみ（PNG は render_preview.py が Pillow か外部の変換器で描く）
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

from check_drawio import encloses, load_models
from check_layout import abs_rects, ancestors, cells_of

HERE = os.path.dirname(os.path.abspath(__file__))

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def call(script, *args):
    """同じディレクトリのスクリプトを実行し、(終了コード, 出力) を返す"""
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return r.returncode, (r.stdout + r.stderr).rstrip()


def export(src, stem, *extra):
    """全ページを描く。戻り値は (render_preview.py の終了コード, 描いたファイル, 知らせの行)"""
    code, log = call("render_preview.py", src, "-o", stem, "--all-pages", *extra)
    lines = log.splitlines()
    files = [re.sub(r"（.*?）$", "", ln.split(None, 1)[1]) for ln in lines if ln.startswith("OK ")]
    return code, files, [ln for ln in lines if not ln.startswith("OK ")]


def inspect(src, spec, svg_stem, frames=()):
    """構造検査と配置検査。戻り値は (続けられないときの終了コード, 出力の行)"""
    lines = []

    def check(script, *args):
        code, log = call(script, src, *args)
        lines.extend(log.splitlines())
        if code not in (0, 2) and not any(ln.startswith("ERROR") for ln in log.splitlines()):
            lines.append(f"ERROR  {script} が終了コード {code} で止まった")
        return code

    if check("check_drawio.py", *spec, *frames) == 2:
        return 2, lines
    code, svgs, log = export(src, svg_stem)
    lines += log
    if code == 2 or not svgs:
        return 2, lines
    for svg in svgs:   # 描く要素の無いページは SVG が出ないので、ページ番号はファイル名の末尾から取る
        page = int(re.search(r"-(\d+)\.svg$", svg).group(1))
        if check("check_layout.py", svg, "--page", str(page), *frames) == 2:
            return 2, lines
    return 0, lines


def backdrops(path):
    """子でない箱を丸ごと囲んでいる四角の id。人が背景に敷いた枠とみなす（枠を container にせずに描いた図が多い）"""
    out = set()
    try:
        models = load_models(path)
    except (OSError, ET.ParseError, ValueError, zlib.error):
        return out   # 読めない理由は構造検査が出す
    for _, model in models:
        cells = cells_of(model)
        rects = abs_rects(cells)
        out |= {a for a in rects for b in rects if a != b and a not in ancestors(cells, b) and encloses(rects[a], rects[b])}
    return out


def pages(path):
    """[(ページを見分けるキー, 名前)]。順番ではなく diagram の id で見分ける（無い・重なるときは名前か順番を足す）"""
    out = {}
    for i, (d, (name, _)) in enumerate(zip(ET.parse(path).getroot().findall("diagram"), load_models(path)), 1):
        key = d.get("id") or name
        out[key if key not in out else f"{key}#{i}"] = name
    return list(out.items())


def facts(path):
    """{(ページのキー, 部品の id): 中身}。書き方だけの違い（style の並び、400 と 400.0、draw.io が保存で省く 0）は同じとみなす"""
    def plain(v):
        try:
            return f"{float(v):g}"
        except ValueError:
            return v

    out = {}
    for (n, _), (_, model) in zip(pages(path), load_models(path)):
        for cid, c in cells_of(model).items():
            if c.get("vertex") != "1" and c.get("edge") != "1" and not c.get("value"):   # 図の根と、名前の無いレイヤ
                continue
            g = c.find("mxGeometry")
            spots = [[(k, plain(v)) for k, v in sorted(p.items()) if plain(v) != "0"]
                     for p in ([g, *g.iter("mxPoint")] if g is not None else [])]
            out[n, cid] = {"文字": c.get("value") or "",
                           "見た目・出入口": sorted(filter(None, (c.get("style") or "").split(";"))),
                           "位置・大きさ": [p for p in spots if p != [("as", "offset")]],
                           "リンク・ツールチップ": c.get("extra") or "",
                           "親": c.get("parent"), "つなぎ先": (c.get("source"), c.get("target"))}
    return out


def changes(base, new):
    """直す前の図との違い。足した・変えた・消した部品を1行ずつ"""
    old, now = facts(base), facts(new)

    def name(k, f):
        text = " ".join(re.sub(r"<[^>]+>", " ", f[k]["文字"]).split())
        return f"{k[1]}「{text[:20]}」" if text else k[1]

    changed = [f"{name(k, now)} の{'・'.join(w for w in now[k] if now[k][w] != old[k][w])}"
               for k in now if k in old and now[k] != old[k]]
    return [f"{word}: {'、'.join(items) or 'なし'}" for word, items in (
        ("足した", [name(k, now) for k in now if k not in old]), ("変えた", changed),
        ("消した", [name(k, old) for k in old if k not in now]))]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("drawio")
    p.add_argument("--spec")
    p.add_argument("--base")
    p.add_argument("--scale", default="2")
    try:
        a = p.parse_args()
    except SystemExit as e:
        return e.code
    stem = os.path.splitext(a.drawio)[0]
    tmp = tempfile.mkdtemp(prefix="drawio_verify_")
    try:
        known, frames = [], []
        if a.base:
            frames = ["--frames=" + ",".join(sorted(backdrops(a.base)))]
            code, known = inspect(a.base, [], os.path.join(tmp, "base"), frames)
            if code:
                print("\n".join(["ERROR  直す前の図を検査できない", *known]))
                return code
        code, lines = inspect(a.drawio, ["--spec", a.spec] if a.spec else [], os.path.join(tmp, "page"), frames)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    marks = ("ERROR", "WARN", "INFO")
    if a.base and not code:   # 件数の行は、直す前からある指摘も数えているので出さない
        now = dict(pages(a.drawio))   # ページ名を変えただけで、直す前からある指摘を新しい指摘と数えない
        renamed = {f"[{old}]": f"[{now[key]}]" for key, old in pages(a.base) if key in now}
        known = [re.sub(r"\[.*?\](?= )", lambda m: renamed.get(m[0], m[0]), ln, count=1) for ln in known]
        lines = [f"直す前から: {ln}" if ln in known else ln for ln in lines if ln.startswith(marks)]
        lines += changes(a.base, a.drawio)
    print("\n".join(lines))
    if code:
        return code
    failed, warned = (any(ln.startswith(m) for ln in lines) for m in marks[:2])
    if failed:
        print("不合格  ERROR を直してから、もう一度実行する（PNG は描いていない）")
        return 1
    code, made, log = export(a.drawio, stem, "--png", "--scale", a.scale)
    print("\n".join([ln for ln in log if ln not in lines and ln not in known] or ["PNG を描いた"]))
    pngs = [f for f in made if f.endswith(".png")]
    for f in made:   # 確認用の SVG は渡さないので残さない
        if f.endswith(".svg"):
            os.remove(f)
    if code == 3:
        print("合格（文字は未確認）  並びと線だけ PNG で見る: " + " ".join(pngs))
        return 3
    if not pngs:
        print("合格（目視は未確認）  PNG を描ける道具が無い")
        return 4
    print(f"合格    {'WARN あり（上の一覧）。' if warned else ''}PNG を開いて目で確かめる: " + " ".join(pngs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
