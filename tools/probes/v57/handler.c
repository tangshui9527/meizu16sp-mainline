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

void handler(void)
{
	u64 esr, far, elr, spsr, s;

	__asm__ volatile("mrs %0, esr_el1" : "=r"(esr));
	__asm__ volatile("mrs %0, far_el1" : "=r"(far));
	__asm__ volatile("mrs %0, elr_el1" : "=r"(elr));
	__asm__ volatile("mrs %0, spsr_el1" : "=r"(spsr));
	__asm__ volatile("mrs %0, sctlr_el1" : "=r"(s));
	s &= ~1UL;
	__asm__ volatile("msr sctlr_el1, %0" : : "r"(s));
	__asm__ volatile("isb");

	fill_rect(0, SCRW, 0, 24, 0xffffffffu);

	bar_row((u32)esr, 60, 300);
	bar_row((u32)(far >> 32), 400, 300);
	bar_row((u32)far, 740, 300);
	bar_row((u32)(elr >> 32), 1080, 300);
	bar_row((u32)elr, 1420, 300);
	bar_row((u32)spsr, 1760, 300);

	for (;;)
		;
}
