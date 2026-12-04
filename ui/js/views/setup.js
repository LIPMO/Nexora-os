import { api, fmtBytes, trackJob } from "../api.js";
import { focusFirst } from "../focus.js";
import { connectedPads, rawPad } from "../input.js";
import { btn, confirmDialog, errorToast, h, keyboard, pinPad, progressBlock, signal, tag, toast } from "../ui.js";

const STEPS = [
  ["welcome", "Bienvenue"], ["language", "Langue"], ["network", "Réseau"], ["controller", "Manette"],
  ["persistence", "Sauvegarde USB"], ["admin", "Administrateur"], ["preferences", "Préférences"], ["services", "Services"], ["done", "Terminé"],
];

export default async function setup({ app }) {
  let status = await api.get("/api/setup/status");
  let index = 0;
  let timer = null;
  const stepper = h("div", { class: "stepper" });
  const body = h("div", { class: "setup-body" });

  const mark = async (step) => { try { await api.post(`/api/setup/step/${step}`); } catch { /* non bloquant */ } };
  const next = async () => { const id = STEPS[index][0]; if (!["welcome", "done"].includes(id)) await mark(id); go(index + 1); };
  const nav = (canSkip = true, label = "Continuer") => h("div", { class: "btn-row" },
    index > 0 ? btn("Retour", () => go(index - 1), { ico: "back" }) : null,
    canSkip ? btn(label, next, { kind: "primary", ico: "check", def: true }) : null);

  const S = {
    welcome: () => [
      h("img", { src: "/static/assets/wordmark.svg", style: { height: "6rem", margin: "1rem 0" } }),
      h("p", { class: "accent", style: { letterSpacing: ".3rem", fontWeight: 700, fontSize: "1.4rem" } }, "YOUR GAME. YOUR CONTROL."),
      h("p", {}, "Bienvenue ! Quelques étapes pour préparer votre console. Tout se fait à la manette : A pour valider, B pour revenir."),
      h("p", { class: "muted small" }, "NEXORA fonctionne depuis la clé USB sans modifier les disques de cet ordinateur. Pour plus de place, il peut aussi être installé sur un disque, uniquement si vous le choisissez (menu de démarrage ou Administration → Disques)."),
      nav(true, "Commencer"),
    ],
    language: () => [h("h1", {}, "Langue"),
      h("div", { class: "list" }, ...[["fr", "Français"], ["en", "English"]].map(([id, name]) => h("div", { class: `row-item ${app.settings.language === id ? "active" : ""}`, focus: true,
        onclick: async () => { await api.patch("/api/settings", { language: id }); app.settings.language = id; next(); } },
        h("div", { class: "grow" }, h("div", { class: "t" }, name)), app.settings.language === id ? tag("Actuelle", "ok") : null))),
      h("p", { class: "muted small" }, "L'interface est actuellement disponible en français ; la traduction anglaise est partielle."),
      nav()],
    network: async () => {
      const st = await api.get("/api/network/status");
      const connected = st.devices.find(d => d.state === "connected");
      const out = [h("h1", {}, "Connexion réseau"),
        connected ? h("p", {}, "✓ Connecté via ", h("b", {}, connected.connection), ` (${(connected.ipv4 || []).join(", ")})`)
          : h("p", {}, "Branchez un câble Ethernet (recommandé pour le jeu en ligne) ou choisissez un réseau Wi-Fi.")];
      if (st.wifi_enabled && st.devices.some(d => d.type === "wifi")) {
        const list = h("div", { class: "list" }, h("p", { class: "muted" }, h("span", { class: "spinner" }), "  Recherche des réseaux…"));
        out.push(list);
        api.get("/api/network/wifi").then(({ networks }) => {
          list.innerHTML = "";
          networks.slice(0, 8).forEach(n => list.append(h("div", { class: "row-item", focus: true, onclick: async () => {
            const password = n.secure && !n.in_use ? await keyboard(`Mot de passe de « ${n.ssid} »`, { secret: true, hint: "Le mot de passe n'est jamais affiché ni journalisé." }) : null;
            if (n.secure && !n.in_use && password === null) return;
            toast("Connexion…", n.ssid);
            try { await api.post("/api/network/wifi/connect", { ssid: n.ssid, password }); toast("Connecté", n.ssid); go(index); } catch (e) { errorToast(e, "Wi-Fi"); }
          } }, h("div", { class: "grow" }, h("div", { class: "t" }, n.ssid), h("div", { class: "s" }, n.security)), signal(n.signal))));
          if (!networks.length) list.append(h("p", { class: "muted" }, "Aucun réseau Wi-Fi détecté."));
          focusFirst(body);
        }).catch(() => { list.innerHTML = ""; });
      }
      out.push(nav(true, connected ? "Continuer" : "Passer (hors ligne)"));
      return out;
    },
    controller: () => {
      const viz = h("div", { class: "pad-viz" });
      const info = h("p", {});
      const labels = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu"];
      const tick = () => {
        const p = rawPad();
        info.textContent = p ? `✓ ${connectedPads().length} manette(s) : ${p.id}. Appuyez sur les boutons pour les tester.` : "Branchez une manette Xbox en USB (ou utilisez le clavier : flèches, Entrée, Échap).";
        viz.innerHTML = "";
        labels.forEach((l, i) => viz.append(h("span", { class: p && p.buttons[i] ? "on" : "" }, l)));
      };
      tick(); timer = setInterval(tick, 80);
      return [h("h1", {}, "Manette"), info, viz,
        h("dl", { class: "kv" }, h("dt", {}, "A"), h("dd", {}, "Valider"), h("dt", {}, "B"), h("dd", {}, "Retour"), h("dt", {}, "X"), h("dd", {}, "Options"),
          h("dt", {}, "Y"), h("dd", {}, "Administration"), h("dt", {}, "LB / RB"), h("dd", {}, "Onglets"), h("dt", {}, "Menu"), h("dd", {}, "Menu rapide"),
          h("dt", {}, "View"), h("dd", {}, "Tableau de bord"), h("dt", {}, "Xbox (maintenu)"), h("dd", {}, "Quitter le jeu en cours")),
        nav()];
    },
    persistence: async () => {
      const p = await api.get("/api/system/persistence");
      const out = [h("h1", {}, "Sauvegarde sur la clé USB"),
        h("p", {}, "La persistance conserve vos réglages, jeux, sauvegardes et applications d'un démarrage à l'autre.")];
      if (p.installed) out.push(h("p", {}, "✓ NEXORA est installé sur disque : tout est conservé automatiquement, la persistance USB n'est pas nécessaire."), nav());
      else if (p.active) out.push(h("p", {}, `✓ Persistance active (${fmtBytes(p.free)} libres).`), nav());
      else if (p.device) out.push(h("p", {}, "✓ Partition de persistance créée : elle sera active au prochain démarrage."), nav());
      else if (p.can_create) {
        const prog = progressBlock();
        out.push(h("p", {}, `${fmtBytes(p.free_space)} libres sur la clé ${p.boot_disk}. Une partition « nexora-data » sera créée dans cet espace libre : le système NEXORA et les disques internes ne sont pas touchés.`),
          h("div", { class: "btn-row" },
            index > 0 ? btn("Retour", () => go(index - 1), { ico: "back" }) : null,
            btn("Créer la persistance", async () => {
              if (!(await confirmDialog("Créer la persistance", `Créer la partition de données sur ${p.boot_disk} ?`, { ok: "Créer" }))) return;
              body.append(prog.el);
              try { await trackJob(await api.post("/api/system/persistence/setup", { confirm: true }), prog.update); toast("Persistance prête", "Active au prochain démarrage"); next(); }
              catch (e) { errorToast(e, "Persistance"); }
            }, { kind: "primary", ico: "usb", def: true }),
            btn("Plus tard", next, { ico: "next" })));
      } else out.push(h("p", { class: "muted" }, `Persistance indisponible : ${p.reason || "support non compatible"}. NEXORA fonctionne alors en mode éphémère (rien n'est conservé).`), nav());
      return out;
    },
    admin: () => {
      if (status.has_admin) return [h("h1", {}, "Administrateur"), h("p", {}, "✓ Le compte administrateur existe déjà."), nav()];
      const create = async () => {
        const username = await keyboard("Nom d'utilisateur administrateur", { value: "admin", maxLength: 32 }); if (!username) return;
        const password = await keyboard("Mot de passe (8 caractères minimum)", { secret: true, hint: "Utilisé pour le dashboard web et le terminal SSH." }); if (!password) return;
        const confirm = await keyboard("Confirmez le mot de passe", { secret: true }); if (confirm === null) return;
        if (confirm !== password) return toast("Les mots de passe ne correspondent pas", "", "error");
        const pin = await pinPad("Code PIN administrateur", { hint: "4 chiffres, pour l'accès Administration à la manette (bouton Y)" }); if (!pin) return;
        const pin2 = await pinPad("Confirmez le code PIN"); if (!pin2) return;
        if (pin !== pin2) return toast("Les codes PIN ne correspondent pas", "", "error");
        try { await api.post("/api/setup/admin", { username, password, role: "admin", pin }); status = await api.get("/api/setup/status"); toast("Compte créé", username); next(); }
        catch (e) { errorToast(e, "Compte administrateur"); }
      };
      return [h("h1", {}, "Compte administrateur"),
        h("p", {}, "Ce compte protège l'administration, le dashboard web et le terminal distant. Le mot de passe est stocké uniquement sous forme hachée."),
        h("div", { class: "btn-row" }, index > 0 ? btn("Retour", () => go(index - 1), { ico: "back" }) : null, btn("Créer le compte", create, { kind: "primary", ico: "lock", def: true }))];
    },
    preferences: () => {
      const s = app.settings;
      const accents = { green: "Vert NEXORA", cyan: "Cyan", violet: "Violet", orange: "Orange" };
      return [h("h1", {}, "Préférences"), h("h2", {}, "Couleur d'accent"),
        h("div", { class: "tabs" }, ...Object.entries(accents).map(([id, name]) => h("span", { class: `chip ${s.theme.accent === id ? "active" : ""}`, focus: true,
          onclick: async () => { const r = await api.patch("/api/settings", { theme: { accent: id } }); app.applyTheme(r.settings); go(index); } }, name))),
        h("h2", {}, "Profil de performance"),
        h("p", { class: "muted" }, "Modifiable plus tard dans Administration → Performances (code PIN requis)."),
        nav()];
    },
    services: () => [h("h1", {}, "Services et sécurité"),
      h("p", {}, "Par défaut, NEXORA n'expose rien sur le réseau en dehors du dashboard web (réseau local, HTTPS, connexion obligatoire)."),
      h("div", { class: "list" },
        h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, "Dashboard web"), h("div", { class: "s" }, "Gestion depuis un téléphone ou un PC du réseau local")), tag("Actif", "ok")),
        h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, "Terminal SSH"), h("div", { class: "s" }, "Activable dans Administration → Serveur")), tag("Désactivé", "")),
        h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, "Partage d'écran"), h("div", { class: "s" }, "Lecture seule, contrôle sur autorisation")), tag("Désactivé", "")),
        h("div", { class: "row-item" }, h("div", { class: "grow" }, h("div", { class: "t" }, "Protection des disques internes"), h("div", { class: "s" }, "Lecture seule en permanence")), tag("Active", "ok"))),
      nav()],
    done: () => [h("h1", {}, "Tout est prêt !"),
      h("p", {}, "Ajoutez vos jeux depuis le dashboard web, installez des applications depuis le Store, ou lancez le cloud gaming."),
      h("div", { class: "btn-row" }, btn("Retour", () => go(index - 1), { ico: "back" }), btn("Aller à l'accueil", async () => {
        try { await api.post("/api/setup/complete"); app.go("home"); } catch (e) { errorToast(e); }
      }, { kind: "primary", ico: "home", def: true }))],
  };

  async function go(i) {
    clearInterval(timer);
    index = Math.max(0, Math.min(STEPS.length - 1, i));
    stepper.innerHTML = "";
    STEPS.forEach(([id, label], k) => stepper.append(h("span", { class: `${k === index ? "active" : ""} ${k < index || status.completed_steps.includes(id) ? "done" : ""}` }, label)));
    body.innerHTML = "";
    body.append(h("p", { class: "muted" }, h("span", { class: "spinner" })));
    try { const parts = await S[STEPS[index][0]](); body.innerHTML = ""; body.append(...parts.filter(Boolean)); }
    catch (e) { body.innerHTML = ""; body.append(h("p", {}, e.message), nav()); }
    focusFirst(body);
  }

  const el = h("div", { class: "setup" }, stepper, body);
  await go(0);
  return { el, hints: [["LB/RB", "Étape"]], onBack: () => { if (index > 0) go(index - 1); return true; },
    onLB: () => go(index - 1), onRB: () => { if (STEPS[index][0] !== "admin" || status.has_admin) go(index + 1); }, destroy: () => clearInterval(timer) };
}
