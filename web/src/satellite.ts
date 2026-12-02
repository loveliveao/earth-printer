import { groundSize } from './geo';
import type { Bounds, Jl1Config, SatelliteData, SatelliteProvider, SatelliteProviderInfo } from './types';

const PROVIDER_STORAGE_KEY = 'georelief:satellite-provider:v1';
const JL1_STORAGE_KEY = 'georelief:jl1-config:v1';

export const DEFAULT_SATELLITE_PROVIDERS: SatelliteProviderInfo[] = [
  {
    id: 'jl1',
    name: '吉林一号',
    label: '吉林一号 · 0.5m',
    resolution: '0.5 m',
    requiresKey: true,
    configured: false,
    attribution: '影像: 吉林一号 0.5m 高清一张图 © 长光卫星',
    description: '国内最新 0.5m 亚米级高清一张图（WGS84 无偏移，实名可每日免费领调用额度）',
  },
  {
    id: 'esri',
    name: 'Esri 高清',
    label: 'Esri World Imagery',
    resolution: '0.5–1 m',
    requiresKey: false,
    configured: true,
    attribution: '影像: Esri World Imagery · Maxar / Earthstar Geographics',
    description: '免 Key 全球高清卫星影像（WGS84 无偏移，个人预览即开即用）',
  },
  {
    id: 'sentinel2',
    name: 'Sentinel-2',
    label: 'Sentinel-2 L2A · 10m',
    resolution: '10 m',
    requiresKey: false,
    configured: true,
    attribution: '影像: Sentinel-2 L2A 真彩色 © ESA Copernicus · 数据源 Earth Search (AWS)',
    description: 'ESA 开源可商用卫星影像（全球覆盖、免 Key、定期更新）',
  },
];

export function loadSavedProvider(): SatelliteProvider | null {
  try {
    const raw = window.localStorage.getItem(PROVIDER_STORAGE_KEY);
    if (raw === 'jl1' || raw === 'esri' || raw === 'sentinel2') return raw;
  } catch { /* ignore storage errors */ }
  return null;
}

export function saveSatelliteProvider(provider: SatelliteProvider): void {
  try {
    window.localStorage.setItem(PROVIDER_STORAGE_KEY, provider);
  } catch { /* ignore storage errors */ }
}

export function loadJl1Config(): Jl1Config {
  try {
    const raw = window.localStorage.getItem(JL1_STORAGE_KEY);
    if (!raw) return { mk: '', tk: '', url: '' };
    const parsed = JSON.parse(raw) as Partial<Jl1Config>;
    return {
      mk: typeof parsed.mk === 'string' ? parsed.mk.trim() : '',
      tk: typeof parsed.tk === 'string' ? parsed.tk.trim() : '',
      url: typeof parsed.url === 'string' ? parsed.url.trim() : '',
    };
  } catch {
    return { mk: '', tk: '', url: '' };
  }
}

export function saveJl1Config(config: Jl1Config): Jl1Config {
  const clean: Jl1Config = {
    mk: (config.mk || '').trim(),
    tk: (config.tk || '').trim(),
    url: (config.url || '').trim(),
  };
  try {
    window.localStorage.setItem(JL1_STORAGE_KEY, JSON.stringify(clean));
  } catch { /* ignore storage errors */ }
  return clean;
}

/**
 * Parse a pasted Jilin-1 tile URL such as:
 * https://api.jl1mall.com/getMap/{z}/{x}/{-y}?mk=XXXX&tk=YYYY
 */
export function parseJl1UrlInput(raw: string): Partial<Jl1Config> | null {
  const text = raw.trim();
  if (!text) return null;
  try {
    const safeForUrl = text.replace(/\{[^}]+\}/g, '0');
    const parsed = new URL(safeForUrl);
    const mk = parsed.searchParams.get('mk')?.trim() || '';
    const tk = parsed.searchParams.get('tk')?.trim() || '';
    const hasTemplate = text.includes('{z}') && text.includes('{x}') && (text.includes('{-y}') || text.includes('{y}'));
    if (!mk && !tk && !hasTemplate) return null;
    return {
      ...(mk && !mk.includes('{') ? { mk } : {}),
      ...(tk && !tk.includes('{') ? { tk } : {}),
      ...(hasTemplate ? { url: text } : {}),
    };
  } catch {
    return null;
  }
}

export function buildJl1ProxyTileUrl(jl1Config: Jl1Config, serverConfigured: boolean): string | null {
  const hasClient = Boolean(jl1Config.mk && jl1Config.tk);
  if (!hasClient && !serverConfigured) return null;
  const params = new URLSearchParams();
  if (hasClient) {
    params.set('mk', jl1Config.mk);
    params.set('tk', jl1Config.tk);
    if (jl1Config.url) params.set('url', jl1Config.url);
  }
  const qs = params.toString();
  return qs ? `/api/tiles/jl1/{z}/{x}/{y}?${qs}` : '/api/tiles/jl1/{z}/{x}/{y}';
}

function lonToTileX(lon: number, z: number): number {
  return ((lon + 180) / 360) * (1 << z);
}

function latToTileY(lat: number, z: number): number {
  const clamped = Math.max(-85.05112878, Math.min(85.05112878, lat));
  const rad = (clamped * Math.PI) / 180;
  return ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) * 0.5) * (1 << z);
}

function chooseBrowserTileZoom(bounds: Bounds, maxPx: number, maxZoom = 18, maxTiles = 64) {
  const [w, s, e, n] = bounds;
  let best = { z: 1, x0: 0, x1: 0, y0: 0, y1: 0 };
  for (let z = 1; z <= maxZoom; z += 1) {
    const nTiles = 1 << z;
    const x0 = Math.max(0, Math.min(nTiles - 1, Math.floor(lonToTileX(w, z))));
    const x1 = Math.max(x0, Math.min(nTiles - 1, Math.floor(lonToTileX(e, z) - 1e-12)));
    const y0 = Math.max(0, Math.min(nTiles - 1, Math.floor(latToTileY(n, z))));
    const y1 = Math.max(y0, Math.min(nTiles - 1, Math.floor(latToTileY(s, z) - 1e-12)));
    const count = (x1 - x0 + 1) * (y1 - y0 + 1);
    if (count > maxTiles) return best;
    best = { z, x0, x1, y0, y1 };
    const pxW = (lonToTileX(e, z) - lonToTileX(w, z)) * 256;
    const pxH = (latToTileY(s, z) - latToTileY(n, z)) * 256;
    if (Math.max(pxW, pxH) >= maxPx * 1.05) return best;
  }
  return best;
}

function loadTileImage(url: string, signal?: AbortSignal): Promise<HTMLImageElement | null> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('The operation was aborted.', 'AbortError'));
      return;
    }
    const img = new Image();
    img.crossOrigin = 'anonymous';
    const onAbort = () => {
      img.src = '';
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
    img.onload = () => {
      signal?.removeEventListener('abort', onAbort);
      resolve(img);
    };
    img.onerror = () => {
      signal?.removeEventListener('abort', onAbort);
      resolve(null);
    };
    img.src = url;
  });
}

/**
 * Browser-side fallback for Esri World Imagery when the backend server IP is
 * blocked by Akamai (HTTP 403). Uses exact WGS84-to-Mercator row alignment so
 * the 3D texture matches the DEM with zero vertical shift.
 */
export async function stitchEsriInBrowser(
  bounds: Bounds,
  maxPx = 1024,
  signal?: AbortSignal,
): Promise<SatelliteData> {
  const [w, s, e, n] = bounds;
  const { width: gw, height: gh } = groundSize(bounds);
  const longest = Math.max(gw, gh, 1e-6);
  const outW = Math.max(16, Math.round((maxPx * gw) / longest));
  const outH = Math.max(16, Math.round((maxPx * gh) / longest));
  const { z, x0, x1, y0, y1 } = chooseBrowserTileZoom(bounds, maxPx, 18, 64);

  const mosaicW = (x1 - x0 + 1) * 256;
  const mosaicH = (y1 - y0 + 1) * 256;
  const mosaicCanvas = document.createElement('canvas');
  mosaicCanvas.width = mosaicW;
  mosaicCanvas.height = mosaicH;
  const mctx = mosaicCanvas.getContext('2d');
  if (!mctx) throw new Error('浏览器不支持 Canvas 2D');
  mctx.fillStyle = '#181c20';
  mctx.fillRect(0, 0, mosaicW, mosaicH);

  const tasks: { x: number; y: number }[] = [];
  for (let y = y0; y <= y1; y += 1) {
    for (let x = x0; x <= x1; x += 1) tasks.push({ x, y });
  }
  let loaded = 0;
  await Promise.all(
    tasks.map(async ({ x, y }) => {
      const url = `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`;
      const img = await loadTileImage(url, signal);
      if (img) {
        mctx.drawImage(img, (x - x0) * 256, (y - y0) * 256, 256, 256);
        loaded += 1;
      }
    }),
  );
  if (loaded === 0) {
    throw new Error('浏览器端 Esri 高清瓦片加载失败，请切换吉林一号或 Sentinel-2');
  }

  // Exact horizontal crop + row-by-row WGS84 -> Web Mercator alignment.
  const uLeft = Math.max(0, Math.min(mosaicW - 1, (lonToTileX(w, z) - x0) * 256));
  const uRight = Math.max(uLeft + 1, Math.min(mosaicW, (lonToTileX(e, z) - x0) * 256));
  const outCanvas = document.createElement('canvas');
  outCanvas.width = outW;
  outCanvas.height = outH;
  const octx = outCanvas.getContext('2d');
  if (!octx) throw new Error('浏览器不支持 Canvas 2D');

  const srcW = uRight - uLeft;
  for (let row = 0; row < outH; row += 1) {
    const latTop = n - (row / outH) * (n - s);
    const latBot = n - ((row + 1) / outH) * (n - s);
    const sy0 = Math.max(0, Math.min(mosaicH - 1, (latToTileY(latTop, z) - y0) * 256));
    const sy1 = Math.max(sy0 + 0.25, Math.min(mosaicH, (latToTileY(latBot, z) - y0) * 256));
    octx.drawImage(mosaicCanvas, uLeft, sy0, srcW, sy1 - sy0, 0, row, outW, 1);
  }

  const dataUrl = outCanvas.toDataURL('image/jpeg', 0.9);
  const base64 = dataUrl.split(',')[1] || '';
  if (!base64) throw new Error('Esri 瓦片编码失败');
  return {
    bounds,
    width: outW,
    height: outH,
    provider: 'esri',
    zoom: z,
    tileCount: loaded,
    sceneId: `ESRI_Z${z}_${loaded}T`,
    datetime: null,
    cloudCover: null,
    imageJpegBase64: base64,
    attribution: '影像: Esri World Imagery（浏览器直连拼图）',
  };
}
