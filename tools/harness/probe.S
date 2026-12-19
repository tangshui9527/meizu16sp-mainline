/* T0: the smallest possible probe. Replaces the stock kernel's first instruction.
 *
 * Writes the bootloader's hand-over straight into the ramoops console record
 * (about a hundred instructions, no stack, no MMU, no cache maintenance), times
 * two tiny loops so the cost of running uncached on this SoC is known, and
 * continues at the stock kernel's entry as if nothing had happened.
 *
 * Record layout (see st2.c / decode_rec.py):
 *   0x000 persistent_ram_buffer { sig, start, size }, 0x00c our magic, 0x024 build
 *   0x100 { tag = 1, len = 240 }, 0x108 struct state (28 words)
 * The signature is written last, so an interrupted probe never leaves a "valid" record.
 */
#include "consts.inc"

	.macro LDADDR reg, addr
	movz	\reg, #((\addr) >> 16), lsl 16
	movk	\reg, #((\addr) & 0xffff)
	.endm

	.macro SYS2OFF sysreg, off
	mrs	x16, \sysreg
	str	x16, [x17, #\off]
	.endm

	.section .text.cave,"ax",%progbits
	.globl cave_start
cave_start:
	LDADDR	x17, REC_PA
	stp	x0, x1, [x17, #0x108]		// x0 = device tree, as handed over
	stp	x2, x3, [x17, #0x118]
	SYS2OFF	sctlr_el1, 0x128
	mov	x16, sp
	str	x16, [x17, #0x130]
	mrs	x16, spsel
	str	x16, [x17, #0x138]
	tbz	x16, #0, 1f			// only the stack pointer not in use may be read
	mrs	x16, sp_el0			// SP_EL1 in use
	str	x16, [x17, #0x178]
	mov	x16, sp
	str	x16, [x17, #0x180]
	b	2f
1:	mrs	x16, sp_el1			// SP_EL0 in use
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
	SYS2OFF	id_aa64mmfr1_el1, 0x1e0		// reported as "x20": more identification
	SYS2OFF	id_aa64pfr1_el1, 0x1e8		// "x21"

	/* How expensive is life without the MMU?
	 * loop 1: 8192 uncached loads, one per cache line; loop 2: 8192 empty iterations. */
	mrs	x9, cntvct_el0
	mov	x10, #8192
	LDADDR	x11, 0x81000000
3:	ldr	x16, [x11], #64
	subs	x10, x10, #1
	b.ne	3b
	mrs	x12, cntvct_el0
	sub	x12, x12, x9
	str	x12, [x17, #0x1d8]		// "x19": ticks of the load loop
	mrs	x9, cntvct_el0
	mov	x10, #8192
4:	subs	x10, x10, #1
	b.ne	4b
	mrs	x12, cntvct_el0
	sub	x12, x12, x9
	str	x12, [x17, #0x1f0]		// "pad": ticks of the empty loop
	str	xzr, [x17, #0x1f8]		// beyond the state: marker

	mov	w16, #1
	str	w16, [x17, #0x100]		// tag: state
	mov	w16, #240
	str	w16, [x17, #0x104]
	LDADDR	x17, REC_PA
	mov	w16, #0
	str	w16, [x17, #4]			// start
	mov	w16, #0x108 + 240
	str	w16, [x17, #8]			// size
	mov	w16, #0x314d			// "M16S"
	movk	w16, #0x5336, lsl 16
	str	w16, [x17, #0xc]
	mov	w16, #0x3054			// build id "T0"
	str	w16, [x17, #0x24]
	mov	w16, #0x4244			// "DBCG": PERSISTENT_RAM_SIG, written last
	movk	w16, #0x4347, lsl 16
	str	w16, [x17]
	LDADDR	x16, ENTRY_RET
	br	x16
