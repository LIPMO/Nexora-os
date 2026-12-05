import { api } from "../api.js";
import { focus } from "../focus.js";
import { icon } from "../icons.js";
import { connectedPads, rawPad } from "../input.js";
import { btn, closeModal, confirmDialog, errorToast, h, keyboard, openModal, signal, tag, toast } from "../ui.js";

const SECTIONS = [
  ["personalization", "Personnalisation", "palette"], ["network", "Réseau", "wifi"], ["controller", "Manettes", "pad"], ["bluetooth", "Bluetooth", "link"],
  ["tv", "Téléviseur", "screen"], ["display", "Écran", "display"], ["audio", "Audio", "audio"], ["region", "Langue et région", "info"], ["about", "À propos", "logo"],
];
const ACCENT_NAMES = { green: "Vert NEXORA", emerald: "Émeraude", cyan: "Cyan", violet: "Violet", orange: "Orange", red: "Rouge" };
const TILE_NAMES = { games: "Jeux", cloud: "Cloud Gaming", moonlight: "Moonlight", store: "Store", settings: "Paramètres", admin: "Administration" };

export default async function settings({ app, params }) {
  let section = params.section || "personalization";
  const side = h("div", { class: "side" });
  const content = h("div", { class: "scroll" });
  let cleanup = null;

  const save = async (patch, msg = "Réglage enregistré") => {
    try { const r = await api.patch("/api/settings", patch); app.applyTheme(r.settings); toast(msg); return r.settings; }
    catch (e) { errorToast(e); return null; }
  };
  const row = (title, sub, right, onclick) => h("div", { class: "row-item", focus: !!onclick, onclick },
    h("div", { class: "grow" }, h("div", { class: "t" }, title), sub ? h("div", { class: "s" }, sub) : null), right);
  const toggle = (on) => h("span", { class: `toggle ${on ? "on" : ""}` });

  const renderers = {
    async personalization() {
      const s = app.settings;
      const accents = Object.keys(ACCENT_NAMES);
      const walls = ["default", "aurora", "carbon"];
      let userWalls = [];
      try { userWalls = (await api.get("/api/wallpapers")).wallpapers; } catch { /* optional */ }
      return [
        h("h1", {}, "Personnalisation"),
        h("h2", {}, "Couleur d'accent"),
        h("div", { class: "tabs" }, ...accents.map(a => h("span", { class: `chip ${s.theme.accent === a ? "active" : ""}`, focus: true,
          onclick: async () => { await save({ theme: { accent: a } }, `Accent : ${ACCENT_NAMES[a]}`); draw(); } }, ACCENT_NAMES[a]))),
        h("h2", {}, "Fond d'écran"),
        h("div", { class: "grid c4" }, ...[...walls.map(w => [w, `/static/assets/wallpaper-${w}.svg`, w]), ...userWalls.map(w => [`user/${w}`, `/api/wallpapers/${encodeURIComponent(w)}`, w])]
          .map(([id, url, label]) => h("div", { class: "card", focus: true, style: { height: "9rem", background: `center/cover url("${url}")` },
            onclick: async () => { await save({ theme: { wallpaper: id } }, "Fond d'écran appliqué"); draw(); } },
            h("div", { class: "foot" }, tag(label, s.theme.wallpaper === id ? "ok" : ""))))),
        h("p", { class: "muted small" }, "Ajoutez vos images (PNG/JPG) dans Images/Wallpapers via le dashboard ou SSH."),
        h("h2", {}, "Accueil"),
        h("div", { class: "list" },
          row("Animations", "Transitions et effets visuels", toggle(s.theme.animations), async () => { await save({ theme: { animations: !s.theme.animations } }); draw(); }),
          ...Object.entries(TILE_NAMES).map(([k, name]) => row(`Tuile « ${name} »`, "Afficher sur l'accueil", toggle(s.home.tiles.includes(k)), async () => {
            const tiles = s.home.tiles.includes(k) ? s.home.tiles.filter(x => x !== k) : Object.keys(TILE_NAMES).filter(x => x === k || s.home.tiles.includes(x));
            if (!tiles.length) return toast("Au moins une tuile", "", "warning");
            await save({ home: { tiles } }); draw();
          }))),
      ];
    },

    async network() {
      const st = await api.get("/api/network/status");
      const out = [h("h1", {}, "Réseau")];
      out.push(h("div", { class: "list" }, ...st.devices.map(d => row(`${d.type === "wifi" ? "Wi-Fi" : "Ethernet"} (${d.device})`,
        d.state === "connected" ? `${d.connection} · ${(d.ipv4 || []).join(", ")} · passerelle ${d.gateway || "—"} · DNS ${(d.dns || []).join(", ")}` : d.state,
        tag(d.state === "connected" ? "Connecté" : "Déconnecté", d.state === "connected" ? "ok" : ""),
        d.state === "connected" ? async () => {
          if (await confirmDialog("Déconnecter", `Déconnecter ${d.device} ?`, { ok: "Déconnecter" })) { try { await api.post("/api/network/disconnect", { device: d.device }); draw(); } catch (e) { errorToast(e); } }
        } : async () => { try { await api.post("/api/network/reconnect", { device: d.device }); toast("Reconnexion…"); draw(); } catch (e) { errorToast(e); } }))));
      out.push(h("div", { class: "btn-row" },
        btn("Diagnostic complet", () => diagnose(), { kind: "primary", ico: "wifi" }),
        btn("Tester la latence", async () => { try { const p = await api.get("/api/network/ping?host=1.1.1.1"); toast("Latence Internet", p.ok ? `${p.avg_ms} ms (perte ${p.loss} %)` : "Injoignable", p.ok ? "success" : "error"); } catch (e) { errorToast(e); } }, { ico: "bolt" }),
        btn(st.wifi_enabled ? "Désactiver le Wi-Fi" : "Activer le Wi-Fi", async () => { await api.post("/api/network/wifi/radio", { enabled: !st.wifi_enabled }); draw(); }, { ico: "wifi" })));
      if (st.wifi_enabled && st.devices.some(d => d.type === "wifi")) {
        out.push(h("h2", {}, "Réseaux Wi-Fi"));
        const list = h("div", { class: "list" }, h("p", { class: "muted" }, h("span", { class: "spinner" }), "  Recherche…"));
        out.push(list);
        api.get("/api/network/wifi").then(({ networks }) => {
          list.innerHTML = "";
          for (const n of networks) list.append(row(n.ssid, `${n.security}${n.in_use ? " · connecté" : ""}`, h("span", {}, signal(n.signal)), async () => {
            let password = null;
            if (n.secure && !n.in_use) { password = await keyboard(`Mot de passe de « ${n.ssid} »`, { secret: true, hint: "Le mot de passe n'est jamais affiché ni journalisé." }); if (password === null) return; }
            toast("Connexion…", n.ssid);
            try { await api.post("/api/network/wifi/connect", { ssid: n.ssid, password }); toast("Connecté", n.ssid); draw(); } catch (e) { errorToast(e, "Wi-Fi"); }
          }));
          list.append(row("Réseau masqué…", "Saisir le nom du réseau", tag("+"), async () => {
            const ssid = await keyboard("Nom du réseau (SSID)"); if (!ssid) return;
            const password = await keyboard(`Mot de passe de « ${ssid} »`, { secret: true }); if (password === null) return;
            try { await api.post("/api/network/wifi/connect", { ssid, password: password || null, hidden: true }); toast("Connecté", ssid); draw(); } catch (e) { errorToast(e, "Wi-Fi"); }
          }));
        }).catch(e => { list.innerHTML = ""; list.append(h("p", { class: "muted" }, e.message)); });
      }
      const { profiles } = await api.get("/api/network/profiles");
      out.push(h("h2", {}, "Profils enregistrés"), h("div", { class: "list" }, ...profiles.map(p => row(p.name, `${p.type}${p.active ? " · actif" : ""}`, tag("Oublier", "bad"), async () => {
        if (!(await confirmDialog("Oublier le réseau", `Supprimer le profil « ${p.name} » ?`, { ok: "Oublier", danger: true }))) return;
        try { await api.del(`/api/network/profiles/${p.uuid}`); draw(); } catch (e) { errorToast(e); }
      }))));
      return out;
    },

    async controller() {
      const s = app.settings.controller;
      const viz = h("div", { class: "pad-viz" });
      const labels = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu", "LS", "RS", "↑", "↓", "←", "→", "Xbox"];
      const info = h("p", { class: "muted" });
      const tick = () => {
        const p = rawPad();
        info.textContent = p ? `${p.id} — axes : ${p.axes.join(" / ")}` : "Aucune manette détectée : branchez-la en USB ou appairez-la en Bluetooth.";
        viz.innerHTML = "";
        labels.forEach((l, i) => viz.append(h("span", { class: p && p.buttons[i] ? "on" : "" }, l)));
      };
      tick();
      const timer = setInterval(tick, 80);
      cleanup = () => clearInterval(timer);
      return [
        h("h1", {}, "Manettes"),
        h("p", {}, `${connectedPads().length} manette(s) connectée(s). Les manettes Xbox filaires (pilote xpad) et Bluetooth sont reconnues automatiquement.`),
        h("h2", {}, "Test des boutons"), info, viz,
        h("h2", {}, "Réglages"),
        h("div", { class: "list" },
          row("Inverser A et B", "Pour les habitudes Nintendo", toggle(s.swap_ab), async () => { await save({ controller: { swap_ab: !s.swap_ab } }); draw(); }),
          row("Zone morte des joysticks", "Sensibilité de navigation", tag(s.deadzone.toFixed(2), "info"), async () => {
            const steps = [0.2, 0.25, 0.35, 0.45, 0.55]; const next = steps[(steps.indexOf(s.deadzone) + 1) % steps.length] || 0.35;
            await save({ controller: { deadzone: next } }); draw();
          })),
        h("p", { class: "muted small" }, "Dans les jeux, RetroArch utilise ses profils automatiques (xpad Xbox 360/One/Series fournis). Manettes sans fil : section Bluetooth."),
      ];
    },

    async bluetooth() {
      let b;
      try { b = await api.get("/api/network/bluetooth"); } catch (e) { return [h("h1", {}, "Bluetooth"), h("p", { class: "muted" }, e.message)]; }
      if (!b.available) return [h("h1", {}, "Bluetooth"), h("p", {}, `Bluetooth indisponible : ${b.reason}.`),
        h("p", { class: "muted small" }, "Un adaptateur USB Bluetooth 5.0 compatible Linux suffit. L'adaptateur sans fil Xbox (dongle Microsoft) n'est pas pris en charge.")];
      const kindIcon = { controller: "🎮", audio: "🎧", input: "⌨️", other: "•" };
      const devRow = (d) => row(`${kindIcon[d.kind] || "•"} ${d.name}`,
        `${d.mac}${d.battery != null ? ` · batterie ${d.battery} %` : ""}`,
        d.connected ? tag("Connecté", "ok") : d.paired ? tag("Appairé", "info") : tag("Appairer", ""),
        () => deviceMenu(d));
      const deviceMenu = async (d) => {
        if (!d.paired) {
          toast("Appairage…", `${d.name} — gardez l'appareil en mode appairage`, "info", 8000);
          try { const r = await api.post(`/api/network/bluetooth/devices/${d.mac}/pair`); toast(r.connected ? "Connecté" : "Appairé", d.name); }
          catch (e) { errorToast(e, d.name); }
          return draw();
        }
        let entry;
        const act = async (op, label) => {
          closeModal(entry);
          if (op === "remove" && !(await confirmDialog("Oublier l'appareil", `Oublier ${d.name} ? Il faudra l'appairer à nouveau.`, { ok: "Oublier", danger: true }))) return;
          try { await api.post(`/api/network/bluetooth/devices/${d.mac}/${op}`); toast(label, d.name); } catch (e) { errorToast(e, d.name); }
          draw();
        };
        entry = openModal([h("h2", {}, d.name), h("p", { class: "muted" }, d.mac),
          h("div", { class: "btn-row" },
            d.connected ? btn("Déconnecter", () => act("disconnect", "Déconnecté"), { def: true }) : btn("Connecter", () => act("connect", "Connecté"), { kind: "primary", def: true }),
            btn("Oublier", () => act("remove", "Oublié"), { kind: "danger", ico: "trash" }),
            btn("Fermer", () => closeModal(entry)))], { small: true });
      };
      const paired = b.devices.filter(d => d.paired), found = b.devices.filter(d => !d.paired);
      return [
        h("h1", {}, "Bluetooth"),
        h("div", { class: "list" }, row("Bluetooth", b.powered ? "Activé" : "Désactivé", toggle(b.powered), async () => {
          try { await api.post("/api/network/bluetooth/power", { enabled: !b.powered }); } catch (e) { errorToast(e); } draw();
        })),
        h("h2", {}, "Appareils appairés"),
        paired.length ? h("div", { class: "list" }, ...paired.map(devRow)) : h("p", { class: "muted" }, "Aucun appareil appairé."),
        h("h2", {}, "Ajouter un appareil"),
        h("p", { class: "muted small" }, "Manette Xbox : allumez-la, puis maintenez le petit bouton d'appairage (sur le dessus) jusqu'à ce que le logo clignote rapidement. Lancez ensuite la recherche."),
        h("div", { class: "btn-row" }, btn("Rechercher (12 s)", async (ev) => {
          const el = ev && ev.currentTarget; if (el) el.disabled = true;
          toast("Recherche Bluetooth…", "12 secondes", "info");
          try { await api.post("/api/network/bluetooth/scan"); } catch (e) { errorToast(e); }
          draw();
        }, { kind: "primary", ico: "search" })),
        found.length ? h("div", { class: "list" }, ...found.map(devRow)) : null,
      ];
    },

    tv() {
      const tv = app.settings.tv || { scale: 100, overscan: 0, screensaver_min: 10 };
      const SCALES = [80, 90, 100, 110, 120, 135, 150], SAVER = [0, 5, 10, 20, 30, 60];
      const step = (list, v, d) => list[Math.max(0, Math.min(list.length - 1, list.indexOf(v) + d))];
      const set = async (patch, msg) => { if (await save({ tv: { ...tv, ...patch } }, msg)) draw(); };
      const lr = (title, sub, value, onLeft, onRight) => {
        const el = row(title, sub, h("span", { class: "stepper" }, h("b", {}, "◀"), h("span", {}, value), h("b", {}, "▶")), onRight);
        el.addEventListener("nx-left", (e) => { e.preventDefault(); onLeft(); });
        el.addEventListener("nx-right", (e) => { e.preventDefault(); onRight(); });
        return el;
      };
      document.body.classList.add("overscan-guide");
      cleanup = () => document.body.classList.remove("overscan-guide");
      return [h("h1", {}, "Téléviseur"),
        h("p", { class: "muted" }, "Réglez l'affichage pour votre télé : ◀ ▶ pour changer une valeur, A pour l'augmenter."),
        h("div", { class: "list" },
          lr("Taille de l'interface", "Plus grand pour jouer loin de l'écran", `${tv.scale} %`,
            () => set({ scale: step(SCALES, tv.scale, -1) }, "Taille modifiée"), () => set({ scale: step(SCALES, tv.scale, 1) }, "Taille modifiée")),
          lr("Marges de l'écran (overscan)", "Si les bords sont coupés par la télé : augmentez jusqu'à voir tout le cadre vert", `${tv.overscan} %`,
            () => set({ overscan: Math.max(0, tv.overscan - 1) }, "Marges modifiées"), () => set({ overscan: Math.min(8, tv.overscan + 1) }, "Marges modifiées")),
          lr("Écran de veille", "Écran noir avec horloge mobile : protège les télés OLED et plasma", tv.screensaver_min ? `${tv.screensaver_min} min` : "Désactivé",
            () => set({ screensaver_min: step(SAVER, tv.screensaver_min, -1) }, "Écran de veille réglé"), () => set({ screensaver_min: step(SAVER, tv.screensaver_min, 1) }, "Écran de veille réglé")),
          row("Tester l'écran de veille", "Une touche de la manette pour revenir", tag("Tester", "info"), () => window.nexoraSaver.show())),
        h("p", { class: "muted small" }, "Le cadre vert pointillé montre les bords de l'interface pendant ce réglage. Activez aussi le mode « Jeu » de votre télé pour réduire la latence de la manette."),
      ];
    },

    async display() {
      let d;
      try { d = await api.get("/api/session/display"); } catch (e) { return [h("h1", {}, "Écran"), h("p", { class: "muted" }, e.message)]; }
      return [h("h1", {}, "Écran"),
        ...d.outputs.map(o => h("div", {}, h("h2", {}, `${o.name}${o.primary ? " (principal)" : ""}`),
          h("div", { class: "tabs" }, ...o.modes.slice(0, 12).map(m => h("span", { class: `chip ${m === o.current ? "active" : ""}`, focus: true, onclick: async () => {
            if (!(await confirmDialog("Changer la résolution", `Passer ${o.name} en ${m} ?`, { ok: "Appliquer" }))) return;
            try { await api.post("/api/session/display", { output: o.name, mode: m }); toast("Résolution appliquée", m); draw(); } catch (e) { errorToast(e); }
          } }, m))))),
        h("p", { class: "muted small" }, "Cible NEXORA : 1920×1080. L'interface s'adapte automatiquement aux autres résolutions.")];
    },

    async audio() {
      let a;
      try { a = await api.get("/api/session/audio"); } catch (e) { return [h("h1", {}, "Audio"), h("p", { class: "muted" }, e.message)]; }
      const set = async (patch) => { try { await api.post("/api/session/audio", patch); draw(); } catch (e) { errorToast(e); } };
      return [h("h1", {}, "Audio"),
        h("div", { class: "list" },
          row("Volume", `${a.volume} %`, h("span", { style: { width: "16rem" } }, h("div", { class: "bar" }, h("i", { style: { width: `${Math.min(100, a.volume)}%` } }))), null),
          row("Monter le volume", "+5 %", tag("+", "info"), () => set({ volume: Math.min(150, a.volume + 5) })),
          row("Baisser le volume", "−5 %", tag("−", "info"), () => set({ volume: Math.max(0, a.volume - 5) })),
          row("Muet", "", toggle(a.muted), () => set({ muted: !a.muted }))),
        a.sink ? h("p", { class: "muted small" }, `Sortie : ${a.sink}`) : null];
    },

    async region() {
      const s = app.settings;
      return [h("h1", {}, "Langue et région"),
        h("div", { class: "list" },
          row("Langue", s.language === "fr" ? "Français" : "English", tag(s.language.toUpperCase(), "info"), async () => { await save({ language: s.language === "fr" ? "en" : "fr" }); app.refresh(); }),
          row("Fuseau horaire", s.timezone, tag("Admin", "warn"), async () => {
            if (!(await app.requireAdmin())) return;
            const tz = await keyboard("Fuseau horaire (ex. Europe/Paris)", { value: s.timezone }); if (!tz) return;
            await save({ timezone: tz }, "Fuseau horaire mis à jour"); draw();
          }))];
    },

    async about() {
      const [o, hw] = await Promise.all([api.get("/api/system/overview"), api.get("/api/system/hardware")]);
      return [h("h1", {}, "À propos"),
        h("div", { class: "panel" }, h("img", { src: "/static/assets/wordmark.svg", style: { height: "4rem" } }), h("p", { class: "accent", style: { letterSpacing: ".2rem", fontWeight: 700 } }, "YOUR GAME. YOUR CONTROL."),
          h("dl", { class: "kv" }, h("dt", {}, "Version"), h("dd", {}, o.version), h("dt", {}, "Noyau"), h("dd", {}, o.kernel), h("dt", {}, "Nom d'hôte"), h("dd", {}, o.hostname),
            h("dt", {}, "Processeur"), h("dd", {}, o.cpu.model), h("dt", {}, "Mémoire"), h("dd", {}, `${(o.memory.total / 1024 ** 3).toFixed(1)} Go`),
            ...hw.gpus.flatMap(g => [h("dt", {}, "GPU"), h("dd", {}, `${g.model} — pilote ${g.driver || "?"}`), g.notes ? h("dt", {}, "") : null, g.notes ? h("dd", { class: "muted" }, g.notes) : null]),
            h("dt", {}, "Mode Live"), h("dd", {}, o.live.live ? "Oui (support USB)" : "Non"))),
        h("p", { class: "muted small" }, "NEXORA OS est un logiciel libre (GPL-3.0) basé sur Debian GNU/Linux 13.")];
    },
  };

  async function diagnose() {
    let entry;
    const body = h("div", {}, h("p", { class: "muted" }, h("span", { class: "spinner" }), "  Analyse en cours…"));
    entry = openModal([h("h2", {}, "Diagnostic réseau"), body, h("div", { class: "btn-row" }, btn("Fermer", () => closeModal(entry), { kind: "primary", def: true }))]);
    try {
      const d = await api.get("/api/network/diagnose");
      body.innerHTML = "";
      body.append(h("div", { class: "list" }, ...d.steps.map(s => h("div", { class: "row-item" },
        h("div", { class: "grow" }, h("div", { class: "t" }, s.name), h("div", { class: "s" }, s.detail || ""), s.advice ? h("div", { class: "s accent" }, "💡 " + s.advice) : null),
        tag(s.ok ? "OK" : "Problème", s.ok ? "ok" : "bad")))));
    } catch (e) { body.innerHTML = ""; body.append(h("p", {}, e.message)); }
  }

  async function draw() {
    if (cleanup) { cleanup(); cleanup = null; }
    side.innerHTML = "";
    for (const [id, label, ico] of SECTIONS) {
      side.append(h("div", { class: `item ${id === section ? "active" : ""}`, focus: true, "data-section": id,
        onclick: () => { section = id; draw(); }, html: (ico === "logo" ? '<img src="/static/assets/logo.svg" style="width:1.4rem">' : icon(ico)) + `<span>${label}</span>` }));
    }
    content.innerHTML = "";
    content.append(h("p", { class: "muted" }, h("span", { class: "spinner" })));
    try {
      const parts = await renderers[section]();
      content.innerHTML = "";
      content.append(...parts.filter(Boolean));
    } catch (e) { content.innerHTML = ""; content.append(h("p", {}, e.message)); }
    const cur = side.querySelector(`[data-section="${section}"]`);
    if (cur && !document.querySelector("#view .focused")) focus(cur);
  }

  const el = h("div", { class: "split" }, side, content);
  await draw();
  return { el, destroy: () => cleanup && cleanup() };
}
