#!/usr/bin/env python3
"""spec.json から .drawio を生成する。箱の位置は spec.json に従い、線の経路はこのスクリプトが決める。

モデルに線の経路（折れ点の座標）を決めさせると、箱の突き抜けや線の重なりが起きやすい。
このスクリプトは、箱と枠の見出し帯を避ける直交経路を探し、経由点まで固定して書き出す。
箱の位置は spec.json の at（座標）・near（相対位置）に従い、書かれていなければグリッドで自動に並べる。

使い方:
  python layout_from_spec.py <file.spec.json> -o <file.drawio>

spec.json の最小の形:
  {"name": "ページ名", "layout": "free",
   "nodes": [{"id": "a", "label": "A", "at": [0, 0]},
             {"id": "b", "label": "B", "near": {"right_of": "a"}}],
   "edges": [{"from": "a", "to": "b", "label": "要求"}]}
  キーの一覧（groups・shape・style・class・pos・order・from_side・via など）は
  ../references/spec-format.md にある。

終了コード: 0 = 生成した / 1 = 経路が見つからない線がある（生成はする。該当線は直線で引く） /
          2 = 引数の誤り・spec.json が読めない・参照先の無い id・at/near の誤り
依存: 標準ライブラリのみ
"""
import argparse
import heapq
import json
import sys
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, __file__.rsplit("layout_from_spec.py", 1)[0] or ".")
from layout_sequence import sequence_xml  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

SIZES = {
    "process": (140, 60), "decision": (140, 80), "start": (110, 50), "end": (110, 50),
    "document": (140, 70), "database": (110, 80), "external": (140, 60), "actor": (40, 70),
    "note": (140, 60), "text": (160, 30),
    "state": (140, 60), "initial": (30, 30), "final": (30, 30), "choice": (40, 40),
    "class": (160, 60), "entity": (160, 60),
}
# 既定の見た目。値は references/drawio-xml.md の「既定の見た目」と同じにする
LINE = "#404040"
FRAME_STYLE = ("rounded=1;arcSize=6;absoluteArcSize=1;whiteSpace=wrap;html=1;verticalAlign=top;align=left;spacingTop=6;"
               "spacingLeft=12;fontSize=14;fontStyle=1;container=1;collapsible=0;fillColor=#f7f9fc;strokeColor=#a9b8cc;")
LANE_STYLE = ("html=1;fontSize=14;fontStyle=1;fillColor=#eef2f7;swimlaneFillColor=#ffffff;strokeColor=#a9b8cc;collapsible=0;")
EDGE_STYLE = (f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=classic;strokeColor={LINE};strokeWidth=1.5;fontSize=12;"
              "labelBackgroundColor=#ffffff;jumpStyle=arc;jumpSize=10;")
STYLES = {
    "process": "rounded=1;arcSize=16;absoluteArcSize=1;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "decision": "rhombus;whiteSpace=wrap;html=1;fontSize=14;fillColor=#fff2cc;strokeColor=#d6b656;",
    "start": "ellipse;whiteSpace=wrap;html=1;fontSize=14;fillColor=#d5e8d4;strokeColor=#82b366;",
    "end": "ellipse;whiteSpace=wrap;html=1;fontSize=14;fillColor=#d5e8d4;strokeColor=#82b366;",
    "document": "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "database": "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;size=12;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "external": "rounded=0;whiteSpace=wrap;html=1;dashed=1;fontSize=14;fillColor=#f5f5f5;strokeColor=#666666;",
    "actor": f"shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;fontSize=14;strokeColor={LINE};",
    "note": "shape=note;whiteSpace=wrap;html=1;size=14;fontSize=12;fillColor=#fff2cc;strokeColor=#d6b656;",
    "text": "text;html=1;align=center;verticalAlign=middle;fontSize=12;",
    "state": "rounded=1;arcSize=40;whiteSpace=wrap;html=1;fontSize=14;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "initial": f"ellipse;html=1;fillColor={LINE};strokeColor={LINE};",
    "final": f"ellipse;shape=endState;html=1;fillColor={LINE};strokeColor={LINE};",
    "choice": "rhombus;whiteSpace=wrap;html=1;fillColor=#fff2cc;strokeColor=#d6b656;",
    "class": ("swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;"
              "startSize=26;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;"
              "marginBottom=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;"),
    "entity": ("swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;"
               "startSize=26;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;"
               "marginBottom=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;"),
}
ROUND = ("decision", "start", "end", "database", "actor", "initial", "final", "choice")
FIXED = ("actor", "text", "initial", "final", "choice")   # ラベルの長さで幅を広げない形
BRANCH = ("decision", "choice")   # 線が頂点から出る分岐の形
LIST = ("class", "entity")   # 見出しの下に行を積む箱（クラス図・ER図）
ROW_H, SEP_H = 26, 8
ROW_STYLE = ("text;strokeColor=none;fillColor=none;align=left;verticalAlign=top;spacingLeft=4;spacingRight=4;"
             "overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;whiteSpace=wrap;html=1;")
SEP_STYLE = ("line;strokeWidth=1;fillColor=none;align=left;verticalAlign=middle;spacingTop=-1;spacingLeft=3;"
             "spacingRight=3;rotatable=0;labelPosition=right;points=[];portConstraint=eastwest;strokeColor=inherit;")
# どのページでも使える class（styles に同じ名前を書けばそちらが勝つ）
CLASSES = {
    "main": "fillColor=#d5e8d4;strokeColor=#82b366;strokeWidth=2;fontStyle=1;",
    "ng": "fillColor=#f8cecc;strokeColor=#b85450;",
    "ext": "fillColor=#f5f5f5;strokeColor=#666666;dashed=1;",
}
EDGE_CLASSES = {"main": "strokeWidth=2.5;", "ng": "strokeColor=#b85450;fontColor=#b85450;dashed=1;", "ext": "strokeColor=#808080;dashed=1;"}
# 線の種類（クラス図）。compose / aggregate は from が全体（ひし形の側）
EDGE_KINDS = {
    "inherit": "endArrow=block;endFill=0;endSize=12;",
    "realize": "endArrow=block;endFill=0;endSize=12;dashed=1;",
    "compose": "startArrow=diamondThin;startFill=1;startSize=14;endArrow=none;",
    "aggregate": "startArrow=diamondThin;startFill=0;startSize=14;endArrow=none;",
    "assoc": "endArrow=none;",
    "depend": "endArrow=open;endFill=0;dashed=1;",
}
# ER図の多重度（カラスの足）。card: [from 側, to 側]
CARD = {"1": "ERmandOne", "0..1": "ERzeroToOne", "1..*": "ERoneToMany", "0..*": "ERzeroToMany", "*": "ERmany"}


def text_width(text, full=14, half=8):
    """全角は 14px、半角は 8px として概算する（箱の文字。線のラベルは小さいので full=13, half=7 で呼ぶ）"""
    return sum(full if ord(ch) > 0x2E7F else half for ch in text)


def edge_label_width(text):
    return text_width(text, 13, 7)


COL_GAP, ROW_GAP = 60, 60   # 列・行の間隔の下限。ラベル付きの線や何本もの線が通る間だけ広げる（Layout.set_gaps）
LANE_HEAD, BOX_HEAD, PAD = 40, 30, 30
HEAD_GAP = 20       # 枠の見出しの文字と中身の間（中の箱は枠の上端から BOX_HEAD + HEAD_GAP の所から始まる）
MARGIN = 14          # 経路が箱から離れる距離
STUB = 12            # 出入口からまっすぐ出す長さ
BEND, OVERLAP_COST = 120.0, 5000.0
PARALLEL_GAP, PARALLEL_COST = 12.0, 800.0   # この間隔未満で並走する線（重ならないが二重線に見える）
SIDE_COST = 60.0     # 流れに沿わない辺から出入りする経路は、これだけ得なときに選ぶ
CROSS_COST = 400.0   # 他の線との交差1か所あたり。交差が合流に見えるのを避けるため、多少の遠回りを選ばせる
NEAR = ("right_of", "left_of", "below", "above")
JOG = 16.0           # 線の途中の段差とみなす長さ（check_layout.py の JOG と同じ）
NEAR_GAP = 80        # near の既定の間隔（線とラベルが通れる幅）


class SpecError(Exception):
    pass


LOOK = {"id", "label", "style", "class"}
KEYS = {
    "ページ": {"name", "layout", "direction", "lanes", "gap", "styles", "groups", "nodes", "edges", "order", "participants", "steps"},
    "枠": LOOK | {"kind", "in", "at", "near", "pos", "span", "stack", "size"},
    "箱": LOOK | {"shape", "in", "at", "near", "pos", "size", "fields", "methods"},
    "線": LOOK | {"from", "to", "dashed", "both", "kind", "card", "from_side", "to_side", "via"},
    "参加者": LOOK | {"shape"},
    "メッセージ": LOOK | {"from", "to", "type", "replyTo", "activate"},
    "フラグメント": {"fragment", "guard", "operands", "steps", "covers"},
    "分岐": {"guard", "steps"},
}


def check_keys(page):
    """書き間違えたキーを黙って捨てない（中身の抜けた図が「合格」になる）"""
    def one(kind, item):
        if not isinstance(item, dict):
            raise SpecError(f"{kind}は {{...}} で書く: {item!r}")
        extra = [k for k in item if k not in KEYS[kind]]
        if extra:
            who = next((item[k] for k in ("id", "name", "fragment", "guard") if item.get(k)), "")
            who = who or " → ".join(str(item[k]) for k in ("from", "to") if item.get(k))
            raise SpecError(f"{kind}{f'「{who}」' if who else ''}の {', '.join(extra)} は使えないキー。"
                            f"使えるキー: {', '.join(sorted(KEYS[kind]))}")

    def value(name, got, allowed):
        if got is not None and got not in allowed:
            raise SpecError(f"{name}=\"{got}\" は使えない。使える値: {', '.join(allowed)}")

    def steps(items):
        for s in items:
            one("フラグメント" if isinstance(s, dict) and "fragment" in s else "メッセージ", s)
            if "fragment" in s:
                for op in s.get("operands", []):
                    one("分岐", op)
                    steps(op.get("steps", []))
                steps(s.get("steps", []))

    one("ページ", page)
    value("direction", str(page.get("direction", "LR")).upper(), ("LR", "TB"))
    value("lanes", page.get("lanes"), ("vertical", "horizontal"))
    for o in page.get("order", []):
        value("order の axis", o.get("axis"), ("x", "y"))
    if page.get("layout") != "sequence" and not (page.get("nodes") or page.get("groups")):
        raise SpecError("nodes が空" + ("。シーケンス図なら \"layout\": \"sequence\" を書く" if page.get("participants") else ""))
    for kind, key in (("枠", "groups"), ("箱", "nodes"), ("線", "edges"), ("参加者", "participants")):
        for item in page.get(key, []):
            one(kind, item)
    steps(page.get("steps", []))


# ---------------------------------------------------------------- 配置

class Layout:
    def __init__(self, page):
        self.page = page
        self.direction = page.get("direction", "LR").upper()
        self.vlanes = page.get("lanes") == "vertical"
        if any(g.get("kind") == "lane" for g in page.get("groups", [])):
            # 横長のレーンは上下に積むので流れは左→右、縦長のレーンは左右に並べるので上→下に固定する
            self.direction = "TB" if self.vlanes else "LR"
        self.groups = {g["id"]: dict(g) for g in page.get("groups", [])}
        self.nodes = {n["id"]: dict(n) for n in page.get("nodes", [])}
        self.edges = [dict(e) for e in page.get("edges", [])]
        ids = list(self.groups) + list(self.nodes)
        if len(ids) != len(set(ids)):
            raise SpecError("groups と nodes の id が重複している")
        for item in list(self.groups.values()) + list(self.nodes.values()):
            if item.get("in") and item["in"] not in self.groups:
                raise SpecError(f"「{item['id']}」の in=\"{item['in']}\" が groups に無い")
        for n in self.nodes.values():
            if n.get("shape", "process") not in SIZES:
                raise SpecError(f"「{n['id']}」の shape=\"{n.get('shape')}\" は使えない。使える値: {', '.join(SIZES)}")
        for g in self.groups.values():
            if g.get("kind", "box") not in ("lane", "box"):
                raise SpecError(f"枠「{g['id']}」の kind=\"{g.get('kind')}\" は使えない。lane か box")
        for e in self.edges:
            for k in ("from", "to"):
                if e.get(k) not in self.nodes and e.get(k) not in self.groups:
                    raise SpecError(f"線の {k}=\"{e.get(k)}\" が nodes / groups に無い")
            for k in ("from_side", "to_side"):
                if e.get(k) and e[k] not in ("top", "bottom", "left", "right"):
                    raise SpecError(f"線「{e['from']} → {e['to']}」の {k}=\"{e[k]}\" は使えない。top / bottom / left / right")
        self.lanes = [g for g in self.groups.values() if g.get("kind") == "lane"]
        for g in self.lanes:
            if g.get("in"):
                raise SpecError(f"レーン「{g['id']}」は図全体の直下に置く（in を書かない）")
        self.children = {None: []}
        for gid in self.groups:
            self.children[gid] = []
        for item in list(self.groups.values()) + list(self.nodes.values()):
            self.children[item.get("in")].append(item["id"])
        order_ids = [i for o in page.get("order", []) for i in o.get("ids", [])]
        self.lanes.sort(key=lambda g: order_ids.index(g["id"]) if g["id"] in order_ids else len(order_ids))
        self.check_free(page.get("layout"))
        self.size = {}
        self.rel = {}      # 親の左上からの相対座標
        self.abs = {}
        self.fixed_gap = page.get("gap")   # [列間, 行間]。書いてあれば全部これにする
        self.gaps = {}     # (並びの親, 軸, 何番目と次の間か) -> 間隔

    def item(self, iid):
        return self.groups.get(iid) or self.nodes.get(iid)

    # --- 自由配置（at / near）
    def is_free(self, iid):
        it = self.item(iid)
        return "at" in it or "near" in it

    def check_free(self, layout):
        if layout not in (None, "free", "grid"):
            raise SpecError(f"layout=\"{layout}\" は使えない。free / grid / sequence")
        for parent, kids in self.children.items():
            kids = [k for k in kids if self.item(k).get("kind") != "lane"]
            free = [k for k in kids if self.is_free(k)]
            if layout == "free" and len(free) != len(kids):
                miss = [k for k in kids if k not in free]
                raise SpecError(f"layout=free では全要素に at か near を書く（無い: {', '.join(miss)}）")
            if free and len(free) != len(kids):
                where = f"枠「{parent}」" if parent else "図全体の直下"
                raise SpecError(f"{where}で at/near と pos（自動）が混ざっている。同じ枠の中ではどちらかにそろえる")
            for k in free:
                it = self.item(k)
                if "at" in it and "near" in it:
                    raise SpecError(f"「{k}」に at と near の両方がある。どちらか一方にする")
                if "near" in it:
                    rel = [d for d in NEAR if d in it["near"]]
                    if len(rel) != 1:
                        raise SpecError(f"「{k}」の near には {' / '.join(NEAR)} のどれか1つを書く")
                    base = it["near"][rel[0]]
                    if base not in kids:
                        raise SpecError(f"「{k}」の near の基準「{base}」は同じ枠の直下にある要素にする")

    def free_local(self, kids):
        """at / near の要素の、親の中身の原点からの位置を決める。戻り値は {id: (x, y)}。負の座標は 0 に寄せる"""
        pos = {}
        pending = list(kids)
        while pending:
            progressed = False
            for k in list(pending):
                it = self.item(k)
                w, h = self.size[k]
                if "at" in it:
                    pos[k] = (float(it["at"][0]), float(it["at"][1]))
                else:
                    rel = next(d for d in NEAR if d in it["near"])
                    base = it["near"][rel]
                    if base not in pos:
                        continue
                    bx, by = pos[base]
                    bw, bh = self.size[base]
                    gap = float(it["near"].get("gap", NEAR_GAP))
                    align = it["near"].get("align", "center")
                    frac = {"start": 0.0, "center": 0.5, "end": 1.0}.get(align)
                    if frac is None:
                        raise SpecError(f"「{k}」の near.align=\"{align}\" は使えない。start / center / end")
                    if rel in ("right_of", "left_of"):
                        x = bx + bw + gap if rel == "right_of" else bx - gap - w
                        y = by + (bh - h) * frac
                    else:
                        y = by + bh + gap if rel == "below" else by - gap - h
                        x = bx + (bw - w) * frac
                    pos[k] = (x, y)
                pending.remove(k)
                progressed = True
            if not progressed:
                raise SpecError(f"near の基準が循環している: {', '.join(pending)}")
        if pos:
            mx = min(x for x, _ in pos.values())
            my = min(y for _, y in pos.values())
            dx, dy = -min(mx, 0), -min(my, 0)
            pos = {k: (x + dx, y + dy) for k, (x, y) in pos.items()}
        return pos

    def free_extent(self, local):
        w = max((x + self.size[k][0] for k, (x, _) in local.items()), default=160)
        h = max((y + self.size[k][1] for k, (_, y) in local.items()), default=40)
        return w, h

    # --- 自動の pos
    def ranks(self):
        order = list(self.nodes) + list(self.groups)
        adj = {n: [] for n in order}
        for e in self.edges:
            if e["from"] in adj and e["to"] in adj:
                adj[e["from"]].append(e["to"])
        state, back = {}, set()

        def dfs(u):
            state[u] = 1
            for v in adj[u]:
                if state.get(v) == 1:
                    back.add((u, v))
                elif v not in state:
                    dfs(v)
            state[u] = 2

        sys.setrecursionlimit(10000)
        for n in order:
            if n not in state:
                dfs(n)
        rank = {n: 0 for n in order}
        for _ in range(len(order)):
            changed = False
            for u in order:
                for v in adj[u]:
                    if (u, v) not in back and rank[v] < rank[u] + 1:
                        rank[v] = rank[u] + 1
                        changed = True
            if not changed:
                break
        self.back = back
        return rank

    def apply_order(self):
        """order に書かれた兄弟（同じ枠の直下で pos の無いもの）は、その順に並べる"""
        for o in self.page.get("order", []):
            ids = [i for i in o.get("ids", []) if self.item(i) is not None]
            if len(ids) < 2 or len({self.item(i).get("in") for i in ids}) != 1:
                continue
            if any("pos" in self.item(i) for i in ids) or any(self.item(i).get("kind") == "lane" for i in ids):
                continue
            for n, i in enumerate(ids):
                self.item(i)["pos"] = [0, n] if o.get("axis", "y") == "y" else [n, 0]

    def auto_pos(self):
        self.apply_order()
        self.auto_ids = {k for k in list(self.groups) + list(self.nodes)
                         if "pos" not in self.item(k) and not self.is_free(k)}
        rank = self.ranks()
        lr = self.direction != "TB"
        if self.lanes:
            used = {}
            main_ax = 0 if lr else 1
            for lane in self.lanes:
                for cid in self.children[lane["id"]]:
                    it = self.item(cid)
                    if "pos" in it:
                        used.setdefault((lane["id"], it["pos"][main_ax]), set()).add(it["pos"][1 - main_ax])
            kids = [c for lane in self.lanes for c in self.children[lane["id"]] if not self.is_free(c)]
            if kids and all("pos" not in self.item(c) for c in kids):
                for cid, col in self.lane_columns(rank).items():
                    self.item(cid)["pos"] = [col, 0] if lr else [0, col]
            for lane in self.lanes:
                for cid in self.children[lane["id"]]:
                    it = self.item(cid)
                    if "pos" not in it and not self.is_free(cid):
                        col = rank.get(cid, 0)
                        rows = used.setdefault((lane["id"], col), set())
                        row = 0
                        while row in rows:
                            row += 1
                        rows.add(row)
                        it["pos"] = [col, row] if lr else [row, col]
            axis = 0 if lr else 1
            kids = [self.item(c) for l in self.lanes for c in self.children[l["id"]] if not self.is_free(c)]
            dense = {v: i for i, v in enumerate(sorted({k["pos"][axis] for k in kids}))}
            for k in kids:
                k["pos"][axis] = dense[k["pos"][axis]]
        for parent, kids in self.children.items():
            if parent is not None and self.groups[parent].get("kind") == "lane":
                continue
            if parent is None and self.lanes:
                continue
            free = [k for k in kids if "pos" not in self.item(k) and not self.is_free(k)]
            if not free:
                continue
            stack = "column" if parent is None and not lr else \
                (self.groups[parent].get("stack", "row") if parent else ("row" if lr else "column"))
            has_edges = any(e["from"] in free and e["to"] in free for e in self.edges)
            taken = {tuple(self.item(k)["pos"]) for k in kids if "pos" in self.item(k)}
            count = {}
            dense = {v: i for i, v in enumerate(sorted({rank.get(k, 0) for k in free}))}
            for k in free:
                main = dense[rank.get(k, 0)] if has_edges else None
                if main is None:
                    main = 0
                    while ((main, 0) if stack == "row" else (0, main)) in taken:
                        main += 1
                    pos = (main, 0) if stack == "row" else (0, main)
                else:
                    sub = count.get(main, 0)
                    pos = (main, sub) if stack == "row" else (sub, main)
                    while pos in taken:
                        sub += 1
                        pos = (main, sub) if stack == "row" else (sub, main)
                    count[main] = sub + 1
                taken.add(pos)
                self.item(k)["pos"] = list(pos)

    def lane_columns(self, rank):
        """レーンの作業を置く列を決める。同じレーンの次の作業は隣の列、別のレーンの次の作業は真下・真上（同じ列）に
        置く。こうすると列の数が減って図が横に伸びず、レーンをまたぐ線がまっすぐになる"""
        lane_of = {c: i for i, lane in enumerate(self.lanes) for c in self.children[lane["id"]]}
        preds = {c: [] for c in lane_of}
        for e in self.edges:
            if e["from"] in lane_of and e["to"] in lane_of and e["from"] != e["to"] \
                    and (e["from"], e["to"]) not in self.back:
                preds[e["to"]].append(e["from"])
        col, taken = {}, set()   # taken: 箱か、まっすぐ渡る線がある (レーン, 列)
        for v in sorted(lane_of, key=lambda c: rank.get(c, 0)):
            lv = lane_of[v]
            c = max([col[u] + (lane_of[u] == lv) for u in preds[v] if u in col] or [0])
            while True:
                between = {(k, c) for u in preds[v] if col.get(u) == c
                           for k in range(min(lane_of[u], lv) + 1, max(lane_of[u], lv))}
                if (lv, c) not in taken and not between & taken:
                    break
                c += 1
            col[v] = c
            taken |= {(lv, c)} | between
        return col

    # --- 間隔
    def gap(self, parent, axis, i):
        if self.fixed_gap:
            return float(self.fixed_gap[axis])
        return self.gaps.get((parent, axis, i), (COL_GAP, ROW_GAP)[axis])

    def gap_sum(self, parent, axis, start, count):
        return sum(self.gap(parent, axis, i) for i in range(start, start + count))

    def grid_key(self, iid, axis):
        """その要素の並びをどこで数えるか。横長（縦長）のレーンでは、列（行）を全レーンで共有する"""
        parent = self.item(iid).get("in")
        if parent and self.groups[parent].get("kind") == "lane" and axis == (1 if self.vlanes else 0):
            return "#lanes"
        return parent

    def set_gaps(self):
        """列・行の間隔を、そこを通る線のラベルの幅と、線の本数から決める。何も通らない間は詰める"""
        lanes = {}
        for e in self.edges:
            a, b = self.siblings(e["from"], e["to"])
            if a is None:
                continue
            pa, pb = self.item(a).get("pos"), self.item(b).get("pos")
            if pa is None or pb is None:
                continue
            same_parent = self.item(a).get("in") == self.item(b).get("in")
            for axis in (0, 1):
                key = self.grid_key(a, axis)
                if key != self.grid_key(b, axis) or pa[axis] == pb[axis]:
                    continue
                lo, hi = sorted((pa[axis], pb[axis]))
                straight = same_parent and pa[1 - axis] == pb[1 - axis]
                if hi - lo == 1 and e.get("label"):
                    text = max(edge_label_width(t) for t in e["label"].split("<br>"))
                    lines = e["label"].count("<br>") + 1
                    # 横の線の上に置く文字は幅の分、縦の線の右に置く文字は高さの分だけあける
                    need = text + 40 if axis == 0 else 16 * lines + 40
                    if not straight:   # 曲がる線は、箱の中心から曲がり角までの区間にも文字を置ける
                        need -= 50 if axis == 0 else 20
                    self.gaps[(key, axis, lo)] = max(self.gaps.get((key, axis, lo), 0), need, (COL_GAP, ROW_GAP)[axis])
                if not straight:   # この間を直交する向きに通る線
                    for i in (lo, hi - 1):
                        lanes.setdefault((key, axis, i), set()).add((e["from"], e["to"]))
        for k, users in lanes.items():
            base = self.gaps.get(k, (COL_GAP, ROW_GAP)[k[1]])
            self.gaps[k] = max(base, 36 + 12 * (len(users) - 1))

    def siblings(self, a, b):
        """a と b を、同じ並びの中の2つの要素まで親へたどる。片方がもう片方の中なら (None, None)"""
        def chain(i):
            out = [i]
            while self.item(out[-1]).get("in"):
                out.append(self.item(out[-1])["in"])
            return out
        ca, cb = chain(a), chain(b)
        for i, x in enumerate(ca):
            for y in cb:
                if x == y:
                    return None, None
                px, py = self.item(x).get("in"), self.item(y).get("in")
                if px == py and not (px is None and self.lanes):
                    return x, y
                if px in self.groups and py in self.groups and px != py and \
                        self.groups[px].get("kind") == "lane" and self.groups[py].get("kind") == "lane":
                    return x, y
        return None, None

    # --- 大きさと座標
    def grid(self, kids, col_w=None, row_h=None):
        """kids を pos で並べ、(列幅, 行高, 内容幅, 内容高) を返す。span を考慮する"""
        kx, ky = (self.grid_key(kids[0], 0), self.grid_key(kids[0], 1)) if kids else (None, None)
        cw, rh = {}, {}
        spans = []
        for k in kids:
            c, r = self.item(k)["pos"]
            sc, sr = self.item(k).get("span", [1, 1])
            w, h = self.size[k]
            if sc == 1:
                cw[c] = max(cw.get(c, 0), w)
            if sr == 1:
                rh[r] = max(rh.get(r, 0), h)
            spans.append((k, c, r, sc, sr, w, h))
        if col_w:
            for c, w in col_w.items():
                cw[c] = max(cw.get(c, 0), w)
        if row_h:
            for r, h in row_h.items():
                rh[r] = max(rh.get(r, 0), h)
        for k, c, r, sc, sr, w, h in spans:
            for i in range(c, c + sc):
                cw.setdefault(i, 0)
            for j in range(r, r + sr):
                rh.setdefault(j, 0)
            if sc > 1:
                have = sum(cw[i] for i in range(c, c + sc)) + self.gap_sum(kx, 0, c, sc - 1)
                if have < w:
                    cw[c + sc - 1] += w - have
            if sr > 1:
                have = sum(rh[j] for j in range(r, r + sr)) + self.gap_sum(ky, 1, r, sr - 1)
                if have < h:
                    rh[r + sr - 1] += h - have
        ncol = max(cw) + 1 if cw else 0
        nrow = max(rh) + 1 if rh else 0
        for i in range(ncol):
            cw.setdefault(i, 0)
        for j in range(nrow):
            rh.setdefault(j, 0)
        width = sum(cw.values()) + self.gap_sum(kx, 0, 0, max(0, ncol - 1))
        height = sum(rh.values()) + self.gap_sum(ky, 1, 0, max(0, nrow - 1))
        return cw, rh, width, height

    def place(self, kids, cw, rh, ox, oy):
        kx, ky = (self.grid_key(kids[0], 0), self.grid_key(kids[0], 1)) if kids else (None, None)
        xs, ys = {}, {}
        x = ox
        for i in sorted(cw):
            xs[i] = x
            x += cw[i] + self.gap(kx, 0, i)
        y = oy
        for j in sorted(rh):
            ys[j] = y
            y += rh[j] + self.gap(ky, 1, j)
        for k in kids:
            c, r = self.item(k)["pos"]
            sc, sr = self.item(k).get("span", [1, 1])
            w, h = self.size[k]
            cell_w = sum(cw[i] for i in range(c, c + sc)) + self.gap_sum(kx, 0, c, sc - 1)
            cell_h = sum(rh[j] for j in range(r, r + sr)) + self.gap_sum(ky, 1, r, sr - 1)
            if k in self.groups:   # 枠はセルいっぱいに広げず、左上に置く
                self.rel[k] = (xs[c], ys[r])
            else:
                self.rel[k] = (xs[c] + (cell_w - w) / 2, ys[r] + (cell_h - h) / 2)

    def list_size(self, n, w):
        """クラス・エンティティの大きさ。見出し＋属性の行＋（操作があれば）区切り線と操作の行"""
        fields, methods = n.get("fields", []), n.get("methods", [])
        lines = [n.get("label", "")] + fields + methods
        if "size" not in n:
            w = max(w, min(max(text_width(t) for t in lines) + 24, 400))
        h = ROW_H + ROW_H * len(fields) + (SEP_H + ROW_H * len(methods) if methods else 0)
        return w, max(h, ROW_H + SEP_H)

    def lane_box_width(self):
        """レーンの中の作業の箱の幅。図が横に伸びるので、いちばん長いラベルが入る幅（110〜140px）にそろえる"""
        need = [max(text_width(t) for t in n.get("label", "").split("<br>")) + 24 for n in self.nodes.values()
                if self.groups.get(n.get("in"), {}).get("kind") == "lane" and n.get("shape", "process") == "process"]
        fit = [w for w in need if w <= 140]
        return min(140, max(110, -(-max(fit, default=110) // 10) * 10))

    def even_width(self, gid):
        """同じ枠の直下にある同じ形の箱は、いちばん長いラベルに合わせて幅をそろえる（200px まで。それより長い箱はそのまま）。
        at / near で置く箱は、位置が箱の幅を見込んで書かれているのでそろえない"""
        if self.groups.get(gid, {}).get("kind") == "lane":   # レーンの中は lane_box_width でそろえてある
            return
        for shape in ("process", "state", "external"):
            same = [k for k in self.children[gid] if k in self.nodes and not self.is_free(k)
                    and self.nodes[k].get("shape", "process") == shape and "size" not in self.nodes[k] and self.size[k][0] <= 200]
            if len(same) > 1:
                w = -(-max(self.size[k][0] for k in same) // 10) * 10
                for k in same:
                    self.size[k] = (w, self.size[k][1])

    def measure(self, gid):
        lane_w = self.lane_box_width() if self.lanes else None
        for k in self.children[gid]:
            if k in self.groups:
                self.measure(k)
            else:
                shape = self.nodes[k].get("shape", "process")
                w, h = self.nodes[k].get("size", SIZES.get(shape, SIZES["process"]))
                if lane_w and "size" not in self.nodes[k] and w == 140 and \
                        self.groups.get(self.nodes[k].get("in"), {}).get("kind") == "lane":
                    w = max(lane_w, 120) if shape == "decision" else lane_w
                fixed = "size" in self.nodes[k]
                text = self.nodes[k].get("label", "").split("<br>")
                # ひし形は、文字の幅 / 箱の幅 + 文字の高さ / 箱の高さ が 1 を超えると辺から文字が出る
                room = 0.95 - 17 * len(text) / h
                need = max(text_width(s) for s in text)
                need = int(need / max(room, 0.4)) + 4 if shape == "decision" else need + 24
                if shape in LIST:
                    w, h = self.list_size(self.nodes[k], w)
                elif shape not in FIXED and need > w and not fixed:
                    w = min(need, 320)
                    if shape == "decision":
                        h = max(h, int(w * 0.5))
                self.size[k] = (w, h)
        self.even_width(gid)
        if gid is None:
            return
        kids = self.children[gid]
        if kids and self.is_free(kids[0]):
            local = self.free_local(kids)
            w, h = self.free_extent(local)
            self.groups[gid]["_free"] = local
        else:
            cw, rh, w, h = self.grid(kids) if kids else ({}, {}, 160, 40)
            self.stretch(kids, cw, rh)
            self.groups[gid]["_grid"] = (cw, rh)
        mw, mh = self.groups[gid].get("size", (0, 0))
        self.size[gid] = (max(w + PAD * 2, mw), max(h + BOX_HEAD + HEAD_GAP + PAD, mh))

    def stretch(self, kids, cw, rh):
        """同じ列の枠は列幅に、同じ行の枠は行高にそろえ、中身を中央に寄せる"""
        kx, ky = (self.grid_key(kids[0], 0), self.grid_key(kids[0], 1)) if kids else (None, None)
        for k in kids:
            if k not in self.groups or self.item(k).get("kind") == "lane":
                continue
            c, r = self.item(k)["pos"]
            sc, sr = self.item(k).get("span", [1, 1])
            w, h = self.size[k]
            nw = sum(cw[i] for i in range(c, c + sc)) + self.gap_sum(kx, 0, c, sc - 1)
            nh = sum(rh[j] for j in range(r, r + sr)) + self.gap_sum(ky, 1, r, sr - 1)
            nw, nh = max(w, nw), max(h, nh)
            self.groups[k]["_offset"] = ((nw - w) / 2, (nh - h) / 2)
            self.size[k] = (nw, nh)

    def layout(self):
        self.auto_pos()
        self.set_gaps()
        self.place_all()
        if self.reorder():
            self.size, self.rel, self.abs, self.gaps = {}, {}, {}, {}
            self.set_gaps()
            for g in self.groups.values():
                g.pop("_offset", None)
                g.pop("_grid", None)
                g.pop("_free", None)
            self.place_all()

    def reorder(self):
        """自動で並べた兄弟を、つながる相手の位置（重心）の順に並べ替える。変えたら True"""
        changed = False
        nbr = {}
        for e in self.edges:
            nbr.setdefault(e["from"], []).append(e["to"])
            nbr.setdefault(e["to"], []).append(e["from"])

        def desc(iid):
            out = [iid]
            for k in self.children.get(iid, []):
                out += desc(k)
            return out

        for parent, kids in self.children.items():
            auto = [k for k in kids if k in self.auto_ids]
            if len(auto) < 2 or (parent is None and self.lanes) or \
                    (parent and self.groups[parent].get("kind") == "lane"):
                continue
            axis = 0 if len({self.item(k)["pos"][1] for k in auto}) == 1 else \
                (1 if len({self.item(k)["pos"][0] for k in auto}) == 1 else None)
            if axis is None:
                continue
            inner = set(sum((desc(k) for k in auto), []))
            keyed = []
            for idx, k in enumerate(auto):
                pts = []
                for d in desc(k):
                    for o in nbr.get(d, []):
                        if o not in inner and o in self.abs:
                            x, y = self.abs[o]
                            w, h = self.size[o]
                            pts.append(x + w / 2 if axis == 0 else y + h / 2)
                keyed.append((sum(pts) / len(pts) if pts else None, idx, k))
            if all(v is None for v, _, _ in keyed):
                continue
            slots = sorted(self.item(k)["pos"][axis] for k in auto)
            known = sorted((v, i, k) for v, i, k in keyed if v is not None)
            order = [k for _, _, k in known]
            for v, i, k in keyed:   # 相手の無い箱は元の位置の近くに差し込む
                if v is None:
                    order.insert(min(i, len(order)), k)
            if order != auto:
                changed = True
                for k, s in zip(order, slots):
                    self.item(k)["pos"][axis] = s
        return changed

    def place_free(self, kids, ox, oy):
        local = self.free_local(kids)
        for k, (x, y) in local.items():
            self.rel[k] = (ox + x, oy + y)
        return self.free_extent(local)

    def place_block(self, kids, ox, oy, stretch=False):
        """枠の外（図全体の直下）の要素を置く。at/near ならその位置、そうでなければグリッド"""
        if not kids:
            return
        if self.is_free(kids[0]):
            self.place_free(kids, ox, oy)
            return
        cw, rh, _, _ = self.grid(kids)
        if stretch:
            self.stretch(kids, cw, rh)
        self.place(kids, cw, rh, ox, oy)

    def lane_pad(self):
        lane_of = {c: lane["id"] for lane in self.lanes for c in self.children[lane["id"]]}
        crossing = any(e.get("label") and lane_of.get(e["from"]) != lane_of.get(e["to"]) for e in self.edges)
        return PAD + 10 if crossing else PAD

    def place_all(self):
        self.measure(None)
        lane_pad = self.lane_pad()
        if self.lanes:
            lane_kids = {l["id"]: self.children[l["id"]] for l in self.lanes}
            main = 1 if self.vlanes else 0   # レーンをまたいでそろえる軸（横長なら列、縦長なら行）
            shared = {}
            for kids in lane_kids.values():
                for k in kids:
                    if self.is_free(k):
                        continue
                    c = self.item(k)["pos"][main]
                    shared[c] = max(shared.get(c, 0), self.size[k][main])
            grids = {}
            for lid, kids in lane_kids.items():
                if kids and self.is_free(kids[0]):
                    local = self.free_local(kids)
                    grids[lid] = ("free", local) + self.free_extent(local)
                else:
                    cw, rh, w, h = self.grid(kids, None if self.vlanes else shared, shared if self.vlanes else None)
                    grids[lid] = ("grid", (cw, rh), w, h)
            if self.vlanes:
                ox, oy = PAD, LANE_HEAD + PAD
                height = max(max(g[3] for g in grids.values()), 60) + LANE_HEAD + PAD * 2
                pos = 0
                for lane in self.lanes:
                    kind, data, w, _ = grids[lane["id"]]
                    lane_w = max(w, 120) + PAD * 2
                    self.size[lane["id"]] = (lane_w, height)
                    self.rel[lane["id"]] = (pos, 0)
                    pos += lane_w
                end = (0, height + ROW_GAP)
            else:
                ox, oy = LANE_HEAD + PAD, lane_pad
                width = max(g[2] for g in grids.values()) + LANE_HEAD + PAD * 2
                pos = 0
                for lane in self.lanes:
                    _, _, _, h = grids[lane["id"]]
                    lane_h = max(h, 60) + lane_pad * 2
                    self.size[lane["id"]] = (width, lane_h)
                    self.rel[lane["id"]] = (0, pos)
                    pos += lane_h
                end = (0, pos + ROW_GAP)
            for lane in self.lanes:
                kind, data, _, _ = grids[lane["id"]]
                kids = lane_kids[lane["id"]]
                if kind == "free":
                    for k, (x, y) in data.items():
                        self.rel[k] = (ox + x, oy + y)
                else:
                    self.place(kids, data[0], data[1], ox, oy)
            others = [k for k in self.children[None] if k not in lane_kids]
            self.place_block(others, end[0], end[1])
        else:
            self.place_block(self.children[None], 0, 0, stretch=True)
        for gid, g in self.groups.items():
            if g.get("kind") == "lane":
                continue
            if "_grid" in g:
                cw, rh = g["_grid"]
                ox, oy = g.get("_offset", (0, 0))
                self.place(self.children[gid], cw, rh, PAD + ox, BOX_HEAD + HEAD_GAP + oy)
            elif "_free" in g:
                for k, (x, y) in g["_free"].items():
                    self.rel[k] = (PAD + x, BOX_HEAD + HEAD_GAP + y)

        # 座標と大きさを整数にそろえる。端数が残ると、出入口の位置（比率）と経由点（整数で書き出す）が
        # 0.5px ずれ、線がわずかに斜めに描かれる
        self.rel = {k: (round(x), round(y)) for k, (x, y) in self.rel.items()}
        self.size = {k: (round(w), round(h)) for k, (w, h) in self.size.items()}

        def absolute(iid):
            if iid in self.abs:
                return self.abs[iid]
            x, y = self.rel[iid]
            parent = self.item(iid).get("in")
            if parent:
                px, py = absolute(parent)
                x, y = x + px, y + py
            self.abs[iid] = (x, y)
            return self.abs[iid]

        for iid in self.rel:
            absolute(iid)

    def rect(self, iid):
        x, y = self.abs[iid]
        w, h = self.size[iid]
        return (x, y, w, h)


# ---------------------------------------------------------------- 経路

SIDES = {"right": (1, 0.5), "left": (0, 0.5), "top": (0.5, 0), "bottom": (0.5, 1)}
OUT = {"right": (1, 0), "left": (-1, 0), "top": (0, -1), "bottom": (0, 1)}


def inside(px, py, r, strict=True):
    x, y, w, h = r
    if strict:
        return x < px < x + w and y < py < y + h
    return x <= px <= x + w and y <= py <= y + h


class Router:
    def __init__(self, lay):
        self.lay = lay
        self.obstacles = []
        for nid in lay.nodes:
            x, y, w, h = lay.rect(nid)
            self.obstacles.append((nid, (x - MARGIN, y - MARGIN, w + MARGIN * 2, h + MARGIN * 2)))
        for gid, g in lay.groups.items():
            x, y, w, h = lay.rect(gid)
            if not lay.children[gid]:   # 中身の無い枠は箱と同じく避ける
                self.obstacles.append((gid, (x - MARGIN, y - MARGIN, w + MARGIN * 2, h + MARGIN * 2)))
                continue
            if g.get("kind") == "lane" and lay.vlanes:
                band = (x, y - 2, w, LANE_HEAD + 2 + MARGIN)
            elif g.get("kind") == "lane":
                band = (x - 2, y, LANE_HEAD + 2 + MARGIN, h)
            elif g.get("label"):
                # 囲み枠は見出しの文字の上だけを避ける。帯全体を避けると、上の箱から枠の中の箱へ入る線が
                # 枠の横を大回りする（層構造の図で起きた）。文字の位置・大きさを style で変えた枠は、
                # 文字の位置を見積もれないので帯全体を避ける
                custom = user_style(lay.page, g)
                if any(k in custom for k in ("align=", "fontSize=", "spacing", "labelPosition=")):
                    band = (x, y - 2, w, BOX_HEAD + 2 + MARGIN)
                else:
                    tw = max(text_width(t) for t in g["label"].split("<br>")) + 12 + MARGIN
                    band = (x, y - 2, tw, BOX_HEAD + 2 + MARGIN)
            else:
                continue
            self.obstacles.append((gid + "#head", band))
        self.routed = []   # (from, to, [points])
        self.borders = []  # 枠の辺。線を沿わせない（枠線と見分けられなくなる）
        for gid in lay.groups:
            x, y, w, h = lay.rect(gid)
            self.borders += [("h", y, x, x + w), ("h", y + h, x, x + w), ("v", x, y, y + h), ("v", x + w, y, y + h)]
        xs, ys = set(), set()
        for _, (x, y, w, h) in self.obstacles:
            xs.update((x, x + w))
            ys.update((y, y + h))
        allx = [r[0] for _, r in self.obstacles] + [r[0] + r[2] for _, r in self.obstacles]
        ally = [r[1] for _, r in self.obstacles] + [r[1] + r[3] for _, r in self.obstacles]
        self.frame = (min(allx) - 60, min(ally) - 60, max(allx) + 60, max(ally) + 60)
        for gid in lay.groups:   # 枠の辺の少し外側と内側にも経路の候補線を置く
            x, y, w, h = lay.rect(gid)
            xs.update((x - MARGIN * 1.5, x + MARGIN * 1.5, x + w - MARGIN * 1.5, x + w + MARGIN * 1.5))
            ys.update((y - MARGIN * 1.5, y + h - MARGIN * 1.5, y + h + MARGIN * 1.5))
        xs.update((self.frame[0], self.frame[2]))
        ys.update((self.frame[1], self.frame[3]))
        self.base_xs, self.base_ys = xs, ys
        self._blocked, self._border = {}, {}

    def port(self, nid, side, frac=0.5):
        x, y, w, h = self.lay.rect(nid)
        # 辺の中央以外の出入口は整数の座標に置き、比率はその座標から逆算する（経由点と同じ座標に乗せる）。
        # 中央は丸めない（ひし形・楕円の頂点から外れる）。中央の端数は 0.5 なので fmt() でそのまま書ける
        snap = (lambda v: v) if abs(frac - 0.5) < 1e-9 else round
        if side in ("left", "right"):
            px = x + (w if side == "right" else 0)
            py = snap(y + h * frac)
            fx, fy = (1 if side == "right" else 0), (py - y) / h
        else:
            px = snap(x + w * frac)
            py = y + (h if side == "bottom" else 0)
            fx, fy = (px - x) / w, (1 if side == "bottom" else 0)
        dx, dy = OUT[side]
        return (px, py), (px + dx * (STUB + MARGIN), py + dy * (STUB + MARGIN)), (fx, fy)

    def blocked(self, ax, ay, bx, by):
        """障害物は線を引く間に変わらないので、線分ごとの結果を覚えておく（探索の大半の時間がここだった）"""
        key = (ax, ay, bx, by) if (ax, ay) <= (bx, by) else (bx, by, ax, ay)   # 向きは結果に関係ない
        hit = self._blocked.get(key)
        if hit is None:
            mx, my = (ax + bx) / 2, (ay + by) / 2
            hit = any(inside(mx, my, r) or inside(ax, ay, r) or inside(bx, by, r) for _, r in self.obstacles)
            self._blocked[key] = hit
        return hit

    def border_cost(self, a, b):
        key = (a, b) if a <= b else (b, a)
        cost = self._border.get(key)
        if cost is None:
            cost = 0.0
            for kind, c, lo, hi in self.borders:
                if kind == "h" and abs(a[1] - b[1]) < 0.01 and abs(a[1] - c) < 10:
                    if min(max(a[0], b[0]), hi) - max(min(a[0], b[0]), lo) > 1:
                        cost += OVERLAP_COST / 2
                elif kind == "v" and abs(a[0] - b[0]) < 0.01 and abs(a[0] - c) < 10:
                    if min(max(a[1], b[1]), hi) - max(min(a[1], b[1]), lo) > 1:
                        cost += OVERLAP_COST / 2
            self._border[key] = cost
        return cost

    def seg_cost(self, a, b, src, dst):
        cost = self.border_cost(a, b)
        for f, t, pts in self.routed:
            shared = f == src or t == dst   # 同じ箱から出る・同じ箱へ入る線は、ぴったり重ねて合流させてよい
            for p, q in zip(pts, pts[1:]):
                if a[1] == b[1] and p[1] == q[1]:
                    gap = abs(a[1] - p[1])
                    lo, hi = max(min(a[0], b[0]), min(p[0], q[0])), min(max(a[0], b[0]), max(p[0], q[0]))
                elif a[0] == b[0] and p[0] == q[0]:
                    gap = abs(a[0] - p[0])
                    lo, hi = max(min(a[1], b[1]), min(p[1], q[1])), min(max(a[1], b[1]), max(p[1], q[1]))
                else:
                    if not shared and crosses(a, b, p, q):
                        cost += CROSS_COST
                    continue
                if hi - lo <= 1:
                    continue
                if gap < 0.01:
                    cost += 0 if shared else OVERLAP_COST
                elif gap < PARALLEL_GAP:   # 数 px 離れて並走すると二重線に見える
                    cost += PARALLEL_COST
        return cost

    def search(self, s, t, src, dst, out=None, into=None):
        """s から t への最小費用の経路。out は s に着くまでの向き、into は t から先の向き（曲がりを正しく数えるため）"""
        xs = sorted(self.base_xs | {s[0], t[0]} | self.mids(self.base_xs | {s[0], t[0]}))
        ys = sorted(self.base_ys | {s[1], t[1]} | self.mids(self.base_ys | {s[1], t[1]}))
        xi = {x: i for i, x in enumerate(xs)}
        yi = {y: i for i, y in enumerate(ys)}
        if s[0] not in xi or s[1] not in yi or t[0] not in xi or t[1] not in yi:
            return None, float("inf")
        start = (xi[s[0]], yi[s[1]])
        goal = (xi[t[0]], yi[t[1]])
        # A*。残りの距離（マンハッタン距離）は費用の下限なので、最小費用の経路は変わらない
        steps = ((1, 0), (-1, 0), (0, 1), (0, -1))
        d0 = steps.index(out) if out in steps else None
        d1 = steps.index(into) if into in steps else None

        def turn(a, b):   # 曲がりの費用。来た道を戻る（出入口の直線に重なる）のは避ける
            if a is None or b is None or a == b:
                return 0.0
            return OVERLAP_COST if a ^ 1 == b else BEND

        pq = [(abs(s[0] - t[0]) + abs(s[1] - t[1]), 0.0, start, d0, False)]
        best = {(start, d0): 0.0}
        prev = {}
        while pq:
            _, c, (i, j), d, done = heapq.heappop(pq)
            if done:
                pts = [(xs[i], ys[j])]
                key = ((i, j), d)
                while key in prev:
                    key = prev[key]
                    pts.append((xs[key[0][0]], ys[key[0][1]]))
                return simplify(pts[::-1]), c
            if c > best.get(((i, j), d), float("inf")):
                continue
            if (i, j) == goal:
                heapq.heappush(pq, (c + turn(d, d1), c + turn(d, d1), (i, j), d, True))
                continue
            for nd, (di, dj) in enumerate(steps):
                ni, nj = i + di, j + dj
                if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                    continue
                a, b = (xs[i], ys[j]), (xs[ni], ys[nj])
                if self.blocked(a[0], a[1], b[0], b[1]):
                    continue
                cost = c + abs(a[0] - b[0]) + abs(a[1] - b[1]) + turn(d, nd)
                cost += self.seg_cost(a, b, src, dst)
                key = ((ni, nj), nd)
                if cost < best.get(key, float("inf")):
                    best[key] = cost
                    prev[key] = ((i, j), d)
                    heapq.heappush(pq, (cost + abs(b[0] - t[0]) + abs(b[1] - t[1]), cost, (ni, nj), nd, False))
        return None, float("inf")

    def dejog(self, pts, info, e):
        """出入口の直線のすぐ隣にある短い段差を、出入口を辺に沿って動かして消す"""
        ss, ts, sf, tf = info
        for end in ("src", "dst"):
            if len(pts) < 4:
                break
            if end == "src":
                a, b, nid, side = pts[1], pts[2], e["from"], ss
            else:
                a, b, nid, side = pts[-2], pts[-3], e["to"], ts
            dx, dy = b[0] - a[0], b[1] - a[1]
            if not 0.5 < abs(dx) + abs(dy) < JOG:
                continue
            if self.lay.nodes.get(nid, {}).get("shape", "process") in ROUND or nid in self.lay.groups:
                continue   # ひし形・楕円は辺の中央以外に付けると輪郭から離れる
            x, y, w, h = self.lay.rect(nid)
            port = pts[0] if end == "src" else pts[-1]
            np_ = (port[0] + dx, port[1] + dy)
            fx, fy = (np_[0] - x) / w, (np_[1] - y) / h
            if side in ("top", "bottom") and not 0.1 <= fx <= 0.9 or side in ("left", "right") and not 0.1 <= fy <= 0.9:
                continue
            if end == "src":
                pts = [np_, b] + pts[3:]
                sf = (fx, fy)
            else:
                pts = pts[:-3] + [b, np_]
                tf = (fx, fy)
            pts = simplify(pts)
        return pts, (ss, ts, sf, tf)

    def used_sides(self, nid):
        """引き終えた線のうち、この箱に付いている端がどの辺にあるか"""
        x, y, w, h = self.lay.rect(nid)
        out = set()
        for f, t, pts in self.routed:
            for end, p in ((f, pts[0]), (t, pts[-1])):
                if end != nid or f == t:
                    continue
                for side, hit in (("left", abs(p[0] - x) < 1), ("right", abs(p[0] - x - w) < 1),
                                  ("top", abs(p[1] - y) < 1), ("bottom", abs(p[1] - y - h) < 1)):
                    if hit:
                        out.add(side)
        return out

    def search_via(self, s, t, via, src, dst, out=None, into=None):
        """経由点を順に通る経路。経由点ごとに区切って探索し、つなぐ"""
        stops = [s] + [(float(x), float(y)) for x, y in via] + [t]
        pts, total = [], 0.0
        for k, (a, b) in enumerate(zip(stops, stops[1:])):
            leg, cost = self.search(a, b, src, dst, out if k == 0 else None, into if k == len(stops) - 2 else None)
            if leg is None:
                return None, float("inf")
            pts += leg if not pts else leg[1:]
            total += cost
        return simplify(pts), total

    @staticmethod
    def mids(vals):
        v = sorted(vals)
        return {(a + b) / 2 for a, b in zip(v, v[1:]) if b - a > 2 * MARGIN}

    def candidates(self, e):
        if e["from"] == e["to"]:   # 自己遷移は箱の角を回る
            base = [("right", "top"), ("top", "left"), ("bottom", "right"), ("left", "bottom")]
        else:
            base = self.auto_candidates(e)
        fs, ts = e.get("from_side"), e.get("to_side")
        if self.lay.nodes.get(e["from"], {}).get("shape") in BRANCH and e["from"] != e["to"]:
            # 分岐の候補の頂点が全部使用済みなら、空いた頂点からも出せるようにする（3本目以降の分岐）
            used = self.used_sides(e["from"])
            if all(a in used for a, _ in base):
                base = base + [(a, b) for a in SIDES if a not in used for b in SIDES if (a, b) not in base]
        if not fs and not ts:
            return base
        picked = [c for c in base if (not fs or c[0] == fs) and (not ts or c[1] == ts)]
        return picked or [(a, b) for a in ([fs] if fs else SIDES) for b in ([ts] if ts else SIDES)]

    def auto_candidates(self, e):
        (sx, sy, sw, sh), (tx, ty, tw, th) = self.lay.rect(e["from"]), self.lay.rect(e["to"])
        dx = (tx + tw / 2) - (sx + sw / 2)
        dy = (ty + th / 2) - (sy + sh / 2)
        lr = self.lay.direction != "TB"
        back = (e["from"], e["to"]) in getattr(self.lay, "back", set())
        if back:
            return [("top", "top"), ("bottom", "bottom"), ("right", "top"), ("left", "left")] if lr else \
                   [("left", "left"), ("right", "right"), ("bottom", "left"), ("top", "top")]
        horiz = [("right", "left") if dx >= 0 else ("left", "right")]
        vert = [("bottom", "top") if dy >= 0 else ("top", "bottom")]
        mixed = [("right" if dx >= 0 else "left", "top" if dy >= 0 else "bottom"),
                 ("bottom" if dy >= 0 else "top", "left" if dx >= 0 else "right")]
        first = horiz + vert if abs(dx) >= abs(dy) else vert + horiz
        return first + mixed

    def route_one(self, e, sides=None, fracs=(0.5, 0.5)):
        src, dst = e["from"], e["to"]
        # 両端の箱も避ける（出入口の直線部分は余白より長いので、探索の始点・終点は箱の外）
        best = self.best_of(e, [sides] if sides else self.candidates(e), fracs)
        if sides or src == dst or e.get("via"):
            return best
        # ふつうの向き（流れに沿った辺の組）だけだと大回りや交差になるときは、残りの辺の組も試す
        (sx, sy, sw, sh), (tx, ty, tw, th) = self.lay.rect(src), self.lay.rect(dst)
        direct = abs(sx + sw / 2 - tx - tw / 2) + abs(sy + sh / 2 - ty - th / 2)
        if best[0] is not None and best[1] <= direct + BEND + 20:
            return best
        tried = set(self.candidates(e))
        fs, ts = e.get("from_side"), e.get("to_side")
        rest = [(a, b) for a in SIDES for b in SIDES
                if (a, b) not in tried and (not fs or a == fs) and (not ts or b == ts)]
        other = self.best_of(e, rest, fracs) if rest else (None, float("inf"), None)
        return other if other[1] + SIDE_COST < best[1] else best

    def best_of(self, e, pairs, fracs):
        """出口・入口の辺の組を順に試し、最も費用の小さい経路を返す"""
        src, dst = e["from"], e["to"]
        best = (None, float("inf"), None)
        tries = []
        for ss, ts in pairs:
            tries.append((ss, ts, fracs))
            if fracs == (0.5, 0.5):
                tries += [(ss, ts, fr) for fr in self.straight_fracs(e, ss, ts)]
        for ss, ts, fr in tries:
            sp, sstub, sf = self.port(src, ss, fr[0])
            tp, tstub, tf = self.port(dst, ts, fr[1])
            into = (-OUT[ts][0], -OUT[ts][1])
            pts, cost = self.search_via(sstub, tstub, e.get("via", []), src, dst, OUT[ss], into)
            if pts is None or (fr is not fracs and len(pts) > 2):   # まっすぐ結ぶ候補は、曲がるなら使わない
                continue
            for nid, side in ((src, ss), (dst, ts)):   # 帳票の下辺は波形で、線が波の下の空白で止まる
                if side == "bottom" and self.lay.nodes.get(nid, {}).get("shape") == "document" \
                        and side != e.get("from_side" if nid == src else "to_side"):
                    cost += OVERLAP_COST / 5
            if src == dst:   # 自己遷移は、他の線が付いていない辺を使う
                used = self.used_sides(src)
                cost += OVERLAP_COST * ((ss in used) + (ts in used))
            elif self.lay.nodes.get(src, {}).get("shape") in BRANCH and not e.get("from_side"):
                # 分岐の線は、他の線が付いていない頂点から出す。同じ頂点から出すと、どの条件の線か見分けにくい
                cost += OVERLAP_COST / 2 * (ss in self.used_sides(src))
            if cost < best[1]:
                best = ([sp] + pts + [tp], cost, (ss, ts, sf, tf))
        return best

    def straight_fracs(self, e, ss, ts):
        """向かい合う辺どうしで、両端の箱が線の向きと直交する方向に重なっていれば、その重なりを通る
        まっすぐな線の出入口（比率）の候補を返す。幅の広い箱（層の帯など）へ上の箱から入る線を、中央へ寄せて
        曲げずに済ませる。重なりの中央が枠の見出しの文字にかかるときのために、中央から外へ向かって5か所を返す。
        ひし形・楕円・枠・経由点のある線は対象外"""
        src, dst = e["from"], e["to"]
        if src == dst or e.get("via") or {ss, ts} not in ({"top", "bottom"}, {"left", "right"}) or ss == ts:
            return []
        for nid in (src, dst):
            if nid in self.lay.groups or self.lay.nodes[nid].get("shape", "process") in ROUND:
                return []
        (sx, sy, sw, sh), (tx, ty, tw, th) = self.lay.rect(src), self.lay.rect(dst)
        if ss in ("top", "bottom"):
            lo, hi, a0, al, b0, bl = max(sx, tx) + 10, min(sx + sw, tx + tw) - 10, sx, sw, tx, tw
        else:
            lo, hi, a0, al, b0, bl = max(sy, ty) + 10, min(sy + sh, ty + th) - 10, sy, sh, ty, th
        if hi < lo:
            return []
        out = []
        for k in (2, 1, 3, 0, 4):
            at = round(lo + (hi - lo) * k / 4)
            fa, fb = (at - a0) / al, (at - b0) / bl
            if not (abs(fa - 0.5) < 0.01 and abs(fb - 0.5) < 0.01) and (fa, fb) not in out:
                out.append((fa, fb))
        return out

    def route_all(self):
        # まっすぐ結べる線、短い線から順に引く。長い戻り線が先だと、主の流れの線がよけて曲がる
        back = getattr(self.lay, "back", set())

        def priority(e):
            (sx, sy, sw, sh), (tx, ty, tw, th) = self.lay.rect(e["from"]), self.lay.rect(e["to"])
            dx, dy = abs(sx + sw / 2 - tx - tw / 2), abs(sy + sh / 2 - ty - th / 2)
            return (e["from"], e["to"]) in back, min(dx, dy) > 1, dx + dy
        order = sorted(self.lay.edges, key=priority)
        chosen, first = {}, {}
        for e in order:
            pts, cost, info = self.route_one(e)
            if pts is None:
                chosen[id(e)] = None
                continue
            chosen[id(e)] = info
            first[id(e)] = simplify(pts)
            self.routed.append((e["from"], e["to"], first[id(e)]))
        # 同じ辺に複数の線が付く四角い箱は、出入口をずらして引き直す
        uses = {}
        for e in order:
            info = chosen[id(e)]
            if not info:
                continue
            ss, ts = info[0], info[1]
            uses.setdefault((e["from"], ss), []).append((e, 0))
            uses.setdefault((e["to"], ts), []).append((e, 1))
        frac = {}
        nth = {id(e): i for i, e in enumerate(self.lay.edges)}   # 同じ2つの箱を結ぶ線は、spec に書いた順に並べる
        for (nid, side), lst in uses.items():
            if len(lst) < 2 or self.lay.nodes.get(nid, {}).get("shape", "process") in ROUND or nid in self.lay.groups:
                continue
            loop = any(e["from"] == e["to"] for e, _ in lst)
            looks = {(e.get("kind"), bool(e.get("dashed")), bool(e.get("both")), tuple(e.get("card") or ()),
                      e.get("style"), str(e.get("class"))) for e, _ in lst}
            labeled = sum(1 for e, _ in lst if e.get("label"))
            # 全部入る線か全部出る線で、見た目も同じなら1点にまとめて幹にする。種類の違う線（汎化と依存など）を
            # 1点にまとめると、1本の線が箱の横を通り抜けているように見える。ラベル付きの線が2本以上ある
            # （状態遷移の「リセット」と「電源ON」など）と、矢じりを共有してどの遷移の矢印か見分けられない
            if len({end for _, end in lst}) == 1 and not loop and len(looks) == 1 and labeled <= 1:
                continue
            others = []
            for e, end in lst:
                other = e["to"] if end == 0 else e["from"]
                ox, oy, ow, oh = self.lay.rect(other)
                key = oy + oh / 2 if side in ("left", "right") else ox + ow / 2
                others.append((*turn_rank(first[id(e)][::-1] if end else first[id(e)], side), key, nth[id(e)], id(e), end))
            others.sort()
            bx, by, bw, bh = self.lay.rect(nid)
            mid = by + bh / 2 if side in ("left", "right") else bx + bw / 2
            on = [k for k, (_, _, key, _, _, _) in enumerate(others) if abs(key - mid) < 1]
            for k, (_, _, _, _, eid, end) in enumerate(others):
                if len(on) == 1:   # 真向かいの箱へ行く線は辺の中央からまっすぐ出し、残りをその両側に分ける
                    c = on[0]
                    frac[(eid, end)] = 0.5 if k == c else (0.5 * (k + 1) / (c + 1) if k < c else
                                                           0.5 + 0.5 * (k - c) / (len(others) - c))
                else:
                    frac[(eid, end)] = (k + 1) / (len(others) + 1)
        self.routed = []
        result = {}
        failed = []
        for e in order:
            info = chosen[id(e)]
            if not info:
                failed.append(e)
                result[id(e)] = None
                continue
            fr = (frac.get((id(e), 0), 0.5), frac.get((id(e), 1), 0.5))
            pts, cost, info2 = self.route_one(e, (info[0], info[1]), fr)
            if pts is None:
                pts, cost, info2 = self.route_one(e)
            if pts is None:
                failed.append(e)
                result[id(e)] = None
                continue
            pts, info2 = self.dejog(simplify(pts), info2, e)
            self.routed.append((e["from"], e["to"], pts))
            result[id(e)] = (pts, info2)
        return result, failed


def turn_rank(pts, side):
    """箱の辺から出た線 pts が最初にどちらへ曲がるかで、辺の上での並び順を決める。戻り値は (組, 組の中の順)。
    左右の辺なら上へ曲がる線を上に、下へ曲がる線を下に置き、下へ曲がる線どうしは遠くで曲がるほうを上にする
    （近くで曲がる線の縦の部分を、遠くへ行く線の横の部分が横切らない）。上下の辺も左右に読み替えて同じ"""
    along = 0 if side in ("left", "right") else 1   # 辺から離れる向きの軸
    for (a, b) in zip(pts, pts[1:]):
        step = b[1 - along] - a[1 - along]
        if abs(step) > 0.01:
            far = abs(a[along] - pts[0][along])
            return (0, far) if step < 0 else (2, -far)
    return 1, 0


def crosses(a, b, p, q):
    """これから引く線分 ab（経路探索の1歩）が、引き終えた線分 pq を横切るか。探索の格子点の上で交わると
    1歩ごとの端点に当たるので、ab の側は片方の端を含めて数える（端を両方除くと、格子点の上の交差を見逃す）"""
    if a[1] == b[1] and p[0] == q[0]:
        return min(a[0], b[0]) <= p[0] < max(a[0], b[0]) and min(p[1], q[1]) < a[1] < max(p[1], q[1])
    if a[0] == b[0] and p[1] == q[1]:
        return min(a[1], b[1]) <= p[1] < max(a[1], b[1]) and min(p[0], q[0]) < a[0] < max(p[0], q[0])
    return False


def simplify(pts):
    out = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < 0.01 and abs(out[-1][1] - p[1]) < 0.01:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < 0.01 and abs(b[0] - c[0]) < 0.01) or (abs(a[1] - b[1]) < 0.01 and abs(b[1] - c[1]) < 0.01):
            out.pop(i)
        else:
            i += 1
    return out


def box_sides(r):
    x, y, w, h = r
    return [((x, y), (x + w, y)), ((x, y + h), (x + w, y + h)), ((x, y), (x, y + h)), ((x + w, y), (x + w, y + h))]


def point_at(pts, rel):
    """線の上の、相対位置 rel（-1〜1）の点"""
    lens = [abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pts, pts[1:])]
    rest = (rel + 1) / 2 * sum(lens)
    for (a, b), n in zip(zip(pts, pts[1:]), lens):
        if rest <= n or n == 0:
            f = rest / n if n else 0
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        rest -= n
    return pts[-1]


def seg_hits_box(a, b, box):
    x, y, w, h = box
    if abs(a[1] - b[1]) < 0.01:
        return y < a[1] < y + h and min(a[0], b[0]) < x + w and max(a[0], b[0]) > x
    return x < a[0] < x + w and min(a[1], b[1]) < y + h and max(a[1], b[1]) > y


# ラベルの置き方。draw.io の文字のそろえで線の脇に出すので、人が箱を動かしてもラベルが線に付いてくる
LABEL_SIDES = {
    "above": "verticalAlign=bottom;spacingBottom=2;", "below": "verticalAlign=top;spacingTop=2;",
    "right": "align=left;spacingLeft=6;", "left": "align=right;spacingRight=6;", "on": "",
}


def label_box(px, py, lw, lh, side):
    """線上の点 (px, py) に side の置き方で付けたラベルの外接矩形"""
    return {"above": (px - lw / 2, py - lh - 2, lw, lh), "below": (px - lw / 2, py + 2, lw, lh),
            "right": (px + 6, py - lh / 2, lw, lh), "left": (px - 6 - lw, py - lh / 2, lw, lh),
            "on": (px - lw / 2, py - lh / 2, lw, lh)}[side]


def label_pos(pts, text, others, rects, borders, branch=False):
    """ラベルの置き場所を選ぶ。戻り値は (線全体の中での相対位置 -1〜1, 置き方)。
    横の線は線の上、縦の線は線の右を先に試し、他の線・箱・枠の辺に重なるときだけ反対側か線の上に置く。
    分岐から出る線（branch）は、どの分岐の条件か分かるように出口の近くに置く"""
    own = list(zip(pts, pts[1:]))
    lens = [abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in own]
    total = sum(lens) or 1
    rows = text.split("<br>")
    lw, lh = max(edge_label_width(t) for t in rows), 17 * len(rows)
    best = None
    for k, (a, b) in enumerate(own):
        horiz = abs(a[1] - b[1]) < 0.01
        size = lw if horiz else lh
        spots = {0.5, 0.35, 0.65}
        if lens[k]:   # 線分の両端から 12px 離した所（端の矢印や曲がり角に文字がかからない所）
            spots |= {(size / 2 + 12) / lens[k], 1 - (size / 2 + 12) / lens[k]}
            if branch and k < 2:   # 出口の近くが箱や別の線でふさがっているとき、少しずつ離した所も見る
                spots |= {(size / 2 + 12 + 20 * n) / lens[k] for n in range(1, 8)}
        for frac in sorted(f for f in spots if 0 < f < 1):
            px, py = a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac
            for rank, side in enumerate(("above", "below", "on") if horiz else ("right", "left", "on")):
                box = label_box(px, py, lw, lh, side)
                grow = (box[0] - 3, box[1] - 3, lw + 6, lh + 6)
                hits = sum(seg_hits_box(p, q, grow) for seg in others for p, q in zip(seg, seg[1:]))
                hits += sum(1 for r in rects if not (grow[0] + grow[2] <= r[0] or r[0] + r[2] <= grow[0] or
                                                     grow[1] + grow[3] <= r[1] or r[1] + r[3] <= grow[1]))
                hits += sum(seg_hits_box(p, q, grow) for p, q in borders)   # 枠の辺にまたがると、どちらの文字か分からない
                hits += sum(seg_hits_box(p, q, box) for j, (p, q) in enumerate(own) if j != k)
                room = min(frac, 1 - frac) * lens[k] - size / 2   # 文字の端から線分の端まで
                tight = room < 9 if side != "on" else room < 14
                along = sum(lens[:k]) + lens[k] * frac
                far = along if branch else abs(along - total / 2) * 0.5 - min(lens[k], 200)
                score = (hits, tight, rank, far)
                if best is None or score < best[0]:
                    best = (score, round(2 * along / total - 1, 3), side)
    return best[1], best[2]


# ---------------------------------------------------------------- 書き出し

def fmt(v):
    """座標は 0.5 刻みで書く。辺の中央（幅が奇数の箱）を整数に丸めると、ひし形の頂点から接続点が外れる"""
    r = round(v * 2) / 2
    return str(int(r)) if r == int(r) else f"{r:.1f}"


def merge_style(base, *extra):
    """draw.io のスタイル文字列を key=value 単位で後勝ちにマージする。値の無い語（rhombus など）は形の指定として先頭に置く"""
    words, kv = [], {}
    for st in (base,) + extra:
        for part in (st or "").split(";"):
            part = part.strip()
            if not part:
                continue
            k, eq, v = part.partition("=")
            if eq:
                kv[k] = v
            elif k not in words:
                words.append(k)
    if "shape" in kv:   # shape= を上書きしたら、既定の形の語（rhombus・ellipse など）は落とす
        words = [w for w in words if w in ("html", "text")]
    return "".join(f"{w};" for w in words) + "".join(f"{k}={v};" for k, v in kv.items())


def user_style(page, it):
    """要素の class（ページの styles と、どのページでも使える CLASSES を参照）と style を順に重ねた文字列"""
    classes = {**CLASSES, **(EDGE_CLASSES if "from" in it else {}), **page.get("styles", {})}
    names = it.get("class", [])
    names = [names] if isinstance(names, str) else names
    for n in names:
        if n not in classes:
            raise SpecError(f"「{it.get('id', it.get('from', '?'))}」の class=\"{n}\" がページの styles に無い")
    return ";".join([classes[n] for n in names] + [it.get("style", "")])


PAGE_MARGIN = 20
A4 = (1169, 827)


def fit_page(lay, routes, label_boxes):
    """図の左上を用紙の余白の位置へ寄せる移動量と、図が収まる用紙の大きさを返す"""
    rects = [lay.rect(i) for i in list(lay.nodes) + list(lay.groups)] + label_boxes
    for i, n in lay.nodes.items():   # 人型は名前が形の下に出る
        if n.get("shape") == "actor" and n.get("label"):
            x, y, w, h = lay.rect(i)
            tw = max(text_width(t) for t in n["label"].split("<br>"))
            rects.append((x + (w - tw) / 2, y + h, tw, 22))
    points = [p for r in routes.values() if r for p in r[0]]
    x0 = min([r[0] for r in rects] + [p[0] for p in points])
    y0 = min([r[1] for r in rects] + [p[1] for p in points])
    w = max([r[0] + r[2] for r in rects] + [p[0] for p in points]) - x0 + PAGE_MARGIN * 2
    h = max([r[1] + r[3] for r in rects] + [p[1] for p in points]) - y0 + PAGE_MARGIN * 2
    page_w, page_h = A4 if w >= h * 0.9 else A4[::-1]
    up = lambda v: int(-(-v // 10) * 10)   # noqa: E731
    return (round(PAGE_MARGIN - x0), round(PAGE_MARGIN - y0)), (max(page_w, up(w)), max(page_h, up(h)))


def page_xml(page, idx):
    if page.get("layout") == "sequence":
        body, warns = sequence_xml(page, idx)
        for w in warns:
            print(f"WARN   [{page.get('name', idx)}] {w}")
        return body, []
    lay = Layout(page)
    lay.layout()
    router = Router(lay)
    routes, failed = router.route_all()
    borders = [seg for gid in lay.groups for seg in box_sides(lay.rect(gid))]
    labels, boxes = {}, []
    rects = [lay.rect(n) for n in lay.nodes]
    for e in lay.edges:
        r = routes.get(id(e))
        if r and e.get("label"):
            pts = r[0]
            others = [q for _, _, q in router.routed if q is not pts]
            # 分岐から出る線と、同じ箱から条件付きで分かれる線は、出口の近くにラベルを置く
            branch = lay.nodes.get(e["from"], {}).get("shape") in BRANCH or \
                sum(1 for x in lay.edges if x["from"] == e["from"] and x.get("label")) > 1
            at, side = label_pos(pts, e["label"], others, rects + boxes, borders, branch)
            labels[id(e)] = (at, side)
            x, y = point_at(pts, at)
            rows = e["label"].split("<br>")
            boxes.append(label_box(x, y, max(edge_label_width(t) for t in rows), 17 * len(rows), side))
    (dx, dy), (page_w, page_h) = fit_page(lay, routes, boxes)
    out = []
    name = page.get("name", f"ページ{idx}")
    out.append(f'  <diagram id="page{idx}" name={quoteattr(name)}>')
    out.append(f'    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" page="1" '
               f'pageWidth="{page_w}" pageHeight="{page_h}"><root>')
    out.append('      <mxCell id="0"/><mxCell id="1" parent="0"/>')
    emitted = set()

    def emit(iid):
        if iid in emitted:
            return
        it = lay.item(iid)
        if it.get("in"):
            emit(it["in"])
        emitted.add(iid)
        x, y = lay.rel[iid]
        w, h = lay.size[iid]
        parent = it.get("in") or "1"
        if parent == "1":
            x, y = x + dx, y + dy
        if iid in lay.groups:
            if it.get("kind") == "lane":
                style = f"swimlane;horizontal={1 if lay.vlanes else 0};startSize={LANE_HEAD};{LANE_STYLE}"
            else:
                style = FRAME_STYLE
        else:
            style = STYLES.get(it.get("shape", "process"), STYLES["process"])
            if not it.get("label") and it.get("shape") in FIXED:
                style += "noLabel=1;"
        style = merge_style(style, user_style(page, it))
        out.append(f'      <mxCell id={quoteattr(iid)} value={quoteattr(it.get("label", ""))} '
                   f'style={quoteattr(style)} vertex="1" parent={quoteattr(parent)}>'
                   f'<mxGeometry x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" as="geometry"/></mxCell>')
        if it.get("shape") in LIST and iid in lay.nodes:
            emit_rows(iid, it, w)

    def emit_rows(iid, it, w):
        """クラス・エンティティの中の行。id は <箱の id>__f<番号>（属性）/ __sep / __m<番号>（操作）"""
        y = ROW_H
        rows = [(f"{iid}__f{i}", t, ROW_STYLE, ROW_H) for i, t in enumerate(it.get("fields", []))]
        if it.get("methods"):
            rows.append((f"{iid}__sep", "", SEP_STYLE, SEP_H))
            rows += [(f"{iid}__m{i}", t, ROW_STYLE, ROW_H) for i, t in enumerate(it["methods"])]
        for rid, text, st, h in rows:
            out.append(f'      <mxCell id={quoteattr(rid)} value={quoteattr(text)} style={quoteattr(st)} '
                       f'vertex="1" parent={quoteattr(iid)}>'
                       f'<mxGeometry y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" as="geometry"/></mxCell>')
            y += h

    for gid in [l["id"] for l in lay.lanes] + list(lay.groups) + list(lay.nodes):
        emit(gid)
    for n, e in enumerate(lay.edges):
        eid = e.get("id") or f"e_{e['from']}_{e['to']}" + (f"_{n}" if any(
            x is not e and x["from"] == e["from"] and x["to"] == e["to"] for x in lay.edges) else "")
        # 交差する箇所は後に描く線が弧で跳び越す（交差と合流を見分けられるように）
        style = EDGE_STYLE
        if e.get("dashed"):
            style += "dashed=1;"
        if e.get("both"):
            style += "startArrow=classic;"
        if e.get("kind"):
            if e["kind"] not in EDGE_KINDS:
                raise SpecError(f"線「{e['from']} → {e['to']}」の kind=\"{e['kind']}\" は使えない。使える値: {', '.join(EDGE_KINDS)}")
            style = merge_style(style, EDGE_KINDS[e["kind"]])
        if e.get("card"):
            ends = e["card"]
            if len(ends) != 2 or any(c not in CARD for c in ends):
                raise SpecError(f"線「{e['from']} → {e['to']}」の card は [from 側, to 側] で、値は {' / '.join(CARD)}")
            style = merge_style(style, f"startArrow={CARD[ends[0]]};startFill=0;startSize=10;"
                                       f"endArrow={CARD[ends[1]]};endFill=0;endSize=10;")
        r = routes.get(id(e))
        style = merge_style(style, user_style(page, e))
        geo = '<mxGeometry relative="1" as="geometry"/>'
        if r:
            pts, (ss, ts, sf, tf) = r
            # style で shape= を差し替えた箱は外接矩形と輪郭がずれるので、接続点を輪郭へ投影させる
            per = ["shape=" in user_style(page, lay.item(e[k])) for k in ("from", "to")]
            style += (f"exitX={sf[0]:.6g};exitY={sf[1]:.6g};exitDx=0;exitDy=0;exitPerimeter={int(per[0])};"
                      f"entryX={tf[0]:.6g};entryY={tf[1]:.6g};entryDx=0;entryDy=0;entryPerimeter={int(per[1])};")
            inner = "".join(f'<mxPoint x="{fmt(x + dx)}" y="{fmt(y + dy)}"/>' for x, y in pts[1:-1])
            at, side = labels.get(id(e), (0, "on"))
            style = merge_style(style, LABEL_SIDES[side], user_style(page, e))
            geo = (f'<mxGeometry x="{at}" relative="1" as="geometry">'
                   + (f'<Array as="points">{inner}</Array>' if inner else "") + '</mxGeometry>')
        out.append(f'      <mxCell id={quoteattr(eid)} value={quoteattr(e.get("label", ""))} '
                   f'style={quoteattr(style)} edge="1" parent="1" source={quoteattr(e["from"])} '
                   f'target={quoteattr(e["to"])}>{geo}</mxCell>')
    out.append('    </root></mxGraphModel>')
    out.append('  </diagram>')
    return out, [(name, e) for e in failed]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("spec")
    p.add_argument("-o", "--output", required=False)
    try:
        a = p.parse_args()
    except SystemExit as e:
        return e.code
    try:
        spec = json.load(open(a.spec, encoding="utf-8-sig"))
        pages = spec["pages"] if "pages" in spec else [spec]
        lines, failed = ["<mxfile>"], []
        for i, page in enumerate(pages, 1):
            check_keys(page)
            body, f = page_xml(page, i)
            lines += body
            failed += f
        lines.append("</mxfile>")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, SpecError) as e:
        print(f"ERROR  spec.json を処理できない: {type(e).__name__ + ': ' if isinstance(e, (LookupError, TypeError, AttributeError, RecursionError)) else ''}{e}")
        return 2
    out = a.output or a.spec.replace(".spec.json", "") + ".drawio"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    for name, e in failed:
        print(f"WARN   [{name}] 線「{e['from']} → {e['to']}」の経路が見つからない。箱の pos を離すか、枠の外に出す")
    print(f"OK     {out}（{len(pages)} ページ、経路なし {len(failed)} 本）")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
