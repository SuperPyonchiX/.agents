# ~/.agents — Agent Skills 置き場

個人用 Agent Skills（`SKILL.md`）の**実体を1箇所に集めたリポジトリ**。
Claude Code / GitHub Copilot / Codex / Antigravity CLI のどれを使っても、同じスキルが効くようにするための置き場所である。

## これは何か

Agent Skills は、AIエージェントに「作業手順」を渡すためのオープン標準。実体は `SKILL.md` を1つ置いたフォルダにすぎず、書式はただのMarkdownである。

問題は**探索パスがツールごとに違う**こと。

| ツール | 見に行く場所 |
| --- | --- |
| GitHub Copilot | `.github/skills/`, `.claude/skills/`, `.agents/skills/` |
| Codex | `.agents/skills/` |
| Antigravity CLI（`agy`） | プロジェクトは `.agents/skills/`、ユーザー単位は `~/.gemini/antigravity-cli/skills/`。**`~/.agents/skills/` は読まない** |
| Claude Code | `.claude/skills/` のみ |

そこで **`~/.agents/skills/` を実体とし、`~/.claude/skills` と `~/.gemini/antigravity-cli/skills` からリンクを張る**。これで4ツールすべてが同じファイルを読む。二重管理は発生しない。

> Gemini CLI は 2026-06-18 に個人向けの提供が終わり、Antigravity CLI に移行した（[Google の告知](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)）。Antigravity CLI のスキルの場所は [移行ガイド](https://antigravity.google/docs/cli/gcli-migration) による。agy 1.4.7（Windows）で試したところ、`~/.agents/skills/` は直接読まれず、`~/.gemini/antigravity-cli/skills` にジャンクションを張ると読まれた（2026-10-25 確認）。開発側は「`.agents/skills/` はプロジェクト内専用」と答えており、未解決の issue は [google-antigravity/antigravity-cli#103](https://github.com/google-antigravity/antigravity-cli/issues/103)。対応されたらこのリンクは不要になる。

```mermaid
graph LR
    A["~/.agents/skills/<br/>（実体・Git管理対象）"] --> B[Codex]
    A --> D[GitHub Copilot]
    A --> E["~/.claude/skills<br/>（シンボリックリンク・Git管理外）"]
    E --> F[Claude Code]
    A --> G["~/.gemini/antigravity-cli/skills<br/>（シンボリックリンク・Git管理外）"]
    G --> C[Antigravity CLI]
```

リンクは環境ごとに1回張るだけ。リポジトリには含めない（後述）。

## ディレクトリ構成

```
~/.agents/
├── LICENSE                    ← このリポジトリ本体のライセンス（MIT）
├── README.md                  ← このファイル（人間向け運用手順）
├── AGENTS.md                  ← エージェント向け規約（実体）
├── CLAUDE.md                  ← AGENTS.md への参照のみ
├── tools/
│   ├── pack_skill.py          ← アップロード用の zip を作る
│   └── test_skill_audit_regressions.py ← スクリプトの回帰テスト
├── desktop-skills/            ← アップロード先のサンドボックス用に書き換えた版（後述）
├── upload/                    ← アップロード用の zip（m365/・claude-ai/・gemini/・chatgpt/）
├── vendor/
│   └── NOTICE.md              ← 外部から取り込むときの決まりと、取り込んだスキルの出典・ライセンス・改変の記録
└── skills/
    └── <skill-name>/
        ├── SKILL.md           ← 必須。frontmatter + 手順本文
        ├── references/        ← 大部の資料。索引経由で必要な分だけ読ませる
        ├── scripts/           ← 決定論的な処理。毎回同じ結果が必要なもの
        ├── assets/            ← 出力テンプレート
        ├── templates/         ← 同上（assets の別名として使っているスキルあり）
        ├── examples/          ← 出力例
        ├── evals/             ← 評価ケース（evals.json）。改修時の退行チェックに使う。claude.ai 用 zip には入れない
        ├── feedback.md        ← ユーザーの指摘ログ（markdown-doc・japanese-prose-polish のみ）。git 管理外で PC ごとに溜まる。書式は references/feedback-format.md
        ├── local/             ← git 管理外の資料置き場（cpp14-rule-reference のみ。骨組みだけコミット）
        └── LICENSE            ← 外部から取り込んだスキルのみ。元のライセンス全文（ルートの LICENSE とは別物）
```

`SKILL.md` 以外はすべて任意。ただし **SKILL.md から参照されないファイルは置かない**（検証スクリプトが孤児ファイルとして警告する）。

### 収録スキル

| スキル | 用途 | SKILL.md |
| --- | --- | --- |
| `markdown-doc` | 業務用 Markdown 文書を5種別の定型で作る。説明資料・ナレッジベース記事、業務手順書、ツール・スキル紹介（README 型）、生成AI活用のノウハウ記録、不具合報告書。種別を決めてから、その種別の資料だけを読む。環境構築はコピー1回で済むコマンドブロックを目指す。図は本文より先に構成案で決めて承認を取り、仕組み・流れ・対応を図で見せる（流れは mermaid、位置に意味がある図は drawio-diagram で draw.io）。mermaid 図はヘッドレス Chromium で描いて、線の突き抜け・ラベルへの重なり・決めた配色以外の色などをスクリプトで検査し、画像でも見る（全図を並べた一覧画像で）。ユーザーの指摘は feedback.md に記録し、反映は人が判断する | 114行 |
| `japanese-prose-polish` | AIくさい日本語を人間の文章に直す。31パターンを検出して書き換え（単発の兆候では直さず、人間が書いた細部は残す）、文書種別に応じて業務文書モード／個人発信モードを使い分ける。文書系スキルの最終工程から呼ばれる。ユーザーの指摘は feedback.md に記録し、反映は人が判断する（外部取り込み・MIT） | 166行 |
| `notion-api` | NotionをREST API（`NOTION_TOKEN`）経由で操作する基盤。DBスキーマ取得・クエリ・ページ作成・アーカイブ・Markdown→ブロック変換、Markdown エンドポイントでの読み書き（節の直下への追記を含む）、PC に置いたキャッシュを差分同期しての本文の全文検索（抜粋だけ返す）を標準ライブラリのみのスクリプトで行う。他のNotion系スキルの書き込み基盤 | 128行 |
| `notion-knowhow-page` | Notionの「DB_ノウハウまとめ」へノウハウ記事ページを投稿する。会話の知見の整理と既存Markdownの変換の両方に対応し、承認を得てから notion-api 経由で書き込む | 133行 |
| `notion-brain` | 第二の脳を Notion の「DB_第二の脳」（種別: 受信箱・リサーチ・日記・読書）に置き、保存・検索・追記・点検を行う。読み書きは notion-api の `notion_md.py`、本文の全文検索は `notion_grep.py` で行い、Notion MCP より少ないトークンで済ませる。使う PC は環境変数 `NOTION_BRAIN_DS` で決め、会社 PC には設定しない。人が読むページは要約 callout などの決まりで作り、読み戻して検証する。会話に出た体調・トレード・今日の学び・読んだ本は、候補表で承認を得た行だけ日記と読書ログに追記する | 104行 |
| `notebooklm` | 重い読み込み仕事をNotebookLMに外注してトークンを節約する。資料が3件以上、または合計1万字を超えそうなときに使う | 114行 |
| `last30days` | 直近30日の Reddit・X・YouTube・HN・Polymarket・Web の反応を横断して集め、出典つきで要約する。Python 3.12 以上が要る。API キーは `LAST30DAYS_ALLOW_API_KEYS=1` を明示したときだけ使い、リランキングは既定でローカル（外部取り込み・MIT） | 208行 |
| `nextdesign-cpp14-implementation` | Next Design の詳細設計から組込みC++14の関数設計と実装を構築。Doxygenコメント（retval の成立条件・sideeffect）を関数仕様の正本として書き切ってから実装し、レビューゲートと設計⇔宣言の機械突合で漏れを防ぐ。DEBUG/INFO/ERROR のログ出力方針を含む。単体テストは cpp14-unit-test スキルの担当 | 182行 |
| `nextdesign-extension` | Next Design の拡張機能を C# スクリプト（manifest.json + main.cs）か DLL（.NET SDK でビルド、Visual Studio 不要）で作る。最初にバージョンを、新規なら方式も尋ね、配置前に manifest とハンドラを公式の一覧に照らして機械検査してから、実機で動作確認する | 204行 |
| `cpp14-code-review` | 組込みC++14の既存コード・git差分のレビュー。規約違反をスキャナで機械抽出し、判断が要る観点に集中させる。指摘は台帳化し未クローズ残ゼロを機械判定する | 192行 |
| `cpp14-defect-analysis` | 動いているコードが期待どおり動かないときの原因究明。現象の確定をゲートにし、仮説を確度と切り分けコストで並べて1件ずつ検証、根本原因の確定・再発防止テストのRED確認・同種パターンの水平展開まで行う | 242行 |
| `static-analysis-triage` | CodeSonar / Helix QAC の大量指摘を修正・逸脱・誤検知に仕分ける。同種の指摘をフィンガープリントで束ねて代表1件で判断し、過去の判定を判定DBから再適用する。申請書Excelへの書き戻しと逸脱記録書の生成まで行う | 213行 |
| `cpp14-unit-test` | 組込みC++14の単体テストを GoogleTest で作る。ヘッダの Doxygen（@retval の成立条件・@sideeffect・@pre）から観点表を起こし、テスト実装・実行（最大3周）・カバレッジ・トレース検査まで行う。落ちたテストは弱めず、実装の不具合はユーザーに報告する | 168行 |
| `workflow-skill-architect` | スキルそのものの設計。ループ設計・DAG分解・状態管理・データ受け渡し契約まで含む。評価ケースを evals/ に残し、改修時に全件回して退行を確かめる。スキルなしとの比較と、発火率の測定（`run_trigger_eval.py`）の手順を持つ | 225行 |
| `skill-portfolio-audit` | スキル置き場の横断検査。description の200文字超過・発火競合・READMEとの乖離を機械検査し、競合候補を1組ずつ判定する。モデル更新時は本文監査モードで、古いモデル前提・過剰な強調・確認なしの危険操作を行単位で拾って見直し、退役判定モードでスキルなしでも足りるスキルを候補に挙げる | 207行 |
| `second-opinion` | ClaudeからCodex CLIへ、CodexからClaude Code CLIへ、指名があればどちらからもAntigravity CLI（Gemini）へ同じ問いを独立に投げ、相違点だけを最大2ラウンド反論させる。Antigravityは作業コピー上で答えさせ、元のディレクトリに書き込ませない。第三AIへの相談・委任は禁止。結果をリサーチフォルダに残す | 191行 |
| `youtube-member-summary` | YouTube動画（メンバー限定を含む）を要約してNotionの「DB_YouTube要約」に保存する。公開動画はNotebookLMにURL直接登録、メンバー限定はClaude in Chromeで字幕を抜いてから登録し、notion-api 経由で書き込む | 196行 |
| `implementation-plan-grill` | 実装計画・設計案を着工前に観点表で問い詰めて穴を潰す。汎用7観点＋組込み8観点で論点を台帳化し、調べて潰せないものだけ推奨回答つきで質問する。プランモードで計画を出す前のチェックリストとしても使う。要件書・議事録からは質問を立てて資料だけで自答し、根拠つきの Q&A 表を作る | 66行 |
| `ai-driven-dev` | 開発の目的を聞き取り、リポジトリを診断し、出典つきのカタログ（公式ガイド・調査・実践者の声、2026-11 時点）から AI駆動開発の進め方を提案してすり合わせ、その目的専用の開発スキルを生成する。作業はローカルで行いコミットしない。ユーザーのレビューの指摘と対応は `ai-dev/REVIEW_LOG.md` に記録し、未対応の残りはスクリプトで判定する。生成スキル用の部品としてレビュー記録とタスク台帳ループを持つ | 186行 |
| `session-handoff` | 作業セッションの状態をリポジトリ直下の HANDOFF.md 1枚に圧縮して次セッションへ引き継ぐ。再開時は実際のリポジトリ状態と突き合わせ、ズレていたら報告してから続行する | 61行 |
| `cpp14-rule-reference` | AUTOSAR C++14 / CERT C++ の規約をルール番号や違反内容から引き、番号・要旨・根拠・出典箇所を返す基盤。規約資料は git 管理外の local/ に置く（vendor/NOTICE.md 参照）。資料が無いときは、公開ページで確かめられる範囲だけを URL つきで返す | 95行 |
| `agents-md-advisor` | AGENTS.md を整える（CLAUDE.md は作らず、残っていれば AGENTS.md への統合を提案する）。未整備なら導入診断して AGENTS.md 草案・スキル候補・運用ルールの提案書に、整備済みなら監査して台帳化し1件ずつ判定を得てから適用する | 129行 |
| `ui-visual-verify` | Web 画面の見た目の指摘を、要素の合意→修正→同条件で再撮影→前後比較→ユーザー確認で1件ずつ閉じる。playwright-cli で撮影・計測し、指摘台帳の未クローズ残ゼロを機械判定する。新しい画面の設計判断は `ui-ux-pro-max`、撮影できない実機での確認は `manual-test-sheet` | 162行 |
| `reveal-file` | 生成した PDF・Excel などの成果物をエクスプローラー（macOS は Finder）で選択状態にして開く。`--editor` で VS Code に開くこともできる。OS ごとの差はスクリプトが吸収する | 59行 |
| `session-history-mining` | Claude Code / Codex / Antigravity CLI のセッション履歴を集計し、反復する依頼と指摘を拾って、既存スキルへの追記・常時ルール・新スキル候補・見送りに仕分ける。作るかどうかは提案で止める | 139行 |
| `ui-ux-pro-max` | UI を作る前に、画面の種類に合うスタイル・配色・フォント・UX ガイドライン・22スタック（WPF・WinUI を含む）の実装指針をローカルのデータから検索し、デザインシステムとして返す（外部取り込み・MIT） | 217行 |
| `manual-test-sheet` | エージェントが実行できない環境（実機・MT5 端末・VPS・テスター）での確認を ID 付きの確認シートでまとめて依頼し、スモーク先行で回して NG だけを直して再確認する | 104行 |
| `drawio-diagram` | 図の種類を問わず、人が後から直せる draw.io 形式（.drawio）で図を作る。UML の型に収まらない構成図・概念図も自由な配置で描ける。既定は .drawio を直接書き、分岐の多いフロー図・スイムレーン図・シーケンス図だけ spec.json から線の経路をスクリプトに決めさせて生成する。描く前に主役・流れの向き・並び・間隔・線の意味を決め、構造検査・SVG からの配置検査（線の重なり・文字のはみ出し・箱のずれ・不ぞろいな間隔など。指摘には直す量が付く）・PNG の書き出しを1つのコマンド（`verify.py`）で通して、画像を見て直す。人が手直しした図への追加・修正では、頼まれた所だけを変え、ほかの部品が変わっていないことも同じコマンドで確かめる。SVG・PDF にも書き出せ、大きな図の PNG が荒い・欠けるときは Edge か Chrome で撮り直す | 155行 |
| `interactive-machine-figure` | 目に見えない仕組みを、同じ動きをする実物の機械（列車・水桶・歯車など）に置き換え、スマホでも触って動かせる図を1つの HTML で作る。機械の案を3つ比べて選び、等角投影の部品を組み、暴走や時間切れのような失敗も触って起こせるようにする。横はみ出し・小さい字・隠れた番号札・宙で終わる線・ページのエラーは `verify.mjs` で検査し、見た目は別の目でレビューする。Node と Chrome か Edge だけで動き、外部へ通信しない（外部取り込み・MIT） | 105行 |
| `narrated-video` | 台本からナレーションを作り、音声の長さを正本にして Remotion の動画へ尺を合わせ、字幕つきの MP4 にする。解説動画、章ごとに3Dの世界を描く3D解説、ビートに合わせて動く告知・CM 動画を作る。3D解説は章の世界の Three.js コードを自分で書き、挿絵だけを agy（Antigravity CLI）の画像生成に1回の呼び出しでまとめて頼む（`agy_task.py`。API キー不要。agy の枠を節約するため準備でもモデルを呼ばない）。型チェックと静止画で確かめる。音声は Gemini TTS（感情を指示できる）か VOICEVOX（無料・ローカル）、3D 素材は Blender（2回で通らなければ Three.js）。Remotion の書き方は取り込んだ `remotion-best-practices` に従う | 201行 |
| `footage-edit` | 撮影済みの映像（話し手の撮影・画面録画・講話）を、プロの編集手法（Murch の6原則、無音とフィラーの詰め、パンチインと B ロールによるジャンプカットの処理、J/L カット）で切ってつなぐ。EDL を正本にして FFmpeg で書き出し、ラウドネス（配信先の目標値）と字幕（Netflix の規則）を機械判定し、境目の画像で自己検査してから試聴に回す | 219行 |
| `rea-video` | 他人の動画をショット単位に分解し、実写・AI生成・3D・コード描画などの判定、字幕・BGM・効果音の作り方、作り直し計画を出す。CLI（`rea-video`、pip）と ffmpeg が要る。外部 VLM（Gemini など）へは、ユーザーが送ってよいと言ったときだけ送る（外部取り込み・Apache-2.0） | 156行 |
| `threejs-game` | Three.js のブラウザゲームを作る・直す。短い設計メモ→遊べるループ→ビルド・キャンバス撮影・実入力での確認の順に進める。ジャンル・画風・規模は依頼に従い、雛形は任意（外部取り込み・MIT） | 126行 |
| `operate-pdf` | PDF のテキスト・表・画像の抽出、結合・分割・回転・透かし・暗号化、フォーム記入を行う。Word・Excel・PowerPoint の PDF 化とページの画像化（LibreOffice か MS Office で変換）も持ち、他のファイル系スキルの見た目確認に使われる | 127行 |
| `operate-excel` | Excel ブックを openpyxl で読む・作る・直す。構造の把握、数式の再計算とエラーセルの検出、編集前後の差分確認、PDF にしての見た目確認まで行う | 114行 |
| `operate-word` | Word 文書を python-docx で読む・作る・直す。A4・和文フォントの雛形、断片をまたぐ書式保持の置換（テキストボックス・脚注・全ヘッダーを含み、変更履歴付きの置換もできる）、コメント・変更履歴、PDF にしての見た目確認まで行う。長い文書は見出し一覧から節ごとに読む | 118行 |
| `operate-powerpoint` | PowerPoint を python-pptx で読む・作る・直す。16:9 化・和文フォント・テンプレート（.potx）のレイアウト利用、はみ出し・重なり・空の枠・あふれの疑いの検査、全スライドの画像確認まで行う。visual-pptx-slides で作ったデッキの更新はそちらに任せる | 118行 |
| `visual-pptx-slides` | 図解が主役のスライドを、構成案の承認→生成→機械検査と全スライドの画像確認の検証ループ（最大3周）で作る。見た目は紺の説明資料（theme: navy）の1種類で、仕組みを物の図（diagram_core）で描き、要点を補いたいスライドにだけ下に要点帯を置く。出力は .pptx が基本で、同じ図を SVG にもできる。文字のはみ出しと、線や箱との重なりは字幅から計算して検査する。納品物と検査結果を sha256 で突き合わせる。このスキルで作ったデッキの更新（スライドの修正・追加、PowerPoint で手直しされた版の取り込み）は、`diff_deck.py` で違いを出して build_deck.py に反映し、変えていないスライドが変わっていないことも確かめる。手直しされた pptx は、作り直しの前に別名で残す。社内テンプレート準拠や他で作った pptx の編集は `operate-powerpoint` | 180行 |
| `logical-communication` | まとまっていないメモや書き上がった説明文を、結論・根拠・裏付け（[事実][分析][例][推測][未] のラベル付き）の構造に組み立て、形をスクリプトで検査し、論理を L1〜L8 の観点表（だからテスト・裏付け・事実と推測・飛躍・別の説明の否定など）でレビューして、足りない分析を「何を調べれば埋まるか」の形で挙げる。文面は `japanese-prose-polish`、文書やスライドの形は `markdown-doc`・`visual-pptx-slides` に渡す | 99行 |
| `technical-research` | AUTOSAR・ISO 14229（UDS）・社内仕様などの技術調査を、主張1件ずつの台帳（区分: 要求・解釈・未確認）で進める。要求には原文の引用・版・章・要求 ID を付け、`verify_citations.py` で資料の本文（PDF・docx・xlsx）と突き合わせて、捏造引用・版や ID の取り違え・数値の写し間違いを ERROR にする。資料間・版間の矛盾を挙げ、結論・根拠・懸念点・推奨案・未確認一覧にまとめる。有料規格は渡されなければ未確認にし、記憶で要求を書かない | 119行 |

**表の行数は実測値。** `skill-portfolio-audit` が実体と突き合わせるので、スキルを直したらここも直す。

`skills/remotion-best-practices/` はこの表に載っていない。再配布の許諾が確認できない配布物で、リポジトリには含めていない（後述の「ライセンス」と [vendor/NOTICE.md](vendor/NOTICE.md) を参照）。

## セットアップ（新しい環境で）

### 1. クローン

```bash
git clone <このリポジトリ> ~/.agents
```

### 2. リンクを張る

**Windows（コマンドプロンプト）**

```bat
mkdir "%USERPROFILE%\.claude"
if not exist "%USERPROFILE%\.claude\skills" mklink /J "%USERPROFILE%\.claude\skills" "%USERPROFILE%\.agents\skills"
mkdir "%USERPROFILE%\.gemini\antigravity-cli"
if not exist "%USERPROFILE%\.gemini\antigravity-cli\skills" mklink /J "%USERPROFILE%\.gemini\antigravity-cli\skills" "%USERPROFILE%\.agents\skills"
```

`.claude` や `.gemini\antigravity-cli` が既にある場合、`mkdir` は「既に存在します」と出るが無視してよい。`if not exist` があるので、何度流しても既存のリンクやフォルダは壊さない。
**ただし `skills` が既に実フォルダとして存在すると、リンクは張られずに素通りする。** 中身を `.agents\skills` へ移してから空のフォルダを消し、もう一度流す。Antigravity CLI を使わない環境では後半の2行は要らない。
`mklink /J`（ジャンクション）は**管理者権限も開発者モードも要らない**。`mklink /D`（シンボリックリンク）はどちらかが無いと権限不足で失敗する。

**Linux / macOS / WSL**

```bash
[ -e ~/.claude/skills ] || ln -s ~/.agents/skills ~/.claude/skills
mkdir -p ~/.gemini/antigravity-cli
[ -e ~/.gemini/antigravity-cli/skills ] || ln -s ~/.agents/skills ~/.gemini/antigravity-cli/skills
```

> Antigravity CLI のリンクで全スキルが読まれることを実機で確かめたのは **Windows（agy 1.4.7、2026-10-25）だけ**。Linux / macOS でも同じ場所を読む前提で書いているが、未確認。

> VirtualBox 上の Ubuntu と Windows ホストの両方で作業する場合、ホームディレクトリは互いに独立しているため**両方で実行する**。

### 3. 確認

```bash
ls -la ~/.claude/skills                      # → skills -> .../.agents/skills と出れば成功
ls -la ~/.gemini/antigravity-cli/skills      # Antigravity CLI を使う場合。同上
```

Claude Code を起動し、上の「収録スキル」の一覧が出ることを確認する。Antigravity CLI は `agy` の中で `/skills` を打って確かめる。どちらも、すでに起動していた場合は再起動が必要。

### Notion を使わない PC（会社PCなど）

第二の脳は普通のフォルダで代用する（自宅 PC は Notion の DB_第二の脳。環境変数 `NOTION_BRAIN_DS` を会社 PC には設定しない）。**中身はその PC の外に出さない**（git で履歴を取るのはよいが remote は追加しない）。

1. 上の手順1でこのリポジトリを clone する。Codex はユーザー単位のスキルを `~/.agents/skills` から読む（導入先で一覧に出るか確認する）。シンボリックリンクを張れず Claude Code も使う場合は、`skills/` を `~/.claude/skills/` へコピーする
2. ワークスペースを作る（例 `~/brain`）。フォルダは `00_受信箱` `04_ノウハウ` `リサーチ`。直下に下の雛形で `AGENTS.md` を、`@AGENTS.md` の1行だけで `CLAUDE.md` を置く
3. `~/.codex/AGENTS.md` に、自宅と同じ「私について」「応答スタイル」「学習した指示」の節と、ワークスペースの場所を書く。Claude Code も使うなら `~/.claude/CLAUDE.md` は `@~/.codex/AGENTS.md` の1行にする。指示の正本を1本にするため

ワークスペースの `AGENTS.md` の雛形:

```markdown
# AGENTS.md

このフォルダは私の「第二の脳」。調べ物の結果と、試して分かったことを Markdown で溜める。

## 外に出さない

- ここの内容を社外のサービスへ送らない（Web 検索の語句、NotebookLM などへのアップロード、外部の AI への貼り付けを含む）。必要なときは先に確認する
- git の remote を追加しない

## フォルダの使い分け

| フォルダ | 入れるもの |
|---|---|
| `00_受信箱` | 分類に迷うもの、思いつきのメモ。判断がつかないときの既定の置き場 |
| `04_ノウハウ` | 自分で試して分かったこと（ツールの設定、仕事の手順、ハマりどころ）。1テーマ1ファイル、既存があれば追記 |
| `リサーチ` | 調べ物の結果。`YYYY-MM-DD_テーマ名.md`。結論・根拠・出典の3点を必ず書き、保存先のパスを伝える |

- 深い階層は作らない。迷ったら `00_受信箱`
- 書く前に関連ファイルを検索し、あれば本文でファイル名に触れる
```

## アップロードして使うスキル（claude.ai・M365 Copilot・Gemini・ChatGPT）

claude.ai（Web・デスクトップアプリ）、Microsoft 365 Copilot、Gemini アプリ、ChatGPT は、どれも SKILL.md 形式のスキルをアップロードして使える。リポジトリのファイルは読まないので、スキルを直したら手で上げ直す。どれも PC のファイルや手元の CLI に触れないサンドボックスで動くので、そのままでは止まるスキルだけを `desktop-skills/` に書き換えて置く。

- どのスキルをどこに載せるかは `desktop-skills/upload.json` が正本。同じ名前があれば `desktop-skills/` 側を zip にする
- `desktop-skills/<name>/` の name は `skills/` 側と同じにする。CLI 系は `desktop-skills/` を読まないので、発火が競合しない
- `skills/` 側を直したら、`desktop-skills/` 側に同じ直しが要るかを確かめる（手で追従させる）

| スキル | 置き場 | 書き換えた点 |
| --- | --- | --- |
| `visual-pptx-slides` | desktop-skills | 和文フォントの有無を `check_fonts.py` で調べて目視の範囲を変える。画像化は LibreOffice だけ。成果物と続きの材料（outline.md・build_deck.py）をダウンロードで渡し、更新のときは添付し直してもらう |
| `drawio-diagram` | desktop-skills | 構図の決め方・部品の見た目・検査・自動配置は CLI 版と同じファイル（ずれは回帰検査で見つける）。draw.io Desktop の代わりに `render_preview.py` で確認用の SVG・PNG を描き、`verify.py` が検査から PNG までを1コマンドで通す。成果物は .drawio（spec 経由なら spec.json も）。直すときは .drawio を添付し直してもらう |
| `markdown-doc` | desktop-skills | mermaid.min.js（v11、MIT）を同梱し、Python 版の Playwright でも描けるようにした。依存は既定で入れない |
| `workflow-skill-architect` | desktop-skills | 載せ先を最初に決め、`check_platform.py` で制約を検査し、`pack_desktop_skill.py` で zip にする。発火の確認は確認シート |
| `notion-brain` | desktop-skills | 読み書きを claude.ai の Notion コネクタか ChatGPT の Notion プラグインで行う（PC のスクリプトと全文検索キャッシュは使わない）。検索は DB に絞って件数と抜粋を小さくする。作業前の検索と終わりの保存提案は claude.ai の個人設定に貼る節で行う。ChatGPT の通常のチャットではスキルが読まれないので、`references/chatgpt-instructions.md` の文をカスタム指示に貼る |
| `japanese-prose-polish`・`implementation-plan-grill`・`logical-communication` | skills | なし（文章と標準ライブラリだけで動く） |
| `technical-research` | skills | なし（PDF は pypdf・pdfplumber など入っているもので読む。M365 は通信できないので、突き合わせる資料は添付してもらう） |

M365 Copilot のサンドボックスには和文フォントが無いことがある（2026-12-04、確認用の画像から日本語が消えた）。そのため書き換え版の図・スライド・mermaid の3本は、Noto Sans JP（JIS 第1・第2水準に絞った版、SIL OFL 1.1）を同梱し、和文フォントが無いときだけ `scripts/ja_font.py` が入れて使う。入れられなければ検査が終了コード 3 などで「文字は未確認」と返す。

載せないもの: operate-*（M365 はアプリの中の Copilot、claude.ai は組み込みの docx・pptx・xlsx・pdf と重なる）、コード系（Claude Code で使う）、手元の CLI・フォルダ・外部サービスが本体のもの。判断の経緯はプロジェクトの方針案（2026-12-04）にある。

**アップロード用の zip はリポジトリの `upload/` にコミットしてある。** clone した PC からそのまま上げられる。

```
upload/
├── m365/<name>.zip        ← M365 Copilot 用（SKILL.md が zip のルート）
├── claude-ai/<name>.zip   ← claude.ai 用（zip のルートに <name>/）
├── gemini/<name>.zip      ← Gemini アプリ用（SKILL.md が zip のルート。同梱フォントは入れない）
└── chatgpt/<name>.zip     ← ChatGPT 用（zip のルートに <name>/）
```

- M365 Copilot: Agents > More agents > Add の横の一覧 > Upload skill から1本ずつ上げる
- claude.ai: Customize > Skills > 「+」> Upload a skill から1本ずつ上げる。同名のスキルがあれば先に削除する（上げ直したときの挙動が保証されていない）。初回だけ Settings > Capabilities で「Code execution and file creation」を ON にする（Team / Enterprise は Organization settings で Owner が有効化する）。上げたスキルが使えるのは自分のアカウントだけで、チーム全体へ配るには Team / Enterprise の Owner が組織向けに配置する
- Gemini アプリ: スキル画面からアップロードする。スクリプト入りのスキルは Task モードでだけ動く（Chat モードではブロックされる）。Task モードには python-pptx・LibreOffice・Pillow・Chromium・Node・和文フォントがあり、Python 版 Playwright と PyMuPDF は無く、通信は無い（2026-12-06 実機）。同梱フォントの字の一覧（`*.chars.txt`）が入っているとセキュリティスキャンで失敗するので、`--target gemini` はフォントの2ファイルを外す。`.cjs`・`.mjs` もファイル形式で弾かれるので外す（markdown-doc の mermaid 描画は Python 版の経路になるが、Gemini には Python 版 Playwright が無いので図の検査はできない。2026-12-06 実機で確認）
- ChatGPT: デスクトップアプリの Skills からアップロードする。スキルが読まれるのは Work モードだけ（Chat モードでは読まれない）。python-pptx・LibreOffice・Chromium・和文フォントがあり、通信は無い（2026-12-06 実機）。notion-brain は Notion プラグインで読み書きする（プラグインのツール名は未確認なので、名前ではなく働きでツールを選ばせている）。通常のチャットで読まれないことは 2026-12-26 にも確かめた

載せているスキル（`skills/` か `desktop-skills/`）を直したら、作り直してスキルと一緒にコミットする。zip の中の時刻は固定しているので、中身が変わらなければ zip も変わらない。

```bash
python tools/pack_skill.py --upload
```

M365 の分は制約（name の形式、本文 20,000 字未満、階層3、350 ファイル、受け付ける拡張子）を検査し、拡張子の無い LICENSE・NOTICE には .txt を付けて入れる。

upload.json に載せていないスキルを試すときは、`python tools/pack_skill.py skills/<name>` で `dist/<name>.zip` に出す。`dist/` は `.gitignore` 済みで、コミットしない。

## スキルを追加する

1. **設計する** — `workflow-skill-architect` スキルを使う。「〇〇するスキルを作りたい」と言えば発火する。ループの終了条件、フェーズの依存関係、状態管理、データ受け渡しを最初に決めるのがこのスキルの仕事。
2. **`skills/<name>/SKILL.md` を作る** — ハマりどころは次の2つだけ。
   - **`name` はディレクトリ名と完全一致させる。** ずれるとエラーも出ずに読み込まれない。
   - **`description` には「何をするか」と「いつ使うか」の両方を書く。** これがエージェントがスキルを使うか判断する唯一の材料。「レビューの手順」だけでは発火せず、「レビュー依頼のときに使用する」まで書いてはじめて拾われる。
   - **`description` は200文字以内。** claude.ai の上限で、超えると `validate_skill.py` が ERROR、`pack_skill.py` が終了コード1で止まる。
3. **検証する** — 後述の `validate_skill.py` を通す。
4. **発火を確認する** — 新規セッションを立て、想定する言い回しで実際に呼ばれるか試す。既存セッションでは読み込まれない。
5. **「収録スキル」の表に足してコミットする** — 1スキル1コミット。

## スキルを改善する

うまく動かないときの切り分け。

| 症状 | 疑うところ | 直し方 |
| --- | --- | --- |
| 発火しない | `description` | 「いつ使うか」を具体的な依頼文言で追記する。「明示的な言及がなくても使う」の類の定型句は足しても効かない |
| 意図しない場面で発火する | `description` | 対象範囲を狭める。競合するスキルがあれば使い分けを明記する |
| 手順を飛ばす | 本文の構造 | フェーズごとに**完了条件**を判定可能な形で書く。「確認する」ではなく「一覧を提示し確認を得たこと」 |
| 想定外時に強引に前進する | 本文の構造 | **戻り条件**を書く。「一覧にないファイルが必要になったらフェーズ1に戻る」 |
| 抜け道を使う | 本文の構造 | **禁止事項**を書く。「テストを削除・スキップして通すことは禁止する」 |
| 結果がぶれる | 処理の置き場所 | 集計・パースなど間違いようがあってはいけない処理は `scripts/` に逃がし、判断だけをエージェントに任せる |
| コンテキストを圧迫する | ファイル構成 | 本文500行を超えたら `references/` に分割し、SKILL.md からは索引として参照する |

`feedback.md` があるスキル（markdown-doc・japanese-prose-polish）は、使っている最中に受けた指摘がそこに溜まっている。数件たまったら「指摘を反映して」と頼むと、未判定の記録を1件ずつ採否の案つきで出してくる。採用した分だけ直し、evals で退行を確かめる。指摘を受けるたびにスキルを自動で書き換えないのは、1回限りの好みが一般ルールとして残り、ルール同士が矛盾していくのを防ぐため。`feedback.md` は仕事の文書の言い回しが入りうるので git 管理外にしており、PC ごとに別々に溜まる。反映はその PC で頼む。

> **確実な強制はできない。** スキルは「そう振る舞いやすくする」仕組みであって、従うかどうかは最終的にモデルの判断に委ねられる。コミット前の静的解析のような**例外なく必ず通したいゲートは hooks や CI で実装する**。スキルは品質の底上げには効くが、保証はしない。

## 検証

```bash
python skills/workflow-skill-architect/scripts/validate_skill.py skills/<name>
```

| 終了コード | 意味 |
| --- | --- |
| 0 | 合格（WARN のみの場合も0だが、内容は表示される） |
| 1 | ERROR あり。修正するまでコミットしない |
| 2 | 引数の指定ミス、ディレクトリが無い |

検査するのは2系統。

- **仕様適合** — frontmatter の許可キー（`name` / `description` / `license` / `allowed-tools` / `metadata` / `compatibility`）、`name` の kebab-case と64文字以内、`description` の山括弧禁止と1024文字以内
- **構造** — `name` とディレクトリ名の一致、`description` の200文字以内（超過は ERROR）、リンク切れ、孤児ファイル、SKILL.md 500行以内、`scripts/` の使い方が文書化されているか、`evals/evals.json` の形式（ある場合のみ。不備は WARN）

依存は標準ライブラリのみ。Claude Code 以外の環境にそのまま持ち出せる。

### 評価ケース（退行チェック）

`skills/<name>/evals/evals.json` に、そのスキルへの代表的な依頼と合否基準を 3〜5 件置く（形式は `skill-creator` と同じ）。スキルを直したら全ケースを回し、前回合格のケースが落ちていないことを確かめる。全スキルに一斉には作らず、そのスキルを次に直すときに作る。手順は `workflow-skill-architect` のステップ7と「改修時の入口」。

> **合格 = 良いスキル、ではない。** 機械判定できない項目（description の押しの強さ、ループに成功条件・上限・諦め条件がそろっているか、並列枝の担当範囲が重複していないか、初見のエージェントが推測を挟まず実行できるか）は対象外。これらは `skills/workflow-skill-architect/references/review-checklist.md` を目視で当てる。

### 回帰テスト（スクリプト）

`scripts/` か `tools/` を直したら回す。直した不具合（検査の誤合格、途中失敗、データの消失など）を、入力ごとテストに残してある。

```bash
python tools/test_skill_audit_regressions.py -j 4          # 全部。1〜2分
python tools/test_skill_audit_regressions.py DrawioTests   # 1クラスだけ
```

終了コードは 0（全件成功）/ 1（失敗あり）。どのスキルがどのクラスかは、ファイルの冒頭の対応表にある。外部への通信は全てモックで、鍵も要らない。Office・PDF・スライド・動画のクラスは openpyxl・python-docx・python-pptx・pypdf・ffmpeg などが、一部は LibreOffice か MS Office・draw.io デスクトップ版が要り、無ければスキップする。

## 命名・粒度の規約

- **命名**: kebab-case。`<動詞>-<対象>`（`review-checklist`）か `<対象>-<成果物>`（`markdown-doc`）。
- **本文の長さ**: SKILL.md は500行以内。超えたら `references/` に分割し、索引として参照する。
- **粒度**: 1スキル1目的。大きなワークフローは役割ごとの小さなスキルに分解し、進行役スキルは「どの順で何を呼ぶか」だけを持つ。個々の判断基準は各スキルに閉じ込める。こうするとレビュー観点を直したいときに `review-checklist` だけを直せばよくなる。
- **記述言語**: 日本語。`description` も含めて英語併記はしない。以前は他ツールでの発火精度のため併記していたが、日本語でしか依頼しないなら重複するだけでコンテキストを食う。英語で依頼する運用に変えるか、description を語句一致で絞り込むツールを使い始めたら見直す。

## Git 運用

- **1スキル1コミット。** レビュー時に差分が1系統で済む。
- コミットメッセージ例
  - `add: <skill-name> スキルを追加`
  - `fix: <skill-name> の description を修正`
  - `docs: README に検証手順を追記`
- **シンボリックリンクはコミットしない。** `~/.claude/skills` は各環境でローカルに張るもので、リポジトリの管理対象外。

## チーム展開への移行

個人用スキルが「これはチームでも使える」と思えるレベルになったら、プロジェクトリポジトリ側に移す。

1. `~/.agents/skills/<name>/` を `<リポジトリ>/.agents/skills/<name>/` にコピーし、リポジトリにコミットする。
2. リポジトリの `.gitignore` に次を追加する。

   ```gitignore
   .claude/skills
   ```

3. Claude Code を使うメンバーは各自ローカルでリンクを張る（リポジトリルートで実行）。

   **Windows（コマンドプロンプト）**

   ```bat
   mkdir .claude
   if not exist ".claude\skills" mklink /J ".claude\skills" ".agents\skills"
   ```

   **Linux / macOS / WSL**

   ```bash
   mkdir -p .claude
   ln -s ../.agents/skills .claude/skills
   ```

**シンボリックリンクをコミットしてはいけない。** Windows でチェックアウトするとリンクが実体化されず、リンク先のパスが書かれただけのテキストファイルになる。`core.symlinks` と開発者モードで回避はできるが、メンバー全員の環境に依存するため運用に乗らない。

リポジトリに含める実体は `.agents/skills/` の1箇所だけにする。OS を問わずチェックアウトでき、差分も1系統で済む。

## トラブルシューティング

| 症状 | 原因 | 対処 |
| --- | --- | --- |
| スキルが一覧に出ない | `name` とディレクトリ名が不一致 | 一致させる。エラーは出ないので気づきにくい |
| 同上 | リンクが切れている | `ls -la ~/.claude/skills` で参照先を確認。壊れていれば張り直す |
| 同上 | セッションを再起動していない | Claude Code を再起動する。スキルは起動時に列挙される |
| 同上 | frontmatter が壊れている | `validate_skill.py` を通す |
| Antigravity CLI でだけスキルが出ない | `~/.gemini/antigravity-cli/skills` のリンクが無い。Antigravity CLI は `~/.agents/skills` を直接読まない | セットアップ手順2の Antigravity CLI の行を流す。`skills` が実フォルダになっていたら中身を移してから張り直す |
| 意図しない場面で発火する | `description` が広すぎる | 対象範囲を絞る |
| 手順を飛ばす | 完了条件がない | 完了条件を判定可能な形で書く。必須ゲートは hooks / CI で担保する |
| Windows でリンクが作れない（権限不足） | `mklink /D` を開発者モード無効の環境で実行した | `mklink /J` で作り直す。権限なしで作れる。リンク先の相対パスは実行した場所から数える（`/D` と違う）ので、セットアップのコマンドをそのまま使う |
| Ubuntu 側でスキルが見えない | ホームディレクトリが別 | VM とホストは独立しているので、両方でセットアップを実行する |

## 仕組み（なぜ増やしても重くならないか）

段階的情報開示（Progressive Disclosure）により、起動時に読まれるのは `name` と `description` だけ。本文が読まれるのは実際に使うときだけで、`references/` はさらに参照された瞬間まで読まれない。全スキル分の description は毎セッションの固定費になるので、**200 文字以内に収め、名指しの振り分けは取り違えが実際に起きる相手だけに絞る**。

だから**資料が何千行あってもコンテキストのコストはかからない**。本文を500行以内に保ち、長い資料を `references/` に逃がすのが推奨されるのはこのため。

### CLAUDE.md / AGENTS.md との使い分け

| | 読み込まれるタイミング | 向いている内容 |
| --- | --- | --- |
| CLAUDE.md / AGENTS.md | 常時 | 前提。使用言語、ディレクトリ構成、守るべき規約 |
| Agent Skills | 必要なときだけ | 作業手順。レビュー、テスト生成、ドキュメント作成 |

常に知っておいてほしい「事実」は AGENTS.md に、特定の場面でだけ従ってほしい「手順」は Skills に置く。**AGENTS.md の一節が説明ではなく手順書に育ってきたら、それはスキルに切り出すタイミング。**

## ライセンス

このリポジトリ本体は **MIT**（ルート直下の [LICENSE](LICENSE)）。自作スキル・`tools/`・ドキュメントが対象で、自由に使ってよい。

ただし**リポジトリ全体が一律 MIT ではない**。スキル単位で次のとおり分かれる。

| 対象 | 適用されるライセンス |
| --- | --- |
| 自作スキル、`tools/`、README・AGENTS.md | ルートの `LICENSE`（MIT / Copyright (c) 2026 SuperPyonchiX） |
| `skills/ui-ux-pro-max/` | `skills/ui-ux-pro-max/LICENSE`（MIT / Copyright (c) 2024 Next Level Builder）。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `skills/interactive-machine-figure/` | `skills/interactive-machine-figure/LICENSE`（MIT / Copyright (c) 2026 Ryan）。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `skills/threejs-game/` | `skills/threejs-game/LICENSE`（MIT / Copyright (c) 2026 Majid Manzarpour）。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `skills/japanese-prose-polish/` | `skills/japanese-prose-polish/LICENSE`（MIT / Copyright (c) 2025 Siqi Chen、Copyright (c) 2026 SuguruKun_ai）。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `skills/rea-video/` | `skills/rea-video/LICENSE`（Apache-2.0 / Copyright 2026 JuneYaooo）と同梱の `NOTICE`。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `skills/last30days/` | `skills/last30days/LICENSE`（MIT / Copyright (c) 2026 Matt Van Horn）。同梱の `scripts/lib/vendor/bird-search/` は自身の LICENSE（MIT / Copyright (c) 2025 Peter Steinberger）。**こちらが優先**し、ルートの LICENSE では上書きされない |
| `desktop-skills/markdown-doc/assets/` の `mermaid.min.js` | MIT / Copyright (c) 2014 - 2022 Knut Sveidqvist。全文は同じフォルダの `mermaid-LICENSE.txt` |
| `desktop-skills/` の3スキルの `assets/fonts/`（Noto Sans JP のサブセット） | SIL Open Font License 1.1 / Copyright 2014-2021 Adobe。全文は同じフォルダの `NotoSansJP-OFL.txt` |
| `skills/remotion-best-practices/`、`skills/cpp14-rule-reference/local/` | **リポジトリに含めていない。** 再配布の許諾が無いため `.gitignore` で除外している。出典と再取得の手順は [vendor/NOTICE.md](vendor/NOTICE.md) |

スキルディレクトリに `LICENSE` があれば、そのスキルについてはそちらが正本。無ければ、上の表に挙げた同梱物を除いてルートの MIT が適用される。

## 参考

- [Agent Skills とは（Notion）](https://rhinestone-bamboo-492.notion.site/Agent-Skills-3b52ccbf51c2802e90eccc959bb27d4c) — この構成の出典
- [Agent Skills 公式サイト](https://agentskills.io/)
- [Agent Skills 仕様書](https://agentskills.io/specification)
- [Claude Code — Extend Claude with skills](https://code.claude.com/docs/en/skills)
- [GitHub Docs — Adding agent skills for GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills)
- [OpenAI — Codex skills](https://developers.openai.com/codex/skills/)
