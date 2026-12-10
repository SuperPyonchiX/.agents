"""図の型 J〜S とコード抜粋の見本デッキ（紺の説明資料 + diagram_core）。同じ図を PPTX と SVG の両方に出す。

例は「生成AIで単体テストを作り、機械とAIで確かめる」仕組みの説明（クラス SpeedCtrl は架空）。
    python <SKILL_DIR>/assets/examples/navy_diagram_deck.py   # → ./out/diagram_deck.pptx（表紙込み15枚）、./out/svg/*.svg、./out/svg/index.html
    python <SKILL_DIR>/scripts/check_deck.py out/diagram_deck.pptx
生成物はカレントディレクトリに出る。リポジトリの外（一時フォルダなど）で実行する。

書き方: frame() で枠（タイトル・リード・要点帯（任意））を作り、図は Canvas に描いて c.to_pptx(s) で載せる。
同じ Canvas から c.to_svg(view=BODY) で本文領域の SVG が取れる（Claude のスライドや HTML に貼る用）。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "scripts")))
from navy_parts import setup, cover, frame, finish, MX, CW, BY, BH, SW  # noqa: E402
from diagram_core import *  # noqa: E402,F401,F403

STEPS = [("AI", "設計表"), ("人", "承認"), ("AI", "生成"), ("機械", "検査"), ("AI", "レビュー"), ("人", "確認")]
SRC = [("図の型 J〜S の見本（例は架空）", None)]
BODY = (MX, 0.25, CW, 6.0)   # SVG に切り出す範囲（現在地マップ〜本文）
FIGS = []

setup(series="生成AI × 単体テスト", tabs=None)


def slide(crumb, title, lead, band, notes, name, cur=None):
    s = frame(crumb, title, lead=lead, band=band, source=SRC, notes=notes)
    c = Canvas("navy")
    if cur is not None:
        stepmap(c, STEPS, cur)
    FIGS.append((name, title, s, c))
    return c


cover("生成AI × 単体テスト", "AIが作り、機械とAIが確かめる", "設計書を入力に、人が見るのは設計表と指摘だけ",
      chapters=[("全体像", "6つの工程"), ("工程の中身", "照合・検査"), ("導入", "設定と進め方")])

# --- J 全体像
c = slide("全体像", "全体像：人が手を動かすのは②と⑥の2か所だけ",
          "担当の帯（人・AI・機械）の上を工程が流れ、受け渡す書類が線の途中に乗る",
          "④でFAILが出たら③に戻り、AIが自分で直す", "型J。工程の間の線の途中に受け渡す書類を置く。", "J_overview")
lane_flow(c, MX, BY, CW, BH,
          steps=[("AI", "① 設計表を\n作る"), ("人", "② 設計表を\n承認"), ("AI", "③ テストを\n作る"),
                 ("機械", "④ 自動で\n検査"), ("AI", "⑤ 別の会話で\nレビュー"), ("人", "⑥ 指摘を\n確認")],
          artifacts=[("設計表", "h"), ("承認済み", "h"), ("テスト", "w"), ("検査結果", "m"), ("指摘", "a")],
          inputs=("設計書\n＋ヘッダ", "w"), loop=(4, 3, "FAILならAIが直す"), output="完成した\nテスト一式")

# --- 物を並べる
c = slide("完成イメージ", "完成イメージ：1関数ごとに4つの書類が揃う", "人が開くのは、目の印がついた設計表と指摘一覧の2つだけ",
          "テストコードは読まず、検査結果は PASS だけ確かめる", "物を物として描く例。書類・目・札だけで構成する。", "objects")
items = [("設計表", "6ケース", "h", "AIが作り人が承認", "human", True), ("テスト", "92行", "w", "AI", "ai", False),
         ("検査結果", "PASS", "m", "機械", "machine", False), ("指摘一覧", "重大度つき", "a", "AI（別の会話）", "ai", True)]
cw = CW / 4
for i, (nm, tag, st, who, wc, see) in enumerate(items):
    cx = MX + cw * i + cw / 2
    if see:
        eye(c, cx, BY + 0.2)
        c.text(cx - 1, BY + 0.42, 2, 0.3, "人が見る", 13, "human", True, "center")
    doc(c, cx - 0.8, BY + 0.85, 1.6, 1.9, title=nm, st=st, center=True, size=15)
    chip(c, cx, BY + 1.95, tag, fill=DOC_STY[st][1], anchor="center")
    chip(c, cx, BY + 3.0, who, fill=wc, anchor="center")
    if i < 3:
        arrow_to(c, cx + 0.9, BY + 1.8, cx + cw - 0.9, BY + 1.8, "muted", 1.5)

# --- Q 分解（条件はグループ色で分ける）
c = slide("① 設計表を作る", "分解：設計書の条件を1行1ケースに分ける", "条件ごとにグループ色で分け、分かれた先のケースへ曲線でつなぐ",
          "根拠の節番号を書けないケースは作らない", "型Q。元と先の箱を置き、fanout で曲線をつなぐ。", "Q_fanout", cur=1)
# 条件は担当ではないので、担当の色ではなくグループ色で分ける
conds = [("3.2.1", "未初期化なら\nkNotInitialized", "group1"), ("3.2.2", "0〜250 なら\n保持して kOk", "group2"),
         ("3.2.3", "範囲外なら\nkOutOfRange", "group3")]
doc(c, MX, BY, 4.1, BH - 0.05, title="設計書 3.2 SetSpeed(kmh)", st="w")
src, colof = {}, {}
for i, (sec, t, col) in enumerate(conds):
    y = BY + 0.62 + i * 1.08
    c.rect(MX + 0.2, y, 3.7, 0.86, fill=col + "_soft", line=None, radius=0.06)
    c.rect(MX + 0.2, y, 0.1, 0.86, fill=col)
    c.text(MX + 0.4, y, 0.8, 0.86, sec, 14, col, True, "left", "middle")
    c.text(MX + 1.15, y, 2.7, 0.86, t, 13, "ink", False, "left", "middle")
    src[sec], colof[sec] = (MX + 0.2, y, 3.7, 0.86), col
rows = [("SPD006", "未初期化で 100 → kNotInitialized", "3.2.1"), ("SPD001", "0 → kOk・Speed()=0", "3.2.2"),
        ("SPD003", "250 → kOk・Speed()=250", "3.2.2"), ("SPD005", "120 → kOk・Speed()=120", "3.2.2"),
        ("SPD002", "-1 → kOutOfRange・値は不変", "3.2.3"), ("SPD004", "251 → kOutOfRange・値は不変", "3.2.3")]
rx, rw, tg = 7.6, SW - MX - 7.6, []
for i, (idv, t, sec) in enumerate(rows):
    y = BY + 0.05 + i * 0.66
    c.rect(rx, y, rw, 0.5, fill="panel", line="rule", lw=1.25, radius=0.06)
    c.rect(rx, y, 0.07, 0.5, fill=colof[sec])
    chip(c, rx + 0.15, y + 0.08, idv, fill=colof[sec], h=0.34)
    c.text(rx + 1.25, y, rw - 1.95, 0.5, t, 13, "ink", False, "left", "middle")
    c.text(rx + rw - 0.75, y, 0.7, 0.5, sec, 12, "sub", False, "right", "middle")
    tg.append((sec, (rx, y, rw, 0.5)))
fanout(c, src, tg, colof)

# --- コードの抜粋と表の行の対応
c = slide("③ テストを作る", "対応：設計表の行が、そのままテストのデータ行になる", "表の行とコードの行を曲線で結び、どこがどこに写ったかを見せる",
          "ケースを足してもデータが1行増えるだけ", "code_block の戻り値（行の中心 y）に curve をつなぐ。", "code_map", cur=3)
trows = [("SPD001", "0 → kOk・Speed()=0"), ("SPD003", "250 → kOk・Speed()=250"), ("SPD005", "120 → kOk・Speed()=120")]
tb = []
for i, (idv, t) in enumerate(trows):
    y = BY + 0.35 + i * 0.75
    c.rect(MX, y, 3.9, 0.56, fill="panel", line="human", lw=1.5, radius=0.06)
    chip(c, MX + 0.1, y + 0.11, idv, fill="human", h=0.34)
    c.text(MX + 1.25, y, 2.6, 0.56, t, 13, "ink", False, "left", "middle")
    tb.append((MX, y, 3.9, 0.56))
code = ["TEST_P(SpeedCtrlSetSpeedValidTest, ReturnsOkAndKeepsSpeed) {",
        "  const Result result = ctrl_.SetSpeed(c.input);",
        "  EXPECT_EQ(Result::kOk, result);",
        "  EXPECT_EQ(c.expected_speed, ctrl_.Speed());",
        "}",
        "INSTANTIATE_TEST_SUITE_P(SetSpeed, SpeedCtrlSetSpeedValidTest,",
        "  ::testing::Values(ValidCase{\"SPD001\",   0,   0},",
        "                    ValidCase{\"SPD003\", 250, 250},",
        "                    ValidCase{\"SPD005\", 120, 120}),",
        "  IdAsName);"]
ys, cb = code_block(c, MX + 4.9, BY - 0.05, CW - 4.9, "SpeedCtrl_SetSpeed_test.cpp（抜粋）", code,
                    hl={6: "link", 7: "link", 8: "link"}, size=12, mark_w=4.6)
for k, b in enumerate(tb):
    curve(c, b[0] + b[2] + 0.04, b[1] + b[3] / 2, cb[0] - 0.04, ys[6 + k], color="human")

# --- M ランプ（仕組み）
c = slide("④ 自動で検査", "検査：5つのランプが全部つくまでAIが直す", "検査項目を丸いランプで並べ、FAIL の差し戻しを下に点線で通す",
          "人に回るのは、全部 PASS したものだけ", "型M（仕組み）。枠の左右に工程をつなぎ、差し戻しは下を通す。", "M_lamps", cur=4)
box(c, MX, BY + 0.55, 1.7, 0.9, "AI\nテストを作る", fill="ai", line=None, size=15, color="white")
gx, gy, gw, gh = lamps(c, MX + 2.3, BY, 7.3, [("C1", "ビルド"), ("C2", "テスト\n実行"), ("C3", "設計表と\nID照合"),
                                            ("C4", "構造・\n書き方"), ("C5", "カバ\nレッジ")], title="check_tests.py（機械）")
arrow_to(c, MX + 1.75, BY + 1.0, gx - 0.05, BY + 1.0)
arrow_to(c, gx + gw + 0.05, BY + 1.0, gx + gw + 0.65, BY + 1.0, "machine")
c.text(gx + gw + 0.05, BY + 0.62, 0.7, 0.3, "PASS", 12, "machine", True)
box(c, gx + gw + 0.7, BY + 0.55, SW - MX - (gx + gw + 0.7), 0.9, "⑤ レビュー\nへ進む", line="ai", size=14, color="ai")
elbow(c, [(gx + gw / 2, gy + gh + 0.03), (gx + gw / 2, gy + gh + 0.4), (MX + 0.85, gy + gh + 0.4), (MX + 0.85, BY + 1.5)],
      color="warn", dash=True)
chip(c, gx + gw / 2 - 2.2, gy + gh + 0.47, "FAIL：出力をそのままAIへ返す（最大5回）", fill="accent_soft", color="warn", line="warn")

# --- K 照合
c = slide("④の中身：ID照合", "照合：相手のいない札がFAILの理由になる", "左は設計表の1列目、右は実行したテストの名前。同じIDどうしを線で結ぶ",
          "ソースではなく実行結果を見るので、実行されていないテストも見逃さない", "型K。右の ng は『ng:札の文字』。", "K_match")
match(c, MX, BY - 0.05, CW, ["SPD001", "SPD002", "SPD003", "SPD004", "SPD005"],
      [("SPD001", "SpeedCtrlTest.SPD001_Set0", "ok"), ("SPD002", "SpeedCtrlTest.SPD002_SetMinus1", "ok"),
       ("SPD003", "SpeedCtrlTest.SPD003_Set250", "ok"), (None, "SpeedCtrlTest.ValidRange", "ng:IDなし")],
      left_title="設計表の1列目", right_title="実行したテストの名前", left_sub="表の行頭のID",
      right_sub="gtest の実行結果（JSON）から抜く", miss_label="相手がいない → 未実装")

# --- M ランプ（結果）
c = slide("④の実行例", "実行例：ルールなしのテストは5項目中4つでFAIL", "結果を行で並べ、PASS / FAIL を色・印・文字の3つで示す",
          "出力をそのままAIに返せば、AIが自分で直せる", "型M（結果）。results を渡すと行の表示。", "M_results", cur=4)
doc(c, MX, BY, 2.6, BH - 0.1, title="test_speed.cpp", sub="ルールなしで\nAIが書いたテスト", st="b", bars=10, size=13)
arrow_to(c, MX + 2.7, BY + 2.0, MX + 3.2, BY + 2.0)
lamps(c, MX + 3.3, BY + 0.05, CW - 3.3, [("C1", "ビルド"), ("C2", "テスト実行"), ("C3", "設計表と照合"), ("C4", "構造・書き方"),
                                       ("C5", "カバレッジ")],
      results=[("ok", ""), ("ng", "SPD002 の期待値が設計表と違う"), ("ng", "SPD004〜006 が未実装、IDなし1件"),
               ("ng", "for を使用・アサーションなし"), ("ng", "分岐 66.7%（基準 100%）")])

# --- L ふるい
c = slide("⑥ 人の範囲", "ふるい：誤りの種類ごとに見つける担当を決める", "左が誤りの種類、右が段ごとの担当。担当の色の印でどこでとらえるかを示す",
          "残るリスクはAIレビューの見逃し。安全関連は人が抜き取りで補う", "型L。kinds の担当キーで入る段が決まる。", "L_sieve", cur=6)
sieve(c, MX, BY - 0.05, CW, BH,
      kinds=[("ビルド不可・失敗", "機械"), ("ケースの書き忘れ", "機械"), ("巨大・検証なし", "機械"), ("通らない分岐", "機械"),
             ("期待値が表と違う", "AI"), ("期待値が実装の写し", "AI"), ("ケースそのものの漏れ", "人"), ("AIの見逃し", "人")],
      stages=[("機械", "機械がとらえる", "④ check_tests.py"), ("AI", "AIがとらえる", "⑤ ut-review"),
              ("人", "人がとらえる", "② 設計表 ＋ ⑥ 抜き取り")])

# --- N メーター
c = slide("設定", "メーター：判断が多い工程ほどエフォートを上げる", "AIを使う工程ごとに、5段階のどこに設定するかを示す",
          "推奨の初期値。試行で見逃しと時間を見て調整する", "型N。level=None で『設定なし』。", "N_gauge")
lv = ["minimal", "low", "medium", "high", "xhigh"]
cfg = [("AI", "① 設計表", 3, "判断が多い"), ("人", "② 承認", None, "人の作業"), ("AI", "③ 生成", 2, "表と手本の写し"),
       ("機械", "④ 検査", None, "AIを使わない"), ("AI", "⑤ レビュー", 4, "見逃しが痛い"), ("人", "⑥ 確認", None, "人の作業")]
cw = CW / 6
for i, (o, nm, l, note) in enumerate(cfg):
    x = MX + i * cw + 0.08
    col, soft = OWN[o]
    box(c, x, BY - 0.05, cw - 0.16, 0.45, nm, fill=col if o == "AI" else soft, line=col, size=14,
        color="white" if o == "AI" else col)
    gauge(c, x + 0.1, BY + 0.6, lv, l, w=cw - 0.36, note=note)

# --- O 分かれ道
c = slide("確認したいこと", "分かれ道：答えによって進め方が変わる", "問いを紺の六角形に、答えごとの進み先を箱に。注意が要る進み先だけ赤茶にする",
          "決めてほしいこと：試行するモジュールを1つ", "型O。様式 b は注意が要る進み先。", "O_branch")
branch(c, MX, BY, 5.6, "設計書に期待結果は書いてある？",
       [("ある", "ut-design で\nそのまま作る", "a"), ("ない", "コードから起こし\n人が仕様として承認", "b")])
branch(c, MX + 6.1, BY, 2.9, "テストの単位は？", [("関数", "設計表は\n関数ごと", "a"), ("機能", "設計表は\n機能ごと", "a")])
branch(c, MX + 9.5, BY, CW - 9.5, "品質ゲートの基準は？", [(None, "check_config\nの閾値に入れる", "m")])

# --- R 段階と範囲の推移
c = slide("導入の進め方", "推移：並行運用で比べてから人のレビューを絞る", "段階を矢羽根で並べ、その下で担当ごとの範囲が太る・細る様子を帯で示す",
          "人だけが見つけた指摘をチェックリストに足してから切り替える", "型R。帯の太さは各段の境目の値（0〜1）。", "R_phases")
phases(c, MX, BY - 0.05, CW, BH,
       steps=[("ルールと手本", "AGENTS.md・手本"), ("既存テストを検査", "--no-trace で棚卸し"),
              ("設計表から生成", "1モジュールで試行"), ("AIレビュー並行", "人の指摘と比べる")],
       bands=[("人のレビュー範囲", "人", [1, 1, 1, 1, 0.3]), ("機械とAIが見る範囲", "AI", [0.25, 0.45, 0.7, 1, 1])],
       switch=(4, "人だけの指摘が減ったら切り替え"))

# --- P 輪
c = slide("用意するもの", "輪：最初に7つ用意したら、あとは毎回6工程を回す", "左に一度だけ用意する物、右に毎回まわす工程を円周に置く",
          "人が手を動かすのは2と6だけ", "型P。人の工程は塗りで目立たせる。", "P_cycle")
c.rect(MX, BY, 6.4, BH, fill="panel", line="rule", lw=1.25, radius=0.15)
c.text(MX + 0.2, BY + 0.07, 6, 0.42, "最初に1回だけ用意する", 16, "ink", True)
for i, (t, st) in enumerate([("設計書", "w"), ("ビルド環境", "m"), ("AGENTS.md", "a"), ("手本テスト", "a"), ("スキル3本", "a"),
                             ("check_config", "m"), ("合格条件", "h")]):
    doc_icon(c, MX + 0.9 + (i % 4) * 1.5, BY + 1.05 + (i // 4) * 1.45, st=st, label=t)
cycle(c, MX + 9.4, BY + BH / 2, 1.45, [(o, f"{i + 1}\n{n}") for i, (o, n) in enumerate(STEPS)], center="毎回まわす")

# --- S シーケンス（行ごとの帯＋右の注釈列）
c = slide("① 設計表を作る", "シーケンス：alt・opt の分岐ごとに確かめる項目を作る", None, None,
          "型S。1行=1メッセージ。右の列で、行ごとに項目番号か『×＋理由』を対応させる。"
          "alt の else は破線で区切る。× の行は帯が淡い赤茶になる。", "S_sequence")
sequence(c, MX, 1.6, CW, 5.3,
         lifelines=["VehicleApp", "SpeedCtrl", "SpeedSensor", "CanIf", "DiagLogger"],
         rows=[("call", 0, 1, "SetSpeed(kmh)"),
               ("self", 1, "ret = kOk"),
               ("call", 1, 2, "Read()"),
               ("ret", 2, 1, "raw"),
               ("call", 1, 3, "Send(frame)"),
               ("ret", 3, 1, "result"),
               ("self", 1, "ret = kNotInitialized"),
               ("async", 1, 4, "Log(kNotInit)"),
               ("self", 1, "ret = kSendError"),
               ("ref", 1, 3, "送信リトライ（図 3-4）"),
               ("ret", 1, 0, "ret")],
         frags=[("alt", "初期化済み", 4, 8, [(6, "")]), ("opt", "result≠kOk", 8, 8)],
         notes=[("1", "UT-01 入口"), ("x", "初期化（使う分岐の項目で確認）"), ("1", "UT-02"), ("1", "UT-02 戻り値"),
                ("2", "UT-03 送信"), ("2", "UT-04"), ("3", "分岐：UT-05"), ("3", "UT-06"),
                ("4", "分岐：UT-07"), ("ref", "UT-08〜10"), ("x", "戻り値（呼び出し元の図で扱う）")],
         notes_w=3.5, notes_title="①〜④・ref＝項目にする行：項目番号\n×＝項目にしない行：理由")

c = slide("② 設計表を承認", "シーケンス：スレッド間は非同期で渡し、loop で待つ", None,
          "受信スレッドは待つだけにし、処理は制御スレッドに渡す",
          "型S（注釈列なし）。notes=None で図を横幅いっぱいに描く。async は開いた矢じり、ret は破線。", "S_threads")
sequence(c, MX, 1.6, CW, 4.55,
         lifelines=["RxThread", "MsgQueue", "CtrlThread", "SpeedCtrl"],
         rows=[("async", 0, 1, "Push(SpeedReq)"),
               ("call", 2, 1, "Pop(timeout=50ms)"),
               ("ret", 1, 2, "SpeedReq"),
               ("call", 2, 3, "SetSpeed(kmh)"),
               ("ret", 3, 2, "ret"),
               ("ret", 1, 2, "kTimeout"),
               ("self", 2, "周期の見張りに生存を通知")],
         frags=[("loop", "停止要求まで", 1, 6), ("alt", "要求あり", 2, 5, [(5, "タイムアウト")], (1, 3))],
         notes=None)

# --- 出力: PPTX と SVG
for name, title, s, c in FIGS:
    c.to_pptx(s)
finish(os.path.join(os.getcwd(), "out", "diagram_deck.pptx"))
svg_dir = os.path.join(os.getcwd(), "out", "svg")
os.makedirs(svg_dir, exist_ok=True)
cards = []
for name, title, s, c in FIGS:
    with open(os.path.join(svg_dir, f"{name}.svg"), "w", encoding="utf-8") as f:
        f.write(c.to_svg(view=BODY, label=title))
    cards.append(f'<h2>{title}</h2><img src="{name}.svg" width="960">')
with open(os.path.join(svg_dir, "index.html"), "w", encoding="utf-8") as f:
    f.write('<!DOCTYPE html><meta charset="utf-8"><title>diagram_core SVG</title>'
            '<body style="font-family:sans-serif;background:#F3F6FA">' + "".join(cards) + "</body>")
print(svg_dir)
