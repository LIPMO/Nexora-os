# Décisions techniques

Chaque décision indique le contexte, le choix retenu et ses conséquences.

## D1 — Debian 13 « trixie » + live-build

- **Contexte** : il faut une base stable, maintenue, avec des firmwares non libres disponibles et des outils Live éprouvés.
- **Choix** : Debian 13 avec live-build 1:20250505, image `iso-hybrid` (UEFI via GRUB, BIOS via syslinux) et squashfs compressé en zstd.
- **Conséquences** : les mises à jour de sécurité arrivent via `trixie-security`. zstd décompresse plus vite que xz sur un CPU modeste, au prix d'une image un peu plus grande.

## D2 — GT 710 : nouveau + Mesa, pas le pilote propriétaire

- **Contexte** : la GT 710 existe en Kepler (GK208, la plus courante) et en Fermi (GF119). Le pilote NVIDIA 470 « legacy » (le dernier compatible Kepler) **n'existe plus dans Debian 13**. Les versions actuelles du pilote NVIDIA ne prennent pas en charge Kepler.
- **Choix** : pilote libre `nouveau` avec Mesa 25. Une entrée de démarrage « graphismes sans échec » (`nomodeset`, Chromium sans accélération GPU) est prévue pour les écrans noirs.
- **Conséquences** : la gestion d'énergie et la montée en fréquence du GPU sont limitées sous nouveau, faute de reclocking sur Kepler. Les performances 3D sont donc modestes : la GT 710 convient au rétro-gaming 2D et 3D léger, au streaming Moonlight et au cloud gaming. Elle ne convient **pas** aux jeux PC récents en local. Voir [HARDWARE.md](HARDWARE.md).

## D3 — Interface : Chromium en mode kiosk + ES modules sans build

- **Contexte** : il faut une interface TV riche, pilotable à la manette, et une équipe réduite.
- **Choix** : HTML/CSS/JS vanilla servis par l'API, Chromium `--kiosk` dans openbox sans décorations, et la Gamepad API (mapping standard Xbox).
- **Conséquences** : aucune chaîne de build front. La même pile de développement sert à l'interface et au dashboard. Chromium consomme environ 300 à 500 Mo de RAM, ce qui reste acceptable sur 8 Go.

## D4 — Séparation des privilèges en trois processus

- **Choix** : l'API tourne sans privilèges (utilisateur `nexora`). Le helper root n'exécute que des actions en liste blanche. L'agent de session tourne sous `player`.
- **Conséquences** : une faille dans l'API ne donne ni shell root ni exécution de commandes arbitraires. Les secrets (mot de passe Wi-Fi, mot de passe administrateur) ne passent jamais sur une ligne de commande : ils sont écrits dans des fichiers keyfile en 0600 ou passés par stdin.

## D5 — Store : catalogue vérifié, apt Debian et Flathub seulement

- **Choix** : le Store ne manipule que des **identifiants du catalogue**, et le helper résout lui-même les paquets. Sources acceptées : dépôts Debian signés et Flathub (dépôt ajouté depuis un fichier `.flatpakrepo` livré dans l'image). Une erreur de signature GPG interrompt l'opération.
- **Conséquences** : aucun script Internet n'est exécuté. Ajouter une application revient à modifier un fichier JSON, validé au chargement.

## D6 — Moonlight via Flathub

- **Contexte** : `moonlight-qt` n'est pas empaqueté dans Debian 13.
- **Choix** : utiliser le Flatpak officiel `com.moonlight_stream.Moonlight`, installable depuis le Store. NEXORA l'utilise en ligne de commande : `pair`, `list`, `stream`.

## D7 — Persistance : une partition ext4 ajoutée à la clé

- **Choix** : l'ISO hybride est écrite telle quelle, puis une partition est ajoutée dans l'espace libre, depuis NEXORA (assistant) ou depuis `make-usb.sh --persistence`. `persistence-media=removable-usb` restreint la recherche aux clés USB.
- **Conséquences** : la mise à jour par réécriture de l'ISO efface la clé. Les mises à jour se font donc en place (apt) avec sauvegarde préalable, et l'export des sauvegardes vers un autre support USB est proposé.

## D8 — État partagé dans SQLite

- **Contexte** : la console et le dashboard sont deux processus distincts.
- **Choix** : SQLite en mode WAL pour les sessions, notifications et demandes VNC. Les réglages sont dans un fichier JSON écrit de façon atomique et relu quand il change.

## D9 — Pas de swap disque

- **Choix** : zram (zstd, 40 % de la RAM). live-boot n'active pas les partitions swap trouvées (option `swap` non passée).
- **Conséquences** : rien n'est écrit sur les disques internes, et la clé USB est ménagée.

## D10 — Mises à jour sûres

- **Choix** : avant toute mise à jour, des vérifications préalables (persistance active, ≥ 1,5 Go libres, système de fichiers propre) puis une sauvegarde `pre-update`. La mise à jour lance `apt-get dist-upgrade`, puis `dpkg --configure -a` et `apt-get -f install` en cas d'échec, puis `dpkg --audit`. La dernière sauvegarde valide n'est jamais supprimée.

## D12 — Mises à jour de NEXORA à distance

- **Contexte** : `nexora-core` ne vient pas d'un dépôt Debian, donc `apt` ne peut pas le mettre à jour. L'utilisateur veut que sa console installée se mette à jour sans intervention.
- **Choix** : chaque version taguée `vX.Y.Z` publie, après les tests automatiques et VM, le paquet `nexora-core_X.Y.Z_all.deb` et un manifeste `nexora-update.json` (version, taille, SHA-256, notes) dans les versions GitHub du projet. La console lit `releases/latest`. Les redirections sont limitées aux hôtes de fichiers de GitHub et le certificat est vérifié. Le paquet doit correspondre exactement au manifeste. Le paquet est installé par `apt-get` dans une unité systemd séparée, après une sauvegarde. Le minuteur ne fait rien pendant une partie.
- **Signature** : le dépôt n'a pas encore de clé de signature. Dès qu'un fichier `/usr/share/nexora/update-signers` est présent, une signature `ssh-keygen -Y` du manifeste devient obligatoire. Le secret CI `NEXORA_UPDATE_KEY` la produit.
- **Conséquences** : la confiance repose sur TLS, sur le dépôt épinglé et sur l'empreinte publiée avec le paquet. Quelqu'un qui contrôlerait le compte GitHub du projet pourrait publier une mise à jour. La signature hors ligne supprime ce risque : c'est l'étape suivante recommandée. Les consoles déjà installées en 0.1.0 n'ont pas ce mécanisme : elles passent une fois par « Mettre à jour (garder tout) » depuis une clé récente.

## D11 — Installation optionnelle sur un disque entier

- **Contexte** : la consigne initiale était « Live USB uniquement ». En pratique, une clé USB manque vite de place pour Steam, Big Picture et les gros jeux. L'utilisateur a demandé de pouvoir choisir entre le démarrage Live et une installation sur disque dur.
- **Choix** : un installateur qui **efface un disque entier** choisi sur la TV. Le disque est validé par son chemin *et* sa taille, et l'utilisateur doit taper `EFFACER`. Le système est copié depuis l'image squashfs de la clé (pas de téléchargement), live-boot est retiré, puis on installe GRUB signé (shim Microsoft, GRUB et noyau Debian) pour l'UEFI avec Secure Boot, ainsi que GRUB BIOS. Table GPT : BIOS boot 1 Mio, EFI 512 Mio, racine ext4.
- **Pas de double démarrage ni de redimensionnement** : redimensionner une partition Windows (BitLocker, hibernation, démarrage rapide) peut faire perdre des données. Ce n'est pas un risque acceptable pour un installateur piloté à la manette.
- **Conséquences** : la règle « aucun disque interne modifié » devient « aucun disque interne modifié **sans choix explicite** ». L'installation se lance uniquement depuis la console TV (accès physique), jamais depuis le réseau. Sur un système installé, son propre disque est le disque « système » et les autres disques internes restent en lecture seule.
