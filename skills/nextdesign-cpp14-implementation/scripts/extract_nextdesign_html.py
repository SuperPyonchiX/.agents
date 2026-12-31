#!/usr/bin/env python3
"""Next Design の HTML エクスポートを、構造を保った中間 JSON に落とす。

使い方:
    python scripts/extract_nextdesign_html.py <html> -o <出力json> [--encoding <文字コード>]

終了コード:
    0  成功
    1  読み込みまたはパース失敗
    2  引数誤り

意味づけ（どの表が「操作」でどの列が「戻り値型」か）は**このスクリプトの担当ではない**。
Next Design のエクスポートは章立ても列名も固定ではないため、決め打ちのパースは
必ず壊れる。ここでは見出し階層・表・文章・図の文字を機械的に取り出すだけにして、
意味づけはエージェント側（references/design-input.md）に任せる。

出力の形:

    {
      "source": "design.html",
      "title": "詳細設計書",
      "sections": [
        {
          "level": 2,
          "heading": "MotorController",
          "path": ["詳細設計書", "制御", "MotorController"],
          "paragraphs": ["...", "- 範囲外のとき", "  - false を返す"],
          "tables": [{"caption": "操作", "headers": [...], "rows": [[...]]}],
          "images": [{"alt": "クラス図", "src": "img/class01.png"},
                     {"alt": "起動", "src": "", "texts": ["App", "Initialize()"]}]
        }
      ]
    }

見出し・表・図のどれにも入らない文字は、タグの種類を問わず全部 paragraphs に残す。箇条書きは
入れ子の深さを字下げで表す。表の結合セルは、同じ値をそれぞれのマスに入れて展開する。セルの中の
改行と段落の切れ目は \\n、入れ子の表の列は " | " で表す。HTML に直接書かれた svg の図は、中の
文字を texts に並べる。<uint8_t> のように HTML のタグではない <…> は、文字として残す。

依存は標準ライブラリのみ。
"""

import argparse
import codecs
import json
import re
import sys
from html.parser import HTMLParser

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
SKIP_CONTENT = {"script", "style", "template"}
# 前後で文章が切れるタグ。ここに無いもの（span・b・a など）は、文の途中とみなしてつなげる
BLOCKS = {"address", "article", "aside", "blockquote", "body", "center", "dd", "details", "dialog", "div", "dl", "dt",
          "fieldset", "figcaption", "figure", "footer", "form", "head", "header", "hr", "html", "legend", "li", "main",
          "menu", "nav", "ol", "p", "pre", "section", "summary", "ul"} | HEADINGS
TABLE_PARTS = {"table", "caption", "colgroup", "col", "thead", "tbody", "tfoot", "tr", "td", "th"}
INLINE = {"a", "abbr", "acronym", "area", "audio", "b", "base", "bdi", "bdo", "big", "br", "button", "canvas", "cite",
          "code", "data", "datalist", "del", "dfn", "em", "embed", "font", "i", "iframe", "img", "input", "ins", "kbd",
          "label", "link", "map", "mark", "meta", "meter", "nobr", "noscript", "object", "optgroup", "option", "output",
          "param", "picture", "progress", "q", "rp", "rt", "ruby", "s", "samp", "select", "small", "source", "span",
          "strike", "strong", "sub", "sup", "svg", "textarea", "time", "title", "track", "tt", "u", "var", "video", "wbr"}
KNOWN = BLOCKS | TABLE_PARTS | INLINE | SKIP_CONTENT
EXTENSION_TAG = re.compile(r"[a-z][\w.]*(?:-[\w.-]+|:[\w.-]+)")  # 独自要素（my-figure）と名前空間つき（o:p）


def is_html_tag(tag, original):
    """HTML のタグか、エスケープされずに書かれた C++ の型（<uint8_t>・<Data>）かを見分ける。"""
    name = original[1:1 + len(tag)]
    return bool(EXTENSION_TAG.fullmatch(tag)) or (tag in KNOWN and (name.islower() or name.isupper()))


def clean(text):
    """行ごとに空白を潰し、空の行を除く。改行は残す。"""
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def span(attrs, name):
    value = (attrs.get(name) or "").strip()
    return max(1, min(int(value), 1000)) if value.isdigit() else 1


class Table:
    """1つの表。結合セルを展開しながら、行ごとに値を並べる。"""

    def __init__(self):
        self.caption, self.rows, self.row = "", [], None
        self.carry = {}  # 列番号 -> [残りの行数, 値, 見出しか]

    def start_row(self):
        self.end_row()
        self.row = []

    def add(self, text, is_header, colspan, rowspan):
        if self.row is None:
            self.row = []
        self.fill()
        for _ in range(colspan):
            if rowspan > 1:
                self.carry[len(self.row)] = [rowspan - 1, text, is_header]
            self.row.append((text, is_header))

    def fill(self):
        """上の行から続く結合セルを、今の位置に入れる。"""
        while len(self.row) in self.carry:
            column = len(self.row)
            rest, text, is_header = self.carry[column]
            if rest > 1:
                self.carry[column][0] = rest - 1
            else:
                del self.carry[column]
            self.row.append((text, is_header))

    def end_row(self):
        if self.row is not None:
            self.fill()
            if self.row:
                self.rows.append(self.row)
        self.row = None

    def result(self):
        self.end_row()
        rows, headers = self.rows, []
        # 全部 th の行を見出しとみなす。th が1つも無い表は、1行目を見出しとみなす。左端だけ th なら見出しの行は無い
        if rows and (all(h for _, h in rows[0]) or not any(h for row in rows for _, h in row)):
            headers, rows = [t for t, _ in rows[0]], rows[1:]
        return {"caption": self.caption, "headers": headers, "rows": [[t for t, _ in row] for row in rows]}


class NextDesignHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.sections = []
        self.section = self.new_section(0, "")
        self.path = []           # (level, heading) の祖先
        self.buf = []            # 今集めている文字
        self.heading = None      # 見出しの中なら、その階層
        self.in_title = False
        self.in_pre = 0
        self.skip = 0
        self.lists = 0           # 箇条書きの深さ
        self.bullet = False      # 次の段落が項目の先頭か
        self.tables = []         # 外側から順の [Table, セルの開始情報 or None, 退避した文字]
        self.svg = None          # 図の中なら {"depth", "alt", "texts", "field"}

    @staticmethod
    def new_section(level, heading):
        return {"level": level, "heading": heading, "path": [], "paragraphs": [], "tables": [], "images": []}

    def flush_section(self):
        s = self.section
        if s["heading"] or s["paragraphs"] or s["tables"] or s["images"]:
            self.sections.append(s)

    def take(self):
        text, self.buf = "".join(self.buf), []
        return text

    def flush_text(self):
        """たまった文字を段落にする。表のセル・見出しの中では、改行として残して続ける。"""
        if self.heading is not None or self.in_cell():
            self.buf.append("\n")
            return
        raw = self.take()
        text = raw.strip("\n").rstrip() if self.in_pre else clean(raw)
        if not text.strip():
            return
        if self.lists:
            text = "  " * (self.lists - 1) + ("- " if self.bullet else "  ") + text
            self.bullet = False
        self.section["paragraphs"].append(text)

    def in_cell(self):
        return bool(self.tables) and self.tables[-1][1] is not None

    # --- 表 ---

    def open_table(self):
        if not self.tables:
            self.flush_text()
        self.tables.append([Table(), None, self.take()])

    def close_cell(self):
        if self.in_cell():
            table, (kind, attrs), _ = self.tables[-1]
            text = clean(self.take())
            if kind == "caption":
                table.caption = text.replace("\n", " ")
            else:
                table.add(text, kind == "th", span(attrs, "colspan"), span(attrs, "rowspan"))
            self.tables[-1][1] = None
        elif self.tables:
            self.stray_text()

    def stray_text(self):
        """表の中でセルの外に置かれた文字。捨てずに段落へ回す。"""
        text = clean(self.take()).replace("\n", " ")
        if text:
            self.section["paragraphs"].append(text)

    def close_table(self):
        self.close_cell()
        table, _, outer = self.tables.pop()
        result = table.result()
        if self.tables:  # 入れ子の表は、外側のセルの文字にする
            rows = [[result["caption"]]] if result["caption"] else []
            rows += [result["headers"], *result["rows"]]
            self.buf = [outer, "\n", "\n".join(" | ".join(c.replace("\n", " ") for c in row) for row in rows if row), "\n"]
        elif result["headers"] or result["rows"] or result["caption"]:
            self.section["tables"].append(result)

    # --- HTMLParser のフック ---

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.skip or tag in SKIP_CONTENT:
            self.skip += tag in SKIP_CONTENT
        elif self.svg is not None:
            self.start_in_svg(tag)
        elif not is_html_tag(tag, self.get_starttag_text()):
            self.buf.append(self.get_starttag_text())
        elif tag == "svg":
            self.svg = {"depth": 1, "alt": attrs.get("aria-label") or "", "texts": [], "field": None}
            self.svg_outer, self.buf = self.buf, []
        elif tag == "title":
            self.in_title, self.title_outer, self.buf = True, self.buf, []
        elif tag == "img":
            self.section["images"].append({"alt": clean(attrs.get("alt") or ""), "src": attrs.get("src") or ""})
        elif tag == "br":
            self.buf.append("\n")
        elif tag == "table":
            self.open_table()
        elif tag in TABLE_PARTS:
            if self.tables:
                self.close_cell()
                if tag == "tr":
                    self.tables[-1][0].start_row()
                elif tag in ("td", "th", "caption"):
                    self.tables[-1][1] = (tag, attrs)
        elif tag in BLOCKS:
            self.flush_text()
            if self.tables:
                return
            if tag in HEADINGS:
                self.flush_section()
                self.section = self.new_section(int(tag[1]), "")
                self.heading = int(tag[1])
            elif tag in ("ul", "ol", "menu"):
                self.lists += 1
            elif tag == "li":
                self.bullet = True
            elif tag == "pre":
                self.in_pre += 1

    def handle_endtag(self, tag):
        if self.skip:
            self.skip -= tag in SKIP_CONTENT
        elif self.svg is not None:
            self.end_in_svg(tag)
        elif tag == "title" and self.in_title:
            self.title = self.title or clean(self.take()).replace("\n", " ")
            self.in_title, self.buf = False, self.title_outer
        elif tag == "table":
            if self.tables:
                self.close_table()
        elif tag in TABLE_PARTS:
            if self.tables:
                self.close_cell()
                if tag == "tr":
                    self.tables[-1][0].end_row()
        elif tag in HEADINGS and self.heading is not None:
            self.close_heading()
        elif tag in BLOCKS:
            self.flush_text()
            if self.tables:
                return
            if tag in ("ul", "ol", "menu"):
                self.lists = max(0, self.lists - 1)
                self.bullet = False
            elif tag == "pre":
                self.in_pre = max(0, self.in_pre - 1)

    def close_heading(self):
        level, self.heading = self.heading, None
        heading = clean(self.take()).replace("\n", " ")
        while self.path and self.path[-1][0] >= level:
            self.path.pop()
        self.path.append((level, heading))
        self.section["heading"] = heading
        self.section["path"] = [h for _, h in self.path]

    def start_in_svg(self, tag):
        self.svg["depth"] += tag == "svg"
        if tag in ("title", "desc", "text", "foreignobject"):
            self.close_svg_text()
            self.svg["field"] = tag
        elif tag in BLOCKS or tag in ("br", "tr", "td"):
            self.buf.append(" ")

    def end_in_svg(self, tag):
        self.svg["depth"] -= tag == "svg"
        if tag in ("title", "desc", "text", "foreignobject"):
            self.close_svg_text()
        if self.svg["depth"] == 0:
            self.close_svg()

    def close_svg_text(self):
        text = clean(self.take()).replace("\n", " ")
        if text and self.svg["field"] in ("title", "desc") and not self.svg["alt"]:
            self.svg["alt"] = text
        elif text:
            self.svg["texts"].append(text)
        self.svg["field"] = None

    def close_svg(self):
        self.close_svg_text()
        if self.svg["alt"] or self.svg["texts"]:
            self.section["images"].append({"alt": self.svg["alt"], "src": "", "texts": self.svg["texts"]})
        self.svg, self.buf = None, self.svg_outer

    def handle_data(self, data):
        if self.skip:
            return
        self.buf.append(data if self.in_pre or self.svg is not None else data.replace("\n", " "))

    def close(self):
        """閉じ忘れたタグがあっても、集めた文字を全部書き出す。"""
        super().close()
        if self.svg is not None:
            self.close_svg()
        while self.tables:
            self.close_table()
        if self.heading is not None:
            self.close_heading()
        self.flush_text()
        self.flush_section()


def read_html(path, encoding):
    with open(path, "rb") as f:
        data = f.read()
    if encoding is None and data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    for name in [encoding] if encoding else ["utf-8-sig", "cp932"]:
        try:
            return data.decode(name).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError as e:
            last = e
    raise ValueError(f"文字コードを判別できない。--encoding で指定すること: {last}")


def main(argv):
    ap = argparse.ArgumentParser(add_help=True, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("html", help="Next Design の HTML エクスポート")
    ap.add_argument("-o", "--output", required=True, help="出力する中間 JSON のパス")
    ap.add_argument("--encoding", default=None, help="入力の文字コード。省略時は utf-8 -> cp932 の順に試す")
    try:
        args = ap.parse_args(argv[1:])
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code

    parser = NextDesignHTMLParser()
    try:
        parser.feed(read_html(args.html, args.encoding))
        parser.close()
    except (OSError, ValueError, LookupError) as e:
        print(f"ERROR  入力を読み込めない: {e}")
        return 1

    result = {"source": args.html, "title": parser.title, "sections": parser.sections}
    try:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"ERROR  出力を書き込めない: {e}")
        return 1

    counts = {key: sum(len(s[key]) for s in parser.sections) for key in ("tables", "paragraphs", "images")}
    print(f"抽出: 見出し {len(parser.sections)} / 表 {counts['tables']} / 段落 {counts['paragraphs']} / 図 {counts['images']}")
    print(f"出力: {args.output}")
    if not counts["tables"]:
        print("WARN   表が1つも取れていない。エクスポートの出力詳細度を確認するか、本文の段落から読み取ること")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
