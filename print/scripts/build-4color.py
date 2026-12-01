#!/usr/bin/env python3
"""Build the Pushihe four-color Bambu 3MF on top of satprint 0.5.2.

Differences from the satprint CLI (no upstream source is patched):
  * the DEM is the local Copernicus GLO-30 crop in data/dem (satprint's --file
    path cannot combine a local file with an explicit --bbox crop);
  * water polygons come from print/data/water-polygons.geojson (OSM upper
    reservoir + Sentinel-2 NDWI lower reservoir) instead of vector tiles, which
    have no lower-reservoir water polygon;
  * buildings come from print/data/buildings.geojson (OSM building, substation
    and two dam ways) instead of the Overture/OpenFreeMap building fetch;
  * no frame, so exactly four filaments are used: 1 land, 2 water,
    3 buildings, 4 roads (satprint numbers filaments by first-use color order).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, shape

from satprint.buildings import Building, building_mesh, model_projection
from satprint.mesh import (
    Mesh,
    check_watertight,
    heightmap_to_mesh,
    plate_center,
    write_3mf,
    write_binary_stl,
)
from satprint.osm import VectorTileClient
from satprint.roads import road_mesh, roads_from_vector_tiles
from satprint.terrain import BBox, Heightmap, PrintParams, prepare_relief
from satprint.water import multicolor_parts, water_mask

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
OUT = ROOT / "out"
CORE = (124.643, 40.383, 124.712, 40.432)  # west, south, east, north (core AOI)
WIDTH_MM = 150.0
BASE_MM = 7.0            # same base as the existing four-format products
EXAGGERATION = 1.4       # same zScale as the existing four-format products
DEM_COLS = 200           # ~30 m ground sampling, no invented detail
BUILDING_FOOTPRINT_SCALE = 3.0  # print visibility, see README
BUILDING_SCALE = 8.0            # vertical-only exaggeration of structures
BUILDING_MIN_HEIGHT_MM = 0.8
ROAD_ZOOM = 14
PLATE = "256"

PART_LABELS = {
    "land": ("01-terrain", "山体/地形"),
    "water": ("02-water", "水体"),
    "buildings": ("03-buildings", "建筑物/构筑物"),
    "roads": ("04-roads", "道路"),
}


def load_core_dem(bbox: BBox) -> tuple[np.ndarray, dict]:
    """Bilinear crop of the local Float32LE GLO-30 DEM onto the core bbox."""
    meta = json.loads((ROOT / "data" / "dem" / "dem.json").read_text())
    w, h = meta["width"], meta["height"]
    west, south, east, north = meta["bounds"]
    dem = np.fromfile(ROOT / "data" / "dem" / "dem.f32", dtype="<f4").reshape(h, w)
    cols = DEM_COLS
    ground_w, ground_h = bbox.ground_size_m()
    rows = round((cols - 1) * ground_h / ground_w) + 1  # square cells in mm
    lon = CORE[0] + (CORE[2] - CORE[0]) * np.arange(cols) / (cols - 1)
    lat = CORE[3] - (CORE[3] - CORE[1]) * np.arange(rows) / (rows - 1)
    cf = (lon - west) / (east - west) * w - 0.5
    rf = (north - lat) / (north - south) * h - 0.5
    c0 = np.clip(np.floor(cf).astype(int), 0, w - 2)
    r0 = np.clip(np.floor(rf).astype(int), 0, h - 2)
    tc = np.clip(cf - c0, 0.0, 1.0)
    tr = np.clip(rf - r0, 0.0, 1.0)
    top = dem[r0[:, None], c0[None, :]] * (1 - tc) + dem[r0[:, None], c0[None, :] + 1] * tc
    bot = dem[r0[:, None] + 1, c0[None, :]] * (1 - tc) + dem[r0[:, None] + 1, c0[None, :] + 1] * tc
    data = (top * (1 - tr[:, None]) + bot * tr[:, None]).astype(np.float32)
    return data, {"rows": int(rows), "cols": int(cols), "dem_min_m": float(data.min()),
                  "dem_max_m": float(data.max()), "source_file": "data/dem/dem.f32",
                  "source_bounds": meta["bounds"], "resampling": "bilinear, row 0 = north"}


def main() -> None:
    started = time.time()
    bbox = BBox(CORE[1], CORE[0], CORE[3], CORE[2])
    ground_w, ground_h = bbox.ground_size_m()
    dem, dem_info = load_core_dem(bbox)
    hm = Heightmap(dem, ground_w, ground_h,
                   source="Copernicus DEM GLO-30 (local data/dem crop)", bbox=bbox)
    relief, info = prepare_relief(hm, PrintParams(
        width_mm=WIDTH_MM, base_mm=BASE_MM, exaggeration=EXAGGERATION))
    width_mm, depth_mm, base_mm = info["width_mm"], info["depth_mm"], info["base_mm"]
    mm_per_m = info["mm_per_m_plan"]
    print(f"[dem] {dem.shape} relief {info['relief_mm']:.2f} mm, "
          f"depth {depth_mm:.2f} mm, mm_per_m {mm_per_m:.6f}", flush=True)

    # --- water: OSM upper reservoir + NDWI lower reservoir -------------------
    water_fc = json.loads((DATA / "water-polygons.geojson").read_text())
    water_polys, water_report = [], []
    for feature in water_fc["features"]:
        geom = shape(feature["geometry"])
        geoms = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        for g in geoms:
            if not g.is_empty:
                water_polys.append(g)
        water_report.append({k: v for k, v in feature["properties"].items()})
    mask = water_mask(water_polys, bbox, relief, width_mm, depth_mm, sea_level_flat=False)
    to_model = model_projection(bbox, width_mm, depth_mm)
    xs = (np.arange(dem.shape[1] - 1) + 0.5) / (dem.shape[1] - 1) * width_mm
    ys = depth_mm - (np.arange(dem.shape[0] - 1) + 0.5) / (dem.shape[0] - 1) * depth_mm
    gx, gy = np.meshgrid(xs, ys)
    for feature, report in zip(water_fc["features"], water_report):
        projected = shapely.transform(shape(feature["geometry"]), to_model)
        shapely.prepare(projected)
        cells = int(shapely.contains_xy(projected, gx, gy).sum())
        report["water_cells"] = cells
        report["water_area_mm2"] = round(cells * (width_mm / (dem.shape[1] - 1))
                                         * (depth_mm / (dem.shape[0] - 1)), 2)
        if cells == 0:
            raise RuntimeError(f"water polygon {report.get('name')} produced no cells")
    print(f"[water] polygons={len(water_polys)} cells={int(mask.sum())} "
          f"({100 * mask.mean():.2f}% of the block)", flush=True)

    # --- buildings ----------------------------------------------------------
    buildings = []
    building_fc = json.loads((DATA / "buildings.geojson").read_text())
    for feature in building_fc["features"]:
        props = feature["properties"]
        geom = shape(feature["geometry"])
        footprint_scale = float(props.get("print_footprint_scale", BUILDING_FOOTPRINT_SCALE))
        geom = shapely.affinity.scale(geom, xfact=footprint_scale,
                                      yfact=footprint_scale, origin="centroid")
        geom = shapely.intersection(geom, box(*CORE))
        if geom.is_empty:
            continue
        buildings.append(Building(footprint=geom, height_m=float(props["height_m"]),
                                  osm_id=props.get("source_id", "")))
        props["print_footprint_scale"] = footprint_scale
        props["print_height_mm"] = round(float(props["height_m"]) * mm_per_m * BUILDING_SCALE, 3)
    buildings_mesh = building_mesh(buildings, bbox, relief, width_mm, depth_mm, base_mm,
                                   mm_per_m, scale=BUILDING_SCALE,
                                   min_height_mm=BUILDING_MIN_HEIGHT_MM)
    print(f"[buildings] footprints={len(buildings)} solids={buildings_mesh.count}", flush=True)
    if not buildings_mesh.count:
        raise RuntimeError("no building geometry survived")

    # --- roads --------------------------------------------------------------
    vt = VectorTileClient(cache_dir=str(DATA / "_vtcache"))
    tiles = vt.tiles(bbox, zoom=ROAD_ZOOM)
    road_lines = roads_from_vector_tiles(tiles)
    roads = road_mesh(road_lines, water=water_polys,
                      footprints=[b.footprint for b in buildings], bbox=bbox,
                      relief_mm=relief, width_mm=width_mm, depth_mm=depth_mm,
                      base_mm=base_mm, mm_per_m=mm_per_m, detail="all")
    print(f"[roads] lines={len(road_lines)} solids={roads.count}", flush=True)
    if not roads.count:
        raise RuntimeError("no road geometry; the fourth filament would be missing")

    parts, mask = multicolor_parts(water_polys, bbox, relief, width_mm, depth_mm,
                                   base_mm, sea_level_flat=False,
                                   buildings=buildings_mesh, roads=roads)
    names = [p[0] for p in parts]
    if names != ["land", "water", "buildings", "roads"]:
        raise RuntimeError(f"unexpected part order: {names}")

    OUT.mkdir(exist_ok=True)
    stl_dir = OUT / "stl-4color"
    stl_dir.mkdir(exist_ok=True)
    report = {
        "bbox_wsen": list(CORE),
        "bbox_area_km2": round(ground_w * ground_h / 1e6, 3),
        "ground_size_m": [round(ground_w, 1), round(ground_h, 1)],
        "dem": dem_info,
        "print": {k: info[k] for k in ("width_mm", "depth_mm", "base_mm", "relief_mm",
                                       "height_mm", "min_elev_m", "max_elev_m",
                                       "plan_scale", "exaggeration", "rows", "cols")},
        "water": water_report,
        "water_cells_total": int(mask.sum()),
        "water_fraction_percent": round(100 * float(mask.mean()), 3),
        "water_skin_mm": 0.6,
        "buildings": building_fc["features"] and [f["properties"] for f in building_fc["features"]],
        "building_solids": buildings_mesh.count,
        "road_lines": len(road_lines),
        "road_solids": roads.count,
        "parts": [],
        "plate": PLATE,
        "upstream": "satprint 0.5.2 (BSD-3-Clause), unmodified, driven as a library",
    }
    for name, mesh, color in parts:
        label, zh = PART_LABELS[name]
        lo, hi = mesh.bounds()
        watertight = check_watertight(mesh)
        stl_path = stl_dir / f"{label}.stl"
        write_binary_stl(mesh, str(stl_path), name=f"pushihe-{label}")
        report["parts"].append({
            "part": name, "label_zh": zh, "color": color,
            "extruder": names.index(name) + 1,
            "vertices": int(mesh.vertices.shape[0]), "triangles": mesh.triangle_count,
            "volume_mm3": round(mesh.volume_mm3(), 1),
            "bounds_min_mm": [round(float(v), 3) for v in lo],
            "bounds_max_mm": [round(float(v), 3) for v in hi],
            "watertight": watertight,
            "stl": str(stl_path.relative_to(ROOT)),
            "stl_bytes": stl_path.stat().st_size,
        })
        print(f"[part] {name} tris={mesh.triangle_count} watertight={watertight}", flush=True)

    attribution = (
        "Pushihe pumped-storage core AOI. DEM: Copernicus GLO-30 (DLR/Airbus, local crop). "
        "Water: OSM way/956430431 (upper) + Sentinel-2 L2A 2024-08-27 B03/B08 NDWI>0.1 (lower). "
        "Structures/roads: OpenStreetMap / OpenFreeMap. Footprints and heights exaggerated for "
        "print visibility; not a surveyed product. Built with satprint 0.5.2 (BSD-3-Clause)."
    )
    target = OUT / "geo-relief-pushihe-4color.3mf"
    target.write_bytes(write_3mf(parts, name="geo-relief-pushihe-4color", attribution=attribution,
                                 plate_center=plate_center(PLATE)))
    report["3mf"] = str(target.relative_to(ROOT))
    report["3mf_bytes"] = target.stat().st_size
    preview_path = OUT / "geo-relief-pushihe-4color-preview.png"
    from preview import render_preview
    render_preview(parts, relief, mask, width_mm, depth_mm, base_mm, bbox, preview_path)
    report["preview"] = str(preview_path.relative_to(ROOT))
    report["elapsed_s"] = round(time.time() - started, 1)
    (ROOT / "print" / "build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"3mf": report["3mf"], "bytes": report["3mf_bytes"],
                      "parts": [(p["part"], p["extruder"], p["triangles"]) for p in report["parts"]],
                      "elapsed_s": report["elapsed_s"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
