# 净版三色 v6（2026-12-01）— 等值线精准切面去锯齿防抖

本版在 v5（补回下水库坝下游河道两级平水 + 去底部黑块）基础上，针对“颜色交界锯齿防抖、在保留地形细节前提下让过渡更平滑”做几何级重做；旧 v1–v5 文件全部保留、未覆盖。

## 为什么 v5 有锯齿、v6 如何彻底消除？

- **v5 根因**：规则矩形网格（`400×373`）上每个三角形只能沿 `0° / 45° / 90°` 网格边着色，任何斜向等高线或弯曲河岸必然产生阶梯状锯齿。
- **v6 方案（精确 Marching-Triangles 等值线切面 + 共形侧壁细分）**：
  1. **网格加密至 `480×448`（`0.313 mm/格`）**：步距细于 `0.4 mm` 喷嘴，完整保留 10 m Sentinel-2 岸线与山脊地形细节。
  2. **水岸等值线切面（共切 `4,214` 个边界三角）**：对 4 个水体分别构造平滑连续符号场（水库 `sigma=1.6`，河道 `sigma=1.3`），沿 `phi=0` 精确切割边界三角并锁死水面顶点高程；**所有 38,202 个蓝色水体三角逐面 z 跨度均为 `0.0 mm`**，岸线摆脱 `0°/45°/90°` 阶梯，呈自然顺滑曲线。
  3. **450 m 山体分界等值线切面（共切 `3,246` 个边界三角）**：仅对分色标量场做去抖平滑（`sigma=2.5`，去除 `<15` 格的微小噪点孤岛），沿精确 `450 m` 等高线切割深灰/浅灰三角；新切分顶点 `z` 按原三角面精确线性插值，**3D 山体起伏细节 0 损失**。
  4. **共形侧壁细分**：任何被切到模型外边缘的侧壁三角同步细分，保证全模型严格闭合 2-流形（`bad_edges=0`）、一致外法向（`bad_half_edges=0`）、无退化零面积面。

## 1. 文件与 SHA-256

| 文件 | 说明 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| [../out/geo-relief-pushihe-v6.3mf](../out/geo-relief-pushihe-v6.3mf) | **Bambu 优先**：单顶层对象、每三角三色，Aira 同款颜色通道 | 5,323,177 B | `196302f93bc5b5349b9b42e8880a1bf88a9f1042fc3c29702309713d5823213f` |
| [../out/geo-relief-pushihe-v6-parts.3mf](../out/geo-relief-pushihe-v6-parts.3mf) | 备选：Terrain / Dams 两个顶层对象 | 5,323,282 B | `132396c34eb85e58fb52fce7f66ee7801799d8dd1594e0eda55faf579f8a332d` |
| [../out/geo-relief-pushihe-v6-preview.png](../out/geo-relief-pushihe-v6-preview.png) | 真实 3MF 网格斜视 + 俯视预览 | — | — |
| [../out/geo-relief-pushihe-v5-vs-v6-zoom.png](../out/geo-relief-pushihe-v5-vs-v6-zoom.png) | 真实 3MF 网格 4× 局部放大对照（v5 vs v6 去锯齿效果） | — | — |
| [build-report-v6.json](build-report-v6.json) | 构建参数、切面统计、面积占比、四级水面与坝体明细 | — | — |
| [verify-report-v6.json](verify-report-v6.json) | 独立校验报告（闭合流形 + 法向一致 + 自由角度边界校验） | — | — |
| [scripts/build-v6.py](scripts/build-v6.py) | 本版构建脚本 | — | — |
| [scripts/verify-v6.py](scripts/verify-v6.py) | 本版独立校验脚本 | — | — |

## 2. 颜色槽位（Bambu AMS 1–3）与四级平水

| 槽位 | 颜色 | 内容 | 顶面投影面积占比 |
| ---: | --- | --- | ---: |
| 1 | 深灰 `#4E545A` | `<450 m` 山体 + 平滑护岸 + 侧壁/底座 | **81.38%** |
| 2 | 浅灰 `#C9CDD1` | `≥450 m` 平滑等高线山峰 + 三座坝体 | **10.68%** |
| 3 | 蓝 `#2F76B5` | 四级严格水平水面（上库 382.0 / 下库 59.0 / 中游 39.38 / 下游 32.10 m） | **7.94%** |

导入 Bambu Studio：**File → Open** 选 `out/geo-relief-pushihe-v6.3mf`，弹出 **Standard 3mf Import color** 点 **Append**（不要点 Color match）。

## 3. 复现与校验

```bash
cd /workspace/VibeCoding/geo-relief
PYTHONPATH=print/.deps:print/research/_env/site HOME=$PWD/.home TMPDIR=$PWD/.tmp python3 print/scripts/build-v6.py
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/verify-v6.py
python3 print/scripts/package-v6.py
```
