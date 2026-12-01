#!/usr/bin/env python3
from __future__ import annotations
import hashlib, os, tempfile, zipfile
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/pushihe-terrain')
OUT = Path('/workspace/VibeCoding/pushihe-terrain-smooth-v2-delivery.zip')
FILES = [
    'out/pushihe-terrain-4color-smooth-v2.3mf',
    'out/pushihe-terrain-4color-smooth-v2-parts.3mf',
    'out/pushihe-terrain-4color-smooth-v2-preview.png',
    'print/build-report-smooth-v2.json',
    'print/verify-report-smooth-v2.json',
    'print/README-smooth-v2.md',
    'print/scripts/build-smooth-v2.py',
    'print/scripts/verify-smooth-v2.py',
    'print/scripts/structures_fine.py',
]
def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

missing = [f for f in FILES if not (ROOT / f).exists()]
if missing:
    raise SystemExit('missing: ' + repr(missing))
sums = ''.join(f'{sha(ROOT / f)}  {f}\n' for f in FILES)
with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in FILES:
        data = (ROOT / f).read_bytes()
        info = zipfile.ZipInfo(f, date_time=(2024, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        z.writestr(info, data)
    info = zipfile.ZipInfo('SHA256SUMS.txt', date_time=(2024, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    z.writestr(info, sums)

# Verify archive and extracted checksums.
with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    if bad:
        raise SystemExit('bad zip entry: ' + bad)
    with tempfile.TemporaryDirectory() as td:
        z.extractall(td)
        for f in FILES:
            got = sha(Path(td) / f)
            want = sha(ROOT / f)
            if got != want:
                raise SystemExit(f'checksum mismatch after extract: {f}')
print(f'{OUT} {OUT.stat().st_size} B sha256={sha(OUT)} files={len(FILES)+1}')
