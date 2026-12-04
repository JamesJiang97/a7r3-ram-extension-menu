#!/usr/bin/env python3
"""Offline builder / verifier for the ILCE-7RM3 v3.10 av-cam.bin 1:1 aspect patch ("1x1 v1").

Base image : the v3 14-bit BULB av-cam.bin (sha256 49d113aa...), 18,268,416 bytes.
Problem    : the IDT (distortion / shading / capture) pipeline maps the request aspect
             field [req+0x30] (0=16:9, 1=4:3, 2=3:2, 3=1:1) to an internal IDT aspect
             (2, 0, 1, **4**).  Value 4 is rejected by >= 14 downstream `idt_aspect <= 2`
             checks, which sets error flag 0x04000000 and reboots the camera on shutter.
             Downstream code itself already treats 4 as an alias of 0 (0x56b250: 4 -> 0),
             so this patch maps 1:1 to 0 (= the 4:3 path) at the four conversion sites.

Patched spans (2 bytes each, Thumb `movs rX,#4` -> `movs rX,#0`):
  0x00564244  0423 -> 0023   (movs r3,#4 -> #0)   function 0x564122
  0x00564610  0423 -> 0023   (movs r3,#4 -> #0)   function 0x5644a4
  0x0056b230  0422 -> 0022   (movs r2,#4 -> #0)   function 0x56b1f4
  0x0056b7f8  0422 -> 0022   (movs r2,#4 -> #0)   function 0x56b7b0

Usage:
  python flash_mods/patch_avcam_1x1.py                 # build flash_mods/out/av-cam_1x1.bin
  python flash_mods/patch_avcam_1x1.py --verify FILE   # check a built image
Input defaults to firmware/system/av-cam.bin (override: --input or env A7R3_AVCAM_V3).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = Path(os.environ.get("A7R3_AVCAM_V3", REPO_ROOT / "firmware" / "system" / "av-cam.bin"))
DEFAULT_OUTPUT = REPO_ROOT / "flash_mods" / "out" / "av-cam_1x1.bin"

EXPECTED_SIZE = 18268416
V3_SHA256 = "49d113aab9af432c9acd40a53cc563fd6e4c9ff5024674d3a9af128c2ce32f20"

# (offset, old bytes, new bytes)
PATCHES: tuple[tuple[int, bytes, bytes], ...] = (
    (0x00564244, bytes.fromhex("0423"), bytes.fromhex("0023")),
    (0x00564610, bytes.fromhex("0423"), bytes.fromhex("0023")),
    (0x0056B230, bytes.fromhex("0422"), bytes.fromhex("0022")),
    (0x0056B7F8, bytes.fromhex("0422"), bytes.fromhex("0022")),
)


def digests(data: bytes) -> dict[str, str]:
    return {
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def apply_patches(base: bytes) -> bytes:
    if len(base) != EXPECTED_SIZE:
        raise ValueError(f"size {len(base)} != {EXPECTED_SIZE}")
    if hashlib.sha256(base).hexdigest() != V3_SHA256:
        raise ValueError("input is not the v3 14-bit BULB av-cam.bin (sha256 mismatch)")
    out = bytearray(base)
    for off, old, new in PATCHES:
        if bytes(out[off : off + len(old)]) != old:
            raise ValueError(f"0x{off:08x}: expected {old.hex()}, found {out[off:off+len(old)].hex()}")
        out[off : off + len(new)] = new
    return bytes(out)


def expected_digests(base_path: Path = DEFAULT_INPUT) -> dict[str, str]:
    return digests(apply_patches(base_path.read_bytes()))


def verify(base: bytes, patched: bytes) -> list[str]:
    errors: list[str] = []
    if len(patched) != EXPECTED_SIZE:
        errors.append(f"size {len(patched)} != {EXPECTED_SIZE}")
        return errors
    diff = [i for i in range(len(base)) if base[i] != patched[i]]
    allowed: set[int] = set()
    for off, old, new in PATCHES:
        for k in range(len(old)):
            if old[k] != new[k]:
                allowed.add(off + k)
    if set(diff) != allowed:
        errors.append(f"differing offsets {[hex(i) for i in diff]} != expected {[hex(i) for i in sorted(allowed)]}")
    for off, _old, new in PATCHES:
        if patched[off : off + len(new)] != new:
            errors.append(f"0x{off:08x} does not contain {new.hex()}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="v3 av-cam.bin (default: firmware/system/av-cam.bin)")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--verify", type=Path, help="verify an already built image against --input and exit")
    args = ap.parse_args()

    base = args.input.read_bytes()
    expected = apply_patches(base)
    if args.verify:
        patched = args.verify.read_bytes()
        errs = verify(base, patched)
        if patched != expected:
            errs.append("content differs from the expected patched image")
        if errs:
            print("[!] verify FAILED:")
            for e in errs:
                print("    -", e)
            return 1
        print("[+] verify OK:", digests(patched))
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(expected)
    print(f"[+] wrote {args.output} ({len(expected)} bytes)")
    for off, old, new in PATCHES:
        print(f"    0x{off:08x}: {old.hex()} -> {new.hex()}")
    print("   ", digests(expected))
    return 0


if __name__ == "__main__":
    sys.exit(main())
