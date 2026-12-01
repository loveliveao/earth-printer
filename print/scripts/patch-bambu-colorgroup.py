#!/usr/bin/env python3
"""Derive a Bambu Studio color-group 3MF from the bwgb edition.

Only XML color declarations change: vertices and triangle indices are byte-identical.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SUFFIX = os.environ.get("PUSHIHE_SUFFIX", "")
SRC = ROOT / "out" / f"geo-relief-pushihe-4color-bwgb{SUFFIX}.3mf"
DST = ROOT / "out" / f"geo-relief-pushihe-4color-bwgb-bambu{SUFFIX}.3mf"

MODEL_NS = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
COLORS = ["#1A1A1AFF", "#8A9096FF", "#F2F2F2FF", "#2F76B5FF"]
PI = {"terrain-low": 0, "terrain-mid": 1, "terrain-high": 2,
      "water": 3, "buildings": 2, "roads": 0}
COLORGROUP_ID = 9

OBJ_RE = re.compile(r'<object id="(\d+)" type="model" name="([^"]+)" pid="1" pindex="\d+">')
TRI_RE = re.compile(r'<triangle (?![^>]*\bp1=)')


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def geometry_digest(model_xml: str) -> str:
    """Hash the raw vertices and triangle indices, ignoring any p1 attribute."""
    parts = []
    for block in re.findall(r"<mesh>.*?</mesh>", model_xml, re.S):
        verts = re.findall(r"<vertex [^>]*/>", block)
        tris = [re.sub(r'\s+p1="\d+"', "", t) for t in re.findall(r"<triangle [^>]*/>", block)]
        parts.append("\n".join(verts + tris))
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def bbox_of(model_xml: str) -> dict:
    xs, ys, zs = [], [], []
    for m in re.finditer(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/>', model_xml):
        xs.append(float(m.group(1))); ys.append(float(m.group(2))); zs.append(float(m.group(3)))
    return {"x": [min(xs), max(xs)], "y": [min(ys), max(ys)], "z": [min(zs), max(zs)],
            "vertices": len(xs), "triangles": model_xml.count("<triangle ")}


def patch(src_xml: str) -> str:
    xml = src_xml
    # 1) material namespace on the root <model> element
    old_root = '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
    new_root = old_root[:-1] + f' xmlns:m="{MODEL_NS}">'
    assert xml.count(old_root) == 1, "unexpected root element"
    xml = xml.replace(old_root, new_root, 1)
    # 5) 8-digit displaycolor on the kept basematerials
    def base_repl(m: re.Match) -> str:
        return f'displaycolor="{m.group(1)}FF"'
    xml = re.sub(r'displaycolor="(#[0-9A-Fa-f]{6})"', base_repl, xml)
    # 2) exactly one 4-entry color group appended to <resources>
    cg = (f'<m:colorgroup id="{COLORGROUP_ID}">'
          + "".join(f'<m:color color="{c}"/>' for c in COLORS)
          + "</m:colorgroup>")
    assert "</basematerials>" in xml
    xml = xml.replace("</basematerials>", "</basematerials>" + cg, 1)
    # 3) object pid/pindex + 4) per-triangle p1
    out = []
    pos = 0
    stats = {}
    for m in OBJ_RE.finditer(xml):
        name = m.group(2)
        pindex = PI[name]
        out.append(xml[pos:m.start()])
        head = f'<object id="{m.group(1)}" type="model" name="{name}" pid="{COLORGROUP_ID}" pindex="{pindex}">'
        # object body runs to </object>
        body_start = m.end()
        body_end = xml.index("</object>", body_start)
        body = xml[body_start:body_end]
        n_before = body.count("<triangle ")
        body, n_sub = TRI_RE.subn(f'<triangle p1="{pindex}" ', body)
        assert n_sub == n_before, f"triangle patch mismatch in {name}"
        stats[name] = {"object_id": int(m.group(1)), "pindex": pindex, "triangles": n_sub}
        out.append(head + body)
        pos = body_end
    out.append(xml[pos:])
    return "".join(out), stats


def main() -> None:
    assert SRC.resolve() != DST.resolve()
    with zipfile.ZipFile(SRC) as z:
        entries = {i.filename: z.read(i.filename) for i in z.infolist()}
    src_xml = entries["3D/3dmodel.model"].decode("utf-8")
    old_geo, old_bbox = geometry_digest(src_xml), bbox_of(src_xml)
    new_xml, stats = patch(src_xml)
    new_geo, new_bbox = geometry_digest(new_xml), bbox_of(new_xml)
    assert new_geo == old_geo, "geometry digest changed"
    assert new_bbox == old_bbox, "bbox/counts changed"
    assert new_xml.count(f'<m:colorgroup id="{COLORGROUP_ID}">') == 1
    assert new_xml.count("<triangle p1=") == sum(s["triangles"] for s in stats.values())

    entries["3D/3dmodel.model"] = new_xml.encode("utf-8")
    tmp = DST.with_suffix(".3mf.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None
        assert "3D/3dmodel.model" in z.namelist()
    shutil.move(tmp, DST)

    report = {
        "input": {"path": str(SRC.relative_to(ROOT)), "bytes": SRC.stat().st_size,
                  "sha256": sha256_file(SRC)},
        "output": {"path": str(DST.relative_to(ROOT)), "bytes": DST.stat().st_size,
                   "sha256": sha256_file(DST)},
        "colorgroup": {"id": COLORGROUP_ID, "colors": COLORS},
        "objects": stats,
        "p1_coverage": {"triangles": sum(s["triangles"] for s in stats.values()),
                        "all_tagged": True},
        "geometry": {"sha256_old": old_geo, "sha256_new": new_geo, "identical": True,
                     "bbox": new_bbox},
        "model_settings_kept": True,
    }
    (ROOT / "print" / f"build-report-bwgb-bambu{SUFFIX}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
