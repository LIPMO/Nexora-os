# Matrice de compatibilité

Légende : **Testée VM** = vérifiée automatiquement en machine virtuelle QEMU · **En attente de test physique** = implémentée mais jamais essayée sur le matériel · **Limitée matériellement** · **Incompatible**.

> Aucune ligne n'est marquée « Fonctionnelle sur matériel » : aucun test physique n'a encore été réalisé. Pour contribuer un résultat, ouvrez une issue avec le modèle exact, la version de NEXORA et ce qui a été mesuré.

## Plates-formes de démarrage

| Plate-forme | Statut | Notes |
|---|---|---|
| QEMU q35, BIOS (SeaBIOS), clé USB émulée | Testée VM | Démarrage, protection du disque interne, persistance (création, écriture, relecture) : PASS le 2026-12-04 |
| QEMU, UEFI (OVMF) + Secure Boot | Testée VM pour le **disque installé** (shim et GRUB signés, `secure_boot=enabled`) ; clé Live en UEFI : à tester | 2026-12-05 |
| QEMU, BIOS, disque installé (virtio) | Testée VM | Installation et démarrage : PASS le 2026-12-05 |
| PC Intel, UEFI | En attente de test physique | Secure Boot : désactiver si refus |
| PC Intel, BIOS / CSM | En attente de test physique | |

## Cartes graphiques

| Carte | Pilote | Statut |
|---|---|---|
| NVIDIA GT 710 (Kepler GK208) | nouveau + Mesa 25 | En attente de test physique — performances 3D limitées (pas de reclocking) |
| NVIDIA GT 710 (Fermi GF119) | nouveau | En attente de test physique |
| NVIDIA Kepler avec pilote propriétaire 470 | — | Incompatible (pilote absent de Debian 13) |
| Intel HD / UHD (iGPU) | i915 / Mesa | En attente de test physique |
| AMD Radeon (GCN et suivantes) | amdgpu / Mesa | En attente de test physique |
| virtio-gpu (QEMU) | virtio / llvmpipe | Testée VM |

## Manettes

| Manette | Statut |
|---|---|
| Xbox 360 filaire | En attente de test physique (xpad) |
| Xbox One / Series en USB | En attente de test physique (xpad) |
| Xbox One S / Series en Bluetooth | Limitée — appairage par SSH (`bluetoothctl`) ; En attente de test physique |
| Adaptateur sans fil Xbox | Incompatible (pilote xone non inclus) |
| Clavier (repli) | Testée (tests Playwright de l'interface) |

## Fonctionnalités et services

| Fonction | Statut | Remarque |
|---|---|---|
| RetroArch : NES, SNES, GB/GBC, GBA, Mega Drive (cœurs inclus) | Implémentée — En attente de test physique | Cœurs : nestopia, snes9x, gambatte, mgba, genesis_plus_gx |
| N64, PS1, DS, GameCube, DOS, ScummVM | Implémentée via le Store — En attente de test physique | GameCube : Limitée matériellement sur GT 710 |
| Xbox Cloud Gaming (Chromium) | Implémentée — En attente de test physique | Linux non officiellement pris en charge par le service |
| GeForce NOW (Chromium) | Implémentée — En attente de test physique | Idem |
| Steam Big Picture (Flatpak) | Implémentée — En attente de test physique | Jeux locaux peu réalistes sur GT 710 |
| Steam Link (Flatpak) | Implémentée — En attente de test physique | |
| Moonlight (Flatpak) + Sunshine | Implémentée — En attente de test physique | Décodage matériel partiel sous nouveau |
| Wi-Fi Intel / Realtek / Atheros / Broadcom | Firmwares inclus — En attente de test physique | |
| Dashboard web (Chrome, Firefox, Safari mobile) | Testée (Chromium desktop + mobile émulé) | Avertissement de certificat auto-signé |
| noVNC (navigateur) | Implémentée — En attente de test | |
