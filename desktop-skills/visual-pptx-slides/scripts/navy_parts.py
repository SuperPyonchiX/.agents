"""visual-pptx-slides の「紺の説明資料」スタイルの部品集。紺主体・仕組みを絵にする説明スライドを python-pptx で描く。

使い方（build_deck.py の先頭）:
    import os, sys
    SKILL_DIR = os.environ.get("SLIDE_SKILL_DIR", r"<このスキルのフォルダ>")
    sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
    from navy_parts import *          # noqa
    setup(series="生成AI活用 入門", tabs=["プロンプト", "ハーネス", "effort", "実践"])
    ... frame() で1枚ずつ描く ...
    finish("out/deck.pptx")

座標はインチ（16:9, 13.333 x 7.5）。本文領域は BY〜BB（2.15〜6.18）、左右余白 MX=0.6。
色は theme の色名（primary, primary_soft, secondary_soft, tertiary, accent_soft, warn など）。
"""
import os

import slidekit
from slidekit import Deck  # 先に読む。python-pptx が無ければ slidekit が案内を出して終了コード 2 で止める

from pptx.dml.color import RGBColor

SW, MX = 13.333, 0.6
CW = SW - 2 * MX
BY, BB = 2.15, 6.18          # 本文の上端・下端
BH = BB - BY
# グラフ部品（bar_ranking など）で area を省いたときの範囲。要点帯（y=6.32〜）と重ならないよう本文領域に揃える
slidekit.BODY = (MX, BY, CW, BH)
SERIES = ""
TABS = []
PAGES = []
deck = None

C = None


def setup(series, tabs=None, theme="navy"):
    """デッキを作る。series はパンくずの左側、tabs は右上の進捗タブ（章名のリスト）。"""
    global deck, C, SERIES, TABS
    deck = Deck(theme=theme)
    C = deck.C
    SERIES = series
    TABS = list(tabs or [])
    PAGES.clear()
    return deck


def cover(series_line, title, subtitle, chapters=None, note=None):
    """表紙。chapters = [(章名, 一言)]。"""
    s = deck.blank(page=False)
    _bg(s)
    s.text(MX, 1.2, CW, 0.5, series_line, size=18, color="sub", name="T:series")
    s.text(MX, 1.9, CW, 1.0, title, size=44, bold=True, color="primary", name="TITLE", valign="middle")
    s.text(MX, 2.95, CW, 0.6, subtitle, size=20, color="ink", name="T:subtitle")
    s.line(MX, 3.75, SW - MX, 3.75, color="rule", width=1.25)
    if chapters:
        n = len(chapters)
        tw = (CW - 0.3 * (n - 1)) / n
        for i, (t, sub) in enumerate(chapters):
            x = MX + i * (tw + 0.3)
            s.box(x, 4.15, tw, 0.65, fill="primary", radius=0.06, text=f"{i + 1}  {t}", size=18,
                  bold=True, color="white")
            s.text(x, 4.88, tw, 0.4, sub, size=14, color="sub", align="center", name="T:chsub")
    if note:
        s.text(MX, 5.9, CW, 0.5, note, size=16, bold=True, color="primary", name="T:note")
    PAGES.append(s)
    return s


def finish(out):
    """2枚目以降にページ番号を振って保存する。"""
    n = len(PAGES)
    for i, s in enumerate(PAGES, 1):
        if i == 1:
            continue
        s.text(SW - MX - 1.0, 7.08, 1.0, 0.3, f"{i} / {n}", size=10, color="sub", align="right", name="PAGE")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    deck.save(out)
    print(out)


# ---------------------------------------------------------------- 共通部品
def _bg(s):
    f = s.sl.background.fill
    f.gradient()
    f.gradient_angle = 35
    st = f.gradient_stops
    st[0].color.rgb = RGBColor.from_string(C["bg2"])
    st[0].position = 0.0
    st[1].color.rgb = RGBColor.from_string(C["bg3"])
    st[1].position = 1.0
    # 中央を白に寄せるため、白い面を大きく重ねる代わりに淡い2色のまま使う


def _link(tb, parts):
    """[(文字, URL or None)] のリンクを付ける。1つの区切りが複数の run に分かれる（_ だけ書体が違う）ので、字数で対応づける。"""
    runs = iter(tb.text_frame.paragraphs[0].runs)
    for text, url in parts:
        left = len(text)
        while left > 0:
            run = next(runs)
            left -= len(run.text)
            if url and run.text:
                run.hyperlink.address = url


def put_source(s, source):
    """出典。source は文字列か [(表示名, URL or None), ...]。URL 付きはクリックで開ける。"""
    if isinstance(source, str):
        s.text(MX, 7.08, CW - 1.0, 0.3, source, size=9, color="sub", name="SOURCE")
        return
    parts = [("出典（クリックで開く）: ", None)]
    for i, (label, url) in enumerate(source):
        parts += [("  ・  ", None)] * bool(i and url) + [(label, url)]
    segs = [(label, {"color": "primary"} if url else {}) for label, url in parts]
    _link(s.text(MX, 7.08, CW - 1.0, 0.3, [segs], size=9, color="sub", name="SOURCE"), parts)


def lead_links(s, parts):
    """リード文の一部をリンクにする。parts = [(文字, URL or None)]。"""
    segs = [(txt, {"color": "primary", "bold": True} if url else {}) for txt, url in parts]
    _link(s.text(MX, 1.5, CW, 0.5, [segs], size=17, color="ink", name="T:lead"), parts)


def frame(crumb, title, lead=None, band=None, tab=None, source=None, notes=None, title_size=30):
    """1枚の枠。band（下部の薄緑の要点帯＝そのスライドのポイント1文）は任意。図とタイトルだけでは
    要点が伝わりにくいスライドにだけ書く。省いたスライドは本文を y≈6.9 まで使ってよい。
    lead（タイトル下の1行）は省ける。省くと本文を y=1.6 から使え、図を大きく描ける。
    title_size を下げると長めの主張タイトルも1行に収まる（24pt で全角約36字）。"""
    s = deck.blank(page=False)
    _bg(s)
    s.text(MX, 0.3, 7.6, 0.4, f"{SERIES} ｜ {crumb}", size=14, color="sub", name="T:crumb")
    if tab is not None:
        tw, gap = 1.38, 0.08
        x0 = SW - MX - len(TABS) * tw - (len(TABS) - 1) * gap
        for i, t in enumerate(TABS):
            act = i == tab
            s.box(x0 + i * (tw + gap), 0.28, tw, 0.44, fill="primary" if act else "panel",
                  line=None if act else "rule", lw=1, radius=0.04, text=f"{i + 1} {t}", size=14,
                  bold=act, color="white" if act else "sub")
    s.text(MX, 0.78, CW, 0.72, title, size=title_size, bold=True, color="primary", name="TITLE",
           valign="middle")
    if lead:
        s.text(MX, 1.5, CW, 0.5, lead, size=17, color="ink", name="T:lead")
    if band:
        s.rect(MX, 6.32, CW, 0.62, fill="secondary_soft")
        s.text(MX + 0.25, 6.32, CW - 0.5, 0.62, band, size=18, bold=True, color="secondary",
               valign="middle", name="T:band")
    s.line(MX, 7.05, SW - MX, 7.05, color="rule", width=1)
    if source:
        put_source(s, source)
    if notes:
        s.notes(notes)
    PAGES.append(s)
    return s


def panel(s, x, y, w, h, label=None, kind="plain", size=16):
    fill, line, col, dash = {
        "plain": ("tertiary_soft", "tertiary", "primary", False),
        "good": ("primary_soft", "primary", "primary", False),
        "bad": ("accent_soft", "accent_line", "warn", False),
        "dash": ("panel", "muted", "sub", True),
        "white": ("panel", "rule", "ink", False),
    }[kind]
    s.box(x, y, w, h, fill=fill, line=line, lw=1.25, radius=min(0.15, h / 6), dash=dash)
    if label:
        s.text(x + 0.2, y + 0.07, w - 0.4, 0.42, label, size=size, bold=True, color=col,
               name="T:plabel")


STY = {
    "n": dict(fill="primary", line=None, color="white", bold=True),        # 依頼・結果（紺）
    "g": dict(fill="primary_soft", line="tertiary", color="ink", bold=False),  # 情報の箱
    "w": dict(fill="panel", line="rule", color="ink", bold=False),         # 白い箱
    "b": dict(fill="accent_soft", line="accent_line", color="warn", bold=True),  # 失敗
    "k": dict(fill="panel", line="primary", color="primary", bold=True),   # 強調の白箱
    "d": dict(fill="panel", line="muted", color="sub", bold=False),        # 対象外
}


def bx(s, x, y, w, h, text, st="g", size=15, align="center"):
    o = STY[st]
    s.box(x, y, w, h, fill=o["fill"], line=o["line"], lw=1.25, radius=0.08, text=text,
          size=size, bold=o["bold"], color=o["color"], align=align, dash=st == "d")


def arrow(s, x1, y1, x2, y2):
    s.line(x1, y1, x2, y2, color="primary", width=1.75, head="end")


def flow(s, x, y, w, h, items, size=15, gap=0.42):
    """items = [(文字, 様式, 幅の比)]。箱を矢印でつなぐ。"""
    tot = sum(i[2] for i in items)
    avail = w - gap * (len(items) - 1)
    cx = x
    xs = []
    for k, (t, st, r) in enumerate(items):
        bw = avail * r / tot
        bx(s, cx, y, bw, h, t, st, size)
        if k < len(items) - 1:
            arrow(s, cx + bw + 0.05, y + h / 2, cx + bw + gap - 0.05, y + h / 2)
        xs.append((cx, bw))
        cx += bw + gap
    return xs


def code(s, x, y, w, h, head, body, size=13):
    panel(s, x, y, w, h, kind="plain")
    s.text(x + 0.25, y + 0.12, w - 0.5, 0.45, head, size=16, bold=True, color="primary",
           name="T:codehead")
    paras = []
    for ln in body.split("\n"):
        if ln.startswith("#") or ln.startswith("---") or ln.endswith(":") and not ln.startswith(" "):
            paras.append([(ln, {"color": "primary", "bold": True})])
        else:
            paras.append([(ln, {})])
    s.text(x + 0.25, y + 0.6, w - 0.5, h - 0.75, paras, size=size, name="T:code")


def grid(s, x, y, w, h, header, rows, widths, styles=None, size=15, hsize=15, rowh=None):
    """見出し行（紺の文字）＋箱の行列。styles[c] で列ごとの様式。"""
    tot = sum(widths)
    gap = 0.12
    avail = w - gap * (len(widths) - 1)
    ws = [avail * v / tot for v in widths]
    hh = 0.42
    n = len(rows)
    rh = rowh or (h - hh - 0.1 - gap * (n - 1)) / n
    cx = x
    for c, head in enumerate(header):
        s.text(cx, y, ws[c], hh, head, size=hsize, bold=True, color="primary", align="center",
               valign="middle", name="T:ghead")
        cx += ws[c] + gap
    for r, row in enumerate(rows):
        cy = y + hh + 0.1 + r * (rh + gap)
        cx = x
        for c, cell in enumerate(row):
            if styles and isinstance(styles[0], list):
                st = styles[r][c]
            else:
                st = (styles or ["g"] * len(row))[c]
            bx(s, cx, cy, ws[c], rh, cell, st, size)
            cx += ws[c] + gap


# ---------------------------------------------------------------- 仕組みを描く部品
def dot(s, cx, cy, kind, d=0.22):
    """● 必要な情報 / ○ 関連する資料 / × 不要（灰）/ x 推測（赤茶）"""
    if kind == "●":
        s.circle(cx, cy, d, fill="primary")
    elif kind == "○":
        s.circle(cx, cy, d, fill="white", line="primary", lw=1.75)
    elif kind in ("×", "x"):
        s.text(cx - 0.16, cy - 0.18, 0.32, 0.36, "×", size=16, bold=kind == "x",
               color="muted" if kind == "×" else "warn", align="center", valign="middle", name="T:x")


def dots(s, x, y, w, h, rows, d=0.22):
    m = max(len(r) for r in rows)
    for i, r in enumerate(rows):
        for j, k in enumerate(r):
            if k != " ":
                dot(s, x + (j + 0.5) * w / m, y + (i + 0.5) * h / len(rows), k, d)


def legend(s, x, y, items, size=13):
    cx = x
    for k, lab in items:
        dot(s, cx + 0.12, y + 0.17, k, 0.2)
        tw = len(lab) * 0.2 + 0.2
        s.text(cx + 0.28, y, tw, 0.34, lab, size=size, color="ink", valign="middle", name="T:leg")
        cx += 0.28 + tw + 0.3


def ctxwin(s, x, y, w, h, label="コンテキストウィンドウ", kind="white", size=13):
    panel(s, x, y, w, h, kind=kind)
    s.text(x + 0.15, y + 0.06, w - 0.3, 0.34, label, size=size, bold=True,
           color="warn" if kind == "bad" else "primary", name="T:ctx")


def item(s, x, y, w, h, kind, text, size=13, st="w"):
    bx(s, x, y, w, h, "", st)
    dot(s, x + 0.22, y + h / 2, kind, 0.17)
    s.text(x + 0.42, y, w - 0.5, h, text, size=size, valign="middle",
           color="warn" if kind == "x" else "ink", name="T:item")


def dashed_loop(s, x_from, x_to, y_top, y_bot, label=None, size=12):
    """点線の差し戻し。x_from の下から出て x_to の下へ戻る。"""
    s.line(x_from, y_top, x_from, y_bot, color="secondary", width=1.25, dash=True)
    s.line(x_from, y_bot, x_to, y_bot, color="secondary", width=1.25, dash=True)
    s.line(x_to, y_bot, x_to, y_top, color="secondary", width=1.25, dash=True, head="end")
    if label:
        lo, hi = min(x_from, x_to), max(x_from, x_to)
        s.text(lo, y_bot + 0.03, max(hi - lo, 4.6), 0.32, label, size=size, color="secondary",
               name="T:loop")


# 工程図の担い手の色。diagram_core の OWN（AI=ai, 人=human, 機械=machine）と同じ担当色にする。
# 人が判断する工程は担当色で塗りつぶして目立たせる。
ACT = {"AI": ("ai_soft", "ai", "ai", "ink"),
       "機械処理": ("machine_soft", "machine", "machine", "ink"),
       "ユーザー": ("human", "human", "white", "white")}


def step(s, x, y, w, h, n, actor, title, desc):
    fill, line, col, dcol = ACT[actor]
    s.box(x, y, w, h, fill=fill, line=line, lw=1.25, radius=0.06)
    s.text(x + 0.12, y + 0.08, w - 0.2, 0.34, f"{n}  {actor}", size=13, bold=True, color=col,
           name="T:sh")
    s.text(x + 0.12, y + 0.44, w - 0.2, 0.62, title, size=14, bold=True, color=col, name="T:st")
    s.text(x + 0.12, y + 1.08, w - 0.2, h - 1.12, desc, size=12, color=dcol, name="T:sd")


def usecase(crumb, title, lead, band, inputs, skill, sk_a, sk_b, steps, loops, output, notes=None,
            source=None, tab=None, in_label="入力資料 ｜ 今回の資料", sk_label=None):
    """工程図の1枚。上に入力資料と作業手順（スキル）、下に担い手つきの番号工程・点線の差し戻し・成果物。
    steps = [(担い手 "AI"|"機械処理"|"ユーザー", 見出し, 説明)] 5〜7個
    loops = [(戻り元の番号, 戻り先の番号, ラベル)]  成果物の箱と重ならないよう、戻り元は最後から2つ目より左
    output = 文字列か [[(見出し, {"bold": True, ...})], [(補足, {})]]"""
    s = frame(f"ユースケース：{crumb}", title, lead=lead, band=band,
              tab=(len(TABS) - 1 if TABS else None) if tab is None else tab,
              source=source or [("（工程と担い手は一例）", None)], notes=notes)
    iw, ph = 3.9, 1.12
    panel(s, MX, BY, iw, ph, in_label, kind="plain", size=15)
    s.text(MX + 0.2, BY + 0.5, iw - 0.4, ph - 0.55, inputs, size=13, name="T:in")
    kx = MX + iw + 0.25
    kw = SW - MX - kx
    panel(s, kx, BY, kw, ph, sk_label or f"作業手順 ｜ Agent Skills（{skill}）", kind="plain", size=15)
    for j, (hd, tx) in enumerate([sk_a, sk_b]):
        xx = kx + 0.2 + j * (kw / 2)
        s.text(xx, BY + 0.45, kw / 2 - 0.3, 0.3, hd, size=13, bold=True, color="primary", name="T:skh")
        s.text(xx, BY + 0.74, kw / 2 - 0.3, 0.36, tx, size=12, name="T:skt")
    n = len(steps)
    gap = 0.28
    sw_ = (CW - gap * (n - 1)) / n
    sy, sh = BY + 1.5, 1.6
    xs = [MX + i * (sw_ + gap) for i in range(n)]
    yj = BY + ph + 0.16
    c1 = xs[0] + sw_ / 2
    s.line(MX + iw / 2, BY + ph, MX + iw / 2, yj, color="primary", width=1.5)
    s.line(kx + kw / 2, BY + ph, kx + kw / 2, yj, color="primary", width=1.5)
    s.line(c1, yj, kx + kw / 2, yj, color="primary", width=1.5)
    arrow(s, c1, yj, c1, sy - 0.03)
    for i, (actor, t, d) in enumerate(steps):
        step(s, xs[i], sy, sw_, sh, i + 1, actor, t, d)
        if i < n - 1:
            arrow(s, xs[i] + sw_ + 0.03, sy + sh / 2, xs[i + 1] - 0.03, sy + sh / 2)
    for a, b, lab in loops:
        dashed_loop(s, xs[a - 1] + sw_ / 2, xs[b - 1] + sw_ / 2 + 0.2 * (a < b), sy + sh, sy + sh + 0.22, lab)
    ow = 2.85
    ox = SW - MX - ow
    lx = xs[-1] + sw_ / 2
    arrow(s, lx, sy + sh, lx, sy + sh + 0.2)
    s.box(ox, sy + sh + 0.22, ow, BB - sy - sh - 0.22, fill="tertiary_soft", line="tertiary", lw=1.25, radius=0.06)
    s.text(ox + 0.2, sy + sh + 0.22, ow - 0.3, BB - sy - sh - 0.22, output, size=13, valign="middle", name="T:out")
    return s




def chain(s, x, y, items, w=1.02, h=0.65, gap=0.12, size=12, st="g"):
    """小さな箱を細い線でつなぐ「手数」の列。終端の x を返す。"""
    for j, t in enumerate(items):
        xx = x + j * (w + gap)
        bx(s, xx, y, w, h, t, st, size)
        if j < len(items) - 1:
            s.line(xx + w, y + h / 2, xx + w + gap, y + h / 2, color="primary", width=1.25)
    return x + len(items) * (w + gap) - gap


__all__ = [n for n in dir() if not n.startswith("_") and n not in ("os", "slidekit", "RGBColor", "Deck", "deck", "C", "SERIES", "TABS")]
