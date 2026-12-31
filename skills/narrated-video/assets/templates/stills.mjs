// 使い方: node stills.mjs <出力フォルダ> <frame> [<frame> ...]
// 一度だけバンドルして、指定フレームの静止画（f<コマ番号>.png）をまとめて撮る。前に撮った f*.png は先に消す
// 見た目を平らな塗りで比べるときは LOOK=flat を付けて実行する
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";
import fs from "node:fs";

const [outDir, ...frames] = process.argv.slice(2);
fs.mkdirSync(outDir, { recursive: true });
for (const old of fs.readdirSync(outDir)) if (/^f\d+\.png$/.test(old)) fs.rmSync(path.join(outDir, old));
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts") });
const composition = await selectComposition({ serveUrl, id: "Narrated", inputProps: { look: process.env.LOOK ?? "" } });
for (const f of frames.map(Number)) {
  await renderStill({ composition, serveUrl, frame: f, inputProps: { look: process.env.LOOK ?? "" }, output: path.join(outDir, `f${String(f).padStart(5, "0")}.png`), scale: 0.5 });
  console.log("ok", f);
}
