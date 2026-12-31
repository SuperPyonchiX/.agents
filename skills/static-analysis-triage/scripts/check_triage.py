#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""トリアージ結果に、未判定・根拠の欠落・落ちた指摘が残っていないかを検査する。

T3（トリアージ）の完了条件として実行する。write_forms.py も、書く前に同じ検査を通す。

    python check_triage.py work/clusters.json [--findings work/findings.json]

--findings を省くと、clusters.json に記録された元のファイルか、同じフォルダの findings.json を使う。

終了コード:
    0  合格。全指摘に判定と根拠がある
    1  未判定・根拠の欠落・クラスタから落ちた指摘がある
    2  引数の指定ミス、ファイルが無い

判定値と必須項目の意味は references/triage-criteria.md を参照。
依存は標準ライブラリのみ。
"""

import argparse
import collections
import json
import os
import sys

VERDICTS = ("fix", "deviate", "false_positive", "deferred")
FP_CODES = ("FP-PATH", "FP-RANGE", "FP-ALIAS", "FP-EXT", "FP-MACRO", "FP-CFG", "FP-STD")
DV_CODES = ("DV-HW", "DV-PERF", "DV-EXT", "DV-COMPAT", "DV-LANG", "DV-STD")
EMPTY = ("", "—", "-", "なし", "n/a", "na", "tbd", "未定")
MIN_RATIONALE = 10  # 根拠として最低限の文字数。「問題ない」で閉じさせない

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


class Report(object):
    def __init__(self):
        self.errors = []
        self.warns = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))


def is_blank(value):
    return not value or str(value).strip().lower() in EMPTY


def rows_text(rows, limit=20):
    rows = sorted(rows, key=lambda r: r or 0)
    return ", ".join(str(r) for r in rows[:limit]) + (" ほか %d 行" % (len(rows) - limit) if len(rows) > limit else "")


def load(path):
    if not os.path.isfile(path):
        print("ERROR  見つからない: %s" % path, file=sys.stderr)
        sys.exit(2)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print("ERROR  読めない: %s (%s)" % (path, e), file=sys.stderr)
        sys.exit(2)


def check_verdict(rep, where, judgment):
    """1件分の判定を検査する。クラスタ単位でもメンバー単位でも同じ規則を当てる。"""
    verdict, code, rationale, alternative = (judgment.get(k) for k in ("verdict", "code", "rationale", "alternative"))
    if is_blank(verdict):
        rep.error(where, "未判定。verdict が空")
        return None
    v = str(verdict).strip()
    if v not in VERDICTS:
        rep.error(where, "verdict が不正: '%s'（%s のいずれか）" % (v, " / ".join(VERDICTS)))
        return None

    if is_blank(rationale):
        rep.error(where, "%s だが rationale が空。判断の根拠を書くこと" % v)
    elif len(str(rationale).strip()) < MIN_RATIONALE:
        rep.warn(where, "%s の rationale が短い: '%s'。"
                        "後から他人が読んで判断を追える粒度にすること" % (v, rationale))

    c = ("" if is_blank(code) else str(code).strip().upper())
    if v == "false_positive":
        if not c:
            rep.error(where, "false_positive だが FP コードが無い。"
                             "解析限界を特定できないなら deferred にすること")
        elif c not in FP_CODES:
            rep.error(where, "FP コードが不正: '%s'（%s のいずれか）" % (c, " / ".join(FP_CODES)))
    elif v == "deviate":
        if not c:
            rep.error(where, "deviate だが DV コードが無い")
        elif c not in DV_CODES:
            rep.error(where, "DV コードが不正: '%s'（%s のいずれか）" % (c, " / ".join(DV_CODES)))
        if is_blank(alternative):
            rep.error(where, "deviate だが代替措置 (alternative) が空。"
                             "代替措置のない逸脱はリスクを放置しているのと同じ")
    elif c:
        rep.warn(where, "%s に分類コード '%s' が付いている。fix / deferred では使わない" % (v, c))
    return v


def check_coverage(rep, path, data, clusters, findings_path):
    """findings.json の全部の行が、ちょうど1つのクラスタに入っているかを確かめる。"""
    beside = os.path.join(os.path.dirname(os.path.abspath(path)), "findings.json")
    source = findings_path or next((p for p in (data.get("source") or "", beside) if os.path.isfile(p)), None)
    if not source:
        rep.error(path, "元の findings.json が見つからず、落ちた指摘が無いことを確かめられない。--findings で指定すること")
        return
    findings = load(source)
    want = collections.Counter(f.get("row") for f in findings.get("findings") or [])
    have = collections.Counter(m.get("row") for c in clusters for m in c.get("members") or [])
    if want - have:
        rep.error(path, "どのクラスタにも入っていない指摘がある: 申請書の %s 行目" % rows_text((want - have).elements()))
    if have - want:
        rep.error(path, "2つのクラスタに入っているか、%s に無い指摘がある: 申請書の %s 行目"
                  % (os.path.basename(source), rows_text((have - want).elements())))
    skipped = findings.get("skipped_rows") or []
    if skipped:
        rep.warn(source, "必須列が空のため T1 で取り込まなかった行がある: 申請書の %s 行目。判定は書かれない"
                 % rows_text(s.get("row") for s in skipped))


def check(path, rep, findings_path=None):
    """検査して (verdict 別の件数, 分類コード別, 逸脱のルール別, deferred の一覧, 指摘の総数) を返す。"""
    counts, codes, deviated, deferred = collections.Counter(), collections.Counter(), collections.Counter(), []
    data = load(path)
    clusters = data.get("clusters") or []
    if not clusters:
        rep.error(path, "クラスタが0件。T2 の出力を確認すること")
        return counts, codes, deviated, deferred, 0
    check_coverage(rep, path, data, clusters, findings_path)

    for c in clusters:
        rule = c.get("rule_id") or "-"
        where = "%s [%s]" % (c.get("cluster_id") or c.get("fingerprint") or "?", rule)
        members = c.get("members") or []
        if c.get("status") != "done":
            rep.error(where, "status が '%s' のまま。T3 で判定してから done にすること" % (c.get("status") or "未設定"))
        if c.get("uniformity") not in ("uniform", "individual"):
            rep.error(where, "uniformity が '%s' のまま。T3 で uniform か individual かを決めること"
                      % (c.get("uniformity") or "未設定"))

        if c.get("uniformity") == "individual":
            units = [("%s / %s 行目" % (where, m.get("row")), m, 1) for m in members]
        else:
            units = [(where, c, len(members))]
        for unit, judgment, n in units:
            v = check_verdict(rep, unit, judgment)
            if not v:
                continue
            counts[v] += n
            if v in ("deviate", "false_positive"):
                codes[str(judgment.get("code") or "コード無し").strip().upper()] += n
            if v == "deviate":
                deviated[rule] += n
            if v == "deferred":
                deferred.append(("%s（%d 件）" % (unit, n), judgment.get("rationale") or ""))
    return counts, codes, deviated, deferred, sum(len(c.get("members") or []) for c in clusters)


def main(argv):
    ap = argparse.ArgumentParser(description="トリアージ結果の未判定・根拠欠落・落ちた指摘の検査")
    ap.add_argument("clusters", help="work/clusters.json")
    ap.add_argument("--findings", metavar="JSON", help="元の指摘一覧（既定: clusters.json に記録されたもの）")
    args = ap.parse_args(argv)

    rep = Report()
    counts, codes, deviated, deferred, total = check(args.clusters, rep, args.findings)

    for where, msg in rep.errors:
        print("ERROR  %s: %s" % (where, msg))
    for where, msg in rep.warns:
        print("WARN   %s: %s" % (where, msg))

    print()
    print("指摘 %d 件中 %d 件に判定あり" % (total, sum(counts.values())))
    print("  " + " / ".join("%s %d" % (v, counts[v]) for v in VERDICTS))
    if codes:
        print("  分類コード別: " + " / ".join("%s %d" % kv for kv in codes.most_common()))
    if deviated:
        print("  逸脱のルール別: " + " / ".join("%s %d" % kv for kv in deviated.most_common()))

    if deferred:
        print()
        print("deferred（T5 の報告で全件を個別に列挙すること）:")
        for where, reason in deferred:
            print("  - %s: %s" % (where, reason or "（理由が空。何が足りないかを書くこと）"))

    print()
    print("ERROR %d 件 / WARN %d 件" % (len(rep.errors), len(rep.warns)))
    if rep.errors:
        print("不合格。未判定を残したまま完了として報告しないこと。")
        return 1
    print("合格。全指摘に判定と根拠がある。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
