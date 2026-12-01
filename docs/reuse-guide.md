# 换一座电站：通用化管线用法

> 适用范围：任何有 Sentinel-2 覆盖、在 Copernicus GLO-30 范围内（60°N 以南为主）的站点。
> 蒲石河的构建结果不受影响（`site.config.json` 锁定了瓦片与场景）。

## 1. 三条命令

```bash
# ① 脚手架（在本仓库内执行；会复制 scripts/ viewer/ package.json）
node scripts/new-site.mjs --slug=xinjian-terrain \
  --title="新建抽水蓄能电站 · 真实 3D 地形" \
  --place="河北省承德市" --bbox=116.62,41.65,116.70,41.71 --out=../xinjian-terrain

# ② 进目录装依赖并取数（自动找 DEM 瓦片 + 自动选最云少的 Sentinel-2 场景）
cd ../xinjian-terrain && npm install && npm run acquire && npm run verify:data

# ③ 出模型（四格式 + 离线查看器 + 截图）与自检
npm run build && npm run verify
```

先改 `data/aoi.geojson`：把矩形换成实际库区多边形，并加几个带 `elevation_srtm_m` 的参考点（上库、坝、厂房），`verify:data` 会拿 GLO-30 与这些点做高程交叉校验。

## 2. 只改配置就能调的东西（`site.config.json`）

| 字段 | 作用 |
|---|---|
| `slug` | 输出文件名前缀、GLB/OBJ/3MF 内部名称、manifest 的 `name` |
| `title` / `place` | 模型标题与地点（写入 manifest、OBJ 注释、3MF 元数据） |
| `aoi.path` / `aoi.featureId` | AOI 文件与主要素 id |
| `dem.bufferFraction` | 裁剪外扩比例（默认 0.125，`verify:data` 要求 10–15%） |
| `dem.tile` | 留 `null` 自动推导；写上则锁定（复现历史构建用） |
| `imagery.maxCloudCover` / `datetime` | 自动选景的云量与时间窗 |
| `imagery.sceneId` | 留 `null` 自动搜索；写上则锁定单景 |
| `imagery.targetMetersPerPixel` | 贴图重采样分辨率（默认 10 m） |
| `model.*` | 网格、垂直夸张、打印尺寸、底座、等高线间隔、配色；仍可被 CLI 覆盖 |

CLI 覆盖示例（不改配置）：

```bash
node scripts/build-terrain.mjs --mesh=1024 --model-size-mm=200 --contour=25 --out=out-200mm
node scripts/acquire-data.mjs --scene=S2B_50TMM_20260903_1_L2A   # 指定场景
node scripts/acquire-data.mjs --force                            # 重下 DEM
```

## 3. 自动推导规则（已实测校验）

**DEM 瓦片**：`Copernicus_DSM_COG_10_{N|S}{纬度2位}_00_{E|W}{经度3位}_00_DEM`
- 名称取**西南角**整数度，覆盖 `[lon, lon+1) × [lat, lat+1)`；`N40_00_E124_00` = 40–41°N, 124–125°E。
- 北/东边界按 `ceil(v-ε)-1` 取整，避免多下一块。
- 跨 1° 边界 → 自动下 2–4 块并在本地栅格上镶嵌（`acquire` 内完成，后续流程无感）。
- 全海洋格返回 404 → 跳过；全部缺失才报错。
- **注意**：>50°N 的瓦片不是 3600×3600（如 `N50` 是 2400×3600、2″/px）。单瓦片路径不受影响，但跨分辨率镶嵌会明确报错。

**Sentinel-2 场景**：`POST /v1/search`（Earth Search）
- 用 `query` 扩展过滤（**不是** `filter`/cql2，后者会被静默忽略）。
- 条件：`eo:cloud_cover < maxCloudCover`、`s2:degraded_msi_data_percentage < 1`，按 `properties.eo:cloud_cover` 升序。
- 再用**真实 footprint 多边形**判 AOI 四角是否都在景内（不能用 `item.bbox`，它是旋转四边形的外接框，会假阳性）。
- TCI 地址直接取 `assets.visual.href`，不自己拼 S3 路径；`visual-jp2` 不是给贴图用的。

**UTM**：从场景 `grid:code`（如 `MGRS-51TXE`）取带号与半球 → `EPSG:32651`，再据此把经纬度投影到该景像素坐标。不再写死 51N。

## 4. 不做通用化的部分

- `print/`（四色 Bambu 分件）是**按站点定制**的：水体掩膜阈值、上下库水面 OSM 面、建筑/道路精选、四色分层高程阈值都要人判。新站点建议先出单色/贴图模型，再单独做四色。
- `render/` 的构图（相机、9 个关键点投影）假定 AOI 内有 OSM 关键点；新站点没写参考点时截图的点位校验会自动跳过。
- 面板/矩阵拼图、六边形裁剪、GLB 压缩等增强见 `docs/next-steps.md`。

## 5. 换站点后的验收

```bash
npm run verify:data        # 17 项：DEM 覆盖 AOI、缓冲比例、高程统计、影像对齐、云量
npm run verify             # 15 项：四格式几何一致、水密、3MF CRC、地理反算、查看器 0 外链
npm run verify:determinism # 二次构建 sha256 全一致（约 30 s）
```

期望：`verify:data` 与 `verify` 全绿；`verify:determinism` 中所有文件 sha256 一致。

> 实测记录（2026-12-01）：天荒坪（浙江安吉，119.57–119.63E / 30.44–30.50N）用 `new-site.mjs` 从零生成，自动选中 `S2A_50RQU_20240303_0_L2A`（云量 0.03%）、DEM 瓦片 `N30_00_E119_00`，`verify` 15 项全过。
