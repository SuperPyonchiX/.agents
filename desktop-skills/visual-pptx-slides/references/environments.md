# 実行環境ごとの違い（デスクトップ版）

SKILL.md の手順はどの環境でも同じ。ここには claude.ai・ChatGPT・Gemini・Microsoft 365 Copilot で変わる点だけを書く。自分が動いている環境の節だけ読む。

## 共通の前提

- 生成と機械検査（build_deck.py・check_deck.py）は Python 3 ＋ python-pptx（lxml を含む）だけで動く。render.py の `--sheet` には Pillow、LibreOffice 経路で pdftoppm が無いときは PyMuPDF が要る。ネットワークは使わない。
- 画像化は LibreOffice だけ。theme のフォント（BIZ UDPゴシック／BIZ UDゴシック）はまず入っていないので、`check_fonts.py` の結果で目視の範囲を変える（SKILL.md 手順4）。pptx に指定されるフォント名は変わらないので、ユーザーの Windows（Windows 10 以降は BIZ UD フォントが標準で入っている）で開けば theme どおりに表示される。
- スキルのフォルダは読み取り専用のことがある。作業フォルダはカレントディレクトリなど書き込める場所に作る。
- 会話が終わるとサンドボックスは消える。続きは outline.md と build_deck.py の再添付から。

## claude.ai（Web・デスクトップアプリ）

- 「Code execution and file creation」が有効になっていないとスキル自体が動かない。
- 通信は既定でパッケージ取得だけ許されている（Team は既定、Enterprise は既定で無効）。python-pptx が無ければ `pip install python-pptx` を1回だけ試してよい。失敗したら止まる。
- 成果物は `/mnt/user-data/outputs/` に置くとダウンロードできる形で渡しやすい。
- Claude のスライドや HTML に図を載せたいときは、同じ Canvas から `c.to_svg(view=…)` で SVG にして貼る。
  - SVG をスライドの `<section>` の中に `<svg aria-label="…">` として入れる。1つの SVG は 52KB 以内。枠（タイトル・現在地・要点帯）はスライド側の HTML で書き、SVG は本文の図だけにする。要点帯を置くスライドは、下端に固定した薄緑（背景 #E2EAEA・文字 #2C5F75・太字）の1行にする。
  - SVG の文字は閲覧側のフォントで描かれるので、ブラウザで描いた画像で折り返しを確かめる。Edge か Chrome があれば `<ブラウザ> --headless --screenshot=<絶対パス>/render/svg-<名前>.png --window-size=1920,1080 file:///<絶対パス>/out/svg/<名前>.svg` で1枚ずつ撮れる（窓は SVG の width・height 以上にする。小さいと端が切れる。PNG ができてもブラウザが終わらないことがあるので、待つのは20秒までにする）。ブラウザが無ければ「SVG は見た目未確認」と報告する。
- 既存の pptx を直す依頼は、組み込みの pptx スキルに任せる。

## ChatGPT（Work モード）

- アップロードしたスキルは Work モードでだけ読まれる（Chat モードでは読まれない。2026-12-06 実機）。
- 実行時の通信は無い。python-pptx・Pillow・PyMuPDF・LibreOffice（`soffice`）は最初から入っていて、和文フォントもある（同日の実機）。無ければ止まり、ユーザーに伝える。
- `/mnt/user-data/outputs/` は無い。作業フォルダ（カレントディレクトリ）に `outputs/` を作って成果物を置き、パスを伝える。

## Gemini アプリ（Task モード）

- スクリプト入りのスキルは Task モードでだけ動く（Chat モードではブロックされる。2026-12-06 実機）。
- 実行時の通信は無い。python-pptx・Pillow・LibreOffice は入っていて、和文フォントもある。PyMuPDF は無いので、画像化には pdftoppm が要る。無ければ render.py が終了コード 2 で止まるので、画像での確認はできないと伝え、check_deck.py の結果だけで報告する。
- 同梱フォントは入れていない（字の一覧がアップロードの検査で弾かれるため）。`/mnt/user-data/outputs/` は無いので、作業フォルダに `outputs/` を作って置き、パスを伝える。

## Microsoft 365 Copilot

- 実行時の通信は無く、パッケージの追加インストールもできない。python-pptx・Pillow・PyMuPDF・LibreOffice・Poppler は最初から入っている（Microsoft Learn「Skills in declarative agents」の preinstalled 一覧、2026-11 時点）。無ければ止まり、ユーザーに伝える。
- 素材はチャットに添付されたファイルか、Copilot が参照できる OneDrive・SharePoint のファイルから読む。スクリプトは添付されたファイルにしか触れないので、参照先の中身が要るときは添付を頼む。
- 既存の pptx を直す・社内テンプレートに流し込む依頼は、PowerPoint の中の Copilot に任せる。
- 社外秘の素材も扱えるが、出典の URL など外部へのリンクは素材にあるものだけを使う。

## コードを実行できない環境

- pptx の生成と検査はできない。手順1〜2（確認・構成案）だけを行い、構成案に「各スライドの図の型と、置く物（書類・札・線）」まで書く。
- 生成は、コードを実行できる環境にその構成案を渡して行う。
- 図解の原則（navy-style.md の「図解の考え方」）と型の一覧（diagram-api.md）は、実行できなくても構成を考えるときにそのまま使える。
