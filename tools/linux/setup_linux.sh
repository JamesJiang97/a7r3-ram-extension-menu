#!/usr/bin/env bash
# One-time Linux setup: system packages, Python venv, udev rule.
# Run from the repo root:  bash tools/linux/setup_linux.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

echo "[1/3] System packages (needs sudo; Debian/Ubuntu)"
PKGS="python3-venv python3-pip libusb-1.0-0 clang lld llvm"
if command -v apt-get >/dev/null; then
  sudo apt-get install -y $PKGS
else
  echo "  Not apt-based: install python venv+pip, libusb-1.0, clang, lld, llvm manually."
fi

echo "[2/3] Python venv + requirements"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

echo "[3/3] udev rule"
sudo cp tools/linux/70-sony-a7r3.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
id -nG | grep -qw plugdev || { echo "  Adding $USER to plugdev (re-login needed)"; sudo usermod -aG plugdev "$USER"; }

[ -f .env.local ] || { cp .env.example .env.local; echo "  Created .env.local - edit A7R3_FW_LIB_DIR if you already extracted firmware libs."; }
echo "Done. Next: .venv/bin/python tools/a7r3_addon_console.py check"
