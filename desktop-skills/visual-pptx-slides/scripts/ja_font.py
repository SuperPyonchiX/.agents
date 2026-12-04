#!/usr/bin/env python3
"""和文フォントを用意する（デスクトップ版だけにある。3つのスキルに同じファイルを置く）。

Microsoft 365 Copilot のサンドボックスには和文フォントが1つも無いことがある（2026-12-04 実機で、
draw.io 図の確認用 PNG から日本語が消えた）。その状態で画像化すると、文字が豆腐（□）になるか
何も描かれず、それでも機械検査は「崩れ 0 件」を返す。これを防ぐ。

やること:
  1. fc-list :lang=ja で和文フォントを探す。あればそれを使う（status = system）
  2. 無ければ、同梱の Noto Sans JP（JIS 第1・第2水準の字だけに絞った版。SIL OFL 1.1）を
     ~/.local/share/fonts/skill-ja-font/ に書き出して fc-cache し、もう一度探す（status = bundled）。
     そこに書けなければ一時フォルダに書き、FONTCONFIG_FILE をこのプロセスに設定する
     （このプロセスから起動する描画だけに効く）
  3. それでも見つからなければ status = none。画像の和文は読めないので、目視の検査をしてはいけない

同梱フォントは M365 の拡張子の制限（.ttf を受け付けない）のため base64 のテキスト
（assets/fonts/NotoSansJP-Regular-subset.ttf.b64.txt）で持つ。収録字は
assets/fonts/NotoSansJP-Regular-subset.chars.txt。同梱フォントで描くときに収録外の字があれば
missing に出す（その字は豆腐になる）。

使い方:
    python ja_font.py [--text "確かめる文字列"] [--text-file <file>] [--json <出力.json>]

  標準出力の1行目は「ja-font: system」「ja-font: bundled」「ja-font: none」のどれか。

終了コード:
    0  和文フォントがある（system か bundled）。収録外の字も無い
    1  和文フォントはあるが、同梱フォントの収録外の字がある（その字だけ豆腐になる）
    2  和文フォントが無い（fontconfig が無くて調べられないときも）。画像の和文は読めない

ほかのスクリプトからは ensure(text) を呼ぶ（fontconfig を使う描画器向け）。Pillow で直接描くときは
font_file() でフォントのファイルのパスを受け取る。依存は標準ライブラリのみ。
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "..", "assets", "fonts")
B64 = os.path.join(FONT_DIR, "NotoSansJP-Regular-subset.ttf.b64.txt")
CHARS = os.path.join(FONT_DIR, "NotoSansJP-Regular-subset.chars.txt")
TTF_NAME = "NotoSansJP-Regular-subset.ttf"
FAMILY = "Noto Sans JP"

_cache = {}


def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def japanese_fonts():
    """(ファミリー名, ファイル) の一覧。fc-list が無ければ None。"""
    if not shutil.which("fc-list"):
        return None
    out = _run(["fc-list", ":lang=ja", "family", "file"])
    if out is None:
        return None
    found = []
    for line in out.splitlines():
        path, _, fam = line.partition(":")
        fam = fam.split(",")[0].strip()
        if fam:
            found.append((fam, path.strip()))
    return sorted(set(found))


def _write_font(directory):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, TTF_NAME)
    if not os.path.exists(path):
        with open(B64, encoding="ascii") as f:
            data = base64.b64decode("".join(f.read().split()))
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    if shutil.which("fc-cache"):
        _run(["fc-cache", "-f", directory])
    return path


def _user_font_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "fonts", "skill-ja-font")


def _private_config(directory):
    """一時フォルダのフォントを足した fonts.conf を作り、このプロセスに設定する。"""
    conf = os.path.join(directory, "fonts.conf")
    with open(conf, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
                '<include ignore_missing="yes">/etc/fonts/fonts.conf</include>'
                f'<dir>{directory}</dir><cachedir>{os.path.join(directory, "cache")}</cachedir>'
                '</fontconfig>')
    os.environ["FONTCONFIG_FILE"] = conf
    return conf


def bundled_chars():
    try:
        with open(CHARS, encoding="utf-8") as f:
            return set(f.read().replace("\n", ""))
    except OSError:
        return set()


def ensure(text=None):
    """和文フォントを用意して結果を返す。

    返り値: {"status": "system"|"bundled"|"none", "family": str|None, "font_dir": str|None,
             "missing": [収録外の字], "detail": str}
    font_dir は同梱フォントを書き出した場所（fonts.conf を自前で作る描画に <dir> として足す）。
    """
    if "r" not in _cache:
        _cache["r"] = _ensure()
    r = dict(_cache["r"])
    r["missing"] = []
    if text and r["status"] == "bundled":
        have = bundled_chars()
        r["missing"] = sorted({c for c in text if ord(c) > 0x7E and not c.isspace() and c not in have})
    return r


def font_file():
    """和文を描ける TrueType/OpenType のファイルのパス（Pillow に直接渡す用）。無ければ None。

    fontconfig を通さない。同梱フォントを一時フォルダ（無理なら ~/.local/share/fonts）に書き出して返す。
    同梱フォントが無いときだけ、fc-match が返す和文フォントのファイルを返す。
    """
    if "file" in _cache:
        return _cache["file"]
    path = None
    if os.path.exists(B64):
        for directory in (os.path.join(tempfile.gettempdir(), "skill-ja-font"), _user_font_dir()):
            try:
                os.makedirs(directory, exist_ok=True)
                cand = os.path.join(directory, TTF_NAME)
                if not os.path.exists(cand):
                    with open(B64, encoding="ascii") as f:
                        data = base64.b64decode("".join(f.read().split()))
                    with open(cand + ".part", "wb") as f:
                        f.write(data)
                    os.replace(cand + ".part", cand)
                path = cand
                break
            except OSError:
                continue
    if path is None and shutil.which("fc-match"):
        out = _run(["fc-match", "-f", "%{file}", ":lang=ja"])
        if out and os.path.exists(out.strip()) and (japanese_fonts() or []):
            path = out.strip()
    _cache["file"] = path
    return path


def _ensure():
    fonts = japanese_fonts()
    if fonts is None:
        return {"status": "none", "family": None, "font_dir": None,
                "detail": "fontconfig（fc-list）が無く、和文フォントを調べられない。画像の和文は読めないものとして扱う"}
    if fonts:
        return {"status": "system", "family": fonts[0][0], "font_dir": None,
                "detail": "和文フォントが入っている: " + ", ".join(sorted({f for f, _ in fonts})[:6])}
    if not os.path.exists(B64):
        return {"status": "none", "family": None, "font_dir": None,
                "detail": f"和文フォントが無く、同梱フォントも見つからない（{B64}）"}
    tried = []
    for directory in (_user_font_dir(), os.path.join(os.path.expanduser("~"), ".fonts")):
        try:
            _write_font(directory)
        except OSError as e:
            tried.append(f"{directory}: {e}")
            continue
        if any(f == FAMILY for f, _ in (japanese_fonts() or [])):
            return {"status": "bundled", "family": FAMILY, "font_dir": directory,
                    "detail": f"和文フォントが無かったので、同梱の {FAMILY}（JIS 第1・第2水準）を {directory} に入れた"}
        tried.append(f"{directory}: 書いたが fontconfig が読まない")
    try:
        directory = tempfile.mkdtemp(prefix="skill-ja-font-")
        _write_font(directory)
        _private_config(directory)
        if any(f == FAMILY for f, _ in (japanese_fonts() or [])):
            return {"status": "bundled", "family": FAMILY, "font_dir": directory,
                    "detail": f"同梱の {FAMILY} を {directory} に置いた（このプロセスから起動する描画だけに効く）"}
        tried.append(f"{directory}: 書いたが fontconfig が読まない")
    except OSError as e:
        tried.append(f"一時フォルダ: {e}")
    return {"status": "none", "family": None, "font_dir": None,
            "detail": "和文フォントが無く、同梱フォントも使えなかった（" + " / ".join(tried) + "）"}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="和文フォントを用意する")
    ap.add_argument("--text", default="", help="描く予定の文字列（同梱フォントの収録外の字を調べる）")
    ap.add_argument("--text-file", help="描く予定の文字列を含むファイル")
    ap.add_argument("--json", help="結果を JSON で書き出す先")
    a = ap.parse_args(argv)
    text = a.text
    if a.text_file:
        with open(a.text_file, encoding="utf-8", errors="replace") as f:
            text += f.read()
    r = ensure(text)
    print(f"ja-font: {r['status']}")
    print(r["detail"])
    if r["missing"]:
        print("WARN  同梱フォントに無い字（豆腐になる）: " + "".join(r["missing"][:40])
              + (" ほか" if len(r["missing"]) > 40 else ""))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    if r["status"] == "none":
        return 2
    return 1 if r["missing"] else 0


if __name__ == "__main__":
    sys.exit(main())
