"""diagram_core — 出力先に依存しない作図の土台。同じ図を PowerPoint（図形）と SVG の両方に出す。

    from diagram_core import Canvas, lane_flow, chip, ...   # 部品と型は関数
    c = Canvas(theme="navy")            # 座標はインチ（既定 13.333 x 7.5）、文字は pt
    lane_flow(c, 0.6, 2.15, 12.13, 4.0, steps=[...])
    c.to_pptx(slide)                    # slidekit の Slide（navy_parts.frame() の戻り値）に描く
    svg = c.to_svg(view=(0.6, 2.0, 12.13, 4.3))   # 文字列。HTML やスライドの <svg> に貼る

設計:
- 一番下は5つの基本要素だけ: rect / ellipse / path（M・L・C・Z）/ line / text。
  PowerPoint では path を自由図形（custGeom）で描くので、既定の図形の種類に縛られない。
- 部品（書類・人・目・✓/×・札・担当の帯・現在地…）と型（J〜S）は基本要素の組み合わせ。
- 色は theme の色名。担当の色は OWN（AI=ai, 人=human, 機械=machine）。失敗は warn / accent_soft。
- 依存は標準ライブラリだけ（to_pptx を使うときだけ python-pptx が要る）。
API の一覧は references/diagram-api.md。
"""
import itertools
import json
import math
import os
import re
from html import escape

import textmetrics
from textmetrics import tidy

HERE = os.path.dirname(os.path.abspath(__file__))
THEMES = os.path.normpath(os.path.join(HERE, "..", "assets", "themes"))
OWN = {"AI": ("ai", "ai_soft"), "人": ("human", "human_soft"), "機械": ("machine", "machine_soft")}
DOC_STY = {"w": ("panel", "primary", "primary"), "g": ("primary_soft", "primary", "primary"),
           "h": ("human_soft", "human", "human"), "m": ("machine_soft", "machine", "machine"),
           "a": ("ai_soft", "ai", "ai"), "b": ("accent_soft", "warn", "warn"),
           "d": ("tertiary_soft", "muted", "muted")}


def units(text):
    """表示幅の単位（全角=1、半角=0.62）。BIZ UDPゴシックの太字の英数字に合わせて広めに見積もる。"""
    return sum(1.0 if ord(ch) > 0x2000 else 0.62 for ch in str(text))


def text_w(text, size):
    """1行の文字幅の見積もり（インチ）。複数行は最長の行。"""
    return max(units(ln) for ln in str(text).split("\n")) * size / 72 * 1.06


# ================================================================ Canvas
class Canvas:
    def __init__(self, theme="navy", w=13.333, h=7.5):
        path = theme if str(theme).endswith(".json") else os.path.join(THEMES, f"{theme}.json")
        with open(path, encoding="utf-8") as f:
            t = json.load(f)
        self.colors = t["colors"]
        self.font = t.get("font", "sans-serif")
        self.mono = t.get("mono_font", "BIZ UDGothic")
        self.w, self.h = w, h
        self.ops = []

    def col(self, c):
        if c is None:
            return None
        return self.colors.get(c, c).lstrip("#")

    # ---- 基本要素
    def rect(self, x, y, w, h, fill="panel", line=None, lw=1.25, radius=0.0, dash=False,
             text=None, size=14, color="ink", bold=False, align="center", name=None):
        self.ops.append(dict(k="rect", x=x, y=y, w=w, h=h, fill=fill, line=line, lw=lw, r=radius,
                             dash=dash, text=text, size=size, color=color, bold=bold, align=align, name=name))

    def ellipse(self, cx, cy, w, h=None, fill="primary", line=None, lw=1.25, text=None, size=14,
                color="white", bold=True, name=None):
        h = h or w
        self.ops.append(dict(k="ellipse", x=cx - w / 2, y=cy - h / 2, w=w, h=h, fill=fill, line=line,
                             lw=lw, text=text, size=size, color=color, bold=bold, name=name))

    def path(self, cmds, fill=None, line="primary", lw=1.75, dash=False, head=False, text=None,
             size=14, color="white", bold=True, name=None):
        """cmds = [("M",x,y), ("L",x,y), ("C",x1,y1,x2,y2,x,y), ("Z",)]。閉じた形は fill を付ける。"""
        self.ops.append(dict(k="path", cmds=cmds, fill=fill, line=line, lw=lw, dash=dash, head=head,
                             text=text, size=size, color=color, bold=bold, name=name))

    def line(self, x1, y1, x2, y2, color="primary", lw=1.75, dash=False, head=False, name=None):
        """head=True で塗りの矢じり、head="open" で開いた矢じり（戻り・非同期）。"""
        self.ops.append(dict(k="line", x1=x1, y1=y1, x2=x2, y2=y2, line=color, lw=lw, dash=dash, head=head,
                             name=name))

    def text(self, x, y, w, h, text, size=14, color="ink", bold=False, align="left", valign="top", mono=False,
             name=None, indent=0.0):
        """mono=True で等幅（コード）。theme の mono_font を使う。name は検査で使う図形名（T: で始める）。
        indent は、枠の位置を変えずに文字だけを右へずらす量（インチ）。"""
        self.ops.append(dict(k="text", x=x, y=y, w=w, h=h, text=text, size=size, color=color, bold=bold,
                             align=align, valign=valign, mono=mono, name=name, indent=indent))

    def poly(self, pts, fill="primary", line=None, lw=1.25, text=None, size=14, color="white", bold=True, name=None):
        cmds = [("M",) + tuple(pts[0])] + [("L",) + tuple(p) for p in pts[1:]] + [("Z",)]
        self.path(cmds, fill=fill, line=line, lw=lw, text=text, size=size, color=color, bold=bold, name=name)

    # ---- 出力: PowerPoint
    def to_pptx(self, s):
        """slidekit の Slide に描く。文字は T: の名前で置くので check_deck.py の検査対象になる。"""
        from lxml import etree
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
        from pptx.oxml.ns import qn
        from pptx.util import Inches, Pt
        E = lambda v: int(Inches(v))  # noqa: E731

        def style_line(shp, o):
            if o.get("line") is None:
                shp.line.fill.background()
                return
            shp.line.color.rgb = s.d.rgb(self.col(o["line"]))
            shp.line.width = Pt(o["lw"])
            if o.get("dash"):
                shp.line.dash_style = MSO_LINE_DASH_STYLE.DASH
            if o.get("head"):
                te = etree.SubElement(shp.line._get_or_add_ln(), qn("a:tailEnd"))
                te.set("type", "arrow" if o["head"] == "open" else "triangle"); te.set("w", "med"); te.set("len", "med")

        def style_fill(shp, fill):
            if fill is None:
                shp.fill.background()
            else:
                shp.fill.solid()
                shp.fill.fore_color.rgb = s.d.rgb(self.col(fill))

        def put_text(shp, o, align="center"):
            if o.get("text"):
                one = "\n" not in str(o["text"])
                al = o.get("align", align)
                boxed = o.get("fill") is not None or o.get("line") is not None
                t, pad = fit_text(shp, str(o["text"]), o["size"], o["bold"], al, boxed, 0.04, wrap=not one)
                s._write(shp.text_frame, t, o["size"], self.col(o["color"]), o["bold"], al, "middle", 1.05,
                         margin=(pad, 0.02))
                if one:
                    shp.text_frame.word_wrap = False   # 1行のラベル（ID・札）は途中で折り返さない

        from slidekit import _strip_style, fit_text
        for i, o in enumerate(self.ops):
            k = o["k"]
            if k in ("rect", "ellipse"):
                kind = MSO_SHAPE.OVAL if k == "ellipse" else (MSO_SHAPE.ROUNDED_RECTANGLE if o.get("r") else MSO_SHAPE.RECTANGLE)
                shp = s.shapes.add_shape(kind, E(o["x"]), E(o["y"]), E(o["w"]), E(o["h"]))
                _strip_style(shp)
                if k == "rect" and o.get("r"):
                    shp.adjustments[0] = min(0.5, o["r"] / max(min(o["w"], o["h"]), 0.01))
                style_fill(shp, o["fill"]); style_line(shp, o); put_text(shp, o)
                shp.name = o.get("name") or f"B:dc{i}"
            elif k == "line":
                shp = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, E(o["x1"]), E(o["y1"]), E(o["x2"]), E(o["y2"]))
                _strip_style(shp); style_line(shp, o)
                shp.name = o.get("name") or f"L:dc{i}"
            elif k == "path":
                pts = [(c[j], c[j + 1]) for c in o["cmds"] for j in range(1, len(c), 2)]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                left, top = min(xs), min(ys)
                W, H = max(max(xs) - left, 0.01), max(max(ys) - top, 0.01)
                b = s.shapes.build_freeform(E(left), E(top), scale=1.0)
                b.add_line_segments([(E(left + W), E(top + H))], close=False)
                shp = b.convert_to_shape()
                _strip_style(shp)
                p = shp._element.spPr.find(qn("a:custGeom")).find(qn("a:pathLst")).find(qn("a:path"))
                for ch in list(p):
                    p.remove(ch)
                p.set("w", str(E(W))); p.set("h", str(E(H)))
                tag = {"M": "a:moveTo", "L": "a:lnTo", "C": "a:cubicBezTo", "Z": "a:close"}
                for c in o["cmds"]:
                    el = etree.SubElement(p, qn(tag[c[0]]))
                    for j in range(1, len(c), 2):
                        pt = etree.SubElement(el, qn("a:pt"))
                        pt.set("x", str(E(c[j] - left))); pt.set("y", str(E(c[j + 1] - top)))
                xf = shp._element.spPr.find(qn("a:xfrm"))
                xf.find(qn("a:off")).set("x", str(E(left))); xf.find(qn("a:off")).set("y", str(E(top)))
                xf.find(qn("a:ext")).set("cx", str(E(W))); xf.find(qn("a:ext")).set("cy", str(E(H)))
                style_fill(shp, o["fill"]); style_line(shp, o); put_text(shp, o)
                shp.name = o.get("name") or (f"F:dc{i}" if o["fill"] is None else f"B:dc{i}")
            elif k == "text":
                tb = s.text(o["x"], o["y"], o["w"], o["h"], o["text"], size=o["size"], color=self.col(o["color"]),
                            bold=o["bold"], align=o["align"], valign=o["valign"], name=o.get("name") or f"T:dc{i}",
                            code=bool(o.get("mono")))
                if o["indent"]:
                    tb.text_frame.margin_left += E(o["indent"])
                if o.get("mono"):
                    for p_ in tb.text_frame.paragraphs:
                        for r in p_.runs:
                            for tg in ("a:latin", "a:ea", "a:cs"):
                                el = r._r.get_or_add_rPr().find(qn(tg))
                                if el is not None:
                                    el.set("typeface", textmetrics.UNDERSCORE_MONO if r.text.startswith("_") else self.mono)

    # ---- 出力: SVG
    def to_svg(self, view=None, px_per_in=144, label="図"):
        """SVG の文字列。view=(x, y, w, h) で切り出す範囲（インチ）。1in=144px（16:9 で 1920px 幅）。"""
        from slidekit import _marked      # [[語]]・{{語}} の強調を PPTX と同じに読む
        vx, vy, vw, vh = view or (0, 0, self.w, self.h)
        S = px_per_in
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw*S:.0f} {vh*S:.0f}" '
               f'width="{vw*S:.0f}" height="{vh*S:.0f}" aria-label="{escape(label)}" '
               f'font-family="{escape(self.font)}, sans-serif">']
        heads = sorted({(self.col(o["line"]), o["head"] == "open") for o in self.ops if o.get("head")})
        if heads:
            out.append("<defs>" + "".join(
                f'<marker id="h{c}{"o" if op else ""}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="5.5" '
                f'markerHeight="5.5" orient="auto-start-reverse">'
                + (f'<path d="M0,0 L10,5 L0,10" fill="none" stroke="#{c}" stroke-width="1.6"/>' if op
                   else f'<path d="M0,0 L10,5 L0,10 z" fill="#{c}"/>') + '</marker>' for c, op in heads) + "</defs>")
        X = lambda v: (v - vx) * S  # noqa: E731
        Y = lambda v: (v - vy) * S  # noqa: E731

        def paint(o):
            f = f'fill="#{self.col(o["fill"])}"' if o.get("fill") else 'fill="none"'
            if o.get("line"):
                f += f' stroke="#{self.col(o["line"])}" stroke-width="{o["lw"]*S/72:.2f}" stroke-linejoin="round"'
                if o.get("dash"):
                    f += f' stroke-dasharray="{o["lw"]*S/72*4:.1f} {o["lw"]*S/72*3:.1f}"'
                if o.get("head"):
                    f += f' marker-end="url(#h{self.col(o["line"])}{"o" if o["head"] == "open" else ""})"'
            return f

        def txt(x, y, w, h, text, size, color, bold, align="center", valign="middle", mono=False, boxed=True):
            if mono:
                lines = wrap(str(text), w - 0.08, size)
            elif boxed and "\n" not in str(text):
                lines = [str(text)]      # 箱の中の1行のラベルは PowerPoint と同じく折り返さない
            else:
                lines = textmetrics.wrap_lines(tidy(str(text), size, w - 0.08, bold), size, w - 0.08, bold)
            fs = size * S / 72
            lh = fs * 1.2
            total = lh * len(lines)
            top = {"top": Y(y) + 0.03 * S, "middle": Y(y) + (h * S - total) / 2,
                   "bottom": Y(y) + h * S - total}[valign]
            ax = {"left": X(x) + 0.05 * S, "center": X(x + w / 2), "right": X(x + w) - 0.05 * S}[align]
            anchor = {"left": "start", "center": "middle", "right": "end"}[align]
            fam = f' font-family="{escape(self.mono)}, monospace" xml:space="preserve"' if mono else ""
            us = lambda t: re.sub("_+", r'<tspan font-family="Segoe UI, sans-serif">\g<0></tspan>', escape(t))  # noqa: E731
            r = [f'<text font-size="{fs:.1f}" fill="#{self.col(color)}" font-weight="{700 if bold else 400}" '
                 f'text-anchor="{anchor}"{fam}>']
            for n, ln in enumerate(lines):
                body = escape(ln) if mono else "".join(
                    f'<tspan fill="#{self.col(o["color"])}" font-weight="700">{us(t)}</tspan>' if o else us(t) for t, o in _marked(ln))
                r.append(f'<tspan x="{ax:.1f}" y="{top + lh * n + fs * 0.92:.1f}">{body}</tspan>')
            return "".join(r) + "</text>"

        for o in self.ops:
            k = o["k"]
            if k == "rect":
                out.append(f'<rect x="{X(o["x"]):.1f}" y="{Y(o["y"]):.1f}" width="{o["w"]*S:.1f}" height="{o["h"]*S:.1f}" '
                           f'rx="{o["r"]*S:.1f}" {paint(o)}/>')
            elif k == "ellipse":
                out.append(f'<ellipse cx="{X(o["x"]+o["w"]/2):.1f}" cy="{Y(o["y"]+o["h"]/2):.1f}" rx="{o["w"]*S/2:.1f}" '
                           f'ry="{o["h"]*S/2:.1f}" {paint(o)}/>')
            elif k == "line":
                out.append(f'<line x1="{X(o["x1"]):.1f}" y1="{Y(o["y1"]):.1f}" x2="{X(o["x2"]):.1f}" y2="{Y(o["y2"]):.1f}" {paint(o)}/>')
            elif k == "path":
                d = []
                for c in o["cmds"]:
                    d.append(c[0] + " ".join(f"{X(c[j]):.1f},{Y(c[j+1]):.1f}" for j in range(1, len(c), 2)))
                out.append(f'<path d="{" ".join(d)}" {paint(o)}/>')
            if k in ("rect", "ellipse") and o.get("text"):
                out.append(txt(o["x"], o["y"], o["w"], o["h"], o["text"], o["size"], o["color"], o["bold"], o.get("align", "center")))
            elif k == "path" and o.get("text"):
                pts = [(c[j], c[j + 1]) for c in o["cmds"] for j in range(1, len(c), 2)]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                out.append(txt(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), o["text"], o["size"], o["color"], o["bold"]))
            elif k == "text":
                out.append(txt(o["x"] + o["indent"], o["y"], o["w"] - o["indent"], o["h"], o["text"], o["size"], o["color"], o["bold"], o["align"],
                               o["valign"], o.get("mono", False), boxed=False))
        out.append("</svg>")
        return "".join(out)


def wrap(text, w, size):
    """SVG の等幅の文字（コード）用の折り返し（PowerPoint は自分で折り返す）。明示の改行を優先し、幅を超えたら文字単位で折る。"""
    lines = []
    lim = max(w * 72 / size / 1.06, 1)
    for para in str(text).split("\n"):
        cur, u = "", 0.0
        for ch in para:
            cu = 1.0 if ord(ch) > 0x2000 else 0.62
            if u + cu > lim and cur:
                lines.append(cur); cur, u = "", 0.0
            cur += ch; u += cu
        lines.append(cur)
    return lines


# ================================================================ 部品
def box(c, x, y, w, h, text="", fill="panel", line="primary", lw=1.5, radius=0.08, size=14, color="ink", bold=True, dash=False):
    c.rect(x, y, w, h, fill=fill, line=line, lw=lw, radius=radius, dash=dash, text=text, size=size, color=color, bold=bold)
    return (x, y, w, h)


def arrow_to(c, x1, y1, x2, y2, color="primary", lw=1.75, dash=False):
    c.line(x1, y1, x2, y2, color=color, lw=lw, dash=dash, head=True)


def curve(c, x1, y1, x2, y2, color="primary", lw=1.75, head=True, dash=False, bend=0.5):
    """横向きに膨らむ曲線の矢印（分解・集約）。"""
    dx = (x2 - x1) * bend
    c.path([("M", x1, y1), ("C", x1 + dx, y1, x2 - dx, y2, x2, y2)], line=color, lw=lw, head=head, dash=dash)


def elbow(c, pts, color="primary", lw=1.75, dash=False, head=True):
    """折れ線の矢印。差し戻しは dash=True で下を通す。"""
    c.path([("M",) + tuple(pts[0])] + [("L",) + tuple(p) for p in pts[1:]], line=color, lw=lw, dash=dash, head=head)


def _ends(a, b, gap=0.04):
    """箱 a の縁から箱 b の縁へ引く矢印の両端。"""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2
    if (bx >= ax + aw or bx + bw <= ax) and abs(bcy - acy) < (ah + bh) / 4:
        return ((ax + aw + gap, acy), (bx - gap, bcy)) if bcx > acx else ((ax - gap, acy), (bx + bw + gap, bcy))
    if bx >= ax + aw or bx + bw <= ax:
        sx = 1 if bcx > acx else -1
        if bcy < acy:
            return (acx + sx * aw / 4, ay - gap), (bcx - sx * bw / 4, by + bh + gap)
        return (acx + sx * aw / 4, ay + ah + gap), (bcx - sx * bw / 4, by - gap)
    return ((acx, ay + ah + gap), (bcx, by - gap)) if bcy > acy else ((acx, ay - gap), (bcx, by + bh + gap))


def link(c, a, b, color="primary", lw=1.75, gap=0.04, dash=False):
    """箱 a の縁から箱 b の縁へ矢印。線の中点を返す（受け渡す物を置く用）。"""
    p1, p2 = _ends(a, b, gap)
    arrow_to(c, p1[0], p1[1], p2[0], p2[1], color, lw, dash)
    return (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2


def _hit(pts, r, m=0.03):
    """縦横の線だけの折れ線 pts（2点なら、その2点を角にした四角）が、四角 r = (左, 上, 右, 下) に掛かるか。"""
    return any(min(a[0], b[0]) < r[2] + m and max(a[0], b[0]) > r[0] - m and min(a[1], b[1]) < r[3] + m and max(a[1], b[1]) > r[1] - m
               for a, b in zip(pts, pts[1:]))


def _chip_w(text, size=12):
    return text_w(text, size) * 1.1 + 0.34


def chip(c, x, y, text, fill="primary", color="white", size=12, h=None, line=None, anchor="left"):
    """文字幅に合わせた札。幅を返す。"""
    h = h or size / 72 * 1.8
    w = _chip_w(text, size)
    x = x - w / 2 if anchor == "center" else (x - w if anchor == "right" else x)
    c.rect(x, y, w, h, fill=fill, line=line, lw=1.25, radius=h / 2, text=text, size=size, color=color, bold=True)
    return w


def doc(c, x, y, w, h, title=None, sub=None, st="w", size=14, bars=0, center=False, lw=1.75):
    """書類の形（右上が折れた紙）。"""
    fill, line, col = DOC_STY[st]
    f = min(0.2, w / 3, h / 3)
    c.poly([(x, y), (x + w - f, y), (x + w, y + f), (x + w, y + h), (x, y + h)], fill=fill, line=line, lw=lw)
    c.path([("M", x + w - f, y), ("L", x + w - f, y + f), ("L", x + w, y + f)], line=line, lw=lw)
    ty = y + 0.08
    if title:
        if center:
            c.text(x + 0.08, y + h * 0.16, w - 0.16, 0.45, title, size + 4, col, True, "center", "middle")
        else:
            c.text(x + 0.12, ty, w - f - 0.14, 0.36, title, size, col, True)
            ty += 0.4
    if sub:
        if center:
            c.text(x + 0.08, y + h * 0.16 + 0.48, w - 0.16, 0.6, sub, size - 1, "sub", False, "center")
        else:
            c.text(x + 0.12, ty, w - 0.24, min(0.62, y + h - ty - 0.05), sub, size - 1, "sub")
            ty += 0.62
    for i in range(bars):
        by = ty + 0.06 + i * 0.13
        if by + 0.05 > y + h - 0.06:
            break
        c.rect(x + 0.14, by, (w - 0.3) * (0.55 + 0.4 * ((i * 37) % 10) / 10), 0.05, fill="rule")


def doc_icon(c, cx, cy, w=0.42, h=0.52, st="w", label=None, size=12, lcolor="ink"):
    """小さな書類アイコン＋下にラベル。"""
    fill, line, _ = DOC_STY[st]
    x, y, f = cx - w / 2, cy - h / 2, w * 0.3
    c.poly([(x, y), (x + w - f, y), (x + w, y + f), (x + w, y + h), (x, y + h)], fill=fill, line=line, lw=1.5)
    c.path([("M", x + w - f, y), ("L", x + w - f, y + f), ("L", x + w, y + f)], line=line, lw=1.5)
    for i in range(2):
        c.rect(x + 0.07, y + h * 0.42 + i * 0.1, (w - 0.18) * (1 - 0.3 * i), 0.04, fill=line)
    if label:
        n = label.count("\n") + 1
        c.text(cx - 0.8, y + h + 0.02, 1.6, 0.25 * n + 0.06, label, size, lcolor, True, "center")


def person(c, cx, cy, size=0.5, color="human"):
    """人（頭の丸＋上が丸い胴）。"""
    c.ellipse(cx, cy - size * 0.27, size * 0.42, fill=color)
    w, h, r = size * 0.76, size * 0.48, size * 0.3
    x, y = cx - w / 2, cy - size * 0.02
    c.path([("M", x, y + h), ("L", x, y + r), ("C", x, y, x, y, x + r, y), ("L", x + w - r, y),
            ("C", x + w, y, x + w, y, x + w, y + r), ("L", x + w, y + h), ("Z",)], fill=color, line=None)


def eye(c, cx, cy, w=0.55, color="human"):
    """目（「人が見る」の印）。"""
    c.ellipse(cx, cy, w, w * 0.44, fill="panel", line=color, lw=2)
    c.ellipse(cx, cy, w * 0.28, fill=color)


def mark(c, cx, cy, kind="ok", d=0.32, color=None):
    """✓（ok）/ ×（ng）の丸。色だけでなく形でも区別する。"""
    col = color or ("machine" if kind == "ok" else "warn")
    c.ellipse(cx, cy, d, fill=col)
    r, lw = d / 2, max(1.5, d * 9)
    if kind == "ok":
        c.path([("M", cx - r * 0.45, cy + r * 0.02), ("L", cx - r * 0.12, cy + r * 0.38), ("L", cx + r * 0.5, cy - r * 0.35)],
               line="white", lw=lw)
    else:
        k = r * 0.38
        c.line(cx - k, cy - k, cx + k, cy + k, "white", lw)
        c.line(cx + k, cy - k, cx - k, cy + k, "white", lw)


def chevron(c, x, y, w, h, text="", fill="primary_soft", line="primary", color="primary", size=14, first=False):
    """矢羽根（段階）。first=True で左端を平らに。"""
    t = h * 0.35
    pts = [(x, y), (x + w - t, y), (x + w, y + h / 2), (x + w - t, y + h), (x, y + h)]
    if not first:
        pts.append((x + t, y + h / 2))
    c.poly(pts, fill=fill, line=line, lw=1.25, text=text, size=size, color=color)


def lanes(c, x, y, w, h, names=(("人", "人"), ("AI", "AI"), ("機械", "機械")), gap=0.08, label_w=0.75, size=16):
    """担当の帯。{表示名: 中心 y} を返す。"""
    n = len(names)
    lh = (h - gap * (n - 1)) / n
    ys = {}
    for i, (lab, key) in enumerate(names):
        col, soft = OWN[key]
        ly = y + i * (lh + gap)
        c.rect(x, ly, w, lh, fill=soft, radius=0.08)
        c.text(x + 0.08, ly, label_w, lh, lab, size, col, True, "center", "middle")
        ys[lab] = ly + lh / 2
    return ys


def stepmap(c, steps, cur, x_right=12.733, y=0.3, cw=1.12, size=12):
    """現在地マップ。steps=[(担当, 名前)]、cur は 1 始まり（0 で強調なし）。"""
    gap = 0.05
    x0 = x_right - len(steps) * cw - (len(steps) - 1) * gap
    for i, (o, name) in enumerate(steps, 1):
        col, soft = OWN[o]
        on = i == cur
        c.rect(x0 + (i - 1) * (cw + gap), y, cw, 0.4, fill=col if on else soft, line=col, lw=1, radius=0.05,
               text=f"{i} {name}", size=size, color="white" if on else col, bold=True)


def code_block(c, x, y, w, title, lines, hl=None, size=12, line_h=None, mark_w=None):
    """コードの抜粋。lines=[文字列]、hl={行番号(0始まり): "link"|"bad"} で行を帯で強調する。
    行の中心 y のリストと枠 (x, y, w, h) を返す（表の行と線で結ぶ用）。字下げは全角/半角スペースのまま残る。"""
    lh = line_h or size / 72 * 1.55
    h = 0.5 + lh * len(lines) + 0.15
    c.rect(x, y, w, h, fill="primary_dark", radius=0.1)
    if title:
        c.text(x + 0.18, y + 0.08, w - 0.36, 0.3, title, size - 1, "tertiary", True)
    ys = []
    for i, ln in enumerate(lines):
        ly = y + 0.45 + i * lh
        kind = (hl or {}).get(i)
        if kind:
            c.rect(x + 0.08, ly, (mark_w or w - 0.16), lh, fill="primary_mid" if kind == "link" else "warn", radius=0.03)
        c.text(x + 0.18, ly, w - 0.3, lh, ln.replace(" ", "\u00a0"), size,
               "accent_soft" if kind else "primary_soft", False, "left", "middle", mono=True)
        ys.append(ly + lh / 2)
    return ys, (x, y, w, h)


# ================================================================ 型 J〜S
def _detours(A, B, top, bottom):
    """箱 A の上か下から出て箱 B の上か下へ戻る折れ線の候補を、短い順に返す。top・bottom = 帯の上端・下端を通す高さ。"""
    out, cb = [], B[0] + B[2] / 2
    for yy in (max(A[1] + A[3], B[1] + B[3]) + 0.22, bottom, min(A[1], B[1]) - 0.22, top):
        ya, yb = (A[1] + A[3] + 0.03, B[1] + B[3] + 0.05) if yy > A[1] else (A[1] - 0.03, B[1] - 0.05)
        out += [[(xa, ya), (xa, yy), (cb, yy), (cb, yb)] for xa in (A[0] + A[2] * 0.3, A[0] + A[2] / 2)]
    return sorted(out, key=lambda p: sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(p, p[1:])))


def lane_flow(c, x, y, w, h, steps, artifacts=(), inputs=None, output=None, loop=None,
              lane_names=(("人", "人"), ("AI", "AI"), ("機械", "機械")), size=13):
    """J 全体像。steps=[(担当, 名前)]、artifacts=[(名前, 様式)] は工程 i→i+1 の線の途中、
    inputs=(ラベル, 様式)、output=文字、loop=(戻り元, 戻り先, ラベル)。工程の箱のリストを返す。"""
    ys = lanes(c, x, y, w, h, lane_names)
    n = len(steps)
    lane_h = (h - 0.08 * (len(lane_names) - 1)) / len(lane_names)
    left, right, bh = x + 0.8 + (0.95 if inputs else 0), 0.08, min(0.8, lane_h - 0.3)
    ow, oh = 1.3, 0.62
    beside = output and ys[steps[-1][0]] + bh / 2 + 0.3 > y + h - oh - 0.12      # 最後の工程が一番下の帯なら、成果物は右に並べる
    if beside:
        ow = min(ow, text_w(output, 13) + 0.36)
        right = ow + 0.46
    colw = (x + w - right - left) / n
    bw = min(1.8, colw - 0.2)
    boxes = []
    for i, (o, name) in enumerate(steps):
        col, _ = OWN[dict(lane_names)[o]]
        boxes.append(box(c, left + colw * i + (colw - bw) / 2, ys[o] - bh / 2, bw, bh, name, line=col, lw=2.25,
                         size=size, color=col))
    if inputs:
        lab, st = inputs
        ic = boxes[0][1] + bh / 2 - 0.08
        doc_icon(c, x + 1.2, ic, st=st, label=lab)
        arrow_to(c, x + 1.45, ic, boxes[0][0] - 0.05, ic)
    L = boxes[-1]
    ox, oy = x + w - ow - 0.12, L[1] + (bh - oh) / 2 if beside else y + h - oh - 0.12
    # 差し戻しの線の道と、書類の札の左右を、重なりが一番少ない組にする。重ならなければいつもの道・札は右
    mids = [tuple((p + q) / 2 for p, q in zip(*_ends(a, b))) for a, b in zip(boxes, boxes[1:])]
    docs = {i: _chip_w(artifacts[i][0]) for i in range(min(n - 1, len(artifacts))) if artifacts[i]}      # 線の番号 → 札の幅
    solid = [(p, q, p + r, q + s) for p, q, r, s in boxes + ([(ox, oy, ow, oh)] if output else [])]
    solid += [(mids[i][0] - 0.17, mids[i][1] - 0.21, mids[i][0] + 0.17, mids[i][1] + 0.21) for i in docs]

    def cards(left):
        at = [(mids[i][0] + (-0.22 - docs[i] if v else 0.22), mids[i][1] - 0.14) for i, v in zip(docs, left)]
        return [(p, q, p + docs[i], q + 0.3) for i, (p, q) in zip(docs, at)]

    def clash(route, left):
        cs = cards(left)
        return (sum(_hit(route, r) for r in solid + cs)
                + sum(_hit([p[:2], p[2:]], r) for k, p in enumerate(cs) for r in solid + cs[k + 1:]))
    routes = [[]]
    if loop:
        A, B = boxes[loop[0] - 1], boxes[loop[1] - 1]
        cb, ya = B[0] + B[2] / 2, A[1] + A[3] * 0.7
        side = A[1] > B[1] + B[3]
        usual = _detours(A, B, 0, 0)
        usual = [(A[0] - 0.03, ya), (cb, ya), (cb, B[1] + B[3] + 0.05)] if side else next(
            p for p in usual if p[1] == (A[0] + A[2] * 0.3, max(A[1] + A[3], B[1] + B[3]) + 0.22))
        routes = [usual] + _detours(A, B, min(ys.values()) - bh / 2 - 0.22, max(ys.values()) + bh / 2 + 0.22)
    lefts = list(itertools.product((False, True), repeat=len(docs))) if len(docs) < 10 else [(False,) * len(docs)]
    k, left = min(((k, v) for k in range(len(routes)) for v in lefts),
                  key=lambda t: (clash(routes[t[0]], t[1]), t[0], sum(t[1])))
    route, cs = routes[k], dict(zip(docs, cards(left)))
    for i in range(n - 1):
        mx, my = link(c, boxes[i], boxes[i + 1])
        if i in docs:
            lab, st = artifacts[i]
            doc_icon(c, mx, my, 0.34, 0.42, st=st)
            col = DOC_STY[st][1]
            chip(c, cs[i][0], my - 0.14, lab, fill="panel", color=col, line=col)
    if loop:
        lab, tw, ly = loop[2], _chip_w(loop[2]), route[-2][1]
        elbow(c, route, color="warn", dash=True)
        side = side and k == 0
        x0, below = (A[0] - 0.12 - tw, ly + 0.06) if side else ((A[0] + cb - tw) / 2, ly + 0.02)
        lo, hi = sorted((route[-2][0], route[-3][0]))
        spots = [x0] + sorted((lo + 0.1 * j for j in range(1, int((hi - lo - tw) / 0.1))), key=lambda v: abs(v - x0))
        heights = [below, ly - 0.15, ly - 0.34] if below + 0.3 < y + h + 0.1 else [ly - 0.15]      # 線の下・線に重ねる・線の上
        free = ((v, t) for t in heights for v in spots
                if not any(_hit([(v, t), (v + tw, t + 0.3)], r) for r in solid + list(cs.values())))
        x0, t0 = next(free, (x0, below))
        chip(c, x0, t0, lab, fill="accent_soft", color="warn", line="warn")
    if output:
        if beside:
            arrow_to(c, L[0] + bw + 0.04, L[1] + bh / 2, ox - 0.04, L[1] + bh / 2)
        else:
            ax = max(L[0] + L[2] * 0.75, ox + 0.2)
            arrow_to(c, ax, L[1] + L[3] + 0.04, ax, oy - 0.04)
        box(c, ox, oy, ow, oh, output, fill="primary", line=None, size=13, color="white")
    return boxes


def match(c, x, y, w, left, right, left_title="", right_title="", left_sub="", right_sub="",
          row_h=0.42, gap=0.1, miss_label="相手がいない", size=14):
    """K 照合。left=[ID]、right=[(ID|None, 説明, "ok"|"ng:札の文字")]。左だけの ID に ×。"""
    lw, rw = 1.45, 4.4
    if left_title:
        c.text(x, y, 4, 0.34, left_title, size + 1, "human", True)
        c.text(x, y + 0.32, 4, 0.3, left_sub, 12, "sub")
    if right_title:
        c.text(x + w - 5, y, 5, 0.34, right_title, size + 1, "primary", True, "right")
        c.text(x + w - 5, y + 0.32, 5, 0.3, right_sub, 12, "sub", False, "right")
    y0 = y + 0.8
    ly, ry = {}, {}
    for i, idv in enumerate(left):
        yy = y0 + i * (row_h + gap)
        box(c, x, yy, lw, row_h, idv, fill="human_soft", line="human", radius=row_h / 2, size=size, color="human")
        ly[idv] = yy + row_h / 2
    rx = x + w - rw
    rgap = gap + (len(left) - len(right)) * (row_h + gap) / max(len(right), 1) * 0.5
    for i, (idv, desc, st) in enumerate(right):
        yy = y0 + i * (row_h + rgap)
        ok = st == "ok"
        c.rect(rx, yy, rw, row_h, fill="panel", line="primary" if ok else "warn", lw=1.5, radius=0.06,
               text=desc, size=12, color="ink", align="left")
        chip(c, rx - 0.1, yy + (row_h - 0.36) / 2, idv if ok else st.split(":", 1)[-1], fill="primary" if ok else "warn",
             h=0.36, anchor="right")
        if ok:
            ry[idv] = yy + row_h / 2
    tag_x = rx - 1.3
    for idv in left:
        if idv in ry:
            c.line(x + lw + 0.04, ly[idv], tag_x - 0.05, ry[idv], "machine", 2)
            mark(c, (x + lw + tag_x) / 2, (ly[idv] + ry[idv]) / 2, "ok", 0.26)
        else:
            c.line(x + lw + 0.04, ly[idv], x + lw + 0.6, ly[idv], "warn", 1.5, dash=True)
            mark(c, x + lw + 0.75, ly[idv], "ng", 0.26)
    miss = [i for i in left if i not in ry]
    if miss and miss_label:
        chip(c, x + lw + 1.0, ly[miss[len(miss) // 2]] - 0.18, miss_label, fill="accent_soft", color="warn", size=13,
             h=0.36, line="warn")


def sieve(c, x, y, w, h, kinds, stages, size=13):
    """L ふるい。kinds=[(項目, 担当キー)]、stages=[(担当キー, 見出し, 補足)]。"""
    kw = 2.55
    c.text(x, y, kw, 0.3, "とらえる対象", 12, "sub", True)
    rh = min(0.46, (h - 0.4) / len(kinds) - 0.08)
    for i, (t, key) in enumerate(kinds):
        yy = y + 0.38 + i * (rh + 0.08)
        c.rect(x, yy, kw, rh, fill="panel", line="rule", lw=1, radius=0.06)
        c.ellipse(x + 0.2, yy + rh / 2, 0.14, fill=OWN[key][0])
        c.text(x + 0.35, yy, kw - 0.4, rh, t, size - 1, "ink", True, "left", "middle")
    n, gap = len(stages), 0.3
    sx0 = x + kw + 0.45
    sw = (x + w - sx0 - gap * (n - 1)) / n
    arrow_to(c, x + kw + 0.06, y + h / 2, sx0 - 0.06, y + h / 2)
    for j, (key, head, note) in enumerate(stages):
        col, soft = OWN[key]
        xx = sx0 + j * (sw + gap)
        c.rect(xx, y, sw, h, fill=soft, line=col, lw=2, radius=0.12)
        c.text(xx + 0.15, y + 0.08, sw - 0.3, 0.36, head, size + 2, col, True)
        c.text(xx + 0.15, y + 0.44, sw - 0.3, 0.3, note, 12, "sub")
        for k, t in enumerate([t for t, kk in kinds if kk == key]):
            yy = y + 0.85 + k * (rh + 0.1)
            c.rect(xx + 0.15, yy, sw - 0.3, rh, fill="panel", line=col, lw=1.5, radius=0.06)
            mark(c, xx + 0.36, yy + rh / 2, "ok", 0.24, color=col)
            c.text(xx + 0.55, yy, sw - 0.75, rh, t, size - 1, "ink", True, "left", "middle")
        if j < n - 1:
            arrow_to(c, xx + sw + 0.04, y + h / 2, xx + sw + gap - 0.04, y + h / 2, "muted", 1.5)


def lamps(c, x, y, w, items, title=None, key="機械", results=None, size=14):
    """M ランプ。results=None で仕組み（枠に丸いランプ）、[("ok"|"ng", 理由)] で結果の行。枠を返す。"""
    col, soft = OWN[key]
    if results is None:
        h = 2.05
        c.rect(x, y, w, h, fill=soft, line=col, lw=2, radius=0.14)
        if title:
            c.text(x + 0.2, y + 0.1, w - 0.4, 0.36, title, size + 2, col, True)
        cw = (w - 0.4) / len(items)
        for i, (sym, lab) in enumerate(items):
            cx = x + 0.2 + cw * (i + 0.5)
            c.ellipse(cx, y + 0.95, 0.62, fill="panel", line=col, lw=2.5, text=sym, size=size, color=col)
            c.text(cx - cw / 2, y + 1.32, cw, 0.62, lab, size - 1, "ink", True, "center")
        return (x, y, w, h)
    rh, gap = 0.56, 0.12
    for i, ((sym, lab), (st, why)) in enumerate(zip(items, results)):
        yy = y + i * (rh + gap)
        ok = st == "ok"
        c.rect(x, yy, w, rh, fill=soft if ok else "accent_soft", line=col if ok else "warn", lw=1.5, radius=0.08)
        mark(c, x + 0.3, yy + rh / 2, "ok" if ok else "ng", 0.32)
        c.text(x + 0.55, yy, 2.6, rh, f"{sym} {lab}", size, "primary", True, "left", "middle")
        chip(c, x + 3.2, yy + (rh - 0.34) / 2, "PASS" if ok else "FAIL", fill=col if ok else "warn", h=0.34)
        if why:
            c.text(x + 4.05, yy, w - 4.15, rh, why, size - 1, "ink", False, "left", "middle")
    return (x, y, w, len(items) * (rh + gap) - gap)


def gauge(c, x, y, levels, level, w=1.6, seg_h=0.32, gap=0.06, key="AI", note=None, size=12):
    """N メーター。levels は下から順、level は 0 始まり（None で「設定なし」）。"""
    col, _ = OWN[key]
    n = len(levels)
    if level is None:
        c.rect(x, y, w, n * (seg_h + gap), fill="tertiary_soft", radius=0.08, text=note or "設定なし", size=size + 1,
               color="muted", bold=True)
        return
    for k in range(n):
        yy = y + (n - 1 - k) * (seg_h + gap)
        c.rect(x, yy, 0.5, seg_h, fill=col if k <= level else "panel", line=col, lw=1.25, radius=0.05)
        c.text(x + 0.58, yy - 0.02, w - 0.58, seg_h + 0.04, levels[k], size, col if k == level else "muted",
               k == level, "left", "middle")
    chip(c, x + w / 2, y + n * (seg_h + gap) + 0.06, levels[level], size=size + 1, anchor="center")
    if note:
        c.text(x - 0.2, y + n * (seg_h + gap) + 0.5, w + 0.4, 0.8, note, size, "ink", False, "center")


def branch(c, x, y, w, question, options, size=14, opt_h=0.62):
    """O 分かれ道。options=[(答え, 進み先, 様式)]、様式 b は注意が要る進み先。下端の y を返す。"""
    qh = 0.55
    c.poly([(x, y + qh / 2), (x + 0.25, y), (x + w - 0.25, y), (x + w, y + qh / 2), (x + w - 0.25, y + qh),
            (x + 0.25, y + qh)], fill="primary", text=question, size=size)
    n, gap = len(options), 0.15
    ow = (w - gap * (n - 1)) / n
    yj = y + qh + 0.18
    c.line(x + w / 2, y + qh, x + w / 2, yj, "primary", 1.5)
    if n > 1:
        c.line(x + ow / 2, yj, x + w - ow / 2, yj, "primary", 1.5)
    for i, (ans, dest, st) in enumerate(options):
        cx = x + i * (ow + gap) + ow / 2
        arrow_to(c, cx, yj, cx, yj + 0.32, lw=1.5)
        if ans:
            c.text(cx + 0.05, yj, ow / 2 - 0.05, 0.3, ans, 12, "primary", True)
        fill, line, col = DOC_STY[st]
        box(c, x + i * (ow + gap), yj + 0.36, ow, opt_h, dest, fill=fill, line=line, size=size - 1, color=col)
    return yj + 0.36 + opt_h


def cycle(c, cx, cy, r, nodes, center=None, d=1.15, size=12):
    """P 輪。nodes=[(担当キー, 文字)]。人の工程は塗り。"""
    c.ellipse(cx, cy, r * 2, fill=None, line="rule", lw=2)
    n = len(nodes)
    for i, (key, t) in enumerate(nodes):
        a = -math.pi / 2 + i * 2 * math.pi / n
        col, soft = OWN[key]
        human = key == "人"
        c.ellipse(cx + r * math.cos(a), cy + r * math.sin(a), d, fill=col if human else soft, line=col, lw=2,
                  text=t, size=size, color="white" if human else col)
    if center:
        c.text(cx - r * 0.7, cy - 0.5, r * 1.4, 1.0, center, size + 2, "human", True, "center", "middle")


def fanout(c, sources, targets, color_of=None, lw=1.5):
    """Q 分解。sources={名前: 箱}、targets=[(元の名前, 箱)]。元の右端 → 先の左端を曲線で。"""
    for src, b in targets:
        a = sources[src]
        curve(c, a[0] + a[2] + 0.03, a[1] + a[3] / 2, b[0] - 0.05, b[1] + b[3] / 2,
              color=(color_of or {}).get(src, "primary"), lw=lw)


def phases(c, x, y, w, h, steps, bands, switch=None, size=14):
    """R 段階と範囲の推移。steps=[(見出し, 補足)] を矢羽根で並べ、その下に帯を描く。
    bands=[(ラベル, 色キー（OWN か色名）, [各段の境目での太さ 0〜1 を len(steps)+1 個])]
    太さが変わる区間は台形でつながる。switch=(段の番号 1 始まり, ラベル) で切り替えの縦線。"""
    n = len(steps)
    cw, ch = w / n, 0.78
    for i, (t, sub) in enumerate(steps):
        last = i == n - 1
        chevron(c, x + i * cw, y, cw - 0.04, ch, "", fill="primary" if last else "primary_soft",
                line="primary", first=i == 0)
        col = "white" if last else "primary"
        c.text(x + i * cw + 0.38, y + 0.06, cw - 0.75, 0.36, f"{i + 1}  {t}", size, col, True)
        c.text(x + i * cw + 0.38, y + 0.4, cw - 0.75, 0.32, sub, size - 2, "white" if last else "sub")
    by = y + ch + 0.25
    bh = (y + h - by - 0.2 * (len(bands) - 1)) / len(bands)
    for j, (lab, key, prof) in enumerate(bands):
        col, soft = OWN.get(key, (key, key + "_soft" if not key.endswith("_soft") else key))
        top = by + j * (bh + 0.2)
        mid = top + bh / 2 + 0.12
        pts_top, pts_bot = [], []
        for i, v in enumerate(prof):
            xx = x + i * cw
            half = (bh - 0.32) * v / 2
            pts_top.append((xx, mid - half)); pts_bot.append((xx, mid + half))
        c.text(x, top - 0.02, 5, 0.3, lab, size - 1, col, True)
        c.poly(pts_top + pts_bot[::-1], fill=soft, line=col, lw=1.5)
    if switch:
        k, lab = switch
        sx = x + (k - 1) * cw + cw * 0.35
        c.line(sx, y + ch + 0.05, sx, y + h, "primary", 1.5, dash=True)
        near = sx - 0.08 - _chip_w(lab) < x      # 線の左に入らなければ右に置く
        chip(c, sx + (0.08 if near else -0.08), mid - 0.17, lab, size=12, anchor="left" if near else "right")      # いちばん下の帯の中央



# ================================================================ 型 S シーケンス
SEQ_KINDS = ("call", "async", "ret", "self", "ref", "gap")


def _split_camel(name):
    """改行の無い長い名前を、真ん中に近い単語の切れ目（大文字・_・空白）で2行にする。"""
    cuts = [i for i in range(1, len(name)) if name[i].isupper() and name[i - 1].islower()
            or name[i - 1] in "_ "]
    if not cuts:
        return name
    i = min(cuts, key=lambda k: abs(k - len(name) / 2))
    return name[:i].rstrip("_ ") + "\n" + name[i:]


def _tag(c, x, y, text, h, size=11):
    """フレームの左上の札（五角形）。幅を返す。"""
    w = text_w(text, size) + 0.2
    c.poly([(x, y), (x + w, y), (x + w, y + h * 0.6), (x + w - 0.08, y + h), (x, y + h)],
           fill="primary", text=text, size=size, color="white")
    return w


def _cut_lifeline(c, k):
    """ライフライン（c.ops[k] の縦線）を、文字に重なる所だけ空けた1本の点線に替える。"""
    v, top, bot = (c.ops[k][n] for n in ("x1", "y1", "y2"))
    holes, cmds = [], []
    for o in c.ops[k:]:
        if o["k"] != "text":
            continue
        face = "BIZ UDGothic" if o["mono"] else textmetrics.FACE
        tw = max(textmetrics.text_w(ln, o["size"], o["bold"], face) for ln in str(o["text"]).split("\n"))
        x0 = o["x"] + 0.06 + o["indent"] if o["align"] == "left" else o["x"] + (o["w"] - tw) / 2
        th = o["size"] / 72 * 1.25
        y0 = o["y"] + (o["h"] - th) / 2 if o["valign"] == "middle" else o["y"] + o["h"] - th - 0.03
        if x0 - 0.03 < v < x0 + tw + 0.03 and y0 < bot and y0 + th > top:
            holes.append((y0, y0 + th))
    for a, b in sorted(holes) + [(bot, bot)]:
        if a > top + 0.02:
            cmds += [("M", v, top), ("L", v, a)]
        top = max(top, b)
    if holes and cmds:
        c.path(cmds, line="muted", lw=1, dash=True)
        c.ops[k] = dict(c.ops.pop(), name=f"L:dc{k}")      # 図形の数と名前は変えない（diff_deck.py が名前で対にする）


def sequence(c, x, y, w, h, lifelines, rows, frags=(), notes=None, notes_w=3.4, notes_title=None,
             head_h=0.62, size=12, head_size=14, mono=True, gutter=0.0, row_h_max=0.5):
    """S シーケンス図（行ごとの帯と右の注釈列つき）。1行 = 1メッセージで、上から時間が進む。

    lifelines = [名前]。"\\n" で改行。改行が無く幅に収まらなければ camelCase の切れ目で2行にし、
                それでも入らなければ文字を 11pt まで下げる。
    rows      = 行のリスト。送り元・宛先は lifelines の番号（0 始まり）。
        ("call", 送り元, 宛先, ラベル)  同期呼び出し（実線・塗りの矢じり）
        ("async", 送り元, 宛先, ラベル) 非同期（実線・開いた矢じり）
        ("ret", 送り元, 宛先, ラベル)   戻り（破線・開いた矢じり）
        ("self", 対象, ラベル)          自己呼び出し・内部処理（自分に戻る折れ矢印）
        ("ref", 左端, 右端, ラベル)     別の図の参照（ref の札つきの枠）
        ("gap", ラベル)                 メッセージの無い行（補足）
    frags     = [(種類, 条件, 最初の行, 最後の行[, elses[, span]])]。種類は alt / opt / loop / par / break。
                elses = [(行, 条件)] はその行の上に破線を引いて区切る（条件を空にすると "else"）。
                span = (左端, 右端) で枠の横幅をライフラインの範囲に絞る（省くと図の幅いっぱい）。
                入れ子は行の範囲から自動で求め、内側ほど少し内に寄せる。
    notes     = 行ごとの注釈 [(印, 文字) | None]（rows と同じ長さ）。印は "1"〜"99"（番号の丸）、
                "x"（× の丸。その行の帯を淡い赤茶にする）、"ref" などの短い札、None（印なし）。
                notes=None なら注釈列を作らず図を横幅いっぱいに描く。
    gutter    = 一番左のライフラインより左に空ける幅（枠の条件ラベルを置く場所が足りないとき）。

    行の高さは (h - 見出し) / 行数（row_h_max まで）。文字が入らない高さになるときは ValueError
    （行を減らす・ref でまとめる・2枚に分ける）。
    検査用の名前: 行の帯 B:seq-row{n}、メッセージ T:seq-m{n}、条件 T:seq-g{n}、注釈 T:seq-n{n}、
    注釈列の境目 L:seq-notes。check_deck.py が行ずれ（SEQ_ROW）と注釈列への食い込み（SEQ_CLIP）を見る。
    戻り値: {"x": [ライフラインの x], "rows": [(行の上端, 下端)], "notes_x": 注釈列の左端}。"""
    n_life, n_rows = len(lifelines), len(rows)
    if notes is not None and len(notes) != n_rows:
        raise ValueError(f"notes の数（{len(notes)}）が rows の数（{n_rows}）と違う")
    for r in rows:
        if r[0] not in SEQ_KINDS:
            raise ValueError(f"行の種類 {r[0]!r} は使えない（{', '.join(SEQ_KINDS)}）")
    nx = x + w - notes_w if notes is not None else x + w
    dx0, dx1 = x + gutter, (nx - 0.12 if notes is not None else x + w)
    colw = (dx1 - dx0) / n_life
    lx = [dx0 + colw * (i + 0.5) for i in range(n_life)]
    ry0 = y + head_h + 0.08
    rh = min(row_h_max, (y + h - ry0) / n_rows)
    need = size / 72 * 1.2 + 0.1
    if rh < need:
        raise ValueError(f"行の高さ {rh:.2f}in が {size}pt の文字に足りない（{need:.2f}in 以上）。"
                         f"行を減らす・ref でまとめる・2枚に分ける")
    tops = [ry0 + rh * i for i in range(n_rows)]
    bot = tops[-1] + rh

    # 行の帯（下地）。× の行は淡い赤茶、それ以外は1行おきに薄い色
    for i in range(n_rows):
        bad = notes is not None and notes[i] and str(notes[i][0]) in ("x", "×")
        fill = "accent_soft" if bad else ("tertiary_soft" if i % 2 == 0 else None)
        c.rect(x, tops[i], w, rh, fill=fill, line=None, name=f"B:seq-row{i}")

    # ライフラインの見出しと点線
    spans = []
    for i, nm in enumerate(lifelines):
        bw = colw - 0.08
        txt, fs = nm, head_size
        if "\n" not in txt and text_w(txt, fs) > bw - 0.1:
            txt = _split_camel(txt)
        while fs > 11 and text_w(txt, fs) > bw - 0.1:
            fs -= 1
        c.rect(lx[i] - bw / 2, y, bw, head_h, fill="panel", line="primary", lw=1.25, radius=0.06,
               text=txt, size=fs, color="primary", bold=True)
        spans.append(len(c.ops))
        c.line(lx[i], y + head_h, lx[i], bot, color="muted", lw=1, dash=True)
    if notes is not None:
        c.line(nx - 0.06, y, nx - 0.06, bot, color="rule", lw=1, name="L:seq-notes")
        if notes_title:
            c.text(nx, y, notes_w, head_h, notes_title, 12, "sub", True, "left", "middle", name="T:seq-nhead")

    # 複合フラグメント（alt / opt / loop …）
    fr = []
    for f in frags:
        kind, guard, r0, r1 = f[:4]
        elses = f[4] if len(f) > 4 else ()
        span = f[5] if len(f) > 5 else None
        fr.append((kind, guard, r0, r1, elses, span))
    th = min(0.26, rh - 0.06)
    gend = {}   # 行 → 条件ラベルの右端（その行のメッセージのラベルはこれより右から書く）
    pad_t, pad_b = {}, {}      # 行 → そこで始まる・終わる枠の、行の端からの距離（その行の ref は枠の内側に描く）
    used = {}   # 行 → 札と条件が占める横の範囲

    def place(row, left, width):
        """先に置いた札・条件と重ならない左端を返す（外側の枠の条件と同じ行から内側の枠が始まるとき、右へずらす）。"""
        for a, b in sorted(used.get(row, [])):
            if left < b + 0.06 and left + width > a:
                left = b + 0.06
        used.setdefault(row, []).append((left, left + width))
        return left
    for kind, guard, r0, r1, elses, span in fr:
        depth = sum(1 for g in fr if g[2] <= r0 and r1 <= g[3] and (g[2], g[3]) != (r0, r1))
        if span:
            fl, fr_ = lx[span[0]] - colw * 0.46, lx[span[1]] + colw * 0.46
        else:
            fl, fr_ = x + 0.04, dx1
        fl, fr_ = fl + depth * 0.1, fr_ - depth * 0.1
        ft, fb = tops[r0] + 0.03 + depth * 0.05, tops[r1] + rh - 0.03 - depth * 0.05
        c.rect(fl, ft, fr_ - fl, fb - ft, fill=None, line="primary", lw=1.25)
        pad_t[r0], pad_b[r1] = max(pad_t.get(r0, 0), ft - tops[r0]), max(pad_b.get(r1, 0), tops[r1] + rh - fb)
        gw = text_w(f"[{guard}]", size) + 0.2 if guard else 0
        tx = place(r0, fl, text_w(kind, 11) + 0.2 + (0.05 + gw if guard else 0))
        tw = _tag(c, tx, ft, kind, th)
        if guard:
            c.text(tx + tw + 0.05, tops[r0], gw, rh, f"[{guard}]", size, "primary",
                   True, "left", "middle", name=f"T:seq-g{r0}")
            gend[r0] = max(gend.get(r0, 0), tx + tw + 0.05 + gw)
        else:
            gend[r0] = max(gend.get(r0, 0), tx + tw)
        for er, eg in elses:
            c.line(fl, tops[er], fr_, tops[er], color="primary", lw=1.25, dash=True)
            lab = f"[{eg}]" if eg else "else"
            gw = text_w(lab, size) + 0.2
            ex = place(er, fl + 0.05, gw)
            c.text(ex, tops[er], gw, rh, lab, size, "primary", True, "left",
                   "middle", name=f"T:seq-g{er}")
            gend[er] = max(gend.get(er, 0), ex + gw)

    # メッセージ
    for i, r in enumerate(rows):
        t, kind = tops[i], r[0]
        ay = t + rh * 0.8
        if kind in ("call", "async", "ret"):
            a, b, lab = r[1], r[2], r[3]
            sx = 1 if b > a else -1
            c.line(lx[a] + sx * 0.03, ay, lx[b] - sx * 0.03, ay, color="primary", lw=1.5, dash=kind == "ret",
                   head=True if kind == "call" else "open")
            lx0 = max(min(lx[a], lx[b]) + 0.06, gend.get(i, 0) + 0.06)
            c.text(lx0, t, dx1 - lx0, ay - t, lab, size, "ink", False, "left", "bottom", mono, name=f"T:seq-m{i}",
                   indent=max(0.0, lx[b] + 0.14 - lx0) if b < a else 0.0)      # 左向きは矢じりを避ける
        elif kind == "self":
            a, lab = r[1], r[2]
            y1, y2 = t + rh * 0.3, t + rh * 0.82
            c.path([("M", lx[a], y1), ("L", lx[a] + 0.22, y1), ("L", lx[a] + 0.22, y2), ("L", lx[a] + 0.03, y2)],
                   line="primary", lw=1.5, head=True)
            lx0 = max(lx[a] + 0.3, gend.get(i, 0) + 0.06)
            tw = textmetrics.text_w(lab, size, False, "BIZ UDGothic" if mono else textmetrics.FACE) + 0.16
            if lx0 + tw > dx1 and lx[a] - 0.04 - tw > max(dx0, gend.get(i, 0)):      # 右に入らなければ左に書く
                lx0 = lx[a] - 0.04 - tw
            c.text(lx0, t, dx1 - lx0, rh, lab, size, "ink", False, "left", "middle", mono, name=f"T:seq-m{i}")
        elif kind == "ref":
            a, b, lab = r[1], r[2], r[3]
            fl, fr_ = lx[a] - colw * 0.42, lx[b] + colw * 0.42
            if fl < gend.get(i, 0) + 0.06 < fr_ - 1.2:      # 枠の札と条件を隠さない
                fl = gend[i] + 0.06
            t0, t1 = t + pad_t.get(i, 0.03), t + rh - pad_b.get(i, 0.03)
            c.rect(fl, t0, fr_ - fl, t1 - t0, fill="panel", line="primary", lw=1.25)
            tw = _tag(c, fl, t0, "ref", min(0.24, rh - 0.08, t1 - t0))
            c.text(fl + tw + 0.05, t, fr_ - fl - tw - 0.1, rh, lab, size, "ink", False, "center", "middle", mono,
                   name=f"T:seq-m{i}")
        else:  # gap
            lx0 = max(dx0 + 0.1, gend.get(i, 0) + 0.06)
            c.text(lx0, t, dx1 - lx0, rh, r[1], size, "sub", False, "left", "middle", name=f"T:seq-m{i}")
    for k in spans:
        _cut_lifeline(c, k)

    # 注釈列
    if notes is not None:
        d = min(0.26, rh - 0.06)
        for i, nt in enumerate(notes):
            if not nt:
                continue
            mk, txt = nt
            cy = tops[i] + rh / 2
            mk = str(mk)
            if mk in ("x", "×"):
                mark(c, nx + 0.06 + d / 2, cy, "ng", d)
                tx, col = nx + 0.12 + d, "warn"
            elif mk.isdigit():
                dw = d if len(mk) == 1 else d * 1.5
                c.ellipse(nx + 0.06 + dw / 2, cy, dw, d, fill="primary", text=mk, size=11)
                tx, col = nx + 0.12 + dw, "ink"
            else:
                cw_ = chip(c, nx + 0.04, cy - d / 2, mk, fill="primary", size=11, h=d)
                tx, col = nx + 0.1 + cw_, "ink"
            c.text(tx, tops[i], x + w - tx, rh, txt, size, col, False, "left", "middle", name=f"T:seq-n{i}")
    return {"x": lx, "rows": [(t, t + rh) for t in tops], "notes_x": nx if notes is not None else None}


__all__ = ["Canvas", "OWN", "DOC_STY", "units", "text_w", "wrap",
           "box", "arrow_to", "curve", "elbow", "link", "chip", "doc", "doc_icon", "person", "eye", "mark",
           "chevron", "lanes", "stepmap", "code_block",
           "lane_flow", "match", "sieve", "lamps", "gauge", "branch", "cycle", "fanout", "phases",
           "sequence"]
