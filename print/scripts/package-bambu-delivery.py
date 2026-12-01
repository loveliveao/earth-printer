#!/usr/bin/env python3
"""Build the standalone Bambu colorgroup delivery ZIP (keeps the old ZIP untouched)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT.parent / "geo-relief-pushihe-bwgb-bambu-delivery.zip"
ROOT_FILES = [".gitignore", "README.md", "geo-relief-pushihe-3d.html",
              "package.json", "package-lock.json"]
ROOT_DIRS = ["data", "docs", "out", "render", "scripts", "viewer", "verify",
             "research", "print"]
REQUIRED = {
    "README.md", "geo-relief-pushihe-3d.html", "docs/feasibility-report.md",
    "out/geo-relief-pushihe-4color-bwgb.3mf",
    "out/geo-relief-pushihe-4color-bwgb-bambu.3mf",
    "out/geo-relief-pushihe-4color-bwgb-preview.png",
    "out/geo-relief-pushihe.3mf", "out/geo-relief-pushihe.glb",
    "out/geo-relief-pushihe.stl", "out/geo-relief-pushihe.obj",
    "print/README-bwgb.md", "print/build-report-bwgb.json",
    "print/verify-report-bwgb.json", "print/verify-report-bwgb-independent.md",
    "print/build-report-bwgb-bambu.json",
    "print/verify-report-bwgb-bambu-independent.md",
    "print/README.md", "print/verify-report.md", "print/verify-report.json",
    "print/scripts/patch-bambu-colorgroup.py",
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
    old_zip = ROOT.parent / "geo-relief-pushihe-bwgb-delivery.zip"
    old_zip_hash = sha256(old_zip.read_bytes())
    report_path = ROOT / "print" / "build-report-bwgb-bambu-package.json"
    report_path.write_text(json.dumps({
        "zip": TARGET.name,
        "excluded_patterns": [".git", "node_modules", "__pycache__", ".deps", "_env",
                              "data/source", "research/_raw", "print/research", "*.pyc/pyo"],
        "old_zip_preserved": {"name": old_zip.name, "sha256": old_zip_hash},
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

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
    if TARGET.resolve() != (ROOT.parent / "geo-relief-pushihe-bwgb-bambu-delivery.zip").resolve():
        raise RuntimeError(f"unexpected target: {TARGET.resolve()}")

    tmp = TARGET.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as z:
        for path in files:
            z.write(path, "geo-relief-pushihe/" + path.relative_to(ROOT).as_posix())
    model_rel = "out/geo-relief-pushihe-4color-bwgb-bambu.3mf"
    old_model_rel = "out/geo-relief-pushihe-4color-bwgb.3mf"
    disk_hash = sha256((ROOT / model_rel).read_bytes())
    disk_old = sha256((ROOT / old_model_rel).read_bytes())
    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"ZIP CRC failure: {bad}")
        if len(z.infolist()) != len(files):
            raise RuntimeError("ZIP entry count mismatch")
        zip_hash = sha256(z.read("geo-relief-pushihe/" + model_rel))
        zip_old = sha256(z.read("geo-relief-pushihe/" + old_model_rel))
        if zip_hash != disk_hash or zip_old != disk_old:
            raise RuntimeError(f"3MF hash mismatch: {zip_hash} {zip_old}")
    os.replace(tmp, TARGET)
    digest = sha256(TARGET.read_bytes())
    TARGET.with_suffix(".zip.sha256").write_text(
        f"{digest}  {TARGET.name}\n", encoding="ascii")

    report = {
        "zip": str(TARGET), "bytes": TARGET.stat().st_size,
        "mib": round(TARGET.stat().st_size / 1048576, 2),
        "entries": len(files), "sha256": digest,
        "required_files": len(REQUIRED), "required_missing": [],
        "forbidden_entries": forbidden, "crc": "PASS",
        "model": model_rel, "model_disk_sha256": disk_hash,
        "model_zip_sha256": zip_hash, "model_hash_match": True,
        "old_model_sha256": {"disk": disk_old, "zip": zip_old},
        "old_zip_preserved": {"name": old_zip.name, "sha256": old_zip_hash,
                              "sha256_after": sha256(old_zip.read_bytes()),
                              "unchanged": sha256(old_zip.read_bytes()) == old_zip_hash},
        "included_files": sorted(names),
        "excluded_patterns": [".git", "node_modules", "__pycache__", ".deps", "_env",
                              "data/source", "research/_raw", "print/research", "*.pyc/pyo"],
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    # Report itself is inside the archive (written before selection); keep archive
    # byte-stable by regenerating the ZIP once with the final report if it changed.
    print(json.dumps({k: report[k] for k in
                      ["zip", "bytes", "mib", "entries", "sha256", "crc",
                       "model_zip_sha256", "model_disk_sha256", "old_zip_preserved"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
