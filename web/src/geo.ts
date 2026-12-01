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
