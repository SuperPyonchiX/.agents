---
name: narrated-video
description: 台本からナレーションを作り Remotion で尺を合わせて字幕つき MP4 にする。解説動画、章ごとに3Dの世界を描く3D解説（挿絵は agy）、ビート同期の告知・CM に対応。声は Gemini TTS か VOICEVOX。「解説動画にして」「告知動画を作って」で使う。Remotion の書き方は remotion-best-practices。
---

# ナレーション付きの動画を作る

台本 → 音声 → 尺の決定 → 画面 → 書き出しの順に進める。**音声の長さを先に確定させてから画面の尺を決める。** 画面を先に作って音声を後から当てると、読み終わる前にシーンが切り替わる。

勘所は5つ。(1) **尺の正本は音声とタイムライン** — 音声スクリプトが wav の長さを `narration.json` に書き、`timeline.py` がそこから各シーンの開始と尺を `timeline.json` に決める。雛形はそれを読むだけで、手で秒数を書かない。(2) **告知・CM は拍に合わせる** — シーンの切り替えと動きを BPM の格子にそろえると、短い指示でも編集された動画に見える。(3) **3D は透過 PNG の連番にして 2D に重ねる** — Blender が2回で通らなければ Three.js に切り替える。(4) **読み間違いとリズムは人の耳でしか分からない** — 最後にユーザーに聞いてもらう工程を省かない。(5) **3D解説の章の世界は自分で書き、挿絵だけ agy に頼む** — 画像の生成は agy（Antigravity CLI）にしかできないので、挿絵だけを1本の動画で1回の呼び出しにまとめて頼む（agy の枠は週や数時間単位でしか戻らない）。回収した画像は目で見てから使い、agy の「できました」は根拠にしない。

Remotion の書き方（アニメーション、レイアウト、フォント、画像）は `remotion-best-practices` スキルに従う。このスキルが持つのは、音声・尺・拍・3D 素材・字幕の部分。

## ワークフロー

```
N0 準備（3つ決める） → N1 台本（承認） → N2 音声 → N2b タイムライン → [N2c 3D 素材]
    → [N3 組み立て → N4 検証] を最大3周 → N5 試聴（承認） → N6 納品
         ↑____________ 読み間違い・リズム・内容の直し（該当シーンだけ） ____________|
```

| # | 工程 | 出力 |
|---|---|---|
| 0 | 準備 | 種類・音声エンジン・3D の決定、Remotion プロジェクト |
| 1 | 台本 | `scenes.json`（ユーザー承認済み） |
| 2 | 音声 | `public/narration/<id>.wav`、`src/narration.json` |
| 2b | タイムライン | `src/timeline.json`（告知・CM なら `public/bgm/beat.wav` も） |
| 2c | 3D 素材 | `public/3d/<id>/0001.png〜`（Blender）、3D解説は `src/chapters/<章id>.tsx` と `public/img/<章id>/` |
| 3 | 組み立て | `src/NarratedVideo.tsx`、`out/<名前>.mp4` |
| 4 | 検証 | 尺の突き合わせ結果、シーンごとの静止画 |
| 5 | 試聴 | 直すシーンの一覧（無ければ空） |
| 6 | 納品 | MP4 のパスとクレジット表記 |

## 手順

### N0: 準備

1. 次の項目をユーザーに決めてもらう。依頼文から明らかなものは聞かずに決め、決めた値を1行で伝える。

   | 決めること | 選択肢 | 既定 |
   |---|---|---|
   | 種類 | 解説（落ち着いて説明する）／3D解説（章ごとに3Dの世界を描く5分以上の解説。`references/explainer-3d.md`）／告知・CM（15〜30秒、ビートに合わせて動く） | 依頼文から判断。ニュースや研究を章立てで語る長めの動画なら3D解説 |
   | 音声 | Gemini（感情・テンションを指示できる。台本が Google に送られる）／VOICEVOX（無料・ローカル） | Gemini。3D解説、社外秘の台本、API キーが無いときは VOICEVOX |
   | 3D | なし／Blender／Three.js（自分で書く）／agy（章の世界のコードも agy に書かせる。章ごとに agy の枠を大きく使い、字幕の全文が Google に送られる。`references/agy.md`） | なし。告知・CM で立体的な見せ場が要るときは Blender。3D解説は Three.js（自分で書く）。agy はユーザーが「章も agy で」と言ったときだけ |
   | 挿絵（3D解説のみ） | なし／agy（画像生成。1本の動画で1回の呼び出し） | agy。ユーザーが要らない・agy の枠を使いたくないと言えば、なし |

   撮影済みの実写素材を切ってつなぐ編集や、ナレーションの無い動画はこのスキルの対象外。そう伝えて、ナレーション無しなら `remotion-best-practices` で作るか聞く。

2. 作業先を決める。既存の Remotion プロジェクトがあればそこ、無ければ `remotion-best-practices` の手順で作る（`npx create-video@latest --yes --blank --no-tailwind <名前>` の後に `npm install`）。
3. `npx remotion add @remotion/media` で音声コンポーネントを入れる。
4. 選んだものの準備を確かめる。

   | 選んだもの | 確かめ方 | 通らないとき |
   |---|---|---|
   | Gemini | 環境変数 `GEMINI_API_KEY` があること（値は表示しない） | `references/gemini-tts.md` の「API キー」を案内する。待てなければ VOICEVOX にするか聞く |
   | VOICEVOX | `python scripts/voicevox_tts.py --list-speakers` が終了コード 0 | `references/voicevox.md` の「エンジンの起動」 |
   | Blender | `python scripts/blender_render.py --find` が終了コード 0 | `references/blender.md` の「導入」。承認が無ければ Three.js にする |
   | agy（挿絵か章） | `python scripts/agy_task.py --find` が終了コード 0（モデルを呼ばない。`--check` は枠を使うので使わない） | agy が無ければ挿絵なしにするか聞く |

5. 話者（VOICEVOX の style id か Gemini のボイス名）を決めてもらう。指定が無ければ候補を2〜3個挙げる。

**完了条件**: 手順1の決定と話者が決まり、手順4の確かめ方がすべて通っていること。agy だけは、見つからなければ挿絵なし（章は自分で書く）に決め直して進めてよい。

**戻り条件**: どの音声エンジンも使えない場合は、導入方法を案内して止まる。

### N1: 台本

1. 選んだ音声エンジンの資料の「台本の書き方」を読む（Gemini は `references/gemini-tts.md`、VOICEVOX は `references/voicevox.md`）。
2. プロジェクト直下に `scenes.json` を書く。形は使う音声スクリプトの冒頭コメントのとおり。告知・CM は1シーン1文・5秒以内にする。
3. シーンごとに「字幕」「画面に出すもの」「3D の有無」（Gemini なら「話し方」も）を表にしてユーザーに見せ、承認を得る。3D解説は先に `references/explainer-3d.md` の「台本の型」に沿って書き、表に章の区切り・章の世界・出典を足し、承認後に `src/chapters.json` を書く。

**完了条件**: `scenes.json` があり、全シーンの内容についてユーザーの承認を得たこと。3D解説は `src/chapters.json` に全シーンが重複なく入っていること。

### N2: 音声

```
python scripts/gemini_tts.py scenes.json --out public/narration --manifest src/narration.json
python scripts/voicevox_tts.py scenes.json --out public/narration --manifest src/narration.json
```

選んだエンジンの方だけを実行する。声・話し方・文が前回と同じシーンは使い回し、変えたシーンだけ作る。
話者を試すときは、1シーンだけの `try.json` を書いて `--out out/try --manifest out/try.json` で作り、聞いてもらう。

**完了条件**: 終了コード 0 で、全シーンの秒数が標準出力に出たこと。

**戻り条件**: 終了コード 1 は N0 の手順4に戻る。2 は `scenes.json` を直す。3（合成に失敗）は同じコマンドで続きから作る（作れたシーンは残っている）。それでも 3 なら止まって報告する。

### N2b: タイムライン

解説:

```
python scripts/timeline.py src/narration.json --out src/timeline.json
```

告知・CM（先に `references/beat-sync.md` を読み、BPM・パターン・`--snap` を決める）:

```
python scripts/timeline.py src/narration.json --out src/timeline.json --bpm 124 --pattern four --bgm public/bgm/beat.wav
```

**完了条件**: 終了コード 0 で、シーンごとの開始・中央・尺の表が出たこと。この表の値を N2c と N4 で使う。

### N2c: 3D 素材（3D を使うときだけ）

3D解説は Blender を使わない。先に `references/explainer-3d.md` の「下準備」を済ませる。挿絵を使うなら `references/agy.md` の「挿絵を作る」で agy の呼び出しをバックグラウンドで始め（1本の動画で1回、足りなければもう1回まで）、待つあいだに `references/explainer-3d.md` の「章の世界を書く」で章ごとに `src/chapters/<章id>.tsx` を書く。ユーザーが章も agy で、と指定したときだけ `references/agy.md` の「章の世界を任せる」に従う（1章あたり通算2回まで、通らなければ自分で書く。挿絵の呼び出しは章をすべて終えてから）。終わったら N3 へ進む。

Blender は `references/blender.md` を読み、3D を使うシーンごとに作る。

```
for シーン in 3D を使うシーン:
    試行 = 0
    while 試行 < 2:
        scene_template.py をもとに blender/<id>.py を書く（2回目は前回のログを見て直す）
        python scripts/blender_render.py blender/<id>.py --out public/3d/<id> --frames <枚数> [--set ...]
        if 終了コード 0 かつ 1枚目と最後の1枚を開いて意図どおり:
            break
        試行 += 1
    else:
        そのシーンは Three.js（references/blender.md の「Three.js に切り替える」）で作ると決め、N3 で書く
```

**完了条件**: 3D を使う全シーンについて、連番 PNG がそろって目で確かめたか、Three.js で作ると決まったこと。3D解説は全章の `src/chapters/<章id>.tsx` があり、`npx tsc --noEmit` が通り、挿絵は振り分け終えたか無しと決めたこと。

### N3〜N4: 組み立てと検証（最大3周）

```
N3 (初回のみ): assets/templates/NarratedVideo.tsx を src/ に、assets/templates/stills.mjs をプロジェクト直下にコピーし、
             Root.tsx で <NarratedComposition /> を登録する
             3D解説は N2c の前に下準備で済んでいる。挿絵を使うなら references/explainer-3d.md の「挿絵の重ね方」
for 周回 in 1..3:
    N3: SCENE_VISUALS にシーンごとの画面を書く（remotion-best-practices に従う。
        3D は <BlenderClip>、拍に合わせる動きは useBeat()。references/beat-sync.md）
        npx tsc --noEmit → エラーなら直す
    N4: N2b の表の「中央」（告知・CM は「開始」も）のフレームをまとめて撮り、一覧画像を開いて確かめる
          node stills.mjs out/st <番号> <番号> ...
          python scripts/contact_sheet.py out/st out/st.png
          - 字幕が画面の要素と重なっていないか、はみ出していないか
          - 画面がそのシーンの字幕の内容と合っているか
          - 3D の素材が欠けていないか、背景と自然につながっているか
          - クレジットがある（timeline.json の credit が空でない）なら最後に出ているか
        3D解説は各章の頭と終わりのフレームも撮り、references/explainer-3d.md の「検査」を当てる
    if 直す点が無い:
        break
    直す点だけを直す
else:
    3周しても直す点が残る → 残った点を添えて現状を提示し、判断を仰ぐ

書き出し（直す点が無くなってから1回。長い動画は数十分かかるのでバックグラウンドで）:
    npx remotion render Narrated out/<名前>.mp4
    映像の長さを測る
      npx remotion ffprobe -v error -select_streams v:0 -show_entries stream=duration -of csv=p=0 out/<名前>.mp4
    python scripts/timeline.py src/narration.json --check src/timeline.json --mp4-seconds <測った秒数>
      終了コード 1 → 「今の narration.json から作ったものでない」なら N2b からやり直す。
      長さのずれなら、雛形の Composition が timeline.json 以外から尺を取っている。timeline.json に戻す
```

**完了条件**: `timeline.py --check` が終了コード 0、全シーンの静止画を目で見て直す点が無いこと。

### N5: 試聴

1. MP4 を `reveal-file` スキルでエクスプローラーに表示し（無ければパスを伝える）、ユーザーに通しで聞いてもらう。
2. 読み間違い・話し方・間・リズムのずれ・BGM の大きさ・内容の直しを、シーン id つきで受け取る。
3. 直すものがあれば、該当シーンの `text`・`subtitle`・`style` を直して N2 と同じコマンドを実行し（直したシーンだけ作られる。文を変えずに言い直させるシーンは `--only s02` を足す）、N2b からやり直す（尺が変わるため）。BGM の大きさだけなら雛形の `BGM_VOLUME` を変えて書き出しからやり直す。
   戻ったときの N3〜N4 は新しく1周目から数える。試聴からの戻りは2回まで。超えたら残りを一覧にして相談する。

**完了条件**: ユーザーから「このままでよい」の回答を得たこと。

### N6: 納品

MP4 のパスと全体の秒数を伝える。VOICEVOX ならクレジット表記（`VOICEVOX:キャラ名`）と、公開前に使ったキャラの利用規約を確認するよう添える（`references/voicevox.md`）。Gemini なら、公開先が AI 生成音声の開示を求めるか（YouTube の「改変または合成されたコンテンツ」など）を確認するよう添える。`--bgm` で作った仮のドラムのまま公開するかも確かめる。エンジン単体を起動していたら止める。

## ハマりどころ

- `npx remotion add @remotion/three` だけでは `three` の型定義が入らず `tsc` が落ちる → `references/explainer-3d.md` の「下準備」の手順1で `three`・`@react-three/fiber`・`@types/three` も入れる
- `<mesh>` などが JSX の型に無いと言われて `tsc` が落ちる → `ExplainerKit.tsx` に `import type {} from "@react-three/fiber"` が残っているか見る（fiber の型は fiber を import したファイルがあるときだけ読まれる）
- 章の世界が `<ThreeCanvas>` の中で `useChapter()` を呼ぶと、context が届かずレンダリングが止まる → 外で呼んで frame を props で渡す（ブリーフの「守ること」に書いてある）
- agy の画像は作業フォルダではなく agy の会話フォルダに出る → `agy_task.py --images` で回収する。agy にコピーさせない
- `agy_task.py --check` はモデルを1回呼ぶので、使うたびに agy の枠が減る → 準備では `--find` だけにし、サインイン切れは本番の呼び出しの終了コード 1 で知る

## 禁止事項

- **尺を手で書くこと**（`durationInFrames` や `from` に秒数から暗算した値を直書きするなど）。尺は必ず `timeline.json` から取る。
- **ユーザーに聞いてもらわずに完成とすること。** 静止画の検証では読み間違いもリズムのずれも分からない。
- **VOICEVOX のクレジット表記を消すこと。** 説明欄に書く場合を除き、クレジット画面は残す。
- **ユーザーが Gemini を選んでいないのに台本を Gemini に送ること。** 社外秘の台本は送らない。
- **API キーの値を会話に出すこと、ファイルに書くこと。** 環境変数から読ませる。
- **Blender を3回以上試すこと。** 2回で通らなければ Three.js に切り替える。
- **agy を必要以上に呼ぶこと。** 挿絵は1本の動画で2回まで、章の世界（ユーザーが指定したとき）は1章あたり2回まで（時間切れ・画像不足・大きな直しのやり直しも数える。`--collect-only` は数えない）。`--check` はユーザーが頼んだとき以外走らせない。サインイン切れ（終了コード 1）は回数に数えない。`--dangerously-skip-permissions` で動かさない。
- **ユーザーの承認なしに、社外秘の台本を agy に渡すこと。** ブリーフには字幕の全文が入り、Google に送られる。
- **agy の返事だけで完了とすること。** ファイルの実在・型チェック・静止画で確かめる。
- 3D モデル・BGM・画像を、利用条件を確かめずにネットから取ってきて使うこと。

## スクリプト

`gemini_tts.py`・`voicevox_tts.py`・`timeline.py`・`blender_render.py`・`agy_task.py` はすべて標準ライブラリのみで動く。`contact_sheet.py` だけ Pillow が要る。外部の前提は、Gemini は API キー、VOICEVOX はエンジンの起動、Blender は本体のインストール、agy は本体と対話モードでのサインイン。

`scripts/gemini_tts.py` — N2・N5 で使う（Gemini を選んだとき）。

```
python scripts/gemini_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json> [--only id,id] [--model gemini-3.8-flash-tts]
```

`voicevox_tts.py` と同じ形の `narration.json` を書く（`credit` は空）。429・5xx・時間切れ・切断は待って再試行する。終了コードは 0（作った）/ 1（API キーが無い・認証失敗）/ 2（引数・入力の誤り）/ 3（合成に失敗）。

`scripts/voicevox_tts.py` — N0（話者一覧）と N2・N5 で使う（VOICEVOX を選んだとき）。

```
python scripts/voicevox_tts.py --list-speakers [--host URL]
python scripts/voicevox_tts.py <scenes.json> --out <public/narration> --manifest <src/narration.json> [--only id,id] [--host URL]
```

シーンごとに wav を作り、長さを計って `narration.json`（`credit`・`speaker`・`scenes[]` の `id`・`text`・`subtitle`・`file`・`seconds`・`total_seconds`）に書く。前回と同じ内容のシーンは使い回し、`--only` に書いたシーンは必ず作り直す（`gemini_tts.py` も同じ。共通の処理は内部モジュール `narration_io.py`）。終了コードは 0（作った）/ 1（エンジンに接続できない）/ 2（引数・入力の誤り）/ 3（合成に失敗）。

`scripts/timeline.py` — N2b（作る）と N4（確かめる）で使う。

```
python scripts/timeline.py <src/narration.json> --out <src/timeline.json> [--fps 30] [--tail 6] [--credit auto|<フレーム数>]
                           [--bpm N [--snap beat|bar] [--beats-per-bar 4] [--pattern four|half|break] [--bgm public/bgm/beat.wav]]
python scripts/timeline.py <src/narration.json> --check <src/timeline.json> --mp4-seconds <秒>
```

尺は `--bpm` なしなら `ceil(秒 × fps) + tail`、ありなら拍か小節の長さで切り上げる。`--credit auto` は `credit` が空なら 0。`--bgm` は指定の BPM・パターンでドラムを合成する。終了コードは 0（作った・ずれなし）/ 1（動画の長さか、今の `narration.json` とずれている）/ 2（引数の誤り・入力が読めない）。

`scripts/blender_render.py` — N0（`--find`）と N2c で使う。

```
python scripts/blender_render.py --find [--blender PATH]
python scripts/blender_render.py <scene.py> --out <public/3d/<id>> --frames N [--fps 30] [--width 1920] [--height 1080] [--set key=value] [--blender PATH] [--timeout 900]
```

Blender を画面なしで起動してシーンスクリプトを実行し、連番 PNG が N 枚そろったかを確かめる。終了コードは 0（そろった）/ 1（Blender が見つからない）/ 2（引数の誤り）/ 3（異常終了・時間切れ・枚数不足。末尾のログを出す）。

`scripts/contact_sheet.py` — N4（3D解説は N2c でも）で、`stills.mjs` で撮った静止画を1枚の一覧画像にする。

```
python scripts/contact_sheet.py <静止画フォルダ> <出力.png> [--cols 3]
```

終了コードは 0（作った）/ 1（静止画が無い）/ 2（引数の誤り・Pillow が無い。入れられなければ静止画を1枚ずつ開く）。

`scripts/agy_task.py` — N0（`--find`）と N2c（3D解説の挿絵、指定があれば章の世界）で使う。

```
python scripts/agy_task.py --find [--agy PATH]
python scripts/agy_task.py --check [--agy PATH]
python scripts/agy_task.py --workdir <プロジェクト> --brief <workdir 内のブリーフ.md> [--expect <相対パス> ...]
                           [--images N --collect-images <public/img/<章id>>] [--mode accept-edits|plan]
                           [--timeout 1200] [--image-wait 180] [--log-dir agy/logs] [--model NAME]
python scripts/agy_task.py --workdir <プロジェクト> --collect-only <会話ID> --images N --collect-images <dir>
```

ブリーフを読んで作業するよう agy に `-p` で頼み、終わったら `--expect` のファイルが今回書かれたかと、頼んでいないファイルが変わっていないかを調べ（変わっていれば `agy/rejected/` に退避して元に戻す）、画像を agy の会話フォルダ（`~/.gemini/antigravity-cli/brain/<会話ID>/`）から写す。時間切れは agy をプロセスごと止める。`--collect-only` は agy を呼ばずに画像だけ回収し直す。`--find` は agy の場所と版だけを調べる（モデルを呼ばない）。`--check` はモデルを1回呼ぶので、ユーザーが頼んだとき以外は使わない。相対パスは `--workdir` 基準。結果を JSON で標準出力に出す。終了コードは 0（そろった。`--find` は見つかった）/ 1（agy が無い・サインインしていない）/ 2（引数の誤り）/ 3（時間切れ・異常終了・status が SUCCESS でない・出力が読めない）/ 4（ファイルか画像が足りない、または頼んでいない変更があった）。

## テンプレートと参照ファイル

| ファイル | 使うとき |
|---|---|
| `assets/templates/NarratedVideo.tsx` | N3 の初回にコピーする。シーンの並べ方・音声・BGM・字幕・クレジット・`useBeat()`・`BlenderClip` が入っている |
| `assets/templates/ExplainerKit.tsx` | 3D解説の下準備でコピーする。章の位置（`useChapter()`）・画面上の札・`chapterVisuals()`・3D の中の日本語の看板（`TextSign`）が入っている |
| `assets/templates/ChapterParts.tsx` | 3D解説で章を自分で書くとき、下準備で `src/chapters/common.tsx` にコピーする（カメラ・光・ロボット・出現の動き・挿絵の札） |
| `assets/templates/ChapterPerson.tsx` | 3D解説で人が出る章を自分で書くとき、下準備で `src/chapters/person.tsx` にコピーする（コードだけで作る人。立つ・歩く・手を振る・指さす） |
| `assets/templates/stills.mjs` | N3 の初回（3D解説は下準備）でプロジェクト直下にコピーし、N2c・N4 で複数フレームの静止画をまとめて撮る（`node stills.mjs <出力フォルダ> <frame> ...`。コンポジション id は `Narrated`） |
| `assets/agy/chapter-brief.md` | 3D解説の N2c で章の世界を書くとき（自分で書くときは仕様として読む。agy に任せるときはブリーフとして埋める） |
| `assets/agy/image-brief.md` | 3D解説の N2c で、挿絵をまとめて agy に頼むとき |
| `references/explainer-3d.md` | N0 で3D解説を選んだとき、N1 で台本を書く前、N2c の前（下準備）、N3・N4 の前 |
| `references/agy.md` | N0 で挿絵を agy にすると決めたとき、N2c で挿絵（か章）を agy に頼む前、agy が失敗したとき |
| `assets/blender/scene_template.py` | N2c で Blender のシーンを書き始めるとき |
| `references/gemini-tts.md` | N0 で Gemini を選んだとき（API キー・料金・ボイス）、N1 で台本を書く前 |
| `references/voicevox.md` | N0 で VOICEVOX を選んだとき（エンジンの起動）、N1 で台本を書く前 |
| `references/beat-sync.md` | 告知・CM で N2b の BPM を決める前、N3 で拍に合わせた動きを書く前 |
| `references/blender.md` | N0 で Blender が見つからないとき、N2c で素材を作る前、Three.js に切り替えるとき |
