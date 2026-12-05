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

  const setOpt = async (key, values, labels) => {
    const cur = ml[key];
    const next = values[(values.indexOf(cur) + 1) % values.length];
    await api.patch("/api/settings", { moonlight: { [key]: next } });
    toast("Moonlight", `${labels} : ${next}`);
    app.refresh();
  };

  const el = h("div", { class: "scroll" },
    h("div", { class: "crumb" }, "Streaming local"), h("h1", {}, "Moonlight"),
    h("div", { class: "split", style: { height: "auto" } },
      h("div", { class: "panel" },
        h("h3", {}, "Qualité du flux"),
        h("div", { class: "list", style: { marginTop: "1rem" } },
          h("div", { class: "row-item", focus: true, onclick: () => setOpt("resolution", ["720", "1080", "1440", "2160"], "Résolution") }, h("div", { class: "grow" }, h("div", { class: "t" }, "Résolution")), tag(`${ml.resolution}p`, "info")),
          h("div", { class: "row-item", focus: true, onclick: () => setOpt("fps", [30, 60, 90, 120], "Images/s") }, h("div", { class: "grow" }, h("div", { class: "t" }, "Images par seconde")), tag(`${ml.fps}`, "info")),
          h("div", { class: "row-item", focus: true, onclick: () => setOpt("bitrate_kbps", [5000, 10000, 15000, 20000, 30000, 50000], "Débit") }, h("div", { class: "grow" }, h("div", { class: "t" }, "Débit")), tag(`${ml.bitrate_kbps / 1000} Mb/s`, "info")),
          h("div", { class: "row-item", focus: true, onclick: () => setOpt("audio", ["stereo", "5.1-surround", "7.1-surround"], "Audio") }, h("div", { class: "grow" }, h("div", { class: "t" }, "Audio")), tag(ml.audio, "info"))),
        h("p", { class: "muted small" }, "GT 710 : 1080p60 à 10–20 Mb/s en Ethernet est un bon point de départ.")),
      h("div", {},
        h("div", { class: "btn-row", style: { marginTop: 0 } }, btn("Ajouter un hôte", () => addHost(), { kind: "primary", ico: "plus", def: true }), btn("Détecter sur le réseau", discover, { ico: "search" })),
        h("h2", {}, "Hôtes"),
        ml.hosts.length ? h("div", { class: "grid c2" }, ...ml.hosts.map(x => h("div", { class: "card", focus: true, onclick: () => openHost(x) },
          h("div", { class: "head" }, h("div", { class: "cico", html: icon("server") }), h("div", {}, h("div", { class: "title" }, x.name), h("div", { class: "sub" }, x.address))),
          h("div", { class: "foot" }, tag(x.paired ? "Appairé" : "À appairer", x.paired ? "ok" : "warn")))))
          : h("p", { class: "muted" }, "Aucun hôte. Installez Sunshine sur votre PC puis ajoutez son adresse."))),
  );
  return { el };
}
