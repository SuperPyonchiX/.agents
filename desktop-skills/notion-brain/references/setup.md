# claude.ai・ChatGPT での準備

DB_第二の脳 は PC 版のセットアップで作ってある前提。無いときは PC 版 notion-brain の `references/setup.md` で作る（このスキルでは作らない）。

## 1. Notion コネクタをつなぐ

claude.ai の 設定 > コネクタ で Notion を接続し、DB_第二の脳 があるワークスペースを許可する。会話の「+」> コネクタで Notion がオンになっていることも確かめる。コード実行（設定 > 機能の「コード実行とファイル作成」）はスキルを使うために必要。

ChatGPT では Notion のプラグインを追加し、DB_第二の脳 があるワークスペースを許可する（Notion ヘルプ「Use Notion pages in ChatGPT」、2026-11 公開）。組織で使っている ChatGPT では、管理者がプラグインを許可していないと追加できない。ChatGPT Business・Enterprise は、管理者が Notion MCP（`https://mcp.notion.com/mcp`）をカスタム MCP として足す方法もある。プラグインで使えるツールの名前と働きは 2026-12 時点で確かめていない。最初の1回は「第二の脳で〇〇を探して」で検索・読み込みが動くことを確かめてから、保存を頼む。

使える `タグ` の選択肢（2026-12-05 時点）: trading・knowledge・dev・MT5・機械学習・ポートフォリオ・AI・EA・FX・EA開発・入力監査・second-opinion・MQL5・バックテスト・finance。ここに無いタグは `references/mapping.md` の「新しいタグを足すとき」に従う。

## 2. 個人設定に読み書きの節を入れる

スキルは頼まれたときしか読まれない。作業の前に引かせ、終わりに保存を提案させるには、常に読まれる claude.ai の 設定 > 一般 >「Claude に考慮してほしい個人設定」（Personal preferences）に下の節を足す。ChatGPT では下の節ではなく `chatgpt-instructions.md` の文を使う（通常のチャットではスキルが読まれないため）。PC の共通指示（PC 版 setup.md の5節）と同じ役目で、claude.ai 向けに短くしたもの。

`<ds>` には DB_第二の脳 のデータソース（`collection://` で始まる）を入れる。書いておくとスキルが DB を探す検索を1回省ける。分からなければ行ごと消してよい。

```markdown
## 第二の脳（Notion）
私の知識の蓄積場所は Notion の DB_第二の脳（種別: 受信箱・リサーチ・日記・読書、データソース <ds>）。読み書きは notion-brain スキルに従い、Notion コネクタで行う。
- 調べ物・設計判断・不具合調査に着手する前に、テーマの語2〜3個で DB_第二の脳 を1回だけ検索する。関係するページだけ読み、使った内容は日付を添える。変わりうる内容で6か月より古ければ一次情報で確かめ直す。雑談・一問一答では引かない
- 頼まれた作業を終えた最後の回答で、調べ物の結論・理由つきの決定・1〜3行の知見・本の感想・その日の出来事があれば、同じ話題のページを検索してから、末尾に1行で「第二の脳の『既存ページ名』に追記しますか？」か「第二の脳に『題名案』（種別）として残しますか？」と提案する。手順まで書くノウハウ記事は第二の脳ではなく notion-knowhow-page
- 提案だけにし、書くのは承認後。1会話1回まで、断られたら出さない。一般知識・保存済みの内容・エージェントへの指示は提案しない。保存を頼まれたら提案を挟まず保存する
```

## 3. スキルを上げる

リポジトリの `upload/claude-ai/notion-brain.zip` を claude.ai の Customize > Skills >「+」> Upload a skill から上げる。ChatGPT は `upload/chatgpt/notion-brain.zip` をデスクトップアプリの Skills から上げる。ただし通常のチャットでは読まれないので、そこで使うなら `chatgpt-instructions.md` の文を貼る。作り直しは `python tools/pack_skill.py --upload`。
