"""Notion のページを Markdown で読み書きする（Markdown エンドポイント経由）。

ブロック JSON を会話に出さずに済むので、読み書きのトークンが少ない。応答の全文は
スクリプトの中で捨て、標準出力には要点（id・url・1行ずつの結果）だけを出す。

使い方:
    python notion_md.py search --data-source-id <ds> [--query 語] [--where 列=値]... [--limit N]
        → タイトルに語を含むページを作成日時の新しい順に「日付<TAB>タイトル<TAB>select 列の値（カンマ区切り）<TAB>id」で
          1行ずつ出す。日付は最初の date 列（空なら作成日）。
          --query を省くと一覧。本文の全文検索は notion_grep.py
    python notion_md.py read --page-id <id> [--props]
        → 本文を Markdown のまま出す（Notion-flavored Markdown v2）。--props は先に列を「列=値」で1行ずつ出す
    python notion_md.py create --data-source-id <ds> --title 題名 --file body.md
                               [--set 列=値]... [--icon 絵文字] [--title-prop 名前]
                               [--allow-new-option 列名]...
        → ページを作り {"status":"created","id","url"} を出す
    python notion_md.py append (--page-id <id> | --data-source-id <ds> --title 題名 [--where 列=値]...
                               [--template 雛形.md] [--set 列=値]... [--icon 絵文字])
                               (--section 節名 --line 行 [--line 行]...)...
        → `## 節名` の直下（小見出しの手前まで）に行を足す。節が無ければページの末尾に作る。同じ行があれば足さない。
          同じ名前の見出しが2つ以上あるときと、本文が途中で切れて返り節の範囲が分からないときは、書かずに終了2。
          2つ目の形はタイトルが一致するページを探し、無ければ雛形から作ってから足す。
          探す条件はタイトルと --where だけ。--set は新しく作るときのプロパティにだけ使う
          結果を ADD / FILL / SKIP / CREATE / EXIST で1行ずつ出す

--data-source-id は `env:変数名` と書くと環境変数から読む（例 env:NOTION_BRAIN_DS）。未設定なら終了2。
--set の値は列の型に合わせて変換する（select / multi_select はカンマ区切り / date / rich_text /
number / checkbox / url）。存在しない列名、存在しない選択肢名は終了2で止める（選択肢を勝手に増やさない）。
create の --allow-new-option 列名 で名指しした列だけは、無い選択肢をそのまま送り、Notion が選択肢を足す
（ユーザーが新しい選択肢を了承したときだけ使う）。
雛形の {{date}} {{title}} は --date（既定は今日）と --title に置き換える。

環境変数: NOTION_TOKEN（必須）、NOTION_MD_VERSION（Notion-Version ヘッダ。既定 2026-03-11）

終了コード: 0=成功（全件 SKIP を含む）/ 1=API エラー / 2=引数・トークン・入力の不備 /
            3=ページを作る要求の結果が不明（切断・時間切れ・5xx）。作り直す前に search で確かめる
"""
import argparse
import datetime
import json
import os
import re
import sys

import notion_http

# Markdown エンドポイントは新しい API 版でだけ受け付けられる。他のスクリプトの版は変えない
API_VERSION = os.environ.get("NOTION_MD_VERSION", "2026-03-11")
MD_VERSION = "v2"


def request(method, path, payload=None):
    return notion_http.request(method, path, payload, version=API_VERSION)


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(2)


ds_id = notion_http.ds_id


# ---------- プロパティ ----------

def get_schema(ds_id):
    return request("GET", "/v1/data_sources/{}".format(ds_id)).get("properties", {})


def title_prop_name(schema):
    for name, p in schema.items():
        if p.get("type") == "title":
            return name
    die("データソースに title 列がありません")


# create の --allow-new-option で名指しした列だけ、無い選択肢を通す（Notion が選択肢を足す）
ALLOW_NEW_OPTION = set()


def options_of(p):
    return [o["name"] for o in (p.get(p["type"]) or {}).get("options", [])]


def prop_value(schema, name, raw):
    if name not in schema:
        die("列 '{}' はありません。ある列: {}".format(name, ", ".join(schema)))
    p = schema[name]
    t = p["type"]
    if t == "title":
        return {"title": [{"text": {"content": raw}}]}
    if t == "rich_text":
        return {"rich_text": [{"text": {"content": raw}}]}
    if t == "select":
        if raw not in options_of(p) and name not in ALLOW_NEW_OPTION:
            die("列 '{}' に選択肢 '{}' はありません。ある選択肢: {}".format(name, raw, ", ".join(options_of(p))))
        return {"select": {"name": raw}}
    if t == "multi_select":
        names = [x.strip() for x in raw.split(",") if x.strip()]
        missing = [x for x in names if x not in options_of(p)]
        if missing and name not in ALLOW_NEW_OPTION:
            die("列 '{}' に選択肢 {} はありません。ある選択肢: {}".format(name, missing, ", ".join(options_of(p))))
        return {"multi_select": [{"name": x} for x in names]}
    if t == "date":
        return {"date": {"start": raw}}
    if t == "number":
        try:
            return {"number": float(raw)}
        except ValueError:
            die("列 '{}' は数値です: {}".format(name, raw))
    if t == "checkbox":
        return {"checkbox": raw.lower() in ("1", "true", "yes", "on")}
    if t == "url":
        return {"url": raw}
    die("列 '{}' の型 {} は --set に対応していません".format(name, t))


def parse_sets(pairs):
    out = []
    for s in pairs or []:
        if "=" not in s:
            die("--set / --where は 列=値 の形で指定します: " + s)
        k, v = s.split("=", 1)
        out.append((k.strip(), v.strip()))
    return out


def build_properties(schema, title, sets, title_prop=None):
    tp = title_prop or title_prop_name(schema)
    props = {tp: {"title": [{"text": {"content": title}}]}}
    for k, v in sets:
        props[k] = prop_value(schema, k, v)
    return props


def where_filter(schema, pairs, title=None, query=None):
    conds = []
    tp = title_prop_name(schema)
    if title is not None:
        conds.append({"property": tp, "title": {"equals": title}})
    if query:
        conds.append({"property": tp, "title": {"contains": query}})
    for k, v in pairs:
        if k not in schema:
            die("列 '{}' はありません".format(k))
        t = schema[k]["type"]
        if t == "select":
            conds.append({"property": k, "select": {"equals": v}})
        elif t == "multi_select":
            conds.append({"property": k, "multi_select": {"contains": v}})
        elif t == "date":
            conds.append({"property": k, "date": {"equals": v}})
        elif t in ("rich_text", "title", "url"):
            conds.append({"property": k, t: {"contains": v}})
        else:
            die("列 '{}' の型 {} は --where に対応していません".format(k, t))
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"and": conds}


def plain(p):
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in (v or []))
    if t == "select":
        return v.get("name") if v else ""
    if t == "multi_select":
        return ",".join(x.get("name") for x in (v or []))
    if t == "date":
        return v.get("start") if v else ""
    if t == "checkbox":
        return "true" if v else "false"
    if t in ("url", "number"):
        return "" if v is None else str(v)
    return ""


def query_pages(ds_id, flt, limit):
    payload = {"page_size": min(limit, 100),
               "sorts": [{"timestamp": "created_time", "direction": "descending"}]}
    if flt:
        payload["filter"] = flt
    res = request("POST", "/v1/data_sources/{}/query".format(ds_id), payload)
    return res.get("results", [])[:limit]


# ---------- 節への差し込み ----------

HEADING = re.compile(r"^(#{1,3})\s+(.*?)\s*$")
HEADING_TAG = re.compile(r"^<h([1-3])(?:\s[^>]*)?>(.*?)</h\1>\s*$")


def heading_of(line):
    m = HEADING.match(line)
    if m:
        return len(m.group(1)), m.group(2)
    m = HEADING_TAG.match(line)
    if m:
        return int(m.group(1)), m.group(2)
    return None


def in_code(lines):
    """各行がコードフェンスの中（フェンスの行も含む）かどうか。"""
    out, fence = [], None
    for l in lines:
        s = l.strip()
        opening = None if fence else re.match(r"(`{3,}|~{3,})[^`]*$", s)
        out.append(bool(fence or opening))
        if opening:
            fence = opening.group(1)
        elif fence and s.startswith(fence) and not s.strip(fence[0]):
            fence = None
    return out


def headings(lines):
    """コードフェンスの外にある見出しを (行番号, 階層, 名前) で返す。名前はエスケープを外す。"""
    return [(i, h[0], norm(h[1])) for i, (h, code) in enumerate(zip(map(heading_of, lines), in_code(lines)))
            if h and not code]


def section_bounds(lines, name):
    """見出し名が name の行の次から、同じか上の階層の次の見出しの直前まで [start, end)。"""
    hs = headings(lines)
    same = [k for k, h in enumerate(hs) if h[2] == norm(name)]
    if not same:
        return None
    if len(same) > 1:
        die("節 '{}' がページに {} か所あります。見出しを一意にしてから足します".format(name, len(same)))
    i, level, _ = hs[same[0]]
    return i, next((j for j, lv, _ in hs[same[0] + 1:] if lv <= level), len(lines))


def norm(s):
    """比較用。全角コロンを半角に、Markdown のエスケープを外し、末尾の空白を落とす。"""
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>~$])", r"\1", s.replace("：", ":")).rstrip()


def bare(s):
    """重複を見るとき用。行頭の箇条書きの記号も外す（`気づき` と `- 気づき` を同じ行とみなす）。"""
    return re.sub(r"^(?:[-*+]|\d+\.)\s+", "", norm(s))


def is_empty_bullet(s):
    return s.strip() in ("-", "- <p />", "<p />")


EMPTY_LI = re.compile(r"^<li>\s*(?:<p\s*/>)?\s*</li>$")


def empty_list_block(lines, body):
    """節の最後の非空行が中身の無い HTML の箇条書き（<ul>/<li></li>/</ul>）なら、その3行の位置を返す。

    Notion は空の箇条書きを Markdown の `-` ではなく HTML で返すため。
    """
    filled = [k for k in body if lines[k].strip()]
    if len(filled) >= 3:
        a, b, c = filled[-3:]
        if (lines[a].strip() == "<ul>" and EMPTY_LI.match(lines[b].strip())
                and lines[c].strip() == "</ul>"):
            return a, c
    return None


def as_bullet(s):
    return s if re.match(r"^\s*(?:[-*+]|\d+\.)\s", s) else "- " + s


def insert_line(lines, name, new):
    """節の直下（小見出しの手前まで）に1行足し、したことを返す。"""
    start, end = section_bounds(lines, name)
    code = in_code(lines)
    body = [k for k in range(start + 1, end) if not code[k]]
    if any(bare(lines[k]) == bare(new) for k in body):
        return "SKIP(同一行あり)"
    n = norm(new)
    if ":" in n:
        for k in body:
            if norm(lines[k]) == n.split(":", 1)[0] + ":":
                lines[k] = new
                return "FILL(空欄を置換)"
    direct = range(start + 1, next((i for i, _, _ in headings(lines) if start < i < end), end))
    filled = [k for k in direct if lines[k].strip()]
    if filled and is_empty_bullet(lines[filled[-1]]):
        lines[filled[-1]] = as_bullet(new)
        return "FILL(空の箇条書きを置換)"
    block = empty_list_block(lines, direct)
    if block:
        lines[block[0]:block[1] + 1] = [as_bullet(new)]
        return "FILL(空の箇条書きを置換)"
    lines.insert(filled[-1] + 1 if filled else start + 1, new)
    return "ADD"


def section_text(lines, name, extend=False):
    """見出しから節の最後の非空行までの文字列。update_content の old_str に使う。

    extend=True なら次の見出し行まで含める（old_str をページ内で1か所にするため）。
    """
    start, end = section_bounds(lines, name)
    last = start
    for k in range(start + 1, end):
        if lines[k].strip():
            last = k
    stop = end if (extend and end < len(lines)) else last
    return "\n".join(lines[start:stop + 1])


def read_md(page_id):
    res = request("GET", "/v1/pages/{}/markdown?markdown_version={}".format(page_id, MD_VERSION))
    if res.get("truncated"):
        print("WARN: 本文が大きく途中で切れています（truncated）", file=sys.stderr)
    if res.get("unknown_block_ids"):
        print("WARN: 読めなかったブロック {} 件: {}".format(
            len(res["unknown_block_ids"]), ",".join(res["unknown_block_ids"])), file=sys.stderr)
    return res.get("markdown", ""), bool(res.get("truncated"))


def patch_md(page_id, body):
    body["markdown_version"] = MD_VERSION
    res = request("PATCH", "/v1/pages/{}/markdown".format(page_id), body)
    for w in res.get("warnings", []) or []:
        print("WARN: {}: {}".format(w.get("code"), w.get("message")), file=sys.stderr)


def append_sections(page_id, sections):
    text, truncated = read_md(page_id)
    before = text.split("\n")
    lines = list(before)
    touched = {}                  # 変えた節の (開始, 終了) → 節名。位置は変える前のもの
    done, new_section = [], []    # 送った後に出す結果
    at_end = []
    for name, new_lines in sections:
        bounds = section_bounds(before, name)
        if truncated and (bounds is None or bounds[1] == len(before)):
            die("本文が途中で切れていて、節 '{}' の有無か終わりを確かめられません。足す場所を画面で確かめてください".format(name))
        if bounds is None:
            at_end += ["## " + name] + new_lines
            new_section += ["ADD(節を新設)\t[{}] {}".format(name, n) for n in new_lines]
            continue
        for n in new_lines:
            r = insert_line(lines, name, n)
            done.append("{}\t[{}] {}".format(r, name, n))
            if not r.startswith("SKIP"):
                touched[bounds] = name
    updates = []
    for (start, end), name in touched.items():
        if any((s, e) != (start, end) and s <= start and end <= e for s, e in touched):
            continue  # 上の階層の節の書き換えに含まれる
        for extend in (False, True):
            old = section_text(before, name, extend)
            if text.count(old) == 1:
                break
        else:
            die("節 '{}' の位置をページ内で1か所に決められません".format(name))
        updates.append({"old_str": old, "new_str": section_text(lines, name, extend)})
    if updates:
        patch_md(page_id, {"type": "update_content", "update_content": {"content_updates": updates}})
    print("\n".join(done), end="\n" if done else "")
    if at_end:
        patch_md(page_id, {"type": "insert_content", "insert_content": {"content": "\n".join(at_end)}})
        print("\n".join(new_section))


# ---------- サブコマンド ----------

def create_page(ds_id, schema, title, markdown, sets, icon, title_prop=None):
    payload = {"parent": {"type": "data_source_id", "data_source_id": ds_id},
               "properties": build_properties(schema, title, sets, title_prop),
               "markdown": markdown, "markdown_version": MD_VERSION}
    if icon:
        payload["icon"] = {"type": "emoji", "emoji": icon}
    try:
        page = request("POST", "/v1/pages", payload)
    except notion_http.ApiExit as e:
        if not e.unknown:
            raise
        print("作成結果が不明です。作り直す前に search --query で同じ題のページが無いことを確かめてください: "
              + title, file=sys.stderr)
        sys.exit(3)
    return page["id"], page.get("url")


def read_text_file(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        die("ファイルを読めません（UTF-8 で保存する）: {}".format(e))


def cmd_search(a):
    schema = get_schema(a.data_source_id)
    flt = where_filter(schema, parse_sets(a.where), query=a.query)
    tp = title_prop_name(schema)
    selects = [k for k, p in schema.items() if p["type"] == "select"]
    dates = [k for k, p in schema.items() if p["type"] == "date"]
    for p in query_pages(a.data_source_id, flt, a.limit):
        pr = p.get("properties", {})
        d = plain(pr[dates[0]]) if dates else ""
        d = d or p.get("created_time", "")[:10]
        sel = ",".join(plain(pr[k]) for k in selects if plain(pr[k]))
        print("\t".join([d, plain(pr.get(tp, {})), sel, p["id"]]))


def cmd_read(a):
    if a.props:
        for k, v in request("GET", "/v1/pages/{}".format(a.page_id)).get("properties", {}).items():
            print("{}={}".format(k, plain(v)))
        print()
    sys.stdout.write(read_md(a.page_id)[0].rstrip("\n") + "\n")


def cmd_create(a):
    schema = get_schema(a.data_source_id)
    body = read_text_file(a.file)
    ALLOW_NEW_OPTION.update(a.allow_new_option)
    pid, url = create_page(a.data_source_id, schema, a.title, body, parse_sets(a.set), a.icon, a.title_prop)
    print(json.dumps({"status": "created", "id": pid, "url": url}, ensure_ascii=False))


def parse_sections(raw):
    sections = []
    i = 0
    while i < len(raw):
        if raw[i] == "--section" and i + 1 < len(raw):
            sections.append((raw[i + 1].strip(), [])); i += 2
        elif raw[i] == "--line" and i + 1 < len(raw) and sections:
            sections[-1][1].append(raw[i + 1].rstrip()); i += 2
        else:
            die("--section 節名 --line 行 の並びで指定します（{} の付近）".format(raw[i]))
    if not sections or any(not ls for _, ls in sections):
        die("--section と --line を1つ以上指定します")
    merged = {}
    for name, ls in sections:
        merged.setdefault(name, []).extend(ls)
    return list(merged.items())


def cmd_append(a, rest):
    sections = parse_sections(rest)
    page_id = a.page_id
    if not page_id:
        if not (a.data_source_id and a.title):
            die("--page-id か、--data-source-id と --title の組を指定します")
        schema = get_schema(a.data_source_id)
        hits = query_pages(a.data_source_id, where_filter(schema, parse_sets(a.where), title=a.title), 2)
        if len(hits) > 1:
            die("タイトル '{}' のページが複数あります。--page-id で指定します".format(a.title))
        if hits:
            page_id = hits[0]["id"]
            print("EXIST\t{}\t{}".format(a.title, page_id))
        else:
            tmpl = read_text_file(a.template) if a.template else ""
            body = tmpl.replace("{{date}}", a.date).replace("{{title}}", a.title)
            page_id, url = create_page(a.data_source_id, schema, a.title, body, parse_sets(a.set), a.icon)
            print("CREATE\t{}\t{}\t{}".format(a.title, page_id, url))
    append_sections(page_id, sections)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("--data-source-id", required=True)
    s.add_argument("--query")
    s.add_argument("--where", action="append")
    s.add_argument("--limit", type=int, default=10)
    r = sub.add_parser("read")
    r.add_argument("--page-id", required=True)
    r.add_argument("--props", action="store_true", help="本文の前に列の値も出す")
    c = sub.add_parser("create")
    c.add_argument("--data-source-id", required=True)
    c.add_argument("--title", required=True)
    c.add_argument("--file", required=True)
    c.add_argument("--set", action="append")
    c.add_argument("--icon")
    c.add_argument("--title-prop")
    c.add_argument("--allow-new-option", action="append", default=[])
    p = sub.add_parser("append")
    p.add_argument("--page-id")
    p.add_argument("--data-source-id")
    p.add_argument("--title")
    p.add_argument("--template")
    p.add_argument("--set", action="append")
    p.add_argument("--where", action="append")
    p.add_argument("--icon")
    p.add_argument("--date", default=datetime.date.today().isoformat())
    a, rest = ap.parse_known_args()
    if getattr(a, "data_source_id", None):
        a.data_source_id = ds_id(a.data_source_id)
    if a.cmd == "append":
        cmd_append(a, rest)
    elif rest:
        die("不明な引数: " + " ".join(rest))
    else:
        {"search": cmd_search, "read": cmd_read, "create": cmd_create}[a.cmd](a)


if __name__ == "__main__":
    main()
