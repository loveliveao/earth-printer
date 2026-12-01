#!/usr/bin/env python3
"""Build ultra-smooth v6 three-colour Pushihe model via exact marching-triangles contour cutting.

Changes over v5:
  * grid density increased 400x373 -> 480x448 (0.313 mm/cell, finer than a 0.4 mm nozzle)
    to capture full 10 m Sentinel-2 shoreline detail and crisper mountain ridges;
  * exact marching-triangles contour splitting along BOTH colour transitions:
      1) all 4 water shorelines (upper reservoir, lower reservoir, mid river, downstream river)
         cut along smooth continuous scalar iso-contours (zero stair-stepping, 100% flat water);
      2) the 450 m dark-grey / light-grey mountain contour cut along a smooth de-jittered
         elevation iso-contour (sigma=2.5, tiny <15 px specks removed) while keeping the 3D
         mountain relief completely crisp and unchanged;
  * conformal subdivision of boundary side-wall triangles guarantees an exact closed
    2-manifold (bad_edges == 0) with zero T-junctions;
  * keeps all v5 features: 4 stepped flat water levels (Scheme B), full downstream Pushihe
    River in blue, 3 true-scale flat-crest dams, no roads, no bottom black patch, clean
    3-colour Bambu AMS structure (dark grey / light grey / blue);
  * renders true triangle-level WYSIWYG previews + a 4x zoomed v5-vs-v6 anti-aliasing comparison.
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

from satprint.mesh import heightmap_to_mesh
from satprint.terrain import BBox, Heightmap, PrintParams, gaussian_smooth, prepare_relief

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "print" / "data"
OUT = ROOT / "out"
CORE = (124.643, 40.383, 124.712, 40.432)
WIDTH_MM = 150.0
BASE_MM = 7.0
EXAGGERATION = 1.4
DEM_COLS = 480  # 480x448 = 0.313 mm/cell
HIGH_MIN_M = 450.0
ELEV_COLOR_SIGMA = 2.5
HIGH_MIN_ISLAND_PX = 15
NDWI_UPPER_THRESHOLD = 0.1
NDWI_RIVER_THRESHOLD = 0.05
RESERVOIR_SMOOTH_SIGMA = 1.6
RIVER_SMOOTH_SIGMA = 1.3
DAM_CUT_BUFFER_DEG = 0.00012
SPLIT_T_CLAMP = 0.06  # prevents sliver triangles (<18 um shift on 0.31 mm edge)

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
v5 = load_module("build_v5_ref", Path(__file__).with_name("build-v5.py"))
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
    for extra in ("out/geo-relief-pushihe-4color-v4.3mf",
                  "out/geo-relief-pushihe-4color-v4-parts.3mf",
                  "out/geo-relief-pushihe-v5.3mf",
                  "out/geo-relief-pushihe-v5-parts.3mf"):
        ep = ROOT / extra
        if ep.exists():
            paths.append(ep)
    return {str(p.relative_to(ROOT)):
            {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in paths}


def build_water_fields(dem: np.ndarray, dem_lon: np.ndarray, dem_lat: np.ndarray):
    """Build clean binary masks, smooth signed shoreline fields phi_b, and flat levels."""
    gx, gy = np.meshgrid(dem_lon, dem_lat)
    meta = json.loads((DATA / "ndwi" / "ndwi.json").read_text())
    w, h = meta["width"], meta["height"]
    ndwi = np.fromfile(DATA / "ndwi" / "ndwi.f32", dtype="<f4").reshape(h, w)
    ux, uy = v5.to_utm(gx, gy)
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

    lower_dam_cut, ds_dam_cut = v5.load_dam_cuts(gx, gy)
    dam_cut = lower_dam_cut | ds_dam_cut

    # 1 & 2: Upper and lower reservoirs.
    upper_osm = shape(json.loads((DATA / "water-upper-osm.geojson").read_text())["features"][0]["geometry"])
    lower_poly_in = shape(json.loads((DATA / "water-lower-ndwi.geojson").read_text())["features"][0]["geometry"])
    upper_raw = (nd > NDWI_UPPER_THRESHOLD) & shapely.contains_xy(upper_osm, gx, gy)
    lower_raw = shapely.contains_xy(lower_poly_in, gx, gy) & ~lower_dam_cut
    upper_clean_m, upper_clean = v5.clean_water_mask(upper_raw, close_rounds=1, sigma=1.0)
    lower_clean_m, lower_clean = v5.clean_water_mask(lower_raw, close_rounds=1, sigma=1.0)
    lower_clean_m &= ~lower_dam_cut

    # 3 & 4: Downstream Pushihe River (mid_river + bot_river).
    ds_raw = (
        (nd > NDWI_RIVER_THRESHOLD)
        & ~upper_clean_m & ~lower_clean_m & ~dam_cut
        & (gy < 40.4058) & (gx < 124.680)
    )
    ds_closed = v5.erode(v5.dilate(ds_raw, 2), 2)
    ds_closed = v5.fill_holes(ds_closed) & ~upper_clean_m & ~lower_clean_m & ~dam_cut

    mid_raw = np.zeros_like(ds_closed)
    bot_raw = np.zeros_like(ds_closed)
    for comp in v5.components(ds_closed):
        if len(comp) < 70:
            break
        rs = [p[0] for p in comp]
        cs = [p[1] for p in comp]
        lon_c = float(np.mean([dem_lon[c] for c in cs]))
        lat_c = float(np.mean([dem_lat[r] for r in rs]))
        if lon_c > 124.651 and lat_c < 40.391:
            for r, c in comp:
                bot_raw[r, c] = True
        else:
            for r, c in comp:
                mid_raw[r, c] = True

    mid_clean_m = v5.fill_holes(mid_raw) & ~upper_clean_m & ~lower_clean_m & ~dam_cut
    bot_clean_m = v5.fill_holes(bot_raw) & ~upper_clean_m & ~lower_clean_m & ~mid_clean_m & ~dam_cut

    # Build smooth continuous signed shoreline fields phi_b (zero iso-contour = smooth shoreline).
    raw_masks = {1: upper_clean_m, 2: lower_clean_m, 3: mid_clean_m, 4: bot_clean_m}
    sigmas = {1: RESERVOIR_SMOOTH_SIGMA, 2: RESERVOIR_SMOOTH_SIGMA,
              3: RIVER_SMOOTH_SIGMA, 4: RIVER_SMOOTH_SIGMA}
    phi_fields: dict[int, np.ndarray] = {}
    final_masks: dict[int, np.ndarray] = {}

    for bid in (1, 2, 3, 4):
        phi = gaussian_smooth(raw_masks[bid].astype(np.float32), sigmas[bid]).astype(np.float64) - 0.5
        # Keep dam cuts and other water bodies strictly negative so contours never collide.
        other = dam_cut.copy()
        for obid in (1, 2, 3, 4):
            if obid != bid:
                other |= v5.dilate(raw_masks[obid], 1)
        phi = np.where(other, np.minimum(phi, -0.05), phi)
        # Avoid exact 0.0 on grid vertices so sign classification is crisp.
        phi = np.where(np.abs(phi) < 1e-4, -1e-4, phi)
        phi_fields[bid] = phi
        final_masks[bid] = phi >= 0.0

    # Extra safety: ensure pairwise separation by >= 1 grid edge so no edge spans two water bodies.
    for a, b in ((2, 3), (3, 4)):
        conflict = v5.dilate(final_masks[a], 1) & final_masks[b]
        if conflict.any():
            phi_fields[b] = np.where(conflict, -0.05, phi_fields[b])
            final_masks[b] = phi_fields[b] >= 0.0

    levels = {}
    for bid, name in ((1, "upper"), (2, "lower"), (3, "mid_river"), (4, "bot_river")):
        vals = dem[final_masks[bid]]
        if vals.size == 0:
            raise RuntimeError(f"{name} water mask is empty")
        levels[bid] = round(float(np.median(vals)), 2)

    polys = {bid: v5.mask_polygon(final_masks[bid], dem_lon, dem_lat) for bid in (1, 2, 3, 4)}

    def area_km2(g):
        return round(float(shapely.area(g)) * 111320 * 110574 * math.cos(math.radians(40.4075)) / 1e6, 3)

    water_report = {
        "upper": {"level_m": levels[1], "vertices": int(final_masks[1].sum()),
                  "smooth_sigma": sigmas[1], "clean": upper_clean,
                  "polygon_area_km2": area_km2(polys[1])},
        "lower": {"level_m": levels[2], "vertices": int(final_masks[2].sum()),
                  "smooth_sigma": sigmas[2], "clean": lower_clean,
                  "polygon_area_km2": area_km2(polys[2])},
        "mid_river": {"level_m": levels[3], "vertices": int(final_masks[3].sum()),
                      "smooth_sigma": sigmas[3], "components": len(v5.components(final_masks[3])),
                      "polygon_area_km2": area_km2(polys[3])},
        "bot_river": {"level_m": levels[4], "vertices": int(final_masks[4].sum()),
                      "smooth_sigma": sigmas[4], "components": len(v5.components(final_masks[4])),
                      "polygon_area_km2": area_km2(polys[4])},
    }
    water_named = [
        ("上水库", polys[1]),
        ("下水库及上游河道", polys[2]),
        ("中游河道（下水库坝—下游坝）", polys[3]),
        ("下游河道（下游坝以南）", polys[4]),
    ]
    return phi_fields, final_masks, dam_cut, levels, water_named, water_report


def build_smooth_elev_field(dem: np.ndarray) -> tuple[np.ndarray, dict]:
    """De-jitter the 450 m colour contour field while preserving real peaks and ridges."""
    sm = gaussian_smooth(dem.astype(np.float32), ELEV_COLOR_SIGMA).astype(np.float64)
    high = sm >= HIGH_MIN_M
    removed_islands = 0
    for comp in v5.components(high):
        if len(comp) < HIGH_MIN_ISLAND_PX:
            removed_islands += 1
            for r, c in comp:
                sm[r, c] = HIGH_MIN_M - 1.5
    if removed_islands:
        sm = gaussian_smooth(sm.astype(np.float32), 0.7).astype(np.float64)
    field = sm - HIGH_MIN_M
    field = np.where(np.abs(field) < 1e-4, -1e-4, field)
    return field, {
        "sigma": ELEV_COLOR_SIGMA,
        "min_island_px": HIGH_MIN_ISLAND_PX,
        "removed_tiny_islands": removed_islands,
        "remaining_high_components": len(v5.components(field >= 0.0)),
    }


def split_mesh_by_scalar(
    verts: np.ndarray,
    faces: np.ndarray,
    face_colors: np.ndarray,
    face_is_top: np.ndarray,
    active_face_mask: np.ndarray,
    scalar: np.ndarray,
    aux_fields: list[np.ndarray],
    pos_color: int,
    neg_color: int,
    pin_z: float | None = None,
):
    """Exact marching-triangles contour cut with conformal side-wall subdivision.

    - Active faces whose vertices straddle scalar == 0 are split along the exact
      linear iso-contour (clamped t in [SPLIT_T_CLAMP, 1-SPLIT_T_CLAMP]).
    - If pin_z is provided, every newly created contour vertex gets z = pin_z so
      the positive (water) side is 100% strictly horizontal.
    - Any non-active face (e.g. outer side wall) sharing a split edge is
      conformally subdivided so bad_edges remains strictly 0 (closed 2-manifold).
    """
    n_verts = len(verts)
    new_verts_list = []
    new_aux_lists = [[] for _ in aux_fields]
    edge_split: dict[tuple[int, int], int] = {}

    def get_split(u: int, v: int) -> int:
        key = (u, v) if u < v else (v, u)
        vid = edge_split.get(key)
        if vid is not None:
            return vid
        su, sv = float(scalar[u]), float(scalar[v])
        denom = sv - su
        t = 0.5 if abs(denom) < 1e-12 else (-su / denom)
        t = min(1.0 - SPLIT_T_CLAMP, max(SPLIT_T_CLAMP, t))
        p = verts[u] * (1.0 - t) + verts[v] * t
        if pin_z is not None:
            p = p.copy()
            p[2] = pin_z
        vid = n_verts + len(new_verts_list)
        new_verts_list.append(p)
        for idx, af in enumerate(aux_fields):
            new_aux_lists[idx].append(float(af[u]) * (1.0 - t) + float(af[v]) * t)
        edge_split[key] = vid
        return vid

    def split_quad(p1: int, b: int, c: int, p2: int, col: int, is_top: bool,
                   out_f, out_c, out_t):
        # Pick shorter diagonal between (p1, c) and (b, p2) for clean aspect ratios.
        vp1 = verts[p1] if p1 < n_verts else new_verts_list[p1 - n_verts]
        vb = verts[b] if b < n_verts else new_verts_list[b - n_verts]
        vc = verts[c] if c < n_verts else new_verts_list[c - n_verts]
        vp2 = verts[p2] if p2 < n_verts else new_verts_list[p2 - n_verts]
        d1 = float(np.sum((vp1 - vc) ** 2))
        d2 = float(np.sum((vb - vp2) ** 2))
        if d1 <= d2:
            out_f.append((p1, b, c))
            out_f.append((p1, c, p2))
        else:
            out_f.append((p1, b, p2))
            out_f.append((b, c, p2))
        out_c.append(col)
        out_c.append(col)
        out_t.append(is_top)
        out_t.append(is_top)

    # Vectorized pre-classification of active faces.
    s0 = scalar[faces[:, 0]] >= 0.0
    s1 = scalar[faces[:, 1]] >= 0.0
    s2 = scalar[faces[:, 2]] >= 0.0
    pos_cnt = s0.astype(np.uint8) + s1.astype(np.uint8) + s2.astype(np.uint8)

    crossing = active_face_mask & ((pos_cnt == 1) | (pos_cnt == 2))
    all_pos = active_face_mask & (pos_cnt == 3)
    all_neg = active_face_mask & (pos_cnt == 0)

    # First register all split edges from crossing active faces.
    crossing_idx = np.nonzero(crossing)[0]
    for fi in crossing_idx:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        pa, pb, pc = bool(s0[fi]), bool(s1[fi]), bool(s2[fi])
        if pa != pb:
            get_split(a, b)
        if pb != pc:
            get_split(b, c)
        if pc != pa:
            get_split(c, a)

    # Fast-path untouched faces (no active crossing AND none of its 3 edges split).
    split_vertex_set = set()
    for u, v in edge_split:
        split_vertex_set.add(u)
        split_vertex_set.add(v)
    has_split_v = np.zeros(n_verts, dtype=bool)
    if split_vertex_set:
        has_split_v[list(split_vertex_set)] = True
    # Only non-crossing faces where >=2 vertices belong to split_vertex_set can possibly touch a split edge!
    cand_conformal = (~crossing) & (
        (has_split_v[faces[:, 0]].astype(np.uint8)
         + has_split_v[faces[:, 1]].astype(np.uint8)
         + has_split_v[faces[:, 2]].astype(np.uint8)) >= 2
    )

    keep_mask = (~crossing) & (~cand_conformal)
    out_faces_arr = faces[keep_mask]
    out_colors_arr = face_colors[keep_mask].copy()
    out_top_arr = face_is_top[keep_mask]
    # Apply colours to kept active faces (all_pos / all_neg).
    kept_pos = all_pos[keep_mask]
    kept_neg = all_neg[keep_mask]
    out_colors_arr[kept_pos] = pos_color
    out_colors_arr[kept_neg] = neg_color

    extra_f = []
    extra_c = []
    extra_t = []

    # Emit split triangles for crossing active faces.
    for fi in crossing_idx:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        pa, pb, pc = bool(s0[fi]), bool(s1[fi]), bool(s2[fi])
        is_top = bool(face_is_top[fi])
        cnt = int(pa) + int(pb) + int(pc)
        if cnt == 1:
            # Rotate so `a` is the single positive vertex.
            if pb:
                a, b, c = b, c, a
            elif pc:
                a, b, c = c, a, b
            p_ab = get_split(a, b)
            p_ca = get_split(c, a)
            extra_f.append((a, p_ab, p_ca))
            extra_c.append(pos_color)
            extra_t.append(is_top)
            split_quad(p_ab, b, c, p_ca, neg_color, is_top, extra_f, extra_c, extra_t)
        else:
            # cnt == 2: rotate so `a` is the single negative vertex.
            if not pb:
                a, b, c = b, c, a
            elif not pc:
                a, b, c = c, a, b
            p_ab = get_split(a, b)
            p_ca = get_split(c, a)
            extra_f.append((a, p_ab, p_ca))
            extra_c.append(neg_color)
            extra_t.append(is_top)
            split_quad(p_ab, b, c, p_ca, pos_color, is_top, extra_f, extra_c, extra_t)

    # Emit conformally subdivided triangles for candidate non-crossing faces (e.g. side walls).
    for fi in np.nonzero(cand_conformal)[0]:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        col = int(pos_color if all_pos[fi] else (neg_color if all_neg[fi] else face_colors[fi]))
        is_top = bool(face_is_top[fi])
        m_ab = edge_split.get((a, b) if a < b else (b, a))
        m_bc = edge_split.get((b, c) if b < c else (c, b))
        m_ca = edge_split.get((c, a) if c < a else (a, c))
        n_sp = (m_ab is not None) + (m_bc is not None) + (m_ca is not None)
        if n_sp == 0:
            extra_f.append((a, b, c))
            extra_c.append(col)
            extra_t.append(is_top)
        elif n_sp == 1:
            if m_bc is not None:
                a, b, c, m_ab = b, c, a, m_bc
            elif m_ca is not None:
                a, b, c, m_ab = c, a, b, m_ca
            extra_f.append((a, m_ab, c))
            extra_f.append((m_ab, b, c))
            extra_c.extend((col, col))
            extra_t.extend((is_top, is_top))
        elif n_sp == 2:
            # Rotate so (a, b) and (c, a) are the two split edges.
            if m_ab is None:
                a, b, c, m1, m2 = c, a, b, m_ca, m_bc
            elif m_ca is None:
                a, b, c, m1, m2 = b, c, a, m_bc, m_ab
            else:
                m1, m2 = m_ab, m_ca
            extra_f.append((a, m1, m2))
            extra_c.append(col)
            extra_t.append(is_top)
            split_quad(m1, b, c, m2, col, is_top, extra_f, extra_c, extra_t)
        else:
            extra_f.extend((
                (a, m_ab, m_ca),
                (m_ab, b, m_bc),
                (m_ca, m_bc, c),
                (m_ab, m_bc, m_ca),
            ))
            extra_c.extend((col, col, col, col))
            extra_t.extend((is_top, is_top, is_top, is_top))

    if new_verts_list:
        out_verts = np.vstack([verts, np.asarray(new_verts_list, dtype=np.float64)])
        out_aux = [
            np.concatenate([af, np.asarray(nl, dtype=np.float64)])
            for af, nl in zip(aux_fields, new_aux_lists)
        ]
    else:
        out_verts = verts
        out_aux = aux_fields

    if extra_f:
        out_faces = np.vstack([out_faces_arr, np.asarray(extra_f, dtype=np.int64)])
        out_colors = np.concatenate([out_colors_arr, np.asarray(extra_c, dtype=np.uint8)])
        out_top = np.concatenate([out_top_arr, np.asarray(extra_t, dtype=bool)])
    else:
        out_faces, out_colors, out_top = out_faces_arr, out_colors_arr, out_top_arr

    return out_verts, out_faces, out_colors, out_top, out_aux, len(crossing_idx)


def shade_top_triangles(verts: np.ndarray, faces: np.ndarray, colors: np.ndarray,
                        azdeg: float = 315.0, altdeg: float = 45.0) -> np.ndarray:
    """Compute directional hillshade RGBA colours for every triangle directly from 3D normals."""
    from matplotlib.colors import to_rgb
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    norm = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.divide(n, np.maximum(norm, 1e-12))
    # Light vector matching matplotlib LightSource(azdeg=315, altdeg=45)
    az = math.radians(azdeg)
    alt = math.radians(altdeg)
    lx = math.cos(alt) * math.sin(az)
    ly = math.cos(alt) * math.cos(az)
    lz = math.sin(alt)
    L = np.array([lx, ly, lz], dtype=np.float64)
    # Normalise vertical exaggeration lightly for pleasing visual relief contrast
    ndotl = np.clip(n @ L, 0.0, 1.0)
    shade = 0.56 + 0.44 * ndotl
    pal_rgb = np.array([to_rgb(h) for _, h, _ in PALETTE], dtype=np.float64)
    rgb = pal_rgb[colors] * shade[:, None]
    # Keep flat blue water pure and luminous
    rgb[colors == COLOR_IX["blue"]] = pal_rgb[COLOR_IX["blue"]]
    return np.clip(rgb, 0.0, 1.0)


def render_preview(out_path: Path, terrain_obj, top_mask, buildings_obj,
                   width_mm, depth_mm, bbox, band_stats, water_report,
                   split_stats):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import LightSource
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from satprint.buildings import model_projection
    from shapely.geometry import Point

    for font in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"):
        if Path(font).exists():
            font_manager.fontManager.addfont(font)
    plt.rcParams["font.family"] = ["Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    verts = terrain_obj["vertices"].astype(np.float64)
    top_faces = terrain_obj["faces"][top_mask]
    top_colors = terrain_obj["colors"][top_mask]
    tri_rgb = shade_top_triangles(verts, top_faces, top_colors)
    z_max = float(verts[:, 2].max())

    fig = plt.figure(figsize=(16, 9), dpi=180)

    # Left: True 3D perspective using actual split triangles (Poly3DCollection is heavy
    # for 460k tris, so render clean 2D projected depth-sorted triangles or rasterized view;
    # painter's sort along camera view ray is exact & 10x faster!).
    ax = fig.add_subplot(1, 2, 1)
    elev = math.radians(52.0)
    azim = math.radians(-58.0)
    # Build camera basis matching matplotlib view_init(elev=52, azim=-58)
    cx, cy, cz = width_mm / 2.0, depth_mm / 2.0, z_max / 2.0
    P = verts - np.array([cx, cy, cz])
    P[:, 2] *= 1.6  # match set_box_aspect Z emphasis
    # Camera looks from (cos(elev)*cos(azim), cos(elev)*sin(azim), sin(elev))
    cam_dir = np.array([
        math.cos(elev) * math.cos(azim),
        math.cos(elev) * math.sin(azim),
        math.sin(elev),
    ])
    up_world = np.array([0.0, 0.0, 1.0])
    right = np.cross(up_world, cam_dir)
    right /= np.linalg.norm(right)
    up = np.cross(cam_dir, right)
    proj_x = P @ right
    proj_y = P @ up
    proj_depth = P @ cam_dir

    # Include dams in 3D painter's sort
    all_faces = [top_faces]
    all_verts_xy = np.column_stack([proj_x, proj_y])
    all_depth = proj_depth
    all_rgb = [tri_rgb]
    if len(buildings_obj["faces"]):
        bv = buildings_obj["vertices"].astype(np.float64)
        bf = buildings_obj["faces"]
        bc = buildings_obj["colors"]
        brgb = shade_top_triangles(bv, bf, bc)
        bP = bv - np.array([cx, cy, cz])
        bP[:, 2] *= 1.6
        bxy = np.column_stack([bP @ right, bP @ up])
        bd = bP @ cam_dir
        offset = len(all_verts_xy)
        all_verts_xy = np.vstack([all_verts_xy, bxy])
        all_depth = np.concatenate([all_depth, bd])
        all_faces.append(bf + offset)
        all_rgb.append(brgb)

    comb_f = np.vstack(all_faces)
    comb_rgb = np.vstack(all_rgb)
    # Sort back-to-front by triangle mean depth (larger cam_dir = closer to camera)
    f_depth = all_depth[comb_f].mean(axis=1)
    order = np.argsort(f_depth)
    polys_3d = all_verts_xy[comb_f[order]]
    pc3 = PolyCollection(polys_3d, facecolors=comb_rgb[order], edgecolors="none", antialiaseds=False)
    ax.add_collection(pc3)
    ax.autoscale_view()
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title("真实 3MF 网格斜视 · 等值线精准切面防抖", fontsize=13)

    # Right: True WYSIWYG top-down view rendered directly from actual split 3MF triangles.
    ax2 = fig.add_subplot(1, 2, 2)
    polys_2d = verts[:, :2][top_faces]
    pc2 = PolyCollection(polys_2d, facecolors=tri_rgb, edgecolors="none", antialiaseds=False)
    ax2.add_collection(pc2)
    if len(buildings_obj["faces"]):
        color = PALETTE[1][1]
        ax2.add_collection(PolyCollection(
            buildings_obj["vertices"][:, :2][buildings_obj["faces"]],
            facecolors=color, edgecolors="none", antialiaseds=False))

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
    pct = " / ".join(f"{s['area_percent']:.1f}%" for s in band_stats)
    ax2.set_title(
        f"真实网格俯视 · {width_mm:.0f}×{depth_mm:.1f}×{z_max:.3f} mm（480×448 + 等值线切面）\n"
        f"深灰/浅灰/蓝面积占比：{pct}\n"
        f"四级平水：上库 {water_report['upper']['level_m']:.1f} / "
        f"下库 {water_report['lower']['level_m']:.1f} / "
        f"中游 {water_report['mid_river']['level_m']:.1f} / "
        f"下游 {water_report['bot_river']['level_m']:.1f} m",
        fontsize=10.5,
    )
    handles = [
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[0][1],
                   label="槽位 1 · 深灰 #4E545A · <450 m 山体 + 平滑护岸 + 底座"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[1][1],
                   label="槽位 2 · 浅灰 #C9CDD1 · ≥450 m 平滑等高线山峰 + 三座坝"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=PALETTE[2][1],
                   label="槽位 3 · 蓝 #2F76B5 · 四级水平水面（平滑水岸切面）"),
    ]
    ax2.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.11),
               fontsize=9, frameon=False)
    fig.suptitle(
        f"geo-relief-pushihe v6 — 等值线精准切面去锯齿（水岸切 {split_stats['water_splits']} 面 / 450m 切 {split_stats['elev_splits']} 面）",
        fontsize=13.5,
    )
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_zoom_comparison(v5_3mf: Path, v6_obj: dict, v6_top_mask: np.ndarray,
                           v6_dams: dict, out_path: Path):
    """Render a 4x zoomed side-by-side comparison of actual 3MF mesh triangles (v5 vs v6)."""
    import xml.etree.ElementTree as ET
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.collections import PolyCollection

    for font in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"):
        if Path(font).exists():
            font_manager.fontManager.addfont(font)
    plt.rcParams["font.family"] = ["Noto Sans CJK JP", "DejaVu Sans"]

    # Load v5 single 3MF directly to compare true triangles!
    ns = {"c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(v5_3mf) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    mesh = root.find("c:resources/c:object/c:mesh", ns)
    v5_verts = np.array(
        [[float(v.get("x")), float(v.get("y")), float(v.get("z"))]
         for v in mesh.findall("c:vertices/c:vertex", ns)], dtype=np.float64)
    tris = mesh.findall("c:triangles/c:triangle", ns)
    v5_faces = np.array(
        [[int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))] for t in tris], dtype=np.int64)
    v5_cols = np.array([int(t.get("p1")) for t in tris], dtype=np.uint8)
    # Keep upward-facing triangles (nz > 0) for top-down comparison
    n5 = np.cross(v5_verts[v5_faces[:, 1]] - v5_verts[v5_faces[:, 0]],
                  v5_verts[v5_faces[:, 2]] - v5_verts[v5_faces[:, 0]])
    v5_up = n5[:, 2] > 1e-9
    v5_f_top = v5_faces[v5_up]
    v5_c_top = v5_cols[v5_up]
    v5_rgb = shade_top_triangles(v5_verts, v5_f_top, v5_c_top)
    v5_cent = v5_verts[v5_f_top].mean(axis=1)

    v6_verts = v6_obj["vertices"].astype(np.float64)
    v6_f_top = v6_obj["faces"][v6_top_mask]
    v6_c_top = v6_obj["colors"][v6_top_mask]
    v6_rgb = shade_top_triangles(v6_verts, v6_f_top, v6_c_top)
    v6_cent = v6_verts[v6_f_top].mean(axis=1)

    # Two zoomed-in windows (mm):
    # 1) High-mountain 450 m contour ridge boundary (x: 82..126, y: 40..84)
    # 2) Lower dam + winding mid-river shoreline (x: 4..48, y: 38..82)
    windows = [
        ("高海拔 450 m 山脊分界（局部放大）", (82, 126, 40, 84)),
        ("下水库坝 + 中游河道水岸（局部放大）", (4, 48, 38, 82)),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(13, 12.5), dpi=180)
    for row_i, (title, (x0, x1, y0, y1)) in enumerate(windows):
        for col_i, (ver, verts, faces, rgb, cent, draw_dams) in enumerate((
            ("v5（规则网格按三角染色 · 有阶梯锯齿）", v5_verts, v5_f_top, v5_rgb, v5_cent, False),
            ("v6（480×448 + 等值线精准切面 · 平滑过渡）", v6_verts, v6_f_top, v6_rgb, v6_cent, True),
        )):
            ax = axes[row_i, col_i]
            sel = ((cent[:, 0] >= x0 - 2) & (cent[:, 0] <= x1 + 2)
                   & (cent[:, 1] >= y0 - 2) & (cent[:, 1] <= y1 + 2))
            pc = PolyCollection(verts[:, :2][faces[sel]], facecolors=rgb[sel],
                                edgecolors="none", antialiaseds=False)
            ax.add_collection(pc)
            if draw_dams and len(v6_dams["faces"]):
                ax.add_collection(PolyCollection(
                    v6_dams["vertices"][:, :2][v6_dams["faces"]],
                    facecolors=PALETTE[1][1], edgecolors="none", antialiaseds=False))
            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
            ax.set_aspect("equal")
            ax.set_title(f"{title}\n{ver}", fontsize=10.5)
            ax.set_xlabel("x (mm)")
            ax.set_ylabel("y (mm)")

    fig.suptitle("真实 3MF 网格局部放大对照：v5 vs v6（去锯齿防抖效果）", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    started = time.time()
    suffix = os.environ.get("PUSHIHE_SUFFIX", "-v6")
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
    print(f"[dem] {dem.shape} cell={width_mm/(cols-1):.3f} mm relief={info['relief_mm']:.3f} mm", flush=True)

    dem_lon = np.linspace(CORE[0], CORE[2], cols)
    dem_lat = np.linspace(CORE[3], CORE[1], rows)
    phi_fields, final_masks, dam_cut, levels, water_named, water_report = build_water_fields(
        dem, dem_lon, dem_lat)
    print(f"[water] levels={levels}", flush=True)

    # Flatten interior water vertices & prevent sunken adjacent banks on the base relief grid.
    relief_prep = np.asarray(relief, dtype=np.float64).copy()
    any_water = np.zeros((rows, cols), dtype=bool)
    for bid in (1, 2, 3, 4):
        any_water |= final_masks[bid]
    for bid, level in sorted(levels.items()):
        z_rel = (level - info["min_elev_m"]) * info["mm_per_m_vertical"]
        bank_ring = v5.dilate(final_masks[bid], 2) & ~any_water & ~dam_cut
        relief_prep[bank_ring] = np.maximum(relief_prep[bank_ring], z_rel)
    for bid, level in sorted(levels.items()):
        z_rel = (level - info["min_elev_m"]) * info["mm_per_m_vertical"]
        relief_prep[final_masks[bid]] = z_rel

    # Build base watertight heightmap mesh.
    base_mesh = heightmap_to_mesh(relief_prep.astype(np.float32), width_mm, depth_mm, base_mm)
    verts = np.asarray(base_mesh.vertices, dtype=np.float64)
    faces = np.asarray(base_mesh.faces, dtype=np.int64)
    n_top_base = 2 * (rows - 1) * (cols - 1)
    n_top_verts = rows * cols
    face_colors = np.full(len(faces), COLOR_IX["grey"], dtype=np.uint8)
    face_is_top = np.zeros(len(faces), dtype=bool)
    face_is_top[:n_top_base] = True

    # Prepare per-vertex scalar fields (pad non-top base vertices with safe negative values).
    def pad_field(grid2d: np.ndarray, pad_val: float = -10.0) -> np.ndarray:
        arr = np.full(len(verts), pad_val, dtype=np.float64)
        arr[:n_top_verts] = grid2d.ravel()
        return arr

    elev_field_2d, elev_clean_info = build_smooth_elev_field(dem)
    elev_v = pad_field(elev_field_2d, pad_val=-500.0)
    phi_vs = [pad_field(phi_fields[bid], pad_val=-1.0) for bid in (1, 2, 3, 4)]

    # Pass 1: Cut all 4 water shorelines cleanly (one sequential pass per water body).
    water_splits_total = 0
    aux = [elev_v] + phi_vs
    for i, bid in enumerate((1, 2, 3, 4)):
        z_water_mm = base_mm + (levels[bid] - info["min_elev_m"]) * info["mm_per_m_vertical"]
        scalar = aux[1 + i]
        # Only cut currently dry top triangles (already-blue triangles of other water bodies stay untouched).
        active = face_is_top & (face_colors == COLOR_IX["grey"])
        verts, faces, face_colors, face_is_top, aux, n_cut = split_mesh_by_scalar(
            verts, faces, face_colors, face_is_top,
            active, scalar, aux,
            pos_color=COLOR_IX["blue"], neg_color=COLOR_IX["grey"],
            pin_z=z_water_mm,
        )
        water_splits_total += n_cut

    # Pass 2: Cut the 450 m elevation contour on remaining dry top triangles (exact surface z interp).
    elev_v_curr = aux[0]
    active_dry = face_is_top & (face_colors == COLOR_IX["grey"])
    verts, faces, face_colors, face_is_top, aux, elev_splits = split_mesh_by_scalar(
        verts, faces, face_colors, face_is_top,
        active_dry, elev_v_curr, aux,
        pos_color=COLOR_IX["lightgrey"], neg_color=COLOR_IX["grey"],
        pin_z=None,
    )
    split_stats = {
        "water_splits": int(water_splits_total),
        "elev_splits": int(elev_splits),
        "base_triangles": int(len(base_mesh.faces)),
        "final_terrain_triangles": int(len(faces)),
    }
    print(f"[contour-cut] {split_stats}", flush=True)

    terrain_obj = {
        "vertices": verts.astype(np.float32),
        "faces": faces.astype(np.int64),
        "colors": face_colors.astype(np.uint8),
    }

    # Dams only (true OSM plan scale = 1.0, stepped flat crests).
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
            feature["properties"]["print_crest_m"] = round(levels[3] + 12.0, 2)
            feature["properties"]["print_crest_note"] = (
                f"downstream weir crest = mid_river {levels[3]:.2f} m + 12 m")

    buildings_mesh, _, structure_reports = structures_fine.build_structures(
        building_fc, bbox, relief_prep.astype(np.float32), width_mm, depth_mm, base_mm,
        info["mm_per_m_plan"], mm_per_m_vertical=info["mm_per_m_vertical"],
        min_elev_m=info["min_elev_m"], core=CORE, water_named=water_named[:2],
        building_scale=8.0, building_footprint_scale=1.0,
        building_min_height_mm=0.8)
    if buildings_mesh.count != len(DAM_IDS):
        raise RuntimeError(f"expected {len(DAM_IDS)} dams, got {buildings_mesh.count}")
    buildings_obj = {
        "vertices": np.asarray(buildings_mesh.as_mesh().vertices, dtype=np.float32),
        "faces": np.asarray(buildings_mesh.as_mesh().faces, dtype=np.int64),
        "colors": np.full(buildings_mesh.as_mesh().triangle_count,
                          COLOR_IX["lightgrey"], dtype=np.uint8),
    }

    all_obj = v5.concat_colored([terrain_obj, buildings_obj])
    transform = (f"1 0 0 0 1 0 0 0 1 "
                 f"{(256.0 - width_mm) / 2:.4f} {(256.0 - depth_mm) / 2:.4f} 0")

    OUT.mkdir(exist_ok=True)
    single_path = OUT / f"geo-relief-pushihe{suffix}.3mf"
    parts_path = OUT / f"geo-relief-pushihe{suffix}-parts.3mf"
    v5.write_3mf(single_path, [("Pushihe_Terrain_v6", all_obj)],
                 f"geo-relief-pushihe{suffix}", transform)
    v5.write_3mf(parts_path, [("Terrain", terrain_obj), ("Dams", buildings_obj)],
                 f"geo-relief-pushihe{suffix}-parts", transform)

    # Compute exact XY-projected area share on top surface (more meaningful than raw triangle count
    # once boundary triangles are split into smaller sub-triangles).
    top_f = faces[face_is_top]
    top_c = face_colors[face_is_top]
    p0 = verts[top_f[:, 0], :2]
    p1 = verts[top_f[:, 1], :2]
    p2 = verts[top_f[:, 2], :2]
    tri_area = 0.5 * np.abs((p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1])
                            - (p2[:, 0] - p0[:, 0]) * (p1[:, 1] - p0[:, 1]))
    total_area = float(tri_area.sum())
    band_stats = []
    for i, (_, hexv, label) in enumerate(PALETTE):
        m = top_c == i
        band_stats.append({
            "color_index": i,
            "color": hexv,
            "label": label,
            "top_triangles": int(m.sum()),
            "area_mm2": round(float(tri_area[m].sum()), 2),
            "area_percent": round(100.0 * float(tri_area[m].sum()) / total_area, 4),
        })

    # Water flatness checks.
    water_tri = face_is_top & (face_colors == COLOR_IX["blue"])
    tri_z = verts[faces[water_tri], 2]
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
        "version": "v6",
        "bbox_wsen": list(CORE),
        "bbox_area_km2": round(ground_w * ground_h / 1e6, 3),
        "dem": dem_info,
        "print": {k: info[k] for k in ("width_mm", "depth_mm", "base_mm", "relief_mm",
                                       "height_mm", "min_elev_m", "max_elev_m",
                                       "plan_scale", "exaggeration", "rows", "cols")},
        "smoothing": {
            "method": "exact marching-triangles contour splitting + conformal side-wall subdivision",
            "elev_contour": elev_clean_info,
            "reservoir_sigma": RESERVOIR_SMOOTH_SIGMA,
            "river_sigma": RIVER_SMOOTH_SIGMA,
            "split_t_clamp": SPLIT_T_CLAMP,
            "splits": split_stats,
        },
        "thresholds_m": {"high_min": HIGH_MIN_M, "black_removed": True},
        "palette": [{"slot": i + 1, "name": n, "color": h, "role": r}
                    for i, (n, h, r) in enumerate(PALETTE)],
        "band_stats": band_stats,
        "water": water_report,
        "water_flatness": flat_stats,
        "structures": structure_reports,
        "roads": "removed by request",
        "road_lines": 0, "road_solids": 0,
        "objects_single": v5.stat_obj("Pushihe_Terrain_v6", all_obj),
        "objects_parts": [v5.stat_obj("Terrain", terrain_obj),
                          v5.stat_obj("Dams", buildings_obj)],
        "3mf_single": {"path": str(single_path.relative_to(ROOT)),
                       "bytes": single_path.stat().st_size, "sha256": sha256(single_path)},
        "3mf_parts": {"path": str(parts_path.relative_to(ROOT)),
                      "bytes": parts_path.stat().st_size, "sha256": sha256(parts_path)},
        "protected_before": protected_hashes(),
    }

    preview_path = OUT / f"geo-relief-pushihe{suffix}-preview.png"
    render_preview(preview_path, terrain_obj, face_is_top, buildings_obj,
                   width_mm, depth_mm, bbox, band_stats, water_report, split_stats)
    report["preview"] = str(preview_path.relative_to(ROOT))
    report["preview_bytes"] = preview_path.stat().st_size

    v5_3mf = OUT / "geo-relief-pushihe-v5.3mf"
    if v5_3mf.exists():
        zoom_path = OUT / "geo-relief-pushihe-v5-vs-v6-zoom.png"
        render_zoom_comparison(v5_3mf, terrain_obj, face_is_top, buildings_obj, zoom_path)
        report["zoom_comparison_v5_vs_v6"] = str(zoom_path.relative_to(ROOT))

    protected_after = protected_hashes()
    report["protected_after"] = protected_after
    report["protected_unchanged"] = report["protected_before"] == protected_after
    if not report["protected_unchanged"]:
        raise RuntimeError("a protected v1/v4/v5 output changed")
    report["elapsed_s"] = round(time.time() - started, 1)
    rp = ROOT / "print" / f"build-report{suffix}.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({
        "single": report["3mf_single"],
        "parts": report["3mf_parts"],
        "splits": split_stats,
        "bands": band_stats,
        "flat": flat_stats,
        "elapsed_s": report["elapsed_s"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
