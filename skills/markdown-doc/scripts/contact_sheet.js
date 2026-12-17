// check_mermaid.py の --sheet で使う。描画プログラム（render_mermaid.cjs など）がページに読み込む。単独では使わない。
// 各図の PNG を、図の名前（<通し番号>-<ファイル名>-<行番号>）つきで並べた一覧画像（コンタクトシート）の HTML を作る。
// 目視で開く画像を「図の数」枚から1〜数枚に減らすため。並べ方:
//   - 幅 1600px のシートに、半分の幅に収まる図は2つずつ、収まらない図は1行に1つ置く
//   - 1枚の高さが 2400px を超えたら次のシートにする
//   - 縮めたら見出しに「n% に縮小」と書く。細部が読めなければ、同じ名前の個別の PNG を開く
// 入力: items = [{id, w, h, data}]（data は PNG の data URL、w・h は px）
// 出力: [{html, width, height, ids}]（シートごと。描画プログラムが setContent して撮る）
(function () {
  const W = 1600, PAD = 16, GAP = 16, LAB = 26, MAXH = 2400;
  const FULL = W - 2 * PAD, HALF = (FULL - GAP) / 2;
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  window.__sheets = function (items) {
    const cells = items.map((it) => {
      const s = Math.min(1, FULL / it.w, (MAXH - 2 * PAD - LAB) / it.h);
      return { ...it, s, wide: it.w * s > HALF, cw: Math.round(it.w * s), ch: Math.round(it.h * s) };
    });
    const rows = [];
    let cur = null;
    for (const c of cells) {
      if (c.wide || !cur || cur.length === 2 || cur[0].wide) rows.push((cur = [c]));
      else cur.push(c);
    }
    const sheets = [];
    let rowsOf = [], y = PAD;
    for (const r of rows) {
      const rh = LAB + Math.max(...r.map((c) => c.ch)) + GAP;
      if (rowsOf.length && y + rh > MAXH) {
        sheets.push({ rows: rowsOf, h: y - GAP + PAD });
        rowsOf = [];
        y = PAD;
      }
      rowsOf.push({ cells: r, y });
      y += rh;
    }
    if (rowsOf.length) sheets.push({ rows: rowsOf, h: y - GAP + PAD });

    return sheets.map((sh) => {
      let width = 0;
      const parts = [];
      for (const row of sh.rows) {
        let x = PAD;
        for (const c of row.cells) {
          const pct = Math.round(c.s * 100);
          const note = pct < 100 ? `（${pct}% に縮小）` : "";
          parts.push(
            `<div style="position:absolute;left:${x}px;top:${row.y}px;font:600 15px sans-serif;color:#222">${esc(c.id)}${note}</div>` +
            `<img src="${c.data}" style="position:absolute;left:${x}px;top:${row.y + LAB}px;width:${c.cw}px;height:${c.ch}px;outline:1px solid #ccc">`
          );
          x += (c.wide ? c.cw : Math.max(c.cw, HALF)) + GAP;
          width = Math.max(width, x - GAP + PAD);
        }
      }
      width = Math.ceil(Math.min(W, width));
      const html = `<html><body style="margin:0;background:#fff;width:${width}px;height:${Math.ceil(sh.h)}px;position:relative">${parts.join("")}</body></html>`;
      return { html, width, height: Math.ceil(sh.h), ids: sh.rows.flatMap((r) => r.cells.map((c) => c.id)) };
    });
  };
})();
