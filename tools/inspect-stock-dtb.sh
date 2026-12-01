#!/usr/bin/env bash
# Inspect backed-up Meizu 16s Pro stock boot.img, dtbo.img, and runtime-fdt.dtb
# Extracts exact boot header parameters, reserved-memory, NFC, camera, AMOLED bias,
# and audio Smart PA nodes for finalizing dts/sm8150-meizu-m1973.dts.

set -euo pipefail

BACKUP_DIR="${1:-}"
[ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ] || {
    echo "Usage: $0 <backup_dir_from_backup-partitions.sh>" >&2
    exit 1
}

command -v dtc >/dev/null 2>&1 || { echo "ERROR: dtc not installed (brew install dtc / apt install device-tree-compiler)." >&2; exit 1; }
OUT="$BACKUP_DIR/decompiled"
mkdir -p "$OUT"

python3 -I - "$BACKUP_DIR" "$OUT" <<'PYEOF'
import os, re, struct, subprocess, sys

bdir, out = sys.argv[1], sys.argv[2]

boot_img = os.path.join(bdir, "boot.img")
if os.path.exists(boot_img):
    d = open(boot_img, "rb").read(4096)
    if d[:8] == b"ANDROID!":
        ks, ka, rs, ra, ss, sa, ta, ps, hv, osv = struct.unpack("<10I", d[8:48])
        name = d[48:64].split(b"\x00", 1)[0].decode("ascii", "ignore")
        cmdline = d[64:576].split(b"\x00", 1)[0].decode("ascii", "ignore")
        print("=== Stock boot.img Header ===")
        print(f"  header_version : {hv}")
        print(f"  pagesize       : {ps}")
        print(f"  kernel_size    : {ks} @ 0x{ka:x}")
        print(f"  ramdisk_size   : {rs} @ 0x{ra:x}")
        print(f"  second_size    : {ss} @ 0x{sa:x}")
        print(f"  tags_addr      : 0x{ta:x}")
        print(f"  os_version_raw : 0x{osv:x}")
        print(f"  board_name     : '{name}'")
        print(f"  cmdline        : {cmdline}")
    else:
        print("WARN: boot.img lacks ANDROID! magic")

def extract_fdts(bin_path, prefix):
    if not os.path.exists(bin_path):
        return []
    blob = open(bin_path, "rb").read()
    magic = b"\xd0\x0d\xfe\xed"
    pos = 0
    idx = 0
    dts_files = []
    while True:
        pos = blob.find(magic, pos)
        if pos < 0:
            break
        if pos + 28 <= len(blob):
            _, totalsize, _, _, _, ver, _ = struct.unpack(">7I", blob[pos:pos+28])
            if 40 <= totalsize <= 16*1024*1024 and pos + totalsize <= len(blob) and ver in (16, 17):
                dtb_f = os.path.join(out, f"{prefix}_{idx:02d}.dtb")
                dts_f = os.path.join(out, f"{prefix}_{idx:02d}.dts")
                open(dtb_f, "wb").write(blob[pos:pos+totalsize])
                r = subprocess.run(["dtc", "-I", "dtb", "-O", "dts", "-o", dts_f, dtb_f],
                                   capture_output=True, text=True)
                if r.returncode == 0:
                    dts_files.append(dts_f)
                    print(f"Decompiled {os.path.basename(bin_path)} #{idx} ({totalsize}B) -> {dts_f}")
                idx += 1
                pos += totalsize
                continue
        pos += 4
    return dts_files

all_dts = []
all_dts += extract_fdts(os.path.join(bdir, "runtime-fdt.dtb"), "runtime")
all_dts += extract_fdts(os.path.join(bdir, "dtbo.img"), "dtbo")
all_dts += extract_fdts(boot_img, "boot")

print("\n=== Hardware Audit Hits Across Extracted DTS ===")
pats = {
    "NFC": r"(pn553|nq-nci|nq@28|nfc_int|nfc_enable)",
    "CAMERA": r"(imx586|imx350|imx481|twl80125|cam-sensor|actuator|ois|csiphy|mclk)",
    "DISPLAY_BIAS": r"(oledb|lcdb|qcom,amoled|panel0|s6e3|samsung|wled)",
    "AUDIO_PA": r"(tfa98|cs35l|tas25|wcd934|wsa88|fsa4480|smartpa)",
    "BATTERY": r"(qcom,battery-data|max-voltage-uv|fcc-mah|pm8150b)",
    "KEYS": r"(vol_up|volume_up|gpio-keys|pm8150_gpios)",
}
for dts_f in all_dts:
    text = open(dts_f, errors="ignore").read()
    hits = {}
    for k, pat in pats.items():
        m = re.findall(pat, text, re.I)
        if m:
            hits[k] = sorted(set(x.lower() for x in m))[:8]
    if hits:
        print(f"  {os.path.basename(dts_f)}: {hits}")
PYEOF
