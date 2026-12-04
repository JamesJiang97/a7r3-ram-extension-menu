#!/usr/bin/env bash
# Linux counterpart of 一键注入拓展菜单.bat
# Camera: MENU -> Setup -> USB Connection -> Mass Storage, then plug in and power on.
cd "$(dirname "$0")"
exec .venv/bin/python tools/a7r3_addon_console.py one-click "$@"
