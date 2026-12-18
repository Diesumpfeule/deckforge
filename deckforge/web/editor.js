// deckforge – the layout editor, on the PC (app) and on the device (after the PIN).
// Pages of a grid; tiles are buttons or widgets. Drag a tile to move it, its corner to resize it,
// tap an empty cell to add one. One layout for all devices per orientation, or an own one per device.
"use strict";
const DFEditor = (() => {
  const {el} = DF;
  // the icon picker's first page (before you search): line icons for the usual buttons
  const POPULAR = ("globe gamepad-2 message-circle pickaxe swords code terminal folder notebook-pen eighth-notes headphones " +
    "mic volume-2 volume-x play skip-forward skip-back camera circle-dot clapperboard tv monitor laptop settings wrench " +
    "lock power moon sun refresh-cw log-out mail calendar calculator rocket trophy skull ghost bot sparkles timer bell " +
    "megaphone party-popper audio-lines layout-grid keyboard image palette download house wifi bluetooth star heart " +
    "flame zap coffee activity key-round printer drafting-compass box").split(" ");
  let allIcons = null;                                   // name → [drawing, tags], loaded once
  async function loadIcons(api) {
    if (!allIcons) { allIcons = await api("/api/icons"); DF.addIcons(allIcons); }
    return allIcons;
  }
  const HINT = {cmd: "e.g. steam · flatpak run com.discordapp.Discord", wm: "Sway: workspace 3 · Hyprland: workspace 3",
                keys: "e.g. ctrl+shift+m · super+d · F13"};
  const clone = o => JSON.parse(JSON.stringify(o));
  const newId = () => "t" + Math.random().toString(16).slice(2, 10);

  function open(o) {
    const cat = o.catalog;
    let doc = clone(o.doc), pk = o.start in doc.profiles ? o.start : "*|landscape", pg = 0, sel = null, cell = null;
    let dirty = false, view = null, msgTimer = 0;
    const undo = [];
    const autoIcon = new Set();                          // buttons whose icon deckforge picked (it follows the command)
    if (cat.emoji) DF.addIcons(null, cat.emoji);
    const guess = (a, label) => (o.api || (async () => ({})))(`/api/icon-guess?type=${encodeURIComponent(a.type)}` +
      `&value=${encodeURIComponent(a.value || "")}&label=${encodeURIComponent(label || "")}`).then(r => r.icon || "").catch(() => "");
    async function reguess(t) {                          // after the command or name changed
      if (t.kind !== "button" || !(autoIcon.has(t.id) || !t.icon)) return;
      const icon = await guess(t.action, t.label);
      if (!icon || icon === t.icon) return;
      await loadIcons(o.api);
      // no full redraw: you may be typing in the inspector right now
      undo.push(JSON.stringify(doc)); t.icon = icon; autoIcon.add(t.id); dirty = true;
      drawTop(); drawCanvas();
      const now = sel === t.id && side.querySelector(".ed-icon-now");
      if (now) DF.setIcon(now, t.icon, "–");
    }
    let sounds = null;
    const loadSounds = () => sounds || (sounds = (o.api || (async () => ({})))("/api/sounds").then(r => r.sounds || []).catch(() => []));
    const mount = o.mount;
    mount.hidden = false;

    // ── helpers ──
    const devOf = k => k.slice(0, k.lastIndexOf("|")), orOf = k => k.slice(k.lastIndexOf("|") + 1);
    const prof = () => doc.profiles[pk];
    const tiles = () => prof().pages[pg].tiles;
    const tileOf = id => tiles().find(t => t.id === id);
    const say = (text, bad) => {
      msg.textContent = text; msg.className = "ed-msg" + (bad ? " bad" : "");
      clearTimeout(msgTimer); if (!bad) msgTimer = setTimeout(() => msg.textContent = "", 4000);
    };
    function change(fn) {
      undo.push(JSON.stringify(doc)); if (undo.length > 60) undo.shift();
      fn(); dirty = true; draw();
    }
    const field = (label, input, hint) => el("label", {className: "ed-f"}, el("span", {textContent: label}), input,
                                            hint ? el("small", {textContent: hint}) : null);
    const select = (opts, value, onchange) => {
      const s = el("select", {onchange: () => onchange(s.value)},
        ...Object.entries(opts).map(([k, v]) => el("option", {value: k, textContent: v, selected: String(k) === String(value)})));
      return s;
    };
    const num = (value, lo, hi, onchange, step = 1) => el("input", {type: "number", value, min: lo, max: hi, step,
      onchange: e => { const v = parseFloat(e.target.value); if (!isNaN(v)) onchange(v); }});

    // ── frame ──
    const devSel = el("select"), orSel = el("select"), ownBtn = el("button"), gridInfo = el("span", {className: "ed-dim"});
    const colsIn = el("select"), rowsIn = el("select"), navSel = el("select"), clockCb = el("input", {type: "checkbox"});
    const pages = el("div", {className: "ed-pages"}), canvas = el("div", {className: "ed-canvas"});
    const gridEl = el("div", {className: "grid ed-grid"}), side = el("div", {className: "ed-side"});
    const msg = el("div", {className: "ed-msg"});
    const undoBtn = el("button", {textContent: "↶ Undo", title: "Ctrl+Z", onclick: () => {
      if (!undo.length) return;
      doc = JSON.parse(undo.pop()); dirty = true; sel = null;
      if (!(pk in doc.profiles)) pk = `*|${orOf(pk)}`;
      pg = Math.min(pg, prof().pages.length - 1); draw();
    }});
    const saveBtn = el("button", {className: "ed-primary", textContent: o.mode === "device" ? "Save & close" : "Save", onclick: save});
    const top = el("div", {className: "ed-top"},
      el("span", {className: "ed-dim", textContent: "Layout for"}), devSel, orSel, ownBtn,
      el("span", {className: "ed-sep"}),
      el("span", {className: "ed-dim", textContent: "Grid"}), colsIn, el("span", {textContent: "×"}), rowsIn,
      el("span", {className: "ed-dim", textContent: "Bar"}), navSel,
      el("label", {className: "ed-cb"}, clockCb, el("span", {textContent: "clock"})),
      el("span", {className: "ed-grow"}), gridInfo,
      undoBtn,
      el("button", {textContent: "✨ Icons", title: "Line icons for all buttons, picked from their commands", onclick: autoIcons}),
      el("button", {textContent: "Reset…", onclick: reset}),
      saveBtn,
      o.close ? el("button", {textContent: o.mode === "device" ? "Cancel" : "Close", onclick: () => close()}) : null);
    canvas.append(gridEl);
    mount.replaceChildren(el("div", {className: "ed df st-" + (o.look?.style || "flat")}, top, pages,
      el("div", {className: "ed-main"}, canvas, side), msg));
    const container = mount.querySelector(".ed");

    for (let i = 1; i <= cat.limits.cols[1]; i++) colsIn.append(el("option", {value: i, textContent: i}));
    for (let i = 1; i <= cat.limits.rows[1]; i++) rowsIn.append(el("option", {value: i, textContent: i}));
    for (const n of cat.navs) navSel.append(el("option", {value: n, textContent: n === "hidden" ? "hidden (swipe)" : n}));
    orSel.append(el("option", {value: "landscape", textContent: "landscape"}), el("option", {value: "portrait", textContent: "portrait"}));
    devSel.onchange = () => go(devSel.value, orSel.value);
    orSel.onchange = () => go(devSel.value, orSel.value);
    function go(dev, or) {
      const own = `${dev}|${or}`;
      pk = own in doc.profiles ? own : `*|${or}`; pg = 0; sel = null; cell = null; draw();
    }
    colsIn.onchange = () => regrid(parseInt(colsIn.value), prof().rows);
    rowsIn.onchange = () => regrid(prof().cols, parseInt(rowsIn.value));
    navSel.onchange = () => change(() => prof().nav = navSel.value);
    clockCb.onchange = () => change(() => prof().clock = clockCb.checked);
    ownBtn.onclick = () => {
      const dev = devSel.value, or = orSel.value, own = `${dev}|${or}`;
      if (dev === "*") return;
      if (own in doc.profiles) change(() => { delete doc.profiles[own]; pk = `*|${or}`; pg = 0; sel = null; });
      else change(() => { doc.profiles[own] = clone(doc.profiles[`*|${or}`]); pk = own; });
    };

    function regrid(cols, rows) {
      const p = prof(), next = [];
      for (const page of p.pages) {
        const t = DFGrid.regrid(page.tiles, cols, rows);
        if (!t) { say(`Page “${page.name}”: tiles would overlap – make room first`, true); return draw(); }
        next.push(t);
      }
      change(() => { p.cols = cols; p.rows = rows; p.pages.forEach((page, i) => page.tiles = next[i]); });
    }

    async function autoIcons() {
      const p = prof(), todo = [];
      for (const page of p.pages) for (const t of page.tiles)
        if (t.kind === "button" && (!t.icon.startsWith("lucide:") || autoIcon.has(t.id))) todo.push(t);
      if (!todo.length) return say("All buttons already have line icons – pick another one in a button's Icon box");
      if (!confirm(`Give ${todo.length} button(s) a line icon picked from what they do?`)) return;
      say("Picking icons …");
      await loadIcons(o.api);
      const found = await Promise.all(todo.map(t => guess(t.action, t.label)));
      change(() => todo.forEach((t, i) => { if (found[i]) { t.icon = found[i]; autoIcon.add(t.id); } }));
      say(`${found.filter(Boolean).length} icons picked – Save to keep them`);
    }

    function reset() {
      if (!confirm("Put the default layout back for this one (all its pages)?")) return;
      change(() => { doc.profiles[pk] = clone(cat.defaults[orOf(pk)]); pg = 0; sel = null; cell = null; });
    }

    // ── pages ──
    function drawPages() {
      const p = prof();
      pages.replaceChildren(...p.pages.map((page, i) => el("button", {className: i === pg ? "on" : "", textContent: page.name,
        onclick: () => { pg = i; sel = null; cell = null; draw(); }})),
        el("button", {className: "ed-add", textContent: "+ page", onclick: () => {
          if (p.pages.length >= cat.limits.pages) return say(`Up to ${cat.limits.pages} pages`, true);
          change(() => { p.pages.push({name: `Page ${p.pages.length + 1}`, tiles: [], wallpaper: true}); pg = p.pages.length - 1; sel = null; });
        }}));
    }
    function movePage(d) {
      const p = prof(), j = pg + d;
      if (j < 0 || j >= p.pages.length) return;
      change(() => {
        [p.pages[pg], p.pages[j]] = [p.pages[j], p.pages[pg]];
        fixPageLinks(p, v => v === pg ? j : v === j ? pg : v);
        pg = j;
      });
    }
    function deletePage() {
      const p = prof();
      if (p.pages.length === 1) return say("A layout needs one page", true);
      if (p.pages[pg].tiles.length && !confirm(`Delete the page “${p.pages[pg].name}” with its tiles?`)) return;
      change(() => {
        const gone = pg;
        p.pages.splice(gone, 1);
        fixPageLinks(p, v => v === gone ? 0 : v > gone ? v - 1 : v);
        pg = Math.max(0, gone - 1); sel = null;
      });
    }
    function fixPageLinks(p, map) {
      for (const page of p.pages) for (const t of page.tiles)
        if (t.kind === "button" && t.action.type === "page") t.action.value = String(map(parseInt(t.action.value)));
    }

    // ── canvas: tiles, selection, drag & resize ──
    const env = {preview: true, prefs: o.prefs || (() => ({})), api: o.api || (async () => ({})), media: () => {}, press: () => {}};
    let ghost = null, frame = null;
    function drawCanvas() {
      const p = prof();
      view?.destroy();
      view = DF.render(gridEl, p, pg, env);
      const w = o.look?.wallpaper, wall = w?.key && p.pages[pg].wallpaper !== false;    // preview of the wallpaper
      canvas.style.background = wall ? `linear-gradient(rgba(0,0,0,${(w.dim ?? 35) / 100}),rgba(0,0,0,${(w.dim ?? 35) / 100})),` +
        `url("${o.wallpaperUrl || "/wallpaper"}?k=${encodeURIComponent(w.key)}") center/cover` : "";
      const s = o.stats?.(); if (s) view.update(s);
      // empty cells you can tap
      const taken = new Set();
      for (const t of tiles()) for (let x = t.x; x < t.x + t.w; x++) for (let y = t.y; y < t.y + t.h; y++) taken.add(x + "," + y);
      for (let y = 0; y < p.rows; y++) for (let x = 0; x < p.cols; x++) {
        if (taken.has(x + "," + y)) continue;
        const c = el("div", {className: "ed-cell" + (cell && cell.x === x && cell.y === y ? " on" : "")});
        Object.assign(c.style, {gridColumn: `${x + 1}`, gridRow: `${y + 1}`});
        c.dataset.cx = x; c.dataset.cy = y;
        gridEl.append(c);
      }
      ghost = el("div", {className: "ed-ghost", hidden: true});
      gridEl.append(ghost);
      const t = sel && tileOf(sel);
      if (t) {
        frame = el("div", {className: "ed-frame"}, el("div", {className: "ed-knob", title: "Drag to resize"}));
        place(frame, t);
        gridEl.append(frame);
        gridEl.querySelector(`.tile[data-id="${t.id}"]`)?.classList.add("ed-selected");
      } else frame = null;
    }
    const place = (e, t) => Object.assign(e.style, {gridColumn: `${t.x + 1} / span ${t.w}`, gridRow: `${t.y + 1} / span ${t.h}`});
    function cellOf(ev) {
      const r = gridEl.getBoundingClientRect(), p = prof();
      return DFGrid.cellAt(ev.clientX - r.left, ev.clientY - r.top, r.width, r.height, p.cols, p.rows,
                           parseFloat(getComputedStyle(gridEl).columnGap) || 6);
    }
    let drag = null;
    gridEl.addEventListener("pointerdown", ev => {
      const p = prof(), knob = ev.target.closest(".ed-knob");
      const tileEl = ev.target.closest("[data-id]"), cellEl = ev.target.closest(".ed-cell");
      if (knob && sel) {
        const t = tileOf(sel);
        drag = {mode: "size", t, start: {...t}};
      } else if (tileEl) {
        const t = tileOf(tileEl.dataset.id), c = cellOf(ev);
        sel = t.id; cell = null;
        drag = {mode: "move", t, start: {...t}, dx: c.x - t.x, dy: c.y - t.y, moved: false};
        drawSide(); drawCanvas();
      } else if (cellEl) {
        sel = null; cell = {x: parseInt(cellEl.dataset.cx), y: parseInt(cellEl.dataset.cy)};
        drawSide(); drawCanvas();
        return;
      } else return;
      gridEl.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    gridEl.addEventListener("pointermove", ev => {
      if (!drag) return;
      const c = cellOf(ev), p = prof(), t = drag.t;
      const cand = drag.mode === "move" ? {...t, x: c.x - drag.dx, y: c.y - drag.dy}
                                        : {...t, w: Math.max(1, c.x - t.x + 1), h: Math.max(1, c.y - t.y + 1)};
      if (cand.x === drag.start.x && cand.y === drag.start.y && cand.w === drag.start.w && cand.h === drag.start.h && !drag.moved) return;
      drag.moved = true; drag.cand = cand;
      ghost.hidden = false; place(ghost, cand);
      ghost.classList.toggle("bad", !DFGrid.fits(tiles(), cand, p.cols, p.rows));
    });
    const endDrag = () => {
      if (!drag) return;
      const d = drag; drag = null; if (ghost) ghost.hidden = true;
      if (!d.moved || !d.cand) return;
      if (DFGrid.fits(tiles(), d.cand, prof().cols, prof().rows)) change(() => Object.assign(tileOf(d.t.id), {x: d.cand.x, y: d.cand.y, w: d.cand.w, h: d.cand.h}));
      else say("No room there", true);
    };
    gridEl.addEventListener("pointerup", endDrag);
    gridEl.addEventListener("pointercancel", endDrag);
    container.addEventListener("keydown", ev => {
      if (ev.target.closest("input,select,textarea")) return;
      const t = sel && tileOf(sel);
      if ((ev.key === "Delete" || ev.key === "Backspace") && t) { change(() => removeTile(t.id)); ev.preventDefault(); }
      const mv = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[ev.key];
      if (mv && t) {
        const cand = ev.shiftKey ? {...t, w: t.w + mv[0], h: t.h + mv[1]} : {...t, x: t.x + mv[0], y: t.y + mv[1]};
        if (DFGrid.fits(tiles(), cand, prof().cols, prof().rows)) change(() => Object.assign(t, cand));
        ev.preventDefault();
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === "z") { undoBtn.click(); ev.preventDefault(); }
      if ((ev.ctrlKey || ev.metaKey) && ev.key === "s") { save(); ev.preventDefault(); }
    });
    container.tabIndex = 0;

    function removeTile(id) { const ts = tiles(); ts.splice(ts.findIndex(t => t.id === id), 1); sel = null; }
    function addTile(kind, widget) {
      const p = prof(), size = kind === "widget" ? cat.widgets[widget].min : [1, 1];
      let spot = null;
      if (cell) {
        const t = {id: "\0", x: cell.x, y: cell.y, w: size[0], h: size[1]};
        for (const [w, h] of [[size[0], size[1]], [1, 1]]) {
          const c = {...t, w, h};
          if (DFGrid.fits(tiles(), c, p.cols, p.rows)) { spot = c; break; }
        }
      }
      spot = spot || DFGrid.findFree(tiles(), size[0], size[1], p.cols, p.rows);
      if (!spot) return say("This page is full – make the grid bigger or add a page", true);
      if (tiles().length >= cat.limits.tiles) return say(`Up to ${cat.limits.tiles} tiles per page`, true);
      const t = kind === "widget"
        ? {...spot, id: newId(), kind, label: "", icon: "", color: "", widget, opts: clone(cat.widgets[widget].opts)}
        : {...spot, id: newId(), kind, label: "New", icon: "", color: "", action: {type: "cmd", value: ""}};
      change(() => { tiles().push(t); sel = t.id; cell = null; });
      if (kind === "button") { autoIcon.add(t.id); reguess(t); }
    }

    // ── inspector ──
    function drawSide() {
      const p = prof(), t = sel && tileOf(sel);
      const kids = [];
      if (!t) {
        if (cell) {
          kids.push(el("h4", {textContent: `Empty cell ${cell.x + 1}, ${cell.y + 1}`}),
            el("button", {className: "ed-primary ed-wide", textContent: "+ Button", onclick: () => addTile("button")}),
            el("div", {className: "ed-dim", textContent: "or a widget:"}),
            el("div", {className: "ed-chips"}, ...Object.entries(cat.widgets).map(([k, w]) =>
              el("button", {textContent: w.label, onclick: () => addTile("widget", k)}))));
        } else {
          kids.push(el("h4", {textContent: "Page"}),
            field("Name", el("input", {value: p.pages[pg].name, maxLength: 20,
              onchange: e => change(() => p.pages[pg].name = e.target.value.trim() || `Page ${pg + 1}`)})),
            el("label", {className: "ed-cb"}, el("input", {type: "checkbox", checked: p.pages[pg].wallpaper !== false,
              onchange: e => change(() => p.pages[pg].wallpaper = e.target.checked)}), el("span", {textContent: "Wallpaper behind this page"})),
            el("div", {className: "ed-row"},
              el("button", {textContent: "◀ Move", onclick: () => movePage(-1)}),
              el("button", {textContent: "Move ▶", onclick: () => movePage(1)}),
              el("button", {className: "ed-danger", textContent: "Delete page", onclick: deletePage})),
            el("p", {className: "ed-help", textContent: "Tap an empty cell to add a button or widget. Drag a tile to move it, " +
              "its corner to resize it. Arrow keys move the selected tile, Shift+arrows resize, Delete removes it."}));
        }
      } else {
        kids.push(el("h4", {textContent: t.kind === "widget" ? `Widget: ${cat.widgets[t.widget]?.label || t.widget}` : "Button"}));
        kids.push(field(t.kind === "widget" ? "Title (optional)" : "Name",
          el("input", {value: t.label, maxLength: 32, onchange: e => { change(() => t.label = e.target.value); reguess(t); }})));
        if (t.kind === "button") {
          kids.push(iconPicker(t));
          kids.push(field("Does", select(cat.actions, t.action.type, v => {
            change(() => { t.action = {type: v, value: v === "media" ? "play" : v === "page" ? "0" : v === "sound" ? "stop" : ""}; });
            reguess(t);
          })));
          const a = t.action;
          if (a.type in HINT) {
            const inp = el(a.type === "cmd" ? "textarea" : "input", {value: a.value, placeholder: HINT[a.type], spellcheck: false,
              autocapitalize: "off", rows: 2, onchange: e => { change(() => a.value = e.target.value.trim()); reguess(t); }});
            kids.push(field({cmd: "Command", wm: "Command", keys: "Keys"}[a.type], inp,
              a.type === "cmd" ? "Runs in your session, like from a launcher" : a.type === "keys" ? "Sent to the focused window (wtype)" : ""));
          } else if (a.type === "media") kids.push(field("Action", select(cat.media, a.value, v => change(() => a.value = v))));
          else if (a.type === "page") kids.push(field("Page", select(Object.fromEntries(p.pages.map((x, i) => [i, x.name])), a.value,
            v => change(() => a.value = String(v)))));
          else if (a.type === "display") kids.push(el("p", {className: "ed-help", textContent: "Turns this device into a second screen of your PC and back."}));
          else if (a.type === "sound") {
            const s = select({stop: "■ Stop all sounds", [a.value]: a.value === "stop" ? "■ Stop all sounds" : a.value},
                             a.value, v => change(() => a.value = v));
            loadSounds().then(list => {
              for (const x of list) if (x.name !== a.value) s.append(el("option", {value: x.name, textContent: x.label}));
            });
            kids.push(field("Sound", s, "Add sounds in the deckforge app on the PC (Sounds)"));
          }
        } else {
          kids.push(field("Widget", select(Object.fromEntries(Object.entries(cat.widgets).map(([k, w]) => [k, w.label])), t.widget,
            v => change(() => { t.widget = v; t.opts = clone(cat.widgets[v].opts); }))));
          for (const [k, d] of Object.entries(cat.widgets[t.widget].opts)) {
            const label = {seconds: "Seconds", date: "Date", controls: "Buttons", graph: "Graph", cores: "Cores", speed: "Speed",
                           mirror: "Mirrored", text: "Text", size: t.widget === "sounds" ? "Button size" : "Text size",
                           target: "Controls"}[k] || k;
            const choice = cat.choices?.[t.widget]?.[k];
            if (choice) kids.push(field(label, select(Object.fromEntries(choice.map(c => [c, (k === "target" && cat.slider_targets?.[c]) || c])),
              t.opts[k], v => change(() => t.opts[k] = v))));
            else if (typeof d === "boolean") kids.push(el("label", {className: "ed-cb"}, el("input", {type: "checkbox", checked: !!t.opts[k],
              onchange: e => change(() => t.opts[k] = e.target.checked)}), el("span", {textContent: label})));
            else if (typeof d === "number") kids.push(field(label, num(t.opts[k], 0.1, 4, v => change(() => t.opts[k] = v), 0.1)));
            else kids.push(field(label, el("textarea", {value: t.opts[k], rows: 3, onchange: e => change(() => t.opts[k] = e.target.value)})));
          }
        }
        kids.push(field("Colour", el("div", {className: "ed-colors"}, ...cat.colors.map(c => el("button", {
          className: "ed-sw" + (t.color === c ? " on" : ""), title: c || "default",
          style: c ? `background:var(--${c})` : "background:var(--surface);border-style:dashed",
          onclick: () => change(() => t.color = c)})),
          el("input", {type: "color", value: t.color?.startsWith("#") ? t.color : "#888888", title: "own colour",
            onchange: e => change(() => t.color = e.target.value)}))));
        kids.push(el("div", {className: "ed-row ed-pos"},
          field("x", num(t.x + 1, 1, p.cols, v => move({x: v - 1}))), field("y", num(t.y + 1, 1, p.rows, v => move({y: v - 1}))),
          field("w", num(t.w, 1, p.cols, v => move({w: v}))), field("h", num(t.h, 1, p.rows, v => move({h: v})))));
        kids.push(el("div", {className: "ed-row"},
          el("button", {textContent: "Duplicate", onclick: () => {
            const spot = DFGrid.findFree(tiles(), t.w, t.h, p.cols, p.rows);
            if (!spot) return say("No room for a copy", true);
            change(() => { const c = {...clone(t), id: newId(), ...spot}; tiles().push(c); sel = c.id; });
          }}),
          el("button", {className: "ed-danger", textContent: "Delete", onclick: () => change(() => removeTile(t.id))})));
      }
      side.replaceChildren(...kids);
      function move(ch) {
        const cand = {...t, ...ch};
        if (DFGrid.fits(tiles(), cand, p.cols, p.rows)) change(() => Object.assign(t, cand));
        else { say("No room there", true); drawSide(); }
      }
    }

    // icon: a line icon (search in ~2000), an emoji/text, or picked automatically from what the button does
    function iconPicker(t) {
      const prev = el("i", {className: "ic ed-icon-now"});
      DF.setIcon(prev, t.icon, "–");
      const text = el("input", {value: t.icon.startsWith("lucide:") ? "" : t.icon, maxLength: 8, className: "ed-icon",
        placeholder: "emoji", title: "Or an emoji / up to 8 characters",
        onchange: e => { autoIcon.delete(t.id); change(() => t.icon = e.target.value.trim()); }});
      const q = el("input", {type: "search", placeholder: "search icons (e.g. music, game, lock)", className: "ed-icon-q"});
      const grid = el("div", {className: "ed-icons"});
      const show = async () => {
        const all = await loadIcons(o.api).catch(() => ({}));
        const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
        const names = !words.length ? POPULAR.filter(n => n in all) : Object.keys(all).filter(n =>
          words.every(w => n.includes(w) || all[n][1].some(tag => tag.includes(w)))).sort((a, b) =>
          (b.startsWith(words[0]) - a.startsWith(words[0])) || a.length - b.length).slice(0, 72);
        grid.replaceChildren(...names.map(n => {
          const b = el("button", {title: n, className: t.icon === "lucide:" + n ? "on" : "",
            onclick: () => { autoIcon.delete(t.id); change(() => t.icon = "lucide:" + n); }});
          b.innerHTML = DF.svg(n);
          return b;
        }), names.length ? el("span", {hidden: true}) : el("span", {className: "ed-dim", textContent: "nothing found"}));
      };
      q.oninput = () => { clearTimeout(q.tm); q.tm = setTimeout(show, 150); };
      show();
      return el("div", {className: "ed-f"}, el("span", {textContent: "Icon"}),
        el("div", {className: "ed-row ed-icon-row"}, prev, text,
          el("button", {textContent: "✨ Auto", title: "Pick one from what the button does", onclick: async () => {
            const icon = await guess(t.action, t.label);
            if (icon) { await loadIcons(o.api); autoIcon.add(t.id); change(() => t.icon = icon); }
          }}),
          el("button", {textContent: "None", onclick: () => { autoIcon.delete(t.id); change(() => t.icon = ""); }})),
        q, grid);
    }

    // ── top bar ──
    function drawTop() {
      const dev = devOf(pk), or = orOf(pk), p = prof();
      const devs = [{serial: "*", name: "All devices"}, ...(o.devices || [])];
      const shownDev = devSel.value && devs.some(d => d.serial === devSel.value) ? devSel.value : dev;
      devSel.replaceChildren(...devs.map(d => el("option", {value: d.serial, selected: d.serial === shownDev,
        textContent: d.serial === "*" ? d.name : `${d.name}${`${d.serial}|${or}` in doc.profiles ? " (own)" : ""}`})));
      orSel.value = or;
      const own = shownDev !== "*" && `${shownDev}|${or}` in doc.profiles;
      ownBtn.hidden = shownDev === "*";
      ownBtn.textContent = own ? "Use the layout for all devices" : "Own layout for this device";
      colsIn.value = p.cols; rowsIn.value = p.rows; navSel.value = p.nav; clockCb.checked = p.clock;
      gridInfo.textContent = shownDev !== "*" && !own ? "showing the layout for all devices" : "";
      saveBtn.classList.toggle("dirty", dirty);
    }

    function draw() { drawTop(); drawPages(); drawCanvas(); drawSide(); }

    async function save() {
      say("Saving …");
      let r;
      try { r = await o.save(doc); } catch (e) { r = {error: "PC not reachable"}; }
      if (r?.ok) { dirty = false; drawTop(); say("Saved – the devices show it in a moment"); if (o.mode === "device") close(true); }
      else say(r?.error || "Not saved", true);
    }
    function close(saved) {
      if (dirty && !saved && !confirm("Close without saving?")) return;
      view?.destroy(); clearInterval(statsIv);
      o.close?.();
    }
    const statsIv = setInterval(() => { const s = o.stats?.(); if (s && view) view.update(s); }, 2000);
    draw();
    container.focus();
    return {isDirty: () => dirty, destroy: () => { view?.destroy(); clearInterval(statsIv); },
            setLook: look => { o.look = look; container.className = "ed df st-" + (look.style || "flat"); drawCanvas(); }};
  }

  return {open};
})();
