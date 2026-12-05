# DB_第二の脳 のセットアップ

最初に1回だけ行う。**Notion に DB を作るのは外部への書き込みなので、ユーザーの承認を得てから行う。**

## 1. DB を作る

置き場所はユーザーに聞く（例: ワークスペース直下の「第二の脳」ページ）。列は次のとおり。

| 列 | 型 | 選択肢 |
|---|---|---|
| `名前` | title | — |
| `種別` | select | 受信箱 / リサーチ / 日記 / 読書 |
| `日付` | date | — |
| `要約` | rich_text | — |
| `タグ` | multi_select | 最初は空。使いながらユーザーが足す |
| `状態` | select | 読書中 / 読了 |

作る手段は、Notion MCP の `notion-create-database`（使えれば）か、Notion の画面で手作業。

## 2. ビューを作る

見やすさのために、種別ごとのビュー（タブ）を作る。MCP の `notion-create-view` か画面で作る。

| ビュー | 形 | 絞り込み | 並び | 表示する列 |
|---|---|---|---|---|
| すべて | 表 | なし | 日付の新しい順 | 名前・種別・日付・要約 |
| リサーチ | 表 | 種別 = リサーチ | 日付の新しい順 | 名前・日付・要約・タグ |
| 日記 | カレンダー | 種別 = 日記 | 日付 | 名前 |
| 読書 | ギャラリー | 種別 = 読書 | 日付の新しい順 | 名前・状態・要約 |
| 受信箱 | リスト | 種別 = 受信箱 | 日付の新しい順 | 名前・要約 |

## 3. インテグレーションを接続する

DB の「接続」に `NOTION_TOKEN` のインテグレーションを追加する。手順は notion-api の api-guide.md（`<notion-api-dir>/references/` 配下）の冒頭。

## 4. データソース ID を環境変数に入れる

`python <notion-api-dir>/scripts/notion_query.py schema --data-source-id <id>` で列が上の表どおりか確かめ、**Notion に保存してよい PC だけで** 環境変数 `NOTION_BRAIN_DS` に ID を入れる（会社 PC には入れない）。

```powershell
[Environment]::SetEnvironmentVariable('NOTION_BRAIN_DS', '<id>', 'User')
```

設定後はシェルとエージェントを開き直す。ID は秘密ではないが、PC ごとに保存先を変えるためリポジトリには書かない。
