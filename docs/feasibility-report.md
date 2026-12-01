# 蒲石河真实 3D 地形 · 可行性报告

- 对象：辽宁蒲石河抽水蓄能有限公司（辽宁省丹东市宽甸满族自治县长甸镇 · 蒲石河抽水蓄能电站，4×300 MW = 1200 MW）
- 参照：Aira – Realoptima Terrain AI Assistant（<https://aira.realoptima.cn/>）
- 版本：2026-11-30 · 配套 [README](../README.md)、[Aira 拆解](../research/aira-teardown.md)、[后续建议](next-steps.md)、[独立验证报告](../verify/report.md)

## 1. 结论：能复刻到什么程度

**结论：达到 Aira「核心效果」的可交付复刻——真实卫星贴图 + 真实地形的可交互 3D 模型，可导出、可打印、完全离线；但不等同于 Aira 的在线产品形态。**

| 能力 | 复刻程度 | 说明 |
|---|---|---|
| 真实地形（非示意） | ✅ 完全达到 | Copernicus GLO-30 实测高程，上库水面 382 m / 下库坝 59 m / 最高点 708.2 m，与公开资料（392/66 m 正常蓄水位、水头 326 m）自洽（差 <1%） |
| 真实卫星贴图 | ✅ 达到（更清晰） | Sentinel-2 L2A 10 m 真彩单景，优于 Aira 的年度合成 WMS |
| 可旋转/缩放/平移 + 多着色 | ✅ 达到 | 4 种着色 + 25/50/100 m 等高线 + zScale 滑杆（Aira 无等高线） |
| 四格式导出（3MF/STL/OBJ/GLB） | ✅ 达到 | 几何一致、3MF 合规可切片、重复构建字节级一致 |
| Aira 的对话式 LLM 参数生成 | ❌ 未复刻 | 本项目为 CLI + 静态查看器，改参数走命令行/滑杆 |
| Aira 的地形矩阵（多板块拼图 + 编号位置图 + zip） | ❌ 未复刻 | 单块 AOI 模型 |
| Aira 的账号/计费/云项目/案例库 | ❌ 未复刻 | 全本地、零费用、无账号 |

一句话：**"看得真、转得动、导得出、打得出来"这四件事已全部达标；缺的是 Aira 的产品化外壳（LLM 对话、矩阵拼图、云端账号体系），这些不影响本项目的交付目标。**

## 2. 与 Aira 的能力对比

| 维度 | Aira（bundle 静态分析） | 本项目 | 证据 |
|---|---|---|---|
| 定位 | 对话式地形 AI 助手，在线 SaaS，众筹阶段 | 一次性离线交付包（数据+模型+查看器+脚本） | [aira-teardown.md](../research/aira-teardown.md) §1 |
| DEM 来源 | OpenTopography 分发的 Copernicus DEM（COP30/COP90，跨度 ≥92.16 km 降 90 m） | AWS 公共 S3 的 Copernicus GLO-30 COG（30 m），免 key | teardown §4.1；data/README |
| 影像 | 服务端 WMS `TRUE_COLOR`（Sentinel-2 年度合成，写死 2023–2024），前端 k-means(k=4) 量化成"卫星材质 1–4" | Sentinel-2 L2A TCI 单景 10 m（2024-08-27，云量 0.004363%），真彩直贴 | teardown §4.2；data/imagery |
| 网格 | 默认 384，可选 256–1024（step 128） | 默认 512，可选 16–2048（`--mesh=384` 对齐） | teardown §3.1 |
| 垂直夸张 | 默认 1.4，范围 0.2–3.6 | 一致（查看器滑杆 0.2–3.6） | teardown §3.1 |
| 形状/裁剪 | 六边形/圆/矩形，可矩阵拼接 | 矩形（AOI bbox），单块 | teardown §3.2 |
| 阴影/着色 | 雪山/卫星/高度 + 6 套高度预设 + 材质编辑器 | 卫星/自然/海拔分带/单色 + 3 套调色板 | teardown §3.3 |
| 等高线 | **无**（仅"海拔区间"文字） | 25/50/100 m 等高线（片元着色器） | teardown §4.6 |
| 导出 | 3MF（默认）/STL/OBJ/GLB，服务端 SSE 进度 | 同四格式，本地同步生成 | teardown §4.4 |
| 底座 | offset / surround，size 6–20、thickness 6–20 mm | 7 mm 平板底座 + 闭合侧壁（2-流形） | README §5 |
| 计费 | 词元余额、订单冻结→扣费→解冻，需登录 | 无（全开放数据、零费用） | teardown §4.5 |
| 许可风险 | EOX s2cloudless 需商业许可（官方署名清单含 EOX） | 完全规避：仅用 Copernicus 数据（免费可商用，需署名） | teardown §9.2 |

## 3. 所用数据与分辨率、许可

| 项 | 数据 | 分辨率 | 许可 / 署名 | 是否需 key |
|---|---|---|---|---|
| DEM | Copernicus DEM GLO-30（DSM），瓦片 N40E124，窗口裁剪至 AOI 外扩 12.5% | 1 arc-second ≈ 30 m；DEM 像元地面尺寸 ≈ 19.97 m(EW) × 24.95 m(NS) | 免费开放（AWS Open Data），需署名 *© DLR e.V. 2010-2014 / © Airbus DS GmbH 2014-2018, provided under COPERNICUS by the EU and ESA* | 否 |
| 影像 | Sentinel-2 L2A TCI 单景 `S2A_51TXE_20240827_0_L2A` | 10 m/px（产物 1058×917 px，覆盖与 DEM bbox 逐位一致） | Copernicus Sentinel 数据免费可商用，需署名 *Contains modified Copernicus Sentinel data 2024* | 否 |
| 矢量（辅助核对） | OSM（上/下库坝、隧道、河流、村名） | — | ODbL，署名 *© OpenStreetMap contributors* | 否 |
| 排除项 | EOX s2cloudless | — | CC BY-NC-SA 4.0（**非商用**），商用需 EOX 付费许可 → **本交付不使用** | — |

数据总量：源 COG 约 47 MiB + 183 MiB（仅首次下载，落在 `data/source/`，已 gitignore）；实际消费的裁剪数据仅 DEM 534,600 B + 影像 293,001 B。详见 [data/README.md](../data/README.md)、[references.md](../research/references.md)。

## 4. 精度上限（关键）

1. **水平精度**：受 30 m DEM 与 10 m 影像限制，模型网格节点间距 ≈ 23.6 m。可分辨山体、水库、坝体轮廓与道路走向，**不能**分辨建筑、渠道细节。
2. **高程精度**：GLO-30 为 **DSM（数字表面模型，含树冠/建筑）**，非裸地 DTM；与外部 SRTM90 交叉核对：上库 Δ13 m、下库坝 Δ8 m、最高点 Δ29 m（DSM 与 SRTM 采样差异合理，见 [verify/report.md](../verify/report.md) §5、[review-t5.md](../verify/review-t5.md) §5）。内部一致性：模型 vs 源 COG 最大偏差 0.642 m。
3. **水面高程**：取自 DEM（上库 382 m、下库坝 59 m），低于公开正常蓄水位（392 / 66 m），因枯水期 + DSM 平滑；水头模型 323 m vs 公开 326 m（差 <1%）。
4. **时相**：单景 2024-08-27 生长季；无积雪、植被浓绿，与冬季观感不同。
5. **用途边界**：**仅供可视化、展示、教学与 3D 打印；不可用于工程设计、施工放样、淹没分析或安全鉴定。** 工程级应用须改用实测 DEM/CAD 与专业水工模型。

## 5. 工作量与限制

- **已实现工作量**：5 个 CLI 脚本 + 4 个库 + 查看器（共约 2,146 行 JS，见 `scripts/`、`viewer/src/`）；管线全自动、幂等可重现。
- **运行成本**：构建 512 网格 15.9 s（含 6 张渲染共 ~137 s）；全流程零费用、无外部服务。
- **依赖**：Node ≥20；预览截图需 Chromium（可选）；无需数据库/服务器/账号。
- **技术限制**：
  - 单块矩形 AOI（无矩阵拼图）；六边形/圆形裁剪未实现（Aira 有）。
  - 未复刻 k-means 4 色卫星材质分类（可用 `--palette` 近似观感）。
  - OBJ/STL 无压缩，文件较大（25–51 MiB）；GLB 未做 Draco/meshopt 压缩。
  - 下库水面边界 OSM 未标注，水面掩膜为按高程/影像推断，需人工复核。
- **验证状态**：15/15 自检通过；独立复跑 PASS（[verify/report.md](../verify/report.md)）；独立评审 PASS 无 blocker（[verify/review-t5.md](../verify/review-t5.md)）。

## 6. 与 Aira 的 3 条差距（诚实列出）

1. **材质管线不同**：Aira 用 Web Worker 对 WMS 影像做 **k-means(k=4) 四类分割**生成"卫星材质 1–4"并可分别调色（这是它的视觉签名）；本项目直接使用 10 m 真彩贴图 + 高程/坡度调色板，未做像素聚类分类 → 观感更"写实"，但少了一层可定制的分类材质。
2. **无对话式参数生成**：Aira 的核心交互是"自然语言 → 参数 → 地形"（LLM 生成 modelParams，可直接说"垂直夸张调高一点、换成六边形"）；本项目参数由 CLI/滑杆设定，无 LLM 与自然语言接口。
3. **无地形矩阵与云端产品形态**：Aira 支持多板块拼图（按行列间距拼接成大地图，导出全部板块 + 编号位置图 zip），并有账号、词元计费、云项目与案例库；本项目是单块 AOI 的离线交付包，无矩阵拼图、无账号与云端存储。

> 这 3 条差距均**不影响**"生成蒲石河真实可导出 3D 地形"的目标；若需要补齐，见 [next-steps.md](next-steps.md)。

## 7. 预览

![hero](../render/hero.png)
![海拔分带 + 等高线](../render/contours.png)
