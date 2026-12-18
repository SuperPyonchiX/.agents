#!/usr/bin/env python3
"""書き出した SVG から、実際に描かれた線の経路を取り出して配置の崩れを検査する。

check_drawio.py は XML の構造しか見ない。線の経路は draw.io が描画時に決めるので、
「線が関係ない箱を突き抜ける」「別々の線が同じ線分に重なって見分けられない」は
書き出した SVG を見ないと分からない。目視で見落としやすいので、機械で拾う。

検査項目（すべて ERROR）:
  THROUGH  線が、自分の source / target でもその入れ物でもない箱の内側を通っている
  INSIDE   線が、自分の source / target の四角い箱の内側を通っている（矢印が箱の中で止まる、箱の中を横断する）
  TOUCH    線が、そういう箱の縁に沿って走るか、4px 以内まで寄っている（枠線と重なって見分けられない）
  OVERLAP  source も target も異なる2本の線が、同じ直線上で 20px 以上重なっている
  HEADER   線が、スイムレーンの見出し帯（左端の名前の帯）か、囲み枠の見出しの文字の上を横切っている。
           囲み枠は swimlane と、見出しを上に置く普通のコンテナ（container=1・verticalAlign=top）の両方
  BORDER   線が、枠の辺に沿って 20px 以上走っている（枠線と見分けられない）
  PARALLEL 2本の線が 12px 未満の間隔で 20px 以上並走している（重なってはいないが二重線に見える。同じ箱に入る線も対象）
  JOG      線の途中に 16px 未満の短い折れ（段差）がある。つながる箱の中心がわずかにずれているときに出る
  LABEL    線のラベル同士が重なっている、線のラベルが別の線の上に乗っている、
           線のラベルが無関係の箱に重なっている、または自分の線の端（矢印の先端・出口）にかかっている

指摘には、測った量（重なりの幅×高さ、重なる長さ、並走の間隔）と、直すために動かす量
（「箱を上へ 18px か下へ 42px」）を付ける。動かす量は spec.json の座標にそのまま足し引きできる。
斜めの線分が突き抜けるときは量を出さない。

警告（WARN。終了コードには数えない）:
  CORNER   線の端が、接続先の四角い箱の角から 8px 以内に付いている（どの辺から出入りしているか分かりにくい）
  PORT     同じ箱の同じ辺に出入りする2本の線の端が、辺に沿って 12px 未満（辺が 48px 未満なら 8px 未満）に
           寄っている。1点から分かれる・1点に合流する線（端が同じ点）は対象外

シーケンス図のライフラインは見出しだけを箱とみなし（縦の破線は見ない）、フラグメントの枠・ガード・区切り線は
検査の対象外にする。クラス図・ER図の行を積む箱は、中の行を見ずに1つの箱として扱う。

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
from check_drawio import TITLE_BAND, is_titled_container, load_models, style_map  # noqa: E402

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
    if x - END_NEAR <= px <= x + w + END_NEAR:
        if abs(py - y) <= END_NEAR:
            return "上", px - x, w
        if abs(py - (y + h)) <= END_NEAR:
            return "下", px - x, w
    if y - END_NEAR <= py <= y + h + END_NEAR:
        if abs(px - x) <= END_NEAR:
            return "左", py - y, h
        if abs(px - (x + w)) <= END_NEAR:
            return "右", py - y, h
    return None


def cells_of(model):
    root = model.find("root")
    out = {}
    for obj in root.findall("object") + root.findall("UserObject"):
        c = obj.find("mxCell")
        if c is not None:
            c.set("id", obj.get("id", ""))
            out[c.get("id")] = c
    for c in root.findall("mxCell"):
        out[c.get("id")] = c
    return out


def abs_rects(cells):
    rects = {}

    def get(cid, depth=0):
        if cid in rects:
            return rects[cid]
        c = cells.get(cid)
        if c is None or c.get("vertex") != "1" or depth > 50:
            return None
        g = c.find("mxGeometry")
        if g is None:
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
    return rects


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


def find_offset(groups, rects):
    votes = {}
    for cid, (x, y, w, h) in rects.items():
        g = groups.get(cid)
        if g is None:
            continue
        for r in g.iter(f"{SVG}rect"):
            try:
                if abs(float(r.get("width")) - w) < 0.6 and abs(float(r.get("height")) - h) < 0.6:
                    key = (round(float(r.get("x")) - x), round(float(r.get("y")) - y))
                    votes[key] = votes.get(key, 0) + 1
                    break
            except (TypeError, ValueError):
                continue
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


def label_box(group):
    """ラベルの外接矩形。draw.io の SVG はラベル文字の代替画像を <switch> の中に置く"""
    for sw in group.iter(f"{SVG}switch"):
        for img in sw.iter(f"{SVG}image"):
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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("drawio")
    p.add_argument("svg")
    p.add_argument("--page", type=int, default=1)
    try:
        a = p.parse_args()
        models = load_models(a.drawio)
        page, model = models[a.page - 1]
        groups = svg_groups(a.svg)
    except SystemExit:
        return 2
    except (OSError, ET.ParseError, ValueError, IndexError) as e:
        print(f"ERROR  読めない: {e}")
        return 2

    cells = cells_of(model)
    rects = abs_rects(cells)
    off = find_offset(groups, rects)
    if off is None:
        print("ERROR  SVG と .drawio の座標を対応づけられない（ページ違い、または矩形の箱が1つも無い）")
        return 2
    rects = {k: (x + off[0], y + off[1], w, h) for k, (x, y, w, h) in rects.items()}
    # クラス図・ER図の箱（行を積む swimlane）は1つの箱として扱い、中の行は見ない
    lists = {cid for cid, c in cells.items() if "stackLayout" in (c.get("style") or "")}
    rects = {k: r for k, r in rects.items() if cells[k].get("parent") not in lists}
    # シーケンス図: ライフラインは見出しだけを箱とみなし、フラグメントの枠・ガード・区切り線は見ない
    lifelines = {cid for cid, c in cells.items() if "umlLifeline" in (c.get("style") or "")
                 and "targetShapes" not in (c.get("style") or "")}
    for cid in lifelines:
        if cid in rects:
            st = dict(kv.partition("=")[::2] for kv in cells[cid].get("style", "").split(";") if kv)
            x, y, w, _ = rects[cid]
            rects[cid] = (x, y, w, float(st.get("size") or 40))
    rects = {k: r for k, r in rects.items() if "seqDecor=1" not in (cells[k].get("style") or "")}
    containers = {c.get("parent") for c in cells.values()} - lists - lifelines

    edges = {}
    for cid, c in cells.items():
        if c.get("edge") != "1" or cid not in groups:
            continue
        path = next((e for e in groups[cid].iter(f"{SVG}path") if e.get("fill") == "none"), None)
        if path is None:
            continue
        pts = path_points(path.get("d", ""))
        edges[cid] = (c, [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)])

    round_shapes = ("rhombus", "ellipse", "cylinder", "umlActor", "triangle", "hexagon", "cloud", "doubleEllipse")
    problems = []
    for cid, (c, segs) in edges.items():
        for end in (c.get("source"), c.get("target")):
            st = (cells.get(end).get("style") or "") if cells.get(end) is not None else ""
            if end in rects and end not in containers and not any(s in st for s in round_shapes):
                if any(clip(s, t, rects[end]) for s, t in segs):
                    problems.append(f"INSIDE   線「{cid}」が接続先の箱「{end}」の内側を通っている")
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
        if c.get("source") != c.get("target") and any(
                0.5 < abs(p[0] - q[0]) + abs(p[1] - q[1]) < MIN_JOG for p, q in inner):
            problems.append(f"JOG      線「{cid}」に小さな段差がある。両端の箱の中心を線の向きにそろえる")

    ids = list(edges)
    for i, e1 in enumerate(ids):
        c1, s1 = edges[e1]
        for e2 in ids[i + 1:]:
            c2, s2 = edges[e2]
            if c1.get("source") == c2.get("source") or c1.get("target") == c2.get("target"):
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
            # 中の箱の g は枠の g の内側に入れ子で出るので、見出しが空の枠では中の箱のラベルを拾ってしまう
            if not (c.get("value") or "").strip():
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

    for vid in containers:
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

    warns = []
    ports = {}   # (箱, 辺) -> [(線, 辺に沿った位置, 端の座標, 辺の長さ)]
    for cid, (c, segs) in edges.items():
        if not segs:
            continue
        for end, pt in ((c.get("source"), segs[0][0]), (c.get("target"), segs[-1][1])):
            if end not in rects or end in containers or end in lifelines:
                continue
            st = cells[end].get("style") or ""
            if any(sh in st for sh in round_shapes):
                continue
            side = end_side(pt, rects[end])
            if not side:
                continue
            name, pos, length = side
            if length > 2 * CORNER and (pos < CORNER or pos > length - CORNER):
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

    for m in problems:
        print(f"ERROR  [{page}] {m}")
    for m in warns:
        print(f"WARN   [{page}] {m}")
    print(f"ページ「{page}」/ 線 {len(edges)} 本 / 崩れ {len(problems)} 件" + (f" / 警告 {len(warns)} 件" if warns else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
