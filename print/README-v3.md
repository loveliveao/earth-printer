# 净版四色 v3（2026-12-01）— 三档灰阶 / 全去道路 / 水岸不再发黑

本版按用户最新反馈重做，旧 v1 / -fine / smooth-v2 文件全部保留、未覆盖。

1. **山体三档灰**：<100 m 纯黑 `#1A1A1A`；100–450 m 深灰 `#4E545A`；≥450 m 浅灰 `#C9CDD1`。原来偏亮的 #8A9096 已替换为真正的深灰。
2. **全模型去掉道路与附属结构**：不再生成任何道路网格；隧道出口（下水口）way/1019397031、开关站 way/1019397032 一并移除，只保留三座坝。
3. **水面边缘不再发黑**：每个水体向外扩 **1 格** 做水平护岸，并把贴水的一圈三角形统一染成深灰；蓝色水面现在只与深灰相接，**蓝-黑共享边 = 0**，不再出现黑色水边。3,005 个顶面三角形由黑转深灰。

## 1. 文件与 SHA-256

| 文件 | 说明 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| [../out/geo-relief-pushihe-4color-v3.3mf](../out/geo-relief-pushihe-4color-v3.3mf) | **Bambu 优先**：单顶层对象、每三角四色，Aira 同款颜色通道 | 3,605,662 B | e759bdef52ddaa7a45ecaa3cdfed4b74fcd6a6bfc5b9a65cec2c1b4f4833e33e |
| [../out/geo-relief-pushihe-4color-v3-parts.3mf](../out/geo-relief-pushihe-4color-v3-parts.3mf) | 备选：Terrain / Dams 两个顶层对象 | 3,605,720 B | e60f3de3f8f759a09d8b58da8856fdf7a4f406bb8b23107645f670ea24b702d9 |
| [../out/geo-relief-pushihe-4color-v3-preview.png](../out/geo-relief-pushihe-4color-v3-preview.png) | 斜视 3D + 俯视预览 | 822,586 B | — |
| [build-report-v3.json](build-report-v3.json) | 构建参数、分色统计、水面、坝体明细 | — | — |
| [verify-report-v3.json](verify-report-v3.json) | 独立校验，66 项全部 PASS | — | — |
| [scripts/build-v3.py](scripts/build-v3.py) | 本版构建脚本 | 31.3 KB | — |
| [scripts/verify-v3.py](scripts/verify-v3.py) | 本版独立校验脚本 | 9.2 KB | — |

> 构建脚本每次核对 `print/data/original-out.sha256` 基线，`protected_unchanged=true`；v2 及更早文件未改动。

## 2. 颜色槽位（Bambu AMS 1–4）

| 槽位 | 颜色 | 内容 |
| ---: | --- | --- |
| 1 | 黑 #1A1A1A | 海拔 <100 m 的低地 |
| 2 | 深灰 #4E545A | 海拔 100–450 m 山体（占比最大）+ 水岸护岸 |
| 3 | 浅灰 #C9CDD1 | 海拔 ≥450 m 山体 + 三座坝体 |
| 4 | 蓝 #2F76B5 | 水平水面：上库 382.0 m、下库 59.0 m |

3MF 仍是 Aira 同款结构：仅 `[Content_Types].xml`、`_rels/.rels`、`3D/3dmodel.model` 三个 ZIP 条目；basematerials + m:colorgroup 四色一致；object pid=2；每个三角形写 p1/p2/p3；无父 assembly、无 `Metadata/model_settings.config`。**模型内没有 Roads 对象，也没有道路三角形。**

## 3. 导入 Bambu Studio

1. **File → Open** 选 `geo-relief-pushihe-4color-v3.3mf`。
2. 若弹出 **Standard 3mf Import color**：点 **Append**，不要点 **Color match**（Color match 会把颜色匹配到当前已有耗材，单耗材时四色会被压成同色）。
3. 打开后是一个对象、四个颜色组；槽位 1–4 分别装黑、深灰、浅灰、蓝。想逐对象检查时用 `-parts.3mf`（Terrain / Dams）。
4. 本机无 Bambu Studio 二进制，未做实机切片；静态结构校验 66 项 PASS，导入后请截图回传确认。

## 4. 关键几何与分色

- 尺寸：**150.0 × 139.89265 × 31.331 mm**，7 mm 底座，256×256 mm 板居中 (53.0000, 58.0537)，0.376 mm/格。
- 单文件 **301,526 三角形**；parts：Terrain 301,482 + Dams 44；两者三角数与体积相加一致；闭合 2-流形，`bad_edges=0`。
- 分色占比（顶面三角）：黑 **16.5181%** / 深灰 **66.5491%** / 浅灰 **10.7581%** / 蓝 **6.1747%**，合计 100%。
- 水面：上库 OSM 多边形内 2,167 格 → NDWI>0.1 湿 1,592 格（剔除 575 格 / 26.5% 的环库道路与干岸），0.446 km²、382.0 m；下库及上游河道 8,117 顶点、2.276 km²、59.0 m；蓝三角 18,330 个，三点 z 差 <0.001 mm，只有 8.0424 / 19.6527 mm 两个水位。
- 水岸：1 格水平护岸；蓝面与黑面共享边 **0 条**，蓝面只与深灰护岸相接（1,076 条共享边），从结构上保证不再有黑边。

### 坝体（仅保留 3 座）

| 坝 | OSM | 实际坝长 | 平面缩放 | 坝顶 |
| --- | --- | ---: | ---: | ---: |
| 下水库主坝 | way/672451672 | **332.2 m**（公开 336 m） | **1.0**（真实） | **70.1 m**（公开值覆盖；地面 59.22–90.44 m，距水 0 m） |
| 上水库坝 | way/956430432 | 710.8 m（公开 691 m） | 1.0 | 394.0 m（水面 382 + 12 m） |
| 下游坝/溢流堰 | way/672450878 | 167.7 m | 1.0 | 52.1 m（周边 1.59 km 无水，局部地面 +12 m） |

## 5. 复现与校验

~~~bash
cd /workspace/VibeCoding/geo-relief
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/build-v3.py
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/verify-v3.py
# 期望：{"verdict": "PASS", "total": 66, "failed": 0}
~~~

实现要点：水体掩膜仍是 OSM ∩ NDWI>0.1；`flatten_water` 对每个水体用 `dilate(...,1)` 把水岸 1 格一起压到水位；`top_triangle_colors` 中三顶点全在水体的三角形染蓝，任何顶点碰到水体/护岸的三角形染深灰，其余按 DEM 分三档灰；道路生成整段删除，建筑只保留 `DAM_IDS` 三座坝。

## 6. 已知限制

- DEM 为 Copernicus GLO-30（≈30 m），NDWI/影像为 Sentinel-2 10 m；坝位、岸线为公开数据近似，不是实测竣工图，**不可用于工程设计、施工或安全鉴定**。
- 坝顶高程 70.1/395.5 m 与坝长 336/691 m 为公开资料值；模型只按可视化比例还原，不对坝体结构、泄洪闸细部建模。
- 1 格护岸是为了消除黑边做的可视化处理，会让水体外缘略向外扩约 0.38 mm；如需严格岸线可把 `WATER_EDGE_BUFFER` 改回 0，但黑边会重新出现。
- 本机没有 Bambu Studio，未做真实切片；薄壁（水面附近、坝顶）打印前请在 Bambu Studio 预览切片一次。

## 7. 交付包

在项目根目录执行：

~~~bash
python3 print/scripts/package-v3.py
~~~

会生成 `/workspace/VibeCoding/geo-relief-v3-delivery.zip`，内容为两个 v3 3MF、预览图、本说明、构建/校验报告、构建/校验/打包脚本，以及主 README 与项目交接文档；包内附 `SHA256SUMS.txt`，可用 `unzip -t` 与 `sha256sum -c` 复核。
