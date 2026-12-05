# Installation de NEXORA OS (clé USB, et disque dur en option)

NEXORA OS **ne s'installe jamais sur l'ordinateur**. Il démarre depuis une clé USB, et vos disques internes ne sont pas modifiés.

## Ce qu'il faut

- une clé USB de **16 Go minimum** (USB 3 recommandé ; 32 Go ou plus pour stocker beaucoup de jeux) ;
- l'image `nexora-os-<version>-amd64.iso` et son fichier `.sha256`, disponibles dans les *Releases* GitHub ou à construire soi-même (voir plus bas) ;
- un PC 64 bits qui démarre en UEFI ou en BIOS.

> ⚠️ **Le contenu de la clé USB sera entièrement effacé.**

## 1. Vérifier l'image

```sh
sha256sum -c nexora-os-<version>-amd64.iso.sha256
```
Sous Windows : `certutil -hashfile nexora-os-<version>-amd64.iso SHA256`, puis comparer avec le contenu du fichier `.sha256`.

## 2. Écrire la clé

### Linux (script fourni, avec garde-fous)

```sh
sudo scripts/make-usb.sh nexora-os-<version>-amd64.iso /dev/sdX --persistence
```
Le script :
- refuse tout disque qui n'est pas **USB et amovible**, ainsi que tout disque contenant un système monté ;
- vérifie la somme SHA-256 ;
- demande de **taper le nom du périphérique** pour confirmer ;
- relit la clé après écriture ;
- avec `--persistence`, crée tout de suite la partition de données `nexora-data`.

### Windows / macOS

Utilisez un outil d'écriture d'image en **mode image disque (DD)** : balenaEtcher, Rufus (choisir « mode DD » si demandé), ou `dd` sous macOS. La persistance sera alors créée au premier démarrage par l'assistant.

## 3. Démarrer sur la clé

1. Branchez la clé, puis allumez le PC en appuyant sur la touche du **menu de démarrage** (souvent F12, F11, F8 ou Échap).
2. Choisissez la clé USB (en mode UEFI si possible).
3. Le menu NEXORA s'affiche :

| Entrée | Usage |
|---|---|
| **NEXORA OS** | Démarrage normal, avec persistance |
| graphismes sans échec | Écran noir ou GT 710 capricieuse (`nomodeset`) |
| session temporaire | Rien n'est conservé |
| chargé en mémoire (toram) | Le système est copié en RAM (≥ 6 Go conseillés) |
| réparer la persistance | Vérifie et répare la partition de données (après une coupure de courant, par exemple) |

Si le PC refuse de démarrer la clé, désactivez **Secure Boot** dans le firmware UEFI.

## 4. Premier démarrage

L'assistant se pilote à la manette (A valider, B retour) :
1. langue ;
2. réseau : Ethernet automatique ou Wi-Fi avec le clavier virtuel ;
3. test de la manette ;
4. **persistance** : création de la partition `nexora-data` dans l'espace libre de la clé, puis redémarrage pour l'activer ;
5. **compte administrateur** : nom, mot de passe (dashboard web et SSH) et code PIN (accès Administration à la manette) ;
6. préférences ;
7. récapitulatif des services, tous désactivés par défaut sauf le dashboard web en réseau local.

## 5. Ajouter des jeux

NEXORA ne fournit **aucun jeu ni BIOS commercial**. Utilisez vos propres sauvegardes, obtenues légalement :
- dashboard web → **Jeux** → choisir le système → glisser les fichiers ;
- ou par SSH dans `~player/Games/roms/<système>/` ;
- les BIOS vont dans `Games/bios` : NEXORA vérifie leur empreinte MD5 et indique ceux qui manquent.

## 6. (Optionnel) Installer NEXORA sur un disque dur

La clé manque de place pour Steam, de gros jeux ou beaucoup d'applications ? NEXORA peut être installé sur un disque de l'ordinateur. **Le disque choisi est entièrement effacé.** Il n'y a pas de double démarrage avec Windows ni de redimensionnement : utilisez un disque dédié, ou acceptez de perdre son contenu.

1. Démarrez sur la clé et choisissez **« Installer NEXORA OS sur un disque dur »** dans le menu de démarrage. Vous pouvez aussi passer par *Administration → Disques et persistance → Installer NEXORA sur un disque dur…*.
2. Choisissez le disque. La clé NEXORA n'est jamais proposée. Un disque trop petit (moins de 16 Go) ou dont des partitions sont montées est refusé. Les partitions Windows (NTFS, BitLocker) sont signalées.
3. Choisissez de **copier vos données** (jeux, sauvegardes, comptes, réglages) ou de faire une installation vierge. Les applications du Store sont à réinstaller ensuite : elles prendront alors la place du disque.
4. Tapez **EFFACER** au clavier virtuel pour confirmer. L'installation prend de 5 à 20 minutes.
5. Éteignez, **retirez la clé**, rallumez. Si le PC ne démarre pas tout seul sur le disque, choisissez-le (ou « NEXORA OS ») dans le menu de démarrage du PC.

Le disque installé démarre en **UEFI**, Secure Boot compris (chaîne signée Debian), et en **BIOS**. Le menu de démarrage du disque garde une entrée « graphismes sans échec ». Les autres disques internes restent en lecture seule. L'installation se lance uniquement depuis la TV, jamais depuis le dashboard web. Gardez la clé : elle reste un système de secours complet.

### Mettre à jour une installation

- **Automatiquement** (à partir de la 0.2.0) : la console vérifie toutes les 6 h la dernière version publiée et l'installe seule quand aucun jeu ne tourne. Elle fait d'abord une sauvegarde. Le bouton est dans *Administration → Mises à jour*, où l'on peut aussi couper l'automatisme. Redémarrez après l'installation pour tout recharger.
- **Depuis une clé** (indispensable pour une installation 0.1.0, qui n'a pas encore les mises à jour à distance) : démarrez sur une clé récente, lancez l'installateur et choisissez le disque marqué « NEXORA déjà installé », puis **« Mettre à jour (garder tout) »**. Le système est remplacé. Jeux, sauvegardes, applications Flathub (Steam…), réglages, comptes, Wi-Fi et manettes Bluetooth sont conservés. Les applications installées depuis les dépôts Debian sont à réinstaller.

## Construire l'ISO soi-même

Prérequis : Linux avec Docker (le build utilise un conteneur privilégié Debian 13), environ 15 Go libres et une connexion Internet.

### Sous Windows (WSL2) — non testé par le projet

Le build fonctionne en principe sous Windows 10/11 via WSL2, mais il **doit se faire dans le système de fichiers Linux de WSL** (par exemple `~/Nexora-os`), jamais dans `C:\` ou `/mnt/c` : live-build crée un chroot avec des fichiers spéciaux que NTFS ne gère pas.

1. PowerShell en administrateur : `wsl --install -d Ubuntu`, puis redémarrer et créer l'utilisateur Ubuntu.
2. Installer **Docker Desktop** et activer *Settings → Resources → WSL integration → Ubuntu* (ou installer Docker directement dans Ubuntu : `sudo apt install docker.io`).
3. Dans le terminal **Ubuntu** :
   ```sh
   sudo apt update && sudo apt install -y git
   cd ~ && git clone https://github.com/LIPMO/Nexora-os.git && cd Nexora-os
   sudo scripts/build-iso.sh
   cp out/nexora-os-*-amd64.iso* /mnt/c/Users/<VotreNomWindows>/Downloads/
   ```
4. Écrire la clé avec Rufus (mode DD) ou balenaEtcher.

### Commandes

```sh
scripts/build-iso.sh            # produit out/nexora-os-<version>-amd64.iso + .sha256
scripts/test-vm.sh out/nexora-os-<version>-amd64.iso all   # tests en machine virtuelle (QEMU)
```
L'ISO n'est jamais ajoutée au dépôt git.
