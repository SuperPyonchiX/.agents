"""Notion のデータソースを本文まで全文検索し、該当箇所の抜粋だけを返す。

Notion の API は本文を検索できない（/v1/search はタイトルだけ、data source の query は
プロパティだけ）。そこで各ページの Markdown を PC にキャッシュし、手元で探す。
検索のたびに差分同期する: query で全ページの last_edited_time を取り、変わったページだけ
Markdown エンドポイントで読み直す。変更が無ければ API は query の1〜2回で済む。

使い方:
    python notion_grep.py --data-source-id <ds> 語 [語 ...] [--where 列=値]... [--limit 10]
                          [--snippets 2] [--context 40] [--no-sync]
        → 全部の語を含むページ（タイトルか本文）を、語の出現数の多い順に出す。1ページにつき
          「日付<TAB>タイトル<TAB>select 列の値<TAB>id<TAB>N件」の1行と、2字下げの抜粋を最大 --snippets 行
          続きは notion_md.py read --page-id <id> で最新を読む
    python notion_grep.py --data-source-id <ds> --sync-only [--full]
        → 同期だけ行う。--full はキャッシュを捨てて全件読み直す

--data-source-id は `env:変数名` と書くと環境変数から読む（例 env:NOTION_BRAIN_DS）。未設定なら終了2で、
キャッシュも作らない。語は NFKC で正規化し大文字小文字を区別しない。--where は select / multi_select は
一致、それ以外は部分一致でキャッシュ上のプロパティを絞る。

キャッシュの置き場: 環境変数 NOTION_GREP_CACHE があればそこ。無ければ Windows は
%LOCALAPPDATA%\\notion-grep、それ以外は ~/.cache/notion-grep。その下の <データソースID>/ に
index.json とページごとの <id>.md を置く。

環境変数: NOTION_TOKEN（必須。--no-sync のときは不要）、NOTION_GREP_CACHE（任意）

終了コード: 0=成功（該当なしを含む）/ 1=API エラー / 2=引数・トークン・キャッシュの不備
"""
import argparse
import datetime
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import notion_md

INDEX_VERSION = 1
# last_edited_time は分単位に丸められる。前回の同期の少し前以降に編集されたページは、
# 時刻が同じでも読み直す（同じ分の中での2回目の編集と、PC の時計のずれで取りこぼさないため）
RECENT_MARGIN_SEC = 300
# Notion の Markdown が使うタグだけを外す。`<vector>` や `0 < x` を消すと、その語で見つからなくなる
TAG = re.compile(r"(?<!\\)</?(?:callout|toggle|details|summary|table|colgroup|col|tr|t[dh]|[uo]l|li|p|br|span|columns?|page|database|"
                 r"data-source|mention-[a-z-]+|file|image|img|video|audio|pdf|embed|bookmark|synced[a-z_-]*|table_of_contents|"
                 r"empty-block|unknown|h[1-6]|u)\b[^>]*>")
# Notion の Markdown は `[` `_` などを `\[` `\_` とエスケープして返す。探すときも見せるときも外す
ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|<>~$])")


def die(msg):
    notion_md.die(msg)


# ---------- キャッシュ ----------

def cache_root():
    env = os.environ.get("NOTION_GREP_CACHE", "").strip()
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "notion-grep"
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "notion-grep"


def safe_id(s):
    if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", s or ""):
        die("ID の形がおかしい: {}".format(s))
    return s


def load_index(folder, ds):
    p = folder / "index.json"
    if not p.exists():
        return {"version": INDEX_VERSION, "data_source_id": ds, "synced_at": None, "pages": {}}
    try:
        idx = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("WARN: index.json を読めないので全件読み直します（{}）".format(e), file=sys.stderr)
        return {"version": INDEX_VERSION, "data_source_id": ds, "synced_at": None, "pages": {}}
    if idx.get("version") != INDEX_VERSION or idx.get("data_source_id") != ds:
        return {"version": INDEX_VERSION, "data_source_id": ds, "synced_at": None, "pages": {}}
    return idx


def write_atomic(path, text):
    # 2つの検索が同時に走っても一時ファイルがぶつからないよう、プロセス番号を付ける
    tmp = path.with_name("{}.{}.tmp".format(path.name, os.getpid()))
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_index(folder, idx):
    write_atomic(folder / "index.json", json.dumps(idx, ensure_ascii=False, indent=1))


# ---------- 同期 ----------

def parse_time(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def all_pages(ds):
    """データソースの全ページ（アーカイブ済みは返らない）をページ送りで集める。"""
    out, cursor = [], None
    while True:
        payload = {"page_size": 100, "sorts": [{"timestamp": "last_edited_time", "direction": "descending"}]}
        if cursor:
            payload["start_cursor"] = cursor
        res = notion_md.request("POST", "/v1/data_sources/{}/query".format(ds), payload)
        out.extend(r for r in res.get("results", []) if r.get("object", "page") == "page")
        if not res.get("has_more"):
            return out
        cursor = res.get("next_cursor")


def meta_of(page, tp, dates, selects):
    pr = page.get("properties", {})
    props = {k: notion_md.plain(v) for k, v in pr.items()}
    d = (props.get(dates[0]) if dates else "") or page.get("created_time", "")[:10]
    return {
        "title": props.get(tp, ""),
        "date": d[:10],
        "selects": ",".join(props[k] for k in selects if props.get(k)),
        "props": props,
        "last_edited_time": page.get("last_edited_time", ""),
        "url": page.get("url", ""),
    }


def sync(folder, ds, full=False):
    folder.mkdir(parents=True, exist_ok=True)
    idx = load_index(folder, ds)
    if full:
        idx["pages"] = {}
    schema = notion_md.get_schema(ds)
    tp = notion_md.title_prop_name(schema)
    dates = [k for k, p in schema.items() if p["type"] == "date"]
    selects = [k for k, p in schema.items() if p["type"] == "select"]

    started = datetime.datetime.now(datetime.timezone.utc)
    last = parse_time(idx["synced_at"]) if idx.get("synced_at") else None
    pages = all_pages(ds)
    alive = set()
    updated, failed = 0, []
    try:
        for page in pages:
            pid = safe_id(page["id"])
            alive.add(pid)
            meta = meta_of(page, tp, dates, selects)
            old = idx["pages"].get(pid)
            edited = meta["last_edited_time"]
            recent = last is not None and edited and \
                parse_time(edited) >= last - datetime.timedelta(seconds=RECENT_MARGIN_SEC)
            if old and old.get("last_edited_time") == edited and not recent and (folder / (pid + ".md")).exists():
                old.update({k: meta[k] for k in ("title", "date", "selects", "props", "url")})
                continue
            try:
                body = read_body(pid, meta)
            except SystemExit:  # この1ページだけ飛ばす。時刻を消しておき、次の同期で読み直す
                if old:
                    old["last_edited_time"] = ""
                failed.append(meta["title"])
                if len(failed) == 3:
                    raise
                continue
            write_atomic(folder / (pid + ".md"), body)
            idx["pages"][pid] = meta
            updated += 1
            if updated % 10 == 0:
                save_index(folder, idx)
    finally:
        # 途中で API エラー（終了1）になっても、読めた分は次回に生かす
        save_index(folder, idx)
    removed = [pid for pid in list(idx["pages"]) if pid not in alive]
    for pid in removed:
        idx["pages"].pop(pid, None)
        try:
            (folder / (pid + ".md")).unlink()
        except FileNotFoundError:
            pass
    idx["synced_at"] = started.isoformat()
    idx["types"] = {k: p["type"] for k, p in schema.items()}
    save_index(folder, idx)
    if failed:
        print("WARN: 読めなかったページ {} 件（前の写しがあればそれで探す）: {}".format(len(failed), " / ".join(failed)), file=sys.stderr)
    if updated or removed:
        print("SYNC: 読み直し {} / 削除 {} / 計 {}".format(updated, len(removed), len(idx["pages"])), file=sys.stderr)
    return idx


def read_body(pid, meta):
    res = notion_md.request("GET", "/v1/pages/{}/markdown?markdown_version={}".format(pid, notion_md.MD_VERSION))
    meta["truncated"] = bool(res.get("truncated"))
    return res.get("markdown", "")


# ---------- 検索 ----------

def norm(s):
    return unicodedata.normalize("NFKC", s).casefold()


def text_lines(body):
    """表示用の行。HTML 風のタグを外し、空行を捨てる。"""
    out = []
    for line in body.splitlines():
        t = re.sub(r"\s+", " ", ESCAPE.sub(r"\1", TAG.sub(" ", line))).strip()
        if t and t not in ("-", "|", "---"):
            out.append(unicodedata.normalize("NFKC", t))
    return out


def snippet(line, terms, context):
    low = line.casefold()
    pos = min((low.find(t) for t in terms if t in low), default=0)
    start = max(0, pos - context)
    end = min(len(line), pos + context + max(len(t) for t in terms))
    return ("…" if start > 0 else "") + line[start:end] + ("…" if end < len(line) else "")


def where_ok(meta, wheres, types):
    for k, v in wheres:
        if k not in meta["props"]:
            die("列 '{}' はありません。ある列: {}".format(k, ", ".join(meta["props"])))
        have = meta["props"][k]
        exact = types.get(k) in ("select", "multi_select")
        if v not in [x.strip() for x in have.split(",")] and (exact or v not in have):
            return False
    return True


def search(folder, idx, terms, wheres, limit, n_snip, context):
    terms = [norm(t) for t in terms if t.strip()]
    if not terms:
        die("検索語がありません")
    hits = []
    for pid, meta in idx["pages"].items():
        if wheres and not where_ok(meta, wheres, idx.get("types", {})):
            continue
        try:
            body = (folder / (pid + ".md")).read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        lines = text_lines(body)
        title = norm(meta["title"])
        whole = title + "\n" + "\n".join(norm(x) for x in lines)
        if not all(t in whole for t in terms):
            continue
        count = sum(whole.count(t) for t in terms)
        scored = []
        for i, line in enumerate(lines):
            low = line.casefold()
            k = sum(1 for t in terms if t in low)
            if k:
                scored.append((-k, i, line))
        scored.sort()
        snips = [snippet(line, terms, context) for _, _, line in scored[:n_snip]]
        hits.append((count, meta["date"], pid, meta, snips))
    # 出現数の多い順、同数なら日付の新しい順
    hits.sort(key=lambda h: h[1], reverse=True)
    hits.sort(key=lambda h: h[0], reverse=True)
    if not hits:
        print("該当なし")
        return
    for count, d, pid, meta, snips in hits[:limit]:
        mark = "（本文が途中まで）" if meta.get("truncated") else ""
        print("\t".join([d, meta["title"] + mark, meta["selects"], pid, "{}件".format(count)]))
        for s in snips:
            print("  " + s)
    if len(hits) > limit:
        print("… 他 {} ページ（--limit で増やせる）".format(len(hits) - limit))


def main():
    ap = argparse.ArgumentParser(description="Notion のデータソースを本文まで全文検索する")
    ap.add_argument("--data-source-id", required=True)
    ap.add_argument("terms", nargs="*")
    ap.add_argument("--where", action="append", default=[])
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--snippets", type=int, default=2)
    ap.add_argument("--context", type=int, default=40)
    ap.add_argument("--no-sync", action="store_true", help="API を呼ばずキャッシュだけで探す")
    ap.add_argument("--sync-only", action="store_true")
    ap.add_argument("--full", action="store_true", help="キャッシュを捨てて全件読み直す")
    a = ap.parse_args()

    ds = notion_md.ds_id(a.data_source_id)
    safe_id(ds)
    if a.no_sync and (a.sync_only or a.full):
        die("--no-sync と --sync-only / --full は同時に使えません")
    if not a.sync_only and not a.terms:
        die("検索語を1つ以上指定してください（同期だけなら --sync-only）")
    folder = cache_root() / ds
    if a.no_sync:
        if not (folder / "index.json").exists():
            die("キャッシュがありません。--no-sync を外して一度同期してください")
        idx = load_index(folder, ds)
    else:
        idx = sync(folder, ds, full=a.full)
    if a.sync_only:
        print("synced\t{}\t{}".format(len(idx["pages"]), folder))
        return
    search(folder, idx, a.terms, notion_md.parse_sets(a.where), a.limit, a.snippets, a.context)


if __name__ == "__main__":
    main()
