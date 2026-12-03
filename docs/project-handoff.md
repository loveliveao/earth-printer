# 蒲石河地形项目 · 沉淀与交接

> 更新时间：2026-12-02  
> 状态：**已升级并拆分为独立公开仓库**。历史离线打印版已完成并交付（`-fine` → `smooth-v2` → `clean-v3` → `clean-v4` → `clean-v5` → `clean-v6`）；2026-12-02 已接入 `onespec`/`openspec` 规范开发流程，完成 Web 平台多地点命名同步、连续防跳变指南针、水库水平压平与校验、LocalStorage 收藏、底座外围信息圈实时编辑与流形导出，以及参考视频（`BV1vWJv6GENP`）可控亮点落地。  
> 工作目录：`/workspace/geo-relief`（已从 `VibeCoding` 拆分独立）  
> 仓库地址：<https://github.com/loveliveao/earth-printer>

## 1. 项目目标

参照 [Aira](https://aira.realoptima.cn/) 的“真实地形生成 + 卫星贴图 + 3D 打印导出”效果，为**辽宁蒲石河抽水蓄能有限公司**（辽宁省丹东市宽甸县长甸镇，4×300 MW = 1200 MW）生成可交互、可打印的真实地形模型，并额外做到**山体 / 水体 / 建筑物 / 道路四色打印**。

硬约束：

- 不接 Aira API、不登录、不复制其素材；
- 全部使用公开、免 key、可商用的数据；
- 不使用 EOX s2cloudless（CC BY-NC-SA，非商用）；
- 模型仅供可视化/展示打印，不作为测绘或工程设计成果。

## 2. 最快使用入口

| 需求 | 用哪个文件 |
| --- | --- |
| 只想看看 3D 地形 | [geo-relief-pushihe-3d.html](../geo-relief-pushihe-3d.html)（单文件 1.56 MB，双击即开，0 外部请求） |
| 完整交互查看器 | [viewer/index.html](../viewer/index.html)（three.js 本地打包，0 CDN） |
| 原始四格式模型 | [out/](../out/)：`geo-relief-pushihe.3mf / .glb / .stl / .obj + .mtl` |
| 四色打印（satprint 原结构） | [out/geo-relief-pushihe-4color.3mf](../out/geo-relief-pushihe-4color.3mf) |
| **Bambu Studio 四色（优先）** | [out/geo-relief-pushihe-4color-bambu-aira-single.3mf](../out/geo-relief-pushihe-4color-bambu-aira-single.3mf) |
| **最新推荐（clean-v6，2026-12-01）** | [out/geo-relief-pushihe-v6.3mf](../out/geo-relief-pushihe-v6.3mf) |
| clean-v6 备选（Terrain/Dams 2 顶层对象） | [out/geo-relief-pushihe-v6-parts.3mf](../out/geo-relief-pushihe-v6-parts.3mf) |
| clean-v6 完整说明 | [print/README-v6.md](../print/README-v6.md) |
| 上一版 clean-v5 | [out/geo-relief-pushihe-v5.3mf](../out/geo-relief-pushihe-v5.3mf)（[README-v5.md](../print/README-v5.md)） |
| 上一版 clean-v4 | [out/geo-relief-pushihe-4color-v4.3mf](../out/geo-relief-pushihe-4color-v4.3mf)（[README-v4.md](../print/README-v4.md)） |
| 上一版 clean-v3 | [out/geo-relief-pushihe-4color-v3.3mf](../out/geo-relief-pushihe-4color-v3.3mf) |
| clean-v3 备选（Terrain/Dams 2 顶层对象） | [out/geo-relief-pushihe-4color-v3-parts.3mf](../out/geo-relief-pushihe-4color-v3-parts.3mf) |
| clean-v3 完整说明 | [print/README-v3.md](../print/README-v3.md) |
| 上一版 smooth-v2 | [out/geo-relief-pushihe-4color-smooth-v2.3mf](../out/geo-relief-pushihe-4color-smooth-v2.3mf) |
| smooth-v2 完整说明 | [print/README-smooth-v2.md](../print/README-smooth-v2.md) |
| Bambu 精细版（上一版） | [out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf](../out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf) |
| Bambu 备选（4 个顶层对象） | [out/geo-relief-pushihe-4color-bambu-aira-parts.3mf](../out/geo-relief-pushihe-4color-bambu-aira-parts.3mf) |
| Bambu 备选精细版 | [out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf](../out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf) |
| 四色导入测试件 | [out/bambu-four-color-test.3mf](../out/bambu-four-color-test.3mf) |
| 项目总说明 | [README.md](../README.md) |
| 可行性报告 | [docs/feasibility-report.md](feasibility-report.md) |
| 参考视频分析与可控亮点 | [docs/aira-video-analysis.md](aira-video-analysis.md) |
| 后续增强 | [docs/next-steps.md](next-steps.md) |
| **Bambu 排障专题** | [print/bambu-3mf-color-import.md](../print/bambu-3mf-color-import.md) |

## 3. 项目是怎么一步步做出来的

### 阶段 A：Aira 拆解（research/aira-teardown.md）

- Aira 是 React SPA，流程：地点/提示词 → 六/圆/矩形范围框 → 网格精度（256–1024，默认 384）→ DEM + 卫星 WMS → three.js 3D → 调色/海拔分带 → 导出 3MF/STL/OBJ/GLB。
- 关键 API：`/api/terrain/dem`、`/api/satellite/wms`、`/api/geocode`、`/api/llm`、`/api/export/model`（需登录）。
- 默认参数：zScale 1.4、模型长边 150 mm、默认 3MF；**Aira 没有等高线功能**。
- 结论：核心效果可复刻；无需 Aira 账号，也无需 MCP——全部本地脚本 + 公开数据即可。

### 阶段 B：真实地形与卫星贴图（v1）

- 数据：Copernicus DEM GLO-30（≈30 m DSM，AWS Open Data，免 key）+ Sentinel-2 L2A TCI（10 m，单景 `S2A_51TXE_20240827_0_L2A`，云量 0.004363%）。
- AOI：推荐 124.635–124.735°E / 40.378–40.444°N（8.48 × 7.30 km，覆盖上/下库、4.4 km 输水投影与进场道路）；四色打印改用核心 AOI 124.643–124.712°E / 40.383–40.432°N（31.83 km²）。
- 网格：512×512 顶面 + 侧壁 + 底面 = 266,233 顶点 / 528,374 三角形；实体 150 × 129.15 × 20.52 mm（含 7 mm 底座）。
- 输出：3MF / GLB / GLB 调色板版 / STL / OBJ+MTL，配套离线 three.js 查看器与 6 张 1600×1000 预览图。
- 高程核验：上库 382 m / 下库坝 59 m → 水头 323 m，对比公开值 326 m，差 <1%；5 点 SRTM 交叉偏差 ±25 m 内。

### 阶段 C：四色分件打印（satprint）

- 选定 **satprint 0.5.2**（BSD-3-Clause，未修改源码，作为库调用），因为它本身支持 land / water / buildings / roads 四色 + 3MF 导出 + Bambu 1–4 槽位。
- 四色语义：山体 `#8A9A5B`、水体 `#2F6FB3`、建筑/构筑物 `#E8E8E8`、道路 `#4A4A4A`；4 个 part 可独立选中，**没有第 5 色**。
- 水体：上库来自 OSM `way/956430431`；下库因 OSM/Overture 缺水面，使用同景 Sentinel-2 B03/B08 的 **NDWI > 0.1** 最大连通分量补齐（不是 RGB 猜色）。
- 构筑物：OSM 建筑/开关站/三座坝共 5 个实体；普通建筑与下库坝平面放大 ×3，上库坝保持 ×1 真实尺寸；高度方向统一 ×8，高度值是打印假设。
- 道路：OpenFreeMap 矢量瓦片 z14，30 条中心线 → 5 个连通实体，最小路宽 0.8 mm、路面抬高 0.4 mm。
- 尺寸：150.0 × 139.893 × 31.282 mm，256×256 mm 打印板居中；合计 179,328 三角形、310,049.6 mm³。

### 阶段 D：Bambu Studio 四色导入修复（本次沉淀重点）

- 旧 satprint 3MF 导入 Bambu 不显色，补 `m:colorgroup` 后仍不显色；最终定位为**父 assembly + model_settings.config** 与**导入弹窗误点 Color match** 的叠加问题。
- 最终采用 Aira 同款：顶层独立 mesh object + `m:colorgroup` + 每三角 `p1/p2/p3`，无父 assembly、无 `Metadata/model_settings.config`。
- 2026-12-01 用户实机确认 `out/geo-relief-pushihe-4color-bambu-aira-single.3mf` 显示黑/灰/白/蓝四色。
- 完整复盘、源码依据与可复用检查清单见 [print/bambu-3mf-color-import.md](../print/bambu-3mf-color-import.md)。

### 阶段 E：精细版 -fine（2026-12-01，马赛克 / 坝高 / 隧道口）

- 用户反馈：山体交界有马赛克、大坝坝体过高、隧道出口偏大突兀。
- 分辨率：DEM 由 200×187 提升到 **400×373（148,428 格，0.376 mm/格）**，三角数 179,328 → **694,052**，几何文件约 7 MB。
- 坝体：新增 [print/scripts/structures_fine.py](../print/scripts/structures_fine.py)，三座坝由普通 prism 改为 **平顶坝** `_prism`；坝顶 = 最近水面最低点 + 12 m（>500 m 无水面时用坝址局部最高点 + 12 m），不再 `ground.max() + height×8`。上库坝顶 394.7 m / 水面 382.7 m；下库坝顶 71.0 m / 水面 59.0 m；下游坝 117.26 m（周围 1.42 km 无水）。
- 关键 bug：首版把 `EXAGGERATION=1.4` 误当垂直比例，坝高算成 39 m；改用 `info["mm_per_m_vertical"]`（≈0.0361 mm/m）后恢复正确。
- 隧道口/开关站：`way/1019397031` 4 m / 平面 ×1.5，`way/1019397032` 3 m / ×1.5。
- 管线参数化：`build-4color-bwgb.py`、`patch-bambu-colorgroup.py`、`build-bambu-aira-style.py`、`verify-4color-bwgb.py`、`verify-bambu-aira-style.py` 均支持 `PUSHIHE_SUFFIX`（及 `PUSHIHE_DEM_COLS`/`PUSHIHE_EXPECT_WATER_CELLS`），旧文件不覆盖。
- 产物：`out/geo-relief-pushihe-4color-bwgb-fine.3mf`（7,002,041 B，SHA-256 `1c8da09a…20b841d`）、`...-bwgb-bambu-fine.3mf`（7,007,298 B）、`...-aira-parts-fine.3mf`（7,166,205 B）、`...-aira-single-fine.3mf`（7,169,984 B）；尺寸 150×139.893×31.331 mm，694,052 三角，310,344.429 mm³，校验 [print/verify-report-bwgb-fine.json](../print/verify-report-bwgb-fine.json) 全 PASS。
- 使用：Bambu 优先 `-aira-single-fine.3mf`，导入仍点 **Append**；备选 `-aira-parts-fine.3mf`。

### 阶段 F：平滑四色 v2（2026-12-01，上一版）

- 用户反馈 4 项：下水库上游坝位置错、防抖后仍有像素感、水面应找平且上库环库道路被识别成水面、山体加第四色灰色（阈值由我定）。
- 架构改变：不再用 satprint 六分件拼地形（分件之间的垂直墙体是马赛克主因），改为 **一张连续地形网格 + 每三角形颜色**，结构与已实机确认的 Aira 单对象 3MF 一致。
- 下库坝：OSM way/672451672 真实长 332.2 m（公开 336 m），原 print_footprint_scale=3 放大到约 1 km，是“位置放错”的主因；本版缩回 1.0，坝顶用公开 70.1 m 覆盖（structures_fine.py 新增 print_crest_m override）。上库坝 394.0 m；下游坝 52.1 m。
- 水面：上库取 OSM way/956430431 ∩ Sentinel-2 NDWI>0.1 最大连通分量（0.446 km²），剔除环库道路/干岸；下库 NDWI 多边形 2.276 km²；分别拉平到 382.0 m / 59.0 m。只有三个顶点全为水的三角形才染蓝，保证蓝面绝对水平（z 只有 19.6527 / 8.0424 mm）。
- 颜色：槽1 黑 #1A1A1A <100 m + 道路；槽2 中灰 #8A9096 100–450 m；槽3 浅灰 #C9CDD1 ≥450 m + 建筑/坝；槽4 蓝 #2F76B5 水。450 m 阈值使浅灰占顶面 10.7581%。
- 产物：out/geo-relief-pushihe-4color-smooth-v2.3mf（4,071,755 B，SHA-256 10288147fa74daba4129188ed7411e2932a5fe5062a548e65cb14df8aec9a02b）、out/geo-relief-pushihe-4color-smooth-v2-parts.3mf（4,070,534 B，SHA-256 fcf082b0492ae4aee1e17130c750f6ac472af95b67cc165f7209165c0b658877）；single 335,186 三角、309,363.756 mm³、闭合 2-流形。校验 print/verify-report-smooth-v2.json 62 项 PASS。说明书 print/README-smooth-v2.md，构建/校验脚本 print/scripts/build-smooth-v2.py、verify-smooth-v2.py。

### 阶段 G：净版四色 v3（2026-12-01，上一版）

- 用户反馈：山体要三个层次——黑色、深灰、浅灰；下水口、河流区域道路等**整个模型都不要道路**；水面边上全是黑色，需要修正。
- 颜色：<100 m 纯黑 #1A1A1A；100–450 m 深灰 #4E545A；≥450 m 浅灰 #C9CDD1；水面蓝 #2F76B5。深灰取代了 v2 偏亮的 #8A9096。
- 去道路：build-v3.py 不再生成道路；移除隧道出口 way/1019397031、开关站 way/1019397032，仅保留三座坝（DAM_IDS）。
- 水岸：WATER_EDGE_BUFFER=1，flatten_water 用 dilate(water_id==bid,1) 将水岸 1 格压平，top_triangle_colors 把碰水体/护岸的三角形染深灰；蓝-黑共享边 0 条，3,005 个顶面三角由黑转深灰。
- 产物：out/geo-relief-pushihe-4color-v3.3mf（3,605,662 B，SHA-256 e759bdef52ddaa7a45ecaa3cdfed4b74fcd6a6bfc5b9a65cec2c1b4f4833e33e）、out/geo-relief-pushihe-4color-v3-parts.3mf（3,605,720 B，SHA-256 e60f3de3f8f759a09d8b58da8856fdf7a4f406bb8b23107645f670ea24b702d9）；301,526 三角，顶面分色黑 16.5181% / 深灰 66.5491% / 浅灰 10.7581% / 蓝 6.1747%。校验 print/verify-report-v3.json 66 项 PASS。说明书 print/README-v3.md，脚本 print/scripts/build-v3.py、verify-v3.py。
### 阶段 H：净版四色 v4（2026-12-01，最新）

- 用户反馈：下游水面那块还有很多黑色，不应该出现，应该是水面或山体。诊断发现 v3 的 100 m 黑色阈值把下库周边大片 <100 m 宽谷底染黑（下库周边 130,399 个顶面三角中黑 28,751 个，占 22%）。
- 修正：LOW_MAX_M 100 → 60 m；以下库水体为中心 `LOWER_BASIN_BUFFER_DEG=0.019`（约 2 km）内的 <100 m 低地强制归入深灰；水面改为按三角形质心落在水体内判蓝，不再要求三顶点全湿。几何、三座坝、无道路、水岸 1 格护岸全部沿用 v3。
- 产物：out/geo-relief-pushihe-4color-v4.3mf（3,568,617 B，SHA-256 cfb36eb4e023e408888d3732f09d1d953eba8e817f3cc9e8de4ec3f68ad5cac2）、out/geo-relief-pushihe-4color-v4-parts.3mf（3,568,657 B，SHA-256 5ced8b3f0d2ba6c7afa82d30f2e6841f002597cf1a577a38d08bef0c41dc8981）；301,526 三角，顶面分色黑 1.8548% / 深灰 80.8473% / 浅灰 10.7581% / 蓝 6.5399%。校验 print/verify-report-v4.json 71 项 PASS，含下库多边形内顶面黑 0、1.99 km 内黑 0、远处深河道仍黑。说明书 print/README-v4.md，脚本 print/scripts/build-v4.py、verify-v4.py、package-v4.py。
- 校验注意：单对象 3MF 除 296,856 个顶面地形三角外，还有 4,626 个 side/base 三角默认 p1=0（不可见但会被错误计入黑色统计），统计地形颜色必须只取 TOP 面。

### 阶段 I：净版三色 v5（2026-12-01，最新）

- 用户反馈：v4 去黑后下水库坝下游河道消失（原 `water-lower-ndwi.geojson` 只保留 NDWI 最大单连通块，被下水库坝截断导致坝下游河道从未染蓝，v3 靠 `<100 m` 黑色显形、v4 2 km 缓冲把它压成深灰）；要求补回下游河道为蓝色水体、按方案 B 两级平水，并暂时去除底部黑块与山体同色。
- 实现：从 `NDWI > 0.05` 提取下水库坝以南经下游坝至南边界的主河道，沿下水库坝/下游坝中心线设 `DAM_CUT_BUFFER_DEG=0.00012` 切分，形成四级水平水面：上库 `382.0 m` / 下库 `59.0 m` / 中游河段 `39.43 m` / 下游河段 `32.16 m`；`flatten_water` 先平独属单水体的 1 格护岸再锁水体内部，蓝色三角需质心湿且三顶点属同一 `flat_bid`，保证 23,642 个蓝三角逐面 `z` 跨度 `0.0 mm`；下游坝顶按 `中游水位 + 12 m = 51.43 m` 衔接两级河段；底部黑块及侧壁/底板统一改深灰 `#4E545A`，整模改为 3 色 AMS（深灰/浅灰/蓝）。
- 产物：`out/geo-relief-pushihe-v5.3mf`（3,559,170 B，SHA-256 `a2ad865f…4fe1481`）、`out/geo-relief-pushihe-v5-parts.3mf`（3,559,345 B，SHA-256 `121e2f9b…0b93d69`）；301,526 三角，顶面分色深灰 `81.2778%` / 浅灰 `10.7581%` / 蓝 `7.9641%`；独立校验 `print/verify-report-v5.json` 69 项全部 PASS，v1/v4 保护文件未变。说明见 `print/README-v5.md`，脚本 `print/scripts/build-v5.py`、`verify-v5.py`、`package-v5.py`。

### 阶段 J：净版三色 v6（2026-12-01，最新，等值线切面去锯齿）

- 用户反馈：锯齿防抖还能再处理，让每个颜色间过渡在保留细节的前提下更加平滑。
- 实现：网格加密至 `480×448`（`0.313 mm/格`）；对 4 个水体平滑符号场（水库 `sigma=1.6`、河道 `sigma=1.3`）与 450 m 山体高程分色场（`sigma=2.5`，去除 `<15` 格微小孤岛）依次执行精确 Marching-Triangles 切面（`water_splits=4,214`，`elev_splits=3,246`）与共形侧壁细分；新切水岸点锁死水面 z、新切 450 m 点沿原面精确线性插值（山体 3D 细节零损失）。
- 产物：`out/geo-relief-pushihe-v6.3mf`（5,323,177 B，SHA-256 `196302f9…823213f`）、`out/geo-relief-pushihe-v6-parts.3mf`（5,323,282 B，SHA-256 `132396c3…8a332d`）；448,758 三角，面积占比深灰 `81.38%` / 浅灰 `10.68%` / 蓝 `7.94%`，38,202 个蓝三角逐面 z 跨度 `0.0 mm`；独立校验 `print/verify-report-v6.json` 71 项全部 PASS（含闭合 2-流形、一致外法向、无退化面、自由角度边界校验）。说明见 `print/README-v6.md`，脚本 `print/scripts/build-v6.py`、`verify-v6.py`、`package-v6.py`。

### 阶段 K：Web 交互平台升级与独立仓库发布（2026-12-02）

- **规范工作流前置**：先期引入 `onespec` + `openspec`（`openspec/changes/fix-bugs-favorites-base-ring/`），再开展缺陷修复与功能迭代。
- **缺陷修复（R2）**：修复切换选区/手动输入坐标/拖拽框后地点名称与导出文件名沿用「蒲石河」的问题（新增 `GET /api/reverse-geocode` 与行内地点编辑）；修复指南针 `350° ↔ 10°` 跨零度跳变与 CSS 动画滞后（屏幕空间正北投影 + 连续角度解缠绕）；修复清原上水库（`124.679, 42.1419, 6.8 km`）因 DEM 蓄水前陡坡被误判为河道的问题，并新增生成后 `waterValidation` 水平校验。
- **新增能力（R3 & R5）**：新增浏览器 LocalStorage 常用地点收藏（`web/src/favorites.ts`）；新增底座外围信息圈（`server/base_ring.py` + `ExportPanel.tsx` + `TerrainEngine.ts`，支持 `raised`/`engraved`/`flat`、经纬度/比例尺/`▼ 南 S`/自定义铭文、四形态排版与严格 2-流形导出）；落地参考视频 `BV1vWJv6GENP` 的智能坐标与跨度直达（`parseCoordinateInput`）及实时打印规格卡片，完整调研与后续建议见 [docs/aira-video-analysis.md](aira-video-analysis.md)。
- **验证入口**：后端单测 `server/tests/test_api.py` 与浏览器端到端验收 `verify/e2e_webapp.mjs`。

## 4. 关键决策记录（以及为什么）

| 决策 | 结论 | 原因 |
| --- | --- | --- |
| 数据源 | Copernicus DEM GLO-30 + Sentinel-2 L2A | 公开免 key、可商用；30 m DEM + 10 m 影像已够展示级 |
| 不用 EOX s2cloudless | 排除 | CC BY-NC-SA 非商用，不能作为可交付商用素材 |
| 不用 Aira API | 全部本地 | 避免登录、词元计费和素材授权问题；管线可复现 |
| 不做 Aira 的 k-means 四色材质 | 选语义四色 + 高程色带 | 蒲石河 S2 裁剪 k-means(k=4) 结果 71.1% 近黑深绿，直接照搬会几乎全黑；语义分件更适合打印 |
| 四色打印引擎 | satprint 0.5.2 | BSD-3、CLI/库可用、原生四色 part 和 3MF；TopoSaic 仅作算法参考（Rust/Tauri 本机无 cargo），MapToMesh 非商用，topo-shadow-box 无颜色 |
| Bambu 兼容结构 | Aira 同款单对象/顶层对象，不保留父 assembly | Bambu 第三方导入只走顶层 mesh object + color group；model_settings 是 BBS 工程配置，不能作为第三方颜色通道 |
| 导入操作 | Append，不点 Color match | Color match 会把文件颜色映射到现有耗材；默认单耗材时四色会塌缩成同色 |
| v3 全去道路 | 不生成 roads，仅留 3 坝 | 用户明确要求模型内不要任何道路；道路是细碎薄壁，打印也易断 |
| v3 水岸 1 格护岸 | 外扩 1 格压平并染深灰 | 纯蓝面直接贴黑山体会形成刺眼黑边；护岸让蓝面只接深灰，蓝-黑共享边 0 条 |
| v4 黑色阈值降到 60 m | LOW_MAX_M=60，并加下库 2 km 低地抑制 | 100 m 会把下库周边大片宽谷底染黑；60 m 约等于下库水位 59 m，黑色只剩真正深河道 |
| v4 水面按面质心判蓝 | 不要求三顶点全湿 | 三顶点判定在库内与岸线留下黑/深灰碎面与边界黑洞 |

## 5. 数据与精度基线

- **DEM**：Copernicus GLO-30，约 30 m，DSM（含植被/建筑高度），不是实测地面。
- **影像**：Sentinel-2 L2A TCI，10 m/px，单景 2024-08-27。
- **核心 AOI 地形**：高程 30–708.225 m；>400 m 占 20.03%、>450 m 占 10.94%、>500 m 占 5.32%、>550 m 占 2.41%、>600 m 占 1.13%、>650 m 占 0.39%、>700 m 占 0.01%。
- **坡度**：>25° 36.74%、>30° 18.08%、>35° 5.81%、>40° 1.23%、>45° 0.17%、>50° 0.04%，最大约 56°。
- **地表覆盖（ESA WorldCover 10 m）**：tree 66.4% / grass 10.8% / crop 11.4% / water 11.2% / bare 0.2%。
- **精度上限**：30 m DEM + 10 m 影像；不可用于工程设计、施工或安全鉴定。更高精度需业主实测或商业数据，见 [docs/next-steps.md](next-steps.md)。

## 6. 复现命令

```bash
cd geo-relief-pushihe

# v1 地形 + 查看器（Node.js ≥ 20）
npm install
npm run build          # data/ → out/，四格式 + viewer + render
npm run verify         # 15 项产物自检

# 四色打印（Python；satprint 依赖在 print/.deps）
export PYTHONPATH=print/.deps:print/research/_env/site
export HOME=$PWD/.home TMPDIR=$PWD/.tmp
python3 print/scripts/prepare-features.py
python3 print/scripts/build-4color.py
python3 print/scripts/verify-4color.py

# Bambu 可显色版本
python3 print/scripts/build-bambu-aira-style.py
python3 print/scripts/verify-bambu-aira-style.py
python3 print/scripts/build-bambu-color-test.py

# 精细版 -fine（400 网格、平顶坝、缩小隧道口）
PUSHIHE_SUFFIX=-fine PUSHIHE_DEM_COLS=400 python3 print/scripts/build-4color-bwgb.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/patch-bambu-colorgroup.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/build-bambu-aira-style.py
PUSHIHE_SUFFIX=-fine PUSHIHE_EXPECT_WATER_CELLS=10289 python3 print/scripts/verify-4color-bwgb.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/verify-bambu-aira-style.py
```

## 7. 已知限制

- 精度受 30 m DEM / 10 m 影像限制，库岸线与坝顶不是实测边界。
- 四色版中的建筑/坝体有打印可视性放大（×3 / ×8），不是真实比例。
- 水皮 0.6 mm、道路最小宽 0.8 mm、上库坝顶约 0.62 mm，切片前需检查薄壁/小桥/擦拭塔。
- 本机没有 Bambu Studio 可执行文件；Bambu 颜色路径是基于源码 + 离线结构校验 + 用户实机确认，不是本机切片验证。
- STL 不含颜色；OBJ 贴图使用相对 `textures/` 路径。
- 查看器调色板为 CPU 顶点色，512 网格切换约 1–2 s，1024 网格更慢。

## 8. 目录速查

```text
geo-relief-pushihe/
  README.md                         项目总说明与快速开始
  geo-relief-pushihe-3d.html            单文件离线查看器
  data/                             AOI、DEM、影像、validation.json
  scripts/                          acquire / build / render / verify
  viewer/                           完整 three.js 查看器
  render/                            6 张预览图
  out/                              模型、四色 3MF、Bambu 变体、测试件
  docs/                             feasibility-report.md、next-steps.md、本文件
  print/                            四色打印管线、README、Bambu 专题
  research/                         Aira 拆解与参考
  verify/                           独立验证报告
```

## 9. 后续建议

- 若只做展示/教学：当前交付已足够。
- 若做工程汇报/实物模型：优先补真实库岸线、正常蓄水位边界、厂区总布置与目标打印尺寸，见 [docs/next-steps.md](next-steps.md)。
- 若要复用本项目的四色打印经验：直接看 [print/README.md](../print/README.md) 与 [print/bambu-3mf-color-import.md](../print/bambu-3mf-color-import.md)。
