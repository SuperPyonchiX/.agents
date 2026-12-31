// ブラウザの中で動く測定処理。render_mermaid.cjs（Node.js）と render_mermaid_py.py（Python）が
// ページに読み込み、window.__measure({ item, font }) を呼ぶ。単独では使わない。
// 1枚描いて箱・線・ラベル・文字のはみ出しの座標を返す。判定はしない（判定は check_mermaid.py）。
"use strict";
window.__measure = async function ({ item, font }) {
  const out = document.getElementById("o");
  out.innerHTML = "";
  try {
    await mermaid.parse(item.src);
  } catch (e) {
    return { id: item.id, parseError: String((e && e.message) || e) };
  }
  let svgText;
  try {
    ({ svg: svgText } = await mermaid.render("m" + parseInt(item.id, 10), item.src));
  } catch (e) {
    return { id: item.id, parseError: String((e && e.message) || e) };
  }
  out.innerHTML = svgText;
  const svg = out.querySelector("svg");
  const vb = svg.viewBox.baseVal;
  // 縮小表示されると座標の単位がずれるので、viewBox どおりの大きさで描く
  svg.style.maxWidth = "none";
  svg.setAttribute("width", vb.width);
  svg.setAttribute("height", vb.height);
  const o = svg.getBoundingClientRect();
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return [r.left - o.left, r.top - o.top, r.width, r.height];
  };
  const text = (el) => (el.textContent || "").replace(/\s+/g, " ").trim();

  const nodes = [];
  svg.querySelectorAll("g.node").forEach((g, i) => {
    const b = box(g);
    if (b[2] > 0 && b[3] > 0) nodes.push({ i, label: text(g), box: b });
  });
  const clusters = [];
  svg.querySelectorAll("g.cluster, g.statediagram-cluster").forEach((g) => {
    const shape = g.querySelector(":scope > rect") || g.querySelector("rect") || g;
    const lab = g.querySelector(".cluster-label");
    clusters.push({ label: text(lab || g), box: box(shape), title: lab ? box(lab) : null });
  });
  const edges = [];
  svg.querySelectorAll("path[data-edge='true']").forEach((p) => {
    const len = p.getTotalLength();
    if (!(len > 0)) return;
    const m = p.getScreenCTM();
    const pts = [];
    const n = Math.max(2, Math.ceil(len / 3));
    for (let k = 0; k <= n; k++) {
      const q = p.getPointAtLength((len * k) / n);
      const s = new DOMPoint(q.x, q.y).matrixTransform(m);
      pts.push([+(s.x - o.left).toFixed(1), +(s.y - o.top).toFixed(1)]);
    }
    edges.push({ id: p.getAttribute("data-id") || p.id, points: pts });
  });
  const labels = [];
  svg.querySelectorAll("g.edgeLabel").forEach((g) => {
    const t = text(g);
    const inner = g.querySelector(".label") || g;
    const b = box(inner);
    const id = inner.getAttribute && inner.getAttribute("data-id");
    if (t && b[2] > 0 && b[3] > 0) labels.push({ edge: id || null, label: t, box: b });
  });
  // 文字のはみ出し。描いた直後と、読者側のフォントに差し替えた後の2回測る
  const clip = (phase) => {
    const res = [];
    svg.querySelectorAll("foreignObject").forEach((fo) => {
      const d = fo.firstElementChild;
      if (!d) return;
      const fw = fo.width.baseVal.value, fh = fo.height.baseVal.value;
      if (d.scrollWidth > fw + 2 || d.scrollHeight > fh + 2) {
        res.push({ phase, label: text(d), need: [d.scrollWidth, d.scrollHeight], have: [Math.round(fw), Math.round(fh)] });
      }
    });
    return res;
  };
  const clips = clip("render");
  if (font) {
    svg.querySelectorAll("foreignObject *").forEach((e) => { e.style.fontFamily = font; });
    clips.push(...clip("font"));
  }
  return {
    id: item.id,
    type: svg.getAttribute("aria-roledescription") || "",
    size: [vb.width, vb.height],
    nodes, clusters, edges, labels, clips,
  };
};

// 文字が本当に描けるかを画素で確かめる（和文フォントが無い環境では、豆腐か空白になる）。
// 字ごとに canvas へ描き、何も描かれない（blank）か、どのフォントにも無い字 U+10FFFD と同じ形（tofu）かを返す
window.__glyphs = function (chars) {
  const fam = '"trebuchet ms", verdana, arial, sans-serif';
  const c = document.createElement("canvas");
  c.width = 48; c.height = 48;
  const g = c.getContext("2d", { willReadFrequently: true });
  const shot = (ch) => {
    g.clearRect(0, 0, 48, 48);
    g.font = `32px ${fam}`;
    g.fillStyle = "#000";
    g.textBaseline = "middle";
    g.fillText(ch, 4, 24);
    const d = g.getImageData(0, 0, 48, 48).data;
    let ink = 0, sig = "";
    for (let i = 3; i < d.length; i += 4) { if (d[i] > 64) ink++; sig += d[i] > 64 ? "1" : "0"; }
    return { ink, sig };
  };
  const notdef = shot(String.fromCodePoint(0x10fffd));
  const blank = [], tofu = [];
  for (const ch of chars) {
    const s = shot(ch);
    if (s.ink === 0) blank.push(ch);
    else if (s.sig === notdef.sig) tofu.push(ch);
  }
  return { checked: chars.length, blank, tofu };
};
