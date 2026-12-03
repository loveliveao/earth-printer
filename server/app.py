#!/usr/bin/env python3
"""FastAPI backend for the Earth Printer web app.

Endpoints
---------
GET  /api/health                 – palettes, presets, capability probe
GET  /api/geocode?q=&limit=       – cached Nominatim proxy
POST /api/preview                – DEM + water preview grid (base64 float32 / uint8)
POST /api/satellite              – Sentinel-2 true-colour JPEG preview (base64)
POST /api/export                 – queue a 3MF / STL / GLB / GLB+satellite export job
GET  /api/jobs/{jobId}           – job status + result metadata
GET  /api/jobs/{jobId}/download  – finished artefact download

Run with ``server/run.sh`` (port 8765). The optional Vite build in
``web/dist`` is served as an SPA fallback without shadowing ``/api/*``.
"""
from __future__ import annotations

import base64
import math
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, field_validator

import data_fetcher
from base_ring import BaseRingConfig
from data_fetcher import ATTRIBUTION, normalize_bounds
from engine import (
    PALETTES,
    BuildConfig,
    WaterBody,
    build_terrain_model,
    check_manifold,
    export_3mf_bytes,
    export_glb_bytes,
    export_stl_bytes,
    ground_size_m,
    prepare_water_relief,
    sanitize_dem,
)

SERVER_DIR = Path(__file__).resolve().parent
WEB_DIST = SERVER_DIR.parent / "web" / "dist"
JOBS_DIR = SERVER_DIR / ".jobs"

JOB_TTL_S = 3600  # finished jobs are reaped after one hour
MAX_CONCURRENT_EXPORTS = 2

PRESETS = [
    {"id": "pushihe", "name": "蒲石河抽水蓄能电站", "bounds": [124.643, 40.383, 124.712, 40.432]},
    {"id": "tianhuangping", "name": "天荒坪抽水蓄能电站", "bounds": [119.56, 30.44, 119.63, 30.50]},
    {"id": "fuji", "name": "富士山", "bounds": [138.65, 35.29, 138.81, 35.43]},
    {"id": "yulong", "name": "玉龙雪山", "bounds": [100.12, 27.04, 100.24, 27.14]},
]

FORMAT_INFO = {
    "3mf": {"ext": "3mf", "media": "model/3mf"},
    "stl": {"ext": "stl", "media": "model/stl"},
    "glb": {"ext": "glb", "media": "model/gltf-binary"},
    "glb-satellite": {"ext": "glb", "media": "model/gltf-binary"},
}

EXPORT_FORMATS = ["3mf", "stl", "glb", "glb-satellite"]
WATER_MODES = ["auto", "ndwi", "osm", "none"]

app = FastAPI(title="Earth Printer API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_EXPORTS * 2, thread_name_prefix="export")
_export_sem = threading.BoundedSemaphore(MAX_CONCURRENT_EXPORTS)
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


# ---------------------------------------------------------------------------
# request models
# ---------------------------------------------------------------------------
class BoundsMixin(BaseModel):
    bounds: list[float] = Field(..., description="[west, south, east, north]")

    @field_validator("bounds")
    @classmethod
    def _check_bounds(cls, value: list[float]) -> list[float]:
        if len(value) != 4:
            raise ValueError("bounds must be [west, south, east, north]")
        return [float(v) for v in value]


class PreviewRequest(BoundsMixin):
    cols: int = 256
    waterMode: Literal["auto", "osm", "ndwi", "none"] = "auto"
    includeDams: bool = True
    includeBuildings: bool = False


class SatelliteRequest(BoundsMixin):
    maxPx: int = 1024
    provider: Literal["sentinel2", "jl1", "esri"] = "sentinel2"
    jl1Mk: str | None = None
    jl1Tk: str | None = None
    jl1Url: str | None = None


class BaseRingRequest(BaseModel):
    enabled: bool = False
    widthMm: float = 10.0
    heightMm: float = 5.0
    textHeightMm: float = 0.6
    style: Literal["raised", "engraved", "flat"] = "raised"
    showCoords: bool = True
    showScale: bool = True
    showSouth: bool = True
    customLabel: str = ""
    ringColor: str = "#2B3138"
    textColor: str = "#E6ECEA"


class ExportRequest(BoundsMixin):
    shapeMode: Literal["rect", "circle", "hexagon"] = "rect"
    cols: int = 384
    modelSizeMm: float = 150.0
    baseMm: float = 7.0
    zScale: float = 1.4
    paletteId: str = "clean-3"
    thresholdsM: list[float] | None = None
    customColors: list[str] | None = None
    waterMode: Literal["auto", "osm", "ndwi", "none"] = "auto"
    includeDams: bool = True
    includeBuildings: bool = False
    smoothContours: bool = True
    format: Literal["3mf", "stl", "glb", "glb-satellite"] = "3mf"
    satelliteProvider: Literal["sentinel2", "jl1", "esri"] = "sentinel2"
    jl1Mk: str | None = None
    jl1Tk: str | None = None
    jl1Url: str | None = None
    title: str = "EarthPrinter_Model"
    baseRing: BaseRingRequest | None = None


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _clamp_int(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(value)))


def _clamp_float(value: float, lo: float, hi: float) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return lo
    if not math.isfinite(value):
        return lo
    return max(lo, min(hi, value))


def _b64_f32(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype="<f4").tobytes()).decode("ascii")


def _b64_u8(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).decode("ascii")


def _empty_fc() -> dict:
    return {"type": "FeatureCollection", "features": []}


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _palette_payload() -> list[dict[str, Any]]:
    out = []
    for pid, pal in PALETTES.items():
        terrain = [
            {"slot": i, "name": name, "hex": hex_}
            for i, (name, hex_) in enumerate(pal["terrain_colors"])
        ]
        water = pal.get("water_color")
        out.append(
            {
                "id": pid,
                "name": pal["name"],
                "fractions": [float(f) for f in pal.get("fractions", [])],
                "terrainColors": terrain,
                "waterColor": {"name": water[0], "hex": water[1]} if water else None,
                "baseSlot": int(pal.get("base_slot", 0)),
            }
        )
    return out


def _sanitize_title(raw: str | None) -> str:
    cleaned = "".join(
        ch if (ch.isalnum() or ch in "-_") else "_"
        for ch in (raw or "EarthPrinter_Model").strip()
    )
    cleaned = re.sub(r"_+", "_", cleaned).strip("._-")[:80]
    return cleaned or "EarthPrinter_Model"


def _collect_water(
    bounds: tuple[float, float, float, float],
    dem: np.ndarray,
    water_mode: str,
    include_dams: bool,
    include_buildings: bool,
    progress_cb: Callable[[str, float, str], None] | None = None,
) -> tuple[list[WaterBody], dict, list[str]]:
    """Resolve the water/structures for a request, degrading to DEM-only."""
    if water_mode == "none":
        return [], _empty_fc(), []

    if water_mode == "auto":
        return data_fetcher.resolve_water_auto(
            bounds,
            dem,
            include_dams=include_dams,
            include_buildings=include_buildings,
            progress_cb=progress_cb,
        )

    if progress_cb:
        progress_cb("water", 0.3, "查询 OSM 水系...")
    osm_bodies, structures, warnings = data_fetcher.fetch_osm_features(
        bounds,
        True,
        include_dams,
        include_buildings,
        dem=dem,
        progress_cb=progress_cb,
    )
    if water_mode == "osm":
        return osm_bodies, structures, warnings

    merged, ndwi_warnings = data_fetcher.fetch_ndwi_water(
        bounds, dem, osm_bodies, progress_cb=progress_cb
    )
    return merged, structures, list(warnings) + list(ndwi_warnings)


def _validate_preview_water(
    dem_preview: np.ndarray,
    clean_wbs: list[tuple[WaterBody, np.ndarray, float | None]],
    supports: list[np.ndarray] | None = None,
    tolerance_m: float = 0.05,
) -> dict[str, Any]:
    bodies_info: list[dict[str, Any]] = []
    max_dev_m = 0.0
    for idx, (wb, m, lvl) in enumerate(clean_wbs):
        if wb.kind != "flat" or lvl is None:
            continue
        region = (
            supports[idx]
            if (supports is not None and idx < len(supports) and supports[idx].shape == dem_preview.shape)
            else m
        )
        if not region.any():
            continue
        vals = dem_preview[region].astype(np.float64)
        dev = float(np.max(np.abs(vals - float(lvl))))
        max_dev_m = max(max_dev_m, dev)
        bodies_info.append(
            {
                "name": wb.name,
                "levelM": round(float(lvl), 2),
                "pixelCount": int(region.sum()),
                "maxElevDeviationM": round(dev, 5),
                "isHorizontal": bool(dev <= tolerance_m),
            }
        )
    passed = all(b["isHorizontal"] for b in bodies_info) if bodies_info else True
    return {
        "checked": True,
        "passed": bool(passed),
        "flatWaterCount": len(bodies_info),
        "maxElevDeviationM": round(max_dev_m, 5),
        "toleranceM": float(tolerance_m),
        "bodies": bodies_info,
    }


def build_preview_payload(
    req: PreviewRequest,
    bounds: tuple[float, float, float, float],
    progress_cb: Callable[[str, float, str], None] | None = None,
) -> dict[str, Any]:
    """Build the unchanged synchronous preview payload, optionally reporting stages."""
    cols = _clamp_int(req.cols, 64, 320)
    try:
        dem, meta = data_fetcher.fetch_dem(bounds, cols, progress_cb=progress_cb)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"选区无效：{exc}") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"DEM 高程数据获取失败：{exc}") from exc

    dem = sanitize_dem(dem)
    try:
        bodies, _structures, warnings = _collect_water(
            bounds, dem, req.waterMode, req.includeDams, req.includeBuildings, progress_cb
        )
    except Exception as exc:
        bodies, warnings = [], [f"水系识别失败，已按无水体显示：{exc}"]

    dem_preview = dem.astype(np.float32).copy()
    if req.waterMode != "none" and bodies:
        relief_m, clean_wbs, _phis, supports = prepare_water_relief(
            dem_preview, bodies, smooth_contours=True
        )
        dem_preview = relief_m.astype(np.float32)
        water_validation = _validate_preview_water(
            dem_preview, clean_wbs, supports=supports, tolerance_m=0.05
        )
    else:
        water_validation = {
            "checked": True,
            "passed": True,
            "flatWaterCount": 0,
            "maxElevDeviationM": 0.0,
            "toleranceM": 0.05,
            "bodies": [],
        }

    water_mask = np.zeros(dem_preview.shape, dtype=bool)
    for wb in bodies:
        if wb.mask.shape == dem_preview.shape:
            water_mask |= wb.mask

    if progress_cb:
        progress_cb("payload", 0.9, "构建预览网格载荷...")
    gw, gh = ground_size_m(bounds)
    rows, cols_actual = dem_preview.shape
    payload = {
        "bounds": list(bounds),
        "rows": int(rows),
        "cols": int(cols_actual),
        "groundWidthM": round(gw, 1),
        "groundHeightM": round(gh, 1),
        "minElevM": round(float(np.min(dem_preview)), 2),
        "maxElevM": round(float(np.max(dem_preview)), 2),
        "demF32Base64": _b64_f32(dem_preview),
        "waterMaskU8Base64": _b64_u8(water_mask.astype(np.uint8)),
        "waterPixelCount": int((water_mask > 0).sum()),
        "waterModeUsed": req.waterMode,
        "waterLevels": _water_levels(bodies, dem_preview),
        "waterValidation": water_validation,
        "warnings": _dedupe(warnings),
        "attribution": ATTRIBUTION,
        "meta": meta,
    }
    if progress_cb:
        progress_cb("done", 0.98, "预览数据构建完成")
    return payload


def _water_levels(bodies: list[WaterBody], dem: np.ndarray) -> list[dict[str, Any]]:
    levels = []
    for wb in bodies:
        level = None
        if wb.kind == "flat":
            if wb.level_m is not None:
                level = float(wb.level_m)
            elif wb.mask.any():
                level = float(np.median(dem[wb.mask]))
        levels.append(
            {
                "name": wb.name,
                "kind": wb.kind,
                "levelM": round(level, 2) if level is not None else None,
            }
        )
    return levels


def _cleanup_jobs() -> None:
    now = time.time()
    stale: list[str] = []
    with _jobs_lock:
        for job_id, job in _jobs.items():
            if job["status"] in ("done", "error") and now - job.get("updatedAt", now) > JOB_TTL_S:
                stale.append(job_id)
        for job_id in stale:
            _jobs.pop(job_id, None)
        active_ids = set(_jobs.keys())
    for job_id in stale:
        shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
    if JOBS_DIR.is_dir():
        try:
            for entry in JOBS_DIR.iterdir():
                if entry.is_dir() and entry.name not in active_ids:
                    try:
                        if now - entry.stat().st_mtime > JOB_TTL_S:
                            shutil.rmtree(entry, ignore_errors=True)
                    except OSError:
                        pass
        except OSError:
            pass


def _update_job(job_id: str, **fields: Any) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.update(fields)
            job["updatedAt"] = time.time()


# ---------------------------------------------------------------------------
# health / geocode
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "earth-printer",
        "version": app.version,
        "palettes": _palette_payload(),
        "presets": PRESETS,
        "formats": list(EXPORT_FORMATS),
        "waterModes": list(WATER_MODES),
        "satelliteProviders": data_fetcher.satellite_providers_info(),
        "attribution": ATTRIBUTION,
    }


@app.get("/api/geocode")
def geocode(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(6, ge=1, le=20),
) -> dict[str, Any]:
    results = data_fetcher.geocode_search(q, limit)
    return {"query": q, "results": results}


@app.get("/api/reverse-geocode")
def reverse_geocode(
    lon: float = Query(..., ge=-180.0, le=180.0),
    lat: float = Query(..., ge=-90.0, le=90.0),
) -> dict[str, Any]:
    info = data_fetcher.reverse_geocode(lon, lat)
    if not info:
        return {
            "lon": round(float(lon), 6),
            "lat": round(float(lat), 6),
            "name": None,
            "displayName": None,
        }
    return {
        "lon": info.get("lon", round(float(lon), 6)),
        "lat": info.get("lat", round(float(lat), 6)),
        "name": info.get("name"),
        "displayName": info.get("displayName"),
    }


# ---------------------------------------------------------------------------
# preview
# ---------------------------------------------------------------------------
@app.post("/api/preview")
def preview(req: PreviewRequest) -> dict[str, Any]:
    try:
        bounds = normalize_bounds(req.bounds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"选区无效：{exc}") from exc

    return build_preview_payload(req, bounds)


def _job_progress_callback(job_id: str, started: float) -> Callable[[str, float, str], None]:
    def report(stage: str, progress: float, message: str) -> None:
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job is None or job.get("status") in ("done", "error"):
                return
            elapsed = max(0.0, time.monotonic() - started)
            line = f"[{elapsed:.1f}s] {message}"
            job["status"] = "running"
            job["stage"] = stage
            job["progress"] = max(float(job.get("progress") or 0.0), min(0.99, float(progress)))
            job["message"] = message
            job.setdefault("logs", []).append(line)
            job["updatedAt"] = time.time()
    return report


def _new_job(job_id: str, request: dict[str, Any], message: str) -> None:
    now = time.time()
    _jobs[job_id] = {
        "jobId": job_id,
        "status": "queued",
        "stage": "queued",
        "progress": 0.0,
        "message": message,
        "logs": ["[0.0s] " + message],
        "result": None,
        "createdAt": now,
        "updatedAt": now,
        "request": request,
    }


def _run_preview_job(job_id: str, req: PreviewRequest) -> None:
    started = time.monotonic()
    cb = _job_progress_callback(job_id, started)
    try:
        bounds = normalize_bounds(req.bounds)
        payload = build_preview_payload(req, bounds, progress_cb=cb)
        elapsed = time.monotonic() - started
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job is not None:
                message = "预览生成完成"
                job.update(
                    status="done",
                    stage="done",
                    progress=1.0,
                    message=message,
                    result=payload,
                    updatedAt=time.time(),
                )
                job.setdefault("logs", []).append(f"[{elapsed:.1f}s] {message}")
    except Exception as exc:
        elapsed = time.monotonic() - started
        message = str(exc)
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job is not None:
                job.update(
                    status="error",
                    stage="error",
                    progress=1.0,
                    message=message,
                    error=message,
                    updatedAt=time.time(),
                )
                job.setdefault("logs", []).append(f"[{elapsed:.1f}s] 预览生成失败：{message}")


@app.post("/api/preview/jobs")
def preview_job(req: PreviewRequest) -> dict[str, Any]:
    try:
        normalize_bounds(req.bounds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"选区无效：{exc}") from exc
    _cleanup_jobs()
    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _new_job(job_id, {"waterMode": req.waterMode, "cols": req.cols}, "预览任务已加入后台队列")
    _executor.submit(_run_preview_job, job_id, req)
    with _jobs_lock:
        job = _jobs[job_id]
        return {
            "jobId": job_id,
            "status": job["status"],
            "stage": job["stage"],
            "progress": job["progress"],
            "message": job["message"],
            "logs": list(job["logs"]),
        }


# ---------------------------------------------------------------------------
# satellite preview (Sentinel-2 / 吉林一号 / Esri World Imagery)
# ---------------------------------------------------------------------------
@app.get("/api/tiles/jl1/{z}/{x}/{y}")
def jl1_tile_proxy(
    z: int,
    x: int,
    y: int,
    mk: str | None = Query(default=None),
    tk: str | None = Query(default=None),
    url: str | None = Query(default=None),
) -> Response:
    try:
        blob, ctype = data_fetcher.fetch_jl1_tile_bytes(
            z, x, y, jl1_mk=mk, jl1_tk=tk, jl1_url=url
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"吉林一号瓦片代理失败：{exc}") from exc
    return Response(
        content=blob,
        media_type=ctype,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.post("/api/satellite")
def satellite(req: SatelliteRequest) -> dict[str, Any]:
    try:
        bounds = normalize_bounds(req.bounds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"选区无效：{exc}") from exc

    max_px = _clamp_int(req.maxPx, 256, 1536)
    try:
        jpeg, meta = data_fetcher.fetch_satellite_by_provider(
            bounds,
            max_px,
            provider=req.provider,
            jl1_mk=req.jl1Mk,
            jl1_tk=req.jl1Tk,
            jl1_url=req.jl1Url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数无效：{exc}") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"卫星影像获取失败：{exc}") from exc

    width = 0
    height = 0
    try:
        width = int(meta.get("width") or 0)
        height = int(meta.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if not width or not height:
        width, height = data_fetcher.jpeg_dimensions(jpeg)

    cloud_raw = meta.get("cloudCover")
    if cloud_raw is None:
        cloud_raw = meta.get("cloud_cover")
    if cloud_raw is None:
        cloud_raw = meta.get("cloud")
    cloud_cover = None
    if cloud_raw is not None:
        try:
            cloud_cover = float(cloud_raw)
        except (TypeError, ValueError):
            cloud_cover = None

    return {
        "bounds": list(bounds),
        "width": int(width),
        "height": int(height),
        "provider": meta.get("provider") or req.provider,
        "zoom": meta.get("zoom"),
        "tileCount": meta.get("tileCount"),
        "sceneId": meta.get("sceneId") or meta.get("scene_id") or meta.get("id"),
        "datetime": meta.get("datetime") or meta.get("date"),
        "cloudCover": cloud_cover,
        "imageJpegBase64": base64.b64encode(jpeg).decode("ascii"),
        "attribution": meta.get("attribution") or data_fetcher.SATELLITE_ATTRIBUTION,
    }


# ---------------------------------------------------------------------------
# export jobs
# ---------------------------------------------------------------------------
def export_model(
    dem: np.ndarray,
    bounds: tuple[float, float, float, float],
    req: ExportRequest,
    bodies: list[WaterBody],
    structures: dict,
    progress_cb: Callable[[str, float, str], None] | None = None,
) -> tuple[dict[str, Any], bytes, str]:
    if req.paletteId not in PALETTES:
        raise RuntimeError(f"未知的配色方案「{req.paletteId}」，请在设置中重新选择配色")
    safe_title = _sanitize_title(req.title)
    base_ring_cfg = None
    if req.baseRing is not None and req.baseRing.enabled:
        base_ring_cfg = BaseRingConfig(
            enabled=True,
            width_mm=_clamp_float(req.baseRing.widthMm, 6.0, 24.0),
            height_mm=_clamp_float(req.baseRing.heightMm, 2.0, 15.0),
            text_height_mm=_clamp_float(req.baseRing.textHeightMm, 0.3, 1.5),
            style=req.baseRing.style,
            show_coords=bool(req.baseRing.showCoords),
            show_scale=bool(req.baseRing.showScale),
            show_south=bool(req.baseRing.showSouth),
            custom_label=(req.baseRing.customLabel or "").strip()[:24],
            ring_color=req.baseRing.ringColor,
            text_color=req.baseRing.textColor,
        )
    cfg = BuildConfig(
        bounds=bounds,
        shape_mode=req.shapeMode,
        model_size_mm=_clamp_float(req.modelSizeMm, 80.0, 300.0),
        base_mm=_clamp_float(req.baseMm, 2.0, 20.0),
        z_scale=_clamp_float(req.zScale, 0.2, 3.6),
        palette_id=req.paletteId,
        thresholds_m=req.thresholdsM,
        custom_colors=req.customColors,
        smooth_contours=bool(req.smoothContours),
        title=safe_title,
        base_ring=base_ring_cfg,
    )
    if progress_cb:
        progress_cb("mesh", 0.82, "构建三维地形与水体网格...")
    try:
        model = build_terrain_model(
            dem,
            cfg,
            water_bodies=bodies,
            structures_fc=structures if structures.get("features") else None,
        )
    except Exception as exc:
        raise RuntimeError(f"地形建模失败（可能是选区过小或水体异常）：{exc}") from exc

    if progress_cb:
        progress_cb("export", 0.91, f"生成 {req.format.upper()} 模型文件...")
    if req.format == "3mf":
        try:
            payload = export_3mf_bytes(model, safe_title)
        except Exception as exc:
            raise RuntimeError(f"3MF 导出失败：{exc}") from exc
    elif req.format == "stl":
        try:
            payload = export_stl_bytes(model, safe_title)
        except Exception as exc:
            raise RuntimeError(f"STL 导出失败：{exc}") from exc
    elif req.format == "glb-satellite":
        try:
            jpeg_bytes, _sat_meta = data_fetcher.fetch_satellite_by_provider(
                bounds,
                1280,
                provider=req.satelliteProvider,
                jl1_mk=req.jl1Mk,
                jl1_tk=req.jl1Tk,
                jl1_url=req.jl1Url,
            )
        except Exception as exc:
            raise RuntimeError(f"卫星影像贴图获取失败：{exc}") from exc
        try:
            payload = export_glb_bytes(model, texture_jpeg=jpeg_bytes)
        except TypeError as exc:
            raise RuntimeError(f"当前引擎不支持卫星贴图导出：{exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"GLB 卫星贴图导出失败：{exc}") from exc
    else:
        try:
            payload = export_glb_bytes(model)
        except Exception as exc:
            raise RuntimeError(f"GLB 导出失败：{exc}") from exc
    return model, payload, safe_title


def _run_export(job_id: str, req: ExportRequest) -> None:
    started = time.monotonic()
    cb = _job_progress_callback(job_id, started)
    with _export_sem:
        cb("start", 0.02, "开始生成模型...")
        try:
            try:
                bounds = normalize_bounds(req.bounds)
            except ValueError as exc:
                raise RuntimeError(f"选区无效：{exc}") from exc

            cols = _clamp_int(req.cols, 128, 512)
            try:
                dem, _meta = data_fetcher.fetch_dem(bounds, cols, progress_cb=cb)
            except ValueError as exc:
                raise RuntimeError(f"选区无效：{exc}") from exc
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError(f"DEM 高程数据获取失败：{exc}") from exc

            dem = sanitize_dem(dem)
            try:
                bodies, structures, warnings = _collect_water(
                    bounds,
                    dem,
                    req.waterMode,
                    req.includeDams,
                    req.includeBuildings,
                    progress_cb=cb,
                )
            except Exception as exc:
                bodies, structures = [], _empty_fc()
                warnings = [f"水系识别失败，已按无水体导出：{exc}"]

            model, payload, safe_title = export_model(
                dem, bounds, req, bodies, structures, progress_cb=cb
            )
            bad_edges, bad_half_edges = check_manifold(model["faces"])

            fmt = FORMAT_INFO[req.format]
            filename = f"{safe_title}.{fmt['ext']}"
            job_dir = JOBS_DIR / job_id
            job_dir.mkdir(parents=True, exist_ok=True)
            file_path = job_dir / filename
            file_path.write_bytes(payload)

            _update_job(
                job_id,
                status="done",
                stage="done",
                progress=1.0,
                message="模型导出完成",
                logs=_job_logs_with_completion(job_id, started, "模型导出完成"),
                result={
                    "jobId": job_id,
                    "format": req.format,
                    "fileName": filename,
                    "fileSize": len(payload),
                    "downloadUrl": f"/api/jobs/{job_id}/download",
                    "warnings": _dedupe(warnings),
                    "manifold": {"badEdges": bad_edges, "badHalfEdges": bad_half_edges},
                    "meta": model["meta"],
                    "waterValidation": model["meta"].get("water_validation"),
                    "thresholdsM": model["thresholds_m"],
                    "palette": [{"name": n, "hex": h} for n, h in model["palette"]],
                    "shapeMode": req.shapeMode,
                    "waterMode": req.waterMode,
                    "attribution": ATTRIBUTION,
                },
            )
        except Exception as exc:  # keep the worker alive, surface a clean error
            elapsed = max(0.0, time.monotonic() - started)
            with _jobs_lock:
                job = _jobs.get(job_id)
                if job is not None:
                    message = f"模型导出失败：{exc}"
                    job.update(
                        status="error",
                        stage="error",
                        progress=1.0,
                        message=str(exc),
                        error=str(exc),
                        updatedAt=time.time(),
                    )
                    job.setdefault("logs", []).append(f"[{elapsed:.1f}s] {message}")


def _job_logs_with_completion(job_id: str, started: float, message: str) -> list[str]:
    elapsed = max(0.0, time.monotonic() - started)
    with _jobs_lock:
        job = _jobs.get(job_id)
        logs = list(job.get("logs") or []) if job else []
    logs.append(f"[{elapsed:.1f}s] {message}")
    return logs


@app.post("/api/export")
def export(req: ExportRequest) -> dict[str, Any]:
    try:
        normalize_bounds(req.bounds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.paletteId not in PALETTES:
        raise HTTPException(status_code=400, detail=f"unknown paletteId: {req.paletteId}")

    _cleanup_jobs()
    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _new_job(
            job_id,
            {
                "format": req.format,
                "shapeMode": req.shapeMode,
                "waterMode": req.waterMode,
                "paletteId": req.paletteId,
            },
            "模型导出任务已加入后台队列",
        )
    _executor.submit(_run_export, job_id, req)
    return {"jobId": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    _cleanup_jobs()
    with _jobs_lock:
        job = dict(_jobs.get(job_id) or {})
        if job:
            job["logs"] = list(job.get("logs") or [])
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str) -> FileResponse:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        if job.get("status") != "done":
            raise HTTPException(status_code=409, detail=f"job is {job.get('status')}")
        result = dict(job.get("result") or {})

    filename = result.get("fileName") or "model.bin"
    path = JOBS_DIR / job_id / filename
    if not path.is_file():
        raise HTTPException(status_code=410, detail="artefact expired")
    media_type = FORMAT_INFO.get(result.get("format", ""), {}).get("media", "application/octet-stream")
    return FileResponse(path, filename=filename, media_type=media_type)


# ---------------------------------------------------------------------------
# optional static SPA (only when web/dist exists)
# ---------------------------------------------------------------------------
if WEB_DIST.is_dir():
    _dist_root = WEB_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="not found")
        candidate = (_dist_root / full_path).resolve()
        if candidate.is_file() and _dist_root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_dist_root / "index.html")
else:

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "Earth Printer API",
            "hint": "POST /api/preview or POST /api/export; build web/dist to serve the SPA.",
            "docs": "/docs",
        }
