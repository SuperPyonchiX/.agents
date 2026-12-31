"""diff_deck.py — 2つの .pptx をスライドごと・図形ごとに突き合わせ、違いを一覧にする。

既存デッキを更新するときに使う（SKILL.md「既存デッキを更新する」）。
    手直しの取り込み: python diff_deck.py out/deck.pptx 手直し版.pptx --src build_deck.py --json diff.json
        build_deck.py から作り直した基準と、ユーザーが PowerPoint で直した版の違いを出す。
        違いを build_deck.py に反映して作り直し、もう一度流して違いが 0 件（か、捨てると決めた分だけ）になれば取り込み完了。
    意図しない変更の検出: python diff_deck.py out/deck.prev.pptx out/deck.pptx --allow 3,5 --allow-deleted 4
        更新前と更新後を比べ、--allow に無いスライドの変更を UNEXPECTED として出す。
    pptx しか無いとき: python diff_deck.py --dump 受け取った.pptx [--out from_pptx.md]
        スライドごとのタイトル・図中の文字・ノートを Markdown に書き出す（構成案の下書きに使う）。

突き合わせ方:
    スライド: タイトル（図形名 TITLE。無ければ最初の文字）の並びを最長一致で揃える。
              タイトルが変わったスライドは、前後の一致に挟まれた位置で対にする。
    図形:     図形名と、同じ名前の中での出現順で対にする。残りは図形 ID が同じなら対にし、
              さらに残りは文字が同じ（画像どうし）で位置が 0.15 インチ以内なら対にする。
              build_deck.py が付ける名前（TITLE・T:・B:・L:・F:）は作り直しても同じになる。
              PowerPoint で描き足した図形は「テキスト ボックス 5」などの名前になり、SHAPE_ADDED で出る。

出る違い:
    SLIDE_ADDED / SLIDE_DELETED / SLIDE_MOVED   スライドの追加・削除・並べ替え
    TEXT      図形の文字（表はセルを | でつないだもの）
    BREAK     文字は同じで、比べる側にだけ段落の中の改行がある。基準の側にだけある改行は、作り直したときに自動で入った
              もの（textmetrics.tidy）なので違いに数えない
    NOTES     ノート
    MOVED     位置（--tol インチを超えたとき。既定 0.02）
    RESIZED   大きさ（同上）
    FILL / LINE   塗り・線の色（「テーマ:ACCENT_2」は PowerPoint の色の一覧から選んだ色、GRADIENT などは単色でない塗り）
    FORMAT    文字は同じで、文字の大きさ・太字・色が違う
    LOOK      上のほかの見た目（画像の差し替えと切り抜き・リンク先・矢印の向き・回転と反転・非表示・線の太さと破線・
              図形の形・影などの効果の有無・文字揃え・斜体・下線・書体・表の列幅と行高・表のセルの書式）
    COMMENT   比べる側に付いたコメント（返信を含む）
    ORDER     図形の重なり順
    SLIDE_LOOK  スライドの背景・非表示・画面切り替え・アニメーションの有無
    SHAPE_ADDED / SHAPE_DELETED   図形の追加・削除（画像・グラフなどもここ。--extract を付けると足された画像を書き出す）
    ページ番号（図形名 PAGE）の文字は比べない。枚数が変わると全スライドで変わるため
    UNEXPECTED  --allow を付けたとき、許したスライド以外に違いがある（上のどれかに重ねて出る。BREAK だけなら付かない）

終了コード:
    0 = 違いなし（--allow を付けたときは、許したスライドの外に違いなし）
    1 = 違いあり（--allow を付けたときは、許したスライドの外に違いあり）
    2 = 実行できない（python-pptx が無い・pptx が読めない・引数の誤り）
"""
import argparse
import bisect
import difflib
import hashlib
import json
import os
import re
import sys
from types import SimpleNamespace

try:
    from lxml import etree
    from pptx import Presentation
except ImportError as e:
    print(f"python-pptx が読み込めない（{e}）。`pip install python-pptx` で導入してから再実行する。",
          file=sys.stderr)
    sys.exit(2)

EMU_IN = 914400
NEAR = 0.15   # 名前の違う図形を同じ物とみなす位置の近さ（インチ）


def _inch(v):
    return round((v or 0) / EMU_IN, 3)


def _rgb(fmt):
    """塗り・線の色。単色は 6 桁の HEX、テーマの色は「テーマ:名前」、グラデーションなどは種類の名前、塗りなしは None。"""
    try:
        if fmt.type is None or int(fmt.type) == 5:      # 5 = 塗りなし
            return None
        if int(fmt.type) != 1:
            return fmt.type.name
        c = fmt.fore_color
        return str(c.rgb) if int(c.type) == 1 else f"テーマ:{c.theme_color.name}"
    except Exception:
        return None


def _text(shp):
    if getattr(shp, "has_text_frame", False) and shp.has_text_frame:
        return shp.text_frame.text
    if getattr(shp, "has_table", False) and shp.has_table:
        rows = []
        for r in shp.table.rows:
            rows.append(" | ".join(c.text for c in r.cells))
        return "\n".join(rows)
    return None


def _plain(t):
    """段落の中の改行を取る。英語の語の間の改行は空白に戻す。"""
    return re.sub(r"(?<=[!-~])(?<![/_-])\v(?=[!-~])", " ", t or "").replace("\v", "")


def _gaps(t):
    """[(字, その前にある空白と段落の中の改行), ...]"""
    out, gap = [], ""
    for ch in (t or "") + "\0":
        if ch in " \v":
            gap += ch
        else:
            out.append((ch, gap))
            gap = ""
    return out


def _text_change(old, new):
    """文字の違いの種類。None = 同じ（基準にだけある改行も）、"BREAK" = 比べる側にだけ改行がある、"TEXT" = 文字が違う。"""
    a, b = _gaps(old), _gaps(new)
    if [c for c, _ in a] != [c for c, _ in b]:
        return "TEXT"
    diff = [(p, q) for (_, p), (_, q) in zip(a, b) if p != q]
    if any("\v" not in p + q for p, q in diff):      # 空白を足した・消した
        return "TEXT"
    return "BREAK" if any("\v" not in p for p, q in diff) else None


def _runsig(shp):
    """文字の見た目の要約（大きさ・太字・色を連の順に）。"""
    if not (getattr(shp, "has_text_frame", False) and shp.has_text_frame):
        return []
    sig = []
    for p in shp.text_frame.paragraphs:
        for r in p.runs:
            f = r.font
            try:
                col = str(f.color.rgb) if f.color and f.color.type is not None else None
            except Exception:
                col = None
            t, n = (f.size.pt if f.size else None, f.bold, col), len(r.text.replace(" ", ""))
            if sig and sig[-1][0] == t:   # PowerPoint は保存時に同じ書式の連をまとめるので、続く同じ書式は1つに数える
                sig[-1][1] += n
            else:
                sig.append([t, n])
    return sig


def _tag(el):
    return str(el.tag).rsplit("}", 1)[-1]


def _look(shp):
    """文字・位置・色のほかの見た目を {項目: 値} で返す。書かれていない項目は既定値にそろえる。"""
    el = shp._element
    first = lambda path: next(iter(el.xpath(path)), None)  # noqa: E731
    out = {}
    xf = first("./p:spPr/a:xfrm") if _tag(el) != "graphicFrame" else None
    if xf is not None:
        out["回転"] = round(int(xf.get("rot") or 0) / 60000, 1) % 360
        out["反転"] = [xf.get("flipH") in ("1", "true"), xf.get("flipV") in ("1", "true")]
    nv = first("./*/p:cNvPr")
    out["非表示"] = nv is not None and nv.get("hidden") in ("1", "true")
    geom = first("./p:spPr/a:prstGeom")
    out["形"] = geom.get("prst") if geom is not None else None
    ln = first("./p:spPr/a:ln")
    if ln is not None and not ln.xpath("./a:noFill"):
        out["線の太さ"] = round(int(ln.get("w") or 9525) / 12700, 2)
        dash = next(iter(ln.xpath("./a:prstDash")), None)
        out["破線"] = (dash.get("val") if dash is not None else None) or "solid"
        out["矢印"] = [next((e.get("type") or "none" for e in ln.xpath(f"./a:{end}")), "none") for end in ("headEnd", "tailEnd")]
    out["効果"] = sorted(_tag(e) for e in el.xpath("./p:spPr/a:effectLst/*"))
    links = []
    for h in el.xpath("./*/p:cNvPr/a:hlinkClick | ./p:txBody//a:hlinkClick"):
        rid = h.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        try:
            links.append(str(shp.part.rels[rid].target_ref).rstrip("/") if rid else h.get("action") or "")
        except KeyError:
            links.append("?")
    out["リンク先"] = [x for i, x in enumerate(links) if i == 0 or links[i - 1] != x]   # 連が分かれて同じリンクが続くのは1つに数える
    if (shp.has_text_frame if hasattr(shp, "has_text_frame") else False) and shp.text_frame.text.strip():
        out["文字揃え"] = [next((q.get("algn") for q in p.xpath("./a:pPr")), None) or "l" for p in el.xpath("./p:txBody/a:p[a:r]")]
        out["文字の上下"] = next((b.get("anchor") for b in el.xpath("./p:txBody/a:bodyPr")), None) or "t"
        for name, path in (("斜体と下線", "i u"), ("書体", "face")):
            sig = []
            for r in el.xpath("./p:txBody/a:p/a:r[a:t]"):
                if path == "face" and not "".join(r.xpath("./a:t/text()")).strip("_"):
                    continue                 # _ だけ書体を替えるのは slidekit の自動の処理
                rp = next(iter(r.xpath("./a:rPr")), None)
                if path == "face":
                    v = [next((f.get("typeface") for f in rp.xpath(f"./a:{t}")), None) if rp is not None else None for t in ("latin", "ea")]
                else:
                    v = [rp is not None and rp.get("i") in ("1", "true"), (rp.get("u") if rp is not None else None) or "none"]
                if not sig or sig[-1] != v:
                    sig.append(v)
            out[name] = sig
    if getattr(shp, "has_table", False) and shp.has_table:
        tbl = shp.table
        out["表の列幅と行高"] = [[round(_inch(c.width), 2) for c in tbl.columns], [round(_inch(r.height), 2) for r in tbl.rows]]
        out["表のセルの書式"] = [[_rgb(c.fill), _runsig(SimpleNamespace(has_text_frame=True, text_frame=c.text_frame))] for r in tbl.rows for c in r.cells]
    if _tag(el) == "pic":
        try:
            out["画像"] = hashlib.sha256(shp.image.blob).hexdigest()[:12]
        except Exception:
            out["画像"] = None
        crop = first("./p:blipFill/a:srcRect")
        out["切り抜き"] = [int(crop.get(s) or 0) // 100 if crop is not None else 0 for s in "ltrb"]
    return out


def _slide_look(sl):
    el = sl._element
    bg = el.xpath("./p:cSld/p:bg")
    kinds = [_tag(e) for e in bg[0].iter() if _tag(e) in ("solidFill", "gradFill", "blipFill", "pattFill", "bgRef")] if bg else []
    return {"非表示": el.get("show") in ("0", "false"),
            "背景": kinds + ([e.get("val") for e in bg[0].iter() if _tag(e) in ("srgbClr", "schemeClr")] if bg else []),
            "画面切り替え": sorted({_tag(c) for t in el.iter() if _tag(t) == "transition" for c in t} | {"あり" for t in el.iter() if _tag(t) == "transition"}),
            "アニメーション": sum(_tag(e) == "spTgt" for e in el.iter())}


def _out_of_order(pairs):
    """重なり順が変わった図形の名前。両方で順番が保たれている最長の並びに入らないもの。"""
    seq = sorted(pairs, key=lambda t: t[0]["z"])
    z = [q["z"] for _, q in seq]
    if z == sorted(z):
        return []
    tails, idx, back = [], [], [-1] * len(z)
    for i, v in enumerate(z):
        k = bisect.bisect_left(tails, v)
        tails[k:k + 1], idx[k:k + 1] = [v], [i]
        back[i] = idx[k - 1] if k else -1
    keep, i = set(), idx[-1]
    while i >= 0:
        keep.add(i)
        i = back[i]
    return [p["name"] for i, (p, _) in enumerate(seq) if i not in keep]


def _to_slide(g, at):
    """グループの中の座標をスライドの座標に直す関数を作る（PowerPoint は中の座標を据え置き、枠だけを動かす）。"""
    xf = next(iter(g._element.xpath("./p:grpSpPr/a:xfrm")), None)
    v = {k: [int(e.get(n)) for n in names] for k, names in (("off", "xy"), ("ext", ("cx", "cy")), ("chOff", "xy"), ("chExt", ("cx", "cy")))
         for e in (xf.xpath(f"./a:{k}") if xf is not None else ())}
    if len(v) < 4 or not all(v["chExt"]):
        return at
    sx, sy = (v["ext"][i] / v["chExt"][i] for i in (0, 1))
    return lambda x, y, w, h: at(v["off"][0] + (x - v["chOff"][0]) * sx, v["off"][1] + (y - v["chOff"][1]) * sy, w * sx, h * sy)


def _walk(shapes, out, at=lambda *v: v):
    for shp in shapes:
        kind = str(shp.shape_type).split(".")[-1].split(" ")[0] if shp.shape_type is not None else "SHAPE"
        rec = {
            "name": shp.name, "id": shp.shape_id, "kind": kind,
            **dict(zip("xywh", map(_inch, at(*(v or 0 for v in (shp.left, shp.top, shp.width, shp.height)))))),
            "text": _text(shp), "runs": _runsig(shp), "fill": None, "line": None, "look": _look(shp), "z": len(out),
        }
        try:
            rec["fill"] = _rgb(shp.fill)
        except Exception:
            pass
        try:
            rec["line"] = _rgb(shp.line.fill)
        except Exception:
            pass
        if kind == "PICTURE":
            try:
                rec["_img"] = (shp.image.blob, shp.image.ext)
            except Exception:
                pass
        out.append(rec)
        if kind == "GROUP":
            _walk(shp.shapes, out, _to_slide(shp, at))
    return out


def _comments(sl):
    """PowerPoint のコメント（返信を含む）の文字。新旧どちらの保存形も読む。"""
    out = []
    for rel in sl.part.rels.values():
        if rel.reltype.endswith("/relationships/comments") and not rel.is_external:
            for cm in etree.fromstring(rel.target_part.blob):
                out.append("".join(e.text or "" for e in cm.iter() if _tag(e) in ("t", "text")))
    return out


def _alternate(sl, z):
    """python-pptx の shapes に出てこない図形（手書き・数式・3D モデル・新しい種類のグラフなど）。"""
    out = []
    for el in sl.shapes._spTree.iterchildren():
        if _tag(el) != "AlternateContent":
            continue
        nv = next((e for e in el.iter() if _tag(e) == "cNvPr"), None)
        off, ext = (next((e for e in el.iter() if _tag(e) == n and e.get(k)), None) for n, k in (("off", "x"), ("ext", "cx")))
        box = [int(e.get(k)) if e is not None else 0 for e, k in ((off, "x"), (off, "y"), (ext, "cx"), (ext, "cy"))]
        out.append({"name": nv.get("name") if nv is not None else "?", "id": int(nv.get("id")) if nv is not None else 0, "kind": "手書き・数式など",
                    **dict(zip("xywh", map(_inch, box))), "text": "", "runs": [], "fill": None, "line": None, "look": {}, "z": z + len(out)})
    return out


def load(path):
    prs = Presentation(path)
    slides = []
    for i, sl in enumerate(prs.slides, 1):
        shapes = _walk(sl.shapes, [])
        shapes += _alternate(sl, len(shapes))
        title = next((s["text"] for s in shapes if s["name"] == "TITLE" and s["text"]), None)
        if title is None:
            title = next((s["text"] for s in shapes if s["text"]), "")
        nf = sl.notes_slide.notes_text_frame if sl.has_notes_slide else None      # ノートの本文枠だけ消されていることがある
        notes = nf.text if nf is not None else ""
        slides.append({"index": i, "title": _plain(title).strip(), "key": re.sub(r"[ \v]", "", title or ""),
                       "shapes": shapes, "notes": notes, "look": _slide_look(sl), "comments": _comments(sl)})
    return slides


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


# ---- スライドの対応づけ -------------------------------------------------------
def align_slides(a, b):
    """[(base_slide or None, edited_slide or None)] を返す。"""
    ta = [s["key"] for s in a]
    tb = [s["key"] for s in b]
    pairs, dels, adds = [], [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if op == "equal" or op == "replace":
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                pairs.append((a[i1 + k], b[j1 + k]))
            dels += a[i1 + n:i2]
            adds += b[j1 + n:j2]
        elif op == "delete":
            dels += a[i1:i2]
        elif op == "insert":
            adds += b[j1:j2]
    # 削除と追加でタイトルが同じものは並べ替え
    moved = []
    for d in list(dels):
        hit = next((x for x in adds if x["key"] and x["key"] == d["key"]), None)
        if hit:
            dels.remove(d)
            adds.remove(hit)
            moved.append((d, hit))
    out = [(p, q, False) for p, q in pairs] + [(p, q, True) for p, q in moved]
    out += [(d, None, False) for d in dels] + [(None, x, False) for x in adds]
    out.sort(key=lambda t: (t[1]["index"] if t[1] else t[0]["index"] - 0.5))
    return out


# ---- 図形の対応づけと比較 -----------------------------------------------------
def _keyed(shapes, base=None):
    """{(名前, 番号): 図形}。番号は同じ名前の中での出現順。base を渡すと、文字と位置の合う相手がある図形は、その番号を先に取る
    （同じ名前が並ぶ中の1つを消したときに、後ろが1つずつずれて対にならないように）。"""
    out, rest, left = {}, [], dict(base or {})
    for s in shapes:
        k = next((k for k, o in left.items() if k[0] == s["name"] and o["text"] == s["text"]
                  and abs(o["x"] - s["x"]) <= NEAR and abs(o["y"] - s["y"]) <= NEAR), None)
        if k:
            out[k] = s
            del left[k]
        else:
            rest.append(s)
    for s in rest:
        k = next((k for k in left if k[0] == s["name"]), None)
        if k is None:
            k = (s["name"], 1 + max((n for m, n in [*out, *(base or {})] if m == s["name"]), default=-1))
        out[k] = s
        left.pop(k, None)
    return out


def _clip(t, n=60):
    t = (t or "").replace("\v", "\\v").replace("\n", "⏎")      # \v は段落の中の改行（Shift+Enter と、自動で入った改行）
    return t if len(t) <= n else t[:n] + "…"


def _src_lines(src_lines, old):
    """build_deck.py で、変更前の文字が書かれていそうな行番号を返す。"""
    if not src_lines or not old:
        return []
    frags = [f.strip() for f in re.split(r"[\n\v|]", old) if f.strip()]
    if not frags:
        return []
    frag = max(frags, key=len)[:14]
    hits = []
    for n, line in enumerate(src_lines, 1):
        plain = re.sub(r"\[\[|\]\]|\{\{|\}\}", "", line).replace("\\n", "")
        if frag in plain:
            hits.append(n)
    return hits[:5]


def diff_slide(a, b, tol, src_lines):
    ch = []
    ka = _keyed(a["shapes"])
    kb = _keyed(b["shapes"], ka)
    only_a = [k for k in ka if k not in kb]
    only_b = [k for k in kb if k not in ka]
    pairs = [(ka[k], kb[k]) for k in ka if k in kb]
    # 名前で対にならなかったものを図形 ID で対にする（PowerPoint で名前を変えた場合）
    by_id_b = {kb[k]["id"]: k for k in only_b}
    for k in list(only_a):
        kk = by_id_b.get(ka[k]["id"])
        if kk is not None and ka[k]["kind"] == kb[kk]["kind"]:
            pairs.append((ka[k], kb[kk]))
            only_a.remove(k)
            only_b.remove(kk)
            del by_id_b[ka[k]["id"]]
    # まだ残るものは、文字が同じ（画像は種類が同じ）で位置が近ければ対にする。
    # 手で足した図形を build_deck.py に描き直すと名前が変わるため（取り込み後の再比較で 0 件にできるように）
    for k in list(only_a):
        p = ka[k]
        for kk in only_b:
            q = kb[kk]
            same = (p["text"] or "").strip() and _text_change(p["text"], q["text"]) != "TEXT" or (p["kind"] == q["kind"] == "PICTURE")
            if same and abs(p["x"] - q["x"]) <= NEAR and abs(p["y"] - q["y"]) <= NEAR:
                pairs.append((p, q))
                only_a.remove(k)
                only_b.remove(kk)
                break
    for p, q in pairs:
        name = p["name"] if p["name"] == q["name"] else f"{p['name']}→{q['name']}"
        t = _text_change(p["text"], q["text"])
        if not p["name"] == q["name"] == "PAGE":   # ページ番号（i / n）は枚数が変わると全スライドで変わる。finish() が付け直すので比べない
            if t:
                ch.append({"type": t, "shape": name, "old": p["text"], "new": q["text"],
                           "src_lines": _src_lines(src_lines, p["text"])})
            if t != "TEXT" and p["runs"] != q["runs"]:
                ch.append({"type": "FORMAT", "shape": name, "text": p["text"]})
        if abs(p["x"] - q["x"]) > tol or abs(p["y"] - q["y"]) > tol:
            ch.append({"type": "MOVED", "shape": name, "old": [p["x"], p["y"]], "new": [q["x"], q["y"]]})
        if abs(p["w"] - q["w"]) > tol or abs(p["h"] - q["h"]) > tol:
            ch.append({"type": "RESIZED", "shape": name, "old": [p["w"], p["h"]], "new": [q["w"], q["h"]]})
        if p["fill"] != q["fill"]:
            ch.append({"type": "FILL", "shape": name, "old": p["fill"], "new": q["fill"]})
        if p["line"] != q["line"]:
            ch.append({"type": "LINE", "shape": name, "old": p["line"], "new": q["line"]})
        for item in sorted(set(p["look"]) & set(q["look"])):      # 線や文字の有無が変わったときは LINE・TEXT で出る
            if p["look"][item] != q["look"][item] and not (t == "TEXT" and item in ("文字揃え", "斜体と下線", "書体", "リンク先")
                                                           and len(p["look"][item]) != len(q["look"][item])):
                ch.append({"type": "LOOK", "shape": name, "item": item, "old": p["look"][item], "new": q["look"][item]})
                if item == "画像" and q.get("_img"):
                    ch[-1]["_img"] = q["_img"]
    moved = _out_of_order([t for t in pairs if t[0]["name"] != "PAGE"])   # ページ番号は保存のときに最後に足される
    if moved:
        ch.append({"type": "ORDER", "shapes": moved})
    for item, old in a["look"].items():
        if old != b["look"][item]:
            ch.append({"type": "SLIDE_LOOK", "item": item, "old": old, "new": b["look"][item]})
    for k in only_a:
        s = ka[k]
        ch.append({"type": "SHAPE_DELETED", "shape": s["name"], "kind": s["kind"], "text": s["text"],
                   "src_lines": _src_lines(src_lines, s["text"])})
    for k in only_b:
        s = kb[k]
        c = {"type": "SHAPE_ADDED", "shape": s["name"], "kind": s["kind"], "text": s["text"],
             "at": [s["x"], s["y"], s["w"], s["h"]]}
        if s.get("_img"):
            c["_img"] = s["_img"]
        ch.append(c)
    ch += [{"type": "COMMENT", "new": x} for x in b["comments"] if x not in a["comments"]]
    if (a["notes"] or "").strip() != (b["notes"] or "").strip():
        ch.append({"type": "NOTES", "old": a["notes"], "new": b["notes"],
                   "src_lines": _src_lines(src_lines, a["notes"])})
    return ch


def _parse_list(s):
    if not s:
        return set()
    try:
        return {int(x) for x in s.split(",") if x.strip()}
    except ValueError:
        raise SystemExit(2)


def run_diff(args):
    for p in (args.base, args.edited):
        if not os.path.isfile(p):
            print(f"ファイルが無い: {p}", file=sys.stderr)
            return 2
    try:
        a, b = load(args.base), load(args.edited)
    except Exception as e:  # 壊れた pptx・pptx 以外
        print(f"pptx を読めない（{e}）", file=sys.stderr)
        return 2
    src_lines = None
    if args.src:
        if not os.path.isfile(args.src):
            print(f"--src のファイルが無い: {args.src}", file=sys.stderr)
            return 2
        with open(args.src, encoding="utf-8") as f:
            src_lines = f.read().splitlines()
    try:
        allow, allow_del = _parse_list(args.allow), _parse_list(args.allow_deleted)
    except SystemExit:
        print("--allow / --allow-deleted はスライド番号をカンマ区切りで書く（例 3,5）", file=sys.stderr)
        return 2
    use_allow = args.allow is not None or args.allow_deleted is not None

    slides, counts, unexpected = [], {}, 0
    for p, q, moved in align_slides(a, b):
        if p is None:
            changes = [{"type": "SLIDE_ADDED"}]
        elif q is None:
            changes = [{"type": "SLIDE_DELETED"}]
        else:
            changes = diff_slide(p, q, args.tol, src_lines)
            if moved:
                changes.insert(0, {"type": "SLIDE_MOVED", "old": p["index"], "new": q["index"]})
        if not changes:
            continue
        entry = {"base_index": p["index"] if p else None, "edited_index": q["index"] if q else None,
                 "title": (q or p)["title"], "changes": changes}
        if use_allow:
            ok = ((q is not None and q["index"] in allow) or (q is None and p["index"] in allow_del)
                  or all(c["type"] == "BREAK" for c in changes))
            entry["unexpected"] = not ok
            if not ok:
                unexpected += 1
        for c in changes:
            counts[c["type"]] = counts.get(c["type"], 0) + 1
        slides.append(entry)

    total = sum(counts.values())
    # 足された画像を書き出す（build_deck.py で s.image(path, x, y, w, h) として描き直すため）
    n_img = 0
    for e in slides:
        for c in e["changes"]:
            img = c.pop("_img", None)
            if img and args.extract:
                os.makedirs(args.extract, exist_ok=True)
                n_img += 1
                path = os.path.join(args.extract, f"added-s{e['edited_index']}-{n_img}.{img[1]}")
                with open(path, "wb") as f:
                    f.write(img[0])
                c["image"] = path
    srcname = os.path.basename(args.src) if args.src else ""
    # ---- 表示 ----
    print(f"基準: {args.base}（{len(a)} 枚）  比較: {args.edited}（{len(b)} 枚）")
    if not slides:
        print("違いなし")
    for e in slides:
        bi = e["base_index"] if e["base_index"] else "-"
        ei = e["edited_index"] if e["edited_index"] else "-"
        mark = "  UNEXPECTED" if e.get("unexpected") else ""
        print(f"\n■ 基準 {bi} ↔ 比較 {ei}「{_clip(e['title'], 40)}」{mark}")
        for c in e["changes"]:
            t = c["type"]
            src = f"  ({srcname} {','.join(map(str, c['src_lines']))} 行)" if c.get("src_lines") else ""
            if t in ("SLIDE_ADDED", "SLIDE_DELETED"):
                print(f"  {t}")
            elif t == "SLIDE_MOVED":
                print(f"  {t} {c['old']} 枚目 → {c['new']} 枚目")
            elif t in ("TEXT", "BREAK", "NOTES"):
                print(f"  {t} {c.get('shape', '')}: 「{_clip(c['old'])}」→「{_clip(c['new'])}」{src}")
            elif t == "COMMENT":
                print(f"  {t}: 「{_clip(c['new'], 200)}」")
            elif t in ("MOVED", "RESIZED"):
                print(f"  {t} {c['shape']}: {c['old']} → {c['new']}")
            elif t in ("FILL", "LINE"):
                print(f"  {t} {c['shape']}: {c['old']} → {c['new']}")
            elif t == "LOOK":
                img = f" 画像 {c['image']}" if c.get("image") else ""
                print(f"  {t} {c['shape']}: {c['item']} {c['old']} → {c['new']}{img}")
            elif t == "SLIDE_LOOK":
                print(f"  {t}: {c['item']} {c['old']} → {c['new']}")
            elif t == "ORDER":
                print(f"  {t}: 重なり順が変わった {'、'.join(c['shapes'][:6])}{' ほか' if len(c['shapes']) > 6 else ''}")
            elif t == "FORMAT":
                print(f"  {t} {c['shape']}: 「{_clip(c['text'])}」の大きさ・太字・色")
            elif t == "SHAPE_ADDED":
                img = f" 画像 {c['image']}" if c.get("image") else ""
                print(f"  {t} {c['shape']}（{c['kind']}）位置 {c['at']} 「{_clip(c['text'])}」{img}")
            elif t == "SHAPE_DELETED":
                print(f"  {t} {c['shape']}（{c['kind']}）「{_clip(c['text'])}」{src}")
    print("\n見ていないもの: グラフと SmartArt の中身、効果とアニメーションの細かい設定、スライドマスター、行間")
    print("件数: " + ("、".join(f"{k} {v}" for k, v in sorted(counts.items())) or "0"))
    if use_allow:
        print(f"許したスライドの外の違い: {unexpected} 枚")

    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"status": "ok", "base": args.base, "edited": args.edited,
                       "sha256": {"base": sha256(args.base), "edited": sha256(args.edited)},
                       "tol": args.tol, "counts": counts, "total": total,
                       "unexpected_slides": unexpected if use_allow else None,
                       "slides": slides}, f, ensure_ascii=False, indent=1)
    if use_allow:
        return 1 if unexpected else 0
    return 1 if total else 0


def run_dump(args):
    if not os.path.isfile(args.dump):
        print(f"ファイルが無い: {args.dump}", file=sys.stderr)
        return 2
    try:
        slides = load(args.dump)
    except Exception as e:
        print(f"pptx を読めない（{e}）", file=sys.stderr)
        return 2
    lines = [f"# {os.path.basename(args.dump)} の中身（{len(slides)} 枚）", ""]
    for s in slides:
        lines.append(f"### {s['index']}. {s['title'].replace(chr(10), ' ')}")
        for shp in s["shapes"]:
            if shp["name"] in ("TITLE", "PAGE") or not (shp["text"] or "").strip():
                continue
            lines.append(f"- {shp['name']}: {_plain(shp['text']).replace(chr(10), ' / ')}")
        kinds = sorted({x["kind"] for x in s["shapes"] if x["kind"] in ("PICTURE", "CHART", "TABLE", "GROUP")})
        if kinds:
            lines.append(f"- （文字以外: {', '.join(kinds)}）")
        if (s["notes"] or "").strip():
            lines.append(f"- ノート: {s['notes'].strip().replace(chr(10), ' / ')}")
        lines.append("")
    text = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"書き出した: {args.out}")
    else:
        sys.stdout.write(text)
    return 0


def main():
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="2つの pptx の違いをスライド・図形ごとに出す")
    ap.add_argument("base", nargs="?", help="基準（build_deck.py から作った / 更新前）")
    ap.add_argument("edited", nargs="?", help="比べる側（手直し版 / 更新後）")
    ap.add_argument("--src", help="build_deck.py。変更前の文字が書かれた行番号を添える")
    ap.add_argument("--json", help="結果を JSON で書き出す")
    ap.add_argument("--tol", type=float, default=0.02, help="位置・大きさの許容差（インチ）")
    ap.add_argument("--allow", help="変わってよいスライド番号（比べる側の番号。カンマ区切り）")
    ap.add_argument("--allow-deleted", help="消えてよいスライド番号（基準の番号）")
    ap.add_argument("--extract", help="足された画像を書き出すフォルダ（例 assets_added）")
    ap.add_argument("--dump", help="この pptx の中身を Markdown で書き出す（比較はしない）")
    ap.add_argument("--out", help="--dump の書き出し先")
    args = ap.parse_args()
    if args.dump:
        return run_dump(args)
    if not (args.base and args.edited):
        ap.print_usage(sys.stderr)
        return 2
    return run_diff(args)


if __name__ == "__main__":
    sys.exit(main())
