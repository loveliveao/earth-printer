# Web 化可行性与架构蓝图（浏览器选点 → 实时预览 → 多色 3MF 导出）

> 沉淀时间：2026-12-01 · 面向把 `geo-relief` 做成类似 Aira 的交互式网页工具。
> **当前状态（2026-12-01）**：**P0 MVP 及 P1 核心能力已实现落地**，代码位于 [server/](../server/) 与 [web/](../web/)；启动命令见 [README.md §2.2](../README.md#22-web-交互平台web--server)。

## 1. 结论：非常有搞头，且核心硬骨头已经打通

我们在蒲石河 v1–v6 迭代中，已经把这类网站最难、最容易翻车的底层环节全部踩平并验证通过：

| 核心能力 | 当前已有资产 | 复用度 |
|---|---|---|
| 免 Key 公开 DEM + 卫星影像自动推导 | [scripts/acquire-data.mjs](../scripts/acquire-data.mjs)（GLO-30 COG + Sentinel-2 STAC，按任意 bbox 自动算瓦片与 UTM 带） | 直接复用 |
| Three.js 浏览器端 3D 地形渲染 + 等高线 | [viewer/src/main.js](../viewer/src/main.js)（离线打包，0 外部依赖） | 直接复用 |
| 真实水体提取（OSM + Sentinel-2 NDWI） | [print/scripts/build-v6.py](../print/scripts/build-v6.py)（多级平水 + 岸线平滑） | 泛化为通用规则 |
| 去锯齿平滑等值线切面 + 闭合 2-流形 | `split_mesh_by_scalar`（Marching-Triangles + 共形侧壁细分，0 坏边） | 直接复用 |
| Bambu Studio 实机验证的多色 3MF 格式 | [print/bambu-3mf-color-import.md](../print/bambu-3mf-color-import.md)（顶层对象 + `m:colorgroup` + 逐三角 `p1/p2/p3`） | 直接复用 |

## 2. 推荐架构（前后端分离，自托管在现有 Unraid/容器即可跑）

```text
浏览器前端 (React/Vite + MapLibre GL + Three.js)
  ├─ 1. 地图选点 & 框选：地名搜索 (Nominatim) + 矩形/圆/六边形框 + 尺寸/夸大/分色滑杆
  ├─ 2. 轻量实时预览：请求后端 /api/dem + /api/water，前端 Three.js 秒级渲染 + 调色/等高线阈值
  └─ 3. 一键导出 3MF/STL/GLB：POST /api/export → 后端跑 Python 切面引擎 → 返回可直导 Bambu 的 .3mf
```

- **后端（FastAPI / Node + Python Worker）**：
  - `POST /api/preview`：按 bbox 用 HTTP Range 读取 AWS S3 上 Copernicus GLO-30 COG（只拉窗口内几百 KB，不下载整幅 47 MB 瓦片，缓存到本地磁盘），2–5 秒返回 Float32 高程网格 + 预览水体掩膜。
  - `POST /api/export`：异步任务队列（带进度推送），运行泛化后的 `build-v6` 切面与 3MF 打包（480×448 单次约 15–30 秒，可直接下发 `.3mf` / `.stl` / `.glb`）。
- **前端**：MapLibre GL JS（开源免 Key，底图可用天地图/OSM/卫星瓦片）选框 + 复用现有 Three.js 预览与调色面板（直接实时拖动 `zScale`、高程分色阈值、配色方案）。

## 3. 从“蒲石河专用”到“任意地点通用”的关键改造点（坑点预警）

1. **COG 窗口按需读取（省流量提速 50×）**：`acquire-data.mjs` 已用 `geotiff`，后端直接对 S3 COG 做 `readRasters({ bbox })` HTTP Range 读取，单次查询只需 1–3 秒，避免整块下载。
2. **水体通用提取策略（最关键差异）**：
   - 蒲石河 v5/v6 里用了“下水库坝/下游坝人工切分两级平水”，但任意地点没有人工预设坝位。
   - **通用做法**：默认提供两档开关——① **快速模式（OSM 水体 + 湖泊平水 / 河流贴地形缓降）**：1–2 秒完成，全球可用；② **高精度水体模式（叠加最新低云 Sentinel-2 NDWI）**：补齐 OSM 缺失水库/河道，约 5–10 秒，按连通水体自动判湖泊（高程方差小→拉平）或河流（沿河平滑缓降）。
3. **形状裁剪与底座**：给 `heightmap_to_mesh` 加矩形 / 圆形 / 六边形（Aira 同款）裁剪，并保留共形侧壁闭合。
4. **构筑物（建筑/坝体/道路）设为可选图层开关**：默认关闭道路、可选开/关 OSM 建筑与大坝，避免细碎薄壁影响打印。
5. **合规与资源边界**：继续严守**免 Key 可商用数据源**（GLO-30 + Sentinel-2 L2A + OSM ODbL），不碰 EOX s2cloudless（非商用）；后端单机限制最大分辨率（如 512）与并发任务数防 OOM。

## 4. 分期落地进度

- **P0（最小可用 MVP）— ✅ 已实现**：地图选框（1:1 / 4:3 / 圆形 / 正六边形，[MapSelector.tsx](../web/src/components/MapSelector.tsx)）→ HTTP Range 实时拉 GLO-30 COG（[cog_reader.mjs](../server/cog_reader.mjs) + [data_fetcher.py](../server/data_fetcher.py)）→ Three.js 3D 实时预览、调色、等高线与 `zScale`（[TerrainEngine.ts](../web/src/three/TerrainEngine.ts)）→ 后端异步导出 v6 等值线切面闭合 2-流形 Bambu 多色 `.3mf` / `.stl` / `.glb`（[engine.py](../server/engine.py) + [app.py](../server/app.py)）。
- **P1（水体 + 构筑物 + 搜索增强）— ✅ 核心已实现**：已接入 OSM Overpass 水体/大坝/建筑开关、Sentinel-2 NDWI 增强水体、5 套内置配色（`clean-3` / `classic-4` / `alpine-4` / `desert-4` / `mono`）+ 自定义色槽，以及 Nominatim 地名搜索代理（`/api/geocode`）。
- **P2（产品化体验）— 待后续按需扩展**：底座文字浮雕/指北针/磁铁孔、大尺寸分块拼图、历史记录与一键分享链接。
