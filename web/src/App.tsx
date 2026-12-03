import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Check, CloudOff, Github, Mountain, MousePointer2, Radio, Sparkles } from 'lucide-react';
import SelectionPanel from './components/SelectionPanel';
import TerrainViewport from './components/TerrainViewport';
import ExportPanel, { type ExportSettings } from './components/ExportPanel';
import {
  DEFAULT_BASE_RING,
  DEFAULT_BOUNDS,
  DEFAULT_PALETTES,
  DEFAULT_PRESETS,
  getHealth,
  getJob,
  postExport,
  postSatellite,
  previewWithProgress,
  reverseGeocode,
} from './api';
import { boundsAround, centerOf, exportShape, formatCoordinateName, spanOf } from './geo';
import type { FavoritePlace } from './favorites';
import {
  buildJl1ProxyTileUrl,
  DEFAULT_SATELLITE_PROVIDERS,
  loadJl1Config,
  loadSavedProvider,
  saveJl1Config,
  saveSatelliteProvider,
  stitchEsriInBrowser,
} from './satellite';
import type {
  Bounds,
  Jl1Config,
  Job,
  PaletteDefinition,
  Preset,
  PreviewData,
  PreviewJob,
  PreviewOptions,
  SatelliteData,
  SatelliteProvider,
  SatelliteProviderInfo,
  ShapeMode,
  WaterMode,
} from './types';

const initialPalette = DEFAULT_PALETTES[0];
const initialColors = [...initialPalette.terrain_colors.map(([, color]) => color), initialPalette.water_color?.[1]].filter(Boolean) as string[];
const initialCenter = centerOf(DEFAULT_BOUNDS);

function buildExportTitle(locationName: string) {
  const cleaned = (locationName || '')
    .trim()
    .replace(/[^\p{L}\p{N}_-]+/gu, '_')
    .replace(/_+/g, '_')
    .replace(/^[_-]+|[_-]+$/g, '')
    .slice(0, 60);
  return cleaned ? `EarthPrinter_${cleaned}` : 'EarthPrinter_Model';
}

export default function App() {
  const [bounds, setBounds] = useState<Bounds>(DEFAULT_BOUNDS);
  const [presets, setPresets] = useState<Preset[]>(DEFAULT_PRESETS);
  const [palettes, setPalettes] = useState<PaletteDefinition[]>(DEFAULT_PALETTES);
  const [locationName, setLocationName] = useState('蒲石河');
  const [focusNonce, setFocusNonce] = useState(0);
  const [waterMode, setWaterMode] = useState<WaterMode>('auto');
  const [satelliteProviders, setSatelliteProviders] = useState<SatelliteProviderInfo[]>(DEFAULT_SATELLITE_PROVIDERS);
  const [jl1Config, setJl1Config] = useState<Jl1Config>(() => loadJl1Config());
  const [satelliteProvider, setSatelliteProvider] = useState<SatelliteProvider>(() => {
    const saved = loadSavedProvider();
    if (saved) return saved;
    const initialJl1 = loadJl1Config();
    return initialJl1.mk && initialJl1.tk ? 'jl1' : 'esri';
  });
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
    baseRing: { ...DEFAULT_BASE_RING },
  });
  const [settings, setSettings] = useState<ExportSettings>({ cols: 384, includeDams: true, includeBuildings: false, smoothContours: true, format: '3mf' });
  const [job, setJob] = useState<Job | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const previewAbort = useRef<AbortController | null>(null);
  const satAbort = useRef<AbortController | null>(null);
  const revGeoAbort = useRef<AbortController | null>(null);
  const revGeoTimer = useRef<number | null>(null);
  const boundsRef = useRef<Bounds>(DEFAULT_BOUNDS);
  const namedAnchorRef = useRef<{ lon: number; lat: number; manualEdit: boolean }>({
    lon: initialCenter[0],
    lat: initialCenter[1],
    manualEdit: false,
  });
  const mounted = useRef(true);
  const pollGeneration = useRef(0);

  const palette = useMemo(() => palettes.find((item) => item.id === options.paletteId) || palettes[0] || initialPalette, [palettes, options.paletteId]);
  const spanKm = spanOf(bounds);

  useEffect(() => {
    boundsRef.current = bounds;
  }, [bounds]);

  const jl1ServerConfigured = useMemo(
    () => Boolean(satelliteProviders.find((item) => item.id === 'jl1')?.configured),
    [satelliteProviders],
  );
  const jl1Ready = jl1ServerConfigured || Boolean(jl1Config.mk && jl1Config.tk);
  const jl1TileUrl = useMemo(
    () => buildJl1ProxyTileUrl(jl1Config, jl1ServerConfigured),
    [jl1Config, jl1ServerConfigured],
  );

  useEffect(() => {
    let cancelled = false;
    getHealth().then((health) => {
      if (cancelled) return;
      setService(health.ok ? 'online' : 'offline');
      setPalettes(health.palettes);
      setPresets(health.presets);
      setSatelliteProviders(health.satelliteProviders);
      if (!loadSavedProvider() && health.satelliteProviders.some((p) => p.id === 'jl1' && p.configured)) {
        setSatelliteProvider('jl1');
      }
    }).catch(() => { if (!cancelled) setService('offline'); });
    return () => { cancelled = true; };
  }, []);

  const cancelReverseGeocode = useCallback(() => {
    if (revGeoTimer.current !== null) {
      window.clearTimeout(revGeoTimer.current);
      revGeoTimer.current = null;
    }
    revGeoAbort.current?.abort();
    revGeoAbort.current = null;
  }, []);

  useEffect(() => () => {
    mounted.current = false;
    previewAbort.current?.abort();
    satAbort.current?.abort();
    cancelReverseGeocode();
    pollGeneration.current += 1;
  }, [cancelReverseGeocode]);

  const resetExportJob = useCallback(() => {
    pollGeneration.current += 1;
    setExporting(false);
    setJob(null);
    setExportError('');
  }, []);

  const matchPresetName = useCallback((lon: number, lat: number) => {
    for (const preset of presets) {
      const [cx, cy] = centerOf(preset.bounds);
      if (Math.abs(cx - lon) < 0.001 && Math.abs(cy - lat) < 0.001) {
        return preset.name;
      }
    }
    return null;
  }, [presets]);

  const scheduleReverseGeocode = useCallback((lon: number, lat: number) => {
    cancelReverseGeocode();
    revGeoTimer.current = window.setTimeout(() => {
      revGeoTimer.current = null;
      const controller = new AbortController();
      revGeoAbort.current = controller;
      void reverseGeocode(lon, lat, controller.signal).then((result) => {
        if (!mounted.current || controller.signal.aborted) return;
        if (namedAnchorRef.current.manualEdit) return;
        const [cx, cy] = centerOf(boundsRef.current);
        if (Math.abs(cx - lon) > 0.002 || Math.abs(cy - lat) > 0.002) return;
        if (result?.name) {
          setLocationName(result.name);
        }
      });
    }, 450);
  }, [cancelReverseGeocode]);

  const updateOptions = useCallback((patch: Partial<PreviewOptions>) => {
    setOptions((current) => ({ ...current, ...patch }));
    resetExportJob();
  }, [resetExportJob]);

  const updateBounds = useCallback((next: Bounds) => {
    setBounds(next);
    boundsRef.current = next;
    resetExportJob();

    const [cx, cy] = centerOf(next);
    const anchor = namedAnchorRef.current;
    const dDeg = Math.hypot((cx - anchor.lon) * Math.cos(cy * Math.PI / 180), cy - anchor.lat);
    if (dDeg > 0.003 && !anchor.manualEdit) {
      const presetName = matchPresetName(cx, cy);
      setLocationName(presetName || formatCoordinateName(cx, cy));
      namedAnchorRef.current = { lon: cx, lat: cy, manualEdit: false };
      if (presetName) {
        cancelReverseGeocode();
      } else {
        scheduleReverseGeocode(cx, cy);
      }
    }
  }, [cancelReverseGeocode, matchPresetName, resetExportJob, scheduleReverseGeocode]);

  const updateWaterMode = useCallback((next: WaterMode) => {
    setWaterMode(next);
    resetExportJob();
  }, [resetExportJob]);

  const updateLocationName = useCallback((nextName: string) => {
    cancelReverseGeocode();
    setLocationName(nextName);
    const [cx, cy] = centerOf(boundsRef.current);
    namedAnchorRef.current = { lon: cx, lat: cy, manualEdit: nextName.trim().length > 0 };
    resetExportJob();
  }, [cancelReverseGeocode, resetExportJob]);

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
    resetExportJob();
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
    const nextBounds = boundsAround(safeLon, safeLat, spanKm, options.shapeMode);
    cancelReverseGeocode();
    const presetName = matchPresetName(safeLon, safeLat);
    setLocationName(presetName || formatCoordinateName(safeLon, safeLat));
    namedAnchorRef.current = { lon: safeLon, lat: safeLat, manualEdit: false };
    setBounds(nextBounds);
    boundsRef.current = nextBounds;
    resetExportJob();
    setFocusNonce((value) => value + 1);
    if (!presetName) {
      scheduleReverseGeocode(safeLon, safeLat);
    }
  };

  const changeLocation = (
    name: string,
    lon: number,
    lat: number,
    bbox?: Bounds,
    extra?: { spanKm?: number; reverseLookup?: boolean },
  ) => {
    const safeLon = Math.max(-180, Math.min(180, lon));
    const safeLat = Math.max(-85, Math.min(85, lat));
    cancelReverseGeocode();
    const presetName = extra?.reverseLookup ? matchPresetName(safeLon, safeLat) : null;
    setLocationName(presetName || name);
    namedAnchorRef.current = { lon: safeLon, lat: safeLat, manualEdit: false };

    let nextBounds: Bounds;
    if (extra?.spanKm !== undefined && Number.isFinite(extra.spanKm)) {
      nextBounds = boundsAround(safeLon, safeLat, extra.spanKm, options.shapeMode);
    } else if (bbox && bbox.every(Number.isFinite)) {
      const nextSpan = spanOf(bbox);
      const rawSpan = Math.min(
        Math.abs(bbox[2] - bbox[0]) * 111.32 * Math.cos(safeLat * Math.PI / 180),
        Math.abs(bbox[3] - bbox[1]) * 110.574,
      );
      nextBounds = rawSpan >= 2 && rawSpan <= 28 ? bbox : boundsAround(safeLon, safeLat, nextSpan, options.shapeMode);
    } else {
      nextBounds = boundsAround(safeLon, safeLat, spanKm, options.shapeMode);
    }
    setBounds(nextBounds);
    boundsRef.current = nextBounds;
    resetExportJob();
    setFocusNonce((value) => value + 1);
    if (extra?.reverseLookup && !presetName) {
      scheduleReverseGeocode(safeLon, safeLat);
    }
  };

  const applyFavorite = useCallback((favorite: FavoritePlace) => {
    cancelReverseGeocode();
    setLocationName(favorite.name);
    namedAnchorRef.current = {
      lon: favorite.center[0],
      lat: favorite.center[1],
      manualEdit: false,
    };
    setOptions((current) => ({ ...current, shapeMode: favorite.shapeMode }));
    setBounds(favorite.bounds);
    boundsRef.current = favorite.bounds;
    resetExportJob();
    setFocusNonce((value) => value + 1);
  }, [cancelReverseGeocode, resetExportJob]);

  const fetchSatelliteTexture = useCallback((
    targetBounds: Bounds,
    provider: SatelliteProvider,
    jl1Cfg: Jl1Config,
    serverHasJl1: boolean,
  ) => {
    satAbort.current?.abort();
    const controller = new AbortController();
    satAbort.current = controller;
    setSatellite(null);
    setSatelliteError('');

    if (provider === 'jl1' && !serverHasJl1 && !(jl1Cfg.mk && jl1Cfg.tk)) {
      setSatelliteLoading(false);
      setSatelliteError('请先配置吉林一号免费密钥（mk / tk），或切换 Esri / Sentinel-2');
      return;
    }

    setSatelliteLoading(true);
    void (async () => {
      try {
        const texture = await postSatellite(targetBounds, 1024, {
          provider,
          jl1: jl1Cfg,
          signal: controller.signal,
        });
        if (!controller.signal.aborted && mounted.current) setSatellite(texture);
      } catch (reason) {
        if (controller.signal.aborted || !mounted.current) return;
        const msg = reason instanceof Error ? reason.message : '卫星影像暂时不可用';
        if (provider === 'esri' && /403|拒绝|网络|Esri/i.test(msg)) {
          try {
            const browserTexture = await stitchEsriInBrowser(targetBounds, 1024, controller.signal);
            if (!controller.signal.aborted && mounted.current) {
              setSatellite(browserTexture);
              setSatelliteError('');
            }
            return;
          } catch (fallbackReason) {
            if (controller.signal.aborted || !mounted.current) return;
            setSatelliteError(fallbackReason instanceof Error ? fallbackReason.message : msg);
            return;
          }
        }
        setSatelliteError(msg);
      } finally {
        if (!controller.signal.aborted && mounted.current) setSatelliteLoading(false);
      }
    })();
  }, []);

  const changeSatelliteProvider = useCallback((next: SatelliteProvider) => {
    setSatelliteProvider(next);
    saveSatelliteProvider(next);
    resetExportJob();
    if (data) {
      fetchSatelliteTexture(data.bounds, next, jl1Config, jl1ServerConfigured);
    }
  }, [data, fetchSatelliteTexture, jl1Config, jl1ServerConfigured, resetExportJob]);

  const updateJl1Config = useCallback((next: Jl1Config) => {
    const saved = saveJl1Config(next);
    setJl1Config(saved);
    resetExportJob();
    if (saved.mk && saved.tk) {
      setSatelliteProvider('jl1');
      saveSatelliteProvider('jl1');
      if (data) {
        fetchSatelliteTexture(data.bounds, 'jl1', saved, jl1ServerConfigured);
      }
    } else if (data && satelliteProvider === 'jl1') {
      fetchSatelliteTexture(data.bounds, 'jl1', saved, jl1ServerConfigured);
    }
  }, [data, fetchSatelliteTexture, jl1ServerConfigured, resetExportJob, satelliteProvider]);

  const generatePreview = useCallback(async (waterModeOverride?: WaterMode) => {
    previewAbort.current?.abort();
    satAbort.current?.abort();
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
    resetExportJob();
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
      fetchSatelliteTexture(result.bounds, satelliteProvider, jl1Config, jl1ServerConfigured);
    } catch (reason) {
      if ((reason as Error).name !== 'AbortError' && mounted.current) {
        setError(reason instanceof Error ? reason.message : '地形服务暂时不可用');
      }
    } finally {
      if (!controller.signal.aborted && mounted.current) setLoading(false);
    }
  }, [bounds, fetchSatelliteTexture, jl1Config, jl1ServerConfigured, palette, palettes, resetExportJob, satelliteProvider, settings.includeBuildings, settings.includeDams, thresholdsFor, waterMode]);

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
        ...(settings.format === 'glb-satellite'
          ? {
            satelliteProvider,
            ...(satelliteProvider === 'jl1' && jl1Config.mk ? { jl1Mk: jl1Config.mk } : {}),
            ...(satelliteProvider === 'jl1' && jl1Config.tk ? { jl1Tk: jl1Config.tk } : {}),
            ...(satelliteProvider === 'jl1' && jl1Config.url ? { jl1Url: jl1Config.url } : {}),
          }
          : {}),
        title: exportTitle,
        baseRing: options.baseRing,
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
        <div className="brand"><span className="brand-mark"><Mountain size={23} strokeWidth={1.7} /></span><div><strong>Earth Printer</strong><small>地形工作室</small></div></div>
        <div className="header-divider" />
        <div className="project-name"><span>当前选区</span><strong>{locationName}</strong></div>
        <div className="header-center"><Sparkles size={13} /><span>真实地貌，即刻成型</span></div>
        <div className="header-actions">
          <span className={`service-status ${service}`}>{service === 'online' ? <Radio size={13} /> : service === 'offline' ? <CloudOff size={13} /> : <Activity size={13} />}<i /><span>{service === 'online' ? '本地引擎已连接' : service === 'offline' ? '引擎未连接' : '正在连接引擎'}</span></span>
          <span className="header-shortcut"><MousePointer2 size={13} />生成预览 <kbd>⌘</kbd><kbd>↵</kbd></span>
          <a className="icon-button github-link" href="https://github.com/loveliveao/earth-printer" target="_blank" rel="noreferrer" title="Earth Printer GitHub 仓库"><Github size={17} /></a>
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
          jl1TileUrl={jl1TileUrl}
          onBoundsChange={updateBounds}
          onShapeChange={changeShape}
          onSpanChange={changeSpan}
          onCenterChange={changeCenter}
          onWaterModeChange={updateWaterMode}
          onLocationNameChange={updateLocationName}
          onLocation={changeLocation}
          onSelectFavorite={applyFavorite}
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
            satelliteProvider={satelliteProvider}
            satelliteProviders={satelliteProviders}
            jl1Config={jl1Config}
            jl1ServerConfigured={jl1ServerConfigured}
            jl1Ready={jl1Ready}
            options={options}
            palette={palette}
            locationName={locationName}
            waterMode={waterMode}
            loading={loading}
            previewJob={previewJob}
            previewStartedAt={previewStartedAt}
            error={error}
            onOptionsChange={updateOptions}
            onSatelliteProviderChange={changeSatelliteProvider}
            onJl1ConfigSave={updateJl1Config}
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
          satelliteProvider={satelliteProvider}
          job={job}
          exporting={exporting}
          exportError={exportError}
          onOptionsChange={updateOptions}
          onPaletteChange={changePalette}
          onSettingsChange={(patch) => {
            setSettings((current) => ({ ...current, ...patch }));
            resetExportJob();
          }}
          onExport={() => void exportModel()}
          onDownload={download}
        />
      </div>
    </div>
  );
}
