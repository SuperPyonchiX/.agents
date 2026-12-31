"""Markdown を Notion API のブロック JSON 配列に変換する。

使い方:
    python md2blocks.py [--file INPUT.md] [--out OUTPUT.json]
    --file を省略すると標準入力から読む。--out を省略すると標準出力へ書く。

対応する記法:
    #/##/### 見出し（#### 以下は Notion に無いので heading_3 にする）、> 引用、--- 区切り線、-/* 箇条書き、1. 番号リスト、
    ``` か ~~~ のコードフェンス（言語指定つき）、| 表 |、**太字**、`インラインコード`、[文字](https://…) のリンク。
    リスト項目より2字以上字下げした箇条書き・番号・引用・コード・説明文は、その項目の子にする（子は1段まで。表は最上位に出る）。
    それ以外の連続行は1つの段落にまとめる。画像と - [ ] のチェックボックスには対応しない（文字のまま残る）。

制約の吸収:
    rich_text の1要素は2000字未満に自動分割する。
    全体が **…** の行の内側にある ** は落とす（**a **b** c** の分割崩れを防ぐ）。
    表は2行目が区切り行（|---|）なら1行目を列見出しにする。列数は最も多い行に揃え、足りないセルは空で埋める。
    表の行が100を超えると API が受け付けないため、その場合は終了コード2で止める。

終了コード: 0=成功 / 2=引数・入力の不備
"""
import argparse
import json
import re
import sys

MAX_TEXT = 1990  # rich_text 1要素の上限 2000 に対する安全マージン

# Notion が受け付けるコードブロック言語（主要なもの）。外れたら plain text に落とす
KNOWN_LANGUAGES = {
    "bash", "c", "c#", "c++", "css", "diff", "go", "graphql", "html",
    "java", "javascript", "json", "kotlin", "markdown", "mermaid", "php", "plain text",
    "powershell", "python", "ruby", "rust", "shell", "sql", "swift", "typescript",
    "xml", "yaml",
}
LANGUAGE_ALIASES = {"js": "javascript", "ts": "typescript", "py": "python",
                    "sh": "shell", "ps1": "powershell", "cs": "c#", "csharp": "c#",
                    "cpp": "c++", "text": "plain text", "yml": "yaml", "md": "markdown",
                    "": "plain text"}

# リンクの URL は (…) を1段まで含んでよい（Wikipedia など）。画像 ![…](…) は拾わない
INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|(?<!!)\[[^\]\n]+\]\(https?://(?:[^\s()]|\([^\s()]*\))+\))")
LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://.+)\)")
LIST_RE = re.compile(r"([-*]|\d+[.)])\s+(.*)")
FENCE_RE = re.compile(r"(`{3,}|~{3,})([^`]*)$")
TABLE_SEPARATOR_RE = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")
MAX_TABLE_ROWS = 100  # ブロックの children 1回あたりの上限


class InputError(Exception):
    """入力 Markdown が Notion の制約に収まらない。"""


def chunk(text):
    return [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)] or [""]


def flatten_bold(text):
    """全体が **…** で、内側にも ** がある行は内側を落とす。素朴な分割で ** が本文に残るのを防ぐ。"""
    if not (len(text) > 4 and text.startswith("**") and text.endswith("**")):
        return text
    bolds = [p[2:-2] for p in INLINE_RE.split(text) if p and p.startswith("**") and p.endswith("**")]
    if any(b != b.strip() for b in bolds):
        return "**" + text[2:-2].replace("**", "") + "**"
    return text


def rich_text(text):
    """インライン記法を解釈して rich_text 配列を作る。"""
    text = flatten_bold(text)
    out = []
    for part in INLINE_RE.split(text):
        if not part:
            continue
        annotations = None
        link = LINK_RE.fullmatch(part)
        if link:
            content = link.group(1)
        elif part.startswith("**") and part.endswith("**") and len(part) > 4:
            content, annotations = part[2:-2], {"bold": True}
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            content, annotations = part[1:-1], {"code": True}
        else:
            content = part
        for piece in chunk(content):
            item = {"type": "text", "text": {"content": piece}}
            if annotations:
                item["annotations"] = dict(annotations)
            if link:
                item["text"]["link"] = {"url": link.group(2)}
            out.append(item)
    return out


def plain_rich_text(text):
    """インライン解釈をしない rich_text 配列（コードブロック用）。"""
    return [{"type": "text", "text": {"content": piece}} for piece in chunk(text)]


def make_block(block_type, text):
    return {"object": "block", "type": block_type, block_type: {"rich_text": rich_text(text)}}


def split_table_row(line):
    """| a | b | を ["a", "b"] に分ける。\\| はセル内の | として扱う。"""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", body)]


def make_table(rows):
    """Markdown 表の行（文字列）から table ブロックを作る。"""
    has_header = len(rows) >= 2 and TABLE_SEPARATOR_RE.match(rows[1].strip()) is not None
    cells = [split_table_row(r) for i, r in enumerate(rows) if not (has_header and i == 1)]
    if not has_header and len(rows) == 1 and TABLE_SEPARATOR_RE.match(rows[0].strip()):
        raise InputError("表の中身がありません: {}".format(rows[0].strip()))
    if len(cells) > MAX_TABLE_ROWS:
        raise InputError("表の行数が {} あり、上限 {} を超えています: {}".format(
            len(cells), MAX_TABLE_ROWS, rows[0].strip()))
    width = max(len(c) for c in cells)
    children = [{"object": "block", "type": "table_row", "table_row": {
        "cells": [rich_text(c) for c in row + [""] * (width - len(row))]}} for row in cells]
    return {"object": "block", "type": "table", "table": {
        "table_width": width, "has_column_header": has_header,
        "has_row_header": False, "children": children}}


def convert(lines):
    blocks = []
    text, table = [], []  # 連続する平文行と表の行のバッファ
    owner = None    # text を入れる先のリスト項目（None なら最上位）
    code = None     # コードフェンスの中なら [言語, 行, 閉じる印, 字下げ, 入れる先]
    parent = None   # 直前の最上位のリスト項目と、その字下げ。これより2字以上下げた行はこの子にする
    base = 0

    def put(block, item=None):
        (blocks if item is None else item[item["type"]].setdefault("children", [])).append(block)

    def put_code():
        put({"object": "block", "type": "code", "code": {
            "rich_text": plain_rich_text("\n".join(code[1])), "language": code[0]}}, code[4])

    def flush():
        if text:
            put(make_block("paragraph", "\n".join(text)), owner)
            text.clear()
        if table:
            put(make_table(table))
            table.clear()

    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()

        if code is not None:
            if stripped.startswith(code[2]) and not stripped.strip(code[2][0]):
                put_code()
                code = None
            else:
                code[1].append(line[min(code[3], len(line) - len(line.lstrip(" "))):])
            continue
        if not stripped:
            flush()
            continue

        indent = len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())
        item = LIST_RE.match(stripped)
        inside = parent if parent is not None and indent >= base + 2 else None
        if inside is None and not item:
            parent = None  # 字下げの無い本文や見出しが来たら、リストはそこで終わり

        if stripped.startswith("|"):
            if text:  # 段落の直後に表が始まったら段落を先に閉じる
                flush()
            table.append(stripped)
            continue
        fence = FENCE_RE.match(stripped)
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        if table or fence or heading or item or stripped[0] == ">" or stripped in ("---", "***") or inside is not owner:
            flush()
        if fence:
            lang = (fence.group(2).split() or [""])[0].lower()
            lang = LANGUAGE_ALIASES.get(lang, lang)
            code = [lang if lang in KNOWN_LANGUAGES else "plain text", [], fence.group(1), indent, inside]
        elif stripped in ("---", "***"):
            put({"object": "block", "type": "divider", "divider": {}})
        elif heading:
            level = min(len(heading.group(1)), 3)  # Notion の見出しは3段まで
            put(make_block("heading_{}".format(level), heading.group(2).rstrip()))
        elif stripped == ">":  # 引用の中の空行
            pass
        elif stripped.startswith("> "):
            put(make_block("quote", stripped[2:]), inside)
        elif item:
            block = make_block("bulleted_list_item" if item.group(1) in "-*" else "numbered_list_item", item.group(2))
            put(block, inside)
            if inside is None:
                parent, base = block, indent
        else:
            owner = inside
            text.append(stripped)

    if code is not None:  # 閉じられていないフェンスもコードとして出す
        put_code()
    flush()
    return blocks


def main():
    parser = argparse.ArgumentParser(description="Markdown → Notion blocks JSON")
    parser.add_argument("--file", help="入力 Markdown ファイル。省略時は標準入力")
    parser.add_argument("--out", help="出力 JSON ファイル。省略時は標準出力")
    args = parser.parse_args()
    for stream in (sys.stdin, sys.stdout):  # Windows の既定は cp932 で、日本語が化けたまま通る
        stream.reconfigure(encoding="utf-8")

    try:
        if args.file:
            with open(args.file, encoding="utf-8-sig") as f:
                lines = f.readlines()
        else:
            lines = sys.stdin.readlines()
    except (OSError, UnicodeDecodeError) as e:
        print("入力を読めません（UTF-8 で保存する）: {}".format(e), file=sys.stderr)
        sys.exit(2)

    try:
        blocks = convert(lines)
    except InputError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    text = json.dumps(blocks, ensure_ascii=False, indent=1)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            print("書き出せません: {}".format(e), file=sys.stderr)
            sys.exit(2)
    else:
        print(text)


if __name__ == "__main__":
    main()
