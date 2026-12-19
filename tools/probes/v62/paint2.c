typedef unsigned long u64;
typedef unsigned int u32;

#define FB ((volatile u32 *)0x9c000000UL)
#define SCRW 1080

static void fill_rect(int x0, int x1, int y0, int y1, u32 v)
{
	volatile u32 *p;
	int x, y;

	for (y = y0; y < y1; y++) {
		p = FB + (u64)y * SCRW + x0;
		for (x = x0; x < x1; x++)
			*p++ = v;
	}
}

static void bar_row(u32 val, int y0, int h)
{
	int j;

	for (j = 0; j < 32; j++) {
		u32 bit = (val >> (31 - j)) & 1u;
		int x = 12 + j * 32;

		fill_rect(x, x + 32, y0, y0 + h,
			  bit ? 0xffffffffu : 0xff000000u);
	}
}

void paintvals(u64 a, u64 b, u64 c, u64 d, u64 e, u64 f)
{
	u64 s0, s;

	__asm__ volatile("mrs %0, sctlr_el1" : "=r"(s0));
	s = s0 & ~1UL;
	__asm__ volatile("msr sctlr_el1, %0\n isb" : : "r"(s) : "memory");

	bar_row((u32)a, 60, 300);
	bar_row((u32)b, 400, 300);
	bar_row((u32)c, 740, 300);
	bar_row((u32)d, 1080, 300);
	bar_row((u32)e, 1420, 300);
	bar_row((u32)f, 1760, 300);

	/* restore EXACT original sctlr (may be M=0 during create_init_idmap) */
	__asm__ volatile("msr sctlr_el1, %0\n isb" : : "r"(s0) : "memory");
}
