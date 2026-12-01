/**
 * 蒲石河 3D 地形核心（纯计算模块，Node 与浏览器共用）。
 * 不依赖任何 DOM / Node API，保证 out/ 四格式与 viewer 的几何逐位一致。
 *
 * 坐标约定（导出与查看器统一）：
 *   x = 东，y = 高（向上），z = 南（北 = -z）。
 *   长度单位 = 毫米（mm），即可直接送 slicer 的打印模型；
 *   GLB 导出时整体除以 1000 以符合 glTF 的米制约定。
 *   水平按真实地面米数等比缩放到 modelSizeMm，垂直再乘 zScale 夸张系数。
 */

export const METERS_PER_DEG_LAT = 110574;
export const BASE_COLOR = [0.31, 0.318, 0.329]; // #4F5154，侧壁与底板

/** 由 dem.json bounds 推局部米制参数（纬度缩放 cos(lat)）。 */
export function metricFrame(bounds) {
  const [west, south, east, north] = bounds;
  const latMid = (south + north) / 2;
  const lonMid = (west + east) / 2;
  const mPerDegLon = 111320 * Math.cos((latMid * Math.PI) / 180);
  const mPerDegLat = METERS_PER_DEG_LAT;
  const widthM = (east - west) * mPerDegLon;
  const depthM = (north - south) * mPerDegLat;
  return { west, south, east, north, latMid, lonMid, mPerDegLon, mPerDegLat, widthM, depthM };
}

function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }

/** Catmull-Rom 一维插值权重。 */
function cubic(p0, p1, p2, p3, t) {
  return p1 + 0.5 * t * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0)));
}

/**
 * 将 DEM 重采样为 res×res 节点网格（行优先 north→south）。
 * 节点地理坐标精确落在 dem.bounds 边界上（node-centered），
 * 采样使用 DEM 像元中心约定，与 data/README.md 的公式一致。
 * 双三次 Catmull-Rom + 全局极值锚定：保证 min/max 与 dem.json 统计一致。
 */
export function resampleElevation(dem, res) {
  const { width: w, height: h, values } = dem;
  const out = new Float32Array(res * res);
  const at = (x, y) => values[clamp(y, 0, h - 1) * w + clamp(x, 0, w - 1)];
  for (let j = 0; j < res; j++) {
    const fy = (j / (res - 1)) * h - 0.5;
    const y0 = Math.floor(fy), ty = fy - y0;
    for (let i = 0; i < res; i++) {
      const fx = (i / (res - 1)) * w - 0.5;
      const x0 = Math.floor(fx), tx = fx - x0;
      const col = [0, 0, 0, 0];
      for (let m = 0; m < 4; m++) {
        const yy = y0 - 1 + m;
        col[m] = cubic(at(x0 - 1, yy), at(x0, yy), at(x0 + 1, yy), at(x0 + 2, yy), tx);
      }
      let v = cubic(col[0], col[1], col[2], col[3], ty);
      // 局部 2×2 邻域钳制：消除双三次过冲/下冲，保证 min/max 不越出 DEM 实际极值
      let lo = Infinity, hi = -Infinity;
      for (const yy of [y0, y0 + 1]) for (const xx of [x0, x0 + 1]) {
        const q = at(xx, yy);
        if (q < lo) lo = q;
        if (q > hi) hi = q;
      }
      out[j * res + i] = clamp(v, lo, hi);
    }
  }
  // 极值锚定：把 DEM 全局最小/最大像元的值赋给最近的节点，避免重采样丢失极值。
  let iMin = 0, iMax = 0;
  for (let k = 1; k < values.length; k++) {
    if (values[k] < values[iMin]) iMin = k;
    if (values[k] > values[iMax]) iMax = k;
  }
  for (const [idx, value] of [[iMin, values[iMin]], [iMax, values[iMax]]]) {
    const sx = idx % w, sy = Math.floor(idx / w);
    const nx = clamp(Math.round(((sx + 0.5) / w) * (res - 1)), 0, res - 1);
    const ny = clamp(Math.round(((sy + 0.5) / h) * (res - 1)), 0, res - 1);
    out[ny * res + nx] = value;
  }
  return out;
}

const NATURAL_STOPS = [
  [0.0, [0.180, 0.302, 0.165]],
  [0.22, [0.263, 0.373, 0.208]],
  [0.45, [0.478, 0.502, 0.278]],
  [0.68, [0.639, 0.573, 0.392]],
  [0.86, [0.541, 0.514, 0.463]],
  [1.0, [0.933, 0.929, 0.910]],
];
const ELEVATION_BANDS = [
  [0.176, 0.416, 0.694], [0.184, 0.616, 0.431], [0.400, 0.741, 0.388],
  [0.651, 0.851, 0.416], [0.996, 0.878, 0.545], [0.992, 0.682, 0.380],
  [0.957, 0.427, 0.263], [0.843, 0.188, 0.153],
];

function rampColor(stops, t) {
  for (let s = 0; s < stops.length - 1; s++) {
    const [t0, c0] = stops[s], [t1, c1] = stops[s + 1];
    if (t <= t1 || s === stops.length - 2) {
      const f = clamp((t - t0) / (t1 - t0), 0, 1);
      return [c0[0] + (c1[0] - c0[0]) * f, c0[1] + (c1[1] - c0[1]) * f, c0[2] + (c1[2] - c0[2]) * f];
    }
  }
  return stops[stops.length - 1][1];
}

/** 单一节点的基础配色（未加等高线），t∈[0,1] 为相对高程，shade∈[0,1] 为山体阴影。 */
export function paletteColor(palette, t, shade) {
  let c;
  if (palette === 'elevation') {
    const n = ELEVATION_BANDS.length;
    const band = clamp(Math.floor(t * n), 0, n - 1);
    c = ELEVATION_BANDS[band].slice();
    const within = t * n - band;
    if (within < 0.06) c = c.map((v) => v * 0.72); // 分带界线
  } else if (palette === 'mono') {
    const g = 0.36 + 0.56 * t;
    c = [g, g, g];
  } else { // natural
    c = rampColor(NATURAL_STOPS, t);
  }
  const k = 0.66 + 0.34 * shade;
  return [clamp(c[0] * k, 0, 1), clamp(c[1] * k, 0, 1), clamp(c[2] * k, 0, 1)];
}

/** 等高线调制：距等高线小于带宽时压暗。返回乘性系数。 */
export function contourFactor(elev, interval, bandFraction = 0.055) {
  if (!interval || interval <= 0) return 1;
  const d = Math.abs(elev / interval - Math.round(elev / interval)) * interval;
  const band = interval * bandFraction;
  if (d >= band) return 1;
  const f = d / band;
  return 0.45 + 0.55 * f;
}

/**
 * 构建闭合可打印实体：顶面 + 四周侧壁 + 底面（扇形三角化，无 T 型接缝）。
 * 返回 positions/normals/uvs/indices 及顶面高程，供四种导出与 viewer 复用。
 */
export function buildTerrainGeometry(opts) {
  const { dem, res = 512, zScale = 1.4, modelSizeMm = 150, baseMm = 7 } = opts;
  const elevations = opts.elevations || resampleElevation(dem, res);
  const frame = metricFrame(dem.bounds);
  const zMin = dem.min, zMax = dem.max;
  const relief = zMax - zMin;
  const scale = modelSizeMm / Math.max(frame.widthM, frame.depthM); // mm / m
  const sizeX = frame.widthM * scale;
  const sizeZ = frame.depthM * scale;
  const heightMm = relief * zScale * scale;
  const nx = res, ny = res;

  // ---- 顶面 ----
  const topCount = nx * ny;
  const positions = [];
  const uvs = new Float32Array(topCount * 2);
  const topPos = new Float32Array(topCount * 3);
  for (let j = 0; j < ny; j++) {
    const vLat = frame.north - (j / (ny - 1)) * (frame.north - frame.south);
    const z = -(vLat - frame.latMid) * frame.mPerDegLat * scale;
    for (let i = 0; i < nx; i++) {
      const lon = frame.west + (i / (nx - 1)) * (frame.east - frame.west);
      const x = (lon - frame.lonMid) * frame.mPerDegLon * scale;
      const e = elevations[j * nx + i];
      const y = (e - zMin) * zScale * scale;
      const k = (j * nx + i) * 3;
      topPos[k] = x; topPos[k + 1] = y; topPos[k + 2] = z;
      uvs[(j * nx + i) * 2] = i / (nx - 1);
      uvs[(j * nx + i) * 2 + 1] = 1 - j / (ny - 1); // three.js / OBJ 约定：v=1 为图顶（北）
    }
  }
  for (let k = 0; k < topPos.length; k++) positions.push(topPos[k]);

  // ---- 边界环（俯视顺时针：北→东→南→西）----
  const loop = [];
  for (let i = 0; i < nx; i++) loop.push(i);
  for (let j = 1; j < ny; j++) loop.push(j * nx + (nx - 1));
  for (let i = nx - 2; i >= 0; i--) loop.push((ny - 1) * nx + i);
  for (let j = ny - 2; j >= 1; j--) loop.push(j * nx);
  const perim = loop.length;

  // 侧壁独立顶点（硬法线），每个边界节点一对（顶/底）
  const skirtTop = new Uint32Array(perim);
  const skirtBottom = new Uint32Array(perim);
  for (let p = 0; p < perim; p++) {
    const src = loop[p] * 3;
    skirtTop[p] = positions.length / 3;
    positions.push(topPos[src], topPos[src + 1], topPos[src + 2]);
    skirtBottom[p] = positions.length / 3;
    positions.push(topPos[src], -baseMm, topPos[src + 2]);
  }
  const bottomCenter = positions.length / 3;
  positions.push(0, -baseMm, 0);

  const indices = [];
  const addTri = (a, b, c) => { indices.push(a, b, c); };
  for (let j = 0; j < ny - 1; j++) {
    for (let i = 0; i < nx - 1; i++) {
      const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1;
      addTri(a, c, b); // 法线 +y
      addTri(b, c, d);
    }
  }
  for (let p = 0; p < perim; p++) {
    const q = (p + 1) % perim;
    // 侧壁外法线朝外（北侧 -z），底面法线 -y
    addTri(skirtTop[p], skirtTop[q], skirtBottom[p]);
    addTri(skirtTop[q], skirtBottom[q], skirtBottom[p]);
    addTri(bottomCenter, skirtBottom[p], skirtBottom[q]);
  }

  const posArr = new Float32Array(positions);
  const idxArr = new Uint32Array(indices);
  const uvArr = new Float32Array((posArr.length / 3) * 2);
  uvArr.set(uvs, 0);

  // 未夸张真实地形法线（用于山体阴影，避免 zScale 影响配色）
  const shades = new Float32Array(topCount);
  const cellX = frame.widthM / (nx - 1), cellZ = frame.depthM / (ny - 1);
  const L = [-0.4553, 0.7891, -0.4139]; // 方位西北、高度角约 52°
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const xm = elevations[j * nx + Math.max(i - 1, 0)];
      const xp = elevations[j * nx + Math.min(i + 1, nx - 1)];
      const zm = elevations[Math.max(j - 1, 0) * nx + i];
      const zp = elevations[Math.min(j + 1, ny - 1) * nx + i];
      const dzdx = (xp - xm) / (2 * cellX);
      const dzdz = (zp - zm) / (2 * cellZ);
      const inv = 1 / Math.hypot(dzdx, 1, dzdz);
      const dot = clamp((-dzdx * L[0] + L[1] - dzdz * L[2]) * inv, 0, 1);
      shades[j * nx + i] = 0.25 + 0.75 * dot;
    }
  }

  const model = {
    nx, ny, res, zScale, modelSizeMm, baseMm, scale, frame,
    positions: posArr, indices: idxArr, uvs: uvArr,
    elevations, shades, zMin, zMax, relief,
    vertexCount: posArr.length / 3, topCount, triangleCount: idxArr.length / 3,
    sizeX, sizeZ, heightMm, totalHeightMm: heightMm + baseMm,
    perim, skirtTop, skirtBottom, bottomCenter,
  };
  orientOutward(model);
  model.normals = computeNormals(model.positions, model.indices);
  return model;
}

/** 用散度定理检查实体朝向，若法线朝内则整体翻转。 */
export function signedVolume(positions, indices) {
  let v = 0;
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t] * 3, b = indices[t + 1] * 3, c = indices[t + 2] * 3;
    const ax = positions[a], ay = positions[a + 1], az = positions[a + 2];
    const bx = positions[b], by = positions[b + 1], bz = positions[b + 2];
    const cx = positions[c], cy = positions[c + 1], cz = positions[c + 2];
    v += (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6;
  }
  return v;
}

export function orientOutward(model) {
  if (signedVolume(model.positions, model.indices) < 0) {
    for (let t = 0; t < model.indices.length; t += 3) {
      const tmp = model.indices[t + 1];
      model.indices[t + 1] = model.indices[t + 2];
      model.indices[t + 2] = tmp;
    }
  }
}

export function computeNormals(positions, indices) {
  const normals = new Float32Array(positions.length);
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t] * 3, b = indices[t + 1] * 3, c = indices[t + 2] * 3;
    const ux = positions[b] - positions[a], uy = positions[b + 1] - positions[a + 1], uz = positions[b + 2] - positions[a + 2];
    const vx = positions[c] - positions[a], vy = positions[c + 1] - positions[a + 1], vz = positions[c + 2] - positions[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    for (const k of [a, b, c]) { normals[k] += nx; normals[k + 1] += ny; normals[k + 2] += nz; }
  }
  for (let k = 0; k < normals.length; k += 3) {
    const len = Math.hypot(normals[k], normals[k + 1], normals[k + 2]) || 1;
    normals[k] /= len; normals[k + 1] /= len; normals[k + 2] /= len;
  }
  return normals;
}

/** 按调色板生成顶点色（顶面）；侧壁/底板用固定基色。 */
export function computeColors(model, palette = 'natural', contourInterval = 0) {
  const n = model.vertexCount;
  const colors = new Float32Array(n * 3);
  const span = model.relief || 1;
  for (let v = 0; v < model.topCount; v++) {
    const e = model.elevations[v];
    const t = Math.min(1, Math.max(0, (e - model.zMin) / span));
    const c = paletteColor(palette, t, model.shades[v]);
    const cf = contourFactor(e, contourInterval);
    colors[v * 3] = c[0] * cf;
    colors[v * 3 + 1] = c[1] * cf;
    colors[v * 3 + 2] = c[2] * cf;
  }
  for (let v = model.topCount; v < n; v++) {
    colors[v * 3] = BASE_COLOR[0]; colors[v * 3 + 1] = BASE_COLOR[1]; colors[v * 3 + 2] = BASE_COLOR[2];
  }
  return colors;
}

/** 模型 mm 坐标 → 经纬度（用于导出文件的地理反算自检）。 */
export function modelToLonLat(model, xMm, zMm) {
  const lon = model.frame.lonMid + xMm / model.scale / model.frame.mPerDegLon;
  const lat = model.frame.latMid - zMm / model.scale / model.frame.mPerDegLat;
  return [lon, lat];
}

/** 模型 mm 高度 → DEM 高程米。 */
export function modelYToElevation(model, yMm) {
  return yMm / (model.zScale * model.scale) + model.zMin;
}
