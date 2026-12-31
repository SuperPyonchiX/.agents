#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仮説台帳に未クローズの仮説が残っていないかを検査する。

D6（水平展開と報告）のゲートとして実行する。

    python check_defect_log.py work/hypotheses.md [--unresolved]

--unresolved は根本原因を特定できずに終える場合に付ける。confirmed 0 件と、判断がつかずに
残った open を、ERROR ではなく WARN に落とす。未解決であることを報告に明記した場合にだけ使う。

終了コード:
    0  未クローズなし（--unresolved のときは、形式の誤りなし）
    1  ERROR あり、または台帳の形式が不正
    2  引数の指定ミス

状態として認めるのは open / running / confirmed / rejected / deferred の5つ。
open と running は未クローズとして扱う。
台帳の形式は assets/templates/hypotheses.md を参照。
依存は標準ライブラリのみ。
"""

import argparse
import re
import sys

# 列名の候補（表記揺れを吸収する）
COL_ID = {"id", "仮説id", "no", "no."}
COL_STATUS = {"状態", "ステータス", "status"}
COL_METHOD = {"検証方法", "検証手段", "method"}
COL_RESULT = {"検証結果", "結果", "result"}
COL_ORDER = {"順", "検証順", "order"}

STATUSES = {
    "open": "open", "未検証": "open",
    "running": "running", "検証中": "running",
    "confirmed": "confirmed", "確定": "confirmed", "採用": "confirmed",
    "rejected": "rejected", "棄却": "rejected", "不採用": "rejected",
    "deferred": "deferred", "見送り": "deferred", "未実施": "deferred",
}
ORDER = ("open", "running", "confirmed", "rejected", "deferred")
UPPER_LIMIT = 8  # D3 の検証上限（confirmed + rejected）

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# --- 台帳の表の読み方（cpp14-code-review・nextdesign-cpp14-implementation・cpp14-unit-test と同じコード） ---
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
        print("仮説 %d 件（%s）" % (sum(counts.values()), " / ".join("%s %d" % (s, counts[s]) for s in ORDER)))
        print("検証実施 %d 件 / 上限 %d 件" % (counts["confirmed"] + counts["rejected"], UPPER_LIMIT))
        print("ERROR %d 件 / WARN %d 件" % (len(self.errors), len(self.warns)))
        if self.errors:
            print("不合格。未クローズの仮説を残したまま完了として報告しないこと。")
        elif counts["open"]:
            print("形式は合格。未検証・判断保留の仮説が %d 件ある。報告に残課題として全件挙げること。" % counts["open"])
        else:
            print("合格。未クローズの仮説はない。")
        return 1 if self.errors else 0


def find_col(header, names):
    return next((i for i, c in enumerate(header) if c.lower() in names), None)


def check(path, rep, unresolved=False):
    """ID 列と状態列の両方を持つ表だけを見る。集計表や履歴は自然に除外される。"""
    counts = dict((s, 0) for s in ORDER)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeError) as e:
        rep.error(path, "読み込めない (%s)" % e)
        return False, counts

    seen_table = False
    seen_ids = set()
    for header_line, header, rows in read_tables(lines):
        id_col, status_col = find_col(header, COL_ID), find_col(header, COL_STATUS)
        cols = {"method": find_col(header, COL_METHOD), "result": find_col(header, COL_RESULT),
                "order": find_col(header, COL_ORDER)}
        if id_col is None or status_col is None:
            continue
        seen_table = True
        missing = [k for k in ("method", "result") if cols[k] is None]
        if missing:
            rep.error("%s:%d" % (path, header_line), "必須列がない: %s" % ", ".join(missing))
        for n, cells in rows:
            where = "%s:%d" % (path, n)
            if len(cells) != len(header):
                rep.error(where, "列数が見出しと一致しない（%d 列、見出しは %d 列。セルの中の | は \\| と書く）"
                          % (len(cells), len(header)))
                continue
            hid = cells[id_col].strip("*`")
            if "<" in hid or not any(cells):
                continue  # 雛形の見本の行
            if not hid:
                rep.error(where, "ID が空の行がある")
                continue
            if hid in seen_ids:
                rep.error(where, "仮説IDが重複している: %s" % hid)
            seen_ids.add(hid)
            status = STATUSES.get(cells[status_col].strip("*`").lower())
            if status is None:
                rep.error(where, "仮説 %s の状態が不正: '%s'（%s のいずれか）"
                          % (hid, cells[status_col], " / ".join(ORDER)))
                continue
            counts[status] += 1

            def empty(name):
                return cols[name] is not None and cells[cols[name]].lower() in EMPTY

            if status == "open":
                if unresolved:
                    rep.warn(where, "仮説 %s が open のまま。未検証か、検証したが判断がつかなかったかを報告に書くこと" % hid)
                else:
                    rep.error(where, "仮説 %s が未検証のまま残っている"
                                     "（検証するか、別仮説が確定したため見送るなら deferred に理由付きで落とすこと）" % hid)
            elif status == "running":
                rep.error(where, "仮説 %s が検証中のまま残っている"
                                 "（中断された可能性がある。open に戻して検証し直すこと）" % hid)
            else:
                if empty("result"):
                    what = "なぜ検証しなくてよいと判断したか" if status == "deferred" else "観測した事実"
                    rep.error(where, "仮説 %s が %s だが検証結果が空。%sを書くこと" % (hid, status, what))
                if status != "deferred" and empty("method"):
                    rep.error(where, "仮説 %s が %s だが検証方法が空。"
                                     "何をどこで観測して判断したかを書くこと" % (hid, status))
                if status != "deferred" and empty("order"):
                    rep.warn(where, "仮説 %s に検証順が付いていない。"
                                    "確度とコストで並べ替えたか確認すること" % hid)
    return seen_table, counts


def judge(seen_table, counts, unresolved, rep, path):
    if not seen_table:
        rep.error(path, "ID 列と状態列を持つ仮説一覧が読めない。"
                        "assets/templates/hypotheses.md の表形式を確認すること")
        return
    total = sum(counts.values())
    if total == 0:
        rep.error(path, "仮説が1件も登録されていない")
        return
    if total < 3:
        rep.warn(path, "仮説が %d 件しかない。1〜2件で進めると、その仮説に合う証拠だけを集めることになる。"
                       "references/defect-patterns.md の各パターンを当てて追加したか確認すること" % total)

    verified = counts["confirmed"] + counts["rejected"]
    if verified > UPPER_LIMIT:
        rep.warn(path, "検証実施が %d 件で上限 %d 件を超えている。"
                       "収束していない可能性がある。方針を変えるかユーザーに相談すること"
                 % (verified, UPPER_LIMIT))

    if counts["confirmed"] == 0:
        msg = ("根本原因が確定していない（confirmed 0 件）。"
               "未解決として報告するなら、試した仮説と観測できた事実と次に試すべきことを"
               "報告に明記すること")
        if unresolved:
            rep.warn(path, msg + "（--unresolved 指定のため WARN に落とした）")
        else:
            rep.error(path, msg + "。未解決で終える場合は --unresolved を付けて実行すること")
    elif counts["confirmed"] > 1:
        rep.warn(path, "confirmed が %d 件ある。複合要因なら妥当だが、"
                       "それぞれが現象のどの部分を説明するのかを報告に書くこと" % counts["confirmed"])


def main(argv):
    ap = argparse.ArgumentParser(description="仮説台帳の未クローズ検査")
    ap.add_argument("hypotheses_log", help="work/hypotheses.md")
    ap.add_argument("--unresolved", action="store_true",
                    help="根本原因を特定できずに終える場合に付ける。confirmed 0 件と、残った open を WARN に落とす")
    args = ap.parse_args(argv)

    rep = Report()
    seen_table, counts = check(args.hypotheses_log, rep, args.unresolved)
    judge(seen_table, counts, args.unresolved, rep, args.hypotheses_log)
    return rep.dump(counts)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
