#!/usr/bin/env python3
"""スキルディレクトリの仕様適合と構造を機械的に検証する。

使い方:
    python scripts/validate_skill.py <スキルディレクトリ>

終了コード 0 で合格。不合格時は失敗項目を標準出力に列挙して 1 を返す。
WARN のみなら合格（0）だが、内容は表示する。引数の指定ミスとディレクトリが無いときは 2。

検査は2系統ある:

1. **仕様適合** — frontmatter の許可キー、name の kebab-case と長さ、
   description の山括弧禁止と長さ。Agent Skill の公式仕様に基づく。
2. **構造** — name とディレクトリ名の一致、description の 200 文字以内
   （claude.ai の上限。超過は ERROR）、YAML として壊れる書き方（WARN）、リンク切れ、
   同梱ファイル（references/ templates/ examples/ assets/）の孤児、行数、
   evals/evals.json の形式（ファイルがある場合のみ。不備は WARN）。
   references/review-checklist.md と AGENTS.md に基づく、この置き場固有の検査。

依存は標準ライブラリのみ。Claude Code 以外の環境（Codex 等）へこのスキルを
そのまま持ち出せるようにするためで、外部パッケージや特定のディレクトリ配置を
前提にしない。

なお skill-creator に scripts/quick_validate.py が同梱されている場合、それが
上記 1 と同じ範囲を見る（あちらは PyYAML を要求するので、こちらから委譲は
していない）。**仕様が変わったら両方に追随が要る**
ことは意識しておくこと。ルールの出典は各定数のコメントに書いてある。

このスクリプトが見るのは references/review-checklist.md のうち
**機械判定できる項目だけ**である。次のような主観的な項目は対象外で、
目視レビューに残る:

  - description に想定する依頼文言が具体的に列挙されているか
  - 指示が命令形で書かれているか
  - ループに成功条件・上限・諦め条件がそろっているか
  - 並列枝の担当範囲が重複していないか
  - 初めて見るエージェントが推測を挟まずに実行できるか

つまり「合格 = 良いスキル」ではない。合格は、チェックリストを人手で
当てる前に潰せる機械的な不備がゼロ、という意味でしかない。
"""

import json
import re
import sys
from pathlib import Path

# Windows のコンソールは既定が cp932 のことがあり、日本語の指摘が文字化けする。
# 検証結果が読めないと修正できないので、出力を UTF-8 に固定する。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 参照ファイルにこの行数を超えたら目次を求める（file-splitting.md）
TOC_REQUIRED_LINES = 100
# SKILL.md 本文がこの行数に近づいたら分割を検討する（file-splitting.md）
SKILL_MD_MAX_LINES = 500
# description がこの文字数未満なら、発火の手がかりとして短すぎるとみなす
DESCRIPTION_MIN_CHARS = 60
# この置き場の description の上限。claude.ai（WEB版）の上限に合わせ、超えたら ERROR。
# 全スキル分が毎セッション読み込まれる固定費でもある（AGENTS.md「SKILL.md の規約」）
# （tools/pack_skill.py と skill-portfolio-audit の audit_skills.py と同じ判定条件）
DESCRIPTION_LOCAL_MAX_CHARS = 200
# 孤児検査の対象ディレクトリ（再帰的に走査する）。SKILL.md からも references/ からも
# 参照されない同梱ファイルは、読ませる導線がないので置いていないのと変わらない。
ORPHAN_SCAN_DIRS = ("references", "templates", "examples", "assets")

# --- ここから Agent Skill の公式仕様に由来する定数 ---
# frontmatter に置いてよいキー。これ以外があるとスキルの読み込みが弾かれる。
ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
}
NAME_MAX_CHARS = 64
DESCRIPTION_MAX_CHARS = 1024
COMPATIBILITY_MAX_CHARS = 500
# name は kebab-case（英小文字・数字・ハイフン）のみ
NAME_PATTERN = re.compile(r"^[a-z0-9-]+$")

# スキル内のファイルを指していると断定できるパスだけを拾う。
#
# 裸のファイル名（`state.json`、`progress.md` など）は意図的に対象外にしている。
# スキルの文書では、それが「このスキル内のファイルへの参照」なのか
# 「生成されるスキルが作る成果物の名前」なのかを表記から区別できず、
# 拾うと後者を大量に誤検出するため。誤検出だらけの検証は使われなくなる
# （references/loop-engineering.md の「評価は信頼できる形で」に反する）。
#
# 結果として、参照ファイル同士の同階層リンク（`loop-engineering.md` など）は
# 未検査のまま残る。これは既知の穴。ただし実際に起きた破損は
# すべて references/ 接頭辞つきのリンクであり、そこは完全に覆えている。
SKILL_SUBDIRS = r"(?:references|scripts|assets|templates|examples)"
LINK_PATTERNS = [
    re.compile(r"\[[^\]]*\]\(([^)]+)\)"),                  # markdown リンク
    re.compile(rf"`({SKILL_SUBDIRS}/[^`\n]+)`"),           # バッククォート内の skill 相対パス
]

# パスとして追いかけない外部参照
EXTERNAL = re.compile(r"^(https?:|mailto:|#)")

# 引用符で囲まない値にあると、YAML として読むツールでエラーになるか途中で切れる書き方
# （ブロック記法の `|` と `>` は正しい YAML なので含めない）
YAML_UNSAFE = re.compile(r"^[`@%&*!\[\]{},#]|^[-?:]\s|:\s|:$|\s#")


class Report:
    def __init__(self):
        self.errors = []
        self.warns = []

    def error(self, where, msg):
        self.errors.append((where, msg))

    def warn(self, where, msg):
        self.warns.append((where, msg))

    def dump(self):
        for where, msg in self.errors:
            print(f"ERROR  {where}: {msg}")
        for where, msg in self.warns:
            print(f"WARN   {where}: {msg}")
        print()
        print(f"ERROR {len(self.errors)} 件 / WARN {len(self.warns)} 件")
        if self.errors:
            print("不合格。上の ERROR を解消すること。")
        elif self.warns:
            print("合格（WARN あり）。WARN は判断のうえ対応する。")
        else:
            print("合格。ただし主観項目は references/review-checklist.md で別途確認すること。")
        return 1 if self.errors else 0


def parse_frontmatter(text):
    """--- で囲まれた frontmatter を素朴に行パースする。

    PyYAML に依存しないため、`key: value` の 1 行形式と、`metadata:` 直下の
    1 段ネスト（`  version: ...` など）だけを解釈する。
    戻り値は (フィールド辞書, エラー文字列 or None)。`metadata` の値はネストした
    キーの辞書になる。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, "frontmatter が見つからない（1 行目が `---` でない）"
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, "frontmatter の終端 `---` が見つからない"

    fields = {}
    key = None
    subkey = None
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        n = re.match(r"^\s+([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key = m.group(1)
            subkey = None
            fields[key] = {} if key == "metadata" else m.group(2).strip()
        elif n and key == "metadata":
            subkey = n.group(1)
            fields[key][subkey] = n.group(2).strip()
        elif key and line.strip():
            # 折り返された値の続き
            if key == "metadata":
                if subkey:
                    fields[key][subkey] += " " + line.strip()
            else:
                fields[key] += " " + line.strip()
    return fields, None


def read_text(path, rep):
    """UTF-8 で読む。読めなければ ERROR にして空文字を返す（スタックトレースで止めない）。"""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        rep.error(path.name, f"読めない。UTF-8 で保存し直すこと（{e}）")
        return ""
    if text.startswith("\ufeff"):
        if path.name == "SKILL.md":
            rep.error(path.name, "先頭に BOM がある。frontmatter の `---` が1行目と認識されないので、BOM なしの UTF-8 で保存し直すこと")
        text = text[1:]
    return text


def extract_paths(text):
    """本文からスキルルート相対のパス候補を抽出する。"""
    found = set()
    for pat in LINK_PATTERNS:
        for m in pat.finditer(text):
            found.add(m.group(1))

    out = set()
    for p in found:
        p = p.strip()
        if not p or EXTERNAL.match(p):
            continue
        # テンプレートのプレースホルダは実在しなくてよい
        if "<" in p or ">" in p or "*" in p:
            continue
        p = p.split("#", 1)[0]  # 節へのリンクはファイルの実在だけを見る
        if p:
            out.add(p)
    return out


def resolve(skill_dir, source_file, path):
    """パスをスキルルート基準・ファイル基準の順に解決する。

    参照ファイル同士は同階層で書かれ、スキルルート配下の references/ や
    assets/ はルート基準で書かれる。どちらかで実在すれば良しとする。
    """
    candidates = [skill_dir / path, source_file.parent / path]
    return any(c.exists() for c in candidates)


def check_frontmatter(skill_dir, skill_md_text, rep):
    fields, err = parse_frontmatter(skill_md_text)
    if err:
        rep.error("SKILL.md", err)
        return

    # --- 仕様適合 ---
    unexpected = set(fields) - ALLOWED_FRONTMATTER_KEYS
    if unexpected:
        rep.error(
            "SKILL.md",
            f"frontmatter に未知のキーがある: {', '.join(sorted(unexpected))}。"
            f"置いてよいのは {', '.join(sorted(ALLOWED_FRONTMATTER_KEYS))} のみ",
        )

    name = fields.get("name")
    if not name:
        rep.error("SKILL.md", "frontmatter に `name` がない")
    else:
        if not NAME_PATTERN.match(name):
            rep.error(
                "SKILL.md",
                f"`name: {name}` は kebab-case（英小文字・数字・ハイフン）にすること",
            )
        elif name.startswith("-") or name.endswith("-") or "--" in name:
            rep.error(
                "SKILL.md",
                f"`name: {name}` はハイフンで始まる/終わる、または連続ハイフンを含んでいる",
            )
        if len(name) > NAME_MAX_CHARS:
            rep.error(
                "SKILL.md",
                f"name が {len(name)} 文字。上限は {NAME_MAX_CHARS} 文字",
            )
        # --- 構造（このスキル固有の規約）---
        if name != skill_dir.name:
            rep.error(
                "SKILL.md",
                f"`name: {name}` がディレクトリ名 `{skill_dir.name}` と一致しない",
            )

    desc = fields.get("description")
    if not desc:
        rep.error("SKILL.md", "frontmatter に `description` がない")
    else:
        # テンプレートの穴埋めを忘れると、ここで確実に捕まる
        if "<" in desc or ">" in desc:
            rep.error(
                "SKILL.md",
                "description に山括弧（< >）を含めてはいけない。"
                "テンプレートのプレースホルダを埋め残していないか確認すること",
            )
        if len(desc) > DESCRIPTION_MAX_CHARS:
            rep.error(
                "SKILL.md",
                f"description が {len(desc)} 文字。上限は {DESCRIPTION_MAX_CHARS} 文字",
            )
        elif len(desc) < DESCRIPTION_MIN_CHARS:
            rep.warn(
                "SKILL.md",
                f"description が {len(desc)} 文字と短い。"
                "「何をするか」と「いつ使うか」の両方が書かれているか確認すること",
            )
        elif len(desc) > DESCRIPTION_LOCAL_MAX_CHARS:
            rep.error(
                "SKILL.md",
                f"description が {len(desc)} 文字。この置き場の上限は {DESCRIPTION_LOCAL_MAX_CHARS} 文字。"
                "claude.ai の上限であり、毎セッション読み込まれる固定費でもあるので、"
                "定型句と不要な名指しを削ること",
            )
        quoted = len(desc) >= 2 and desc[0] == desc[-1] and desc[0] in "\"'"
        m = None if quoted else YAML_UNSAFE.search(desc)
        if m:
            rep.warn(
                "SKILL.md",
                f"description の「{desc[max(0, m.start() - 8):m.end() + 8]}」は、YAML として読むツールで"
                "エラーになるか途中で切れる。値を引用符で囲むか、全角の「：」などに替えること",
            )

    compat = fields.get("compatibility")
    if compat and len(compat) > COMPATIBILITY_MAX_CHARS:
        rep.error(
            "SKILL.md",
            f"compatibility が {len(compat)} 文字。上限は {COMPATIBILITY_MAX_CHARS} 文字",
        )


def check_links(skill_dir, md_files, rep):
    for f, text in md_files.items():
        rel = f.relative_to(skill_dir).as_posix()
        for path in sorted(extract_paths(text)):
            if not resolve(skill_dir, f, path):
                rep.error(rel, f"参照先が存在しない: {path}")


# 雛形一式のように、ディレクトリごとコピーして使うものを置く場所。ここでは「<dir>/」と
# 書かれたディレクトリの配下を参照済みとみなす。references/ などは1ファイルずつ読ませるので対象にしない。
BUNDLE_DIRS = ("assets", "templates")


def in_referenced_bundle(rel, all_text):
    parts = rel.split("/")
    if parts[0] not in BUNDLE_DIRS:
        return False
    return any("/".join(parts[:i]) + "/" in all_text for i in range(2, len(parts)))


def check_orphans(skill_dir, all_text, rep):
    for dir_name in ORPHAN_SCAN_DIRS:
        target = skill_dir / dir_name
        if not target.is_dir():
            continue
        for f in sorted(target.rglob("*")):
            if not f.is_file() or f.name.startswith("."):
                continue
            # 同名ファイルが別ディレクトリにある場合の取り違えを避けるため、
            # ファイル名ではなく skill ディレクトリからの相対パスで照合する。
            rel = f.relative_to(skill_dir).as_posix()
            if rel not in all_text and not in_referenced_bundle(rel, all_text):
                rep.warn(
                    rel,
                    "SKILL.md からも参照ファイルからも一度も参照されていない。"
                    "読むタイミングを SKILL.md に書くか、不要なら削除すること",
                )


def check_lengths(skill_dir, md_files, rep):
    n = len(md_files[skill_dir / "SKILL.md"].splitlines())
    if n > SKILL_MD_MAX_LINES:
        rep.warn(
            "SKILL.md",
            f"{n} 行。{SKILL_MD_MAX_LINES} 行を超えたので "
            "references/ への分割を検討すること",
        )

    for f, text in md_files.items():
        lines = text.splitlines()
        if f.name != "SKILL.md" and len(lines) > TOC_REQUIRED_LINES:
            # 冒頭 30 行に見出しリンクの並びがあれば目次とみなす
            head = "\n".join(lines[:30])
            if not re.search(r"^\s*[-*]\s*\[.+\]\(#", head, re.M):
                rep.warn(
                    f"references/{f.name}",
                    f"{len(lines)} 行あるが冒頭に目次がない",
                )


def check_scripts_documented(skill_dir, all_text, rep):
    script_dir = skill_dir / "scripts"
    if not script_dir.is_dir():
        return
    for f in sorted(script_dir.iterdir()):
        if not f.is_file() or f.name.startswith("_"):
            continue
        if f.name not in all_text:
            rep.warn(
                f"scripts/{f.name}",
                "SKILL.md にも参照ファイルにも使い方が書かれていない。"
                "呼び出し方と終了コードの意味を書くこと",
            )


def check_evals(skill_dir, rep):
    """evals/evals.json がある場合だけ、評価ケースとして回せる形かを見る。

    形式は skill-creator の evals.json と同じ。無いスキルには何も言わない
    （評価ケースは改修のときに作る運用で、全スキルに一斉には求めない）。
    """
    path = skill_dir / "evals" / "evals.json"
    if not path.is_file():
        return
    where = "evals/evals.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        rep.warn(where, f"JSON として読めない: {e}")
        return
    if not isinstance(data, dict) or not isinstance(data.get("evals"), list):
        rep.warn(where, "最上位が {\"skill_name\": ..., \"evals\": [...]} の形になっていない")
        return
    if data.get("skill_name") != skill_dir.name:
        rep.warn(where, f"skill_name が {data.get('skill_name')!r}。ディレクトリ名 {skill_dir.name!r} と一致させる")
    if not data["evals"]:
        rep.warn(where, "evals が空。ケースを 3〜5 件置く")
        return
    seen = set()
    for i, case in enumerate(data["evals"]):
        label = f"{where} evals[{i}]"
        if not isinstance(case, dict):
            rep.warn(label, "オブジェクトになっていない")
            continue
        cid = case.get("id")
        if cid is None:
            rep.warn(label, "id がない")
        elif cid in seen:
            rep.warn(label, f"id {cid} が重複している")
        seen.add(cid)
        prompt = case.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            rep.warn(label, "prompt が空か、ない")
        exp = case.get("expectations")
        if not isinstance(exp, list) or not any(isinstance(x, str) and x.strip() for x in exp):
            rep.warn(label, "expectations が空か、ない。判定できる合否基準を書く")
        for f in case.get("files") or []:
            if not (skill_dir / f).exists():
                rep.warn(label, f"files の参照先が存在しない: {f}")


def main(argv):
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) == 2 else 2

    skill_dir = Path(argv[1]).resolve()
    if not skill_dir.is_dir():
        print(f"ERROR  {skill_dir} はディレクトリではない")
        return 2

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        print(f"ERROR  {skill_dir.name}: SKILL.md が存在しない")
        return 1

    rep = Report()
    ref_dir = skill_dir / "references"
    paths = [skill_md] + (sorted(ref_dir.glob("*.md")) if ref_dir.is_dir() else [])
    md_files = {f: read_text(f, rep) for f in paths}
    all_text = "\n".join(md_files.values())

    print(f"検証対象: {skill_dir}")
    print()

    check_frontmatter(skill_dir, md_files[skill_md], rep)
    check_links(skill_dir, md_files, rep)
    check_orphans(skill_dir, all_text, rep)
    check_lengths(skill_dir, md_files, rep)
    check_scripts_documented(skill_dir, all_text, rep)
    check_evals(skill_dir, rep)

    return rep.dump()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
