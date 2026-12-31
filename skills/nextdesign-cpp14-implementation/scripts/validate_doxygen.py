#!/usr/bin/env python3
"""ヘッダの関数宣言と Doxygen コメントの整合を機械的に検査する。

使い方:
    python scripts/validate_doxygen.py <ヘッダファイル or ディレクトリ> [...] [--quiet]

終了コード:
    0  合格（ERROR 0 件。WARN と SKIP だけなら 0）
    1  ERROR あり（関数が1つも読めないときも含む）
    2  引数誤り

対象は、クラスの中と外の全関数（テンプレート・演算子・コンストラクタを含む。= delete と = default は除く）。
P1 のゲートで使う。ERROR にするのは次の6つ。

  - Doxygen コメント（/** */・/*! */・続けて書いた /// と //!）か、@brief の中身が無い
  - 引数と @param が1対1で対応していない（不足・余り・重複・説明が空・引数に名前が無い）
  - 戻り値型が void 以外なのに @return も @retval も無い、または中身が空
  - @retval に、その値が返る成立条件が書かれていない。bool なのに true と false の片方しか無い
  - @sideeffect が無い、または中身が空（副作用なしの場合も「なし」と書く）
  - 雛形の記入欄（<…>）が残っている

WARN にするのは、@param の方向指定なし、public 関数の @pre なし、void なのに @return・@retval がある、の3つ。

@sideeffect は標準の Doxygen タグではない独自タグ。ドキュメント生成するなら
Doxyfile に ALIASES += sideeffect="\\par 副作用:^^" を定義する。

書いてあることが正しいか（条件の抜け、設計との一致）は見ない。references/review-gates.md で確かめる。
関数ポインタを返す宣言と、読めない形のクラスは SKIP として出るので、目視で確かめること
（--quiet で出さない）。

依存は標準ライブラリのみ。
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True  # スキルのフォルダに __pycache__ を作らない

from cpp_header import HEADER_SUFFIXES, read_doxygen, read_header

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 雛形の記入欄。std::vector<uint8_t> のような型名と区別するため、日本語を含むものだけを見る
UNFILLED = re.compile(r"<[^<>\n]*[ぁ-んァ-ヶ一-龠][^<>\n]*>")


class Report:
    def __init__(self):
        self.errors = []
        self.warns = []
        self.skips = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))

    def skip(self, where, msg):
        self.skips.append((where, msg))

    def dump(self, quiet):
        for where, msg in self.errors:
            print(f"ERROR  {where}: {msg}")
        for where, msg in self.warns:
            print(f"WARN   {where}: {msg}")
        if not quiet:
            for where, msg in self.skips:
                print(f"SKIP   {where}: {msg}")
        print()
        print(f"ERROR {len(self.errors)} 件 / WARN {len(self.warns)} 件 / SKIP {len(self.skips)} 件")
        if self.errors:
            print("不合格。ERROR を解消するまで P2 に進まないこと。")
        else:
            print("合格。書いてある条件の正しさは references/review-gates.md で確かめること。")
        return 1 if self.errors else 0


def check_function(where, fn, rep):
    label = f"{fn.cls + '::' if fn.cls else ''}{fn.name}()"
    if fn.doc is None:
        rep.error(where, f"{label} に Doxygen コメントがない")
        return
    params, retvals, fields = read_doxygen(fn.doc)

    if not fields.get("brief"):
        rep.error(where, f"{label} の @brief が{'空' if 'brief' in fields else 'ない'}")
    if not fields.get("sideeffect"):
        rep.error(where, f"{label} の @sideeffect が{'空' if 'sideeffect' in fields else 'ない'}（副作用なしの場合も「なし」と書く）")
    if fn.access == "public" and fn.kind == "member" and not fields.get("pre"):
        rep.warn(where, f"{label} に @pre がない（事前条件が無い場合も「なし」と書く）")

    documented = Counter(p["name"] for p in params)
    declared = [name for _, name in fn.params]
    for number, (type_, name) in enumerate(fn.params, 1):
        if not name:
            rep.error(where, f"{label} の {number} 番目の引数（{type_}）に名前がない。名前を付けて @param を書くこと")
        elif not documented[name]:
            rep.error(where, f"{label} の引数 {name} に対応する @param がない")
    for name, count in documented.items():
        if name not in declared:
            rep.error(where, f"{label} の @param {name} は宣言に存在しない引数")
        elif count > 1:
            rep.error(where, f"{label} の @param {name} が {count} 個ある")
    for param in params:
        if not param["text"]:
            rep.error(where, f"{label} の @param {param['name']} の説明が空")
        if not param["dir"]:
            rep.warn(where, f"{label} の @param {param['name']} に方向指定（[in] / [out] / [in,out]）がない")

    if fn.kind in ("member", "free"):
        check_return(where, label, fn.returns, retvals, fields, rep)
    for unfilled in sorted(set(UNFILLED.findall(fn.doc))):
        rep.error(where, f"{label} の Doxygen に雛形の記入欄が残っている: {unfilled}")


def check_return(where, label, returns, retvals, fields, rep):
    if returns == "void":
        if retvals or "return" in fields:
            rep.warn(where, f"{label} は void なのに @return / @retval がある")
        return
    if not retvals and not fields.get("return"):
        rep.error(where, f"{label} は戻り値型 {returns} だが @return / @retval が{'空' if 'return' in fields else 'ない'}")
    for entry in retvals:
        if not entry["condition"]:
            rep.error(where, f"{label} の @retval {entry['value'] or '（値なし）'} に、その値が返る成立条件がない")
    values = {entry["value"].strip(":：,、").lower() for entry in retvals}
    if returns == "bool" and values and not {"true", "false"} <= values:
        missing = " と ".join(sorted({"true", "false"} - values, reverse=True))
        rep.error(where, f"{label} は bool だが @retval {missing} がない（返らない値なら、その理由を書く）")


def gather(paths, rep):
    files = []
    for path in map(Path, paths):
        if path.is_dir():
            files += [f for f in sorted(path.rglob("*")) if f.is_file() and f.suffix.lower() in HEADER_SUFFIXES]
        elif path.is_file():
            files.append(path)
        else:
            rep.error(str(path), "ファイルもディレクトリも存在しない")
    return files


def main(argv):
    ap = argparse.ArgumentParser(add_help=True, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="ヘッダファイル、またはヘッダを含むディレクトリ")
    ap.add_argument("--quiet", action="store_true", help="SKIP を表示しない")
    try:
        args = ap.parse_args(argv[1:])
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code

    rep = Report()
    files = gather(args.paths, rep)
    if not files and not rep.errors:
        print("ERROR  検査対象のヘッダが1つも見つからない")
        return 1

    checked = 0
    for path in files:
        try:
            functions, _, unread = read_header(path)
        except (OSError, ValueError) as e:
            rep.error(str(path), f"読み込めない（{e}）")
            continue
        for fn in functions:
            if not re.search(r"=\s*(?:delete|default)\s*$", fn.tail):
                checked += 1
                check_function(f"{path}:{fn.line}", fn, rep)
        for line, declaration in unread:
            rep.skip(f"{path}:{line}", f"読めない宣言。目視で確かめること: {declaration}")
    if files and not checked:
        rep.error("全体", "関数を1つも読めなかった。ヘッダの指定と書き方を確かめること")
    print(f"検査対象: {len(files)} ファイル / 関数 {checked} 件")
    print()
    return rep.dump(args.quiet)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
