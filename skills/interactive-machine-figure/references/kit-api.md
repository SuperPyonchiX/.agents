# キットの API（原本 references/kit.md の 1〜7 節の抜粋・英語のまま）

形を作る関数と引数の一覧。`kit/iso-kit.mjs` を `import * as k` で読む。

## 目次

- [ページの枠（pageJa）](#ページの枠pageja)
- [1. Types](#1-types)
- [2. Camera](#2-camera)
- [3. Solids](#3-solids)
- [4. Lines on faces](#4-lines-on-faces)
- [5. Parts library](#5-parts-library)
- [6. Moving things](#6-moving-things)
- [7. SVG strings (framework-free)](#7-svg-strings-framework-free)
- [色と線の太さ](#色と線の太さ)

## ページの枠（pageJa）

`import { pageJa } from "file:///C:/…/interactive-machine-figure/kit/page-ja.mjs"`。`build.mjs` は出力先に置くので、キットは絶対パスで読む（`iso-kit.mjs` なども同じ）。Windows では先頭に `file:///` が要る（`C:/…` のままだと落ちる）。`pageJa({...})` が HTML の文字列を返すので、そのまま `out/index.html` に書く。文字列はすべて中でエスケープされる。

| 引数 | 中身 |
|---|---|
| `title` / `lead` | 見出し / 何を見る図かと最初の操作を1〜2文で |
| `figure` | `k.figureSvg({ width, height, label, body })` の結果 |
| `stageLabel` | 図を読み上げるときの説明 |
| `buttons` | `[{ id, label, pressed? }]`。`pressed` を付けると切り替えボタンになる |
| `ranges` | `[{ id, label, min, max, step, value, unit }]`。つまみ。値の表示は自動で変わる。効かせるのは `input` イベントで自分で書く |
| `slow` | 「ゆっくり」ボタン（4分の1の速さ）。要らなければ `false` |
| `readout` | 最初の表示の文。動かすときは `[data-readout]` の `textContent` を書き換える |
| `map` | `[[部品, 表すもの], …]`。対応表になる |
| `sections` | `[{ title, text?, list?, code? }]`。対応表の下の説明。`text` は1段落か段落の配列 |
| `css` / `script` | 追加の CSS / 動きのコード |

明るい画面と暗い画面は端末の設定に合わせて切り替わる。`script` の中では、`iso` や `translateAlong` など `iso-kit.mjs` の関数と `runFigure` をそのまま呼べる。`lathe.mjs` と `tube.mjs` は埋め込まれないので、丸い部品と管は `build.mjs` の側で作っておく。

## 動かす土台（runFigure）

`script` の最後で1回呼ぶ。コマ送り、画面の外での停止、手本、「ゆっくり」、動きを減らす設定を受け持つので、`requestAnimationFrame` を自分で書かない。

```js
const run = runFigure({
  step(dt, run) { /* 状態を dt 秒進める。描画はしない */ },
  draw(run) { /* 状態から図と表示の文を書く。最初の1回は、すぐ呼ばれる */ },
  demo(run) { /* 触られないまま 4 秒たったら1回だけ呼ばれる手本の始まり */ },
  demoEnd(run) { /* 手本が終わったか、途中で触られた。手本が変えた状態を元に戻す */ },
  snap(run) { /* 動きを減らす設定で場面を飛ばした直後。なめらかに寄せている値を目標にそろえる */ },
});
```

- `run.demo` は手本の間だけ `true`。表示の文に「お手本」と付けるのに使う。`step` と `draw` の中では、引数の `run` を使う（最初の `draw` の時点では、外の `const run` はまだ使えない）
- 手本が一巡したら `run.endDemo()` を呼ぶ。ボタン・つまみ・キー・図を押したときは自動で終わる。図をドラッグさせるなら、その始まりでも呼ぶ
- 放っておいても本題まで進む図では、`demo` を渡さない（4秒後の手本が、本題を中断してしまう）
- `run.still()` は動きを減らす設定かどうか。`true` の間は `step` が自動では呼ばれないので、`step` で減らすタイマーも止まる。「押してから2秒間は無効」のような状態は、次の `run.scenes` で終わりまで進める。操作の処理の最後で `if (run.still()) run.scenes([() => 失敗した, () => 戻った])` とし、区切りの場面を順に見せる。条件が真にならないときは60秒分進めた所で止まるので、必ず真になる条件を書く。場面は 2.6 秒おきに1つずつ出て、呼び直すと残りは消える。中で同じ `step` を呼ぶので、「止める」ボタンのように `step` を早く抜ける処理は、`run.still()` が `true` のときは抜けないようにする。つまみを動かしたときの描き直しは自動

番号札は `page-ja.mjs` の `numberTag(1, iso([x, y, z], P))` で作る（字の大きさは、図の幅 400 前後・画面 390px で 12px 以上になる）。動く部品の `<g>` の中に入れると一緒に動く。

## 1. Types
```ts
type Flat = [number, number];            // screen point
type Point3 = [number, number, number];  // world point
type Plane = [number, number];           // floor point (x, y)
interface Plan { x: number; y: number; w: number; d: number; r: number }   // rounded rectangle on the floor
interface Projection { origin: Flat; scale: number; azimuth?: number; elevation?: number }
interface SolidPaths { fill; outline; crease; top; shades: string[4]; bevel?; seamless? }
type Tone = "hi" | "mid" | "lo" | "faint";
type LineTone = Tone | "lit" | "red" | "green" | "blue";
```

## 2. Camera
| Function | What it does |
|---|---|
| `fitProjection(points: Point3[], width, height, { pad = 24, headroom = 0, azimuth = 45, elevation = 30 })` | A projection that centres and fits these points in the viewBox. Pass every extreme point, such as `boxCorners(plan, z0, z1)` and the tallest tip. |
| `iso(point, P)` | World to screen. |
| `pathOf(points, closed = false)` | 画面の点の並びを、`<path>` の `d` にする。キットに無い形（水面・鎖・線路など）を自分で描くとき、`pathOf(points.map((p) => iso(p, P)), true)` のように使う。 |
| `depthOf(point, P)` | Larger means nearer the viewer. Sort ascending to paint back to front. |
| `towardViewer(P)` | The floor direction pointing at the viewer, `[cos a, sin a]`. Faces whose normal points this way are visible. |
| `screenRise(h, P)` | How many screen px a height of `h` covers. |
| `cameraOf(P)` | The raw sines and cosines. |

## 3. Solids
All solids are prisms: a floor outline extruded straight up.

| Function | What it does |
|---|---|
| `slabOf(plan, z, h, P, steps = 8, bevel = 0)` | A rounded box. `steps` is the points per corner (2–4 for small parts, 8–10 for large rounded ones). `bevel` (0.3–1.6) adds a highlight line inset on the top along the visible edges, running into the silhouette corners. |
| `cylinder(cx, cy, r, z, h, P, steps = 32, bevel = 0)` | A round post, puck, foot, knob or pad. Use 16–20 steps for small ones and 56–72 for big discs. |
| `extrude(ring: Plane[], z, h, P, { convex = true, bevel })` | Any floor outline. For concave outlines pass `convex: false` (the fill becomes faces rather than a hull). |
| `ringOf(plan, steps)` | A rounded-rectangle outline as points. |
| `roundedPlan(plan, steps)` | The same thing. |
| `circleRing(cx, cy, r, steps)` | A circle outline as points. |
| `insetPlan(plan, by)` | Shrinks a plan (use a negative `by` to grow it). Keeps the radius sensible. |
| `corners(plan, inset)` | Four floor points inset from the corners, for feet and screws. |
| `boxCorners(plan, z0, z1)` | The eight corners, for `fitProjection`. |
| `haloOf(plan, z, h, P)` | A fill path for a soft shadow: `<path class="iso-halo" d=…>`. |

What a `SolidPaths` contains:
- `fill`: paper-coloured, it hides whatever is behind.
- `shades[0..3]`: visible sides, bucketed by how they face the light.
- `top`: the top face, lighter.
- `crease`: where top meets the visible sides.
- `bevel`: optional.
- `outline`: the silhouette.

`solidSvg` paints them in that order.

## 4. Lines on faces
| Function | What it draws |
|---|---|
| `onTop(points: Plane[], z, P, closed?)` | A polyline on a horizontal face. |
| `lineOnTop(a, b, z, P)` | One segment on a horizontal face. |
| `planOutline(plan, z, P, steps)` | A rounded-rectangle outline on a face, used for grooves and inlays (`insetPlan`). |
| `ring(cx, cy, r, z, P, steps)` | A circle on a face, used for screw rings, bezels and seats. |
| `segment(a, b, P)` | Any 3D segment. |
| `rise(at, z0, z1, P)` | A vertical segment. |
| `pointsAt(points, P)` | Projects a list of points, for screw and rivet dots. |
| `dotGrid(x, y, cols, rows, gap, z, P)` | Projected perforations. |
| `topMatrix(at, z, P, along = "x")` | A transform that lays text flat on a top face, for `faceTextSvg`/`FaceText`. |
| `sideMatrix(at, z, P, "left" \| "right")` | The same, on a vertical face. |

## 5. Parts library
| Function | Returns |
|---|---|
| `knurl(cx, cy, r, z0, z1, count, P, inset = 0.4)` | Vertical lines on the visible half of a cylinder. |
| `sideArc(cx, cy, r, z, P, steps)` | The visible front half of a horizontal circle on a cylinder side: seams and bands. |
| `sideSeam(plan, z, P, steps = 8)` | The same for a box: the visible near half of the rounded plan at height `z`, wrapping its corners and ending exactly on the slab's vertical silhouette edges. Pass the slab's own `steps`, and draw it as the slab's `inner`. It is the way to draw a weld bead, a band, a lid seam or a trim line on a box: never a `segment` inset from the corners. |
| `ringSeam(ring, z, P)` | `sideSeam` for any floor outline (the ring you gave `extrude`). |
| `sideRing(center: Point3, r, "x" \| "y", P)` | A circle on a vertical face: bores, rod ends, lenses. `"x"` は x 軸に垂直な面（y–z 面）、`"y"` は y 軸に垂直な面（x–z 面）の円。返り値は閉じたパスなので、塗りにも使える。 |
| `coil(from, to, [cy, cz], r, turns, "x" \| "y", P)` | `{ back, front }` spring halves, so you can paint back → rod → front. |
| `topTicks(from, to, step, every, edge, z, [minor, major], P, axis)` | `{ minor, major }` ruler ticks on a top face, growing from the line `edge` in +y (or +x). |
| `sideTicks(from, to, step, every, face, top, [minor, major], P, axis)` | Ticks hanging down a vertical face. |
| `radialTicks(cx, cy, r, count, every, z, [minor, major], P, from = 0, span = 2π)` | Dial and turntable ticks. Angle 0 points to −y, increasing clockwise as seen from above. |

## 6. Moving things
| Function | What it does |
|---|---|
| `translateAlong(P, [dx, dy, dz])` | A `"translate(x y)"` string that moves a pre-built group by a world offset. Use it for carriages, drawers, plungers and lifts. |
| `holdStill(element, [dx, dy])` | Gives every `[data-hold]` element inside `element` the opposite translate, so a clip stays where it is while the group it sits in moves by `[dx, dy]` screen units. Call it with the same offset whenever you move an item that holds a `G.rodOut` clip. |
| `axisVector(P, [1, 0, 0])` | The screen vector of one world unit. Use it to turn pointer movement into world movement. |

Rotations about z can't be done with a screen transform: rebuild the rotating paths for each frame or step. That is cheap for a needle, a pointer or a small part.

## 7. SVG strings (framework-free)
| Function | Notes |
|---|---|
| `solidSvg(paths, { tone = "hi", crease = "faint", halo, lit, flat, className, inner })` | 立体（`slabOf`・`cylinder`・`extrude` などの戻り値）を1つ描く。いちばんよく使う。`tone` は輪郭の濃さ、`crease` は稜線の濃さ（`"none"` で消す）、`lit: true` で強調、`inner` は輪郭のすぐ下に入れる線（継ぎ目など）。 |
| `lineSvg(d, { tone = "lo", dotted, dashed, flow, className, free })` | `flow` animates dashes; use it for things moving along a path. `free: true` (or `"start"`, `"end"`) writes `data-free`, telling `scripts/lines.mjs` that an end is meant to stop on a bare face: rule lines that stand for printed text, a needle's tail, a pointer's tip. Every other line end must land on something. |
| `dotsSvg(points, { size = 0.5, tone = "mid", pulse })` | A point may carry a third value, its opacity (`[x, y, 0.4]`), which is how `dotsOf(..., { fade })` fades a bolt circle out instead of stopping it. |
| `fadedSvg(list, style)` | Draws a set of lines that each carry an opacity, `[{ d, alpha }]` or `[d, alpha]`, as returned by `ribsOf(..., { fade })`. Lines are grouped by opacity in steps of 0.05, each group in one `<g opacity>`, and lines under 0.02 are dropped. Use it for any texture whose members fade one by one toward a limb: ribs, fins, knurls, rule lines. |
| `fadeLineSvg(points, { fade = [start, end], tone = "lo", className, stops = 6 })` | One line (screen points) that fades out over its first `start` and last `end` px instead of stopping (each ramp carries `data-free` on its faded end, so the line check passes it). Each ramp is stroked with a `userSpaceOnUse` linear gradient along its own chord (a smoothstep in `stops` steps, the colour taken from `var(--anatomy-<tone>)`, so both themes work), and the middle is a plain `lineSvg`, so there are no overlapping caps, beads or seams. Use it for a texture line that ends in the middle of a face: a groove that runs out, a weld line that stops short of a corner, a rule on a curved plate. Keep a ramp shorter than a quarter turn of the line, since a linear gradient follows the chord. Gradient ids are a hash of the path, so the same line drawn twice shares one. |
| `wireSvg(from, to, { via = [], tone = "lo", dotted, dashed, flow, ends: "both" \| "from" \| "to" \| "none", size = 1.2 })` | A connector with terminal dots. |
| `faceTextSvg(transform, text, { size = 3, tone = "mid", anchor })` | |
| `groupSvg(children, { class, transform, "data-part": … })` | |
| `figureSvg({ width, height, label, body, standalone: false \| "dark" \| "light", className })` | The `<svg>`. `label` is the accessible description: say what the object is and what it shows. `className` is added to its class, which helps when you stack it under a canvas (`rt-back`, `rp-back`). |

## 色と線の太さ

`solidSvg` が出す要素は、クラスと CSS 変数で塗られる。部品ごとに色を変えるときは、`groupSvg` か `<g id>` で囲み、その中だけ変数を上書きする（例: `#train{--anatomy-top:#5a5e68;--anatomy-shade-0:#24262b}`）。明るい画面は `.iso[data-theme="light"]`、暗い画面は `.iso[data-theme="dark"]` に、必ず両方書く。

| 変数 | 塗る所 |
|---|---|
| `--anatomy-top` | 立体の上面 |
| `--anatomy-shade-0` 〜 `-3` | 側面。0 がいちばん暗い |
| `--anatomy-lit-top` / `--anatomy-lit-shade` / `--anatomy-lit` | `lit: true` の上面 / 側面 / 輪郭。`pageJa` では、周りより濃い（暗い画面では明るい）灰色 |
| `--anatomy-hi` / `-mid` / `-lo` / `-faint` | 輪郭と線。`tone` の名前に対応 |
| `--anatomy-strong` / `--anatomy-text` | 強い文字 / ふつうの文字 |
| `--anatomy-card` / `--anatomy-page` | 図の地 / ページの地 |
| `--anatomy-red` / `-green` / `-blue` | 意味のある色。線は `tone: "red"` で使える |
| `--anatomy-weight` | 線の太さ（既定 0.6px）。スマホで細ければ `.9px` にする |
