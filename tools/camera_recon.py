#!/usr/bin/env python3
"""Read-only camera reconnaissance (partition layout / mount flags / boot chain).

Design rules (branch feat/persistent-entry-flash, see CLAUDE.md flash policy):
  * Every command is a fixed entry of ``RECON_COMMANDS``; nothing is built from user input.
  * Only BusyBox read applets are allowed; ``assert_read_only`` rejects redirections, pipes to
    writers, command chaining, and any write/mount/exec applet. It is run on every command
    (including the optional md5 ones) right before it is sent to the camera.
  * Output goes to a local, gitignored ``build/recon_*.txt``; nothing is written on the camera.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

BB = "/bin/busybox"

# (label, command). ``{pid}`` is replaced with the already-verified im.elf PID (an int).
RECON_COMMANDS: tuple[tuple[str, str], ...] = (
    # 1. kernel / identity
    ("1.1 /proc/version", f"{BB} cat /proc/version"),
    ("1.2 /proc/cmdline", f"{BB} cat /proc/cmdline"),
    ("1.3 id", f"{BB} id"),
    # 2. partitions / devices
    ("2.1 /proc/mtd", f"{BB} cat /proc/mtd"),
    ("2.2 /proc/partitions", f"{BB} cat /proc/partitions"),
    ("2.3 /dev nodes", f"{BB} ls -l /dev/mtd* /dev/mtdblock* /dev/mmcblk* /dev/ubi* /dev/nflash* 2>/dev/null"),
    ("2.4 /proc/filesystems", f"{BB} cat /proc/filesystems"),
    # 3. mount flags (ro/rw) -- the key result
    ("3.1 /proc/mounts", f"{BB} cat /proc/mounts"),
    ("3.2 df -k", f"{BB} df -k"),
    # 4. boot chain (directory listings only, no file contents of protected areas)
    ("4.1 ls /etc", f"{BB} ls -l /etc 2>/dev/null"),
    ("4.2 ls /etc/init.d", f"{BB} ls -l /etc/init.d 2>/dev/null"),
    ("4.3 ls /etc/rc.d", f"{BB} ls -l /etc/rc.d 2>/dev/null"),
    ("4.4 /etc/inittab", f"{BB} cat /etc/inittab 2>/dev/null"),
    ("4.5 ls /", f"{BB} ls -l /"),
    ("4.6 ls /setting /system /cert /lens (names only)", f"{BB} ls -l /setting /system /cert /lens 2>/dev/null"),
    # 5. im.elf privileges
    ("5.1 im.elf status (Uid/Gid/Cap)", f"{BB} grep -E 'Cap|Uid|Gid' /proc/{{pid}}/status"),
    # 6. libc / dynamic loader (plan C: /etc/ld.so.preload is read by ld.so; version decides if it applies)
    ("6.1 libc mapped in im.elf", f"{BB} grep libc /proc/{{pid}}/maps"),
    ("6.2 ld.so mapped in im.elf", f"{BB} grep ld- /proc/{{pid}}/maps"),
    ("6.3 ls /lib (names only)", f"{BB} ls -l /lib 2>/dev/null"),
    ("6.4 ls /etc/ld.so.preload (exists?)", f"{BB} ls -l /etc/ld.so.preload 2>/dev/null"),
)

# Optional (--md5-parts): per-mtdblock md5, read-only but slow. Device list comes from /proc/mtd.
MD5_MAX_PART_BYTES = 256 * 1024 * 1024
MD5_DEV_RE = re.compile(r"^/dev/mtdblock\d{1,2}$")  # never the SD card (mmcblk*)

_ALLOWED_APPLETS = frozenset({"cat", "ls", "df", "id", "grep", "md5sum"})
_FORBIDDEN_CHARS = re.compile(r"[;&|`<>$()\n\r]")
_CMD_RE = re.compile(
    r"^/bin/busybox (?P<applet>[a-z0-9]+)(?P<args>(?: [-A-Za-z0-9_./*'|=,:+]+)*)(?P<tail> 2>/dev/null)?$"
)


def assert_read_only(cmd: str) -> None:
    """Fail closed: raise unless ``cmd`` is a single allow-listed BusyBox read command."""
    # grep -E 'Cap|Uid|Gid' needs a quoted '|' alternation; strip that one quoted form before the char check.
    probe = re.sub(r"'[A-Za-z|]+'", "X", cmd)
    if _FORBIDDEN_CHARS.search(probe.replace(" 2>/dev/null", "")):
        raise ValueError(f"recon 命令含有被禁止的 shell 字符: {cmd!r}")
    m = _CMD_RE.fullmatch(cmd)
    if not m:
        raise ValueError(f"recon 命令格式不在白名单内: {cmd!r}")
    if m.group("applet") not in _ALLOWED_APPLETS:
        raise ValueError(f"recon 命令使用了未允许的 applet: {cmd!r}")


def parse_proc_mtd(text: str) -> list[tuple[int, int, str]]:
    """Parse /proc/mtd -> [(index, size_bytes, name)]."""
    out = []
    for line in text.splitlines():
        m = re.match(r'^mtd(\d+):\s+([0-9a-fA-F]+)\s+[0-9a-fA-F]+\s+"([^"]*)"', line.strip())
        if m:
            out.append((int(m.group(1)), int(m.group(2), 16), m.group(3)))
    return out


def md5_targets(proc_mtd_text: str) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Return (devices to hash, skip notes). Only /dev/mtdblockN under the size cap."""
    targets: list[tuple[str, int, str]] = []
    skipped: list[str] = []
    for idx, size, name in parse_proc_mtd(proc_mtd_text):
        dev = f"/dev/mtdblock{idx}"
        if not MD5_DEV_RE.fullmatch(dev):
            skipped.append(f"{dev}: 设备名不在白名单")
        elif size > MD5_MAX_PART_BYTES:
            skipped.append(f"{dev} ({name}): {size} B 超过 {MD5_MAX_PART_BYTES} B 上限，跳过")
        else:
            targets.append((dev, size, name))
    return targets, skipped


def run_recon(sh, im_pid: int, md5_parts: bool, out_dir: Path) -> Path:
    """Run the whitelist through ``sh(cmd, timeout=...)`` and save a local report."""
    if not isinstance(im_pid, int) or im_pid <= 0:
        raise ValueError(f"非法 im.elf PID: {im_pid!r}")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"recon_{stamp}.txt"
    lines: list[str] = [f"# A7R3 read-only recon {stamp}", f"# im.elf pid={im_pid}", ""]
    outputs: dict[str, str] = {}

    for label, tmpl in RECON_COMMANDS:
        cmd = tmpl.format(pid=im_pid)
        assert_read_only(cmd)
        print(f"[*] {label}")
        text = sh(cmd, timeout=15)
        outputs[label] = text
        lines += [f"## {label}", f"$ {cmd}", text.rstrip(), ""]

    if md5_parts:
        mtd_text = outputs.get("2.1 /proc/mtd", "")
        targets, skipped = md5_targets(mtd_text)
        lines.append("## 6. mtdblock md5 (read-only)")
        for note in skipped:
            lines.append(f"# skip: {note}")
        for dev, size, name in targets:
            cmd = f"{BB} md5sum {dev}"
            assert_read_only(cmd)
            print(f"[*] md5 {dev} ({name}, {size} B) ...")
            text = sh(cmd, timeout=300)
            lines += [f"$ {cmd}  # {name}, {size} B", text.rstrip(), ""]
        if not targets:
            lines.append("# 没有可校验的 mtdblock 分区（/proc/mtd 为空或设备不是 mtd）")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# Read-only verification of the /usr partition (nflasha15). Nothing here writes, mounts, or unmounts.
VERIFY_NFLASHA15_DEV = "/dev/nflasha15"
VERIFY_COMMANDS: tuple[tuple[str, str, int], ...] = (
    ("V.1 /bin applet links", f"{BB} ls -l /bin", 15),
    ("V.2 nflasha15 device node", f"{BB} ls -l {VERIFY_NFLASHA15_DEV}", 15),
    ("V.3 nflasha15 mount entry", f"{BB} grep nflasha15 /proc/mounts", 15),
    # Full-device md5 read: partition is 0x12c00000 bytes; this reads inside the camera, only the hash returns.
    ("V.4 nflasha15 md5 (read-only)", f"{BB} md5sum {VERIFY_NFLASHA15_DEV}", 900),
)
MD5_HEX_RE = re.compile(r"\b([0-9a-fA-F]{32})\b")


def run_verify_nflasha15(sh, out_dir: Path) -> tuple[Path, str | None]:
    """Run the fixed read-only checks; return (report path, camera md5 or None)."""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"verify_nflasha15_{stamp}.txt"
    lines: list[str] = [f"# A7R3 read-only nflasha15 verification {stamp}", ""]
    cam_md5: str | None = None

    for label, cmd, timeout in VERIFY_COMMANDS:
        assert_read_only(cmd)
        print(f"[*] {label}")
        text = sh(cmd, timeout=timeout)
        lines += [f"## {label}", f"$ {cmd}", text.rstrip(), ""]
        if label.startswith("V.4"):
            m = MD5_HEX_RE.search(text)
            if m and VERIFY_NFLASHA15_DEV in text:
                cam_md5 = m.group(1).lower()

    lines.append(f"# camera md5: {cam_md5 or 'NOT PARSED'}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path, cam_md5
