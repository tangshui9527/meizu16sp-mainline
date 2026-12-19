/* Host test for lz4.c: decode <compressed> and compare with <original>.
 * (The Mac is aarch64 as well, so this exercises the exact target code.)
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

long long lz4_decode(const unsigned char *src, unsigned long long srclen,
		     unsigned char *dst, unsigned long long dstcap);

static unsigned char *slurp(const char *p, unsigned long long *n)
{
	FILE *f = fopen(p, "rb");
	unsigned char *b;
	if (!f) { perror(p); exit(2); }
	fseek(f, 0, SEEK_END);
	*n = ftell(f);
	fseek(f, 0, SEEK_SET);
	b = malloc(*n + 64);
	memset(b, 0xa5, *n + 64);
	if (fread(b, 1, *n, f) != *n) { perror("read"); exit(2); }
	fclose(f);
	return b;
}

int main(int argc, char **argv)
{
	unsigned long long cn, on;
	unsigned char *c, *o, *d;
	long long r;
	if (argc != 3) { fprintf(stderr, "usage: lz4test comp orig\n"); return 2; }
	c = slurp(argv[1], &cn);
	o = slurp(argv[2], &on);
	d = malloc(on + 64);
	memset(d, 0x5a, on + 64);
	r = lz4_decode(c, cn, d, on);
	printf("compressed %llu -> %lld (expected %llu)\n", cn, r, on);
	if (r != (long long)on) { printf("FAIL length\n"); return 1; }
	if (memcmp(d, o, on)) { printf("FAIL data\n"); return 1; }
	printf("OK: output identical\n");
	return 0;
}
