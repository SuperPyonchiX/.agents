#!/usr/bin/env python3
"""check_mermaid.py から呼ばれる。単独では使わない。render_mermaid.cjs の Python 版。

Node.js の playwright が無く、Python の playwright だけがある環境（サンドボックスによってはこちら）で使う。
入出力は render_mermaid.cjs と同じ: 標準入力で {"diagrams":[{"id","src"}], "font": "..."} を受け取り、
mermaid_measure.js をページで動かして測った座標を JSON で標準出力に返す。--png <dir> で各図を撮る。
ページからの通信はすべて遮断する。mermaid は ../assets/mermaid.min.js を使う。

終了コード: 0 = 返せた / 2 = playwright（Python）が無い（{"error":"deps","missing":["playwright"]}）、
          または Chromium が起動できない（{"error":"browser"}）/ 1 = 描画中の失敗（{"error":"runtime"}）
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MERMAID_JS = os.path.join(HERE, "..", "assets", "mermaid.min.js")
MEASURE_JS = os.path.join(HERE, "mermaid_measure.js")


def emit(obj, code):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.flush()
    return code


def system_browsers():
    cands = [os.environ.get("MERMAID_CHROMIUM"), "/opt/pw-browsers/chromium", shutil.which("chromium"),
             shutil.which("chromium-browser"), shutil.which("google-chrome"), shutil.which("google-chrome-stable")]
    return [p for p in cands if p and os.path.isfile(p)]


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return emit({"error": "deps", "missing": ["playwright"]}, 2)
    if not os.path.exists(MERMAID_JS):
        return emit({"error": "deps", "missing": ["mermaid"]}, 2)

    args = sys.argv[1:]
    png_dir = args[1] if len(args) >= 2 and args[0] == "--png" else None
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))

    with sync_playwright() as pw:
        browser = None
        try:
            browser = pw.chromium.launch()
        except Exception:  # noqa: BLE001  同梱の Chromium が無い。入っているものを探す
            for exe in system_browsers():
                try:
                    browser = pw.chromium.launch(executable_path=exe)
                    break
                except Exception:  # noqa: BLE001
                    continue
        if browser is None:
            return emit({"error": "browser"}, 2)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 1200})
            blocked = [0]

            def block(route):
                blocked[0] += 1
                route.abort()

            page.route("**/*", block)
            page.set_content('<html><body style="margin:0"><div id="o"></div></body></html>')
            page.add_script_tag(path=MERMAID_JS)
            page.add_script_tag(path=MEASURE_JS)
            page.evaluate("() => mermaid.initialize({ startOnLoad: false, securityLevel: 'strict' })")
            results = []
            for item in data["diagrams"]:
                r = page.evaluate("(a) => window.__measure(a)", {"item": item, "font": data.get("font") or ""})
                if png_dir and not r.get("parseError"):
                    os.makedirs(png_dir, exist_ok=True)
                    page.locator("#o svg").screenshot(path=os.path.join(png_dir, item["id"] + ".png"))
                results.append(r)
            glyphs = page.evaluate("(c) => window.__glyphs(c)", data.get("glyphs") or [])
            return emit({"results": results, "blocked": blocked[0], "glyphs": glyphs}, 0)
        except Exception as e:  # noqa: BLE001
            return emit({"error": "runtime", "message": repr(e)}, 1)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
