#!/usr/bin/env python3
"""Build wget.exe - a 347-byte Win32 wget for Win7 and Win11.

The image is a single-section PE32.  Win7 rejects low-alignments, so the file
uses FileAlignment=0x200 / SectionAlignment=0x1000 and the tiny-PE raw-pointer
trick:

  * e_lfanew=0x20 folds the NT headers into the DOS header;
  * PointerToRawData=0x40 is rounded down to 0 by the loader, so the whole
    file is mapped into the section;
  * SizeOfRawData = file_size - 0x40 is extended back to the end of the file;
  * SizeOfHeaders = file_size, so the section also covers the PE header.

SizeOfOptionalHeader is 0xB0; the section table starts at 0xE8 and overlaps the
null import descriptor.  The import descriptors start at 0xA4 (right after the
import data-directory entry), IAT1 lives in the shell32 descriptor, IAT2 in the
section-table reloc/line fields, and IAT3 in DataDirectory[0].

Code, three named imports (shell32/urlmon/kernel32), IATs and all names fit in
0x15B bytes.  NumberOfRvaAndSizes=2 prevents the loader from interpreting the
import-descriptor bytes as other data directories.  ExitProcess is called
after URLDownloadToFileW: on Win7 a urlmon worker can keep the process alive
if the entry point simply returns.

No CRT, no compiler, no ordinal imports.

Run:  python build.py [output.exe]
"""
import struct
import sys

IMAGE_BASE = 0x400000

def u32(v): return struct.pack('<I', v)

def wget_binary():
    B = IMAGE_BASE
    E, S = 0x20, 0xB0
    CODE, USAGE, USAGE_OFF, SIZE = 0x1110, 0x10E4, 0xE4, 0x15B
    img = bytearray(SIZE)
    img[0:2] = b'MZ'
    img[0x3C:0x40] = u32(E)
    img[E:E+4] = b'PE\0\0'
    img[E+4:E+24] = struct.pack('<HHIIIHH', 0x14C, 1, 0, 0, 0, S, 0x010F)

    opt = bytearray(S)
    struct.pack_into('<HBB', opt, 0, 0x10B, 0, 0)
    struct.pack_into('<I', opt, 4, E)                 # SizeOfCode == e_lfanew
    struct.pack_into('<II', opt, 0x10, CODE, 0x1000)
    struct.pack_into('<I', opt, 0x18, 0)
    struct.pack_into('<I', opt, 0x1C, B)
    struct.pack_into('<II', opt, 0x20, 0x1000, 0x200)
    struct.pack_into('<HHHHHH', opt, 0x28, 4, 0, 0, 0, 4, 0)
    struct.pack_into('<III', opt, 0x38, 0x1000 + SIZE, SIZE, 0)
    struct.pack_into('<HH', opt, 0x44, 3, 0)
    struct.pack_into('<IIII', opt, 0x48, 0x100000, 0x1000, 0x100000, 0x1000)
    struct.pack_into('<II', opt, 0x58, 0, 2)
    struct.pack_into('<II', opt, 0x68, 0x10A4, 80)
    img[E+24:E+24+S] = opt

    # Descriptors first; the section table below overwrites the null tail.
    desc = (u32(0) * 3 + u32(0x104C) + u32(0x10A8) +
            u32(0) * 3 + u32(0x1040) + u32(0x1100) +
            u32(0) * 3 + u32(0x1015) + u32(0x1098) +
            b'\0' * 20)
    img[0xA4:0xA4+80] = desc

    t = E + 24 + S
    img[t:t+40] = struct.pack('<8sIIIIIIHHI', bytes(8), SIZE, 0x1000,
                              SIZE - 0x40, 0x40, 0x1100, 0x1104, 0, 0, 0x60000020)

    img[USAGE_OFF:USAGE_OFF+8] = b'\x6a\x01' + b'\xff\x15' + u32(B + 0x1098)

    img[0x02:0x15] = b'CommandLineToArgvW\0'
    img[0x15:0x1E] = b'kernel32\0'
    img[0x28:0x34] = b'ExitProcess\0'
    img[0x40:0x47] = b'urlmon\0'
    img[0x4C:0x54] = b'shell32\0'
    img[0x148:0x15B] = b'URLDownloadToFileW\0'

    img[0xA8:0xB0] = u32(0x1000) + u32(0)
    img[0x100:0x108] = u32(0x1146) + u32(0)
    img[0x98:0xA0] = u32(0x1026) + u32(0)

    c = bytearray()
    c += b'\x64\xa1\x30\x00\x00\x00'
    c += b'\x8b\x40\x10'
    c += b'\x8b\x40\x44'
    c += b'\x50\x54\x50'
    c += b'\xff\x15' + u32(B + 0x10A8)
    c += b'\x80\x3c\x24\x03'
    jl = len(c)
    c += b'\x7c\x00'
    c += b'\x31\xc9'
    c += b'\x51\x51'
    c += b'\xff\x70\x08'
    c += b'\xff\x70\x04'
    c += b'\x51'
    c += b'\xff\x15' + u32(B + 0x1100)
    c += b'\xc1\xe8\x1f\x01\xc0'
    c += b'\x50'
    c += b'\xff\x15' + u32(B + 0x1098)
    assert len(c) == 56, len(c)
    c[jl + 1] = (USAGE - (CODE + jl + 2)) & 0xFF
    img[0x110:0x110+len(c)] = c
    return bytes(img)

def main():
    args = sys.argv[1:]
    unknown = [a for a in args if a.startswith('--')]
    if unknown:
        print(f'unknown option: {unknown[0]}', file=sys.stderr)
        sys.exit(2)
    out = args[0] if args else 'wget.exe'
    data = wget_binary()
    with open(out, 'wb') as f:
        f.write(data)
    print(f'{out}: {len(data)} bytes')

if __name__ == '__main__':
    main()
