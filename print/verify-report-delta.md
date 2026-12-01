# 最终四色 3MF 与交付包 独立复验（t5 delta / qa-reviewer）

- 任务：t5 独立复验含上库坝体的最终四色 3MF 与交付包（只读，不修改文件）
- 评审员：qa-reviewer ｜ attempt_id：113da850-3165-44e0-936f-9e793d8c9d0e
- 被检 3MF：geo-relief-pushihe/out/geo-relief-pushihe-4color.3mf
  - 大小 1,818,309 B，sha256 = 620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230
- 被检交付包：/workspace/VibeCoding/geo-relief-delivery.zip
  - 大小 68,798,362 B，sha256 = 574ed680387ce180c7e9bf474c91ee6357c9a36298ad25e83a4f9ef1c7240429（与 .sha256 文件一致）
- 性质：独立复算（自写 numpy 拓扑 + trimesh 5.2.2 交叉 + shapely 反投影 + zipfile/sha256），不采信实现方自检。

## VERDICT: **PASS**

全部检查项 PASS，无 blocker。**O1（上水库坝缺失）已确认闭环**：buildings 由 4→5 实体，第 5 个即上水库坝 way/956430432，平面按真实比例（1×，未放大）、高度仍为打印夸张。

## O1 闭环确认（重点）

- buildings 部件现为 **5 个实体**（三角形 32/20/12/12/12，共 88，顶点 52）；t3 时为 4 实体/76 三角。
- 5 实体与 buildings.geojson 的 5 个 OSM 要素**一一唯一匹配**（质心反投影到 mm，逐一对最近分量），无重复占用：

| 实体 | source_id | footprint scale | 匹配距离 | 平面 XY 对角 | Z 范围(mm) |
|---|---|---|---|---|---|
| 下游坝体 | way/672450878 | 3.0 | 0.000 mm | 13.952 mm | 8.455–13.815 |
| 下水库坝体 | way/672451672 | 3.0 | 1.057 mm | 27.308 mm | 7.071–16.174 |
| **上水库坝体** | **way/956430432** | **1.0** | **0.000 mm** | **18.667 mm** | **19.607–24.365** |
| OSM 建筑 | way/1019397031 | 3.0 | 0.000 mm | 5.016 mm | 13.115–15.339 |
| 开关站 | way/1019397032 | 3.0 | 0.154 mm | 10.663 mm | 11.755–15.134 |

- 上水库坝 way/956430432 的确是真实 OSM 要素（waterway=dam，见 print/data/osm-structures-core.json 与 research/_raw/way_956430432.json），位于 AOI 内（质心 124.70349,40.41931）。
- **平面真实比例**：该坝平面 XY 对角 18.667 mm（与 t4 报告的 18.664 mm 源投影一致），scale=1.0；若误用 ×3 应约 56 mm，故确认“未因 ×3 过长”。**PASS**
- **高度仍夸张**：build-report 记 print_height_mm=4.108（20 m 坝高 × 竖向 ×8 × mm_per_m）；网格 Z 跨度 4.758 mm 含坝址地形坡降。符合“高度仍为打印夸张”。**PASS**

## 逐项检查

| # | 检查项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 3MF 存在、哈希 | PASS | 1,818,309 B，sha256 620ff130…e230 |
| 2 | unit=millimeter | PASS | model unit=millimeter |
| 3 | basematerials 仅 4 色、无第 5 色 | PASS | 1 组 basematerials，4 base：land #8A9A5B / water #2F6FB3 / buildings #E8E8E8 / roads #4A4A4A |
| 4 | model_settings 4 part→extruder 1/2/3/4 | PASS | object id=6 下 part id2/3/4/5 → extruder 1/2/3/4，subtype=normal_part |
| 5 | 四 part watertight / winding / boundary=0 / nonmanifold=0 | PASS | numpy 与 trimesh 双引擎一致：land/water/buildings/roads 全部 boundary=0、nonmanifold=0、duplicate_directed=0、watertight=True、winding=True |
| 6 | 体积为正 | PASS | land 308,216.86 / water 873.51 / buildings 706.25 / roads 252.91 mm³，全 >0 |
| 7 | 尺寸与 256 板居中 | PASS | bbox 150.000×139.893×31.282 mm；平移(53,58.0537)后中心 (128.000,128.000) |
| 8 | buildings 为 5 实体 | PASS | 5 连通分量（32/20/12/12/12 三角） |
| 9 | 5 实体与 5 OSM way 唯一匹配、含 956430432 | PASS | 见上表，全部唯一命中，含 way/956430432 |
| 10 | 上库坝平面真实比例 ~18mm | PASS | XY 对角 18.667 mm，scale=1.0（未 ×3） |
| 11 | 上库坝高度仍夸张 | PASS | print_height_mm 4.108（20 m×8 放大） |
| 12 | 水体含上库 way/956430431 与下库 NDWI 两壳 | PASS | water 2 分量：上库 2504 三角（dist 0.087 mm）、下库及河道 9124 三角（dist 0.347 mm） |
| 13 | 原四格式 sha256 未变 | PASS | sha256sum -c print/data/original-out.sha256：out/geo-relief-pushihe.{3mf,glb,stl,obj} 全 OK |
| 14 | 交付 zip 存在、可解压 | PASS | 169 条目；zipfile.testzip()=None（全部 CRC 通过）；sha256 574ed680… |
| 15 | zip 含新版 3MF/STL/预览/README/可行性报告/单文件 HTML | PASS | 见下“交付包内容” |
| 16 | zip 不含 node_modules / data/source / research/_raw / .git | PASS | 四类模式命中数均 0；顶层仅 geo-relief-pushihe/ |
| 17 | zip 内 3MF 与磁盘 3MF 一致 | PASS | 包内 out/geo-relief-pushihe-4color.3mf sha256=620ff130…（同磁盘） |
| 18 | 每色 STL 与 3MF 三角数一致 | PASS | 01-terrain (7620484B→152408) / 02-water (581484→11628) / 03-buildings (4484→88) / 04-roads (760284→15204)，均等于 3MF 各 part 三角数 |

## 交付包内容（zip 内，顶层 geo-relief-pushihe/）

- 新版 3MF：out/geo-relief-pushihe-4color.3mf（1,818,309 B）
- 每色 STL：out/stl-4color/01-terrain.stl、02-water.stl、03-buildings.stl、04-roads.stl
- 预览：out/geo-relief-pushihe-4color-preview.png（662,078 B）+ render/、verify/、viewer 多张渲染
- README：README.md、print/README.md、data/README.md
- 可行性报告：docs/feasibility-report.md（8,356 B）
- 单文件 HTML：geo-relief-pushihe-3d.html（1,638,244 B，自含底图）+ viewer/standalone.html、viewer/index.html
- 另有 print/research.md、print/verify-report.md（t3）、print/verification-addendum-o1.md、verify/report.md 等

## 观察与非阻断风险

- **O2（道路微变，non-blocking）**：roads 由 t3 的 7610 顶点/15200 三角变为 **7612 顶点/15204 三角**（+2v/+4t）；land、water 与 t3 完全一致（152408/76206、11628/5814，体积不变）。疑为道路线重采样所致，拓扑仍闭合 watertight，不影响交付；但 t3 报告中 roads 的精确计数已不再适用，总三角形 179,328（旧 179,312）。
- **R1（非测绘）**：建筑轮廓 ×3、竖向 ×8，坝高按 20 m、建筑 6 m、开关站 5 m 的打印假设取值；上库坝 footprint 1× 但高度仍 ×8。属可视化放大，不得作测绘成果。
- **R2（薄壁）**：water 约 0.6 mm 贴地薄壳，接近打印薄壁下限，切片建议开“检测薄壁/加厚”。
- **R3（自交未穷举）**：约 179k 三角未做全量两两自交测试；闭合定向 2-流形 + 全正体积 + 无退化/重复面，明显自交风险低。
- **R4（取证方式）**：本机无 Bambu Studio/OrcaSlicer 可执行文件，导入/耗材分配以 model_settings.config + 对象图解析为证（任务允许“解析结果”）。

## 复核命令摘要

- 结构/材质/model_settings：python3 zipfile + xml.etree 解析 out/geo-relief-pushihe-4color.3mf
- 拓扑/体积/分量：自写 numpy 有向边+并查集；trimesh 5.2.2 交叉（PYTHONPATH=print/.deps:print/research/_env/site）
- buildings/water 匹配：shapely 质心 + Web Mercator 反投影
- 交付包：zipfile.testzip() 全 CRC；逐成员 sha256；禁项正则扫描
- 基线：sha256sum -c print/data/original-out.sha256
