#!/bin/bash
# Meizu 16s Pro (m1973 / WCN3998) Bluetooth Cold-Init & Deterministic Public MAC
set -u
WAIT=0
while [ ! -d /sys/class/bluetooth/hci0 ] && [ "$WAIT" -lt 30 ]; do
    sleep 1
    WAIT=$((WAIT + 1))
done
[ ! -d /sys/class/bluetooth/hci0 ] && exit 0

MAC=""
# Try deriving stable local MAC from wlan0 if no factory bt.mac is mounted
if [ -r /sys/class/net/wlan0/address ]; then
    W=$(cat /sys/class/net/wlan0/address | tr 'a-f' 'A-F')
    if echo "$W" | grep -qE '^([0-9A-F]{2}:){5}[0-9A-F]{2}$' && [ "$W" != "00:00:00:00:00:00" ]; then
        LAST=$(( 0x${W##*:} ^ 1 ))
        MAC=$(printf '%s:%02X' "${W%:*}" "$LAST")
    fi
fi
[ -z "$MAC" ] && MAC="02:16:73:BB:00:01"

if command -v btmgmt >/dev/null 2>&1; then
    printf '' | timeout 5 btmgmt --index 0 power off >/dev/null 2>&1 || true
    printf '' | timeout 5 btmgmt --index 0 public-addr "$MAC" >/dev/null 2>&1 || true
    printf '' | timeout 5 btmgmt --index 0 power on >/dev/null 2>&1 || true
fi
exit 0
