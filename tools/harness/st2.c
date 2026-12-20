/* Stage 2 of the bring-up harness: runs from the ramoops reserved zone (MMU off).
 *
 * Job:
 *  - record everything worth knowing in the ramoops console zone (0x9f800000),
 *    in the format the stock 4.14 kernel exposes as /sys/fs/pstore/console-ramoops-0
 *  - then unpack the stock kernel that travels LZ4 compressed behind the image,
 *    copy it over the running image and enter it with the bootloader's original
 *    state, so the phone always ends up in the rooted recovery (SHRP).
 *
 * No library, no globals needing zero-init, only naturally aligned accesses.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

#include "consts.h"

#ifdef HOSTTEST
#include "host_glue.h"
#else
#define P(a) ((void *)(u64)(a))
#endif

/* ---- record layout in the ramoops console zone ---------------------------- */
enum {
	R_SIG = 0x000,		/* persistent_ram_buffer.sig   */
	R_START = 0x004,	/* persistent_ram_buffer.start */
	R_SIZE = 0x008,		/* persistent_ram_buffer.size  */
	R_MAGIC = 0x00c,	/* our own magic */
	R_CURSOR = 0x01c,	/* where the next record is appended */
	R_STOP = 0x020,
	R_BUILD = 0x024,
	R_STATE = 0x100,	/* first record: struct state */
};

/* ---- stage 0's block at BOOT_PA ------------------------------------------- */
enum {
	B_MAGIC = 0x000, B_X0 = 0x008, B_X1 = 0x010, B_X2 = 0x018, B_X3 = 0x020,
	B_SCTLR = 0x028, B_SP = 0x030, B_SPSEL = 0x038, B_DAIF = 0x040, B_VBAR = 0x048,
	B_TTBR0 = 0x050, B_TTBR1 = 0x058, B_TCR = 0x060, B_MAIR = 0x068, B_CPACR = 0x070,
	B_SPOTHER = 0x078, B_INSTALLED = 0x080, B_SNAP = 0x088,
};

enum {
	TAG_STATE = 1,		/* struct state */
	TAG_MEM = 2,		/* u64 addr, u64 len, bytes */
	TAG_FAULT = 3,		/* struct faultrec */
	TAG_LOG = 4,		/* NUL terminated text */
	TAG_SUM = 5,		/* struct sumrec */
	TAG_HANDOFF = 6,	/* struct handoff */
	TAG_FOUND = 7,		/* struct found */
	TAG_REGS = 8,		/* identification registers */
};

enum {
	REASON_FAULT = 1,	/* exception while the kernel was running */
	REASON_POST = 2,	/* exception after the hand-over */
	REASON_ENTRY = 0x10,	/* stop point 0: entry snapshot done */
	REASON_PSW = 0x11,	/* stop point 1: __primary_switched reached */
	REASON_SELFTEST = 0x12,/* stop point 2: deliberate fault survived */
};

/* ---- frame written by cave.S ---------------------------------------------- */
/* Offsets (8*i for x[i]) are shared with cave.S:
 * 0x0f8 SP in use, 0x100 SP_EL0, 0x108 ESR, 0x110 FAR, 0x118 ELR, 0x120 SPSR,
 * 0x128 SCTLR now, 0x130 VBAR, 0x138 vector entry, 0x140 TTBR0, 0x148 TTBR1,
 * 0x150 TCR, 0x158 MAIR, 0x160 SCTLR before, 0x168 SP_EL1, 0x170 check point
 */
#ifndef HOSTTEST		/* host_glue.h has the same definition */
struct frame {
	u64 x[31];
	u64 sp, sp0;
	u64 esr, far, elr, spsr;
	u64 sctlr_now, vbar, vec;
	u64 ttbr0, ttbr1, tcr, mair;
	u64 sctlr_orig, sp1, marker;
};
#endif

#ifdef HOSTTEST
void st2_handoff(u64 dtb, u64 sctlr, u64 spsel, u64 sp0, u64 sp1, u64 cpacr, const u64 *sys);
void st2_resume(struct frame *f);
#else
/* the MMU is touched only by code that lives in the kernel image (cave.S) */
#define st2_handoff(dt, sc, ss, s0, s1, cp, sy) \
	((void (*)(u64, u64, u64, u64, u64, u64, const u64 *))(ST2_PA + 0x800))(dt, sc, ss, s0, s1, cp, sy)
#define st2_resume(fr) ((void (*)(struct frame *))CAVE_RESUME)(fr)
#endif

struct state {
	u64 x0, x1, x2, x3;	/* as handed over by the bootloader, x0 = device tree */
	u64 sctlr, sp, spsel, daif, vbar, ttbr0, ttbr1, tcr, mair, cpacr;
	u64 sp_el0, sp_el1;
	u64 mpidr, midr, ctr, cntfrq, mmfr0, pfr0, dczid, ccsidr, clidr, currentel;
	u64 x19, x20, x21;	/* unused (kept so the decoder sees 28 words) */
	u64 pad;
};

struct faultrec {
	u64 esr, far, elr, spsr, vec, sctlr_orig, sctlr_now, vbar;
	u64 ttbr0, ttbr1, tcr, mair, sp, spsel;
	u64 x[31];
	u8 code[48];		/* 16 bytes before ELR, 32 after */
	u64 marker;		/* last check point hook that ran */
};

struct sumrec {
	u64 start, end, got, want;
	u32 ok, nz;		/* nz: non-zero 64-bit words */
};

struct handoff {
	u64 dtb, sctlr, spsel, sp0, sp1, cpacr;
	u64 out, sum, ok;
	u64 t_lz4, t_sum, cntfrq;
	u64 blob, search_ticks;
};

struct found {
	u64 addr;
	u32 kind, size;
};

/* ---- tiny helpers --------------------------------------------------------- */

void alcopy(u8 *d, const u8 *s, u64 n);
long long lz4_decode(const u8 *src, u64 srclen, u8 *dst, u64 dstcap);

static inline u32 r32(u64 a) { return *(volatile u32 *)P(a); }
static inline void w32(u64 a, u32 v) { *(volatile u32 *)P(a) = v; }
static inline u64 r64(u64 a) { return *(volatile u64 *)P(a); }

#ifdef HOSTTEST
#define MRS(reg) host_mrs(#reg)
u64 host_mrs(const char *reg);
#else
#define MRS(reg) ({ u64 v_; __asm__ volatile("mrs %0, " #reg : "=r"(v_)); v_; })
#endif

static void park(void)
{
	for (;;)
#ifdef HOSTTEST
		host_park();
#else
		__asm__ volatile("wfe");
#endif
}

static u64 in_ram(u64 a)
{
	return a >= 0x80000000 && a < 0xc0000000;
}

static char *putstr(char *p, const char *s)
{
	while (*s)
		*p++ = *s++;
	return p;
}

static char *puthex(char *p, u64 v)
{
	static const char d[] = "0123456789abcdef";
	int i;

	for (i = 60; i >= 0; i -= 4)
		*p++ = d[(v >> i) & 15];
	return p;
}

static char *putdec(char *p, u64 v)
{
	char t[24];
	int n = 0;

	do {
		t[n++] = (char)('0' + v % 10);
		v /= 10;
	} while (v);
	while (n)
		*p++ = t[--n];
	return p;
}

static u64 rdcnt(void) { return MRS(cntvct_el0); }

/* ---- record --------------------------------------------------------------- */

static void rec_init(void)
{
	u64 off;

	for (off = 0x10; off < REC_LIMIT; off += 16) {
		*(volatile u64 *)P(REC_PA + off) = 0;
		*(volatile u64 *)P(REC_PA + off + 8) = 0;
	}
	w32(REC_PA + R_MAGIC, REC_MAGIC);
	w32(REC_PA + R_STOP, STOP);
	alcopy((u8 *)P(REC_PA + R_BUILD), (const u8 *)BUILD_ID, 16);
	w32(REC_PA + R_CURSOR, R_STATE);
}

static u64 rec_append(u32 tag, const void *data, u64 len)
{
	u64 off = r32(REC_PA + R_CURSOR);
	u64 payload = off + 8;

	if (payload + len > REC_LIMIT) {
		if (off + 8 <= REC_LIMIT) {
			w32(REC_PA + off, 0xff);
			w32(REC_PA + off + 4, tag);	/* overflow marker */
			w32(REC_PA + R_CURSOR, (u32)REC_LIMIT);
		}
		return 0;
	}
	w32(REC_PA + off, tag);
	w32(REC_PA + off + 4, (u32)len);
	alcopy((u8 *)P(REC_PA + payload), data, len);
	w32(REC_PA + R_CURSOR, (u32)((payload + len + 7) & ~7ull));
	return REC_PA + payload;
}

/* Append a memory snapshot without an intermediate copy. */
static void snap(u64 addr, u64 len)
{
	u64 off = r32(REC_PA + R_CURSOR);
	u64 payload = off + 8;

	if (payload + 16 + len > REC_LIMIT || !in_ram(addr)) {
		char b[96], *p = putstr(b, "snap skipped ");
		p = puthex(p, addr);
		*p++ = 0;
		rec_append(TAG_LOG, b, (u64)(p - b) + 1);
		return;
	}
	w32(REC_PA + off, TAG_MEM);
	w32(REC_PA + off + 4, (u32)(16 + len));
	*(volatile u64 *)P(REC_PA + payload) = addr;
	*(volatile u64 *)P(REC_PA + payload + 8) = len;
	alcopy((u8 *)P(REC_PA + payload + 16), (const u8 *)P(addr), len);
	w32(REC_PA + R_CURSOR, (u32)((payload + 16 + len + 7) & ~7ull));
}

static void logline(const char *msg, u64 v, int hex)
{
	char b[96], *p = putstr(b, msg);

	*p++ = '=';
	p = hex ? puthex(p, v) : putdec(p, v);
	*p++ = 0;
	rec_append(TAG_LOG, b, (u64)(p - b) + 1);
}

static void logx(const char *msg, u64 v) { logline(msg, v, 1); }
static void logd(const char *msg, u64 v) { logline(msg, v, 0); }

static u64 sum_range(u64 start, u64 end, u32 *nz)
{
	u64 s = 0, v;
	u32 n = 0;

	for (; start < end; start += 8) {
		v = r64(start);
		s += v;
		n += (v != 0);
	}
	*nz = n;
	return s;
}

static void sumrec(const char *name, u64 start, u64 end, u64 want)
{
	struct sumrec r;
	char b[96], *p;

	r.start = start;
	r.end = end;
	r.nz = 0;
	r.got = end > start ? sum_range(start, end, &r.nz) : 0;
	r.want = want;
	r.ok = (want == ~0ull) ? 2 : (r.got == want);	/* 2: no expectation, info only */
	rec_append(TAG_SUM, &r, sizeof r);
	p = putstr(b, name);
	*p++ = ' ';
	p = puthex(p, r.got);
	p = putstr(p, r.ok == 1 ? " ok" : r.ok == 2 ? " info" : " MISMATCH want ");
	if (!r.ok)
		p = puthex(p, want);
	p = putstr(p, " nz=");
	p = putdec(p, r.nz);
	*p++ = 0;
	rec_append(TAG_LOG, b, (u64)(p - b) + 1);
}

static void finalize(void)
{
	u32 size = r32(REC_PA + R_CURSOR);

	w32(REC_PA + R_START, 0);
	w32(REC_PA + R_SIZE, size);
	w32(REC_PA + R_SIG, RAMOOPS_SIG);
}

/* Look for well known signatures in RAM behind the loaded image to learn
 * where the bootloader put the ramdisk and the device tree.
 */
static void scan(u64 start, u64 end)
{
	static const char *const kind[5] = { "?", "fdt", "gzip", "android", "uncompressed" };
	u64 a, w;
	u32 n = 0;

	for (a = start; a < end && n < 48; a += 8) {
		w = r64(a);
		if ((w & 0xffffffffu) == 0xedfe0dd0u || (w >> 32) == 0xedfe0dd0u) {
			u64 at = (w & 0xffffffffu) == 0xedfe0dd0u ? a : a + 4;
			struct found f = { at, 1, __builtin_bswap32(r32(at + 4)) };
			char b[64], *p;

			rec_append(TAG_FOUND, &f, sizeof f);
			p = putstr(b, "found fdt at ");
			p = puthex(p, at);
			p = putstr(p, " size ");
			p = putdec(p, f.size);
			*p++ = 0;
			rec_append(TAG_LOG, b, (u64)(p - b) + 1);
			n++;
		} else if ((a & 0xfff) == 0) {
			u32 k = (w & 0xffffffu) == 0x088b1fu ? 2 :
				(w & 0xffffffffu) == 0x52444e41u ? 3 :
				(w & 0xffffffffu) == 0x4f434e55u ? 4 : 0;
			if (k) {
				struct found f = { a, k, 0 };
				char b[64], *p;

				rec_append(TAG_FOUND, &f, sizeof f);
				p = putstr(b, "found ");
				p = putstr(p, kind[k]);
				p = putstr(p, " at ");
				p = puthex(p, a);
				*p++ = 0;
				rec_append(TAG_LOG, b, (u64)(p - b) + 1);
				n++;
			}
		}
	}
}

/* ---- the bootloader's hand-over ------------------------------------------- */

static void load_state(struct state *st)
{
	u64 i;
	u64 *d = (u64 *)st;

	/* with a record present the state record is authoritative */
	if (r32(REC_PA + R_MAGIC) == REC_MAGIC && r32(REC_PA + R_STATE) == TAG_STATE) {
		alcopy((u8 *)st, (const u8 *)P(REC_PA + R_STATE + 8), sizeof *st);
		return;
	}
	/* otherwise right out of stage 0's block */
	for (i = 0; i < sizeof *st / 8; i++)
		d[i] = 0;
	if (r64(BOOT_PA + B_MAGIC) != BOOT_MAGIC)
		return;
	st->x0 = r64(BOOT_PA + B_X0);
	st->x1 = r64(BOOT_PA + B_X1);
	st->x2 = r64(BOOT_PA + B_X2);
	st->x3 = r64(BOOT_PA + B_X3);
	st->sctlr = r64(BOOT_PA + B_SCTLR);
	st->sp = r64(BOOT_PA + B_SP);
	st->spsel = r64(BOOT_PA + B_SPSEL);
	st->daif = r64(BOOT_PA + B_DAIF);
	st->vbar = r64(BOOT_PA + B_VBAR);
	st->ttbr0 = r64(BOOT_PA + B_TTBR0);
	st->ttbr1 = r64(BOOT_PA + B_TTBR1);
	st->tcr = r64(BOOT_PA + B_TCR);
	st->mair = r64(BOOT_PA + B_MAIR);
	st->cpacr = r64(BOOT_PA + B_CPACR);
	st->sp_el0 = (st->spsel & 1) ? r64(BOOT_PA + B_SPOTHER) : st->sp;
	st->sp_el1 = (st->spsel & 1) ? st->sp : r64(BOOT_PA + B_SPOTHER);
}

/* ---- entry snapshot (called by the stage-0 hook) --------------------------- */

void pristine(void)
{
	struct state st;
	u64 t0 = rdcnt(), t, nz, state_at;

	/* once per boot at most: a fault in here must not send us round in circles */
	if (r32(REC_PA + R_MAGIC) == REC_MAGIC || r64(BOOT_PA + B_SNAP)) {
		logx("pristine skipped (magic / already tried)", r32(REC_PA + R_MAGIC));
		return;
	}
	*(volatile u64 *)P(BOOT_PA + B_SNAP) = 1;
	rec_init();
	load_state(&st);

	/* From here on a stray exception still finds a usable record. */
	state_at = rec_append(TAG_STATE, &st, sizeof st);
	logx("boot block magic", r64(BOOT_PA + B_MAGIC));

	/* identification registers: only for the record */
	{
		u64 r[10];

		r[0] = MRS(mpidr_el1);
		r[1] = MRS(midr_el1);
		r[2] = MRS(ctr_el0);
		r[3] = MRS(cntfrq_el0);
		r[4] = MRS(id_aa64mmfr0_el1);
		r[5] = MRS(id_aa64pfr0_el1);
		r[6] = MRS(dczid_el0);
		r[7] = MRS(ccsidr_el1);
		r[8] = MRS(clidr_el1);
		r[9] = MRS(currentel);
		st.mpidr = r[0];
		st.ctr = r[2];
		st.cntfrq = r[3];
		st.mmfr0 = r[4];
		st.clidr = r[8];
		alcopy((u8 *)P(state_at), (const u8 *)&st, sizeof st);	/* first record, by construction */
		rec_append(TAG_REGS, r, sizeof r);
	}

	logx("entry x0 (stock dtb)", st.x0);
	logx("entry sctlr", st.sctlr);
	logx("entry sp", st.sp);
	logx("entry spsel", st.spsel);
	logx("entry vbar", st.vbar);
	logx("entry ttbr0", st.ttbr0);
	logx("entry ttbr1", st.ttbr1);
	logx("entry tcr", st.tcr);
	logx("entry mair", st.mair);
	logx("entry cpacr", st.cpacr);
	logx("entry daif", st.daif);

	/* memory as the bootloader left it, before the kernel touched anything */
	snap(0x82340000, 0x10000);	/* init_idmap_pg_dir, init data, early pte pool */
	snap(0x82bf8000, 0x8000);	/* top of the early stack (bss) */
	snap(0x82bed000, 0xe000);	/* init_pg_dir .. init_pg_end (bss) */
	snap(0x82b34000, 0x2000);	/* end of the image file, start of bss */
	snap(TAIL_PA, 0x100);
	if (in_ram(MLDTB_PA))
		snap(MLDTB_PA, 0x100);
	if (in_ram(st.x0))
		snap(st.x0 & ~0xfffull, 0x600);
	if (in_ram(st.sp))
		snap((st.sp - 0x200) & ~0x3full, 0x400);

	t = rdcnt();
	sumrec("image below cave", STOCK_PA, CAVE_PA, EXP_IMG_LOW);
	sumrec("cave", CAVE_PA, CAVE_PA + CAVE_SIZE, EXP_CAVE);
	sumrec("image above cave", CAVE_PA + CAVE_SIZE, TAIL_PA, EXP_IMG_HIGH);
	sumrec("tail", TAIL_PA, TAIL_PA + TAIL_LEN, EXP_TAIL);
	sumrec("ram after blob", TAIL_PA + TAIL_LEN, TAIL_PA + TAIL_LEN + 0x400000, ~0ull);
	logd("sum ticks", rdcnt() - t);
	scan(TAIL_PA + TAIL_LEN, TAIL_PA + TAIL_LEN + 0x400000);
	logd("pristine ticks", rdcnt() - t0);
	finalize();
}

/* ---- main ----------------------------------------------------------------- */

/* The compressed stock kernel travels behind the image with a header:
 * 8 byte magic, 8 byte magic, length of the LZ4 block, word sum of the block. */
static u64 blob_ok(u64 a)
{
	u64 len;
	u32 nz;

	if (a + BLOB_HDR > 0x88000000)
		return 0;
	if (r64(a) != BLOB_MAGIC0 || r64(a + 8) != BLOB_MAGIC1)
		return 0;
	len = r64(a + 16);
	if (len > 0x2000000)
		return 0;
	return sum_range(a + BLOB_HDR, a + BLOB_HDR + len, &nz) == r64(a + 24) ? len : 0;
}

/* The blob where build.py planned it, otherwise anywhere in the lower 128 MiB
 * of RAM: the bootloader did not put it where it was expected to. */
static u64 find_blob(u64 *len)
{
	u64 a, t = rdcnt();

	*len = blob_ok(TAIL_PA);
	if (*len)
		return TAIL_PA;
	logx("!! blob not at expected address", TAIL_PA);
	for (a = 0x80080000; a < 0x88000000; a += 8) {
		if (r64(a) == BLOB_MAGIC0 && (*len = blob_ok(a))) {
			logx("blob found by searching, ticks", rdcnt() - t);
			return a;
		}
	}
	logx("!! blob not found anywhere, ticks", rdcnt() - t);
	return 0;
}

static void do_fallback(struct frame *f)
{
	struct state st;
	struct handoff h;
	u64 t, blob;
	u32 nz;

	load_state(&st);
	h.dtb = st.x0;
	h.sctlr = st.sctlr & ~1ull;
	h.spsel = st.spsel & 1;
	h.sp0 = in_ram(st.sp_el0) ? st.sp_el0 : 0;
	h.sp1 = in_ram(st.sp_el1) ? st.sp_el1 : 0;
	h.cpacr = st.cpacr;
	h.cntfrq = st.cntfrq;
	logx("hand-over: stock kernel at", STOCK_PA);
	logx("hand-over: dtb", h.dtb);
	logx("hand-over: sctlr", h.sctlr);
	finalize();

	t = rdcnt();
	blob = find_blob(&h.out);
	h.search_ticks = rdcnt() - t;
	if (!blob)
		park();				/* nothing to hand over to */
	t = rdcnt();
	h.out = (u64)lz4_decode((const u8 *)P(blob + BLOB_HDR), h.out, (u8 *)P(STOCK_PA), STOCK_LEN);
	h.t_lz4 = rdcnt() - t;
	t = rdcnt();
	h.sum = sum_range(STOCK_PA, STOCK_PA + (STOCK_LEN & ~7ull), &nz);	/* full words only */
	h.ok = (h.out == STOCK_LEN && h.sum == STOCK_SUM);
	h.t_sum = rdcnt() - t;
	h.blob = blob;
	logd("lz4 output length", h.out);
	logx("stock kernel sum", h.sum);
	logd("stock kernel verified", h.ok);
	logd("blob search ticks", h.search_ticks);
	logd("lz4 ticks", h.t_lz4);
	logd("sum ticks", h.t_sum);
	logd("counter frequency", h.cntfrq);
	rec_append(TAG_HANDOFF, &h, sizeof h);
	finalize();

	if (h.out != STOCK_LEN)
		park();				/* do not jump into an incomplete kernel */
	{
		/* the bootloader's own vector / page table registers: T1b showed
		 * that the stock kernel boots with exactly these values */
		u64 sys[5];
		sys[0] = st.vbar;
		sys[1] = st.ttbr0;
		sys[2] = st.ttbr1;
		sys[3] = st.tcr;
		sys[4] = st.mair;
		st2_handoff(h.dtb, h.sctlr, h.spsel, h.sp0, h.sp1, h.cpacr, sys);
	}
}

#if HANDOFF_CHECK
/* H3: the handoff rehearsal without the jump. Decode the stock kernel over the
 * running image exactly like do_fallback does, verify it, record timings, then
 * return to stage 0 which resumes the kernel the already proven resume way. */
void st2_check(void)
{
	struct handoff h;
	u64 t, blob;
	u32 nz;

	h.dtb = 0; h.sctlr = 0; h.spsel = 0; h.sp0 = 0; h.sp1 = 0; h.cpacr = 0;
	h.out = 0; h.sum = 0; h.ok = 0; h.t_lz4 = 0; h.t_sum = 0; h.cntfrq = 0;
	h.blob = 0; h.search_ticks = 0;
	t = rdcnt();
	blob = find_blob(&h.out);
	h.search_ticks = rdcnt() - t;
	h.blob = blob;
	logx("check: blob", blob);
	logd("check: search ticks", h.search_ticks);
	if (!blob) {
		finalize();
		return;
	}
	t = rdcnt();
	h.out = (u64)lz4_decode((const u8 *)P(blob + BLOB_HDR), h.out, (u8 *)P(STOCK_PA), STOCK_LEN);
	h.t_lz4 = rdcnt() - t;
	t = rdcnt();
	h.sum = sum_range(STOCK_PA, STOCK_PA + (STOCK_LEN & ~7ull), &nz);
	h.t_sum = rdcnt() - t;
	h.ok = (h.out == STOCK_LEN && h.sum == STOCK_SUM);
	logd("check: lz4 out", h.out);
	logx("check: sum", h.sum);
	logx("check: want", STOCK_SUM);
	logd("check: ok", h.ok);
	logd("check: lz4 ticks", h.t_lz4);
	logd("check: sum ticks", h.t_sum);
	h.cntfrq = MRS(cntfrq_el0);
	logd("check: cntfrq", h.cntfrq);
	rec_append(TAG_HANDOFF, &h, sizeof h);
	finalize();
}
#endif

void st2_main(u64 reason, struct frame *f)
{
	if (r32(REC_PA + R_MAGIC) != REC_MAGIC)
		pristine();		/* faulted before stage 0 got that far */

	if (f) {
		struct faultrec fr;
		u64 base, i;
		int have_code = f->elr >= 0x80090000 && f->elr + 32 <= 0x82c00000;

		fr.esr = f->esr;
		fr.far = f->far;
		fr.elr = f->elr;
		fr.spsr = f->spsr;
		fr.vec = f->vec;
		fr.sctlr_orig = f->sctlr_orig;
		fr.sctlr_now = f->sctlr_now;
		fr.vbar = f->vbar;
		fr.ttbr0 = f->ttbr0;
		fr.ttbr1 = f->ttbr1;
		fr.tcr = f->tcr;
		fr.mair = f->mair;
		fr.sp = f->sp;
		fr.spsel = f->spsr & 1;
		fr.marker = f->marker;
		for (i = 0; i < 31; i++)
			fr.x[i] = f->x[i];
		for (i = 0; i < 48; i++)
			fr.code[i] = 0;
		if (have_code) {
			base = f->elr - 16;
			alcopy(fr.code, (const u8 *)P(base), 48);
		}
		logx("enter reason", reason);
		logx("vector entry", f->vec);
		logx("esr", f->esr);
		logx("far", f->far);
		logx("elr", f->elr);
		logx("spsr", f->spsr);
		logx("sctlr at fault", f->sctlr_orig);
		logx("sp at fault", f->sp);
		logx("check point", f->marker);
		rec_append(TAG_FAULT, &fr, sizeof fr);
	} else {
		logx("enter reason", reason);
	}

	if (reason == REASON_POST) {
		logx("parked: exception after hand-over", 0);
		finalize();
		park();
	}

	if (f && reason == REASON_FAULT && STOP == 2 && f->elr == FAULT_INSN_PA) {
		logx("deliberate fault recorded, resuming", 0);
		finalize();
		f->elr += 4;
		st2_resume(f);
	}

	do_fallback(f);
}
