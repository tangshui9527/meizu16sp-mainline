/* Stage 2 of the bring-up harness: low level entry points of the copy that
 * lives in the ramoops reserved zone (ST2_PA, installed by stage 0).
 *
 *   0x000  exception vectors installed right before the stock kernel is entered
 *   0x800  st2_handoff
 *   0x1000 C code (st2.c)
 *
 * May run with the MMU on or off: everything here is reached through physical
 * addresses that the stock kernel's early identity map covers.
 */
#include "consts.inc"

	.macro LDADDR reg, addr
	movz	\reg, #((\addr) >> 16), lsl 16
	movk	\reg, #((\addr) & 0xffff)
	.endm

	.section .vectors,"a",%progbits
	.balign 2048
	.globl st2_vectors
st2_vectors:
	.macro PVEC n
	b	post_common
	.balign 128
	.endm
	PVEC 0
	PVEC 1
	PVEC 2
	PVEC 3
	PVEC 4
	PVEC 5
	PVEC 6
	PVEC 7
	PVEC 8
	PVEC 9
	PVEC 10
	PVEC 11
	PVEC 12
	PVEC 13
	PVEC 14
	PVEC 15

/* Enter the stock kernel the way the bootloader would have. Lives here and not
 * in the kernel image: by the time it runs the stock kernel has been unpacked
 * over the image.
 * x0 = device tree, x1 = SCTLR, x2 = SPSEL, x3 = SP_EL0, x4 = SP_EL1, x5 = CPACR
 */
	.section .text.st2h,"ax",%progbits
	.globl st2_handoff
st2_handoff:
	dsb	sy
	ic	iallu
	dsb	sy
	isb
	/* Give the stock kernel the same system registers the bootloader left:
	 * T1b proved that exactly this state boots.  Zeroing VBAR / TTBR0 / TCR /
	 * MAIR (the first version did) hung it at the logo.  x6 -> u64[5]
	 * { vbar, ttbr0, ttbr1, tcr, mair } from the entry snapshot. */
	ldr	x16, [x6, #0]			// the bootloader's own vectors
	msr	vbar_el1, x16
	msr	spsel, #0
	mov	sp, x3
	msr	spsel, #1
	mov	sp, x4
	ldr	x16, [x6, #8]
	msr	ttbr0_el1, x16
	ldr	x16, [x6, #16]
	msr	ttbr1_el1, x16
	ldr	x16, [x6, #24]
	msr	tcr_el1, x16
	ldr	x16, [x6, #32]
	msr	mair_el1, x16
	msr	cpacr_el1, x5
	msr	tpidr_el1, xzr
	msr	par_el1, xzr
	dsb	nsh
	isb
	msr	sctlr_el1, x1
	isb
	msr	spsel, x2
	mov	x30, xzr
	mov	x29, xzr
	mov	x28, xzr
	mov	x27, xzr
	mov	x26, xzr
	mov	x25, xzr
	mov	x24, xzr
	mov	x23, xzr
	mov	x22, xzr
	mov	x21, xzr
	mov	x20, xzr
	mov	x19, xzr
	mov	x18, xzr
	mov	x17, xzr
	mov	x16, xzr
	mov	x15, xzr
	mov	x14, xzr
	mov	x13, xzr
	mov	x12, xzr
	mov	x11, xzr
	mov	x10, xzr
	mov	x9, xzr
	mov	x8, xzr
	mov	x7, xzr
	mov	x6, xzr
	mov	x5, xzr
	mov	x4, xzr
	mov	x3, xzr
	mov	x2, xzr
	mov	x1, xzr
	LDADDR	x16, STOCK_PA
	msr	elr_el1, x16
	mov	x16, #0x3c5			// EL1h, all exceptions masked
	tbz	x2, #0, 8f
	mov	x16, #0x3c4			// EL1t
8:	msr	spsr_el1, x16
	mov	x16, xzr
	eret

	.section .text.st2,"ax",%progbits
	.balign 16

/* Landed here after the hand-over: the stock kernel itself went wrong. All that
 * is left to do is to write that into the record. The stock kernel never gets
 * to read it, so this is only for completeness.
 */
	.globl post_common
post_common:
	msr	daifset, #0xf
	mrs	x16, sctlr_el1
	bic	x16, x16, #1
	msr	sctlr_el1, x16
	isb
	tlbi	vmalle1
	dsb	nsh
	isb
	msr	spsel, #0
	movz	x16, #(ST2_STACK_TOP >> 16), lsl 16
	mov	sp, x16
	sub	sp, sp, #0x180
	mov	x0, #2				// reason: exception after the hand-over
	mov	x1, xzr
	b	st2_main
