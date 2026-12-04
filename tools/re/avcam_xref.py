#!/usr/bin/env python3
"""Cross-reference helper for the av-cam.bin ARM Thumb-2 RTOS firmware image.

Read-only: the image is read once and never written. No USB or camera access.

Addresses are virtual: vaddr = --base + file offset (default base 0, so
vaddr == file offset). Numbers are hex, with or without a 0x prefix. Output
addresses are vaddrs printed as 8 hex digits; ptrref prints file offsets.

Examples (run from the project root):

  .venv/bin/python -B tools/re/avcam_xref.py dis 0x16b1c 0x20
  .venv/bin/python -B tools/re/avcam_xref.py func 0x16b1c
  .venv/bin/python -B tools/re/avcam_xref.py callers 0x63475c
  .venv/bin/python -B tools/re/avcam_xref.py strref SA_PARAM_ASPECT_RATIO_SET_FIELD
  .venv/bin/python -B tools/re/avcam_xref.py strref 0x993bc4
  .venv/bin/python -B tools/re/avcam_xref.py ptrref 0x16994
  .venv/bin/python -B tools/re/avcam_xref.py fieldref 0x14 --start 0x16000 --end 0x18000

Every subcommand accepts --bin PATH (default: firmware/system/av-cam.bin) and
--base HEX.

Reference patterns used by strref/ptrref:
  (a) ldr rX, [pc, #imm] whose literal == target (absolute).
  (b) ldr rX, [pc, #imm] followed within 4 instructions by add rX, pc, where
      literal + (address_of_add + 4) == target (position independent).
"""

import argparse
import re
import struct
import sys

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_V8, Cs

DEFAULT_BIN = "/home/vboxuser/文件/Sony/a7r3-flash-mods/firmware/system/av-cam.bin"
FUNC_SCAN_LIMIT = 0x2000
STRING_SCAN_LIMIT = 4096
ADDR_MASK = 0xFFFFFFFF
BRANCH_MNEMONICS = ("bl", "blx", "b", "b.w")
MEM_MNEMONIC_PREFIXES = ("ldr", "str")

# 32-bit load/store, imm12 form (hw1 = 1111 1000 1xxx Rn): LDR/STR/LDRH/STRH/LDRB/STRB.
T3_IMM12 = {0xF8D0, 0xF8C0, 0xF8B0, 0xF8A0, 0xF890, 0xF880}
# 32-bit load/store, imm8 form (hw1 = 1111 1000 0xxx Rn, hw2 = Rt 1 P U W imm8).
T4_IMM8 = {0xF850, 0xF840, 0xF830, 0xF820, 0xF810, 0xF800}

_cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_V8)


class Image:
    """The firmware bytes plus their load base. vaddr = base + file offset."""

    def __init__(self, path, base):
        with open(path, "rb") as f:
            self.data = f.read()
        self.size = len(self.data)
        self.base = base

    def off(self, va):
        return va - self.base

    def va(self, off):
        return off + self.base

    def in_image(self, off, n=2):
        return 0 <= off and off + n <= self.size

    def hw(self, off):
        """Little-endian halfword at file offset off."""
        return self.data[off] | (self.data[off + 1] << 8)

    def word(self, off):
        return struct.unpack_from("<I", self.data, off)[0]


def parse_hex(text):
    try:
        return int(text, 16)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a hex number, got {text!r}")


def thumb_size(h1):
    """Byte size of a Thumb instruction given its first halfword."""
    return 4 if (h1 >> 11) in (0b11101, 0b11110, 0b11111) else 2


def disasm_at(img, va):
    """Decode the instruction at vaddr va. Returns (size, mnemonic, op_str) or None."""
    off = img.off(va)
    if not img.in_image(off):
        return None
    for _addr, size, mnem, ops in _cs.disasm_lite(img.data[off:off + 4], va, 1):
        return size, mnem, ops
    return None


def format_insn(img, va, size, mnem, ops):
    """Line in the form '%08x  %-8s %s %s': address, raw bytes hex, mnemonic, operands."""
    off = img.off(va)
    raw = img.data[off:off + size].hex()
    return f"{va:08x}  {raw:<8s} {mnem} {ops}".rstrip()


def insn_text(img, va):
    """Return (formatted line, size) for the instruction at va.

    Undecodable halfwords are shown as .short so that scans can keep going.
    """
    d = disasm_at(img, va)
    if d is None:
        off = img.off(va)
        return f"{va:08x}  {img.data[off:off + 2].hex():<8s} .short 0x{img.hw(off):04x}", 2
    return format_insn(img, va, *d), d[0]


def branch_target(ops):
    """Parse the immediate target from a capstone op_str such as '#0x63475c'."""
    m = re.fullmatch(r"#0x([0-9a-fA-F]+)", ops.strip())
    return int(m.group(1), 16) if m else None


def find_all(data, needle):
    out = []
    pos = data.find(needle)
    while pos >= 0:
        out.append(pos)
        pos = data.find(needle, pos + 1)
    return out


def find_aligned_words(img, value):
    """File offsets of 4-byte-aligned (vaddr) little-endian words equal to value."""
    pat = struct.pack("<I", value & ADDR_MASK)
    out = []
    pos = img.data.find(pat)
    while pos >= 0:
        if img.va(pos) % 4 == 0:
            out.append(pos)
        pos = img.data.find(pat, pos + 1)
    return out


def cstring_bounds(data, pos):
    """File offsets (start, end) of the NUL-delimited string containing pos."""
    lo = max(0, pos - STRING_SCAN_LIMIT)
    k = data.rfind(b"\x00", lo, pos)
    start = k + 1 if k >= 0 else lo
    end = data.find(b"\x00", pos, pos + STRING_SCAN_LIMIT)
    if end < 0:
        end = pos + STRING_SCAN_LIMIT
    return start, end


def iter_call_sites(img):
    """Yield (va, mnemonic, op_str) for every bl/blx/b.w with an immediate target.

    Pre-filter on raw halfwords: hw1 = 11110xxxxxxxxxxx (0xF000-0xF7FF) and hw2
    bits 15,14,12 matching BL (0xD000), BLX (0xC000) or B.W (0x9000). Only the
    survivors are decoded by capstone. Every even file offset is considered.
    """
    data = img.data
    hi = data[1::2]  # hi[i] is the high byte of the halfword at offset 2*i
    for m in re.finditer(rb"[\xf0-\xf7]", hi):
        off = 2 * m.start()
        if off + 4 > img.size:
            break
        if (data[off + 3] & 0xD0) not in (0x90, 0xC0, 0xD0):
            continue
        va = img.va(off)
        d = disasm_at(img, va)
        if d is None or d[0] != 4 or d[1] not in BRANCH_MNEMONICS:
            continue
        yield va, d[1], d[2]


def add_pc_rdn(h):
    """If halfword h is 'add rdn, pc' (ADD register T2 with Rm=PC), return rdn, else None."""
    if (h & 0xFF78) != 0x4478:
        return None
    return ((h >> 4) & 0x8) | (h & 0x7)


def iter_ldr_literals(img):
    """Yield (va, size, rt, literal_va) for Thumb ldr-literal instructions.

    T1 (16-bit): 01001 Rt imm8. T2 (32-bit): 1111 1000 U101 1111 | Rt imm12.
    """
    data = img.data
    size = img.size
    hi = data[1::2]
    for m in re.finditer(rb"[\x48-\x4f\xf8]", hi):
        off = 2 * m.start()
        va = img.va(off)
        h1 = img.hw(off)
        if (h1 & 0xF800) == 0x4800:
            rt = (h1 >> 8) & 0x7
            lit = ((va + 4) & ~3) + ((h1 & 0xFF) << 2)
            yield va, 2, rt, lit
        elif (h1 & 0xFF7F) == 0xF85F and off + 4 <= size:
            h2 = img.hw(off + 2)
            imm = h2 & 0xFFF
            lit = ((va + 4) & ~3) + (imm if h1 & 0x80 else -imm)
            yield va, 4, h2 >> 12, lit


def _pc_add_follows(img, pos, p, rt):
    """Return k (1..4) if the k-th instruction after pos is 'add rt, pc' at p, else None."""
    for k in range(1, 5):
        off = img.off(pos)
        if not img.in_image(off):
            return None
        if pos == p:
            return k if add_pc_rdn(img.hw(off)) == rt else None
        pos += thumb_size(img.hw(off))
    return None


def find_literal_refs(img, target):
    """ldr-literal references to vaddr target.

    Returns a list of (ldr_va, pattern, extra); extra is (add_va, k) for pattern b.
    """
    target &= ADDR_MASK
    refs = []
    for va, sz, rt, lit in iter_ldr_literals(img):
        loff = img.off(lit)
        if not img.in_image(loff, 4):
            continue
        val = img.word(loff)
        if val == target:
            refs.append((va, "a", None))
        add_va = (target - val - 4) & ADDR_MASK
        delta = add_va - (va + sz)
        if 0 <= delta <= 12:
            k = _pc_add_follows(img, va + sz, add_va, rt)
            if k is not None:
                refs.append((va, "b", (add_va, k)))
    return refs


def print_refs(img, target):
    """Print the ldr-literal references to vaddr target. Returns the count."""
    refs = find_literal_refs(img, target)
    for va, pattern, extra in refs:
        text, _ = insn_text(img, va)
        if pattern == "a":
            note = f"[pattern a: literal == 0x{target:08x}]"
        else:
            add_va, k = extra
            note = f"[pattern b: add at 0x{add_va:08x}, {k} insn after ldr]"
        print(f"{text}   {note}")
    return len(refs)


def cmd_dis(img, start, length):
    va = start & ~1
    end = start + length
    if not img.in_image(img.off(va)):
        sys.exit(f"0x{va:08x} is outside the image")
    while va < end and img.in_image(img.off(va)):
        text, size = insn_text(img, va)
        print(text)
        va += size


def cmd_callers(img, target):
    target &= ~1
    hits = []
    for va, _mnem, ops in iter_call_sites(img):
        if branch_target(ops) == target:
            hits.append(va)
    for va in hits:
        print(insn_text(img, va)[0])
    print(f"{len(hits)} call site(s) to 0x{target:08x}")


def cmd_strref(img, arg):
    if arg[:2].lower() == "0x":
        target = parse_hex(arg)
        print(f"refs to 0x{target:08x}")
        print(f"{print_refs(img, target)} reference(s)")
        return
    try:
        needle = arg.encode("ascii")
    except UnicodeEncodeError:
        sys.exit("text argument must be ASCII (or pass a 0x address)")
    occurrences = find_all(img.data, needle)
    if not occurrences:
        print(f"'{arg}' not found in image")
        return
    seen = set()
    total = 0
    for pos in occurrences:
        s, e = cstring_bounds(img.data, pos)
        va = img.va(s)
        if va in seen:
            continue
        seen.add(va)
        text = img.data[s:e].decode("latin-1")
        print(f"string at 0x{va:08x}: {text!r}")
        total += print_refs(img, va)
    print(f"{len(seen)} string(s), {total} reference(s)")


def cmd_ptrref(img, addr):
    print(f"refs to 0x{addr:08x}")
    print(f"{print_refs(img, addr)} ldr-literal reference(s)")
    for value, label in ((addr & ADDR_MASK, "data word"), ((addr | 1) & ADDR_MASK, "thumb fn ptr")):
        offs = find_aligned_words(img, value)
        for off in offs:
            print(f"{label} 0x{value:08x} at file offset 0x{off:08x} (vaddr 0x{img.va(off):08x})")
        print(f"{len(offs)} {label}(s) == 0x{value:08x}")


def cmd_func(img, addr):
    va = addr & ~1
    off = img.off(va)
    if not img.in_image(off):
        sys.exit(f"0x{va:08x} is outside the image")
    for o in range(off, max(-1, off - FUNC_SCAN_LIMIT), -2):
        if not img.in_image(o):
            continue
        h1 = img.hw(o)
        is_push = (h1 & 0xFE00) == 0xB400 and (h1 & 0x0100) != 0  # push {..., lr}
        if not is_push and h1 == 0xE92D and img.in_image(o, 4):
            is_push = (img.hw(o + 2) & 0x4000) != 0  # push.w {..., lr}
        if is_push:
            text, _ = insn_text(img, img.va(o))
            print(f"{text}   [function start, 0x{off - o:x} bytes before 0x{va:08x}]")
            return
    sys.exit(f"no push {{..., lr}} within 0x{FUNC_SCAN_LIMIT:x} bytes before 0x{va:08x}")


def mem_imm_offset(img, off):
    """Signed immediate byte offset of the load/store at file offset off, or None.

    Covers 16-bit LDR/STR (imm5 and SP-relative), LDRB/STRB, LDRH/STRH and the
    32-bit imm12 (T2/T3) and imm8 offset-addressing (T4, P=1 W=0) forms.
    """
    h1 = img.hw(off)
    top5 = h1 >> 11
    if top5 in (0b01100, 0b01101):  # STR / LDR imm5, scaled by 4
        return ((h1 >> 6) & 0x1F) << 2
    if top5 in (0b01110, 0b01111):  # STRB / LDRB imm5
        return (h1 >> 6) & 0x1F
    if top5 in (0b10000, 0b10001):  # STRH / LDRH imm5, scaled by 2
        return ((h1 >> 6) & 0x1F) << 1
    if top5 in (0b10010, 0b10011):  # STR / LDR SP-relative imm8, scaled by 4
        return (h1 & 0xFF) << 2
    if (h1 & 0xFF00) == 0xF800 and img.in_image(off, 4) and (h1 & 0xF) != 0xF:
        h2 = img.hw(off + 2)
        group = h1 & 0xFFF0
        if group in T3_IMM12:
            return h2 & 0xFFF
        if group in T4_IMM8 and (h2 >> 11) & 1 and (h2 >> 10) & 1 and ((h2 >> 8) & 1) == 0:
            imm8 = h2 & 0xFF
            return imm8 if (h2 >> 9) & 1 else -imm8
    return None


def cmd_fieldref(img, offset, start, end):
    data = img.data
    lo = max(0, img.off(start))
    hi_lim = min(img.size, img.off(end))
    lo += lo & 1  # halfword-aligned file offsets only
    hibytes = data[lo + 1:hi_lim:2]
    count = 0
    for m in re.finditer(rb"[\x60-\x9f\xf8]", hibytes):
        off = lo + 2 * m.start()
        if mem_imm_offset(img, off) != offset:
            continue
        va = img.va(off)
        d = disasm_at(img, va)
        if d is None or not d[1].startswith(MEM_MNEMONIC_PREFIXES):
            continue
        print(format_insn(img, va, *d))
        count += 1
    print(f"{count} load/store(s) with immediate offset {offset:#x}")


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--bin", default=DEFAULT_BIN, help="firmware image (default: av-cam.bin)")
    common.add_argument("--base", type=parse_hex, default=0,
                        help="load address of file offset 0, hex (default 0)")

    parser = argparse.ArgumentParser(
        description="Cross-reference helper for the av-cam.bin Thumb-2 image.",
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("dis", parents=[common], help="disassemble LEN bytes starting at START")
    p.add_argument("start", type=parse_hex)
    p.add_argument("length", type=parse_hex)

    p = sub.add_parser("callers", parents=[common], help="list bl/blx/b.w sites targeting TARGET")
    p.add_argument("target", type=parse_hex)

    p = sub.add_parser("strref", parents=[common],
                       help="code referencing an ASCII substring, or a 0x address")
    p.add_argument("text", help="ASCII substring, or a 0x address")

    p = sub.add_parser("ptrref", parents=[common], help="code and data words referencing ADDR")
    p.add_argument("addr", type=parse_hex)

    p = sub.add_parser("func", parents=[common], help="nearest preceding push {..., lr} before ADDR")
    p.add_argument("addr", type=parse_hex)

    p = sub.add_parser("fieldref", parents=[common],
                       help="load/store instructions with immediate offset OFFSET")
    p.add_argument("offset", type=parse_hex)
    p.add_argument("--start", type=parse_hex, default=None,
                   help="first vaddr to scan (default: image start)")
    p.add_argument("--end", type=parse_hex, default=None,
                   help="vaddr to stop at, exclusive (default: image end)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    img = Image(args.bin, args.base)
    if args.cmd == "dis":
        cmd_dis(img, args.start, args.length)
    elif args.cmd == "callers":
        cmd_callers(img, args.target)
    elif args.cmd == "strref":
        cmd_strref(img, args.text)
    elif args.cmd == "ptrref":
        cmd_ptrref(img, args.addr)
    elif args.cmd == "func":
        cmd_func(img, args.addr)
    elif args.cmd == "fieldref":
        start = img.va(0) if args.start is None else args.start
        end = img.va(img.size) if args.end is None else args.end
        cmd_fieldref(img, args.offset, start, end)


if __name__ == "__main__":
    main()
