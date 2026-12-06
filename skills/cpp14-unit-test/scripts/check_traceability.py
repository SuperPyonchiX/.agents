"""単体テスト仕様、観点表、GoogleTest の対応を検査する。

使い方
    python check_traceability.py --spec <spec.json> --design <test-design.md>
        --tests <テストソースまたはディレクトリ ...> [--review-log <review-log.md>]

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

from check_test_results import cell_text, collect_tests, markdown_tables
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


def review_open_rows(path):
    for header, rows in markdown_tables(path):
        if "状態" in header:
            column = header.index("状態")
            for line, cells in rows:
                if column < len(cells) and (status := cell_text(cells[column])).casefold() in {"open", "未対応"}:
                    yield f"{path}:{line}", f"レビュー指摘が {status} のままです。"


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
    for line, row, cells in rows:
        test_id = row.get("テストID", "")
        where = f"{args.design}:{line}"
        if not test_id:
            errors.append((where, "テストIDが空です。"))
        elif test_id not in source_names:
            errors.append((where, f"{test_id} に対応する TEST / TEST_F / TEST_P がありません。"))
        if any(PLACEHOLDER in cell for cell in cells):
            warnings.append((where, f"{test_id} に {PLACEHOLDER} が残っています。"))
        if vague_expectation(row.get("期待結果", "")):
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
