# 四色地形 3MF 独立校验报告（t3 / qa-reviewer）

- 任务：t3 [p3] 独立校验四色 3MF 结构与可打印性（只读，不改实现）
- 评审员：qa-reviewer ｜ attempt_id：476a4c18-6662-462b-9ba7-bf963e6ec5dc
- 被检产物：geo-relief-pushihe/out/geo-relief-pushihe-4color.3mf
- 文件大小：1,818,095 B ｜ sha256：d9295b26353619aa1b4870b0f0a094ce865f05ded799cbcc40973270ba59c544
- 性质：本报告为独立复算结果，不采信实现方自检 print/verify-report.json 的结论（其 28 项 PASS 仅作对照）。

## 结论

VERDICT: **PASS** —— 结构、对象/材质分配、流形与可打印性全部通过；水体/山体/建筑物（及道路）为同一打印对象下 4 个可单独选中并各自固定 AMS 耗材槽的独立 part。无阻断缺陷。发现 1 项完整性观察（O1，非阻断）与若干残余风险，见文末。

## 方法（可复现）

只读解析，未改动任何实现文件。使用：
1. 纯 Python zipfile + xml.etree 解析 3MF 包与 3D/3dmodel.model / Metadata/model_settings.config；
2. 自写 numpy 拓扑算法（按有向边计数、边界边、拓扑多重边、欧拉数、signed volume）独立复算；
3. trimesh 5.2.2 交叉验证（is_watertight / is_winding_consistent / is_volume / volume / euler_number）；
4. shapely 点位反投影（Web Mercator）做水体顶点落入水多边形的覆盖核对；
5. sha256sum 比对原四格式基线与 3MF 哈希。
（本环境无 Bambu Studio / OrcaSlicer / flatpak 可执行文件，也无显卡读图能力；导入与耗材分配证据按任务允许的“解析结果”给出，见第 3 节。）

## 1. 包结构与单位

| 检查项 | 结果 | 证据 |
|---|---|---|
| 3MF OPC 包完整 | PASS | zip 条目：[Content_Types].xml, _rels/.rels, 3D/3dmodel.model (12,024,551 B), Metadata/model_settings.config (742 B) |
| 单位 | PASS | model unit=millimeter；几何坐标按 mm 解释 |
| 元数据/许可归属 | PASS | Title=geo-relief-pushihe-4color；Application=satprint；Copyright 含 Copernicus GLO-30 / OSM way/956430431 / Sentinel-2 L2A 2024-08-27 NDWI>0.1 归属 |

## 2. 对象 / 部件 / 材质结构

- basematerials 仅 1 组（id=1），含 **4 个** base，顺序即 pindex：0 land #8A9A5B，1 water #2F6FB3，2 buildings #E8E8E8，3 roads #4A4A4A。无第 5 色。
- objects：id2/3/4/5 为 4 个 mesh 对象（各 pid=1，pindex 0/1/2/3），id6=装配体（components=[2,3,4,5]，无 mesh）。
- build：单一 item objectid=6，transform = 1 0 0 0 1 0 0 0 1 53.0000 58.0537 0（仅平移板居中）。

各部件三角形/顶点：

| part | object id | pindex/extruder | 顶点 | 三角形 |
|---|---|---|---|---|
| land 山体/地形 | 2 | 0 / 1 | 76,206 | 152,408 |
| water 水体 | 3 | 1 / 2 | 5,814 | 11,628 |
| buildings 建筑物/构筑物 | 4 | 2 / 3 | 44 | 76 |
| roads 道路 | 5 | 3 / 4 | 7,610 | 15,200 |
| （装配体） | 6 | — | — | — |

合计 **179,312** 三角形。

## 3. Bambu Studio / OrcaSlicer 导入与耗材分配证据（解析）

Metadata/model_settings.config 关键内容：

```
<object id="6" name="geo-relief-pushihe-4color" extruder="1">
  <part id="2" subtype="normal_part"> name=land      extruder=1 </part>
  <part id="3" subtype="normal_part"> name=water     extruder=2 </part>
  <part id="4" subtype="normal_part"> name=buildings extruder=3 </part>
  <part id="5" subtype="normal_part"> name=roads     extruder=4 </part>
</object>
```

- object id=6 与 3dmodel.model 的装配体 id=6、build item objectid=6 三者一致；
- 4 个 part 的 id（2/3/4/5）与 4 个 mesh 对象 id 一一对应，subtype=normal_part，各自 metadata extruder=1/2/3/4。
- 结论：Bambu/Orca 导入为**单个对象、4 个可单独选中的 part**，每个 part 预先绑定 AMS 槽位 1/2/3/4，颜色来自 basematerials 的 4 个 base。满足“水体/山体/建筑物可单独选中并分别指定耗材”。**PASS**

## 4. 单位尺寸与打印板适配

- 整模型 bbox：min [0,0,0]，max [150.000, 139.893, 31.282] mm。
- 施加 transform 后 x 53.000..203.000，y 58.054..197.946；几何中心 **(128.000, 128.000)**，恰好居中 256×256 打印板。
- 长边 150.0 mm < 256 mm，高 31.282 mm，完整位于板内且居中。**PASS**

## 5. 水密 / 2-流形（numpy 独立复算 + trimesh 交叉，两者一致）

| part | watertight | winding_consistent | boundary_edges | nonmanifold_edges | duplicate_directed | euler | signed_volume |
|---|---|---|---|---|---|---|---|
| land | True | True | 0 | 0 | 0 | 2（1 分量，genus0） | >0 |
| water | True | True | 0 | 0 | 0 | 2 分量：下库 genus2、上库 genus0 | >0 |
| buildings | True | True | 0 | 0 | 0 | 4 分量，其中 comp3 genus1 | >0 |
| roads | True | True | 0 | 0 | 0 | 5 分量，均 genus0 | >0 |

结论：每个 part 闭合、定向一致、2-流形。**PASS**
（water 下库壳 genus2、buildings comp3 genus1 均为闭合壳上的贯通孔/内院，属合法流形，非破面。）

## 6. 无 NaN / 退化 / 重复

对 4 个 mesh：NaN 坐标=0，零面积三角=0，重复顶点索引=0，重复面=0，重复顶点坐标=0。**PASS**

## 7. 三角形数与体积合理性

trimesh 与 numpy 完全一致：land 308,216.86 mm³；water 873.51；buildings 652.49；roads 253.11；合计 **309,996.0 mm³**，全部 signed_volume>0（外向）。三角形数见第 2 节。量级自洽（水体为 6.94% 面积×0.6 mm 薄壳≈873 mm³，与 land 主体体积比例合理）。**PASS**

## 8. STL 逐色交叉一致

out/stl-4color/01-terrain 152,408 tri；02-water 11,628；03-buildings 76；04-roads 15,200 —— 与 3MF 各 part 三角数一致，尺寸一致。**PASS**

## 9. 水体覆盖上/下水库

- water 2 个壳的质心经 Web Mercator 反投影到经纬度，再对 water-polygons.geojson 两多边形匹配：
  - 上水库（OSM way/956430431，natural=water/reservoir）：反投影 mm≈(122.18,110.10)，最近 water comp1（质心 mm 123.826,108.21），距离 2.50 mm；
  - 下水库及上游河道（Sentinel-2 L2A NDWI>0.1）：反投影 mm≈(34.65,104.12)，最近 water comp0（质心 36.939,105.933），距离 2.92 mm。
- 5,814 个水顶点 **87.96%** 落在两水多边形内：上水库 1,084 点（18.6%）、下水库 4,030 点（69.3%）；余量为贴边界侧壁/薄壳偏移点。
- 结论：上、下水库均有独立实体覆盖，未遗漏任一座。**PASS**

## 10. 建筑物数量与 OSM 一致性

buildings 共 4 个实体，各质心反投影后与 4 个 OSM 面质心**唯一匹配**：

| 实体 | 匹配 OSM | 质心距离 |
|---|---|---|
| 下游坝体 | way/672450878 waterway=dam | 0.44 mm |
| 下水库坝体 | way/672451672 waterway=dam | 0.26 mm |
| OSM 建筑 | way/1019397031 building=yes | 0.13 mm |
| 开关站 | way/1019397032 power=substation | 0.26 mm |

溯源：以上 4 个 way 均实际存在于 print/data/osm-structures-core.json（真实 OSM 要素，非构造）；上水库水面 way/956430431 见于 osm-selected-full.json。**PASS**（另见观察 O1）。

## 11. 原四格式产物未被改动

sha256sum -c print/data/original-out.sha256：out/geo-relief-pushihe.{3mf,glb,stl,obj} 全部 **OK**。3MF 本体哈希与 build-report/自检报告记录一致。**PASS**

## 观察与残余风险（均非阻断，供队长决策）

- **O1（完整性，low）**：OSM 核心 AOI 内实际有 3 条 waterway=dam（672450878 下游坝、672451672 下库坝、**956430432 上水库坝**，质心 124.70349,40.41931，lon 124.7024–124.7046 落在 AOI 东界 124.712 内）。buildings.geojson 有意只纳入 2 条坝，第 3 条（上水库坝）未建模。若要求“结构与 OSM 完全对齐”，建议补充该坝或在 README 明确排除理由；对当前“水/山/建筑可分件分色”的目标无影响。
- **R1（可视化夸大，非测绘）**：建筑轮廓 ×3、竖向 ×8；坝高按 20 m、建筑 6 m、开关站 5 m 的“打印假设”取值（buildings.geojson 已注明）。属可视化放大，不得作测绘成果使用。
- **R2（薄壁）**：water 为 ~0.6 mm 贴地薄壳（体积≈面积×0.6 mm），接近可打印薄壁下限；切片时建议开启“检测薄壁/加厚”，或按需将 water_skin 提到 0.8–1.0 mm。
- **R3（自交未穷举）**：179k 三角形未做全量两两自交测试；但闭合定向 2-流形 + 全正体积 + 无退化/重复面，明显自交风险低。若需强证可在切片器内做“修复/自交检测”。
- **R4（取证方式）**：本机无 Bambu Studio/OrcaSlicer 可执行文件，导入/耗材分配以 model_settings.config + 对象图解析为证（任务允许“解析结果”）。建议在有 GUI 的机器上再做一次人工导入截图留档。

## 复核命令摘要（供重跑）

- 结构：python3 解析 out/geo-relief-pushihe-4color.3mf（zip + xml.etree）
- 拓扑：自写 numpy 有向边算法 + trimesh 5.2.2（PYTHONPATH=print/.deps:print/research/_env/site）
- 水体覆盖：shapely contains_xy + Web Mercator 反投影
- 哈希：sha256sum out/geo-relief-pushihe-4color.3mf；sha256sum -c print/data/original-out.sha256
