# 净版四色 v4（2026-12-01）— 修掉下库周边大片黑色

本版针对“下游水面那块咋还有很多黑色”的反馈，在 v3 净版基础上只调颜色判定与低地抑制，几何尺寸、三座坝、无道路、水岸护岸全部沿用 v3；旧 v1 / -fine / smooth-v2 / v3 文件全部保留、未覆盖。

1. **黑色只留在真正的深河道**：黑色阈值从 100 m 降到 **60 m**（下库正常水位 59.0 m），并且只在远离水库处生效。原来大片 <100 m 的宽谷底被误染成黑色，是“下游一大块黑”的主因。
2. **下库周边强制深灰**：以下库水体为中心、约 **2 km** 缓冲区内（`LOWER_BASIN_BUFFER_DEG=0.019`）所有 <100 m 的低地强制归入深灰，不再出现黑色谷底。
3. **水面按面质心判蓝**：只要三角形质心落在水体内就染蓝，不再要求三个顶点全部在水里；库内与岸边的黑/深灰碎面、边界黑洞随之消失。
4. **水岸仍保留 1 格水平护岸**：蓝面只接深灰护岸，蓝-黑共享边 = 0。

## 1. 文件与 SHA-256

| 文件 | 说明 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| [../out/geo-relief-pushihe-4color-v4.3mf](../out/geo-relief-pushihe-4color-v4.3mf) | **Bambu 优先**：单顶层对象、每三角四色，Aira 同款颜色通道 | 3,568,617 B | cfb36eb4e023e408888d3732f09d1d953eba8e817f3cc9e8de4ec3f68ad5cac2 |
| [../out/geo-relief-pushihe-4color-v4-parts.3mf](../out/geo-relief-pushihe-4color-v4-parts.3mf) | 备选：Terrain / Dams 两个顶层对象 | 3,568,657 B | 5ced8b3f0d2ba6c7afa82d30f2e6841f002597cf1a577a38d08bef0c41dc8981 |
| [../out/geo-relief-pushihe-4color-v4-preview.png](../out/geo-relief-pushihe-4color-v4-preview.png) | 斜视 3D + 俯视预览 | 869,030 B | 5216926b73791cc3eb15d355a6454820fbbb40d4904b36900c6a5ea8bc572367 |
| [../out/geo-relief-pushihe-v3-vs-v4.png](../out/geo-relief-pushihe-v3-vs-v4.png) | v3 / v4 左右对照（下库黑区） | 958,847 B | 194c48985ea0a8019a9386df9ce513e5d023b36408a6d80ea0a01690843a0273 |
| [build-report-v4.json](build-report-v4.json) | 构建参数、分色统计、水面、坝体明细 | — | — |
| [verify-report-v4.json](verify-report-v4.json) | 独立校验，**71 项全部 PASS** | — | — |
| [scripts/build-v4.py](scripts/build-v4.py) | 本版构建脚本 | 32.8 KB | fb001eabd44c8d71ff8ef95f36ab3963a57a1be572545197fd71ee94364a3095 |
| [scripts/verify-v4.py](scripts/verify-v4.py) | 本版独立校验脚本 | 12.6 KB | fa6cf18ab6fd5aaa25b2cc89188bc9030b9a3ce80ace0553b9ee5b25c1ddee59 |

> 构建脚本每次核对 `print/data/original-out.sha256` 基线，`protected_unchanged=true`；v3 及更早文件未改动。

## 2. 颜色槽位（Bambu AMS 1–4）

| 槽位 | 颜色 | 内容 |
| ---: | --- | --- |
| 1 | 黑 #1A1A1A | 海拔 <60 m 的深河道（远离水库） |
| 2 | 深灰 #4E545A | 海拔 60–450 m 山体 + 水岸护岸 + 下库周边低地 |
| 3 | 浅灰 #C9CDD1 | 海拔 ≥450 m 山体 + 三座坝体 |
| 4 | 蓝 #2F76B5 | 水平水面：上库 382.0 m、下库 59.0 m |

3MF 仍是 Aira 同款结构：仅 `[Content_Types].xml`、`_rels/.rels`、`3D/3dmodel.model` 三个 ZIP 条目；basematerials + m:colorgroup 四色一致；object pid=2；每个三角形写 p1/p2/p3；无父 assembly、无 `Metadata/model_settings.config`。**模型内没有 Roads 对象，也没有道路三角形。**

## 3. 导入 Bambu Studio

1. **File → Open** 选 `geo-relief-pushihe-4color-v4.3mf`。
2. 若弹出 **Standard 3mf Import color**：点 **Append**，不要点 **Color match**（Color match 会把颜色匹配到当前已有耗材，单耗材时四色会被压成同色）。
3. 打开后是一个对象、四个颜色组；槽位 1–4 分别装黑、深灰、浅灰、蓝。想逐对象检查时用 `-parts.3mf`（Terrain / Dams）。
4. 本机无 Bambu Studio 二进制，未做实机切片；静态结构校验 71 项 PASS，导入后请截图回传确认。

## 4. 关键几何与分色

- 尺寸：**150.0 × 139.89265 × 31.331 mm**，7 mm 底座，256×256 mm 板居中，0.376 mm/格。
- 单文件 **301,526 三角形 / 150,771 顶点**；parts：Terrain 301,482 + Dams 44；两者三角数与体积相加一致；闭合 2-流形，`bad_edges=0`。
- 分色占比（仅顶面 296,856 个地形三角）：黑 **1.8548%**（5,506）/ 深灰 **80.8473%**（240,000）/ 浅灰 **10.7581%**（31,936）/ 蓝 **6.5399%**（19,414），合计 100%。
- 水面：上库 382.0 m、0.446 km²（OSM∩NDWI>0.1，剔除环库道路）；下库及上游河道 59.0 m、2.276 km²；蓝三角 19,414 个，三点 z 差 <0.001 mm，只有 8.0424 / 19.6527 mm 两个水位。
- 水岸：1 格水平护岸；蓝面与黑面共享边 **0 条**。
- v4 专项验证：下库水体多边形内顶面黑三角 **0**；约 1.99 km 缓冲区内顶面黑 **0**；远处深河道仍保留黑色。

### 坝体（仅保留 3 座）

| 坝 | OSM | 实际坝长 | 平面缩放 | 坝顶 |
| --- | --- | ---: | ---: | ---: |
| 下水库主坝 | way/672451672 | **332.2 m**（公开 336 m） | **1.0**（真实） | **70.1 m**（公开值覆盖；地面 59.22–90.44 m，距水 0 m） |
| 上水库坝 | way/956430432 | 710.8 m（公开 691 m） | 1.0 | 394.0 m（水面 382 + 12 m） |
| 下游坝/溢流堰 | way/672450878 | 167.7 m | 1.0 | 52.1 m（周边 1.59 km 无水，局部地面 +12 m） |

## 5. 复现与校验

~~~bash
cd /workspace/VibeCoding/geo-relief
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/build-v4.py
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/verify-v4.py
# 期望：{"verdict": "PASS", "total": 71, "failed": 0}
~~~

实现要点：在 v3 基础上把 `LOW_MAX_M` 降到 60；`main` 里用 `shapely.contains_xy(water_named[1][1].buffer(0.019), gx, gy) & (smooth_dem < 100)` 得到 `near_lower` 低地抑制掩膜；`top_triangle_colors` 按面质心 `sample_grid(wet_grid, rr+rf, cc+cf) > 0.5` 判蓝，再按 `low_suppress` 把下库周边低地压成深灰。

## 6. 已知限制

- DEM 为 Copernicus GLO-30（≈30 m），NDWI/影像为 Sentinel-2 10 m；坝位、岸线为公开数据近似，不是实测竣工图，**不可用于工程设计、施工或安全鉴定**。
- 坝顶高程 70.1/394.0/52.1 m 与坝长 336/691 m 为公开资料值；模型只按可视化比例还原，不对坝体结构、泄洪闸细部建模。
- 60 m 黑色阈值是为了让下库周边不再出现大片黑色；若想让更低处更多留黑，可改 `LOW_MAX_M`，但下游谷底会重新变黑。
- 本机没有 Bambu Studio，未做真实切片；薄壁（水面附近、坝顶）打印前请在 Bambu Studio 预览切片一次。

## 7. 交付包

在项目根目录执行：

~~~bash
python3 print/scripts/package-v4.py
~~~

会生成 `/workspace/VibeCoding/geo-relief-v4-delivery.zip`，内容为两个 v4 3MF、预览图、本说明、构建/校验报告、构建/校验/打包脚本，以及主 README 与项目交接文档；包内附 `SHA256SUMS.txt`，可用 `unzip -t` 与 `sha256sum -c` 复核。
