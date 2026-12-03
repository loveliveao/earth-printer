# Earth Printer · 蒲石河抽水蓄能真实 3D 地形（全开放数据 · 全本地管线）

**一句话**：用公开免 key 的 Copernicus DEM GLO-30 + Sentinel-2 L2A 真彩影像，为**辽宁蒲石河抽水蓄能有限公司**生成可交互、可导出、可 3D 打印（拓竹 AMS 四色）的真实 3D 地形（GLB / STL / OBJ / 3MF + 完全离线的 three.js 查看器）。

> 站点：辽宁省丹东市宽甸满族自治县长甸镇 · 蒲石河抽水蓄能电站（4×300 MW = 1200 MW）
> AOI：124.635–124.735°E / 40.378–40.444°N（8.48 × 7.30 km，对角 11.18 km）
> 数据：Copernicus DEM GLO-30（≈30 m DSM）+ Sentinel-2 L2A TCI（10 m，单景 2024-08-27，云量 0.004363%）
> 边界：不接入 Aira API、不登录、不复制其素材；**不使用 EOX s2cloudless**（CC BY-NC-SA 非商用）。全部数据免 key、可商用（需署名）。

> **仓库地址**：<https://github.com/loveliveao/earth-printer>  
> **沉淀入口**：项目总交接与决策记录见 [docs/project-handoff.md](docs/project-handoff.md)；**后续 Web 化架构蓝图见 [docs/webapp-blueprint.md](docs/webapp-blueprint.md)**；**参考视频分析与可控亮点见 [docs/aira-video-analysis.md](docs/aira-video-analysis.md)**；**换其他电站的通用用法见 [docs/reuse-guide.md](docs/reuse-guide.md)**（`npm run site:new` 一条命令脚手架）；Bambu Studio 3MF 颜色导入的根因与可复用规范见 [print/bambu-3mf-color-import.md](print/bambu-3mf-color-import.md)；2026-12-01 最新净版三色 v6（等值线精准切面去锯齿防抖）说明见 [print/README-v6.md](print/README-v6.md)；上一版 v5（补回下游河道两级平水 + 去底部黑块）见 [print/README-v5.md](print/README-v5.md)。

## 0. 项目总结（2026-12-01，可直接作为答复）

**目标**：参照 Aira 的真实地形生成效果，为辽宁蒲石河抽水蓄能有限公司制作可交互、可 3D 打印的地形模型，并支持拓竹 AMS 多色打印。

**当前最终成果（净版三色 v6 · 去锯齿平滑版）**：
- 主文件 `out/geo-relief-pushihe-v6.3mf`：单对象、每三角三色，448,758 三角，5,323,177 B；
- **几何级去锯齿防抖**：网格提到 `480×448`（`0.313 mm/格`，细于 0.4 mm 喷嘴），对 **4 条水岸边界（切 4,214 面）** 与 **450 m 山体高程分界（切 3,246 面）** 实施精确 Marching-Triangles 等值线切面 + 共形侧壁细分，彻底消除 `0°/45°/90°` 阶梯锯齿，同时 3D 山体细节零损失；
- 颜色方案：深灰 `#4E545A`（`<450 m` 山体 + 平滑护岸 + 侧壁/底座，面积 `81.38%`）/ 浅灰 `#C9CDD1`（`≥450 m` 平滑等高线山峰 + 三座坝，面积 `10.68%`）/ 蓝 `#2F76B5`（四级水平水面，面积 `7.94%`）；
- **四级水平水面（含下水库坝下游河道两级平水）**：上库 `382.0 m` / 下库 `59.0 m` / 中游河段 `39.38 m` / 下游河段 `32.10 m`，38,202 个蓝三角逐面严格水平（z 跨度 `0.0 mm`）；
- 独立校验 **71 项全部 PASS**（严格闭合 2-流形、外法向一致、无退化面、自由角度边界验证通过）。

**版本演进**：
- v1：真实地形 + 卫星贴图 + GLB/STL/OBJ/3MF + 离线查看器；
- -fine：DEM 提到 400×373，缓解山体马赛克、降低坝高、缩小隧道口；
- smooth-v2：连续网格、下库坝位修正、水面找平；
- v3：三档灰、全去道路、水岸不再发黑；
- v4：黑色阈值 100 m → 60 m + 下库 2 km 低地抑制 + 水面按面质心判蓝；
- v5：补回下水库坝下游至下游坝以南的蒲石河主河道（两级平水）+ 去底部黑块与侧壁黑色；
- **v6（最新）**：`480×448` 网格 + 水岸与 450 m 等值线精确 Marching-Triangles 切面，彻底消除颜色边界锯齿并保留山体细节。

**交付入口**：v6 完整说明见 [print/README-v6.md](print/README-v6.md)，交付包 `geo-relief-pushihe-v6-delivery.zip`；项目总交接与决策记录见 [docs/project-handoff.md](docs/project-handoff.md)。旧版本文件全部保留、未覆盖。

**数据与边界**：Copernicus GLO-30（30 m DEM）+ Sentinel-2 L2A（10 m，2024-08-27）；全部公开免 key、可商用（需署名），不使用 EOX s2cloudless（CC BY-NC-SA 非商用）。精度上限 30 m DSM + 10 m 影像，**仅供可视化展示，不可用于工程设计、施工或安全鉴定**。换其他电站见 [docs/reuse-guide.md](docs/reuse-guide.md)。

## 1. 预览

![hero 透视（卫星贴图）](render/hero.png)

*render/hero.png — 卫星贴图透视（默认视角，含 3D 地形起伏与上/下水库）*

![海拔分带 + 50 m 等高线](render/contours.png)

*render/contours.png — 海拔 8 分带 + 50 m 等高线*

![自然地形 hillshade](render/natural-hero.png)

*render/natural-hero.png — 自然地形（hillshade）着色*

更多：`render/top.png`（卫星俯视）、`render/contours-25m.png`（25 m 等高线）、`render/zscale-3.png`（垂直夸张 3.0）。

## 2. 快速开始（干净环境）

环境要求：**Node.js ≥ 20**（实测 v24.22.3）、npm ≥ 10（实测 11.19.1）。仅**生成预览截图**时才需要本机有 Chromium（`/usr/bin/chromium` 或 `CHROMIUM_PATH` 指向的可执行文件）；构建模型、导出与查看器均不需要浏览器。

```bash
cd earth-printer
npm install                 # 安装 esbuild / geotiff / sharp / three / puppeteer-core（97 个包，约 0.6–20 s，视网络）
npm run build               # data/ → out/（四格式 + viewer 打包 + render/ 截图），约 137 s；--skip-render 可跳过截图
npm run verify              # 15 项产物自检 → verify/report.json（应全部 ✓，退出码 0）
```

**最简单：直接双击根目录的 `geo-relief-pushihe-3d.html`**（单文件、已内嵌全部 DEM/影像，无需服务器、无需联网，0 外部请求）。

或用静态服务器打开完整查看器（`viewer/index.html`）：

```bash
python3 -m http.server 8080
# 浏览器访问 http://127.0.0.1:8080/viewer/index.html
```

数据已随包交付，**无需**重新下载。如需从零重建数据（约 47 MiB 源 COG + 183 MiB S2 COG，需外网）：

```bash
npm run acquire             # scripts/acquire-data.mjs：下载 GLO-30 COG + Sentinel-2 L2A TCI 并裁剪
npm run verify:data         # 18 项数据校验 → data/validation.json
```

## 2.1 换一座电站（通用管线）

管线已站点无关：瓦片、场景、UTM 带号都由 `site.config.json` + AOI 推导。

```bash
npm run site:new -- --slug=xinjian-terrain --title="新建抽蓄 · 3D 地形" \
  --bbox=116.62,41.65,116.70,41.71 --out=../xinjian-terrain
cd ../xinjian-terrain && npm install && npm run acquire && npm run build && npm run verify
```

详细规则、可调参数、已知边界与验收清单见 [docs/reuse-guide.md](docs/reuse-guide.md)。
蒲石河本身不受影响：`site.config.json` 已锁定 `dem.tile` 与 `imagery.sceneId`，重建结果与历史一致（`verify:determinism` 可证）。

## 2.2 Web 交互平台（`web/` + `server/`）

已落地全开放数据的交互式 Web 平台（React + Vite + MapLibre GL + Three.js 前端 + FastAPI / Python 几何切面后端），支持全球任意框选（`1:1`、`4:3`、圆形、正六边形）、地名与经纬度直达、实时 3D 预览调色与等高线、一键导出 Bambu 多色 `.3mf` / `.stl` / `.glb`。

- **选区命名与智能坐标直达**：支持地名搜索（`GET /api/geocode`）、智能坐标与跨度解析（如 `124.679, 42.1419 6.8km`、`42.1419°N, 124.679°E` 回车直达）、反向地名匹配（`GET /api/reverse-geocode`）及行内自定义地点名称，导出文件名始终与当前选区一致。
- **本地收藏地址（LocalStorage）**：支持将当前地点、框选形状与跨度保存至浏览器本地（`georelief.favorites.v1`），刷新持久化、一键回跳与删除。
- **连续防跳变指南针**：基于相机视图矩阵计算屏幕正北投影并做最短角位移连续解缠绕，跨越 `350° ↔ 10°` 无整圈跳变与 CSS 动画延迟。
- **水库/湖泊水平压平与校验**：结合 Sentinel-2 NDWI 与 OSM 识别水库/湖泊等平水体（含 DEM 蓄水前陡坡水库场景），在 3D 预览与导出网格中对水体支持面实施严格水平压平，并在生成后执行 `waterValidation` 检查（`maxTriZSpanMm <= 0.02 mm`）。
- **底座外围信息圈 & 规格卡片**：支持实时开关底座外围信息圈，可配置宽度（`6–24 mm`）、高度（`2–15 mm`）、浮雕/刻深（`0.3–1.5 mm`）、工艺（`凸起浮雕` / `凹陷刻字` / `平面镶嵌`）、经纬度、比例尺、正南朝向（`▼ 南 S`）、自定义铭文与双色配色；Three.js 视口即时预览，导出全格式保持严格闭合 2-流形；右侧同步展示成品尺寸、比例尺与活跃耗材色汇总卡。
- **规范化工作流**：项目已接入 `onespec` + `openspec` 规范开发流程（见 `openspec/` 与 `.agents/skills/onespec*`），参考视频调研详见 [docs/aira-video-analysis.md](docs/aira-video-analysis.md)。

```bash
# 1. 构建前端静态资源（首次或改前端后执行）
cd /workspace/earth-printer/web && npm install && npm run build

# 2. 启动后端服务（默认监听 0.0.0.0:8765，自动托管 web/dist）
cd /workspace/earth-printer
bash server/run.sh
# 浏览器访问 http://127.0.0.1:8765（开发模式可另起 cd web && npm run dev 访问 5173）

# 3. 运行后端离线 API 集成测试
PYTHONPATH=server:server/.deps:print/.deps:print/research/_env/site python3 server/tests/test_api.py

# 4. 运行无头浏览器端到端验收测试（需本机 Chromium 与已启动的服务，或加 --spawn）
node verify/e2e_webapp.mjs
```

- **核心接口**：`GET /api/health`、`GET /api/geocode`、`GET /api/reverse-geocode`、`POST /api/preview` / `POST /api/preview/jobs`（HTTP Range 读取 Copernicus GLO-30 COG + OSM/Sentinel-2 NDWI 水体，本地缓存于 `server/.cache/`）、`POST /api/satellite`、`POST /api/export`（异步任务池限并发 2，含 Marching-Triangles 等值线平滑切面、底座外围信息圈几何构建、水体水平校验与严格 2-流形检查）。
- **拓竹导入**：下载 `.3mf` 后直接拖入或打开 Bambu Studio，在弹窗点击 **Append** 即可保留多色槽位。

导出与打印：

- 交付产物已在 `out/`，无需再导出；重新构建即可刷新。
- **拓竹 AMS 四色打印**：用 `out/geo-relief-pushihe-4color.3mf`，山体/水体/构筑物/道路可独立选中和换耗材，见下文专章。
- **最新推荐（2026-12-01 净版四色 v4）**：用 `out/geo-relief-pushihe-4color-v4.3mf`。山体三档纯黑/深灰/浅灰，**全模型无道路**、只留三座坝；**下库周边不再大片发黑**（黑色仅留在 <60 m 深河道，下库约 2 km 内低地强制深灰），水边不再发黑；导入弹窗仍点 **Append**。详见 [print/README-v4.md](print/README-v4.md) 与 [§3.4](#34-净版四色-v42026-12-01最新推荐)。
- **上一版净版四色 v3**：`out/geo-relief-pushihe-4color-v3.3mf`，三档灰 / 无道路 / 水岸无黑边；见 [print/README-v3.md](print/README-v3.md) 与 [§3.3](#33-净版四色-v32026-12-01上一版)。
- **上一版（平滑四色 v2）**：`out/geo-relief-pushihe-4color-smooth-v2.3mf`，连续网格、下库坝位修正、水面找平；见 [print/README-smooth-v2.md](print/README-smooth-v2.md) 与 [§3.2](#32-平滑四色-v22026-12-01上一版)。
- **Bambu Studio 导入后看不到颜色？** 优先改用 Aira 同款结构的 `out/geo-relief-pushihe-4color-bambu-aira-single.3mf`（单对象、每三角四色；**2026-12-01 已实机确认四色正常**），导入弹窗的 Quick set 请点 **Append**，不要点 **Color match**；备选 `out/geo-relief-pushihe-4color-bambu-aira-parts.3mf`（4 个顶层对象）。详见 [print/README-bambu-aira.md](print/README-bambu-aira.md) 与 [print/bambu-3mf-color-import.md](print/bambu-3mf-color-import.md)。
- **上一版精细 -fine**：`out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf`（400×373 DEM、平顶坝、隧道口缩小），见 [§3.1](#31-精细版--fine2026-12-01-修订)。
- **普通 3D 打印**：`out/geo-relief-pushihe.3mf` 含顶点色，Bambu Studio / PrusaSlicer 直接切片；单色打印用 `out/geo-relief-pushihe.stl`（已闭合 2-流形，体积 202.28 cm³，需自备支撑）。
- **网页 / 通用 3D**：用 `out/geo-relief-pushihe.glb`（内嵌贴图）；无贴图环境用 `out/geo-relief-pushihe-palettes.glb`。
- **DCC 软件**：`out/geo-relief-pushihe.obj` + `.mtl` + `out/textures/`。
- 尺寸与比例：长边 150 mm ≈ 1:56,500 水平比例；垂直方向已乘 zScale=1.4。改尺寸用 `--model-size-mm`。

## 3. 拓竹 AMS 四色分件打印（核心 AOI）

四色版使用核心 AOI（124.643–124.712°E / 40.383–40.432°N），基于 satprint 0.5.2 生成；
**山体、水体、建筑物/构筑物、道路是 4 个可单独选中的 part**，不是仅靠表面贴图换色。
完整安装、复现命令和数据来源见 [print/README.md](print/README.md)。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-4color.3mf](out/geo-relief-pushihe-4color.3mf) | 四色打印主文件（satprint 原始结构），150.0 × 139.893 × 31.282 mm，256 × 256 mm 板内居中 |
| [out/geo-relief-pushihe-4color-bambu-aira-single.3mf](out/geo-relief-pushihe-4color-bambu-aira-single.3mf) | **Bambu 导入无颜色时优先用这个**：Aira 同款单对象、每三角四色，无父 assembly/无 model_settings |
| [out/geo-relief-pushihe-4color-bambu-aira-parts.3mf](out/geo-relief-pushihe-4color-bambu-aira-parts.3mf) | 备选：4 个顶层对象（Terrain/Water/Buildings/Roads），同样 Aira 结构 |
| [out/bambu-four-color-test.3mf](out/bambu-four-color-test.3mf) | 四色小方块测试件，用于区分导入流程/版本问题 |
| [out/stl-4color/](out/stl-4color/) | 每色独立 STL，用于水密、三角数和单独切片检查 |
| [out/geo-relief-pushihe-4color-preview.png](out/geo-relief-pushihe-4color-preview.png) | 斜视 3D 与俯视分件预览 |
| [print/verify-report.json](print/verify-report.json) | 33 项自动检查，含上库坝 O1 闭环和原四格式 SHA-256 复核 |

### 3.1 精细版 -fine（2026-12-01 修订）

针对反馈“山体交界有马赛克、坝体过高、隧道出口太大”，新增 `-fine` 版本；旧文件全部保留、哈希未变。

- **分辨率**：DEM 从 200×187 提升到 **400×373**（148,428 格），0.376 mm/格，接近 0.4 mm 喷嘴，明显减轻色带边界与山体交界锯齿。
- **坝体**：三座坝改为平顶坝（不再用 `地面最高点 + 20 m×8`），坝顶 = 最近水面最低点 + 12 m 地形高差（超过 500 m 时才用坝址局部最高点 + 12 m）。上库坝顶 394.7 m（水面 382.7 m），下库坝顶 71.0 m（水面 59.0 m），均只略高于水面。
- **隧道口/开关站**：`way/1019397031` 高度 4 m、平面 ×1.5（原 6 m、×3）；`way/1019397032` 高度 3 m、平面 ×1.5（原 5 m、×3），不再突兀。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf](out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf) | **Bambu Studio 优先**：单对象、每三角四色，694,052 三角 |
| [out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf](out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf) | 备选：Terrain/Water/Buildings/Roads 4 个顶层对象 |
| [out/geo-relief-pushihe-4color-bwgb-fine.3mf](out/geo-relief-pushihe-4color-bwgb-fine.3mf) | 六 part + `model_settings` 原始结构，供检查/其他切片器 |
| [out/geo-relief-pushihe-4color-bwgb-bambu-fine.3mf](out/geo-relief-pushihe-4color-bwgb-bambu-fine.3mf) | 六 part + `m:colorgroup` 中间文件 |
| [out/stl-4color-bwgb-fine/](out/stl-4color-bwgb-fine/) | 每色独立 STL（6 个） |
| [out/geo-relief-pushihe-4color-bwgb-fine-preview.png](out/geo-relief-pushihe-4color-bwgb-fine-preview.png) | 精细版预览 |
| [out/geo-relief-pushihe-fine-comparison.png](out/geo-relief-pushihe-fine-comparison.png) | 修改前/后对照（200×187 vs 400×373） |
| [print/verify-report-bwgb-fine.json](print/verify-report-bwgb-fine.json) | 精细版自动校验报告（全部 PASS） |

**尺寸**：150.0 × 139.893 × 31.331 mm；**三角**：694,052；**水密体积**：310,344.429 mm³；256×256 板居中。
**哈希**：bwgb-fine `1c8da09a…20b841d`；bwgb-bambu-fine `d9db467a…e15679183`；aira-parts-fine `41677d0b…32395d757`；aira-single-fine `1bb3b832…004ab11d`（完整 SHA-256 见 `print/build-report-bwgb-fine.json`）。

### 3.2 平滑四色 v2（2026-12-01，上一版）

针对“下库坝位、像素感、水面找平、上库环路误判、高海拔灰色”重做：**一张连续网格 + 每三角颜色**，不再用六个分件拼地形；旧文件全部保留。

- **几何**：400×373 DEM，335,186 三角，150.0×139.893×31.331 mm，309,363.756 mm³，闭合 2-流形。
- **坝位**：下库主坝 way/672451672 恢复真实 332.2 m 坝长（公开 336 m），平面缩放 1.0，坝顶按公开值 70.1 m；上库坝 394.0 m；下游坝 52.1 m。旧版 ×3 放大造成的“巨型/错位坝”已消除。
- **水面**：上库 OSM∩NDWI>0.1 最大连通水体 + 环库道路剔除，拉平 382.0 m；下库拉平 59.0 m；蓝三角顶点 z 只有 8.0424/19.6527 mm 两个值。
- **颜色**：<100 m 黑（槽1）、100–450 m 中灰（槽2）、≥450 m 浅灰（槽3，约 10.8%）、水蓝（槽4）；建筑/坝体浅灰、道路黑。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-4color-smooth-v2.3mf](out/geo-relief-pushihe-4color-smooth-v2.3mf) | **最新推荐**：单对象每三角四色，4,071,755 B |
| [out/geo-relief-pushihe-4color-smooth-v2-parts.3mf](out/geo-relief-pushihe-4color-smooth-v2-parts.3mf) | 备选：Terrain/Buildings/Roads 3 个顶层对象 |
| [out/geo-relief-pushihe-4color-smooth-v2-preview.png](out/geo-relief-pushihe-4color-smooth-v2-preview.png) | 斜视 + 俯视预览 |
| [print/verify-report-smooth-v2.json](print/verify-report-smooth-v2.json) | 独立校验 62 项全部 PASS |
| [print/README-smooth-v2.md](print/README-smooth-v2.md) | 本版完整交付说明 |

导入仍用 **File → Open**，弹窗点 **Append**，不要点 Color match。哈希：single `10288147…aec9a02b`，parts `fcf082b0…5c0b658877`。

### 3.3 净版四色 v3（2026-12-01，上一版）

按最新反馈重做：山体只保留**纯黑 / 深灰 / 浅灰**三档，**整个模型不再有任何道路**，并修正水面边缘发黑；旧版本文件全部保留。

- **颜色**：槽1 纯黑 #1A1A1A（<100 m）；槽2 深灰 #4E545A（100–450 m，占比最大）；槽3 浅灰 #C9CDD1（≥450 m + 三座坝）；槽4 蓝 #2F76B5（上库 382.0 m / 下库 59.0 m 水平水面）。
- **去道路**：不再生成道路网格；隧道出口（下水口）way/1019397031 与开关站 way/1019397032 一并移除，只保留三座坝。
- **水岸无黑边**：每个水体向外扩 **1 格**压平为水平护岸，贴水一圈三角形统一染深灰；蓝色水面与黑色山体共享边 **0 条**。
- **几何**：301,526 三角，150.0×139.89265×31.331 mm，闭合 2-流形；单对象每三角四色，仍为 Aira 同款 Bambu 颜色结构。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-4color-v3.3mf](out/geo-relief-pushihe-4color-v3.3mf) | **最新推荐**：单对象每三角四色，3,605,662 B，SHA-256 `e759bdef…b4833e33e` |
| [out/geo-relief-pushihe-4color-v3-parts.3mf](out/geo-relief-pushihe-4color-v3-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，3,605,720 B |
| [out/geo-relief-pushihe-4color-v3-preview.png](out/geo-relief-pushihe-4color-v3-preview.png) | 斜视 + 俯视预览 |
| [print/verify-report-v3.json](print/verify-report-v3.json) | 独立校验 66 项全部 PASS |
| [print/README-v3.md](print/README-v3.md) | 本版完整交付说明、哈希、复现与导入步骤 |

导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。分色占比：黑 16.5181% / 深灰 66.5491% / 浅灰 10.7581% / 蓝 6.1747%。

### 3.4 净版四色 v4（2026-12-01，上一版）

按反馈“下游水面那块咋还有很多黑色”修色：黑色阈值从 100 m 降到 **60 m**，并在下库约 **2 km** 缓冲区内把 <100 m 低地强制归入深灰；水面改为**面质心落在水体内即蓝**。几何、三座坝、无道路与水岸 1 格护岸全部沿用 v3；旧版本文件全部保留。

- **颜色**：槽1 纯黑 #1A1A1A（<60 m 深河道，远离库区）；槽2 深灰 #4E545A（60–450 m + 护岸 + 下库周边低地）；槽3 浅灰 #C9CDD1（≥450 m + 三座坝）；槽4 蓝 #2F76B5（上库 382.0 m / 下库 59.0 m）。
- **v4 修正**：下库多边形内顶面黑三角 **0**；约 1.99 km 缓冲区内顶面黑 **0**；远处深河道仍留黑。顶面分色：黑 1.8548% / 深灰 80.8473% / 浅灰 10.7581% / 蓝 6.5399%。
- **几何**：301,526 三角 / 150,771 顶点，150.0×139.89265×31.331 mm，闭合 2-流形；单对象每三角四色，Aira 同款 Bambu 颜色结构。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-4color-v4.3mf](out/geo-relief-pushihe-4color-v4.3mf) | **最新推荐**：单对象每三角四色，3,568,617 B，SHA-256 `cfb36eb4…8ad5cac2` |
| [out/geo-relief-pushihe-4color-v4-parts.3mf](out/geo-relief-pushihe-4color-v4-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，3,568,657 B |
| [out/geo-relief-pushihe-4color-v4-preview.png](out/geo-relief-pushihe-4color-v4-preview.png) | 斜视 + 俯视预览 |
| [out/geo-relief-pushihe-v3-vs-v4.png](out/geo-relief-pushihe-v3-vs-v4.png) | v3 / v4 下库黑区左右对照 |
| [print/verify-report-v4.json](print/verify-report-v4.json) | 独立校验 71 项全部 PASS |
| [print/README-v4.md](print/README-v4.md) | 本版完整交付说明、哈希、复现与导入步骤 |

导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

### 3.5 净版三色 v5（2026-12-01，上一版）

针对“v4 去黑后下水库坝下游河道消失”与“暂不保留底部黑块”的反馈重做：从 Sentinel-2 `NDWI > 0.05` 补回下水库坝以南至下游坝以南的蒲石河主河道，按方案 B 分为两级平水；底部黑块及侧壁/底板改为深灰 `#4E545A` 与山体同色，整模转为 3 色 AMS。旧 v1–v4 文件全部保留、未覆盖。

- **四级水平水面（槽位 3 蓝 `#2F76B5`，占 7.9641%）**：上库 `382.0 m` / 下库 `59.0 m` / 中游河段（下水库坝—下游坝）`39.43 m` / 下游河段（下游坝以南）`32.16 m`；23,642 个蓝三角逐面严格水平（z 跨度 `0.0 mm`）。
- **颜色**：槽位 1 深灰 `#4E545A`（`<450 m` 山体 + 护岸 + 侧壁/底座，81.2778%）；槽位 2 浅灰 `#C9CDD1`（`≥450 m` 山体 + 三座坝体，10.7581%）；槽位 3 蓝 `#2F76B5`（四级水平水面）。
- **几何与校验**：301,526 三角 / 150,771 顶点，150.0×139.89265×31.331 mm，闭合 2-流形；独立校验 69 项全部 PASS（[print/verify-report-v5.json](print/verify-report-v5.json)）。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-v5.3mf](out/geo-relief-pushihe-v5.3mf) | 上一版：单对象每三角三色，3,559,170 B，SHA-256 `a2ad865f…4fe1481` |
| [out/geo-relief-pushihe-v5-parts.3mf](out/geo-relief-pushihe-v5-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，3,559,345 B |
| [out/geo-relief-pushihe-v5-preview.png](out/geo-relief-pushihe-v5-preview.png) | 斜视 + 俯视预览 |
| [out/geo-relief-pushihe-v4-vs-v5.png](out/geo-relief-pushihe-v4-vs-v5.png) | v4 / v5 左右对照 |
| [print/README-v5.md](print/README-v5.md) | 本版完整交付说明、哈希、复现与导入步骤 |

### 3.6 净版三色 v6（2026-12-01，最新推荐 · 去锯齿平滑版）

在 v5 基础上做几何级去锯齿防抖：网格加密至 `480×448`（`0.313 mm/格`），对 4 条水岸边界（切 `4,214` 面）与 450 m 高程分色边界（切 `3,246` 面）实施精确 **Marching-Triangles 等值线切面 + 共形侧壁细分**，彻底消除规则网格 `0°/45°/90°` 阶梯锯齿，同时 3D 山体起伏细节零损失。旧 v1–v5 文件全部保留、未覆盖。

- **四级水平水面（槽位 3 蓝 `#2F76B5`，面积 7.94%）**：上库 `382.0 m` / 下库 `59.0 m` / 中游河段 `39.38 m` / 下游河段 `32.10 m`；38,202 个蓝三角逐面 `z` 跨度 `0.000000 mm`。
- **边界平滑实测**：7,622 条颜色分界边中 **85.3%** 为自由连续角度曲线（摆脱网格阶梯）；闭合 2-流形 `0 bad edges`、一致外法向 `0 bad half-edges`、无退化零面积面。
- **独立校验**：71 项全部 PASS（[print/verify-report-v6.json](print/verify-report-v6.json)）。

| 文件 | 用途 |
| --- | --- |
| [out/geo-relief-pushihe-v6.3mf](out/geo-relief-pushihe-v6.3mf) | **最新推荐**：单对象每三角三色，448,758 三角，5,323,177 B，SHA-256 `196302f9…823213f` |
| [out/geo-relief-pushihe-v6-parts.3mf](out/geo-relief-pushihe-v6-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，5,323,282 B |
| [out/geo-relief-pushihe-v6-preview.png](out/geo-relief-pushihe-v6-preview.png) | 真实 3MF 网格斜视 + 俯视预览 |
| [out/geo-relief-pushihe-v5-vs-v6-zoom.png](out/geo-relief-pushihe-v5-vs-v6-zoom.png) | 真实 3MF 网格 4× 局部放大对照（v5 vs v6 去锯齿效果） |
| [print/README-v6.md](print/README-v6.md) | 本版完整交付说明、哈希、复现与导入步骤 |

导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

### AMS 槽位与单独改色

| AMS / 挤出机 | 3MF part | 内容 | 建议色 |
| --- | --- | --- | --- |
| 1 | `land` | 山体/地形（含底座） | 橄榄绿 #8A9A5B |
| 2 | `water` | 上水库、下水库及上游河道 | 蓝 #2F6FB3 |
| 3 | `buildings` | 建筑、开关站、三座坝，共 5 个实体 | 白/浅灰 #E8E8E8 |
| 4 | `roads` | 道路，5 个连通网络 | 深灰 #4A4A4A |

在 Bambu Studio 中导入 3MF 后，在“对象”列表展开模型并选中具体 **part**，再指定对应
AMS 槽位；不要只给整个对象统一换色。文件已写入上表 1/2/3/4 槽位映射，换色只需改对应槽位的
耗材。5 个构筑物仍同属 `buildings` 一个 part、共用第 3 色，**没有第 5 色**。

### 水体、构筑物依据与精度限制

- **水体**：上库来自 OSM way/956430431；下库因 OSM/Overture 缺少水面，使用同景
  Sentinel-2 L2A B03/B08 的 NDWI > 0.1 最大连通分量补齐，并非从 RGB 颜色猜水面。
- **构筑物**：来自 OSM footprints/ways。建筑、开关站与两座下库坝平面放大 ×3；
  上水库坝 way/956430432 已补入，24 m 坝顶宽缓冲，保持 ×1 真实平面尺寸（XY 对角约
  18.664 mm），避免长坝放大后横跨模型。所有构筑物高度 ×8；6/5/20 m 高度均为打印假设。
- **精度**：GLO-30 为约 30 m 栅格，NDWI 为 10 m 像元阈值提取并简化；岸线和坝顶不是实测
  边界，模型仅用于可视化/展示打印，不是测绘或工程设计成果。
- **切片提醒**：水皮厚 0.6 mm、道路最小宽 0.8 mm，上库坝顶在模型中约 0.62 mm 宽；
  请在切片器中检查薄壁/小桥与擦拭塔，必要时启用薄壁检测或按用途加厚。正式打印前仍应
  在本机 Bambu Studio 做一次可视化切片确认。

## 4. 产物清单

**模型（out/，8 个文件）**

| 文件 | 大小 | 内容 |
|---|---|---|
| `geo-relief-pushihe.3mf` | 5.87 MiB | **默认推荐**。OPC zip，basecolors 调色板 + 每三角形顶点色，单位 mm |
| `geo-relief-pushihe.glb` | 14.45 MiB | glTF 2.0，内嵌 1058×917 JPEG 卫星贴图 + UV，米制 |
| `geo-relief-pushihe-palettes.glb` | 17.22 MiB | 同几何，COLOR_0 顶点色（自然地形 + 50 m 等高线烘焙），米制 |
| `geo-relief-pushihe.stl` | 25.19 MiB | 二进制 STL，528,374 三角形，mm，无颜色 |
| `geo-relief-pushihe.obj` + `.mtl` | 50.58 MiB / 200 B | OBJ v/vt/vn + map_Kd 卫星贴图，mm |
| `textures/geo-relief-pushihe-satellite.jpg` | 293,001 B | OBJ/GLB 用到的卫星贴图 |
| `terrain-manifest.json` | 5,094 B | 参数、网格统计、地理参考、逐文件 bytes + sha256、署名 |

**渲染（render/，6 张 1600×1000 PNG）**：`hero` / `top` / `contours` / `contours-25m` / `natural-hero` / `zscale-3`。

**查看器（viewer/）**：`index.html` + `src/main.js` + `bundle.js`（esbuild 本地打包 three.js 0.180）+ `data/`（dem.f32、dem.json、satellite.jpg、manifest.json）。

## 5. 参数（CLI 可覆盖）

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--mesh` | 512 | 网格边长（16–2048；Aira 默认 384、上限 1024，可用 `--mesh=384` 对齐） |
| `--zscale` | 1.4 | 垂直夸张（与 Aira 默认一致；查看器滑杆 0.2–3.6） |
| `--model-size-mm` | 150 | 打印件长边（mm） |
| `--base-mm` | 7 | 底座厚度（mm） |
| `--contour` | 50 | 顶点色中烘焙的等高线间距（m），0 关闭 |
| `--palette` | natural | 3MF / 顶点色 GLB 配色：natural / elevation / mono |
| `--skip-render` | 关 | 跳过 Chromium 截图 |

默认产物：512×512 顶面 + 侧壁 + 底面 = **266,233 顶点 / 528,374 三角形**，实体 **150 × 129.15 × 20.52 mm**（含 7 mm 底座）。

## 6. 坐标系与单位

- 局部米制：x 东、y 高、z 南（北 = −z）；原点在 DEM 范围中心，地面海拔基准为 DEM 最小值 26 m。
- 换算：x_mm = (lon − 124.685) × 84760.626 × 0.01415752；z_mm = −(lat − 40.410972) × 110574 × 0.01415752；y_mm = (elev − 26) × zScale × 0.01415752；底板 y = −7。
- 水平比例 1 mm ≈ 70.63 m 地面；垂直另乘 zScale=1.4。
- **GLB 为米制**（glTF 规范，长边 0.15 m）；**STL / OBJ / 3MF 为毫米**（STL 头与 3MF `unit="millimeter"` 均已注明）。
- 网格为**闭合可打印实体**：顶面 + 四面侧壁 + 底面扇形；按坐标焊接后 264,189 唯一顶点、1,585,122 条有向边全部成对反向（2-流形），有向体积 202.28 cm³ > 0。

## 7. 导出格式细节

四者几何完全一致（自检：GLB 与 STL 唯一顶点排序后逐点最大偏差 3.70e-6 mm，三角形数相同）。

3MF 合规要点：mimetype 为 zip **首项且 stored 不压缩**；含 `[Content_Types].xml`、`_rels/.rels`、`3D/3dmodel.model`；三角形用 `pid=1` + `p1/p2/p3` 引用 basecolors（3MF core 不允许 vertex color 属性）；zip 内 DOS 时间戳固定为 2024-01-01，因此**重复构建字节级一致**（`npm run verify:determinism` 实测全部 sha256 相同，manifest 的 generatedAt 除外）。

## 8. 离线查看器

- three.js 由 esbuild 本地打包进 `viewer/bundle.js`，**无任何 CDN / 外部请求**（运行时开启请求拦截：6 个本机请求 / 0 外部 / 0 页面错误，见 `verify/viewer-network.json`）。
- 功能：轨道旋转/缩放/平移；卫星贴图 / 自然地形 / 海拔分带（8 带图例）/ 单色打印 四种着色；等高线开关 + 25/50/100 m 间距（片元着色器 fwidth 抗锯齿）；垂直夸张滑杆 0.2–3.6；透视/俯视/重置；尺寸与高程读数；底部完整数据署名。
- 自动化 UI 测试 11 项全部通过（`verify/viewer-interactions.json`）。
- 地理对齐探针：`data/aoi.geojson` 的 9 个关键点全部投影在画面内，上库水面 382 m、上库坝 384.9 m、下库坝 59 m、下游坝 33 m（`verify/alignment-samples.json`）。

## 9. 数据来源、许可与精度上限

- **DEM**：Copernicus DEM GLO-30（DSM，1 arc-second ≈ 30 m，AWS Open Data，免 key）。
  署名：*© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.*
- **影像**：Sentinel-2 L2A TCI 单景 `S2A_51TXE_20240827_0_L2A`（earth-search STAC，免 key，免费可商用）。
  署名：*Contains modified Copernicus Sentinel data 2024; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.*
- **处理**：DEM 双三次重采样（局部 2×2 钳制防过冲，极值锚定）；影像 UTM51N → WGS84 双线性重投影，与 DEM bbox 逐位一致。
- **精度上限（必须知晓）**：水平/高程受 30 m DEM 限制，且为 **DSM（含植被与建筑高度）**，不等于实测地形；卫星纹理 10 m/px、单景时相 2024-08-27；库水位取自 DEM（上库 382 m、下库坝 59 m）与公开正常蓄水位（392 / 66 m）存在系统性偏差（枯水期 + DSM 平滑）。**不可用于工程设计、施工或安全鉴定。**

## 10. 与 Aira 的差异（详见 [docs/feasibility-report.md](docs/feasibility-report.md)）

| 项 | Aira | 本项目 |
|---|---|---|
| 数据获取 | 服务端 `/api/terrain/dem`、WMS，登录 + 词元计费 | 开放数据一次性下载，全本地、零费用 |
| AOI | 网页框选任意区域 | 固定蒲石河 AOI（改 `data/aoi.geojson` 后可重跑 acquire） |
| 网格 | 默认 384，256–1024 | 默认 512，16–2048（`--mesh=384` 可对齐） |
| 垂直夸张 | 默认 1.4，0.2–3.6 | 一致 |
| 材质 | 卫星图 + Web Worker k-means(k=4) 分四类材质 | 卫星贴图 + 高程/坡度调色板（自然/分带/单色），未复刻 k-means 分类 |
| 等高线 | **无**（只有"海拔区间"文字标注） | 增强：25/50/100 m 等高线叠加 |
| 导出 | 3MF（默认）/ STL / OBJ / GLB，SSE 进度 | 同四格式，本地同步生成，默认推荐 3MF |
| 底座 | offset 8/7 mm | 7 mm 平板底座 + 闭合侧壁 |

## 11. 目录结构

```
earth-printer/
  README.md               本文件
  package.json            npm 脚本：acquire / verify:data / build / render / verify / verify:determinism
  openspec/               OpenSpec 规范变更提案、设计与任务清单（+ .agents/skills/onespec*）
  data/                   aoi.geojson、dem/(dem.f32+dem.json)、imagery/(satellite.jpg+.json)、README.md、validation.json
  data/source/            原始 COG 大文件（.gitignore 已排除）
  scripts/                acquire-data / verify-data / build-terrain / render / verify-outputs + lib/(terrain, exporters, zip, server)
  viewer/                 index.html + src/main.js + bundle.js（three.js）+ data/
  render/                 6 张 1600×1000 预览 PNG
  out/                    四格式模型 + 贴图 + terrain-manifest.json（.gitignore 已排除）
  docs/                   feasibility-report.md、next-steps.md、project-handoff.md、webapp-blueprint.md、aira-video-analysis.md
  server/                 FastAPI 后端（app.py / engine.py / base_ring.py / data_fetcher.py / cog_reader.mjs / run.sh / tests/）
  web/                    Earth Printer React + Vite + MapLibre GL + Three.js 前端交互工作台（含 favorites.ts 等）
  print/                  四色打印管线、README.md、README-bambu-aira.md、bambu-3mf-color-import.md（Bambu 排障）
  research/               aira-teardown.md（Aira 拆解）、references.md（参考链接）、_raw/（调研取证）
  verify/                 独立验证报告 report.md / review-t5.md 与 Web 端到端测试 e2e_webapp.mjs
```

## 12. 复现与验证

```bash
npm run build                     # 全量重建（含渲染）
npm run verify                    # 15 项产物自检 → verify/report.json
npm run verify:determinism        # 二次构建 sha256 一致性
node verify/independent-check.mjs # t4 独立复跑脚本（可选）

# Web 后端单测 + 无头浏览器端到端验收
PYTHONPATH=server:server/.deps:print/.deps:print/research/_env/site python3 server/tests/test_api.py
node verify/e2e_webapp.mjs --spawn
```

- 自检覆盖：GLB 结构、STL 流形与体积、OBJ 计数、3MF OPC 合规、跨格式几何一致、AOI 覆盖、高程 min/max、bbox 对齐、viewer 离线、截图非空白、gitignore/无密钥。
- 独立验证：PASS 15/15（[verify/report.md](verify/report.md)）；评审 PASS 无 blocker（[verify/review-t5.md](verify/review-t5.md)）。

## 13. 已知限制

- 侧壁硬法线导致同位置双顶点（切片器焊接即可，已验证焊接后 2-流形）。
- STL 不含颜色；OBJ 贴图路径为相对 `textures/`。
- 查看器调色板为 CPU 顶点色，512 网格切换约需 1–2 s；1024 网格构建与加载更慢。
- 本环境无可用视觉模型，渲染结论基于像素统计与地理探针；建议人工再目视抽查残云与水面边界（尤其下库，OSM 未标注水面）。
