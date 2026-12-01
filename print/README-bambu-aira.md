# Bambu Studio 四色导入修复包（Aira 同款颜色通道）

> **实机结果（2026-12-01）**：用户已在 Bambu Studio 中导入 `out/geo-relief-pushihe-4color-bambu-aira-single.3mf`，确认黑/灰/白/蓝四色正常显示。  
> **可复用复盘与规范**：见 [bambu-3mf-color-import.md](bambu-3mf-color-import.md)。

## 一句话

之前那版 `out/geo-relief-pushihe-4color-bwgb-bambu.3mf` 导入 Bambu Studio 仍看不到颜色，问题集中在两处：

1. 该文件是“父 assembly（object id=8）+ 6 个组件 + `Metadata/model_settings.config`”结构，和 Aira 能正常显示颜色的样例不一致；
2. 导入弹窗里如果点 **Color match**，Bambu 会把文件颜色匹配到当前已有耗材；若当前只有一个默认耗材，四种颜色会全部映射成同一种，看起来就是“没有颜色”。

本包给出两个 **Aira 同款结构** 的变体，并附一个 1.6 KB 的四色小方块测试件，用来快速区分“文件结构问题”还是“导入流程/版本问题”。

## 先试哪个

**优先打开：**

`out/geo-relief-pushihe-4color-bambu-aira-single.3mf`

- 单个顶层 `Terrain` 对象，185,836 个三角形，每个三角形带自己的 `p1/p2/p3`，和 Aira 样例的通道完全一致；
- 只有 `[Content_Types].xml`、`_rels/.rels`、`3D/3dmodel.model` 三个 ZIP 条目；
- 无父 assembly、无 `Metadata/model_settings.config`；
- 四色：黑 #1A1A1AFF、灰 #8A9096FF、白 #F2F2F2FF、蓝 #2F76B5FF。

**如果 single 版仍不显示，再试：**

`out/geo-relief-pushihe-4color-bambu-aira-parts.3mf`

- 4 个顶层对象：`Terrain`（158,916 三角形，低/中/高三色）、`Water`（11,628，蓝）、`Buildings`（88，白）、`Roads`（15,204，黑）；
- 同样无父 assembly、无 `model_settings.config`。

## Bambu Studio 导入步骤（关键）

1. **File → Open**（或把 3MF 拖进 Bambu Studio 的打印板）；
2. 如果弹出 **“Standard 3mf Import color”** 对话框：
   - 找到 **Quick set** 区域；
   - 点击 **Append**（不是 **Color match**）；
   - 确认下方 **Matching** 表里黑/灰/白/蓝四种颜色分别映射到不同的新耗材编号；
   - 再点 **OK**。
3. 如果对话框里已有 4 个耗材且颜色差不多，也可以用 **Color match**；但**只有当现有耗材里确实有黑、灰、白、蓝时**才用 Color match，否则请用 **Append**。
4. 导入后展开“对象/全局”列表，确认模型颜色和对象名；切片预览里应能看到黑/灰/白/蓝四色分布。

> 如果 **Append** 后颜色仍不出现，请先导入同目录的 `bambu-four-color-test.3mf` 做对照。

## 四色测试件（先排除环境问题）

`out/bambu-four-color-test.3mf`：1.6 KB，四个 10 mm 立方体，分别黑/灰/白/蓝，结构与本修复包相同。

- 四个小方块能显示四色 → 说明 Bambu 的颜色导入流程正常，问题在较大地形文件的结构或切片显示；
- 四个小方块也没有颜色 → 说明是 Bambu 版本/导入弹窗操作/耗材配置问题，请把 **Bambu Studio 版本号** 和导入弹窗截图发我。

## 文件清单与校验

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| `out/geo-relief-pushihe-4color-bambu-aira-single.3mf` | 1,947,879 B | `e01e1f084f5f988730031425b2e8cabda863b64e2ae2ac79118702558c697c89` |
| `out/geo-relief-pushihe-4color-bambu-aira-parts.3mf` | 1,954,645 B | `ffc5c5188b1316277f5d9aec35a6ace577bd034125fc8de6fdbf8d064cc38ce3` |
| `out/bambu-four-color-test.3mf` | 1,593 B | `1273f3d3ce0bf52ca350dffbe90e88b71490bb5679e06e73d14032cbb93a8c53` |

离线校验（`print/verify-report-bambu-aira.json`）结果：

- ZIP 无坏条目；只有 3 个标准条目；无 `Metadata/model_settings.config`；无父 `components`；
- `basematerials` 与 `m:colorgroup` 四色完全一致；
- 与源 3MF 逐顶点最大偏差 **0.0 mm**；
- 所有三角形 `p1/p2/p3` 正确；
- single 版三角计数 185,836；parts 版 4 个对象合计 185,836；
- 包围盒 **150.0 × 139.8927 × 31.282 mm**，与旧四色文件一致。

## 相对旧文件改了什么

| 项 | 旧文件 `geo-relief-pushihe-4color-bwgb-bambu.3mf` | 本包 single 版 | 本包 parts 版 |
|---|---|---|---|
| 顶层结构 | object id=8 父 assembly + 6 个 component | 1 个顶层 `Terrain` | 4 个顶层对象 |
| `Metadata/model_settings.config` | 有 | **无** | **无** |
| 颜色通道 | `m:colorgroup id=9` + 每三角 p1 | `m:colorgroup id=2` + 每三角 p1/p2/p3 | 同左 |
| 颜色分配 | 6 个 part（terrain-low/mid/high/water/buildings/roads） | 单对象按三角形 4 色 | 地形按三角形 3 色；水/建筑/道路按对象色 |
| 适用 | Bambu 仍不显示 | **先试这个** | single 不行再试 |

几何和颜色语义未变：黑 = 低地形 + 道路，灰 = 中地形，白 = 高地形 + 建筑物/构筑物，蓝 = 水体。

## 已知限制

- 本机没有 Bambu Studio 可执行文件；离线结构校验 + 源码路径推演作为辅助证据。**2026-12-01 用户实机确认 single 版四色正常**；换机器/版本仍建议按上面步骤复测。
- 3MF 是可视化/展示模型，不是测绘或工程设计成果；DEM ≈30 m、影像 10 m，精度上限不变。
- 原始四格式产物、旧四色 3MF、旧 Bambu 3MF 均未改动。

## 如果换机器/版本仍不显示，请回传

1. Bambu Studio 版本号（帮助 → 关于）；
2. “Standard 3mf Import color” 弹窗截图（尤其 Quick set / Matching 区域）；
3. 导入后对象列表和切片预览截图；
4. 用的是 single 还是 parts，点的是 Append 还是 Color match。
