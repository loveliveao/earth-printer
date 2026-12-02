import type { Bounds, ShapeMode } from './types';

export const STORAGE_KEY = 'georelief.favorites.v1';

export interface FavoritePlace {
  id: string;
  name: string;
  bounds: Bounds;
  shapeMode: ShapeMode;
  spanKm: number;
  center: [number, number];
  createdAt: number;
}

const VALID_SHAPES: ShapeMode[] = ['rect', 'rect43', 'circle', 'hexagon'];

function isValidFavorite(value: unknown): value is FavoritePlace {
  if (!value || typeof value !== 'object') return false;
  const item = value as Record<string, unknown>;
  if (typeof item.id !== 'string' || !item.id.trim()) return false;
  if (typeof item.name !== 'string' || !item.name.trim()) return false;
  if (!Array.isArray(item.bounds) || item.bounds.length !== 4) return false;
  if (!item.bounds.every((v) => typeof v === 'number' && Number.isFinite(v))) return false;
  if (typeof item.shapeMode !== 'string' || !VALID_SHAPES.includes(item.shapeMode as ShapeMode)) return false;
  if (typeof item.spanKm !== 'number' || !Number.isFinite(item.spanKm) || item.spanKm <= 0) return false;
  if (!Array.isArray(item.center) || item.center.length !== 2) return false;
  if (!item.center.every((v) => typeof v === 'number' && Number.isFinite(v))) return false;
  if (typeof item.createdAt !== 'number' || !Number.isFinite(item.createdAt)) return false;
  return true;
}

export function loadFavorites(): FavoritePlace[] {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return [];
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isValidFavorite);
  } catch {
    return [];
  }
}

export function saveFavorites(list: FavoritePlace[]): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
  } catch {
    // Ignore quota or storage unavailability errors.
  }
}

export function addFavorite(list: FavoritePlace[], item: FavoritePlace): FavoritePlace[] {
  const filtered = list.filter((existing) => existing.id !== item.id);
  const next = [item, ...filtered];
  saveFavorites(next);
  return next;
}

export function removeFavorite(list: FavoritePlace[], id: string): FavoritePlace[] {
  const next = list.filter((item) => item.id !== id);
  saveFavorites(next);
  return next;
}
