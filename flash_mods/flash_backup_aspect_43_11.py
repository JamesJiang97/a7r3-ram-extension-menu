#!/usr/bin/env python3
"""Safe USB Service Mode Backup.bin flasher & rollback for ILCE-7RM3 v3.10 4:3 & 1:1 aspect ratios.

Populates the 94 pre-allocated (zero/placeholder) 4:3 and 1:1 Backup properties in /setting/Backup.bin:
  - 12 JPEG L/M/S dimensions + pixel counts (0x0005028c..0x000502c7)
  - 6 aspect base/crop placeholders (0x000502ce..0x000502dc)
  - 4 JPEG buffer KB sizes (0x000500a6..0x000500a7, 0x00050259..0x0005025a)
  - 72 JPEG size estimate entries across L/M/S x FF/APSC x 6 qualities

Safety guarantees:
  - Verifies ILCE-7RM3 model ID (Backup 0x01070316 == 0x3f) and 7952x5304 slot before any write.
  - Saves full live Backup.bin and all 94 pre-write property values before modifying anything.
  - Aborts before writing if any property has an unexpected value or length.
  - Writes via Sony Senser writeBackup + saveBackup(0) and reads back all 94 properties to confirm.
  - Provides --rollback to restore exact original values.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

FLASH_MODS_DIR = Path(__file__).resolve().parent
REPO_ROOT = FLASH_MODS_DIR.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from deploy_ram import (  # noqa: E402
    SenserPlatformBackend,
    SonySenserCamera,
    ensure_service_terminal,
    open_usb_drivers,
    require_usb_runtime,
)
from win_usb_driver import (  # noqa: E402
    SonyDriverGuard,
    ensure_service_mode_driver_ready,
    is_windows,
)

MODEL_ID_PROP = 0x01070316
EXPECTED_MODEL_ID = b"\x3f"
FF_L_32_PROP = 0x000502BC
EXPECTED_FF_L_32 = bytes.fromhex("101fb81480938302")  # 7952x5304 (42177408)

OUT_DIR = FLASH_MODS_DIR / "out"
BACKUP_BIN_ORIG = OUT_DIR / "Backup_orig_before_aspect43_11.bin"
BACKUP_JSON_ORIG = OUT_DIR / "backup_aspect43_11_orig.json"

# All 94 verified (backup_id, orig_hex, new_hex, label) entries
ASPECT_BACKUP_ENTRIES: list[tuple[int, str, str, str]] = [
    # 12 JPEG L/M/S dimensions (u16 w, u16 h, u32 w*h)
    (0x000502BD, "0000000000000000", "a01bb814005b3c02", "FF L 4:3 (7072x5304)"),
    (0x000502C2, "0000000000000000", "f011780d8098f100", "FF M 4:3 (4592x3448)"),
    (0x000502C7, "0000000000000000", "d00d600a004e8f00", "FF S 4:3 (3536x2656)"),
    (0x000502B9, "0000000000000000", "b814b8144044ad01", "FF L 1:1 (5304x5304)"),
    (0x000502BE, "0000000000000000", "780d780d4068b500", "FF M 1:1 (3448x3448)"),
    (0x000502C3, "0000000000000000", "600a600a00a46b00", "FF S 1:1 (2656x2656)"),
    (0x00050290, "0000000000000000", "f011780d8098f100", "APSC L 4:3 (4592x3448)"),
    (0x00050295, "0000000000000000", "d00d600a004e8f00", "APSC M 4:3 (3536x2656)"),
    (0x0005029A, "0000000000000000", "0009c00600c03c00", "APSC S 4:3 (2304x1728)"),
    (0x0005028C, "0000000000000000", "780d780d4068b500", "APSC L 1:1 (3448x3448)"),
    (0x00050291, "0000000000000000", "600a600a00a46b00", "APSC M 1:1 (2656x2656)"),
    (0x00050296, "0000000000000000", "c006c00600902d00", "APSC S 1:1 (1728x1728)"),
    # 6 aspect base/crop placeholders (u16 w, u16 h)
    (0x000502DC, "04000300", "a01bb814", "Base L 4:3 (7072x5304)"),
    (0x000502D2, "04000300", "f011780d", "Base M 4:3 (4592x3448)"),
    (0x000502D7, "04000300", "d00d600a", "Base S 4:3 (3536x2656)"),
    (0x000502D8, "01000100", "b814b814", "Base L 1:1 (5304x5304)"),
    (0x000502CE, "01000100", "780d780d", "Base M 1:1 (3448x3448)"),
    (0x000502D3, "01000100", "600a600a", "Base S 1:1 (2656x2656)"),
    # 4 JPEG buffer-size KB slots (u32 KB)
    (0x000500A6, "00000000", "3f050000", "BufKB FF 4:3 (1343)"),
    (0x000500A7, "00000000", "f4030000", "BufKB APSC 4:3 (1012)"),
    (0x00050259, "00000000", "3f050000", "BufKB FF 1:1 (1343)"),
    (0x0005025A, "00000000", "f4030000", "BufKB APSC 1:1 (1012)"),
    # 72 JPEG size estimate slots (u32)
    (0x00050018, "00000000", "8b930000", "Est L FF q0 4:3"),
    (0x00050217, "00000000", "a86e0000", "Est L FF q0 1:1"),
    (0x0005011A, "00000000", "5e3e0000", "Est L APSC q0 4:3"),
    (0x00050102, "00000000", "c72e0000", "Est L APSC q0 1:1"),
    (0x00050019, "00000000", "445c0000", "Est L FF q1 4:3"),
    (0x00050218, "00000000", "33450000", "Est L FF q1 1:1"),
    (0x0005011B, "00000000", "fb260000", "Est L APSC q1 4:3"),
    (0x00050103, "00000000", "3c1d0000", "Est L APSC q1 1:1"),
    (0x0005001A, "00000000", "e0480000", "Est L FF q2 4:3"),
    (0x00050219, "00000000", "a8360000", "Est L FF q2 1:1"),
    (0x0005011C, "00000000", "2f1f0000", "Est L APSC q2 4:3"),
    (0x00050104, "00000000", "63170000", "Est L APSC q2 1:1"),
    (0x0005001B, "00000000", "222e0000", "Est L FF q3 4:3"),
    (0x0005021A, "00000000", "99220000", "Est L FF q3 1:1"),
    (0x0005011D, "00000000", "7d130000", "Est L APSC q3 4:3"),
    (0x00050105, "00000000", "9e0e0000", "Est L APSC q3 1:1"),
    (0x0005001C, "00000000", "2c300000", "Est L FF q4 4:3"),
    (0x0005021B, "00000000", "21240000", "Est L FF q4 1:1"),
    (0x0005011E, "00000000", "5a140000", "Est L APSC q4 4:3"),
    (0x00050106, "00000000", "430f0000", "Est L APSC q4 1:1"),
    (0x0005001D, "00000000", "1c1e0000", "Est L FF q5 4:3"),
    (0x0005021C, "00000000", "95160000", "Est L FF q5 1:1"),
    (0x0005011F, "00000000", "b80c0000", "Est L APSC q5 4:3"),
    (0x00050107, "00000000", "8a090000", "Est L APSC q5 1:1"),
    (0x0005002A, "00000000", "0d450000", "Est M FF q0 4:3"),
    (0x00050223, "00000000", "ca330000", "Est M FF q0 1:1"),
    (0x00050138, "00000000", "01290000", "Est M APSC q0 4:3"),
    (0x00050120, "00000000", "c11e0000", "Est M APSC q0 1:1"),
    (0x0005002B, "00000000", "282b0000", "Est M FF q1 4:3"),
    (0x00050224, "00000000", "5e200000", "Est M FF q1 1:1"),
    (0x00050139, "00000000", "a1190000", "Est M APSC q1 4:3"),
    (0x00050121, "00000000", "39130000", "Est M APSC q1 1:1"),
    (0x0005002C, "00000000", "ce230000", "Est M FF q2 4:3"),
    (0x00050225, "00000000", "db1a0000", "Est M FF q2 1:1"),
    (0x0005013A, "00000000", "43150000", "Est M APSC q2 4:3"),
    (0x00050122, "00000000", "f20f0000", "Est M APSC q2 1:1"),
    (0x0005002D, "00000000", "61160000", "Est M FF q3 4:3"),
    (0x00050226, "00000000", "c9100000", "Est M FF q3 1:1"),
    (0x0005013B, "00000000", "4a0d0000", "Est M APSC q3 4:3"),
    (0x00050123, "00000000", "f7090000", "Est M APSC q3 1:1"),
    (0x0005002E, "00000000", "4c170000", "Est M FF q4 4:3"),
    (0x00050227, "00000000", "79110000", "Est M FF q4 1:1"),
    (0x0005013C, "00000000", "d50d0000", "Est M APSC q4 4:3"),
    (0x00050124, "00000000", "600a0000", "Est M APSC q4 1:1"),
    (0x0005002F, "00000000", "8f0e0000", "Est M FF q5 4:3"),
    (0x00050228, "00000000", "eb0a0000", "Est M FF q5 1:1"),
    (0x0005013D, "00000000", "a5080000", "Est M APSC q5 4:3"),
    (0x00050125, "00000000", "7c060000", "Est M APSC q5 1:1"),
    (0x0005003C, "00000000", "ec2d0000", "Est S FF q0 4:3"),
    (0x0005022F, "00000000", "71220000", "Est S FF q0 1:1"),
    (0x00050156, "00000000", "70130000", "Est S APSC q0 4:3"),
    (0x0005013E, "00000000", "940e0000", "Est S APSC q0 1:1"),
    (0x0005003D, "00000000", "b41c0000", "Est S FF q1 4:3"),
    (0x00050230, "00000000", "87150000", "Est S FF q1 1:1"),
    (0x00050157, "00000000", "260c0000", "Est S APSC q1 4:3"),
    (0x0005013F, "00000000", "1d090000", "Est S APSC q1 1:1"),
    (0x0005003E, "00000000", "6d180000", "Est S FF q2 4:3"),
    (0x00050231, "00000000", "52120000", "Est S FF q2 1:1"),
    (0x00050158, "00000000", "570a0000", "Est S APSC q2 4:3"),
    (0x00050140, "00000000", "c1070000", "Est S APSC q2 1:1"),
    (0x0005003F, "00000000", "440f0000", "Est S FF q3 4:3"),
    (0x00050232, "00000000", "730b0000", "Est S FF q3 1:1"),
    (0x00050159, "00000000", "76060000", "Est S APSC q3 4:3"),
    (0x00050141, "00000000", "d9040000", "Est S APSC q3 1:1"),
    (0x00050040, "00000000", "2c100000", "Est S FF q4 4:3"),
    (0x00050233, "00000000", "210c0000", "Est S FF q4 1:1"),
    (0x0005015A, "00000000", "d8060000", "Est S APSC q4 4:3"),
    (0x00050142, "00000000", "22050000", "Est S APSC q4 1:1"),
    (0x00050041, "00000000", "1b0a0000", "Est S FF q5 4:3"),
    (0x00050234, "00000000", "94070000", "Est S FF q5 1:1"),
    (0x0005015B, "00000000", "47040000", "Est S APSC q5 4:3"),
    (0x00050143, "00000000", "35030000", "Est S APSC q5 1:1"),
]


def assert_camera_identity(backend: SenserPlatformBackend) -> None:
    """Verify ILCE-7RM3 Backup IDs before reading or modifying anything."""
    mid = backend.readBackup(MODEL_ID_PROP)
    if mid != EXPECTED_MODEL_ID:
        raise RuntimeError(
            f"机型校验失败：Backup 0x{MODEL_ID_PROP:08x}={mid.hex()} != {EXPECTED_MODEL_ID.hex()}"
        )
    ff_l_32 = backend.readBackup(FF_L_32_PROP)
    if ff_l_32 != EXPECTED_FF_L_32:
        raise RuntimeError(
            f"基准分辨率校验失败：Backup 0x{FF_L_32_PROP:08x}={ff_l_32.hex()} != {EXPECTED_FF_L_32.hex()}"
        )
    region = backend.getBackupStatus()[0x14:].decode("latin1", "replace").rstrip("\0")
    print(f"[+] 机型校验通过 : ILCE-7RM3 (0x{mid.hex()}), Region={region}, FF L 3:2=7952x5304")


def scan_properties(backend: SenserPlatformBackend) -> dict:
    """Read all 94 target properties and classify their state."""
    orig_cnt = 0
    new_cnt = 0
    unexpected = []
    snapshots: list[dict] = []

    for bid, orig_hex, new_hex, label in ASPECT_BACKUP_ENTRIES:
        cur = backend.readBackup(bid)
        cur_hex = cur.hex()
        snapshots.append({"id": f"0x{bid:08x}", "label": label, "value_hex": cur_hex})
        if cur_hex == orig_hex:
            orig_cnt += 1
        elif cur_hex == new_hex:
            new_cnt += 1
        else:
            unexpected.append((bid, label, cur_hex, orig_hex, new_hex))

    if unexpected:
        state = "UNKNOWN"
    elif new_cnt == len(ASPECT_BACKUP_ENTRIES):
        state = "PATCHED_43_11"
    elif orig_cnt == len(ASPECT_BACKUP_ENTRIES):
        state = "ORIGINAL"
    else:
        state = "PARTIAL_KNOWN"

    return {
        "state": state,
        "total": len(ASPECT_BACKUP_ENTRIES),
        "orig_cnt": orig_cnt,
        "new_cnt": new_cnt,
        "unexpected": unexpected,
        "snapshots": snapshots,
    }


def save_live_backup(backend: SenserPlatformBackend, snapshots: list[dict]) -> None:
    """Save full Backup.bin and 94-entry JSON snapshot without overwriting existing baseline files."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not BACKUP_BIN_ORIG.exists():
        raw_bkp = backend.getBackupData()
        BACKUP_BIN_ORIG.write_bytes(raw_bkp)
        print(f"[+] 已保存机内完整 Backup.bin 备份: {BACKUP_BIN_ORIG} ({len(raw_bkp)} bytes)")
    else:
        print(f"[*] 保留已有完整备份: {BACKUP_BIN_ORIG}")

    if not BACKUP_JSON_ORIG.exists():
        BACKUP_JSON_ORIG.write_text(json.dumps(snapshots, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[+] 已保存 94 项初始参数快照: {BACKUP_JSON_ORIG}")
    else:
        print(f"[*] 保留已有初始参数快照: {BACKUP_JSON_ORIG}")


def write_properties_with_verify(backend: SenserPlatformBackend, use_new: bool) -> None:
    """Write either new (4:3/1:1) or original values and verify all 94 readbacks."""
    to_write: list[tuple[int, bytes, str]] = []
    for bid, orig_hex, new_hex, label in ASPECT_BACKUP_ENTRIES:
        target = bytes.fromhex(new_hex if use_new else orig_hex)
        to_write.append((bid, target, label))

    def _do_writes(items: list[tuple[int, bytes, str]]) -> None:
        for bid, val, _ in items:
            backend.writeBackup(bid, val)

    # Probe write on first item; if protection blocks writeBackup, temporarily disable Backup ID1 protection.
    first_bid, first_val, _ = to_write[0]
    try:
        backend.writeBackup(first_bid, first_val)
        _do_writes(to_write[1:])
    except Exception:
        print("[*] writeBackup 需要解除保护，临时关闭 Backup 写保护后重试...")
        backend.setBackupProtection(False)
        try:
            _do_writes(to_write)
        finally:
            backend.setBackupProtection(True)

    print("[*] 正在同步保存到 /setting/Backup.bin (saveBackup(0))...")
    backend.syncBackup()

    print("[*] 正在逐一读回校验全部 94 项属性...")
    mismatches = []
    for bid, expected, label in to_write:
        got = backend.readBackup(bid)
        if got != expected:
            mismatches.append((bid, label, got.hex(), expected.hex()))
    if mismatches:
        raise RuntimeError(f"写后校验失败 ({len(mismatches)} 项不匹配): {mismatches[:5]!r}")
    print(f"[+] 94/94 项 Backup 属性读写校验全部通过!")


def cmd_status(backend: SenserPlatformBackend) -> int:
    assert_camera_identity(backend)
    info = scan_properties(backend)
    print(
        f"[*] Backup 4:3/1:1 状态: {info['state']} "
        f"(total={info['total']}, orig={info['orig_cnt']}, patched={info['new_cnt']}, "
        f"unexpected={len(info['unexpected'])})"
    )
    if info["unexpected"]:
        for bid, label, cur_hex, orig_hex, new_hex in info["unexpected"][:10]:
            print(f"    [!] 0x{bid:08x} ({label}): cur={cur_hex}, orig={orig_hex}, new={new_hex}")
        return 1
    return 0


def cmd_flash(backend: SenserPlatformBackend) -> int:
    assert_camera_identity(backend)
    info = scan_properties(backend)
    print(
        f"[*] 当前 Backup 4:3/1:1 状态: {info['state']} "
        f"(orig={info['orig_cnt']}, patched={info['new_cnt']}, unexpected={len(info['unexpected'])})"
    )
    if info["unexpected"]:
        raise RuntimeError(
            f"拒绝写入：存在 {len(info['unexpected'])} 项非预期值，例如 {info['unexpected'][:3]!r}"
        )

    save_live_backup(backend, info["snapshots"])
    if info["state"] == "PATCHED_43_11":
        print("[+] 机内 Backup.bin 已全部写入 4:3/1:1 参数，无需重复写入。")
        return 0

    write_properties_with_verify(backend, use_new=True)
    return 0


def cmd_rollback(backend: SenserPlatformBackend) -> int:
    assert_camera_identity(backend)
    info = scan_properties(backend)
    print(
        f"[*] 当前 Backup 4:3/1:1 状态: {info['state']} "
        f"(orig={info['orig_cnt']}, patched={info['new_cnt']}, unexpected={len(info['unexpected'])})"
    )
    if info["unexpected"]:
        raise RuntimeError(
            f"拒绝回滚：存在 {len(info['unexpected'])} 项非预期值，例如 {info['unexpected'][:3]!r}"
        )
    if info["state"] == "ORIGINAL":
        print("[+] 机内 Backup.bin 已经处于原厂值状态，无需回滚。")
        return 0

    write_properties_with_verify(backend, use_new=False)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Safe USB Service Mode Backup.bin flasher/rollback for ILCE-7RM3 v3.10 4:3 & 1:1"
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="Read-only check of 94 Backup aspect entries")
    mode.add_argument("--flash", action="store_true", help="Backup live Backup.bin then write 94 4:3/1:1 entries")
    mode.add_argument("--rollback", action="store_true", help="Restore all 94 entries to factory original values")
    ap.add_argument(
        "--restore-driver",
        action="store_true",
        help="Restore Windows native USBSTOR driver on exit",
    )
    args = ap.parse_args()

    require_usb_runtime()
    seen_senser: set[int] = set()
    wait_cb = (lambda: ensure_service_mode_driver_ready(seen_senser)) if is_windows() else None

    with SonyDriverGuard(auto_restore=args.restore_driver):
        with open_usb_drivers() as driver:
            dev = ensure_service_terminal(driver, force=False, on_wait_senser=wait_cb)
            backend = SenserPlatformBackend(SonySenserCamera(dev))

            if args.status:
                return cmd_status(backend)
            if args.flash:
                return cmd_flash(backend)
            if args.rollback:
                return cmd_rollback(backend)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
