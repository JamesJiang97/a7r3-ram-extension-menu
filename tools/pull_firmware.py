#!/usr/bin/env python3
"""Read-only: pull selected firmware files from a camera in Service Mode into ./firmware/.

Every file is MD5-verified against the camera's own busybox md5sum. Nothing is written
to the camera. Output goes to ./firmware/ (gitignored; never commit Sony binaries).

Usage:
  python tools/pull_firmware.py --find libObj.so CautionConfig.so   # locate paths only
  python tools/pull_firmware.py /usr/lib/CautionConfig.so /system/av-cam.bin
"""
import argparse
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "vendor"))

from a7r3_addon_console import SDK_DIR, open_service_session  # noqa: E402
from deploy_ram import read_camera_file_verified  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--find", action="store_true", help="treat args as file names and search the camera (read-only)")
    ap.add_argument("--sh", action="store_true", help="run args as ONE read-only shell command (ls/find/md5sum only)")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    driver_ctx, backend, sh = open_service_session(force=False)
    try:
        if args.sh:
            cmd = " ".join(args.paths)
            if not cmd.lstrip().startswith(("/bin/busybox ls", "/bin/busybox find", "/bin/busybox md5sum", "/bin/busybox df", "/bin/busybox cat /proc", "/bin/busybox --list")):
                print("refused: --sh only allows read-only busybox ls/find/md5sum/df/cat /proc")
                return 2
            print(sh(cmd))
            return 0
        if args.find:
            for name in args.paths:
                print(f"== {name}")
                print(sh(f"/bin/busybox find / -xdev -name '{name}' 2>/dev/null").strip())
            return 0
        sh("echo -n 'keepalive' > /sys/power/wake_lock 2>/dev/null || true")  # same keepalive as deploy_ram.py
        for remote in args.paths:
            data = read_camera_file_verified(backend, sh, remote)
            dst = SDK_DIR / "firmware" / remote.lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            print(f"[+] {remote} -> {dst} ({len(data)} bytes)")
        return 0
    finally:
        driver_ctx.__exit__(None, None, None)


if __name__ == "__main__":
    raise SystemExit(main())
