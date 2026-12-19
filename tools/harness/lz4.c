/* Minimal LZ4 block decoder for the fallback stage.
 *
 * Runs with the MMU off, i.e. on Device-nGnRNE memory: every multi-byte access
 * must be naturally aligned or it faults. No library calls.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

/* Copy using only naturally aligned 8-byte accesses. */
void alcopy(u8 *d, const u8 *s, u64 n)
{
	while (n && (((u64)d | (u64)s) & 7)) {
		*d++ = *s++;
		n--;
	}
	while (n >= 8) {
		*(u64 *)d = *(const u64 *)s;
		d += 8;
		s += 8;
		n -= 8;
	}
	while (n--)
		*d++ = *s++;
}

/* Decode one raw LZ4 block (no frame header, no size prefix).
 * Returns the number of bytes written, or a negative value on malformed input.
 */
long long lz4_decode(const u8 *src, u64 srclen, u8 *dst, u64 dstcap)
{
	const u8 *sp = src, *send = src + srclen;
	u8 *dp = dst, *dend = dst + dstcap;

	while (sp < send) {
		u8 token = *sp++;
		u32 litlen = token >> 4;
		u32 mlen = token & 15;
		u32 off;
		const u8 *mp;

		if (litlen == 15) {
			u8 b;
			do {
				if (sp >= send)
					return -1;
				b = *sp++;
				litlen += b;
			} while (b == 255);
		}
		if ((u64)(send - sp) < litlen || (u64)(dend - dp) < litlen)
			return -2;
		alcopy(dp, sp, litlen);
		sp += litlen;
		dp += litlen;
		if (sp == send)
			break; /* last literals */

		if (send - sp < 2)
			return -3;
		off = sp[0] | ((u32)sp[1] << 8);
		sp += 2;
		if (off == 0 || off > (u64)(dp - dst))
			return -4;
		mp = dp - off;
		if (mlen == 15) {
			u8 b;
			do {
				if (sp >= send)
					return -5;
				b = *sp++;
				mlen += b;
			} while (b == 255);
		}
		mlen += 4;
		if ((u64)(dend - dp) < mlen)
			return -6;
		/* With a match distance of at least 8 an aligned 8-byte copy never
		 * reads bytes it has just written itself.
		 */
		if (off >= 8) {
			while (mlen >= 8 && !(((u64)dp | (u64)mp) & 7)) {
				*(u64 *)dp = *(const u64 *)mp;
				dp += 8;
				mp += 8;
				mlen -= 8;
			}
		}
		while (mlen--)
			*dp++ = *mp++;
	}
	return dp - dst;
}
