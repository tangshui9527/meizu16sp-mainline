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
t_L1:
  stp x29, x30, [sp, #-16]!
bl_L1:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xffff, lsl #16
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
bs_L1:
  .word 0
.align 2
t_L2:
  stp x29, x30, [sp, #-16]!
bl_L2:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xff00, lsl #16
  movk x10, #0xffff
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
bs_L2:
  .word 0
.align 2
t_L3:
  stp x29, x30, [sp, #-16]!
bl_L3:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xffff, lsl #16
  movk x10, #0xff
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
bs_L3:
  .word 0
.align 2
t_L4:
  stp x29, x30, [sp, #-16]!
bl_L4:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xff00, lsl #16
  movk x10, #0x80ff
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
bs_L4:
  .word 0
.align 2
t_L5:
  stp x29, x30, [sp, #-16]!
bl_L5:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xffff, lsl #16
  movk x10, #0x80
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
bs_L5:
  .word 0
.align 2
t_C:
  stp x29, x30, [sp, #-16]!
bl_C:
  .word 0
  ldp x29, x30, [sp], #16
  stp x9, x10, [sp, #-16]!
  stp x11, x12, [sp, #-16]!
  stp x13, xzr, [sp, #-16]!
  mrs x12, nzcv
  mrs x13, sctlr_el1
  bic x9, x13, #1
  msr sctlr_el1, x9
  isb
  movz x9, #0x9c00, lsl #16
  movz x10, #0xffff, lsl #16
  movk x10, #0x0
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
bs_C:
  .word 0
