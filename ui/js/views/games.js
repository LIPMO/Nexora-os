import { api, fmtBytes, fmtDate, fmtDuration } from "../api.js";
import { icon } from "../icons.js";
import { btn, closeModal, confirmDialog, errorToast, h, keyboard, openModal, tag, toast } from "../ui.js";

let cache = null;

async function library(force = false) {
  if (!cache || force) cache = await api.get("/api/games/library");
  return cache;
}

function howToAdd(lib) {
  return h("div", { class: "panel", style: { marginTop: "1.4rem" } },
    h("h3", {}, "Ajouter vos jeux"),
    h("p", { class: "muted" }, "NEXORA ne fournit aucun jeu ni BIOS commercial. Ajoutez vos propres sauvegardes de jeux obtenues légalement :"),
    h("ul", { class: "muted" },
      h("li", {}, "depuis le dashboard web (téléphone ou PC) : Jeux → Importer ;"),
      h("li", {}, `ou en copiant les fichiers dans ${lib.rom_dir}/<système>/ (accès SSH) ;`),
      h("li", {}, "les BIOS vont dans Games/bios (vérification MD5 automatique)."),
    ));
}

function playtimePanel(stats) {
  if (!stats || !stats.games.length) return null;
  const max = Math.max(60, ...stats.days.map(d => d.seconds));
  const dayName = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "short" });
  return h("div", { class: "panel playtime" },
    h("div", {},
      h("h3", {}, "Temps de jeu"),
      h("div", { class: "nums" },
        h("div", { class: "num" }, h("b", {}, fmtDuration(stats.today_seconds)), h("span", {}, "aujourd'hui")),
        h("div", { class: "num" }, h("b", {}, fmtDuration(stats.week_seconds)), h("span", {}, "7 derniers jours")),
        h("div", { class: "num" }, h("b", {}, fmtDuration(stats.total_seconds)), h("span", {}, `au total · ${stats.sessions} parties`)))),
    h("div", { class: "week", title: "7 derniers jours" }, ...stats.days.map(d => h("div", { class: "day" },
      h("div", { class: "bar", style: { height: `${Math.round((d.seconds / max) * 100)}%` }, title: fmtDuration(d.seconds) }),
      h("small", {}, dayName(d.date))))),
    h("ul", { class: "top-played" }, ...stats.games.slice(0, 5).map(g => h("li", {},
      h("span", {}, `${g.running ? "▶ " : ""}${g.title}`), h("span", {}, fmtDuration(g.total))))));
}

export default async function games({ app, params }) {
  const lib = await library(!params.system);
  if (params.system) return systemView(app, lib, params.system);
  const stats = await api.get("/api/games/stats").catch(() => null);
  const fold = (x) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  async function search() {
    const q = await keyboard("Rechercher un jeu", { maxLength: 40, hint: "Titre ou partie du titre, toutes consoles confondues" });
    if (!q || !q.trim()) return;
    const words = fold(q).split(/\s+/).filter(Boolean);
    const hits = lib.systems.flatMap(sys => sys.games.filter(g => words.every(w => fold(`${g.title} ${sys.short} ${sys.name}`).includes(w))).map(g => [sys, g]));
    if (!hits.length) return toast("Aucun jeu trouvé", `« ${q} »`, "warning");
    let entry;
    entry = openModal([
      h("h2", {}, `${hits.length} résultat${hits.length > 1 ? "s" : ""} pour « ${q} »`),
      h("div", { class: "grid c3", style: { maxHeight: "60vh", overflow: "auto" } }, ...hits.slice(0, 60).map(([sys, g], i) =>
        h("div", { class: "card", focus: true, "data-focus-default": i === 0, onclick: () => { closeModal(entry); gameDialog(app, sys, g); } },
          h("div", { class: "title" }, g.title),
          h("div", { class: "foot" }, tag(sys.short, sys.ready ? "ok" : "warn"), g.favorite ? tag("★ Favori") : null)))),
    ]);
  }
  const withGames = lib.systems.filter(s => s.count > 0);
  const others = lib.systems.filter(s => s.count === 0);
  const card = (s) => h("div", { class: "card sys-card", focus: true, onclick: () => app.go("games", { system: s.id }) },
    h("span", { class: "stripe", style: { background: s.color } }),
    h("span", { class: "short" }, s.short),
    h("div", { class: "title" }, s.name),
    h("div", { class: "foot" },
      tag(`${s.count} jeu${s.count > 1 ? "x" : ""}`, s.count ? "ok" : ""),
      s.ready ? null : tag("Émulateur à installer", "warn"),
      s.bios_missing.length ? tag("BIOS manquant", "bad") : null));
  const el = h("div", { class: "scroll" },
    h("div", { class: "crumb" }, "Bibliothèque"),
    h("h1", {}, "Jeux"),
    h("p", { class: "muted" }, `${lib.total} jeux · ${fmtBytes(lib.usage.roms_bytes)} utilisés · ${fmtBytes(lib.usage.free_bytes)} libres`),
    lib.total ? h("div", { class: "btn-row" },
      btn("Rechercher un jeu", search, { ico: "search" }),
      lib.total > 1 ? btn("Jeu au hasard", () => {
        const all = withGames.flatMap(sys => sys.ready ? sys.games.map(g => [sys, g]) : []);
        if (!all.length) return toast("Aucun jeu prêt", "Installez l'émulateur d'un système depuis le Store.");
        const [sys, g] = all[Math.floor(Math.random() * all.length)];
        gameDialog(app, sys, g);
      }, { ico: "play" }) : null) : null,
    playtimePanel(stats),
    withGames.length ? [h("h2", {}, "Mes systèmes"), h("div", { class: "grid c4" }, ...withGames.map(card))]
      : h("div", { class: "empty" }, h("div", { html: icon("games") }), h("h2", {}, "Votre bibliothèque est vide"), h("p", {}, "Ajoutez des jeux pour commencer.")),
    h("h2", {}, "Tous les systèmes"),
    h("div", { class: "grid c4" }, ...others.map(card)),
    howToAdd(lib),
  );
  return { el, hints: lib.total ? [["X", "Rechercher"]] : [], onOptions: lib.total ? search : undefined };
}

function systemView(app, lib, systemId) {
  const s = lib.systems.find(x => x.id === systemId);
  if (!s) { app.back(); return { el: h("div") }; }
  let filter = "all";
  const grid = h("div", { class: "grid c5" });
  const renderGrid = () => {
    grid.innerHTML = "";
    const list = s.games.filter(g => filter === "all" || g.favorite);
    if (!list.length) grid.append(h("p", { class: "muted" }, filter === "fav" ? "Aucun favori." : "Aucun jeu pour ce système."));
    for (const g of list) {
      grid.append(h("div", { class: "card game-card", focus: true, onclick: () => gameDialog(app, s, g) },
        g.cover ? h("div", { class: "cover", style: { backgroundImage: `url("/api/games/cover/${g.cover}")` } })
          : h("div", { class: "cover placeholder", style: { background: `linear-gradient(150deg, ${s.color}55, #0b0f14)` } }, s.short),
        g.favorite ? h("span", { class: "fav", html: icon("star") }) : null,
        h("div", { class: "meta" }, h("div", { class: "title" }, g.title))));
    }
  };
  renderGrid();
  const emus = s.emulators.map(e => tag(`${e.type === "libretro" ? "RetroArch · " + e.core.replace("_libretro.so", "") : e.command[0]}${e.available ? "" : " (non installé)"}`, e.available ? "ok" : "warn"));
  const el = h("div", { class: "scroll" },
    h("div", { class: "crumb" }, "Jeux"),
    h("h1", {}, s.name),
    h("div", { class: "tabs" }, ...emus,
      s.bios.length ? tag(s.bios_missing.length ? `BIOS manquants : ${s.bios_missing.join(", ")}` : "BIOS présents", s.bios_missing.length ? "bad" : "ok") : null),
    s.notes ? h("p", { class: "muted" }, s.notes) : null,
    !s.ready ? h("div", { class: "btn-row" }, btn("Installer l'émulateur depuis le Store", () => app.go("store", { app: s.emulators[0].store }), { kind: "primary", ico: "download" })) : null,
    h("h2", {}, `${s.count} jeu${s.count > 1 ? "x" : ""}`),
    grid,
  );
  return {
    el, hints: [["X", "Favoris"]],
    onOptions: () => { filter = filter === "all" ? "fav" : "all"; renderGrid(); toast(filter === "fav" ? "Favoris uniquement" : "Tous les jeux"); },
  };
}

function gameDialog(app, s, g) {
  let entry;
  const launch = async (emulator) => {
    closeModal(entry);
    try {
      await api.post(`/api/games/${g.id}/launch`, emulator == null ? {} : { emulator });
      toast("Lancement", `${g.title} — maintenez le bouton Xbox pour quitter`);
    } catch (e) { errorToast(e, "Lancement impossible"); }
  };
  const fav = async () => {
    await api.post(`/api/games/${g.id}/favorite`, { favorite: !g.favorite });
    g.favorite = !g.favorite;
    closeModal(entry);
    toast(g.favorite ? "Ajouté aux favoris" : "Retiré des favoris");
    cache = null; app.refresh();
  };
  const del = async () => {
    if (!(await app.requireAdmin())) return;
    if (!(await confirmDialog("Supprimer le jeu", `Supprimer définitivement « ${g.title} » de la clé ?`, { ok: "Supprimer", danger: true }))) return;
    try { await api.del(`/api/games/${g.id}`); closeModal(entry); toast("Jeu supprimé"); cache = null; app.refresh(); } catch (e) { errorToast(e); }
  };
  entry = openModal([
    h("div", { class: "crumb" }, s.name),
    h("h2", {}, g.title),
    h("dl", { class: "kv" }, h("dt", {}, "Fichier"), h("dd", {}, g.file), h("dt", {}, "Taille"), h("dd", {}, fmtBytes(g.size)),
      h("dt", {}, "Temps de jeu"), h("dd", {}, g.play_seconds >= 60 ? fmtDuration(g.play_seconds) : "Jamais joué"),
      g.last_played ? [h("dt", {}, "Dernière partie"), h("dd", {}, fmtDate(g.last_played))] : null),
    h("div", { class: "btn-row" },
      btn("Jouer", () => launch(null), { kind: "primary", ico: "play", def: true }),
      ...(s.emulators.length > 1 ? s.emulators.map((e, i) => e.available ? btn(`Avec ${e.core ? e.core.replace("_libretro.so", "") : e.command[0]}`, () => launch(i)) : null) : []),
      btn(g.favorite ? "Retirer des favoris" : "Favori", fav, { ico: "star" }),
      btn("Supprimer", del, { kind: "danger", ico: "trash" })),
    h("p", { class: "muted small", style: { marginTop: "1.4rem" } }, "En jeu : View + Menu pour quitter RetroArch, View + Y pour son menu, ou maintenez le bouton Xbox."),
  ]);
}
