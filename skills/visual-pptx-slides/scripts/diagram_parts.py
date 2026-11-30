"""visual-pptx-slides の図解部品（v4）。「物は物として描く」ための部品と、図の型 J〜Q。

navy_parts の上に乗る。build_deck_navy.py の先頭で次のように読む:
    from navy_parts import *      # noqa
    from diagram_parts import *   # noqa

約束ごと（navy_parts と同じ）:
- 座標はインチ。スライドは 13.333 x 7.5。左右余白 MX=0.6。
- 色は theme の色名。担当の色は OWN で固定する:
    AI = ai / ai_soft、人 = human / human_soft、機械 = machine / machine_soft
  失敗・NG は warn / accent_soft（navy の失敗色）。
- 文字は図中のラベルだけ（12pt 以上）。説明は notes に書く。
- グループ化しない（check_deck.py が中身を検査できなくなるため）。

部品:
  curve        曲線の矢印（横向きに膨らむ3次ベジエ）
  path_arrow   折れ線の矢印（差し戻しなど）
  link         2つの箱の縁から縁へ矢印を引く。線の中点を返す（途中に書類を置く用）
  doc          書類の形（右上が折れた紙）。title / bars で中身を描く
  doc_icon     小さな書類アイコン＋下にラベル
  person       人のアイコン
  eye          目のアイコン（「人が見る」）
  mark         ✓ / × の丸（色だけに頼らず形でも区別する）
  chip         文字幅に合わせた札。幅を返す
  lanes        担当の帯（人・AI・機械）。各帯の中心 y を返す
  stepmap      右上の現在地マップ（全体図の工程のうち今どこか）

図の型:
  J lane_flow   全体像：担当の帯の上を工程が流れ、受け渡す書類が線の途中に乗る
  K match       照合：左右の札を線で結び、相手のいない札に × を付ける
  L sieve       ふるい：誤り（項目）の種類を、段ごとの担当がとらえる
  M lamps       ランプ：検査項目を丸いランプで並べる（PASS / FAIL を形と文字でも示す）
  N gauge       メーター：段階のうちどこに設定するか
  O branch      分かれ道：問いと、答えごとの進み先
  P cycle       輪：毎回まわす工程を円周に置く
  Q fanout      分解：元の項目から、分かれた先の項目へ曲線でつなぐ
"""
from lxml import etree
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

import navy_parts as _np
from slidekit import _width_units

SW, MX = 13.333, 0.6
CW = SW - 2 * MX

OWN = {"AI": ("ai", "ai_soft"), "人": ("human", "human_soft"), "機械": ("machine", "machine_soft")}


def text_w(text, size):
    """文字幅の見積もり（インチ）。全角1字 = size/72 インチ。"""
    return _width_units(text) * size / 72 * 1.04


# ---------------------------------------------------------------- 線
def _ends(shp, head, dash, color, width, s):
    ln = shp.line
    ln.color.rgb = s.d.rgb(color)
    ln.width = Pt(width)
    if dash:
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        ln.dash_style = MSO_LINE_DASH_STYLE.DASH
    if head:
        x = ln._get_or_add_ln()
        te = etree.SubElement(x, qn("a:tailEnd"))
        te.set("type", "triangle")
        te.set("w", "med")
        te.set("len", "med")


def curve(s, x1, y1, x2, y2, color="primary", width=1.75, head=True, dash=False, bend=0.5):
    """横向きに膨らむ曲線の矢印。bend は制御点の寄せ具合（0〜1）。
    左の箱の右端 → 右の箱の左端、のように横に流れる線に使う。"""
    left, top = min(x1, x2), min(y1, y2)
    w, h = max(abs(x2 - x1), 0.01), max(abs(y2 - y1), 0.01)
    b = s.shapes.build_freeform(int(Inches(x1)), int(Inches(y1)), scale=1.0)
    b.add_line_segments([(int(Inches(x2)), int(Inches(y2)))], close=False)
    shp = b.convert_to_shape()
    shp.fill.background()
    W, H = int(Inches(w)), int(Inches(h))
    path = shp._element.spPr.find(qn("a:custGeom")).find(qn("a:pathLst")).find(qn("a:path"))
    for c in list(path):
        path.remove(c)
    path.set("w", str(W))
    path.set("h", str(H))

    def pt(px, py):
        e = etree.Element(qn("a:pt"))
        e.set("x", str(int(Inches(px - left))))
        e.set("y", str(int(Inches(py - top))))
        return e
    dx = (x2 - x1) * bend
    mv = etree.SubElement(path, qn("a:moveTo"))
    mv.append(pt(x1, y1))
    cb = etree.SubElement(path, qn("a:cubicBezTo"))
    cb.append(pt(x1 + dx, y1))
    cb.append(pt(x2 - dx, y2))
    cb.append(pt(x2, y2))
    xfrm = shp._element.spPr.find(qn("a:xfrm"))
    xfrm.find(qn("a:off")).set("x", str(int(Inches(left))))
    xfrm.find(qn("a:off")).set("y", str(int(Inches(top))))
    xfrm.find(qn("a:ext")).set("cx", str(W))
    xfrm.find(qn("a:ext")).set("cy", str(H))
    _ends(shp, head, dash, color, width, s)
    shp.name = "L:curve"
    return shp


def path_arrow(s, pts, color="primary", width=1.75, head=True, dash=False):
    """折れ線の矢印。pts = [(x, y), ...]。差し戻しは下を通して dash=True。"""
    shp = s.polyline(pts, color=color, width=width)
    shp.fill.background()
    _ends(shp, head, dash, color, width, s)
    shp.name = "L:path"
    return shp


def link(s, a, b, color="primary", width=1.75, gap=0.04, dash=False, head=True):
    """箱 a=(x,y,w,h) の縁から箱 b の縁へ矢印。横に離れていれば左右の縁、そうでなければ上下の縁。
    斜めになるときは、出る側の箱の角寄り（幅の 1/4 内側）から出す。線の中点 (mx, my) を返す。"""
    ax, ay, aw, ah = a
    bx_, by, bw, bh = b
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx_ + bw / 2, by + bh / 2
    if bx_ >= ax + aw or bx_ + bw <= ax:      # 横に離れている
        if abs(bcy - acy) < (ah + bh) / 4:     # ほぼ同じ高さ → 左右の縁
            if bcx > acx:
                p1, p2 = (ax + aw + gap, acy), (bx_ - gap, bcy)
            else:
                p1, p2 = (ax - gap, acy), (bx_ + bw + gap, bcy)
        else:                                  # 斜め → 上下の縁の、相手側に寄った点
            sx = 1 if bcx > acx else -1
            if bcy < acy:
                p1, p2 = (acx + sx * aw / 4, ay - gap), (bcx - sx * bw / 4, by + bh + gap)
            else:
                p1, p2 = (acx + sx * aw / 4, ay + ah + gap), (bcx - sx * bw / 4, by - gap)
    else:                                      # 縦に並ぶ
        if bcy > acy:
            p1, p2 = (acx, ay + ah + gap), (bcx, by - gap)
        else:
            p1, p2 = (acx, ay - gap), (bcx, by + bh + gap)
    s.line(p1[0], p1[1], p2[0], p2[1], color=color, width=width, dash=dash, head="end" if head else None)
    return (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2


# ---------------------------------------------------------------- 物のアイコン
DOC_STY = {  # (塗り, 線, 見出しの色)
    "w": ("panel", "primary", "primary"),
    "g": ("primary_soft", "primary", "primary"),
    "h": ("human_soft", "human", "human"),
    "m": ("machine_soft", "machine", "machine"),
    "a": ("ai_soft", "ai", "ai"),
    "b": ("accent_soft", "warn", "warn"),
    "d": ("tertiary_soft", "muted", "muted"),
}


def doc(s, x, y, w, h, title=None, sub=None, st="w", size=14, bars=0, fold=0.2, lw=1.75, center=False):
    """書類の形。title（太字）と sub（2行まで）を中に書く。bars で灰色の行（中身のイメージ）を描く。
    center=True で文字を中央に置く（大きな書類のアイコン用）。"""
    fill, line, col = DOC_STY[st]
    f = min(fold, w / 3, h / 3)
    shp = s.polyline([(x, y), (x + w - f, y), (x + w, y + f), (x + w, y + h), (x, y + h)],
                     color=line, width=lw, fill=fill, closed=True)
    shp.name = "B:doc"
    s.polyline([(x + w - f, y), (x + w - f, y + f), (x + w, y + f)], color=line, width=lw)
    ty = y + 0.08
    if title:
        if center:
            s.text(x + 0.1, y + h * 0.18, w - 0.2, 0.45, title, size=size + 4, bold=True, color=col,
                   align="center", valign="middle", name="T:doct")
        else:
            s.text(x + 0.12, ty, w - f - 0.14, 0.38, title, size=size, bold=True, color=col, name="T:doct")
            ty += 0.4
    if sub:
        if center:
            s.text(x + 0.1, y + h * 0.18 + 0.48, w - 0.2, 0.6, sub, size=size - 1, color="sub",
                   align="center", name="T:docs")
        else:
            s.text(x + 0.12, ty, w - 0.24, min(0.62, y + h - ty - 0.05), sub, size=size - 1, color="sub",
                   name="T:docs")
            ty += 0.62
    for i in range(bars):
        bw = (w - 0.3) * (0.55 + 0.4 * ((i * 37) % 10) / 10)
        by = ty + 0.06 + i * 0.13
        if by + 0.05 > y + h - 0.06:
            break
        s.rect(x + 0.14, by, bw, 0.05, fill="rule")
    return shp


def doc_icon(s, cx, cy, w=0.42, h=0.52, st="w", label=None, size=12, lcolor="ink"):
    """小さな書類アイコン。label は下に太字で（2行まで）。"""
    x, y = cx - w / 2, cy - h / 2
    fill, line, col = DOC_STY[st]
    f = w * 0.3
    s.polyline([(x, y), (x + w - f, y), (x + w, y + f), (x + w, y + h), (x, y + h)],
               color=line, width=1.5, fill=fill, closed=True).name = "B:docicon"
    s.polyline([(x + w - f, y), (x + w - f, y + f), (x + w, y + f)], color=line, width=1.5)
    for i in range(2):
        s.rect(x + 0.07, y + h * 0.42 + i * 0.1, (w - 0.18) * (1 - 0.3 * i), 0.04, fill=line)
    if label:
        n = label.count("\n") + 1
        s.text(cx - 0.8, y + h + 0.02, 1.6, 0.26 * n + 0.04, label, size=size, bold=True, color=lcolor,
               align="center", name="T:doclab")


def person(s, cx, cy, size=0.5, color="human"):
    """人のアイコン（頭の丸＋上だけ丸い胴）。cy は全体の中心。"""
    d = size * 0.42
    s.circle(cx, cy - size * 0.27, d, fill=color).name = "B:head"
    body = s.shape(MSO_SHAPE.ROUND_2_SAME_RECTANGLE, cx - size * 0.38, cy - size * 0.02,
                   size * 0.76, size * 0.48, fill=color)
    body.adjustments[0] = 0.5
    body.name = "B:body"


def eye(s, cx, cy, w=0.55, color="human"):
    """目のアイコン（「人が見る」の印）。"""
    s.shape(MSO_SHAPE.OVAL, cx - w / 2, cy - w * 0.22, w, w * 0.44, fill="panel", line=color, lw=2).name = "B:eye"
    s.circle(cx, cy, w * 0.28, fill=color).name = "B:pupil"


def mark(s, cx, cy, kind="ok", d=0.32, color=None):
    """✓（kind="ok"）か ×（kind="ng"）の丸。色は既定で ok=machine、ng=warn。"""
    col = color or ("machine" if kind == "ok" else "warn")
    s.circle(cx, cy, d, fill=col).name = "B:mark"
    r = d / 2
    if kind == "ok":
        s.polyline([(cx - r * 0.45, cy + r * 0.02), (cx - r * 0.12, cy + r * 0.38), (cx + r * 0.5, cy - r * 0.35)],
                   color="white", width=max(1.5, d * 9))
    else:
        k = r * 0.38
        s.line(cx - k, cy - k, cx + k, cy + k, color="white", width=max(1.5, d * 9))
        s.line(cx + k, cy - k, cx - k, cy + k, color="white", width=max(1.5, d * 9))


def chip(s, x, y, text, fill="primary", color="white", size=13, h=None, line=None, anchor="left", bold=True):
    """文字幅に合わせた札。anchor="center" で x を中心にする。幅を返す。"""
    h = h or size / 72 * 1.75
    w = text_w(text, size) * 1.12 + 0.36
    if anchor == "center":
        x -= w / 2
    elif anchor == "right":
        x -= w
    s.pill(x, y, w, h, text, fill=fill, color=color, size=size, line=line, bold=bold)
    return w


def lanes(s, x, y, w, h, names=(("人", "人"), ("AI", "AI"), ("機械", "機械")), gap=0.08, label_w=0.75, size=16):
    """担当の帯。names = [(表示名, OWN のキー)]。{表示名: 帯の中心 y} を返す。"""
    n = len(names)
    lh = (h - gap * (n - 1)) / n
    ys = {}
    for i, (lab, key) in enumerate(names):
        c, soft = OWN[key]
        ly = y + i * (lh + gap)
        s.box(x, ly, w, lh, fill=soft, radius=0.08).name = "B:lane"
        s.text(x + 0.08, ly, label_w, lh, lab, size=size, bold=True, color=c, align="center",
               valign="middle", name="T:lane")
        ys[lab] = ly + lh / 2
    return ys


def stepmap(s, steps, cur, y=0.3, size=12):
    """右上の現在地マップ。steps = [(担当, 名前)]、cur は 1 始まり（0 で強調なし）。
    frame(tab=None) と組み合わせ、工程を説明するスライドで毎回同じ位置に出す。"""
    cw, gap = 1.12, 0.05
    x0 = SW - MX - len(steps) * cw - (len(steps) - 1) * gap
    for i, (o, name) in enumerate(steps, 1):
        c, soft = OWN[o]
        on = i == cur
        s.box(x0 + (i - 1) * (cw + gap), y, cw, 0.4, fill=c if on else soft, line=c, lw=1, radius=0.05,
              text=f"{i} {name}", size=size, bold=True, color="white" if on else c)


# ---------------------------------------------------------------- 型 J：全体像
def lane_flow(s, x, y, w, h, steps, artifacts=(), inputs=None, output=None, loop=None,
              lane_names=(("人", "人"), ("AI", "AI"), ("機械", "機械")), size=13):
    """担当の帯の上を工程が流れる全体像。
    steps = [(担当, "① 名前\\n2行目")]  担当は lane_names の表示名
    artifacts = [(書類の名前, 様式)]  工程 i → i+1 の線の途中に置く（len = len(steps)-1、None で置かない）
    inputs = (ラベル, 様式)  最初の工程の左に置く書類
    output = 文字  最後の工程の下に置く成果物の紺の箱
    loop = (戻り元の番号, 戻り先の番号, ラベル)  点線で下を通して戻す
    各工程の箱 (x, y, w, h) のリストを返す。"""
    ys = lanes(s, x, y, w, h, lane_names)
    n = len(steps)
    lane_h = (h - 0.08 * (len(lane_names) - 1)) / len(lane_names)
    left = x + 0.8 + (0.95 if inputs else 0)
    right = x + w - 0.08
    colw = (right - left) / n
    bw, bh = min(1.8, colw - 0.2), min(0.8, lane_h - 0.3)
    boxes = []
    for i, (o, name) in enumerate(steps):
        key = dict(lane_names)[o]
        c, soft = OWN[key]
        bx_ = left + colw * i + (colw - bw) / 2
        by = ys[o] - bh / 2
        s.box(bx_, by, bw, bh, fill="panel", line=c, lw=2.25, radius=0.08, text=name, size=size,
              bold=True, color=c)
        boxes.append((bx_, by, bw, bh))
    if inputs:
        lab, st = inputs
        ic = boxes[0][1] + bh / 2
        doc_icon(s, x + 1.2, ic - 0.08, st=st, label=lab)
        s.line(x + 1.45, ic - 0.08, boxes[0][0] - 0.05, ic - 0.08, color="primary", width=1.75, head="end")
    for i in range(n - 1):
        mx, my = link(s, boxes[i], boxes[i + 1])
        if artifacts and i < len(artifacts) and artifacts[i]:
            lab, st = artifacts[i]
            doc_icon(s, mx, my, 0.34, 0.42, st=st)
            col = DOC_STY[st][1]
            chip(s, mx + 0.22, my - 0.14, lab, fill="panel", color=col, size=12, line=col)
    if loop:
        a, b, lab = loop
        A, B = boxes[a - 1], boxes[b - 1]
        bcx = B[0] + B[2] / 2
        if A[1] > B[1] + B[3]:   # 戻り元が下の帯：左へ出てから上へ戻る（L字）
            ya = A[1] + A[3] * 0.7
            path_arrow(s, [(A[0] - 0.03, ya), (bcx, ya), (bcx, B[1] + B[3] + 0.05)], color="warn", width=1.75, dash=True)
            chip(s, A[0] - 0.12, ya + 0.06, lab, fill="accent_soft", color="warn", size=12, line="warn",
                 anchor="right")
        else:                    # 同じ帯か上の帯：下を通して戻る
            yb = max(A[1] + A[3], B[1] + B[3]) + 0.22
            path_arrow(s, [(A[0] + A[2] * 0.3, A[1] + A[3] + 0.03), (A[0] + A[2] * 0.3, yb),
                           (bcx, yb), (bcx, B[1] + B[3] + 0.05)], color="warn", width=1.75, dash=True)
            chip(s, (A[0] + bcx) / 2, yb + 0.02, lab, fill="accent_soft", color="warn", size=12, line="warn",
                 anchor="center")
    if output:   # 一番下の帯の右下に置き、最後の工程の右寄りから下ろす
        L = boxes[-1]
        ow, oh = 1.3, 0.62
        ox = x + w - ow - 0.12
        oy = y + h - oh - 0.12
        ax = max(L[0] + L[2] * 0.75, ox + 0.2)
        s.line(ax, L[1] + L[3] + 0.04, ax, oy - 0.04, color="primary", width=1.75, head="end")
        s.box(ox, oy, ow, oh, fill="primary", radius=0.08, text=output, size=13, bold=True, color="white")
    return boxes


# ---------------------------------------------------------------- 型 K：照合
def match(s, x, y, w, left, right, left_title="", right_title="", left_sub="", right_sub="",
          row_h=0.5, gap=0.14, miss_label="相手がいない", size=14):
    """左右の札を線で結ぶ照合図。
    left = [ID, ...]
    right = [(ID または None, 説明, 状態)]  状態は "ok" / "ng"。ng は右の札に赤茶の印を付ける
    right の ng には (None, 説明, "ng:札の文字") の形で札の文字を指定できる。
    左にだけある ID は × と miss_label の札を付ける。"""
    lw, rw = 1.45, 4.4
    if left_title:
        s.text(x, y, 4, 0.34, left_title, size=size + 1, bold=True, color="human", name="T:mt")
        s.text(x, y + 0.32, 4, 0.3, left_sub, size=12, color="sub", name="T:ms")
    if right_title:
        s.text(x + w - 5, y, 5, 0.34, right_title, size=size + 1, bold=True, color="primary", align="right", name="T:mt")
        s.text(x + w - 5, y + 0.32, 5, 0.3, right_sub, size=12, color="sub", align="right", name="T:ms")
    y0 = y + 0.8
    ly = {}
    for i, idv in enumerate(left):
        yy = y0 + i * (row_h + gap)
        s.box(x, yy, lw, row_h, fill="human_soft", line="human", lw=1.5, radius=row_h / 2, text=idv,
              size=size, bold=True, color="human")
        ly[idv] = yy + row_h / 2
    ry = {}
    rx = x + w - rw
    rgap = gap + (len(left) - len(right)) * (row_h + gap) / max(len(right), 1) * 0.5
    for i, (idv, desc, st) in enumerate(right):
        yy = y0 + i * (row_h + rgap)
        ok = st == "ok"
        s.box(rx, yy, rw, row_h, fill="panel", line="primary" if ok else "warn", lw=1.5, radius=0.06,
              text=desc, size=12, color="ink", align="left")
        lab = idv if ok else (st.split(":", 1)[1] if ":" in st else "NG")
        chip(s, rx - 0.1, yy + (row_h - 0.36) / 2, lab, fill="primary" if ok else "warn", size=12, h=0.36,
             anchor="right")
        if ok:
            ry[idv] = yy + row_h / 2
    tag_x = rx - 0.1 - 1.2
    for idv in left:
        if idv in ry:
            s.line(x + lw + 0.04, ly[idv], tag_x - 0.05, ry[idv], color="machine", width=2)
            mark(s, (x + lw + tag_x) / 2, (ly[idv] + ry[idv]) / 2, "ok", 0.26)
        else:
            s.line(x + lw + 0.04, ly[idv], x + lw + 0.6, ly[idv], color="warn", width=1.5, dash=True)
            mark(s, x + lw + 0.75, ly[idv], "ng", 0.26)
    miss = [i for i in left if i not in ry]
    if miss and miss_label:
        mid = ly[miss[len(miss) // 2]]
        chip(s, x + lw + 1.0, mid - 0.18, miss_label, fill="accent_soft", color="warn", size=13, h=0.36, line="warn")


# ---------------------------------------------------------------- 型 L：ふるい
def sieve(s, x, y, w, h, kinds, stages, size=13):
    """ふるい分け。kinds = [(項目, 担当キー)]、stages = [(担当キー, 見出し, 補足)]。
    左に項目の一覧、右に段ごとの枠を並べ、その段の担当の項目を ✓ 付きで入れる。"""
    kw_ = 2.55
    s.text(x, y, kw_, 0.3, "とらえる対象", size=12, bold=True, color="sub", name="T:sv")
    rh = min(0.46, (h - 0.4) / len(kinds) - 0.08)
    for i, (t, key) in enumerate(kinds):
        yy = y + 0.38 + i * (rh + 0.08)
        s.box(x, yy, kw_, rh, fill="panel", line="rule", lw=1, radius=0.06)
        s.circle(x + 0.2, yy + rh / 2, 0.14, fill=OWN[key][0])
        s.text(x + 0.35, yy, kw_ - 0.4, rh, t, size=size - 1, bold=True, valign="middle", name="T:svk")
    n = len(stages)
    sx0 = x + kw_ + 0.45
    gap = 0.3
    sw_ = (x + w - sx0 - gap * (n - 1)) / n
    s.line(x + kw_ + 0.06, y + h / 2, sx0 - 0.06, y + h / 2, color="primary", width=1.75, head="end")
    for j, (key, head, note) in enumerate(stages):
        c, soft = OWN[key]
        xx = sx0 + j * (sw_ + gap)
        s.box(xx, y, sw_, h, fill=soft, line=c, lw=2, radius=0.12)
        s.text(xx + 0.15, y + 0.08, sw_ - 0.3, 0.36, head, size=size + 2, bold=True, color=c, name="T:svh")
        s.text(xx + 0.15, y + 0.44, sw_ - 0.3, 0.3, note, size=12, color="sub", name="T:svn")
        mine = [t for t, k in kinds if k == key]
        for k, t in enumerate(mine):
            yy = y + 0.85 + k * (rh + 0.1)
            s.box(xx + 0.15, yy, sw_ - 0.3, rh, fill="panel", line=c, lw=1.5, radius=0.06)
            mark(s, xx + 0.36, yy + rh / 2, "ok", 0.24, color=c)
            s.text(xx + 0.55, yy, sw_ - 0.75, rh, t, size=size - 1, bold=True, valign="middle", name="T:svi")
        if j < n - 1:
            s.line(xx + sw_ + 0.04, y + h / 2, xx + sw_ + gap - 0.04, y + h / 2, color="muted", width=1.5, head="end")


# ---------------------------------------------------------------- 型 M：ランプ
def lamps(s, x, y, w, items, title=None, key="機械", results=None, size=14):
    """検査項目のランプ。items = [(記号, ラベル)]。
    results = None なら枠だけ（仕組みの説明）。results = [("ok"|"ng", 理由)] なら結果の行を縦に並べる。
    戻り値は枠の (x, y, w, h)。"""
    c, soft = OWN[key]
    if results is None:
        h = 2.05
        s.box(x, y, w, h, fill=soft, line=c, lw=2, radius=0.14)
        if title:
            s.text(x + 0.2, y + 0.1, w - 0.4, 0.36, title, size=size + 2, bold=True, color=c, name="T:lt")
        n = len(items)
        cw = (w - 0.4) / n
        for i, (sym, lab) in enumerate(items):
            cx = x + 0.2 + cw * (i + 0.5)
            s.circle(cx, y + 0.95, 0.62, fill="panel", line=c, lw=2.5, text=sym, size=size, bold=True, color=c)
            s.text(cx - cw / 2, y + 1.32, cw, 0.62, lab, size=size - 1, bold=True, align="center", name="T:ll")
        return (x, y, w, h)
    rh, gap = 0.56, 0.12
    for i, ((sym, lab), (st, why)) in enumerate(zip(items, results)):
        yy = y + i * (rh + gap)
        ok = st == "ok"
        s.box(x, yy, w, rh, fill=soft if ok else "accent_soft", line=c if ok else "warn", lw=1.5, radius=0.08)
        mark(s, x + 0.3, yy + rh / 2, "ok" if ok else "ng", 0.32)
        s.text(x + 0.55, yy, 2.6, rh, f"{sym} {lab}", size=size, bold=True, color="primary", valign="middle", name="T:lr")
        chip(s, x + 3.2, yy + (rh - 0.34) / 2, "PASS" if ok else "FAIL", fill=c if ok else "warn", size=12, h=0.34)
        if why:
            s.text(x + 4.05, yy, w - 4.15, rh, why, size=size - 1, valign="middle", name="T:lw")
    return (x, y, w, len(items) * (rh + gap) - gap)


# ---------------------------------------------------------------- 型 N：メーター
def gauge(s, x, y, levels, level, w=1.6, seg_h=0.32, gap=0.06, key="AI", note=None, size=12):
    """縦のメーター。levels = 下から順の段階名、level = 選んだ段の番号（0 始まり、None で「設定なし」）。"""
    c, soft = OWN[key]
    n = len(levels)
    if level is None:
        s.box(x, y, w, n * (seg_h + gap), fill="tertiary_soft", radius=0.08, text=note or "設定なし",
              size=size + 1, bold=True, color="muted")
        return
    for k in range(n):
        yy = y + (n - 1 - k) * (seg_h + gap)
        on = k <= level
        s.box(x, yy, 0.5, seg_h, fill=c if on else "panel", line=c, lw=1.25, radius=0.05)
        s.text(x + 0.58, yy - 0.02, w - 0.58, seg_h + 0.04, levels[k], size=size, bold=k == level,
               color=c if k == level else "muted", valign="middle", name="T:gl")
    chip(s, x + w / 2, y + n * (seg_h + gap) + 0.06, levels[level], fill="primary", size=size + 1, anchor="center")
    if note:
        s.text(x - 0.2, y + n * (seg_h + gap) + 0.5, w + 0.4, 0.8, note, size=size, align="center", name="T:gn")


# ---------------------------------------------------------------- 型 O：分かれ道
def branch(s, x, y, w, question, options, size=14, opt_h=0.62):
    """問い（紺の六角形）と、答えごとの進み先。options = [(答えの言葉, 進み先の文字, 様式 "a"|"m"|"h"|"b")]。
    戻り値は下端の y。"""
    qh = 0.55
    s.shape(MSO_SHAPE.HEXAGON, x, y, w, qh, fill="primary", text=question, size=size, bold=True, color="white")
    n = len(options)
    gap = 0.15
    ow = (w - gap * (n - 1)) / n
    yj = y + qh + 0.18
    s.line(x + w / 2, y + qh, x + w / 2, yj, color="primary", width=1.5)
    if n > 1:
        s.line(x + ow / 2, yj, x + w - ow / 2, yj, color="primary", width=1.5)
    for i, (ans, dest, st) in enumerate(options):
        cx = x + i * (ow + gap) + ow / 2
        s.line(cx, yj, cx, yj + 0.32, color="primary", width=1.5, head="end")
        if ans:
            s.text(cx + 0.05, yj, ow / 2 - 0.05, 0.3, ans, size=12, bold=True, color="primary", name="T:ba")
        fill, line, col = DOC_STY[st] if st != "b" else ("accent_soft", "warn", "warn")
        s.box(x + i * (ow + gap), yj + 0.36, ow, opt_h, fill=fill, line=line, lw=1.5, radius=0.08,
              text=dest, size=size - 1, bold=True, color=col)
    return yj + 0.36 + opt_h


# ---------------------------------------------------------------- 型 P：輪
def cycle(s, cx, cy, r, nodes, center=None, d=1.15, size=12):
    """毎回まわす工程を円周に置く。nodes = [(担当キー, 文字)]。人の工程は塗りで目立たせる。"""
    import math
    s.circle(cx, cy, r * 2, fill=None, line="rule", lw=2).name = "B:ring"
    n = len(nodes)
    for i, (key, t) in enumerate(nodes):
        a = -math.pi / 2 + i * 2 * math.pi / n
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        c, soft = OWN[key]
        human = key == "人"
        s.circle(x, y, d, fill=c if human else soft, line=c, lw=2, text=t, size=size, bold=True,
                 color="white" if human else c)
    if center:
        s.text(cx - r * 0.7, cy - 0.5, r * 1.4, 1.0, center, size=size + 2, bold=True, color="human",
               align="center", valign="middle", name="T:cc")


# ---------------------------------------------------------------- 型 Q：分解
def fanout(s, sources, targets, color_of=None):
    """元の項目から分かれた先へ曲線でつなぐ。
    sources = {名前: (x, y, w, h)}、targets = [(元の名前, (x, y, w, h))]。
    color_of = {元の名前: 色名}。元の右端中央 → 先の左端中央。"""
    for src, box in targets:
        a = sources[src]
        col = (color_of or {}).get(src, "primary")
        curve(s, a[0] + a[2] + 0.03, a[1] + a[3] / 2, box[0] - 0.05, box[1] + box[3] / 2, color=col, width=1.5)


__all__ = [n for n in dir() if not n.startswith("_") and n not in ("etree", "qn", "Inches", "Pt", "MSO_SHAPE")]
