#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""申請書 Excel から静的解析の指摘一覧を読み出す。

T0（様式の確定）と T1（取り込み）で使う。

    python read_findings.py --inspect <ブック.xlsx>
    python read_findings.py --form-spec work/form-spec.json -o work/findings.json

--inspect はセルの中身をほとんど返さない。シート名、行数・列数、ヘッダ行の候補と
その列名だけを出す。数千行の申請書を会話に載せないための入口である。

縦に結合したセルは、上の値を各行の値として読む。必須列が空で取り込まなかった行は、行番号を出し、
findings.json の skipped_rows にも残す。

終了コード:
    0  正常
    1  様式の不整合（シートが無い / 必須列・通番の列が無い / 有効な行が0件）
    2  引数の指定ミス、ファイルが無い、openpyxl が無い

form-spec.json の書き方は references/excel-forms.md を参照。
依存: openpyxl
"""

import argparse
import collections
import json
import os
import re
import sys
import zipfile

REQUIRED_COLUMNS = ("rule_id", "file", "message")
OPTIONAL_COLUMNS = ("line", "tool", "severity", "function", "code")
INSPECT_SCAN_ROWS = 10       # ヘッダ行の候補を探す範囲（先頭から何行か）
INSPECT_SAMPLE_CHARS = 40    # 列名として表示する最大文字数
SHOW_ROWS = 20               # 取り込まなかった行を画面に並べる上限
SHAPE_RE = re.compile(rb"<(?:\w+:)?(?:sp|cxnSp|grpSp)[ >]")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def die(code, msg):
    print("ERROR  %s" % msg, file=sys.stderr)
    sys.exit(code)


def load_openpyxl():
    try:
        import openpyxl
    except ImportError:
        die(2, "openpyxl が無い。pip install openpyxl を実行すること")
    return openpyxl


def norm_header(value):
    """列名を突き合わせ用に正規化する。全角空白・改行・連続空白を畳む。"""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("　", " ")).strip()


def cell_text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def open_book(path, openpyxl, **kwargs):
    if not os.path.isfile(path):
        die(2, "ブックが見つからない: %s" % path)
    try:
        return openpyxl.load_workbook(path, **kwargs)
    except Exception as e:
        die(2, "ブックを開けない: %s (%s)" % (path, e))


def count_shapes(path):
    """openpyxl で保存すると消える図形・線・テキストボックスの数。"""
    with zipfile.ZipFile(path) as z:
        return sum(len(SHAPE_RE.findall(z.read(n))) for n in z.namelist() if re.match(r"xl/drawings/drawing\d+\.xml$", n))


def inspect(path):
    wb = open_book(path, load_openpyxl(), data_only=True, read_only=True)
    print("ブック: %s" % path)
    print("シート数: %d" % len(wb.sheetnames))
    shapes = count_shapes(path)
    if shapes:
        print("WARN   図形・線・テキストボックスが %d 個ある。書き戻した申請書からは消える（承認印の枠など）" % shapes)
    for ws in wb.worksheets:
        ws.reset_dimensions()  # 寸法の情報が無い・狭いブックでも全行を読む
        head, filled_rows, last_row, last_col = [], 0, 0, 0
        for n, row in enumerate(ws.iter_rows(values_only=True), 1):
            cells = [norm_header(v) for v in row]
            if n <= INSPECT_SCAN_ROWS:
                head.append((n, cells))
            if any(cells):
                filled_rows, last_row = filled_rows + 1, n
                last_col = max(last_col, max(i for i, c in enumerate(cells, 1) if c))
        print()
        print("== シート '%s'  値のある行 %d（最後は %d 行目）/ 列数 %d" % (ws.title, filled_rows, last_row, last_col))
        if not filled_rows:
            print("   （空）")
            continue
        # 先頭 INSPECT_SCAN_ROWS 行のうち、非空セルが最も多い行をヘッダ行の候補とする。
        best_n, best_cells = max(head, key=lambda t: sum(1 for c in t[1] if c))
        print("   ヘッダ行の候補: %d 行目（非空セル %d 個）" % (best_n, sum(1 for c in best_cells if c)))
        print("   ※ 候補は推定にすぎない。タイトル行が上にある様式では外すので目で確認すること")
        for idx, c in enumerate(best_cells, 1):
            if c:
                print("     列%-3d %s" % (idx, c if len(c) <= INSPECT_SAMPLE_CHARS else c[:INSPECT_SAMPLE_CHARS] + "…"))
    wb.close()
    print()
    print("この出力の列名をそのまま form-spec.json にコピーすること（手で打ち直さない）。")
    return 0


def load_spec(path):
    if not os.path.isfile(path):
        die(2, "form-spec が見つからない: %s" % path)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        die(2, "form-spec を読めない: %s (%s)" % (path, e))
    if "source" not in spec:
        die(1, "form-spec に source ブロックが無い")
    return spec


def pick_sheet(wb, name):
    if name not in wb.sheetnames:
        die(1, "シート '%s' が無い。存在するのは: %s" % (name, ", ".join(wb.sheetnames)))
    return wb[name]


def merged_values(ws):
    """縦に結合したセルの2行目から下が、上の値を持つとみなすための対応 {(行, 列): 値}。"""
    values = {}
    for area in ws.merged_cells.ranges:
        top = ws.cell(area.min_row, area.min_col).value
        for row in range(area.min_row + 1, area.max_row + 1):
            values[(row, area.min_col)] = top
    return values


def header_of(ws, header_row):
    """見出しの行の列名 → 列番号（1始まり）。"""
    merged, header = merged_values(ws), {}
    for col, cell in enumerate(ws[header_row], 1):
        name = norm_header(merged.get((header_row, col), cell.value))
        if name:
            header.setdefault(name, col)
    if not header:
        die(1, "%d 行目が空。header_row の指定を確認すること" % header_row)
    return header


def resolve(header, wanted, what):
    """論理項目 → 列名 の対応を、論理項目 → 列番号 にする。見つからない列があれば止める。"""
    found = dict((k, header.get(norm_header(name))) for k, name in wanted.items() if name)
    missing = ["%s → '%s'" % (k, wanted[k]) for k, col in found.items() if col is None]
    if missing:
        die(1, "%sが見つからない: %s\n       ヘッダ行の指定がずれていないか、--inspect の出力と突き合わせること"
            % (what, " / ".join(missing)))
    return found


def read_rows(src, openpyxl):
    """指摘一覧を [(行番号, {論理項目: 値})] で返す。値の無い行と、ヘッダを再掲した行は {} にする。

    寸法の情報が壊れたブックと結合セルを正しく読むため、read_only では開かない。
    """
    wb = open_book(src["workbook"], openpyxl, data_only=True)  # 数式の代わりに、直近の計算結果を読む
    ws = pick_sheet(wb, src.get("sheet"))
    header_row = int(src.get("header_row") or 1)
    header = header_of(ws, header_row)
    columns = src.get("columns") or {}
    cols = resolve(header, dict((k, columns.get(k) or "（未指定）") for k in REQUIRED_COLUMNS), "必須列")
    if src.get("id_column"):
        cols.update(resolve(header, {"id": src["id_column"]}, "通番の列"))
    for k in OPTIONAL_COLUMNS:
        if columns.get(k):
            col = header.get(norm_header(columns[k]))
            if col:
                cols[k] = col
            else:
                print("WARN   任意列 %s の列名 '%s' がシート '%s' に無い。この項目は使わない" % (k, columns[k], ws.title))

    merged, rows = merged_values(ws), []
    for n, row in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), header_row + 1):
        if not any(cell_text(v) for v in row):
            rows.append((n, {}))  # 結合の途中でも、自分の値が1つも無い行は指摘の行ではない
        elif set(header) <= set(norm_header(v) for v in row):
            rows.append((n, None))  # ページ区切りなどで再掲されたヘッダ
        else:
            rows.append((n, dict((k, cell_text(merged.get((n, c), row[c - 1]))) for k, c in cols.items())))
    return rows, ws.title


def extract(spec, out_path):
    src = spec["source"]
    rows, sheet = read_rows(src, load_openpyxl())
    findings, skipped, empty, repeated = [], [], 0, 0
    for n, rec in rows:
        if rec is None:
            repeated += 1
        elif not rec:
            empty += 1
        elif all(rec[k] for k in REQUIRED_COLUMNS):
            findings.append(dict(rec, row=n, id=rec.get("id", "")))
        else:
            skipped.append({"row": n, "missing": [k for k in REQUIRED_COLUMNS if not rec[k]]})

    print("シート '%s' の %d 行目以降を走査した" % (sheet, int(src.get("header_row") or 1) + 1))
    print("取り込み: %d 件" % len(findings))
    print("除外: 空行 %d / ヘッダ再掲 %d / 必須列が空 %d" % (empty, repeated, len(skipped)))
    if not findings:
        die(1, "有効な行が0件。header_row か columns の指定が誤っている可能性が高い")
    if skipped:
        print("WARN   必須列が空で取り込まなかった行: %s%s" % (
            " / ".join("%d 行目（%s）" % (s["row"], "・".join(s["missing"])) for s in skipped[:SHOW_ROWS]),
            " ほか %d 行" % (len(skipped) - SHOW_ROWS) if len(skipped) > SHOW_ROWS else ""))
        print("       小計などの行なら進んでよい。指摘の行が混ざっていたら、列対応を直して読み直すこと")
    repeats = [i for i, count in collections.Counter(f["id"] for f in findings if f["id"]).items() if count > 1]
    if repeats:
        print("WARN   通番が重複している: %s" % ", ".join(repeats[:SHOW_ROWS]))

    payload = {
        "version": 1,
        "source_workbook": src["workbook"],
        "source_sheet": sheet,
        "skipped_rows": skipped,
        "findings": findings,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("出力: %s" % out_path)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="申請書 Excel から静的解析の指摘一覧を読み出す")
    ap.add_argument("--inspect", metavar="XLSX",
                    help="ブックの構造だけを出す（セルの中身は返さない）")
    ap.add_argument("--form-spec", metavar="JSON", help="work/form-spec.json")
    ap.add_argument("-o", "--out", metavar="JSON", default="work/findings.json",
                    help="出力先（既定: work/findings.json）")
    args = ap.parse_args(argv)

    if args.inspect:
        return inspect(args.inspect)
    if not args.form_spec:
        ap.error("--inspect か --form-spec のどちらかを指定すること")
    return extract(load_spec(args.form_spec), args.out)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
