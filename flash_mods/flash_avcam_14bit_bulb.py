#!/usr/bin/env python3
"""Safe in-place flasher & rollback tool for ILCE-7RM3 v3.10 14-bit BULB av-cam.bin (v3).

Patches /system/av-cam.bin (partition_3, vfat rw) in a single 96-byte contiguous span
at offset 0x00345AFE..0x00345B5D (inside 1 FAT sector, 9 diff bytes):
  - 0x345afe: 2ad0 -> 05d0
  - 0x345b0a: 24e0 -> 00bf
  - 0x345b14: 1bbb -> fbb9
  - 0x345b56..0x345b5d: 94f8f637002bd6d0 -> d4f8b831002bdbd0

Safety guarantees:
  - Never touches nflashaB0, nflasha4, nflasha7, nflasha15, or the partition table.
  - Strict ILCE-7RM3 model verification (never bypasses with --force).
  - Performs a mandatory dry-run on /log/av-cam.test (size + MD5 + SHA-1) before
    touching /system/av-cam.bin.
  - Uses O_RDWR (no O_CREAT/O_TRUNC), checks expected old bytes before writing,
    writes only the target span in one write(), calls fsync(), and verifies full-file MD5 + SHA-1.
  - Automatically reverts legacy v1 (0x00345B14) or v2 (0x003459F0) before applying v3.
  - Never raw-writes /dev/nflasha5; only drops WBI via official kernel /proc image_drop if needed.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

FLASH_MODS_DIR = Path(__file__).resolve().parent
REPO_ROOT = FLASH_MODS_DIR.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from deploy_ram import (  # noqa: E402
    SenserPlatformBackend,
    SonySenserCamera,
    check_tmpbt_space,
    ensure_service_terminal,
    open_usb_drivers,
    require_usb_runtime,
    shell_command,
    upload_tmpbt,
)
from ram_loader import DEFAULT_ENTRY, wrap_arm_elf  # noqa: E402
from win_usb_driver import (  # noqa: E402
    SonyDriverGuard,
    ensure_service_mode_driver_ready,
    is_windows,
)

try:
    from keystone import KS_ARCH_ARM, KS_MODE_ARM, Ks
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "Missing Python package 'keystone-engine' (keystone). "
        "Install with `pip install -r requirements.txt`."
    ) from exc

EXPECTED_SIZE = 18268416  # 0x116c100
PATCH_OFFSET = 0x00345AFE  # 96-byte contiguous span inside 0x345a00..0x345bff sector

ORIG_BYTES = bytes.fromhex(
    "2ad090f8783013f0400f29d024e004f5c643d3f890301bbbd4f8f4344e2b0ad0"
    "04dc0b2b05d0352b1ad106e04f2b17d105e0372304e0502302e0382300e05123"
    "c4f8f434d4f8f404c7f7cbfe0123c4f8ac39c4f86c0770bd94f8f637002bd6d0"
)
ORIG_MD5 = "e3c14da6c76159c210343f9aed9bde15"
ORIG_SHA1 = "8471edd8a9270539ba84b4ba58b27dcc196f553e"

PATCH_BYTES = bytes.fromhex(
    "05d090f8783013f0400f29d000bf04f5c643d3f89030fbb9d4f8f4344e2b0ad0"
    "04dc0b2b05d0352b1ad106e04f2b17d105e0372304e0502302e0382300e05123"
    "c4f8f434d4f8f404c7f7cbfe0123c4f8ac39c4f86c0770bdd4f8b831002bdbd0"
)
PATCH_MD5 = "785148a98c0433aa9ce47e656dda4634"
PATCH_SHA1 = "ef5d4f07549ffd37a691104402d14403d9da5dc7"

V1_OFFSET = 0x00345B14
V1_ORIG_BYTES = bytes.fromhex("1bbb")
V1_PATCH_BYTES = bytes.fromhex("00bf")
V1_MD5 = "f4840bd562de707033975f662daa2271"
V1_SHA1 = "0fd0660bc77de44aefdff8e35c93f8964fc60324"

V2_OFFSET = 0x003459F0
V2_ORIG_BYTES = bytes.fromhex("d000")
V2_PATCH_BYTES = bytes.fromhex("2200")
V2_MD5 = "0e7e6d2987f254f49d8757da69e7bec9"
V2_SHA1 = "7f6603773c51d5374d447348a12a89988c698a11"

SYSTEM_PART_DEV = "/dev/nflasha3"
SYSTEM_FAT_BYTES = 33310720  # 65060 * 512 (~31.77 MiB FAT filesystem inside 48 MiB nflasha3)
ZERO64_MD5 = "3b5d3c7d207e37dceeedd301e35e2e58"

TARGET_PATH = "/system/av-cam.bin"
DRYRUN_PATH = "/log/av-cam.test"
TMPBT_TEST_ELF = "/tmp_bt/p_test"
TMPBT_REAL_ELF = "/tmp_bt/p_apply"


def build_file_patch_elf(
    target_path: str, offset: int, expected_old: bytes, new_bytes: bytes
) -> bytes:
    """Build a static ARM32 EABI ELF that atomically verifies and overwrites 1..256 bytes in place."""
    if not isinstance(target_path, str) or not target_path or "\x00" in target_path:
        raise ValueError(f"Invalid target_path: {target_path!r}")
    if offset < 0 or offset >= 0x80000000:
        raise ValueError(f"Offset out of range: {offset}")
    n = len(expected_old)
    if n < 1 or n > 256 or len(new_bytes) != n:
        raise ValueError("expected_old and new_bytes must have identical length in 1..256")

    path_bytes = target_path.encode("ascii") + b"\x00"
    path_lit = ",".join(str(b) for b in path_bytes)
    old_lit = ",".join(str(b) for b in expected_old)
    new_lit = ",".join(str(b) for b in new_bytes)

    src = f"""
    .arm
    _start:
        sub sp, sp, #0x120

        ldr r0, =target_path
        mov r1, #2              @ O_RDWR (no O_CREAT, no O_TRUNC)
        mov r2, #0
        mov r7, #5              @ SYS_open
        svc #0
        cmp r0, #0
        movlt r8, #1
        blt exit_err
        mov r6, r0              @ r6 = fd

        mov r0, r6
        mov r1, #0
        ldr r2, ={offset}
        mov r3, sp
        mov r4, #0              @ SEEK_SET
        mov r7, #140            @ SYS__llseek
        svc #0
        cmp r0, #0
        movne r8, #2
        bne close_and_err

        mov r0, r6
        add r1, sp, #16
        ldr r2, ={n}
        mov r7, #3              @ SYS_read
        svc #0
        ldr r2, ={n}
        cmp r0, r2
        movne r8, #3
        bne close_and_err

        add r0, sp, #16
        ldr r1, =expected_old_data
        ldr r2, ={n}
    cmp_loop:
        ldrb r3, [r0], #1
        ldrb r4, [r1], #1
        cmp r3, r4
        movne r8, #4
        bne close_and_err
        subs r2, r2, #1
        bne cmp_loop

        mov r0, r6
        mov r1, #0
        ldr r2, ={offset}
        mov r3, sp
        mov r4, #0              @ SEEK_SET
        mov r7, #140            @ SYS__llseek
        svc #0
        cmp r0, #0
        movne r8, #5
        bne close_and_err

        mov r0, r6
        ldr r1, =new_bytes_data
        ldr r2, ={n}
        mov r7, #4              @ SYS_write
        svc #0
        ldr r2, ={n}
        cmp r0, r2
        movne r8, #6
        bne close_and_err

        mov r0, r6
        mov r7, #118            @ SYS_fsync
        svc #0
        cmp r0, #0
        movne r8, #7
        bne close_and_err

        mov r0, r6
        mov r7, #6              @ SYS_close
        svc #0

        mov r0, #0
        mov r7, #1              @ SYS_exit
        svc #0

    close_and_err:
        mov r0, r6
        mov r7, #6              @ SYS_close
        svc #0
    exit_err:
        mov r0, r8
        mov r7, #1              @ SYS_exit
        svc #0

        .ltorg
    expected_old_data:
        .byte {old_lit}
        .balign 4
    new_bytes_data:
        .byte {new_lit}
        .balign 4
    target_path:
        .byte {path_lit}
        .balign 4
    """
    code = bytes(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, DEFAULT_ENTRY)[0])
    return wrap_arm_elf(code, DEFAULT_ENTRY)


def parse_mount(mounts_text: str, mountpoint: str) -> dict | None:
    """Return mount info dict for `mountpoint` if present in /proc/mounts."""
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[1] == mountpoint:
            opts = parts[3].split(",")
            return {
                "device": parts[0],
                "mountpoint": parts[1],
                "fstype": parts[2],
                "options": opts,
                "rw": "rw" in opts,
            }
    return None


def parse_ls_total_bytes(ls_text: str) -> int:
    """Sum regular-file sizes from `busybox ls -la` output."""
    total = 0
    for line in ls_text.splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[0].startswith("-") and parts[4].isdigit():
            total += int(parts[4])
    return total


def parse_file_hashes(sh, remote_path: str, timeout: int = 90) -> dict:
    """Fetch byte size, MD5, and SHA-1 of a remote file."""
    exists = sh(f"if [ -f {remote_path} ]; then echo EXISTS; else echo MISSING; fi").strip()
    if "EXISTS" not in exists:
        return {"exists": False, "size": None, "md5": None, "sha1": None}

    out = sh(
        f"/bin/busybox wc -c < {remote_path}; "
        f"/bin/busybox md5sum {remote_path}; "
        f"/bin/busybox sha1sum {remote_path}",
        timeout=timeout,
    )
    size_val = None
    md5_val = None
    sha1_val = None
    for line in out.splitlines():
        s = line.strip()
        if s.isdigit() and size_val is None:
            size_val = int(s)
            continue
        m_md5 = re.fullmatch(rf"([0-9a-f]{{32}})\s+{re.escape(remote_path)}", s)
        if m_md5:
            md5_val = m_md5.group(1)
            continue
        m_sha1 = re.fullmatch(rf"([0-9a-f]{{40}})\s+{re.escape(remote_path)}", s)
        if m_sha1:
            sha1_val = m_sha1.group(1)
    return {"exists": True, "size": size_val, "md5": md5_val, "sha1": sha1_val}


def classify_avcam_state(info: dict) -> str:
    """Classify /system/av-cam.bin state from size, MD5, and SHA-1."""
    if not info.get("exists"):
        return "MISSING"
    if info["size"] != EXPECTED_SIZE:
        return "UNKNOWN"
    if info["md5"] == ORIG_MD5 and info["sha1"] == ORIG_SHA1:
        return "ORIGINAL"
    if info["md5"] == PATCH_MD5 and info["sha1"] == PATCH_SHA1:
        return "PATCHED_14BIT_BULB"
    if info["md5"] == V2_MD5 and info["sha1"] == V2_SHA1:
        return "PATCHED_V2_LEGACY"
    if info["md5"] == V1_MD5 and info["sha1"] == V1_SHA1:
        return "PATCHED_V1_LEGACY"
    return "UNKNOWN"


def inspect_wbi_state(sh) -> dict:
    """Inspect /proc WBI/warm-boot nodes and /dev/nflasha5 first-block magic read-only."""
    proc_ls = sh(
        "/bin/busybox ls /proc 2>/dev/null | /bin/busybox grep -E 'warm|wbi|ssboot|udm|power' || true"
    ).strip()
    image_drop_paths = (
        sh("/bin/busybox ls -1 /proc/image_drop /proc/*/image_drop /proc/*/*/image_drop 2>/dev/null || true")
        .strip()
        .splitlines()
    )
    image_drop_paths = [p.strip() for p in image_drop_paths if p.strip().startswith("/proc/")]

    bootmode = sh(
        "if [ -r /proc/udm/upm_bootmode ]; then /bin/busybox cat /proc/udm/upm_bootmode; fi"
    ).strip()

    magic_out = sh(
        "HDR=$(/bin/busybox dd if=/dev/nflasha5 bs=4 count=1 2>/dev/null); "
        "if echo \"$HDR\" | /bin/busybox grep -aq '^WBI1'; then echo MAGIC=WBI1; "
        "elif echo \"$HDR\" | /bin/busybox grep -aq '^WBI0'; then echo MAGIC=WBI0; "
        "elif echo \"$HDR\" | /bin/busybox grep -aq '^invl'; then echo MAGIC=invl; "
        "else echo MAGIC=OTHER; fi; "
        "/bin/busybox dd if=/dev/nflasha5 bs=64 count=1 2>/dev/null | /bin/busybox md5sum"
    )
    magic = "UNKNOWN"
    hdr64_md5 = None
    for line in magic_out.splitlines():
        s = line.strip()
        if s.startswith("MAGIC="):
            magic = s.split("=", 1)[1]
        else:
            m = re.match(r"^([0-9a-f]{32})\s+-", s)
            if m:
                hdr64_md5 = m.group(1)

    if magic == "OTHER" and hdr64_md5 == ZERO64_MD5:
        magic = "CLEARED_ZERO"

    return {
        "proc_entries": [x for x in proc_ls.splitlines() if x.strip()],
        "image_drop_paths": image_drop_paths,
        "upm_bootmode": bootmode or "(unavailable)",
        "nflasha5_magic": magic,
        "nflasha5_hdr64_md5": hdr64_md5,
    }


def probe_status(sh) -> dict:
    """Read-only full pre-flight probe of /system, /log, av-cam.bin, and WBI state."""
    mounts_text = sh("/bin/busybox cat /proc/mounts")
    sys_mount = parse_mount(mounts_text, "/system")
    log_mount = parse_mount(mounts_text, "/log")

    ls_out = sh(
        "/bin/busybox ls -la /system /system/sabin /system/lensbin_lensproperty 2>/dev/null || true"
    )
    used_bytes = parse_ls_total_bytes(ls_out)
    est_free_bytes = max(0, SYSTEM_FAT_BYTES - used_bytes)

    avcam_info = parse_file_hashes(sh, TARGET_PATH)
    state = classify_avcam_state(avcam_info)
    wbi = inspect_wbi_state(sh)

    return {
        "system_mount": sys_mount,
        "log_mount": log_mount,
        "system_used_bytes": used_bytes,
        "system_est_free_bytes": est_free_bytes,
        "avcam": avcam_info,
        "state": state,
        "wbi": wbi,
    }


def print_status(status: dict) -> None:
    sm = status["system_mount"]
    if sm:
        print(f"[*] /system 挂载   : {sm['device']} ({sm['fstype']}, {','.join(sm['options'])})")
    else:
        print("[!] /system 挂载   : 未找到")

    lm = status["log_mount"]
    if lm:
        print(f"[*] /log 挂载      : {lm['device']} ({lm['fstype']}, {','.join(lm['options'])})")
    else:
        print("[!] /log 挂载      : 未找到")

    used_mb = status["system_used_bytes"] / (1024 * 1024)
    free_mb = status["system_est_free_bytes"] / (1024 * 1024)
    print(f"[*] /system 空间   : 已用约 {used_mb:.2f} MiB / 31.77 MiB FAT, 估算剩余约 {free_mb:.2f} MiB")

    av = status["avcam"]
    print(f"[*] av-cam.bin 状态: {status['state']}")
    print(f"    size           : {av['size']} bytes")
    print(f"    md5            : {av['md5']}")
    print(f"    sha1           : {av['sha1']}")

    wbi = status["wbi"]
    print(f"[*] upm_bootmode   : {wbi['upm_bootmode']}")
    print(f"[*] /dev/nflasha5  : magic={wbi['nflasha5_magic']} (hdr64 md5={wbi['nflasha5_hdr64_md5']})")
    print(f"[*] WBI proc 节点  : {wbi['proc_entries']}")
    print(f"[*] image_drop 路径: {wbi['image_drop_paths']}")


def assert_mounts_ready(status: dict) -> None:
    sm = status["system_mount"]
    if not sm or sm["device"] != SYSTEM_PART_DEV or sm["fstype"] != "vfat" or not sm["rw"]:
        raise RuntimeError(
            f"/system 挂载状态异常: {sm!r} (要求 {SYSTEM_PART_DEV} vfat rw)"
        )
    lm = status["log_mount"]
    if not lm or lm["fstype"] != "vfat" or not lm["rw"]:
        raise RuntimeError(f"/log 挂载状态异常，无法执行演练校验: {lm!r}")
    if status["avcam"]["size"] != EXPECTED_SIZE:
        raise RuntimeError(f"{TARGET_PATH} 大小异常: {status['avcam']['size']} != {EXPECTED_SIZE}")


def apply_verified_inplace_patch(
    backend,
    sh,
    expected_old: bytes,
    new_bytes: bytes,
    want_md5: str,
    want_sha1: str,
    action_label: str,
    patch_offset: int = PATCH_OFFSET,
) -> None:
    check_tmpbt_space(sh, 1024 * 1024)

    # Step A: Mandatory dry-run on /log/av-cam.test before touching /system/av-cam.bin
    print(f"[*] [Dry-Run] 正在拷贝 {TARGET_PATH} -> {DRYRUN_PATH} 进行预演验证...")
    sh(f"/bin/busybox rm -f {DRYRUN_PATH} {TMPBT_TEST_ELF}")
    cp_out = sh(
        f"/bin/busybox cp {TARGET_PATH} {DRYRUN_PATH} && /bin/busybox sync && echo CP_OK",
        timeout=90,
    )
    if "CP_OK" not in cp_out:
        sh(f"/bin/busybox rm -f {DRYRUN_PATH} && /bin/busybox sync")
        raise RuntimeError(f"预演拷贝 {DRYRUN_PATH} 失败: {cp_out!r}")

    test_elf = build_file_patch_elf(DRYRUN_PATH, patch_offset, expected_old, new_bytes)
    upload_tmpbt(backend, sh, TMPBT_TEST_ELF, test_elf, executable=True)

    try:
        print(f"[*] [Dry-Run] 在 {DRYRUN_PATH} 执行 {len(new_bytes)} 字节原地补丁 ({action_label})...")
        test_out = sh(f"{TMPBT_TEST_ELF}; echo PATCH_RC=$?", timeout=30)
        if "PATCH_RC=0" not in test_out:
            raise RuntimeError(f"Dry-run 补丁执行失败: {test_out!r}")

        dry_info = parse_file_hashes(sh, DRYRUN_PATH, timeout=90)
        if (
            not dry_info["exists"]
            or dry_info["size"] != EXPECTED_SIZE
            or dry_info["md5"] != want_md5
            or dry_info["sha1"] != want_sha1
        ):
            raise RuntimeError(
                f"Dry-run {DRYRUN_PATH} 哈希校验失败: got={dry_info!r}, "
                f"want size={EXPECTED_SIZE}, md5={want_md5}, sha1={want_sha1}"
            )
        print(
            f"[+] [Dry-Run] 校验通过: size={dry_info['size']}, "
            f"md5={dry_info['md5']}, sha1={dry_info['sha1']}"
        )
    finally:
        sh(f"/bin/busybox rm -f {DRYRUN_PATH} {TMPBT_TEST_ELF} && /bin/busybox sync", timeout=30)

    # Step B: Real single-sector in-place patch on /system/av-cam.bin
    print(f"[*] [Real] 正在构建并执行 {TARGET_PATH} 原地 {len(new_bytes)} 字节补丁 ({action_label})...")
    real_elf = build_file_patch_elf(TARGET_PATH, patch_offset, expected_old, new_bytes)
    upload_tmpbt(backend, sh, TMPBT_REAL_ELF, real_elf, executable=True)

    try:
        real_out = sh(f"{TMPBT_REAL_ELF}; echo PATCH_RC=$?", timeout=30)
        if "PATCH_RC=0" not in real_out:
            raise RuntimeError(f"实机 {TARGET_PATH} 原地补丁返回异常: {real_out!r}")
        sh("/bin/busybox sync", timeout=30)
    finally:
        sh(f"/bin/busybox rm -f {TMPBT_REAL_ELF}")

    final_info = parse_file_hashes(sh, TARGET_PATH, timeout=90)
    if (
        final_info["size"] != EXPECTED_SIZE
        or final_info["md5"] != want_md5
        or final_info["sha1"] != want_sha1
    ):
        raise RuntimeError(
            f"实机 {TARGET_PATH} 写后校验异常: got={final_info!r}, "
            f"want size={EXPECTED_SIZE}, md5={want_md5}, sha1={want_sha1}"
        )

    print(
        f"[+] {TARGET_PATH} 原地补丁并复核完成!\n"
        f"    size : {final_info['size']}\n"
        f"    md5  : {final_info['md5']}\n"
        f"    sha1 : {final_info['sha1']}"
    )


def cmd_flash(backend, sh) -> int:
    status = probe_status(sh)
    print_status(status)

    if status["state"] == "PATCHED_14BIT_BULB":
        print("[+] 相机内 /system/av-cam.bin 已经是新版 v3 14-bit BULB 补丁，跳过重复刷写。")
        return 0
    if status["state"] not in ("ORIGINAL", "PATCHED_V1_LEGACY", "PATCHED_V2_LEGACY"):
        raise RuntimeError(
            f"拒绝刷写：{TARGET_PATH} 当前状态为 {status['state']}（既非原版也非已知补丁版）。"
        )

    assert_mounts_ready(status)
    if status["state"] == "PATCHED_V2_LEGACY":
        print("[*] 检测到旧版 v2 (0x003459F0) 补丁，先安全还原为原版...")
        apply_verified_inplace_patch(
            backend,
            sh,
            V2_PATCH_BYTES,
            V2_ORIG_BYTES,
            ORIG_MD5,
            ORIG_SHA1,
            f"0x{V2_OFFSET:08x}: {V2_PATCH_BYTES.hex()} -> {V2_ORIG_BYTES.hex()}",
            patch_offset=V2_OFFSET,
        )
    elif status["state"] == "PATCHED_V1_LEGACY":
        print("[*] 检测到旧版 v1 (0x00345B14) 补丁，先安全还原为原版...")
        apply_verified_inplace_patch(
            backend,
            sh,
            V1_PATCH_BYTES,
            V1_ORIG_BYTES,
            ORIG_MD5,
            ORIG_SHA1,
            f"0x{V1_OFFSET:08x}: {V1_PATCH_BYTES.hex()} -> {V1_ORIG_BYTES.hex()}",
            patch_offset=V1_OFFSET,
        )

    apply_verified_inplace_patch(
        backend,
        sh,
        ORIG_BYTES,
        PATCH_BYTES,
        PATCH_MD5,
        PATCH_SHA1,
        f"0x{PATCH_OFFSET:08x} ({len(PATCH_BYTES)}B v3 span)",
        patch_offset=PATCH_OFFSET,
    )
    return 0


def cmd_rollback(backend, sh) -> int:
    status = probe_status(sh)
    print_status(status)

    if status["state"] == "ORIGINAL":
        print("[+] 相机内 /system/av-cam.bin 已经是原版固件，无需回滚。")
        return 0
    if status["state"] not in ("PATCHED_14BIT_BULB", "PATCHED_V1_LEGACY", "PATCHED_V2_LEGACY"):
        raise RuntimeError(
            f"拒绝回滚：{TARGET_PATH} 当前状态为 {status['state']}（非已知补丁版）。"
        )

    assert_mounts_ready(status)
    if status["state"] == "PATCHED_V2_LEGACY":
        apply_verified_inplace_patch(
            backend,
            sh,
            V2_PATCH_BYTES,
            V2_ORIG_BYTES,
            ORIG_MD5,
            ORIG_SHA1,
            f"0x{V2_OFFSET:08x}: {V2_PATCH_BYTES.hex()} -> {V2_ORIG_BYTES.hex()}",
            patch_offset=V2_OFFSET,
        )
    elif status["state"] == "PATCHED_V1_LEGACY":
        apply_verified_inplace_patch(
            backend,
            sh,
            V1_PATCH_BYTES,
            V1_ORIG_BYTES,
            ORIG_MD5,
            ORIG_SHA1,
            f"0x{V1_OFFSET:08x}: {V1_PATCH_BYTES.hex()} -> {V1_ORIG_BYTES.hex()}",
            patch_offset=V1_OFFSET,
        )
    else:
        apply_verified_inplace_patch(
            backend,
            sh,
            PATCH_BYTES,
            ORIG_BYTES,
            ORIG_MD5,
            ORIG_SHA1,
            f"0x{PATCH_OFFSET:08x} ({len(ORIG_BYTES)}B v3 rollback)",
            patch_offset=PATCH_OFFSET,
        )
    return 0


def cmd_drop_wbi(sh) -> int:
    wbi = inspect_wbi_state(sh)
    print(f"[*] 当前 /dev/nflasha5 magic={wbi['nflasha5_magic']} (hdr64 md5={wbi['nflasha5_hdr64_md5']})")
    print(f"[*] 检测到 image_drop 节点: {wbi['image_drop_paths']}")

    if wbi["nflasha5_magic"] not in ("WBI1", "WBI0"):
        print(f"[+] /dev/nflasha5 已处于非热启快照状态 ({wbi['nflasha5_magic']})，无需额外 drop。")
        return 0

    if not wbi["image_drop_paths"]:
        raise RuntimeError(
            "/dev/nflasha5 仍为 WBI 快照，但未找到内核官方 /proc/*/image_drop 节点；"
            "按安全红线拒绝直接写入 /dev/nflasha5。"
        )

    drop_node = wbi["image_drop_paths"][0]
    print(f"[*] 正在通过内核节点清理 Warm Boot 快照: echo 1 > {drop_node}")
    out = sh(f"echo 1 > {drop_node} && /bin/busybox sync && echo DROP_OK")
    if "DROP_OK" not in out:
        raise RuntimeError(f"写入 {drop_node} 失败: {out!r}")

    time.sleep(0.3)
    wbi_after = inspect_wbi_state(sh)
    print(
        f"[*] 清理后 /dev/nflasha5 magic={wbi_after['nflasha5_magic']} "
        f"(hdr64 md5={wbi_after['nflasha5_hdr64_md5']})"
    )
    if wbi_after["nflasha5_magic"] in ("WBI1", "WBI0"):
        raise RuntimeError(f"写入 {drop_node} 后 /dev/nflasha5 仍为 {wbi_after['nflasha5_magic']}")
    print("[+] Warm Boot 快照已清除，下次冷开机将加载新的 /system/av-cam.bin。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Safe USB Service Mode flasher/rollback for ILCE-7RM3 v3.10 14-bit BULB av-cam.bin"
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="Read-only pre-flight check")
    mode.add_argument("--flash", action="store_true", help="Dry-run on /log then in-place flash v3 av-cam.bin")
    mode.add_argument("--rollback", action="store_true", help="Restore original av-cam.bin via verified in-place patch")
    mode.add_argument("--drop-wbi", action="store_true", help="Invalidate Warm Boot snapshot via kernel /proc image_drop")
    ap.add_argument(
        "--restore-driver",
        action="store_true",
        help="Restore Windows native USBSTOR driver on exit (default keeps current temp libusb state)",
    )
    args = ap.parse_args()

    require_usb_runtime()
    seen_senser: set[int] = set()
    wait_cb = (lambda: ensure_service_mode_driver_ready(seen_senser)) if is_windows() else None

    with SonyDriverGuard(auto_restore=args.restore_driver):
        with open_usb_drivers() as driver:
            dev = ensure_service_terminal(driver, force=False, on_wait_senser=wait_cb)
            backend = SenserPlatformBackend(SonySenserCamera(dev))
            sh = lambda cmd, timeout=15: shell_command(dev, cmd, timeout=timeout)

            if args.status:
                status = probe_status(sh)
                print_status(status)
                return 0
            if args.flash:
                return cmd_flash(backend, sh)
            if args.rollback:
                return cmd_rollback(backend, sh)
            if args.drop_wbi:
                return cmd_drop_wbi(sh)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
