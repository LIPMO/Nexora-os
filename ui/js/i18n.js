// Minimal FR/EN dictionary for navigation labels (French is the reference language).
const D = {
  en: {
    "Jeux": "Games", "Cloud Gaming": "Cloud Gaming", "Moonlight": "Moonlight", "Store": "Store",
    "Paramètres": "Settings", "Administration": "Administration", "Valider": "Select", "Retour": "Back",
    "Options": "Options", "Menu rapide": "Quick menu", "Tableau de bord": "Dashboard", "Onglets": "Tabs",
    "Bonjour": "Hello", "Bonsoir": "Good evening", "Continuer à jouer": "Continue playing",
    "Rétro-gaming et émulateurs": "Retro gaming and emulators", "Xbox, GeForce NOW, Steam": "Xbox, GeForce NOW, Steam",
    "Streaming depuis votre PC": "Stream from your PC", "Applications et émulateurs": "Apps and emulators",
    "Thème, réseau, manette": "Theme, network, controller", "Système, sécurité, serveur": "System, security, server",
  },
};
let lang = "fr";
export function setLang(l) { lang = l; document.documentElement.lang = l; }
export function t(s) { return (D[lang] && D[lang][s]) || s; }
