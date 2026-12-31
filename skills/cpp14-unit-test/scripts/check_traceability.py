"""単体テスト仕様、観点表、GoogleTest の対応を検査する。

使い方
    python check_traceability.py --spec <spec.json> --design <test-design.md>
        --tests <テストソースまたはディレクトリ ...> [--review-log <review-log.md>]

調べるのは、関数ごとの観点の有無、@retval（同じ値が複数あれば個数分）・@sideeffect・@pre を根拠にした観点の有無、
テストIDの重複とソースとの対応、期待結果の空欄と「〔要記入〕」の残り、レビュー記録の未クローズ。
「正しく動くこと」の類だけの期待結果は警告にする。

終了コード
    0  欠落なし（警告が残っている場合を含む）
    1  欠落または未対応のレビュー指摘あり
    2  引数・入力の誤り
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True

from check_test_results import EMPTY, cell_text, collect_tests, markdown_tables
from extract_spec import JapaneseParser, PLACEHOLDER, error_detail, has_requirement

VAGUE_EXPECTATION = re.compile(
    r"(?:正しく|正常に|問題なく|期待(?:どおり|通り)(?:に)?|仕様(?:どおり|通り)(?:に)?)"
    r"(?:動く|動作(?:する)?|処理(?:する)?|機能(?:する)?)?(?:こと|事)?"
)


def read_spec(path):
    try:
        spec = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ValueError(f"仕様JSONの形式が不正です（{path}:{error.lineno}:{error.colno}）。") from error
    if not isinstance(spec, dict) or not isinstance(spec.get("functions"), list):
        raise ValueError("仕様JSONの functions に関数の配列がありません。")
    for function in spec["functions"]:
        if (not isinstance(function, dict) or not isinstance(function.get("id"), str)
                or not function["id"] or function.get("access") not in ("public", "protected", "private")
                or not isinstance(function.get("is_pure_virtual"), bool)
                or not isinstance(function.get("retvals"), list)):
            raise ValueError("仕様JSONの関数に id、access、is_pure_virtual、retvals が必要です。")
        if any(not isinstance(entry, dict) or not isinstance(entry.get("value"), str)
               for entry in function["retvals"]):
            raise ValueError(f"仕様JSONの {function['id']} に値の形式が不正な @retval があります。")
        if any(function.get(tag) is not None and not isinstance(function[tag], str) for tag in ("sideeffect", "pre")):
            raise ValueError(f"仕様JSONの {function['id']} の sideeffect と pre は文字列または null にしてください。")
    return spec["functions"]


def read_design(path):
    required = {"テストID", "対象関数", "期待結果", "根拠"}
    found = False
    for header, rows in markdown_tables(path):
        if not required.issubset(header):
            continue
        found = True
        for line, cells in rows:
            normalized = [cell_text(cell) for cell in cells[:len(header)]]
            row = dict(zip(header, normalized))
            if any(cells):
                yield line, row, cells
    if not found:
        raise ValueError("観点表にテストID、対象関数、期待結果、根拠の列を持つ表がありません。")


def vague_expectation(text):
    plain = re.sub(r"[\s`*_]", "", text)
    phrases = [part for part in re.split(r"[、。,.！!]|<br\s*/?>", plain) if part]
    return bool(phrases and all(VAGUE_EXPECTATION.fullmatch(part) for part in phrases))


def count_retval(reasons, value):
    pattern = re.compile(r"@retval[ \t]+`?" + re.escape(value) + r"(?=$|\s|`|\*\*|[、。]|:(?!:)|<br\b)")
    return sum(bool(pattern.search(reason)) for reason in reasons)


REVIEW_STATUSES = {"open": "open", "未対応": "open", "対応中": "open", "fixed": "fixed", "修正済": "fixed",
                   "accepted": "accepted", "承認済": "accepted", "reported": "reported", "報告済": "reported"}


def review_open_rows(path):
    """ID 列と状態列を持つ表を読み、未クローズの指摘と、記録の書き漏れを返す。"""
    seen = set()
    for header, rows in markdown_tables(path):
        names = [name.casefold() for name in header]
        id_col = next((names.index(name) for name in ("id", "指摘id", "no", "no.") if name in names), None)
        status_col = next((names.index(name) for name in ("状態", "ステータス", "status") if name in names), None)
        reason_col = next((i for i, name in enumerate(names) if "理由" in name or name == "対応"), None)
        if id_col is None or status_col is None:
            continue
        for line, cells in rows:
            where = f"{path}:{line}"
            if len(cells) != len(header):
                yield where, f"列数が見出しと一致しません（{len(cells)} 列、見出しは {len(header)} 列。セルの中の | は \\| と書きます）。"
                continue
            review_id = cell_text(cells[id_col])
            if "<" in review_id or not any(cells):
                continue  # 雛形の見本の行
            if not review_id:
                yield where, "指摘のIDが空です。"
                continue
            if review_id in seen:
                yield where, f"{review_id} が重複しています。"
            seen.add(review_id)
            status = REVIEW_STATUSES.get(cell_text(cells[status_col]).casefold())
            if status is None:
                yield where, f"{review_id} の状態が不正です（{cells[status_col] or '空欄'}）。open / fixed / accepted / reported のどれかにしてください。"
            elif status == "open":
                yield where, f"レビュー指摘 {review_id} が {cells[status_col]} のままです。"
            elif reason_col is not None and cells[reason_col].casefold() in EMPTY:
                yield where, f"{review_id} は {status} ですが、対応/理由が空です。"
    if not seen:
        yield str(path), "レビューの指摘が1件も読めません。指摘が無いときも、当てた節と結論を1行残してください。"


def main(argv=None):
    parser = JapaneseParser("%(prog)s --spec 仕様JSON --design 観点表 --tests テストソース [...] [--review-log レビュー記録]",
                            "単体テスト仕様からテストコードまでの抜けを検査する。")
    parser.add_argument("--spec", required=True, type=Path, metavar="仕様JSON")
    parser.add_argument("--design", required=True, type=Path, metavar="観点表")
    parser.add_argument("--tests", required=True, nargs="+", type=Path, metavar="テストソース")
    parser.add_argument("--review-log", type=Path, metavar="レビュー記録")
    args = parser.parse_args(argv)
    try:
        functions = [fn for fn in read_spec(args.spec) if fn["access"] == "public" and not fn["is_pure_virtual"]]
        rows = list(read_design(args.design))
        tests = list(collect_tests(args.tests))
        errors = list(review_open_rows(args.review_log)) if args.review_log else []
    except (OSError, ValueError) as error:
        print(f"ERROR 入力を確認してください。{error_detail(error)}")
        return 2

    warnings = []
    source_names = {part for test in tests for part in (test.suite, test.name, *test.ids)}
    reasons_by_target = defaultdict(list)
    seen = {}
    for line, row, cells in rows:
        test_id = row.get("テストID", "")
        where = f"{args.design}:{line}"
        if not test_id:
            errors.append((where, "テストIDが空です。"))
        elif test_id not in source_names:
            errors.append((where, f"{test_id} に対応する TEST / TEST_F / TEST_P がありません。"))
        elif test_id in seen:
            errors.append((where, f"{test_id} は {seen[test_id]} 行目と同じテストIDです。"))
        seen.setdefault(test_id, line)
        if any(PLACEHOLDER in cell for cell in cells):
            errors.append((where, f"{test_id} に {PLACEHOLDER} が残っています。"))
        elif not row.get("期待結果", ""):
            errors.append((where, f"{test_id} の期待結果が空です。"))
        elif vague_expectation(row["期待結果"]):
            warnings.append((where, f"{test_id} の期待結果に検証可能な記述がありません。"))
        reasons_by_target[row.get("対象関数", "")].append(row.get("根拠", ""))

    for function in functions:
        target = function["id"]
        reasons = reasons_by_target[target]
        if not reasons:
            errors.append((target, "対象関数と一致する観点がありません。"))
        for value, required in Counter(entry["value"] for entry in function["retvals"]).items():
            actual = count_retval(reasons, value)
            if actual < required:
                errors.append((target, f"@retval {value} を根拠にした観点が {actual} 件です。{required} 件必要です。"))
        for tag in ("sideeffect", "pre"):
            if has_requirement(function.get(tag)) and not any(re.search(rf"@{tag}\b", reason) for reason in reasons):
                errors.append((target, f"@{tag} を根拠にした観点がありません。"))

    for where, message in errors:
        print(f"ERROR {where} {message}")
    for where, message in warnings:
        print(f"WARN {where} {message}")
    print(f"対象関数 {len(functions)} 件 / 観点 {len(rows)} 件 / テスト本体 {len(tests)} 件")
    print(f"欠落・未対応 {len(errors)} 件 / 警告 {len(warnings)} 件")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
