---
name: cpp14-unit-test
description: 組込みC++14の単体テストをGoogleTestで作る。ヘッダのDoxygen（@retval・@sideeffect・@pre）から観点表を起こし、実装・実行・カバレッジ・トレース検査まで行う。単体テストが落ちたときの切り分けも担う。「単体テストを作って」「gtestで」「テストが落ちた」で使う。
---

# 組込み C++14 の単体テスト作成

既存の C++14 コードに、GoogleTest（gmock）の単体テストを毎回同じ順序・同じ完了条件で付けるスキル。

勘所は3つ。(1) **期待値は Doxygen から決める。実装から決めない** — 実装を見て期待値を書くと、実装の誤りがそのまま合格になる。観点表は `extract_spec.py` がヘッダから抜いた仕様（spec.json）だけを根拠に起こす。(2) **観点表をテストの仕様書にする** — テスト名は観点表のテストIDと一致させ、`check_traceability.py` で @retval・@sideeffect・@pre の取りこぼしを機械的に見つける。(3) **落ちたテストを弱めて通さない** — 失敗は「実装の不具合」「テストの誤り」「仕様の曖昧さ」に分け、実装の不具合はユーザーに報告する。

Doxygen を書く工程（設計からの実装）は `nextdesign-cpp14-implementation` の担当。既存コードのレビューは `cpp14-code-review`、動作不良の原因究明は `cpp14-defect-analysis`。

---

## ワークフロー

```mermaid
graph TD
    T0["T0 範囲と環境の確定"] --> T1["T1 仕様の抽出と観点表"]
    T1 -->|"★観点表レビュー・ユーザー確認"| T2["T2 テスト実装"]
    T2 -->|"★テストコードレビュー"| T3["T3 実行ループ（最大3周）"]
    T3 --> T4["T4 カバレッジ・突合・完了報告"]
    T1 -.タグの欠け.-> U["ユーザーに確認して止まる"]
    T3 -.実装の不具合・仕様の曖昧さ.-> U
    T4 -.未通過の分岐が仕様に無い.-> T1
```

| # | フェーズ | 入力 | 出力 |
|---|---|---|---|
| 0 | 範囲と環境の確定 | 依頼、リポジトリ | 対象ヘッダの一覧、ビルド・テスト・カバレッジの手段 |
| 1 | 仕様の抽出と観点表 | 対象ヘッダ | `work/unit-test/spec.json`、`work/unit-test/test-design.md` |
| 2 | テスト実装 | 観点表 | テストのソース、CMake の追記 |
| 3 | 実行ループ | テスト | `work/unit-test/test-log.txt`、`work/unit-test/review-log.md` |
| 4 | カバレッジ・突合・完了報告 | 全成果物 | 検査結果、完了報告 |

作業ファイルは対象リポジトリの `work/unit-test/` に置く。**サイクルの単位はクラス**。対象が5クラスを超えるときは、クラスごとに T1〜T3 を回し、終わったクラスを `review-log.md` の冒頭に書いて再開の目印にする。

---

## 手順

### T0: 範囲と環境の確定

1. `work/unit-test/` が既にあれば「作業の再開」の節に従う。
2. 対象のクラスとヘッダを確定する。指定が無ければ、ディレクトリ内のヘッダを一覧にして尋ねる。
3. リポジトリから次を調べて表にする。分からない項目は推測せずに尋ねる。

   | 項目 | 調べ方 |
   |---|---|
   | ビルド | `CMakeLists.txt` の有無。テスト用ターゲットが既にあるか |
   | GoogleTest | `find_package(GTest)` / `FetchContent` / 同梱。無ければ導入方法を提案して合意を得る。C++14 で使えるのは 1.16 系まで（1.17 から C++17 が要る） |
   | 依存の差し替え | インタフェース（純粋仮想）での注入か、テンプレート引数か、どちらも無いか |
   | 例外・RTTI・動的メモリ | コンパイルオプションと規約。例外禁止なら異常系は戻り値と `EXPECT_DEATH` で見る |
   | カバレッジ | gcov+gcovr / lcov（GCC・Clang）、OpenCppCoverage（MSVC）。無ければ取得しない |
   | 目標 | カバレッジ目標（C0・C1 の%）が規約にあるか。無ければ目標なしとし、未通過の一覧だけ出す |

4. 依存の差し替え手段が無いクラス（ハードウェアのレジスタや自由関数を直接呼ぶ）は、リンク時の差し替え（テスト用の偽の `.cpp` をリンクする）を提案する。**製品コードの形を変える案（インタフェースの追加など）は、ユーザーの合意なしに入れない。**

**完了条件**: 対象クラスの一覧と、上の表の全項目に値（または「取得しない」と理由）が入り、ユーザーの合意を得たこと。

### T1: 仕様の抽出と観点表

1. 仕様を抜き、観点表の骨組みを作る。

   ```
   python scripts/extract_spec.py <ヘッダ or ディレクトリ ...> -o work/unit-test/spec.json --skeleton work/unit-test/test-design.md
   ```

2. 終了コード 1 なら、出力の ERROR（欠けたタグ、読めないクラスの宣言、関数が0件）を関数ごとに一覧にしてユーザーに示し、**止まる**。@retval の成立条件や @sideeffect を自分で補って書かない。補うのは Doxygen を書いた側の仕事であり、推測で埋めると実装を正とするテストになる。ユーザーが「この内容で進めて」と内容を示したときだけ、その内容を観点表の根拠に書いて進む。
3. `references/test-design.md` を読み、骨組みの「〔要記入〕」を埋める。骨組みの行（@retval・@sideeffect・@pre・範囲つき @param）に加え、境界値・状態遷移・相互作用の行を足す。**実装（`.cpp`）はこの工程では開かない。**
4. ★観点表レビュー: `references/review-gates.md` の「1. 観点表」をサブエージェントに渡して独立にレビューさせる（渡すのは spec.json と観点表だけで、実装は渡さない）。サブエージェントを使えない環境では、自分で同じ項目を1件ずつ当て、当てた結果を `review-log.md` に残す。指摘は `assets/templates/review-log.md` の形式で記録する。
5. 観点の件数（区分ごと）と「未確定事項」をユーザーに示し、確認を得る。

**完了条件**: `review-log.md` の T1 の指摘がすべて fixed か accepted で、観点表に「〔要記入〕」が残っておらず、未確定事項にユーザーの回答を得たこと。
**戻り条件**: 観点を起こす途中でタグの欠けや矛盾に気づいたら、手順2と同じく一覧にして止まる。

### T2: テスト実装

1. `references/gtest-implementation.md` を読み、`assets/templates/gtest-template.cpp` を元にテストを書く。**観点表の1行 = テスト1本。テスト名はテストIDと完全に一致させる。**
2. CMake にテストのターゲットを足す（既にあれば追記）。製品コードはライブラリとしてリンクする。
3. ★テストコードレビュー: `references/review-gates.md` の「2. テストコード」を T1 と同じ方法で当てる。

**完了条件**: 観点表の全テストIDのテストがあり、ビルドが警告0で通り、T2 の指摘がすべて fixed か accepted であること。

### T3: 実行ループ（最大3周）

既存のテストが落ちたという依頼で始まったときは、T0〜T2 を飛ばしてここから入る。観点表とテストのソース、ログがそろっていることを確かめ、無ければ渡してもらう。

```
cmake --build build
ctest --test-dir build --output-on-failure > work/unit-test/test-log.txt 2>&1
python scripts/check_test_results.py --design work/unit-test/test-design.md --log work/unit-test/test-log.txt --tests <テストのソース>
```

終了コード 0 なら T4 へ。1 なら、失敗した1件ずつ観点表の「根拠」と照らして分類する。

| 分類 | 見分け方 | 対応 |
|---|---|---|
| テストの誤り | テストの入力・期待値が観点表と食い違う、フィクスチャの準備漏れ | テストを直す。`review-log.md` に記録する |
| 実装の不具合 | テストは観点表どおりで、実装の振る舞いが Doxygen と食い違う | **実装を直さない。** テストID・期待・実測・根拠を一覧にしてユーザーに報告し、`review-log.md` に状態 `reported` で記録する。そのテストは失敗のまま残す |
| 仕様の曖昧さ | Doxygen の記述からどちらとも読める | 観点表の未確定事項に足してユーザーに確認する |

- 1周 = 失敗の分類と対応を全件終えて再実行するまで。**3周で 0 にならなければ止まり**、残った失敗と分類を報告する。
- 「実装の不具合」と分類したテストは、ユーザーが実装を直すか、期待値の変更を指示するまで失敗のまま残す。その分は周回の上限に数えない。

**完了条件**: `check_test_results.py` が終了コード 0、または残った失敗がすべて「実装の不具合」としてユーザーに報告済み（`reported`）であること。

### T4: カバレッジ・突合・完了報告

1. T0 でカバレッジを取ると決めたなら取得し、未通過の行・分岐を一覧にする。未通過の分岐は、観点表の不足か、Doxygen に書かれていない振る舞いかを見分ける。後者は「仕様に無い分岐」としてユーザーに示す（観点を勝手に足さない。足すなら T1 に戻る）。
2. 突合する。

   ```
   python scripts/check_traceability.py --spec work/unit-test/spec.json --design work/unit-test/test-design.md --tests <テストのソース> --review-log work/unit-test/review-log.md
   ```

3. 次を報告する: 対象クラスと関数の数、観点の件数（区分ごと）、合格・失敗の件数、実装の不具合の一覧、カバレッジ（または取得しなかった理由）、accepted にした指摘と理由、GoogleTest の導入方法（find_package か FetchContent か）。

**完了条件**: `check_traceability.py` が終了コード 0 で、上の報告を示したこと。

---

## 作業の再開

`work/unit-test/` がある状態で始まったら、次の順に見て再開位置を決める。

| 状態 | 再開位置 |
|---|---|
| `spec.json` が無い | T1 の最初 |
| 観点表に「〔要記入〕」が残る、または T1 の指摘に open がある | T1 の手順3 |
| 観点表の ID のテストがソースに無い | T2 |
| `test-log.txt` が無い、または `check_test_results.py` が 1 | T3 |
| それ以外 | T4 |

再開位置と根拠（どのファイルのどの状態か）をユーザーに示してから続ける。

---

## スクリプト

すべて標準ライブラリのみ（Python 3.10 以上）。外部パッケージは使わない。

| スクリプト | 使い方 | 終了コード |
|---|---|---|
| `scripts/extract_spec.py` | `python scripts/extract_spec.py <ヘッダ or ディレクトリ ...> -o <spec.json> [--skeleton <test-design.md>] [--include-private]` | 0=タグの欠けなし / 1=タグの欠け・読めないクラス・関数が0件（出力は書く）/ 2=引数の誤り・ヘッダが無い |
| `scripts/check_test_results.py` | `python scripts/check_test_results.py --design <test-design.md> --log <ctest・gtest のログ> --tests <テストのソース ...>` | 0=全件実行・全件成功・アサーションあり / 1=不合格あり / 2=引数の誤り・観点表にIDが無い・ログが空 |
| `scripts/check_traceability.py` | `python scripts/check_traceability.py --spec <spec.json> --design <test-design.md> --tests <テストのソース ...> [--review-log <review-log.md>]` | 0=欠落なし / 1=欠落あり / 2=引数の誤り |

- `extract_spec.py` は class・struct の中の関数宣言と直前の Doxygen を対応づける。コンストラクタ・デストラクタ・`= delete`・`= default` と、クラスの外の自由関数は対象外。純粋仮想は `is_pure_virtual: true` にして観点を起こさない。対象は既定で public と protected、`--include-private` で private も含める。オーバーロードで引数型の頭文字が重なるときは、テストIDに `_2` などが付く。ヘッダの書式は `nextdesign-cpp14-implementation` のヘッダ雛形に合わせてある
- `check_test_results.py` は、観点表のIDが1件も実行されていない・FAILED・SKIPPED・`DISABLED_`・`GTEST_SKIP()`・アサーションの無いテストを不合格にする。観点表に無い `UT_` のテストは WARN。UTF-16 のログも読める
- `check_traceability.py` は、関数ごとの観点の有無、@retval の値ごと（同じ値が複数あれば個数分）・@sideeffect・@pre を指す根拠の有無、テストIDの重複とソースとの対応、期待結果の空欄と「〔要記入〕」の残り、`review-log.md` の未クローズ（`fixed`・`accepted`・`reported` 以外）と対応/理由の書き漏れを検査する。「正しく動くこと」の類だけの期待結果は WARN

---

## 参照ファイル

| ファイル | いつ読むか |
|---|---|
| `references/test-design.md` | T1。観点の起こし方、テストIDと観点表の書式、網羅の下限 |
| `references/gtest-implementation.md` | T2・T3。テストの書き方、モック、CMake、カバレッジの取り方 |
| `references/review-gates.md` | T1・T2 のレビュー |
| `assets/templates/test-design-template.md` | T1。骨組みを使わずに観点表を作るとき |
| `assets/templates/gtest-template.cpp` | T2。テストのソースの雛形 |
| `assets/templates/review-log.md` | T1〜T3。指摘の記録 |

---

## ハマりどころ

- 「テストが全部通るようにして」の依頼で、description に落ちたテストの話が無かった版では発火せず、モデルが実装を直して通した（2026-12-06 評価ケース3） → description に「テストが落ちた」を入れ、T3 に途中から入る手順を置いた

## 禁止事項

- 実装（`.cpp`）を読んでから期待値を決めること。実測値を期待値に書き写すこと
- 失敗するテストを `DISABLED_`・`GTEST_SKIP()`・アサーションの削除・期待値の緩和で通すこと
- 「実装の不具合」と分類した失敗を、ユーザーに報告せずに実装を直して通すこと。実装の修正はこのスキルの範囲外
- 欠けている Doxygen タグを推測で補って観点表の根拠にすること
- テストのために製品コードの可視性を変えること（`#define private public`、`friend` の追加を含む）
- `accepted` を自分で付けること。付けてよいのはユーザーの了承を得たときだけ
