#!/usr/bin/env python3
"""Place ordinary OSM structures and flat-crest dams on the fine relief.

Ordinary buildings keep satprint's prism behaviour. Dams do not: a real dam
crest is roughly level, so each dam is a flat-topped prism whose crest sits a
little above the nearby water surface (or, when no water is close, above the
highest ground under the footprint). This avoids the old ground.max()+20 m
wall that towered over the reservoir.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon, box, shape

from satprint.buildings import Building, _prism, _sample, building_mesh, model_projection
from satprint.mesh import BuildingMesh, merge_building_meshes

DAM_CREST_MARGIN_M = 12.0
NEAR_WATER_MAX_M = 500.0
TUNNEL_BUILDING_ID = "way/1019397031"
SUBSTATION_ID = "way/1019397032"

# Height/footprint overrides are print-model assumptions, not OSM tags. The
# tunnel portal and substation looked oversized at the old 3x footprint.
STRUCTURE_OVERRIDES = {
    TUNNEL_BUILDING_ID: {"print_footprint_scale": 1.5, "height_m": 4.0},
    SUBSTATION_ID: {"print_footprint_scale": 1.5, "height_m": 3.0},
}


def _polygons(geom) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if hasattr(geom, "geoms"):
        return [p for g in geom.geoms for p in _polygons(g)]
    return []


def _largest_polygon(geom) -> Polygon | None:
    polys = _polygons(shapely.make_valid(geom) if geom is not None else None)
    return max(polys, key=lambda p: p.area) if polys else None


def _water_levels(water_model: list[tuple[str, Polygon]], relief: np.ndarray,
                  width_mm: float, depth_mm: float, mm_per_m_vertical: float,
                  min_elev_m: float) -> list[tuple[str, Polygon, float]]:
    out = []
    for name, poly in water_model:
        rings = [np.asarray(poly.exterior.coords)]
        rings += [np.asarray(r.coords) for r in poly.interiors]
        coords = np.vstack(rings)
        if coords.size == 0:
            continue
        r = _sample(relief, width_mm, depth_mm, coords)
        level = min_elev_m + float(np.min(r)) / mm_per_m_vertical
        out.append((name, poly, level))
    return out


def build_structures(feature_collection: dict[str, Any], bbox, relief: np.ndarray,
                     width_mm: float, depth_mm: float, base_mm: float,
                     mm_per_m: float, mm_per_m_vertical: float, min_elev_m: float,
                     core: tuple[float, float, float, float],
                     water_named: list[tuple[str, Polygon]],
                     building_scale: float = 8.0,
                     building_footprint_scale: float = 3.0,
                     building_min_height_mm: float = 0.8,
                     sink_mm: float = 0.3):
    """Return (merged BuildingMesh, lon/lat footprints, per-structure reports)."""
    to_model = model_projection(bbox, width_mm, depth_mm)
    frame = box(0.05, 0.05, width_mm - 0.05, depth_mm - 0.05)
    water_model = []
    for name, poly in water_named:
        mp = _largest_polygon(shapely.transform(poly, to_model))
        if mp is not None and mp.area > 0:
            water_model.append((name, mp))
    water_levels = _water_levels(water_model, relief, width_mm, depth_mm,
                                 mm_per_m_vertical, min_elev_m)

    regular: list[Building] = []
    regular_footprints: list[Polygon] = []
    dam_meshes: list[BuildingMesh] = []
    footprints: list[Polygon] = []
    reports: list[dict[str, Any]] = []

    for feature in feature_collection["features"]:
        props = dict(feature["properties"])
        sid = str(props.get("source_id", ""))
        if sid in STRUCTURE_OVERRIDES:
            props.update(STRUCTURE_OVERRIDES[sid])
        name = str(props.get("name", ""))
        geom = shapely.make_valid(shape(feature["geometry"]))
        if geom.is_empty:
            continue
        footprint_scale = float(props.get("print_footprint_scale", building_footprint_scale))
        geom = shapely.affinity.scale(geom, xfact=footprint_scale,
                                      yfact=footprint_scale, origin="centroid")
        geom = shapely.intersection(geom, box(*core))
        if geom.is_empty:
            continue
        is_dam = "坝体" in name or props.get("print_style") == "flat_crest"
        if not is_dam:
            h = float(props["height_m"])
            regular.append(Building(footprint=geom, height_m=h, osm_id=sid))
            regular_footprints.append(geom)
            footprints.append(geom)
            reports.append({
                "source_id": sid, "name": name, "style": "building prism",
                "height_m": h, "footprint_scale": footprint_scale,
                "footprint_scale_note": "print exaggeration, not surveyed",
            })
            continue

        poly = _largest_polygon(shapely.transform(geom, to_model).simplify(
            0.05, preserve_topology=True))
        if poly is None:
            continue
        poly = _largest_polygon(shapely.intersection(poly, frame))
        if poly is None or poly.area <= 0:
            continue
        ring = np.asarray(poly.exterior.coords)
        rg = _sample(relief, width_mm, depth_mm, ring)
        gmin = min_elev_m + float(rg.min()) / mm_per_m_vertical
        gmax = min_elev_m + float(rg.max()) / mm_per_m_vertical

        nearest = min(water_levels, key=lambda item: poly.distance(item[1]),
                      default=None)
        if nearest is not None and poly.distance(nearest[1]) / mm_per_m <= NEAR_WATER_MAX_M:
            wname, _, wlevel = nearest
            crest = wlevel + DAM_CREST_MARGIN_M
            basis = (f"near water {wname} min {wlevel:.1f} m + "
                     f"{DAM_CREST_MARGIN_M:.0f} m")
            water_distance_m = round(poly.distance(nearest[1]) / mm_per_m, 1)
        else:
            crest = gmax + DAM_CREST_MARGIN_M
            basis = f"local ground max {gmax:.1f} m + {DAM_CREST_MARGIN_M:.0f} m (no water within {NEAR_WATER_MAX_M:.0f} m)"
            water_distance_m = (round(poly.distance(nearest[1]) / mm_per_m, 1)
                                if nearest is not None else None)

        # An authoritative published crest elevation wins over the generic
        # water+margin rule. This is used for the lower reservoir dam whose
        # official crest is 70.1 m, slightly above the 59 m DEM water surface.
        crest_override = props.get("print_crest_m")
        if crest_override is not None:
            crest = float(crest_override)
            basis = f"authoritative print_crest_m override {crest:.1f} m"

        z_bottom = base_mm + float(rg.min()) - sink_mm
        z_top = base_mm + (crest - min_elev_m) * mm_per_m_vertical
        prism = _prism(poly, float(z_bottom), float(z_top))
        if prism is None:
            raise RuntimeError(f"could not build flat-crest dam {sid}")
        v, r, w = prism
        dam_meshes.append(BuildingMesh(v.astype(np.float32), r.astype(np.int64),
                                       w.astype(np.int64), 1))
        footprints.append(geom)
        reports.append({
            "source_id": sid, "name": name, "style": "flat-crest dam",
            "height_m": props.get("height_m"), "footprint_scale": footprint_scale,
            "ground_min_m": round(gmin, 2), "ground_max_m": round(gmax, 2),
            "crest_m": round(crest, 2), "crest_basis": basis,
            "nearest_water_distance_m": water_distance_m,
            "z_bottom_mm": round(float(z_bottom), 3),
            "z_top_mm": round(float(z_top), 3),
            "note": "flat crest replaces ground.max()+height; not a surveyed crest",
        })

    regular_mesh = building_mesh(regular, bbox, relief, width_mm, depth_mm, base_mm,
                                 mm_per_m, scale=building_scale,
                                 min_height_mm=building_min_height_mm,
                                 sink_mm=sink_mm) if regular else BuildingMesh.empty()
    dam_mesh = merge_building_meshes(*dam_meshes) if dam_meshes else BuildingMesh.empty()
    mesh = merge_building_meshes(regular_mesh, dam_mesh)
    if mesh.count != len(reports):
        raise RuntimeError(f"structure count mismatch: mesh={mesh.count}, reports={len(reports)}")
    return mesh, footprints, reports
