// 完成した HTML をまとめて検査し、確認用の PNG を出す。
// 使い方: node scripts/verify.mjs <page.html> [--out shots] [--actions steps.json]
// 終了コード: 0 合格 / 1 直すところがある / 2 引数かファイルの誤り
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (flag, fallback) => { const i = args.indexOf(flag); if (i < 0) return fallback; return args.splice(i, 2)[1]; };
const out = resolve(opt("--out", "shots"));
const extra = opt("--actions", null);
const page = args[0];
const stop = (why) => { console.error(`${why}\n使い方: node scripts/verify.mjs <page.html> [--out shots] [--actions steps.json]`); process.exit(2); };
if (!page || !existsSync(page)) stop("HTML が見つからない");
let steps = [];
if (extra) {
  if (!existsSync(extra)) stop(`${extra} が見つからない`);
  try { steps = JSON.parse(readFileSync(extra, "utf8").replace(/^\uFEFF/, "")); } catch (error) { stop(`${extra} を JSON として読めない: ${error.message}`); }
  if (!Array.isArray(steps) || steps.some((s) => !Array.isArray(s))) stop(`${extra} は [["click", "#id"], …] の形で書く`);
}
mkdirSync(out, { recursive: true });

const problems = [], notes = [];
// 画面の中で数える: 横スクロール・小さすぎる字・小さすぎるボタン・図の外へのはみ出し
const PROBE = `(() => {
  const bad = [];
  const root = document.documentElement;
  if (root.scrollWidth > innerWidth + 1) bad.push("横スクロールが出る: " + root.scrollWidth + "px > " + innerWidth + "px");
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const small = new Set();
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement, text = walk.currentNode.textContent.trim();
    if (!text || !el || /^(SCRIPT|STYLE)$/.test(el.tagName)) continue;
    const box = el.getBoundingClientRect();
    if (!box.width) continue;
    const size = parseFloat(getComputedStyle(el).fontSize) * (el.closest("svg") && el.getScreenCTM ? Math.hypot(el.getScreenCTM().a, el.getScreenCTM().b) : 1);
    if (size < 12) small.add(text.slice(0, 16) + " (" + size.toFixed(1) + "px)");
  }
  if (small.size) bad.push("12px 未満の字: " + [...small].slice(0, 6).join(" / "));
  for (const b of document.querySelectorAll("button")) { const r = b.getBoundingClientRect(); if (r.width && r.height < 44) bad.push("低いボタン: " + b.textContent.trim() + " " + r.height.toFixed(0) + "px"); }
  return "PROBE " + JSON.stringify(bad);
})()`;

// 図の中の字が、動きの途中でほかの部品に隠れていないかを 0.2 秒ごとに見る
const COVER = `(() => {
  const seen = window.__cover = { n: 0, hit: {} };
  const painted = (el) => {
    const s = getComputedStyle(el), clear = (c) => c === "none" || c === "transparent" || /, 0\\)$/.test(c);
    let shown = clear(s.fill) ? Number(s.strokeOpacity) : Number(s.fillOpacity);
    for (let at = el; at && at.tagName !== "svg"; at = at.parentElement) shown *= Number(getComputedStyle(at).opacity);
    return !(clear(s.fill) && clear(s.stroke)) && shown > 0.3;
  };
  setInterval(() => {
    const css = document.createElement("style");
    css.textContent = ".stage svg *{pointer-events:visiblePainted!important}";
    document.head.append(css);
    seen.n++;
    for (const text of document.querySelectorAll(".stage svg text")) {
      const r = text.getBoundingClientRect();
      if (!r.width || r.bottom < 0 || r.top > innerHeight) continue;
      const top = document.elementsFromPoint(r.x + r.width / 2, r.y + r.height / 2).find((el) => el.closest(".stage svg") && el.tagName !== "svg" && painted(el));
      const own = text.parentElement.tagName === "svg" ? text : text.parentElement;
      if (top && !own.contains(top)) { const key = text.textContent.trim(); seen.hit[key] = (seen.hit[key] ?? 0) + 1; }
    }
    css.remove();
  }, 200);
  return "watching";
})()`;
const COVERED = `"COVER " + JSON.stringify(Object.entries(window.__cover.hit).map(([key, n]) => [key, Math.round(100 * n / window.__cover.n)]))`;

function run(name, actions, flags) {
  const file = join(out, `${name}.json`);
  writeFileSync(file, JSON.stringify(actions));
  return new Promise((done) => {
    const child = spawn(process.execPath, [join(HERE, "drive.mjs"), resolve(page), "--actions", file, ...flags]);
    let text = "";
    child.stdout.on("data", (c) => (text += c));
    child.stderr.on("data", (c) => (text += c));
    child.on("exit", (code) => done({ name, code, text }));
  });
}
const view = ["--height", "2000", "--scale", "2"];
const quiet = join(out, "no-demo.js");
writeFileSync(quiet, "window.__noDemo = true;"); // 手本に割り込まれずに操作を見るため
const PHONE = ["--width", "390", "--theme", "light", ...view];
// 動きを減らす設定でも、同じ操作をしてエラーが出ないかを見る（待ちは短くする）
const calm = steps.filter(([kind]) => ["click", "drag", "key", "scroll"].includes(kind)).flatMap((s) => [s, ["wait", 700]]);
const results = await Promise.all([
  run("phone", [["wait", 500], ["eval", PROBE], ["shot", join(out, "phone.png"), "body", 1], ["eval", COVER], ...steps, ["wait", 1000], ["eval", COVERED], ["shot", join(out, "phone-after.png"), "body", 1]], [...PHONE, "--preload", quiet]),
  run("dark", [["wait", 500], ["shot", join(out, "dark.png"), "body", 1], ["lines", join(out, "lines.png")], ["sheet", join(out, "demo.png"), 900, 12, ".stage", 0.3]], ["--width", "900", "--theme", "dark", ...view]),
  run("reduced", [["wait", 500], ["shot", join(out, "reduced.png"), "body", 1], ...calm, ["wait", calm.length ? 6000 : 0], ["shot", join(out, "reduced-after.png"), "body", 1]], [...PHONE, "--reduced", "--preload", quiet]),
]);
// drive.mjs の「eval: "PROBE [...]"」の行から、中の JSON を取り出す
const read = (text, mark) => { for (const line of text.split(/\r?\n/)) if (line.startsWith(`eval: "${mark} `)) return JSON.parse(JSON.parse(line.slice(6)).slice(mark.length + 1)); return null; };
const loads = new Set();
for (const r of results) {
  writeFileSync(join(out, `${r.name}.log`), r.text);
  for (const m of r.text.matchAll(/^load: (.+)$/gm)) loads.add(m[1].trim());
  if (r.name === "phone") {
    const probe = read(r.text, "PROBE");
    if (probe) problems.push(...probe); else problems.push("画面の計測ができなかった（phone.log を見る）");
    for (const [key, share] of read(r.text, "COVER") ?? []) (share >= 10 ? problems : notes).push(`図の中の「${key}」が、見ていた時間の ${share}% でほかの部品に隠れる`);
  }
  const floating = [...r.text.matchAll(/^  (\S.*   at card .*)$/gm)].map((m) => m[1].replace(/\s{2,}/g, " ").slice(0, 110));
  if (floating.length) problems.push(`宙で終わる線が ${floating.length} か所（場所は lines.png）。例: ${floating[0]}`);
  else if (r.code) problems.push(`${r.name}: 失敗（終了コード ${r.code}。${r.name}.log を見る）`);
  else if (!r.text.includes("console: clean")) problems.push(`${r.name}: ページのエラーか警告がある（${r.name}.log を見る）`);
}
const said = results[0].text.split(/\r?\n/).filter((line) => line.startsWith("eval: ") && !/^eval: "(PROBE |COVER |watching")/.test(line));
if (said.length) console.log(`steps.json の eval の結果:\n${said.map((line) => `  ${line.slice(6)}`).join("\n")}`);
for (const url of loads) problems.push(`HTML の外のファイルを読み込んでいる: ${url}`);
console.log(problems.length ? `直すところ ${problems.length} 件\n- ${problems.join("\n- ")}` : "機械検査は合格");
if (!steps.length) notes.push("--actions が無いので、操作したときの動きは見ていない");
if (notes.length) console.log(`見ておくこと\n- ${notes.join("\n- ")}`);
console.log(`画像: ${out}（phone.png・phone-after.png・dark.png・demo.png・reduced.png・reduced-after.png を必ず目で見る）`);
process.exit(problems.length ? 1 : 0);
