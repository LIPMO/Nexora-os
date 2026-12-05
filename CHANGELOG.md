# Journal des modifications

Format inspiré de *Keep a Changelog* ; versions selon *Semantic Versioning*.

## [0.2.0] — 2026-12-05

> Version de développement, **non testée sur matériel physique**. Testée automatiquement : tests unitaires et API, tests d'interface Playwright, démarrage, persistance, installation sur disque et Secure Boot en machine virtuelle QEMU.

### Ajouté
- **Mises à jour à distance de NEXORA** :
  - une console installée (ou une clé avec persistance) vérifie toutes les 6 h la dernière version publiée du projet et l'installe seule, hors partie en cours ;
  - bouton « Installer » et interrupteur « automatique » dans *Administration → Mises à jour* et dans le dashboard web ;
  - seule la page des versions GitHub du projet est contactée ; taille et empreinte SHA-256 vérifiées ; signature OpenSSH exigée dès qu'une clé de signature est installée ;
  - sauvegarde avant installation ; une version n'est publiée qu'après les tests automatiques et VM de la CI.
- **Mise à jour d'une installation depuis la clé** : sur un disque qui contient déjà NEXORA, l'installateur propose « Mettre à jour (garder tout) ». Jeux, sauvegardes, applications Flathub, réglages, comptes, Wi-Fi et manettes Bluetooth sont conservés, sans reformatage ni mot `EFFACER`.
- **Réglages complets de Moonlight** (*Moonlight → Qualité du flux*) :
  - préréglages Économie, Équilibré, Qualité max et Latence minimale ;
  - résolution jusqu'à 4K, jusqu'à 144 images/s, débit automatique ou de 5 à 150 Mb/s ;
  - codec (H.264, HEVC, AV1), décodage matériel ou logiciel, audio 5.1/7.1 ;
  - HDR, couleurs 4:4:4, V-Sync, régularité des images, optimisations des jeux, son sur le PC, plusieurs manettes, statistiques à l'écran, fermeture du jeu en quittant.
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
- Moonlight : la liste des applications d'un PC Sunshine est récupérée de façon fiable (sortie simple sans jaquettes, attente du réveil du PC, message clair quand le PC n'est pas appairé ou injoignable, bouton « Réessayer »).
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
