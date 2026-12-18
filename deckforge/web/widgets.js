// deckforge – tiles: buttons and widgets, shared by the device page and the editors' preview.
"use strict";
const DF = (() => {
  const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids.filter(k => k != null));
    return e;
  };
  const css = name => getComputedStyle(document.documentElement).getPropertyValue("--" + name).trim();
  const dpr = () => window.devicePixelRatio || 1;

  // ── look ──────────────────────────────────────────────────────────
  let fontKey = "";
  // colour mixes the CSS uses as var(--mx-<a>-<b>-<percent>), computed here because older Android
  // WebViews can't mix colours in CSS; <b> may also be black, white or clear (transparent)
  const probe = document.createElement("canvas").getContext("2d");
  function rgba(c) {
    probe.fillStyle = "#000"; probe.fillStyle = c || "#000";
    const v = probe.fillStyle;                              // "#rrggbb" or "rgba(r, g, b, a)"
    if (v[0] === "#") return [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16)).concat(1);
    const n = v.match(/[\d.]+/g).map(Number);
    return [n[0], n[1], n[2], n.length > 3 ? n[3] : 1];
  }
  const MIX = /--mx-([a-z0-9]+)-([a-z0-9]+)-(\d+)/g;
  function setMixes(s) {
    const names = new Set();
    for (const sheet of document.styleSheets) {
      let rules = [];
      try { rules = sheet.cssRules; } catch (e) {}
      for (const r of rules) for (const m of r.cssText.matchAll(MIX)) names.add(m[0]);
    }
    const col = k => k === "black" ? [0, 0, 0, 1] : k === "white" ? [255, 255, 255, 1] : k === "clear" ? null : rgba(css(k));
    for (const name of names) {
      const [, a, b, p] = name.match(/--mx-([a-z0-9]+)-([a-z0-9]+)-(\d+)/), f = p / 100, A = col(a), B = col(b);
      const c = A.slice(0, 3).map((x, i) => Math.round(B ? x * f + B[i] * (1 - f) : x));
      const alpha = B ? A[3] * f + B[3] * (1 - f) : A[3] * f;
      s.setProperty(name, `rgba(${c.join(",")},${+alpha.toFixed(3)})`);
    }
  }

  // tile backgrounds as var(--t-<colour>): the colour with the tiles' transparency (over the wallpaper)
  function setTileColours(s, alpha) {
    const names = new Set();
    for (const sheet of document.styleSheets) {
      let rules = [];
      try { rules = sheet.cssRules; } catch (e) {}
      for (const r of rules) for (const m of r.cssText.matchAll(/--t-([a-z0-9-]+)/g)) names.add(m[1]);
    }
    for (const n of names) {
      const c = rgba(css(n));
      s.setProperty("--t-" + n, `rgba(${c.slice(0, 3).join(",")},${+(c[3] * alpha).toFixed(3)})`);
    }
  }

  // ── icons: Lucide line icons in the tile's colour, or the text/emoji itself ──
  const ICONS = {}, EMOJI = {};
  let iconStyle = "line";
  function addIcons(drawings, emoji) {
    for (const [k, v] of Object.entries(drawings || {})) ICONS[k] = Array.isArray(v) ? v[0] : v;
    Object.assign(EMOJI, emoji || {});
  }
  const iconName = icon => !icon ? "" : icon.startsWith("lucide:") ? icon.slice(7)
    : iconStyle === "line" ? EMOJI[icon.replace(/\ufe0f/g, "").trim()] || "" : "";
  const svg = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
  // fills an <i>: the line icon if there is one, else the text (a Lucide name without drawing: nothing)
  function setIcon(i, icon, text) {
    const n = iconName(icon);
    if (n && ICONS[n]) { i.innerHTML = svg(n); i.classList.add("svg"); }
    else { i.textContent = icon && !icon.startsWith("lucide:") ? icon : text || ""; i.classList.remove("svg"); }
    return i;
  }
  // a page's own icon (media buttons, volume …): line icon, or the emoji when emoji style is picked
  const ui = (name, emoji) => setIcon(el("i", {className: "ic"}), iconStyle === "line" && ICONS[name] ? "lucide:" + name : emoji);

  function applyLook(look, container, fontUrl) {
    const s = document.documentElement.style;
    for (const [k, v] of Object.entries(look.colors || {})) s.setProperty("--" + k, v);
    setMixes(s);
    const tl = look.tiles || {};
    iconStyle = look.icons || "line";
    s.setProperty("--is", tl.icon_scale || 1);
    s.setProperty("--stroke", tl.stroke || 2);
    s.setProperty("--bw", (tl.border ?? 2) + "px");
    for (const c of [...container.classList]) if (/^(lb-|tile-|bw-set)/.test(c)) container.classList.remove(c);
    container.classList.add("lb-" + (tl.label || "below"));
    if (tl.shadow) container.classList.add("tile-shadow");
    if (tl.gloss) container.classList.add("tile-gloss");
    if (tl.border != null) container.classList.add("bw-set");
    // form controls and scrollbars dark or light like the theme
    const bg = rgba(css("base"));
    s.setProperty("color-scheme", bg[0] * .299 + bg[1] * .587 + bg[2] * .114 < 128 ? "dark" : "light");
    for (const [k, v] of Object.entries(look.bevel || {})) s.setProperty("--bv-" + k, v);
    setTileColours(s, tl.alpha ?? 1);
    s.setProperty("--radius", (look.radius ?? 6) + "px");
    s.setProperty("--gap", (look.gap ?? 6) + "px");
    s.setProperty("--fs", look.text_scale || 1);
    for (const c of [...container.classList]) if (c.startsWith("st-")) container.classList.remove(c);
    container.classList.add("st-" + (look.style || "flat"));
    if (fontUrl && look.font && look.font !== fontKey) {
      fontKey = look.font;
      new FontFace("deckfont", `url(${fontUrl}?f=${encodeURIComponent(look.font)})`).load()
        .then(f => { document.fonts.add(f); s.setProperty("--font", "deckfont"); }).catch(() => {});
    }
  }
  const tileColor = (t, e) => { if (t.color) e.style.setProperty("--tc", t.color.startsWith("#") ? t.color : `var(--${t.color})`); };

  // ── shared data ───────────────────────────────────────────────────
  const hist = {cpu: [], gpu: [], net: []};
  function remember(d) {
    const push = (k, v) => { hist[k].push(v || 0); if (hist[k].length > 60) hist[k].shift(); };
    push("cpu", d.cpu?.load); push("gpu", d.gpu?.load); push("net", (d.net?.rx || 0) + (d.net?.tx || 0));
  }
  const gib = n => (n / 2 ** 30).toFixed(n < 100 * 2 ** 30 ? 1 : 0);
  const rate = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB/s" : Math.round((n || 0) / 1024) + " kB/s";
  const val = (v, unit) => v == null ? "–" : Math.round(v) + unit;
  const level = s => s ? Math.round(parseFloat((s.split(" ")[1] || "0")) * 100) : null;

  function fit(c) {
    const r = dpr(), w = c.clientWidth, h = c.clientHeight;
    if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
    const g = c.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0);
    return [g, w, h];
  }
  function graph(c, data, max) {
    if (!c.clientWidth) return;
    const [g, w, h] = fit(c);
    g.clearRect(0, 0, w, h);
    g.strokeStyle = getComputedStyle(c).getPropertyValue("--tc").trim() || css("accent");
    g.lineWidth = 2; g.beginPath();
    data.forEach((v, i) => g[i ? "lineTo" : "moveTo"](i / 59 * w, h - 1 - v / max * (h - 2)));
    g.stroke();
  }

  // ── matrix rain: every glyph redrawn from its age each frame, so nothing is left behind ──
  const CHARS = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789";
  const glyph = () => CHARS[Math.floor(Math.random() * CHARS.length)];
  class Rain {
    constructor(canvas, fs = 16) { this.c = canvas; this.fs = fs; this.cols = []; this.speed = 1; }
    reset() {
      if (!this.c.clientWidth) return;
      [this.g, this.w, this.h] = fit(this.c);
      this.rows = Math.ceil(this.h / this.fs) + 1;
      this.cols = Array.from({length: Math.max(1, Math.floor(this.w / this.fs))}, () => this.column(true));
    }
    column(first) {
      const len = 8 + Math.floor(Math.random() * 18);
      return {y: first ? Math.random() * this.rows * 1.3 - len : -Math.random() * 20, v: 0.5 + Math.random(), len,
              ch: Array.from({length: this.rows}, glyph)};
    }
    step(dt) {
      if (!this.g || this.c.clientWidth !== this.w || this.c.clientHeight !== this.h) this.reset();
      const g = this.g, fs = this.fs;
      if (!g) return;
      const body = css("accent"), head = css("text");
      g.globalAlpha = 1; g.fillStyle = "#000"; g.fillRect(0, 0, this.w, this.h);
      g.font = `${fs}px ${css("font") || "monospace"}, monospace`;
      this.cols.forEach((col, i) => {
        col.y += 14 * col.v * this.speed * dt;
        const top = Math.floor(col.y);
        if (top - col.len > this.rows) return Object.assign(col, this.column(false));
        for (let r = Math.max(0, top - col.len); r <= Math.min(this.rows - 1, top); r++) {
          if (Math.random() < 0.01) col.ch[r] = glyph();
          const age = top - r;
          g.globalAlpha = age ? Math.pow(1 - age / col.len, 1.5) : 1;
          g.fillStyle = age ? body : head;
          g.fillText(col.ch[r], i * fs, (r + 1) * fs);
        }
      });
      g.globalAlpha = 1;
    }
  }

  // ── cava: one stream for every visualizer on the page ──
  const cava = {subs: new Set(), bars: [], ctl: null, base: ""};
  async function cavaRun() {
    if (cava.ctl || !cava.subs.size) return;
    const ctl = cava.ctl = new AbortController();
    try {
      const r = await fetch(cava.base + "/api/cava", {signal: ctl.signal, headers: cava.headers || {}});
      const reader = r.body.getReader(), dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        const lines = (buf += dec.decode(value, {stream: true})).split("\n");
        buf = lines.pop();
        const last = lines.filter(Boolean).pop();
        if (last) cava.bars = last.split(";").filter(Boolean).map(Number);
      }
    } catch (e) {}
    if (cava.ctl === ctl) cava.ctl = null;
  }
  setInterval(() => !document.hidden && cavaRun(), 2000);          // cava died or the PC came back
  function cavaSub(on, fn) {
    on ? cava.subs.add(fn) : cava.subs.delete(fn);
    if (!cava.subs.size) { cava.ctl?.abort(); cava.ctl = null; } else cavaRun();
  }
  function drawBars(c, cur, target, mirror) {
    if (!c.clientWidth) return;
    const [g, w, h] = fit(c), n = target.length;
    g.fillStyle = "#000"; g.fillRect(0, 0, w, h);
    if (!n) return;
    const grad = g.createLinearGradient(0, h, 0, 0);
    grad.addColorStop(0, css("accent2")); grad.addColorStop(1, css("accent"));
    g.fillStyle = grad;
    const slot = w / n, gap = Math.max(1, slot * 0.2);
    for (let i = 0; i < n; i++) {
      const t = target[i] || 0, v = cur[i] ?? 0;
      cur[i] = t > v ? v + (t - v) * 0.6 : v + (t - v) * 0.2;      // quick rise, slow fall
      const bar = Math.max(1, cur[i] / 100 * (mirror ? h / 2 - 2 : h - 4));
      g.fillRect(i * slot + gap / 2, mirror ? h / 2 - bar : h - bar, slot - gap, mirror ? bar * 2 : bar);
    }
  }

  // ── widgets ───────────────────────────────────────────────────────
  // each: (tile, env) → {el, update?(stats), frame?(t, dt), destroy?()}
  const W = {};
  const box = (t, cls, ...kids) => { const e = el("div", {className: `tile w ${cls}`}, ...kids); tileColor(t, e); return e; };
  const head = (t, name) => el("h3", {textContent: t.label || name});

  W.clock = (t, env) => {
    const big = el("div", {className: "big"}), date = el("div", {className: "row"});
    const e = box(t, "clock", big, t.opts.date ? date : null);
    const tick = () => {
      const now = new Date(), h24 = env.prefs().clock24 !== false;
      big.textContent = now.toLocaleTimeString(h24 ? "en-GB" : "en-US",
        {hour: "2-digit", minute: "2-digit", second: t.opts.seconds ? "2-digit" : undefined, hour12: !h24});
      date.textContent = now.toLocaleDateString(undefined, {weekday: "short", day: "numeric", month: "short"});
    };
    tick(); const iv = setInterval(tick, 1000);
    return {el: e, destroy: () => clearInterval(iv)};
  };

  W.media = (t, env) => {
    const title = el("div", {className: "title"});
    const play = el("button", {}, ui("play", "▶"));
    const kids = [head(t, "Now playing"), title];
    if (t.opts.controls) {
      const b = (name, emoji, a) => el("button", {onclick: ev => { ev.stopPropagation(); env.media(a); }}, ui(name, emoji));
      kids.push(el("div", {className: "ctl"}, b("skip-back", "⏮", "prev"),
        Object.assign(play, {onclick: ev => { ev.stopPropagation(); env.media("play"); }}), b("skip-forward", "⏭", "next")));
    }
    let was = null;
    return {el: box(t, "media", ...kids), update: d => {
      title.textContent = d.media ? "♫ " + d.media : "nothing playing";
      if (was !== !!d.playing) { was = !!d.playing; play.replaceChildren(d.playing ? ui("pause", "⏸") : ui("play", "▶")); }
    }};
  };

  // drag on a tile to set a level 0–100 (along its longer side); a tap without dragging is `tap`
  function dragLevel(e, get, set, tap) {
    let start = null;
    const at = ev => {
      const r = e.getBoundingClientRect(), wide = r.width > r.height * 1.2;
      const f = wide ? (ev.clientX - r.left) / r.width : 1 - (ev.clientY - r.top) / r.height;
      return Math.round(Math.min(1, Math.max(0, f)) * 100);
    };
    let last = 0, pending = null;
    const send = (v, now) => {
      pending = v;
      if (now || Date.now() - last > 90) { last = Date.now(); set(pending, true); pending = null; }
    };
    e.addEventListener("pointerdown", ev => {              // not a page swipe
      ev.stopPropagation(); start = {x: ev.clientX, y: ev.clientY, moved: false}; e.setPointerCapture(ev.pointerId);
    });
    e.addEventListener("pointermove", ev => {
      if (!start) return;
      if (!start.moved && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 10) return;
      start.moved = true; e.classList.add("dragging");
      const v = at(ev); set(v, false); send(v);
    });
    const end = ev => {
      if (!start) return;
      const s = start; start = null; e.classList.remove("dragging");
      if (s.moved) send(at(ev), true); else if (ev.type === "pointerup" && tap) tap();
    };
    e.addEventListener("pointerup", end);
    e.addEventListener("pointercancel", end);
    return () => !!start?.moved;
  }

  const sound = (t, env, key, icon, mutedIcon, action, target) => {
    const ic = el("span", {className: "icw"}), lv = el("div", {className: "lb"}), fill = el("b", {className: "lvl"});
    const e = box(t, "sound btn", fill, ic, lv);
    let cur = 0, shown = "";
    const show = (l, muted) => {
      fill.style.height = (l || 0) + "%";
      lv.textContent = t.label || (l == null ? "–" : l + " %");
      const want = muted ? mutedIcon : icon;
      if (shown !== want) { shown = want; ic.replaceChildren(ui(...want)); }
    };
    const dragging = env.preview ? () => false
      : dragLevel(e, () => cur, (v, send) => { cur = v; show(v, false); if (send) env.volume?.(target, v); }, () => env.media(action));
    show(null, false);
    return {el: e, update: d => {
      if (dragging()) return;
      const s = d[key] || "", muted = s.includes("MUTED");
      e.classList.toggle("muted", muted);
      cur = level(s) ?? cur;
      show(level(s), muted);
    }};
  };
  W.volume = (t, env) => sound(t, env, "volume", ["volume-2", "🔊"], ["volume-x", "🔇"], "mute", "output");
  W.mic = (t, env) => sound(t, env, "mic", ["mic", "🎙"], ["mic-off", "🚫"], "mic", "mic");

  // a big volume slider: output, microphone or the soundboard
  W.slider = (t, env) => {
    const target = t.opts.target || "output";
    const names = {output: ["Volume", "volume-2", "🔊"], mic: ["Microphone", "mic", "🎙"], soundboard: ["Soundboard", "audio-lines", "🎵"]};
    const [name, iname, emoji] = names[target] || names.output;
    const fill = el("b"), val = el("span", {className: "v"});
    const e = box(t, "slider btn", el("div", {className: "track"}, fill), el("div", {className: "lbl"}, ui(iname, emoji),
      el("span", {textContent: t.label || name}), val));
    let cur = 0;
    const show = v => { fill.style.setProperty("--f", (v || 0) + "%"); val.textContent = v == null ? "–" : v + " %"; };
    const dragging = env.preview ? () => false
      : dragLevel(e, () => cur, (v, send) => { cur = v; show(v); if (send) env.volume?.(target, v); });
    show(null);
    const size = () => e.classList.toggle("vert", e.clientHeight > e.clientWidth * 1.2);
    return {el: e, size, update: d => {
      size();
      if (dragging()) return;
      const v = target === "soundboard" ? d.soundboard : level(d[target === "mic" ? "mic" : "volume"]);
      if (v != null) { cur = v; show(Math.min(100, v)); }
    }};
  };

  // the soundboard: every sound of the sounds folder as a button
  W.sounds = (t, env) => {
    const list = el("div", {className: "pads"}), e = box(t, "sounds", list);
    e.style.setProperty("--ps", t.opts.size || 1);
    let names = "";
    const fill = items => {
      const key = items.map(s => s.name).join("/");
      if (key === names) return;
      names = key;
      if (!items.length) {
        list.replaceChildren(el("div", {className: "empty", textContent: "No sounds yet – add some in the deckforge app (Sounds)"}));
        return;
      }
      list.replaceChildren(...items.map(s => el("button", {className: "pad", title: s.label, onclick: ev => {
        ev.stopPropagation();
        const b = ev.currentTarget; b.classList.add("down"); setTimeout(() => b.classList.remove("down"), 200);
        env.sound?.(s.name);
      }}, ui("audio-lines", "🎵"), el("span", {textContent: s.label}))));
      layout();
    };
    const layout = () => {                                    // columns so that the pads are about square
      const n = list.children.length || 1, w = e.clientWidth || 300, h = e.clientHeight || 200;
      list.style.setProperty("--cols", Math.max(1, Math.min(n, Math.round(Math.sqrt(n * w / h)))));
    };
    const load = () => env.api("/api/sounds").then(r => fill(r.sounds || [])).catch(() => {});
    load(); const iv = setInterval(() => !document.hidden && load(), 8000);
    return {el: e, size: layout, destroy: () => clearInterval(iv)};
  };

  W.cpu = t => {
    const big = el("div", {className: "big"}), r1 = el("div", {className: "row"}), cores = el("div", {className: "cores"});
    const cv = t.opts.graph ? el("canvas") : null;
    return {el: box(t, "cpu", head(t, "CPU"), big, r1, cv, t.opts.cores ? cores : null), update: d => {
      big.textContent = val(d.cpu.load, " %");
      r1.replaceChildren(el("span", {textContent: val(d.cpu.temp, " °C"), className: d.cpu.temp >= 85 ? "hot" : ""}),
                         el("span", {textContent: d.cpu.ghz + " GHz"}));
      if (t.opts.cores) cores.replaceChildren(...d.cpu.cores.map(v => { const b = el("b"); b.style.height = v + "%"; return b; }));
      if (cv) graph(cv, hist.cpu, 100);
    }};
  };
  W.gpu = t => {
    const big = el("div", {className: "big"}), r1 = el("div", {className: "row"}), r2 = el("div", {className: "row"});
    const vram = el("div", {className: "row", hidden: true}), bar = el("b", {style: "width:0"});
    const vbar = el("div", {className: "bar", hidden: true}, bar), cv = t.opts.graph ? el("canvas") : null;
    return {el: box(t, "gpu", head(t, "GPU"), big, r1, r2, vram, vbar, cv), update: d => {
      const g = d.gpu || {};
      big.textContent = val(g.load, " %");
      r1.replaceChildren(el("span", {textContent: val(g.temp, " °C"), className: g.temp >= 85 ? "hot" : ""}),
                         el("span", {textContent: "hotspot " + val(g.hotspot, " °C")}));
      r2.replaceChildren(el("span", {textContent: val(g.power, " W")}), el("span", {textContent: val(g.fan, " rpm")}));
      vram.hidden = vbar.hidden = !g.vram_total;
      if (g.vram_total) {
        vram.replaceChildren(el("span", {textContent: "VRAM"}), el("span", {textContent: `${gib(g.vram_used)} / ${gib(g.vram_total)} GiB`}));
        bar.style.width = g.vram_used / g.vram_total * 100 + "%";
      }
      if (cv) graph(cv, hist.gpu, 100);
    }};
  };
  W.ram = t => {
    const big = el("div", {className: "big"}), row = el("div", {className: "row"}), bar = el("b");
    return {el: box(t, "ram", head(t, "Memory"), big, row, el("div", {className: "bar"}, bar)), update: d => {
      big.textContent = Math.round(d.ram.used / d.ram.total * 100) + " %";
      row.textContent = `${gib(d.ram.used)} / ${gib(d.ram.total)} GiB`;
      bar.style.width = d.ram.used / d.ram.total * 100 + "%";
    }};
  };
  W.disks = t => {
    const list = el("div", {style: "display:flex;flex-direction:column;gap:.3em;overflow:hidden;flex:1;min-height:0"});
    return {el: box(t, "disks", head(t, "Disks"), list), update: d => {
      list.replaceChildren(...d.disks.map(k => el("div", {},
        el("div", {className: "row"}, el("span", {textContent: k.name}), el("span", {textContent: gib(k.total - k.used) + " GiB free"})),
        el("div", {className: "bar"}, el("b", {style: `width:${k.used / k.total * 100}%`})))));
    }};
  };
  W.net = t => {
    const row = el("div", {className: "row"}), cv = t.opts.graph ? el("canvas") : null;
    return {el: box(t, "net", head(t, "Network"), row, cv), update: d => {
      row.replaceChildren(el("span", {textContent: "↓ " + rate(d.net.rx)}), el("span", {textContent: "↑ " + rate(d.net.tx)}));
      if (cv) graph(cv, hist.net, Math.max(102400, ...hist.net));
    }};
  };

  W.btop = (t, env) => {
    const pre = el("pre"), e = box(t, "full term", pre);
    if (env.preview) { pre.textContent = "  btop"; pre.style.color = "var(--subtext)"; return {el: e}; }
    let busy = false;
    const poll = async () => {
      if (busy || document.hidden || !e.isConnected || !e.clientWidth) return;
      busy = true;
      // monospace glyphs ≈ 0.6em wide; btop refuses fewer than 24 rows, so the font shrinks to get 26
      const line = 1.15, size = Math.min(e.clientWidth / (100 * 0.6), e.clientHeight / (26 * line));
      pre.style.fontSize = size + "px";
      const cols = Math.floor(e.clientWidth / (size * 0.6)), rows = Math.floor(e.clientHeight / (size * line));
      try { pre.innerHTML = (await env.api(`/api/term/btop?cols=${cols}&rows=${rows}`)).html; } catch (err) {}
      busy = false;
    };
    poll(); const iv = setInterval(poll, 2000);
    return {el: e, destroy: () => clearInterval(iv)};
  };

  W.matrix = (t, env) => {
    const c = el("canvas"), e = box(t, "full", c), rain = new Rain(c);
    rain.speed = t.opts.speed || 1;
    let acc = 0;
    return {el: e, frame: (_, dt) => {                              // 30 fps is plenty for rain
      acc += dt; if (acc < 0.033) return;
      rain.step(Math.min(acc, 0.1)); acc = 0;
    }, size: () => rain.reset()};
  };

  W.visualizer = (t, env) => {
    const c = el("canvas"), e = box(t, "full", c), cur = [];
    const fake = () => Array.from({length: 48}, (_, i) => 50 + 40 * Math.sin(Date.now() / 400 + i / 3));
    const sub = () => {};
    if (!env.preview) cavaSub(true, sub);
    return {el: e, frame: () => drawBars(c, cur, env.preview ? fake() : cava.bars, t.opts.mirror),
            destroy: () => cavaSub(false, sub)};
  };

  W.text = t => {
    const e = box(t, "text", el("div", {textContent: t.opts.text || t.label || ""}));
    e.style.fontSize = `calc(var(--u) * ${0.16 * (t.opts.size || 1)} * var(--fs))`;
    return {el: e};
  };

  // ── a tile of any kind ────────────────────────────────────────────
  // each tile's size in px as --cw/--ch for the CSS (older WebViews have no container query units)
  const sizes = typeof ResizeObserver === "function" ? new ResizeObserver(es => {
    for (const e of es) {
      e.target.style.setProperty("--cw", e.contentRect.width + "px");
      e.target.style.setProperty("--ch", e.contentRect.height + "px");
    }
  }) : null;

  function make(t, env) {
    let w;
    if (t.kind === "widget" && W[t.widget]) w = W[t.widget](t, env);
    else if (t.kind === "widget") w = {el: box(t, "text", el("div", {textContent: t.widget}))};
    else {
      const e = el("div", {className: "tile btn" + (t.w > 1 || t.h > 1 ? " wide" : "")},
        t.icon ? setIcon(el("i", {className: "ic"}), t.icon) : null,
        t.label ? el("div", {className: "lb", textContent: t.label}) : null);
      tileColor(t, e);
      e.onclick = () => env.press(t, e);
      w = {el: e};
    }
    Object.assign(w.el.style, {gridColumn: `${t.x + 1} / span ${t.w}`, gridRow: `${t.y + 1} / span ${t.h}`});
    w.el.dataset.id = t.id;
    if (sizes) sizes.observe(w.el);
    return w;
  }

  // one frame loop for everything that moves
  const movers = new Set();
  let last = 0;
  function loop(ts) {
    requestAnimationFrame(loop);
    const dt = Math.min((ts - last) / 1000, 0.1); last = ts;
    if (document.hidden) return;
    for (const m of movers) if (m.el.isConnected) m.frame(ts, dt); else movers.delete(m);
  }
  requestAnimationFrame(loop);

  // a page of tiles into `grid`; returns {update(stats), destroy()}
  function render(grid, profile, page, env) {
    for (const w of grid._df || []) { w.destroy?.(); if (sizes) sizes.unobserve(w.el); }
    grid.style.gridTemplateColumns = `repeat(${profile.cols}, minmax(0, 1fr))`;
    grid.style.gridTemplateRows = `repeat(${profile.rows}, minmax(0, 1fr))`;
    const ws = (profile.pages[page]?.tiles || []).map(t => make(t, env));
    grid.replaceChildren(...ws.map(w => w.el));
    grid._df = ws;
    ws.filter(w => w.frame).forEach(w => movers.add(w));
    const unit = () => {
      const gap = parseFloat(css("gap")) || 6, r = grid.getBoundingClientRect();
      const cw = (r.width - gap * (profile.cols - 1)) / profile.cols, ch = (r.height - gap * (profile.rows - 1)) / profile.rows;
      grid.style.setProperty("--u", Math.max(24, Math.min(cw * 1.25, ch)) + "px");
      ws.forEach(w => w.size?.());
    };
    unit();
    if (!grid._ro) { grid._ro = new ResizeObserver(() => grid._unit?.()); grid._ro.observe(grid); }
    grid._unit = unit;
    return {
      update: d => { for (const w of ws) try { w.update?.(d); } catch (e) {} },
      destroy: () => { ws.forEach(w => { w.destroy?.(); movers.delete(w); if (sizes) sizes.unobserve(w.el); }); grid._df = []; },
    };
  }

  return {el, applyLook, render, remember, Rain, cava, cavaSub, drawBars, hist, fit, css,
          ICONS, EMOJI, addIcons, setIcon, iconName, ui, svg};
})();
