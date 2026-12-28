"""render_preview.py の部品: 確認用 SVG を Pillow で PNG にする処理と、PNG に文字が描けたかの画素検査。

単体では実行しない。

なぜ Pillow で描くか:
  M365 Copilot のサンドボックスでは、確認用 PNG の日本語が1文字も描かれなかった（2026-12-04 実機。
  和文フォントを ~/.local/share/fonts に入れた版でも同じ。どの描画手段だったかは未特定）。
  外部の変換器がどのフォントを使うかは fontconfig や変換器の内部実装しだいで、こちらから確かめようがない。
  Pillow ならフォントのファイルを直接渡して描けるので、fontconfig にも変換器にも左右されない。
  render_preview.py が書く SVG は rect・ellipse・path（M/L/C/Z）・text・rotate だけなので、それだけを描く。
  Pillow の図形は輪郭がぎざぎざになるので、2倍の大きさで描いて縮める。

画素検査（text_ink）:
  SVG の <text> ごとに PNG 上の外接矩形を求め、その中で背景色と大きく違う画素（インク）の割合を数える。
  文字が描かれていなければ割合はほぼ 0 になる。フォントの有無の自己申告ではなく、描けた結果を見る。
  豆腐（□）はインクがあるので通ってしまう。豆腐は目視で見つける（SKILL.md の D5）。
"""
import math
import os
import re
import struct
import xml.etree.ElementTree as ET
import zlib

SVG_NS = "{http://www.w3.org/2000/svg}"
INK_DIFF = 90        # 背景との色の差（RGB の各成分の差の最大値）がこれを超える画素をインクとみなす
MAX_PIXELS = 80_000_000   # 2倍で描くと画素数がこれを超える図は、等倍で描く（メモリの節約）
INK_MIN_RATIO = 0.02  # 外接矩形の中のインクの割合がこれ未満なら「文字が描かれていない」


def _tag(el):
    return el.tag.replace(SVG_NS, "")


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _color(v):
    """'#rrggbb' / '#rgb' / 'none' を (r, g, b) か None に。"""
    if not v or v == "none":
        return None
    v = v.strip()
    if v.startswith("#") and len(v) == 7:
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
    if v.startswith("#") and len(v) == 4:
        return tuple(int(c * 2, 16) for c in v[1:])
    named = {"white": (255, 255, 255), "black": (0, 0, 0)}
    return named.get(v.lower(), (0, 0, 0))


def _rotation(el_chain):
    """祖先の transform="rotate(a cx cy)" を1つだけ拾う（render_preview.py が使うのはそれだけ）。"""
    for el in el_chain:
        m = re.match(r"\s*rotate\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)", el.get("transform") or "")
        if m:
            return tuple(float(g) for g in m.groups())
    return None


def _walk(el, chain=()):
    yield el, chain
    for ch in el:
        yield from _walk(ch, chain + (el,))


def parse(svg):
    root = ET.fromstring(svg)
    vb = [float(v) for v in root.get("viewBox").split()]
    return root, vb


def text_items(svg, text_width):
    """SVG の <text> ごとに (文字列, (x0, y0, x1, y1) SVG 座標の外接矩形)。"""
    root, _ = parse(svg)
    items = []
    for el, chain in _walk(root):
        if _tag(el) != "text" or not (el.text or "").strip():
            continue
        s = el.text
        size = _num(el.get("font-size"), 12)
        x, y = _num(el.get("x")), _num(el.get("y"))
        w = text_width(s, size)
        anchor = el.get("text-anchor", "start")
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        box = (x0, y - size * 0.9, x0 + w, y + size * 0.25)
        rot = _rotation(chain)
        if rot:
            a, cx, cy = rot
            pts = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
            ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
            rp = [(cx + (px - cx) * ca - (py - cy) * sa, cy + (px - cx) * sa + (py - cy) * ca) for px, py in pts]
            box = (min(p[0] for p in rp), min(p[1] for p in rp), max(p[0] for p in rp), max(p[1] for p in rp))
        items.append((s, box))
    return items


# ---------------------------------------------------------------- Pillow で描く

def pillow_available():
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def draw_png(svg, png_path, scale, font_file):
    """SVG を Pillow で PNG に描く。font_file は和文を含む TrueType/OpenType のパス。"""
    from PIL import Image, ImageDraw, ImageFont

    root, (minx, miny, vw, vh) = parse(svg)
    out = max(1, int(round(vw * scale))), max(1, int(round(vh * scale)))
    fine = 2 if out[0] * out[1] * 4 <= MAX_PIXELS else 1
    scale *= fine
    W, H = out[0] * fine, out[1] * fine
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    fonts = {}

    def P(x, y):
        return ((x - minx) * scale, (y - miny) * scale)

    def font(size):
        key = round(size * scale)
        if key not in fonts:
            fonts[key] = ImageFont.truetype(font_file, max(1, key))
        return fonts[key]

    def line_w(el):
        return max(1, int(round(_num(el.get("stroke-width"), 1) * scale)))

    def polyline(pts, fill, width, dash):
        """折れ線。dash があれば、折れ点をまたいで同じ刻みの破線にする"""
        if not dash:
            d.line(pts, fill=fill, width=width, joint="curve")
            return
        on, off = (float(v) * scale for v in dash.replace(",", " ").split()[:2])
        drawing, left = True, on
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg, t = math.hypot(x2 - x1, y2 - y1), 0.0
            while seg - t > 1e-6:
                step = min(left, seg - t)
                if drawing:
                    a, b = t / seg, (t + step) / seg
                    d.line([(x1 + (x2 - x1) * a, y1 + (y2 - y1) * a), (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b)],
                           fill=fill, width=width)
                t, left = t + step, left - step
                if left <= 1e-6:
                    drawing = not drawing
                    left = on if drawing else off

    def flatten(data):
        """path の d を、(点の並び, 閉じているか) にする。C は折れ線で近似する"""
        toks = re.findall(r"[MLCZ]|-?[\d.]+", data)
        pts, closed, i = [], False, 0
        while i < len(toks):
            t = toks[i]
            n = {"M": 2, "L": 2, "C": 6}.get(t, 0)
            v = [float(x) for x in toks[i + 1:i + 1 + n]]
            if t == "Z":
                closed = True
            elif n == 2:
                pts.append(P(*v))
            elif n == 6:
                p0, p1, p2, p3 = pts[-1], P(*v[:2]), P(*v[2:4]), P(*v[4:])
                for k in range(1, 17):
                    u = k / 16
                    c = ((1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u ** 3)
                    pts.append(tuple(sum(q[a] * w for q, w in zip((p0, p1, p2, p3), c)) for a in (0, 1)))
            i += n + 1
        return pts, closed

    for el, chain in _walk(root):
        tag = _tag(el)
        if any(_tag(c) == "switch" for c in chain) or tag in ("svg", "g", "switch"):
            continue
        fill, stroke = _color(el.get("fill")), _color(el.get("stroke"))
        if tag == "rect" and el is not root:
            x, y, w, h = (_num(el.get(k)) for k in ("x", "y", "width", "height"))
            box = [P(x, y), P(x + w, y + h)]
            r = _num(el.get("rx")) * scale
            dash = el.get("stroke-dasharray") if stroke else None
            if dash:
                d.rounded_rectangle(box, radius=r, fill=fill)
                (x0, y0), (x1, y1) = box
                arcs = [(x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)]
                ring = [(cx + r * math.cos(math.radians(a + k * 15)), cy + r * math.sin(math.radians(a + k * 15)))
                        for cx, cy, a in arcs for k in range(7 if r else 1)]
                polyline(ring + ring[:1], stroke, line_w(el), dash)
                continue
            kw = {"fill": fill, "outline": stroke, "width": line_w(el) if stroke else 0}
            if r:
                d.rounded_rectangle(box, radius=r, **kw)
            else:
                d.rectangle(box, **kw)
        elif tag == "ellipse":
            cx, cy, rx, ry = (_num(el.get(k)) for k in ("cx", "cy", "rx", "ry"))
            d.ellipse([P(cx - rx, cy - ry), P(cx + rx, cy + ry)], fill=fill, outline=stroke,
                      width=line_w(el) if stroke else 0)
        elif tag == "path":
            pts, closed = flatten(el.get("d") or "")
            rot = _rotation(chain)
            if rot:
                (ox, oy), ca, sa = P(rot[1], rot[2]), math.cos(math.radians(rot[0])), math.sin(math.radians(rot[0]))
                pts = [(ox + (px - ox) * ca - (py - oy) * sa, oy + (px - ox) * sa + (py - oy) * ca) for px, py in pts]
            if len(pts) < 2:
                continue
            if closed:
                pts.append(pts[0])
                if fill:
                    d.polygon(pts, fill=fill)
            if stroke:
                polyline(pts, stroke, line_w(el), el.get("stroke-dasharray"))
        elif tag == "text" and (el.text or "").strip():
            s = el.text
            f = font(_num(el.get("font-size"), 12))
            col = _color(el.get("fill")) or (0, 0, 0)
            x, y = P(_num(el.get("x")), _num(el.get("y")))
            anchor = {"middle": "ms", "end": "rs"}.get(el.get("text-anchor"), "ls")
            bold = el.get("font-weight") == "bold"
            thick = max(1, round(f.size * 0.025)) if bold else 0   # 太字の書体は持たないので、輪郭を足して太らせる
            rot = _rotation(chain)
            if rot:
                # 回した文字は別の画像に描いて回し、貼り付ける
                tw = int(d.textlength(s, font=f)) + 8
                th = int(f.size * 1.6) + 8
                tmp = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
                ImageDraw.Draw(tmp).text((tw / 2, th * 0.7), s, font=f, fill=col + (255,), anchor="ms",
                                         stroke_width=thick, stroke_fill=col + (255,))
                tmp = tmp.rotate(-rot[0], expand=True)
                img.paste(tmp, (int(x - tmp.width / 2), int(y - tmp.height / 2)), tmp)
            else:
                d.text((x, y), s, font=f, fill=col, anchor=anchor,
                       stroke_width=thick, stroke_fill=col)
    if fine > 1:
        img = img.resize(out, Image.LANCZOS)
    img.save(png_path)


# ---------------------------------------------------------------- PNG を読む（Pillow が無くても）

def read_png(path):
    """(幅, 高さ, rows) を返す。rows[y] は (r, g, b) の list。Pillow があればそれで読む。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            b = im.tobytes()
        return w, h, [[tuple(b[i:i + 3]) for i in range(y * w * 3, (y + 1) * w * 3, 3)] for y in range(h)]
    except ImportError:
        pass
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG ではない")
    pos, idat, plte = 8, b"", None
    while pos < len(raw):
        ln, typ = struct.unpack(">I4s", raw[pos:pos + 8])
        body = raw[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif typ == b"PLTE":
            plte = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif typ == b"IDAT":
            idat += body
        pos += 12 + ln
    if depth != 8 or interlace:
        raise ValueError(f"この PNG（ビット深度 {depth}・インターレース {interlace}）は読めない")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    data = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    rows, p = [], 0
    for _ in range(h):
        ft = data[p]
        line = bytearray(data[p + 1:p + 1 + stride])
        p += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        prev = line
        if ctype == 2:
            rows.append([tuple(line[i:i + 3]) for i in range(0, stride, 3)])
        elif ctype == 6:
            rows.append([_over_white(line[i:i + 4]) for i in range(0, stride, 4)])
        elif ctype == 0:
            rows.append([(v, v, v) for v in line])
        elif ctype == 4:
            rows.append([_over_white((line[i], line[i], line[i], line[i + 1])) for i in range(0, stride, 2)])
        else:
            rows.append([plte[v] for v in line])
    return w, h, rows


def _over_white(px):
    r, g, b, a = px
    return tuple(int(c * a / 255 + 255 * (1 - a / 255)) for c in (r, g, b))


def text_ink(svg, png_path, text_width):
    """<text> ごとの (文字列, インクの割合)。読めなければ ValueError。"""
    _, (minx, miny, vw, vh) = parse(svg)
    w, h, rows = read_png(png_path)
    sx, sy = w / vw, h / vh
    out = []
    for s, (x0, y0, x1, y1) in text_items(svg, text_width):
        px0, px1 = max(0, int((x0 - minx) * sx)), min(w, int(math.ceil((x1 - minx) * sx)))
        py0, py1 = max(0, int((y0 - miny) * sy)), min(h, int(math.ceil((y1 - miny) * sy)))
        if px1 <= px0 or py1 <= py0:
            continue
        counts = {}
        for y in range(py0, py1):
            for px in rows[y][px0:px1]:
                counts[px] = counts.get(px, 0) + 1
        bg = max(counts, key=counts.get)
        total = sum(counts.values())
        ink = sum(n for px, n in counts.items() if max(abs(px[i] - bg[i]) for i in range(3)) > INK_DIFF)
        out.append((s, ink / total))
    return out
