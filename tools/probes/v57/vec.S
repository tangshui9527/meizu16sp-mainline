.section .vec, "ax"
.align 11
.global vec_table
vec_table:
    .rept 16
    b handler
    .space 124, 0
    .endr
