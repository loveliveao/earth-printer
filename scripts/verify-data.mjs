import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import { loadSite } from './lib/site.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DATA = path.join(ROOT, 'data');
const checks = [];
const check = (name, passed, evidence) => {
  checks.push({ name, status: passed ? 'passed' : 'failed', evidence });
  if (!passed) console.error('FAIL:', name, evidence);
};
const close = (a, b, epsilon = 1e-8) => Math.abs(a - b) <= epsilon;
const round = (v, n = 3) => Number(v.toFixed(n));

const site = await loadSite(ROOT, { config: (process.argv.find((a) => a.startsWith('--config=')) ?? '').slice(9) || undefined });
const dem = JSON.parse(await fs.readFile(path.join(DATA, 'dem', 'dem.json'), 'utf8'));
const satellite = JSON.parse(await fs.readFile(path.join(DATA, 'imagery', 'satellite.json'), 'utf8'));
const aoi = site.aoi;
const primary = aoi.features.find((f) => f.properties.id === site.aoiFeatureId) ?? aoi.features.find((f) => f.geometry.type === 'Polygon');
const aoiBounds = primary.properties.bbox_wgs84;
const bytes = await fs.readFile(path.join(DATA, 'dem', 'dem.f32'));
const expectedBytes = dem.width * dem.height * 4;
check('DEM byte length', bytes.length === expectedBytes, `${bytes.length} bytes; expected ${expectedBytes}`);

const values = new Float32Array(dem.width * dem.height);
let min = Infinity;
let max = -Infinity;
let sum = 0;
let valid = 0;
let invalid = 0;
for (let i = 0; i < values.length; i++) {
  const value = bytes.readFloatLE(i * 4);
  values[i] = value;
  if (Number.isFinite(value) && value !== dem.noData.outputValue) {
    min = Math.min(min, value);
    max = Math.max(max, value);
    sum += value;
    valid++;
  } else invalid++;
}
const mean = sum / valid;
let variance = 0;
for (const value of values) if (value !== dem.noData.outputValue) variance += (value - mean) ** 2;
const stdDev = Math.sqrt(variance / valid);
check('DEM finite/nonconstant mountain terrain', valid > 0 && min >= -100 && max < 9000 && max - min > 50 && stdDev > 5,
  `min=${round(min)} m, max=${round(max)} m, mean=${round(mean)} m, stddev=${round(stdDev)} m`);
check('DEM metadata statistics match binary', close(min, dem.min, 0.002) && close(max, dem.max, 0.002) && valid === dem.validCount && invalid === dem.noData.count,
  `valid=${valid}, invalid=${invalid}; metadata min/max=${dem.min}/${dem.max}`);

check('DEM crop contains primary AOI', dem.bounds[0] <= aoiBounds[0] && dem.bounds[1] <= aoiBounds[1] && dem.bounds[2] >= aoiBounds[2] && dem.bounds[3] >= aoiBounds[3],
  `crop=${JSON.stringify(dem.bounds)}; AOI=${JSON.stringify(aoiBounds)}`);
const actualEW = (aoiBounds[0] - dem.bounds[0]) / (aoiBounds[2] - aoiBounds[0]);
const actualNS = (aoiBounds[1] - dem.bounds[1]) / (aoiBounds[3] - aoiBounds[1]);
check('DEM buffer is 10–15 percent per side', actualEW >= 0.10 && actualEW <= 0.15 && actualNS >= 0.10 && actualNS <= 0.15,
  `west/east=${round(actualEW * 100, 2)}%, south/north≈${round(actualNS * 100, 2)}%`);

function sampleDem(lon, lat) {
  const fx = (lon - dem.bounds[0]) / (dem.bounds[2] - dem.bounds[0]) * dem.width - 0.5;
  const fy = (dem.bounds[3] - lat) / (dem.bounds[3] - dem.bounds[1]) * dem.height - 0.5;
  const x0 = Math.max(0, Math.min(dem.width - 2, Math.floor(fx)));
  const y0 = Math.max(0, Math.min(dem.height - 2, Math.floor(fy)));
  const tx = Math.max(0, Math.min(1, fx - x0));
  const ty = Math.max(0, Math.min(1, fy - y0));
  const at = (x, y) => values[y * dem.width + x];
  return at(x0, y0) * (1 - tx) * (1 - ty) + at(x0 + 1, y0) * tx * (1 - ty)
    + at(x0, y0 + 1) * (1 - tx) * ty + at(x0 + 1, y0 + 1) * tx * ty;
}
const pointIds = aoi.features.filter((f) => Number.isFinite(f.properties?.elevation_srtm_m)).map((f) => f.properties.id);
const pointChecks = [];
for (const id of pointIds) {
  const feature = aoi.features.find((f) => f.properties.id === id);
  const [lon, lat] = feature.geometry.coordinates;
  const glo30 = sampleDem(lon, lat);
  const srtm = feature.properties.elevation_srtm_m;
  const normalWaterLevel = feature.properties.normal_water_level_m ?? null;
  const delta = glo30 - srtm;
  const passed = Math.abs(delta) <= 25;
  const pixel = {
    x: round((lon - satellite.bounds[0]) / (satellite.bounds[2] - satellite.bounds[0]) * satellite.width, 2),
    y: round((satellite.bounds[3] - lat) / (satellite.bounds[3] - satellite.bounds[1]) * satellite.height, 2),
  };
  pointChecks.push({
    id, longitude: lon, latitude: lat, glo30Meters: round(glo30, 2), srtm30Meters: srtm,
    deltaMeters: round(delta, 2), toleranceMeters: 25, normalWaterLevelMeters: normalWaterLevel,
    imageryPixel: pixel, status: passed ? 'passed' : 'failed',
  });
  check(`Elevation cross-check: ${id}`, passed,
    `GLO-30=${round(glo30, 2)} m, SRTM=${srtm} m, delta=${round(delta, 2)} m`);
}

const imagePath = path.join(DATA, 'imagery', 'satellite.jpg');
const imageBytes = await fs.readFile(imagePath);
const image = sharp(imageBytes);
const metadata = await image.metadata();
check('JPEG dimensions match metadata', metadata.width === satellite.width && metadata.height === satellite.height && metadata.channels === 3,
  `${metadata.width}x${metadata.height}, channels=${metadata.channels}, format=${metadata.format}`);
check('DEM and imagery bounds exactly aligned', dem.bounds.length === 4 && dem.bounds.every((v, i) => close(v, satellite.bounds[i], 1e-9)),
  JSON.stringify(satellite.bounds));
const imageSha = crypto.createHash('sha256').update(imageBytes).digest('hex');
check('Imagery checksum matches metadata', imageSha === satellite.sha256, imageSha);
check('Imagery resolution approximately 10 m/px', Math.abs(satellite.metersPerPixel.eastWestAtCenter - 10) < 0.1 && Math.abs(satellite.metersPerPixel.northSouth - 10) < 0.1,
  JSON.stringify(satellite.metersPerPixel));
check('Commercially usable primary imagery source', Boolean(satellite.scene?.id) && satellite.tileRange === null && !String(satellite.scene.sourceUrl).includes('eox') && Number(satellite.scene.cloudCoverPercent ?? 0) <= site.imagery.maxCloudCover,
  `${satellite.scene.id}; cloud=${satellite.scene.cloudCoverPercent}% (阈值 ${site.imagery.maxCloudCover}%); single-scene COG; CRS=${satellite.scene.sourceCrs}`);

const { data, info } = await sharp(imageBytes).raw().toBuffer({ resolveWithObject: true });
let pureBlack = 0;
let nearBlack = 0;
let cloudLike = 0;
let constantBlocks = 0;
let blockCount = 0;
const block = 16;
for (let by = 0; by < info.height; by += block) {
  for (let bx = 0; bx < info.width; bx += block) {
    let n = 0;
    let sums = [0, 0, 0];
    let squares = [0, 0, 0];
    for (let y = by; y < Math.min(info.height, by + block); y++) {
      for (let x = bx; x < Math.min(info.width, bx + block); x++) {
        const i = (y * info.width + x) * 3;
        const r = data[i], g = data[i + 1], b = data[i + 2];
        const hi = Math.max(r, g, b), lo = Math.min(r, g, b);
        if (hi === 0) pureBlack++;
        if (hi < 8) nearBlack++;
        if (lo > 180 && hi - lo < 45) cloudLike++;
        const rgb = [r, g, b];
        for (let c = 0; c < 3; c++) { sums[c] += rgb[c]; squares[c] += rgb[c] ** 2; }
        n++;
      }
    }
    const flat = sums.every((sum, c) => Math.sqrt(Math.max(0, squares[c] / n - (sum / n) ** 2)) < 0.5);
    if (flat) constantBlocks++;
    blockCount++;
  }
}
const pixels = info.width * info.height;
const quality = {
  decodedPixels: pixels,
  pureBlackFraction: round(pureBlack / pixels, 8),
  nearBlackFraction: round(nearBlack / pixels, 8),
  cloudLikeBrightNeutralFraction: round(cloudLike / pixels, 8),
  constant16x16BlockFraction: round(constantBlocks / blockCount, 8),
  note: 'Cloud-like is a conservative bright/neutral pixel heuristic, not a replacement for the scene SCL cloud mask. Single-scene input has no inter-tile mosaic seams.',
};
check('No missing black image blocks', pureBlack / pixels < 0.0001 && nearBlack / pixels < 0.01 && constantBlocks / blockCount < 0.05,
  JSON.stringify(quality));
check('No significant bright cloud contamination in crop', cloudLike / pixels < 0.01,
  `bright neutral fraction=${(100 * cloudLike / pixels).toFixed(4)}%; scene cloud cover=${satellite.scene.cloudCoverPercent}%`);

const report = {
  status: checks.every((c) => c.status === 'passed') ? 'passed' : 'failed',
  generatedAt: new Date().toISOString(),
  dem: {
    dimensions: [dem.width, dem.height], bounds: dem.bounds, min, max, mean: round(mean), stdDev: round(stdDev),
    valid, invalid, fileBytes: bytes.length, sourceSha256: dem.source.sha256,
  },
  imagery: {
    dimensions: [metadata.width, metadata.height], bounds: satellite.bounds, scene: satellite.scene.id,
    cloudCoverPercent: satellite.scene.cloudCoverPercent, metersPerPixel: satellite.metersPerPixel,
    fileBytes: imageBytes.length, sha256: imageSha, quality,
  },
  pointChecks,
  checks,
};
await fs.writeFile(path.join(DATA, 'validation.json'), JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify({ status: report.status, checks: checks.length, dem: report.dem, imagery: report.imagery, pointChecks }, null, 2));
if (report.status !== 'passed') process.exitCode = 1;
