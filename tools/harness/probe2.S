/* DRAFT, never assembled or run on the phone. What is still missing is listed
 * in docs/HANDOFF_V2.md (search for "probe2").
 *
 * T2: fault tolerant feature probe in the first page of the stock kernel image.
 *
 * The same entry snapshot as T0, then every machine operation the harness
 * needs is tried once, with an event written to the ramoops record before and
 * after it. Exceptions are taken on our own vector entry (VBAR = the page
 * itself, +0x200), recorded as an event and skipped. So the phone always ends
 * up in the stock kernel, and the record says which step did what.
 *
 * Page layout (physical addresses, page = 0x80080000):
 *   0x000  branch here (patched by build.py)
 *   0x040  part 1: entry snapshot, vectors on, event pointer
 *   0x200  synchronous exception entry (current EL, SP_ELx): skip and note
 *   0x240  part 2: the steps
 *   0x740  table of addresses to read
 *
 * Record (ramoops buffer): 0x000 header, 0x024 build, 0x100 { tag 1, len 240 },
 * 0x108 struct state, 0x200 events of 32 bytes:
 *   step | 0<<32            step begins
 *   step | 1<<32, value, ticks, 0     step done
 *   step | 2<<32, esr, far, elr       exception in this step, instruction skipped
 * x9 = step, x14 = next event, x15 = tick stamp; the handler only uses x11-x13, x16, x17.
 */
.equ	NADDR_N, 16			// entries in ADDR_TABLE
#include "consts.inc"

	.macro LDADDR reg, addr
	movz	\reg, #((\addr) >> 16), lsl 16
	movk	\reg, #((\addr) & 0xffff)
	.endm

	.macro BEGIN n
	mov	x9, #\n
	str	x9, [x14]
	stp	xzr, xzr, [x14, #8]
	str	xzr, [x14, #24]
	add	x14, x14, #32
	.endm

	.macro TSTART
	mrs	x15, cntvct_el0
	.endm

	.macro END vreg
	mrs	x16, cntvct_el0
	sub	x16, x16, x15
	orr	x17, x9, #(1 << 32)
	str	x17, [x14]
	str	\vreg, [x14, #8]
	str	x16, [x14, #16]
	str	xzr, [x14, #24]
	add	x14, x14, #32
	.endm

	.macro SYS2OFF sysreg, off
	mrs	x16, \sysreg
	str	x16, [x17, #\off]
	.endm

	.section .text.cave,"ax",%progbits
	.globl cave_start
cave_start:
	.org 0x40
	LDADDR	x17, REC_PA
	stp	x0, x1, [x17, #0x108]
	stp	x2, x3, [x17, #0x118]
	SYS2OFF	sctlr_el1, 0x128
	mov	x16, sp
	str	x16, [x17, #0x130]
	mrs	x16, spsel
	str	x16, [x17, #0x138]
	tbz	x16, #0, 1f
	mrs	x16, sp_el0
	str	x16, [x17, #0x178]
	mov	x16, sp
	str	x16, [x17, #0x180]
	b	2f
1:	mrs	x16, sp_el1
	str	x16, [x17, #0x180]
	mov	x16, sp
	str	x16, [x17, #0x178]
2:	SYS2OFF	daif, 0x140
	SYS2OFF	vbar_el1, 0x148
	SYS2OFF	ttbr0_el1, 0x150
	SYS2OFF	ttbr1_el1, 0x158
	SYS2OFF	tcr_el1, 0x160
	SYS2OFF	mair_el1, 0x168
	SYS2OFF	cpacr_el1, 0x170
	SYS2OFF	mpidr_el1, 0x188
	SYS2OFF	midr_el1, 0x190
	SYS2OFF	ctr_el0, 0x198
	SYS2OFF	cntfrq_el0, 0x1a0
	SYS2OFF	id_aa64mmfr0_el1, 0x1a8
	SYS2OFF	id_aa64pfr0_el1, 0x1b0
	SYS2OFF	dczid_el0, 0x1b8
	SYS2OFF	ccsidr_el1, 0x1c0
	SYS2OFF	clidr_el1, 0x1c8
	SYS2OFF	currentel, 0x1d0
	SYS2OFF	id_aa64mmfr1_el1, 0x1e0
	SYS2OFF	id_aa64pfr1_el1, 0x1e8
	str	xzr, [x17, #0x1f0]
	str	xzr, [x17, #0x1f8]
	LDADDR	x14, REC_PA + 0x200
	mov	x9, #0
	LDADDR	x16, VEC_BASE
	msr	vbar_el1, x16
	isb
	b	part2

	.org 0x200
handler:
	mrs	x11, esr_el1
	mrs	x12, far_el1
	mrs	x13, elr_el1
	orr	x16, x9, #(2 << 32)
	str	x16, [x14]
	str	x11, [x14, #8]
	str	x12, [x14, #16]
	str	x13, [x14, #24]
	add	x14, x14, #32
	add	x13, x13, #4
	msr	elr_el1, x13
	eret

	.org 0x240
part2:
	/* 1, 2: the maintenance instructions the harness uses */
	BEGIN	1
	TSTART
	ic	iallu
	dsb	sy
	END	xzr
	BEGIN	2
	TSTART
	tlbi	vmalle1
	dsb	nsh
	isb
	END	xzr

	/* 0x100 + i: read 8 bytes from interesting places; 0x200 + i: cache line maintenance there */
	LDADDR	x10, ADDR_TABLE
	mov	x7, #0
3:	add	x9, x7, #0x100
	str	x9, [x14]
	stp	xzr, xzr, [x14, #8]
	str	xzr, [x14, #24]
	add	x14, x14, #32
	TSTART
	ldr	x12, [x10, x7, lsl #3]
	ldr	x12, [x12]
	END	x12
	add	x7, x7, #1
	cmp	x7, #NADDR_N
	b.lo	3b
	mov	x7, #0
4:	add	x9, x7, #0x200
	str	x9, [x14]
	stp	xzr, xzr, [x14, #8]
	str	xzr, [x14, #24]
	add	x14, x14, #32
	TSTART
	ldr	x12, [x10, x7, lsl #3]
	dc	civac, x12
	dsb	sy
	END	xzr
	add	x7, x7, #1
	cmp	x7, #NADDR_N
	b.lo	4b

	/* 0x300: clean+invalidate 1 MiB of the kernel area, line by line */
	BEGIN	0x300
	TSTART
	mov	x11, #16384
	LDADDR	x12, 0x80080000
5:	dc	civac, x12
	add	x12, x12, #64
	subs	x11, x11, #1
	b.ne	5b
	dsb	sy
	END	x11

	/* 0x301: stores into the ramoops zone, read back */
	BEGIN	0x301
	TSTART
	LDADDR	x12, 0x9f87f000
	mov	w11, #0xa55a
	movk	w11, #0x5aa5, lsl 16
	str	x11, [x12]
	str	x11, [x12, #0x100]
	ldr	x13, [x12]
	END	x13

	/* 0x302: execute a two instruction function copied into the ramoops zone */
	BEGIN	0x302
	TSTART
	LDADDR	x12, 0x9f841000
	mov	w11, #0x0b40			// mov x0, #0x5a
	movk	w11, #0xd280, lsl 16
	str	w11, [x12]
	mov	w11, #0x03c0			// ret
	movk	w11, #0xd65f, lsl 16
	str	w11, [x12, #4]
	ic	iallu
	dsb	sy
	isb
	mov	x0, #0
	blr	x12
	END	x0

	/* 0x303: a stack of our own in the ramoops zone */
	BEGIN	0x303
	TSTART
	msr	spsel, #0
	LDADDR	x12, 0x9f87f000
	mov	sp, x12
	mov	x11, #0x1234
	str	x11, [sp, #-16]!
	ldr	x13, [sp]
	mov	sp, x12
	msr	spsel, #1
	END	x13

	/* 0x304: 4096 uncached copy steps (one load, one store each) */
	BEGIN	0x304
	TSTART
	mov	x11, #4096
	LDADDR	x12, 0x81000000
	LDADDR	x13, 0x9f870000
6:	ldr	x6, [x12], #64
	str	x6, [x13], #8
	subs	x11, x11, #1
	b.ne	6b
	END	x11

	/* done: header, signature last, bootloader's vectors back, on to the kernel */
	LDADDR	x17, REC_PA
	mov	w16, #0
	str	w16, [x17, #4]
	sub	w16, w14, w17
	sub	w16, w16, #12
	str	w16, [x17, #8]
	mov	w16, #0x314d			// "M16S"
	movk	w16, #0x5336, lsl 16
	str	w16, [x17, #0xc]
	mov	w16, #0x3254			// "T2"
	str	w16, [x17, #0x24]
	mov	w16, #1
	str	w16, [x17, #0x100]
	mov	w16, #240
	str	w16, [x17, #0x104]
	ldr	x16, [x17, #0x148]
	msr	vbar_el1, x16
	isb
	mov	w16, #0x4244			// "DBCG": PERSISTENT_RAM_SIG
	movk	w16, #0x4347, lsl 16
	str	w16, [x17]
	ldr	x0, [x17, #0x108]
	ldr	x1, [x17, #0x110]
	ldr	x2, [x17, #0x118]
	ldr	x3, [x17, #0x120]
	LDADDR	x16, ENTRY_RET
	br	x16

	.org 0x740
ADDR_TABLE:
	.quad	0x85700000			// hyp_mem
	.quad	0x85e00000			// xbl_aop_mem
	.quad	0x86000000			// smem
	.quad	0x86200000			// removed_regions
	.quad	0x8b700000			// camera_region
	.quad	0x8d800000			// modem_region
	.quad	0x9c000000			// continuous splash
	.quad	0x9e400000			// qseecom_region
	.quad	0x9f880000			// mzversion_region
	.quad	0x9ba2a000			// around the bootloader stack
	.quad	0x9fc04000			// bootloader vectors
	.quad	0x9ff23000			// TTBR0 page tables
	.quad	0xc0080000			// RAM bank 1
	.quad	0x180000000			// RAM bank 2
	.quad	0x8397b000			// the device tree
	.quad	0x82bfc000			// mainline early stack area
	.org 0x800
