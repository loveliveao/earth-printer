#!/usr/bin/env python3
"""Network + disk-cache data layer for the geo-relief web backend.

All heavy/remote work lives here so ``app.py`` stays a thin HTTP shell:

* ``fetch_dem``        – Copernicus GLO-30 DEM via ``server/cog_reader.mjs`` (HTTP Range COG).
* ``fetch_osm_features`` – Overpass water / dams / buildings, rasterised to the DEM grid.
* ``fetch_ndwi_water``  – Sentinel-2 L2A NDWI via ``server/cog_reader.mjs`` + slope/relief guards.
* ``fetch_satellite_jpeg`` – low-cloud Sentinel-2 L2A true colour JPEG (GLB texture).
* ``resolve_water_auto`` – smart "auto" mode: short-timeout OSM + always-on NDWI fallback.
* ``geocode_search``    – cached Nominatim place search.

Every fetch is cached under ``server/.cache/`` keyed by the rounded bbox and the
request shape, so repeated previews/exports are instant and offline-friendly.
Remote failures never explode: they degrade to an empty result plus a warning
string that the API forwards to the UI.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import numpy as np
import requests
import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import unary_union

from engine import WaterBody, components, dilate, erode, fill_holes, ground_size_m, sanitize_dem

SERVER_DIR = Path(__file__).resolve().parent
REPO_DIR = SERVER_DIR.parent
CACHE_DIR = SERVER_DIR / ".cache"
COG_READER = SERVER_DIR / "cog_reader.mjs"

NODE_BIN = os.environ.get("GEO_RELIEF_NODE") or shutil.which("node") or "/usr/local/lib/t3-node-runtime/node"

MAX_SPAN_DEG = 0.45  # ~45 km at mid latitudes: one request must stay OOM-safe.
DEM_TIMEOUT_S = 180
NDWI_TIMEOUT_S = 210
SATELLITE_TIMEOUT_S = 150
OVERPASS_TIMEOUT_S = 12
# "auto" water mode only gives Overpass a short budget: Sentinel-2 NDWI via
# Earth Search is the reliable fallback when OSM is rate-limited (429/406).
AUTO_OVERPASS_TIMEOUT_S = 4
NOMINATIM_TIMEOUT_S = 15
NOMINATIM_CACHE_TTL_S = 7 * 24 * 3600
# Remember a failed remote lookup briefly so repeat previews do not each pay the
# full timeout; the cache expires quickly so a recovered service is retried.
NEGATIVE_CACHE_TTL_S = 45

ProgressCallback = Callable[[str, float, str], None]


def _report_progress(
    progress_cb: ProgressCallback | None, stage: str, progress: float, message: str
) -> None:
    if progress_cb is not None:
        progress_cb(stage, progress, message)

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
NOMINATIM_REVERSE_TIMEOUT_S = 4.0
USER_AGENT = "geo-relief-webapp/1.0"

ATTRIBUTION = (
    "DEM: Copernicus GLO-30 © ESA · "
    "水系/建筑: © OpenStreetMap contributors · "
    "NDWI: Sentinel-2 L2A © ESA"
)
SATELLITE_ATTRIBUTION = "影像: Sentinel-2 L2A 真彩色 © ESA Copernicus · 数据源 Earth Search (AWS)"


# ---------------------------------------------------------------------------
# bbox / cache helpers
# ---------------------------------------------------------------------------
def normalize_bounds(bounds: Sequence[float]) -> tuple[float, float, float, float]:
    """Validate a WGS84 ``(west, south, east, north)`` bbox."""
    if len(bounds) != 4:
        raise ValueError("bounds must contain exactly 4 numbers: [west, south, east, north]")
    w, s, e, n = (float(v) for v in bounds)
    if not all(math.isfinite(v) for v in (w, s, e, n)):
        raise ValueError("bounds contains a non-finite number")
    if w > e:
        w, e = e, w
    if s > n:
        s, n = n, s
    if e - w <= 1e-7 or n - s <= 1e-7:
        raise ValueError("bounds span must be greater than zero")
    if not (-180.0 <= w <= 180.0 and -180.0 <= e <= 180.0):
        raise ValueError("longitude must be within [-180, 180]")
    if not (-90.0 <= s <= 90.0 and -90.0 <= n <= 90.0):
        raise ValueError("latitude must be within [-90, 90]")
    span = max(e - w, n - s)
    if span > MAX_SPAN_DEG:
        raise ValueError(
            f"bbox span {span:.3f}° exceeds the {MAX_SPAN_DEG:.2f}° limit (~45 km); "
            "please zoom in"
        )
    return (w, s, e, n)


def _bbox_key(bounds: tuple[float, float, float, float]) -> str:
    return ",".join(f"{v:.6f}" for v in bounds)


def _cache_key(kind: str, bounds: tuple[float, float, float, float], *extra: Any) -> str:
    raw = "|".join([kind, _bbox_key(bounds)] + [str(v) for v in extra])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _cache_file(name: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / name


def _read_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


def _run_node(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("NODE_OPTIONS", "--no-warnings")
    return subprocess.run(
        [NODE_BIN, str(COG_READER), *args],
        cwd=str(SERVER_DIR),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def _node_error_text(proc: subprocess.CompletedProcess) -> str:
    lines = [ln.strip() for ln in ((proc.stderr or "") + "\n" + (proc.stdout or "")).splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def _dem_failure_message(detail: str) -> str:
    """Turn an opaque cog_reader failure into a concrete Chinese reason."""
    text = (detail or "").lower()
    if any(k in text for k in ("timeout", "timed out", "etimedout", "econnreset")):
        return "DEM 高程数据获取超时（Copernicus GLO-30 服务响应过慢），请稍后重试或缩小选区"
    if any(k in text for k in ("enotfound", "eai_again", "econnrefused", "fetch failed", "network", "socket")):
        return "下载 DEM 瓦片时网络异常（无法连接 Copernicus 数据源），请检查网络后重试"
    if any(k in text for k in ("404", "not found", "no tile", "no dem", "missing", "empty tile")):
        return "该区域没有可用的 Copernicus GLO-30 DEM 瓦片（可能位于海洋或极地），请更换区域"
    if any(k in text for k in ("403", "401", "denied", "forbidden")):
        return "Copernicus DEM 数据源拒绝访问（鉴权或限流），请稍后重试"
    base = "DEM 高程数据读取失败"
    return f"{base}：{detail[-200:]}" if detail else base


def _satellite_failure_message(detail: str) -> str:
    """Human-readable Chinese reason for a failed Sentinel-2 true-colour read."""
    text = (detail or "").lower()
    if any(k in text for k in ("timeout", "timed out", "etimedout", "econnreset")):
        return "卫星影像获取超时（Sentinel-2 影像服务响应过慢），请稍后重试或缩小选区"
    if any(k in text for k in ("429", "406", "rate", "too many", "throttl")):
        return "卫星影像服务当前限流（429/406），请稍后重试"
    if any(k in text for k in ("enotfound", "eai_again", "econnrefused", "fetch failed", "network", "socket")):
        return "连接 Sentinel-2 影像服务失败（Earth Search STAC/AWS），请检查网络后重试"
    if any(k in text for k in ("403", "401", "denied", "forbidden")):
        return "Sentinel-2 影像数据源拒绝访问（鉴权或限流），请稍后重试"
    return "未找到低云 Sentinel-2 卫星影像，请尝试调整选区或稍后重试"


def jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Read width/height straight from a JPEG SOF marker (no PIL dependency)."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        return 0, 0
    i = 2
    n = len(data)
    while i + 3 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        # Stand-alone markers carry no length field (also skip 0xFF fill bytes).
        if marker == 0xFF:
            i += 1
            continue
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = (data[i + 2] << 8) | data[i + 3]
        if seg_len < 2:
            break
        # SOF0..SOF15 except DHT(C4), JPG(C8), DAC(CC) carry the frame size.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 <= n:
                height = (data[i + 5] << 8) | data[i + 6]
                width = (data[i + 7] << 8) | data[i + 8]
                return int(width), int(height)
            break
        i += 2 + seg_len
    return 0, 0


def _rows_for(cols: int, bounds: tuple[float, float, float, float]) -> int:
    gw, gh = ground_size_m(bounds)
    return max(16, int(round((cols - 1) * (gh / max(gw, 1e-9)))) + 1)


def _grid_lonlat(rows: int, cols: int, bounds: tuple[float, float, float, float]):
    w, s, e, n = bounds
    lon = np.linspace(w, e, cols, dtype=np.float64)
    lat = np.linspace(n, s, rows, dtype=np.float64)  # row 0 = north, matching DEM
    return np.meshgrid(lon, lat)


# ---------------------------------------------------------------------------
# DEM
# ---------------------------------------------------------------------------
def fetch_dem(
    bounds: Sequence[float], cols: int = 256, progress_cb: ProgressCallback | None = None
):
    """Fetch the DEM grid (float32, rows x cols, row 0 = north) + metadata.

    Returns ``(dem, meta)``. Raises ``ValueError`` for oversized/invalid bboxes
    and ``RuntimeError`` when the COG reader cannot produce a grid.
    """
    _report_progress(progress_cb, "dem", 0.04, "检查本地 DEM 缓存...")
    bb = normalize_bounds(bounds)
    cols = int(max(32, min(1024, cols)))
    key = _cache_key("dem", bb, cols)
    bin_path = CACHE_DIR / f"dem_{key}.bin"
    meta_path = CACHE_DIR / f"dem_{key}.json"

    meta = _read_json(meta_path)
    if meta and bin_path.exists():
        try:
            rows, cols_c = int(meta["rows"]), int(meta["cols"])
            raw = np.fromfile(bin_path, dtype="<f4")
            if raw.size == rows * cols_c:
                _report_progress(progress_cb, "dem", 0.25, "已命中本地 DEM 缓存")
                return sanitize_dem(raw.reshape(rows, cols_c)), meta
        except (OSError, KeyError, ValueError):
            pass

    _report_progress(progress_cb, "dem", 0.08, "下载 Copernicus DEM...")
    try:
        proc = _run_node(
            [
                "dem",
                f"--bbox={_bbox_key(bb)}",
                f"--cols={cols}",
                f"--bin={bin_path}",
                f"--meta={meta_path}",
            ],
            timeout=DEM_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "DEM 高程数据获取超时（Copernicus GLO-30 服务响应过慢），请稍后重试或缩小选区"
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"无法启动 DEM 读取进程（node 环境异常）：{exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(_dem_failure_message(_node_error_text(proc)))

    meta = _read_json(meta_path)
    if not meta:
        raise RuntimeError("DEM 高程数据读取失败：cog_reader 未生成元数据（瓦片可能缺失）")
    rows = int(meta["rows"])
    cols_c = int(meta["cols"])
    raw = np.fromfile(bin_path, dtype="<f4")
    if raw.size != rows * cols_c:
        raise RuntimeError("DEM 高程数据读取失败：栅格尺寸与元数据不一致，请重试")
    dem = sanitize_dem(raw.reshape(rows, cols_c))
    meta.setdefault("bounds", list(bb))
    meta.setdefault("groundWidthM", ground_size_m(bb)[0])
    meta.setdefault("groundHeightM", ground_size_m(bb)[1])
    meta.setdefault("minElevM", float(np.min(dem)))
    meta.setdefault("maxElevM", float(np.max(dem)))
    _report_progress(progress_cb, "dem", 0.28, "DEM 高程读取完成")
    return dem, meta


# ---------------------------------------------------------------------------
# Sentinel-2 true colour (TCI) for GLB texture
# ---------------------------------------------------------------------------
def fetch_satellite_jpeg(
    bounds: Sequence[float], max_px: int = 1024
) -> tuple[bytes, dict]:
    """Fetch a low-cloud Sentinel-2 true-colour JPEG for ``bounds``.

    Returns ``(jpeg_bytes, meta)``. The JPEG/meta pair is disk-cached under
    ``server/.cache/sat_<key>.jpg|json``. Raises ``RuntimeError`` with a clear
    Chinese reason when ``cog_reader.mjs tci`` fails, so the API can forward it.
    """
    bb = normalize_bounds(bounds)
    max_px = int(max(256, min(1536, max_px)))
    key = _cache_key("sat", bb, max_px)
    img_path = CACHE_DIR / f"sat_{key}.jpg"
    meta_path = CACHE_DIR / f"sat_{key}.json"

    cached_meta = _read_json(meta_path)
    if cached_meta and img_path.exists():
        try:
            data = img_path.read_bytes()
        except OSError:
            data = b""
        if data:
            if not cached_meta.get("width") or not cached_meta.get("height"):
                width, height = jpeg_dimensions(data)
                cached_meta.setdefault("width", width)
                cached_meta.setdefault("height", height)
            return data, cached_meta

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        proc = _run_node(
            [
                "tci",
                f"--bbox={_bbox_key(bb)}",
                f"--maxPx={max_px}",
                f"--out={img_path}",
                f"--meta={meta_path}",
            ],
            timeout=SATELLITE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "卫星影像获取超时（Sentinel-2 影像服务响应过慢），请稍后重试或缩小选区"
        ) from exc
    except OSError as exc:
        raise RuntimeError(f"无法启动卫星影像读取进程（node 环境异常）：{exc}") from exc

    if proc.returncode != 0:
        raise RuntimeError(_satellite_failure_message(_node_error_text(proc)))
    if not img_path.exists():
        raise RuntimeError("未找到低云 Sentinel-2 卫星影像，请尝试调整选区或稍后重试")
    data = img_path.read_bytes()
    if not data:
        raise RuntimeError("未找到低云 Sentinel-2 卫星影像，请尝试调整选区或稍后重试")

    meta = _read_json(meta_path) or {}
    width, height = jpeg_dimensions(data)
    if width and height:
        def _as_int(value, fallback):
            try:
                return int(value)
            except (TypeError, ValueError):
                return fallback

        meta["width"] = _as_int(meta.get("width") or width, width)
        meta["height"] = _as_int(meta.get("height") or height, height)
    if not meta:
        meta = {"bounds": list(bb), "maxPx": max_px}
    meta.setdefault("bounds", list(bb))
    meta.setdefault("maxPx", max_px)
    _write_json(meta_path, meta)
    return data, meta


# ---------------------------------------------------------------------------
# OSM / Overpass
# ---------------------------------------------------------------------------
def _overpass_query(
    bounds: tuple[float, float, float, float],
    include_water: bool,
    include_dams: bool,
    include_buildings: bool,
    timeout_s: float | None = None,
) -> str:
    w, s, e, n = bounds
    area = f"({s:.6f},{w:.6f},{n:.6f},{e:.6f})"
    budget = int(round(timeout_s if timeout_s is not None else OVERPASS_TIMEOUT_S))
    parts: list[str] = []
    if include_water:
        parts += [
            f'way["natural"="water"]{area};',
            f'relation["natural"="water"]{area};',
            f'way["water"="reservoir"]{area};',
            f'relation["water"="reservoir"]{area};',
            f'way["landuse"="reservoir"]{area};',
            f'way["waterway"="riverbank"]{area};',
            f'way["waterway"~"^(river|stream|canal)$"]{area};',
        ]
    if include_dams:
        parts += [
            f'way["waterway"="dam"]{area};',
            f'way["barrier"="dam"]{area};',
        ]
    if include_buildings:
        parts.append(f'way["building"]{area};')
    body = "\n  ".join(parts) if parts else f'node["name"]{area};'
    return f"[out:json][timeout:{budget}];\n(\n  {body}\n);\nout geom;"


def _overpass_fetch(query: str, timeout_s: float | None = None) -> dict:
    timeout = float(timeout_s if timeout_s is not None else OVERPASS_TIMEOUT_S)
    last_err: Exception | None = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            resp = requests.post(
                endpoint,
                data={"data": query},
                headers={"User-Agent": USER_AGENT},
                timeout=timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # network, HTTP, JSON — try the mirror
            last_err = exc
    raise RuntimeError(str(last_err) if last_err else "Overpass request failed")


def _el_coords(el: dict) -> list[tuple[float, float]]:
    geom = el.get("geometry") or []
    out = []
    for pt in geom:
        if isinstance(pt, dict) and "lon" in pt and "lat" in pt:
            out.append((float(pt["lon"]), float(pt["lat"])))
    return out


def _closed(coords: list[tuple[float, float]]) -> bool:
    return len(coords) >= 4 and coords[0] == coords[-1]


def _polygon_from_coords(coords: list[tuple[float, float]]) -> Polygon | None:
    if len(coords) < 3:
        return None
    if coords[0] != coords[-1]:
        coords = coords + [coords[0]]
    if len(coords) < 4:
        return None
    try:
        return shapely.make_valid(Polygon(coords))
    except Exception:
        return None


def _relation_polygons(el: dict) -> list[Polygon]:
    outer: list[Polygon] = []
    inner: list[Polygon] = []
    for member in el.get("members") or []:
        coords = _el_coords(member)
        if len(coords) < 4:
            continue
        poly = _polygon_from_coords(coords)
        if poly is None:
            continue
        if member.get("role") == "inner":
            inner.append(poly)
        else:
            outer.append(poly)
    if not outer:
        return []
    merged = unary_union(outer)
    polys = list(merged.geoms) if isinstance(merged, MultiPolygon) else ([merged] if isinstance(merged, Polygon) else [])
    result = []
    for poly in polys:
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        if isinstance(poly, Polygon) and not poly.is_empty:
            if inner:
                try:
                    poly = poly.difference(unary_union(inner))
                except Exception:
                    pass
            if isinstance(poly, MultiPolygon):
                result.extend([p for p in poly.geoms if isinstance(p, Polygon) and not p.is_empty])
            elif isinstance(poly, Polygon) and not poly.is_empty:
                result.append(poly)
    return result


def _water_kind(tags: dict, closed: bool) -> str:
    if not closed:
        return "river"
    water_tag = (tags.get("water") or "").lower()
    landuse = (tags.get("landuse") or "").lower()
    waterway = (tags.get("waterway") or "").lower()
    name = (tags.get("name") or tags.get("name:zh") or "").lower()
    if (
        water_tag in ("reservoir", "lake", "pond", "basin")
        or landuse in ("reservoir", "basin")
        or any(k in name for k in ("水库", "湖", "池", "reservoir", "lake", "pond"))
    ):
        return "flat"
    if waterway in ("river", "stream", "canal", "riverbank"):
        return "flat" if waterway == "riverbank" else "river"
    if any(k in name for k in ("river", "stream", "creek", "河", "溪")):
        return "river"
    return "flat"


def compute_flat_level_m(dem: np.ndarray, mask: np.ndarray) -> float:
    """Estimate water surface elevation for a flat water body.

    Preserves median elevation when DEM relief inside the mask is small (< 12 m),
    and uses a rim-aware shoreline level when the DEM predates impoundment.
    """
    vals = np.asarray(dem[mask], dtype=np.float64)
    vals = vals[np.isfinite(vals)]
    if vals.size == 0:
        return 0.0
    p10, p90 = np.percentile(vals, [10, 90])
    med = float(np.median(vals))
    if float(p90 - p10) < 12.0:
        return med
    bank = dilate(mask, 1) & ~mask
    if bank.any():
        bank_vals = np.asarray(dem[bank], dtype=np.float64)
        bank_vals = bank_vals[np.isfinite(bank_vals)]
        if bank_vals.size > 0:
            p25_bank = float(np.percentile(bank_vals, 25))
            p80_in = float(np.percentile(vals, 80))
            return max(med, min(p25_bank, p80_in))
    return max(med, float(np.percentile(vals, 75)))


def _water_name(tags: dict, idx: int) -> str:
    return tags.get("name:zh") or tags.get("name") or tags.get("name:en") or f"water_{idx}"


def _rasterize_polygons(
    polys: Iterable[Polygon], rows: int, cols: int, bounds: tuple[float, float, float, float]
) -> np.ndarray:
    lon, lat = _grid_lonlat(rows, cols, bounds)
    mask = np.zeros((rows, cols), dtype=bool)
    for poly in polys:
        if poly is None or poly.is_empty:
            continue
        minx, miny, maxx, maxy = poly.bounds
        sel = (lon >= minx) & (lon <= maxx) & (lat >= miny) & (lat <= maxy)
        if not sel.any():
            continue
        try:
            inside = shapely.contains_xy(poly, lon, lat)
        except Exception:
            continue
        mask |= np.asarray(inside, dtype=bool) & sel
    return mask


def _rasterize_lines(
    lines: Sequence[LineString],
    rows: int,
    cols: int,
    bounds: tuple[float, float, float, float],
    width_deg: float,
) -> np.ndarray:
    if not lines:
        return np.zeros((rows, cols), dtype=bool)
    buffered = [ln.buffer(max(width_deg, 1e-6), cap_style="round") for ln in lines]
    return _rasterize_polygons(buffered, rows, cols, bounds)


def _cell_deg(rows: int, cols: int, bounds: tuple[float, float, float, float]) -> float:
    w, s, e, n = bounds
    return max((e - w) / max(cols - 1, 1), (n - s) / max(rows - 1, 1))


def _feature_collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def fetch_osm_features(
    bounds: Sequence[float],
    include_water: bool = True,
    include_dams: bool = True,
    include_buildings: bool = False,
    dem: np.ndarray | None = None,
    timeout_s: float | None = None,
    progress_cb: ProgressCallback | None = None,
) -> tuple[list[WaterBody], dict, list[str]]:
    """Query Overpass and rasterise water into ``WaterBody`` masks.

    Returns ``(water_bodies, structures_fc, warnings)``. Structures (dams and
    optionally buildings) are GeoJSON features in WGS84 for the geometry engine.
    Any network/parse failure returns empty results plus a warning instead of
    raising, so the caller can still render DEM-only terrain.
    """
    _report_progress(progress_cb, "osm", 0.32, "查询 OSM 水系与工程结构...")
    bb = normalize_bounds(bounds)
    if not (include_water or include_dams or include_buildings):
        return [], _feature_collection([]), []

    if dem is not None:
        rows, cols = int(dem.shape[0]), int(dem.shape[1])
    else:
        cols = 256
        rows = _rows_for(cols, bb)

    key = _cache_key(
        "osm",
        bb,
        int(include_water),
        int(include_dams),
        int(include_buildings),
        rows,
        cols,
        int(round(timeout_s if timeout_s is not None else OVERPASS_TIMEOUT_S)),
    )
    cache_path = CACHE_DIR / f"osm_{key}.json"
    cached = _load_osm_cache(cache_path, rows, cols)
    if cached is not None:
        bodies_c, fc_c, warn_c = cached
        if dem is not None:
            for wb in bodies_c:
                if (
                    wb.kind == "flat"
                    and wb.level_m is None
                    and wb.mask.shape == dem.shape
                    and wb.mask.any()
                ):
                    wb.level_m = compute_flat_level_m(dem, wb.mask)
        _report_progress(progress_cb, "osm", 0.48, "已命中 OSM 缓存")
        return bodies_c, fc_c, warn_c

    _report_progress(progress_cb, "osm", 0.36, "请求 Overpass 水系数据...")
    warnings: list[str] = []
    water_bodies: list[WaterBody] = []
    structures: list[dict] = []

    try:
        payload = _overpass_fetch(
            _overpass_query(bb, include_water, include_dams, include_buildings, timeout_s),
            timeout_s=timeout_s,
        )
        elements = payload.get("elements") or []
    except Exception:
        warnings.append("Overpass 查询超时或失败，本次仅使用 DEM 地形（无 OSM 水系）。")
        empty_fc = _feature_collection([])
        _save_osm_cache(
            cache_path, rows, cols, [], empty_fc, warnings, negative_ttl=NEGATIVE_CACHE_TTL_S
        )
        _report_progress(progress_cb, "osm", 0.48, "OSM 查询失败，继续使用卫星水体识别")
        return [], empty_fc, warnings

    cell = _cell_deg(rows, cols, bb)
    area_polys: list[tuple[str, Polygon, dict]] = []
    river_lines: list[tuple[str, LineString, dict]] = []
    dams: list[dict] = []
    buildings: list[dict] = []

    for el in elements:
        tags = el.get("tags") or {}
        el_type = el.get("type")
        if el_type == "way":
            coords = _el_coords(el)
            if len(coords) < 2:
                continue
            closed = _closed(coords)
            if include_water:
                is_area = (
                    tags.get("natural") == "water"
                    or tags.get("water") == "reservoir"
                    or tags.get("landuse") == "reservoir"
                    or tags.get("waterway") == "riverbank"
                )
                is_line = (tags.get("waterway") or "") in ("river", "stream", "canal")
                if is_area and closed:
                    poly = _polygon_from_coords(coords)
                    if poly is not None:
                        area_polys.append((_water_name(tags, len(area_polys)), poly, tags))
                elif is_line:
                    try:
                        river_lines.append((_water_name(tags, len(river_lines)), LineString(coords), tags))
                    except Exception:
                        pass
                elif is_area and not closed:
                    try:
                        river_lines.append((_water_name(tags, len(river_lines)), LineString(coords), tags))
                    except Exception:
                        pass
            if include_dams and (
                tags.get("waterway") == "dam" or tags.get("barrier") == "dam"
            ):
                try:
                    # Dams are mapped as lines; buffer them ~2 grid cells wide so
                    # the geometry engine can extrude a printable wall prism.
                    wall = LineString(coords).buffer(max(cell * 2.0, 1e-6), cap_style="flat")
                    if isinstance(wall, MultiPolygon):
                        wall = max(wall.geoms, key=lambda g: g.area)
                    if isinstance(wall, Polygon) and not wall.is_empty:
                        dams.append(
                            {
                                "type": "Feature",
                                "properties": {
                                    "name": tags.get("name") or "dam",
                                    "height_m": _parse_height(tags, default=12.0),
                                    "kind": "dam",
                                },
                                "geometry": {
                                    "type": "Polygon",
                                    "coordinates": [[list(c) for c in wall.exterior.coords]],
                                },
                            }
                        )
                except Exception:
                    pass
            if include_buildings and tags.get("building"):
                geom = _polygon_from_coords(coords) if closed else None
                b_polys: list[Polygon] = []
                if isinstance(geom, Polygon) and not geom.is_empty:
                    b_polys = [geom]
                elif isinstance(geom, MultiPolygon):
                    b_polys = [p for p in geom.geoms if isinstance(p, Polygon) and not p.is_empty]
                elif geom is not None and hasattr(geom, "geoms"):
                    b_polys = [p for p in geom.geoms if isinstance(p, Polygon) and not p.is_empty]
                for poly in b_polys:
                    buildings.append(
                        {
                            "type": "Feature",
                            "properties": {
                                "name": tags.get("name") or "building",
                                "height_m": _parse_height(tags, default=8.0),
                                "kind": "building",
                            },
                            "geometry": {
                                "type": "Polygon",
                                "coordinates": [[list(c) for c in poly.exterior.coords]],
                            },
                        }
                    )
        elif el_type == "relation" and include_water:
            polys = _relation_polygons(el)
            for poly in polys:
                area_polys.append((_water_name(tags, len(area_polys)), poly, tags))

    if include_water:
        for name, poly, tags in area_polys:
            mask = _rasterize_polygons([poly], rows, cols, bb)
            if int(mask.sum()) < 6:
                continue
            kind = _water_kind(tags, closed=True)
            level_m = compute_flat_level_m(dem, mask) if (dem is not None and kind == "flat") else None
            water_bodies.append(
                WaterBody(
                    name=name,
                    mask=mask,
                    kind=kind,
                    level_m=level_m,
                )
            )
        if river_lines:
            lines = [ln for _, ln, _ in river_lines]
            line_mask = _rasterize_lines(lines, rows, cols, bb, width_deg=cell * 1.2)
            if int(line_mask.sum()) >= 4:
                water_bodies.append(
                    WaterBody(name="OSM rivers/streams", mask=line_mask, kind="river")
                )

    if include_dams:
        structures.extend(dams)
    if include_buildings:
        structures.extend(buildings)

    # Dams are exported as terrain structures. Reservoir polygons behind a dam
    # are already "flat"; open river channels crossing a dam stay "river" so the
    # engine keeps their bed slope instead of flattening the whole reach.
    fc = _feature_collection(structures)
    _save_osm_cache(cache_path, rows, cols, water_bodies, fc, warnings)
    _report_progress(progress_cb, "osm", 0.48, f"OSM 水系查询完成（{len(water_bodies)} 个水体）")
    return water_bodies, fc, warnings


def _save_osm_cache(
    path: Path,
    rows: int,
    cols: int,
    water_bodies: list[WaterBody],
    structures: dict,
    warnings: list[str],
    negative_ttl: float = 0.0,
) -> None:
    """Persist masks as a compressed npz and metadata as lightweight JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {f"m{i}": np.packbits(wb.mask) for i, wb in enumerate(water_bodies)}
    if arrays:
        tmp_npz = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.tmp.npz")
        np.savez_compressed(tmp_npz, **arrays)
        tmp_npz.replace(path.with_suffix(".npz"))
    payload = {
        "rows": rows,
        "cols": cols,
        "water": [
            {"name": wb.name, "kind": wb.kind, "levelM": wb.level_m}
            for wb in water_bodies
        ],
        "structures": structures,
        "warnings": warnings,
    }
    if negative_ttl:
        payload["negativeUntil"] = time.time() + negative_ttl
    _write_json(path, payload)


def _read_cached_osm_masks(path: Path, rows: int, cols: int, count: int) -> list[np.ndarray] | None:
    npz = path.with_suffix(".npz")
    if not npz.exists():
        return None
    try:
        with np.load(npz) as data:
            out = []
            for i in range(count):
                packed = data[f"m{i}"]
                out.append(np.unpackbits(packed)[: rows * cols].reshape(rows, cols).astype(bool))
            return out
    except Exception:
        return None


def _parse_height(tags: dict, default: float) -> float:
    for key in ("height", "building:height"):
        raw = tags.get(key)
        if raw:
            try:
                return float(str(raw).lower().replace("m", "").strip())
            except ValueError:
                pass
    levels = tags.get("building:levels")
    if levels:
        try:
            return max(3.0, float(levels) * 3.0)
        except ValueError:
            pass
    return default


def _load_osm_cache(
    cache_path: Path, rows: int, cols: int
) -> tuple[list[WaterBody], dict, list[str]] | None:
    data = _read_json(cache_path)
    if not data or data.get("rows") != rows or data.get("cols") != cols:
        return None
    negative_until = float(data.get("negativeUntil") or 0.0)
    if negative_until:
        try:
            cache_age = max(0.0, time.time() - cache_path.stat().st_mtime)
        except OSError:
            cache_age = 0.0
        if negative_until > time.time() and cache_age < NEGATIVE_CACHE_TTL_S:
            return (
                [],
                data.get("structures") or _feature_collection([]),
                list(data.get("warnings") or []),
            )
        return None  # expired negative cache -> retry the service
    water_meta = data.get("water", [])
    masks = _read_cached_osm_masks(cache_path, rows, cols, len(water_meta))
    if masks is None and water_meta:
        return None
    bodies = []
    for w, mask in zip(water_meta, masks or []):
        bodies.append(WaterBody(name=w["name"], mask=mask, kind=w["kind"], level_m=w.get("levelM")))
    return bodies, data.get("structures") or _feature_collection([]), list(data.get("warnings") or [])


# ---------------------------------------------------------------------------
# NDWI (Sentinel-2)
# ---------------------------------------------------------------------------
def _slope_degrees(dem: np.ndarray, bounds: tuple[float, float, float, float]) -> np.ndarray:
    rows, cols = dem.shape
    gw, gh = ground_size_m(bounds)
    dx = max(gw / max(cols - 1, 1), 1e-6)
    dy = max(gh / max(rows - 1, 1), 1e-6)
    gy, gx = np.gradient(dem.astype(np.float64), dy, dx)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def fetch_ndwi_water(
    bounds: Sequence[float],
    dem: np.ndarray,
    existing_water_masks: Sequence[WaterBody] | Sequence[np.ndarray] | None = None,
    progress_cb: ProgressCallback | None = None,
) -> tuple[list[WaterBody], list[str]]:
    """Detect water from Sentinel-2 NDWI and merge it with existing OSM water.

    Returns ``(water_bodies, warnings)`` where ``water_bodies`` already contains
    the existing bodies passed in (they are returned first, unchanged).
    """
    _report_progress(progress_cb, "ndwi", 0.5, "查询 Sentinel-2 STAC 影像...")
    bb = normalize_bounds(bounds)
    rows, cols = int(dem.shape[0]), int(dem.shape[1])
    existing: list[WaterBody] = []
    for item in existing_water_masks or []:
        if isinstance(item, WaterBody):
            existing.append(item)
        else:
            existing.append(WaterBody(name="existing", mask=np.asarray(item, dtype=bool), kind="flat"))

    occupied = np.zeros((rows, cols), dtype=bool)
    for wb in existing:
        occupied |= wb.mask

    warnings: list[str] = []
    key = _cache_key("ndwi", bb, rows, cols)
    bin_path = CACHE_DIR / f"ndwi_{key}.bin"
    meta_path = CACHE_DIR / f"ndwi_{key}.json"
    fail_path = CACHE_DIR / f"ndwi_{key}.fail.json"
    meta = _read_json(meta_path)

    cached_fail = _read_json(fail_path)
    if cached_fail and float(cached_fail.get("until") or 0.0) > time.time():
        try:
            cache_age = max(0.0, time.time() - fail_path.stat().st_mtime)
        except OSError:
            cache_age = 0.0
        if cache_age < NEGATIVE_CACHE_TTL_S:
            _report_progress(progress_cb, "ndwi", 0.72, "NDWI 近期失败缓存仍有效，暂时跳过重试")
            return existing, list(cached_fail.get("warnings") or [])

    if not (meta and bin_path.exists()):
        _report_progress(progress_cb, "ndwi", 0.55, "提取 Sentinel-2 NDWI 光谱水体...")
        try:
            proc = _run_node(
                [
                    "ndwi",
                    f"--bbox={_bbox_key(bb)}",
                    f"--cols={cols}",
                    f"--rows={rows}",
                    f"--bin={bin_path}",
                    f"--meta={meta_path}",
                ],
                timeout=NDWI_TIMEOUT_S,
            )
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr or "").strip().splitlines()[-1:] or ["ndwi failed"])
            meta = _read_json(meta_path)
        except subprocess.TimeoutExpired:
            warnings.append("Sentinel-2 NDWI 查询超时，已跳过卫星水体识别。")
            _write_json(fail_path, {"until": time.time() + NEGATIVE_CACHE_TTL_S, "warnings": warnings})
            _report_progress(progress_cb, "ndwi", 0.72, warnings[-1])
            return existing, warnings
        except Exception:
            warnings.append("未找到无云 Sentinel-2 影像或 STAC 查询失败，已跳过 NDWI 水体。")
            _write_json(fail_path, {"until": time.time() + NEGATIVE_CACHE_TTL_S, "warnings": warnings})
            _report_progress(progress_cb, "ndwi", 0.72, warnings[-1])
            return existing, warnings

    if meta:
        scene_id = meta.get("sceneId") or meta.get("scene_id") or "unknown"
        scene_date = meta.get("datetime") or "unknown date"
        cloud = meta.get("cloudCover")
        cloud_text = f", cloud {cloud}%" if cloud is not None else ""
        _report_progress(
            progress_cb,
            "ndwi",
            0.64,
            f"使用 Sentinel-2 场景 {scene_id}（{scene_date}{cloud_text}）",
        )

    try:
        raw = np.fromfile(bin_path, dtype="<f4")
        if raw.size != rows * cols:
            raise ValueError("bad ndwi raster size")
        ndwi = raw.reshape(rows, cols).astype(np.float32)
    except (OSError, ValueError):
        warnings.append("NDWI 栅格读取失败，已跳过卫星水体识别。")
        return existing, warnings

    slope = _slope_degrees(dem, bb)
    finite = np.isfinite(ndwi)
    # Weak signals remain restricted to low slopes to reject terrain shadows.
    # Stronger water signals are allowed on steeper slopes where mountain
    # reservoirs and excavated dam pools would otherwise be erased.
    candidate = finite & (
        ((ndwi > 0.08) & (slope < 15.0))
        | ((ndwi >= 0.12) & (slope < 35.0))
        | ((ndwi >= 0.25) & (slope < 55.0))
    )

    gw, gh = ground_size_m(bb)
    px_w_m = gw / max(cols - 1, 1)
    px_h_m = gh / max(rows - 1, 1)
    px_m = math.sqrt(px_w_m * px_h_m)
    px_area_m2 = px_w_m * px_h_m

    found: list[WaterBody] = []
    for comp in components(candidate):
        rr, cc = zip(*comp)
        rr_arr, cc_arr = np.asarray(rr), np.asarray(cc)
        comp_ndwi = ndwi[rr_arr, cc_arr]
        strong_component = bool(np.mean(comp_ndwi >= 0.18) >= 0.6)
        if len(comp) < (4 if strong_component else 16):
            continue
        mask = np.zeros((rows, cols), dtype=bool)
        mask[rr_arr, cc_arr] = True
        overlap = float((mask & occupied).sum()) / max(1.0, float(mask.sum()))
        if overlap > 0.5:
            continue
        vals = dem[mask]
        if vals.size == 0:
            continue

        p10, p90 = np.percentile(vals, [10, 90])
        area_px = int(mask.sum())
        area_m2 = float(area_px) * px_area_m2
        er = mask.copy()
        erode_steps = 0
        while er.any():
            erode_steps += 1
            er = erode(er, 1)
        max_halfwidth_m = float(erode_steps) * px_m
        perim_px = int((mask & ~erode(mask, 1)).sum())
        compactness = (4.0 * math.pi * float(area_px)) / max(1.0, float(perim_px * perim_px))
        touches_edges = (
            int(mask[0, :].any())
            + int(mask[-1, :].any())
            + int(mask[:, 0].any())
            + int(mask[:, -1].any())
        ) >= 2
        is_edge_to_edge_river = (
            touches_edges and (compactness < 0.15) and (max_halfwidth_m < 150.0)
        )
        is_flat = (float(p90 - p10) < 12.0) or (
            strong_component
            and ((max_halfwidth_m >= 110.0) or (compactness >= 0.18 and area_m2 >= 40_000.0))
            and (not is_edge_to_edge_river)
        )
        kind = "flat" if is_flat else "river"
        if kind == "flat":
            filled = fill_holes(mask)
            holes = filled & ~mask
            if holes.any():
                for hcomp in components(holes):
                    if len(hcomp) <= 25:
                        hr, hc = zip(*hcomp)
                        hr_arr, hc_arr = np.asarray(hr), np.asarray(hc)
                        if not occupied[hr_arr, hc_arr].any():
                            mask[hr_arr, hc_arr] = True
            level = compute_flat_level_m(dem, mask)
        else:
            level = None
        found.append(
            WaterBody(name=f"NDWI_{len(found) + 1}", mask=mask, kind=kind, level_m=level)
        )
        occupied |= mask

    if not found:
        warnings.append("NDWI 未识别出显著水体（可能为旱季或无云影像不足）。")
    pixel_count = int(sum(int(wb.mask.sum()) for wb in found))
    _report_progress(progress_cb, "ndwi", 0.76, f"识别水体完成（{pixel_count} 像素）")
    return existing + found, warnings


# ---------------------------------------------------------------------------
# smart "auto" water resolution
# ---------------------------------------------------------------------------
def resolve_water_auto(
    bounds: Sequence[float],
    dem: np.ndarray,
    include_dams: bool = True,
    include_buildings: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> tuple[list[WaterBody], dict, list[str]]:
    """Resolve water for ``waterMode == "auto"``.

    Sentinel-2 NDWI is always attempted, while Overpass only gets a short
    8-second budget. If OSM is rate-limited (429/406) or times out, the STAC
    NDWI path still yields water bodies instead of degrading to DEM-only.
    Returns ``(water_bodies, structures_fc, warnings)`` with Chinese warnings.
    """
    _report_progress(progress_cb, "water", 0.3, "并行查询 OSM 水系与 Sentinel-2 STAC 影像...")
    bb = normalize_bounds(bounds)
    warnings: list[str] = []
    osm_bodies: list[WaterBody] = []
    structures: dict = _feature_collection([])
    osm_failed = False

    from concurrent.futures import ThreadPoolExecutor

    def _run_osm():
        try:
            return fetch_osm_features(
                bb,
                True,
                include_dams,
                include_buildings,
                dem=dem,
                timeout_s=AUTO_OVERPASS_TIMEOUT_S,
                progress_cb=progress_cb,
            )
        except Exception:
            return [], _feature_collection([]), ["OSM 水系查询失败（可能被限流），已改用 Sentinel-2 NDWI 自动识别水面。"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        osm_fut = pool.submit(_run_osm)
        ndwi_bodies_raw, ndwi_warnings = fetch_ndwi_water(
            bb, dem, None, progress_cb=progress_cb
        )
        osm_bodies, structures, osm_warnings = osm_fut.result()

    warnings.extend(osm_warnings)
    osm_failed = any(("Overpass" in w) or ("OSM" in w and "失败" in w) for w in osm_warnings)

    # Merge NDWI components onto OSM bodies, skipping NDWI bodies that overlap OSM >50%.
    occupied = np.zeros(dem.shape, dtype=bool)
    for wb in osm_bodies:
        occupied |= wb.mask
    merged = list(osm_bodies)
    for wb in ndwi_bodies_raw:
        overlap = float((wb.mask & occupied).sum()) / max(1.0, float(wb.mask.sum()))
        if overlap > 0.5:
            continue
        wb.name = f"NDWI_{sum(1 for x in merged if x.name.startswith('NDWI_')) + 1}"
        merged.append(wb)
        occupied |= wb.mask
    warnings.extend(ndwi_warnings)

    union = np.zeros(dem.shape, dtype=bool)
    for wb in merged:
        if wb.mask.shape == union.shape:
            union |= wb.mask
    pixel_count = int(union.sum())
    ndwi_bodies = sum(1 for wb in merged if wb.name.startswith("NDWI_"))

    if pixel_count == 0:
        warnings.append("当前区域未识别出明显水面（可尝试切换水体模式或检查范围）")
    elif osm_failed:
        warnings.append(f"OSM 水系不可用，已使用 Sentinel-2 NDWI 识别水面（共 {pixel_count} 像素）。")
    elif ndwi_bodies:
        warnings.append(f"已结合 Sentinel-2 NDWI 补全水面（共 {pixel_count} 个水面像素）。")

    _report_progress(progress_cb, "water", 0.78, f"水体识别完成（{pixel_count} 像素）")
    return merged, structures, warnings


# ---------------------------------------------------------------------------
# Nominatim geocoding
# ---------------------------------------------------------------------------
def geocode_search(query: str, limit: int = 6) -> list[dict]:
    """Search places through Nominatim (cached for 7 days)."""
    q = (query or "").strip()
    if not q:
        return []
    limit = int(max(1, min(20, limit)))
    key = hashlib.sha256(f"{q.lower()}|{limit}".encode("utf-8")).hexdigest()[:24]
    cache_path = CACHE_DIR / f"geocode_{key}.json"
    cached = _read_json(cache_path)
    cached_results = cached.get("results") if cached else None
    qingyuan_station_query = "清原" in q and ("抽水蓄能" in q or "电站" in q)

    def is_qingyuan_result(item: dict) -> bool:
        address = item.get("address") or {}
        state = str(address.get("state") or "")
        try:
            lat, lon = float(item.get("lat")), float(item.get("lon"))
        except (TypeError, ValueError):
            return "辽宁" in state
        return "辽宁" in state or (41.7 <= lat <= 42.6 and 124.2 <= lon <= 125.6)

    cache_is_relevant = (
        not qingyuan_station_query
        or any(is_qingyuan_result(item) for item in (cached_results or []))
    )
    if (
        cached_results
        and cache_is_relevant
        and time.time() - float(cached.get("ts", 0)) < NOMINATIM_CACHE_TTL_S
    ):
        if qingyuan_station_query:
            return [item for item in cached_results if is_qingyuan_result(item)]
        return cached_results
    if cached and not cached_results and float(cached.get("negativeUntil") or 0.0) > time.time():
        return []

    lookup_query = q
    # Nominatim commonly does not index infrastructure names in Chinese.
    # Fall back to the county name users can select/zoom into instead of
    # returning an unhelpful empty search for this known station query.
    if qingyuan_station_query:
        lookup_query = "清原满族自治县, 抚顺市, 辽宁省"

    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={
                "q": lookup_query,
                "format": "jsonv2",
                "limit": limit,
                "accept-language": "zh-CN,en",
                "addressdetails": 1,
            },
            headers={"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,en"},
            timeout=NOMINATIM_TIMEOUT_S,
        )
        resp.raise_for_status()
        raw = resp.json()
    except Exception:
        return cached.get("results") if cached else []

    results = []
    for item in raw or []:
        try:
            bbox = [float(v) for v in item.get("boundingbox", [])]
        except (TypeError, ValueError):
            bbox = []
        results.append(
            {
                "displayName": item.get("display_name") or q,
                "name": item.get("name") or (item.get("display_name") or q).split(",")[0],
                "lat": float(item["lat"]) if item.get("lat") is not None else None,
                "lon": float(item["lon"]) if item.get("lon") is not None else None,
                # Nominatim order is [south, north, west, east]
                "boundingBox": bbox,
                "type": item.get("type"),
                "category": item.get("category"),
                "importance": item.get("importance"),
                "address": item.get("address") or {},
            }
        )
    cache_payload = {"ts": time.time(), "query": q, "results": results}
    if not results:
        cache_payload["negativeUntil"] = time.time() + NEGATIVE_CACHE_TTL_S
    _write_json(cache_path, cache_payload)
    return results


def reverse_geocode(lon: float, lat: float) -> dict[str, Any] | None:
    """Reverse-geocode ``(lon, lat)`` via Nominatim (4s timeout, 7-day cache).

    Returns ``{"lon": lon, "lat": lat, "name": ..., "displayName": ...}`` or
    ``None`` when offline, timed out, or unresolvable. Never raises.
    """
    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lon_f) and math.isfinite(lat_f)):
        return None
    if not (-180.0 <= lon_f <= 180.0 and -90.0 <= lat_f <= 90.0):
        return None

    key = hashlib.sha256(f"{lat_f:.5f},{lon_f:.5f}".encode("utf-8")).hexdigest()[:24]
    cache_path = CACHE_DIR / f"revgeo_{key}.json"
    cached = _read_json(cache_path)
    if cached and time.time() - float(cached.get("ts", 0)) < NOMINATIM_CACHE_TTL_S:
        res = cached.get("result")
        if isinstance(res, dict) and res.get("name"):
            return res
    if cached and float(cached.get("negativeUntil") or 0.0) > time.time():
        return None

    try:
        resp = requests.get(
            NOMINATIM_REVERSE_URL,
            params={
                "format": "jsonv2",
                "lat": f"{lat_f:.5f}",
                "lon": f"{lon_f:.5f}",
                "zoom": 12,
                "accept-language": "zh-CN,en",
                "addressdetails": 1,
            },
            headers={"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,en"},
            timeout=NOMINATIM_REVERSE_TIMEOUT_S,
        )
        resp.raise_for_status()
        item = resp.json()
    except Exception:
        return None

    if not isinstance(item, dict) or item.get("error"):
        try:
            _write_json(
                cache_path,
                {"ts": time.time(), "lon": lon_f, "lat": lat_f, "negativeUntil": time.time() + NEGATIVE_CACHE_TTL_S},
            )
        except Exception:
            pass
        return None

    address = item.get("address") or {}
    display_name = (item.get("display_name") or "").strip() or None
    name = (item.get("name") or "").strip()
    if not name and isinstance(address, dict):
        for k in (
            "town",
            "village",
            "suburb",
            "hamlet",
            "county",
            "city_district",
            "district",
            "city",
            "municipality",
            "state",
            "country",
        ):
            val = address.get(k)
            if isinstance(val, str) and val.strip():
                name = val.strip()
                break
    if not name and display_name:
        name = display_name.split(",")[0].strip()

    if not name:
        return None

    result = {
        "lon": round(lon_f, 6),
        "lat": round(lat_f, 6),
        "name": name,
        "displayName": display_name or name,
        "address": address,
    }
    try:
        _write_json(
            cache_path,
            {"ts": time.time(), "lon": lon_f, "lat": lat_f, "result": result},
        )
    except Exception:
        pass
    return result
