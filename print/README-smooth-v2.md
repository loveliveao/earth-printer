# 平滑四色 v2（2026-12-01）— 坝位 / 像素感 / 水面找平 / 高海拔灰色

本版针对用户 4 项反馈重做，旧文件全部保留、未覆盖：

1. **下水库上游坝位置**：恢复 OSM way/672451672 真实 332.2 m 坝长（公开值 336 m），取消原先的 ×3 平面放大；坝顶按公开值 **70.1 m** 覆盖，不再按“地面最高 + 12 m”抬到 175 m。
2. **像素感/马赛克**：不再用“六个分件 + 垂直墙体”拼地形，改为 **一张连续地形网格 + 每三角形颜色**；DEM 400×373（0.376 mm/格），色带用平滑 DEM 取等值线，水面轮廓用 NDWI 平滑轮廓，色带交界不再出现竖直台阶。
3. **水面找平 + 上库环库道路误判**：上水库水面改为 **OSM 多边形 ∩ Sentinel-2 NDWI>0.1 最大连通水体**，并单独拉平到 382.0 m；下水库拉平到 59.0 m。蓝三角所有顶点都在同一水平面，实测 z 只有 8.0424 mm（下库）和 19.6527 mm（上库）两个值。
4. **高海拔灰色第四色**：DEM ≥ **450 m** 的山体改为浅灰 **#C9CDD1**；100–450 m 中灰，<100 m 黑；蓝色只给水面。阈值 450 m 之下约 65.5% 面积仍是中灰，450 m 以上约 10.8%，不会把山体整体刷灰。

## 1. 文件与 SHA-256

| 文件 | 说明 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| [../out/geo-relief-pushihe-4color-smooth-v2.3mf](../out/geo-relief-pushihe-4color-smooth-v2.3mf) | **Bambu 优先**：单顶层对象、每三角四色，Aira 同款颜色通道 | 4,071,755 B | 10288147fa74daba4129188ed7411e2932a5fe5062a548e65cb14df8aec9a02b |
| [../out/geo-relief-pushihe-4color-smooth-v2-parts.3mf](../out/geo-relief-pushihe-4color-smooth-v2-parts.3mf) | 备选：Terrain / Buildings / Roads 3 个顶层对象，颜色相同 | 4,070,534 B | fcf082b0492ae4aee1e17130c750f6ac472af95b67cc165f7209165c0b658877 |
| [../out/geo-relief-pushihe-4color-smooth-v2-preview.png](../out/geo-relief-pushihe-4color-smooth-v2-preview.png) | 斜视 3D + 俯视预览 | 954,101 B | — |
| [build-report-smooth-v2.json](build-report-smooth-v2.json) | 构建参数、分色统计、水面、坝体明细 | — | — |
| [verify-report-smooth-v2.json](verify-report-smooth-v2.json) | 独立校验，62 项全部 PASS | — | — |
| [scripts/build-smooth-v2.py](scripts/build-smooth-v2.py) | 本版构建脚本 | 30.6 KB | — |
| [scripts/verify-smooth-v2.py](scripts/verify-smooth-v2.py) | 本版独立校验脚本 | 8.7 KB | — |

> 旧 -fine、Aira 单对象、satprint 原结构等文件均未改动，构建脚本每次核对 print/data/original-out.sha256 基线。

## 2. 颜色槽位（Bambu AMS 1–4）

| 槽位 | 颜色 | 内容 |
| ---: | --- | --- |
| 1 | 黑 #1A1A1A | 海拔 <100 m 的低地 + 道路 |
| 2 | 中灰 #8A9096 | 海拔 100–450 m 山体（占比最大） |
| 3 | 浅灰 #C9CDD1 | 海拔 ≥450 m 山体 + 建筑/坝体/开关站 |
| 4 | 蓝 #2F76B5 | 水平水面：上库 382.0 m、下库 59.0 m |

3MF 内同时写 basematerials（8 位 RGBA）与 m:colorgroup（四色），每个三角形写 p1/p2/p3，object pid=2；无父 assembly、无 Metadata/model_settings.config，结构与 2026-12-01 实机确认可显色的 Aira 单对象文件一致。

## 3. 导入 Bambu Studio

1. **File → Open** 选 geo-relief-pushihe-4color-smooth-v2.3mf。
2. 若弹出 **Standard 3mf Import color**：请点 **Append**，不要点 **Color match**（Color match 会把颜色匹配到当前已有耗材，只有一种默认耗材时四色会被压成同色）。
3. 打开后是一个对象、四个颜色组；把槽位 1–4 分别装黑、中灰、浅灰、蓝即可。若想逐个对象检查，用 -parts.3mf（Terrain / Buildings / Roads 三个对象）。
4. 本机无 Bambu Studio 二进制，未做本机实机切片；该文件由独立脚本做静态结构校验（62 项 PASS），请导入后截图回传确认。

## 4. 关键几何数据

- 尺寸：**150.0 × 139.89265 × 31.331 mm**，7 mm 底座，256×256 mm 板居中 (53.0000, 58.0537)。
- 单文件：**335,186 三角形**，闭合 2-流形，**309,363.756 mm³**；parts 文件：Terrain 301,482 三角、Buildings 88、Roads 33,616，三件体积相加与单文件完全一致。
- 分色占比（顶面三角）：黑 17.5304% / 中灰 65.5368% / 浅灰 10.7581% / 蓝 6.1747%，合计 100%。
- 水面：上库 OSM 多边形内 2,167 格 → NDWI>0.1 湿 1,592 格（**剔除 575 格 / 26.5% 的环库道路与干岸**），0.446 km²、382.0 m；下库及上游河道 8,117 顶点、2.276 km²、59.0 m；蓝三角 18,330 个，每个三角形三个顶点的 z 差 <0.001 mm。

### 坝体

| 坝 | OSM | 实际坝长 | 平面缩放 | 坝顶 |
| --- | --- | ---: | ---: | ---: |
| 下水库主坝 | way/672451672 | **332.2 m**（公开 336 m） | **1.0**（真实） | **70.1 m**（公开值覆盖；地面 59.22–90.44 m，距水 0 m） |
| 上水库坝 | way/956430432 | 710.8 m（公开 691 m） | 1.0 | 394.0 m（水面 382 + 12 m） |
| 下游坝/溢流堰 | way/672450878 | 167.7 m | 1.0 | 52.1 m（周边 1.59 km 无水，局部地面 +12 m） |

## 5. 复现与校验

~~~bash
cd /workspace/VibeCoding/geo-relief
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/build-smooth-v2.py
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/verify-smooth-v2.py
# 期望：{"verdict": "PASS", "total": 62, "failed": 0}
~~~

构造要点：to_utm 自写 WGS84→UTM51N；NDWI 10 m 双线性采样 + close(1)/gaussian(0.8) 得到上下库水体；flatten_water 把每个水体的顶点高程设为固定水位；heightmap_to_mesh 生成连续封闭地形实体；top_triangle_colors 只有**三个顶点全为水**的三角形才染蓝，保证蓝面完全水平。

## 6. 已知限制

- DEM 为 Copernicus GLO-30（≈30 m），影像/NDWI 为 Sentinel-2 10 m；坝位、岸线为公开数据近似，不是实测竣工图，**不可用于工程设计、施工或安全鉴定**。
- 坝顶高程 70.1/395.5 m 与坝长 336/691 m 为公开资料值；模型只按可视化比例还原，不对坝体结构、泄洪闸细部建模。
- 本机没有 Bambu Studio，未做真实切片；薄壁（水面附近、坝顶）打印前请在 Bambu Studio 预览切片一次。
