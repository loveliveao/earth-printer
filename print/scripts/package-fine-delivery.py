#!/usr/bin/env python3
"""Package the -fine revision delivery (3MF variants, STL, reports, docs, scripts)."""
from __future__ import annotations
import hashlib, zipfile
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/geo-relief')
OUT = Path('/workspace/VibeCoding/geo-relief-fine-delivery.zip')
FILES = [
    'out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf',
    'out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf',
    'out/geo-relief-pushihe-4color-bwgb-fine.3mf',
    'out/geo-relief-pushihe-4color-bwgb-bambu-fine.3mf',
    'out/geo-relief-pushihe-4color-bwgb-fine-preview.png',
    'out/geo-relief-pushihe-fine-comparison.png',
    'out/stl-4color-bwgb-fine/01-terrain-low.stl',
    'out/stl-4color-bwgb-fine/02-terrain-mid.stl',
    'out/stl-4color-bwgb-fine/03-terrain-high.stl',
    'out/stl-4color-bwgb-fine/04-water.stl',
    'out/stl-4color-bwgb-fine/05-buildings.stl',
    'out/stl-4color-bwgb-fine/06-roads.stl',
    'print/README-fine.md',
    'print/README-bambu-aira.md',
    'print/bambu-3mf-color-import.md',
    'docs/project-handoff.md',
    'README.md',
    'print/build-report-bwgb-fine.json',
    'print/build-report-bwgb-bambu-fine.json',
    'print/verify-report-bwgb-fine.json',
    'print/verify-report-bambu-aira-fine.json',
    'print/scripts/structures_fine.py',
    'print/scripts/build-4color-bwgb.py',
    'print/scripts/patch-bambu-colorgroup.py',
    'print/scripts/build-bambu-aira-style.py',
    'print/scripts/verify-4color-bwgb.py',
    'print/scripts/verify-bambu-aira-style.py',
    'print/scripts/prepare-features.py',
    'print/scripts/package-fine-delivery.py',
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
    print(f'{len(FILES)+1} files')
    print(checks.decode('utf-8'), end='')

if __name__ == '__main__':
    main()
