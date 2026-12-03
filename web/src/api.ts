import type {
  BaseRingOptions,
  Bounds,
  GeocodeResult,
  Jl1Config,
  Job,
  PaletteDefinition,
  Preset,
  PreviewData,
  PreviewJob,
  PreviewRequest,
  ReverseGeocodeResult,
  SatelliteData,
  SatelliteProvider,
  SatelliteProviderInfo,
  WaterValidationSummary,
} from './types';
import { DEFAULT_SATELLITE_PROVIDERS } from './satellite';

export const DEFAULT_BOUNDS: Bounds = [124.643, 40.383, 124.712, 40.432];

export const DEFAULT_BASE_RING: BaseRingOptions = {
  enabled: false,
  widthMm: 10,
  heightMm: 5,
  textHeightMm: 0.6,
  style: 'raised',
  showCoords: true,
  showScale: true,
  showSouth: true,
  customLabel: '',
  ringColor: '#2B3138',
  textColor: '#E6ECEA',
};

export const DEFAULT_PRESETS: Preset[] = [
  { name: '蒲石河', subtitle: '辽宁 · 丹东', bounds: DEFAULT_BOUNDS },
  { name: '长白山天池', subtitle: '吉林 · 安图', bounds: [128.035, 41.965, 128.105, 42.035] },
  { name: '千岛湖', subtitle: '浙江 · 淳安', bounds: [118.91, 29.48, 119.04, 29.60] },
  { name: '贡嘎山', subtitle: '四川 · 甘孜', bounds: [101.78, 29.48, 101.99, 29.69] },
];

export const DEFAULT_PALETTES: PaletteDefinition[] = [
  { id: 'clean-3', name: '净版三色', fractions: [0.64], terrain_colors: [['Terrain_Main', '#4E545A'], ['Terrain_High', '#C9CDD1']], water_color: ['Water', '#2F76B5'] },
  { id: 'classic-4', name: '经典四色', fractions: [0.18, 0.65], terrain_colors: [['Terrain_Low', '#1A1A1A'], ['Terrain_Mid', '#4E545A'], ['Terrain_High', '#C9CDD1']], water_color: ['Water', '#2F76B5'] },
  { id: 'alpine-4', name: '雪山四色', fractions: [0.35, 0.72], terrain_colors: [['Forest_Low', '#2F4F3E'], ['Rock_Mid', '#6B7278'], ['Snow_High', '#EEF2F5']], water_color: ['Water', '#2F76B5'] },
  { id: 'lush-4', name: '青山绿水', fractions: [0.35, 0.72], terrain_colors: [['Lush_Low', '#2E6F40'], ['Lush_Mid', '#4D8B55'], ['Lush_High', '#B8C0C6']], water_color: ['Water', '#2B82C9'] },
  { id: 'natural-4', name: '自然山河', fractions: [0.28, 0.62, 0.85], terrain_colors: [['Natural_Low', '#2D5A36'], ['Natural_Forest', '#6B8E4E'], ['Natural_Rock', '#9E8264'], ['Natural_High', '#EEF2F5']], water_color: ['Water', '#2B82C9'] },
  { id: 'desert-4', name: '雅丹暖色', fractions: [0.32, 0.70], terrain_colors: [['Canyon_Low', '#5C3D2E'], ['Sand_Mid', '#B88B58'], ['Ridge_High', '#E6D5B8']], water_color: ['Water', '#2F76B5'] },
  { id: 'mono', name: '单色素模', fractions: [], terrain_colors: [['Terrain_Mono', '#D5D9DE']], water_color: null },
];

class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const body = await response.json() as { detail?: string; error?: string; message?: string };
      detail = body.detail || body.error || body.message || detail;
    } catch { /* Keep the HTTP status when the body is not JSON. */ }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

function normalizePresets(value: unknown): Preset[] {
  if (!value) return DEFAULT_PRESETS;
  const entries: unknown[] = Array.isArray(value)
    ? value
    : typeof value === 'object'
      ? Object.entries(value).map(([name, bounds]) => ({ name, bounds }))
      : [];
  const result = entries.flatMap((item): Preset[] => {
    if (!item || typeof item !== 'object') return [];
    const raw = item as Record<string, unknown>;
    const bounds = (raw.bounds || raw.bbox) as unknown;
    if (!Array.isArray(bounds) || bounds.length !== 4 || !bounds.every((v) => typeof v === 'number')) return [];
    return [{ name: String(raw.name || raw.title || '未命名'), subtitle: raw.subtitle ? String(raw.subtitle) : undefined, bounds: bounds as Bounds }];
  });
  return result.length ? result : DEFAULT_PRESETS;
}

function normalizePalettes(value: unknown): PaletteDefinition[] {
  if (!value) return DEFAULT_PALETTES;
  const entries: unknown[] = Array.isArray(value)
    ? value
    : typeof value === 'object'
      ? Object.entries(value).map(([id, definition]) => ({ id, ...(definition as object) }))
      : [];
  const result = entries.flatMap((item): PaletteDefinition[] => {
    if (!item || typeof item !== 'object') return [];
    const raw = item as Record<string, unknown>;
    const id = String(raw.id || 'clean-3');
    const fallback = DEFAULT_PALETTES.find((palette) => palette.id === id);
    const sourceColors = (raw.terrain_colors || raw.terrainColors) as unknown;
    if (!Array.isArray(sourceColors)) return [];
    const terrainColors = sourceColors.flatMap((color): [string, string][] => {
      if (Array.isArray(color) && color.length >= 2) return [[String(color[0]), String(color[1])]];
      if (color && typeof color === 'object') {
        const entry = color as Record<string, unknown>;
        if (entry.hex) return [[String(entry.name || 'Terrain'), String(entry.hex)]];
      }
      return [];
    });
    if (!terrainColors.length) return [];
    const rawWater = (raw.water_color || raw.waterColor) as [string, string] | { name?: unknown; hex?: unknown } | null | undefined;
    const water = Array.isArray(rawWater)
      ? [String(rawWater[0]), String(rawWater[1])] as [string, string]
      : rawWater && typeof rawWater === 'object' && rawWater.hex
        ? [String(rawWater.name || 'Water'), String(rawWater.hex)] as [string, string]
        : null;
    return [{
      id,
      name: String(raw.name || id || '自定义'),
      fractions: Array.isArray(raw.fractions) ? raw.fractions.map(Number) : fallback?.fractions || terrainColors.slice(1).map((_, index) => (index + 1) / terrainColors.length),
      terrain_colors: terrainColors,
      water_color: water,
      base_slot: Number(raw.base_slot ?? raw.baseSlot ?? 0),
    }];
  });
  const merged = [...result];
  for (const fallback of DEFAULT_PALETTES) {
    if (!merged.some((palette) => palette.id === fallback.id)) merged.push(fallback);
  }
  return merged.length ? merged : DEFAULT_PALETTES;
}

function normalizeSatelliteProviders(value: unknown): SatelliteProviderInfo[] {
  if (!Array.isArray(value) || value.length === 0) return DEFAULT_SATELLITE_PROVIDERS;
  const byId = new Map<SatelliteProvider, Record<string, unknown>>();
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const raw = item as Record<string, unknown>;
    const id = String(raw.id || '') as SatelliteProvider;
    if (id === 'esri' || id === 'sentinel2' || id === 'jl1') {
      byId.set(id, raw);
    }
  }
  if (byId.size === 0) return DEFAULT_SATELLITE_PROVIDERS;
  return DEFAULT_SATELLITE_PROVIDERS.map((fallback) => {
    const raw = byId.get(fallback.id);
    if (!raw) return fallback;
    return {
      id: fallback.id,
      name: String(raw.name || fallback.name),
      label: String(raw.label || fallback.label),
      resolution: String(raw.resolution || fallback.resolution),
      requiresKey: typeof raw.requiresKey === 'boolean' ? raw.requiresKey : fallback.requiresKey,
      configured: typeof raw.configured === 'boolean' ? raw.configured : fallback.configured,
      attribution: String(raw.attribution || fallback.attribution),
      description: String(raw.description || fallback.description),
    };
  });
}

export async function getHealth() {
  const data = await request<{ ok: boolean; palettes: unknown; presets: unknown; satelliteProviders?: unknown }>('/api/health');
  return {
    ok: data.ok,
    palettes: normalizePalettes(data.palettes),
    presets: normalizePresets(data.presets),
    satelliteProviders: normalizeSatelliteProviders(data.satelliteProviders),
  };
}

export async function geocode(query: string, signal?: AbortSignal): Promise<GeocodeResult[]> {
  const data = await request<{ results: Record<string, unknown>[] }>(`/api/geocode?q=${encodeURIComponent(query)}&limit=6`, { signal });
  return (data.results || []).map((result) => {
    const rawBox = (result.bbox || result.boundingBox) as number[] | undefined;
    const bounds = rawBox?.length === 4
      // Nominatim returns [south, north, west, east]; the API contract uses [w, s, e, n].
      ? (result.boundingBox ? [rawBox[2], rawBox[0], rawBox[3], rawBox[1]] : rawBox) as Bounds
      : undefined;
    return {
      name: String(result.name || result.displayName || result.display_name || query),
      display_name: String(result.display_name || result.displayName || result.name || ''),
      lon: Number(result.lon),
      lat: Number(result.lat),
      bbox: bounds,
    };
  });
}

export async function reverseGeocode(lon: number, lat: number, signal?: AbortSignal): Promise<ReverseGeocodeResult | null> {
  try {
    const data = await request<{
      lon?: number;
      lat?: number;
      name?: string | null;
      displayName?: string | null;
      display_name?: string | null;
    }>(`/api/reverse-geocode?lon=${encodeURIComponent(lon)}&lat=${encodeURIComponent(lat)}`, { signal });
    const name = typeof data.name === 'string' && data.name.trim() ? data.name.trim() : null;
    const displayRaw = data.displayName ?? data.display_name;
    const displayName = typeof displayRaw === 'string' && displayRaw.trim() ? displayRaw.trim() : null;
    return {
      lon: typeof data.lon === 'number' ? data.lon : lon,
      lat: typeof data.lat === 'number' ? data.lat : lat,
      name,
      displayName,
    };
  } catch {
    return null;
  }
}

export function postPreview(body: PreviewRequest, signal?: AbortSignal) {
  return request<PreviewData>('/api/preview', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  });
}

export function postPreviewJob(body: PreviewRequest, signal?: AbortSignal) {
  return request<PreviewJob>('/api/preview/jobs', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  });
}

export function getPreviewJob(jobId: string, signal?: AbortSignal) {
  return request<PreviewJob>(`/api/jobs/${encodeURIComponent(jobId)}`, { signal });
}

const completeStatuses = ['done', 'complete', 'completed', 'success', 'succeeded', 'finished'];
const failedStatuses = ['error', 'failed', 'failure', 'cancelled', 'canceled'];

function waitForPoll(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('The operation was aborted.', 'AbortError'));
      return;
    }
    const cleanup = () => signal?.removeEventListener('abort', abort);
    const timer = window.setTimeout(() => { cleanup(); resolve(); }, ms);
    const abort = () => {
      window.clearTimeout(timer);
      cleanup();
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    };
    signal?.addEventListener('abort', abort, { once: true });
  });
}

export async function previewWithProgress(
  body: PreviewRequest,
  signal: AbortSignal | undefined,
  onProgress: (job: PreviewJob) => void,
): Promise<PreviewData> {
  let current: PreviewJob;
  try {
    current = await postPreviewJob(body, signal);
  } catch (reason) {
    if (!(reason instanceof ApiError) || (reason.status !== 404 && reason.status !== 405)) throw reason;
    onProgress({
      jobId: 'legacy-preview', status: 'running', progress: 0,
      stage: '同步生成地形预览',
      message: '当前后端未启用异步任务，正在使用兼容模式…',
      logs: ['[客户端] /api/preview/jobs 不可用，已切换 POST /api/preview'],
    });
    const result = await postPreview(body, signal);
    onProgress({
      jobId: 'legacy-preview', status: 'done', progress: 100,
      stage: '地形预览完成', message: '高程与水体数据接收完成。',
      logs: ['[客户端] 使用兼容模式完成地形预览'], result,
    });
    return result;
  }

  // Poll only after the previous response arrives, avoiding overlapping requests
  // when a backend stage takes longer than the polling interval.
  for (let attempt = 0; attempt <= 1200; attempt += 1) {
    if (signal?.aborted) throw new DOMException('The operation was aborted.', 'AbortError');
    onProgress(current);
    const status = current.status.toLowerCase();
    if (completeStatuses.includes(status)) {
      if (!current.result) throw new Error(current.error || '预览任务已完成，但响应中缺少地形数据');
      return current.result;
    }
    if (failedStatuses.includes(status)) throw new Error(current.error || current.message || '地形预览任务失败');
    if (attempt === 1200) break;
    await waitForPoll(750, signal);
    current = await getPreviewJob(current.jobId, signal);
  }
  throw new Error('预览等待超时，请稍后重试');
}

export function postSatellite(
  bounds: Bounds,
  maxPx: number,
  options?: {
    provider?: SatelliteProvider;
    jl1?: Jl1Config;
    signal?: AbortSignal;
  },
) {
  const provider = options?.provider || 'sentinel2';
  const payload: Record<string, unknown> = { bounds, maxPx, provider };
  if (provider === 'jl1' && options?.jl1) {
    if (options.jl1.mk) payload.jl1Mk = options.jl1.mk;
    if (options.jl1.tk) payload.jl1Tk = options.jl1.tk;
    if (options.jl1.url) payload.jl1Url = options.jl1.url;
  }
  return request<SatelliteData>('/api/satellite', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal: options?.signal,
  });
}

export function postExport(body: Record<string, unknown>) {
  return request<{ jobId: string; status: string }>('/api/export', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
}

export async function getJob(jobId: string): Promise<Job> {
  const raw = await request<Job & {
    result?: {
      downloadUrl?: string;
      fileName?: string;
      fileSize?: number;
      meta?: Record<string, unknown>;
      palette?: unknown;
      waterValidation?: WaterValidationSummary;
    };
  }>(`/api/jobs/${encodeURIComponent(jobId)}`);
  const meta = raw.meta || raw.result?.meta;
  const waterValidation =
    raw.waterValidation ||
    raw.result?.waterValidation ||
    (meta?.water_validation as WaterValidationSummary | undefined);
  return {
    ...raw,
    downloadUrl: raw.downloadUrl || raw.result?.downloadUrl,
    filename: raw.filename || raw.result?.fileName,
    bytes: raw.bytes ?? raw.result?.fileSize,
    meta,
    palette: raw.palette || raw.result?.palette,
    waterValidation,
  };
}

export function decodeBase64(base64: string): ArrayBuffer {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}
