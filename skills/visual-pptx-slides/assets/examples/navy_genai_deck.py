"""作例：生成AI活用ベストプラクティス（初心者向け、表紙込み32枚）。navy_parts の全パターンを使った完成デッキ。

    python <SKILL_DIR>/assets/examples/navy_genai_deck.py   # → カレントディレクトリの out/genai_deck.pptx
生成物はカレントディレクトリに出る。リポジトリの外（一時フォルダなど）で実行する。
このファイルは読むための見本。新しいデッキは assets/templates/build_deck_navy.py から始める。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.environ.get("SLIDE_SKILL_DIR", os.path.normpath(os.path.join(HERE, "..", "..")))
sys.path.insert(0, os.path.join(SKILL_DIR, "scripts"))
from navy_parts import *  # noqa: E402,F401,F403
import navy_parts as NP  # noqa: E402

deck = setup(series="生成AI活用 入門", tabs=["プロンプト", "ハーネス", "effort", "実践"])
OUT = os.path.join(os.getcwd(), "out", "genai_deck.pptx")

U_PBP = "https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices"
U_PE = "https://claude.com/resources/articles/best-practices-for-prompt-engineering"
U_GOAL = "https://code.claude.com/docs/en/goal"
U_LOOP = "https://claude.com/resources/articles/getting-started-with-loops"
U_AG = "https://agents.md"
U_SK = "https://agentskills.io/specification"
U_EF = "https://platform.claude.com/docs/en/build-with-claude/effort"
U_SBP = "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices"
S_PROMPT = [("Anthropic「Prompting best practices」", U_PBP), ("Anthropic「Best practices for prompt engineering」(2025-11-10)", U_PE)]
S_GOAL = [("Claude Code Docs「/goal」", U_GOAL), ("Anthropic「Getting started with loops」(2026-06-30)", U_LOOP),
          ("「Prompting best practices」", U_PBP), ("をもとに整理", None)]
S_AGENTS = [("AGENTS.md 公式サイト", U_AG)]
S_SKILLS = [("Agent Skills Specification", U_SK)]
S_EFFORT = [("Claude Platform Docs「Effort」", U_EF)]
S_SBP = [("Anthropic「Skill authoring best practices」", U_SBP)]
SRC_UC = [("Agent Skills Specification", U_SK), ("（工程と担い手は一例）", None)]
S_ALL = [("AGENTS.md", U_AG), ("Agent Skills", U_SK), ("Effort", U_EF), ("Prompting best practices", U_PBP), ("/goal", U_GOAL)]

# --- 1. 表紙 -------------------------------------------------------------
s = deck.blank(page=False)
NP._bg(s)
s.text(MX, 1.2, CW, 0.5, "生成AI活用 入門 ｜ 初心者向け説明会", size=18, color="sub", name="T:series")
s.text(MX, 1.9, CW, 1.0, "生成AIに仕事を任せる3つのつまみ", size=44, bold=True, color="primary",
       name="TITLE", valign="middle")
s.text(MX, 2.95, CW, 0.6, "プロンプト・ハーネス（AGENTS.md / Agent Skills）・effort のベストプラクティス",
       size=20, color="ink", name="T:subtitle")
s.line(MX, 3.75, SW - MX, 3.75, color="rule", width=1.25)
tw = (CW - 0.3 * 3) / 4
for i, (t, sub) in enumerate([("プロンプト", "その場で書く指示"), ("ハーネス", "毎回の前提と手順"),
                              ("effort", "考える深さ"), ("実践", "自分の仕事へ")]):
    x = MX + i * (tw + 0.3)
    bx(s, x, 4.2, tw, 0.75, f"{i + 1}  {t}", "n", 20)
    s.text(x, 5.05, tw, 0.45, sub, size=16, color="sub", align="center", name="T:cov-sub")
s.text(MX, 5.9, CW, 0.5, "組み込みソフト開発の3つの作業（SW要件分析・設計レビュー・不具合調査）を例に進めます", size=16,
       color="secondary", bold=True, name="T:cov-note")
s.notes("今日は、生成AIに良い仕事をしてもらうための3つの調整ポイントを、具体例と一緒に見ていきます。")
NP.PAGES.append(s)

# --- 2. 結論 -------------------------------------------------------------
s = frame("結論", "結論：調整するのはプロンプト・ハーネス・effort",
          lead="AIの成果は、渡す情報と考えさせ方で決まる。3つを仕事に合わせて調整する",
          band="毎回変わる話はプロンプト、変わらない話はハーネス、質と速さは effort で調整する",
          source=S_ALL,
          notes="結論を先に言います。調整するのは、その場で書くプロンプト、毎回の前提を置いておくハーネス、"
                "そして考える深さの effort の3つです。今日はこの順で話します。")
grid(s, MX, BY, CW, BH, ["", "1 プロンプト", "2 ハーネス", "3 effort"],
     [["何を調整するか", "今回の目的・完了条件・\nガードレール", "AGENTS.md（毎回の前提）\nAgent Skills（作業の手順）", "考える深さ\nlow 〜 max"],
      ["どこに書くか", "チャットのプロンプト", "フォルダに置くファイル", "ツールの設定"],
      ["どのくらい変わるか", "毎回変わる", "ほとんど変わらない", "作業の難しさで変える"]],
     [2.2, 3.3, 3.3, 3.3], styles=["n", "w", "w", "w"], size=16, hsize=18)

# --- 3. 3つの代表例 --------------------------------------------------------
s = frame("例題", "例題：3つの仕事を通しで追いかける",
          lead="組み込みソフト開発でよくある3つの作業。自分の作業に一番近いものを1つ選んで聞く",
          band="以降のスライドでは、この3つの仕事にどう当てはめるかを毎回示す",
          source="対象: AGENTS.md や Agent Skills を読み込めるAIツール（コーディングエージェントなど）",
          notes="ここから先は、この3つの仕事を例に説明します。自分の仕事に近いものを1つ選んで追いかけてください。")
grid(s, MX, BY, CW, BH, ["", "SW要件分析", "設計レビュー", "不具合調査"],
     [["プロンプトの例", "「システム要求から\nSW要求を書き出して」", "「この設計書を\nレビューして」", "「CANタイムアウトの\n原因を調べて」"],
      ["毎回伝えていること", "要求の書き方・ID体系", "レビュー観点・指摘の書式", "ログの場所・読み方"],
      ["つまずきやすい点", "曖昧な表現が残る", "細かい指摘ばかりになる", "根拠なく原因を断定する"]],
     [2.2, 3.3, 3.3, 3.3], styles=[["n", "w", "w", "w"], ["n", "w", "w", "w"], ["n", "b", "b", "b"]],
     size=16, hsize=18)

# --- 4. 記憶ゼロ -----------------------------------------------------------
s = frame("前提", "前提：AIは会話のたびに記憶ゼロから始める",
          lead="AIが見えるのは、今の会話のコンテキストウィンドウの中だけ。書かなかった前提は推測で埋まる",
          band="同じ説明の繰り返しと、説明漏れによる推測をどう減らすかが今日のテーマ",
          source="会話をまたいだ記憶の有無はツールの設定によって異なる（ここでは一般的な場合）",
          notes="AIが判断に使えるのは、今の会話でコンテキストウィンドウに入っている情報だけです。"
                "会話が終わると中身は消えるので、次の会話で書き方の説明を忘れると、AIは推測で埋めます。")
legend(s, MX, BY - 0.02, [("●", "伝えた前提"), ("○", "今回の資料"), ("x", "推測で補った内容")])
wy, wh = BY + 0.4, 1.45
ww, aw = 2.7, 0.8
ctxwin(s, MX, wy, ww, wh, "1回目の会話")
dots(s, MX + 0.5, wy + 0.42, ww - 1.0, wh - 0.55, ["●●○", "○●●"])
x2 = MX + ww + aw
arrow(s, MX + ww + 0.05, wy + wh / 2, x2 - 0.05, wy + wh / 2)
s.text(MX + ww - 0.05, wy + wh / 2 - 0.42, aw + 0.1, 0.36, "会話終了", size=12, color="sub",
       align="center", name="T:al")
panel(s, x2, wy, 1.8, wh, kind="dash")
s.text(x2, wy, 1.8, wh, "記憶は\n残らない", size=15, bold=True, color="sub", align="center",
       valign="middle", name="T:empty")
x3 = x2 + 1.8 + aw
arrow(s, x2 + 1.85, wy + wh / 2, x3 - 0.05, wy + wh / 2)
s.text(x2 + 1.75, wy + wh / 2 - 0.42, aw + 0.1, 0.36, "次の会話", size=12, color="sub",
       align="center", name="T:al")
ctxwin(s, x3, wy, ww, wh, "2回目の会話")
dots(s, x3 + 0.5, wy + 0.42, ww - 1.0, wh - 0.55, ["●xx", "○x "])
x4 = x3 + ww + 0.45
arrow(s, x3 + ww + 0.05, wy + wh / 2, x4 - 0.05, wy + wh / 2)
rw = SW - MX - x4
bx(s, x4, wy + 0.05, rw, 0.6, "AIは書き方とIDを\n推測で埋める", "w", 13)
arrow(s, x4 + rw / 2, wy + 0.68, x4 + rw / 2, wy + 0.82)
bx(s, x4, wy + 0.85, rw, 0.6, "× 独自のIDと書き方\nで出力 → 書き直し", "b", 13)

py, ph = BY + 2.0, BB - BY - 2.0
pw = (CW - 0.25) / 2
for k, (lab, kind, its, res, rst) in enumerate([
        ("1回目：書き方とID体系を説明した", "good",
         [("●", "プロンプト：SW要求を書き出して"), ("●", "書き方：1文1要求「〜すること」"),
          ("●", "ID体系：SWR-機能-連番"), ("○", "システム要求仕様書 3章")],
         "○ 意図どおり\n指定の書き方\nとIDで出力", "k"),
        ("2回目：説明を書き忘れた", "bad",
         [("●", "プロンプト：SW要求を書き出して"), ("x", "書き方：推測で補う"),
          ("x", "ID体系：推測で補う"), ("○", "システム要求仕様書 3章")],
         "× 意図と違う\n独自のIDと\n書き方で出力", "b")]):
    x = MX + k * (pw + 0.25)
    panel(s, x, py, pw, ph, lab, kind=kind, size=15)
    s.text(x + pw - 2.3, py + 0.1, 2.1, 0.3, "↓ AIが読み込む情報", size=11, color="sub", align="right",
           name="T:rd")
    iw_ = 3.75
    for j, (kd, t) in enumerate(its):
        item(s, x + 0.2, py + 0.5 + j * 0.38, iw_, 0.33, kd, t, 12)
    arrow(s, x + 0.2 + iw_ + 0.05, py + 0.5 + 0.74, x + iw_ + 0.6, py + 0.5 + 0.74)
    bx(s, x + iw_ + 0.65, py + 0.5, pw - iw_ - 0.85, 1.43, res, rst, 13)

# --- 5. 全体像 -------------------------------------------------------------
s = frame("全体像", "全体像：AIはコンテキストウィンドウの中だけを見て働く",
          lead="プロンプトとハーネスのファイルが、1つの窓に読み込まれる。考える深さは effort で決まる",
          band="期待どおりでないときは、窓に何が入っていて何が足りないかを考えて直す",
          source=S_ALL,
          notes="AIが作業に使うのは、コンテキストウィンドウに入った情報だけです。毎回あなたが書くプロンプト、"
                "自動で読まれる AGENTS.md とスキルの名前と説明、選ばれたときに読まれる SKILL.md の本文、作業中に開いた資料。"
                "これらを見て、effort で決めた深さで考えて作業します。")
rows = [("毎回\nあなたが書く", "プロンプト", "目的・完了条件・ガードレール", "n"),
        ("常に\n自動で読む", "AGENTS.md", "要求の書き方・ID体系・触らないファイル", "g"),
        ("常に\n自動で読む", "スキルの名前と説明", "sw-requirements：SW要求を書き出す…", "g"),
        ("選ばれた時\n自動で読む", "SKILL.md の本文", "手順・使う書式・検査スクリプト", "g"),
        ("作業中\nAIが開く", "資料・ツールの結果", "仕様書 3章・トレース検査の結果", "w")]
tw_, wx = 1.75, MX + 2.15
ww = 6.15
ctxwin(s, wx, BY, ww, BH, "コンテキストウィンドウ（AIが今見ている情報のすべて）", size=14)
bh, bg = 0.6, 0.1
by0 = BY + 0.55
bw = 4.55
panel(s, wx + 0.12, by0 + bh + bg - 0.07, ww - 0.24, 3 * bh + 2 * bg + 0.14, kind="dash")
s.text(wx + 0.25 + bw + 0.1, by0 + bh + bg, ww - bw - 0.6, 3 * bh + 2 * bg, "ハーネス\n（ファイル\nに書く）",
       size=13, bold=True, color="primary", align="center", valign="middle", name="T:hn")
for i, (tag, lab, ex, st) in enumerate(rows):
    yy = by0 + i * (bh + bg)
    bx(s, MX, yy, tw_, bh, tag, "w", 12)
    arrow(s, MX + tw_ + 0.04, yy + bh / 2, wx + 0.2, yy + bh / 2)
    o = STY[st]
    s.box(wx + 0.25, yy, bw, bh, fill=o["fill"], line=o["line"], lw=1.25, radius=0.06)
    c = "white" if st == "n" else "primary"
    s.text(wx + 0.4, yy, bw - 0.3, bh,
           [[(lab, {"bold": True, "color": c})], [(ex, {"color": "white" if st == "n" else "ink"})]],
           size=12, valign="middle", name="T:band5")
rx = wx + ww + 0.4
rw = SW - MX - rx
arrow(s, wx + ww + 0.04, BY + 1.0, rx - 0.04, BY + 1.0)
bx(s, rx, BY + 0.45, rw * 0.56, 1.1, "AIモデル\n窓の中だけを\n見て作業", "g", 13)
bx(s, rx + rw * 0.6, BY + 0.45, rw * 0.4, 1.1, "effort\n考える深さ\nlow〜max", "k", 12)
s.line(rx + rw * 0.56, BY + 1.0, rx + rw * 0.6, BY + 1.0, color="primary", width=1.5)
arrow(s, rx + rw * 0.28, BY + 1.58, rx + rw * 0.28, BY + 1.95)
bx(s, rx, BY + 2.0, rw, 0.6, "成果物", "w", 14)
arrow(s, rx + rw / 2, BY + 2.63, rx + rw / 2, BY + 2.95)
bx(s, rx, BY + 3.0, rw, 1.0, "あなた\n確認して採用を判断", "n", 14)

# --- 6. 新人に頼む ----------------------------------------------------------
s = frame("プロンプト", "基本：事情を知らない新人に頼むつもりで書く", tab=0,
          lead="AIは優秀だが、あなたの職場の事情を知らない。頭の中の前提は書かないと届かない",
          band="同僚テスト：事情を知らない同僚が読んだだけで動けるかを、送る前に確かめる",
          source=S_PROMPT,
          notes="公式ガイドは、Claudeを『優秀だが、あなたの職場の事情を知らない新入社員』と考えるよう勧めています。")
panel(s, MX, BY, 5.2, BH, "あなたの頭の中にある前提", kind="plain")
for i, t in enumerate(["誰が読むか・何に使うか", "なぜ必要か", "どこまでやれば完了か", "やってはいけないこと"]):
    bx(s, MX + 0.25, BY + 0.6 + i * 0.82, 4.7, 0.66, t, "w", 16, align="left")
arrow(s, MX + 5.3, BY + 1.4, MX + 6.6, BY + 1.0)
arrow(s, MX + 5.3, BY + 2.6, MX + 6.6, BY + 3.0)
s.text(MX + 5.2, BY + 1.65, 1.5, 0.7, "書いたか\nどうか", size=14, color="sub", align="center",
       name="T:arrowlbl")
rx = MX + 6.75
panel(s, rx, BY, SW - MX - rx, 1.85, "○ 書いた前提", kind="good")
s.text(rx + 0.25, BY + 0.6, SW - MX - rx - 0.5, 1.1, "AIはきちんとこなす\n確かめ方も分かる", size=17,
       color="ink", name="T:goodtxt")
panel(s, rx, BY + 2.2, SW - MX - rx, 1.85, "× 書かなかった前提", kind="bad")
s.text(rx + 0.25, BY + 2.8, SW - MX - rx - 0.5, 1.1, "AIは推測で補う\n意図と違っても気づけない", size=17,
       color="ink", name="T:badtxt")

# --- 7. 3つのポイント -------------------------------------------------------
s = frame("プロンプト", "3つの要素：目的・完了条件・ガードレール", tab=0,

          band="形式を揃えたいときは、見本（例）を1〜3個添えるとさらに効く",
          source=S_GOAL,
          notes="プロンプトで押さえるのは、目的、完了条件、ガードレールの3つです。これは Anthropic の資料をもとに整理したものです。")
lead_links(s, [("Anthropic の資料（", None), ("/goal", U_GOAL), ("・", None), ("Loops", U_LOOP), ("・", None),
               ("Prompting best practices", U_PBP), ("）をもとに整理した3要素", None)])
panel(s, MX, BY, CW, 1.6, "一言だけのプロンプト（例：SW要件分析）")
flow(s, MX + 0.25, BY + 0.5, CW - 0.5, 0.9,
     [("プロンプト\n「この仕様から\nSW要求を書き出して」", "n", 3.2), ("AI\n粒度と書き方を推測", "w", 2.4),
      ("出力\n「適切に」などの曖昧語", "w", 2.6), ("× 書き直し", "b", 2.0)])
panel(s, MX, BY + 1.8, CW, 2.25, "3つを揃えたプロンプト")
x0 = MX + 0.25
bx(s, x0, BY + 2.3, 4.2, 0.5, "目的：設計者が迷わず設計できるように", "g", 14, align="left")
bx(s, x0, BY + 2.88, 4.2, 0.5, "完了条件：全要求にIDと上位要求の紐づけ", "g", 14, align="left")
bx(s, x0, BY + 3.46, 4.2, 0.5, "ガードレール：仕様にない値は補わない", "g", 14, align="left")
arrow(s, x0 + 4.25, BY + 3.13, x0 + 4.65, BY + 3.13)
flow(s, x0 + 4.7, BY + 2.6, CW - 0.5 - 4.7, 1.05,
     [("AI\n判断の基準が分かる", "w", 2.4), ("出力\n検証できる要求一覧", "w", 2.6), ("○ 意図どおり", "n", 2.0)])

# --- 8. 目的 ---------------------------------------------------------------
s = frame("プロンプト ① 目的", "①目的：「なぜ」を書くと、AIが自分で判断する", tab=0,
          lead="理由も伝えると、AIは書いていない場面にも応用する（公式ガイドの考え方を適用）",
          band="目的は「何のためか」「誰が使うか」を1文で添える",
          source=S_PROMPT,
          notes="公式ガイドの例です。ルールだけ伝えると、AIはそのルールだけを守ります。"
                "実行中のメモリ確保失敗を避けたいという理由を添えると、new や可変長配列のような書いていない部分もAIが自分で判断して避けます。")
panel(s, MX, BY, CW, 1.9, "ルールだけを伝える")
flow(s, MX + 0.25, BY + 0.55, CW - 0.5, 1.1,
     [("プロンプト\n「malloc は使わないで」", "n", 3), ("AI\nmalloc だけ避ける", "w", 2.6),
      ("出力\nnew や可変長配列が残る", "w", 2.6), ("× 動的確保が残る", "b", 2.4)])
panel(s, MX, BY + 2.1, CW, 1.95, "理由も添える")
flow(s, MX + 0.25, BY + 2.65, CW - 0.5, 1.1,
     [("プロンプト\n「メモリ不足で止まらないよう、\nmalloc は使わないで」", "n", 3), ("AI\n動的確保全般を\n避けるべきと判断", "w", 2.6),
      ("出力\n静的確保だけで実装", "w", 2.6), ("○ 意図どおり", "n", 2.4)], size=14)

# --- 9. 完了条件 ------------------------------------------------------------
s = frame("プロンプト ② 完了条件", "②完了条件：測れる状態と確かめ方で書く", tab=0,
          lead="確かめ方まで書くと、AIは自分でチェックし、満たすまで直してから止まる",
          band="完了条件を書くと、AIの報告を同じ基準で確かめられる",
          source=S_GOAL,
          notes="完了条件は、測れる状態と、その確かめ方をセットで書きます。Claude Code の /goal のドキュメントでも、"
                "測れる終了状態と確認方法を書くよう勧めています。確かめ方があると、AIは自分でチェックして、満たすまで直します。")
ph = 1.95
panel(s, MX, BY, CW, ph, "完了条件があると、AIは確かめてから止まる（例：SW要件分析）")
fy, fh = BY + 0.5, 0.85
ws_ = [2.6, 2.3, 3.0, 2.4]
gap = (CW - 0.5 - sum(ws_)) / 3
xs, x = [], MX + 0.25
for w_ in ws_:
    xs.append(x)
    x += w_ + gap
for i, (t, st) in enumerate([("プロンプト\n完了条件：全要求にID\nと上位要求の紐づけ", "n"),
                             ("AI\n要求一覧を作る", "w"),
                             ("AI　確かめ方でチェック\nトレース表で漏れゼロ？", "g"),
                             ("○ 完了を報告\n確認結果つき", "k")]):
    bx(s, xs[i], fy, ws_[i], fh, t, st, 13)
    if i < 3:
        arrow(s, xs[i] + ws_[i] + 0.04, fy + fh / 2, xs[i + 1] - 0.04, fy + fh / 2)
s.text(xs[2] + ws_[2], fy + fh / 2 - 0.36, gap, 0.3, "OK", size=12, bold=True, color="primary",
       align="center", name="T:ok")
dashed_loop(s, xs[2] + ws_[2] / 2, xs[1] + ws_[1] / 2, fy + fh, fy + fh + 0.22,
            "NG：漏れた要求を足して、もう一度チェック")
grid(s, MX, BY + ph + 0.15, CW, BB - BY - ph - 0.15, ["", "× 曖昧な頼み方", "○ 測れる状態", "○ 確かめ方"],
     [["SW要件分析", "「整理して」", "全要求にIDと上位要求の紐づけ", "トレース表で漏れゼロ"],
      ["設計レビュー", "「見ておいて」", "観点別の指摘と重要度", "全観点の確認済みを明記"],
      ["不具合調査", "「原因を調べて」", "原因候補と根拠のログ行", "再現手順で再現を確認"]],
     [2.2, 3.0, 3.4, 3.4], styles=["n", "b", "w", "w"], size=14, hsize=15)

# --- 10. ガードレール ---------------------------------------------------------
s = frame("プロンプト ③ ガードレール", "③ガードレール：越えてはいけない線を先に示す", tab=0,
          lead="変えてはいけないことと、やってはいけないことを書く。禁止だけでなく代わりの行動も添える",
          band="「〜するな」だけでなく「迷ったら手を止めて質問して」のように代わりの行動を書く",
          source=S_GOAL,
          notes="ガードレールは、途中で変えてはいけないことと、やってはいけないことです。公式ガイドは、"
                "『するな』よりも『こうして』と書くほうが効くとしています。")
grid(s, MX, BY, CW, BH, ["", "変えてはいけないこと", "やってはいけないこと", "代わりにどうするか"],
     [["SW要件分析", "上位要求の文言", "仕様にない値を補う", "「要確認」として残す"],
      ["設計レビュー", "設計書の本文", "設計書を書き換える", "指摘として報告する"],
      ["不具合調査", "実機の設定値", "実機に書き込む", "手順を提案して止まる"]],
     [2.2, 3.2, 3.2, 3.2], styles=["n", "w", "b", "k"], size=16, hsize=17)

# --- 11. テンプレート ----------------------------------------------------------
s = frame("プロンプト まとめ", "まとめ：3つの欄を埋めれば、プロンプトができる", tab=0,
          lead="次にプロンプトを書くときは、この型に沿って書いてから送る",
          band="3つの仕事それぞれの記入例は、27枚目の対応表にまとめている",
          source=S_GOAL,
          notes="3つの欄を埋めるだけでプロンプトになります。右はSW要件分析での記入例です。")
code(s, MX, BY, 5.6, BH, "プロンプトの型（コピーして使う）",
     "## 目的\n（何のために・誰が使うか）\n## 完了条件\n（どうなれば終わりか・どう確かめるか）\n"
     "## ガードレール\n（変えてはいけないこと・やってはいけないこと）\n## 見本（任意）\n（形式を揃えたいときに1〜3個）", size=14)
rx = MX + 5.9
panel(s, rx, BY, SW - MX - rx, BH, "記入例：SW要件分析", kind="good")
for i, (k, v) in enumerate([("目的", "設計者が迷わず設計できるSW要求にする"),
                            ("完了条件", "全要求にIDと上位要求の紐づけがあり、曖昧語がない"),
                            ("ガードレール", "仕様にない値は補わず「要確認」として残す")]):
    yy = BY + 0.6 + i * 1.12
    bx(s, rx + 0.25, yy, 1.7, 0.92, k, "n", 15)
    bx(s, rx + 2.05, yy, SW - MX - rx - 2.3, 0.92, v, "w", 15, align="left")

# --- 12. ハーネスへ -----------------------------------------------------------
s = frame("プロンプトからハーネスへ", "合図：同じ説明を3回したら、ハーネスに書く", tab=0,
          lead="毎回の説明をファイルに移すと、プロンプトは今回の話だけで済み、説明漏れもなくなる",
          band="ここからは、毎回の前提と手順を置いておく仕組み「ハーネス」の話",
          source=S_AGENTS,
          notes="毎回同じ説明をしているなら、それはファイルに書く合図です。目安として3回繰り返したら移しましょう。")
panel(s, MX, BY, CW, 1.9, "毎回チャットで説明する")
flow(s, MX + 0.25, BY + 0.55, CW - 0.5, 1.1,
     [("1回目\n規約を説明", "w", 2), ("2回目\nまた規約を説明", "w", 2), ("3回目\n説明を書き忘れる", "w", 2.2),
      ("× 規約と違う出力", "b", 2.4)])
panel(s, MX, BY + 2.1, CW, 1.95, "ファイルに一度だけ書く")
flow(s, MX + 0.25, BY + 2.65, CW - 0.5, 1.1,
     [("AGENTS.md に\n規約を書く", "g", 2), ("AIが会話の開始時に\n自動で読む", "w", 2.2), ("プロンプトは\n今回の話だけ", "w", 2),
      ("○ 毎回同じ前提", "n", 2.4)])

# --- 13. ハーネスとは ----------------------------------------------------------
s = frame("ハーネス", "ハーネス：AIに仕事を任せるための準備一式", tab=1,
          lead="人の担当者に仕事を任せるときと同じものを用意する。今回はオープンスタンダードの2つに絞る",
          band="ハーネスは特定のAIアプリ専用ではなく、ファイルとして持ち運べる",
          source=S_AGENTS + S_SKILLS,
          notes="ハーネスとは、AIに仕事を任せるための準備一式です。今日はオープンスタンダードの2つ、"
                "AGENTS.md と Agent Skills に絞ります。")
lw = 7.6
panel(s, MX, BY, lw, BH, "担当者に仕事を任せるときと、同じものを用意する")
s.text(MX + 0.25, BY + 0.5, 3.2, 0.4, "人の担当者に任せる場合", size=14, color="sub", name="T:h1")
s.text(MX + 4.1, BY + 0.5, 3.2, 0.4, "AIに任せる場合", size=14, color="sub", name="T:h2")
for i, (a, b, st) in enumerate([("チームのルールを伝える", "共通ルール（AGENTS.md）", "k"),
                                ("作業の手順書を渡す", "作業手順（Agent Skills）", "k"),
                                ("道具と権限を用意する", "ツール接続・権限（対象外）", "d")]):
    yy = BY + 0.95 + i * 0.98
    bx(s, MX + 0.25, yy, 3.3, 0.78, a, "g", 15, align="left")
    arrow(s, MX + 3.62, yy + 0.39, MX + 4.02, yy + 0.39)
    bx(s, MX + 4.1, yy, 3.25, 0.78, b, st, 15, align="left")
rx = MX + lw + 0.35
panel(s, rx, BY, SW - MX - rx, BH, "オープンスタンダード", kind="good")
s.text(rx + 0.25, BY + 0.5, SW - MX - rx - 0.5, 0.75, "一度書けば複数のツールで使える\n（AGENTS.md 対応ツールの例）",
       size=14, color="ink", name="T:osd")
for i, t in enumerate(["Codex", "Cursor", "GitHub Copilot", "Gemini CLI", "ほか多数"]):
    bx(s, rx + 0.25, BY + 1.38 + i * 0.52, SW - MX - rx - 0.5, 0.42, t, "w", 14)

# --- 14. AGENTS.md = README ----------------------------------------------------
s = frame("ハーネス ① AGENTS.md", "AGENTS.md：AIのための README", tab=1,
          lead="人向けの README はそのまま残し、AIにだけ必要な細かい手順を分けて書く",
          band="形式は普通の Markdown。必須の項目はなく、見出しも自由。フォルダの一番上に置く",
          source=S_AGENTS,
          notes="AGENTS.md は公式に『AIエージェントのためのREADME』と説明されています。人向けのREADMEは読みやすいまま残し、"
                "AIにだけ必要な細かい手順を分けて書きます。")
hw = (CW - 0.4) / 2
for k, (lab, items, kind) in enumerate([("README.md：人が読む", ["何をするものか", "使い方", "問い合わせ先"], "plain"),
                                        ("AGENTS.md：AIが読む", ["ビルドとテストの手順", "コードの書き方の決まり", "触ってはいけない場所"], "good")]):
    x = MX + k * (hw + 0.4)
    panel(s, x, BY, hw, BH, lab, kind=kind, size=18)
    for i, t in enumerate(items):
        bx(s, x + 0.3, BY + 0.7 + i * 0.85, hw - 0.6, 0.68, t, "w" if k == 0 else "k", 16, align="left")
    s.text(x + 0.3, BY + 3.35, hw - 0.6, 0.5,
           "人向けの説明はそのまま" if k == 0 else "AIは会話の開始時に自動で読む（毎回同じ）",
           size=15, color="sub", name="T:rd")

# --- 15. 5項目 ---------------------------------------------------------------
s = frame("ハーネス ① AGENTS.md", "中身：AGENTS.md の推奨は5つの項目", tab=1,
          lead="公式サイトが勧める項目。ECU向け通信制御ソフトのリポジトリ（要求・設計・コード）で見る",
          band="要件分析・設計レビュー・不具合調査のどの作業でも、このファイルが毎回の前提になる",
          source=S_AGENTS + [("（推奨セクション）", None)],
          notes="公式サイトが勧める内容は、概要、ビルドとテストのコマンド、コード規約、テスト方法、セキュリティの5つです。")
lw = 6.2
for i, (k, v) in enumerate([("概要", "何のプロジェクトか"), ("ビルドとテスト", "動かし方のコマンド"),
                            ("コード規約", "書き方の決まり"), ("テスト方法", "完了の確かめ方"),
                            ("セキュリティ", "触れてはいけないもの")]):
    yy = BY + i * 0.8
    bx(s, MX, yy, 2.4, 0.66, f"{i + 1}  {k}", "n", 15, align="left")
    bx(s, MX + 2.55, yy, lw - 2.55, 0.66, v, "w", 15, align="left")
code(s, MX + lw + 0.35, BY, SW - MX - (MX + lw + 0.35), BH, "AGENTS.md の記載例",
     "# AGENTS.md\n## 概要\nECU向け通信制御ソフトの要求・設計・コード\n## ビルドとテスト\nmake all ／ make check（トレース検査）\n"
     "## 規約\n要求は「〜すること」で書く。曖昧語は禁止\n## テスト方法\n変更したら make check を必ず通す\n## セキュリティ\n暗号鍵と量産用データは読まない",
     size=13)

# --- 16. 近いものが優先 ----------------------------------------------------------
s = frame("ハーネス ① AGENTS.md", "置き場所：編集する場所に一番近いものが優先", tab=1,
          lead="フォルダごとに AGENTS.md を置ける。共通ルールは上の階層、個別ルールは下の階層に書く",
          band="チャットで明示した指示は、すべての AGENTS.md より優先される",
          source=S_AGENTS + [("（FAQ）", None)],
          notes="AGENTS.md はフォルダごとに置けます。公式FAQでは、編集するファイルに一番近い AGENTS.md が優先され、"
                "チャットでの明示的な指示はすべてに優先するとされています。")
lw = 7.0
panel(s, MX, BY, lw, BH, "フォルダ構成の例（設計レビュー）", kind="white")
rows = [(0, "ecu-sw/", "", "w"), (1, "AGENTS.md", "全体のルール", "g"), (1, "design/", "", "w"),
        (2, "AGENTS.md", "設計書のルール ← これが効く", "n"), (2, "sw_arch.md", "← 今ここをレビュー", "k"),
        (1, "src/", "", "w"), (2, "AGENTS.md", "コードのルール（MISRA C）", "g")]
for i, (lv, name, note, st) in enumerate(rows):
    yy = BY + 0.55 + i * 0.48
    bx(s, MX + 0.3 + lv * 0.6, yy, 2.1, 0.4, name, st, 13)
    if note:
        s.text(MX + 0.3 + lv * 0.6 + 2.2, yy - 0.02, 3.0, 0.44, note, size=13,
               color="primary" if st in ("n", "k") else "sub", bold=st in ("n", "k"), valign="middle",
               name="T:treenote")
rx = MX + lw + 0.35
panel(s, rx, BY, SW - MX - rx, BH, "効く順番", kind="good")
for i, (t, st) in enumerate([("① チャットでの指示", "n"), ("② 一番近い AGENTS.md", "k"), ("③ 上の階層の AGENTS.md", "g")]):
    bx(s, rx + 0.3, BY + 0.65 + i * 1.0, SW - MX - rx - 0.6, 0.78, t, st, 16)

# --- 17. Agent Skills = フォルダ -------------------------------------------------------
s = frame("ハーネス ② Agent Skills", "Agent Skills：作業手順と資材を1つのフォルダに", tab=1,
          lead="1スキル＝1フォルダ。必須は SKILL.md だけで、スクリプトや資料を一緒に置ける（例：SW要件分析）",
          band="繰り返す作業の手順・判断基準・完了条件をスキルにすると、誰が頼んでも結果が揃いやすい",
          source=S_SKILLS,
          notes="Agent Skills は Anthropic が開発し、オープンな標準として公開した形式です。1つのスキルは1つのフォルダで、"
                "必須なのは SKILL.md だけです。")
lw = 6.9
panel(s, MX, BY, lw, BH, "フォルダ構成", kind="white")
for i, (lv, name, desc, st) in enumerate([(0, "sw-requirements/", "スキル1つ＝フォルダ1つ", "w"),
                                          (1, "SKILL.md", "必須：名前・説明・手順", "n"),
                                          (1, "scripts/check_trace.py", "任意：トレース漏れを検査", "g"),
                                          (1, "references/曖昧語.md", "任意：必要なときだけ読む", "g"),
                                          (1, "assets/要求書式.xlsx", "任意：テンプレート", "g")]):
    yy = BY + 0.55 + i * 0.68
    bx(s, MX + 0.3 + lv * 0.5, yy, 2.9, 0.54, name, st, 14, align="left")
    s.text(MX + 3.9, yy, lw - 4.0, 0.54, desc, size=14, color="primary" if st == "n" else "ink",
           bold=st == "n", valign="middle", name="T:skdesc")
code(s, MX + lw + 0.35, BY, SW - MX - (MX + lw + 0.35), BH, "SKILL.md の記載例",
     "---\nname: sw-requirements\ndescription: システム要求からSW要求を書き\n 出す。「SW要求」「要件分析」を頼まれたら使う。\n---\n"
     "# SW要求の書き方\n1. assets/要求書式.xlsx の形式で書く\n2. references/曖昧語.md の語を使わない\n3. scripts/check_trace.py で漏れゼロを確認", size=13)

# --- 18. 3段階 ---------------------------------------------------------------
s = frame("ハーネス ② Agent Skills", "読み込み方：必要な分だけ3段階で窓に入れる", tab=1,
          lead="普段は名前と説明だけ。使うと決めたら本文、必要なときだけ資料やスクリプトを読む（例：設計レビュー）",
          band="スキルをたくさん入れても、使わない分は名前と説明の場所しか取らない",
          source=S_SKILLS + [("（Progressive disclosure）", None)],
          notes="仕様では、スキルは3段階で読み込まれます。普段は名前と説明の約100トークンだけ、使うと決めたら本文、"
                "さらに必要なときだけ参照ファイルやスクリプトを読みます。本文は5000トークン未満、500行以内が推奨です。"
                "もし全部を最初から読むと、窓が埋まり、大事な情報が埋もれます。")
gap = 0.35
cw4 = (CW - 3 * gap) / 4
wy, wh = BY + 0.6, 2.85
inner = wh - 0.45
heads = [("① 会話の開始時", "g"), ("② 使うと決めたとき", "g"), ("③ 必要になったとき", "g"), ("× 全部を最初から読んだら", "b")]
B_BASE = ("AGENTS.md・プロンプト", "w", 0.35)
B_DESC = ("スキルの名前と説明 × 20個\n約100トークン／個", "g", 0.5)
cols = [
    [B_BASE, (B_DESC[0], "k", 0.5)],
    [B_BASE, B_DESC, ("SKILL.md の本文\n（design-review）\n5000トークン未満", "k", 0.75)],
    [B_BASE, B_DESC, ("SKILL.md の本文", "g", 0.45), ("references/観点一覧.md\n必要な分だけ", "k", 0.55)],
    [B_BASE, ("全スキルの本文と資料を\n最初から読み込む", "b", inner - 0.35 - 0.15)],
]
caps = ["名前と説明を見比べて\n使うスキルを選ぶ準備",
        "「設計書をレビューして」\n→ design-review を選ぶ",
        "観点の詳細が必要\n→ 参照ファイルだけ開く",
        "大事な情報が埋もれ\n作業に使える場所も減る"]
for i, ((h, st), blocks, cap) in enumerate(zip(heads, cols, caps)):
    x = MX + i * (cw4 + gap)
    bx(s, x, BY, cw4, 0.48, h, st, 14)
    ctxwin(s, x, wy, cw4, wh, "コンテキストウィンドウ", kind="bad" if i == 3 else "white", size=12)
    yy = wy + 0.42
    for t, bst, bh_ in blocks:
        bx(s, x + 0.15, yy, cw4 - 0.3, bh_, t, bst, 12)
        yy += bh_ + 0.08
    rest = wy + wh - 0.1 - yy
    if rest >= 0.28:
        bx(s, x + 0.15, yy, cw4 - 0.3, rest, "空き（作業に使える）", "d", 12)
    s.text(x, wy + wh + 0.08, cw4, 0.55, cap, size=13, align="center",
           color="warn" if i == 3 else "ink", bold=i == 3, name="T:cap")
    if i < 2:
        arrow(s, x + cw4 + 0.04, wy + wh / 2, x + cw4 + gap - 0.04, wy + wh / 2)

# --- 19. description ------------------------------------------------------------
s = frame("ハーネス ② Agent Skills", "description：「何を」と「いつ」で選ばれる", tab=1,
          lead="AIはプロンプトと各スキルの説明（description）を見比べて、使うスキルを選ぶ",
          band="description は1024字以内。何をするかと、プロンプトで使われそうな言葉を入れる",
          source=S_SKILLS,
          notes="AIは普段、スキルの名前と説明だけを見て、どれを使うか決めます。だから description には、"
                "何をするかといつ使うかの両方を書きます。")
panel(s, MX, BY, CW, 1.9, "説明が曖昧なスキル")
flow(s, MX + 0.25, BY + 0.55, CW - 0.5, 1.1,
     [("description\n「要求を手伝う」", "g", 2.8), ("プロンプト\n「SW要求を書き出して」", "n", 2.6),
      ("AI\n使うべきか判断できない", "w", 2.6), ("× スキルが使われない", "b", 2.4)])
panel(s, MX, BY + 2.1, CW, 1.95, "「何を」と「いつ」が書いてあるスキル")
flow(s, MX + 0.25, BY + 2.65, CW - 0.5, 1.1,
     [("description\n「SW要求を書き出す。\n要件分析で使う」", "g", 2.8), ("プロンプト\n「SW要求を書き出して」", "n", 2.6),
      ("AI\nプロンプトと説明が一致", "w", 2.6), ("○ スキルが使われる", "n", 2.4)])

# --- 20. 注意点 ---------------------------------------------------------------
s = frame("ハーネス 注意点", "注意：秘密は書かず、外部のスキルは中身を確認", tab=1,
          lead="AGENTS.md とスキルはチームで共有され、AIが毎回読む。書く内容と入れるものを選ぶ",
          band="インターネットで見つけたスキルは、スクリプトまで読んでから入れる",
          source=S_SKILLS + S_SBP,
          notes="AGENTS.md やスキルはチームで共有されるファイルです。パスワードや個人情報は書きません。")
cw3 = (CW - 0.5) / 3
for i, (lab, kind, items, st) in enumerate([
        ("○ 書いてよいもの", "good", ["作業の手順・コマンド", "書き方の決まり", "注意すべき場所"], "w"),
        ("× 書いてはいけないもの", "bad", ["パスワード・APIキー", "顧客の個人情報", "社外秘の数値"], "b"),
        ("× 確認せずに入れないもの", "bad", ["外部のスキル", "（スクリプトを\n含むことがある）"], "b")]):
    x = MX + i * (cw3 + 0.25)
    panel(s, x, BY, cw3, BH, lab, kind=kind, size=17)
    for j, t in enumerate(items):
        bx(s, x + 0.25, BY + 0.7 + j * 1.0, cw3 - 0.5, 0.8, t, "w" if st == "w" or j == 1 and i == 2 else st, 16)

# --- 21. effort ---------------------------------------------------------------
s = frame("effort", "effort：AIがどれだけ考えて手を動かすか", tab=2,
          lead="上げるほど丁寧で深く、下げるほど速くトークンが少ない。Claude では5段階から選ぶ",
          band="他社のAIにも似た設定がある（例：OpenAI の reasoning effort）",
          source=S_EFFORT,
          notes="effort は、AIがどれだけトークンを使って考え、手を動かすかの設定です。Claude では low から max まで5段階で、"
                "多くのモデルの既定は high、一部のモデルは medium が既定です。下の図は、同じプロンプトでの手数の違いのイメージです。")
sw5 = (CW - 0.4) / 5
for i, (l, st) in enumerate([("low", "g"), ("medium", "g"), ("high", "n"), ("xhigh", "g"), ("max", "g")]):
    bx(s, MX + i * (sw5 + 0.1), BY + 0.42, sw5, 0.6, l, st, 18)
s.text(MX + 2 * (sw5 + 0.1), BY - 0.02, sw5, 0.42, "既定（一部は medium）", size=13, bold=True,
       color="primary", align="center", name="T:default")
s.text(MX, BY + 0.02, 3.0, 0.38, "← 速い・トークンが少ない", size=13, color="sub", name="T:l")
s.text(SW - MX - 3.2, BY + 0.02, 3.2, 0.38, "丁寧・時間とトークン増 →", size=13, color="sub", align="right",
       name="T:r")
py = BY + 1.22
panel(s, MX, py, CW, BB - py, "同じプロンプト「CANタイムアウトの原因を調べて」での手数のイメージ", size=15)
cw_, cg = 1.02, 0.12
cx0 = MX + 1.55
for r, (lv, chain, res, rst) in enumerate([
        ("low", ["ログを読む", "答える"], "速い\n根拠が薄いこともある", "w"),
        ("high", ["ログを読む", "仮説を\n立てる", "コードを\n確認", "別の仮説", "ログで\n検証", "答える"],
         "時間はかかる\n根拠つきで答える", "k")]):
    yy = py + 0.5 + r * 0.95
    bx(s, MX + 0.25, yy, 1.1, 0.75, lv, "n", 16)
    for j, t in enumerate(chain):
        x = cx0 + j * (cw_ + cg)
        bx(s, x, yy + 0.05, cw_, 0.65, t, "g", 12)
        if j < len(chain) - 1:
            s.line(x + cw_, yy + 0.375, x + cw_ + cg, yy + 0.375, color="primary", width=1.25)
    ex = cx0 + 6 * (cw_ + cg) + 0.1
    arrow(s, cx0 + len(chain) * (cw_ + cg) - cg + 0.05, yy + 0.375, ex - 0.05, yy + 0.375)
    bx(s, ex, yy, SW - MX - 0.25 - ex, 0.75, res, rst, 13)
s.text(MX + 0.25, BB - 0.42, CW - 0.5, 0.34,
       "※ 手数は説明のためのイメージ。上げるほど考える量と、道具（ファイルを開く・検索など）を使う回数が増える",
       size=12, color="sub", name="T:img")

# --- 22. 難しさで選ぶ -----------------------------------------------------------
s = frame("effort", "選び方：作業の難しさに合わせて決める", tab=2,
          lead="公式ドキュメントのレベル別の用途と、3つの仕事に当てはめた例（例は目安）",
          band="まず既定のまま使い、質が足りなければ上げ、遅ければ下げる",
          source=S_EFFORT + [("（レベル別の推奨用途）", None)],
          notes="公式ドキュメントのレベル別の用途と、3つの仕事に当てはめた例です。右の列は目安です。")
grid(s, MX, BY, CW, BH, ["レベル", "公式が勧める用途", "3つの仕事での例"],
     [["low", "簡単な作業・速さ重視", "用語の英訳・表記ゆれの統一"],
      ["medium", "速さ・費用・質のバランス", "ログから該当箇所を抽出"],
      ["high", "複雑な推論・難しいコーディング", "SW要件分析・設計レビュー"],
      ["xhigh", "30分を超える長い自律作業", "設計書一式の整合を確認させる"],
      ["max", "最も深い推論が必要なとき", "再現しにくいタイミング不具合"]],
     [1.6, 4.8, 4.8], styles=["n", "g", "w"], size=15, hsize=16)

# --- 23. フローチャート -----------------------------------------------------------
s = frame("使い分け", "使い分け：迷ったら「どこに書くか」で決める", tab=3,
          lead="今回だけの話か、いつも守るルールか、特定の作業の手順かで振り分ける",
          band="質や速さに不満があるときは、書く場所ではなく effort を見直す",
          source=S_ALL,
          notes="迷ったときはこの順で考えます。今回だけの話ならプロンプト、いつも守るルールなら AGENTS.md、"
                "特定の作業の手順なら Agent Skills。質や速さの問題は effort で調整します。")
qx, qw, ax, aw = MX, 3.4, MX + 5.0, 3.6
for i, (q, a, st) in enumerate([("今回だけの話？", "プロンプト\n目的・完了条件・ガードレール", "n"),
                                ("いつも守るルール？", "AGENTS.md\n規約・手順・注意点", "n")]):
    yy = BY + i * 1.55
    bx(s, qx, yy, qw, 1.0, q, "w", 18)
    arrow(s, qx + qw + 0.05, yy + 0.5, ax - 0.05, yy + 0.5)
    s.text(qx + qw + 0.2, yy + 0.05, 1.2, 0.4, "はい", size=14, color="sub", name="T:yes")
    bx(s, ax, yy, aw, 1.0, a, st, 15)
    arrow(s, qx + qw / 2, yy + 1.02, qx + qw / 2, yy + 1.53)
    s.text(qx + qw / 2 + 0.1, yy + 1.07, 1.2, 0.4, "いいえ", size=14, color="sub", name="T:no")
yy = BY + 3.1
bx(s, qx, yy, qw, 0.9, "特定の作業の手順", "w", 18)
arrow(s, qx + qw + 0.05, yy + 0.45, ax - 0.05, yy + 0.45)
bx(s, ax, yy, aw, 0.9, "Agent Skills\n手順・判断基準・資材", "n", 15)
rx = ax + aw + 0.4
panel(s, rx, BY, SW - MX - rx, BH, "どれにも共通", kind="plain")
s.text(rx + 0.25, BY + 0.6, SW - MX - rx - 0.5, 1.0, "質が足りない\n時間がかかりすぎる", size=16, bold=True,
       name="T:effq")
arrow(s, rx + (SW - MX - rx) / 2, BY + 1.75, rx + (SW - MX - rx) / 2, BY + 2.35)
bx(s, rx + 0.25, BY + 2.45, SW - MX - rx - 0.5, 1.0, "effort を\n上げ下げする", "k", 16)

# --- 24〜26. ユースケース工程 ----------------------------------------------------
def _out(t, sub):
    return [[(t, {"bold": True, "color": "primary", "size": 15})], [(sub, {})]]


usecase("SW要件分析", "ユースケース：システム要求からのSW要求作成",
        "ここまでの考え方を使った実例：システム要求から、SW要求とトレーサビリティを作成する",
        "AIが作り、機械が検査し、人が判断する。人の指摘はスキルの観点に足して育てる",
        "システム要求仕様書（対象の章）\n上位要求ID一覧・既存のSW要求書", "sw-requirements",
        ("抽出観点", "機能・性能・異常系・インタフェース・制約"),
        ("作業手順・出力形式", "ID採番規則・曖昧語リスト・要求書式.xlsx"),
        [("AI", "SW要求案を\n作成", "システム要求ごと\nに要求を書き出す"),
         ("機械処理", "曖昧語・ID・\n紐づけを検査", "check_trace.py\nで漏れを検出"),
         ("ユーザー", "要求案を\nレビュー", "解釈と粒度の\n妥当性を確認"),
         ("AI", "指摘を反映", "仕様にない値は\n「要確認」に残す"),
         ("機械処理", "書式へ出力\nして再検査", "要求書式へ反映\n漏れゼロを確認"),
         ("ユーザー", "要確認を解消\nして確定", "上位設計者に\n確認して承認")],
        [(3, 1, "検査NG・指摘あり：②③ → ① へ戻る")],
        _out("SW要求仕様書", "＋ 上位要求との対応表"),
        source=SRC_UC, notes="SW要件分析の工程の一例です。AIが案を作り、スクリプトで機械的に検査し、人が解釈と粒度を判断します。"
        "人が指摘した内容は、スキルの抽出観点や曖昧語リストに足していきます。")

usecase("設計レビュー", "ユースケース：SW設計書のレビュー",
        "設計書は書き換えず、観点ごとに確認して指摘表を作る。誤指摘の除外と重要度は人が決める",
        "誤指摘の傾向や足りない観点は、スキルのレビュー観点に足して次回に効かせる",
        "SWアーキ設計書・詳細設計書\nSW要求仕様書・設計規約", "design-review",
        ("レビュー観点", "要求との整合・状態遷移・異常処理・RAM/周期"),
        ("作業手順・出力形式", "見る順番・指摘の書式（箇所・重要度）"),
        [("AI", "観点ごとに\n設計書を確認", "設計書は\n書き換えない"),
         ("機械処理", "要求IDとの\n対応を照合", "設計に出てこない\n要求を一覧にする"),
         ("AI", "指摘案を\n作成", "箇所・根拠・\n重要度をつける"),
         ("ユーザー", "指摘を\nレビュー", "誤指摘を除き\n重要度を確定"),
         ("機械処理", "指摘表を出力", "全観点の\n確認済みを検査"),
         ("ユーザー", "設計者へ\n展開", "指摘の意図を\n補足して渡す")],
        [(4, 3, "誤指摘・抜け：④ → ③ へ戻る")],
        _out("レビュー指摘表", "＋ 観点ごとの確認結果"),
        source=SRC_UC, notes="設計レビューの工程の一例です。ガードレールとして設計書は書き換えず、指摘として報告させます。"
        "人が誤指摘を除いて重要度を決め、誤指摘の傾向はスキルの観点に反映します。")

usecase("不具合調査", "ユースケース：CANタイムアウト不具合の原因調査",
        "ログの絞り込みは機械、原因候補はAI、実機での確認は人。AIは実機に書き込まず手順の提案で止まる",
        "再現しなかった候補と理由も報告に残し、ログ解析の手順をスキルに足していく",
        "不具合票（現象・発生条件）\nCANログ・ソースコード・設計書", "bug-investigation",
        ("調査観点", "送信周期・バス負荷・エラーカウンタ"),
        ("作業手順・出力形式", "ログの読み方・候補の書式・実機は提案まで"),
        [("機械処理", "ログから\n該当区間を抽出", "タイムアウト前後\nを切り出す"),
         ("AI", "原因候補を\n挙げる", "根拠のログ行と\nコード箇所つき"),
         ("ユーザー", "候補を\n絞り込む", "実機の経験で\n優先順位をつける"),
         ("AI", "再現手順を\n提案", "実機には\n書き込まない"),
         ("ユーザー", "実機で\n再現を確認", "手順どおりに\n再現するか見る"),
         ("AI", "調査報告を\nまとめる", "原因・根拠・\n再現手順を整理")],
        [(5, 2, "再現しない：⑤ → ② へ戻る")],
        _out("調査報告", "原因・根拠・再現手順"),
        source=SRC_UC, notes="不具合調査の工程の一例です。ログの切り出しは機械処理、原因候補の洗い出しはAI、実機での確認は人が行います。"
        "ガードレールとして、AIは実機に書き込まず、手順を提案して止まります。")

# --- 27. 3つの仕事を通しで ---------------------------------------------------------
s = frame("ユースケース", "ユースケース：3つの仕事で置き場所を通しで見る", tab=3,
          lead="前の3枚を置き場所ごとにまとめると、毎回変わる部分と変わらない部分に分かれる（例は目安）",
          band="毎回変わる部分はプロンプト、変わらない部分はハーネスに置く",
          source=S_ALL,
          notes="3つの仕事それぞれで、4つの置き場所に何を書くかの例です。")
grid(s, MX, BY, CW, BH, ["", "SW要件分析", "設計レビュー", "不具合調査"],
     [["プロンプト", "今回の変更範囲の要求を", "この設計書を性能の観点で", "CANタイムアウトの原因を"],
      ["AGENTS.md", "要求の書き方・ID体系", "層構成・設計の制約", "ログの場所・読み方"],
      ["Agent Skills", "曖昧語とトレースの検査", "レビュー観点と指摘の書式", "ログ解析の手順"],
      ["effort", "high", "high", "high"]],
     [2.2, 3.3, 3.3, 3.3], styles=["n", "w", "w", "w"], size=15, hsize=17)

# --- 28. 改善サイクル ---------------------------------------------------------------
s = frame("育て方", "育て方：短く書き、使って、直す", tab=3,
          lead="最初から完璧を目指さない。最小限を書き、AIが迷った箇所だけ足す",
          band="ハーネスは一度で完成させず、実際の仕事で使いながら育てる",
          source=S_SBP,
          notes="ハーネスは一度で完成させるものではありません。最小限を書いて、実際に使い、AIがどこで迷ったかを見て、足りない所だけ足します。")
panel(s, MX, BY, CW, 1.6, "最初に全部書こうとする")
flow(s, MX + 0.25, BY + 0.5, CW - 0.5, 0.9,
     [("長い AGENTS.md を\n一度に書く", "g", 2.6), ("AIが知っている事まで\n説明している", "w", 2.6),
      ("大事な指示が埋もれる", "w", 2.4), ("× 効いているか分からない", "b", 2.6)])
panel(s, MX, BY + 1.8, CW, 2.25, "最小限から育てる")
flow(s, MX + 0.25, BY + 2.35, CW - 0.5, 1.05,
     [("① 書く\n最小限だけ", "g", 2), ("② 試す\n実際の仕事で使う", "w", 2), ("③ 観察する\nどこで迷ったか", "w", 2),
      ("④ 直す\n足りない所だけ足す", "n", 2)])
s.text(MX + 0.25, BY + 3.5, CW - 0.5, 0.45, "↺ ④のあと①へ戻る", size=15, bold=True, color="primary",
       align="center", name="T:loop")

# --- 29. ワークシート ---------------------------------------------------------------
s = frame("自分の仕事へ", "実践：自分の仕事に当てはめる3ステップ", tab=3,
          lead="印刷して書き込む。書いたら今週中に1つ試す",
          band="まずは1つだけ、AGENTS.md かスキルを書いて実際の仕事で試す",
          source="記入用ワークシート",
          notes="最後に、自分の仕事に当てはめてみましょう。毎回説明していることを書き出し、置き場所を決め、1つだけ試します。")
cw3 = (CW - 0.5) / 3
for i, (h, q) in enumerate([("① 洗い出す", "AIに毎回説明していることは？"), ("② 置き場所を決める", "今回だけ／毎回／特定の作業"),
                            ("③ 1つ試す", "まずどれを書く？いつ試す？")]):
    x = MX + i * (cw3 + 0.25)
    panel(s, x, BY, cw3, BH, kind="white")
    bx(s, x, BY, cw3, 0.65, h, "n", 18)
    s.text(x + 0.25, BY + 0.8, cw3 - 0.5, 0.45, q, size=15, color="sub", name="T:wsq")
    for k in range(5):
        yy = BY + 1.65 + k * 0.48
        s.line(x + 0.3, yy, x + cw3 - 0.3, yy, color="rule", width=1.25)

# --- 30. まとめ ------------------------------------------------------------------
s = frame("まとめ", "まとめ：3つのつまみを仕事に合わせて調整する",
          lead="期待どおりでないときは、目的・前提・手順・深さのどれが足りないかを考える",
          band="今日から：次のプロンプトで3つの欄を埋め、同じ説明を3回したらファイルに移す",
          source=S_ALL,
          notes="まとめです。プロンプトは3つの欄、毎回の前提は AGENTS.md、作業の手順は Agent Skills、考える深さは effort。")
for i, (k, v, w_) in enumerate([("プロンプト", "目的・完了条件・ガードレールを揃える", "チャット"),
                                ("AGENTS.md", "全作業に共通する前提を書く。近いものが優先", "フォルダの一番上"),
                                ("Agent Skills", "特定の作業の手順をフォルダに。説明が選ばれる鍵", "スキルのフォルダ"),
                                ("effort", "作業の難しさで選ぶ。まずは既定から", "ツールの設定"),
                                ("育て方", "短く書き、使って、直す", "")]):
    yy = BY + i * 0.8
    bx(s, MX, yy, 2.6, 0.66, k, "n", 16)
    bx(s, MX + 2.75, yy, 6.6, 0.66, v, "w", 16, align="left")
    if w_:
        bx(s, MX + 9.5, yy, CW - 9.5, 0.66, w_, "g", 15)

# --- 31. 付録1 AGENTS.md ひな形 ------------------------------------------------------------
s = frame("付録1", "付録1：コピーして使える AGENTS.md のひな形",
          lead="フォルダの一番上に置き、（ ）の中を自分の仕事に合わせて書き換える",
          band="AGENTS.md には、AIが知らないこの仕事の決まりだけを書く", source=S_AGENTS)
code(s, MX, BY, 7.4, BH, "AGENTS.md",
     "## 概要\n（このフォルダは何のためのものか）\n## ビルドとテスト\n（動かし方・確かめ方のコマンド）\n"
     "## 決まりごと\n（書き方・用語・文体のルール）\n## 注意\n（触ってはいけないファイル・データ）", size=15)
panel(s, MX + 7.75, BY, CW - 7.75, BH, "書くときのポイント", kind="good")
for j, t in enumerate(["必須の項目はなく、見出しは自由", "AIが既に知っている事は書かない", "秘密情報は書かない",
                       "迷ったら公式の推奨5項目から"]):
    bx(s, MX + 8.0, BY + 0.6 + j * 0.84, CW - 8.25, 0.68, t, "w", 15, align="left")

# --- 32. 付録2 SKILL.md ひな形 ------------------------------------------------------------
s = frame("付録2", "付録2：コピーして使える SKILL.md のひな形",
          lead="スキル名と同じ名前のフォルダを作り、その中に SKILL.md として置く",
          band="description に「何を」と「いつ使うか」を書くと、AIが自分で呼び出す", source=S_SKILLS)
code(s, MX, BY, 7.4, BH, "SKILL.md",
     "---\nname: sw-requirements\ndescription: システム要求からSW要求を書き出す。\n 「SW要求」「要件分析」を頼まれたときに使う。\n---\n"
     "# SW要求の書き方\n1. assets/要求書式.xlsx の形式で、IDは SWR-xxx\n2. references/曖昧語.md の語を使わない\n"
     "3. 完了条件: scripts/check_trace.py で漏れゼロ\n4. 仕様にない値は補わず「要確認」にする", size=14)
panel(s, MX + 7.75, BY, CW - 7.75, BH, "仕様の決まり", kind="good")
for j, t in enumerate(["name：64字以内\n英小文字・数字・ハイフン", "name はフォルダ名と同じ", "description：1024字以内\n何を＋いつ使うか",
                       "本文：500行以内を推奨"]):
    bx(s, MX + 8.0, BY + 0.55 + j * 0.86, CW - 8.25, 0.76, t, "w", 14, align="left")


finish(OUT)
