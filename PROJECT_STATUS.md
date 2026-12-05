# État du projet NEXORA OS

**Version** : 0.2.0 (développement) · **Mise à jour** : 2026-12-05 · **Branche** : `ccr-5af18eb0-g0c9ny`

## Résumé honnête

- ✅ **L'ISO se construit** : Debian 13, live-build, environ 1,2 Go, UEFI et BIOS.
- ✅ **Elle démarre en machine virtuelle** (QEMU, émulation TCG) et réussit l'auto-test : helper, API, dashboard HTTPS, pare-feu, réseau, protection des disques, SSH désactivé, serveur X, kiosk Chromium et agent de session sont tous opérationnels. L'interface TV s'affiche.
- ✅ **126 tests automatisés passent** (unitaires et API) ; le test d'interface Playwright (console TV et dashboard) passe aussi.
- ✅ **Persistance testée en VM** : création de la partition `nexora-data` par le helper sur la clé de démarrage, écriture, puis relecture après redémarrage.
- ✅ **L'ISO se construit aussi sur GitHub Actions** (artefact `nexora-iso`).
- ✅ **Installation optionnelle sur disque dur testée en VM** : installation, puis démarrage du disque en BIOS et en UEFI avec Secure Boot actif.
- ❌ **Aucun test sur matériel physique** : GT 710, manettes Xbox réelles, Wi-Fi réel et clé USB réelle restent à tester. Aucune performance n'a été mesurée.

## Vocabulaire

Non commencée · En développement · Implémentée · Testée (automatiquement ou en VM) · Fonctionnelle (vérifiée sur matériel) · Limitée matériellement · Incompatible · En attente de test physique

## Fonctionnalités

| Domaine | Fonctionnalité | Statut |
|---|---|---|
| Système | ISO Live USB hybride (UEFI + BIOS) | Testée (build et démarrage en VM BIOS) — En attente de test physique |
| Système | Menu de démarrage (normal, sans échec, temporaire, toram, réparation) | Implémentée — En attente de test physique |
| Système | Sans installation, disques internes en lecture seule (diskguard + udev) | Testée (unitaires et VM : disque virtio protégé à chaque démarrage) — En attente de test physique |
| Système | Installation optionnelle sur disque dur entier (confirmation tapée, TV uniquement, UEFI Secure Boot + BIOS) | Testée (unitaires, API et VM : installation, démarrage BIOS, démarrage UEFI avec Secure Boot actif) — En attente de test physique |
| Système | Persistance USB : création par l'assistant ou `make-usb.sh`, recherche limitée aux supports USB | Testée (VM : création, écriture, relecture après redémarrage) — En attente de test physique |
| Système | Protection contre les coupures : journal ext4, écritures atomiques, SQLite WAL, `forcefsck` | Implémentée — En attente de test physique (coupure réelle) |
| Système | zram, journald borné, pas de swap disque | Implémentée |
| Interface | Interface TV 1080p, thème sombre et vert, navigation spatiale | Testée (Playwright, VM) |
| Interface | Manette Xbox : A, B, X, Y, LB/RB, Menu, View, Guide (appui long pour quitter) | Implémentée — testée au clavier — En attente de test physique |
| Interface | Clavier virtuel AZERTY, pavé PIN, plusieurs manettes | Implémentée — En attente de test physique (manettes) |
| Interface | Assistant de premier démarrage | Testée (Playwright, VM) |
| Interface | Personnalisation : accent, fonds d'écran, tuiles, animations | Testée (API et Playwright) |
| Jeux | Bibliothèque, 17 systèmes, import, favoris, récents, BIOS vérifiés par MD5 | Testée (unitaires et API) |
| Jeux | Temps de jeu par jeu, statistiques 7 jours, Continuer à jouer, Jeu au hasard | Testée (unitaires, API et Playwright) ; mesure réelle des sessions en attente de test physique |
| Jeux | Lancement RetroArch et émulateurs autonomes (liste blanche) | Implémentée — En attente de test physique |
| Jeux | Cœurs inclus : NES, SNES, GB/GBC, GBA, Mega Drive | Implémentée — En attente de test physique (FPS non mesurés) |
| Store | Catalogue de 179 applications (Debian et Flathub vérifié), 12 catégories, À la une, recherche, dépendances | Testée (unitaires, API et Playwright) |
| Store | Installation, désinstallation et mise à jour apt et Flatpak avec progression et historique | Implémentée (logique testée avec commandes simulées) — En attente de test réel en VM avec réseau |
| Cloud | Xbox Cloud Gaming, GeForce NOW (Chromium, profils séparés) | Implémentée — En attente de test physique |
| Cloud | Steam Big Picture, Steam Link (Flatpak) | Implémentée — En attente de test physique |
| Moonlight | Détection, appairage PIN, liste des applications, flux, réglages complets (codec, HDR, 4:4:4, débit jusqu'à 150 Mb/s, préréglages), diagnostic | Implémentée (testée avec simulation) — En attente de test avec un hôte Sunshine |
| Serveur | API locale et dashboard web responsive en HTTPS | Testée (Playwright et VM : HTTPS joignable depuis l'hôte) |
| Distant | Terminal SSH (désactivé par défaut, réseau local, fail2ban) | Implémentée — désactivation par défaut testée en VM |
| Distant | Partage d'écran x11vnc et noVNC, contrôle soumis à acceptation sur la TV | Implémentée (flux d'approbation testé via l'API) — En attente de test réel |
| Réseau | Appairage Bluetooth (manettes, casques) depuis l'interface | Implémentée (testée avec bluetoothctl simulé) — En attente de test physique |
| Réseau | Ethernet, Wi-Fi (secret jamais sur la ligne de commande), DNS, diagnostic | Testée (unitaires) ; Ethernet fonctionnel en VM — Wi-Fi en attente de test physique |
| Admin | Panneau d'administration TV et dashboard : services, disques, journaux, comptes | Testée (Playwright) |
| Sauvegardes | Automatiques toutes les 3 h (ignorées sans changement) et manuelles, SHA-256, restauration sûre, sauvegardes manuelles jamais supprimées automatiquement, export | Testée (unitaires et API) |
| Sauvegardes | Écriture rapide : données sur la clé en ~3 s, sauvegarde de jeu RetroArch toutes les 10 s, sync à la fermeture d'un jeu | Implémentée (configuration testée) — En attente de test de coupure de courant sur matériel physique |
| Mises à jour | Vérifications préalables, sauvegarde, dist-upgrade, réparation | Implémentée (logique testée avec simulation) — En attente de test réel |
| Mises à jour de NEXORA à distance | Manifeste de version GitHub, SHA-256, signature optionnelle, sauvegarde, minuteur 6 h, boutons TV et web | Implémentée (testée avec simulation) — En attente de la première version publiée (v0.2.0) et d'un test réel |
| Mise à jour d'une installation depuis la clé | Remplacement du système en gardant les données | Implémentée (testée avec commandes simulées) — En attente de test en VM et sur matériel |
| Sécurité | scrypt, sessions, verrouillage, CSRF, CSP, nftables, séparation des privilèges | Testée (unitaires, API, VM pour le pare-feu) |
| Matériel | GT 710 (nouveau) | Limitée matériellement (pas de reclocking) — En attente de test physique |
| Matériel | Adaptateur sans fil Xbox | Incompatible (pilote xone non inclus) |
| Matériel | Persistance chiffrée | Non commencée |
| CI/CD | Lint, tests, test d'interface, paquet, ISO, SHA-256, tests VM, Release en brouillon sur tag | Testée : CI et construction de l'ISO réussies sur GitHub Actions ; tests VM en CI et Release sur tag à confirmer |

## Derniers résultats VM

Voir `out/vm-test/summary.txt` après `scripts/test-vm.sh`.

| Test | Résultat |
|---|---|
| boot (ISO 0.1.0, QEMU TCG, BIOS) | **PASS** : 13 vérifications OK, dont `internal_disks_readonly`. Dashboard HTTPS depuis l'hôte : HTTP 200. Certificat généré sur la clé |
| persistance 1 : création | **PASS** : partition `/dev/sda3` `nexora-data` créée par le helper sur la clé de démarrage en cours d'utilisation |
| persistance 2 : écriture | **PASS** : persistance montée au démarrage, marqueur écrit |
| persistance 3 : relecture | **PASS** : marqueur retrouvé après redémarrage |
| installation 1 : depuis la clé | **PASS** : NEXORA installé par le helper sur un disque virtio de 20 Go (table GPT façon Windows effacée), données copiées, environ 5 min en émulation |
| installation 2 : disque seul, BIOS | **PASS** : GRUB BIOS, racine `/dev/vda3` ext4, données copiées retrouvées, auto-test complet OK |
| installation 3 : disque seul, UEFI + Secure Boot | **PASS** : OVMF avec clés Microsoft, `secure_boot=enabled`, shim → GRUB → noyau signés, auto-test complet OK |
| clé USB, UEFI + Secure Boot (`live-uefi`) | **PASS** : OVMF avec clés Microsoft, `secure_boot=enabled`, la clé démarre par shim → GRUB → noyau signés de l'ISO, auto-test complet OK (persistance non créée dans ce test) |

## Prochaines tâches

1. Tests sur matériel physique (voir [docs/TESTING.md](docs/TESTING.md)) : GT 710, manettes, Wi-Fi, clé réelle, coupure de courant.
2. Test réel d'installation Store dans la VM (réseau), Moonlight avec un hôte Sunshine.
3. Test physique de l'appairage Bluetooth (manette Xbox Series, casque).
4. Traduction anglaise complète, persistance chiffrée (LUKS) en option.
