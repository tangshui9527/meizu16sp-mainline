import sys
sys.argv=['x']
import importlib.util
spec=importlib.util.spec_from_file_location('sim','/tmp/mrsim/sim.py')
sim=importlib.util.module_from_spec(spec)
# prevent __main__ block from executing twice: read file and exec up to __main__
src=open('/tmp/mrsim/sim.py').read().split("if __name__=='__main__':")[0]
ns={}
exec(src,ns)
rd=ns['rd']; wr=ns['wr']; sim_map_range=ns['sim_map_range']; mem=ns['mem']; walk_dump=ns.get('walk_dump')
if walk_dump is None:
    exec(open('/tmp/mrsim/sim.py').read().split("mem={}")[0])  # nothing
# walk_dump defined after __main__ block in file: exec tail
tail=open('/tmp/mrsim/sim.py').read().split('def walk_dump')[1]
exec('def walk_dump'+tail, ns)
walk_dump=ns['walk_dump']; mem=ns['mem']; rd=ns['rd']; wr=ns['wr']; sim_map_range=ns['sim_map_range']

PAGE=4096
_orig_wr=wr
def wr(addr,val,n=8):
    pg=addr&~0xfff
    if pg not in mem and (0x82340000<=pg<0x82360000):
        mem[pg]=bytearray(PAGE)
    _orig_wr(addr,val,n)
ns['wr']=wr
pgdir=0x82340000
mem[pgdir]=bytearray(PAGE)
pte_mem_page=0x90000000
mem[pte_mem_page]=bytearray(PAGE)
wr(pte_mem_page, pgdir+PAGE)

print('--- create_init_idmap 1: [_stext=0x80090000, __initdata_begin=0x82340000)')
sim_map_range(pte_mem_page, 0x80090000, 0x82340000, 0x80090000, 0, 0, pgdir, False, 0, False)
print('cursor 0x%x'%rd(pte_mem_page))
print('--- create_init_idmap 2: [0x82340000, _end=0x82c00000)')
sim_map_range(pte_mem_page, 0x82340000, 0x82c00000, 0x82340000, 0, 0, pgdir, False, 0, False)
print('cursor 0x%x'%rd(pte_mem_page))
walk_dump(pgdir, 0)

print()
print('=== now map_fdt: map_range(&ptep=__pi_ptes.2 pool, start=fdt=0x8545d000, end=0x8565d000, pa=fdt, prot=0x...3, level=0, tbl=0x82340000)')
# map_fdt uses its own ptes array __pi_ptes.2 at 0x8234a000
pool2=0x8234a000
mem[0x82350000]=bytearray(PAGE)  # page holding the 'ptep' variable in early_map_kernel stack slot? not needed to be real
# We emulate the local variable ptep at some fake stack address; use a scratch page distinct from the tables
ptevar_page=0x90000000
mem[ptevar_page]=bytearray(PAGE)
wr(ptevar_page, pool2)
try:
    sim_map_range(ptevar_page, 0x8545d000, 0x8565d000, 0x8545d000, 0, 0, 0x82340000, False, 0, True)
    print('map_fdt finished WITHOUT fault. cursor -> 0x%x'%rd(ptevar_page))
except ns['Fault'] as e:
    print('FAULT:', e)
