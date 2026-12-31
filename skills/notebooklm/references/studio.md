# 成果物を生成 → 状態確認 → ダウンロード

生成系は**全て `--confirm` が必須**（付けないと確認待ちで止まる）。
```
nlm slides create <notebook-id> --confirm            # detailed_deck / presenter_slides
nlm audio create <notebook-id> --format deep_dive --confirm   # deep_dive/brief/critique/debate
nlm infographic create <notebook-id> --confirm       # landscape/portrait/square
nlm report create <notebook-id> --format "Study Guide" --confirm
nlm mindmap create <notebook-id> --confirm
nlm video create <notebook-id> --confirm
nlm quiz create <notebook-id> --count 5 --confirm
nlm flashcards create <notebook-id> --confirm
nlm data-table create <notebook-id> "抽出したい内容" --confirm   # 説明文が必須
```
共通オプション: `--source-ids <id1,id2>` で対象ソースを絞る、`--language <BCP-47>` で言語指定（日本語は `ja`）。

完了確認とダウンロード:
```
nlm studio status <notebook-id>                      # completed になるまで待つ
nlm download slide-deck <notebook-id>                # --format pptx も可
nlm download audio <notebook-id> --output podcast.mp3
nlm download report <notebook-id> --output report.md
nlm download infographic <notebook-id>               # .png
nlm download mind-map <notebook-id>
nlm download data-table <notebook-id>                # .csv
nlm download quiz <notebook-id> <artifact-id> --format markdown
```
生成直後は必ず `nlm studio status` で completed を確認してから download する。
