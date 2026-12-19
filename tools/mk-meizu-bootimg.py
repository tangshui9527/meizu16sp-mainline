#!/usr/bin/env python3
"""Build a Meizu 16s Pro (m1973) boot.img with Meizu's UNCOMPRESSED_IMG kernel wrapper.

Meizu ABL expects the kernel area (starting at page 1) to be:
    b'UNCOMPRESSED_IMG' + u32le(len(Image)) + raw Image + DTBs...
and a standard v0 ANDROID! boot header with ramdisk at page-aligned offset.
Stock boot.img / working TWRP recovery.img both follow this layout.
"""
import argparse, struct, sys

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', required=True, help='uncompressed arm64 Image')
    ap.add_argument('--dtb', required=True)
    ap.add_argument('--ramdisk', required=True, help='initramfs cpio.gz')
    ap.add_argument('--cmdline', required=True)
    ap.add_argument('--os-version', type=lambda x: int(x, 0), default=0x20040138)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    image = open(a.image, 'rb').read()
    dtb = open(a.dtb, 'rb').read()
    ramdisk = open(a.ramdisk, 'rb').read()
    if image[0x38:0x3c] != b'ARMd':
        sys.exit('ERROR: --image has no ARMd magic at 0x38')
    if dtb[:4] != b'\xd0\x0d\xfe\xed':
        sys.exit('ERROR: --dtb is not a FDT')
    blob = b'UNCOMPRESSED_IMG' + struct.pack('<I', len(image)) + image + dtb
    PAGE = 4096
    hdr = struct.pack('<8s10I16s512s32s1024s',
        b'ANDROID!', len(blob), 0x8000, len(ramdisk), 0x1000000,
        0, 0xf00000, 0x100, PAGE, 0, a.os_version,
        b'm16sp-rescue', a.cmdline.encode(), b'\0'*32, b'\0'*1024)
    assert len(hdr) == 1632
    out = bytearray()
    out += hdr + b'\0' * (PAGE - len(hdr))
    out += blob + b'\0' * ((PAGE - len(blob) % PAGE) % PAGE)
    out += ramdisk + b'\0' * ((PAGE - len(ramdisk) % PAGE) % PAGE)
    open(a.out, 'wb').write(out)
    print(f'wrote {a.out}: total {len(out)} bytes, kernel blob {len(blob)}, ramdisk {len(ramdisk)}')

if __name__ == '__main__':
    main()
