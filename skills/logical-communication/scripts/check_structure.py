#!/usr/bin/env python3
"""論理構造（structure.md）の形を検査する。中身の妥当性（根拠が結論を支えるか等）は見ない。

structure.md の書式（assets/templates/structure.template.md と同じ）:

    ## 問い
    <読み手が知りたいこと。1文>
    ## 読み手（任意。検査しない）
    <誰が読むか>
    ## 結論
    <答え。1文>
    ## 根拠
    ### 根拠1: <主張。1文>
    - [事実] <内容>（出典: <資料・ログ・仕様書の箇所>）
    - [分析] <内容>
    - [例] <内容>
    - [推測] <内容>
    - [未] <まだ無い裏付け>
    ### 根拠2: ...
    ## 追加分析
    - <何を調べれば、どの [未] が埋まるか>

検査（ERROR は直すまで先に進まない。WARN は直すか、理由をレビュー表に書く）:
  ERROR NO_QUESTION    「## 問い」が無いか空
  ERROR NO_CONCLUSION  「## 結論」が無いか空
  ERROR MULTI_CONCL    結論が2文以上（句点「。」が2つ以上、または2行以上）
  ERROR REASON_COUNT   根拠が 2〜4 個でない
  ERROR BAD_HEADING    根拠の見出しが「### 根拠1: 主張」の形でない
  ERROR NO_CLAIM       根拠の主張が空
  ERROR EMPTY_ITEM     ラベルだけで中身の無い行（雛形の消し忘れ）
  ERROR NO_SUPPORT     裏付け（[事実][分析][例]）が1つも無い根拠がある（[推測][未] だけは裏付けに数えない）
  ERROR BAD_LABEL      裏付けの行が [事実][分析][例][推測][未] のどれでも始まらない
  ERROR UNTRACKED      [未] があるのに「## 追加分析」が無いか空
  WARN  UNTRACKED_COUNT [未] の数が「## 追加分析」の行数より多い
  WARN  NO_SOURCE      [事実] に「出典:」が無いか、中身が空
  WARN  DUP_REASON     同じ主張の根拠が2つある
  WARN  LONG_SENTENCE  問い・結論・根拠の主張が 80 字を超える（1文で言い切れていない疑い）
  WARN  GUESS_HEAVY    [推測] と [未] が、裏付けの行の半分以上

使い方:
    python check_structure.py <structure.md> [--json <出力.json>]

終了コード: 0 = ERROR なし（WARN のみも 0） / 1 = ERROR あり / 2 = 読めない・引数の誤り
依存: 標準ライブラリのみ
"""
import argparse
import json
import re
import sys

LABELS = ("事実", "分析", "例", "推測", "未")
SUPPORT = ("事実", "分析", "例")
MAX_LEN = 80


def parse(text):
    sec, reason = None, None
    doc = {"問い": [], "結論": [], "根拠": [], "追加分析": [], "見出しの誤り": []}
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
            name = m.group(1)
            sec = name if name in doc else None
            reason = None
            continue
        m = re.match(r"^###\s*根拠\s*\d*\s*(?:（[^）]*）|\([^)]*\))?\s*[:：]\s*(.*)$", line)
        if m and sec == "根拠":
            reason = {"claim": m.group(1).strip(), "items": []}
            doc["根拠"].append(reason)
            continue
        if sec == "根拠":
            if line.startswith("#"):      # 読めない見出しを前の根拠に混ぜない
                doc["見出しの誤り"].append(line)
                reason = {"claim": line.lstrip("# "), "items": []}
                doc["根拠"].append(reason)
            elif reason is not None and line.lstrip("-* ").strip():
                reason["items"].append(line.lstrip("-* ").strip())   # 「- 」以外の行もラベルの検査に掛ける
            continue
        if sec in ("問い", "結論"):
            doc[sec].append(line)
        elif sec == "追加分析" and line.lstrip("-*0123456789. ").strip():
            doc[sec].append(line.lstrip("-*0123456789. ").strip())
    return doc


def label_of(item):
    m = re.match(r"^[\[［]\s*(事実|分析|例|推測|未)\s*[\]］]", item)
    return m.group(1) if m else None


def is_blank_item(item):
    """ラベルと空の出典だけの行（雛形の消し忘れ）か。"""
    body = re.sub(r"^[\[［][^\]］]*[\]］]", "", item)
    return not re.sub(r"出典|[（）()：:\s]", "", body)


def sentences(text):
    """文に分ける。括弧の中の句点（「〜（仮説。未検証）」など）は区切りに数えない。"""
    text = re.sub(r"（[^）]*）|\([^)]*\)|「[^」]*」", "", text)
    return [s for s in re.split(r"[。！？!?]", text) if s.strip()]


def check(doc):
    out = []

    def add(sev, code, msg):
        out.append({"severity": sev, "code": code, "message": msg})

    q = " ".join(doc["問い"]).strip()
    c = " ".join(doc["結論"]).strip()
    if not q:
        add("ERROR", "NO_QUESTION", "「## 問い」が無いか空。読み手が何を知りたいかを1文で書く")
    if not c:
        add("ERROR", "NO_CONCLUSION", "「## 結論」が無いか空。問いへの答えを1文で書く")
    elif len(doc["結論"]) > 1 or len(sentences(c)) > 1:
        add("ERROR", "MULTI_CONCL", f"結論が2文以上ある: {c[:60]}")
    n = len(doc["根拠"])
    if not 2 <= n <= 4:
        add("ERROR", "REASON_COUNT", f"根拠が {n} 個。2〜4 個にまとめる")
    for h in doc["見出しの誤り"]:
        add("ERROR", "BAD_HEADING", f"根拠の見出しは「### 根拠1: 主張」の形で書く: {h[:40]}")
    seen = {}
    total = weak = 0
    for i, r in enumerate(doc["根拠"], 1):
        labels = []
        if not r["claim"]:
            add("ERROR", "NO_CLAIM", f"根拠{i} の主張が空")
        for it in r["items"]:
            if is_blank_item(it):
                add("ERROR", "EMPTY_ITEM", f"根拠{i} に中身の無い行がある（雛形の消し忘れ）: {it[:40]}")
                continue
            lb = label_of(it)
            if lb is None:
                add("ERROR", "BAD_LABEL", f"根拠{i} の行にラベルが無い: {it[:40]}")
                continue
            labels.append(lb)
            if lb == "事実" and not re.search(r"出典\s*[:：]\s*[^\s）)]", it):
                add("WARN", "NO_SOURCE", f"根拠{i} の [事実] に出典が無い: {it[:40]}")
        if not any(lb in SUPPORT for lb in labels):
            add("ERROR", "NO_SUPPORT", f"根拠{i}「{r['claim'][:30]}」に裏付け（[事実][分析][例]）が無い")
        total += len(labels)
        weak += sum(lb in ("推測", "未") for lb in labels)
        key = re.sub(r"\s", "", r["claim"])
        if key and key in seen:
            add("WARN", "DUP_REASON", f"根拠{seen[key]} と根拠{i} が同じ主張")
        seen.setdefault(key, i)
        if len(r["claim"]) > MAX_LEN:
            add("WARN", "LONG_SENTENCE", f"根拠{i} の主張が {len(r['claim'])} 字")
    for name, text in (("問い", q), ("結論", c)):
        if len(text) > MAX_LEN:
            add("WARN", "LONG_SENTENCE", f"{name}が {len(text)} 字")
    has_open = any(label_of(it) == "未" for r in doc["根拠"] for it in r["items"])
    if has_open and not doc["追加分析"]:
        add("ERROR", "UNTRACKED", "[未] があるのに「## 追加分析」が無いか空。何を調べれば埋まるかを書く")
    n_open = sum(label_of(it) == "未" for r in doc["根拠"] for it in r["items"])
    if doc["追加分析"] and n_open > len(doc["追加分析"]):
        add("WARN", "UNTRACKED_COUNT", f"[未] が {n_open} 件に対して追加分析が {len(doc['追加分析'])} 件。どの [未] が埋まるかを追加分析の各行に書く")
    if total and weak * 2 >= total:
        add("WARN", "GUESS_HEAVY", f"裏付け {total} 行のうち {weak} 行が [推測] か [未]。結論を「仮説」と明記する")
    return out


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="論理構造（structure.md）の形を検査する")
    ap.add_argument("file")
    ap.add_argument("--json")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:  # --help は 0、引数の誤りは 2
        return e.code
    try:
        with open(a.file, encoding="utf-8-sig") as f:
            doc = parse(f.read())
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: 読めない: {e}")
        return 2
    found = check(doc)
    for f in found:
        print(f"{f['severity']:5} {f['code']:13} {f['message']}")
    errors = sum(f["severity"] == "ERROR" for f in found)
    warns = len(found) - errors
    print(f"structure: 根拠 {len(doc['根拠'])} 個 / ERROR {errors} 件 / WARN {warns} 件")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"findings": found, "reasons": len(doc["根拠"])}, f, ensure_ascii=False, indent=1)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
