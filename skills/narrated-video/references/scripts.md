# スクリプトの呼び出しと終了コード

コマンドの引数を変えるとき、終了コードの意味を確かめるときに読む。

## 目次

- [gemini_tts.py・voicevox_tts.py](#gemini_ttspyvoicevox_ttspy)
- [timeline.py](#timelinepy)
- [contact_sheet.py](#contact_sheetpy)
- [blender_render.py](#blender_renderpy)
- [agy_task.py](#agy_taskpy)

`contact_sheet.py` だけ Pillow が要る。ほかは標準ライブラリだけで動く。外部の前提は、Gemini は API キー、VOICEVOX はエンジンの起動、Blender は本体のインストール、agy は本体と対話モードでのサインイン。
どれも `--help` で使い方と終了コードが出る。`narration_io.py` は共通の処理を置いた内部モジュールで、直接は実行しない。

## gemini_tts.py・voicevox_tts.py

```
python scripts/gemini_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json> [--only id,id] [--model gemini-3.8-flash-tts]
python scripts/voicevox_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json> [--only id,id] [--host URL]
python scripts/voicevox_tts.py --list-speakers [--host URL]
```

シーンごとに wav を作り、長さを計って `narration.json`（`credit`・`speaker`・`scenes[]` の `id`・`text`・`subtitle`・`file`・`seconds`・`total_seconds`）に書く。`credit` は Gemini なら空。

- 声・話し方・速さ・文が前回と同じシーンは使い回し、変えたシーンだけ作る。`--only` に書いたシーンは同じでも作り直す
- 作れたシーンは `<out>/_done.json` に控える。途中で失敗しても、同じコマンドで続きから作れる
- Gemini は 429・5xx・時間切れ・切断を待って再試行する

| 終了コード | 意味 |
|---|---|
| 0 | 作った |
| 1 | Gemini: API キーが無い・認証に失敗。VOICEVOX: エンジンに接続できない |
| 2 | 引数・`scenes.json` の誤り |
| 3 | 合成に失敗 |

## timeline.py

```
python scripts/timeline.py <src/narration.json> --out <src/timeline.json> [--fps 30] [--tail 6] [--credit auto|<フレーム数>]
                           [--bpm N [--snap beat|bar] [--beats-per-bar 4] [--pattern four|half|break] [--bgm public/bgm/beat.wav]]
python scripts/timeline.py <src/narration.json> --check <src/timeline.json> --mp4-seconds <秒>
```

尺は `--bpm` なしなら `ceil(秒 × fps) + tail`、ありなら拍か小節の長さで切り上げる。`--credit auto` は `credit` が空なら 0。`--bgm` は指定の BPM・パターンでドラムを合成する。
終了コードは 0（作った・ずれなし）/ 1（動画の長さか、今の `narration.json` とずれている）/ 2（引数の誤り・入力が読めない）。

## contact_sheet.py

```
python scripts/contact_sheet.py <静止画フォルダ> <出力.png> [--cols 3]
```

`stills.mjs` で撮った静止画を1枚の一覧画像にする。終了コードは 0（作った）/ 1（静止画が無い）/ 2（引数の誤り・Pillow が無い。入れられなければ静止画を1枚ずつ開く）。

## blender_render.py

```
python scripts/blender_render.py --find [--blender PATH]
python scripts/blender_render.py <scene.py> --out <public/3d/<id>> --frames N [--fps 30] [--width 1920] [--height 1080] [--set key=value] [--blender PATH] [--timeout 900]
```

Blender を画面なしで起動してシーンスクリプトを実行し、連番 PNG が N 枚そろったかを確かめる。終了コードは 0（そろった）/ 1（Blender が見つからない）/ 2（引数の誤り）/ 3（異常終了・時間切れ・枚数不足。末尾のログを出す）。

## agy_task.py

```
python scripts/agy_task.py --find [--agy PATH]
python scripts/agy_task.py --workdir <作業フォルダ> --brief <その中のブリーフ.md> [--expect <相対パス> ...]
                           [--images N --collect-images <保存先>] [--mode accept-edits|plan]
                           [--timeout 1200] [--image-wait 180] [--log-dir <フォルダ>] [--model NAME]
python scripts/agy_task.py --workdir <作業フォルダ> --collect-only <会話ID> --images N --collect-images <保存先>
python scripts/agy_task.py --check [--agy PATH]
```

ブリーフを読んで作業するよう agy に `-p` で頼み、終わったら次をして、結果を JSON で標準出力に出す。相対パスは `--workdir` 基準。

- `--expect` のファイルが今回書かれたかを調べる
- 頼んでいないファイルが変わっていれば、`agy/rejected/` に退避して元に戻す（失敗・時間切れで終わったときも）
- 画像を agy の会話フォルダ（`~/.gemini/antigravity-cli/brain/<会話ID>/`）から写す。`--collect-only` は agy を呼ばずに画像だけ回収し直す

`--find` は agy の場所と版だけを調べる（モデルを呼ばない）。`--check` はモデルを1回呼ぶので、ユーザーが頼んだとき以外は使わない。終了コードの意味と対処は `references/agy.md` の「終了コードと対処」。
