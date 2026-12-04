#!/usr/bin/env python3
"""Offline patcher & verifier for ILCE-7RM3 v3.10 14-bit BULB mode (v3).

Patches partition_3/av-cam.bin (RTOS binary) in a single 96-byte contiguous span
at file offset 0x00345AFE..0x00345B5D (9 diff bytes, inside 1 FAT sector 0x345A00..0x345BFF):
  - 0x345afe: beq #0x345b56 (2ad0) -> beq #0x345b0c (05d0)
  - 0x345b0a: b #0x345b56   (24e0) -> nop           (00bf)
  - 0x345b14: cbnz r3, #0x345b5e (1bbb) -> cbnz r3, #0x345b56 (fbb9)
  - 0x345b56..0x345b5d: ldrb.w r3,[r4,#0x7f6]; cmp r3,#0; beq #0x345b0c
                        (94f8f637002bd6d0)
                     -> ldr.w r3,[r4,#0x1b8]; cmp r3,#0; beq #0x345b16
                        (d4f8b831002bdbd0)

This bypasses the BULB [r4 + #0x7f6] and pre-exposure [r4 + #0x6390] locks while
preserving automatic 12-bit fallback when SET_LONG_EXP_NR ([r4 + #0x1b8]) is ON.

NEVER touches nflashaB0 (boot partition) or the partition table.
"""

from __future__ import annotations

import argparse
import os
import hashlib
import sys
from pathlib import Path

EXPECTED_SIZE = 18268416  # 0x116c100
EXPECTED_ORIG_SHA256 = "35e3ff3f931fa725928ab8c7493d4b9842e1f90c3fa7b90ab4e23274256dd800"
EXPECTED_PATCHED_SHA256 = "49d113aab9af432c9acd40a53cc563fd6e4c9ff5024674d3a9af128c2ce32f20"
PATCH_OFFSET = 0x00345AFE
ORIG_BYTES = bytes.fromhex(
    "2ad090f8783013f0400f29d024e004f5c643d3f890301bbbd4f8f4344e2b0ad0"
    "04dc0b2b05d0352b1ad106e04f2b17d105e0372304e0502302e0382300e05123"
    "c4f8f434d4f8f404c7f7cbfe0123c4f8ac39c4f86c0770bd94f8f637002bd6d0"
)
PATCH_BYTES = bytes.fromhex(
    "05d090f8783013f0400f29d000bf04f5c643d3f89030fbb9d4f8f4344e2b0ad0"
    "04dc0b2b05d0352b1ad106e04f2b17d105e0372304e0502302e0382300e05123"
    "c4f8f434d4f8f404c7f7cbfe0123c4f8ac39c4f86c0770bdd4f8b831002bdbd0"
)
WINDOW_OFFSET = 0x00345AFE
EXPECTED_ORIG_WINDOW = ORIG_BYTES
EXPECTED_PATCHED_WINDOW = PATCH_BYTES

DEFAULT_INPUT = os.environ.get(
    "A7R3_AVCAM_ORIG",
    str(Path(__file__).resolve().parent.parent / "firmware" / "partition_3" / "av-cam.bin"),
)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "out" / "av-cam_14bit_bulb.bin"


def sha256_bytes(data: bytes | bytearray) -> str:
    """Return lowercase SHA-256 hex digest of a buffer."""
    return hashlib.sha256(data).hexdigest()


def diff_offsets(a: bytes | bytearray, b: bytes | bytearray) -> list[int]:
    """Return sorted byte offsets where two equal-length buffers differ."""
    if len(a) != len(b):
        raise ValueError(f"Length mismatch: {len(a)} != {len(b)}")
    return [i for i in range(len(a)) if a[i] != b[i]]


def verify_original(orig_data: bytes, input_path: Path) -> str:
    """Validate original av-cam.bin size, SHA-256, and target window."""
    if len(orig_data) != EXPECTED_SIZE:
        raise ValueError(
            f"Unexpected input size for {input_path}: {len(orig_data)} != {EXPECTED_SIZE}"
        )
    orig_sha = sha256_bytes(orig_data)
    if orig_sha != EXPECTED_ORIG_SHA256:
        raise ValueError(
            f"SHA-256 mismatch for {input_path}:\n"
            f"  got:      {orig_sha}\n"
            f"  expected: {EXPECTED_ORIG_SHA256}"
        )
    win = orig_data[WINDOW_OFFSET : WINDOW_OFFSET + len(EXPECTED_ORIG_WINDOW)]
    if win != EXPECTED_ORIG_WINDOW:
        raise ValueError(
            f"Context window mismatch at 0x{WINDOW_OFFSET:08x}: "
            f"{win.hex()} != {EXPECTED_ORIG_WINDOW.hex()}"
        )
    if orig_data[PATCH_OFFSET : PATCH_OFFSET + len(ORIG_BYTES)] != ORIG_BYTES:
        raise ValueError(f"Expected {ORIG_BYTES.hex()} at 0x{PATCH_OFFSET:08x}")
    return orig_sha


def run_verify(patched_path: Path, input_path: Path) -> int:
    """Verify a patched av-cam.bin image."""
    if not patched_path.is_file():
        print(f"ERROR: Patched file not found: {patched_path}", file=sys.stderr)
        return 1

    patched_data = patched_path.read_bytes()
    if len(patched_data) != EXPECTED_SIZE:
        print(
            f"ERROR: Unexpected size for {patched_path}: {len(patched_data)} != {EXPECTED_SIZE}",
            file=sys.stderr,
        )
        return 1

    win = patched_data[WINDOW_OFFSET : WINDOW_OFFSET + len(EXPECTED_PATCHED_WINDOW)]
    if win != EXPECTED_PATCHED_WINDOW:
        print(
            f"ERROR: Patched context window mismatch at 0x{WINDOW_OFFSET:08x}: "
            f"{win.hex()} != {EXPECTED_PATCHED_WINDOW.hex()}",
            file=sys.stderr,
        )
        return 1

    patched_sha = sha256_bytes(patched_data)
    if patched_sha != EXPECTED_PATCHED_SHA256:
        print(
            f"ERROR: Patched SHA-256 mismatch:\n"
            f"  got:      {patched_sha}\n"
            f"  expected: {EXPECTED_PATCHED_SHA256}",
            file=sys.stderr,
        )
        return 1

    print(
        f"Verified window : OK (0x{PATCH_OFFSET:08x}, {len(PATCH_BYTES)}-byte span)"
    )
    print(f"Patched size    : {len(patched_data)} bytes")
    print(f"Patched SHA-256 : {patched_sha}")

    if input_path.is_file():
        orig_data = input_path.read_bytes()
        verify_original(orig_data, input_path)
        diffs = diff_offsets(orig_data, patched_data)
        expected_diffs = [
            PATCH_OFFSET + i
            for i in range(len(ORIG_BYTES))
            if ORIG_BYTES[i] != PATCH_BYTES[i]
        ]
        if diffs != expected_diffs:
            print(
                f"ERROR: Diff offsets mismatch: got {[hex(x) for x in diffs]}, "
                f"expected {[hex(x) for x in expected_diffs]}",
                file=sys.stderr,
            )
            return 1
        print(f"Diff vs input   : exact {len(diffs)}-byte diff at {[hex(x) for x in diffs]}")
    else:
        print(f"Note: original input not found at {input_path}; skipped full-file diff.")

    return 0


def run_patch(input_path: Path, output_path: Path) -> int:
    """Validate original av-cam.bin, apply 2-byte patch, and write output."""
    if not input_path.is_file():
        print(f"ERROR: Input file not found: {input_path}", file=sys.stderr)
        return 1

    if input_path.resolve() == output_path.resolve():
        print(
            "ERROR: Refusing to overwrite original input file; specify a distinct --output path.",
            file=sys.stderr,
        )
        return 1

    orig_data = input_path.read_bytes()
    orig_sha = verify_original(orig_data, input_path)

    buf = bytearray(orig_data)
    buf[PATCH_OFFSET : PATCH_OFFSET + len(PATCH_BYTES)] = PATCH_BYTES

    win = bytes(buf[WINDOW_OFFSET : WINDOW_OFFSET + len(EXPECTED_PATCHED_WINDOW)])
    if win != EXPECTED_PATCHED_WINDOW:
        raise RuntimeError("Patched window verification failed unexpectedly.")

    diffs = diff_offsets(orig_data, buf)
    expected_diffs = [
        PATCH_OFFSET + i
        for i in range(len(ORIG_BYTES))
        if ORIG_BYTES[i] != PATCH_BYTES[i]
    ]
    if diffs != expected_diffs:
        raise RuntimeError(
            f"Unexpected diff offsets: {[hex(x) for x in diffs]} != {[hex(x) for x in expected_diffs]}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(buf)
    patched_sha = sha256_bytes(buf)
    if patched_sha != EXPECTED_PATCHED_SHA256:
        raise RuntimeError(
            f"Unexpected patched SHA-256: {patched_sha} != {EXPECTED_PATCHED_SHA256}"
        )

    print(f"Input path      : {input_path}")
    print(f"Original SHA-256: {orig_sha}")
    print(
        f"Patch applied   : 0x{PATCH_OFFSET:08x} ({len(PATCH_BYTES)}-byte span, {len(diffs)} changed bytes)"
    )
    print(f"Diff offsets    : {[hex(x) for x in diffs]}")
    print(f"Output path     : {output_path}")
    print(f"Patched SHA-256 : {patched_sha}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Offline ILCE-7RM3 v3.10 14-bit BULB patcher for partition_3/av-cam.bin"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(DEFAULT_INPUT),
        help=f"Path to original av-cam.bin (default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Path to write patched binary (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        default=None,
        metavar="PATCHED_BIN",
        help="Verify an already patched av-cam.bin instead of generating one",
    )
    args = parser.parse_args()

    try:
        if args.verify is not None:
            return run_verify(args.verify, args.input)
        return run_patch(args.input, args.output)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
