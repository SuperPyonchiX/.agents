"""観点表、GoogleTest の結果ログ、テスト本体を突き合わせる。

使い方
    python check_test_results.py --design <test-design.md> --log <ログ>
        --tests <テストソースまたはディレクトリ ...>

観点表のIDが1件も実行されていない・FAILED・SKIPPED・DISABLED_・GTEST_SKIP()・アサーションの無いテストを不合格にする。
観点表に無い UT_ のテストは警告にする。ログは UTF-8 と UTF-16 を読む。

終了コード
    0  全観点を実行し成功、テスト本体にアサーションあり
    1  不合格あり
    2  引数・入力の誤り、観点表のテストIDが0件、またはログが空
"""

import codecs
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.dont_write_bytecode = True

from extract_spec import JapaneseParser, collect_files, error_detail, mask_cpp, read_source

TEST_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".ipp"}
TEST_MACRO = re.compile(r"\bTEST(?:_F|_P)?\s*\(\s*([A-Za-z_]\w*)\s*,\s*([A-Za-z_]\w*)\s*\)\s*\{")
ASSERTION = re.compile(r"\b(?:EXPECT|ASSERT)_[A-Z][A-Z_0-9]*\s*\(")
SKIP = re.compile(r"\bGTEST_SKIP\s*\(")
BRACE = re.compile(r"[{}]")
GTEST_LINE = re.compile(r"^\s*(?:\d+:\s*)?\[\s*(OK|FAILED|SKIPPED)\s*\]\s+([\w/]+\.[\w/]+)(?=[\s,]|$)")
CTEST_LINE = re.compile(
    r"^\s*\d+/\d+\s+Test\s+#\d+:\s+(\S+?)\s+\.{2,}\s*(Passed\b.*|\*\*\*.*)$"
)
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
STATUSES = {"OK": "成功", "FAILED": "失敗", "SKIPPED": "スキップ"}

# --- 台帳の表の読み方（cpp14-code-review・cpp14-defect-analysis・nextdesign-cpp14-implementation と同じコード） ---
EMPTY = {"", "-", "—", "–", "―", "ー", "－", "なし", "無し", "未", "未定", "未記入", "特になし", "n/a", "na", "tbd"}
SEP_RE = re.compile(r":?-{2,}:?")
FENCE_RE = re.compile(r"`{3,}|~{3,}")
BARE_ROW_RE = re.compile(r"[*`]*[A-Za-z]{1,4}(?:-?\d+|_\w+)[*`]*\s*\|")


def split_row(line):
    """表の1行をセルに分ける。\\| はセルの中の文字として扱う。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", s)]


def is_sep(line):
    cells = split_row(line) if line.strip().startswith("|") else []
    return any(cells) and all(SEP_RE.fullmatch(c) for c in cells if c)


def read_tables(lines):
    """表を (見出し行番号, 見出し, [(行番号, セル)]) のリストで返す。

    次の行が区切り行（|---|）の行だけを見出しとみなす。空行や地の文で途切れた後の行と、
    行頭の | が抜けた行も、前の表の続きとして読む（その先の未クローズを見落とさないため）。
    """
    tables, current, in_fence = [], None, False
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if FENCE_RE.match(s):
            in_fence = not in_fence
            continue
        if in_fence or is_sep(line) or not (s.startswith("|") or BARE_ROW_RE.match(s)):
            continue
        if n < len(lines) and is_sep(lines[n]):
            current = (n, split_row(s), [])
            tables.append(current)
        elif current is not None:
            current[2].append((n, split_row(s)))
    return tables
# --- ここまで ---


def cell_text(cell):
    return cell.strip("*` ")


def markdown_tables(path):
    """見出しの文字をそろえて、(見出し, [(行番号, セル)]) を順に返す。"""
    for _, header, rows in read_tables(read_source(path).splitlines()):
        yield [cell_text(cell) for cell in header], rows


def test_ids(suite, name):
    # TEST_P や型付きテストの生成名に付くインスタンス名・番号を除く。
    suite_parts = suite.split("/")
    if len(suite_parts) > 1 and suite_parts[-1].isdigit():
        suite_parts.pop()
    names = (suite_parts[-1], name.split("/", 1)[0])
    return {part.removeprefix("DISABLED_") for part in names if part.removeprefix("DISABLED_").startswith("UT_")}


@dataclass(frozen=True)
class TestCase:
    suite: str
    name: str
    path: Path
    line: int
    body: str

    @property
    def ids(self):
        return test_ids(self.suite, self.name)

    @property
    def disabled(self):
        return self.suite.startswith("DISABLED_") or self.name.startswith("DISABLED_")


def collect_tests(paths):
    for path in collect_files(paths, TEST_SUFFIXES, "テストソース"):
        source = mask_cpp(read_source(path))
        start = 0
        while match := TEST_MACRO.search(source, start):
            depth = 1
            start = match.end()
            for brace in BRACE.finditer(source, start):
                depth += 1 if brace[0] == "{" else -1
                if depth == 0:
                    body = source[start:brace.start()]
                    yield TestCase(match[1], match[2], path, source.count("\n", 0, match.start()) + 1, body)
                    start = brace.end()
                    break


def read_log(path):
    raw = path.read_bytes()
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    sample = raw[:4096]
    if sample.count(b"\x00") > len(sample) // 4:
        encoding = "utf-16-le" if sample[1::2].count(0) > sample[::2].count(0) else "utf-16-be"
        return raw.decode(encoding)
    return raw.decode("utf-8-sig", errors="replace")


def parse_results(log):
    results = defaultdict(set)
    for line in log.splitlines():
        line = ANSI_ESCAPE.sub("", line)
        if match := GTEST_LINE.match(line):
            results[match[2]].add(STATUSES[match[1]])
        elif match := CTEST_LINE.match(line):
            name, state = match.groups()
            if state.startswith("Passed"):
                status = "成功"
            elif state.startswith(("***Skipped", "***Not Run")):
                status = "スキップ"
            else:
                status = "失敗"
            results[name].add(status)
    return results


def main(argv=None):
    parser = JapaneseParser("%(prog)s --design 観点表 --log ログ --tests ソースまたはディレクトリ [...]",
                            "GoogleTest の実行結果とテスト本体を検査する。")
    parser.add_argument("--design", required=True, type=Path, metavar="観点表")
    parser.add_argument("--log", required=True, type=Path, metavar="ログ")
    parser.add_argument("--tests", required=True, nargs="+", type=Path, metavar="テストソース")
    args = parser.parse_args(argv)
    try:
        planned = {cell_text(cells[0]) for _, rows in markdown_tables(args.design) for _, cells in rows
                   if cell_text(cells[0]).startswith("UT_")}
        if not planned:
            raise ValueError("観点表の1列目に UT_ で始まるテストIDがありません。")
        log = read_log(args.log)
        if not log.strip():
            raise ValueError("実行ログが空です。")
        tests = list(collect_tests(args.tests))
    except (OSError, ValueError) as error:
        print(f"ERROR 入力を確認してください。{error_detail(error)}")
        return 2

    errors, warnings = [], set()
    planned_statuses = defaultdict(set)
    for full_name, statuses in parse_results(log).items():
        suite, _, name = full_name.partition(".")
        ids = test_ids(suite, name)
        for test_id in ids & planned:
            planned_statuses[test_id].update(statuses)
        warnings.update(ids - planned)
        for status in ("失敗", "スキップ"):
            if status in statuses:
                for test_id in sorted(ids or {full_name}):
                    errors.append((status, test_id, f"ログに{status}が記録されています（{full_name}）"))

    source_ids = set()
    for test in tests:
        source_ids.update(test.ids)
        warnings.update(test.ids - planned)
        location = f"{test.path}:{test.line}"
        for test_id in sorted(test.ids or {f"{test.suite}.{test.name}"}):
            if test.disabled:
                errors.append(("無効", test_id, f"DISABLED_ が付いています（{location}）"))
            if SKIP.search(test.body):
                errors.append(("スキップ記述", test_id, f"GTEST_SKIP() が含まれています（{location}）"))
            if not ASSERTION.search(test.body):
                errors.append(("アサーションなし", test_id, f"本体にアサーションがありません（{location}）"))

    outcomes = Counter()
    for test_id in sorted(planned):
        statuses = planned_statuses[test_id]
        outcome = next((status for status in ("失敗", "スキップ", "成功") if status in statuses), "未実行")
        outcomes[outcome] += 1
        if outcome == "未実行":
            errors.append((outcome, test_id, "実行結果が見つかりません。"))
        if test_id not in source_ids:
            errors.append(("本体なし", test_id, "対応するテスト本体が見つかりません。"))

    for _, test_id, reason in errors:
        print(f"ERROR {test_id} {reason}")
    for test_id in sorted(warnings):
        print(f"WARN {test_id} 観点表にありません。")
    log_counts = " / ".join(f"{status} {outcomes[status]} 件" for status in ("成功", "失敗", "スキップ", "未実行"))
    source_counts = Counter(category for category, _, _ in errors)
    source_summary = " / ".join(f"{category} {source_counts[category]} 件"
                                for category in ("無効", "スキップ記述", "アサーションなし", "本体なし"))
    print(f"観点 {len(planned)} 件（{log_counts}）")
    print(f"テスト本体 {len(tests)} 件（{source_summary}）")
    print(f"不合格 {len(errors)} 件 / 警告 {len(warnings)} 件")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
