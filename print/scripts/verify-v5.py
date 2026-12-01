#!/usr/bin/env python3
"""Independent static verification of the clean-v5 three-color 3MF files."""
from __future__ import annotations

import collections
import hashlib
import json
import math
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path("/workspace/VibeCoding/geo-relief")
REPORT = ROOT / "print" / "build-report-v5.json"
NS = {
    "c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
    "m": "http://schemas.microsoft.com/3dmanufacturing/material/2015/02",
}
EXPECT = [("#4E545A", "Terrain_Main"), ("#C9CDD1", "Terrain_High"), ("#2F76B5", "Water")]

checks = []


def check(name, ok, detail=""):
    checks.append({"check": name, "ok": bool(ok), "detail": detail})


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_3mf(path):
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        names = z.namelist()
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    resources = root.find("c:resources", NS)
    bases = resources.find("c:basematerials", NS)
    cg = resources.find("m:colorgroup", NS)
    basecolors = [b.get("displaycolor") for b in bases.findall("c:base", NS)]
    groupcolors = [c.get("color") for c in cg.findall("m:color", NS)]
    objects = []
    for obj in resources.findall("c:object", NS):
        mesh = obj.find("c:mesh", NS)
        verts = np.array(
            [[float(v.get("x")), float(v.get("y")), float(v.get("z"))]
             for v in mesh.findall("c:vertices/c:vertex", NS)],
            dtype=float,
        )
        tris = mesh.findall("c:triangles/c:triangle", NS)
        faces = np.array(
            [[int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))] for t in tris],
            dtype=np.int64,
        )
        p1 = [t.get("p1") for t in tris]
        p2 = [t.get("p2") for t in tris]
        p3 = [t.get("p3") for t in tris]
        objects.append({
            "id": obj.get("id"),
            "name": obj.get("name"),
            "pid": obj.get("pid"),
            "vertices": verts,
            "faces": faces,
            "p1": p1,
            "all_p123": all(a is not None and a == b == c for a, b, c in zip(p1, p2, p3)),
        })
    build = root.find("c:build", NS)
    items = [
        {"objectid": it.get("objectid"), "transform": it.get("transform")}
        for it in build.findall("c:item", NS)
    ]
    return {
        "bad": bad, "names": names, "root": root,
        "basecolors": basecolors, "groupcolors": groupcolors,
        "objects": objects, "items": items,
    }


def main():
    rep = json.loads(REPORT.read_text())
    vols = {}
    tris_total = {}
    single_q = None

    for key, expect in (("3mf_single", rep["3mf_single"]), ("3mf_parts", rep["3mf_parts"])):
        path = ROOT / expect["path"]
        check(f"{key} exists", path.exists(), str(path))
        if not path.exists():
            continue
        check(f"{key} sha256 matches report", sha(path) == expect["sha256"], sha(path))
        q = read_3mf(path)
        if key == "3mf_single":
            single_q = q
        check(f"{key} zip CRC ok", q["bad"] is None, str(q["bad"]))
        check(f"{key} exactly 3 zip entries", len(q["names"]) == 3, str(q["names"]))
        check(f"{key} no model_settings", "Metadata/model_settings.config" not in q["names"])
        check(f"{key} no parent components", not q["root"].findall(".//c:components", NS))
        check(f"{key} basematerials 3", len(q["basecolors"]) == 3, str(q["basecolors"]))
        check(f"{key} colorgroup 3", len(q["groupcolors"]) == 3, str(q["groupcolors"]))
        check(f"{key} palette order",
              all(c.upper().startswith(e[0]) for c, e in zip(q["groupcolors"], EXPECT)),
              str(q["groupcolors"]))
        check(f"{key} basematerials == colorgroup",
              [c.upper() for c in q["basecolors"]] == [c.upper() for c in q["groupcolors"]])
        check(f"{key} no black in palette",
              all("#1A1A1A" not in c.upper() for c in q["groupcolors"]),
              str(q["groupcolors"]))
        names = [o["name"] for o in q["objects"]]
        if key == "3mf_parts":
            check(f"{key} only Terrain + Dams", names == ["Terrain", "Dams"], str(names))
            check(f"{key} no Roads object", all("Road" not in n for n in names), str(names))
        else:
            check(f"{key} single object only", names == ["Pushihe_Terrain_v5"], str(names))

        key_vol = 0.0
        key_tris = 0
        for o in q["objects"]:
            check(f"{key} {o['name']} all p1=p2=p3", o["all_p123"])
            check(f"{key} {o['name']} pid=2", o["pid"] == "2")
            check(f"{key} {o['name']} face indices in range",
                  int(o["faces"].min()) >= 0 and int(o["faces"].max()) < len(o["vertices"]))
            edge_count = collections.Counter()
            for a, b, c in o["faces"]:
                for x, y in ((a, b), (b, c), (c, a)):
                    edge_count[(min(int(x), int(y)), max(int(x), int(y)))] += 1
            bad_edges = sum(1 for v in edge_count.values() if v != 2)
            check(f"{key} {o['name']} closed 2-manifold", bad_edges == 0, f"{bad_edges} bad edges")
            v0 = o["vertices"][o["faces"][:, 0]]
            v1 = o["vertices"][o["faces"][:, 1]]
            v2 = o["vertices"][o["faces"][:, 2]]
            vol = float(np.einsum("ij,ij->i", v0, np.cross(v1, v2)).sum() / 6.0)
            check(f"{key} {o['name']} positive volume", vol > 0, f"{vol:.3f} mm3")
            key_vol += vol
            key_tris += len(o["faces"])
        vols[key] = key_vol
        tris_total[key] = key_tris

    if "3mf_single" in vols and "3mf_parts" in vols:
        check("single and parts triangle counts match",
              tris_total["3mf_single"] == tris_total["3mf_parts"], str(tris_total))
        check("single and parts volumes match",
              abs(vols["3mf_single"] - vols["3mf_parts"]) < 0.05, str(vols))

    if single_q is not None:
        o = single_q["objects"][0]
        lo, hi = o["vertices"].min(axis=0), o["vertices"].max(axis=0)
        check("single bbox width", abs((hi[0] - lo[0]) - 150.0) < 0.01, f"{lo} {hi}")
        check("single bbox depth", abs((hi[1] - lo[1]) - 139.89265) < 0.02, f"{lo} {hi}")
        check("single bbox height", abs((hi[2] - lo[2]) - 31.331) < 0.05, f"{lo} {hi}")

        p1 = np.array([int(x) for x in o["p1"]])
        counts = {i: int((p1 == i).sum()) for i in range(3)}
        check("single uses all three colors", all(v > 0 for v in counts.values()), str(counts))
        check("no out-of-range color index", int(p1.min()) >= 0 and int(p1.max()) <= 2, str(counts))

        # Check blue water flatness across all 4 stepped water levels.
        wtri = p1 == 2
        z = o["vertices"][:, 2]
        tri_z = z[o["faces"][wtri]]
        check("blue triangles exist", int(wtri.sum()) > 20000, str(int(wtri.sum())))
        ptp = np.ptp(tri_z, axis=1)
        check("every blue triangle flat <=0.001mm", float(ptp.max()) < 0.001,
              f"max triangle z span {float(ptp.max()):.6f} mm")
        uniq = np.unique(np.round(tri_z, 3))
        exp_z = sorted(rep["water_flatness"]["expected_z_levels_mm"].values())
        check("blue has exactly 4 stepped water levels",
              len(uniq) == 4 and all(abs(a - b) < 0.01 for a, b in zip(uniq, exp_z)),
              f"actual={uniq.tolist()} expected={exp_z}")

        # Spatial verification of all 4 water zones on TOP surface.
        n_top = 2 * (rep["print"]["rows"] - 1) * (rep["print"]["cols"] - 1)
        p1_top = p1[:n_top]
        cent = o["vertices"][o["faces"][:n_top]].mean(axis=1)
        lon = 124.643 + cent[:, 0] / 150.0 * 0.069
        lat = 40.383 + cent[:, 1] / 139.89264887072463 * 0.049
        is_blue = p1_top == 2

        upper_cnt = int((is_blue & (lon > 124.69) & (lat > 40.41)).sum())
        lower_cnt = int((is_blue & (lon < 124.675) & (lat > 40.4055)).sum())
        mid_cnt = int((is_blue & (lon < 124.660) & (lat < 40.405) & ((lat > 40.390) | (lon < 124.6508))).sum())
        bot_cnt = int((is_blue & (lon > 124.651) & (lat < 40.390)).sum())
        check("upper reservoir blue triangles present", upper_cnt > 2000, str(upper_cnt))
        check("lower reservoir blue triangles present", lower_cnt > 14000, str(lower_cnt))
        check("mid river (lower dam -> downstream dam) blue triangles present", mid_cnt > 2000, str(mid_cnt))
        check("downstream river (south of downstream dam) blue triangles present", bot_cnt > 1000, str(bot_cnt))

        # Check side/base faces are dark grey (0), not black.
        side_base_p1 = p1[n_top:len(o["faces"]) - 44]  # exclude 44 dam triangles
        check("side and base faces are dark grey (index 0)",
              int((side_base_p1 == 0).sum()) == len(side_base_p1),
              f"total={len(side_base_p1)}, dark_grey={int((side_base_p1 == 0).sum())}")

    # Report-level checks.
    check("report exists", REPORT.exists())
    w = rep["water"]
    check("water upper level 382", abs(w["upper"]["level_m"] - 382.0) < 0.01, str(w["upper"]["level_m"]))
    check("water lower level 59", abs(w["lower"]["level_m"] - 59.0) < 0.01, str(w["lower"]["level_m"]))
    check("water levels strictly descend upper > lower > mid > bot",
          w["upper"]["level_m"] > w["lower"]["level_m"] > w["mid_river"]["level_m"] > w["bot_river"]["level_m"],
          str({k: w[k]["level_m"] for k in ("upper", "lower", "mid_river", "bot_river")}))
    check("roads removed from model",
          rep.get("roads") == "removed by request" and rep.get("road_lines") == 0 and rep.get("road_solids") == 0)
    check("only 3 dam structures remain", len(rep["structures"]) == 3,
          str([s["source_id"] for s in rep["structures"]]))
    check("tunnel outlet and switch station gone",
          all(s["source_id"] not in ("way/1019397031", "way/1019397032") for s in rep["structures"]))
    st = {s["source_id"]: s for s in rep["structures"]}
    check("all dams true scale 1.0", all(st[k]["footprint_scale"] == 1.0 for k in st))
    check("lower dam crest 70.1 > lower water 59", abs(st["way/672451672"]["crest_m"] - 70.1) < 0.01)
    check("upper dam crest near 394", 393.9 <= st["way/956430432"]["crest_m"] <= 395.6,
          str(st["way/956430432"]["crest_m"]))
    check("downstream dam crest > mid river + 10m",
          st["way/672450878"]["crest_m"] >= w["mid_river"]["level_m"] + 10.0,
          f"crest={st['way/672450878']['crest_m']}, mid={w['mid_river']['level_m']}")
    check("bands sum to 100%",
          abs(sum(b["fraction_percent"] for b in rep["band_stats"]) - 100.0) < 0.05,
          str(rep["band_stats"]))
    check("protected v1/v4 outputs unchanged", rep["protected_unchanged"])

    # Measured OSM lower dam length check.
    src = json.loads((ROOT / "print" / "data" / "osm-structures-core.json").read_text())
    def len_m(coords):
        s = 0.0
        for a, b in zip(coords, coords[1:]):
            dy = (b["lat"] - a["lat"]) * 110574.0
            dx = (b["lon"] - a["lon"]) * 111320.0 * math.cos(math.radians(40.4075))
            s += math.hypot(dx, dy)
        return s
    way = next(el for el in src["elements"] if el["id"] == 672451672)
    L = len_m(way["geometry"])
    check("lower dam OSM length ~332m", 325 <= L <= 340, f"{L:.1f} m")

    failed = [c for c in checks if not c["ok"]]
    out = {
        "checks_total": len(checks),
        "checks_failed": len(failed),
        "verdict": "PASS" if not failed else "FAIL",
        "checks": checks,
    }
    p = ROOT / "print" / "verify-report-v5.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({
        "verdict": out["verdict"],
        "total": out["checks_total"],
        "failed": out["checks_failed"],
        "failures": failed,
    }, ensure_ascii=False, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
