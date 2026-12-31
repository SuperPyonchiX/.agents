# 売上集計バッチ 実装計画

1. `tools/sample.csv` と同じ形式の CSV を読み込む
2. 店舗ごとに売上金額を合計する
3. 結果を SQLite（`sales.db`）の `daily_sales` テーブルに保存する
4. 毎朝 6 時にタスクスケジューラで実行する

テーブル: `daily_sales(date TEXT, shop TEXT, total INTEGER)`

言語は Python 3.12。標準ライブラリだけで書く。
