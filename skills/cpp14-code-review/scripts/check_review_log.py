#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""レビュー指摘台帳に未クローズの指摘が残っていないかを検査する。

    python check_review_log.py work/review-log.md [--allow-open]

--allow-open は、直す前の報告（R4）で使う。open を ERROR ではなく WARN にして件数を出す。
台帳の形式の誤りは、付けても ERROR のまま。是正の確認（R5）では付けない。

終了コード:
    0  open の指摘なし（--allow-open のときは、形式の誤りなし）
    1  open が残っている、または台帳の形式が不正
    2  引数の指定ミス

状態として認めるのは open / fixed / accepted / rejected の4つ。
表記揺れの吸収範囲と台帳の形式は references/scan-rules.md を参照。
依存は標準ライブラリのみ。
"""

import argparse
import re
import sys

# 列名の候補（表記揺れを吸収する）
COL_ID = {"id", "指摘id", "no", "no."}
COL_STATUS = {"状態", "ステータス", "status"}
COL_SEVERITY = {"重大度", "severity"}
COL_REASON = {"対応/理由", "対応・理由", "対応", "理由", "reason"}

STATUSES = {
    "open": "open", "未対応": "open", "対応中": "open",
    "fixed": "fixed", "修正済": "fixed",
    "accepted": "accepted", "承認済": "accepted",
    "rejected": "rejected", "不採用": "rejected",
}
ORDER = ("open", "fixed", "accepted", "rejected")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# --- 台帳の表の読み方（cpp14-defect-analysis・nextdesign-cpp14-implementation・cpp14-unit-test と同じコード） ---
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


class Report(object):
    def __init__(self):
        self.errors = []
        self.warns = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))

    def dump(self, counts):
        for where, msg in self.errors:
            print("ERROR  %s: %s" % (where, msg))
        for where, msg in self.warns:
            print("WARN   %s: %s" % (where, msg))
        print()
        print("指摘 %d 件（%s）" % (sum(counts.values()), " / ".join("%s %d" % (s, counts[s]) for s in ORDER)))
        print("ERROR %d 件 / WARN %d 件" % (len(self.errors), len(self.warns)))
        if self.errors:
            print("不合格。上の行を直してから、もう一度実行すること。")
        elif counts["open"]:
            print("形式は合格。open が %d 件ある。全件を報告に挙げ、扱いの返事を得ること。" % counts["open"])
        else:
            print("合格。未クローズの指摘はない。")
        return 1 if self.errors else 0


def find_col(header, names):
    return next((i for i, c in enumerate(header) if c.lower() in names), None)


def check(path, rep, allow_open=False):
    """ID 列と状態列の両方を持つ表だけを見る。集計表や逸脱承認一覧は自然に除外される。"""
    counts = dict((s, 0) for s in ORDER)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeError) as e:
        rep.error(path, "読み込めない (%s)" % e)
        return counts

    seen_table = False
    seen_ids = set()
    for header_line, header, rows in read_tables(lines):
        id_col, status_col = find_col(header, COL_ID), find_col(header, COL_STATUS)
        severity_col, reason_col = find_col(header, COL_SEVERITY), find_col(header, COL_REASON)
        if id_col is None or status_col is None:
            continue
        seen_table = True
        if reason_col is None:
            rep.error("%s:%d" % (path, header_line), "必須の対応/理由列がない")
        for n, cells in rows:
            where = "%s:%d" % (path, n)
            if len(cells) != len(header):
                rep.error(where, "列数が見出しと一致しない（%d 列、見出しは %d 列。セルの中の | は \\| と書く）"
                          % (len(cells), len(header)))
                continue
            rid = cells[id_col].strip("*`")
            if "<" in rid or not any(cells):
                continue  # 雛形の見本の行
            if not rid:
                rep.error(where, "ID が空の行がある")
                continue
            if rid in seen_ids:
                rep.error(where, "指摘IDが重複している: %s" % rid)
            seen_ids.add(rid)
            status = STATUSES.get(cells[status_col].strip("*`").lower())
            if status is None:
                rep.error(where, "指摘 %s の状態が不正: '%s'（%s のいずれか）" % (rid, cells[status_col], " / ".join(ORDER)))
                continue
            counts[status] += 1
            if status == "open":
                (rep.warn if allow_open else rep.error)(
                    where, "指摘 %s が %s のまま残っている（修正するか、ユーザーの了承を得て accepted にする）"
                    % (rid, cells[status_col]))
            elif reason_col is not None and cells[reason_col].lower() in EMPTY:
                what = {"fixed": "何をどこで直したか", "accepted": "なぜ直さないでよいか", "rejected": "なぜ違反でないか"}[status]
                rep.error(where, "指摘 %s が %s だが、対応/理由が空。%sを書くこと" % (rid, status, what))
            if status == "accepted" and severity_col is not None and cells[severity_col].lower() in ("高", "high"):
                rep.warn(where, "指摘 %s は重大度「高」で accepted。ユーザーの個別了承を得たか確認すること" % rid)

    if not seen_table:
        rep.error(path, "ID 列と状態列を持つ指摘一覧が読めない。"
                        "assets/templates/review-log.md の表形式を確認すること")
    elif not seen_ids:
        rep.error(path, "指摘が1件も登録されていない。"
                        "指摘0件だった場合も、当てた観点と結論を1行残すこと（雛形の見本の行は数えない）")
    return counts


def main(argv):
    ap = argparse.ArgumentParser(description="レビュー指摘台帳の未クローズ検査")
    ap.add_argument("review_log", help="work/review-log.md")
    ap.add_argument("--allow-open", action="store_true", help="直す前の報告（R4）で使う。open を WARN にする")
    args = ap.parse_args(argv)
    rep = Report()
    return rep.dump(check(args.review_log, rep, args.allow_open))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
