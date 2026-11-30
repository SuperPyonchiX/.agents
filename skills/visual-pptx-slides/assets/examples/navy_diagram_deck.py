"""図の型 J〜Q の見本デッキ（紺の説明資料 + diagram_parts）。

例は「生成AIで単体テストを作り、機械とAIで確かめる」仕組みの説明（クラス SpeedCtrl は架空）。
    python navy_diagram_deck.py            # → ./out/diagram_deck.pptx
    python ../../scripts/check_deck.py out/diagram_deck.pptx --theme navy
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "scripts")))
from navy_parts import *      # noqa: E402,F401
from diagram_parts import *   # noqa: E402,F401
import navy_parts as NP       # noqa: E402

STEPS = [("AI", "設計表"), ("人", "承認"), ("AI", "生成"), ("機械", "検査"), ("AI", "レビュー"), ("人", "確認")]
SRC = [("図の型 J〜Q の見本（例は架空）", None)]

setup(series="生成AI × 単体テスト", tabs=None)

# --- 1. 表紙
cover("生成AI × 単体テスト", "AIが作り、機械とAIが確かめる",
      "設計書を入力に、人が見るのは設計表と指摘だけ",
      chapters=[("全体像", "6つの工程"), ("工程の中身", "照合・検査"), ("導入", "設定と確認事項")])

# --- 2. J 全体像
s = frame("全体像", "全体像：人が手を動かすのは②と⑥の2か所だけ",
          lead="担当の帯（人・AI・機械）の上を工程が流れ、受け渡す書類が線の途中に乗る",
          band="④でFAILが出たら③に戻り、AIが自分で直す", source=SRC,
          notes="型J。工程の箱は担当の帯に置き、工程の間の線の途中に受け渡す書類を置く。")
lane_flow(s, MX, NP.BY, CW, NP.BH,
          steps=[("AI", "① 設計表を\n作る"), ("人", "② 設計表を\n承認"), ("AI", "③ テストを\n作る"),
                 ("機械", "④ 自動で\n検査"), ("AI", "⑤ 別の会話で\nレビュー"), ("人", "⑥ 指摘を\n確認")],
          artifacts=[("設計表", "h"), ("承認済み", "h"), ("テスト", "w"), ("検査結果", "m"), ("指摘", "a")],
          inputs=("設計書\n＋ヘッダ", "w"), loop=(4, 3, "FAILならAIが直す"), output="完成した\nテスト一式")

# --- 3. 物を並べる（完成イメージ）
s = frame("完成イメージ", "完成イメージ：1関数ごとに4つの書類が揃う",
          lead="人が開くのは、目の印がついた設計表と指摘一覧の2つだけ",
          band="テストコードは読まず、検査結果は PASS だけ確かめる", source=SRC,
          notes="物を物として描く例。書類の形・目の印・担当の札だけで構成し、説明文は置かない。")
items = [("設計表", "6ケース", "h", "AIが作り人が承認", "human", True),
         ("テスト", "92行", "w", "AI", "ai", False),
         ("検査結果", "PASS", "m", "機械", "machine", False),
         ("指摘一覧", "重大度つき", "a", "AI（別セッション）", "ai", True)]
cw = CW / 4
for i, (name, tag, st, who, wc, see) in enumerate(items):
    cx = MX + cw * i + cw / 2
    if see:
        eye(s, cx, NP.BY + 0.2)
        s.text(cx - 1, NP.BY + 0.42, 2, 0.3, "人が見る", size=13, bold=True, color="human", align="center", name="T:see")
    doc(s, cx - 0.8, NP.BY + 0.85, 1.6, 1.9, title=name, st=st, center=True, size=15)
    chip(s, cx, NP.BY + 1.95, tag, fill=DOC_STY[st][1], size=12, anchor="center")
    chip(s, cx, NP.BY + 3.0, who, fill=wc, size=12, anchor="center")
    if i < 3:
        s.line(cx + 0.9, NP.BY + 1.8, cx + cw - 0.9, NP.BY + 1.8, color="muted", width=1.5, head="end")

# --- 4. Q 分解
s = frame("① 設計表を作る", "分解：設計書の条件を1行1ケースに分ける",
          lead="条件ごとに色を分け、分かれた先のケースへ曲線でつなぐ",
          band="根拠の節番号を書けないケースは作らない", source=SRC,
          notes="型Q。元（左）の項目と、分かれた先（右）の項目を曲線でつなぐ。色は元ごとに揃える。")
stepmap(s, STEPS, 1)
conds = [("3.2.1", "未初期化なら\nkNotInitialized", "human"), ("3.2.2", "0〜250 なら\n保持して kOk", "ai"),
         ("3.2.3", "範囲外なら\nkOutOfRange", "machine")]
doc(s, MX, NP.BY, 4.1, NP.BH - 0.05, title="設計書 3.2 SetSpeed(kmh)", st="w", size=14)
src = {}
for i, (sec, t, c) in enumerate(conds):
    y = NP.BY + 0.62 + i * 1.08
    s.box(MX + 0.2, y, 3.7, 0.86, fill="panel", line=c, lw=2, radius=0.06)
    s.rect(MX + 0.2, y, 0.1, 0.86, fill=c)
    s.text(MX + 0.4, y, 0.8, 0.86, sec, size=14, bold=True, color=c, valign="middle", name="T:sec")
    s.text(MX + 1.15, y, 2.7, 0.86, t, size=13, valign="middle", name="T:cond")
    src[sec] = (MX + 0.2, y, 3.7, 0.86)
rows = [("SPD006", "未初期化で 100 → kNotInitialized", "3.2.1"), ("SPD001", "0 → kOk・Speed()=0", "3.2.2"),
        ("SPD003", "250 → kOk・Speed()=250", "3.2.2"), ("SPD005", "120 → kOk・Speed()=120", "3.2.2"),
        ("SPD002", "-1 → kOutOfRange・値は不変", "3.2.3"), ("SPD004", "251 → kOutOfRange・値は不変", "3.2.3")]
tg = []
rx, rw, rh = 7.6, SW - MX - 7.6, 0.5
for i, (idv, t, sec) in enumerate(rows):
    y = NP.BY + 0.05 + i * 0.66
    c = dict((a, cc) for a, _, cc in conds)[sec]
    s.box(rx, y, rw, rh, fill="panel", line=c, lw=1.5, radius=0.06)
    chip(s, rx + 0.1, y + 0.08, idv, fill=c, size=12, h=0.34)
    s.text(rx + 1.25, y, rw - 1.3, rh, t, size=13, valign="middle", name="T:row")
    tg.append((sec, (rx, y, rw, rh)))
fanout(s, src, tg, color_of={a: cc for a, _, cc in conds})

# --- 5. M ランプ（仕組み）+ 差し戻し
s = frame("④ 自動で検査", "検査：5つのランプが全部つくまでAIが直す",
          lead="検査項目を丸いランプで並べ、FAIL の差し戻しを下に点線で通す",
          band="人に回るのは、全部 PASS したものだけ", source=SRC,
          notes="型M（仕組み）。ランプの枠の左にAIの工程、右に次の工程を置き、差し戻しは下を通す。")
stepmap(s, STEPS, 4)
s.box(MX, NP.BY + 0.55, 1.7, 0.9, fill="ai", radius=0.08, text="AI\nテストを作る", size=15, bold=True, color="white")
gx, gy, gw, gh = lamps(s, MX + 2.3, NP.BY, 7.3, [("C1", "ビルド"), ("C2", "テスト\n実行"), ("C3", "設計表と\nID照合"),
                                                ("C4", "構造・\n書き方"), ("C5", "カバ\nレッジ")],
                       title="check_tests.py（機械）")
s.line(MX + 1.75, NP.BY + 1.0, gx - 0.05, NP.BY + 1.0, color="primary", width=1.75, head="end")
s.line(gx + gw + 0.05, NP.BY + 1.0, gx + gw + 0.65, NP.BY + 1.0, color="machine", width=1.75, head="end")
s.text(gx + gw + 0.05, NP.BY + 0.62, 0.7, 0.3, "PASS", size=12, bold=True, color="machine", name="T:pass")
s.box(gx + gw + 0.7, NP.BY + 0.55, SW - MX - (gx + gw + 0.7), 0.9, fill="panel", line="ai", lw=2, radius=0.08,
      text="⑤ レビュー\nへ進む", size=14, bold=True, color="ai")
path_arrow(s, [(gx + gw / 2, gy + gh + 0.03), (gx + gw / 2, gy + gh + 0.4), (MX + 0.85, gy + gh + 0.4),
               (MX + 0.85, NP.BY + 1.5)], color="warn", dash=True)
chip(s, gx + gw / 2 - 2.2, gy + gh + 0.47, "FAIL：出力をそのままAIへ返す（最大5回）", fill="accent_soft", color="warn",
     size=12, line="warn")

# --- 6. K 照合
s = frame("④の中身：ID照合", "照合：相手のいない札がFAILの理由になる",
          lead="左は設計表の1列目、右は実行したテストの名前。同じIDどうしを線で結ぶ",
          band="ソースではなく実行結果を見るので、実行されていないテストも見逃さない", source=SRC,
          notes="型K。左右の札を結び、相手のいない札に×。右の ng は札の文字を『ng:札の文字』で書く。")
match(s, MX, NP.BY - 0.05, CW, ["SPD001", "SPD002", "SPD003", "SPD004", "SPD005"],
      [("SPD001", "SpeedCtrlTest.SPD001_Set0", "ok"), ("SPD002", "SpeedCtrlTest.SPD002_SetMinus1", "ok"),
       ("SPD003", "SpeedCtrlTest.SPD003_Set250", "ok"), (None, "SpeedCtrlTest.ValidRange", "ng:IDなし")],
      left_title="設計表の1列目", right_title="実行したテストの名前",
      left_sub="表の行頭のID", right_sub="gtest の実行結果（JSON）から抜く", row_h=0.42, gap=0.1,
      miss_label="相手がいない → 未実装")

# --- 7. M ランプ（結果）
s = frame("④の実行例", "実行例：ルールなしのテストは5項目中4つでFAIL",
          lead="結果を行で並べ、PASS / FAIL を色・印・文字の3つで示す",
          band="出力をそのままAIに返せば、AIが自分で直せる", source=SRC,
          notes="型M（結果）。results を渡すと行の表示になる。")
stepmap(s, STEPS, 4)
doc(s, MX, NP.BY, 2.6, NP.BH - 0.1, title="test_speed.cpp", sub="ルールなしで\nAIが書いたテスト", st="b", bars=10, size=13)
s.line(MX + 2.7, NP.BY + 2.0, MX + 3.2, NP.BY + 2.0, color="primary", width=1.75, head="end")
lamps(s, MX + 3.3, NP.BY + 0.05, CW - 3.3, [("C1", "ビルド"), ("C2", "テスト実行"), ("C3", "設計表と照合"),
                                           ("C4", "構造・書き方"), ("C5", "カバレッジ")],
      results=[("ok", ""), ("ng", "SPD002 の期待値が設計表と違う"), ("ng", "SPD004〜006 が未実装、IDなし1件"),
               ("ng", "for を使用・アサーションなし"), ("ng", "分岐 66.7%（基準 100%）")])

# --- 8. L ふるい
s = frame("⑥ 人の範囲", "ふるい：誤りの種類ごとに見つける担当を決める",
          lead="左が誤りの種類、右が段ごとの担当。担当の色の印でどこでとらえるかを示す",
          band="残るリスクはAIレビューの見逃し。安全関連は人が抜き取りで補う", source=SRC,
          notes="型L。kinds の担当キーで、どの段の枠に入るかが決まる。")
stepmap(s, STEPS, 6)
sieve(s, MX, NP.BY - 0.05, CW, NP.BH,
      kinds=[("ビルド不可・失敗", "機械"), ("ケースの書き忘れ", "機械"), ("巨大・検証なし", "機械"), ("通らない分岐", "機械"),
             ("期待値が表と違う", "AI"), ("期待値が実装の写し", "AI"), ("ケースそのものの漏れ", "人"), ("AIの見逃し", "人")],
      stages=[("機械", "機械がとらえる", "④ check_tests.py"), ("AI", "AIがとらえる", "⑤ ut-review"),
              ("人", "人がとらえる", "② 設計表 ＋ ⑥ 抜き取り")])

# --- 9. N メーター
s = frame("設定", "メーター：判断が多い工程ほどエフォートを上げる",
          lead="AIを使う工程ごとに、5段階のどこに設定するかを示す",
          band="推奨の初期値。試行で見逃しと時間を見て調整する", source=SRC,
          notes="型N。level=None で『設定なし』の灰色の箱になる。")
lv = ["minimal", "low", "medium", "high", "xhigh"]
cfg = [("AI", "① 設計表", 3, "判断が多い"), ("人", "② 承認", None, "人の作業"), ("AI", "③ 生成", 2, "表と手本の写し"),
       ("機械", "④ 検査", None, "AIを使わない"), ("AI", "⑤ レビュー", 4, "見逃しが痛い"), ("人", "⑥ 確認", None, "人の作業")]
cw = CW / 6
for i, (o, name, l, note) in enumerate(cfg):
    x = MX + i * cw + 0.08
    c, soft = OWN[o]
    s.box(x, NP.BY - 0.05, cw - 0.16, 0.45, fill=c if o == "AI" else soft, line=c, lw=1.5, radius=0.06,
          text=name, size=14, bold=True, color="white" if o == "AI" else c)
    gauge(s, x + 0.1, NP.BY + 0.6, lv, l, w=cw - 0.36, key=o if o != "人" else "AI", note=note)

# --- 10. O 分かれ道
s = frame("確認したいこと", "分かれ道：答えによって進め方が変わる",
          lead="問いを紺の六角形に、答えごとの進み先を箱に。注意が要る進み先だけ赤茶にする",
          band="決めてほしいこと：試行するモジュールを1つ", source=SRC,
          notes="型O。options の様式 b は注意が要る進み先（失敗色）。")
branch(s, MX, NP.BY, 5.6, "設計書に期待結果は書いてある？",
       [("ある", "ut-design で\nそのまま作る", "a"), ("ない", "コードから起こし\n人が仕様として承認", "b")])
branch(s, MX + 6.1, NP.BY, 2.9, "テストの単位は？", [("関数", "設計表は\n関数ごと", "a"), ("機能", "設計表は\n機能ごと", "a")])
branch(s, MX + 9.5, NP.BY, CW - 9.5, "品質ゲートの基準は？", [(None, "check_config\nの閾値に入れる", "m")])

# --- 11. P 輪
s = frame("用意するもの", "輪：最初に7つ用意したら、あとは毎回6工程を回す",
          lead="左に一度だけ用意する物、右に毎回まわす工程を円周に置く",
          band="人が手を動かすのは2と6だけ", source=SRC,
          notes="型P。人の工程は塗りで目立たせる。")
panel(s, MX, NP.BY, 6.4, NP.BH, "最初に1回だけ用意する", kind="white")
prep = [("設計書", "w"), ("ビルド環境", "m"), ("AGENTS.md", "a"), ("手本テスト", "a"), ("スキル3本", "a"),
        ("check_config", "m"), ("合格条件", "h")]
for i, (t, st) in enumerate(prep):
    col, row = i % 4, i // 4
    doc_icon(s, MX + 0.9 + col * 1.5, NP.BY + 1.05 + row * 1.45, st=st, label=t)
cycle(s, MX + 9.4, NP.BY + NP.BH / 2, 1.45, [(o, f"{i + 1}\n{n}") for i, (o, n) in enumerate(STEPS)],
      center="毎回まわす")

finish(os.path.join(os.getcwd(), "out", "diagram_deck.pptx"))
