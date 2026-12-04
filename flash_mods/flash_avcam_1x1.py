#!/usr/bin/env python3
"""Safe in-place flasher / rollback for the 1:1 aspect av-cam.bin patch (see patch_avcam_1x1.py).

Base on the camera MUST be the v3 14-bit BULB image (sha256 49d113aa...).  The four 2-byte spans
are applied one at a time; the expected MD5/SHA-1 after every step is computed offline from the
local copy of the v3 image, so the state of /system/av-cam.bin is always recognisable (even after
an interrupted run) and --rollback walks back down to v3 one verified step at a time.

Safety (same as flash_avcam_14bit_bulb.py): never touches nflashaB0 / partition table, strict
/system and /log mount checks, mandatory dry-run on /log/av-cam.test of the whole sequence, O_RDWR
in-place writes that first compare the expected old bytes, fsync, full-file MD5 + SHA-1 after
every step.  The new av-cam.bin is only loaded on a COLD boot: use --drop-wbi afterwards.

  python flash_mods/flash_avcam_1x1.py --status
  python flash_mods/flash_avcam_1x1.py --flash
  python flash_mods/flash_avcam_1x1.py --rollback
  python flash_mods/flash_avcam_1x1.py --drop-wbi
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

FLASH_MODS_DIR = Path(__file__).resolve().parent
if str(FLASH_MODS_DIR) not in sys.path:
    sys.path.insert(0, str(FLASH_MODS_DIR))

import flash_avcam_14bit_bulb as fa  # noqa: E402
import patch_avcam_1x1 as pp  # noqa: E402


def build_steps(base: bytes) -> list[dict]:
    """steps[0] = v3 base, steps[i] = base with the first i patches applied (+ digests)."""
    if len(base) != pp.EXPECTED_SIZE or hashlib.sha256(base).hexdigest() != pp.V3_SHA256:
        raise RuntimeError("local firmware/system/av-cam.bin is not the v3 14-bit BULB image")
    img = bytearray(base)
    steps = [{"n": 0, **_dig(bytes(img))}]
    for i, (off, old, new) in enumerate(pp.PATCHES, start=1):
        if bytes(img[off : off + len(old)]) != old:
            raise RuntimeError(f"0x{off:08x}: unexpected local bytes")
        img[off : off + len(new)] = new
        steps.append({"n": i, **_dig(bytes(img))})
    return steps


def _dig(b: bytes) -> dict:
    return {"md5": hashlib.md5(b).hexdigest(), "sha1": hashlib.sha1(b).hexdigest()}


def classify(info: dict, steps: list[dict]) -> int | None:
    """Return the number of applied patches (0..4) or None if the file is unknown."""
    if not info.get("exists") or info.get("size") != pp.EXPECTED_SIZE:
        return None
    for s in steps:
        if info["md5"] == s["md5"] and info["sha1"] == s["sha1"]:
            return s["n"]
    return None


def run_step(backend, sh, target: str, idx: int, forward: bool, want: dict, label: str) -> None:
    """Apply (forward) or revert patch #idx on `target` with ELF verify-then-write, then check hashes."""
    off, old, new = pp.PATCHES[idx]
    expect_old, write_new = (old, new) if forward else (new, old)
    elf = fa.build_file_patch_elf(target, off, expect_old, write_new)
    elf_path = fa.TMPBT_TEST_ELF if target == fa.DRYRUN_PATH else fa.TMPBT_REAL_ELF
    fa.upload_tmpbt(backend, sh, elf_path, elf, executable=True)
    try:
        out = sh(f"{elf_path}; echo PATCH_RC=$?", timeout=30)
        if "PATCH_RC=0" not in out:
            raise RuntimeError(f"{label}: patch step failed: {out!r}")
        sh("/bin/busybox sync", timeout=30)
    finally:
        sh(f"/bin/busybox rm -f {elf_path}")
    info = fa.parse_file_hashes(sh, target, timeout=90)
    if info["size"] != pp.EXPECTED_SIZE or info["md5"] != want["md5"] or info["sha1"] != want["sha1"]:
        raise RuntimeError(f"{label}: hash mismatch after step: got={info!r} want={want!r}")
    print(f"[+] {label}: ok (md5={info['md5']})")


def walk(backend, sh, steps: list[dict], cur: int, goal: int) -> None:
    """Move /system/av-cam.bin from `cur` applied patches to `goal` (dry-run on /log first)."""
    if cur == goal:
        return
    fa.check_tmpbt_space(sh, 1024 * 1024)
    seq = list(range(cur, goal)) if goal > cur else list(range(cur - 1, goal - 1, -1))
    forward = goal > cur

    print(f"[*] [Dry-Run] cp {fa.TARGET_PATH} -> {fa.DRYRUN_PATH}")
    sh(f"/bin/busybox rm -f {fa.DRYRUN_PATH} {fa.TMPBT_TEST_ELF}")
    cp = sh(f"/bin/busybox cp {fa.TARGET_PATH} {fa.DRYRUN_PATH} && /bin/busybox sync && echo CP_OK", timeout=90)
    if "CP_OK" not in cp:
        sh(f"/bin/busybox rm -f {fa.DRYRUN_PATH} && /bin/busybox sync")
        raise RuntimeError(f"dry-run copy failed: {cp!r}")
    try:
        for idx in seq:
            n_after = idx + 1 if forward else idx
            run_step(backend, sh, fa.DRYRUN_PATH, idx, forward, steps[n_after], f"[Dry-Run] patch #{idx + 1}")
    finally:
        sh(f"/bin/busybox rm -f {fa.DRYRUN_PATH} {fa.TMPBT_TEST_ELF} && /bin/busybox sync", timeout=30)

    for idx in seq:
        n_after = idx + 1 if forward else idx
        run_step(backend, sh, fa.TARGET_PATH, idx, forward, steps[n_after], f"[Real] patch #{idx + 1}")


def status(sh, steps: list[dict]) -> tuple[dict, int | None]:
    st = fa.probe_status(sh)
    fa.print_status(st)
    n = classify(st["avcam"], steps)
    names = {0: "V3 (14-bit BULB only)", len(pp.PATCHES): "V3 + 1:1 patch (all %d steps)" % len(pp.PATCHES)}
    print(f"[*] 1:1 patch state: {names.get(n, f'PARTIAL {n}/{len(pp.PATCHES)}' if n is not None else 'UNKNOWN')}")
    return st, n


def main() -> int:
    ap = argparse.ArgumentParser(description="Flash / rollback the 1:1 aspect av-cam.bin patch")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--flash", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    mode.add_argument("--drop-wbi", action="store_true")
    ap.add_argument("--base", type=Path, default=pp.DEFAULT_INPUT, help="local v3 av-cam.bin")
    args = ap.parse_args()

    steps = build_steps(args.base.read_bytes())
    fa.require_usb_runtime()
    with fa.SonyDriverGuard(auto_restore=False):
        with fa.open_usb_drivers() as driver:
            dev = fa.ensure_service_terminal(driver, force=False, on_wait_senser=None)
            backend = fa.SenserPlatformBackend(fa.SonySenserCamera(dev))
            sh = lambda cmd, timeout=15: fa.shell_command(dev, cmd, timeout=timeout)

            if args.drop_wbi:
                return fa.cmd_drop_wbi(sh)

            st, n = status(sh, steps)
            if args.status:
                return 0
            if n is None:
                raise RuntimeError("refusing: /system/av-cam.bin is neither the v3 base nor a known 1:1 step")
            fa.assert_mounts_ready(st)
            goal = len(pp.PATCHES) if args.flash else 0
            if n == goal:
                print("[+] already in the requested state, nothing to do.")
                return 0
            walk(backend, sh, steps, n, goal)
            print("[+] done. Cold-boot needed: run --drop-wbi, then power-cycle (battery out/in).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
