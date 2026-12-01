# 蒲石河抽水蓄能 · 拓竹四色分件 3MF（t2）

基于上游 **satprint 0.5.2（BSD-3-Clause，未修改源码，作为库调用）** 生成。
选型与上游实测见 [research.md](research.md)。

> **Bambu Studio 导入四色不显示？** 优先用 Aira 同款结构的
> `out/geo-relief-pushihe-4color-bambu-aira-single.3mf`，导入弹窗点 **Append**，不要点 **Color match**；2026-12-01 已实机确认可用。
> 原始交付说明见 [README-bambu-aira.md](README-bambu-aira.md)，**可复用的根因与检查清单**见 [bambu-3mf-color-import.md](bambu-3mf-color-import.md)。
> **最新版（净版三色 v6：480×448 等值线精准切面去锯齿防抖）见 [README-v6.md](README-v6.md)**；上一版 v5（补回下水库坝下游河道两级平水 + 去底部黑块）见 [README-v5.md](README-v5.md)；更早版本见 [README-v4.md](README-v4.md) / [README-v3.md](README-v3.md) / [README-smooth-v2.md](README-smooth-v2.md)。

## 净版三色 v6（2026-12-01，最新推荐）

在 v5 基础上加密至 `480×448`（`0.313 mm/格`），对 4 条水岸（切 `4,214` 面）与 450 m 山体高程分界（切 `3,246` 面）做精确 **Marching-Triangles 等值线切面 + 共形侧壁细分**，彻底消除规则网格锯齿并零损失保留山体细节。

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-v6.3mf](../out/geo-relief-pushihe-v6.3mf) | **Bambu 优先**：单顶层对象、每三角三色，448,758 三角，5,323,177 B |
| [../out/geo-relief-pushihe-v6-parts.3mf](../out/geo-relief-pushihe-v6-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，5,323,282 B |
| [../out/geo-relief-pushihe-v6-preview.png](../out/geo-relief-pushihe-v6-preview.png) | 真实 3MF 网格斜视 + 俯视预览 |
| [../out/geo-relief-pushihe-v5-vs-v6-zoom.png](../out/geo-relief-pushihe-v5-vs-v6-zoom.png) | 真实 3MF 网格 4× 局部放大对照（v5 vs v6 去锯齿） |
| [build-report-v6.json](build-report-v6.json) | 构建参数、切面统计、四级水面与坝体明细 |
| [verify-report-v6.json](verify-report-v6.json) | 独立校验 71 项全部 PASS（含闭合流形、一致外法向、85.3% 自由角度边界） |
| [README-v6.md](README-v6.md) | 完整交付说明、哈希、复现、导入步骤 |

- 颜色（AMS 1–3）：深灰 `#4E545A`（`<450 m` + 护岸 + 底座，81.38%）/ 浅灰 `#C9CDD1`（`≥450 m` + 三座坝，10.68%）/ 蓝 `#2F76B5`（四级严格水平水面：上库 382.0 / 下库 59.0 / 中游 39.38 / 下游 32.10 m，7.94%，z 跨度 0.0 mm）。
- 导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

## 净版三色 v5（2026-12-01，上一版）

补回下水库坝下游至下游坝以南的蒲石河主河道（方案 B 两级平水），并去除底部黑块与侧壁黑色，转为三色 AMS；详见 [README-v5.md](README-v5.md)（校验 69 项 PASS）。

## 净版四色 v4（2026-12-01，历史版）

按“下游水面那块咋还有很多黑色”的反馈修色：黑色阈值 100 m → **60 m**，下库约 2 km 内 <100 m 低地强制深灰，水面按面质心判蓝；几何、三坝、无道路、1 格护岸沿用 v3。

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-4color-v4.3mf](../out/geo-relief-pushihe-4color-v4.3mf) | **Bambu 优先**：单顶层对象、每三角四色，301,526 三角，3,568,617 B |
| [../out/geo-relief-pushihe-4color-v4-parts.3mf](../out/geo-relief-pushihe-4color-v4-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，3,568,657 B |
| [../out/geo-relief-pushihe-4color-v4-preview.png](../out/geo-relief-pushihe-4color-v4-preview.png) | 斜视 + 俯视预览 |
| [../out/geo-relief-pushihe-v3-vs-v4.png](../out/geo-relief-pushihe-v3-vs-v4.png) | v3 / v4 下库黑区左右对照 |
| [build-report-v4.json](build-report-v4.json) | 构建参数、分色/水面/坝体明细 |
| [verify-report-v4.json](verify-report-v4.json) | 独立校验 71 项全部 PASS |
| [README-v4.md](README-v4.md) | 完整交付说明、哈希、复现、导入步骤 |

- 颜色：槽1 纯黑 #1A1A1A <60 m 深河道；槽2 深灰 #4E545A 60–450 m + 护岸 + 下库低地；槽3 浅灰 #C9CDD1 ≥450 m + 3 坝；槽4 蓝 #2F76B5 水面。
- 顶面占比 黑 1.8548% / 深灰 80.8473% / 浅灰 10.7581% / 蓝 6.5399%；下库多边形内顶面黑 0、1.99 km 内黑 0。
- 导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

## 净版四色 v3（2026-12-01，上一版）


按用户最新反馈：山体只保留纯黑/深灰/浅灰三档；**整个模型无任何道路**，移除隧道出口与开关站、只留三座坝；水面外扩 1 格水平护岸，蓝面不再接黑面。

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-4color-v3.3mf](../out/geo-relief-pushihe-4color-v3.3mf) | **Bambu 优先**：单顶层对象、每三角四色，301,526 三角，3,605,662 B |
| [../out/geo-relief-pushihe-4color-v3-parts.3mf](../out/geo-relief-pushihe-4color-v3-parts.3mf) | 备选：Terrain / Dams 两个顶层对象，3,605,720 B |
| [../out/geo-relief-pushihe-4color-v3-preview.png](../out/geo-relief-pushihe-4color-v3-preview.png) | 斜视 + 俯视预览 |
| [build-report-v3.json](build-report-v3.json) | 构建参数、分色/水面/坝体明细 |
| [verify-report-v3.json](verify-report-v3.json) | 独立校验 66 项全部 PASS |
| [README-v3.md](README-v3.md) | 完整交付说明、哈希、复现、导入步骤 |

- 颜色：槽1 纯黑 #1A1A1A <100 m；槽2 深灰 #4E545A 100–450 m；槽3 浅灰 #C9CDD1 ≥450 m + 3 坝；槽4 蓝 #2F76B5 水面。
- 301,526 三角；顶面占比 黑 16.5181% / 深灰 66.5491% / 浅灰 10.7581% / 蓝 6.1747%；水岸蓝-黑共享边 0 条。
- 导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

## 平滑四色 v2（2026-12-01，上一版）

针对下库坝位、像素感、水面找平、上库环路误判、高海拔灰色重做，**一张连续网格 + 每三角颜色**，旧文件全部保留。

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-4color-smooth-v2.3mf](../out/geo-relief-pushihe-4color-smooth-v2.3mf) | **Bambu 优先**：单顶层对象、每三角四色，335,186 三角，4,071,755 B |
| [../out/geo-relief-pushihe-4color-smooth-v2-parts.3mf](../out/geo-relief-pushihe-4color-smooth-v2-parts.3mf) | 备选：Terrain / Buildings / Roads 3 个顶层对象，4,070,534 B |
| [../out/geo-relief-pushihe-4color-smooth-v2-preview.png](../out/geo-relief-pushihe-4color-smooth-v2-preview.png) | 斜视 + 俯视预览 |
| [build-report-smooth-v2.json](build-report-smooth-v2.json) | 构建参数与分色/水面/坝体明细 |
| [verify-report-smooth-v2.json](verify-report-smooth-v2.json) | 独立校验 62 项全部 PASS |
| [README-smooth-v2.md](README-smooth-v2.md) | 完整交付说明、哈希、复现、导入步骤 |

- 尺寸 150.0×139.893×31.331 mm，309,363.756 mm³，闭合 2-流形。
- 颜色：槽1 黑 <100 m + 道路；槽2 中灰 100–450 m；槽3 浅灰 ≥450 m + 建筑/坝；槽4 蓝水面。
- 上库水面 382.0 m（OSM∩NDWI>0.1，剔除环库道路）；下库 59.0 m；蓝三角顶点 z 只有 8.0424/19.6527 mm。
- 下库主坝 way/672451672 真实 332.2 m（公开 336 m），平面缩放 1.0，坝顶 70.1 m。
- 导入仍为 **File → Open**，弹窗点 **Append**，不要点 Color match。

## 产物

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-4color.3mf](../out/geo-relief-pushihe-4color.3mf) | 四色 3MF，4 个独立 part，含 Bambu `model_settings.config` 槽位映射，1,818,309 B |
| [../out/stl-4color/01-terrain.stl](../out/stl-4color/01-terrain.stl) | 山体/地形（挤出机 1） |
| [../out/stl-4color/02-water.stl](../out/stl-4color/02-water.stl) | 水体：上水库 + 下水库及上游河道（挤出机 2） |
| [../out/stl-4color/03-buildings.stl](../out/stl-4color/03-buildings.stl) | 建筑物/构筑物，5 个实体（挤出机 3） |
| [../out/stl-4color/04-roads.stl](../out/stl-4color/04-roads.stl) | 道路，5 个连通网络（挤出机 4） |
| [../out/geo-relief-pushihe-4color-preview.png](../out/geo-relief-pushihe-4color-preview.png) | 预览渲染：斜视 3D + 俯视分件/槽位图 |
| [build-report.json](build-report.json) | 生成参数、数据来源、各 part 三角数/体积/包围盒 |
| [verify-report.json](verify-report.json) | 自动校验结果（33 项全部 PASS，含上库坝 O1 闭环） |
| [verification-addendum-o1.md](verification-addendum-o1.md) | 上库坝 O1 修复证据及旧独立评审哈希边界 |

既有四格式产物 `out/geo-relief-pushihe.{3mf,glb,stl,obj}` 未改动（SHA-256 基线见
[data/original-out.sha256](data/original-out.sha256)，校验脚本每次核对）。

## 精细版 -fine（2026-12-01）

按用户反馈修正：① DEM 200×187 → **400×373**，减轻山体交界/色带马赛克；② 三座坝改 **平顶坝**，坝顶只略高于最近水面；③ 隧道口建筑与开关站平面/高度缩小。旧文件均保留。

| 文件 | 说明 |
| --- | --- |
| [../out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf](../out/geo-relief-pushihe-4color-bambu-aira-single-fine.3mf) | **Bambu 优先**：单顶层对象、每三角四色，694,052 三角，7,169,984 B |
| [../out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf](../out/geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf) | 备选：Terrain/Water/Buildings/Roads 4 个顶层对象，7,166,205 B |
| [../out/geo-relief-pushihe-4color-bwgb-fine.3mf](../out/geo-relief-pushihe-4color-bwgb-fine.3mf) | 六 part 原始结构，7,002,041 B，SHA-256 `1c8da09a…20b841d` |
| [../out/geo-relief-pushihe-4color-bwgb-bambu-fine.3mf](../out/geo-relief-pushihe-4color-bwgb-bambu-fine.3mf) | 六 part + `m:colorgroup`，7,007,298 B |
| [../out/stl-4color-bwgb-fine/](../out/stl-4color-bwgb-fine/) | 6 个独立 STL |
| [../out/geo-relief-pushihe-fine-comparison.png](../out/geo-relief-pushihe-fine-comparison.png) | 修改前/后预览对照 |
| [verify-report-bwgb-fine.json](verify-report-bwgb-fine.json) | 精细版校验报告，全部 PASS |

- **尺寸/体积**：150.0 × 139.893 × 31.331 mm，694,052 三角，310,344.429 mm³，板中心 (128,128)。
- **坝顶**：上库 394.7 m（水面 382.7 m）、下库 71.0 m（水面 59.0 m）、下游坝 117.26 m（周边无水，用局部地面最高 +12 m）；均为平顶，不再用 `ground.max()+20m×8`。
- **构筑物**：隧道口建筑 4 m ×1.5，开关站 3 m ×1.5；普通建筑仍 ×8 高度。
- **复现**：

```bash
PUSHIHE_SUFFIX=-fine PUSHIHE_DEM_COLS=400 python3 print/scripts/build-4color-bwgb.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/patch-bambu-colorgroup.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/build-bambu-aira-style.py
PUSHIHE_SUFFIX=-fine PUSHIHE_EXPECT_WATER_CELLS=10289 python3 print/scripts/verify-4color-bwgb.py
PUSHIHE_SUFFIX=-fine python3 print/scripts/verify-bambu-aira-style.py
```

## 范围与尺寸（以下为 -fine 之前的 200×187 基线；精细版数据见上一节）

* 实际 bbox（W,S,E,N）：**124.643, 40.383, 124.712, 40.432**（`data/aoi.geojson` 核心 AOI），
  地面 5842.2 × 5448.6 m = **31.83 km²**，低于 satprint 的 40 km² 建筑上限，无需切块。
* 模型 **150.0 × 139.893 × 31.282 mm**，单位 millimeter，长边 150 mm，
  在 256×256 打印板上居中（几何中心 128.000, 128.000）。
* 高程跨度 30.0–705.53 m，地形起伏 24.282 mm + 7 mm 底座；
  水平比例 1:38,948，垂直夸张 1.4（与既有四格式产物 zScale 一致）。
* 合计 **179,328 三角形、310,049.6 mm³**（四 part 之和）。

## 四色 part ↔ 耗材槽位（固定）

| 挤出机/AMS 槽位 | part（3MF object 名） | 中文 | 颜色 | 三角形 | 体积 mm³ |
| --- | --- | --- | --- | --- | --- |
| 1 | `land` | 山体/地形 | #8A9A5B | 152,408 | 308,216.8 |
| 2 | `water` | 水体 | #2F6FB3 | 11,628 | 873.5 |
| 3 | `buildings` | 建筑物/构筑物 | #E8E8E8 | 88 | 706.3 |
| 4 | `roads` | 道路 | #4A4A4A | 15,204 | 252.9 |

**没有第 5 色**（不加 border/frame）。Bambu Studio / OrcaSlicer 打开后是一个对象、
4 个可单独选中的 part；`Metadata/model_settings.config` 中每个 part 的
`extruder` 已按上表写死，换耗材只需改对应槽位的丝料。四个 part 均 watertight
（有向边无重复、边界边 0）。

## 数据来源与关键数量

* **DEM**：本地 `data/dem/dem.f32`（Copernicus GLO-30，30 m，Float32LE，450×297），
  双线性重采样到核心 AOI 的 200×187 栅格（≈30 m 地面采样，不虚构细节），
  **未走 AWS Terrarium**，高程源与既有四格式产物一致。
* **水体 2 个多边形，合计 2,568 个水面格（6.94%），0.6 mm 水皮**：
  * 上水库：OSM `way/956430431`（`natural=water`），540 格 / 306.14 mm²；
  * 下水库及上游河道：Sentinel-2 L2A 同景（`S2A_51TXE_20240827_0_L2A`）B03/B08
    计算 **NDWI > 0.1**，取最大连通分量 25,412 px（2,540,625 m²，10 m 像元），
    轮廓化后裁到核心 AOI，2,023 格 / 1,146.87 mm²。
    下库 OSM/Overture 均无水面面要素，故按 captain 口径用 NDWI 补齐，**不是 RGB 猜的**。
* **建筑物/构筑物 5 个实体**（Overture 实测网络超时失败、OpenFreeMap 矢量瓦片仅 1 栋）：
  OSM `way/1019397031` 建筑（991 m²）、`way/1019397032` 开关站 power=substation（4,967 m²）、
  `way/672451672` 下水库坝体、`way/672450878` 下游坝体、`way/956430432` 上水库坝体（坝体为 OSM 折线按 24 m 坝顶宽缓冲成面）。
  地下厂房 `way/1019397033`（power=plant, location=underground）与输水管道
  `way/956430430` 属地下设施，**不进入地表模型**。
* **道路**：OpenFreeMap 矢量瓦片 z14，30 条中心线 → 5 个连通实体，
  `detail="all"`，最小路宽 0.8 mm、路面抬高 0.4 mm。

## 安装与复现

```bash
cd geo-relief-pushihe

# 依赖（当前工作区 satprint 在 t1 的 research 环境，其余在 print/.deps）
python3 -m pip install --target print/.deps "satprint==0.5.2" matplotlib numpy shapely requests
export PYTHONPATH=print/.deps:print/research/_env/site
export HOME=$PWD/.home TMPDIR=$PWD/.tmp

# 1) 可选：重新取 Sentinel-2 B03/B08 计算 NDWI（已缓存 print/data/ndwi/，需 node + geotiff）
node print/scripts/acquire-ndwi.mjs

# 2) 水面（OSM 上库 + NDWI 下库）与建筑物 GeoJSON
python3 print/scripts/prepare-features.py

# 3) 生成四色 3MF + 每色 STL + 预览 PNG（约 10 s，矢量瓦片已缓存）
python3 print/scripts/build-4color.py

# 4) 独立校验（单位/part/槽位/水密/尺寸/原产物未改动）
python3 print/scripts/verify-4color.py
```

中间数据：`print/data/water-polygons.geojson`（上/下库水面）、
`print/data/buildings.geojson`（5 个构筑物）、`print/data/osm-structures-core.json`
（Overpass 原始返回，经 maps.mail.ru 镜像）、`print/data/ndwi/`（B03/B08/NDWI 栅格）。

## 相对上游 satprint 的改动（均为调用侧，未 patch 上游）

1. **本地 DEM + bbox 裁剪**：satprint CLI 的 `--file` 不能与 `--bbox` 同用；
   本脚本直接构造 `Heightmap(data, ground_width_m, ground_height_m, source, bbox)`，
   用本地 GLO-30 裁核心 AOI，对应调研改造点 a。
2. **水面改为本地 GeoJSON**：跳过 `water_from_vector_tiles`（矢量瓦片缺下库水面），
   把 OSM 上库 + NDWI 下库多边形直接传给 `multicolor_parts`，对应改造点 b/c。
3. **建筑改为本地 GeoJSON**：Overture 在本环境不可用，改用 OSM 建筑/开关站/坝体，
   对应改造点 c。
4. **打印可视性放大（重要，非测绘成果）**：1:38,948 下真实建筑不足毫米，
   普通建筑、开关站及两座下库坝轮廓绕质心放大 **×3**；上水库坝保持 **×1** 真实平面尺寸（XY 对角约 18.664 mm），避免约 717 m 长坝被放大到约 55 mm；所有构筑物高度方向放大 **×8**、最小结构高 0.8 mm；
   建筑 6 m / 开关站 5 m / 坝体 20 m 的高度是**打印模型假设**，不是 OSM 标签或实测值。
   打印高度分别约 1.23 / 1.03 / 4.11 mm。
5. **固定四槽位**：不加 frame/border，part 顺序 land→water→buildings→roads，
   satprint 按颜色首次使用顺序编号，恰好得到 1/2/3/4。
6. 预览用 matplotlib（斜视 3D + 俯视槽位图），不依赖切片器截图。

## 精度与许可提示

* 高程 GLO-30（水平/垂直 RMSE < 4 m 量级）、NDWI 岸线为 10 m 像元阈值提取并简化，
  坝体轮廓为线缓冲近似 —— **整体是可视化/打印模型，不是测绘或工程设计成果**。
* DEM © DLR/Airbus（Copernicus）；影像含 modified Copernicus Sentinel data 2024；
  水体/建筑/道路 © OpenStreetMap contributors（ODbL），道路瓦片 OpenFreeMap。
  3MF 的 `Copyright` 元数据已写入相同归属。
* 分件 STL 仅供检查/单独切片；四色打印请以 3MF 为准（STL 不带槽位信息）。
