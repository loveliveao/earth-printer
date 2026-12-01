#!/usr/bin/env python3
"""Package the small Bambu Aira-style fix delivery."""
from __future__ import annotations
import hashlib, zipfile
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/pushihe-terrain')
OUT = Path('/workspace/VibeCoding/pushihe-terrain-bambu-aira-fix.zip')
FILES = [
    'out/pushihe-terrain-4color-bambu-aira-single.3mf',
    'out/pushihe-terrain-4color-bambu-aira-parts.3mf',
    'out/bambu-four-color-test.3mf',
    'print/README-bambu-aira.md',
    'print/bambu-3mf-color-import.md',
    'print/verify-report-bambu-aira.json',
    'print/build-report-bambu-aira.json',
    'print/scripts/build-bambu-aira-style.py',
    'print/scripts/verify-bambu-aira-style.py',
    'print/scripts/build-bambu-color-test.py',
    'print/scripts/package-bambu-aira-fix.py',
]

def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()

def zi(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info

def main():
    lines = []
    for rel in FILES:
        p = ROOT / rel
        if not p.is_file():
            raise SystemExit(f'missing: {rel}')
        lines.append(f'{sha(p)}  {rel}')
    checks = ('\n'.join(lines) + '\n').encode()
    with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in FILES:
            z.writestr(zi(rel), (ROOT / rel).read_bytes())
        z.writestr(zi('SHA256SUMS.txt'), checks)
    print(f'{OUT}  {OUT.stat().st_size} bytes  sha256={sha(OUT)}')
    print(checks.decode('utf-8'), end='')

if __name__ == '__main__':
    main()
