# UI 指摘台帳

## 撮影条件

| 項目 | 値 |
|---|---|
| 対象 URL | http://localhost:8000/ |
| 起動コマンド | python -m http.server 8000 |
| ビューポート | 1280x800 |
| テーマ・状態 | ライト、注文1件 |
| ユーザーの環境 | Chrome 100%、幅 1280 |
| baseline | work/ui/baseline.png |

## 指摘

| ID | 指摘（何が・どう・どうあるべきか） | 対象（ref / セレクタ） | 修正前の計測 | 変更（ファイル:行） | 修正後の計測 | before | after | 周回 | 状態 | 備考 |
|---|---|---|---|---|---|---|---|---|---|---|
| UI-001 | 主ボタンの文字が右で切れる。全文が見えるようにする | .btn-primary | width 96px / scrollWidth 168px | index.html:9 | width 192px / scrollWidth 192px | work/ui/UI-001-before.png | work/ui/UI-001-after.png | 1 | closed | ユーザー OK |

| UI2 | 合計の数字が左に寄っている。右にそろえる | p | text-align left | | | work/ui/UI2-before.png | | 0 | open | |
