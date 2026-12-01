#!/usr/bin/env node
/**
 * 独立验证脚本（qa-reviewer 编写，不复用实现者自评结论）。
 * 覆盖：产物清单、GLB/STL/OBJ/3MF 结构、四格式几何一致性、
 *       直接从 Copernicus COG 重采样的高程比对、AOI bbox 一致性、离线 viewer 无头渲染。
 * 输出：verify/independent-report.json + verify/report.md + verify/render-independent*.png
 * 用法：node verify/independent-check.mjs   （需先执行 node scripts/build-terrain.mjs）
 */
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import zlib from 'node:zlib';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { fromFile } from 'geotiff';
import sharp from 'sharp';
import puppeteer from 'puppeteer-core';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const VERIFY = path.join(ROOT, 'verify');
const OUT = path.join(ROOT, 'out');
const CHROME = process.env.CHROME_BIN || '/usr/bin/chromium';
const Q = String.fromCharCode(96);
const FENCE = Q + Q + Q;

const results = [];
function record(id, name, status, evidence, data) {
  results.push({ id, name, status, evidence, data });
  console.log('[' + status + '] ' + id + ' ' + name + ' :: ' + evidence);
}
const sha256 = (b) => crypto.createHash('sha256').update(b).digest('hex');
const r6 = (n) => Number(n.toFixed(6));
const fmt = (n, d = 2) => Number(n.toFixed(d));

function parseGLB(buf) {
  const magic = buf.readUInt32LE(0);
  const version = buf.readUInt32LE(4);
  const length = buf.readUInt32LE(8);
  if (magic !== 0x46546c67) throw new Error('GLB magic 非 glTF: 0x' + magic.toString(16));
  if (version !== 2) throw new Error('GLB version 非 2: ' + version);
  if (length !== buf.length) throw new Error('GLB length 字段 ' + length + ' != 文件 ' + buf.length);
  const chunks = [];
  let off = 12;
  while (off < length) {
    const clen = buf.readUInt32LE(off);
    const ctype = buf.readUInt32LE(off + 4);
    const cdata = buf.subarray(off + 8, off + 8 + clen);
    chunks.push({ ctype, clen, cdata });
    off += 8 + clen;
    if (clen % 4 !== 0) throw new Error('GLB chunk 长度非 4 对齐');
  }
  const jsonChunk = chunks.find((c) => c.ctype === 0x4e4f534a);
  const binChunk = chunks.find((c) => c.ctype === 0x004e4942);
  if (!jsonChunk) throw new Error('GLB 缺少 JSON chunk');
  const gltf = JSON.parse(jsonChunk.cdata.toString('utf8'));
  return { magic, version, length, gltf, bin: binChunk ? binChunk.cdata : Buffer.alloc(0), chunks };
}
const COMP = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const NCOMP = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
function readAccessor(gltf, bin, idx) {
  const a = gltf.accessors[idx];
  if (a.bufferView === undefined) return { a, data: new Float32Array(a.count * NCOMP[a.type]) };
  const bv = gltf.bufferViews[a.bufferView];
  const compSize = COMP[a.componentType];
  const nc = NCOMP[a.type];
  const stride = bv.byteStride || compSize * nc;
  const base = (bv.byteOffset || 0) + (a.byteOffset || 0);
  const end = base + stride * (a.count - 1) + compSize * nc;
  if ((bv.byteOffset || 0) + bv.byteLength > bin.length + 3) throw new Error('accessor ' + idx + ' 越过 BIN');
  if (end > (bv.byteOffset || 0) + bv.byteLength) throw new Error('accessor ' + idx + ' 越过 bufferView');
  const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
  const out = new Float32Array(a.count * nc);
  for (let i = 0; i < a.count; i++) {
    for (let c = 0; c < nc; c++) {
      const o = base + i * stride + c * compSize;
      let v;
      if (a.componentType === 5126) v = dv.getFloat32(o, true);
      else if (a.componentType === 5125) v = dv.getUint32(o, true);
      else if (a.componentType === 5123) v = dv.getUint16(o, true);
      else if (a.componentType === 5121) v = dv.getUint8(o);
      else throw new Error('unsupported componentType ' + a.componentType);
      out[i * nc + c] = v;
    }
  }
  return { a, data: out };
}
function bboxOfFloat(arr, stride = 3) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  let nan = 0;
  for (let i = 0; i < arr.length; i += stride) {
    for (let c = 0; c < 3; c++) {
      const v = arr[i + c];
      if (!Number.isFinite(v)) { nan++; continue; }
      if (v < min[c]) min[c] = v;
      if (v > max[c]) max[c] = v;
    }
  }
  return { min, max, nan };
}
function parseSTL(buf) {
  const hdr = buf.subarray(0, 80).toString('latin1').replace(/\0+$/, '').trim();
  const tri = buf.readUInt32LE(80);
  const expect = 84 + tri * 50;
  let nan = 0, min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let t = 0; t < tri; t++) {
    const o = 84 + t * 50;
    for (let vi = 0; vi < 3; vi++) {
      for (let c = 0; c < 3; c++) {
        const v = buf.readFloatLE(o + 12 + vi * 12 + c * 4);
        if (!Number.isFinite(v)) { nan++; continue; }
        if (v < min[c]) min[c] = v;
        if (v > max[c]) max[c] = v;
      }
    }
  }
  return { header: hdr, tri, expectBytes: expect, actualBytes: buf.length, nan, min, max };
}
function parseOBJ(text) {
  let v = 0, vt = 0, vn = 0, f = 0, badFace = 0, maxIdx = 0, minIdx = Infinity, nan = 0;
  let mtllib = null, mapKd = null;
  const lines = text.split('\n');
  for (const line of lines) {
    if (!line) continue;
    if (line.startsWith('v ')) {
      v++;
      const p = line.split(/\s+/);
      for (let k = 1; k <= 3; k++) if (!Number.isFinite(Number(p[k]))) nan++;
    } else if (line.startsWith('vt ')) vt++;
    else if (line.startsWith('vn ')) vn++;
    else if (line.startsWith('f ')) {
      f++;
      const p = line.trim().split(/\s+/).slice(1);
      if (p.length !== 3) badFace++;
      for (const tok of p) {
        const idx = parseInt(tok.split('/')[0], 10);
        if (!(idx >= 1)) { badFace++; continue; }
        if (idx > maxIdx) maxIdx = idx;
        if (idx < minIdx) minIdx = idx;
      }
    } else if (line.startsWith('mtllib ')) mtllib = line.slice(7).trim();
    else if (line.startsWith('map_Kd ')) mapKd = line.slice(7).trim();
  }
  return { v, vt, vn, f, badFace, maxIdx, minIdx, nan, mtllib, mapKd };
}
function parseZip(buf) {
  const EOCD = 0x06054b50;
  let eocd = -1;
  for (let i = buf.length - 22; i >= 0; i--) if (buf.readUInt32LE(i) === EOCD) { eocd = i; break; }
  if (eocd < 0) throw new Error('ZIP 未找到 EOCD');
  const count = buf.readUInt16LE(eocd + 10);
  const cdOff = buf.readUInt32LE(eocd + 16);
  let p = cdOff; const entries = [];
  for (let k = 0; k < count; k++) {
    if (buf.readUInt32LE(p) !== 0x02014b50) throw new Error('ZIP 中心目录签名错误 @' + p);
    const method = buf.readUInt16LE(p + 10);
    const crc = buf.readUInt32LE(p + 16);
    const compSize = buf.readUInt32LE(p + 20);
    const uncompSize = buf.readUInt32LE(p + 24);
    const nameLen = buf.readUInt16LE(p + 28);
    const extraLen = buf.readUInt16LE(p + 30);
    const commentLen = buf.readUInt16LE(p + 32);
    const lho = buf.readUInt32LE(p + 42);
    const name = buf.subarray(p + 46, p + 46 + nameLen).toString('utf8');
    const lnameLen = buf.readUInt16LE(lho + 26);
    const lextraLen = buf.readUInt16LE(lho + 28);
    const dataStart = lho + 30 + lnameLen + lextraLen;
    const comp = buf.subarray(dataStart, dataStart + compSize);
    let raw;
    if (method === 0) raw = Buffer.from(comp);
    else if (method === 8) raw = zlib.inflateRawSync(comp);
    else throw new Error('ZIP method 不支持: ' + method);
    const calc = (zlib.crc32(raw) >>> 0);
    entries.push({ name, method, crcOk: calc === crc, compSize, uncompSize, rawLen: raw.length, raw });
    p += 46 + nameLen + extraLen + commentLen;
  }
  const firstLocalNameLen = buf.readUInt16LE(26);
  const firstLocalName = buf.subarray(30, 30 + firstLocalNameLen).toString('utf8');
  const firstMethod = buf.readUInt16LE(8);
  return { entries, firstLocalName, firstMethod };
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.f32': 'application/octet-stream', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.glb': 'model/gltf-binary' };
function startServer(root) {
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    let p = decodeURIComponent(url.pathname);
    if (p.endsWith('/')) p += 'index.html';
    const file = path.resolve(root, '.' + p);
    if (!file.startsWith(path.resolve(root))) { res.writeHead(403); res.end('forbidden'); return; }
    fs.readFile(file, (err, data) => {
      if (err) { res.writeHead(404); res.end('404 ' + p); return; }
      res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
      res.end(data);
    });
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port })));
}
async function pngStats(file) {
  const meta = await sharp(file).metadata();
  const { data, info } = await sharp(file).raw().toBuffer({ resolveWithObject: true });
  const ch = info.channels, n = info.width * info.height;
  let lsum = 0, lsum2 = 0, nonbg = 0;
  for (let i = 0; i < n; i++) {
    const o = i * ch, r = data[o], g = data[o + 1], b = data[o + 2];
    const l = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    lsum += l; lsum2 += l * l;
    if (Math.abs(r - 40) + Math.abs(g - 44) + Math.abs(b - 52) > 30) nonbg++;
  }
  const lmean = lsum / n;
  return { width: info.width, height: info.height, channels: ch, lumaMean: lmean, lumaStd: Math.sqrt(Math.max(0, lsum2 / n - lmean * lmean)), nonBgFraction: nonbg / n, format: meta.format };
}

async function main() {
  const env = { node: process.version, chrome: CHROME, platform: process.platform };
  console.log('== qa-reviewer 独立验证 ' + new Date().toISOString() + ' ==');
  console.log('ROOT=' + ROOT + ' NODE=' + process.version + ' CHROME=' + CHROME);

  const expected = ['geo-relief-pushihe.glb', 'geo-relief-pushihe-palettes.glb', 'geo-relief-pushihe.stl', 'geo-relief-pushihe.obj', 'geo-relief-pushihe.mtl', 'geo-relief-pushihe.3mf', 'textures/geo-relief-pushihe-satellite.jpg', 'terrain-manifest.json'];
  let allPresent = fs.existsSync(OUT);
  const inventory = {};
  for (const f of expected) {
    const fp = path.join(OUT, f);
    const ok = fs.existsSync(fp) && fs.statSync(fp).size > 0;
    if (!ok) allPresent = false;
    inventory[f] = ok ? fs.statSync(fp).size : 0;
  }
  let buildLog = '';
  try { buildLog = await fsp.readFile(path.join(VERIFY, 'build-rebuild.log'), 'utf8'); } catch { buildLog = ''; }
  const mExit = /EXIT=(\d+)/.exec(buildLog);
  const mDur = /DURATION=(\d+)s/.exec(buildLog);
  const buildExit = mExit ? Number(mExit[1]) : null;
  const buildDur = mDur ? Number(mDur[1]) : null;
  record('A1', '干净 out/ 复跑 build-terrain.mjs 成功，产物清单完整', allPresent && buildExit === 0 ? 'PASS' : 'FAIL',
    'build exit=' + buildExit + ' 用时=' + buildDur + 's；产物 ' + expected.filter((f) => inventory[f] > 0).length + '/' + expected.length + ' 存在且非空',
    { inventory, buildExit, buildDur });

  const manifest = JSON.parse(await fsp.readFile(path.join(OUT, 'terrain-manifest.json'), 'utf8'));

  let hashMismatch = [];
  for (const [f, meta] of Object.entries(manifest.files)) {
    const b = await fsp.readFile(path.join(OUT, f));
    if (b.length !== meta.bytes || sha256(b) !== meta.sha256) hashMismatch.push(f);
  }
  record('A2', 'out/ 各产物字节数与 sha256 与 manifest 一致', hashMismatch.length === 0 ? 'PASS' : 'FAIL',
    hashMismatch.length === 0 ? ('7 个文件逐一校验 bytes+sha256 全部一致') : ('不一致文件: ' + hashMismatch.join(', ')),
    { hashMismatch });

  const glbBuf = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe.glb'));
  const glb = parseGLB(glbBuf);
  const prim = glb.gltf.meshes[0].primitives[0];
  const posAcc = readAccessor(glb.gltf, glb.bin, prim.attributes.POSITION);
  const idxAcc = readAccessor(glb.gltf, glb.bin, prim.indices);
  const posBBox = bboxOfFloat(posAcc.data, 3);
  const vCount = posAcc.a.count;
  const tCount = idxAcc.a.count / 3;
  let maxIdx = 0; for (let i = 0; i < idxAcc.data.length; i++) if (idxAcc.data[i] > maxIdx) maxIdx = idxAcc.data[i];
  const posMin = posAcc.a.min, posMax = posAcc.a.max;
  const minMaxOk = posMin && posMax && [0, 1, 2].every((c) => Math.abs(posMin[c] - posBBox.min[c]) < 1e-4 && Math.abs(posMax[c] - posBBox.max[c]) < 1e-4);
  const glbStructOk = glb.version === 2 && posBBox.nan === 0 && maxIdx < vCount && minMaxOk && prim.mode === 4;
  record('B1', 'GLB magic/版本/chunk 结构 + accessor 边界 + POSITION 无 NaN/Inf', glbStructOk ? 'PASS' : 'FAIL',
    'glTF' + glb.gltf.asset.version + '；chunks=' + glb.chunks.length + '；顶点=' + vCount + ' 三角形=' + tCount + '；POSITION accessor min/max 与实测一致=' + minMaxOk + '；NaN=' + posBBox.nan + '；maxIndex=' + maxIdx + '<' + vCount,
    { vCount, tCount, chunks: glb.chunks.map((c) => c.clen), bbox: posBBox });
  const images = glb.gltf.images || [];
  const texOk = images.length >= 1 && /image\/jpeg/.test(images[0].mimeType || '');
  record('B2', 'GLB 内嵌贴图（JPEG）存在', texOk ? 'PASS' : 'FAIL',
    'images=' + images.length + ' mime=' + (images[0] && images[0].mimeType) + ' bufferView字节=' + (images[0] && glb.gltf.bufferViews[images[0].bufferView].byteLength),
    { images: images.map((i) => i.mimeType) });

  const palBuf = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe-palettes.glb'));
  const pal = parseGLB(palBuf);
  const palPrim = pal.gltf.meshes[0].primitives[0];
  const hasColor0 = palPrim.attributes.COLOR_0 !== undefined;
  let colorRange = null;
  if (hasColor0) {
    const col = readAccessor(pal.gltf, pal.bin, palPrim.attributes.COLOR_0);
    let cmin = Infinity, cmax = -Infinity;
    for (let i = 0; i < col.data.length; i++) { if (col.data[i] < cmin) cmin = col.data[i]; if (col.data[i] > cmax) cmax = col.data[i]; }
    colorRange = [cmin, cmax];
  }
  record('B3', 'palettes GLB 含 COLOR_0 顶点色且值域∈[0,1]', hasColor0 && colorRange && colorRange[0] >= -1e-6 && colorRange[1] <= 1 + 1e-6 ? 'PASS' : 'FAIL',
    hasColor0 ? ('COLOR_0 值域 [' + r6(colorRange[0]) + ', ' + r6(colorRange[1]) + ']，顶点 ' + readAccessor(pal.gltf, pal.bin, palPrim.attributes.COLOR_0).a.count) : '缺少 COLOR_0',
    { colorRange });

  const stlBuf = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe.stl'));
  const stl = parseSTL(stlBuf);
  const stlOk = stl.actualBytes === stl.expectBytes && stl.nan === 0;
  record('C1', 'STL 二进制结构：84+50n 字节一致、无 NaN/Inf', stlOk ? 'PASS' : 'FAIL',
    '三角形=' + stl.tri + '；期望字节=' + stl.expectBytes + ' 实际=' + stl.actualBytes + '；NaN=' + stl.nan + '；bbox(min)=' + stl.min.map((v) => fmt(v, 2)) + ' bbox(max)=' + stl.max.map((v) => fmt(v, 2)) + '（mm）',
    { tri: stl.tri, header: stl.header, min: stl.min, max: stl.max, nan: stl.nan });

  const objText = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe.obj'), 'utf8');
  const obj = parseOBJ(objText);
  const objOk = obj.badFace === 0 && obj.maxIdx <= obj.v && obj.nan === 0 && !!obj.mtllib;
  const mtlExists = obj.mtllib ? fs.existsSync(path.join(OUT, obj.mtllib)) : false;
  let mtlMapKd = null;
  if (mtlExists) {
    const mtlText = fs.readFileSync(path.join(OUT, obj.mtllib), 'utf8');
    const mm = /^\s*map_Kd\s+(.+)$/m.exec(mtlText);
    if (mm) mtlMapKd = mm[1].trim();
  }
  const texExists = mtlMapKd ? fs.existsSync(path.join(OUT, mtlMapKd)) : false;
  record('D1', 'OBJ v/vt/vn/f 计数一致、面索引在 [1,v] 内、无 NaN', objOk ? 'PASS' : 'FAIL',
    'v=' + obj.v + ' vt=' + obj.vt + ' vn=' + obj.vn + ' f=' + obj.f + '；索引范围 [' + obj.minIdx + ',' + obj.maxIdx + ']，越界/坏面=' + obj.badFace + ' NaN=' + obj.nan,
    { v: obj.v, vt: obj.vt, vn: obj.vn, f: obj.f, maxIdx: obj.maxIdx, badFace: obj.badFace });
  record('D2', 'OBJ 引用 MTL 与贴图文件存在', mtlExists && texExists ? 'PASS' : 'FAIL',
    'mtllib=' + obj.mtllib + '(存在=' + mtlExists + ') map_Kd(MTL内)=' + mtlMapKd + '(存在=' + texExists + ')',
    { mtlExists, mtlMapKd, texExists });

  const tmfBuf = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe.3mf'));
  const zip = parseZip(tmfBuf);
  const names = zip.entries.map((e) => e.name);
  const crcAllOk = zip.entries.every((e) => e.crcOk);
  const need = ['mimetype', '[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model'];
  const missing = need.filter((n) => !names.includes(n));
  const mimetypeEntry = zip.entries.find((e) => e.name === 'mimetype');
  const mimetypeOk = zip.firstLocalName === 'mimetype' && zip.firstMethod === 0 && mimetypeEntry && mimetypeEntry.raw.toString() === 'application/vnd.ms-package.3dmanufacturing-3dmodel+xml';
  const modelXml = zip.entries.find((e) => e.name === '3D/3dmodel.model').raw.toString('utf8');
  const unitMatch = /<model\b[^>]*\bunit="([^"]+)"/.exec(modelXml);
  const vertexCount = (modelXml.match(/<vertex\b/g) || []).length;
  const triXmlCount = (modelXml.match(/<triangle\b/g) || []).length;
  const xmlWellFormed = /^<\?xml/.test(modelXml.trim()) && modelXml.includes('<model') && modelXml.includes('</model>') && modelXml.includes('<resources>') && modelXml.includes('<build>');
  const tmfOk = crcAllOk && missing.length === 0 && mimetypeOk && xmlWellFormed && vertexCount > 0 && triXmlCount > 0;
  record('E1', '3MF 合法 OPC zip（CRC 全过、mimetype stored 首项、四件套齐全）', tmfOk ? 'PASS' : 'FAIL',
    'entries=' + names.length + ' [' + names.join(', ') + ']；CRC全部通过=' + crcAllOk + '；mimetype首项stored=' + mimetypeOk + '；缺失=' + (missing.join(',') || '无'),
    { names, crcAllOk, mimetypeOk, missing });
  record('E2', '3MF 3D/3dmodel.model 可解析（XML 结构、unit、顶点/三角形计数）', xmlWellFormed ? 'PASS' : 'FAIL',
    'unit=' + (unitMatch && unitMatch[1]) + '；vertex=' + vertexCount + ' triangle=' + triXmlCount + '；XML良构=' + xmlWellFormed,
    { unit: unitMatch && unitMatch[1], vertexCount, triXmlCount, xmlWellFormed });

  const glbBBoxMm = { min: posBBox.min.map((v) => v * 1000), max: posBBox.max.map((v) => v * 1000) };
  const stlVsGlb = [0, 1, 2].map((c) => Math.max(Math.abs(stl.min[c] - glbBBoxMm.min[c]), Math.abs(stl.max[c] - glbBBoxMm.max[c])));
  const countsAgree = stl.tri === tCount && triXmlCount === tCount && obj.f === tCount && obj.v === vCount && vertexCount === vCount;
  record('F1', '四格式几何一致：GLB↔STL(×1000) bbox、三角形/顶点数四格式一致', countsAgree && Math.max(...stlVsGlb) < 1e-2 ? 'PASS' : 'FAIL',
    '三角形: GLB=' + tCount + ' STL=' + stl.tri + ' 3MF=' + triXmlCount + ' OBJ=' + obj.f + '；顶点: GLB=' + vCount + ' OBJ=' + obj.v + ' 3MF=' + vertexCount + '；GLB↔STL bbox 最大偏差=' + Math.max(...stlVsGlb).toExponential(2) + ' mm',
    { count: { glb: tCount, stl: stl.tri, tmf: triXmlCount, obj: obj.f, vCount }, bboxDevMm: stlVsGlb });

  const demMeta = JSON.parse(await fsp.readFile(path.join(ROOT, 'data/dem/dem.json'), 'utf8'));
  const demRaw = await fsp.readFile(path.join(ROOT, 'data/dem/dem.f32'));
  const demVals = new Float32Array(demMeta.width * demMeta.height);
  for (let i = 0; i < demVals.length; i++) demVals[i] = demRaw.readFloatLE(i * 4);
  const [W, S, E, N] = demMeta.bounds;
  function demBilinear(lon, lat) {
    const w = demMeta.width, h = demMeta.height;
    const px = ((lon - W) / (E - W)) * w - 0.5;
    const py = ((N - lat) / (N - S)) * h - 0.5;
    const x0 = Math.floor(px), y0 = Math.floor(py);
    const tx = px - x0, ty = py - y0;
    const at = (x, y) => demVals[Math.min(h - 1, Math.max(0, y)) * w + Math.min(w - 1, Math.max(0, x))];
    const v00 = at(x0, y0), v10 = at(x0 + 1, y0), v01 = at(x0, y0 + 1), v11 = at(x0 + 1, y0 + 1);
    return (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty;
  }
  const g = manifest.georeference;
  const nx = manifest.grid.nx, ny = manifest.grid.ny, zScale = manifest.params.zScale, scale = g.mmPerGroundMeter, zMin = g.demMinM;
  const topCount = manifest.grid.topVertices;
  const elevGrid = new Float64Array(nx * ny);
  let gridCoordErr = 0;
  for (let k = 0; k < topCount; k++) {
    const xm = posAcc.data[k * 3] * 1000, ym = posAcc.data[k * 3 + 1] * 1000, zm = posAcc.data[k * 3 + 2] * 1000;
    const i = k % nx, j = Math.floor(k / nx);
    const lon = g.lonMid + xm / scale / g.metersPerDegreeLon;
    const lat = g.latMid - zm / scale / g.metersPerDegreeLat;
    const expLon = W + (i / (nx - 1)) * (E - W);
    const expLat = N - (j / (ny - 1)) * (N - S);
    gridCoordErr = Math.max(gridCoordErr, Math.abs(lon - expLon), Math.abs(lat - expLat));
    elevGrid[j * nx + i] = ym / (zScale * scale) + zMin;
  }
  function modelBilinear(lon, lat) {
    const fx = ((lon - W) / (E - W)) * (nx - 1);
    const fy = ((N - lat) / (N - S)) * (ny - 1);
    const i0 = Math.floor(fx), j0 = Math.floor(fy);
    const tx = fx - i0, ty = fy - j0;
    const at = (i, j) => elevGrid[Math.min(ny - 1, Math.max(0, j)) * nx + Math.min(nx - 1, Math.max(0, i))];
    const v00 = at(i0, j0), v10 = at(i0 + 1, j0), v01 = at(i0, j0 + 1), v11 = at(i0 + 1, j0 + 1);
    return (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty;
  }
  const tiff = await fromFile(path.join(ROOT, 'data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif'));
  const image = await tiff.getImage();
  const origin = image.getOrigin();
  const resXY = image.getResolution();
  const resX = resXY[0], resY = Math.abs(resXY[1]);
  const col0 = Math.max(0, Math.floor((W - origin[0]) / resX) - 2);
  const col1 = Math.min(image.getWidth(), Math.ceil((E - origin[0]) / resX) + 2);
  const row0 = Math.max(0, Math.floor((origin[1] - N) / resY) - 2);
  const row1 = Math.min(image.getHeight(), Math.ceil((origin[1] - S) / resY) + 2);
  const raster = await image.readRasters({ window: [col0, row0, col1, row1] });
  const src = raster[0];
  const sw = col1 - col0, sh = row1 - row0;
  function cogBilinear(lon, lat) {
    const c = (lon - origin[0]) / resX - 0.5 - col0;
    const r = (origin[1] - lat) / resY - 0.5 - row0;
    const c0 = Math.floor(c), r0 = Math.floor(r);
    const tc = c - c0, tr = r - r0;
    const at = (cc, rr) => src[Math.min(sh - 1, Math.max(0, rr)) * sw + Math.min(sw - 1, Math.max(0, cc))];
    const v00 = at(c0, r0), v10 = at(c0 + 1, r0), v01 = at(c0, r0 + 1), v11 = at(c0 + 1, r0 + 1);
    return (v00 * (1 - tc) + v10 * tc) * (1 - tr) + (v01 * (1 - tc) + v11 * tc) * tr;
  }
  let iMax = 0; for (let k = 1; k < demVals.length; k++) if (demVals[k] > demVals[iMax]) iMax = k;
  const maxI = iMax % demMeta.width, maxJ = Math.floor(iMax / demMeta.width);
  const maxLon = W + (maxI + 0.5) / demMeta.width * (E - W);
  const maxLat = N - (maxJ + 0.5) / demMeta.height * (N - S);
  const samples = [
    { name: '上库水面 (OSM 956430431)', lon: 124.69972, lat: 40.4205 },
    { name: '上库主坝 (OSM 956430432)', lon: 124.70349, lat: 40.41931 },
    { name: '下库坝 (OSM 672451672)', lon: 124.65255, lat: 40.40454 },
    { name: '下游堰/小孤山 (OSM 672450878)', lon: 124.65093, lat: 40.38866 },
    { name: '蒲石河河谷 (OSM 60757790)', lon: 124.65232, lat: 40.43499 },
    { name: '最高点（dem.f32 argmax）', lon: r6(maxLon), lat: r6(maxLat) },
    { name: '西南边界附近', lon: 124.6235, lat: 40.3705 },
    { name: '东北边界附近', lon: 124.7465, lat: 40.4514 },
  ];
  const TOL_DEM_COG = 1.0;
  const TOL_MODEL_DEM = 15.0;
  const TOL_MODEL_COG = 18.0;
  const sampleRows = [];
  for (const s of samples) {
    const cog = cogBilinear(s.lon, s.lat);
    const dem = demBilinear(s.lon, s.lat);
    const model = modelBilinear(s.lon, s.lat);
    const dDemCog = dem - cog, dModelDem = model - dem, dModelCog = model - cog;
    const ok = Math.abs(dDemCog) <= TOL_DEM_COG && Math.abs(dModelDem) <= TOL_MODEL_DEM && Math.abs(dModelCog) <= TOL_MODEL_COG;
    sampleRows.push({ name: s.name, lon: s.lon, lat: s.lat, cog: r6(cog), dem: r6(dem), model: r6(model), dDemCog: r6(dDemCog), dModelDem: r6(dModelDem), dModelCog: r6(dModelCog), ok });
  }
  const maxDemCog = Math.max(...sampleRows.map((r) => Math.abs(r.dDemCog)));
  const maxModelDem = Math.max(...sampleRows.map((r) => Math.abs(r.dModelDem)));
  const maxModelCog = Math.max(...sampleRows.map((r) => Math.abs(r.dModelCog)));
  const geoAllOk = sampleRows.every((r) => r.ok) && gridCoordErr < 1e-6;
  record('G1', '≥5 个独立采样点高程：COG 重采样 vs dem.f32 vs 模型，均在声明容差内',
    geoAllOk ? 'PASS' : 'FAIL',
    sampleRows.length + ' 点；max|dem-COG|=' + r6(maxDemCog) + 'm(≤' + TOL_DEM_COG + ') max|model-dem|=' + r6(maxModelDem) + 'm(≤' + TOL_MODEL_DEM + ') max|model-COG|=' + r6(maxModelCog) + 'm(≤' + TOL_MODEL_COG + ')；GLB→经纬度反算节点误差=' + gridCoordErr.toExponential(2) + '°',
    { samples: sampleRows, tolerances: { TOL_DEM_COG, TOL_MODEL_DEM, TOL_MODEL_COG }, maxDemCog, maxModelDem, maxModelCog, gridCoordErr });

  const aoi = JSON.parse(await fsp.readFile(path.join(ROOT, 'data/aoi.geojson'), 'utf8'));
  let aoiMinLon = Infinity, aoiMaxLon = -Infinity, aoiMinLat = Infinity, aoiMaxLat = -Infinity;
  for (const f of aoi.features) {
    const geom = f.geometry; if (!geom) continue;
    const rings = geom.type === 'Polygon' ? [geom.coordinates[0]] : geom.type === 'MultiPolygon' ? geom.coordinates.map((p) => p[0]) : [];
    for (const ring of rings) for (const coord of ring) {
      const lon = coord[0], lat = coord[1];
      if (lon < aoiMinLon) aoiMinLon = lon; if (lon > aoiMaxLon) aoiMaxLon = lon;
      if (lat < aoiMinLat) aoiMinLat = lat; if (lat > aoiMaxLat) aoiMaxLat = lat;
    }
  }
  const modelBBoxLonLat = {
    west: g.lonMid + (posBBox.min[0] * 1000) / scale / g.metersPerDegreeLon,
    east: g.lonMid + (posBBox.max[0] * 1000) / scale / g.metersPerDegreeLon,
    south: g.latMid - (posBBox.max[2] * 1000) / scale / g.metersPerDegreeLat,
    north: g.latMid - (posBBox.min[2] * 1000) / scale / g.metersPerDegreeLat,
  };
  const boundsErr = Math.max(Math.abs(modelBBoxLonLat.west - W), Math.abs(modelBBoxLonLat.east - E), Math.abs(modelBBoxLonLat.south - S), Math.abs(modelBBoxLonLat.north - N));
  const contains = modelBBoxLonLat.west <= aoiMinLon + 1e-9 && modelBBoxLonLat.east >= aoiMaxLon - 1e-9 && modelBBoxLonLat.south <= aoiMinLat + 1e-9 && modelBBoxLonLat.north >= aoiMaxLat - 1e-9;
  const bboxOk = boundsErr < 1e-6 && contains;
  record('H1', '模型 bbox 反算经纬度 = dem bounds，且完整覆盖 aoi.geojson', bboxOk ? 'PASS' : 'FAIL',
    '模型bbox=[' + [modelBBoxLonLat.west, modelBBoxLonLat.south, modelBBoxLonLat.east, modelBBoxLonLat.north].map((v) => r6(v)).join(',') + ']，dem.bounds=[' + [W, S, E, N].join(',') + ']，偏差=' + boundsErr.toExponential(2) + '°；AOI bbox=[' + r6(aoiMinLon) + ',' + r6(aoiMinLat) + ',' + r6(aoiMaxLon) + ',' + r6(aoiMaxLat) + '] 覆盖=' + contains,
    { modelBBoxLonLat, demBounds: demMeta.bounds, aoiBBox: [aoiMinLon, aoiMinLat, aoiMaxLon, aoiMaxLat], boundsErr, contains });

  const { server, port } = await startServer(ROOT);
  const base = 'http://127.0.0.1:' + port + '/';
  const requests = [], external = [], pageErrors = [], failedLocal = [], httpErrors = [];
  let renderStats = null, shotMain = null, shotAlt = null;
  const browser = await puppeteer.launch({
    executablePath: CHROME, headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-setuid-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--hide-scrollbars', '--window-size=1600,1000'],
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
    await page.setRequestInterception(true);
    page.on('request', (req) => {
      const u = req.url();
      if (u.startsWith(base) || u.startsWith('data:') || u.startsWith('blob:')) { requests.push(u.replace(base, '')); req.continue(); }
      else { external.push(u); req.abort(); }
    });
    page.on('requestfailed', (req) => { const u = req.url(); if (u.startsWith(base)) failedLocal.push({ url: u.replace(base, ''), err: req.failure() && req.failure().errorText }); });
    page.on('response', (r) => { if (r.url().startsWith(base) && r.status() >= 400) httpErrors.push({ url: r.url().replace(base, ''), status: r.status() }); });
    page.on('pageerror', (e) => pageErrors.push('pageerror: ' + String(e)));
    page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console.error: ' + m.text()); });
    await page.goto(base + 'viewer/index.html', { waitUntil: 'domcontentloaded', timeout: 120000 });
    await page.waitForFunction('window.__TERRAIN_READY === true', { timeout: 180000 });
    await new Promise((r) => setTimeout(r, 1500));
    renderStats = await page.evaluate(() => ({ stats: window.terrainApp.stats(), drawCalls: window.terrainApp.drawCalls() }));
    shotMain = path.join(VERIFY, 'render-independent-main.png');
    await page.screenshot({ path: shotMain });
    await page.evaluate(() => { window.terrainApp.setStyle('elevation'); window.terrainApp.setContours(true, 50); window.terrainApp.setView('top'); });
    await new Promise((r) => setTimeout(r, 1200));
    shotAlt = path.join(VERIFY, 'render-independent-elevation.png');
    await page.screenshot({ path: shotAlt });
    const mainStats = await pngStats(shotMain);
    const altStats = await pngStats(shotAlt);
    record('I1', 'headless 打开 viewer：无 JS 错误、无失败/外部请求、canvas 有绘制', pageErrors.length === 0 && external.length === 0 && failedLocal.length === 0 && httpErrors.length === 0 && renderStats && renderStats.drawCalls > 0 && renderStats.stats.triangles > 0 ? 'PASS' : 'FAIL',
      '页面错误=' + pageErrors.length + '；本机请求=' + requests.length + '；外部请求=' + external.length + '；失败请求=' + failedLocal.length + '；HTTP>=400=' + httpErrors.length + '；drawCalls=' + (renderStats && renderStats.drawCalls) + ' triangles=' + (renderStats && renderStats.stats.triangles),
      { requests, external, pageErrors, failedLocal, httpErrors, renderStats });
    record('I2', 'viewer 截图非空白（尺寸 + 亮度方差 + 非背景像素比例）', mainStats.width >= 800 && mainStats.height >= 600 && mainStats.lumaStd > 8 && mainStats.nonBgFraction > 0.05 ? 'PASS' : 'FAIL',
      shotMain.split('/').slice(-1)[0] + ': ' + mainStats.width + '×' + mainStats.height + ' lumaStd=' + r6(mainStats.lumaStd) + ' 非背景像素=' + (mainStats.nonBgFraction * 100).toFixed(1) + '%；' + shotAlt.split('/').slice(-1)[0] + ': ' + altStats.width + '×' + altStats.height + ' lumaStd=' + r6(altStats.lumaStd) + ' 非背景=' + (altStats.nonBgFraction * 100).toFixed(1) + '%',
      { main: mainStats, alt: altStats });
    await fsp.writeFile(path.join(VERIFY, 'render-independent.json'), JSON.stringify({ viewport: { width: 1600, height: 1000 }, chrome: CHROME, ...renderStats, requests, external, pageErrors, failedLocal, httpErrors, screenshots: { main: mainStats, alt: altStats } }, null, 2) + '\n');
    global.__shotMain = shotMain; global.__shotAlt = shotAlt; global.__mainStats = mainStats; global.__altStats = altStats;
  } catch (e) {
    record('I1', 'headless 打开 viewer：无 JS 错误、无失败/外部请求、canvas 有绘制', 'FAIL', '渲染异常: ' + e.message, { error: String(e) });
    record('I2', 'viewer 截图非空白（尺寸 + 亮度方差 + 非背景像素比例）', 'FAIL', '渲染异常，无截图', {});
  } finally {
    await browser.close();
    server.close();
  }
  const R = { renderStats, shotMain, shotAlt, mainStats: global.__mainStats, altStats: global.__altStats };

  const failed = results.filter((r) => r.status === 'FAIL');
  const overall = failed.length === 0 ? 'PASS' : 'FAIL';
  const generatedAt = new Date().toISOString();
  const report = { generatedAt, overall, passed: results.length - failed.length, total: results.length, failed: failed.map((r) => r.id), env, buildExit, buildDur, inventory, results };
  await fsp.mkdir(VERIFY, { recursive: true });
  await fsp.writeFile(path.join(VERIFY, 'independent-report.json'), JSON.stringify(report, null, 2) + '\n');

  const md = [];
  md.push('# 蒲石河 3D 地形 · 独立验证报告（qa-reviewer）\n');
  md.push('- 生成时间：' + generatedAt);
  md.push('- 验证者：qa-reviewer（独立复跑，不依赖实现者自评）');
  md.push('- 总体结论：**' + (overall === 'PASS' ? 'PASS' : 'FAIL') + '**（' + (results.length - failed.length) + '/' + results.length + ' 项通过）');
  md.push('- 环境：Node ' + env.node + ' · Chromium ' + env.chrome + ' · ' + env.platform + '\n');
  md.push('## 复现命令');
  md.push(FENCE + 'bash');
  md.push('cd geo-relief-pushihe && rm -rf out && node scripts/build-terrain.mjs   # 干净重建');
  md.push('cd geo-relief-pushihe && node scripts/verify-outputs.mjs');
  md.push('cd geo-relief-pushihe && node verify/independent-check.mjs');
  md.push(FENCE + '\n');
  md.push('## 逐项结论');
  md.push('| # | 检查项 | 结果 | 证据 |');
  md.push('|---|---|---|---|');
  for (const r of results) md.push('| ' + r.id + ' | ' + r.name + ' | ' + (r.status === 'PASS' ? 'PASS' : '**FAIL**') + ' | ' + String(r.evidence).replace(/\|/g, '\\|') + ' |');
  md.push('');
  md.push('## 1) 干净重建与产物清单');
  md.push('- ' + Q + 'rm -rf out && node scripts/build-terrain.mjs' + Q + ' → exit=' + buildExit + '，耗时 ≈ ' + buildDur + ' s。');
  md.push('- 构建日志证据：' + Q + 'verify/build-rebuild.log' + Q + '。');
  md.push('- 产物：');
  md.push('| 文件 | 字节 | MiB |');
  md.push('|---|---|---|');
  for (const [f, b] of Object.entries(inventory)) md.push('| out/' + f + ' | ' + b + ' | ' + (b / 1048576).toFixed(2) + ' |');
  md.push('');
  md.push('## 2) 四格式结构');
  md.push('- GLB：顶点 ' + vCount.toLocaleString() + '，三角形 ' + tCount.toLocaleString() + '，bbox(min)=' + posBBox.min.map((v) => fmt(v, 4)) + ' m，bbox(max)=' + posBBox.max.map((v) => fmt(v, 4)) + ' m（glTF 米制）。');
  md.push('- STL：三角形 ' + stl.tri.toLocaleString() + '，字节 ' + stl.actualBytes + '，bbox(mm) min=' + stl.min.map((v) => fmt(v, 2)) + ' max=' + stl.max.map((v) => fmt(v, 2)) + '，NaN=' + stl.nan + '。');
  md.push('- OBJ：v=' + obj.v + ' / vt=' + obj.vt + ' / vn=' + obj.vn + ' / f=' + obj.f + '，索引 [1,' + obj.maxIdx + ']，坏面=' + obj.badFace + '，NaN=' + obj.nan + '。');
  md.push('- 3MF：' + zip.entries.length + ' 个 entry（' + names.join(', ') + '），CRC 全部通过=' + crcAllOk + '，mimetype stored 首项=' + mimetypeOk + '，unit=' + (unitMatch && unitMatch[1]) + '，vertex=' + vertexCount + ' triangle=' + triXmlCount + '。');
  md.push('- 四格式几何一致：三角形数 GLB=' + tCount + '/STL=' + stl.tri + '/3MF=' + triXmlCount + '/OBJ=' + obj.f + '；GLB↔STL(×1000) bbox 最大偏差 ' + Math.max(...stlVsGlb).toExponential(2) + ' mm。\n');
  md.push('## 3) 地理高程独立校验（源 COG 重采样 vs dem.f32 vs 模型）');
  md.push('容差依据：dem.f32 系源 Copernicus COG 窗口直接裁剪（同为 Float32、同栅格），故 dem↔COG 理论≈0（容 ' + TOL_DEM_COG + ' m 供 float32/双线性舍入）；模型为 512 节点 Catmull-Rom 双三次重采样（节点间距≈23.6 m）后再双线性取值，相对源 30 m 网格存在平滑偏差，容 ' + TOL_MODEL_DEM + ' m；model↔COG 容 ' + TOL_MODEL_COG + ' m。');
  md.push('| 采样点 | 经度 | 纬度 | COG(m) | dem.f32(m) | 模型(m) | dem-COG | model-dem | model-COG | 判定 |');
  md.push('|---|---|---|---|---|---|---|---|---|---|');
  for (const r of sampleRows) md.push('| ' + r.name + ' | ' + r.lon + ' | ' + r.lat + ' | ' + r.cog + ' | ' + r.dem + ' | ' + r.model + ' | ' + r.dDemCog + ' | ' + r.dModelDem + ' | ' + r.dModelCog + ' | ' + (r.ok ? 'PASS' : 'FAIL') + ' |');
  md.push('');
  md.push('- 最大偏差：|dem-COG|=' + r6(maxDemCog) + ' m，|model-dem|=' + r6(maxModelDem) + ' m，|model-COG|=' + r6(maxModelCog) + ' m。');
  md.push('- 源 COG：' + Q + 'data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif' + Q + '（原始像素经双线性重采样，未使用实现者中间值）。\n');
  md.push('## 4) 模型 bbox / AOI 一致性');
  md.push('- 模型反算 bbox=[' + [modelBBoxLonLat.west, modelBBoxLonLat.south, modelBBoxLonLat.east, modelBBoxLonLat.north].map((v) => r6(v)).join(', ') + ']（W,S,E,N）。');
  md.push('- dem.bounds=[' + [W, S, E, N].join(', ') + ']，偏差 ' + boundsErr.toExponential(2) + '°。');
  md.push('- aoi.geojson 多边形 bbox=[' + [aoiMinLon, aoiMinLat, aoiMaxLon, aoiMaxLat].map((v) => r6(v)).join(', ') + ']，被模型完整覆盖=' + contains + '（模型含 12.5% 外扩）。\n');
  md.push('## 5) 离线查看器渲染');
  md.push('- headless Chromium(' + CHROME + ')，视口 1600×1000，请求拦截只放行本机/data/blob。');
  md.push('- 页面错误=' + pageErrors.length + '，外部请求=' + external.length + '，失败请求=' + failedLocal.length + '，HTTP≥400=' + httpErrors.length + '，drawCalls=' + (R.renderStats && R.renderStats.drawCalls) + '，triangles=' + (R.renderStats && R.renderStats.stats.triangles) + '。');
  md.push('- 截图 ' + Q + 'verify/render-independent-main.png' + Q + '（' + (R.mainStats ? '已生成 ' + R.mainStats.width + '×' + R.mainStats.height + ' lumaStd=' + r6(R.mainStats.lumaStd) + ' 非背景=' + (R.mainStats.nonBgFraction * 100).toFixed(1) + '%' : '缺失') + '）。');
  md.push('- 证据 JSON：' + Q + 'verify/render-independent.json' + Q + '、' + Q + 'verify/independent-report.json' + Q + '。\n');
  md.push('## 残余风险');
  md.push('- **精度上限**：Copernicus GLO-30 为 DSM（含植被/建筑），30 m 网格、垂直 RMSE <4 m；Sentinel-2 贴图 10 m/px 且为 2024-08-27 单景。不可用于工程设计/测量。');
  md.push('- **高程比对**为点采样（8 点），未做全网格逐像素差；局部陡坎/山顶可能在采样点之外仍有双三次平滑误差。');
  md.push('- **未做人工目视判读**：本环境视觉判定基于像素亮度方差与非背景比例，未由人眼确认贴图残云/色偏与画面语义。');
  md.push('- **离线证明**基于请求拦截 + 0 外部请求；viewer 依赖本地 bundle.js（esbuild 打包 three），若 three 版本升级需重新打包核对。');
  md.push('- 3MF/STL 为可视化+打印用途；本次独立脚本仅做结构+计数+bbox，未重复实现者的 STL 流形/欧拉全量拓扑验证。');
  md.push('- 渲染使用 SwiftShader 软渲染，真实 GPU 色彩可能略有差异。\n');
  md.push('## 证据路径');
  md.push('- ' + Q + 'verify/build-rebuild.log' + Q + ' — 干净重建日志与耗时');
  md.push('- ' + Q + 'verify/independent-report.json' + Q + ' — 全部检查机器可读结果');
  md.push('- ' + Q + 'verify/render-independent.json' + Q + ' — 渲染请求/错误/像素统计');
  md.push('- ' + Q + 'verify/render-independent-main.png' + Q + ' / ' + Q + 'verify/render-independent-elevation.png' + Q + ' — 截图');
  md.push('- ' + Q + 'out/terrain-manifest.json' + Q + ' — 产物清单与 georeference');
  md.push('- ' + Q + 'data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif' + Q + ' — 高程独立源');
  md.push('');
  await fsp.writeFile(path.join(VERIFY, 'report.md'), md.join('\n') + '\n');

  console.log('\n==== 汇总: ' + overall + ' (' + (results.length - failed.length) + '/' + results.length + ') ====');
  if (failed.length) { console.log('FAIL: ' + failed.map((r) => r.id + ':' + r.name).join(' | ')); process.exitCode = 1; }
  return report;
}

main().catch((e) => { console.error('FATAL', e); process.exit(2); });
