# Proposal

## Why

当前 GeoRelief 在切换自定义坐标或拖拽地图选区时，地点名称与导出文件名仍错误沿用初始值 `"蒲石河"`；3D 视口指南针在跨越正北 `350°↔10°` 时因角度取模与 CSS 线性过渡产生接近 360° 的跳变；清原抽水蓄能电站上水库等高位蓄水区因 GLO-30 DEM 早于水库蓄水期，高程落差超过 `12 m` 而被误判为 `"river"`，导致水面倾斜且与山体混色。此外，用户需要本地浏览器地址收藏夹、可实时预览与导出的底座外围信息圈（经纬度、比例尺、正南朝向、自定义铭文），并结合参考视频 `BV1vWJv6GENP` 的可控亮点（智能坐标/跨度快速跳转、打印规格与耗材汇总卡），同时完成独立仓库拆分与公开 GitHub 发布。

## What Changes

- **R2 缺陷修复与水体校验**：
  - 修复前端选区中心/地图拖拽后的地点命名跟踪，新增坐标回退命名、反地理编码（`/api/reverse-geocode`）、在线编辑地点名称及导出任务统一重置逻辑，确保导出标题与文件名不再错误沿用 `"蒲石河"`。
  - 修复 3D 视口指南针绑定逻辑：基于相机逆矩阵将世界正北 `(0, 0, -1)` 投影至屏幕空间，采用最短路径连续角度解缠并移除 `.compass-dial` CSS `transition` 延迟，消除 `350°↔10°` 跨零点跳变。
  - 修复水体分类与水平压平：改进 NDWI 陡壁阈值、空洞填充与基于形态学半宽/紧凑度的水库 `"flat"` 判别；修复 OSM 水库命名优先序；在 `engine.py` 与预览载荷中对平滑水体支持域精确压平并逐面追踪水体 ID，同时在预览与导出后执行水体水平校验（`waterValidation`）。
- **R3 本地收藏与底座外围信息圈**：
  - 新增基于 `localStorage`（键 `georelief.favorites.v1`）的常用地点收藏夹，支持添加、刷新保留、一键切换选区与删除。
  - 新增底座外围信息圈能力（支持 `rect` / `rect43` / `circle` / `hexagon`，以及 `raised` / `engraved` / `flat` 三种立体工艺），支持经纬度、比例尺、正南朝向（`▼ 南 S`）与可选自定义铭文，前端实时 3D 预览并与后端闭环 2-流形多格式导出（`3mf` / `stl` / `glb` / `glb-satellite`）保持一致。
- **R5 视频灵感可控亮点**：
  - 新增智能坐标与跨度快速解析器（如 `124.679, 42.1419 6.8km`、`42.1419°N, 124.679°E`），支持搜索框直接回车跳转。
  - 新增打印尺寸、水平比例尺、活跃耗材色数与水体校验汇总卡，并将参考视频其余功能建议整理至 `docs/aira-video-analysis.md`。
- **R4 仓库拆分、文档更新与公开 GitHub 发布（非本阶段代码范围外，列入里程碑收尾）**：
  - 更新路径文档引用，确认 `/workspace/VibeCoding/geo-relief` 已清理，构建并完成全量后端单测与无头浏览器 E2E 验收后，发布公开仓库 `loveliveao/geo-relief`。

### Non-Goals

- 保持非商用与零专有依赖原则：不调用 Aira API、不复制 Aira 资源包、不引入 `s2cloudless`（CC BY-NC-SA）。
- 不在本轮实现 GPX/KML 路线导入挤出、底面磁铁凹槽（`Φ8×3 mm`）、多块拼图切分、卫星 K-Means 四色量化或本地 LLM 参数助手（仅纳入 `docs/aira-video-analysis.md` 后续建议清单）。
- 不破坏现有 `/api/health`、`/api/geocode`、`/api/preview`、`/api/preview/jobs`、`/api/satellite`、`/api/export`、`/api/jobs/{jobId}`、`/api/jobs/{jobId}/download` 请求与响应的向后兼容性。

## Capabilities

### New Capabilities
- `location-and-compass`: 选区地点命名自动跟踪、坐标快速跳转、反地理编码与 3D 视口指南针连续无跳变绑定。
- `water-flattening-validation`: 水库/湖泊水体形态学与光谱识别、全支持域水平压平（预览与导出一致）及生成后水体水平校验。
- `favorites-and-base-ring`: 浏览器 `localStorage` 地址收藏管理，以及支持多形状与多工艺的底座外围信息圈实时 3D 预览与闭环 2-流形导出。

### Modified Capabilities
<!-- 初始规范建立，无既有 openspec/specs/ 条目修改 -->

## Impact

- **后端 (`server/`)**：`data_fetcher.py`、`engine.py`、`base_ring.py`（新增）、`app.py`、`tests/test_api.py`。
- **前端 (`web/src/`)**：`types.ts`、`geo.ts`、`favorites.ts`（新增）、`api.ts`、`App.tsx`、`styles.css`、`components/SelectionPanel.tsx`、`components/TerrainViewport.tsx`、`components/ExportPanel.tsx`、`three/TerrainEngine.ts`。
- **文档与验证 (`docs/`, `verify/`)**：`README.md`、`docs/project-handoff.md`、`data/README.md`、`docs/aira-video-analysis.md`（新增）、`verify/e2e_webapp.mjs`（新增）。
