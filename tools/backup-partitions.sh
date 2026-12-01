#!/usr/bin/env bash
# Meizu 16s Pro (m1973) Safe Stock Partition Backup Script (Host-side over ADB/TWRP)
# Multi-device safety: REQUIRES explicit --serial <MEIZU_SERIAL> and refuses to
# touch other development devices or run without explicit device identification.

set -euo pipefail

SERIAL=""
OUT_DIR=""
PARTITIONS=(boot dtbo vbmeta persist modem dsp bluetooth fsc fsg modemst1 modemst2 misc recovery)

usage() {
    cat <<EOF
Usage: $0 --serial <MEIZU_ADB_SERIAL> [--out <backup_dir>]

Safely backs up critical stock partitions from Meizu 16s Pro (m1973) in TWRP/root
ADB mode and verifies SHA-256 checksums on both device and host sides.
EOF
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --serial) SERIAL="${2:-}"; shift 2 ;;
        --out)    OUT_DIR="${2:-}"; shift 2 ;;
        *)        usage ;;
    esac
done

[ -n "$SERIAL" ] || { echo "ERROR: --serial <MEIZU_SERIAL> is mandatory for multi-device safety." >&2; usage; }

# Hard guard against accidentally targeting co-located development hosts/ports
case "$SERIAL" in
    192.168.31.6*|192.168.31.11*|*usbmodem21201*|*usbmodemr11t*)
        echo "ABORT: Refusing to target protected non-Meizu device serial '$SERIAL'!" >&2
        exit 2
        ;;
esac

ADB_BIN="${ADB_BIN:-$(command -v adb || true)}"
[ -n "$ADB_BIN" ] || { echo "ERROR: adb not found in PATH." >&2; exit 1; }

OUT_DIR="${OUT_DIR:-./stock-backups/m1973-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT_DIR"

echo "=== Verifying target device identity (serial=$SERIAL) ==="
MODEL=$("$ADB_BIN" -s "$SERIAL" shell "getprop ro.product.device 2>/dev/null || getprop ro.build.product 2>/dev/null || uname -n" | tr -d '\r')
echo "Reported product/host: ${MODEL:-unknown}"
echo "Partition layout check (A/B vs A-only):"
"$ADB_BIN" -s "$SERIAL" shell "ls -la /dev/block/bootdevice/by-name/ /dev/disk/by-partlabel/ 2>/dev/null | head -n 40" | tee "$OUT_DIR/partitions.txt"

MANIFEST="$OUT_DIR/SHA256SUMS.txt"
: > "$MANIFEST"

for part in "${PARTITIONS[@]}"; do
    DEV=$("$ADB_BIN" -s "$SERIAL" shell "readlink -f /dev/block/bootdevice/by-name/${part} 2>/dev/null || readlink -f /dev/disk/by-partlabel/${part} 2>/dev/null || true" | tr -d '\r')
    if [ -z "$DEV" ]; then
        echo "[SKIP] Partition '${part}' not found on device (check A/B suffix if applicable)"
        continue
    fi
    echo "[BACKUP] ${part} (${DEV}) -> ${OUT_DIR}/${part}.img"
    DEV_SHA=$("$ADB_BIN" -s "$SERIAL" shell "sha256sum '$DEV' 2>/dev/null | awk '{print \$1}'" | tr -d '\r')
    "$ADB_BIN" -s "$SERIAL" exec-out "dd if='$DEV' bs=1048576 2>/dev/null" > "${OUT_DIR}/${part}.img"
    HOST_SHA=$(shasum -a 256 "${OUT_DIR}/${part}.img" | awk '{print $1}')
    if [ -n "$DEV_SHA" ] && [ "$DEV_SHA" != "$HOST_SHA" ]; then
        echo "ERROR: SHA-256 MISMATCH for ${part}! device=${DEV_SHA} host=${HOST_SHA}" >&2
        exit 3
    fi
    echo "${HOST_SHA}  ${part}.img  (dev=${DEV})" >> "$MANIFEST"
    echo "  OK sha256=${HOST_SHA}"
done

echo "=== Saving runtime FDT & /proc/iomem ==="
"$ADB_BIN" -s "$SERIAL" shell "cat /proc/iomem 2>/dev/null" > "$OUT_DIR/proc-iomem.txt" || true
"$ADB_BIN" -s "$SERIAL" exec-out "cat /sys/firmware/fdt 2>/dev/null" > "$OUT_DIR/runtime-fdt.dtb" || true

echo "Backup complete: $OUT_DIR"
cat "$MANIFEST"
