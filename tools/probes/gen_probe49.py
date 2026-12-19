import struct, subprocess
C='/opt/homebrew/opt/llvm/bin/'
BASE=0x2b80000
HOLE2_FO=0x84eca0
HOLE2_VA=BASE+HOLE2_FO

orig=open('Image-toff7','rb').read()

def w32(va):
    return struct.unpack('<I', orig[va-BASE:va-BASE+4])[0]

def colasm(rgb):
    r,g,b=rgb
    v=0xFF000000 | (b<<16) | (g<<8) | r
    hi=v>>16; lo=v&0xFFFF
    return [f'  movz x10, #{hex(hi)}, lsl #16', f'  movk x10, #{hex(lo)}']

def paint(rgb):
    return ['  mrs x12, nzcv','  mrs x13, sctlr_el1','  bic x9, x13, #1',
            '  msr sctlr_el1, x9','  isb','  movz x9, #0x9c00, lsl #16'] + colasm(rgb) + [
            '  movz x11, #0x9c93, lsl #16','  movk x11, #0x2a00',
            '1: str x10, [x9], #8','  cmp x9, x11','  b.lo 1b',
            '  msr sctlr_el1, x13','  isb','  msr nzcv, x12']

S=[]
S.append('.text')
# sites: (name, site_va, kind, color, calltarget)
sites=[
 ('ms', 0x4d26050, 'en', (0,255,0), None),      # green
 ('A',  0x4d26448, 'ca', (255,0,0), 0x4d196dc), # red
 ('C',  0x4d26450, 'ca', (255,255,0), 0x4d28168),# yellow
 ('D',  0x4d26470, 'ca', (0,255,255), 0x4d26050),# cyan
 ('P1', 0x4d264a8, 'en', (255,255,255), None),  # white at 0x4d264a8
 ('P2', 0x4d264b8, 'en', (255,128,0), None),    # orange
 ('P3', 0x4d264c8, 'en', (255,0,255), None),    # purple
]
for nm, sva, kind, rgb, tgt in sites:
    S.append('.align 2')
    S.append(f't_{nm}:')
    if kind=='ca':
        S += ['  stp x29, x30, [sp, #-16]!', f'bl_{nm}:', '  .word 0', '  ldp x29, x30, [sp], #16']
        S += paint(rgb)
        S += [f'bs_{nm}:','  .word 0']
    else:
        S += paint(rgb)
        S += [f'og_{nm}:', '  .word 0', f'bs_{nm}:', '  .word 0']
open('probe49.S','w').write('\n'.join(S)+'\n')

subprocess.run([C+'clang','--target=aarch64-none-elf','-c','probe49.S','-o','probe49.o'],check=True)
subprocess.run([C+'ld.lld','--image-base=0','-Ttext=0x0','probe49.o','-o','probe49.elf'],check=True)
subprocess.run([C+'llvm-objcopy','-O','binary','probe49.elf','probe49.bin'],check=True)

nmout=subprocess.run([C+'llvm-nm','probe49.elf'],capture_output=True,text=True).stdout
sy={}
for l in nmout.splitlines():
    p=l.split()
    if len(p)==3: sy[p[2]]=int(p[0],16)

blob=bytearray(open('probe49.bin','rb').read())
print('blob size',len(blob))

def b_enc(frm,to):
    d=(to-frm)>>2
    assert -(1<<25)<=d<(1<<25), (hex(frm),hex(to))
    return 0x14000000 | (d & 0x3FFFFFF)
def bl_enc(frm,to):
    d=(to-frm)>>2
    assert -(1<<25)<=d<(1<<25)
    return 0x94000000 | (d & 0x3FFFFFF)

for nm, sva, kind, rgb, tgt in sites:
    if kind=='ca':
        a=HOLE2_VA+sy['bl_'+nm]
        w=bl_enc(a,tgt)
        blob[sy['bl_'+nm]:sy['bl_'+nm]+4]=struct.pack('<I',w)
        a=HOLE2_VA+sy['bs_'+nm]
        w=b_enc(a,sva+4)
        blob[sy['bs_'+nm]:sy['bs_'+nm]+4]=struct.pack('<I',w)
    else:
        blob[sy['og_'+nm]:sy['og_'+nm]+4]=struct.pack('<I',w32(sva))
        a=HOLE2_VA+sy['bs_'+nm]
        blob[sy['bs_'+nm]:sy['bs_'+nm]+4]=struct.pack('<I',b_enc(a,sva+4))

img=bytearray(orig)
img[HOLE2_FO:HOLE2_FO+len(blob)]=blob
for nm,sva,kind,rgb,tgt in sites:
    tva=HOLE2_VA+sy['t_'+nm]
    w=b_enc(sva,tva)
    img[sva-BASE:sva-BASE+4]=struct.pack('<I',w)
    print('site',nm,hex(sva),'->',hex(tva),'enc ok')

open('Image-probe49','wb').write(img)
print('wrote Image-probe49')
