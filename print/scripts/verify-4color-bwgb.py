#!/usr/bin/env python3
"""Verify out/geo-relief-pushihe-4color-bwgb.3mf and the per-part STLs."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
from satprint.mesh import Mesh, check_watertight

ROOT = Path(__file__).resolve().parents[2]
SUFFIX = os.environ.get("PUSHIHE_SUFFIX", "")
NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
EXPECTED = [("terrain-low", 1, "#1A1A1A"), ("terrain-mid", 2, "#8A9096"),
            ("terrain-high", 3, "#F2F2F2"), ("water", 4, "#2F76B5"),
            ("buildings", 3, "#F2F2F2"), ("roads", 1, "#1A1A1A")]
STL_NAMES = {"terrain-low": "01-terrain-low.stl", "terrain-mid": "02-terrain-mid.stl",
             "terrain-high": "03-terrain-high.stl", "water": "04-water.stl",
             "buildings": "05-buildings.stl", "roads": "06-roads.stl"}
V1_3MF_SHA256 = "620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230"


def main() -> None:
    target = ROOT / "out" / f"geo-relief-pushihe-4color-bwgb{SUFFIX}.3mf"
    checks: list[dict] = []

    def check(name: str, ok: bool, detail="") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)

    with zipfile.ZipFile(target) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        settings = ET.fromstring(z.read("Metadata/model_settings.config"))
    check("units=millimeter", model.get("unit") == "millimeter", model.get("unit"))

    bases = model.findall(".//m:basematerials/m:base", NS)
    colors = [b.get("displaycolor") for b in bases]
    check("six part material entries", len(bases) == 6, str([b.get("name") for b in bases]))
    check("palette is black/gray/white/blue",
          colors == ["#1A1A1A", "#8A9096", "#F2F2F2", "#2F76B5", "#F2F2F2", "#1A1A1A"],
          str(colors))
    check("exactly four distinct colors", len(set(colors)) == 4, str(sorted(set(colors))))
    check("no green material", not any("8A9A5B" in (c or "") for c in colors), str(colors))

    objects = {}
    for obj in model.findall(".//m:resources/m:object", NS):
        mesh = obj.find("m:mesh", NS)
        if mesh is None:
            continue
        v = np.array([[float(v.get(a)) for a in "xyz"]
                      for v in mesh.findall("m:vertices/m:vertex", NS)], dtype=np.float64)
        f = np.array([[int(t.get(a)) for a in ("v1", "v2", "v3")]
                      for t in mesh.findall("m:triangles/m:triangle", NS)], dtype=np.int64)
        objects[obj.get("name")] = {"id": obj.get("id"), "mesh": Mesh(v.astype(np.float32), f),
                                    "color": bases[int(obj.get("pindex"))].get("displaycolor")}

    slots = {}
    for part in settings.findall(".//object/part"):  # Bambu config has no XML namespace
        meta = {m.get("key"): m.get("value") for m in part.findall("metadata")}
        slots[meta["name"]] = int(meta["extruder"])

    report_parts = []
    for name, extruder, color in EXPECTED:
        check(f"part {name} present", name in objects)
        check(f"{name} extruder == {extruder}", slots.get(name) == extruder, str(slots.get(name)))
        check(f"{name} color == {color}", objects[name]["color"] == color, objects[name]["color"])
        mesh = objects[name]["mesh"]
        wt = check_watertight(mesh)
        lo, hi = mesh.bounds()
        stl = ROOT / "out" / f"stl-4color-bwgb{SUFFIX}" / STL_NAMES[name]
        with open(stl, "rb") as fh:
            fh.seek(80)
            stl_tris = struct.unpack("<I", fh.read(4))[0]
        check(f"{name} STL triangle count matches 3MF", stl_tris == mesh.triangle_count,
              f"{stl_tris} == {mesh.triangle_count}")
        check(f"{name} watertight", wt["watertight"], json.dumps(wt))
        check(f"{name} winding consistent", wt["duplicate_directed_edges"] == 0,
              f"duplicates={wt['duplicate_directed_edges']}")
        check(f"{name} no boundary edges", wt["boundary_edges"] == 0,
              f"boundary={wt['boundary_edges']}")
        check(f"{name} positive volume", mesh.volume_mm3() > 0, f"{mesh.volume_mm3():.3f} mm3")
        report_parts.append({"part": name, "extruder": extruder, "color": color,
                             "triangles": mesh.triangle_count, "vertices": int(mesh.vertices.shape[0]),
                             "volume_mm3": round(mesh.volume_mm3(), 3),
                             "size_mm": [round(float(x), 3) for x in (hi - lo)],
                             "watertight": wt["watertight"],
                             "duplicate_directed_edges": wt["duplicate_directed_edges"],
                             "boundary_edges": wt["boundary_edges"]})

    check("exactly six mesh parts", len(objects) == 6, str(sorted(objects)))
    all_v = np.vstack([o["mesh"].vertices for o in objects.values()])
    size = all_v.max(axis=0) - all_v.min(axis=0)
    check("long side == 150 mm", abs(float(size[0]) - 150.0) < 0.01, str(size.round(3)))
    check("fits 256x256 plate", bool(size[0] <= 256 and size[1] <= 256), str(size.round(3)))
    item = model.find(".//m:build/m:item", NS)
    transform = item.get("transform")
    check("build item transform present", transform is not None, str(transform))
    tx, ty = float(transform.split()[9]), float(transform.split()[10])
    cx = tx + (all_v[:, 0].min() + all_v[:, 0].max()) / 2
    cy = ty + (all_v[:, 1].min() + all_v[:, 1].max()) / 2
    check("centered on plate (128,128)", abs(cx - 128) < 0.5 and abs(cy - 128) < 0.5,
          f"center=({cx:.3f},{cy:.3f})")

    baseline = {}
    for line in (ROOT / "print" / "data" / "original-out.sha256").read_text().splitlines():
        digest, path = line.split(None, 1)
        baseline[path.strip()] = digest
    unchanged = all(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == d
                    for p, d in baseline.items())
    check("original four-format products untouched", unchanged, str(sorted(baseline)))
    v1 = ROOT / "out" / "geo-relief-pushihe-4color.3mf"
    v1_sha = hashlib.sha256(v1.read_bytes()).hexdigest()
    check("v1 four-color 3MF untouched", v1_sha == V1_3MF_SHA256, v1_sha)

    build_report = json.loads((ROOT / "print" / f"build-report-bwgb{SUFFIX}.json").read_text())
    check("three thresholds 100/430 m unchanged",
          build_report["partition"]["threshold_adjustment_m"] == 0,
          str(build_report["partition"]["thresholds_m"]))
    bands = {b["part"]: b for b in build_report["band_stats"]}
    fractions = {p: bands[p]["raw_dem_fraction_percent"] for p in
                 ("terrain-low", "terrain-mid", "terrain-high")}
    check("band fractions recorded", all(0 < v < 100 for v in fractions.values()), json.dumps(fractions))
    features = json.loads((ROOT / "print" / "data" / "buildings.geojson").read_text())["features"]
    check("five source structures retained",
          len(features) == 5 and build_report["building_solids"] == 5,
          f"features={len(features)}, solids={build_report['building_solids']}")
    upper = [f for f in features if f["properties"].get("source_id") == "way/956430432"]
    check("upper dam footprint scale 1.0 kept",
          len(upper) == 1 and upper[0]["properties"].get("print_footprint_scale") == 1.0)
    expected_water = int(os.environ.get("PUSHIHE_EXPECT_WATER_CELLS", "2568"))
    check("water retained from v1 pipeline",
          build_report["water_cells_final"] == expected_water,
          f"{build_report['water_cells_final']} == {expected_water}")
    check("terrain bands are full columns",
          build_report.get("terrain_full_column") is True)

    mesh = objects["buildings"]["mesh"]
    parent = list(range(mesh.triangle_count))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edge_face = {}
    for fi, tri in enumerate(mesh.faces):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edge = tuple(sorted((int(a), int(b))))
            if edge in edge_face:
                ra, rb = root(fi), root(edge_face[edge])
                if ra != rb:
                    parent[rb] = ra
            else:
                edge_face[edge] = fi
    groups = {}
    for fi in range(mesh.triangle_count):
        groups.setdefault(root(fi), []).append(fi)
    check("building part has five disconnected solids", len(groups) == 5, str(len(groups)))

    passed = all(c["passed"] for c in checks)
    out = {"passed": passed, "file": str(target.relative_to(ROOT)),
           "bytes": target.stat().st_size,
           "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
           "model_size_mm": [round(float(x), 3) for x in size.tolist()],
           "plate_center": [round(float(cx), 3), round(float(cy), 3)],
           "total_triangles": int(sum(p["triangles"] for p in report_parts)),
           "total_volume_mm3": round(sum(p["volume_mm3"] for p in report_parts), 3),
           "band_fractions_percent": fractions,
           "building_solids": len(groups), "parts": report_parts,
           "v1_3mf_sha256": v1_sha, "checks": checks}
    (ROOT / "print" / f"verify-report-bwgb{SUFFIX}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({k: out[k] for k in ("passed", "model_size_mm", "total_triangles",
                                          "total_volume_mm3", "sha256")}, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
