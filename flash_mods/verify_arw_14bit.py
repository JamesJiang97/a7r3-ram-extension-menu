#!/usr/bin/env python3
"""Pixel-level 14-bit vs 12-bit verifier for Sony ARW RAW files.

Parses little-endian TIFF/ARW IFDs, extracts metadata (Model, ExposureTime,
ISO, Compression, BitsPerSample, BlackLevel, WhiteLevel), and for uncompressed
RAW (Compression == 1) computes modulo-4 ADC distribution and histogram
continuity to distinguish true 14-bit ADC readout from 12-bit shifted data.
"""

from __future__ import annotations

import argparse
import array
from dataclasses import dataclass
from pathlib import Path
import struct
import sys

# TIFF tags
TAG_NEW_SUBFILE_TYPE = 254
TAG_IMAGE_WIDTH = 256
TAG_IMAGE_LENGTH = 257
TAG_BITS_PER_SAMPLE = 258
TAG_COMPRESSION = 259
TAG_MODEL = 272
TAG_STRIP_OFFSETS = 273
TAG_STRIP_BYTE_COUNTS = 279
TAG_SUB_IFDS = 330
TAG_EXPOSURE_TIME = 33434
TAG_EXIF_IFD = 34665
TAG_ISO_SPEED_RATINGS = 34855
TAG_BLACK_LEVEL = 50714
TAG_WHITE_LEVEL = 50717

TIFF_TYPE_INFO = {
    1: ("B", 1),   # BYTE
    2: ("B", 1),   # ASCII
    3: ("H", 2),   # SHORT
    4: ("I", 4),   # LONG
    5: ("II", 8),  # RATIONAL
    7: ("B", 1),   # UNDEFINED
    9: ("i", 4),   # SLONG
    10: ("ii", 8), # SRATIONAL
    13: ("I", 4),  # IFD
}


@dataclass
class ArwReport:
    """Structured analysis result for one ARW/TIFF buffer."""

    name: str
    model: str
    exposure_str: str
    iso: int | None
    width: int
    height: int
    bits_per_sample: int | None
    compression: int | None
    black_level: int
    white_level: int | None
    midtone_count: int
    mod4_counts: tuple[int, int, int, int] | None
    mod4_pcts: tuple[float, float, float, float] | None
    hist_continuity: float | None
    verdict: str


def _read_tag_value(data: bytes, ttype: int, count: int, raw_val_field: bytes):
    """Decode a single little-endian TIFF tag value (inline or external)."""
    if ttype not in TIFF_TYPE_INFO:
        return None
    fmt_unit, unit_size = TIFF_TYPE_INFO[ttype]
    total_size = count * unit_size
    if total_size <= 4:
        buf = raw_val_field[:total_size]
    else:
        offset = struct.unpack_from("<I", raw_val_field, 0)[0]
        if offset + total_size > len(data):
            return None
        buf = data[offset : offset + total_size]

    if ttype == 2:  # ASCII
        return buf.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()

    if fmt_unit in ("II", "ii"):
        vals = []
        sub_fmt = "<" + fmt_unit
        for i in range(count):
            num, den = struct.unpack_from(sub_fmt, buf, i * 8)
            vals.append((num, den))
        return vals[0] if count == 1 else vals

    vals = list(struct.unpack_from(f"<{count}{fmt_unit}", buf, 0))
    return vals[0] if count == 1 else vals


def _parse_ifd(data: bytes, offset: int) -> dict[int, object]:
    """Parse one little-endian TIFF IFD at `offset`."""
    if offset <= 0 or offset + 2 > len(data):
        return {}
    entry_count = struct.unpack_from("<H", data, offset)[0]
    tags: dict[int, object] = {}
    pos = offset + 2
    for _ in range(entry_count):
        if pos + 12 > len(data):
            break
        tag, ttype, count = struct.unpack_from("<HHI", data, pos)
        raw_val_field = data[pos + 8 : pos + 12]
        tags[tag] = _read_tag_value(data, ttype, count, raw_val_field)
        pos += 12
    return tags


def _as_int_list(val: object) -> list[int]:
    """Normalize scalar or sequence tag value to a list of ints."""
    if val is None:
        return []
    if isinstance(val, (list, tuple)):
        out: list[int] = []
        for item in val:
            if isinstance(item, (list, tuple)):
                num, den = item
                out.append(int(round(num / den)) if den else 0)
            else:
                out.append(int(item))
        return out
    return [int(val)]


def _as_first_int(val: object) -> int | None:
    """Return first integer element from a scalar or sequence tag value."""
    if val is None:
        return None
    if isinstance(val, tuple) and len(val) == 2 and all(isinstance(x, int) for x in val):
        num, den = val
        return int(round(num / den)) if den else 0
    ints = _as_int_list(val)
    return ints[0] if ints else None


def _format_exposure(val: object) -> str:
    """Format EXIF ExposureTime rational nicely."""
    if not isinstance(val, tuple) or len(val) != 2:
        return "unknown"
    num, den = val
    if den == 0:
        return f"{num}/0"
    sec = num / den
    if sec >= 1.0:
        return f"{sec:.3g}s ({num}/{den})"
    return f"1/{den / num:.3g}s ({num}/{den})" if num else "0s"


def analyze_arw_bytes(data: bytes, name: str = "<memory>") -> ArwReport:
    """Analyze an ARW/TIFF byte buffer and return an ArwReport."""
    if len(data) < 8 or data[:2] != b"II":
        raise ValueError(f"{name}: not a little-endian TIFF/ARW file")
    version, ifd0_offset = struct.unpack_from("<HI", data, 2)
    if version != 42:
        raise ValueError(f"{name}: unexpected TIFF version {version}")

    ifd0 = _parse_ifd(data, ifd0_offset)
    model = str(ifd0.get(TAG_MODEL) or "unknown")

    exif_off = _as_first_int(ifd0.get(TAG_EXIF_IFD))
    exif_ifd = _parse_ifd(data, exif_off) if exif_off else {}
    exposure_str = _format_exposure(exif_ifd.get(TAG_EXPOSURE_TIME))
    iso = _as_first_int(exif_ifd.get(TAG_ISO_SPEED_RATINGS))

    # Candidate RAW IFDs: SubIFDs (tag 330) plus IFD0 fallback
    subifd_offsets = _as_int_list(ifd0.get(TAG_SUB_IFDS))
    subifds = [_parse_ifd(data, off) for off in subifd_offsets]

    full_res_subs = [
        ifd
        for ifd in subifds
        if (_as_first_int(ifd.get(TAG_NEW_SUBFILE_TYPE)) or 0) == 0
        and (_as_first_int(ifd.get(TAG_IMAGE_WIDTH)) or 0) > 0
        and (_as_first_int(ifd.get(TAG_IMAGE_LENGTH)) or 0) > 0
    ]
    if full_res_subs:
        raw_ifd = max(
            full_res_subs,
            key=lambda d: (_as_first_int(d.get(TAG_IMAGE_WIDTH)) or 0)
            * (_as_first_int(d.get(TAG_IMAGE_LENGTH)) or 0),
        )
    elif subifds:
        raw_ifd = max(
            subifds,
            key=lambda d: (_as_first_int(d.get(TAG_IMAGE_WIDTH)) or 0)
            * (_as_first_int(d.get(TAG_IMAGE_LENGTH)) or 0),
        )
    else:
        raw_ifd = ifd0

    width = _as_first_int(raw_ifd.get(TAG_IMAGE_WIDTH)) or 0
    height = _as_first_int(raw_ifd.get(TAG_IMAGE_LENGTH)) or 0
    bits_per_sample = _as_first_int(raw_ifd.get(TAG_BITS_PER_SAMPLE))
    compression = _as_first_int(raw_ifd.get(TAG_COMPRESSION))
    black_level = _as_first_int(raw_ifd.get(TAG_BLACK_LEVEL))
    if black_level is None:
        black_level = 512
    white_level = _as_first_int(raw_ifd.get(TAG_WHITE_LEVEL))

    if compression == 32767:
        return ArwReport(
            name=name,
            model=model,
            exposure_str=exposure_str,
            iso=iso,
            width=width,
            height=height,
            bits_per_sample=bits_per_sample,
            compression=compression,
            black_level=black_level,
            white_level=white_level,
            midtone_count=0,
            mod4_counts=None,
            mod4_pcts=None,
            hist_continuity=None,
            verdict="COMPRESSED RAW (32767): shoot Uncompressed RAW for modulo-4 ADC check",
        )

    if compression != 1:
        return ArwReport(
            name=name,
            model=model,
            exposure_str=exposure_str,
            iso=iso,
            width=width,
            height=height,
            bits_per_sample=bits_per_sample,
            compression=compression,
            black_level=black_level,
            white_level=white_level,
            midtone_count=0,
            mod4_counts=None,
            mod4_pcts=None,
            hist_continuity=None,
            verdict=f"UNSUPPORTED COMPRESSION ({compression})",
        )

    strip_offsets = _as_int_list(raw_ifd.get(TAG_STRIP_OFFSETS))
    strip_counts = _as_int_list(raw_ifd.get(TAG_STRIP_BYTE_COUNTS))
    if not strip_offsets or len(strip_offsets) != len(strip_counts):
        raise ValueError(f"{name}: invalid StripOffsets/StripByteCounts")

    pixels = array.array("H")
    for off, cnt in zip(strip_offsets, strip_counts):
        if off + cnt > len(data):
            raise ValueError(f"{name}: strip out of bounds (off={off}, cnt={cnt})")
        even_cnt = cnt & ~1
        pixels.frombytes(data[off : off + even_cnt])

    if sys.byteorder != "little":
        pixels.byteswap()

    w_ref = white_level if white_level is not None else 16383
    lo = black_level + 64
    hi = w_ref - 64

    midtones = [v for v in pixels if lo <= v <= hi]
    if len(midtones) < 1000:
        midtones = [v for v in pixels if 0 < v < 16383]

    if not midtones:
        return ArwReport(
            name=name,
            model=model,
            exposure_str=exposure_str,
            iso=iso,
            width=width,
            height=height,
            bits_per_sample=bits_per_sample,
            compression=compression,
            black_level=black_level,
            white_level=white_level,
            midtone_count=0,
            mod4_counts=None,
            mod4_pcts=None,
            hist_continuity=None,
            verdict="INCONCLUSIVE (no usable non-clipped pixels)",
        )

    c0 = c1 = c2 = c3 = 0
    for v in midtones:
        rem = v & 3
        if rem == 0:
            c0 += 1
        elif rem == 1:
            c1 += 1
        elif rem == 2:
            c2 += 1
        else:
            c3 += 1

    n = len(midtones)
    counts = (c0, c1, c2, c3)
    pcts = tuple((c * 100.0) / n for c in counts)

    sorted_mid = sorted(midtones)
    p5 = sorted_mid[int(0.05 * (n - 1))]
    p95 = sorted_mid[int(0.95 * (n - 1))]
    span = max(1, p95 - p5 + 1)
    unique_in_span = len({v for v in sorted_mid if p5 <= v <= p95})
    continuity = unique_in_span / span

    min_pct = min(pcts)
    max_pct = max(pcts)
    if white_level == 16383 and min_pct >= 18.0 and max_pct <= 32.0:
        verdict = "TRUE 14-BIT ADC"
    elif white_level == 16383 and max_pct >= 75.0:
        verdict = "METADATA-ONLY / ANOMALY"
    elif white_level == 16380 or max_pct >= 75.0:
        verdict = "12-BIT (SHIFTED/QUANTIZED)"
    else:
        verdict = "INCONCLUSIVE (check exposure/clipping)"

    return ArwReport(
        name=name,
        model=model,
        exposure_str=exposure_str,
        iso=iso,
        width=width,
        height=height,
        bits_per_sample=bits_per_sample,
        compression=compression,
        black_level=black_level,
        white_level=white_level,
        midtone_count=n,
        mod4_counts=counts,
        mod4_pcts=pcts,
        hist_continuity=continuity,
        verdict=verdict,
    )


def print_report(rep: ArwReport) -> None:
    """Print a human-readable ARW analysis report."""
    print(f"=== {rep.name} ===")
    print(f"  Model          : {rep.model}")
    print(f"  Exposure / ISO : {rep.exposure_str} / ISO {rep.iso}")
    print(
        f"  RAW Dims       : {rep.width}x{rep.height}, "
        f"BitsPerSample={rep.bits_per_sample}, Compression={rep.compression}"
    )
    print(f"  Black / White  : {rep.black_level} / {rep.white_level}")
    if rep.mod4_pcts is not None and rep.mod4_counts is not None:
        print(f"  Midtone pixels : {rep.midtone_count}")
        print(
            "  val % 4 dist   : "
            f"0:{rep.mod4_pcts[0]:.2f}% ({rep.mod4_counts[0]}), "
            f"1:{rep.mod4_pcts[1]:.2f}% ({rep.mod4_counts[1]}), "
            f"2:{rep.mod4_pcts[2]:.2f}% ({rep.mod4_counts[2]}), "
            f"3:{rep.mod4_pcts[3]:.2f}% ({rep.mod4_counts[3]})"
        )
        print(f"  Hist continuity: {rep.hist_continuity:.4f} (p5..p95 populated fraction)")
    print(f"  VERDICT        : {rep.verdict}")


def _build_synthetic_tiff(white_level: int, pixel_values: list[int]) -> bytes:
    """Build a minimal in-memory little-endian TIFF matching Sony ARW SubIFD layout."""
    header_size = 8
    pixel_bytes = array.array("H", pixel_values)
    if sys.byteorder != "little":
        pixel_bytes.byteswap()
    raw_pixels = pixel_bytes.tobytes()

    # Layout:
    # [0..8) TIFF header -> IFD0 at 8
    # IFD0: 2 entries (Model? no, SubIFDs + ExifIFD) -> 2 + 2*12 + 4 = 30 bytes
    # ExifIFD at 64: 2 entries -> 2 + 2*12 + 4 = 30 bytes
    # SubIFD at 128: 8 entries -> 2 + 8*12 + 4 = 102 bytes
    # Pixels at 256
    ifd0_off = header_size
    exif_off = 64
    subifd_off = 128
    pixel_off = 256

    buf = bytearray(pixel_off + len(raw_pixels))
    struct.pack_into("<2sHI", buf, 0, b"II", 42, ifd0_off)

    # IFD0: SubIFDs (330), ExifIFD (34665)
    struct.pack_into("<H", buf, ifd0_off, 2)
    struct.pack_into("<HHII", buf, ifd0_off + 2, TAG_SUB_IFDS, 4, 1, subifd_off)
    struct.pack_into("<HHII", buf, ifd0_off + 14, TAG_EXIF_IFD, 4, 1, exif_off)
    struct.pack_into("<I", buf, ifd0_off + 26, 0)

    # ExifIFD: ISO (34855) = 100
    struct.pack_into("<H", buf, exif_off, 1)
    struct.pack_into("<HHII", buf, exif_off + 2, TAG_ISO_SPEED_RATINGS, 3, 1, 100)
    struct.pack_into("<I", buf, exif_off + 14, 0)

    # SubIFD: 8 entries
    entries = [
        (TAG_NEW_SUBFILE_TYPE, 4, 1, 0),
        (TAG_IMAGE_WIDTH, 4, 1, len(pixel_values)),
        (TAG_IMAGE_LENGTH, 4, 1, 1),
        (TAG_BITS_PER_SAMPLE, 3, 1, 16),
        (TAG_COMPRESSION, 3, 1, 1),
        (TAG_STRIP_OFFSETS, 4, 1, pixel_off),
        (TAG_STRIP_BYTE_COUNTS, 4, 1, len(raw_pixels)),
        (TAG_BLACK_LEVEL, 3, 1, 512),
        (TAG_WHITE_LEVEL, 4, 1, white_level),
    ]
    struct.pack_into("<H", buf, subifd_off, len(entries))
    for i, (tag, ttype, cnt, val) in enumerate(entries):
        struct.pack_into("<HHII", buf, subifd_off + 2 + i * 12, tag, ttype, cnt, val)
    struct.pack_into("<I", buf, subifd_off + 2 + len(entries) * 12, 0)

    buf[pixel_off:] = raw_pixels
    return bytes(buf)


def run_self_test() -> int:
    """Run synthetic 14-bit vs 12-bit verification self-tests."""
    true_14bit_pixels = list(range(1000, 5000))
    shifted_12bit_pixels = [(v << 2) for v in range(250, 1250) for _ in range(4)]

    buf_14 = _build_synthetic_tiff(16383, true_14bit_pixels)
    buf_12 = _build_synthetic_tiff(16380, shifted_12bit_pixels)

    rep_14 = analyze_arw_bytes(buf_14, "synthetic_14bit.arw")
    rep_12 = analyze_arw_bytes(buf_12, "synthetic_12bit.arw")

    print_report(rep_14)
    print_report(rep_12)

    assert rep_14.verdict == "TRUE 14-BIT ADC", f"Unexpected 14-bit verdict: {rep_14.verdict}"
    assert rep_12.verdict == "12-BIT (SHIFTED/QUANTIZED)", f"Unexpected 12-bit verdict: {rep_12.verdict}"
    print("Self-test PASSED.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify true 14-bit ADC readout vs 12-bit shifted readout in Sony ARW files"
    )
    parser.add_argument("files", nargs="*", type=Path, help="ARW file(s) to inspect")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in synthetic 14-bit and 12-bit verification self-test",
    )
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if not args.files:
        parser.print_help()
        return 1

    rc = 0
    for path in args.files:
        try:
            rep = analyze_arw_bytes(path.read_bytes(), str(path))
            print_report(rep)
        except Exception as exc:
            print(f"ERROR analyzing {path}: {exc}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
