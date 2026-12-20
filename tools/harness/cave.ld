/* Stage 0/1 hooks: the zero cave at the end of the kernel's .text. */
SECTIONS
{
	. = 0x81339000;
	.text : { *(.text.cave) *(.text) *(.rodata*) *(.data*) }
	/DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame) *(.ARM.attributes) *(.gnu.property) *(.bss) }
}
