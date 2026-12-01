# 黑白灰蓝四色 3MF 独立校验报告（t7 / qa-reviewer）

- 任务：t7 独立校验黑白灰蓝四色 3MF 与各分件拓扑（只读，不修改产物）
- 评审员：qa-reviewer ｜ attempt_id：2bea040a-b864-4934-89f8-5f11b6881042
- 被检 3MF：geo-relief-pushihe/out/geo-relief-pushihe-4color-bwgb.3mf
  - 大小 1,909,306 B，sha256 = 76da11e0b1d1781e8f5cafa9b190ab0c8b10083a7f45f7779cefe2307173bafb（与 build-report-bwgb.json / verify-report-bwgb.json 记录一致）
- 性质：独立复算（自写 numpy 拓扑 + trimesh 5.2.2 交叉 + DEM 重采样复算 + shapely 反投影 + sha256），不采信实现方 67 项自检。

## VERDICT: **PASS**

全部 7 组检查 PASS，无 blocker。6 个 part 齐全、颜色→extruder 映射正确、各 part 双引擎 watertight/流形/正体积、三档高程占比与阈值经独立 DEM 复算精确吻合、原产物未变、预览与自检合理。

## 1. 文件 / 单位 / 唯一颜色

| 检查 | 结果 | 证据 |
|---|---|---|
| 3MF 存在、sha256 与 build-report 一致 | PASS | 1,909,306 B；sha256 76da11e0…3bafb = build-report-bwgb.json 的 3mf_sha256 = verify-report-bwgb.json 的 sha256 |
| unit=millimeter | PASS | model unit=millimeter |
| 唯一显示色=4（黑/灰/白/蓝），无第 5 色 | PASS | 1 组 basematerials 共 **6 个 base 条目**，但去重后唯一颜色恰为 4 个：黑 #1A1A1A、灰 #8A9096、白 #F2F2F2、蓝 #2F76B5；无其它颜色来源 |

说明：6 个 base 条目对应 6 个 part（buildings 复用白 #F2F2F2、roads 复用黑 #1A1A1A），唯一显示色仍为 4，符合“四色、无第 5 色”的设计意图。

## 2. 6 个 part 与颜色→extruder 映射（可单独选中）

model_settings.config：object id=8 下 **6 个 part 条目**（id2…id7），逐一对应，无缺失：

| part | object id | pindex | 颜色 | model_settings extruder |
|---|---|---|---|---|
| terrain-low | 2 | 0 | #1A1A1A 黑 | 1 |
| terrain-mid | 3 | 1 | #8A9096 灰 | 2 |
| terrain-high | 4 | 2 | #F2F2F2 白 | 3 |
| water | 5 | 3 | #2F76B5 蓝 | 4 |
| buildings | 6 | 4 | #F2F2F2 白 | 3 |
| roads | 7 | 5 | #1A1A1A 黑 | 1 |

- 装配体 object id=8 的 components=[2,3,4,5,6,7]，build item objectid=8，transform 仅平移板居中。
- 4 个唯一颜色↔4 个 AMS 槽：黑→1（low、roads）、灰→2（mid）、白→3（high、buildings）、蓝→4（water）；同色部件共用同一 extruder，映射自洽。**PASS**

## 3. 各 part 拓扑（numpy 独立 + trimesh 5.2.2 交叉，二者一致）

| part | 三角 | 顶点 | numpy 体积 mm³ | build-report 体积 | boundary | nonmanifold | dup_directed | NaN | 零面积 | trimesh watertight | winding | euler | 分量数 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| terrain-low | 36,576 | 18,294 | 39,476.964 | 39,476.965 | 0 | 0 | 0 | 0 | 0 | True | True | 6 | 3 |
| terrain-mid | 98,668 | 49,336 | 197,662.782 | 197,662.781 | 0 | 0 | 0 | 0 | 0 | True | True | 2 | 4 |
| terrain-high | 23,672 | 11,846 | 71,950.618 | 71,950.618 | 0 | 0 | 0 | 0 | 0 | True | True | 10 | 5 |
| water | 11,628 | 5,814 | 873.508 | 873.508 | 0 | 0 | 0 | 0 | 0 | True | True | 0 | 2 |
| buildings | 88 | 52 | 706.253 | 706.254 | 0 | 0 | 0 | 0 | 0 | True | True | 8 | 5 |
| roads | 15,204 | 7,612 | 252.910 | 252.910 | 0 | 0 | 0 | 0 | 0 | True | True | 10 | 5 |
| **合计** | **185,836** | — | **310,923.036** | 310,923.036 | — | — | — | — | — | — | — | — | — |

- 6 个 part 全部：boundary_edges=0、nonmanifold_edges=0、duplicate_directed=0、NaN=0、零面积=0、正体积、trimesh watertight=True / winding_consistent=True。**PASS**
- 合计三角 185,836、体积 310,923.036 mm³，与 t6 声明完全一致。
- 观察（非阻断）：三个地形档为多壳体（low 3、mid 4、high 5 个闭合壳），系“全柱体地形分档”产生的不连通柱体块；每个壳体均闭合流形，作为单个 part 固定槽位仍可正常切片，不构成缺陷。

## 4. 三档高程阈值与占比（独立 DEM 复算）

- build-report 记录：partition.thresholds_m = { low: "<100", mid: "100–<430", high: ">=430" }，threshold_adjustment_m = 0（阈值未调，与任务要求一致）。
- 我用原始 DEM（data/dem/dem.f32，450×297，Copernicus GLO-30）按 print 网格（200×187 节点 → 199×186=37,014 单元）双线性重采样、单元取四角均值后按 <100 / 100–<430 / ≥430 分档，**独立复算结果精确吻合**：

| 档 | 独立复算格数 | 独立复算占比 | build-report 格数 | build-report 占比 |
|---|---|---|---|---|
| low <100 m | 8,434 | 22.786% | 8,434 | 22.786% |
| mid 100–<430 m | 23,231 | 62.763% | 23,231 | 62.7627% |
| high ≥430 m | 5,349 | 14.451% | 5,349 | 14.4513% |
| 合计 | 37,014 | 100% | 37,014 | 100% |

- checkerboard 前 2 格 → 后 0 格（重分 2 格），水体仍 2,568 格（未变）。
- 三档均有大量实体（三角 36,576 / 98,668 / 23,672，体积均正），**非空 part**。**PASS**

## 5. 尺寸 / 板居中 / 水体两壳 / buildings 5 实体 / roads 非空

- 整体 bbox：min [0,0,0] max [150.000,139.893,31.282] mm；施加平移(53,58.0537)后几何中心 **(128.000,128.000)**，适配 256×256 板并居中。**PASS**
- 水体 2 壳（obj5）：上水库 comp（2504 三角，质心反投影距 0.087 mm）、下水库及河道 comp（9124 三角，距 0.347 mm）——仍匹配上库 OSM way/956430431 与下库 Sentinel-2 NDWI。**PASS**
- buildings（obj6）：5 个实体，与 5 个 OSM 要素一一唯一匹配（下游坝 672450878 / 下库坝 672451672 / **上库坝 956430432** / 建筑 1019397031 / 开关站 1019397032），全部唯一命中。**PASS**
- roads（obj7）：15,204 三角、5 实体，非空。**PASS**

## 6. 原产物 sha256 未变

- out/geo-relief-pushihe-4color.3mf（v1）sha256 = 620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230（与 t5 一致，未变）。
- sha256sum -c print/data/original-out.sha256：out/geo-relief-pushihe.{3mf,glb,stl,obj} 全部 **OK**。
- build-report protected_before == protected_after，protected_unchanged=true。**PASS**

## 7. 预览与自检合理性

- 预览 PNG：out/geo-relief-pushihe-4color-bwgb-preview.png 存在，尺寸 2544×1533（正常）。**PASS**
- verify-report-bwgb.json：passed=true，checks 共 **67 项，67 通过 / 0 失败**；样例项（units=millimeter、six part material entries、palette is black/gray/white/blue）内容合理。**PASS**

## 观察与非阻断风险（不阻断交付）

- **N1（多壳体 part）**：三个地形档各自为多个不连通闭合壳（low 3 / mid 4 / high 5），源于全柱体分档；每个壳流形闭合，作为单 part 固定槽位可切片，可接受。
- **N2（6 base 条目 vs 4 唯一色）**：basematerials 有 6 个条目但仅 4 个唯一显示色（buildings 复用白、roads 复用黑），为四色设计的正常结果；若下游按“base 条目数=颜色数”机械统计会得 6，应以唯一色/extruder 数为准（=4）。
- **R1（非测绘）**：建筑轮廓 ×3 / 竖向 ×8、坝高 20 m 等为可视化放大假设。
- **R2（薄壁）**：water 约 0.6 mm 贴地薄壳，接近打印薄壁下限，切片建议开“检测薄壁/加厚”。
- **R3（取证方式）**：本机无 Bambu Studio/OrcaSlicer 可执行文件，导入/耗材分配以 model_settings.config + 对象图解析为证（任务允许“解析结果”）。

## 复核命令摘要

- 结构/单位/材质/model_settings：python3 zipfile + xml.etree 解析 out/geo-relief-pushihe-4color-bwgb.3mf
- 拓扑/体积/分量：自写 numpy 有向边+并查集；trimesh 5.2.2 交叉（PYTHONPATH=print/.deps:print/research/_env/site）
- 三档占比：numpy 读 data/dem/dem.f32(450×297) 双线性重采样到 200×187 → 199×186 单元，单元四角均值分档计数
- 水体/buildings 匹配：shapely 质心 + Web Mercator 反投影
- 基线：sha256sum -c print/data/original-out.sha256；v1 3mf sha256
