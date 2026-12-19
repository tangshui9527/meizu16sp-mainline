import sys
PAGE=4096
# memory: dict page-aligned base -> bytearray(4096)
mem={}
alloc_log=[]
def rd(addr,n=8):
    pg=addr & ~0xfff
    if pg not in mem:
        if 0x82340000<=pg<0x82360000:
            mem[pg]=bytearray(PAGE)
        else:
            raise KeyError('unmapped read 0x%x'%addr)
    off=addr-pg
    return int.from_bytes(mem[pg][off:off+n],'little')
def wr(addr,val,n=8):
    pg=addr & ~0xfff
    if pg not in mem:
        raise KeyError('unmapped write 0x%x'%addr)
    off=addr-pg
    mem[pg][off:off+n]=val.to_bytes(n,'little')

class Fault(Exception): pass

def sim_map_range(pte_addr, start, end, pa, prot, level, tbl, may_use_cont, va_offset, trace, depth=0):
    # pte_addr: address of the variable holding the pool cursor ('pte' local/global)
    def log(*a):
        if trace: print('  '*depth + ' '.join(str(x) for x in a))
    start &= ~0xfff; pa &= ~0xfff
    def get_pte():
        pg=pte_addr & ~0xfff
        if pg not in mem: raise Fault('*pte read unmapped 0x%x'%pte_addr)
        return rd(pte_addr)
    def set_pte(v):
        wr(pte_addr,v)
    cmask = 0xffff if level==3 else 0xffffffffffffffff
    lshift=(3-level)*9
    lmask=(PAGE<<lshift)-1
    idx=(start>>(lshift+12)) & 0x1ff
    x19 = tbl + idx*8
    protval = prot & ~3
    if protval:
        protval |= 1 if level==2 else 3
    # note: the assembly uses original prot for both the type bits, ok
    nxt_end = ((end+0xfff)&~0xfff)
    while start < end:
        nxt = min((start | lmask) + 1, nxt_end)
        finer = (level<2) or (level==2 and ((start|nxt|pa)&lmask)!=0)
        if finer:
            # ldr x4,[x19]
            try:
                desc = rd(x19)
            except KeyError:
                raise Fault('page-table read fault at 0x%x (pc 0x4d265d4/equiv) level=%d start=0x%x tbl=0x%x idx=%d'%(x19,level,start,tbl,idx))
            log('L%d: read desc @0x%x = 0x%x'%(level,x19,desc))
            if desc==0:
                cur=get_pte()
                newtbl = cur
                # *tbl = pte(phys(*pte)|TABLE|UXN);  *pte += 0x1000
                desc_new = (newtbl & 0x3ffffffffff000) | 0x1000000000000000 | 3
                wr(x19, desc_new)
                set_pte(cur+0x1000)
                log('L%d: alloc new child table @0x%x -> desc 0x%x written to 0x%x; pte cursor->0x%x'%(level,newtbl,desc_new,x19,cur+0x1000))
                desc=desc_new
            child = (desc & 0x3fffffffff000) + ((desc<<42)&0xc000000000000)
            child = child + va_offset
            sim_map_range(pte_addr, start, nxt, pa, prot, level+1, child, may_use_cont, va_offset, trace, depth+1)
        else:
            if may_use_cont and ((start|pa)&cmask)==0:
                protval |= (1<<52)
            if (end & ~cmask) <= start:
                protval &= ~(1<<52)
            val = ((pa | (pa>>42)) & 0x3ffffffffff00) | protval
            wr(x19,val)
            log('L%d: block/page desc @0x%x = 0x%x (pa 0x%x)'%(level,x19,val,pa))
        pa += nxt-start
        start = nxt
        x19 += 8
        idx += 1

if __name__=='__main__':
    # init memory pages: zero-filled for all pages we may touch? emulate: allocate lazily zero
    class Mem(dict):
        def __missing__(self,k):
            raise KeyError(k)
    # We'll pre-create pages on demand only when written? Simpler: pre-create a zero page pool for known ranges.
    # create_init_idmap(pg_dir) config:
    pgdir=0x82340000
    # zero the root page
    mem[pgdir]=bytearray(PAGE)
    ptevar = '/tmp/ptevar'  # placeholder
    pte_mem_page = 0x90000000  # scratch page for the pte variable
    mem[pte_mem_page]=bytearray(PAGE)
    wr(pte_mem_page, pgdir+PAGE)
    # pre-zero pool pages as they get allocated: patch wr to auto-create pages in the pool range
    orig_wr=wr
    pool=[0x82341000]
    def wr2(addr,val,n=8):
        pg=addr&~0xfff
        if pg not in mem and 0x82340000<=pg<0x82360000:
            mem[pg]=bytearray(PAGE)
        orig_wr(addr,val,n)
    wr=wr2
    print('=== create_init_idmap call 1: [0x80090000, 0x82340000) ROX')
    sim_map_range(pte_mem_page, 0x80090000, 0x82340000, 0x80090000, 0, 0, pgdir, False, 0, trace=False)
    print('cursor after call1: 0x%x'%rd(pte_mem_page))
    print('=== create_init_idmap call 2: [0x82340000, 0x82c00000) RW')
    sim_map_range(pte_mem_page, 0x82340000, 0x82c00000, 0x82340000, 0, 0, pgdir, False, 0, trace=False)
    print('cursor after call2: 0x%x'%rd(pte_mem_page))
    # dump root/L1/L2 tables
    def dump(pg, n=512, only_nonzero=True):
        vals=[rd(pg+8*i) for i in range(n)]
        return [(i,v) for i,v in enumerate(vals) if v]
    print('root L0 0x82340000 nonzero:',[(i,hex(v)) for i,v in dump(pgdir)])
    for i,v in dump(pgdir):
        if (v&3)==3:
            child=v & 0xfffffffff000
            print('  L1 table @0x%x nonzero:'%child, [(j,hex(x)) for j,x in dump(child)])
    print('pages touched:',sorted(hex(k) for k in mem))

def walk_dump(pg, level, maxlevel=3):
    vals=[rd(pg+8*i) for i in range(512)]
    nz=[(i,v) for i,v in enumerate(vals) if v]
    # summarize
    print('  L%d table @0x%x: %d nonzero entries'%(level,pg,len(nz)))
    for i,v in nz[:8]:
        print('     [%d] = 0x%x  (type %d)'%(i,v,v&3))
    if len(nz)>8:
        print('     ... last:',[(i,hex(v)) for i,v in nz[-3:]])
    if level<3:
        for i,v in nz:
            if (v&3)==3:
                child=(v & 0x3fffffffff000)
                walk_dump(child,level+1)
