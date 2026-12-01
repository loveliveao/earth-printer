#!/usr/bin/env python3
"""Build clean v5 three-colour Pushihe model (with full downstream Pushihe River).

Changes over v4:
  * restores the real Pushihe River downstream of the lower reservoir dam
    (NDWI > 0.05) into the blue water layer, split cleanly at the downstream
    weir/dam (way/672450878) into two flat stepped water levels (Scheme B):
      - Upper reservoir:       382.0 m (OSM AND NDWI > 0.1)
      - Lower reservoir:        59.0 m (north of lower dam)
      - Mid river reach:       ~39.4 m (between lower dam and downstream dam)
      - Downstream river reach: ~32.1 m (south/east of downstream dam to border)
  * removes the isolated bottom black patch (and side/base black skirt): all
    terrain <450 m (plus shore apron and side/base skirt) uses dark grey #4E545A;
  * palette becomes clean 3-colour AMS (dark grey / light grey / blue), with
    the exact same Bambu-compatible top-level mesh + m:colorgroup + per-triangle
    p1/p2/p3 structure (no parent assembly, no model_settings.config);
  * keeps all 3 dams at true OSM plan scale (scale=1.0), flat crests, no roads,
    no tunnel outlet/switch station;
  * guarantees every blue triangle is strictly horizontal (<=0.001 mm z-span)
    at one of the four water levels, and preserves all protected v1-v4 files.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import time
import zipfile
from pathlib import Path

import contourpy
import numpy as np
import shapely
from matplotlib.path import Path as MplPath
from shapely.geometry import LineString, Polygon, box, shape

from satprint.mesh import Mesh, heightmap_to_mesh
from satprint.terrain import BBox, Heightmap, PrintParams, gaussian_smooth, prepare_relief

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
OUT = ROOT / "out"
CORE = (124.643, 40.383, 124.712, 40.432)
WIDTH_MM = 150.0
BASE_MM = 7.0
EXAGGERATION = 1.4
DEM_COLS = 400
HIGH_MIN_M = 450.0
NDWI_UPPER_THRESHOLD = 0.1
NDWI_RIVER_THRESHOLD = 0.05
WATER_EDGE_BUFFER = 1  # shore cells flattened to adjacent water level & painted dark grey
DAM_CUT_BUFFER_DEG = 0.00012  # ~12 m half-width inside 24 m dam footprint

# Slot order is Bambu AMS filament order 1..3 (black temporarily removed).
PALETTE = [
    ("Terrain_Main", "#4E545A", "dark grey <450 m + shore + base"),
    ("Terrain_High", "#C9CDD1", "light grey >=450 m + dams"),
    ("Water", "#2F76B5", "blue (4 flat water levels)"),
]
COLOR_IX = {"grey": 0, "lightgrey": 1, "blue": 2}
DAM_IDS = {
    "way/672450878": "下游坝体",
    "way/672451672": "下水库坝体",
    "way/956430432": "上水库坝体",
}


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v1 = load_module("build_4color_v1", Path(__file__).with_name("build-4color.py"))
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
    for name in sorted(baseline):
        p = ROOT / name
        if not p.exists():
            alt = p.with_name("geo-relief-pushihe-" + p.name)
            if alt.exists():
                p = alt
        paths.append(p)
    # Also guard v4 outputs so v5 never alters v4.
    for extra in ("out/geo-relief-pushihe-4color-v4.3mf",
                  "out/geo-relief-pushihe-4color-v4-parts.3mf"):
        ep = ROOT / extra
        if ep.exists():
            paths.append(ep)
    return {str(p.relative_to(ROOT)):
            {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in paths}


def to_utm(lon, lat):
    """Vectorised WGS84 -> UTM zone 51N forward projection."""
    a = 6378137.0
    f = 1 / 298.257223563
    k0 = 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    lon0 = math.radians(123.0)
    p = np.radians(lat)
    l = np.radians(lon)
    n = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
    t = np.tan(p) ** 2
    c = ep2 * np.cos(p) ** 2
    aa = np.cos(p) * (l - lon0)
    m = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * p
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * np.sin(2 * p)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * np.sin(4 * p)
             - (35 * e2 ** 3 / 3072) * np.sin(6 * p))
    x = k0 * n * (aa + (1 - t + c) * aa ** 3 / 6
                  + (5 - 18 * t + t ** 2 + 72 * c - 58 * ep2) * aa ** 5 / 120) + 500000
    y = k0 * (m + n * np.tan(p) * (aa ** 2 / 2
              + (5 - t + 9 * c + 4 * c ** 2) * aa ** 4 / 24
              + (61 - 58 * t + t ** 2 + 600 * c - 330 * ep2) * aa ** 6 / 720))
    return x, y


def sample_grid(field: np.ndarray, rr, cc):
    """Bilinear sample of a north-row-first grid at fractional row/col."""
    a = np.asarray(field, dtype=np.float64)
    rows, cols = a.shape
    r = np.clip(rr, 0.0, rows - 1.000001)
    c = np.clip(cc, 0.0, cols - 1.000001)
    r0 = np.floor(r).astype(int)
    c0 = np.floor(c).astype(int)
    tr = r - r0
    tc = c - c0
    return (a[r0, c0] * (1 - tc) * (1 - tr)
            + a[r0, c0 + 1] * tc * (1 - tr)
            + a[r0 + 1, c0] * (1 - tc) * tr
            + a[r0 + 1, c0 + 1] * tc * tr)


def _shift_or(mask: np.ndarray, shifts):
    """4-connected shift without wrap-around across borders."""
    h, w = mask.shape
    out = mask.copy()
    for dr, dc in shifts:
        src_r0 = max(0, -dr)
        src_r1 = min(h, h - dr)
        src_c0 = max(0, -dc)
        src_c1 = min(w, w - dc)
        dst_r0 = max(0, dr)
        dst_r1 = min(h, h + dr)
        dst_c0 = max(0, dc)
        dst_c1 = min(w, w + dc)
        out[dst_r0:dst_r1, dst_c0:dst_c1] |= mask[src_r0:src_r1, src_c0:src_c1]
    return out


def dilate(mask: np.ndarray, rounds: int = 1) -> np.ndarray:
    m = mask.copy()
    for _ in range(rounds):
        m = _shift_or(m, [(-1, 0), (1, 0), (0, -1), (0, 1)])
    return m


def erode(mask: np.ndarray, rounds: int = 1) -> np.ndarray:
    return ~dilate(~mask, rounds)


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill enclosed False regions using a border flood fill."""
    h, w = mask.shape
    outside = np.zeros_like(mask, dtype=bool)
    stack = [(r, c) for r in range(h) for c in (0, w - 1) if not mask[r, c]]
    stack += [(r, c) for c in range(w) for r in (0, h - 1) if not mask[r, c]]
    for r, c in stack:
        outside[r, c] = True
    while stack:
        r, c = stack.pop()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w and not mask[nr, nc] and not outside[nr, nc]:
                outside[nr, nc] = True
                stack.append((nr, nc))
    return ~outside | mask


def components(mask: np.ndarray):
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    for rr, cc in zip(*np.nonzero(mask)):
        if seen[rr, cc]:
            continue
        stack = [(int(rr), int(cc))]
        seen[rr, cc] = True
        pts = []
        while stack:
            r, c = stack.pop()
            pts.append((r, c))
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and mask[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    stack.append((nr, nc))
        out.append(pts)
    return sorted(out, key=len, reverse=True)


def largest_component(mask: np.ndarray) -> np.ndarray:
    comps = components(mask)
    if not comps:
        return np.zeros_like(mask, dtype=bool)
    out = np.zeros_like(mask, dtype=bool)
    rr, cc = zip(*comps[0])
    out[rr, cc] = True
    return out


def clean_water_mask(mask: np.ndarray, close_rounds: int = 1,
                     sigma: float = 0.8) -> tuple[np.ndarray, dict]:
    before = int(mask.sum())
    m = fill_holes(mask)
    m = dilate(m, close_rounds)
    m = erode(m, close_rounds)
    m = largest_component(m)
    smooth = gaussian_smooth(m.astype(np.float32), sigma)
    m = smooth > 0.5
    m = fill_holes(m)
    m = largest_component(m)
    return m, {"pixels_before": before, "pixels_after": int(m.sum()),
               "close_rounds": close_rounds, "smooth_sigma": sigma}


def mask_polygon(mask: np.ndarray, lon_axis: np.ndarray, lat_axis: np.ndarray,
                 simplify_deg: float = 0.00002):
    """Extract a valid Polygon or MultiPolygon from a boolean mask."""
    z = mask.astype(float)
    cont = contourpy.contour_generator(
        z=z, x=np.arange(z.shape[1]), y=np.arange(z.shape[0]),
        name="serial", fill_type=contourpy.FillType.OuterCode).filled(0.5, 1.5)
    if not cont[0]:
        raise RuntimeError("empty water mask contour")

    def to_lonlat(ring):
        xs = np.interp(ring[:, 0], np.arange(len(lon_axis)), lon_axis)
        ys = np.interp(ring[:, 1], np.arange(len(lat_axis)), lat_axis)
        return [(float(x), float(y)) for x, y in zip(xs, ys)]

    polys = []
    for verts, codes in zip(cont[0], cont[1]):
        rings = MplPath(verts, codes).to_polygons()
        if not rings:
            continue
        outer = Polygon(to_lonlat(rings[0]),
                        [to_lonlat(r) for r in rings[1:] if len(r) >= 3])
        outer = shapely.make_valid(outer)
        if outer.geom_type == "MultiPolygon":
            polys.extend(outer.geoms)
        elif outer.geom_type == "Polygon":
            polys.append(outer)
    if not polys:
        raise RuntimeError("contour produced no polygon")
    geom = shapely.unary_union(polys)
    return shapely.intersection(geom, box(*CORE)).simplify(
        simplify_deg, preserve_topology=True)


def extend_line(ls: LineString, factor: float = 1.6) -> LineString:
    coords = list(ls.coords)
    p0, p1 = np.array(coords[0]), np.array(coords[-1])
    mid = 0.5 * (p0 + p1)
    d = p1 - p0
    return LineString([tuple(mid - d * factor * 0.5), tuple(mid + d * factor * 0.5)])


def load_dam_cuts(gx: np.ndarray, gy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return boolean masks along the lower dam and downstream dam centerlines."""
    src = json.loads((DATA / "osm-structures-core.json").read_text())
    ways = {
        el["id"]: LineString([(p["lon"], p["lat"]) for p in el["geometry"]])
        for el in src["elements"]
        if el["id"] in (672451672, 672450878)
    }
    lower_cut = shapely.contains_xy(
        extend_line(ways[672451672], 1.5).buffer(DAM_CUT_BUFFER_DEG), gx, gy)
    ds_cut = shapely.contains_xy(
        extend_line(ways[672450878], 1.5).buffer(DAM_CUT_BUFFER_DEG), gx, gy)
    return lower_cut, ds_cut


def load_water(dem, dem_lon, dem_lat, bbox, width_mm, depth_mm):
    """Return per-vertex water_id (0..4), flat levels, named geometries and report.

    water_id:
      1 = upper reservoir (382.0 m)
      2 = lower reservoir, north of lower dam (59.0 m)
      3 = mid river reach, lower dam -> downstream dam (~39.4 m)
      4 = downstream river reach, south/east of downstream dam (~32.1 m)
    """
    gx, gy = np.meshgrid(dem_lon, dem_lat)
    meta = json.loads((DATA / "ndwi" / "ndwi.json").read_text())
    w, h = meta["width"], meta["height"]
    ndwi = np.fromfile(DATA / "ndwi" / "ndwi.f32", dtype="<f4").reshape(h, w)
    ux, uy = to_utm(gx, gy)
    resx, resy = meta["resolution"]
    ox, oy = meta["origin"]
    wx, wy = meta["window"][:2]
    cf = (ux - ox) / resx - wx
    rf = (uy - oy) / resy - wy
    c0 = np.floor(cf).astype(int)
    r0 = np.floor(rf).astype(int)
    tc = np.clip(cf - c0, 0, 1)
    tr = np.clip(rf - r0, 0, 1)
    valid = (c0 >= 0) & (c0 < w - 1) & (r0 >= 0) & (r0 < h - 1)
    nd = np.full(gx.shape, np.nan, dtype=np.float64)
    nd[valid] = (ndwi[r0[valid], c0[valid]] * (1 - tc[valid]) * (1 - tr[valid])
                 + ndwi[r0[valid], c0[valid] + 1] * tc[valid] * (1 - tr[valid])
                 + ndwi[r0[valid] + 1, c0[valid]] * (1 - tc[valid]) * tr[valid]
                 + ndwi[r0[valid] + 1, c0[valid] + 1] * tc[valid] * tr[valid])

    lower_dam_cut, ds_dam_cut = load_dam_cuts(gx, gy)
    dam_cut = lower_dam_cut | ds_dam_cut

    # 1 & 2: Upper and Lower reservoirs (exact v4 rules, cleanly cut at lower dam).
    upper_osm = shape(json.loads((DATA / "water-upper-osm.geojson").read_text())["features"][0]["geometry"])
    lower_poly_in = shape(json.loads((DATA / "water-lower-ndwi.geojson").read_text())["features"][0]["geometry"])
    upper_raw = (nd > NDWI_UPPER_THRESHOLD) & shapely.contains_xy(upper_osm, gx, gy)
    lower_raw = shapely.contains_xy(lower_poly_in, gx, gy) & ~lower_dam_cut
    upper, upper_clean = clean_water_mask(upper_raw, close_rounds=1, sigma=0.8)
    lower, lower_clean = clean_water_mask(lower_raw, close_rounds=1, sigma=0.8)
    lower &= ~lower_dam_cut

    # 3 & 4: Downstream Pushihe River (NDWI > 0.05 south of lower dam),
    # closed lightly to bridge shallow spillway/bridge pinches without crossing dams.
    ds_raw = (
        (nd > NDWI_RIVER_THRESHOLD)
        & ~upper & ~lower & ~dam_cut
        & (gy < 40.4058) & (gx < 124.680)
    )
    ds_closed = erode(dilate(ds_raw, 2), 2)
    ds_closed = fill_holes(ds_closed) & ~upper & ~lower & ~dam_cut

    mid_raw = np.zeros_like(ds_closed)
    bot_raw = np.zeros_like(ds_closed)
    for comp in components(ds_closed):
        if len(comp) < 50:
            break
        rs = [p[0] for p in comp]
        cs = [p[1] for p in comp]
        lon_c = float(np.mean([dem_lon[c] for c in cs]))
        lat_c = float(np.mean([dem_lat[r] for r in rs]))
        # East/south of downstream dam (way/672450878 at lon~124.651, lat~40.3886)
        if lon_c > 124.651 and lat_c < 40.391:
            for r, c in comp:
                bot_raw[r, c] = True
        else:
            for r, c in comp:
                mid_raw[r, c] = True

    # Smooth edges gently while respecting dam barriers and keeping channel continuous.
    mid = (gaussian_smooth(mid_raw.astype(np.float32), 0.7) > 0.45) & ~upper & ~lower & ~dam_cut
    bot = (gaussian_smooth(bot_raw.astype(np.float32), 0.7) > 0.45) & ~upper & ~lower & ~mid & ~dam_cut
    mid = fill_holes(mid) & ~upper & ~lower & ~dam_cut
    bot = fill_holes(bot) & ~upper & ~lower & ~mid & ~dam_cut

    # Guarantee 1-cell separation across dams so adjacent stepped reaches never
    # directly touch at a shared vertex (covered completely by the 24 m dam prism).
    mid &= ~dilate(lower, 1)
    bot &= ~dilate(mid, 1)

    water_id = np.zeros(gx.shape, dtype=np.uint8)
    water_id[upper] = 1
    water_id[lower] = 2
    water_id[mid] = 3
    water_id[bot] = 4

    upper_poly = mask_polygon(upper, dem_lon, dem_lat)
    lower_poly = mask_polygon(lower, dem_lon, dem_lat)
    mid_poly = mask_polygon(mid, dem_lon, dem_lat)
    bot_poly = mask_polygon(bot, dem_lon, dem_lat)

    levels = {}
    for bid, name, mask in ((1, "upper", upper), (2, "lower", lower),
                            (3, "mid_river", mid), (4, "bot_river", bot)):
        vals = dem[mask]
        if vals.size == 0:
            raise RuntimeError(f"{name} water mask is empty")
        levels[bid] = round(float(np.median(vals)), 2)

    def area_km2(g):
        return round(float(shapely.area(g)) * 111320 * 110574 * math.cos(math.radians(40.4075)) / 1e6, 3)

    water_report = {
        "upper": {
            "level_m": levels[1], "vertices": int(upper.sum()),
            "ndwi_threshold": NDWI_UPPER_THRESHOLD, "clean": upper_clean,
            "polygon_area_km2": area_km2(upper_poly),
        },
        "lower": {
            "level_m": levels[2], "vertices": int(lower.sum()),
            "clean": lower_clean, "polygon_area_km2": area_km2(lower_poly),
        },
        "mid_river": {
            "level_m": levels[3], "vertices": int(mid.sum()),
            "ndwi_threshold": NDWI_RIVER_THRESHOLD,
            "components": len(components(mid)),
            "polygon_area_km2": area_km2(mid_poly),
        },
        "bot_river": {
            "level_m": levels[4], "vertices": int(bot.sum()),
            "ndwi_threshold": NDWI_RIVER_THRESHOLD,
            "components": len(components(bot)),
            "polygon_area_km2": area_km2(bot_poly),
        },
    }
    water_named = [
        ("上水库", upper_poly),
        ("下水库及上游河道", lower_poly),
        ("中游河道（下水库坝—下游坝）", mid_poly),
        ("下游河道（下游坝以南）", bot_poly),
    ]
    return water_id, levels, water_named, water_report


def flatten_water(relief: np.ndarray, water_id: np.ndarray, levels: dict,
                  mm_per_m_vertical: float, min_elev_m: float,
                  buffer_rounds: int = WATER_EDGE_BUFFER) -> tuple[np.ndarray, np.ndarray]:
    """Flatten each water body plus its unique 1-cell shore apron to its flat level.

    Returns (relief_flat, flat_bid) where flat_bid[r, c] in 1..4 marks every
    vertex pinned to exactly levels[bid]. A dry cell touched by two different
    water bodies (e.g. under a dam centerline) is left unpinned so adjacent
    stepped water levels never corrupt each other.
    """
    out = np.asarray(relief, dtype=np.float64).copy()
    flat_bid = np.zeros(water_id.shape, dtype=np.uint8)

    # Pass 1: flatten shore apron cells that belong uniquely to one water body.
    touch_count = np.zeros(water_id.shape, dtype=np.uint8)
    touch_bid = np.zeros(water_id.shape, dtype=np.uint8)
    for bid in sorted(levels):
        apron = dilate(water_id == bid, buffer_rounds) & (water_id == 0)
        touch_count[apron] += 1
        touch_bid[apron] = bid

    for bid, level in sorted(levels.items()):
        unique_apron = (touch_count == 1) & (touch_bid == bid)
        z = (level - min_elev_m) * mm_per_m_vertical
        out[unique_apron] = z
        flat_bid[unique_apron] = bid

    # Pass 2: pin all interior water vertices last so interiors are exact.
    for bid, level in sorted(levels.items()):
        mask = water_id == bid
        z = (level - min_elev_m) * mm_per_m_vertical
        out[mask] = z
        flat_bid[mask] = bid

    return out.astype(np.float32), flat_bid


def top_triangle_colors(mesh: Mesh, rows: int, cols: int, smooth_dem: np.ndarray,
                        water_id: np.ndarray, flat_bid: np.ndarray,
                        shore_vertex: np.ndarray | None = None) -> np.ndarray:
    """Colour every triangle (top surface + side/base walls).

    * side & base walls -> dark grey (index 0) to match mountain body cleanly;
    * top triangle with wet centroid AND all 3 vertices pinned to the same
      water body -> blue (index 2), guaranteeing 100% horizontal water faces;
    * any top triangle touching shore apron -> dark grey (index 0);
    * remaining terrain -> dark grey (<450 m) or light grey (>=450 m).
    """
    ncell = (rows - 1) * (cols - 1)
    if len(mesh.faces) < 2 * ncell:
        raise RuntimeError("mesh has fewer top triangles than expected")
    cells = np.arange(ncell)
    rr = cells // (cols - 1)
    cc = cells % (cols - 1)
    # Default ALL faces (including side/base walls) to dark grey (no black).
    colors = np.full(len(mesh.faces), COLOR_IX["grey"], dtype=np.uint8)

    wet_grid = (water_id > 0).astype(np.float64)
    shore = (water_id > 0).ravel() if shore_vertex is None else np.asarray(shore_vertex, dtype=bool).ravel()
    top_faces = mesh.faces[:2 * ncell]
    touches_shore = shore[top_faces].any(axis=1)

    fb = flat_bid.ravel()
    f0 = fb[top_faces[:, 0]]
    f1 = fb[top_faces[:, 1]]
    f2 = fb[top_faces[:, 2]]
    same_flat_water = (f0 > 0) & (f0 == f1) & (f1 == f2)

    for faceslice, rf, cf in ((slice(0, ncell), 2 / 3, 1 / 3),
                              (slice(ncell, 2 * ncell), 1 / 3, 2 / 3)):
        sl = slice(faceslice.start, faceslice.stop)
        z = sample_grid(smooth_dem, rr + rf, cc + cf)
        idx = np.where(z < HIGH_MIN_M, COLOR_IX["grey"], COLOR_IX["lightgrey"]).astype(np.uint8)
        wet_face = (sample_grid(wet_grid, rr + rf, cc + cf) > 0.5) & same_flat_water[sl]
        idx[touches_shore[sl]] = COLOR_IX["grey"]
        idx[wet_face] = COLOR_IX["blue"]
        colors[faceslice] = idx
    return colors


def colored_mesh(mesh: Mesh, colors: np.ndarray):
    return {"vertices": np.asarray(mesh.vertices, dtype=np.float32),
            "faces": np.asarray(mesh.faces, dtype=np.int64),
            "colors": np.asarray(colors, dtype=np.uint8)}


def concat_colored(objs):
    vs, fs, cs = [], [], []
    base = 0
    for obj in objs:
        vs.append(obj["vertices"])
        fs.append(obj["faces"] + base)
        cs.append(obj["colors"])
        base += len(obj["vertices"])
    return {"vertices": np.vstack(vs).astype(np.float32),
            "faces": np.vstack(fs).astype(np.int64),
            "colors": np.concatenate(cs).astype(np.uint8)}


def fnum(x: float) -> str:
    s = f"{x:.6f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def object_xml(obj_id: int, name: str, obj: dict) -> str:
    lines = [f'    <object id="{obj_id}" type="model" name="{name}" pid="2">',
             "      <mesh>", "        <vertices>"]
    lines += [f'          <vertex x="{fnum(float(x))}" y="{fnum(float(y))}" z="{fnum(float(z))}"/>'
              for x, y, z in obj["vertices"]]
    lines += ["        </vertices>", "        <triangles>"]
    for (a, b, c), ci in zip(obj["faces"], obj["colors"]):
        ci = int(ci)
        lines.append(f'          <triangle v1="{int(a)}" v2="{int(b)}" v3="{int(c)}" '
                     f'p1="{ci}" p2="{ci}" p3="{ci}"/>')
    lines += ["        </triangles>", "      </mesh>", "    </object>"]
    return "\n".join(lines)


def model_xml(objects, title: str, transform: str) -> str:
    bases = "\n".join(f'      <base name="{name}" displaycolor="{hexv}FF"/>'
                      for name, hexv, _ in PALETTE)
    groups = "\n".join(f'      <m:color color="{hexv}FF"/>' for _, hexv, _ in PALETTE)
    objs = "\n".join(object_xml(3 + i, name, obj) for i, (name, obj) in enumerate(objects))
    items = "\n".join(f'    <item objectid="{3 + i}" transform="{transform}"/>'
                      for i in range(len(objects)))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <metadata name="Application">satprint</metadata>
  <metadata name="Title">{title}</metadata>
  <metadata name="CreationDate">2026-12-01</metadata>
  <resources>
    <basematerials id="1">
{bases}
    </basematerials>
    <m:colorgroup id="2">
{groups}
    </m:colorgroup>
{objs}
  </resources>
  <build>
{items}
  </build>
</model>
'''


CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
'''
RELS = '''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
'''


def zinfo(name: str) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    return zi


def write_3mf(path: Path, objects, title: str, transform: str):
    xml = model_xml(objects, title, transform)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zinfo("[Content_Types].xml"), CONTENT_TYPES)
        z.writestr(zinfo("_rels/.rels"), RELS)
        z.writestr(zinfo("3D/3dmodel.model"), xml)


def stat_obj(name, obj):
    v, f, c = obj["vertices"], obj["faces"], obj["colors"]
    return {"name": name, "vertices": int(len(v)), "triangles": int(len(f)),
            "colors": {PALETTE[i][2]: int((c == i).sum()) for i in range(len(PALETTE))},
            "bounds_min_mm": [round(float(x), 4) for x in v.min(axis=0)],
            "bounds_max_mm": [round(float(x), 4) for x in v.max(axis=0)]}


def render_preview(out_path: Path, terrain_obj, buildings_obj, dem,
                   smooth_dem, water_id, width_mm, depth_mm, base_mm, bbox,
                   band_stats, water_report):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import LightSource, to_rgba
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from satprint.buildings import model_projection
    from shapely.geometry import Point

    for font in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"):
        if Path(font).exists():
            font_manager.fontManager.addfont(font)
    plt.rcParams["font.family"] = ["Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    rows, cols = dem.shape
    xs = np.linspace(0, width_mm, cols)
    ys = np.linspace(depth_mm, 0, rows)
    X, Y = np.meshgrid(xs, ys)
    Z = terrain_obj["vertices"][: rows * cols, 2].reshape(rows, cols).astype(float)

    # Derive cell colours directly from the two top triangles of each cell.
    ncell = (rows - 1) * (cols - 1)
    c0 = terrain_obj["colors"][:ncell].reshape(rows - 1, cols - 1)
    c1 = terrain_obj["colors"][ncell:2 * ncell].reshape(rows - 1, cols - 1)
    # Prefer blue if either triangle is blue, else light grey, else dark grey.
    labels = np.where((c0 == 2) | (c1 == 2), 2,
                      np.where((c0 == 1) | (c1 == 1), 1, 0)).astype(int)
    palette = [to_rgba(h) for _, h, _ in PALETTE]
    facecolors = np.array(palette)[labels]

    fig = plt.figure(figsize=(16, 9), dpi=160)
    ax = fig.add_subplot(1, 2, 1, projection="3d")
    light = LightSource(azdeg=315, altdeg=45)
    ax.plot_surface(X, Y, Z, facecolors=facecolors, rstride=1, cstride=1,
                    shade=True, lightsource=light, linewidth=0, antialiased=False)
    if len(buildings_obj["faces"]):
        color = PALETTE[1][1]
        coll = Poly3DCollection(buildings_obj["vertices"][buildings_obj["faces"]],
                                facecolors=[color], edgecolors=[color], shade=True,
                                lightsource=light)
        ax.add_collection3d(coll)
    ax.set_xlim(0, width_mm)
    ax.set_ylim(0, depth_mm)
    ax.set_zlim(0, float(Z.max()) * 1.05)
    ax.set_box_aspect((width_mm, depth_mm, float(Z.max()) * 1.6))
    ax.view_init(elev=52, azim=-58)
    ax.set_axis_off()
    ax.set_title("连续地形单网格 · 补回下游河道 · 无黑块（三色）", fontsize=13)

    ax2 = fig.add_subplot(1, 2, 2)
    shade = light.hillshade(Z, vert_exag=1.0, dx=width_mm / (cols - 1),
                            dy=depth_mm / (rows - 1))
    rgb = np.ones((rows, cols, 3))
    base_rgb = np.array(palette)[labels][..., :3]
    cell_shade = 0.60 + 0.40 * shade[:-1, :-1, None]
    cell_rgb = base_rgb * cell_shade
    cell_rgb[labels == 2] = np.array(palette[2])[:3]
    rgb[:-1, :-1] = cell_rgb
    ax2.imshow(rgb, extent=(0, width_mm, 0, depth_mm), origin="upper")
    if len(buildings_obj["faces"]):
        color = PALETTE[1][1]
        ax2.add_collection(PolyCollection(buildings_obj["vertices"][:, :2][buildings_obj["faces"]],
                                          facecolors=color, edgecolors="none"))
    to_model = model_projection(bbox, width_mm, depth_mm)
    for label, lon, lat, dx, dy in (
        ("上水库 (382 m)", 124.69972, 40.4205, -24, -14),
        ("下水库坝", 124.6530, 40.4047, 14, -8),
        ("中游河段", 124.6515, 40.3990, 18, -2),
        ("下游坝", 124.6509, 40.3886, 14, 12),
        ("下游河段", 124.6620, 40.3860, 12, 10),
    ):
        pt = shapely.transform(Point(lon, lat), to_model)
        ax2.annotate(label, (pt.x, pt.y), xytext=(pt.x + dx, pt.y + dy), fontsize=8.5,
                     color="black", arrowprops={"arrowstyle": "->", "lw": 0.8},
                     bbox={"boxstyle": "round,pad=0.2", "fc": "white", "alpha": 0.85, "lw": 0})
    ax2.set_xlim(0, width_mm)
    ax2.set_ylim(0, depth_mm)
    ax2.set_aspect("equal")
    ax2.set_xlabel("x (mm，西→东)")
    ax2.set_ylabel("y (mm，南→北)")
    pct = " / ".join(f"{s['fraction_percent']:.1f}%" for s in band_stats)
    ax2.set_title(
        f"俯视 · {width_mm:.0f}×{depth_mm:.1f}×{float(Z.max()):.3f} mm\n"
        f"深灰/浅灰/蓝占比：{pct}\n"
        f"四级平水：上库 {water_report['upper']['level_m']:.1f} / "
        f"下库 {water_report['lower']['level_m']:.1f} / "
        f"中游 {water_report['mid_river']['level_m']:.1f} / "
        f"下游 {water_report['bot_river']['level_m']:.1f} m",
        fontsize=10.5,
    )
    handles = [
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[0][1],
                   label="槽位 1 · 深灰 #4E545A · <450 m 山体 + 护岸 + 底座（去黑块）"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[1][1],
                   label="槽位 2 · 浅灰 #C9CDD1 · ≥450 m 山体 + 三座坝体"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[2][1],
                   label="槽位 3 · 蓝 #2F76B5 · 四级水平水面（含下水库坝下游河道）"),
    ]
    ax2.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.11),
               fontsize=9, frameon=False)
    fig.suptitle("geo-relief-pushihe v5 — 补回下游河道（两级平水）· 去底部黑块", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_v4_vs_v5(v4_preview: Path, v5_preview: Path, out_path: Path):
    from PIL import Image
    im4 = Image.open(v4_preview).convert("RGB")
    im5 = Image.open(v5_preview).convert("RGB")
    h = max(im4.height, im5.height)
    def pad(im):
        if im.height == h:
            return im
        out = Image.new("RGB", (im.width, h), (255, 255, 255))
        out.paste(im, (0, (h - im.height) // 2))
        return out
    im4, im5 = pad(im4), pad(im5)
    gap = 24
    comb = Image.new("RGB", (im4.width + im5.width + gap, h), (255, 255, 255))
    comb.paste(im4, (0, 0))
    comb.paste(im5, (im4.width + gap, 0))
    comb.save(out_path)


def main():
    started = time.time()
    suffix = os.environ.get("PUSHIHE_SUFFIX", "-v5")
    dem_cols = int(os.environ.get("PUSHIHE_DEM_COLS", DEM_COLS))
    v1.DEM_COLS = dem_cols
    bbox = BBox(CORE[1], CORE[0], CORE[3], CORE[2])
    ground_w, ground_h = bbox.ground_size_m()
    dem, dem_info = v1.load_core_dem(bbox)
    hm = Heightmap(dem, ground_w, ground_h,
                   source="Copernicus DEM GLO-30 local crop", bbox=bbox)
    relief, info = prepare_relief(hm, PrintParams(
        width_mm=WIDTH_MM, base_mm=BASE_MM, exaggeration=EXAGGERATION))
    width_mm, depth_mm, base_mm = info["width_mm"], info["depth_mm"], info["base_mm"]
    rows, cols = dem.shape
    print(f"[dem] {dem.shape} relief={info['relief_mm']:.3f} mm depth={depth_mm:.3f} mm", flush=True)

    dem_lon = np.linspace(CORE[0], CORE[2], cols)
    dem_lat = np.linspace(CORE[3], CORE[1], rows)
    water_id, levels, water_named, water_report = load_water(
        dem, dem_lon, dem_lat, bbox, width_mm, depth_mm)
    print(f"[water] levels={levels} report={water_report}", flush=True)

    relief_flat, flat_bid = flatten_water(
        relief, water_id, levels,
        info["mm_per_m_vertical"], info["min_elev_m"],
        buffer_rounds=WATER_EDGE_BUFFER,
    )
    water_buffer = dilate(water_id > 0, WATER_EDGE_BUFFER)
    smooth_dem = gaussian_smooth(dem, 1.5)

    terrain_mesh = heightmap_to_mesh(relief_flat, width_mm, depth_mm, base_mm)
    terrain_colors = top_triangle_colors(
        terrain_mesh, rows, cols, smooth_dem,
        water_id, flat_bid, water_buffer,
    )
    terrain_obj = colored_mesh(terrain_mesh, terrain_colors)

    # Dams only: true OSM plan size; authoritative/stepped flat crests.
    raw_fc = json.loads((DATA / "buildings.geojson").read_text())
    dam_features = [f for f in raw_fc["features"]
                    if str(f["properties"].get("source_id", "")) in DAM_IDS]
    building_fc = {"type": "FeatureCollection", "features": dam_features}
    for feature in building_fc["features"]:
        sid = str(feature["properties"].get("source_id", ""))
        feature["properties"]["print_footprint_scale"] = 1.0
        feature["properties"]["print_footprint_scale_note"] = (
            "true OSM dam length retained; no 3x print enlargement")
        if sid == "way/672451672":
            feature["properties"]["print_crest_m"] = 70.1
            feature["properties"]["print_crest_note"] = (
                "published lower reservoir dam crest elevation 70.1 m")
        elif sid == "way/672450878":
            # Downstream weir sits between mid_river (~39.4 m) and bot_river (~32.1 m);
            # place crest +12 m above upstream mid_river level (consistent with other dams).
            feature["properties"]["print_crest_m"] = round(levels[3] + 12.0, 2)
            feature["properties"]["print_crest_note"] = (
                f"downstream weir crest = mid_river {levels[3]:.2f} m + 12 m")

    # Pass only upper & lower reservoirs to structures_fine for upper dam fallback,
    # since lower dam and downstream dam have explicit print_crest_m overrides.
    buildings_mesh, _, structure_reports = structures_fine.build_structures(
        building_fc, bbox, relief_flat, width_mm, depth_mm, base_mm,
        info["mm_per_m_plan"], mm_per_m_vertical=info["mm_per_m_vertical"],
        min_elev_m=info["min_elev_m"], core=CORE, water_named=water_named[:2],
        building_scale=8.0, building_footprint_scale=1.0,
        building_min_height_mm=0.8)
    if buildings_mesh.count != len(DAM_IDS):
        raise RuntimeError(f"expected {len(DAM_IDS)} dams, got {buildings_mesh.count}")
    buildings_obj = colored_mesh(buildings_mesh.as_mesh(),
                                 np.full(buildings_mesh.as_mesh().triangle_count,
                                         COLOR_IX["lightgrey"], dtype=np.uint8))
    print(f"[structures] {buildings_mesh.count} dams; roads removed", flush=True)

    all_obj = concat_colored([terrain_obj, buildings_obj])
    transform = (f"1 0 0 0 1 0 0 0 1 "
                 f"{(256.0 - width_mm) / 2:.4f} {(256.0 - depth_mm) / 2:.4f} 0")

    OUT.mkdir(exist_ok=True)
    single_path = OUT / f"geo-relief-pushihe{suffix}.3mf"
    parts_path = OUT / f"geo-relief-pushihe{suffix}-parts.3mf"
    write_3mf(single_path, [("Pushihe_Terrain_v5", all_obj)],
              f"geo-relief-pushihe{suffix}", transform)
    write_3mf(parts_path, [("Terrain", terrain_obj), ("Dams", buildings_obj)],
              f"geo-relief-pushihe{suffix}-parts", transform)

    parts_report = [stat_obj("Terrain", terrain_obj),
                    stat_obj("Dams", buildings_obj)]
    cell_count = (rows - 1) * (cols - 1)
    band_stats = []
    top_colors = terrain_colors[:2 * cell_count]
    for i, (_, hexv, label) in enumerate(PALETTE):
        cnt = int((top_colors == i).sum())
        band_stats.append({"color_index": i, "color": hexv, "label": label,
                           "top_triangles": cnt,
                           "fraction_percent": round(100 * cnt / (2 * cell_count), 4)})

    # Water flatness checks by triangle colour.
    water_tri = terrain_colors[:2 * cell_count] == COLOR_IX["blue"]
    top_faces_water = terrain_mesh.faces[:2 * cell_count][water_tri]
    tri_z = terrain_mesh.vertices[top_faces_water, 2].astype(float)
    uniq_z = sorted(set(round(float(x), 4) for x in np.unique(np.round(tri_z, 4))))
    expected_z = {
        name: round(base_mm + (levels[bid] - info["min_elev_m"]) * info["mm_per_m_vertical"], 4)
        for bid, name in ((1, "upper"), (2, "lower"), (3, "mid_river"), (4, "bot_river"))
    }
    flat_stats = {
        "water_triangle_count": int(water_tri.sum()),
        "max_triangle_z_span_mm": round(float(np.ptp(tri_z, axis=1).max()), 6) if tri_z.size else None,
        "unique_z_levels_mm": uniq_z,
        "expected_z_levels_mm": expected_z,
    }

    report = {
        "model": f"geo-relief-pushihe{suffix}",
        "version": "v5",
        "bbox_wsen": list(CORE),
        "bbox_area_km2": round(ground_w * ground_h / 1e6, 3),
        "dem": dem_info,
        "print": {k: info[k] for k in ("width_mm", "depth_mm", "base_mm", "relief_mm",
                                       "height_mm", "min_elev_m", "max_elev_m",
                                       "plan_scale", "exaggeration", "rows", "cols")},
        "thresholds_m": {"high_min": HIGH_MIN_M, "black_removed": True},
        "palette": [{"slot": i + 1, "name": n, "color": h, "role": r}
                    for i, (n, h, r) in enumerate(PALETTE)],
        "band_stats": band_stats,
        "water": water_report,
        "water_flatness": flat_stats,
        "structures": structure_reports,
        "roads": "removed by request",
        "road_lines": 0, "road_solids": 0,
        "water_edge": {"buffer_cells": WATER_EDGE_BUFFER, "dam_cut_buffer_deg": DAM_CUT_BUFFER_DEG},
        "objects_single": stat_obj("Pushihe_Terrain_v5", all_obj),
        "objects_parts": parts_report,
        "3mf_single": {"path": str(single_path.relative_to(ROOT)),
                       "bytes": single_path.stat().st_size, "sha256": sha256(single_path)},
        "3mf_parts": {"path": str(parts_path.relative_to(ROOT)),
                      "bytes": parts_path.stat().st_size, "sha256": sha256(parts_path)},
        "protected_before": protected_hashes(),
    }

    preview_path = OUT / f"geo-relief-pushihe{suffix}-preview.png"
    render_preview(preview_path, terrain_obj, buildings_obj, dem,
                   smooth_dem, water_id, width_mm, depth_mm, base_mm, bbox,
                   band_stats, water_report)
    report["preview"] = str(preview_path.relative_to(ROOT))
    report["preview_bytes"] = preview_path.stat().st_size

    v4_preview = OUT / "geo-relief-pushihe-4color-v4-preview.png"
    if v4_preview.exists():
        cmp_path = OUT / "geo-relief-pushihe-v4-vs-v5.png"
        render_v4_vs_v5(v4_preview, preview_path, cmp_path)
        report["comparison_v4_vs_v5"] = str(cmp_path.relative_to(ROOT))

    protected_after = protected_hashes()
    report["protected_after"] = protected_after
    report["protected_unchanged"] = report["protected_before"] == protected_after
    if not report["protected_unchanged"]:
        raise RuntimeError("a protected v1/v4 output changed")
    report["elapsed_s"] = round(time.time() - started, 1)
    rp = ROOT / "print" / f"build-report{suffix}.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({
        "single": report["3mf_single"],
        "parts": report["3mf_parts"],
        "bands": band_stats,
        "water": water_report,
        "flat": flat_stats,
        "structures": structure_reports,
        "elapsed_s": report["elapsed_s"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
