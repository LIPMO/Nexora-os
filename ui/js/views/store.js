import { api, fmtDate, trackJob } from "../api.js";
import { icon } from "../icons.js";
import { btn, closeModal, confirmDialog, errorToast, h, keyboard, openModal, progressBlock, tag, toast } from "../ui.js";

const CAT_ICONS = { gaming: "games", games: "star", emulators: "pad", multimedia: "play", creation: "palette", communication: "users",
  internet: "link", network: "wifi", administration: "server", utilities: "tools", system: "cpu", personalization: "palette" };

export default async function store({ app, params }) {
  let tab = params.tab || "featured", query = "";
  const data = await api.get("/api/store/catalog?featured=true");
  const TABS = ["featured", "all", ...Object.keys(data.categories), "installed", "updates", "history"];
  const names = { featured: "À la une", all: `Tout (${data.total})`, installed: "Installées", updates: "Mises à jour", history: "Historique", ...data.categories };
  const tabsEl = h("div", { class: "tabs" });
  const body = h("div", {});

  const renderTabs = () => {
    tabsEl.innerHTML = "";
    tabsEl.append(h("span", { class: "lb" }, "LB"),
      ...TABS.map(t => h("span", { class: `chip ${t === tab ? "active" : ""}`, focus: true, onclick: () => { tab = t; render(); } }, names[t])),
      h("span", { class: "lb" }, "RB"),
      h("span", { class: "chip", focus: true, onclick: search, html: icon("search").replace("<svg", '<svg style="width:1.1rem;height:1.1rem;vertical-align:-.2rem"') + (query ? ` « ${query} »` : " Rechercher") }));
  };

  const appCard = (a) => h("div", { class: "card", focus: true, onclick: () => detail(app, a.id, render), style: { minHeight: "10rem" } },
    h("div", { class: "head" }, h("div", { class: "cico", html: icon(CAT_ICONS[a.category] || "store") }),
      h("div", {}, h("div", { class: "title" }, a.name), h("div", { class: "sub" }, a.summary))),
    h("div", { class: "foot" },
      a.job ? tag(`${a.job.progress} %`, "info") : a.installed ? tag("Installée", "ok") : tag(a.source.type === "flatpak" ? "Flathub" : "Debian", ""),
      a.verified ? tag("✓ Éditeur vérifié", "info") : null,
      a.compat && a.compat.notes ? tag("Note de compatibilité", "warn") : null));

  async function render() {
    renderTabs();
    body.innerHTML = "";
    try {
      if (tab === "history") {
        const { history } = await api.get("/api/store/history");
        body.append(history.length ? h("div", { class: "list" }, ...history.map(r => h("div", { class: "row-item", focus: true },
          h("div", { class: "grow" }, h("div", { class: "t" }, `${r.name} — ${{ install: "installation", remove: "désinstallation", update: "mise à jour" }[r.action]}`),
            h("div", { class: "s" }, `${fmtDate(r.ts)}${r.detail ? " · " + r.detail : ""}`)), tag(r.status === "done" ? "Réussi" : "Échec", r.status === "done" ? "ok" : "bad"))))
          : h("p", { class: "muted" }, "Aucune opération pour l'instant."));
      } else if (tab === "updates") {
        body.append(h("p", { class: "muted" }, h("span", { class: "spinner" }), "  Vérification des mises à jour (sources signées)…"));
        const { updates } = await api.get("/api/store/updates");
        body.innerHTML = "";
        body.append(updates.length ? h("div", { class: "list" }, ...updates.map(u => h("div", { class: "row-item", focus: true, onclick: () => detail(app, u.id, render) },
          h("div", { class: "grow" }, h("div", { class: "t" }, u.name), h("div", { class: "s" }, u.version ? `Nouvelle version : ${u.version}` : "Mise à jour disponible")), tag("Mettre à jour", "info"))))
          : h("p", { class: "muted" }, "Toutes vos applications sont à jour."));
      } else if (tab === "featured" && !query) {
        const r = await api.get("/api/store/catalog?featured=true");
        body.append(
          h("p", { class: "muted" }, `${data.total} applications vérifiées (dépôts Debian signés et Flathub). Sélection pour jouer, regarder et discuter :`),
          h("div", { class: "grid c3" }, ...r.apps.map(appCard)),
          h("h2", {}, "Catégories"),
          h("div", { class: "grid c4" }, ...Object.entries(data.categories).map(([id, name]) => h("div", { class: "card", focus: true, onclick: () => { tab = id; render(); } },
            h("div", { class: "head" }, h("div", { class: "cico", html: icon(CAT_ICONS[id] || "store") }),
              h("div", {}, h("div", { class: "title" }, name), h("div", { class: "sub" }, `${data.counts[id] || 0} applications`)))))));
      } else {
        const q = new URLSearchParams({ q: query });
        if (!["all", "installed", "featured"].includes(tab)) q.set("category", tab);
        if (tab === "installed") q.set("installed_only", "true");
        const r = await api.get(`/api/store/catalog?${q}`);
        body.append(r.apps.length ? h("div", { class: "grid c3" }, ...r.apps.map(appCard)) : h("p", { class: "muted" }, "Aucune application."));
      }
    } catch (e) { errorToast(e); }
  }

  async function search() {
    const q = await keyboard("Rechercher une application", { value: query });
    if (q === null) return;
    query = q.trim(); tab = query ? "all" : "featured"; render();
  }

  const el = h("div", { class: "scroll" }, h("div", { class: "crumb" }, "NEXORA Store"), h("h1", {}, "Store"), tabsEl, body);
  await render();
  if (params.app) setTimeout(() => detail(app, params.app, render), 50);
  const cycle = (d) => { tab = TABS[(TABS.indexOf(tab) + d + TABS.length) % TABS.length]; render(); };
  return { el, hints: [["LB", "Onglet préc."], ["RB", "Onglet suiv."], ["X", "Rechercher"]], onLB: () => cycle(-1), onRB: () => cycle(1), onOptions: search };
}

async function detail(app, id, onChange) {
  let a;
  try { a = await api.get(`/api/store/apps/${id}`); } catch (e) { return errorToast(e); }
  let entry;
  const prog = progressBlock();
  const actions = h("div", { class: "btn-row" });
  const run = async (action) => {
    if (action === "remove" && !(await confirmDialog("Désinstaller", `Désinstaller ${a.name} ?`, { ok: "Désinstaller", danger: true }))) return;
    try {
      const job = await api.post(`/api/store/apps/${id}/${action}`, action === "remove" ? { confirm: true } : {});
      actions.replaceChildren(h("span", { class: "muted" }, h("span", { class: "spinner" }), "  Opération en cours — vous pouvez quitter cette page."));
      entry.modal.append(prog.el);
      await trackJob(job, (j) => prog.update(j));
      toast(a.name, { install: "Installée", remove: "Désinstallée", update: "Mise à jour" }[action]);
      closeModal(entry); onChange && onChange();
    } catch (e) { errorToast(e, a.name); closeModal(entry); onChange && onChange(); }
  };
  const launchable = a.launch && a.installed;
  actions.append(
    !a.installed ? btn("Installer", () => run("install"), { kind: "primary", ico: "download", def: true }) : null,
    launchable ? btn("Lancer", async () => { closeModal(entry); try { await api.post(`/api/apps/${id}/launch`); toast("Lancement", a.name); } catch (e) { errorToast(e); } }, { kind: "primary", ico: "play", def: true }) : null,
    a.installed ? btn("Mettre à jour", () => run("update"), { ico: "update", def: !launchable }) : null,
    a.installed && !a.protected ? btn("Désinstaller", () => run("remove"), { kind: "danger", ico: "trash" }) : null,
  );
  const c = a.compat || {};
  entry = openModal([
    h("div", { class: "crumb" }, a.category),
    h("h2", {}, a.name),
    h("div", { class: "tabs" }, tag(a.source.type === "flatpak" ? "Flathub (signé)" : a.source.type === "apt" ? "Debian (signé)" : "Dépôt", "info"),
      a.verified ? tag("✓ Éditeur vérifié par Flathub", "ok") : null,
      a.installed ? tag(`Installée${a.version ? " · " + a.version : ""}`, "ok") : null, tag(a.license || "", ""), a.size_mb ? tag(`~${a.size_mb} Mo`, "") : null),
    h("p", {}, a.description),
    h("dl", { class: "kv" },
      h("dt", {}, "Compatibilité"), h("dd", {}, `RAM ≥ ${c.min_ram_gb || 1} Go · GPU : ${{ any: "tous", opengl2: "OpenGL 2", opengl3: "OpenGL 3", vulkan: "Vulkan" }[c.gpu] || c.gpu || "tous"}`),
      c.notes ? h("dt", {}, "Note") : null, c.notes ? h("dd", {}, c.notes) : null,
      a.dependencies.length ? h("dt", {}, "Dépendances") : null, a.dependencies.length ? h("dd", {}, a.dependencies.map(d => `${d.name}${d.installed ? " ✓" : ""}`).join(", ")) : null,
      h("dt", {}, "Source"), h("dd", {}, a.source.type === "apt" ? `apt : ${a.source.packages.join(", ")}` : a.source.ref || a.source.remote),
      h("dt", {}, "Site"), h("dd", {}, a.homepage)),
    a.job ? h("p", { class: "muted" }, "Une opération est déjà en cours pour cette application.") : actions,
  ]);
}
