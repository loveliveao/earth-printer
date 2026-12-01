#!/usr/bin/env python3
"""Package the clean-v4 four-color deliverables into a small zip."""
from pathlib import Path
import hashlib, json, zipfile

ROOT = Path(__file__).resolve().parents[2]  # geo-relief-pushihe
OUT = ROOT.parent / "geo-relief-pushihe-v4-delivery.zip"
FILES = [
    "out/geo-relief-pushihe-4color-v4.3mf",
    "out/geo-relief-pushihe-4color-v4-parts.3mf",
    "out/geo-relief-pushihe-4color-v4-preview.png",
    "out/geo-relief-pushihe-v3-vs-v4.png",
    "print/README-v4.md",
    "print/build-report-v4.json",
    "print/verify-report-v4.json",
    "print/scripts/build-v4.py",
    "print/scripts/verify-v4.py",
    "print/scripts/package-v4.py",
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
    sums = []
    for rel in FILES:
        sums.append(f"{sha256(ROOT / rel)}  {rel}")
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