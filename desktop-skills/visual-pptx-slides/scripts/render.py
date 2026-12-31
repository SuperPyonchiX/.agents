"""render.py — .pptx をスライドごとの PNG にする（目視チェック用）。

使い方:
    python render.py out/deck.pptx --out render/ [--dpi 80] [--sheet]

出力:
    render/slide-01.png ...   スライドごとの画像
    render/sheet.png          --sheet 指定時、全スライドの一覧（縮小）
    render/render.json        使った方式・解像度・入力 pptx の sha256・画像の一覧
                              （納品前に out/deck.pptx の sha256 と一致することを確かめる）
    標準出力の 1 行目          「method: powerpoint」か「method: libreoffice」

開始時に render/ の slide-*.png・sheet.png・render.json を消す。失敗したときに古い画像が残って
見間違えることはない。

終了コード:
    0 = 成功
    3 = 画像はできたが、文字の入った図形の半分以上で文字が描かれていない（NO_TEXT。画素で判定）。
        画像で文字を目視しない。render.json の text_check に図形の数と描かれていない文字列がある
    1 = 入力の pptx が無い、または変換手段はあったがすべて失敗した（stderr に方式ごとの理由）
    2 = 変換手段が無い、または必要なパッケージが無い（--sheet 指定時の Pillow を含む）。
        見た目は未確認のまま。納品時に「見た目未確認」と明記する。引数の誤りも argparse が 2 で止める

変換手段（Windows は 1 → 2、それ以外は 2 だけ。失敗したら次を試す）:
    1. PowerPoint（COM）で PNG を書き出す。納品先と同じアプリで描く。
       自分で起動した PowerPoint だけを終了する（ユーザーが開いている PowerPoint は閉じない）。
    2. LibreOffice (soffice) で PDF → pdftoppm か PyMuPDF で PNG。
       Linux では theme のフォント（BIZ UDPGothic）が無い環境が多いので、fontconfig の別名で
       Noto Sans CJK JP / IPAexGothic に置き換えて描く（render.json の font_substitution に記録）。
どちらの方式でも、theme のフォントが無い PC では代替フォントで描かれる。フォントの有無は調べないので、
render.json の font_substitution が "unknown" のときは「代替の有無は未確認」と扱う。
Linux で和文フォントが1つも無ければ、ja_font.py が同梱の Noto Sans JP を入れてから描く
（font_substitution に "+bundled-noto-sans-jp"）。それもできなければ "no-ja-font" と WARN を出す。
"""
import argparse
import glob
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ja_font  # noqa: E402  和文フォントが無ければ同梱の Noto Sans JP を入れる

SW_IN, SH_IN = 13.333, 7.5
FONT_ALIASES = {
    "BIZ UDPGothic": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "IPAPGothic"],
    "BIZ UDPゴシック": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic", "IPAPGothic"],
    "Meiryo UI": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic"],
    "メイリオ": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic"],
    "Yu Gothic UI": ["Noto Sans CJK JP", "Noto Sans JP", "IPAexGothic"],
}


class Unavailable(Exception):
    """この方式は使えない（実行ファイルや依存が無い）。"""


class Failed(Exception):
    """この方式は使えたが変換に失敗した。"""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd, timeout, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        raise Failed(f"{os.path.basename(cmd[0])} が {timeout} 秒で終わらなかった")
    except OSError as e:
        raise Failed(f"{os.path.basename(cmd[0])} を起動できない: {e}")


def _fontconfig(tmp, font_dir=None):
    alias = "".join(
        f"<alias binding=\"same\"><family>{k}</family><prefer>"
        + "".join(f"<family>{f}</family>" for f in v)
        + "</prefer></alias>"
        for k, v in FONT_ALIASES.items())
    path = os.path.join(tmp, "fonts.conf")
    with open(path, "w", encoding="utf-8") as f:
        f.write("<?xml version=\"1.0\"?><!DOCTYPE fontconfig SYSTEM \"fonts.dtd\"><fontconfig>"
                "<include ignore_missing=\"yes\">/etc/fonts/fonts.conf</include>"
                + (f"<dir>{font_dir}</dir>" if font_dir else "")
                + f"{alias}</fontconfig>")
    return path


def via_libreoffice(pptx, tmp, dpi):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise Unavailable("soffice が見つからない")
    has_pdftoppm = bool(shutil.which("pdftoppm"))
    if not has_pdftoppm:
        try:
            import fitz  # noqa: F401  PyMuPDF
        except ImportError:
            raise Unavailable("PDF を PNG にする pdftoppm も PyMuPDF（pip install pymupdf）も無い")
    env = dict(os.environ)
    subst = "unknown"
    if sys.platform.startswith("linux"):
        font = ja_font.ensure()
        env["FONTCONFIG_FILE"] = _fontconfig(tmp, font.get("font_dir"))
        subst = "linux-fontconfig-alias"
        if font["status"] == "bundled":
            subst += "+bundled-noto-sans-jp"
        elif font["status"] == "none":
            subst = "no-ja-font"
            print("WARN: 和文フォントが無く、画像の和文は豆腐（□）か空白になる。文字は目視しない: "
                  + font["detail"], file=sys.stderr)
    profile = pathlib.Path(tmp, "profile").resolve().as_uri()
    r = _run([soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf",
              "--outdir", tmp, pptx], 240, env=env)
    pdf = os.path.join(tmp, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    if r.returncode != 0 or not os.path.exists(pdf):
        raise Failed(f"soffice の PDF 変換に失敗: {r.stdout.strip()} {r.stderr.strip()}")
    if has_pdftoppm:
        r = _run(["pdftoppm", "-png", "-r", str(dpi), pdf, os.path.join(tmp, "p")], 240)
        if r.returncode != 0:
            raise Failed(f"pdftoppm が失敗: {r.stderr.strip()}")
        pages = sorted(glob.glob(os.path.join(tmp, "p-*.png")))
    else:
        import fitz
        pages = []
        with fitz.open(pdf) as doc:
            for i, page in enumerate(doc, 1):
                p = os.path.join(tmp, f"p-{i:03d}.png")
                page.get_pixmap(dpi=dpi).save(p)
                pages.append(p)
    if not pages:
        raise Failed("PNG が 1 枚もできなかった")
    return pages, subst


_PS = r"""
$ErrorActionPreference = 'Stop'
$src = $env:RENDER_SRC; $dst = $env:RENDER_DST
$w = [int]$env:RENDER_W; $h = [int]$env:RENDER_H
$owned = -not (Get-Process POWERPNT -ErrorAction SilentlyContinue)
$app = New-Object -ComObject PowerPoint.Application
$p = $null
try {
    $p = $app.Presentations.Open($src, $true, $false, $false)
    $i = 0
    foreach ($s in $p.Slides) {
        $i++
        $s.Export((Join-Path $dst ('p-{0:D3}.png' -f $i)), 'PNG', $w, $h)
    }
} finally {
    if ($p -ne $null) { $p.Close() }
    if ($owned -and $app.Presentations.Count -eq 0) { $app.Quit() }
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
"""


def via_powerpoint(pptx, tmp, dpi):
    if os.name != "nt":
        raise Unavailable("Windows ではない")
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        raise Unavailable("powershell が見つからない")
    src = os.path.join(tmp, "render_src.pptx")      # 写しを開く。同じファイルを開くと、ユーザーが開いている窓が返り、最後の Close で閉じてしまう
    shutil.copyfile(pptx, src)
    env = dict(os.environ, RENDER_SRC=src, RENDER_DST=tmp,
               RENDER_W=str(round(SW_IN * dpi)), RENDER_H=str(round(SH_IN * dpi)))
    r = _run([ps, "-NoProfile", "-NonInteractive", "-Command", _PS], 300, env=env)
    pages = sorted(glob.glob(os.path.join(tmp, "p-*.png")))
    if r.returncode != 0 or not pages:
        msg = (r.stderr or r.stdout).strip()
        if "80040154" in msg or "ComObject" in msg and "PowerPoint.Application" in msg:
            raise Unavailable(f"PowerPoint が入っていない: {msg[:200]}")
        raise Failed(f"PowerPoint での書き出しに失敗: {msg[:400]}")
    return pages, "unknown"


def contact_sheet(paths, out, cols=4, width=480):
    from PIL import Image
    ims = [Image.open(p) for p in paths]
    h = int(width * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (width + 10) + 10, rows * (h + 10) + 10), "#808080")
    for i, im in enumerate(ims):
        im = im.convert("RGB").resize((width, h))
        sheet.paste(im, (10 + (i % cols) * (width + 10), 10 + (i // cols) * (h + 10)))
    path = os.path.join(out, "sheet.png")
    sheet.save(path)
    return path


def _clean(out):
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(glob.escape(out), "slide-*.png")) + [os.path.join(out, "sheet.png"),
                                                              os.path.join(out, "render.json")]:
        if os.path.exists(old):
            os.remove(old)


INK_DIFF = 90          # 背景との色の差がこれを超える画素を文字のインクとみなす
INK_MIN_RATIO = 0.004  # 文字枠（縁を除いた内側）の中のインクの割合がこれ未満なら「文字が描かれていない」


def text_ink(pptx, pngs):
    """スライドの文字入りの図形ごとに、PNG の文字枠の中のインクの割合を数える。

    和文フォントが無い環境では、変換器によって文字が1つも描かれないことがある（M365 Copilot で
    draw.io の確認画像が実際にそうなった）。フォントの有無の自己申告ではなく、描けた結果を画素で見る。
    豆腐（□）はインクがあるので通る。豆腐は目視で見つける。
    返り値: {"checked": 図形の数, "blank": [(スライド番号, 文字列), ...]}。調べられなければ None
    """
    try:
        from PIL import Image
        from pptx import Presentation
    except ImportError:
        return None
    prs = Presentation(pptx)
    sw, sh = prs.slide_width, prs.slide_height
    checked, blank = 0, []
    for no, (slide, png) in enumerate(zip(prs.slides, pngs), 1):
        with Image.open(png) as im:
            im = im.convert("RGB")
            W, H = im.size
            for shp in slide.shapes:
                if not getattr(shp, "has_text_frame", False) or not shp.text_frame.text.strip():
                    continue
                if shp.left is None or shp.width is None:
                    continue
                x0, y0 = shp.left / sw * W, shp.top / sh * H
                w, h = shp.width / sw * W, shp.height / sh * H
                box = (int(x0 + w * 0.04) + 1, int(y0 + h * 0.04) + 1, int(x0 + w * 0.96) - 1, int(y0 + h * 0.96) - 1)
                if box[2] - box[0] < 3 or box[3] - box[1] < 3:
                    continue
                crop = im.crop(box)
                counts = {}
                b = crop.tobytes()
                for i in range(0, len(b), 3):
                    px = b[i:i + 3]
                    counts[px] = counts.get(px, 0) + 1
                bg = max(counts, key=counts.get)
                total = sum(counts.values())
                ink = sum(n for px, n in counts.items() if max(abs(px[i] - bg[i]) for i in range(3)) > INK_DIFF)
                checked += 1
                if ink / total < INK_MIN_RATIO:
                    blank.append((no, shp.text_frame.text.strip().replace("\n", " ")[:20]))
    return {"checked": checked, "blank": blank}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pptx")
    ap.add_argument("--out", default="render")
    ap.add_argument("--dpi", type=int, default=80)
    ap.add_argument("--sheet", action="store_true", help="全スライドの一覧画像も作る")
    a = ap.parse_args()
    if not os.path.exists(a.pptx):
        print(f"ファイルが無い: {a.pptx}", file=sys.stderr)
        return 1
    _clean(a.out)
    if a.sheet:
        try:
            import PIL  # noqa: F401
        except ImportError:
            print("--sheet には Pillow が要る。`pip install pillow` で導入してから再実行する。",
                  file=sys.stderr)
            return 2
    methods = ([("powerpoint", via_powerpoint)] if os.name == "nt" else []) + \
        [("libreoffice", via_libreoffice)]
    reasons, failed = [], False
    for name, fn in methods:
        with tempfile.TemporaryDirectory(prefix="render_") as tmp:
            try:
                pages, subst = fn(a.pptx, tmp, a.dpi)
            except Unavailable as e:
                reasons.append(f"{name}: 使えない（{e}）")
                continue
            except Failed as e:
                reasons.append(f"{name}: 失敗（{e}）")
                failed = True
                continue
            dst = []
            for i, p in enumerate(pages, 1):
                d = os.path.join(a.out, f"slide-{i:02d}.png")
                shutil.copy(p, d)
                dst.append(d)
        print(f"method: {name}")
        for r in reasons:
            print(f"  （先に試した方式）{r}", file=sys.stderr)
        for p in dst:
            print(p)
        sheet = contact_sheet(dst, a.out) if a.sheet else None
        if sheet:
            print(sheet)
        ink = text_ink(a.pptx, dst)
        code = 0
        if ink is None:
            print("WARN: TEXT_UNCHECKED python-pptx か Pillow が無く、画像に文字が描けたかを確かめていない",
                  file=sys.stderr)
        elif ink["blank"] and len(ink["blank"]) * 2 >= ink["checked"]:
            print(f"ERROR: NO_TEXT 文字の入った図形 {ink['checked']} 個のうち {len(ink['blank'])} 個で、画像に文字が"
                  "描かれていない（和文フォントが無いなど）。画像で文字を目視しない。例: "
                  + ", ".join(f"s{n}「{t}」" for n, t in ink["blank"][:5]), file=sys.stderr)
            code = 3
        elif ink["blank"]:
            print("WARN: TEXT_FAINT 画像で文字が見当たらない図形がある（色が薄い・文字が小さいだけのことも多い）。"
                  "その図形を画像で確かめる: " + ", ".join(f"s{n}「{t}」" for n, t in ink["blank"][:8]), file=sys.stderr)
        with open(os.path.join(a.out, "render.json"), "w", encoding="utf-8") as f:
            json.dump({"status": "ok" if code == 0 else "no_text", "method": name, "dpi": a.dpi,
                       "font_substitution": subst, "pptx": os.path.abspath(a.pptx),
                       "sha256": sha256(a.pptx), "slides": dst, "sheet": sheet,
                       "text_check": ink}, f, ensure_ascii=False, indent=2)
        return code
    for r in reasons:
        print(r, file=sys.stderr)
    if failed:
        return 1
    print("変換手段が無い（PowerPoint も LibreOffice も使えない）。見た目は未確認のまま進め、"
          "納品時に明記すること。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
