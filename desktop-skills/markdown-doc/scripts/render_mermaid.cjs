// check_mermaid.py から呼ばれる。単独では使わない。
// 標準入力で {"diagrams":[{"id","src"}], "font": "..."} を受け取り、ヘッドレス Chromium で mermaid を描いて
// 箱・線・ラベル・文字のはみ出しの座標を JSON で標準出力に返す。判定はしない（判定は check_mermaid.py）。
// 測定処理そのものは mermaid_measure.js（render_mermaid_py.py と共用）。
// --png <dir> を付けると、各図を <dir>/<id>.png にも撮る（人が目で確かめるとき用）。
// ページからのネットワーク通信はすべて遮断する。図の内容を外部へ送らない。
// mermaid はスキルに同梱した ../assets/mermaid.min.js を使う（通信の無いサンドボックスでも動くように）。
// 終了コード: 0 = 返せた / 2 = playwright が見つからない（{"error":"deps","missing":[...]} を出す）、
//           または Chromium が起動できない（{"error":"browser","cli":"<その playwright の cli.js>"} を出す）
"use strict";
const fs = require("fs");
const path = require("path");

const missing = [];
let chromium, pwPkg;
for (const name of ["playwright", "playwright-core", "@playwright/test"]) {
  try {
    ({ chromium } = require(name));
    pwPkg = name;
    break;
  } catch (e) { /* 次の候補 */ }
}
if (!chromium) missing.push("playwright");
const bundled = path.join(__dirname, "..", "assets", "mermaid.min.js");
let mermaidJs = fs.existsSync(bundled) ? bundled : null;
if (!mermaidJs) {
  try { mermaidJs = require.resolve("mermaid/dist/mermaid.min.js"); } catch (e) { missing.push("mermaid"); }
}
if (missing.length) {
  process.stdout.write(JSON.stringify({ error: "deps", missing }));
  process.exit(2);
}
const measureJs = path.join(__dirname, "mermaid_measure.js");

const args = process.argv.slice(2);
const pngDir = args[0] === "--png" ? args[1] : null;
// --sheet: 撮った図を contact_sheet.js で並べた一覧画像 <dir>/sheet-<n>.png も作り、パスを sheets で返す
const wantSheet = pngDir && args.includes("--sheet");
const input = JSON.parse(fs.readFileSync(0, "utf8"));

// Playwright 同梱の Chromium が無い環境では、入っている Chromium / Chrome を探して使う
function systemBrowsers() {
  const cands = [process.env.MERMAID_CHROMIUM, "/opt/pw-browsers/chromium",
    "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"];
  return cands.filter((p) => p && fs.existsSync(p) && fs.statSync(p).isFile());
}

async function launch() {
  try {
    return await chromium.launch();
  } catch (e) {
    for (const exe of systemBrowsers()) {
      try { return await chromium.launch({ executablePath: exe }); } catch (e2) { /* 次の候補 */ }
    }
    if (/Executable doesn't exist|playwright install/.test(String(e && e.message))) {
      // 見つかった playwright と版の合う Chromium を入れられるよう、その cli.js の場所を返す
      const cli = path.join(path.dirname(require.resolve(pwPkg + "/package.json")), "cli.js");
      process.stdout.write(JSON.stringify({ error: "browser", cli }));
      process.exit(2);
    }
    throw e;
  }
}

// 撮った PNG を並べた一覧画像を作る。並べ方は contact_sheet.js（render_mermaid_py.py と共用）
async function drawSheets(page, results) {
  const items = results.filter((r) => !r.parseError).map((r) => {
    const file = path.join(pngDir, r.id + ".png");
    return { id: r.id, w: Math.ceil(r.size[0]), h: Math.ceil(r.size[1]), data: "data:image/png;base64," + fs.readFileSync(file).toString("base64") };
  });
  if (!items.length) return [];
  await page.addScriptTag({ path: path.join(__dirname, "contact_sheet.js") });
  const sheets = await page.evaluate((it) => window.__sheets(it), items);
  const out = [];
  for (const [k, sh] of sheets.entries()) {
    await page.setViewportSize({ width: sh.width, height: sh.height });
    await page.setContent(sh.html);
    const file = path.join(pngDir, `sheet-${k + 1}.png`);
    await page.screenshot({ path: file, fullPage: true });
    out.push({ path: file, ids: sh.ids });
  }
  return out;
}

(async () => {
  const browser = await launch();
  try {
    const page = await browser.newPage({ viewport: { width: 1600, height: 1200 } });
    // 図の中身を外へ出さない。ページからの通信はすべて止め、止めた件数を返す（mermaid は手元のファイルから読む）
    let blocked = 0;
    await page.route("**/*", (route) => { blocked++; route.abort(); });
    await page.setContent('<html><body style="margin:0"><div id="o"></div></body></html>');
    await page.addScriptTag({ path: mermaidJs });
    await page.addScriptTag({ path: measureJs });
    await page.evaluate(() => mermaid.initialize({ startOnLoad: false, securityLevel: "strict" }));
    const results = [];
    for (const item of input.diagrams) {
      const r = await page.evaluate((a) => window.__measure(a), { item, font: input.font || "" });
      if (pngDir && !r.parseError) {
        fs.mkdirSync(pngDir, { recursive: true });
        await page.locator("#o svg").screenshot({ path: path.join(pngDir, item.id + ".png") });
      }
      results.push(r);
    }
    const glyphs = await page.evaluate((c) => window.__glyphs(c), input.glyphs || []);
    const sheets = wantSheet ? await drawSheets(page, results) : [];
    process.stdout.write(JSON.stringify({ results, blocked, glyphs, sheets }));
  } finally {
    await browser.close();
  }
})().catch((e) => {
  process.stdout.write(JSON.stringify({ error: "runtime", message: String((e && e.stack) || e) }));
  process.exit(1);
});
