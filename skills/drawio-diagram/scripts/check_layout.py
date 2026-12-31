#!/usr/bin/env python3
"""書き出した SVG から、実際に描かれた線の経路を取り出して配置の崩れを検査する。

check_drawio.py は XML の構造しか見ない。線の経路は draw.io が描画時に決めるので、
「線が関係ない箱を突き抜ける」「別々の線が同じ線分に重なって見分けられない」は
書き出した SVG を見ないと分からない。目視で見落としやすいので、機械で拾う。

検査項目（すべて ERROR）:
  THROUGH  線が、自分の source / target でもその入れ物でもない箱の内側を通っている
  INSIDE   線が、自分の source / target の四角い箱の内側を通っている（矢印が箱の中で止まる、箱の中を横断する）
  TOUCH    線が、そういう箱の縁に沿って走るか、4px 以内まで寄っている（枠線と重なって見分けられない）。
           自分の source / target の縁に沿って 12px 以上走っているときも出す（右辺どうしをつなぐ線で起きる）
  OVERLAP  source も target も異なる2本の線が、同じ直線上で 20px 以上重なっている
  HEADER   線が、スイムレーンの見出し帯（左端の名前の帯）か、囲み枠の見出しの文字の上を横切っている。
           囲み枠は swimlane と、見出しを上に置く普通のコンテナ（container=1・verticalAlign=top）の両方
  BORDER   線が、枠の辺に沿って 20px 以上走っている（枠線と見分けられない）
  PARALLEL 2本の線が 12px 未満の間隔で 20px 以上並走している（重なってはいないが二重線に見える。同じ箱に入る線も対象）
  JOG      線の途中に 16px 未満の短い折れ（段差）がある。つながる箱の中心がわずかにずれているときに出る
  LABEL    線のラベル同士が重なっている、線のラベルが別の線の上に乗っている、
           線のラベルが無関係の箱に重なっている、または自分の線の端（矢印の先端・出口）にかかっている。
           線のラベルが枠の辺にまたがっている。図形の外（下など）に出したラベルを、線が横切るか別の箱が隠している
  OVERFLOW 箱の文字が箱に収まっていない（SVG に描かれた文字の高さと、箱の高さを比べる。ひし形・楕円は形の内側で見る）

指摘には、測った量（重なりの幅×高さ、重なる長さ、並走の間隔）と、直すために動かす量
（「箱を上へ 18px か下へ 42px」）を付ける。動かす量は spec.json の座標にそのまま足し引きできる。
斜めの線分が突き抜けるときは量を出さない。

警告（WARN。終了コードには数えない）:
  CORNER   線の端が、接続先の四角い箱の角から 8px 以内に付いている（どの辺から出入りしているか分かりにくい）
  PORT     同じ箱の同じ辺に出入りする2本の線の端が、辺に沿って 12px 未満（辺が 48px 未満なら 8px 未満）に
           寄っている。1点から分かれる・1点に合流する線（端が同じ点）は対象外
  見栄え（線や箱は壊れていないが、整って見えない所）:
  ALIGN    横に並ぶ箱の上下、縦に並ぶ箱の左右が、12px 以内でわずかにずれている
  GAP      同じ行・同じ列に並ぶ3つ以上の箱の間隔がそろっていない（ラベル付きの線が通る間は比べない）
  MARGIN   枠の中身が片側に寄っている、枠の下側だけ余っている
  BEND     まっすぐ引ける2つの箱の間で、線が曲がっている（まっすぐになる出口・入口の値を付ける）
  CROSS    線どうしが交差している
  SHARED   線のラベルが、別の線と重なっている区間に置かれている（どちらの線のラベルか分からない）
  FAR      線のラベルが自分の線から離れすぎている、または文字の端に線がかかっている
  SMALL    A4 1枚に貼ったとき、いちばん小さい文字が 6.5pt に満たない
  PAGE     図が用紙の枠からはみ出している（PDF・印刷で切れるか、ページが割れる）

シーケンス図のライフラインは見出しだけを箱とみなし（縦の破線は見ない）、フラグメントの枠・ガード・区切り線は
検査の対象外にする。クラス図・ER図の行を積む箱と draw.io の表は、中の行を見ずに1つの箱として扱う。
非表示の部品・レイヤと折りたたんだ枠の中は見ない。Ctrl+G のグループは見えない枠なので、辺や余白を見ない。

使い方:
  python export_drawio.py <file.drawio> -f svg [--page N]   # 先に SVG を書き出す
  python check_layout.py <file.drawio> <file.svg> [--page N]

  --page  .drawio の何ページ目と突き合わせるか（1 始まり。SVG を書き出したページと同じにする）

終了コード: 0 = 問題なし（WARN のみも 0） / 1 = 崩れあり / 2 = 引数の誤り・読めない・座標を対応づけられない
依存: 標準ライブラリのみ
"""
import argparse
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, __file__.rsplit("check_layout.py", 1)[0] or ".")
from check_drawio import TITLE_BAND, encloses, is_titled_container, load_models, style_map  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

SVG = "{http://www.w3.org/2000/svg}"
INSET = 3.0        # 箱の縁から内側へこの距離より深く入ったら「突き抜け」
TOUCH_MARGIN = 4.0  # 箱の縁の外側この距離までに線が来たら「接触」
MIN_OVERLAP = 20.0
PARALLEL_GAP = 12.0  # これ未満の間隔で並走する2本の線は二重線に見える
MIN_JOG = 16.0      # 線の途中の線分がこれより短ければ段差とみなす
ARROW = 8.0         # 線の端からこの距離までにラベルが来たら、矢印や出口にかかっているとみなす
CORNER = 8.0        # 線の端が箱の角からこの距離以内なら CORNER
PORT_GAP = 12.0     # 同じ辺に出入りする線の端の間隔がこれ未満なら PORT（辺が PORT_SHORT 未満なら PORT_GAP_SHORT）
PORT_SHORT, PORT_GAP_SHORT = 48.0, 8.0
END_NEAR = 12.0     # 線の端が箱の辺からこの距離以内なら、その辺に付いているとみなす（矢印の分だけ離れて終わる）
NEAR_MISS = 12.0    # 並ぶ箱のずれがこれ以下なら、そろえ損ねとみなす（これより大きければ意図した段違い）
GAP_DIFF, GAP_RATIO = 16.0, 1.6   # 間隔の差がこの px を超え、比がこれ未満なら、そろえ損ねとみなす（比が大きいのは意図した区切り）
MARGIN_DIFF = 20.0
LABEL_FAR = 16.0    # ラベルと自分の線のすき間がこれを超えたら離れすぎ
A4_LONG, A4_SHORT = 728.0, 482.0   # A4 の本文に使える長さ（pt。257mm と 170mm）
MIN_PT = 6.5
WARN_LIMIT = 4      # 見栄えの警告は種類ごとにこの件数まで出し、残りは件数だけ書く
ROUND_SHAPES = ("rhombus", "ellipse", "cylinder", "umlActor", "triangle", "hexagon", "cloud", "doubleEllipse")


def fmt_moves(moves):
    """{"上": 18, "下": 42, ...} から小さい順に2つを「上へ 18px か下へ 42px」の形にする"""
    if not moves:
        return ""
    best = sorted(moves.items(), key=lambda kv: kv[1])[:2]
    return " か".join(f"{d}へ {v:.0f}px" for d, v in best)


def through_moves(segs, rect, margin=TOUCH_MARGIN + 1):
    """箱を突き抜ける水平・垂直の線分から、箱をどちらへ何 px 動かせば線が外れるかを返す。斜めがあれば None"""
    x, y, w, h = rect
    need = {}
    for s, t in segs:
        if not clip(s, t, rect):
            continue
        if abs(s[1] - t[1]) < 0.5:      # 水平の線分
            need["上"] = max(need.get("上", 0), y + h - s[1] + margin)
            need["下"] = max(need.get("下", 0), s[1] - y + margin)
        elif abs(s[0] - t[0]) < 0.5:    # 垂直の線分
            need["左"] = max(need.get("左", 0), x + w - s[0] + margin)
            need["右"] = max(need.get("右", 0), s[0] - x + margin)
        else:
            return None
    return need


def overlap_size(a, b):
    ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    oy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(ox, 0.0), max(oy, 0.0)


def box_moves(fixed, box, margin=2.0):
    """box を fixed から離すのに、box をどちらへ何 px 動かせばよいか"""
    fx, fy, fw, fh = fixed
    bx, by, bw, bh = box
    return {"右": fx + fw - bx + margin, "左": bx + bw - fx + margin,
            "下": fy + fh - by + margin, "上": by + bh - fy + margin}


def end_side(pt, rect):
    """線の端 pt が箱のどの辺に付いているか。(辺の名前, 辺に沿った位置, 辺の長さ) か None"""
    x, y, w, h = rect
    px, py = pt
    found = []
    for name, pos, length, away in (("上", px - x, w, y - py), ("下", px - x, w, py - y - h),
                                    ("左", py - y, h, x - px), ("右", py - y, h, px - x - w)):
        # away: 辺から外へ離れた量（矢印の分）。内側の点は、別の辺の角の近くに付いている
        if -1 <= pos <= length + 1 and -2 <= away <= END_NEAR:
            found.append((abs(away), name, pos, length))
    return min(found)[1:] if found else None


def cells_of(model):
    root = model.find("root")
    out = {}
    for obj in root.findall("object") + root.findall("UserObject"):
        c = obj.find("mxCell")
        if c is not None:
            c.set("id", obj.get("id", ""))
            c.set("value", obj.get("label", ""))
            c.set("extra", " ".join(f"{k}={v}" for k, v in sorted(obj.attrib.items()) if k not in ("id", "label")))
            out[c.get("id")] = c
    for c in root.findall("mxCell"):
        out[c.get("id")] = c
    return out


def on_line(cells, c):
    """線の子にした部品（番号の丸など）か。位置は線の中点からのずれなので、座標の足し算では出せない"""
    parent = cells.get(c.get("parent"))
    return c.get("vertex") == "1" and parent is not None and parent.get("edge") == "1"


def turned(cell, r):
    """縦横を入れ替えて回した箱（rotation=90 / -90）は、描かれる向きの矩形にする"""
    x, y, w, h = r
    if float(style_map(cell.get("style") or "").get("rotation") or 0) % 180 != 90:
        return r
    return x + (w - h) / 2, y + (h - w) / 2, h, w


def abs_rects(cells):
    rects = {}

    def get(cid, depth=0):
        if cid in rects:
            return rects[cid]
        c = cells.get(cid)
        if c is None or c.get("vertex") != "1" or depth > 50:
            return None
        g = c.find("mxGeometry")
        if g is None or on_line(cells, c):
            return None
        x, y = float(g.get("x", 0)), float(g.get("y", 0))
        w, h = float(g.get("width", 0)), float(g.get("height", 0))
        parent = get(c.get("parent"), depth + 1)
        if parent:
            x, y = x + parent[0], y + parent[1]
        rects[cid] = (x, y, w, h)
        return rects[cid]

    for cid in cells:
        get(cid)
    return {cid: turned(cells[cid], r) for cid, r in rects.items()}


def hidden(cells, cid):
    """非表示の部品・レイヤの中か、折りたたんだ枠の中にあって、描かれていないか"""
    cur, inner = cells.get(cid), False
    while cur is not None:
        if cur.get("visible") == "0" or (inner and cur.get("collapsed") == "1"):
            return True
        cur, inner = cells.get(cur.get("parent")), True
    return False


def is_frame(style):
    """中に部品を入れるための枠か。番号の丸などを子に持つだけの箱は枠とみなさない"""
    st = style_map(style or "")
    return "swimlane" in st or "group" in st or st.get("container") == "1" or "umlFrame" in st.get("shape", "")


def ancestors(cells, cid):
    seen = set()
    cur = cells.get(cid)
    while cur is not None and cur.get("parent") not in (None, "0", "1") and cur.get("parent") not in seen:
        seen.add(cur.get("parent"))
        cur = cells.get(cur.get("parent"))
    return seen


def path_points(d):
    toks = re.findall(r"[MLCQZmlcqz]|-?\d+(?:\.\d+)?", d)
    pts, i, cmd = [], 0, None
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t.upper()
            i += 1
            continue
        n = {"M": 2, "L": 2, "Q": 4, "C": 6}.get(cmd, 2)
        nums = [float(v) for v in toks[i:i + n]]
        if len(nums) < n:
            break
        pts.append((nums[-2], nums[-1]))  # 曲線は終点だけ使う（近似）
        i += n
    return pts


def merge_straight(pts):
    """同じ点の重複と、一直線上の途中の点を除く（交差の跳び越しの弧は、直線の途中の短い区間として出てくる）"""
    out = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < 0.5 and abs(out[-1][1] - p[1]) < 0.5:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < 0.5 and abs(b[0] - c[0]) < 0.5) or (abs(a[1] - b[1]) < 0.5 and abs(b[1] - c[1]) < 0.5):
            out.pop(i)
        else:
            i += 1
    return out


def svg_groups(svg_path):
    root = ET.parse(svg_path).getroot()
    groups = {}
    for g in root.iter(f"{SVG}g"):
        cid = g.get("data-cell-id")
        if cid and cid not in groups:
            groups[cid] = g
    return groups


def own_parts(group):
    """その部品だけの要素。中の箱や線の子は、親の g の内側に入れ子で出るので除く"""
    for e in group:
        if not e.get("data-cell-id"):
            yield e
            yield from own_parts(e)


def drawn_box(e):
    """図形1つの外接矩形。四角・楕円・直線だけのパス（ひし形・台形など）を見る。回転しているものは対象外"""
    if e.get("transform"):
        return None
    tag = e.tag.rsplit("}", 1)[-1]
    try:
        if tag == "rect":
            return tuple(float(e.get(k)) for k in ("x", "y", "width", "height"))
        if tag == "ellipse":
            cx, cy, rx, ry = (float(e.get(k)) for k in ("cx", "cy", "rx", "ry"))
            return cx - rx, cy - ry, 2 * rx, 2 * ry
        if tag == "path" and e.get("fill") != "none":
            pts = path_points(e.get("d", ""))
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)) if pts else None
    except (TypeError, ValueError):
        pass
    return None


def find_offset(groups, rects, lifelines=()):
    """SVG と .drawio の座標のずれ。大きさの合う図形で多数決を取る（ライフラインは、見出しの下の中央から始まる縦の破線で測る）"""
    votes = {}
    for cid, (x, y, w, h) in rects.items():
        for e in own_parts(groups[cid]) if cid in groups else ():
            if cid in lifelines and e.get("stroke-dasharray") and path_points(e.get("d", "")):
                px, py = path_points(e.get("d", ""))[0]
                key = (round(px - x - w / 2), round(py - y - h))
                votes[key] = votes.get(key, 0) + 1
                break
            box = drawn_box(e)
            if box and abs(box[2] - w) < 0.6 and abs(box[3] - h) < 0.6:
                key = (round(box[0] - x), round(box[1] - y))
                votes[key] = votes.get(key, 0) + 1
                break
    return max(votes, key=votes.get) if votes else None


def clip(p, q, rect, inset=INSET):
    """線分 pq が矩形の内側（inset だけ縮めたもの。負なら広げたもの）を通るか（Liang–Barsky）"""
    x, y, w, h = rect
    xmin, ymin, xmax, ymax = x + inset, y + inset, x + w - inset, y + h - inset
    if xmin >= xmax or ymin >= ymax:
        return False
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - xmin), (dx, xmax - p[0]), (-dy, p[1] - ymin), (dy, ymax - p[1])):
        if pp == 0:
            if qq < 0:
                return False
        else:
            t = qq / pp
            if pp < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return t1 - t0 > 1e-6


def along_side(p, q, rect, least=12.0):
    """線分 pq が、箱の辺の上を least 以上走っているか"""
    for a in (0, 1):   # 0: 横の線分と上下の辺、1: 縦の線分と左右の辺
        o = 1 - a
        if abs(p[o] - q[o]) < 0.5 and min(abs(p[o] - rect[o]), abs(p[o] - rect[o] - rect[o + 2])) < 2.0:
            lo, hi = max(min(p[a], q[a]), rect[a]), min(max(p[a], q[a]), rect[a] + rect[a + 2])
            if hi - lo >= least:
                return True
    return False


def label_box(group):
    """ラベルの外接矩形。draw.io の SVG はラベル文字の代替画像を <switch> の中に置く"""
    for sw in own_parts(group):
        for img in sw.iter(f"{SVG}image") if sw.tag == f"{SVG}switch" else ():
            try:
                return (float(img.get("x")), float(img.get("y")),
                        float(img.get("width")), float(img.get("height")))
            except (TypeError, ValueError):
                return None
    return None


def text_width(value, font_size=12.0):
    """ラベルの文字の幅の見積もり（全角1字 13px・半角1字 7px を 12px の字の大きさとして拡大縮小）。
    改行（<br>）があれば最も長い行の幅"""
    lines = re.split(r"<br\s*/?>|\n", value or "", flags=re.I)
    best = 0.0
    for line in lines:
        line = re.sub(r"<[^>]+>", "", line).replace("&nbsp;", " ")
        line = re.sub(r"&[a-z]+;|&#\d+;", "x", line)
        best = max(best, sum(13.0 if ord(ch) > 0xFF else 7.0 for ch in line))
    return best * font_size / 12.0


def box_overlap(a, b, shrink=1.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (ax + shrink < bx + bw - shrink and bx + shrink < ax + aw - shrink and
            ay + shrink < by + bh - shrink and by + shrink < ay + ah - shrink)


def collinear_overlap(a, b):
    (a1, a2), (b1, b2) = a, b
    if abs(a1[1] - a2[1]) < 0.5 and abs(b1[1] - b2[1]) < 0.5 and abs(a1[1] - b1[1]) < 0.5:
        lo = max(min(a1[0], a2[0]), min(b1[0], b2[0]))
        hi = min(max(a1[0], a2[0]), max(b1[0], b2[0]))
        return hi - lo
    if abs(a1[0] - a2[0]) < 0.5 and abs(b1[0] - b2[0]) < 0.5 and abs(a1[0] - b1[0]) < 0.5:
        lo = max(min(a1[1], a2[1]), min(b1[1], b2[1]))
        hi = min(max(a1[1], a2[1]), max(b1[1], b2[1]))
        return hi - lo
    return 0.0


def near_parallel(a, b):
    """平行な2本の線分が 0.5〜PARALLEL_GAP px の間隔で並ぶ区間の長さ（重なっている＝間隔 0 は数えない）"""
    (a1, a2), (b1, b2) = a, b
    if abs(a1[1] - a2[1]) < 0.5 and abs(b1[1] - b2[1]) < 0.5:
        gap = abs(a1[1] - b1[1])
        lo, hi = max(min(a1[0], a2[0]), min(b1[0], b2[0])), min(max(a1[0], a2[0]), max(b1[0], b2[0]))
    elif abs(a1[0] - a2[0]) < 0.5 and abs(b1[0] - b2[0]) < 0.5:
        gap = abs(a1[0] - b1[0])
        lo, hi = max(min(a1[1], a2[1]), min(b1[1], b2[1])), min(max(a1[1], a2[1]), max(b1[1], b2[1]))
    else:
        return 0.0
    return hi - lo if 0.5 < gap < PARALLEL_GAP else 0.0


# ---------------------------------------------------------------- 文字の収まり・見栄え

def outside_label(st):
    """ラベルを図形の外（上下左右）に出す図形か"""
    return st.get("verticalLabelPosition") in ("top", "bottom") or st.get("labelPosition") in ("left", "right")


def longest_word(value, font_size):
    """折り返せない語（半角の連なり）のうち最も長いものの幅。全角は1字ずつ折り返せる"""
    text = re.sub(r"<[^>]+>|&[a-z]+;|&#\d+;", " ", value or "")
    words = re.findall(r"[!-~]+", text)
    return max((len(w) for w in words), default=0) * 7.0 * font_size / 12.0


def overflow(cell, r, lb):
    """箱の中の文字が箱に収まらないときの説明。収まっていれば None"""
    st = style_map(cell.get("style") or "")
    if outside_label(st) or "text" in st:
        return None
    w, h = r[2], r[3]
    fs = float(st.get("fontSize") or 12)
    shape = st.get("shape", "")
    tw, th = min(text_width(cell.get("value"), fs) * 12.0 / 13.0, w), lb[3]
    if "rhombus" in st or shape == "rhombus":
        use = tw / w + th / h
        if use > 1.05:
            return f"ひし形の辺から文字が出ている。幅か高さを {use:.1f} 倍にするか、文字を短くする"
        return None
    if "ellipse" in st and shape in ("", "ellipse", "doubleEllipse"):
        use = (tw / w) ** 2 + (th / h) ** 2
        if use > 1.1:
            return f"楕円から文字が出ている。幅を {w * use ** 0.5:.0f}px 以上にする"
        return None
    room = h
    if shape.startswith("cylinder"):
        room = h - 2 * float(st.get("size") or 15)
    elif shape == "document":
        room = h * (1 - float(st.get("size") or 0.3)) + 4
    if th > room + 1:
        return f"文字の高さ {th:.0f}px が、文字を置ける高さ {room:.0f}px を超えている。箱を {th - room + 10:.0f}px 高くするか、文字を減らす"
    word = longest_word(cell.get("value"), fs) if st.get("whiteSpace") == "wrap" else max(lb[2], 0)
    if word > w - 4:
        return f"折り返せない文字の幅 {word:.0f}px が箱の幅 {w:.0f}px を超えている。箱を {word - w + 20:.0f}px 広げる"
    return None


def cross_point(a, b, p, q):
    """2本の線分が、どちらの端でもない所で交わるか"""
    def side(o, s, t):
        return (s[0] - o[0]) * (t[1] - o[1]) - (s[1] - o[1]) * (t[0] - o[0])
    d1, d2, d3, d4 = side(p, q, a), side(p, q, b), side(a, b, p), side(a, b, q)
    return d1 * d2 < -1 and d3 * d4 < -1


def straddles(lb, r, slack=2.0):
    """ラベルが枠の辺にまたがっているか（完全に内側か完全に外側なら False）"""
    inner = (r[0] - slack <= lb[0] and lb[0] + lb[2] <= r[0] + r[2] + slack and
             r[1] - slack <= lb[1] and lb[1] + lb[3] <= r[1] + r[3] + slack)
    return not inner and box_overlap(lb, r, slack / 2)


def straight_ports(cells, rects, containers, edges, cid):
    """曲がっている線を、2つの箱の向かい合う辺の間でまっすぐ引き直せるなら、その出口・入口の style を返す。
    1点に合流する線（汎化の木など）、別の箱や線にふさがれる線は、引き直せないものとして None を返す"""
    c, segs = edges[cid]
    src, dst = c.get("source"), c.get("target")
    if src == dst or src not in rects or dst not in rects:
        return None
    pts = merge_straight([segs[0][0]] + [t for _, t in segs]) if segs else []
    if len(pts) < 3 or src in ancestors(cells, dst) or dst in ancestors(cells, src):
        return None
    others = [(o, oc, osegs) for o, (oc, osegs) in edges.items() if o != cid and osegs]
    for _, oc, osegs in others:   # 端の点をほかの線と分け合っているなら、わざとまとめた線
        ends = (osegs[0][0], osegs[-1][1])
        if any(abs(p[0] - q[0]) + abs(p[1] - q[1]) < 1.5 for p in (pts[0], pts[-1]) for q in ends):
            return None
    ra, rb = rects[src], rects[dst]
    skip = {src, dst} | ancestors(cells, src) | ancestors(cells, dst)
    skip |= {k for k in rects if src in ancestors(cells, k) or dst in ancestors(cells, k)}

    def centre_only(k):
        """辺の中央にしかつなげない形か（丸い形と、絵の形）"""
        st = cells[k].get("style") or ""
        return any(n in st for n in ROUND_SHAPES) or "shape=mxgraph." in st or outside_label(style_map(st))

    for axis in (0, 1):   # 0: 縦の線（x をそろえる）、1: 横の線（y をそろえる）
        o = 1 - axis
        # 箱の角の近くにしか引けないなら、まっすぐでも見にくいので対象にしない
        ma, mb = (min(max(0.2 * r[axis + 2], 10), 30) for r in (ra, rb))
        lo = max(ra[axis] + ma, rb[axis] + mb)
        hi = min(ra[axis] + ra[axis + 2] - ma, rb[axis] + rb[axis + 2] - mb)
        first, second = (ra, rb) if ra[o] < rb[o] else (rb, ra)
        a0, a1 = first[o] + first[o + 2], second[o]
        if hi < lo or a1 - a0 < 20:
            continue
        ca, cb = ra[axis] + ra[axis + 2] / 2, rb[axis] + rb[axis + 2] / 2
        fixed = [v for k, v in ((src, ca), (dst, cb)) if centre_only(k)]
        spots = fixed[:1] if fixed else [ca, cb, (lo + hi) / 2]
        if len(fixed) == 2 and abs(ca - cb) > 1:
            continue
        for at in spots:
            if not lo <= at <= hi:
                continue
            line = ((at, a0), (at, a1)) if axis == 0 else ((a0, at), (a1, at))
            if any(clip(*line, r, -TOUCH_MARGIN) for k, r in rects.items() if k not in skip and k not in containers):
                continue
            if any(cross_point(*line, s, t) or near_parallel(line, (s, t)) >= 1 or collinear_overlap(line, (s, t)) >= 1
                   for _, _, osegs in others for s, t in osegs):
                continue
            down = ra[o] < rb[o]
            fa, fb = (at - ra[axis]) / ra[axis + 2], (at - rb[axis]) / rb[axis + 2]
            keys = ("X", "Y") if axis == 0 else ("Y", "X")
            hint = (f"exit{keys[0]}={fa:.4g};exit{keys[1]}={1 if down else 0};"
                    f"entry{keys[0]}={fb:.4g};entry{keys[1]}={0 if down else 1};")
            side = ("bottom", "top") if axis == 0 else ("right", "left")
            for k, facing in ((src, side[0] if down else side[1]), (dst, side[1] if down else side[0])):
                st = style_map(cells[k].get("style") or "")
                if facing in (st.get("verticalLabelPosition"), st.get("labelPosition")):
                    return hint, k   # ラベルが線の通り道に出ている
            return hint, None
    return None


def rows_of(items, axis):
    """中心がそろっている箱の並び。axis=0 なら横の行、1 なら縦の列。戻り値は並び順の id のリスト"""
    out, used = [], set()
    ids = list(items)
    for a in ids:
        if a in used:
            continue
        ca = items[a][1 - axis] + items[a][3 - axis] / 2
        line = [b for b in ids if abs(items[b][1 - axis] + items[b][3 - axis] / 2 - ca) <= 1.0]
        if len(line) > 1:
            used |= set(line)
            out.append(sorted(line, key=lambda b: items[b][axis]))
    return out


def look_warnings(cells, rects, containers, edges, labels, off, model):
    """整って見えない所の一覧。[(種類, 文)]"""
    out = []
    style = {k: style_map(cells[k].get("style") or "") for k in rects}

    def plain(k):
        """並びを見る箱か（文字だけ・番号の丸・付箋・図形の外にラベルを出す小物は除く）"""
        st = style[k]
        small = rects[k][2] < 40 and rects[k][3] < 40
        return not ("text" in st or small or st.get("shape") in ("note", "note2") or "seqDecor" in st
                    or "umlLifeline" in st.get("shape", ""))

    leaf = {k: r for k, r in rects.items() if k not in containers and plain(k)}
    lanes = {k for k in containers if k in style and "swimlane" in style[k] and style[k].get("horizontal") == "0"}

    # ALIGN: 隣り合う箱のわずかなずれ
    ids = list(leaf)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ra, rb = leaf[a], leaf[b]
            for axis, word, dirs in ((0, "横", ("上", "下")), (1, "縦", ("左", "右"))):
                o = 1 - axis
                shared = min(ra[o] + ra[o + 2], rb[o] + rb[o + 2]) - max(ra[o], rb[o])
                gap = max(ra[axis], rb[axis]) - min(ra[axis] + ra[axis + 2], rb[axis] + rb[axis + 2])
                if shared < 0.5 * min(ra[o + 2], rb[o + 2]) or not 0 <= gap <= 200:
                    continue
                diffs = [rb[o] - ra[o], rb[o] + rb[o + 2] - ra[o] - ra[o + 2],
                         rb[o] + rb[o + 2] / 2 - ra[o] - ra[o + 2] / 2]
                if min(abs(d) for d in diffs) > 0.6 and abs(diffs[2]) <= NEAR_MISS:
                    d = diffs[2]
                    out.append(("ALIGN", f"{word}に並ぶ箱「{a}」と「{b}」が {abs(d):.0f}px ずれている。"
                                         f"「{b}」を{dirs[0] if d > 0 else dirs[1]}へ {abs(d):.0f}px 動かす"))

    # GAP: 同じ親の中の行・列の間隔
    boxes = {}
    for k, r in rects.items():
        if k in lanes or not (k in containers or plain(k)):
            continue
        boxes.setdefault(cells[k].get("parent"), {})[k] = r
    for parent, items in boxes.items():
        for axis, word in ((0, "横"), (1, "縦")):
            if parent in lanes:
                continue
            for line in rows_of(items, axis):
                gaps = []
                for a, b in zip(line, line[1:]):
                    lo, hi = items[a][axis] + items[a][axis + 2], items[b][axis]
                    if hi - lo < 1:
                        continue
                    busy = any(lo - 4 <= lb[axis] + lb[axis + 2] / 2 <= hi + 4 and
                               items[a][1 - axis] - 30 <= lb[1 - axis] + lb[3 - axis] / 2
                               <= items[a][1 - axis] + items[a][3 - axis] + 30 for lb in labels.values())
                    if not busy:
                        gaps.append((hi - lo, a, b))
                if len(gaps) >= 2:
                    mn = min(gaps)
                    mx = max(g for g in gaps if g[0] < GAP_RATIO * mn[0])
                    if mx[0] - mn[0] > GAP_DIFF:
                        out.append(("GAP", f"{word}の間隔がそろっていない（「{mn[1]}」–「{mn[2]}」{mn[0]:.0f}px、"
                                           f"「{mx[1]}」–「{mx[2]}」{mx[0]:.0f}px）"))

    # MARGIN: 枠の中身の寄り
    for g in containers:
        if g not in rects or g in lanes or "seqDecor" in style[g] or "group" in style[g]:
            continue
        kids = [rects[k] for k, c in cells.items() if c.get("parent") == g and k in rects]
        kids += [lb for lb in labels.values() if rects[g][0] < lb[0] and lb[0] + lb[2] < rects[g][0] + rects[g][2]
                 and rects[g][1] < lb[1] and lb[1] + lb[3] < rects[g][1] + rects[g][3]]
        if not kids:
            continue
        x, y, w, h = rects[g]
        left = min(k[0] for k in kids) - x
        right = x + w - max(k[0] + k[2] for k in kids)
        bottom = y + h - max(k[1] + k[3] for k in kids)
        if abs(left - right) > MARGIN_DIFF:
            out.append(("MARGIN", f"枠「{g}」の左右の余白が違う（左 {left:.0f}px・右 {right:.0f}px）。中身を"
                                  f"{'左' if left > right else '右'}へ {abs(left - right) / 2:.0f}px 動かすか、枠の幅を {abs(left - right):.0f}px 詰める"))
        if bottom > max(min(left, right), 20) + MARGIN_DIFF:
            out.append(("MARGIN", f"枠「{g}」の下側が {bottom:.0f}px 空いている。枠の高さを {bottom - max(min(left, right, 30), 20):.0f}px 詰める"))

    # BEND: まっすぐ引ける線
    for cid in edges:
        found = straight_ports(cells, rects, containers, edges, cid)
        if found:
            move = f"「{found[1]}」のラベルを反対側（verticalLabelPosition=top;verticalAlign=bottom; など）へ移し、" if found[1] else ""
            out.append(("BEND", f"線「{cid}」はまっすぐ引ける。{move}出入口を {found[0]} にする"))

    # CROSS / SHARED
    ids = list(edges)
    for i, e1 in enumerate(ids):
        for e2 in ids[i + 1:]:
            (c1, s1), (c2, s2) = edges[e1], edges[e2]
            if any(cross_point(a, b, p, q) for a, b in s1 for p, q in s2):
                out.append(("CROSS", f"線「{e1}」と「{e2}」が交差している。箱の並びか出入口を変えて減らせないか見る"))
            if not any(c1.get(k) and c1.get(k) == c2.get(k) for k in ("source", "target")):
                continue
            for me, mine, theirs, other in ((e1, s1, s2, c2), (e2, s2, s1, c1)):
                lb = labels.get(me)
                if not lb or (other.get("value") or "") == (edges[me][0].get("value") or ""):
                    continue
                cx, cy = lb[0] + lb[2] / 2, lb[1] + lb[3] / 2
                for a, b in mine:
                    for p, q in theirs:
                        if collinear_overlap((a, b), (p, q)) < MIN_OVERLAP:
                            continue
                        ax = 0 if abs(a[1] - b[1]) < 0.5 else 1
                        lo = max(min(a[ax], b[ax]), min(p[ax], q[ax]))
                        hi = min(max(a[ax], b[ax]), max(p[ax], q[ax]))
                        if lo <= (cx, cy)[ax] <= hi and abs((cx, cy)[1 - ax] - a[1 - ax]) < lb[3 - ax] / 2 + LABEL_FAR:
                            out.append(("SHARED", f"線「{me}」のラベルが、別の線と重なっている区間にある。"
                                                  "線が分かれた後の区間へ動かす（mxGeometry の x を変える）"))
                            break
                    else:
                        continue
                    break

    # FAR: ラベルと自分の線の間
    for cid, lb in labels.items():
        if cid not in edges:   # 線の子（番号と説明）は 2行の説明を線の上に積むので、離れ方を見ない
            continue
        segs = [(s, t) for s, t in edges[cid][1] if abs(s[0] - t[0]) + abs(s[1] - t[1]) > 1]
        near, cut = None, False
        for s, t in segs:
            dx = max(min(s[0], t[0]) - (lb[0] + lb[2]), lb[0] - max(s[0], t[0]), 0)
            dy = max(min(s[1], t[1]) - (lb[1] + lb[3]), lb[1] - max(s[1], t[1]), 0)
            d = (dx * dx + dy * dy) ** 0.5
            near = d if near is None else min(near, d)
            if d == 0 and abs(s[1] - t[1]) < 0.5:   # 横の線が文字の中を通る。中央なら線の上のラベル、端なら線が文字に触れている
                off_c = abs(lb[1] + lb[3] / 2 - s[1])
                cut |= lb[3] * 0.25 < off_c < lb[3] / 2 - 0.5
        if near is not None and near > LABEL_FAR:
            out.append(("FAR", f"線「{cid}」のラベルが線から {near:.0f}px 離れている。どの線のラベルか分かる所まで寄せる"))
        elif cut:
            out.append(("FAR", f"線「{cid}」のラベルの端に線がかかっている。横の線なら verticalAlign=bottom;spacingBottom=2 で線の上に置く"))

    # SMALL / PAGE: 図全体の大きさ
    allr = list(rects.values()) + list(labels.values()) + \
        [(min(s[0], t[0]), min(s[1], t[1]), abs(s[0] - t[0]), abs(s[1] - t[1])) for _, segs in edges.values() for s, t in segs]
    x0, y0 = min(r[0] for r in allr), min(r[1] for r in allr)
    x1, y1 = max(r[0] + r[2] for r in allr), max(r[1] + r[3] for r in allr)
    w, h = max(x1 - x0, 1), max(y1 - y0, 1)
    sizes = [float(style_map(c.get("style") or "").get("fontSize") or 12) for c in cells.values()
             if (c.get("value") or "").strip()]
    scale = min(max(min(A4_SHORT / w, A4_LONG / h), min(A4_LONG / w, A4_SHORT / h)), 0.75)
    if sizes and min(sizes) * scale < MIN_PT:
        out.append(("SMALL", f"図が {w:.0f}×{h:.0f}px あり、A4 1枚に貼ると {min(sizes):g}px の文字が {min(sizes) * scale:.1f}pt になる。"
                             "箱のラベルを2行に折る、間隔を詰める、の順に縮め、入らなければページを分ける"))
    if model.get("page") != "0" and model.get("pageWidth") and model.get("pageHeight"):
        pw, ph = float(model.get("pageWidth")), float(model.get("pageHeight"))
        x0, x1, y0, y1 = x0 - off[0], x1 - off[0], y0 - off[1], y1 - off[1]
        if x0 < 0 or y0 < 0:
            out.append(("PAGE", f"図が用紙の{'左' if x0 < 0 else ''}{'上' if y0 < 0 else ''}にはみ出している。全体を"
                                f"{f'右へ {-x0 + 20:.0f}px ' if x0 < 0 else ''}{f'下へ {-y0 + 20:.0f}px ' if y0 < 0 else ''}動かす"))
        elif x1 > pw or y1 > ph:
            out.append(("PAGE", f"図が用紙（{pw:.0f}×{ph:.0f}）からはみ出している。mxGraphModel を "
                                f'pageWidth="{max(pw, -(-(x1 + 20) // 10) * 10):.0f}" pageHeight="{max(ph, -(-(y1 + 20) // 10) * 10):.0f}" にする'))
    return out


def limit_warnings(warns):
    """種類ごとに WARN_LIMIT 件まで残し、超えた分は件数だけにする"""
    out, count = [], {}
    for kind, text in warns:
        count[kind] = count.get(kind, 0) + 1
        if count[kind] <= WARN_LIMIT:
            out.append(f"{kind:<8} {text}")
    out += [f"{k:<8} ほか {n - WARN_LIMIT} 件" for k, n in count.items() if n > WARN_LIMIT]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("drawio")
    p.add_argument("svg")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--frames", default="", help="枠とみなす四角の id（カンマ区切り）。verify.py --base が渡す")
    try:
        a = p.parse_args()
        models = load_models(a.drawio)
        page, model = models[a.page - 1]
        groups = svg_groups(a.svg)
    except SystemExit as e:
        return e.code
    except (OSError, ET.ParseError, ValueError, IndexError) as e:
        print(f"ERROR  読めない: {e}")
        return 2

    cells = cells_of(model)
    rects = abs_rects(cells)
    # シーケンス図: ライフラインは見出しだけを箱とみなす。座標のずれを測る前に縮める（非同期だけの図では、見出しのほかに測れる四角が無い）
    lifelines = {cid for cid, c in cells.items() if "umlLifeline" in (c.get("style") or "")
                 and "targetShapes" not in (c.get("style") or "")}
    for cid in lifelines:
        if cid in rects:
            st = dict(kv.partition("=")[::2] for kv in cells[cid].get("style", "").split(";") if kv)
            x, y, w, _ = rects[cid]
            rects[cid] = (x, y, w, float(st.get("size") or 40))
    off = find_offset(groups, rects, lifelines)
    if off is None:
        parts = [c for c in cells.values() if c.get("vertex") == "1" or c.get("edge") == "1"]
        if not any(c.get("edge") == "1" for c in parts):   # 空のページ、画像だけのページ
            if parts:
                print(f"WARN   [{page}] 大きさを読み取れる箱が無いので、配置は検査していない")
            print(f"ページ「{page}」/ 線 0 本 / 崩れ 0 件")
            return 0
        print(f"ERROR  [{page}] SVG と .drawio の座標を対応づけられない（ページ違い、または大きさを読み取れる箱が1つも無い）")
        return 2
    rects = {k: (x + off[0], y + off[1], w, h) for k, (x, y, w, h) in rects.items()}
    riders = {}   # 線の子は、SVG に描かれた位置を使う
    for cid, c in cells.items():
        box = next(filter(None, map(drawn_box, own_parts(groups[cid]))), None) if on_line(cells, c) and cid in groups else None
        if box:
            riders[cid] = rects[cid] = box
    # クラス図・ER図の箱（行を積む swimlane）は1つの箱として扱い、中の行は見ない
    pools = {c.get("parent") for c in cells.values() if "swimlane" in style_map(c.get("style") or "")}
    lists = {cid for cid, c in cells.items() if cid not in pools
             and any(k in (c.get("style") or "") for k in ("stackLayout", "tableLayout"))}
    rects = {k: r for k, r in rects.items() if not lists & ancestors(cells, k) and not hidden(cells, k)}
    raw_rects = rects
    rects = {k: r for k, r in rects.items() if "seqDecor=1" not in (cells[k].get("style") or "")}
    containers = {c.get("parent") for c in cells.values()} - lists - lifelines
    containers = {k for k in containers if k not in rects or is_frame(cells[k].get("style"))}
    # 背景に敷いた四角は、線のつながる箱を載せているものだけを枠とみなす（絵や番号を載せただけの箱は、線が貫けば崩れ）
    linked = {c.get(k) for c in cells.values() if c.get("edge") == "1" for k in ("source", "target")} & set(rects)
    containers |= {k for k in set(a.frames.split(",")) & set(rects) if any(encloses(rects[k], rects[o]) for o in linked)}
    groups_only = {k for k in containers if k in rects and "group" in style_map(cells[k].get("style") or "")}

    edges = {}
    for cid, c in cells.items():
        if c.get("edge") != "1" or cid not in groups:
            continue
        path = next((e for e in own_parts(groups[cid]) if e.tag == f"{SVG}path" and e.get("fill") == "none"), None)
        if path is None:
            continue
        pts = path_points(path.get("d", ""))
        edges[cid] = (c, [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)])

    problems = []
    for cid, (c, segs) in edges.items():
        for end in (c.get("source"), c.get("target")):
            st = (cells.get(end).get("style") or "") if cells.get(end) is not None else ""
            if end in rects and end not in containers and not any(s in st for s in ROUND_SHAPES):
                if any(clip(s, t, rects[end]) for s, t in segs):
                    problems.append(f"INSIDE   線「{cid}」が接続先の箱「{end}」の内側を通っている")
                elif any(along_side(s, t, rects[end]) for s, t in segs):
                    problems.append(f"TOUCH    線「{cid}」が接続先の箱「{end}」の縁に沿って走っている。出入口を別の辺にするか、"
                                    "同じ側の辺どうしなら edgeStyle=entityRelationEdgeStyle;segment=40; にして箱から離す")
        ends = {c.get("source"), c.get("target")}
        skip = set(ends)
        for e in ends:
            if e:
                skip |= ancestors(cells, e)
        # 端がライフラインか活性区間なら、同じライフラインの活性区間どうしは接して描かれるので見ない
        own_lines = {e for e in ends if e in lifelines} | {cells[e].get("parent") for e in ends
                                                          if e in cells and cells[e].get("parent") in lifelines}
        skip |= {k for k, v in cells.items() if v.get("parent") in own_lines}
        for vid, r in rects.items():
            if vid in skip or vid in containers:
                continue
            label = (cells[vid].get("value") or vid).replace("<br>", " ")[:20]
            if any(clip(s, t, r) for s, t in segs):
                mv = through_moves(segs, r)
                hint = f"。箱「{vid}」を{fmt_moves(mv)} 動かすと外れる（または線の両端の箱を寄せる）" if mv else ""
                problems.append(f"THROUGH  線「{cid}」が箱「{vid}」（{label}）を突き抜けている{hint}")
            elif any(clip(s, t, r, -TOUCH_MARGIN) for s, t in segs):
                problems.append(f"TOUCH    線「{cid}」が箱「{vid}」（{label}）の縁に沿っているか触れている")

    for cid, (c, segs) in edges.items():
        pts = merge_straight([segs[0][0]] + [t for _, t in segs]) if segs else []
        inner = list(zip(pts, pts[1:]))[1:-1]   # 端の線分（出入口の直線）は短くてよい
        if (not c.get("source") or c.get("source") != c.get("target")) and any(
                0.5 < abs(p[0] - q[0]) + abs(p[1] - q[1]) < MIN_JOG for p, q in inner):
            problems.append(f"JOG      線「{cid}」に小さな段差がある。両端の箱の中心を線の向きにそろえる")

    ids = list(edges)
    for i, e1 in enumerate(ids):
        c1, s1 = edges[e1]
        for e2 in ids[i + 1:]:
            c2, s2 = edges[e2]
            if any(c1.get(k) and c1.get(k) == c2.get(k) for k in ("source", "target")):
                continue  # 同じ箱からの分岐・同じ箱への合流は重なってよい
            run = max((collinear_overlap(x, y) for x in s1 for y in s2), default=0.0)
            if run >= MIN_OVERLAP:
                problems.append(f"OVERLAP  線「{e1}」と「{e2}」が同じ線分上に {run:.0f}px 重なっている")

    for i, e1 in enumerate(ids):
        for e2 in ids[i + 1:]:
            run = max((near_parallel(x, y) for x in edges[e1][1] for y in edges[e2][1]), default=0.0)
            if run >= MIN_OVERLAP:
                problems.append(f"PARALLEL 線「{e1}」と「{e2}」が {PARALLEL_GAP:.0f}px 未満の間隔で {run:.0f}px 並走している。"
                                "どちらかの端の箱を動かして離すか、同じ箱に入る線なら1本に合流させる")

    for vid in containers:
        c = cells.get(vid)
        if c is None or vid not in rects:
            continue
        st = style_map(c.get("style") or "")
        if "swimlane" in st:
            band = float(st.get("startSize") or 23)
        elif is_titled_container(st, c):
            band = TITLE_BAND
        else:
            continue
        x, y, w, h = rects[vid]
        lane = "swimlane" in st and st.get("horizontal") == "0"
        if lane:   # スイムレーンの左の見出し帯は帯全体
            hb = (x, y, band, h)
        else:   # 見出しが上の枠は、見出しの文字の上だけ（帯の文字の無い所を線が横切るのは構わない）
            if not (c.get("value") or "").strip():   # 見出しが空の枠には、よける文字が無い
                continue
            title = label_box(groups[vid]) if vid in groups else None
            if title and title[2] >= 0.8 * w:
                # whiteSpace=wrap の枠は、文字の代替画像が枠の幅いっぱいになる。文字の幅を見積もって狭める
                tw = text_width(c.get("value"), float(st.get("fontSize") or 12))
                align = st.get("align", "center")
                left = title[0] if align == "left" else (title[0] + title[2] - tw if align == "right"
                                                         else title[0] + (title[2] - tw) / 2)
                title = (left, title[1], tw, title[3])
            # 文字の位置を SVG から取れないときは、帯全体を見る（取れないことを「問題なし」にしない）
            hb = (title[0] - 4, y, title[2] + 8, band) if title else (x, y, w, band)
        for cid, (_, segs) in edges.items():
            if any(clip(s, t, hb, 1.0) for s, t in segs):
                problems.append(f"HEADER   線「{cid}」が枠「{vid}」の見出し（{'帯' if lane else '文字'}）を横切っている")

    for vid in containers - groups_only:
        if vid not in rects:
            continue
        x, y, w, h = rects[vid]
        sides = [((x, y), (x + w, y)), ((x, y + h), (x + w, y + h)), ((x, y), (x, y + h)), ((x + w, y), (x + w, y + h))]
        for cid, (_, segs) in edges.items():
            hit = False
            for s, t2 in segs:
                for p1, p2 in sides:
                    horiz = abs(p1[1] - p2[1]) < 0.5
                    if horiz and abs(s[1] - t2[1]) < 0.5 and abs(s[1] - p1[1]) < 6:
                        lo, hi = max(min(s[0], t2[0]), p1[0]), min(max(s[0], t2[0]), p2[0])
                        hit |= hi - lo >= 20
                    elif not horiz and abs(s[0] - t2[0]) < 0.5 and abs(s[0] - p1[0]) < 6:
                        lo, hi = max(min(s[1], t2[1]), p1[1]), min(max(s[1], t2[1]), p2[1])
                        hit |= hi - lo >= 20
            if hit:
                problems.append(f"BORDER   線「{cid}」が枠「{vid}」の辺に沿って走っている")

    labels = {cid: label_box(groups[cid]) for cid in edges}
    labels = {k: v for k, v in labels.items() if v}
    lids = list(labels)
    for i, e1 in enumerate(lids):
        for e2 in lids[i + 1:]:
            if box_overlap(labels[e1], labels[e2]):
                ox, oy = overlap_size(labels[e1], labels[e2])
                problems.append(f"LABEL    線「{e1}」と「{e2}」のラベルが {ox:.0f}×{oy:.0f}px 重なっている。"
                                f"どちらかの線の端の箱を {min(ox, oy) + 4:.0f}px 以上ずらす")
    for cid, lb in labels.items():
        for other, (_, segs) in edges.items():
            if other != cid and any(clip(s, t, lb, 1.0) for s, t in segs):
                problems.append(f"LABEL    線「{cid}」のラベルが線「{other}」の上に乗っている")
        own = edges[cid][1]
        if own:
            ex, ey, ew, eh = lb[0] - ARROW, lb[1] - ARROW, lb[2] + 2 * ARROW, lb[3] + 2 * ARROW
            if any(ex <= px <= ex + ew and ey <= py <= ey + eh for px, py in (own[0][0], own[-1][1])):
                problems.append(f"LABEL    線「{cid}」のラベルが線の端（矢印・出口）にかかっている。両端の箱の間を広げる")
        c = edges[cid][0]
        skip = {c.get("source"), c.get("target")}
        for e in list(skip):
            if e:
                skip |= ancestors(cells, e)
        for vid, r in rects.items():
            if vid not in skip and vid not in containers and box_overlap(lb, r):
                ox, oy = overlap_size(lb, r)
                problems.append(f"LABEL    線「{cid}」のラベルが箱「{vid}」に {ox:.0f}×{oy:.0f}px 重なっている。"
                                f"箱「{vid}」を{fmt_moves(box_moves(lb, r))} 動かすと外れる")

    frames = {cid: r for cid, r in raw_rects.items() if "umlFrame" in (cells[cid].get("style") or "")}
    frames.update({cid: rects[cid] for cid in containers - groups_only if cid in rects})
    for cid, lb in labels.items():
        for fid, r in frames.items():
            if straddles(lb, r):
                problems.append(f"LABEL    線「{cid}」のラベルが枠「{fid}」の辺にまたがっている。"
                                "線が枠の外（か中）を通る区間へ動かすか、枠を広げる")

    for cid, lb in riders.items():
        own = cells[cid].get("parent")
        for vid, r in rects.items():
            if vid in containers or vid == cid or cells[vid].get("parent") == own or (vid in riders and vid < cid):
                continue   # 同じ線の子どうしは check_drawio.py が見る
            if box_overlap(lb, r):
                ox, oy = overlap_size(lb, r)
                problems.append(f"LABEL    線「{own}」に付けた「{cid}」が「{vid}」に {ox:.0f}×{oy:.0f}px 重なっている。"
                                "offset を変えるか、両端の箱の間を広げる")
        for fid, r in frames.items():
            if straddles(lb, r):
                problems.append(f"LABEL    線「{own}」に付けた「{cid}」が枠「{fid}」の辺にまたがっている。"
                                "offset の x か y を変えて、枠の外（か中）に収める")

    for vid, r in rects.items():
        c = cells[vid]
        if vid in containers or vid in lifelines or vid in lists or vid not in groups or not (c.get("value") or "").strip():
            continue
        lb = label_box(groups[vid])
        if not lb:
            continue
        why = overflow(c, turned(c, r), lb)   # 文字は、回す前の向きの箱に入る
        if why:
            problems.append(f"OVERFLOW 箱「{vid}」: {why}")
        if not outside_label(style_map(c.get("style") or "")):
            continue
        for cid, (_, segs) in edges.items():
            if any(clip(s, t, lb, 1.0) for s, t in segs):
                problems.append(f"LABEL    線「{cid}」が、図形「{vid}」の外に出したラベルを横切っている。ラベルの無い辺から出し入れする")
        for other, r2 in rects.items():
            if other != vid and other not in containers and box_overlap(lb, r2):
                problems.append(f"LABEL    図形「{vid}」の外に出したラベルが箱「{other}」に重なっている")

    warns = []
    ports = {}   # (箱, 辺) -> [(線, 辺に沿った位置, 端の座標, 辺の長さ)]
    for cid, (c, segs) in edges.items():
        if not segs:
            continue
        for end, pt in ((c.get("source"), segs[0][0]), (c.get("target"), segs[-1][1])):
            if end not in rects or end in containers or end in lifelines:
                continue
            st = cells[end].get("style") or ""
            if any(sh in st for sh in ROUND_SHAPES):
                continue
            side = end_side(pt, rects[end])
            if not side:
                continue
            name, pos, length = side
            bar = min(rects[end][2:]) <= 2 * CORNER   # 活性区間のような細い棒は、上端・下端に線が付くのが正しい
            if not bar and length > 2 * CORNER and (pos < CORNER or pos > length - CORNER):
                warns.append(f"CORNER   線「{cid}」の端が箱「{end}」の角から {min(pos, length - pos):.0f}px の所に付いている。"
                             f"辺の中ほど（角から {CORNER:.0f}px 以上内側）へ寄せる")
            ports.setdefault((end, name), []).append((cid, pos, pt, length))
    for (vid, name), lst in ports.items():
        for i, (e1, p1, q1, length) in enumerate(lst):
            for e2, p2, q2, _ in lst[i + 1:]:
                if e1 == e2 or (abs(q1[0] - q2[0]) < 0.5 and abs(q1[1] - q2[1]) < 0.5):
                    continue   # 1点からの分岐・1点への合流
                gap = abs(p1 - p2)
                need = PORT_GAP_SHORT if length < PORT_SHORT else PORT_GAP
                if gap < need:
                    warns.append(f"PORT     線「{e1}」と「{e2}」が箱「{vid}」の{name}の辺で {gap:.0f}px しか離れていない。"
                                 f"{need:.0f}px 以上離すか、1点に合流させる")

    labels = {**labels, **riders}
    if not lifelines:
        warns += limit_warnings(look_warnings(cells, rects, containers, edges, labels, off, model))
    else:   # シーケンス図は位置をスクリプトが決めるので、並びは見ない
        warns += limit_warnings([w for w in look_warnings(cells, rects, containers, edges, labels, off, model)
                                 if w[0] in ("SMALL", "PAGE")])

    for m in problems:
        print(f"ERROR  [{page}] {m}")
    for m in warns:
        print(f"WARN   [{page}] {m}")
    print(f"ページ「{page}」/ 線 {len(edges)} 本 / 崩れ {len(problems)} 件" + (f" / 警告 {len(warns)} 件" if warns else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
