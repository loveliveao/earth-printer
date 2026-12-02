import { useMemo } from 'react';
import {
  AlertTriangle,
  Box,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleDot,
  Download,
  FileBox,
  FileBox as GlbIcon,
  Info,
  Layers,
  LoaderCircle,
  PackageOpen,
  Palette,
  Ruler,
  Settings2,
  SlidersHorizontal,
  Waves,
} from 'lucide-react';
import { formatBytes, formatNumber } from '../geo';
import ExecutionLogs from './ExecutionLogs';
import type { BaseRingOptions, BaseRingStyle, ExportFormat, Job, PaletteDefinition, PreviewData, PreviewOptions, SatelliteProvider } from '../types';

export interface ExportSettings {
  cols: 256 | 384 | 480;
  includeDams: boolean;
  includeBuildings: boolean;
  smoothContours: boolean;
  format: ExportFormat;
}

interface Props {
  data: PreviewData | null;
  options: PreviewOptions;
  palettes: PaletteDefinition[];
  palette: PaletteDefinition;
  settings: ExportSettings;
  satelliteProvider: SatelliteProvider;
  job: Job | null;
  exporting: boolean;
  exportError: string;
  onOptionsChange: (options: Partial<PreviewOptions>) => void;
  onPaletteChange: (id: string) => void;
  onSettingsChange: (settings: Partial<ExportSettings>) => void;
  onExport: () => void;
  onDownload: () => void;
}

function bandLabel(index: number, count: number) {
  if (count <= 1) return '地形';
  if (count === 2) return index === 0 ? '主山体' : '高地';
  if (count === 3) return ['低地', '中景', '高地'][index] || `色带 ${index + 1}`;
  return `色带 ${index + 1}`;
}

const formatOptions: { id: ExportFormat; name: string; detail: string; icon: typeof Box }[] = [
  { id: '3mf', name: 'Bambu 多色 3MF', detail: '推荐 · 保留分色', icon: PackageOpen },
  { id: 'stl', name: '二进制 STL', detail: '通用打印网格', icon: FileBox },
  { id: 'glb', name: 'GLB 模型', detail: '渲染与数字展示', icon: GlbIcon },
  { id: 'glb-satellite', name: '卫星贴图 GLB（展示专用）', detail: '内嵌真彩卫星纹理，不可直接切片打印', icon: GlbIcon },
];

const ringStyles: { id: BaseRingStyle; label: string }[] = [
  { id: 'raised', label: '凸起浮雕' },
  { id: 'engraved', label: '凹陷刻字' },
  { id: 'flat', label: '平面镶嵌' },
];

function Toggle({ checked, onChange, label, testId }: { checked: boolean; onChange: (checked: boolean) => void; label: string; testId?: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      data-testid={testId}
      className={`toggle ${checked ? 'on' : ''}`}
      onClick={() => onChange(!checked)}
    >
      <span />
    </button>
  );
}

export default function ExportPanel({
  data,
  options,
  palettes,
  palette,
  settings,
  satelliteProvider,
  job,
  exporting,
  exportError,
  onOptionsChange,
  onPaletteChange,
  onSettingsChange,
  onExport,
  onDownload,
}: Props) {
  const min = data ? Math.floor(data.minElevM) : 0;
  const max = data ? Math.max(min + 1, Math.ceil(data.maxElevM)) : 1000;
  const progress = Math.max(0, Math.min(100, (job?.progress || 0) <= 1 ? (job?.progress || 0) * 100 : job?.progress || 0));
  const complete = !!job && ['done', 'complete', 'completed', 'success', 'succeeded', 'finished'].includes(job.status.toLowerCase());
  const baseRing = options.baseRing;

  const updateThreshold = (index: number, value: number) => {
    const next = [...options.thresholdsM];
    const lower = index > 0 ? next[index - 1] + 1 : min;
    const upper = index < next.length - 1 ? next[index + 1] - 1 : max;
    next[index] = Math.max(lower, Math.min(upper, value));
    onOptionsChange({ thresholdsM: next });
  };

  const updateColor = (index: number, value: string) => {
    const next = [...options.customColors];
    next[index] = value;
    onOptionsChange({ customColors: next });
  };

  const updateBaseRing = (patch: Partial<BaseRingOptions>) => {
    onOptionsChange({ baseRing: { ...baseRing, ...patch } });
  };

  const specSummary = useMemo(() => {
    const uniqueHex = new Set<string>();
    palette.terrain_colors.forEach(([, fallback], idx) => {
      uniqueHex.add((options.customColors[idx] || fallback).toUpperCase());
    });
    if (palette.water_color && options.showWater) {
      uniqueHex.add((options.customColors[palette.terrain_colors.length] || palette.water_color[1]).toUpperCase());
    }
    if (baseRing.enabled) {
      uniqueHex.add(baseRing.ringColor.toUpperCase());
      uniqueHex.add(baseRing.textColor.toUpperCase());
    }

    if (!data) {
      return {
        dimensions: `${options.modelSizeMm} × ${options.modelSizeMm} × ${options.baseMm} mm`,
        scaleLabel: '待预览',
        colorCount: uniqueHex.size,
      };
    }

    const maxGroundM = Math.max(data.groundWidthM, data.groundHeightM);
    const scale = options.modelSizeMm / Math.max(1, maxGroundM);
    const innerW = data.groundWidthM * scale;
    const innerD = data.groundHeightM * scale;
    const reliefMm = (data.maxElevM - data.minElevM) * scale * options.zScale;

    let footW = innerW;
    let footD = innerD;
    if (options.shapeMode === 'circle') {
      const d = Math.min(innerW, innerD);
      footW = d;
      footD = d;
    } else if (options.shapeMode === 'hexagon') {
      const r = Math.min(innerW / Math.sqrt(3), innerD / 2);
      footW = r * Math.sqrt(3);
      footD = r * 2;
    }

    const outerW = footW + (baseRing.enabled ? baseRing.widthMm * 2 : 0);
    const outerD = footD + (baseRing.enabled ? (options.shapeMode === 'hexagon' ? (baseRing.widthMm * 4) / Math.sqrt(3) : baseRing.widthMm * 2) : 0);
    const ringTop = baseRing.enabled ? baseRing.heightMm + (baseRing.style === 'raised' ? baseRing.textHeightMm : 0) : 0;
    const totalH = Math.max(options.baseMm + reliefMm, ringTop);
    const scaleDenom = Math.max(1, Math.round((maxGroundM * 1000) / options.modelSizeMm));

    return {
      dimensions: `${outerW.toFixed(1)} × ${outerD.toFixed(1)} × ${totalH.toFixed(1)} mm`,
      scaleLabel: `1 : ${formatNumber(scaleDenom)}`,
      colorCount: uniqueHex.size,
    };
  }, [baseRing, data, options, palette]);

  const waterValidation = job?.waterValidation || data?.waterValidation;

  return (
    <aside className="side-panel export-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">03 · CREATE</span><h2>打磨你的作品</h2></div>
        <SlidersHorizontal size={17} className="heading-icon" />
      </div>

      <details className="panel-section accordion" open>
        <summary><span><Palette size={14} />色彩与地貌</span><ChevronDown size={14} /></summary>
        <div className="accordion-content">
          <div className="palette-grid">
            {palettes.map((item) => (
              <button key={item.id} className={item.id === palette.id ? 'active' : ''} onClick={() => onPaletteChange(item.id)} title={item.name}>
                <span className="palette-swatches">{item.terrain_colors.map(([, color], index) => <i key={`${color}-${index}`} style={{ background: color }} />)}</span>
                <span>{item.name.replace(/（.*）/, '')}</span>
                {item.id === palette.id && <Check size={11} />}
              </button>
            ))}
          </div>

          <div className="color-bands">
            {palette.terrain_colors.map(([, defaultColor], index) => (
              <div className="color-band" key={`${palette.id}-${index}`}>
                <label className="color-picker" title="自定义颜色"><input type="color" value={options.customColors[index] || defaultColor} onChange={(event) => updateColor(index, event.target.value)} /><span style={{ background: options.customColors[index] || defaultColor }} /></label>
                <div><span>{bandLabel(index, palette.terrain_colors.length)}</span><small>{index === 0 ? `${formatNumber(min)} m 以上` : `${formatNumber(options.thresholdsM[index - 1] ?? min)} m 以上`}</small></div>
                <code>{(options.customColors[index] || defaultColor).toUpperCase()}</code>
              </div>
            ))}
            {palette.water_color && (
              <div className="color-band water-color-band">
                <label className="color-picker" title="自定义水体颜色"><input type="color" value={options.customColors[palette.terrain_colors.length] || palette.water_color[1]} onChange={(event) => updateColor(palette.terrain_colors.length, event.target.value)} /><span style={{ background: options.customColors[palette.terrain_colors.length] || palette.water_color[1] }} /></label>
                <div><span>水体</span><small>独立分色</small></div>
                <Waves size={14} />
              </div>
            )}
          </div>

          {options.thresholdsM.map((threshold, index) => {
            const total = options.thresholdsM.length;
            const thresholdTitle = total === 1
              ? '地形高程分界'
              : total === 2
                ? (index === 0 ? '低 / 中程分界' : '中 / 高程分界')
                : (['低 / 中低分界', '中低 / 中高分界', '中高 / 高山分界'][index] || `分界 ${index + 1}`);
            return (
              <div className="threshold-control" key={`threshold-${index}`}>
                <div className="range-label"><label htmlFor={`threshold-${index}`}>{thresholdTitle}</label><output>{formatNumber(threshold)} <small>m</small></output></div>
                <input id={`threshold-${index}`} type="range" min={min} max={max} step="1" value={threshold} disabled={!data} onChange={(event) => updateThreshold(index, Number(event.target.value))} />
              </div>
            );
          })}

          <div className="compact-control z-control">
            <div className="range-label"><label htmlFor="z-scale">垂直夸张</label><output>{options.zScale.toFixed(2)}<small>×</small></output></div>
            <input id="z-scale" type="range" min="0.2" max="3.6" step="0.05" value={options.zScale} onChange={(event) => onOptionsChange({ zScale: Number(event.target.value) })} />
          </div>

          <div className="inline-setting contour-setting"><span>预览海拔线<small>仅在屏幕画参考线看海拔（不影响打印模型）</small></span><div className="segmented mini">{[0, 25, 50, 100].map((interval) => <button key={interval} className={options.contourInterval === interval ? 'active' : ''} onClick={() => onOptionsChange({ contourInterval: interval as PreviewOptions['contourInterval'] })}>{interval === 0 ? '不显示' : `${interval}m`}</button>)}</div></div>
          <div className="inline-setting"><span>显示水体<small>实时切换，无需重建</small></span><Toggle label="显示水体" checked={options.showWater} onChange={(showWater) => onOptionsChange({ showWater })} /></div>
        </div>
      </details>

      <details className="panel-section accordion" open>
        <summary><span><Ruler size={14} />打印几何</span><ChevronDown size={14} /></summary>
        <div className="accordion-content">
          <div className="dual-ranges">
            <div className="compact-control"><div className="range-label"><label htmlFor="model-size">模型尺寸</label><output>{options.modelSizeMm}<small>mm</small></output></div><input id="model-size" type="range" min="80" max="300" step="5" value={options.modelSizeMm} onChange={(event) => onOptionsChange({ modelSizeMm: Number(event.target.value) })} /></div>
            <div className="compact-control"><div className="range-label"><label htmlFor="base-size">底座厚度</label><output>{options.baseMm}<small>mm</small></output></div><input id="base-size" type="range" min="2" max="20" step="1" value={options.baseMm} onChange={(event) => onOptionsChange({ baseMm: Number(event.target.value) })} /></div>
          </div>
          <div className="field-stacked"><label>导出网格精度</label><div className="segmented">{([256, 384, 480] as const).map((cols) => <button key={cols} className={settings.cols === cols ? 'active' : ''} onClick={() => onSettingsChange({ cols })}>{cols}<small>{cols === 256 ? '快速' : cols === 384 ? '精细' : '超清'}</small></button>)}</div></div>
          <div className="inline-setting"><span>打印边界去锯齿<small>导出时平滑切分色带边缘</small></span><Toggle label="打印边界去锯齿" checked={settings.smoothContours} onChange={(smoothContours) => onSettingsChange({ smoothContours })} /></div>
          <div className="inline-setting"><span>保留水坝<small>提取 OSM 水坝结构</small></span><Toggle label="保留水坝" checked={settings.includeDams} onChange={(includeDams) => onSettingsChange({ includeDams })} /></div>
          <div className="inline-setting"><span>保留建筑<small>增加网格与导出耗时</small></span><Toggle label="保留建筑" checked={settings.includeBuildings} onChange={(includeBuildings) => onSettingsChange({ includeBuildings })} /></div>

          <div className="basering-box">
            <div className="inline-setting basering-header">
              <span>
                <strong className="basering-title"><CircleDot size={13} />底座外围信息圈</strong>
                <small>在模型外围添加坐标、比例尺与正南朝向底座圈</small>
              </span>
              <Toggle
                label="添加外围信息圈"
                testId="basering-enabled"
                checked={baseRing.enabled}
                onChange={(enabled) => updateBaseRing({ enabled })}
              />
            </div>

            {baseRing.enabled && (
              <div className="basering-controls">
                <div className="dual-ranges">
                  <div className="compact-control">
                    <div className="range-label">
                      <label htmlFor="ring-width">外围宽度</label>
                      <output>{baseRing.widthMm}<small>mm</small></output>
                    </div>
                    <input
                      id="ring-width"
                      aria-label="外围宽度"
                      type="range"
                      min="6"
                      max="24"
                      step="1"
                      value={baseRing.widthMm}
                      onChange={(event) => updateBaseRing({ widthMm: Number(event.target.value) })}
                    />
                  </div>
                  <div className="compact-control">
                    <div className="range-label">
                      <label htmlFor="ring-height">外围高度</label>
                      <output>{baseRing.heightMm.toFixed(1)}<small>mm</small></output>
                    </div>
                    <input
                      id="ring-height"
                      aria-label="外围高度"
                      type="range"
                      min="2"
                      max="15"
                      step="0.5"
                      value={baseRing.heightMm}
                      onChange={(event) => updateBaseRing({ heightMm: Number(event.target.value) })}
                    />
                  </div>
                </div>

                <div className="compact-control">
                  <div className="range-label">
                    <label htmlFor="ring-text-height">文字浮雕高度</label>
                    <output>{baseRing.textHeightMm.toFixed(1)}<small>mm</small></output>
                  </div>
                  <input
                    id="ring-text-height"
                    aria-label="文字浮雕高度"
                    type="range"
                    min="0.3"
                    max="1.5"
                    step="0.1"
                    value={baseRing.textHeightMm}
                    onChange={(event) => updateBaseRing({ textHeightMm: Number(event.target.value) })}
                  />
                </div>

                <div className="field-stacked">
                  <label>工艺样式</label>
                  <div className="segmented mini" role="group" aria-label="外围信息圈样式">
                    {ringStyles.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        data-testid={`basering-style-${item.id}`}
                        className={baseRing.style === item.id ? 'active' : ''}
                        onClick={() => updateBaseRing({ style: item.id })}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="basering-toggles">
                  <div className="inline-setting">
                    <span>显示经纬度</span>
                    <Toggle label="显示经纬度" checked={baseRing.showCoords} onChange={(showCoords) => updateBaseRing({ showCoords })} />
                  </div>
                  <div className="inline-setting">
                    <span>显示比例尺</span>
                    <Toggle label="显示比例尺" checked={baseRing.showScale} onChange={(showScale) => updateBaseRing({ showScale })} />
                  </div>
                  <div className="inline-setting">
                    <span>显示正南朝向</span>
                    <Toggle label="显示正南朝向" checked={baseRing.showSouth} onChange={(showSouth) => updateBaseRing({ showSouth })} />
                  </div>
                </div>

                <div className="field-stacked basering-label-field">
                  <label htmlFor="ring-custom-label">自定义铭文（可选，最多 24 字）</label>
                  <input
                    id="ring-custom-label"
                    aria-label="自定义铭文"
                    type="text"
                    maxLength={24}
                    placeholder="例如：清原 · 2026"
                    value={baseRing.customLabel}
                    onChange={(event) => updateBaseRing({ customLabel: event.target.value.slice(0, 24) })}
                  />
                </div>

                <div className="basering-colors">
                  <div className="color-band">
                    <label className="color-picker" title="外围环颜色">
                      <input
                        aria-label="外围环颜色"
                        type="color"
                        value={baseRing.ringColor}
                        onChange={(event) => updateBaseRing({ ringColor: event.target.value })}
                      />
                      <span style={{ background: baseRing.ringColor }} />
                    </label>
                    <div><span>环体颜色</span><small>底座框</small></div>
                    <code>{baseRing.ringColor.toUpperCase()}</code>
                  </div>
                  <div className="color-band">
                    <label className="color-picker" title="铭文颜色">
                      <input
                        aria-label="铭文颜色"
                        type="color"
                        value={baseRing.textColor}
                        onChange={(event) => updateBaseRing({ textColor: event.target.value })}
                      />
                      <span style={{ background: baseRing.textColor }} />
                    </label>
                    <div><span>铭文颜色</span><small>文字/刻度</small></div>
                    <code>{baseRing.textColor.toUpperCase()}</code>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </details>

      <details className="panel-section accordion export-section" open>
        <summary><span><Download size={14} />导出模型</span><ChevronDown size={14} /></summary>
        <div className="accordion-content">
          <div className="print-spec-card" data-testid="print-spec-card">
            <div className="spec-row"><span>成品尺寸</span><strong>{specSummary.dimensions}</strong></div>
            <div className="spec-row"><span>水平比例尺</span><strong>{specSummary.scaleLabel}</strong></div>
            <div className="spec-row"><span>活跃耗材色</span><strong>{specSummary.colorCount} 色</strong></div>
            {waterValidation && waterValidation.flatWaterCount > 0 && (
              <div className={`spec-row spec-water ${waterValidation.passed ? 'passed' : 'failed'}`}>
                <span>水面校验</span>
                <strong>
                  {waterValidation.passed ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
                  {waterValidation.passed ? '水面水平校验通过' : '水面未完全水平'}
                </strong>
              </div>
            )}
          </div>

          <div className="format-list">
            {formatOptions.map(({ id, name, detail, icon: Icon }) => {
              const satLabel = satelliteProvider === 'jl1' ? '吉林一号 0.5m' : satelliteProvider === 'esri' ? 'Esri 高清' : 'Sentinel-2 10m';
              const effectiveDetail = id === 'glb-satellite' ? `内嵌 ${satLabel} 卫星纹理，适合数字展示` : detail;
              return (
                <button key={id} className={settings.format === id ? 'active' : ''} onClick={() => onSettingsChange({ format: id })}><Icon size={17} /><span><strong>{name}{id === '3mf' && <em>推荐</em>}</strong><small>{effectiveDetail}</small></span><i className="radio-dot">{settings.format === id && <span />}</i></button>
              );
            })}
          </div>

          {(exporting || (job && !complete)) && (
            <div className="job-progress">
              <div><span><LoaderCircle size={13} className="spin" />{job?.stage || (job?.status === 'running' ? '正在构建打印网格' : '正在创建导出任务')}</span><strong>{Math.round(progress)}%</strong></div>
              <div className="progress-track"><span style={{ width: `${Math.max(3, progress)}%` }} /></div>
              <p>{job?.message || '服务器正在构建闭合打印网格…'}</p>
              {job?.logs && job.logs.length > 0 && <ExecutionLogs logs={job.logs} compact />}
            </div>
          )}
          {complete && job && (
            <button className="download-ready" onClick={onDownload}>
              <CheckCircle2 size={20} /><span><strong>模型已就绪</strong><small>{job.filename || `GeoRelief_Terrain.${settings.format === 'glb-satellite' ? 'glb' : settings.format}`}{job.bytes ? ` · ${formatBytes(job.bytes)}` : ''}</small></span><Download size={16} />
            </button>
          )}
          {exportError && <div className="export-error"><Info size={14} /><span>{exportError}</span></div>}

          <button className="primary-button export-button" onClick={onExport} disabled={exporting || !data}>
            {exporting ? <LoaderCircle size={17} className="spin" /> : complete ? <Download size={17} /> : <Box size={17} />}
            {exporting ? '正在导出模型…' : complete ? '再次下载模型' : '导出并下载模型'}
          </button>
          {!data && <p className="export-disabled-hint">请先生成 3D 地形预览</p>}
          {settings.format === '3mf' ? (
            <div className="bambu-tip"><PackageOpen size={16} /><p><strong>Bambu Studio 导入提示</strong><span>下载后直接打开或拖入 Bambu Studio，弹窗选择「Append」即可保留多色配置。</span></p></div>
          ) : <p className="export-footnote"><Layers size={12} />预计约 {formatNumber((settings.cols - 1) ** 2 * 2 / 10000, 1)} 万顶面三角面</p>}
        </div>
      </details>
      <div className="panel-footnote"><Settings2 size={12} /><span>打印参数仅影响导出<br />预览调整不会重新请求数据</span></div>
    </aside>
  );
}
