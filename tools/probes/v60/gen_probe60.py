import struct, subprocess, re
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

S=['.text']
# ve: vbar + green
S += ['.align 2', 't_ve:'] + SAVE + ['  adrp x9, vec_tbl_abs', '  add x9, x9, :lo12:vec_tbl_abs', '  msr vbar_el1, x9', '  isb'] + paint((0,255,0)) + REST + ['og_ve:','  .word 0', 'bs_ve:','  .word 0']
# P1: pre-dump at bl __pi_map_range site (0x4d26140)
S += ['.align 2', 't_P1:',
      '  stp x29, x30, [sp, #-16]!',
      '  stp x0, x1, [sp, #-16]!',
      '  stp x2, x3, [sp, #-16]!',
      '  stp x4, x5, [sp, #-16]!',
      '  stp x6, x7, [sp, #-16]!',
      '  stp x8, x9, [sp, #-16]!',
      '  stp x10, x11, [sp, #-16]!',
      '  stp x12, x13, [sp, #-16]!',
      '  stp x14, x15, [sp, #-16]!',
      '  stp x16, x17, [sp, #-16]!',
      '  stp x18, xzr, [sp, #-16]!',
      '  ldr x0, [sp, #0x98]',   # orig x1 = fdt
      '  ldr x1, [sp, #0x80]',   # orig x2 = end
      '  ldr x2, [sp, #0x60]',   # orig x6 = tbl
      '  ldr x3, [sp, #0x90]',   # orig x0 = pte ptr
      '  mov x4, x21',
      '  ldr x5, [sp, #0x88]',   # orig x3 = pa
      '  bl paintvals_abs',
      '  ldp x18, xzr, [sp], #16',
      '  ldp x16, x17, [sp], #16',
      '  ldp x14, x15, [sp], #16',
      '  ldp x12, x13, [sp], #16',
      '  ldp x10, x11, [sp], #16',
      '  ldp x8, x9, [sp], #16',
      '  ldp x6, x7, [sp], #16',
      '  ldp x4, x5, [sp], #16',
      '  ldp x2, x3, [sp], #16',
      '  ldp x0, x1, [sp], #16',
      '  ldp x29, x30, [sp], #16',
      'bl_P1:', '  .word 0', 'bs_P1:', '  .word 0']
open('probe60.S','w').write('\n'.join(S)+'\n')
subprocess.run([C+'clang','--target=aarch64-none-elf','-c','probe60.S','-o','probe60.o'],check=True)
subprocess.run([C+'ld.lld','-Ttext=0x%x'%STUB,'--defsym=vec_tbl_abs=0x3e3a000',f'--defsym=paintvals_abs=0x{PAINTVALS:x}','probe60.o','-o','probe60.elf'],check=True)
subprocess.run([C+'llvm-objcopy','-O','binary','probe60.elf','probe60.bin'],check=True)
nm=subprocess.run([C+'llvm-nm','probe60.elf'],capture_output=True,text=True).stdout
sy={p[2]:int(p[0],16) for l in nm.splitlines() if len(p:=l.split())==3}
blob=bytearray(open('probe60.bin','rb').read())
print('blob size',len(blob),'end',hex(STUB+len(blob)))
def b_e(f,t): return 0x14000000|(((t-f)>>2)&0x3FFFFFF)
def bl_e(f,t): return 0x94000000|(((t-f)>>2)&0x3FFFFFF)
# ve relocs
o=sy['og_ve']-STUB; blob[o:o+4]=struct.pack('<I',w32(0x4d26094))
o=sy['bs_ve']-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_ve'],0x4d26094+4))
# P1 relocs
o=sy['bl_P1']-STUB; blob[o:o+4]=struct.pack('<I',bl_e(sy['bl_P1'],0x4d26510))
o=sy['bs_P1']-STUB; blob[o:o+4]=struct.pack('<I',b_e(sy['bs_P1'],0x4d26140+4))
print('ve stub',hex(sy['t_ve']),'P1 stub',hex(sy['t_P1']))
img=bytearray(orig)
hb=open('handler.bin','rb').read()
fo=0x3e3a000-BASE
img[fo:fo+len(hb)]=hb
fo2=STUB-BASE
img[fo2:fo2+len(blob)]=blob
img[0x4d26094-BASE:0x4d26094-BASE+4]=struct.pack('<I',b_e(0x4d26094,sy['t_ve']))
img[0x4d26140-BASE:0x4d26140-BASE+4]=struct.pack('<I',b_e(0x4d26140,sy['t_P1']))
open('Image-probe60','wb').write(img)
print('wrote Image-probe60', len(img))