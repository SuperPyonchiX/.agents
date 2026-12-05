#!/usr/bin/env python3
"""調査台帳（research.md）の引用を、資料の本文と機械的に突き合わせる。

台帳の書式（assets/templates/research.template.md と同じ）:

    ## C1: <確かめたい主張。1文>
    - 区分: 要求 | 解釈 | 未確認
    - 出典: <資料のファイル名> | 版: <R22-11 など> | 箇所: <章番号 7.4.2 など> | ID: <SWS_Dcm_00033 など>
    - 引用: 「<資料の原文をそのまま>」
    - 根拠: <解釈のとき。どの主張（C番号）の要求から何を推したか>

  1つの主張に「出典」と「引用」の組を複数書いてよい（引用は直前の出典に属する）。
  版・箇所・ID は分からなければ省く（「| 版: 」ごと書かない）。

検査:
  ERROR NO_SOURCE        区分が要求なのに、出典が無い
  ERROR NO_QUOTE         区分が要求なのに、引用が1つも無い
  ERROR FILE_NOT_FOUND   出典のファイルが、渡した資料の中に無い
  ERROR QUOTE_NOT_FOUND  引用がその資料の本文に無い（空白・改行・全半角・ハイフンの違いは無視して比べる）
  WARN  QUOTE_PARTIAL    引用の一部だけ見つかった（表の中やページをまたぐ文で起きやすい）。要目視
  ERROR VALUE_MISMATCH   引用の大部分は見つかったが、見つからない部分の数値（0x24・5000 など）が、
                         見つかった部分の近くに無い（値・NRC・時間の写し間違い）
  ERROR ID_NOT_FOUND     要求 ID がその資料に無い
  WARN  ID_FAR           要求 ID と引用が資料の中で離れている（3,000 字超）。別の要求を引いている疑い
  WARN  SECTION_NOT_FOUND 章番号の見出しが見つからない（PDF の抜き出しで見出しが崩れることもある。要目視）
  ERROR VERSION_NOT_FOUND 版の表記がその資料のどこにも無い（版の取り違え）
  ERROR NO_BASIS         区分が解釈なのに、根拠が無い
  WARN  BASIS_NO_REF     解釈の根拠が、どの主張（C番号）も指さず、解釈自身の引用も無い
  ERROR BAD_CATEGORY     区分が 要求・解釈・未確認 のどれでもない
  WARN  UNREADABLE       資料の本文を抜き出せない（スキャン画像の PDF、対応していない形式）。その資料の引用は未検査

使い方:
    python verify_citations.py <research.md> <資料のファイルかフォルダ> [...] [--json <出力.json>] [--dump <dir>]

  --dump  抜き出した本文を <dir>/<資料名>.txt に書く（一致しない理由を目で見るとき）

    python verify_citations.py --extract <dir> <資料のファイルかフォルダ> [...]

  --extract  台帳を使わず、資料の本文を <dir>/<資料名>.txt に書き出すだけ（資料を読む段階で使う）。
             終了コード 0 = 全部読めた / 1 = 読めない資料がある / 2 = PDF を読む手段が無い

対応する資料: .pdf（PyMuPDF・pdfplumber・pypdf・pdftotext のどれか）、.docx .xlsx（標準ライブラリ）、
              .txt .md .html .htm .xml .csv（そのまま読む）

終了コード: 0 = ERROR なし（WARN のみも 0） / 1 = ERROR あり
            2 = 台帳が読めない・引数の誤り・PDF を読む手段が1つも無い（導入方法を出す）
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

TEXT_EXT = {".txt", ".md", ".html", ".htm", ".xml", ".csv"}
FAR = 3000
PDF_HINT = ("PDF を読む手段が無い。次のどれかを入れる: pip install pymupdf / pip install pdfplumber / "
            "pip install pypdf / poppler-utils（pdftotext）")


# ---------------------------------------------------------------- 台帳を読む

def parse_ledger(text):
    claims, cur = [], None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^##\s*(C\d+)\s*[:：]\s*(.*)$", line)
        if m:
            cur = {"id": m.group(1), "claim": m.group(2).strip(), "category": "", "sources": [], "basis": ""}
            claims.append(cur)
            continue
        if line.startswith("#"):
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
            q = re.sub(r"^[「『\"“]", "", q)
            q = re.sub(r"[」』\"”]$", "", q)
            if not cur["sources"]:
                cur["sources"].append({"file": "", "version": "", "section": "", "rid": "", "quotes": []})
            cur["sources"][-1]["quotes"].append(q)
        elif key == "根拠":
            cur["basis"] = val
    return claims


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


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def xlsx_text(path):
    """セルを シート→行→列 の順に並べる（要求一覧の表を想定）。セル内の引用は1セルの中で探せる。"""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
                shared.append(html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))))
        sheets = sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        lines = []
        for n in sheets:
            xml = z.read(n).decode("utf-8", "replace")
            for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
                cells = []
                for attrs, body in re.findall(r"<c([^>]*)>(.*?)</c>", row, re.S):
                    v = re.search(r"<v>(.*?)</v>", body, re.S)
                    if 't="s"' in attrs and v:
                        cells.append(shared[int(v.group(1))])
                    elif 't="inlineStr"' in attrs:
                        cells.append(html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", body, re.S))))
                    elif v:
                        cells.append(html.unescape(v.group(1)))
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
        with open(path, encoding="utf-8", errors="replace") as f:
            t = f.read()
        if ext in (".html", ".htm", ".xml"):
            t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        return t, "text"
    raise ValueError(f"対応していない形式: {ext}")


# ---------------------------------------------------------------- 比べる

DASHES = "‐‑‒–—―−ー－"


def norm(s):
    """比較用に正規化する。全半角・合字（NFKC）、ハイフン類、行末のハイフネーション、空白をそろえる。"""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("­", "")
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)  # 行末で切れた英単語をつなぐ
    for d in DASHES:
        s = s.replace(d, "-")
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    s = re.sub(r"[「」『』⌈⌉⌊⌋]", "", s)  # ⌈⌋ は AUTOSAR の要求の囲み。PDF では文の途中に挟まる
    s = re.sub(r"\s+", "", s)
    return s.lower()


NUM_RE = re.compile(r"0x[0-9a-f]+|\d+(?:\.\d+)?")


def find_partial(nq, nt):
    """引用を句読点で切り、見つかった断片の割合・見つからなかった最初の断片・
    見つかった断片の周りに無い数値（0x24、5000 など）を返す。"""
    pieces = [p for p in re.split(r"[、。,;:()（）]|\.(?!\d)", nq) if len(p) >= 6]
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
    sec = section.strip().rstrip(".")
    if not re.match(r"^[\dA-Z]+(\.\d+)*$", sec):
        return True  # 「附属書」など番号でない箇所は検査しない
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
            if not s["file"]:
                continue
            key = os.path.basename(s["file"]).lower()
            if key not in texts:
                if cat == "未確認":
                    continue  # 手元に無い資料を挙げるのが未確認の役目
                add("ERROR", "FILE_NOT_FOUND", cid, f"出典「{s['file']}」が渡した資料の中に無い")
                continue
            raw, nt, how = texts[key]
            if raw is None:
                add("WARN", "UNREADABLE", cid, f"「{s['file']}」の本文を抜き出せない（{how}）。引用は未検査")
                continue
            if s["version"] and norm(s["version"]) not in nt:
                add("ERROR", "VERSION_NOT_FOUND", cid, f"版「{s['version']}」が「{s['file']}」に無い（版の取り違え）")
            rid_pos = -1
            if s["rid"]:
                rid_pos = nt.find(norm(s["rid"]))
                if rid_pos < 0:
                    add("ERROR", "ID_NOT_FOUND", cid, f"要求 ID「{s['rid']}」が「{s['file']}」に無い")
            if s["section"] and not section_found(s["section"], raw):
                add("WARN", "SECTION_NOT_FOUND", cid, f"章「{s['section']}」の見出しが「{s['file']}」に見つからない。要目視")
            for q in s["quotes"]:
                nq = norm(q)
                pos = nt.find(nq)
                if pos >= 0:
                    if rid_pos >= 0 and abs(pos - rid_pos) > FAR:
                        add("WARN", "ID_FAR", cid, f"要求 ID「{s['rid']}」と引用が {abs(pos - rid_pos):,} 字離れている。別の要求を引いている疑い")
                    continue
                ratio, miss, bad_nums = find_partial(nq, nt)
                if ratio >= 0.5 and bad_nums:
                    add("ERROR", "VALUE_MISMATCH", cid,
                        f"引用の大部分は資料にあるが、数値 {', '.join(bad_nums)} がその近くに無い（値の写し間違いの疑い）: 「{miss[:40]}」")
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


def extract(files, out):
    """資料を読む段階（手順3）で使う。抜き出した本文をファイルに書き、資料ごとの文字数を出す。"""
    os.makedirs(out, exist_ok=True)
    rc = 0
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
        dst = os.path.join(out, os.path.basename(path) + ".txt")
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
    except SystemExit:
        return 2
    if a.extract:
        return extract(collect([a.ledger] + a.sources), a.extract)
    if not a.sources:
        print("ERROR: 資料のファイルかフォルダを指定する")
        return 2
    try:
        with open(a.ledger, encoding="utf-8") as f:
            claims = parse_ledger(f.read())
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: 台帳を読めない: {e}")
        return 2
    if not claims:
        print("ERROR: 台帳に主張（## C1: ...）が1つも無い")
        return 2
    texts = {}
    for path in collect(a.sources):
        key = os.path.basename(path).lower()
        try:
            raw, how = read_source(path)
            if len(norm(raw)) < 50:
                texts[key] = (None, None, "本文がほぼ空。スキャン画像の PDF の疑い")
            else:
                texts[key] = (raw, norm(raw), how)
                if a.dump:
                    os.makedirs(a.dump, exist_ok=True)
                    with open(os.path.join(a.dump, os.path.basename(path) + ".txt"), "w", encoding="utf-8") as f:
                        f.write(raw)
        except LookupError as e:
            print(f"ERROR: {e}")
            return 2
        except (ValueError, OSError, zipfile.BadZipFile, KeyError) as e:
            texts[key] = (None, None, str(e)[:120])
    found = verify(claims, texts)
    for f in found:
        print(f"{f['claim']:4} {f['severity']:5} {f['code']:17} {f['message']}")
    cats = {}
    for c in claims:
        cats[c["category"]] = cats.get(c["category"], 0) + 1
    errors = sum(f["severity"] == "ERROR" for f in found)
    warns = len(found) - errors
    quotes = sum(len(s["quotes"]) for c in claims for s in c["sources"])
    print(f"citations: 主張 {len(claims)} 件（" + "・".join(f"{k or '区分なし'} {v}" for k, v in cats.items())
          + f"）/ 引用 {quotes} 件 / 資料 {len(texts)} 件 / ERROR {errors} 件 / WARN {warns} 件")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"findings": found, "claims": len(claims), "categories": cats,
                       "sources": {k: v[2] for k, v in texts.items()}}, f, ensure_ascii=False, indent=1)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
