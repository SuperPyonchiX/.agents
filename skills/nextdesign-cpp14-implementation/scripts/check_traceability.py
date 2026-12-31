#!/usr/bin/env python3
"""設計 ⇔ ヘッダ宣言を突き合わせ、実装漏れ・設計に無い関数・レビューの未クローズを列挙する。

使い方:
    python scripts/check_traceability.py --index work/design-index.json \\
        --sources include/ [--review-log work/review-log.md]

終了コード:
    0  欠落なし
    1  欠落あり
    2  引数誤り

design-index.json の各関数を、同じ名前のクラスの中の宣言と、関数名・引数の型の並び・戻り値の型で突き合わせる。
名前空間（std:: など）と、値渡しの引数・戻り値に付いた const の違いは無視する。

    ERROR  クラスか宣言が無い / 引数・戻り値の型が違う / 設計では const・純粋仮想なのに宣言が違う
           設計に無い public 関数がある / open_questions が残っている / 型が unknown のまま
    WARN   設計に無い private・protected 関数と override / 引数名の違い / 設計に無いクラスとクラスの外の関数（一覧だけ）

コンストラクタ・デストラクタ・演算子は、設計に書かれているときだけ突き合わせる。設計のどれかのクラスにある関数の
override は、設計に無い関数として数えない。

--review-log を渡すと、レビュー記録に open・pending が残っていないか、fixed・accepted・rejected に
対応か理由が書かれているかも見る。P3 のゲートで使う。依存は標準ライブラリのみ。
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True  # スキルのフォルダに __pycache__ を作らない

from cpp_header import HEADER_SUFFIXES, read_header

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# レビュー記録の列名の候補（表記揺れを吸収する）
COL_ID = {"id", "指摘id", "no", "no."}
COL_STATUS = {"状態", "ステータス", "status"}
COL_REASON = {"対応/理由", "対応・理由", "対応", "理由", "reason"}
OPEN_STATUSES = {"open", "未対応", "対応中", "pending", "逸脱承認待ち"}
CLOSED_STATUSES = {"fixed", "修正済", "accepted", "承認済", "rejected", "不採用"}

# --- 台帳の表の読み方（cpp14-code-review・cpp14-defect-analysis・cpp14-unit-test と同じコード） ---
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


class Report:
    def __init__(self):
        self.errors = []
        self.warns = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))

    def dump(self):
        for where, msg in self.errors:
            print(f"ERROR  {where}: {msg}")
        for where, msg in self.warns:
            print(f"WARN   {where}: {msg}")
        print()
        print(f"ERROR {len(self.errors)} 件 / WARN {len(self.warns)} 件")
        if self.errors:
            print("不合格。欠落を該当フェーズに戻って埋めること。")
        else:
            print("合格。設計とヘッダ宣言の対応に欠落はない。")
        return 1 if self.errors else 0


def same_type(text):
    """比べるための型の字面。名前空間・空白・値渡しの const の違いを消す。"""
    t = re.sub(r"\b(?:[A-Za-z_]\w*\s*::\s*)+", "", text)
    t = re.sub(r"\s*([*&<>,\[\]()])\s*", r"\1", " ".join(t.split()))
    t = re.sub(r"^([\w<>,]+(?: [\w<>,]+)*?) const(?=[*&])", r"const \1", t)  # T const& と const T&
    t = re.sub(r"(?<=\*)const$", "", t)
    return t if re.search(r"[*&\[]", t) else re.sub(r"^const | const$", "", t)


def signature(name, types):
    return f"{name}({', '.join(types)})"


def load_index(path, rep):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print(f"ERROR  {path}: 読み込めない ({e})")
        return None
    classes = data.get("classes") if isinstance(data, dict) else None
    if not isinstance(classes, list) or not any(c.get("functions") for c in classes):
        rep.error(str(path), "classes[].functions が空。P0 の取り込みをやり直すこと")
        classes = []
    else:
        for question in data.get("open_questions") or []:
            rep.error("open_questions", f"未解決のまま: {question.get('where', '?')} {question.get('question', '')}"
                                        "（P0 に戻って確かめ、解消したら項目を消す）")
    return classes


def find_class(design, headers):
    """設計のクラスに当たるヘッダのクラス名を返す。同じ名前が複数あれば、名前空間の近いものを選ぶ。"""
    name, namespace = design.get("name", ""), design.get("namespace", "")
    found = [c for c in headers if c.name == name or c.name.endswith("::" + name)
             or "::".join(filter(None, (c.namespace, c.name))) == name]
    exact = [c for c in found if namespace and (c.namespace == namespace or c.namespace.endswith("::" + namespace))]
    return (exact or found or [None])[0]


def match_function(fn, candidates, where, rep):
    """設計の関数1つに当たる宣言を candidates から選んで返す。違いは rep に足す。"""
    name, params = fn.get("name", ""), fn.get("parameters") or []
    types = [p.get("type", "") for p in params]
    unknown = [t for t in (*types, fn.get("return_type", "")) if t == "unknown"]
    if unknown:
        rep.error(where, "設計の型が unknown のまま（P0 に戻って確かめる）")
        return next((c for c in candidates if c.name == name), None)
    named = [c for c in candidates if c.name == name]
    if not named:
        rep.error(where, "設計にあるがヘッダに宣言が見つからない（P1 に戻る）")
        return None
    wanted = [same_type(t) for t in types]
    same = [c for c in named if [same_type(t) for t, _ in c.params] == wanted]
    if not same:
        rep.error(where, f"引数が設計と違う。設計 {signature(name, types)} / ヘッダ "
                         + "・".join(signature(name, [t for t, _ in c.params]) for c in named)
                         + "（宣言を直すか、P0 に戻って合意してから設計側を直す）")
        return named[0] if len(named) == 1 else None
    # const の有無だけが違うオーバーロードは、設計の is_const に合うほうを選ぶ
    chosen = next((c for c in same if c.tail.startswith("const") == bool(fn.get("is_const"))), same[0])
    if chosen.kind in ("member", "free") and same_type(chosen.returns) != same_type(fn.get("return_type", "")):
        rep.error(where, f"戻り値の型が設計と違う。設計 {fn.get('return_type')} / ヘッダ {chosen.returns}")
    if fn.get("is_const") and not chosen.tail.startswith("const"):
        rep.error(where, "設計では const だが、宣言に const が無い")
    if fn.get("is_pure_virtual") and not re.search(r"=\s*0\s*$", chosen.tail):
        rep.error(where, "設計では純粋仮想だが、宣言に = 0 が無い")
    for param, (_, actual) in zip(params, chosen.params):
        if actual and param.get("name") and actual.replace("_", "").lower() != param["name"].replace("_", "").lower():
            rep.warn(where, f"引数名が設計と違う。設計 {param['name']} / ヘッダ {actual}")
    return chosen


def check_declarations(classes, functions, headers, rep):
    """設計の関数と宣言を両方向に突き合わせ、設計の関数の並びを返す。"""
    designed, matched_classes, seen = [], set(), Counter()
    known = {(fn.get("name"), tuple(same_type(p.get("type", "")) for p in fn.get("parameters") or []))
             for design in classes for fn in design.get("functions") or []}
    for design in classes:
        found = find_class(design, headers)
        if found is None:
            rep.error(design.get("name") or "（名前の無いクラス）", "設計にあるがヘッダにクラスの定義が見つからない（P1 に戻る）")
            designed += design.get("functions") or []
            continue
        matched_classes.add((found.name, found.namespace))
        rest = [f for f in functions if (f.cls, f.namespace) == (found.name, found.namespace)]
        for fn in design.get("functions") or []:
            where = fn.get("id") or f"{design.get('name')}::{fn.get('name', '?')}"
            designed.append(fn)
            seen[where] += 1
            if not fn.get("name"):
                rep.error(where, "設計側の name が空（P0 に戻る）")
                continue
            chosen = match_function(fn, rest, where, rep)
            if chosen is not None:
                rest.remove(chosen)
        for extra in rest:
            overrides = re.search(r"\b(?:override|final)\b", extra.tail)
            if (extra.kind != "member" or extra.name.startswith("operator")
                    or (overrides and (extra.name, tuple(same_type(t) for t, _ in extra.params)) in known)):
                continue
            report = rep.error if extra.access == "public" and not overrides else rep.warn
            report(f"{extra.cls}::{extra.name}",
                   f"設計に無い {extra.access} 関数がヘッダにある。消すか、P0 に戻って設計に足す合意を得ること")
    for where, count in seen.items():
        if count > 1:
            rep.error(where, f"設計の id が {count} 個ある。オーバーロードは引数の型を付けて分けること")
    others = sorted({c.name for c in headers if (c.name, c.namespace) not in matched_classes}
                    | {f"{f.name}()" for f in functions if f.kind == "free"})
    if others and matched_classes:
        rep.warn("設計に無い宣言", f"{len(others)} 件: {', '.join(others[:20])}{' ほか' if len(others) > 20 else ''}"
                                   "（今回足したものなら P0 に戻って合意を得ること）")
    return designed


def find_col(header, names):
    return next((i for i, c in enumerate(header) if c.lower() in names), None)


def check_review_log(path, rep):
    """レビュー記録に未クローズの指摘と、理由の無いクローズが残っていないかを検査する。

    ID 列と状態列の両方を持つ表だけを見る。集計表や逸脱承認一覧は自然に除外される。
    """
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as e:
        print(f"ERROR  {path}: 読み込めない ({e})")
        return None

    counts = {"open": 0, "closed": 0}
    seen_table = False
    seen_ids = set()
    for header_line, header, rows in read_tables(lines):
        id_col, status_col, reason_col = (find_col(header, names) for names in (COL_ID, COL_STATUS, COL_REASON))
        if id_col is None or status_col is None:
            continue
        seen_table = True
        if reason_col is None:
            rep.error(f"{path}:{header_line}", "必須の対応/理由列がない")
            continue
        for n, cells in rows:
            where = f"{path}:{n}"
            rid = cells[id_col].strip("*`") if len(cells) > id_col else ""
            if "<" in rid:  # 雛形の見本の行
                continue
            if len(cells) != len(header):
                rep.error(where, f"列数が見出しと一致しない（{len(header)} 列のところ {len(cells)} 列。"
                                 "セルの中の | は \\| と書く）")
                continue
            if not rid:
                rep.error(where, "指摘 ID が空")
                continue
            if rid in seen_ids:
                rep.error(where, f"指摘IDが重複している: {rid}")
            seen_ids.add(rid)
            status = cells[status_col].strip("*`").lower()
            if status in OPEN_STATUSES:
                counts["open"] += 1
                rep.error(where, f"レビュー指摘 {rid} が {cells[status_col]} のまま残っている"
                                 "（修正するか、ユーザーの了承を得て accepted にすること）")
            elif status in CLOSED_STATUSES:
                counts["closed"] += 1
                if cells[reason_col].strip().lower() in EMPTY:
                    rep.error(where, f"レビュー指摘 {rid} は {cells[status_col]} だが、対応/理由が空")
            else:
                rep.error(where, f"レビュー指摘 {rid} の状態が不正: {status!r}")

    if not seen_table:
        rep.error(path, "ID 列と状態列を持つ指摘一覧が読めない。テンプレートの表形式を確認すること")
    elif not seen_ids:
        rep.error(path, "指摘一覧に実データがない。指摘なしの場合も所見を1行記録すること")
    return counts


def main(argv):
    ap = argparse.ArgumentParser(add_help=True, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", required=True, help="work/design-index.json")
    ap.add_argument("--sources", required=True, help="ヘッダのディレクトリ")
    ap.add_argument("--review-log", default=None, help="work/review-log.md（省略可）")
    try:
        args = ap.parse_args(argv[1:])
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code

    rep = Report()
    classes = load_index(args.index, rep)
    if classes is None:
        return 1

    source = Path(args.sources)
    if not source.is_dir():
        print(f"ERROR  {args.sources}: ディレクトリが存在しない")
        return 1
    functions, headers, n_files = [], [], 0
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in HEADER_SUFFIXES:
            continue
        n_files += 1
        try:
            found, defined, unread = read_header(path)
        except (OSError, ValueError) as e:
            rep.error(str(path), f"読み込めない（{e}）")
            continue
        functions += found
        headers += defined
        for line, declaration in unread:
            rep.warn(f"{path}:{line}", f"読めない宣言。設計との一致を目視で確かめること: {declaration}")
    if not n_files:
        print(f"ERROR  {args.sources}: ヘッダファイルが1つも見つからない")
        return 1

    designed = check_declarations(classes, functions, headers, rep)

    # レビュー指摘のクローズ状況
    review_counts = None
    if args.review_log:
        review_counts = check_review_log(args.review_log, rep)
        if review_counts is None:
            return 1

    n_public = sum(1 for f in designed if f.get("visibility", "public") == "public")
    summary = (f"突合: 設計 クラス {len(classes)} 件・関数 {len(designed)} 件（public {n_public} 件）"
               f" / ヘッダ {n_files} 件")
    if review_counts is not None:
        summary += (
            f" / レビュー指摘 {review_counts['open'] + review_counts['closed']} 件"
            f"（open {review_counts['open']}）"
        )
    print(summary)
    print()
    return rep.dump()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
