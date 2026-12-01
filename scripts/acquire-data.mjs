import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { fromFile, fromUrl } from 'geotiff';
import sharp from 'sharp';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DATA = path.join(ROOT, 'data');
const DEM_URL = 'https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N40_00_E124_00_DEM/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif';
const DEM_FILE = path.join(DATA, 'source', 'Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif');
const SCENE_ID = 'S2A_51TXE_20240827_0_L2A';
const STAC_URL = `https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/${SCENE_ID}`;
const TCI_URL = `https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/51/T/XE/2024/8/S2A_51TXE_20240827_0_L2A/TCI.tif`;
const BUFFER_FRACTION = 0.125;
const OUTPUT_NODATA = -9999;

await Promise.all([
  fs.mkdir(path.join(DATA, 'dem'), { recursive: true }),
  fs.mkdir(path.join(DATA, 'imagery'), { recursive: true }),
  fs.mkdir(path.join(DATA, 'source'), { recursive: true }),
]);

const aoi = JSON.parse(await fs.readFile(path.join(DATA, 'aoi.geojson'), 'utf8'));
const primary = aoi.features.find((f) => f.properties.id === 'aoi');
const [west, south, east, north] = primary.properties.bbox_wgs84;

async function exists(file) {
  try { await fs.access(file); return true; } catch { return false; }
}
async function sha256(file) {
  const hash = crypto.createHash('sha256');
  hash.update(await fs.readFile(file));
  return hash.digest('hex');
}
function round(value, digits = 9) {
  return Number(value.toFixed(digits));
}
function haversine(lon1, lat1, lon2, lat2) {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 6371008.8 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

// WGS84 lon/lat -> UTM zone 51N (EPSG:32651), Snyder series.
function wgs84ToUtm51(lon, lat) {
  const a = 6378137;
  const f = 1 / 298.257223563;
  const k0 = 0.9996;
  const e2 = f * (2 - f);
  const ep2 = e2 / (1 - e2);
  const rad = Math.PI / 180;
  const phi = lat * rad;
  const lambda = lon * rad;
  const lambda0 = 123 * rad;
  const sinPhi = Math.sin(phi);
  const cosPhi = Math.cos(phi);
  const tanPhi = Math.tan(phi);
  const N = a / Math.sqrt(1 - e2 * sinPhi ** 2);
  const T = tanPhi ** 2;
  const C = ep2 * cosPhi ** 2;
  const A = cosPhi * (lambda - lambda0);
  const M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
    - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * Math.sin(2 * phi)
    + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * Math.sin(4 * phi)
    - (35 * e2 ** 3 / 3072) * Math.sin(6 * phi));
  const x = 500000 + k0 * N * (A + (1 - T + C) * A ** 3 / 6
    + (5 - 18 * T + T ** 2 + 72 * C - 58 * ep2) * A ** 5 / 120);
  const y = k0 * (M + N * tanPhi * (A ** 2 / 2
    + (5 - T + 9 * C + 4 * C ** 2) * A ** 4 / 24
    + (61 - 58 * T + T ** 2 + 600 * C - 330 * ep2) * A ** 6 / 720));
  return [x, y];
}

console.log('Reading Copernicus GLO-30...');
const demTiff = await (await exists(DEM_FILE) ? fromFile(DEM_FILE) : fromUrl(DEM_URL));
const demImage = await demTiff.getImage();
if (demImage.getWidth() !== 3600 || demImage.getHeight() !== 3600) throw new Error('Unexpected DEM dimensions');
const [demOriginX, demOriginY] = demImage.getOrigin();
const [demResX, demResY] = demImage.getResolution();
const x0Aoi = Math.ceil((west - demOriginX) / demResX - 1e-9);
const x1Aoi = Math.floor((east - demOriginX) / demResX + 1e-9);
const y0Aoi = Math.ceil((north - demOriginY) / demResY - 1e-9);
const y1Aoi = Math.floor((south - demOriginY) / demResY + 1e-9);
const marginX = Math.round((x1Aoi - x0Aoi) * BUFFER_FRACTION);
const marginY = Math.round((y1Aoi - y0Aoi) * BUFFER_FRACTION);
const window = [x0Aoi - marginX, y0Aoi - marginY, x1Aoi + marginX, y1Aoi + marginY];
const demWidth = window[2] - window[0];
const demHeight = window[3] - window[1];
const demRasters = await demImage.readRasters({ window, samples: [0], interleave: true });
await demTiff.close();
const demValues = new Float32Array(demWidth * demHeight);
const out = Buffer.allocUnsafe(demValues.length * 4);
let min = Infinity;
let max = -Infinity;
let sum = 0;
let validCount = 0;
let nodataCount = 0;
for (let i = 0; i < demValues.length; i++) {
  const source = Number(demRasters[i]);
  const valid = Number.isFinite(source) && source >= -1000 && source <= 9000;
  const value = valid ? source : OUTPUT_NODATA;
  demValues[i] = value;
  out.writeFloatLE(value, i * 4);
  if (valid) {
    min = Math.min(min, value);
    max = Math.max(max, value);
    sum += value;
    validCount++;
  } else nodataCount++;
}
if (!validCount || min === max) throw new Error('DEM is empty or constant');
await fs.writeFile(path.join(DATA, 'dem', 'dem.f32'), out);
const bounds = [
  demOriginX + window[0] * demResX,
  demOriginY + window[3] * demResY,
  demOriginX + window[2] * demResX,
  demOriginY + window[1] * demResY,
].map((v) => round(v));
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
    source: demImage.getGDALNoData(),
    outputValue: OUTPUT_NODATA,
    count: nodataCount,
    handling: 'Non-finite or source values outside [-1000,9000] m are written as -9999; no interpolation was required in this crop.',
  },
  source: {
    product: 'Copernicus DEM GLO-30 (DSM)',
    url: DEM_URL,
    localFile: await exists(DEM_FILE) ? 'data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif' : null,
    sha256: await exists(DEM_FILE) ? await sha256(DEM_FILE) : null,
    sourceDimensions: [demImage.getWidth(), demImage.getHeight()],
    sourceWindow: window,
    sourceWindowConvention: '[left,top,right,bottom], right/bottom exclusive',
  },
  crop: {
    inputAoiBounds: [west, south, east, north],
    requestedBufferFraction: BUFFER_FRACTION,
    marginPixels: [marginX, marginY, marginX, marginY],
    actualBufferFraction: {
      westEast: round(marginX / (x1Aoi - x0Aoi), 5),
      southNorth: round(marginY / (y1Aoi - y0Aoi), 5),
    },
  },
  attribution: '© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.',
  generatedAt: new Date().toISOString(),
};
await fs.writeFile(path.join(DATA, 'dem', 'dem.json'), JSON.stringify(demMeta, null, 2) + '\n');
console.log(`DEM: ${demWidth}x${demHeight}, ${min.toFixed(2)}–${max.toFixed(2)} m, nodata=${nodataCount}`);

console.log('Fetching Sentinel-2 STAC metadata...');
const stacResponse = await fetch(STAC_URL);
if (!stacResponse.ok) throw new Error(`STAC HTTP ${stacResponse.status}`);
const stac = await stacResponse.json();
await fs.writeFile(path.join(DATA, 'source', `${SCENE_ID}.stac.json`), JSON.stringify(stac, null, 2) + '\n');
if (stac.assets.visual.href !== TCI_URL) throw new Error('Unexpected TCI asset URL');

console.log('Reading Sentinel-2 L2A TCI COG window...');
const tciTiff = await fromUrl(TCI_URL);
const tciImage = await tciTiff.getImage();
const [utmOriginX, utmOriginY] = tciImage.getOrigin();
const [utmResX, utmResY] = tciImage.getResolution();
const corners = [
  wgs84ToUtm51(bounds[0], bounds[1]), wgs84ToUtm51(bounds[2], bounds[1]),
  wgs84ToUtm51(bounds[0], bounds[3]), wgs84ToUtm51(bounds[2], bounds[3]),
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

const midLat = (bounds[1] + bounds[3]) / 2;
const groundWidth = haversine(bounds[0], midLat, bounds[2], midLat);
const groundHeight = haversine((bounds[0] + bounds[2]) / 2, bounds[1], (bounds[0] + bounds[2]) / 2, bounds[3]);
const imageWidth = Math.round(groundWidth / 10);
const imageHeight = Math.round(groundHeight / 10);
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
    const [utmX, utmY] = wgs84ToUtm51(lon, lat);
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
  sourceType: 'single-scene Sentinel-2 L2A true-color COG, bilinearly reprojected from EPSG:32651; no WMTS tile mosaic',
  tileRange: null,
  scene: {
    id: SCENE_ID,
    stac: STAC_URL,
    datetime: stac.properties.datetime,
    platform: stac.properties.platform,
    cloudCoverPercent: stac.properties['eo:cloud_cover'],
    mgrsTile: stac.properties['grid:code'],
    sourceCrs: 'EPSG:32651',
    sourceGsdMeters: stac.assets.visual.gsd,
    sourceUrl: TCI_URL,
    sourceWindow: tciWindow,
    sourceWindowConvention: '[left,top,right,bottom], right/bottom exclusive',
    sourceWindowDimensions: [tciWidth, tciHeight],
  },
  processing: {
    resampling: 'bilinear RGB',
    jpegQuality: 90,
    chromaSubsampling: '4:4:4',
    targetMetersPerPixel: 10,
  },
  quality: {
    pureBlackPixels: outputBlack,
    pureBlackFraction: round(outputBlack / (imageWidth * imageHeight), 9),
    channelMeans: stats.channels.slice(0, 3).map((c) => round(c.mean, 3)),
    channelStdDev: stats.channels.slice(0, 3).map((c) => round(c.stdev, 3)),
    sceneNodataNote: 'The whole-scene nodata percentage is not applicable to this AOI; pure-black output is measured on the delivered crop.',
  },
  attribution: 'Contains modified Copernicus Sentinel data 2024; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.',
  license: 'Copernicus Sentinel Data Legal Notice (free use with attribution); see data/source STAC license link.',
  generatedAt: new Date().toISOString(),
  sha256: crypto.createHash('sha256').update(jpeg).digest('hex'),
};
await fs.writeFile(path.join(DATA, 'imagery', 'satellite.json'), JSON.stringify(satelliteMeta, null, 2) + '\n');
console.log(`Imagery: ${imageWidth}x${imageHeight}, black=${outputBlack}, RGB means=${satelliteMeta.quality.channelMeans.join(',')}`);
console.log('Acquisition complete.');
