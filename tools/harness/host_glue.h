/* Host simulation of stage 2 (the Mac is aarch64 too).
 *
 * Fakes the physical address space with two fixed mappings, fills them the way
 * the bootloader would, then drives pristine()/st2_main() exactly as the stage-0
 * hook and the exception vectors would on the phone.
 */
#ifndef HOST_GLUE_H
#define HOST_GLUE_H

#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
void *host_ptr(u64 a);		/* fake physical address -> host memory, aborts outside the two ranges */
#define P(a) host_ptr((u64)(a))


/* same layout as in st2.c / cave.S */
struct frame {
	u64 x[31];
	u64 sp, sp0;
	u64 esr, far, elr, spsr;
	u64 sctlr_now, vbar, vec;
	u64 ttbr0, ttbr1, tcr, mair;
	u64 sctlr_orig, sp1, marker;
};

extern jmp_buf host_park_jmp;

u64 host_mrs(const char *reg);
void host_park(void);
void pristine(void);
void st2_main(u64 reason, struct frame *f);
void st2_handoff(u64 dtb, u64 sctlr, u64 spsel, u64 sp0, u64 sp1, u64 cpacr, const u64 *sys);
void st2_resume(struct frame *f);

#endif
