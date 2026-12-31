"""check_deck.py — 生成した .pptx を機械的に検査する（目視の前に必ず通す）。

使い方:
    python check_deck.py out/deck.pptx [--theme navy] [--json check.json]

検査項目（ERROR は必ず直す / WARN は理由があれば残してよい）:
    ERROR  OFF_SLIDE    図形がスライドの外にはみ出している
    ERROR  OVERFLOW     文字が枠に収まらない・箱から左右や上下にはみ出す
    ERROR  OVERLAP      文字に、別の文字・線・枠線・箱が掛かっている
    ERROR  TABLE_GROW   表のセルの文字が行の高さに収まらない（PowerPoint では行が伸び、表が下へはみ出す）
    ERROR  TINY_FONT    9pt 未満の文字（段落から引き継いだ大きさも含む）
    ERROR  NO_TITLE     タイトル（図形名 TITLE）が無い
    WARN   TITLE_WRAP   タイトルが2行以上になる見込み（明示の改行を含む。1行の結論文にする）
    WARN   SMALL_FONT   本文に 11pt 未満の文字（出典・ページ番号・注記タグは除外）
    ERROR  SEQ_ROW      シーケンス図（型S）の行の文字（T:seq-m/g/n{n}）が、その行の帯（B:seq-row{n}）の上下から
                        はみ出している（メッセージと右の注釈が別の行に見える）
    ERROR  SEQ_CLIP     シーケンス図のメッセージのラベルが注釈列の境目（L:seq-notes）を越えている
    ERROR  SEQ_OVERLAP  シーケンス図の文字同士（メッセージ・条件・注釈）が重なっている
    WARN   ORPHAN       読みにくい改行（最後の行が1〜2文字だけ・カタカナ語や英単語や番号の途中）
    WARN   TOUCH        文字が枠線や隣の箱に、箱が囲みの枠線にくっついている
    WARN   CROSS        線が箱の中や裏を通り抜ける・箱どうしが半端に重なる・要点帯や表に手前から掛かる
    WARN   LOW_CONTRAST 文字が地とほとんど同じ色で読めない（白い札に白い字など）
    WARN   NO_IMAGE     s.image() のファイルが見つからず、差し替えの枠のまま
    WARN   MARGIN       図形や文字が左右の余白（0.6in）の外に出ている・ページ下の線に掛かっている
    WARN   ACCENT_MANY  図中（タイトル以外）の朱が 3 箇所を超える（塗りと文字を数える。表は朱の列ごとに1。線は数えない）
    WARN   DENSE        1 スライドの文字数が 700 字を超える（表のセルを含む）
    WARN   OFF_PALETTE  theme に無い色が使われている（塗り・線・文字）
    WARN   UNCHECKED    検査できない図形（グループ・グラフ・SmartArt・埋め込み・手書き・数式・回した文字・縦書きなど）がある。目視で確かめる

文字の範囲は、字幅表 assets/fontmetrics.json で1行ずつ折り返しを計算して求める（layout_check.py）。
BIZ UDPゴシックの無い環境で描いた画像とはずれる。指摘が 0 件でも render.py の画像で最終確認すること。

終了コード:
    0 = ERROR なし
    1 = ERROR あり（スライドを直す）
    2 = 検査できない（python-pptx が無い・pptx が読めない・想定外の図形で止まった・theme が見つからない／壊れている）。
        スライドの不良ではないので build_deck.py を直さず、原因を解消してから再実行する

--json の出力には検査した pptx の sha256 を入れる。納品時に out/deck.pptx の sha256 と一致することを確かめる。
"""
import argparse
import hashlib
import json
import os
import sys

try:
    from pptx import Presentation
except ImportError as e:
    print(f"python-pptx が読み込めない（{e}）。`pip install python-pptx` で導入してから再実行する。",
          file=sys.stderr)
    sys.exit(2)
try:
    import layout_check
except (ImportError, OSError, ValueError) as e:
    print(f"スキルのファイルが足りないか壊れている（{e}）。scripts/ と assets/ をまるごと入れ直してから再実行する。",
          file=sys.stderr)
    sys.exit(2)
from layout_check import run_pt as _run_pt

HERE = os.path.dirname(os.path.abspath(__file__))
EMU_IN = 914400
SMALL_OK = ("SOURCE", "PAGE", "B:tag", "T:tick", "T:legend", "T:kicker")
REQUIRED_COLORS = ("bg", "panel", "ink", "sub", "muted", "rule", "white", "primary",
                   "primary_mid", "primary_soft", "secondary", "secondary_soft", "tertiary",
                   "tertiary_soft", "accent", "accent_soft")


class InputError(Exception):
    """検査の前提が崩れている（終了コード 2）。"""


def _in(v):
    return (v or 0) / EMU_IN


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rgb_of(color):
    try:
        if color and color.type is not None:
            return str(color.rgb)
    except Exception:
        pass
    return None


def _colors_in(shape):
    out = []
    try:
        if shape.fill.type == 1:
            out.append(str(shape.fill.fore_color.rgb))
    except Exception:
        pass
    if shape.has_text_frame:
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                c = _rgb_of(r.font.color)
                if c:
                    out.append(c)
    return out


def _line_color(shape):
    try:
        return [str(shape.line.color.rgb)] if shape.line.fill.type == 1 else []
    except Exception:
        return []


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_theme(name):
    path = name if name.endswith(".json") else os.path.join(HERE, "..", "assets", "themes",
                                                           name + ".json")
    if not os.path.exists(path):
        raise InputError(f"theme が見つからない: {path}（--theme の綴りを確かめる）")
    try:
        with open(path, encoding="utf-8") as f:
            theme = json.load(f)
    except (OSError, ValueError) as e:
        raise InputError(f"theme が読めない: {path}（{e}）")
    missing = [k for k in REQUIRED_COLORS if k not in theme.get("colors", {})]
    if missing:
        raise InputError(f"theme の colors に必須の色名が無い: {', '.join(missing)}")
    return theme


def _check_table(shp, idx, add, palette, accent):
    """表のセルを検査する。戻り値は (文字数, 朱の数, theme 外の色)。朱は列単位で数える（推奨列の強調は1か所）。"""
    tbl = shp.table
    chars, accent_cols, off = 0, set(), set()
    for ri, row in enumerate(tbl.rows):
        rh = _in(row.height)
        for ci, cell in enumerate(row.cells):
            if cell.is_spanned:
                continue
            cw = sum(_in(tbl.columns[c].width) for c in range(ci, ci + max(cell.span_width, 1)))
            tf = cell.text_frame
            text = tf.text.strip()
            try:
                if cell.fill.type == 1:
                    c = str(cell.fill.fore_color.rgb)
                    if palette and c not in palette:
                        off.add(c)
            except Exception:
                pass
            if not text:
                continue
            chars += len(text.replace("\n", ""))
            for p in tf.paragraphs:
                for r in p.runs:
                    if not r.text.strip():
                        continue
                    pt = _run_pt(r, p)
                    if pt < 9:
                        add("ERROR", "TINY_FONT", idx, f"{shp.name} 行{ri + 1}列{ci + 1}: {pt}pt"
                            f"「{r.text[:12]}」")
                    elif pt < 11:
                        add("WARN", "SMALL_FONT", idx, f"{shp.name} 行{ri + 1}列{ci + 1}: {pt}pt"
                            f"「{r.text[:12]}」")
                    c = _rgb_of(r.font.color)
                    if c:
                        if c == accent:
                            accent_cols.add(ci)
                        if palette and c not in palette:
                            off.add(c)
            inner_w = cw - _in(cell.margin_left) - _in(cell.margin_right)
            span_h = sum(_in(tbl.rows[k].height) for k in range(ri, ri + max(cell.span_height, 1)))
            inner_h = span_h - _in(cell.margin_top) - _in(cell.margin_bottom)
            rows = layout_check.rows(tf, inner_w)
            need = sum(r.adv for r in rows)
            if need > inner_h * 1.04 + 0.02:
                add("ERROR", "TABLE_GROW", idx, f"{shp.name} 行{ri + 1}列{ci + 1}「{text[:16]}」"
                    f"必要高さ {need:.2f}in > 行 {inner_h:.2f}in（{len(rows)}行の見込み。"
                    "行が伸びて表が下へはみ出す。文を短くするか表を分ける）")
            if rh <= 0:
                add("WARN", "UNCHECKED", idx, f"{shp.name} 行{ri + 1}: 行の高さが 0")
    return chars, len(accent_cols), off


def _check_sequence(slide, idx, add, textboxes):
    """型S（diagram_core.sequence）の行ずれと注釈列への食い込み。名前の規約で対応づける。"""
    rows, notes_x = {}, None
    for shp in slide.shapes:
        nm = shp.name or ""
        if nm.startswith("B:seq-row") and nm[9:].isdigit():
            y = _in(shp.top)
            rows[int(nm[9:])] = (y, y + _in(shp.height))
        elif nm == "L:seq-notes":
            notes_x = _in(shp.left)
    if not rows:
        return
    for name, left, top, right, bottom in textboxes:
        if not name.startswith(("T:seq-m", "T:seq-g", "T:seq-n")) or not name[7:].isdigit():
            continue
        r = int(name[7:])
        if r not in rows:
            add("ERROR", "SEQ_ROW", idx, f"{name}: 対応する行の帯 B:seq-row{r} が無い")
            continue
        rt, rb = rows[r]
        if top < rt - 0.03 or bottom > rb + 0.03:
            add("ERROR", "SEQ_ROW", idx, f"{name}: 文字（{top:.2f}〜{bottom:.2f}in）が行 {r} の帯"
                f"（{rt:.2f}〜{rb:.2f}in）からはみ出す（手で動かした・行の高さを変えたなど。sequence() で描き直す）")
        if notes_x is not None and name.startswith(("T:seq-m", "T:seq-g")) and right > notes_x + 0.02:
            add("ERROR", "SEQ_CLIP", idx, f"{name}: ラベルが注釈列の境目（x={notes_x:.2f}in）を越える")


def _check_one(slide, idx, add, sw, sh, palette, accent):
    """1枚を検査する。"""
    names = [s.name for s in slide.shapes]
    if "TITLE" not in names:
        add("ERROR", "NO_TITLE", idx, "タイトル（名前 TITLE の図形）が無い。blank() のスライドは "
            "s.text(..., name=\"TITLE\") で見えるタイトルを置く")
    chars = 0
    accent_n = 0
    textboxes = []
    off = set()
    for level, code, msg in layout_check.check_slide(slide, cover=idx == 1):
        add(level, code, idx, msg)
    for el in slide.shapes._spTree.iterchildren("{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"):
        nv = next(el.iter("{*}cNvPr"), None)
        add("WARN", "UNCHECKED", idx, f"{nv.get('name') if nv is not None else '?'}: 手書き・数式などの検査できない図形。画像で目視する")
    for shp in slide.shapes:
        if shp.left is None or shp.width is None:
            if not shp.has_text_frame or shp.text_frame.text.strip():
                add("WARN", "UNCHECKED", idx, f"{shp.name}: 位置が書かれていない図形。画像で目視する")
            continue
        x, y, w, h = _in(shp.left), _in(shp.top), _in(shp.width), _in(shp.height)
        if x < -0.02 or y < -0.02 or x + w > sw + 0.02 or y + h > sh + 0.02:
            add("ERROR", "OFF_SLIDE", idx, f"{shp.name} がスライド外 (x={x:.2f}, y={y:.2f}, "
                f"w={w:.2f}, h={h:.2f})")
        if getattr(shp, "has_table", False) and shp.has_table:
            c, a, o = _check_table(shp, idx, add, palette, accent)
            chars += c
            accent_n += a
            off |= o
            continue
        if shp._element.tag.endswith(("}grpSp", "}graphicFrame")):      # グループ・グラフ・SmartArt・埋め込み（表は上で済んでいる）
            add("WARN", "UNCHECKED", idx, f"{shp.name}: 中身を検査できない図形。画像で目視する")
            continue
        if shp.name == "B:image-missing":
            add("WARN", "NO_IMAGE", idx, "画像ファイルが見つからず、差し替えの枠のまま（s.image() のパスを確かめる）")
        cols = _colors_in(shp)
        if shp.name != "TITLE" and ":legend" not in shp.name:
            accent_n += sum(1 for c in cols if c == accent)
        if not shp.name.startswith("B:fade"):
            off |= {c for c in cols + _line_color(shp) if c not in palette}
        if not shp.has_text_frame:
            continue
        tf = shp.text_frame
        text = tf.text.strip()
        if not text:
            continue
        chars += len(text.replace("\n", ""))
        for p in tf.paragraphs:
            for r in p.runs:
                if r.text.strip():
                    pt = _run_pt(r, p)
                    if pt < 9:
                        add("ERROR", "TINY_FONT", idx, f"{shp.name}: {pt}pt「{r.text[:12]}」")
                    elif pt < 11 and not shp.name.startswith(SMALL_OK):
                        add("WARN", "SMALL_FONT", idx, f"{shp.name}: {pt}pt「{r.text[:12]}」")
        if layout_check.unreadable(shp):
            add("WARN", "UNCHECKED", idx, f"{shp.name}: 回した文字・縦書きの文字は検査できない。画像で目視する")
        lines = layout_check.text_boxes(shp)
        if shp.name == "TITLE" and len(lines) > 1:
            add("WARN", "TITLE_WRAP", idx, f"タイトルが {len(lines)} 行の見込み（明示の改行を含む）"
                f"「{text[:20]}」")
        if shp.name.startswith("T:seq-") and lines:
            textboxes.append((shp.name, min(r.r[0] for r in lines), min(r.r[1] for r in lines),
                              max(r.r[2] for r in lines), max(r.r[3] for r in lines)))
    for i in range(len(textboxes)):
        for j in range(i + 1, len(textboxes)):
            a, b = textboxes[i], textboxes[j]
            ow = min(a[3], b[3]) - max(a[1], b[1])
            oh = min(a[4], b[4]) - max(a[2], b[2])
            if ow > 0.02 and oh > 0.04:
                add("ERROR", "SEQ_OVERLAP", idx, f"{a[0]} と {b[0]} が重なっている（ラベルを短くする・"
                    "gutter で左を空ける・列を広げる）")
    _check_sequence(slide, idx, add, textboxes)
    if accent_n > 3:
        add("WARN", "ACCENT_MANY", idx, f"図中の朱が {accent_n} 箇所（タイトル以外は変化点1つに絞る）")
    if chars > 700:
        add("WARN", "DENSE", idx, f"文字数 {chars}（図を主役にし、文は短いラベルにする）")
    if off:
        add("WARN", "OFF_PALETTE", idx, f"theme に無い色: {', '.join(sorted(off))}")


def check(path, theme):
    try:
        prs = Presentation(path)
    except Exception as e:
        raise InputError(f"pptx が読めない: {path}（{e}）")
    sw, sh = _in(prs.slide_width), _in(prs.slide_height)
    palette = {v.upper() for v in theme["colors"].values()}
    accent = theme["colors"]["accent"].upper()
    issues = []

    def add(level, code, idx, msg):
        issues.append({"level": level, "code": code, "slide": idx, "msg": msg})

    for idx, slide in enumerate(prs.slides, 1):
        try:
            _check_one(slide, idx, add, sw, sh, palette, accent)
        except Exception as e:
            raise InputError(f"slide {idx} の検査が、想定外の図形で止まった（{type(e).__name__}: {e}）。PowerPoint で足した図形が"
                             "あれば、画像に置き換えるか build_deck.py で描き直してから再実行する")
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pptx")
    ap.add_argument("--theme", default="navy", help="theme 名か JSON のパス")
    ap.add_argument("--json", help="結果を JSON で書き出すパス")
    a = ap.parse_args()
    for st in (sys.stdout, sys.stderr):      # 指摘に引いた文字（✓ など）が端末の文字コードに無くても落とさない
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8", errors="replace")
    if a.json and os.path.exists(a.json):    # 途中で落ちたときに、前の周の結果を今の結果と取り違えない
        os.remove(a.json)
    try:
        if not os.path.exists(a.pptx):
            raise InputError(f"pptx が無い: {a.pptx}")
        theme = load_theme(a.theme)
        issues = check(a.pptx, theme)
    except InputError as e:
        print(f"[検査不能] {e}", file=sys.stderr)
        if a.json:
            write_json(a.json, {"status": "unchecked", "reason": str(e)})
        return 2
    err = [i for i in issues if i["level"] == "ERROR"]
    for i in issues:
        print(f"[{i['level']}] slide {i['slide']:>2} {i['code']}: {i['msg']}")
    print(f"--- ERROR {len(err)} / WARN {len(issues) - len(err)}")
    if a.json:
        write_json(a.json, {"status": "error" if err else "ok", "pptx": os.path.abspath(a.pptx),
                            "sha256": sha256(a.pptx), "theme": a.theme, "errors": len(err), "issues": issues})
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
