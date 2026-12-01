#!/usr/bin/env python3
"""Build clean v4 four-colour Pushihe model.

Changes over v3:
  * the black band is tightened from <100 m to <60 m, so the broad low
    valley floor around the lower reservoir becomes dark grey, not black;
  * within a 2 km apron of the lower reservoir every sub-100 m valley-floor
    face is forced to dark grey (no black at all near the water);
  * water triangles are assigned by face centroid inside the cleaned water
    mask, eliminating isolated black/dark triangles inside the lake;
  * three mountain bands remain black / dark grey / light grey;
  * all roads and non-dam structures (tunnel outlet, switch station) removed;
  * a one-cell shore apron is flattened to water level and painted dark grey,
    so the water edge is no longer surrounded by a black ring;
  * lower-reservoir dam keeps its true 332 m OSM length (no 3x enlargement)
    and its published 70.1 m crest;
  * upper reservoir is OSM polygon AND Sentinel-2 NDWI>0.1, largest wet
    component, so the ring road is not painted as water;
  * both reservoirs are flattened to one water level per body;
  * one continuous terrain mesh carries per-triangle colours.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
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
from shapely.geometry import Polygon, box, shape

from satprint.mesh import Mesh, check_watertight, heightmap_to_mesh
from satprint.terrain import BBox, Heightmap, PrintParams, gaussian_smooth, prepare_relief

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
OUT = ROOT / "out"
CORE = (124.643, 40.383, 124.712, 40.432)
WIDTH_MM = 150.0
BASE_MM = 7.0
EXAGGERATION = 1.4
DEM_COLS = 400
LOW_MAX_M = 60.0
HIGH_MIN_M = 450.0
NDWI_THRESHOLD = 0.1
WATER_EDGE_BUFFER = 1  # cells flattened / painted dark grey around each water body
LOWER_BASIN_BUFFER_DEG = 0.019  # >=2 km apron; no black on the lower basin floor

# Slot order is also Bambu filament order 1..4.
PALETTE = [
    ("Terrain_Low", "#1A1A1A", "black <60 m deep channel, away from reservoirs"),
    ("Terrain_Mid", "#4E545A", "dark grey 60-450 m + shore + lower basin floor"),
    ("Terrain_High", "#C9CDD1", "light grey >=450 m"),
    ("Water", "#2F76B5", "blue"),
]
COLOR_IX = {"black": 0, "grey": 1, "lightgrey": 2, "blue": 3}
DAM_IDS = {"way/672450878": "下游坝体", "way/672451672": "下水库坝体",
           "way/956430432": "上水库坝体"}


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
    out = mask.copy()
    for dr, dc in shifts:
        out |= np.roll(mask, (dr, dc), axis=(0, 1))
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


def clean_water_mask(mask: np.ndarray, close_rounds: int = 2,
                     sigma: float = 0.9) -> tuple[np.ndarray, dict]:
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
                 simplify_deg: float = 0.00002) -> Polygon:
    z = mask.astype(float)
    cont = contourpy.contour_generator(
        z=z, x=np.arange(z.shape[1]), y=np.arange(z.shape[0]),
        name="serial", fill_type=contourpy.FillType.OuterCode).filled(0.5, 1.5)
    if not cont[0]:
        raise RuntimeError("empty water mask contour")
    rings = MplPath(cont[0][0], cont[1][0]).to_polygons()
    if not rings:
        raise RuntimeError("contour produced no polygon")

    def to_lonlat(ring):
        xs = np.interp(ring[:, 0], np.arange(len(lon_axis)), lon_axis)
        ys = np.interp(ring[:, 1], np.arange(len(lat_axis)), lat_axis)
        return [(float(x), float(y)) for x, y in zip(xs, ys)]

    outer = Polygon(to_lonlat(rings[0]),
                    [to_lonlat(r) for r in rings[1:] if len(r) >= 3])
    outer = shapely.make_valid(outer)
    polys = list(outer.geoms) if outer.geom_type == "MultiPolygon" else [outer]
    poly = max(polys, key=lambda p: p.area)
    return shapely.intersection(poly, box(*CORE)).simplify(simplify_deg, preserve_topology=True)


def load_water(dem, dem_lon, dem_lat, bbox, width_mm, depth_mm):
    """Return per-vertex water_id (0/1/2), polygons and flat levels."""
    rows, cols = dem.shape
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

    upper_osm = shape(json.loads((DATA / "water-upper-osm.geojson").read_text())["features"][0]["geometry"])
    lower_poly = shape(json.loads((DATA / "water-lower-ndwi.geojson").read_text())["features"][0]["geometry"])
    upper_raw = (nd > NDWI_THRESHOLD) & shapely.contains_xy(upper_osm, gx, gy)
    lower_raw = shapely.contains_xy(lower_poly, gx, gy)
    upper, upper_clean = clean_water_mask(upper_raw, close_rounds=1, sigma=0.8)
    lower, lower_clean = clean_water_mask(lower_raw, close_rounds=1, sigma=0.8)
    water_id = np.zeros(gx.shape, dtype=np.uint8)
    water_id[upper] = 1
    water_id[lower] = 2
    # If the two ever touch, upper keeps the overlap (they are far apart).
    upper_poly = mask_polygon(upper, dem_lon, dem_lat)
    lower_poly_v2 = mask_polygon(lower, dem_lon, dem_lat)

    levels = {}
    for bid, name, mask in ((1, "upper", upper), (2, "lower", lower)):
        vals = dem[mask]
        if vals.size == 0:
            raise RuntimeError(f"{name} reservoir mask is empty")
        levels[bid] = float(np.median(vals))
    water_report = {
        "upper": {"level_m": levels[1], "vertices": int(upper.sum()),
                  "ndwi_threshold": NDWI_THRESHOLD,
                  "clean": upper_clean,
                  "polygon_area_km2": round(shapely.area(upper_poly) * 111320 * 110574 / 1e6, 3)},
        "lower": {"level_m": levels[2], "vertices": int(lower.sum()),
                  "clean": lower_clean,
                  "polygon_area_km2": round(shapely.area(lower_poly_v2) * 111320 * 110574 / 1e6, 3)},
    }
    return water_id, levels, [("上水库", upper_poly), ("下水库及上游河道", lower_poly_v2)], water_report


def flatten_water(relief: np.ndarray, water_id: np.ndarray, levels: dict,
                  mm_per_m_vertical: float, min_elev_m: float,
                  buffer_rounds: int = WATER_EDGE_BUFFER) -> np.ndarray:
    """Flatten each water body, plus a small shore apron, to its water level.

    The apron turns the old one-cell vertical black cliff into a flat dark-grey
    shoreline shelf, which is what removes the black ring around the water.
    """
    out = np.asarray(relief, dtype=np.float64).copy()
    for bid, level in levels.items():
        mask = dilate(water_id == bid, buffer_rounds)
        z = (level - min_elev_m) * mm_per_m_vertical
        out[mask] = z
    return out.astype(np.float32)


def top_triangle_colors(mesh: Mesh, rows: int, cols: int, smooth_dem: np.ndarray,
                        water_vertex: np.ndarray,
                        shore_vertex: np.ndarray | None = None,
                        low_suppress: np.ndarray | None = None) -> np.ndarray:
    """Colour every top triangle.

    * face centroid inside a real water body -> blue, flat water;
    * any corner touching the water/shore apron -> dark grey, so no black
      triangle can touch the water edge;
    * faces in the lower-basin suppression mask -> dark grey;
    * everything else -> black / dark grey / light grey by elevation.
    """
    ncell = (rows - 1) * (cols - 1)
    if len(mesh.faces) < 2 * ncell:
        raise RuntimeError("mesh has fewer top triangles than expected")
    cells = np.arange(ncell)
    rr = cells // (cols - 1)
    cc = cells % (cols - 1)
    colors = np.zeros(len(mesh.faces), dtype=np.uint8)
    wet_grid = np.asarray(water_vertex, dtype=np.float64)
    wet_vertex = wet_grid.astype(bool).ravel()
    shore = wet_vertex if shore_vertex is None else np.asarray(shore_vertex, dtype=bool).ravel()
    top_faces = mesh.faces[:2 * ncell]
    touches_shore = shore[top_faces].any(axis=1)
    for faceslice, rf, cf, offset in ((slice(0, ncell), 2 / 3, 1 / 3, 0),
                                      (slice(ncell, 2 * ncell), 1 / 3, 2 / 3, 0)):
        sl = slice(faceslice.start, faceslice.stop)
        z = sample_grid(smooth_dem, rr + rf, cc + cf)
        idx = np.where(z < LOW_MAX_M, 0, np.where(z < HIGH_MIN_M, 1, 2)).astype(np.uint8)
        wet_face = sample_grid(wet_grid, rr + rf, cc + cf) > 0.5
        if low_suppress is not None:
            suppress_face = sample_grid(np.asarray(low_suppress, dtype=float), rr + rf, cc + cf) > 0.5
            idx[suppress_face] = 1
        idx[touches_shore[sl]] = 1
        idx[wet_face] = 3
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
                   band_stats, water_report, low_suppress=None):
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
    # Terrain z has already been flattened in terrain_obj vertices; rebuild a
    # grid from the first rows*cols vertices (top grid of heightmap_to_mesh).
    Z = terrain_obj["vertices"][: rows * cols, 2].reshape(rows, cols).astype(float)
    rr = (np.arange(rows - 1) + 0.5)[:, None] * np.ones((1, cols - 1))
    cc = np.ones((rows - 1, 1)) * (np.arange(cols - 1) + 0.5)[None, :]
    zc = sample_grid(smooth_dem, rr, cc)
    wc = sample_grid(water_id.astype(float), rr, cc) > 0.5
    shore = sample_grid(dilate(water_id > 0, WATER_EDGE_BUFFER).astype(float), rr, cc) > 0.5
    labels = np.where(zc < LOW_MAX_M, 0, np.where(zc < HIGH_MIN_M, 1, 2)).astype(int)
    if low_suppress is not None:
        labels[sample_grid(np.asarray(low_suppress, dtype=float), rr, cc) > 0.5] = 1
    labels[shore & ~wc] = 1
    labels[wc] = 3
    palette = [to_rgba(h) for _, h, _ in PALETTE]
    facecolors = np.array(palette)[labels]

    fig = plt.figure(figsize=(16, 9), dpi=160)
    ax = fig.add_subplot(1, 2, 1, projection="3d")
    light = LightSource(azdeg=315, altdeg=45)
    ax.plot_surface(X, Y, Z, facecolors=facecolors, rstride=1, cstride=1,
                    shade=True, lightsource=light, linewidth=0, antialiased=False)
    if len(buildings_obj["faces"]):
        color = PALETTE[2][1]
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
    ax.set_title("连续地形单网格 · 黑/深灰/浅灰三档 · 无道路", fontsize=13)

    ax2 = fig.add_subplot(1, 2, 2)
    shade = light.hillshade(Z, vert_exag=1.0, dx=width_mm / (cols - 1),
                            dy=depth_mm / (rows - 1))
    rgb = np.ones((rows, cols, 3))
    base_rgb = np.array(palette)[labels][..., :3]
    cell_shade = 0.60 + 0.40 * shade[:-1, :-1, None]
    cell_rgb = base_rgb * cell_shade
    cell_rgb[labels == 3] = np.array(palette[3])[:3]
    rgb[:-1, :-1] = cell_rgb
    ax2.imshow(rgb, extent=(0, width_mm, 0, depth_mm), origin="upper")
    if len(buildings_obj["faces"]):
        color = PALETTE[2][1]
        ax2.add_collection(PolyCollection(buildings_obj["vertices"][:, :2][buildings_obj["faces"]],
                                         facecolors=color, edgecolors="none"))
    to_model = model_projection(bbox, width_mm, depth_mm)
    for label, lon, lat in (("上水库", 124.69972, 40.4205),
                            ("下水库坝（真实长度）", 124.6530, 40.4047)):
        pt = shapely.transform(Point(lon, lat), to_model)
        ax2.annotate(label, (pt.x, pt.y), xytext=(pt.x + 12, pt.y - 12), fontsize=9,
                     color="black", arrowprops={"arrowstyle": "->", "lw": 0.8},
                     bbox={"boxstyle": "round,pad=0.2", "fc": "white", "alpha": 0.82, "lw": 0})
    ax2.set_xlim(0, width_mm)
    ax2.set_ylim(0, depth_mm)
    ax2.set_aspect("equal")
    ax2.set_xlabel("x (mm，西→东)")
    ax2.set_ylabel("y (mm，南→北)")
    pct = " / ".join(f"{s['fraction_percent']:.1f}%" for s in band_stats)
    ax2.set_title(f"俯视 · {width_mm:.0f}×{depth_mm:.1f}×{float(Z.max()):.3f} mm\n"
                  f"低/中/高原始 DEM 占比：{pct}；上库水位 {water_report['upper']['level_m']:.1f} m，"
                  f"下库 {water_report['lower']['level_m']:.1f} m", fontsize=11)
    handles = [
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[0][1],
                   label="槽位 1 · 黑 #1A1A1A · <60 m 深河道"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[1][1],
                   label="槽位 2 · 深灰 #4E545A · 60–450 m + 水岸 + 下库谷底"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[2][1],
                   label="槽位 3 · 浅灰 #C9CDD1 · ≥450 m + 坝体"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[3][1],
                   label="槽位 4 · 蓝 #2F76B5 · 水平水面"),
    ]
    ax2.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.11),
               fontsize=9, frameon=False)
    fig.suptitle("geo-relief-pushihe-4color — 三档灰阶 / 无道路 / 四色", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    started = time.time()
    suffix = os.environ.get("PUSHIHE_SUFFIX", "-v4")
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
    print(f"[water] upper={water_report['upper']} lower={water_report['lower']}", flush=True)

    relief_flat = flatten_water(relief, water_id, levels,
                                info["mm_per_m_vertical"], info["min_elev_m"],
                                buffer_rounds=WATER_EDGE_BUFFER)
    water_buffer = dilate(water_id > 0, WATER_EDGE_BUFFER)
    smooth_dem = gaussian_smooth(dem, 1.5)
    gx, gy = np.meshgrid(dem_lon, dem_lat)
    near_lower = shapely.contains_xy(
        water_named[1][1].buffer(LOWER_BASIN_BUFFER_DEG), gx, gy
    ) & (smooth_dem < 100.0)

    terrain_mesh = heightmap_to_mesh(relief_flat, width_mm, depth_mm, base_mm)
    terrain_colors = top_triangle_colors(terrain_mesh, rows, cols, smooth_dem,
                                         water_id > 0, water_buffer, near_lower)
    terrain_obj = colored_mesh(terrain_mesh, terrain_colors)

    # Dams only: true OSM plan size; published lower-dam crest. All roads,
    # tunnel outlet and switch-station buildings are intentionally removed.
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

    buildings_mesh, structure_footprints, structure_reports = structures_fine.build_structures(
        building_fc, bbox, relief_flat, width_mm, depth_mm, base_mm,
        info["mm_per_m_plan"], mm_per_m_vertical=info["mm_per_m_vertical"],
        min_elev_m=info["min_elev_m"], core=CORE, water_named=water_named,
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
    single_path = OUT / f"geo-relief-pushihe-4color{suffix}.3mf"
    parts_path = OUT / f"geo-relief-pushihe-4color{suffix}-parts.3mf"
    write_3mf(single_path, [("Pushihe_Terrain_4Color", all_obj)],
              f"geo-relief-pushihe-4color{suffix}", transform)
    write_3mf(parts_path, [("Terrain", terrain_obj), ("Dams", buildings_obj)],
              f"geo-relief-pushihe-4color{suffix}-parts", transform)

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
    top_z = terrain_mesh.vertices[: rows * cols, 2].reshape(rows, cols)
    rr = np.arange(rows - 1)
    cc = np.arange(cols - 1)
    water_vertices = np.unique(terrain_mesh.faces[:2 * cell_count][water_tri].ravel())
    wz = terrain_mesh.vertices[water_vertices, 2].astype(float)
    flat_stats = {"water_triangle_count": int(water_tri.sum()),
                  "water_vertex_z_min_mm": round(float(wz.min()), 4) if wz.size else None,
                  "water_vertex_z_max_mm": round(float(wz.max()), 4) if wz.size else None,
                  "expected_upper_z_mm": round(base_mm + (levels[1] - info["min_elev_m"]) * info["mm_per_m_vertical"], 4),
                  "expected_lower_z_mm": round(base_mm + (levels[2] - info["min_elev_m"]) * info["mm_per_m_vertical"], 4)}

    report = {
        "model": f"geo-relief-pushihe-4color{suffix}",
        "version": "v4",
        "bbox_wsen": list(CORE),
        "bbox_area_km2": round(ground_w * ground_h / 1e6, 3),
        "dem": dem_info,
        "print": {k: info[k] for k in ("width_mm", "depth_mm", "base_mm", "relief_mm",
                                       "height_mm", "min_elev_m", "max_elev_m",
                                       "plan_scale", "exaggeration", "rows", "cols")},
        "thresholds_m": {"low_max": LOW_MAX_M, "high_min": HIGH_MIN_M,
                          "lower_basin_buffer_deg": LOWER_BASIN_BUFFER_DEG},
        "palette": [{"slot": i + 1, "name": n, "color": h, "role": r}
                    for i, (n, h, r) in enumerate(PALETTE)],
        "band_stats": band_stats,
        "water": water_report,
        "water_flatness": flat_stats,
        "structures": structure_reports,
        "roads": "removed by request",
        "road_lines": 0, "road_solids": 0,
        "water_edge": {"buffer_cells": WATER_EDGE_BUFFER},
        "objects_single": stat_obj("Pushihe_Terrain_4Color", all_obj),
        "objects_parts": parts_report,
        "3mf_single": {"path": str(single_path.relative_to(ROOT)),
                       "bytes": single_path.stat().st_size, "sha256": sha256(single_path)},
        "3mf_parts": {"path": str(parts_path.relative_to(ROOT)),
                      "bytes": parts_path.stat().st_size, "sha256": sha256(parts_path)},
        "protected_before": protected_hashes(),
    }
    preview_path = OUT / f"geo-relief-pushihe-4color{suffix}-preview.png"
    render_preview(preview_path, terrain_obj, buildings_obj, dem,
                   smooth_dem, water_id, width_mm, depth_mm, base_mm, bbox,
                   band_stats, water_report, near_lower)
    report["preview"] = str(preview_path.relative_to(ROOT))
    report["preview_bytes"] = preview_path.stat().st_size
    protected_after = protected_hashes()
    report["protected_after"] = protected_after
    report["protected_unchanged"] = report["protected_before"] == protected_after
    if not report["protected_unchanged"]:
        raise RuntimeError("a protected v1/original output changed")
    report["elapsed_s"] = round(time.time() - started, 1)
    rp = ROOT / "print" / f"build-report{suffix}.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"single": report["3mf_single"], "parts": report["3mf_parts"],
                      "bands": band_stats, "water": water_report,
                      "flat": flat_stats, "structures": structure_reports,
                      "elapsed_s": report["elapsed_s"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
