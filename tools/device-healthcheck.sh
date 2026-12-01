#!/usr/bin/env bash
# Meizu 16s Pro (m1973) On-Device Full Hardware & Headless Healthcheck
# Audits every required capability: USB Gadget/ttyGS0, merged-usr, Wi-Fi/BT/NFC,
# PM8150B bypass charging & status coherence, headless display bias power-down,
# Adreno 640 renderD128, UFS UNMAP, remoteproc, and camera zero-idle-power.

set -u

echo "================================================================"
echo " Meizu 16s Pro (m1973 / SM8150) Mainline Bring-up Healthcheck"
echo " $(date -u '+%Y-%m-%d %H:%M:%S UTC') | $(uname -a)"
echo "================================================================"

echo -e "\n[1] Merged-usr & Storage (UFS 3.0 UNMAP)"
ls -ld /lib /usr/lib/modules/"$(uname -r)" 2>&1 || true
for d in /sys/class/scsi_disk/*/provisioning_mode; do
    [ -r "$d" ] && printf '  %s = %s\n' "$d" "$(cat "$d")"
done
df -h /

echo -e "\n[2] USB Gadget & Serial Console (/dev/ttyGS0)"
ls -l /dev/ttyGS0 2>&1 || echo "  WARN: /dev/ttyGS0 missing"
cat /sys/kernel/config/usb_gadget/m16sp/UDC 2>/dev/null | sed 's/^/  UDC: /' || echo "  WARN: ConfigFS UDC not bound"
systemctl is-active serial-getty@ttyGS0 m16sp-usb-gadget 2>&1 | sed 's/^/  svc: /' || true

echo -e "\n[3] Headless Display Power-Down & Render-Only GPU"
ls -l /dev/dri/ 2>&1 | sed 's/^/  /' || true
echo "  Desktop boot-enabled check (MUST be disabled):"
for s in lightdm rustdesk; do
    printf '    %s: enabled=%s active=%s\n' "$s" \
        "$(systemctl is-enabled "$s" 2>/dev/null || echo not-installed)" \
        "$(systemctl is-active "$s" 2>/dev/null || echo inactive)"
done
if [ -r /sys/kernel/debug/regulator/regulator_summary ]; then
    echo "  PM8150L Display Bias & Panel LDOs (expect use=0 / disabled):"
    grep -E 'pm8150l_(ibb|ab|oledb|lcdb)|vreg_l14a|vreg_l8c|cam_main' /sys/kernel/debug/regulator/regulator_summary | sed 's/^/    /' || true
fi
dmesg | grep -iE 'pm8150l-disp-bias|wled|adreno|msm' | tail -n 12 | sed 's/^/  dmesg: /' || true

echo -e "\n[4] PM8150B SMB5 Bypass Charging & Status Coherence"
for p in /sys/class/power_supply/*; do
    [ -d "$p" ] || continue
    printf '  %s: status=%s online=%s cap=%s behav=%s V=%s I=%s\n' \
        "$(basename "$p")" \
        "$(cat "$p/status" 2>/dev/null || echo -)" \
        "$(cat "$p/online" 2>/dev/null || echo -)" \
        "$(cat "$p/capacity" 2>/dev/null || echo -)" \
        "$(cat "$p/charge_behaviour" 2>/dev/null || echo -)" \
        "$(cat "$p/voltage_now" 2>/dev/null || echo -)" \
        "$(cat "$p/current_now" 2>/dev/null || echo -)"
done
systemctl is-active m16sp-battery-guard 2>&1 | sed 's/^/  m16sp-battery-guard: /' || true

echo -e "\n[5] Remoteproc, Wi-Fi (WCN3998), Bluetooth & NFC"
for r in /sys/class/remoteproc/remoteproc*; do
    [ -d "$r" ] && printf '  %s (%s): %s\n' "$(basename "$r")" "$(cat "$r/name" 2>/dev/null)" "$(cat "$r/state" 2>/dev/null)"
done
ip -4 -br addr show 2>/dev/null | sed 's/^/  net: /'
rfkill list 2>/dev/null | sed 's/^/  rfkill: /'
ls -d /sys/class/nfc/nfc* 2>/dev/null | sed 's/^/  nfc: /' || echo "  nfc: none yet (check dtbo I2C9/GPIO)"

echo -e "\n[6] Rear Camera (:8088) & Zero-Idle-Power Audit"
systemctl is-active m16sp-cam-http 2>&1 | sed 's/^/  m16sp-cam-http: /' || true
[ -x /usr/local/bin/m16sp-cam-snap ] && /usr/local/bin/m16sp-cam-snap --check | sed 's/^/  cam-snap: /'
if [ -r /sys/kernel/debug/pm_genpd/pm_genpd_summary ]; then
    grep -iE 'titan|ife|cam' /sys/kernel/debug/pm_genpd/pm_genpd_summary | sed 's/^/  genpd: /' || true
fi

echo -e "\n[7] CPU Frequencies & Thermal"
for p in /sys/devices/system/cpu/cpufreq/policy*; do
    [ -d "$p" ] && printf '  %s: gov=%s cur=%s kHz\n' "$(basename "$p")" \
        "$(cat "$p/scaling_governor" 2>/dev/null)" "$(cat "$p/scaling_cur_freq" 2>/dev/null)"
done
echo "================================================================"
