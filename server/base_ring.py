#!/usr/bin/env python3
"""Parametric peripheral info ring geometry for 3D-printable terrain bases.

Supports ``rect`` (including 4:3), ``circle``, and pointy-top ``hexagon``
footprints across three relief styles (``raised``, ``engraved``, ``flat``),
producing strictly closed 2-manifold triangle meshes in model-space mm.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath, text_to_path
from shapely import affinity
from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

_FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


@dataclass
class BaseRingConfig:
    enabled: bool = False
    width_mm: float = 10.0
    height_mm: float = 5.0
    text_height_mm: float = 0.6
    style: str = "raised"  # "raised" | "engraved" | "flat"
    show_coords: bool = True
    show_scale: bool = True
    show_south: bool = True
    custom_label: str = ""
    ring_color: str = "#2B3138"
    text_color: str = "#E6ECEA"

    def clamped(self) -> "BaseRingConfig":
        style = (self.style or "raised").strip().lower()
        if style not in ("raised", "engraved", "flat"):
            style = "raised"
        return BaseRingConfig(
            enabled=bool(self.enabled),
            width_mm=max(6.0, min(24.0, float(self.width_mm))),
            height_mm=max(2.0, min(15.0, float(self.height_mm))),
            text_height_mm=max(0.3, min(1.5, float(self.text_height_mm))),
            style=style,
            show_coords=bool(self.show_coords),
            show_scale=bool(self.show_scale),
            show_south=bool(self.show_south),
            custom_label=(self.custom_label or "").strip()[:24],
            ring_color=self.ring_color or "#2B3138",
            text_color=self.text_color or "#E6ECEA",
        )


@functools.lru_cache(maxsize=4)
def _load_font_properties() -> FontProperties:
    for p in _FONT_CANDIDATES:
        if Path(p).is_file():
            return FontProperties(fname=p)
    return FontProperties(family="DejaVu Sans")


def _extract_polygons(geom: BaseGeometry | None, min_area: float = 1e-4) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area >= min_area else []
    if hasattr(geom, "geoms"):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_extract_polygons(g, min_area=min_area))
        return out
    return []


def _clean_geom(geom: BaseGeometry | None) -> BaseGeometry:
    if geom is None or geom.is_empty:
        return Polygon()
    if not geom.is_valid:
        geom = shapely.make_valid(geom)
    polys = _extract_polygons(geom, min_area=1e-5)
    if not polys:
        return Polygon()
    return unary_union(polys)


def _dedupe_ring_coords(coords: np.ndarray, tol: float = 1e-5) -> np.ndarray:
    pts = np.asarray(coords, dtype=np.float64)
    if len(pts) < 4:
        return pts
    pts = pts[:-1]  # strip closing point
    kept: list[np.ndarray] = []
    for p in pts:
        if not kept or float(np.hypot(p[0] - kept[-1][0], p[1] - kept[-1][1])) > tol:
            kept.append(p)
    if len(kept) >= 2 and float(np.hypot(kept[0][0] - kept[-1][0], kept[0][1] - kept[-1][1])) <= tol:
        kept.pop()
    if len(kept) < 3:
        return np.empty((0, 2), dtype=np.float64)
    arr = np.vstack(kept)
    return arr


def _extrude_single_polygon(
    poly: Polygon, z_bottom: float, z_top: float, _depth: int = 0
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Extrude one clean Polygon into one or more closed 2-manifold prisms."""
    if poly.is_empty or poly.area < 1e-4 or z_top <= z_bottom + 1e-6:
        return []
    if not poly.is_valid:
        poly = shapely.make_valid(poly)
        subs = _extract_polygons(poly)
        if len(subs) != 1 or subs[0] is not poly:
            out = []
            for sp in subs:
                out.extend(_extrude_single_polygon(sp, z_bottom, z_top, _depth + 1))
            return out

    poly = orient(poly, sign=1.0)
    ext_pts = _dedupe_ring_coords(np.asarray(poly.exterior.coords))
    if len(ext_pts) < 3:
        return []
    hole_pts_list = []
    for hole in poly.interiors:
        hp = _dedupe_ring_coords(np.asarray(hole.coords))
        if len(hp) >= 3:
            hole_pts_list.append(hp)
    clean_poly = orient(Polygon(ext_pts, hole_pts_list), sign=1.0)
    if not clean_poly.is_valid or clean_poly.area < 1e-4:
        if _depth < 2:
            fixed = _clean_geom(clean_poly.buffer(0))
            out = []
            for sp in _extract_polygons(fixed):
                out.extend(_extrude_single_polygon(sp, z_bottom, z_top, _depth + 1))
            return out
        return []

    rings = [np.asarray(clean_poly.exterior.coords)[:-1]] + [
        np.asarray(r.coords)[:-1] for r in clean_poly.interiors
    ]
    ring_xy = np.vstack(rings)
    n = ring_xy.shape[0]
    index = {(float(x), float(y)): i for i, (x, y) in enumerate(ring_xy)}
    if len(index) != n:
        if _depth < 2:
            # Split pinched vertices cleanly with a microscopic inward/outward pass.
            split_geom = _clean_geom(clean_poly.buffer(-2e-3))
            out = []
            for sp in _extract_polygons(split_geom):
                out.extend(_extrude_single_polygon(sp, z_bottom, z_top, _depth + 1))
            return out
        return []

    roof: list[list[int]] = []
    try:
        cdt = shapely.constrained_delaunay_triangles(clean_poly)
    except Exception:
        cdt = None
    if cdt is None or cdt.is_empty:
        return []

    failed_lookup = False
    for tri in cdt.geoms:
        pts = np.asarray(tri.exterior.coords)[:3]
        if len(pts) < 3:
            continue
        try:
            ids = [index[(float(x), float(y))] for x, y in pts]
        except KeyError:
            failed_lookup = True
            break
        if len({ids[0], ids[1], ids[2]}) < 3:
            continue
        a, b, c = pts
        if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) < 0:
            ids = [ids[0], ids[2], ids[1]]
        roof.append(ids)

    if failed_lookup or not roof:
        if _depth < 2:
            snapped = _clean_geom(shapely.set_precision(clean_poly, 1e-4))
            out = []
            for sp in _extract_polygons(snapped):
                out.extend(_extrude_single_polygon(sp, z_bottom, z_top, _depth + 1))
            return out
        return []

    roof_f = np.asarray(roof, dtype=np.int64)
    walls = []
    start = 0
    for ring in rings:
        k = ring.shape[0]
        t0 = start + np.arange(k)
        t1 = start + (np.arange(k) + 1) % k
        b0, b1 = t0 + n, t1 + n
        walls.append(np.column_stack([b0, b1, t1]))
        walls.append(np.column_stack([b0, t1, t0]))
        start += k
    floor = roof_f[:, ::-1] + n
    verts = np.vstack([
        np.column_stack([ring_xy, np.full(n, z_top, dtype=np.float64)]),
        np.column_stack([ring_xy, np.full(n, z_bottom, dtype=np.float64)]),
    ])
    return [(verts, roof_f, np.vstack(walls + [floor]))]


def _extrude_geom(
    geom: BaseGeometry, z_bottom: float, z_top: float
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    prisms: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for poly in _extract_polygons(_clean_geom(geom)):
        prisms.extend(_extrude_single_polygon(poly, z_bottom, z_top))
    return prisms


# ---------------------------------------------------------------------------
# Font / glyph extraction with even-odd hole reconstruction
# ---------------------------------------------------------------------------
def _char_glyph(ch: str, font_size: float, prop: FontProperties) -> tuple[BaseGeometry | None, float]:
    """Return ``(even_odd_polygon_or_None, advance_width_mm)`` at origin (0, 0)."""
    base_pt = max(float(prop.get_size_in_points()), 1e-6)
    scale = font_size / base_pt
    try:
        w_raw, _, _ = text_to_path.get_text_width_height_descent(ch, prop, False)
        advance = float(w_raw) * scale
    except Exception:
        advance = 0.55 * font_size

    if not ch.strip():
        return None, max(advance, 0.30 * font_size)

    try:
        tp = TextPath((0.0, 0.0), ch, size=font_size, prop=prop)
        raw_rings = tp.to_polygons(closed_only=True)
    except Exception:
        return None, max(advance, 0.30 * font_size)

    ring_polys: list[BaseGeometry] = []
    for raw in raw_rings:
        if len(raw) < 3:
            continue
        p = shapely.make_valid(Polygon(raw))
        for sub in _extract_polygons(p, min_area=1e-6):
            ring_polys.append(sub)

    if not ring_polys:
        return None, max(advance, 0.30 * font_size)

    even_odd = functools.reduce(lambda a, b: a.symmetric_difference(b), ring_polys)
    even_odd = _clean_geom(even_odd)
    if even_odd.is_empty:
        return None, max(advance, 0.30 * font_size)
    return even_odd, max(advance, 0.22 * font_size)


def _layout_straight_text(
    text: str, font_size: float, prop: FontProperties
) -> tuple[BaseGeometry, float, float]:
    """Build a horizontally centered, y-centered glyph geometry for ``text``."""
    glyphs: list[BaseGeometry] = []
    cursor = 0.0
    tracking = 0.04 * font_size
    for ch in text:
        g, adv = _char_glyph(ch, font_size, prop)
        if g is not None:
            glyphs.append(affinity.translate(g, xoff=cursor, yoff=0.0))
        cursor += adv + tracking
    if not glyphs:
        return Polygon(), 0.0, 0.0
    merged = _clean_geom(unary_union(glyphs))
    if merged.is_empty:
        return Polygon(), 0.0, 0.0
    minx, miny, maxx, maxy = merged.bounds
    centered = affinity.translate(merged, xoff=-0.5 * (minx + maxx), yoff=-0.5 * (miny + maxy))
    return centered, float(maxx - minx), float(maxy - miny)


def _layout_arc_text(
    text: str,
    cx: float,
    cy: float,
    radius: float,
    center_angle_deg: float,
    font_size: float,
    prop: FontProperties,
    *,
    top_arc: bool,
    max_arc_angle_deg: float = 110.0,
) -> BaseGeometry:
    """Place glyphs along a circular arc centered at ``center_angle_deg``.

    * ``top_arc=True``: reads left-to-right clockwise around the upper rim
      (90 deg is North), upright facing outward.
    * ``top_arc=False``: reads left-to-right counter-clockwise around the lower
      rim (-90 deg is South), upright facing inward toward center so it reads
      right-side up from the South side.
    """
    items: list[tuple[BaseGeometry | None, float]] = []
    tracking = 0.05 * font_size
    total_w = 0.0
    for ch in text:
        g, adv = _char_glyph(ch, font_size, prop)
        items.append((g, adv))
        total_w += adv + tracking
    if total_w <= 1e-6:
        return Polygon()
    total_w -= tracking

    # Shrink proportionally if angular span exceeds max_arc_angle_deg.
    total_deg = math.degrees(total_w / max(radius, 1e-3))
    scale = 1.0
    if total_deg > max_arc_angle_deg:
        scale = max_arc_angle_deg / total_deg
        total_w *= scale

    placed: list[BaseGeometry] = []
    # Vertical centering adjustment for glyph cap height (~0.35 * font_size * scale).
    v_shift = -0.35 * font_size * scale
    offset = -0.5 * total_w
    for g, adv in items:
        step = adv * scale
        mid_s = offset + 0.5 * step
        d_ang = math.degrees(mid_s / max(radius, 1e-3))
        if top_arc:
            theta = center_angle_deg - d_ang
            rot_deg = theta - 90.0
        else:
            theta = center_angle_deg + d_ang
            rot_deg = theta + 90.0
        if g is not None:
            gs = affinity.scale(g, xfact=scale, yfact=scale, origin=(0.0, 0.0)) if scale != 1.0 else g
            minx, _, maxx, _ = gs.bounds
            gx = affinity.translate(gs, xoff=-0.5 * (minx + maxx), yoff=v_shift)
            gr = affinity.rotate(gx, rot_deg, origin=(0.0, 0.0))
            px = cx + radius * math.cos(math.radians(theta))
            py = cy + radius * math.sin(math.radians(theta))
            placed.append(affinity.translate(gr, xoff=px, yoff=py))
        offset += step + tracking * scale

    if not placed:
        return Polygon()
    return _clean_geom(unary_union(placed))


# ---------------------------------------------------------------------------
# Graphics primitives (South pointer, scale bar) & info text formatting
# ---------------------------------------------------------------------------
def _south_pointer_triangle(cx: float, cy: float, size: float) -> Polygon:
    """Isosceles triangle pointing strictly South (-Y)."""
    hw = 0.48 * size
    hh = 0.52 * size
    return Polygon([
        (cx - hw, cy + hh),
        (cx + hw, cy + hh),
        (cx, cy - hh),
    ])


def _scale_bar_geom(cx: float, cy: float, bar_len: float, thickness: float) -> BaseGeometry:
    """Simple |━━━| scale bar centered at (cx, cy)."""
    t = max(0.32, thickness)
    tick_h = 2.6 * t
    bar = box(cx - 0.5 * bar_len, cy - 0.5 * t, cx + 0.5 * bar_len, cy + 0.5 * t)
    left_tick = box(cx - 0.5 * bar_len - 0.5 * t, cy - 0.5 * tick_h, cx - 0.5 * bar_len + 0.5 * t, cy + 0.5 * tick_h)
    right_tick = box(cx + 0.5 * bar_len - 0.5 * t, cy - 0.5 * tick_h, cx + 0.5 * bar_len + 0.5 * t, cy + 0.5 * tick_h)
    return unary_union([bar, left_tick, right_tick])


def _arc_scale_bar_geom(
    cx: float,
    cy: float,
    radius: float,
    center_angle_deg: float,
    arc_len: float,
    thickness: float,
) -> BaseGeometry:
    half_deg = math.degrees((0.5 * arc_len) / max(radius, 1e-3))
    n_seg = 12
    t = max(0.32, thickness)
    outer_pts = []
    inner_pts = []
    for i in range(n_seg + 1):
        ang = math.radians(center_angle_deg - half_deg + (2.0 * half_deg * i / n_seg))
        ca, sa = math.cos(ang), math.sin(ang)
        outer_pts.append((cx + (radius + 0.5 * t) * ca, cy + (radius + 0.5 * t) * sa))
        inner_pts.append((cx + (radius - 0.5 * t) * ca, cy + (radius - 0.5 * t) * sa))
    bar = Polygon(outer_pts + list(reversed(inner_pts)))
    tick_h = 2.6 * t
    ticks = [bar]
    for sgn in (-1.0, 1.0):
        ang = math.radians(center_angle_deg + sgn * half_deg)
        tx = cx + radius * math.cos(ang)
        ty = cy + radius * math.sin(ang)
        tk = box(-0.5 * t, -0.5 * tick_h, 0.5 * t, 0.5 * tick_h)
        ticks.append(affinity.translate(affinity.rotate(tk, math.degrees(ang) + 90.0, origin=(0.0, 0.0)), xoff=tx, yoff=ty))
    return _clean_geom(unary_union(ticks))


def format_ring_labels(
    bounds: tuple[float, float, float, float],
    width_mm: float,
    ground_width_m: float,
    ground_height_m: float,
    cfg: BaseRingConfig,
    depth_mm: float | None = None,
) -> dict[str, str]:
    w, s, e, n = bounds
    c_lon = 0.5 * (w + e)
    c_lat = 0.5 * (s + n)
    lat_hem = "N" if c_lat >= 0 else "S"
    lon_hem = "E" if c_lon >= 0 else "W"
    coords = f"{abs(c_lat):.3f}°{lat_hem} {abs(c_lon):.3f}°{lon_hem}"

    max_ground_m = max(ground_width_m, ground_height_m)
    max_model_mm = max(width_mm, depth_mm if depth_mm is not None else width_mm)
    ratio = max(1, int(round((max_ground_m * 1000.0) / max(max_model_mm, 1e-6))))
    if ratio >= 1000:
        ratio = int(round(ratio / 100.0) * 100)
    span_km = max_ground_m / 1000.0
    scale = f"{span_km:.1f}km · 1:{ratio:,}"
    return {
        "coords": coords if cfg.show_coords else "",
        "scale": scale if cfg.show_scale else "",
        "south": "南 S" if cfg.show_south else "",
        "custom": cfg.custom_label.strip()[:24],
    }


# ---------------------------------------------------------------------------
# Ring collar geometry + layout per shape
# ---------------------------------------------------------------------------
def build_ring_footprint(
    width_mm: float, depth_mm: float, shape_mode: str, ring_width_mm: float
) -> tuple[Polygon, dict[str, float]]:
    """Build 2D collar polygon ``ring_2d`` with 0.15 mm inner overlap."""
    cx, cy = 0.5 * width_mm, 0.5 * depth_mm
    w = ring_width_mm
    if shape_mode == "circle":
        r_model = 0.5 * min(width_mm, depth_mm) - 0.05
        outer = Point(cx, cy).buffer(r_model + w, quad_segs=64)
        inner = Point(cx, cy).buffer(max(1.0, r_model - 0.15), quad_segs=64)
        return outer.difference(inner), {"cx": cx, "cy": cy, "r_in": r_model, "r_mid": r_model + 0.5 * w}

    if shape_mode == "hexagon":
        r_in = min(0.5 * width_mm, depth_mm * math.sqrt(3.0) / 4.0) - 0.05
        r_circ_out = (r_in + w) * 2.0 / math.sqrt(3.0)
        r_circ_in = max(1.0, r_in - 0.15) * 2.0 / math.sqrt(3.0)
        outer = Polygon([
            (cx + r_circ_out * math.cos(math.radians(90 + 60 * k)),
             cy + r_circ_out * math.sin(math.radians(90 + 60 * k)))
            for k in range(6)
        ])
        inner = Polygon([
            (cx + r_circ_in * math.cos(math.radians(90 + 60 * k)),
             cy + r_circ_in * math.sin(math.radians(90 + 60 * k)))
            for k in range(6)
        ])
        return outer.difference(inner), {"cx": cx, "cy": cy, "r_in": r_in, "r_mid": r_in + 0.5 * w}

    # rect / rect43
    outer = box(-w, -w, width_mm + w, depth_mm + w)
    inner = box(0.15, 0.15, width_mm - 0.15, depth_mm - 0.15)
    return outer.difference(inner), {"cx": cx, "cy": cy}


def _place_straight_item(
    text: str,
    x: float,
    y: float,
    angle_deg: float,
    max_len: float,
    max_h: float,
    prop: FontProperties,
    *,
    prefix_geom: BaseGeometry | None = None,
    suffix_geom: BaseGeometry | None = None,
    gap: float = 1.2,
) -> BaseGeometry:
    font_size = min(max_h * 1.15, 5.2)
    t_geom, tw, th = _layout_straight_text(text, font_size, prop) if text else (Polygon(), 0.0, 0.0)
    parts: list[BaseGeometry] = []
    # Combine optional graphic primitives in local horizontal coords before fitting.
    if prefix_geom is not None and not prefix_geom.is_empty:
        pminx, pminy, pmaxx, pmaxy = prefix_geom.bounds
        pw = pmaxx - pminx
        p_norm = affinity.translate(prefix_geom, xoff=-0.5 * (pminx + pmaxx), yoff=-0.5 * (pminy + pmaxy))
        if not t_geom.is_empty:
            total = pw + gap + tw
            parts.append(affinity.translate(p_norm, xoff=-0.5 * total + 0.5 * pw, yoff=0.0))
            parts.append(affinity.translate(t_geom, xoff=0.5 * total - 0.5 * tw, yoff=0.0))
        else:
            parts.append(p_norm)
    elif suffix_geom is not None and not suffix_geom.is_empty:
        sminx, sminy, smaxx, smaxy = suffix_geom.bounds
        sw = smaxx - sminx
        s_norm = affinity.translate(suffix_geom, xoff=-0.5 * (sminx + smaxx), yoff=-0.5 * (sminy + smaxy))
        if not t_geom.is_empty:
            total = tw + gap + sw
            parts.append(affinity.translate(t_geom, xoff=-0.5 * total + 0.5 * tw, yoff=0.0))
            parts.append(affinity.translate(s_norm, xoff=0.5 * total - 0.5 * sw, yoff=0.0))
        else:
            parts.append(s_norm)
    elif not t_geom.is_empty:
        parts.append(t_geom)

    if not parts:
        return Polygon()
    local = _clean_geom(unary_union(parts))
    if local.is_empty:
        return Polygon()
    minx, miny, maxx, maxy = local.bounds
    lw = max(maxx - minx, 1e-6)
    lh = max(maxy - miny, 1e-6)
    scale = min(1.0, max_len / lw, max_h / lh)
    if scale < 1.0:
        local = affinity.scale(local, xfact=scale, yfact=scale, origin=(0.0, 0.0))
    if abs(angle_deg) > 1e-6:
        local = affinity.rotate(local, angle_deg, origin=(0.0, 0.0))
    return affinity.translate(local, xoff=x, yoff=y)


def build_ring_glyphs_2d(
    ring_2d: Polygon,
    dims: dict[str, float],
    width_mm: float,
    depth_mm: float,
    shape_mode: str,
    bounds: tuple[float, float, float, float],
    ground_width_m: float,
    ground_height_m: float,
    cfg: BaseRingConfig,
) -> BaseGeometry:
    prop = _load_font_properties()
    labels = format_ring_labels(bounds, width_mm, ground_width_m, ground_height_m, cfg, depth_mm=depth_mm)
    w = cfg.width_mm
    strip_h = max(1.8, 0.56 * w)
    bar_len = min(14.0, max(6.0, 0.09 * width_mm))
    bar_thick = max(0.38, min(0.75, 0.06 * w))
    ptr_size = min(strip_h * 0.82, 3.6)

    items: list[BaseGeometry] = []
    cx, cy = dims["cx"], dims["cy"]

    if shape_mode == "circle":
        r_mid = dims["r_mid"]
        font_sz = min(strip_h * 0.92, 4.8)
        if labels["south"]:
            south_txt = _layout_arc_text(
                labels["south"], cx, cy, r_mid, -90.0, font_sz, prop, top_arc=False, max_arc_angle_deg=34.0
            )
            # Place South pointer ▼ slightly West of the South label along the arc.
            ang_ptr = math.radians(-105.0)
            px = cx + r_mid * math.cos(ang_ptr)
            py = cy + r_mid * math.sin(ang_ptr)
            ptr = affinity.rotate(_south_pointer_triangle(0.0, 0.0, ptr_size * 0.9), -15.0, origin=(0.0, 0.0))
            items.append(affinity.translate(ptr, xoff=px, yoff=py))
            items.append(south_txt)
        if labels["coords"]:
            c_ang = 128.0 if labels["custom"] else 90.0
            items.append(
                _layout_arc_text(
                    labels["coords"], cx, cy, r_mid, c_ang, font_sz, prop, top_arc=True, max_arc_angle_deg=92.0
                )
            )
        if labels["custom"]:
            l_ang = 44.0 if labels["coords"] else 90.0
            items.append(
                _layout_arc_text(
                    labels["custom"], cx, cy, r_mid, l_ang, font_sz, prop, top_arc=True, max_arc_angle_deg=74.0
                )
            )
        if labels["scale"]:
            items.append(
                _layout_arc_text(
                    labels["scale"], cx, cy, r_mid, -32.0, font_sz * 0.92, prop, top_arc=False, max_arc_angle_deg=76.0
                )
            )
            items.append(
                _arc_scale_bar_geom(cx, cy, r_mid, 14.0, min(11.0, 0.16 * r_mid), bar_thick)
            )

    elif shape_mode == "hexagon":
        r_mid = dims["r_mid"]
        # Side length of inner regular hexagon = r_in * 2 / sqrt(3).
        edge_len = dims["r_in"] * 2.0 / math.sqrt(3.0)
        safe_edge_len = max(12.0, edge_len * 0.78)

        def edge_center(normal_deg: float) -> tuple[float, float]:
            rad = math.radians(normal_deg)
            return cx + r_mid * math.cos(rad), cy + r_mid * math.sin(rad)

        if labels["coords"]:
            ex, ey = edge_center(120.0)  # NW rim edge
            items.append(
                _place_straight_item(labels["coords"], ex, ey, 30.0, safe_edge_len, strip_h, prop)
            )
        if labels["custom"]:
            ex, ey = edge_center(60.0)  # NE rim edge
            items.append(
                _place_straight_item(labels["custom"], ex, ey, -30.0, safe_edge_len, strip_h, prop)
            )
        if labels["scale"]:
            ex, ey = edge_center(-60.0)  # SE rim edge
            s_bar = _scale_bar_geom(0.0, 0.0, min(bar_len, safe_edge_len * 0.28), bar_thick)
            items.append(
                _place_straight_item(
                    labels["scale"], ex, ey, 30.0, safe_edge_len, strip_h, prop, suffix_geom=s_bar, gap=1.0
                )
            )
        if labels["south"]:
            # Compact South badge strictly inside the mitred South vertex chamber.
            r_in = dims["r_in"]
            y_out_safe = cy - (r_in + w - 0.45) * 2.0 / math.sqrt(3.0)
            y_in_safe = cy - (r_in + 0.45) * 2.0 / math.sqrt(3.0)
            y_badge = 0.5 * (y_out_safe + y_in_safe)
            avail_w = max(3.0, (w - 0.9) * 0.78)
            avail_h = max(2.2, (w - 0.9) * 0.52)
            txt_g, _, _ = _layout_straight_text(labels["south"], 2.8, prop)
            t_minx, t_miny, t_maxx, t_maxy = txt_g.bounds if not txt_g.is_empty else (0, 0, 2, 1)
            t_h = max(t_maxy - t_miny, 0.8)
            ptr = _south_pointer_triangle(0.0, -0.55 * t_h - 0.45, min(2.0, 0.30 * w))
            badge = _clean_geom(
                unary_union([
                    affinity.translate(txt_g, xoff=0.0, yoff=0.35 * t_h),
                    ptr,
                ])
            )
            if not badge.is_empty:
                bminx, bminy, bmaxx, bmaxy = badge.bounds
                sc = min(1.0, avail_w / max(bmaxx - bminx, 1e-6), avail_h / max(bmaxy - bminy, 1e-6))
                if sc < 1.0:
                    badge = affinity.scale(badge, xfact=sc, yfact=sc, origin=(0.0, 0.0))
                bminx, bminy, bmaxx, bmaxy = badge.bounds
                badge = affinity.translate(
                    badge,
                    xoff=cx - 0.5 * (bminx + bmaxx),
                    yoff=y_badge - 0.5 * (bminy + bmaxy),
                )
                items.append(badge)

    else:
        # rect / rect43
        y_north = depth_mm + 0.5 * w
        y_south = -0.5 * w
        if labels["coords"] and labels["custom"]:
            items.append(
                _place_straight_item(
                    labels["coords"], 0.28 * width_mm, y_north, 0.0, 0.50 * width_mm, strip_h, prop
                )
            )
            items.append(
                _place_straight_item(
                    labels["custom"], 0.76 * width_mm, y_north, 0.0, 0.42 * width_mm, strip_h, prop
                )
            )
        elif labels["coords"]:
            items.append(
                _place_straight_item(labels["coords"], cx, y_north, 0.0, 0.86 * width_mm, strip_h, prop)
            )
        elif labels["custom"]:
            items.append(
                _place_straight_item(labels["custom"], cx, y_north, 0.0, 0.86 * width_mm, strip_h, prop)
            )

        if labels["south"] and labels["scale"]:
            ptr = _south_pointer_triangle(0.0, 0.0, ptr_size)
            items.append(
                _place_straight_item(
                    labels["south"],
                    0.18 * width_mm,
                    y_south,
                    0.0,
                    0.28 * width_mm,
                    strip_h,
                    prop,
                    prefix_geom=ptr,
                    gap=1.0,
                )
            )
            s_bar = _scale_bar_geom(0.0, 0.0, bar_len, bar_thick)
            items.append(
                _place_straight_item(
                    labels["scale"],
                    0.66 * width_mm,
                    y_south,
                    0.0,
                    0.56 * width_mm,
                    strip_h,
                    prop,
                    suffix_geom=s_bar,
                    gap=1.2,
                )
            )
        elif labels["south"]:
            ptr = _south_pointer_triangle(0.0, 0.0, ptr_size)
            items.append(
                _place_straight_item(
                    labels["south"], cx, y_south, 0.0, 0.70 * width_mm, strip_h, prop, prefix_geom=ptr, gap=1.0
                )
            )
        elif labels["scale"]:
            s_bar = _scale_bar_geom(0.0, 0.0, bar_len, bar_thick)
            items.append(
                _place_straight_item(
                    labels["scale"], cx, y_south, 0.0, 0.84 * width_mm, strip_h, prop, suffix_geom=s_bar, gap=1.2
                )
            )

    if not items:
        return Polygon()
    safe_ring = _clean_geom(ring_2d.buffer(-0.4))
    merged = _clean_geom(unary_union([g for g in items if g is not None and not g.is_empty]))
    if merged.is_empty or safe_ring.is_empty:
        return Polygon()
    return _clean_geom(merged.intersection(safe_ring))


def build_base_ring_meshes(
    *,
    width_mm: float,
    depth_mm: float,
    shape_mode: str,
    bounds: tuple[float, float, float, float],
    ground_width_m: float,
    ground_height_m: float,
    cfg: BaseRingConfig,
    ring_slot: int,
    text_slot: int,
    v_offset: int = 0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Build closed 2-manifold collar & info-glyph solids for the base ring.

    Returns ``(verts_f64, faces_i64, colors_u8, ring_meta)``.
    """
    c = cfg.clamped()
    ring_2d, dims = build_ring_footprint(width_mm, depth_mm, shape_mode, c.width_mm)
    glyphs_2d = build_ring_glyphs_2d(
        ring_2d,
        dims,
        width_mm,
        depth_mm,
        shape_mode,
        bounds,
        ground_width_m,
        ground_height_m,
        c,
    )

    verts_list: list[np.ndarray] = []
    faces_list: list[np.ndarray] = []
    colors_list: list[np.ndarray] = []
    cur_v = int(v_offset)
    H = c.height_mm
    th = c.text_height_mm
    has_glyphs = not glyphs_2d.is_empty and glyphs_2d.area > 1e-3

    def append_prisms(prisms: list[tuple[np.ndarray, np.ndarray, np.ndarray]], roof_col: int, wall_col: int):
        nonlocal cur_v
        for pv, pr, pw in prisms:
            verts_list.append(pv.astype(np.float64))
            faces_list.append(pr.astype(np.int64) + cur_v)
            colors_list.append(np.full(len(pr), roof_col, dtype=np.uint8))
            faces_list.append(pw.astype(np.int64) + cur_v)
            colors_list.append(np.full(len(pw), wall_col, dtype=np.uint8))
            cur_v += len(pv)

    if not has_glyphs:
        append_prisms(_extrude_geom(ring_2d, 0.0, H), ring_slot, ring_slot)
    elif c.style == "raised":
        append_prisms(_extrude_geom(ring_2d, 0.0, H), ring_slot, ring_slot)
        append_prisms(_extrude_geom(glyphs_2d, max(0.1, H - 0.1), H + th), text_slot, text_slot)
    elif c.style == "flat":
        ring_top = _clean_geom(ring_2d.difference(glyphs_2d))
        append_prisms(_extrude_geom(ring_top, 0.0, H), ring_slot, ring_slot)
        z_inlay_bot = max(0.4, H - 0.6)
        append_prisms(_extrude_geom(glyphs_2d, z_inlay_bot, H), text_slot, text_slot)
    else:  # "engraved"
        z_recess = max(0.5, H - th)
        # Bottom ring slab: top surface inside glyph cavities is textColor, walls/floor stay ringColor.
        append_prisms(_extrude_geom(ring_2d, 0.0, z_recess), text_slot, ring_slot)
        ring_upper = _clean_geom(ring_2d.difference(glyphs_2d))
        append_prisms(_extrude_geom(ring_upper, max(0.2, z_recess - 0.05), H), ring_slot, ring_slot)

    if not verts_list:
        return (
            np.empty((0, 3), dtype=np.float64),
            np.empty((0, 3), dtype=np.int64),
            np.empty((0,), dtype=np.uint8),
            {"enabled": True, "style": c.style, "widthMm": c.width_mm, "heightMm": c.height_mm, "glyphAreaMm2": 0.0},
        )

    out_v = np.vstack(verts_list)
    out_f = np.vstack(faces_list)
    out_c = np.concatenate(colors_list)
    return (
        out_v,
        out_f,
        out_c,
        {
            "enabled": True,
            "style": c.style,
            "widthMm": round(c.width_mm, 3),
            "heightMm": round(c.height_mm, 3),
            "textHeightMm": round(c.text_height_mm, 3),
            "glyphAreaMm2": round(float(glyphs_2d.area), 2) if has_glyphs else 0.0,
        },
    )
