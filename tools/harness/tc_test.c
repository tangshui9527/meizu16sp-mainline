typedef unsigned long u64;
typedef unsigned int u32;
u64 mysum(const u64 *p, u64 n) { u64 s = 0; for (u64 i = 0; i < n; i++) s += p[i]; return s; }
