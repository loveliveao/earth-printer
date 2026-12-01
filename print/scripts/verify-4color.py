#!/usr/bin/env python3
"""Independently verify out/geo-relief-pushihe-4color.3mf and the per-part STLs."""
from __future__ import annotations

import hashlib
import json
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
from satprint.mesh import Mesh, check_watertight

ROOT = Path(__file__).resolve().parents[2]
NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
EXPECTED = [("land", 1, "#8A9A5B"), ("water", 2, "#2F6FB3"),
            ("buildings", 3, "#E8E8E8"), ("roads", 4, "#4A4A4A")]


def main() -> None:
    target = ROOT / "out" / "geo-relief-pushihe-4color.3mf"
    checks: list[dict] = []

    def check(name: str, ok: bool, detail="") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)

    with zipfile.ZipFile(target) as z:
        model = ET.fromstring(z.read("3D/3dmodel.model"))
        settings = ET.fromstring(z.read("Metadata/model_settings.config"))
    check("units=millimeter", model.get("unit") == "millimeter", model.get("unit"))

    bases = model.findall(".//m:basematerials/m:base", NS)
    check("exactly 4 base materials", len(bases) == 4, str([b.get("name") for b in bases]))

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
        stl = ROOT / "out" / "stl-4color" / f"0{extruder}-{ {'land':'terrain','water':'water','buildings':'buildings','roads':'roads'}[name] }.stl"
        with open(stl, "rb") as fh:
            fh.seek(80)
            stl_tris = struct.unpack("<I", fh.read(4))[0]
        check(f"{name} STL triangle count matches 3MF", stl_tris == mesh.triangle_count,
              f"{stl_tris} == {mesh.triangle_count}")
        check(f"{name} watertight", wt["watertight"], json.dumps(wt))
        report_parts.append({"part": name, "extruder": extruder, "color": color,
                             "triangles": mesh.triangle_count, "vertices": int(mesh.vertices.shape[0]),
                             "volume_mm3": round(mesh.volume_mm3(), 1),
                             "size_mm": [round(float(x), 3) for x in (hi - lo)],
                             "watertight": wt["watertight"]})

    check("no fifth part/color", len(objects) == 4 and len(bases) == 4, str(sorted(objects)))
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

    # O1 closure: the upper-reservoir dam is a real fifth solid, at its true
    # plan scale rather than the 3x visibility scale used by the other four.
    build_report = json.loads((ROOT / "print" / "build-report.json").read_text())
    features = json.loads((ROOT / "print" / "data" / "buildings.geojson").read_text())["features"]
    upper = [f for f in features if f["properties"].get("source_id") == "way/956430432"]
    check("five source structures including upper dam",
          len(features) == 5 and len(upper) == 1 and build_report["building_solids"] == 5,
          f"features={len(features)}, solids={build_report['building_solids']}")
    check("upper dam footprint scale is 1.0",
          len(upper) == 1 and upper[0]["properties"].get("print_footprint_scale") == 1.0,
          str(upper[0]["properties"].get("print_footprint_scale")) if upper else "missing")
    others = [f for f in features if f["properties"].get("source_id") != "way/956430432"]
    check("other four structures retain footprint scale 3.0",
          len(others) == 4 and all(f["properties"].get("print_footprint_scale") == 3.0 for f in others))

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
    components = []
    for faces in groups.values():
        vertices = np.unique(mesh.faces[faces])
        extents = np.ptp(mesh.vertices[vertices], axis=0)
        components.append({"triangles": len(faces), "size_mm": extents.round(3).tolist(),
                           "xy_diagonal_mm": round(float(np.hypot(*extents[:2])), 3)})
    check("building STL has five disconnected solids", len(components) == 5, str(len(components)))
    if upper:
        west, south, east, north = build_report["bbox_wsen"]
        width, depth = build_report["print"]["width_mm"], build_report["print"]["depth_mm"]
        coords = np.array(upper[0]["geometry"]["coordinates"][0])
        xy = np.column_stack(((coords[:, 0] - west) / (east - west) * width,
                              (north - coords[:, 1]) / (north - south) * depth))
        expected_diag = float(np.hypot(*np.ptp(xy, axis=0)))
        check("upper dam true-scale plan size preserved",
              any(abs(c["xy_diagonal_mm"] - expected_diag) < 0.05 for c in components),
              f"expected XY diagonal={expected_diag:.3f} mm; components={components}")

    passed = all(c["passed"] for c in checks)
    out = {"passed": passed, "file": str(target.relative_to(ROOT)),
           "bytes": target.stat().st_size,
           "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
           "model_size_mm": [round(float(x), 3) for x in size],
           "total_triangles": int(sum(p["triangles"] for p in report_parts)),
           "total_volume_mm3": round(sum(p["volume_mm3"] for p in report_parts), 1),
           "building_solids": len(components), "building_components": components,
           "parts": report_parts, "checks": checks}
    (ROOT / "print" / "verify-report.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({k: out[k] for k in ("passed", "model_size_mm", "total_triangles",
                                          "total_volume_mm3", "sha256")}, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
