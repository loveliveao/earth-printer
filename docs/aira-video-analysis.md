# Bilibili 参考视频分析与可控亮点落地报告（Aira / `BV1vWJv6GENP`）

> **调研对象**：Bilibili 视频 [`BV1vWJv6GENP`](https://www.bilibili.com/video/BV1vWJv6GENP)（《地球任何一个地方真实地貌生成器，一键3D打印！》，UP 主：`咔哧一下_Cliclack`，展示 Realoptima **Aira** 地形生成器 / MakerWorld 众筹 #410）
> **交叉佐证**：本地只读技术拆解 [`research/aira-teardown.md`](../research/aira-teardown.md)（前端 Bundle / i18n / 管线参数取证）
> **合规边界**：严格坚持**非商用、零 Aira 接口调用、零 Aira 素材/代码复制、不使用 EOX `s2cloudless`（CC BY-NC-SA）**；全部功能基于 **Copernicus DEM GLO-30**、**Sentinel-2 L2A（AWS Earth Search）**、**OpenStreetMap** 及本地开源栈（FastAPI / Shapely / Matplotlib TextPath / Three.js / MapLibre GL）独立实现。

---

## 1. 参考视频核心设计与 UX 亮点总结（Design & UX Highlights）

结合 `BV1vWJv6GENP` 演示内容与 `research/aira-teardown.md` 实测拆解，Aira 之所以具备很强的「开箱即用 + 成品纪念感」，主要来自以下 6 项设计要素：

| # | 观察到的亮点 | 具体表现与用户价值 | GeoRelief 当前覆盖状态 |
|---|---|---|---|
| 1 | **台阶式底座外围信息圈（Baseplate Collar）** | 在模型外周增设一圈简洁底座框，直观展示经纬度坐标、比例尺、正南/指北方向与日期/纪念铭文，极大提升桌面摆件与礼物属性。 | ✅ **本轮已完整实现**（R3.2） |
| 2 | **四形态框选器 + 矩阵取景（4-Shape Selector）** | 直接在卫星/地形底图上切换 `1:1` 矩形、`4:3` 矩形、圆形、正六边形选区，所见即所得。 | ✅ **已具备**（`rect` / `rect43` / `circle` / `hexagon`） |
| 3 | **坐标直达与自然语言检索（Coordinate / NL Entry）** | 用户粘贴经纬度或输入描述即可直达目标山河并进入 3D 预览，减少反复拖拽地图与切换地名搜索的摩擦。 | ✅ **本轮已实现智能坐标与跨度直达**（R5 亮点） |
| 4 | **AMS 耗材槽位条与成品规格摘要（Print Spec Breakdown）** | 在 3D 视口旁清晰列出成品物理尺寸（mm）、比例尺与多色耗材槽数量，降低切片前心理预期误差。 | ✅ **本轮已实现实时打印规格卡**（R5 亮点） |
| 5 | **GPX / KML 徒步轨迹挤出（Trail Extrusion）** | 上传户外 GPX/KML 路线后在地形表面叠加立体彩色路径带，适合越野跑、登山纪念模型。 | 📋 **纳入后续建议清单（P1）** |
| 6 | **底面磁铁预留孔（Bottom Magnet Recess）** | 底座背面开出 `Φ8 × 3 mm` 圆形凹槽，打印完成后直接嵌磁铁做成地形冰箱贴。 | 📋 **纳入后续建议清单（P1）** |

---

## 2. 本轮已落地的可控亮点（Implemented Controllable Highlights）

在不引入外部闭源依赖、不破坏现有 API 兼容性的前提下，本轮聚焦以下 **3 项高性价比、改动完全可控** 的亮点并完成端到端实现与验证：

### 亮点 A：底座外围信息圈（Baseplate Peripheral Info Ring）
- **实时参数与样式（`web/src/components/ExportPanel.tsx` & `web/src/three/TerrainEngine.ts`）**：
  - 开关：`添加外围信息圈`（默认关闭，向后兼容既有导出）。
  - 几何参数：外围宽度 `widthMm`（`6–24 mm`）、外围高度 `heightMm`（`2–15 mm`）、文字浮雕高度/刻深 `textHeightMm`（`0.3–1.5 mm`）、环体色 `ringColor` 与铭文色 `textColor`。
  - 三种制造工艺：`raised`（凸起浮雕）、`engraved`（凹陷刻字）、`flat`（平面多色镶嵌）。
  - 四项可开关信息：`showCoords`（中心经纬度）、`showScale`（跨度 + `1:N` 比例尺 + 比例尺标尺）、`showSouth`（`▼ 南 S` 正南指向标）与 `customLabel`（可选自定义短铭文，最多 24 字符）。
- **全形状排版适配 & 严格 2-流形导出（`server/base_ring.py` & `server/engine.py`）**：
  - 适配 `rect`、`rect43`、`circle`（沿圆环切线逐字弧形排布）与 `hexagon`（沿六边形直边与南角对齐）；
  - 后端使用 `matplotlib.textpath.TextPath`（`NotoSansCJK-Regular.ttc` / `DejaVu Sans`）结合 even-odd 奇偶校验重建中空字孔（保留 `'O'`、`'0'`、`'8'`、`'南'` 等内孔），与 `ring_2d` 布尔求差/拉伸并内缩 `0.15 mm` 与地形底座无缝融合；
  - 保证 `3mf`（`<basematerials>` + `<m:colorgroup>`）、`stl`、`glb`、`glb-satellite` 全部满足闭合 2-流形约束（`check_manifold == (0, 0)`），同时前端 Three.js 视口 `<16 ms` 即时响应滑块调整。

### 亮点 B：智能坐标与跨度直达解析器（Smart Coordinate & Span Quick-Jump Parser）
- **实现位置**：`web/src/geo.ts`（`parseCoordinateInput`）与 `web/src/components/SelectionPanel.tsx`。
- **支持格式**：
  - 经纬度逗号/空格分隔：`124.679, 42.1419`、`42.1419, 124.679`；
  - 附带跨度：`124.679 42.1419 6.8km`、`124.679, 42.1419 6.8公里`；
  - 带方向后缀/度号：`42.1419°N, 124.679°E`。
- **交互闭环**：
  - 搜索框识别出有效坐标后，下拉栏置顶展示「跳转至坐标 …（可选跨度）」快捷项，按 `Enter` 即刻定位并自动触发异步反向地名解析（`GET /api/reverse-geocode`，离线/超时自动保留精确坐标名，不再错误沿用默认地名）。

### 亮点 C：实时打印规格与耗材汇总卡片（Live Print & Filament Spec Summary Card）
- **实现位置**：`web/src/components/ExportPanel.tsx`（`data-testid="print-spec-card"`）。
- **实时联动指标**：
  - **成品尺寸（`W × D × H mm`）**：综合 `modelSizeMm`、`baseMm`、`zScale`、裁剪形状（正方形/4:3/圆形/六边形）及底座外围信息圈外扩尺寸与凸起高度实时计算；
  - **水平比例尺（`1 : N`）**：基于地面实际跨度与物理打印边长即时换算；
  - **活跃耗材色（`N 色`）**：根据当前调色板、水体开关与外围环/铭文色自动去重统计所需 AMS 槽位数；
  - **水面校验状态（`waterValidation`）**：当选区包含平水体（如水库/湖泊）时，直接展示「水面水平校验通过 / 水面未完全水平」状态反馈。

---

## 3. 后续建议清单（Prioritized Future Recommendations Backlog）

以下特性具有明确的产品价值，但为保持本轮迭代聚焦与可控暂不实现，按投入产出比排列供后续迭代规划：

| 优先级 | 建议特性 | 实现思路（开放技术栈） | 预计范围 |
|---|---|---|---|
| **P1** | **GPX / KML 徒步轨迹导入与 3D 路径挤出** | 前端解析 `.gpx` / `.kml` 轨迹点序列（`DOMParser`），投影至选区 DEM 栅格并做高斯平滑，后端沿轨迹生成独立着色挤出棱带（与水体/山体共形或微抬高 `0.6–1.2 mm`）并参与 2-流形校验。 | `web/` + `server/engine.py` |
| **P1** | **底部冰箱贴磁铁预留孔（`Φ8 × 3 mm`）** | 在 `ExportPanel` 增加开关与孔径/孔深预设（默认 `Φ8 × 3 mm`，兼容 `Φ6` / `Φ10`），在 `extrude_closed_solid` 底面中心执行带公差（`+0.2 mm`）的闭合内凹圆柱腔体建模，确保无底面破洞。 | `server/engine.py` + `web/` |
| **P2** | **多块矩阵拼图切分（Multi-Tile Matrix `2×2` / `3×3`）** | 将大范围 AOI 按矩形或六边形密铺网格自动拆分为多块 `≤ 250 mm` 打印件，统一共享高程极值基准 `min_relief_m` 以保证拼接高度对齐，自动打包多 `.3mf` + 编号位置导览图（SVG/PNG）为 `.zip`。 | `server/app.py` + `server/engine.py` |
| **P2** | **卫星影像 K-Means 四色量化材质（可选风格）** | 在 Web Worker 或服务端对 Sentinel-2 L2A TCI 影像执行 `k-means (k=4, iter=10)` 聚类生成 4 色低饱和调色板，作为「高程分色」之外的可选着色模式（保留语义水体覆盖）。 | `web/src/` / `server/` |
| **P3** | **可选本地 / BYOK 自然语言参数助手（NL Copilot）** | 允许用户自填本地 Ollama 或兼容 OpenAI 接口 Key（绝不绑定闭源计费服务），将「帮我做长白山天池 10km 六边形雪山底座」解析为 `{location, spanKm, shapeMode, paletteId, zScale, baseRing}` 结构化参数。 | `web/` + 可选 `server/` 代理 |

---

## 4. 数据与版权边界重申

- **DEM**：Copernicus DEM GLO-30（AWS Open Data，免 Key，可商用，需保留 ESA/DLR/Airbus 署名）。
- **卫星影像**：Copernicus Sentinel-2 L2A TCI / B03 / B08（Element84 Earth Search STAC + AWS COG，免 Key，可商用，需署名）。
- **矢量地名与水体**：OpenStreetMap Nominatim / Overpass（ODbL 需署名）。
- **明确排除**：不调用 Aira 任何 API、不复用 Aira 前端资源或文案资产、不使用非商用许可的 EOX `s2cloudless`。
