"""ヘッダの Doxygen から単体テスト仕様と観点表の骨組みを生成する。

使い方
    python extract_spec.py <ヘッダまたはディレクトリ ...> -o <spec.json>
        [--skeleton <test-design.md>] [--include-private]

class・struct の中の関数宣言と、直前の Doxygen（/** */・/*! */・続けて書いた /// と //!）を対応づける。
コンストラクタ・デストラクタ・= delete・= default と、クラスの外の自由関数は取り出さない。
純粋仮想は is_pure_virtual を true にし、観点表の骨組みに入れない。ヘッダは UTF-8 か Shift_JIS で読む。
オーバーロードで引数型の頭文字が重なるときは、テストIDの前半に _2 などを付ける。

終了コード
    0  必須タグの欠落なし
    1  必須タグの欠落、読めないクラスの宣言、または関数が0件（仕様と指定された観点表は出力する）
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

HEADER_SUFFIXES = {".h", ".hh", ".hpp", ".hxx"}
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
PARENS = r"\([^()]*\)"
for _ in range(3):  # ((format(printf, 1, 2))) のような入れ子
    PARENS = r"\((?:[^()]|" + PARENS + r")*\)"
# 名前の前の属性・alignas・公開用マクロ（class MOTOR_API Motor）と、名前の後の特殊化の引数を読み飛ばす
CLASS = re.compile(r"(?:class|struct)\s+(?:(?:\[\[.*?\]\]|alignas\s*" + PARENS + "|" + IDENTIFIER + r"\s*(?:" + PARENS + r")?"
                   r"(?=\s+(?!final\b)[A-Za-z_]))\s*)*(" + IDENTIFIER + r"(?:\s*::\s*" + IDENTIFIER + r")*)(?:\s*<[^{;]*>)?"
                   r"(?:\s+final)?(?:\s*:(?!:)|\s*$)", re.DOTALL)
# 関数の宣言の前に付いたマクロの呼び出し（__attribute__((…)) bool F();）
LEADING_MACRO = re.compile(r"(?:__attribute__|__declspec|[A-Z][A-Z0-9_]+)\s*" + PARENS + r"\s*(?=[A-Za-z_\[])")
# 仮引数の並びの後ろに続いてよいもの。これ以外が続くなら関数の宣言ではない
AFTER_PARAMETERS = re.compile(r"(?:const\b|volatile\b|noexcept\b|throw\b|final\b|override\b|__attribute__\b|__declspec\b"
                              r"|[A-Z][A-Z0-9_]+\b|[=&\[]|->)")
NOT_A_NAME = {"decltype", "alignas", "operator", "__attribute__", "__declspec"}
NAMESPACE = re.compile(r"(?:inline\s+)?namespace(?:\s+(" + IDENTIFIER + r"))?\s*$")
TAG = re.compile(r"^[@\\]([A-Za-z_]+)\b(.*)$")
# 1行に続けて書いたタグ（/** @brief 速度 @return [rpm] */）も分けて読む
INLINE_TAG = re.compile(r"(?<=\s)(?=[@\\](?:brief|param|retval|returns?|sideeffect|pre|post|note|warning)\b)")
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
        self.exit(2, f"ERROR 引数を確認してください（{message}）。詳細は --help で表示できます。\n")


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


def read_source(path):
    """UTF-8 か Shift_JIS のファイルを読む。"""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    raise ValueError(f"UTF-8 でも Shift_JIS でも読めません（{path}）。")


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


def split_parameter(declaration):
    """仮引数の宣言を (型, 名前) に分ける。名前が無ければ名前は ""。"""
    core, name = split_top_level(declaration, "=")[0], ""
    pointer = re.search(r"\(\s*(?:\w+::)*[*&]+\s*(?:const\s+|volatile\s+)*(" + IDENTIFIER + r")\s*\)", core)
    if pointer:
        start, end = pointer.span(1)
        core, name = core[:start] + core[end:], pointer[1]
    else:
        tail = re.search(r"(" + IDENTIFIER + r")\s*((?:\[[^\]]*\]\s*)*)$", core)
        if tail:
            before = core[:tail.start(1)].rstrip()
            preceding_words = re.findall(IDENTIFIER, before)
            if (tail[1] not in TYPE_WORDS and not before.endswith("::")
                    and any(word not in QUALIFIERS for word in preceding_words)):
                core, name = before + tail[2], tail[1]
    core = " ".join(core.split())
    core = re.sub(r"\s*(::|&&|[<>,*&\[\]()])\s*", r"\1", core)
    return core, name


def declaration_prefix(code):
    code = code.lstrip()
    while code.startswith("[[") or re.match(r"template\s*<", code) or LEADING_MACRO.match(code):
        if macro := LEADING_MACRO.match(code):
            code = code[macro.end():]
        elif code.startswith("[["):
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
            if not named or named[1] in NOT_A_NAME:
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
        if tail and not AFTER_PARAMETERS.match(tail):
            return None
        parameters = split_top_level(code[start + 1:match.start()], ",")
        types = [split_parameter(param)[0] for param in parameters if param and param != "void"]
        trailing_return = split_top_level(tail, "->")
        if len(trailing_return) > 1:
            return_type = re.sub(r"(?:=\s*0|\boverride\b|\bfinal\b)\s*$", "", trailing_return[1]).strip()
        cv_ref = re.match(r"(?:(?:const|volatile)\b\s*)*(?:&&?)?", tail)[0].strip()
        return name, types, return_type.split()[-1:] == ["void"], bool(re.search(r"=\s*0\s*$", tail)), cv_ref
    return None


def doc_comments(source, fragments):
    """宣言の前に置く Doxygen を [終わりの位置, 本文] で返す。続けて書いた /// と //! は1つにまとめる。"""
    docs, line_end = [], None
    for match in fragments:
        text = match.group()
        if match.lastgroup != "comment" or text.startswith(("/**<", "/*!<", "///<", "//!<")):
            continue
        if text.startswith(("/**", "/*!")):
            docs.append([match.end(), text[3:-2]])
        elif text.startswith(("///", "//!")):
            body = re.sub(r"^//[/!]+", "", text)
            if line_end is not None and re.fullmatch(r"[ \t]*\n[ \t]*", source[line_end:match.start()]):
                docs[-1] = [match.end(), docs[-1][1] + "\n" + body]
            else:
                docs.append([match.end(), body])
            line_end = match.end()
    return docs


def read_doxygen(doc):
    tags = []
    for line in INLINE_TAG.sub("\n", doc or "").splitlines():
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
            tag = "return" if tag == "returns" else tag
            fields[tag] = f"{fields[tag]}\n{content}" if tag == "note" and tag in fields else fields.get(tag, content)
    return params, retvals, fields


def extract_header(path, unread):
    """メンバ関数を取り出す。読めない形のクラス宣言は、黙って落とさずに unread へ (場所, 宣言) で足す。"""
    source = read_source(path)
    masked = mask_cpp(source)
    docs = doc_comments(source, CPP_FRAGMENTS.finditer(source))
    doc_ends = [end for end, _ in docs]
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
                yield from walk(index + 1, pairs[index], namespaces,
                                (*outer_classes, *re.split(r"\s*::\s*", nested[1])), default)
            elif char == "{" and index in pairs and (namespace or trimmed == "extern"):
                scope = (*namespaces, namespace[1]) if namespace and namespace[1] else namespaces
                yield from walk(index + 1, pairs[index], scope, outer_classes, access)
            elif access and (member := read_member(declaration, outer_classes[-1])):
                name, types, is_void, pure, cv_ref = member
                doc_index = bisect_right(doc_ends, begin) - 1
                doc_text = None
                if doc_index >= 0 and not masked[doc_ends[doc_index]:begin].strip():
                    doc_text = docs[doc_index][1]
                params, retvals, fields = read_doxygen(doc_text)
                signature_end = token.end() if char == ";" else token.start()
                function = {
                    "id": f"{'::'.join(outer_classes)}::{name}",
                    "class": "::".join(outer_classes), "name": name,
                    "signature": " ".join(signatures[begin:signature_end].split()),
                    "file": str(path), "line": source.count("\n", 0, begin) + 1,
                    "access": access, "is_pure_virtual": pure,
                    "params": params, "retvals": retvals,
                    **{tag: fields.get(tag) for tag in ("brief", "return", "sideeffect", "pre", "post", "note")},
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
            elif char == "{" and re.fullmatch(r"(?:class|struct)\s[^=()]+", trimmed):
                unread.append((f"{path}:{source.count(chr(10), 0, begin) + 1}", " ".join(trimmed.split())))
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
            raise ValueError(f"ヘッダ（{' '.join(sorted(HEADER_SUFFIXES))}）が0件です。")
        destinations = [args.o, args.skeleton] if args.skeleton else [args.o]
        resolved = {path.resolve() for path in destinations}
        if len(resolved) != len(destinations) or resolved.intersection(path.resolve() for path in headers):
            raise ValueError("出力先には、入力ヘッダおよび他の出力先と異なるパスを指定してください。")
        unread = []
        members = list(assign_ids([member for path in headers for member in extract_header(path, unread)]))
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
    for where, declaration in unread:
        print(f"ERROR {where} クラスの宣言を読めません（{declaration}）。この中の関数は仕様に入っていません。")
    empty = [str(path) for path in headers if not any(fn["file"] == str(path) for fn, _, _ in members)]
    if empty:
        print(f"WARN 取り出せる関数の無いヘッダ {len(empty)} 件（自由関数は対象外）: {', '.join(empty)}")
    if not functions:
        print("ERROR 関数が0件です。自由関数だけが対象なら、観点表を雛形から手で作ってください。")
    print(f"ヘッダ {len(headers)} 件 / 関数 {len(functions)} 件 / 必須タグの不足 {len(missing)} 件 / 読めないクラス {len(unread)} 件")
    return int(bool(missing or unread) or not functions)


if __name__ == "__main__":
    sys.exit(main())
