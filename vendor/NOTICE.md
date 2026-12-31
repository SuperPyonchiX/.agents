# 外部から取り込んだスキル

`skills/` にある**他者が著作権を持つスキル**の出典と扱いを記録する。
追加・更新・削除したら必ずここも直す。

**このリポジトリは公開されている。** 再配布を許可されていないものはコミットしない。
リポジトリ本体は MIT（ルート直下の `LICENSE`）だが、**ここに挙げたものはその対象外**で、それぞれ元のライセンスに従う。

LICENSE の SHA-256 は、git に入っている中身（改行は LF）の値。Windows の作業コピーは改行が違うので、`git cat-file blob HEAD:<パス> | sha256sum` で測る。

## 取り込みの決まり

コミットはそのまま再配布になるので、取り込む前に**まずライセンスを確認する**。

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
3. このファイルに出典URL・取得時のコミットハッシュ・取得日・改変の有無を記録する

MIT / BSD / Apache-2.0 の条件は著作権表示とライセンス全文を残すことだけで、**表示を落としたまま置いておくほうが規約違反に近い**。取り込むこと自体をためらう必要はない。

コミットしないものもこのファイルには記録する。**出典と再取得の手順が残っていないと、新しい環境で復元できない。**

- **`license:` に確認していない値を書かない。** 分からないならキーごと書かない。誤った表記は無表記より悪い
- `pack_skill.py` はスキルディレクトリを `rglob` で丸ごと zip に入れるので、`LICENSE` は claude.ai 配布物にも自動で同梱される。除外設定を足さないこと
- **改変してよい。** ただし AGENTS.md の移植性の規約は取り込んだスキルにも適用する。Claude Code 独自拡張（`agents/` のサブエージェント定義など）は `references/` の手順へ移し替えてから取り込む
- **AGENTS.md の記述言語の規約（日本語）は取り込んだスキルの本文には適用しない。** 上流との差分を無用に増やす。ただし `description` だけは日本語で書く。発火は日本語の依頼で起きる

## コミットしているもの

ライセンスが再配布を許可しており、`skills/<name>/LICENSE` に全文を同梱しているもの。

### ui-ux-pro-max

| | |
|---|---|
| 出典 | https://github.com/nextlevelbuilder/ui-ux-pro-max-skill （`.claude/skills/ui-ux-pro-max/`） |
| ライセンス | MIT（Copyright (c) 2024 Next Level Builder）。全文は `skills/ui-ux-pro-max/LICENSE` |
| 取得時のコミット | `823b0a14d3539b5d78c0efb614426a4fab5983ec`（2026-09-26） |
| 取得日 | 2026-09-27 |
| 改変 | **あり**（下記） |

取り込んだのは `SKILL.md`・`data/`・`references/`・`scripts/` の `core.py` `design_system.py` `reasoning_contract.py` `search.py` だけ。
本文の記述言語は英語で保持し、実行パスと内部モジュールの説明を改変している。

- 本文中のスクリプト呼び出し11箇所を `python "${CLAUDE_PLUGIN_ROOT}/.claude/skills/ui-ux-pro-max/scripts/search.py"` から `python scripts/search.py` に置き換えた（Claude Code プラグイン専用の変数と配置前提を外すため。AGENTS.md の移植性の規約）。データの場所はスクリプト自身の位置から解決されるので、実行ディレクトリには依存しない
- `description` を日本語に差し替えた。上流は英語のみで 497 文字あり、日本語の依頼での発火と常駐コストの両面で合わないため。あわせて `ui-visual-verify` との棲み分けを1文追加
- `license: MIT` を追加。2026-10-03 に `description` を200文字以内へ短縮し、一時期置いていた `metadata.web-description` を削除した
- 除外: `scripts/tests/`（上流の開発用テスト）、`scripts/validate_data.py`（上流のデータ保守用）。どちらも SKILL.md から参照されない。上流リポジトリの他スキル（banner-design・brand・design・design-system）、`cli/`、`.claude-plugin/` も取り込んでいない
- 2026-10-03に呼び出し例を実体ディレクトリの絶対パスへ統一し、同梱されないREADMEへの参照と空のWorkflow見出しを除いた。`core.py` `design_system.py` `reasoning_contract.py` は内部モジュールとして用途を明記し、個別CLIとは扱わない
- `references/pro-rules.md`・`references/quick-reference.md` の先頭に目次を足した（2026-12-06）

**更新するとき**: 上流を clone し、上の範囲だけをコピーし直してから改変を当て直す。`grep CLAUDE_PLUGIN_ROOT skills/ui-ux-pro-max/SKILL.md` が0件になることを確かめる。

### threejs-game

| | |
|---|---|
| 出典 | https://github.com/majidmanzarpour/threejs-game-skills （`skills/threejs-game-director/` `skills/threejs-gameplay-systems/` `skills/threejs-qa-release/`） |
| ライセンス | MIT（Copyright (c) 2026 Majid Manzarpour）。全文は `skills/threejs-game/LICENSE` |
| 取得時のコミット | `e5f301d548bb18c530afbece78cd25082f4cda9c`（2026-09-05） |
| 取得日 | 2026-09-27 |
| 改変 | **あり**（下記） |

上流は9本のスキル群。そのうち3本を1本のスキルにまとめ直した。

- `SKILL.md` は日本語で書き直した。上流3本の手順（設計メモ・遊べるループ優先・検証）を残し、「premium」基準と視覚スコアカード、エビデンス manifest と `check_evidence.py`、並列の作業分担は外した。ジャンル・画風・規模を押し付けないため
- そのまま取り込んだもの: `assets/threejs-vite-game/`（雛形。撮影スクリプト `inspect-threejs-canvas.mjs` を含む）、`scripts/create_threejs_game.py`、`references/` の6本（gameplay-systems の game-feel・genre-design・physics-engine-selection、qa-release の playtest-bot・release-checks・visual-test-harness）
- `references/` は、削った部分を指す3行を書き換え（release-checks の premium スコアカード、visual-test-harness の director の manifest、genre-design の SKILL.md 見出し名）、`game-feel.md`・`physics-engine-selection.md` の先頭に目次を足した（2026-12-06）
- qa-release の `scripts/inspect-threejs-canvas.mjs` は雛形内のものと同一なので、雛形側だけを残した
- 取り込んでいない: director・gameplay-systems・qa-release 以外の6本（3D・画像・音声の生成は有料 API 前提、画質・UI・デバッグは参考資料）、director の `references/`・`scripts/`、各スキルの `agents/openai.yaml`、上流リポジトリの `install.sh`・テスト類

**更新するとき**: 上流を clone し、上の範囲だけをコピーし直してから `references/` の3行と目次を当て直す。`SKILL.md` は上流の director・gameplay-systems・qa-release の差分を読んで必要な分だけ反映する。

### interactive-machine-figure

| 項目 | 内容 |
|---|---|
| 出典 | https://github.com/wheresryan22/anatomy （上流のスキル名は `anatomy`） |
| ライセンス | MIT（Copyright (c) 2026 Ryan）。全文は `skills/interactive-machine-figure/LICENSE`（SHA-256 `87c078ab9d90a3044f359e6b563d4e6afea7aa060897cf4f21618687b3856796`） |
| 取得時のコミット | `1482e8469b0a9e0d8cc18ea2740a01423d29ae80`（2026-10-18） |
| 取得日 | 2026-12-31 |
| 改変 | **あり**（下記） |

上流の描画キットと撮影スクリプトを使い、手順は日本語・スマホ向けに書き直して改名した。

- そのまま取り込んだもの: `kit/` の `iso-kit.mjs`・`lathe.mjs`・`tube.mjs`、`scripts/` の `capture.mjs`・`lines.mjs`・`line-ends.mjs`・`chrome-port.mjs`
- `scripts/drive.mjs` は2か所だけ変えた。ページの端の要素を撮ると切り抜きの始点が負になり、Edge で右側に余白が出るため、0 で止めた。HTML の外のファイルを読み込んだら `load:` の行に出すようにした（`verify.mjs` が使う）
- `scripts/inline-kit.mjs` は `kitScript()` だけを残した
- `references/kit-api.md`・`round.md`・`pipes.md` は上流の `references/kit.md` の 1〜7・10・11 節（英語のまま）。日本語の前書き・ページの枠・動かす土台・色の節を足し、React・WebGL・干渉の検査に触れる行を除いた
- `examples/push-button/build.mjs` は図の形だけを残し、ページと動きを自作の枠に移した
- 自作: `SKILL.md`、`references/parts.md`・`check.md`、`kit/page-ja.mjs`（日本語のページ枠と動かす土台）、`scripts/verify.mjs`（まとめて検査）、`evals/evals.json`
- 除外: WebGL・3D 回転・React・PDF 出力・干渉の検査（`audit.mjs`）・ほかの見本8つ、作品を上流のギャラリーへ投稿する `scripts/publish.mjs`、会話の記録を読む `scripts/session.mjs`、`agents/`・`tests/`

**更新するとき**: 上流を clone し、「そのまま取り込んだもの」を差し替えて、`examples/push-button/build.mjs` を `verify.mjs` に通す。`publish.mjs` と `session.mjs` は入れない。

### japanese-prose-polish

| 項目 | 内容 |
|---|---|
| 出典 | https://github.com/gonta223/humanizer-ja |
| ライセンス | MIT。著作権表示を含む上流の全文を `skills/japanese-prose-polish/LICENSE` に同梱 |
| LICENSEの取得コミット | `a1e343696e43aa50e7218891f3319ab22cde3464` |
| LICENSE取得日 | 2026-10-03。既存本文の初回取得時コミットは未記録であり、この値で代用しない |
| 改変 | あり。改名、description短縮、業務文書モード、保護対象、ルール21を追加済み。2026-10-26 に21パターンの例文を `references/patterns.md` へ移し、SKILL.md には索引表を置いた。2026-10-27 にユーザーの指摘を `feedback.md`（git 管理外）に記録する節と `references/feedback-format.md` を追加した。2026-12-17 に上流コミット `35d5924`（30ルール版）から、上流18〜20（ぼかし・重複・受け身のねじれ）と21〜27（過剰な演出）を手元の22〜31として、二重チェックの3段化・誤検知ガード・人間の証拠とあわせて取り込んだ（例文は業務文書向けに一部改変）。2026-12-28 に `references/patterns.md` の目次リンク5件を見出しアンカーに合わせた |

2026-10-03に上流の本文・著作者表示を照合し、欠落していたLICENSEを原文のまま補った。原文SHA-256は `f75eb14ec27966cd36603902343e942aa1d125e7ef78cfb786ba71b29938b7dc`。
再取得は上記コミットのLICENSEを取得する。本文を更新する場合は、業務文書モードと引用・テンプレート・事実の保護規定を維持して差分を適用する。

### rea-video

| 項目 | 内容 |
|---|---|
| 出典 | https://github.com/JuneYaooo/rea-video （`skills/rea-video/`） |
| ライセンス | Apache-2.0（Copyright 2026 JuneYaooo）。全文は `skills/rea-video/LICENSE`、上流の `NOTICE` も `skills/rea-video/NOTICE` にそのまま同梱（Apache-2.0 第4条(d)） |
| 取得時のコミット | `78160e053d378018e970d802d7bb7fa976c649f3`（2026-11-25） |
| 取得日 | 2026-11-27 |
| 改変 | **あり**（下記） |

取り込んだのは上流の `skills/rea-video/`（SKILL.md と references/）だけ。CLI 本体（Python パッケージ `rea_video`）は取り込まず、`references/setup.md` の手順で各自 pip で入れる。
本文の記述言語は上流のまま中国語で保持し、追記した箇所は日本語で「（本リポジトリでの追記）」と書いている。LICENSE の SHA-256 は `2beb280b855389587b12dfda5f61a7baf09d1c4a20aac833b1c96f9569c5e458`。

- `description` を日本語に差し替え、`license: Apache-2.0` を追加した。上流は中国語で200文字を超える
- スポンサー（ChatCut）への誘導を削除した。`references/chatcut.md` を除き、`SKILL.md`・`references/remake-tools.md`・`references/remake.md` から ChatCut の行と、回答の末尾に定型の宣伝文を付ける指示を取り除いた。chatcut.md には `curl ... | sh` でのインストール手順も含まれていた
- 外部 VLM（`--vlm`）を既定で使わないようにした。ユーザーがその動画を外部へ送ってよいと会話で明示したときだけ付ける（`SKILL.md` §0、`references/setup.md`）。上流は VLM の設定を勧め、設定があれば付ける流れ
- `references/setup.md` から、上流の `install_skill.sh` と `~/.claude/skills` へジャンクションを張る手順を除いた。このリポジトリでは `~/.claude/skills` 自体が `~/.agents/skills` へのリンクなので、入れ子のリンクができる
- 子 agent へ分担させる1か所に、使えない環境での代わり方（自分で順に見る）を添えた（AGENTS.md の移植性の規約）
- `references/audio.md`・`references/taxonomy.md` の先頭に目次を足した（2026-12-06。リンクは 2026-12-28 に GitHub・GitLab の見出しアンカーに合わせた）。見出しと本文は変えていない
- 追加: `evals/evals.json`（4件。上流には無い）

**更新するとき**: 上流を clone し、`skills/rea-video/` をコピーし直してから上の改変を当て直す。`grep -ri chatcut skills/rea-video --exclude-dir=evals` が0件、`grep -n "本リポジトリでの追記" skills/rea-video -r` が3件になることを確かめる。

### last30days

| 項目 | 内容 |
|---|---|
| 出典 | https://github.com/mvanhorn/last30days-skill （`skills/last30days/`） |
| ライセンス | MIT（Copyright (c) 2026 Matt Van Horn）。全文は `skills/last30days/LICENSE`（SHA-256 `31803213a789825dc419de43542381e1d570b4408cf2bcf2e8a9947a6d3fd2ab`）。同梱の `scripts/lib/vendor/bird-search/` は MIT（Copyright (c) 2025 Peter Steinberger）で、上流どおり自身の LICENSE を残している |
| 取得時のコミット | `3fd946546afddc2096ab955f3abb223ed59f52ce`（2026-11-26） |
| 取得日 | 2026-11-27 |
| 改変 | **あり**（下記） |

取り込んだのは上流の `skills/last30days/` のうち `SKILL.md`・`references/`・`scripts/`。本文の記述言語は英語で保持し、追記した節は日本語で書いている。

- **API キーを既定で使わないようにした**（`scripts/lib/env.py`）。`LAST30DAYS_ALLOW_API_KEYS=1` がプロセスの環境変数か last30days の設定ファイル（`~/.config/last30days/.env` など）に無ければ、API キーとトークン（`GATED_CREDENTIAL_KEYS` の21個）を設定から外し、Keychain と pass も読まない。他のツール用の `GEMINI_API_KEY`・`OPENAI_API_KEY` などを黙って使わせないため。X のクッキー（`AUTH_TOKEN`・`CT0`）とブラウザのクッキー読み取りは、上流の同意フローのままにした
- **リランキングの既定を `local` にした**（`env.py`・`providers.py`・`pipeline.py`）。上流は `auto` で、キーがあればトピックと抜粋を Gemini などへ送っていた
- **ネイティブ実行ファイルの自動ダウンロードを止めた**（`scripts/lib/rust_accel.py`）。上流は実行時に GitHub Releases から `last30days-core` を自動で入れる。`LAST30DAYS_ENGINE` の既定を `python` にした（上流は `auto`）
- frontmatter を `name`・`description`（日本語）・`license` だけにした。上流の `version`・`argument-hint`・`allowed-tools`・`homepage`・`repository`・`author`・`user-invocable`・`metadata.openclaw` は規約外のため削除。このためエンジンが表示するバージョンは `?` になる
- SKILL.md の先頭に「本リポジトリでの追記」の節を足した（上の既定、許可を自分から設定しないこと、フックを入れないこと、補助スクリプトの使い方）
- リンクの雛形 `[name](url)` などを `[name](<url>)` の形にした（`SKILL.md`・`references/` の5ファイル）。検証スクリプトが実在しないパスと見なすため。意味は変わらない
- 除外: `assets/`（デモ用の画像と音声 14MB）、`agents/openai.yaml`（Codex の表示用メタデータ）、`.skillignore`、上流が開発用として `.skillignore` に挙げている `scripts/` の10ファイル（`build-skill.sh` `compare.sh` `evaluate_search_quality.py` `reddit_canary.py` `setup-keychain.sh` `setup-pass.sh` `test_device_auth.py` `test-v1-vs-v2.sh` `verify_v3.py` `x_lane_parity.py`）
- `references/` の7ファイル（comparison・followups・research-runbook・runtime・save-html-brief・setup-wizard・synthesis）の先頭に目次を足した（2026-12-06。comparison のリンクは 2026-12-28 に見出しアンカーへ合わせた）
- 追加: `evals/evals.json`（4件。上流には無い）

**更新するとき**: 上流を clone し、上の範囲をコピーし直してから改変を当て直す。`grep -rn "agents-repo" skills/last30days/scripts` で印を付けた改変箇所（`env.py` 3か所、`providers.py`・`pipeline.py`・`rust_accel.py` 各1か所）が揃っていることを確かめる。

### desktop-skills/markdown-doc の mermaid.min.js

| | |
|---|---|
| 出典 | npm の `mermaid`（https://github.com/mermaid-js/mermaid） |
| ライセンス | MIT（Copyright (c) 2014 - 2022 Knut Sveidqvist）。全文は `desktop-skills/markdown-doc/assets/mermaid-LICENSE.txt` |
| 取り込んだ版 | 11.17.2（`npm pack mermaid@11` の `dist/mermaid.min.js`、取得日 2026-12-04） |
| 改変 | なし |

claude.ai・M365 Copilot のサンドボックス（M365 は実行時に通信できない）で mermaid 図を検査するために同梱した。
CLI 版の `skills/markdown-doc` は従来どおり npm から入れる。更新するときは同じ手順で取り直し、版をここに書く。

### desktop-skills の和文フォント（Noto Sans JP のサブセット）

| | |
|---|---|
| 出典 | Google Fonts の Noto Sans JP（Regular）。npm の `@expo-google-fonts/noto-sans-jp@0.4.4` に入っている `NotoSansJP_400Regular.ttf` から取った（取得日 2026-12-04） |
| ライセンス | SIL Open Font License 1.1（Copyright 2014-2021 Adobe, with Reserved Font Name 'Source'）。全文は各スキルの `assets/fonts/NotoSansJP-OFL.txt` |
| 置き場所 | `desktop-skills/{drawio-diagram,visual-pptx-slides,markdown-doc}/assets/fonts/`（3つとも同じ） |
| 改変 | あり。`pyftsubset` で ASCII・JIS X 0208（第1・第2水準）・半角カナ・よく使う記号の 7,077 字に絞り、ヒントを外した（`--layout-features='*' --no-hinting`）。フォント名は元のまま（"Source" を含まないので OFL の予約名に当たらない）。M365 Copilot が .ttf を受け付けないため base64 のテキストにした（`NotoSansJP-Regular-subset.ttf.b64.txt`、元の ttf の sha256 は bbaac24acaa7394745a5a2d6fb942bb7627d98070fc596cb40e2d207874045ae）。収録字の一覧は `NotoSansJP-Regular-subset.chars.txt` |

M365 Copilot のサンドボックスに和文フォントが無く、確認用の画像から日本語が消えた（2026-12-04）ために同梱した。
`scripts/ja_font.py` が、和文フォントが無いときだけ書き出して使う。作り直すときは同じ手順でサブセットにし、3か所を同じものにそろえる。

## コミットしていないもの

ライセンスが無い、または再配布の許諾が確認できないもの。**`.gitignore` で除外し、手元にだけ置く。**
新しい環境では git clone だけでは入らないので、下の「再取得」に従って各自で入れ直す。

### remotion-best-practices

| | |
|---|---|
| 出典 | https://github.com/remotion-dev/skills （本体 `remotion-dev/remotion` の `packages/skills` のミラー） |
| 取得時のコミット | `cf49eff5d4463b33966b6618c83f7295797dd028`（2026-09-25）、スキル版 4.0.529 |
| ライセンス | skills リポジトリに LICENSE は無い。本体は **Remotion License**（MIT 等ではない）。利用・改変は許可されているが、再配布の許諾は明記されていない |
| 扱い | `.gitignore` で `skills/remotion-best-practices/` を除外。**コミットしない** |
| 取得日 | 2026-09-27 |
| 改変 | あり（frontmatter のみ） |

改変の内訳:

- `description` を日本語の発火条件つきに書き換え（元は `Router for all Remotion skills`）
- `version` を `metadata.version` へ移した。一時期置いていた `metadata.web-description` は 2026-10-03 に削除
- 12本のうちルーターの1本だけを入れた。ほかの11本は `remotion-*/REFERENCE.md` としてこの中に同梱されているため、別スキルとして入れると description が重複するだけになる

**利用条件の注意**: Remotion 本体は、個人・従業員3人以下の営利組織・非営利組織なら無料（商用可）。それを超える営利組織で使うには Company License が要る。**業務（社内向けの動画など）で使う前に、会社でのライセンスを確認する。**

**再取得**: `git clone --depth 1 https://github.com/remotion-dev/skills.git` の `skills/remotion-best-practices/` を `skills/` へコピーし、上の frontmatter の改変を当て直す。

### cpp14-rule-reference の規約資料（local/）

| | |
|---|---|
| 対象 | `skills/cpp14-rule-reference/local/` に置く AUTOSAR C++14 / CERT C++ の規約資料 |
| ライセンス | **再配布不可。** AUTOSAR ガイドラインは AUTOSAR の著作物、CERT C++ は SEI/CMU の著作物 |
| 扱い | `.gitignore` で `local/` を除外。**規約本文・その要約ファイルをコミットしない**（スキル本体はコミットする） |
| 配置 | `local/autosar/`（AUTOSAR C++14 の PDF またはテキスト抽出）、`local/cert/`、`local/inhouse/`（社内規約・適用プロファイル） |

**再取得**: AUTOSAR C++14 ガイドラインは autosar.org の公開ドキュメント（AP リリースの
Guidelines for the use of the C++14 language）から入手する。CERT C++ は SEI CERT C++ Coding
Standard の公開 Wiki を参照するか、SEI 配布の PDF を入手する。社内規約は社内の文書管理から。
新しい環境では git clone 後に各自で `local/` へ配置し直す（無い間、スキルは公開ページで確かめられる範囲だけを URL つきで返し、足りない分は配置を依頼する）。
`local/autosar/` `local/cert/` `local/inhouse/` の骨組みは `.gitkeep` でコミット済みなので、各環境では
資料ファイルを該当ディレクトリに置くだけでよい。`.gitignore` は `.gitkeep` 以外を全て除外し、
`tools/pack_skill.py` も `local/` を zip に入れない。資料を置いたままパッケージしても再配布にはならない。

## 削除したもの

再び取り込むときのために出典だけ残す。

### obsidian

| | |
|---|---|
| 出典 | YouTube 動画の特典として配布されたもの https://www.youtube.com/watch?v=TU8DSyuMto4 |
| ライセンス | 付与されていない（コミットしたことはない。手元だけに置いていた） |
| 削除日 | 2026-12-05 |

第二の脳を Notion に移したため削除した（`notion-brain` スキル。vault の全ノートを DB_第二の脳 へ移行済み）。
手元の `skills/obsidian/`・`dist/obsidian.zip`・CLI ラッパー（`~/.local/bin/obsidian.cmd`・`~/.local/bin/obsidian`）も消した。

### show-me

| | |
|---|---|
| 出典 | https://github.com/humanlayer/skills/tree/main/plugins/show-me/skills/show-me |
| ライセンス | MIT（Copyright (c) 2026 HumanLayer） |
| 取り込んでいた版 | `6ab9013a10c28f5046f7f999549cd5328a0b30d7`（2026-08-13、取得日 2026-08-29） |
| 削除日 | 2026-10-24 |

会話中に図・スケッチを出すときの表現の選び方を例示するだけのスキルで、手順・検査・状態を持たず、
現行モデルの素の振る舞いと重なるため削除した。`markdown-doc` と `drawio-diagram` の description にあった
show-me への振り分けは「その場で見せるだけの図には使わない」旨の記述に置き換えた。
