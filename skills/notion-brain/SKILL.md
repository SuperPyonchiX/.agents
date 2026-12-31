---
name: notion-brain
description: 第二の脳を Notion の「DB_第二の脳」に置き、調べ物・メモ・日記・読書ログを保存・検索・追記・点検する。会話の体調・学び・読んだ本は候補表で承認を得て日記に足す。「第二の脳に保存」「日記に残して」「Notionで探して」「第二の脳を点検して」で使う。手順まで書くノウハウ記事は notion-knowhow-page。
---

# notion-brain

第二の脳（調べ物・メモ・日記・読書ログ）を Notion の1つの DB に置く。notebooklm・second-opinion の結果もここに保存する。

勘所は2つ。(1) **読み書きと検索は notion-api のスクリプト（`notion_md.py`・`notion_grep.py`）だけで行い、Notion MCP の fetch・search は使わない。** MCP の応答は1回ごとに祖先・スキーマが付き、トークンが数倍になる。(2) **人が読むページは見た目の決まり（`references/page-style.md`）で作り、読み戻して確かめる。** Notion で開いたときに読みやすいことがこのスキルの目的の半分。

## 設定

| 項目 | 値 |
|---|---|
| DB | `DB_第二の脳`（未作成なら `references/setup.md` に従い、ユーザーの承認を得てから作る） |
| データソース ID | 環境変数 `NOTION_BRAIN_DS`。スクリプトには `--data-source-id env:NOTION_BRAIN_DS` と渡す（以下 `<ds>`）。未設定なら終了2で止まる（どうするかは下の太字の段落） |
| 列 | `名前`（title）/ `種別`（受信箱・リサーチ・日記・読書）/ `日付` / `要約` / `タグ` / `状態`（読書のみ） |
| トークン | 環境変数 `NOTION_TOKEN`。DB にインテグレーションを接続しておく |

種別の選び方・タイトル・アイコンは `references/mapping.md` にある。書く前に読む。

**Notion に書いてよいのは、`NOTION_BRAIN_DS` が設定されていて、作業フォルダの `AGENTS.md` が社外への送信を禁じていないときだけ。** 会社 PC には設定しない（中身を PC の外に出さない約束のため）。書けないときは、作業フォルダの `AGENTS.md` に `リサーチ` フォルダの規約があれば、調べ物をそこへ `YYYY-MM-DD_テーマ名.md` の名前で、結論・根拠・出典の3点を入れて残す（日記・読書ログは書かない）。規約も無ければ `references/setup.md` を案内して止まる。

## 依存スキルの解決

利用可能なスキル一覧から notion-api の実体ディレクトリ（以下 `<notion-api-dir>`）を解決し、`<api>` を `<notion-api-dir>/scripts/notion_md.py`、`<grep>` を `<notion-api-dir>/scripts/notion_grep.py` に置き換える。`<skill-dir>` はこのスキルの実体ディレクトリの絶対パスに置き換える。作業ディレクトリや隣接配置を仮定しない。notion-api が無ければ、保存する本文を作業フォルダに残して「Notion 保存は未完」と伝える。

## 操作

| やりたいこと | コマンド |
|---|---|
| タイトルで探す | `python <api> search --data-source-id <ds> --query 語 [--where 種別=リサーチ]` |
| 本文の言葉で探す | `python <grep> --data-source-id <ds> 語 [語 ...] [--where 種別=リサーチ] [--limit 10]` |
| 種別の一覧 | `python <api> search --data-source-id <ds> --where 種別=リサーチ --limit 20` |
| 読む | `python <api> read --page-id <id>`（列の値も見るなら `--props`） |
| ページを作る | `python <api> create --data-source-id <ds> --title 題名 --file 原稿.md --set 種別=リサーチ --set 日付=YYYY-MM-DD --set 要約=... --icon 🔎` |
| 節に1行足す | `python <api> append --page-id <id> --section 節名 --line 行` |
| 日記に足す | `python <api> append --data-source-id <ds> --title YYYY-MM-DD --where 種別=日記 --template <skill-dir>/assets/templates/daily.md --date YYYY-MM-DD --set 種別=日記 --set 日付=YYYY-MM-DD --icon 📅 --section 節名 --line 行` |
| 読書ログに足す | `python <api> append --data-source-id <ds> --title 書名 --where 種別=読書 --template <skill-dir>/assets/templates/reading.md --date YYYY-MM-DD --set 種別=読書 --set 日付=YYYY-MM-DD --set 状態=読書中 --icon 📚 --section メモ --line 行` |

- `search` は**タイトルだけ**を探す（Notion API の仕様）。出力は `日付<TAB>タイトル<TAB>select 列の値（種別・状態をカンマ区切り）<TAB>id` を作成日時の新しい順に1行ずつ。題が分かっているときや一覧はこちら
- 本文の言葉で探すときは `<grep>` を使う。PC に置いた各ページの Markdown を、検索のたびに最終編集時刻で差分同期してから探し、ページごとに「`search` と同じ1行＋末尾に出現数」と2字下げの抜粋を最大2行だけ返す。複数の語は AND。続きは `read --page-id` で最新を読む。初回は全ページを読むので1分ほどかかる。キャッシュの置き場と終了コードは notion-api の SKILL.md
- `append --data-source-id` はタイトルと `--where` で既存ページを探し、無ければ雛形と `--set` で作ってから足す。`--set` は探す条件に使われないので、日付や状態がずれていても同じページに足される
- `append` は `## 節` の直下（小見出しの手前まで）に足す。`- 睡眠:` のような空欄は埋め、同じ行があれば `SKIP`、節が無ければ末尾に節を作る。同じ名前の見出しが2つ以上あるページと、本文が途中で切れて返るページには、書かずに終了2で止まる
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
3. **P3** `create` を `--set タグ=...` 付きで実行し、出力の `url` を控える。終了3（作成できたか不明）なら、`search` で同じ題のページが無いことを確かめてから作り直す
4. **P4** `python <api> read --page-id <id> --props` で列（種別・日付・要約・タグ）と本文を読み戻し、`references/page-style.md` の「検証」を当てる。見るのは決まりの必須項目と、**原稿からの欠落**。FIX なら次のどちらかで直し、もう一度読み戻して当てる（これで1周）
   - 節の中の行が欠けた → `append --page-id <id> --section 節名 --line 行` で足す
   - それ以外（callout が無い、見出しの順が違う、表が崩れた）→ ユーザーに確かめてから `python <notion-api-dir>/scripts/notion_page.py archive --page-id <id>` で古いページを片付け、原稿を直して P3 からやり直す

   3周しても PASS にならなければ、残った指摘をそのまま伝えて判断を仰ぐ

完了条件: 読み戻しで PASS になり、ページの URL をユーザーに示したこと。「保存した」だけで終わらせない。

## 会話から日記・読書ログに残す

「日記に残して」「今日の学びを記録して」「読んだ本を記録して」と頼まれたら、`references/daily-capture.md` を読んで C1〜C4 で進める。会話から候補を表にして承認を得た行だけを「日記に足す」「読書ログに足す」の `append` で足し、読み戻して示す。**表を出さずに書き始めない。**

## 作業の前に引く

共通指示（`references/setup.md` の5節）が、調べ物・設計判断・不具合調査に着手する前にこのスキルの全文検索を1回引くよう求めている。引き方は次のとおり。

1. テーマの語を2〜3個選び、`python <grep> --data-source-id <ds> 語 語 --limit 10` を1回だけ実行する。言い換えでの再検索は、0件で、かつ別の言い方が明らかにあるときの1回まで
2. ヒットしたら `日付・タイトル` を一覧で示し、関係しそうなページだけ `read --page-id` で読む。全件は読まない
3. 使った内容は日付を添えて示す。仕様・料金・ツールの挙動など変わりうるもので6か月より古ければ、一次情報で確かめ直してから使い、確かめた結果が違えば、作業の終わりの保存提案で既存ページへの追記として出す
4. 0件、または `<grep>` が終了1・2で止まったら、そのことを1行伝えて本来の作業へ進む。作業自体は止めない

コードの編集だけ、雑談、一問一答では引かない。

## 点検する

「第二の脳を点検して」と頼まれたときだけ、`references/inspect.md` を読んで進める。Notion には書かず、直すのはユーザーが選んだものだけ。

## 禁止事項

- **`NOTION_BRAIN_DS` が無いのに、別の DB や MCP で代わりに書くこと。** setup の承認が先
- **Notion MCP の `notion-fetch`・`notion-search` で第二の脳を読む・探すこと。** `<grep>` が終了1・2で止まったら、その内容を伝えて止まる
- **手順や再現条件まで書くノウハウ記事をこの DB に書くこと。** それは notion-knowhow-page（DB_ノウハウまとめ）の担当。1〜3行で言える知見・決定・ハマりどころは受信箱でよい
- **ページの削除・全文の差し替え。** 足すのは `append`、作り直すときは `archive`（復元できる）
- **トークンが無い・API が失敗したのに、保存したことにすること。** 終了1・2の内容をそのまま伝え、原稿は作業フォルダに残す

## 参照ファイル

| ファイル | 読むタイミング |
|---|---|
| `references/mapping.md` | 書く前に毎回。種別の選び方、タイトル、アイコン |
| `references/page-style.md` | 人が読むページを作るとき（P2）と読み戻して検証するとき（P4） |
| `references/daily-capture.md` | 会話から日記・読書ログに記録するとき（候補表・承認・追記・読み戻し） |
| `references/setup.md` | `NOTION_BRAIN_DS` が無いとき（終了2）、DB やビューを作り直すとき、PC の共通指示に読み書きの節を入れるとき |
| `references/inspect.md` | 「第二の脳を点検して」と頼まれたとき |
