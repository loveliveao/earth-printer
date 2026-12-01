#!/usr/bin/env python3
"""Build Pushihe black/white/gray/blue six-part 3MF with satprint 0.5.2.

New files only: v1 four-color and original four-format products are not written.
Terrain bands use the real DEM (<100 m, 100–430 m, >=430 m). The same water,
five structures and OpenFreeMap roads as the corrected v1 model are retained.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import time
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, shape

from satprint.buildings import Building, building_mesh
from satprint.mesh import check_watertight, plate_center, write_3mf, write_binary_stl
from satprint.osm import VectorTileClient
from satprint.roads import road_mesh, roads_from_vector_tiles
from satprint.terrain import BBox, Heightmap, PrintParams, prepare_relief
from satprint.water import water_mask

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
OUT = ROOT / "out"
CORE = (124.643, 40.383, 124.712, 40.432)
WIDTH_MM = 150.0
BASE_MM = 7.0
EXAGGERATION = 1.4
BUILDING_FOOTPRINT_SCALE = 3.0
BUILDING_SCALE = 8.0
BUILDING_MIN_HEIGHT_MM = 0.8
ROAD_ZOOM = 14
COLORS = {"black": "#1A1A1A", "gray": "#8A9096",
          "white": "#F2F2F2", "blue": "#2F76B5"}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v1 = load_module("build_4color_v1", Path(__file__).with_name("build-4color.py"))
partition = load_module("terrain_partition_bwgb",
                        Path(__file__).with_name("terrain_partition_bwgb.py"))
structures_fine = load_module("structures_fine",
                             Path(__file__).with_name("structures_fine.py"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_hashes() -> dict:
    paths = [ROOT / "out" / "geo-relief-pushihe-4color.3mf"]
    baseline = {}
    for line in (DATA / "original-out.sha256").read_text().splitlines():
        digest, name = line.split(None, 1)
        baseline[name.strip()] = digest
    paths += [ROOT / name for name in sorted(baseline)]
    return {str(p.relative_to(ROOT)): {"bytes": p.stat().st_size, "sha256": sha256(p)}
            for p in paths}


def main() -> None:
    started = time.time()
    suffix = os.environ.get("PUSHIHE_SUFFIX", "")
    dem_cols = os.environ.get("PUSHIHE_DEM_COLS")
    if dem_cols:
        v1.DEM_COLS = int(dem_cols)
    protected_before = protected_hashes()
    bbox = BBox(CORE[1], CORE[0], CORE[3], CORE[2])
    ground_w, ground_h = bbox.ground_size_m()
    dem, dem_info = v1.load_core_dem(bbox)
    hm = Heightmap(dem, ground_w, ground_h,
                   source="Copernicus DEM GLO-30 (local data/dem crop)", bbox=bbox)
    relief, info = prepare_relief(hm, PrintParams(
        width_mm=WIDTH_MM, base_mm=BASE_MM, exaggeration=EXAGGERATION))
    width_mm, depth_mm, base_mm = info["width_mm"], info["depth_mm"], info["base_mm"]
    mm_per_m = info["mm_per_m_plan"]

    water_fc = json.loads((DATA / "water-polygons.geojson").read_text())
    water_polys = []
    water_named = []
    for feature in water_fc["features"]:
        geom = shape(feature["geometry"])
        parts = [g for g in (geom.geoms if geom.geom_type == "MultiPolygon" else [geom])
                 if not g.is_empty]
        water_polys += parts
        water_named += [(str(feature["properties"].get("name", "water")), g) for g in parts]
    original_water = water_mask(water_polys, bbox, relief, width_mm, depth_mm,
                                sea_level_flat=False)
    raw_bands, cell_z = partition.elevation_labels(dem, 100.0, 430.0)
    combined = raw_bands.copy()
    combined[original_water] = partition.WATER
    labels, cleanup = partition.fix_multilabel_diagonals(combined, cell_z)
    cleanup["original_water_cells"] = int(original_water.sum())
    cleanup["thresholds_m"] = {"low": "<100", "mid": "100–<430", "high": ">=430"}
    cleanup["threshold_adjustment_m"] = 0
    print(f"[partition] cells={labels.size} cleanup={cleanup}", flush=True)

    terrain_meshes, water_mesh = partition.partition_terrain(
        relief, width_mm, depth_mm, base_mm, labels, raw_bands)

    building_fc = json.loads((DATA / "buildings.geojson").read_text())
    buildings_mesh, structure_footprints, structure_reports = structures_fine.build_structures(
        building_fc, bbox, relief, width_mm, depth_mm, base_mm, mm_per_m,
        mm_per_m_vertical=info["mm_per_m_vertical"],
        min_elev_m=info["min_elev_m"], core=CORE,
        water_named=water_named, building_scale=BUILDING_SCALE,
        building_footprint_scale=BUILDING_FOOTPRINT_SCALE,
        building_min_height_mm=BUILDING_MIN_HEIGHT_MM)
    if buildings_mesh.count != 5 or len(structure_reports) != 5:
        raise RuntimeError(
            f"expected five structures, got mesh={buildings_mesh.count}, "
            f"reports={len(structure_reports)}")

    vt = VectorTileClient(cache_dir=str(DATA / "_vtcache"))
    tiles = vt.tiles(bbox, zoom=ROAD_ZOOM)
    road_lines = roads_from_vector_tiles(tiles)
    roads = road_mesh(road_lines, water=water_polys,
                      footprints=structure_footprints, bbox=bbox,
                      relief_mm=relief, width_mm=width_mm, depth_mm=depth_mm,
                      base_mm=base_mm, mm_per_m=mm_per_m, detail="all")
    if not roads.count:
        raise RuntimeError("no roads survived")

    # First-use color order fixes AMS 1=black, 2=gray, 3=white, 4=blue.
    parts = [
        ("terrain-low", terrain_meshes[0], COLORS["black"]),
        ("terrain-mid", terrain_meshes[1], COLORS["gray"]),
        ("terrain-high", terrain_meshes[2], COLORS["white"]),
        ("water", water_mesh, COLORS["blue"]),
        ("buildings", buildings_mesh.as_mesh(), COLORS["white"]),
        ("roads", roads.as_mesh(), COLORS["black"]),
    ]
    expected_extruders = [1, 2, 3, 4, 3, 1]
    stl_names = ["01-terrain-low.stl", "02-terrain-mid.stl", "03-terrain-high.stl",
                 "04-water.stl", "05-buildings.stl", "06-roads.stl"]
    stl_dir = OUT / f"stl-4color-bwgb{suffix}"
    stl_dir.mkdir(parents=True, exist_ok=True)

    total_cells = int(labels.size)
    exposed = labels != partition.WATER
    band_stats = []
    for band, name, color, extruder in ((0, "terrain-low", COLORS["black"], 1),
                                        (1, "terrain-mid", COLORS["gray"], 2),
                                        (2, "terrain-high", COLORS["white"], 3)):
        all_count = int(((raw_bands == band)).sum())
        final_under_count = int((((labels == band) | ((labels == partition.WATER) &
                                                       (raw_bands == band)))).sum())
        exposed_count = int(((labels == band) & exposed).sum())
        band_stats.append({
            "part": name, "color": color, "extruder": extruder,
            "raw_dem_cells": all_count,
            "raw_dem_fraction_percent": round(100 * all_count / total_cells, 4),
            "final_cells_including_underwater": final_under_count,
            "final_fraction_including_underwater_percent": round(100 * final_under_count / total_cells, 4),
            "exposed_cells": exposed_count,
            "exposed_fraction_of_land_percent": round(100 * exposed_count / int(exposed.sum()), 4),
            "exposed_fraction_of_block_percent": round(100 * exposed_count / total_cells, 4),
        })

    report = {
        "model": f"geo-relief-pushihe-4color-bwgb{suffix}",
        "suffix": suffix,
        "dem_cols_override": int(dem_cols) if dem_cols else None,
        "bbox_wsen": list(CORE),
        "bbox_area_km2": round(ground_w * ground_h / 1e6, 3),
        "dem": dem_info,
        "print": {k: info[k] for k in ("width_mm", "depth_mm", "base_mm", "relief_mm",
                                       "height_mm", "min_elev_m", "max_elev_m",
                                       "plan_scale", "exaggeration", "rows", "cols")},
        "partition": cleanup,
        "cell_count": total_cells,
        "water_cells_final": int((labels == partition.WATER).sum()),
        "water_fraction_percent": round(100 * float((labels == partition.WATER).mean()), 4),
        "water_skin_mm": partition.WATER_SKIN_MM,
        "band_stats": band_stats,
        "source_data": {
            "dem": "data/dem/dem.f32 (Copernicus GLO-30, unmodified)",
            "water": "print/data/water-polygons.geojson (OSM upper + Sentinel-2 B03/B08 NDWI lower)",
            "buildings": "print/data/buildings.geojson (five OSM structures; flat-crest dam style in structures_fine.py)",
            "roads": f"OpenFreeMap vector tiles zoom {ROAD_ZOOM}, local cache print/data/_vtcache",
        },
        "building_solids": buildings_mesh.count,
        "structures": structure_reports,
        "road_lines": len(road_lines),
        "road_solids": roads.count,
        "terrain_full_column": True,
        "parts": [],
        "colors": COLORS,
        "plate": "256x256, center (128,128)",
        "upstream": "satprint 0.5.2 (BSD-3-Clause), unmodified, driven as a library",
        "protected_before": protected_before,
    }
    for (name, mesh, color), extruder, stl_name in zip(parts, expected_extruders, stl_names):
        wt = check_watertight(mesh)
        volume = float(mesh.volume_mm3())
        if not wt["watertight"] or volume <= 0:
            raise RuntimeError(f"invalid {name}: watertight={wt}, volume={volume}")
        stl_path = stl_dir / stl_name
        write_binary_stl(mesh, str(stl_path), name=f"pushihe-bwgb-{name}")
        lo, hi = mesh.bounds()
        report["parts"].append({
            "part": name, "color": color, "extruder": extruder,
            "vertices": int(mesh.vertices.shape[0]), "triangles": mesh.triangle_count,
            "volume_mm3": round(volume, 3),
            "bounds_min_mm": [round(float(x), 3) for x in lo],
            "bounds_max_mm": [round(float(x), 3) for x in hi],
            "watertight": wt["watertight"], "winding_consistent": wt["duplicate_directed_edges"] == 0,
            "boundary_edges": int(wt["boundary_edges"]),
            "stl": str(stl_path.relative_to(ROOT)), "stl_bytes": stl_path.stat().st_size,
            "stl_sha256": sha256(stl_path),
        })
        print(f"[part] {name} tris={mesh.triangle_count} volume={volume:.1f} "
              f"watertight={wt['watertight']}", flush=True)

    attribution = (
        "Pushihe core AOI black/gray/white/blue edition. DEM: Copernicus GLO-30 local crop. "
        "Bands: <100m black, 100-430m gray, >=430m white. Water: OSM way/956430431 upper "
        "and Sentinel-2 L2A 2024-08-27 B03/B08 NDWI>0.1 lower. Five OSM structures and "
        "OpenFreeMap roads. Visibility exaggerations are documented; not surveyed. "
        "Built with unmodified satprint 0.5.2 (BSD-3-Clause)."
    )
    target = OUT / f"geo-relief-pushihe-4color-bwgb{suffix}.3mf"
    target.write_bytes(write_3mf(parts, name=f"geo-relief-pushihe-4color-bwgb{suffix}",
                                 attribution=attribution, plate_center=plate_center("256")))
    report["3mf"] = str(target.relative_to(ROOT))
    report["3mf_bytes"] = target.stat().st_size
    report["3mf_sha256"] = sha256(target)
    preview_path = OUT / f"geo-relief-pushihe-4color-bwgb{suffix}-preview.png"
    preview = load_module("preview_bwgb", Path(__file__).with_name("preview-bwgb.py"))
    preview.render_preview(parts, relief, labels, width_mm, depth_mm, base_mm, bbox,
                           preview_path, band_stats)
    report["preview"] = str(preview_path.relative_to(ROOT))
    protected_after = protected_hashes()
    report["protected_after"] = protected_after
    report["protected_unchanged"] = protected_before == protected_after
    if not report["protected_unchanged"]:
        raise RuntimeError("a protected v1/original output changed")
    report["elapsed_s"] = round(time.time() - started, 1)
    report_path = ROOT / "print" / f"build-report-bwgb{suffix}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"3mf": report["3mf"], "bytes": report["3mf_bytes"],
                      "sha256": report["3mf_sha256"], "bands": band_stats,
                      "elapsed_s": report["elapsed_s"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
