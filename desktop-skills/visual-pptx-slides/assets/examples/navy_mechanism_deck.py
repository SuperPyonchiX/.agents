"""仕組みごとに図の形を考えた見本デッキ（紺の説明資料 + diagram_core の基本要素）。表紙込み19枚。

例は「ChatGPT・Claude はどう動いているか（Transformer のしくみ）」を組み込みソフト開発メンバーに説明する資料。
    python <SKILL_DIR>/assets/examples/navy_mechanism_deck.py   # → ./out/mechanism_deck.pptx
    python <SKILL_DIR>/scripts/check_deck.py out/mechanism_deck.pptx
生成物はカレントディレクトリに出る。リポジトリの外（一時フォルダなど）で実行する。

見どころ: 型（J〜S）の関数はほとんど使っていない。各スライドの仕組みに合わせて、rect・path・ellipse・chip などの
基本要素で図の形を一から組んでいる。図の形の選び方は references/mechanism-figures.md の早見表（M1〜M12）、
各ブロックの「# 図の形:」の行がその番号。真似るのは形の考え方で、座標や部品の並びをそのまま流用しない。
数値・確率・区切り・各ヘッドの役割は説明用のイメージ（スライドにも注記している）。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "scripts")))
from navy_parts import *  # noqa: E402,F401,F403
from diagram_core import *  # noqa: E402,F401,F403
import diagram_core  # noqa: E402
diagram_core.lanes.__defaults__ = ((('人', '人'), ('AI', 'AI'), ('機械', '機械')), 0.08, 0.75, 13)  # 帯の見出しを3字でも1行に

OUT = os.path.join(os.getcwd(), "out", "mechanism_deck.pptx")
setup(series="LLMのしくみ", tabs=["チャット", "入力", "文脈", "層", "出力", "学習"])
T_CHAT, T_IN, T_CTX, T_LAY, T_OUT, T_LRN = range(6)

PAPER = ("Vaswani et al. 2017", "https://arxiv.org/abs/1706.03762")
SRC = [PAPER, ("をもとに整理", None)]


# ---------------------------------------------------------------- 小さな部品
def toks(c, x, y, words, w, h=0.48, gap=0.06, size=13, hl=None, fill="primary_soft", line="tertiary"):
    """トークンの札を横に並べる。hl={index: "n"|"k"|"b"|"d"}。各札の中心 x のリストを返す。"""
    hl = hl or {}
    xs = []
    for i, t in enumerate(words):
        st = hl.get(i)
        f, l, col, b = {None: (fill, line, "ink", False), "n": ("primary", None, "white", True),
                        "k": ("panel", "primary", "primary", True), "b": ("accent_soft", "accent_line", "warn", True),
                        "d": ("panel", "muted", "muted", False)}[st]
        xx = x + i * (w + gap)
        c.rect(xx, y, w, h, fill=f, line=l, lw=1.5 if st == "k" else 1.0, radius=0.06, text=t, size=size,
               color=col, bold=b)
        xs.append(xx + w / 2)
    return xs


def arc(c, x1, x2, y, hgt, lw=2.0, color="primary", head=True, dash=False):
    """上に膨らむ弧（x1 → x2）。"""
    c.path([("M", x1, y), ("C", x1, y - hgt, x2, y - hgt, x2, y)], line=color, lw=lw, head=head, dash=dash)


def note_chip(c, x, y, text, size=12, anchor="left"):
    """たとえ話の札（白地に紺枠）。"""
    return chip(c, x, y, text, fill="panel", color="primary", line="primary", size=size, anchor=anchor)


def vec(c, x, y, cells, cw=0.22, ch=0.3):
    """ベクトル（数の並び）を濃淡の小箱で描く。cells は 0〜3 の濃さ。"""
    shades = ["tertiary_soft", "primary_soft", "tertiary", "primary"]
    for i, v in enumerate(cells):
        c.rect(x + i * cw, y, cw, ch, fill=shades[v], line="panel", lw=0.75)
    return x + len(cells) * cw


# ================================================================ 1. 表紙
cover("ChatGPT・Claudeのしくみ ｜ 組み込みソフト開発メンバー向け",
      "ChatGPT・Claudeはどう動いているか",
      "Transformer のしくみを、入力から応答まで図でつかむ",
      chapters=[("チャット", "裏で渡す文章"), ("入力", "数の列にする"), ("文脈", "Attention"),
                ("層", "FFN・積み重ね"), ("出力", "1語ずつ生成"), ("学習", "重みの決め方")],
      note="内部構成は非公開のため、公開論文の Transformer（デコーダ型）をもとにした一般的な説明です")


# ================================================================ 2. チャットの裏側
# 図の形: M11 画面と、裏で実際に渡る物を並べる（左右の対比）
s = frame("チャット", "チャットの裏側：毎回、会話全体を1本の文章にして渡す", tab=T_CHAT, title_size=28,
          lead="アプリは会話を保存しておき、毎回「システム指示＋これまでの会話＋今回の入力」をまとめてモデルに送る",
          band="モデルは前の会話を覚えていない。毎回すべてを読み直して、続きを書いている",
          source=[("Anthropic: Messages API", "https://docs.anthropic.com/en/api/messages"),
                  ("Anthropic: Context windows", "https://docs.anthropic.com/en/docs/build-with-claude/context-windows"),
                  ("をもとに整理", None)],
          notes="画面では会話が続いているように見えるが、モデル自体は状態を持たない。アプリ側が履歴を保存し、"
                "送信のたびにシステム指示・過去のやり取り・今回の入力を役割の区切りつきで1本につないで渡している。"
                "モデルはその文章の『アシスタント：』の続きを書くだけ。長い会話ほど毎回読む量が増える。")
c = Canvas("navy")
# 左：画面のチャット
px, py, pw, ph = MX, BY, 3.7, BH
c.rect(px, py, pw, ph, fill="tertiary_soft", line="tertiary", radius=0.15)
c.text(px + 0.2, py + 0.08, pw - 0.4, 0.35, "画面に見えるチャット", 14, "primary", True)
bub = [("you", "ウォッチドッグの役割は？"), ("ai", "異常で止まったソフトを\nリセットする仕組みです"),
       ("you", "タイムアウト値は\nどう決める？")]
by_ = py + 0.6
for who, t in bub:
    hh = 0.45 if "\n" not in t else 0.72
    if who == "you":
        c.rect(px + 1.0, by_, pw - 1.2, hh, fill="primary", radius=0.12, text=t, size=13, color="white", bold=True)
    else:
        c.rect(px + 0.2, by_, pw - 1.0, hh, fill="panel", line="rule", radius=0.12, text=t, size=13)
    by_ += hh + 0.22
c.rect(px + 0.2, py + ph - 0.62, pw - 0.4, 0.45, fill="panel", line="primary", lw=1.5, radius=0.1,
       text="送信 ▶", size=13, color="primary", bold=True)
# 矢印
arrow_to(c, px + pw + 0.08, py + ph / 2, px + pw + 0.62, py + ph / 2)
c.text(px + pw - 0.05, py + ph / 2 - 0.62, 0.8, 0.5, "アプリが\nつなぐ", 12, "sub", False, "center")
# 中央：モデルに渡る1本の文章
dx, dw = px + pw + 0.7, 5.25
c.rect(dx, py, dw, ph, fill="panel", line="primary", lw=1.75, radius=0.1)
c.text(dx + 0.2, py + 0.08, dw - 0.4, 0.35, "モデルに実際に渡る1本の文章", 14, "primary", True)
rows = [("システム", "あなたは組み込み開発の\nアシスタントです…", "g"),
        ("ユーザー", "ウォッチドッグの役割は？", "w"),
        ("アシスタント", "異常で止まったソフトをリセット…", "w"),
        ("ユーザー", "タイムアウト値はどう決める？", "k"),
        ("アシスタント", "▁（ここから続きを書く）", "d")]
ry = py + 0.52
rh = (ph - 0.62 - 0.08 * 4) / 5
for role, t, st in rows:
    fill, line, col = {"g": ("primary_soft", "tertiary", "ink"), "w": ("panel", "rule", "ink"),
                       "k": ("panel", "primary", "primary"), "d": ("panel", "muted", "sub")}[st]
    c.rect(dx + 0.15, ry, dw - 0.3, rh, fill=fill, line=line, lw=1.5 if st == "k" else 1.0, radius=0.06,
           dash=st == "d")
    chip(c, dx + 0.27, ry + rh / 2 - 0.17, role, fill="primary" if role != "システム" else "secondary",
         color="white", size=12)
    c.text(dx + 1.85, ry, dw - 2.05, rh, t, 13, col, st == "k", "left", "middle")
    ry += rh + 0.08
# 右：モデル
mx_ = dx + dw + 0.6
mw = SW - MX - mx_
arrow_to(c, dx + dw + 0.08, py + ph / 2, mx_ - 0.06, py + ph / 2)
c.rect(mx_, py + ph / 2 - 0.65, mw, 1.3, fill="primary", radius=0.1, text="LLM\n続きを書く", size=16,
       color="white", bold=True)
c.rect(mx_, py + ph / 2 + 1.0, mw, 0.75, fill="panel", line="primary", lw=1.5, radius=0.08,
       text="応答を画面へ\n履歴にも保存", size=13, color="primary", bold=True)
arrow_to(c, mx_ + mw / 2, py + ph / 2 + 0.67, mx_ + mw / 2, py + ph / 2 + 0.98)
c.rect(mx_, py + 0.05, mw, 0.95, fill="accent_soft", line="accent_line", radius=0.08,
       text="前回の会話は\n覚えていない", size=13, color="warn", bold=True)
c.to_pptx(s)


# ================================================================ 3. 全体像
# 図の形: M12 部品の流れ（上段）と、間を流れるデータの形（下段）の2段。戻りは下を通る点線
s = frame("全体像", "全体像：文章を数の列にし、文脈を混ぜ、次の1語の確率を出す", title_size=26,
          band="この流れを1回まわすと1トークン出る。以降、部品を左から順に拡大していく",
          source=SRC + [(" ／ ChatGPT・Claude の内部構成は非公開", None)],
          notes="デコーダ型 Transformer の全体像。上段が部品、下段がその間を流れるデータの形。"
                "選んだ1トークンを入力の末尾に足して、もう一度最初から通す（生成ループ）。"
                "学習とは、この図の各部品にある『重み』という数の値を決める作業のこと。")
c = Canvas("navy")
y0, h0 = 2.0, 1.35
els = [("文章", 1.0, "doc"), ("トークン化", 1.4, "入力"), ("埋め込み\n＋位置", 1.5, "入力"),
       ("BLOCK", 3.55, None), ("次トークン\nの確率", 1.5, "出力"), ("選んだ\n1トークン", 1.3, "out")]
gap = (CW - sum(e[1] for e in els)) / (len(els) - 1)
x = MX
pos = []
for name, w, kind in els:
    pos.append((x, w))
    if kind == "doc":
        doc(c, x, y0 + 0.1, w, h0 - 0.2, "文章", "「フラグは…」", st="w", size=14)
    elif kind == "out":
        c.rect(x, y0 + 0.2, w, h0 - 0.4, fill="panel", line="primary", lw=2, radius=0.1, text=name, size=14,
               color="primary", bold=True)
    elif name == "BLOCK":
        c.rect(x, y0 - 0.25, w, h0 + 0.5, fill="tertiary_soft", line="tertiary", lw=1.5, radius=0.12, dash=True)
        c.text(x + 0.12, y0 - 0.22, w - 0.24, 0.3, "ブロック × N層", 13, "primary", True, "center")
        bw_ = (w - 0.3 - 0.4) / 2
        box(c, x + 0.15, y0 + 0.2, bw_, h0 - 0.3, "Attention\n文脈を集める", fill="primary", line=None, size=14,
            color="white")
        arrow_to(c, x + 0.15 + bw_ + 0.05, y0 + 0.2 + (h0 - 0.3) / 2, x + 0.15 + bw_ + 0.35, y0 + 0.2 + (h0 - 0.3) / 2)
        box(c, x + 0.15 + bw_ + 0.4, y0 + 0.2, bw_, h0 - 0.3, "FFN\n加工する", fill="primary", line=None, size=14,
            color="white")
    else:
        box(c, x, y0 + 0.1, w, h0 - 0.2, name, fill="primary_soft", line="tertiary", size=14, color="ink")
    x += w + gap
for i in range(len(pos) - 1):
    a = pos[i][0] + pos[i][1] + 0.04
    b = pos[i + 1][0] - 0.04
    arrow_to(c, a, y0 + h0 / 2, b, y0 + h0 / 2)
# 章の札
chaps = [(1, "2 入力"), (2, "2 入力"), (3, "3 文脈 ・ 4 層"), (4, "5 出力")]
for i, lab in chaps:
    xx, w = pos[i]
    chip(c, xx + w / 2, y0 + h0 + 0.32, lab, fill="panel", color="primary", line="primary", size=12, anchor="center")
# 生成ループ
lx = pos[5][0] + pos[5][1] / 2
fx = pos[0][0] + pos[0][1] / 2
yl = y0 + h0 + 0.85
elbow(c, [(lx, y0 + h0 - 0.18), (lx, yl), (fx, yl), (fx, y0 + h0 - 0.08)], color="secondary", dash=True)
chip(c, (lx + fx) / 2, yl - 0.17, "文章の末尾に足して、もう一度（生成ループ ＝ 5 出力）", fill="panel",
     color="secondary", line="secondary", size=12, anchor="center")
# 下段：流れるデータの形
dy = 4.75
c.text(MX, dy - 0.42, 6, 0.34, "間を流れるデータの形", 14, "primary", True)
shapes_ = [("文字", "フラグはISRで…"), ("IDの列", "48213, 306, 1832…"), ("ベクトルの列", "トークン数 × 数千の数"),
           ("文脈込みベクトル", "中身だけ変わる"), ("確率", "語彙の数だけ")]
sw_ = (CW - 0.35 * 4) / 5
for i, (h1, h2) in enumerate(shapes_):
    xx = MX + i * (sw_ + 0.35)
    c.rect(xx, dy, sw_, 0.95, fill="panel", line="rule", radius=0.08)
    c.text(xx + 0.05, dy + 0.06, sw_ - 0.1, 0.36, h1, 13, "primary", True, "center")
    c.text(xx + 0.05, dy + 0.46, sw_ - 0.1, 0.42, h2, 12, "sub", False, "center")
    if i < 4:
        arrow_to(c, xx + sw_ + 0.04, dy + 0.475, xx + sw_ + 0.31, dy + 0.475)
note_chip(c, SW - MX, 5.82, "学習 ＝ 各部品の「重み」の値を決めること（6 学習）", anchor="right")
c.to_pptx(s)


# ================================================================ 4. トークン化
# 図の形: M1 札の列（文字 → 札 → ID の3段）
s = frame("トークン化", "トークン化：文章は部品に区切られ、番号（ID）の列になる", tab=T_IN,
          lead="区切り方はモデルごとの「語彙表」で決まる。よく出る並びは1トークン、まれな並びは細かく割れる",
          band="LLMは文字ではなくトークンIDの列を読む。長さも上限も料金もトークンで数える",
          source=[("Anthropic: Token counting", "https://docs.anthropic.com/en/docs/build-with-claude/token-counting"),
                  (" ／ 区切りとIDは説明用のイメージ", None)],
          notes="トークンは単語より細かい部品。区切り方と番号はモデルごとに違い、ここに出した区切り・番号は架空のイメージ。"
                "コンテキストウィンドウの上限、料金、速度はすべてトークン数で決まる。")
c = Canvas("navy")
c.text(MX, BY + 0.05, 1.2, 0.45, "文字", 14, "primary", True, "left", "middle")
c.rect(MX + 1.3, BY, 5.6, 0.55, fill="panel", line="primary", lw=1.5, radius=0.08,
       text="フラグはISRで立てる", size=16, color="ink", bold=True)
words = ["フラグ", "は", "IS", "R", "で", "立", "てる"]
ids = ["48213", "306", "1832", "49", "237", "6102", "9915"]
tw_, tg = 0.74, 0.06
ty = BY + 0.85
c.text(MX, ty, 1.2, 0.48, "トークン", 14, "primary", True, "left", "middle")
xs = toks(c, MX + 1.3, ty, words, tw_, gap=tg, size=14)
c.text(MX, ty + 0.75, 1.2, 0.48, "ID", 14, "primary", True, "left", "middle")
for x_, t in zip(xs, ids):
    c.rect(x_ - tw_ / 2, ty + 0.75, tw_, 0.48, fill="primary", radius=0.06, text=t, size=12, color="white", bold=True)
    arrow_to(c, x_, ty + 0.5, x_, ty + 0.73)
arrow_to(c, MX + 4.1, BY + 0.58, MX + 4.1, ty - 0.03)
# 右：語彙表
doc(c, 8.35, BY - 0.05, 2.0, 2.05, "語彙表", "数万〜十数万の\n部品とID", st="g", size=14, bars=4)
arrow_to(c, 8.3, ty + 0.25, MX + 1.3 + 7 * (tw_ + tg) + 0.05, ty + 0.25)
c.text(10.5, BY + 0.1, 2.25, 1.9, "「ISR」は\n語彙表に無いので\n「IS」+「R」に\n割れる（例）", 13, "sub")
# 下段：同じ内容でもトークン数は違う
yy = BY + 2.2
c.rect(MX, yy, CW, BB - yy, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(MX + 0.2, yy + 0.06, 8, 0.36, "同じ内容でも、書き方でトークン数が変わる（イメージ）", 14, "primary", True)
samples = [("英語", ["Set", " the", " flag", " in", " ISR"], "5"),
           ("日本語", ["フラグ", "は", "IS", "R", "で", "立", "てる"], "7"),
           ("コード", ["flag", " =", " 1", ";"], "4")]
for i, (lab, ws, n) in enumerate(samples):
    yrow = yy + 0.45 + i * 0.44
    c.text(MX + 0.25, yrow, 1.0, 0.4, lab, 13, "ink", True, "left", "middle")
    x2 = MX + 1.3
    for wd in ws:
        wpx = max(0.55, text_w(wd, 12) + 0.25)
        c.rect(x2, yrow + 0.02, wpx, 0.36, fill="panel", line="tertiary", radius=0.05, text=wd, size=12)
        x2 += wpx + 0.05
    c.text(x2 + 0.15, yrow, 1.6, 0.4, f"→ {n} トークン", 13, "primary", True, "left", "middle")
c.to_pptx(s)


# ================================================================ 5. 埋め込み
# 図の形: M4 表から1行を引く ＋ M5 意味の地図
s = frame("埋め込み", "埋め込み：IDで表を引き、意味を表すベクトルに変える", tab=T_IN, title_size=28,
          lead="表の各行が1トークン分のベクトル。表の中身（数の値）は学習で決まる",
          band="意味の近い語は近いベクトルになる。ここから先はすべてベクトルの計算",
          source=SRC + [(" ／ 値と配置はイメージ", None)],
          notes="埋め込み表は『語彙の数 × 次元数』の大きな表。IDで1行を取り出すと、その語のベクトルになる。"
                "次元数は原論文で512、大きなモデルでは数千。学習の結果、意味や使われ方が近い語はベクトルも近くなる。"
                "右の地図は数千次元を2次元に押しつぶしたイメージ。")
c = Canvas("navy")
chip(c, MX, BY + 0.55, "ID 48213（フラグ）", fill="primary", color="white", size=13)
arrow_to(c, MX + 2.25, BY + 0.72, MX + 2.65, BY + 0.72)
# 表
tx, ty, cw_, ch_ = MX + 2.65, BY + 0.05, 0.2, 0.3
nr, nc = 8, 10
for r in range(nr):
    for k in range(nc):
        hl = r == 2
        c.rect(tx + k * cw_, ty + r * ch_, cw_, ch_, fill="primary" if hl else "panel",
               line="panel" if hl else "rule", lw=0.75)
c.text(tx, ty + nr * ch_ + 0.05, nc * cw_, 0.32, "埋め込み表", 13, "primary", True, "center")
c.text(tx - 0.05, ty + nr * ch_ + 0.38, nc * cw_ + 0.1, 0.62, "行＝語彙（ID）\n列＝次元（数百〜数千）", 12, "sub", False, "center")
# 取り出したベクトル
vx = tx + nc * cw_ + 0.35
arrow_to(c, tx + nc * cw_ + 0.05, ty + 2.5 * ch_, vx - 0.05, ty + 2.5 * ch_)
vec(c, vx, ty + 2 * ch_, [3, 1, 2, 0, 3, 2], cw=0.2, ch=ch_)
c.text(vx - 0.2, ty + 3.1 * ch_, 1.6, 0.6, "フラグの\nベクトル", 12, "primary", True, "center")
note_chip(c, MX, BB - 0.4, "定数テーブルを ID で引くのと同じ（中身は学習で決まる）", size=13)
# 右：意味の地図
mx0, mw0 = 7.25, SW - MX - 7.25
c.rect(mx0, BY, mw0, BH, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(mx0 + 0.2, BY + 0.06, mw0 - 0.4, 0.36, "意味の地図（数千次元を2次元にしたイメージ）", 14, "primary", True)
clusters = [((mx0 + 1.5, BY + 1.35), [("割り込み", -0.55, -0.3), ("ISR", 0.38, 0.0), ("ハンドラ", -0.1, 0.32)], "group1"),
            ((mx0 + 4.1, BY + 1.5), [("タイマ", -0.5, -0.25), ("カウンタ", 0.15, 0.05), ("周期", -0.3, 0.38)], "group2"),
            ((mx0 + 2.2, BY + 3.05), [("フラグ", -0.4, -0.15), ("変数", 0.3, 0.15)], "group3")]
for (cx_, cy_), pts, g in clusters:
    c.ellipse(cx_, cy_, 2.1, 1.2, fill=g + "_soft", line=g, lw=1.25)
    for lab, ddx, ddy in pts:
        c.ellipse(cx_ + ddx, cy_ + ddy, 0.14, fill=g)
        c.text(cx_ + ddx + 0.1, cy_ + ddy - 0.17, 1.0, 0.34, lab, 12, "ink", True)
c.ellipse(mx0 + 4.7, BY + 3.35, 0.14, fill="muted")
c.text(mx0 + 4.8, BY + 3.18, 0.8, 0.34, "昼食", 12, "sub", True)
c.text(mx0 + 3.5, BY + 2.55, 2.2, 0.34, "遠い ＝ 意味が違う", 12, "sub")
c.to_pptx(s)


# ================================================================ 6. 位置情報
# 図の形: ×/○ 上下比較（型A）を札の列で描く。M1 の札に番号を添える
s = frame("位置情報", "位置情報：順番を足さないと「誰が誰を呼ぶか」が分からない", tab=T_IN, title_size=26,
          lead="Attention は札の集まりとして読むため、それだけでは順番が分からない",
          band="語の順番は、位置の情報としてベクトルに足し込む",
          source=[PAPER, ("Su et al. 2021 (RoPE)", "https://arxiv.org/abs/2104.09864"), ("をもとに整理", None)],
          notes="Attention は全トークンを同時に比べる仕組みなので、そのままでは並び順の情報を持たない。"
                "そこで位置ごとに決まったパターンを埋め込みに足す。原論文は sin/cos の固定パターンを足す方式、"
                "最近のモデルの多くは Q と K を位置に応じて回転させる方式（RoPE）を使う。")
c = Canvas("navy")
pw_ = CW - 3.1
for k, (lab, kind) in enumerate([("× 位置なし：札の集まりとして読む", "bad"), ("○ 位置あり：札に番号を足す", "good")]):
    yy = BY + k * 2.07
    hh = 1.92
    fill, line, col = ("accent_soft", "accent_line", "warn") if kind == "bad" else ("primary_soft", "primary", "primary")
    c.rect(MX, yy, pw_, hh, fill=fill, line=line, radius=0.12)
    c.text(MX + 0.2, yy + 0.06, pw_ - 0.4, 0.36, lab, 15, col, True)
    for j, sent in enumerate([["A", "が", "B", "を", "呼ぶ"], ["B", "が", "A", "を", "呼ぶ"]]):
        ry = yy + 0.55 + j * 0.68
        xs = toks(c, MX + 0.3, ry, sent, 0.62, h=0.44, gap=0.06, size=14, fill="panel")
        if kind == "good":
            for i, x_ in enumerate(xs):
                c.text(x_ - 0.3, ry + 0.42, 0.6, 0.26, "+" + "①②③④⑤"[i], 12, "primary", True, "center")
    ax = MX + 0.3 + 5 * 0.68 + 0.25
    arrow_to(c, ax, yy + 1.1, ax + 0.6, yy + 1.1)
    if kind == "bad":
        c.rect(ax + 0.7, yy + 0.6, 2.6, 1.0, fill="panel", line="accent_line", radius=0.1)
        c.text(ax + 0.75, yy + 0.62, 2.5, 0.34, "どちらも同じ5枚", 12, "warn", True, "center")
        toks(c, ax + 0.82, yy + 1.05, ["A", "B", "が", "を", "呼ぶ"], 0.42, h=0.4, gap=0.05, size=12, fill="panel")
        c.rect(ax + 3.45, yy + 0.6, pw_ - (ax + 3.45 - MX) - 0.2, 1.0, fill="accent_soft", line="accent_line",
               radius=0.1, text="× 誰が呼ぶか\n分からない", size=13, color="warn", bold=True)
    else:
        c.rect(ax + 0.7, yy + 0.6, 2.6, 1.0, fill="panel", line="primary", radius=0.1,
               text="A①…B③ と\nB①…A③ は別物", size=13, color="primary", bold=True)
        c.rect(ax + 3.45, yy + 0.6, pw_ - (ax + 3.45 - MX) - 0.2, 1.0, fill="primary", radius=0.1,
               text="○ 主語と\n目的語が分かる", size=13, color="white", bold=True)
# 右の注記
rx = MX + pw_ + 0.25
rw = SW - MX - rx
c.rect(rx, BY, rw, BH, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(rx + 0.15, BY + 0.08, rw - 0.3, 0.34, "たとえ", 14, "primary", True)
c.text(rx + 0.15, BY + 0.45, rw - 0.3, 1.0, "受信フレームの\nシーケンス番号と\n同じ役割", 13, "ink", True)
c.text(rx + 0.15, BY + 1.75, rw - 0.3, 0.34, "入れ方", 14, "primary", True)
c.text(rx + 0.15, BY + 2.12, rw - 0.3, 1.8, "原論文：sin/cos の\n固定パターンを足す\n\n最近のモデル：\n回転で入れる方式\n（RoPE）が多い", 12, "sub")
c.to_pptx(s)


# ================================================================ 7. Self-Attention
# 図の形: M2 太さで重みを表す弧 ＋ 下段で「前＋集めた情報＝後」の式を箱で描く
s = frame("Self-Attention", "Self-Attention：周りの語を見て、自分の意味を更新する", tab=T_CTX,
          title_size=28,
          lead="「それ」は単独では意味が決まらない。前の語を見比べ、関係の強い語の情報を多めに取り込む",
          band="「それ」が何を指すかは、文脈の語を重み付きで集めて決まる",
          source=SRC + [(" ／ 重みの値はイメージ", None)],
          notes="すべてのトークンが同時にこの処理をする。ここでは『それ』の行だけを描いた。"
                "弧の太さが重み（どれだけ情報を取り込むか）。重みの合計は100%。"
                "結果として『それ』のベクトルは『フラグを指している』という情報を含んだものに更新される。")
c = Canvas("navy")
words = ["フラグ", "は", "ISR", "で", "立て", "、", "メイン", "ループ", "で", "見る", "。", "それ", "を", "クリア"]
n = len(words)
gw = 0.05
w_ = (CW - gw * (n - 1)) / n
ty = BY + 1.55
xs = toks(c, MX, ty, words, w_, h=0.5, gap=gw, size=13, hl={11: "n", 0: "k"})
src = xs[11]
weights = {0: (52, 7.0, "primary"), 2: (12, 3.5, "primary_mid"), 9: (10, 3.0, "primary_mid"), 4: (8, 2.5, "tertiary")}
for i, (p, lw_, colr) in weights.items():
    hgt = 0.3 + (src - xs[i]) * 0.075
    arc(c, src, xs[i], ty - 0.03, hgt, lw=lw_, color=colr)
    px_, py_, al = (MX - 0.06, ty - 0.74, "left") if i == 0 else (xs[i] - 0.95, ty - 0.36, "right")      # 左端は矢じりの上に置く
    c.text(px_, py_, 0.85, 0.32, f"{p}%", 13 if p > 20 else 12, "primary", p > 20, al)
c.text(MX, BY - 0.02, 7.0, 0.34, "弧の太さ ＝ 重み（どれだけ情報を取り込むか）  残り18%は他の語", 12, "sub")
# 下：更新のしかた
yy = ty + 0.95
c.rect(MX, yy, CW, BB - yy, fill="tertiary_soft", line="tertiary", radius=0.12)
bx0 = MX + 0.3
box(c, bx0, yy + 0.27, 2.1, 1.0, "それ（前）\n何かを指す語", fill="panel", line="primary", size=14, color="primary")
c.text(bx0 + 2.15, yy + 0.47, 0.5, 0.6, "＋", 24, "primary", True, "center", "middle")
gx = bx0 + 2.7
c.rect(gx, yy + 0.17, 5.0, 1.2, fill="panel", line="rule", radius=0.08)
c.text(gx + 0.1, yy + 0.2, 4.8, 0.32, "重み付きで集めた情報", 13, "primary", True, "center")
parts = [("フラグ×52%", 1.95, "primary"), ("ISR×12%", 1.0, "primary_mid"), ("見る×10%", 1.05, "primary_mid"),
         ("他", 0.5, "tertiary")]
px_ = gx + 0.15
for lab, wv, colr in parts:
    c.rect(px_, yy + 0.62, wv, 0.5, fill=colr, radius=0.04, text=lab, size=12, color="white", bold=True)
    px_ += wv + 0.06
arrow_to(c, gx + 5.08, yy + 0.77, gx + 5.6, yy + 0.77)
box(c, gx + 5.7, yy + 0.22, SW - MX - 0.3 - (gx + 5.7), 1.1, "それ（後）\n＝「フラグ」を指す", fill="primary", line=None,
    size=15, color="white")
c.to_pptx(s)


# ================================================================ 8. Q・K・V
# 図の形: M6 段階の列（照合 → 割合 → 混ぜる）。棒の長さと線の太さで重みを示す
s = frame("Q・K・V", "Q・K・V：探す物と見出しの一致度で、中身を混ぜる", tab=T_CTX,
          title_size=28,
          lead="各トークンは自分のベクトルから Q（探したいもの）・K（見出し）・V（中身）の3つを作る",
          band="Attention は、完全一致ではなく「近さ」で引くキー・バリュー検索",
          source=SRC + [(" ／ 値はイメージ", None)],
          notes="Q・K・V は各トークンのベクトルに、学習で決まった3つの行列を掛けて作る。"
                "『それ』の Q と全トークンの K の内積（一致度）を計算し、softmax で合計100%の重みにする。"
                "その重みで各トークンの V を足し合わせたものが出力。√d で割るのは値が大きくなりすぎないようにするため。"
                "たとえ：不具合票の検索で、検索語(Q)とタグ(K)の近さに応じて本文(V)を混ぜて読むイメージ。")
c = Canvas("navy")
# 式
c.rect(SW - MX - 4.7, BY - 0.12, 4.7, 0.38, fill="panel", line="rule", radius=0.06,
       text="Attention(Q,K,V) ＝ softmax( QKᵀ / √d ) · V", size=13, color="primary", bold=True)
# Q
qy = BY + 1.4
box(c, MX, qy, 1.6, 1.1, "それ の Q\n探したいもの\n「何を指す？」", fill="primary", line=None, size=13, color="white")
# 行
rows = [("フラグ", "名詞・状態", 0.95, 62), ("ISR", "処理の名前", 0.45, 16), ("見る", "動作", 0.35, 12), ("それ", "代名詞", 0.3, 10)]
ry0 = BY + 0.75
rh, rg = 0.52, 0.2
cols = {"tok": MX + 2.05, "k": MX + 3.05, "score": MX + 4.65, "pct": MX + 6.75, "v": MX + 8.05}
heads = [("tok", "トークン", 1.0), ("k", "K 見出し", 1.5), ("score", "① Q と K の一致度", 2.0), ("pct", "② 100%に", 1.2), ("v", "③ V 中身を混ぜる", 2.2)]
for key, h, hw in heads:
    c.text(cols[key] - 0.1, BY + 0.36, hw, 0.34, h, 13, "primary", True)
for i, (tk, kk, sc, pc) in enumerate(rows):
    yy = ry0 + i * (rh + rg)
    c.rect(cols["tok"], yy, 0.9, rh, fill="primary_soft", line="tertiary", radius=0.06, text=tk, size=13)
    chip(c, cols["k"], yy + 0.08, kk, fill="panel", color="primary", line="primary", size=12)
    curve(c, MX + 1.62, qy + 0.55, cols["tok"] - 0.02, yy + rh / 2, color="tertiary", lw=1.25, head=False)
    c.rect(cols["score"], yy + 0.1, sc * 1.8, rh - 0.2, fill="primary_mid", radius=0.03)
    arrow_to(c, cols["pct"] - 0.4, yy + rh / 2, cols["pct"] - 0.08, yy + rh / 2, color="tertiary", lw=1.25)
    c.text(cols["pct"], yy, 0.9, rh, f"{pc}%", 14 if pc > 50 else 13, "primary", pc > 50, "center", "middle")
    c.rect(cols["v"], yy + 0.05, 1.5, rh - 0.1, fill="panel", line="tertiary", radius=0.05, text=f"V（{tk}）", size=12)
    curve(c, cols["v"] + 1.52, yy + rh / 2, cols["v"] + 2.0, qy + 0.55, color="primary" if pc > 50 else "tertiary",
          lw=3.5 if pc > 50 else 1.25, head=False)
ox = cols["v"] + 2.05
box(c, ox, qy - 0.05, SW - MX - ox, 1.2, "新しい「それ」\nフラグ寄りの\n意味", fill="primary", line=None, size=13, color="white")
note_chip(c, MX, BB - 0.38, "たとえ：不具合票の検索。検索語(Q)とタグ(K)の近さに応じて、本文(V)を混ぜて読む", size=13)
c.to_pptx(s)


# ================================================================ 9. 因果マスク
# 図の形: M3 濃淡の格子と、使わないマスの ×。右に学習時・生成時の小図
s = frame("因果マスク", "因果マスク：生成用のLLMは自分より前しか見ない", tab=T_CTX, title_size=28,
          lead="Attention の重みの表で、自分より後ろのマスを0にふさぐ",
          band="次を予測する仕組みなので、未来は見せない。出力は前から順に決まる",
          source=SRC + [(" ／ 重みの濃淡はイメージ", None)],
          notes="行が『見る側』、列が『見られる側』のトークン。右上の三角はふさがれている（マスク）。"
                "学習時は、文章の全位置で『次のトークン』を一度に当てる練習ができる（未来をカンニングできないから成立する）。"
                "生成時は、前から1つずつ決まり、後から前を書き換えない。"
                "組み込みのたとえ：リアルタイム処理では、まだ来ていないサンプルは使えない。")
c = Canvas("navy")
words = ["フラグ", "を", "ISR", "で", "立て", "る"]
n = len(words)
gx, gy, cs = MX + 1.25, BY + 0.55, 0.42
c.text(gx, BY - 0.02, n * cs, 0.3, "見られる側 →", 12, "sub", False, "center")
for k, w in enumerate(words):
    c.text(gx + k * cs - 0.25, BY + 0.24, cs + 0.5, 0.3, w, 12, "ink", True, "center")
    c.text(gx - 1.2, gy + k * cs, 1.1, cs, w, 12, "ink", True, "right", "middle")
shade = ["primary", "primary_mid", "tertiary", "primary_soft"]
import random
random.seed(3)
for r in range(n):
    for k in range(n):
        x_, y_ = gx + k * cs, gy + r * cs
        if k <= r:
            lvl = 0 if k == r - 1 or (r == 0) else random.choice([1, 2, 3, 3])
            c.rect(x_, y_, cs, cs, fill=shade[lvl], line="panel", lw=1)
        else:
            c.rect(x_, y_, cs, cs, fill="tertiary_soft", line="panel", lw=1)
            c.text(x_, y_, cs, cs, "×", 13, "muted", True, "center", "middle")
c.text(gx - 1.2, BY + 0.24, 1.1, 0.3, "見る側 ↓", 12, "sub", False, "right")
c.text(gx - 1.2, gy + n * cs + 0.08, 5.0, 0.32, "濃い＝重みが大きい ／ ×＝未来なので見ない", 12, "sub")
# 右：学習時と生成時
rx = MX + 5.0
rw = SW - MX - rx
c.rect(rx, BY, rw, 1.85, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(rx + 0.2, BY + 0.06, rw - 0.4, 0.34, "学習時：全位置の「次」を一度に当てる練習", 14, "primary", True)
xs = toks(c, rx + 0.3, BY + 0.6, words, 0.95, h=0.44, gap=0.12, size=13, fill="panel")
nxt = ["を?", "ISR?", "で?", "立て?", "る?", "。?"]
for x_, t in zip(xs, nxt):
    arrow_to(c, x_, BY + 1.06, x_, BY + 1.3, color="tertiary", lw=1.25)
    c.text(x_ - 0.5, BY + 1.3, 1.0, 0.3, t, 12, "primary", True, "center")
c.rect(rx, BY + 2.05, rw, 1.95, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(rx + 0.2, BY + 2.11, rw - 0.4, 0.34, "生成時：前から1つずつ決まり、後から書き換えない", 14, "primary", True)
for j, k in enumerate([3, 4, 5]):
    xs = toks(c, rx + 0.3, BY + 2.55 + j * 0.45, words[:k], 0.95, h=0.38, gap=0.12, size=12, fill="panel",
              hl={k - 1: "k"})
note_chip(c, MX, BB - 0.42, "たとえ：リアルタイム処理で先の値は使えない", size=12)
c.to_pptx(s)


# ================================================================ 10. マルチヘッド
# 図の形: M2 の弧を観点ごとに3段重ね、右で1つに束ねる
s = frame("マルチヘッド", "マルチヘッド：複数の観点で同時に見て、結果をまとめる", tab=T_CTX, title_size=28,
          lead="Q・K・V の作り方（重み）をヘッドごとに変えると、ヘッドごとに違う関係に注目する",
          band="1回の Attention で、係り受け・参照・近くの語など複数の関係を同時に拾える",
          source=SRC + [(" ／ 各ヘッドの役割はイメージ", None)],
          notes="原論文は8ヘッド。各ヘッドは小さめの Q・K・V を別々の重みで作り、別々に Attention を計算する。"
                "どのヘッドが何に注目するかは人が決めるのではなく、学習で自然に分かれる。ここで書いた役割は分かりやすくしたイメージ。"
                "最後に全ヘッドの結果をつなげ、1つのベクトルにまとめる。たとえ：設計レビューを観点別に分担し、最後に指摘をまとめる。")
c = Canvas("navy")
words = ["フラグ", "を", "ISR", "で", "立て", "、", "それ", "を", "消す"]
n = len(words)
w_, g_ = 0.6, 0.05
heads = [("ヘッド1", "直前の語", [(i, i - 1, 2.0) for i in range(1, n)]),
         ("ヘッド2", "参照\n（それ→フラグ）", [(6, 0, 5.0), (6, 2, 1.5)]),
         ("ヘッド3", "動作と対象", [(4, 0, 4.0), (8, 6, 4.0)])]
rh = (BH - 0.2) / 3
lx = MX + 1.85
for k, (h1, h2, arcs) in enumerate(heads):
    yy = BY + k * (rh + 0.1)
    c.rect(MX, yy, lx + n * (w_ + g_) + 0.15 - MX, rh, fill="tertiary_soft", line="tertiary", radius=0.1)
    c.text(MX + 0.15, yy + 0.2, 1.65, 0.34, h1, 14, "primary", True)
    c.text(MX + 0.15, yy + 0.55, 1.65, 0.6, h2, 12, "sub", True)
    ty = yy + rh - 0.58
    xs = toks(c, lx, ty, words, w_, h=0.44, gap=g_, size=12, fill="panel")
    for a, b, lw_ in arcs:
        arc(c, xs[a], xs[b], ty - 0.03, 0.18 + abs(xs[a] - xs[b]) * 0.12, lw=lw_, color="primary" if lw_ > 3 else "primary_mid")
    ex = lx + n * (w_ + g_) + 0.15
    arrow_to(c, ex + 0.05, yy + rh / 2, ex + 0.75, BY + BH / 2 + (k - 1) * 0.35, color="tertiary")
cx0 = lx + n * (w_ + g_) + 1.0
box(c, cx0, BY + BH / 2 - 0.75, 1.25, 1.5, "結合して\nまとめる", fill="primary", line=None, size=14, color="white")
arrow_to(c, cx0 + 1.3, BY + BH / 2, cx0 + 1.6, BY + BH / 2)
box(c, cx0 + 1.65, BY + BH / 2 - 0.55, SW - MX - cx0 - 1.65, 1.1, "文脈込みの\nベクトル", fill="panel", line="primary", size=14,
    color="primary")
c.text(cx0, BY + 0.05, SW - MX - cx0, 1.1, "原論文は8ヘッド。\n役割は学習で\n自然に分かれる", 12, "sub")
c.rect(cx0 - 0.1, BB - 1.0, SW - MX - cx0 + 0.1, 0.85, fill="panel", line="primary", lw=1.25, radius=0.1,
       text="たとえ：観点別に分担した\n設計レビューの指摘をまとめる", size=12, color="primary", bold=True)
c.to_pptx(s)


# ================================================================ 11. FFN
# 図の形: 左右対比。横に混ざる線（全結合）と、縦だけの同じ形（広がって戻る六角形）
s = frame("FFN", "FFN：集めた情報を、トークンごとに加工する", tab=T_LAY,
          lead="Attention はトークンの「間」でやり取りし、FFN は1トークンの「中」だけで計算する",
          band="Attention が「集める」、FFN が「考える」。知識の多くは FFN の重みに蓄えられるとされる",
          source=[PAPER, ("Geva et al. 2021", "https://arxiv.org/abs/2012.14913"), ("をもとに整理", None)],
          notes="FFN（フィードフォワード）は、各トークンのベクトルを一度大きく広げてから元の大きさに戻す2層のネットワーク。"
                "原論文では 512 → 2048 → 512。全トークンに同じ重みを使い、トークン同士は混ざらない。"
                "研究では、FFN が『このパターンが来たらこの情報を足す』というキー・バリュー型の記憶として働くことが報告されている。")
c = Canvas("navy")
pw_ = (CW - 0.35) / 2
words = ["フラグ", "を", "それ", "消す"]
for k, (title, kind) in enumerate([("Attention：トークンの間で情報を集める", "att"), ("FFN：トークンごとに、同じ加工", "ffn")]):
    x0 = MX + k * (pw_ + 0.35)
    c.rect(x0, BY, pw_, BH - 0.55, fill="tertiary_soft", line="tertiary", radius=0.12)
    c.text(x0 + 0.2, BY + 0.06, pw_ - 0.4, 0.36, title, 15, "primary", True)
    colw = (pw_ - 0.6) / 4
    for i, wd in enumerate(words):
        cx_ = x0 + 0.3 + colw * (i + 0.5)
        c.rect(cx_ - 0.45, BY + 2.55, 0.9, 0.42, fill="panel", line="tertiary", radius=0.06, text=wd, size=12)
        c.rect(cx_ - 0.45, BY + 0.6, 0.9, 0.42, fill="primary_soft", line="tertiary", radius=0.06, text=wd, size=12)
        if kind == "ffn":
            # 広げて戻す形
            yb, yt = BY + 2.48, BY + 1.09
            c.poly([(cx_ - 0.2, yb), (cx_ + 0.2, yb), (cx_ + 0.48, (yb + yt) / 2), (cx_ + 0.2, yt), (cx_ - 0.2, yt),
                    (cx_ - 0.48, (yb + yt) / 2)], fill="primary", line=None)
            c.text(cx_ - 0.5, (yb + yt) / 2 - 0.27, 1.0, 0.54, "同じ\n重み", 12, "white", True, "center", "middle")
        else:
            arrow_to(c, cx_, BY + 2.5, cx_, BY + 1.07, color="primary", lw=2.0)
    if kind == "att":
        xsx = [x0 + 0.3 + colw * (i + 0.5) for i in range(4)]
        for a in range(4):
            for b in range(4):
                if a != b:
                    c.line(xsx[a], BY + 2.5, xsx[b], BY + 1.1, color="tertiary", lw=1.0)
        c.text(x0 + 0.2, BY + 3.07, pw_ - 0.4, 0.34, "横に混ざる（文脈を集める）", 13, "sub", True, "center")
    else:
        c.text(x0 + 0.2, BY + 3.07, pw_ - 0.4, 0.34, "縦だけ・横に混ざらない（広げて戻す：原論文 512→2048→512）", 12, "sub", True,
               "center")
note_chip(c, MX, BB - 0.42, "たとえ：全要素に同じ関数を適用するループ（for each token: x = f(x)）", size=13)
c.to_pptx(s)


# ================================================================ 12. 残差接続と正規化
# 図の形: M7 配線図（太いバイパス線と細い経路、加算の丸）＋ 下段に ×/○
s = frame("残差接続と正規化", "残差接続と正規化：元の信号を通し、補正だけ足す", tab=T_LAY,
          lead="1つのブロックの配線。太い線がバイパス（残差接続）、細い線が補正の経路",
          band="情報を壊さずに何十層も積めるのは、バイパスとスケール合わせのおかげ",
          source=[PAPER, ("Xiong et al. 2020 (Pre-LN)", "https://arxiv.org/abs/2002.04745"), ("をもとに整理", None)],
          notes="残差接続：部品の出力を入力に足す（x + f(x)）。部品は『補正分』だけを学べばよく、深く積んでも元の情報が残り、学習も安定する。"
                "正規化（LayerNorm）：ベクトルの値の大きさを揃えて、層を通るたびに値が暴れないようにする。"
                "図は最近主流の『部品の前で正規化』する形（Pre-LN）。原論文は足した後に正規化していた。")
c = Canvas("navy")
yb = BY + 1.0
bh_ = 0.85
seq = [("x\n入力", 0.85, "in"), ("正規化", 1.25, "n"), ("Attention", 1.6, "p"), ("+", 0.5, "plus"),
       ("正規化", 1.25, "n"), ("FFN", 1.4, "p"), ("+", 0.5, "plus"), ("出力", 0.95, "in")]
gp = (CW - sum(s_[1] for s_ in seq)) / (len(seq) - 1)
x = MX
P = []
for t, w, k in seq:
    if k == "plus":
        c.ellipse(x + w / 2, yb + bh_ / 2, w, fill="panel", line="primary", lw=2.5, text="+", size=20, color="primary")
    elif k == "in":
        box(c, x, yb, w, bh_, t, fill="primary_soft", line="tertiary", size=14, color="ink")
    elif k == "n":
        box(c, x, yb, w, bh_, t, fill="panel", line="primary", size=14, color="primary")
    else:
        box(c, x, yb, w, bh_, t, fill="primary", line=None, size=14, color="white")
    P.append((x, w))
    x += w + gp
for i in range(len(P) - 1):
    arrow_to(c, P[i][0] + P[i][1] + 0.03, yb + bh_ / 2, P[i + 1][0] - 0.03, yb + bh_ / 2, lw=1.5)
# バイパス
for a, b in [(0, 3), (3, 6)]:
    xa = P[a][0] + P[a][1] / 2 if a == 0 else P[a][0] + P[a][1] + gp / 2
    ya = yb if a == 0 else yb + bh_ / 2
    xb = P[b][0] + P[b][1] / 2
    yt = yb - 0.45
    elbow(c, [(xa, ya), (xa, yt), (xb, yt), (xb, yb + bh_ / 2 - 0.27)], color="primary", lw=5.0)
c.text(P[1][0], yb - 0.85, 4.0, 0.34, "バイパス：元の信号をそのまま通す", 13, "primary", True)
note_chip(c, P[1][0] - 0.2, yb + bh_ + 0.15, "値の範囲を揃える（固定小数点のスケール合わせ）", size=12)
note_chip(c, P[4][0] + 0.6, yb + bh_ + 0.15, "部品は「補正値」だけを足す", size=12)
# 下：あり／なし
yy = BY + 2.45
pw_ = (CW - 0.3) / 2
for k, (lab, kind) in enumerate([("× バイパスなし：層を重ねるほど元の情報が崩れる", "bad"),
                                 ("○ バイパスあり：元の信号＋補正で、何十層でも保たれる", "good")]):
    x0 = MX + k * (pw_ + 0.3)
    fill, line, col = ("accent_soft", "accent_line", "warn") if kind == "bad" else ("primary_soft", "primary", "primary")
    c.rect(x0, yy, pw_, BB - yy, fill=fill, line=line, radius=0.12)
    c.text(x0 + 0.2, yy + 0.06, pw_ - 0.4, 0.62, lab, 13, col, True)
    sh = ["primary", "primary_mid", "tertiary", "primary_soft", "tertiary_soft"] if kind == "bad" else ["primary"] * 5
    for i in range(5):
        bx_ = x0 + 0.3 + i * 1.08
        c.rect(bx_, yy + 0.8, 0.85, 0.55, fill=sh[i], line="tertiary", radius=0.06,
               text=["層1", "層2", "層3", "…", "層N"][i], size=12, color="white" if sh[i] in ("primary", "primary_mid") else "ink")
        if i < 4:
            arrow_to(c, bx_ + 0.87, yy + 1.075, bx_ + 1.06, yy + 1.075, lw=1.25)
    mark(c, x0 + pw_ - 0.45, yy + 1.075, "ng" if kind == "bad" else "ok", d=0.4)
c.to_pptx(s)


# ================================================================ 13. 層の積み重ね
# 図の形: M8 積み上げた層と、層ごとの吹き出し。右に数字の比較
s = frame("積み重ね", "積み重ね：同じブロックを何十層も重ねて意味を深める", tab=T_LAY,
          title_size=28,
          lead="1層ごとに Attention で集めて FFN で加工する。「それ」のベクトルは層を上るほど情報が増える",
          band="深い層ほど、語の表面から文脈・役割へと表現が抽象的になる",
          source=[PAPER, ("Brown et al. 2020 (GPT-3)", "https://arxiv.org/abs/2005.14165"), ("をもとに整理（層ごとの中身はイメージ）", None)],
          notes="同じ形のブロックを積み重ねる。原論文のデコーダは6層、GPT-3（175B）は96層。ChatGPT や Claude の層数は公開されていない。"
                "層を上るほど、表現は単語そのものから、文の中での役割や次に来るべき内容へと変わっていく傾向がある（右の吹き出しは分かりやすくしたイメージ）。")
c = Canvas("navy")
sx, sw0 = MX + 0.3, 3.2
layers = [("埋め込み＋位置", "g"), ("層 1", "n"), ("層 2", "n"), ("⋮", "e"), ("層 k", "n"), ("⋮", "e"), ("層 N", "n"),
          ("次トークンの確率へ", "g")]
lh_ = (BH - 0.1 * 7) / 8
ys = {}
for i, (t, st) in enumerate(layers):
    y_ = BB - (i + 1) * lh_ - i * 0.1
    ys[t] = y_ + lh_ / 2
    if st == "e":
        c.text(sx, y_, sw0, lh_, t, 16, "primary", True, "center", "middle")
    elif st == "g":
        box(c, sx, y_, sw0, lh_, t, fill="primary_soft", line="tertiary", size=13, color="ink")
    else:
        box(c, sx, y_, sw0, lh_, t + "：Attention → FFN", fill="primary", line=None, size=13, color="white")
c.line(sx - 0.15, BB - lh_, sx - 0.15, BB - 7 * lh_ - 6 * 0.1, color="primary", lw=2.0, head=True)
# 吹き出し
bubbles = [("層 1", "下の層", "語としての「それ」\n（指示語らしい）"), ("層 k", "中の層", "前に出た「フラグ」を\n指している"),
           ("層 N", "上の層", "クリアされる対象。\n次は「を」が来そう")]
bx0 = sx + sw0 + 1.0
for key, lv, t in bubbles:
    yc = ys[key]
    arrow_to(c, sx + sw0 + 0.05, yc, bx0 - 0.05, yc, color="tertiary", lw=1.25)
    c.rect(bx0, yc - 0.38, 4.3, 0.76, fill="panel", line="primary", lw=1.5, radius=0.1)
    c.text(bx0 + 0.15, yc - 0.38, 1.1, 0.76, lv, 13, "primary", True, "left", "middle")
    c.text(bx0 + 1.2, yc - 0.38, 3.0, 0.76, t, 12, "ink", False, "left", "middle")
c.text(bx0, BY - 0.02, 4.3, 0.34, "「それ」のベクトルが表すもの（イメージ）", 13, "primary", True)
# 数字
nx = bx0 + 4.6
nw = SW - MX - nx
c.rect(nx, BY, nw, BH, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(nx + 0.15, BY + 0.08, nw - 0.3, 0.34, "層の数", 14, "primary", True)
for i, (a, b) in enumerate([("原論文", "6層"), ("GPT-3", "96層"), ("ChatGPT\nClaude", "非公開")]):
    yy = BY + 0.6 + i * 1.1
    c.text(nx + 0.15, yy, nw - 0.3, 0.55, a, 12, "sub", True, "center", "middle")
    c.text(nx + 0.15, yy + 0.5, nw - 0.3, 0.45, b, 18, "primary", True, "center", "middle")
c.to_pptx(s)


# ================================================================ 14. 次トークン予測
# 図の形: M9 確率の横棒 ＋ 設定ごとの分布の形の比較（小さな縦棒）
s = frame("次トークン予測", "次トークン予測：語彙すべての確率を出して1つ選ぶ", tab=T_OUT, title_size=28,
          lead="最後の位置のベクトルを語彙表の全語と照合し、スコアを合計100%の確率に直す",
          band="選び方（温度）で答えの揺れ方が変わる。確率は「続きとしての自然さ」で、正しさではない",
          source=SRC + [(" ／ 確率の値はイメージ", None)],
          notes="出力は語彙の数（数万〜十数万）だけの確率。そこから1つを選ぶ。"
                "温度を低くすると最上位がほぼ毎回選ばれ、高くすると確率の低い語も選ばれやすくなる。"
                "確率が高い＝学習した文章の続きとして自然、というだけで、事実として正しいとは限らない。")
c = Canvas("navy")
c.rect(MX, BY, 4.2, 0.62, fill="panel", line="primary", lw=1.5, radius=0.08,
       text="CANの受信バッファが溢れたので、", size=14, color="ink", bold=True)
box(c, MX, BY + 0.95, 1.85, 1.0, "最後の\nベクトル", fill="primary", line=None, size=14, color="white")
arrow_to(c, MX + 0.9, BY + 0.65, MX + 0.9, BY + 0.92)
arrow_to(c, MX + 1.9, BY + 1.45, MX + 2.3, BY + 1.45)
doc(c, MX + 2.35, BY + 0.85, 1.85, 1.2, "語彙表", "全語と照合", st="g", size=13)
arrow_to(c, MX + 4.25, BY + 1.45, MX + 4.65, BY + 1.45)
cands = [("受信", 38), ("割り込み", 22), ("バッファ", 17), ("データ", 9), ("処理", 6), ("…", 0), ("今日", 0.1)]
bx0, by0 = MX + 4.75, BY + 0.05
c.text(bx0, by0 - 0.05, 4.0, 0.34, "候補ごとの確率（合計100%）", 13, "primary", True)
for i, (t, p) in enumerate(cands):
    yy = by0 + 0.4 + i * 0.47
    c.text(bx0, yy, 1.15, 0.4, t, 13, "ink", True, "right", "middle")
    if t != "…":
        c.rect(bx0 + 1.25, yy + 0.06, max(0.04, p / 38 * 2.6), 0.28, fill="primary" if i == 0 else "tertiary", radius=0.02)
        c.text(bx0 + 1.3 + max(0.04, p / 38 * 2.6), yy, 0.8, 0.4, f"{p}%", 12, "primary" if i == 0 else "sub", i == 0,
               "left", "middle")
c.rect(MX, BY + 2.4, 4.2, 1.5, fill="accent_soft", line="accent_line", radius=0.1)
c.text(MX + 0.2, BY + 2.5, 3.8, 0.6, "確率 ＝ 続きとしての自然さ", 15, "primary", True, "center", "middle")
c.text(MX + 0.2, BY + 3.1, 3.8, 0.6, "× 事実の正しさは保証しない", 15, "warn", True, "center", "middle")
# 温度
gx0 = bx0 + 4.75
gw0 = SW - MX - gx0
c.rect(gx0, BY, gw0, BH, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(gx0 + 0.15, BY + 0.06, gw0 - 0.3, 0.34, "選び方：温度", 14, "primary", True)
for k, (lab, vals, res) in enumerate([("低い", [80, 10, 6, 4], "毎回ほぼ同じ"), ("高い", [30, 25, 24, 21], "ばらつく")]):
    yy = BY + 0.55 + k * 1.75
    c.text(gx0 + 0.15, yy, gw0 - 0.3, 0.32, f"温度が{lab}", 13, "ink", True)
    base = yy + 1.3
    for j, v in enumerate(vals):
        hh = v / 80 * 0.9
        c.rect(gx0 + 0.25 + j * 0.32, base - hh, 0.24, hh, fill="primary" if j == 0 else "tertiary")
    c.text(gx0 + 1.6, yy + 0.5, gw0 - 1.65, 0.7, res.replace("毎回", "毎回\n"), 12, "primary", True, "left", "middle")
c.to_pptx(s)


# ================================================================ 15. 生成ループ
# 図の形: M10 段階で1つずつ増える列（型Dの考え方）＋ 再利用する物の棚
s = frame("生成ループ", "生成ループ：1トークン足して、また最初から予測する", tab=T_OUT, title_size=28,
          lead="終了の記号が選ばれるまで繰り返す。過去のトークンの K・V は棚（KVキャッシュ）に残して使い回す",
          band="計算済みの K・V は使い回して速くする。そのぶん長い文脈ほどメモリを使う",
          source=SRC + [(" ／ トークンの区切りはイメージ", None)],
          notes="1回の処理で出るのは1トークンだけ。選んだトークンを末尾に足して、もう一度全体を通す。"
                "過去のトークンの K と V は変わらないので保存しておき、新しいトークンの分だけ計算する（KVキャッシュ）。"
                "そのため長い会話ほどキャッシュが大きくなり、メモリと時間がかかる。終了の記号が出たら止まる。")
c = Canvas("navy")
steps = [("1回目", ["…溢れた", "ので", "、"], "受信"), ("2回目", ["…ので", "、", "受信"], "を"),
         ("3回目", ["…、", "受信", "を"], "停止"), ("最後", ["…を", "停止", "する"], "［終了］")]
colw = (CW - 0.3 * 3) / 4
for i, (lab, ws, new) in enumerate(steps):
    x0 = MX + i * (colw + 0.3)
    c.rect(x0, BY, colw, 1.8, fill="panel", line="primary" if i < 3 else "secondary", radius=0.1)
    c.text(x0 + 0.15, BY + 0.06, colw - 0.3, 0.34, lab, 14, "primary", True)
    toks(c, x0 + 0.15, BY + 0.5, ws, (colw - 0.3 - 0.1) / 3, h=0.42, gap=0.05, size=12,
         hl={2: "k"} if i > 0 else {})
    arrow_to(c, x0 + colw / 2, BY + 0.97, x0 + colw / 2, BY + 1.2)
    c.rect(x0 + 0.3, BY + 1.25, colw - 0.6, 0.5, fill="primary" if i < 3 else "secondary", radius=0.06,
           text=f"次は「{new}」", size=12, color="white", bold=True)
    if i < 3:
        arrow_to(c, x0 + colw + 0.03, BY + 1.5, x0 + colw + 0.27, BY + 0.71, color="secondary", lw=1.25)
c.text(MX, BY + 1.84, CW, 0.3, "白枠 ＝ 前の回に選んで足したトークン", 12, "sub")
# KVキャッシュ
ky = BY + 2.25
c.rect(MX, ky, CW, BB - ky, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(MX + 0.2, ky + 0.06, 8, 0.34, "KVキャッシュ：計算済みの K・V の棚", 14, "primary", True)
shelf = ["溢れた", "ので", "、", "受信", "を"]
for j, t in enumerate(shelf):
    xx = MX + 0.3 + j * 1.05
    c.rect(xx, ky + 0.45, 0.95, 0.4, fill="primary_soft", line="tertiary", radius=0.04, text="K " + t, size=12)
    c.rect(xx, ky + 0.9, 0.95, 0.4, fill="primary_soft", line="tertiary", radius=0.04, text="V " + t, size=12)
c.line(MX + 0.25, ky + 1.36, MX + 0.3 + 5 * 1.05, ky + 1.36, color="primary", lw=3.0)
c.text(MX + 0.3, ky + 1.39, 5.2, 0.3, "棚から取り出すだけ（再計算しない）", 12, "sub", True, "center")
nx = MX + 0.3 + 5 * 1.05 + 0.4
arrow_to(c, nx + 1.1, ky + 0.87, nx + 0.05, ky + 0.87, color="primary", lw=2.0)
c.rect(nx + 1.2, ky + 0.45, 1.45, 0.85, fill="panel", line="primary", lw=1.75, radius=0.06,
       text="新しい「停止」の\nK・V だけ計算", size=12, color="primary", bold=True)
c.rect(nx + 2.95, ky + 0.4, SW - MX - 0.3 - (nx + 2.95), 0.95, fill="accent_soft", line="accent_line", radius=0.08,
       text="長い会話ほど棚が大きくなり\nメモリと時間を使う", size=13, color="warn", bold=True)
c.to_pptx(s)


# ================================================================ 16. 事前学習
# 図の形: 確認ループ（型E）＋ 1回の調整の前後を棒で比べる
s = frame("事前学習", "事前学習：次の語を当て続け、外れた分だけ重みを直す", tab=T_LRN, title_size=28,
          lead="文章そのものが「問題と答え」になるので、人が正解を付けなくても大量に練習できる",
          band="知識も文法も、「続きを当てる」練習の副産物として重みに入る",
          source=[PAPER, ("Brown et al. 2020", "https://arxiv.org/abs/2005.14165"), ("をもとに整理（確率はイメージ）", None)],
          notes="膨大な文章の途中までを見せて、次のトークンを予測させる。正解とのズレ（損失）を計算し、"
                "ズレが小さくなる方向へすべての重みを少しずつ動かす（誤差逆伝播と勾配降下）。これを膨大な回数くり返す。"
                "結果として、文法・事実・コードの書き方など、続きを当てるのに役立つことが重みに入る。")
c = Canvas("navy")
fy = BY + 0.15
xs = flow(s, MX, fy, CW, 1.05, [("大量の文章\nWeb・書籍・コード", "g", 2.4), ("途中まで見せる\n「…溢れたので、」", "w", 2.7),
                                ("次を予測\n受信 5%  今日 3% …", "w", 2.7), ("正解と比べる\n正解「受信」→ ズレ", "b", 2.7)],
          size=13, gap=0.45)
dashed_loop(s, xs[3][0] + xs[3][1] / 2, xs[2][0] + xs[2][1] / 2, fy + 1.05, fy + 1.4,
            "全部の重みを少し直し、次の文章へ（膨大な回数）")
# 下：1ステップの効果
yy = BY + 1.95
c.rect(MX, yy, 7.2, BB - yy, fill="tertiary_soft", line="tertiary", radius=0.12)
c.text(MX + 0.2, yy + 0.06, 6.8, 0.34, "1回の調整で、正解の確率が少し上がる（イメージ）", 14, "primary", True)
for k, (lab, p) in enumerate([("調整前", 5), ("調整後", 7)]):
    y_ = yy + 0.5 + k * 0.55
    c.text(MX + 0.2, y_, 1.2, 0.45, lab, 13, "ink", True, "left", "middle")
    c.rect(MX + 1.4, y_ + 0.08, p * 0.6, 0.3, fill="primary" if k else "tertiary", radius=0.03)
    c.text(MX + 1.5 + p * 0.6, y_, 2.6, 0.45, f"「受信」{p}%", 13, "primary", k == 1, "left", "middle")
c.text(MX + 0.2, yy + 1.65, 6.8, 0.3, "これを膨大な回数くり返すと、続きを当てるのが上手くなる", 12, "sub")
rx = MX + 7.45
rw = SW - MX - rx
c.rect(rx, yy, rw, BB - yy, fill="panel", line="rule", radius=0.12)
c.text(rx + 0.2, yy + 0.06, rw - 0.4, 0.34, "結果として重みに入るもの", 14, "primary", True)
for i, t in enumerate(["文法・言い回し", "一般的な知識（学習時点まで）", "コードの書き方・よくある設計"]):
    chip(c, rx + 0.25, yy + 0.5 + i * 0.4, t, fill="primary_soft", color="ink", line="tertiary", size=12)
note_chip(c, rx + 0.15, yy + 1.7, "たとえ：偏差が減る方向へゲインを少し調整", size=12)
c.to_pptx(s)


# ================================================================ 17. 追加学習
# 図の形: 矢羽根の段階 ＋ 同じ入力への出力が段階ごとに変わる様子
s = frame("追加学習", "追加学習：手本と人の評価で「アシスタント」になる", tab=T_LRN, title_size=28,
          lead="同じ質問「ウォッチドッグの役割は？」への出力が、段階ごとに変わる（出力は例）",
          band="素のモデルは続きを書くだけ。答え方・断り方は追加学習で身につく",
          source=[("Ouyang et al. 2022 (InstructGPT)", "https://arxiv.org/abs/2203.02155"), ("をもとに整理（出力は例）", None)],
          notes="事前学習だけのモデルは、質問を『続きを書くべき文章』として扱うので、質問を並べて書き続けたりする。"
                "指示チューニングでは、人が書いた手本の質問と答えで追加学習し、答える形を覚える。"
                "人の評価による調整（RLHF など）では、複数の答えを人が比べた結果から『好まれる答え』を学ぶ。"
                "ChatGPT・Claude の具体的な手順やデータは公開範囲が限られる。ここでは公開論文の一般的な流れを示した。")
c = Canvas("navy")
stg = [("① 事前学習", "膨大な文章で\n続きを当てる", "ウォッチドッグの役割は？\nタイマの役割は？\n割り込みの役割は？…", "b",
        "質問の続きを書いてしまう"),
       ("② 指示チューニング", "人が書いた手本の\n質問と答えで学ぶ", "ソフトが止まったときに\nマイコンをリセットする\n仕組みです。", "w", "答える形になる"),
       ("③ 人の評価で調整", "複数の答えを人が比べ\n好まれる方を強める", "止まったソフトをリセット\nする仕組みです。周期は…\n不明点は仕様で確認を。", "k",
        "分かりやすく、慎重になる")]
cw0 = (CW - 0.1 * 2) / 3
for i, (h1, data, out, st, res) in enumerate(stg):
    x0 = MX + i * (cw0 + 0.1)
    chevron(c, x0, BY, cw0 + (0.2 if i < 2 else 0), 0.62, h1, fill="primary" if i == 2 else "primary_soft",
            color="white" if i == 2 else "primary", size=15, first=i == 0)
    c.text(x0 + 0.3, BY + 0.7, cw0 - 0.5, 0.62, data, 12, "sub", True, "center")
    fill, line, col = {"b": ("accent_soft", "accent_line", "warn"), "w": ("panel", "rule", "ink"),
                       "k": ("panel", "primary", "primary")}[st]
    c.rect(x0 + 0.2, BY + 1.45, cw0 - 0.4, 0.42, fill="primary", radius=0.06, text="Q：ウォッチドッグの役割は？", size=12,
           color="white", bold=True)
    c.rect(x0 + 0.2, BY + 1.97, cw0 - 0.4, 1.3, fill=fill, line=line, lw=1.5, radius=0.08)
    c.text(x0 + 0.35, BY + 2.0, cw0 - 0.7, 1.25, out, 13, col, st != "w", "left", "middle")
    c.text(x0 + 0.2, BY + 3.38, cw0 - 0.4, 0.4, ("× " if st == "b" else "○ ") + res, 13,
           "warn" if st == "b" else "primary", True, "center")
c.to_pptx(s)


# ================================================================ 18. 1回の応答
# 図の形: 担当の帯（lanes）に工程を自分で置く。同じ帯で工程が続くので lane_flow は使わない
s = frame("1回の応答", "1回の応答：組み立て→生成→表示を、終了記号まで繰り返す", tab=T_CHAT,
          title_size=26,
          band="画面に少しずつ文字が出るのは、1トークンずつ作っているから",
          source=[("Anthropic: Streaming Messages", "https://docs.anthropic.com/en/docs/build-with-claude/streaming"),
                  PAPER, ("をもとに整理", None)],
          notes="ここまでの部品を1回の応答の流れにまとめる。あなたが送信すると、アプリがシステム指示と履歴をつないだ文章を作ってモデルに渡す。"
                "モデルはトークン化して N 層を通し、1トークンを選ぶ。アプリはそれをすぐ画面に流し（ストリーミング）、"
                "モデルはそのトークンを足して次を予測する。終了記号が出たら止まり、アプリは応答を履歴に保存する。次の送信ではその履歴ごとまた送る。")
c = Canvas("navy")
LY, LH = 1.65, BB - 1.65
ys = lanes(c, MX, LY, CW, LH, (("あなた", "人"), ("アプリ", "機械"), ("モデル", "AI")))
lane_col = {"あなた": "human", "アプリ": "machine", "モデル": "ai"}
left = MX + 0.95
colw = (SW - MX - 0.1 - left) / 6
bw, bh = 1.6, 0.85
st18 = [("あなた", "① 入力して\n送信"), ("アプリ", "② 指示＋履歴＋\n入力をつなぐ"), ("モデル", "③ トークン化\n埋め込み"),
        ("モデル", "④ N層を通し\n1トークン選ぶ"), ("アプリ", "⑤ 画面に\nすぐ表示"), ("アプリ", "⑥ 終了記号で\n止め、保存")]
B = []
for i, (ln, t18) in enumerate(st18):
    col = lane_col[ln]
    B.append(box(c, left + colw * i + (colw - bw) / 2, ys[ln] - bh / 2, bw, bh, t18, line=col, lw=2.25, size=13, color=col))
for i, lab in [(0, "入力文"), (1, "1本の文章"), (2, None), (3, "1トークン"), (4, None)]:
    mx_, my_ = link(c, B[i], B[i + 1])
    if lab:
        chip(c, mx_ + 0.08 if i != 3 else mx_ - 0.2, my_ - 0.38 if i != 3 else my_ - 0.22, lab, fill="panel", color="primary",
             line="primary", size=12, anchor="left" if i != 3 else "right")
# ⑤ → ④ の繰り返し
x5 = B[4][0] + B[4][2] / 2
y4 = B[3][1] + B[3][3] * 0.75
elbow(c, [(x5, B[4][1] + B[4][3] + 0.04), (x5, y4), (B[3][0] + B[3][2] + 0.05, y4)], color="warn", dash=True)
box(c, x5 + 0.15, y4 - 0.42, 1.65, 0.54, "足してもう一度\n（終了記号まで）", fill="accent_soft", color="warn", line="warn", size=12)
# ⑥ → あなた
x6 = B[5][0] + B[5][2] / 2
box(c, B[5][0], ys["あなた"] - bh / 2, bw, bh, "⑦ 読む\n次の送信へ", line="human", lw=2.25, size=13, color="human")
arrow_to(c, x6, B[5][1] - 0.04, x6, ys["あなた"] + bh / 2 + 0.04, color="primary")
chip(c, B[0][0] + bw + 0.3, ys["あなた"] - 0.17, "次の送信では、保存した履歴ごとまた送る（2枚目）", fill="panel", color="primary", line="primary", size=12)
c.to_pptx(s)


# ================================================================ 19. まとめ
# 図の形: 3列の対応（仕組み → 起きること → すること）
s = frame("まとめ", "まとめ：仕組みから、プロンプトに何を書くべきかが分かる",
          lead="3つの仕組み → そこから起きること → 自分の作業でプロンプトに書くこと",
          band="窓に入れた情報しか参照できず、確率で選ぶ。だから資料・条件・根拠を渡す",
          source=SRC,
          notes="仕組みを知ると、AIの振る舞いの理由が分かり、プロンプトに何を書くべきかを自分で判断できる。"
                "1行目：Attention は窓の中のトークンだけを見る。2行目：確率で1トークンずつ選び、前の出力に引きずられる。"
                "3行目：重みに入っていない社内仕様は知らないので、もっともらしく埋めてしまう。")
c = Canvas("navy")
heads = ["仕組み", "だから起きること", "プロンプトに書くこと（例）"]
widths = [3.3, 3.6, 4.4]
gp = (CW - sum(widths)) / 2
xs0 = [MX, MX + widths[0] + gp, MX + widths[0] + widths[1] + 2 * gp]
for k, h in enumerate(heads):
    c.text(xs0[k], BY - 0.05, widths[k], 0.36, h, 15, "primary", True, "center")
rows = [("Attention は\n窓の中だけを参照", "渡していない資料は\n無いのと同じ", "SW要件分析：該当する仕様の章と\nIF仕様の節を貼る"),
        ("確率で1トークンずつ\n選び、前に引きずられる", "同じ質問でも揺れる\n途中の誤りを引きずる", "設計レビュー：観点と出力形式を固定し\n1回に1観点ずつ見させる"),
        ("重みにない社内仕様は\n知らない", "もっともらしい推測で\n埋める", "不具合調査：根拠のログ行を引用させ\n無ければ「不明」と書かせる")]
rh = (BH - 0.45 - 0.2 * 2) / 3
for i, r in enumerate(rows):
    y_ = BY + 0.4 + i * (rh + 0.2)
    styles = [("primary", None, "white", True), ("accent_soft", "accent_line", "warn", True), ("panel", "primary", "primary", True)]
    for k, t in enumerate(r):
        f, l, col, b = styles[k]
        c.rect(xs0[k], y_, widths[k], rh, fill=f, line=l, lw=1.5, radius=0.08, text=t, size=13, color=col, bold=b)
        if k < 2:
            arrow_to(c, xs0[k] + widths[k] + 0.04, y_ + rh / 2, xs0[k + 1] - 0.04, y_ + rh / 2)
c.to_pptx(s)

finish(OUT)
