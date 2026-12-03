#!/usr/bin/env python3
"""Generalized site-agnostic terrain & Bambu 3MF/STL/GLB geometry engine.

Built on the clean-v6 Marching-Triangles contour-cutting pipeline:
  * works for any global WGS84 bbox and DEM grid;
  * supports rectangular, circular, and regular-hexagonal outer clipping;
  * supports OSM and/or Sentinel-2 NDWI water masks (flat lakes/reservoirs + smooth rivers);
  * cuts exact smooth iso-contours along both water shorelines and elevation bands;
  * extrudes a guaranteed closed 2-manifold (0 bad edges, consistent outward winding);
  * compacts palette slots automatically so no unused Bambu color slots exist;
  * exports Bambu-ready 3MF, binary STL, and colored binary glTF 2.0 (.glb).
"""
from __future__ import annotations

import collections
import html
import io
import json
import math
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Polygon, box, shape

from base_ring import BaseRingConfig, build_base_ring_meshes
from satprint.terrain import BBox, gaussian_smooth

SPLIT_T_CLAMP = 0.05

PALETTES: dict[str, dict[str, Any]] = {
    "clean-3": {
        "name": "净版三色（深灰 / 浅灰 / 水蓝）",
        "fractions": [0.64],
        "terrain_colors": [
            ("Terrain_Main", "#4E545A"),
            ("Terrain_High", "#C9CDD1"),
        ],
        "water_color": ("Water", "#2F76B5"),
        "base_slot": 0,
    },
    "classic-4": {
        "name": "经典四色（黑 / 深灰 / 浅灰 / 水蓝）",
        "fractions": [0.18, 0.65],
        "terrain_colors": [
            ("Terrain_Low", "#1A1A1A"),
            ("Terrain_Mid", "#4E545A"),
            ("Terrain_High", "#C9CDD1"),
        ],
        "water_color": ("Water", "#2F76B5"),
        "base_slot": 1,
    },
    "alpine-4": {
        "name": "雪山四色（森绿 / 岩灰 / 雪白 / 冰蓝）",
        "fractions": [0.35, 0.72],
        "terrain_colors": [
            ("Forest_Low", "#2F4F3E"),
            ("Rock_Mid", "#6B7278"),
            ("Snow_High", "#EEF2F5"),
        ],
        "water_color": ("Water", "#2F76B5"),
        "base_slot": 0,
    },
    "lush-4": {
        "name": "青山绿水（翠绿 / 苍绿 / 岩灰 / 碧蓝）",
        "fractions": [0.35, 0.72],
        "terrain_colors": [
            ("Valley_Green", "#2E6F40"),
            ("Slope_Forest", "#4D8B55"),
            ("Peak_Rock", "#B8C0C6"),
        ],
        "water_color": ("Water", "#2B82C9"),
        "base_slot": 0,
    },
    "natural-4": {
        "name": "自然山河（森绿 / 草绿 / 棕岩 / 雪白）",
        "fractions": [0.28, 0.62, 0.85],
        "terrain_colors": [
            ("Forest_Low", "#2D5A36"),
            ("Meadow_Mid", "#6B8E4E"),
            ("Rock_High", "#9E8264"),
            ("Snow_Peak", "#EEF2F5"),
        ],
        "water_color": ("Water", "#2B82C9"),
        "base_slot": 0,
    },
    "desert-4": {
        "name": "雅丹暖色（赤褐 / 沙黄 / 浅岩 / 湖蓝）",
        "fractions": [0.32, 0.70],
        "terrain_colors": [
            ("Canyon_Low", "#5C3D2E"),
            ("Sand_Mid", "#B88B58"),
            ("Ridge_High", "#E6D5B8"),
        ],
        "water_color": ("Water", "#2F76B5"),
        "base_slot": 0,
    },
    "mono": {
        "name": "单色素模（浅灰打印）",
        "fractions": [],
        "terrain_colors": [
            ("Terrain_Mono", "#D5D9DE"),
        ],
        "water_color": None,
        "base_slot": 0,
    },
}


@dataclass
class WaterBody:
    name: str
    mask: np.ndarray  # 2D bool (rows, cols)
    kind: str = "flat"  # "flat" (lake/reservoir) or "river" (sloped channel)
    level_m: float | None = None


@dataclass
class BuildConfig:
    bounds: tuple[float, float, float, float]  # (west, south, east, north)
    shape_mode: str = "rect"  # "rect" | "circle" | "hexagon"
    model_size_mm: float = 150.0
    base_mm: float = 7.0
    z_scale: float = 1.4
    palette_id: str = "clean-3"
    thresholds_m: list[float] | None = None
    custom_colors: list[str] | None = None
    smooth_contours: bool = True
    elev_sigma: float = 2.2
    water_sigma: float = 1.4
    min_island_px: int = 12
    title: str = "EarthPrinter_3D"
    base_ring: BaseRingConfig | None = None


def ground_size_m(bounds: tuple[float, float, float, float]) -> tuple[float, float]:
    w, s, e, n = bounds
    lat_mid = 0.5 * (s + n)
    gw = (e - w) * 111320.0 * math.cos(math.radians(lat_mid))
    gh = (n - s) * 110574.0
    return gw, gh


def _shift_or(mask: np.ndarray, shifts) -> np.ndarray:
    h, w = mask.shape
    out = mask.copy()
    for dr, dc in shifts:
        sr0, sr1 = max(0, -dr), min(h, h - dr)
        sc0, sc1 = max(0, -dc), min(w, w - dc)
        dr0, dr1 = max(0, dr), min(h, h + dr)
        dc0, dc1 = max(0, dc), min(w, w + dc)
        out[dr0:dr1, dc0:dc1] |= mask[sr0:sr1, sc0:sc1]
    return out


def dilate(mask: np.ndarray, rounds: int = 1) -> np.ndarray:
    m = mask.copy()
    for _ in range(rounds):
        m = _shift_or(m, [(-1, 0), (1, 0), (0, -1), (0, 1)])
    return m


def erode(mask: np.ndarray, rounds: int = 1) -> np.ndarray:
    return ~dilate(~mask, rounds)


def fill_holes(mask: np.ndarray) -> np.ndarray:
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


def components(mask: np.ndarray) -> list[list[tuple[int, int]]]:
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


def split_top_sheet_by_scalar(
    verts: np.ndarray,
    faces: np.ndarray,
    face_colors: np.ndarray,
    scalar: np.ndarray,
    aux_fields: list[np.ndarray],
    active_mask: np.ndarray | None = None,
    pos_color: int | None = None,
    neg_color: int | None = None,
    pin_z: float | None = None,
    drop_neg: bool = False,
    face_tags: np.ndarray | None = None,
    pos_tag: int | None = None,
    neg_tag: int | None = None,
):
    """Exact marching-triangles iso-contour cut on an open 2D top surface sheet.

    * If pos_color / neg_color are None, crossing sub-triangles inherit the
      parent face's existing colour (used for outer circle/hexagon clipping).
    * If drop_neg is True, triangles on the scalar < 0 side are discarded.
    * If pin_z is set, newly created contour vertices get z = pin_z.
    * If face_tags is provided, integer per-face tags are propagated (and updated
      with pos_tag / neg_tag when provided) and returned as the 6th element.
    """
    n_verts = len(verts)
    new_verts_list: list[np.ndarray] = []
    new_aux_lists: list[list[float]] = [[] for _ in aux_fields]
    edge_split: dict[tuple[int, int], int] = {}

    if active_mask is None:
        active_mask = np.ones(len(faces), dtype=bool)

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

    def emit_quad(p1: int, b: int, c: int, p2: int, col: int, out_f, out_c, tag: int | None = None, out_t=None):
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
        if out_t is not None:
            out_t.append(tag)
            out_t.append(tag)

    s0 = scalar[faces[:, 0]] >= 0.0
    s1 = scalar[faces[:, 1]] >= 0.0
    s2 = scalar[faces[:, 2]] >= 0.0
    pos_cnt = s0.astype(np.uint8) + s1.astype(np.uint8) + s2.astype(np.uint8)

    crossing = active_mask & ((pos_cnt == 1) | (pos_cnt == 2))
    all_pos = active_mask & (pos_cnt == 3)
    all_neg = active_mask & (pos_cnt == 0)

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

    split_v_set = set()
    for u, v in edge_split:
        split_v_set.add(u)
        split_v_set.add(v)
    has_split_v = np.zeros(n_verts, dtype=bool)
    if split_v_set:
        has_split_v[list(split_v_set)] = True
    cand_conformal = (~crossing) & (
        (has_split_v[faces[:, 0]].astype(np.uint8)
         + has_split_v[faces[:, 1]].astype(np.uint8)
         + has_split_v[faces[:, 2]].astype(np.uint8)) >= 2
    )

    keep_mask = (~crossing) & (~cand_conformal)
    if drop_neg:
        keep_mask &= ~all_neg

    out_faces_arr = faces[keep_mask]
    out_colors_arr = face_colors[keep_mask].copy()
    if pos_color is not None:
        out_colors_arr[all_pos[keep_mask]] = pos_color
    if neg_color is not None and not drop_neg:
        out_colors_arr[all_neg[keep_mask]] = neg_color

    out_tags_arr = None
    if face_tags is not None:
        out_tags_arr = face_tags[keep_mask].copy()
        if pos_tag is not None:
            out_tags_arr[all_pos[keep_mask]] = pos_tag
        if neg_tag is not None and not drop_neg:
            out_tags_arr[all_neg[keep_mask]] = neg_tag

    extra_f: list[tuple[int, int, int]] = []
    extra_c: list[int] = []
    extra_t: list[int] | None = [] if face_tags is not None else None

    for fi in crossing_idx:
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        pa, pb, pc = bool(s0[fi]), bool(s1[fi]), bool(s2[fi])
        base_col = int(face_colors[fi])
        p_col = int(pos_color) if pos_color is not None else base_col
        n_col = int(neg_color) if neg_color is not None else base_col
        base_tag = int(face_tags[fi]) if face_tags is not None else 0
        p_tag = int(pos_tag) if pos_tag is not None else base_tag
        n_tag = int(neg_tag) if neg_tag is not None else base_tag
        cnt = int(pa) + int(pb) + int(pc)
        if cnt == 1:
            if pb:
                a, b, c = b, c, a
            elif pc:
                a, b, c = c, a, b
            p_ab = get_split(a, b)
            p_ca = get_split(c, a)
            extra_f.append((a, p_ab, p_ca))
            extra_c.append(p_col)
            if extra_t is not None:
                extra_t.append(p_tag)
            if not drop_neg:
                emit_quad(p_ab, b, c, p_ca, n_col, extra_f, extra_c, n_tag, extra_t)
        else:
            if not pb:
                a, b, c = b, c, a
            elif not pc:
                a, b, c = c, a, b
            p_ab = get_split(a, b)
            p_ca = get_split(c, a)
            if not drop_neg:
                extra_f.append((a, p_ab, p_ca))
                extra_c.append(n_col)
                if extra_t is not None:
                    extra_t.append(n_tag)
            emit_quad(p_ab, b, c, p_ca, p_col, extra_f, extra_c, p_tag, extra_t)

    for fi in np.nonzero(cand_conformal)[0]:
        if drop_neg and all_neg[fi]:
            continue
        a, b, c = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        col = int(face_colors[fi])
        if all_pos[fi] and pos_color is not None:
            col = int(pos_color)
        elif all_neg[fi] and neg_color is not None:
            col = int(neg_color)
        tag = int(face_tags[fi]) if face_tags is not None else 0
        if face_tags is not None:
            if all_pos[fi] and pos_tag is not None:
                tag = int(pos_tag)
            elif all_neg[fi] and neg_tag is not None:
                tag = int(neg_tag)
        m_ab = edge_split.get((a, b) if a < b else (b, a))
        m_bc = edge_split.get((b, c) if b < c else (c, b))
        m_ca = edge_split.get((c, a) if c < a else (a, c))
        n_sp = (m_ab is not None) + (m_bc is not None) + (m_ca is not None)
        if n_sp == 0:
            extra_f.append((a, b, c))
            extra_c.append(col)
            if extra_t is not None:
                extra_t.append(tag)
        elif n_sp == 1:
            if m_bc is not None:
                a, b, c, m_ab = b, c, a, m_bc
            elif m_ca is not None:
                a, b, c, m_ab = c, a, b, m_ca
            extra_f.append((a, m_ab, c))
            extra_f.append((m_ab, b, c))
            extra_c.extend((col, col))
            if extra_t is not None:
                extra_t.extend((tag, tag))
        elif n_sp == 2:
            if m_ab is None:
                a, b, c, m1, m2 = c, a, b, m_ca, m_bc
            elif m_ca is None:
                a, b, c, m1, m2 = b, c, a, m_bc, m_ab
            else:
                m1, m2 = m_ab, m_ca
            extra_f.append((a, m1, m2))
            extra_c.append(col)
            if extra_t is not None:
                extra_t.append(tag)
            emit_quad(m1, b, c, m2, col, extra_f, extra_c, tag, extra_t)
        else:
            extra_f.extend((
                (a, m_ab, m_ca),
                (m_ab, b, m_bc),
                (m_ca, m_bc, c),
                (m_ab, m_bc, m_ca),
            ))
            extra_c.extend((col, col, col, col))
            if extra_t is not None:
                extra_t.extend((tag, tag, tag, tag))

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
        if face_tags is not None and out_tags_arr is not None and extra_t is not None:
            out_tags = np.concatenate([out_tags_arr, np.asarray(extra_t, dtype=face_tags.dtype)])
        else:
            out_tags = None
    else:
        out_faces, out_colors = out_faces_arr, out_colors_arr
        out_tags = out_tags_arr

    if face_tags is not None:
        return out_verts, out_faces, out_colors, out_aux, len(crossing_idx), out_tags
    return out_verts, out_faces, out_colors, out_aux, len(crossing_idx)


def shape_signed_distance(xy: np.ndarray, width_mm: float, depth_mm: float,
                          shape_mode: str) -> np.ndarray:
    """Return signed distance (>0 inside) for rect, circle, or regular hexagon."""
    cx, cy = 0.5 * width_mm, 0.5 * depth_mm
    dx = xy[:, 0] - cx
    dy = xy[:, 1] - cy
    if shape_mode == "circle":
        radius = 0.5 * min(width_mm, depth_mm) - 0.05
        phi = radius - np.hypot(dx, dy)
    elif shape_mode == "hexagon":
        # Regular pointy-top hexagon inscribed inside width_mm x depth_mm
        # (matches Three.js CylinderGeometry(R, R, h, 6) and MapSelector preview).
        r_in = min(0.5 * width_mm, depth_mm * math.sqrt(3.0) / 4.0) - 0.05
        angles = [math.radians(60 * k) for k in range(6)]
        phi = np.full(len(xy), np.inf, dtype=np.float64)
        for ang in angles:
            d = r_in - (dx * math.cos(ang) + dy * math.sin(ang))
            phi = np.minimum(phi, d)
    else:
        phi = np.minimum(
            np.minimum(xy[:, 0], width_mm - xy[:, 0]),
            np.minimum(xy[:, 1], depth_mm - xy[:, 1]),
        )
    return np.where(np.abs(phi) < 1e-5, -1e-5, phi)


def compact_used_vertices(verts: np.ndarray, faces: np.ndarray):
    used, inv = np.unique(faces.ravel(), return_inverse=True)
    return verts[used], inv.reshape(faces.shape)


def extrude_closed_solid(top_verts: np.ndarray, top_faces: np.ndarray,
                         top_colors: np.ndarray, base_color_idx: int,
                         cx: float, cy: float):
    """Turn a star-shaped open top surface sheet into a closed 2-manifold solid."""
    top_verts, top_faces = compact_used_vertices(top_verts, top_faces)
    half_edges = set()
    for a, b, c in top_faces:
        half_edges.add((int(a), int(b)))
        half_edges.add((int(b), int(c)))
        half_edges.add((int(c), int(a)))
    boundary = [(u, v) for (u, v) in half_edges if (v, u) not in half_edges]
    if not boundary:
        raise RuntimeError("top sheet has no outer boundary")

    b_verts = sorted({u for u, _ in boundary} | {v for _, v in boundary})
    bot_map = {}
    n_top = len(top_verts)
    bot_list = []
    for idx, vid in enumerate(b_verts):
        bot_map[vid] = n_top + idx
        bot_list.append([top_verts[vid, 0], top_verts[vid, 1], 0.0])
    c_bot_idx = n_top + len(b_verts)
    bot_list.append([cx, cy, 0.0])

    all_verts = np.vstack([top_verts, np.asarray(bot_list, dtype=np.float64)])
    wall_faces = []
    for u, v in boundary:
        ub = bot_map[u]
        vb = bot_map[v]
        wall_faces.append((v, u, ub))
        wall_faces.append((v, ub, vb))
        wall_faces.append((vb, ub, c_bot_idx))
    wall_arr = np.asarray(wall_faces, dtype=np.int64)
    wall_cols = np.full(len(wall_arr), base_color_idx, dtype=np.uint8)

    all_faces = np.vstack([top_faces, wall_arr])
    all_colors = np.concatenate([top_colors, wall_cols])
    return all_verts, all_faces, all_colors


_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def _normalize_hex(color: str, fallback: str) -> str:
    m = _HEX_RE.match((color or "").strip())
    if not m:
        return fallback
    raw = m.group(1)
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    return f"#{raw.upper()}"


def sanitize_dem(dem: np.ndarray) -> np.ndarray:
    """Ensure DEM is a finite float32 2D array (replaces NaN/Inf with finite median or 0)."""
    arr = np.asarray(dem, dtype=np.float32)
    if np.isfinite(arr).all():
        return arr
    finite = np.isfinite(arr)
    fill = float(np.median(arr[finite])) if finite.any() else 0.0
    return np.where(finite, arr, fill).astype(np.float32)


def resolve_palette_and_thresholds(dem: np.ndarray, cfg: BuildConfig):
    pal_def = PALETTES.get(cfg.palette_id, PALETTES["clean-3"])
    t_colors = list(pal_def["terrain_colors"])
    if cfg.custom_colors and len(cfg.custom_colors) >= len(t_colors):
        t_colors = [
            (name, _normalize_hex(cfg.custom_colors[i], default_hex))
            for i, (name, default_hex) in enumerate(t_colors)
        ]
    water_col = pal_def["water_color"]
    if cfg.custom_colors and water_col and len(cfg.custom_colors) > len(t_colors):
        water_col = (water_col[0], _normalize_hex(cfg.custom_colors[len(t_colors)], water_col[1]))

    need_t = max(0, len(t_colors) - 1)
    d_min = float(np.nanmin(dem))
    d_max = float(np.nanmax(dem))
    span = max(1.0, d_max - d_min)
    if cfg.thresholds_m is not None and len(cfg.thresholds_m) == need_t and all(
        math.isfinite(float(x)) for x in cfg.thresholds_m
    ):
        thresholds = sorted(float(x) for x in cfg.thresholds_m)
    else:
        fracs = pal_def["fractions"][:need_t]
        thresholds = [round(d_min + f * span, 1) for f in fracs]

    palette = list(t_colors)
    water_slot = None
    if water_col is not None:
        water_slot = len(palette)
        palette.append(water_col)
    base_slot = int(pal_def.get("base_slot", 0))
    return palette, thresholds, water_slot, base_slot


def prepare_water_relief(
    dem: np.ndarray,
    water_bodies: list[WaterBody] | None,
    *,
    smooth_contours: bool = True,
    water_sigma: float = 1.4,
) -> tuple[np.ndarray, list[tuple[WaterBody, np.ndarray, float | None]], list[np.ndarray], list[np.ndarray]]:
    """Compute water shoreline signed fields and flattened/smoothed relief DEM."""
    dem = sanitize_dem(dem)
    rows, cols = dem.shape
    relief_m = dem.astype(np.float64).copy()
    sep_wbs: list[tuple[WaterBody, np.ndarray]] = []
    occupied = np.zeros((rows, cols), dtype=bool)
    for wb in water_bodies or []:
        if wb.mask.shape != (rows, cols):
            continue
        m = wb.mask & ~dilate(occupied, 1)
        if int(m.sum()) < 4:
            continue
        occupied |= m
        sep_wbs.append((wb, m))

    raw_phis: list[np.ndarray] = []
    supports: list[np.ndarray] = []
    any_water_support = np.zeros((rows, cols), dtype=bool)
    occupied_flat = np.zeros((rows, cols), dtype=bool)

    for wb, m in sep_wbs:
        ws = min(water_sigma, 0.8) if int(m.sum()) < 16 else water_sigma
        phi = gaussian_smooth(m.astype(np.float32), ws).astype(np.float64) - 0.5
        phi = np.where(np.abs(phi) < 1e-4, -1e-4, phi)
        if wb.kind == "flat":
            supp = m | (phi >= 0.0)
            if occupied_flat.any():
                guard = dilate(occupied_flat, 1)
                supp = supp & ~guard
                phi = np.where(guard & (phi >= 0.0), -1e-4, phi)
            occupied_flat |= supp
        else:
            supp = (m | (phi >= 0.0)) if smooth_contours else m
        raw_phis.append(phi)
        supports.append(supp)
        any_water_support |= supp

    clean_wbs: list[tuple[WaterBody, np.ndarray, float | None]] = []
    sm_riv: np.ndarray | None = None
    for (wb, m), supp in zip(sep_wbs, supports):
        if wb.kind == "flat":
            lvl = float(wb.level_m) if wb.level_m is not None else float(np.median(dem[m]))
            bank = dilate(supp, 2) & ~any_water_support
            relief_m[bank] = np.maximum(relief_m[bank], lvl)
            relief_m[supp] = lvl
            clean_wbs.append((wb, m, lvl))
        else:
            if sm_riv is None:
                sm_riv = gaussian_smooth(dem.astype(np.float32), 2.5).astype(np.float64)
            relief_m[m] = np.minimum(dem[m], sm_riv[m])
            clean_wbs.append((wb, m, None))

    water_phis = [phi.ravel() for phi in raw_phis]
    return relief_m, clean_wbs, water_phis, supports


def validate_water_flatness(
    verts: np.ndarray,
    faces: np.ndarray,
    face_body_ids: np.ndarray,
    clean_wbs: list[tuple[WaterBody, np.ndarray, float | None]],
    tolerance_mm: float = 0.02,
    expected_body_indices: set[int] | None = None,
) -> dict[str, Any]:
    """Verify every flat water body's faces lie on a horizontal Z plane."""
    bodies: list[dict[str, Any]] = []
    max_tri_span = 0.0
    max_body_span = 0.0
    total_flat_faces = 0
    for i, (wb, _m, lvl) in enumerate(clean_wbs):
        if wb.kind != "flat":
            continue
        face_ids = np.flatnonzero(face_body_ids == i)
        if len(face_ids) == 0:
            if expected_body_indices is not None and i not in expected_body_indices:
                continue
            bodies.append(
                {
                    "name": wb.name,
                    "levelM": round(float(lvl), 2) if lvl is not None else None,
                    "faceCount": 0,
                    "maxTriZSpanMm": 0.0,
                    "bodyZSpanMm": 0.0,
                    "isHorizontal": False,
                }
            )
            continue
        fz = verts[faces[face_ids], 2]
        tri_span = float((fz.max(axis=1) - fz.min(axis=1)).max())
        body_span = float(fz.max() - fz.min())
        is_horizontal = (tri_span <= tolerance_mm) and (body_span <= tolerance_mm)
        max_tri_span = max(max_tri_span, tri_span)
        max_body_span = max(max_body_span, body_span)
        total_flat_faces += int(len(face_ids))
        bodies.append(
            {
                "name": wb.name,
                "levelM": round(float(lvl), 2) if lvl is not None else None,
                "faceCount": int(len(face_ids)),
                "maxTriZSpanMm": round(tri_span, 5),
                "bodyZSpanMm": round(body_span, 5),
                "isHorizontal": bool(is_horizontal),
            }
        )
    passed = all(b["isHorizontal"] for b in bodies) if bodies else True
    return {
        "checked": True,
        "passed": bool(passed),
        "flatWaterCount": len(bodies),
        "flatFaceCount": total_flat_faces,
        "maxTriZSpanMm": round(max_tri_span, 5),
        "maxBodyZSpanMm": round(max_body_span, 5),
        "toleranceMm": float(tolerance_mm),
        "bodies": bodies,
    }


def build_terrain_model(
    dem: np.ndarray,
    cfg: BuildConfig,
    water_bodies: list[WaterBody] | None = None,
    structures_fc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate the closed 2-manifold terrain + water + optional dam/building meshes."""
    dem = sanitize_dem(dem)
    rows, cols = dem.shape
    gw, gh = ground_size_m(cfg.bounds)
    plan_scale = cfg.model_size_mm / max(gw, gh)
    width_mm = gw * plan_scale
    depth_mm = gh * plan_scale
    mm_per_m_v = plan_scale * cfg.z_scale

    palette, thresholds, water_slot, base_slot = resolve_palette_and_thresholds(dem, cfg)
    relief_m, clean_wbs, water_phis, supports = prepare_water_relief(
        dem,
        water_bodies,
        smooth_contours=cfg.smooth_contours,
        water_sigma=cfg.water_sigma,
    )
    min_elev_m = float(np.nanmin(relief_m))
    max_elev_m = float(np.nanmax(relief_m))

    # Build open top sheet vertices (row 0 = north -> y = depth_mm).
    xs = np.linspace(0.0, width_mm, cols)
    ys = np.linspace(depth_mm, 0.0, rows)
    gx_mm, gy_mm = np.meshgrid(xs, ys)
    gz_mm = cfg.base_mm + (relief_m - min_elev_m) * mm_per_m_v
    verts = np.column_stack([gx_mm.ravel(), gy_mm.ravel(), gz_mm.ravel()]).astype(np.float64)

    r_idx = np.arange(rows - 1)[:, None]
    c_idx = np.arange(cols - 1)[None, :]
    tl = (r_idx * cols + c_idx).ravel()
    tr = tl + 1
    bl = tl + cols
    br = bl + 1
    f1 = np.column_stack([tl, bl, tr])
    f2 = np.column_stack([tr, bl, br])
    faces = np.vstack([f1, f2]).astype(np.int64)
    face_colors = np.zeros(len(faces), dtype=np.uint8)
    face_body_ids = np.full(len(faces), -1, dtype=np.int32)

    # Smooth elevation field for crisp, de-jittered band contours (without altering 3D Z).
    sm_elev = gaussian_smooth(dem.astype(np.float32), cfg.elev_sigma).astype(np.float64)
    if cfg.min_island_px > 1 and thresholds:
        for thr in thresholds:
            for comp in components(sm_elev >= thr):
                if len(comp) < cfg.min_island_px:
                    for rr, cc in comp:
                        sm_elev[rr, cc] = thr - 1.0
        sm_elev = gaussian_smooth(sm_elev.astype(np.float32), 0.7).astype(np.float64)

    elev_v = sm_elev.ravel().copy()
    aux = [elev_v] + water_phis
    water_splits = 0
    elev_splits = 0

    if cfg.smooth_contours:
        # 1) Cut water shorelines.
        if water_slot is not None:
            for i, (_wb, _, lvl) in enumerate(clean_wbs):
                z_pin = (cfg.base_mm + (lvl - min_elev_m) * mm_per_m_v) if lvl is not None else None
                active = face_colors == 0
                verts, faces, face_colors, aux, n_cut, face_body_ids = split_top_sheet_by_scalar(
                    verts, faces, face_colors, aux[1 + i], aux,
                    active_mask=active, pos_color=water_slot, neg_color=0,
                    pin_z=z_pin, face_tags=face_body_ids, pos_tag=i,
                )
                water_splits += n_cut

        # 2) Cut elevation band contours on dry triangles.
        for b_idx, thr in enumerate(thresholds):
            scalar_e = aux[0] - float(thr)
            scalar_e = np.where(np.abs(scalar_e) < 1e-4, -1e-4, scalar_e)
            active = face_colors == b_idx
            verts, faces, face_colors, aux, n_cut, face_body_ids = split_top_sheet_by_scalar(
                verts, faces, face_colors, scalar_e, aux,
                active_mask=active, pos_color=b_idx + 1, neg_color=b_idx,
                pin_z=None, face_tags=face_body_ids,
            )
            elev_splits += n_cut
    else:
        # Fast non-split triangle classification (e.g. mono or raw).
        if thresholds:
            ec = aux[0][faces].mean(axis=1)
            for b_idx, thr in enumerate(thresholds):
                face_colors[ec >= thr] = b_idx + 1
        if water_slot is not None:
            for i, (wb, _, _lvl) in enumerate(clean_wbs):
                if wb.kind == "flat":
                    wc = (aux[1 + i][faces] >= 0.0).all(axis=1) & (face_body_ids < 0)
                else:
                    wc = (aux[1 + i][faces].mean(axis=1) > 0.0) & (face_body_ids < 0)
                face_colors[wc] = water_slot
                face_body_ids[wc] = i

    # 3) Optional circle / hexagon outer contour clipping.
    if cfg.shape_mode in ("circle", "hexagon"):
        phi_shape = shape_signed_distance(verts[:, :2], width_mm, depth_mm, cfg.shape_mode)
        verts, faces, face_colors, _, _, face_body_ids = split_top_sheet_by_scalar(
            verts, faces, face_colors, phi_shape, [],
            drop_neg=True, face_tags=face_body_ids,
        )

    # 4) Extrude closed 2-manifold solid.
    top_face_count = len(faces)
    verts, faces, face_colors = extrude_closed_solid(
        verts, faces, face_colors, base_slot, 0.5 * width_mm, 0.5 * depth_mm,
    )

    # Pin every vertex belonging to a flat water body's faces strictly to z_pin.
    for i, (wb, _, lvl) in enumerate(clean_wbs):
        if wb.kind == "flat" and lvl is not None:
            fids = np.flatnonzero(face_body_ids == i)
            if len(fids) > 0:
                z_pin = cfg.base_mm + (lvl - min_elev_m) * mm_per_m_v
                verts[np.unique(faces[fids]), 2] = z_pin

    expected_flat_indices: set[int] = set()
    if water_slot is not None:
        if cfg.shape_mode in ("circle", "hexagon"):
            inside_shape = (
                shape_signed_distance(
                    np.column_stack([gx_mm.ravel(), gy_mm.ravel()]),
                    width_mm,
                    depth_mm,
                    cfg.shape_mode,
                ).reshape(rows, cols)
                >= 0.0
            )
        else:
            inside_shape = np.ones((rows, cols), dtype=bool)
        for i, (wb, _m, _lvl) in enumerate(clean_wbs):
            if wb.kind == "flat" and (supports[i] & inside_shape).any():
                expected_flat_indices.add(i)

    water_validation = validate_water_flatness(
        verts,
        faces[:top_face_count],
        face_body_ids,
        clean_wbs,
        tolerance_mm=0.02,
        expected_body_indices=expected_flat_indices,
    )

    # 5) Optional structures (OSM dams/buildings) clipped to shape_mode.
    structure_count = 0
    if structures_fc and structures_fc.get("features"):
        from satprint.buildings import _prism, _sample, model_projection
        bbox = BBox(cfg.bounds[1], cfg.bounds[0], cfg.bounds[3], cfg.bounds[2])
        to_model = model_projection(bbox, width_mm, depth_mm)
        relief_mm_rel = (relief_m - min_elev_m) * mm_per_m_v
        struct_col = max(0, len(palette) - (2 if water_slot is not None else 1))
        extra_v, extra_f, extra_c = [], [], []
        v_off = len(verts)
        # Clip polygon in model space
        if cfg.shape_mode == "circle":
            from shapely.geometry import Point
            clip_poly = Point(0.5 * width_mm, 0.5 * depth_mm).buffer(
                0.5 * min(width_mm, depth_mm) - 0.15)
        elif cfg.shape_mode == "hexagon":
            r_out = min(width_mm / math.sqrt(3.0), depth_mm / 2.0) - 0.15
            cx, cy = 0.5 * width_mm, 0.5 * depth_mm
            clip_poly = Polygon([
                (cx + r_out * math.cos(math.radians(90 + 60 * k)),
                 cy + r_out * math.sin(math.radians(90 + 60 * k)))
                for k in range(6)
            ])
        else:
            clip_poly = box(0.15, 0.15, width_mm - 0.15, depth_mm - 0.15)

        for feat in structures_fc["features"]:
            try:
                g = shapely.make_valid(shape(feat["geometry"]))
                if g.is_empty:
                    continue
                pm = shapely.intersection(shapely.transform(g, to_model), clip_poly)
                polys = list(pm.geoms) if pm.geom_type == "MultiPolygon" else ([pm] if pm.geom_type == "Polygon" else [])
                for poly in polys:
                    if poly.area < 0.04:
                        continue
                    ring = np.asarray(poly.exterior.coords)
                    rg = _sample(relief_mm_rel.astype(np.float32), width_mm, depth_mm, ring)
                    z_bot = max(0.5, cfg.base_mm + float(rg.min()) - 0.3)
                    h_m = float(feat.get("properties", {}).get("height_m", 10.0))
                    z_top = cfg.base_mm + float(rg.max()) + max(0.6, min(3.5, h_m * mm_per_m_v * 3.0))
                    prism = _prism(poly.simplify(0.04, preserve_topology=True), z_bot, z_top)
                    if prism is None:
                        continue
                    pv, pr, pw = prism
                    pf = np.vstack([pr, pw])
                    extra_v.append(pv.astype(np.float64))
                    extra_f.append(pf.astype(np.int64) + v_off)
                    extra_c.append(np.full(len(pf), struct_col, dtype=np.uint8))
                    v_off += len(pv)
                    structure_count += 1
            except Exception:
                continue
        if extra_v:
            verts = np.vstack([verts] + extra_v)
            faces = np.vstack([faces] + extra_f)
            face_colors = np.concatenate([face_colors] + extra_c)

    # 5b) Optional peripheral info ring collar + glyphs.
    base_ring_meta = None
    if cfg.base_ring is not None and cfg.base_ring.enabled:
        ring_cfg = cfg.base_ring.clamped()
        ring_slot = len(palette)
        palette.append(("Base_Ring", _normalize_hex(ring_cfg.ring_color, "#2B3138")))
        text_slot = len(palette)
        palette.append(("Base_Ring_Text", _normalize_hex(ring_cfg.text_color, "#E6ECEA")))
        rv, rf, rc, base_ring_meta = build_base_ring_meshes(
            width_mm=width_mm,
            depth_mm=depth_mm,
            shape_mode=cfg.shape_mode,
            bounds=cfg.bounds,
            ground_width_m=gw,
            ground_height_m=gh,
            cfg=ring_cfg,
            ring_slot=ring_slot,
            text_slot=text_slot,
            v_offset=len(verts),
        )
        if len(rv):
            verts = np.vstack([verts, rv])
            faces = np.vstack([faces, rf])
            face_colors = np.concatenate([face_colors, rc])

    # 6) Compact palette so no unused Bambu color slots remain.
    used_slots = sorted(set(int(c) for c in np.unique(face_colors)))
    slot_remap = {old: new for new, old in enumerate(used_slots)}
    compact_palette = [palette[old] for old in used_slots]
    remap_arr = np.zeros(len(palette), dtype=np.uint8)
    for old, new in slot_remap.items():
        remap_arr[old] = new
    face_colors = remap_arr[face_colors]

    meta_out: dict[str, Any] = {
        "width_mm": round(width_mm, 3),
        "depth_mm": round(depth_mm, 3),
        "height_mm": round(float(verts[:, 2].max()), 3),
        "min_elev_m": round(min_elev_m, 2),
        "max_elev_m": round(max_elev_m, 2),
        "top_face_count": int(top_face_count),
        "ground_width_m": round(gw, 1),
        "ground_height_m": round(gh, 1),
        "triangles": int(len(faces)),
        "vertices": int(len(verts)),
        "water_bodies": len(clean_wbs),
        "structures": structure_count,
        "water_splits": int(water_splits),
        "elev_splits": int(elev_splits),
        "water_validation": water_validation,
    }
    if base_ring_meta is not None:
        meta_out["base_ring"] = base_ring_meta

    return {
        "vertices": verts.astype(np.float32),
        "faces": faces.astype(np.int64),
        "colors": face_colors.astype(np.uint8),
        "palette": compact_palette,
        "thresholds_m": thresholds,
        "meta": meta_out,
    }


def check_manifold(faces: np.ndarray) -> tuple[int, int]:
    half = collections.Counter()
    undir = collections.Counter()
    for a, b, c in faces:
        ai, bi, ci = int(a), int(b), int(c)
        for x, y in ((ai, bi), (bi, ci), (ci, ai)):
            half[(x, y)] += 1
            undir[(min(x, y), max(x, y))] += 1
    bad_e = sum(1 for v in undir.values() if v != 2)
    bad_h = sum(1 for v in half.values() if v != 1)
    return bad_e, bad_h


def _fnum(x: float) -> str:
    s = f"{x:.5f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def export_3mf_bytes(model: dict[str, Any], title: str = "EarthPrinter_3D") -> bytes:
    verts = model["vertices"]
    faces = model["faces"]
    colors = model["colors"]
    palette = model["palette"]
    min_x, max_x = float(verts[:, 0].min()), float(verts[:, 0].max())
    min_y, max_y = float(verts[:, 1].min()), float(verts[:, 1].max())
    tx = 128.0 - 0.5 * (min_x + max_x)
    ty = 128.0 - 0.5 * (min_y + max_y)
    transform = f"1 0 0 0 1 0 0 0 1 {tx:.4f} {ty:.4f} 0"
    xml_title = html.escape((title or "EarthPrinter_3D").strip() or "EarthPrinter_3D", quote=True)

    bases = "\n".join(
        f'      <base name="{html.escape(str(n), quote=True)}" displaycolor="{_normalize_hex(h, "#808080")}FF"/>'
        for n, h in palette
    )
    groups = "\n".join(
        f'      <m:color color="{_normalize_hex(h, "#808080")}FF"/>'
        for _, h in palette
    )
    v_lines = [f'          <vertex x="{_fnum(float(x))}" y="{_fnum(float(y))}" z="{_fnum(float(z))}"/>'
               for x, y, z in verts]
    t_lines = [f'          <triangle v1="{int(a)}" v2="{int(b)}" v3="{int(c)}" p1="{int(ci)}" p2="{int(ci)}" p3="{int(ci)}"/>'
               for (a, b, c), ci in zip(faces, colors)]

    xml = "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">',
        '  <metadata name="Application">satprint</metadata>',
        f'  <metadata name="Title">{xml_title}</metadata>',
        '  <resources>',
        '    <basematerials id="1">',
        bases,
        '    </basematerials>',
        '    <m:colorgroup id="2">',
        groups,
        '    </m:colorgroup>',
        f'    <object id="3" type="model" name="{xml_title}" pid="2">',
        '      <mesh>',
        '        <vertices>',
        *v_lines,
        '        </vertices>',
        '        <triangles>',
        *t_lines,
        '        </triangles>',
        '      </mesh>',
        '    </object>',
        '  </resources>',
        '  <build>',
        f'    <item objectid="3" transform="{transform}"/>',
        '  </build>',
        '</model>',
        '',
    ])
    ct = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        '</Types>\n'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in (("[Content_Types].xml", ct), ("_rels/.rels", rels), ("3D/3dmodel.model", xml)):
            zi = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, content)
    return buf.getvalue()


def export_stl_bytes(model: dict[str, Any], title: str = "EarthPrinter_3D") -> bytes:
    verts = model["vertices"].astype(np.float32)
    faces = model["faces"]
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(lens, 1e-12)).astype(np.float32)

    rec = np.empty(len(faces), dtype=[
        ("n", "<f4", 3), ("v0", "<f4", 3), ("v1", "<f4", 3), ("v2", "<f4", 3), ("attr", "<u2"),
    ])
    rec["n"] = normals
    rec["v0"] = v0
    rec["v1"] = v1
    rec["v2"] = v2
    rec["attr"] = 0
    header = f"earth-printer {title}".encode("ascii", "ignore")[:80].ljust(80, b" ")
    return header + struct.pack("<I", len(faces)) + rec.tobytes()


def export_glb_bytes(model: dict[str, Any], texture_jpeg: bytes | None = None) -> bytes:
    """Export a meter-unit GLB, using palette colors or an embedded satellite JPEG."""
    verts = model["vertices"].astype(np.float32)
    faces = model["faces"]

    def hex_to_linear(hx: str):
        hx = hx.lstrip("#")
        rgb = [int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]

    if texture_jpeg is None:
        colors = model["colors"]
        palette = model["palette"]

        # Convert to glTF Y-up meters: x_m = x/1000, y_m = z/1000, z_m = -y/1000.
        pos = verts[faces.ravel()].copy()
        pos_gltf = np.column_stack([pos[:, 0], pos[:, 2], -pos[:, 1]]).astype(np.float32) / 1000.0
        v0 = pos_gltf[0::3]
        v1 = pos_gltf[1::3]
        v2 = pos_gltf[2::3]
        fn = np.cross(v1 - v0, v2 - v0)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        normals = np.repeat(fn, 3, axis=0).astype(np.float32)

        pal_lin = np.array([hex_to_linear(h) for _, h in palette], dtype=np.float32)
        tri_rgb = pal_lin[colors]
        vert_rgb = np.repeat(tri_rgb, 3, axis=0).astype(np.float32)

        pos_b = pos_gltf.tobytes()
        nrm_b = normals.tobytes()
        col_b = vert_rgb.tobytes()
        bin_blob = pos_b + nrm_b + col_b
        while len(bin_blob) % 4 != 0:
            bin_blob += b"\x00"

        n_v = len(pos_gltf)
        pmin = pos_gltf.min(axis=0).tolist()
        pmax = pos_gltf.max(axis=0).tolist()
        gltf = {
            "asset": {"version": "2.0", "generator": "earth-printer-engine"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": "EarthPrinter"}],
            "meshes": [{
                "primitives": [{
                    "attributes": {"POSITION": 0, "NORMAL": 1, "COLOR_0": 2},
                    "material": 0,
                }],
            }],
            "materials": [{"pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.92}}],
            "buffers": [{"byteLength": len(bin_blob)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b), "target": 34962},
                {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(nrm_b), "target": 34962},
                {"buffer": 0, "byteOffset": len(pos_b) + len(nrm_b), "byteLength": len(col_b), "target": 34962},
            ],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": n_v, "type": "VEC3", "min": pmin, "max": pmax},
                {"bufferView": 1, "componentType": 5126, "count": n_v, "type": "VEC3"},
                {"bufferView": 2, "componentType": 5126, "count": n_v, "type": "VEC3"},
            ],
        }
        json_b = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        while len(json_b) % 4 != 0:
            json_b += b" "

        total_len = 12 + 8 + len(json_b) + 8 + len(bin_blob)
        header = struct.pack("<III", 0x46546C67, 2, total_len)
        c0 = struct.pack("<II", len(json_b), 0x4E4F534A) + json_b
        c1 = struct.pack("<II", len(bin_blob), 0x004E4942) + bin_blob
        return header + c0 + c1

    texture_jpeg = bytes(texture_jpeg)
    if not texture_jpeg:
        raise ValueError("texture_jpeg must contain JPEG bytes")
    meta = model.get("meta", {})
    width_mm = float(meta["width_mm"])
    depth_mm = float(meta["depth_mm"])
    top_count = meta.get("top_face_count")
    if top_count is None:
        # Older model dictionaries can still be exported: top-facing terrain
        # triangles have an upward normal in model-space coordinates.
        tri = verts[faces]
        fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        top_mask = fn[:, 2] > 1e-10
    else:
        top_count = max(0, min(len(faces), int(top_count)))
        top_mask = np.arange(len(faces)) < top_count

    def geometry_for(face_ids: np.ndarray, with_uv: bool):
        pos = verts[faces[face_ids].ravel()].copy()
        pos_gltf = np.column_stack([pos[:, 0], pos[:, 2], -pos[:, 1]]).astype(np.float32) / 1000.0
        v0, v1, v2 = pos_gltf[0::3], pos_gltf[1::3], pos_gltf[2::3]
        fn = np.cross(v1 - v0, v2 - v0)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        normals = np.repeat(fn, 3, axis=0).astype(np.float32)
        uvs = None
        if with_uv:
            uvs = np.column_stack([
                np.clip(pos[:, 0] / width_mm, 0.0, 1.0),
                np.clip(1.0 - pos[:, 1] / depth_mm, 0.0, 1.0),
            ]).astype(np.float32)
        return pos_gltf, normals, uvs

    blob = bytearray()
    buffer_views = []
    accessors = []

    def add_view(data: bytes, target: int | None = None) -> int:
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(data)
        view = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        buffer_views.append(view)
        return len(buffer_views) - 1

    def add_accessor(data: np.ndarray, value_type: str, *, bounds: bool = False) -> int:
        view = add_view(data.tobytes(), 34962)
        accessor = {
            "bufferView": view,
            "componentType": 5126,
            "count": len(data),
            "type": value_type,
        }
        if bounds:
            accessor["min"] = data.min(axis=0).tolist()
            accessor["max"] = data.max(axis=0).tolist()
        accessors.append(accessor)
        return len(accessors) - 1

    primitives = []
    top_ids = np.flatnonzero(top_mask)
    if len(top_ids):
        top_pos, top_normals, top_uvs = geometry_for(top_ids, True)
        attributes = {
            "POSITION": add_accessor(top_pos, "VEC3", bounds=True),
            "NORMAL": add_accessor(top_normals, "VEC3"),
            "TEXCOORD_0": add_accessor(top_uvs, "VEC2"),
        }
        primitives.append({"attributes": attributes, "material": 0, "mode": 4})

    materials = [
        {
            "name": "satellite-terrain",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": 0, "texCoord": 0},
                "metallicFactor": 0.0,
                "roughnessFactor": 0.92,
            },
        },
    ]

    side_ids = np.flatnonzero(~top_mask)
    if len(side_ids):
        has_base_ring = bool(meta.get("base_ring"))
        colors_arr = model.get("colors")
        palette_arr = model.get("palette") or []
        if has_base_ring and colors_arr is not None and palette_arr:
            side_cols = colors_arr[side_ids]
            for slot_idx in sorted(set(int(c) for c in np.unique(side_cols))):
                sub_ids = side_ids[side_cols == slot_idx]
                if not len(sub_ids):
                    continue
                sub_pos, sub_normals, _ = geometry_for(sub_ids, False)
                attributes = {
                    "POSITION": add_accessor(sub_pos, "VEC3", bounds=True),
                    "NORMAL": add_accessor(sub_normals, "VEC3"),
                }
                if 0 <= slot_idx < len(palette_arr):
                    mat_name, mat_hex = palette_arr[slot_idx]
                else:
                    mat_name, mat_hex = "dark-slate-skirt", "#353B44"
                mat_idx = len(materials)
                materials.append(
                    {
                        "name": str(mat_name),
                        "pbrMetallicRoughness": {
                            "baseColorFactor": [*hex_to_linear(_normalize_hex(str(mat_hex), "#353B44")), 1.0],
                            "metallicFactor": 0.0,
                            "roughnessFactor": 0.92,
                        },
                    }
                )
                primitives.append({"attributes": attributes, "material": mat_idx, "mode": 4})
        else:
            side_pos, side_normals, _ = geometry_for(side_ids, False)
            attributes = {
                "POSITION": add_accessor(side_pos, "VEC3", bounds=True),
                "NORMAL": add_accessor(side_normals, "VEC3"),
            }
            mat_idx = len(materials)
            materials.append(
                {
                    "name": "dark-slate-skirt",
                    "pbrMetallicRoughness": {
                        "baseColorFactor": [*hex_to_linear("#353B44"), 1.0],
                        "metallicFactor": 0.0,
                        "roughnessFactor": 0.92,
                    },
                }
            )
            primitives.append({"attributes": attributes, "material": mat_idx, "mode": 4})

    image_view = add_view(texture_jpeg)
    while len(blob) % 4:
        blob.append(0)
    bin_blob = bytes(blob)
    gltf = {
        "asset": {"version": "2.0", "generator": "earth-printer-engine"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "EarthPrinter"}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "samplers": [{"magFilter": 9729, "minFilter": 9729, "wrapS": 33071, "wrapT": 33071}],
        "textures": [{"sampler": 0, "source": 0}],
        "images": [{"mimeType": "image/jpeg", "bufferView": image_view}],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    json_b = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_b) % 4:
        json_b += b" "

    total_len = 12 + 8 + len(json_b) + 8 + len(bin_blob)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    c0 = struct.pack("<II", len(json_b), 0x4E4F534A) + json_b
    c1 = struct.pack("<II", len(bin_blob), 0x004E4942) + bin_blob
    return header + c0 + c1
