#!/usr/bin/env python3
"""Build and verify the standalone black/white/gray/blue delivery ZIP."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT.parent / "geo-relief-pushihe-bwgb-delivery.zip"
ROOT_FILES = [".gitignore", "README.md", "geo-relief-pushihe-3d.html",
              "package.json", "package-lock.json"]
ROOT_DIRS = ["data", "docs", "out", "render", "scripts", "viewer", "verify",
             "research", "print"]
REQUIRED = {
    "README.md", "geo-relief-pushihe-3d.html", "docs/feasibility-report.md",
    "out/geo-relief-pushihe-4color-bwgb.3mf",
    "out/geo-relief-pushihe-4color-bwgb-preview.png",
    "out/geo-relief-pushihe.3mf", "out/geo-relief-pushihe.glb",
    "out/geo-relief-pushihe.stl", "out/geo-relief-pushihe.obj",
    "print/README-bwgb.md", "print/build-report-bwgb.json",
    "print/verify-report-bwgb.json", "print/verify-report-bwgb-independent.md",
    "print/README.md", "print/verify-report.md", "print/verify-report.json",
}
REQUIRED.update(f"out/stl-4color-bwgb/{i:02d}-{name}.stl" for i, name in enumerate(
    ["terrain-low", "terrain-mid", "terrain-high", "water", "buildings", "roads"], 1))


def excluded(rel: str) -> bool:
    parts = Path(rel).parts
    if any(p in {".git", "node_modules", "__pycache__", ".deps", "_env",
                 ".home", ".tmp"} for p in parts):
        return True
    if rel == "data/source" or rel.startswith("data/source/"):
        return True
    if rel == "research/_raw" or rel.startswith("research/_raw/"):
        return True
    if rel == "print/research" or rel.startswith("print/research/"):
        return True
    return rel.endswith((".pyc", ".pyo"))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    files = [ROOT / name for name in ROOT_FILES if (ROOT / name).is_file()]
    for name in ROOT_DIRS:
        for path in (ROOT / name).rglob("*"):
            if path.is_file():
                rel = path.relative_to(ROOT).as_posix()
                if not excluded(rel):
                    files.append(path)
    files = sorted(set(files), key=lambda p: p.relative_to(ROOT).as_posix())
    names = {p.relative_to(ROOT).as_posix() for p in files}
    missing = sorted(REQUIRED - names)
    if missing:
        raise RuntimeError(f"missing required delivery files: {missing}")
    forbidden = sorted(n for n in names if excluded(n))
    if forbidden:
        raise RuntimeError(f"excluded files selected: {forbidden[:10]}")

    expected_target = ROOT.parent / "geo-relief-pushihe-bwgb-delivery.zip"
    if TARGET.resolve() != expected_target.resolve():
        raise RuntimeError(f"unexpected target: {TARGET.resolve()}")
    temporary = TARGET.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as z:
        for path in files:
            z.write(path, "geo-relief-pushihe/" + path.relative_to(ROOT).as_posix())
    model_rel = "out/geo-relief-pushihe-4color-bwgb.3mf"
    disk_hash = sha256((ROOT / model_rel).read_bytes())
    with zipfile.ZipFile(temporary) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"ZIP CRC failure: {bad}")
        if len(z.infolist()) != len(files):
            raise RuntimeError("ZIP entry count mismatch")
        zip_hash = sha256(z.read("geo-relief-pushihe/" + model_rel))
        if zip_hash != disk_hash:
            raise RuntimeError(f"3MF hash mismatch: zip={zip_hash} disk={disk_hash}")
    os.replace(temporary, TARGET)
    digest = sha256(TARGET.read_bytes())
    TARGET.with_suffix(".zip.sha256").write_text(
        f"{digest}  {TARGET.name}\n", encoding="ascii")
    print(json.dumps({
        "zip": str(TARGET), "bytes": TARGET.stat().st_size,
        "mib": round(TARGET.stat().st_size / 1048576, 2),
        "files": len(files), "sha256": digest, "required_files": len(REQUIRED),
        "forbidden_entries": len(forbidden), "crc": "PASS",
        "model": model_rel, "model_disk_sha256": disk_hash,
        "model_zip_sha256": zip_hash, "model_hash_match": True,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
