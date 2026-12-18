// deckforge – the page on the phone/tablet.
"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const {el} = DF;
  const q = new URLSearchParams(location.search);
  const device = q.get("device") || "*";
  // the deckforge app injects `deck`; in a plain browser that name could be an element
  const bridge = typeof window.deck?.awake === "function" ? window.deck : null;
  const post = (path, body) => fetch(path, {method: "POST", headers: {"X-Deckforge": "1", "Content-Type": "application/json"},
                                            body: JSON.stringify(body || {})});
  // a timeout by hand: older Android WebViews (before Chrome 103) can't make one from AbortSignal
  const getJSON = async path => {
    const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 6000);
    try { return await (await fetch(path, {signal: ctl.signal})).json(); } finally { clearTimeout(timer); }
  };

  let cfg = null, page = 0, view = null, online = true, wake = null, rev = null, lookKey = "";
  const orient = () => innerHeight > innerWidth ? "portrait" : "landscape";
  let lastOrient = orient();

  // ── env for the tiles ──
  const env = {
    preview: false,
    prefs: () => cfg?.prefs || {},
    api: getJSON,
    media: a => post("/api/media/" + a).then(poll),
    volume: (target, value) => post("/api/volume", {target, value}),
    sound: name => post("/api/sound", {name}),
    press: async (t, e) => {
      const a = t.action;
      if (a.type === "page") return showPage(parseInt(a.value));
      if (a.type === "screensaver") return saver(true);
      e.classList.add("down"); setTimeout(() => e.classList.remove("down"), 150);
      try {
        const r = await post("/api/press", {key: cfg.key, page, id: t.id, device});
        if (!r.ok) throw new Error();
      } catch (err) { e.classList.remove("fail"); void e.offsetWidth; e.classList.add("fail"); }
      if (a.type === "media") poll();
    },
  };

  // ── layout ──
  async function load() {
    cfg = await getJSON(`/api/deck?device=${encodeURIComponent(device)}&o=${orient()}`);
    DF.addIcons(cfg.icons, cfg.emoji);
    DF.applyLook(cfg.look, document.body, "/font");
    lookKey = JSON.stringify(cfg.look);
    const p = cfg.profile;
    $("app").className = "nav-" + p.nav;
    page = Math.min(parseInt(sessionStorage.getItem("page:" + cfg.key) || "0"), p.pages.length - 1);
    drawNav(); showPage(page);
  }

  function drawNav() {
    const p = cfg.profile;
    const kids = p.pages.map((pg, i) => el("button", {textContent: pg.name, className: i === page ? "on" : "", onclick: () => showPage(i)}));
    if (p.clock) kids.push(el("span", {className: "clock", id: "navClock"}));
    kids.push(el("button", {className: "tool", title: "Edit", onclick: openLock}, DF.ui("pencil", "✎")));
    if (!bridge) kids.push(el("button", {className: "tool", title: "Fullscreen", onclick: () => {
      document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {});
      keepAwake();
    }}, DF.ui("maximize", "⛶")));
    $("nav").replaceChildren(...kids);
    tick();
  }

  function showPage(i) {
    if (!cfg || !(i >= 0 && i < cfg.profile.pages.length)) return;
    page = i; sessionStorage.setItem("page:" + cfg.key, String(i));
    [...$("nav").querySelectorAll("button:not(.tool)")].forEach((b, j) => b.classList.toggle("on", j === i));
    view?.destroy();
    view = DF.render($("grid"), cfg.profile, i, env);
    if (last) view.update(last);
    wallpaper();
  }

  // the wallpaper (Look → Wallpaper), on every page that wants it – not behind Matrix
  function wallpaper() {
    const w = cfg?.look.wallpaper || {}, on = !!w.key && cfg.profile.pages[page]?.wallpaper !== false;
    $("wall").hidden = !on;
    if (!on) return;
    const img = $("wall").firstElementChild, url = "/wallpaper?k=" + encodeURIComponent(w.key);
    if (img.dataset.url !== url) { img.dataset.url = url; img.style.backgroundImage = `url("${url}")`; }
    $("wall").style.setProperty("--wb", (w.blur || 0) + "px");
    $("wall").style.setProperty("--wd", (w.dim ?? 35) / 100);
  }

  // swipe left/right between pages (also with the bar hidden)
  let sx = null, sy = 0;
  $("grid").addEventListener("pointerdown", e => { sx = e.clientX; sy = e.clientY; });
  $("grid").addEventListener("pointerup", e => {
    if (sx == null) return;
    const dx = e.clientX - sx, dy = e.clientY - sy; sx = null;
    if (Math.abs(dx) > Math.max(90, innerWidth * 0.18) && Math.abs(dy) < Math.abs(dx) / 2 && cfg)
      showPage((page + (dx < 0 ? 1 : -1) + cfg.profile.pages.length) % cfg.profile.pages.length);
  });

  // ── stats, look, layout changes ──
  let last = null, build = "";
  async function poll() {
    try {
      const d = await getJSON(`/api/stats?device=${encodeURIComponent(device)}`);
      if (build && d.build && d.build !== build) return location.reload();   // deckforge was updated
      build = d.build; last = d; DF.remember(d);
      if (!online) { online = true; $("offline").style.display = "none"; await load(); }
      if (rev !== null && d.rev !== rev && $("editor").hidden) await load();
      rev = d.rev;
      const lk = JSON.stringify(d.look);
      if (lk !== lookKey) { lookKey = lk; cfg.look = d.look; DF.applyLook(d.look, document.body, "/font"); view?.destroy(); showPage(page); }
      $("banner").hidden = !d.display;
      view?.update(d);
      keepAwake();
    } catch (e) {
      online = false; wake?.release(); bridge?.awake(false);
      $("offline").style.display = "flex";
    }
  }
  $("dispOff").onclick = () => post("/api/display/off", {device}).then(poll);

  // ── the screen stays on only while the PC answers ──
  async function keepAwake() {
    if (bridge) return bridge.awake(online);
    if (!online || document.hidden || (wake && !wake.released)) return;
    try { wake = await navigator.wakeLock.request("screen"); } catch (e) {}
  }
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && keepAwake());

  // ── screensaver ──
  let saverOn = false, lastTouch = performance.now(), saverRain = null, saverBars = [], saverSub = null;
  function saver(on) {
    const kind = cfg?.prefs.saver || "matrix";
    saverOn = on; $("saver").hidden = !on; lastTouch = performance.now();
    $("saverCanvas").hidden = !(kind === "matrix" || kind === "visualizer");
    $("saverClock").hidden = kind !== "clock";
    if (saverSub) { DF.cavaSub(false, saverSub); saverSub = null; }
    if (on && kind === "matrix") { saverRain = new DF.Rain($("saverCanvas")); saverRain.speed = cfg.prefs.saver_speed || 1; saverRain.reset(); }
    if (on && kind === "visualizer") { saverSub = () => {}; DF.cavaSub(true, saverSub); }
    if (on) keepAwake();
  }
  $("saver").onclick = () => saver(false);
  ["pointerdown", "keydown"].forEach(t => addEventListener(t, () => lastTouch = performance.now(), true));
  setInterval(() => {
    const min = cfg?.prefs.saver_idle;
    if (!saverOn && min && online && !document.hidden && $("editor").hidden && performance.now() - lastTouch > min * 60000) saver(true);
  }, 5000);
  let lt = 0;
  (function frame(t) {
    requestAnimationFrame(frame);
    const dt = Math.min((t - lt) / 1000, 0.1); lt = t;
    if (!saverOn || document.hidden) return;
    const kind = cfg.prefs.saver;
    if (kind === "matrix" && saverRain) saverRain.step(dt);
    if (kind === "visualizer") DF.drawBars($("saverCanvas"), saverBars, DF.cava.bars, false);
  })(0);

  // ── clock, burn-in, orientation ──
  function tick() {
    const h24 = cfg?.prefs.clock24 !== false, now = new Date();
    const s = now.toLocaleTimeString(h24 ? "en-GB" : "en-US", {hour: "2-digit", minute: "2-digit", hour12: !h24});
    const nc = $("navClock"); if (nc) nc.textContent = s;
    if (saverOn) $("saverClock").textContent = s;
  }
  let shift = 0;
  setInterval(() => {                                     // AMOLED: move everything a pixel now and then
    if (!cfg?.prefs.burnin) return;
    shift = (shift + 1) % 4;
    document.body.style.transform = `translate(${[0, 1, 1, 0][shift]}px,${[0, 0, 1, 1][shift]}px)`;
  }, 120000);
  addEventListener("resize", () => { if (orient() !== lastOrient) { lastOrient = orient(); load(); } });

  // ── editing on the device (PIN, because a button can run any command on the PC) ──
  function closeEditor() { $("editor").hidden = true; $("editor").replaceChildren(); load(); }
  function openLock() {
    let pin = "";
    const info = el("div", {className: "ed-padinfo", textContent: cfg.pin ? "Enter the PIN" : "Choose a PIN (4–8 digits)"});
    const dots = el("div", {className: "ed-dots"});
    const draw = () => dots.textContent = "●".repeat(pin.length);
    const keys = [..."123456789", "⌫", "0", "OK"].map(k => el("button", {textContent: k, onclick: async () => {
      if (k === "⌫") pin = pin.slice(0, -1);
      else if (k === "OK") {
        const r = await post("/api/edit/login", {pin}); const d = await r.json();
        if (d.token) return openEditor(d.token);
        info.textContent = {wrong: "Wrong PIN", wait: "Too many tries – wait a minute", format: "4–8 digits"}[d.why] || "Error";
        pin = "";
      } else if (pin.length < 8) pin += k;
      draw();
    }}));
    $("editor").replaceChildren(el("div", {className: "ed-lock df"},
      el("div", {className: "ed-lockhead"}, el("b", {textContent: "Edit the deck"}), el("button", {textContent: "Cancel", onclick: closeEditor})),
      info, dots, el("div", {className: "ed-pad"}, ...keys)));
    $("editor").hidden = false;
  }
  async function openEditor(token) {
    const d = await getJSON(`/api/edit/doc?token=${token}`);
    if (d.error) return openLock();
    DFEditor.open({
      mount: $("editor"), doc: d.doc, catalog: d.catalog, mode: "device", look: cfg.look,
      start: cfg.key, devices: device === "*" ? [] : [{serial: device, name: cfg.device.name || "This device"}],
      stats: () => last, api: getJSON, prefs: () => cfg.prefs,
      save: async doc => { const r = await post("/api/edit/save", {token, doc}); return r.json(); },
      close: closeEditor,
    });
  }

  load().then(poll).catch(() => { online = false; $("offline").style.display = "flex"; });
  setInterval(() => !document.hidden && poll(), 2000);
  setInterval(tick, 5000);
})();
