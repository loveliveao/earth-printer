#!/usr/bin/env node
/**
 * 数据获取：AOI → data/dem + data/imagery（站点无关）。
 *
 *   node scripts/acquire-data.mjs [--config=site.config.json] [--scene=<id>] [--tile=<key>] [--force]
 *
 * - 默认读 site.config.json；瓦片/场景留空时按 AOI 自动推导（跨 1° 边界会自动镶嵌）
 * - 只写 data/，不碰 out/；已存在的下载件默认复用（--force 重新下载）
 * - 输出 dem.json / satellite.json 的字段结构与旧版一致，便于历史构建对比
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { fromFile, fromUrl } from 'geotiff';
import sharp from 'sharp';
import {
  loadSite, demTilesFor, demTileUrl, demTileFile,
  fetchSceneById, searchScene, sceneProjection, utmForward,
} from './lib/site.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DATA = path.join(ROOT, 'data');
const SOURCE = path.join(DATA, 'source');
const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const m = /^--([^=]+)(?:=(.*))?$/.exec(a);
  return m ? [m[1], m[2] ?? true] : [a, true];
}));
const force = args.force === true;

const site = await loadSite(ROOT, { config: args.config });
const [west, south, east, north] = site.bounds;
const bufferFraction = site.dem.bufferFraction;

await Promise.all([
  fs.mkdir(path.join(DATA, 'dem'), { recursive: true }),
  fs.mkdir(path.join(DATA, 'imagery'), { recursive: true }),
  fs.mkdir(SOURCE, { recursive: true }),
]);

async function exists(file) {
  try { await fs.access(file); return true; } catch { return false; }
}
async function sha256(file) {
  const hash = crypto.createHash('sha256');
  hash.update(await fs.readFile(file));
  return hash.digest('hex');
}
const round = (value, digits = 9) => Number(value.toFixed(digits));
function haversine(lon1, lat1, lon2, lat2) {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 6371008.8 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

/* ------------------------------------------------------------------ */
/* 1. DEM 瓦片下载与裁剪（单瓦片原路径 / 跨边界镶嵌）                   */
/* ------------------------------------------------------------------ */

const tileKeys = site.dem.tile ? [String(site.dem.tile)]
  : (args.tile ? [String(args.tile)] : demTilesFor(site.bounds, bufferFraction));
console.log(`DEM 瓦片（${tileKeys.length}）：${tileKeys.join(', ')}`);

const tiles = [];
for (const key of tileKeys) {
  const url = demTileUrl(key);
  const file = path.join(SOURCE, demTileFile(key));
  if (force || !(await exists(file))) {
    console.log('  下载 ' + url);
    const res = await fetch(url);
    if (res.status === 404) { console.log('  跳过（该格无 DEM 数据）：' + key); continue; }
    if (!res.ok) throw new Error(`DEM 瓦片下载失败 ${res.status}：${url}`);
    await fs.writeFile(file, Buffer.from(await res.arrayBuffer()));
  }
  const tiff = await fromFile(file);
  const image = await tiff.getImage();
  const [ox, oy] = image.getOrigin();
  const [rx, ry] = image.getResolution();
  tiles.push({ key, url, file, tiff, image, ox, oy, rx, ry, w: image.getWidth(), h: image.getHeight(), noData: image.getGDALNoData() });
}
if (!tiles.length) throw new Error('AOI 范围内没有任何可用的 DEM 瓦片');
const baseRes = Math.abs(tiles[0].rx);
for (const t of tiles) {
  if (Math.abs(Math.abs(t.rx) - baseRes) > 1e-12 || Math.abs(Math.abs(t.ry) - baseRes) > 1e-12) {
    throw new Error(`不同瓦片分辨率不一致（${t.key}），暂不支持跨分辨率镶嵌`);
  }
}

const tile0 = tiles[0];
const demResX = tile0.rx;
const demResY = tile0.ry;

// AOI 在像素栅格下的窗口（与旧版同一套取整规则）
const x0Aoi = Math.ceil((west - tile0.ox) / demResX - 1e-9);
const x1Aoi = Math.floor((east - tile0.ox) / demResX + 1e-9);
const y0Aoi = Math.ceil((north - tile0.oy) / demResY - 1e-9);
const y1Aoi = Math.floor((south - tile0.oy) / demResY + 1e-9);
const marginX = Math.round((x1Aoi - x0Aoi) * bufferFraction);
const marginY = Math.round((y1Aoi - y0Aoi) * bufferFraction);

let demWidth, demHeight, demValues, bounds, sourceWindow, demSourceFiles;

if (tiles.length === 1) {
  // ---- 单瓦片：保持与历史构建完全一致的窗口与取整 ----
  const window = [x0Aoi - marginX, y0Aoi - marginY, x1Aoi + marginX, y1Aoi + marginY];
  demWidth = window[2] - window[0];
  demHeight = window[3] - window[1];
  const rasters = await tile0.image.readRasters({ window, samples: [0], interleave: true });
  demValues = new Float32Array(rasters.length);
  for (let i = 0; i < rasters.length; i++) demValues[i] = Number(rasters[i]);
  bounds = [
    tile0.ox + window[0] * demResX,
    tile0.oy + window[3] * demResY,
    tile0.ox + window[2] * demResX,
    tile0.oy + window[1] * demResY,
  ].map((v) => round(v));
  sourceWindow = window;
  demSourceFiles = [path.relative(ROOT, tile0.file)];
} else {
  // ---- 跨 1° 边界：在全球 1 arcsec 栅格上拼一张再裁 ----
  const RES = Math.abs(demResX);
  const anchorW = Math.min(...tiles.map((t) => t.ox));
  const anchorN = Math.max(...tiles.map((t) => t.oy));
  const gx = (lon) => Math.round((lon - anchorW) / RES);
  const gy = (lat) => Math.round((anchorN - lat) / RES);
  const gx0 = gx(west) - marginX;
  const gx1 = gx(east) + marginX;
  const gy0 = gy(north) - marginY;
  const gy1 = gy(south) + marginY;
  demWidth = gx1 - gx0;
  demHeight = gy1 - gy0;
  demValues = new Float32Array(demWidth * demHeight).fill(Number.NaN);
  for (const t of tiles) {
    // 瓦片在全局栅格上的位置（瓦片原点即其西北角）
    const tx = gx(t.ox);
    const ty = gy(t.oy);
    const lx0 = Math.max(0, gx0 - tx);
    const ly0 = Math.max(0, gy0 - ty);
    const lx1 = Math.min(t.w, gx1 - tx);
    const ly1 = Math.min(t.h, gy1 - ty);
    if (lx1 <= lx0 || ly1 <= ly0) continue;
    const rasters = await t.image.readRasters({ window: [lx0, ly0, lx1, ly1], samples: [0], interleave: true });
    const ow = lx1 - lx0;
    for (let row = 0; row < ly1 - ly0; row++) {
      const dst = (ty + ly0 + row - gy0) * demWidth + (tx + lx0 - gx0);
      for (let col = 0; col < ow; col++) demValues[dst + col] = Number(rasters[row * ow + col]);
    }
  }
  bounds = [
    anchorW + gx0 * RES, anchorN - gy1 * RES, anchorW + gx1 * RES, anchorN - gy0 * RES,
  ].map((v) => round(v));
  sourceWindow = [gx0, gy0, gx1, gy1];
  demSourceFiles = tiles.map((t) => path.relative(ROOT, t.file));
}
for (const t of tiles) await t.tiff.close();

// NODATA 归一化 + 统计（与旧版一致：非有限值或越界写成 -9999）
const out = Buffer.allocUnsafe(demValues.length * 4);
let min = Infinity;
let max = -Infinity;
let sum = 0;
let validCount = 0;
let nodataCount = 0;
for (let i = 0; i < demValues.length; i++) {
  const source = demValues[i];
  const valid = Number.isFinite(source) && source >= -1000 && source <= 9000;
  const value = valid ? source : -9999;
  demValues[i] = value;
  out.writeFloatLE(value, i * 4);
  if (valid) {
    min = Math.min(min, value);
    max = Math.max(max, value);
    sum += value;
    validCount++;
  } else nodataCount++;
}
if (!validCount || min === max) throw new Error('DEM 为空或为常数');
await fs.writeFile(path.join(DATA, 'dem', 'dem.f32'), out);

const demSha = [];
for (const f of demSourceFiles) demSha.push({ file: f, sha256: await sha256(path.join(ROOT, f)) });
const demMeta = {
  format: 'Float32 little-endian, row-major, north-to-south, one band',
  width: demWidth,
  height: demHeight,
  bounds,
  boundsOrder: '[west,south,east,north]',
  crs: 'EPSG:4326',
  resolutionDegrees: [demResX, Math.abs(demResY)],
  nominalResolutionMeters: 30,
  min: round(min, 3),
  max: round(max, 3),
  mean: round(sum / validCount, 3),
  validCount,
  noData: {
    source: tile0.noData,
    outputValue: -9999,
    count: nodataCount,
    handling: 'Non-finite or source values outside [-1000,9000] m are written as -9999; no interpolation was required in this crop.',
  },
  source: {
    product: site.dem.product,
    url: tiles.length === 1 ? tile0.url : tiles.map((t) => t.url),
    localFile: demSourceFiles.length === 1 ? demSourceFiles[0] : demSourceFiles,
    sha256: demSha.length === 1 ? demSha[0].sha256 : demSha,
    sourceDimensions: [tile0.w, tile0.h],
    sourceWindow,
    sourceWindowConvention: '[left,top,right,bottom], right/bottom exclusive',
    tileCount: tiles.length,
  },
  crop: {
    inputAoiBounds: [west, south, east, north],
    requestedBufferFraction: bufferFraction,
    marginPixels: [marginX, marginY, marginX, marginY],
    actualBufferFraction: {
      westEast: round(marginX / (x1Aoi - x0Aoi), 5),
      southNorth: round(marginY / (y1Aoi - y0Aoi), 5),
    },
  },
  attribution: site.attribution.dem,
  generatedAt: new Date().toISOString(),
};
await fs.writeFile(path.join(DATA, 'dem', 'dem.json'), JSON.stringify(demMeta, null, 2) + '\n');
console.log(`DEM: ${demWidth}x${demHeight}, ${min.toFixed(2)}–${max.toFixed(2)} m, nodata=${nodataCount}`);

/* ------------------------------------------------------------------ */
/* 2. Sentinel-2 场景（配置锁定 or 自动选景）                          */
/* ------------------------------------------------------------------ */

const sceneId = args.scene ? String(args.scene) : site.imagery.sceneId;
let item;
if (sceneId) {
  console.log('使用指定场景：' + sceneId);
  item = await fetchSceneById(site, sceneId);
} else {
  console.log(`搜索场景（云量 < ${site.imagery.maxCloudCover}%，${site.imagery.datetime}）...`);
  item = await searchScene(site);
  if (!item) throw new Error('没有满足条件的 Sentinel-2 场景，请放宽 imagery.maxCloudCover 或 datetime');
  console.log('选中：' + item.id + '（云量 ' + item.properties['eo:cloud_cover'] + '%）');
}
const projection = sceneProjection(item);
if (!projection.tciUrl) throw new Error('场景缺少 visual（TCI）资产');
if (projection.tciUrl.includes('eox')) throw new Error('拒绝 EOX 影像源（非商用许可）');
if (!projection.zone) throw new Error('无法从场景推导 UTM 带号：' + projection.gridCode);

const stacFile = path.join(SOURCE, `${item.id}.stac.json`);
await fs.writeFile(stacFile, JSON.stringify(item, null, 2) + '\n');

console.log('读取 Sentinel-2 TCI COG 窗口...');
const tciTiff = await fromUrl(projection.tciUrl);
const tciImage = await tciTiff.getImage();
const [utmOriginX, utmOriginY] = tciImage.getOrigin();
const [utmResX, utmResY] = tciImage.getResolution();
const project = (lon, lat) => utmForward(lon, lat, projection.zone, projection.north);
const corners = [
  project(bounds[0], bounds[1]), project(bounds[2], bounds[1]),
  project(bounds[0], bounds[3]), project(bounds[2], bounds[3]),
];
const xs = corners.map((p) => p[0]);
const ys = corners.map((p) => p[1]);
const pad = 4;
const tciWindow = [
  Math.max(0, Math.floor((Math.min(...xs) - utmOriginX) / utmResX) - pad),
  Math.max(0, Math.floor((Math.max(...ys) - utmOriginY) / utmResY) - pad),
  Math.min(tciImage.getWidth(), Math.ceil((Math.max(...xs) - utmOriginX) / utmResX) + pad),
  Math.min(tciImage.getHeight(), Math.ceil((Math.min(...ys) - utmOriginY) / utmResY) + pad),
];
const tciWidth = tciWindow[2] - tciWindow[0];
const tciHeight = tciWindow[3] - tciWindow[1];
const tci = await tciImage.readRasters({ window: tciWindow, samples: [0, 1, 2], interleave: true });
await tciTiff.close();

/* ------------------------------------------------------------------ */
/* 3. 重投影到经纬度网格并出 JPEG                                       */
/* ------------------------------------------------------------------ */

const midLat = (bounds[1] + bounds[3]) / 2;
const groundWidth = haversine(bounds[0], midLat, bounds[2], midLat);
const groundHeight = haversine((bounds[0] + bounds[2]) / 2, bounds[1], (bounds[0] + bounds[2]) / 2, bounds[3]);
const targetMpp = site.imagery.targetMetersPerPixel;
const imageWidth = Math.round(groundWidth / targetMpp);
const imageHeight = Math.round(groundHeight / targetMpp);
const rgb = Buffer.alloc(imageWidth * imageHeight * 3);
let outputBlack = 0;
let sourceBlack = 0;
for (const v of tci) if (v === 0) sourceBlack++;
function sampleChannel(fx, fy, channel) {
  const x = Math.max(0, Math.min(tciWidth - 1.000001, fx));
  const y = Math.max(0, Math.min(tciHeight - 1.000001, fy));
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const x1 = Math.min(x0 + 1, tciWidth - 1);
  const y1 = Math.min(y0 + 1, tciHeight - 1);
  const tx = x - x0;
  const ty = y - y0;
  const at = (xx, yy) => tci[(yy * tciWidth + xx) * 3 + channel];
  return Math.round(at(x0, y0) * (1 - tx) * (1 - ty) + at(x1, y0) * tx * (1 - ty)
    + at(x0, y1) * (1 - tx) * ty + at(x1, y1) * tx * ty);
}
for (let y = 0; y < imageHeight; y++) {
  const lat = bounds[3] - ((y + 0.5) / imageHeight) * (bounds[3] - bounds[1]);
  for (let x = 0; x < imageWidth; x++) {
    const lon = bounds[0] + ((x + 0.5) / imageWidth) * (bounds[2] - bounds[0]);
    const [utmX, utmY] = project(lon, lat);
    const fx = (utmX - utmOriginX) / utmResX - 0.5 - tciWindow[0];
    const fy = (utmY - utmOriginY) / utmResY - 0.5 - tciWindow[1];
    const index = (y * imageWidth + x) * 3;
    for (let c = 0; c < 3; c++) rgb[index + c] = sampleChannel(fx, fy, c);
    if (rgb[index] === 0 && rgb[index + 1] === 0 && rgb[index + 2] === 0) outputBlack++;
  }
}
const jpeg = await sharp(rgb, { raw: { width: imageWidth, height: imageHeight, channels: 3 } })
  .jpeg({ quality: 90, chromaSubsampling: '4:4:4' }).toBuffer();
await fs.writeFile(path.join(DATA, 'imagery', 'satellite.jpg'), jpeg);

const stats = await sharp(jpeg).stats();
const sceneYear = String(item.properties?.datetime ?? '').slice(0, 4) || 'unknown';
const satelliteMeta = {
  format: 'JPEG, RGB, north-up; georeferenced by bounds (EPSG:4326 equirectangular lon/lat grid)',
  width: imageWidth,
  height: imageHeight,
  bounds,
  boundsOrder: '[west,south,east,north]',
  crs: 'EPSG:4326',
  metersPerPixel: {
    eastWestAtCenter: round(groundWidth / imageWidth, 4),
    northSouth: round(groundHeight / imageHeight, 4),
  },
  sourceType: `single-scene Sentinel-2 L2A true-color COG, bilinearly reprojected from EPSG:${projection.epsg}; no WMTS tile mosaic`,
  tileRange: null,
  scene: {
    id: item.id,
    stac: `${item.links?.self?.href ?? ''}` || null,
    datetime: item.properties?.datetime,
    platform: item.properties?.platform,
    cloudCoverPercent: item.properties?.['eo:cloud_cover'],
    mgrsTile: projection.gridCode,
    sourceCrs: `EPSG:${projection.epsg}`,
    sourceGsdMeters: item.assets?.visual?.gsd,
    sourceUrl: projection.tciUrl,
    sourceWindow: tciWindow,
    sourceWindowConvention: '[left,top,right,bottom], right/bottom exclusive',
    sourceWindowDimensions: [tciWidth, tciHeight],
  },
  processing: {
    resampling: 'bilinear RGB',
    jpegQuality: 90,
    chromaSubsampling: '4:4:4',
    targetMetersPerPixel: targetMpp,
  },
  quality: {
    pureBlackPixels: outputBlack,
    pureBlackFraction: round(outputBlack / (imageWidth * imageHeight), 9),
    channelMeans: stats.channels.slice(0, 3).map((c) => round(c.mean, 3)),
    channelStdDev: stats.channels.slice(0, 3).map((c) => round(c.stdev, 3)),
    sceneNodataNote: 'The whole-scene nodata percentage is not applicable to this AOI; pure-black output is measured on the delivered crop.',
  },
  attribution: `Contains modified Copernicus Sentinel data ${sceneYear}; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.`,
  license: 'Copernicus Sentinel Data Legal Notice (free use with attribution); see data/source STAC license link.',
  generatedAt: new Date().toISOString(),
  sha256: crypto.createHash('sha256').update(jpeg).digest('hex'),
};
await fs.writeFile(path.join(DATA, 'imagery', 'satellite.json'), JSON.stringify(satelliteMeta, null, 2) + '\n');
console.log(`Imagery: ${imageWidth}x${imageHeight}, black=${outputBlack}, RGB means=${satelliteMeta.quality.channelMeans.join(',')}`);
