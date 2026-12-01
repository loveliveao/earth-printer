# Bambu 颜色组 3MF 独立校验报告（t10 / qa-reviewer）

- 任务：t10 独立校验 Bambu 颜色组 3MF（颜色通道/索引/几何不变），只读，不修改文件
- 评审员：qa-reviewer ｜ attempt_id：e023c486-43b1-4eb2-8424-a399fe4a3ca6
- 被检：geo-relief-pushihe/out/geo-relief-pushihe-4color-bwgb-bambu.3mf
  - 大小 1,919,832 B，sha256 = bda14d7a64935a6cd3e2140aaee007644a527f9e3903967c0dba7d1610e3a17b（与 build-report-bwgb-bambu.json 一致）
- 对照：out/geo-relief-pushihe-4color-bwgb.3mf（旧版，sha256 76da11e0…3bafb）
- 性质：独立解析（zipfile/CRC + xml.etree 命名空间解析 + numpy 逐三角 p1 校验 + Web Bbox 几何比对 + numpy/trimesh 拓扑 + sha256），不采信实现方记录。

## VERDICT: **PASS**

9 组检查全部 PASS，无 blocker。颜色通道（m:colorgroup）正确、pindex/p1 索引完整、Bambu 规则模拟得到 1/2/3/4/3/1、几何与旧版逐字节一致、拓扑与体积不变、相关旧产物与四格式哈希未变、README 导入说明准确且未声称实机验证。

## 逐项检查与证据

### 1) ZIP 条目 / CRC / unit
- 条目：['[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model', 'Metadata/model_settings.config']。
- zipfile.testzip() = None（全部 CRC 通过，可解压）。
- model unit=millimeter。**PASS**

### 2) xmlns:m 与 m:colorgroup（4 色，无第 5 色）
- 3D/3dmodel.model 根元素声明了 xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02"（原始 XML 断言为真）。
- 存在 1 个 m:colorgroup，id="9"，恰含 4 个 m:color：
  - #1A1A1AFF、#8A9096FF、#F2F2F2FF、#2F76B5FF。
- 无第 5 色。（另注：basematerials 组仍保留，1 组 6 条目、去重 4 个唯一 8 位色，与上述同色板，不引入第 5 色。）**PASS**

### 3) 六个 object 的 pid/pindex
- object id2..7 均 pid="9"，pindex 依次为：
  - terrain-low(2)=0、terrain-mid(3)=1、terrain-high(4)=2、water(5)=3、buildings(6)=2、roads(7)=0。**PASS**

### 4) 每个 triangle 的 p1 覆盖与取值
- 逐三角检查：全部 185,836 个 triangle 均带 p1 属性（无缺失）。
- 每个 object 内 p1 值唯一且等于该 object 的 pindex：low=0 / mid=1 / high=2 / water=3 / buildings=2 / roads=0。
- p1 覆盖数 = 185,836 / 三角总数 185,836。**PASS**

### 5) BambuStudio bbs_3mf.cpp 规则模拟（颜色→extruder）
规则：第三方 3MF 由 bbs_3mf.cpp 读取 colorgroup，按分组内唯一颜色出现顺序赋 1-based 挤出机号，object 的 extruder = 其 pindex 对应颜色的序号。
- group id=9 唯一色顺序 [#1A1A1AFF, #8A9096FF, #F2F2F2FF, #2F76B5FF] → 挤出机 1,2,3,4。
- 由此 6 个 object：

| object | pindex | 颜色 | → extruder |
|---|---|---|---|
| terrain-low(2) | 0 | #1A1A1AFF | 1 |
| terrain-mid(3) | 1 | #8A9096FF | 2 |
| terrain-high(4) | 2 | #F2F2F2FF | 3 |
| water(5) | 3 | #2F76B5FF | 4 |
| buildings(6) | 2 | #F2F2F2FF | 3 |
| roads(7) | 0 | #1A1A1AFF | 1 |

- 结果 = **1/2/3/4/3/1**，与任务期望完全一致。**PASS**

### 6) 几何未改（与旧 bwgb 对比）
- 逐 object 用 numpy 比对顶点数组与三角索引数组：id2..7 的 vertices/faces 均 array_equal = True（完全一致）。
- 顶点合计 92,954、三角合计 185,836，与旧版一致。
- 整体 bbox：min [0,0,0]，max [150.000, 139.8927, 31.282] mm，与旧版一致。
- Metadata/model_settings.config 与旧文件逐字节相同（sha 前 16 位 c5e339bacc3c593d，1043 B）；[Content_Types].xml 与 _rels/.rels 亦逐字节相同。
- build-report-bwgb-bambu.json 记录的 geometry.sha256_old == sha256_new == 4eb7650e…0542，identical=true，与本复算一致。**PASS**

### 7) 拓扑 / 体积（numpy + trimesh，新旧对比）
| object | boundary | nonmanifold | dup_directed | NaN | trimesh watertight | winding | vol_new(mm³) | vol_old(mm³) | Δ |
|---|---|---|---|---|---|---|---|---|---|
| terrain-low | 0 | 0 | 0 | 0 | True | True | 39,476.964 | 39,476.964 | 0.000000 |
| terrain-mid | 0 | 0 | 0 | 0 | True | True | 197,662.782 | 197,662.782 | 0.000000 |
| terrain-high | 0 | 0 | 0 | 0 | True | True | 71,950.618 | 71,950.618 | 0.000000 |
| water | 0 | 0 | 0 | 0 | True | True | 873.508 | 873.508 | 0.000000 |
| buildings | 0 | 0 | 0 | 0 | True | True | 706.253 | 706.253 | 0.000000 |
| roads | 0 | 0 | 0 | 0 | True | True | 252.910 | 252.910 | 0.000000 |
| 合计 | — | — | — | — | — | — | 310,923.036 | 310,923.036 | 0.000000 |

- 六 part 均 watertight / winding consistent / boundary=0 / nonmanifold=0 / 正体积 / 无 NaN；总体积新旧完全一致（Δ=0）。**PASS**

### 8) 相关旧产物与四格式 SHA256 未变
- 旧 bwgb 3MF：76da11e0b1d1781e8f5cafa9b190ab0c8b10083a7f45f7779cefe2307173bafb（未变）。
- 旧 bwgb 交付包：/workspace/VibeCoding/geo-relief-bwgb-delivery.zip = df844827ceb56b4e747756e9179fc6084e91cdfd27039f8e810f356382f79d27（未变，与 t9 记录一致）。
- v1 3MF：out/geo-relief-pushihe-4color.3mf = 620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230（未变）。
- 四格式：sha256sum -c print/data/original-out.sha256 → out/geo-relief-pushihe.{3mf,glb,stl,obj} 全部 OK。
- （另：v1 交付包 geo-relief-pushihe-delivery.zip = 574ed680… 亦未变。）**PASS**

### 9) README-bwgb.md 导入说明
- 内容准确：说明本版 6 个可选 part、4 种唯一耗材颜色（黑/灰/白/蓝），无绿色无第五色；配色与 AMS 槽位表（low黑1 / mid灰2 / high白3 / water蓝4 / buildings白3 / roads黑1）；三档阈值 100/430 m 未调、占比 22.786%/62.7627%/14.4513%、checkerboard 修 2 格、水 2568 格；尺寸 150×139.893×31.282、256 板居中、0.6 mm 薄壁提醒、非测绘声明、数据来源。
- Bambu 导入步骤：加载 geometry + color data、颜色映射选 Color match 不选 Append、对象视图逐 part 改 AMS 耗材——与任务要求一致。
- 未夸大：全文检索“实机/实测/已在…验证/验证通过/测试通过”等字样 → 无命中；未声称已在 Bambu Studio 实机验证，仅描述第三方 3MF 读取 m:colorgroup 的机制并给出推荐导入步骤。**PASS**

## 观察与非阻断风险
- **R1（取证方式）**：本机无 Bambu Studio/OrcaSlicer 可执行文件，导入行为按 bbs_3mf.cpp 第三方式颜色规则模拟（任务明确要求此模拟）；实际 GUI 导入仍建议在有 Bambu Studio 的机器上做一次人工确认与截图留档。
- **N1**：basematerials 组仍保留（1 组 6 条目 / 4 唯一色），与 m:colorgroup 并存，Bambu 以 m:colorgroup 为准，无副作用、无第 5 色。

## 复核命令摘要
- ZIP/CRC/unit：python3 zipfile 读取 + testzip()
- 颜色通道：python3 xml.etree 按 material 命名空间解析 m:colorgroup / m:color
- p1 覆盖：逐 triangle 读取 p1，比对所属 object pindex
- Bambu 映射：按 group 唯一色顺序生成 extruder，object=pindex→color→extruder
- 几何不变：numpy array_equal 比对新旧 6 object 顶点/三角；bbox；model_settings 字节比对
- 拓扑/体积：自写 numpy 有向边 + trimesh 5.2.2（PYTHONPATH=print/.deps:print/research/_env/site）
- 基线：sha256sum（旧 3mf/旧 zip/v1/四格式 -c）
