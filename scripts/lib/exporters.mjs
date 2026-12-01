/** 四种格式导出：GLB（手写 glTF 2.0）、二进制 STL、OBJ+MTL、3MF（OPC zip）。 */
import { createZip } from './zip.mjs';

const GLB_ATTRIBUTION =
  'DEM: Copernicus DEM GLO-30, (C) DLR e.V. 2010-2014 / Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the EU and ESA. ' +
  'Imagery: Contains modified Copernicus Sentinel data 2024 (Sentinel-2 L2A TCI via Earth Search / AWS Open Data).';

function pad4(n) { return (4 - (n % 4)) % 4; }

/**
 * GLB：单位米（mm/1000，符合 glTF 约定）。
 * textured=true 时嵌入卫星 JPEG + UV；否则写入 COLOR_0 顶点色。
 */
const SITE_DEFAULT = { slug: 'terrain', title: 'Terrain' };
const siteOf = (site) => ({ ...SITE_DEFAULT, ...(site ?? {}) });

export function buildGLB(model, { image = null, colors = null, site = null } = {}) {
  const meta = siteOf(site);
  const scale = 0.001; // mm -> m
  const n = model.vertexCount;
  const positions = new Float32Array(n * 3);
  for (let k = 0; k < n * 3; k++) positions[k] = model.positions[k] * scale;
  const uvs = new Float32Array(model.uvs.length);
  for (let k = 0; k < model.uvs.length; k += 2) {
    uvs[k] = model.uvs[k];
    uvs[k + 1] = 1 - model.uvs[k + 1]; // glTF 纹理原点在左上
  }
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let v = 0; v < n; v++) {
    for (let a = 0; a < 3; a++) {
      const val = positions[v * 3 + a];
      if (val < min[a]) min[a] = val;
      if (val > max[a]) max[a] = val;
    }
  }
  const buffers = [];
  const views = [];
  const accessors = [];
  let byteOffset = 0;
  const addView = (buf, target) => {
    const pad = pad4(byteOffset);
    if (pad) { buffers.push(Buffer.alloc(pad)); byteOffset += pad; }
    views.push({ buffer: 0, byteOffset, byteLength: buf.length, ...(target ? { target } : {}) });
    buffers.push(buf);
    byteOffset += buf.length;
    return views.length - 1;
  };
  const addAccessor = (buf, { componentType, count, type, target, min: mn, max: mx }) => {
    const view = addView(buf, target);
    accessors.push({ bufferView: view, componentType, count, type, ...(mn ? { min: mn, max: mx } : {}) });
    return accessors.length - 1;
  };
  const aPos = addAccessor(Buffer.from(positions.buffer), { componentType: 5126, count: n, type: 'VEC3', target: 34962, min, max });
  const aNorm = addAccessor(Buffer.from(model.normals.buffer, model.normals.byteOffset, model.normals.byteLength), { componentType: 5126, count: n, type: 'VEC3', target: 34962 });
  const aUv = addAccessor(Buffer.from(uvs.buffer), { componentType: 5126, count: n, type: 'VEC2', target: 34962 });
  const aIdx = addAccessor(Buffer.from(model.indices.buffer, model.indices.byteOffset, model.indices.byteLength), { componentType: 5125, count: model.indices.length, type: 'SCALAR', target: 34963 });

  const attributes = { POSITION: aPos, NORMAL: aNorm, TEXCOORD_0: aUv };
  if (colors) {
    attributes.COLOR_0 = addAccessor(Buffer.from(colors.buffer, colors.byteOffset, colors.byteLength), { componentType: 5126, count: n, type: 'VEC3', target: 34962 });
  }

  const material = {
    name: colors && !image ? 'terrain-palette' : 'terrain-satellite',
    pbrMetallicRoughness: { baseColorFactor: [1, 1, 1, 1], metallicFactor: 0, roughnessFactor: 0.95 },
    doubleSided: false,
  };
  const json = {
    asset: { version: '2.0', generator: meta.slug + ' open DEM+Sentinel-2 pipeline', copyright: GLB_ATTRIBUTION },
    scene: 0,
    scenes: [{ nodes: [0], name: meta.slug }],
    nodes: [{
      name: meta.slug, mesh: 0,
      extras: {
        units: 'meter (printed model: 150 mm long edge)',
        demBoundsWgs84: [model.frame.west, model.frame.south, model.frame.east, model.frame.north],
        zScale: model.zScale, modelSizeMm: model.modelSizeMm, baseMm: model.baseMm,
        demMinM: model.zMin, demMaxM: model.zMax, meshResolution: model.res,
      },
    }],
    meshes: [{ name: meta.slug, primitives: [{ attributes, indices: aIdx, material: 0, mode: 4 }] }],
    materials: [material],
    bufferViews: views,
    accessors,
    buffers: [{ byteLength: 0 }],
  };

  if (image) {
    const view = addView(image);
    json.images = [{ name: 'sentinel2-tci', mimeType: 'image/jpeg', bufferView: view }];
    json.samplers = [{ magFilter: 9729, minFilter: 9729, wrapS: 33071, wrapT: 33071 }];
    json.textures = [{ source: 0, sampler: 0 }];
    material.pbrMetallicRoughness.baseColorTexture = { index: 0, texCoord: 0 };
  }

  const bin = Buffer.concat(buffers);
  json.buffers[0].byteLength = bin.length;
  let jsonBuf = Buffer.from(JSON.stringify(json), 'utf8');
  const jpad = pad4(jsonBuf.length);
  if (jpad) jsonBuf = Buffer.concat([jsonBuf, Buffer.alloc(jpad, 0x20)]);
  const binPad = pad4(bin.length);
  const binBuf = binPad ? Buffer.concat([bin, Buffer.alloc(binPad)]) : bin;
  const total = 12 + 8 + jsonBuf.length + 8 + binBuf.length;
  const head = Buffer.alloc(12);
  head.write('glTF', 0, 'ascii');
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(total, 8);
  const jh = Buffer.alloc(8);
  jh.writeUInt32LE(jsonBuf.length, 0); jh.write('JSON', 4, 'ascii');
  const bh = Buffer.alloc(8);
  bh.writeUInt32LE(binBuf.length, 0); bh.write('BIN\0', 4, 'ascii');
  return Buffer.concat([head, jh, jsonBuf, bh, binBuf]);
}

/** 二进制 STL（单位 mm；STL 本身无单位字段，见 manifest/README）。 */
export function buildSTL(model, { site = null } = {}) {
  const meta = siteOf(site);
  const tri = model.triangleCount;
  const buf = Buffer.alloc(84 + tri * 50);
  // STL 头只有 80 字节：单位放最前面，保证长 slug 也不会把单位截掉
  const header = 'units: millimeter | zScale=' + model.zScale + ' | Copernicus GLO-30 DEM + Sentinel-2 L2A | ' + meta.slug;
  buf.write(header.slice(0, 79), 0, 'ascii');
  buf.writeUInt32LE(tri, 80);
  const p = model.positions, idx = model.indices;
  let o = 84;
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3;
    const ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2];
    const vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz) || 1;
    buf.writeFloatLE(nx / len, o); buf.writeFloatLE(ny / len, o + 4); buf.writeFloatLE(nz / len, o + 8); o += 12;
    for (const k of [a, b, c]) {
      buf.writeFloatLE(p[k], o); buf.writeFloatLE(p[k + 1], o + 4); buf.writeFloatLE(p[k + 2], o + 8); o += 12;
    }
    buf.writeUInt16LE(0, o); o += 2;
  }
  if (o !== buf.length) throw new Error('STL size mismatch: ' + o + ' != ' + buf.length);
  return buf;
}

/** OBJ + MTL（单位 mm，UV 原点在左下，与 three.js 一致）。 */
export function buildOBJ(model, { textureFile, site = null }) {
  const meta = siteOf(site);
  const lines = [];
  lines.push('# ' + meta.slug + ' | ' + meta.title);
  lines.push('# units: millimeter | DEM: Copernicus GLO-30 | imagery: Sentinel-2 L2A TCI (2024-08-27)');
  lines.push('# zScale=' + model.zScale + ' modelSizeMm=' + model.modelSizeMm + ' baseMm=' + model.baseMm);
  lines.push('mtllib ' + meta.slug + '.mtl');
  lines.push('o ' + meta.slug);
  const p = model.positions;
  const chunks = [];
  let buf = '';
  for (let v = 0; v < model.vertexCount; v++) {
    buf += 'v ' + p[v * 3].toFixed(4) + ' ' + p[v * 3 + 1].toFixed(4) + ' ' + p[v * 3 + 2].toFixed(4) + '\n';
    if (buf.length > 4e6) { chunks.push(buf); buf = ''; }
  }
  const uv = model.uvs;
  for (let v = 0; v < model.vertexCount; v++) {
    buf += 'vt ' + uv[v * 2].toFixed(6) + ' ' + uv[v * 2 + 1].toFixed(6) + '\n';
    if (buf.length > 4e6) { chunks.push(buf); buf = ''; }
  }
  const nm = model.normals;
  for (let v = 0; v < model.vertexCount; v++) {
    buf += 'vn ' + nm[v * 3].toFixed(6) + ' ' + nm[v * 3 + 1].toFixed(6) + ' ' + nm[v * 3 + 2].toFixed(6) + '\n';
    if (buf.length > 4e6) { chunks.push(buf); buf = ''; }
  }
  chunks.push(buf);
  buf = '';
  const idx = model.indices;
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t] + 1, b = idx[t + 1] + 1, c = idx[t + 2] + 1;
    buf += 'f ' + a + '/' + a + '/' + a + ' ' + b + '/' + b + '/' + b + ' ' + c + '/' + c + '/' + c + '\n';
    if (buf.length > 4e6) { chunks.push(buf); buf = ''; }
  }
  chunks.push(buf);
  const body = lines.join('\n') + '\n' + chunks.join('');
  const mtl = [
    '# ' + meta.slug + ' materials',
    'newmtl Terrain',
    'Ka 0.200000 0.200000 0.200000',
    'Kd 1.000000 1.000000 1.000000',
    'Ks 0.000000 0.000000 0.000000',
    'Ns 10.000000',
    'illum 2',
    'map_Kd ' + textureFile,
    '',
  ].join('\n');
  return { obj: body, mtl };
}

/** 3MF：OPC zip + core 2015/02，basecolors 顶点色，单位 millimeter。 */
export function build3MF(model, colors, { site = null } = {}) {
  const meta = siteOf(site);
  const palette = [];
  const lookup = new Map();
  const colorIndex = new Uint32Array(model.vertexCount);
  for (let v = 0; v < model.vertexCount; v++) {
    const r = Math.round(colors[v * 3] * 63), g = Math.round(colors[v * 3 + 1] * 63), b = Math.round(colors[v * 3 + 2] * 63);
    const key = (r << 12) | (g << 6) | b;
    let id = lookup.get(key);
    if (id === undefined) {
      id = palette.length;
      lookup.set(key, id);
      const hex = (n) => Math.round((n / 63) * 255).toString(16).padStart(2, '0').toUpperCase();
      palette.push('<color rgba="#' + hex(r) + hex(g) + hex(b) + 'FF"/>');
    }
    colorIndex[v] = id;
  }
  const parts = [];
  parts.push('<?xml version="1.0" encoding="UTF-8"?>');
  parts.push('<model unit="millimeter" xml:lang="zh-CN" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">');
  parts.push('<metadata name="Title">' + meta.title.replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</metadata>');
  parts.push('<metadata name="Designer">' + meta.slug + ' open pipeline (no Aira API)</metadata>');
  parts.push('<metadata name="Description">Copernicus GLO-30 DEM + Sentinel-2 L2A TCI; zScale=' + model.zScale + '; ' + model.res + 'x' + model.res + ' grid; watertight solid.</metadata>');
  parts.push('<resources><basecolors id="1">' + palette.join('') + '</basecolors>');
  parts.push('<object id="2" type="model"><mesh><vertices>');
  let buf = '';
  const p = model.positions;
  for (let v = 0; v < model.vertexCount; v++) {
    buf += '<vertex x="' + p[v * 3].toFixed(3) + '" y="' + p[v * 3 + 1].toFixed(3) + '" z="' + p[v * 3 + 2].toFixed(3) + '"/>';
    if (buf.length > 4e6) { parts.push(buf); buf = ''; }
  }
  parts.push(buf);
  parts.push('</vertices><triangles>');
  buf = '';
  const idx = model.indices;
  for (let t = 0; t < idx.length; t += 3) {
    buf += '<triangle v1="' + idx[t] + '" v2="' + idx[t + 1] + '" v3="' + idx[t + 2] + '" pid="1" p1="' + colorIndex[idx[t]] + '" p2="' + colorIndex[idx[t + 1]] + '" p3="' + colorIndex[idx[t + 2]] + '"/>';
    if (buf.length > 4e6) { parts.push(buf); buf = ''; }
  }
  parts.push(buf);
  parts.push('</triangles></mesh></object></resources><build><item objectid="2"/></build></model>');

  const contentTypes = '<?xml version="1.0" encoding="UTF-8"?>' +
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>';
  const rels = '<?xml version="1.0" encoding="UTF-8"?>' +
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>';
  const zipBuf = createZip([
    // 3MF/OPC 约定：mimetype 必须是首项且不压缩（stored）
    { name: 'mimetype', data: Buffer.from('application/vnd.ms-package.3dmanufacturing-3dmodel+xml', 'utf8'), store: true },
    { name: '[Content_Types].xml', data: Buffer.from(contentTypes, 'utf8') },
    { name: '_rels/.rels', data: Buffer.from(rels, 'utf8') },
    { name: '3D/3dmodel.model', data: Buffer.from(parts.join(''), 'utf8') },
  ]);
  return { buffer: zipBuf, paletteSize: palette.length };
}

export { GLB_ATTRIBUTION };
