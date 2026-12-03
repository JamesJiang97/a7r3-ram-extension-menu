#!/usr/bin/env bash
# Rebuild the two camera artifacts of the persistent-entry branch and check their sha256.
#
#   preload  -> build/a7r3_loader_preload.so          (installed on the camera as /etc/A7R3PRE.SO)
#                expected sha256 01bf55fd1c7b908fd4a2a20d7f7e6fabfb46a7cd05a772093e17e1b956f40560
#   plugin   -> build/demo_native_tab7_ram_sd_payload.so (installed on the SD card as A7R3EXT/PLUGIN.SO)
#                expected sha256 8a2a3519acc3e50db13d972ee6a599b6cb1a6f2e1426851aec6aa2235a1dba41
#                = git archive origin/main  +  tools/patches/camera_plugin_on_origin_main.patch
#
# Usage:  tools/build_entry_artifacts.sh preload|plugin
# Env:    CLANG (default clang, needs ld.lld available as -fuse-ld=lld)
#         A7R3_FW_LIB_DIR  plugin only: firmware /lib dir with libc-2.11.2.so, libdl-2.11.2.so, libpthread-2.11.2.so
#         ORIGIN_REF       plugin only: git ref of the upstream base (default origin/main)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
CLANG="${CLANG:-clang}"
OUT_DIR="$REPO/build"
MODE="${1:-}"

COMMON_FLAGS=(
  --target=arm-linux-gnueabi -march=armv7-a -mfloat-abi=soft
  -shared -fPIC -O2 -fuse-ld=lld -nostdlib -ffreestanding
  -fno-builtin -fno-exceptions -fno-unwind-tables -fno-asynchronous-unwind-tables
  -fvisibility=hidden -Wall -Wextra -Werror -Wno-unused-parameter
  -Wl,-z,now -Wl,-Bsymbolic -Wl,-z,nocombreloc
)

check_sha() {  # $1 file, $2 expected
  local got
  got="$(sha256sum "$1" | cut -d' ' -f1)"
  if [ "$got" != "$2" ]; then
    echo "[!] sha256 mismatch for $1: got $got, expected $2" >&2
    exit 1
  fi
  echo "[+] $1 sha256 OK ($got)"
}

build_preload() {
  local out="$OUT_DIR/a7r3_loader_preload.so"
  mkdir -p "$OUT_DIR"
  (cd "$REPO" && "$CLANG" "${COMMON_FLAGS[@]}" -DA7R3_PRELOAD_MODE=1 \
      -Isrc -Isrc/core -Isrc/loader -o "$out" \
      src/core/a7r3_sys.c src/loader/a7r3_loader_check.c src/loader/a7r3_flash_loader.c)
  check_sha "$out" 01bf55fd1c7b908fd4a2a20d7f7e6fabfb46a7cd05a772093e17e1b956f40560
}

build_plugin() {
  local fw="${A7R3_FW_LIB_DIR:-}"
  local ref="${ORIGIN_REF:-origin/main}"
  local tmp src out
  if [ -z "$fw" ] || [ ! -f "$fw/libc-2.11.2.so" ]; then
    echo "[!] set A7R3_FW_LIB_DIR to the firmware /lib dir (must contain libc-2.11.2.so)" >&2
    exit 2
  fi
  PLUGIN_TMP="$(mktemp -d)"
  tmp="$PLUGIN_TMP"
  trap 'rm -rf "${PLUGIN_TMP:-}"' EXIT
  git -C "$REPO" archive "$ref" src | tar -x -C "$tmp"
  patch -d "$tmp" -p1 --quiet < "$REPO/tools/patches/camera_plugin_on_origin_main.patch"
  src="$tmp/src"
  out="$OUT_DIR/demo_native_tab7_ram_sd_payload.so"
  mkdir -p "$OUT_DIR"
  "$CLANG" "${COMMON_FLAGS[@]}" -I"$src" -I"$src/core" -I"$src/modules" \
    -L"$fw" -Wl,--no-as-needed -l:libc-2.11.2.so -l:libdl-2.11.2.so -l:libpthread-2.11.2.so \
    -o "$out" \
    "$src/core/a7r3_sys.c" "$src/core/a7r3_fb.c" "$src/core/a7r3_draw.c" "$src/core/a7r3_input.c" \
    "$src/modules/a7r3_dual_hud.c" "$src/modules/a7r3_pb_focus.c" "$src/modules/a7r3_shutter_sfx.c" \
    "$src/modules/a7r3_menu_touch.c" "$src/modules/a7r3_gesture.c" "$src/modules/a7r3_frame_mask.c" \
    "$src/modules/a7r3_native_tab7.c" "$src/entries/demo_native_tab7.c"
  check_sha "$out" 8a2a3519acc3e50db13d972ee6a599b6cb1a6f2e1426851aec6aa2235a1dba41
}

case "$MODE" in
  preload) build_preload ;;
  plugin)  build_plugin ;;
  *) echo "usage: $0 preload|plugin" >&2; exit 2 ;;
esac
