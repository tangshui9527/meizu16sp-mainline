#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned char u8; typedef unsigned long long u64;
static inline u64 r64(u64 a) { return *(volatile u64 *)(void *)(u64)a; }
static u64 sum_range(u64 start, u64 end, unsigned int *nz)
{
	u64 s = 0, v; unsigned int n = 0;
	for (; start < end; start += 8) { v = r64(start); s += v; n += (v != 0); }
	*nz = n; return s;
}
int main(int argc, char **argv) {
	FILE *f = fopen(argv[1], "rb"); u8 *b = calloc(1, 0x2400000); size_t n = fread(b, 1, 0x2400000, f);

	unsigned int nz; u64 s = sum_range((u64)b, (u64)b + n, &nz);
	printf("n=%zu sum=%#llx nz=%u\n", n, s, nz);
	s = sum_range((u64)b, (u64)b + (n & ~7ULL), &nz);
	printf("truncated sum=%#llx\n", s);
	return 0; }
