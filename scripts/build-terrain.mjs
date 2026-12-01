#!/usr/bin/env node
/**
 * 一键重建：data/ → out/ 四格式 + viewer/ 离线资源 + render/ 截图（--skip-render 可跳过截图）。
 *   node scripts/build-terrain.mjs [--mesh=512] [--zscale=1.4] [--model-size-mm=150]
 *        [--base-mm=7] [--contour=50] [--palette=natural] [--out=out] [--render] [--skip-render]
 * 只读 data/，不访问网络；重复运行输出字节级一致（ZIP 时间戳固定为 2024-01-01）。
 */
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { buildTerrainGeometry, computeColors, resampleElevation, metricFrame } from './lib/terrain.mjs';
import { buildGLB, buildSTL, buildOBJ, build3MF } from './lib/exporters.mjs';
import { loadSite } from './lib/site.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const m = /^--([^=]+)(?:=(.*))?$/.exec(a);
  return m ? [m[1], m[2] ?? true] : [a, true];
}));
const num = (v, d) => (v === undefined ? d : Number(v));
const site = await loadSite(ROOT, { config: args.config });
const defaults = site.model ?? {};
const params = {
  mesh: num(args.mesh, num(defaults.mesh, 512)),
  zScale: num(args.zscale, num(defaults.zScale, 1.4)),
  modelSizeMm: num(args['model-size-mm'], num(defaults.modelSizeMm, 150)),
  baseMm: num(args['base-mm'], num(defaults.baseMm, 7)),
  contour: num(args.contour, num(defaults.contour, 50)),
  palette: String(args.palette ?? defaults.palette ?? 'natural'),
};
const NAME = site.slug;
const TEXTURE = `textures/${NAME}-satellite.jpg`;
const meta = { slug: NAME, title: site.title };
if (!Number.isInteger(params.mesh) || params.mesh < 16 || params.mesh > 2048) throw new Error('--mesh 需为 16–2048 整数（Aira 建议 256–1024）');
if (!(params.zScale > 0.05 && params.zScale <= 10)) throw new Error('--zscale 超出合理范围');
const outDir = path.resolve(ROOT, String(args.out ?? 'out'));
const skipRender = args['skip-render'] === true;

const sha256 = (b) => crypto.createHash('sha256').update(b).digest('hex');
const fmt = (n, d = 3) => Number(n.toFixed(d));

async function main() {
  const t0 = Date.now();
  const dem = JSON.parse(await fsp.readFile(path.join(ROOT, 'data/dem/dem.json'), 'utf8'));
  const demBuf = await fsp.readFile(path.join(ROOT, 'data/dem/dem.f32'));
  const values = new Float32Array(dem.width * dem.height);
  for (let i = 0; i < values.length; i++) values[i] = demBuf.readFloatLE(i * 4);
  const imagery = JSON.parse(await fsp.readFile(path.join(ROOT, 'data/imagery/satellite.json'), 'utf8'));
  const image = await fsp.readFile(path.join(ROOT, 'data/imagery/satellite.jpg'));
  const demData = { width: dem.width, height: dem.height, values, bounds: dem.bounds, min: dem.min, max: dem.max };

  console.log('[1/5] 重采样 DEM → ' + params.mesh + '×' + params.mesh + '，zScale=' + params.zScale);
  const elevations = resampleElevation(demData, params.mesh);
  const model = buildTerrainGeometry({ dem: demData, res: params.mesh, zScale: params.zScale, modelSizeMm: params.modelSizeMm, baseMm: params.baseMm, elevations });
  const colors = computeColors(model, params.palette, params.contour);
  console.log('      顶点 ' + model.vertexCount.toLocaleString() + '，三角形 ' + model.triangleCount.toLocaleString() +
    '，实体尺寸 ' + fmt(model.sizeX, 2) + '×' + fmt(model.sizeZ, 2) + '×' + fmt(model.totalHeightMm, 2) + ' mm');

  await fsp.mkdir(outDir, { recursive: true });
  await fsp.mkdir(path.join(outDir, 'textures'), { recursive: true });
  console.log('[2/5] 导出 GLB / STL / OBJ / 3MF');
  const glb = buildGLB(model, { image, site: meta });
  const glbPalette = buildGLB(model, { colors, site: meta });
  const stl = buildSTL(model, { site: meta });
  const { obj, mtl } = buildOBJ(model, { textureFile: TEXTURE, site: meta });
  const tmf = build3MF(model, colors, { site: meta });
  await fsp.writeFile(path.join(outDir, NAME + '.glb'), glb);
  await fsp.writeFile(path.join(outDir, NAME + '-palettes.glb'), glbPalette);
  await fsp.writeFile(path.join(outDir, NAME + '.stl'), stl);
  await fsp.writeFile(path.join(outDir, NAME + '.obj'), obj);
  await fsp.writeFile(path.join(outDir, NAME + '.mtl'), mtl);
  await fsp.writeFile(path.join(outDir, NAME + '.3mf'), tmf.buffer);
  await fsp.copyFile(path.join(ROOT, 'data/imagery/satellite.jpg'), path.join(outDir, TEXTURE));

  const files = {};
  for (const f of [NAME + '.glb', NAME + '-palettes.glb', NAME + '.stl', NAME + '.obj', NAME + '.mtl', NAME + '.3mf', TEXTURE]) {
    const b = await fsp.readFile(path.join(outDir, f));
    files[f] = { bytes: b.length, sha256: sha256(b) };
  }
  console.log('[3/5] 写 manifest 与 viewer 数据');
  const manifest = {
    name: NAME,
    title: site.title,
    place: site.place,
    generatedBy: 'scripts/build-terrain.mjs（纯本地，无 Aira API）',
    params,
    grid: { nx: model.nx, ny: model.ny, vertices: model.vertexCount, topVertices: model.topCount, triangles: model.triangleCount, watertight: true },
    georeference: {
      crs: 'EPSG:4326', boundsWgs84: dem.bounds,
      boundsOrder: ['west', 'south', 'east', 'north'],
      latMid: model.frame.latMid, lonMid: model.frame.lonMid,
      metersPerDegreeLon: model.frame.mPerDegLon, metersPerDegreeLat: model.frame.mPerDegLat,
      groundWidthM: model.frame.widthM, groundDepthM: model.frame.depthM,
      demMinM: demData.min, demMaxM: demData.max, reliefM: model.relief,
      mmPerGroundMeter: model.scale,
      note: 'x_mm=(lon-lonMid)*metersPerDegreeLon*mmPerGroundMeter；z_mm=-(lat-latMid)*metersPerDegreeLat*mmPerGroundMeter；y_mm=(elev-demMinM)*zScale*mmPerGroundMeter；底板 y=-baseMm。',
    },
    modelSizeMm: { x: fmt(model.sizeX, 4), z: fmt(model.sizeZ, 4), terrainHeight: fmt(model.heightMm, 4), base: params.baseMm, totalHeight: fmt(model.totalHeightMm, 4) },
    units: { glb: 'meter（1 unit = 打印件 1 m，长边 0.15 m）', stl: 'millimeter', obj: 'millimeter', '3mf': 'millimeter' },
    textures: { satellite: TEXTURE, width: imagery.width, height: imagery.height, uvConvention: 'GLB: 原点左上（v=1-y）；OBJ/viewer: 原点左下' },
    palettes: ['satellite', 'natural', 'elevation', 'mono'],
    elevationBands: { count: 8, minM: demData.min, maxM: demData.max, intervalM: model.relief / 8 },
    contours: { intervalM: params.contour, note: '导出文件中烘焙进顶点色；viewer 可开关并切换 25/50/100 m' },
    source: {
      dem: { product: dem.source?.product ?? 'Copernicus DEM GLO-30', file: dem.source?.localFile, sha256: dem.source?.sha256, nominalResolutionMeters: dem.nominalResolutionMeters, window: dem.source?.sourceWindow },
      imagery: { scene: imagery.scene, metersPerPixel: imagery.metersPerPixel, sha256: imagery.sha256 },
    },
    attribution: {
      dem: site.attribution.dem ?? '© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.',
      imagery: site.attribution.imagery ?? 'Contains modified Copernicus Sentinel data; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.',
    },
    files,
    determinism: '固定 ZIP DOS 时间戳 2024-01-01 00:00:00；所有缓冲按固定顺序写入，重复构建 sha256 一致。',
    precision: '水平/高程受 Copernicus GLO-30（1 arc-second ≈30 m，水平精度 <4 m RMSE，垂直 <4 m RMSE）限制；纹理 Sentinel-2 TCI 10 m/px；不等于实测地形，不可用于工程设计。',
  };
  await fsp.writeFile(path.join(outDir, 'terrain-manifest.json'), JSON.stringify(manifest, null, 2) + '\n');

  const vdata = path.join(ROOT, 'viewer/data');
  await fsp.mkdir(vdata, { recursive: true });
  await fsp.copyFile(path.join(ROOT, 'data/dem/dem.f32'), path.join(vdata, 'dem.f32'));
  await fsp.writeFile(path.join(vdata, 'dem.json'), JSON.stringify(dem) + '\n');
  await fsp.copyFile(path.join(ROOT, 'data/imagery/satellite.jpg'), path.join(vdata, 'satellite.jpg'));
  await fsp.writeFile(path.join(vdata, 'manifest.json'), JSON.stringify(manifest) + '\n');

  console.log('[4/5] esbuild 打包离线 viewer（three 本地打包，无 CDN）');
  const esbuild = await import('esbuild');
  await esbuild.build({
    entryPoints: [path.join(ROOT, 'viewer/src/main.js')],
    bundle: true, minify: true, format: 'iife', target: 'es2020',
    outfile: path.join(ROOT, 'viewer/bundle.js'),
    legalComments: 'eof', logLevel: 'warning',
  });

  console.log('[5/5] 完成，用时 ' + ((Date.now() - t0) / 1000).toFixed(1) + ' s');
  for (const [f, meta] of Object.entries(files)) console.log('  out/' + f + '  ' + (meta.bytes / 1048576).toFixed(2) + ' MiB  ' + meta.sha256.slice(0, 16));
  if (!skipRender) {
    const { renderAll } = await import('./render.mjs');
    await renderAll();
  } else {
    console.log('  （已按 --skip-render 跳过截图；单独截图：node scripts/render.mjs）');
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
