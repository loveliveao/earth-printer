/**
 * 站点适配层：把"换一座电站"从改代码变成改配置。
 *
 * 输入：site.config.json + AOI GeoJSON
 * 输出：数据获取所需的瓦片/场景信息、UTM 投影参数、输出文件命名
 *
 * 约定：本模块不读写 out/，只做纯计算与网络查询；acquire-data.mjs 负责落盘。
 */
import fs from 'node:fs/promises';
import path from 'node:path';

export const DEM_BUCKET = 'https://copernicus-dem-30m.s3.amazonaws.com';
export const STAC_ENDPOINT = 'https://earth-search.aws.element84.com/v1';

/** 读取并归一化站点配置；同时把 AOI 与 bbox 解析好。 */
export async function loadSite(root, options = {}) {
  const configPath = path.resolve(root, options.config ?? 'site.config.json');
  const raw = JSON.parse(await fs.readFile(configPath, 'utf8'));
  const slug = String(raw.slug ?? '').trim();
  if (!/^[a-z0-9][a-z0-9-]*$/.test(slug)) {
    throw new Error(`site.config.json 的 slug 非法（只能小写字母/数字/连字符）：${JSON.stringify(raw.slug)}`);
  }
  const aoiPath = path.resolve(root, raw.aoi?.path ?? 'data/aoi.geojson');
  const aoi = JSON.parse(await fs.readFile(aoiPath, 'utf8'));
  const featureId = raw.aoi?.featureId ?? 'aoi';
  const bounds = aoiBounds(aoi, featureId);

  return {
    root,
    configPath,
    slug,
    title: String(raw.title ?? slug),
    place: String(raw.place ?? ''),
    aoiPath,
    aoi,
    aoiFeatureId: featureId,
    bounds,
    dem: {
      product: raw.dem?.product ?? 'Copernicus DEM GLO-30 (DSM)',
      bufferFraction: Number(raw.dem?.bufferFraction ?? 0.125),
      tile: raw.dem?.tile ?? null,
    },
    imagery: {
      collection: raw.imagery?.collection ?? 'sentinel-2-l2a',
      datetime: raw.imagery?.datetime ?? '2020-01-01T00:00:00Z/2030-12-31T23:59:59Z',
      maxCloudCover: Number(raw.imagery?.maxCloudCover ?? 10),
      sceneId: raw.imagery?.sceneId ?? null,
      targetMetersPerPixel: Number(raw.imagery?.targetMetersPerPixel ?? 10),
    },
    model: raw.model ?? {},
    attribution: raw.attribution ?? {},
  };
}

/** 从 AOI GeoJSON 里取主多边形 bbox（[west, south, east, north]）。 */
export function aoiBounds(geojson, featureId = 'aoi') {
  const features = geojson.features ?? [];
  const feature = features.find((f) => f.properties?.id === featureId)
    ?? features.find((f) => f.geometry?.type === 'Polygon');
  if (!feature) throw new Error(`AOI 里找不到 id=${featureId} 或任何 Polygon`);
  if (feature.properties?.bbox_wgs84) return feature.properties.bbox_wgs84.map(Number);
  const ring = feature.geometry.type === 'Polygon' ? feature.geometry.coordinates[0] : null;
  if (!ring) throw new Error('AOI 主要素必须是 Polygon');
  const xs = ring.map((p) => p[0]);
  const ys = ring.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

/** 输出文件主名：<slug>[-后缀]。 */
export const stem = (site, suffix = '') => `${site.slug}${suffix}`;

/* ------------------------------------------------------------------ */
/* Copernicus GLO-30：1°×1° 瓦片命名与规划                              */
/* ------------------------------------------------------------------ */

const pad2 = (n) => String(n).padStart(2, '0');
const pad3 = (n) => String(n).padStart(3, '0');

/**
 * 给定经纬度，返回覆盖它的 GLO-30 COG 瓦片键（如 N40_00_E124_00）。
 * 瓦片按西南角整数度命名，覆盖 [lat, lat+1) × [lon, lon+1)。
 */
export function demTileKey(lon, lat) {
  // 浮点误差可能把 124.0 算成 123.99999999，先收敛到 1e-9
  const latFloor = Math.floor(Number((lat + 1e-9).toFixed(9)));
  const lonFloor = Math.floor(Number((lon + 1e-9).toFixed(9)));
  const ns = latFloor >= 0 ? 'N' : 'S';
  const ew = lonFloor >= 0 ? 'E' : 'W';
  return `${ns}${pad2(Math.abs(latFloor))}_00_${ew}${pad3(Math.abs(lonFloor))}_00`;
}

export function demTileUrl(key) {
  return `${DEM_BUCKET}/Copernicus_DSM_COG_10_${key}_DEM/Copernicus_DSM_COG_10_${key}_DEM.tif`;
}

export function demTileFile(key) {
  return `Copernicus_DSM_COG_10_${key}_DEM.tif`;
}

/**
 * AOI（含外扩缓冲）可能跨 1° 边界，返回需要下载的全部瓦片键。
 * 单瓦片是常态；跨边界时 acquire 会做镶嵌。
 */
export function demTilesFor(bounds, bufferFraction = 0.125) {
  const [w, s, e, n] = bounds;
  const bw = (e - w) * bufferFraction;
  const bh = (n - s) * bufferFraction;
  const W = w - bw, S = s - bh, E = e + bw, N = n + bh;
  // 瓦片按西南角命名、覆盖 [k, k+1)，所以北/东边界要 ceil(v-ε)-1
  const eps = 1e-9;
  const lat0 = Math.max(-90, Math.floor(S));
  const lat1 = Math.min(89, Math.ceil(N - eps) - 1);
  const lon0 = Math.max(-180, Math.floor(W));
  const lon1 = Math.min(179, Math.ceil(E - eps) - 1);
  const keys = [];
  for (let lat = lat0; lat <= lat1; lat++) {
    for (let lon = lon0; lon <= lon1; lon++) keys.push(demTileKey(lon + 0.5, lat + 0.5));
  }
  return keys;
}

/* ------------------------------------------------------------------ */
/* UTM 投影：由 Sentinel-2 场景的 MGRS 网格码推导带号与半球            */
/* ------------------------------------------------------------------ */

/** 'MGRS-51TXE' → { zone: 51, band: 'T', epsg: 32651, north: true } */
export function utmFromGridCode(gridCode) {
  const m = /([0-9]{1,2})([C-HJ-NP-X])/i.exec(String(gridCode ?? ''));
  const zone = m ? Number(m[1]) : null;
  const band = m ? m[2].toUpperCase() : null;
  return {
    zone,
    band,
    north: band ? band >= 'N' : true,
    epsg: zone === null ? null : (band && band < 'N' ? 32700 + zone : 32600 + zone),
  };
}

export function centralMeridian(zone) {
  return (zone - 1) * 6 - 180 + 3;
}

/**
 * WGS84 经纬度 → UTM。zone 取自影像场景，避免 AOI 与场景跨带时错位。
 * 采用 Snyder 级数（与原先的 wgs84ToUtm51 同精度，米级）。
 */
export function utmForward(lon, lat, zone, north = true) {
  const a = 6378137;
  const f = 1 / 298.257223563;
  const k0 = 0.9996;
  const e2 = f * (2 - f);
  const ep2 = e2 / (1 - e2);
  const rad = Math.PI / 180;
  const phi = lat * rad;
  const lambda = lon * rad;
  const lambda0 = centralMeridian(zone) * rad;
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
  return [x, north ? y : y + 10000000];
}

/* ------------------------------------------------------------------ */
/* Sentinel-2：按 AOI 自动选景                                          */
/* ------------------------------------------------------------------ */

async function stacJson(url, body) {
  const res = await fetch(url, {
    method: body ? 'POST' : 'GET',
    headers: body ? { 'content-type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`STAC ${body ? 'search' : 'item'} HTTP ${res.status}: ${await res.text().catch(() => '')}`);
  return res.json();
}

/** 按场景 id 直接取 item（锁定复现时走这条路，不做搜索）。 */
export async function fetchSceneById(site, sceneId) {
  const item = await stacJson(`${STAC_ENDPOINT}/collections/${site.imagery.collection}/items/${sceneId}`);
  if (!item?.assets?.visual?.href) throw new Error(`场景 ${sceneId} 没有 visual（TCI）资产`);
  return item;
}

/**
 * 按 bbox + 时间窗 + 云量搜索，取云量最低且带 TCI 资产的一景。
 * 只返回元数据，下载交给 acquire。返回 null 表示无可用场景。
 */
export async function searchScene(site, options = {}) {
  const [w, s, e, n] = site.bounds;
  const limit = options.limit ?? 200;
  const body = {
    collections: [site.imagery.collection],
    bbox: [w, s, e, n],
    datetime: site.imagery.datetime,
    // 注意：Earth Search 不认 filter(cql2)，只认 query 扩展；sortby 必须带 properties. 前缀
    query: {
      'eo:cloud_cover': { lt: site.imagery.maxCloudCover },
      's2:degraded_msi_data_percentage': { lt: 1 },
    },
    sortby: [{ field: 'properties.eo:cloud_cover', direction: 'asc' }],
    limit,
  };
  const result = await stacJson(`${STAC_ENDPOINT}/search`, body);
  const candidates = (result.features ?? []).filter((f) => f.assets?.visual?.href);
  // bbox 搜索是 intersects，返回的可能只压到 AOI 边缘；用真实 footprint 判四角是否都在景内
  const corners = [[w, s], [e, s], [w, n], [e, n]];
  const covering = candidates.filter((f) => corners.every(([x, y]) => pointInFootprint(x, y, f)));
  if (!covering.length) return null;
  // 云量并列时取最新的一景
  covering.sort((a, b) => (a.properties['eo:cloud_cover'] - b.properties['eo:cloud_cover'])
    || String(b.properties.datetime).localeCompare(String(a.properties.datetime)));
  return covering[0];
}

/** 点在场景 footprint（GeoJSON Polygon/MultiPolygon）内。 */
export function pointInFootprint(lon, lat, item) {
  const g = item?.geometry;
  if (!g) return false;
  const polygons = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : [];
  for (const poly of polygons) {
    const outer = poly[0];
    let inside = false;
    for (let i = 0, j = outer.length - 1; i < outer.length; j = i++) {
      const [xi, yi] = outer[i];
      const [xj, yj] = outer[j];
      if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
    }
    if (inside) return true;
  }
  return false;
}

/** 场景的投影信息：UTM 带号、半球、EPSG、TCI 地址。 */
export function sceneProjection(item) {
  const grid = item.properties?.['grid:code'] ?? item.properties?.['s2:mgrs_tile'] ?? '';
  const utm = utmFromGridCode(grid);
  const href = item.assets?.visual?.href ?? null;
  const epsgFromProj = item.properties?.proj?.epsg ?? null;
  return {
    gridCode: grid,
    ...utm,
    tciUrl: href,
    epsg: utm.epsg ?? epsgFromProj,
  };
}
