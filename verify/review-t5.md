# t5 评审报告：蒲石河地形复刻交付（对照用户目标与 Aira 参考）

- 评审人：qa-reviewer（独立只读评审，不复用实现者自评结论）
- 被评审任务：t3（地形管线/四格式/查看器/渲染）；上游 t4 独立验证已 PASS 15/15
- 评审时间：2026-11-30（Asia/Shanghai）
- attempt_id：388ce86f-dfb8-4f24-8905-042f8d117892
- 评审方式：只读检查 + 自建探针 verify/review-probe.mjs（解析 GLB/贴图、无头打开 viewer）+ 免 key 公开高程源独立佐证；未修改任何实现代码

## 0. 结论

**verdict = PASS**（无 blocker / 无 high 问题）。交付真实覆盖蒲石河上/下水库及周边地形，达到 Aira 核心效果（真实卫星贴图 3D 地形、可旋转、可切着色/等高线、可导出），四格式有效、查看器完全离线零外部请求、文档对精度上限与许可如实标注。仅 1 条 low 级卫生建议（下 §6），不阻塞通过。

## 1. 方法（只读、可复现）

- 目录/文件全量清点；git status 确认仅新增独立目录、未改仓库既有文件。
- 自建探针 verify/review-probe.mjs：独立解析 out/geo-relief-pushihe.glb（magic/version/chunk/accessor/bbox/内嵌 JPEG/UV）、解码 satellite.jpg 做像素统计；用 puppeteer-core(headless chromium) 打开 viewer 记录 pageErrors/外部请求/失败请求/本机请求与 drawCalls，并截图。输出 verify/review-probe.json + verify/review-probe.log。
- 免 key 公开高程源（OpenTopoData SRTM90m）对同一经纬度独立取值，与 dem/模型高程交叉佐证真实性。
- 能力边界诚实声明：本会话模型不支持图像输入，read_image 失败，**未做人工目视判读**；视觉结论基于可复现像素统计 + 地理/外部高程佐证（见 §7 残余风险）。

## 2. 抽查产物证据（≥3，实测）

| # | 产物 | 独立检查结果 | 证据文件 |
|---|---|---|---|
| 1 | out/geo-relief-pushihe.glb | glTF v2、1 mesh、POSITION 266,233 顶点 / 528,374 三角形；bbox min[-0.075,-0.007,-0.064575] max[0.075,0.013522,0.064575] m（=150×20.52×129.15mm 量级）；内嵌 JPEG 293,001B、含 UV、材质 1 | verify/review-probe.json |
| 2 | data 卫星贴图（内嵌/独立 jpg） | 1058×917 JPEG；全局 luma mean 44.19 / std 18.25（非常量→真实影像非占位）；上库水面 rgb[21,35,24] 暗（水体/植被）localStd24.8，下库 rgb[60,69,50]、山地 std1.76、平地 std3.46，空间结构真实 | verify/review-probe.json |
| 3 | render/hero.png | 1600×1000；luma std 19.27、非背景像素 45.1%（非空白、有起伏） | render/hero.png |
| 4 | viewer 实际无头打开 | 页面错误 0 / 外部请求 0 / 失败请求 0；drawCalls=1、triangles=528,374、vertices=266,233、style=satellite；本机请求恰 6 个（index.html,bundle.js,dem.json,manifest.json,dem.f32,satellite.jpg） | verify/review-probe.json、verify/render-review-viewer-satellite.png |
| 5 | 切换海拔分带+等高线后截图 | 1600×1000；luma std 47.16、非背景 45.5%（着色/等高线切换生效且非空白） | verify/render-review-viewer.png |

## 3. 用户目标逐项核对

| 用户目标 | 判定 | 证据 |
|---|---|---|
| 真实覆盖蒲石河上/下水库及周边，非通用山体 | PASS | AOI bounds 与公开蒲石河位置一致；模型最高点 708.2m 位于 AOI 内山体(124.6949,40.4035)非角落；上库水面 382m / 下库坝 59m→水头 323m，与公开 392/66m（差<1%）自洽；OpenTopoData SRTM90 独立取值 Δ13/8/29m（见 §5） |
| 视觉与交互接近 Aira 核心效果 | PASS | 真实 Sentinel-2 卫星贴图 3D 地形、轨道旋转/缩放、四着色（卫星/自然/海拔分带/单色）、等高线 25/50/100、zScale 0.2–3.6 滑杆；11 项 UI 测试通过、实开 0 错误 |
| 可导出 | PASS | 四格式齐备：GLB(+内嵌贴图)/GLB-palettes/STL/OBJ+MTL/3MF；t4 已证四格式几何一致、3MF mimetype stored 首项、CRC 全过 |
| 独立目录交付 | PASS | 全部位于 geo-relief-pushihe/，git 显示整目录 untracked，未改动仓库既有文件 |
| 调研结论（Aira 拆解） | PASS | research/aira-teardown.md 结构完整（§0 结论…§10 证据索引，含 §4 bundle 证据、§7 许可、§9 风险）；references.md 40 条实测链接 |

## 4. 文档诚实性检查

| 检查项 | 判定 | 证据 |
|---|---|---|
| 30m DEM / 10m 影像上限标注 | PASS | README §8 明示 GLO-30 30m DSM 含植被建筑、Sentinel-2 10m 单景 2024-08-27；data/README §6.1 明示像元 ≈19.97×24.95m |
| 与 Aira 差距如实列出 | PASS | README §9 差异表；未夸大“等同 Aira” |
| 数据许可与署名 | PASS | README §8、data/README §3、viewer credits、manifest attribution 一致：DEM © DLR/Airbus under COPERNICUS；影像 Contains modified Copernicus Sentinel data 2024；EOX(CC BY-NC-SA 非商用) 明确排除 |
| 非目标/限制声明 | PASS | README §8/§10、index.html 副标“仅供可视化，非工程测量/施工/安全鉴定” |
| 无夸大/伪造证据 | PASS | bytes+sha256 与 manifest 一致、构建可重现；外部高程独立佐证真实；未见占位/合成痕迹 |

## 5. 独立外部高程佐证（OpenTopoData SRTM90m，免 key）

| 点 | 经纬度 | 模型/dem(m) | 外部 SRTM90(m) | 差值 |
|---|---|---|---|---|
| 上库水面 | 40.4205,124.69972 | 382 | 369 | 13 |
| 下库坝 | 40.40454,124.65255 | 59 | 51 | 8 |
| 最高点 | 40.403465,124.694907 | 708 | 679 | 29 |

说明：SRTM90m 为 90m 粗分辨率、且为 DTM（去植被），对峰值系统性偏低、对水面/谷地偏低，差值 8–29m 在合理范围；三点趋势与量级一致，佐证为真实蒲石河地形而非通用/合成山体。

## 6. 完整性 / 合规检查

- 离线：viewer 实开外部请求 0、pageErrors 0、失败请求 0；本实现 scripts+viewer 无 CDN、无 API key/token；acquire-data 仅用免 key 公开源（Copernicus S3 / earth-search STAC / sentinel-cogs）。PASS
- 越界改动：git 仅新增 geo-relief-pushihe/，未改仓库既有文件。PASS
- 低级卫生（low，不阻塞）：research/_raw/（3.2MB）保留第三方调研取证——含 Aira 公共天地图 tk、maptiler 占位 secret、EOX 非商用小样，且未被 .gitignore。data/README 已声明其属“调研取证、不得进入 out/或交付物”。建议交付/提交前将 research/_raw 从用户可见交付物中排除并加 .gitignore、对 Aira 公共 token 做脱敏。见 findings F1。

## 7. 残余风险 / 非目标

- 本会话无视觉模型：未做人工目视判读，视觉结论基于像素统计 + 外部高程佐证；建议交付前用 image-capable 模型或人工抽查 render/ 6 张与 viewer 截图（残云/接缝）。
- 数据精度上限：30m DSM（含植被/建筑）、10m 影像单景 2024-08-27；不可用于工程设计/施工/安全鉴定（README 已声明）。
- 与 Aira 的属性差异属功能取舍而非缺陷（见 §8）。

## 8. 与 Aira 的 3 条实际差距与可接受性

1) **材质/着色分类**：Aira 前端用 Web Worker k-means(k=4, iter=10) 把卫星图分四类材质并分离水/陡坡/平地；本项目为卫星贴图 + 高程/坡度调色板（hillshade/8 分带/单色），无 k-means 分类与水体独立材质。**可接受**：真实卫星贴图 + 可交互/可切换着色已满足“类似效果”的核心目标；k-means 属视觉增强，非必需，可列为后续增强项。
2) **AOI 交互选择**：Aira 支持网页框选任意区域/地名搜索/轨迹路点生成；本项目为固定蒲石河 AOI（改 aoi.geojson 后重跑 acquire 可扩展）。**可接受**：用户目标锁定蒲石河单一站点，固定 AOI 精确满足需求，通用化属非目标。
3) **导出/底座细节**：Aira 有服务端 SSE 进度、词元计费、底座 offset 8/7mm、磁铁孔/注记文字/海拔区间/比例尺/指南针等印刷增值；本项目本地同步生成、7mm 平板底座、无磁铁孔/注记文字，四格式（3MF/STL/OBJ/GLB）齐全。**可接受**：导出能力等价且离线更易复现；缺失项属可选印刷增值，不影响“可导出”目标。

## 9. 证据路径

- verify/review-probe.mjs、verify/review-probe.json、verify/review-probe.log（本评审探针与原始输出）
- verify/render-review-viewer.png（海拔分带+等高线）、verify/render-review-viewer-satellite.png（卫星 hero）
- render/hero.png 等 6 张；out/geo-relief-pushihe.glb 等 7 产物；out/terrain-manifest.json
- README.md、data/README.md、viewer/index.html、research/aira-teardown.md、research/references.md
- 上游：verify/report.md、verify/independent-report.json（t4 独立验证）

## 10. findings（仅 1 条 low，不阻塞 pass）

- F1 [low] research/_raw/ 未被 .gitignore 且含第三方 bundle/token/EOX 非商用小样；建议交付前排除并脱敏。requiredFix：向 .gitignore 添加 research/_raw/ 并在交付说明中声明其为内部取证、不随交付物分发。文件：geo-relief-pushihe/research/_raw/。

**最终 verdict：PASS**