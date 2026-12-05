import { api } from "../api.js";
import { icon } from "../icons.js";
import { btn, closeModal, confirmDialog, errorToast, h, keyboard, openModal, tag, toast } from "../ui.js";

export default async function moonlight({ app }) {
  const ml = await api.get("/api/moonlight");
  if (!ml.installed) {
    return { el: h("div", { class: "scroll" },
      h("div", { class: "crumb" }, "Streaming local"), h("h1", {}, "Moonlight"),
      h("div", { class: "empty" }, h("div", { html: icon("stream") }), h("h2", {}, "Moonlight n'est pas encore installé"),
        h("p", {}, "Moonlight diffuse les jeux d'un PC équipé de Sunshine vers NEXORA, avec la manette."),
        h("div", { class: "btn-row", style: { justifyContent: "center" } }, btn("Installer Moonlight (Flathub)", () => app.go("store", { app: "moonlight" }), { kind: "primary", ico: "download", def: true })))) };
  }

  const addHost = async (preset) => {
    const address = preset ? preset.address : await keyboard("Adresse IP ou nom de l'hôte Sunshine", { hint: "Exemple : 192.168.1.20 ou mon-pc.local" });
    if (!address) return;
    try { await api.post("/api/moonlight/hosts", { address, name: preset ? preset.name : address }); toast("Hôte ajouté", address); app.refresh(); }
    catch (e) { errorToast(e); }
  };

  const discover = async () => {
    toast("Recherche…", "Détection des hôtes Sunshine sur le réseau local");
    try {
      const { hosts } = await api.get("/api/moonlight/discover");
      if (!hosts.length) return toast("Aucun hôte détecté", "Ajoutez l'adresse manuellement.", "warning");
      let entry;
      entry = openModal([h("h2", {}, "Hôtes détectés"), h("div", { class: "list" }, ...hosts.map(x => h("div", { class: "row-item", focus: true, onclick: () => { closeModal(entry); addHost(x); } },
        h("span", { html: icon("server") }), h("div", { class: "grow" }, h("div", { class: "t" }, x.name), h("div", { class: "s" }, x.address)))))]);
    } catch (e) { errorToast(e); }
  };

  const pair = async (host) => {
    try {
      const r = await api.post(`/api/moonlight/hosts/${encodeURIComponent(host.address)}/pair`);
      let entry, timer;
      const status = h("p", { class: "muted" }, h("span", { class: "spinner" }), "  En attente de la saisie du code sur l'hôte…");
      entry = openModal([h("h2", {}, `Appairage avec ${host.name}`), h("p", {}, r.instructions), h("div", { class: "big-pin" }, r.pin), status,
        h("div", { class: "btn-row" }, btn("Fermer", () => { clearInterval(timer); closeModal(entry); app.refresh(); }, { def: true }))],
        { onBack: () => { clearInterval(timer); closeModal(entry); app.refresh(); } });
      timer = setInterval(async () => {
        const s = (await api.get("/api/moonlight")).pairing;
        if (s.status === "done") { clearInterval(timer); status.textContent = "✓ Appairage réussi"; toast("Moonlight", "Hôte appairé"); }
        if (s.status === "failed") { clearInterval(timer); status.textContent = `Échec : ${(s.message || []).join(" ")}`; }
      }, 1500);
    } catch (e) { errorToast(e); }
  };

  const openHost = async (host) => {
    let entry;
    const body = h("div", {}, h("p", { class: "muted" }, h("span", { class: "spinner" }), "  Récupération des applications (jusqu'à 30 s si le PC sort de veille)…"));
    entry = openModal([h("h2", {}, host.name), h("div", { class: "tabs" }, tag(host.address, "info"), tag(host.paired ? "Appairé" : "Non appairé", host.paired ? "ok" : "warn")), body,
      h("div", { class: "btn-row" },
        btn("Appairer", () => { closeModal(entry); pair(host); }, { ico: "link", def: !host.paired }),
        btn("Diagnostic", () => { closeModal(entry); diagnose(host); }, { ico: "wifi" }),
        btn("Retirer", async () => {
          if (!(await confirmDialog("Retirer l'hôte", `Retirer ${host.name} de la liste ?`, { ok: "Retirer", danger: true }))) return;
          await api.del(`/api/moonlight/hosts/${encodeURIComponent(host.address)}`); closeModal(entry); app.refresh();
        }, { kind: "danger", ico: "trash" }))]);
    try {
      const { apps } = await api.get(`/api/moonlight/hosts/${encodeURIComponent(host.address)}/apps`);
      body.innerHTML = "";
      body.append(h("div", { class: "grid c3" }, ...apps.map((a, i) => h("div", { class: "card", focus: true, "data-focus-default": i === 0, onclick: async () => {
        closeModal(entry);
        try { await api.post(`/api/moonlight/hosts/${encodeURIComponent(host.address)}/stream`, { app: a }); toast("Streaming", `${a} — maintenez le bouton Xbox pour quitter`); }
        catch (e) { errorToast(e, "Streaming impossible"); }
      } }, h("div", { class: "head" }, h("div", { class: "cico", html: icon("play") }), h("div", { class: "title" }, a))))));
      (await import("../focus.js")).focusFirst(entry.modal);
    } catch (e) {
      body.innerHTML = "";
      body.append(h("p", { class: "bad" }, `${e.message.charAt(0).toUpperCase()}${e.message.slice(1)}.`),
        h("div", { class: "btn-row" }, btn("Réessayer", () => { closeModal(entry); openHost(host); }, { ico: "restart", def: true })));
      (await import("../focus.js")).focusFirst(entry.modal);
    }
  };

  const diagnose = async (host) => {
    try {
      const d = await api.get(`/api/moonlight/hosts/${encodeURIComponent(host.address)}/diagnose`);
      let entry;
      entry = openModal([h("h2", {}, `Diagnostic — ${host.name}`),
        h("div", { class: "list" },
          h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, "Ping"), h("div", { class: "s" }, d.ping.ok ? `${d.ping.avg_ms} ms, perte ${d.ping.loss} %` : "pas de réponse")), tag(d.ping.ok ? "OK" : "Échec", d.ping.ok ? "ok" : "bad")),
          ...d.ports.map(p => h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, `Port ${p.port}`), h("div", { class: "s" }, p.desc)), tag(p.ok ? `${p.ms} ms` : "fermé", p.ok ? "ok" : "bad")))),
        ...d.advice.map(a => h("p", { class: "muted" }, "💡 " + a)),
        h("div", { class: "btn-row" }, btn("Fermer", () => closeModal(entry), { kind: "primary", def: true }))]);
    } catch (e) { errorToast(e); }
  };

  // --- stream quality (moonlight-qt options) -------------------------------------------
  const opt = ml.options;
  const BITRATES = [0, 5000, 8000, 10000, 15000, 20000, 30000, 40000, 50000, 60000, 80000, 100000, 120000, opt.max_bitrate_kbps];
  const mbps = (k) => `${Math.round(k / 100) / 10} Mb/s`.replace(".", ",");
  const screenRes = () => {
    const w = Math.round(window.screen.width * (window.devicePixelRatio || 1));
    return w >= 3800 ? "2160" : w >= 2500 ? "1440" : "1080";
  };
  const PRESETS = [
    { id: "eco", title: "Économie", sub: "720p · 8 Mb/s · Wi-Fi faible ou vieux matériel",
      v: { resolution: "720", fps: 60, bitrate_kbps: 8000, codec: "H.264", hdr: false, yuv444: false, vsync: true, frame_pacing: false } },
    { id: "balanced", title: "Équilibré", sub: "1080p60 · débit auto (20 Mb/s)",
      v: { resolution: "1080", fps: 60, bitrate_kbps: 0, codec: "auto", hdr: false, yuv444: false, vsync: true, frame_pacing: false } },
    { id: "quality", title: "Qualité max", sub: "Résolution de la télé · HEVC · gros débit · Ethernet conseillé",
      v: (() => { const r = screenRes(); return { resolution: r, fps: 60, bitrate_kbps: { 1080: 50000, 1440: 80000, 2160: 120000 }[r], codec: "HEVC", hdr: false, yuv444: false, vsync: true, frame_pacing: true }; })() },
    { id: "latency", title: "Latence minimale", sub: "1080p60 · sans V-Sync · pour les jeux nerveux",
      v: { resolution: "1080", fps: 60, bitrate_kbps: 20000, codec: "auto", hdr: false, yuv444: false, vsync: false, frame_pacing: false } },
  ];
  const isPreset = (p) => Object.entries(p.v).every(([k, v]) => String(ml[k]) === String(v));

  const save = async (patch, msg) => {
    try { await api.patch("/api/settings", { moonlight: patch }); if (msg) toast("Moonlight", msg); app.refresh(); }
    catch (e) { errorToast(e, "Réglage refusé"); }
  };
  const near = (list, cur) => { const i = list.indexOf(cur); return i >= 0 ? i : list.reduce((b, v, k) => Math.abs(v - cur) < Math.abs(list[b] - cur) ? k : b, 0); };
  const cycle = (key, list, dir, label, fmt = (v) => v) => {
    const i = near(list, ml[key]);
    const next = list[Math.min(list.length - 1, Math.max(0, i + dir))];
    if (next !== ml[key]) save({ [key]: next }, `${label} : ${fmt(next)}`);
  };
  const row = (title, sub, value, onLeft, onRight, on = null) => {
    const el = h("div", { class: "row-item", focus: true, onclick: onRight },
      h("div", { class: "grow" }, h("div", { class: "t" }, title), sub ? h("div", { class: "s" }, sub) : null),
      h("span", { class: `lr ${on ? "on" : ""}` }, h("b", {}, "◀"), h("span", {}, value), h("b", {}, "▶")));
    el.addEventListener("nx-left", (e) => { e.preventDefault(); onLeft(); });
    el.addEventListener("nx-right", (e) => { e.preventDefault(); onRight(); });
    return el;
  };
  const choice = (key, list, title, sub, fmt = (v) => v) =>
    row(title, sub, fmt(ml[key]), () => cycle(key, list, -1, title, fmt), () => cycle(key, list, 1, title, fmt));
  // A list wraps around on A so that every value stays reachable with a single button.
  const choiceWrap = (key, list, title, sub, fmt = (v) => v) => {
    const el = choice(key, list, title, sub, fmt);
    el.onclick = () => { const i = list.indexOf(ml[key]); const n = list[(i + 1) % list.length]; save({ [key]: n }, `${title} : ${fmt(n)}`); };
    return el;
  };
  const toggle = (key, title, sub) => {
    const flip = () => save({ [key]: !ml[key] }, `${title} : ${!ml[key] ? "activé" : "désactivé"}`);
    return row(title, sub, ml[key] ? "Activé" : "Désactivé", flip, flip, ml[key]);
  };
  const CODECS = { auto: "Automatique", "H.264": "H.264", HEVC: "HEVC (H.265)", AV1: "AV1" };
  const DECODERS = { auto: "Automatique", hardware: "Carte graphique", software: "Processeur" };
  const AUDIO = { stereo: "Stéréo", "5.1-surround": "5.1", "7.1-surround": "7.1" };
  const bitrateLabel = (k) => k ? mbps(k) : `Auto (${mbps(ml.auto_bitrate_kbps)})`;

  const quality = h("div", { class: "panel" },
    h("h2", { style: { marginTop: 0 } }, "Qualité du flux"),
    h("p", { class: "muted" }, "◀ ▶ pour changer une valeur. S'applique au prochain lancement d'un jeu en streaming."),
    h("div", { class: "ml-presets" }, ...PRESETS.map(p => h("div", { class: `card ${isPreset(p) ? "active" : ""}`, focus: true,
      onclick: () => save(p.v, `Préréglage « ${p.title} »`) },
      h("div", { class: "title" }, (isPreset(p) ? "✓ " : "") + p.title), h("div", { class: "sub" }, p.sub)))),
    h("div", { class: "grid c2", style: { alignItems: "start" } },
      h("div", { class: "list" },
        choice("resolution", opt.resolution, "Résolution", "Idéalement celle de la télé", (v) => `${v}p`),
        choice("fps", opt.fps, "Images par seconde", "Au-delà de 60 : seulement si la télé l'affiche"),
        row("Débit", "Plus haut = plus net ; Ethernet conseillé au-delà de 40 Mb/s", bitrateLabel(ml.bitrate_kbps),
          () => cycle("bitrate_kbps", BITRATES, -1, "Débit", bitrateLabel), () => cycle("bitrate_kbps", BITRATES, 1, "Débit", bitrateLabel)),
        choiceWrap("codec", opt.codec, "Codec vidéo", "HEVC/AV1 : meilleure image à débit égal, si les deux cartes graphiques le gèrent", (v) => CODECS[v]),
        choiceWrap("decoder", opt.decoder, "Décodage", "Carte graphique = moins de latence", (v) => DECODERS[v]),
        choiceWrap("audio", opt.audio, "Audio", null, (v) => AUDIO[v])),
      h("div", { class: "list" },
        toggle("hdr", "HDR", "Couleurs étendues : télé HDR et HEVC/AV1 requis"),
        toggle("yuv444", "Couleurs 4:4:4", "Texte plus net (bureau) ; demande plus de débit et un PC compatible"),
        toggle("vsync", "V-Sync", "Supprime les déchirures d'image ; désactiver = un peu moins de latence"),
        toggle("frame_pacing", "Régularité des images", "Image plus fluide, latence très légèrement plus élevée"),
        toggle("game_optimization", "Optimisations des jeux", "Sunshine adapte les réglages du jeu au flux"),
        toggle("audio_on_host", "Son sur le PC", "Le son reste aussi sur les haut-parleurs du PC"),
        toggle("multi_controller", "Plusieurs manettes", "Chaque manette devient un joueur sur le PC"),
        toggle("performance_overlay", "Statistiques à l'écran", "Débit, latence, images perdues : pour régler la qualité"),
        toggle("quit_after", "Fermer le jeu en quittant", "Ferme le jeu sur le PC à la fin du streaming"))),
    h("div", { class: "btn-row" }, btn("Réglages par défaut", () => save({
      resolution: "1080", fps: 60, bitrate_kbps: 0, audio: "stereo", codec: "auto", decoder: "auto", hdr: false, yuv444: false,
      vsync: true, frame_pacing: false, game_optimization: true, audio_on_host: false, multi_controller: true,
      performance_overlay: false, quit_after: false }, "Réglages par défaut rétablis"), { ico: "restart" })),
    h("p", { class: "muted small" }, "💡 Image qui saccade : baissez le débit ou passez en Économie. Image floue : montez le débit (et branchez un câble Ethernet). "
      + "Côté PC, l'interface web de Sunshine (https://<PC>:47990 → Configuration → Audio/Vidéo et NVENC/AMF/QuickSync) permet de choisir un préréglage d'encodage plus qualitatif."));

  const el = h("div", { class: "scroll" },
    h("div", { class: "crumb" }, "Streaming local"), h("h1", {}, "Moonlight"),
    h("div", { class: "btn-row", style: { marginTop: 0 } }, btn("Ajouter un hôte", () => addHost(), { kind: "primary", ico: "plus", def: true }), btn("Détecter sur le réseau", discover, { ico: "search" })),
    h("h2", {}, "Hôtes"),
    ml.hosts.length ? h("div", { class: "grid c3" }, ...ml.hosts.map(x => h("div", { class: "card", focus: true, onclick: () => openHost(x) },
      h("div", { class: "head" }, h("div", { class: "cico", html: icon("server") }), h("div", {}, h("div", { class: "title" }, x.name), h("div", { class: "sub" }, x.address))),
      h("div", { class: "foot" }, tag(x.paired ? "Appairé" : "À appairer", x.paired ? "ok" : "warn")))))
      : h("p", { class: "muted" }, "Aucun hôte. Installez Sunshine sur votre PC puis ajoutez son adresse."),
    h("div", { style: { height: "1.5rem" } }),
    quality,
  );
  return { el };
}
