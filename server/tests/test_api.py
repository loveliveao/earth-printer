#!/usr/bin/env python3
"""End-to-end API tests for the Earth Printer backend.

Network fetchers are mocked with deterministic synthetic data so the tests run
offline, while ``engine.py`` executes for real (mesh build + export bytes).
Run with::

    python3 server/tests/test_api.py

or ``python3 -m pytest server/tests/test_api.py``.
"""
from __future__ import annotations

import base64
import inspect
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
for _p in (
    SERVER,
    SERVER / ".deps",
    ROOT / "print" / ".deps",
    ROOT / "print" / "research" / "_env" / "site",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from fastapi.testclient import TestClient  # noqa: E402
from unittest import mock  # noqa: E402

import data_fetcher  # noqa: E402
import app as app_module  # noqa: E402
from base_ring import BaseRingConfig, _char_glyph, _load_font_properties  # noqa: E402
from engine import (  # noqa: E402
    BuildConfig,
    WaterBody,
    build_terrain_model,
    check_manifold,
    export_3mf_bytes,
    ground_size_m,
)

BOUNDS = (100.12, 27.04, 100.20, 27.10)  # 玉龙雪山 area, ~8.1 km x 6.6 km
BASE_COLS = 96


def make_rows(cols: int) -> int:
    gw, gh = ground_size_m(BOUNDS)
    return max(16, int(round((cols - 1) * (gh / gw))) + 1)


def synthetic_dem(cols: int = BASE_COLS) -> np.ndarray:
    rows = make_rows(cols)
    yy, xx = np.mgrid[0:rows, 0:cols]
    x = (xx / max(cols - 1, 1)) * 2.0 - 1.0
    y = (yy / max(rows - 1, 1)) * 2.0 - 1.0
    dem = (
        3000.0
        + 900.0 * np.exp(-(((x - 0.25) ** 2) / 0.22 + ((y + 0.10) ** 2) / 0.26))
        + 420.0 * np.exp(-(((x + 0.30) ** 2) / 0.16 + ((y - 0.38) ** 2) / 0.20))
    )
    lake = (x < -0.55) & (np.abs(y) < 0.25)
    dem[lake] = 3050.0
    return dem.astype(np.float32)


def lake_mask(shape) -> np.ndarray:
    rows, cols = shape
    yy, xx = np.mgrid[0:rows, 0:cols]
    x = (xx / max(cols - 1, 1)) * 2.0 - 1.0
    y = (yy / max(rows - 1, 1)) * 2.0 - 1.0
    return (x < -0.55) & (np.abs(y) < 0.25)


def river_mask(shape) -> np.ndarray:
    rows, cols = shape
    yy, xx = np.mgrid[0:rows, 0:cols]
    x = (xx / max(cols - 1, 1)) * 2.0 - 1.0
    y = (yy / max(rows - 1, 1)) * 2.0 - 1.0
    return (np.abs(x - 0.58) < 0.035) & (y > -0.75)


def fake_fetch_dem(bounds, cols=256, progress_cb=None):
    if progress_cb:
        progress_cb("dem", 0.04, "检查模拟 DEM 缓存...")
    dem = synthetic_dem(int(cols))
    gw, gh = ground_size_m(tuple(bounds))
    meta = {
        "bounds": list(bounds),
        "rows": int(dem.shape[0]),
        "cols": int(dem.shape[1]),
        "groundWidthM": round(gw, 2),
        "groundHeightM": round(gh, 2),
        "minElevM": float(dem.min()),
        "maxElevM": float(dem.max()),
        "tiles": ["mock"],
        "validFraction": 1.0,
        "source": "mock",
    }
    if progress_cb:
        progress_cb("dem", 0.25, "模拟 DEM 读取完成")
    return dem, meta


def dam_feature() -> dict:
    ring = [
        (100.135, 27.050),
        (100.145, 27.050),
        (100.145, 27.052),
        (100.135, 27.052),
        (100.135, 27.050),
    ]
    return {
        "type": "Feature",
        "properties": {"name": "Mock Dam", "height_m": 20.0, "kind": "dam"},
        "geometry": {"type": "Polygon", "coordinates": [[list(c) for c in ring]]},
    }


def fake_fetch_osm(
    bounds,
    include_water=True,
    include_dams=True,
    include_buildings=False,
    dem=None,
    timeout_s=None,
    progress_cb=None,
):
    if progress_cb:
        progress_cb("osm", 0.36, "模拟 Overpass 查询...")
    shape = dem.shape if dem is not None else (make_rows(BASE_COLS), BASE_COLS)
    bodies = [
        WaterBody(name="Mock Lake", mask=lake_mask(shape), kind="flat", level_m=3050.0),
        WaterBody(name="Mock River", mask=river_mask(shape), kind="river"),
    ]
    features = [dam_feature()] if include_dams else []
    warnings = ["OSM mocked for tests"] if include_buildings else []
    if progress_cb:
        progress_cb("osm", 0.48, "OSM 模拟数据完成")
    return bodies, {"type": "FeatureCollection", "features": features}, warnings


def jpeg_fixture(width: int = 1536, height: int = 1024) -> bytes:
    """Minimal JPEG byte string with SOI/APP0/SOF0/EOI so SOF parsing works."""
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width) + b"\x03\x01\x11\x00\x02\x11\x01\x03\x11\x01"
    scan = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00" + b"\x12\x34" * 8 + b"\xff\xd9"
    return b"\xff\xd8" + app0 + sof0 + scan


def fake_satellite_meta() -> dict:
    return {
        "sceneId": "S2B_MSIL2A_MOCK",
        "datetime": "2025-06-01T03:12:00Z",
        "cloudCover": 4.2,
        "width": 1536,
        "height": 1024,
        "bounds": list(BOUNDS),
    }


def build_fake_glb(jpeg: bytes) -> bytes:
    """Minimal valid GLB whose BIN chunk embeds ``jpeg`` as image 0."""
    import json as _json

    jpeg_padded = jpeg + b"\x00" * ((4 - len(jpeg) % 4) % 4)
    gltf = {
        "asset": {"version": "2.0", "generator": "test-fake"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"sampler": 0, "source": 0}],
        "samplers": [{}],
        "images": [{"bufferView": 0, "mimeType": "image/jpeg"}],
        "buffers": [{"byteLength": len(jpeg_padded)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(jpeg)}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}
        ],
    }
    json_bytes = _json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(jpeg_padded)
    return (
        b"glTF"
        + struct.pack("<II", 2, total)
        + struct.pack("<I", len(json_bytes))
        + b"JSON"
        + json_bytes
        + struct.pack("<I", len(jpeg_padded))
        + b"BIN\x00"
        + jpeg_padded
    )


def fake_fetch_ndwi(bounds, dem, existing_water_masks=None, progress_cb=None):
    if progress_cb:
        progress_cb("ndwi", 0.55, "模拟 Sentinel-2 NDWI...")
    existing = [w for w in (existing_water_masks or []) if isinstance(w, WaterBody)]
    extra_mask = lake_mask(dem.shape) & ~(
        np.logical_or.reduce([w.mask for w in existing]) if existing else np.zeros(dem.shape, bool)
    )
    bodies = list(existing)
    if extra_mask.sum() >= 16:
        bodies.append(WaterBody(name="NDWI_1", mask=extra_mask, kind="flat", level_m=3050.0))
    if progress_cb:
        progress_cb("ndwi", 0.76, "NDWI 模拟识别完成")
    return bodies, ["NDWI mocked for tests"]


class EarthPrinterApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_fetch_ndwi = staticmethod(data_fetcher.fetch_ndwi_water)
        cls.real_geocode_search = staticmethod(data_fetcher.geocode_search)
        cls.patchers = [
            mock.patch.object(data_fetcher, "fetch_dem", side_effect=fake_fetch_dem),
            mock.patch.object(data_fetcher, "fetch_osm_features", side_effect=fake_fetch_osm),
            mock.patch.object(data_fetcher, "fetch_ndwi_water", side_effect=fake_fetch_ndwi),
            mock.patch.object(
                data_fetcher,
                "geocode_search",
                side_effect=lambda q, limit=6: [
                    {
                        "displayName": f"{q} (mock)",
                        "lat": 27.1,
                        "lon": 100.2,
                        "boundingBox": [27.0, 27.2, 100.1, 100.3],
                        "type": "peak",
                        "category": "natural",
                    }
                ],
            ),
        ]
        for p in cls.patchers:
            p.start()
        cls.client = TestClient(app_module.app)

    @classmethod
    def tearDownClass(cls):
        for p in cls.patchers:
            p.stop()

    # -- helpers ---------------------------------------------------------
    def wait_job(self, job_id: str, timeout: float = 180.0) -> dict:
        deadline = time.time() + timeout
        last = {}
        while time.time() < deadline:
            resp = self.client.get(f"/api/jobs/{job_id}")
            self.assertEqual(resp.status_code, 200, resp.text)
            last = resp.json()
            if last.get("status") in ("done", "error"):
                return last
            time.sleep(0.2)
        self.fail(f"job {job_id} timed out; last={last}")

    def run_export(self, **overrides) -> dict:
        payload = {
            "bounds": list(BOUNDS),
            "cols": 112,
            "modelSizeMm": 110,
            "baseMm": 6,
            "zScale": 1.4,
            "paletteId": "clean-3",
            "smoothContours": True,
            "title": "test-model",
        }
        payload.update(overrides)
        resp = self.client.post("/api/export", json=payload)
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIn("jobId", body)
        self.assertEqual(body["status"], "queued")
        result = self.wait_job(body["jobId"])
        self.assertEqual(result["status"], "done", result.get("error"))
        self.assertTrue(result["logs"])
        self.assertTrue(any("构建三维地形与水体网格" in line for line in result["logs"]))
        expected_format = str(overrides.get("format", "3mf")).upper()
        self.assertTrue(any(f"生成 {expected_format}" in line for line in result["logs"]))
        for line in result["logs"]:
            self.assertRegex(line, r"^\[\d+\.\d+s\] ")
        return result

    # -- health / geocode ------------------------------------------------
    def test_health(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["ok"])
        ids = [p["id"] for p in body["palettes"]]
        for expected in ("clean-3", "classic-4", "alpine-4", "desert-4", "mono"):
            self.assertIn(expected, ids)
        for p in body["palettes"]:
            self.assertIn("fractions", p)
            self.assertIsInstance(p["fractions"], list)
            self.assertEqual(len(p["fractions"]), max(0, len(p["terrainColors"]) - 1))
        names = [p["name"] for p in body["presets"]]
        for expected in ("蒲石河抽水蓄能电站", "天荒坪抽水蓄能电站", "富士山", "玉龙雪山"):
            self.assertIn(expected, names)
        self.assertEqual(len(body["presets"]), 4)
        self.assertEqual(set(body["formats"]), {"3mf", "stl", "glb", "glb-satellite"})
        self.assertEqual(set(body["waterModes"]), {"auto", "ndwi", "osm", "none"})

    def test_geocode(self):
        resp = self.client.get("/api/geocode", params={"q": "玉龙雪山", "limit": 3})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["query"], "玉龙雪山")
        self.assertTrue(body["results"])
        self.assertIn("lat", body["results"][0])

    def test_qingyuan_station_geocode_rejects_stale_qingyuan_guangdong_cache(self):
        query = "清原抽水蓄能"
        key = data_fetcher.hashlib.sha256(f"{query.lower()}|6".encode("utf-8")).hexdigest()[:24]
        wrong = {
            "displayName": "清远抽水蓄能电站上水库, 清远市, 广东省",
            "name": "清远抽水蓄能电站上水库",
            "lat": 23.7533,
            "lon": 112.8451,
            "address": {"state": "广东省"},
        }
        county = {
            "display_name": "清原满族自治县, 抚顺市, 辽宁省, 中国",
            "name": "清原满族自治县",
            "lat": "42.0970875",
            "lon": "124.9153284",
            "boundingbox": ["41.8028909", "42.4766201", "124.3357901", "125.4842651"],
            "type": "administrative",
            "category": "boundary",
            "importance": 0.4,
            "address": {"city": "清原满族自治县", "state": "辽宁省"},
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / f"geocode_{key}.json").write_text(
                json.dumps({"ts": time.time(), "query": query, "results": [wrong]}),
                encoding="utf-8",
            )
            response = mock.Mock()
            response.json.return_value = [county]
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir), mock.patch.object(
                data_fetcher.requests, "get", return_value=response
            ) as get:
                results = self.real_geocode_search(query)
        self.assertEqual(results[0]["name"], "清原满族自治县")
        self.assertEqual(results[0]["address"]["state"], "辽宁省")
        self.assertIn("清原满族自治县", get.call_args.kwargs["params"]["q"])

    def test_oversized_bbox_rejected(self):
        resp = self.client.post(
            "/api/preview",
            json={"bounds": [100.0, 27.0, 101.0, 28.0], "cols": 64, "waterMode": "none"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("limit", resp.json()["detail"])

    # -- preview ---------------------------------------------------------
    def test_preview_water_modes(self):
        for mode in ("none", "osm", "ndwi", "auto"):
            with self.subTest(mode=mode):
                resp = self.client.post(
                    "/api/preview",
                    json={
                        "bounds": list(BOUNDS),
                        "cols": 80,
                        "waterMode": mode,
                        "includeDams": True,
                        "includeBuildings": False,
                    },
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                body = resp.json()
                rows, cols = body["rows"], body["cols"]
                self.assertEqual(cols, 80)
                self.assertEqual(rows, make_rows(80))
                self.assertEqual(body["waterModeUsed"], mode)
                dem = np.frombuffer(base64.b64decode(body["demF32Base64"]), dtype="<f4")
                self.assertEqual(dem.size, rows * cols)
                self.assertTrue(np.isfinite(dem).all())
                mask = np.frombuffer(base64.b64decode(body["waterMaskU8Base64"]), dtype=np.uint8)
                self.assertEqual(mask.size, rows * cols)
                self.assertEqual(body["waterPixelCount"], int(mask.sum()))
                self.assertGreater(body["maxElevM"], body["minElevM"])
                self.assertGreater(body["groundWidthM"], 0)
                self.assertIn("attribution", body)
                self.assertIsInstance(body["warnings"], list)
                if mode == "none":
                    self.assertEqual(int(mask.sum()), 0)
                    self.assertEqual(body["waterLevels"], [])
                else:
                    self.assertGreater(int(mask.sum()), 0)
                    kinds = {w["kind"] for w in body["waterLevels"]}
                    self.assertTrue(kinds)
                    flat = [w for w in body["waterLevels"] if w["kind"] == "flat"]
                    self.assertTrue(flat)
                    self.assertIsNotNone(flat[0]["levelM"])

    # -- auto water fallback --------------------------------------------
    def test_auto_water_falls_back_to_ndwi(self):
        empty = {"type": "FeatureCollection", "features": []}
        osm_fail = ["Overpass 查询超时或失败，本次仅使用 DEM 地形（无 OSM 水系）。"]
        with mock.patch.object(
            data_fetcher, "fetch_osm_features", return_value=([], empty, osm_fail)
        ), mock.patch.object(
            data_fetcher, "fetch_ndwi_water", side_effect=fake_fetch_ndwi
        ):
            resp = self.client.post(
                "/api/preview",
                json={"bounds": list(BOUNDS), "cols": 80, "waterMode": "auto"},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["waterModeUsed"], "auto")
        self.assertGreater(body["waterPixelCount"], 0)
        mask = np.frombuffer(base64.b64decode(body["waterMaskU8Base64"]), dtype=np.uint8)
        self.assertGreater(int(mask.sum()), 0)
        joined = " ".join(body["warnings"])
        self.assertIn("NDWI", joined)

    def test_auto_water_zero_pixels_warns(self):
        empty = {"type": "FeatureCollection", "features": []}
        with mock.patch.object(
            data_fetcher, "fetch_osm_features", return_value=([], empty, [])
        ), mock.patch.object(
            data_fetcher, "fetch_ndwi_water", return_value=([], [])
        ):
            resp = self.client.post(
                "/api/preview",
                json={"bounds": list(BOUNDS), "cols": 64, "waterMode": "auto"},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["waterPixelCount"], 0)
        self.assertIn("当前区域未识别出明显水面", " ".join(body["warnings"]))

    def test_preview_jobs_return_progress_logs_and_same_payload(self):
        request = {
            "bounds": list(BOUNDS),
            "cols": 80,
            "waterMode": "none",
        }
        sync = self.client.post("/api/preview", json=request)
        self.assertEqual(sync.status_code, 200, sync.text)

        created = self.client.post("/api/preview/jobs", json=request)
        self.assertEqual(created.status_code, 200, created.text)
        initial = created.json()
        self.assertTrue({"jobId", "status", "stage", "progress", "message", "logs"} <= initial.keys())
        self.assertTrue(initial["logs"])
        self.assertRegex(initial["logs"][0], r"^\[0\.0s\]")

        job = self.wait_job(initial["jobId"])
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["stage"], "done")
        self.assertEqual(job["progress"], 1.0)
        self.assertEqual(job["result"], sync.json())
        self.assertGreaterEqual(len(job["logs"]), 3)
        for line in job["logs"]:
            self.assertRegex(line, r"^\[\d+\.\d+s\] ")

    def test_qingyuan_strong_ndwi_pocket_survives_steep_slope_and_exports_water(self):
        bounds = (124.56765, 42.053635, 124.90509, 42.342291)
        rows = cols = 40
        # A steep, synthetic mountain slope (~29 degrees at this grid spacing).
        dem = np.broadcast_to(np.arange(cols, dtype=np.float32) * 400.0, (rows, cols)).copy()
        ndwi = np.full((rows, cols), -0.2, dtype=np.float32)
        ndwi[10:12, 10:12] = 0.22  # 4-pixel strong mountain reservoir pocket.
        ndwi[20:24, 20:24] = 0.10  # weak signal on the same steep slope: shadow guard.

        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            key = data_fetcher._cache_key("ndwi", bounds, rows, cols)
            np.asarray(ndwi, dtype="<f4").tofile(cache_dir / f"ndwi_{key}.bin")
            (cache_dir / f"ndwi_{key}.json").write_text(
                json.dumps({"rows": rows, "cols": cols}), encoding="utf-8"
            )
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir):
                bodies, warnings = self.real_fetch_ndwi(bounds, dem)

        self.assertEqual(len(bodies), 1, warnings)
        self.assertEqual(int(bodies[0].mask.sum()), 4)
        self.assertTrue(bodies[0].mask[10:12, 10:12].all())
        self.assertFalse(bodies[0].mask[20:24, 20:24].any())

        model = build_terrain_model(
            dem,
            BuildConfig(bounds=bounds, model_size_mm=100, smooth_contours=True),
            water_bodies=bodies,
        )
        self.assertEqual(model["meta"]["water_bodies"], 1)
        self.assertIn(("Water", "#2F76B5"), model["palette"])
        with zipfile.ZipFile(io.BytesIO(export_3mf_bytes(model, "qingyuan-water"))) as archive:
            xml = archive.read("3D/3dmodel.model").decode("utf-8")
        self.assertIn('displaycolor="#2F76B5FF"', xml)
        self.assertGreater(model["meta"]["water_splits"], 0)

    def test_ndwi_negative_cache_expires_quickly(self):
        bounds = (124.56765, 42.053635, 124.90509, 42.342291)
        dem = np.zeros((8, 8), dtype=np.float32)
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir), mock.patch.object(
                data_fetcher, "NEGATIVE_CACHE_TTL_S", 45
            ), mock.patch.object(
                data_fetcher,
                "_run_node",
                side_effect=subprocess.TimeoutExpired("node", 1),
            ):
                _, warnings = self.real_fetch_ndwi(bounds, dem)
                self.assertTrue(warnings)
                fail_files = list(cache_dir.glob("*.fail.json"))
                self.assertEqual(len(fail_files), 1)
                fail_data = json.loads(fail_files[0].read_text(encoding="utf-8"))
                remaining = fail_data["until"] - time.time()
                self.assertGreater(remaining, 0)
                self.assertLessEqual(remaining, 45)
                with mock.patch.object(data_fetcher, "_run_node") as retry:
                    self.real_fetch_ndwi(bounds, dem)
                    retry.assert_not_called()
                fail_data["until"] = time.time() + 300  # legacy cache uses the former TTL
                fail_files[0].write_text(json.dumps(fail_data), encoding="utf-8")
                old_mtime = time.time() - 60
                os.utime(fail_files[0], (old_mtime, old_mtime))
                with mock.patch.object(
                    data_fetcher,
                    "_run_node",
                    side_effect=subprocess.TimeoutExpired("node", 1),
                ) as retry:
                    self.real_fetch_ndwi(bounds, dem)
                    retry.assert_called_once()
        self.assertEqual(data_fetcher.NEGATIVE_CACHE_TTL_S, 45)

    # -- satellite -------------------------------------------------------
    def test_satellite_endpoint(self):
        jpeg = jpeg_fixture()
        meta = fake_satellite_meta()
        calls: list[int] = []

        def fake_fetch(bounds, max_px=1024):
            calls.append(int(max_px))
            return jpeg, dict(meta)

        with mock.patch.object(data_fetcher, "fetch_satellite_jpeg", side_effect=fake_fetch):
            resp = self.client.post(
                "/api/satellite", json={"bounds": list(BOUNDS), "maxPx": 9999}
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            body = resp.json()
            self.assertEqual(body["bounds"], list(BOUNDS))
            self.assertEqual(body["width"], 1536)
            self.assertEqual(body["height"], 1024)
            self.assertEqual(body["sceneId"], meta["sceneId"])
            self.assertEqual(body["datetime"], meta["datetime"])
            self.assertAlmostEqual(body["cloudCover"], meta["cloudCover"])
            self.assertEqual(base64.b64decode(body["imageJpegBase64"]), jpeg)
            self.assertIn("attribution", body)
            self.assertEqual(calls[-1], 1536)  # clamped high

            resp = self.client.post(
                "/api/satellite", json={"bounds": list(BOUNDS), "maxPx": 10}
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(calls[-1], 256)  # clamped low

            resp = self.client.post("/api/satellite", json={"bounds": list(BOUNDS)})
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(calls[-1], 1024)  # default

    def test_satellite_failure_returns_502(self):
        def boom(bounds, max_px=1024):
            raise RuntimeError("未找到低云 Sentinel-2 卫星影像，请尝试调整选区或稍后重试")

        with mock.patch.object(data_fetcher, "fetch_satellite_jpeg", side_effect=boom):
            resp = self.client.post("/api/satellite", json={"bounds": list(BOUNDS)})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("Sentinel-2", resp.json()["detail"])

    # -- export matrix ---------------------------------------------------
    def test_export_formats_and_shapes(self):
        cases = [
            ("3mf", "rect", "osm"),
            ("stl", "circle", "ndwi"),
            ("glb", "hexagon", "none"),
        ]
        for fmt, shape, water in cases:
            with self.subTest(format=fmt, shape=shape, water=water):
                result = self.run_export(format=fmt, shapeMode=shape, waterMode=water)
                res = result["result"]
                self.assertEqual(res["format"], fmt)
                self.assertEqual(res["shapeMode"], shape)
                self.assertEqual(res["waterMode"], water)
                self.assertEqual(res["manifold"]["badEdges"], 0)
                self.assertEqual(res["manifold"]["badHalfEdges"], 0)
                self.assertGreater(res["fileSize"], 0)
                self.assertGreater(res["meta"]["triangles"], 100)
                self.assertGreater(res["meta"]["height_mm"], 0)
                if shape == "rect" and water == "osm":
                    self.assertGreaterEqual(res["meta"]["structures"], 1)
                download = self.client.get(res["downloadUrl"])
                self.assertEqual(download.status_code, 200, download.text)
                blob = download.content
                self.assertEqual(len(blob), res["fileSize"])
                if fmt == "3mf":
                    self.assertTrue(blob.startswith(b"PK\x03\x04"))
                    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                        self.assertIn("3D/3dmodel.model", zf.namelist())
                        model_xml = zf.read("3D/3dmodel.model").decode("utf-8")
                    self.assertIn("<mesh>", model_xml)
                    self.assertIn("<basematerials", model_xml)
                elif fmt == "stl":
                    count = int(np.frombuffer(blob[80:84], dtype="<u4")[0])
                    self.assertEqual(len(blob), 84 + count * 50)
                    self.assertGreater(count, 100)
                else:
                    self.assertTrue(blob.startswith(b"glTF"))
                    total = int(np.frombuffer(blob[8:12], dtype="<u4")[0])
                    self.assertEqual(total, len(blob))

    def test_export_glb_satellite_embeds_jpeg(self):
        jpeg = jpeg_fixture()
        meta = fake_satellite_meta()
        supports_texture = (
            "texture_jpeg" in inspect.signature(app_module.export_glb_bytes).parameters
        )
        captured: dict = {}

        def fake_export(model, texture_jpeg=None):
            captured["texture"] = texture_jpeg
            return build_fake_glb(texture_jpeg or b"")

        sat_patch = mock.patch.object(
            data_fetcher, "fetch_satellite_jpeg", return_value=(jpeg, dict(meta))
        )
        exp_patch = mock.patch.object(
            app_module, "export_glb_bytes", side_effect=fake_export
        )
        with sat_patch:
            if supports_texture:
                result = self.run_export(
                    format="glb-satellite", waterMode="auto", shapeMode="rect", cols=96
                )
            else:
                with exp_patch:
                    result = self.run_export(
                        format="glb-satellite", waterMode="auto", shapeMode="rect", cols=96
                    )
                self.assertEqual(captured.get("texture"), jpeg)

        res = result["result"]
        self.assertEqual(res["format"], "glb-satellite")
        self.assertEqual(res["manifold"]["badEdges"], 0)
        download = self.client.get(res["downloadUrl"])
        self.assertEqual(download.status_code, 200, download.text)
        blob = download.content
        self.assertTrue(blob.startswith(b"glTF"))
        total = struct.unpack("<I", blob[8:12])[0]
        self.assertEqual(total, len(blob))
        json_len = struct.unpack("<I", blob[12:16])[0]
        gltf = json.loads(blob[20 : 20 + json_len].decode("utf-8"))
        self.assertIn("images", gltf)
        self.assertEqual(gltf["images"][0].get("mimeType"), "image/jpeg")
        # The JPEG bytes (or their base64 form) must be embedded in the GLB.
        self.assertTrue(jpeg in blob or base64.b64encode(jpeg) in blob)

    def test_export_water_modes(self):
        for mode in ("none", "osm", "ndwi", "auto"):
            with self.subTest(water=mode):
                result = self.run_export(format="3mf", shapeMode="rect", waterMode=mode)
                res = result["result"]
                self.assertEqual(res["waterMode"], mode)
                self.assertEqual(res["manifold"]["badEdges"], 0)
                download = self.client.get(res["downloadUrl"])
                self.assertEqual(download.status_code, 200)
                self.assertGreater(len(download.content), 1000)

    def test_export_palette_and_thresholds(self):
        result = self.run_export(
            format="stl",
            shapeMode="rect",
            waterMode="osm",
            paletteId="alpine-4",
            thresholdsM=[3200, 3500],
            customColors=["#112233", "#445566", "#778899", "#2F76B5"],
        )
        res = result["result"]
        self.assertEqual(res["palette"][0]["hex"], "#112233")
        self.assertLessEqual(len(res["palette"]), 4)
        self.assertEqual(len(res["thresholdsM"]), 2)

    def test_unknown_palette_rejected(self):
        resp = self.client.post(
            "/api/export",
            json={"bounds": list(BOUNDS), "paletteId": "no-such-palette", "waterMode": "none"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("unknown paletteId", resp.json()["detail"])

    def test_job_not_found(self):
        resp = self.client.get("/api/jobs/deadbeef0000")
        self.assertEqual(resp.status_code, 404)
        resp = self.client.get("/api/jobs/deadbeef0000/download")
        self.assertEqual(resp.status_code, 404)

    # -- Bug 2.1: reverse-geocode & title sanitization -------------------
    def test_reverse_geocode_online_cached_and_offline_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "name": "清原满族自治县",
                "display_name": "清原满族自治县, 抚顺市, 辽宁省, 中国",
                "address": {"county": "清原满族自治县", "city": "抚顺市", "state": "辽宁省"},
            }
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir), mock.patch.object(
                data_fetcher.requests, "get", return_value=mock_resp
            ) as get_mock:
                resp = self.client.get(
                    "/api/reverse-geocode", params={"lon": 124.679, "lat": 42.1419}
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                body = resp.json()
                self.assertEqual(body["name"], "清原满族自治县")
                self.assertIn("辽宁省", body["displayName"])
                self.assertEqual(get_mock.call_count, 1)

                # Second call hits 7-day disk cache without network request.
                resp2 = self.client.get(
                    "/api/reverse-geocode", params={"lon": 124.679, "lat": 42.1419}
                )
                self.assertEqual(resp2.status_code, 200)
                self.assertEqual(resp2.json()["name"], "清原满族自治县")
                self.assertEqual(get_mock.call_count, 1)

            # Different coord with offline failure degrades gracefully to name=None.
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir), mock.patch.object(
                data_fetcher.requests, "get", side_effect=OSError("offline")
            ):
                resp3 = self.client.get(
                    "/api/reverse-geocode", params={"lon": 120.123, "lat": 30.456}
                )
                self.assertEqual(resp3.status_code, 200, resp3.text)
                body3 = resp3.json()
                self.assertIsNone(body3["name"])
                self.assertIsNone(body3["displayName"])

    def test_sanitize_title_collapses_underscores(self):
        self.assertEqual(
            app_module._sanitize_title("42.1419°N, 124.6790°E"),
            "42_1419_N_124_6790_E",
        )
        self.assertEqual(
            app_module._sanitize_title("EarthPrinter_清原上水库"),
            "EarthPrinter_清原上水库",
        )
        self.assertEqual(app_module._sanitize_title("___"), "EarthPrinter_Model")

    # -- Bug 2.3: Qingyuan reservoir classification, flattening & validation
    def test_osm_water_kind_prioritizes_reservoir_over_river_keyword(self):
        self.assertEqual(
            data_fetcher._water_kind({"natural": "water", "name": "蒲石河水库"}, closed=True),
            "flat",
        )
        self.assertEqual(
            data_fetcher._water_kind({"water": "reservoir", "name": "Pushihe River Reservoir"}, closed=True),
            "flat",
        )
        self.assertEqual(
            data_fetcher._water_kind({"waterway": "river", "name": "蒲石河"}, closed=False),
            "river",
        )

    def test_qingyuan_reservoir_classification_flattening_and_validation(self):
        # Bounds centered at (124.679, 42.1419) ~ 6.8 km span.
        q_bounds = (124.638256, 42.109306, 124.716258, 42.17609)
        rows, cols = 128, 128
        yy, xx = np.mgrid[0:rows, 0:cols]
        # Valley slopes down from 790m (west) to 640m (east) with reservoir & narrow river.
        dem = (790.0 - xx * 1.15 + 15.0 * np.sin(yy / 14.0)).astype(np.float32)
        ndwi = np.full((rows, cols), -0.25, dtype=np.float32)

        # Compact circular/elliptical upper reservoir (> 12m pre-impoundment relief!) + 4-px pinhole.
        res_mask = (((xx - 42) ** 2) / 144.0 + ((yy - 50) ** 2) / 100.0) <= 1.0
        ndwi[res_mask] = 0.32
        ndwi[49:51, 41:43] = -0.05  # 4-pixel interior steep-wall pinhole (<= 25 px).

        # Narrow edge-to-edge river across eastern side (~2 px wide).
        riv_mask = (np.abs(xx - 108) <= 1)
        ndwi[riv_mask] = 0.24

        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            key = data_fetcher._cache_key("ndwi", q_bounds, rows, cols)
            np.asarray(ndwi, dtype="<f4").tofile(cache_dir / f"ndwi_{key}.bin")
            (cache_dir / f"ndwi_{key}.json").write_text(
                json.dumps({"rows": rows, "cols": cols}), encoding="utf-8"
            )
            with mock.patch.object(data_fetcher, "CACHE_DIR", cache_dir):
                bodies, warnings = self.real_fetch_ndwi(q_bounds, dem)

        self.assertGreaterEqual(len(bodies), 2, warnings)
        flat_bodies = [wb for wb in bodies if wb.kind == "flat"]
        river_bodies = [wb for wb in bodies if wb.kind == "river"]
        self.assertEqual(len(flat_bodies), 1, f"expected 1 flat reservoir, got {bodies}")
        self.assertEqual(len(river_bodies), 1, f"expected 1 edge-to-edge river, got {bodies}")
        self.assertIsNotNone(flat_bodies[0].level_m)
        # Interior 4-px pinhole must be filled on the flat reservoir mask.
        self.assertTrue(flat_bodies[0].mask[49:51, 41:43].all())

        # Preview payload must flatten flat reservoirs and report waterValidation.passed == True.
        empty_fc = {"type": "FeatureCollection", "features": []}
        with mock.patch.object(
            data_fetcher, "fetch_dem", return_value=(dem, {"bounds": list(q_bounds)})
        ), mock.patch.object(
            data_fetcher, "fetch_osm_features", return_value=([], empty_fc, [])
        ), mock.patch.object(
            data_fetcher, "fetch_ndwi_water", return_value=(bodies, [])
        ):
            p_resp = self.client.post(
                "/api/preview",
                json={"bounds": list(q_bounds), "cols": cols, "waterMode": "ndwi"},
            )
        self.assertEqual(p_resp.status_code, 200, p_resp.text)
        p_body = p_resp.json()
        self.assertTrue(p_body["waterValidation"]["checked"])
        self.assertTrue(p_body["waterValidation"]["passed"])
        self.assertGreaterEqual(p_body["waterValidation"]["flatWaterCount"], 1)
        self.assertLessEqual(p_body["waterValidation"]["maxElevDeviationM"], 0.05)

        dem_out = np.frombuffer(base64.b64decode(p_body["demF32Base64"]), dtype="<f4").reshape(rows, cols)
        lvl = flat_bodies[0].level_m
        self.assertLessEqual(float(np.max(np.abs(dem_out[flat_bodies[0].mask] - lvl))), 0.05)

        # Verify _validate_preview_water checks full support domain and empty fallback returns maxElevDeviationM.
        cove_mask = np.zeros((32, 32), dtype=bool)
        cove_mask[8:20, 8:20] = True
        cove_mask[10:18, 20:24] = True
        cove_mask[8:10, 18:22] = True
        cove_dem = np.full((32, 32), 500.0, dtype=np.float32)
        cove_wb = WaterBody(name="cove", mask=cove_mask, kind="flat", level_m=500.0)
        cove_relief, cove_wbs, _, cove_supports = app_module.prepare_water_relief(
            cove_dem, [cove_wb], smooth_contours=True
        )
        extra_supp = cove_supports[0] & ~cove_wbs[0][1]
        self.assertTrue(extra_supp.any())
        pert_dem = cove_relief.astype(np.float32).copy()
        pert_dem[extra_supp] += 1.0
        bad_val = app_module._validate_preview_water(
            pert_dem, cove_wbs, supports=cove_supports, tolerance_m=0.05
        )
        self.assertFalse(bad_val["passed"])
        self.assertGreater(bad_val["maxElevDeviationM"], 0.9)

        with mock.patch.object(
            data_fetcher, "fetch_dem", return_value=(dem, {"bounds": list(q_bounds)})
        ):
            none_resp = self.client.post(
                "/api/preview",
                json={"bounds": list(q_bounds), "cols": cols, "waterMode": "none"},
            )
        self.assertEqual(none_resp.status_code, 200)
        none_wv = none_resp.json()["waterValidation"]
        self.assertTrue(none_wv["passed"])
        self.assertEqual(none_wv["flatWaterCount"], 0)
        self.assertIn("maxElevDeviationM", none_wv)
        self.assertEqual(none_wv["maxElevDeviationM"], 0.0)

        # Export must keep every flat water triangle horizontal <= 0.02 mm for both smooth modes.
        import xml.etree.ElementTree as ET

        ns = {"m3": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
        for smooth in (True, False):
            with self.subTest(smooth=smooth), mock.patch.object(
                data_fetcher, "fetch_dem", return_value=(dem, {"bounds": list(q_bounds)})
            ), mock.patch.object(
                data_fetcher, "fetch_osm_features", return_value=([], empty_fc, [])
            ), mock.patch.object(
                data_fetcher, "fetch_ndwi_water", return_value=(bodies, [])
            ):
                exp = self.run_export(
                    bounds=list(q_bounds),
                    cols=cols,
                    waterMode="ndwi",
                    format="3mf",
                    smoothContours=smooth,
                    title="EarthPrinter_清原上水库",
                )
                res = exp["result"]
                self.assertEqual(res["manifold"], {"badEdges": 0, "badHalfEdges": 0})
                wv = res["waterValidation"]
                self.assertTrue(wv["checked"])
                self.assertTrue(wv["passed"])
                self.assertGreaterEqual(wv["flatWaterCount"], 1)
                self.assertGreater(wv["flatFaceCount"], 100)
                self.assertLessEqual(wv["maxTriZSpanMm"], 0.02)
                self.assertLessEqual(wv["maxBodyZSpanMm"], 0.02)

                # Independently parse the exported .3mf XML vertices/triangles for the Water slot.
                blob = self.client.get(res["downloadUrl"]).content
                with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                    xml = zf.read("3D/3dmodel.model").decode("utf-8")
                root = ET.fromstring(xml)
                bases = root.findall(".//m3:basematerials/m3:base", ns)
                water_slots = [i for i, b in enumerate(bases) if b.attrib.get("name") == "Water"]
                self.assertEqual(len(water_slots), 1, f"Water slot missing in 3MF: {bases}")
                water_pid = str(water_slots[0])

                verts_xyz = np.array(
                    [
                        [float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"])]
                        for v in root.findall(".//m3:vertices/m3:vertex", ns)
                    ],
                    dtype=np.float64,
                )
                mid_x = 0.5 * (float(verts_xyz[:, 0].min()) + float(verts_xyz[:, 0].max()))
                water_tris = [
                    (int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"]))
                    for t in root.findall(".//m3:triangles/m3:triangle", ns)
                    if t.attrib.get("p1") == water_pid
                ]
                self.assertGreater(len(water_tris), 100)
                water_arr = np.asarray(water_tris, dtype=np.int64)
                tri_cx = verts_xyz[water_arr, 0].mean(axis=1)
                res_tris = water_arr[tri_cx < mid_x]  # western reservoir
                riv_tris = water_arr[tri_cx > mid_x]  # eastern sloped river
                self.assertGreater(len(res_tris), 100)
                self.assertGreater(len(riv_tris), 10)
                res_z = verts_xyz[res_tris, 2]
                res_tri_span = float((res_z.max(axis=1) - res_z.min(axis=1)).max())
                res_body_span = float(res_z.max() - res_z.min())
                self.assertLessEqual(res_tri_span, 0.02)
                self.assertLessEqual(res_body_span, 0.02)
                riv_z = verts_xyz[riv_tris, 2]
                self.assertGreater(float(riv_z.max() - riv_z.min()), 0.1)

    # -- R3.2: Base ring matrix & glyph holes ----------------------------
    def test_base_ring_glyph_holes_preserved(self):
        prop = _load_font_properties()
        for ch in ("O", "0", "8", "B", "口"):
            geom, adv = _char_glyph(ch, 5.0, prop)
            self.assertIsNotNone(geom)
            self.assertGreater(adv, 0.5)
            polys = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
            hole_count = sum(len(p.interiors) for p in polys)
            self.assertGreaterEqual(hole_count, 1, f"even-odd hole missing for glyph {ch}")

    def test_base_ring_shapes_styles_and_formats_manifold_matrix(self):
        ring_w = 10.0
        # Baseline model without baseRing for bbox comparison.
        base_model = build_terrain_model(
            synthetic_dem(64),
            BuildConfig(bounds=BOUNDS, shape_mode="rect", model_size_mm=100.0, base_mm=6.0),
            water_bodies=[],
        )
        base_w = float(base_model["vertices"][:, 0].max() - base_model["vertices"][:, 0].min())
        base_d = float(base_model["vertices"][:, 1].max() - base_model["vertices"][:, 1].min())

        jpeg = jpeg_fixture()
        sat_meta = fake_satellite_meta()

        matrix = [
            ("rect", "raised", "3mf"),
            ("rect", "engraved", "stl"),
            ("rect", "flat", "glb"),
            ("circle", "raised", "glb-satellite"),
            ("circle", "engraved", "3mf"),
            ("circle", "flat", "stl"),
            ("hexagon", "raised", "3mf"),
            ("hexagon", "engraved", "glb"),
            ("hexagon", "flat", "glb-satellite"),
        ]
        for shape, style, fmt in matrix:
            with self.subTest(shape=shape, style=style, format=fmt):
                with mock.patch.object(
                    data_fetcher, "fetch_satellite_jpeg", return_value=(jpeg, dict(sat_meta))
                ):
                    exp = self.run_export(
                        format=fmt,
                        shapeMode=shape,
                        waterMode="auto",
                        cols=80,
                        modelSizeMm=100,
                        baseMm=6,
                        title="EarthPrinter_O08南",
                        baseRing={
                            "enabled": True,
                            "widthMm": ring_w,
                            "heightMm": 5.0,
                            "textHeightMm": 0.6,
                            "style": style,
                            "showCoords": True,
                            "showScale": True,
                            "showSouth": True,
                            "customLabel": "O08南B清原",
                            "ringColor": "#2B3138",
                            "textColor": "#E6ECEA",
                        },
                    )
                res = exp["result"]
                self.assertEqual(res["manifold"]["badEdges"], 0)
                self.assertEqual(res["manifold"]["badHalfEdges"], 0)
                self.assertTrue(res["meta"].get("base_ring", {}).get("enabled"))
                self.assertGreater(res["meta"]["base_ring"]["glyphAreaMm2"], 10.0)

                blob = self.client.get(res["downloadUrl"]).content
                if fmt == "3mf":
                    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                        xml = zf.read("3D/3dmodel.model").decode("utf-8")
                    self.assertIn("<basematerials", xml)
                    self.assertIn("<m:colorgroup", xml)
                    self.assertIn("#2B3138FF", xml)
                    self.assertIn("#E6ECEAFF", xml)
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(xml)
                    xs = [float(v.attrib["x"]) for v in root.iter("{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}vertex")]
                    ys = [float(v.attrib["y"]) for v in root.iter("{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}vertex")]
                    span_x = max(xs) - min(xs)
                    span_y = max(ys) - min(ys)
                    if shape == "rect":
                        self.assertAlmostEqual(span_x, base_w + 2.0 * ring_w, delta=0.15)
                        self.assertAlmostEqual(span_y, base_d + 2.0 * ring_w, delta=0.15)
                    elif shape == "circle":
                        expected_d = min(base_w, base_d) - 0.1 + 2.0 * ring_w
                        self.assertAlmostEqual(span_x, expected_d, delta=0.25)
                        self.assertAlmostEqual(span_y, expected_d, delta=0.25)
                    else:  # hexagon
                        r_in = min(0.5 * base_w, base_d * np.sqrt(3.0) / 4.0) - 0.05
                        self.assertAlmostEqual(span_x, 2.0 * (r_in + ring_w), delta=0.25)
                        self.assertAlmostEqual(
                            span_y,
                            4.0 * (r_in + ring_w) / np.sqrt(3.0),
                            delta=0.15,
                        )
                elif fmt == "stl":
                    tri_count = struct.unpack("<I", blob[80:84])[0]
                    self.assertGreater(tri_count, 100)
                elif fmt == "glb-satellite":
                    json_len = struct.unpack("<I", blob[12:16])[0]
                    gltf = json.loads(blob[20 : 20 + json_len].decode("utf-8"))
                    mat_names = {m.get("name") for m in gltf.get("materials", [])}
                    self.assertIn("satellite-terrain", mat_names)
                    self.assertIn("Base_Ring", mat_names)
                    self.assertIn("Base_Ring_Text", mat_names)
                    self.assertTrue(jpeg in blob)

    # -- multi-source satellite imagery (吉林一号 / Esri / Sentinel-2) ------
    def test_health_lists_satellite_providers(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        providers = resp.json().get("satelliteProviders", [])
        ids = [p["id"] for p in providers]
        self.assertEqual(ids, ["esri", "sentinel2", "jl1"])

    def test_jl1_satellite_mosaic_tms_flip_and_webp(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (256, 256), (48, 128, 72)).save(buf, format="WEBP")
        webp_tile = buf.getvalue()
        seen_urls: list[str] = []

        class FakeResp:
            status_code = 200
            headers = {"content-type": "image/webp"}
            content = webp_tile

        def fake_get(self_sess, url, **kwargs):
            seen_urls.append(url)
            return FakeResp()

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(data_fetcher, "CACHE_DIR", Path(tmp)), mock.patch.object(
                data_fetcher.requests.Session, "get", fake_get
            ):
                resp = self.client.post(
                    "/api/satellite",
                    json={
                        "bounds": list(BOUNDS),
                        "maxPx": 512,
                        "provider": "jl1",
                        "jl1Mk": "TEST_MK",
                        "jl1Tk": "TEST_TK",
                    },
                )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["provider"], "jl1")
        self.assertIn("吉林一号", body["attribution"])
        self.assertGreater(body["tileCount"], 0)
        self.assertGreaterEqual(body["width"], 256)
        self.assertGreaterEqual(body["height"], 256)
        decoded = base64.b64decode(body["imageJpegBase64"])
        self.assertTrue(decoded.startswith(b"\xff\xd8"))
        # Verify TMS y-flip and credentials in requested URLs
        self.assertTrue(seen_urls)
        z = body["zoom"]
        first_url = seen_urls[0]
        self.assertIn("mk=TEST_MK", first_url)
        self.assertIn("tk=TEST_TK", first_url)
        parts = first_url.split("/getMap/")[1].split("?")[0].split("/")
        self.assertEqual(int(parts[0]), z)
        # Y in TMS for northern hemisphere (27°N) must be > 2^(z-1)
        self.assertGreater(int(parts[2]), (1 << (z - 1)))

    def test_jl1_missing_key_and_ssrf_guard(self):
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(
            data_fetcher, "_load_dotenv_values", return_value={}
        ):
            os.environ.pop("JL1_MK", None)
            os.environ.pop("JL1_TK", None)
            resp = self.client.post(
                "/api/satellite",
                json={"bounds": list(BOUNDS), "provider": "jl1"},
            )
            self.assertEqual(resp.status_code, 502)
            self.assertIn("吉林一号", resp.json()["detail"])

            ssrf = self.client.post(
                "/api/satellite",
                json={
                    "bounds": list(BOUNDS),
                    "provider": "jl1",
                    "jl1Mk": "m",
                    "jl1Tk": "t",
                    "jl1Url": "http://127.0.0.1:8080/{z}/{x}/{-y}?mk={mk}&tk={tk}",
                },
            )
            self.assertEqual(ssrf.status_code, 400)

    def test_jl1_invalid_placeholder_detection_and_tile_proxy(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (256, 256), (90, 140, 200)).save(buf, format="WEBP")
        good_webp = buf.getvalue()

        class FakeResp:
            def __init__(self, content):
                self.status_code = 200
                self.headers = {"content-type": "image/webp"}
                self.content = content

        captured: list[str] = []

        def fake_get(url, **kwargs):
            captured.append(url)
            return FakeResp(good_webp)

        with mock.patch.object(data_fetcher.requests, "get", side_effect=fake_get):
            r = self.client.get(
                "/api/tiles/jl1/14/13866/6178",
                params={"mk": "MK1", "tk": "TK1"},
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, good_webp)
        # 2^14 - 1 - 6178 = 10205
        self.assertIn("/getMap/14/13866/10205?mk=MK1&tk=TK1", captured[0])

        with mock.patch.object(
            data_fetcher, "_is_jl1_invalid_tile", return_value=True
        ), mock.patch.object(data_fetcher.requests, "get", side_effect=fake_get):
            bad = self.client.get(
                "/api/tiles/jl1/14/13866/6178",
                params={"mk": "BAD", "tk": "BAD"},
            )
        self.assertEqual(bad.status_code, 502)
        self.assertIn("无效", bad.json()["detail"])

    def test_esri_satellite_mosaic_and_export_provider(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (256, 256), (110, 120, 95)).save(buf, format="JPEG")
        jpg_tile = buf.getvalue()

        class FakeResp:
            status_code = 200
            headers = {"content-type": "image/jpeg"}
            content = jpg_tile

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(data_fetcher, "CACHE_DIR", Path(tmp)), mock.patch.object(
                data_fetcher.requests.Session, "get", lambda self_s, url, **kw: FakeResp()
            ):
                resp = self.client.post(
                    "/api/satellite",
                    json={"bounds": list(BOUNDS), "maxPx": 512, "provider": "esri"},
                )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["provider"], "esri")
        self.assertIn("Esri", body["attribution"])

        # Verify glb-satellite export forwards satelliteProvider + jl1 keys
        jpeg = jpeg_fixture()
        meta = fake_satellite_meta()
        seen_calls: list[dict] = []

        def fake_dispatch(bounds, max_px=1024, provider=None, jl1_mk=None, jl1_tk=None, jl1_url=None):
            seen_calls.append({"provider": provider, "mk": jl1_mk, "tk": jl1_tk})
            return jpeg, dict(meta, provider=provider)

        with mock.patch.object(data_fetcher, "fetch_satellite_by_provider", side_effect=fake_dispatch):
            res = self.run_export(
                format="glb-satellite",
                waterMode="none",
                shapeMode="rect",
                cols=80,
                satelliteProvider="jl1",
                jl1Mk="EXP_MK",
                jl1Tk="EXP_TK",
            )
        self.assertEqual(res["status"], "done")
        self.assertEqual(seen_calls[-1], {"provider": "jl1", "mk": "EXP_MK", "tk": "EXP_TK"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
