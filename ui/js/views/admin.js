import { api, fmtBytes, fmtDate, fmtDuration, trackJob } from "../api.js";
import { focus } from "../focus.js";
import { icon } from "../icons.js";
import { bar, btn, closeModal, confirmDialog, errorToast, h, infoDialog, keyboard, openModal, pinPad, progressBlock, tag, toast } from "../ui.js";

const SECTIONS = [
  ["system", "Système", "cpu"], ["services", "Services", "server"], ["remote", "Serveur et accès distant", "terminal"],
  ["storage", "Disques et persistance", "usb"], ["backups", "Sauvegardes", "backup"], ["updates", "Mises à jour", "update"],
  ["performance", "Performances", "bolt"], ["security", "Sécurité", "lock"], ["logs", "Journaux", "logs"], ["maintenance", "Maintenance", "tools"],
];

export default async function admin({ app, params }) {
  if (!(await app.requireAdmin())) { setTimeout(() => app.back(), 0); return { el: h("div") }; }
  let section = params.section || "system";
  const side = h("div", { class: "side" });
  const content = h("div", { class: "scroll" });
  let timer = null;

  const row = (title, sub, right, onclick) => h("div", { class: "row-item", focus: !!onclick, onclick },
    h("div", { class: "grow" }, h("div", { class: "t" }, title), sub ? h("div", { class: "s" }, sub) : null), right);
  const toggle = (on) => h("span", { class: `toggle ${on ? "on" : ""}` });
  const job = async (title, promise) => {
    let entry;
    const prog = progressBlock();
    entry = openModal([h("h2", {}, title), prog.el, h("p", { class: "muted small" }, "L'opération continue même si vous fermez cette fenêtre."),
      h("div", { class: "btn-row" }, btn("Masquer", () => closeModal(entry), { def: true }))], { small: true });
    try { const j = await trackJob(await promise, prog.update); toast(title, "Terminé"); closeModal(entry); return j; }
    catch (e) { closeModal(entry); errorToast(e, title); return null; }
  };

  const R = {
    async system() {
      const [o, hw] = await Promise.all([api.get("/api/system/overview"), api.get("/api/system/hardware")]);
      return [h("h1", {}, "Système"),
        h("div", { class: "grid c3" },
          h("div", { class: "panel stat" }, h("span", { class: "muted" }, "CPU"), h("span", { class: "v" }, `${Math.round(o.cpu.percent)} %`), bar(o.cpu.percent), h("span", { class: "muted small" }, `${o.cpu.threads} threads · charge ${o.cpu.load.join(" / ")}`)),
          h("div", { class: "panel stat" }, h("span", { class: "muted" }, "RAM"), h("span", { class: "v" }, `${Math.round(o.memory.percent)} %`), bar(o.memory.percent), h("span", { class: "muted small" }, `${fmtBytes(o.memory.used)} / ${fmtBytes(o.memory.total)}`)),
          h("div", { class: "panel stat" }, h("span", { class: "muted" }, "Disponibilité"), h("span", { class: "v", style: { fontSize: "1.5rem" } }, fmtDuration(o.uptime_s)), h("span", { class: "muted small" }, `${o.hostname} · ${o.ip || "hors ligne"}`))),
        h("h2", {}, "Stockage"), h("div", { class: "grid c3" }, ...o.storage.map(s => h("div", { class: "panel" }, h("div", {}, s.label), h("div", { class: "muted small" }, `${fmtBytes(s.used)} / ${fmtBytes(s.total)}`), bar(s.percent)))),
        h("h2", {}, "Matériel"),
        h("div", { class: "panel" }, h("dl", { class: "kv" }, h("dt", {}, "Processeur"), h("dd", {}, hw.cpu.model),
          ...hw.gpus.flatMap(g => [h("dt", {}, "Carte graphique"), h("dd", {}, `${g.model} (pilote ${g.driver || "aucun"})`), ...(g.notes ? [h("dt", {}, ""), h("dd", { class: "muted" }, g.notes)] : [])]),
          ...o.temperatures.slice(0, 6).flatMap(t => [h("dt", {}, t.label), h("dd", {}, `${t.current} °C`)])))];
    },

    async services() {
      const { services } = await api.get("/api/system/services");
      return [h("h1", {}, "Services"), h("p", { class: "muted" }, "Seuls les services nécessaires sont actifs par défaut. Les services essentiels ne peuvent pas être désactivés."),
        h("div", { class: "list" }, ...services.map(s => row(s.name, `${s.desc} — ${s.unit} · ${s.state}${s.installed ? "" : " (non installé)"}`,
          s.toggle ? toggle(s.enabled && s.active) : tag(s.active ? "Actif" : s.state, s.active ? "ok" : "warn"),
          s.toggle && s.installed ? async () => {
            const enable = !(s.enabled && s.active);
            if (!(await confirmDialog(enable ? "Activer" : "Désactiver", `${enable ? "Activer" : "Désactiver"} « ${s.name} » ?`, { ok: enable ? "Activer" : "Désactiver", danger: !enable }))) return;
            try { await api.post(`/api/system/services/${s.unit}`, { enabled: enable }); toast(s.name, enable ? "Activé" : "Désactivé"); draw(); } catch (e) { errorToast(e); }
          } : null)))];
    },

    async remote() {
      const [r, o] = await Promise.all([api.get("/api/remote/status"), api.get("/api/system/overview")]);
      const url = o.ip ? `https://${o.ip}:8443` : "—";
      return [h("h1", {}, "Serveur et accès distant"),
        h("div", { class: "panel" }, h("h3", {}, "Dashboard web"),
          h("p", {}, "Depuis un téléphone, une tablette ou un PC du même réseau :"),
          h("div", { class: "big-pin", style: { fontSize: "2.4rem", letterSpacing: ".1rem" } }, url),
          h("p", { class: "muted small" }, `Également : https://${o.hostname}.local:8443 — certificat auto-signé généré sur cette clé (empreinte affichée dans Sécurité). Accès limité au réseau local.`)),
        h("h2", {}, "Terminal distant (SSH)"),
        h("div", { class: "list" },
          row("Serveur SSH", r.ssh.active ? `ssh ${r.ssh.user}@${o.ip || o.hostname} — réseau local uniquement, anti-intrusion actif` : "Désactivé (recommandé si inutilisé)", toggle(r.ssh.active), async () => {
            const en = !r.ssh.active;
            if (!(await confirmDialog("Terminal SSH", en ? "Activer le serveur SSH (réseau local uniquement) ? Utilisateur : nxadmin, mot de passe administrateur." : "Désactiver le serveur SSH ?", { ok: en ? "Activer" : "Désactiver", danger: en }))) return;
            try { await api.post("/api/remote/ssh", { enabled: en }); draw(); } catch (e) { errorToast(e); }
          }),
          ...r.ssh.fingerprints.map(f => row("Empreinte de la clé hôte", f, null, null))),
        h("h2", {}, "Partage d'écran"),
        h("div", { class: "list" },
          row("Visualisation à distance (VNC / navigateur)", r.vnc.active ? `Mode ${r.vnc.mode === "control" ? "contrôle" : "lecture seule"} · ${r.vnc.clients} client(s) · mot de passe : ${r.vnc.password || "—"}` : "Arrêté",
            toggle(r.vnc.active), async () => {
              try { r.vnc.active ? await api.post("/api/remote/vnc/stop") : await api.post("/api/remote/vnc/start"); draw(); } catch (e) { errorToast(e); }
            }),
          r.vnc.active ? row("Ouvrir depuis un navigateur", `https://${o.ip}:6080/vnc.html — ou un client VNC sur ${o.ip}:5900`, null, null) : null),
        h("p", { class: "muted small" }, "Le partage démarre en lecture seule. Une prise de contrôle doit être acceptée sur cet écran à chaque demande.")];
    },

    async storage() {
      const [{ disks }, p] = await Promise.all([api.get("/api/system/disks"), api.get("/api/system/persistence")]);
      const roleTag = { boot: [p.installed ? "Disque système NEXORA" : "Clé NEXORA", "ok"], external: ["USB externe", "info"], internal: ["Disque interne", "warn"] };
      return [h("h1", {}, "Disques et persistance"),
        h("div", { class: "panel" }, h("h3", {}, "Persistance USB"),
          p.installed ? h("p", {}, "Non utilisée : NEXORA est installé sur disque.") : p.active ? h("p", {}, `Active sur ${p.device} — ${fmtBytes(p.used)} utilisés / ${fmtBytes(p.size)} · état : ${p.state || "?"}`)
            : p.device ? h("p", {}, `Partition ${p.device} présente mais non active : redémarrez NEXORA.`)
              : h("p", {}, p.can_create ? `Non configurée. ${fmtBytes(p.free_space)} libres sur la clé peuvent accueillir vos données.` : `Indisponible : ${p.reason || ""}`),
          p.can_create ? h("div", { class: "btn-row" }, btn("Créer la persistance", async () => {
            if (!(await confirmDialog("Créer la persistance", `Une partition ext4 « nexora-data » sera créée dans l'espace libre de la clé ${p.boot_disk}. Les disques internes ne sont jamais modifiés. Continuer ?`, { ok: "Créer", danger: true }))) return;
            const j = await job("Création de la persistance", api.post("/api/system/persistence/setup", { confirm: true }));
            if (j) infoDialog("Persistance prête", h("p", {}, "Redémarrez NEXORA pour l'activer."));
          }, { kind: "primary", ico: "usb" })) : null),
        h("div", { class: "panel" }, h("h3", {}, "Installation sur disque dur"),
          p.installed ? h("p", {}, "✓ NEXORA est installé sur disque.")
            : h("p", {}, "Manque de place sur la clé ? NEXORA peut être installé sur un disque entier de l'ordinateur (le disque choisi est effacé)."),
          p.installed ? null : h("div", { class: "btn-row" }, btn("Installer NEXORA sur un disque dur…", () => app.go("install"), { ico: "disk" }))),
        h("h2", {}, "Disques détectés"),
        h("div", { class: "list" }, ...disks.map(d => {
          const [label, kind] = roleTag[d.role];
          return row(`${d.model || d.path} — ${fmtBytes(d.size)}`, `${d.path} · ${d.transport || "?"} · ${d.partitions.map(x => `${x.label || x.path.split("/").pop()} (${x.fstype || "?"})`).join(", ")}`,
            h("span", {}, tag(label, kind), " ", d.role === "internal" ? tag(d.protected ? "Protégé (lecture seule)" : "Non protégé", d.protected ? "ok" : "bad") : null),
            d.role !== "boot" ? () => mountDialog(d) : null);
        })),
        h("div", { class: "btn-row" }, btn("Appliquer la protection des disques internes", async () => {
          try { const r = await api.post("/api/system/diskguard"); toast("Protection", `${r.protected.length} périphérique(s) en lecture seule`); draw(); } catch (e) { errorToast(e); }
        }, { ico: "admin" }))];
    },

    async backups() {
      const b = await api.get("/api/backups");
      return [h("h1", {}, "Sauvegardes"),
        h("div", { class: "btn-row", style: { marginTop: 0 } },
          btn("Sauvegarder maintenant", async () => { await job("Sauvegarde", api.post("/api/backups", { label: "Console" })); draw(); }, { kind: "primary", ico: "backup" }),
          btn(`Automatique : ${b.settings.auto ? "activée" : "désactivée"}`, async () => { await api.patch("/api/settings", { backup: { auto: !b.settings.auto } }); draw(); }, { ico: "update" })),
        h("p", { class: "muted small" }, `Automatique toutes les 3 h si quelque chose a changé · ${b.settings.keep} automatiques conservées · vos sauvegardes manuelles et la dernière sauvegarde valide ne sont jamais supprimées · configuration, profils, sauvegardes de jeux, réseau, manettes et liste des applications.`),
        b.backups.length ? h("div", { class: "list" }, ...b.backups.map(x => row(`${fmtDate(x.created)} — ${{ manual: "manuelle", auto: "automatique", "pre-update": "avant mise à jour", "pre-restore": "avant restauration" }[x.kind] || x.kind}`,
          `${x.file_count} fichiers · ${fmtBytes(x.size)} · ${(x.sections || []).join(", ")}`, tag(x.valid ? "Valide" : "Invalide", x.valid ? "ok" : "bad"), () => backupDialog(x))))
          : h("p", { class: "muted" }, "Aucune sauvegarde.")];
    },

    async updates() {
      const [pf, nx] = await Promise.all([api.get("/api/updates/preflight"), api.get("/api/updates/nexora")]);
      const waitNewVersion = async (from) => {        // the API restarts during the upgrade
        for (let i = 0; i < 120; i++) {
          await new Promise(r => setTimeout(r, 3000));
          try { const hh = await api.get("/api/health"); if (hh.version && hh.version !== from) return hh.version; } catch { /* restarting */ }
        }
        return null;
      };
      const nexoraPanel = h("div", { class: "panel" },
        h("h3", {}, "NEXORA"),
        h("p", {}, nx.available ? `Nouvelle version disponible : ${nx.latest} (installée : ${nx.current})` : `Version ${nx.current}${nx.latest ? " — à jour" : ""}`),
        nx.error ? h("p", { class: "muted small" }, `Vérification impossible : ${nx.error}`) : null,
        ...(nx.available ? (nx.notes || []).slice(0, 8).map(n => h("p", { class: "muted small" }, "• " + n)) : []),
        h("div", { class: "list" }, row("Mises à jour automatiques de NEXORA", "Installées seules quand aucun jeu n'est lancé, après sauvegarde", toggle(nx.auto !== false), async () => {
          try { const r = await api.patch("/api/settings", { updates: { auto_nexora: !(nx.auto !== false) } }); app.applyTheme(r.settings); toast("Réglage enregistré"); draw(); } catch (e) { errorToast(e); }
        })),
        nx.available ? h("div", { class: "btn-row" }, btn(`Installer NEXORA ${nx.latest}`, async () => {
          if (!(await confirmDialog("Mettre à jour NEXORA", `Installer la version ${nx.latest} ? Une sauvegarde est faite avant. L'interface redémarrera d'elle-même.`, { ok: "Mettre à jour" }))) return;
          let started;
          try { started = await api.post("/api/updates/nexora", { confirm: true }); } catch (e) { return errorToast(e); }
          toast("Mise à jour de NEXORA", "Téléchargement et installation en cours…");
          try { await trackJob(started, () => {}); } catch { /* the API restarts at the end: expected */ }
          const v = await waitNewVersion(nx.current);
          if (v) { toast("NEXORA mis à jour", `Version ${v} — redémarrez quand vous voulez pour tout appliquer`); location.reload(); }
          else toast("Mise à jour", "Toujours en cours ou interrompue : consultez Journaux", "warning");
        }, { kind: "primary", ico: "download", def: true })) : null);
      return [h("h1", {}, "Mises à jour"), nexoraPanel,
        h("h2", {}, "Système (Debian, pilotes, applications)"),
        h("div", { class: "panel" }, h("h3", {}, "Vérifications préalables"),
          h("p", {}, pf.ok ? "✓ Prêt pour une mise à jour" : "Mise à jour impossible pour l'instant :"),
          ...pf.problems.map(p => h("p", { class: "muted" }, "• " + p)),
          h("p", { class: "muted small" }, `Espace libre : ${fmtBytes(pf.free)} · persistance : ${pf.persistence ? "active" : "inactive"}`)),
        h("p", { class: "muted" }, "Procédure : vérification des signatures des dépôts, contrôle de l'espace, sauvegarde automatique, installation, vérification, réparation si nécessaire."),
        h("div", { class: "btn-row" },
          btn("Rechercher", async () => {
            const j = await job("Recherche de mises à jour", api.post("/api/updates/check"));
            if (j) infoDialog("Mises à jour disponibles", h("div", {}, h("p", {}, `${j.result.count} mise(s) à jour`), ...j.result.apt.slice(0, 15).map(x => h("div", { class: "muted small" }, `${x.package} → ${x.version}`))));
          }, { ico: "search", def: true }),
          btn("Installer les mises à jour", async () => {
            if (!(await confirmDialog("Mettre à jour NEXORA", "Une sauvegarde sera créée avant l'installation. Ne débranchez pas la clé pendant l'opération.", { ok: "Mettre à jour", danger: true }))) return;
            await job("Mise à jour du système", api.post("/api/updates/run", { confirm: true }));
          }, { kind: "primary", ico: "download", disabled: !pf.ok }))];
    },

    async performance() {
      const s = app.settings.performance;
      const profiles = [["auto", "Automatique", "Selon la mémoire disponible"], ["light", "Léger", "Machines modestes : économise CPU et RAM"], ["performance", "Performance", "CPU à fréquence maximale pendant le jeu"]];
      return [h("h1", {}, "Performances"),
        h("div", { class: "list" }, ...profiles.map(([id, name, desc]) => row(name, desc, tag(s.profile === id ? "Actif" : "", s.profile === id ? "ok" : ""), async () => {
          try { const r = await api.patch("/api/settings", { performance: { profile: id } }); app.applyTheme(r.settings); toast("Profil appliqué", name); draw(); } catch (e) { errorToast(e); }
        }))),
        h("p", { class: "muted small" }, "GameMode est activé automatiquement au lancement des jeux s'il est installé (Store → GameMode).")];
    },

    async security() {
      const u = await api.get("/api/users");
      return [h("h1", {}, "Sécurité"),
        h("div", { class: "btn-row", style: { marginTop: 0 } },
          btn("Changer le code PIN", async () => {
            const pin = await pinPad("Nouveau code PIN", { hint: "4 à 8 chiffres" }); if (!pin) return;
            try { await api.post("/api/auth/pin/set", { pin }); toast("Code PIN modifié"); } catch (e) { errorToast(e); }
          }, { ico: "lock" }),
          btn("Changer le mot de passe", async () => {
            const old = await keyboard("Mot de passe actuel", { secret: true }); if (!old) return;
            const nw = await keyboard("Nouveau mot de passe (8 caractères min.)", { secret: true }); if (!nw) return;
            try { await api.post("/api/auth/password", { old_password: old, new_password: nw }); toast("Mot de passe modifié", "Toutes les sessions ont été fermées"); } catch (e) { errorToast(e); }
          }, { ico: "lock" })),
        h("h2", {}, "Comptes"),
        h("div", { class: "list" }, ...u.users.map(x => row(x.username, `${x.role === "admin" ? "Administrateur" : "Lecture seule"} · créé le ${fmtDate(x.created)}${x.has_pin ? " · PIN défini" : ""}`, tag(x.role, x.role === "admin" ? "warn" : "info"), null))),
        h("h2", {}, "Sessions actives"),
        u.sessions.length ? h("div", { class: "list" }, ...u.sessions.map(s => row(s.username, `${s.origin} · ${s.ip} · vu ${fmtDate(s.last_seen)} · expire ${fmtDate(s.expires)}`, null, null)))
          : h("p", { class: "muted" }, "Aucune session distante."),
        h("p", { class: "muted small" }, "Mots de passe hachés (scrypt), sessions expirables, verrouillage après 5 échecs, pare-feu nftables (réseau local uniquement), aucun service distant actif par défaut.")];
    },

    async logs() {
      const ev = await api.get("/api/system/events?limit=80");
      const lvl = { warning: "warn", error: "bad", info: "info" };
      return [h("h1", {}, "Journaux"), h("p", { class: "muted" }, "Journal NEXORA (actions, sécurité, Store). Journaux système complets : dashboard web → Journaux."),
        h("div", { class: "list" }, ...ev.events.map(e => row(e.message, `${fmtDate(e.ts)} · ${e.category}${e.actor ? " · " + e.actor : ""}`, tag(e.level, lvl[e.level] || ""), () => {})))];
    },

    async maintenance() {
      const power = async (action) => {
        const label = action === "reboot" ? "Redémarrer" : "Éteindre";
        if (!(await confirmDialog(label, `${label} NEXORA ?`, { ok: label, danger: true }))) return;
        try { await api.post("/api/system/power", { action, confirm: true }); } catch (e) { errorToast(e); }
      };
      return [h("h1", {}, "Maintenance"),
        h("div", { class: "grid c3" },
          btn("Redémarrer le dashboard", async () => { try { await api.post("/api/system/services/nexora-admin.service/restart"); toast("Dashboard redémarré"); } catch (e) { errorToast(e); } }, { ico: "restart" }),
          btn("Redémarrer le réseau", async () => { try { await api.post("/api/system/services/NetworkManager.service/restart"); toast("Réseau redémarré"); } catch (e) { errorToast(e); } }, { ico: "wifi" }),
          btn("Diagnostic réseau", () => app.go("settings", { section: "network" }), { ico: "search" }),
          btn("Redémarrer", () => power("reboot"), { ico: "restart" }),
          btn("Éteindre", () => power("poweroff"), { kind: "danger", ico: "power" }),
          btn("Verrouiller l'administration", async () => { await app.lockAdmin(); app.home(); }, { ico: "lock" }))];
    },
  };

  async function mountDialog(d) {
    let entry;
    entry = openModal([h("h2", {}, d.model || d.path),
      h("p", { class: "muted" }, d.role === "internal" ? "Disque interne : montage en lecture seule uniquement (aucune écriture possible)." : "Support USB externe : montage possible en écriture (export de sauvegardes, import de jeux)."),
      h("div", { class: "list" }, ...d.partitions.map(p => row(`${p.label || p.path} (${p.fstype || "?"})`, p.mountpoints.length ? `Monté sur ${p.mountpoints[0]}` : fmtBytes(p.size),
        tag(p.mountpoints.length ? "Démonter" : d.role === "internal" ? "Monter (lecture seule)" : "Monter", "info"), async () => {
          try {
            if (p.mountpoints.length) await api.post("/api/disks/unmount", { target: p.mountpoints[0] });
            else await api.post("/api/disks/mount", { device: p.path, writable: d.role === "external" });
            closeModal(entry); toast("Disque", p.mountpoints.length ? "Démonté" : "Monté"); draw();
          } catch (e) { errorToast(e); }
        })))]);
  }

  async function backupDialog(x) {
    let entry;
    const act = (fn) => async () => { closeModal(entry); await fn(); draw(); };
    entry = openModal([h("h2", {}, `Sauvegarde du ${fmtDate(x.created)}`),
      h("dl", { class: "kv" }, h("dt", {}, "Identifiant"), h("dd", {}, x.id), h("dt", {}, "SHA-256"), h("dd", { class: "small" }, x.sha256), h("dt", {}, "Sections"), h("dd", {}, (x.sections || []).join(", "))),
      h("div", { class: "btn-row" },
        btn("Vérifier l'intégrité", act(async () => { const v = await api.post(`/api/backups/${x.id}/verify`); v.valid ? toast("Sauvegarde intègre", "Empreinte SHA-256 conforme") : toast("Sauvegarde corrompue", v.problems.join(" ; "), "error"); }), { ico: "check", def: true }),
        btn("Restaurer", act(async () => {
          if (!(await confirmDialog("Restaurer", "Les fichiers actuels seront remplacés. Une sauvegarde de sécurité sera créée avant. Continuer ?", { ok: "Restaurer", danger: true }))) return;
          await job("Restauration", api.post(`/api/backups/${x.id}/restore`, { confirm: true }));
        }), { kind: "primary", ico: "restart" }),
        btn("Exporter sur USB", act(async () => {
          const { disks } = await api.get("/api/system/disks");
          const mounted = disks.filter(d => d.role === "external").flatMap(d => d.partitions).filter(p => p.mountpoints.length);
          if (!mounted.length) return toast("Aucune clé USB montée", "Montez d'abord un support dans Disques et persistance.", "warning");
          try { const r = await api.post(`/api/backups/${x.id}/export`, { target: mounted[0].mountpoints[0] }); toast("Export réussi", r.path); } catch (e) { errorToast(e); }
        }), { ico: "usb" }),
        btn("Supprimer", act(async () => {
          if (!(await confirmDialog("Supprimer la sauvegarde", "Suppression définitive ?", { ok: "Supprimer", danger: true }))) return;
          try { await api.post(`/api/backups/${x.id}/delete`, { confirm: true }); toast("Sauvegarde supprimée"); } catch (e) { errorToast(e); }
        }), { kind: "danger", ico: "trash" }))]);
  }

  async function draw() {
    clearInterval(timer);
    side.innerHTML = "";
    for (const [id, label, ico] of SECTIONS) side.append(h("div", { class: `item ${id === section ? "active" : ""}`, focus: true, "data-section": id, onclick: () => { section = id; draw(); }, html: icon(ico) + `<span>${label}</span>` }));
    content.innerHTML = "";
    content.append(h("p", { class: "muted" }, h("span", { class: "spinner" })));
    try { const parts = await R[section](); content.innerHTML = ""; content.append(...parts.filter(Boolean)); }
    catch (e) {
      content.innerHTML = "";
      content.append(h("p", {}, e.message));
      if (e.status === 403) { toast("Session administrateur expirée", "", "warning"); app.home(); return; }
    }
    if (!document.querySelector("#view .focused")) focus(side.querySelector(`[data-section="${section}"]`));
    if (section === "system") timer = setInterval(() => { if (!document.querySelector(".modal")) draw(); }, 8000);
  }

  const el = h("div", { class: "split" }, side, content);
  await draw();
  return { el, destroy: () => clearInterval(timer), onAdmin: () => app.home() };
}
