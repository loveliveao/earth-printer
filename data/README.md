# 蒲石河地形数据（t2 交付）

本目录是后续网格生成（t3）与离线查看器 / GLB·STL·3MF 导出（t4）的**唯一数据入口**。

- 全部数据来自**免登录、免付费、可商用**的公开源（Copernicus DEM on Maxar AWS Open Data、Sentinel-2 L2A on Element84 earth-search）。
- **未调用 Aira 任何登录/付费接口。**
- **未下载、未使用、不交付 EOX s2cloudless**（许可 CC BY-NC-SA 4.0 非商用）。t1 曾在 `research/_raw/eox/` 留有对比小样，属调研取证，**不得进入 out/ 或交付物**。
- 大文件只落在 `data/source/`，已由 `pushihe-terrain/.gitignore` 排除。

## 1. 文件清单

| 路径 | 说明 | 大小 |
|---|---|---|
| `dem/dem.f32` | 裁剪后高程：**小端 Float32，行优先 north→south**（第 0 行 = 最北） | 522.1 KiB（534 600 B） |
| `dem/dem.json` | DEM 元数据：width/height/bounds/min/max/noData/来源/校验和/裁剪参数 | — |
| `imagery/satellite.jpg` | 卫星贴图，RGB JPEG q90，**与 DEM bounds 逐位相同** | 286.1 KiB（293 001 B） |
| `imagery/satellite.json` | 影像元数据：STAC 场景、读取窗口、m/px、像素统计、署名、许可 | — |
| `validation.json` | 自动校验报告（**18 项，全部 passed**） | — |
| `aoi.geojson` | t1 交付的研究区 + 9 个关键点（WGS84 / EPSG:4326） | 7.6 KiB |
| `source/` *(gitignored)* | 整幅 GLO-30 COG 47 MiB + 两份 STAC 快照 | 47 MiB |

## 2. 消费约定（给 t3 / t4）

```js
import fs from 'node:fs/promises';
const meta = JSON.parse(await fs.readFile('data/dem/dem.json', 'utf8'));
const z = new Float32Array(await fs.readFile('data/dem/dem.f32'));   // 小端
// 索引：z[y * meta.width + x]；x 增大 -> 向东，y 增大 -> 向南（原点在西北角）
const [west, south, east, north] = meta.bounds;
const lon = west + (x + 0.5) / meta.width  * (east - west);
const lat = north - (y + 0.5) / meta.height * (north - south);
```

| 约定 | 值 |
|---|---|
| 坐标系 | **EPSG:4326**，等经纬度矩形网格（非 UTM） |
| bounds 顺序 | `[west, south, east, north]` = `[124.6225, 40.369722222, 124.7475, 40.452222222]` |
| 像元对齐 | **中心对齐**（半像元内缩），见上式 `+0.5` |
| DEM 像元地面尺寸 | ≈ **19.97 m（EW）× 24.95 m（NS）**（源 GLO-30 为 30 m，见 §6.1） |
| 影像像元地面尺寸 | ≈ **10.003 m（EW）× 10.004 m（NS）** |
| noData | `dem.json.noData.outputValue = -9999`；本窗内 **noData 像元 = 0**，无需空洞修补 |
| 垂直基准 | Copernicus DEM GLO-30 采用 **EGM2008 大地水准面**正高，与公开水位/水头资料同口径 |
| 贴图 UV | `u = (lon - west)/(east - west)`，`v = 1 - (lat - south)/(north - south)`；three.js `flipY` 保持默认 `true` 即与 JPEG 方向一致，**无需二次配准** |

## 3. 来源、许可与署名

### 3.1 DEM — Copernicus DEM GLO-30（DSM，30 m）

| 项 | 值 |
|---|---|
| 产品 | `Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif` |
| 规格 | 3600 × 3600 float32，EPSG:4326，origin `[124, 41]`，res `1/3600`°（30 m） |
| 托管 | Maxar **AWS Open Data**（Cloud-Optimized GeoTIFF，免 key、免登录） |
| URL | `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N40_00_E124_00_DEM/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif` |
| SHA-256 | `08aca334c2d50742d42516a46be79d670d5e7d4f0f3795df0b46faed176c8a2d` |
| 许可 | Copernicus / Airbus 开放数据条款 + Maxar Open Data Program：**允许商用、允许再分发派生成果**，要求保留来源署名，不得单独转售原始 DEM。本项目仅输出派生网格/模型，属许可内用法。 |

署名文本（t3/t4 交付物直接沿用）：

> © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.

### 3.2 卫星影像 — Sentinel-2 L2A 真彩色合成（TCI，10 m）

| 项 | 值 |
|---|---|
| 场景 | `S2A_51TXE_20240827_0_L2A`（Sentinel-2A，MGRS 51TXE） |
| 拍摄时间 | 2024-08-27T02:36:31Z（**生长季、无积雪**） |
| 全场景云量 | **0.004363 %** |
| 数据项 | 官方 L2A `TCI.tif`（B04/B03/B02 大气校正真彩色），EPSG:32651（UTM 51N），10 m/px |
| 检索 | Element84 **earth-search** STAC API `https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/S2A_51TXE_20240827_0_L2A` |
| 取数 | `https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/51/T/XE/2024/8/S2A_51TXE_20240827_0_L2A/TCI.tif`（COG HTTP Range 窗口直读，免 key） |
| 贴图 SHA-256 | `e82eae3074a51f47920a1a6437ceac0a829e867a15e1ef08145c8a5f92ee38b4` |
| 许可 | **Copernicus Sentinel data 全开放许可**（free & open，允许商用，唯一义务是保留来源署名） |

署名文本（t3/t4 交付物直接沿用）：

> Contains modified Copernicus Sentinel data 2024; processed from Sentinel-2 L2A TCI via Earth Search (Element 84) / AWS Open Data.

**换场景备选**（同为免费开放许可，脚本可直接重跑）：Microsoft Planetary Computer、USGS Landsat-9 C2 SR。
**明确排除**：EOX s2cloudless-2020（CC BY-NC-SA 4.0 非商用）、天地图（需 tk）、任何需登录或付费的图层、Aira 自身的 `/api/terrain/dem` 与 `/api/satellite/wms`。

## 4. 复现命令

```bash
cd pushihe-terrain
npm install --cache /workspace/VibeCoding/scratch/npm-cache    # geotiff ^2.1.3, sharp ^0.34.5
node scripts/acquire-data.mjs    # 下载源 -> 裁剪 DEM -> 重投影影像 -> 写 data/dem 与 data/imagery
node scripts/verify-data.mjs     # 18 项校验 -> 写 data/validation.json（任一失败 exit 1）
```

两个脚本只写 `pushihe-terrain/` 内路径。`verify-data.mjs` 的退出码可直接当 CI 断言用。

### 4.1 裁剪与重采样参数

| 参数 | 值 |
|---|---|
| 输入 AOI（t1） | `124.635, 40.378 – 124.735, 40.444`（8.48 × 7.30 km） |
| 外扩比例 | **每侧 12.5 %**（任务要求 10–15 %；实测 EW 12.5 %、NS 12.66 %） |
| 外扩像元 | `[左45, 上30, 右45, 下30]`（DEM 源像元） |
| 输出 bounds | `[124.6225, 40.369722222, 124.7475, 40.452222222]` → 12.50 × 9.16 km，**61.9 km² AOI + 缓冲** |
| DEM 输出网格 | **450 × 297** = 133 650 像元；源读取窗口 `[2241, 1972, 2691, 2269]`（右/下为开） |
| 影像输出网格 | **1058 × 917**；源读取窗口 `[3754, 2054, 4841, 2999]`（右/下为开） |
| 坐标转换 | 自实现 **WGS84 → UTM 51N**（Krüger 级数正解），未引入 proj/proj4 依赖 |
| 重采样 | DEM 与影像均为**双线性**（避免最近邻阶梯；单景无瓦片接缝） |
| 影像几何基准 | **强制复用 DEM 的 bounds 与像元数比例**，保证两者像元地理中心严格对应 |
| 输出编码 | `Buffer.writeFloatLE` 小端 Float32；JPEG quality 90、chroma 4:4:4 |
| noData 处理 | 源窗口内 nodata = 0；兜底：非有限值或 `[-1000, 9000] m` 之外写 `-9999`（实际未触发） |

## 5. 校验结果

`data/validation.json` 共 **18 项断言，全部 passed**。脚本 `scripts/verify-data.mjs`，校验时间 `2026-11-30T02:05:10.542Z`。

### 5.1 高程统计与合理性

| 指标 | 值 |
|---|---|
| 尺寸 | 450 × 297（133 650 像元 = 534 600 B，字节数与 `w*h*4` 一致） |
| 最小 / 最大 | **26 m / 708.22 m**（落差 682 m） |
| 均值 / 标准差 | 199.64 m / 118.93 m |
| 有效 / noData | 133 650 / **0** |
| 实地覆盖 | 12.50 km (EW) × 9.16 km (NS) |

判定：**非全 0、非常量、无平坦填充块**；26 m 河床 → 708 m 山脊、标准差 119 m，符合蒲石河流域低山丘陵-河谷地貌。

### 5.2 关键点交叉核对（GLO-30 单点采样 vs t1 的 SRTM 参考，容差 ±25 m）

| 点位 | 经纬度 | GLO-30 | SRTM 参考 | 偏差 | 公开正常水位 | 影像像素 (x, y) | 结论 |
|---|---|---|---|---|---|---|---|
| `upper-reservoir` 上水库 | 124.69972, 40.4205 | **382 m** | 373 m | +9 m | 392 m | 653.6, 352.6 | passed |
| `lower-dam-north` 下水库坝 | 124.65255, 40.40454 | **59 m** | 54 m | +5 m | 66 m | 254.3, 530.0 | passed |
| `lower-dam-south` 下游坝 | 124.65093, 40.38866 | **33 m** | 43 m | −10 m | — | 240.6, 706.5 | passed |
| `site-ref-wiki` 中文维基站点 | 124.67278, 40.4225 | 67.51 m | 81 m | −13.5 m | — | 425.6, 330.4 | passed |
| `site-ref-enwiki` 英文维基站点 | 124.6835889, 40.4209639 | 190.13 m | 208 m | −17.9 m | — | 517.1, 347.4 | passed |

判读：

1. **上库 382 m**：介于 SRTM 裸地 373 m 与公开正常蓄水位 392 m 之间，偏差 +9 m。GLO-30 是 **DSM**（含坝体/林冠），单点偏高属预期，不构成矛盾。
2. **下库坝 59 m**：vs SRTM 54 m（+5 m）、vs 正常蓄水位 66 m（−7 m），同样在 ±10 m 内。
3. **水头自洽性**：本 DEM 口径 `382 − 59 = 323 m`；公开口径 `392 − 66 = 326 m`。**差 3 m（<1 %）**，说明 `dem.f32` 的高程基准与公开资料一致，t3 可放心据此换算 `zScale`（Aira 默认 1.4）与模型高差。
4. **下游坝 33 m** 为河谷最低点，符合自北向南递减趋势。
5. 两个站点参考点偏差 −13.5 m / −17.9 m，**方向一致**且均在容差内（SRTM v3 在本山区整体略高于 GLO-30 单点采样）。
6. 口径提醒：以上均为**单像元双线性采样值**，不是库盆面积加权平均；与“正常蓄水位”属不同口径（DSM 表面高程 vs 水文特征水位），应作合理性区间而非硬约束。

### 5.3 影像完整性与 DEM 对齐

- `satellite.bounds` 与 `dem.bounds` **逐位完全相同**（误差 < 1e-9）→ 共用 UV，无接缝、无偏移。
- 影像来自**单一场景** COG 窗口读取（`tileRange = null`），结构上不存在瓦片拼接缝。
- 像素统计（970 186 px，1058 × 917）：
  - 纯黑 `0.0000 %` · 近黑（max<8）`0.0000 %` · 常量 16×16 块 `0.0000 %` → **无缺块、无 nodata 填充**。
  - 亮白近中性（云/雾启发式 `lo>180 && hi-lo<45`）`0.0165 %`，远低于 1 % 阈值，与场景云量 0.004363 % 一致。
  - 通道均值 `[32.7, 49.4, 26.2]`、标准差 `[23.0, 17.7, 13.5]` → 绿通道最强的夏季植被主导，明暗层次充分，非过曝/欠曝。
- JPEG 尺寸、通道数、SHA-256 与元数据一致。
- **局限声明**：本环境的 `read_image` / `modlens` 视觉通道不可用，**未做人工目视判读**；完整性结论全部来自上述可复现的像素级统计与几何核对。该亮白启发式**不等价于 SCL 云掩膜**，t4 出图后建议再目视抽查一次；若有残云，`acquire-data.mjs` 支持换场景重跑。

### 5.4 边界与红线

- AOI 东界 124.735°E；本数据裁剪东界 **124.7475°E < 124.75°E**，**未越过鸭绿江主航道**（中朝界河），符合 t1/captain 约束。
- 未写入 `pushihe-terrain/` 以外任何路径；未使用需登录/付费数据源；非商用图层未进入任何交付目录。

## 6. 已知问题与给 t3 / t4 的建议

1. **DEM 与影像分辨率不匹配（约 2.5× / 2×）**：源 GLO-30 为 30 m，本窗输出像元 ≈20 × 25 m（已是重采样结果），影像为 10 m。
   若 t3 要出 Aira 级网格（**上限 1024，默认 384**），应对 `450 × 297` 做**平滑插值**（bicubic / Catmull-Rom）到目标网格，
   高频视觉细节交给卫星贴图，**不要注入新的高程信息**（伪细节在 3D 打印 STL 上会表现为噪声）。
2. **文档口径须按 t1 纠正**：Aira **没有等高线功能**（只有“海拔区间”文字标注）；网格上限是 **1024 不是 512**；默认导出格式是 **3MF 不是 GLB**；`meshResolution` 默认 384、`zScale` 默认 1.4、`modelSizeMm` 150。
   本项目的查看器**可以**保留等高线作为增强功能，但文案不得声称“Aira 有等高线”。
3. **3MF 需自研 OPC 包**：zip 首项必须是 `mimetype`（stored，不压缩），再写 `3D/3dmodel.model`。这是 t4 最容易踩的坑。
4. `data/source/` 保留 47 MiB 整幅 DEM，仅为复现窗口换算与校验；交付包不含它，可安全删除（重跑脚本会自动再下载）。
   `data/source/` 下另有两份 STAC 快照，其中 `S2A_51TXE_20261110_1_L2A.stac.json` 是**首轮备选场景**（2026-11-10，秋冬枯草期）的取证记录，**未用于交付**，仅作选型证据保留。
5. 影像为 2024-08-27（夏季植被）。若需贴近近期工程面貌，可换同轨道更晚生长季场景，仍走免费 earth-search 通道。
6. **DEM 与影像必须成对交付**：bounds 一致是贴图正确的前提；只给 `dem.f32` 不给 `satellite.json` 会导致 t4 贴错纹理。
7. 署名（§3.1 + §3.2 两段文本）需随 GLB/STL/3MF 元数据与查看器 UI 一并保留。

---

生成：t2 · terrain-engineer · 复核脚本 `scripts/verify-data.mjs` · 校验时间 `2026-11-30T02:05:10.542Z`
