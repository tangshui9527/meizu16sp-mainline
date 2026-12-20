#!/tmp/m16sp-build/pyenv/bin/python
"""Instruction level simulation of a harness boot image (Unicorn, AArch64).

    emu.py BOOT_IMG [--dump FILE]

Loads the kernel area of the image the way the bootloader does (at 0x80080000,
MMU off, EL1h, x0 = device tree) and executes the real machine code of the
harness: stage 0, stage 2, unpacking and the hand-over. Then checks what the
stock kernel gets, or (resume mode) that the stock kernel entry sees exactly the
state the bootloader handed over, and decodes the record from the ramoops zone.
Exits non-zero on the first discrepancy.
"""
import argparse
import json
import os
import struct
import sys

import unicorn
from unicorn import (UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INSN, UC_HOOK_MEM_UNMAPPED,
                      UC_MODE_ARM, Uc, UcError)
from unicorn import arm64_const as A

HERE = os.path.dirname(os.path.abspath(__file__))
LOAD = 0x80080000
DTB_PA = 0x8545d000
REC_PA = 0x9f800000
PAGE = 4096

X = [getattr(A, "UC_ARM64_REG_X%d" % i) for i in range(31)]


def read_parts():
    s = open(os.path.join(HERE, "parts", "stock_kernel.bin"), "rb").read()
    t = open(os.path.join(HERE, "parts", "shrp_dtb_tail.bin"), "rb").read()
    return s, t


class Emu:
    def __init__(self, kernel_area, stock, dtbtail, info):
        self.info = info
        self.stock = stock
        uc = self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.mem_map(0x80000000, 0x10000000)			# 256 MiB of "RAM"
        uc.mem_map(0x9b000000, 0x4000000)			# T2 reads the reserved regions (0x9c..0x9f)
        uc.mem_map(0x9f000000, 0x1000000)			# ramoops zone, stack, bootloader vectors
        self.kernel_area = kernel_area
        uc.mem_write(LOAD, kernel_area[20:])			# bootloader drops the 20 byte wrapper
        totalsize, = struct.unpack_from(">I", dtbtail, 0)
        uc.mem_write(DTB_PA, dtbtail[:totalsize])
        self.log = []
        self.hits = 0
        if info.get("stop", 0) >= 1:
            self.install_mmu_on_stub()
        target = info["entry_ret"] if info["resume"] else LOAD
        uc.hook_add(UC_HOOK_CODE, self.hook_code, begin=target, end=target + 3)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self.hook_unmapped)
        for insn in ("UC_ARM64_INS_SMC", "UC_ARM64_INS_HVC"):
            if hasattr(A, insn):
                uc.hook_add(UC_HOOK_INSN, self.hook_smc, arg1=getattr(A, insn))

    def install_mmu_on_stub(self):
        """The emulator's CPU is far newer than the phone's, so running the kernel's
        own early code here proves nothing. Instead: turn the MMU on with a trivial
        identity map for the image area and walk straight into the __primary_switched
        hook, which is exactly the state stop points 1 and 2 run in."""
        uc, info, cave = self.uc, self.info, self.info["cave_pa"]
        l0, l1, l2 = 0x82300000, 0x82301000, 0x82302000
        uc.mem_write(l0, struct.pack("<8Q", l1 | 3, 0, 0, 0, 0, 0, 0, 0))
        uc.mem_write(l1, struct.pack("<512Q", *([0] * 2 + [l2 | 3] + [0] * 509)))
        uc.mem_write(l2, struct.pack("<512Q", *([0x80000000 + i * 0x200000 | 0x705 for i in range(32)] + [0] * 480)))
        off = 0x740
        stub = [0xd2a04600 | 0,		# movz x0, #0x8230, lsl 16
                0xd5182000,			# msr ttbr0_el1, x0
                0xd5182021,			# msr ttbr1_el1, xzr
                0xd29fe001,			# movz x1, #0xff00: attribute 1 = normal write-back
                0,				# msr mair_el1, x1 (encoded below)
                0xd5033fdf,			# isb
                0xd286a201,			# movz x1, #0x3510 : TCR T0SZ=16, 4K granule, WB walk
                0xf2901001,			# movk x1, #0x8080, lsl 16
                0xd5182001,			# msr tcr_el1, x1   (without it Unicorn faults on the first fetch)
                0xd2800080 | (0x1005 << 5),	# movz x0, #0x1005
                0xd5181000,			# msr sctlr_el1, x0
                0xd5033fdf,			# isb
                0x14000000 | (((0x280 - (off + 44)) >> 2) & 0x3ffffff)]	# b h4
        stub[4] = 0xd518a301			# msr mair_el1, x1
        stub[0] = 0xd2800000 | (1 << 21) | (0x8230 << 5) | 0			# movz x0, #0x8230, lsl 16
        uc.mem_write(cave + off, struct.pack("<%dI" % len(stub), *stub))
        self.stub = cave + off

        def redirect(uc, addr, size, ud):
            uc.reg_write(A.UC_ARM64_REG_PC, self.stub)
        uc.hook_add(UC_HOOK_CODE, redirect, begin=info["h0_ret"], end=info["h0_ret"] + 3)

    def start(self):
        uc = self.uc
        # a bootloader hand-over: nothing but x0 is defined, make the rest distinctive
        self.init = {i: 0x1000 * i + 0xabc for i in range(31)}
        self.init[0] = DTB_PA
        for i in range(31):
            uc.reg_write(X[i], self.init[i])
        self.sp1, self.sp0 = 0x9f7ff000, 0x9f6ff000
        self.vbar = 0x9f7f0000
        uc.reg_write(A.UC_ARM64_REG_SP, self.sp1)		# SP_EL1 in use
        uc.reg_write(A.UC_ARM64_REG_SP_EL0, self.sp0)
        uc.reg_write(A.UC_ARM64_REG_PSTATE, 0x3c5)		# EL1h, DAIF masked, SPSEL 1
        uc.reg_write(A.UC_ARM64_REG_VBAR_EL1, self.vbar)
        uc.emu_start(LOAD, 0, count=3_000_000_000)
        return self.check()

    def hook_code(self, uc, addr, size, ud):
        self.hits += 1
        if self.hits >= (1 if self.info["resume"] else 2):
            uc.emu_stop()

    def hook_unmapped(self, uc, access, address, size, value, ud):
        self.log.append("UNMAPPED access=%d address=%#x size=%d pc=%#x esr=%#x" % (
            access, address, size, uc.reg_read(A.UC_ARM64_REG_PC), uc.reg_read(A.UC_ARM64_REG_ESR_EL1)))
        return False

    def hook_smc(self, uc, user_data):
        self.log.append("SMC/HVC func=%#x pc=%#x" % (uc.reg_read(X[0]), uc.reg_read(A.UC_ARM64_REG_PC)))
        uc.emu_stop()
        return False

    def check(self):
        uc, problems, r = self.uc, [], {}
        r["x"] = [uc.reg_read(x) for x in X]
        r["sp"] = uc.reg_read(A.UC_ARM64_REG_SP)
        r["sp0"] = uc.reg_read(A.UC_ARM64_REG_SP_EL0)
        r["pstate"] = uc.reg_read(A.UC_ARM64_REG_PSTATE)
        r["vbar"] = uc.reg_read(A.UC_ARM64_REG_VBAR_EL1)
        r["ttbr0"] = uc.reg_read(A.UC_ARM64_REG_TTBR0_EL1)
        r["ttbr1"] = uc.reg_read(A.UC_ARM64_REG_TTBR1_EL1)
        r["mair"] = uc.reg_read(A.UC_ARM64_REG_MAIR_EL1)
        r["cpacr"] = uc.reg_read(A.UC_ARM64_REG_CPACR_EL1)
        r["memory"] = bytes(uc.mem_read(LOAD, len(self.stock)))
        r["record"] = bytes(uc.mem_read(REC_PA, 0x80000))
        if self.hits != (1 if self.info["resume"] else 2):
            problems.append("stopped at the wrong place: %d arrivals at the target, pc=%#x" % (
                self.hits, uc.reg_read(A.UC_ARM64_REG_PC)))
        if self.info["resume"]:
            # x0-x3 come back from the block, x4-x7 are never touched, the callee saved
            # registers x19-x29 survive the C part; x8-x15, x18 and x30 are free to change
            for i in list(range(8)) + list(range(19, 30)):
                if r["x"][i] != self.init[i]:
                    problems.append("x%d changed on the way: %#x -> %#x" % (i, self.init[i], r["x"][i]))
            if (r["sp"], r["sp0"], r["pstate"] & 0xff, r["vbar"]) != (self.sp1, self.sp0, 0x3c5 & 0xff, self.vbar):
                problems.append("stack pointer / PSTATE / VBAR not restored: sp=%#x sp0=%#x pstate=%#x vbar=%#x" % (
                    r["sp"], r["sp0"], r["pstate"], r["vbar"]))
            if r["memory"] != self.kernel_area[20:20 + len(self.stock)]:
                problems.append("resume mode modified the kernel image")
        else:
            for i in range(1, 31):
                if r["x"][i] != 0:
                    problems.append("x%d not cleared for the stock kernel: %#x" % (i, r["x"][i]))
            if r["x"][0] != DTB_PA:
                problems.append("stock kernel gets the wrong device tree address: %#x" % r["x"][0])
            if (r["sp"], r["sp0"], r["pstate"] & 0xff, r["vbar"]) != (self.sp1, self.sp0, 0x3c5 & 0xff, self.vbar):
                problems.append("hand-over state wrong: sp=%#x sp0=%#x pstate=%#x vbar=%#x" % (
                    r["sp"], r["sp0"], r["pstate"], r["vbar"]))
            if r["ttbr0"] or r["ttbr1"] or r["mair"]:
                problems.append("page table registers not restored to the bootloader values")
            if r["memory"] != self.stock:
                d = [i for i in range(0, len(self.stock), 8) if r["memory"][i:i + 8] != self.stock[i:i + 8]]
                problems.append("stock kernel not restored in memory: %d words differ, first at %#x" % (
                    len(d), d[0] if d else -1))
        return r, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--dump")
    a = ap.parse_args()
    odir = os.path.dirname(os.path.abspath(a.image))
    info = json.load(open(os.path.join(odir, "build.json")))
    expected = json.load(open(os.path.join(odir, "expected.json")))
    img = open(a.image, "rb").read()
    ks, = struct.unpack_from("<I", img, 8)
    stock, dtbtail = read_parts()
    e = Emu(img[PAGE:PAGE + ks], stock, dtbtail, info)
    try:
        r, problems = e.start()
    except UcError as ex:
        r, problems = {}, ["emulator stopped with %s at pc=%#x elr=%#x esr=%#x far=%#x" % (
            ex, e.uc.reg_read(A.UC_ARM64_REG_PC), e.uc.reg_read(A.UC_ARM64_REG_ELR_EL1),
            e.uc.reg_read(A.UC_ARM64_REG_ESR_EL1), e.uc.reg_read(A.UC_ARM64_REG_FAR_EL1))]
    print("emulation of %s (%s%s): %d arrivals at %#x" % (
        os.path.basename(odir), "resume mode" if info["resume"] else "hand-over mode",
        ", MMU switched on by a stub" if info.get("stop", 0) >= 1 else "", e.hits,
        info["entry_ret"] if info["resume"] else LOAD))
    if info.get("stop", 0) >= 1 and r:
        rec = r["record"]
        want = struct.pack("<Q", info["fault_insn"])
        if want not in rec:
            problems.append("the deliberate fault was not recorded with ELR = faulting instruction")
        if b"deliberate fault recorded" not in rec:
            problems.append("the deliberate fault was not survived")
    if r:
        print("   " + "  ".join("x%d=%#x" % (j, r["x"][j]) for j in (0, 1, 2, 3, 16, 17, 30)))
        print("   sp=%#x sp0=%#x pstate=%#x vbar=%#x ttbr0=%#x ttbr1=%#x mair=%#x cpacr=%#x" % (
            r["sp"], r["sp0"], r["pstate"], r["vbar"], r["ttbr0"], r["ttbr1"], r["mair"], r["cpacr"]))
        if a.dump:
            open(a.dump, "wb").write(r["record"])
        sys.path.insert(0, HERE)
        import decode_rec
        print("   --- record as the stock kernel would expose it ---")
        problems += decode_rec.decode(r["record"], expected, None, sys.stdout)
        print("   --- end of record ---")
    problems += ["emulator log: " + l for l in e.log[-6:]]
    for p in problems:
        print("   !! " + p)
    print("   %s" % ("OK" if not problems else "FAILED"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
