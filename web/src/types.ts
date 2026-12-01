export type Bounds = [number, number, number, number];
export type ShapeMode = 'rect' | 'rect43' | 'circle' | 'hexagon';
export type ExportShape = 'rect' | 'circle' | 'hexagon';
export type WaterMode = 'auto' | 'osm' | 'ndwi' | 'none';
export type ExportFormat = '3mf' | 'stl' | 'glb' | 'glb-satellite';
export type TerrainViewMode = 'satellite' | 'terrain';

export interface PaletteDefinition {
  id: string;
  name: string;
  fractions: number[];
  terrain_colors: [string, string][];
  water_color: [string, string] | null;
  base_slot?: number;
}

export interface Preset {
  name: string;
  bounds: Bounds;
  subtitle?: string;
}

export interface PreviewData {
  bounds: Bounds;
  rows: number;
  cols: number;
  groundWidthM: number;
  groundHeightM: number;
  minElevM: number;
  maxElevM: number;
  demF32Base64: string;
  waterMaskU8Base64: string;
  waterModeUsed?: string;
  waterPixelCount?: number;
  waterLevels?: { name: string; kind: string; levelM: number | null }[] | number[] | Record<string, number>;
  warnings?: string[];
  attribution?: string;
}

export interface SatelliteData {
  bounds: Bounds;
  width: number;
  height: number;
  sceneId: string;
  datetime: string;
  cloudCover: number;
  imageJpegBase64: string;
  attribution: string;
}

export interface GeocodeResult {
  name: string;
  display_name: string;
  lon: number;
  lat: number;
  bbox?: Bounds;
}

export interface PreviewRequest {
  bounds: Bounds;
  cols: number;
  waterMode: WaterMode;
  includeDams: boolean;
  includeBuildings: boolean;
}

export interface PreviewJob {
  jobId: string;
  status: string;
  progress: number;
  stage?: string;
  message?: string;
  logs?: string[];
  result?: PreviewData;
  error?: string;
}

export interface Job {
  jobId: string;
  status: string;
  progress: number;
  stage?: string;
  message?: string;
  logs?: string[];
  meta?: Record<string, unknown>;
  palette?: unknown;
  downloadUrl?: string;
  filename?: string;
  bytes?: number;
  error?: string;
}

export interface PreviewOptions {
  zScale: number;
  paletteId: string;
  thresholdsM: number[];
  customColors: string[];
  contourInterval: 0 | 25 | 50 | 100;
  viewMode: TerrainViewMode;
  showWater: boolean;
  shapeMode: ShapeMode;
  modelSizeMm: number;
  baseMm: number;
}
