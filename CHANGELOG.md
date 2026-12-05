# Journal des modifications

Format inspiré de *Keep a Changelog* ; versions selon *Semantic Versioning*.

## [Non publié]

### Ajouté
- **Installation optionnelle sur un disque dur** (demande utilisateur : place insuffisante sur la clé pour Steam et Big Picture) :
  - entrée de démarrage « Installer NEXORA OS sur un disque dur » et bouton dans *Administration → Disques* ;
  - le disque entier est effacé, après confirmation tapée `EFFACER`, depuis la TV uniquement ;
  - copie optionnelle des jeux, sauvegardes, comptes et réglages ;
  - démarrage UEFI (Secure Boot, chaîne signée Debian) et BIOS, entrée « graphismes sans échec ».
- Test VM `install` : installation, puis démarrage du disque en BIOS et en UEFI avec Secure Boot.
- Construction sous Windows (WSL2) documentée ; fins de ligne LF imposées par `.gitattributes`.
- **Store élargi** : 179 applications (41 auparavant), 12 catégories, onglet « À la une », badge « Éditeur vérifié » (Flathub), licence et taille affichées, recherche multi-mots insensible aux accents.
- **Appairage Bluetooth** dans *Paramètres → Bluetooth* : activation, recherche, appairage (agent sans PIN), connexion, oubli ; actions typées du helper root sur adresses MAC validées.
- **Temps de jeu** : sessions mesurées par l'agent de session, totaux par jeu conservés sans limite, statistiques du jour, de la semaine et totales, « Continuer à jouer » sur l'accueil, « Jeu au hasard ».

- **Recherche de jeux** toutes consoles confondues (bouton X dans *Jeux*), sans accents ni majuscules.
- **Pensé pour la télé** (*Paramètres → Téléviseur*) :
  - taille de l'interface de 80 à 150 % ;
  - marges d'overscan avec cadre de repère ;
  - écran de veille avec horloge mobile contre le marquage des écrans OLED et plasma.
- Défilement : barre fine aux couleurs de l'accent, fondus en haut et en bas quand il reste du contenu, l'élément choisi ne colle plus au bord. Navigation plus rapide quand une direction est maintenue.
- Test VM `live-uefi` : la clé USB elle-même démarrée par le firmware UEFI avec Secure Boot imposé.

### Modifié
- **Sauvegarde très rapide** :
  - les données atteignent la clé ou le disque en environ 3 s au lieu de 30 s ;
  - RetroArch écrit la sauvegarde de jeu toutes les 10 s pendant la partie, et plus seulement en quittant ;
  - écriture forcée dès qu'un jeu se ferme ; base de données en `synchronous=FULL`.
- **Sauvegardes automatiques** toutes les 3 h au lieu d'une fois par jour, ignorées quand rien n'a changé, avec une compression plus rapide. 8 sauvegardes automatiques conservées.
- **Installation sur disque plus sûre** :
  - place vérifiée avant tout effacement, avec un avertissement dès le choix du disque ;
  - swap actif désactivé automatiquement ;
  - attente des nouvelles partitions ;
  - succès annoncé seulement si le disque peut démarrer ;
  - anciennes entrées UEFI supprimées, zones matérielles eMMC masquées.
- Le disk guard considère le disque de `/` comme disque système sur une installation.
- Mises à jour et sauvegardes automatiques fonctionnent sans persistance USB sur un système installé.

### Corrigé
- Le nettoyage automatique pouvait supprimer des sauvegardes **manuelles** : seules les sauvegardes automatiques (et les sauvegardes de sécurité au-delà de 3) sont désormais supprimées.

## [0.1.0] — 2026-12-04 — première version de développement

> Version de développement, **non testée sur matériel physique**. Testée automatiquement : tests unitaires et API, tests d'interface Playwright, démarrage et persistance en machine virtuelle QEMU.

### Ajouté
- **Image Live USB** Debian 13 « trixie » (live-build) :
  - ISO hybride UEFI et BIOS d'environ 1,2 Go, squashfs compressé en zstd ;
  - menu de démarrage NEXORA : normal, graphismes sans échec, session temporaire, toram, réparation de la persistance ;
  - persistance limitée aux supports USB amovibles.
- **Paquet `nexora-core`** :
  - API FastAPI : console sur 127.0.0.1:8080, dashboard HTTPS réservé au réseau local sur le port 8443 ;
  - helper root à actions en liste blanche ;
  - agent de session (lancement, bouton Xbox, volume, résolution) ;
  - unités systemd durcies ;
  - comptes et dossiers via sysusers et tmpfiles ;
  - protection des disques internes par règle udev.
- **Interface TV** à la manette :
  - accueil, jeux, cloud gaming, Moonlight, Store, paramètres, administration ;
  - assistant de premier démarrage ;
  - clavier virtuel, pavé PIN, menu rapide, tableau de bord.
- **Dashboard web responsive** : vue d'ensemble, jeux et import, Store, réseau, services, accès distant, sauvegardes, mises à jour, journaux, comptes, réglages, alimentation.
- **Rétro-gaming** :
  - 17 systèmes ;
  - cœurs libretro de base inclus (NES, SNES, GB/GBC, GBA, Mega Drive), les autres via le Store ;
  - vérification des BIOS par MD5, configuration et profils RetroArch pour manettes Xbox.
- **Store** : 41 applications (dépôts Debian signés et Flathub), dépendances, progression, historique, mises à jour.
- **Cloud et streaming** : Xbox Cloud Gaming, GeForce NOW, Steam Big Picture, Steam Link, Moonlight (détection, appairage, réglages, diagnostic).
- **Réseau** : Ethernet, Wi-Fi (secrets dans des fichiers keyfile 0600, jamais sur la ligne de commande), DNS, diagnostic guidé.
- **Sauvegardes** : automatiques et manuelles, manifeste SHA-256, restauration sûre précédée d'une sauvegarde de sécurité, conservation garantie de la dernière sauvegarde valide, export USB.
- **Mises à jour** : vérifications préalables, sauvegarde, réparation dpkg.
- **Sécurité** :
  - scrypt, sessions expirables, verrouillage progressif, CSRF, CSP ;
  - nftables limité au réseau local ;
  - SSH et VNC désactivés par défaut ;
  - contrôle VNC soumis à acceptation sur la TV ;
  - fail2ban.
- **Outils** : `build-deb.sh`, `build-iso.sh`, `make-usb.sh` (garde-fous USB), `test-vm.sh`, `test-ui.sh`, `checksums.sh`.
- **CI/CD** :
  - lint, tests, test d'interface, construction et installation du paquet ;
  - construction de l'ISO, SHA-256, tests VM ;
  - Release en brouillon, uniquement sur tag après validation.
