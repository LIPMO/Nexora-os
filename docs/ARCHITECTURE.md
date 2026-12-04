# Architecture de NEXORA OS

NEXORA OS est un système **Live USB** basé sur **Debian 13 « trixie »** (amd64). Il démarre uniquement depuis la clé USB. Il ne s'installe jamais sur un disque interne.

## Vue d'ensemble

```
 ┌───────────────────────── Clé USB NEXORA ─────────────────────────┐
 │ Partition ISO 9660 (lecture seule)   │ Partition ext4 « nexora-data » │
 │  /live/filesystem.squashfs (zstd)    │  persistance « / union »       │
 │  /live/vmlinuz, initrd (live-boot)   │  (créée par l'assistant)       │
 └──────────────────────────────────────┴────────────────────────────────┘
                     │ overlayfs : squashfs + persistance (ou RAM)
 ┌──────────────────────────── Système ─────────────────────────────┐
 │ systemd ─┬─ nexora-firstboot   (certificat TLS, clés SSH, droits) │
 │          ├─ nexora-diskguard   (disques internes en lecture seule)│
 │          ├─ nexora-helper      (root, actions en liste blanche)   │
 │          ├─ nexora-api         (utilisateur nexora, 127.0.0.1:8080)│
 │          ├─ nexora-admin       (utilisateur nexora, HTTPS :8443)  │
 │          ├─ nftables, NetworkManager, avahi, zram, bluetooth      │
 │          └─ getty@tty1 → autologin player → startx → openbox      │
 │                 ├─ kiosk Chromium « nexora-ui » (interface TV)    │
 │                 └─ agent de session (lancement des jeux, bouton    │
 │                    Xbox, volume, résolution)                       │
 └───────────────────────────────────────────────────────────────────┘
```

## Comptes et séparation des privilèges

| Compte | Rôle | Privilèges |
|---|---|---|
| `player` | Session graphique (autologin tty1) | Aucun mot de passe, **pas de sudo**. Groupes : audio, video, input, render, bluetooth, nexora-media, nexora-session |
| `nexora` | API console et dashboard web | Compte système sans shell. Unités systemd durcies (`ProtectSystem=strict`, `NoNewPrivileges`, aucune capability) |
| root (`nexora-helper`) | Actions système | Socket `/run/nexora/helper.sock` (groupe `nexora`, 0660), vérification `SO_PEERCRED`, **liste blanche d'actions avec paramètres validés**. Aucune action « exécuter une commande » |
| `nxadmin` | Terminal SSH | Verrouillé jusqu'à la création du compte administrateur. Le mot de passe est synchronisé via `chpasswd` (stdin). sudo avec mot de passe |
| root | — | Mot de passe verrouillé |

Chaîne d'une action privilégiée :

1. L'interface envoie une requête à l'API, qui vérifie la session, le rôle et l'en-tête anti-CSRF.
2. L'API transmet l'action au helper root.
3. Le helper valide les paramètres puis lance des commandes système avec des arguments fixes. Aucun shell n'est utilisé.

Le lancement des jeux passe par un autre chemin :

1. L'API envoie une demande à l'agent de session (utilisateur `player`), sur `/run/nexora-session/session.sock`.
2. L'agent **revalide** la commande avec `launch.validate_spec` : seuls RetroArch avec un cœur du dossier libretro, les émulateurs du catalogue, Flatpak (`flatpak run <app-id>` d'une app du catalogue) et Chromium vers les URL des services cloud sont acceptés.

## Code

| Dossier | Contenu |
|---|---|
| `src/nexora/` | Paquet Python : API FastAPI, helper, agent de session, modules métier |
| `src/nexora/security/` | Hachage scrypt, sessions, PIN, politique réseau local |
| `src/nexora/system/` | Métriques, disques et protection, persistance, services, accès distant |
| `src/nexora/network/` | NetworkManager (nmcli, fichiers keyfile 0600 pour les secrets Wi-Fi) |
| `src/nexora/store/` | Catalogue vérifié, backends apt et Flatpak (Flathub uniquement), opérations |
| `src/nexora/gaming/` | Bibliothèque de jeux, BIOS, lancement, Moonlight |
| `src/nexora/backup/` | Sauvegardes tar.gz avec manifeste SHA-256 et restauration sûre |
| `src/nexora/update/` | Mises à jour : vérifications préalables, sauvegarde, réparation |
| `src/nexora/server/` | Application FastAPI, routes, tâches de fond, notifications |
| `ui/` | Interface TV (ES modules, sans étape de build) |
| `admin/` | Dashboard web responsive |
| `store/catalog/` | Catalogue du Store (JSON, validé au chargement) |
| `gaming/` | Systèmes émulés, services cloud, configuration RetroArch |
| `system/deb/` | Contenu du paquet `nexora-core` : unités systemd, scripts, sysusers et tmpfiles |
| `system/rootfs/` | Configuration de l'image : pare-feu, SSH, journald, autologin… |
| `build/` | Conteneur de build et configuration live-build |
| `scripts/` | Build du paquet et de l'ISO, écriture USB, tests VM et UI |

## Données et état

| Chemin | Propriétaire | Contenu |
|---|---|---|
| `/etc/nexora/settings.json` | nexora | Réglages, écrits de façon atomique (fichier temporaire, fsync, rename) |
| `/etc/nexora/tls/` | nexora 0700 | Certificat auto-signé propre à chaque clé |
| `/var/lib/nexora/nexora.db` | nexora | SQLite en mode WAL : comptes, sessions, journal, historique, notifications, demandes VNC |
| `/var/lib/nexora/backups/` | root 0700 | Sauvegardes (manifeste + archive) |
| `/home/player/Games/` | player:nexora-media 2770 | roms, bios, saves, states |

L'état partagé entre les processus console et administration passe par SQLite : notifications et demandes de contrôle VNC. Les réglages sont relus quand le fichier change, d'après sa date de modification.

## Interfaces

- **Interface TV** : `http://127.0.0.1:8080`, accessible uniquement en local (loopback). Navigation spatiale à la manette (Gamepad API, mapping standard) avec repli clavier. L'administration est déverrouillée par un code PIN pendant 10 minutes.
- **Dashboard web** : `https://<ip>:8443`, réservé au réseau local. La restriction est appliquée deux fois : par l'application (plages RFC 1918, 100.64/10, link-local, ULA) et par nftables. La connexion par mot de passe crée une session dans un cookie `HttpOnly; Secure; SameSite=Strict`, et chaque requête modifiante doit porter l'en-tête `X-Nexora-CSRF`.
- **SSH** : désactivé par défaut, réservé au réseau local. `AllowGroups nexora-ssh`, root interdit, fail2ban actif.
- **Partage d'écran** : x11vnc, désactivé par défaut. Il démarre en lecture seule avec un mot de passe aléatoire par session. Le contrôle exige une acceptation sur la TV (la demande expire après 120 s). noVNC est servi en HTTPS.

## Démarrage

1. Le chargeur (GRUB en UEFI, syslinux en BIOS) passe les paramètres `boot=live persistence persistence-label=nexora-data persistence-media=removable-usb`. live-boot ne cherche la persistance **que sur les supports USB amovibles**.
2. `nexora-diskguard` s'exécute avant `local-fs.target`, puis à chaque nouveau disque (règle udev) : `blockdev --setro` sur les disques internes et leurs partitions.
3. `nexora-firstboot` génère, si besoin, le certificat TLS et les clés SSH, puis corrige les droits.
4. Le helper (activé par socket), l'API et le dashboard démarrent.
5. tty1 ouvre la session automatique, qui lance `startx` puis openbox, le kiosk Chromium et l'agent de session.
6. Au premier démarrage, l'assistant guide les étapes : langue, réseau, manette, persistance, compte administrateur, préférences, services.

## Installation sur disque (optionnelle)

- Module `system/installer.py`, action helper `system.install`, routes `GET/POST /api/system/install`, vue TV `install`, entrée de démarrage `nexora.installer=1`.
- Étapes : vérifications → `wipefs` → GPT (`sfdisk`) → `mkfs.vfat`/`mkfs.ext4` → `unsquashfs` de `live/filesystem.squashfs` → copie optionnelle de `/etc/nexora`, `/var/lib/nexora`, `/home/player` → `fstab` et marqueur `/etc/nexora/installed` → purge de live-boot, `update-initramfs` → `grub-install` (EFI signé `--bootloader-id=debian` + chemin de secours `EFI/BOOT`, et `i386-pc`) → `grub-mkconfig`.
- Pendant l'installation, le disque cible est inscrit dans `/run/nexora/install-target` : le disk guard le laisse en écriture, puis le reprotège à la fin.
- Système installé : `disks.boot_disk` renvoie le disque de `/` ; la persistance USB, inutile, est masquée ; sauvegardes et mises à jour fonctionnent sans elle.

## Persistance

- La partition ext4 `nexora-data` est ajoutée **dans l'espace libre de la clé de démarrage uniquement**. `sfdisk --append` est refusé si le disque n'est pas USB ou amovible, si la table n'est pas DOS, ou s'il n'y a plus de place.
- Le fichier `persistence.conf` contient `/ union` : tout le système est persistant.
- La protection contre les coupures repose sur le journal ext4, des écritures atomiques avec fsync pour les réglages, SQLite WAL et une entrée de démarrage « réparer la persistance » (`forcefsck`).
- Sans persistance, NEXORA fonctionne en mode éphémère et le signale.
