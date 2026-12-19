.text
.align 2
t_ms:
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
og_ms:
  .word 0
bs_ms:
  .word 0
.align 2
t_A:
  stp x29, x30, [sp, #-16]!
bl_A:
  .word 0
  ldp x29, x30, [sp], #16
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
bs_A:
  .word 0
.align 2
t_C:
  stp x29, x30, [sp, #-16]!
bl_C:
  .word 0
  ldp x29, x30, [sp], #16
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
bs_C:
  .word 0
.align 2
t_D:
  stp x29, x30, [sp, #-16]!
bl_D:
  .word 0
  ldp x29, x30, [sp], #16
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
bs_D:
  .word 0
.align 2
t_P1:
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
og_P1:
  .word 0
bs_P1:
  .word 0
.align 2
t_P2:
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
og_P2:
  .word 0
bs_P2:
  .word 0
.align 2
t_P3:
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
og_P3:
  .word 0
bs_P3:
  .word 0
