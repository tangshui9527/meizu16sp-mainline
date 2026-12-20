/* T2: fault tolerant feature probe in the first page of the stock kernel image.
 *
 * Hand-over snapshot like T0, then every machine operation the harness needs is
 * tried once, with an event written to the ramoops record before and after it.
 * Exceptions are taken on our own vector entry (VBAR = the page itself, +0x200)
 * and skipped, so the phone always ends up in the stock kernel and the record
 * says which step did what.
 *
 * Page layout (0x80080000, the padding behind the ARM64 header is 0x40..0x800):
 *   0x000  branch to +0x40 (patched by build.py)
 *   0x040  entry snapshot, header, vectors on, try counter, (-> finish if retry)
 *   0x200  sync exception entry (current EL, SPx): record, skip 4 bytes, return
 *   0x280/0x300/0x380  IRQ / FIQ / SError entries -> the same handler
 *   0x400  steps, then finish
 *   0x780  table of addresses to read / clean
 *
 * Record (ramoops buffer): 0x000 header, 0x024 build, 0x100 { tag 1, len 240 },
 * 0x108 struct state, 0x200 events of 32 bytes:
 *   step | 0<<32                     step begins
 *   step | 1<<32, value, ticks, 0    step done
 *   step | 2<<32, esr, far, elr      exception in this step, instruction skipped
 * x9 = step, x14 = next event, x15 = tick stamp; the handler only uses x11-x13, x16.
 * Header (sig included) is written before the steps and the size is updated as
 * events are added, so a reset mid-probe still leaves the record readable.
 * Try counter at TRY_PA: written before the steps, cleared at finish; a warm
 * reset mid-probe makes the next boot skip the steps and go straight home.
 */
.equ	NADDR, 12			// entries in ADDR_TABLE
.equ	REC_LIM, 0x3c000		// stop storing events past REC_PA + this
#include "consts.inc"

	.macro LDADDR reg, addr
	movz	\reg, #((\addr) >> 16), lsl 16
	movk	\reg, #((\addr) & 0xffff)
	.endm

	.macro SYS2OFF sysreg, off
	mrs	x16, \sysreg
	str	x16, [x17, #\off]
	.endm

	.macro BEGIN n
	mov	x9, #\n
	str	x9, [x14]
	add	x14, x14, #32
	mrs	x15, cntvct_el0
	.endm

	.macro END reg
	mrs	x16, cntvct_el0
	sub	x16, x16, x15
	orr	x8, x9, #(1 << 32)
	str	x8, [x14]
	str	\reg, [x14, #8]
	str	x16, [x14, #16]
	add	x14, x14, #32
	sub	x6, x14, x17
	str	w6, [x17, #8]
	.endm

	.macro FLUSH
	sub	x6, x14, x17
	str	w6, [x17, #8]
	.endm

	.section .text.cave,"ax",%progbits
	.globl cave_start
cave_start:
	.org 0x40
	LDADDR	x17, REC_PA
	stp	x4, x5, [x17, #0x38]		// caller's x4-x7, given back at finish
	stp	x6, x7, [x17, #0x48]
	mrs	x5, vbar_el1			// the bootloader's vectors, saved before the switch
	str	x5, [x17, #0x148]
	LDADDR	x5, VEC_BASE
	msr	vbar_el1, x5
	isb
	LDADDR	x5, TRY_PA			// warm reset mid-probe: leave the record
	ldr	w6, [x5]			// alone and go straight home
	movz	w7, #(TRY_MAGIC & 0xffff)
	movk	w7, #(((TRY_MAGIC) >> 16) & 0xffff), lsl 16
	cmp	w6, w7
	b.eq	skip
	str	w7, [x5]
	stp	x0, x1, [x17, #0x108]		// x0 = device tree, as handed over
	stp	x2, x3, [x17, #0x118]
	SYS2OFF	sctlr_el1, 0x128
	mov	x16, sp
	str	x16, [x17, #0x130]
	mrs	x16, spsel
	str	x16, [x17, #0x138]
	tbz	x16, #0, 1f			// only the stack pointer not in use may be read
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
	sub	x6, x17, x17
	str	x6, [x17, #0x1d8]
	str	x6, [x17, #0x1e0]
	str	x6, [x17, #0x1e8]
	str	x6, [x17, #0x1f0]
	str	x6, [x17, #0x1f8]		// stops the tag walk after STATE
	/* header first: a hang or reset from here on still leaves a valid record */
	str	x6, [x17, #0x24]		// build id, zero padded
	str	x6, [x17, #0x2c]
	movz	w5, #(BUILD_ID & 0xffff)
	movk	w5, #(((BUILD_ID) >> 16) & 0xffff), lsl 16
	str	w5, [x17, #0x24]
	str	wzr, [x17, #4]			// start = 0, size = 0 for now
	str	wzr, [x17, #8]
	mov	w5, #0x200			// STATE tag ends at 0x1f8 + 8
	str	w5, [x17, #8]
	movz	w5, #0x314d			// "M16S"
	movk	w5, #0x5336, lsl 16
	str	w5, [x17, #0xc]
	mov	w5, #1
	str	w5, [x17, #0x100]		// tag: state
	mov	w5, #240
	str	w5, [x17, #0x104]
	add	x14, x17, #0x200		// event cursor
	mov	x9, #0
	movz	w5, #0x4244			// "DBCG": PERSISTENT_RAM_SIG
	movk	w5, #0x4347, lsl 16
	str	w5, [x17]
	dsb	sy
	b	steps

	.org 0x200
handler:
	mrs	x11, esr_el1
	mrs	x12, far_el1
	mrs	x13, elr_el1
	LDADDR	x16, REC_PA + REC_LIM
	cmp	x14, x16
	b.hs	1f
	orr	x16, x9, #(2 << 32)
	str	x16, [x14]
	str	x11, [x14, #8]
	str	x12, [x14, #16]
	str	x13, [x14, #24]
	add	x14, x14, #32
	sub	x16, x14, x17
	str	w16, [x17, #8]
1:	add	x13, x13, #4
	msr	elr_el1, x13
	eret

	.org 0x280
	b	handler
	.org 0x300
	b	handler

	/* second boot after an interrupted attempt: the record is left as it was */
	.org 0x310
skip:
	ldr	x5, [x17, #0x148]
	msr	vbar_el1, x5
	isb
	ldp	x0, x1, [x17, #0x108]
	ldp	x2, x3, [x17, #0x118]
	ldp	x4, x5, [x17, #0x38]
	ldp	x6, x7, [x17, #0x48]
	LDADDR	x16, ENTRY_RET
	br	x16
	.org 0x380
	b	handler

	.org 0x400
steps:
	/* 1, 2: the maintenance instructions the harness uses */
.if STEPS & 1
	BEGIN	1
	FLUSH
	ic	iallu
	dsb	sy
	isb
	END	xzr
.endif
.if STEPS & 2
	BEGIN	2
	FLUSH
	tlbi	vmalle1
	dsb	nsh
	isb
	END	xzr
.endif

.if STEPS & 4
	/* 0x10 + i: read 8 bytes from interesting places */
	LDADDR	x10, ADDR_TABLE
	mov	x7, #0
3:	add	x9, x7, #0x10
	str	x9, [x14]
	add	x14, x14, #32
	mrs	x15, cntvct_el0
	ldr	x4, [x10, x7, lsl #3]
	ldr	x5, [x4]
	mrs	x16, cntvct_el0
	sub	x16, x16, x15
	orr	x6, x9, #(1 << 32)
	str	x6, [x14]
	str	x5, [x14, #8]
	str	x16, [x14, #16]
	add	x14, x14, #32
	sub	x6, x14, x17
	str	w6, [x17, #8]
	add	x7, x7, #1
	cmp	x7, #NADDR
	b.lo	3b
.endif

.if STEPS & 8
	/* 0x40 + i: clean+invalidate the cache line at each place */
	LDADDR	x10, ADDR_TABLE
	mov	x7, #0
4:	add	x9, x7, #0x40
	str	x9, [x14]
	add	x14, x14, #32
	mrs	x15, cntvct_el0
	ldr	x4, [x10, x7, lsl #3]
	dc	civac, x4
	dsb	sy
	mrs	x16, cntvct_el0
	sub	x16, x16, x15
	orr	x6, x9, #(1 << 32)
	str	x6, [x14]
	str	x4, [x14, #8]
	str	x16, [x14, #16]
	add	x14, x14, #32
	sub	x6, x14, x17
	str	w6, [x17, #8]
	add	x7, x7, #1
	cmp	x7, #NADDR
	b.lo	4b
.endif

.if STEPS & 16
	/* 0x51: clean+invalidate [0x80080000, 0x86000000) line by line (as T1 did) */
	BEGIN	0x51
	FLUSH
	movz	w5, #0xe000
	movk	w5, #0x17, lsl 16			// 0x17e000 lines
	LDADDR	x4, 0x80080000
5:	dc	civac, x4
	add	x4, x4, #64
	subs	x5, x5, #1
	b.ne	5b
	dsb	sy
	END	xzr
.endif

.if STEPS & 32
	/* 0x60: stores into the ramoops zone (the block T1 left for itself) */
	BEGIN	0x60
	FLUSH
	LDADDR	x4, 0x9f87f000
	movz	w5, #0xa55a
	movk	w5, #0x5aa5, lsl 16
	str	w5, [x4]
	str	w5, [x4, #0x100]
	ldr	x5, [x4]
	END	x5

	/* 0x61: execute a two instruction function copied into the ramoops zone */
	BEGIN	0x61
	FLUSH
	LDADDR	x4, 0x9f841000
	movz	w5, #0x0b40				// mov x0, #0x5a
	movk	w5, #0xd280, lsl 16
	str	w5, [x4]
	movz	w5, #0x03c0				// ret
	movk	w5, #0xd65f, lsl 16
	str	w5, [x4, #4]
	ic	iallu
	dsb	sy
	isb
	mov	x0, #0
	blr	x4
	END	x0

	/* 0x62: a stack pointer of our own in the ramoops zone */
	BEGIN	0x62
	FLUSH
	LDADDR	x4, 0x9f87f000
	mov	sp, x4
	mov	x5, #0x1234
	str	x5, [sp, #-16]!
	ldr	x6, [sp]
	ldr	x4, [x17, #0x130]
	mov	sp, x4
	END	x6

	/* 0x63: 4096 uncached copy steps (one line load, one store each) */
	BEGIN	0x63
	FLUSH
	mov	w7, #4096
	LDADDR	x4, 0x81000000
	LDADDR	x6, 0x9f870000
6:	ldr	x5, [x4], #64
	str	x5, [x6], #8
	subs	x7, x7, #1
	b.ne	6b
	END	xzr
.endif

.if STEPS & 64
	/* 0x70: let a pending SError through (DAIF.A off for a moment), recorded by
	 * the handler if one was latched; finish restores DAIF from the snapshot. */
	BEGIN	0x70
	msr	daifclr, #4
	isb
	nop
	nop
	isb
	msr	daifset, #4
	END	xzr
.endif

finish:
	ldr	x5, [x17, #0x148]			// bootloader's vectors back
	msr	vbar_el1, x5
	isb
	LDADDR	x5, TRY_PA
	str	wzr, [x5]
	FLUSH
	ldp	x0, x1, [x17, #0x108]
	ldp	x2, x3, [x17, #0x118]
	ldp	x4, x5, [x17, #0x38]
	ldp	x6, x7, [x17, #0x48]
	LDADDR	x16, ENTRY_RET
	br	x16

	.org 0x7a0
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
	.quad	0x9fc04000			// bootloader vectors
	.quad	0x9ff23000			// TTBR0 page tables
	.quad	0x8397b000			// the device tree
	.org 0x800