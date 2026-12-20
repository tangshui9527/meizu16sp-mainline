/* Host driver for the stage 2 simulation. See host_glue.h.
 *
 * usage: hosttest <kernel-area-file> <st2.bin> <record-out> <ram-out> <x27>
 */
#include "host_glue.h"

#include "consts.h"

jmp_buf host_park_jmp;

static u8 *ramA, *ramB;		/* fake [0x80000000..0x88000000) and [0x9f800000..0x9fa00000) */

void *host_ptr(u64 a)
{
	if (a >= 0x80000000 && a < 0x88000000)
		return ramA + (a - 0x80000000);
	if (a >= 0x9f800000 && a < 0x9fa00000)
		return ramB + (a - 0x9f800000);
	fprintf(stderr, "hosttest: access to unmapped fake address %#llx\n", a);
	exit(6);
}

static u64 ticks;
static int handoff_calls, resume_calls;

u64 host_mrs(const char *reg)
{
	ticks += 12345;
	if (!strcmp(reg, "cntvct_el0"))
		return ticks;
	if (!strcmp(reg, "cntfrq_el0"))
		return 19200000;
	return 0x1111111111111111ull + strlen(reg);
}

void host_park(void)
{
	fprintf(stderr, "hosttest: parked (should not happen here)\n");
	exit(3);
}

void st2_handoff(u64 dtb, u64 sctlr, u64 spsel, u64 sp0, u64 sp1, u64 cpacr, const u64 *sys)
{
	handoff_calls++;
	printf("handoff: dtb=%#llx sctlr=%#llx spsel=%llu sp0=%#llx sp1=%#llx cpacr=%#llx sys=%#llx,%#llx,%#llx,%#llx,%#llx\n",
	       dtb, sctlr, spsel, sp0, sp1, cpacr, sys[0], sys[1], sys[2], sys[3], sys[4]);
	if (dtb != 0x8545d000 || sctlr != 0x30d00800 || spsel != 1 || sp0 != 0x9f6ff000 || sp1 != 0x82a3f000)
		exit(7);
	longjmp(host_park_jmp, 1);
}

void st2_resume(struct frame *f)
{
	resume_calls++;
	printf("resume: elr=%#llx (expected %#llx)\n", f->elr, FAULT_INSN_PA + 4);
	if (f->elr != FAULT_INSN_PA + 4)
		exit(4);
	longjmp(host_park_jmp, 2);	/* the real one erets back into the interrupted code */
}

static u8 *slurp(const char *p, u64 *n)
{
	FILE *f = fopen(p, "rb");
	u8 *b;
	if (!f) { perror(p); exit(2); }
	fseek(f, 0, SEEK_END);
	*n = ftell(f);
	fseek(f, 0, SEEK_SET);
	b = malloc(*n);
	if (fread(b, 1, *n, f) != *n) { perror("read"); exit(2); }
	fclose(f);
	return b;
}

static void wr64(u64 a, u64 v) { *(u64 *)host_ptr(a) = v; }

int main(int argc, char **argv)
{
	u64 nk, ns, i;
	u8 *karea, *st2;
	struct frame fr;

	if (argc != 6) {
		fprintf(stderr, "usage: hosttest <kernel-area> <st2.bin> <record-out> <ram-out> <x27>\n");
		return 2;
	}
	ramA = mmap(0, 0x8000000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	ramB = mmap(0, 0x200000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	if (ramA == MAP_FAILED || ramB == MAP_FAILED) {
		perror("mmap");
		return 2;
	}
	karea = slurp(argv[1], &nk);
	st2 = slurp(argv[2], &ns);

	/* what the bootloader and stage 0 are expected to have done */
	memcpy(host_ptr(0x80080000), karea + 20, nk - 20);
	memcpy(host_ptr(ST2_PA), st2, ns);
	wr64(BOOT_PA + 0x00, BOOT_MAGIC);
	wr64(BOOT_PA + 0x08, 0x8545d000);	/* x0: device tree */
	wr64(BOOT_PA + 0x10, 0x1111);
	wr64(BOOT_PA + 0x18, 0x2222);
	wr64(BOOT_PA + 0x20, 0x3333);
	wr64(BOOT_PA + 0x28, 0x30d00800);	/* SCTLR: MMU off */
	wr64(BOOT_PA + 0x30, 0x82a3f000);	/* SP in use (SP_EL1) */
	wr64(BOOT_PA + 0x38, 1);		/* SPSEL */
	wr64(BOOT_PA + 0x40, 0x3c0);		/* DAIF */
	wr64(BOOT_PA + 0x48, 0x9f8a0000);	/* VBAR */
	wr64(BOOT_PA + 0x78, 0x9f6ff000);	/* SP_EL0 */
	wr64(BOOT_PA + 0x80, 1);		/* stage 2 installed */
	wr64(BOOT_PA + 0x88, 0);		/* snapshot not tried yet */
	for (i = 0; i < 16 && TAIL_PA > 0x82c00000; i++)	/* something on the mainline early stack */
		wr64(0x82bfb000 + 8 * i, 0xdead0000ull + i);

	/* a device tree and a ramdisk right behind the blob, for the scan */
	*(u32 *)host_ptr(TAIL_PA + TAIL_LEN) = 0x08088b1f;
	u8 *fdt = host_ptr(TAIL_PA + TAIL_LEN + 0x2000);
	fdt[0] = 0xd0; fdt[1] = 0x0d;
	fdt[2] = 0xfe; fdt[3] = 0xed;
	fdt[7] = 0x10;

	pristine();

	memset(&fr, 0, sizeof fr);
	fr.x[27] = strtoull(argv[5], 0, 16);
	fr.x[28] = 3;
	fr.sp = 0x82bfbf70;
	fr.sp0 = 0;
	fr.spsr = 0x3c5;
	fr.sctlr_orig = 0x81000035;
	fr.vec = ST2_PA + 0x200;
	fr.marker = strtoull(argv[5], 0, 16);
	if (STOP == 2) {
		fr.elr = FAULT_INSN_PA;
		fr.esr = 0x96000006;
		fr.far = 0x9f800000;
		fr.x[4] = 0x9f800000;
		if (setjmp(host_park_jmp) == 0)
			st2_main(1, &fr);
		fr.x[27] = FAULT_INSN_PA;
	}
	if (!RESUME && setjmp(host_park_jmp) == 0)
		st2_main(STOP == 0 ? 0x10 : STOP == 1 ? 0x11 : 0x12, STOP == 0 ? 0 : &fr);

	/* record and the kernel area as stage 2 left it */
	{
		FILE *f = fopen(argv[3], "wb");
		u32 size = *(u32 *)host_ptr(0x9f800008);
		fwrite(host_ptr(0x9f800000), 1, size, f);
		fclose(f);
		f = fopen(argv[4], "wb");
		fwrite(host_ptr(STOCK_PA), 1, STOCK_LEN, f);
		fclose(f);
	}
	printf("done, handoff calls %d, resume calls %d", handoff_calls, resume_calls);
	if (RESUME)
		return memcmp(host_ptr(STOCK_PA), karea + 20, STOCK_LEN) ? 8 : 0;
	return handoff_calls == 1 && resume_calls == (STOP == 2) ? 0 : 5;
}
