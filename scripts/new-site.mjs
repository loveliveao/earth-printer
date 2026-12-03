#!/usr/bin/env node
/**
 * 新站点脚手架：把"换一座电站"变成一条命令。
 *
 *   node scripts/new-site.mjs --slug=xinjian-terrain --title="新建抽水蓄能 · 3D 地形" \
 *        --bbox=115.0,39.0,115.1,39.1 [--out=../xinjian-terrain] [--place="河北省"] [--force]
 *
 * 生成：目标目录 + scripts/ + viewer/ + package.json + site.config.json + data/aoi.geojson
 * 不复制 data/source、out/、render/、print/（这些由 build 生成）。
 * 之后在目标目录执行：npm install && npm run acquire && npm run build
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const m = /^--([^=]+)(?:=(.*))?$/.exec(a);
  return m ? [m[1], m[2] ?? true] : [a, true];
}));

if (!args.slug) {
  console.error('用法：node scripts/new-site.mjs --slug=<小写-连字符> --bbox=<west,south,east,north> [--title=...] [--out=路径] [--place=...] [--force]');
  process.exit(2);
}
const slug = String(args.slug);
if (!/^[a-z0-9][a-z0-9-]*$/.test(slug)) throw new Error('--slug 只能小写字母/数字/连字符');
const bbox = String(args.bbox ?? '').split(',').map(Number);
if (bbox.length !== 4 || bbox.some((v) => !Number.isFinite(v))) throw new Error('--bbox 需要 west,south,east,north 四个数字');
const [w, s, e, n] = bbox;
if (!(e > w && n > s)) throw new Error('--bbox 需满足 east > west 且 north > south');
const title = String(args.title ?? `${slug} · 真实 3D 地形`);
const place = String(args.place ?? '');
const outDir = path.resolve(ROOT, String(args.out ?? path.join('..', slug)));

if ((await fs.stat(outDir).catch(() => null)) && args.force !== true) {
  throw new Error(`输出目录已存在：${outDir}（加 --force 覆盖配置与几何文件）`);
}

await fs.mkdir(path.join(outDir, 'data'), { recursive: true });
for (const entry of ['scripts', 'viewer']) {
  await fs.cp(path.join(ROOT, entry), path.join(outDir, entry), { recursive: true, force: true });
}
for (const file of ['package.json', '.gitignore']) {
  await fs.cp(path.join(ROOT, file), path.join(outDir, file), { force: true });
}
// 新站点的 package.json 用自己的 slug，但不丢 earth-printer 工具标识
{
  const pkgPath = path.join(outDir, 'package.json');
  const pkg = JSON.parse(await fs.readFile(pkgPath, 'utf8'));
  pkg.name = slug;
  pkg.description = `earth-printer 生成的站点工程：${title}`;
  await fs.writeFile(pkgPath, JSON.stringify(pkg, null, 2) + '\n');
}

const config = {
  $comment: '换电站只改这里 + data/aoi.geojson；dem.tile / imagery.sceneId 留 null 会自动推导。',
  slug,
  title,
  place,
  aoi: { path: 'data/aoi.geojson', featureId: 'aoi' },
  dem: { product: 'Copernicus DEM GLO-30 (DSM)', bufferFraction: 0.125, tile: null },
  imagery: {
    collection: 'sentinel-2-l2a',
    datetime: '2024-01-01T00:00:00Z/2026-12-31T23:59:59Z',
    maxCloudCover: 10,
    sceneId: null,
    targetMetersPerPixel: 10,
  },
  model: { mesh: 512, zScale: 1.4, modelSizeMm: 150, baseMm: 7, contour: 50, palette: 'natural' },
  attribution: {
    dem: '© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.',
    imagery: 'Contains modified Copernicus Sentinel data; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.',
  },
};
await fs.writeFile(path.join(outDir, 'site.config.json'), JSON.stringify(config, null, 2) + '\n');

const km = (deg, lat) => (deg * 111.32 * Math.cos((lat * Math.PI) / 180));
const aoi = {
  type: 'FeatureCollection',
  name: `${slug}_aoi`,
  crs: { type: 'name', properties: { name: 'urn:ogc:def:crs:OGC:1.3:CRS84' } },
  metadata: {
    generated_by: 'scripts/new-site.mjs',
    datum: 'WGS84 / EPSG:4326 (lon,lat)',
    note: '这是矩形外框。建议按实际库区/坝址改成多边形，并补充 elevation_srtm_m 参考点用于高程交叉校验。',
    approx_size_km: { ew: Number(km(e - w, (s + n) / 2).toFixed(2)), ns: Number(km(n - s, (s + n) / 2).toFixed(2)) },
  },
  features: [{
    type: 'Feature',
    properties: { id: 'aoi', name: `${title} AOI`, role: 'primary_aoi', bbox_wgs84: [w, s, e, n] },
    geometry: { type: 'Polygon', coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] },
  }],
};
await fs.writeFile(path.join(outDir, 'data', 'aoi.geojson'), JSON.stringify(aoi, null, 2) + '\n');

console.log(`已生成：${outDir}`);
console.log('下一步：');
console.log(`  cd ${path.relative(process.cwd(), outDir) || '.'}`);
console.log('  npm install');
console.log('  npm run acquire     # 自动找 DEM 瓦片 + 选最云少的 Sentinel-2 场景');
console.log('  npm run build       # out/ 四格式 + viewer + render');
console.log('建议先改 data/aoi.geojson：把矩形换成实际库区多边形，并加几个带 elevation_srtm_m 的参考点。');
