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

void handler_c(u64 *r)
{
	u64 esr, spsr, s;
	u32 v[12];
	int i;

	__asm__ volatile("mrs %0, esr_el1" : "=r"(esr));
	__asm__ volatile("mrs %0, spsr_el1" : "=r"(spsr));
	__asm__ volatile("mrs %0, sctlr_el1" : "=r"(s));
	s &= ~1UL;
	__asm__ volatile("msr sctlr_el1, %0" : : "r"(s));
	__asm__ volatile("isb");

	v[0]  = (u32)esr;
	v[1]  = (u32)r[19];
	v[2]  = (u32)r[20];
	v[3]  = (u32)r[24];
	v[4]  = (u32)r[6];
	v[5]  = (u32)r[0];
	v[6]  = (u32)r[21];
	v[7]  = (u32)r[3];
	v[8]  = (u32)r[26];
	v[9]  = (u32)r[30];
	v[10] = (u32)r[1];
	v[11] = (u32)r[2];

	for (i = 0; i < 12; i++)
		bar_row(v[i], 60 + i * 165, 140);

	for (;;)
		;
}