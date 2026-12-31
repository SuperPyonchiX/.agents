// 日本語・スマホ向けのページ枠（pageJa）と、ページの中で動かす土台（runFigure）。
// 使い方は references/kit-api.md の「ページの枠」と「動かす土台」。
import { ISO_CSS } from "./iso-kit.mjs";
import { kitScript } from "../scripts/inline-kit.mjs";

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const CSS = `
.iso[data-theme="light"]{--anatomy-lit-top:#aab0bd;--anatomy-lit-shade:#7d8492}
.iso[data-theme="dark"]{--anatomy-page:#101113;--anatomy-card:#17181b;--anatomy-paper:#17181b;--anatomy-face:#34363b;--anatomy-top:#303237;--anatomy-shade-0:#1a1b1e;--anatomy-shade-1:#1f2024;--anatomy-shade-2:#25272b;--anatomy-shade-3:#2a2c31;--anatomy-lit-top:#c3c8d2;--anatomy-lit-shade:#8b909b;--anatomy-hi:#d8d8d8;--anatomy-mid:#929499;--anatomy-lo:#65676d;--anatomy-faint:#474950}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--anatomy-page);color:var(--anatomy-strong);font:16px/1.7 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP","Yu Gothic UI",Meiryo,sans-serif}
main{width:min(760px,100%);margin:auto;padding:24px 16px 48px}
h1{font-size:clamp(22px,6vw,30px);line-height:1.35;margin:0 0 8px}
p{margin:0 0 12px}
.stage{position:relative;background:var(--anatomy-card);border-radius:12px;padding:8px 0;overflow:hidden;touch-action:pan-y}
.tag circle{fill:var(--anatomy-card);stroke:var(--anatomy-strong);stroke-width:1.2}.tag text{font-size:14px;font-weight:600;text-anchor:middle;dominant-baseline:central;fill:var(--anatomy-strong)}
.stage:focus-visible,button:focus-visible{outline:2px solid var(--anatomy-strong);outline-offset:3px}
.readout{min-height:3.4em;margin:12px 0;font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.buttons{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}
.buttons button{flex:1 1 140px;min-height:48px;padding:8px 14px;border:1px solid var(--anatomy-mid);border-radius:10px;background:var(--anatomy-card);color:var(--anatomy-strong);font:inherit;font-weight:600;line-height:1.4;cursor:pointer}
.buttons button[aria-pressed=true]{background:var(--anatomy-strong);color:var(--anatomy-card)}
#slow{flex:0 1 auto;font-weight:400}
.range{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 12px;margin:0 0 20px;font-weight:600}
.range output{font-variant-numeric:tabular-nums}
.range input{grid-column:1/-1;width:100%;height:44px;margin:0;accent-color:var(--anatomy-strong)}
h2{font-size:19px;line-height:1.45;margin:28px 0 6px}
ul{margin:0 0 12px;padding-left:1.3em}li{margin:0 0 8px}
pre{overflow-x:auto;margin:0 0 12px;padding:12px;border:1px solid var(--anatomy-faint);border-radius:8px;background:var(--anatomy-card);font:14px/1.6 ui-monospace,Consolas,monospace}
@media(prefers-reduced-motion:reduce){#slow{display:none}}
.map{width:100%;border-collapse:collapse;font-size:15px}
.map th,.map td{text-align:left;vertical-align:top;padding:8px 8px 8px 0;border-top:1px solid var(--anatomy-faint)}
.map th{width:42%;font-weight:600}
`;

// ページの中で動く。コマ送り・画面外での停止・手本・スロー・動きを減らす設定をまとめて受け持つ。
function runFigure({ step, draw, demo = null, demoAt = 4, demoEnd = () => {}, snap = () => {} }) {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const slow = document.getElementById("slow");
  let frame = 0, prev = 0, clock = 0, seen = false, speed = 1, touched = false, timers = [];
  const run = {
    demo: false,
    // 手本を終える。触られたときは自動で呼ばれる。手本が一巡したときと、ドラッグの始まりでは自分で呼ぶ
    endDemo() { touched = true; if (run.demo) { run.demo = false; demoEnd(run); } },
    still: () => still.matches,
    // 動きを減らす設定のとき: 条件を満たす場面まで飛ばし、その静止画を順に見せる
    scenes(list) {
      timers.forEach(clearTimeout);
      timers = list.map((reached, i) => setTimeout(() => {
        for (let n = 0; n < 3600 && !reached(); n++) step(1 / 60, run);
        snap(run); draw(run);
      }, i * 2600));
    },
  };
  const tick = (now) => {
    const dt = (prev ? Math.min((now - prev) / 1000, 1 / 30) : 1 / 60) * speed;
    prev = now; clock += dt;
    if (demo && !touched && !window.__noDemo && clock > demoAt) { touched = true; run.demo = true; demo(run); }
    step(dt, run); draw(run);
    frame = seen && !still.matches ? requestAnimationFrame(tick) : 0;
  };
  const wake = () => { if (!frame && seen && !still.matches) { prev = 0; frame = requestAnimationFrame(tick); } };
  // 押す・つまみ・キーで手本を終える。指を置いただけ（スクロール）では終えない。ボタンの処理より先に走る
  const touch = (event) => { if (event.target.closest?.(".stage,.buttons,.range") && event.target !== slow && event.key !== "Tab") run.endDemo(); };
  for (const type of ["click", "keydown", "input"]) document.addEventListener(type, touch, true);
  // 動きを減らす設定では、つまみを動かした結果をすぐ見せる
  document.addEventListener("input", () => { if (still.matches) { snap(run); draw(run); } });
  if (slow) slow.addEventListener("click", () => { speed = speed === 1 ? 0.25 : 1; slow.setAttribute("aria-pressed", String(speed !== 1)); });
  new IntersectionObserver((entries) => { seen = entries[entries.length - 1].isIntersecting; wake(); }).observe(document.querySelector(".stage"));
  still.addEventListener("change", () => { run.endDemo(); wake(); });
  draw(run);
  return run;
}

// 番号札。at は画面上の座標（iso() の戻り値）。図の幅が 400 前後なら、390px の画面で 12px 以上になる
export const numberTag = (n, [x, y]) => `<g class="tag"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="10"/><text x="${x.toFixed(1)}" y="${y.toFixed(1)}">${n}</text></g>`;

export function pageJa({ title, lead, figure, stageLabel, buttons = [], ranges = [], slow = true, readout = "", map = [], sections = [], css = "", script = "" }) {
  const btn = buttons.map((b) => `<button type="button" id="${esc(b.id)}"${b.pressed === undefined ? "" : ` aria-pressed="${b.pressed}"`}>${esc(b.label)}</button>`).join("")
    + (slow ? `<button type="button" id="slow" aria-pressed="false">ゆっくり</button>` : "");
  const sliders = ranges.map((r) => `<label class="range"><span>${esc(r.label)}</span><output id="${esc(r.id)}-out">${esc(r.value)}${esc(r.unit ?? "")}</output><input type="range" id="${esc(r.id)}" min="${esc(r.min)}" max="${esc(r.max)}" step="${esc(r.step ?? 1)}" value="${esc(r.value)}" data-unit="${esc(r.unit ?? "")}"></label>`).join("");
  const rows = map.map(([part, means]) => `<tr><th scope="row">${esc(part)}</th><td>${esc(means)}</td></tr>`).join("");
  const notes = sections.map((s) => `<h2>${esc(s.title)}</h2>${[s.text ?? []].flat().map((p) => `<p>${esc(p)}</p>`).join("")}${s.list ? `<ul>${s.list.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}${s.code ? `<pre><code>${esc(s.code)}</code></pre>` : ""}`).join("");
  const code = `${kitScript()}\n${runFigure}\nfor (const r of document.querySelectorAll(".range input")) r.addEventListener("input", () => { document.getElementById(r.id + "-out").textContent = r.value + r.dataset.unit; });\n{\n${script}\n}`;
  return `<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)}</title><style>${ISO_CSS}${CSS}${css}</style></head>
<body class="iso" data-theme="light"><script>{const m=matchMedia("(prefers-color-scheme: dark)"),f=()=>{document.body.dataset.theme=m.matches?"dark":"light"};f();m.addEventListener("change",f)}</script>
<main><h1>${esc(title)}</h1><p>${esc(lead)}</p>
<div class="stage iso-plate iso-stage" tabindex="0" role="group" aria-label="${esc(stageLabel)}">${figure}</div>
<p class="readout" data-readout aria-live="off">${esc(readout)}</p><div class="buttons">${btn}</div>${sliders}
${rows ? `<table class="map"><tbody>${rows}</tbody></table>` : ""}${notes}</main>
<script type="module">${code.replace(/<\/(script)/gi, "<\\/$1")}</script></body></html>`;
}
