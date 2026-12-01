#!/usr/bin/env bash
# Meizu 16s Pro (m1973) Flyme Stock Firmware Extractor
# Copies required SM8150 / WCN3998 / Adreno 640 / DSP / Audio firmware from mounted
# stock partitions into Debian 13 merged-usr /usr/lib/firmware (NEVER /lib directly).

set -euo pipefail

SRC_ROOT="${1:-/mnt/stock}"
DST_FW="${2:-/usr/lib/firmware}"

M1973_DIR="${DST_FW}/qcom/sm8150/meizu/m1973"
WCN_DIR="${DST_FW}/ath10k/WCN3990/hw1.0"
QCA_DIR="${DST_FW}/qca"

mkdir -p "$M1973_DIR" "$WCN_DIR" "$QCA_DIR"

echo "=== Extracting Meizu 16s Pro (m1973) firmware from ${SRC_ROOT} -> ${DST_FW} ==="

copy_glob() {
    local src_dir="$1"
    local pattern="$2"
    local dst_dir="$3"
    local count=0
    if [ -d "$src_dir" ]; then
        while IFS= read -r -d '' f; do
            cp -a "$f" "$dst_dir/"
            count=$((count + 1))
        done < <(find "$src_dir" -maxdepth 3 -type f -name "$pattern" -print0 2>/dev/null)
    fi
    echo "  [${pattern}] from ${src_dir} -> ${count} file(s)"
}

# 1. GPU (Adreno 640 ZAP shader + SQE/GMU), Remoteproc (ADSP/CDSP/SLPI/MPSS/Venus/IPA)
for base in "${SRC_ROOT}/firmware_mnt/image" "${SRC_ROOT}/vendor/firmware_mnt/image" "${SRC_ROOT}/vendor/firmware" "${SRC_ROOT}/modem/image"; do
    [ -d "$base" ] || continue
    for pat in "a640*" "adsp*" "cdsp*" "slpi*" "modem*" "mba*" "venus*" "ipa_fws*" "wlanmdsp*"; do
        copy_glob "$base" "$pat" "$M1973_DIR"
    done
    # Copy WCN3998/WCN3990 WLAN board data and DSP image
    copy_glob "$base" "wlanmdsp.mbn" "$WCN_DIR"
    copy_glob "$base" "bdwlan*" "$WCN_DIR"
done

# 2. Bluetooth (WCN3998 Cherokee firmware: crbtfw*.tlv & crnv*.bin)
for btbase in "${SRC_ROOT}/bt_firmware/image" "${SRC_ROOT}/vendor/bt_firmware/image" "${SRC_ROOT}/bluetooth/image"; do
    [ -d "$btbase" ] || continue
    copy_glob "$btbase" "crbtfw*" "$QCA_DIR"
    copy_glob "$btbase" "crnv*" "$QCA_DIR"
    copy_glob "$btbase" "rampatch*" "$QCA_DIR"
    copy_glob "$btbase" "nvm*" "$QCA_DIR"
done

# 3. ADSP/CDSP/SLPI JSON service registries for pd-mapper
for dspbase in "${SRC_ROOT}/dsp" "${SRC_ROOT}/vendor/dsp" "${SRC_ROOT}/firmware_mnt/image"; do
    [ -d "$dspbase" ] || continue
    copy_glob "$dspbase" "*.jsn" "$M1973_DIR"
done

# 4. Generate SHA-256 inventory (never commit proprietary blobs to public git!)
(cd "$DST_FW" && find qcom/sm8150/meizu/m1973 ath10k/WCN3990/hw1.0 qca -type f 2>/dev/null | sort | xargs -r sha256sum) > "${M1973_DIR}/FIRMWARE_SHA256.txt" || true

echo "=== Summary ==="
ls -lh "$M1973_DIR" | head -n 30
echo "Done. Remember: do NOT commit extracted vendor blobs into public Git repositories."
