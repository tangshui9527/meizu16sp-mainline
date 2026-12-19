import struct, subprocess
C='/opt/homebrew/opt/llvm/bin/'
BASE=0x2b80000; HOLE2_FO=0x84eca0; HOLE2_VA=BASE+HOLE2_FO
orig=open('Image-toff7','rb').read()
def w32(va): return struct.unpack('<I', orig[va-BASE:va-BASE+4])[0]
def colasm(rgb):
    r,g,b=rgb; v=0xFF000000|(b<<16)|(g<<8)|r
    return [f'  movz x10, #{hex(v>>16)}, lsl #16', f'  movk x10, #{hex(v&0xFFFF)}']
def paint(rgb):
    return ['  mrs x12, nzcv','  mrs x13, sctlr_el1','  bic x9, x13, #1','  msr sctlr_el1, x9','  isb','  movz x9, #0x9c00, lsl #16'] + colasm(rgb) + ['  movz x11, #0x9c93, lsl #16','  movk x11, #0x2a00','1: str x10, [x9], #8','  cmp x9, x11','  b.lo 1b','  msr sctlr_el1, x13','  isb','  msr nzcv, x12']
S=['.text']
sites=[
 ('ms',  0x4d26050, 'en',   (0,255,0),    None),
 ('A',   0x4d26448, 'ca',   (255,0,255),  0x4d196dc),
 ('c1',  0x4d28170, 'en',   (255,255,255), None),
 ('c2',  0x4d28210, 'en',   (255,128,0),  None),
 ('c3',  0x4d28184, 'en',   (255,255,0),  None),
 ('C',   0x4d26450, 'ca',   (0,0,255),    0x4d28168),   # 蓝: relocate 返回
 ('s1',  0x4d26454, 'en',   (128,0,255),  None),         # 紫: C 后第一条指令
 ('s2',  0x4d26468, 'en',   (255,128,0),  None),         # 橙: C 后寄存器准备末尾
 ('mm1', 0x4d26510, 'cond', (0,255,255),  None),         # 青: map_range 入口(x0==0)
 ('mm2', 0x4d265d4, 'cond', (255,255,0),  None),         # 黄: 查表项
 ('mm3', 0x4d265dc, 'cond', (255,255,255), None),        # 白: 即将 ldr x5,[x0]
 ('D',   0x4d26470, 'ca',   (255,0,0),    0x4d26050),   # 红: unmap 返回
]
for nm, sva, kind, rgb, tgt in sites:
    S.append('.align 2'); S.append(f't_{nm}:')
    if kind=='ca':
        S += ['  stp x29, x30, [sp, #-16]!', f'bl_{nm}:', '  .word 0', '  ldp x29, x30, [sp], #16'] + paint(rgb) + [f'bs_{nm}:','  .word 0']
    elif kind=='cond':
        S += [f'  cbnz x0, skip_{nm}'] + paint(rgb) + [f'skip_{nm}:', f'og_{nm}:','  .word 0', f'bs_{nm}:','  .word 0']
    else:
        S += paint(rgb) + [f'og_{nm}:','  .word 0', f'bs_{nm}:','  .word 0']
open('probe56.S','w').write('\n'.join(S)+'\n')
subprocess.run([C+'clang','--target=aarch64-none-elf','-c','probe56.S','-o','probe56.o'],check=True)
subprocess.run([C+'ld.lld','--image-base=0','-Ttext=0x0','probe56.o','-o','probe56.elf'],check=True)
subprocess.run([C+'llvm-objcopy','-O','binary','probe56.elf','probe56.bin'],check=True)
nm=subprocess.run([C+'llvm-nm','probe56.elf'],capture_output=True,text=True).stdout
sy={p[2]:int(p[0],16) for l in nm.splitlines() if len(p:=l.split())==3}
blob=bytearray(open('probe56.bin','rb').read())
print('blob size',len(blob))
def b_e(f,t): return 0x14000000|(((t-f)>>2)&0x3FFFFFF)
def bl_e(f,t): return 0x94000000|(((t-f)>>2)&0x3FFFFFF)
for nm_,sva,kind,rgb,tgt in sites:
    if kind=='ca':
        blob[sy['bl_'+nm_]:sy['bl_'+nm_]+4]=struct.pack('<I',bl_e(HOLE2_VA+sy['bl_'+nm_],tgt))
        blob[sy['bs_'+nm_]:sy['bs_'+nm_]+4]=struct.pack('<I',b_e(HOLE2_VA+sy['bs_'+nm_],sva+4))
    else:
        blob[sy['og_'+nm_]:sy['og_'+nm_]+4]=struct.pack('<I',w32(sva))
        blob[sy['bs_'+nm_]:sy['bs_'+nm_]+4]=struct.pack('<I',b_e(HOLE2_VA+sy['bs_'+nm_],sva+4))
    print(nm_,hex(sva),'orig',hex(w32(sva)))
img=bytearray(orig); img[HOLE2_FO:HOLE2_FO+len(blob)]=blob
for nm_,sva,kind,rgb,tgt in sites:
    img[sva-BASE:sva-BASE+4]=struct.pack('<I',b_e(sva,HOLE2_VA+sy['t_'+nm_]))
img[0x4d264a0-BASE:0x4d264a0-BASE+4]=struct.pack('<I',0xD503201F)
img[0x4d264a4-BASE:0x4d264a4-BASE+4]=struct.pack('<I',0xD2A09C83)
open('Image-probe56','wb').write(img)
print('wrote Image-probe56')
