<p align="center"><img src="ui/assets/logo.svg" width="96" alt="NEXORA"></p>

<h1 align="center">NEXORA OS</h1>
<p align="center"><b>YOUR GAME. YOUR CONTROL.</b></p>

NEXORA OS est un système **Live USB de jeu** pour PC modestes, basé sur Debian 13. Il démarre depuis une clé USB, sans jamais toucher aux disques internes, et transforme le PC en console de salon pilotée à la manette Xbox.

> **État du projet** : version 0.2.0, en développement. L'ISO se construit et est testée automatiquement en machine virtuelle. **Aucun test sur matériel physique n'a encore été fait** (GT 710, manettes réelles, Wi-Fi réel). Le détail par fonctionnalité est dans [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Fonctionnalités

- **Live USB d'abord** : sans installation, rien n'est écrit sur les disques internes, qui sont en lecture seule forcée. La persistance chiffrée n'est pas encore disponible (voir [SECURITY.md](SECURITY.md)).
- **Installation sur disque dur en option** : quand la clé manque de place (Steam, gros jeux), NEXORA s'installe sur un disque entier choisi à la manette, avec confirmation tapée. Le disque démarre en UEFI (Secure Boot compris) et en BIOS. Pas de double démarrage avec Windows.
- **Persistance sur la clé** : la partition `nexora-data` est créée par l'assistant. Une entrée de démarrage permet de réparer la persistance, et des sauvegardes vérifiées (SHA-256) sont faites automatiquement.
- **Interface TV 1080p** sombre, accents verts, entièrement pilotable à la manette :
  - A valider, B retour, X options, Y administration, LB/RB onglets, Menu menu rapide, View tableau de bord ;
  - réglages télé : taille de l'interface, marges d'overscan, écran de veille anti-marquage ;
  - clavier virtuel ;
  - plusieurs manettes.
- **Rétro-gaming** avec RetroArch et des émulateurs : 17 systèmes, vérification des BIOS par MD5, sauvegardes de partie. Vous fournissez vos propres jeux et BIOS.
- **Store** : 179 applications issues des dépôts Debian signés et de Flathub (éditeurs vérifiés signalés), en 12 catégories : jeux, lanceurs, émulateurs, multimédia, création, communication, internet… Onglet « À la une », recherche sans accents ni majuscules, installation, désinstallation, mises à jour, progression et historique.
- **Temps de jeu** : durée par jeu et par service, aujourd'hui, sur 7 jours et au total, rangée « Continuer à jouer » sur l'accueil, bouton « Jeu au hasard ».
- **Bluetooth** : appairage des manettes et casques depuis *Paramètres → Bluetooth*, à la manette, sans PIN ni terminal.
- **Cloud gaming** : Xbox Cloud Gaming, GeForce NOW, Steam Big Picture, Steam Link.
- **Moonlight** : hôtes Sunshine (détection, appairage par code PIN, diagnostic) et réglages complets du flux : préréglages, débit jusqu'à 150 Mb/s, HEVC/AV1, HDR, 4:4:4.
- **Mises à jour à distance** : une console installée se met à jour seule depuis les versions validées du projet ; une installation se met aussi à jour depuis la clé en gardant tout.
- **Dashboard web responsive** (téléphone, tablette, PC) en HTTPS, limité au réseau local :
  - état du système, jeux et import, Store ;
  - réseau, services, sauvegardes, mises à jour, journaux, comptes.
- **Accès distant sécurisé**, désactivé par défaut et limité au réseau local :
  - terminal SSH ;
  - visualisation de l'écran (noVNC ou VNC), le contrôle exigeant une acceptation sur la TV.
- **Réseau** : Ethernet, Wi-Fi avec clavier virtuel (mots de passe jamais affichés ni journalisés), DNS et diagnostic guidé.
- **Sécurité** : séparation des privilèges, pare-feu nftables, scrypt, sessions expirables, CSRF, fail2ban. Voir [SECURITY.md](SECURITY.md).

## Aperçu

| Interface TV (accueil) | Store |
|---|---|
| ![Accueil](docs/screenshots/tv-home.png) | ![Store](docs/screenshots/tv-store.png) |
| **Administration (TV)** | **Dashboard web** |
| ![Administration](docs/screenshots/tv-admin.png) | ![Dashboard](docs/screenshots/web-overview.png) |

*Captures des tests automatisés. L'image ci-dessous vient de l'ISO démarrée dans une machine virtuelle QEMU (assistant de premier démarrage) :*

![Démarrage en VM](docs/screenshots/vm-boot-setup-wizard.png)

*NEXORA installé sur un disque, démarré en UEFI avec Secure Boot actif (VM QEMU/OVMF) :*

![Disque installé, UEFI + Secure Boot](docs/screenshots/vm-installed-uefi-secureboot.png)

## Matériel cible

Processeur Intel 64 bits, **8 Go de RAM**, **NVIDIA GeForce GT 710** (pilote libre nouveau, voir [docs/HARDWARE.md](docs/HARDWARE.md)), manette Xbox, clé USB de 16 Go ou plus.

## Démarrage rapide

1. Téléchargez l'ISO et son `.sha256` depuis les Releases, ou construisez-la : `scripts/build-iso.sh`.
2. Écrivez la clé : `sudo scripts/make-usb.sh nexora-os-<version>-amd64.iso /dev/sdX --persistence`, ou utilisez Etcher en mode DD.
3. Démarrez sur la clé et suivez l'assistant.

Guide complet : [INSTALLATION.md](INSTALLATION.md) · Dépannage : [RECOVERY.md](RECOVERY.md)

## Documentation

| Document | Contenu |
|---|---|
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | État de chaque fonctionnalité et prochaines étapes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Composants, comptes, privilèges, démarrage, persistance |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Choix techniques et leurs raisons |
| [docs/HARDWARE.md](docs/HARDWARE.md) | Matériel cible, GT 710, Secure Boot |
| [docs/CONTROLLER.md](docs/CONTROLLER.md) | Manettes et correspondance des boutons |
| [docs/API.md](docs/API.md) | Routes de l'API et permissions |
| [docs/TESTING.md](docs/TESTING.md) | Tests automatisés, tests en VM et tests physiques |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Matrice de compatibilité |
| [CHANGELOG.md](CHANGELOG.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) | |

## Arborescence

```
src/nexora/   API, helper privilégié, agent de session, modules métier (Python)
ui/           interface TV          admin/   dashboard web
store/        catalogue du Store    gaming/  systèmes émulés, cloud, RetroArch
system/       paquet nexora-core (systemd, scripts) et configuration de l'image
build/        conteneur de build et configuration live-build
scripts/      build du paquet et de l'ISO, écriture USB, tests VM et UI
tests/        tests unitaires, API et end-to-end
```

## Légal

NEXORA OS est distribué sous licence **GPL-3.0** (voir [LICENSE](LICENSE)). Il ne contient et ne distribue **aucun jeu, BIOS ou logiciel commercial**. Les services cloud (Xbox, NVIDIA, Valve) appartiennent à leurs propriétaires respectifs : NEXORA n'y est pas affilié et n'en ouvre que les pages ou clients officiels.
