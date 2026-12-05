// NEXORA console shell: router, status bar, hints, notifications, quick menu.
import { api, auth, fmtBytes, fmtDuration } from "./api.js";
import { activate, focus, focused, move, setRoot, focusFirst } from "./focus.js";
import { icon } from "./icons.js";
import { configure, connectedPads, onAction, start as startInput } from "./input.js";
import { setLang, t } from "./i18n.js";
import { bar, btn, closeModal, errorToast, h, modalBack, openModal, pinPad, toast, topModal, confirmDialog } from "./ui.js";

const VIEWS = {
  home: () => import("./views/home.js"),
  games: () => import("./views/games.js"),
  cloud: () => import("./views/cloud.js"),
  moonlight: () => import("./views/moonlight.js"),
  store: () => import("./views/store.js"),
  settings: () => import("./views/settings.js"),
  admin: () => import("./views/admin.js"),
  setup: () => import("./views/setup.js"),
  install: () => import("./views/install.js"),
};

export const app = {
  settings: null,
  me: null,
  overview: null,
  stack: [],
  view: null,
  lastNotification: 0,

  async go(name, params = {}, { replace = false } = {}) {
    if (replace) this.stack.pop();
    this.stack.push({ name, params });
    await this.render();
  },

  async back() {
    if (this.view && this.view.onBack && (await this.view.onBack()) === true) return;
    if (this.stack.length > 1) { this.stack.pop(); await this.render(); }
  },

  async home() { this.stack = []; await this.go("home"); },

  async refresh() { await this.render(true); },

  async render(keepFocus = false) {
    const { name, params } = this.stack[this.stack.length - 1];
    const root = document.getElementById("view");
    const focusedIndex = keepFocus ? [...root.querySelectorAll("[data-focus]")].indexOf(focused()) : -1;
    if (this.view && this.view.destroy) this.view.destroy();
    let view;
    try {
      const mod = await VIEWS[name]();
      view = await mod.default({ app: this, params });
    } catch (e) {
      console.error(e);
      errorToast(e, "Impossible d'afficher la page");
      if (name !== "home") return this.home();
      view = { el: h("div", { class: "empty" }, h("h2", {}, "Service indisponible"), h("p", {}, e.message)) };
    }
    this.view = view;
    root.innerHTML = "";
    view.el.classList.add("view-enter");
    root.append(view.el);
    setRoot(root);
    const items = root.querySelectorAll("[data-focus]");
    if (focusedIndex >= 0 && items[focusedIndex]) focus(items[focusedIndex]);
    else focusFirst(root);
    renderHints(view.hints);
    requestAnimationFrame(() => root.querySelectorAll(".scroll").forEach(updateScrollHints));
  },

  /** Make sure administration is unlocked (Y). Returns true when allowed. */
  async requireAdmin() {
    try {
      const me = await api.get("/api/auth/me");
      if (me.user.elevated) return true;
    } catch { /* fall through to PIN */ }
    const setup = await api.get("/api/setup/status");
    if (!setup.has_admin) { toast("Administration", "Créez d'abord le compte administrateur (assistant).", "warning"); return false; }
    const pin = await pinPad("Code administrateur", { hint: "Saisissez le code PIN défini lors du premier démarrage." });
    if (!pin) return false;
    try {
      const r = await api.post("/api/auth/pin", { pin });
      auth.token = r.token;
      toast("Administration déverrouillée", "Verrouillage automatique après 10 minutes.");
      return true;
    } catch (e) { errorToast(e, "Accès refusé"); return false; }
  },

  async lockAdmin() {
    if (auth.token) { try { await api.post("/api/auth/logout"); } catch { /* ignore */ } }
    auth.token = null;
  },

  applyTheme(s) {
    this.settings = s;
    const accents = { green: "#22e07a", emerald: "#10b981", cyan: "#22d3ee", violet: "#a78bfa", orange: "#fb923c", red: "#f43f5e" };
    const hex = accents[s.theme.accent] || accents.green;
    const rgb = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(", ");
    document.documentElement.style.setProperty("--accent", hex);
    document.documentElement.style.setProperty("--accent-rgb", rgb);
    const wp = s.theme.wallpaper.startsWith("user/") ? `/api/wallpapers/${encodeURIComponent(s.theme.wallpaper.slice(5))}` : `/static/assets/wallpaper-${s.theme.wallpaper}.svg`;
    document.getElementById("wallpaper").style.backgroundImage = `url("${wp}")`;
    document.body.classList.toggle("no-anim", !s.theme.animations);
    const tv = s.tv || { scale: 100, overscan: 0, screensaver_min: 10 };
    document.documentElement.style.setProperty("--ui-scale", String(tv.scale / 100));
    document.documentElement.style.setProperty("--overscan", `${tv.overscan}vh`);
    saver.configure(tv.screensaver_min);
    setLang(s.language);
    configure(s.controller);
  },
};

// --- hints bar -------------------------------------------------------------------
function renderHints(extra = []) {
  const el = document.getElementById("hints");
  const g = (cls, l) => h("span", { class: `btn-glyph ${cls}` }, l);
  el.innerHTML = "";
  el.append(
    h("span", {}, g("g-a", "A"), t("Valider")), h("span", {}, g("g-b", "B"), t("Retour")),
    ...(extra || []).map(([k, label]) => h("span", {}, g(k === "X" ? "g-x" : k === "Y" ? "g-y" : "g-pill", k), label)),
    h("span", { class: "spacer" }),
    h("span", {}, g("g-y", "Y"), t("Administration")),
    h("span", {}, g("g-pill", "☰"), t("Menu rapide")), h("span", {}, g("g-pill", "⧉"), t("Tableau de bord")),
  );
}

// --- status bar ------------------------------------------------------------------
function tickClock() {
  const now = new Date();
  const loc = app.settings && app.settings.language === "en" ? "en-GB" : "fr-FR";
  document.getElementById("time").textContent = now.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" });
  document.getElementById("date").textContent = now.toLocaleDateString(loc, { weekday: "long", day: "numeric", month: "long" });
}

async function refreshStatus() {
  try {
    const o = await api.get("/api/system/overview");
    app.overview = o;
    const net = (o.network || []).find(n => n.up && n.ipv4.length);
    const box = document.getElementById("status");
    const pads = connectedPads();
    const temps = (o.temperatures || []).map(x => x.current);
    const hot = temps.length && Math.max(...temps) > 85;
    box.innerHTML = "";
    box.append(
      h("span", { class: `si ${net ? "on" : "alert"}`, html: icon(net ? (net.kind === "wifi" ? "wifi" : "ethernet") : "offline") + `<span>${net ? o.ip || net.ipv4[0] : "Hors ligne"}</span>` }),
      h("span", { class: `si ${pads.length ? "on" : ""}`, html: icon("pad") + `<span>${pads.length || "Aucune"}${pads.length ? " manette" + (pads.length > 1 ? "s" : "") : ""}</span>` }),
      h("span", { class: `si ${hot ? "alert" : "on"}`, html: icon("cpu") + `<span>${Math.round(o.cpu.percent || 0)} % · ${Math.round(o.memory.percent || 0)} % RAM</span>` }),
    );
    if (o.session && o.session.running) {
      box.append(h("span", { class: "si on", html: icon("play") + `<span>${o.session.running.title}</span>` }));
    }
  } catch { /* the API may be restarting */ }
}

// --- notifications ------------------------------------------------------------------
async function pollNotifications() {
  try {
    const r = await api.get(`/api/notifications?since=${app.lastNotification}`);
    for (const n of r.items) {
      if (app.lastNotification === 0 && Date.now() / 1000 - n.ts > 30) { app.lastNotification = n.id; continue; }
      app.lastNotification = Math.max(app.lastNotification, n.id);
      if (n.data && n.data.vnc_request) vncRequestDialog(n);
      else toast(n.title, n.message, n.level === "error" ? "error" : n.level === "warning" ? "warning" : "success");
    }
  } catch { /* ignore */ }
}

async function vncRequestDialog(n) {
  const ok = await confirmDialog("Contrôle à distance demandé", `${n.message}. Autoriser la prise de contrôle de l'écran (clavier/souris) ?`,
    { ok: "Autoriser", danger: true });
  try {
    await api.post(`/api/remote/vnc/requests/${n.data.vnc_request}/answer`, { accept: ok });
    toast("Partage d'écran", ok ? "Contrôle à distance autorisé" : "Demande refusée", ok ? "warning" : "success");
  } catch (e) { errorToast(e); }
}

// --- overlays ------------------------------------------------------------------------
async function volume(delta) {
  try {
    const a = await api.get("/api/session/audio");
    const r = await api.post("/api/session/audio", { volume: Math.max(0, Math.min(150, a.volume + delta)) });
    toast("Volume", `${r.volume} %${r.muted ? " (muet)" : ""}`);
  } catch (e) { errorToast(e, "Volume"); }
}

async function quickMenu() {
  if (topModal()) return;
  const o = app.overview || {};
  const running = o.session && o.session.running;
  let entry;
  const act = (fn) => async () => { closeModal(entry); await fn(); };
  const power = async (action) => {
    const label = action === "reboot" ? "Redémarrer" : "Éteindre";
    if (!(await confirmDialog(label, `${label} NEXORA maintenant ? Les données sont synchronisées sur la clé avant l'arrêt.`, { ok: label, danger: true }))) return;
    try { await api.post("/api/system/power", { action, confirm: true }); toast(label, "En cours…", "warning"); } catch (e) { errorToast(e); }
  };
  entry = openModal([
    h("h2", {}, "Menu rapide"),
    running ? h("div", { class: "now-playing" }, h("span", { html: icon("play") }), h("div", { class: "grow" }, h("div", { class: "t" }, running.title), h("div", { class: "muted small" }, "En cours"))) : null,
    h("div", { class: "grid c2", style: { marginTop: "1.4rem" } },
      running ? btn("Reprendre", act(async () => api.post("/api/session/focus/app")), { kind: "primary", ico: "play", def: true }) : null,
      running ? btn("Quitter l'application", act(async () => { await api.post("/api/session/stop"); toast("Application fermée"); }), { kind: "danger", ico: "stop" }) : null,
      btn("Accueil", act(() => app.home()), { ico: "home", def: !running }),
      btn("Volume −", async () => volume(-10), { ico: "audio" }),
      btn("Volume +", async () => volume(10), { ico: "audio" }),
      btn("Paramètres", act(() => app.go("settings")), { ico: "settings" }),
      btn("Arrêter le partage d'écran", act(async () => { await api.post("/api/remote/vnc/stop"); toast("Partage d'écran arrêté"); }), { ico: "screen" }),
      btn("Verrouiller l'administration", act(async () => { await app.lockAdmin(); toast("Administration verrouillée"); }), { ico: "lock" }),
      btn("Redémarrer", act(() => power("reboot")), { ico: "restart" }),
      btn("Éteindre", act(() => power("poweroff")), { kind: "danger", ico: "power" }),
    ),
  ]);
}

async function dashboardOverlay() {
  if (topModal()) { modalBack(); return; }
  let o;
  try { o = await api.get("/api/system/overview"); } catch (e) { return errorToast(e); }
  const temps = o.temperatures.slice(0, 4);
  const stor = o.storage.slice(0, 3);
  openModal([
    h("h2", {}, "Tableau de bord"),
    h("div", { class: "grid c3" },
      h("div", { class: "panel stat" }, h("span", { class: "muted" }, "Processeur"), h("span", { class: "v" }, `${Math.round(o.cpu.percent)} %`), bar(o.cpu.percent), h("span", { class: "muted small" }, o.cpu.model || "")),
      h("div", { class: "panel stat" }, h("span", { class: "muted" }, "Mémoire"), h("span", { class: "v" }, `${Math.round(o.memory.percent)} %`), bar(o.memory.percent), h("span", { class: "muted small" }, `${fmtBytes(o.memory.used)} / ${fmtBytes(o.memory.total)}`)),
      h("div", { class: "panel stat" }, h("span", { class: "muted" }, "Réseau"), h("span", { class: "v", style: { fontSize: "1.4rem" } }, o.ip || "Hors ligne"), h("span", { class: "muted small" }, `${o.hostname} · actif depuis ${fmtDuration(o.uptime_s)}`)),
    ),
    h("div", { class: "grid c2", style: { marginTop: "1.4rem" } },
      h("div", { class: "panel" }, h("h3", {}, "Stockage"), ...stor.map(s => h("div", { style: { margin: ".8rem 0" } }, h("div", { class: "small" }, `${s.label} — ${fmtBytes(s.used)} / ${fmtBytes(s.total)}`), bar(s.percent)))),
      h("div", { class: "panel" }, h("h3", {}, "Températures"), temps.length ? h("dl", { class: "kv" }, ...temps.flatMap(x => [h("dt", {}, x.label), h("dd", {}, `${x.current} °C`)])) : h("p", { class: "muted" }, "Capteurs non disponibles")),
    ),
    h("div", { class: "btn-row" }, btn("Fermer", () => closeModal(), { kind: "primary", def: true })),
  ]);
}

// --- input routing -------------------------------------------------------------------
async function handle(action) {
  if (saver.wake()) return;                 // the first press only wakes the screen
  const modal = topModal();
  if (action === "padconnected") { toast("Manette connectée", "Prête à jouer"); refreshStatus(); return; }
  if (action === "paddisconnected") { toast("Manette déconnectée", "", "warning"); refreshStatus(); return; }
  if (["up", "down", "left", "right"].includes(action)) {
    const cur = focused();
    // Steppers (◀ value ▶) take left/right for themselves instead of moving the focus.
    if ((action === "left" || action === "right") && cur && !cur.dispatchEvent(new CustomEvent(`nx-${action}`, { cancelable: true }))) return;
    if (!move(action) && !modal && app.view && app.view.onEdge) app.view.onEdge(action);
    return;
  }
  if (action === "accept") { activate(); return; }
  if (action === "back") { if (!modalBack()) await app.back(); return; }
  if (modal) {
    if (action === "options" && modal.onOptions) modal.onOptions();
    if (action === "menu" && modal.onMenu) modal.onMenu();
    if (action === "view") modalBack();
    return;
  }
  const v = app.view || {};
  if (action === "options" && v.onOptions) return v.onOptions();
  if (action === "lb" && v.onLB) return v.onLB();
  if (action === "rb" && v.onRB) return v.onRB();
  if (action === "admin") { if (v.onAdmin) return v.onAdmin(); if (await app.requireAdmin()) app.go("admin"); return; }
  if (action === "menu") return quickMenu();
  if (action === "view") return dashboardOverlay();
  if (action === "guide") return app.home();
}

async function boot() {
  window.nexora = app; // used by automated UI tests
  startInput();
  onAction(handle);
  tickClock();
  setInterval(tickClock, 1000);
  try {
    const s = await api.get("/api/settings");
    app.applyTheme(s.settings);
    const [setup, inst] = await Promise.all([api.get("/api/setup/status"), api.get("/api/system/install").catch(() => ({}))]);
    // Boot entry "Installer NEXORA OS sur un disque dur": open the installer directly.
    if (inst.installer_mode && inst.live) await app.go("install");
    else if (!setup.done) await app.go("setup"); else await app.go("home");
  } catch (e) {
    errorToast(e, "Démarrage");
    setTimeout(boot, 3000);
    return;
  }
  refreshStatus();
  setInterval(refreshStatus, 5000);
  pollNotifications();
  setInterval(pollNotifications, 2500);
}

boot();

/* Fade the edges of scrollable areas when there is more content above / below (TV: no mouse wheel cue). */
function updateScrollHints(el) {
  if (!el.classList || !el.classList.contains("scroll")) return;
  el.classList.toggle("more-above", el.scrollTop > 8);
  el.classList.toggle("more-below", el.scrollTop + el.clientHeight < el.scrollHeight - 8);
}
document.addEventListener("scroll", (e) => updateScrollHints(e.target), true);
window.addEventListener("resize", () => document.querySelectorAll(".scroll").forEach(updateScrollHints));

/* Screensaver: black screen with a slowly drifting clock (protects OLED / plasma TVs from burn-in). */
const saver = {
  mins: 10, timer: null, drift: null, el: null,
  configure(mins) { this.mins = mins; this.reset(); },
  reset() { clearTimeout(this.timer); if (this.mins > 0) this.timer = setTimeout(() => this.show(), this.mins * 60000); },
  show() {
    if (!this.el) {
      this.el = h("div", { id: "saver" }, h("div", { class: "drift" }, h("div", { class: "time" }), h("div", { class: "hint" }, "Appuyez sur une touche de la manette")));
      document.body.append(this.el);
    }
    const box = this.el.firstChild;
    const move = () => {
      box.firstChild.textContent = new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
      box.style.left = `${5 + Math.random() * 65}vw`;
      box.style.top = `${5 + Math.random() * 70}vh`;
    };
    move();
    this.drift = setInterval(move, 10000);
    this.el.classList.add("on");
  },
  get on() { return !!(this.el && this.el.classList.contains("on")); },
  wake() {
    const was = this.on;
    if (was) { this.el.classList.remove("on"); clearInterval(this.drift); }
    this.reset();
    return was;
  },
};
window.addEventListener("mousemove", () => saver.wake());
window.addEventListener("focus", () => saver.wake());
window.nexoraSaver = saver;
