---
name: notion-brain
description: 第二の脳を Notion の「DB_第二の脳」に置き、調べ物・メモ・日記・読書ログを保存・検索・追記・点検する。会話の体調・学び・読んだ本は候補表で承認を得て日記に足す。「第二の脳に保存」「日記に残して」「Notionで探して」「第二の脳を点検して」で使う。手順まで書くノウハウ記事は notion-knowhow-page。
---

# notion-brain

旧 obsidian スキル（2026-12-05 に削除）と同じ使い方で、保存先を Notion にしたもの。obsidian の動詞（search / read / create / append / daily:append / files）を、そのまま Notion の1つの DB に当てる。
呼び出し元のスキル（notebooklm・second-opinion）はここに保存する。会話に出た体調・学び・読んだ本を日記と読書ログに残す仕事（旧 daily-capture）もこのスキルが持つ。

勘所は2つ。(1) **読み書きと検索は notion-api のスクリプト（`notion_md.py`・`notion_grep.py`）だけで行い、Notion MCP の fetch・search は使わない。** MCP の応答は1回ごとに祖先・スキーマが付き、Obsidian の CLI より大きい。スクリプトは Markdown と要点だけを返す。(2) **人が読むページは見た目の決まり（`references/page-style.md`）で作り、読み戻して確かめる。** Notion で開いたときに読みやすいことがこのスキルの目的の半分。

## 設定

| 項目 | 値 |
|---|---|
| DB | `DB_第二の脳`（未作成なら `references/setup.md` に従い、ユーザーの承認を得てから作る） |
| データソース ID | 環境変数 `NOTION_BRAIN_DS`。スクリプトには `--data-source-id env:NOTION_BRAIN_DS` と渡す（以下 `<ds>`）。未設定なら終了2で止まるので、setup を案内する |
| 列 | `名前`（title）/ `種別`（受信箱・リサーチ・日記・読書）/ `日付` / `要約` / `タグ` / `状態`（読書のみ） |
| トークン | 環境変数 `NOTION_TOKEN`。DB にインテグレーションを接続しておく |

vault のフォルダとの対応、種別ごとのタイトルの付け方とアイコンは `references/mapping.md` にある。書く前に読む。

**このスキルを使ってよい PC の判定は `NOTION_BRAIN_DS` が設定されているかどうか。** 会社 PC には設定しない（README の「Obsidian の無い PC」のとおり、中身を PC の外に出さない約束なので、従来のローカルフォルダを使う）。作業フォルダの `AGENTS.md` が社外への送信を禁じていれば、設定があっても使わない。

## 依存スキルの解決

利用可能なスキル一覧から notion-api の実体ディレクトリ（以下 `<notion-api-dir>`）を解決し、`<api>` を `<notion-api-dir>/scripts/notion_md.py`、`<grep>` を `<notion-api-dir>/scripts/notion_grep.py` に置き換える。`<skill-dir>` はこのスキルの実体ディレクトリの絶対パスに置き換える。作業ディレクトリや隣接配置を仮定しない。notion-api が無ければ、保存する本文を作業フォルダに残して「Notion 保存は未完」と伝える。

## obsidian の操作との対応

| obsidian | notion-brain |
|---|---|
| `obsidian search query="語"`（タイトル） | `python <api> search --data-source-id <ds> --query 語 [--where 種別=リサーチ]` |
| 本文の全文検索 | `python <grep> --data-source-id <ds> 語 [語 ...] [--where 種別=リサーチ] [--limit 10]` |
| `obsidian files folder="リサーチ"` | `python <api> search --data-source-id <ds> --where 種別=リサーチ --limit 20` |
| `obsidian read path="..."` | `python <api> read --page-id <id>` |
| `obsidian create path="..." content="$(cat 原稿.md)"` | `python <api> create --data-source-id <ds> --title 題名 --file 原稿.md --set 種別=リサーチ --set 日付=YYYY-MM-DD --set 要約=... --icon 🔎` |
| `obsidian append path="..." content="行"` | `python <api> append --page-id <id> --section 節名 --line 行` |
| `obsidian daily:append content="行"` | `python <api> append --data-source-id <ds> --title YYYY-MM-DD --where 種別=日記 --template <skill-dir>/assets/templates/daily.md --date YYYY-MM-DD --set 種別=日記 --set 日付=YYYY-MM-DD --icon 📅 --section 節名 --line 行` |
| 読書ログに追記（`02_読書/<書名>.md`） | `python <api> append --data-source-id <ds> --title 書名 --where 種別=読書 --template <skill-dir>/assets/templates/reading.md --date YYYY-MM-DD --set 種別=読書 --set 日付=YYYY-MM-DD --set 状態=読書中 --icon 📚 --section メモ --line 行` |

- `search` は**タイトルだけ**を探す（Notion API の仕様）。出力は `日付<TAB>タイトル<TAB>select 列の値（種別・状態をカンマ区切り）<TAB>id` を作成日時の新しい順に1行ずつ。題が分かっているときや一覧はこちら
- 本文の言葉で探すときは `<grep>` を使う。PC に置いた各ページの Markdown を、検索のたびに最終編集時刻で差分同期してから探し、ページごとに「`search` と同じ1行＋末尾に出現数」と2字下げの抜粋を最大2行だけ返す。複数の語は AND。続きは `read --page-id` で最新を読む。初回は全ページを読むので1分ほどかかる。キャッシュの置き場と終了コードは notion-api の SKILL.md
- `append --data-source-id` はタイトルと `--where` で既存ページを探し、無ければ雛形と `--set` で作ってから足す。`--set` は探す条件に使われないので、日付や状態がずれていても同じページに足される
- `append` は `## 節` の直下に足す。`- 睡眠:` のような空欄は埋め、同じ行があれば `SKIP`、節が無ければ末尾に節を作る。旧 daily-capture の `append_daily.py` と同じ規則
- 長い原稿は作業フォルダに Markdown で書いてから `--file` で渡す。本文をコマンドラインや会話に二度出さない
- `create` の `--set` に無い選択肢を渡すと終了2で止まる。種別・タグを勝手に増やさない。新しいタグは `references/mapping.md` の「新しいタグを足すとき」に従い、ユーザーの了承を得てから `--allow-new-option タグ` で足す

## 人が読むページを作る

リサーチと受信箱のまとまったメモを `create` で作るときの流れ。日記・読書ログ（`append` が雛形から作る）と、`append` だけの操作はこの検証の対象外。

```
P1 search と grep で同じ話題の既存ページを探す → P2 雛形で原稿を書く → P3 create → P4 read で読み戻して検証（FIX なら直して再検証、最大3周）→ 報告
```

1. **P1** `search`（タイトル）と `<grep>`（本文、テーマの語2〜3個）で同じ話題のページを探す。あれば新規に作らず `append` で足すか、ユーザーに確かめる。上書き（ページの差し替え）はこのスキルではしない
   - 同じ話題ではないが、今回の結論と数値・推奨・結論が食い違う関連ページも、当たった抜粋から拾って控える。報告のときに「ページ名／食い違う点／足す1行（`- YYYY-MM-DD の調査で〜と分かった（今回のページ名）`）」の表で示し、承認されたものだけ `append --page-id <id> --section 更新 --line 行` で足す。承認なしに他のページへ書かない
2. **P2** `assets/templates/` の種別の雛形をコピーして埋める。見た目の決まりは `references/page-style.md`。冒頭の要約 callout と `--set 要約=` は同じ文にする。タグは `references/mapping.md` の手順で選択肢の一覧を取り、そこから1〜3個選ぶ
3. **P3** `create` を `--set タグ=...` 付きで実行し、出力の `url` を控える
4. **P4** `read` で本文を、`python <notion-api-dir>/scripts/notion_query.py query --data-source-id <NOTION_BRAIN_DS の値> --compact --filter '{"property":"名前","title":{"equals":"題名"}}'` で列（種別・日付・要約・タグ）を読み戻し、`references/page-style.md` の「検証」を当てる。見るのは決まりの必須項目と、**原稿からの欠落**。FIX なら次のどちらかで直し、もう一度 `read` して当てる（これで1周）
   - 節の中の行が欠けた → `append --page-id <id> --section 節名 --line 行` で足す
   - それ以外（callout が無い、見出しの順が違う、表が崩れた）→ ユーザーに確かめてから `python <notion-api-dir>/scripts/notion_page.py archive --page-id <id>` で古いページを片付け、原稿を直して P3 からやり直す

   3周しても PASS にならなければ、残った指摘をそのまま伝えて判断を仰ぐ

完了条件: 読み戻しで PASS になり、ページの URL をユーザーに示したこと。「保存した」だけで終わらせない。

## 会話から日記・読書ログに残す

「日記に残して」「今日の学びを記録して」「読んだ本を記録して」と頼まれたら、`references/daily-capture.md` を読んで C1〜C4 で進める。会話から候補を表にして承認を得た行だけを `daily:append`・読書ログの `append` で足し、読み戻して示す。**表を出さずに書き始めない。**

## 作業の前に引く

共通指示（`references/setup.md` の5節）が、調べ物・設計判断・不具合調査に着手する前にこのスキルの全文検索を1回引くよう求めている。引き方は次のとおり。

1. テーマの語を2〜3個選び、`python <grep> --data-source-id <ds> 語 語 --limit 10` を1回だけ実行する。言い換えでの再検索は、0件で、かつ別の言い方が明らかにあるときの1回まで
2. ヒットしたら `日付・タイトル` を一覧で示し、関係しそうなページだけ `read --page-id` で読む。全件は読まない
3. 使った内容は日付を添えて示す。仕様・料金・ツールの挙動など変わりうるもので6か月より古ければ、一次情報で確かめ直してから使い、確かめた結果が違えば、作業の終わりの保存提案で既存ページへの追記として出す
4. 0件、または `<grep>` が終了1・2で止まったら、そのことを1行伝えて本来の作業へ進む。作業自体は止めない

コードの編集だけ、雑談、一問一答では引かない。

## 点検する

「第二の脳を点検して」と頼まれたときに行う。定期実行はしない。見るのは `<grep>` のローカルキャッシュ（全ページの Markdown。置き場は notion-api の SKILL.md）と `search` の一覧で、Notion API への書き込みはしない。

1. `python <grep> --data-source-id <ds> --sync-only` でキャッシュを最新にし、キャッシュの `index.json`（ページごとのタイトル・日付・種別・要約などの列）を一覧として読む。`search` は1回100件までなので一覧には使わない。本文は必要なページの `<id>.md` だけ読む
2. 次の6つを洗い出す
   - 重複: タイトルや要約が近い、同じ話題のページ
   - 食い違い: 同じ話題で結論・数値・推奨が違うページ。重複の候補とタグが同じページの要約を比べ、違いそうな組だけ本文の「結論」を読んで確かめる
   - 受信箱の滞留: 種別 受信箱で、リサーチや読書に移したほうがよいもの、手順まで書いてあって notion-knowhow-page 向きのもの
   - 古い内容: `日付` が6か月より前で、仕様・料金・ツールの挙動など変わりうる内容を含むもの
   - 要約が空: 日記以外で `要約` 列が空のもの
   - 使われないタグ: 1ページにしか付いていないタグ。近い既存タグへの統合を提案する（`references/mapping.md` の「新しいタグを足すとき」の歯止め）
3. 結果は「ページ（日付・タイトル・URL）／何が問題か／提案（統合・移動・確かめ直し・要約を足す・古いほうの「更新」節へ新しい結論を追記）」の表で返す。件数が多ければ各項目10件までにして残りの件数を書く
4. 直すのはユーザーが選んだものだけ。統合は残す側へ `append` し、消す側は `archive`。種別の変更は Notion の画面で行ってもらう（このスキルに列の書き換えは無い）

## 禁止事項

- **`NOTION_BRAIN_DS` が無いのに、別の DB や MCP で代わりに書くこと。** setup の承認が先
- **Notion MCP の `notion-fetch`・`notion-search` で第二の脳を読む・探すこと。** `read`・`search`・`<grep>` を使う。トークンが数倍になる。`<grep>` が終了1・2で止まったら、その内容を伝えて止まる
- **手順や再現条件まで書くノウハウ記事をこの DB に書くこと。** それは notion-knowhow-page（DB_ノウハウまとめ）の担当。1〜3行で言える知見・決定・ハマりどころは受信箱でよい
- **ページの削除・全文の差し替え。** 足すのは `append`、作り直すときは `archive`（復元できる）
- **トークンが無い・API が失敗したのに、保存したことにすること。** 終了1・2の内容をそのまま伝え、原稿は作業フォルダに残す

## 参照ファイル

| ファイル | 読むタイミング |
|---|---|
| `references/mapping.md` | 書く前に毎回。種別の選び方、タイトル、アイコン、vault のフォルダとの対応 |
| `references/page-style.md` | 人が読むページを作るとき（P2）と読み戻して検証するとき（P4） |
| `references/daily-capture.md` | 会話から日記・読書ログに記録するとき（候補表・承認・追記・読み戻し） |
| `references/setup.md` | `NOTION_BRAIN_DS` が無いとき（終了2）、DB やビューを作り直すとき、PC の共通指示に読み書きの節を入れるとき |

## テンプレート

| ファイル | 使うとき |
|---|---|
| `assets/templates/research.md` | 種別リサーチのページ（結論・根拠・出典） |
| `assets/templates/reading.md` | 読書ログのページが無いときに `append` が作る雛形 |
| `assets/templates/daily.md` | 日記ページが無いときに `append` が作る雛形 |

## スクリプト

このスキルにスクリプトは無い。読み書きは notion-api の `notion_md.py`、本文の全文検索は `notion_grep.py`（どちらも `<notion-api-dir>/scripts/` 配下）を使う（使い方と終了コードは notion-api の SKILL.md）。依存は標準ライブラリのみ。
