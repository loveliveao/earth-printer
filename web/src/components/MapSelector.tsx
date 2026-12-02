import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Map as MapLibreMap, NavigationControl, setWorkerUrl, type StyleSpecification } from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { Box, Check, Circle, Hexagon, Layers, Maximize2, Move, Ratio, Satellite, X } from 'lucide-react';
import { shapeAspect } from '../geo';
import type { Bounds, ShapeMode } from '../types';

setWorkerUrl(maplibreWorkerUrl);

interface Frame { cx: number; cy: number; w: number; h: number }
interface Interaction { x: number; y: number; frame: Frame; handle: string | null }

interface Props {
  bounds: Bounds;
  shapeMode: ShapeMode;
  focusNonce: number;
  jl1TileUrl?: string | null;
  onBoundsChange: (bounds: Bounds) => void;
  onShapeChange: (shape: ShapeMode) => void;
  modal?: boolean;
  onClose?: () => void;
}

type MapBasemap = 'osm' | 'satellite' | 'jl1';

const shapes: { id: ShapeMode; label: string; icon: typeof Box }[] = [
  { id: 'rect', label: '1:1', icon: Box },
  { id: 'rect43', label: '4:3', icon: Ratio },
  { id: 'circle', label: '圆形', icon: Circle },
  { id: 'hexagon', label: '六边形', icon: Hexagon },
];

function mapStyle(source: MapBasemap, jl1TileUrl?: string | null): StyleSpecification {
  const isJl1 = source === 'jl1' && Boolean(jl1TileUrl);
  const satellite = source === 'satellite' || isJl1;
  const tileUrl = isJl1
    ? `${window.location.origin}${jl1TileUrl}`
    : source === 'satellite'
      ? 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'
      : 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  return {
    version: 8,
    sources: {
      base: {
        type: 'raster',
        tiles: [tileUrl],
        tileSize: 256,
        maxzoom: isJl1 ? 18 : 19,
        attribution: isJl1
          ? '© 吉林一号 长光卫星'
          : source === 'satellite'
            ? 'Esri World Imagery'
            : '© OpenStreetMap contributors',
      },
    },
    layers: [{ id: 'base', type: 'raster', source: 'base', paint: { 'raster-saturation': satellite ? -0.12 : -0.65, 'raster-brightness-max': satellite ? 0.92 : 0.82 } }],
  };
}

export default function MapSelector({ bounds, shapeMode, focusNonce, jl1TileUrl, onBoundsChange, onShapeChange, modal = false, onClose }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const interactionRef = useRef<Interaction | null>(null);
  const frameRef = useRef<Frame>({ cx: 160, cy: 140, w: 180, h: 180 });
  const boundsRef = useRef(bounds);
  const [ready, setReady] = useState(false);
  const [source, setSource] = useState<MapBasemap>('osm');
  const [frame, setFrameState] = useState<Frame>(frameRef.current);
  const [dragging, setDragging] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const setFrame = useCallback((next: Frame) => {
    frameRef.current = next;
    setFrameState(next);
  }, []);

  const syncFrame = useCallback(() => {
    const map = mapRef.current;
    if (interactionRef.current || !map || !containerRef.current) return;
    const current = boundsRef.current;
    const nw = map.project([current[0], current[3]]);
    const se = map.project([current[2], current[1]]);
    const next = { cx: (nw.x + se.x) / 2, cy: (nw.y + se.y) / 2, w: Math.abs(se.x - nw.x), h: Math.abs(se.y - nw.y) };
    if ([next.cx, next.cy, next.w, next.h].every(Number.isFinite) && next.w > 0 && next.h > 0) setFrame(next);
  }, [setFrame]);

  const closeExpanded = useCallback(() => {
    setExpanded(false);
    onClose?.();
  }, [onClose]);

  useEffect(() => {
    if (!expanded) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeExpanded();
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [expanded, closeExpanded]);

  useEffect(() => {
    boundsRef.current = bounds;
    syncFrame();
  }, [bounds, ready, syncFrame]);

  useEffect(() => {
    if (!containerRef.current) return;
    const map = new MapLibreMap({
      container: containerRef.current,
      style: mapStyle('osm'),
      center: [(boundsRef.current[0] + boundsRef.current[2]) / 2, (boundsRef.current[1] + boundsRef.current[3]) / 2],
      zoom: 10,
      attributionControl: { compact: true },
      minZoom: 2,
      maxZoom: 18,
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
    });
    mapRef.current = map;
    map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right');
    map.on('load', () => setReady(true));
    const observer = new ResizeObserver(() => map.resize());
    observer.observe(containerRef.current);
    return () => {
      observer.disconnect();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    // A geographic selection must remain glued to the map throughout wheel zoom,
    // button zoom and panning, not just after the camera stops moving.
    map.on('move', syncFrame);
    map.on('moveend', syncFrame);
    map.on('resize', syncFrame);
    syncFrame();
    return () => {
      map.off('move', syncFrame);
      map.off('moveend', syncFrame);
      map.off('resize', syncFrame);
    };
  }, [ready, syncFrame]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const current = boundsRef.current;
    map.resize();
    map.fitBounds([[current[0], current[1]], [current[2], current[3]]], {
      padding: modal ? 56 : 32,
      duration: 0,
      maxZoom: 16,
    });
    // The nonce deliberately limits automatic camera motion to explicit location
    // jumps, opening the modal and saving/closing it back to the sidebar.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusNonce, ready, modal]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const effectiveSource: MapBasemap = source === 'jl1' && !jl1TileUrl ? 'satellite' : source;
    map.setStyle(mapStyle(effectiveSource, jl1TileUrl));
  }, [source, jl1TileUrl, ready]);

  const aspect = shapeAspect(shapeMode);

  const publishBounds = (next: Frame) => {
    const map = mapRef.current;
    if (!map) return;
    const sw = map.unproject([next.cx - next.w / 2, next.cy + next.h / 2]);
    const ne = map.unproject([next.cx + next.w / 2, next.cy - next.h / 2]);
    onBoundsChange([sw.lng, sw.lat, ne.lng, ne.lat]);
  };

  const pointerDown = (event: React.PointerEvent<HTMLElement>) => {
    if (event.button !== 0 || !containerRef.current) return;
    event.preventDefault();
    event.stopPropagation();
    const handle = (event.target as HTMLElement).closest<HTMLElement>('[data-handle]')?.dataset.handle || null;
    interactionRef.current = { x: event.clientX, y: event.clientY, frame: frameRef.current, handle };
    mapRef.current?.dragPan.disable();
    setDragging(true);

    const onWindowMove = (moveEvent: PointerEvent) => {
      const active = interactionRef.current;
      const container = containerRef.current;
      if (!active || !container) return;
      const dx = moveEvent.clientX - active.x;
      const dy = moveEvent.clientY - active.y;
      const { width, height } = container.getBoundingClientRect();
      const start = active.frame;
      let next: Frame;
      if (!active.handle) {
        const cx = Math.max(start.w / 2 + 4, Math.min(width - start.w / 2 - 4, start.cx + dx));
        const cy = Math.max(start.h / 2 + 4, Math.min(height - start.h / 2 - 4, start.cy + dy));
        next = { ...start, cx, cy };
      } else {
        const east = active.handle.includes('e');
        const south = active.handle.includes('s');
        const sx = east ? 1 : -1;
        const sy = south ? 1 : -1;
        const anchorX = start.cx - sx * start.w / 2;
        const anchorY = start.cy - sy * start.h / 2;
        const candidateW = Math.abs(start.w + sx * dx);
        const candidateH = Math.abs(start.h + sy * dy);
        let w = Math.max(12, candidateW, candidateH * aspect);
        w = Math.min(w, east ? width - anchorX - 4 : anchorX - 4);
        w = Math.min(w, aspect * (south ? height - anchorY - 4 : anchorY - 4));
        w = Math.max(12, w);
        const h = w / aspect;
        next = { w, h, cx: anchorX + sx * w / 2, cy: anchorY + sy * h / 2 };
      }
      setFrame(next);
      publishBounds(next);
    };

    const onWindowUp = () => {
      window.removeEventListener('pointermove', onWindowMove);
      window.removeEventListener('pointerup', onWindowUp);
      window.removeEventListener('pointercancel', onWindowUp);
      if (!interactionRef.current) return;
      interactionRef.current = null;
      mapRef.current?.dragPan.enable();
      setDragging(false);
      syncFrame();
    };

    window.addEventListener('pointermove', onWindowMove);
    window.addEventListener('pointerup', onWindowUp);
    window.addEventListener('pointercancel', onWindowUp);
  };

  const svgViewBox = shapeMode === 'hexagon' ? '0 0 86.6025 100' : '0 0 100 100';
  const svgAspect = shapeMode === 'circle' || shapeMode === 'hexagon' ? 'xMidYMid meet' : 'none';
  const path = shapeMode === 'circle'
    ? <circle cx="50" cy="50" r="49" />
    : shapeMode === 'hexagon'
      ? <polygon points="43.301,1 85.602,25.5 85.602,74.5 43.301,99 1,74.5 1,25.5" />
      : <rect x="1" y="1" width="98" height="98" rx="1" />;
  const compactFrame = frame.w < 78 || frame.h < 42;

  const mapShell = (
    <div className={`map-shell ${modal ? 'map-shell-expanded' : ''}`}>
      <div ref={containerRef} className="selection-map" />
      <div className="map-source-switch glass-control">
        <button className={source === 'osm' ? 'active' : ''} onClick={() => setSource('osm')} title="OpenStreetMap 地图"><Layers size={14} />地图</button>
        <button className={source === 'satellite' ? 'active' : ''} onClick={() => setSource('satellite')} title="Esri World Imagery 卫星图"><Satellite size={14} />Esri</button>
        {jl1TileUrl && (
          <button className={source === 'jl1' ? 'active' : ''} onClick={() => setSource('jl1')} title="吉林一号 0.5m 高清卫星图">吉林一号</button>
        )}
      </div>
      {!modal && <button className="map-expand glass-control" onClick={() => setExpanded(true)} title="在大地图中调整选框"><Maximize2 size={15} />放大选框</button>}
      {ready && (
        <div
          className={`selection-frame ${dragging ? 'is-dragging' : ''} ${compactFrame ? 'is-compact' : ''}`}
          style={{ left: frame.cx - frame.w / 2, top: frame.cy - frame.h / 2, width: frame.w, height: frame.h }}
        >
          <svg viewBox={svgViewBox} preserveAspectRatio={svgAspect} aria-hidden="true">{path}</svg>
          <span className="frame-grab" title="拖动选区" onPointerDown={pointerDown}><Move size={13} /><span>拖动选区</span></span>
          {['nw', 'ne', 'sw', 'se'].map((handle) => <i key={handle} data-handle={handle} className={`resize-handle ${handle}`} onPointerDown={pointerDown} />)}
        </div>
      )}
      <div className="shape-switch glass-control">
        {shapes.map(({ id, label, icon: Icon }) => (
          <button key={id} className={shapeMode === id ? 'active' : ''} onClick={() => onShapeChange(id)} title={`选区形状：${label}`}>
            <Icon size={15} /><span>{label}</span>
          </button>
        ))}
      </div>
      {!ready && <div className="map-loading"><span className="spinner" />正在加载地图</div>}
    </div>
  );

  if (modal) return mapShell;
  return (
    <>
      {mapShell}
      {expanded && createPortal(
        <div className="map-modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) closeExpanded(); }}>
          <section className="map-modal" role="dialog" aria-modal="true" aria-label="放大选框">
            <div className="map-modal-heading">
              <div><h2>框选山河范围</h2><p>拖动选框移动位置，拖拽四角调整大小；滚轮与地图按钮可自由缩放。</p></div>
              <div className="map-modal-actions">
                <button className="primary-button map-modal-save" onClick={closeExpanded}><Check size={16} />确认并保存选区</button>
                <button className="icon-button map-modal-close" onClick={closeExpanded} aria-label="关闭放大选框"><X size={20} /></button>
              </div>
            </div>
            <MapSelector bounds={bounds} shapeMode={shapeMode} focusNonce={focusNonce} jl1TileUrl={jl1TileUrl} onBoundsChange={onBoundsChange} onShapeChange={onShapeChange} modal />
          </section>
        </div>,
        document.body,
      )}
    </>
  );
}
