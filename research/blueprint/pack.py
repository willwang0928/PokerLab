"""Collect the trainer's output into the file the app reads: ``pack.py DIR OUT.zip``."""

import sys
import zipfile
from pathlib import Path

folder, out = Path(sys.argv[1]), Path(sys.argv[2])
files = [*folder.glob("*.tree"), *folder.glob("*.play"), folder / "cuts.txt", folder / "flop.bin"]
with zipfile.ZipFile(out, "w") as z:
    for f in sorted(files):
        info = zipfile.ZipInfo(f.name, (2026, 1, 1, 0, 0, 0))  # same input, same file
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, f.read_bytes(), compresslevel=9)
print(out, f"{out.stat().st_size / 1e6:.1f} MB")
