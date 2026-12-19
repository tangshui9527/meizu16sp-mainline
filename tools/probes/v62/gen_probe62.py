import struct, subprocess
C='/opt/homebrew/opt/llvm/bin/'
BASE=0x2b80000
orig=open('/tmp/rescue-variants/Image-toff7','rb').read()
STUB=0x3e3c000
PAINTVALS=0x3e3a804

def w32(va): return struct.unpack('<I', orig[va-BASE:va-BASE+4])[0]
def colasm(rgb):
    r,g,b=rgb; v=0xFF000000|(b<<16)|(g<<8)|r
    return [f'  movz x10, #{hex(v>>16)}, lsl #16', f'  movk x10, #{hex(v&0xFFFF)}']
def paint(rgb):
    return ['  mrs x12, nzcv','  mrs x13, sctlr_el1','  bic x9, x13, #1','  msr sctlr_el1, x9','  isb','  movz x9, #0x9c00, lsl #16'] + colasm(rgb) + ['  movz x11, #0x9c93, lsl #16','  movk x11, #0x2a00','1: str x10, [x9], #8','  cmp x9, x11','  b.lo 1b','  msr sctlr_el1, x13','  isb','  msr nzcv, x12']
SAVE=['  stp x9, x10, [sp, #-16]!','  stp x11, x12, [sp, #-16]!','  stp x13, xzr, [sp, #-16]!']
REST=['  ldp x13, xzr, [sp], #16','  ldp x11, x12, [sp], #16','  ldp x9, x10, [sp], #16']

PUSHALL=['  stp x29, x30, [sp, #-16]!','  stp x0, x1, [sp, #-16]!','  stp x2, x3, [sp, #-16]!','  stp x4, x5, [sp, #-16]!',
         '  stp x6, x7, [sp, #-16]!','  stp x8, x9, [sp, #-16]!','  stp x10, x11, [sp, #-16]!','  stp x12, x13, [sp, #-16]!',
         '  stp x14, x15, [sp, #-16]!','  stp x16, x17, [sp, #-16]!','  stp x18, xzr, [sp, #-16]!']
POPALL=['  ldp x18, xzr, [sp], #16','  ldp x16, x17, [sp], #16','  ldp x14, x15, [sp], #16','  ldp x12, x13, [sp], #16',
        '  ldp x10, x11, [sp], #16','  ldp x8, x9, [sp], #16','  ldp x6, x7, [sp], #16','  ldp x4, x5, [sp], #16',
        '  ldp x2, x3, [sp], #16','  ldp x0, x1, [sp], #16','  ldp x29, x30, [sp], #16']
def ld64(reg, val):
    # movz/movk build of arbitrary 32-bit-ish constant
    parts=[]
    for sh in (0,16,32,48):
        c=(val>>sh)&0xffff
        if c==0: continue
        if not parts: parts.append(f'  movz {reg}, #{hex(c)}'+(f', lsl #{sh}' if sh else ''))
        else: parts.append(f'  movk {reg}, #{hex(c)}'+(f', lsl #{sh}' if sh else ''))
    return parts or [f'  movz {reg}, #0']

S=['.text']
# ve: vbar + green (same as v60)
S += ['.align 2', 't_ve:'] + SAVE + ['  adrp x9, vec_tbl_abs', '  add x9, x9, :lo12:vec_tbl_abs', '  msr vbar_el1, x9', '  isb'] + paint((0,255,0)) + REST + ['og_ve:','  .word 0', 'bs_ve:','  .word 0']

# B at 0x4d265d4 (ldr x4,[x19]) : pre-paint (x19, x6, x20(start), x21(level), *ptep, x30) then replay ldr
S += ['.align 2', 't_B:'] + PUSHALL + [
      '  mov x0, x19',
      '  ldr x1, [sp, #0x60]',    # orig x6 = tbl
      '  mov x2, x20',            # start
      '  mov x3, x21',            # level
      '  ldr x4, [sp, #0x90]',    # orig x0 = &ptep
      '  ldr x4, [x4]',           # *ptep
      '  mov x5, x30',
      '  bl paintvals_abs'] + POPALL + [
      '  ldr x4, [x19]',          # replay original instruction
      'bs_B:', '  .word 0']

# C at 0x4d26144 (dsb ishst after map_range returns) : dump tables, yellow
S += ['.align 2', 't_C:'] + PUSHALL + ld64('x0',0x82342150) + ['  ldr x0, [x0]'] + ld64('x1',0x82342158) + ['  ldr x1, [x1]'] + ld64('x2',0x8234a2e8) + ['  ldr x2, [x2]'] + ld64('x3',0x8234a000) + ['  ldr x3, [x3]'] + ld64('x4',0x8234b000) + ['  ldr x4, [x4]'] + ld64('x5',0x8234c000) + ['  ldr x5, [x5]'] + ['  bl paintvals_abs', '  dsb ishst'] + POPALL + [
      'bs_C:', '  .word 0']

open('probe62.S','w').write('\n'.join(S)+'\n')
subprocess.run([C+'clang','--target=aarch64-none-elf','-c','probe62.S','-o','probe62.o'],check=True)
subprocess.run([C+'ld.lld','-Ttext=0x%x'%STUB,'--defsym=vec_tbl_abs=0x3e3a000',f'--defsym=paintvals_abs=0x{PAINTVALS:x}','probe62.o','-o','probe62.elf'],check=True)
subprocess.run([C+'llvm-objcopy','-O','binary','probe62.elf','probe62.bin'],check=True)
nm=subprocess.run([C+'llvm-nm','probe62.elf'],capture_output=True,text=True).stdout
sy={p[2]:int(p[0],16) for l in nm.splitlines() if len(p:=l.split())==3}
blob=bytearray(open('probe62.bin','rb').read())
print('blob size',len(blob),'end',hex(STUB+len(blob)))
def b_e(f,t):
    d=(t-f)>>2
    assert -0x2000000<=d<0x2000000, (hex(f),hex(t))
    return 0x14000000|(d&0x3FFFFFF)
def bl_e(f,t): return 0x94000000|(((t-f)>>2)&0x3FFFFFF)
o=sy['og_ve']-STUB; blob[o:o+4]=struct.pack('<I',w32(0x4d26094))
o=sy['bs_ve']-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_ve'],0x4d26098))
o=sy['bs_B']-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_B'],0x4d265d8))
o=sy['bs_C']-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_C'],0x4d26148))
print('stubs: ve',hex(sy['t_ve']),'B',hex(sy['t_B']),'C',hex(sy['t_C']))
img=bytearray(orig)
hb=open('handler.bin','rb').read()
fo=0x3e3a000-BASE
img[fo:fo+len(hb)]=hb
fo2=STUB-BASE
img[fo2:fo2+len(blob)]=blob
for sva,tgt in [(0x4d26094,sy['t_ve']),(0x4d265d4,sy['t_B']),(0x4d26144,sy['t_C'])]:
    img[sva-BASE:sva-BASE+4]=struct.pack('<I',b_e(sva,tgt))
open('Image-probe62','wb').write(img)
print('wrote Image-probe62', len(img))
