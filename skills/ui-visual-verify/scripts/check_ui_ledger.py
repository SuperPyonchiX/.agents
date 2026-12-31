#!/usr/bin/env python3
"""UI 指摘台帳の完了判定。

使い方:
    python check_ui_ledger.py <ui-ledger.md>

終了コード:
    0  合格（open / fixed が無く、closed は対象・前後の計測・変更・前後の画像があり、deferred は理由あり）
    1  ERROR あり（内容を標準出力に列挙）
    2  引数の指定ミス、またはファイルが読めない

依存: 標準ライブラリのみ。
"""
import os
import re
import sys

STATES = {"open", "fixed", "closed", "deferred"}
# 台帳の列順（assets/templates/ui-ledger.md と一致させる）
COL_ID, COL_ISSUE, COL_TARGET, COL_BEFORE_M, COL_CHANGE, COL_AFTER_M, COL_BEFORE, COL_AFTER, COL_ROUND, COL_STATE, COL_NOTE = range(11)

ID_RE = re.compile(r"UI-\d{3}")
SEP_RE = re.compile(r":?-{2,}:?")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
EMPTY = {"", "-", "—", "ー", "－", "なし", "無し"}


def split_row(line):
    """表の1行をセルに分ける。\\| はセルの中の文字として扱う。"""
    s = line.strip()[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip() for c in CELL_SPLIT_RE.split(s)]


def is_sep(line):
    s = line.strip()
    if not s.startswith("|"):
        return False
    cells = split_row(s)
    return any(cells) and all(SEP_RE.fullmatch(c) for c in cells if c)


def parse_rows(lines):
    """指摘の表の行をすべて返す。

    空行で途切れた先の行も、ID の形が違う行も返す（読み飛ばすと、残っている指摘を見落として
    合格になる）。ID の形は main で検査する。見出しの無い行だけの入力も指摘の行として読む。
    """
    rows, mine = [], True
    for n, line in enumerate(lines, 1):
        if not line.strip().startswith("|") or is_sep(line):
            continue
        cells = split_row(line)
        if n < len(lines) and is_sep(lines[n]):  # 次の行が区切り行なら見出し
            mine = cells[0].upper() == "ID"      # 撮影条件の表は読まない
            continue
        if mine and any(cells):
            rows.append((n, cells))
    return rows


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    path = argv[1]
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.readlines()
    except (OSError, UnicodeError) as e:
        print(f"ERROR: 台帳を読めない: {e}")
        return 2

    base = os.path.dirname(os.path.abspath(path))
    rows = parse_rows(lines)
    errors = []
    counts = {s: 0 for s in STATES}
    seen_ids = set()

    if not rows:
        errors.append("台帳に UI-xxx の行が1件も無い")

    for n, c in rows:
        if len(c) != 11:
            errors.append(f"L{n} {c[COL_ID]}: 列数が不正（11列必要、実際は{len(c)}列）")
            continue
        if not ID_RE.fullmatch(c[COL_ID]):
            errors.append(f"L{n}: ID '{c[COL_ID]}' は UI-<連番3桁> の形にする")
        if c[COL_ID] in seen_ids:
            errors.append(f"L{n}: IDが重複: {c[COL_ID]}")
        seen_ids.add(c[COL_ID])
        state = c[COL_STATE]
        if state not in STATES:
            errors.append(f"L{n} {c[COL_ID]}: 状態 '{state}' は不正（{'/'.join(sorted(STATES))}）")
            continue
        counts[state] += 1
        if state in ("open", "fixed"):
            errors.append(f"L{n} {c[COL_ID]}: {state} が残っている")
        if state == "closed":
            for col, label in ((COL_TARGET, "対象"), (COL_BEFORE_M, "修正前の計測"),
                               (COL_CHANGE, "変更"), (COL_AFTER_M, "修正後の計測"),
                               (COL_BEFORE, "before 画像のパス"), (COL_AFTER, "after 画像のパス")):
                if c[col] in EMPTY:
                    errors.append(f"L{n} {c[COL_ID]}: closed だが{label}が空")
            after = c[COL_AFTER]
            if after not in EMPTY and not os.path.exists(os.path.join(base, after)) and not os.path.exists(after):
                errors.append(f"L{n} {c[COL_ID]}: after 画像が見つからない: {after}")
        if state == "deferred" and c[COL_NOTE] in EMPTY:
            errors.append(f"L{n} {c[COL_ID]}: deferred だが備考（理由）が空")

    print("集計: " + ", ".join(f"{s}={counts[s]}" for s in ("open", "fixed", "closed", "deferred")))
    for e in errors:
        print("ERROR: " + e)
    if errors:
        return 1
    print("合格: 未クローズ残なし")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
