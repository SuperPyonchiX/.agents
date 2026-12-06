"""ヘッダの Doxygen から単体テスト仕様と観点表の骨組みを生成する。

使い方
    python extract_spec.py <ヘッダまたはディレクトリ ...> -o <spec.json>
        [--skeleton <test-design.md>] [--include-private]

終了コード
    0  必須タグの欠落なし
    1  必須タグの欠落あり（仕様と指定された観点表は出力する）
    2  引数・入出力の誤り、またはヘッダが0件
"""

import argparse
import json
import re
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HEADER_SUFFIXES = {".h", ".hpp"}
IDENTIFIER = r"[A-Za-z_]\w*"
CPP_FRAGMENTS = re.compile(
    r"(?P<directive>^[ \t]*\#[^\r\n]*(?:(?<=\\)\r?\n[^\r\n]*)*)"
    r"|(?P<comment>//(?:\\\r?\n|[^\r\n])*|/\*[\s\S]*?\*/)"
    r'|\b(?:u8|u|U|L)?R"(?P<delimiter>[^\s()\\]{0,16})\([\s\S]*?\)(?P=delimiter)"'
    r'|(?:\b(?:u8|u|U|L))?"(?:\\[\s\S]|[^"\\\r\n])*"'
    r"|(?<!\w)(?:u8|u|U|L)?'(?:\\[\s\S]|[^'\\\r\n])*'",
    re.MULTILINE,
)
TOKEN = re.compile(r"::|&&|->|" + IDENTIFIER + r"|[^\s]")
CLASS = re.compile(r"(?:class|struct)\s+(?:\[\[.*?\]\]\s*)*(" + IDENTIFIER + r")"
                   r"(?:\s+final)?(?:\s*:(?!:)|\s*$)", re.DOTALL)
NAMESPACE = re.compile(r"(?:inline\s+)?namespace(?:\s+(" + IDENTIFIER + r"))?\s*$")
TAG = re.compile(r"^[@\\]([A-Za-z_]+)\b(.*)$")
PARAM = re.compile(r"(?:\[\s*([^\]]+)\]\s*)?(" + IDENTIFIER + r")\b(.*)", re.DOTALL)
LIMIT_WORDS = ("範囲", "以上", "以下", "未満", "超", "最大", "最小")
TYPE_WORDS = set("const volatile signed unsigned short long int char char16_t char32_t wchar_t bool float double void auto".split())
QUALIFIERS = {"const", "volatile", "signed", "unsigned", "class", "struct", "enum", "typename"}
PLACEHOLDER = "〔要記入〕"


class JapaneseParser(argparse.ArgumentParser):
    def __init__(self, usage, description):
        super().__init__(usage=usage, description=description, add_help=False)
        self.add_argument("-h", "--help", action="help", help="使い方を表示する")
        self._positionals.title = "位置引数"
        self._optionals.title = "オプション"

    def format_usage(self):
        return super().format_usage().replace("usage:", "使い方", 1)

    def format_help(self):
        return super().format_help().replace("usage:", "使い方", 1)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "ERROR 引数を確認してください。詳細は --help で表示できます。\n")


def collect_files(paths, suffixes, kind):
    files = {}
    for path in paths:
        if path.is_dir():
            candidates = sorted(path.rglob("*"))
        elif path.is_file() and path.suffix.lower() in suffixes:
            candidates = [path]
        else:
            raise ValueError(f"{kind}またはディレクトリを指定してください（{path}）")
        for candidate in candidates:
            if candidate.suffix.lower() in suffixes and candidate.is_file():
                files.setdefault(candidate.resolve(), candidate)
    return list(files.values())


def error_detail(error):
    if isinstance(error, UnicodeError):
        return "ファイルを指定の文字コードで読み取れません。"
    if isinstance(error, OSError):
        return f"ファイルを読み書きできません（パス: {error.filename}、エラー番号: {error.errno}）。"
    return str(error)


def blank(match):
    return re.sub(r"[^\r\n]", " ", match.group())


def mask_cpp(source):
    """コメント・リテラル・プリプロセッサ指令を同じ長さの空白に置換する。"""
    return CPP_FRAGMENTS.sub(blank, source)


def template_end(code, start, in_default=False):
    stack = [">"]
    closers = {"<": ">", "(": ")", "[": "]", "{": "}"}
    for index in range(start + 1, len(code)):
        char = code[index]
        if char == stack[-1]:
            stack.pop()
            if not stack:
                return index
        elif char in closers and (char != "<" or stack[-1] == ">"):
            stack.append(closers[char])
        elif in_default and len(stack) == 1 and char == "=" and not (
            code[index - 1] in "=!<>" or code[index + 1:index + 2] == "="
        ):
            # 別の仮引数のデフォルト値をまたぐ比較演算子を弾く。
            return None
    return None


def split_top_level(code, delimiter):
    """テンプレート引数、括弧、配列、初期化子の外側で分割する。"""
    parts, stack = [], []
    closers = {"<": ">", "(": ")", "[": "]", "{": "}"}
    start = 0
    in_default = False
    for index, char in enumerate(code):
        if stack and char == stack[-1]:
            stack.pop()
        elif char in closers and (char != "<" or not stack or stack[-1] == ">"):
            if char == "<" and in_default and not stack and template_end(code, index, in_default=True) is None:
                continue
            stack.append(closers[char])
        elif not stack and code.startswith(delimiter, index):
            parts.append(code[start:index].strip())
            start = index + len(delimiter)
            in_default = False
        elif char == "=" and not stack:
            in_default = True
    parts.append(code[start:].strip())
    return parts


def type_without_name(declaration):
    core = split_top_level(declaration, "=")[0]
    pointer = re.search(r"\(\s*(?:\w+::)*[*&]+\s*(?:const\s+|volatile\s+)*(" + IDENTIFIER + r")\s*\)", core)
    if pointer:
        start, end = pointer.span(1)
        core = core[:start] + core[end:]
    else:
        tail = re.search(r"(" + IDENTIFIER + r")\s*((?:\[[^\]]*\]\s*)*)$", core)
        if tail:
            before = core[:tail.start(1)].rstrip()
            preceding_words = re.findall(IDENTIFIER, before)
            if (tail[1] not in TYPE_WORDS and not before.endswith("::")
                    and any(word not in QUALIFIERS for word in preceding_words)):
                core = before + tail[2]
    core = " ".join(core.split())
    core = re.sub(r"\s*(::|&&|[<>,*&\[\]()])\s*", r"\1", core)
    return core


def declaration_prefix(code):
    code = code.lstrip()
    while code.startswith("[[") or re.match(r"template\s*<", code):
        if code.startswith("[["):
            end = code.find("]]")
            if end < 0:
                break
            code = code[end + 2:].lstrip()
        else:
            end = template_end(code, code.index("<"))
            if end is None:
                break
            code = code[end + 1:].lstrip()
    return code


def read_member(code, class_name):
    code = declaration_prefix(code)
    if code.startswith((",", ":")) or re.search(r"=\s*(?:delete|default)\s*$", code):
        return None
    # decltype や operator() の括弧を飛ばし、仮引数リストを見つける。
    parens = angles = start = 0
    for match in re.finditer(r"[<>()]", code):
        char = match.group()
        if char == "(":
            if parens == 0:
                start = match.start()
            parens += 1
        elif char == ")":
            parens -= 1
        elif not parens:
            if char == "<" and not re.search(r"\boperator\s*[<=>]*$", code[:match.start()]):
                angles += 1
            elif char == ">" and angles:
                angles -= 1
        if char != ")" or parens or angles:
            continue
        before = code[:start].strip()
        operator = re.fullmatch(r"(.*)\boperator\s*(.+)", before, re.DOTALL)
        if operator:
            prefix, operation = operator.groups()
            name = "operator" + (" " if operation[0].isalnum() else "") + " ".join(operation.split())
        else:
            named = re.search(r"(~?" + IDENTIFIER + r")$", before)
            if not named or named[1] in {"decltype", "alignas", "operator"}:
                continue
            name = named[1]
            prefix = before[:named.start()]
        if name in {class_name, "~" + class_name} or re.match(
            r"(?:using|typedef|friend|static_assert)\b", before
        ):
            return None
        if len(split_top_level(prefix, "=")) > 1:
            return None
        return_type = re.sub(r"\b(?:virtual|static|inline|explicit|constexpr|extern)\b", "", prefix).strip()
        if not return_type and not operator:
            return None
        tail = code[match.end():].strip()
        if tail and not re.match(r"(?:const\b|volatile\b|noexcept\b|throw\b|final\b|override\b|[=&\[]|->)", tail):
            return None
        parameters = split_top_level(code[start + 1:match.start()], ",")
        types = [type_without_name(param) for param in parameters if param and param != "void"]
        trailing_return = split_top_level(tail, "->")
        if len(trailing_return) > 1:
            return_type = re.sub(r"(?:=\s*0|\boverride\b|\bfinal\b)\s*$", "", trailing_return[1]).strip()
        cv_ref = re.match(r"(?:(?:const|volatile)\b\s*)*(?:&&?)?", tail)[0].strip()
        return name, types, return_type == "void", bool(re.search(r"=\s*0\s*$", tail)), cv_ref
    return None


def read_doxygen(doc):
    tags = []
    for line in doc[3:-2].splitlines() if doc else ():
        line = re.sub(r"^\s*\*?\s?", "", line).strip()
        tag = TAG.match(line)
        if tag:
            tags.append((tag[1], [tag[2].strip()]))
        elif tags:
            tags[-1][1].append(line)

    params, retvals, fields = [], [], {}
    for tag, lines in tags:
        content = "\n".join(lines).strip()
        if tag == "param":
            param = PARAM.fullmatch(content)
            if param:
                direction = re.sub(r"\s+", "", param[1]) if param[1] else None
                params.append({"name": param[2], "dir": direction, "text": param[3].strip()})
        elif tag == "retval":
            value, *continuation = lines[0].split(maxsplit=1) or [""]
            condition = "\n".join([*continuation, *lines[1:]]).strip()
            retvals.append({"value": value, "condition": condition})
        else:
            fields.setdefault("return" if tag == "returns" else tag, content)
    return params, retvals, fields


def extract_header(path):
    source = path.read_text(encoding="utf-8-sig")
    lexed = list(CPP_FRAGMENTS.finditer(source))
    masked = mask_cpp(source)
    docs = [m for m in lexed if m.lastgroup == "comment" and m.group().startswith(("/**", "/*!"))
            and not m.group().startswith(("/**<", "/*!<"))]
    doc_ends = [doc.end() for doc in docs]
    signatures = CPP_FRAGMENTS.sub(lambda m: blank(m) if m.lastgroup in {"comment", "directive"} else m.group(), source)
    tokens = list(TOKEN.finditer(masked))
    pairs, delimiters = {}, []
    closing = {"}": "{", ")": "(", "]": "["}
    for index, token in enumerate(tokens):
        char = token[0]
        if char in ("{", "(", "["):
            delimiters.append((char, index))
        elif char in closing and delimiters and delimiters[-1][0] == closing[char]:
            pairs[delimiters.pop()[1]] = index

    def walk(start, end, namespaces=(), outer_classes=(), default_access=None):
        index, first, access = start, start, default_access
        while index < end:
            token = tokens[index]
            char = token[0]
            if char in ("(", "[") and index in pairs:
                index = pairs[index] + 1
                continue
            if (access and index == first and char in {"public", "protected", "private"}
                    and index + 1 < end and tokens[index + 1][0] == ":"):
                access = char
                index += 2
                first = index
                continue
            if char not in (";", "{"):
                index += 1
                continue
            if first == index and char == ";":
                index += 1
                first = index
                continue
            begin = tokens[first].start()
            declaration = masked[begin:token.start()]
            trimmed = declaration_prefix(declaration).strip()
            nested = CLASS.match(trimmed) if char == "{" else None
            namespace = NAMESPACE.fullmatch(trimmed) if char == "{" else None
            if nested and index in pairs:
                default = "private" if trimmed.startswith("class") else "public"
                yield from walk(index + 1, pairs[index], namespaces, (*outer_classes, nested[1]), default)
            elif char == "{" and index in pairs and (namespace or trimmed == "extern"):
                scope = (*namespaces, namespace[1]) if namespace and namespace[1] else namespaces
                yield from walk(index + 1, pairs[index], scope, outer_classes, access)
            elif access and (member := read_member(declaration, outer_classes[-1])):
                name, types, is_void, pure, cv_ref = member
                doc_index = bisect_right(doc_ends, begin) - 1
                doc_text = None
                if doc_index >= 0 and not source[doc_ends[doc_index]:begin].strip():
                    doc_text = docs[doc_index].group()
                params, retvals, fields = read_doxygen(doc_text)
                signature_end = token.end() if char == ";" else token.start()
                function = {
                    "id": f"{'::'.join(outer_classes)}::{name}",
                    "class": "::".join(outer_classes), "name": name,
                    "signature": " ".join(signatures[begin:signature_end].split()),
                    "file": str(path), "line": source.count("\n", 0, begin) + 1,
                    "access": access, "is_pure_virtual": pure,
                    "params": params, "retvals": retvals,
                    **{tag: fields.get(tag) for tag in ("return", "sideeffect", "pre", "post")},
                }
                missing = []
                if access == "public" and not pure:
                    if "brief" not in fields:
                        missing.append("@brief")
                    if len(types) != len(params):
                        missing.append("@param")
                    if not is_void and not retvals and "return" not in fields:
                        missing.append("@retval / @return")
                    if any(not entry["condition"] for entry in retvals):
                        missing.append("@retval の成立条件")
                    if "sideeffect" not in fields:
                        missing.append("@sideeffect")
                yield function, types, cv_ref, missing, namespaces
            index = pairs.get(index, index) + 1 if char == "{" else index + 1
            first = index

    return list(walk(0, len(tokens)))


def has_requirement(text):
    return bool(text and text.strip().rstrip("。").strip() not in {"", "なし"})


def assign_ids(members):
    scopes = {}
    for fn, _, _, _, namespaces in members:
        scopes.setdefault(fn["class"], set()).add(namespaces)
    for fn, _, _, _, namespaces in members:
        if namespaces and len(scopes[fn["class"]]) > 1:
            fn["class"] = "::".join((*namespaces, fn["class"]))
            fn["id"] = f"{fn['class']}::{fn['name']}"
    bases = Counter(fn["id"] for fn, _, _, _, _ in members)
    signatures = Counter((fn["id"], tuple(types)) for fn, types, _, _, _ in members)
    used_prefixes = set()
    for fn, types, cv_ref, missing, _ in members:
        base = fn["id"]
        prefix = "UT_" + re.sub(r"[^A-Za-z0-9_]", "_", f"{fn['class']}_{fn['name']}")
        if bases[base] > 1:
            fn["id"] += "(" + ", ".join(types) + ")"
            if signatures[base, tuple(types)] > 1 and cv_ref:
                fn["id"] += " " + cv_ref
            initials = []
            for param in types:
                unqualified = re.sub(r"\b" + IDENTIFIER + r"::", "", param)
                words = re.findall(IDENTIFIER, unqualified)
                initials.append(next((word[0].upper() for word in words if word not in QUALIFIERS), "X"))
            if initials:
                prefix += "_" + "".join(initials)
        candidate, suffix = prefix, 2
        while prefix in used_prefixes:
            prefix = f"{candidate}_{suffix}"
            suffix += 1
        used_prefixes.add(prefix)
        yield fn, prefix, missing


def markdown_row(cells):
    return "| " + " | ".join(cell.strip().replace("|", r"\|").replace("\n", "<br>") for cell in cells) + " |"


def skeleton(spec_path, members):
    p = PLACEHOLDER
    lines = ["# 単体テスト観点表", "", f"- 生成元: {spec_path}", "",
             "| テストID | 対象関数 | 区分 | 観点 | 事前条件 | 入力 | 期待結果 | 根拠 |",
             "|---|---|---|---|---|---|---|---|"]
    for fn, prefix, _ in members:
        if fn["access"] != "public" or fn["is_pure_virtual"]:
            continue
        rows = []
        for entry in fn["retvals"]:
            value, condition = entry["value"], entry["condition"]
            rows.append((p, p, p, p, f"戻り値が {value}" if value else p, f"@retval {value}: {condition}"))
        if has_requirement(fn["sideeffect"]):
            effect = fn["sideeffect"]
            rows.append((p, p, p, p, effect, f"@sideeffect: {effect.splitlines()[0]}"))
        if has_requirement(fn["pre"]):
            rows.append(("異常", "事前条件を満たさない呼び出し", p, p, p, f"@pre: {fn['pre']}"))
        for entry in fn["params"]:
            if any(word in entry["text"] for word in LIMIT_WORDS):
                rows.append(("境界", p, p, p, p, f"@param {entry['name']}: {entry['text']}"))
        for number, row in enumerate(rows or [(p, p, p, p, p, "@brief")], 1):
            lines.append(markdown_row((f"{prefix}_{number:03}", fn["id"], *row)))
    lines.extend(["", "## 未確定事項", "", "| 対象関数 | 決まらない点 | 確認したいこと |", "|---|---|---|", ""])
    return "\n".join(lines)


def main(argv=None):
    parser = JapaneseParser("%(prog)s ヘッダまたはディレクトリ [...] -o 仕様JSON [--skeleton 観点表] [--include-private]",
                            "Doxygen から単体テスト仕様を取り出す。")
    parser.add_argument("paths", nargs="+", type=Path, metavar="ヘッダ")
    parser.add_argument("-o", required=True, type=Path, metavar="仕様JSON")
    parser.add_argument("--skeleton", type=Path, metavar="観点表")
    parser.add_argument("--include-private", action="store_true", help="private 関数も仕様に含める")
    args = parser.parse_args(argv)
    try:
        headers = collect_files(args.paths, HEADER_SUFFIXES, "ヘッダ")
        if not headers:
            raise ValueError(".h または .hpp のヘッダが0件です。")
        destinations = [args.o, args.skeleton] if args.skeleton else [args.o]
        resolved = {path.resolve() for path in destinations}
        if len(resolved) != len(destinations) or resolved.intersection(path.resolve() for path in headers):
            raise ValueError("出力先には、入力ヘッダおよび他の出力先と異なるパスを指定してください。")
        members = list(assign_ids([member for path in headers for member in extract_header(path)]))
        functions, missing = [], []
        for fn, _, tags in members:
            if args.include_private or fn["access"] != "private":
                functions.append(fn)
            missing.extend({"function": fn["id"], "tag": tag, "file": fn["file"], "line": fn["line"]} for tag in tags)
        args.o.write_text(json.dumps({"functions": functions, "missing": missing}, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        if args.skeleton:
            args.skeleton.write_text(skeleton(args.o, members), encoding="utf-8")
    except (OSError, ValueError) as error:
        print(f"ERROR 仕様を生成できません。{error_detail(error)}")
        return 2
    for item in missing:
        print(f"ERROR {item['file']}:{item['line']} {item['function']} の {item['tag']} が不足しています。")
    print(f"ヘッダ {len(headers)} 件 / 関数 {len(functions)} 件 / 必須タグの不足 {len(missing)} 件")
    return int(bool(missing))


if __name__ == "__main__":
    sys.exit(main())
