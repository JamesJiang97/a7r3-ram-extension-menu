# CLAUDE.md

Pure-RAM extension tooling for Sony α7R III (ILCE-7RM3), firmware v3.10. Code is ARM32 freestanding, deployed to /tmp_bt over USB Service Mode. Docs are in Chinese; keep them that way.

## Working rules
- Do not commit or push unless the user asks. Keep changes in the working tree.
- Flash policy (branch `feat/persistent-entry-flash` only; all other branches stay pure-RAM, zero flash writes): the only permitted persistent change is a minimal boot entry. Every flash write must be (1) explicitly approved by the user for that specific command, (2) preceded by a read-only recon that proves the target is writable and un-checksummed or has a verified recovery path, (3) preceded by a full read-back backup of the target with hash saved off-camera, (4) followed by read-back verification, and (5) reversible with a single documented restore command. Never write automatically, never as part of `one-click`/`deploy`, and never to bootloader, calibration, cert, lens, or Backup/NVRAM areas. Do not run any write command without the user's go-ahead in the same conversation. Outside flash writes, firmware pulls stay read-only and MD5-verified; firmware/ and *.local.h are gitignored, keep them that way.
- Firmware patch input must fail closed. `patch_viewstlrec` checks SHA-256 fingerprints of the slot 0x29/0x2A records; do not add a bypass or loosen the check.
- The `--force` flag is the only way past the camera model check. Do not make it the default.
- Before reporting done: `python -I -m py_compile` on each changed .py file, and `python tools/a7r3_addon_console.py check`. Say clearly when hardware was not tested.
- Line endings: keep the .bat launcher as CRLF.
