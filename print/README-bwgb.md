# 蒲石河黑白灰蓝四色版（核心 AOI）

交付模型：`out/geo-relief-pushihe-4color-bwgb.3mf`。这是独立新增版本，不覆盖原四色版 `out/geo-relief-pushihe-4color.3mf`，也不修改原四格式产物。

## 与 v1 四色版的差异

v1 将山体整体作为一个 part（橄榄绿 `#8A9A5B`），水体蓝 `#2F6FB3`、建筑白 `#E8E8E8`、道路深灰 `#4A4A4A`。本版仍使用同一 DEM、核心 AOI、双水库、5 个建筑/坝体和道路数据，但把山体按高程拆为低/中/高三个实心 part，改用黑、灰、白、蓝四色；建筑复用白槽，道路复用黑槽。因此本版有 **6 个可选 part、4 种唯一耗材颜色**，不是六色，也没有绿色或第五色。三档采用全柱体闭合到共同底面，蓝色水皮与地形在设计上接触/重叠，切片时作为独立对象保留。

## 配色与 AMS 槽位

| part | 内容 | 颜色 | AMS |
|---|---|---|---|
| terrain-low | 真实 DEM 平均格高 <100 m | 黑 `#1A1A1A` | 1 |
| terrain-mid | 100–<430 m | 灰 `#8A9096` | 2 |
| terrain-high | ≥430 m | 白 `#F2F2F2` | 3 |
| water | 上水库 OSM way/956430431 + 下水库 Sentinel-2 B03/B08 NDWI>0.1 | 蓝 `#2F76B5` | 4 |
| buildings | 5 个 OSM 建筑/坝体，含上库坝 way/956430432 | 白 `#F2F2F2` | 3 |
| roads | OpenFreeMap zoom 14 道路 | 黑 `#1A1A1A` | 1 |

在 Bambu Studio 中导入 3MF 后切换到“对象”视图，展开模型即可分别选中六个 part；在“耗材/丝材”列表把 AMS 1 号槽设为黑 `#1A1A1A`、2 号槽灰 `#8A9096`、3 号槽白 `#F2F2F2`、4 号槽蓝 `#2F76B5`。需要换色时，选中对应 part，在右键或对象属性中修改其耗材/extruder，不要把整个模型统一涂色。黑色由 terrain-low 与 roads 共用，白色由 terrain-high 与 buildings 共用，因此总计四色，无绿色、无第五色。若只需改一个 part 的颜色，可保留槽位而只替换该槽 AMS 耗材。

原始 DEM 格数占比：低 22.786%，中 62.7627%，高 14.4513%。100/430 m 阈值未调整。多标签 checkerboard 清理共修正 2 格，未新增水体格；最终水体 2568 格。

## 模型与打印注意

- 尺寸 150 × 139.893 × 31.282 mm，底板 256 × 256 mm，居中 (128,128)。
- 三档地形采用队长确认的全柱体方案：各档从底面闭合到地形表面，水下格也归入对应高程档。蓝色水皮仍沿用 satprint 的独立闭合 0.6 mm 表皮，与上游水下地形做法一致。
- 水皮为 0.6 mm 薄壁，建议切片时检查薄壁/外墙设置，必要时增加壁厚或修改外墙/顶底层参数；不要仅凭预览判断实际成形质量。
- 道路和坝体含可视化放大；建筑 footprint 默认 3×、高度 8×，上库坝按真实平面尺度 1×，其余四结构保持 3×。这些处理用于可打印识别，不是工程测绘或竣工尺寸。
- 高程来自约 30 m GLO-30 DEM，上库水面来自 OSM，下库由同景 Sentinel-2 B03/B08 NDWI 近似提取；岸线、坝体、建筑和道路可能有时相、分辨率与数据源误差，不能用于安全评估、工程量或施工放样。

## 两个 3MF 的区别

- `out/geo-relief-pushihe-4color-bwgb.3mf` — 旧无 color group 版，只有 basematerials + 槽位映射，保留作历史与基线；Bambu Studio 直接导入不显示颜色。
- `out/geo-relief-pushihe-4color-bwgb-bambu.3mf` — Bambu Studio 导入用修正版，几何与旧版逐字节一致，仅新增 `m:colorgroup` 颜色通道。t10 独立校验 PASS（`print/verify-report-bwgb-bambu-independent.md`）；该验证为**静态结构验证**，本机无 Bambu Studio，未在实机复测导入效果。

## Bambu Studio 导入（推荐用 Bambu 版）

Bambu Studio 对第三方 3MF 只读 `m:colorgroup` 颜色通道；直接导入 `out/geo-relief-pushihe-4color-bwgb.3mf` 会没有颜色。请导入派生版 `out/geo-relief-pushihe-4color-bwgb-bambu.3mf`（几何与原版逐字节一致，仅增加颜色声明）：

1. 打开时会提示文件 not from Bambu Lab，选择加载 **geometry + color data**。
2. 出现颜色映射对话框时选择 **Color match**，不要选 Append。
3. 导入后在“对象”视图可分别选中六个 part 并按上表改 AMS 耗材；黑=槽1、灰=槽2、白=槽3、蓝=槽4。

派生脚本 `print/scripts/patch-bambu-colorgroup.py` 只改 XML 颜色声明：根元素加 `xmlns:m`、新增 `<m:colorgroup id="9">` 恰好 4 色（黑 `#1A1A1AFF`、灰 `#8A9096FF`、白 `#F2F2F2FF`、蓝 `#2F76B5FF`）、六个 object 改 `pid="9"` 且每个 triangle 带 `p1`，顶点/三角/bbox 与原文件完全一致；`Metadata/model_settings.config` 槽位映射保持 1/2/3/4/3/1。统计见 `print/build-report-bwgb-bambu.json`。

## 文件

- `out/geo-relief-pushihe-4color-bwgb.3mf` — 1,909,306 B；SHA256 `76da11e0b1d1781e8f5cafa9b190ab0c8b10083a7f45f7779cefe2307173bafb`
- `out/geo-relief-pushihe-4color-bwgb-bambu.3mf` — Bambu Studio 可识别版本，1,919,832 B；SHA256 `bda14d7a64935a6cd3e2140aaee007644a527f9e3903967c0dba7d1610e3a17b`
- `out/stl-4color-bwgb/01-terrain-low.stl` 至 `06-roads.stl` — 六 part 独立 STL
- `out/geo-relief-pushihe-4color-bwgb-preview.png` — 斜视、俯视与槽位预览
- `print/build-report-bwgb.json` — 数据、尺寸、分档统计、逐 part 三角/体积/STL 哈希
- `print/verify-report-bwgb.json` — 3MF XML、STL、槽位、拓扑及保护文件检查
- `print/build-report-bwgb-bambu.json` — Bambu colorgroup 派生记录与几何一致性对比

## 重新生成与自检

在 `geo-relief-pushihe/` 下执行：

```bash
PYTHONPATH=print/.deps:print/research/_env/site \
  python3 print/scripts/build-4color-bwgb.py
PYTHONPATH=print/.deps:print/research/_env/site \
  python3 print/scripts/verify-4color-bwgb.py
PYTHONPATH=print/.deps:print/research/_env/site \
  python3 print/scripts/preview-bwgb.py
python3 print/scripts/patch-bambu-colorgroup.py
python3 print/scripts/package-bwgb-delivery.py
```

交付包脚本生成工作区上一级的 `geo-relief-pushihe-bwgb-delivery.zip` 与 `.zip.sha256`，不覆盖 v1 的 `geo-relief-pushihe-delivery.zip`。独立复核见 `print/verify-report-bwgb-independent.md`。

实现位于 `print/scripts/terrain_partition_bwgb.py`，satprint 0.5.2 保持未修改。自检共 67 项全部通过：六 part 均 watertight、winding consistent、boundary edges=0、正体积；五建筑实体保留；原四格式和 v1 四色 3MF 哈希未变。v1 SHA256：`620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230`。
