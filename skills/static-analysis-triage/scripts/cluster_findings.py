#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""指摘をフィンガープリントで束ね、過去の判定を引き継ぐ。

T2（クラスタリング）と T5（判定DBの保存）で使う。

    python cluster_findings.py --findings work/findings.json --scope work/triage-scope.json \
        -o work/clusters.json
    python cluster_findings.py --clusters work/clusters.json --scope work/triage-scope.json \
        --save-decisions

-o の先に判定の入った clusters.json があるとき（T1 からやり直したとき）は、同じ指摘の判定を引き継ぎ、
前の内容を clusters.json.bak に残す。判定DBは、前の clusters.json に無かったクラスタにだけ当てる。

終了コード:
    0  正常
    1  入力が不正（指摘0件 / 判定DBが壊れている / 判定の入っていないクラスタを保存しようとした /
       -o の先に別の申請書の判定がある / triage-scope.json に <…> が残っている）
    2  引数の指定ミス、ファイルが無い

フィンガープリントの設計と uniformity の判断基準は references/clustering.md を参照。
依存は標準ライブラリのみ。
"""

import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

# uniformity の推定に使う語。references/clustering.md の表と対応させる。引用の中は見ない。
# 英語は語の単位で当てる。const・using・signed のように両方の問題に出る広い語は入れない。
INDIVIDUAL_RE = re.compile(
    r"\b(?:null|nullptr|dereferenc\w*|bounds?|out[- ]of[- ]range|over(?:flow|run)\w*|under(?:flow|run)\w*|wrap\w*|"
    r"uninitiali[sz]ed|(?:not|never) (?:been )?initiali[sz]ed|leak\w*|freed?|resources?|alias\w*|races?|concurren\w*|"
    r"threads?|interrupts?|atomic\w*|divi(?:de|ded|sion|sor)|zero|unreachable|infeasible|dead|never (?:used|read)|"
    r"range|taint\w*|after|lifetime|dangling|moved[- ]from|deadlock\w*|buffers?|index\w*|alters?)\b"
    r"|ヌル|参照外し|間接参照|境界|範囲外|オーバーフロー|アンダーフロー|ラップアラウンド|未初期化|初期化されて|リーク|解放|"
    r"リソース|別名|競合|並行|スレッド|割り?込み?|除算|ゼロ|到達不能|到達しない|デッドコード|使用されない|値域|寿命|バッファ|添字")
UNIFORM_RE = re.compile(
    r"\b(?:(?:c|old|functional)[- ]style|(?:reinterpret|const|dynamic)_cast|implicit(?:ly)? (?:\w+ )?conver\w+|signed and unsigned|signedness|"
    r"braces?|compound statement|goto|magic|literals?|naming|identifier names?|include (?:guards?|order)|header guards?|"
    r"switch|default (?:clause|label|case)|enum(?:erat\w+)?|constexpr|explicit|comments?|indent\w*|typedefs?)\b"
    r"|c\s*(?:スタイル|形式)|キャスト|暗黙の(?:型)?変換|暗黙的な(?:型)?変換|型変換|波括弧|ブレース|マジックナンバー|リテラル|命名|"
    r"インクルード|列挙|コメント|字下げ")

# コード断片の正規化で残す語。型・修飾子・標準の関数が問題の種類を決めるので、これだけ残して
# 変数名と自作の関数名は ID に潰す。残さないと value_0 と value_1 が別クラスタになる。
KEEP_IDENTIFIERS = frozenset("""
alignas alignof asm auto bool break case catch char char16_t char32_t class const
constexpr const_cast continue decltype default delete do double dynamic_cast else
enum explicit export extern false float for friend goto if inline int long mutable
namespace new noexcept nullptr operator private protected public register
reinterpret_cast return short signed sizeof static static_assert static_cast struct
switch template this thread_local throw true try typedef typeid typename union
unsigned using virtual void volatile wchar_t while
int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t
int_least8_t int_least16_t int_least32_t int_least64_t
uint_least8_t uint_least16_t uint_least32_t uint_least64_t
int_fast8_t int_fast16_t int_fast32_t int_fast64_t
uint_fast8_t uint_fast16_t uint_fast32_t uint_fast64_t
size_t ssize_t ptrdiff_t intptr_t uintptr_t intmax_t uintmax_t
std NULL nullptr_t
boolean uint8 uint16 uint32 uint64 sint8 sint16 sint32 sint64 float32 float64
malloc calloc realloc free memcpy memmove memset memcmp strcpy strncpy strcat strncat strcmp strncmp strlen
printf sprintf snprintf vsprintf scanf sscanf gets atoi atol atof strtol strtoul abort exit atexit system getenv
setjmp longjmp signal raise rand srand errno offsetof assert
""".split())

# 注釈・文字列・文字・数値・識別子を1回の走査で見分ける。順に置き換えると、置いた印まで識別子として潰れる。
TOKEN_RE = re.compile(
    r"(?P<note>//[^\n]*|/\*.*?\*/)"
    r'|(?P<S>\b(?:u8|u|U|L)?"(?:\\.|[^"\\])*"|"(?:\\.|[^"\\])*")'
    r"|(?P<C>(?<!\w)(?:u8|u|U|L)?'(?:\\.|[^'\\])*')"
    r"|(?P<N>(?<![\w.])(?:0[xX][0-9a-fA-F']+|0[bB][01']+|(?:\d[\d']*\.?[\d']*|\.\d[\d']*)(?:[eE][+-]?\d+)?)[uUlLfF]*)"
    r"|(?P<I>[A-Za-z_]\w*)", re.DOTALL)
FINGERPRINT_VERSION = 2  # normalize_message / normalize_code を変えたら上げる
# 英字に続く ' は引用の始まりではない（isn't など）。
QUOTED_RE = re.compile(r"(?<![A-Za-z0-9_])'([^']*)'|\"([^\"]*)\"|`([^`]*)`|「([^」]*)」")
NUM_RE = re.compile(r"\b(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d+)?)\b")
JUDGMENT = ("verdict", "code", "rationale", "alternative")
# 周りのコードが変わると前提が崩れるので、判定DBからは参考として出すだけにする。references/tool-messages.md
CONTEXT_FP = ("FP-PATH", "FP-RANGE", "FP-ALIAS")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def die(code, msg):
    print("ERROR  %s" % msg, file=sys.stderr)
    sys.exit(code)


def load_json(path, code=2):
    if not os.path.isfile(path):
        die(code, "見つからない: %s" % path)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        die(code, "読めない: %s (%s)" % (path, e))


def save_json(path, payload):
    """途中で止まっても前の内容が壊れないよう、書き終えてから置き換える。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)


def now():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def normalize_code(text):
    """コード断片を正規化する。注釈を除き、リテラル・数値・変数名を潰し、型と修飾子と標準の関数だけ残す。"""
    def mark(m):
        kind = m.lastgroup
        if kind == "note":
            return " "
        if kind != "I":
            return "<%s>" % kind
        return m.group() if m.group() in KEEP_IDENTIFIERS else "ID"
    s = re.sub(r"\s+", " ", TOKEN_RE.sub(mark, text or ""))
    return re.sub(r" ?([^\w\s]) ?", r"\1", s).strip()


def normalize_message(text):
    """メッセージを正規化する。引用の中はコードと同じ規則で、外は数値だけを潰す。"""
    s = QUOTED_RE.sub(lambda m: "'%s'" % normalize_code(next(g for g in m.groups() if g is not None)), text or "")
    return re.sub(r"\s+", " ", NUM_RE.sub("<N>", s)).strip().lower()


def fingerprint_of(rec):
    material = "|".join(((rec.get("rule_id") or "").strip(), normalize_message(rec.get("message")),
                         normalize_code(rec.get("code"))))
    return hashlib.sha1(material.encode("utf-8")).hexdigest()[:12]


def guess_uniformity(rec):
    """ルールIDとメッセージの語から uniformity を推定する。

    推定でしかないので、T3 で上書きしてよい。どちらの語にも当たらない、両方に当たるなら unknown にする。
    """
    hay = QUOTED_RE.sub(" ", "%s %s" % (rec.get("rule_id") or "", rec.get("message") or "")).lower()
    individual, uniform = bool(INDIVIDUAL_RE.search(hay)), bool(UNIFORM_RE.search(hay))
    if individual == uniform:
        return "unknown"
    return "individual" if individual else "uniform"


def under(path, folder):
    """path が folder の下にあるか。フォルダの区切りで比べ、絶対パスの途中に現れる場合も含める。"""
    p, x = ("/" + re.sub(r"^(?:\./)+", "", s.replace("\\", "/")).strip("/").casefold() for s in (path or "", folder))
    return len(x) > 1 and (p == x or p.endswith(x) or x + "/" in p)


def member_key(m):
    return tuple(str(m.get(k) or "").strip() for k in ("id", "file", "line", "message"))


def load_decisions(path):
    """判定DBを読む。フィンガープリントの版が違うものは使わない。戻り値は (判定, 版)。"""
    if not path or not os.path.isfile(path):
        return {}, None
    data = load_json(path, code=1)
    if not isinstance(data, dict) or not isinstance(data.get("decisions"), dict):
        die(1, "判定DBが壊れている（decisions オブジェクトが無い）: %s" % path)
    version = data.get("fingerprint_version", 1)
    if version != FINGERPRINT_VERSION:
        print("WARN   判定DBはフィンガープリントの版が違う（%s → %s）ので再適用しない（%d 件）: %s"
              % (version, FINGERPRINT_VERSION, len(data["decisions"]), path))
        return {}, version
    return data["decisions"], version


def tool_versions(scope):
    return dict(((t.get("name") or "").strip().casefold(), str(t.get("version") or "")) for t in scope.get("tools") or [])


def load_previous(path, workbook):
    """T1 からやり直したときの、前の clusters.json。判定が1つも無ければ引き継ぐものは無い。"""
    if not os.path.isfile(path):
        return []
    data = load_json(path, code=1)
    clusters = data.get("clusters") or []
    if not any(j.get("verdict") for c in clusters for j in [c] + (c.get("members") or [])):
        return []
    if data.get("source_workbook") != workbook:
        die(1, "%s に、別の申請書（%s）の判定が入っている。別の仕分けなら -o の先を変えるか退避すること。\n"
               "       同じ申請書の名前を変えただけなら、このファイルの source_workbook を '%s' に直してから流し直すこと"
            % (path, data.get("source_workbook") or "記録なし", workbook))
    shutil.copyfile(path, path + ".bak")
    return clusters


def carry_over(groups, previous):
    """前の判定を引き継ぐ。クラスタは cluster_id、メンバーは通番・ファイル・行・メッセージで突き合わせる。"""
    kept, single, lost = 0, 0, []
    for old in previous:
        g = groups.get(old.get("cluster_id"))
        waiting = collections.defaultdict(list)
        for m in g["members"] if g else []:
            waiting[member_key(m)].append(m)
        if g:
            g.update((k, old.get(k)) for k in JUDGMENT + ("status", "uniformity", "uniformity_source",
                                                          "auto_applied", "previous_decision"))
            kept += bool(old.get("verdict"))
        elif old.get("verdict"):
            lost.append("%s %s（%d 件）" % (old.get("rule_id") or "-", old.get("cluster_id"), len(old.get("members") or [])))
        for m in old.get("members") or []:
            if m.get("verdict") and waiting[member_key(m)]:
                waiting[member_key(m)].pop(0).update((k, m.get(k)) for k in JUDGMENT)
                single += 1
            elif m.get("verdict"):
                lost.append("%s %s:%s" % (old.get("rule_id") or "-", m.get("file"), m.get("line")))
        if g and g["uniformity"] == "individual" and not all(m.get("verdict") for m in g["members"]):
            g["status"] = "pending"
    print("前の clusters.json から引き継いだ判定: クラスタ %d 個、1件ずつ判定したもの %d 件（前の内容は .bak に残した）" % (kept, single))
    if lost:
        print("WARN   今回の指摘に無いため引き継がなかった判定: %d 件（%s%s）"
              % (len(lost), " / ".join(lost[:5]), " ほか" if len(lost) > 5 else ""))


def build(findings_path, scope, out_path):
    data = load_json(findings_path)
    findings = data.get("findings") or []
    if not findings:
        die(1, "指摘が0件。T1 の出力を確認すること")
    previous = load_previous(out_path, data.get("source_workbook"))

    externals = [x for x in scope.get("external_paths") or [] if x]
    for x in externals:
        if not any(under(rec.get("file"), x) for rec in findings):
            print("WARN   external_paths の '%s' に当たる指摘が無い。申請書のパスの書き方と合っているか確かめること" % x)
    tools = scope.get("tools") or []
    default_tool = tools[0].get("name") or "" if len(tools) == 1 else ""

    groups = {}
    for rec in findings:
        fp = fingerprint_of(rec)
        ext = any(under(rec.get("file"), x) for x in externals)
        # 外部提供コードと自社コードは判定が割れる（DV-EXT か fix か）ので別クラスタにする。
        cluster_id = fp + ("@external" if ext else "")
        g = groups.setdefault(cluster_id, {
            "cluster_id": cluster_id,
            "fingerprint": fp,
            "external": ext,
            "rule_id": (rec.get("rule_id") or "").strip(),
            "tool": (rec.get("tool") or default_tool).strip(),
            "uniformity": guess_uniformity(rec),
            "uniformity_source": "heuristic",
            "representative": dict((k, rec.get(k, "")) for k in
                                   ("file", "line", "function", "severity", "message", "code")),
            "members": [],
            "status": "pending",
            "verdict": None, "code": None, "rationale": None, "alternative": None,
            "auto_applied": False,
            "previous_decision": None,
        })
        g["members"].append(dict([("row", rec.get("row"))]
                                 + [(k, rec.get(k, "")) for k in ("id", "file", "line", "message")]))
    for g in groups.values():
        g["member_count"] = len(g["members"])

    decisions, _ = load_decisions(scope.get("decisions_db"))
    versions, changed = tool_versions(scope), collections.Counter()
    applied = hinted = 0
    seen = set(old.get("cluster_id") for old in previous)
    for cid, g in groups.items():
        prev = decisions.get(cid)
        if not prev or cid in seen:
            continue
        before, after = prev.get("tool_version"), versions.get(g["tool"].casefold())
        if before and after and before != after:
            changed["%s %s → %s" % (g["tool"], before, after)] += 1
        if g["uniformity"] == "individual" or prev.get("code") in CONTEXT_FP:
            g["previous_decision"] = prev  # 字面が同じでも前提が違いうる。参考に出すだけにする
            hinted += 1
            continue
        g.update((k, prev.get(k)) for k in JUDGMENT)
        g.update(auto_applied=True, status="done", uniformity="uniform", uniformity_source="decisions_db")
        applied += 1
    if previous:
        carry_over(groups, previous)

    clusters = sorted(groups.values(), key=lambda c: (-c["member_count"], c["cluster_id"]))
    save_json(out_path, {
        "version": 1,
        "generated_at": now(),
        "source": findings_path,
        "source_workbook": data.get("source_workbook"),
        "decisions_db": scope.get("decisions_db"),
        "clusters": clusters,
    })

    counts = collections.Counter(c["uniformity"] for c in clusters)
    print("指摘 %d 件 → クラスタ %d 個（圧縮率 %.1f 倍）" % (len(findings), len(clusters), len(findings) / len(clusters)))
    print("uniformity: uniform %d / individual %d / unknown %d"
          % (counts["uniform"], counts["individual"], counts["unknown"]))
    print("判定DB: %s（登録 %d 件）" % (scope.get("decisions_db") or "未設定", len(decisions)))
    print("自動再適用: %d クラスタ / 参考表示のみ: %d クラスタ" % (applied, hinted))
    print("未判定: %d クラスタ" % sum(c["status"] != "done" for c in clusters))
    print("出力: %s" % out_path)

    for name, count in changed.items():
        print("WARN   過去の判定とツールの版が違う: %s（%d クラスタ）。抜き取り確認の件数を増やすこと" % (name, count))
    if applied:
        print()
        print("T2 の抜き取り確認を行うこと。auto_applied のクラスタから3件（3件未満なら全件）を選び、")
        print("コードを読んで判定が今回のコードにも妥当か確認する。1件でも妥当でなければ、")
        print("そのルールIDの自動再適用をすべて解除して T3 で判定し直すこと。")
    if len(clusters) > len(findings) * 0.8:
        rule, _ = collections.Counter(c["rule_id"] for c in clusters).most_common(1)[0]
        print()
        print("WARN   クラスタ数が指摘件数の8割を超えている。ほとんど束ねられていない。")
        print("       いちばん割れているルール %s の、正規化した後の字面:" % rule)
        for c in [c for c in clusters if c["rule_id"] == rule][:3]:
            r = c["representative"]
            print("         %s | %s" % (normalize_message(r["message"])[:100], normalize_code(r["code"])[:60]))
        print("       違っている所が、引用符の無い変数名や、該当コードの列に入った前後の行なら、")
        print("       その列の指定を見直すこと（references/clustering.md の「束ならないとき」）。")
    return 0


def save_decisions(clusters_path, scope):
    db_path = scope.get("decisions_db")
    if not db_path:
        die(2, "triage-scope.json に decisions_db が無い")
    clusters = load_json(clusters_path).get("clusters") or []
    if not clusters:
        die(1, "クラスタが0件: %s" % clusters_path)
    unjudged = [c["cluster_id"] for c in clusters if c.get("uniformity") != "individual" and not c.get("verdict")]
    if unjudged:
        die(1, "判定の入っていないクラスタが %d 件ある。先に T3 を終えること（例: %s）"
            % (len(unjudged), ", ".join(unjudged[:3])))

    decisions, version = load_decisions(db_path)
    if version not in (None, FINGERPRINT_VERSION):
        old = "%s.v%s" % (db_path, version)
        shutil.copyfile(db_path, old)
        print("古い版の判定DBは残した: %s" % old)
    versions, saved = tool_versions(scope), collections.Counter()
    for c in clusters:
        cid = c["cluster_id"]
        if c.get("uniformity") == "individual" or c.get("verdict") == "deferred":
            # メンバーごとに判定が違うか、まだ判断していない。前に保存した判定が残っていると、次回また適用されるので消す。
            saved["individual" if c.get("uniformity") == "individual" else "deferred"] += 1
            saved["取り消し"] += decisions.pop(cid, None) is not None
            continue
        old = decisions.get(cid)
        if old and all(old.get(k) == c.get(k) for k in JUDGMENT):
            saved["そのまま"] += 1  # いつ、どの版の指摘に対して決めたかを書き換えない
            continue
        rep, tool = c.get("representative") or {}, c.get("tool") or ""
        decisions[cid] = dict(
            [(k, c.get(k)) for k in JUDGMENT],
            rule_id=c.get("rule_id"), tool=tool, tool_version=versions.get(tool.casefold(), ""),
            external=c.get("external", False), decided_at=now(),
            project=scope.get("project", ""), standard=scope.get("standard", ""),
            # 束ね方の規則を変えたときに、判定を引き直せるように残す。
            example={"message": rep.get("message", ""), "code": rep.get("code", "")})
        saved["保存"] += 1

    save_json(db_path, {"version": 1, "fingerprint_version": FINGERPRINT_VERSION, "updated_at": now(),
                        "decisions": decisions})
    print("判定DB: %s" % db_path)
    print("保存: %d 件 / 変更なし: %d 件 / 取り消し: %d 件 / 登録総数: %d 件"
          % (saved["保存"], saved["そのまま"], saved["取り消し"], len(decisions)))
    print("除外: deferred %d 件（判断していないため）/ individual %d 件（メンバーごとの判定のため）"
          % (saved["deferred"], saved["individual"]))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="指摘のクラスタリングと判定DBの再適用・保存")
    ap.add_argument("--scope", required=True, metavar="JSON", help="work/triage-scope.json")
    ap.add_argument("--findings", metavar="JSON", help="work/findings.json（クラスタリング時）")
    ap.add_argument("--clusters", metavar="JSON", help="work/clusters.json（保存時）")
    ap.add_argument("-o", "--out", metavar="JSON", default="work/clusters.json",
                    help="出力先（既定: work/clusters.json）")
    ap.add_argument("--save-decisions", action="store_true",
                    help="判定結果を判定DBに保存する（--clusters と併用）")
    args = ap.parse_args(argv)

    scope = load_json(args.scope)
    unfilled = [k for k, v in scope.items() if k[0] != "_" and re.search(r"<[^<>]+>", json.dumps(v, ensure_ascii=False))]
    if unfilled:
        die(1, "triage-scope.json に雛形の <…> が残っている: %s" % ", ".join(unfilled))
    if args.save_decisions:
        if not args.clusters:
            ap.error("--save-decisions には --clusters が要る")
        return save_decisions(args.clusters, scope)
    if not args.findings:
        ap.error("--findings か --save-decisions のどちらかを指定すること")
    return build(args.findings, scope, args.out)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
