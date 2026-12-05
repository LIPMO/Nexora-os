# Sécurité

## Signaler une vulnérabilité

Merci de **ne pas ouvrir d'issue publique**. Utilisez le signalement privé de GitHub (*Security → Report a vulnerability*) sur le dépôt `LIPMO/Nexora-os`. Indiquez la version, les étapes de reproduction et l'impact. Un accusé de réception est visé sous 7 jours.

## Modèle de sécurité

**Ce que NEXORA protège** :
- **les disques internes** : lecture seule forcée (`nexora-diskguard`), aucun swap interne. Seule exception : l'installation sur disque, qui exige un choix explicite **sur la TV** (jamais depuis le réseau). Elle refuse la clé de démarrage, les disques montés ou trop petits et un disque dont la taille a changé depuis la sélection, et demande de taper `EFFACER` ;
- **l'accès distant** : rien n'est exposé hors du réseau local. Le pare-feu nftables bloque tout en entrée par défaut, l'application vérifie l'adresse source, et SSH comme VNC sont désactivés par défaut ;
- **les comptes** : mots de passe hachés en scrypt (N=2^14, r=8, p=1, sel aléatoire). Codes PIN également hachés. Sessions expirables (12 h, 30 min d'inactivité). Verrouillage progressif après 5 échecs. Cookies `HttpOnly; Secure; SameSite=Strict` et en-tête anti-CSRF ;
- **les secrets** : NEXORA **ne demande ni ne stocke les mots de passe des services** (Xbox, NVIDIA, Steam), qui se connectent sur leurs propres pages. Les mots de passe Wi-Fi sont écrits uniquement dans le fichier de configuration NetworkManager (0600 root), jamais sur une ligne de commande, jamais dans les journaux, jamais réaffichés. Le gestionnaire de mots de passe de Chromium est désactivé par politique ;
- **les privilèges** : l'API n'a aucun privilège. Le helper root exécute uniquement des actions en liste blanche aux paramètres validés, sans action « commande libre ». L'agent de session revalide chaque lancement. Le compte `player` n'a pas sudo ;
- **le partage d'écran** : lecture seule par défaut. Le contrôle exige une acceptation sur la TV, et chaque session a un mot de passe aléatoire ;
- **les installations** : uniquement depuis le catalogue vérifié (dépôts Debian signés, Flathub). Aucun script Internet n'est exécuté ;
- **les mises à jour de NEXORA** : téléchargées uniquement depuis les versions GitHub du projet, en HTTPS vérifié. Les redirections sont limitées aux hôtes de fichiers de GitHub. La taille et le SHA-256 du paquet doivent correspondre au manifeste, et une signature OpenSSH est exigée dès qu'une clé est installée. Le paquet n'est installé qu'après une sauvegarde (voir D12).

**Limites connues** :
- Le certificat HTTPS du dashboard est **auto-signé** et généré sur chaque clé. Le navigateur affiche un avertissement à la première connexion : vérifiez l'empreinte affichée dans *Administration → Sécurité*.
- Quelqu'un qui a un accès physique à la clé USB peut lire la partition de persistance, qui **n'est pas chiffrée** dans cette version.
- La console TV est considérée comme de confiance (accès physique) : les fonctions de jeu, de réseau et le Store y sont accessibles sans mot de passe. L'administration exige le code PIN.
- Les mises à jour de NEXORA ne sont **pas encore signées** hors ligne : elles reposent sur TLS et sur l'empreinte publiée dans la version GitHub (voir D12).
- Plusieurs administrateurs partagent un seul compte SSH `nxadmin`, dont le mot de passe est celui du dernier administrateur qui l'a changé.

## Durcissement appliqué

- Unités systemd `nexora-api` et `nexora-admin` : `NoNewPrivileges`, `ProtectSystem=strict`, `PrivateTmp`, `PrivateDevices`, `CapabilityBoundingSet=` vide, `RestrictNamespaces`, `RestrictAddressFamilies`.
- En-têtes HTTP : CSP stricte (`default-src 'self'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- SSH : `PermitRootLogin no`, `AllowGroups nexora-ssh`, `MaxAuthTries 3`, sans redirections. fail2ban est actif.
- sysctl : `rp_filter`, sans redirections ICMP, `kptr_restrict=2`, `dmesg_restrict=1`.
- Pas de `live-config` (qui créerait un compte par défaut avec sudo sans mot de passe). Le compte root est verrouillé.
- Les clés hôte SSH sont retirées de l'image et régénérées sur chaque clé.
