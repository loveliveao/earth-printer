# 蒲石河 3D 地形 · 独立验证报告（qa-reviewer）

- 生成时间：2026-11-30T03:34:19.115Z
- 验证者：qa-reviewer（独立复跑，不依赖实现者自评）
- 总体结论：**PASS**（15/15 项通过）
- 环境：Node v24.22.3 · Chromium /usr/local/bin/chromium-docker · linux

## 复现命令
```bash
cd geo-relief-pushihe && rm -rf out && node scripts/build-terrain.mjs   # 干净重建
cd geo-relief-pushihe && node scripts/verify-outputs.mjs
cd geo-relief-pushihe && node verify/independent-check.mjs
```

## 逐项结论
| # | 检查项 | 结果 | 证据 |
|---|---|---|---|
| A1 | 干净 out/ 复跑 build-terrain.mjs 成功，产物清单完整 | PASS | build exit=0 用时=137s；产物 8/8 存在且非空 |
| A2 | out/ 各产物字节数与 sha256 与 manifest 一致 | PASS | 7 个文件逐一校验 bytes+sha256 全部一致 |
| B1 | GLB magic/版本/chunk 结构 + accessor 边界 + POSITION 无 NaN/Inf | PASS | glTF2.0；chunks=2；顶点=266233 三角形=528374；POSITION accessor min/max 与实测一致=true；NaN=0；maxIndex=266232<266233 |
| B2 | GLB 内嵌贴图（JPEG）存在 | PASS | images=1 mime=image/jpeg bufferView字节=293001 |
| B3 | palettes GLB 含 COLOR_0 顶点色且值域∈[0,1] | PASS | COLOR_0 值域 [0.06498, 0.901434]，顶点 266233 |
| C1 | STL 二进制结构：84+50n 字节一致、无 NaN/Inf | PASS | 三角形=528374；期望字节=26418784 实际=26418784；NaN=0；bbox(min)=-75,-7,-64.57 bbox(max)=75,13.52,64.57（mm） |
| D1 | OBJ v/vt/vn/f 计数一致、面索引在 [1,v] 内、无 NaN | PASS | v=266233 vt=266233 vn=266233 f=528374；索引范围 [1,266233]，越界/坏面=0 NaN=0 |
| D2 | OBJ 引用 MTL 与贴图文件存在 | PASS | mtllib=geo-relief-pushihe.mtl(存在=true) map_Kd(MTL内)=textures/geo-relief-pushihe-satellite.jpg(存在=true) |
| E1 | 3MF 合法 OPC zip（CRC 全过、mimetype stored 首项、四件套齐全） | PASS | entries=4 [mimetype, [Content_Types].xml, _rels/.rels, 3D/3dmodel.model]；CRC全部通过=true；mimetype首项stored=true；缺失=无 |
| E2 | 3MF 3D/3dmodel.model 可解析（XML 结构、unit、顶点/三角形计数） | PASS | unit=millimeter；vertex=266233 triangle=528374；XML良构=true |
| F1 | 四格式几何一致：GLB↔STL(×1000) bbox、三角形/顶点数四格式一致 | PASS | 三角形: GLB=528374 STL=528374 3MF=528374 OBJ=528374；顶点: GLB=266233 OBJ=266233 3MF=266233；GLB↔STL bbox 最大偏差=2.98e-6 mm |
| G1 | ≥5 个独立采样点高程：COG 重采样 vs dem.f32 vs 模型，均在声明容差内 | PASS | 8 点；max\|dem-COG\|=0.000011m(≤1) max\|model-dem\|=0.641837m(≤15) max\|model-COG\|=0.641826m(≤18)；GLB→经纬度反算节点误差=5.64e-9° |
| H1 | 模型 bbox 反算经纬度 = dem bounds，且完整覆盖 aoi.geojson | PASS | 模型bbox=[124.6225,40.369722,124.7475,40.452222]，dem.bounds=[124.6225,40.369722222,124.7475,40.452222222]，偏差=2.48e-9°；AOI bbox=[124.635,40.378,124.735,40.444] 覆盖=true |
| I1 | headless 打开 viewer：无 JS 错误、无失败/外部请求、canvas 有绘制 | PASS | 页面错误=0；本机请求=6；外部请求=0；失败请求=0；HTTP>=400=0；drawCalls=1 triangles=528374 |
| I2 | viewer 截图非空白（尺寸 + 亮度方差 + 非背景像素比例） | PASS | render-independent-main.png: 1600×1000 lumaStd=19.271771 非背景像素=45.1%；render-independent-elevation.png: 1600×1000 lumaStd=47.164705 非背景=45.5% |

## 1) 干净重建与产物清单
- `rm -rf out && node scripts/build-terrain.mjs` → exit=0，耗时 ≈ 137 s。
- 构建日志证据：`verify/build-rebuild.log`。
- 产物：
| 文件 | 字节 | MiB |
|---|---|---|
| out/geo-relief-pushihe.glb | 15154992 | 14.45 |
| out/geo-relief-pushihe-palettes.glb | 18056644 | 17.22 |
| out/geo-relief-pushihe.stl | 26418784 | 25.19 |
| out/geo-relief-pushihe.obj | 53036200 | 50.58 |
| out/geo-relief-pushihe.mtl | 200 | 0.00 |
| out/geo-relief-pushihe.3mf | 6154069 | 5.87 |
| out/textures/geo-relief-pushihe-satellite.jpg | 293001 | 0.28 |
| out/terrain-manifest.json | 5094 | 0.00 |

## 2) 四格式结构
- GLB：顶点 266,233，三角形 528,374，bbox(min)=-0.075,-0.007,-0.0646 m，bbox(max)=0.075,0.0135,0.0646 m（glTF 米制）。
- STL：三角形 528,374，字节 26418784，bbox(mm) min=-75,-7,-64.57 max=75,13.52,64.57，NaN=0。
- OBJ：v=266233 / vt=266233 / vn=266233 / f=528374，索引 [1,266233]，坏面=0，NaN=0。
- 3MF：4 个 entry（mimetype, [Content_Types].xml, _rels/.rels, 3D/3dmodel.model），CRC 全部通过=true，mimetype stored 首项=true，unit=millimeter，vertex=266233 triangle=528374。
- 四格式几何一致：三角形数 GLB=528374/STL=528374/3MF=528374/OBJ=528374；GLB↔STL(×1000) bbox 最大偏差 2.98e-6 mm。

## 3) 地理高程独立校验（源 COG 重采样 vs dem.f32 vs 模型）
容差依据：dem.f32 系源 Copernicus COG 窗口直接裁剪（同为 Float32、同栅格），故 dem↔COG 理论≈0（容 1 m 供 float32/双线性舍入）；模型为 512 节点 Catmull-Rom 双三次重采样（节点间距≈23.6 m）后再双线性取值，相对源 30 m 网格存在平滑偏差，容 15 m；model↔COG 容 18 m。
| 采样点 | 经度 | 纬度 | COG(m) | dem.f32(m) | 模型(m) | dem-COG | model-dem | model-COG | 判定 |
|---|---|---|---|---|---|---|---|---|---|
| 上库水面 (OSM 956430431) | 124.69972 | 40.4205 | 382 | 382 | 381.999996 | 0 | -0.000004 | -0.000004 | PASS |
| 上库主坝 (OSM 956430432) | 124.70349 | 40.41931 | 385.267817 | 385.267814 | 385.329243 | -0.000002 | 0.061428 | 0.061426 | PASS |
| 下库坝 (OSM 672451672) | 124.65255 | 40.40454 | 59 | 59 | 59 | 0 | 0 | 0 | PASS |
| 下游堰/小孤山 (OSM 672450878) | 124.65093 | 40.38866 | 33 | 33 | 33.016894 | 0 | 0.016894 | 0.016894 | PASS |
| 蒲石河河谷 (OSM 60757790) | 124.65232 | 40.43499 | 59.5 | 59.5 | 59.5 | 0 | 0 | 0 | PASS |
| 最高点（dem.f32 argmax） | 124.694861 | 40.403472 | 708.21447 | 708.214479 | 707.81213 | 0.000009 | -0.402349 | -0.40234 | PASS |
| 西南边界附近 | 124.6235 | 40.3705 | 255.856522 | 255.856512 | 256.498349 | -0.000011 | 0.641837 | 0.641826 | PASS |
| 东北边界附近 | 124.7465 | 40.4514 | 211.372976 | 211.372968 | 210.975737 | -0.000008 | -0.397231 | -0.397239 | PASS |

- 最大偏差：|dem-COG|=0.000011 m，|model-dem|=0.641837 m，|model-COG|=0.641826 m。
- 源 COG：`data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif`（原始像素经双线性重采样，未使用实现者中间值）。

## 4) 模型 bbox / AOI 一致性
- 模型反算 bbox=[124.6225, 40.369722, 124.7475, 40.452222]（W,S,E,N）。
- dem.bounds=[124.6225, 40.369722222, 124.7475, 40.452222222]，偏差 2.48e-9°。
- aoi.geojson 多边形 bbox=[124.635, 40.378, 124.735, 40.444]，被模型完整覆盖=true（模型含 12.5% 外扩）。

## 5) 离线查看器渲染
- headless Chromium(/usr/local/bin/chromium-docker)，视口 1600×1000，请求拦截只放行本机/data/blob。
- 页面错误=0，外部请求=0，失败请求=0，HTTP≥400=0，drawCalls=1，triangles=528374。
- 截图 `verify/render-independent-main.png`（已生成 1600×1000 lumaStd=19.271771 非背景=45.1%）。
- 证据 JSON：`verify/render-independent.json`、`verify/independent-report.json`。

## 残余风险
- **精度上限**：Copernicus GLO-30 为 DSM（含植被/建筑），30 m 网格、垂直 RMSE <4 m；Sentinel-2 贴图 10 m/px 且为 2024-08-27 单景。不可用于工程设计/测量。
- **高程比对**为点采样（8 点），未做全网格逐像素差；局部陡坎/山顶可能在采样点之外仍有双三次平滑误差。
- **未做人工目视判读**：本环境视觉判定基于像素亮度方差与非背景比例，未由人眼确认贴图残云/色偏与画面语义。
- **离线证明**基于请求拦截 + 0 外部请求；viewer 依赖本地 bundle.js（esbuild 打包 three），若 three 版本升级需重新打包核对。
- 3MF/STL 为可视化+打印用途；本次独立脚本仅做结构+计数+bbox，未重复实现者的 STL 流形/欧拉全量拓扑验证。
- 渲染使用 SwiftShader 软渲染，真实 GPU 色彩可能略有差异。

## 证据路径
- `verify/build-rebuild.log` — 干净重建日志与耗时
- `verify/independent-report.json` — 全部检查机器可读结果
- `verify/render-independent.json` — 渲染请求/错误/像素统计
- `verify/render-independent-main.png` / `verify/render-independent-elevation.png` — 截图
- `out/terrain-manifest.json` — 产物清单与 georeference
- `data/source/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif` — 高程独立源

