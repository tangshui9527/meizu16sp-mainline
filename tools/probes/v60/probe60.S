.text
.align 2
t_ve:
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  adrp x9, vec_tbl_abs
  add x9, x9, :lo12:vec_tbl_abs
  msr vbar_el1, x9
  isb
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xff00, lsl #16
  movk x10, #0xff00
  movz x11, #0x9c93, lsl #16
  movk x11, #0x2a00
1: str x10, [x9], #8
  cmp x9, x11
  b.lo 1b
  msr sctlr_el1, x13
  isb
  msr nzcv, x12
  ldp x13, xzr, [sp], #16
  ldp x11, x12, [sp], #16
  ldp x9, x10, [sp], #16
og_ve:
  .word 0
bs_ve:
  .word 0
.align 2
t_P1:
  stp x29, x30, [sp, #-16]!
  stp x0, x1, [sp, #-16]!
  stp x2, x3, [sp, #-16]!
  stp x4, x5, [sp, #-16]!
  stp x6, x7, [sp, #-16]!
  stp x8, x9, [sp, #-16]!
  stp x10, x11, [sp, #-16]!
  stp x12, x13, [sp, #-16]!
  stp x14, x15, [sp, #-16]!
  stp x16, x17, [sp, #-16]!
  stp x18, xzr, [sp, #-16]!
  ldr x0, [sp, #0x98]
  ldr x1, [sp, #0x80]
  ldr x2, [sp, #0x60]
  ldr x3, [sp, #0x90]
  mov x4, x21
  ldr x5, [sp, #0x88]
  bl paintvals_abs
  ldp x18, xzr, [sp], #16
  ldp x16, x17, [sp], #16
  ldp x14, x15, [sp], #16
  ldp x12, x13, [sp], #16
  ldp x10, x11, [sp], #16
  ldp x8, x9, [sp], #16
  ldp x6, x7, [sp], #16
  ldp x4, x5, [sp], #16
  ldp x2, x3, [sp], #16
  ldp x0, x1, [sp], #16
  ldp x29, x30, [sp], #16
bl_P1:
  .word 0
bs_P1:
  .word 0
