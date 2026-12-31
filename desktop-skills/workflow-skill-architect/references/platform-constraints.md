# 載せ先ごとの制約

ステップ0で、載せ先の節だけ読む。値は、書いてあるもの以外は 2026-11 時点の公式資料による。`scripts/check_platform.py` はこの表の機械判定できる項目を検査する。

## 共通（Agent Skills の形）

- フォルダに `SKILL.md` を1つ置き、frontmatter に `name` と `description` を書く。同梱ファイル（`references/`・`scripts/`・`assets/`）は任意
- `name` は 1〜64 字の小文字英数とハイフン。先頭・末尾・連続のハイフンは不可
- `description` は「何をするか」と「いつ使うか」の両方。これだけを見てスキルが選ばれる
- スキルのフォルダは読み取り専用のことがあり、会話が終わると作業フォルダは消える。状態を次の会話へ持ち越す設計（state.json・台帳）は、ファイルを渡して次回添付してもらう形にする

## claude.ai（Web・デスクトップアプリ）

| 項目 | 値 |
|---|---|
| zip の形 | ルート直下に `<name>/`、その中に `SKILL.md`。フォルダ名は name と同じ |
| description | 200 字まで |
| スクリプト | コード実行（Code execution and file creation）が有効なら動く |
| 通信 | 既定はパッケージ取得だけ（npm・PyPI・GitHub）。Team は既定で可、Enterprise は既定で無効。管理者が変えられる |
| ファイル | アップロード・ダウンロードは 1 ファイル 30MB |
| 使える人 | Free〜Enterprise の全プラン。アップロードしたスキルは個人のアカウントだけで有効 |
| 組み込み | docx・pptx・xlsx・pdf の各スキル、skill-creator がある。役割が重なるスキルは作らない |

出典: [How to create custom skills](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills)、[Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)

## Microsoft 365 Copilot

| 項目 | 値 |
|---|---|
| zip の形 | ルート直下に `SKILL.md`（外側のフォルダを入れない）。SKILL.md 単体でも上げられる |
| description | 1〜1,024 字 |
| 本文 | 20,000 字未満（Copilot Chat では推奨、宣言型エージェントに付けるときは必須） |
| 宣言型エージェントに付けるとき | 1 エージェント 8 スキル、zip 50MB、1 ファイル 25MB、全スキルで 350 ファイル、フォルダの階層 3 まで。エージェント間で使い回せない |
| 受け付ける拡張子 | 文書・データ: .json .xml .yaml .yml .ini .config .utf8 .docx .doc .docm .pdf .txt .rtf .md .ppt .pptx .ppsm .xlsx .xls .xlsm .csv .tsv .html .htm .png .jpg .jpeg .gif .bmp .log。スクリプト: .py .js .mjs .cjs .ts .mts .sh .bash |
| 通信 | 実行時は無し（ブラウザ利用時を除く）。認証付きの通信も不可 |
| インストール | 不可。入っているものだけ使う |
| 入っているもの | python-docx・python-pptx・openpyxl・xlsxwriter・docx（npm）・pptxgenjs・LibreOffice・Pandoc／pypdf・pymupdf・pdfplumber・reportlab・pdf-lib・pdfjs-dist・Poppler・Ghostscript／numpy・pandas・scipy・scikit-learn／matplotlib・plotly・seaborn／pillow・sharp・ImageMagick・Inkscape／pytesseract・ocrmypdf・Tesseract／FFmpeg／TeX Live／jq／TypeScript・ts-node・Jupyter・Playwright。更新で変わりうる |
| 外部のデータ・操作 | スクリプトからは呼べない。有効にしたコネクタ・API プラグイン・MCP サーバーを Copilot に使わせる手順にする |
| 使える人 | Copilot Chat で使うには Microsoft Copilot（Premium）。Basic は不可。Information Barriers のテナントでは使えない |
| 保存先 | テナントの SharePoint Embedded。秘密度ラベルは維持される |
| 呼ばれ方 | ユーザーが明示的に選ぶか、Copilot が自動で選ぶ（スキルごとに自動選択をオン・オフできる） |

出典: [Build skills for Microsoft 365 Copilot Chat](https://learn.microsoft.com/plugins/build-copilot-chat-skills)、[Skills in declarative agents](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/declarative-agent-skills)、[Add skills to your declarative agent in Agent Builder](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/agent-builder-add-skills)

M365 の標準機能と重なるものは作らない: 既存の Word・Excel・PowerPoint の編集はアプリの中の Copilot、新規作成は Copilot Chat の Word・Excel・PowerPoint エージェントが行う。スキルにする価値があるのは、社内の定型・判定基準・検査手順のように標準機能が持っていないもの。

## Gemini アプリ

| 項目 | 値 |
|---|---|
| zip の形 | ルート直下に `SKILL.md`（外側のフォルダを入れない） |
| description | 1,024 字まで |
| 大きさ | 100 ファイル・合計 100MB・SKILL.md は 10MB 未満。本文が空だと受け付けない |
| 受け付けない拡張子 | .cs .kt .kts .php .r .rb .scala .swift .ts .jsx .tsx .sql .doc .xls .ppt .raw .zip .tar .7z .rar .gz .tgz .skill。.cjs・.mjs も弾かれる（2026-12-06 実機。`pack_desktop_skill.py` は入れない） |
| スクリプト | Task モードでだけ動く（Chat モードではブロックされる）。通信は無い。入っているのは python-pptx・LibreOffice・Pillow・Chromium・Node・和文フォント。Python 版 Playwright と PyMuPDF は無い（2026-12-06 実機） |

出典: [Transfer skills from other platforms](https://support.google.com/gemini/answer/17094296)（2026-12 時点）と実機での確認

## ChatGPT

| 項目 | 値 |
|---|---|
| zip の形 | claude.ai と同じ（ルート直下に `<name>/`） |
| 大きさ | 500 ファイル、1 ファイル 25MB、zip 50MB |
| スキルが読まれる場所 | Work モードだけ。通常のチャットでは読まれない（2026-12-06・12-26 実機） |
| スクリプト | 通信は無い。python-pptx・LibreOffice・Chromium・和文フォントが入っている（2026-12-06 実機） |

出典: [OpenAI のヘルプ](https://help.openai.com/en/articles/20001066)、[API の Skills ガイド](https://developers.openai.com/api/docs/guides/tools-skills)（2026-12 時点）と実機での確認

## 複数の載せ先に載せるとき

- description は 200 字以内にする（どこにも通る）
- スクリプトは、通信なし・インストールなし・載せ先に入っているものだけで動くようにする。claude.ai でもそのまま動く
- name とフォルダ名を同じにする（claude.ai・ChatGPT の条件）
- zip は載せ先ごとに作る（形が違う）
