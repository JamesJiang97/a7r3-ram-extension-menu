#!/usr/bin/env python3
"""Report dimension and aspect-ratio facts for Sony ARW (TIFF) and JPEG files.

Standard library only. Read-only: never touches USB or a camera.

    img_aspect_info.py FILE [FILE ...]
    img_aspect_info.py --self-test

Per file: size, detected type, JPEG SOF0/1/2 dimensions, every IFD reachable
from the TIFF header (IFD0 and its next-IFD chain, SubIFDs, ExifIFD, Sony
MakerNote), embedded JPEG previews (tags 0x0201/0x0202), and a one-line
summary. With several files, a comparison table follows.

MakerNote placement is heuristic: the IFD is tried at MakerNote+12 (after the
'SONY DSC' prefix) and then at MakerNote start. Value offsets are tried
relative to the TIFF header first, then to the MakerNote start. A candidate is
accepted only if its entry count is plausible and every out-of-line value lies
inside the file.
"""

import argparse
import math
import os
import struct
import sys

MAX_IFD_ENTRIES = 4096
MAX_MAKERNOTE_ENTRIES = 512
MAX_CHAIN_DEPTH = 8
VALUE_LIMIT = 16              # values kept and printed per tag
POINTER_VALUE_LIMIT = 256     # max values in a SubIFDs / ExifIFD pointer tag
SONY_MN_PREFIX = b"SONY DSC \x00\x00\x00"

# TIFF field type -> (name, size in bytes, struct code)
TYPES = {
    1: ("BYTE", 1, "B"),
    2: ("ASCII", 1, "B"),
    3: ("SHORT", 2, "H"),
    4: ("LONG", 4, "I"),
    5: ("RATIONAL", 8, "II"),
    6: ("SBYTE", 1, "b"),
    7: ("UNDEFINED", 1, "B"),
    8: ("SSHORT", 2, "h"),
    9: ("SLONG", 4, "i"),
    10: ("SRATIONAL", 8, "ii"),
    11: ("FLOAT", 4, "f"),
    12: ("DOUBLE", 8, "d"),
    13: ("IFD", 4, "I"),
    16: ("LONG8", 8, "Q"),
    17: ("SLONG8", 8, "q"),
    18: ("IFD8", 8, "Q"),
}
SMALL_INT_TYPES = (1, 3, 4, 8, 9, 16, 17)

NAMED_TAGS = {
    0x0100: "ImageWidth",
    0x0101: "ImageLength",
    0x0102: "BitsPerSample",
    0x0103: "Compression",
    0x0112: "Orientation",
    0x014A: "SubIFDs",
    0x0201: "JPEGInterchangeFormat",
    0x0202: "JPEGInterchangeFormatLength",
    0x8769: "ExifIFD",
    0x927C: "MakerNote",
    0xA002: "PixelXDimension",
    0xA003: "PixelYDimension",
    0xC61F: "DefaultCropOrigin",
    0xC620: "DefaultCropSize",
    0xC68D: "ActiveArea",
}
MAKERNOTE_NAMES = {
    0x1001: "MakerNote tag (name unknown)",
    0x1002: "MakerNote tag (name unknown)",
    0x2027: "FocusLocation",
    0xB02B: "ImageSize/crop",
}
IGNORED_TAGS = (0x828D, 0x828E)
POINTER_TAGS = (0x014A, 0x8769, 0x927C)


class ParseError(Exception):
    """Malformed or unreadable structure. Reported as text, never allowed to crash."""


class Entry(object):
    __slots__ = ("tag", "typ", "count", "field_pos")

    def __init__(self, tag, typ, count, field_pos):
        self.tag = tag
        self.typ = typ
        self.count = count
        self.field_pos = field_pos


class TagRec(object):
    def __init__(self, ent):
        self.ent = ent
        self.tag = ent.tag
        self.typ = ent.typ
        self.count = ent.count
        self.values = []
        self.error = None


class Ifd(object):
    def __init__(self, name, pos, kind="ifd"):
        self.name = name
        self.pos = pos
        self.kind = kind
        self.note = ""
        self.next_rel = 0
        self.tags = []
        self.by_tag = {}

    def numbers_of(self, tag):
        rec = self.by_tag.get(tag)
        if rec is None or rec.error:
            return None
        return numbers(rec.values)

    def first_number(self, tag):
        nums = self.numbers_of(tag)
        return nums[0] if nums else None


class Report(object):
    def __init__(self):
        self.kind = "unknown"
        self.byte_order = ""
        self.notes = []
        self.errors = []
        self.jpeg_sofs = []
        self.ifds = []
        self.previews = []
        self.seen = set()


# ---------------------------------------------------------------- low level

def unpack_at(data, fmt, pos):
    size = struct.calcsize(fmt)
    if pos < 0 or pos + size > len(data):
        raise ParseError("%d bytes at offset %d run past end of file (%d bytes)"
                         % (size, pos, len(data)))
    return struct.unpack_from(fmt, data, pos)


def type_info(typ):
    if typ not in TYPES:
        raise ParseError("unknown TIFF field type %d" % typ)
    return TYPES[typ]


def type_name(typ):
    return TYPES[typ][0] if typ in TYPES else "type%d" % typ


def read_header(data, base):
    """Parse a TIFF header at absolute offset base.

    Returns (struct prefix, IFD0 offset relative to base, byte-order text).
    """
    sig = data[base:base + 2]
    if sig == b"II":
        e, order = "<", "II, little-endian"
    elif sig == b"MM":
        e, order = ">", "MM, big-endian"
    else:
        raise ParseError("no II/MM byte-order mark at offset %d" % base)
    (magic,) = unpack_at(data, e + "H", base + 2)
    if magic != 42:
        raise ParseError("TIFF magic %d at offset %d, expected 42" % (magic, base))
    (ifd0,) = unpack_at(data, e + "I", base + 4)
    return e, ifd0, order


def read_entries(data, e, pos):
    """Read the entry table of the IFD at absolute offset pos.

    Returns (entries, next-IFD offset relative to the TIFF base; 0 = none).
    """
    (n,) = unpack_at(data, e + "H", pos)
    if n > MAX_IFD_ENTRIES:
        raise ParseError("implausible entry count %d at offset %d" % (n, pos))
    ents = []
    for i in range(n):
        p = pos + 2 + 12 * i
        tag, typ, count = unpack_at(data, e + "HHI", p)
        ents.append(Entry(tag, typ, count, p + 8))
    (next_rel,) = unpack_at(data, e + "I", pos + 2 + 12 * n)
    return ents, next_rel


def entry_values(data, e, ent, vbase, limit=None):
    """Decode the first `limit` values (all when None) of an IFD entry.

    Values of 4 bytes or less sit in the entry itself; larger ones are at
    vbase + offset.
    """
    name, size, code = type_info(ent.typ)
    n = ent.count if limit is None else min(ent.count, limit)
    if size * ent.count <= 4:
        start = ent.field_pos
    else:
        (off,) = unpack_at(data, e + "I", ent.field_pos)
        start = vbase + off
    if start < 0 or start + size * n > len(data):
        raise ParseError("%s x%d at offset %d runs past end of file (%d bytes)"
                         % (name, ent.count, start, len(data)))
    if ent.typ == 2:  # ASCII
        raw = data[start:start + n]
        return [raw.split(b"\x00", 1)[0].decode("latin-1")]
    if ent.typ in (5, 10):  # RATIONAL / SRATIONAL
        flat = struct.unpack_from(e + code[0] * (2 * n), data, start)
        return [(flat[i], flat[i + 1]) for i in range(0, 2 * n, 2)]
    return list(struct.unpack_from(e + code * n, data, start))


def as_number(v):
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, tuple) and len(v) == 2 and v[1]:
        return v[0] / float(v[1])
    return None


def numbers(values):
    out = [as_number(v) for v in values]
    if not out or any(x is None for x in out):
        return None
    return out


def fmt_values(typ, values):
    if typ == 2:
        return repr(values[0]) if values else "''"
    out = []
    for v in values:
        if isinstance(v, tuple):
            out.append("%d/%d" % v)
        elif isinstance(v, float):
            out.append("%g" % v)
        else:
            out.append(str(v))
    return ", ".join(out) if out else "(none)"


def value_text(rec):
    if rec.error:
        return "(read error: %s)" % rec.error
    text = fmt_values(rec.typ, rec.values)
    if rec.count > VALUE_LIMIT:
        text += " ... (%d values total)" % rec.count
    return text


# ------------------------------------------------------------- JPEG scanning

def scan_jpeg(buf, errors):
    """Walk JPEG marker segments up to SOS.

    Returns (SOF0/1/2 dicts, offsets of EXIF APP1 TIFF headers inside buf).
    Problems are appended to errors; this never raises.
    """
    sofs, exif = [], []
    if buf[:2] != b"\xff\xd8":
        errors.append("no JPEG SOI marker at offset 0")
        return sofs, exif
    p, n = 2, len(buf)
    try:
        while p + 2 <= n:
            if buf[p] != 0xFF:
                errors.append("expected a JPEG marker at offset %d, found 0x%02X" % (p, buf[p]))
                break
            while p < n and buf[p] == 0xFF:  # fill bytes
                p += 1
            if p >= n:
                break
            m = buf[p]
            p += 1
            if m in (0xD9, 0xDA):  # EOI / SOS: no more header segments
                break
            if m in (0x00, 0x01) or 0xD0 <= m <= 0xD7:  # stand-alone markers
                continue
            if p + 2 > n:
                errors.append("truncated segment header at offset %d" % p)
                break
            (seglen,) = struct.unpack_from(">H", buf, p)
            if seglen < 2 or p + seglen > n:
                errors.append("bad length %d for marker 0xFF%02X at offset %d"
                              % (seglen, m, p - 2))
                break
            body = p + 2
            if m in (0xC0, 0xC1, 0xC2) and seglen >= 8:
                height, width = struct.unpack_from(">HH", buf, body + 1)
                sofs.append({"marker": "SOF%d" % (m - 0xC0), "width": width,
                             "height": height, "precision": buf[body]})
            elif m == 0xE1 and buf[body:body + 6] == b"Exif\x00\x00":
                exif.append(body + 6)
            p += seglen
    except (struct.error, IndexError) as ex:
        errors.append("JPEG scan stopped: %s" % ex)
    return sofs, exif


# ------------------------------------------------------------ TIFF walking

def top_namer(prefix):
    return lambda k: "%s%d" % (prefix, k)


def child_namer(base):
    return lambda k: base if k == 0 else "%s.next%d" % (base, k)


def load_ifd(data, e, pos, vbase, name, kind="ifd"):
    ents, next_rel = read_entries(data, e, pos)
    ifd = Ifd(name, pos, kind)
    ifd.next_rel = next_rel
    for ent in ents:
        rec = TagRec(ent)
        try:
            rec.values = entry_values(data, e, ent, vbase, VALUE_LIMIT)
        except Exception as ex:  # per tag: keep reading the rest of the IFD
            rec.error = str(ex) or type(ex).__name__
        ifd.tags.append(rec)
        ifd.by_tag.setdefault(ent.tag, rec)
    return ifd


def pointer_offsets(data, e, rec, tb):
    if rec.ent.count > POINTER_VALUE_LIMIT:
        raise ParseError("pointer tag 0x%04X claims %d values" % (rec.tag, rec.ent.count))
    return [int(v) for v in entry_values(data, e, rec.ent, tb)]


def makernote_offset_problem(data, e, ents, vbase):
    for ent in ents:
        if ent.typ not in TYPES:
            continue
        nbytes = TYPES[ent.typ][1] * ent.count
        if nbytes <= 4:
            continue
        (off,) = unpack_at(data, e + "I", ent.field_pos)
        start = vbase + off
        if start + nbytes > len(data):
            return "tag 0x%04X value at %d is past end of file" % (ent.tag, start)
    return None


def parse_makernote(rep, data, tb, e, parent, rec, depth):
    ent = rec.ent
    size = type_info(ent.typ)[1]
    if size * ent.count <= 4:
        mn = ent.field_pos
    else:
        (off,) = unpack_at(data, e + "I", ent.field_pos)
        mn = tb + off
    has_prefix = data[mn:mn + 12] == SONY_MN_PREFIX
    positions = [mn + 12, mn] if has_prefix else [mn, mn + 12]
    bases = [("TIFF header", tb), ("MakerNote start", mn)]
    tried = []
    for pos in positions:
        try:
            ents, _ = read_entries(data, e, pos)
        except ParseError as ex:
            tried.append("IFD at %d: %s" % (pos, ex))
            continue
        if not 1 <= len(ents) <= MAX_MAKERNOTE_ENTRIES:
            tried.append("IFD at %d: implausible entry count %d" % (pos, len(ents)))
            continue
        for label, vbase in bases:
            problem = makernote_offset_problem(data, e, ents, vbase)
            if problem is None:
                ifd = load_ifd(data, e, pos, vbase, parent.name + "/MakerNote", "makernote")
                ifd.note = "IFD at %d%s; value offsets relative to %s" % (
                    pos, "" if has_prefix else " (no SONY DSC prefix)", label)
                rep.ifds.append(ifd)
                return
            tried.append("IFD at %d, base %s: %s" % (pos, label, problem))
    raise ParseError("no plausible MakerNote IFD (%s)" % "; ".join(tried))


def record_preview(rep, data, tb, ifd):
    off = ifd.first_number(0x0201)
    length = ifd.first_number(0x0202)
    prev = {"ifd": ifd.name, "offset": None, "length": None, "sofs": [], "note": ""}
    rep.previews.append(prev)
    if off is None or length is None:
        prev["note"] = "offset/length not readable"
        return
    start, length = tb + int(off), int(length)
    prev["offset"], prev["length"] = start, length
    chunk = data[start:start + length]
    if len(chunk) < length:
        prev["note"] = "truncated: %d of %d bytes in file" % (len(chunk), length)
    errs = []
    prev["sofs"], _ = scan_jpeg(chunk, errs)
    if errs:
        prev["note"] = "; ".join(filter(None, [prev["note"]] + errs))


def follow_children(rep, data, tb, e, ifd, depth):
    for rec in ifd.tags:
        try:
            if rec.tag == 0x014A:
                for i, off in enumerate(pointer_offsets(data, e, rec, tb)):
                    walk_chain(rep, data, tb, e, tb + off,
                               child_namer("%s/SubIFD%d" % (ifd.name, i)), depth + 1)
            elif rec.tag == 0x8769:
                for off in pointer_offsets(data, e, rec, tb)[:1]:
                    walk_chain(rep, data, tb, e, tb + off,
                               child_namer(ifd.name + "/ExifIFD"), depth + 1)
            elif rec.tag == 0x927C:
                parse_makernote(rep, data, tb, e, ifd, rec, depth)
        except Exception as ex:
            rep.errors.append("%s tag 0x%04X: %s" % (ifd.name, rec.tag, ex or type(ex).__name__))


def walk_one(rep, data, tb, e, pos, name, depth):
    """Load one IFD, record it, follow its children. Returns absolute next-IFD offset or None."""
    try:
        ifd = load_ifd(data, e, pos, tb, name)
    except Exception as ex:
        rep.errors.append("%s at offset %d: %s" % (name, pos, ex or type(ex).__name__))
        return None
    rep.ifds.append(ifd)
    follow_children(rep, data, tb, e, ifd, depth)
    if ifd.by_tag.get(0x0201) is not None and ifd.by_tag.get(0x0202) is not None:
        record_preview(rep, data, tb, ifd)
    return tb + ifd.next_rel if ifd.next_rel else None


def walk_chain(rep, data, tb, e, pos, namer, depth):
    """Walk an IFD and the chain of next-IFD pointers that follows it."""
    k = 0
    while pos is not None:
        name = namer(k)
        if depth > MAX_CHAIN_DEPTH:
            rep.errors.append("%s: nesting deeper than %d, not followed" % (name, MAX_CHAIN_DEPTH))
            return
        if pos in rep.seen:
            rep.errors.append("%s: offset %d already visited, not followed" % (name, pos))
            return
        rep.seen.add(pos)
        pos = walk_one(rep, data, tb, e, pos, name, depth)
        k += 1


# ----------------------------------------------------------------- analysis

def analyze(data):
    rep = Report()
    try:
        if data[:2] == b"\xff\xd8":
            rep.kind = "JPEG"
            rep.jpeg_sofs, exif_bases = scan_jpeg(data, rep.errors)
            for base in exif_bases:
                try:
                    e, ifd0, order = read_header(data, base)
                except Exception as ex:
                    rep.errors.append("EXIF TIFF header at %d: %s" % (base, ex or type(ex).__name__))
                    continue
                rep.notes.append("EXIF APP1 TIFF header at offset %d (%s), IFD0 at offset %d"
                                 % (base, order, base + ifd0))
                walk_chain(rep, data, base, e, base + ifd0, top_namer("EXIF-IFD"), 0)
        elif data[:4] in (b"II*\x00", b"MM\x00*"):
            rep.kind = "ARW/TIFF"
            e, ifd0, rep.byte_order = read_header(data, 0)
            rep.notes.append("TIFF header: %s, IFD0 at offset %d" % (rep.byte_order, ifd0))
            walk_chain(rep, data, 0, e, ifd0, top_namer("IFD"), 0)
        else:
            rep.errors.append("not a TIFF (II*/MM*) or JPEG (FFD8) file; first bytes %r" % data[:4])
    except Exception as ex:
        rep.errors.append("unexpected %s: %s" % (type(ex).__name__, ex))
    return rep


def summarize(rep):
    """Pick the dimensions used by the summary line and the comparison table."""
    s = {"jpeg": None, "raw": None, "raw_ifd": None, "crop": None}
    if rep.jpeg_sofs:
        first = rep.jpeg_sofs[0]
        s["jpeg"] = (first["width"], first["height"])
    else:
        best = None
        for prev in rep.previews:
            for sof in prev["sofs"]:
                area = sof["width"] * sof["height"]
                if best is None or area > best[0]:
                    best = (area, (sof["width"], sof["height"]))
        if best is not None:
            s["jpeg"] = best[1]
    for ifd in rep.ifds:
        w = ifd.first_number(0x0100)
        h = ifd.first_number(0x0101)
        if w is None or h is None:
            continue
        if s["raw"] is None or w * h > s["raw"][0] * s["raw"][1]:
            s["raw"] = (w, h)
            s["raw_ifd"] = ifd.name
    for ifd in rep.ifds:
        nums = ifd.numbers_of(0xC620)
        if nums and len(nums) >= 2:
            s["crop"] = (nums[0], nums[1])
            break
    return s


def fmt_num(x):
    return str(int(x)) if float(x).is_integer() else "%g" % x


def dims_text(dims):
    return "-" if not dims else "%sx%s" % (fmt_num(dims[0]), fmt_num(dims[1]))


def ratio_parts(dims):
    """(reduced ratio via gcd, float to 4 decimals) or None."""
    if not dims or not dims[0] or not dims[1]:
        return None
    w, h = dims
    if float(w).is_integer() and float(h).is_integer():
        wi, hi = int(w), int(h)
        g = math.gcd(wi, hi)
        reduced = "%d:%d" % (wi // g, hi // g)
    else:
        reduced = "non-integer"
    return reduced, "%.4f" % (w / float(h))


def ratio_text(dims):
    parts = ratio_parts(dims)
    return "-" if parts is None else "%s (%s)" % parts


# ------------------------------------------------------------------ output

def tag_label(ifd, rec):
    """Text to print for a tag, or None to skip it."""
    tag = rec.tag
    if tag in IGNORED_TAGS:
        return None
    if ifd.kind == "makernote":
        if tag in MAKERNOTE_NAMES:
            return "0x%04X %s" % (tag, MAKERNOTE_NAMES[tag])
    elif tag in NAMED_TAGS:
        return "0x%04X %s" % (tag, NAMED_TAGS[tag])
    if 0x7000 <= tag <= 0x7FFF:
        return "0x%04X Sony private" % tag
    if ifd.kind == "makernote" and rec.typ in SMALL_INT_TYPES and rec.count in (2, 4) and not rec.error:
        vals = rec.values
        if len(vals) == rec.count and all(isinstance(v, int) and 0 <= v <= 20000 for v in vals):
            return "unknown 0x%04X" % tag
    return None


def print_ifd(ifd):
    print("  [%s] offset %d, %d entries" % (ifd.name, ifd.pos, len(ifd.tags)))
    if ifd.note:
        print("      (%s)" % ifd.note)
    for rec in ifd.tags:
        label = tag_label(ifd, rec)
        if label is None:
            continue
        print("      %-34s %s x%d: %s" % (label, type_name(rec.typ), rec.count, value_text(rec)))


def print_preview(prev):
    if prev["offset"] is None:
        print("  preview in %s: %s" % (prev["ifd"], prev["note"]))
        return
    sofs = ", ".join("%s %dx%d" % (s["marker"], s["width"], s["height"])
                     for s in prev["sofs"]) or "no SOF found"
    line = "  preview in %s: offset %d (0x%X), length %d -> %s" % (
        prev["ifd"], prev["offset"], prev["offset"], prev["length"], sofs)
    if prev["note"]:
        line += " [%s]" % prev["note"]
    print(line)


def summary_line(path, rep, s):
    jpeg_label = "JPEG" if rep.kind == "JPEG" else "preview"
    raw = dims_text(s["raw"]) + (" [%s]" % s["raw_ifd"] if s["raw"] else "")
    fields = [
        os.path.basename(path),
        "%s %s" % (jpeg_label, dims_text(s["jpeg"])),
        "raw %s" % raw,
        "crop %s" % dims_text(s["crop"]),
        "ratio jpeg %s" % ratio_text(s["jpeg"]),
        "ratio raw %s" % ratio_text(s["raw"]),
        "ratio crop %s" % ratio_text(s["crop"]),
    ]
    return " | ".join(fields)


def print_report(path, data, rep, s):
    print("=== %s" % path)
    print("  size: %d bytes" % len(data))
    print("  type: %s" % (rep.kind if rep.kind != "ARW/TIFF" else "ARW/TIFF (%s)" % rep.byte_order))
    for note in rep.notes:
        print("  %s" % note)
    for sof in rep.jpeg_sofs:
        print("  JPEG %s: %dx%d (precision %d)" % (sof["marker"], sof["width"], sof["height"],
                                                 sof["precision"]))
    for ifd in rep.ifds:
        print_ifd(ifd)
    for prev in rep.previews:
        print_preview(prev)
    for err in rep.errors:
        print("  error: %s" % err)
    print("  summary: %s" % summary_line(path, rep, s))


def table_row(path, s):
    return [os.path.basename(path), dims_text(s["jpeg"]), dims_text(s["raw"]),
            dims_text(s["crop"]), ratio_text(s["jpeg"]), ratio_text(s["raw"]),
            ratio_text(s["crop"])]


def print_table(rows):
    header = ["file", "JPEG/preview", "raw", "crop", "ratio jpeg", "ratio raw", "ratio crop"]
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(len(header))]
    print("comparison:")
    print("  " + "  ".join(c.ljust(w) for c, w in zip(header, widths)).rstrip())
    print("  " + "  ".join("-" * w for w in widths))
    for r in rows:
        print("  " + "  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())


# --------------------------------------------------------------- self-test

def build_test_tiff():
    """Little-endian TIFF: IFD0 (7952x5304, DefaultCropSize 7072x5304 out of line, ExifIFD)."""
    def entry(tag, typ, count, value4):
        return struct.pack("<HHI", tag, typ, count) + value4

    def ifd(entries):
        return struct.pack("<H", len(entries)) + b"".join(entries) + struct.pack("<I", 0)

    ifd0_len = 2 + 12 * 4 + 4          # 54 bytes, IFD0 sits at offset 8
    crop_off = 8 + ifd0_len            # 62: DefaultCropSize (2 x LONG, out of line)
    exif_off = crop_off + 8            # 70: ExifIFD
    ifd0 = ifd([
        entry(0x0100, 3, 1, struct.pack("<HH", 7952, 0)),   # ImageWidth SHORT
        entry(0x0101, 4, 1, struct.pack("<I", 5304)),       # ImageLength LONG
        entry(0x8769, 4, 1, struct.pack("<I", exif_off)),   # ExifIFD pointer
        entry(0xC620, 4, 2, struct.pack("<I", crop_off)),   # DefaultCropSize
    ])
    crop = struct.pack("<II", 7072, 5304)
    exif = ifd([
        entry(0xA002, 4, 1, struct.pack("<I", 7952)),
        entry(0xA003, 4, 1, struct.pack("<I", 5304)),
    ])
    return b"II*\x00" + struct.pack("<I", 8) + ifd0 + crop + exif


def build_test_jpeg():
    """SOI + SOF0 (7072x5304, one component) + EOI."""
    sof0 = (b"\xff\xc0" + struct.pack(">H", 11) + bytes([8])
            + struct.pack(">HH", 5304, 7072) + bytes([1, 1, 0x11, 0]))
    return b"\xff\xd8" + sof0 + b"\xff\xd9"


def check(cond, what):
    if not cond:
        raise AssertionError("self-test: " + what)


def self_test():
    tiff = analyze(build_test_tiff())
    check(not tiff.errors, "synthetic TIFF reported errors: %r" % tiff.errors)
    s = summarize(tiff)
    check(s["raw"] == (7952, 5304), "raw size %r" % (s["raw"],))
    check(s["crop"] == (7072, 5304), "crop size %r" % (s["crop"],))
    check(ratio_parts(s["crop"]) == ("4:3", "1.3333"), "crop ratio %r" % (ratio_parts(s["crop"]),))
    exif = [i for i in tiff.ifds if i.name.endswith("ExifIFD")]
    check(exif and exif[0].first_number(0xA002) == 7952, "ExifIFD PixelXDimension")
    check(exif and exif[0].first_number(0xA003) == 5304, "ExifIFD PixelYDimension")

    jpg = analyze(build_test_jpeg())
    check(not jpg.errors, "synthetic JPEG reported errors: %r" % jpg.errors)
    check(jpg.kind == "JPEG" and len(jpg.jpeg_sofs) == 1, "JPEG SOF count")
    sof = jpg.jpeg_sofs[0]
    check((sof["width"], sof["height"]) == (7072, 5304), "JPEG SOF dims %r" % (sof,))
    check(summarize(jpg)["jpeg"] == (7072, 5304), "summary JPEG dims")

    # Malformed input must be reported as errors, never raised.
    for junk in (b"", b"II*\x00\x08\x00\x00\x00\xff\xff\xff\x7f",
                 build_test_tiff()[:40], b"\xff\xd8\xff\xc0\x00"):
        analyze(junk)
    check(analyze(build_test_tiff()[:40]).errors, "truncated TIFF produced no error")
    print("self-test passed")


# -------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Print dimension and aspect-ratio facts for Sony ARW and JPEG files.")
    ap.add_argument("files", nargs="*", metavar="FILE", help="ARW/TIFF or JPEG file(s)")
    ap.add_argument("--self-test", action="store_true",
                    help="run built-in synthetic checks and exit")
    args = ap.parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    if not args.files:
        ap.error("give at least one FILE, or use --self-test")

    rows, bad = [], 0
    for path in args.files:
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as ex:
            print("=== %s" % path)
            print("  error: %s" % ex)
            print()
            bad += 1
            continue
        rep = analyze(data)
        s = summarize(rep)
        print_report(path, data, rep, s)
        print()
        if rep.kind == "unknown":
            bad += 1
        rows.append(table_row(path, s))
    if len(rows) > 1:
        print_table(rows)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
