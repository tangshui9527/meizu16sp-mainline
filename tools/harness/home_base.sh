#!/bin/bash
# Home base of phone hui: SHRP on the boot partition, booting into recovery.
#
#   bash home_base.sh verify    phone is up in SHRP and boot == home base image
#   bash home_base.sh restore   flash boot + misc from fastboot, reboot, verify
#
# Every experiment image replaces the boot partition, so this is the way back.
# Only ever talks to the serial in M16SP_SERIAL (default: the original test device).
S=${M16SP_SERIAL:-973QAEVP9D3HQ}
ADB=${ADB:-/opt/homebrew/bin/adb}
FB=${FASTBOOT:-/opt/homebrew/bin/fastboot}
BOOT=${BOOT:-/tmp/m16sp-analysis/partdump/hui-boot-full.img}
MISC=${MISC:-/tmp/misc_bootrecovery.img}
WANT=d94766836b2714f498ac01099b7f08a54c13744934bd1e6899fb8e628f76bf2b

up() { $ADB devices | grep -q "^$S" && $ADB -s $S shell id >/dev/null 2>&1; }
fbup() { $FB devices | grep -q "^$S"; }

verify() {
	for i in $(seq 1 30); do up && break; sleep 2; done
	up || { echo "phone is not in SHRP (no adb)"; return 2; }
	local got
	got=$($ADB -s $S shell sha256sum /dev/block/by-name/boot 2>&1 | cut -c1-64)
	echo "boot partition sha256 : $got"
	echo "home base image sha256: $WANT"
	if [ "$got" = "$WANT" ]; then echo "BOOT MATCH"; else echo "BOOT MISMATCH (not on the home base)"; fi
	echo "state: $($ADB -s $S shell 'uname -r; id -u; getprop ro.twrp.version; getprop ro.boot.mode' 2>&1 | tr '\n' ' ')"
	echo "pstore: $($ADB -s $S shell ls /sys/fs/pstore 2>&1 | tr '\n' ' ')"
	[ "$got" = "$WANT" ]
}

restore() {
	local have
	have=$(shasum -a 256 "$BOOT" | cut -d' ' -f1)
	[ "$have" = "$WANT" ] || { echo "ABORT: $BOOT has sha256 $have"; return 3; }
	[ -f "$MISC" ] || { echo "ABORT: $MISC missing"; return 3; }
	up || { echo "phone is neither in SHRP nor flashing is possible without it; go to fastboot by hand"; return 4; }
	echo "before: $($ADB -s $S shell sha256sum /dev/block/by-name/boot 2>&1 | cut -c1-16)"
	$ADB -s $S reboot bootloader
	for i in $(seq 1 60); do fbup && break; sleep 1; done
	fbup || { echo "ABORT: no fastboot"; return 4; }
	echo "fastboot: $($FB -s $S getvar product 2>&1 | head -1)"
	$FB -s $S flash boot "$BOOT" 2>&1 | grep -E "OKAY|FAIL|error" | tr '\n' ' '; echo
	$FB -s $S flash misc "$MISC" 2>&1 | grep -E "OKAY|FAIL|error" | tr '\n' ' '; echo
	$FB -s $S reboot >/dev/null 2>&1
	verify
}

case "${1:-verify}" in
	verify) verify ;;
	restore) restore ;;
	*) echo "usage: bash home_base.sh [verify|restore]"; exit 2 ;;
esac
