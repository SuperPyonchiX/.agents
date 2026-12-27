# 既存デッキを更新する

SKILL.md の「既存デッキを更新する」の詳細。U1〜U4 の各工程で読む。

デスクトップ版では、build_deck.py・outline.md・手直し版の pptx はチャットに添付してもらい、作業フォルダに置き直してから始める。build_deck.py と outline.md の添付が無ければ「pptx しか無いとき」として扱う。

正本は build_deck.py と outline.md。pptx を python-pptx で直接書き換えない。直接書き換えると次に build_deck.py から作り直したときにその変更が消え、検査ループ（check_deck.py・render.py）も build_deck.py を前提にしているため。

## U1. どの入口かを決める

| 手元にあるもの | 入口 |
|---|---|
| build_deck.py と outline.md（と手直しされていない deck.pptx） | U3 へ |
| build_deck.py と outline.md と、PowerPoint で手直しされた pptx | U2 へ |
| このスキルで作った pptx だけ（build_deck.py が無い） | 作り直し。下の「pptx しか無いとき」 |
| このスキルで作っていない pptx | このスキルでは扱わない（M365 なら PowerPoint の中の Copilot、claude.ai なら組み込みの pptx スキル） |

このスキルで作った pptx かどうかは、`diff_deck.py --dump` の図形名で見分ける。`TITLE`・`T:band`・`T:dc0` のような名前が並んでいればこのスキルの出力。`タイトル 1`・`コンテンツ プレースホルダー 2` ばかりなら別の作り方の pptx なので、このスキルでは扱わない。

手直し版と build_deck.py の両方があっても、手直し版がどの build_deck.py から作られたか分からないときは、ユーザーに確かめる。古い build_deck.py と比べると、手直しでない違いまで「手直し」として出てしまう。

### pptx しか無いとき

```
python <SKILL_DIR>/scripts/diff_deck.py --dump 受け取った.pptx --out from_pptx.md
```

from_pptx.md（スライドごとのタイトル・図中の文字・ノート）を素材にして手順1〜2から作り直す。outline.md には元のスライド番号を残す。着手前に「図は描き直しになり、PowerPoint で入れた見た目の手直しは引き継がない」とユーザーに伝える。画像が入ったスライド（from_pptx.md の「文字以外: PICTURE」）は、元の画像ファイルをもらうか、描き直すかを聞く。

## U2. 手直しを取り込む

```
python build_deck.py                                   # 手直し前の基準 out/deck.pptx を作り直す
for 周回 in 1..3:
    python <SKILL_DIR>/scripts/diff_deck.py out/deck.pptx 手直し版.pptx --src build_deck.py --extract added --json diff.json
        終了コード 0 → 取り込み完了。break
        終了コード 2 → 実行できない（python-pptx が無い・pptx が読めない）。止まって伝える
    違いを下の表で「反映する」と「確認する」に分ける
    反映するものを build_deck.py に書く
    確認するものは、初めて出た周にまとめて1回ユーザーに聞く。捨てると決めたものは log.md に書く
    python build_deck.py
    if 残った違いが「捨てると決めたもの」「描き直した図形の FORMAT」「TEXT を反映した図形の BREAK」だけ: break（取り込み完了）
if 3周で残る: 残りを一覧にして止まり、ユーザーに伝える
```

取り込みが済んだら、手直し版との差分の結果（最後の diff.json の件数）を log.md に書き、`out/deck.pptx` を `out/deck.prev.pptx` に写す。U4 の基準になる。手直しのとおりに置いた図形が check_deck.py の ERROR（重なり・はみ出し）になるときは、位置を変えずに番号と内容を報告し、直してよいかを聞く。

### 違いの種類と取り込み方

| 違い | 取り込み方 |
|---|---|
| TEXT（タイトル・リード・要点帯・図中のラベル） | `--src` が示す行の文字列を書き換える。`[[語]]`・`{{語}}` の強調は、強調していた語が残っていれば残す。行番号が出ないときは、元の文字の一部で build_deck.py を検索する。表示の `\v` は段落の中の改行。変更前（左）にもあって build_deck.py に無いものは自動の改行なので書かず、手直しで足された改行（Shift+Enter）だけ `\v` と書く |
| BREAK（文字は同じで、手直し版にだけ改行がある） | 1周目に出たものは手で入れた改行なので、その位置に `\v` を書く。TEXT を反映したあとに同じ図形で出たものは、前の自動の改行が手直し版に残っているだけなので、取り込み済みとして扱う |
| NOTES | その `frame(..., notes=...)` を書き換える |
| SLIDE_DELETED | そのスライドのブロックを build_deck.py から消し、outline.md からも消す |
| SLIDE_MOVED | ブロックの順番を入れ替え、outline.md の番号も振り直す |
| SLIDE_ADDED | `--dump` で手直し版のそのスライドの中身を読み、ブロックを足す。図はこのスキルの型で描き直す。足したことを outline.md にも書く |
| SHAPE_ADDED（文字の図形） | そのスライドに `s.text(x, y, w, h, 文字, size=…)` で足す。座標は `at` の値をそのまま使う。書式は navy に合わせるので、取り込み後も FORMAT が1件残る。それは取り込み済みとして扱う |
| SHAPE_ADDED（画像） | `--extract` で書き出された画像を作業フォルダに置き、`s.image(パス, x, y, w, h)` で足す |
| SHAPE_ADDED（グラフ・表・SmartArt など） | 確認する。数値のグラフなら slidekit のグラフ関数（`bar_ranking` など）で描き直せるかを聞く |
| SHAPE_DELETED | その図形を描いている行を消す。部品（`lane_flow` など）の一部が消えているなら確認する |
| MOVED・RESIZED（`s.text`・`s.box`・`c.rect` のように座標を直接書いた図形） | 座標を新しい値に書き換える |
| MOVED・RESIZED（部品の中の図形。名前が `T:dc12` などで、元の行が部品の呼び出し） | 先に下の「いまの版で作り直すとき」に当たらないかを見る（当たれば手直しではないので反映しない）。当たらなければ確認する。部品の引数（幅・間隔）で表せるなら反映、表せなければ「部品のまま（手直しは捨てる）」か「基本要素で描き直す」かを聞く |
| FILL・LINE | theme の色（`assets/themes/navy.json`）に同じ値があればその色名に書き換える。theme に無い色は確認する（そのまま入れると OFF_PALETTE になる） |
| FORMAT（文字の大きさ・太字・色） | 確認する。navy の書式（navy-style.md）から外れる手直しが多いので、理由を聞いてから決める |

確認するときは1件ずつではなく、「スライド番号・違い・選べる扱い（反映／捨てる／描き直す）」の一覧で1回にまとめる。

### 前に作った資料を、いまの版で作り直すとき

スキルの直しで、頼まれていないスライドも少し変わることがある。改行の位置・箱の左の余白・`_` の見え方と、部品の中で重なっていた線・札・見出し（型J の差し戻しと成果物、型R の札、型S の ref、ガント・マトリクスの見出し、棒グラフの基準線など）の位置。diff_deck.py に MOVED・RESIZED などで出ても手直しではないので、反映も確認もしない。報告に1行書く。手直しと見分けにくいときは、作り直す前の out/deck.pptx を別名で残しておき、作り直したものと diff_deck.py で比べる（出た違いがスキルの直しによるもの）。

check_deck.py の ERROR が変えないスライドに出たら、直さずに番号と内容を報告する。直してよいと言われたら、その番号を `--allow` に足して直す。

## U3. 変更案の承認を取る

1. outline.md の変えるスライドを書き換え、先頭の「承認済み」の下に `更新 YYYY-MM-DD: <依頼の要約>` を1行足す。
2. ユーザーに「番号・変更（修正／追加／削除／並べ替え）・タイトル・要点帯（置くものだけ）」の一覧を見せ、承認を求めて止まる。変えないスライドは「ほかは変更なし」の1行で済ませる。
3. 依頼が文言や数値の差し替えだけで、変える中身が依頼文で決まっているときは、依頼をもって承認とする。一覧は報告に入れる。

承認されたら SKILL.md の手順3〜4に進む。build_deck.py は変えるスライドのブロックだけを書き換える。検査ループの check_deck.py は全スライドに流し、目視は変えたスライドの PNG と sheet.png で行う。

## U4. 変えていないスライドが変わっていないことを確かめる

```
python <SKILL_DIR>/scripts/diff_deck.py out/deck.prev.pptx out/deck.pptx --allow <変えたスライドの番号（更新後）> --allow-deleted <消したスライドの番号（更新前）>
```

- 終了コード 0：許したスライドの外に違いは無い。手順5へ。
- 終了コード 1：UNEXPECTED の付いたスライドが変わっている。共通の部品や定数（`STEPS`・`SRC` など）を変えた影響が多い。意図した変更なら、その番号を `--allow` に足してユーザーへの報告に書く。意図していなければ build_deck.py を直して手順4からやり直す。
- ページ番号（図形名 PAGE）は比べないので、スライドを足したり消したりしても UNEXPECTED にはならない。

報告には、変えたスライドの番号と diff_deck.py の件数（例: TEXT 3・SLIDE_ADDED 1）を書く。
