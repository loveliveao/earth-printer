#!/usr/bin/env node
/**
 * Fast HTTP-Range COG reader for Copernicus GLO-30 DEM and Sentinel-2 L2A NDWI.
 * Reuses `geotiff` + `scripts/lib/site.mjs` so arbitrary global bboxes fetch only
 * the required tile window via HTTP Range requests (no full-tile downloads).
 *
 * Usage:
 *   node server/cog_reader.mjs dem --bbox=W,S,E,N --cols=400 --cache=server/.cache --out=dem.json
 *   node server/cog_reader.mjs ndwi --bbox=W,S,E,N --cols=400 --rows=373 --cache=server/.cache --out=ndwi.json
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { fromFile, fromUrl } from 'geotiff';
import sharp from 'sharp';
import {
  demTilesFor, demTileFile, demTileUrl, searchScene, sceneProjection, utmForward,
  STAC_ENDPOINT, pointInFootprint,
} from '../scripts/lib/site.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const IMAGERY_DIR = path.resolve(HERE, '..', 'data', 'imagery');
const LOCAL_TILE_DIRS = [
  path.resolve(HERE, '..', 'data', 'source'),
  path.resolve(HERE, '.cache', 'tiles'),
];

async function findLocalDemTile(key) {
  const name = demTileFile(key);
  for (const dir of LOCAL_TILE_DIRS) {
    const candidate = path.join(dir, name);
    try {
      await fs.access(candidate);
      return candidate;
    } catch {
      // not present in this local directory
    }
  }
  return null;
}

const args = Object.fromEntries(process.argv.slice(2).slice(1).map((a) => {
  const m = /^--([^=]+)(?:=(.*))?$/.exec(a);
  return m ? [m[1], m[2] ?? true] : [a, true];
}));
const cmd = process.argv[2];

function parseBbox(str) {
  const parts = String(str).split(',').map(Number);
  if (parts.length !== 4 || parts.some((n) => !Number.isFinite(n))) {
    throw new Error(`Invalid --bbox: ${str}`);
  }
  return parts; // [west, south, east, north]
}

function groundSizeMeters([west, south, east, north]) {
  const latMid = (south + north) / 2;
  const w = (east - west) * 111320 * Math.cos((latMid * Math.PI) / 180);
  const h = (north - south) * 110574;
  return [w, h];
}

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

async function searchRecentLowCloudScene(
  bounds,
  datetime,
  maxCloudCover,
  requiredAssets = ['green', 'nir'],
) {
  const [west, south, east, north] = bounds;
  const search = async (cloudLimit) => {
    const response = await fetch(`${STAC_ENDPOINT}/search`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        collections: ['sentinel-2-l2a'],
        bbox: bounds,
        datetime,
        query: {
          'eo:cloud_cover': { lt: cloudLimit },
          's2:degraded_msi_data_percentage': { lt: 1 },
        },
        sortby: [{ field: 'properties.datetime', direction: 'desc' }],
        limit: 200,
      }),
    });
    if (!response.ok) throw new Error(`STAC search HTTP ${response.status}`);
    const payload = await response.json();
    const corners = [[west, south], [east, south], [west, north], [east, north]];
    return (payload.features ?? []).filter((item) => requiredAssets.every((name) => item.assets?.[name]?.href)
      && corners.every(([lon, lat]) => pointInFootprint(lon, lat, item)));
  };

  try {
    // Reservoir levels can change rapidly during construction. Prefer the
    // newest scene in a genuinely low-cloud window, rather than a years-old
    // scene with marginally lower cloud cover.
    const lowCloud = await search(Math.min(5, maxCloudCover));
    if (lowCloud.length) {
      lowCloud.sort((a, b) => String(b.properties?.datetime ?? '')
        .localeCompare(String(a.properties?.datetime ?? '')));
      return lowCloud[0];
    }

    const fallback = await search(maxCloudCover);
    fallback.sort((a, b) => (Number(a.properties?.['eo:cloud_cover'] ?? Infinity)
      - Number(b.properties?.['eo:cloud_cover'] ?? Infinity))
      || String(b.properties?.datetime ?? '').localeCompare(String(a.properties?.datetime ?? '')));
    return fallback[0] ?? null;
  } catch (error) {
    // Preserve the established site adapter fallback when the custom search
    // request is temporarily unavailable.
    return searchScene({
      bounds,
      imagery: { collection: 'sentinel-2-l2a', datetime, maxCloudCover },
    });
  }
}

async function readDem() {
  const bbox = parseBbox(args.bbox);
  const [west, south, east, north] = bbox;
  const cols = Math.max(32, Math.min(1024, Number(args.cols ?? 256)));
  const [gw, gh] = groundSizeMeters(bbox);
  const rows = args.rows ? Number(args.rows) : Math.round((cols - 1) * (gh / gw)) + 1;

  const tileKeys = demTilesFor(bbox, 0.02);
  const targetDegPerPx = Math.min((east - west) / Math.max(1, cols - 1), (north - south) / Math.max(1, rows - 1));
  const tileInfos = [];
  for (const key of tileKeys) {
    const localPath = await findLocalDemTile(key);
    const url = demTileUrl(key);
    try {
      const tiff = localPath
        ? await fromFile(localPath)
        : await fromUrl(url, { blockSize: 64 * 1024 });
      const baseImage = await tiff.getImage(0);
      const [baseOx, baseOy] = baseImage.getOrigin();
      const [baseRx, baseRy] = baseImage.getResolution();
      const baseW = baseImage.getWidth();
      const baseH = baseImage.getHeight();
      let image = baseImage;
      let rx = baseRx;
      let ry = baseRy;
      let w = baseW;
      let h = baseH;
      if (!localPath) {
        // For remote COGs on large bboxes, pick the coarsest overview that still oversamples the target grid.
        const count = await tiff.getImageCount();
        for (let idx = 1; idx < count; idx++) {
          const ov = await tiff.getImage(idx);
          // Overview IFDs often omit affine tags; derive their resolution from
          // the base image and only inspect overview dimensions.
          const ovW = ov.getWidth();
          const ovH = ov.getHeight();
          const orx = baseRx * (baseW / ovW);
          const ory = baseRy * (baseH / ovH);
          if (Math.max(Math.abs(orx), Math.abs(ory)) <= targetDegPerPx * 1.1) {
            image = ov;
            rx = orx;
            ry = ory;
            w = ovW;
            h = ovH;
          } else {
            break;
          }
        }
      }
      // Overview origins match the base image. Never query affine metadata
      // from remote overview IFDs.
      const ox = baseOx;
      const oy = baseOy;
      const padDeg = 0.002;
      const x0 = clamp(Math.floor((west - padDeg - ox) / rx), 0, w - 1);
      const x1 = clamp(Math.ceil((east + padDeg - ox) / rx), x0 + 1, w);
      const y0 = clamp(Math.floor((north + padDeg - oy) / ry), 0, h - 1);
      const y1 = clamp(Math.ceil((south - padDeg - oy) / ry), y0 + 1, h);
      if (x1 > x0 && y1 > y0) {
        const raster = await image.readRasters({ window: [x0, y0, x1, y1], samples: [0], interleave: true });
        tileInfos.push({
          key,
          ox: ox + x0 * rx,
          oy: oy + y0 * ry,
          rx,
          ry,
          w: x1 - x0,
          h: y1 - y0,
          noData: image.getGDALNoData(),
          data: raster,
        });
      }
      await tiff.close();
    } catch (err) {
      // Missing ocean/edge tile returns 404; keep searching remaining tiles.
      if (!String(err?.message ?? err).includes('404')) {
        console.error(`[cog_reader] tile ${key} warning:`, err?.message ?? err);
      }
    }
  }
  if (!tileInfos.length) {
    throw new Error('No Copernicus GLO-30 DEM tiles available for this bbox');
  }

  // Bilinearly resample merged tiles onto north-row-first target grid (rows x cols).
  const out = new Float32Array(rows * cols);
  let validCount = 0;
  let minElev = Infinity;
  let maxElev = -Infinity;

  for (let r = 0; r < rows; r++) {
    const lat = north - (north - south) * (r / Math.max(1, rows - 1));
    for (let c = 0; c < cols; c++) {
      const lon = west + (east - west) * (c / Math.max(1, cols - 1));
      let val = NaN;
      for (const t of tileInfos) {
        const fx = (lon - t.ox) / t.rx - 0.5;
        const fy = (lat - t.oy) / t.ry - 0.5;
        if (fx >= -0.5 && fx <= t.w - 0.5 && fy >= -0.5 && fy <= t.h - 0.5) {
          const x0 = clamp(Math.floor(fx), 0, t.w - 2);
          const y0 = clamp(Math.floor(fy), 0, t.h - 2);
          const tx = clamp(fx - x0, 0, 1);
          const ty = clamp(fy - y0, 0, 1);
          const v00 = t.data[y0 * t.w + x0];
          const v10 = t.data[y0 * t.w + x0 + 1];
          const v01 = t.data[(y0 + 1) * t.w + x0];
          const v11 = t.data[(y0 + 1) * t.w + x0 + 1];
          const nd = t.noData;
          const ok = [v00, v10, v01, v11].every((v) => Number.isFinite(v) && (nd === null || v !== nd));
          if (ok) {
            const top = v00 * (1 - tx) + v10 * tx;
            const bot = v01 * (1 - tx) + v11 * tx;
            val = top * (1 - ty) + bot * ty;
            break;
          }
        }
      }
      if (!Number.isFinite(val)) val = 0;
      else validCount++;
      if (val < minElev) minElev = val;
      if (val > maxElev) maxElev = val;
      out[r * cols + c] = val;
    }
  }

  const binPath = args.bin;
  await fs.mkdir(path.dirname(binPath), { recursive: true });
  await fs.writeFile(binPath, Buffer.from(out.buffer));

  const meta = {
    bounds: bbox,
    rows,
    cols,
    groundWidthM: Number(gw.toFixed(2)),
    groundHeightM: Number(gh.toFixed(2)),
    minElevM: Number(minElev.toFixed(3)),
    maxElevM: Number(maxElev.toFixed(3)),
    tiles: tileInfos.map((t) => t.key),
    validFraction: Number((validCount / (rows * cols)).toFixed(4)),
    binPath,
  };
  if (args.meta) {
    await fs.writeFile(args.meta, JSON.stringify(meta, null, 2));
  }
  console.log(JSON.stringify(meta));
}

async function readNdwi() {
  const bbox = parseBbox(args.bbox);
  const [west, south, east, north] = bbox;
  const cols = Number(args.cols ?? 256);
  const rows = Number(args.rows ?? 256);
  const maxCloudCover = Number(args.maxCloud ?? 15);
  const datetime = args.datetime ?? '2023-01-01T00:00:00Z/2026-12-31T23:59:59Z';

  const scene = await searchRecentLowCloudScene(bbox, datetime, maxCloudCover);
  if (!scene) {
    throw new Error('No Sentinel-2 L2A scene covers this bbox');
  }
  console.log(`[cog_reader] selected Sentinel-2 scene ${scene.id} (${scene.properties?.datetime ?? 'unknown date'}, cloud ${scene.properties?.['eo:cloud_cover'] ?? 'unknown'}%)`);
  const proj = sceneProjection(scene);
  if (!proj.zone) {
    throw new Error(`Cannot determine UTM zone for scene ${scene.id}`);
  }
  const corners = [
    utmForward(west, south, proj.zone, proj.north),
    utmForward(east, south, proj.zone, proj.north),
    utmForward(west, north, proj.zone, proj.north),
    utmForward(east, north, proj.zone, proj.north),
  ];
  const minX = Math.min(...corners.map((c) => c[0])) - 60;
  const maxX = Math.max(...corners.map((c) => c[0])) + 60;
  const minY = Math.min(...corners.map((c) => c[1])) - 60;
  const maxY = Math.max(...corners.map((c) => c[1])) + 60;

  const greenUrl = scene.assets?.green?.href;
  const nirUrl = scene.assets?.nir?.href;
  if (!greenUrl || !nirUrl) {
    throw new Error(`Sentinel-2 scene ${scene.id} missing green/nir COG assets`);
  }

  const [gTiff, nTiff] = await Promise.all([
    fromUrl(greenUrl, { blockSize: 64 * 1024 }),
    fromUrl(nirUrl, { blockSize: 64 * 1024 }),
  ]);
  // Read base IFD affine metadata once, then select the coarsest overview that
  // matches the requested grid resolution (deriving overview transforms from
  // the base image, never querying affine tags on overview IFDs).
  const [gBase, nBase, gCount, nCount] = await Promise.all([
    gTiff.getImage(0),
    nTiff.getImage(0),
    gTiff.getImageCount(),
    nTiff.getImageCount(),
  ]);
  const [ox, oy] = gBase.getOrigin();
  const [baseRx, baseRy] = gBase.getResolution();
  const baseW = gBase.getWidth();
  const baseH = gBase.getHeight();
  const [groundW, groundH] = groundSizeMeters(bbox);
  const targetMPerPx = Math.min(groundW / Math.max(1, cols - 1), groundH / Math.max(1, rows - 1));

  let gImg = gBase;
  let nImg = nBase;
  let rx = baseRx;
  let ry = baseRy;
  let gw = baseW;
  let gh = baseH;
  const ovLimit = Math.min(gCount, nCount);
  for (let idx = 1; idx < ovLimit; idx++) {
    const [gOv, nOv] = await Promise.all([gTiff.getImage(idx), nTiff.getImage(idx)]);
    const ovW = gOv.getWidth();
    const ovH = gOv.getHeight();
    if (nOv.getWidth() !== ovW || nOv.getHeight() !== ovH) break;
    const orx = baseRx * (baseW / ovW);
    const ory = baseRy * (baseH / ovH);
    if (Math.max(Math.abs(orx), Math.abs(ory)) <= targetMPerPx * 1.25) {
      gImg = gOv;
      nImg = nOv;
      rx = orx;
      ry = ory;
      gw = ovW;
      gh = ovH;
    } else {
      break;
    }
  }

  const x0 = clamp(Math.floor((minX - ox) / rx), 0, gw - 1);
  const x1 = clamp(Math.ceil((maxX - ox) / rx), x0 + 1, gw);
  const y0 = clamp(Math.floor((maxY - oy) / ry), 0, gh - 1);
  const y1 = clamp(Math.ceil((minY - oy) / ry), y0 + 1, gh);

  const [gBuf, nBuf] = await Promise.all([
    gImg.readRasters({ window: [x0, y0, x1, y1], samples: [0], interleave: true }),
    nImg.readRasters({ window: [x0, y0, x1, y1], samples: [0], interleave: true }),
  ]);
  await Promise.all([gTiff.close(), nTiff.close()]);

  const sw = x1 - x0;
  const sh = y1 - y0;
  const sx0 = ox + x0 * rx;
  const sy0 = oy + y0 * ry;

  const out = new Float32Array(rows * cols);
  for (let r = 0; r < rows; r++) {
    const lat = north - (north - south) * (r / Math.max(1, rows - 1));
    for (let c = 0; c < cols; c++) {
      const lon = west + (east - west) * (c / Math.max(1, cols - 1));
      const [ux, uy] = utmForward(lon, lat, proj.zone, proj.north);
      const fx = (ux - sx0) / rx - 0.5;
      const fy = (uy - sy0) / ry - 0.5;
      const ix0 = clamp(Math.floor(fx), 0, Math.max(0, sw - 2));
      const iy0 = clamp(Math.floor(fy), 0, Math.max(0, sh - 2));
      const ix1 = Math.min(ix0 + 1, sw - 1);
      const iy1 = Math.min(iy0 + 1, sh - 1);
      const tx = clamp(fx - ix0, 0, 1);
      const ty = clamp(fy - iy0, 0, 1);
      const sample = (buf) => {
        const a = buf[iy0 * sw + ix0] * (1 - tx) + buf[iy0 * sw + ix1] * tx;
        const b = buf[iy1 * sw + ix0] * (1 - tx) + buf[iy1 * sw + ix1] * tx;
        return a * (1 - ty) + b * ty;
      };
      const g = sample(gBuf);
      const n = sample(nBuf);
      out[r * cols + c] = g + n > 0 ? (g - n) / (g + n) : -1;
    }
  }

  const binPath = args.bin;
  await fs.mkdir(path.dirname(binPath), { recursive: true });
  await fs.writeFile(binPath, Buffer.from(out.buffer));
  const meta = {
    sceneId: scene.id,
    datetime: scene.properties?.datetime ?? null,
    cloudCover: scene.properties?.['eo:cloud_cover'] ?? null,
    rows,
    cols,
    binPath,
  };
  if (args.meta) {
    await fs.writeFile(args.meta, JSON.stringify(meta, null, 2));
  }
  console.log(JSON.stringify(meta));
}

function outputDimensions(bbox, maxPx) {
  const [gw, gh] = groundSizeMeters(bbox);
  const longest = Math.max(gw, gh);
  return [
    Math.max(1, Math.round(maxPx * gw / longest)),
    Math.max(1, Math.round(maxPx * gh / longest)),
  ];
}

async function writeTciOutput({ bbox, width, height, sceneId, datetime, cloudCover, jpeg }) {
  const outPath = path.resolve(String(args.out));
  const metaPath = path.resolve(String(args.meta));
  await fs.mkdir(path.dirname(outPath), { recursive: true });
  await fs.mkdir(path.dirname(metaPath), { recursive: true });
  await fs.writeFile(outPath, jpeg);
  const meta = { bounds: bbox, width, height, sceneId, datetime, cloudCover, outPath };
  await fs.writeFile(metaPath, JSON.stringify(meta, null, 2));
  console.log(JSON.stringify(meta));
}

async function readLocalSatelliteTci(bbox, width, height) {
  const imagePath = path.join(IMAGERY_DIR, 'satellite.jpg');
  const metaPath = path.join(IMAGERY_DIR, 'satellite.json');
  let satellite;
  try {
    satellite = JSON.parse(await fs.readFile(metaPath, 'utf8'));
    await fs.access(imagePath);
  } catch {
    return false;
  }
  const bounds = satellite.bounds;
  if (!Array.isArray(bounds) || bounds.length !== 4
      || !(bbox[0] > bounds[0] && bbox[1] > bounds[1]
        && bbox[2] < bounds[2] && bbox[3] < bounds[3])) {
    return false;
  }
  if (/eox/i.test(String(satellite.scene?.sourceUrl ?? ''))) {
    throw new Error('拒绝 EOX 影像源（非商用许可）');
  }
  const [west, south, east, north] = bbox;
  const [sw, ss, se, sn] = bounds;
  const srcW = Number(satellite.width);
  const srcH = Number(satellite.height);
  if (!srcW || !srcH || !(sw < se && ss < sn)) return false;

  const left = clamp(Math.floor((west - sw) / (se - sw) * srcW), 0, srcW - 1);
  const right = clamp(Math.ceil((east - sw) / (se - sw) * srcW), left + 1, srcW);
  const top = clamp(Math.floor((sn - north) / (sn - ss) * srcH), 0, srcH - 1);
  const bottom = clamp(Math.ceil((sn - south) / (sn - ss) * srcH), top + 1, srcH);
  // The cache is already north-up in WGS84. Keep this crop path lightweight
  // by limiting libvips workers rather than reprojecting its pixels again.
  sharp.concurrency(2);
  const jpeg = await sharp(imagePath)
    .extract({ left, top, width: right - left, height: bottom - top })
    .resize(width, height, { fit: 'fill', kernel: 'nearest' })
    .jpeg({ quality: 90, optimiseCoding: false })
    .toBuffer();
  await writeTciOutput({
    bbox,
    width,
    height,
    sceneId: satellite.scene?.id ?? null,
    datetime: satellite.scene?.datetime ?? null,
    cloudCover: satellite.scene?.cloudCoverPercent ?? null,
    jpeg,
  });
  return true;
}

async function readTci() {
  const bbox = parseBbox(args.bbox);
  const [west, south, east, north] = bbox;
  if (!(west < east && south < north)) throw new Error('Invalid --bbox extent');
  if (!args.out || !args.meta) throw new Error('tci requires --out and --meta');
  const maxPx = clamp(Math.floor(Number(args.maxPx ?? 1024)), 1, 8192);
  if (!Number.isFinite(maxPx)) throw new Error('Invalid --maxPx');
  const [width, height] = outputDimensions(bbox, maxPx);

  if (await readLocalSatelliteTci(bbox, width, height)) return;

  const scene = await searchRecentLowCloudScene(
    bbox,
    args.datetime ?? '2023-01-01T00:00:00Z/2026-12-31T23:59:59Z',
    Number(args.maxCloud ?? 15),
    ['visual'],
  );
  if (!scene) throw new Error('No Sentinel-2 L2A scene with TCI covers this bbox');
  console.log(`[cog_reader] selected Sentinel-2 scene ${scene.id} (${scene.properties?.datetime ?? 'unknown date'}, cloud ${scene.properties?.['eo:cloud_cover'] ?? 'unknown'}%)`);
  const projection = sceneProjection(scene);
  if (!projection.tciUrl) throw new Error(`Sentinel-2 scene ${scene.id} missing visual (TCI) asset`);
  if (/eox/i.test(projection.tciUrl)) throw new Error('拒绝 EOX 影像源（非商用许可）');
  if (!projection.zone) throw new Error(`Cannot determine UTM zone for scene ${scene.id}`);

  const tiff = await fromUrl(projection.tciUrl, { blockSize: 64 * 1024 });
  let rgb;
  try {
    const baseImage = await tiff.getImage(0);
    const [ox, oy] = baseImage.getOrigin();
    const [baseRx, baseRy] = baseImage.getResolution();
    const baseW = baseImage.getWidth();
    const baseH = baseImage.getHeight();
    const [groundW, groundH] = groundSizeMeters(bbox);
    const targetMPerPx = Math.min(groundW / Math.max(1, width), groundH / Math.max(1, height));

    let image = baseImage;
    let rx = baseRx;
    let ry = baseRy;
    let imgW = baseW;
    let imgH = baseH;
    const imgCount = await tiff.getImageCount();
    for (let idx = 1; idx < imgCount; idx++) {
      const ov = await tiff.getImage(idx);
      const ovW = ov.getWidth();
      const ovH = ov.getHeight();
      const orx = baseRx * (baseW / ovW);
      const ory = baseRy * (baseH / ovH);
      // Allow up to 2.2x upsampling from a COG overview (e.g. 20m overview -> ~10m preview)
      // to cut remote S3 COG downloads by 4x-16x on slow links.
      if (Math.max(Math.abs(orx), Math.abs(ory)) <= targetMPerPx * 2.2) {
        image = ov;
        rx = orx;
        ry = ory;
        imgW = ovW;
        imgH = ovH;
      } else {
        break;
      }
    }

    const corners = [
      utmForward(west, south, projection.zone, projection.north),
      utmForward(east, south, projection.zone, projection.north),
      utmForward(west, north, projection.zone, projection.north),
      utmForward(east, north, projection.zone, projection.north),
    ];
    const xs = corners.map((p) => p[0]);
    const ys = corners.map((p) => p[1]);
    const pad = 4;
    const x0 = clamp(Math.floor((Math.min(...xs) - ox) / rx) - pad, 0, imgW - 1);
    const x1 = clamp(Math.ceil((Math.max(...xs) - ox) / rx) + pad, x0 + 1, imgW);
    const y0 = clamp(Math.floor((Math.max(...ys) - oy) / ry) - pad, 0, imgH - 1);
    const y1 = clamp(Math.ceil((Math.min(...ys) - oy) / ry) + pad, y0 + 1, imgH);
    const raster = await image.readRasters({
      window: [x0, y0, x1, y1],
      samples: [0, 1, 2],
      interleave: true,
    });
    const srcW = x1 - x0;
    const srcH = y1 - y0;
    const project = (lon, lat) => utmForward(lon, lat, projection.zone, projection.north);
    rgb = Buffer.alloc(width * height * 3);
    const sampleChannel = (fx, fy, channel) => {
      const x = clamp(fx, 0, srcW - 1.000001);
      const y = clamp(fy, 0, srcH - 1.000001);
      const ix0 = Math.floor(x);
      const iy0 = Math.floor(y);
      const ix1 = Math.min(ix0 + 1, srcW - 1);
      const iy1 = Math.min(iy0 + 1, srcH - 1);
      const tx = x - ix0;
      const ty = y - iy0;
      const at = (xx, yy) => raster[(yy * srcW + xx) * 3 + channel];
      return Math.round(at(ix0, iy0) * (1 - tx) * (1 - ty)
        + at(ix1, iy0) * tx * (1 - ty)
        + at(ix0, iy1) * (1 - tx) * ty
        + at(ix1, iy1) * tx * ty);
    };
    for (let y = 0; y < height; y++) {
      const lat = north - ((y + 0.5) / height) * (north - south);
      for (let x = 0; x < width; x++) {
        const lon = west + ((x + 0.5) / width) * (east - west);
        const [utmX, utmY] = project(lon, lat);
        const fx = (utmX - ox) / rx - 0.5 - x0;
        const fy = (utmY - oy) / ry - 0.5 - y0;
        const offset = (y * width + x) * 3;
        for (let channel = 0; channel < 3; channel++) {
          rgb[offset + channel] = sampleChannel(fx, fy, channel);
        }
      }
    }
  } finally {
    await tiff.close();
  }
  const jpeg = await sharp(rgb, { raw: { width, height, channels: 3 } })
    .modulate({ brightness: 1.08 })
    .jpeg({ quality: 90, chromaSubsampling: '4:4:4' })
    .toBuffer();
  await writeTciOutput({
    bbox,
    width,
    height,
    sceneId: scene.id,
    datetime: scene.properties?.datetime ?? null,
    cloudCover: scene.properties?.['eo:cloud_cover'] ?? null,
    jpeg,
  });
}

if (cmd === 'dem') {
  await readDem();
} else if (cmd === 'ndwi') {
  await readNdwi();
} else if (cmd === 'tci') {
  await readTci();
} else {
  console.error('Usage: cog_reader.mjs <dem|ndwi|tci> ...');
  process.exit(2);
}
