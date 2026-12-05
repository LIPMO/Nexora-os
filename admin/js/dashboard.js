// NEXORA web dashboard — vanilla ES module, no build step.
// Authentication: HttpOnly session cookie + anti-CSRF header on every unsafe request.

const $ = (s, el = document) => el.querySelector(s);
const PAGES = [
  ["overview", "Vue d'ensemble"], ["games", "Jeux"], ["store", "Store"], ["network", "Réseau"], ["services", "Services"],
  ["remote", "Accès distant"], ["backups", "Sauvegardes"], ["updates", "Mises à jour"], ["logs", "Journaux"],
  ["users", "Comptes"], ["settings", "Réglages"], ["power", "Alimentation"],
];
let me = null;
let refreshTimer = null;

// --- helpers -------------------------------------------------------------------------
class ApiError extends Error { constructor(status, msg) { super(msg); this.status = status; } }

async function api(method, url, body, { form = false } = {}) {
  const opts = { method, credentials: "same-origin", headers: { "X-Nexora-CSRF": "1" } };
  if (body !== undefined) {
    if (form) opts.body = body;
    else { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(url, opts);
  let data = null;
  try { data = await r.json(); } catch { /* empty */ }
  if (!r.ok) {
    if (r.status === 401 && url !== "/api/auth/login") showLogin();
    const d = data && data.detail;
    throw new ApiError(r.status, typeof d === "string" ? d : Array.isArray(d) ? d.map(x => x.msg).join(", ") : `Erreur ${r.status}`);
  }
  return data;
}
const get = (u) => api("GET", u);
const post = (u, b = {}) => api("POST", u, b);

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
const tag = (t, k = "") => h("span", { class: `tag ${k}` }, t);
const btn = (label, fn, cls = "") => h("button", { class: `btn ${cls}`, type: "button", onclick: fn }, label);
const bar = (p) => h("div", { class: `bar ${p > 90 ? "bad" : p > 75 ? "warn" : ""}` }, h("i", { style: { width: `${Math.min(100, p || 0)}%` } }));
const can = (perm) => me && me.permissions.includes(perm);

function fmtBytes(b) {
  if (b == null) return "—";
  const u = ["o", "Ko", "Mo", "Go", "To"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(i && b < 10 ? 1 : 0)} ${u[i]}`;
}
const fmtDate = (ts) => ts ? new Date(ts * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—";
function fmtDuration(s) { const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d} j ${hh} h` : hh ? `${hh} h ${m} min` : `${m} min`; }

function toast(title, msg = "", kind = "") {
  const t = h("div", { class: `toast ${kind}` }, h("b", {}, title), msg ? h("div", { class: "muted small" }, msg) : null);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), kind === "error" ? 7000 : 4000);
}
const fail = (e, title = "Erreur") => toast(title, e.message || String(e), "error");

function dialog(title, content, actions = [["Fermer", null]]) {
  const d = $("#dialog");
  return new Promise((resolve) => {
    d.replaceChildren(h("h2", { style: { marginTop: 0 } }, title), ...[].concat(content),
      h("div", { class: "btns", style: { justifyContent: "flex-end", marginTop: "1.2rem" } },
        ...actions.map(([label, value, cls]) => btn(label, () => { d.close(); resolve(value); }, cls || ""))));
    d.onclose = () => resolve(null);
    d.showModal();
  });
}
const confirmBox = (title, text, ok = "Confirmer", danger = false) => dialog(title, h("p", {}, text), [["Annuler", false], [ok, true, danger ? "danger" : "primary"]]);

async function form(title, fields, okLabel = "Valider") {
  const inputs = fields.map(f => {
    const input = f.options ? h("select", { name: f.name }, ...f.options.map(([v, l]) => h("option", { value: v, selected: v === f.value }, l)))
      : h("input", { name: f.name, type: f.type || "text", value: f.value ?? "", autocomplete: f.autocomplete || "off", maxlength: f.max || 256, required: f.required, placeholder: f.placeholder || "" });
    return [f.name, input, h("label", {}, f.label, input)];
  });
  const res = await dialog(title, [...inputs.map(x => x[2])], [["Annuler", false], [okLabel, true, "primary"]]);
  if (!res) return null;
  return Object.fromEntries(inputs.map(([n, i]) => [n, i.value]));
}

async function trackJob(job, onUpdate) {
  let j = job;
  while (j.status === "queued" || j.status === "running") {
    onUpdate && onUpdate(j);
    await new Promise(r => setTimeout(r, 800));
    j = await get(`/api/jobs/${job.id}`);
  }
  onUpdate && onUpdate(j);
  if (j.status === "failed") throw new ApiError(500, j.error || "échec");
  return j;
}
function progressEl() {
  const b = h("div", { class: "bar" }, h("i", { style: { width: "0%" } }));
  const m = h("div", { class: "muted small" });
  return { el: h("div", { class: "progress" }, b, m), update: (j) => { b.firstChild.style.width = `${j.progress || 0}%`; m.textContent = `${j.progress || 0} % — ${j.message || j.status}`; } };
}
async function runJob(title, promise, container) {
  const p = progressEl();
  (container || $("#page")).prepend(h("div", { class: "card" }, h("b", {}, title), p.el));
  try { const j = await trackJob(await promise, p.update); toast(title, "Terminé"); return j; }
  catch (e) { fail(e, title); return null; }
}

// --- pages -----------------------------------------------------------------------------
const P = {};

P.overview = async (root) => {
  const [o, sess, hw] = await Promise.all([get("/api/system/overview"), get("/api/session/status"), get("/api/system/hardware")]);
  $("#host").textContent = `${o.hostname} · ${o.ip || "hors ligne"} · v${o.version}`;
  root.append(
    h("div", { class: "grid" },
      h("div", { class: "card stat" }, h("div", { class: "muted" }, "Processeur"), h("div", { class: "v" }, `${Math.round(o.cpu.percent)} %`), bar(o.cpu.percent), h("div", { class: "muted small" }, `${o.cpu.threads} threads · charge ${o.cpu.load.join(" / ")}`)),
      h("div", { class: "card stat" }, h("div", { class: "muted" }, "Mémoire"), h("div", { class: "v" }, `${Math.round(o.memory.percent)} %`), bar(o.memory.percent), h("div", { class: "muted small" }, `${fmtBytes(o.memory.used)} / ${fmtBytes(o.memory.total)}`)),
      h("div", { class: "card stat" }, h("div", { class: "muted" }, "Disponibilité"), h("div", { class: "v" }, fmtDuration(o.uptime_s)), h("div", { class: "muted small" }, o.live.live ? `Live USB${o.live.persistence_requested ? " · persistance demandée" : ""}` : "Hors Live")),
      h("div", { class: "card" }, h("div", { class: "muted" }, "En cours sur la TV"),
        sess.running ? [h("h3", { style: { margin: ".4rem 0" } }, sess.running.title), can("play") ? btn("Arrêter", async () => { try { await post("/api/session/stop"); toast("Application arrêtée"); render(); } catch (e) { fail(e); } }, "danger small") : null]
          : h("p", {}, sess.error ? sess.error : "Interface NEXORA"))),
    h("h2", {}, "Stockage"),
    h("div", { class: "grid" }, ...o.storage.map(s => h("div", { class: "card" }, h("b", {}, s.label), bar(s.percent), h("div", { class: "muted small" }, `${fmtBytes(s.used)} / ${fmtBytes(s.total)} (${Math.round(s.percent)} %)`)))),
    h("h2", {}, "Matériel"),
    h("div", { class: "card" }, h("dl", { class: "kv" }, h("dt", {}, "Processeur"), h("dd", {}, hw.cpu.model),
      ...hw.gpus.flatMap(g => [h("dt", {}, "GPU"), h("dd", {}, `${g.model} — pilote ${g.driver || "aucun"}`, g.notes ? h("div", { class: "muted small" }, g.notes) : null)]),
      ...o.temperatures.slice(0, 5).flatMap(t => [h("dt", {}, t.label), h("dd", {}, `${t.current} °C`)]),
      h("dt", {}, "Noyau"), h("dd", {}, o.kernel))),
  );
  refreshTimer = setTimeout(() => { if (location.hash === "#overview" && !$("#dialog").open) render(); }, 10000);
};

P.games = async (root) => {
  const lib = await get("/api/games/library");
  const sel = h("select", {}, ...lib.systems.map(s => h("option", { value: s.id }, `${s.name}${s.ready ? "" : " (émulateur à installer)"}`)));
  const kind = h("select", {}, h("option", { value: "rom" }, "Jeu (ROM / image disque)"), h("option", { value: "bios" }, "BIOS"));
  const file = h("input", { type: "file", multiple: true });
  const status = h("div", {});
  const upload = async (files) => {
    if (!can("admin")) return toast("Accès refusé", "Compte administrateur requis", "error");
    for (const f of files) {
      const p = progressEl(); status.append(h("div", { class: "card" }, h("b", {}, f.name), p.el));
      try {
        await new Promise((resolve, reject) => {
          const fd = new FormData(); fd.append("system", sel.value); fd.append("kind", kind.value); fd.append("file", f);
          const x = new XMLHttpRequest();
          x.open("POST", "/api/games/import"); x.setRequestHeader("X-Nexora-CSRF", "1");
          x.upload.onprogress = (e) => e.lengthComputable && p.update({ progress: Math.round(e.loaded / e.total * 100), message: `${fmtBytes(e.loaded)} / ${fmtBytes(e.total)}` });
          x.onload = () => { if (x.status < 300) resolve(); else { let m = `Erreur ${x.status}`; try { m = JSON.parse(x.responseText).detail || m; } catch { /* */ } reject(new Error(m)); } };
          x.onerror = () => reject(new Error("connexion interrompue"));
          x.send(fd);
        });
        p.update({ progress: 100, message: "importé" });
      } catch (e) { p.update({ progress: 0, message: e.message }); fail(e, f.name); }
    }
    toast("Import terminé"); setTimeout(render, 600);
  };
  const drop = h("div", { class: "drop", ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); upload([...e.dataTransfer.files]); } }, "Glissez vos fichiers ici, ou utilisez le bouton ci-dessus.");
  file.addEventListener("change", () => upload([...file.files]));
  root.append(
    h("div", { class: "notice" }, "NEXORA ne fournit aucun jeu ni BIOS commercial. Importez uniquement des sauvegardes de jeux que vous possédez légalement."),
    can("admin") ? h("div", { class: "card" }, h("h3", {}, "Importer"), h("div", { class: "row" }, h("label", {}, "Système", sel), h("label", {}, "Type", kind), h("label", {}, "Fichiers", file)), drop, status) : null,
    h("p", { class: "muted small" }, `Jeux : ${fmtBytes(lib.usage?.roms_bytes)} · espace libre : ${fmtBytes(lib.usage?.free_bytes)} · dossier : ${lib.rom_dir}`),
    ...lib.systems.filter(s => s.count || (s.bios || []).length).map(s => h("div", {},
      h("h2", {}, `${s.name} `, tag(`${s.count} jeu(x)`, s.count ? "ok" : ""), " ", s.ready ? null : tag("émulateur manquant", "warn")),
      (s.bios || []).length ? h("p", { class: "small" }, "BIOS : ", ...s.bios.map(b => [tag(`${b.file} ${!b.present ? "absent" : b.valid === false ? "empreinte inconnue" : "✓"}`, b.present && b.valid !== false ? "ok" : b.required ? "bad" : "warn"), " "])) : null,
      s.games.length ? h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Titre"), h("th", {}, "Fichier"), h("th", {}, "Taille"), h("th", {}, "")),
        ...s.games.map(g => h("tr", {}, h("td", {}, g.title, g.favorite ? " ★" : ""), h("td", { class: "mono" }, g.file), h("td", {}, fmtBytes(g.size)),
          h("td", {}, can("play") ? btn("Lancer sur la TV", async () => { try { await post(`/api/games/${g.id}/launch`); toast("Lancement", g.title); } catch (e) { fail(e); } }, "small") : null, " ",
            can("admin") ? btn("Supprimer", async () => { if (await confirmBox("Supprimer", `Supprimer « ${g.title} » ? Les sauvegardes de partie sont conservées.`, "Supprimer", true)) { try { await api("DELETE", `/api/games/${g.id}`); render(); } catch (e) { fail(e); } } }, "danger small") : null))))) : null)),
  );
};

P.store = async (root) => {
  const data = await get("/api/store/catalog");
  const q = h("input", { placeholder: "Rechercher…", type: "search" });
  const cat = h("select", {}, h("option", { value: "" }, "Toutes catégories"), ...Object.entries(data.categories).map(([k, v]) => h("option", { value: k }, v)));
  const list = h("div", {});
  const draw = async () => {
    const params = new URLSearchParams({ q: q.value }); if (cat.value) params.set("category", cat.value);
    const r = await get(`/api/store/catalog?${params}`);
    list.replaceChildren(h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Application"), h("th", {}, "Source"), h("th", {}, "État"), h("th", {}, "")),
      ...r.apps.map(a => h("tr", {},
        h("td", {}, h("b", {}, a.name), h("div", { class: "muted small" }, a.summary), a.compat?.notes ? h("div", { class: "small", style: { color: "var(--warn)" } }, a.compat.notes) : null),
        h("td", {}, tag(a.source.type === "flatpak" ? "Flathub" : a.source.type === "apt" ? "Debian" : "Dépôt", "info")),
        h("td", {}, a.job ? tag(`${a.job.progress} %`, "info") : a.installed ? tag(`Installée${a.version ? " " + a.version : ""}`, "ok") : tag("—")),
        h("td", { style: { whiteSpace: "nowrap" } }, can("store.install") && !a.job ? [
          !a.installed ? btn("Installer", () => act(a, "install"), "primary small") : btn("Mettre à jour", () => act(a, "update"), "small"), " ",
          a.installed && !a.protected && can("admin") ? btn("Désinstaller", () => act(a, "remove"), "danger small") : null] : null))))));
  };
  const act = async (a, action) => {
    if (action === "remove" && !(await confirmBox("Désinstaller", `Désinstaller ${a.name} ?`, "Désinstaller", true))) return;
    try { await runJob(`${a.name} — ${{ install: "installation", update: "mise à jour", remove: "désinstallation" }[action]}`, post(`/api/store/apps/${a.id}/${action}`, action === "remove" ? { confirm: true } : {}), list); }
    finally { draw(); }
  };
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(draw, 250); }); cat.addEventListener("change", draw);
  const hist = h("div", {});
  root.append(h("div", { class: "row" }, h("label", {}, "Recherche", q), h("label", {}, "Catégorie", cat)), list, h("h2", {}, "Historique"), hist);
  await draw();
  const { history } = await get("/api/store/history");
  hist.append(history.length ? h("div", { class: "table-wrap" }, h("table", {}, ...history.slice(0, 30).map(r => h("tr", {}, h("td", {}, fmtDate(r.ts)), h("td", {}, r.name), h("td", {}, r.action), h("td", {}, tag(r.status === "done" ? "réussi" : "échec", r.status === "done" ? "ok" : "bad")), h("td", { class: "muted small" }, r.detail || "")))))
    : h("p", { class: "muted" }, "Aucune opération."));
};

P.network = async (root) => {
  const [st, pr] = await Promise.all([get("/api/network/status"), get("/api/network/profiles")]);
  const manage = can("network.manage");
  root.append(
    h("div", { class: "grid" }, ...st.devices.map(d => h("div", { class: "card" }, h("h3", {}, `${d.type === "wifi" ? "Wi-Fi" : d.type === "ethernet" ? "Ethernet" : d.type} · ${d.device}`),
      tag(d.state === "connected" ? "connecté" : d.state, d.state === "connected" ? "ok" : ""),
      h("dl", { class: "kv", style: { marginTop: ".6rem" } }, h("dt", {}, "Connexion"), h("dd", {}, d.connection || "—"), h("dt", {}, "IPv4"), h("dd", {}, (d.ipv4 || []).join(", ") || "—"),
        h("dt", {}, "Passerelle"), h("dd", {}, d.gateway || "—"), h("dt", {}, "DNS"), h("dd", {}, (d.dns || []).join(", ") || "—")),
      manage ? h("div", { class: "btns" }, d.state === "connected" ? btn("Déconnecter", async () => { if (await confirmBox("Déconnecter", `Déconnecter ${d.device} ? Si vous utilisez cette connexion, le dashboard deviendra injoignable.`, "Déconnecter", true)) { try { await post("/api/network/disconnect", { device: d.device }); render(); } catch (e) { fail(e); } } }, "small danger")
        : btn("Reconnecter", async () => { try { await post("/api/network/reconnect", { device: d.device }); render(); } catch (e) { fail(e); } }, "small")) : null))),
    h("div", { class: "btns" },
      btn("Diagnostic complet", async () => {
        try { const d = await get("/api/network/diagnose"); dialog("Diagnostic réseau", h("table", {}, ...d.steps.map(s => h("tr", {}, h("td", {}, s.name), h("td", {}, tag(s.ok ? "OK" : "problème", s.ok ? "ok" : "bad")), h("td", { class: "small" }, s.detail || "", s.advice ? h("div", { class: "muted" }, s.advice) : null))))); } catch (e) { fail(e); }
      }, "primary"),
      btn("Tester la latence", async () => { try { const p = await get("/api/network/ping"); toast("Latence", p.ok ? `${p.avg_ms} ms, perte ${p.loss} %` : "injoignable", p.ok ? "" : "error"); } catch (e) { fail(e); } }),
      manage ? btn(st.wifi_enabled ? "Couper le Wi-Fi" : "Activer le Wi-Fi", async () => { try { await post("/api/network/wifi/radio", { enabled: !st.wifi_enabled }); render(); } catch (e) { fail(e); } }) : null),
  );
  if (manage && st.wifi_enabled) {
    const wl = h("div", {}, h("p", { class: "muted" }, "Recherche des réseaux Wi-Fi…"));
    root.append(h("h2", {}, "Réseaux Wi-Fi"), wl);
    get("/api/network/wifi").then(({ networks }) => {
      wl.replaceChildren(h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Réseau"), h("th", {}, "Signal"), h("th", {}, "Sécurité"), h("th", {}, "")),
        ...networks.map(n => h("tr", {}, h("td", {}, n.ssid, n.in_use ? [" ", tag("connecté", "ok")] : null), h("td", {}, `${n.signal} %`), h("td", {}, n.security),
          h("td", {}, n.in_use ? null : btn("Se connecter", () => wifiConnect(n.ssid, n.secure), "small")))))),
      btn("Réseau masqué…", () => wifiConnect(null, true, true), "small"));
    }).catch(e => wl.replaceChildren(h("p", { class: "muted" }, e.message)));
  }
  root.append(h("h2", {}, "Profils enregistrés"), h("div", { class: "table-wrap" }, h("table", {}, ...pr.profiles.map(p => h("tr", {}, h("td", {}, p.name), h("td", {}, p.type), h("td", {}, p.active ? tag("actif", "ok") : ""),
    h("td", {}, can("admin") && !p.type.includes("loopback") ? btn("DNS…", async () => {
      const f = await form(`DNS de « ${p.name} »`, [{ name: "servers", label: "Serveurs (séparés par des virgules, vide = automatique)", placeholder: "1.1.1.1, 9.9.9.9" }]);
      if (!f) return; try { await post("/api/network/dns", { uuid: p.uuid, servers: f.servers.split(/[ ,]+/).filter(Boolean) }); toast("DNS mis à jour"); } catch (e) { fail(e); }
    }, "small") : null, " ", manage ? btn("Oublier", async () => { if (await confirmBox("Oublier", `Supprimer le profil « ${p.name} » ?`, "Oublier", true)) { try { await api("DELETE", `/api/network/profiles/${p.uuid}`); render(); } catch (e) { fail(e); } } }, "small danger") : null))))));
};

async function wifiConnect(ssid, secure, hidden = false) {
  const fields = [];
  if (hidden) fields.push({ name: "ssid", label: "Nom du réseau (SSID)", required: true, max: 32 });
  if (secure) fields.push({ name: "password", label: "Mot de passe", type: "password", autocomplete: "new-password", max: 63 });
  const f = fields.length ? await form(hidden ? "Réseau masqué" : `Connexion à « ${ssid} »`, fields, "Se connecter") : {};
  if (!f) return;
  toast("Connexion en cours…", hidden ? f.ssid : ssid);
  try { await post("/api/network/wifi/connect", { ssid: hidden ? f.ssid : ssid, password: f.password || null, hidden }); toast("Connecté", hidden ? f.ssid : ssid); render(); }
  catch (e) { fail(e, "Wi-Fi"); }
}

P.services = async (root) => {
  const { services } = await get("/api/system/services");
  root.append(h("p", { class: "muted" }, "Seuls les services nécessaires sont actifs. Les services essentiels ne peuvent pas être désactivés."),
    h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Service"), h("th", {}, "État"), h("th", {}, "Activé"), h("th", {}, "")),
      ...services.map(s => h("tr", {}, h("td", {}, h("b", {}, s.name), h("div", { class: "muted small" }, `${s.desc} — ${s.unit}`)),
        h("td", {}, tag(s.installed ? s.state : "non installé", s.active ? "ok" : s.state === "failed" ? "bad" : "")),
        h("td", {}, s.toggle && s.installed && can("services") ? h("button", { class: `switch ${s.enabled && s.active ? "on" : ""}`, "aria-label": `Activer ${s.name}`, onclick: async () => {
          const en = !(s.enabled && s.active);
          if (s.unit === "nexora-admin.service" && !en && !(await confirmBox("Désactiver le dashboard", "Vous perdrez l'accès à cette page. Réactivation possible depuis la console.", "Désactiver", true))) return;
          try { await post(`/api/system/services/${s.unit}`, { enabled: en }); render(); } catch (e) { fail(e); }
        } }) : s.enabled ? "oui" : "non"),
        h("td", {}, can("services") && s.installed ? btn("Redémarrer", async () => { try { await post(`/api/system/services/${s.unit}/restart`); toast(s.name, "Redémarré"); render(); } catch (e) { fail(e); } }, "small") : null))))));
};

P.remote = async (root) => {
  const [r, o] = await Promise.all([get("/api/remote/status"), get("/api/system/overview")]);
  const host = location.hostname;
  root.append(
    h("div", { class: "grid" },
      h("div", { class: "card" }, h("h3", {}, "Terminal SSH"), tag(r.ssh.active ? "actif" : "désactivé", r.ssh.active ? "ok" : ""),
        h("p", {}, r.ssh.active ? h("code", { class: "mono" }, `ssh ${r.ssh.user}@${host}`) : "Activez-le pour administrer NEXORA en ligne de commande depuis le réseau local."),
        h("p", { class: "muted small" }, `Utilisateur : ${r.ssh.user} · mot de passe : celui du compte administrateur · réseau local uniquement · blocage après échecs répétés.`),
        ...r.ssh.fingerprints.map(f => h("div", { class: "mono muted" }, f)),
        can("admin") ? h("div", { class: "btns" }, btn(r.ssh.active ? "Désactiver SSH" : "Activer SSH", async () => { try { await post("/api/remote/ssh", { enabled: !r.ssh.active }); render(); } catch (e) { fail(e); } }, r.ssh.active ? "danger" : "primary")) : null),
      h("div", { class: "card" }, h("h3", {}, "Partage d'écran"), tag(r.vnc.active ? `actif — ${r.vnc.mode === "control" ? "contrôle" : "lecture seule"}` : "arrêté", r.vnc.active ? "ok" : ""),
        r.vnc.active ? h("div", {}, h("p", {}, "Visionneuse web : ", h("a", { href: `https://${host}:${r.vnc.web_port}/vnc.html?autoconnect=1&resize=scale&view_only=${r.vnc.mode === "control" ? 0 : 1}`, target: "_blank", rel: "noopener" }, `https://${host}:${r.vnc.web_port}/vnc.html`)),
          h("p", {}, "Client VNC : ", h("code", { class: "mono" }, `${host}:${r.vnc.port}`)), r.vnc.password ? h("p", {}, "Mot de passe de session : ", h("code", { class: "mono" }, r.vnc.password)) : null,
          h("p", { class: "muted small" }, `${r.vnc.clients} client(s) connecté(s). Le mot de passe change à chaque démarrage du partage.`)) : h("p", { class: "muted" }, "Démarre en lecture seule. Le contrôle exige une validation sur la TV."),
        can("admin") ? h("div", { class: "btns" },
          btn(r.vnc.active ? "Arrêter le partage" : "Démarrer (lecture seule)", async () => { try { await post(r.vnc.active ? "/api/remote/vnc/stop" : "/api/remote/vnc/start"); render(); } catch (e) { fail(e); } }, r.vnc.active ? "danger" : "primary"),
          r.vnc.active && r.vnc.mode !== "control" ? btn("Demander le contrôle", requestControl) : null) : null)),
    h("p", { class: "muted small" }, `Adresse de ce dashboard : https://${o.ip || host}:${location.port || 443} et https://${o.hostname}.local:${location.port || 443}`),
  );
};

async function requestControl() {
  try {
    const { request } = await post("/api/remote/vnc/request-control");
    toast("Demande envoyée", "Acceptez la demande sur la TV avec la manette (120 s).");
    for (let i = 0; i < 65; i++) {
      await new Promise(r => setTimeout(r, 2000));
      const s = await get(`/api/remote/vnc/requests/${request}`);
      if (s.status === "approved") { toast("Contrôle autorisé", "Reconnectez la visionneuse."); render(); return; }
      if (s.status === "denied" || s.status === "expired") { toast("Contrôle refusé", s.status === "expired" ? "Délai dépassé" : "Refusé sur la TV", "warning"); return; }
    }
  } catch (e) { fail(e); }
}

P.backups = async (root) => {
  const b = await get("/api/backups");
  root.append(
    h("div", { class: "btns" },
      can("backup") ? btn("Sauvegarder maintenant", async () => { await runJob("Sauvegarde", post("/api/backups", { label: "Dashboard" })); render(); }, "primary") : null,
      can("admin") ? btn(`Sauvegarde automatique : ${b.settings.auto ? "activée" : "désactivée"}`, async () => { try { await api("PATCH", "/api/settings", { backup: { auto: !b.settings.auto } }); render(); } catch (e) { fail(e); } }) : null),
    h("p", { class: "muted small" }, `Sections par défaut : ${b.default_sections.join(", ")}. Automatique toutes les 3 h si quelque chose a changé ; ${b.settings.keep} automatiques conservées ; les sauvegardes manuelles et la dernière sauvegarde valide ne sont jamais supprimées.`),
    b.backups.length ? h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Date"), h("th", {}, "Type"), h("th", {}, "Contenu"), h("th", {}, "Taille"), h("th", {}, "État"), h("th", {}, "")),
      ...b.backups.map(x => h("tr", {}, h("td", {}, fmtDate(x.created)), h("td", {}, x.kind, x.label ? h("div", { class: "muted small" }, x.label) : null), h("td", { class: "small" }, (x.sections || []).join(", ")),
        h("td", {}, fmtBytes(x.size)), h("td", {}, tag(x.valid ? "valide" : "invalide", x.valid ? "ok" : "bad")),
        h("td", { style: { whiteSpace: "nowrap" } }, can("backup") ? [
          btn("Vérifier", async () => { try { const v = await post(`/api/backups/${x.id}/verify`); v.valid ? toast("Sauvegarde intègre", "SHA-256 conforme") : toast("Sauvegarde corrompue", v.problems.join(" ; "), "error"); } catch (e) { fail(e); } }, "small"), " ",
          btn("Restaurer", async () => { if (await confirmBox("Restaurer", "Les fichiers actuels seront remplacés par ceux de la sauvegarde. Une sauvegarde de sécurité est créée avant.", "Restaurer", true)) { await runJob("Restauration", post(`/api/backups/${x.id}/restore`, { confirm: true })); render(); } }, "small"), " ",
          btn("Supprimer", async () => { if (await confirmBox("Supprimer", "Suppression définitive de cette sauvegarde ?", "Supprimer", true)) { try { await post(`/api/backups/${x.id}/delete`, { confirm: true }); render(); } catch (e) { fail(e); } } }, "small danger")] : null)))))
      : h("p", { class: "muted" }, "Aucune sauvegarde pour l'instant."));
};

P.updates = async (root) => {
  const [pf, nx] = await Promise.all([get("/api/updates/preflight"), get("/api/updates/nexora")]);
  const out = h("div", {});
  const waitNewVersion = async (from) => {
    for (let i = 0; i < 120; i++) {
      await new Promise(r => setTimeout(r, 3000));
      try { const hh = await get("/api/health"); if (hh.version && hh.version !== from) return hh.version; } catch { /* restarting */ }
    }
    return null;
  };
  root.append(
    h("div", { class: "card" },
      h("b", {}, "NEXORA"),
      h("p", {}, nx.available ? `Nouvelle version disponible : ${nx.latest} (installée : ${nx.current}).` : `Version ${nx.current}${nx.latest ? " — à jour." : "."}`),
      nx.error ? h("p", { class: "muted small" }, `Vérification impossible : ${nx.error}`) : null,
      nx.available && nx.notes && nx.notes.length ? h("ul", { class: "small" }, ...nx.notes.slice(0, 15).map(n => h("li", {}, n))) : null,
      h("label", { class: "small" }, h("input", { type: "checkbox", checked: nx.auto !== false, onchange: async (e) => {
        try { await api("PATCH", "/api/settings", { updates: { auto_nexora: e.target.checked } }); toast("Réglage enregistré"); } catch (err) { fail(err); }
      } }), " Installer automatiquement les nouvelles versions de NEXORA (quand aucun jeu n'est lancé, après sauvegarde)"),
      nx.available ? h("div", { class: "btns" }, btn(`Installer NEXORA ${nx.latest}`, async () => {
        if (!(await confirmBox("Mettre à jour NEXORA", `Installer la version ${nx.latest} sur la console ? Une sauvegarde est faite avant ; l'interface redémarre d'elle-même.`, "Mettre à jour"))) return;
        try { const j = await post("/api/updates/nexora", { confirm: true }); toast("Mise à jour de NEXORA", "Téléchargement et installation en cours…"); try { await trackJob(j, () => {}); } catch { /* API restart */ } }
        catch (e) { return fail(e); }
        const v = await waitNewVersion(nx.current);
        if (v) { toast("NEXORA mis à jour", `Version ${v}`); render(); } else toast("Mise à jour", "Toujours en cours ou interrompue : consultez les journaux.");
      }, "primary")) : null),
    h("h3", {}, "Système (Debian, pilotes, applications)"),
    h("div", { class: `notice ${pf.ok ? "ok" : ""}` }, pf.ok ? "Prêt pour une mise à jour." : h("div", {}, "Mise à jour impossible pour l'instant :", h("ul", {}, ...pf.problems.map(p => h("li", {}, p))))),
    h("p", { class: "muted" }, `Espace libre : ${fmtBytes(pf.free)} · persistance ${pf.persistence ? "active" : "inactive"}. Procédure : signatures des dépôts vérifiées, sauvegarde automatique, installation, contrôle, réparation si nécessaire.`),
    h("div", { class: "btns" },
      btn("Rechercher les mises à jour", async () => {
        const j = await runJob("Recherche de mises à jour", post("/api/updates/check"), out);
        if (j) out.prepend(h("div", { class: "card" }, h("b", {}, `${j.result.count} mise(s) à jour disponible(s)`), h("ul", { class: "small" }, ...j.result.apt.slice(0, 50).map(x => h("li", {}, `${x.package} → ${x.version}`)), ...(j.result.flatpak || []).map(x => h("li", {}, `${x.ref || x.application} (Flathub)`)))));
      }),
      btn("Installer les mises à jour", async () => { if (await confirmBox("Mettre à jour NEXORA", "Ne débranchez pas la clé USB pendant l'opération. Une sauvegarde sera créée avant.", "Mettre à jour", true)) await runJob("Mise à jour du système", post("/api/updates/run", { confirm: true }), out); }, "primary")),
    out);
};

P.logs = async (root) => {
  const unitSel = h("select", {}, h("option", { value: "" }, "Journal NEXORA (événements)"));
  const prio = h("select", {}, h("option", { value: "" }, "Toutes priorités"), h("option", { value: "warning" }, "Avertissements et erreurs"), h("option", { value: "err" }, "Erreurs"));
  const box = h("div", {});
  const draw = async () => {
    try {
      if (!unitSel.value) {
        const { events } = await get("/api/system/events?limit=200");
        box.replaceChildren(h("div", { class: "table-wrap" }, h("table", {}, ...events.map(e => h("tr", {}, h("td", { class: "small" }, fmtDate(e.ts)), h("td", {}, tag(e.level, { warning: "warn", error: "bad" }[e.level] || "")), h("td", { class: "small" }, e.category), h("td", {}, e.message), h("td", { class: "muted small" }, e.actor || ""))))));
      } else {
        const params = new URLSearchParams({ unit: unitSel.value, lines: 300 }); if (prio.value) params.set("priority", prio.value);
        const { entries } = await get(`/api/system/logs?${params}`);
        const pre = h("pre", { class: "log" }, ...entries.map(e => h("div", { class: `p${e.priority}` }, `${new Date(e.ts * 1000).toLocaleTimeString("fr-FR")} ${e.message}`)));
        box.replaceChildren(pre); pre.scrollTop = pre.scrollHeight;
      }
    } catch (e) { box.replaceChildren(h("p", { class: "muted" }, e.message)); }
  };
  if (can("logs")) {
    const { units } = await get("/api/system/logs?lines=10").catch(() => ({ units: [] }));
    units.forEach(u => unitSel.append(h("option", { value: u }, u)));
  }
  unitSel.addEventListener("change", draw); prio.addEventListener("change", draw);
  root.append(h("div", { class: "row" }, h("label", {}, "Source", unitSel), h("label", {}, "Priorité", prio), btn("Actualiser", draw)), box);
  await draw();
};

P.users = async (root) => {
  if (!can("users")) { root.append(h("p", {}, "Réservé aux administrateurs.")); return; }
  const u = await get("/api/users");
  root.append(
    h("div", { class: "btns" },
      btn("Ajouter un compte", async () => {
        const f = await form("Nouveau compte", [{ name: "username", label: "Nom d'utilisateur", required: true, max: 32 }, { name: "password", label: "Mot de passe (8 caractères min.)", type: "password", autocomplete: "new-password" },
          { name: "role", label: "Rôle", options: [["viewer", "Lecture seule"], ["admin", "Administrateur"]], value: "viewer" }], "Créer");
        if (!f) return; try { await post("/api/users", f); toast("Compte créé", f.username); render(); } catch (e) { fail(e); }
      }, "primary"),
      btn("Changer mon mot de passe", async () => {
        const f = await form("Changer le mot de passe", [{ name: "old_password", label: "Mot de passe actuel", type: "password", autocomplete: "current-password" }, { name: "new_password", label: "Nouveau mot de passe", type: "password", autocomplete: "new-password" }, { name: "confirm", label: "Confirmation", type: "password", autocomplete: "new-password" }]);
        if (!f) return; if (f.new_password !== f.confirm) return toast("Les mots de passe diffèrent", "", "error");
        try { await post("/api/auth/password", { old_password: f.old_password, new_password: f.new_password }); toast("Mot de passe modifié", "Reconnectez-vous."); showLogin(); } catch (e) { fail(e); }
      })),
    h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Compte"), h("th", {}, "Rôle"), h("th", {}, "Créé"), h("th", {}, "")),
      ...u.users.map(x => h("tr", {}, h("td", {}, x.username, x.username === me.username ? " (vous)" : ""), h("td", {}, tag(x.role === "admin" ? "administrateur" : "lecture seule", x.role === "admin" ? "warn" : "info")), h("td", {}, fmtDate(x.created)),
        h("td", {}, x.username !== me.username ? btn("Supprimer", async () => { if (await confirmBox("Supprimer le compte", `Supprimer « ${x.username} » ?`, "Supprimer", true)) { try { await api("DELETE", `/api/users/${encodeURIComponent(x.username)}`); render(); } catch (e) { fail(e); } } }, "small danger") : null))))),
    h("h2", {}, "Sessions actives"),
    h("div", { class: "table-wrap" }, h("table", {}, h("tr", {}, h("th", {}, "Compte"), h("th", {}, "Origine"), h("th", {}, "Adresse"), h("th", {}, "Dernière activité"), h("th", {}, "Expiration")),
      ...u.sessions.map(s => h("tr", {}, h("td", {}, s.username), h("td", {}, s.origin), h("td", { class: "mono" }, s.ip), h("td", {}, fmtDate(s.last_seen)), h("td", {}, fmtDate(s.expires)))))),
  );
};

P.settings = async (root) => {
  const { settings: s, accents } = await get("/api/settings");
  const save = async (patch, msg = "Réglage enregistré") => { try { await api("PATCH", "/api/settings", patch); toast(msg); render(); } catch (e) { fail(e); } };
  const admin = can("admin");
  const host = h("input", { value: s.hostname, maxlength: 63 });
  const tz = h("input", { value: s.timezone, maxlength: 64 });
  const accent = h("select", {}, ...Object.keys(accents).map(a => h("option", { value: a, selected: a === s.theme.accent }, a)));
  const perf = h("select", {}, ...[["auto", "Automatique"], ["light", "Léger"], ["performance", "Performance"]].map(([v, l]) => h("option", { value: v, selected: v === s.performance.profile }, l)));
  const keep = h("input", { type: "number", min: 1, max: 30, value: s.backup.keep });
  const wp = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
  wp.addEventListener("change", async () => {
    if (!wp.files[0]) return;
    const fd = new FormData(); fd.append("file", wp.files[0]);
    try { const r = await api("POST", "/api/wallpapers", fd, { form: true }); await save({ theme: { wallpaper: `user/${r.name}` } }, "Fond d'écran appliqué sur la TV"); } catch (e) { fail(e); }
  });
  root.append(
    h("div", { class: "grid" },
      h("div", { class: "card" }, h("h3", {}, "Système"),
        h("label", {}, "Nom de la machine (nexora.local)", host), h("label", {}, "Fuseau horaire", tz),
        admin ? btn("Enregistrer", () => save({ hostname: host.value.trim(), timezone: tz.value.trim() }), "primary") : null),
      h("div", { class: "card" }, h("h3", {}, "Apparence de la TV"),
        h("label", {}, "Couleur d'accent", accent), h("label", {}, "Fond d'écran personnalisé", wp),
        btn("Appliquer", () => save({ theme: { accent: accent.value } }), "primary")),
      h("div", { class: "card" }, h("h3", {}, "Performances et sauvegardes"),
        h("label", {}, "Profil", perf), h("label", {}, "Sauvegardes automatiques conservées", keep),
        admin ? btn("Enregistrer", () => save({ performance: { profile: perf.value }, backup: { keep: Number(keep.value) } }), "primary") : null)),
  );
};

P.power = async (root) => {
  const act = async (action, label) => {
    if (!(await confirmBox(label, `${label} NEXORA maintenant ? Les jeux en cours seront fermés.`, label, true))) return;
    try { await post("/api/system/power", { action, confirm: true }); toast(label, "Commande envoyée"); } catch (e) { fail(e); }
  };
  root.append(h("p", {}, "Les données sont synchronisées sur la clé USB avant l'arrêt."),
    can("power") ? h("div", { class: "btns" }, btn("Redémarrer", () => act("reboot", "Redémarrer")), btn("Éteindre", () => act("poweroff", "Éteindre"), "danger")) : h("p", { class: "muted" }, "Réservé aux administrateurs."));
};

// --- shell -------------------------------------------------------------------------------
function showLogin() {
  me = null;
  $("#shell").hidden = true; $("#login").hidden = false;
  $("#login-form [name=username]").focus();
}

async function render() {
  clearTimeout(refreshTimer);
  const page = (location.hash || "#overview").slice(1);
  const def = PAGES.find(p => p[0] === page) || PAGES[0];
  $("#page-title").textContent = def[1];
  document.title = `${def[1]} — NEXORA`;
  for (const a of $("#menu").children) a.classList.toggle("active", a.dataset.page === def[0]);
  $("#shell").classList.remove("menu-open");
  const root = h("div", {}, h("p", { class: "muted" }, "Chargement…"));
  $("#page").replaceChildren(root);
  try { const content = h("div", {}); await P[def[0]](content); root.replaceChildren(content); }
  catch (e) { if (e.status !== 401) root.replaceChildren(h("div", { class: "notice" }, e.message)); }
}

async function start() {
  try { me = (await get("/api/auth/me")).user; } catch { showLogin(); return; }
  if (!me || me.role === "console") { showLogin(); return; }
  $("#login").hidden = true; $("#shell").hidden = false;
  $("#whoami").textContent = `${me.username} · ${me.role === "admin" ? "administrateur" : "lecture seule"}`;
  $("#menu").replaceChildren(...PAGES.map(([id, label]) => h("a", { href: `#${id}`, "data-page": id }, label)));
  render();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("#login-error").textContent = "";
  try {
    await post("/api/auth/login", { username: f.get("username"), password: f.get("password") });
    e.target.reset();
    start();
  } catch (err) { $("#login-error").textContent = err.message; }
});
$("#logout").addEventListener("click", async () => { try { await post("/api/auth/logout"); } catch { /* */ } showLogin(); });
$("#menu-toggle").addEventListener("click", () => $("#shell").classList.toggle("menu-open"));
window.addEventListener("hashchange", () => me && render());
start();
