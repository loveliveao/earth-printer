# Design

## Context

GeoRelief 当前采用 FastAPI 后端（`server/app.py`、`server/data_fetcher.py`、`server/engine.py`）与 React + Vite + Three.js 前端（`web/src/`）。面向 3D 打印导出 `3mf` / `stl` / `glb` / `glb-satellite` 时，所有导出网格均需满足闭环 2-流形约束（`check_manifold(faces) == (0, 0)`）。本设计聚焦修复 R2 三类核心缺陷、落地 R3 本地收藏与底座外围信息圈，并集成 R5 选中可控亮点。

## Goals / Non-Goals

**Goals:**
- 彻底消除自定义坐标或拖拽选区时 `locationName` 与导出文件名滞留在 `"蒲石河"` 的缺陷，支持坐标回退命名、离线安全反地理编码及在线可编辑名称。
- 实现 3D 指南针与相机视图空间正北向的严格 1:1 连续绑定，跨越 `350°↔10°` 时单步角位移 `< 30°` 且零 CSS 过渡滞后。
- 修复清原上水库（`124.679, 42.1419, 6.8 km`）水体被误判为 `"river"` 与山体着色的问题，确保预览与导出结果的水面严格水平，并输出可量化的 `waterValidation` 校验报告。
- 提供 `localStorage` 收藏夹与支持 `rect`/`rect43`/`circle`/`hexagon` 及 `raised`/`engraved`/`flat` 的底座外围信息圈（前端 `<16ms` 实时预览 + 后端 2-流形精确导出）。
- 通过文件所有权切分（M1 后端 vs M2 前端）保证并行实现无冲突。

**Non-Goals:**
- 不改变现有公开 API 必填字段与默认行为（新增字段均为可选且默认保持原行为）。
- 不实现 GPX/KML、磁铁凹槽、拼图切分等超出本轮可控范围的拓展功能。

## Decisions

### 1. 地点命名跟踪与导出任务失效重置（`location-and-compass`）
- **决策**：在 `web/src/geo.ts` 新增 `formatCoordinateName(lon, lat)` 与 `parseCoordinateInput(raw)`；在 `web/src/App.tsx` 引入 `namedAnchorRef` 与统一的 `resetExportJob()`（替代仅清理终态的 `clearStaleJob()`）。
- **机制**：
  - 经纬度输入框在 `SelectionPanel.tsx` 使用本地草稿字符串 `lonDraft`/`latDraft`，仅在 `Enter` 或 `onBlur` 且数值有效有限时提交，防止清空输入触发 `Number("") === 0` 跳转。
  - 当 `changeCenter` 或地图拖拽 `updateBounds` 偏离 `namedAnchorRef` 超过 `0.003°`（约 330m）且用户未手动改名时，立即将 `locationName` 更新为 `formatCoordinateName`（或匹配 0.001° 内预设名），随后经 450ms 防抖调用 `/api/reverse-geocode?lon=&lat=`（受 `AbortController` 保护，超时/离线静默回退坐标名）。
  - 任一 `bounds`、`locationName`、`waterMode`、`options`、`settings` 变更均调用 `resetExportJob()`，递增 `pollGeneration` 并清空进行中或已完成的旧任务。
  - 前后端 `buildExportTitle` / `_sanitize_title` 均将连续下划线折叠为单 `_`，保证文件名清晰一致。

### 2. 指南针相机矩阵投影与连续角度解缠（`location-and-compass`）
- **决策**：弃用 `atan2(offset.x, offset.z)` 取模 `[0, 360)` 与 `.compass-dial` 的 `transition: transform .12s linear`。
- **机制**：
  - 在 `TerrainEngine.ts` 中通过 `new THREE.Vector3(0, 0, -1).transformDirection(this.camera.matrixWorldInverse)` 获取世界正北在相机屏幕平面内的真实投影方向，计算 `rawAzimuthDeg ∈ [0, 360)`。
  - 基于上一次连续角度 `lastCameraState.azimuthDeg`，按双取模最短有向角差 `delta ∈ [-180, 180)` 累加得到连续非回绕的 `azimuthDeg`（如 `350° -> 360° -> 370°`），同时保留 `azimuthWrappedDeg` 供辅助读数与测试断言。
  - 将 `.compass-dial` 设为 `transition: none`，使 CSS `rotate(${azimuthDeg}deg)` 与 `OrbitControls` 每帧渲染严格 1:1 同步。

### 3. 水库判别、精确水体支持域压平与水平校验（`water-flattening-validation`）
- **根因决策**：Copernicus GLO-30 DEM 早于清原抽水蓄能电站蓄水期，库区内存在 `18m–62m` 原始山谷高差，原规则 `p90 - p10 < 12.0` 将水库误判为 `"river"`；同时 `slope >= 35°` 阈值在陡峭库岸造成空洞，且 `engine.py` 仅压平原始二值掩膜 `m` 而未压平高斯平滑扩展区 `phi >= 0`。
- **机制**：
  - **光谱与坡度规则（`data_fetcher.py`）**：保留弱水体 `<15°` 限制，放宽中强水体至 `<35°`，强水体 `ndwi >= 0.25` 放宽至 `<55°`。
  - **形态学水库分类**：对强连通水体分量计算内切半宽 `max_halfwidth_m`、紧凑度 `compactness` 及贯通边界窄河守卫 `is_edge_to_edge_river`；满足 `p90 - p10 < 12.0` 或（强分量且非贯通窄河且 `max_halfwidth_m >= 110m` 或 `compactness >= 0.18 && area >= 40000m²`）时判为 `"flat"`，填充 `<=25` 像素内部空洞。
  - **库岸水位估算**：抽取 `compute_flat_level_m(dem, mask)`——高差 `<12m` 取中位数；`>=12m` 时取外环 `bank` 第 25 百分位与内部第 80 百分位较小值（并下限钳位至内部中位数），对齐坝顶/库岸水位。
  - **OSM 修复**：`_water_kind` 优先匹配水库/湖泊关键字（`"水库"`, `"湖"`, `"reservoir"` 等）再匹配 `"河"`/`"溪"`，避免 `"蒲石河水库"` 误判为 `"river"`；`dem` 可用时一并填充 `level_m`。
  - **严格压平与面片归属追踪（`engine.py` & `app.py`）**：先计算 `water_phis`，将 `flat_support = m | (phi >= 0)` 全部压平至 `lvl`（并保留相邻水体 `>=1` 像元隔离及 2 像元库岸抬升），之后再计算 `min_relief_m` 与 `gz_mm`。在每次 `split_top_sheet_by_scalar` 中传播 `face_body_ids`，并在分割后强制 `flat` 水体所有顶点 `z = z_pin`；对于 `smooth_contours=False`，仅当三角形三顶点均位于 `flat_support` 时才着色并标记为该水体。
  - **水平校验**：新增 `validate_water_flatness(..., tolerance_mm=0.02)`，统计每个 `"flat"` 水体的最大单面 Z 跨度与整体 Z 跨度，写入 `meta["water_validation"]`、导出结果 `waterValidation` 与预览载荷 `waterValidation`（预览基于 DEM 方差 `<= 0.05m`），并在前端视口与导出面板展示状态。

### 4. 浏览器收藏夹与底座外围信息圈（`favorites-and-base-ring`）
- **收藏夹**：`web/src/favorites.ts` 管理键 `'georelief.favorites.v1'`，加载时严格校验数据结构并做 `try/catch` 兜底；`SelectionPanel.tsx` 通过已有/新增的 `"地点名称"` 输入框配合 `"收藏当前"` 完成保存，无需 `window.prompt()`。
- **底座外围信息圈协议**：在 `PreviewOptions.baseRing` 与 `ExportRequest.baseRing`（默认 `enabled=False`）中统一 `widthMm (6..24)`、`heightMm (2..15)`、`textHeightMm (0.3..1.5)`、`style (raised/engraved/flat)`、`showCoords`、`showScale`、`showSouth`、`customLabel`、`ringColor`、`textColor`。
- **后端几何生成（`server/base_ring.py` + `server/engine.py`）**：
  - 外围环带与主体周边保持 `0.15 mm` 内向搭接，形成无间隙闭环底座。
  - 使用 `matplotlib.textpath.TextPath`（优先 `NotoSansCJK-Regular.ttc`，回退 `DejaVu Sans`）提取字形环，利用对称差（`symmetric_difference`）严格还原奇偶孔洞，裁剪至 `ring_2d.buffer(-0.4)` 安全内缩区。
  - 按形状定制排版：矩形在南北边布局；圆形按中径 `R_mid` 逐字沿切线圆弧排版；尖顶六边形沿平直斜边排版并将正南 `▼ 南 S` 徽章置于南端内凹安全区。
  - 三种工艺均通过 `_prism` / `constrained_delaunay_triangles` 生成闭环 2-流形实体：`raised` 凸起文字实体；`flat` 差集顶面 + 齐平镶嵌实体；`engraved` 采用双层阶梯实体（底盘 `z ∈ [0, z_recess]` + 上层镂空领圈 `z ∈ [z_recess - 0.05, H]`），彻底规避脆弱布尔孔洞顶点缝合风险。
  - `export_glb_bytes` 针对侧面/底座按颜色槽拆分为独立 PBR 材质，确保 `glb` / `glb-satellite` 准确呈现 `ringColor` 与 `textColor`。
- **前端实时预览（`web/src/three/TerrainEngine.ts`）**：
  - 基于当前形状生成环形 `ExtrudeGeometry`，将顶面 UV 归一化映射至外接框 `[0, 1]`，配合高 DPI `CanvasTexture` + `bumpMap` 及实体 3D 正南箭头网格实现 `<16ms` 实时滑块刷新；当 `baseRing.enabled` 为 `true` 时隐藏原 `pedestalLip` 避免碰撞。

## Risks / Trade-offs

- **Nominatim 外网依赖**：离线或高延迟网络下 `/api/reverse-geocode` 可能超时。**缓解**：设置 4 秒超时 + 7 天磁盘缓存，失败返回 `None` 并由前端保留高精度坐标命名，绝不阻断预览或回退 `"蒲石河"`。
- **CJK 字体在不同容器环境的可用性**：若部分环境缺失 `NotoSansCJK-Regular.ttc`，中文字符可能需回退字体。**缓解**：按已知 CJK 字体路径列表探测并回退 `DejaVu Sans`，对无法渲染字符做安全跳过并保留几何连通。
- **底座文字布尔运算流形风险**：复杂中文嵌套笔画布尔求差易产生退化边。**缓解**：对 `ring_2d.buffer(-0.4)` 做安全裁剪、奇偶孔洞 `symmetric_difference` 重建与 `engraved` 双层实体构造，并通过 `check_manifold == (0, 0)` 矩阵单测全覆盖。
