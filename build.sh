#!/bin/bash
# Builds win2glpi.iso. Run as root on Debian 13, or on anything that has Docker.
set -euo pipefail
SRC=${SRC_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}
. /etc/os-release

if [ "${ID:-}:${VERSION_CODENAME:-}" != debian:trixie ]; then
    command -v docker >/dev/null || { echo "Needs Debian 13 (trixie) or Docker." >&2; exit 1; }
    exec docker run --rm --privileged -v "$SRC:/src" debian:trixie bash /src/build.sh
fi
[ "$(id -u)" = 0 ] || { echo "Run this as root (sudo ./build.sh)." >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
apt-get update
apt-get install -y --no-install-recommends \
    live-build ca-certificates xorriso squashfs-tools mtools dosfstools cpio

# Work on a native Linux filesystem: a Windows or network folder cannot hold a chroot
WORK=$(mktemp -d /var/tmp/win2glpi.XXXXXX)
trap 'cd /; [ -d "$WORK/chroot" ] && (cd "$WORK" && lb clean --all >/dev/null 2>&1) || true; rm -rf --one-file-system "$WORK"' EXIT
cd "$WORK"

lb config \
    --architecture amd64 \
    --distribution trixie \
    --archive-areas "main contrib non-free non-free-firmware" \
    --binary-image iso-hybrid \
    --linux-flavours amd64 \
    --backports false \
    --security true \
    --mirror-chroot-security http://deb.debian.org/debian-security/ \
    --mirror-binary-security http://deb.debian.org/debian-security/ \
    --updates true \
    --apt-recommends false \
    --apt-indices false \
    --firmware-chroot false \
    --firmware-binary false \
    --debian-installer none \
    --memtest none \
    --uefi-secure-boot enable \
    --iso-volume WIN2GLPI \
    --image-name win2glpi \
    --bootappend-live "boot=live components quiet loglevel=3 nomodeset hostname=win2glpi"

cp -r "$SRC/config/." config/
# Undo Windows line endings and lost permissions, in case the project was unzipped there
find "$SRC/config" -type f ! -name "*.gz" -printf '%P\0' | (cd config && xargs -0 sed -i 's/\r$//')
chmod 755 config/hooks/normal/9000-*

lb build 2>&1 | tee "$SRC/build.log"

ISO=$(find . -maxdepth 1 -name 'win2glpi*.iso' | head -n 1)
[ -n "$ISO" ] || { echo "The build failed; see build.log" >&2; exit 1; }
cp "$ISO" "$SRC/win2glpi.iso"
(cd "$SRC" && sha256sum win2glpi.iso | tee win2glpi.iso.sha256 && ls -lh win2glpi.iso)
