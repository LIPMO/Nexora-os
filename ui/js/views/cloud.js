import { api } from "../api.js";
import { icon } from "../icons.js";
import { btn, closeModal, errorToast, h, openModal, tag, toast } from "../ui.js";

const STATUS = { official: ["Client officiel", "ok"], "web-unofficial": ["Web — Linux non garanti", "warn"] };

export default async function cloud({ app }) {
  const { services } = await api.get("/api/cloud/services");
  const open = (s) => {
    if (s.kind === "moonlight") return app.go("moonlight");
    let entry;
    const launch = async () => {
      closeModal(entry);
      try { await api.post(`/api/cloud/${s.id}/launch`); toast("Lancement", `${s.name} — maintenez le bouton Xbox pour revenir`); }
      catch (e) { errorToast(e, "Lancement impossible"); }
    };
    const [label, kind] = STATUS[s.status] || ["", ""];
    entry = openModal([
      h("h2", {}, s.name),
      h("div", { class: "tabs" }, tag(label, kind), s.min_bandwidth_mbps ? tag(`≥ ${s.min_bandwidth_mbps} Mb/s recommandés`, "info") : null),
      h("p", {}, s.compat),
      h("p", { class: "muted" }, `Prérequis : ${s.requires}`),
      h("p", { class: "muted small" }, "NEXORA ne demande ni ne stocke jamais vos mots de passe : la connexion se fait directement sur la page ou le client officiel du service, dans une session séparée."),
      h("div", { class: "btn-row" },
        s.installed ? btn("Lancer", launch, { kind: "primary", ico: "play", def: true })
          : btn("Installer depuis le Store", () => { closeModal(entry); app.go("store", { app: s.store }); }, { kind: "primary", ico: "download", def: true }),
        btn("Diagnostic réseau", async () => { closeModal(entry); app.go("settings", { section: "network" }); }, { ico: "wifi" })),
    ]);
  };
  const el = h("div", { class: "scroll" },
    h("div", { class: "crumb" }, "Jouer"),
    h("h1", {}, "Cloud Gaming & Streaming"),
    h("p", { class: "muted" }, "Jouez à des jeux récents sur une machine modeste : le rendu se fait sur un serveur ou sur votre PC."),
    h("div", { class: "grid c3", style: { marginTop: "1.4rem" } }, ...services.map((s, i) => {
      const [label, kind] = STATUS[s.status] || ["", ""];
      return h("div", { class: "card", focus: true, "data-focus-default": i === 0, onclick: () => open(s), style: { minHeight: "13rem" } },
        h("div", { class: "head" }, h("div", { class: "cico", style: { background: `${s.color}33`, color: "#fff" }, html: icon(s.kind === "web" ? "cloud" : "stream") }),
          h("div", {}, h("div", { class: "title" }, s.name), h("div", { class: "sub" }, s.requires))),
        h("div", { class: "foot" }, tag(label, kind), s.installed ? tag("Prêt", "ok") : tag("À installer", "")));
    })),
  );
  return { el };
}
