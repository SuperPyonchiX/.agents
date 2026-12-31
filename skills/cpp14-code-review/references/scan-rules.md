# スキャンルールとスクリプトの使い方

R1（機械スキャン）と R5（是正確認）で読む。**毎回読むこと。**

- [確度の意味](#確度の意味)
- [ルール一覧](#ルール一覧)
- [誤検知と見逃しの典型パターン](#誤検知と見逃しの典型パターン)
- [スクリプトの使い方](#スクリプトの使い方)
- [出力形式](#出力形式)

## 確度の意味

スキャナが出すのは**指摘ではなく候補**。確度3段階で、後工程での扱いが違う。

| 確度 | 意味 | R2 でやること |
|---|---|---|
| `high` | 構文上ほぼ確実に違反。誤検知は稀 | 原則そのまま採用する。落とすなら理由を書く |
| `medium` | 違反の可能性がある。文脈次第で正当 | **1件ずつ採否を判定する。** 判定しないまま残さない |
| `policy` | プロジェクト方針次第で違反にも正当にもなる | `work/review-scope.json` の方針3点に照らして判定する |

`--scope` を渡すと `policy` ルールは方針に従って有効化・無効化され、`policy` 確度の候補は出なくなる。渡さない場合はすべて `policy` として出るので、R2 で全件を判定することになる。**R0 で方針を確定させてから R1 を実行するほうが手戻りが少ない。**

## ルール一覧

「規約」の列は、根拠の列に書く番号。MathWorks が公開している AUTOSAR C++14 の一覧（<https://www.mathworks.com/help/bugfinder/autosar-cpp-14.html>）と突き合わせてある（2026-12-31）。要旨と例外は、手元の規約資料（`cpp14-rule-reference`）で確かめてから指摘に使う。`—` は対応する1本の規則が無いもので、番号を作らない。

### high — 構文で確定する

| ルールID | 規約 | 検出する内容 | 補足 |
|---|---|---|---|
| `CAST-001` | A5-2-2 | C スタイルキャスト `(T)expr`。独自の型らしい名前（大文字始まり）は `medium` で出す | `static_cast` 等を使い分ける。`reinterpret_cast` は A5-2-4 で別に禁止 |
| `BAN-001` | A4-10-1 | `NULL` の使用 | `nullptr` を使う |
| `BAN-002` | M7-3-4 | `using namespace`（ヘッダ・ソースとも） | ヘッダなら M7-3-6 にも当たり、取り込んだ側の名前空間を汚染する |
| `BAN-003` | A18-5-1 | `malloc` / `calloc` / `realloc` / `free` | C のメモリ API を使わない |
| `BAN-004` | M18-0-3 | `system` / `getenv` / `exit` / `abort` / `atexit` | 環境依存 API を使わない（`atexit` は規則の列挙に無いが、同じ理由で候補にしている） |
| `BAN-005` | A16-0-1 | 関数形式マクロ `#define F(x) ...` | `constexpr` 関数か `inline` 関数にする |
| `BAN-006` | A8-4-1 | 可変長引数 `...`（関数宣言・定義） | 型安全でない。テンプレートのパラメータパックは対象外 |
| `CTRL-001` | A6-6-1 | `goto` | — |
| `CTRL-002` | M6-4-6 | `default` の無い `switch` | 全列挙子を書いた場合も置く |
| `CTRL-003` | M6-4-1（`if`・`else`）/ M6-3-1（ループ） | `if` / `else` / `for` / `while` の本体でブレースを省略 | 1文でも省略しない。`else if` の連鎖は対象外 |
| `MNT-001` | — | `TODO` / `FIXME` / `XXX` / `HACK` の残存 | 出荷コードに未完了の印を残さない |

### medium — 文脈で判定する

| ルールID | 規約 | 検出する内容 | 判定のしかた |
|---|---|---|---|
| `TYPE-001` | A3-9-1 | 可変幅の整数型宣言（`int` / `long` / `short` / 数値用途の `char` / `unsigned`） | `<cstdint>` の固定幅型にすべきか。標準 API の戻り値受けは正当な場合がある |
| `TYPE-002` | M6-2-2 | 浮動小数点のリテラルとの `==` / `!=` 比較 | 許容誤差との比較にすべきか。`0.0` との比較でも意図が要る |
| `CLS-001` | A12-1-4 | 引数1つで呼べるコンストラクタ（2つ目以降が既定値つきを含む）に `explicit` が無い | 規則の対象は基本型の引数。それ以外の型は、暗黙変換を意図しているかで判定する |
| `CLS-002` | A12-4-1 | `virtual` を持つクラスのデストラクタが非 `virtual`、または未宣言 | 多態的に `delete` されるか。されないなら `protected` 非 virtual が正解 |
| `CLS-003` | A12-0-1 | Rule of Five / Zero 違反（デストラクタ・コピー・ムーブの一部だけ宣言） | 残りを `= default` / `= delete` で明示する |
| `CLS-004` | A10-3-2 | 派生クラスの `virtual` 宣言に `override` / `final` が無い | 基底に同名の仮想関数があるか。新規の仮想関数なら正当 |
| `FUNC-001` | A7-5-2 | 直接再帰（関数が自身を呼ぶ） | スタック使用量が静的に見積もれるか。深さ上限が `@note` にあるか |
| `MNT-002` | A5-1-1 | マジックナンバー（値が 0・1・2 のものと、値に名前を付けているだけの行を除く数値リテラル。`const` の付いた変数でも、計算の途中に書かれた数値は出す。`0x40021000`・`100U`・`1.5F` も出す） | 意味のある値なら定数化する。配列サイズやビット位置は特に |
| `MNT-003` | — | 関数が既定 60 行を超える | 責務が1つか。分割してテストが壊れないか |
| `CTRL-004` | M6-4-5 | `case` の本体が必ず抜けて終わらない（次の `case` へ落ちる）。`if (x) { break; }` だけでは抜けたとみなさない | 規則が認める終わり方は無条件の `break` か `throw` で、コメントによる免除は無い。意図的なら逸脱として扱う |

### policy — 方針次第

| ルールID | 規約 | 検出する内容 | 有効になる方針 |
|---|---|---|---|
| `POL-001` | — | `throw` / `try` / `catch` | 例外禁止（`exceptions: "forbidden"`）。AUTOSAR は例外を一律には禁じていないので、根拠はプロジェクトの方針 |
| `POL-002` | A18-5-2 | 生の `new` / `delete` | 動的メモリ禁止（`dynamic_memory: "forbidden"`）。`init_only` の場合は候補として残し、初期化時のみか R2 で判定する |
| `POL-003` | A5-2-1（`dynamic_cast` だけ。推奨） | `dynamic_cast` / `typeid` | RTTI 禁止（`virtual_rtti: "forbidden"`） |

## 誤検知と見逃しの典型パターン

**誤検知は、そのまま採用すると信用を落とす。見逃しは、候補が 0 件でも違反が無いことにはならない。** どちらも R2 で必ず確認する。

出るが、違反とは限らない形:

| ルールID | 出る形 | 見分け方 |
|---|---|---|
| `CAST-001`（medium） | `(Handler)(x)` のように、括弧の中が関数や変数のとき | 名前が型かを宣言で確かめる |
| `MNT-002` | 配列の次元、シフト量、ビットフィールドの幅、レジスタの番地 | 定義側は正当。使用側にリテラルが散っているかを見る |
| `TYPE-001` | 外部 API・C ライブラリのシグネチャに合わせた宣言 | 外部インタフェースに合わせている箇所は正当 |
| `CLS-001` | `std::initializer_list` を受け取るコンストラクタ、変換を目的とした型 | 暗黙変換を意図しているか |
| `CLS-004` | 派生クラスで新しく足した仮想関数、基底がレビュー範囲外 | 基底が範囲外なら「判定不能」として `rejected` にし、理由に書く |
| `FUNC-001` | 同名の別関数（引数の型が違うオーバーロード）の呼び出し | 呼び出し先が本当に自分自身か確認する |
| `CTRL-004` | 戻らない関数（`std::exit` など）や無限ループで終わる `case` | 後ろへ進む経路が本当に無いか確認する |

スキャナが見ない形（目視で当てる）:

| ルールID | 見ない形 |
|---|---|
| 全部 | マクロを展開した後のコード。マクロを多用した箇所は、マクロの中身と使っている所を読む |
| `CAST-001` | 小文字で始まる独自の型（`(my_speed)x`。`_t` で終わる名前は出す）、関数の形の変換（`Speed(x)`・`int(x)`） |
| `TYPE-002` | 変数どうしの比較（`a == b`。型を知らないため） |
| `CLS-004` | `virtual` も `override` も付けずに基底の仮想関数を上書きしている宣言 |
| `FUNC-001` | 別の関数を挟む間接再帰、`Motor::Run()` のようにクラス名を付けた呼び出し |
| `CTRL-003` | 波括弧ごとマクロに入れた制御文 |
| `CTRL-004` | `return`・`continue` で終わる `case`（M6-4-5 の文面が認めるのは `break` と `throw` だけ。扱いはプロジェクトの解釈に従う） |

スキャナは**文字列リテラルとコメントを除去してから**判定するので、それらの中の該当語は検出されない。`#if 0` の中は、除去せずに走査する。

## スクリプトの使い方

### `scripts/scan_cpp_rules.py`

```
python scripts/scan_cpp_rules.py --scope work/review-scope.json -o work/scan-report.json
python scripts/scan_cpp_rules.py src/ include/ -o work/scan-report.json
python scripts/scan_cpp_rules.py --scope work/review-scope.json --tidy-log build/tidy.log -o work/scan-report.json
```

| 引数 | 意味 |
|---|---|
| 位置引数 | 対象のファイルまたはディレクトリ。`--scope` を使う場合は省略できる |
| `--scope <path>` | `work/review-scope.json` を読み、対象ファイルと方針3点を取得する |
| `--tidy-log <path>` | clang-tidy / PC-lint 形式のログを取り込む。複数回指定できる |
| `--max-function-lines <n>` | `MNT-003` の閾値。既定 60 |
| `-o <path>` | JSON の出力先。省略時は標準出力に JSON を出さず、要約のみ表示する |

| 終了コード | 意味 |
|---|---|
| 0 | 実行成功。**検出件数の多寡によらず 0**（検出はレビューの入力であってゲートではない） |
| 1 | 実行エラー（対象が存在しない、scope が読めない、`mode` が `diff` なのに `changed_lines` が無い、出力先に書けない） |
| 2 | 引数の指定ミス |

標準出力には確度別・ルール別の要約を出す。詳細は `-o` で指定した JSON を読む。UTF-8 と Shift_JIS のソースを読める。

**走査しなかったファイル（C/C++ の拡張子でないもの）と `build/`・`out/` も要約に出る。** 対象に入れたつもりのファイルが挙がっていたら、R4 の報告に「走査していない」と書く。

**取り込める外部ツールのログ形式**（1行1件）:

```
src/motor.cpp:42:11: warning: do not use C-style cast [google-readability-casting]
```

`path:line:col: severity: message [check-name]` に一致する行を取り込む（Windows の `C:\...` のパスと、PowerShell の `>` で保存した UTF-16 のログも読む）。`severity` が `error` なら確度 `high`、それ以外は `medium` として登録する。一致しない行は無視する。ログに中身があるのに 1 件も取り込めなければ WARN が出るので、本当に指摘 0 件か、形式が違うかをログで確かめ、結果を R4 の報告に書く。

### `scripts/check_review_log.py`

```
python scripts/check_review_log.py work/review-log.md --allow-open   # R4（直す前の報告）
python scripts/check_review_log.py work/review-log.md                # R5（是正の確認）
```

`work/review-log.md` の「指摘一覧」表を読み、状態列を集計する。`--allow-open` は `open` を ERROR ではなく WARN にして件数を出す（形式の誤りは ERROR のまま）。

| 終了コード | 意味 |
|---|---|
| 0 | `open` の指摘なし（`--allow-open` のときは、形式の誤りなし） |
| 1 | `open` が残っている、または台帳の形式が不正（表が見つからない、状態列が既知の値でない、対応/理由が空、ID の重複） |
| 2 | 引数の指定ミス |

状態として認めるのは `open` / `fixed` / `accepted` / `rejected` の4つ。`open` と `未対応` / `対応中` は未クローズとして扱う。表の途中に空行が入っても、その先の行まで読む。セルの中に `|` を書くときは `\|` にする。ID が `<` で始まる行は雛形の見本として数えない。

## 出力形式

`work/scan-report.json`:

```json
{
  "generated_at": "2026-08-11T14:32:10+09:00",
  "mode": "diff",
  "diff_base": "main",
  "policy": { "exceptions": "forbidden", "dynamic_memory": "init_only", "virtual_rtti": "allowed" },
  "files_scanned": 6,
  "summary": { "high": 4, "medium": 11, "policy": 0, "external": 7 },
  "findings": [
    {
      "seq": 1,
      "rule": "CAST-001",
      "confidence": "high",
      "file": "src/motor_controller.cpp",
      "line": 42,
      "in_diff": true,
      "code": "  std::int32_t v = (int)raw;",
      "message": "C スタイルキャスト",
      "source": "scanner"
    }
  ]
}
```

- `in_diff` は `mode` が `diff` のときのみ意味を持つ。`false` は「対象ファイルだが変更行ではない」＝ **差分外の既存問題**。R3 で `区分` を `差分外` にする。
- `source` は `scanner` または取り込み元のログ名。
- `seq` は連番。台帳の `RV-` 番号とは別物なので、混同しない。
