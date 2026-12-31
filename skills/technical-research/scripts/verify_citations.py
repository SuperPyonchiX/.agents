#!/usr/bin/env python3
"""調査台帳（research.md）の引用を、資料の本文と機械的に突き合わせる。

台帳の書式（assets/templates/research.template.md と同じ）:

    ## C1: <確かめたい主張。1文>
    - 区分: 要求 | 解釈 | 未確認
    - 出典: <資料のファイル名> | 版: <R22-11 など> | 箇所: <章番号 7.4.2 など> | ID: <SWS_Dcm_00033 など>
    - 引用: 「<資料の原文をそのまま>」
    - 根拠: <解釈のとき。どの主張（C番号）の要求から何を推したか>

  1つの主張に「出典」と「引用」の組を複数書いてよい（引用は直前の出典に属する）。
  版が分からなければ「版: 不明」と書く。箇所・ID は分からなければ省く（「| 箇所: 」ごと書かない）。

検査:
  ERROR NO_SOURCE        区分が要求なのに、出典が無い
  ERROR NO_QUOTE         区分が要求なのに、引用が1つも無い
  ERROR EMPTY_QUOTE      引用が「」だけで空
  ERROR QUOTE_NO_SOURCE  引用に出典が無い（「- 出典:」より先に書いた、解釈の引用に出典を付けていない）
  WARN  SOURCE_NO_QUOTE  区分が要求で、出典に引用が付いていない（その出典は未検査）
  ERROR BAD_HEADING      「## C1: 主張」の形でない見出し（コロンが無い、# の数が違う）
  ERROR FILE_NOT_FOUND   出典のファイルが、渡した資料の中に無い
  ERROR FILE_AMBIGUOUS   出典と同じ名前の資料が2つ以上ある（フォルダ名を付けて書く）
  ERROR QUOTE_NOT_FOUND  引用がその資料の本文に無い（空白・改行・全半角・ハイフンの違いは無視して比べる）
  WARN  QUOTE_PARTIAL    引用の一部だけ見つかった（表の中やページをまたぐ文で起きやすい）。要目視
  WARN  QUOTE_JOINED     引用の各部分はあるが、続いていない（「…」で省いた、離れた文をつないだ）
  ERROR VALUE_MISMATCH   引用の大部分は見つかったが、見つからない部分の数値（0x24・5000 など）が、
                         見つかった部分の近くに無い（値・NRC・時間の写し間違い）。引用の端が資料の数値の途中で切れているとき（桁の写し落とし）も
  ERROR ID_NOT_FOUND     要求 ID がその資料に無い
  WARN  ID_FAR           要求 ID と引用が資料の中で離れている（3,000 字超）。別の要求を引いている疑い
  WARN  SECTION_NOT_FOUND 章番号の見出しが見つからない（PDF の抜き出しで見出しが崩れることもある。要目視）
  ERROR VERSION_NOT_FOUND 版の表記がその資料のどこにも無い（版の取り違え）
  WARN  VERSION_UNKNOWN  要求の出典の版が「不明」か、書かれていない
  ERROR NO_BASIS         区分が解釈なのに、根拠が無い
  WARN  BASIS_NO_REF     解釈の根拠が、どの主張（C番号）も指さず、解釈自身の引用も無い
  ERROR BAD_CATEGORY     区分が 要求・解釈・未確認 のどれでもない
  WARN  UNREADABLE       資料の本文を抜き出せない（スキャン画像の PDF、対応していない形式）。その資料の引用は未検査

使い方:
    python verify_citations.py <research.md> <資料のファイルかフォルダ> [...] [--json <出力.json>] [--dump <dir>]

  --dump  抜き出した本文を <dir>/<資料名>.txt に書く（一致しない理由を目で見るとき。同じ名前が2つあれば親フォルダの名前を前に付ける）

    python verify_citations.py --extract <dir> <資料のファイルかフォルダ> [...]

  --extract  台帳を使わず、資料の本文を <dir>/<資料名>.txt に書き出すだけ（資料を読む段階で使う）。
             終了コード 0 = 全部読めた / 1 = 読めない資料がある / 2 = PDF を読む手段が無い

対応する資料: .pdf（PyMuPDF・pdfplumber・pypdf・pdftotext のどれか）、.docx .xlsx（標準ライブラリ）、
              .txt .md .html .htm .xml .csv（そのまま読む）

終了コード: 0 = ERROR なし（WARN のみも 0） / 1 = ERROR あり
            2 = 台帳が読めない・引数の誤り・資料のパスが無い・PDF を読む手段が1つも無い（導入方法を出す）
依存: 標準ライブラリのみ。PDF を読むには PyMuPDF・pdfplumber・pypdf のどれか（pip）か pdftotext（poppler）
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

TEXT_EXT = {".txt", ".md", ".html", ".htm", ".xml", ".csv"}
FAR = 3000
PDF_HINT = ("PDF を読む手段が無い。次のどれかを入れる: pip install pymupdf / pip install pdfplumber / "
            "pip install pypdf / poppler-utils（pdftotext）")


# ---------------------------------------------------------------- 台帳を読む

def parse_ledger(text):
    claims, cur, open_quote = [], None, None
    bad = []   # 台帳の形の誤り（黙って落とさない）
    for raw in text.splitlines():
        line = raw.strip()
        if open_quote is not None:      # 「 で始まり 」 で閉じていない引用は、次の行へ続いている
            if line and not line.startswith(("-", "*", "#")):
                open_quote["quotes"][-1] += " " + line.lstrip("> ")
                if re.search(r"[」』]$", line):
                    open_quote["quotes"][-1] = open_quote["quotes"][-1][:-1]
                    open_quote = None
                continue
            open_quote = None
        m = re.match(r"^##\s*(C\d+)\s*[:：]\s*(.*)$", line)
        if m:
            cur = {"id": m.group(1), "claim": m.group(2).strip(), "category": "", "sources": [], "basis": ""}
            claims.append(cur)
            continue
        if line.startswith("#"):
            if re.match(r"^#+\s*C\d+", line):
                bad.append(f"主張の見出しは「## C1: 主張」の形で書く（コロンが無いか、# の数が違う）: {line[:40]}")
            cur = None  # 主張以外の見出し（## 結論 など）で台帳の読み取りを止める
            continue
        if cur is None or not line.startswith(("-", "*")):
            continue
        body = line.lstrip("-* ").strip()
        parts = re.split(r"\s*[:：]\s*", body, maxsplit=1)
        if len(parts) != 2:
            continue
        key, val = parts[0], parts[1].strip()
        if key == "区分":
            cur["category"] = val
        elif key == "出典":
            src = {"file": "", "version": "", "section": "", "rid": "", "quotes": []}
            fields = [f.strip() for f in val.split("|")]
            src["file"] = fields[0]
            for f in fields[1:]:
                kv = re.split(r"\s*[:：]\s*", f, maxsplit=1)
                if len(kv) == 2:
                    k, v = kv[0], kv[1].strip()
                    if k == "版":
                        src["version"] = v
                    elif k == "箇所":
                        src["section"] = v
                    elif k.upper() == "ID":
                        src["rid"] = v.strip("[]［］ ")
            cur["sources"].append(src)
        elif key == "引用":
            q = val.strip()
            unclosed = not q or (q[0] in "「『" and q[-1] not in "」』")
            q = re.sub(r"^[「『\"“]", "", q)
            q = re.sub(r"[」』\"”]$", "", q)
            if not cur["sources"]:
                cur["sources"].append({"file": "", "version": "", "section": "", "rid": "", "quotes": []})
            cur["sources"][-1]["quotes"].append(q)
            if unclosed:
                open_quote = cur["sources"][-1]
        elif key == "根拠":
            cur["basis"] = val
    return claims, bad


# ---------------------------------------------------------------- 資料の本文を抜く

def pdf_text(path):
    errors = []
    for mod in ("pymupdf", "fitz"):
        try:
            m = __import__(mod)
            with m.open(path) as doc:
                return "\n".join(page.get_text() for page in doc), mod
        except ImportError:
            continue
        except Exception as e:  # noqa: BLE001
            errors.append(f"{mod}: {e}")
            break
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages), "pdfplumber"
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        errors.append(f"pdfplumber: {e}")
    try:
        import pypdf
        r = pypdf.PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in r.pages), "pypdf"
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        errors.append(f"pypdf: {e}")
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", "replace"), "pdftotext"
        errors.append("pdftotext: " + r.stderr.decode("utf-8", "replace")[:200])
    if errors:
        raise ValueError("; ".join(errors))
    raise LookupError(PDF_HINT)


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def docx_text(path):
    """本文・ヘッダー・フッター・脚注の文字。変更履歴の削除・フィールドの命令・ふりがな・複製（Fallback）は含めない。"""
    out = []

    def walk(el):
        if el.tag in (W + "del", W + "moveFrom", W + "instrText", W + "rt", FALLBACK):
            return
        if el.tag == W + "t":
            out.append(el.text or "")
        elif el.tag == W + "tab":
            out.append("\t")
        elif el.tag in (W + "br", W + "cr"):
            out.append("\n")
        elif el.tag == W + "noBreakHyphen":
            out.append("-")
        for c in el:
            walk(c)
        if el.tag == W + "p":
            out.append("\n")

    with zipfile.ZipFile(path) as z:
        parts = [n for n in z.namelist() if re.match(r"word/(header|footer)\d*\.xml$", n)]
        for n in parts + ["word/document.xml", "word/footnotes.xml", "word/endnotes.xml"]:
            if n in z.namelist():
                walk(ET.fromstring(z.read(n)))
    return "".join(out)


def xlsx_text(path):
    """セルを シート→行→列 の順に並べる（要求一覧の表を想定）。セル内の引用は1セルの中で探せる。"""
    def text_of(el):     # <si> / <is>。ふりがな（rPh）は含めない
        return "".join(t.text or "" for t in el.findall(X + "t") + el.findall(X + "r/" + X + "t"))

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [text_of(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(X + "si")]
        sheets = sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        lines = []
        for n in sheets:
            for row in ET.fromstring(z.read(n)).iter(X + "row"):
                cells = []
                for c in row.findall(X + "c"):
                    v, inline = c.find(X + "v"), c.find(X + "is")
                    if inline is not None:
                        cells.append(text_of(inline))
                    elif v is not None and v.text is not None:
                        cells.append(shared[int(v.text)] if c.get("t") == "s" else v.text)
                lines.append("\t".join(cells))
    return "\n".join(lines)


def read_source(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return pdf_text(path)
    if ext == ".docx":
        return docx_text(path), "docx"
    if ext == ".xlsx":
        return xlsx_text(path), "xlsx"
    if ext in TEXT_EXT:
        with open(path, "rb") as f:
            data = f.read()
        try:
            t = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = data.decode("cp932", "replace")   # Excel で保存した CSV など
        if ext in (".html", ".htm", ".xml"):
            t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        return t, "text"
    raise ValueError(f"対応していない形式: {ext}")


# ---------------------------------------------------------------- 比べる

DASHES = "‐‑‒–—―−ー－"


DROP_RE = re.compile(r"(?<=[a-z])-\s*(?=[a-z])|(?<=\w)-\s*\n\s*(?=\w)|[\s\u00ad「」『』⌈⌉⌊⌋]+")   # 行末で切れた英単語をつなぐ・空白と囲みを捨てる


def unify(s):
    """文字の種類をそろえる（全半角・合字・ハイフン類・引用符・大文字小文字）。"""
    s = unicodedata.normalize("NFKC", s)
    for d in DASHES:
        s = s.replace(d, "-")
    return s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").lower()


def norm(s):
    return DROP_RE.sub("", unify(s))


class Text:
    """資料の本文。詰めた文字（t）と、その各文字の元の位置（at）を持ち、数値や ID の途中で切れた一致を見分ける。"""

    def __init__(self, raw):
        self.raw = unify(raw)
        self.t = DROP_RE.sub("", self.raw)
        self.at, pos = [], 0
        for m in DROP_RE.finditer(self.raw):
            self.at += range(pos, m.start())
            pos = m.end()
        self.at += range(pos, len(self.raw))

    def cuts(self, pos, n):
        """一致 [pos, pos+n) の端が、資料の数値の途中に当たるか。"""
        a, b = self.at[pos], self.at[pos + n - 1]
        head = re.match(r"\d", self.raw[a]) and re.search(r"[0-9a-fx]$|\d\.$", self.raw[max(0, a - 2):a])
        tail = re.match(r"\d", self.raw[b]) and re.match(r"\d|\.\d", self.raw[b + 1:b + 3])
        return bool(head or tail)

    def find_all(self, nq):
        """(途中で切れていない一致の位置, 途中で切れた一致があるか)"""
        good, cut, pos = [], False, self.t.find(nq) if nq else -1
        while pos >= 0:
            if self.cuts(pos, len(nq)):
                cut = True
            else:
                good.append(pos)
            pos = self.t.find(nq, pos + 1)
        return good, cut


NUM_RE = re.compile(r"0x[0-9a-f]+|\d+(?:\.\d+)?")


def find_partial(nq, nt):
    """引用を句読点で切り、見つかった断片の割合・見つからなかった最初の断片・
    見つかった断片の周りに無い数値（0x24、5000 など）を返す。"""
    pieces = [p for p in re.split(r"[、。,;:()（）]|\.(?!\d)", nq) if len(p) >= 6 or NUM_RE.search(p)]
    if not pieces:
        return 0.0, "", []
    found = [(p, nt.find(p)) for p in pieces if p in nt]
    missing = [p for p in pieces if p not in nt]
    bad_nums = []
    if found:
        lo = min(pos for _, pos in found) - len(nq)
        hi = max(pos + len(p) for p, pos in found) + len(nq)
        window = nt[max(0, lo):hi]
        for m in missing:
            for n in NUM_RE.findall(m):
                if not re.search(r"(?<![0-9a-fx.])" + re.escape(n) + r"(?![0-9a-f.])", window):
                    bad_nums.append(n)
    return 1 - len(missing) / len(pieces), (missing[0] if missing else ""), bad_nums


def section_found(section, raw):
    m = re.match(r"^(?:§|第)?\s*(\d+(?:\.\d+)*|[A-Z](?:\.\d+)+)(?=[.\s章節項]|$)", section.strip())
    if not m:
        return True  # 「附属書」「表3」など番号でない箇所は検査しない
    sec = m.group(1)   # 「7.4.2 SecurityAccess」のように節名を添えても番号を検査する
    return re.search(r"(^|\n)\s*" + re.escape(sec) + r"\.?\s+\S", raw) is not None


def verify(claims, texts):
    out = []

    def add(sev, code, cid, msg):
        out.append({"severity": sev, "code": code, "claim": cid, "message": msg})

    for c in claims:
        cid, cat = c["id"], c["category"]
        if cat not in ("要求", "解釈", "未確認"):
            add("ERROR", "BAD_CATEGORY", cid, f"区分「{cat}」は 要求・解釈・未確認 のどれでもない")
        if cat == "要求":
            if not any(s["file"] for s in c["sources"]):
                add("ERROR", "NO_SOURCE", cid, "区分が要求なのに出典が無い")
            if not any(s["quotes"] for s in c["sources"]):
                add("ERROR", "NO_QUOTE", cid, "区分が要求なのに引用が無い")
        if cat == "解釈":
            if not c["basis"]:
                add("ERROR", "NO_BASIS", cid, "区分が解釈なのに根拠が無い")
            elif not re.search(r"C\d+", c["basis"]) and not any(s["quotes"] for s in c["sources"]):
                add("WARN", "BASIS_NO_REF", cid, "解釈の根拠が、どの主張（C番号）も指していない")
        for s in c["sources"]:
            if any(not norm(q) for q in s["quotes"]):
                add("ERROR", "EMPTY_QUOTE", cid, "引用が空。「」の中に原文を写す")
            if not s["file"]:
                if s["quotes"]:
                    add("ERROR", "QUOTE_NO_SOURCE", cid, "引用に出典が無い（「- 出典:」を「- 引用:」より先に書く）")
                continue
            if cat == "要求" and not s["quotes"]:
                add("WARN", "SOURCE_NO_QUOTE", cid, f"出典「{s['file']}」に引用が無い。この出典は未検査")
            want = s["file"].replace("\\", "/").lower()
            hits = [k for k in texts if k == want or k.endswith("/" + want)]
            if len(hits) > 1:
                add("ERROR", "FILE_AMBIGUOUS", cid, f"出典「{s['file']}」と同じ名前の資料が {len(hits)} 件ある。フォルダ名を付けて書く: {', '.join('/'.join(h.split('/')[-2:]) for h in hits)}")
                continue
            key = hits[0] if hits else want
            if key not in texts:
                if cat == "未確認":
                    continue  # 手元に無い資料を挙げるのが未確認の役目
                add("ERROR", "FILE_NOT_FOUND", cid, f"出典「{s['file']}」が渡した資料の中に無い")
                continue
            raw, nt, how = texts[key]
            if raw is None:
                add("WARN", "UNREADABLE", cid, f"「{s['file']}」の本文を抜き出せない（{how}）。引用は未検査")
                continue
            unknown = s["version"] in ("不明", "版不明", "なし", "-")
            if cat == "要求" and (unknown or not s["version"]):
                add("WARN", "VERSION_UNKNOWN", cid, f"「{s['file']}」の版が書かれていない。資料で確かめ、分からなければ「版: 不明」と書いて懸念点に挙げる")
            elif s["version"] and not unknown and not nt.find_all(norm(s["version"]))[0]:
                add("ERROR", "VERSION_NOT_FOUND", cid, f"版「{s['version']}」が「{s['file']}」に無い（版の取り違え）")
            rid_pos = []
            if s["rid"]:
                rid_pos = nt.find_all(norm(s["rid"]))[0]
                if not rid_pos:
                    add("ERROR", "ID_NOT_FOUND", cid, f"要求 ID「{s['rid']}」が「{s['file']}」に無い")
            if s["section"] and not section_found(s["section"], raw):
                add("WARN", "SECTION_NOT_FOUND", cid, f"章「{s['section']}」の見出しが「{s['file']}」に見つからない。要目視")
            s["checked"] = True
            for q in s["quotes"]:
                nq = norm(q)
                if not nq:
                    continue
                pos, cut = nt.find_all(nq)
                if pos:
                    # 要求の追跡表や目次にも ID が出るので、いちばん近い組で見る
                    gap = min((abs(p - r) for p in pos for r in rid_pos), default=0)
                    if gap > FAR:
                        add("WARN", "ID_FAR", cid, f"要求 ID「{s['rid']}」と引用が {gap:,} 字離れている。別の要求を引いている疑い")
                    continue
                if cut:
                    add("ERROR", "VALUE_MISMATCH", cid, f"引用の端が、資料の数値の途中で切れている（桁の写し落としの疑い）: 「{q[:40]}」")
                    continue
                ratio, miss, bad_nums = find_partial(nq, nt.t)
                if ratio >= 0.5 and bad_nums:
                    add("ERROR", "VALUE_MISMATCH", cid,
                        f"引用の大部分は資料にあるが、数値 {', '.join(bad_nums)} がその近くに無い（値の写し間違いの疑い）: 「{miss[:40]}」")
                elif ratio == 1:
                    add("WARN", "QUOTE_JOINED", cid, "引用の各部分は資料にあるが、続いていない（「…」で省いた・離れた文をつないだ疑い）。引用を分ける。ページや表をまたいだだけなら理由を書く")
                elif ratio >= 0.5:
                    add("WARN", "QUOTE_PARTIAL", cid, f"引用の {ratio:.0%} だけ見つかった。資料に無い部分（正規化後）: 「{miss[:40]}」。要目視")
                else:
                    add("ERROR", "QUOTE_NOT_FOUND", cid, f"引用が「{s['file']}」に無い: 「{q[:40]}」")
    return out


def collect(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in sorted(names)]
        else:
            files.append(p)
    return files


def out_name(path, used):
    """書き出すファイル名。同じ名前の資料が2つあれば、親フォルダの名前を前に付ける（上書きしない）。"""
    name = os.path.basename(path)
    if name.lower() in used:
        name = os.path.basename(os.path.dirname(os.path.abspath(path))) + "_" + name
    used.add(name.lower())
    return name + ".txt"


def extract(files, out):
    """資料を読む段階（手順3）で使う。抜き出した本文をファイルに書き、資料ごとの文字数を出す。"""
    os.makedirs(out, exist_ok=True)
    rc, used = 0, set()
    for path in files:
        try:
            raw, how = read_source(path)
        except LookupError as e:
            print(f"ERROR: {e}")
            return 2
        except (ValueError, OSError, zipfile.BadZipFile, KeyError) as e:
            print(f"UNREADABLE {os.path.basename(path)}: {str(e)[:120]}")
            rc = 1
            continue
        dst = os.path.join(out, out_name(path, used))
        with open(dst, "w", encoding="utf-8") as f:
            f.write(raw)
        note = "（本文がほぼ空。スキャン画像の PDF の疑い）" if len(norm(raw)) < 50 else ""
        print(f"{dst}  {len(raw):,} 字  [{how}]{note}")
    return rc


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="調査台帳の引用を資料の本文と突き合わせる")
    ap.add_argument("ledger", help="台帳。--extract のときは省く")
    ap.add_argument("sources", nargs="*")
    ap.add_argument("--extract", metavar="DIR", help="台帳を使わず、資料の本文を DIR/<資料名>.txt に書き出すだけ")
    ap.add_argument("--json")
    ap.add_argument("--dump")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code
    if a.extract:
        return extract(collect([a.ledger] + a.sources), a.extract)
    if not a.sources:
        print("ERROR: 資料のファイルかフォルダを指定する")
        return 2
    try:
        with open(a.ledger, encoding="utf-8-sig") as f:
            claims, bad = parse_ledger(f.read())
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: 台帳を読めない: {e}")
        return 2
    if not claims:
        print("ERROR: 台帳に主張（## C1: ...）が1つも無い")
        return 2
    missing = [p for p in a.sources if not os.path.exists(p)]
    if missing:
        print("ERROR: 資料が見つからない: " + ", ".join(missing))
        return 2
    texts, used = {}, set()
    for path in collect(a.sources):
        key = os.path.abspath(path).replace("\\", "/").lower()     # 同じファイルを2通りで渡されても1件に数える
        try:
            raw, how = read_source(path)
            if not norm(raw) or (path.lower().endswith(".pdf") and len(norm(raw)) < 50):
                texts[key] = (None, None, "本文がほぼ空。スキャン画像の PDF の疑い")
            else:
                texts[key] = (raw, Text(raw), how)
                if a.dump:
                    os.makedirs(a.dump, exist_ok=True)
                    with open(os.path.join(a.dump, out_name(path, used)), "w", encoding="utf-8") as f:
                        f.write(raw)
        except LookupError as e:
            print(f"ERROR: {e}")
            return 2
        except (ValueError, OSError, zipfile.BadZipFile, KeyError) as e:
            texts[key] = (None, None, str(e)[:120])
    found = [{"severity": "ERROR", "code": "BAD_HEADING", "claim": "-", "message": m} for m in bad] + verify(claims, texts)
    for f in found:
        print(f"{f['claim']:4} {f['severity']:5} {f['code']:17} {f['message']}")
    cats = {}
    for c in claims:
        cats[c["category"]] = cats.get(c["category"], 0) + 1
    errors = sum(f["severity"] == "ERROR" for f in found)
    warns = len(found) - errors
    quotes = sum(len(s["quotes"]) for c in claims for s in c["sources"])
    checked = sum(len(s["quotes"]) for c in claims for s in c["sources"] if s.get("checked"))
    print(f"citations: 主張 {len(claims)} 件（" + "・".join(f"{k or '区分なし'} {v}" for k, v in cats.items())
          + f"）/ 引用 {quotes} 件（突き合わせた {checked} 件）/ 資料 {len(texts)} 件 / ERROR {errors} 件 / WARN {warns} 件")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"findings": found, "claims": len(claims), "categories": cats,
                       "sources": {k: v[2] for k, v in texts.items()}}, f, ensure_ascii=False, indent=1)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
