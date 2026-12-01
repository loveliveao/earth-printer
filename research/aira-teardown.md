# Aira 功能拆解 · 复刻技术蓝图 · 蒲石河研究区（AOI）规格

> 任务：t1（team `pushihe-terrain`，成员 site-analyst）
> 调研对象：Aira – Realoptima Terrain AI Assistant <https://aira.realoptima.cn/>（页面自称「Aira - 臻一智云旗下地形AI助手」）
> 目标对象：辽宁蒲石河抽水蓄能有限公司（蒲石河抽水蓄能电站，辽宁省丹东市宽甸满族自治县长甸镇）
> 方法：只读 GET + 前端 bundle 静态分析 + OSM/公开高程 API 核对；**未登录、未调用任何付费接口**
> 取证文件：`pushihe-terrain/research/_raw/`（见 §10 证据索引）

---

## 0. 一页结论

**可复刻，且不需要任何商业服务。** Aira 的技术内核并不神秘，它是一条四段式管线：

```
Copernicus DEM 30/90m ──► 栅格化 + 形状裁剪 ──► 网格(mesh) + 垂直夸张 + 底座/标注
        │                                              │
        └─ 卫星合成影像(WMS) ──► canvas 像素 ──► k-means 4 色板 ─┘
                                                               │
                                              three.js 渲染 ──► 打包(二进制+JSON头) ──► 3MF / STL / OBJ / GLB
```

- **DEM**：Aira 用 OpenTopography 分发的 Copernicus DEM（`COP30`/`COP90`），跨度 ≥ 92.16 km 自动降到 90 m，否则 30 m（bundle 内判定函数，§4.1）。同一份 30 m 数据我们可直接从 AWS 公共 S3 免 key 取用（已验证 200 + 48.4 MB + 3600×3600 + 30 m，§9.1）。
- **影像**：Aira **不**在客户端拉瓦片，而是服务端 WMS 代理 `TRUE_COLOR`（Copernicus Sentinel-2 年度合成，写死时相 2023-01-01/2024-12-31），返回 JPEG 后前端取像素做 k-means(k=4) 生成「卫星材质 1–4」（§4.2）。我们用 10 m 真彩 Sentinel-2 L2A 直接贴图，观感只会更真实。
- **几何**：网格分辨率 256–1024（步进 128，默认 384），六边形/圆/矩形裁剪，垂直夸张 0.2–3.6（默认 1.4），带底座与标注（§3、§4.3）。
- **导出**：自研二进制包（JSON 头 + float32 高程 + 有效掩膜 + 调色板 + 索引），gzip + SSE 进度，服务端出 3MF/STL/OBJ/GLB（§4.4）。
- **AOI**：推荐 **8.48 km × 7.30 km**（`124.635–124.735 E / 40.378–40.444 N`，对角线 11.2 km），完整覆盖上库、下库、4.4 km 输水系统投影与进场道路，四向留 1.5–2.5 km 山体余量。落在 `data/aoi.geojson`。
- **唯一硬风险是影像许可**：EOX s2cloudless 2025 现为「非商用 CC BY-NC-SA 4.0 / 商用需 EOX 商业许可」。对一家商业公司交付，生产贴图应改用 **Copernicus Sentinel-2 L2A（免费、可商用、需署名）**，EOX 仅作原型预览（§9.2、§9.5）。

---

## 1. Aira 是什么：产品定位、视觉风格、成熟度

| 维度 | 事实 | 证据 |
|---|---|---|
| 定位 | 「Aira - 臻一智云旗下地形AI助手」，对话式（LLM）参数生成 + 地形 3D 预览 + 3D 打印导出 | `_raw/landing-dom.html` 文本；bundle 有 `/api/llm` |
| 落地页文案 | 主标语「**以语言塑形，与大地同构**」，CTA「**出发**」；顶栏「城市模型，敬请期待~」 | `_raw/landing-dom.html` |
| 落地页交互 | 点阵世界地图，9 座山峰以弧线相连（马特洪峰/奥林匹斯山/乞力马扎罗/珠峰/富士山/鲁阿佩胡/埃里伯斯/奥霍斯德尔萨拉多/波波卡特佩特）；①悬停彩球看地点 ②左键拖动旋转 ③鼠标引力影响卫星公转速度 ④地球悬停保持与卫星相对速度 | 同上 |
| 视觉风格 | 深色 slate 底（`#282c34`/`#0f172a`）+ 品牌青绿（`#2fae8e`/`#3fbf9c`/`#2d5046`/`#1f473c`）+ 金色点缀（`#e8c866`）+ 少量紫（`#9b59b6`）与靛（`#6366f1`）；正文灰 `#94a3b8` | `_raw/a-DWFAKx9n.css` 颜色频次统计（§10） |
| 字体 | HarmonyOS Sans SC（Annotation/Custom/Light 三个子族） | `a-DWFAKx9n.css` 的 `font-family` 声明 |
| 页面框架 | Vite + React SPA，openresty 反代；`index.html` 仅 490 B，JS 主包 2,464,038 B（md5 `5960b5733f5b052afa9c6025c92ba447`） | `_raw/index.html`、`_raw/e-B6FMjIzi.js` |
| 成熟度 | **众筹阶段**：充值入口未开放（「产品当前还在众筹阶段，充值入口暂未开放，敬请期待！」）；有注册赠送、兑换码、反馈奖励 token | `e-B6FMjIzi.js`@291320、@293072/@293140/@299968 |
| 外部依赖 | CSP `connect-src 'self' https://get.geojs.io https://api.maptiler.com` —— 前端直连的是 IP 定位(geojs)与 MapTiler 底图 | 首页响应头 Content-Security-Policy |

> Aira 形态上是「**文本/对话 → 参数 → 地形**」的参数化建模器，不是 GIS 分析工具。它不做坡度/汇流/淹没分析，只做「看得像、能打印」。

---

## 2. 用户流程（从落点到导出）

1. **进入**：`/` 落地页 hero（点阵地球）→「出发」进入工作台。
2. **登录**：`/api/auth/login/password`、`/login/code`、`/register`、`/password`、`/me`、`/settings`、`/login-history`。未登录可浏览，生成/导出受额度与账号约束。
3. **新建项目/对话**：`/api/projects`、`/api/projects/import`；新建时 Aira 主动打招呼介绍功能（不耗 token，bundle@296143）。
4. **给地点**：地名搜索 `/api/geocode?q=&limit=`（`accept-language=zh-CN,en`，LocationIQ 后端），或输入经纬度，或上传 GPX/KML 轨迹。
5. **框范围**：形状（六边形/圆/矩形 1:1、4:3、2:1）+ 大小滑块 + 「解锁上限至 50」（Mat 模式禁解锁）；也支持用自然语言下参数指令（`prompt.applied.areaScaleUnlocked` / `areaScaleClamped`）。
6. **设参数**：模型尺寸、山体厚度、垂直比例、底座、标注、着色（见 §3）。
7. **生成预览**：`POST /api/terrain/dem` 取 DEM → 建网格 → `/api/satellite/wms` 取影像 → 调色 → 3D 预览。预览前会**冻结** token（bundle@305817「生成预览：预计冻结约 {amount} Token，成功出图后才扣除，失败不扣费」）。
8. **调模型**：材质编辑（HEX/RGB/HSV、屏幕拾取）、高度预设、水面着色、重算网格。
9. **导出**：`POST /api/export/model`（octet-stream，SSE 进度）→ `GET /api/export/files/{fileId}`。矩阵模式额外生成「编号位置图」并打 zip。
10. **用量**：`/api/usage/orders`、`/api/account/usage`、`/api/usage/orders/open`（未完成订单可续）。

---

## 3. 参数全表（默认值 = 复刻的最佳起点）

来源：bundle 内 `LE`（modelParams 默认对象，约偏移 285132 与 1129000 区间）+ i18n。

### 3.1 模型与地形

| 参数 | 默认 | 范围 | i18n key |
|---|---|---|---|
| meshResolution（地形精度=网格分辨率） | **384** | 256–1024，step 128（滑块 min=256,max=1024） | `params.*` |
| baseThickness（山体/底座厚度） | **2** | 4–30 | — |
| zScale（垂直比例） | **1.4** | 0.2–3.6 | — |
| modelSizeMm（模型尺寸） | **150**（六边形） | 100–350 | — |
| pedestalEnabled / mode / size / thickness | true / `offset` / 8 / 7 | size 6–20，thickness 6–20 | `params.pedestal*` |
| noDataStrategy | `fill` | fill / … | — |
| 磁铁孔 | Φ8 × 3 mm（底部） | 开关 | `params.magnet*` |

### 3.2 范围框（frame）

- 半径公式：`radiusKm = 2 × areaScale`，`areaScale` 夹在 `[Qn, 10]`（函数 `eE`/`tE`）。
  ⇒ **默认 areaScale=2 → 直径 8 km**；上限 10 → 直径 40 km；UI 可解锁到 50（直径 100 km，警告"可能会出现bug"，Mat 模式不可解锁）。
- 形状与模型边长（mm）：hexagon 150、circle 150、rect-1-1 150、rect-4-3 160、rect-2-1 200。

### 3.3 着色与材质

- 着色模式：雪山 / 卫星 / 高度（四档）；高度预设 7 套：`alpine / sunset / ocean / desert / forest / violet / mono`。
- 材质槽：陡坡/侧壁/底面、缓坡、标注文字、底座、轨迹、水面、卫星 1–4、高度 1–4。
- 默认色：`materialSteepColor:#4F5154`（深灰）、`materialFlatColor:#C4E2ED`（浅青）；`waterColoringEnabled:true`。
- 颜色编辑器：HEX / RGB / HSV + 屏幕拾取。
- 标注：标题、副标题、比例尺、海拔区间、指北针（默认全开）。

### 3.4 智谱层（Aira 自述的数据来源，即官方署名清单）

bundle 内 `settings.sources` 数组：天地图（© 天地图 GS(2023)336号）、Copernicus（Sentinel + Copernicus DEM）、HarmonyOS Sans SC、LocationIQ、MapTiler、OpenStreetMap(ODbL)、OpenTopography（"DEM data via OpenTopography Facility (NSF) · Copernicus DEM / NASADEM / SRTM"）。
⇒ **Aira 的 DEM 实际来自 OpenTopography 的 Copernicus DEM**，不是直连 S3 瓦片；这也解释了它为什么能"自动 30/90 m 切换"。

---

## 4. 技术管线还原（带 bundle 证据）

### 4.1 DEM 获取与分辨率自适应

- 端点：`POST /api/terrain/dem`，body `{bounds, demtype:"COP30"|"COP90"}`，请求头 `X-Aira-Order`（把请求绑定到计费订单）。
- 阈值：`var Co=1024; tU=Co*90/1e3=92.16`；`function nU(e){return e>=tU?"COP90":"COP30"}` —— **跨度 ≥ 92.16 km 用 90 m，否则 30 m**。
- 返回 TIFF，文件名形如 `opentopo-cop30-<ts>.tif`；若响应是 text 或体积 < 1024 B 判为无效，报 `err.openTopoInvalidTiff`。
- 网格尺寸量化：`wo(e)` 把请求尺寸量化到 `256 + 128k` 并夹到 `[256,1024]`（与常量 `So=112`、`Co=1024` 同处定义，见 §10 偏移表）。

### 4.2 卫星影像与调色

- `var gH="/api/satellite/wms"; `_H="TRUE_COLOR";` vH="2023-01-01/2024-12-31"`（时相写死）。
- 请求：`service=WMS&version=1.1.1&request=GetMap&layers=TRUE_COLOR&styles=&srs=EPSG:4326&bbox=W,S,E,N&width&height&format=image/jpeg&time=2023-01-01/2024-12-31`（+order）。
- 前端：`canvas.drawImage` → `getImageData` 取像素，`maxPx` 默认 **2048**。
- 调色：Web Worker `/assets/satelliteSegment.worker-B7D11h5N.js`，**k-means，k=4，iterations=10**，centroids 可被用户注入；失败回退主线程 `oH(e,4)`。4 类 → 卫星材质 1–4（sat1..sat4，可分别改色）。
- ⇒ Aira 的"卫星贴图"其实是**低饱和 4 色量化图**，这正是它那种"高级灰 + 少量高光"的观感来源。想复刻观感，就要复刻这一步（可选）。

### 4.3 几何生成

1. 取 DEM 栅格 → 按 `grid{bounds,width,height}` 采样；
2. 按 clipShape 裁剪（六边形/圆/矩形/任意多边形）；
3. 高程 → 顶点 Z：`z = (h - hmin) * zScale`（并做 min/max 归一化，头里带 `minElevation/maxElevation/referenceElevation`）；
4. 侧壁 + 底面（baseThickness）挤出成封闭实体（3D 打印必需）；
5. 底座（pedestal，offset/surround 两种模式）；
6. 底部磁铁孔 Φ8×3；
7. UV 贴图 / 顶点色。

### 4.4 导出管线（这是最值得抄的部分）

- **打包**（bundle 内 `y$`，约偏移 2,312,860）：

```
[4B magic][uint32 头长度][JSON 头][float32 elevations 网格][uint8 validMask][uint8 palette][packed 索引]
JSON 头 = { version:1, format, filename, modelParams, snapshot, clipShape,
            grid{width,height,bounds,minElevation,maxElevation,referenceElevation,referenceMaxElevation},
            satellite{width,height,colors,bitsPerIndex} }
```

- 体积 ≥ 64 KB 时用 `CompressionStream("gzip")`，请求头 `X-Aira-Export-Encoding: gzip`。
- `POST /api/export/model` 返回 SSE：`queued / progress / done(fileId) / error`；再 `GET /api/export/files/{fileId}` 下载。
- 进度阶段：`upload → queued → generate → encode → download`；矩阵模式多一步「生成编号位置图」+ 打 zip。
- 格式能力（UI hint）：**3MF = 几何+颜色材质**；**STL = 仅几何**；**OBJ = 几何 + 需外部 mtl**；**GLB = 内嵌材质纹理**。默认 3mf。

### 4.5 计费与限制

- 单位是「**词元(token)余额**」，按功能分类计费：对话、地点推荐、模型生成、地图、案例模型下载（i18n `tokens.cat.*`）。
- **先冻结、成功才扣、失败解冻**：`tokens.frozenHint`（bundle@292223）「进行中的生成会先冻结额度，成功出图后才扣除，失败自动解冻；异常订单会暂时冻结，等待审核」。
- 余额不足时按"最多可能用到"预扣并提示（`uerr.balance.estimate`）。
- 其它限制：轨迹文件数量上限（`track.limitReached`）、对话记录上限（`project.tooLarge`）、矩阵板块数上限（`params.matrix.hint` "最多 {max} 个"）、范围框上限解锁（Mat 模式不可解锁）、生成失败保留上一次结果（`uerr.scene.update`）。

### 4.6 ⚠ 与任务书表述的差异（纠正）

| 任务书表述 | 实际情况 | 证据 |
|---|---|---|
| 「调色/等高线」 | Aira **没有等高线渲染**。只有「海拔区间」文字标注，以及落地页装饰图 `/images/topo-contours.svg`。 | i18n 全表无「等高线」条目；`grep -c 等高线 i18n_all.txt = 0` |
| 「地形精度与网格分辨率（提示 ≤512）」 | 滑块范围是 **256–1024，步进 128**，默认 **384**；512 只是常见折中值，不是上限 | bundle `meshResolution` 滑块 min=256 max=Co(1024) step=128 |
| 「导出 3MF/STL/OBJ/GLB」 | 确认；默认 3MF，服务端生成，SSE 进度 | §4.4 |

---

## 5. 复刻技术路线（离线、零商业依赖）

### 5.1 目标架构

```
[数据层] 本地一次性抓取（可复现脚本，需 key 的都不用）
   DEM:  Copernicus GLO-30 COG (AWS S3, 免key)  ──┐
   IMG:  Sentinel-2 L2A TCI 10m COG (AWS, 免key) ──┤
   矢量: OSM Overpass(水体/坝/道路/河) ────────────┘
        │
[预处理层] Python (numpy)  →  assets/
   terrain.bin (float32 高程网格 + meta.json)
   texture.jpg (2048² 真彩或 Aira 风 4 色)
   watermask.png (可选)
        │
[渲染层] three.js (本地 vendored，不走 CDN)
   PlaneGeometry/BufferGeometry → 顶点位移 → 法线 → 裁剪(六边形/矩形 shader)
   → 底座挤出 → 光照(半球+平行光) → OrbitControls → 标注精灵 → 截图
        │
[导出层] GLB (GLTFExporter) / STL (STLExporter, 烘焙变换, mm)
         3MF (自研：OPC zip + 3dmodel.model XML + basematerials 颜色)
        │
[交付] viewer/index.html + serve.py（本地 http 起服务，避免 file:// 的 CORS）
```

### 5.2 数据获取（已验证可用的路径）

```bash
# 1) DEM：AOI 只需 2 个内部 COG 瓦片，约 5.8 MB（Range 读取即可，不必下 48 MB 整幅）
https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N40_00_E124_00_DEM/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif

# 2) 影像：STAC 找到云量最低的近期场景（示例为 2026-11-10，云量 0.007%），取 TCI 真实色
https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items?bbox=124.60,40.37,124.74,40.45&limit=3&query={"eo:cloud_cover":{"lt":5}}
#   → S2A_51TXE_20261110_1_L2A/TCI.tif (183.9 MB COG, EPSG:32651, 10m, 10980²)
#   AOI 窗口 864×717 px，只需 2 个内部瓦片 ≈ 4.2 MB
```

### 5.3 网格与几何（参数照抄 Aira 默认，观感最接近）

| 项 | 建议值 | 理由 |
|---|---|---|
| 网格 | **512×512**（可选 384 对齐 Aira 默认 / 1024 高质量） | 30 m DEM 在 8.5 km 上只有 283 个真实采样，512 已略过采样；384 与 Aira 默认一致 |
| 网格类型 | 三角面平铺（索引化 BufferGeometry） | 512² → 522k 三角、263k 顶点，浏览器轻松；1024² → 2.1M 三角，仍可（需索引化 + 不开阴影贴图） |
| 裁剪形状 | 矩形 1:1（最省心）/ 六边形（更像 Aira，可与其它块拼矩阵） | Aira 矩形 1:1 边长 150 mm，六边形也是 150 mm |
| 垂直夸张 | **1.4**（默认），暴露 0.8–3.0 滑块 | 真实落差 ~326 m / 8.5 km 在 150 mm 模型上几乎看不出山，必须夸张 |
| 模型尺寸 | 150 mm 宽 | 比例尺 ≈ 1:56,500 |
| 底座 | 厚 4–7 mm，外扩 6–8 mm；或 offset 模式 | 3D 打印需要封闭实体 |
| 封闭性 | 侧壁 + 底面必须封口（manifold） | STL/3MF 打印验收要点 |

### 5.4 贴图与调色

1. 主选：S2 L2A TCI 10 m → 重采样到 **2048² JPEG q85**（约 0.4–0.8 MB）；10 m 覆盖 8.5 km = 850 px，2048 是 2.4× 上采样，边缘仍锐利，水库/坝体可辨。
2. 可选复刻 Aira 观感：对影像做 **k-means(k=4, iter=10)** 量化 → 4 色调色板 → 用 4 个材质槽分别赋色（这一步是 Aira 视觉签名）。
3. 水面：用 S2 的 `B03/B08` 算 NDWI 或直接用 DEM 平坦度 + 高程阈值生成 watermask，赋 `waterColoringEnabled` 的水色 —— DEM 在库区是水面高程，模型上会天然是平台，加 mask 后像"水"。
4. 山体明暗：`materialSteepColor #4F5154`（陡坡）/ `materialFlatColor #C4E2ED`（缓坡）双色混合 —— Aira 的"雪山/高度"模式就靠这两色 + 高程渐变。

### 5.5 离线查看器（对应 Aira 的 3D 预览）

- three.js（本地 `three.module.js` + `OrbitControls` + `GLTFExporter` + `STLExporter`，全部 vendored，禁 CDN）。
- 交互：左键旋转 / 滚轮缩放 / 右键平移（OrbitControls 默认）；预设机位（俯视 45°、侧视）；垂直夸张实时滑块；着色模式切换（真彩/高度/灰度）；点击测高程（raycast）。
- 叠加：标题/副标题、比例尺、指北针、海拔区间色带、可选等高线（three.js 用 marching squares 自算，1 小时工作量，**Aira 没有，可作为差异化**）。
- 截图按钮（`renderer.domElement.toDataURL`）。
- 打开方式：`python3 -m http.server` 起本地服务（`file://` 下 fetch `terrain.bin` 会被 CORS 拦），或用 `viewer/serve.py`。

### 5.6 导出实现要点

| 格式 | 实现 | 关键坑 |
|---|---|---|
| **GLB** | three.js `GLTFExporter`（已验证存在：`examples/jsm/exporters/GLTFExporter.js`） | 纹理内嵌；顶点多时体积大（512 网格 + 2048 贴图 ≈ 15–25 MB）→ 可加 `meshopt`/Draco；Y-up 与 GIS Z-up 要对齐 |
| **STL** | `STLExporter`（已验证：`examples/jsm/exporters/STLExporter.js`），`binary:true` | 无颜色；导出前把变换烘焙进几何；单位 mm；1024 网格会得到 2.1M 三角 ≈ 105 MB → 建议 STL 用 512 网格 |
| **3MF** | **无现成 JS 导出器，需自研**：OPC(zip) + `3D/3dmodel.model` XML + `[Content_Types].xml` + `_rels/.rels`；颜色用 `<basematerials>` + 每三角 `pid/p1` | `mimetype` 必须作为 zip 第一项且 **stored（不压缩）**；3MF 规范见 3MF Consortium spec_core；建议在 PrusaSlicer/Bambu Studio 实测 |
| OBJ | `OBJExporter` + 手写 `.mtl` | 贴图路径易错，一般不用 |

### 5.7 建议交付目录（给实现阶段）

```
pushihe-terrain/
  data/aoi.geojson            # 已有（本任务产出）
  research/aira-teardown.md   # 已有
  research/references.md      # 已有
  data/dem/*.tif | cropped_dem.npy
  data/imagery/*.tif | texture.jpg
  scripts/fetch_dem.py fetch_s2.py build_terrain.py export_models.py
  viewer/index.html + assets (three.js, terrain.bin, texture.jpg)
  out/pushihe.glb  pushihe.stl  pushihe.3mf
  docs/使用说明.md
```

---

## 6. 研究区（AOI）规格

### 6.1 推荐 AOI

| 项 | 值 |
|---|---|
| WGS84 bbox | **124.6350, 40.3780, 124.7350, 40.4440**（W,S,E,N） |
| 尺寸 | 东西 **8.48 km** × 南北 **7.30 km**，对角线 11.18 km，面积 61.9 km² |
| 中心 | 约 40.411 N, 124.685 E |
| DEM 分辨率下采样 | 30 m → 359 × 238 px 原生格 |
| 内部 DEM 瓦片 | 2 个（1024×1024 内部 tile），Range 读取约 5.8 MB |
| 核心框（可选） | 124.643–124.712 E / 40.383–40.432 N（5.85 × 5.42 km，31.7 km²，约为推荐 AOI 的 51%） |

### 6.2 为什么是这个大小

1. **完整覆盖工程本体**：上库水面 bbox 124.6949–124.7046 E / 40.4157–40.4253 N；下库坝群 40.3879–40.4057 N / 124.6503–124.6538 E；两者水平距离 ≈ **4.4 km**（Δlat 1.78 km、Δlon 3.99 km），且上下库不在同一经线，需要对角线方向留量 → 对角线 11.2 km 才不贴边。
2. **与 Aira 的默认取景一致**：Aira 范围框默认 `areaScale=2 → radiusKm=4 → 直径 8 km`。我们的 8.5 km 正好落在 Aira 用户最常见的框内，观感可直接对标。
3. **四向留地形余量**：上库到东边界仅 3.0 km、下库到西南界 1.5 km，留有山体，模型切边时不会把水库切掉；Aira 的"底座 + 侧壁"模式需要可解释的山体轮廓。
4. **再大没有收益**：AOI 扩到 15 km 会把鸭绿江河谷/平原纳入，模型重心变成平地；且 30 m DEM 的真实采样只有 283–500 个，细节不会增加。
5. **不越过国境**：AOI 东边界 124.735 E，鸭绿江主航道约在 124.75–124.80 E，因此完全落在中国一侧，**避免把朝鲜领土纳入模型**（教学/展示合规）。

### 6.3 关键点（WGS84，高程为 SRTM30m 实测采样）

| 名称 | 纬度 | 经度 | 高程 | 证据 |
|---|---|---|---|---|
| 上水库水面中心（OSM way 956430431） | 40.42050 | 124.69972 | 373 m | OSM + opentopodata |
| 上库主坝（way 956430432，面板堆石坝 76.5 m） | 40.41931 | 124.70349 | — | OSM |
| 下库坝（way 672451672，"bypass dam"，推定混凝土重力坝 34.1 m） | 40.40454 | 124.65255 | 54 m | OSM + 采样 |
| 下游坝/堰（way 672450878，小孤山电站一线，推定） | 40.38866 | 124.65093 | 43 m | OSM + 采样 |
| 蒲石河电站隧道（way 274898018，通上库的公路隧道） | 40.41257 | 124.69809 | — | OSM |
| 蒲石河（鸭绿江一级支流，way 60757790） | 40.43499 | 124.65232 | 64 m | OSM + 采样 |
| 中文维基站点坐标（40°25′21″N 124°40′22″E，疑为地下厂房/开关站一带） | 40.42250 | 124.67278 | 81 m | zh.wikipedia |
| 英文维基站点坐标（wgCoordinates） | 40.42096 | 124.68359 | 229 m（SRTM 208 m，位于上下库之间的山坡中段） | en.wikipedia |
| 任务书给定 OSM 点位 | 40.422963 | 124.677283 | — | 任务书 |

### 6.4 工程几何自洽性核对

- 上库正常蓄水位 **392 m**，下库 **66 m** ⇒ 最大静水头 **326 m**，额定水头 308 m（公开资料）——与 DEM 采样（上库水面 373 m、下库谷底 43–54 m）自洽。
- 水平距离 4.4 km / 水头 326 m ⇒ **L/H ≈ 13.5**，属抽水蓄能常规区间（一般 8–20），说明上下库配对判读正确。
- 单机 300 MW × 4 = 1200 MW，年发电 18.60 亿 kWh、年抽水耗电 24.09 亿 kWh ⇒ 综合效率 ≈ 77%，与可逆混流式机组典型值一致。

---

## 7. 数据清单（主选 / 备选，均含许可）

### 7.1 DEM

| 用途 | 数据 | 分辨率 | URL | 许可 | key |
|---|---|---|---|---|---|
| **主选** | Copernicus DEM GLO-30 (COG) | 30 m (1″) | `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N40_00_E124_00_DEM/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif` | Copernicus DEM 免费开放，需署名（DLR/Airbus, "provided under COPERNICUS by the EU and ESA"） | 否 |
| 备选 1 | Copernicus DEM GLO-90 | 90 m | 同 S3 前缀 `Copernicus_DSM_COG_30_*` | 同上 | 否 |
| 备选 2 | SRTM 30 m / NASADEM | 30 m | `api.opentopodata.org/v1/srtm30m`（点查询，限速 1 req/s）；或 OpenTopography（需 key） | 公有领域/NASA | 否/是 |
| 备选 3 | ALOS World 3D 30 m | 30 m | JAXA 需注册 | 需注册 | 是 |

### 7.2 卫星影像（按「能否商用」排序）

| 用途 | 数据 | 分辨率 | 获取 | 许可 | key |
|---|---|---|---|---|---|
| **主选（商用 OK）** | Sentinel-2 L2A **TCI 真彩** | **10 m** | STAC: `earth-search.aws.element84.com/v1`；COG: `sentinel-cogs.s3.us-west-2.amazonaws.com` | Copernicus Sentinel 数据：免费、可商用、需署名（"Contains modified Copernicus Sentinel data 20XX"） | **否** |
| 备选 A（观感最佳） | EOX **s2cloudless 2025** WMTS | 10 m 源，瓦片 z14–z17 | `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg` | **非商用 CC BY-NC-SA 4.0；商用需 EOX Commercial Attribution-RestrictedUse 1.2 许可** | 否 |
| 备选 B（境内最新） | 天地图 影像 `img_w` WMTS | z1–z18 | `https://t{0-7}.tianditu.gov.cn/img_w/wmts?...&tk=KEY` | 需 `tk`；商用需授权；CGCS2000（≈WGS84，无 GCJ-02 偏移） | **是** |
| 备选 C（仅预览） | Esri World Imagery | ~0.3–1 m | `services.arcgisonline.com/ArcGIS/rest/services/World_Imagery` | Esri ToS 限制离线/衍生分发 | 否 |

### 7.3 矢量/底图（可选）

- OSM Overpass（水体/坝/道路/河/村名）：ODbL，需署名 "© OpenStreetMap contributors"。
- 地形晕渲：EOX `terrain` / `terrain-light` WMTS（同 EOX 许可）。
- 行政边界/地名中文：OSM `name:zh` 已含（"蒲石河""瓦房店"等）。

---

## 8. 数据核查记录（原始证据）

### 8.1 Copernicus DEM 瓦片 N40E124

```
HTTP/1.1 200 OK                     Content-Length: 48416238
Content-Type: image/tiff            Accept-Ranges: bytes
Last-Modified: Mon, 09 May 2022 14:21:35 GMT
ETag: "0fa18ea8e00f69934cce73797214a27c"
```

COG 头解析（`_raw/dem_head.bin`，前 64 KB + TIFF IFD 解析）：
```
ImageWidth=3600  ImageLength=3600  BitsPerSample=32(float32)  Compression=8(DEFLATE)
TileWidth=1024   TileLength=1024   SampleFormat=3(float)
ModelPixelScale=[1/3600, 1/3600, 0]       ← 1 弧秒 ≈ 30 m
ModelTiepoint=[0,0,0, 124.0, 41.0, 0]     ← 左上角 (124E, 41N)，覆盖 124–125E / 40–41N
GeoKey: "WGS 84"  ⇒ EPSG:4326
AOI 窗口：cols 2286–2645 / rows 2001–2239 = 359×238 px，命中 2 个内部瓦片 ≈ 5.8 MB
```

### 8.2 EOX s2cloudless WMTS

```
WMTSCapabilities.xml 200：图层含 s2cloudless-2017 … s2cloudless-2025（含 _3857 变体）、terrain、overlay 等
瓦片 200：image/jpeg 256×256（2020 层 z14/6178/13866 = 4783 B；z16/24714/55466 = 2839 B；2025 层 z14 同位置 5694 B）
许可（cloudless.eox.at/documentation/license）：非商用 CC BY-NC-SA 4.0；
      商用需 "EOX Commercial Attribution-RestrictedUse 1.2 License"；
      署名："EOxCloudless — https://cloudless.eox.at by EOX IT Services GmbH (Contains modified Copernicus Sentinel data "year")"
```

### 8.3 Sentinel-2 L2A（AWS COG，免 key）

```
STAC: earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items?bbox=124.60,40.37,124.74,40.45
  命中 S2A_51TXE_20261110_1_L2A  cloud_cover=0.0072%   tile=MGRS-51TXE
TCI.tif: HTTP 200, Content-Length 183947283, profile=cloud-optimized, Accept-Ranges: bytes
头解析：10980×10980, 3×uint8, DEFLATE, tile 1024, PixelScale=[10,10], EPSG:32651 (WGS84/UTM 51N), NoData=0
AOI 窗口：864×717 px，2 个内部瓦片 ≈ 4.2 MB
```

### 8.4 高程抽查（api.open-elevation.com / opentopodata srtm30m）

| 点 | 高程 |
|---|---|
| 40.4205, 124.6997（上库） | 373.4 m（SRTM 372） |
| 40.4045, 124.6526（下库坝） | 53.8 m（SRTM 50） |
| 40.4225, 124.67278（维基点） | 81.4 m |
| 40.3887, 124.6509（下游坝） | 42.6 m |

---

## 9. 可行性结论与风险

### 9.1 结论：**可行**，且不需要 Aira 的任何账号/接口

| 目标 | 判定 |
|---|---|
| 真实地形（DEM） | ✅ 30 m Copernicus，免 key，8.5 km AOI 仅 5.8 MB |
| 卫星贴图 | ✅ 10 m Sentinel-2 真彩，免 key，4.2 MB；比 Aira 的年度合成更清晰 |
| 可交互 3D | ✅ three.js，512 网格 52 万三角，普通笔记本 60 fps |
| GLB / STL / 3MF | ✅ GLB/STL 有现成导出器；3MF 需自研（1–2 天工作量） |
| 离线查看器 | ✅ 单机 http 服务 + vendored three.js |
| 复刻 Aira 观感 | ✅ 主要靠：六边形/矩形裁剪 + 垂直夸张 1.4 + 陡/缓坡双色 + 4 色 k-means 贴图 |

### 9.2 风险清单

| 级别 | 风险 | 影响 | 对策 |
|---|---|---|---|
| **高** | EOX s2cloudless 商用需付费许可（非商用才 CC BY-NC-SA） | 若直接用它做公司交付物 → 侵权 | 生产贴图用 Sentinel-2 L2A（免 key、可商用）；EOX 仅内部原型 |
| 中 | **地下厂房、输水隧洞、调压井无公开坐标** | 这些是地下结构，地表模型里不可见 | 模型只表现地表（水库/坝/道路）；如需示意，用虚线标注"输水系统投影"并注明"示意" |
| 中 | 下水库水面 OSM 未单独标注，只有两座坝 | 下库池面边界不确定 | 用 10 m Sentinel-2 + DEM 平区（高程 60–68 m）提取水面，或用 NDWI；标为"待复核" |
| 中 | GLO-30 是 **DSM**（含树冠/建筑），不是裸地 DTM | 林区山体偏高 5–15 m，水面可能被树冠"抹平" | 库区用影像/阈值修正；文档声明"DSM 近似" |
| 中 | 3MF 颜色实现 | 打印出来才发现不支持 | 用 `<basematerials>` + 三角 pid；在 PrusaSlicer / Bambu Studio 双端实测 |
| 低 | STL/GLB 体积（1024 网格） | 100 MB+，浏览器/邮件不便 | STL 用 512 网格；GLB 开 meshopt 压缩 |
| 低 | `file://` 下 fetch 被 CORS 拦 | 双击打开查看器白屏 | 随包提供 `serve.py`，文档写清"用 http 打开" |
| 低 | HarmonyOS Sans SC 字体商用授权 | 若复刻 Aira 字体需谨慎 | 用系统字体或思源黑体（SIL OFL） |
| 低 | 鸭绿江/朝方一侧 | 展示合规 | AOI 东界 124.735 E，未越江 |
| 低 | 时相 | 影像季节影响观感（冬季无雪 vs 夏季浓绿） | 提供 2–3 个时相可选，或选 5–10 月场景 |

### 9.3 待核项（留给实现/复核阶段）

1. 下库水面精确边界（10 m 影像 + NDWI 复核）。
2. 地面开关站/地下厂房洞口位置（可用高分影像目视确认，或向业主索取）。
3. 上库正常蓄水位 392 m 与 DEM 水面 373 m 的差异（DEM 为 DSM，坝前水面高程取 373 m 说明库水位当时低于正常蓄水位；模型以 DEM 为准即可）。
4. 3MF 颜色在目标切片器上的表现。
5. Copernicus DEM 署名文案的最终措辞（建议照抄 ESA 官方："© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"）。

---

## 10. 证据索引

**本地取证文件**（`pushihe-terrain/research/_raw/`）

| 文件 | 内容 |
|---|---|
| `e-B6FMjIzi.js` | Aira 主 bundle 2,464,038 B（md5 `5960b5733f5b052afa9c6025c92ba447`），本文所有 @偏移 均指此文件字节偏移 |
| `a-DWFAKx9n.css` | 样式 227,519 B（配色/字体统计来源） |
| `i18n_all.txt` | 1,810 行从 bundle 抽出的 i18n（每行：字节偏移 TAB key TAB 文案），含中英两套 |
| `region_terrain_defaults.txt` | bundle 1,125,000–1,145,000 切片（modelParams 默认值区域） |
| `landing-dom.html` | 落地页 DOM（chromium --headless dump） |
| `shots/aira-landing.png` | 落地页截图 97,756 B（chromium headless） |
| `dem_head.bin` / `s2tci_head.bin` | DEM / Sentinel-2 COG 前 64 KB（TIFF IFD 解析用） |
| `eox/*.jpg`、`s2_preview.jpg` | EOX 瓦片与 S2 快视图样本 |
| `ov_out.json`、`way_*.json` | OSM 查询结果 |

**关键 bundle 偏移**

| 偏移 | 内容 |
|---|---|
| ~285,132 | `So=112, Co=1024`、`wo()` 尺寸量化、`LE` modelParams 默认值 |
| — | `tU=Co*90/1e3=92.16`、`nU(e)` 30/90 m 判定 |
| ~1,129,000 | 参数滑块范围（meshResolution 256–1024 step128 等） |
| ~1,756,254 | `gH="/api/satellite/wms"`、`TRUE_COLOR`、`2023-01-01/2024-12-31`、WMS 参数装订、`maxPx=2048`、k-means `oH(e,4)` |
| ~1,876,000 | `settings.sources` 数据来源署名数组 |
| ~2,312,860 | 导出打包函数 `y$`（magic/JSON头/float32/validMask/palette/索引、gzip ≥64KB、SSE） |
| 290,677–325,000 | i18n 全量（zh + en） |

**外部链接**

见 `pushihe-terrain/research/references.md`。
