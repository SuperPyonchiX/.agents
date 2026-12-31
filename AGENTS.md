# AGENTS.md

## このリポジトリについて

Agent Skills（`SKILL.md`）の**実体置き場**であり、アプリケーションコードではない。
成果物は Markdown とそれを補助するスクリプトで、ビルドは無い。スクリプトには回帰テストがある（「変更後に必ず実行すること」）。

```
skills/<skill-name>/SKILL.md   ← 各スキルの本体
```

`~/.claude/skills` はここへのシンボリックリンク。**リンク自体をこのリポジトリに追加しないこと。**

## 最重要

**スキルを新規作成・改修するときは、必ず `workflow-skill-architect` スキルを使う。**
「SKILL.md を書いて」「このワークフローをスキル化して」に加え、複数ステップ・反復・並列処理を伴う作業を再利用可能にしたい、という話が出た時点で該当する。「スキル」という語が明示されていなくても使う。

## SKILL.md の規約

- frontmatter に置いてよいのは `name` / `description` / `license` / `allowed-tools` / `metadata` / `compatibility` のみ。基本は `name` と `description` の2つ。
- **`name` はディレクトリ名と完全一致させる。** kebab-case、64文字以内。ずれると読み込まれず、エラーも出ない。
- **`description` には「何をするか」と「いつ使うか」を両方書く。** 発火判断の唯一の材料であり、「いつ使うか」がないと拾われない。1024文字以内、山括弧は使わない。
- **`description` は 200 文字以内にする。** claude.ai（WEB版）の上限で、全スキル分が毎セッション読み込まれる固定費でもある。超えると `validate_skill.py` が ERROR にする。「〜といった話が出たら明示的な言及がなくても使う」の類の定型句は書かず「〜で使う」で止める。他スキルへの名指しは、実際に取り違えが起きる相手だけに1文で書く。
- 本文は500行以内。超えたら `references/` に分割し、SKILL.md からは索引として参照する。
- **`metadata.web-description`（CLI 用と WEB 用で description を分ける旧方式）は使わない。** アップロード用の zip にも SKILL.md をそのまま入れる。
- 指示は命令形で書く。完了条件は判定可能な形にする（「確認する」ではなく「一覧を提示し確認を得たこと」）。想定外時の戻り条件と、抜け道を塞ぐ禁止事項も書く。

## ファイル配置の規約

| ディレクトリ | 用途 |
| --- | --- |
| `references/` | 大部の資料。SKILL.md から索引として参照し、必要なものだけ読ませる |
| `scripts/` | 決定論的な処理。毎回同じ結果でなければ困るものはここに逃がす |
| `assets/` `templates/` | 出力テンプレート。構造を厳密に維持させる用 |
| `examples/` | 出力例 |

- **SKILL.md から参照されないファイルを置かない。** 孤児ファイルは検証で警告になる。
- `scripts/` にファイルを追加したら、呼び出し方と終了コードの意味を SKILL.md か `references/` に必ず書く。

## 移植性の規約

このリポジトリのスキルは Claude Code 以外（Codex / Antigravity CLI / Copilot）でも使う前提。
**Claude Code 独自拡張（frontmatter の `context: fork` などによるサブエージェント実行、動的コンテキスト注入、呼び出し制御）は使わない。**
標準仕様の範囲（`scripts/` `references/` `assets/` の同梱）に留める。

本文に自然文で「この工程はサブエージェントに渡す」と書くのは独自拡張に当たらず、使ってよい。
ただし委任を指示するのはレビューの工程だけにし、使えない環境での代わり方を併記する（Codex は委任の
指示が無いと分割しない。書き方は `workflow-skill-architect` の `references/graph-engineering.md`）。

スクリプトが**特定のディレクトリ配置を前提にしない**ことは必須。スキルディレクトリからの相対パスと
引数で受け取ったパスだけで動くようにする。

外部パッケージは使ってよい。標準ライブラリで無理なく書ける処理をわざわざ外部パッケージに頼る必要は
ないが、`openpyxl` のように**自前実装すると検証コストのほうが高くつく領域では素直に使う**。
条件は次の3つ。

- 依存するパッケージ名を SKILL.md の「スクリプト」節に明記する
- import に失敗したら**終了コード 2 で止め、導入方法を案内する**。黙って落ちない
- 広く使われている単機能のパッケージに限る。フレームワークや、特定サービスに紐づくものは避ける

依存が無いスクリプトと有るスクリプトが混在してよい。**依存を1本のスクリプトに閉じ込められるなら
そうする**（`static-analysis-triage` は Excel I/O の2本だけが `openpyxl` に依存し、クラスタリングと
検査は標準ライブラリのみで動く）。こうしておくと、パッケージを入れられない環境でも一部が使える。

## ライセンス

リポジトリ本体は **MIT**（ルート直下の `LICENSE`）。自作スキル・`tools/`・ドキュメントがこれでカバーされる。

- **自作スキルに `license:` frontmatter や個別の `LICENSE` を置かない。** ルートの LICENSE で足りる。`license:` は取り込んだスキル専用のキーとして扱う
- `skills/<name>/LICENSE` があるスキルは**そちらが正本**。ルートの LICENSE では上書きされない

## 外部から取り込んだスキル（vendoring）

**このリポジトリは公開されている。** コミットはそのまま再配布になるので、取り込む前に**まずライセンスを確認する**。

| 元のライセンス | 扱い |
| --- | --- |
| MIT / BSD / Apache-2.0 | **コミットしてよい。** 下の3点を揃える |
| GPL 系 | **取り込まない。** このリポジトリ全体に波及する |
| **無い / 不明 / 許諾を確認できない** | **コミットしない。** `.gitignore` で除外し、手元にだけ置く |

ライセンスが明示されていない配布物（動画特典、有料note、社内共有物など）は、**黙って公開扱いにしない**。
既定の著作権が働くので再配布の許諾は無い。コミットしたければ先に配布者へ確認する。

コミットしてよいものは、**次の3点をコミットと同時に揃える**。片方だけ先に入れない。

1. `skills/<name>/LICENSE` に**元のライセンス全文をそのまま**置く（著作権表示の行を含む）。書き換えない
2. SKILL.md の frontmatter に `license: <SPDX識別子>`（例 `license: MIT`）
3. `vendor/NOTICE.md` に出典URL・取得時のコミットハッシュ・取得日・改変の有無を記録する

MIT / BSD / Apache-2.0 の条件は著作権表示とライセンス全文を残すことだけで、**表示を落としたまま置いておくほうが規約違反に近い**。取り込むこと自体をためらう必要はない。

コミットしないものも `vendor/NOTICE.md` には記録する。**出典と再取得の手順が残っていないと、新しい環境で復元できない。**

- **`license:` に確認していない値を書かない。** 分からないならキーごと書かない。誤った表記は無表記より悪い
- `pack_skill.py` はスキルディレクトリを `rglob` で丸ごと zip に入れるので、`LICENSE` は claude.ai 配布物にも自動で同梱される。除外設定を足さないこと
- **改変してよい。** ただし移植性の規約は取り込んだスキルにも適用する。Claude Code 独自拡張（`agents/` のサブエージェント定義など）は `references/` の手順へ移し替えてから取り込む
- **記述言語の規約（日本語）は取り込んだスキルの本文には適用しない。** 上流との差分を無用に増やす。ただし `description` だけは日本語で書く。発火は日本語の依頼で起きる

## desktop-skills/（アップロード用の書き換え版）

- `skills/` のスキルを claude.ai・M365 Copilot・Gemini・ChatGPT のサンドボックス（PC のファイル・手元の CLI に触れない。claude.ai 以外は通信もインストールも不可）で動かすために書き換えた版を置く。書き換えが要らないものは置かず、`skills/` から直接 zip にする
- `name` とディレクトリ名は `skills/` 側と同じにする。description は200文字以内（どの載せ先にも通る）
- `skills/` 側を直したら、`desktop-skills/` 側に同じ直しが要るかを確かめる
- `upload/` のアップロード用 zip に入っているスキル（`desktop-skills/upload.json`）を直したら、`python tools/pack_skill.py --upload` で作り直して同じコミットに入れる
- `scripts/ja_font.py` と `assets/fonts/`（同梱の和文フォント）は drawio-diagram・visual-pptx-slides・markdown-doc に同じものを置いている。直すときは3か所をそろえる
- 検証は `validate_skill.py` に加えて `python desktop-skills/workflow-skill-architect/scripts/check_platform.py desktop-skills/<name> --target all` を通す

## 変更後に必ず実行すること

```bash
python skills/workflow-skill-architect/scripts/validate_skill.py skills/<name>
```

終了コード0（合格）になるまで直す。**ERROR が残ったままコミットしない。**

`scripts/` か `tools/` を直したら、回帰テストを終了コード0にする。どのスキルがどのクラスかは、ファイルの冒頭の対応表にある。

```bash
python tools/test_skill_audit_regressions.py <クラス名>   # 直したスキルの分
python tools/test_skill_audit_regressions.py -j 4         # 全部（約1分）。コミットの前に1回
```

直した不具合は、入力ごとテストに足す。SKILL.md の行数や動きが変わったら、README の「収録スキル」の表も直す（ずれは `skill-portfolio-audit` が出す）。

`skills/<name>/evals/evals.json` があるスキルを直したら、**全ケースを回して前回合格のケースが落ちていないこと**を確かめる（退行チェック）。無いスキルを直すときは、今回直す振る舞いをケースにして作る。手順は `workflow-skill-architect` の「改修時の入口」。

合格は「機械判定できる不備がゼロ」という意味でしかない。主観項目は
`skills/workflow-skill-architect/references/review-checklist.md` を目視で当てる。

## 記述言語

日本語。`description` も含めて日本語のみで書く。

**英語併記はしない。** 他ツールでの発火精度のために許容していたが、依頼を日本語でしか出さないなら
日本語部と重複するだけで、発火に寄与しない。英語で依頼する運用を始めるとき、または description を
語句一致で絞り込むツールを使い始めるときに、この方針を見直す。

## コミット

- 1スキル1コミット。
- メッセージは `add: <skill-name> スキルを追加` / `fix: <skill-name> の description を修正` / `docs: ...` の形式。
- シンボリックリンクをコミットしない。Windows でチェックアウトすると実体化されず壊れる。

## 人間向けの運用手順

セットアップ、トラブルシューティング、アップロード、チーム展開への移行手順は `README.md` にある。必要なときに読む。
