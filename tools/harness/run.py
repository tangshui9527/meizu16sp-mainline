#!/usr/bin/env python3
"""Flash a harness image onto the phone and collect its record.

    run.py --image PATH [--expected expected.json] [--timeout 180] [--no-flash]

Steps (always with the explicit serial, never touching another device):
 1. phone to fastboot (adb reboot bootloader when adb is up)
 2. fastboot flash boot <image> + misc = blank (normal boot) + reboot
 3. wait for adb: the phone must come back in SHRP by itself (stock kernel
    handed over by the harness), then check the boot partition read-back
 4. pull /sys/fs/pstore/console-ramoops-0 and decode it
"""
import argparse
import hashlib
import os
import struct
import subprocess
import sys
import time

# set M16SP_SERIAL to your phone's fastboot serial (the old default 973QAEVP9D3HQ was the original test device)
SERIAL = os.environ.get("M16SP_SERIAL", "973QAEVP9D3HQ")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
ADB = "/opt/homebrew/bin/adb"
FASTBOOT = "/opt/homebrew/bin/fastboot"


def sh(cmd, timeout=120, check=True, binary=False):
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError("%s failed:\n%s%s" % (" ".join(cmd), r.stdout.decode(errors="replace"),
                                                  r.stderr.decode(errors="replace")))
    return r.stdout if binary else r.stdout.decode(errors="replace")


def adb(*a, **kw):
    return sh([ADB, "-s", SERIAL] + list(a), **kw)


def fastboot(*a, **kw):
    return sh([FASTBOOT, "-s", SERIAL] + list(a), **kw)


def in_fastboot():
    return SERIAL in sh([FASTBOOT, "devices"], check=False)


def in_adb():
    return any(l.split()[:1] == [SERIAL] and len(l.split()) == 2
               for l in sh([ADB, "devices"], check=False).splitlines()[1:])


def to_fastboot():
    if in_fastboot():
        return
    if in_adb():
        print("adb device up: rebooting to bootloader")
        adb("reboot", "bootloader", check=False)
    else:
        print("neither adb nor fastboot sees the phone, waiting...")
    t0 = time.time()
    while time.time() - t0 < 60:
        if in_fastboot():
            break
        time.sleep(1)
    else:
        sys.exit("phone did not enter fastboot")
    lines = [l.strip() for l in fastboot("getvar", "product", check=False).splitlines() if l.strip()]
    print("fastboot: " + (lines[0] if lines else "?"))


def wait_adb(timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if in_adb():
            time.sleep(1.5)
            return time.time() - t0
        time.sleep(1)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image")
    ap.add_argument("--expected")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--no-flash", action="store_true", help="only collect the record")
    ap.add_argument("--name", default=None, help="directory for the pulled record")
    a = ap.parse_args()
    name = a.name or (os.path.basename(os.path.dirname(os.path.abspath(a.image or "."))) )
    rdir = os.path.join(OUT, "runs", "%s_%s" % (name, time.strftime("%H%M%S")))
    os.makedirs(rdir, exist_ok=True)

    if not a.no_flash:
        img = os.path.abspath(a.image)
        local = hashlib.sha256(open(img, "rb").read()).hexdigest()
        print("image %s sha256 %s (%d bytes)" % (img, local[:16], os.path.getsize(img)))
        to_fastboot()
        # erase once so no stale AVB footer of a previous (larger) image is left at the partition end
        out = fastboot("erase", "boot", timeout=120, check=False)
        print("  erase: " + " | ".join(l for l in out.splitlines() if "OKAY" in l or "FAIL" in l))
        out = fastboot("flash", "boot", img, timeout=300)
        print("  " + " | ".join(l for l in out.splitlines() if "OKAY" in l or "FAIL" in l))
        fastboot("flash", "misc", os.path.join(OUT, "misc_blank.img"))
        fastboot("reboot")
        t0 = time.time()
        dt = wait_adb(a.timeout)
        if dt is None:
            print("\n!! no adb within %d s: the phone did not come back to SHRP." % a.timeout)
            print("   recovery: hold Power + Volume-down until the fastboot screen appears, then")
            print("   rerun with --no-flash, or reflash SHRP to boot/recovery.")
            sys.exit(2)
        print("adb back after %.0f s" % dt)
        time.sleep(2)
        info = adb("shell", "uname -r; id -u; getprop ro.twrp.version 2>/dev/null; getprop ro.boot.mode", check=False)
        print("  " + " | ".join(info.split("\n")[:4]))
        # the partition is 96 MiB; everything behind the image must be zero after the erase
        padded = hashlib.sha256(open(img, "rb").read() + b"\0" * (0x6000000 - os.path.getsize(img))).hexdigest()
        remote = adb("shell", "sha256sum /dev/block/by-name/boot", timeout=300).split()[0]
        print("  boot partition read-back %s: %s" % (remote[:16], "MATCH" if remote == padded else "MISMATCH (padded %s)" % padded[:16]))

    print(adb("shell", "ls -l /sys/fs/pstore", check=False))
    rec = os.path.join(rdir, "record.bin")
    open(rec, "wb").write(adb("exec-out", "cat", "/sys/fs/pstore/console-ramoops-0", binary=True, check=False))
    print("record pulled to %s (%d bytes)" % (rec, os.path.getsize(rec)))
    sys.path.insert(0, HERE)
    import decode_rec
    expected = None
    if a.expected:
        import json
        expected = json.load(open(a.expected))
    elif a.image:
        import json
        p = os.path.join(os.path.dirname(os.path.abspath(a.image)), "expected.json")
        expected = json.load(open(p)) if os.path.exists(p) else None
    # pstore exports the console zone's data area only (the 12 byte buffer header stays in RAM)
    raw = open(rec, "rb").read()
    if len(raw) >= 0x14 and raw[:4] != struct.pack("<I", decode_rec.RAMOOPS_SIG):
        raw = struct.pack("<III", decode_rec.RAMOOPS_SIG, 0, len(raw)) + raw
    problems = decode_rec.decode(raw, expected, rdir)
    print("\n%d problem(s)%s" % (len(problems), ": " + "; ".join(problems) if problems else ""))


if __name__ == "__main__":
    main()
