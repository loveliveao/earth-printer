import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Box, Camera, CheckCircle2, ChevronRight, Compass, Droplets, ExternalLink, KeyRound, Layers3, LoaderCircle, Mountain, Palette as PaletteIcon, RotateCcw, Satellite as SatelliteIcon, Scan, Settings2, TriangleAlert, X } from 'lucide-react';
import { TerrainEngine } from '../three/TerrainEngine';
import type { CameraChange, CameraView } from '../three/TerrainEngine';
import { formatNumber } from '../geo';
import { parseJl1UrlInput } from '../satellite';
import ExecutionLogs from './ExecutionLogs';
import type { Jl1Config, PaletteDefinition, PreviewData, PreviewJob, PreviewOptions, SatelliteData, SatelliteProvider, SatelliteProviderInfo, WaterMode } from '../types';

interface Props {
  data: PreviewData | null;
  satellite: SatelliteData | null;
  satelliteLoading: boolean;
  satelliteError: string;
  satelliteProvider: SatelliteProvider;
  satelliteProviders: SatelliteProviderInfo[];
  jl1Config: Jl1Config;
  jl1ServerConfigured: boolean;
  jl1Ready: boolean;
  options: PreviewOptions;
  palette: PaletteDefinition;
  locationName: string;
  waterMode: WaterMode;
  loading: boolean;
  previewJob: PreviewJob | null;
  previewStartedAt: number | null;
  error: string;
  onOptionsChange: (options: Partial<PreviewOptions>) => void;
  onSatelliteProviderChange: (provider: SatelliteProvider) => void;
  onJl1ConfigSave: (config: Jl1Config) => void;
  onRetry: (waterMode?: WaterMode) => void;
}

const scaleCandidates = [100, 200, 500, 1000, 2000, 5000];

export default function TerrainViewport({
  data,
  satellite,
  satelliteLoading,
  satelliteError,
  satelliteProvider,
  satelliteProviders,
  jl1Config,
  jl1ServerConfigured,
  jl1Ready,
  options,
  palette,
  locationName,
  waterMode,
  loading,
  previewJob,
  previewStartedAt,
  error,
  onOptionsChange,
  onSatelliteProviderChange,
  onJl1ConfigSave,
  onRetry,
}: Props) {
  const mountRef = useRef<HTMLDivElement>(null);
  const engineRef = useRef<TerrainEngine | null>(null);
  const [engineError, setEngineError] = useState('');
  const [view, setView] = useState<CameraView>('perspective');
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [cameraState, setCameraState] = useState<CameraChange>({ azimuthDeg: 0, azimuthWrappedDeg: 0, mmPerPixel: 0 });
  const [jl1DrawerOpen, setJl1DrawerOpen] = useState(false);
  const [mkDraft, setMkDraft] = useState(jl1Config.mk);
  const [tkDraft, setTkDraft] = useState(jl1Config.tk);
  const [urlDraft, setUrlDraft] = useState(jl1Config.url || '');

  useEffect(() => {
    setMkDraft(jl1Config.mk);
    setTkDraft(jl1Config.tk);
    setUrlDraft(jl1Config.url || '');
  }, [jl1Config]);

  useEffect(() => {
    if (!mountRef.current) return;
    try {
      engineRef.current = new TerrainEngine(mountRef.current, setCameraState);
    } catch (reason) {
      setEngineError(reason instanceof Error ? reason.message : '当前浏览器无法启动 WebGL');
    }
    return () => {
      engineRef.current?.dispose();
      engineRef.current = null;
    };
  }, []);

  useEffect(() => {
    try {
      engineRef.current?.setData(data);
      setEngineError('');
    } catch (reason) {
      setEngineError(reason instanceof Error ? reason.message : '地形数据解析失败');
    }
  }, [data]);

  useEffect(() => {
    engineRef.current?.setSatellite(satellite);
  }, [satellite]);

  useEffect(() => {
    engineRef.current?.updateOptions(options, palette);
  }, [options, palette]);

  useEffect(() => {
    if (!loading) { setElapsedSeconds(0); return; }
    const startedAt = previewStartedAt || Date.now();
    const updateElapsed = () => setElapsedSeconds(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)));
    updateElapsed();
    const timer = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(timer);
  }, [loading, previewStartedAt]);

  const loadingProgress = Math.max(0, Math.min(100, (previewJob?.progress || 0) <= 1 ? (previewJob?.progress || 0) * 100 : previewJob?.progress || 0));

  const triangles = useMemo(() => data ? (data.rows - 1) * (data.cols - 1) * 2 : 0, [data]);
  const waterPixels = useMemo(() => {
    if (!data) return 0;
    if (typeof data.waterPixelCount === 'number') return data.waterPixelCount;
    if (!data.waterMaskU8Base64) return 0;
    const binary = atob(data.waterMaskU8Base64);
    let count = 0;
    for (let i = 0; i < binary.length; i += 1) if (binary.charCodeAt(i) > 0) count += 1;
    return count;
  }, [data]);

  const waterWarnings = useMemo(() => data?.warnings?.filter((warning) => /overpass|water|ndwi|水体|河湖/i.test(warning)) || [], [data]);
  const showWaterNotice = !!data && waterMode !== 'none' && waterPixels === 0;
  const waterNoticeReason = waterWarnings[0] || '当前选区没有提取到水面，可能本无河湖，也可能是卫星云层或 OSM / Overpass 数据暂时不可用。';

  const scale = useMemo(() => {
    if (!data || cameraState.mmPerPixel <= 0) return null;
    const maxGroundM = Math.max(data.groundWidthM, data.groundHeightM);
    const modelWidthMm = data.groundWidthM * options.modelSizeMm / maxGroundM;
    const metersPerPixel = modelWidthMm > 0 ? cameraState.mmPerPixel * data.groundWidthM / modelWidthMm : 0;
    if (!Number.isFinite(metersPerPixel) || metersPerPixel <= 0) return null;
    const meters = scaleCandidates.reduce((best, candidate) => {
      return Math.abs(candidate / metersPerPixel - 105) < Math.abs(best / metersPerPixel - 105) ? candidate : best;
    }, scaleCandidates[0]);
    const printScale = maxGroundM * 1000 / options.modelSizeMm;
    return {
      meters,
      width: meters / metersPerPixel,
      label: meters >= 1000 ? `${meters / 1000} km` : `${meters} m`,
      printScale,
    };
  }, [cameraState.mmPerPixel, data, options.modelSizeMm]);

  const changeView = (next: CameraView) => {
    setView(next);
    engineRef.current?.setView(next);
  };

  const faceNorth = () => {
    setView('perspective');
    engineRef.current?.faceNorth();
  };

  return (
    <main
      className="viewport-panel viewport-stage"
      data-water-flat-passed={data?.waterValidation ? String(data.waterValidation.passed) : undefined}
      data-basering-enabled={String(!!options.baseRing?.enabled)}
      data-location-name={locationName}
    >
      <div ref={mountRef} className="three-mount" />
      <div className="viewport-vignette" />

      {data && !loading && (
        <>
          <div className="viewport-hud hud-location">
            <div className="hud-kicker"><span className="live-dot" />LIVE TERRAIN</div>
            <h1>{locationName}</h1>
            <div className="hud-elevation"><Mountain size={14} /><span>{formatNumber(data.minElevM)} — {formatNumber(data.maxElevM)} m</span><i />高差 {formatNumber(data.maxElevM - data.minElevM)} m</div>
            {data.waterValidation && data.waterValidation.flatWaterCount > 0 && (
              <div
                className={`water-validation-badge ${data.waterValidation.passed ? 'passed' : 'failed'}`}
                data-testid="water-validation-badge"
                title={`静水体数量: ${data.waterValidation.flatWaterCount}${data.waterValidation.maxElevDeviationM !== undefined ? ` · 最大高程偏差 ${data.waterValidation.maxElevDeviationM.toFixed(3)} m` : ''}`}
              >
                {data.waterValidation.passed ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
                <span>{data.waterValidation.passed ? '水面水平校验通过' : '水面未完全水平'}</span>
              </div>
            )}
            {data.warnings && data.warnings.length > 0 && (
              <div className="hud-warning" title={data.warnings.join('\n')}><TriangleAlert size={14} />{data.warnings.length} 条数据提示</div>
            )}
            {showWaterNotice && (
              <div className="water-notice" role="status">
                <Droplets size={16} />
                <div><strong>未显示预期水体</strong><p>{waterNoticeReason}</p><span><button onClick={() => onRetry('ndwi')}>改用 NDWI 并重试</button><button onClick={() => onRetry()}>重新提取</button></span></div>
              </div>
            )}
          </div>
          <div className="camera-controls glass-control">
            <button className={view === 'perspective' ? 'active' : ''} onClick={() => changeView('perspective')}><Box size={14} />透视</button>
            <button className={view === 'top' ? 'active' : ''} onClick={() => changeView('top')}><Scan size={14} />俯视</button>
            <button onClick={() => changeView('reset')} title="重置相机"><RotateCcw size={14} /><span>重置</span></button>
          </div>
          <div className="view-mode-wrap">
            <div className="view-mode-controls glass-control" aria-label="视图模式">
              <span>视图模式</span>
              <button className={options.viewMode === 'terrain' ? 'active' : ''} onClick={() => onOptionsChange({ viewMode: 'terrain' })}><PaletteIcon size={15} />海拔分色（默认）</button>
              <button className={options.viewMode === 'satellite' ? 'active' : ''} onClick={() => onOptionsChange({ viewMode: 'satellite' })}><SatelliteIcon size={15} />卫星真彩</button>
            </div>
            {options.viewMode === 'satellite' && (
              <div className="sat-provider-bar glass-control" role="group" aria-label="卫星图源">
                <span>图源</span>
                {satelliteProviders.map((prov) => {
                  const active = satelliteProvider === prov.id;
                  const needsConfig = prov.id === 'jl1' && !jl1Ready;
                  return (
                    <button
                      key={prov.id}
                      type="button"
                      className={active ? 'active' : ''}
                      data-testid={`sat-provider-${prov.id}`}
                      title={prov.description}
                      onClick={() => {
                        onSatelliteProviderChange(prov.id);
                        if (prov.id === 'jl1' && !jl1Ready) setJl1DrawerOpen(true);
                      }}
                    >
                      <span>{prov.name}</span>
                      <small>{prov.resolution}</small>
                      {needsConfig && <i className="key-dot" title="需配置免费密钥" />}
                    </button>
                  );
                })}
                <button
                  type="button"
                  className={`sat-key-btn ${jl1DrawerOpen ? 'active' : ''}`}
                  data-testid="jl1-config-toggle"
                  title="配置吉林一号密钥 (mk / tk)"
                  aria-label="配置吉林一号密钥"
                  onClick={() => setJl1DrawerOpen((open) => !open)}
                >
                  <Settings2 size={13} />
                </button>
              </div>
            )}
            {options.viewMode === 'satellite' && jl1DrawerOpen && (
              <div className="jl1-config-card glass-control" data-testid="jl1-config-card">
                <div className="jl1-config-head">
                  <strong><KeyRound size={13} />吉林一号 0.5m 密钥配置</strong>
                  <button type="button" className="icon-button" aria-label="关闭吉林一号配置" onClick={() => setJl1DrawerOpen(false)}><X size={14} /></button>
                </div>
                {jl1ServerConfigured && !(jl1Config.mk && jl1Config.tk) && (
                  <div className="jl1-server-badge"><CheckCircle2 size={12} />服务端已配置默认密钥，可直接使用（此处填写将覆盖）</div>
                )}
                <p className="jl1-help">
                  前往 <a href="https://www.jl1mall.com/rskit/" target="_blank" rel="noreferrer">吉林一号网 <ExternalLink size={11} /></a> 实名注册可免费领取每日调用额度。可直接粘贴完整切片链接自动解析：
                </p>
                <label className="jl1-field">
                  <span>粘贴完整链接（自动提取 mk / tk）</span>
                  <input
                    type="text"
                    placeholder="https://api.jl1mall.com/getMap/{z}/{x}/{-y}?mk=...&tk=..."
                    value={urlDraft}
                    onChange={(event) => {
                      const val = event.target.value;
                      setUrlDraft(val);
                      const parsed = parseJl1UrlInput(val);
                      if (parsed?.mk) setMkDraft(parsed.mk);
                      if (parsed?.tk) setTkDraft(parsed.tk);
                    }}
                  />
                </label>
                <div className="jl1-pair">
                  <label className="jl1-field">
                    <span>MK（图源 ID）</span>
                    <input
                      type="text"
                      data-testid="jl1-mk-input"
                      placeholder="输入 mk"
                      value={mkDraft}
                      onChange={(event) => setMkDraft(event.target.value)}
                    />
                  </label>
                  <label className="jl1-field">
                    <span>TK（密钥 Token）</span>
                    <input
                      type="password"
                      data-testid="jl1-tk-input"
                      placeholder="输入 tk"
                      value={tkDraft}
                      onChange={(event) => setTkDraft(event.target.value)}
                    />
                  </label>
                </div>
                <div className="jl1-actions">
                  {(jl1Config.mk || jl1Config.tk) && (
                    <button
                      type="button"
                      className="jl1-clear-btn"
                      onClick={() => {
                        setMkDraft('');
                        setTkDraft('');
                        setUrlDraft('');
                        onJl1ConfigSave({ mk: '', tk: '', url: '' });
                      }}
                    >
                      清空本地密钥
                    </button>
                  )}
                  <button
                    type="button"
                    className="jl1-save-btn"
                    data-testid="jl1-save-btn"
                    onClick={() => {
                      onJl1ConfigSave({ mk: mkDraft, tk: tkDraft, url: urlDraft });
                      setJl1DrawerOpen(false);
                    }}
                  >
                    保存并加载吉林一号
                  </button>
                </div>
                <small className="jl1-note">密钥仅保存在本机浏览器 localStorage（或在服务器 server/.env 配置 JL1_MK / JL1_TK）。</small>
              </div>
            )}
            {options.viewMode === 'satellite' && satelliteLoading && (
              <div className="satellite-status">
                <LoaderCircle size={13} className="spin" />
                正在加载{satelliteProvider === 'jl1' ? '吉林一号 0.5m' : satelliteProvider === 'esri' ? 'Esri 高清' : 'Sentinel-2'}影像…
              </div>
            )}
            {options.viewMode === 'satellite' && !satelliteLoading && satelliteError && (
              <div className="satellite-status is-error" title={satelliteError}>
                <span>{satelliteError}</span>
                {satelliteProvider === 'jl1' && (
                  <button type="button" className="sat-inline-btn" onClick={() => setJl1DrawerOpen(true)}>去配置</button>
                )}
              </div>
            )}
          </div>
          <div className="viewport-stats">
            <span><Layers3 size={13} />{data.cols} × {data.rows}</span>
            <i />
            <span>{formatNumber(triangles)} 三角面</span>
            {waterPixels > 0 && options.showWater && <><i /><span className="water-stat"><Droplets size={12} />水体已显示</span></>}
          </div>
          {scale && (
            <div className="dynamic-scale" aria-label="动态比例尺">
              <div className="ground-scale"><span style={{ width: scale.width }} /><b>{scale.label}</b></div>
              <div className="print-scale">实物比例 1 : {formatNumber(Math.round(scale.printScale))}<i>·</i>1 mm ≈ {formatNumber(scale.printScale / 1000, 1)} m</div>
            </div>
          )}
          <button
            className="orientation-widget compass-btn"
            data-testid="compass-control"
            data-azimuth-deg={cameraState.azimuthDeg.toFixed(2)}
            data-azimuth-wrapped={cameraState.azimuthWrappedDeg.toFixed(2)}
            onClick={faceNorth}
            title="朝向正北"
            aria-label="重置为朝向正北"
          >
            <span className="compass-dial" style={{ transform: `rotate(${cameraState.azimuthDeg}deg)` }}><Compass size={32} strokeWidth={1.2} /><b>N</b></span>
          </button>
          <div className="interaction-hint"><span>拖动旋转</span><i>·</i><span>滚轮缩放</span><i>·</i><span>右键平移</span></div>
        </>
      )}

      {!data && !loading && !error && !engineError && (
        <div className="viewport-empty">
          <div className="empty-landscape" aria-hidden="true">
            <svg viewBox="0 0 560 310" fill="none">
              <defs><linearGradient id="mountainFill" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#3fbf9c" stopOpacity=".24"/><stop offset="1" stopColor="#3fbf9c" stopOpacity=".015"/></linearGradient></defs>
              <path d="M50 254 170 98l54 70 64-111 170 197H50Z" fill="url(#mountainFill)"/>
              {[0, 1, 2, 3, 4, 5].map((line) => <path key={line} d={`M${66 + line * 12} ${246 - line * 12} 170 ${112 + line * 10}l48 59 70-${101 - line * 8} ${155 - line * 15} ${165 - line * 12}`} stroke="#51bfa2" strokeOpacity={0.2 + line * 0.07} strokeWidth="1.2"/>)}
              <path d="M50 254h408l-50 28H96l-46-28Z" fill="#27372f" stroke="#3fbf9c" strokeOpacity=".35"/>
              <ellipse cx="275" cy="275" rx="226" ry="25" stroke="#51bfa2" strokeOpacity=".12"/>
            </svg>
            <span className="empty-orbit orbit-one" /><span className="empty-orbit orbit-two" />
          </div>
          <span className="empty-icon"><Mountain size={21} /></span>
          <h2>让山河，触手可及</h2>
          <p>在左侧框选一片喜欢的地貌<br />我们会将它雕琢成可打印的立体作品</p>
          <span className="empty-guide">选择地点 <ChevronRight size={13} /> 调整范围 <ChevronRight size={13} /> 生成预览</span>
        </div>
      )}

      {loading && (
        <div className="viewport-loading">
          <div className="loading-topography"><span /><span /><span /><LoaderCircle size={28} className="spin" /></div>
          <h2>{previewJob?.stage || '连接开放高程数据'}</h2>
          <p>{previewJob?.message || '正在创建地形预览任务'}<span className="loading-dots">…</span></p>
          <div className="preview-loading-progress">
            <div><span>后端实时进度</span><strong>{Math.round(loadingProgress)}%</strong></div>
            <div className="progress-track" role="progressbar" aria-label="地形预览进度" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(loadingProgress)}><span style={{ width: `${loadingProgress}%` }} /></div>
            <small>已用时 {elapsedSeconds} 秒</small>
          </div>
          <ExecutionLogs logs={previewJob?.logs} />
          <small>高程预览就绪后再加载卫星真彩，避免抢占地形数据带宽</small>
        </div>
      )}

      {(error || engineError) && !loading && (
        <div className="viewport-error">
          <span><AlertTriangle size={25} /></span>
          <h2>这次没能生成地形</h2>
          <p><strong>具体原因：</strong>{error || engineError}</p>
          <button className="secondary-button" onClick={() => onRetry()}><RotateCcw size={15} />重新尝试</button>
          <small>请确认 Earth Printer 后端服务（{window.location.host}）运行正常，或查看具体报错原因后重试</small>
        </div>
      )}

      <div className="attribution-bar"><Camera size={12} /><span>Copernicus DEM</span><i>+</i><span title={satellite?.attribution}>{satellite?.attribution || 'Sentinel-2'}</span><i>+</i><span>OpenStreetMap</span><b>开放数据 · 全球覆盖</b></div>
    </main>
  );
}
