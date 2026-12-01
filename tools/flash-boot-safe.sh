#!/usr/bin/env bash
# Meizu 16s Pro (m1973) Safe Boot Image Test & Verified Flash Helper
#
# Modes:
#   1) Host fastboot mode (--mode fastboot-boot | fastboot-flash):
#      REQUIRES explicit --serial <MEIZU_SERIAL>; defaults to non-destructive
#      `fastboot boot` first before flashing.
#   2) On-device block flash mode (--mode block-flash):
#      Writes strictly via /dev/disk/by-partlabel/<boot|boot_a|boot_b> and
#      performs full-image SHA-256 readback verification!

set -euo pipefail

MODE="fastboot-boot"
SERIAL=""
IMAGE=""
PARTLABEL="boot"

usage() {
    cat <<EOF
Usage:
  Host temporary RAM test (RECOMMENDED FIRST):
    $0 --mode fastboot-boot --serial <MEIZU_SERIAL> --image <boot-rescue.img>

  Host fastboot flash (after verifying fastboot boot succeeds):
    $0 --mode fastboot-flash --serial <MEIZU_SERIAL> --image <boot-debian.img> [--part boot]

  On-device block write with full SHA-256 readback verification:
    $0 --mode block-flash --image <boot-debian.img> [--part boot]
EOF
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --mode)   MODE="${2:-}"; shift 2 ;;
        --serial) SERIAL="${2:-}"; shift 2 ;;
        --image)  IMAGE="${2:-}"; shift 2 ;;
        --part)   PARTLABEL="${2:-}"; shift 2 ;;
        *)        usage ;;
    esac
done

[ -n "$IMAGE" ] && [ -f "$IMAGE" ] || { echo "ERROR: --image <file> required." >&2; usage; }

# Verify ANDROID! boot image magic before touching hardware
MAGIC=$(dd if="$IMAGE" bs=8 count=1 2>/dev/null || true)
[ "$MAGIC" = "ANDROID!" ] || { echo "ERROR: $IMAGE does not start with ANDROID! magic." >&2; exit 2; }

IMG_SIZE=$(stat -c%s "$IMAGE" 2>/dev/null || stat -f%z "$IMAGE")
IMG_SHA=$(sha256sum "$IMAGE" 2>/dev/null | awk '{print $1}' || shasum -a 256 "$IMAGE" | awk '{print $1}')
echo "Image : $IMAGE (${IMG_SIZE} bytes)"
echo "SHA256: $IMG_SHA"

case "$MODE" in
    fastboot-boot|fastboot-flash)
        [ -n "$SERIAL" ] || { echo "ERROR: --serial <MEIZU_SERIAL> is mandatory." >&2; exit 1; }
        case "$SERIAL" in
            192.168.31.6*|192.168.31.11*|*usbmodem21201*|*usbmodemr11t*)
                echo "ABORT: Protected non-Meizu device serial '$SERIAL'!" >&2
                exit 2
                ;;
        esac
        FB_BIN="${FASTBOOT_BIN:-$(command -v fastboot || true)}"
        [ -n "$FB_BIN" ] || { echo "ERROR: fastboot not found in PATH." >&2; exit 1; }
        echo "Target fastboot serial: $SERIAL"
        "$FB_BIN" -s "$SERIAL" getvar product 2>&1 || true
        if [ "$MODE" = "fastboot-boot" ]; then
            echo "Running NON-DESTRUCTIVE fastboot boot (RAM only, stock boot untouched)..."
            exec "$FB_BIN" -s "$SERIAL" boot "$IMAGE"
        else
            echo "Flashing partition '${PARTLABEL}' on serial '${SERIAL}'..."
            exec "$FB_BIN" -s "$SERIAL" flash "$PARTLABEL" "$IMAGE"
        fi
        ;;
    block-flash)
        case "$PARTLABEL" in
            boot|boot_a|boot_b) ;;
            *) echo "ABORT: Refusing unexpected partlabel '$PARTLABEL' (only boot/boot_a/boot_b allowed)." >&2; exit 3 ;;
        esac
        DEV_LINK="/dev/disk/by-partlabel/${PARTLABEL}"
        [ -e "$DEV_LINK" ] || DEV_LINK="/dev/block/bootdevice/by-name/${PARTLABEL}"
        [ -b "$DEV_LINK" ] || { echo "ERROR: Partition block link not found: $DEV_LINK" >&2; exit 4; }
        REAL_DEV=$(readlink -f "$DEV_LINK")
        PART_SIZE=$(blockdev --getsize64 "$REAL_DEV")
        echo "Target block device: $DEV_LINK -> $REAL_DEV (${PART_SIZE} bytes)"
        if [ "$IMG_SIZE" -gt "$PART_SIZE" ]; then
            echo "ERROR: Image (${IMG_SIZE}) exceeds partition size (${PART_SIZE})!" >&2
            exit 5
        fi
        dd if="$IMAGE" of="$REAL_DEV" bs=4096 conv=fsync status=progress
        sync
        echo "Performing full SHA-256 readback verification (${IMG_SIZE} bytes)..."
        READ_SHA=$(head -c "$IMG_SIZE" "$REAL_DEV" | sha256sum | awk '{print $1}')
        echo "Expected: $IMG_SHA"
        echo "Readback: $READ_SHA"
        if [ "$IMG_SHA" != "$READ_SHA" ]; then
            echo "CRITICAL: SHA-256 READBACK MISMATCH! DO NOT REBOOT UNTIL RE-FLASHED!" >&2
            exit 6
        fi
        echo "PASS: Full SHA-256 readback verified on $DEV_LINK ($REAL_DEV)."
        ;;
    *)
        usage
        ;;
esac
