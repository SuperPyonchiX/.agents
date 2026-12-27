"""textmetrics — 字幅表で折り返しを計算し、読みにくい改行だけを文節の切れ目に直す（標準ライブラリだけ）。

    wrap_lines("長い文…", 14, 3.0)          # 幅 3.0in・14pt での行のリスト（禁則つき）
    tidy("長い文…", 14, 3.0, bold=True)     # 最後の行が1〜2文字だけ・カタカナ語の途中、になる文だけ \\v（改行）を入れて返す

字幅は assets/fontmetrics.json（1em=1000 の送り幅）。slidekit.py と diagram_core.py が文字を置くとき、check_deck.py が検査するときに使う。
"""
import json
import os
import unicodedata
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
FACE = "BIZ UDPGothic"
UNDERSCORE, UNDERSCORE_MONO = "Segoe UI", "MS Gothic"      # _ に使う書体（普通の文字・等幅のコード）。BIZ UDゴシックの _ は細くてほとんど見えない
with open(os.path.join(HERE, "..", "assets", "fontmetrics.json"), encoding="utf-8") as _f:
    _M = json.load(_f)
_M[UNDERSCORE_MONO] = _M["BIZ UDGothic"]
NO_START = set("、。，．・：；？！ー゛゜ヽヾゝゞ々〉》」』】〕）］｝’”ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ,.:;?!)]}%％〜～…‥℃°")
NO_END = set("〈《「『【〔（［｛‘“([{￥＄$")
HANG = set("、。，．,.")        # 行末からはみ出してよい字


def is_ea(ch):
    o = ord(ch)
    return o > 0x2E7F or (unicodedata.east_asian_width(ch) in "WFA" and o > 0xFF)


def _glued(a, b):
    """a と b が、2つで1文字に見える並び（結合する濁点・異体字・絵文字のつなぎ・国旗）か。"""
    return (unicodedata.category(b) in ("Mn", "Me") or "\u200d" in (a, b) or 0x1F3FB <= ord(b) <= 0x1F3FF
            or all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in (a, b)))


@lru_cache(maxsize=None)
def char_w(ch, bold=False, face=FACE):
    """1字の送り幅（em）。"""
    t = (_M.get(face) or _M[FACE])["b" if bold else "r"]
    v = t["w"].get(ch)
    if v is None:
        v = 0 if unicodedata.category(ch) in ("Mn", "Me") or ch == "\u200d" else t["full"] if is_ea(ch) else t["avg"]
    return v / 1000


def measure(text, pt, bold=False, face=FACE):
    """(字, 幅in, pt) の列。"""
    return [(c, char_w(c, bold, UNDERSCORE if c == "_" else face) * pt / 72, pt) for c in text]


def inset(shp):
    """図形の縁から文字の範囲までの (横, 上, 下) インチ。角丸は角の分、楕円は内接する四角の分、台形は斜めの辺の分だけ内側に入る。"""
    w, h = shp.width / 914400, shp.height / 914400
    geom = next((g for g in shp._element.spPr if str(g.tag).endswith("}prstGeom")), None)
    kind = geom.get("prst") if geom is not None else ""
    if kind == "ellipse":
        return w * 0.14645, h * 0.14645, h * 0.14645
    if kind == "trapezoid" and w > 0:
        k = min(1.0, shp.adjustments[0] * 2 * min(w, h) / w) / 3
        return w * k, h * k, 0.0
    r = shp.adjustments[0] * min(w, h) * 0.29289 if kind == "roundRect" else 0.0
    return r, r, r


def text_w(text, pt, bold=False, face=FACE):
    """改行を含まない文字の幅（インチ）。"""
    return sum(c[1] for c in measure(text, pt, bold, face))


def wrap(chars, width):
    """(字, 幅in, pt) の列を幅 width で折り返し、行ごとの列にする。行末の空白は残る（幅には数えない）。"""
    toks = []
    for c in chars:                                   # 折り返せない塊に分ける
        if toks:
            a, b = toks[-1][-1][0], c[0]
            latin = not is_ea(a) and not is_ea(b) and a != " " and not (a == "-" and b.isalnum())
            if (a != " " and b == " ") or latin or b in NO_START or a in NO_END or _glued(a, b):
                toks[-1].append(c)
                continue
        toks.append([c])
    lines, cur, w = [], [], 0.0
    for tok in toks:
        tw = sum(c[1] for c in tok if c[0] != " ")
        hang = tok[-1][1] if tok[-1][0] in HANG else 0
        if cur and w + tw - hang > width - 0.001:      # ちょうど同じ幅だと PowerPoint は折り返す
            lines.append(cur)
            cur, w = [], 0.0
        for c in tok:
            if tw > width - 0.001 and cur and w + c[1] > width - 0.001 and not _glued(cur[-1][0], c[0]):      # 塊が幅より長いときは字で割る
                lines.append(cur)
                cur, w = [], 0.0
            cur.append(c)
            w += c[1]
    lines.append(cur)
    return lines


def wrap_lines(text, pt, width, bold=False):
    """幅 width（インチ）で折り返した行のリスト。"""
    return ["".join(c[0] for c in ln) for para in text.replace("\v", "\n").split("\n")
            for ln in wrap(measure(para, pt, bold), width)]


# ---- 文節で改行する
_WORDS = ("ない なく なけ こと もの とき ため まで から より だけ など ので のに よう ても では には とは いる ある する なる れる られ くださ でき ほど ごと まま "
          "ところ ほう という として しか すぐ また まだ もう どの この その ここ そこ どこ これ それ どれ すべて そろ ずつ だった です ます ました ません "
          "どうか なら たら ながら うち あと とても いつ いま なぜ どう そう こう").split()
_HEADS = tuple("こと もの とき ため よう まま ところ ほう うち あと いる ある する なる でき この その すべて".split())
_STEM = set("りみきしちいびぎえけせてねべめれげ")


def _cls(ch):
    """S=空白 H=ひらがな K=カタカナ J=漢字 P=全角の記号 L=半角"""
    o = ord(ch)
    if ch in " \u00a0":
        return "S"
    if 0x3041 <= o <= 0x309F:
        return "H"
    if 0x30A1 <= o <= 0x30FF and ch != "・":
        return "K"
    if 0x3400 <= o <= 0x9FFF or ch in "々〆":
        return "J"
    return "P" if is_ea(ch) else "L"


def _break_cost(t, i):
    """t[i-1] と t[i] の間で改行したときの読みにくさ。0 = 自然、20 以上 = 語の途中、None = 禁止。"""
    a, b = t[i - 1], t[i]
    if b in NO_START or a in NO_END or b == " " or _glued(a, b):
        return None
    A, B = _cls(a), _cls(b)
    before = t[i - 2] if i >= 2 else ""
    if a in "、。，．！？!?":
        return 0
    if a in "→⇒" or (A == "S" and before and before in "→⇒"):      # 「2時間 → / 30分」と行き先だけが落ちるのを避ける
        return 16
    if b in "→⇒":
        return 12 if a.isdigit() or a in "%％" else 3
    if a in "・／｜：；" or b in "（「『【〔(":
        return 1.5
    if a in "）」』】〕)":
        return 14 if B == "H" else 2
    if A == "S":
        if B == "H" or (before.isdigit() and (B == "L" or b in "秒分個回本枚件人日月年行段台")):      # 10 ms・0.8 秒
            return 16
        p = _cls(before) if before else "H"
        return 1 if p in "HP" else 3 if p == B == "L" else 5
    if A == B == "L":
        if a not in "/_-" or not b.isalnum():
            return None
        return 22 if b.isdigit() or (a == "/" and t.count("/") == 1) else 12 if a == "_" else 6      # SWR-012・ON/OFF は切らない
    if A == B == "K":
        return None
    if B == "H":
        if A != "H":
            return 22
        if b == "を":
            return 24
        if b in "はがにのへ" and a not in "はがを":
            return 11
        if any(t[i - k:i - k + len(w)] == w for w in _WORDS for k in range(1, len(w)) if i >= k):      # よく使う語の途中
            return 20
        return 1.5 if a == "を" else 4 if t.startswith(_HEADS, i) else 5 if a in "はがにとでも" else 9
    if A == "H":
        p = _cls(before) if before else ""
        if a in "おご" and p not in "HJ":
            return 14
        if a in _STEM and p == B == "J" and i + 1 < len(t) and _cls(t[i + 1]) == "H":                  # 割り|込み
            return 9
        return 2 if a in "のな" else 1
    if A == B == "J":
        k = i
        while k > 0 and _cls(t[k - 1]) == "J":
            k -= 1
        return 13 if (i - k) % 2 else 7
    if a.isdigit() and B in "JK":
        return 18
    return 14 if a in "第約各毎全" and b.isdigit() else 5


def _phrase(t, pt, width, n, bold):
    """t を文節の切れ目で n 行に分ける。行の長さはなるべくそろえる。入らなければ None。"""
    ws = [c[1] for c in measure(t, pt, bold)]
    cum = [0.0]
    for v in ws:
        cum.append(cum[-1] + v)

    def lw(i, j):
        while j > i and t[j - 1] == " ":
            j -= 1
        return cum[j] - cum[i] - (ws[j - 1] * 0.5 if j > i and t[j - 1] in HANG else 0)
    costs = {j: _break_cost(t, j) for j in range(1, len(t))}
    costs[len(t)] = 0
    goal, best = max(cum[-1] / n, 0.01), {0: (0.0, [])}
    for _ in range(n):
        step = {}
        for i, (v, cut) in best.items():
            for j, c in costs.items():
                if c is None or j <= i or lw(i, j) > width - 0.001:
                    continue
                q = v + c + 4.0 * ((lw(i, j) - goal) / goal) ** 2
                if j not in step or q < step[j][0]:
                    step[j] = (q, cut + [j])
        best = step
    if len(t) not in best:
        return None
    cut = [0] + best[len(t)][1]
    return [t[i:j] for i, j in zip(cut, cut[1:])]


def bad_break(prev, line, last):
    """prev と line の間の改行が読みにくいときの理由。問題なければ None（空白での改行も）。last = line が文の最後の行か。"""
    a, b = prev[-1:], line[:1]
    if last and len(line.strip()) <= 2:
        return "最後の行が1〜2文字だけ"
    if a and b and _cls(a) == _cls(b) == "K":
        return "カタカナ語の途中で折り返す"
    if a and b and a.isascii() and b.isascii() and a.isalnum() and b.isalnum():
        return "英単語の途中で折り返す"
    if a == "-" and b.isdigit() and prev[-2:-1].isalnum():
        return "番号の途中で折り返す"
    return None


def _bad(lines):
    return any(bad_break(a, b, k == len(lines) - 2) for k, (a, b) in enumerate(zip(lines, lines[1:])))


def tidy(text, pt, width, bold=False):
    """読みにくい改行になる段落だけ、行数を増やさずに文節の切れ目で折り直す。ほかの文はそのまま返す（折り返しは PowerPoint に任せる）。"""
    if not isinstance(text, str) or "[[" in text or "{{" in text or "\v" in text or width <= 0:
        return text
    out = []
    for para in text.split("\n"):
        now = wrap_lines(para, pt, width, bold)
        if _bad(now):
            new = _phrase(para, pt, width, len(now), bold)
            if new and not _bad(new):
                para = "\v".join(ln.rstrip(" ") for ln in new)
        out.append(para)
    return "\n".join(out)
