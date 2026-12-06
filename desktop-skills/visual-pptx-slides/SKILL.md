---
name: visual-pptx-slides
description: 図解が主役のスライドを .pptx で作る（アップロード版）。仕組みを物の図で描き、各スライドの下に要点の帯を置く。構成案の承認→生成→画像で自己検査する。「スライドを作って」「図解でパワポに」「いつもの紺のスライドで」で使う。既存 pptx の編集や社内テンプレート準拠には使わない。
---

# visual-pptx-slides

タイトルを読めば結論が、図を見れば仕組みが、下の帯を読めば要点が分かるスライドを作る。見た目は紺の説明資料（theme: navy）の1種類。

## デスクトップ版について

これは claude.ai（Web・デスクトップアプリ）と Microsoft 365 Copilot のサンドボックスで動かすための版。CLI 版（Claude Code など）との違いは4点。

1. **ユーザーの PC には触れない。** 素材はチャットに添付されたファイルから読み、成果物はダウンロードできるファイルとして渡す。
2. **画像化は LibreOffice だけ。** PowerPoint は無い。和文フォントの有無を `scripts/check_fonts.py` で先に調べ、結果で目視の範囲を変える（手順4）。和文フォントが1つも無い環境（M365 Copilot で実際にあった）では、同梱の Noto Sans JP を入れて substitute にする。
3. **通信と追加インストールは無いものとする。** M365 は実行時に通信できず pip も使えない。python-pptx・Pillow・LibreOffice は両方の環境に入っている前提で、無ければ止まる。
4. **会話をまたいで作業フォルダは残らない。** 続きをやるときは、前回渡した outline.md と build_deck.py を添付してもらう。

既存 pptx の編集・社内テンプレートへの流し込みはこのスキルの範囲外。M365 なら PowerPoint の中の Copilot、claude.ai なら組み込みの pptx スキルに任せる。

## 必ず守る原則（どの出力先でも）

1. **全体図＋現在地**：仕組みの説明は、最初に全体図を1枚決め（型J）、以降はその一部を拡大して右上に現在地を出す。
2. **物は物として描く**：書類・人・札・✓/×・ランプ・メーター・矢羽根で描く。表やコードの抜粋だけで説明しない。
3. **文字は図中のラベルだけ**：説明はノートへ。
4. **結論帯**：表紙以外の全スライドの下に、薄緑の帯でポイントを1文書く（`frame(band=...)`）。
5. **色**：担当の3色は担当だけ、グループ色は分類だけ、失敗は赤茶、他は紺。落ち着いたトーンに揃える。

詳しくは `references/design-principles.md`。失敗しやすいのは、構成を決めずに描いて文字だらけになること、図のつもりで表やコードを並べること、生成物を見ずに渡すこと。だから構成案は承認を取ってから描き、描いたら必ず検証ループを回す。

部品：枠は `scripts/navy_parts.py`、図は `scripts/diagram_core.py`（同じ図を PPTX と SVG に出せる）。実行環境ごとの違い（コードを実行できない環境、Claude のスライドに貼る場合）は `references/environments.md`。

## ワークフロー

```
1. 確認 ──▶ 2. 構成案 ──▶ [ユーザー承認] ──▶ 3. 生成 ──▶ 4. 検証ループ ──▶ 5. 納品
 (不足だけ質問)  outline.md                    build_deck.py   最大3周
```

停止してユーザーに聞くのは手順1（不足があるとき）と手順2の承認の2か所。手順4だけがループ。

```
# 手順4（最後に納品するのは必ず検査済みの deck.pptx）
for 周回 in 1..3:
    python <SKILL_DIR>/scripts/check_deck.py out/deck.pptx --json check.json
        終了コード 2 → 検査不能。build_deck.py を直さず、原因（依存・theme）を解消して同じ周をやり直す
    python <SKILL_DIR>/scripts/render.py out/deck.pptx --out render --sheet
        終了コード 0 → 目視レビューで不合格を列挙 / 1・2 → 「見た目未確認」
    log.md に「周回・sha256・ERROR/WARN 件数・目視の結果・直した箇所」を追記
    if ERROR 0 件 かつ 目視の不合格 0 件: break
    if 周回 == 3: break（直さずに止め、残りは未解決として報告）
    if 前の周と同じ指摘: 言葉を短くする → 領域を分け直す → 図の型を替える、の順に方針を変える
    指摘のあったスライドのブロックだけ直して python build_deck.py
```

## 作業ディレクトリ

サンドボックスの書き込める場所（カレントディレクトリ。`/mnt/user-data/outputs/` があればその下でもよい。ChatGPT ではカレントディレクトリが書ける）に作る。**このスキルのフォルダの中には作らない**（読み取り専用のことがある）。見本（`assets/examples/`）もカレントディレクトリに `out/` を作る。

```
slides-work/<deck名>/
├── outline.md      # 構成案（承認されたら先頭に「承認済み」）
├── build_deck.py   # outline の「### n.」とブロックが 1 対 1
├── out/deck.pptx   # 成果物（SVG も出すなら out/svg/）
├── render/         # slide-NN.png と sheet.png
├── check.json      # check_deck.py の結果
└── log.md          # 検証ループの記録
```

再開時：ユーザーが前回の outline.md・build_deck.py を添付していれば作業フォルダに置き直す。添付が無ければ手順1から。置き直したら、outline.md に「承認済み」が無ければ手順1〜2、build_deck.py が outline.md より古ければ手順3、deck.pptx が build_deck.py より古ければ再生成、それ以外は手順4（log.md の周回を引き継ぐ）。

## 準備

- `<SKILL_DIR>` はこの SKILL.md のあるディレクトリ。サンドボックスでの置き場所は環境ごとに違うので、最初に探して環境変数 `SLIDE_SKILL_DIR` に入れる。以降のコマンドと build_deck.py はこれを使う。

  ```
  export SLIDE_SKILL_DIR="$(dirname "$(dirname "$(find / -name navy_parts.py -path '*scripts*' 2>/dev/null | head -1)")")"
  ```

  空なら止まり、スキルのファイルが読めないことをユーザーに伝える。
- `python -c "import pptx"` が失敗したら止まってユーザーに伝える（M365 は追加インストールできない。claude.ai で通信が許されていれば `pip install python-pptx` を1回だけ試す）。
- `python $SLIDE_SKILL_DIR/scripts/check_fonts.py --json fonts.json` を1回流し、1行目（exact / substitute / none）を log.md の先頭に書く。手順4の目視の範囲がこれで決まる。
- PNG 化には LibreOffice が要る。無ければ「見た目未確認・機械検査のみ合格」として渡す。

## 手順

### 1. 確認する

足りないものだけを1回でまとめて質問する。

| 項目 | 無いときの既定 |
|---|---|
| 目的（聞き手に何をしてほしいか） | 質問する |
| 聞き手と前提知識 | 質問する |
| 形式（発表 N 分 / 配布）と枚数 | 配布・10〜15枚 |
| 素材（資料・数値・画像） | 質問する |
| 通しで使う例（聞き手自身の作業や、1つの小さな具体例） | 質問する |
| 出力先（PowerPoint / Claude のスライド・HTML に SVG で貼る） | PowerPoint |

数字・日付・固有名詞は素材にあるものだけを使う。推測で埋めない。

### 2. 構成案を作り、承認を取る

1. `references/design-principles.md` を読み、続けて `references/navy-style.md` の「図解の考え方」「図の型の早見表」を読む。
2. `design-principles.md` の「デッキの流れ」を当てる。仕組みの説明なら3枚目までに型J（全体像）。
3. 各スライドの図の型を決める。表（型H）やコード（型I）より先に、物の図（型 J〜R。`references/diagram-api.md`）を検討する。型に無い図は基本要素（path など）で描く。仕組みの説明では、型に寄せる前に `references/mechanism-figures.md` の発想の手順で「その仕組みに合う形」を考える（早見表は手がかりで、決まりではない）。
4. `assets/templates/outline_navy.md` をコピーして埋める。**各スライドに「タイトル」「図の型と置く物」「結論帯の1文」を必ず書く。**
5. ユーザーに「タイトル読み」と「番号・図の型・タイトル・結論帯」の一覧を見せ、承認を求めて止まる。承認されたら outline.md の先頭に「承認済み」と書く。

ユーザーがその場にいない（定期実行など）ときは、置いた前提を outline.md の先頭に書いて手順3へ進む。

### 3. 生成する

1. `references/navy-style.md` の「図の型と書き方」と `references/diagram-api.md` を読む。迷ったら完成例を見る：`assets/examples/navy_diagram_deck.py`（型 J〜R・コード抜粋）、`assets/examples/navy_genai_deck.py`（型 A〜I）、`assets/examples/navy_mechanism_deck.py`（型に無い図を基本要素で組んだ例）。
2. `assets/templates/build_deck_navy.py` を作業ディレクトリにコピーし、`SKILL_DIR` を埋める。
3. スライドごとに `s = frame(章, タイトル, band=結論帯, notes=話す内容)` → `c = Canvas("navy")` に図を描く → `c.to_pptx(s)`。図を大きく使いたいスライドは lead を省き、本文を y=1.6 から使う。
4. Claude のスライドや HTML にも出すなら、同じ Canvas から `c.to_svg(view=…)` で SVG を書き出す（`references/environments.md`）。
5. `python build_deck.py` で `out/deck.pptx` を作る。例外が出たらそのブロックを直して再実行。

### 4. 検証ループを回す

- ERROR は必ず直す。WARN は直すか理由を log.md に書く。DENSE と ORPHAN は許容してよい。**NO_BAND は直す**（帯を書く）。
- 目視の範囲はフォントの状態で変わる。
  - `exact`：すべて見る。
  - `substitute`：文字のはみ出し・折り返しは画像で判定しない（文字幅が PowerPoint とずれる）。はみ出しは check_deck.py の結果を正とし、画像では配置・重なり・色・図の形を見る。
  - `none`：画像の和文は豆腐（□）になる。文字に関する目視は行わず、配置と色だけ見る。報告で「文字の見た目は未確認」と書く。
- 目視は `references/visual-checklist.md` の A・V（見た目）と C（中身）、`navy-style.md` の「検査の観点」を当てる。`render/sheet.png` で全体を見たあと、**全スライドの PNG を1枚ずつ開く**。
- 別の作業者に見た目を頼めるときは、`render/` の PNG と visual-checklist.md を渡し、不合格を `s5-V3: …` の形で列挙してもらう（直させない。迷ったら「判断保留」＝不合格扱い）。頼めないときは、他人のデッキをレビューする立場で自分で行う。
- 直すのは指摘のあったスライドだけ。

### 5. 納品する

- `out/deck.pptx` の sha256 が check.json（と render/render.json）と一致することを確かめてから渡す。全体を見せたいときは `render/sheet.png` も添える。
- ダウンロードできる形で渡すのは deck.pptx（と sheet.png）。あわせて outline.md と build_deck.py も渡し、「続きを直すときはこの2つを添付してください」と1行添える。サンドボックスは会話が終わると消える。
- 報告は短く：枚数と構成、検査の結果（成功 / 機械検査のみ合格 / 未解決あり）、未確認事項、例として置いた箇所。
- 描画方法（render.json の `method`）とフォントの状態（fonts.json の `status`）を1行添える。substitute・none のときは「PowerPoint で開くと文字幅が変わりうる。はみ出しは機械検査で確認済み」と書く。

## 終了条件

- 成功：ERROR 0 件、目視の不合格 0 件、納品物の sha256 が検査結果と一致。
- 機械検査のみ合格：ERROR 0 件だが目視できなかった。
- 検査不能：check_deck.py が終了コード 2。原因を解消できなければ止まって伝える。
- 上限は3周。同じ指摘が2周続いたら方針を変える。
- 止まって確認する：素材が無いとき、承認前、python-pptx が無いとき、スキルのフォルダが見つからないとき、求められた図が部品で組んでも1枚に収まらないとき。

## 参照ファイル

| ファイル | 読むタイミング |
|---|---|
| `references/design-principles.md` | 手順2の最初に毎回。目視で迷ったときも |
| `references/navy-style.md` | 手順2・3・4（図解の考え方・図の型・色・検査の観点） |
| `references/diagram-api.md` | 手順3で図を描くとき（基本要素・部品・型 J〜R） |
| `references/mechanism-figures.md` | 手順2・3で、型に無い仕組みを図にするとき（発想の手順と早見表 M1〜M13） |
| `references/visual-checklist.md` | 手順4の毎周 |
| `references/environments.md` | claude.ai と M365 の違い、SVG で貼るとき |
| `assets/templates/outline_navy.md` ・ `build_deck_navy.py` | 手順2・3でコピーして使う |
| `assets/examples/navy_diagram_deck.py` | 型 J〜R・コード抜粋の完成例（PPTX と SVG を両方出す。例は架空） |
| `assets/examples/navy_genai_deck.py` | 型 A〜I の完成例（生成AI活用の説明。表紙込み32枚） |
| `assets/examples/navy_mechanism_deck.py` | 仕組みごとに図の形を考えた完成例（Transformer のしくみ。表紙込み19枚） |
| `assets/themes/navy.json` | 配色・フォントを確かめる・変えるとき |

## スクリプト

依存：`python-pptx`（必須。lxml を含む）、`Pillow`（render.py の `--sheet` のときだけ）、`PyMuPDF`（LibreOffice 経路で pdftoppm が無いときだけ）。python-pptx・Pillow が無ければ導入方法を出して終了コード 2。PyMuPDF が無いときはその変換手段を使えないものとして扱い、他に手段が無ければ終了コード 2。

```
python <SKILL_DIR>/scripts/check_fonts.py [--theme <theme.json>] [--json fonts.json]
python <SKILL_DIR>/scripts/ja_font.py [--text 文字列] [--json out.json]   # check_fonts.py と render.py が呼ぶ。単体で使うことは少ない
python <SKILL_DIR>/scripts/check_deck.py out/deck.pptx [--json check.json]
python <SKILL_DIR>/scripts/render.py out/deck.pptx --out render [--dpi 80] [--sheet]
python <SKILL_DIR>/assets/examples/navy_diagram_deck.py   # 見本の生成（改修時の回帰確認にも使う。作業フォルダで実行）
```

check_fonts.py：theme のフォントがこの環境で描けるかを調べる（0 = exact、1 = substitute、2 = none。fontconfig が無いときも 2）。和文フォントが1つも無ければ、先に ja_font.py が同梱の Noto Sans JP（`assets/fonts/`。JIS 第1・第2水準に絞った版、SIL OFL 1.1 は `assets/fonts/NotoSansJP-OFL.txt`、収録字は `NotoSansJP-Regular-subset.chars.txt`）を `~/.local/share/fonts/` に入れる。M365 が .ttf を受け付けないので base64 のテキスト（`NotoSansJP-Regular-subset.ttf.b64.txt`）で持つ。ja_font.py：0 = 和文フォントあり、1 = 同梱フォントに無い字がある、2 = 和文フォントなし。check_deck.py：はみ出し・スライド外・小さすぎる文字・タイトル2行・泣き別れ・重なり・文字過多・theme 外の色・結論帯の有無を判定する（0 = ERROR なし、1 = ERROR あり、2 = 検査不能）。render.py：スライドごとの PNG と一覧、方式と sha256 を記録した render.json を作る。和文フォントが用意できなければ render.json の font_substitution が `no-ja-font` になり WARN を出す。描いた画像は文字の入った図形ごとに画素を数え、半分以上で文字が描かれていなければ終了コード 3（NO_TEXT。画像で文字を目視せず「画像の文字は描けず未確認」と報告する）、一部だけなら WARN の TEXT_FAINT（その図形を画像で確かめる）（0 = 成功、1 = 入力の pptx が無い・変換手段はあったがすべて失敗、2 = 変換手段なし・`--sheet` で Pillow なし・引数の誤り）。

`navy_parts.py` は枠（`setup` `cover` `frame` `finish` と型 A〜I の部品）、`diagram_core.py` は図（`Canvas` に描いて `to_pptx(slide)` / `to_svg()`）。`slidekit.py` は両者の土台（python-pptx の薄い包み・theme の読み込み・図形の命名）で、`frame()` の戻り値はその Slide。数値のグラフ（`bar_ranking` `column_compare` `gantt` `matrix`）だけはここの関数を直接呼ぶ（引数は各関数の docstring）。どれも build_deck から import して使い、直接は実行しない。
