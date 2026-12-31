#!/usr/bin/env python3
"""書き出した SVG を、Edge か Chrome のヘッドレス撮影で PNG にする。

draw.io の PNG 書き出しは、数千 px を超える図を倍率を上げて書き出すと描画が途中で打ち切られ、
下側・右端が欠けることがある。SVG は欠けずに出るので、それをブラウザで撮り直す。
D3 で画像が荒い・欠けるときだけ使う（図そのものは直さない）。

使い方:
  python raster_svg.py <file-N.svg> [<file-M.svg> ...] [--scale 2] [--browser <msedge.exe か chrome.exe>]

  --scale    倍率（既定 2）。長い辺 × 倍率が 16000px を超えるときは、超えない倍率
             （1.0 以上、0.1 刻みで切り捨て）に下げて WARN を出す
  --browser  使うブラウザの実行ファイル。省略すると、既定のインストール先
             （Windows は Edge 2か所と Chrome、macOS は Chrome、Linux は google-chrome・chromium・chromium-browser）、
             次に PATH の msedge・chrome の順で探す

出力は SVG と同じ場所・同じ名前の .png（あれば上書き）。成功した図は「OK パス 幅x高さ（倍率）」と出す。

撮り方:
  - SVG の svg 要素の width・height（px）を読む。読めなければその図は ERROR
  - SVG を余白 0・白背景の HTML に埋め込んで一時フォルダに置き、ヘッドレスのブラウザ
    （--headless=new --disable-gpu --hide-scrollbars、一時のユーザーデータフォルダ、
    --force-device-scale-factor=倍率、--screenshot=出力先）で撮る
  - ヘッドレスの Edge は描く範囲がウィンドウより狭く、下端が白く残ることがある。Pillow があるときは
    ウィンドウの高さを 400px 余分に取って撮り、あとで SVG の大きさ × 倍率に切り出す。Pillow が無ければ余分は足さない
  - ブラウザは画像を書き終えても終了しないことがあり、起動したプロセスがすぐ終わって別のプロセスが
    数秒後に画像を書くこともある。そこで1秒ごとに出力を見て、HTML より新しい画像の大きさが2秒変わらなければ
    書き終えたとみなし、プロセスを止める。60秒で書き終わらなければ止めて WARN を出し、1回だけやり直す。
    2回とも駄目ならその図は ERROR
  - Pillow があれば、切り出した後の高さが足りなければ ERROR。下から上へ走査して描画のある最下端が
    画像の高さの 90% 未満なら「下側が描かれていない可能性」の WARN を出す

終了コード: 0 = 書き出した / 1 = 書き出せない図がある / 2 = 引数の誤り・ブラウザが無い
依存: 標準ライブラリのみ。Pillow があれば切り出しと下側の検査をする（無くても動く）
"""
import argparse
import math
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

try:
    from PIL import Image
except ImportError:  # Pillow は任意
    Image = None

MAX_SIDE = 16000     # 長い辺 × 倍率の上限（px）
EXTRA_H = 400        # Pillow があるとき、ウィンドウの高さに足す余分（CSS px）
STABLE_SEC = 2       # 画像の大きさがこの秒数変わらなければ書き終えたとみなす
TIMEOUT_SEC = 60     # 1回の撮影の待ち時間の上限
BOTTOM_RATIO = 0.9   # 描画のある最下端がこの割合未満なら WARN

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def find_browser(given):
    if given:
        return given if os.path.isfile(given) else shutil.which(given)
    cands = []
    system = platform.system()
    if system == "Windows":
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        local = os.environ.get("LOCALAPPDATA", "")
        cands += [os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                  os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
                  os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                  os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe")]
        if local:
            cands.append(os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"))
    elif system == "Darwin":
        cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    else:
        cands += [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    for n in ("msedge", "chrome"):
        found = shutil.which(n)
        if found:
            return found
    return None


def svg_size(path):
    """svg 要素の width・height（px）。読めなければ None"""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return None
    vals = []
    for key in ("width", "height"):
        m = re.fullmatch(r"\s*([0-9.]+)\s*(px)?\s*", root.get(key) or "")
        if not m:
            return None
        vals.append(float(m.group(1)))
    return tuple(vals) if all(v > 0 for v in vals) else None


def fit_scale(w, h, scale):
    """長い辺 × 倍率が MAX_SIDE を超えるなら、超えない倍率（1.0 以上、0.1 刻みで切り捨て）を返す"""
    long_side = max(w, h)
    if long_side * scale <= MAX_SIDE:
        return scale
    return max(1.0, math.floor(MAX_SIDE / long_side * 10) / 10)


def stop(proc):
    if proc.poll() is not None:
        return
    try:
        if platform.system() == "Windows":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def shoot_once(browser, html, out, win_w, win_h, scale, profile):
    """1回撮る。書き終えたら True、時間切れなら False"""
    if os.path.exists(out):
        os.remove(out)
    args = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            f"--user-data-dir={profile}", f"--force-device-scale-factor={scale}",
            f"--window-size={win_w},{win_h}", f"--screenshot={out}",
            "--no-first-run", "--no-default-browser-check"]
    if platform.system() == "Linux" and hasattr(os, "geteuid") and os.geteuid() == 0:
        args.append("--no-sandbox")
    args.append("file:///" + html.replace("\\", "/").lstrip("/"))
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform.system() != "Windows":
        kw["start_new_session"] = True
    proc = subprocess.Popen(args, **kw)
    html_mtime = os.path.getmtime(html)
    last, same = None, 0
    try:
        for _ in range(TIMEOUT_SEC):
            time.sleep(1)
            if os.path.exists(out) and os.path.getmtime(out) >= html_mtime:
                size = os.path.getsize(out)
                same = same + 1 if size == last and size > 0 else 0
                last = size
                if same >= STABLE_SEC:
                    return True
        return False
    finally:
        stop(proc)


def bottom_ratio(img):
    """描画のある最下端（白でない画素の最下行）が画像の高さの何割の位置か"""
    gray = img.convert("L").point(lambda v: 255 if v < 250 else 0)
    box = gray.getbbox()
    return (box[3] / img.height) if box else 0.0


def raster(svg, browser, scale, work):
    size = svg_size(svg)
    if size is None:
        print(f"ERROR  {svg}: svg 要素の width・height（px）を読めない")
        return False
    w, h = size
    use = fit_scale(w, h, scale)
    if use != scale:
        print(f"WARN   {svg}: 長い辺 {max(w, h):.0f}px × 倍率 {scale:g} が {MAX_SIDE}px を超えるので、倍率を {use:g} に下げた")
    win_w, win_h = math.ceil(w), math.ceil(h) + (EXTRA_H if Image else 0)
    html = os.path.join(work, "page.html")
    with open(svg, encoding="utf-8") as f:
        body = f.read()
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", body)
    body = re.sub(r"<!DOCTYPE[^>]*>", "", body, count=1)
    with open(html, "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><style>"
                "html,body{margin:0;padding:0;background:#ffffff;}svg{display:block;}"
                "</style></head><body>" + body + "</body></html>")
    out = os.path.splitext(svg)[0] + ".png"
    ok = False
    for attempt in (1, 2):
        profile = tempfile.mkdtemp(prefix="profile-", dir=work)
        if shoot_once(browser, os.path.abspath(html), os.path.abspath(out), win_w, win_h, use, profile):
            ok = True
            break
        print(f"WARN   {svg}: {TIMEOUT_SEC}秒で書き終わらなかった（{attempt}回目）" + ("。やり直す" if attempt == 1 else ""))
    if not ok:
        print(f"ERROR  {svg}: PNG を書き出せなかった")
        return False
    if Image is not None:
        want_w, want_h = round(w * use), round(h * use)
        with Image.open(out) as im:
            im.load()
        if im.height < want_h or im.width < want_w:
            print(f"ERROR  {svg}: 撮れた画像 {im.width}x{im.height} が図の大きさ {want_w}x{want_h} に足りない")
            return False
        im = im.crop((0, 0, want_w, want_h))
        im.save(out)
        ratio = bottom_ratio(im)
        if ratio < BOTTOM_RATIO:
            print(f"WARN   {out}: 描画のある最下端が画像の高さの {ratio * 100:.0f}% の位置にある。下側が描かれていない可能性")
        print(f"OK     {out} {im.width}x{im.height}（{use:g}倍）")
    else:
        print(f"OK     {out} {round(w * use)}x{round(h * use)}（{use:g}倍。Pillow が無いので切り出しと下側の検査はしていない）")
    return True


def main(argv):
    ap = argparse.ArgumentParser(description="SVG を Edge / Chrome のヘッドレス撮影で PNG にする")
    ap.add_argument("svgs", nargs="+", help="書き出した SVG")
    ap.add_argument("--scale", type=float, default=2.0, help="倍率（既定 2）")
    ap.add_argument("--browser", help="msedge.exe か chrome.exe のパス")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return e.code
    if args.scale <= 0:
        print("ERROR  --scale は正の数にする")
        return 2
    missing = [s for s in args.svgs if not os.path.isfile(s)]
    if missing:
        for s in missing:
            print(f"ERROR  ファイルが無い: {s}")
        return 2
    browser = find_browser(args.browser)
    if not browser:
        print("ERROR  Edge も Chrome も見つからない。--browser で msedge.exe か chrome.exe を指定する")
        return 2
    failed = 0
    with tempfile.TemporaryDirectory(prefix="raster_svg-", **({"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {})) as work:
        for svg in args.svgs:
            if not raster(os.path.abspath(svg), browser, args.scale, work):
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
