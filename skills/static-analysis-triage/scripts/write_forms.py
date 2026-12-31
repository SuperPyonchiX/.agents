#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判定結果を申請書に書き戻し、逸脱記録書を生成する。

T4（成果物生成）で使う。

    python write_forms.py --clusters work/clusters.json --form-spec work/form-spec.json \
        --out-dir out [--overwrite]

原本は書き換えない。原本を読み込んで判定を足したものを --out-dir に別に保存し、保存した後に検算する。
書く行は、今の申請書の中から通番・ルールID・ファイル・行番号・メッセージで探し直すので、T1 の後に
並べ替えや行の挿入があってもよい。記入済みの欄に違う値を書くことになるときは、書かずに止まる。
途中で止まったときは何も残さず、前回の生成物にも触れない。

終了コード:
    0  正常。検算も通過した
    1  check_triage.py の検査に通らない / 申請書が T1 の後に変わって行が決まらない /
       書き込み先の列が無い・指摘の列と重なる・記入済み / 検算の失敗
    2  引数の指定ミス、ファイルが無い、openpyxl が無い

書式を壊さないための決まりは references/excel-forms.md を参照。
依存: openpyxl
"""

import argparse
import os
import sys
import tempfile

import check_triage
from read_findings import (cell_text, count_shapes, die, header_of, load_openpyxl, load_spec, norm_header, open_book,
                           pick_sheet, read_rows, resolve)

JUDGMENT = ("verdict", "code", "rationale", "alternative")
KEY = ("id", "rule_id", "file", "line", "message")
RECORD_NAME = "逸脱記録書.xlsx"


def judged_findings(clusters):
    """クラスタの判定を1件ずつに開き、申請書の行の順に並べる。"""
    items = []
    for c in clusters:
        for m in c.get("members") or []:
            judgment = m if c.get("uniformity") == "individual" else c
            item = dict((k, cell_text(m.get(k))) for k in KEY)
            item.update((k, judgment.get(k) or "") for k in JUDGMENT)
            item.update(rule_id=c.get("rule_id") or "", row=m.get("row"))
            items.append(item)
    return sorted(items, key=lambda i: i["row"])


def locate_rows(spec, items, openpyxl):
    """今の申請書の中で、各判定を書く行を決める。中身がまったく同じ指摘は、並びの順で対応させる。"""
    have, want = {}, {}
    for n, rec in read_rows(spec["source"], openpyxl)[0]:
        if rec and all(rec.get(k) for k in ("rule_id", "file", "message")):
            have.setdefault(tuple(rec.get(k, "") for k in KEY), []).append(n)
    for item in items:
        want.setdefault(tuple(item[k] for k in KEY), []).append(item)
    gone = [i for key, found in want.items() if len(have.get(key, [])) < len(found) for i in found]
    added = [n for key, rows in have.items() if len(rows) > len(want.get(key, [])) for n in rows]
    if gone or added:
        lines = ["申請書が T1 の後に変わっていて、判定を書く行が決まらない。何も書いていない"]
        lines += ["T1 の %s 行目が見つからない（通番 %s / %s / %s:%s）"
                  % (i["row"], i["id"] or "なし", i["rule_id"], i["file"], i["line"]) for i in gone[:5]]
        if len(gone) > 5:
            lines.append("ほか %d 件" % (len(gone) - 5))
        if added:
            lines.append("判定の無い指摘の行がある: %s 行目" % check_triage.rows_text(added))
        lines.append("T1 からやり直すこと。T2 が、同じ指摘の判定を引き継ぐ")
        die(1, "\n       ".join(lines))
    return dict((n, item) for key, found in want.items() for n, item in zip(have[key], found))


def fill(ws, values, overwrite, hint):
    """{(行, 列): 値} を書き、書いたセルを返す。記入済みの欄に違う値を書くことになるときは、書く前に止める。"""
    corners = dict((cell, (area.min_row, area.min_col)) for area in ws.merged_cells.ranges for cell in area.cells)
    plan = {}
    for (row, col), value in sorted(values.items()):
        corner = corners.get((row, col), (row, col))
        if cell_text(plan.setdefault(corner, value)) != cell_text(value):
            die(1, "シート '%s' の %d 行目は欄が縦に結合されていて、行ごとに違う値を書けない。"
                   "結合を解いた申請書で T1 からやり直すこと" % (ws.title, row))
    plan = dict((cell, value) for cell, value in plan.items() if cell_text(ws.cell(*cell).value) != cell_text(value))
    filled = {}
    for row, col in plan:
        old = cell_text(ws.cell(row, col).value)
        if old:
            filled.setdefault((ws.cell(row, col).column_letter, old), []).append(row)
    if filled and not overwrite:
        lines = ["シート '%s' の書き込み先に、違う値が既に入っている。何も書いていない" % ws.title]
        lines += ["%s 列に '%s': %s 行目" % (letter, old[:30], check_triage.rows_text(rows, 5))
                  for (letter, old), rows in list(filled.items())[:10]]
        die(1, "\n       ".join(lines + [hint]))
    for (row, col), value in plan.items():
        cell = ws.cell(row, col)
        cell.value = None if value == "" else value
        if isinstance(value, str) and value.startswith("="):
            cell.data_type = "s"  # 「= default にする」のような根拠を数式にしない
    return set(plan)


def plain(value):
    """検算用に値を文字にする。配列数式などの入れ物は、読むたびに番地が変わるので中身で比べる。"""
    return repr(sorted(vars(value).items())) if hasattr(value, "__dict__") else str(value)


def snapshot(path, openpyxl):
    wb = open_book(path, openpyxl, read_only=True)
    sheets = {}
    for ws in wb.worksheets:
        ws.reset_dimensions()
        sheets[ws.title] = dict(((r, c), plain(v)) for r, row in enumerate(ws.iter_rows(values_only=True), 1)
                                for c, v in enumerate(row, 1) if v is not None)
    wb.close()
    return sheets


def save_checked(wb, sheet, touched, base, path, openpyxl):
    """保存し、書き込んだセルのほかに変わった所が無いことを確かめる。"""
    wb.save(path)
    before, after = snapshot(base, openpyxl), snapshot(path, openpyxl)
    problems = [] if list(before) == list(after) else ["シートの構成が変わった: %s → %s" % (list(before), list(after))]
    for name in set(before) & set(after):
        for cell in sorted(set(before[name]) | set(after[name])):
            old, new = before[name].get(cell), after[name].get(cell)
            if old != new and not (name == sheet and cell in touched):
                problems.append("シート '%s' の %d 行目 %d 列目が変わった: %r → %r" % ((name,) + cell + (old, new)))
    if problems:
        die(1, "\n       ".join(["検算に失敗した。生成物は残していない"] + problems[:10]
                                + ["検算を無効化して押し通さないこと。form-spec.json の書き込み列を確認すること"]))


def write_application(spec, items, path, overwrite, openpyxl):
    src, app = spec["source"], spec.get("application_form") or {}
    rows = locate_rows(spec, items, openpyxl)
    wb = open_book(src["workbook"], openpyxl, keep_vba=src["workbook"].lower().endswith(".xlsm"))
    ws = pick_sheet(wb, src.get("sheet"))
    header = header_of(ws, int(src.get("header_row") or 1))
    cols = resolve(header, app.get("columns") or {}, "書き込み先の列（application_form.columns）")
    if not cols:
        die(1, "書き込み先の列が1つも定義されていない")
    # 重なっていると指摘が上書きされ、書き込み対象のセルなので検算でも見つからない。
    source_cols = dict((header.get(norm_header(name)), name) for name in list((src.get("columns") or {}).values())
                       + [src.get("id_column")] if name)
    overlap = ["%s → '%s'" % (k, source_cols[c]) for k, c in cols.items() if c in source_cols]
    if overlap:
        die(1, "書き込み先の列が指摘データの列と重なっている: %s\n       このまま書くと元の指摘が消える。"
               "form-spec.json の application_form.columns を記入欄の列に直すこと" % " / ".join(overlap))

    labels = app.get("verdict_labels") or {}
    values = dict(((n, col), labels.get(item[k], item[k]) if k == "verdict" else item[k])
                  for n, item in rows.items() for k, col in cols.items())
    touched = fill(ws, values, overwrite, "上書きしてよいかをユーザーに確かめ、よければ --overwrite を付けて流し直すこと")
    save_checked(wb, ws.title, touched, src["workbook"], path, openpyxl)
    moved = sum(n != item["row"] for n, item in rows.items())
    print("申請書: %d 行に書いた（列: %s）" % (len(rows), ", ".join(cols)))
    if moved:
        print("  T1 の後に位置が変わっていた %d 行は、今の位置に書いた" % moved)
    print("  検算: 合格（シートの構成と、書き込み対象のほかのセルに変化なし）")


def write_record(spec, deviations, base, path, openpyxl):
    """逸脱記録書を作る。base は雛形（無ければ None で、新しいブックにする）。"""
    rec = spec["deviation_record"]
    sheet = rec.get("sheet") or "逸脱記録"
    header_row = int(rec.get("header_row") or 1)
    start = int(rec.get("start_row") or header_row + 1)
    if base:
        wb = open_book(base, openpyxl, keep_vba=base.lower().endswith(".xlsm"))
        ws = pick_sheet(wb, sheet)
        cols = resolve(header_of(ws, header_row), rec["columns"], "逸脱記録書の列（deviation_record.columns）")
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet
        names = [k for k in ("seq", "rule_id", "file", "line", "code", "rationale", "alternative", "message")
                 if rec["columns"].get(k)]
        cols = dict((k, i) for i, k in enumerate(names, 1))
        for k, col in cols.items():
            ws.cell(header_row, col).value = rec["columns"][k]
    values = {}
    for i, item in enumerate(deviations):
        line = int(item["line"]) if item["line"].isdigit() else item["line"]
        values.update(((start + i, col), dict(item, seq=i + 1, line=line).get(k, "")) for k, col in cols.items())
    touched = fill(ws, values, False, "雛形の行が足りないか、start_row が違う。逸脱 %d 件が入る雛形にすること" % len(deviations))
    if base:
        save_checked(wb, sheet, touched, base, path, openpyxl)
    else:
        wb.save(path)
    print("逸脱記録書: %d 件を %d 行目から書いた" % (len(deviations), start))
    if not base:
        print("  ※ 雛形の指定が無いので新しいブックにした。"
              "社内様式があるなら form-spec.json の deviation_record.template に指定すること")


def publish(made, out_dir):
    """一時フォルダで作り終えたものを、まとめて出力先に置く。"""
    for path in made:
        dest = os.path.join(out_dir, os.path.basename(path))
        try:
            os.replace(path, dest)
        except PermissionError:
            die(1, "%s を置き換えられない。Excel で開いていたら閉じてから流し直すこと" % dest)
        print("出力: %s" % dest)


def main(argv):
    ap = argparse.ArgumentParser(description="判定結果の申請書への書き戻しと逸脱記録書の生成")
    ap.add_argument("--clusters", required=True, metavar="JSON", help="work/clusters.json")
    ap.add_argument("--form-spec", required=True, metavar="JSON", help="work/form-spec.json")
    ap.add_argument("--out-dir", default="out", metavar="DIR", help="出力先（既定: out）")
    ap.add_argument("--overwrite", action="store_true",
                    help="申請書の記入済みの欄も、今回の判定で上書きする（ユーザーの了承を得てから使う）")
    args = ap.parse_args(argv)

    openpyxl = load_openpyxl()
    spec = load_spec(args.form_spec)
    rep = check_triage.Report()
    counts = check_triage.check(args.clusters, rep)[0]
    if rep.errors:
        die(1, "判定が検査に通っていない（ERROR %d 件。例: %s: %s）。check_triage.py を流して T3 に戻ること"
            % ((len(rep.errors),) + rep.errors[0]))

    original = spec["source"]["workbook"]
    items = judged_findings(check_triage.load(args.clusters)["clusters"])
    deviations = [i for i in items if i["verdict"] == "deviate"]
    record = spec.get("deviation_record") or {}
    template = record.get("template")
    if deviations and template and not os.path.isfile(template):
        die(2, "逸脱記録書の雛形が見つからない: %s" % template)

    os.makedirs(args.out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out_dir) as tmp:  # 途中で止まれば中身ごと消える
        application = os.path.join(tmp, os.path.basename(original))
        write_application(spec, items, application, args.overwrite, openpyxl)
        made = [application]
        if deviations and record.get("columns"):
            if template and os.path.exists(original) and os.path.samefile(template, original):
                write_record(spec, deviations, application, application, openpyxl)  # 1冊に両方のシートがある様式
            else:
                name = os.path.basename(template) if template else RECORD_NAME
                path = os.path.join(tmp, name if name != os.path.basename(original) else "逸脱記録_" + name)
                write_record(spec, deviations, template, path, openpyxl)
                made.append(path)
        publish(made, args.out_dir)

    if deviations and not record.get("columns"):
        print("逸脱記録書: form-spec.json に deviation_record.columns が無いため生成しない（逸脱 %d 件）" % len(deviations))
    if not deviations:
        print("逸脱記録書: deviate が0件のため生成しない")
        old = os.path.join(args.out_dir, os.path.basename(template) if template else RECORD_NAME)
        if os.path.isfile(old) and os.path.basename(old) != os.path.basename(original):
            print("WARN   前回の逸脱記録書が残っている。今回の提出物に混ぜないこと: %s" % old)
    shapes = count_shapes(original)
    if shapes:
        print("WARN   原本の図形・テキストボックス %d 個は、生成した申請書には無い（openpyxl では保存できない）。"
              "承認印の枠などがあるなら、判定の列だけを原本へ貼り付けて使うこと" % shapes)
    if counts["deferred"]:
        print("WARN   deferred が %d 件残っている。成果物にその旨を明記し、伏せて提出しないこと" % counts["deferred"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
