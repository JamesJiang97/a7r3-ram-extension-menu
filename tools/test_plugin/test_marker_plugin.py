#!/usr/bin/env python3
"""Offline test for tools/test_plugin/a7r3_marker_plugin.c. No camera, no flash.

1. Build build/a7r3_marker_plugin.so with the repo's freestanding flags (clang + lld).
2. The real a7r3_loader_check_plugin() (src/loader/a7r3_loader_check.c, built as a host .so and called
   through ctypes) must accept the file: ARM ELF32 ET_DYN, 4096..512 KiB.
3. No DT_NEEDED and no undefined symbols, so dlopen(RTLD_NOW) can succeed.
4. Emulate the constructor (unicorn, ARM mode). The only syscalls must be
   open(/tmp_bt/a7r3_plugin_ran.txt, O_WRONLY|O_CREAT|O_TRUNC, 0644), write(fd, marker), close(fd).
   When open fails, the constructor must stop after open.

Usage: python3 -I tools/test_plugin/test_marker_plugin.py   (needs clang, ld.lld, llvm-nm, cc, unicorn)
"""
import ctypes
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_INTR, UC_MODE_ARM, UC_PROT_ALL, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R7,
    UC_ARM_REG_SP,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SRC = HERE / "a7r3_marker_plugin.c"
OUT = REPO / "build" / "a7r3_marker_plugin.so"
CHECK_SRC = REPO / "src" / "loader" / "a7r3_loader_check.c"
CHECK_INC = REPO / "src" / "loader"

MARKER_PATH = b"/tmp_bt/a7r3_plugin_ran.txt"
MARKER_TEXT = b"A7R3_MARKER_PLUGIN_RAN\n"
O_FLAGS = 0x0001 | 0x0040 | 0x0200  # O_WRONLY | O_CREAT | O_TRUNC on ARM Linux
MIN_LEN, MAX_LEN = 4096, 512 * 1024

EMU_BASE = 0x40000000
EMU_STACK = 0x70000000
EMU_SENT = 0x7F000000  # the constructor returns here; emulation stops on reaching it

DT_NEEDED, DT_REL, DT_RELSZ, DT_INIT_ARRAY, DT_INIT_ARRAYSZ = 1, 17, 18, 25, 27
R_ARM_RELATIVE = 23


def build() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "clang",
        "--target=arm-linux-gnueabi",
        "-march=armv7-a",
        "-mfloat-abi=soft",
        "-shared",
        "-fPIC",
        "-O2",
        "-fuse-ld=lld",
        "-nostdlib",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-exceptions",
        "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables",
        "-fvisibility=hidden",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wl,-z,now",
        "-o",
        str(OUT),
        str(SRC),
    ]
    subprocess.run(cmd, check=True)


def loader_accepts(data: bytes, tmp: Path) -> int:
    so = tmp / "libcheck.so"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-std=gnu99", "-Wall", "-Wextra", "-I", str(CHECK_INC),
         "-o", str(so), str(CHECK_SRC)],
        check=True,
    )
    lib = ctypes.CDLL(str(so))
    fn = lib.a7r3_loader_check_plugin
    fn.restype = ctypes.c_int
    fn.argtypes = [ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    return fn(data, len(data), MIN_LEN, MAX_LEN)


def u16(b: bytes, o: int) -> int:
    return struct.unpack_from("<H", b, o)[0]


def u32(b: bytes, o: int) -> int:
    return struct.unpack_from("<I", b, o)[0]


def load_image(elf: bytes):
    """Map PT_LOAD segments at vaddr, apply R_ARM_RELATIVE relocations, return (image, init_array)."""
    if elf[:4] != b"\x7fELF" or elf[4] != 1 or elf[5] != 1 or u16(elf, 16) != 3 or u16(elf, 18) != 40:
        raise AssertionError("not an ARM ELF32 little-endian ET_DYN")
    phoff, phentsize, phnum = u32(elf, 28), u16(elf, 42), u16(elf, 44)
    loads, dyn = [], None
    for i in range(phnum):
        p_type, p_offset, p_vaddr, _pa, p_filesz, p_memsz, _pf, _al = struct.unpack_from(
            "<8I", elf, phoff + i * phentsize
        )
        if p_type == 1:  # PT_LOAD
            loads.append((p_offset, p_vaddr, p_filesz, p_memsz))
        elif p_type == 2:  # PT_DYNAMIC
            dyn = (p_offset, p_filesz)
    if dyn is None:
        raise AssertionError("no PT_DYNAMIC")
    span = max(v + m for _o, v, _f, m in loads)
    image = bytearray((span + 0xFFF) & ~0xFFF)
    for o, v, f, _m in loads:
        image[v:v + f] = elf[o:o + f]

    tags: dict[int, list[int]] = {}
    off, size = dyn
    for j in range(0, size, 8):
        tag, val = struct.unpack_from("<II", elf, off + j)
        if tag == 0:
            break
        tags.setdefault(tag, []).append(val)
    if DT_NEEDED in tags:
        raise AssertionError("DT_NEEDED present (plugin would pull in a library)")

    rel = tags.get(DT_REL, [0])[0]
    relsz = tags.get(DT_RELSZ, [0])[0]
    for j in range(0, relsz, 8):
        r_off, r_info = struct.unpack_from("<II", image, rel + j)
        rtype = r_info & 0xFF
        if rtype != R_ARM_RELATIVE:
            raise AssertionError(f"unexpected relocation type {rtype}")
        addend = struct.unpack_from("<I", image, r_off)[0]
        struct.pack_into("<I", image, r_off, (EMU_BASE + addend) & 0xFFFFFFFF)

    arr = tags.get(DT_INIT_ARRAY, [0])[0]
    arrsz = tags.get(DT_INIT_ARRAYSZ, [0])[0]
    inits = [struct.unpack_from("<I", image, arr + j)[0] for j in range(0, arrsz, 4)]
    return image, inits


def run_ctor(image: bytearray, entry: int, open_ret: int):
    """Run one constructor call. Returns the list of syscalls it made, in order."""
    calls: list = []
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(EMU_BASE, len(image), UC_PROT_ALL)
    uc.mem_write(EMU_BASE, bytes(image))
    uc.mem_map(EMU_STACK, 0x10000, UC_PROT_ALL)
    uc.mem_map(EMU_SENT, 0x1000, UC_PROT_ALL)
    uc.reg_write(UC_ARM_REG_SP, EMU_STACK + 0xF000)
    uc.reg_write(UC_ARM_REG_LR, EMU_SENT)

    def read_cstr(addr: int) -> bytes:
        out = bytearray()
        while len(out) < 512:
            b = uc.mem_read(addr + len(out), 1)[0]
            if b == 0:
                break
            out.append(b)
        return bytes(out)

    def hook(uc_, intno, _data):
        if intno != 2:  # ARM svc
            calls.append(("bad_intr", intno))
            uc_.emu_stop()
            return
        nr = uc_.reg_read(UC_ARM_REG_R7)
        a0 = uc_.reg_read(UC_ARM_REG_R0)
        a1 = uc_.reg_read(UC_ARM_REG_R1)
        a2 = uc_.reg_read(UC_ARM_REG_R2)
        if nr == 5:  # open
            calls.append(("open", read_cstr(a0), a1, a2))
            ret = open_ret
        elif nr == 4:  # write
            calls.append(("write", a0, bytes(uc_.mem_read(a1, a2))))
            ret = a2
        elif nr == 6:  # close
            calls.append(("close", a0))
            ret = 0
        else:
            calls.append(("unexpected_syscall", nr))
            uc_.emu_stop()
            return
        uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    uc.hook_add(UC_HOOK_INTR, hook)
    uc.emu_start(entry, EMU_SENT, count=100_000)
    return calls


def main() -> int:
    build()
    elf = OUT.read_bytes()
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print("PASS" if ok else "FAIL", name, detail)
        if not ok:
            failures.append(name)

    check("file size inside loader window", MIN_LEN <= len(elf) <= MAX_LEN, f"{len(elf)} B")
    with tempfile.TemporaryDirectory() as td:
        rc = loader_accepts(elf, Path(td))
    check("real a7r3_loader_check_plugin() accepts", rc == 0, f"rc={rc}")

    und = subprocess.run(["llvm-nm", "-u", str(OUT)], capture_output=True, text=True).stdout.strip()
    check("no undefined symbols", und == "", repr(und))
    dyn_txt = subprocess.run(["llvm-readelf", "-d", str(OUT)], capture_output=True, text=True).stdout
    check("no DT_NEEDED entries", "NEEDED" not in dyn_txt)

    image, inits = load_image(elf)
    check("exactly one .init_array entry", len(inits) == 1, f"{len(inits)} entries")
    entry = inits[0] & ~1 if inits else 0
    check("entry is ARM (not Thumb)", bool(inits) and (inits[0] & 1) == 0, f"0x{entry:08x}")

    calls = run_ctor(image, entry, open_ret=3)
    expected = [
        ("open", MARKER_PATH, O_FLAGS, 0o644),
        ("write", 3, MARKER_TEXT),
        ("close", 3),
    ]
    check("success path: open, write marker, close", calls == expected, repr(calls))

    calls_fail = run_ctor(image, entry, open_ret=-2)
    check(
        "open failure: stops after open, no write",
        calls_fail == [("open", MARKER_PATH, O_FLAGS, 0o644)],
        repr(calls_fail),
    )

    print("RESULT:", "ALL PASSED" if not failures else f"FAILED: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
