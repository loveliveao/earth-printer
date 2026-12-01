#!/usr/bin/env python3
"""Prepare OSM upper water/building and Sentinel-2 NDWI lower water."""
from __future__ import annotations

import json
import math
from pathlib import Path

import contourpy
import numpy as np
import shapely
from matplotlib.path import Path as MplPath
from shapely.geometry import Polygon, box, mapping

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
CORE = (124.643, 40.383, 124.712, 40.432)  # west, south, east, north
NDWI_THRESHOLD = 0.1


def utm51_to_lonlat(x: float, y: float) -> tuple[float, float]:
    """Inverse Snyder UTM, zone 51N, WGS84."""
    a = 6378137.0
    f = 1 / 298.257223563
    k0 = 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    x = (x - 500000) / k0
    m = y / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
          + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
          + (151 * e1**3 / 96) * math.sin(6 * mu)
          + (1097 * e1**4 / 512) * math.sin(8 * mu))
    sp, cp, tp = math.sin(p1), math.cos(p1), math.tan(p1)
    c = ep2 * cp**2
    t = tp**2
    n = a / math.sqrt(1 - e2 * sp**2)
    r = a * (1 - e2) / (1 - e2 * sp**2)**1.5
    d = x / n
    lat = p1 - (n * tp / r) * (d**2 / 2 - (5 + 3*t + 10*c - 4*c**2 - 9*ep2) * d**4 / 24
          + (61 + 90*t + 298*c + 45*t**2 - 252*ep2 - 3*c**2) * d**6 / 720)
    lon = (123 * math.pi / 180 + (d - (1 + 2*t + c) * d**3 / 6
          + (5 - 2*c + 28*t - 3*c**2 + 8*ep2 + 24*t**2) * d**5 / 120) / cp)
    return math.degrees(lon), math.degrees(lat)


def main() -> None:
    ndwi_dir = DATA / "ndwi"
    meta = json.loads((ndwi_dir / "ndwi.json").read_text())
    width, height = meta["width"], meta["height"]
    ndwi = np.fromfile(ndwi_dir / "ndwi.f32", dtype="<f4").reshape(height, width)
    wet = ndwi > NDWI_THRESHOLD

    # Select the largest connected water body: the lower reservoir and its
    # upstream channel. The separate upper reservoir is taken from OSM instead.
    seen = np.zeros_like(wet)
    components: list[list[tuple[int, int]]] = []
    for row, col in zip(*np.nonzero(wet)):
        if seen[row, col]:
            continue
        stack = [(int(row), int(col))]
        seen[row, col] = True
        points: list[tuple[int, int]] = []
        while stack:
            rr, cc = stack.pop()
            points.append((rr, cc))
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = rr + dr, cc + dc
                if 0 <= nr < height and 0 <= nc < width and wet[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    stack.append((nr, nc))
        components.append(points)
    points = max(components, key=len)
    selected = np.zeros_like(wet)
    rr, cc = zip(*points)
    selected[rr, cc] = True

    contours = contourpy.contour_generator(
        z=selected.astype(float), x=np.arange(width), y=np.arange(height),
        name="serial", fill_type=contourpy.FillType.OuterCode,
    ).filled(0.5, 1.5)
    if len(contours[0]) != 1:
        raise RuntimeError(f"Expected one lower-reservoir contour, got {len(contours[0])}")
    vertices, codes = contours[0][0], contours[1][0]
    rings = MplPath(vertices, codes).to_polygons()

    def to_lonlat(ring: np.ndarray) -> list[tuple[float, float]]:
        x = meta["origin"][0] + (meta["window"][0] + ring[:, 0]) * meta["resolution"][0]
        y = meta["origin"][1] + (meta["window"][1] + ring[:, 1]) * meta["resolution"][1]
        return [utm51_to_lonlat(float(xx), float(yy)) for xx, yy in zip(x, y)]

    lower_utm_area = abs(float(shapely.area(Polygon(rings[0], rings[1:])))) * 100.0
    lower = shapely.make_valid(Polygon(to_lonlat(rings[0]), [to_lonlat(r) for r in rings[1:]]))
    lower = shapely.intersection(lower, box(*CORE)).simplify(0.00003, preserve_topology=True)
    if lower.is_empty:
        raise RuntimeError("Lower NDWI water polygon is empty after core-AOI clipping")

    upper_fc = json.loads((DATA / "water-upper-osm.geojson").read_text())
    upper_fc["features"][0]["properties"].update({"name": "上水库", "source_id": "way/956430431"})
    lower_feature = {
        "type": "Feature",
        "properties": {
            "name": "下水库及上游河道",
            "source": "Sentinel-2 L2A B03/B08 NDWI",
            "scene": "S2A_51TXE_20240827_0_L2A",
            "threshold": NDWI_THRESHOLD,
            "selected_component_pixels": len(points),
            "selected_component_area_m2_utm": lower_utm_area,
            "note": "NDWI extraction clipped to core AOI; not a surveyed shoreline",
        },
        "geometry": mapping(lower),
    }
    (DATA / "water-lower-ndwi.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": [lower_feature]}, ensure_ascii=False, indent=2))
    combined = {"type": "FeatureCollection", "features": upper_fc["features"] + [lower_feature]}
    (DATA / "water-polygons.geojson").write_text(json.dumps(combined, ensure_ascii=False, indent=2))

    building_fc = {"type": "FeatureCollection", "features": []}
    structures_path = DATA / "osm-structures-core.json"
    if structures_path.exists():
        # Real OSM structures only: one building, one substation and two dams.
        # Underground features (power=plant, man_made=pipeline) are left out of
        # the surface model. Dam ways are lines, so they are buffered to a
        # 24 m wide crest footprint (approximation, not a surveyed crest).
        dam_ids = {672450878: "下游坝体", 672451672: "下水库坝体", 956430432: "上水库坝体"}
        wanted = {1019397031, 1019397032, *dam_ids}
        m_lon = 111320.0 * math.cos(math.radians(40.4075))
        m_lat = 110574.0
        origin = (124.6775, 40.4075)

        def to_metric(geom):
            return shapely.affinity.affine_transform(
                geom, [m_lon, 0, 0, m_lat, -origin[0] * m_lon, -origin[1] * m_lat])

        def to_lonlat_geom(geom):
            return shapely.affinity.affine_transform(
                geom, [1 / m_lon, 0, 0, 1 / m_lat, origin[0], origin[1]])

        from shapely.geometry import LineString

        for el in json.loads(structures_path.read_text())["elements"]:
            if el["type"] != "way" or el["id"] not in wanted:
                continue
            coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if el["id"] in dam_ids:
                geom = to_lonlat_geom(to_metric(LineString(coords)).buffer(12.0, cap_style="flat"))
                height, name = 20.0, dam_ids[el["id"]]
                note = "OSM dam way buffered to a 24 m crest; flat-crest style; height_m ignored"
                footprint_scale = 1.0 if el["id"] == 956430432 else 3.0
            elif el["id"] == 1019397031:
                geom = Polygon(coords).buffer(0)
                height, name = 4.0, "OSM 建筑"
                note = "height_m=4 reduced from 6; footprint_scale 1.5, print assumptions"
                footprint_scale = 1.5
            else:
                geom = Polygon(coords).buffer(0)
                height, name = 3.0, "开关站 (power=substation)"
                note = "height_m=3 reduced from 5; footprint_scale 1.5, print assumptions"
                footprint_scale = 1.5
            geom = shapely.intersection(geom, box(*CORE))
            if geom.is_empty:
                continue
            building_fc["features"].append({
                "type": "Feature",
                "properties": {
                    "name": name, "source": "OSM", "source_id": f"way/{el['id']}",
                    "height_m": height, "height_note": note,
                    # The upper dam keeps its true plan size; enlarging it
                    # threefold would make it span about 55 mm of the model.
                    "print_footprint_scale": footprint_scale,
                    "print_style": "flat_crest" if el["id"] in dam_ids else "building",
                    "area_m2_approx": round(abs(shapely.area(to_metric(geom))), 1),
                    "note": "非测绘成果；地下厂房/输水管道不进入地表模型",
                },
                "geometry": mapping(geom),
            })
    else:
        building_fc = json.loads((DATA / "building-osm.geojson").read_text())
        for feature in building_fc["features"]:
            feature["properties"].update({"name": "OSM 建筑", "height_note": "height_m=6 is a print-model assumption, not an OSM tag"})
    (DATA / "buildings.geojson").write_text(json.dumps(building_fc, ensure_ascii=False, indent=2))
    print(json.dumps({
        "water_polygons": len(combined["features"]),
        "upper_source": "OSM way/956430431",
        "lower_ndwi_threshold": NDWI_THRESHOLD,
        "lower_selected_component_pixels": len(points),
        "lower_selected_component_area_m2": round(lower_utm_area, 1),
        "lower_clipped_bounds": list(lower.bounds),
        "buildings": len(building_fc["features"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
