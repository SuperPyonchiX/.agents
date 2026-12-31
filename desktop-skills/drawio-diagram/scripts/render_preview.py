#!/usr/bin/env python3
"""draw.io を使わずに、.drawio から確認用の SVG（と PNG）を描く（アップロード版だけにある）。

claude.ai や Microsoft 365 Copilot のサンドボックスには draw.io Desktop が無く、export_drawio.py で
書き出せない。layout_from_spec.py が作る .drawio は、線の出入口（exitX/entryX）と経由点を全部固定して
いるので、線の経路は draw.io を使わなくても同じ座標に決まる。これを利用して、check_layout.py がそのまま
読める形の SVG を描く。

draw.io の SVG と同じにするもの（check_layout.py の判定に使う）:
  - 要素ごとに <g data-cell-id="..."> を作る
  - 四角い箱は <rect>（x・y・width・height が .drawio の絶対座標と一致）
  - 線は fill="none" の <path>（出口 → 経由点 → 入口の折れ線。交差は弧で跳び越す）
  - 文字は <switch> の中の <image>（外接矩形。draw.io デスクトップ 31.5.3 の書き出しと 3px 以内で一致する）

draw.io と違うもの（目視ではここを割り引く）:
  - フォントと、箱の中での折り返しの位置は近似
  - mxgraph.* のアイコンなど、下の draw_shape に無い図形は四角で代用する（標準エラーに INFO を出す）
  - 出入口や経由点の足りない線（人が箱を動かした図・手で書いた図）は、折れ方を推測する（同じく INFO を出す）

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
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_drawio import load_models  # noqa: E402
from check_layout import abs_rects, cells_of, on_line  # noqa: E402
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
DASH = ' stroke-dasharray="4 4"'
K = 0.5523   # 円弧を3次ベジェで近似する係数


def style_of(cell):
    st = {}
    for kv in (cell.get("style") or "").split(";"):
        if not kv:
            continue
        k, sep, v = kv.partition("=")
        st[k] = v if sep else "1"
    return st


def num(st, key, default=0.0):
    try:
        return float(st.get(key, default))
    except ValueError:
        return float(default)


def text_width(s, size=12):
    """文字の幅の見積もり（全角は字の大きさ、半角は 0.56 倍、細い字は 0.28 倍、大文字は 0.67 倍）。"""
    return sum(1.0 if ord(ch) > 0xFF else 0.28 if ch in " .,:;!'|ijl/[]()I" else 0.67 if ch.isupper() else 0.56
               for ch in s) * size


def color(st, key, default):
    v = st.get(key, default)
    if v in ("none", ""):
        return "none"
    return default if v in ("default", "inherit") else v


# ---------------------------------------------------------------- 文字

class _Label(HTMLParser):
    """ラベルの HTML を、行ごとの [文字, 大きさ, 太字, 色] の並びにする（br・div・p・b・font・span だけ見る）。"""

    def __init__(self, size, bold, fill):
        super().__init__(convert_charrefs=True)
        self.stack, self.lines = [("", size, bold, fill)], [[]]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        _, size, bold, fill = self.stack[-1]
        if tag == "br" or (tag in ("div", "p") and self.lines[-1]):
            self.lines.append([])
        if tag in ("br", "hr", "img"):
            return
        css = a.get("style") or ""
        m = re.search(r"font-size:\s*([\d.]+)", css)
        size = float(m.group(1)) if m else size
        m = re.search(r"(?<![-\w])color:\s*(#[0-9a-fA-F]{3,6})", css)
        fill = m.group(1) if m else (a["color"] if (a.get("color") or "").startswith("#") else fill)
        bold = bold or tag in ("b", "strong") or "font-weight: bold" in css
        self.stack.append((tag, size, bold, fill))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        for i, part in enumerate(data.split("\n")):
            if i:
                self.lines.append([])
            if part:
                self.lines[-1].append([part, *self.stack[-1][1:]])


def label_lines(cell, st, size, width=None):
    """ラベルを行に分ける。width があればその幅で折り返す（半角の語は途中で切らない）。"""
    p = _Label(size, bool(int(num(st, "fontStyle")) & 1), color(st, "fontColor", "#000000"))
    p.feed(cell.get("value") or "")
    p.close()
    lines = p.lines
    if width is None:
        return lines
    out = []
    for line in lines:
        cur, used = [], 0.0
        for text, sz, bold, fill in line:
            for tok in re.findall(r"[!-~]+|.", text):
                w = text_width(tok, sz)
                if cur and used + w > width + 0.5:
                    out.append(cur)
                    cur, used = [], 0.0
                    if tok == " ":
                        continue
                if cur and cur[-1][1:] == [sz, bold, fill]:
                    cur[-1][0] += tok
                else:
                    cur.append([tok, sz, bold, fill])
                used += w
        out.append(cur)
    return out


def line_h(line, size):
    return max([r[1] for r in line] or [size]) * 1.2


def draw_label(cell, st, rect, size, wrap=True, bg=None, mark=True):
    """rect に合わせて文字を置く。draw.io と同じく、align・verticalAlign・spacing* と、図形の外に出す指定に従う。
    線のラベルは、大きさ 0 の rect（線上の点）で呼ぶ。check_layout.py が読む外接矩形（<switch> の <image>）も付ける。"""
    x, y, w, h = rect
    lpos, vpos = st.get("labelPosition", "center"), st.get("verticalLabelPosition", "middle")
    x += {"left": -w, "right": w}.get(lpos, 0)
    y += {"top": -h, "bottom": h}.get(vpos, 0)
    sl, sr = num(st, "spacingLeft"), num(st, "spacingRight")
    st_, sb = num(st, "spacingTop"), num(st, "spacingBottom")
    wrap = wrap and st.get("whiteSpace") == "wrap" and w > 0
    lines = label_lines(cell, st, size, w - 2 - sl - sr if wrap else None)
    if not any(r[0].strip() for line in lines for r in line):
        return "", None
    tw = max(sum(text_width(r[0], r[1]) for r in line) for line in lines)
    th = sum(line_h(line, size) for line in lines)
    align, valign = st.get("align", "center"), st.get("verticalAlign", "middle")
    left = {"left": x + 2 + sl, "right": x + w - 2 - sr - tw}.get(align, x + (w - tw + sl - sr) / 2)
    top = {"top": y + 7 + st_, "bottom": y + h - 2.5 - sb - th}.get(valign, y + (h - th + st_ - sb) / 2)
    # draw.io の代替画像の大きさ（折り返す箱では箱の幅いっぱいになる）
    bw = w - 2 - sl - sr if wrap else tw + 1
    bx = left if not wrap or align == "left" else (x + 1 + sl)
    out = []
    if mark:
        out.append(f'<switch><foreignObject width="1" height="1"/><image x="{bx:.1f}" y="{top:.1f}" '
                   f'width="{bw:.1f}" height="{th + 3:.1f}"/></switch>')
    if bg not in (None, "none", ""):
        out.append(f'<rect x="{left - 1:.1f}" y="{top:.1f}" width="{tw + 2:.1f}" height="{th:.1f}" fill="{bg}"/>')
    ty = top
    for line in lines:
        lh = line_h(line, size)
        lw = sum(text_width(r[0], r[1]) for r in line)
        tx = {"left": left, "right": left + tw - lw}.get(align, left + (tw - lw) / 2)
        base = ty + lh / 2 + max([r[1] for r in line] or [size]) * 0.36
        single = len(line) == 1
        for text, sz, bold, fill in line:
            rw = text_width(text, sz)
            anchor, ax = {"left": ("start", tx), "right": ("end", tx + rw)}.get(align, ("middle", tx + rw / 2)) \
                if single else ("start", tx)
            if text.strip():
                out.append(f'<text x="{ax:.1f}" y="{base:.1f}" font-family="{FONT}" font-size="{sz:g}" fill="{fill}" '
                           f'text-anchor="{anchor}" font-weight="{"bold" if bold else "normal"}">{html.escape(text)}</text>')
            tx += rw
        ty += lh
    return "".join(out), (left, top, tw, th)


# ---------------------------------------------------------------- 図形

def pen(st, default="#000000"):
    return (f'stroke="{color(st, "strokeColor", default)}" stroke-width="{num(st, "strokeWidth", 1):g}"'
            + (DASH if st.get("dashed") == "1" else ""))


def round_path(x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    k = r * (1 - K)
    return (f"M {x + r} {y} L {x + w - r} {y} C {x + w - k} {y} {x + w} {y + k} {x + w} {y + r} "
            f"L {x + w} {y + h - r} C {x + w} {y + h - k} {x + w - k} {y + h} {x + w - r} {y + h} "
            f"L {x + r} {y + h} C {x + k} {y + h} {x} {y + h - k} {x} {y + h - r} "
            f"L {x} {y + r} C {x} {y + k} {x + k} {y} {x + r} {y} Z")


def box(x, y, w, h, st, fill, r=0.0):
    r = min(r, w / 2, h / 2)
    rad = f' rx="{r:g}" ry="{r:g}"' if r else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}"{rad} fill="{fill}" {pen(st)}/>'


def path(d, st, fill="none"):
    return f'<path d="{d}" fill="{fill}" {pen(st)}/>'


def ellipse(cx, cy, rx, ry, st, fill):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{fill}" {pen(st)}/>'


def corner_radius(st, w, h):
    if st.get("rounded") != "1":
        return 0.0
    arc = num(st, "arcSize", 15)
    return arc / 2 if st.get("absoluteArcSize") == "1" else min(w, h) * min(arc, 50) / 100


def person(x, y, w, h, st, fill):
    cx = x + w / 2
    return (ellipse(cx, y + h / 8, w / 4, h / 8, st, fill)
            + path(f"M {cx} {y + h / 4} L {cx} {y + h * 2 / 3}", st) + path(f"M {x} {y + h / 3} L {x + w} {y + h / 3}", st)
            + path(f"M {x} {y + h} L {cx} {y + h * 2 / 3} L {x + w} {y + h}", st))


def draw_shape(st, rect, fill):
    """図形の絵。戻り値は (SVG, 絵を四角で代用したか)。"""
    x, y, w, h = rect
    shape = st.get("shape", "")
    if "rhombus" in st or shape == "rhombus":
        return path(f"M {x + w / 2} {y} L {x + w} {y + h / 2} L {x + w / 2} {y + h} L {x} {y + h / 2} Z", st, fill), False
    if shape in ("endState", "doubleEllipse"):
        ink = color(st, "strokeColor", "#000000")
        return (ellipse(x + w / 2, y + h / 2, w / 2, h / 2, st, "#ffffff" if shape == "endState" else fill)
                + ellipse(x + w / 2, y + h / 2, w / 2 - 4, h / 2 - 4, st, ink if shape == "endState" else fill)), False
    if "ellipse" in st or shape == "ellipse":
        return ellipse(x + w / 2, y + h / 2, w / 2, h / 2, st, fill), False
    if shape.startswith("cylinder"):
        s = min(num(st, "size", 15), h / 2)
        k, a, b = s * 4 / 3, y + s, y + h - s   # 高さ s の半楕円を1本のベジェで近似する
        return (path(f"M {x} {a} C {x} {a - k} {x + w} {a - k} {x + w} {a} L {x + w} {b} "
                     f"C {x + w} {b + k} {x} {b + k} {x} {b} Z", st, fill)
                + path(f"M {x} {a} C {x} {a + k} {x + w} {a + k} {x + w} {a}", st)), False
    if shape == "document":
        s = h * num(st, "size", 0.3)
        b = y + h - s / 2
        return path(f"M {x} {y} L {x + w} {y} L {x + w} {b} C {x + w * 0.83} {b - s * 0.7} {x + w * 0.67} {b - s * 0.7} "
                    f"{x + w / 2} {b} C {x + w * 0.33} {b + s * 0.7} {x + w * 0.17} {b + s * 0.7} {x} {b} Z", st, fill), False
    if shape in ("note", "note2"):
        s = min(num(st, "size", 30), w, h)
        return (path(f"M {x} {y} L {x + w - s} {y} L {x + w} {y + s} L {x + w} {y + h} L {x} {y + h} Z", st, fill)
                + path(f"M {x + w - s} {y} L {x + w - s} {y + s} L {x + w} {y + s}", st)), False
    if shape == "cube":
        s = min(num(st, "size", 20), w, h)
        return (path(f"M {x} {y} L {x + w - s} {y} L {x + w} {y + s} L {x + w} {y + h} L {x + s} {y + h} L {x} {y + h - s} Z", st, fill)
                + path(f"M {x + s} {y + h} L {x + s} {y + s} L {x + w} {y + s}", st)
                + path(f"M {x} {y} L {x + s} {y + s}", st)), False
    if shape == "hexagon":
        s = num(st, "size", 0.25) * w if num(st, "size", 0.25) <= 1 else num(st, "size")
        return path(f"M {x + s} {y} L {x + w - s} {y} L {x + w} {y + h / 2} L {x + w - s} {y + h} L {x + s} {y + h} "
                    f"L {x} {y + h / 2} Z", st, fill), False
    if "triangle" in st or shape == "triangle":
        return path(f"M {x} {y} L {x + w} {y + h / 2} L {x} {y + h} Z", st, fill), False
    if shape == "trapezoid":
        s = num(st, "size", 0.2) if st.get("fixedSize") == "1" else num(st, "size", 0.2) * w
        return path(f"M {x} {y + h} L {x + s} {y} L {x + w - s} {y} L {x + w} {y + h} Z", st, fill), False
    if shape.endswith("logic_gate") and st.get("operation", "and") in ("and", "or"):
        a, b, m = x + w * 0.2, x + w * 0.8, y + h / 2   # 入力が左、出力が右。両端の 2 割は足
        legs = path(f"M {x} {m} L {a + (w * 0.09 if st.get('operation') == 'or' else 0)} {m}", st) + path(f"M {b} {m} L {x + w} {m}", st)
        if st.get("operation", "and") == "and":
            c = x + w * 0.45
            return legs + path(f"M {a} {y} L {c} {y} C {b + w * 0.12} {y} {b + w * 0.12} {y + h} {c} {y + h} L {a} {y + h} Z", st, fill), False
        return legs + path(f"M {a} {y} C {x + w * 0.5} {y} {x + w * 0.65} {y + h * 0.15} {b} {m} C {x + w * 0.65} {y + h * 0.85} "
                           f"{x + w * 0.5} {y + h} {a} {y + h} C {x + w * 0.32} {y + h * 0.7} {x + w * 0.32} {y + h * 0.3} {a} {y} Z", st, fill), False
    if shape in ("cloud", "mxgraph.networks.cloud"):
        def q(*v):
            return " ".join(f"{(x + w * n) if i % 2 == 0 else (y + h * n):.1f}" for i, n in enumerate(v))
        return path(f"M {q(.2, .95)} C {q(-.02, .95, -.04, .55, .14, .5)} C {q(.1, .25, .28, .16, .37, .28)} C {q(.44, -.05, .74, -.02, .74, .3)} "
                    f"C {q(.88, .24, .95, .42, .88, .54)} C {q(1.04, .6, 1.02, .95, .84, .95)} Z", st, fill), False
    if shape == "umlActor":
        return person(x, y, w, h, st, fill), False
    if shape == "umlDestroy":
        return path(f"M {x} {y} L {x + w} {y + h}", st) + path(f"M {x + w} {y} L {x} {y + h}", st), False
    if shape == "umlFrame":
        tw, th = num(st, "width", 60), num(st, "height", 30)
        return (path(f"M {x} {y} L {x + w} {y} L {x + w} {y + h} L {x} {y + h} L {x} {y}", st)
                + path(f"M {x} {y} L {x + tw} {y} L {x + tw} {y + th * 0.3} L {x + tw - 10} {y + th} L {x} {y + th} Z", st, "#ffffff")), False
    return box(x, y, w, h, st, fill, corner_radius(st, w, h)), bool(shape) and shape not in ("rectangle", "label")


def draw_vertex(cid, cell, rect):
    """戻り値は (SVG, 絵を四角で代用した図形の名前か None)。"""
    st = style_of(cell)
    x, y, w, h = rect
    size = num(st, "fontSize", 12)
    parts, lost = [f'<g data-cell-id="{html.escape(cid)}">'], None
    shape = st.get("shape", "")
    quiet = st.get("noLabel") == "1"
    if "text" in st and not shape:
        if color(st, "fillColor", "none") != "none" or color(st, "strokeColor", "none") != "none":
            parts.append(box(x, y, w, h, {**st, "strokeColor": color(st, "strokeColor", "none")}, color(st, "fillColor", "none")))
        bg = st.get("labelBackgroundColor")
        parts.append(draw_label(cell, st, rect, size, bg=bg)[0])
    elif "line" in st and not shape:
        parts.append(path(f"M {x} {y + h / 2} L {x + w} {y + h / 2}", st))
    elif "swimlane" in st:
        start, body = num(st, "startSize", 23), color(st, "swimlaneFillColor", "none")
        fill = color(st, "fillColor", "#ffffff")
        flat = st.get("horizontal", "1") != "0"
        # 外形の rect は fill を持たせておく（check_layout.py が大きさの照合に使う）
        parts.append(box(x, y, w, h, st, body if body != "none" else "#ffffff"))
        band = (x, y, w, start) if flat else (x, y, start, h)
        parts.append(box(*band, st, fill))
        bold = {**st, "fontStyle": st.get("fontStyle", "1"), "verticalAlign": "middle", "spacingTop": "0"}
        if flat:
            parts.append(draw_label(cell, bold, band, size)[0])
        elif text_of(cell).strip():
            cx, cy = x + start / 2, y + h / 2
            parts.append(f'<g transform="rotate(-90 {cx:.1f} {cy:.1f})">'
                         + draw_label(cell, bold, (cx - h / 2, cy - start / 2, h, start), size)[0] + "</g>")
    elif "umlLifeline" in shape:
        head, fill = num(st, "size", 40), color(st, "fillColor", "#ffffff")
        who = st.get("participant", "")
        parts.append(path(f"M {x + w / 2} {y + head} L {x + w / 2} {y + h}", {**st, "dashed": "1"}))
        if who == "umlActor":
            parts.append(person(x, y, w, head, st, fill))
        elif who:
            r = min(w, head) / 2 - 1
            parts.append(ellipse(x + w / 2, y + head / 2, r, r, st, fill))
            parts.append(path(f"M {x + w / 2 - r} {y + head - 1} L {x + w / 2 + r} {y + head - 1}", st))
        else:
            parts.append(box(x, y, w, head, st, fill))
        parts.append(draw_label(cell, st, (x, y, w, head), size, bg=st.get("labelBackgroundColor"))[0])
    else:
        turn = {"south": 90, "west": 180, "north": 270}.get(st.get("direction"), 0) if shape or "triangle" in st else 0
        cx, cy = x + w / 2, y + h / 2
        art, stand_in = draw_shape(st, (cx - h / 2, cy - w / 2, h, w) if turn % 180 else rect, color(st, "fillColor", "#ffffff"))
        if stand_in:   # 何の絵の代わりかを、四角の中に小さく書く
            art = box(x, y, w, h, st, color(st, "fillColor", "#ffffff"))
            name = shape.split(".")[-1].replace("_", " ")
            small = min(10.0, 10.0 * (w - 4) / max(text_width(name, 10), 1))
            if (st.get("verticalLabelPosition") or st.get("labelPosition")) and small >= 5:
                art += (f'<text x="{cx:.1f}" y="{cy + 3:.1f}" font-family="{FONT}" font-size="{small:.1f}" fill="#7a7a7a" '
                        f'text-anchor="middle" font-weight="normal">{html.escape(name)}</text>')
        parts.append(f'<g transform="rotate({turn} {cx:.1f} {cy:.1f})">{art}</g>' if turn and not stand_in else art)
        lost = shape if stand_in else None
        spot = rect
        if shape == "umlFrame":
            spot = (x, y, num(st, "width", 60), num(st, "height", 30))
        elif shape.startswith("cylinder") and st.get("boundedLbl") == "1" and not turn:
            s = num(st, "size", 15)
            spot = (x, y + 2 * s, w, h - 2 * s)
        elif shape == "document" and st.get("boundedLbl") == "1":
            spot = (x, y, w, h * (1 - num(st, "size", 0.3)))
        elif shape == "cube" and st.get("boundedLbl") == "1":
            s = num(st, "size", 20)
            spot = (x + s, y + s, w - s, h - s)
        if not quiet:
            parts.append(draw_label(cell, st, spot, size, bg=st.get("labelBackgroundColor"))[0])
    parts.append("</g>")
    return "".join(parts), lost


def text_of(cell):
    v = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", cell.get("value") or "", flags=re.I))
    return html.unescape(v)


# ---------------------------------------------------------------- 線

def perimeter_point(rect, toward):
    """箱の中心から toward へ向かう線と箱の縁の交点（出入口が指定されていない線用）。"""
    x, y, w, h = rect
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t = min((w / 2) / abs(dx) if dx else math.inf, (h / 2) / abs(dy) if dy else math.inf)
    return cx + dx * t, cy + dy * t


def port(rect, st, prefix, shape):
    """出入口の座標。shape は箱の style（direction で図形を回していると、出入口も一緒に回る）"""
    if f"{prefix}X" not in st or f"{prefix}Y" not in st:
        return None
    x, y, w, h = rect
    fx, fy = num(st, f"{prefix}X"), num(st, f"{prefix}Y")
    if shape.get("anchorPointDirection") != "0":
        fx, fy = {"north": (fy, 1 - fx), "south": (1 - fy, fx), "west": (1 - fx, 1 - fy)}.get(
            shape.get("direction"), (fx, fy))
    return x + fx * w + num(st, f"{prefix}Dx"), y + fy * h + num(st, f"{prefix}Dy")


def facing(pt, rect):
    """線の端が付いている辺の、外向きの向き。(軸, 符号)。軸は 0 が横、1 が縦。角など、決まらなければ (None, 0)"""
    x, y, w, h = rect
    away = sorted((abs(d), axis, sign) for d, axis, sign in (
        (pt[0] - x, 0, -1), (x + w - pt[0], 0, 1), (pt[1] - y, 1, -1), (y + h - pt[1], 1, 1)))
    return away[0][1:] if away[1][0] - away[0][0] > 0.01 else (None, 0)


def square_up(pts, out, into, gap):
    """直交の線で、斜めになる区間に折れ点を足す（人が箱を動かした図・経由点の無い線の近似）。
    out・into は両端の箱から見た外向きの向き、gap は箱から離す量"""
    (axis, way), (last, back) = out, into
    axis0 = axis
    if len(pts) == 2 and axis is not None and (axis, way) == (last, back):   # 同じ側の辺どうし。外へ回り込む
        p, q = pts
        edge = (max if way > 0 else min)(p[axis], q[axis]) + way * gap
        turn = [(edge, p[1]), (edge, q[1])] if axis == 0 else [(p[0], edge), (q[0], edge)]
        return [p, *turn, q], False
    route, guessed = [pts[0]], False
    for i, q in enumerate(pts[1:], 1):
        p = route[-1]
        if abs(p[0] - q[0]) < 1 or abs(p[1] - q[1]) < 1:
            axis = 1 if abs(p[0] - q[0]) < 1 else 0
            route.append(q)
            continue
        guessed = True
        end = last if i == len(pts) - 1 else None
        if axis is None:
            axis = 1 - end if end is not None else 0
        if end is not None and end == axis:   # 出る向きと入る向きが同じ軸なら、間の真ん中で2回曲げる
            mid = (p[axis] + q[axis]) / 2
            route += [(p[0], mid), (q[0], mid)] if axis else [(mid, p[1]), (mid, q[1])]
        else:
            route.append((p[0], q[1]) if axis else (q[0], p[1]))
            axis = 1 - axis
        route.append(q)
    if len(pts) == 2 and None not in (axis0, last):   # 出口から外へ出て、入口へ外から入るなら、draw.io も同じ折れ方をする
        (a, b), (c, d) = route[:2], route[-2:]
        guessed = (b[axis0] - a[axis0]) * way < 1 or (c[last] - d[last]) * back < 1
    return route, guessed


def edge_points(cell, rects, cells):
    """線の折れ点。戻り値は (点の並び, 経路を推測したか)。source / target が無ければ None"""
    st = style_of(cell)
    src, tgt = rects.get(cell.get("source")), rects.get(cell.get("target"))
    if src is None or tgt is None:
        return None
    g = cell.find("mxGeometry")
    off = rects.get(cell.get("parent"), (0, 0, 0, 0))
    mids = []
    arr = g.find("Array") if g is not None else None
    if arr is not None:
        mids = [(float(p.get("x", 0)) + off[0], float(p.get("y", 0)) + off[1]) for p in arr.findall("mxPoint")]
    start = port(src, st, "exit", style_of(cells[cell.get("source")]))
    end = port(tgt, st, "entry", style_of(cells[cell.get("target")]))
    fixed = start is not None and end is not None
    if start is None:
        start = perimeter_point(src, mids[0] if mids else (end or (tgt[0] + tgt[2] / 2, tgt[1] + tgt[3] / 2)))
    if end is None:
        end = perimeter_point(tgt, mids[-1] if mids else start)
    pts, guessed = [start] + mids + [end], False
    if st.get("edgeStyle", "none") != "none":
        gap = num(st, "segment", 30) if st["edgeStyle"].startswith("entity") else num(st, "jettySize", 10)
        pts, guessed = square_up(pts, facing(start, src), facing(end, tgt), gap or 10)
        guessed = guessed or not fixed
    return pts, guessed


def label_anchor(pts, g):
    """線の上の位置：mxGeometry の x（-1〜1）を線の長さの割合にし、y で線と直角に、offset でそのままずらす。"""
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    lengths = [math.dist(a, b) for a, b in segs]
    total = sum(lengths) or 1
    rel = float(g.get("x", 0) or 0) if g is not None else 0.0
    target, acc = (rel + 1) / 2 * total, 0.0
    px, py, nx, ny = *pts[0], 0.0, 0.0
    for i, ((a, b), ln) in enumerate(zip(segs, lengths)):
        if acc + ln >= target or i == len(segs) - 1:
            t = (target - acc) / ln if ln else 0
            px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            nx, ny = ((b[1] - a[1]) / ln, (b[0] - a[0]) / ln) if ln else (0.0, 0.0)
            break
        acc += ln
    if g is not None:
        d = float(g.get("y", 0) or 0)
        px, py = px + nx * d, py - ny * d
        o = g.find("mxPoint[@as='offset']")
        if o is not None:
            px, py = px + float(o.get("x", 0)), py + float(o.get("y", 0))
    return px, py


def arrow(kind, tip, back, st, end):
    """線の端の記号。tip は端の点、back は手前の点"""
    size, filled = num(st, f"{end}Size", 6), st.get(f"{end}Fill", "1") != "0"
    ink, sw = color(st, "strokeColor", "#000000"), num(st, "strokeWidth", 1)
    ln = math.dist(tip, back) or 1
    ux, uy = (back[0] - tip[0]) / ln, (back[1] - tip[1]) / ln

    def at(along, side):
        return f"{tip[0] + ux * along - uy * side:.1f} {tip[1] + uy * along + ux * side:.1f}"

    line = f'stroke="{ink}" stroke-width="{sw:g}"'
    body = ink if filled else "#ffffff"
    n = size + 2 * sw
    if kind.startswith("classic"):
        return f'<path d="M {at(1, 0)} L {at(n, n / 2)} L {at(n * 0.75, 0)} L {at(n, -n / 2)} Z" fill="{ink}" {line}/>'
    if kind.startswith("block"):
        return f'<path d="M {at(1, 0)} L {at(n + 1, n / 2)} L {at(n + 1, -n / 2)} Z" fill="{body}" {line}/>'
    if kind.startswith("open"):
        return f'<path d="M {at(n, n / 2)} L {at(1, 0)} L {at(n, -n / 2)}" fill="none" {line}/>'
    if kind.startswith("diamond"):
        wide = n / 3.4 if "Thin" in kind else n / 2
        return f'<path d="M {at(1, 0)} L {at(n / 2, wide)} L {at(n, 0)} L {at(n / 2, -wide)} Z" fill="{body}" {line}/>'
    if kind == "oval":
        r = size / 2
        return f'<ellipse cx="{tip[0]:.1f}" cy="{tip[1]:.1f}" rx="{r:g}" ry="{r:g}" fill="{body}" {line}/>'
    if kind.startswith("ER"):
        out = []

        def bar(d):
            out.append(f'<path d="M {at(d, size / 2)} L {at(d, -size / 2)}" fill="none" {line}/>')
        many = "any" in kind
        if many:
            out.append(f'<path d="M {at(0, size / 2)} L {at(size, 0)} L {at(0, -size / 2)}" fill="none" {line}/>')
        else:
            bar(size * 0.5)
        if kind == "ERmandOne":
            bar(size)
        elif kind == "ERoneToMany":
            bar(size + 2)
        elif kind.startswith("ERzero"):
            r, d = size * 0.4, size * (1.4 if many else 1.0)
            cx, cy = (float(v) for v in at(d, 0).split())
            out.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{r:g}" ry="{r:g}" fill="#ffffff" {line}/>')
        return "".join(out)
    return arrow("classic", tip, back, st, end)


def hops(p, q, done, size):
    """線分 pq が、先に描いた線と交わる点（p からの距離の順）。端に近い交差は跳び越さない"""
    ln = math.dist(p, q)
    out = []
    for a, b in done:
        den = (q[0] - p[0]) * (b[1] - a[1]) - (q[1] - p[1]) * (b[0] - a[0])
        if abs(den) < 1e-6:
            continue
        t = ((a[0] - p[0]) * (b[1] - a[1]) - (a[1] - p[1]) * (b[0] - a[0])) / den
        u = ((a[0] - p[0]) * (q[1] - p[1]) - (a[1] - p[1]) * (q[0] - p[0])) / den
        if size < t * ln < ln - size and 0.01 < u < 0.99 and all(abs(t * ln - o) > size * 1.5 for o in out):
            out.append(t * ln)
    return sorted(out)


def draw_edge(cid, cell, pts, done):
    st = style_of(cell)
    line = pen(st)
    jump = num(st, "jumpSize", 6) / 2 + 1 if st.get("jumpStyle", "none") != "none" else 0
    d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"
    bend = st.get("curved") == "1" and len(pts) > 2
    if bend:   # 折れ点を制御点にした滑らかな線（2次の曲線を3次で書く）
        p = pts[0]
        for i in range(1, len(pts) - 1):
            c = pts[i]
            q = pts[-1] if i == len(pts) - 2 else ((c[0] + pts[i + 1][0]) / 2, (c[1] + pts[i + 1][1]) / 2)
            d += (f" C {p[0] + (c[0] - p[0]) * 2 / 3:.1f} {p[1] + (c[1] - p[1]) * 2 / 3:.1f} "
                  f"{q[0] + (c[0] - q[0]) * 2 / 3:.1f} {q[1] + (c[1] - q[1]) * 2 / 3:.1f} {q[0]:.1f} {q[1]:.1f}")
            p = q
    for p, q in [] if bend else zip(pts, pts[1:]):
        ln = math.dist(p, q) or 1
        ux, uy = (q[0] - p[0]) / ln, (q[1] - p[1]) / ln
        sx, sy = (uy, -ux) if ux >= 0 else (-uy, ux)   # 弧は上（縦の線なら右）へふくらませる
        for t in hops(p, q, done, jump) if jump else []:
            a = (p[0] + ux * (t - jump), p[1] + uy * (t - jump))
            b = (p[0] + ux * (t + jump), p[1] + uy * (t + jump))
            k = jump * 4 / 3
            d += (f" L {a[0]:.1f} {a[1]:.1f} C {a[0] + sx * k:.1f} {a[1] + sy * k:.1f} "
                  f"{b[0] + sx * k:.1f} {b[1] + sy * k:.1f} {b[0]:.1f} {b[1]:.1f}")
        d += f" L {q[0]:.1f} {q[1]:.1f}"
    # check_layout.py は、fill="none" の最初の path を線として読む
    parts = [f'<g data-cell-id="{html.escape(cid)}">', f'<path d="{d}" fill="none" {line}/>']
    for end, kind, tip, back in (("start", st.get("startArrow", "none"), pts[0], pts[1]),
                                 ("end", st.get("endArrow", "classic"), pts[-1], pts[-2])):
        if kind not in ("none", ""):
            parts.append(arrow(kind, tip, back, st, end))
    x, y = label_anchor(pts, cell.find("mxGeometry"))
    parts.append(draw_label(cell, st, (x, y, 0, 0), num(st, "fontSize", 11), wrap=False,
                            bg=st.get("labelBackgroundColor", "#ffffff"))[0])
    parts.append("</g>")
    return "".join(parts)


def render_page(model):
    """戻り値は (SVG, 描けない要素, 近似で描いた所)"""
    cells = cells_of(model)
    rects = abs_rects(cells)
    problems, rough, loose = [], [], []
    routes = {}
    for cid, c in cells.items():
        if c.get("edge") == "1":
            found = edge_points(c, rects, cells)
            if found is None:
                problems.append(f"線「{cid}」に source か target が無い（描かない）")
            else:
                routes[cid] = found[0]
                if found[1]:
                    loose.append(cid)
    body, done, later = [], [], []
    icons = {}
    # XML の順に描く（親は子より先にあるので、枠の上に中の箱が乗る）
    for cid, c in cells.items():
        if c.get("vertex") == "1" and on_line(cells, c):
            later.append(cid)
        elif c.get("vertex") == "1" and cid in rects:
            if "strokeColor=inherit" in (c.get("style") or "") and c.get("parent") in cells:   # 区切り線は親の色で引く
                c.set("style", c.get("style").replace(
                    "strokeColor=inherit", "strokeColor=" + color(style_of(cells[c.get("parent")]), "strokeColor", "#000000")))
            art, lost = draw_vertex(cid, c, rects[cid])
            body.append(art)
            if lost:
                icons.setdefault(lost, []).append(cid)
        elif cid in routes:
            body.append(draw_edge(cid, c, routes[cid], done))
            done += list(zip(routes[cid], routes[cid][1:]))
    for cid in later:   # 線の子（番号の丸と説明、draw.io で線に足した文字）
        c = cells[cid]
        pts, g = routes.get(c.get("parent")), c.find("mxGeometry")
        if pts and g is not None:
            x, y = label_anchor(pts, g)
            w, h = float(g.get("width", 0) or 0), float(g.get("height", 0) or 0)
            if w and h:
                body.append(draw_vertex(cid, c, (x, y, w, h))[0])
            else:   # draw.io で線に足した文字は、大きさを持たない
                st = style_of(c)
                text, _ = draw_label(c, st, (x, y, 0, 0), num(st, "fontSize", 11), wrap=False,
                                     bg=st.get("labelBackgroundColor"))
                body.append(f'<g data-cell-id="{html.escape(cid)}">{text}</g>')
    if loose:
        rough.append(f"線「{'」「'.join(loose)}」は、出入口か経由点が足りないので折れ方を推測して描いた（draw.io では違う所を通ることがある）")
    for shape, ids in icons.items():
        rough.append(f"図形 {shape}（{'・'.join(ids[:3])}{' ほか' if len(ids) > 3 else ''}）は、この画像では四角で代用した（.drawio を draw.io で開けば正しい絵になる）")
    all_pts = [p for pts in routes.values() for p in pts]
    xs = [r[0] for r in rects.values()] + [r[0] + r[2] for r in rects.values()] + [p[0] for p in all_pts]
    ys = [r[1] for r in rects.values()] + [r[1] + r[3] for r in rects.values()] + [p[1] for p in all_pts]
    # 文字（<switch> の <image>）が箱と線の外にはみ出すことがあるので、描く範囲に含める
    for m in re.finditer(r'<image x="([-\d.]+)" y="([-\d.]+)" width="([-\d.]+)" height="([\d.]+)"',
                         re.sub(r'<g transform="rotate.*?</g>', "", "".join(body))):
        bx, by, bw, bh = (float(v) for v in m.groups())
        xs += [bx, bx + bw]
        ys += [by, by + bh]
    if not xs:
        return None, ["描く要素が無い"], []
    minx, miny = min(xs) - MARGIN, min(ys) - MARGIN
    w, h = max(xs) - minx + MARGIN, max(ys) - miny + MARGIN
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
           f'viewBox="{minx:.1f} {miny:.1f} {w:.1f} {h:.1f}">'
           f'<rect x="{minx:.1f}" y="{miny:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#ffffff"/>'
           + "".join(body) + "</svg>")
    return svg, problems, rough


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
    except SystemExit as e:
        return e.code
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
        svg, problems, rough = render_page(model)
        for msg in problems:
            print(f"WARN   p{p}: {msg}", file=sys.stderr)
            status = 1
        for msg in rough:
            print(f"INFO   p{p}: {msg}", file=sys.stderr)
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
