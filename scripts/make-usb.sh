#!/usr/bin/env bash
# Write a NEXORA ISO to a USB stick (Linux), optionally with a persistence partition.
#
#   sudo scripts/make-usb.sh nexora-os-X.Y.Z-amd64.iso /dev/sdX [--persistence]
#
# Safety: only removable USB disks are accepted, never a disk holding a mounted system filesystem,
# the SHA-256 is checked when a .sha256 file is present, and you must type the device name to confirm.
# EVERYTHING ON THE TARGET USB STICK IS ERASED.
set -euo pipefail
ISO=${1:?usage: $0 ISO /dev/sdX [--persistence]}
DEV=${2:?usage: $0 ISO /dev/sdX [--persistence]}
PERSIST=${3:-}

die() { echo "ERREUR : $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "lancez ce script avec sudo"
[ -f "$ISO" ] || die "ISO introuvable : $ISO"
[ -b "$DEV" ] || die "$DEV n'est pas un périphérique bloc"
[ "$(lsblk -dno TYPE "$DEV")" = disk ] || die "$DEV n'est pas un disque entier (exemple : /dev/sdb, pas /dev/sdb1)"

TRAN=$(lsblk -dno TRAN "$DEV" | tr -d ' ')
RM=$(lsblk -dno RM "$DEV" | tr -d ' ')
HOTPLUG=$(lsblk -dno HOTPLUG "$DEV" | tr -d ' ')
[ "$TRAN" = usb ] || die "$DEV n'est pas un périphérique USB (transport : ${TRAN:-inconnu}). Refusé."
[ "$RM" = 1 ] || [ "$HOTPLUG" = 1 ] || die "$DEV n'est pas amovible. Refusé."

# Never touch a disk that holds a mounted system filesystem.
while read -r mnt; do
    case "$mnt" in
        /|/boot|/boot/efi|/home|/usr|/var) die "$DEV contient un système de fichiers monté sur $mnt. Refusé." ;;
    esac
done < <(lsblk -nro MOUNTPOINT "$DEV" | grep -v '^$' || true)

if [ -f "$ISO.sha256" ]; then
    echo "Vérification SHA-256…"
    (cd "$(dirname "$ISO")" && sha256sum -c "$(basename "$ISO").sha256") || die "somme de contrôle incorrecte"
fi

ISO_SIZE=$(stat -c %s "$ISO")
DEV_SIZE=$(blockdev --getsize64 "$DEV")
[ "$DEV_SIZE" -gt "$ISO_SIZE" ] || die "clé trop petite"
lsblk -o NAME,SIZE,MODEL,VENDOR,TRAN,FSTYPE,LABEL,MOUNTPOINT "$DEV"
echo
echo "TOUTES LES DONNÉES DE $DEV ($(lsblk -dno MODEL "$DEV" | xargs), $((DEV_SIZE / 1000000000)) Go) SERONT EFFACÉES."
read -r -p "Tapez le nom du périphérique ($(basename "$DEV")) pour confirmer : " answer
[ "$answer" = "$(basename "$DEV")" ] || die "confirmation incorrecte, rien n'a été écrit"

for p in $(lsblk -nro NAME "$DEV" | tail -n +2); do umount "/dev/$p" 2>/dev/null || true; done
echo "Écriture de l'image…"
dd if="$ISO" of="$DEV" bs=4M conv=fsync oflag=direct status=progress
sync

echo "Vérification de l'écriture…"
cmp -n "$ISO_SIZE" "$ISO" "$DEV" || die "la vérification a échoué : la clé est peut-être défectueuse"

if [ "$PERSIST" = --persistence ]; then
    echo "Création de la partition de persistance « nexora-data »…"
    partprobe "$DEV" 2>/dev/null || true
    # Free space after the ISO, aligned on 1 MiB.
    START=$(( (ISO_SIZE / 512 + 2047) / 2048 * 2048 ))
    echo "start=$START, type=83" | sfdisk --append --no-reread "$DEV"
    partprobe "$DEV" 2>/dev/null || partx -u "$DEV" || true
    udevadm settle
    PART=$(lsblk -nrpo NAME "$DEV" | tail -1)
    [ "$PART" != "$DEV" ] || die "partition de persistance introuvable"
    mkfs.ext4 -q -F -L nexora-data -m 1 "$PART"
    TMP=$(mktemp -d)
    mount "$PART" "$TMP"
    echo "/ union" > "$TMP/persistence.conf"
    sync; umount "$TMP"; rmdir "$TMP"
    echo "Persistance créée sur $PART."
else
    echo "Sans persistance : NEXORA proposera de la créer au premier démarrage (assistant)."
fi
sync
echo "Clé NEXORA prête. Démarrez l'ordinateur sur la clé USB (menu de démarrage : F12, F11, F8 ou Échap selon la carte mère)."
