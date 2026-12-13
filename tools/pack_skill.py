#!/usr/bin/env python3
"""スキルディレクトリを claude.ai（WEB版・デスクトップアプリ）・Microsoft 365 Copilot・
Gemini アプリ・ChatGPT へアップロードできる zip に固める。

zip の形は送り先で違う。
- claude.ai（--target claude-ai、既定）: zip のルート直下に `<skill-name>/`、その中に SKILL.md
- M365 Copilot（--target m365）: zip のルート直下に SKILL.md（外側のフォルダを入れない）
  出典: https://learn.microsoft.com/plugins/build-copilot-chat-skills
- Gemini アプリ（--target gemini）: zip のルート直下に SKILL.md。100 ファイル・合計 100MB まで、
  受け付けない拡張子がある。出典: https://support.google.com/gemini/answer/17094296
  同梱フォントの字の一覧（*.chars.txt、改行なしの1行に約7千字）が入っているとアップロード時の
  セキュリティスキャンが失敗し、.cjs・.mjs は形式で弾かれる（2026-12-06 実機で確認）。どちらも入れない。
- ChatGPT（--target chatgpt）: claude.ai と同じ形。zip 50MB・1ファイル 25MB・500 ファイルまで。
  出典: https://help.openai.com/en/articles/20001066 、https://developers.openai.com/api/docs/guides/tools-skills

claude.ai は zip のルート直下に `<skill-name>/` が来ることを要求する。
また description の上限が 200 文字と、Agent Skills 仕様（1024 文字）より厳しい。
本リポジトリの description は 200 文字以内の1本に統一してあるので、SKILL.md は
そのまま zip に入れる。

git 管理外の取り込みスキルなど、description が 200 文字を超えていて旧方式の
`metadata.web-description` を持つものに限り、zip 内の description をそれに差し替える。
実体（skills/ 配下）は一切書き換えない。

--all は skills/ と desktop-skills/ を両方見る。同じ名前のスキルが desktop-skills/ にあれば
そちら（デスクトップ用に書き換えた版）を使う。

--upload は desktop-skills/upload.json に並べたスキルを、リポジトリの upload/<載せ先>/<name>.zip に
固める（コミットして、そのままアップロードできるようにするための置き場）。zip の中の時刻は固定するので、
中身が変わらなければ zip も変わらない。

使い方:
    python tools/pack_skill.py --upload                     # upload/<載せ先>/*.zip（upload.json に書いた載せ先すべて）
    python tools/pack_skill.py --all
    python tools/pack_skill.py --all --target m365          # dist/m365/*.zip
    python tools/pack_skill.py skills/<name> [skills/<name> ...]
    python tools/pack_skill.py --all -o build

終了コード:
    0  成功
    1  検証エラー（description が 200 文字超過で web-description も無い など）
    2  引数の指定ミス

依存は標準ライブラリのみ。特定のディレクトリ配置を前提にしない。
"""

import argparse
import re
import sys
import zipfile
from pathlib import Path

# claude.ai 側の description 上限。仕様の 1024 文字ではなくこちらに合わせる。
WEB_DESCRIPTION_MAX_CHARS = 200

# M365 Copilot の制約（2026-11 時点の Microsoft Learn）。
# 本文 20,000 字は Copilot Chat では推奨、宣言型エージェントへの添付では必須なので ERROR にする。
# 階層3・350ファイル・拡張子はエージェント添付の制約。Chat 単体では数値の記載が無いが、同じ値に合わせる。
M365_BODY_MAX_CHARS = 20000
M365_MAX_DEPTH = 3
M365_MAX_FILES = 350
M365_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
M365_ALLOWED_SUFFIXES = {
    ".json", ".xml", ".yaml", ".yml", ".ini", ".config", ".utf8",
    ".docx", ".doc", ".docm", ".pdf", ".txt", ".rtf", ".md",
    ".ppt", ".pptx", ".ppsm", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv",
    ".html", ".htm", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".log",
    ".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".sh", ".bash",
}
# Gemini アプリの制約（2026-12 時点の Gemini Apps Help「Transfer skills from other platforms」）
GEMINI_MAX_FILES = 100
GEMINI_MAX_TOTAL_BYTES = 100 * 1024 * 1024
GEMINI_SKILL_MD_MAX_BYTES = 10 * 1024 * 1024
GEMINI_DESCRIPTION_MAX_CHARS = 1024
GEMINI_REJECTED_SUFFIXES = {
    ".cs", ".kt", ".kts", ".php", ".r", ".rb", ".scala", ".swift", ".ts", ".jsx", ".tsx", ".sql",
    ".doc", ".xls", ".ppt", ".raw", ".zip", ".tar", ".7z", ".rar", ".gz", ".tgz", ".skill",
}
# 入れるとセキュリティスキャンが失敗する同梱フォント（字の一覧）と、その本体の base64。
# Task モードには和文フォントがあるので、同梱フォントは要らない。
# .cjs・.mjs は「別のファイル形式で」と弾かれる（2026-12-06 実機。受け付けるスクリプトは .py・.sh・.js）。
# markdown-doc の render_mermaid.cjs がこれに当たり、外すと Python 版の描画経路に回る。
GEMINI_EXCLUDE_SUFFIXES = (".chars.txt", ".ttf.b64.txt", ".cjs", ".mjs")

# ChatGPT の制約（2026-12 時点の OpenAI API の Skills ガイド）
CHATGPT_MAX_FILES = 500
CHATGPT_MAX_FILE_BYTES = 25 * 1024 * 1024
CHATGPT_MAX_ZIP_BYTES = 50 * 1024 * 1024

TARGETS = ("claude-ai", "m365", "gemini", "chatgpt")
# zip のルート直下に SKILL.md を置く送り先。それ以外は <skill-name>/ の下に置く
ROOT_SKILL_MD_TARGETS = ("m365", "gemini")

# zip に含めない。実行環境の残骸であってスキルの一部ではない。
# "local" は git 管理外の資料置き場（cpp14-rule-reference の規約資料など、再配布不可のもの）。
# 手元に資料が置かれていても claude.ai 用 zip には入れない。
# "evals" は改修時の評価ケース（workflow-skill-architect のステップ7）。スキルを使う側には要らない。
# "feedback.md" はユーザーの指摘ログ。claude.ai ではスキルのフォルダに書き込めず、使う側にも要らない。
EXCLUDE_NAMES = {"__pycache__", ".DS_Store", ".git", "local", "evals", "feedback.md"}
EXCLUDE_SUFFIXES = {".pyc"}

TOP_KEY = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
NESTED_KEY = re.compile(r"^\s+([A-Za-z_][\w-]*):\s*(.*)$")


class SkillError(Exception):
    """パッケージを中止すべき不備。"""


def split_frontmatter(text):
    """SKILL.md を (frontmatter 行, 本文) に分ける。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillError("frontmatter が見つからない（1 行目が `---` でない）")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise SkillError("frontmatter の終端 `---` が見つからない")
    return lines[1:end], lines[end + 1:]


def split_blocks(fm_lines):
    """frontmatter をトップレベルキーごとのブロックに割る。

    戻り値は [(key, [そのキーに属する行...]), ...]。
    折り返された値やネストしたブロックは、そのキーの行に含めたまま持つ。
    """
    blocks = []
    for line in fm_lines:
        m = TOP_KEY.match(line)
        if m:
            blocks.append((m.group(1), [line]))
        elif blocks:
            blocks[-1][1].append(line)
        elif line.strip():
            raise SkillError(f"frontmatter の先頭が `key: value` 形式でない: {line!r}")
    return blocks


def extract_web_description(metadata_lines):
    """metadata ブロックから web-description の値を取り出す。

    戻り値は (値 or None, web-description 行を除いた metadata ブロック)。
    """
    value = None
    kept = []
    collecting = False
    for line in metadata_lines:
        m = NESTED_KEY.match(line)
        if m and m.group(1) == "web-description":
            value = m.group(2).strip()
            collecting = True
            continue
        if collecting:
            # 折り返された値の続き（次のキーでもなく、空行でもない行）
            if not m and line.strip():
                value += " " + line.strip()
                continue
            collecting = False
        kept.append(line)
    return value, kept


def build_web_skill_md(text):
    """zip に入れる SKILL.md の中身を組み立てる。"""
    fm_lines, body = split_frontmatter(text)
    blocks = split_blocks(fm_lines)
    keys = [k for k, _ in blocks]

    if "description" not in keys:
        raise SkillError("frontmatter に `description` がない")
    desc = dict(blocks)["description"][0].split(":", 1)[1].strip()
    if len(desc) <= WEB_DESCRIPTION_MAX_CHARS and "<" not in desc and ">" not in desc:
        return text
    if "metadata" not in keys:
        raise SkillError(
            f"description が {len(desc)} 文字で上限 {WEB_DESCRIPTION_MAX_CHARS} 文字を超え、"
            "`metadata.web-description` も無い。description を短くすること"
        )

    web_desc = None
    out_blocks = []
    for key, lines in blocks:
        if key == "metadata":
            web_desc, kept = extract_web_description(lines)
            # web-description しか無かった metadata は丸ごと落とす
            if any(NESTED_KEY.match(l) for l in kept):
                out_blocks.append((key, kept))
            continue
        out_blocks.append((key, lines))

    if web_desc is None:
        raise SkillError(
            f"description が {len(desc)} 文字で上限 {WEB_DESCRIPTION_MAX_CHARS} 文字を超え、"
            "`metadata.web-description` も無い。description を短くすること"
        )
    if len(web_desc) > WEB_DESCRIPTION_MAX_CHARS:
        raise SkillError(
            f"metadata.web-description が {len(web_desc)} 文字。"
            f"上限は {WEB_DESCRIPTION_MAX_CHARS} 文字"
        )
    if "<" in web_desc or ">" in web_desc:
        raise SkillError("metadata.web-description に山括弧（< >）を含めてはいけない")

    rebuilt = []
    for key, lines in out_blocks:
        if key == "description":
            rebuilt.append(f"description: {web_desc}")
        else:
            rebuilt.extend(lines)

    return "\n".join(["---"] + rebuilt + ["---"] + body) + "\n"


def collect_files(skill_dir):
    """zip に含めるファイルを列挙する。"""
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(skill_dir)
        if any(part in EXCLUDE_NAMES for part in rel.parts):
            continue
        if path.suffix in EXCLUDE_SUFFIXES:
            continue
        yield path, rel


def check_m365(name, skill_md_text, files):
    """M365 Copilot の制約を検査する。戻り値は WARN の文言のリスト。違反は SkillError。"""
    if not M365_NAME.match(name) or len(name) > 64:
        raise SkillError(f"name `{name}` が M365 の形式（1-64字の小文字英数とハイフン）に合わない")
    _, body = split_frontmatter(skill_md_text)
    body_chars = len("\n".join(body))
    if body_chars >= M365_BODY_MAX_CHARS:
        raise SkillError(
            f"SKILL.md の本文が {body_chars} 字。M365 は {M365_BODY_MAX_CHARS} 字未満。"
            "詳細を references/ へ移すこと"
        )
    if len(files) + 1 > M365_MAX_FILES:
        raise SkillError(f"ファイルが {len(files) + 1} 個。M365 の上限は {M365_MAX_FILES} 個")
    warnings = []
    for _, rel in files:
        if m365_arcname(rel) != rel.as_posix():
            continue  # LICENSE などは .txt を付けて入れる（m365_arcname）
        if len(rel.parts) - 1 > M365_MAX_DEPTH:
            raise SkillError(f"{rel.as_posix()} の階層が深い。M365 の上限は {M365_MAX_DEPTH}")
        if rel.suffix.lower() not in M365_ALLOWED_SUFFIXES:
            warnings.append(f"{rel.as_posix()} は M365 の対応拡張子にない（アップロードで弾かれうる）")
    return warnings


# 拡張子の無いライセンス表記。M365 は拡張子で受け付けを決めるので .txt を付けて入れる。
# 中身は変えない（MIT / Apache-2.0 の表示義務はファイル名に依らない）。
M365_RENAME_TO_TXT = {"LICENSE", "NOTICE", "COPYING"}


def m365_arcname(rel):
    """M365 用 zip の中でのパス。拡張子の無いライセンス表記にだけ .txt を付ける。"""
    if rel.name in M365_RENAME_TO_TXT and not rel.suffix:
        return rel.with_name(rel.name + ".txt").as_posix()
    return rel.as_posix()


def check_gemini(name, skill_md_text, files):
    """Gemini アプリの制約を検査する。戻り値は WARN の文言のリスト。違反は SkillError。"""
    if not M365_NAME.match(name) or len(name) > 64:
        raise SkillError(f"name `{name}` が Gemini の形式（1-64字の小文字英数とハイフン）に合わない")
    fm_lines, body = split_frontmatter(skill_md_text)
    desc = dict(split_blocks(fm_lines))["description"][0].split(":", 1)[1].strip()
    if len(desc) > GEMINI_DESCRIPTION_MAX_CHARS:
        raise SkillError(f"description が {len(desc)} 字。Gemini の上限は {GEMINI_DESCRIPTION_MAX_CHARS} 字")
    if not "\n".join(body).strip():
        raise SkillError("SKILL.md の本文が空。Gemini は本文の無いスキルを受け付けない")
    if len(skill_md_text.encode("utf-8")) >= GEMINI_SKILL_MD_MAX_BYTES:
        raise SkillError("SKILL.md が 10MB 以上。Gemini の上限は 10MB")
    if len(files) + 1 > GEMINI_MAX_FILES:
        raise SkillError(f"ファイルが {len(files) + 1} 個。Gemini の上限は {GEMINI_MAX_FILES} 個")
    total = len(skill_md_text.encode("utf-8")) + sum(p.stat().st_size for p, _ in files)
    if total > GEMINI_MAX_TOTAL_BYTES:
        raise SkillError(f"合計 {total} バイト。Gemini の上限は 100MB")
    for _, rel in files:
        if rel.suffix.lower() in GEMINI_REJECTED_SUFFIXES:
            raise SkillError(f"{rel.as_posix()} は Gemini が受け付けない拡張子")
    return []


def check_chatgpt(files):
    """ChatGPT の制約を検査する。zip の大きさは書き出した後に pack() で見る。"""
    if len(files) + 1 > CHATGPT_MAX_FILES:
        raise SkillError(f"ファイルが {len(files) + 1} 個。ChatGPT の上限は {CHATGPT_MAX_FILES} 個")
    for path, rel in files:
        if path.stat().st_size > CHATGPT_MAX_FILE_BYTES:
            raise SkillError(f"{rel.as_posix()} が 25MB を超える。ChatGPT の上限は 1 ファイル 25MB")
    return []


# zip の中の時刻を固定する。中身が同じなら zip のバイト列も同じになり、コミットの差分が出ない
FIXED_TIME = (2026, 1, 1, 0, 0, 0)


# 改行を LF にそろえて入れるテキスト。Windows の core.autocrlf=true で CRLF になった作業コピーから
# 作っても、LF の PC から作っても、同じ zip になるようにする
TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".json", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".html", ".htm",
    ".css", ".csv", ".tsv", ".xml", ".yaml", ".yml", ".ini", ".config", ".svg", ".drawio", "",
}


def _normalize(rel, data):
    """テキストなら CRLF を LF にする。バイナリ（画像・フォントなど）はそのまま返す。"""
    if rel.suffix.lower() in TEXT_SUFFIXES and b"\0" not in data:
        return data.replace(b"\r\n", b"\n")
    return data


def _write(zf, arcname, data):
    info = zipfile.ZipInfo(arcname, date_time=FIXED_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    # 作成元 OS の欄は既定で実行環境の OS（Windows 0・Linux 3）になり、中身が同じでも zip が変わる。
    # Windows で作った既存の zip に合わせて 0 に固定する
    info.create_system = 0
    zf.writestr(info, data)


def pack(skill_dir, out_dir, target="claude-ai"):
    """スキル1件を zip 化する。戻り値は (出力先パス, WARN のリスト)。"""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        raise SkillError("SKILL.md がない")

    name = skill_dir.name
    # description は両方とも 200 字以内に揃える（M365 の上限 1024 字にも収まる）
    web_md = build_web_skill_md(skill_md.read_text(encoding="utf-8"))
    files = [(p, r) for p, r in collect_files(skill_dir) if r.as_posix() != "SKILL.md"]
    if target == "gemini":
        files = [(p, r) for p, r in files if not r.name.endswith(GEMINI_EXCLUDE_SUFFIXES)]

    warnings = []
    if target == "m365":
        warnings = check_m365(name, web_md, files)
    elif target == "gemini":
        warnings = check_gemini(name, web_md, files)
    elif target == "chatgpt":
        warnings = check_chatgpt(files)
    # M365・Gemini は SKILL.md をルートに置く。claude.ai・ChatGPT はルート直下の <skill-name>/ を見る
    prefix = "" if target in ROOT_SKILL_MD_TARGETS else f"{name}/"

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{name}.zip"
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        _write(zf, f"{prefix}SKILL.md", web_md.encode("utf-8"))
        for path, rel in files:
            # 拡張子の無い LICENSE は M365 も Gemini も弾きうるので .txt を付ける
            arc = m365_arcname(rel) if target in ROOT_SKILL_MD_TARGETS else rel.as_posix()
            _write(zf, f"{prefix}{arc}", _normalize(rel, path.read_bytes()))
    if target == "chatgpt" and out_path.stat().st_size > CHATGPT_MAX_ZIP_BYTES:
        out_path.unlink()
        raise SkillError("zip が 50MB を超える。ChatGPT の上限は 50MB")
    return out_path, warnings


def find_repo_root():
    """--all 用に skills/ を持つディレクトリを探す。

    カレントからの相対でも、このスクリプトの位置からでも見つかるようにする。
    """
    for base in (Path.cwd(), Path(__file__).resolve().parent.parent):
        if (base / "skills").is_dir():
            return base
    return None


def collect_all(repo_root):
    """skills/ と desktop-skills/ のスキルを集める。同名は desktop-skills/ を優先する。"""
    chosen = {}
    for sub in ("skills", "desktop-skills"):
        root = repo_root / sub
        if not root.is_dir():
            continue
        for d in root.iterdir():
            if (d / "SKILL.md").is_file():
                chosen[d.name] = d
    return [chosen[k] for k in sorted(chosen)]


def upload():
    """desktop-skills/upload.json に並べたスキルを upload/<載せ先>/<name>.zip に固める。"""
    import json
    repo_root = find_repo_root()
    if repo_root is None:
        print("ERROR  skills/ ディレクトリが見つからない", file=sys.stderr)
        return 2
    try:
        plan = json.loads((repo_root / "desktop-skills" / "upload.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"ERROR  desktop-skills/upload.json を読めない: {e}", file=sys.stderr)
        return 2
    available = {d.name: d for d in collect_all(repo_root)}
    failed = 0
    for target in TARGETS:
        out_dir = repo_root / "upload" / target
        names = plan.get(target, [])
        # 一覧から外したスキルの zip を残さない
        if out_dir.is_dir():
            for old in out_dir.glob("*.zip"):
                if old.stem not in names:
                    old.unlink()
                    print(f"削除   {old.relative_to(repo_root)}（upload.json に無い）")
        for name in names:
            if name not in available:
                print(f"ERROR  {target}: {name} が skills/ にも desktop-skills/ にも無い")
                failed += 1
                continue
            try:
                out_path, warnings = pack(available[name], out_dir, target)
            except SkillError as e:
                print(f"ERROR  {target}: {name}: {e}")
                failed += 1
                continue
            src = available[name].relative_to(repo_root).as_posix()
            print(f"OK     {target}: {src} -> {out_path.relative_to(repo_root).as_posix()}")
            for w in warnings:
                print(f"WARN   {target}: {name}: {w}")
    print()
    if failed:
        print(f"失敗 {failed} 件。上の ERROR を解消すること。")
        return 1
    print("upload/m365/ の zip は M365 Copilot の Agents > More agents > Upload skill、"
          "upload/claude-ai/ の zip は claude.ai の Customize > Skills、"
          "upload/gemini/ の zip は Gemini アプリのスキル画面、"
          "upload/chatgpt/ の zip は ChatGPT デスクトップアプリの Skills から1本ずつ上げる。")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="スキルを claude.ai / M365 Copilot / Gemini / ChatGPT 用の zip に固める",
        epilog="終了コード: 0 成功 / 1 検証エラー / 2 引数エラー",
    )
    parser.add_argument("skill_dirs", nargs="*", type=Path, help="スキルディレクトリ")
    parser.add_argument("--all", action="store_true",
                        help="skills/ と desktop-skills/ 配下をすべて対象にする（同名は desktop-skills/ を優先）")
    parser.add_argument("--upload", action="store_true",
                        help="desktop-skills/upload.json のスキルを upload/<載せ先>/ に固める（両方の載せ先）")
    parser.add_argument("--target", choices=TARGETS, default="claude-ai",
                        help="送り先（既定: claude-ai）。zip の形が変わる")
    parser.add_argument("-o", "--out-dir", type=Path, default=None,
                        help="出力先（既定: claude-ai は dist、それ以外は dist/<target>）")
    args = parser.parse_args(argv)

    if args.upload:
        if args.all or args.skill_dirs:
            parser.error("--upload は --all・スキルディレクトリと同時に指定できない")
        return upload()
    if args.all and args.skill_dirs:
        parser.error("--all とスキルディレクトリは同時に指定できない")
    if not args.all and not args.skill_dirs:
        parser.error("スキルディレクトリか --all を指定すること")

    if args.out_dir is None:
        args.out_dir = Path("dist") if args.target == "claude-ai" else Path("dist") / args.target

    if args.all:
        repo_root = find_repo_root()
        if repo_root is None:
            print("ERROR  skills/ ディレクトリが見つからない", file=sys.stderr)
            return 2
        targets = collect_all(repo_root)
        if not targets:
            print("ERROR  skills/ 配下にスキルが1件もない", file=sys.stderr)
            return 2
    else:
        targets = args.skill_dirs

    failed = 0
    for skill_dir in targets:
        if not skill_dir.is_dir():
            print(f"ERROR  {skill_dir}: ディレクトリが存在しない")
            failed += 1
            continue
        try:
            out_path, warnings = pack(skill_dir, args.out_dir, args.target)
        except SkillError as e:
            print(f"ERROR  {skill_dir.name}: {e}")
            failed += 1
        else:
            print(f"OK     {skill_dir.name} -> {out_path}")
            for w in warnings:
                print(f"WARN   {skill_dir.name}: {w}")

    print()
    print(f"成功 {len(targets) - failed} 件 / 失敗 {failed} 件")
    if failed:
        print("不合格。上の ERROR を解消すること。")
        return 1
    if args.target in ("gemini", "chatgpt"):
        print(f"{args.out_dir} の zip を {args.target} のスキル画面からアップロードする。")
    elif args.target == "m365":
        print(f"{args.out_dir} の zip を M365 Copilot の Agents > More agents > Upload skill からアップロードする。")
    else:
        print(f"{args.out_dir} の zip を claude.ai の Customize > Skills からアップロードする。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
