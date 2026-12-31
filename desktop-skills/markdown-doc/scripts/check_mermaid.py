#!/usr/bin/env python3
"""Markdown の mermaid 図を実際に描いて、レイアウトの崩れを機械で拾う。

mermaid は配置をブラウザの中で決めるので、ソースを読んでも線がどこを通るかは分からない。
render_mermaid.cjs がヘッドレス Chromium で描いて箱・線・ラベルの座標を返し、ここで判定する。
問題のある図だけを1件1行で出す。画像は作らない（--png を付けたときだけ撮る）。

検査項目:
  ERROR PARSE    構文エラーで描けない
  ERROR THROUGH  線が、自分の始点・終点でない箱の内側を 8px 以上通っている
  WARN  GRAZE    線が、そういう箱の角や縁をかすめている（内側に入るのは 8px 未満）
  ERROR CLUSTER  線が、始点も終点も入っていないサブグラフの内側を横切っている
  ERROR TITLE    線が、サブグラフの見出しの文字の上を通っている
  ERROR OVERLAP  箱同士、箱とサブグラフの枠、サブグラフ同士が重なっている（入れ子は除く）
  ERROR LABEL    線のラベルが、箱・別のラベル・別の線に重なっている
  ERROR SAMELINE 始点も終点も異なる2本の線が、20px 以上同じところを通っている
  WARN  PARALLEL 2本の線が 8px 以内の間隔で 40px 以上並走している（二重線に見える。同じ箱につながる線も対象）
  ERROR CLIP     ラベルの文字が枠に収まっていない
  WARN  CLIPFONT --font で渡したフォントに差し替えると、ラベルの文字が枠からはみ出す（--font を付けたときだけ）
  WARN  CROSS    始点も終点も異なる線同士が交差している（図ごとに件数と例を1行）
  WARN  DETOUR   線が、始点と終点の直線距離の2倍を超えて遠回りしている
  WARN  LONGLABEL 箱のラベルが全角 30 字、線のラベルが全角 14 字ぶんを超えている（半角は 0.5 字。説明文は図の外へ）
  WARN  COLOR    決めた配色（references/figures.md の6節）以外の色を classDef・style・linkStyle で使っている

線と箱を取り出せるのは、mermaid が箱を g.node、線を data-edge の path で描く図
（flowchart・stateDiagram・classDiagram など）。sequenceDiagram・gantt・timeline などは構文（PARSE）だけを見る。

使い方:
  python check_mermaid.py <file.md|file.mmd> [...] [--font "<CSS font-family>"] [--png <dir>] [--sheet <dir>]
                          [--deps <dir>] [--node <node の実行ファイル>]

  --font  読者の環境のフォント（例 "Meiryo"）。描いた後にこのフォントへ差し替えて、文字が枠に収まるかを測り直す。
          mermaid は描いた環境のフォントで枠の大きさを決めるので、閲覧先のフォントが違うと見切れる。
          差し替えの効果は検査する PC にそのフォントが入っているときだけ出る。--png の画像も差し替え後になる
  --png   各図を <dir>/<通し番号>-<ファイル名>-<行番号>.png に撮る。機械検査で判断がつかないときだけ使う
  --sheet --png と同じく各図を撮り、さらに全図を図の名前つきで並べた一覧画像（コンタクトシート）
          <dir>/sheet-<n>.png を作って最後にパスを出す（並べ方は contact_sheet.js）。目視はシートを開き、
          見出しに「n% に縮小」とある図で細部が読めないときだけ個別の PNG を開く
  --deps  --install で playwright を入れる・入れた場所（その下の node_modules を探す）。省略時は環境変数
          MERMAID_CHECK_DEPS、無ければ利用者のキャッシュフォルダの mermaid-check。npm のグローバルも探す
  --install  playwright（npm）と Playwright の Chromium が無ければ入れる。通信できる環境（claude.ai で
          パッケージ取得が許されているとき）だけで使う。既定では入れずに終了コード 2 で止める

デスクトップ版（claude.ai・M365 Copilot のサンドボックス用）の違い:
  - mermaid は assets/mermaid.min.js（v11、MIT。assets/mermaid-LICENSE.txt）を使う。npm からは取らない
  - 描画は Node.js の playwright（render_mermaid.cjs）を先に試し、無ければ Python の playwright
    （render_mermaid_py.py）で描く。測定処理は両方とも mermaid_measure.js
  - Playwright 同梱の Chromium が無ければ、MERMAID_CHROMIUM・/opt/pw-browsers/chromium・PATH の
    chromium / google-chrome を順に試す
  - 自動導入は既定でしない（M365 は通信できず、待つだけになるため）

終了コード: 0 = ERROR なし（WARN のみも 0） / 1 = ERROR あり
          2 = 引数の誤り・ファイルが読めない・Playwright か Chromium が無い・導入に失敗した
          3 = ERROR なしだが、図の日本語の半分以上がブラウザで空白か豆腐になった（NO_TEXT。字ごとに canvas に描いた画素で判定。文字の収まりは未確認）
和文フォント: 図に日本語があれば、描く前に ja_font.py で和文フォントを探し、無ければ同梱の Noto Sans JP
（assets/fonts/。SIL OFL 1.1）を入れる。描けたかは画素で確かめ、描けていなければ NO_TEXT を出して終了コード 3
外部への通信: しない（--install のときの npm を除く）。描画するページからの通信は
render_mermaid.cjs / render_mermaid_py.py がすべて遮断する。遮断した通信があれば WARN で件数を出す。
依存: Python は標準ライブラリのみ。別に Playwright（Node.js 版か Python 版）と Chromium
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ja_font  # noqa: E402  和文フォントが無ければ同梱の Noto Sans JP を入れる

RENDERER = os.path.join(HERE, "render_mermaid.cjs")
RENDERER_PY = os.path.join(HERE, "render_mermaid_py.py")
INSTALL_HINT = """\
mermaid はスキルに同梱している（assets/mermaid.min.js）。要るのは Playwright（Node.js 版か Python 版）と Chromium。
通信できる環境（claude.ai など）で入れる場合は --install を付けて再実行する。手で入れる場合:
  npm install --prefix <dir> playwright
  node <dir>/node_modules/playwright/cli.js install chromium
  入れた <dir> は --deps か環境変数 MERMAID_CHECK_DEPS で渡す"""
NPM_PACKAGES = {"playwright": "playwright"}

INSET = 3.0         # 箱の縁から内側へこの距離より深く入ったら「内側を通った」とみなす
MIN_GRAZE = 8.0     # 箱の内側をこの長さ以上通ったら THROUGH。これ未満は角をかすめただけ（GRAZE）
END_SNAP = 10.0     # 線の端からこの距離以内の箱を、その線の始点・終点とみなす
SAME_GAP = 2.0      # 2本の線がこの距離以内なら同じところを通っている
MIN_RUN = 20.0      # SAMELINE・CLUSTER とみなす長さ
PARALLEL_GAP = 8.0  # これ以内の間隔で並ぶ2本の線は二重線に見える
PARALLEL_RUN = 40.0
NEAR_END = 25.0     # 共通の箱からこの距離以内は、線が集まって当然なので PARALLEL を問わない
DETOUR_RATIO = 2.0
DETOUR_MIN = 120.0  # 直線距離との差がこれ未満の遠回りは問わない
LONG_NODE = 30      # 箱のラベルの長さの上限（全角換算。半角は 0.5 字。12字×2行に余裕を見た値）
LONG_EDGE = 14      # 線のラベルの長さの上限（全角換算）
# references/figures.md の6節の classDef で使う色（visual-pptx-slides の navy と同じ値）。ここを直したら figures.md もそろえる
PALETTE = {"E8EEF5", "3A6A9E", "262626", "F6EDE4", "9C5F33", "E7F0EA", "4A7A64", "F8E5DA", "A9442C",
           "1F5A8C", "174A75", "FFFFFF", "F3F6FA", "C5D0DC", "9AA3AE", "E4EDF7", "E1F0EF", "2B7A78",
           "ECE8F5", "6A5A9A"}
COLOR_PROP = re.compile(r"\b(?:fill|stroke|color)\s*:\s*([^,;\s]+)", re.I)
STYLE_LINE = re.compile(r"^\s*(classDef|style|linkStyle)\b(.*)$")
FENCE = re.compile(r"^((?:\s*(?:>|[-*+]\s|\d+[.)]\s))*)\s*(`{3,}|~{3,})\s*([^`]*)$")   # 引用・リストの中の囲みも拾う


def extract(path):
    """(行番号, ソース) の一覧。.md は ```mermaid の中身、それ以外はファイル全体"""
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    if not path.lower().endswith((".md", ".markdown")):
        return [(1, "\n".join(lines))]
    out, i = [], 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        quote, fence, start, body = m.group(1).count(">"), m.group(2), i + 2, []
        close = re.compile(r"[\s>]*%s{%d,}\s*$" % (re.escape(fence[0]), len(fence)))
        i += 1
        while i < len(lines) and not close.match(lines[i]):
            body.append(re.sub(r"^\s*(?:>\s?){1,%d}" % quote, "", lines[i]) if quote else lines[i])
            i += 1
        if re.match(r"mermaid\b", m.group(3)):   # 別の言語の囲みの中に書いた mermaid（書き方の見本）は図ではない
            out.append((start, "\n".join(body)))
        i += 1
    return out


# ---- 幾何 ----

def inside(p, b, inset=INSET):
    return b[0] + inset < p[0] < b[0] + b[2] - inset and b[1] + inset < p[1] < b[1] + b[3] - inset


def dist_to_box(p, b):
    dx = max(b[0] - p[0], 0, p[0] - (b[0] + b[2]))
    dy = max(b[1] - p[1], 0, p[1] - (b[1] + b[3]))
    return math.hypot(dx, dy)


def overlap(a, b, tol=2.0):
    return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > tol
            and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > tol)


def contains(outer, inner, tol=1.0):
    return (outer[0] - tol <= inner[0] and outer[1] - tol <= inner[1]
            and inner[0] + inner[2] <= outer[0] + outer[2] + tol
            and inner[1] + inner[3] <= outer[1] + outer[3] + tol)


def seg_dist(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    L = ax * ax + ay * ay
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / L))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)


def poly_dist(p, pts):
    return min(seg_dist(p, pts[k], pts[k + 1]) for k in range(len(pts) - 1))


def seg_cross(p1, p2, q1, q2):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(q1, q2, p1), orient(q1, q2, p2)
    d3, d4 = orient(p1, p2, q1), orient(p1, p2, q2)
    return d1 * d2 < 0 and d3 * d4 < 0


def length(pts):
    return sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(len(pts) - 1))


def longest_run(flags, pts):
    """flags が True の連続区間のうち、最も長いものの長さ"""
    best = cur = 0.0
    for k in range(1, len(pts)):
        if flags[k] and flags[k - 1]:
            cur += math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1])
            best = max(best, cur)
        else:
            cur = 0.0
    return best


def short(text, n=20):
    text = text or "（無題）"
    return text if len(text) <= n else text[:n] + "…"


# ---- 判定 ----

def endpoint(p, nodes, clusters):
    """線の端点 p につながる箱。('n', i) か ('c', i)。見つからなければ None"""
    best, key = END_SNAP, None
    for i, n in enumerate(nodes):
        d = dist_to_box(p, n["box"])
        if d <= best:
            best, key = d, ("n", i)
    if key:
        return key
    for i, c in enumerate(clusters):
        b = c["box"]
        d = min(abs(p[0] - b[0]), abs(p[0] - b[0] - b[2]), abs(p[1] - b[1]), abs(p[1] - b[1] - b[3]))
        if d <= best and dist_to_box(p, b) <= END_SNAP:
            best, key = d, ("c", i)
    return key


def check(r):
    """1枚分の座標から (重大度, コード, 説明) の一覧を返す"""
    if r.get("parseError"):
        lines = [x.strip() for x in r["parseError"].strip().splitlines() if x.strip()]
        # 先頭の「Parse error on line N:」と、末尾の「Expecting ..., got 'X'」の got だけを残す（間はソースの抜粋）
        msg = lines[0] if lines else "描けない"
        got = re.search(r"got '[^']*'", lines[-1]) if len(lines) > 1 else None
        if got:
            msg += " " + got.group(0)
        elif len(lines) > 1:
            msg += " " + lines[-1][:120]
        return [("ERROR", "PARSE", msg[:200])]
    found = []
    nodes, clusters, edges, labels = r.get("nodes", []), r.get("clusters", []), r.get("edges", []), r.get("labels", [])

    def name(key):
        if key is None:
            return "?"
        return short(nodes[key[1]]["label"] if key[0] == "n" else clusters[key[1]]["label"], 12)

    ends = []
    for e in edges:
        pts = e["points"]
        ends.append((endpoint(pts[0], nodes, clusters), endpoint(pts[-1], nodes, clusters)))

    def ename(k):
        return f"{name(ends[k][0])}→{name(ends[k][1])}"

    def inner_box(key):
        return nodes[key[1]]["box"] if key[0] == "n" else clusters[key[1]]["box"]

    for k, e in enumerate(edges):
        pts, (s, t) = e["points"], ends[k]
        mine = {x for x in (s, t) if x}
        for i, n in enumerate(nodes):
            if ("n", i) in mine:
                continue
            flags = [inside(p, n["box"]) for p in pts]
            if longest_run(flags, pts) >= MIN_GRAZE:
                found.append(("ERROR", "THROUGH", f"線 {ename(k)} が箱「{short(n['label'])}」の中を通っている"))
            elif any(flags):
                found.append(("WARN", "GRAZE", f"線 {ename(k)} が箱「{short(n['label'])}」の角・縁をかすめている"))
        for i, c in enumerate(clusters):
            if ("c", i) in mine:
                continue
            if c.get("title") and any(inside(p, c["title"], 0) for p in pts):
                found.append(("ERROR", "TITLE", f"線 {ename(k)} がサブグラフ「{short(c['label'])}」の見出しの上を通っている"))
            if any(contains(c["box"], inner_box(x)) for x in mine):
                continue
            run = longest_run([inside(p, c["box"]) for p in pts], pts)
            if run >= MIN_RUN:
                found.append(("ERROR", "CLUSTER",
                              f"線 {ename(k)} が無関係のサブグラフ「{short(c['label'])}」を {run:.0f}px 横切っている"))

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i]["box"], nodes[j]["box"]
            if overlap(a, b) and not contains(a, b) and not contains(b, a):
                found.append(("ERROR", "OVERLAP", f"箱「{short(nodes[i]['label'])}」と「{short(nodes[j]['label'])}」が重なっている"))
    for i, c in enumerate(clusters):
        for n in nodes:
            if overlap(c["box"], n["box"]) and not contains(c["box"], n["box"]):
                found.append(("ERROR", "OVERLAP", f"箱「{short(n['label'])}」がサブグラフ「{short(c['label'])}」の枠にかかっている"))
        for j in range(i + 1, len(clusters)):
            a, b = c["box"], clusters[j]["box"]
            if overlap(a, b) and not contains(a, b) and not contains(b, a):
                found.append(("ERROR", "OVERLAP", f"サブグラフ「{short(c['label'])}」と「{short(clusters[j]['label'])}」が重なっている"))

    for li, lab in enumerate(labels):
        b = lab["box"]
        cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
        own = next((k for k, e in enumerate(edges) if lab.get("edge") and e.get("id") == lab["edge"]), None)
        if own is None and edges:
            own = min(range(len(edges)), key=lambda k: poly_dist((cx, cy), edges[k]["points"]))
        for n in nodes:
            if overlap(b, n["box"]):
                found.append(("ERROR", "LABEL", f"線のラベル「{short(lab['label'])}」が箱「{short(n['label'])}」に重なっている"))
        for other in labels[li + 1:]:
            if overlap(b, other["box"]):
                found.append(("ERROR", "LABEL", f"線のラベル「{short(lab['label'])}」と「{short(other['label'])}」が重なっている"))
        for k, e in enumerate(edges):
            if k != own and any(inside(p, b, 1) for p in e["points"]):
                found.append(("ERROR", "LABEL", f"線のラベル「{short(lab['label'])}」の上を線 {ename(k)} が通っている"))

    for c in r.get("clips", []):
        need, have = c["need"], c["have"]
        if c["phase"] == "render":
            found.append(("ERROR", "CLIP", f"「{short(c['label'])}」が枠に収まっていない（文字 {need[0]}×{need[1]}px > 枠 {have[0]}×{have[1]}px）"))
        else:
            found.append(("WARN", "CLIPFONT", f"「{short(c['label'])}」が読者側のフォントだとはみ出す（文字幅 {need[0]}px > 枠 {have[0]}px）"))

    for a in range(len(edges)):
        for b in range(a + 1, len(edges)):
            shared = [inner_box(x) for x in {x for x in ends[a] if x} & {x for x in ends[b] if x}]
            pa, pb = edges[a]["points"], edges[b]["points"]
            near = [all(dist_to_box(p, sb) > NEAR_END for sb in shared) and poly_dist(p, pb) <= PARALLEL_GAP
                    for p in pa]
            run = longest_run(near, pa)
            if run >= PARALLEL_RUN and not (not shared and longest_run(
                    [poly_dist(p, pb) <= SAME_GAP for p in pa], pa) >= MIN_RUN):
                found.append(("WARN", "PARALLEL", f"線 {ename(a)} と {ename(b)} が {run:.0f}px 並走して二重線に見える"))

    crosses = []
    for a in range(len(edges)):
        for b in range(a + 1, len(edges)):
            shared = {x for x in ends[a] if x} & {x for x in ends[b] if x}
            if shared:
                continue
            pa, pb = edges[a]["points"], edges[b]["points"]
            near = [poly_dist(p, pb) <= SAME_GAP for p in pa]
            run = longest_run(near, pa)
            if run >= MIN_RUN:
                found.append(("ERROR", "SAMELINE", f"線 {ename(a)} と {ename(b)} が {run:.0f}px 重なって見分けられない"))
                continue
            if any(seg_cross(pa[i], pa[i + 1], pb[j], pb[j + 1])
                   for i in range(len(pa) - 1) for j in range(len(pb) - 1)):
                crosses.append(f"{ename(a)} × {ename(b)}")
    if crosses:
        more = f" ほか {len(crosses) - 3} 件" if len(crosses) > 3 else ""
        found.append(("WARN", "CROSS", f"線の交差 {len(crosses)} 箇所: " + "、".join(crosses[:3]) + more))

    for k, e in enumerate(edges):
        pts = e["points"]
        if ends[k][0] and ends[k][0] == ends[k][1]:
            continue
        L = length(pts)
        D = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
        if L > DETOUR_RATIO * D and L - D >= DETOUR_MIN:
            found.append(("WARN", "DETOUR", f"線 {ename(k)} が遠回りしている（経路 {L:.0f}px / 直線 {D:.0f}px）"))
    return found


def zen_len(text):
    """全角を1、半角を0.5として数えた長さ"""
    return sum(1.0 if unicodedata.east_asian_width(c) in "WFA" else 0.5 for c in text)


def check_style(src, r):
    """ソースの色指定と、描いたラベルの長さを見る。(重大度, コード, 説明) の一覧"""
    found, bad = [], []
    for line in src.splitlines():
        m = STYLE_LINE.match(line)
        if not m:
            continue
        for v in COLOR_PROP.findall(m.group(2)):
            v = v.strip().strip("'\"")
            h = v.lstrip("#").upper()
            if v.startswith("#") and len(h) == 3:
                h = "".join(c * 2 for c in h)
            if v.lower() in ("none", "transparent") or (v.startswith("#") and h in PALETTE):
                continue
            if v not in bad:
                bad.append(v)
    if bad:
        found.append(("WARN", "COLOR", "決めた配色以外の色: " + "、".join(bad[:5]) + (" ほか" if len(bad) > 5 else "")))
    for n in r.get("nodes", []):
        t = re.sub(r"\s+", "", n.get("label") or "")
        if zen_len(t) > LONG_NODE:
            found.append(("WARN", "LONGLABEL", f"箱のラベル「{short(t)}」が全角 {zen_len(t):.0f} 字ぶんある（{LONG_NODE} 字まで）"))
    for lab in r.get("labels", []):
        t = re.sub(r"\s+", "", lab.get("label") or "")
        if zen_len(t) > LONG_EDGE:
            found.append(("WARN", "LONGLABEL", f"線のラベル「{short(t)}」が全角 {zen_len(t):.0f} 字ぶんある（{LONG_EDGE} 字まで）"))
    return found


# ---- 実行 ----

def default_deps():
    """自動導入の置き場所。利用者ごとのキャッシュフォルダの下に作る"""
    if os.environ.get("MERMAID_CHECK_DEPS"):
        return os.environ["MERMAID_CHECK_DEPS"]
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "mermaid-check")


def run_quiet(cmd, timeout):
    """導入コマンドを実行する。失敗したら出力の末尾を返し、成功なら None"""
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if proc.returncode == 0:
        return None
    lines = []
    for line in (proc.stdout + proc.stderr).decode("utf-8", "replace").splitlines():
        if line.strip() and line not in lines and not line.lstrip().startswith("at "):
            lines.append(line)
    return "\n".join(lines[-10:])


def install_packages(target, missing):
    """見つからなかったパッケージだけを入れる。既に別の場所にある playwright は入れ直さない"""
    npm = shutil.which("npm")
    if not npm:
        return "npm が見つからない"
    specs = [NPM_PACKAGES[m] for m in missing if m in NPM_PACKAGES]
    print(f"導入: npm パッケージ {' '.join(specs)} を {target} に入れる（初回だけ）", flush=True)
    os.makedirs(target, exist_ok=True)
    return run_quiet([npm, "install", "--prefix", target, "--no-fund", "--no-audit"] + specs, 900)


def install_browser(node, cli):
    print("導入: Playwright の Chromium を入れる（初回だけ。約 150MB をダウンロードする）", flush=True)
    return run_quiet([node, cli, "install", "chromium"], 1200)


def node_path(deps):
    paths = []
    for d in (deps, default_deps()):
        if d:
            paths.append(os.path.join(os.path.abspath(d), "node_modules"))
    npm = shutil.which("npm")
    if npm:
        try:
            root = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=60).stdout.strip()
            if root:
                paths.append(root)
        except (OSError, subprocess.SubprocessError):
            pass
    if os.environ.get("NODE_PATH"):
        paths.append(os.environ["NODE_PATH"])
    return os.pathsep.join(paths)


def render(diagrams, font, png, deps, node, sheet=False):
    """Node.js の playwright で描く。node が無いか playwright が無ければ Python の playwright で描く。"""
    if node:
        data = _render(diagrams, font, png, [node, RENDERER], dict(os.environ, NODE_PATH=node_path(deps)), sheet)
        if data.get("error") != "deps":
            return data
    data_py = _render(diagrams, font, png, [sys.executable, RENDERER_PY], dict(os.environ), sheet)
    if data_py.get("error") == "deps" and node:
        return data  # どちらも無い。Node.js 側の不足（自動導入の対象）を返す
    return data_py


def _render(diagrams, font, png, base, env, sheet=False):
    cmd = base + (["--png", os.path.abspath(png)] if png else []) + (["--sheet"] if png and sheet else [])
    text = "".join(d["src"] for d in diagrams)
    glyphs = sorted({c for c in text if ord(c) > 0x7E and not c.isspace()})[:60]
    payload = json.dumps({"diagrams": diagrams, "font": font, "glyphs": glyphs}, ensure_ascii=False)
    try:
        proc = subprocess.run(cmd, input=payload.encode("utf-8"), capture_output=True, env=env, timeout=600)
    except subprocess.TimeoutExpired:
        return {"error": "runtime", "message": "600 秒で描き終わらなかった"}
    out = proc.stdout.decode("utf-8", "replace")
    try:
        data = json.loads(out)
    except ValueError:
        data = {"error": "runtime", "message": (out + proc.stderr.decode("utf-8", "replace")).strip()}
    return data


def main():
    ap = argparse.ArgumentParser(description="mermaid 図のレイアウトの崩れを検査する")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--font", default="")
    ap.add_argument("--png")
    ap.add_argument("--sheet", metavar="DIR")
    ap.add_argument("--deps")
    ap.add_argument("--node")
    ap.add_argument("--no-install", action="store_true", help="（互換のため残す。既定で導入しない）")
    ap.add_argument("--install", action="store_true",
                    help="Playwright・Chromium が無ければ npm で入れる（通信できる環境だけ）")
    a = ap.parse_args()
    if a.sheet:
        a.png = a.sheet

    # Node.js が無くても、Python の playwright があればそちらで描く（render() が切り替える）
    node = a.node or shutil.which("node")

    diagrams, where, sources = [], {}, {}
    for path in a.files:
        try:
            blocks = extract(path)
        except (OSError, UnicodeDecodeError) as e:
            print(f"ERROR: {path} を読めない: {e}")
            return 2
        stem = os.path.splitext(os.path.basename(path))[0]
        for line, src in blocks:
            did = f"{len(diagrams) + 1:02d}-{stem}-{line}"
            diagrams.append({"id": did, "src": src})
            sources[did] = src
            where[did] = (path, line)
    if not diagrams:
        print("mermaid: 図なし")
        return 0

    # 和文フォントが無いと Chromium は日本語を豆腐で描き、枠の大きさも --png の画像の文字も当てにならない
    # （M365 Copilot で実際に起きた）。描く前に用意する。ja_font が FONTCONFIG_FILE を設定したときは
    # 下の render() が os.environ を引き継ぐので Chromium にも効く
    text = "".join(d["src"] for d in diagrams)
    font = ja_font.ensure(text) if any(ord(c) > 0x7E for c in text) else None
    if font and font["status"] == "bundled":
        print("INFO: " + font["detail"])
    data = render(diagrams, a.font, a.png, a.deps, node, bool(a.sheet))
    # 依存が無ければ入れて描き直す。npm パッケージ → Chromium の順に、それぞれ1回まで
    for _ in range(2):
        if data.get("error") not in ("deps", "browser"):
            break
        if data["error"] == "deps":
            what = ("npm パッケージ " if node else "Python の ") + ", ".join(data["missing"])
        else:
            what = "Playwright の Chromium"
        if not a.install or not node:
            print(f"ERROR: {what} が無い（--install を付けたときだけ導入する。Node.js が無ければ導入できない）\n"
                  + INSTALL_HINT)
            return 2
        if data["error"] == "deps":
            failed = install_packages(os.path.abspath(a.deps or default_deps()), data["missing"])
        else:
            failed = install_browser(node, data["cli"])
        if failed:
            print(f"ERROR: {what} の自動導入に失敗した:\n{failed}\n" + INSTALL_HINT)
            return 2
        data = render(diagrams, a.font, a.png, a.deps, node, bool(a.sheet))
    if data.get("error") in ("deps", "browser"):
        print("ERROR: 導入したが読み込めない\n" + INSTALL_HINT)
        return 2
    if data.get("error"):
        print("ERROR: 描画に失敗した: " + data.get("message", "")[:400])
        return 2

    if data.get("blocked"):
        print(f"WARN: 描画中の外部への通信 {data['blocked']} 件を遮断した（図の表示に影響していないか --png で確かめる）")
    errors = warns = bad = 0
    # 文字が描けたかは、ブラウザの中で字ごとに描いた画素で判定する（フォントの有無の自己申告に頼らない）
    g = data.get("glyphs") or {}
    bad_glyphs = (g.get("blank") or []) + (g.get("tofu") or [])
    no_font = bool(g.get("checked")) and len(bad_glyphs) * 2 >= g["checked"]
    if no_font:
        print(f"WARN NO_TEXT 図の日本語 {g['checked']} 字のうち {len(bad_glyphs)} 字が、ブラウザで空白か豆腐になった"
              f"（空白 {''.join(g.get('blank') or [])[:20]} / 豆腐 {''.join(g.get('tofu') or [])[:20]}）。"
              "CLIP・CLIPFONT の判定と --png の画像の文字は当てにならない。図は「文字の収まりは未確認」と明記して提示する"
              + (f": {font['detail']}" if font else ""))
    elif bad_glyphs:
        print("WARN MISSING_GLYPH ブラウザで空白か豆腐になった字: " + "".join(bad_glyphs[:40]))
    elif font and font["missing"]:
        print("WARN MISSING_GLYPH 同梱フォントに無い字（その字は豆腐で測った）: " + "".join(font["missing"][:40]))
    for r in data["results"]:
        path, line = where[r["id"]]
        found = check(r)
        if not r.get("parseError"):
            found += check_style(sources[r["id"]], r)
        if not found:
            continue
        bad += 1
        kind = r.get("type") or "mermaid"
        for sev, code, msg in found:
            if code == "PARSE":
                m = re.search(r"line (\d+)", msg)
                if m:
                    line = line + int(m.group(1)) - 1
            print(f"{path}:{line} {kind} {sev} {code} {msg}")
            errors += sev == "ERROR"
            warns += sev == "WARN"
    for sh in data.get("sheets") or []:
        print(f"一覧画像: {sh['path']}（{len(sh['ids'])} 枚: {sh['ids'][0]} 〜 {sh['ids'][-1]}）")
    if a.sheet and not data.get("sheets"):
        print("WARN: 一覧画像を作れなかった（描けた図が無い）")
    only = sum(not (r.get("parseError") or r.get("nodes") or r.get("edges")) for r in data["results"])
    note = f"（うち {only} 枚は構文だけ。重なりとはみ出しは見ていないので、画像で確かめる）" if only else ""
    if not bad:
        if no_font:
            print(f"mermaid: {len(diagrams)} 枚を検査、配置の問題なし（和文フォントが無く、文字の収まりは未確認）{note}")
            return 3
        print(f"mermaid: {len(diagrams)} 枚を検査、問題なし{note}")
        return 0
    print(f"mermaid: {len(diagrams)} 枚中 {bad} 枚に ERROR {errors} 件 / WARN {warns} 件"
          + ("（和文フォントが無く、文字の収まりは未確認）" if no_font else "") + note)
    return 1 if errors else (3 if no_font else 0)


if __name__ == "__main__":
    sys.exit(main())
