/* Stage 0/1 hooks and every low level entry point of the bring-up harness.
 *
 * Lives in the kernel image area, i.e. at addresses that stay executable no
 * matter whether the MMU is off or running on the early identity map, and at a
 * fixed distance from the entry point (branches to it are position relative).
 *
 * Fixed layout (build.py depends on it):
 *   0x000 stage0        entry: saves the bootloader hand-over, installs stage 2
 *   0x200 h1            replaces `adrp x1, early_init_stack` in __primary_switch
 *   0x240 h3            replaces `ldr x8, =__primary_switched` in __primary_switch
 *   0x280 h4            replaces `bti c` at __primary_switched
 *   0x2a4 h4_fault      deliberate fault (stop point 2)
 *   0x2c0 st2_resume    fixed address: called by stage 2
 *   0x468 fallback_entry, 0x554 vec_common, 0x708 st2_install
 *   0x800 exception vectors (2 KiB aligned)
 *   0x1000 stage 2 image (copied into the ramoops zone)
 *
 * Rules learnt the hard way:
 *  - never touch SP_EL0/SP_EL1 while it is the stack pointer in use (UNPREDICTABLE)
 *  - nothing the least bit risky before VBAR points at our own vectors
 *  - no banked exception registers as scratch: an exception overwrites them
 */
#include "consts.inc"

	.macro LDADDR reg, addr
	movz	\reg, #((\addr) >> 16), lsl 16
	movk	\reg, #((\addr) & 0xffff)
	.endm

	.macro JUMP addr
	LDADDR	x16, \addr
	br	x16
	.endm

	.macro CALL addr
	LDADDR	x16, \addr
	blr	x16
	.endm

/* x16 = data cache line size */
	.macro DCLINE
	mrs	x16, ctr_el0
	and	x16, x16, #0xf
	mov	x17, #4
	lsl	x16, x17, x16
	.endm

	.macro VEC n
v\n\():
	adr	x16, v\n\()
	msr	tpidrro_el0, x16		// remember the entry that was taken
	b	vec_common
	.balign 128
	.endm

/* The stack pointers as the bootloader left them: SPSEL back, the idle bank
 * written first. Must run with SPSEL = 0 (SP_EL0 in use). x17 = BOOT_PA. */
	.macro RESTORE_SP
	ldr	x16, [x17, #B_SPSEL]
	tbz	x16, #0, 8f
	msr	spsel, #1			// SP_EL1 in use again: SP_EL0 may be written
	ldr	x16, [x17, #B_SPOTHER]
	msr	sp_el0, x16
	b	9f
8:	ldr	x16, [x17, #B_SPOTHER]
	msr	sp_el1, x16
9:	ldr	x16, [x17, #B_SP]
	mov	sp, x16
	.endm

	.section .text.cave,"ax",%progbits
	.globl cave_start
cave_start:
stage0:
	/* 1. Make RAM show what the caches hold and forget the lines: from here on
	 *    memory is only accessed with the MMU off and must stay authoritative. */
	DCLINE
	LDADDR	x17, SWEEP_LO
	LDADDR	x18, SWEEP_HI
1:	dc	civac, x17
	add	x17, x17, x16
	cmp	x17, x18
	b.lo	1b
	LDADDR	x17, REC_PA
	LDADDR	x18, REC_END
2:	dc	civac, x17
	add	x17, x17, x16
	cmp	x17, x18
	b.lo	2b
	dsb	sy
	ic	iallu
	dsb	sy
	isb

	/* 2. The bootloader's hand-over goes into a block of RAM first of all. */
	LDADDR	x17, BOOT_PA
	stp	x0, x1, [x17, #B_X0]
	stp	x2, x3, [x17, #B_X2]
	mrs	x16, sctlr_el1
	str	x16, [x17, #B_SCTLR]
	mov	x16, sp
	str	x16, [x17, #B_SP]
	mrs	x16, spsel
	str	x16, [x17, #B_SPSEL]
	tbz	x16, #0, 1f
	mrs	x16, sp_el0			// SP_EL1 is in use, SP_EL0 is not
	b	2f
1:	mrs	x16, sp_el1			// SP_EL0 is in use, SP_EL1 is not
2:	str	x16, [x17, #B_SPOTHER]
	mrs	x16, daif
	str	x16, [x17, #B_DAIF]
	msr	daifset, #0xf
	mrs	x16, vbar_el1
	str	x16, [x17, #B_VBAR]
	mrs	x16, ttbr0_el1
	str	x16, [x17, #B_TTBR0]
	mrs	x16, ttbr1_el1
	str	x16, [x17, #B_TTBR1]
	mrs	x16, tcr_el1
	str	x16, [x17, #B_TCR]
	mrs	x16, mair_el1
	str	x16, [x17, #B_MAIR]
	mrs	x16, cpacr_el1
	str	x16, [x17, #B_CPACR]
	str	xzr, [x17, #B_INSTALLED]
	str	xzr, [x17, #B_SNAP]
	LDADDR	x16, BOOT_MAGIC
	str	x16, [x17, #B_MAGIC]		// block complete

	/* 3. Every exception from now on is ours; stage 2 is put into the ramoops zone. */
	LDADDR	x16, CAVE_VBAR
	msr	vbar_el1, x16
	isb
	bl	st2_install			// near enough for a relative call
	msr	spsel, #0
	LDADDR	x16, ST2_STACK_TOP
	mov	sp, x16
	CALL	ST2_PRISTINE
.if HANDOFF_CHECK
	CALL	ST2_CHECK			// H3: decode + verify, then resume
.endif

	LDADDR	x17, BOOT_PA
.if RESUME
	/* Test mode: back to the stock kernel exactly as the bootloader left it. */
	RESTORE_SP
	ldr	x16, [x17, #B_DAIF]
	msr	daif, x16
	ldr	x16, [x17, #B_VBAR]
	msr	vbar_el1, x16
	ldr	x0, [x17, #B_X0]
	ldr	x1, [x17, #B_X1]
	ldr	x2, [x17, #B_X2]
	ldr	x3, [x17, #B_X3]
	JUMP	ENTRY_RET
.elseif STOP == 0
	mov	x0, #0x10			// entry snapshot done, hand over
	b	fallback_entry
.else
	/* The mainline kernel continues as if `bl record_mmu_state` had run. */
	RESTORE_SP
	LDADDR	x0, MLDTB_PA			// the mainline kernel gets its own tree
	ldr	x1, [x17, #B_X1]
	ldr	x2, [x17, #B_X2]
	ldr	x3, [x17, #B_X3]
	msr	tpidr_el1, xzr			// check point marker
	mov	x27, xzr
	mov	x28, xzr
	LDADDR	x30, H0_RET
	JUMP	RECORD_MMU
.endif
	.globl stage0_end
stage0_end:

	.org 0x200
h1:	adr	x16, h1
	msr	tpidr_el1, x16
	LDADDR	x1, EARLY_STACK_PA
	JUMP	H1_RET

	.org 0x240
h3:	adr	x16, h3
	msr	tpidr_el1, x16
	LDADDR	x8, PSW_PA
	JUMP	H3_RET

	.org 0x280
h4:	adr	x16, h4
	msr	tpidr_el1, x16
.if STOP == 1
	mov	x0, #0x11
	b	fallback_entry
.else
	b	h4_fault
	.org 0x2a0
	movz	x17, #0x9f80, lsl 16		// ramoops zone: not mapped with the MMU on
	.org 0x2a4
h4_fault:
	ldr	x4, [x17]			// deliberate fault, recorded and survived
	mov	x0, #0x12			// reason: self test done
	b	fallback_entry
.endif
	.globl h4_fault_end
h4_fault_end:

/* Return to the interrupted code (x0 = frame). The MMU is re-enabled on the
 * untouched page tables; ELR/SPSR come from the frame, which the caller may
 * have adjusted to skip the faulting instruction.
 */
	.org 0x2c0
	.globl st2_resume
st2_resume:
	ldp	x16, x17, [x0, #0x140]
	msr	ttbr0_el1, x16
	msr	ttbr1_el1, x17
	ldp	x16, x17, [x0, #0x150]
	msr	tcr_el1, x16
	msr	mair_el1, x17
	ldr	x16, [x0, #0x118]
	msr	elr_el1, x16
	ldr	x17, [x0, #0x120]
	msr	spsr_el1, x17
	/* The frame lives in memory that is not mapped once the MMU is back on:
	 * take everything out of it first.
	 */
	msr	spsel, #0
	ldr	x16, [x0, #0x100]
	mov	sp, x16				// SP_EL0
	msr	spsel, #1
	ldr	x16, [x0, #0x168]
	mov	sp, x16				// SP_EL1
	tbz	x17, #0, 1f
	msr	spsel, #1			// SP_EL1 was active
	b	2f
1:	msr	spsel, #0			// SP_EL0 was active
2:	ldp	x19, x20, [x0, #0x98]
	ldp	x21, x22, [x0, #0xa8]
	ldp	x23, x24, [x0, #0xb8]
	ldp	x25, x26, [x0, #0xc8]
	ldp	x27, x28, [x0, #0xd8]
	ldp	x29, x30, [x0, #0xe8]
	ldp	x2, x3, [x0, #0x10]
	ldp	x4, x5, [x0, #0x20]
	ldp	x6, x7, [x0, #0x30]
	ldp	x8, x9, [x0, #0x40]
	ldp	x10, x11, [x0, #0x50]
	ldp	x12, x13, [x0, #0x60]
	ldp	x14, x15, [x0, #0x70]
	ldr	x18, [x0, #0x90]
	ldr	x16, [x0, #0x160]
	ldr	x17, [x0, #0x08]
	ldr	x0, [x0, #0x00]
	msr	sctlr_el1, x16			// MMU back on, page tables untouched
	isb
	mov	x17, xzr
	mov	x16, xzr
	eret
	.globl st2_resume_end
st2_resume_end:

/* Called from the kernel side hooks with the MMU possibly on (x0 = reason). */
	.org 0x468
	.globl fallback_entry
fallback_entry:
	msr	daifset, #0xf
	mrs	x16, sctlr_el1
	mov	x13, x16
	tbz	x16, #0, 2f
	DCLINE
	LDADDR	x17, CLEAN_LO
	LDADDR	x18, CLEAN_HI
1:	dc	civac, x17
	add	x17, x17, x16
	cmp	x17, x18
	b.lo	1b
	dsb	sy
2:	bic	x16, x16, #1
	msr	sctlr_el1, x16
	isb
	tlbi	vmalle1
	dsb	nsh
	isb
	mov	x12, sp
	msr	afsr1_el1, x12
	mrs	x12, spsel
	msr	spsel, #0
	LDADDR	x15, ST2_STACK_TOP
	mov	sp, x15
	mov	x9, sp
	add	x11, x9, #0x180
3:	stp	xzr, xzr, [x9], #16
	cmp	x9, x11
	b.lo	3b
	sub	x9, x9, #0x180
	str	x27, [x9, #0xd8]
	str	x28, [x9, #0xe0]
	str	x12, [x9, #0x120]		// SPSEL, same bit position as in SPSR
	str	x13, [x9, #0x160]		// SCTLR before the MMU was switched off
	mrs	x10, tpidr_el1
	str	x10, [x9, #0x170]		// check point marker
	mrs	x10, afsr1_el1
	str	x10, [x9, #0xf8]
	mrs	x10, esr_el1
	mrs	x11, far_el1
	stp	x10, x11, [x9, #0x108]
	mrs	x10, elr_el1
	mrs	x11, spsr_el1
	stp	x10, x11, [x9, #0x118]
	mov	x1, x9
	JUMP	ST2_MAIN
	.globl fallback_end
fallback_end:

/* Any exception while the kernel is under observation. Saves the complete
 * context on a private stack and calls st2_main(FAULT, frame).
 * x16 and x17 are consumed by the handler itself and are recorded as 0.
 */
	.org 0x554
vec_common:
	msr	daifset, #0xf
	msr	tpidr_el0, x18			// original x18
	mrs	x16, sctlr_el1
	msr	par_el1, x16			// original SCTLR
	mov	x16, sp
	msr	afsr1_el1, x16			// stack pointer in use
	mrs	x17, spsel
	msr	afsr0_el1, x17
	tbz	x17, #0, 1f
	mrs	x18, sp_el0
	b	2f
1:	mrs	x18, sp_el1
2:	msr	contextidr_el1, x18		// the other stack pointer
	mrs	x18, par_el1
	tbz	x18, #0, 4f			// MMU off: nothing is cached
	DCLINE
	LDADDR	x17, CLEAN_LO			// push the kernel's dirty data out to RAM
	LDADDR	x18, CLEAN_HI
3:	dc	civac, x17
	add	x17, x17, x16
	cmp	x17, x18
	b.lo	3b
	dsb	sy
4:	mrs	x18, par_el1
	bic	x16, x18, #1
	msr	sctlr_el1, x16
	isb
	tlbi	vmalle1
	dsb	nsh
	isb
	msr	spsel, #0
	LDADDR	x16, ST2_STACK_TOP
	mov	sp, x16
	sub	sp, sp, #0x180
	stp	x0, x1, [sp, #0x00]
	stp	x2, x3, [sp, #0x10]
	stp	x4, x5, [sp, #0x20]
	stp	x6, x7, [sp, #0x30]
	stp	x8, x9, [sp, #0x40]
	stp	x10, x11, [sp, #0x50]
	stp	x12, x13, [sp, #0x60]
	stp	x14, x15, [sp, #0x70]
	stp	xzr, xzr, [sp, #0x80]		// x16, x17: consumed by the handler
	mrs	x16, tpidr_el0
	str	x16, [sp, #0x90]		// x18
	stp	x19, x20, [sp, #0x98]
	stp	x21, x22, [sp, #0xa8]
	stp	x23, x24, [sp, #0xb8]
	stp	x25, x26, [sp, #0xc8]
	stp	x27, x28, [sp, #0xd8]
	stp	x29, x30, [sp, #0xe8]
	mrs	x16, afsr1_el1
	str	x16, [sp, #0xf8]		// stack pointer in use
	mrs	x16, afsr0_el1			// SPSEL
	mrs	x17, contextidr_el1
	tbz	x16, #0, 6f
	str	x17, [sp, #0x100]		// SPSEL was 1: other = SP_EL0
	mrs	x16, afsr1_el1
	str	x16, [sp, #0x168]		// SP_EL1
	b	7f
6:	str	x17, [sp, #0x168]		// SPSEL was 0: other = SP_EL1
	mrs	x16, afsr1_el1
	str	x16, [sp, #0x100]		// SP_EL0
7:	mrs	x16, esr_el1
	mrs	x17, far_el1
	stp	x16, x17, [sp, #0x108]
	mrs	x16, elr_el1
	mrs	x17, spsr_el1
	stp	x16, x17, [sp, #0x118]
	mrs	x16, sctlr_el1
	mrs	x17, vbar_el1
	stp	x16, x17, [sp, #0x128]
	mrs	x16, tpidrro_el0
	str	x16, [sp, #0x138]		// vector entry
	mrs	x16, ttbr0_el1
	mrs	x17, ttbr1_el1
	stp	x16, x17, [sp, #0x140]
	mrs	x16, tcr_el1
	mrs	x17, mair_el1
	stp	x16, x17, [sp, #0x150]
	mrs	x16, par_el1
	str	x16, [sp, #0x160]		// SCTLR at the time of the exception
	mrs	x16, tpidr_el1
	str	x16, [sp, #0x170]		// check point marker
	LDADDR	x17, BOOT_PA
	ldr	x16, [x17, #B_INSTALLED]
	cbnz	x16, 5f
	bl	st2_install			// faulted before stage 0 got that far
5:	mov	x0, #1				// reason: fault
	mov	x1, sp
	JUMP	ST2_MAIN

/* Copy stage 2 into the ramoops zone. MMU off. Clobbers x13-x17, x30. */
	.org 0x708
st2_install:
	adr	x13, st2_blob
	adr	x14, st2_blob_end
	LDADDR	x15, ST2_PA
1:	ldp	x16, x17, [x13], #16
	stp	x16, x17, [x15], #16
	cmp	x13, x14
	b.lo	1b
	dsb	sy
	ic	iallu
	dsb	sy
	isb
	LDADDR	x17, BOOT_PA
	mov	x16, #1
	str	x16, [x17, #B_INSTALLED]
	ret

	.org 0x800
	.balign 2048
	.globl cave_vectors
cave_vectors:
	VEC 0
	VEC 1
	VEC 2
	VEC 3
	VEC 4
	VEC 5
	VEC 6
	VEC 7
	VEC 8
	VEC 9
	VEC 10
	VEC 11
	VEC 12
	VEC 13
	VEC 14
	VEC 15

	.org 0x1000
	.balign 16
st2_blob:
	.incbin ST2_BIN
	.balign 16
st2_blob_end:
