import struct, subprocess
C='/opt/homebrew/opt/llvm/bin/'
BASE=0x2b80000
orig=open('/tmp/rescue-variants/Image-toff7','rb').read()
STUB=0x3e3c000
def w32(va): return struct.unpack('<I', orig[va-BASE:va-BASE+4])[0]
def colasm(rgb):
    r,g,b=rgb; v=0xFF000000|(b<<16)|(g<<8)|r
    return [f'  movz x10, #{hex(v>>16)}, lsl #16', f'  movk x10, #{hex(v&0xFFFF)}']
def paint(rgb):
    return ['  mrs x12, nzcv','  mrs x13, sctlr_el1','  bic x9, x13, #1','  msr sctlr_el1, x9','  isb','  movz x9, #0x9c00, lsl #16'] + colasm(rgb) + ['  movz x11, #0x9c93, lsl #16','  movk x11, #0x2a00','1: str x10, [x9], #8','  cmp x9, x11','  b.lo 1b','  msr sctlr_el1, x13','  isb','  msr nzcv, x12']
SAVE=['  stp x9, x10, [sp, #-16]!','  stp x11, x12, [sp, #-16]!','  stp x13, xzr, [sp, #-16]!']
REST=['  ldp x13, xzr, [sp], #16','  ldp x11, x12, [sp], #16','  ldp x9, x10, [sp], #16']
sites=[
 ('ve',  0x4d26094, 'vbar', (0,255,0),    None),      # 绿: entry + VBAR
 ('L1',  0x4d26140, 'ca',   (0,255,255),  0x4d26510), # 青: map_range#1 返回
 ('L2',  0x4d26188, 'ca',   (255,255,0),  0x4d25f28), # 黄: init_feature_override 返回
 ('L3',  0x4d261e8, 'ca',   (255,0,255),  0x4d28220), # 洋红: kaslr_early_init 返回
 ('L4',  0x4d262a4, 'ca',   (255,128,0),  0x4d266c0), # 橙: create_init_idmap#2 返回
 ('L5',  0x4d26374, 'ca',   (128,0,255),  0x4d26050), # 紫: map_segment#1 返回
 ('C',   0x4d26450, 'ca',   (0,0,255),    0x4d28168), # 蓝: relocate 返回
]
S=['.text']
for nm, sva, kind, rgb, tgt in sites:
    S.append('.align 2'); S.append(f't_{nm}:')
    if kind=='ca':
        S += ['  stp x29, x30, [sp, #-16]!', f'bl_{nm}:', '  .word 0', '  ldp x29, x30, [sp], #16'] + SAVE + paint(rgb) + REST + [f'bs_{nm}:','  .word 0']
    elif kind=='vbar':
        S += SAVE + ['  adrp x9, vec_tbl_abs', '  add x9, x9, :lo12:vec_tbl_abs', '  msr vbar_el1, x9', '  isb'] + paint(rgb) + REST + [f'og_{nm}:','  .word 0', f'bs_{nm}:','  .word 0']
    else:
        S += SAVE + paint(rgb) + REST + [f'og_{nm}:','  .word 0', f'bs_{nm}:','  .word 0']
open('probe58.S','w').write('\n'.join(S)+'\n')
subprocess.run([C+'clang','--target=aarch64-none-elf','-c','probe58.S','-o','probe58.o'],check=True)
subprocess.run([C+'ld.lld','-Ttext=0x%x'%STUB,'--defsym=vec_tbl_abs=0x3e3a000','probe58.o','-o','probe58.elf'],check=True)
subprocess.run([C+'llvm-objcopy','-O','binary','probe58.elf','probe58.bin'],check=True)
nm=subprocess.run([C+'llvm-nm','probe58.elf'],capture_output=True,text=True).stdout
sy={p[2]:int(p[0],16) for l in nm.splitlines() if len(p:=l.split())==3}
blob=bytearray(open('probe58.bin','rb').read())
print('blob size',len(blob),'end',hex(STUB+len(blob)))
def b_e(f,t): return 0x14000000|(((t-f)>>2)&0x3FFFFFF)
def bl_e(f,t): return 0x94000000|(((t-f)>>2)&0x3FFFFFF)
# reloc fill inside blob (addresses already absolute because linked at STUB)
for nm_,sva,kind,rgb,tgt in sites:
    if kind=='ca':
        o=sy['bl_'+nm_]-STUB; blob[o:o+4]=struct.pack('<I',bl_e(sy['bl_'+nm_],tgt))
        o=sy['bs_'+nm_]-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_'+nm_],sva+4))
    else:
        o=sy['og_'+nm_]-STUB; blob[o:o+4]=struct.pack('<I',w32(sva))
        o=sy['bs_'+nm_]-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_'+nm_],sva+4))
    print(nm_,hex(sva),'orig',hex(w32(sva)),'stub',hex(sy['t_'+nm_]))
img=bytearray(orig)
# handler blob at 0x3e3a000
hb=open('handler.bin','rb').read()
fo=0x3e3a000-BASE
img[fo:fo+len(hb)]=hb
# probe stubs at STUB
fo2=STUB-BASE
img[fo2:fo2+len(blob)]=blob
# patch sites
for nm_,sva,kind,rgb,tgt in sites:
    img[sva-BASE:sva-BASE+4]=struct.pack('<I',b_e(sva,sy['t_'+nm_]))
open('Image-probe58','wb').write(img)
print('wrote Image-probe57', len(img))
