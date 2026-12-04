# Matériel cible et GT 710

## Configuration de référence

| Composant | Référence | Remarques |
|---|---|---|
| Processeur | Intel x86-64 (64 bits) | Le microcode Intel/AMD est inclus |
| Mémoire | 8 Go | 4 Go minimum (fluidité réduite). zram compresse 40 % de la RAM |
| Carte graphique | NVIDIA GeForce GT 710 | Pilote libre `nouveau`, voir ci-dessous |
| Manette | Xbox 360 / One / Series (USB) | Pilote noyau `xpad`. Bluetooth : voir [CONTROLLER.md](CONTROLLER.md) |
| Clé USB | 16 Go minimum, USB 3 recommandé | ≈ 2 Go pour le système, le reste pour la persistance (jeux, réglages) |
| Démarrage | UEFI ou BIOS (Legacy/CSM) | Secure Boot : voir plus bas |

## GeForce GT 710 sous NEXORA

**Identification** : la plupart des GT 710 sont des **Kepler GK208** (identifiants PCI `10de:128b`, `10de:1287`, `10de:1288`, `10de:1289`, `10de:128a`, `10de:128c`). Certaines anciennes cartes sont des **Fermi GF119** (`10de:104a`, `10de:104b`, `10de:1058`, `10de:105a`). NEXORA affiche le modèle détecté et le pilote actif dans *Administration → Système*, avec une note adaptée.

**Pilote** : Debian 13 ne fournit plus le pilote propriétaire NVIDIA 470 (le dernier à prendre en charge Kepler), et les pilotes NVIDIA actuels ne gèrent plus Kepler. NEXORA utilise donc **nouveau + Mesa 25** (OpenGL 4.x selon la puce, Vulkan via NVK limité ou absent sur Kepler).

**Ce qui est attendu (non mesuré sur la carte réelle à ce jour)** :

| Usage | Attente | Statut |
|---|---|---|
| Interface 1080p | Fluide (rendu Chromium) | En attente de test physique |
| Rétro 2D (NES, SNES, GB/GBA, Mega Drive) | Plein régime, limité par le CPU | En attente de test physique |
| 3D légère (N64, PS1 via les cœurs logiciels) | Correct selon le CPU | En attente de test physique |
| GameCube / Wii (Dolphin) | Très limité sous nouveau | Limité matériellement |
| Moonlight 1080p60 | Le décodage H.264 matériel passe par VDPAU/VA-API sous nouveau (support partiel) ; sinon décodage CPU | En attente de test physique |
| Cloud gaming (navigateur) | Décodage vidéo surtout logiciel | En attente de test physique |
| Jeux PC récents en local | Non réaliste | Limité matériellement |

> NEXORA ne promet aucune performance qui n'a pas été mesurée. Les mesures sur matériel réel seront ajoutées à [COMPATIBILITY.md](COMPATIBILITY.md).

**Remarques** :
- **Reclocking** : sous nouveau, les cartes Kepler restent à leur fréquence de démarrage. C'est la limite principale.
- **Écran noir au démarrage** : choisir « graphismes sans échec » dans le menu de démarrage (`nomodeset nexora.safegfx=1`). L'affichage passe alors par le framebuffer, sans accélération.
- **Sorties vidéo** : les GT 710 ont souvent HDMI, DVI et VGA. HDMI est recommandé pour l'audio vers la TV.

## Secure Boot

L'image utilise la chaîne signée Debian (`shim-signed` et `grub-efi-amd64-signed`) lorsque live-build la prend en charge pour `iso-hybrid`. Si la carte mère refuse de démarrer, désactiver Secure Boot dans le firmware UEFI. **Non vérifié sur matériel réel.**

## Disques internes

NEXORA **ne modifie jamais les disques internes** :
- aucune installation, aucun partitionnement, aucun formatage ;
- `nexora-diskguard` les passe en lecture seule (`blockdev --setro`) au démarrage et à chaque branchement ;
- le montage est possible uniquement en lecture seule, depuis *Administration → Disques*. Pour ext4, l'option `noload` évite même le rejeu du journal ;
- aucune partition swap interne n'est activée.
