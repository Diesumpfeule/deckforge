// deckforge – the PC app: devices (setup, second screen), layout editor, look, settings.
"use strict";
(() => {
  const {el} = DF;
  const $ = id => document.getElementById(id);
  // the token comes in the URL fragment (never sent to the server); keep it for reloads of this tab only
  const token = location.hash.slice(1) || sessionStorage.getItem("df-token") || "";
  sessionStorage.setItem("df-token", token);
  history.replaceState(null, "", location.pathname);

  async function api(path, data) {
    const r = await fetch(path, {method: data ? "POST" : "GET", headers: {"X-Deckforge-Token": token, "Content-Type": "application/json"},
                                 body: data ? JSON.stringify(data) : undefined});
    const j = await r.json().catch(() => ({error: `HTTP ${r.status}`}));
    if (r.status === 403 && j.error === "token") throw new Error("token");
    return j;
  }
  DF.cava.base = ""; DF.cava.headers = {"X-Deckforge-Token": token};
  async function upload(path, file) {                    // a sound or a picture, as it is
    const r = await fetch(path, {method: "POST", body: file,
      headers: {"X-Deckforge-Token": token, "X-Filename": encodeURIComponent(file.name)}});
    return r.json().catch(() => ({error: `HTTP ${r.status}`}));
  }

  let st = null, stats = null, look = null, page = "devices", editor = null;
  const wizardShown = new Set();
  function toast(text, bad) {
    const t = $("toast"); t.textContent = text; t.className = bad ? "bad" : ""; t.hidden = false;
    clearTimeout(toast.tm); toast.tm = setTimeout(() => t.hidden = true, bad ? 7000 : 3500);
  }
  const devName = d => d.name || d.info.model || d.serial;

  // ── navigation ──
  function show(p) {
    if (editor?.isDirty() && p !== "layout" && !confirm("The layout has unsaved changes. Leave anyway?")) return;
    if (p !== "layout") { editor?.destroy(); editor = null; }
    page = p;
    document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("on", b.dataset.page === p));
    $("main").className = p === "layout" ? "full" : "";
    ({devices, layout, look: lookPage, sounds: soundsPage, settings})[p]();
  }
  document.querySelectorAll("#nav button").forEach(b => b.onclick = () => show(b.dataset.page));

  // ── devices ──
  let cardsKey = "";
  function devices(force) {
    if (!st) return;
    const key = JSON.stringify(st.devices) + st.wm;
    if (!force && key === cardsKey && $("main").querySelector(".cards, .empty")) return;
    cardsKey = key;
    const kids = [el("h1", {textContent: "Devices"}),
      el("p", {className: "sub", textContent: "Phones and tablets on USB. Turn on USB debugging on the device (Settings → About → tap Build number 7×, " +
        "then Developer options → USB debugging), plug it in and allow this PC."})];
    if (!st.adb) kids.push(el("div", {className: "note warn", textContent: "adb is not installed – run install.sh again or: sudo dnf install android-tools"}));
    if (!st.devices.length) kids.push(el("div", {className: "note empty", textContent: "No device yet. Plug one in – it shows up here within a few seconds."}));
    kids.push(el("div", {className: "cards"}, ...st.devices.map(card)));
    $("main").replaceChildren(...kids);
  }

  function card(d) {
    const i = d.info, live = d.status === "device";
    const chip = d.display_on ? el("span", {className: "chip disp", textContent: "second screen"})
      : live ? el("span", {className: "chip ok", textContent: "connected"})
      : d.status === "unauthorized" ? el("span", {className: "chip warn", textContent: "allow on the device"})
      : el("span", {className: "chip", textContent: d.status === "away" ? "not plugged in" : d.status});
    const name = el("input", {value: d.name, placeholder: i.model || d.serial, style: "flex:1",
      onchange: e => api(`/api/device/${d.serial}/settings`, {name: e.target.value}).then(refresh)});
    const facts = el("div", {className: "facts"},
      ...[["Model", `${i.maker || ""} ${i.model || ""}`.trim()], ["Android", i.android], ["Screen", i.width ? `${i.width}×${i.height}, ${i.dpi} dpi (${i.kind})` : ""],
          ["Battery", i.battery != null ? i.battery + " %" : ""], ["Serial", d.serial], ["App", i.app ? "installed" : "not installed"],
          ["Setup", d.setup_done ? `done · ${d.changes} change(s) can be undone` : "not yet"]]
        .filter(([, v]) => v).flatMap(([k, v]) => [el("span", {textContent: k}), el("span", {textContent: v})]));
    const set = (k, v) => api(`/api/device/${d.serial}/settings`, {[k]: v}).then(refresh);
    const disp = (k, v) => api(`/api/device/${d.serial}/settings`, {display: {[k]: v}}).then(refresh);
    const sel = (opts, value, fn) => el("select", {onchange: e => fn(e.target.value)},
      ...Object.entries(opts).map(([k, v]) => el("option", {value: k, textContent: v, selected: String(k) === String(value)})));
    const body = [el("div", {className: "t"}, el("b", {textContent: devName(d)}), chip), el("div", {className: "row"}, name), facts];
    if (live) body.push(
      el("div", {className: "row"},
        el("button", {className: "primary", textContent: "Set up…", onclick: () => wizard(d)}),
        el("button", {textContent: "Show the deck", onclick: () => api(`/api/device/${d.serial}/open`, {}).then(() => toast("Opened on the device"))}),
        el("button", {textContent: d.display_on ? "Stop second screen" : "Use as second screen", disabled: !!st.display_missing.length && !d.display_on,
          title: st.display_missing.join(", "), onclick: () => job(`/api/device/${d.serial}/display`, {on: !d.display_on}, "Second screen")}),
        d.changes ? el("button", {className: "danger", textContent: "Undo setup…", onclick: () => undoSetup(d)}) : null),
      st.display_missing.length ? el("div", {className: "note", textContent: "Second screen needs: " + st.display_missing.join(", ")}) : null);
    body.push(el("div", {className: "kv"},
      el("span", {textContent: "Orientation"}), sel({landscape: "Landscape", portrait: "Portrait", auto: "Turn with the device"}, d.orientation, v => set("orientation", v)),
      el("span", {textContent: "When plugged in"}), sel({true: "Show the deck", false: "Do nothing"}, d.autostart, v => set("autostart", v === "true")),
      el("span", {textContent: "Second screen"}), el("div", {className: "row"},
        sel({right: "right of", left: "left of", above: "above", below: "below"}, d.display.side, v => disp("side", v)),
        el("span", {className: "sub", style: "margin:0", textContent: "your screens"})),
      el("span", {textContent: "… resolution"}), sel({native: "Full (sharp)", half: "Half (smoother over USB 2)"}, d.display.resolution, v => disp("resolution", v)),
      el("span", {textContent: "… scale"}), sel({0: "Auto", 1: "1×", 1.25: "1.25×", 1.5: "1.5×", 2: "2×", 2.5: "2.5×", 3: "3×"}, d.display.scale, v => disp("scale", parseFloat(v))),
      el("span", {textContent: "… frame rate"}), sel({30: "30 fps", 60: "60 fps"}, d.display.fps, v => disp("fps", parseInt(v)))));
    if (!live) body.push(el("div", {className: "row"}, el("button", {className: "danger", textContent: "Forget this device",
      onclick: () => confirm(`Forget ${devName(d)}? Its own layout stays in the layout file.`) && api(`/api/device/${d.serial}/forget`, {}).then(refresh)})));
    return el("div", {className: "card"}, ...body);
  }

  // ── jobs: setup, undo, second screen ──
  async function job(path, data, title) {
    const r = await api(path, data);
    if (!r.job) return toast(r.error || "Didn't work", true);
    const log = el("div", {className: "log"}), close = el("button", {textContent: "Close", disabled: true, onclick: closeModal});
    modal(el("h2", {textContent: title, style: "margin:0"}), log, el("div", {className: "row"}, close));
    for (;;) {
      await new Promise(res => setTimeout(res, 600));
      const j = await api(`/api/job/${r.job}`);
      log.textContent = (j.log || []).join("\n"); log.scrollTop = 1e9;
      if (j.done) { close.disabled = false; close.className = j.ok ? "primary" : ""; break; }
    }
    refresh();
  }
  function modal(...kids) { $("modal").replaceChildren(el("div", {}, ...kids)); $("modal").hidden = false; }
  function closeModal() { $("modal").hidden = true; $("modal").replaceChildren(); }

  async function wizard(d) {
    const plan = await api(`/api/device/${d.serial}/setup-plan`);
    if (plan.error) return toast(plan.error, true);
    const checks = {};
    const cb = (label, checked, onchange) => { const i = el("input", {type: "checkbox", checked, onchange}); return [i, el("label", {}, i, el("span", {textContent: label}))]; };
    const step = (id, title, body, on = true) => {
      const [box, head] = cb(title, on, () => b.hidden = !box.checked);
      const b = el("div", {className: "body", hidden: !on}, ...body);
      checks[id] = box;
      return el("div", {className: "step"}, head, b);
    };
    // debloat
    const pk = new Map();
    const groups = plan.debloat.groups.map(g => {
      const items = g.items.map(it => { const [i, l] = cb(it.label, it.on && g.default); i.disabled = !it.on; pk.set(it.pkg, i);
        l.title = it.pkg; l.append(el("span", {className: "pkg", textContent: it.on ? it.pkg : it.pkg + " (already off)"})); return l; });
      const [all, head] = cb(g.label, g.default, () => items.forEach(l => { const i = l.querySelector("input"); if (!i.disabled) i.checked = all.checked; }));
      return el("div", {className: "grp"}, head, el("div", {className: "items"}, ...items));
    });
    const search = el("input", {placeholder: "Search the other apps …", oninput: () => {
      const q = search.value.toLowerCase();
      other.querySelectorAll("label").forEach(l => l.hidden = !l.textContent.toLowerCase().includes(q));
    }});
    const other = el("div", {className: "other"}, ...plan.debloat.other.map(o => { const [i, l] = cb(o.pkg + (o.user ? " (yours)" : ""), false); pk.set(o.pkg, i); return l; }));
    // power + display
    const opts = (table, defaults) => Object.entries(table).map(([k, v]) => { const [i, l] = cb(v, defaults[k] ?? true); i.dataset.k = k; return l; });
    const power = opts(plan.power, {});
    const timeout = el("select", {}, ...plan.timeouts.map(t => el("option", {value: t, textContent: t < 60 ? `${t} s` : `${t / 60} min`, selected: t === 30})));
    const bright = el("input", {type: "range", min: 1, max: 100, value: 40}), brightOn = el("input", {type: "checkbox"});
    const stay = el("select", {}, ...Object.entries(plan.stay_on).map(([k, v]) => el("option", {value: k, textContent: v})));
    const disp = {lock: cb(plan.display.lock, true), animations: cb(plan.display.animations, true), dark: cb(plan.display.dark, true)};
    const body = el("div", {style: "display:flex;flex-direction:column;gap:10px"},
      step("app", plan.steps.app, [el("div", {className: "sub", style: "margin:0", textContent: plan.apk ? "The app is downloaded and ready." :
        "The app is downloaded from GitHub first (no Android SDK needed)."})], !d.info.app),
      step("debloat", plan.steps.debloat, [el("div", {className: "sub", style: "margin:0",
        textContent: "Turned off with pm disable-user – nothing is uninstalled, “Undo setup” turns them on again. No root needed."}), ...groups,
        el("details", {}, el("summary", {textContent: `All other apps (${plan.debloat.other.length})`}), search, other)], !d.setup_done),
      step("power", plan.steps.power, power, !d.setup_done),
      step("display", plan.steps.display, [disp.lock[1],
        el("label", {}, el("span", {textContent: plan.display.timeout}), timeout),
        el("label", {}, brightOn, el("span", {textContent: plan.display.brightness}), bright),
        disp.animations[1], disp.dark[1],
        el("label", {}, el("span", {textContent: plan.display.stay_on}), stay)], !d.setup_done));
    const go = el("button", {className: "primary", textContent: "Set up", onclick: () => {
      const c = {};
      if (checks.app.checked) c.app = true;
      if (checks.debloat.checked) c.debloat = {packages: [...pk].filter(([, i]) => i.checked && !i.disabled).map(([p]) => p)};
      if (checks.power.checked) c.power = Object.fromEntries(power.map(l => { const i = l.querySelector("input"); return [i.dataset.k, i.checked]; }));
      if (checks.display.checked) c.display = {lock: disp.lock[0].checked, timeout: parseInt(timeout.value),
        brightness: brightOn.checked ? parseInt(bright.value) : null, animations: disp.animations[0].checked, dark: disp.dark[0].checked, stay_on: stay.value};
      if (!Object.keys(c).length) return toast("Pick at least one part", true);
      job(`/api/device/${d.serial}/setup`, {choices: c}, `Setting up ${devName(d)}`);
    }});
    modal(el("h2", {textContent: `Set up ${devName(d)}`, style: "margin:0"}),
      el("p", {className: "sub", style: "margin:0", textContent: "Pick what deckforge should do over USB. Everything is written down first, so it can be undone."}),
      body, el("div", {className: "row"}, go, el("button", {textContent: "Not now", onclick: closeModal})));
  }

  function undoSetup(d) {
    const [box, label] = (() => { const i = el("input", {type: "checkbox"}); return [i, el("label", {className: "row"}, i,
      el("span", {textContent: "Also turn on listed apps that were off before (e.g. from deckforge 1)"}))]; })();
    modal(el("h2", {textContent: `Undo the setup of ${devName(d)}`, style: "margin:0"}),
      el("p", {className: "sub", textContent: `Puts back ${d.changes} change(s): apps on again, settings as they were.`}), label,
      el("div", {className: "row"}, el("button", {className: "danger", textContent: "Undo", onclick: () =>
        job(`/api/device/${d.serial}/restore`, {everything: box.checked}, "Undo setup")}), el("button", {textContent: "Cancel", onclick: closeModal})));
  }

  // ── layout ──
  async function layout() {
    const r = await api("/api/layout");
    const devs = st.devices.map(d => ({serial: d.serial, name: devName(d)}));
    const box = el("div", {style: "position:absolute;inset:0"});
    $("main").replaceChildren(box);
    editor = DFEditor.open({mount: box, doc: r.doc, catalog: r.catalog, mode: "pc", look: look?.current, devices: devs,
      start: "*|landscape", stats: () => stats, api, prefs: () => ({}), save: doc => api("/api/layout", {doc})});
  }

  // ── look ──
  let lookSave = 0;
  async function lookPage() {
    look = await api("/api/look");
    const s = look.settings, cur = look.current;
    const put = (changes, now) => {
      Object.assign(s, changes);
      clearTimeout(lookSave);
      lookSave = setTimeout(async () => { look = {...look, ...(await api("/api/look", {settings: s}))}; wear(look.current); lookPage(); }, now ? 0 : 350);
    };
    const desk = look.desktop;
    const src = el("div", {className: "row"},
      el("label", {className: "row"}, el("input", {type: "radio", name: "src", checked: s.source === "desktop", onchange: () => put({source: "desktop"}, true)}),
        el("span", {textContent: desk ? `Like my desktop (${desk}: ${cur.source === desk ? cur.label : "–"})` : "Like my desktop (swayforge/hyprforge – not found)"})),
      el("label", {className: "row"}, el("input", {type: "radio", name: "src", checked: s.source === "theme", onchange: () => put({source: "theme"}, true)}),
        el("span", {textContent: "A theme I pick"})));
    const themes = el("div", {className: "themes"}, ...Object.entries(look.themes).map(([id, t]) => el("button", {
      className: "theme" + (s.source === "theme" && s.theme === id ? " on" : ""), onclick: () => put({source: "theme", theme: id}, true)},
      el("span", {textContent: t.label}), el("span", {className: "sw"}, ...["base", "surface", "accent", "accent2", "red", "green", "yellow", "blue"]
        .map(k => el("i", {style: `background:${t.colors[k]}`}))))));
    const auto = cur.layout ? `Auto (from the “${cur.layout}” bar layout: ${look.styles[cur.style]})` : `Auto (${look.styles[cur.style]})`;
    const styles = el("div", {className: "styles"}, ...[["auto", auto], ...Object.entries(look.styles)].map(([id, label]) => {
      const demo = el("div", {className: "demo st-" + (id === "auto" ? cur.style : id)},
        ...["play", "star", "settings"].map(n => el("div", {className: "tile btn"}, DF.ui(n, "★"))));
      return el("div", {className: "style" + (s.style === id ? " on" : ""), onclick: () => put({style: id}, true)}, demo, el("span", {textContent: label}));
    }));
    const colors = el("div", {className: "colors"}, ...look.keys.map(k => {
      const set = k in s.colors;
      return el("label", {}, el("input", {type: "color", value: cur.colors[k], onchange: e => put({colors: {...s.colors, [k]: e.target.value}})}),
        el("span", {className: set ? "set" : "", textContent: k}),
        set ? el("button", {textContent: "↺", title: "back to the theme's", onclick: e => { e.preventDefault(); const c = {...s.colors}; delete c[k]; put({colors: c}, true); }}) : null);
    }));
    const fontSel = el("select", {onchange: e => put({font: e.target.value}, true)}, el("option", {value: "", textContent: "Theme's font"}));
    api("/api/fonts").then(f => fontSel.append(...f.fonts.map(n => el("option", {value: n, textContent: n, selected: n === s.font}))));
    const slider = (k, min, max, step, value, unit) => {
      const out = el("span", {textContent: value + unit});
      return el("div", {className: "row"}, el("input", {type: "range", min, max, step, value, oninput: e => out.textContent = e.target.value + unit,
        onchange: e => put({[k]: parseFloat(e.target.value)})}), out);
    };
    const range = (min, max, step, value, unit, set, scale = 1) => {
      const fmt = v => (scale === 1 && step < 1 ? (+v).toFixed(2) : Math.round(v * scale)) + unit;
      const out = el("span", {textContent: fmt(value)});
      return el("div", {className: "row"}, el("input", {type: "range", min, max, step, value,
        oninput: e => out.textContent = fmt(e.target.value), onchange: e => set(parseFloat(e.target.value))}), out);
    };
    const tl = s.tiles, putT = ch => put({tiles: {...tl, ...ch}});
    const check = (label, on, set) => el("label", {className: "row"}, el("input", {type: "checkbox", checked: on, onchange: e => set(e.target.checked)}),
      el("span", {textContent: label}));
    const iconStyles = el("div", {className: "row"}, ...Object.entries(look.icon_styles).map(([id, label]) =>
      el("label", {className: "row"}, el("input", {type: "radio", name: "icons", checked: s.icons === id, onchange: () => put({icons: id}, true)}),
        el("span", {textContent: label}), el("span", {className: "iconDemo"}, ...(id === "line"
          ? ["gamepad-2", "globe", "terminal", "eighth-notes"].map(n => DF.setIcon(el("i", {className: "ic"}), "lucide:" + n))
          : ["🎮", "🌐", "⌨", "🎵"].map(x => el("i", {className: "ic", textContent: x})))))));
    // wallpaper
    const w = s.wallpaper, putW = (ch, now) => put({wallpaper: {...w, ...ch}}, now);
    const walls = el("div", {className: "walls"});
    const upWall = el("input", {type: "file", accept: "image/*", hidden: true, onchange: async e => {
      const f = e.target.files[0]; if (!f) return;
      toast("Uploading …");
      const r = await upload("/api/wallpaper/upload", f);
      if (r.error) return toast(r.error, true);
      look = {...look, ...r}; wear(look.current); lookPage();
    }});
    if (w.source !== "none") api("/api/wallpapers").then(r => {
      const files = w.source === "desktop" ? (r.desktop ? [r.desktop] : []) : r.files;
      walls.replaceChildren(...[...files.map(f => el("button", {className: "wall" + (w.source === "file" && w.file === f || w.source === "desktop" ? " on" : ""),
        title: f, style: `background-image:url("/api/image?path=${encodeURIComponent(f)}&t=${encodeURIComponent(token)}")`,
        onclick: () => w.source === "file" && putW({file: f}, true)})),
        w.source === "file" ? el("button", {className: "wall add", textContent: "+ Upload a picture", onclick: () => upWall.click()}) : null,
        !files.length ? el("p", {className: "sub", textContent: w.source === "desktop" ? "No wallpaper found from swayforge/hyprforge (or it is animated or a solid colour)."
          : `No pictures yet in ${r.folder} – upload one.`}) : null].filter(Boolean));
    });
    const wallBox = el("div", {}, el("div", {className: "row"}, ...Object.entries(look.wall_sources).map(([id, label]) =>
      el("label", {className: "row"}, el("input", {type: "radio", name: "wall", checked: w.source === id, onchange: () => putW({source: id}, true)}),
        el("span", {textContent: label})))), upWall,
      w.source !== "none" ? walls : null,
      w.source !== "none" ? el("div", {className: "kv", style: "margin-top:10px"},
        el("span", {textContent: "Darker"}), range(0, 90, 5, w.dim, " %", v => putW({dim: v})),
        el("span", {textContent: "Blur"}), range(0, 30, 1, w.blur, " px", v => putW({blur: v}))) : null,
      el("p", {className: "sub", style: "margin-top:8px", textContent: "Behind every page but Matrix – switch it per page in Layout (click an empty spot → page settings)."}));
    const prev = el("div", {className: "preview"}), grid = el("div", {className: "grid"});
    prev.append(grid);
    const ww = cur.wallpaper;
    if (ww.key) prev.style.background = `linear-gradient(rgba(0,0,0,${ww.dim / 100}),rgba(0,0,0,${ww.dim / 100})),url("/wallpaper?k=${encodeURIComponent(ww.key)}") center/cover`;
    $("main").replaceChildren(el("h1", {textContent: "Look"}),
      el("p", {className: "sub", textContent: "Colours, font and tile style of the deck. With swayforge or hyprforge it follows your desktop – " +
        "theme and bar layout – unless you pick something here."}),
      el("h2", {textContent: "Colours"}), src, s.source === "theme" || !desk ? themes : el("span"),
      el("h2", {textContent: "Tile style"}), styles,
      el("h2", {textContent: "Own colours"}), el("p", {className: "sub", textContent: "Change single colours on top of the theme; ↺ gives one back."}), colors,
      el("h2", {textContent: "Font and shape"}), el("div", {className: "kv"},
        el("span", {textContent: "Font"}), fontSel,
        el("span", {textContent: "Text size"}), slider("text_scale", 0.6, 2, 0.05, s.text_scale, "×"),
        el("span", {textContent: "Corners"}), el("div", {className: "row"},
          el("label", {className: "row"}, el("input", {type: "checkbox", checked: s.radius == null, onchange: e => put({radius: e.target.checked ? null : cur.radius}, true)}),
            el("span", {textContent: "like the theme"})),
          s.radius != null ? slider("radius", 0, 32, 1, s.radius, " px") : null),
        el("span", {textContent: "Gap between tiles"}), slider("gap", 0, 24, 1, s.gap, " px")),
      el("h2", {textContent: "Icons and labels"}), el("div", {className: "kv"},
        el("span", {textContent: "Icons"}), iconStyles,
        el("span", {textContent: "Text"}), el("select", {onchange: e => putT({label: e.target.value})},
          ...Object.entries(look.labels).map(([k, l]) => el("option", {value: k, textContent: l, selected: tl.label === k}))),
        el("span", {textContent: "Icon size"}), range(0.5, 1.8, 0.05, tl.icon_scale, " %", v => putT({icon_scale: v}), 100),
        el("span", {textContent: "Line width"}), range(1, 3, 0.25, tl.stroke, "", v => putT({stroke: v}), 1)),
      el("p", {className: "sub", style: "margin-top:8px", textContent: "Buttons get line icons by themselves – “✨ Icons” in Layout picks them for all buttons from their commands."}),
      el("h2", {textContent: "Tiles"}), el("div", {className: "kv"},
        el("span", {textContent: "See-through"}), range(0.15, 1, 0.05, tl.alpha, " % solid", v => putT({alpha: v}), 100),
        el("span", {textContent: "Border"}), el("div", {className: "row"},
          check("like the tile style", tl.border == null, on => putT({border: on ? null : 2})),
          tl.border != null ? range(0, 6, 1, tl.border, " px", v => putT({border: v})) : null),
        el("span", {textContent: "Extras"}), el("div", {className: "row"},
          check("Shadow", tl.shadow, on => putT({shadow: on})), check("Gloss", tl.gloss, on => putT({gloss: on})))),
      el("h2", {textContent: "Wallpaper"}), wallBox,
      el("h2", {textContent: "Preview"}), prev);
    const r = await api("/api/layout");
    const p = r.doc.profiles["*|landscape"];
    prev.className = "preview st-" + cur.style;
    const v = DF.render(grid, p, 0, {preview: true, prefs: () => ({}), api, media: () => {}, press: () => {}});
    if (stats) v.update(stats);
  }
  function wear(cur) { DF.applyLook(cur, document.body, "/font"); }

  // ── sounds (the soundboard) ──
  async function soundsPage() {
    const r = await api("/api/soundboard"), p = r.prefs;
    const put = async ch => {
      toast("Saving …");
      const x = await api("/api/soundboard", ch);
      if (x.log?.some(l => l.startsWith("✗"))) toast(x.log.join(" · "), true); else toast("Saved");
      soundsPage();
    };
    const cb = (k, label, hint) => el("label", {className: "row"}, el("input", {type: "checkbox", checked: p[k], onchange: e => put({[k]: e.target.checked})}),
      el("span", {textContent: label}), hint ? el("span", {className: "hint", textContent: hint}) : null);
    const vol = el("span", {textContent: p.soundboard_volume + " %"});
    const mics = el("select", {onchange: e => put({soundboard_source: e.target.value})},
      el("option", {value: "", textContent: `Automatic${r.real_mic ? ` (${r.real_mic})` : ""}`}),
      ...r.mics.map(m => el("option", {value: m.name, textContent: m.name, selected: p.soundboard_source === m.name})));
    const file = el("input", {type: "file", accept: "audio/*,.mp3,.ogg,.opus,.wav,.flac", multiple: true, hidden: true,
      onchange: e => add([...e.target.files])});
    async function add(files) {
      let ok = 0;
      for (const f of files) {
        toast(`Adding ${f.name} …`);
        const x = await upload("/api/sounds/upload", f);
        if (x.error) toast(`${f.name}: ${x.error}`, true); else ok++;
      }
      if (ok) toast(`${ok} sound(s) added`);
      soundsPage();
    }
    const list = el("div", {className: "soundlist"}, ...r.sounds.map(s => el("div", {className: "snd"},
      el("button", {title: "Play", onclick: () => api("/api/sound", {name: s.name}).then(x => x.ok || toast(x.error, true))}, DF.ui("play", "▶")),
      el("span", {className: "n", textContent: s.label}), el("span", {className: "sz", textContent: `${(s.size / 1048576).toFixed(1)} MB`}),
      el("button", {title: "Delete", className: "danger", onclick: () => confirm(`Delete “${s.label}”?`) &&
        api("/api/sounds/delete", {name: s.name}).then(soundsPage)}, DF.ui("trash", "🗑")))));
    const drop = el("div", {className: "drop", textContent: "Drop .mp3 / .ogg / .wav / .flac files here – or ", onclick: () => file.click()},
      el("button", {textContent: "pick files"}));
    drop.ondragover = e => { e.preventDefault(); drop.classList.add("on"); };
    drop.ondragleave = () => drop.classList.remove("on");
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove("on"); add([...e.dataTransfer.files]); };
    $("main").replaceChildren(el("h1", {textContent: "Sounds"}),
      el("p", {className: "sub", textContent: "The Soundboard page on your devices plays these. With “Into my microphone” Discord, games and calls " +
        "hear them too: deckforge makes a microphone of its own – deckforge-Mic, your microphone plus the sounds."}),
      r.missing.length ? el("div", {className: "note warn", textContent: `Missing: ${r.missing.join(", ")} – sudo dnf install pulseaudio-utils pipewire-utils`}) : el("span"),
      el("div", {className: "note", style: "margin-bottom:6px"}, r.active
        ? `✓ deckforge-Mic is on${r.real_mic ? ` – with your microphone ${r.real_mic}` : ""}.`
        : p.soundboard_mic ? "deckforge-Mic isn't running (see above)." : "deckforge-Mic is off – the sounds only play on this PC."),
      el("h2", {textContent: "Where the sounds go"}), el("div", {className: "kv"},
        el("span", {textContent: "Microphone"}), cb("soundboard_mic", "Into my microphone (deckforge-Mic)"),
        el("span"), cb("soundboard_default", "Make it the default microphone", "apps on “Default” take it; off gives your old one back"),
        el("span", {textContent: "Me"}), cb("soundboard_hear", "I hear them too (headphones recommended)"),
        el("span", {textContent: "Volume"}), el("div", {className: "row"}, el("input", {type: "range", min: 0, max: 150, step: 5, value: p.soundboard_volume,
          oninput: e => vol.textContent = e.target.value + " %", onchange: e => put({soundboard_volume: parseInt(e.target.value)})}), vol),
        el("span", {textContent: "My microphone"}), mics),
      el("p", {className: "sub", style: "margin-top:10px", textContent: "Discord: Settings → Voice & Video → Input device “Default” (or “deckforge-Mic”). " +
        "Turn noise suppression (Krisp) off, or it filters the sounds out."}),
      el("h2", {textContent: `Your sounds (${r.sounds.length})`}), drop, file, list,
      el("p", {className: "sub", style: "margin-top:8px", textContent: `Folder: ${r.folder} – files you put there show up too.`}));
  }

  // ── settings ──
  async function settings() {
    const r = await api("/api/prefs"), p = r.prefs;
    const put = ch => api("/api/prefs", {prefs: {...p, ...ch}}).then(x => { Object.assign(p, x.prefs); toast("Saved"); });
    const sel = (opts, v, fn) => el("select", {onchange: e => fn(e.target.value)},
      ...Object.entries(opts).map(([k, l]) => el("option", {value: k, textContent: l, selected: String(k) === String(v)})));
    $("main").replaceChildren(el("h1", {textContent: "Settings"}),
      el("h2", {textContent: "Screensaver"}), el("div", {className: "kv"},
        el("span", {textContent: "Shows"}), sel(r.savers, p.saver, v => put({saver: v})),
        el("span", {textContent: "After"}), sel({0: "never", 1: "1 min", 2: "2 min", 5: "5 min", 10: "10 min", 15: "15 min", 30: "30 min", 60: "1 hour"},
          p.saver_idle, v => put({saver_idle: parseInt(v)})),
        el("span", {textContent: "Matrix speed"}), sel({0.5: "0.5×", 1: "1×", 1.5: "1.5×", 2: "2×", 3: "3×"}, p.saver_speed, v => put({saver_speed: parseFloat(v)}))),
      el("h2", {textContent: "Deck"}), el("div", {className: "kv"},
        el("span", {textContent: "Clock"}), sel({true: "24 hours", false: "12 hours (am/pm)"}, p.clock24, v => put({clock24: v === "true"})),
        el("span", {textContent: "Burn-in protection"}), sel({true: "Move everything a pixel now and then", false: "Off"}, p.burnin, v => put({burnin: v === "true"}))),
      el("h2", {textContent: "Editing on the device"}),
      el("p", {className: "sub", textContent: "The ✎ on the device needs a PIN (the first one typed becomes it), because a button can run any command on this PC."}),
      el("button", {className: "danger", textContent: "Forget the PIN", onclick: () => confirm("Forget the PIN? The next one typed on a device becomes the new one.") &&
        api("/api/pin/reset", {}).then(() => toast("PIN forgotten"))}),
      el("h2", {textContent: "Updates"}), updates(),
      el("h2", {textContent: "About"}), el("div", {className: "kv"},
        el("span", {textContent: "Version"}), el("span", {textContent: st?.version || ""}),
        el("span", {textContent: "Session"}), el("span", {textContent: st?.wm || "not inside Sway/Hyprland – buttons and the second screen need it"}),
        el("span", {textContent: "Ports"}), el("span", {textContent: st ? `${st.ports.deck} (device, over USB) · ${st.ports.pc} (this app, never forwarded)` : ""}),
        el("span", {textContent: "Files"}), el("span", {textContent: "~/.config/deckforge/ (layout.json, look.json, prefs.json, devices/)"})),
      el("p", {className: "sub", style: "margin-top:14px", textContent: "deckforge is a proof of concept, written by Claude (AI). No warranty."}));
  }

  // ── updates (like swayforge: pull the source copy, run its install.sh, restart) ──
  let upd = null;
  function updateBadge() {
    const b = document.querySelector('#nav button[data-page="settings"]');
    b.textContent = "⚙ Settings" + (upd?.verdict === "update" ? "  ⬆" : "");
  }
  async function checkUpdate(force) {
    try { upd = await api("/api/update" + (force ? "?check=1" : "")); } catch (e) { return; }
    updateBadge();
    if (page === "settings" && $("upd")) $("upd").replaceWith(updates());
  }
  function updates() {
    const box = el("div", {id: "upd", className: "kv"});
    if (!upd) { box.append(el("span", {textContent: "Checking …"})); return box; }
    const i = upd.installed, have = i.commit ? `“${i.name}” · ${i.commit.slice(0, 7)}` + (i.date ? ` (${i.date})` : "") : i.version;
    const verdict = {current: ["ok", "✓ up to date"], update: ["warn", `⬆ new version: “${upd.remote_name}”`],
                     unknown: ["", "can't check (offline, git missing or not installed with install.sh)"],
                     unchecked: ["", "not checked yet"]}[upd.verdict] || ["", upd.verdict];
    box.append(el("span", {textContent: "Installed"}), el("span", {textContent: `deckforge ${i.version} ${have}`}),
      el("span", {textContent: "GitHub"}), el("span", {}, el("span", {className: "chip " + verdict[0], textContent: verdict[1]})),
      el("span"), el("div", {className: "row"},
        el("button", {className: upd.verdict === "update" ? "primary" : "", textContent: "Update now", onclick: runUpdate}),
        el("button", {textContent: "Check again", onclick: e => { e.target.disabled = true; checkUpdate(true); }}),
        upd.log ? el("button", {textContent: "Last update log", onclick: () => modal(el("h2", {textContent: "Last update", style: "margin:0"}),
          el("div", {className: "log", textContent: upd.log}), el("div", {className: "row"}, el("button", {textContent: "Close", onclick: closeModal})))}) : null),
      el("span"), el("p", {className: "sub", style: "margin:0",
        textContent: "Pulls the newest version into the folder you installed from (your own changes there go into git stash), " +
                     "installs it and restarts deckforge. Devices reload by themselves and get a newer app over USB."}));
    return box;
  }
  async function runUpdate() {
    if (editor?.isDirty() && !confirm("The layout has unsaved changes. Update anyway?")) return;
    const r = await api("/api/update", {});
    if (r.error) return toast(r.error, true);
    const log = el("div", {className: "log"}), close = el("button", {textContent: "Close", disabled: true, onclick: closeModal});
    const head = el("h2", {textContent: "Updating deckforge …", style: "margin:0"});
    modal(head, log, el("div", {className: "row"}, close));
    const before = st?.build;
    for (let i = 0; i < 600; i++) {                     // up to 10 minutes
      await new Promise(res => setTimeout(res, 1000));
      let u;
      try { u = await api("/api/update"); } catch (e) { continue; }   // the server restarts in between
      if (!u.log && !u.running && u.result == null) continue;
      log.textContent = u.log; log.scrollTop = 1e9;
      if (u.running || u.result == null) continue;
      if (u.result !== 0) { head.textContent = "The update didn't finish – the log says why"; close.disabled = false; return; }
      head.textContent = "Updated – reloading …";
      for (let k = 0; k < 30; k++) {                    // wait for the new server, then load its page
        await new Promise(res => setTimeout(res, 1000));
        try { const s = await api("/api/state"); if (s.build !== before) break; } catch (e) {}
      }
      return location.reload();
    }
    close.disabled = false;
  }

  // ── polling ──
  async function refresh() {
    try { st = await api("/api/state"); }
    catch (e) {
      if (e.message === "token") $("main").replaceChildren(el("div", {className: "note warn", textContent: "This window belongs to an older deckforge run – close it and open deckforge again."}));
      return;
    }
    if (refresh.build && st.build !== refresh.build && !editor?.isDirty() && $("modal").hidden) return location.reload();
    refresh.build = st.build;
    $("foot").textContent = `deckforge ${st.version}` + (st.wm ? ` · ${st.wm}` : "");
    if (page === "devices") devices();
    for (const d of st.devices)                         // a new device: offer the setup once
      if (d.status === "device" && !d.setup_done && !wizardShown.has(d.serial) && $("modal").hidden) {
        wizardShown.add(d.serial); if (page !== "layout") wizard(d);
      }
  }
  async function pollStats() {
    try { stats = await api("/api/stats"); DF.remember(stats); } catch (e) {}
  }

  (async () => {
    try { look = await api("/api/look"); wear(look.current); } catch (e) {}
    try {                                                 // line icons for the previews (the editor's picker too)
      const [ic, lay] = await Promise.all([api("/api/icons"), api("/api/layout")]);
      DF.addIcons(ic, lay.catalog?.emoji);
    } catch (e) {}
    await refresh(); pollStats();
    show("devices");
    checkUpdate(true);
    setInterval(() => checkUpdate(true), 6 * 3600 * 1000);
    setInterval(refresh, 3000);
    setInterval(() => !document.hidden && pollStats(), 2000);
  })();
})();
