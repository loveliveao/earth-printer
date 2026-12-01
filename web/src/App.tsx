import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Check, CloudOff, Github, Mountain, MousePointer2, Radio, Sparkles } from 'lucide-react';
import SelectionPanel from './components/SelectionPanel';
import TerrainViewport from './components/TerrainViewport';
import ExportPanel, { type ExportSettings } from './components/ExportPanel';
import { DEFAULT_BOUNDS, DEFAULT_PALETTES, DEFAULT_PRESETS, getHealth, getJob, postExport, postSatellite, previewWithProgress } from './api';
import { boundsAround, centerOf, exportShape, spanOf } from './geo';
import type { Bounds, Job, PaletteDefinition, Preset, PreviewData, PreviewJob, PreviewOptions, SatelliteData, ShapeMode, WaterMode } from './types';

const initialPalette = DEFAULT_PALETTES[0];
const initialColors = [...initialPalette.terrain_colors.map(([, color]) => color), initialPalette.water_color?.[1]].filter(Boolean) as string[];

function buildExportTitle(locationName: string) {
  const cleaned = (locationName || '')
    .trim()
    .replace(/[^\p{L}\p{N}_-]+/gu, '_')
    .replace(/^[_-]+|[_-]+$/g, '')
    .slice(0, 60);
  return cleaned ? `GeoRelief_${cleaned}` : 'GeoRelief_Model';
}

export default function App() {
  const [bounds, setBounds] = useState<Bounds>(DEFAULT_BOUNDS);
  const [presets, setPresets] = useState<Preset[]>(DEFAULT_PRESETS);
  const [palettes, setPalettes] = useState<PaletteDefinition[]>(DEFAULT_PALETTES);
  const [locationName, setLocationName] = useState('蒲石河');
  const [focusNonce, setFocusNonce] = useState(0);
  const [waterMode, setWaterMode] = useState<WaterMode>('auto');
  const [data, setData] = useState<PreviewData | null>(null);
  const [satellite, setSatellite] = useState<SatelliteData | null>(null);
  const [satelliteLoading, setSatelliteLoading] = useState(false);
  const [satelliteError, setSatelliteError] = useState('');
  const [loading, setLoading] = useState(false);
  const [previewJob, setPreviewJob] = useState<PreviewJob | null>(null);
  const [previewStartedAt, setPreviewStartedAt] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [service, setService] = useState<'connecting' | 'online' | 'offline'>('connecting');
  const [options, setOptions] = useState<PreviewOptions>({
    zScale: 1.4,
    paletteId: 'clean-3',
    thresholdsM: [],
    customColors: initialColors,
    contourInterval: 50,
    viewMode: 'terrain',
    showWater: true,
    shapeMode: 'rect',
    modelSizeMm: 150,
    baseMm: 7,
  });
  const [settings, setSettings] = useState<ExportSettings>({ cols: 384, includeDams: true, includeBuildings: false, smoothContours: true, format: '3mf' });
  const [job, setJob] = useState<Job | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const previewAbort = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const pollGeneration = useRef(0);

  const palette = useMemo(() => palettes.find((item) => item.id === options.paletteId) || palettes[0] || initialPalette, [palettes, options.paletteId]);
  const spanKm = spanOf(bounds);

  useEffect(() => {
    let cancelled = false;
    getHealth().then((health) => {
      if (cancelled) return;
      setService(health.ok ? 'online' : 'offline');
      setPalettes(health.palettes);
      setPresets(health.presets);
    }).catch(() => { if (!cancelled) setService('offline'); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => () => {
    mounted.current = false;
    previewAbort.current?.abort();
    pollGeneration.current += 1;
  }, []);

  const clearStaleJob = useCallback(() => {
    setJob((current) => (current && ['done', 'complete', 'completed', 'success', 'succeeded', 'finished', 'error', 'failed'].includes(current.status.toLowerCase()) ? null : current));
    setExportError('');
  }, []);

  const updateOptions = useCallback((patch: Partial<PreviewOptions>) => {
    setOptions((current) => ({ ...current, ...patch }));
    clearStaleJob();
  }, [clearStaleJob]);

  const updateBounds = useCallback((next: Bounds) => {
    setBounds(next);
    clearStaleJob();
  }, [clearStaleJob]);

  const updateWaterMode = useCallback((next: WaterMode) => {
    setWaterMode(next);
    clearStaleJob();
  }, [clearStaleJob]);

  const focusSelection = useCallback(() => {
    setFocusNonce((value) => value + 1);
  }, []);

  const thresholdsFor = useCallback((definition: PaletteDefinition, preview: PreviewData | null) => {
    if (!preview) return definition.fractions.map((fraction) => fraction * 1000);
    return definition.fractions.map((fraction) => Math.round((preview.minElevM + (preview.maxElevM - preview.minElevM) * fraction) * 10) / 10);
  }, []);

  const colorsFor = (definition: PaletteDefinition) => [
    ...definition.terrain_colors.map(([, color]) => color),
    ...(definition.water_color ? [definition.water_color[1]] : []),
  ];

  const changePalette = (id: string) => {
    const next = palettes.find((item) => item.id === id);
    if (!next) return;
    setOptions((current) => ({ ...current, paletteId: id, thresholdsM: thresholdsFor(next, data), customColors: colorsFor(next) }));
    clearStaleJob();
  };

  const changeShape = (shapeMode: ShapeMode) => {
    const [lon, lat] = centerOf(bounds);
    updateOptions({ shapeMode });
    updateBounds(boundsAround(lon, lat, spanKm, shapeMode));
  };

  const changeSpan = (span: number) => {
    const [lon, lat] = centerOf(bounds);
    updateBounds(boundsAround(lon, lat, span, options.shapeMode));
  };

  const changeCenter = (lon: number, lat: number) => {
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) return;
    const safeLon = Math.max(-180, Math.min(180, lon));
    const safeLat = Math.max(-85, Math.min(85, lat));
    updateBounds(boundsAround(safeLon, safeLat, spanKm, options.shapeMode));
  };

  const changeLocation = (name: string, lon: number, lat: number, bbox?: Bounds) => {
    setLocationName(name);
    if (bbox && bbox.every(Number.isFinite)) {
      const nextSpan = spanOf(bbox);
      const rawSpan = Math.min(
        Math.abs(bbox[2] - bbox[0]) * 111.32 * Math.cos(lat * Math.PI / 180),
        Math.abs(bbox[3] - bbox[1]) * 110.574,
      );
      updateBounds(rawSpan >= 2 && rawSpan <= 28 ? bbox : boundsAround(lon, lat, nextSpan, options.shapeMode));
    } else {
      updateBounds(boundsAround(lon, lat, spanKm, options.shapeMode));
    }
    setFocusNonce((value) => value + 1);
  };

  const generatePreview = useCallback(async (waterModeOverride?: WaterMode) => {
    previewAbort.current?.abort();
    const controller = new AbortController();
    previewAbort.current = controller;
    const requestedWaterMode = waterModeOverride || waterMode;
    setLoading(true);
    setPreviewStartedAt(Date.now());
    setPreviewJob({
      jobId: '', status: 'running', progress: 0,
      stage: '创建预览任务', message: '正在连接地形服务…',
      logs: ['[客户端] 正在创建地形预览任务'],
    });
    setError('');
    setJob(null);
    setExportError('');
    setSatellite(null);
    setSatelliteError('');
    setSatelliteLoading(false);

    try {
      const result = await previewWithProgress({
        bounds,
        cols: 256,
        waterMode: requestedWaterMode,
        includeDams: settings.includeDams,
        includeBuildings: settings.includeBuildings,
      }, controller.signal, (progress) => {
        if (!controller.signal.aborted && mounted.current) setPreviewJob(progress);
      });
      if (controller.signal.aborted || !mounted.current) return;
      setData(result);
      setOptions((current) => {
        const definition = palettes.find((item) => item.id === current.paletteId) || palette;
        return { ...current, thresholdsM: thresholdsFor(definition, result) };
      });

      // Do not split the DEM request's bandwidth: stream the lighter satellite
      // texture only after elevation data is ready to render.
      setSatelliteLoading(true);
      void postSatellite(bounds, 1024, controller.signal).then((texture) => {
        if (!controller.signal.aborted && mounted.current) setSatellite(texture);
      }).catch((reason) => {
        if (!controller.signal.aborted && mounted.current) {
          setSatelliteError(reason instanceof Error ? reason.message : '卫星影像暂时不可用');
        }
      }).finally(() => {
        if (!controller.signal.aborted && mounted.current) setSatelliteLoading(false);
      });
    } catch (reason) {
      if ((reason as Error).name !== 'AbortError' && mounted.current) {
        setError(reason instanceof Error ? reason.message : '地形服务暂时不可用');
      }
    } finally {
      if (!controller.signal.aborted && mounted.current) setLoading(false);
    }
  }, [bounds, palette, palettes, settings.includeBuildings, settings.includeDams, thresholdsFor, waterMode]);

  const download = useCallback(() => {
    if (!job) return;
    const url = job.downloadUrl || `/api/jobs/${encodeURIComponent(job.jobId)}/download`;
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = job.filename || `${buildExportTitle(locationName)}.${settings.format === 'glb-satellite' ? 'glb' : settings.format}`;
    anchor.rel = 'noopener';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  }, [job, locationName, settings.format]);

  const exportModel = async () => {
    if (exporting || !data) return;
    if (job && ['done', 'complete', 'completed', 'success', 'succeeded', 'finished'].includes(job.status.toLowerCase())) {
      download();
      return;
    }
    setExporting(true);
    setExportError('');
    setJob(null);
    const generation = ++pollGeneration.current;
    const exportTitle = buildExportTitle(locationName);
    const expectedThresholds = Math.max(0, palette.terrain_colors.length - 1);
    const exportThresholds = options.thresholdsM.length === expectedThresholds ? options.thresholdsM : undefined;
    const effectiveWaterMode: WaterMode = options.showWater ? waterMode : 'none';
    try {
      const created = await postExport({
        bounds,
        shapeMode: exportShape(options.shapeMode),
        cols: settings.cols,
        modelSizeMm: options.modelSizeMm,
        baseMm: options.baseMm,
        zScale: options.zScale,
        paletteId: options.paletteId,
        ...(exportThresholds !== undefined ? { thresholdsM: exportThresholds } : {}),
        customColors: options.customColors,
        waterMode: effectiveWaterMode,
        includeDams: settings.includeDams,
        includeBuildings: settings.includeBuildings,
        smoothContours: settings.smoothContours,
        format: settings.format,
        title: exportTitle,
      });
      let currentJob: Job = { ...created, progress: 0 };
      setJob(currentJob);
      for (let attempt = 0; attempt < 900; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, attempt < 3 ? 500 : 1000));
        if (!mounted.current || generation !== pollGeneration.current) return;
        currentJob = await getJob(created.jobId);
        if (!mounted.current || generation !== pollGeneration.current) return;
        setJob(currentJob);
        const status = currentJob.status.toLowerCase();
        if (['done', 'complete', 'completed', 'success', 'succeeded', 'finished'].includes(status)) {
          setExporting(false);
          window.setTimeout(() => {
            const url = currentJob.downloadUrl || `/api/jobs/${encodeURIComponent(currentJob.jobId)}/download`;
            const anchor = document.createElement('a');
            anchor.href = url;
            anchor.download = currentJob.filename || `${exportTitle}.${settings.format === 'glb-satellite' ? 'glb' : settings.format}`;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
          }, 120);
          return;
        }
        if (['error', 'failed', 'failure', 'cancelled', 'canceled'].includes(status)) throw new Error(currentJob.error || currentJob.message || '模型导出失败');
      }
      throw new Error('导出等待超时，请稍后在任务页面查看');
    } catch (reason) {
      if (mounted.current && generation === pollGeneration.current) setExportError(reason instanceof Error ? reason.message : '导出失败，请重试');
    } finally {
      if (mounted.current && generation === pollGeneration.current) setExporting(false);
    }
  };

  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
        event.preventDefault();
        void generatePreview();
      }
    };
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [generatePreview]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand"><span className="brand-mark"><Mountain size={23} strokeWidth={1.7} /></span><div><strong>GeoRelief</strong><small>地形工作室</small></div></div>
        <div className="header-divider" />
        <div className="project-name"><span>当前选区</span><strong>{locationName}</strong></div>
        <div className="header-center"><Sparkles size={13} /><span>真实地貌，即刻成型</span></div>
        <div className="header-actions">
          <span className={`service-status ${service}`}>{service === 'online' ? <Radio size={13} /> : service === 'offline' ? <CloudOff size={13} /> : <Activity size={13} />}<i /><span>{service === 'online' ? '本地引擎已连接' : service === 'offline' ? '引擎未连接' : '正在连接引擎'}</span></span>
          <span className="header-shortcut"><MousePointer2 size={13} />生成预览 <kbd>⌘</kbd><kbd>↵</kbd></span>
          <a className="icon-button github-link" href="https://github.com/" target="_blank" rel="noreferrer" title="开放地形工具"><Github size={17} /></a>
        </div>
      </header>

      <div className="workbench">
        <SelectionPanel
          bounds={bounds}
          presets={presets}
          shapeMode={options.shapeMode}
          spanKm={spanKm}
          waterMode={waterMode}
          locationName={locationName}
          focusNonce={focusNonce}
          loading={loading}
          onBoundsChange={updateBounds}
          onShapeChange={changeShape}
          onSpanChange={changeSpan}
          onCenterChange={changeCenter}
          onWaterModeChange={updateWaterMode}
          onLocation={changeLocation}
          onMapClose={focusSelection}
          onGenerate={() => void generatePreview()}
        />
        <section className="center-column">
          <div className="viewport-topline"><span><i />02 · SCULPT</span><strong>实时 3D 预览</strong><span className="instant-badge"><Check size={11} />参数即时生效</span></div>
          <TerrainViewport
            data={data}
            satellite={satellite}
            satelliteLoading={satelliteLoading}
            satelliteError={satelliteError}
            options={options}
            palette={palette}
            locationName={locationName}
            waterMode={waterMode}
            loading={loading}
            previewJob={previewJob}
            previewStartedAt={previewStartedAt}
            error={error}
            onOptionsChange={updateOptions}
            onRetry={(nextWaterMode) => {
              if (nextWaterMode) setWaterMode(nextWaterMode);
              void generatePreview(nextWaterMode);
            }}
          />
        </section>
        <ExportPanel
          data={data}
          options={options}
          palettes={palettes}
          palette={palette}
          settings={settings}
          job={job}
          exporting={exporting}
          exportError={exportError}
          onOptionsChange={updateOptions}
          onPaletteChange={changePalette}
          onSettingsChange={(patch) => {
            setSettings((current) => ({ ...current, ...patch }));
            clearStaleJob();
          }}
          onExport={() => void exportModel()}
          onDownload={download}
        />
      </div>
    </div>
  );
}
