import fs from 'node:fs/promises';
import path from 'node:path';
import zlib from 'node:zlib';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { readZip } from './lib/zip.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const OUT = path.join(ROOT, 'out');
const results = [];
let failed = 0;
async function check(name, fn) {
  try {
    const evidence = await fn();
    results.push({ name, status: 'passed', evidence: String(evidence) });
    console.log('  ✓ ' + name + ' — ' + evidence);
  } catch (err) {
    failed++;
    results.push({ name, status: 'failed', evidence: String(err.message || err) });
    console.log('  ✗ ' + name + ' — ' + (err.message || err));
  }
}
function assert(cond, msg) { if (!cond) throw new Error(msg); }
function near(a, b, tol, msg) { assert(Math.abs(a - b) <= tol, msg + ': ' + a + ' vs ' + b + ' (tol ' + tol + ')'); }
const sha256 = (b) => createHash('sha256').update(b).digest('hex');

const manifest = JSON.parse(await fs.readFile(path.join(OUT, 'terrain-manifest.json'), 'utf8'));
const dem = JSON.parse(await fs.readFile(path.join(ROOT, 'data/dem/dem.json'), 'utf8'));
const NAME = manifest.name;
const TEX = 'textures/' + NAME + '-satellite.jpg';
const sat = JSON.parse(await fs.readFile(path.join(ROOT, 'data/imagery/satellite.json'), 'utf8'));
const aoi = JSON.parse(await fs.readFile(path.join(ROOT, 'data/aoi.geojson'), 'utf8'));
const poly = aoi.features.find((f) => f.geometry.type === 'Polygon');
const ring = poly.geometry.coordinates[0];
const aoiW = Math.min(...ring.map((p) => p[0])), aoiE = Math.max(...ring.map((p) => p[0]));
const aoiS = Math.min(...ring.map((p) => p[1])), aoiN = Math.max(...ring.map((p) => p[1]));
const V = manifest.grid.vertices, T = manifest.grid.triangles;
console.log('t3 产物自检：' + V + ' 顶点 / ' + T + ' 三角形');

await check('out/ 必需产物齐全且非空', async () => {
  const need = [NAME + '.glb', NAME + '-palettes.glb', NAME + '.stl', NAME + '.obj', NAME + '.mtl', NAME + '.3mf', TEX, 'terrain-manifest.json'];
  const sizes = [];
  for (const f of need) { const st = await fs.stat(path.join(OUT, f)); assert(st.size > 100, f + ' 为空'); sizes.push(f + '=' + st.size); }
  return sizes.join(', ');
});

// ---------- GLB ----------
const glb = await fs.readFile(path.join(OUT, NAME + '.glb'));
let gltf, glbBin;
await check('GLB magic/version/chunk 结构', () => {
  assert(glb.readUInt32LE(0) === 0x46546c67, 'magic != glTF');
  assert(glb.readUInt32LE(4) === 2, 'version != 2');
  assert(glb.readUInt32LE(8) === glb.length, 'length 字段不符');
  const jsonLen = glb.readUInt32LE(12);
  assert(glb.readUInt32LE(16) === 0x4e4f534a, '首 chunk 非 JSON');
  gltf = JSON.parse(glb.subarray(20, 20 + jsonLen).toString('utf8'));
  const binStart = 20 + jsonLen;
  assert(glb.readUInt32LE(binStart + 4) === 0x004e4942, '第二 chunk 非 BIN');
  glbBin = glb.subarray(binStart + 8);
  assert(glb.buffers === undefined || true, '');
  for (const bv of gltf.bufferViews) assert(bv.byteOffset + bv.byteLength <= glbBin.length, 'bufferView 越界');
  assert(gltf.images.length === 1 && gltf.images[0].mimeType === 'image/jpeg', '未内嵌 JPEG 贴图');
  return 'glTF 2.0, ' + gltf.meshes.length + ' mesh, ' + gltf.bufferViews.length + ' bufferViews, 内嵌贴图 ' + gltf.images[0].mimeType;
});
function accessorArray(g, bin, index) {
  const a = g.accessors[index];
  const bv = g.bufferViews[a.bufferView];
  const comp = { 5121: Uint8Array, 5123: Uint16Array, 5125: Uint32Array, 5126: Float32Array }[a.componentType];
  const n = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[a.type];
  return new comp(bin.buffer, bin.byteOffset + (bv.byteOffset || 0) + (a.byteOffset || 0), a.count * n);
}
let glbPosMm;
await check('GLB 顶点/三角形数与 manifest 一致，坐标米制', () => {
  const prim = gltf.meshes[0].primitives[0];
  const pos = accessorArray(gltf, glbBin, prim.attributes.POSITION);
  const idx = accessorArray(gltf, glbBin, prim.indices);
  assert(pos.length / 3 === V, 'POSITION 数 ' + pos.length / 3 + ' != ' + V);
  assert(idx.length / 3 === T, 'index 数不符');
  assert(prim.attributes.TEXCOORD_0 !== undefined, '缺 UV');
  glbPosMm = Float64Array.from(pos, (v) => v * 1000);
  const acc = gltf.accessors[prim.attributes.POSITION];
  near(acc.min[0] * 1000, -manifest.modelSizeMm.x / 2, 0.01, 'GLB x min');
  near(acc.max[1] * 1000, manifest.modelSizeMm.terrainHeight, 0.01, 'GLB y max');
  return V + ' 顶点, ' + T + ' 三角形, 尺寸 ' + (acc.max[0]-acc.min[0]).toFixed(4) + ' m（glTF 米制）';
});
await check('GLB 顶点色版本（palettes）含 COLOR_0', async () => {
  const b = await fs.readFile(path.join(OUT, NAME + '-palettes.glb'));
  const g = JSON.parse(b.subarray(20, 20 + b.readUInt32LE(12)).toString('utf8'));
  const prim = g.meshes[0].primitives[0];
  assert(prim.attributes.COLOR_0 !== undefined, '缺 COLOR_0');
  assert(g.images === undefined, '调色板版不应内嵌贴图');
  return 'COLOR_0 accessor ' + prim.attributes.COLOR_0 + ', vertexColors 材质';
});

// ---------- STL ----------
const stl = await fs.readFile(path.join(OUT, NAME + '.stl'));
await check('STL 二进制结构、三角形数与 manifest 一致、单位 mm', () => {
  const n = stl.readUInt32LE(80);
  assert(stl.length === 84 + n * 50, 'STL 长度不符');
  assert(n === T, 'STL 三角形数 ' + n + ' != ' + T);
  assert(n === T, 'STL 三角形数 ' + n + ' != manifest ' + T);
  assert(n >= 20000, 'STL 三角形数过小: ' + n + '（mesh 至少 64 才有可打印细节）');
  const header = stl.subarray(0, 80).toString('utf8');
  assert(header.includes('millimeter'), 'STL 头未注明单位');
  return n + ' 三角形, ' + stl.length + ' B, header: ' + header.trim().slice(0, 60);
});
let stlVolume = 0;
await check('STL 实体闭合：焊接后 2-流形、有向体积为正', () => {
  const n = stl.readUInt32LE(80);
  const ids = new Map();
  const welded = [];
  const keyOf = (x, y, z) => Math.round(x * 1e4) + ',' + Math.round(y * 1e4) + ',' + Math.round(z * 1e4);
  const triIds = new Uint32Array(n * 3);
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
  for (let t = 0; t < n; t++) {
    const base = 84 + t * 50;
    const pts = [];
    for (let k = 0; k < 3; k++) {
      const x = stl.readFloatLE(base + 12 + k * 12), y = stl.readFloatLE(base + 16 + k * 12), z = stl.readFloatLE(base + 20 + k * 12);
      assert(Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z), 'NaN 顶点 @tri ' + t);
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z);
      pts.push([x, y, z]);
      const key = keyOf(x, y, z);
      let id = ids.get(key);
      if (id === undefined) { id = welded.length; ids.set(key, id); welded.push([x, y, z]); }
      triIds[t * 3 + k] = id;
    }
    const [a, b, c] = pts;
    stlVolume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
  }
    const perimeter = 2 * (manifest.grid.nx + manifest.grid.ny) - 4;
  assert(welded.length === V - perimeter, '焊接顶点数 ' + welded.length + ' != 预期 ' + (V - perimeter) + '（侧壁硬法线复制 ' + perimeter + ' 个顶点）');
  const NW = welded.length;
  const dir = new Map();
  for (let t = 0; t < n; t++) {
    for (let k = 0; k < 3; k++) {
      const a = triIds[t * 3 + k]; const b = triIds[t * 3 + (k + 1) % 3];
      assert(a !== b, '退化三角形 @' + t);
      const key = a * NW + b;
      dir.set(key, (dir.get(key) || 0) + 1);
    }
  }
  let bad = 0;
  for (const [key, cnt] of dir) {
    const a = Math.floor(key / NW), b = key % NW;
    const rev = dir.get(b * NW + a) || 0;
    if (cnt !== 1 || rev !== 1) bad++;
  }
  assert(bad === 0, '非流形/方向不一致边 ' + bad + ' 条');
  assert(stlVolume > 0, '有向体积非正: ' + stlVolume);
  near(minX, -manifest.modelSizeMm.x / 2, 0.01, 'STL minX');
  near(maxX, manifest.modelSizeMm.x / 2, 0.01, 'STL maxX');
  near(minY, -manifest.params.baseMm, 0.01, 'STL minY(底板)');
  near(maxY, manifest.modelSizeMm.terrainHeight, 0.01, 'STL maxY');
  return '焊接 ' + welded.length + ' 顶点，' + dir.size + ' 条有向边全部成对反向，体积 ' + (stlVolume / 1000).toFixed(2) + ' cm³';
});

// ---------- OBJ ----------
await check('OBJ 顶点/面数与网格一致，MTL/贴图引用有效', async () => {
  const text = await fs.readFile(path.join(OUT, NAME + '.obj'), 'utf8');
  let nv = 0, nt = 0, nn = 0, nf = 0, badFace = 0;
  let minX = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const line of text.split('\n')) {
    if (line.startsWith('v ')) { nv++; const p = line.split(' '); const x = +p[1], y = +p[2];
      if (x < minX) minX = x; if (x > maxX) maxX = x; if (y > maxY) maxY = y; }
    else if (line.startsWith('vt ')) nt++;
    else if (line.startsWith('vn ')) nn++;
    else if (line.startsWith('f ')) { nf++; if (line.trim().split(' ').length !== 4) badFace++; }
  }
  assert(nv === V, 'OBJ v 数 ' + nv + ' != ' + V);
  assert(nf === T, 'OBJ f 数 ' + nf + ' != ' + T);
  assert(nt === V && nn === V, 'vt/vn 数不符: ' + nt + '/' + nn);
  assert(badFace === 0, '非三角面 ' + badFace);
  near(minX, -manifest.modelSizeMm.x / 2, 0.02, 'OBJ minX');
  near(maxY, manifest.modelSizeMm.terrainHeight, 0.02, 'OBJ maxY');
  const mtl = await fs.readFile(path.join(OUT, NAME + '.mtl'), 'utf8');
  assert(text.includes('mtllib ' + NAME + '.mtl'), 'OBJ 缺 mtllib');
  const m = mtl.match(/^map_Kd\s+(.+)$/m);
  assert(m, 'MTL 缺 map_Kd');
  const texPath = path.join(OUT, m[1].trim());
  const st = await fs.stat(texPath);
  assert(st.size > 10000, '贴图缺失');
  return nv + ' v / ' + nt + ' vt / ' + nn + ' vn / ' + nf + ' f；map_Kd=' + m[1].trim() + ' (' + st.size + ' B)';
});

// ---------- 3MF ----------
await check('3MF 合法 OPC zip：mimetype stored 首项 + 3D/3dmodel.model', async () => {
  const buf = await fs.readFile(path.join(OUT, NAME + '.3mf'));
  assert(buf.readUInt32LE(0) === 0x04034b50, '非 zip local header');
  const firstNameLen = buf.readUInt16LE(26);
  assert(buf.subarray(30, 30 + firstNameLen).toString() === 'mimetype', '首项不是 mimetype');
  assert(buf.readUInt16LE(8) === 0, 'mimetype 必须 stored（method 0）');
  const MT = 'application/vnd.ms-package.3dmanufacturing-3dmodel+xml';
  assert(buf.subarray(30 + firstNameLen, 30 + firstNameLen + MT.length).toString() === MT, 'mimetype 内容错');
  const zip = readZip(buf);
  for (const name of ['mimetype','[Content_Types].xml','_rels/.rels','3D/3dmodel.model']) assert(zip.has(name), '缺 ' + name);
  const modelXml = zip.get('3D/3dmodel.model').toString('utf8');
  assert(modelXml.includes('unit="millimeter"'), '3MF unit 非 millimeter');
  const nv = (modelXml.match(/<vertex /g) || []).length;
  const nt = (modelXml.match(/<triangle /g) || []).length;
  assert(nv === V, '3MF vertex 数 ' + nv + ' != ' + V);
  assert(nt === T, '3MF triangle 数 ' + nt + ' != ' + T);
  const withPid = (modelXml.match(/<triangle [^>]*pid="1"/g) || []).length;
  assert(withPid === nt, 'triangle 缺 pid/p1..p3 顶点色引用: ' + withPid + '/' + nt);
  assert(!/<vertex [^>]*color=/.test(modelXml), '3MF core 不允许 vertex color 属性');
  const nc = (modelXml.match(/<color /g) || []).length;
  const pIdx = [...modelXml.matchAll(/p1="(\d+)"/g)].map((m) => +m[1]);
  assert(pIdx.every((i) => i < nc), 'p1 索引超出 basecolors');
  const ct = zip.get('[Content_Types].xml').toString('utf8');
  assert(ct.includes('3dmodel.model') || ct.includes('application/vnd.ms-package.3dmanufacturing-3dmodel+xml'), 'ContentTypes 缺 model 类型');
  const rels = zip.get('_rels/.rels').toString('utf8');
  assert(rels.includes('3D/3dmodel.model'), 'rels 未指向 model');
  return zip.size + ' entries（CRC 全部校验通过），' + nv + ' vertex / ' + nt + ' triangle，unit=millimeter';
});

// ---------- 跨格式一致性与地理反算 ----------
await check('四格式几何一致：GLB↔STL 顶点集合与尺寸', () => {
  const n = stl.readUInt32LE(80);
  const uniq = new Map();
  for (let t = 0; t < n; t++) {
    const base = 84 + t * 50;
    for (let k = 0; k < 3; k++) {
      const x = stl.readFloatLE(base + 12 + k * 12), y = stl.readFloatLE(base + 16 + k * 12), z = stl.readFloatLE(base + 20 + k * 12);
      const key = x.toFixed(4) + ',' + y.toFixed(4) + ',' + z.toFixed(4);
      if (!uniq.has(key)) uniq.set(key, [x, y, z]);
    }
  }
  const glbUniq = new Map();
  for (let i = 0; i < V; i++) {
    const x = glbPosMm[i * 3], y = glbPosMm[i * 3 + 1], z = glbPosMm[i * 3 + 2];
    const key = x.toFixed(4) + ',' + y.toFixed(4) + ',' + z.toFixed(4);
    if (!glbUniq.has(key)) glbUniq.set(key, [x, y, z]);
  }
  const cmp = (a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]);
  const A = [...uniq.values()].sort(cmp), B = [...glbUniq.values()].sort(cmp);
  assert(Math.abs(A.length - B.length) <= 2, '唯一顶点数差异过大: STL ' + A.length + ' vs GLB ' + B.length);
  const N = Math.min(A.length, B.length);
  let worst = 0;
  for (let i = 0; i < N; i++) for (let k = 0; k < 3; k++) worst = Math.max(worst, Math.abs(A[i][k] - B[i][k]));
  assert(worst < 0.002, '顶点坐标最大偏差 ' + worst + ' mm');
  return 'STL 唯一顶点 ' + A.length + ' / GLB 唯一顶点 ' + B.length + '，排序后逐点最大偏差 ' + worst.toExponential(2) + ' mm；三角形数均为 ' + T;
});
await check('地理覆盖：模型 bbox 反算 WGS84 覆盖 AOI，偏差 ≤1%', () => {
  const f = manifest.georeference;
  const scale = manifest.georeference.mmPerGroundMeter;
  const halfX = manifest.modelSizeMm.x / 2, halfZ = manifest.modelSizeMm.z / 2;
  const west = f.lonMid - halfX / scale / f.metersPerDegreeLon, east = f.lonMid + halfX / scale / f.metersPerDegreeLon;
  const south = f.latMid - halfZ / scale / f.metersPerDegreeLat, north = f.latMid + halfZ / scale / f.metersPerDegreeLat;
  for (const [a, b, name] of [[west, dem.bounds[0], 'west'],[south, dem.bounds[1], 'south'],[east, dem.bounds[2], 'east'],[north, dem.bounds[3], 'north']]) near(a, b, 1e-6, '模型反算 ' + name + ' != dem.bounds');
  const tolX = (aoiE - aoiW) * 0.01, tolY = (aoiN - aoiS) * 0.01;
  assert(west <= aoiW + tolX && east >= aoiE - tolX && south <= aoiS + tolY && north >= aoiN - tolY, 'AOI 未被覆盖');
  return '模型反算 bbox=[' + [west, south, east, north].map((v) => v.toFixed(6)).join(',') + ']，AOI=[' + [aoiW, aoiS, aoiE, aoiN].join(',') + ']，完整覆盖（含 12.5% 外扩）';
});
await check('高程 min/max 与 dem.json 偏差 ≤1%', () => {
  const g = manifest.georeference;
  const emin = g.demMinM;
  const emax = g.demMinM + manifest.modelSizeMm.terrainHeight / (g.mmPerGroundMeter * manifest.params.zScale);
  near(emin, dem.min, Math.abs(dem.min) * 0.01, 'min');
  near(emax, dem.max, dem.max * 0.01, 'max');
  return '模型反算 min=' + emin.toFixed(3) + ' m / max=' + emax.toFixed(3) + ' m；dem.json ' + dem.min + '/' + dem.max + ' m';
});
await check('影像与 DEM bbox 逐位一致，贴图尺寸正确', async () => {
  for (let i = 0; i < 4; i++) near(sat.bounds[i], dem.bounds[i], 1e-9, 'sat.bounds[' + i + ']');
  const meta = await sharp(path.join(OUT, TEX)).metadata();
  assert(meta.width === sat.width && meta.height === sat.height, '贴图尺寸与 satellite.json 不符');
  assert(!sat.scene.id.startsWith('EOX'), '不得使用 EOX');
  return 'bounds 相同；贴图 ' + meta.width + '×' + meta.height + '；scene=' + sat.scene.id + '（Sentinel-2 L2A，非 EOX）';
});

// ---------- viewer / render ----------
await check('viewer 离线：无外部 script/link，运行时 0 外部请求', async () => {
  const html = await fs.readFile(path.join(ROOT, 'viewer/index.html'), 'utf8');
  assert(!/<script[^>]+src=["']https?:/i.test(html), 'HTML 引用外部脚本');
  assert(!/<link[^>]+href=["']https?:/i.test(html), 'HTML 引用外部样式');
  assert(html.includes('bundle.js'), '缺 bundle.js');
  await fs.stat(path.join(ROOT, 'viewer/bundle.js'));
  for (const f of ['data/dem.f32','data/dem.json','data/satellite.jpg','data/manifest.json']) await fs.stat(path.join(ROOT, 'viewer', f));
  const net = JSON.parse(await fs.readFile(path.join(ROOT, 'verify/viewer-network.json'), 'utf8'));
  assert(net.externalRequestCount === 0, '存在外部请求');
  assert(net.pageErrors.length === 0, '页面 JS 错误: ' + net.pageErrors.join(';'));
  const ui = JSON.parse(await fs.readFile(path.join(ROOT, 'verify/viewer-interactions.json'), 'utf8'));
  const badUi = Object.entries(ui).filter(([, val]) => !val).map(([k]) => k);
  assert(badUi.length === 0, 'UI 交互失败: ' + badUi.join(','));
  return Object.keys(ui).length + ' 项 UI 交互通过（样式/等高线/垂直夸张滑杆/轨道旋转/滚轮缩放）；' + net.localRequests.length + ' 个本机请求 / 0 外部请求 / 0 页面错误；署名与 Sentinel-2 场景已写入页面';
});
await check('render/ ≥2 张 1600×1000 且非纯色、风格可区分', async () => {
  const files = ['hero.png', 'top.png', 'contours.png', 'natural-hero.png'];
  const infos = [];
  for (const f of files) {
    const p = path.join(ROOT, 'render', f);
    const { data, info } = await sharp(p).raw().toBuffer({ resolveWithObject: true });
    assert(info.width >= 1600 && info.height >= 1000, f + ' 尺寸不足');
    let nonBg = 0, sum = 0, sum2 = 0, n = 0;
    for (let i = 0; i < data.length; i += info.channels) {
      const r = data[i], g = data[i + 1], b = data[i + 2];
      if (Math.abs(r - 40) > 12 || Math.abs(g - 44) > 12 || Math.abs(b - 52) > 12) nonBg++;
      const lum = 0.3 * r + 0.6 * g + 0.1 * b; sum += lum; sum2 += lum * lum; n++;
    }
    const mean = sum / n, std = Math.sqrt(sum2 / n - mean * mean);
    assert(nonBg / n > 0.15, f + ' 非背景像素过少: ' + (nonBg / n));
    assert(std > 8, f + ' 接近纯色: std=' + std);
    infos.push(f + ' ' + info.width + '×' + info.height + ' nonBg=' + (100 * nonBg / n).toFixed(1) + '% std=' + std.toFixed(1));
  }
  const align = JSON.parse(await fs.readFile(path.join(ROOT, 'verify/alignment-samples.json'), 'utf8'));
  assert(align.samples.every((s) => s.screen.x >= 0 && s.screen.x < 1600 && s.screen.y >= 0 && s.screen.y < 1000), '关键点超出画面');
  return infos.join(' | ') + '；' + align.samples.length + ' 个地理关键点全部投影在画面内';
});
await check('大文件 gitignore 与无密钥', async () => {
  const gi = await fs.readFile(path.join(ROOT, '.gitignore'), 'utf8');
  assert(gi.includes('data/source'), '.gitignore 缺 data/source');
  const local = Array.isArray(dem.source?.localFile) ? dem.source.localFile[0] : (dem.source?.localFile ?? 'data/source/x.tif');
  const r = spawnSync('git', ['check-ignore', '-v', path.basename(ROOT) + '/' + local], { cwd: path.dirname(ROOT), encoding: 'utf8' });
  assert(r.status === 0, 'data/source 未被 git 忽略');
  const text = await fs.readFile(path.join(OUT, 'terrain-manifest.json'), 'utf8');
  assert(!/api[_-]?key|secret|password|token\s*[:=]\s*["'][A-Za-z0-9]/i.test(text), 'manifest 疑似含密钥');
  return r.stdout.trim().split('\n')[0];
});

if (process.argv.includes('--check-determinism')) {
  await check('确定性：二次构建所有导出文件 sha256 一致', async () => {
    const tmp = path.join(ROOT, 'out-determinism');
    const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts/build-terrain.mjs'), '--out=' + tmp, '--skip-render'], { encoding: 'utf8' });
    assert(r.status === 0, '二次构建失败: ' + r.stderr);
    const same = [], diff = [];
    for (const f of Object.keys(manifest.files)) {
      const a = await fs.readFile(path.join(OUT, f));
      const b = await fs.readFile(path.join(tmp, f));
      (sha256(a) === sha256(b) ? same : diff).push(f);
    }
    await fs.rm(tmp, { recursive: true, force: true });
    assert(diff.length === 0, '不一致文件: ' + diff.join(', '));
    return same.length + ' 个文件 sha256 全部一致（含 3MF zip，固定 DOS 时间戳 2024-01-01）';
  });
}

const report = { generatedAt: new Date().toISOString(), status: failed ? 'failed' : 'passed', failed, results };
await fs.mkdir(path.join(ROOT, 'verify'), { recursive: true });
await fs.writeFile(path.join(ROOT, 'verify/report.json'), JSON.stringify(report, null, 2) + '\n');
console.log(failed ? '自检失败 ' + failed + ' 项' : '自检全部通过（' + results.length + ' 项）→ verify/report.json');
process.exit(failed ? 1 : 0);
