#!/usr/bin/env python3
"""draw.io を使わずに、.drawio から確認用の SVG（と PNG）を描く（デスクトップ版だけにある）。

claude.ai や Microsoft 365 Copilot のサンドボックスには draw.io Desktop が無く、export_drawio.py で
書き出せない。layout_from_spec.py が作る .drawio は、線をすべて edgeStyle=none（直線）にして
出入口（exitX/entryX）と経由点を固定しているので、線の経路は draw.io を使わなくても同じ座標に決まる。
これを利用して、check_layout.py がそのまま読める形の SVG を描く。

draw.io の SVG と同じにするもの（check_layout.py の判定に使う）:
  - 要素ごとに <g data-cell-id="..."> を作る
  - 四角い箱は <rect>（x・y・width・height が .drawio の絶対座標と一致）
  - 線は fill="none" の <path>（出口 → 経由点 → 入口の折れ線）
  - 線のラベルは <switch> の中の <image>（外接矩形。全角1字 13px・半角1字 7px で見積もる）

draw.io と違うもの（目視ではここを割り引く）:
  - 文字の折り返し・フォント・行送りは近似。箱からの文字のあふれは判定に使わない
  - 角丸・影・グラデーション・アイコン類の図形は四角か楕円で代用する
  - ジャンプ（線の交差の弧）は描かない

使い方:
    python render_preview.py <file.drawio> [-o 出力の接頭辞] [--page N | --all-pages] [--png] [--scale 2]

  出力は <接頭辞>-<ページ番号>.svg（--png なら .png も）。接頭辞の既定は入力のファイル名から拡張子を除いたもの。

終了コード:
    0  書き出した（--png で PNG に変換できなかったときも SVG は書き出して 0。標準エラーに理由を出す）
    1  描けない要素がある（source / target の無い線など）か、同梱フォントに無い字がある（その字は PNG で豆腐）。
       SVG は書き出す
    2  読めない・引数の誤り・ページ番号が範囲外
    3  NO_TEXT: --png で描いた PNG に、文字が描かれていない文字列がある（画素で判定）。
       PNG で文字を目視してはいけない。配置の検査（check_layout.py）は SVG で行えるので有効

PNG の描き方（--png）:
  1. Pillow があれば、和文フォントのファイルを直接渡して自前で描く（raster.py）。フォントは同梱の
     Noto Sans JP（assets/fonts/。SIL OFL 1.1）。fontconfig にも外部の変換器にも左右されない
  2. Pillow が無ければ外部の変換器（下記）。その前に ja_font.py で和文フォントを fontconfig に入れる
  3. どちらで描いても、<text> ごとに PNG の画素を数え、文字が描けたかを確かめる（raster.text_ink）
"""
import argparse
import html
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_drawio import load_models  # noqa: E402
from check_layout import abs_rects, cells_of  # noqa: E402
import ja_font  # noqa: E402
import raster  # noqa: E402
from zlib import error as zlib_error  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

MARGIN = 20
FONT = "'BIZ UDPGothic','Noto Sans CJK JP','Noto Sans JP','IPAPGothic','Yu Gothic',sans-serif"


def style_of(cell):
    st = {}
    for kv in (cell.get("style") or "").split(";"):
        if not kv:
            continue
        k, sep, v = kv.partition("=")
        st[k] = v if sep else "1"
    return st


def text_of(cell):
    v = cell.get("value") or ""
    v = re.sub(r"<br\s*/?>", "\n", v, flags=re.I)
    v = re.sub(r"<[^>]+>", "", v)
    return html.unescape(v)


def text_width(s, size=12):
    """layout_from_spec.py と同じ見積もり（12px 基準で全角 13px・半角 7px）。"""
    k = size / 12.0
    return sum((13 if ord(ch) > 0x2E7F else 7) for ch in s) * k


def color(st, key, default):
    v = st.get(key, default)
    return "none" if v in ("none", "") else v


def svg_text(lines, cx, cy, size, fill, anchor="middle", weight="normal"):
    out = []
    lh = size * 1.25
    y0 = cy - lh * (len(lines) - 1) / 2 + size * 0.35
    for i, line in enumerate(lines):
        out.append(f'<text x="{cx:.1f}" y="{y0 + i * lh:.1f}" font-family="{FONT}" font-size="{size}" '
                   f'fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{html.escape(line)}</text>')
    return "".join(out)


def wrap(text, width, size):
    """箱の幅で折り返す（近似）。"""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if cur and text_width(cur + ch, size) > max(width - 8, 20):
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def draw_vertex(cid, cell, rect):
    st = style_of(cell)
    x, y, w, h = rect
    fill = color(st, "fillColor", "#ffffff")
    stroke = color(st, "strokeColor", "#000000")
    sw = st.get("strokeWidth", "1")
    dash = ' stroke-dasharray="6 4"' if st.get("dashed") == "1" else ""
    size = float(st.get("fontSize", 12))
    fcolor = st.get("fontColor", "#000000")
    weight = "bold" if (int(st.get("fontStyle", "0") or 0) & 1) else "normal"
    label = text_of(cell)
    parts = [f'<g data-cell-id="{html.escape(cid)}">']
    shape = st.get("shape", "")

    if "text" in st and not shape:
        parts.append(svg_text(wrap(label, w, size), x + w / 2, y + h / 2, size, fcolor, weight=weight))
    elif "swimlane" in st:
        start = float(st.get("startSize", 23))
        horizontal = st.get("horizontal", "1") != "0"
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" '
                     f'stroke-width="{sw}"{dash}/>')
        if horizontal:
            parts.append(f'<path d="M {x} {y + start} L {x + w} {y + start}" fill="none" stroke="{stroke}"/>')
            title = label.replace("\n", " ")
            if title.strip():
                # check_layout.py の HEADER は、見出しの文字の外接矩形（<switch> の <image>）を読む
                tw, th = text_width(title, size) * 1.04 + 2, size * 1.25
                parts.append(f'<switch><foreignObject width="1" height="1"/><image x="{x + (w - tw) / 2:.1f}" '
                             f'y="{y + (start - th) / 2:.1f}" width="{tw:.1f}" height="{th:.1f}"/></switch>')
            parts.append(svg_text([title], x + w / 2, y + start / 2, size, fcolor, weight="bold"))
        else:
            parts.append(f'<path d="M {x + start} {y} L {x + start} {y + h}" fill="none" stroke="{stroke}"/>')
            cx, cy = x + start / 2, y + h / 2
            parts.append(f'<g transform="rotate(-90 {cx:.1f} {cy:.1f})">'
                         + svg_text([label.replace("\n", " ")], cx, cy, size, fcolor, weight="bold") + "</g>")
    elif "umlLifeline" in shape:
        head = float(st.get("size", 40))
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{head}" fill="{fill}" stroke="{stroke}"/>')
        parts.append(f'<path d="M {x + w / 2} {y + head} L {x + w / 2} {y + h}" fill="none" stroke="{stroke}" '
                     f'stroke-dasharray="6 4"/>')
        parts.append(svg_text(wrap(label, w, size), x + w / 2, y + head / 2, size, fcolor, weight=weight))
    else:
        if "rhombus" in st or shape == "rhombus":
            body = (f'<path d="M {x + w / 2} {y} L {x + w} {y + h / 2} L {x + w / 2} {y + h} L {x} {y + h / 2} Z" '
                    f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}/>')
        elif "ellipse" in st or shape in ("ellipse", "doubleEllipse"):
            body = (f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{w / 2}" ry="{h / 2}" fill="{fill}" '
                    f'stroke="{stroke}" stroke-width="{sw}"{dash}/>')
        else:
            r = ' rx="8" ry="8"' if st.get("rounded") == "1" else ""
            body = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}"{r} fill="{fill}" stroke="{stroke}" '
                    f'stroke-width="{sw}"{dash}/>')
        parts.append(body)
        if label:
            parts.append(svg_text(wrap(label, w, size), x + w / 2, y + h / 2, size, fcolor, weight=weight))
    parts.append("</g>")
    return "".join(parts)


def perimeter_point(rect, toward):
    """箱の中心から toward へ向かう線と箱の縁の交点（出入口が指定されていない線用）。"""
    x, y, w, h = rect
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t = min((w / 2) / abs(dx) if dx else math.inf, (h / 2) / abs(dy) if dy else math.inf)
    return cx + dx * t, cy + dy * t


def port(rect, st, prefix):
    if f"{prefix}X" not in st or f"{prefix}Y" not in st:
        return None
    x, y, w, h = rect
    return (x + float(st[f"{prefix}X"]) * w + float(st.get(f"{prefix}Dx", 0) or 0),
            y + float(st[f"{prefix}Y"]) * h + float(st.get(f"{prefix}Dy", 0) or 0))


def edge_points(cell, rects, cells):
    st = style_of(cell)
    src, tgt = rects.get(cell.get("source")), rects.get(cell.get("target"))
    if src is None or tgt is None:
        return None
    g = cell.find("mxGeometry")
    off = rects.get(cell.get("parent"), (0, 0, 0, 0))
    mids = []
    if g is not None:
        arr = g.find("Array")
        if arr is not None:
            for p in arr.findall("mxPoint"):
                mids.append((float(p.get("x", 0)) + off[0], float(p.get("y", 0)) + off[1]))
    start = port(src, st, "exit")
    end = port(tgt, st, "entry")
    if start is None:
        start = perimeter_point(src, mids[0] if mids else (end or (tgt[0] + tgt[2] / 2, tgt[1] + tgt[3] / 2)))
    if end is None:
        end = perimeter_point(tgt, mids[-1] if mids else start)
    return [start] + mids + [end]


def label_anchor(pts, g):
    """draw.io の線ラベルの位置：mxGeometry の x（-1〜1）を線の長さの割合にし、y と offset でずらす。"""
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    lengths = [math.dist(a, b) for a, b in segs]
    total = sum(lengths) or 1
    rel = float(g.get("x", 0) or 0) if g is not None else 0.0
    target = (rel + 1) / 2 * total
    acc = 0
    for (a, b), ln in zip(segs, lengths):
        if acc + ln >= target or (a, b) == segs[-1]:
            t = (target - acc) / ln if ln else 0
            px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            break
        acc += ln
    if g is not None:
        py += float(g.get("y", 0) or 0)
        o = g.find("mxPoint[@as='offset']")
        if o is not None:
            px += float(o.get("x", 0)); py += float(o.get("y", 0))
    return px, py


def draw_edge(cid, cell, pts):
    st = style_of(cell)
    stroke = color(st, "strokeColor", "#000000")
    sw = st.get("strokeWidth", "1")
    dash = ' stroke-dasharray="6 4"' if st.get("dashed") == "1" else ""
    d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    parts = [f'<g data-cell-id="{html.escape(cid)}">',
             f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}"{dash}/>']
    if st.get("endArrow", "classic") != "none":
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        ang = math.atan2(y2 - y1, x2 - x1)
        a1 = (x2 - 10 * math.cos(ang - 0.4), y2 - 10 * math.sin(ang - 0.4))
        a2 = (x2 - 10 * math.cos(ang + 0.4), y2 - 10 * math.sin(ang + 0.4))
        parts.append(f'<path d="M {x2:.1f} {y2:.1f} L {a1[0]:.1f} {a1[1]:.1f} L {a2[0]:.1f} {a2[1]:.1f} Z" '
                     f'fill="{stroke}" stroke="{stroke}"/>')
    label = text_of(cell)
    if label:
        size = float(st.get("fontSize", 11))
        lines = label.split("\n")
        lw = max(text_width(s, size) for s in lines) + 4
        lh = size * 1.25 * len(lines) + 2
        cx, cy = label_anchor(pts, cell.find("mxGeometry"))
        bx, by = cx - lw / 2, cy - lh / 2
        bg = st.get("labelBackgroundColor", "#ffffff")
        # check_layout.py は <switch> の中の <image> をラベルの外接矩形として読む
        parts.append(f'<switch><foreignObject width="1" height="1"/><image x="{bx:.1f}" y="{by:.1f}" '
                     f'width="{lw:.1f}" height="{lh:.1f}"/></switch>')
        if bg not in ("none", ""):
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{lw:.1f}" height="{lh:.1f}" fill="{bg}"/>')
        parts.append(svg_text(lines, cx, cy, size, st.get("fontColor", "#000000")))
    parts.append("</g>")
    return "".join(parts)


def render_page(model):
    cells = cells_of(model)
    rects = abs_rects(cells)
    problems = []
    body = []
    # 親を先に描く（枠の上に中の箱が乗る）。ElementTree の順は親が先
    for cid, c in cells.items():
        if c.get("vertex") == "1" and cid in rects:
            body.append(draw_vertex(cid, c, rects[cid]))
    all_pts = []
    for cid, c in cells.items():
        if c.get("edge") != "1":
            continue
        pts = edge_points(c, rects, cells)
        if pts is None:
            problems.append(f"線「{cid}」に source か target が無い（描かない）")
            continue
        all_pts.extend(pts)
        body.append(draw_edge(cid, c, pts))
    xs = [r[0] for r in rects.values()] + [r[0] + r[2] for r in rects.values()] + [p[0] for p in all_pts]
    ys = [r[1] for r in rects.values()] + [r[1] + r[3] for r in rects.values()] + [p[1] for p in all_pts]
    # 線のラベル（<switch> の <image>）が箱と線の外にはみ出すことがあるので、描く範囲に含める
    for m in re.finditer(r'<image x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="([\d.]+)"', "".join(body)):
        bx, by, bw, bh = (float(v) for v in m.groups())
        xs += [bx, bx + bw]
        ys += [by, by + bh]
    if not xs:
        return None, ["描く要素が無い"]
    minx, miny = min(xs) - MARGIN, min(ys) - MARGIN
    w, h = max(xs) - minx + MARGIN, max(ys) - miny + MARGIN
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
           f'viewBox="{minx:.1f} {miny:.1f} {w:.1f} {h:.1f}">'
           f'<rect x="{minx:.1f}" y="{miny:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#ffffff"/>'
           + "".join(body) + "</svg>")
    return svg, problems


def to_png(svg_path, png_path, scale):
    tools = [
        ("rsvg-convert", lambda exe: [exe, "-z", str(scale), "-o", png_path, svg_path]),
        ("inkscape", lambda exe: [exe, svg_path, "--export-type=png", f"--export-filename={png_path}",
                                  f"--export-dpi={96 * scale}"]),
        ("magick", lambda exe: [exe, "-density", str(96 * scale), svg_path, png_path]),
        ("convert", lambda exe: [exe, "-density", str(96 * scale), svg_path, png_path]),
    ]
    for name, cmd in tools:
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            r = subprocess.run(cmd(exe), capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.exists(png_path):
            return name
    # 最後に LibreOffice（Draw で SVG を読んで PNG にする）。倍率は効かない
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        with tempfile.TemporaryDirectory() as tmp:
            profile = "file://" + os.path.join(tmp, "profile").replace(os.sep, "/")
            try:
                subprocess.run([soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to", "png",
                                "--outdir", tmp, os.path.abspath(svg_path)], capture_output=True, timeout=180)
            except (OSError, subprocess.TimeoutExpired):
                return None
            made = os.path.join(tmp, os.path.splitext(os.path.basename(svg_path))[0] + ".png")
            if os.path.exists(made):
                shutil.move(made, png_path)
                return "libreoffice"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=".drawio から確認用の SVG / PNG を描く（draw.io 不要）")
    ap.add_argument("drawio")
    ap.add_argument("-o", "--out", help="出力の接頭辞（既定: 入力から拡張子を除いたもの）")
    ap.add_argument("--page", type=int, help="描くページ（1 始まり）")
    ap.add_argument("--all-pages", action="store_true", help="全ページを描く（既定は1ページ目だけ）")
    ap.add_argument("--png", action="store_true", help="PNG も作る")
    ap.add_argument("--scale", type=float, default=2, help="PNG の倍率（既定 2）")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        models = load_models(args.drawio)
    except (OSError, ValueError) as e:
        print(f"ERROR  読めない: {e}", file=sys.stderr)
        return 2
    if args.all_pages:
        pages = list(range(1, len(models) + 1))
    else:
        pages = [args.page or 1]
    if any(p < 1 or p > len(models) for p in pages):
        print(f"ERROR  ページ番号が範囲外（このファイルは {len(models)} ページ）", file=sys.stderr)
        return 2
    prefix = args.out or os.path.splitext(args.drawio)[0]
    status = 0
    for p in pages:
        _, model = models[p - 1]
        svg, problems = render_page(model)
        for msg in problems:
            print(f"WARN   p{p}: {msg}", file=sys.stderr)
            status = 1
        if svg is None:
            continue
        svg_path = f"{prefix}-{p}.svg"
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"OK     {svg_path}")
        if args.png:
            png_path = f"{prefix}-{p}.png"
            text = "".join(html.unescape(t) for t in re.findall(r"<text[^>]*>([^<]*)</text>", svg))
            used = None
            # 1. Pillow があれば、フォントのファイルを直接渡して描く（fontconfig にも外部の変換器にも左右されない）。
            #    M365 Copilot では確認用 PNG の日本語が1文字も出なかった（2026-12-04。描画手段は未特定）
            ffile = ja_font.font_file()
            if raster.pillow_available() and ffile:
                try:
                    raster.draw_png(svg, png_path, args.scale, ffile)
                    used = f"pillow, {os.path.basename(ffile)}"
                except Exception as e:  # noqa: BLE001  描けなければ外部の変換器に回す
                    print(f"WARN   Pillow で描けなかった（外部の変換器を試す）: {e}", file=sys.stderr)
            # 2. 無ければ外部の変換器。fontconfig 経由で和文フォントを探すので、先に用意する
            if not used:
                if any(ord(c) > 0x7E for c in text):
                    font = ja_font.ensure(text)
                    if font["status"] == "bundled":
                        print(f"INFO   {font['detail']}", file=sys.stderr)
                used = to_png(svg_path, png_path, args.scale)
            if used:
                print(f"OK     {png_path}（{used}）")
                # 3. 文字が本当に描けたかを画素で確かめる（フォントの有無の自己申告には頼らない）
                try:
                    ink = raster.text_ink(svg, png_path, text_width)
                except (ValueError, OSError, KeyError, zlib_error) as e:
                    print(f"WARN   TEXT_UNCHECKED p{p}: PNG の画素を読めず、文字が描けたかを確かめていない: {e}",
                          file=sys.stderr)
                    status = max(status, 1)
                    ink = []
                blank = [s for s, r in ink if r < raster.INK_MIN_RATIO]
                if blank:
                    print(f"ERROR  NO_TEXT p{p}: PNG の {len(ink)} 個の文字列のうち {len(blank)} 個が描かれていない"
                          f"（{', '.join(blank[:5])}{' ほか' if len(blank) > 5 else ''}）。描画器: {used}。"
                          "PNG で文字を目視しない", file=sys.stderr)
                    status = 3
                if ffile and ffile.endswith(ja_font.TTF_NAME):
                    have = ja_font.bundled_chars()
                    missing = sorted({c for c in text if ord(c) > 0x7E and not c.isspace() and c not in have})
                    if missing:
                        print(f"WARN   MISSING_GLYPH p{p}: 同梱フォントに無い字は PNG で豆腐になる: {''.join(missing[:40])}",
                              file=sys.stderr)
                        status = max(status, 1)
            else:
                print("WARN   PNG に変換できる道具（rsvg-convert・inkscape・ImageMagick・LibreOffice）が無い。SVG だけ書き出した",
                      file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())
