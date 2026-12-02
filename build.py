#!/usr/bin/env python3
"""Build wget.exe - a tiny Win32 wget, assembled entirely in Python.

Final image: 328 bytes.

Why this layout works
---------------------
The image has a single section with VirtualAddress = 4 and PointerToRawData = 4,
so the file contents from offset 4 onwards are mapped 1:1 at the same RVA.
The PE header itself (RVA 0x40..) is therefore *inside* a section, which means
Windows will accept entry points, the import directory, IAT and strings placed
in header fields that are normally unused:

    0x004..0x039  code (DOS header field area)
    0x048..0x04E  "urlmon"
    0x04F..0x053  usage path (COFF header unused fields)
    0x060..0x067  "shell32"
    0x0C8..0x103  import descriptors (data directories 2..15)
    0x0F8..0x0FF  shell32 IAT (inside the null descriptor)
    0x102..0x127  hint/name strings (first name overlaps null descriptor)
    0x138..0x13F  urlmon IAT (section table reloc/line fields)
    0x120..0x147  section header (file ends at 0x148)

Further space is saved by:
  * SizeOfOptionalHeader = 0xC8 (NumberOfRvaAndSizes = 2; the unused
    directory area is just padding we can use);
  * DLL names without the .dll extension (the loader appends it);
  * pointing IAT entries two bytes before each name, so the hint WORD can
    live inside adjacent data; the null descriptor only needs Name == 0.

The entry point must be inside a section, hence section VA=4 and entry=4.

Program: CommandLineToArgvW(PEB->CommandLine) + URLDownloadToFileW (both
stdcall, so they clean their own arguments).  No CRT, no compiler.
Exit codes: 0 = ok, 1 = missing arguments, 2 = download failed.

Run:  python build.py [output.exe]
"""
import struct
import sys

def u32(v): return struct.pack('<I', v)
def align(v, a): return (v + a - 1) // a * a

IMAGE_BASE  = 0x400000
ENTRY       = 0x004
USAGE       = 0x04F
DESC        = 0x0C8
IAT1        = 0x0F8          # shell32 IAT (inside null descriptor)
IAT2        = 0x138          # urlmon IAT
STR1        = 0x102          # "CommandLineToArgvW"
STR2        = 0x115          # "URLDownloadToFileW"
STR_SHELL32 = 0x060          # "shell32"
STR_URLMON  = 0x048          # "urlmon"
S_OPT       = 0x0C8          # SizeOfOptionalHeader

class TinyPE:
    def __init__(self, *, e_lfanew=0x40, section_va=4, file_align=4,
                 sect_align=4, image_size=0x160, size_of_optional=S_OPT):
        self.e_lfanew = e_lfanew
        self.section_va = section_va
        self.file_align = file_align
        self.sect_align = sect_align
        self.size_of_optional = size_of_optional
        self.img = bytearray(image_size)
        self.patches = []
        self.dirs = {}

    def put(self, rva, data, why=''):
        data = bytes(data)
        if rva < self.section_va:
            raise ValueError(f'{why}: RVA 0x{rva:x} is not in the section')
        if rva + len(data) > len(self.img):
            self.img.extend(b'\0' * (rva + len(data) - len(self.img)))
        self.patches.append((rva, data, why))

    def build(self, entry):
        final = self.e_lfanew + 24 + self.size_of_optional + 40
        for rva, data, _ in self.patches:
            final = max(final, rva + len(data))
        raw_size = align(final - self.section_va, self.file_align)
        size_of_image = align(final, self.sect_align)

        img = bytearray(final)
        img[0:2] = b'MZ'
        img[0x3C:0x40] = u32(self.e_lfanew)
        o = self.e_lfanew
        img[o:o+4] = b'PE\0\0'
        img[o+4:o+24] = struct.pack('<HHIIIHH', 0x14C, 1, 0, 0, 0,
                                    self.size_of_optional, 0x010F)

        opt = bytearray(self.size_of_optional)
        struct.pack_into('<HBB',    opt, 0x00, 0x10B, 0, 0)
        struct.pack_into('<I',      opt, 0x04, raw_size)          # SizeOfCode
        struct.pack_into('<II',     opt, 0x10, entry, self.section_va)
        struct.pack_into('<I',      opt, 0x1C, IMAGE_BASE)
        struct.pack_into('<II',     opt, 0x20, self.sect_align, self.file_align)
        struct.pack_into('<HHHHHH', opt, 0x28, 4, 0, 0, 0, 4, 0)
        struct.pack_into('<III',    opt, 0x38, size_of_image, self.section_va, 0)
        struct.pack_into('<HH',     opt, 0x44, 3, 0)              # console
        struct.pack_into('<IIII',   opt, 0x48, 0x100000, 0x1000, 0x100000, 0x1000)
        struct.pack_into('<II',     opt, 0x58, 0, max(self.dirs, default=-1) + 1)
        for idx, (rva, size) in self.dirs.items():
            struct.pack_into('<II', opt, 0x60 + idx * 8, rva, size)
        img[o+24:o+24+self.size_of_optional] = opt

        s = o + 24 + self.size_of_optional
        img[s:s+40] = struct.pack('<8sIIIIIIHHI', b'.text\0\0\0',
                                  final - self.section_va, self.section_va,
                                  raw_size, self.section_va, 0, 0, 0, 0, 0x60000020)
        # Patches last: they intentionally overwrite unused header fields.
        for rva, data, why in self.patches:
            img[rva:rva+len(data)] = data
        img.extend(b'\0' * max(0, self.section_va + raw_size - len(img)))
        return bytes(img)

def wget_binary():
    pe = TinyPE(size_of_optional=S_OPT)

    # Import descriptors.  Names are extensionless: the loader appends .dll.
    # shell32's IAT is parked inside the terminating (null) descriptor: only
    # its Name field has to stay zero, ForwarderChain/FirstThunk are reusable.
    desc = (u32(0) + u32(0) + u32(0) + u32(STR_SHELL32) + u32(IAT1) +
            u32(0) + u32(0) + u32(0) + u32(STR_URLMON)  + u32(IAT2) +
            b'\0' * 20)
    pe.put(DESC, desc, 'import descriptors')
    pe.dirs[1] = (DESC, len(desc))

    # IAT values point two bytes before each name.  The loader reads (and
    # ignores) a hint WORD there: for shell32 it overlaps the null descriptor's
    # FirstThunk, for urlmon the last character and NUL of the first name.
    pe.put(IAT1, u32(STR1 - 2) + u32(0), 'IAT shell32')
    pe.put(IAT2, u32(STR2 - 2) + u32(0), 'IAT urlmon')
    pe.put(STR1, b'CommandLineToArgvW\0', 'name CommandLineToArgvW')
    pe.put(STR2, b'URLDownloadToFileW\0', 'name URLDownloadToFileW')
    pe.put(STR_SHELL32, b'shell32\0', 'dll shell32')
    pe.put(STR_URLMON, b'urlmon\0', 'dll urlmon')
    pe.put(USAGE, b'\x6a\x01\x58\x59\xc3', 'usage')  # push 1; pop eax; pop ecx; ret

    c = bytearray()
    # ---- 0x004: PEB -> ProcessParameters -> CommandLine.Buffer ----
    c += b'\x64\xa1\x30\x00\x00\x00'      # mov eax, fs:[0x30]
    c += b'\x8b\x40\x10'                  # mov eax,[eax+0x10]
    c += b'\x8b\x40\x44'                  # mov eax,[eax+0x44]   (CommandLine.Buffer, WCHAR*)
    # ---- CommandLineToArgvW(cmdline, &argc), stdcall - incoming stack has the
    # return address; reserve room for argc with one push.
    c += b'\x50'                          # push eax ; argc slot
    c += b'\x54'                          # push esp ; &argc
    c += b'\x50'                          # push eax ; cmdline
    c += b'\xff\x15' + u32(IMAGE_BASE + IAT1)       # call [CommandLineToArgvW]
    c += b'\x83\x3c\x24\x03'             # cmp dword [esp],3   (argc)
    jl_pos = len(c)
    c += b'\x7c\x00'                      # jl usage (patched below)
    c += b'\x8b\x50\x08'                  # mov edx,[eax+8]  ; argv[2]
    c += b'\x8b\x40\x04'                  # mov eax,[eax+4]  ; argv[1]
    # ---- URLDownloadToFileW(0, url, file, 0, 0), stdcall - ---
    c += b'\x6a\x00'                      # push 0   ; lpfnCB
    c += b'\x6a\x00'                      # push 0   ; dwReserved
    c += b'\x52'                          # push edx ; file
    c += b'\x50'                          # push eax ; url
    c += b'\x6a\x00'                      # push 0   ; pCaller
    c += b'\xff\x15' + u32(IMAGE_BASE + IAT2)         # call [URLDownloadToFileW]
    # ---- HRESULT -> 0 / 2, drop the argc slot, return to loader ----
    c += b'\xc1\xe8\x1f'                  # shr eax,31
    c += b'\x01\xc0'                      # add eax,eax
    c += b'\x59'                          # pop ecx  (drop argc slot)
    c += b'\xc3'                          # ret
    assert ENTRY + len(c) <= 0x3C, hex(ENTRY + len(c))

    usage = b'\x6a\x01'                   # push 1
    usage += b'\x58'                      # pop eax
    usage += b'\x59'                      # pop ecx  (drop argc slot)
    usage += b'\xc3'                      # ret
    c[jl_pos + 1] = USAGE - (ENTRY + jl_pos + 2)

    pe.put(ENTRY, c, 'code')
    pe.put(USAGE, usage, 'usage')
    return pe.build(ENTRY)

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else 'wget.exe'
    data = wget_binary()
    with open(out, 'wb') as f:
        f.write(data)
    print(f'{out}: {len(data)} bytes')

if __name__ == '__main__':
    main()
