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
.align 2
t_s1:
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
og_s1:
  .word 0
bs_s1:
  .word 0
.align 2
t_s2:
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
og_s2:
  .word 0
bs_s2:
  .word 0
.align 2
t_D:
  stp x29, x30, [sp, #-16]!
bl_D:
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
bs_D:
  .word 0
.align 2
t_E:
  stp x29, x30, [sp, #-16]!
bl_E:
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
bs_E:
  .word 0
.align 2
t_F:
  stp x29, x30, [sp, #-16]!
bl_F:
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
bs_F:
  .word 0
.align 2
t_G:
  stp x29, x30, [sp, #-16]!
bl_G:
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
bs_G:
  .word 0
.align 2
t_late:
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
og_late:
  .word 0
bs_late:
  .word 0
