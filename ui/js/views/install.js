import { api, fmtBytes, trackJob } from "../api.js";
import { focusFirst } from "../focus.js";
import { btn, closeModal, confirmDialog, errorToast, h, keyboard, openModal, progressBlock, tag, toast } from "../ui.js";

/** Optional installation of NEXORA on a hard disk: erases ONE whole disk chosen by the user. */
export default async function install({ app }) {
  const el = h("div", { class: "page install scroll" });
  let busy = false;

  const askKeepData = (d) => new Promise((resolve) => {
    let entry;
    const done = (v) => { closeModal(entry); resolve(v); };
    const fits = d.fits_data !== false;
    entry = openModal([
      h("h2", {}, "Vos données"),
      h("p", { class: "muted" }, "Copier vos jeux, sauvegardes de partie, comptes et réglages actuels sur le disque ? "
        + "Les applications du Store seront à réinstaller (elles prendront alors la place du disque, pas de la clé)."),
      fits ? null : h("p", { class: "bad" }, `Vos données ne tiennent pas sur ce disque (${fmtBytes(status.space_needed.with_data)} nécessaires) : seule une installation vierge est possible.`),
      h("div", { class: "btn-row" },
        btn("Annuler", () => done(null), { def: true }),
        btn("Installation vierge", () => done(false)),
        fits ? btn("Copier mes données", () => done(true), { kind: "primary", ico: "check" }) : null),
    ], { small: true, onBack: () => done(null) });
  });

  async function choose(d) {
    if (busy) return;
    const name = `${d.model || d.path} (${fmtBytes(d.size)})`;
    const risks = d.warnings.length ? ` Attention : ${d.warnings.join(" ; ")}.` : "";
    if (!(await confirmDialog("Effacer ce disque ?", `TOUT le contenu du disque ${d.path} — ${name} — sera définitivement effacé, puis NEXORA y sera installé.${risks}`,
      { ok: "Continuer", danger: true }))) return;
    const keep = await askKeepData(d);
    if (keep === null) return;
    const word = await keyboard(`Dernière vérification : tapez ${status.confirm_word} pour effacer ${d.path}`,
      { maxLength: 12, hint: `Disque choisi : ${name}. Cette action est irréversible.` });
    if (word === null) return;
    if (word.trim().toUpperCase() !== status.confirm_word) return toast("Installation annulée", "Le mot de confirmation ne correspond pas.", "warning");
    busy = true;
    const prog = progressBlock();
    el.innerHTML = "";
    el.append(h("h1", {}, "Installation en cours"),
      h("p", {}, `Installation de NEXORA sur ${d.path} — ${name}. Comptez de 5 à 20 minutes selon le disque. N'éteignez pas l'ordinateur et ne retirez pas la clé.`),
      prog.el);
    try {
      await trackJob(await api.post("/api/system/install", { disk: d.path, size: d.size, keep_data: keep, confirm: true, confirm_text: word }), prog.update);
      finished(d, name);
    } catch (e) {
      busy = false;
      errorToast(e, "Installation");
      el.append(h("p", { class: "bad" }, `L'installation a échoué : ${e.message}. Le disque peut être incomplet ; NEXORA reste utilisable depuis la clé.`),
        h("div", { class: "btn-row" }, btn("Retour", () => draw(), { ico: "back", def: true })));
      focusFirst(el);
    }
  }

  function finished(d, name) {
    el.innerHTML = "";
    el.append(h("h1", {}, "Installation terminée ✓"),
      h("p", {}, `NEXORA est installé sur ${d.path} — ${name}.`),
      h("ol", {},
        h("li", {}, "Éteignez l'ordinateur et retirez la clé USB."),
        h("li", {}, "Rallumez : NEXORA démarre depuis le disque. Sinon, choisissez le disque (ou « NEXORA OS ») dans le menu de démarrage du PC (F12, F11, F8 ou Échap)."),
        h("li", {}, "Gardez la clé : elle sert toujours de système de secours.")),
      h("div", { class: "btn-row" },
        btn("Éteindre", () => power("poweroff"), { kind: "primary", ico: "power", def: true }),
        btn("Redémarrer", () => power("reboot"), { ico: "update" })));
    focusFirst(el);
  }

  async function power(action) {
    try { await api.post("/api/system/power", { action, confirm: true }); toast(action === "reboot" ? "Redémarrage…" : "Arrêt…"); }
    catch (e) { errorToast(e); }
  }

  let status;
  async function draw() {
    status = await api.get("/api/system/install");
    el.innerHTML = "";
    el.append(h("h1", {}, "Installer NEXORA OS sur un disque dur"));
    if (!status.live) {
      el.append(h("p", {}, status.installed ? "✓ NEXORA est déjà installé sur ce disque." : status.reason || "Installation indisponible."),
        h("div", { class: "btn-row" }, btn("Retour", () => app.back(), { ico: "back", def: true })));
      return focusFirst(el);
    }
    el.append(
      h("p", {}, "Pour avoir plus de place (Steam, jeux, applications), NEXORA peut être installé sur un disque de l'ordinateur. "
        + "Le disque choisi est entièrement effacé : pas de double démarrage avec Windows, pas de redimensionnement. "
        + "La clé USB n'est jamais modifiée et reste utilisable."),
      h("p", { class: "muted small" }, `Démarrage actuel : ${status.firmware === "uefi" ? "UEFI" : "BIOS (Legacy)"} · le disque démarrera en UEFI (Secure Boot compris) et en BIOS · taille minimale ${fmtBytes(status.min_size)}.`),
      h("h2", {}, "Choisissez le disque à effacer"));
    if (status.reason) el.append(h("p", { class: "bad" }, status.reason));
    const list = h("div", { class: "list" });
    for (const d of status.disks) {
      const parts = d.partitions.length ? d.partitions.map(p => `${p.label || p.path.split("/").pop()} (${p.fstype || "vide"}, ${fmtBytes(p.size)})`).join(", ") : "aucune partition";
      const roleTag = d.role === "external" ? tag("USB externe", "info") : tag("Disque interne", "");
      list.append(h("div", { class: "row-item", focus: d.eligible, onclick: d.eligible ? () => choose(d) : null },
        h("div", { class: "grow" },
          h("div", { class: "t" }, `${d.model || d.path} — ${fmtBytes(d.size)}`),
          h("div", { class: "s" }, `${d.path} · ${d.transport || "?"} · ${parts}`),
          d.reasons.length ? h("div", { class: "s bad" }, `Impossible : ${d.reasons.join(" ; ")}`) : null,
          d.warnings.length ? h("div", { class: "s warn" }, d.warnings.join(" · ")) : null),
        h("span", {}, roleTag, " ", d.eligible ? tag("Choisir", "ok") : tag("Non disponible", "bad"))));
    }
    if (!status.disks.length) list.append(h("p", { class: "muted" }, "Aucun disque détecté en dehors de la clé NEXORA."));
    el.append(list, h("div", { class: "btn-row" }, btn("Annuler", () => app.back(), { ico: "back" }),
      status.installer_mode ? btn("Utiliser NEXORA depuis la clé", () => app.go("home"), { ico: "home" }) : null));
    focusFirst(el);
  }

  await draw();
  return { el, hints: [], onBack: () => busy };
}
