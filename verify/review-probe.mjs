// qa-reviewer t5 review probe: spot-check GLB, satellite texture, render, and live viewer.
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import puppeteer from 'puppeteer-core';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const VERIFY = path.join(ROOT, 'verify');
const OUT = path.join(ROOT, 'out');
const CHROME = process.env.CHROME_BIN || '/usr/bin/chromium';
const FENCE = String.fromCharCode(96).repeat(3);
const r6 = (n) => Number(n.toFixed(6));
const fmt = (n, d = 2) => Number(n.toFixed(d));

function parseGLB(buf) {
  const magic = buf.readUInt32LE(0), version = buf.readUInt32LE(4), length = buf.readUInt32LE(8);
  if (magic !== 0x46546c67) throw new Error('bad magic');
  let off = 12; const chunks = [];
  while (off < length) { const clen = buf.readUInt32LE(off), ctype = buf.readUInt32LE(off + 4); chunks.push({ ctype, cdata: buf.subarray(off + 8, off + 8 + clen) }); off += 8 + clen; }
  const j = chunks.find((c) => c.ctype === 0x4e4f534a), b = chunks.find((c) => c.ctype === 0x004e4942);
  return { version, length, gltf: JSON.parse(j.cdata.toString('utf8')), bin: b ? b.cdata : Buffer.alloc(0), nChunks: chunks.length };
}
const COMP = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const NCOMP = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
function readAcc(gltf, bin, idx) {
  const a = gltf.accessors[idx]; const bv = gltf.bufferViews[a.bufferView];
  const cs = COMP[a.componentType], nc = NCOMP[a.type], stride = bv.byteStride || cs * nc;
  const base = (bv.byteOffset || 0) + (a.byteOffset || 0);
  const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
  const out = new Float32Array(a.count * nc);
  for (let i = 0; i < a.count; i++) for (let c = 0; c < nc; c++) {
    const o = base + i * stride + c * cs;
    out[i * nc + c] = a.componentType === 5126 ? dv.getFloat32(o, true) : a.componentType === 5125 ? dv.getUint32(o, true) : dv.getUint16(o, true);
  }
  return out;
}
function statsLuma(data, info) {
  const ch = info.channels, n = info.width * info.height;
  let s = 0, s2 = 0, nonbg = 0;
  for (let i = 0; i < n; i++) { const o = i * ch; const l = 0.2126 * data[o] + 0.7152 * data[o + 1] + 0.0722 * data[o + 2]; s += l; s2 += l * l; if (Math.abs(data[o] - 40) + Math.abs(data[o + 1] - 44) + Math.abs(data[o + 2] - 52) > 30) nonbg++; }
  const m = s / n; return { width: info.width, height: info.height, lumaMean: m, lumaStd: Math.sqrt(Math.max(0, s2 / n - m * m)), nonBgFraction: nonbg / n };
}
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.f32': 'application/octet-stream' };
function serve(root) {
  const s = http.createServer((req, res) => { let p = decodeURIComponent(new URL(req.url, 'http://x').pathname); if (p.endsWith('/')) p += 'index.html'; const f = path.resolve(root, '.' + p); if (!f.startsWith(path.resolve(root))) { res.writeHead(403); return res.end(); } fs.readFile(f, (e, d) => { if (e) { res.writeHead(404); return res.end('404'); } res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' }); res.end(d); }); });
  return new Promise((r) => s.listen(0, '127.0.0.1', () => r({ s, port: s.address().port })));
}

async function main() {
  const out = {};
  const manifest = JSON.parse(await fsp.readFile(path.join(OUT, 'terrain-manifest.json'), 'utf8'));
  const g = manifest.georeference;
  const glbBuf = await fsp.readFile(path.join(OUT, 'geo-relief-pushihe.glb'));
  const glb = parseGLB(glbBuf);
  const prim = glb.gltf.meshes[0].primitives[0];
  const pos = readAcc(glb.gltf, glb.bin, prim.attributes.POSITION);
  const idx = readAcc(glb.gltf, glb.bin, prim.indices);
  let mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) for (let c = 0; c < 3; c++) { const v = pos[i + c]; if (v < mn[c]) mn[c] = v; if (v > mx[c]) mx[c] = v; }
  const image = (glb.gltf.images || [])[0];
  out.glb = {
    version: glb.version, nChunks: glb.nChunks, meshes: glb.gltf.meshes.length,
    vertices: pos.length / 3, triangles: idx.length / 3,
    bboxMinM: mn.map((v) => r6(v)), bboxMaxM: mx.map((v) => r6(v)),
    embeddedImage: image ? { mime: image.mimeType, bytes: glb.gltf.bufferViews[image.bufferView].byteLength } : null,
    hasUV: prim.attributes.TEXCOORD_0 !== undefined,
    materials: (glb.gltf.materials || []).length, accessors: glb.gltf.accessors.length,
  };

  // reverse-map vertex elevation and geocoords; find highest/lowest point location
  const nx = manifest.grid.nx, ny = manifest.grid.ny, zScale = manifest.params.zScale, sc = g.mmPerGroundMeter, zMin = g.demMinM, top = manifest.grid.topVertices;
  let hi = -Infinity, hiK = 0, lo = Infinity, loK = 0;
  for (let k = 0; k < top; k++) { const e = pos[k * 3 + 1] * 1000 / (zScale * sc) + zMin; if (e > hi) { hi = e; hiK = k; } if (e < lo) { lo = e; loK = k; } }
  const ll = (k) => { const i = k % nx, j = Math.floor(k / nx); return { lon: r6(g.lonMid + (pos[k * 3] * 1000) / sc / g.metersPerDegreeLon), lat: r6(g.latMid - (pos[k * 3 + 2] * 1000) / sc / g.metersPerDegreeLat) }; };
  out.elevation = { min: fmt(hi > 0 ? lo : NaN, 2), max: fmt(hi, 2), maxAt: ll(hiK), minAt: ll(loK), modelBounds: g.boundsWgs84 };

  // satellite texture realness: global stats + water vs land sampling
  const satPath = path.join(OUT, 'textures/geo-relief-pushihe-satellite.jpg');
  const satMeta = await sharp(satPath).metadata();
  const satRaw = await sharp(satPath).raw().toBuffer({ resolveWithObject: true });
  const W = g.boundsWgs84[0], S = g.boundsWgs84[1], E = g.boundsWgs84[2], N = g.boundsWgs84[3];
  const px = (lon, lat) => { const x = Math.round((lon - W) / (E - W) * (satRaw.info.width - 1)); const y = Math.round((N - lat) / (N - S) * (satRaw.info.height - 1)); return { x, y }; };
  function patch(lon, lat, rad = 6) {
    const c = px(lon, lat); const ch = satRaw.info.channels; const d = satRaw.data; let sr = 0, sg = 0, sb = 0, n = 0, ls = 0, ls2 = 0;
    for (let dy = -rad; dy <= rad; dy++) for (let dx = -rad; dx <= rad; dx++) { const x = c.x + dx, y = c.y + dy; if (x < 0 || y < 0 || x >= satRaw.info.width || y >= satRaw.info.height) continue; const o = (y * satRaw.info.width + x) * ch; const r = d[o], gg = d[o + 1], b = d[o + 2]; sr += r; sg += gg; sb += b; const l = 0.2126 * r + 0.7152 * gg + 0.0722 * b; ls += l; ls2 += l * l; n++; }
    const lm = ls / n; return { rgb: [Math.round(sr / n), Math.round(sg / n), Math.round(sb / n)], localLumaStd: r6(Math.sqrt(Math.max(0, ls2 / n - lm * lm))) };
  }
  let gs = 0, gs2 = 0; const gn = satRaw.info.width * satRaw.info.height; for (let i = 0; i < gn; i++) { const o = i * satRaw.info.channels; const l = 0.2126 * satRaw.data[o] + 0.7152 * satRaw.data[o + 1] + 0.0722 * satRaw.data[o + 2]; gs += l; gs2 += l * l; }
  const gm = gs / gn;
  out.satellite = {
    file: 'out/textures/geo-relief-pushihe-satellite.jpg', width: satMeta.width, height: satMeta.height, format: satMeta.format,
    globalLumaMean: r6(gm), globalLumaStd: r6(Math.sqrt(Math.max(0, gs2 / gn - gm * gm))),
    "upperReservoir@124.69972,40.4205": patch(124.69972, 40.4205),
    "lowerReservoir@124.65255,40.40454": patch(124.65255, 40.40454),
    "mountainLand@124.6949,40.4035": patch(124.6949, 40.4035),
    "plainLand@124.6523,40.4350": patch(124.6523, 40.4350),
  };

  // render hero.png pixel stats
  const heroRaw = await sharp(path.join(ROOT, 'render/hero.png')).raw().toBuffer({ resolveWithObject: true });
  out.renderHero = statsLuma(heroRaw.data, heroRaw.info);

  // viewer live open
  const { s, port } = await serve(ROOT);
  const base = 'http://127.0.0.1:' + port + '/';
  const external = [], pageErrors = [], failedLocal = [], reqs = [];
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--hide-scrollbars', '--window-size=1600,1000'] });
  const v = {};
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
    await page.setRequestInterception(true);
    page.on('request', (q) => { const u = q.url(); if (u.startsWith(base) || u.startsWith('data:') || u.startsWith('blob:')) { if (u.startsWith(base)) reqs.push(u.replace(base, '')); q.continue(); } else { external.push(u); q.abort(); } });
    page.on('requestfailed', (q) => { if (q.url().startsWith(base)) failedLocal.push(q.url().replace(base, '')); });
    page.on('pageerror', (e) => pageErrors.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console:' + m.text()); });
    await page.goto(base + 'viewer/index.html', { waitUntil: 'domcontentloaded', timeout: 120000 });
    await page.waitForFunction('window.__TERRAIN_READY === true', { timeout: 180000 });
    await new Promise((r) => setTimeout(r, 1200));
    v.stats = await page.evaluate(() => window.terrainApp.stats());
    v.drawCalls = await page.evaluate(() => window.terrainApp.drawCalls());
    v.legendBands = await page.$$eval('#legend .band', (els) => els.length).catch(() => -1);
    v.styleButtons = await page.$$eval('#styles button', (els) => els.map((e) => e.textContent.trim())).catch(() => []);
    // toggle styles + contours and confirm no error
    await page.evaluate(() => { window.terrainApp.setStyle('elevation'); window.terrainApp.setContours(true, 50); window.terrainApp.setView('top'); });
    await new Promise((r) => setTimeout(r, 900));
    const shot = path.join(VERIFY, 'render-review-viewer.png');
    await page.screenshot({ path: shot });
    const sv = await sharp(shot).raw().toBuffer({ resolveWithObject: true });
    v.screenshot = statsLuma(sv.data, sv.info);
    v.screenshotPath = 'verify/render-review-viewer.png';
    // toggle back to satellite hero and screenshot
    await page.evaluate(() => { window.terrainApp.setStyle('satellite'); window.terrainApp.setContours(false); window.terrainApp.setView('hero'); });
    await new Promise((r) => setTimeout(r, 900));
    const shot2 = path.join(VERIFY, 'render-review-viewer-satellite.png');
    await page.screenshot({ path: shot2 });
    const sv2 = await sharp(shot2).raw().toBuffer({ resolveWithObject: true });
    v.screenshotSatellite = statsLuma(sv2.data, sv2.info);
    v.screenshotSatellitePath = 'verify/render-review-viewer-satellite.png';
  } finally { await browser.close(); s.close(); }
  v.external = external; v.pageErrors = pageErrors; v.failedLocal = failedLocal; v.localRequests = reqs;
  out.viewer = v;

  await fsp.writeFile(path.join(VERIFY, 'review-probe.json'), JSON.stringify(out, null, 2) + '\n');
  console.log(JSON.stringify(out, null, 2));
}
main().catch((e) => { console.error('FATAL', e); process.exit(2); });
