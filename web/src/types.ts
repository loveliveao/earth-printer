export type Bounds = [number, number, number, number];
export type ShapeMode = 'rect' | 'rect43' | 'circle' | 'hexagon';
export type ExportShape = 'rect' | 'circle' | 'hexagon';
export type WaterMode = 'auto' | 'osm' | 'ndwi' | 'none';
export type ExportFormat = '3mf' | 'stl' | 'glb' | 'glb-satellite';
export type TerrainViewMode = 'satellite' | 'terrain';
export type SatelliteProvider = 'jl1' | 'esri' | 'sentinel2';
export type BaseRingStyle = 'raised' | 'engraved' | 'flat';

export interface Jl1Config {
  mk: string;
  tk: string;
  url?: string;
}

export interface SatelliteProviderInfo {
  id: SatelliteProvider;
  name: string;
  label: string;
  resolution: string;
  requiresKey: boolean;
  configured: boolean;
  attribution: string;
  description: string;
}

export interface BaseRingOptions {
  enabled: boolean;
  widthMm: number;       // 6..24, default 10
  heightMm: number;      // 2..15, default 5
  textHeightMm: number;  // 0.3..1.5, default 0.6
  style: BaseRingStyle;  // default 'raised'
  showCoords: boolean;   // default true
  showScale: boolean;    // default true
  showSouth: boolean;    // default true
  customLabel: string;   // optional max 24 chars, default ''
  ringColor: string;     // default '#2B3138'
  textColor: string;     // default '#E6ECEA'
}

export interface WaterValidationBody {
  name?: string;
  kind?: string;
  faceCount?: number;
  maxTriZSpanMm?: number;
  bodyZSpanMm?: number;
  maxElevDeviationM?: number;
  isHorizontal: boolean;
}

export interface WaterValidationSummary {
  checked: boolean;
  passed: boolean;
  flatWaterCount: number;
  flatFaceCount?: number;
  maxTriZSpanMm?: number;
  maxBodyZSpanMm?: number;
  maxElevDeviationM?: number;
  toleranceMm?: number;
  bodies?: WaterValidationBody[];
}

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
  waterValidation?: WaterValidationSummary;
  warnings?: string[];
  attribution?: string;
}

export interface SatelliteData {
  bounds: Bounds;
  width: number;
  height: number;
  provider?: SatelliteProvider;
  zoom?: number | null;
  tileCount?: number | null;
  sceneId: string;
  datetime: string | null;
  cloudCover: number | null;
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

export interface ReverseGeocodeResult {
  lon: number;
  lat: number;
  name: string | null;
  displayName: string | null;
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
  waterValidation?: WaterValidationSummary;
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
  baseRing: BaseRingOptions;
}
