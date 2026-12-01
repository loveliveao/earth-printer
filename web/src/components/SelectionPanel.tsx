import { useEffect, useRef, useState } from 'react';
import { ChevronDown, Crosshair, Droplets, Info, LoaderCircle, MapPin, Mountain, Search, Sparkles, X } from 'lucide-react';
import MapSelector from './MapSelector';
import { geocode } from '../api';
import { groundSize, spanOf } from '../geo';
import type { Bounds, GeocodeResult, Preset, ShapeMode, WaterMode } from '../types';

interface Props {
  bounds: Bounds;
  presets: Preset[];
  shapeMode: ShapeMode;
  spanKm: number;
  waterMode: WaterMode;
  locationName: string;
  focusNonce: number;
  loading: boolean;
  onBoundsChange: (bounds: Bounds) => void;
  onShapeChange: (shape: ShapeMode) => void;
  onSpanChange: (span: number) => void;
  onCenterChange: (lon: number, lat: number) => void;
  onWaterModeChange: (mode: WaterMode) => void;
  onLocation: (name: string, lon: number, lat: number, bbox?: Bounds) => void;
  onMapClose: () => void;
  onGenerate: () => void;
}

const waterCopy: Record<WaterMode, string> = {
  auto: '优先结合 Sentinel-2 NDWI 与 OSM 河湖，兼顾水库细节与提取速度。',
  osm: '仅读取 OSM 矢量河湖轮廓，全球范围通常数秒完成。',
  ndwi: '仅使用 Sentinel-2 光谱水体，受云层与影像日期影响，约 5–15 秒。',
  none: '不提取水体，使用原始地形高程，生成最快。',
};

export default function SelectionPanel(props: Props) {
  const { bounds, presets, shapeMode, spanKm, waterMode, loading } = props;
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchError, setSearchError] = useState('');
  const abortRef = useRef<AbortController | null>(null);
  const size = groundSize(bounds);
  const shortSide = Math.min(size.width, size.height);
  const hexRadius = Math.min(size.width / Math.sqrt(3), size.height / 2);
  const area = shapeMode === 'circle'
    ? Math.PI * (shortSide / 2) ** 2
    : shapeMode === 'hexagon'
      ? (3 * Math.sqrt(3) / 2) * hexRadius ** 2
      : size.width * size.height;
  const centerLon = (bounds[0] + bounds[2]) / 2;
  const centerLat = (bounds[1] + bounds[3]) / 2;

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults([]);
      setSearching(false);
      setSearchError('');
      return;
    }
    setSearching(true);
    const timer = window.setTimeout(async () => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      try {
        const data = await geocode(query.trim(), controller.signal);
        setResults(data);
        setSearchOpen(true);
        setSearchError(data.length ? '' : '没有找到匹配地点');
      } catch (error) {
        if ((error as Error).name !== 'AbortError') setSearchError('搜索暂不可用，请稍后重试');
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 420);
    return () => window.clearTimeout(timer);
  }, [query]);

  const chooseResult = (result: GeocodeResult) => {
    props.onLocation(result.name, Number(result.lon), Number(result.lat), result.bbox);
    setQuery(result.name);
    setSearchOpen(false);
  };

  const useCurrentLocation = () => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((position) => {
      props.onLocation('我的位置', position.coords.longitude, position.coords.latitude);
    });
  };

  return (
    <aside className="side-panel selection-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">01 · EXPLORE</span><h2>选择一片山河</h2></div>
        <span className="step-indicator">1 / 3</span>
      </div>

      <section className="panel-section preset-section">
        <div className="section-label"><span>灵感地点</span><span className="muted-small">快速抵达</span></div>
        <div className="preset-pills">
          {presets.slice(0, 6).map((preset) => {
            const active = preset.bounds.every((v, idx) => Math.abs(bounds[idx] - v) < 0.0001);
            return <button key={preset.name} className={active ? 'active' : ''} onClick={() => {
              const [w, s, e, n] = preset.bounds;
              props.onLocation(preset.name, (w + e) / 2, (s + n) / 2, preset.bounds);
            }}><MapPin size={12} />{preset.name}</button>;
          })}
        </div>
        <div className="search-wrap">
          <Search size={16} className="search-icon" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onFocus={() => results.length && setSearchOpen(true)}
            onKeyDown={(event) => { if (event.key === 'Escape') setSearchOpen(false); }}
            placeholder="搜索城市、湖泊或山峰…"
            aria-label="搜索地点"
          />
          {searching ? <LoaderCircle size={15} className="spin search-tail" /> : query ? (
            <button className="icon-button search-tail" onClick={() => { setQuery(''); setSearchOpen(false); }} aria-label="清空搜索"><X size={14} /></button>
          ) : <button className="icon-button search-tail" onClick={useCurrentLocation} title="使用当前位置"><Crosshair size={15} /></button>}
          {searchOpen && (results.length > 0 || searchError) && (
            <div className="search-results floating-card">
              {results.map((result, index) => (
                <button key={`${result.lon}-${result.lat}-${index}`} onClick={() => chooseResult(result)}>
                  <span className="result-pin"><MapPin size={15} /></span>
                  <span><strong>{result.name}</strong><small>{result.display_name}</small></span>
                </button>
              ))}
              {searchError && <div className="search-empty">{searchError}</div>}
            </div>
          )}
        </div>
      </section>

      <section className="panel-section map-section">
        <div className="section-label"><span>框选地形范围</span><span className="map-coordinate">{Math.abs(centerLat).toFixed(3)}°{centerLat >= 0 ? 'N' : 'S'}&nbsp; {Math.abs(centerLon).toFixed(3)}°{centerLon >= 0 ? 'E' : 'W'}</span></div>
        <MapSelector bounds={bounds} shapeMode={shapeMode} focusNonce={props.focusNonce} onBoundsChange={props.onBoundsChange} onShapeChange={props.onShapeChange} onClose={props.onMapClose} />
        <div className="coverage-row">
          <div><small>实际覆盖</small><strong>{(size.width / 1000).toFixed(2)} <i>×</i> {(size.height / 1000).toFixed(2)} <em>km</em></strong></div>
          <div><small>选区面积</small><strong>{(area / 1e6).toFixed(1)} <em>km²</em></strong></div>
        </div>
        <div className="center-fields">
          <label>中心经度<input aria-label="中心经度" type="number" min="-180" max="180" step="0.001" value={Number(((bounds[0] + bounds[2]) / 2).toFixed(4))} onChange={(event) => props.onCenterChange(Number(event.target.value), (bounds[1] + bounds[3]) / 2)} /></label>
          <label>中心纬度<input aria-label="中心纬度" type="number" min="-85" max="85" step="0.001" value={Number(((bounds[1] + bounds[3]) / 2).toFixed(4))} onChange={(event) => props.onCenterChange((bounds[0] + bounds[2]) / 2, Number(event.target.value))} /></label>
        </div>
        <div className="span-control">
          <div className="range-label"><label htmlFor="span-range">选区跨度</label><output>{spanOf(bounds).toFixed(1)} <small>km</small></output></div>
          <input id="span-range" type="range" min="2" max="28" step="0.1" value={spanKm} onChange={(event) => props.onSpanChange(Number(event.target.value))} />
          <div className="range-extents"><span>2 km · 细节</span><span>28 km · 壮阔</span></div>
        </div>
      </section>

      <section className="panel-section water-section">
        <div className="section-label">
          <span><Droplets size={14} />水体提取</span>
          <span className="tooltip-trigger" tabIndex={0}><Info size={14} /><span className="tooltip">OSM 速度最快；NDWI 通过卫星光谱补充缺失水面，但受云层与影像日期影响。</span></span>
        </div>
        <div className="select-wrap">
          <select value={waterMode} onChange={(event) => props.onWaterModeChange(event.target.value as WaterMode)}>
            <option value="auto">智能水体（NDWI 卫星 + OSM，推荐）</option>
            <option value="ndwi">仅 Sentinel-2 NDWI 卫星水体</option>
            <option value="osm">仅 OSM 矢量河湖</option>
            <option value="none">关闭水体</option>
          </select>
          <ChevronDown size={15} />
        </div>
        <p className="field-help">{waterCopy[waterMode]}</p>
      </section>

      <div className="generate-wrap">
        <button className="primary-button generate-button" onClick={props.onGenerate} disabled={loading}>
          {loading ? <LoaderCircle size={18} className="spin" /> : <Sparkles size={18} />}
          <span>{loading ? '正在雕琢地形…' : '生成 3D 地形预览'}</span>
          {!loading && <Mountain size={17} className="button-tail" />}
        </button>
        <p><span className="tiny-dot" />当前地点 · {props.locationName}</p>
      </div>
    </aside>
  );
}
