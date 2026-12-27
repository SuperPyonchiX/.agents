"""評価ケース用の小さなデッキ（例は架空）。3枚目と4枚目に、文字が線や箱に掛かる崩れをわざと残してある。

    python build_deck.py              # → out/deck.pptx（表紙込み5枚）
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.environ["SLIDE_SKILL_DIR"]  # このスキルのフォルダ
sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
from navy_parts import setup, cover, frame, finish, MX, CW, BY, SW  # noqa: E402
from diagram_core import *  # noqa: E402,F401,F403

OUT = os.path.join(HERE, "out", "deck.pptx")
SRC = [("社内勉強会の資料（例は架空）", None)]
setup(series="生成AIのしくみ", tabs=None)

# --- 1 表紙
cover("生成AIのしくみ ｜ 組み込み担当向け", "近い言葉を探して、混ぜて、続きを書く", "言葉の地図と、注目の計算",
      chapters=[("流れ", "3つの工程"), ("地図", "近さで探す"), ("計算", "重みで混ぜる")])

# --- 2 全体の流れ
s = frame("全体像", "全体像：文は3つの工程を通って次の1語になる", lead="前の工程の結果が、そのまま次の工程の入力になる", source=SRC,
          notes="3つの工程を順に説明する。")
c = Canvas("navy")
for i, (head, body) in enumerate([("① 地図に置く", "言葉を点にする"), ("② 重みを決める", "近い言葉ほど重く"), ("③ 混ぜて選ぶ", "次の1語を決める")]):
    x = MX + i * 4.2
    c.rect(x, 2.6, 3.5, 1.9, fill="panel", line="primary", radius=0.1)
    c.text(x + 0.2, 2.8, 3.1, 0.5, head, 18, "primary", True)
    c.text(x + 0.2, 3.5, 3.1, 0.5, body, 15)
    if i < 2:
        c.line(x + 3.58, 3.55, x + 4.12, 3.55, color="primary", lw=2.25, head=True)
c.to_pptx(s)

# --- 3 注目の計算
s = frame("計算", "計算：近さを重みに変え、中身を重みの分だけ混ぜる", lead="「それ」が何を指すかを、近さの表から決める", source=SRC,
          notes="式の3つの部分と、表の3つの列を対応させる。")
c = Canvas("navy")
c.rect(8.4, 1.9, 4.3, 0.42, fill="panel", line="rule", radius=0.06,
       text="Attention(Q,K,V) ＝ softmax( QKᵀ / √d ) · V", size=13, color="primary", bold=True)
for x, head, w in [(3.0, "言葉", 1.2), (5.0, "① 近さ", 2.0), (7.4, "② 重み", 1.4), (9.2, "③ 混ぜる中身", 2.4)]:
    c.text(x, 2.7, w, 0.36, head, 15, "primary", True)
for i, (word, near, pct, body) in enumerate([("フラグ", 0.9, "72%", "変数の名前"), ("ISR", 0.5, "18%", "割り込み処理"), ("周期", 0.2, "10%", "時間の間隔")]):
    y = 3.25 + i * 0.85
    c.rect(3.0, y, 1.4, 0.55, fill="primary_soft", line="tertiary", radius=0.06, text=word, size=14)
    c.rect(5.0, y + 0.12, 2.0 * near, 0.3, fill="primary", radius=0.03)
    c.text(7.4, y + 0.1, 1.0, 0.36, pct, 15, "primary", True)
    c.rect(9.2, y, 2.4, 0.55, fill="panel", line="rule", radius=0.06, text=body, size=14)
c.to_pptx(s)

# --- 4 言葉の地図
s = frame("地図", "地図：意味が近い言葉は、近い場所に集まる", lead="点の位置だけで、仲間かどうかが分かる", source=SRC,
          notes="3つのかたまりを順に見せる。")
c = Canvas("navy")
c.rect(MX, 1.9, CW, 4.6, fill="tertiary_soft", line="tertiary", radius=0.12)
for (cx, cy), pts, g in [((3.2, 3.2), [("割り込み", -0.55, -0.3), ("ISR", 0.52, -0.25), ("ハンドラ", -0.1, 0.32)], "group1"),
                         ((9.6, 3.3), [("タイマ", -0.5, -0.25), ("カウンタ", 0.42, 0.05), ("周期", -0.3, 0.38)], "group2"),
                         ((6.4, 5.2), [("フラグ", -0.45, -0.15), ("変数", 0.2, 0.15)], "group3")]:
    c.ellipse(cx, cy, 2.1, 1.2, fill=g + "_soft", line=g, lw=1.25)
    for word, dx, dy in pts:
        c.ellipse(cx + dx, cy + dy, 0.12, 0.12, fill=g)
        c.text(cx + dx + 0.06, cy + dy - 0.18, 1.0, 0.34, word, 12)
c.to_pptx(s)

# --- 5 まとめ
s = frame("まとめ", "まとめ：地図で探し、重みで混ぜ、続きを書く", lead="仕事で使うときは、近い言葉を先に渡すと当たりやすい", source=SRC,
          notes="自分の仕事の例を1つ挙げてもらう。")
c = Canvas("navy")
for i, (head, body) in enumerate([("地図", "似た言葉は近くにある"), ("重み", "近い言葉ほど強く効く"), ("続き", "1語ずつ足していく")]):
    y = 2.2 + i * 1.35
    c.rect(MX, y, 2.4, 1.0, fill="primary", radius=0.08, text=head, size=20, color="white", bold=True)
    c.rect(MX + 2.6, y, CW - 2.6, 1.0, fill="panel", line="rule", radius=0.08)
    c.text(MX + 2.85, y, 8.0, 1.0, body, 18, valign="middle")
c.to_pptx(s)

finish(OUT)
