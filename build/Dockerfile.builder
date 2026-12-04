# Reproducible build environment for the NEXORA OS live ISO.
FROM debian:trixie
ENV DEBIAN_FRONTEND=noninteractive
RUN echo "deb http://deb.debian.org/debian trixie main contrib non-free non-free-firmware" > /etc/apt/sources.list \
 && rm -f /etc/apt/sources.list.d/* \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      live-build debootstrap squashfs-tools xorriso isolinux syslinux-common \
      grub-pc-bin grub-efi-amd64-bin grub-efi-amd64-signed shim-signed mtools dosfstools \
      dpkg-dev fakeroot ca-certificates python3 rsync zstd xz-utils cpio file \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
