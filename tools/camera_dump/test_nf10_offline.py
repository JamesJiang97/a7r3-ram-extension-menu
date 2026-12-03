#!/usr/bin/env python3
"""Offline tests for nf10_dump (ARM helper, run in unicorn) and nf10_backup (driver).

No camera is contacted. A fake camera shell accepts only the allow-listed commands and runs the uploaded
ARM bytes in unicorn. Run with:
    <venv>/bin/python -I tools/camera_dump/test_nf10_offline.py <scratch_dir>
"""
import hashlib
import random
import re
import struct
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import nf10_backup as nb  # noqa: E402

from unicorn import UC_HOOK_INTR, Uc, UC_ARCH_ARM, UC_MODE_ARM  # noqa: E402
from unicorn.arm_const import (  # noqa: E402
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R7, UC_ARM_REG_SP,
)

CODE_BASE, CODE_SIZE = 0x10000, 0x10000
STACK_BASE, STACK_SIZE = 0x30000, 0x10000
ALLOWED_NR = {1, 3, 4, 5, 6, 19}  # exit, read, write, open, close, lseek

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok:   " if ok else "FAIL: ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        fails += 1


def run_helper(elf: bytes, argv_list, device: bytes):
    """Run the ARM helper with a fake kernel. Returns exit code, stdout and a syscall audit log."""
    log = {"nrs": set(), "opens": [], "write_fds": [], "exit": None, "stdout": b"", "unknown": []}
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(CODE_BASE, CODE_SIZE)
    uc.mem_map(STACK_BASE, STACK_SIZE)
    entry = struct.unpack_from("<I", elf, 24)[0]
    phoff = struct.unpack_from("<I", elf, 28)[0]
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    for i in range(phnum):
        p_type, p_off, p_vaddr, _pp, p_filesz, _pm = struct.unpack_from("<6I", elf, phoff + i * phentsize)
        if p_type == 1 and p_filesz:
            uc.mem_write(p_vaddr, elf[p_off:p_off + p_filesz])

    # initial stack: argc, argv[], NULL; strings higher up in the stack region
    str_base = STACK_BASE + 0x8000
    blob = b""
    ptrs = []
    for a in argv_list:
        ptrs.append(str_base + len(blob))
        blob += a.encode() + b"\x00"
    uc.mem_write(str_base, blob)
    sp = STACK_BASE + 0xF000
    arr = struct.pack("<I", len(argv_list)) + b"".join(struct.pack("<I", p) for p in ptrs) + b"\x00" * 4
    uc.mem_write(sp, arr)
    uc.reg_write(UC_ARM_REG_SP, sp)

    state = {"pos": 0}

    def read_cstr(addr):
        out = bytearray()
        while len(out) < 256:
            b = uc.mem_read(addr, 1)[0]
            if b == 0:
                break
            out.append(b)
            addr += 1
        return bytes(out).decode("latin-1")

    def hook(uc_, intno, _data):
        if intno != 2:
            log["unknown"].append(("intr", intno))
            uc_.emu_stop()
            return
        nr = uc_.reg_read(UC_ARM_REG_R7)
        a0 = uc_.reg_read(UC_ARM_REG_R0)
        a1 = uc_.reg_read(UC_ARM_REG_R1)
        a2 = uc_.reg_read(UC_ARM_REG_R2)
        log["nrs"].add(nr)
        ret = -38
        if nr == 1:
            log["exit"] = a0 & 0xFF
            uc_.emu_stop()
            return
        if nr == 5:
            path = read_cstr(a0)
            log["opens"].append((path, a1))
            if path == nb.DEV and a1 == 0:
                state["pos"] = 0
                ret = 3
            else:
                ret = -2
        elif nr == 3:
            if a0 == 3:
                chunk = device[state["pos"]:state["pos"] + a2]
                if chunk:
                    uc_.mem_write(a1, chunk)
                state["pos"] += len(chunk)
                ret = len(chunk)
            else:
                ret = -9
        elif nr == 4:
            log["write_fds"].append(a0)
            if a0 == 1:
                log["stdout"] += bytes(uc_.mem_read(a1, a2))
                ret = a2
            else:
                ret = -9
        elif nr == 19:
            if a0 == 3 and a2 == 0:
                state["pos"] = a1
                ret = a1
            else:
                ret = -29
        elif nr == 6:
            ret = 0
        else:
            log["unknown"].append(nr)
        uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    uc.hook_add(UC_HOOK_INTR, hook)
    uc.emu_start(entry, CODE_BASE + CODE_SIZE - 4, count=20_000_000)
    return log


class FakeCamera:
    """Accepts only allow-listed commands; runs the uploaded ELF bytes; holds a fake device."""

    def __init__(self, device: bytes):
        self.device = bytearray(device)
        self.files = {}
        self.runs = 0
        self.corrupt_next_run = False
        self.mutate_after_runs = None   # (run_count, byte_index) to simulate a live write
        self.last_log = None

    def sh(self, cmd, timeout=0):
        nb.assert_camera_cmd(cmd)
        if cmd == f": > {nb.REMOTE}":
            self.files[nb.REMOTE] = b""
            return ""
        if cmd.startswith("echo -ne '"):
            esc = cmd[len("echo -ne '"):cmd.index("' >> ")]
            self.files[nb.REMOTE] += bytes(int(m, 16) for m in re.findall(r"\\x([0-9a-f]{2})", esc))
            return ""
        if cmd == f"/bin/busybox chmod 755 {nb.REMOTE}":
            return ""
        if cmd == f"/bin/busybox rm -f {nb.REMOTE}":
            self.files.pop(nb.REMOTE, None)
            return ""
        if cmd == f"/bin/busybox md5sum {nb.REMOTE}":
            return f"{hashlib.md5(self.files[nb.REMOTE]).hexdigest()}  {nb.REMOTE}\n"
        if cmd == f"/bin/busybox md5sum {nb.DEV}":
            if self.mutate_after_runs is not None and self.runs >= self.mutate_after_runs[0]:
                self.device[self.mutate_after_runs[1]] ^= 0xFF
            return f"{hashlib.md5(bytes(self.device)).hexdigest()}  {nb.DEV}\n"
        m = re.fullmatch(re.escape(nb.REMOTE) + r" (\d+)", cmd)
        if m:
            self.runs += 1
            res = run_helper(self.files[nb.REMOTE], [nb.REMOTE, m.group(1)], bytes(self.device))
            self.last_log = res
            if res["exit"] != 0:
                return f"exit {res['exit']}\n"
            text = res["stdout"].decode()
            if self.corrupt_next_run:
                self.corrupt_next_run = False
                lines = text.split("\n")
                hx = lines[2]
                lines[2] = ("0" if hx[0] != "0" else "1") + hx[1:]
                text = "\n".join(lines)
            return text
        raise AssertionError(f"unexpected camera command: {cmd!r}")


def main():
    scratch = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    scratch.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(20261203)

    print("[B] build + static checks")
    elf_path = nb.build_helper(scratch / "helper")
    elf = elf_path.read_bytes()
    nb.check_elf(elf)
    check("helper is static ARM ELF32 EXEC", True)
    check("helper size <= 8 KiB", len(elf) <= nb.MAX_ELF, str(len(elf)))
    plan = nb.upload_plan(elf)
    check("upload plan builds and passes allow-list", len(plan) > 3, str(len(plan)))

    print("[G] allow-list refuses everything else")
    for bad in ["cat /etc/ld.so.preload", "busybox rm /etc/ld.so.preload",
                "/bin/busybox dd if=/dev/nflasha10 of=/tmp_bt/x", "/tmp_bt/nf10h 3072",
                "/tmp_bt/nf10h -1", "/tmp_bt/nf10h 1 2", "printf 'x' >> /etc/a",
                "/bin/busybox md5sum /dev/nflasha15", "/tmp_bt/nf10h 12;ls",
                "printf '\\101' >> /tmp_bt/nf10h",
                "echo -ne '\\x41' >> /etc/ld.so.preload",
                "echo -ne '\\x41' >> /tmp_bt/nf10h; rm /etc/x"]:
        try:
            nb.assert_camera_cmd(bad)
            check(f"refuses {bad!r}", False)
        except ValueError:
            check(f"refuses {bad!r}", True)

    print("[H] helper argument handling (runs the ARM code)")
    device16 = rnd.randbytes(16 * nb.BLK)
    for argv, want in [(["x"], 2), (["x", "abc"], 2), (["x", "3072"], 2), (["x", "-1"], 2),
                       (["x", "1", "2"], 2), (["x", "16"], 5)]:
        res = run_helper(elf, [nb.REMOTE] + argv[1:], device16)
        check(f"argv {argv[1:]} -> exit {want}", res["exit"] == want, f"got {res['exit']}")

    print("[D] one block: data, CRC, framing")
    cam = FakeCamera(device16)
    for cmd in plan[:-1]:  # the real upload plan, minus the final md5 line (checked separately)
        cam.sh(cmd)
    check("uploaded bytes == local helper", cam.files[nb.REMOTE] == elf)
    nb.upload_helper(cam.sh, elf)  # the driver's own upload + md5 check path
    for blk in (0, 7, 15):
        got = nb.run_block(cam.sh, blk)
        check(f"block {blk} equals device bytes", got == device16[blk * nb.BLK:(blk + 1) * nb.BLK])
    check("syscalls limited to allow-list", cam.last_log["nrs"] <= ALLOWED_NR, str(cam.last_log["nrs"]))
    check("only open is O_RDONLY /dev/nflasha10", all(o == (nb.DEV, 0) for o in cam.last_log["opens"]),
          str(cam.last_log["opens"]))
    check("never writes to a fd other than stdout", all(fd == 1 for fd in cam.last_log["write_fds"]))
    check("no unknown syscall or interrupt", not cam.last_log["unknown"], str(cam.last_log["unknown"]))

    print("[C] corrupted block is refused")
    cam.corrupt_next_run = True
    try:
        nb.run_block(cam.sh, 3)
        check("corruption detected", False)
    except RuntimeError as e:
        check("corruption detected", "CRC" in str(e) or "bad" in str(e), str(e))

    print("[F] full backup driver on the 16-block fake device")
    cam2 = FakeCamera(device16)
    out_dir = scratch / "backup"
    cam2.sh(f": > {nb.REMOTE}")
    nb.upload_helper(cam2.sh, elf)
    out = nb.backup(cam2.sh, out_dir, dev_blocks=16, stamp="test")
    check("backup bytes == device", out.read_bytes() == device16)
    check("backup json written", (out_dir / "nflasha10_live_test.json").exists())

    print("[L] live device changes during the read are refused")
    cam3 = FakeCamera(device16)
    cam3.sh(f": > {nb.REMOTE}")
    nb.upload_helper(cam3.sh, elf)
    cam3.mutate_after_runs = (5, 100)
    try:
        nb.backup(cam3.sh, scratch / "backup_mut", dev_blocks=16, stamp="mut")
        check("mid-read change refused", False)
    except RuntimeError as e:
        check("mid-read change refused", "consistent" in str(e), str(e))

    print("[R] live mode refuses without approval")
    rc = nb.main(["live", "--out", str(scratch / "live")])
    check("live without --approved-camera-upload -> rc 3", rc == 3, str(rc))

    print(f"\n{'ALL PASSED' if fails == 0 else 'FAILED'} ({fails} failure{'s' if fails != 1 else ''})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
