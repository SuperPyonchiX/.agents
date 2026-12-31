"""layout_check — 図形の座標と字幅表から、文字と線・箱・余白の崩れを拾う（check_deck.py から呼ぶ。直接は実行しない）。

文字は1行ごとに折り返しを計算し、その行が実際に占める範囲で判定する。塗りで隠れる線や、手前の塗りの上にある文字は除く。
位置の書かれていない図形と、回した文字・縦書きの文字は見ない（check_deck.py が UNCHECKED にする）。
"""
import math
from types import SimpleNamespace

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn

import textmetrics as tm

EMU = 914400
NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
SW, SH, MX = 13.333, 7.5, 0.6      # スライドの大きさと左右の余白
FOOT = 7.05                        # ページ下の線
FRAME = ("TITLE", "T:lead", "T:band", "SOURCE", "PAGE", "T:crumb", "B:tab", "T:series", "T:subtitle", "T:kicker")
ONE_LINE = ("T:lead", "T:band", "SOURCE")      # 置き場所が1行ぶんしかない文字
AXIS = ("T:gantt-axis", "T:lane-axis")         # 目盛りの真上に置くので、右端の目盛りは余白へ半分出る


# ---- 文字
def run_pt(r, p):
    """実際に効く文字サイズ: run → 段落 → 既定（18pt）の順に引き継ぐ。"""
    return r.font.size.pt if r.font.size else p.font.size.pt if p.font.size else 18


def contrast(a, b):
    """2色の明るさの比（1 = 同じ、21 = 白と黒）。"""
    def lum(h):
        v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return sum(k * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for k, x in zip((0.2126, 0.7152, 0.0722), v))
    lo, hi = sorted((lum(a), lum(b)))
    return (hi + 0.05) / (lo + 0.05)


def rows(tf, width):
    """枠の幅 width で折り返した行の一覧。text・w（幅）・pt・adv（行送り）・align・para（段落番号）・hard（手で改行した段落）"""
    out = []
    for n, p in enumerate(tf.paragraphs):
        groups, size = [[]], None
        base = p.font.size.pt if p.font.size else 18
        for el in p._p.iterchildren(qn("a:r"), qn("a:br"), qn("a:fld")):
            if el.tag == qn("a:br"):
                groups.append([])
                continue
            pr = el.find(qn("a:rPr"))
            get = pr.get if pr is not None else {}.get
            pt = int(get("sz")) / 100 if get("sz") else base
            size = max(size or 0, pt)
            latin = pr.find(qn("a:latin")) if pr is not None else None
            face, bold = latin.get("typeface") if latin is not None else tm.FACE, get("b") in ("1", "true")
            groups[-1] += [(c, tm.char_w(c, bold, face) * pt / 72, pt) for c in el.findtext(qn("a:t")) or ""]
        size = size or base
        ls = p.line_spacing
        for ln in (ln for g in groups for ln in tm.wrap(g, width)):
            pt = max((c[2] for c in ln), default=size)
            adv = ls.pt / 72 if ls is not None and not isinstance(ls, float) else pt / 72 * 1.2 * (ls or 1.0)
            text = "".join(c[0] for c in ln)
            out.append(SimpleNamespace(text=text, w=sum(c[1] for c in ln[:len(text.rstrip(" "))]), pt=pt, adv=adv,
                                       align=p.alignment, para=n, hard=len(groups) > 1))
    return out


def unreadable(sp):
    """文字の並ぶ向きが横でない図形か（斜め・横倒し・縦書き）。"""
    body = sp.text_frame._txBody.find(qn("a:bodyPr"))
    return bool(getattr(sp, "rotation", 0) % 180) or (body is not None and body.get("vert", "horz") != "horz")


def text_boxes(sp):
    """行ごとに、文字が占める範囲 (左, 上, 右, 下) を r に入れて返す。"""
    tf = sp.text_frame
    if sp.width is None or not tf.text.strip() or unreadable(sp):
        return []
    x, y, w, h = (v / EMU for v in (sp.left, sp.top, sp.width, sp.height))
    ix, it, ib = tm.inset(sp)
    left, right = x + ix + tf.margin_left / EMU, x + w - ix - tf.margin_right / EMU
    top, bottom = y + it + tf.margin_top / EMU, y + h - ib - tf.margin_bottom / EMU
    ls = rows(tf, 1e9 if tf.word_wrap is False else right - left)
    need = sum(r.adv for r in ls)
    v = tf.vertical_anchor
    y = (top + bottom - need) / 2 if v == MSO_ANCHOR.MIDDLE else bottom - need if v == MSO_ANCHOR.BOTTOM else top
    for r in ls:
        l = (left + right - r.w) / 2 if r.align == PP_ALIGN.CENTER else right - r.w if r.align == PP_ALIGN.RIGHT else left
        em = r.pt / 72
        y += r.adv
        r.r = (l, y - em * 1.08, l + r.w, y - em * 0.16)      # 字面は行送りの中で少し下に寄る
    return [r for r in ls if r.text.strip()]


# ---- 図形
def _hex(color):
    try:
        return str(color.rgb)
    except Exception:
        return None


def _outline(sp, x, y, w, h):
    """自由図形の輪郭を線分にする。戻り値 (線分の列, 閉じているか)。座標が式の名前で書かれた図形は読まない。"""
    segs, closed = [], False
    geom = sp._element.spPr.find(qn("a:custGeom"))
    for path in geom.iter(qn("a:path")) if geom is not None else ():
        pw, ph = max(float(path.get("w") or 1), 1), max(float(path.get("h") or 1), 1)
        cur = start = None
        for el in path.iterchildren("{*}*"):
            try:
                pts = [(x + float(p.get("x")) / pw * w, y + float(p.get("y")) / ph * h) for p in el.findall(qn("a:pt"))]
            except ValueError:
                return [], True
            tag = el.tag.split("}")[1]
            if tag == "moveTo":
                cur = start = pts[0]
            elif tag == "lnTo":
                segs.append((cur, pts[0]))
                cur = pts[0]
            elif tag == "cubicBezTo":
                p0, (p1, p2, p3) = cur, pts
                for k in range(1, 11):
                    t = k / 10
                    q = tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * d
                              for a, b, c, d in zip(p0, p1, p2, p3))
                    segs.append((cur, q))
                    cur = q
            elif tag == "close" and start:
                closed = True
                segs.append((cur, start))
                cur = start
    return segs, closed


def load(slide):
    """見える図形の一覧（重なり順）。r=範囲、fill=塗り、line=線の色、segs=線分、text=文字の行。"""
    out = []
    for z, sp in enumerate(slide.shapes):
        if sp.left is None or sp.width is None:
            continue
        x, y, w, h = (v / EMU for v in (sp.left, sp.top, sp.width, sp.height))
        s = SimpleNamespace(z=z, name=sp.name or "", r=(x, y, x + w, y + h), w=w, h=h, kind="rect", fill=False, line=False,
                            segs=[], text=[], arrow=False, mono=False, color=None, ink=set())
        tag = sp._element.tag.split("}")[1]
        if tag == "cxnSp":
            s.kind, s.line = "line", True
            s.segs = [((sp.begin_x / EMU, sp.begin_y / EMU), (sp.end_x / EMU, sp.end_y / EMU))]
        elif tag in ("pic", "graphicFrame"):
            s.kind, s.fill = "table" if getattr(sp, "has_table", False) and sp.has_table else "pic", True
        elif tag == "grpSp":
            continue
        else:
            try:      # 透ける塗りは、下の線や文字を隠さないので塗りに数えない
                s.fill = sp.fill.type is not None and int(sp.fill.type) != 5 and sp._element.spPr.find("a:solidFill//a:alpha", NS) is None
            except Exception:
                pass
            try:
                s.line = sp.line.fill.type == 1
            except Exception:
                pass
            try:
                s.kind = {MSO_SHAPE.OVAL: "ellipse"}.get(sp.auto_shape_type, "rect")
                if sp.auto_shape_type == MSO_SHAPE.TRAPEZOID:
                    d = sp.adjustments[0] * min(w, h)
                    p = [(x + d, y), (x + w - d, y), (x + w, y + h), (x, y + h)]
                    s.kind, s.segs = "free", list(zip(p, p[1:] + p[:1]))
            except Exception:
                s.segs, closed = _outline(sp, x, y, w, h)
                if s.segs or closed:
                    s.kind = "free" if closed else "line"
            s.color = _hex(sp.fill.fore_color) if s.fill and int(sp.fill.type) == 1 else None
            if sp.has_text_frame:
                s.text = text_boxes(sp)
                s.ink = {_hex(r.font.color) for p in sp.text_frame.paragraphs for r in p.runs if r.text.strip()} - {None}
                s.mono = any(f.get("typeface") == "BIZ UDGothic" for f in sp._element.iter(qn("a:latin")))
        end = sp._element.find(".//" + qn("a:tailEnd"))
        s.arrow = end is not None and end.get("type") != "none"
        out.append(s)
    return out


# ---- 幾何
def _inter(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])


def _inside(a, b, tol=0.02):
    return a[0] >= b[0] - tol and a[1] >= b[1] - tol and a[2] <= b[2] + tol and a[3] <= b[3] + tol


def _shrink(r, dx, dy):
    return r[0] + dx, r[1] + dy, r[2] - dx, r[3] - dy


def _clip(segs, r):
    """線分の列が四角 r の中を通る長さ。"""
    total = 0.0
    for (x1, y1), (x2, y2) in segs:
        dx, dy, t0, t1 = x2 - x1, y2 - y1, 0.0, 1.0
        for p, q in ((-dx, x1 - r[0]), (dx, r[2] - x1), (-dy, y1 - r[1]), (dy, r[3] - y1)):
            if abs(p) < 1e-9:
                if q < 0:
                    t1 = t0
            elif p < 0:
                t0 = max(t0, q / p)
            else:
                t1 = min(t1, q / p)
        total += max(0.0, t1 - t0) * math.hypot(dx, dy)
    return total


def _touches(r, o):
    """範囲 r が図形 o の実際の形に掛かるか。丸や三角は、外接する四角の角が空いている。"""
    if o.kind == "ellipse":
        cx, cy = (o.r[0] + o.r[2]) / 2, (o.r[1] + o.r[3]) / 2
        px, py = min(max(cx, r[0]), r[2]), min(max(cy, r[1]), r[3])
        return ((px - cx) / (o.w / 2)) ** 2 + ((py - cy) / (o.h / 2)) ** 2 < 1
    if o.kind == "free":
        x, y = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        odd = sum((a[1] > y) != (b[1] > y) and x < a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0]) for a, b in o.segs) % 2
        return bool(odd) or _clip(o.segs, r) > 0
    return True


def _border(s):
    """図形の縁を線分の列にする。"""
    if s.segs or not s.line:
        return s.segs if s.line else []
    x0, y0, x1, y1 = s.r
    if s.kind == "ellipse":
        if s.w <= 0.7:
            return []
        q = [((x0 + x1) / 2 + s.w / 2 * math.cos(k * math.pi / 18), (y0 + y1) / 2 + s.h / 2 * math.sin(k * math.pi / 18))
             for k in range(37)]
        return list(zip(q, q[1:]))
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


def _q(t):
    t = t.strip()
    return f"「{t[:14]}{'…' if len(t) > 14 else ''}」"


def _nm(s):
    return s.name + (_q(s.text[0].text) if s.text else "")


# ---- 検査
def check_slide(slide, cover=False):
    """[(level, code, 文)] を返す。"""
    S = load(slide)
    out = []
    solid = [s for s in S if s.kind != "line" and (s.fill or s.line)]
    fills = [s for s in solid if s.fill]
    texts = [(s, t) for s in S for t in s.text]
    told = set()      # 下に敷いた箱からのはみ出しを指摘した (箱, 文字)。枠線や重なりとして重ねて指摘しない

    def add(level, code, msg):
        out.append((level, code, msg))

    def on_fill(r, lo, hi, tol):
        """重なり順 lo より手前・hi 以下に、範囲 r を囲む塗りがあるか（あれば lo の線や箱はその文字に掛からない）。"""
        return any(lo < o.z <= hi and _inside(r, o.r, tol) for o in fills)

    # 自分の箱からのはみ出し・枠線への近さ・読みにくい改行
    for s in S:
        if not s.text:
            continue
        l, t = min(k.r[0] for k in s.text), min(k.r[1] for k in s.text)
        r, b = max(k.r[2] for k in s.text), max(k.r[3] for k in s.text)
        if s.fill or s.line:
            side, tall = max(s.r[0] - l, r - s.r[2]), max(s.r[1] - t, b - s.r[3])
            if side > 0 or tall > 0.02:
                add("ERROR", "OVERFLOW", f"{_nm(s)} の文字が箱から{'左右' if side > 0 else '上下'}に "
                    f"{max(side, tall):.2f}in はみ出す（文字の幅 {r - l:.2f}in・箱 {s.w:.2f}in）")
            elif s.line and side > -0.05 and s.w > 0.5 and s.kind != "ellipse":
                add("WARN", "TOUCH", f"{_nm(s)} の文字が左右の枠線にくっついている（すき間 {-side:.2f}in）")
        elif s.name in ONE_LINE and len(s.text) > 1:
            add("ERROR", "OVERFLOW", f"{_nm(s)} が {len(s.text)} 行になる（置き場所は1行ぶん。言葉を減らす）")
        elif s.mono and len({k.para for k in s.text}) == 1 < len(s.text):
            add("ERROR", "OVERFLOW", f"{_nm(s)} のコードが {len(s.text)} 行に折り返して、次の行に掛かる（行を短くするか、幅を広げるか、文字を小さくする）")
        else:      # 下に敷いた箱（1行目が載っているうちの一番小さいもの）からのはみ出し
            f = s.text[0].r
            mid = ((f[0] + f[2]) / 2, (f[1] + f[3]) / 2) * 2
            under = [o for o in solid if o.z < s.z and o.kind not in ("pic", "table") and o.name[:2] != "X:" and o.r[0] <= f[0] + 0.02
                     and _inside(mid, o.r, 0) and _touches(mid, o)]
            o = min(under, key=lambda o: o.w * o.h, default=None)
            side, tall = (r - o.r[2], max(o.r[1] - t, b - o.r[3])) if o else (0, 0)
            if max(side, tall) > 0.03:
                add("ERROR", "OVERFLOW", f"文字{_q(s.text[0].text)}（{s.name}）が、下に敷いた箱 {o.name} から{'右' if side > tall else '上下'}に "
                    f"{max(side, tall):.2f}in はみ出す（{len(s.text)} 行）")
                told.add((o.z, s.z))
        for p, k in zip(s.text, s.text[1:]):
            if p.para != k.para:
                continue
            last = k is s.text[-1] or s.text[s.text.index(k) + 1].para != k.para
            why = tm.bad_break(p.text, k.text, last)
            if why and not (k.hard and last and len(k.text.strip()) == 2):
                add("WARN", "ORPHAN", f"{s.name} {why}（…{p.text[-6:]} / {k.text[:6]}）。語を短くするか枠を広げる")

    # 地の色とほとんど同じ色の文字（白い札に白い字など。画像では空の札に見えて気づきにくい）
    for s in S:
        for t in s.text[:1]:
            mid = ((t.r[0] + t.r[2]) / 2, (t.r[1] + t.r[3]) / 2) * 2
            under = [o for o in fills if o.z <= s.z and _inside(mid, o.r, 0) and _touches(mid, o)]
            ground = under[-1].color if under else "FFFFFF"      # 下に何も無ければ、白に近いスライドの地
            if ground and s.ink and min(contrast(k, ground) for k in s.ink) < 1.8:
                add("WARN", "LOW_CONTRAST", f"{_nm(s)} の文字が地（{ground}）とほとんど同じ色で読めない")

    # 文字に掛かる線・文字・箱
    for s in S:
        edge = [] if s.name.startswith("X:") else _border(s)
        if not edge:
            continue
        xs, ys = [p[0] for e in edge for p in e], [p[1] for e in edge for p in e]
        near = min(xs), min(ys), max(xs), max(ys)
        for ts, t in texts:
            r = t.r if s.kind == "ellipse" else _shrink(t.r, 0.02, 0.03)
            if ts is s or r[2] <= r[0] or min(_inter(r, near)) < 0 or (s.z, ts.z) in told or on_fill(t.r, s.z, ts.z, 0.05):
                continue
            hit = _clip(edge, r)
            if hit >= (0.04 if s.kind == "ellipse" else 0.06) and not any(o.fill and o.z > ts.z and _inside(r, o.r, 0) for o in solid):
                add("ERROR", "OVERLAP", f"{'線' if s.kind == 'line' else '枠線'} {s.name} が文字{_q(t.text)}（{ts.name}）を横切る"
                    "（取り消し線のようにわざと重ねる線だけは、name を X: で始めると検査しない）")
    for i, (a, ta) in enumerate(texts):
        for b, tb in texts[i + 1:]:
            ow, oh = _inter(ta.r, tb.r)
            if a is not b and ow > 0.06 and oh > 0.05 and not on_fill(ta.r, a.z, b.z, 0.05) and not a.name[:6] == b.name[:6] == "T:seq-":
                add("ERROR", "OVERLAP", f"文字{_q(ta.text)}（{a.name}）と{_q(tb.text)}（{b.name}）が重なる（{ow:.2f}×{oh:.2f}in）")
    for o in fills:
        if (o.w < 0.1 and o.h < 0.1) or o.name.startswith("X:"):
            continue
        for ts, t in texts:
            if o.w * o.h > 6 and o.z < ts.z:      # 奥の大きな面は下敷きとみなす。手前の面は大きさによらず文字を隠す
                continue
            r = _shrink(t.r, 0.01, 0.03)
            ow, oh = _inter(r, o.r)
            if ts is o or min(ow, oh) < -0.1 or (o.z, ts.z) in told or on_fill(r, o.z, ts.z, 0.06):
                continue
            if ow > 0.03 and oh > 0.04 and not _inside(r, o.r):
                behind = o.z < ts.z and o.line and o.kind == "rect" and oh >= (t.r[3] - t.r[1]) * 0.8      # 枠線の検査に任せる
                if not behind and _touches(r, o) and not (o.kind == "free" and o.w * o.h > 1):
                    add("ERROR", "OVERLAP", f"箱 {_nm(o)} が文字{_q(t.text)}（{ts.name}）に {ow:.2f}×{oh:.2f}in 掛かる"
                        + ("（文の一部に敷くマーカーなら、name を X: で始めると検査しない）" if o.kind == "rect" and o.z < ts.z and not o.text else ""))
            elif o.z > ts.z and _inside(r, o.r, 0) and _touches(r, o):
                add("ERROR", "OVERLAP", f"文字{_q(t.text)}（{ts.name}）が、手前の箱 {_nm(o)} に隠れる")
            elif o.w * o.h <= 6 and o.w >= 0.15 and o.h >= 0.15 and not _inside(t.r, o.r, 0.05) and (o.kind != "free" or o.text):
                ow, oh = _inter(t.r, o.r)
                side, over = oh > (t.r[3] - t.r[1]) * 0.5 and -0.045 < ow <= 0.03, ow > 0.25 and -0.03 < oh <= 0.04
                apart = any(k.fill and k.z < o.z and k.w * k.h < 6 and _inside(t.r, k.r) and not _inside(o.r, k.r) for k in solid)
                if (side or over) and not apart:
                    add("WARN", "TOUCH", f"箱 {_nm(o)} が文字{_q(t.text)}（{ts.name}）にくっついている（0.06in 以上あける）")

    # 箱の中を通る線・箱どうしの半端な重なり
    for s in S:
        if s.kind != "line" or not s.segs or not s.line or s.name.startswith("L:ref"):      # L:ref = 棒と交わる基準線
            continue
        ends = (s.segs[0][0], s.segs[-1][1])
        for b in solid:
            r = _shrink(b.r, 0.05, 0.05)
            if b.kind not in ("rect", "ellipse") or not b.fill or b.w * b.h > 6 or r[2] <= r[0] or r[3] <= r[1] or _clip(s.segs, r) <= 0.12:
                continue
            if any(r[0] < e[0] < r[2] and r[1] < e[1] < r[3] for e in ends):
                continue      # 箱から出る・箱に入る線
            if b.z < s.z:
                if b.text:
                    add("WARN", "CROSS", f"線 {s.name} が箱 {_nm(b)} の中を通る")
            elif s.arrow and b.h >= 0.55:
                words = b.text or [t for o, t in texts if o.z > b.z and _inside(t.r, b.r, 0.03)]
                if words:
                    add("WARN", "CROSS", f"矢印 {s.name} が箱 {b.name}{_q(words[0].text)} の裏を通り抜ける")
    boxes = [s for s in solid if s.kind != "free" and s.w > 0.12 and s.h > 0.12 and not s.name.startswith("X:")]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            ow, oh = _inter(a.r, b.r)
            if ow <= 0.04 or oh <= 0.04 or _inside(a.r, b.r) or _inside(b.r, a.r):
                continue
            small, big = sorted((a, b), key=lambda k: k.w * k.h)
            area, part = small.w * small.h, ow * oh / (small.w * small.h)
            cx, cy = (small.r[0] + small.r[2]) / 2, (small.r[1] + small.r[3]) / 2
            on_edge = min(abs(cx - big.r[0]), abs(cx - big.r[2]), abs(cy - big.r[1]), abs(cy - big.r[3])) < 0.04      # 縁に載せた札
            stacked = abs(a.w - b.w) < 0.02 and abs(a.h - b.h) < 0.02 and max(abs(a.r[0] - b.r[0]), abs(a.r[1] - b.r[1])) < 0.25
            strip = any(not k.text and not k.line and k.w > 5 for k in (a, b))      # 文字の無い長い帯の上に物を置いている
            if area >= 0.12 and a.fill and b.fill and part <= 0.93 and not (on_edge or stacked or strip):
                add("WARN", "CROSS", f"箱 {_nm(a)} と {_nm(b)} が半端に重なる（{ow:.2f}×{oh:.2f}in）")
    for tb in (s for s in S if s.kind == "table"):      # 表のセルの文字は行の範囲を計算していないので、手前に掛かる物をまとめて知らせる
        for s in S:
            r = s.text[0].r if s.text and not (s.fill or s.line) else s.r
            if s.z > tb.z and s.name[:2] != "X:" and (_clip(s.segs, _shrink(tb.r, 0.05, 0.05)) > 0.1 if s.kind == "line" else min(_inter(r, tb.r)) > 0.04):
                add("WARN", "CROSS", f"{'線' if s.kind == 'line' else '箱' if s.fill or s.line else '文字'} {_nm(s)} が表 {tb.name} に手前から掛かる")
    word = next((s for s in S if s.name == "T:band" and s.text), None)
    band = next((k for k in reversed(fills) if word and k.z < word.z and _inside(word.text[0].r, k.r)), None)      # frame() が置く要点帯の地
    for s in S if band else ():
        ow, oh = _inter(s.r, band.r)
        if s is band or s.name[:2] == "X:" or not (s.fill or s.line) or min(ow, oh) <= 0.04 and not s.segs:
            continue
        if _clip(s.segs, _shrink(band.r, 0, 0.04)) > 0.06 if s.kind == "line" else _touches(band.r, s) and not _inside(band.r, s.r):
            add("WARN", "CROSS", f"{'線' if s.kind == 'line' else '表' if s.kind == 'table' else '箱'} {_nm(s)} が要点帯に掛かる（下端 {s.r[3]:.2f}in。帯を置くスライドの本文は 6.18in まで）")
    for big in boxes:
        for s in boxes if big.line and big.kind == "rect" else ():
            ow, oh = _inter(s.r, big.r)
            if s.z <= big.z or not 0.06 < s.w * s.h < 0.75 * big.w * big.h or min(ow, oh) <= 0 or ow * oh < 0.6 * s.w * s.h:
                continue
            gap = min((g for g in (s.r[0] - big.r[0], s.r[1] - big.r[1], big.r[2] - s.r[2], big.r[3] - s.r[3]) if abs(g) > 0.005), default=1)
            if gap < min(0.04, 0.1 * min(s.w, s.h)):
                add("WARN", "TOUCH", f"箱 {_nm(s)} が囲み {_nm(big)} の枠線{'をまたぐ' if gap < 0 else 'にくっついている'}（すき間 {gap:.2f}in）")

    # スライドの外・余白の外
    for s in S:
        if s.text and (min(k.r[0] for k in s.text) < 0 or max(k.r[2] for k in s.text) > SW or max(k.r[3] for k in s.text) > SH):
            add("ERROR", "OFF_SLIDE", f"{_nm(s)} の文字がスライドの外に出る（{len(s.text)} 行）")
            continue
        if cover or s.kind == "line" or s.w > SW - 0.2 or s.name.startswith(FRAME + AXIS) or not (s.fill or s.line or s.text):
            continue
        bare = s.text and not (s.fill or s.line)
        l, r = (min(k.r[0] for k in s.text), max(k.r[2] for k in s.text)) if bare else (s.r[0], s.r[2])
        low = max(k.r[3] for k in s.text) if bare else s.r[3]
        if l < MX - 0.06 or r > SW - MX + 0.06:
            add("WARN", "MARGIN", f"{_nm(s)} が左右の余白の外（{l:.2f}〜{r:.2f}in。{MX}〜{SW - MX:.2f}in に収める）")
        if low > FOOT - 0.02 and s.r[1] < FOOT:
            add("WARN", "MARGIN", f"{_nm(s)} がページ下の線（{FOOT}in）に掛かる（下端 {low:.2f}in。6.9in までに収める）")
    return out
