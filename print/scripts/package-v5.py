#!/usr/bin/env python3
"""Package the clean-v5 three-color deliverables into a zip."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT.parent / "geo-relief-pushihe-v5-delivery.zip"
FILES = [
    "out/geo-relief-pushihe-v5.3mf",
    "out/geo-relief-pushihe-v5-parts.3mf",
    "out/geo-relief-pushihe-v5-preview.png",
    "out/geo-relief-pushihe-v4-vs-v5.png",
    "print/README-v5.md",
    "print/build-report-v5.json",
    "print/verify-report-v5.json",
    "print/scripts/build-v5.py",
    "print/scripts/verify-v5.py",
    "print/scripts/package-v5.py",
    "README.md",
    "docs/project-handoff.md",
]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for rel in FILES:
        p = ROOT / rel
        if not p.is_file():
            raise SystemExit(f"missing: {p}")
        z.write(p, f"geo-relief-pushihe/{rel}")
    sums = [f"{sha256(ROOT / rel)}  {rel}" for rel in FILES]
    z.writestr("geo-relief-pushihe/SHA256SUMS.txt", "\n".join(sums) + "\n")

with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    if bad:
        raise SystemExit(f"bad zip member: {bad}")
    names = z.namelist()

print(json.dumps({
    "zip": str(OUT),
    "bytes": OUT.stat().st_size,
    "sha256": sha256(OUT),
    "members": len(names),
    "files": names,
}, ensure_ascii=False, indent=2))
