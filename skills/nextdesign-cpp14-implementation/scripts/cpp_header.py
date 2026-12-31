"""ヘッダから、関数の宣言と直前の Doxygen を取り出す部品。

validate_doxygen.py と check_traceability.py が読み込む。単独では動かさない。
読み方は cpp14-unit-test の extract_spec.py と同じにしてある（ここで合格したヘッダが、次の工程で
読めないことの無いように）。直すときは両方をそろえる。違うのは、コンストラクタ・デストラクタと
クラスの外の関数も返すことだけ。
"""

import re
from bisect import bisect_right
from collections import namedtuple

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
TYPE_WORDS = set("const volatile signed unsigned short long int char char16_t char32_t wchar_t bool float double void auto".split())
QUALIFIERS = {"const", "volatile", "signed", "unsigned", "class", "struct", "enum", "typename"}
SPECIFIERS = re.compile(r"\b(?:virtual|static|inline|explicit|constexpr|extern)\b")
RETURNS_FUNCTION_POINTER = re.compile(r"\(\s*\*+\s*(?:const\s+)?" + IDENTIFIER + r"\s*\(")

# kind は member / ctor / dtor / free。params は (型, 名前) の並びで、名前が無ければ ""。returns は ctor と dtor では ""
Function = namedtuple("Function", "cls namespace name kind params returns tail access doc line")
Class = namedtuple("Class", "name namespace line")


def read_source(path):
    """UTF-8 か Shift_JIS のファイルを読む。"""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    raise ValueError(f"UTF-8 でも Shift_JIS でも読めません（{path}）。")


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


def read_function(code, class_name):
    """宣言1つを (名前, 種類, 仮引数, 戻り値の型, 後ろ) に分ける。関数の宣言でなければ None。"""
    code = declaration_prefix(code)
    if code.startswith((",", ":")):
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
        if re.match(r"(?:using|typedef|friend|static_assert)\b", before) or len(split_top_level(prefix, "=")) > 1:
            return None
        returns = SPECIFIERS.sub("", prefix).strip()
        kind = "member" if class_name else "free"
        if class_name and not returns and name in (class_name, "~" + class_name):
            kind = "dtor" if name.startswith("~") else "ctor"
        elif not returns and not operator:
            return None
        if not class_name and returns.endswith("::"):
            return None  # クラスの外に書いた定義。仕様はクラスの中の宣言にある
        tail = code[match.end():].strip()
        if tail and not AFTER_PARAMETERS.match(tail) and not (kind == "ctor" and tail.startswith(":")):
            return None
        params = [split_parameter(p) for p in split_top_level(code[start + 1:match.start()], ",") if p and p != "void"]
        if any(re.match(r"[-+]?\d", type_) for type_, _ in params):
            return None  # Foo kFoo(1, 2); のような変数の定義
        trailing_return = split_top_level(tail, "->")
        if len(trailing_return) > 1:
            returns = re.sub(r"(?:=\s*0|\boverride\b|\bfinal\b)\s*$", "", trailing_return[1]).strip()
        elif operator and not returns:
            returns = operation  # 型変換の演算子（operator bool）
        return name, kind, params, " ".join(returns.split()), tail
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


def read_header(path):
    """(関数の並び, クラスの並び, 読めなかった宣言の並び) を返す。読めなかった宣言は (行, 宣言)。"""
    source = read_source(path)
    masked = mask_cpp(source)
    docs = doc_comments(source, CPP_FRAGMENTS.finditer(source))
    doc_ends = [end for end, _ in docs]
    tokens = list(TOKEN.finditer(masked))
    pairs, delimiters = {}, []
    closing = {"}": "{", ")": "(", "]": "["}
    for index, token in enumerate(tokens):
        char = token[0]
        if char in ("{", "(", "["):
            delimiters.append((char, index))
        elif char in closing and delimiters and delimiters[-1][0] == closing[char]:
            pairs[delimiters.pop()[1]] = index
    functions, classes, unread = [], [], []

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
            line = source.count("\n", 0, begin) + 1
            declaration = masked[begin:token.start()]
            trimmed = declaration_prefix(declaration).strip()
            nested = CLASS.match(trimmed) if char == "{" else None
            namespace = NAMESPACE.fullmatch(trimmed) if char == "{" else None
            if nested and index in pairs:
                default = "private" if trimmed.startswith("class") else "public"
                inner = (*outer_classes, *re.split(r"\s*::\s*", nested[1]))
                classes.append(Class("::".join(inner), "::".join(namespaces), line))
                walk(index + 1, pairs[index], namespaces, inner, default)
            elif char == "{" and index in pairs and (namespace or trimmed == "extern"):
                walk(index + 1, pairs[index],
                     (*namespaces, namespace[1]) if namespace and namespace[1] else namespaces, outer_classes, access)
            elif read := read_function(declaration, outer_classes[-1] if access else None):
                doc_index = bisect_right(doc_ends, begin) - 1
                documented = doc_index >= 0 and not masked[doc_ends[doc_index]:begin].strip()
                functions.append(Function("::".join(outer_classes), "::".join(namespaces), *read, access,
                                          docs[doc_index][1] if documented else None, line))
            elif ((char == "{" and re.fullmatch(r"(?:class|struct)\s[^=()]+", trimmed))
                  or (RETURNS_FUNCTION_POINTER.search(trimmed) and not re.match(r"(?:using|typedef|friend)\b", trimmed))):
                unread.append((line, " ".join(trimmed.split())))
            index = pairs.get(index, index) + 1 if char == "{" else index + 1
            first = index

    walk(0, len(tokens))
    return functions, classes, unread
