---
name: drawio-diagram
description: 図の種類を問わず、人が後から直せる draw.io 形式（.drawio）で図を作る（アップロード版）。構成図・概念図も自由な配置で描け、確認用の画像も付ける。「draw.io で図を作って」「構成図を作って」「シーケンス図を作って」で使う。その場で見せるだけの図には使わない。
---

# draw.io で編集できる図を作る

図の種類は限定しない。UML の記法に乗る図（シーケンス図・状態遷移図・クラス図・ER図）も、記法に収まらない図（システムやハードの構成図、ブロック図、概念図、業務の流れ図、スイムレーン図）も同じ流れで描く。後者は箱の位置・形・色を自由に決められる draw.io の強みが特に効く。mermaid や HTML の図は、出力されたあとに人が手で直しにくい。draw.io 形式なら、受け取った人が箱を動かし、文言を直し、資料に合わせて描き足せる。このスキルは要件を `spec.json` に書き、`.drawio` を生成し、機械検査と目視で確かめるところまでを行う。

## デスクトップ版について

これは claude.ai（Web・デスクトップアプリ）と Microsoft 365 Copilot のサンドボックスで動かすための版。CLI 版との違いは3点。

1. **draw.io Desktop が無いので、画像は `render_preview.py` で描く。** `layout_from_spec.py` は線をすべて直線（edgeStyle=none）にして出入口と経由点を固定するので、線の経路は draw.io で開いたときと同じ座標になる。この SVG を `check_layout.py` がそのまま検査できる。文字の折り返し・フォント・角丸などの見た目は近似で、目視ではそこを割り引く。
2. **成果物はダウンロードで渡す。** `.drawio` と `spec.json` を渡し、画像は「確認用の簡易描画」と明記して添える。正式な PNG・PDF が要るときは、ユーザーが draw.io（デスクトップ版や VS Code 拡張）で開いて書き出す。
3. **会話をまたいで作業フォルダは残らない。** 直すときは前回の `spec.json` を添付してもらう。

スクリプトは同梱の `scripts/` にある。サンドボックスでの置き場所は環境ごとに違うので、最初に `find / -name layout_from_spec.py 2>/dev/null | head -1` で探し、そのディレクトリを以降の `scripts/` として使う。見つからなければ止まって伝える。作業ファイルはカレントディレクトリなど書き込める場所に置く（スキルのフォルダは読み取り専用のことがある）。

勘所は3つ。(1) **線の経路はスクリプト、箱の位置は図の種類で分ける** — 箱を避ける線の経路は座標計算なので `layout_from_spec.py` が決める。位置に意味がある構成図・概念図などは、依頼の意図を汲めるモデルが `spec.json` に `at`（座標）・`near`（相対位置）で書き、色や形も `style` で指定する。分岐の多いフロー図・スイムレーン図は、流れの順に並べるグリッドの自動配置（`layout: "grid"`）に任せる（検証では、こちらのほうが崩れの直しが早く収束した）。低性能モデルは自分で配置すると崩れやすい（検証では全題崩れた）ので、図の種類によらず grid を使う。(2) **直すのも spec.json** — 崩れたら `.drawio` ではなく `spec.json`（位置・間隔・出入口）を直して生成し直す。(3) **機械検査を全部通してから目視** — 要件の抜けと配置の崩れは検査スクリプトが拾う。目視は読みやすさの確認に絞る。

## ワークフロー

```
D0 要件（spec.json） → D1 生成 → [D2 構造・要件検査 → D3 SVG 描画 → D4 配置検査 → D5 PNG で目視] を最大3周 → D6 納品
                         ↑_______ 崩れは spec.json の位置・間隔・出入口を直して D1 から _______|
```

| # | 工程 | 出力 |
|---|---|---|
| 0 | 要件の確定 | `<名前>.spec.json`（枠・箱・位置・見た目・線・並び順） |
| 1 | 生成 | `<名前>.drawio`（`layout_from_spec.py` が線の経路を決めて生成） |
| 2 | 構造・要件検査 | `check_drawio.py --spec` の結果 |
| 3 | SVG 描画（render_preview.py） | `<名前>-<ページ>.svg` |
| 4 | 配置検査 | `check_layout.py` の結果 |
| 5 | PNG 描画と目視 | `<名前>-<ページ>.png` と、直す点の一覧（無ければ空） |
| 6 | 納品 | `.drawio`・`spec.json`・確認用の画像（ダウンロード） |

## 手順

### D0: 要件の確定

1. 次を会話から拾い、足りないものだけ尋ねる。
   - 図の種類（構成図 / ブロック図 / 自由配置の概念図 / フロー図 / スイムレーン図 / シーケンス図 / 状態遷移図 / クラス図 / ER図 など。一覧に無い図は自由配置で描く）
   - 載せる要素と、要素間の関係（何が何に何を渡すか）
   - ページ構成（1枚か、全体図＋詳細図か）
   - ページ構成以外の出力形式は聞かない（成果物は `.drawio`。正式な画像はユーザーが draw.io で書き出す）
   - 前回の `spec.json` が添付されていれば、それを読み込んで差分だけ聞く
2. `references/spec-format.md` を読み（シーケンス図なら代わりに `references/spec-sequence.md` だけを読む）、要件を `<名前>.spec.json` に書く（`groups`・`nodes`・`edges`・`order`、複数ページは `pages`）。ファイルは UTF-8 で保存する（PowerShell の既定の書き込みは日本語が化ける）。
   - **依頼文に出てくる要素を1つずつ node にする。** 依頼で別々に書かれているものを1つにまとめない（「逸脱なら逸脱申請書、誤検知なら誤検知申請書」は箱2つ、線2本）。依頼に無い要素を足さない。同じ名前の処理が別の分岐から出てくる（「不正ならエラーログ記録」「3回失敗したらエラーログ記録」）なら、箱は1つにして線を2本入れる
   - 枠・レーン・層は `groups` に書き、中に置く要素には `in`（枠の id）を書く。スイムレーンは `kind: "lane"`、囲み枠・層は `kind: "box"`。**スイムレーン図では全ての作業に `in` を書く**
   - 依頼文に出てくる流れ・依存・接続を1つずつ edge にする。分岐の条件（「修正なら」）は `label` に書く。**依頼文に無い接続を「あるはず」と足さない**（足した線ほど配置を壊す）
   - 「層の間の依存」のように枠単位で言われた関係は、枠から枠への edge にする（中の箱どうしを全部つながない）
   - 依頼文の位置の指定（「上から A・B・C」「左に X、右に Y」）は `order` に書く。レーン・層の並びは必ず書く
   - **位置の決め方を図の種類で選ぶ。** 構成図・概念図・状態遷移図・クラス図・ER図は `layout: "free"` にし、全ての箱と枠に `at` か `near` を書く（書き方と目安は spec-format.md の「位置を決めるときの目安」）。フロー図・スイムレーン図は `layout: "grid"` にして `direction`（`LR` / `TB`）を書き、位置は省く（流れの順に自動で並ぶ）。流れの図でも依頼に位置の指定があれば、その箱だけ `pos` で置く（検証では、分岐の多い流れの図を free で置くと崩れの直しが収束しにくかった）
   - シーケンス図は `layout: "sequence"` にし、`participants`（左から順）と `steps`（上から順のメッセージと alt・loop などの枠）で書く。位置は書かない（書き方は spec-sequence.md）
   - 依頼に色・強調・図形の指定があれば `style` か、ページの `styles` と要素の `class` で書く。指定が無ければ書かない
3. 要素が 20 を超えるなら、ページを分ける案を出す。

**完了条件**: `spec.json` があり、次の2方向の突き合わせを両方済ませたこと。
- 依頼文 → spec: 依頼文の要素・置き場所・関係・並び順がすべて載っている（依頼文と1行ずつ突き合わせる）
- spec → 依頼文: `nodes` の箱を1つずつ、依頼文のどの語に当たるか言える。当たらない箱（依頼に無い「受領」「依頼」などの手順）が無い。依頼文の要素を別の箱のラベルに吸収していない（「エラーログは不揮発メモリに保存」は、エラーログ記録の箱と不揮発メモリの箱の2つ）。例外は、流れの図の開始・終了の端点と、依頼文の条件を表す分岐（「最大3回」を判定するひし形）だけ

**戻り条件**: 要素間の関係が資料から読み取れない場合は、推測で線を引かずに尋ねる。

### D1: 生成

```
python scripts/layout_from_spec.py <名前>.spec.json -o <名前>.drawio
```

**完了条件**: 終了コード 0 で `.drawio` ができたこと。

**戻り条件**: 終了コード 2 は spec.json の誤り（参照先の無い id、in の誤り、at/near の書き漏れ・循環など）。出力を読んで spec.json を直す。終了コード 1 は経路の見つからない線がある。WARN に出た線の両端の箱を離すか、間の箱をどける。シーケンス図で応答の対応の WARN が出たら、依頼文と照らして応答を書き足すか `replyTo` を書く（終了コード 0 のままでも放置しない）。

### D2〜D5: 検査・書き出し・目視（最大3周）

```
for 周回 in 1..3:
    D2: python scripts/check_drawio.py <名前>.drawio --spec <名前>.spec.json
        終了コード 1 → この周を消費する。残りの周があれば spec.json を直して D1 から再生成し、次の周の D2 へ進む。3周目なら未達として止める
    D3: python scripts/render_preview.py <名前>.drawio --all-pages
        終了コード 1 → source / target の無い線がある。D1 の生成物を疑い、spec.json を直して D1 から
    D4: ページごとに python scripts/check_layout.py <名前>.drawio <名前>-<N>.svg --page <N>
    D5: （D2・D4 が全ページ終了コード 0 のときだけ）PNG を描き、画像として開いて次を確かめる
        python scripts/render_preview.py <名前>.drawio --all-pages --png
        PNG にできない（WARN が出る）ときは目視を省き、「目視未確認・機械検査のみ合格」として D6 へ
        PNG は Pillow があれば同梱の Noto Sans JP で自前に描く（標準出力の「（pillow, …）」）。描いたあと
        文字ごとに PNG の画素を数え、描かれていない文字があれば NO_TEXT を出す
        終了コード 3（NO_TEXT）→ PNG の文字が描かれていない。PNG を開いても文字は見ない。
          並び・線の交差だけ見て、報告に「PNG の文字は描けず未確認（配置は機械検査で合格）」と書き、
          python scripts/diagnose_render.py の出力をそのままユーザーに見せる（切り分けに使う）
        MISSING_GLYPH（WARN）→ 同梱フォントに無い字がその箇所だけ豆腐になる。その字の見た目は未確認と書く
        - 依頼どおりの並び・向きになっているか（レーンや層の順、左右の位置）
        - 線の交差が多すぎて流れが追えない箇所が無いか
        （ERROR が残る周では PNG を書き出さない。直したあとに作り直すことになる）
    if D2・D4 が終了コード 0 かつ D5 で直す点が無い:
        break
    （ERROR が残っている間は、3周に達するまで止まらない。1〜2周で打ち切らない）
    直す: spec.json の位置（at・near・pos）・間隔（near.gap・gap）・出入口（from_side・to_side）を変えて D1 からやり直す
          - THROUGH / TOUCH / INSIDE: 線の両端の箱を隣に寄せるか、間にある箱を線の通り道からどける
          - THROUGH と箱に重なる LABEL には「箱を上へ 18px か下へ 42px」のような動かす量が付く。spec.json の at にその量を足し引きする（目分量で動かさない）
          - WARN CORNER / PORT（線の端が箱の角に付いている、同じ辺の2本の端が近すぎる）は直せるものだけ直す。終了コードには数えない
          - LABEL: 線の両端の箱の間を広げる（ラベル幅 + 50 以上。全角1字 13px・半角1字 7px で数える）か、ラベルを短くする
          - HEADER: その線の相手の箱を、枠の見出しの文字（スイムレーンなら左端の帯）の前を通らない位置へ動かす
          - BORDER: その線の相手の箱を、枠の辺と反対側へ動かす
          - PARALLEL: 並走する線の端の箱を、線と直交する向きに離す。同じ箱に入る線どうしなら、出る側の箱を線の向きにそろえて1本に合流させる
          - JOG: 線の両端の箱の中心を線の向きにそろえる。縦に流す箱は near の below（align は center）でつなぐ。at で置くなら、幅の違う箱（楕円・ひし形）は左端ではなく中心の x をそろえる
          - 箱を動かしても直らない線だけ from_side・to_side で出入口を決め、それでも直らなければ via で経由点を足す
else:
    3周しても直す点が残る → 残った点を添えて現状を提示し、判断を仰ぐ
```

**完了条件**: `check_drawio.py --spec` と全ページの `check_layout.py` が終了コード 0 で、PNG を目で見て直す点が無いこと。**機械検査に ERROR が残ったまま「完成」と報告しない。** 配置検査（check_layout）の合格は文字が描けたことを意味しない。render_preview.py --png が終了コード 0 か 1（NO_TEXT なし）で、PNG を開いて文字が読めることを確かめてから「検査OK」と書く。

### D6: 納品

1. `.drawio` と `spec.json` をダウンロードできる形で渡す（`/mnt/user-data/outputs/` があればそこ、無い環境（ChatGPT など）では作業フォルダに `outputs/` を作って置き、パスを伝える）。`.drawio` は draw.io デスクトップ版か VS Code の Draw.io Integration 拡張で開いて編集・書き出しできる、と一言添える。`spec.json` は「直すときに添付してください。要素を足して生成し直す元になります」と添える。
2. D5 の PNG を「確認用の簡易描画（文字の折り返し・フォントは draw.io と違う）」と書いて添える。資料に貼る画像は draw.io で書き出してもらう。
3. 検査用に作った `.svg` は渡さなくてよい。

## 禁止事項

- **source / target を持たない線を引くこと**（座標だけの線）。
- **書き出した画像を見ずに完成とすること。** 構造検査の合格は見た目の合格ではない。
- **検査の ERROR を「軽微」「読みやすさに支障なし」と自分で判断して残すこと。** 直すか、直せなければ残った ERROR をそのまま報告する。
- `render_preview.py` の画像を「draw.io で書き出した画像」と言って渡すこと。
- **文字の無い PNG・豆腐の PNG を、注記なしで「確認用の画像」として渡すこと。** 終了コード 3 のときは、文字が描けていないことを画像の横に必ず書く。
- **render_preview.py を通さずに PNG を作ること**（自分で SVG を変換する、別のライブラリで描くなど）。文字の画素検査が働かない。
- **MCP サーバーや外部の図作成サービス（diagrams.net の Web 版を含む）に図の内容を送ること。** 描画はサンドボックスの中で行う。
- 圧縮形式（base64）で `.drawio` を書くこと。差分が読めなくなる。
- **`.drawio` の座標や経由点を手で書き換えて崩れを直すこと。** 次に生成し直すと消える。直すのは spec.json。完成後にユーザーが手で整えるのは自由
- **線の折れ点の座標を spec.json に書き並べて経路を決めること**（`via` を全ての線に書くなど）。経路はスクリプトに探させる。`via` は、出入口を決めても直らない線だけに使う

## スクリプト

依存は標準ライブラリのみ。draw.io は使わない。PNG は Pillow があればそれで描く（python-pptx の依存なので M365・claude.ai には入っている見込み。未確認）。無ければ rsvg-convert・inkscape・ImageMagick・LibreOffice のどれかを使う。M365 では確認用 PNG の日本語が1文字も出なかった（2026-12-04。どの描画手段だったかは未特定で、diagnose_render.py で切り分ける）。検査項目の詳細は各スクリプトの冒頭コメントにあり、通常は読まなくてよい。

| スクリプト | 工程 | 使い方 | 終了コード |
|---|---|---|---|
| `layout_from_spec.py` | D1 | `python scripts/layout_from_spec.py <file.spec.json> -o <file.drawio>` | 0 生成した / 1 経路の見つからない線がある（生成はする）/ 2 spec.json の誤り |
| `check_drawio.py` | D2 | `python scripts/check_drawio.py <file.drawio> [--spec <file.spec.json>]` | 0 ERROR なし / 1 ERROR あり / 2 読めない |
| `render_preview.py` | D3・D5 | `python scripts/render_preview.py <file.drawio> [-o 接頭辞] [--page N \| --all-pages] [--png] [--scale 2]` | 0 描いた（PNG にできなかったときも SVG は描いて 0、標準エラーに WARN）/ 1 描けない線がある・同梱フォントに無い字がある（SVG は描く）/ 2 読めない・ページ番号が範囲外 / 3 NO_TEXT: PNG に描かれていない文字がある（画素で判定）|
| `diagnose_render.py` | NO_TEXT のとき | `python scripts/diagnose_render.py [--keep <dir>]` | 0 どれかの描画手段で日本語が描けた / 1 どの手段でも描けなかった。出力（手段ごとのインクの割合、フォントの状況）をそのままユーザーに見せる |
| `ja_font.py` | D5（render_preview.py が呼ぶ） | `python scripts/ja_font.py [--text 文字列] [--text-file F] [--json out.json]` | 0 和文フォントあり（system・bundled）/ 1 同梱フォントに無い字がある / 2 和文フォントが無い |
| `check_layout.py` | D4 | `python scripts/check_layout.py <file.drawio> <file-N.svg> [--page N]` | 0 問題なし（WARN のみも 0）/ 1 崩れあり / 2 読めない・座標を対応づけられない |

- `layout_from_spec.py` は箱を spec.json の `at`・`near` か grid で置き、箱と枠の見出しの文字を避ける直交経路を探して経由点まで固定する。`layout: "sequence"` のページは同じディレクトリの `layout_sequence.py`（単体では実行しない）が変換し、応答の対応が取れないときは WARN を出す（終了コードは変えない）
- `check_drawio.py` は id・参照・重なり・見出し帯へのかぶり（swimlane と、見出しを上に置く普通のコンテナの両方）・ラベルの背景色・文字化けと、`--spec` の要件（箱・置き場所・ラベル・線・並び順）を照合する。空ラベルは WARN
- `render_preview.py` は .drawio から check_layout.py が読める SVG（要素ごとの `data-cell-id` の g、箱の rect、線の path、ラベルの外接矩形）を描く。線は出入口と経由点を結ぶ折れ線で、draw.io と同じ座標になる。文字・角丸・図形の細部は近似。`check_drawio.py` と `check_layout.py` を import するので同じディレクトリに置く
- `raster.py` は render_preview.py の部品（単独では実行しない）。SVG を Pillow で PNG に描く処理と、PNG の文字の部分の画素を数える検査（Pillow が無くても標準ライブラリで PNG を読む）
- `ja_font.py` は fc-list で和文フォントを探し、無ければ同梱の Noto Sans JP（`assets/fonts/`。JIS 第1・第2水準に絞った版、SIL OFL 1.1 は `assets/fonts/NotoSansJP-OFL.txt`）を `~/.local/share/fonts/` か一時フォルダに書き出して使う。M365 は .ttf を受け付けないので base64 のテキストで持つ（`NotoSansJP-Regular-subset.ttf.b64.txt`。収録字は `NotoSansJP-Regular-subset.chars.txt`）
- `check_layout.py` は描いた SVG から描画後の線とラベルの位置を取り出し、THROUGH・INSIDE・TOUCH・OVERLAP・PARALLEL・HEADER・BORDER・JOG・LABEL を ERROR、CORNER・PORT を WARN にする。指摘には測った量と、箱を動かす向きと量が付く（直し方は D2〜D5 の「直す」）。`check_drawio.py` を import するので同じディレクトリに置く

## 参照ファイル

| ファイル | 読むタイミング |
|---|---|
| `references/spec-format.md` | D0 で spec.json を書くとき（シーケンス図以外は毎回）。D4 で位置・間隔・出入口を直すとき |
| `references/spec-sequence.md` | D0 でシーケンス図の spec.json を書くとき（spec-format.md の代わりに読む） |
| `references/drawio-xml.md` | 生成された `.drawio` の中身を読むとき、完成後にユーザーから手直しを頼まれたとき。D0〜D6 の通常の流れでは読まなくてよい |
