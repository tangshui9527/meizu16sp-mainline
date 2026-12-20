#!/usr/bin/env python3
"""Build a bring-up boot image for the Meizu 16s Pro (m1973).

    build.py --host mainline --stop N            mainline kernel under observation
    build.py --host stock --mode resume|handoff   stock kernel as the test host

Kernel area (the bootloader copies it to 0x80080000):
    UNCOMPRESSED_IMG + [image with the stage-0 hook patched in and the cave code]
                      + zero pad + LZ4 blob (compressed stock kernel) [+ mainline dtb]
                      + stock device trees
ramdisk: SHRP's (the stock recovery userland).

Flow: the entry hook saves the bootloader's hand-over, installs stage 2 in the
ramoops zone and records the entry state. The experiment then ends by unpacking
the stock kernel over the image and entering it with the bootloader's original
state, so the phone always ends up in the rooted recovery (SHRP), where the
record waits in /sys/fs/pstore/console-ramoops-0.

  --host stock --mode resume    record, then continue into the stock kernel untouched
  --host stock --mode handoff   record, unpack, hand over (tests the return path)
  --host mainline --stop 0      hand over right after the entry snapshot
  --host mainline --stop 1      run the kernel untouched until __primary_switched
  --host mainline --stop 2      as 1, plus a deliberate fault at __primary_switched
                                that is recorded and survived

Every build is executed instruction by instruction in an emulator (emu.py) and
the C part is simulated natively on this host (hosttest.c) before it is offered.
"""
import argparse
import hashlib
import json
import lz4.block
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LLVM = "/opt/homebrew/opt/llvm/bin"
BASE_IMG = "/tmp/rescue-variants/Image-toff7"
SHRP = "/tmp/m16sp-analysis/shrp/16Sp SHRP2.3.2一键刷入工具/recovery-TWRP-3.3.1-1106-MEIZU16S-CN-wzsx150.img"
MLDTB = "/tmp/rescue-variants/dtb7_sym_mem_mp.dtb"
PARTS = os.path.join(HERE, "parts")
OUT = os.path.join(HERE, "out")
PYEMU = os.path.join(HERE, "pyenv", "bin", "python")

PAGE = 4096
LOAD = 0x80080000			# where the bootloader puts the kernel area
STOCK_PA = LOAD

# the mainline kernel
BASE_LVA = 0x2b80000			# link address of _text
IMG_END_LVA = 0x5700000			# _end
CAVE_LVA = 0x3e39000			# zero padding at the end of .text
SITE = {"H0": 0x4d190f0, "H1": 0x4d196a0, "H3": 0x4d196b8, "H4": 0x4d291dc}
SITE_WORDS = {"H0": 0x9400401a, "H1": 0xf0004f01, "H3": 0x580000c8, "H4": 0xd503245f}
RET = {"H0": 0x4d190f4, "H1": 0x4d196a4, "H3": 0x4d196bc}
RECORD_MMU_LVA = 0x4d29158
EARLY_STACK_LVA = 0x56fc000
CAVE_SYMS = {"H0": 0x000, "H1": 0x200, "H3": 0x240, "H4": 0x280}

# the cave: fixed layout, see cave.S
CAVE_SIZE = 0x7000
CAVE_FAULT = 0x2a4
CAVE_RESUME = 0x2c0
CAVE_BLOB = 0x1000

# scratch inside the ramoops console zone of the stock device tree
REC_PA = 0x9f800000
TRY_PA = 0x9f87e000			# T2 warm-reset attempt counter
TRY_MAGIC = 0x32545259			# "YRT2"
REC_ZONE = 0x80000
REC_LIMIT = 0x3f000
REC_MAGIC = 0x5336314d			# "M16S"
RAMOOPS_SIG = 0x43474244		# PERSISTENT_RAM_SIG; console zone passes sig 0 (4.14 ram.c)
ST2_PA = 0x9f840000			# stage 2 copy
ST2_STACK_TOP = 0x9f87f000
BOOT_PA = 0x9f87f000			# stage 0's block with the bootloader's hand-over
BOOT_MAGIC = int.from_bytes(b"BOOT", "little")
B_OFF = {"B_MAGIC": 0x000, "B_X0": 0x008, "B_X1": 0x010, "B_X2": 0x018, "B_X3": 0x020,
	 "B_SCTLR": 0x028, "B_SP": 0x030, "B_SPSEL": 0x038, "B_DAIF": 0x040, "B_VBAR": 0x048,
	 "B_TTBR0": 0x050, "B_TTBR1": 0x058, "B_TCR": 0x060, "B_MAIR": 0x068, "B_CPACR": 0x070,
	 "B_SPOTHER": 0x078, "B_INSTALLED": 0x080, "B_SNAP": 0x088}	# stage 0's block, see st2.c
BLOB_MAGIC = b"M16SLZ4B" + b"LOB00001"
BLOB_HDR = 32
SWEEP_LO, SWEEP_HI = LOAD, 0x86000000	# entry: make RAM authoritative, drop cache lines
CLEAN_LO, CLEAN_HI = 0x80090000, 0x82c00000	# MMU on: push the kernel's dirty data out

CFLAGS = ["--target=aarch64-none-elf", "-O2", "-ffreestanding", "-nostdlib", "-fno-builtin",
	  "-fno-stack-protector", "-mgeneral-regs-only", "-mstrict-align", "-fno-pic", "-fno-common",
	  "-Wall", "-Wno-unused-parameter"]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        sys.exit("command failed: %s" % " ".join(cmd))
    return r.stdout


def wsum(b):
    b = b + b"\0" * (-len(b) % 8)
    return sum(struct.unpack_from("<%dQ" % (len(b) // 8), b)) & 0xffffffffffffffff


def align(n, a=PAGE):
    return (n + a - 1) & ~(a - 1)


def zeros(n):
    return b"\0" * n


def branch(site, target):
    """B instruction at runtime address `site` jumping to `target` (both physical)."""
    off = (target - site) >> 2
    assert -(1 << 25) <= off < (1 << 25), "branch out of range"
    return struct.pack("<I", 0x14000000 | (off & 0x3ffffff))


def extract_parts():
    """Stock kernel, ramdisk, header and device trees out of the SHRP image."""
    if os.path.exists(os.path.join(PARTS, "stock_kernel.bin")):
        return
    os.makedirs(PARTS, exist_ok=True)
    s = open(SHRP, "rb").read()
    ks, = struct.unpack_from("<I", s, 8)
    ksec = s[PAGE:PAGE + ks]
    x = ksec.find(b"ARM\x64") - 56
    inner, = struct.unpack_from("<I", ksec, 16)
    assert ksec[:16] == b"UNCOMPRESSED_IMG" and x == 20
    stock = ksec[x:x + inner]
    assert struct.unpack_from("<IIQQQ", stock, 0)[3] > inner  # image_size covers bss
    open(os.path.join(PARTS, "stock_kernel.bin"), "wb").write(stock)
    open(os.path.join(PARTS, "shrp_dtb_tail.bin"), "wb").write(ksec[x + inner:])
    rs, = struct.unpack_from("<I", s, 16)
    roff = PAGE + align(ks)
    open(os.path.join(PARTS, "shrp_ramdisk.bin"), "wb").write(s[roff:roff + rs])
    open(os.path.join(PARTS, "shrp_header.bin"), "wb").write(s[:PAGE])


def compress_stock(stock):
    """LZ4 block of the stock kernel, verified by decompressing it again."""
    p = os.path.join(PARTS, "stock_kernel.lz4")
    c = open(p, "rb").read() if os.path.exists(p) else None
    if c is None:
        c = lz4.block.compress(stock, mode="high_compression", compression=12, store_size=False)
        open(p, "wb").write(c)
    assert lz4.block.decompress(c, uncompressed_size=len(stock)) == stock
    return c


def write_c_consts(path, c):
    with open(path, "w") as f:
        for k, v in sorted(c.items()):
            if isinstance(v, str):
                f.write('#define %s "%s"\n' % (k, v))
            else:
                f.write("#define %s %#xULL\n" % (k, v))


def build_st2(odir, c):
    """Stage 2: post vectors + C code, linked at ST2_PA."""
    write_c_consts(os.path.join(odir, "consts.h"), c)
    with open(os.path.join(odir, "consts.inc"), "w") as f:
        f.write(".equ ST2_PA, %#x\n.equ ST2_STACK_TOP, %#x\n.equ STOCK_PA, %#x\n" % (ST2_PA, ST2_STACK_TOP, STOCK_PA))
        f.write(".equ BOOT_PA, %#x\n" % BOOT_PA)
        for k in ("B_VBAR", "B_TTBR0", "B_TTBR1", "B_TCR", "B_MAIR"):
            f.write(".equ %s, %#x\n" % (k, B_OFF[k]))
    objs = []
    for src in ("st2_entry.S", "st2.c", "lz4.c"):
        o = os.path.join(odir, src.replace(".S", ".o").replace(".c", ".o"))
        run([os.path.join(LLVM, "clang")] + CFLAGS + ["-I", odir, "-c", os.path.join(HERE, src), "-o", o])
        objs.append(o)
    elf = os.path.join(odir, "st2.elf")
    run([os.path.join(LLVM, "ld.lld"), "-T", os.path.join(HERE, "st2.ld"), "-o", elf] + objs)
    nm = run([os.path.join(LLVM, "llvm-nm"), elf])
    bss = [l for l in nm.splitlines() if l.split()[1] in "bB"]
    assert not bss, "stage 2 must not need zeroed BSS: %s" % bss
    binp = os.path.join(odir, "st2.bin")
    run([os.path.join(LLVM, "llvm-objcopy"), "-O", "binary", elf, binp])
    size = os.path.getsize(binp)
    assert size <= CAVE_SIZE - CAVE_BLOB, "stage 2 too large for the cave: %#x" % size
    hs = {l.split()[2]: int(l.split()[0], 16) for l in nm.splitlines()}
    assert hs["st2_handoff"] == ST2_PA + 0x800 and hs["st2_handoff"] - hs["st2_vectors"] == 0x800
    syms = {l.split()[2]: int(l.split()[0], 16) for l in nm.splitlines()}
    open(os.path.join(odir, "st2.dis"), "w").write(
        run([os.path.join(LLVM, "llvm-objdump"), "-d", "--no-show-raw-insn", elf]))
    return binp, syms, size


def build_cave(odir, c, cave_pa):
    """Stage 0 hooks, low level entry points, vectors and the stage 2 image."""
    inc = os.path.join(odir, "consts.inc")
    with open(inc, "w") as f:
        for k, v in sorted(c.items()):
            if k == "ST2_BIN":
                f.write('#define ST2_BIN "%s"\n' % v)
            elif isinstance(v, int):
                f.write(".equ %s, %#x\n" % (k, v))
    ld = os.path.join(odir, "cave.ld")
    open(ld, "w").write("""SECTIONS
{
	. = %#x;
	.text : { *(.text.cave) *(.text) *(.rodata*) *(.data*) }
	/DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame) *(.ARM.attributes) *(.gnu.property) *(.bss) }
}
""" % cave_pa)
    o = os.path.join(odir, "cave.o")
    run([os.path.join(LLVM, "clang")] + CFLAGS[:1] + ["-I", odir, "-c", os.path.join(HERE, "cave.S"), "-o", o])
    elf = os.path.join(odir, "cave.elf")
    run([os.path.join(LLVM, "ld.lld"), "-T", ld, "-o", elf, o])
    binp = os.path.join(odir, "cave.bin")
    run([os.path.join(LLVM, "llvm-objcopy"), "-O", "binary", elf, binp])
    cave = open(binp, "rb").read()
    assert len(cave) <= CAVE_SIZE, "cave code too large: %#x" % len(cave)
    open(os.path.join(odir, "cave.dis"), "w").write(
        run([os.path.join(LLVM, "llvm-objdump"), "-d", "--no-show-raw-insn", elf]))
    return cave


def build_probe(a, odir, stock, dtbtail, ramdisk, header):
    """T0: stock kernel plus a hundred instruction probe at its entry, nothing else."""
    word, = struct.unpack_from("<I", stock, 0)
    entry_ret = LOAD + (word & 0x3ffffff) * 4
    assert not any(stock[0x40:0x400]), "no padding behind the image header"
    cave_pa = LOAD + 0x40			# the padding right behind the ARM64 header: always loaded
    inc = os.path.join(odir, "consts.inc")
    open(inc, "w").write(".equ REC_PA, %#x\n.equ ENTRY_RET, %#x\n" % (REC_PA, entry_ret))
    o = os.path.join(odir, "probe.o")
    run([os.path.join(LLVM, "clang")] + CFLAGS[:1] + ["-I", odir, "-c", os.path.join(HERE, "probe.S"), "-o", o])
    ld = os.path.join(odir, "probe.ld")
    open(ld, "w").write("""SECTIONS
{
	. = %#x;
	.text : { *(.text.cave) *(.text) *(.rodata*) *(.data*) }
	/DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame) *(.ARM.attributes) *(.gnu.property) *(.bss) }
}
""" % cave_pa)
    elf = os.path.join(odir, "probe.elf")
    run([os.path.join(LLVM, "ld.lld"), "-T", ld, "-o", elf, o])
    binp = os.path.join(odir, "cave.bin")
    run([os.path.join(LLVM, "llvm-objcopy"), "-O", "binary", elf, binp])
    cave = open(binp, "rb").read()
    assert len(cave) < 0x3c0, "probe too large for the padding: %#x" % len(cave)
    open(os.path.join(odir, "cave.dis"), "w").write(
        run([os.path.join(LLVM, "llvm-objdump"), "-d", "--no-show-raw-insn", elf]))
    img = bytearray(stock)
    img[0:4] = branch(LOAD, cave_pa)
    img[0x40:0x40 + len(cave)] = cave
    body = bytes(img)
    ka = b"UNCOMPRESSED_IMG" + struct.pack("<I", len(body)) + body + dtbtail
    struct.pack_into("<I", header, 8, len(ka))
    struct.pack_into("<I", header, 16, len(ramdisk))
    boot = bytes(header) + ka + zeros(align(len(ka)) - len(ka)) + ramdisk
    assert len(boot) <= 0x6000000
    open(os.path.join(odir, "boot.img"), "wb").write(boot)
    open(os.path.join(odir, "kernel_area.bin"), "wb").write(ka)
    json.dump({}, open(os.path.join(odir, "expected.json"), "w"))
    json.dump({"host": "stock", "mode": "probe", "stop": 0, "resume": True, "entry_ret": entry_ret,
	       "cave_pa": cave_pa, "tail_pa": cave_pa + CAVE_SIZE, "st2_pa": ST2_PA, "st2_size": 0,
	       "fault_insn": 0}, open(os.path.join(odir, "build.json"), "w"), indent=1)
    if not os.path.exists(os.path.join(OUT, "misc_blank.img")):
        open(os.path.join(OUT, "misc_blank.img"), "wb").write(zeros(0x100000))
    print("\nbuilt %s" % odir)
    print("  boot.img      %d bytes (%.2f MiB of 96), sha256 %s" % (
	len(boot), len(boot) / 1048576, hashlib.sha256(boot).hexdigest()[:16]))
    print("  probe         %d bytes at %#x, stock entry %#x, record at %#x" % (len(cave), cave_pa, entry_ret, REC_PA))
    emu = run([PYEMU, os.path.join(HERE, "emu.py"), os.path.join(odir, "boot.img")], timeout=900)
    print("  emulation: " + emu.strip().replace("\n", "\n               "))


def build_probe2(a, odir, stock, dtbtail, ramdisk, header):
    """T2: fault tolerant probe in the first page's padding [0x40, 0x800)."""
    word, = struct.unpack_from("<I", stock, 0)
    entry_ret = LOAD + (word & 0x3ffffff) * 4
    assert not any(stock[0x40:0x800]), "padding is not all zero up to 0x800"
    cave_pa = LOAD				# linked at the page base: vector table is the page
    bid = (a.build_id or "T2").encode()[:7].ljust(8, b"\0")
    bid64 = int.from_bytes(bid, "little")
    inc = os.path.join(odir, "consts.inc")
    open(inc, "w").write(".equ REC_PA, %#x\n.equ ENTRY_RET, %#x\n.equ VEC_BASE, %#x\n"
                         ".equ ADDR_TABLE, %#x\n.equ TRY_PA, %#x\n.equ TRY_MAGIC, %#x\n"
                         ".equ BUILD_ID, %#x\n.equ STEPS, %d\n" % (REC_PA, entry_ret, LOAD, LOAD + 0x7a0, TRY_PA, TRY_MAGIC, bid64, a.steps))
    o = os.path.join(odir, "probe2.o")
    run([os.path.join(LLVM, "clang")] + CFLAGS[:1] + ["-I", odir, "-c", os.path.join(HERE, "probe2.S"), "-o", o])
    ld = os.path.join(odir, "probe2.ld")
    open(ld, "w").write("""SECTIONS
{
	. = %#x;
	.text : { *(.text.cave) *(.text) *(.rodata*) *(.data*) }
	/DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame) *(.ARM.attributes) *(.gnu.property) *(.bss) }
}
""" % cave_pa)
    elf = os.path.join(odir, "probe2.elf")
    run([os.path.join(LLVM, "ld.lld"), "-T", ld, "-o", elf, o])
    binp = os.path.join(odir, "cave.bin")
    run([os.path.join(LLVM, "llvm-objcopy"), "-O", "binary", elf, binp])
    cave = open(binp, "rb").read()
    assert len(cave) <= 0x800, "probe2 too large for the page padding: %#x" % len(cave)
    assert not any(cave[:0x40]), "probe2 must not write the ARM64 header"
    open(os.path.join(odir, "cave.dis"), "w").write(
        run([os.path.join(LLVM, "llvm-objdump"), "-d", "--no-show-raw-insn", elf]))
    img = bytearray(stock)
    img[0:4] = branch(LOAD, LOAD + 0x40)
    img[0x40:0x800] = cave[0x40:0x800].ljust(0x7c0, b"\0")
    body = bytes(img)
    ka = b"UNCOMPRESSED_IMG" + struct.pack("<I", len(body)) + body + dtbtail
    struct.pack_into("<I", header, 8, len(ka))
    struct.pack_into("<I", header, 16, len(ramdisk))
    boot = bytes(header) + ka + zeros(align(len(ka)) - len(ka)) + ramdisk
    assert len(boot) <= 0x6000000
    open(os.path.join(odir, "boot.img"), "wb").write(boot)
    open(os.path.join(odir, "kernel_area.bin"), "wb").write(ka)
    json.dump({}, open(os.path.join(odir, "expected.json"), "w"))
    json.dump({"host": "stock", "mode": "probe2", "steps": a.steps, "stop": 0, "resume": True, "entry_ret": entry_ret,
               "cave_pa": cave_pa, "tail_pa": cave_pa + CAVE_SIZE, "st2_pa": ST2_PA, "st2_size": 0,
               "fault_insn": 0}, open(os.path.join(odir, "build.json"), "w"), indent=1)
    if not os.path.exists(os.path.join(OUT, "misc_blank.img")):
        open(os.path.join(OUT, "misc_blank.img"), "wb").write(zeros(0x100000))
    print("\nbuilt %s" % odir)
    print("  boot.img      %d bytes (%.2f MiB of 96), sha256 %s" % (
        len(boot), len(boot) / 1048576, hashlib.sha256(boot).hexdigest()[:16]))
    print("  probe2        %d bytes at %#x, stock entry %#x, record at %#x, try counter %#x" % (
        len(cave), cave_pa + 0x40, entry_ret, REC_PA, TRY_PA))
    if a.no_test:
        return
    emu = run([PYEMU, os.path.join(HERE, "emu.py"), os.path.join(odir, "boot.img")], timeout=900)
    print("  emulation: " + emu.strip().replace("\n", "\n               "))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", choices=["mainline", "stock"], default="mainline")
    ap.add_argument("--stop", type=int, default=0, choices=[0, 1, 2])
    ap.add_argument("--mode", choices=["probe", "probe2", "resume", "handoff"], default="handoff", help="stock host only")
    ap.add_argument("--build-id", default="")
    ap.add_argument("--steps", type=int, default=0x7f, help="probe2 step group mask (bit0 iallu,1 tlbi,2 reads,3 dc,4 sweep,5 ramoops ops,6 daifclr)")
    ap.add_argument("--no-test", action="store_true", help="skip the host simulation and the emulation")
    ap.add_argument("--check-handoff", action="store_true", help="H3: resume build that first decodes the stock kernel over the image and verifies it")
    a = ap.parse_args()
    resume = a.host == "stock" and a.mode in ("resume", "probe", "probe2")
    probe = a.host == "stock" and a.mode == "probe"
    probe2 = a.host == "stock" and a.mode == "probe2"
    hcheck = 1 if a.check_handoff else 0
    stop = a.stop if a.host == "mainline" else 0
    tag = "stop%d" % a.stop if a.host == "mainline" else a.mode
    build_id = (a.build_id or "s%d" % stop).replace('"', "")[:15]
    odir = os.path.join(OUT, "%s_%s_%s" % (a.host, tag, build_id))
    os.makedirs(odir, exist_ok=True)

    extract_parts()
    stock = open(os.path.join(PARTS, "stock_kernel.bin"), "rb").read()
    if probe:
        return build_probe(a, odir, stock, dtbtail=open(os.path.join(PARTS, "shrp_dtb_tail.bin"), "rb").read(),
                           ramdisk=open(os.path.join(PARTS, "shrp_ramdisk.bin"), "rb").read(),
                           header=bytearray(open(os.path.join(PARTS, "shrp_header.bin"), "rb").read()))
    if probe2:
        return build_probe2(a, odir, stock, dtbtail=open(os.path.join(PARTS, "shrp_dtb_tail.bin"), "rb").read(),
                            ramdisk=open(os.path.join(PARTS, "shrp_ramdisk.bin"), "rb").read(),
                            header=bytearray(open(os.path.join(PARTS, "shrp_header.bin"), "rb").read()))
    ramdisk = open(os.path.join(PARTS, "shrp_ramdisk.bin"), "rb").read()
    header = bytearray(open(os.path.join(PARTS, "shrp_header.bin"), "rb").read())
    dtbtail = open(os.path.join(PARTS, "shrp_dtb_tail.bin"), "rb").read()
    lz4 = compress_stock(stock)
    blob = BLOB_MAGIC + struct.pack("<QQ", len(lz4), wsum(lz4)) + lz4

    # ---- the image the bootloader loads, before the cave goes in ----
    hooks = []
    if a.host == "mainline":
        base = open(BASE_IMG, "rb").read()
        for k, v in SITE_WORDS.items():
            got, = struct.unpack_from("<I", base, SITE[k] - BASE_LVA)
            assert got == v, "unexpected instruction at %s: %#x" % (k, got)
        img = bytearray(base)
        cave_pa = CAVE_LVA + LOAD - BASE_LVA
        tail_pa = LOAD + IMG_END_LVA - BASE_LVA
        hooks = ["H0"] if stop == 0 else ["H0", "H1", "H3", "H4"]
        for h in hooks:
            off = SITE[h] - BASE_LVA
            img[off:off + 4] = branch(SITE[h] + LOAD - BASE_LVA, cave_pa + CAVE_SYMS[h])
        entry_ret = None
        mldtb = open(MLDTB, "rb").read()
        assert mldtb[:4] == bytes.fromhex("d00dfeed")
    else:
        word, = struct.unpack_from("<I", stock, 0)
        assert word >> 26 == 0b000101 and stock[4:8] == zeros(4), "unexpected stock kernel header"
        c = align(len(stock), 0x2000)			# cave 2 KiB aligned (vectors)
        cave_pa, tail_pa = LOAD + c, LOAD + c + CAVE_SIZE
        img = bytearray(stock) + zeros(c - len(stock))
        entry_ret = LOAD + (word & 0x3ffffff) * 4	# where the stock entry branches to
        img[0:4] = branch(LOAD, cave_pa)
        mldtb = b""

    tail = blob + zeros(align(len(blob)) - len(blob)) + mldtb
    tail += zeros(align(len(tail)) - len(tail))
    body = bytes(img) + zeros(tail_pa - LOAD - len(img)) + tail
    ka = b"UNCOMPRESSED_IMG" + struct.pack("<I", len(body)) + body + dtbtail

    def ram_sum(start, end):
        return wsum(ka[20 + start - LOAD:20 + end - LOAD])

    st2_c = {
	"STOP": stop, "RESUME": int(resume), "BUILD_ID": build_id, "ST2_PA": ST2_PA, "REC_PA": REC_PA,
	"REC_LIMIT": REC_LIMIT, "REC_MAGIC": REC_MAGIC, "RAMOOPS_SIG": RAMOOPS_SIG, "BOOT_PA": BOOT_PA,
	"BOOT_MAGIC": BOOT_MAGIC, "TAIL_PA": tail_pa, "STOCK_PA": STOCK_PA, "STOCK_LEN": len(stock),
	"STOCK_SUM": wsum(stock[:len(stock) & ~7]), "MLDTB_PA": tail_pa + align(len(blob)),
	"CAVE_PA": cave_pa, "CAVE_SIZE": CAVE_SIZE, "TAIL_LEN": len(tail),
	"FAULT_INSN_PA": cave_pa + CAVE_FAULT, "BLOB_HDR": BLOB_HDR,
	"BLOB_MAGIC0": int.from_bytes(BLOB_MAGIC[:8], "little"),
	"BLOB_MAGIC1": int.from_bytes(BLOB_MAGIC[8:], "little"),
	"EXP_IMG_LOW": ram_sum(LOAD, cave_pa), "EXP_CAVE": ~0,	# the cave is not built yet: info only
	"EXP_IMG_HIGH": ram_sum(cave_pa + CAVE_SIZE, tail_pa), "EXP_TAIL": ram_sum(tail_pa, tail_pa + len(tail)),
	"CAVE_RESUME": cave_pa + CAVE_RESUME, "HANDOFF_CHECK": hcheck,
    }
    # the cave itself is summed as it is in the final image
    st2_bin, syms, st2_size = build_st2(odir, st2_c)

    cave_c = dict(st2_c)
    cave_c.update({
	"ST2_PRISTINE": syms["pristine"], "ST2_MAIN": syms["st2_main"], "ST2_STACK_TOP": ST2_STACK_TOP,
	"ST2_CHECK": syms.get("st2_check", 0),
	"ST2_BIN": os.path.abspath(st2_bin), "ENTRY_RET": entry_ret or 0,
	"RECORD_MMU": RECORD_MMU_LVA + LOAD - BASE_LVA, "PSW_PA": SITE["H4"] + LOAD - BASE_LVA,
	"EARLY_STACK_PA": EARLY_STACK_LVA + LOAD - BASE_LVA,
	"SWEEP_LO": SWEEP_LO, "SWEEP_HI": tail_pa + len(tail), "CLEAN_LO": CLEAN_LO, "CLEAN_HI": CLEAN_HI,
	"REC_END": REC_PA + REC_ZONE, "CAVE_VBAR": cave_pa + 0x800,
    })
    cave_c.update(B_OFF)
    for k, v in RET.items():
        cave_c[k + "_RET"] = v + LOAD - BASE_LVA
    cave = build_cave(odir, cave_c, cave_pa)
    st2 = open(st2_bin, "rb").read()
    assert cave[CAVE_BLOB:CAVE_BLOB + len(st2)] == st2, "stage 2 blob not at cave+%#x" % CAVE_BLOB
    csyms = {l.split()[2]: int(l.split()[0], 16) - cave_pa for l in run(
	[os.path.join(LLVM, "llvm-nm"), os.path.join(odir, "cave.elf")]).splitlines()}
    for name, end in (("stage0_end", 0x200), ("h4_fault_end", CAVE_RESUME), ("st2_resume_end", 0x468),
		      ("fallback_end", 0x554), ("cave_vectors", 0x800)):
        assert not any(cave[csyms[name]:end]), "%s overflows its slot (%#x..%#x)" % (name, csyms[name], end)
    assert csyms["st2_blob"] == CAVE_BLOB

    # ---- final kernel area ----
    if a.host == "mainline":
        cave_off = CAVE_LVA - BASE_LVA
        assert not any(img[cave_off:cave_off + CAVE_SIZE]), "cave is not free"
        img[cave_off:cave_off + len(cave)] = cave
    else:
        img[c:c + len(cave)] = cave
    body = bytes(img) + zeros(tail_pa - LOAD - len(img)) + tail
    ka = b"UNCOMPRESSED_IMG" + struct.pack("<I", len(body)) + body + dtbtail
    assert ram_sum(LOAD, cave_pa) == st2_c["EXP_IMG_LOW"]
    assert ram_sum(cave_pa + CAVE_SIZE, tail_pa) == st2_c["EXP_IMG_HIGH"]

    kernel = ka
    assert len(header) == PAGE and struct.unpack_from("<I", header, 36)[0] == PAGE
    struct.pack_into("<I", header, 8, len(kernel))
    struct.pack_into("<I", header, 16, len(ramdisk))
    boot = bytes(header) + kernel + zeros(align(len(kernel)) - len(kernel)) + ramdisk
    assert len(boot) <= 0x6000000, "image too large for the boot partition: %d" % len(boot)
    open(os.path.join(odir, "boot.img"), "wb").write(boot)
    open(os.path.join(odir, "kernel_area.bin"), "wb").write(ka)

    expected = {"%#x" % LOAD: "%#x" % st2_c["EXP_IMG_LOW"], "%#x" % cave_pa: "%#x" % ram_sum(cave_pa, cave_pa + CAVE_SIZE),
		"%#x" % (cave_pa + CAVE_SIZE): "%#x" % st2_c["EXP_IMG_HIGH"], "%#x" % tail_pa: "%#x" % st2_c["EXP_TAIL"]}
    json.dump(expected, open(os.path.join(odir, "expected.json"), "w"), indent=1)
    json.dump({"host": a.host, "mode": a.mode, "stop": stop, "resume": resume, "entry_ret": entry_ret,
	       "cave_pa": cave_pa, "tail_pa": tail_pa, "st2_pa": ST2_PA, "st2_size": st2_size,
	       "h0_ret": RET["H0"] + LOAD - BASE_LVA, "h1_ret": RET["H1"] + LOAD - BASE_LVA,
	       "psw_pa": SITE["H4"] + LOAD - BASE_LVA,
	       "fault_insn": cave_pa + CAVE_FAULT, "cave_size_used": len(cave)},
	      open(os.path.join(odir, "build.json"), "w"), indent=1)
    if not os.path.exists(os.path.join(OUT, "misc_blank.img")):
        open(os.path.join(OUT, "misc_blank.img"), "wb").write(zeros(0x100000))

    print("\nbuilt %s" % odir)
    print("  boot.img      %d bytes (%.2f MiB of 96), sha256 %s" % (
	len(boot), len(boot) / 1048576, hashlib.sha256(boot).hexdigest()[:16]))
    print("  kernel area   %d bytes: image %d, cave %#x at %#x, tail %d (lz4 %d -> %d), dtb tail %d" % (
	len(ka), len(img), len(cave), cave_pa, len(tail), len(lz4), len(stock), len(dtbtail)))
    print("  stage 2       %d bytes at %#x, entry hook %s, stop %d, resume %s" % (
	st2_size, ST2_PA, "+".join(hooks) or "stock code0", stop, resume))
    if a.no_test:
        return

    # ---- native simulation of the C part ----
    run(["clang", "-O1", "-g", "-DHOSTTEST", "-mstrict-align", "-fsanitize=alignment", "-fno-omit-frame-pointer",
	 "-I", odir, os.path.join(HERE, "st2.c"), os.path.join(HERE, "lz4.c"), os.path.join(HERE, "hosttest.c"),
	 "-o", os.path.join(odir, "hosttest")])
    rec = os.path.join(odir, "host_record.bin")
    sim = run([os.path.join(odir, "hosttest"), os.path.join(odir, "kernel_area.bin"), st2_bin, rec,
	       os.path.join(odir, "host_ram.bin"), "%#x" % (cave_pa + (CAVE_FAULT if stop == 2 else CAVE_SYMS["H4"]))])
    ram = open(os.path.join(odir, "host_ram.bin"), "rb").read()
    os.remove(os.path.join(odir, "host_ram.bin"))
    assert ram == (ka[20:20 + len(stock)] if resume else stock), "host simulation: stock kernel not restored correctly"
    sys.path.insert(0, HERE)
    import decode_rec
    problems = decode_rec.decode(open(rec, "rb").read(), expected, None, open(os.devnull, "w"))
    os.remove(rec)
    print("  host simulation: " + sim.strip().replace("\n", "; "))
    assert not problems, problems

    # ---- instruction level emulation of the real machine code ----
    emu = run([PYEMU, os.path.join(HERE, "emu.py"), os.path.join(odir, "boot.img")], timeout=900)
    print("  emulation: " + emu.strip().replace("\n", "\n               "))


if __name__ == "__main__":
    main()
