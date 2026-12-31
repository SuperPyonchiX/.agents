# PNG が荒い・欠けるとき

D3 で PNG が荒い、下側・右端が欠けているとき（それだけを頼まれたときも）に読む。図も検査の指摘も直さず、PNG だけ作り直す（周回に数えない）。

| 症状 | 実行するもの |
|---|---|
| 荒い | `python scripts/export_drawio.py <名前>.drawio --all-pages --scale 3` |
| 下側・右端が欠ける、欠けたと言われた（数千 px を超える図で、draw.io の描画が途中で打ち切られる） | `python scripts/export_drawio.py <名前>.drawio -f svg --all-pages` のあと、ページごとに `python scripts/raster_svg.py <名前>-<N>.svg --scale 2`（荒いとも言われたら 3） |

`raster_svg.py` は Edge か Chrome を使う（`--browser <msedge.exe か chrome.exe>` で指定できる）。長い辺 × 倍率が 16000px を超えると、倍率を下げて WARN を出す。Pillow があれば、下側が描かれていない PNG も WARN にする。終了コード: 0 書き出した / 1 書き出せない図がある / 2 引数の誤り・ブラウザが無い。ブラウザが無ければ、欠けたまま残った点として報告する。

撮り直したら、下と右の端を切り出して見る。
