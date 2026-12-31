#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Word / Excel / PowerPoint ファイルを PDF に変換する（見た目の確認用）。

    python to_pdf.py <input> [--outdir DIR] [--engine auto|soffice|office]

変換エンジン:
    soffice  LibreOffice のヘッドレス変換。OS を問わない
    office   Windows の MS Office を PowerShell 経由の COM で操作する（Word / Excel / PowerPoint）
    auto     soffice が見つかればそれ、無ければ Windows なら office（既定）

対応する拡張子: .docx .docm .doc .dotx .xlsx .xlsm .xltx .xls .pptx .pptm .ppt .potx .odt .ods .odp .rtf
出力: <outdir>/<入力の拡張子なしの名前>.pdf。outdir の既定は入力と同じフォルダ。
成功時は出力パスを1行だけ標準出力に出す。

終了コード:
    0  変換した
    1  変換に失敗した（エンジンのエラーを標準エラーに出す）、パスワードか権限で保護されている、または出力先に書けない。
       出力先にあった同名の PDF は、失敗したときは触らない
    2  引数の指定ミス、または入力が存在しない
    3  使える変換エンジンが無い（描画確認は手動に回す）。Windows で Office が入っていない場合を含む

依存は標準ライブラリのみ。
"""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORD_EXT = {".docx", ".docm", ".doc", ".dotx", ".odt", ".rtf"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xltx", ".xls", ".ods"}
PPT_EXT = {".pptx", ".pptm", ".ppt", ".potx", ".odp"}

# 入出力パスは環境変数で渡す。PowerShell の引用符処理にパスを通さないため
PS_WORD = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # 出力をコンソールのコードページに依らず UTF-8 にする
$app = New-Object -ComObject Word.Application
try {
  $app.AutomationSecurity = 3  # マクロを実行しない
  $app.Visible = $false
  $app.DisplayAlerts = 0
  $doc = $app.Documents.Open($env:TOPDF_IN, $false, $true)
  try { $doc.ExportAsFixedFormat($env:TOPDF_OUT, 17) } finally { $doc.Close($false) }
} finally { $app.Quit() }
"""

PS_EXCEL = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # 出力をコンソールのコードページに依らず UTF-8 にする
$app = New-Object -ComObject Excel.Application
try {
  $app.AutomationSecurity = 3  # マクロを実行しない
  $app.Visible = $false
  $app.DisplayAlerts = $false
  $book = $app.Workbooks.Open($env:TOPDF_IN, 0, $true)
  try { $book.ExportAsFixedFormat(0, $env:TOPDF_OUT) } finally { $book.Close($false) }
} finally { $app.Quit() }
"""

PS_PPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # 出力をコンソールのコードページに依らず UTF-8 にする
$owned = -not (Get-Process POWERPNT -ErrorAction SilentlyContinue)
$app = New-Object -ComObject PowerPoint.Application
$src = $env:TOPDF_IN; $copy = $null
try {
  $app.AutomationSecurity = 3  # マクロを実行しない
  if (-not $owned) {
    # 起動中の PowerPoint で同じファイルを開くと、ユーザーが開いている窓が返り、最後の Close で未保存の編集ごと閉じる。写しを開く
    $src = $copy = Join-Path ([IO.Path]::GetTempPath()) ('topdf-' + [guid]::NewGuid() + [IO.Path]::GetExtension($src))
    Copy-Item -LiteralPath $env:TOPDF_IN -Destination $copy
  }
  # ReadOnly=true, Untitled=false, WithWindow=false
  $pres = $app.Presentations.Open($src, -1, 0, 0)
  try { $pres.SaveAs($env:TOPDF_OUT, 32) } finally { $pres.Close() }
} finally {
  if ($copy -and (Test-Path -LiteralPath $copy)) { Remove-Item -LiteralPath $copy -Force -ErrorAction SilentlyContinue }
  # PowerPoint は1つしか起動しない。ユーザーが開いている PowerPoint に相乗りしたときは終了させない
  if ($owned -and $app.Presentations.Count -eq 0) { $app.Quit() }
}
"""


def find_soffice():
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def office_available():
    return platform.system() == "Windows" and shutil.which("powershell") is not None


def convert_soffice(soffice, src, outdir):
    # 起動中の LibreOffice とプロファイルを奪い合わないよう、使い捨てのプロファイルを使う
    with tempfile.TemporaryDirectory() as profile:
        cmd = [
            soffice,
            "-env:UserInstallation=" + Path(profile).as_uri(),
            "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(src),
        ]
        r = run(cmd)
    out = outdir / (src.stem + ".pdf")
    if r is None or r.returncode != 0 or not out.is_file():
        if r is not None:
            sys.stderr.write(r.stdout + r.stderr)
        return None
    return out


def convert_office(src, outdir):
    ext = src.suffix.lower()
    if ext in WORD_EXT:
        script = PS_WORD
    elif ext in EXCEL_EXT:
        script = PS_EXCEL
    else:
        script = PS_PPT
    out = outdir / (src.stem + ".pdf")
    env = dict(os.environ, TOPDF_IN=str(src), TOPDF_OUT=str(out))
    r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, encoding="utf-8")
    if r is None:
        return None
    if r.returncode != 0 or not out.is_file():
        sys.stderr.write(r.stdout + r.stderr)
        # 80040154 = REGDB_E_CLASSNOTREG。PowerShell はあっても Office が入っていない
        if "80040154" in r.stdout + r.stderr:
            return NO_ENGINE
        return None
    return out


NO_ENGINE = object()


def run(cmd, env=None, encoding=None):
    # 読めないバイトで読み取りスレッドが落ちないよう置き換える。PowerShell はコンソールのコードページ
    # （日本語 Windows なら cp932、chcp 65001 なら UTF-8）で出すので、スクリプト側で UTF-8 に固定して渡す
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding=encoding, errors="replace",
                              env=env, timeout=300)
    except subprocess.TimeoutExpired:
        sys.stderr.write("変換が300秒で終わらなかった（ダイアログで止まっている可能性がある）\n")
        return None


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Office ファイルを PDF に変換する")
    ap.add_argument("input")
    ap.add_argument("--outdir")
    ap.add_argument("--engine", choices=["auto", "soffice", "office"], default="auto")
    args = ap.parse_args()

    src = Path(args.input).resolve()
    if not src.is_file():
        print("入力が存在しない: %s" % src, file=sys.stderr)
        return 2
    if src.suffix.lower() not in WORD_EXT | EXCEL_EXT | PPT_EXT:
        print("対応していない拡張子: %s" % src.suffix, file=sys.stderr)
        return 2
    with open(src, "rb") as f:
        head = f.read(8)
    if head == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" and src.suffix.lower() not in {".doc", ".xls", ".ppt"}:
        # 開くパスワードや権限（IRM）で保護された Office ファイルは zip ではなく複合ファイル。開くとダイアログで止まる
        print("パスワードか権限で保護されていて開けない: %s" % src, file=sys.stderr)
        return 1
    outdir = Path(args.outdir).resolve() if args.outdir else src.parent
    outdir.mkdir(parents=True, exist_ok=True)

    soffice = find_soffice() if args.engine in ("auto", "soffice") else None
    if not soffice and not (args.engine in ("auto", "office") and office_available()):
        print("変換エンジンが無い（LibreOffice も Windows の MS Office も使えない）。描画確認は手動で行う",
              file=sys.stderr)
        return 3

    # 一時フォルダに出してから移す。出力先に前回の PDF が残っていると、変換に失敗しても
    # それを成功と取り違え、直す前の見た目を確かめることになるため
    final = outdir / (src.stem + ".pdf")
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        out = convert_soffice(soffice, src, work) if soffice else convert_office(src, work)
        if out is NO_ENGINE:
            print("Office が入っていない（COM クラス未登録）。描画確認は手動で行う", file=sys.stderr)
            return 3
        if out is None:
            print("変換に失敗した: %s" % src, file=sys.stderr)
            return 1
        # 出力先と同じフォルダへ写してから置き換える。写す途中で失敗しても前の PDF を壊さない
        part = final.with_name(final.name + ".part")
        try:
            shutil.copyfile(out, part)
            os.replace(part, final)
        except OSError as e:
            if part.exists():
                part.unlink()
            print("出力先に書けない（PDF をビューアで開いていないか）: %s (%s)" % (final, e), file=sys.stderr)
            return 1
    print(final)
    return 0


if __name__ == "__main__":
    sys.exit(main())
