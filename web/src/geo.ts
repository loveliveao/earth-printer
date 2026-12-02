import type { Bounds, ShapeMode } from './types';

export const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

export function groundSize(bounds: Bounds) {
  const [west, south, east, north] = bounds;
  const width = (east - west) * 111320 * Math.cos(((south + north) / 2) * Math.PI / 180);
  const height = (north - south) * 110574;
  return { width: Math.abs(width), height: Math.abs(height) };
}

export function shapeAspect(shape: ShapeMode) {
  if (shape === 'rect43') return 4 / 3;
  // Pointy-top regular hexagon: width / height = sqrt(3) / 2, matching TerrainEngine & engine.py.
  if (shape === 'hexagon') return Math.sqrt(3) / 2;
  return 1;
}

export function boundsAround(lon: number, lat: number, spanKm: number, shape: ShapeMode): Bounds {
  const aspect = shapeAspect(shape);
  const widthM = spanKm * 1000 * (aspect >= 1 ? aspect : 1);
  const heightM = spanKm * 1000 / (aspect >= 1 ? 1 : aspect);
  const dLon = widthM / (111320 * Math.max(0.08, Math.cos(lat * Math.PI / 180)));
  const dLat = heightM / 110574;
  return [lon - dLon / 2, lat - dLat / 2, lon + dLon / 2, lat + dLat / 2];
}

export function centerOf(bounds: Bounds): [number, number] {
  return [(bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2];
}

export function spanOf(bounds: Bounds) {
  const size = groundSize(bounds);
  return clamp(Math.min(size.width, size.height) / 1000, 2, 28);
}

export function exportShape(shape: ShapeMode) {
  return shape === 'circle' ? 'circle' : shape === 'hexagon' ? 'hexagon' : 'rect';
}

export function formatNumber(value: number, digits = 0) {
  return value.toLocaleString('zh-CN', { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatBytes(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function formatCoordinateName(lon: number, lat: number): string {
  const latStr = `${Math.abs(lat).toFixed(4)}°${lat >= 0 ? 'N' : 'S'}`;
  const lonStr = `${Math.abs(lon).toFixed(4)}°${lon >= 0 ? 'E' : 'W'}`;
  return `${latStr}, ${lonStr}`;
}

export interface ParsedCoordinateInput {
  lon: number;
  lat: number;
  spanKm?: number;
  ambiguous?: boolean;
}

export function parseCoordinateInput(raw: string): ParsedCoordinateInput | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  // Normalize delimiters, degree symbols, and optional trailing km unit.
  let normalized = trimmed
    .replace(/[,，、；;]/g, ' ')
    .replace(/度/g, '°')
    .replace(/(\d)\s*(?:km\b|公里)/gi, '$1km');

  let spanKm: number | undefined;
  const spanMatch = normalized.match(/(?:^|\s)(\d+(?:\.\d+)?)km(?:\s|$)/i);
  if (spanMatch) {
    const parsedSpan = Number(spanMatch[1]);
    if (Number.isFinite(parsedSpan) && parsedSpan > 0) {
      spanKm = clamp(parsedSpan, 2, 28);
    }
    normalized = normalized.replace(spanMatch[0], ' ').trim();
  }

  // Extract signed numbers with optional trailing N/S/E/W or leading N/S/E/W.
  const tokenRegex = /([NSEW])?\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSEW])?/gi;
  const tokens: { value: number; hemi?: 'N' | 'S' | 'E' | 'W' }[] = [];
  let match: RegExpExecArray | null;
  let consumed = '';
  while ((match = tokenRegex.exec(normalized)) !== null) {
    const value = Number(match[2]);
    if (!Number.isFinite(value)) return null;
    const hemiRaw = (match[3] || match[1] || '').toUpperCase();
    const hemi = (hemiRaw === 'N' || hemiRaw === 'S' || hemiRaw === 'E' || hemiRaw === 'W') ? hemiRaw : undefined;
    tokens.push({ value, hemi });
    consumed += `${match[0]} `;
  }

  if (tokens.length < 2 || tokens.length > 3) return null;
  // Ensure there is no unrelated text (e.g. street names with house numbers).
  const leftover = normalized.replace(tokenRegex, '').replace(/[\s,°]+/g, '');
  if (leftover.length > 0 || !consumed.trim()) return null;

  if (tokens.length === 3) {
    if (spanKm !== undefined) return null;
    const third = tokens[2];
    if (third.hemi || !Number.isFinite(third.value) || third.value <= 0) return null;
    spanKm = clamp(third.value, 2, 28);
  }

  const [a, b] = tokens;
  let lon: number;
  let lat: number;
  let ambiguous = false;

  if (a.hemi || b.hemi) {
    const firstIsLat = a.hemi === 'N' || a.hemi === 'S' || b.hemi === 'E' || b.hemi === 'W';
    const firstIsLon = a.hemi === 'E' || a.hemi === 'W' || b.hemi === 'N' || b.hemi === 'S';
    if (firstIsLat && firstIsLon) return null;
    if (firstIsLat) {
      lat = a.hemi === 'S' ? -Math.abs(a.value) : a.hemi === 'N' ? Math.abs(a.value) : a.value;
      lon = b.hemi === 'W' ? -Math.abs(b.value) : b.hemi === 'E' ? Math.abs(b.value) : b.value;
    } else {
      lon = a.hemi === 'W' ? -Math.abs(a.value) : a.hemi === 'E' ? Math.abs(a.value) : a.value;
      lat = b.hemi === 'S' ? -Math.abs(b.value) : b.hemi === 'N' ? Math.abs(b.value) : b.value;
    }
  } else if (Math.abs(a.value) > 90 && Math.abs(b.value) <= 90) {
    lon = a.value;
    lat = b.value;
  } else if (Math.abs(a.value) <= 90 && Math.abs(b.value) > 90) {
    lat = a.value;
    lon = b.value;
  } else {
    lon = a.value;
    lat = b.value;
    ambiguous = true;
  }

  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;
  if (Math.abs(lon) > 180 || Math.abs(lat) > 90) return null;

  return {
    lon,
    lat: clamp(lat, -85, 85),
    ...(spanKm !== undefined ? { spanKm } : {}),
    ...(ambiguous ? { ambiguous: true } : {}),
  };
}
