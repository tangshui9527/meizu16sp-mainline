ENTRY(handler)
SECTIONS
{
  . = 0x3e3a000;
  .vec : { *(.vec) }
  . = 0x3e3a800;
  .text : { *(.text*) *(.rodata*) *(.data*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
