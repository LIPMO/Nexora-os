# Tests

NEXORA distingue trois niveaux de tests. **Seuls les deux premiers sont réalisés à ce jour.**

## 1. Tests automatisés (à chaque commit, CI GitHub Actions `ci.yml`)

| Suite | Commande | Contenu |
|---|---|---|
| Lint | `ruff check .`, `shellcheck`, `node --check`, validation JSON | Qualité et sécurité du code (règles Bandit `S` incluses) |
| Unitaires et API | `pytest -q` | 158 tests, détaillés ci-dessous |
| Interface (end-to-end) | `scripts/test-ui.sh` | Chromium piloté par Playwright, au clavier comme une manette |
| Paquet | job `package` | Construction de `nexora-core.deb`, installation dans Debian 13 propre, démarrage de l'API |

Les tests unitaires et API couvrent :
- la sécurité : scrypt, PIN, politique réseau local, verrouillage, CSRF, sessions, interdiction de l'admin à distance sans connexion ;
- les disques : classification interne / externe / démarrage, refus d'écrire sur un disque interne, montage interne en lecture seule ;
- la persistance : planification, refus hors USB ;
- l'installation sur disque : la clé n'est jamais proposée, refus des disques montés, trop petits ou changés, étapes et configuration GRUB/fstab, nettoyage en cas d'échec, console TV uniquement, confirmation tapée ;
- le Wi-Fi : le secret n'apparaît jamais dans les arguments ni dans les journaux ;
- le Store : validation du catalogue, dépendances, refus des sources non vérifiées, erreurs GPG ;
- les sauvegardes : SHA-256, rotation qui conserve la dernière sauvegarde valide, restauration qui refuse les chemins hors des dossiers prévus et les liens ;
- le lancement : liste blanche, refus d'un cœur ou d'une ROM hors des dossiers ;
- le Bluetooth : adresses MAC validées, appairage, refus des opérations inconnues ;
- le temps de jeu : chaque session comptée une seule fois, durées bornées, totaux conservés après purge de l'historique, migration des anciennes bases ;
- Moonlight, l'audio et l'écran (refus des injections), les fonds d'écran (types, traversée de chemin).

Le test d'interface couvre :
- l'assistant de premier démarrage et l'accueil ;
- toutes les vues de la console TV ;
- le déverrouillage de l'administration par code PIN ;
- le dashboard : connexion (refus puis succès), toutes les pages, import d'un fichier de jeu.

## 2. Tests en machine virtuelle (`scripts/test-vm.sh`, CI `iso.yml`)

QEMU (q35, 4 Go, KVM si disponible, sinon émulation TCG). L'ISO est copiée sur une image disque branchée comme **clé USB amovible** (`usb-storage, removable=on` sur xHCI). Un **disque interne** virtio partitionné est branché à côté. L'auto-test intégré (`nexora.selftest=…`) affiche ses résultats sur le port série.

| Test | Vérifie |
|---|---|
| `boot` | Démarrage live-boot, helper, API console, dashboard HTTPS, interface servie, nftables, NetworkManager, protection des disques internes (lecture seule effective), SSH désactivé par défaut, serveur X, kiosk Chromium, agent de session. Depuis l'hôte : dashboard HTTPS joignable via le NAT (réseau privé), certificat. Capture de l'écran TV |
| `install` | 1) depuis la clé, installation par le helper sur un disque de 20 Go qui imite un PC Windows (copie des données comprise) ; 2) démarrage du disque seul en **BIOS** ; 3) démarrage du disque seul en **UEFI avec Secure Boot actif** (OVMF, clés Microsoft). Le système installé repasse l'auto-test complet |
| `persistence` | 1) création de la partition `nexora-data` par le helper, sur la clé de démarrage (vrai chemin de code) ; 2) redémarrage avec persistance et écriture d'un marqueur ; 3) nouveau redémarrage et relecture du marqueur |

Les résultats et captures sont dans `out/vm-test/` (artefact CI `vm-test-results`).

## 3. Tests sur matériel physique — **en attente**

Aucun test physique n'a été réalisé. À faire avant toute version stable :

| Test | Matériel |
|---|---|
| Démarrage UEFI et BIOS, Secure Boot | PC Intel cible |
| Affichage 1080p, sortie HDMI, entrée « graphismes sans échec » | GT 710 (Kepler GK208) |
| Fluidité de l'interface, mesures FPS RetroArch par système | GT 710 + CPU cible |
| Manettes USB (360/One/Series), Bluetooth, plusieurs manettes, bouton Xbox | Manettes réelles |
| Wi-Fi (WPA2/WPA3), réseau masqué, diagnostic | Cartes Wi-Fi courantes (Intel, Realtek, Atheros) |
| Persistance sur clé réelle, coupure de courant brutale, réparation | Clés USB 2.0 / 3.0 de plusieurs marques |
| Moonlight 1080p60 (Ethernet et Wi-Fi), cloud gaming | Hôte Sunshine, connexion Internet |
| Audio HDMI / jack, volume | TV et casque |
| Protection des disques internes avec Windows (BitLocker, hibernation) | PC familial |

Les résultats seront consignés dans [COMPATIBILITY.md](COMPATIBILITY.md) : modèle exact, version de NEXORA, date, résultat mesuré.
