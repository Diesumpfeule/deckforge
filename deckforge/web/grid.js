// deckforge – grid maths shared by the deck, the editors and the tests (node: require("./grid.js")).
"use strict";
const DFGrid = (() => {
  const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  const inside = (t, cols, rows) => t.x >= 0 && t.y >= 0 && t.w >= 1 && t.h >= 1 && t.x + t.w <= cols && t.y + t.h <= rows;

  // can `t` go there (ignoring the tile with the same id)?
  function fits(tiles, t, cols, rows) {
    return inside(t, cols, rows) && !tiles.some(o => o.id !== t.id && overlaps(o, t));
  }

  // first free spot for a w×h tile, row by row; shrinks to 1×1 if nothing bigger fits
  function findFree(tiles, w, h, cols, rows) {
    for (const [ww, hh] of [[w, h], [Math.min(w, 2), Math.min(h, 1)], [1, 1]]) {
      for (let y = 0; y + hh <= rows; y++)
        for (let x = 0; x + ww <= cols; x++) {
          const t = {id: "\u0000", x, y, w: ww, h: hh};
          if (fits(tiles, t, cols, rows)) return {x, y, w: ww, h: hh};
        }
    }
    return null;
  }

  // a new grid size: tiles keep their place and get smaller if needed; null if one can't stay
  function regrid(tiles, cols, rows) {
    const out = [];
    for (const t of tiles) {
      const n = {...t, x: Math.min(t.x, cols - 1), y: Math.min(t.y, rows - 1)};
      n.w = Math.max(1, Math.min(n.w, cols - n.x));
      n.h = Math.max(1, Math.min(n.h, rows - n.y));
      if (out.some(o => overlaps(o, n))) return null;
      out.push(n);
    }
    return out;
  }

  // the cell under a point (px relative to the grid's corner)
  function cellAt(px, py, width, height, cols, rows, gap) {
    const cw = (width - gap * (cols - 1)) / cols, ch = (height - gap * (rows - 1)) / rows;
    return {x: Math.max(0, Math.min(cols - 1, Math.floor(px / (cw + gap)))),
            y: Math.max(0, Math.min(rows - 1, Math.floor(py / (ch + gap))))};
  }

  return {overlaps, inside, fits, findFree, regrid, cellAt};
})();
if (typeof module !== "undefined") module.exports = DFGrid;
