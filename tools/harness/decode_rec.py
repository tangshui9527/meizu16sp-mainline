#!/usr/bin/env python3
"""Decode the harness record found in /sys/fs/pstore/console-ramoops-0.

    decode_rec.py RECORD [--expected expected.json] [--dump DIR]

Prints a readable report; with --expected, memory checksums taken on the phone
are compared with the ones build.py computed from the image.
"""
import argparse
import json
import os
import struct
import sys

RAMOOPS_SIG = 0x43474244
TAGS = {1: "STATE", 2: "MEM", 3: "FAULT", 4: "LOG", 5: "SUM", 6: "HANDOFF", 7: "FOUND", 8: "REGS"}
DELTA = 0x7d500000  # runtime address -> link address of the mainline kernel


def wsum(b):
    b = b + b"\0" * (-len(b) % 8)
    return sum(struct.unpack_from("<%dQ" % (len(b) // 8), b)) & 0xffffffffffffffff


def decode(data, expected=None, dump=None, out=sys.stdout):
    problems = []
    if len(data) < 0x108:
        return ["record too short (%d bytes)" % len(data)]
    sig, start, size = struct.unpack_from("<III", data, 0)
    if sig != RAMOOPS_SIG:
        return ["bad ramoops signature %#x (expected %#x)" % (sig, RAMOOPS_SIG)]
    if size > len(data):
        problems.append("record truncated: header says %d bytes, got %d" % (size, len(data)))
        size = len(data)
    magic, = struct.unpack_from("<I", data, 0xc)
    stop, = struct.unpack_from("<I", data, 0x20)
    build = data[0x24:0x34].split(b"\0")[0].decode(errors="replace")
    print("record: %d bytes, magic %#x, stop point %d, build %r" % (size, magic, stop, build), file=out)
    if magic != 0x5336314d:
        problems.append("bad harness magic %#x" % magic)
    off = 0x100
    nmem = 0
    while off + 8 <= size:
        tag, ln = struct.unpack_from("<II", data, off)
        if tag == 0:
            break
        if tag == 0xff:
            print("!! record overflow, remaining entries lost", file=out)
            problems.append("record overflow")
            break
        payload = data[off + 8:off + 8 + ln]
        name = TAGS.get(tag, "?%d" % tag)
        if tag == 1:
            st = struct.unpack_from("<%dQ" % (len(payload) // 8), payload)
            keys = ["x0", "x1", "x2", "x3", "sctlr", "sp", "spsel", "daif", "vbar", "ttbr0", "ttbr1",
                    "tcr", "mair", "cpacr", "sp_el0", "sp_el1", "mpidr", "midr", "ctr", "cntfrq",
                    "mmfr0", "pfr0", "dczid", "ccsidr", "clidr", "currentel", "x19", "x20", "x21", "pad"]
            if build.startswith("T0"):
                keys[26:] = ["load loop ticks", "mmfr1", "pfr1", "empty loop ticks"]
            print("STATE (bootloader hand-over):", file=out)
            for k, v in zip(keys, st):
                extra = ""
                if k == "sctlr":
                    extra = "  M=%d C=%d I=%d A=%d SA=%d" % (v & 1, (v >> 2) & 1, (v >> 12) & 1,
                                                             (v >> 1) & 1, (v >> 3) & 1)
                if k == "ctr":
                    extra = "  Iline=%d Dline=%d" % (4 << ((v >> 0) & 15), 4 << ((v >> 16) & 15))
                if k == "x0":
                    extra = "  (stock device tree)"
                if k == "vbar":
                    extra = "  lva=%#x" % (v - DELTA) if 0x80080000 <= v < 0x82c00000 else ""
                if k == "ctr":
                    extra = "  Iline=%d Dline=%d" % (4 << ((v >> 0) & 15), 4 << ((v >> 16) & 15))
                print("   %-9s %#018x%s" % (k, v, extra), file=out)
        elif tag == 2:
            addr, ln2 = struct.unpack_from("<QQ", payload, 0)
            blob = payload[16:16 + ln2]
            nz = sum(1 for i in range(0, len(blob), 8) if blob[i:i + 8].strip(b"\0"))
            words = len(blob) // 8
            print("MEM  %#x len %#x: %d of %d words non-zero, sum %#x" % (addr, ln2, nz, words, wsum(blob)), file=out)
            if addr == 0x82340000 and nz == 0:
                print("     -> early page table area / pte pool is all zero", file=out)
            if dump:
                nmem += 1
                open(os.path.join(dump, "mem_%08x.bin" % addr), "wb").write(blob)
        elif tag == 3:
            names = ["esr", "far", "elr", "spsr", "vec", "sctlr_orig", "sctlr_now", "vbar",
                     "ttbr0", "ttbr1", "tcr", "mair", "sp", "spsel"]
            v = struct.unpack_from("<14Q", payload, 0)
            x = struct.unpack_from("<31Q", payload, 112)
            code = payload[360:408]
            marker = struct.unpack_from("<Q", payload, 408)[0] if len(payload) >= 416 else 0
            d = dict(zip(names, v))
            ec = (d["esr"] >> 26) & 0x3f
            print("FAULT esr=%#x (EC=%#x IL=%d ISS=%#x) far=%#x elr=%#x spsr=%#x vec=+%#x" % (
                d["esr"], ec, (d["esr"] >> 25) & 1, d["esr"] & 0x1ffffff, d["far"], d["elr"], d["spsr"],
                d["vec"] - d["vbar"]), file=out)
            if d["vbar"]:
                print("      vector entry %d (%s)" % ((d["vec"] - d["vbar"]) // 128,
                      ["sync", "irq", "fiq", "serror"][(d["vec"] - d["vbar"]) // 128 % 4]), file=out)
            if 0x80080000 <= d["elr"] < 0x82c00000:
                print("      elr -> kernel link address %#x" % (d["elr"] - DELTA), file=out)
            cave = marker & ~0x7fff
            if marker:
                print("      last check point hook: cave+%#x" % (marker - cave), file=out)
            print("      sctlr before=%#x now=%#x ttbr0=%#x ttbr1=%#x tcr=%#x sp=%#x spsel=%d" % (
                d["sctlr_orig"], d["sctlr_now"], d["ttbr0"], d["ttbr1"], d["tcr"], d["sp"], d["spsel"]), file=out)
            for i in range(0, 31, 4):
                print("      " + "  ".join("x%-2d=%#x" % (j, x[j]) for j in range(i, min(i + 4, 31))), file=out)
            print("      code at elr-16: " + code.hex(), file=out)
        elif tag == 4:
            print("LOG  " + payload.split(b"\0")[0].decode(errors="replace"), file=out)
        elif tag == 5:
            start_, end_, got, want = struct.unpack_from("<QQQQ", payload, 0)
            ok, nz = struct.unpack_from("<II", payload, 32)
            line = "SUM  [%#x..%#x) got %#x nz=%d" % (start_, end_, got, nz)
            if start_ == end_:
                line += "  (empty)"
            elif expected is not None:
                key = "%#x" % start_
                if key in expected:
                    exp = int(expected[key], 16)
                    line += "  expected %#x -> %s" % (exp, "ok" if exp == got else "MISMATCH")
                    if exp != got:
                        problems.append("checksum mismatch for [%#x..%#x)" % (start_, end_))
                else:
                    line += "  (no expectation)"
            else:
                line += "  on-device flag %d want %#x" % (ok, want)
                if ok == 0:
                    problems.append("checksum mismatch for [%#x..%#x)" % (start_, end_))
            print(line, file=out)
        elif tag == 6:
            names = ["dtb", "sctlr", "spsel", "sp0", "sp1", "cpacr", "out", "sum", "ok", "t_lz4", "t_sum", "cntfrq",
                     "blob", "search"]
            h = dict(zip(names, struct.unpack_from("<14Q", payload, 0)))
            print("HANDOFF dtb=%#x sctlr=%#x spsel=%d sp0=%#x sp1=%#x cpacr=%#x" % (
                h["dtb"], h["sctlr"], h["spsel"], h["sp0"], h["sp1"], h["cpacr"]), file=out)
            print("       blob at %#x, unpacked %d bytes, sum %#x, verified=%d, took %.3f s (search) %.3f s (unpack) %.3f s (sum)" % (
                h["blob"], h["out"], h["sum"], h["ok"], h["search"] / h["cntfrq"], h["t_lz4"] / h["cntfrq"],
                h["t_sum"] / h["cntfrq"]), file=out)
            if not h["ok"]:
                problems.append("stock kernel not verified after unpacking")
        elif tag == 8:
            names = ["mpidr", "midr", "ctr", "cntfrq", "id_aa64mmfr0", "id_aa64pfr0", "dczid", "ccsidr_l1", "clidr", "currentel"]
            for k, v in zip(names, struct.unpack_from("<10Q", payload, 0)):
                print("REGS  %-13s %#018x" % (k, v), file=out)
        elif tag == 7:
            addr, kind, sz = struct.unpack_from("<QII", payload, 0)
            print("FOUND %-12s at %#x size %d" % (["?", "device tree", "ramdisk", "boot image", "kernel area"][kind], addr, sz), file=out)
        else:
            print("%s len %d: %s" % (name, ln, payload[:64].hex()), file=out)
        off += 8 + ((ln + 7) & ~7)
    if build.startswith("T2") and size > 0x200:
        print("EVENTS (step | kind, a, b, c):", file=out)
        off = 0x200
        while off + 32 <= size and off + 32 <= len(data):
            w0, w1, w2, w3 = struct.unpack_from("<QQQQ", data, off)
            step, kind = w0 & 0xffffffff, w0 >> 32
            if w0 == 0:
                break
            if kind == 0:
                print("   step %#-5x begins" % step, file=out)
            elif kind == 1:
                print("   step %#-5x done  value=%#x ticks=%d (%.3f ms)" % (
                    step, w1, w2, w2 / 1.92e7 * 1e3), file=out)
            elif kind == 2:
                ec = (w1 >> 26) & 0x3f
                print("   step %#-5x FAULT esr=%#x (EC=%#x IL=%d) far=%#x elr=%#x" % (
                    step, w1, ec, (w1 >> 25) & 1, w2, w3), file=out)
            else:
                print("   step %#-5x kind %d: %#x %#x %#x" % (step, kind, w1, w2, w3), file=out)
            off += 32
        print("   (%d bytes of events)" % (off - 0x200), file=out)
    if dump:
        print("%d memory snapshots written to %s" % (nmem, dump), file=out)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--expected")
    ap.add_argument("--dump")
    a = ap.parse_args()
    data = open(a.record, "rb").read()
    expected = json.load(open(a.expected)) if a.expected else None
    if a.dump:
        os.makedirs(a.dump, exist_ok=True)
    problems = decode(data, expected, a.dump)
    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print("  - " + p)
        return 1
    print("\nno problems found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
