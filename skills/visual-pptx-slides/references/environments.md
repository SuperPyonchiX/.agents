# 実行環境ごとの違い

SKILL.md の手順はどの環境でも同じ。ここには環境ごとに変わる点だけを書く。自分が動いている環境の節だけ読む。

## 共通の前提

- 生成と機械検査（build_deck.py・check_deck.py）は Python 3 ＋ python-pptx（lxml を含む）だけで動く。render.py の `--sheet` には Pillow、LibreOffice 経路で pdftoppm が無いときは PyMuPDF が要る。ネットワークは使わない。
- 画像での確認（render.py）には PowerPoint（Windows）か LibreOffice が要る。どちらも無ければ「見た目未確認」として渡す。
- `SLIDE_SKILL_DIR` 環境変数にこのスキルのフォルダを入れておくと、build_deck.py の書き換えが要らない。

## コードを実行できるエージェント（Codex CLI、Claude など）

- スキルはリポジトリの `.agents/skills/visual-pptx-slides/` などに置く（Claude はシンボリックリンクで読ませてよい）。
- 手順どおり build_deck.py を書いて実行し、check_deck.py と render.py で確かめる。
- PowerPoint ではなくスライド作成ツールや HTML に図を載せたいときは、同じ図を `c.to_svg(view=…)` で SVG にして貼る。
  - Claude のスライド（Slides）に貼るとき：SVG をスライドの `<section>` の中に `<svg aria-label="…">` として入れる。1つの SVG は 52KB 以内。枠（タイトル・現在地・要点帯）はスライド側の HTML で書き、SVG は本文の図だけにする。要点帯を置くスライドは、下端に固定した薄緑（背景 #E2EAEA・文字 #2C5F75・太字）の1行にする。
  - SVG の文字は閲覧側のフォントで描かれるので、ブラウザで描いた画像で折り返しを確かめる。Edge か Chrome があれば `<ブラウザ> --headless --screenshot=<絶対パス>/render/svg-<名前>.png --window-size=1920,1080 file:///<絶対パス>/out/svg/<名前>.svg` で1枚ずつ撮れる（窓は SVG の width・height 以上にする。小さいと端が切れる。PNG ができてもブラウザが終わらないことがあるので、待つのは20秒までにする）。ブラウザが無ければ「SVG は見た目未確認」と報告する。

## コードを実行できない環境（チャットだけの Copilot など）

- pptx の生成と検査はできない。手順1〜2（確認・構成案）だけを行い、構成案に「各スライドの図の型と、置く物（書類・札・線）」まで書く。
- 生成は、コードを実行できる環境（Codex など）にその構成案を渡して行う。
- 図解の原則（navy-style.md の「図解の考え方」）と型の一覧（diagram-api.md）は、実行できなくても構成を考えるときにそのまま使える。
- その環境でスクリプトを実行できるかどうかは、使う前に一度確かめる。
