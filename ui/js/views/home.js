import { api, fmtDuration } from "../api.js";
import { icon } from "../icons.js";
import { t } from "../i18n.js";
import { btn, errorToast, h, tag, toast } from "../ui.js";

const TILES = {
  games: { ico: "games", title: "Jeux", sub: "Rétro-gaming et émulateurs", view: "games" },
  cloud: { ico: "cloud", title: "Cloud Gaming", sub: "Xbox, GeForce NOW, Steam", view: "cloud" },
  moonlight: { ico: "stream", title: "Moonlight", sub: "Streaming depuis votre PC", view: "moonlight" },
  store: { ico: "store", title: "Store", sub: "Applications et émulateurs", view: "store" },
  settings: { ico: "settings", title: "Paramètres", sub: "Thème, réseau, manette", view: "settings" },
  admin: { ico: "admin", title: "Administration", sub: "Système, sécurité, serveur", view: "admin", admin: true },
};

export default async function home({ app }) {
  const [recent, session, lib] = await Promise.all([
    api.get("/api/games/recent").catch(() => ({ recent: [] })),
    api.get("/api/session/status").catch(() => ({ running: null })),
    api.get("/api/games/library").catch(() => null),
  ]);
  const hour = new Date().getHours();
  const tiles = (app.settings.home.tiles || Object.keys(TILES)).filter(k => TILES[k]);
  const open = async (def) => {
    if (def.admin && !(await app.requireAdmin())) return;
    app.go(def.view);
  };
  const running = session.running;

  const launchRecent = async (r) => {
    try {
      if (r.kind === "game") await api.post(`/api/games/${r.item_id}/launch`);
      else if (r.kind === "cloud") await api.post(`/api/cloud/${r.item_id}/launch`);
      else if (r.kind === "app") await api.post(`/api/apps/${r.item_id}/launch`);
      else return app.go("moonlight");
      toast("Lancement", r.title);
    } catch (e) { errorToast(e, "Lancement impossible"); }
  };

  const el = h("div", { class: "home" },
    h("div", { class: "hero-line" },
      h("h1", {}, `${t(hour < 18 && hour > 4 ? "Bonjour" : "Bonsoir")} 👋`),
      h("span", { class: "muted" }, lib ? `${lib.total} jeu${lib.total > 1 ? "x" : ""} dans la bibliothèque` : ""),
    ),
    running ? h("div", { class: "now-playing" },
      h("span", { html: icon("play") }),
      h("div", { style: { flex: 1 } }, h("div", { style: { fontWeight: 700 } }, running.title), h("div", { class: "muted small" }, "En cours d'exécution")),
      btn("Reprendre", async () => { try { await api.post("/api/session/focus/app"); } catch (e) { errorToast(e); } }, { kind: "primary", ico: "play" }),
      btn("Quitter", async () => { try { await api.post("/api/session/stop"); toast("Application fermée"); app.refresh(); } catch (e) { errorToast(e); } }, { kind: "danger", ico: "stop" }),
    ) : null,
    h("div", { class: "tiles" }, ...tiles.map((k, i) => {
      const d = TILES[k];
      return h("div", { class: "tile", focus: true, "data-focus-default": i === 0 && !running, onclick: () => open(d) },
        h("div", { class: "glow" }),
        h("div", { class: "ico", html: icon(d.ico) }),
        d.admin ? h("span", { class: "badge" }, tag("Y", "warn")) : null,
        h("h3", {}, t(d.title)), h("p", {}, t(d.sub)));
    })),
    h("div", { class: "shelf" },
      h("h2", {}, t("Continuer à jouer")),
      recent.recent.length
        ? h("div", { class: "shelf-row" }, ...recent.recent.map(r => h("div", { class: "mini", focus: true, onclick: () => launchRecent(r) },
          h("span", { class: "k" }, { game: "Jeu", cloud: "Cloud", app: "Application", moonlight: "Moonlight" }[r.kind] || r.kind),
          h("span", { class: "t" }, r.title),
          h("span", { class: "p" }, r.play_seconds >= 60 ? `▶ ${fmtDuration(r.play_seconds)}` : "▶ Jouer"))))
        : h("p", { class: "muted" }, "Vos derniers jeux et services apparaîtront ici."),
    ),
  );
  return { el };
}
