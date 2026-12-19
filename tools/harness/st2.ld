/* Stage 2: fixed address inside the ramoops reserved area. No BSS. */
ENTRY(st2_main)
SECTIONS
{
	. = 0x9f840000;
	.vectors : { KEEP(*(.vectors)) }
	. = 0x9f840800;
	.handoff : { *(.text.st2h) }
	. = 0x9f841000;
	.text : { *(.text.st2) *(.text) *(.text.*) }
	.rodata : { *(.rodata) *(.rodata.*) }
	.data : { *(.data) *(.data.*) }
	/DISCARD/ : { *(.comment) *(.note.*) *(.eh_frame) *(.ARM.attributes) *(.gnu.property) *(.bss) }
}
