#!/usr/bin/env python3
"""Read-only inspection of live CautionConfig.so menu objects inside the camera's im.elf.

Uploads the project's MIT `sdk_show_hex` helper to /tmp_bt (RAM), reads /proc/<im.elf pid>/mem
only (no writes to the camera process, no flash), prints the decoded StillImageSize menu nodes
and their properties objects, then deletes the helper. Camera must be in Service Mode.
"""
import struct
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "vendor"))

from a7r3_addon_console import get_im_pid, open_service_session  # noqa: E402
from deploy_ram import parse_map_rx_base, read_mem_bytes, upload_tmpbt  # noqa: E402
from ram_loader.build_show_hex import build_show_hex_elf  # noqa: E402

CC_SIZE_ROOT = 0xA5B414
SRC = {  # static nodes inside CautionConfig.so (offsets from its base)
    "L_38M(4:3 L)": 0xA23B78, "M_16M(4:3 M)": 0x9EAA48, "S_9_4M(4:3 S)": 0x9BD910,
    "L_42M(3:2 L)": 0xA28E90, "M_18M(3:2 M)": 0x9EAD20,
}
NODE_FIELDS = ("vptr", "children", "count", "properties", "parent", "depth",
               "selected", "selectable", "physical", "state")


def main() -> int:
    driver_ctx, backend, sh = open_service_session(force=False)
    reader = "/tmp_bt/sdk_peek"
    try:
        pid = get_im_pid(sh)
        maps = sh(f"cat /proc/{pid}/maps")
        base = parse_map_rx_base(maps, "/CautionConfig.so")
        if not base:
            print("CautionConfig.so not mapped in im.elf"); return 1
        print(f"im.elf pid={pid}  CautionConfig base=0x{base:08x}")
        upload_tmpbt(backend, sh, reader, build_show_hex_elf(f"/proc/{pid}/mem", max_bytes=4096), executable=True)

        def rd(addr, n):
            return read_mem_bytes(sh, reader, addr, n)

        def node(addr):
            w = struct.unpack("<10I", rd(addr, 40))
            return dict(zip(NODE_FIELDS, w))

        def show_node(tag, addr, rel=None):
            n = node(addr)
            p = n["properties"]
            prel = f"cc+0x{p-base:x}" if base <= p < base + 0x1000000 else "-"
            print(f"  {tag:16s} @0x{addr:08x}{'' if rel is None else f' (cc+0x{rel:x})'} "
                  f"vptr=0x{n['vptr']:08x} cnt={n['count']:d} props=0x{p:08x}[{prel}] depth={n['depth']} "
                  f"selected={n['selected']} selectable={n['selectable']} physical={n['physical']} state={n['state']}")
            return n

        print("\n== static source nodes (as built by CautionConfig at load)")
        srcn = {}
        for tag, off in SRC.items():
            srcn[tag] = show_node(tag, base + off, off)

        extra = [int(a, 0) for a in sys.argv[1:]]
        for title, addr in [("static StillImageSize root", base + CC_SIZE_ROOT)] + [(f"node given on cmdline", a) for a in extra]:
            print(f"\n== {title} and its CURRENT children")
            root = show_node("ROOT", addr)
            cnt = root["count"]
            if 0 < cnt <= 64:
                arr = struct.unpack(f"<{cnt}I", rd(root["children"], cnt * 4))
                print(f"  children array @0x{root['children']:08x} count={cnt}")
                for i, c in enumerate(arr):
                    show_node(f"child[{i}]", c)

        print("\n== properties objects (first 0x60 bytes) of the 4:3 and 3:2 L/M nodes")
        for tag in ("L_38M(4:3 L)", "M_16M(4:3 M)", "S_9_4M(4:3 S)", "L_42M(3:2 L)", "M_18M(3:2 M)"):
            p = srcn[tag]["properties"]
            data = rd(p, 0x60)
            words = struct.unpack("<24I", data)
            print(f"  {tag:16s} props@0x{p:08x}")
            for r in range(0, 24, 4):
                print("     +0x%02x: %s" % (r * 4, " ".join(f"{x:08x}" for x in words[r:r + 4])))
        return 0
    finally:
        try:
            sh(f"rm -f {reader}")
        except Exception:
            pass
        driver_ctx.__exit__(None, None, None)


if __name__ == "__main__":
    raise SystemExit(main())
