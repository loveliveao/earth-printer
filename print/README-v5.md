# 净版三色 v5（2026-12-01）— 补回下水库坝下游河道（两级平水）· 去底部黑块

本版针对“v4 去黑后下水库坝下游河道消失”与“底部那块黑色暂不保留”的反馈重做；旧 v1 / -fine / smooth-v2 / v3 / v4 文件全部保留、未覆盖。

1. **补回下水库坝下游蒲石河主河道（蓝色水体 `#2F76B5`）**：从 Sentinel-2 `NDWI > 0.05` 提取下水库坝以南穿过西侧弯道、经下游坝流向东南边界的真实河道并纳入水体层。
2. **两级平水（方案 B，全模型共四级水平水面）**：
   - 上水库：**382.0 m**（`z = 19.6527 mm`）
   - 下水库（下水库坝以北）：**59.0 m**（`z = 8.0424 mm`）
   - 中游河段（下水库坝 ～ 下游坝）：**39.43 m**（`z = 7.3390 mm`）
   - 下游河段（下游坝以南 ～ 南边界）：**32.16 m**（`z = 7.0776 mm`）
   - 所有 **23,642 个蓝色水体三角形**逐面 z 跨度均为 **0.0 mm**，严格水平。
3. **去除底部黑块与黑色外框**：底部 `<60 m` 黑区与模型侧壁/底板统一改用深灰 `#4E545A`，与山体一致；整模改为干净的 **三色 AMS**（深灰 / 浅灰 / 蓝），减少换料次数，无冗余空色槽。
4. **三座坝与无道路沿用 v4**：保留真实平面比例三座平顶坝（下游坝顶高程按中游水位 + 12 m = `51.43 m` 居中衔接两级河段），全模型无道路与附属小建筑。

## 1. 文件与 SHA-256

| 文件 | 说明 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| [../out/geo-relief-pushihe-v5.3mf](../out/geo-relief-pushihe-v5.3mf) | **Bambu 优先**：单顶层对象、每三角三色，Aira 同款颜色通道 | 3,559,170 B | `a2ad865f0bb71df547651849f41eda9dd5b31a53cf9b3e81d0bfe6fa44fe1481` |
| [../out/geo-relief-pushihe-v5-parts.3mf](../out/geo-relief-pushihe-v5-parts.3mf) | 备选：Terrain / Dams 两个顶层对象 | 3,559,345 B | `121e2f9bb3447a97c3fb2bcfedfbe851496976aae9941a5c4e241b0840b93d69` |
| [../out/geo-relief-pushihe-v5-preview.png](../out/geo-relief-pushihe-v5-preview.png) | 斜视 3D + 俯视预览 | — | — |
| [../out/geo-relief-pushihe-v4-vs-v5.png](../out/geo-relief-pushihe-v4-vs-v5.png) | v4 / v5 左右对照 | — | — |
| [build-report-v5.json](build-report-v5.json) | 构建参数、分色统计、四级水面与坝体明细 | — | — |
| [verify-report-v5.json](verify-report-v5.json) | 独立校验，**69 项全部 PASS** | — | — |
| [scripts/build-v5.py](scripts/build-v5.py) | 本版构建脚本 | — | — |
| [scripts/verify-v5.py](scripts/verify-v5.py) | 本版独立校验脚本 | — | — |

> 构建脚本每次核对 `print/data/original-out.sha256` 及 v4 主输出基线，`protected_unchanged=true`。

## 2. 颜色槽位（Bambu AMS 1–3）

| 槽位 | 颜色 | 内容 | 顶面占比 |
| ---: | --- | --- | ---: |
| 1 | 深灰 `#4E545A` | `<450 m` 山体 + 1 格水平护岸 + 侧壁/底座（已去底部黑块） | **81.2778%**（241,278） |
| 2 | 浅灰 `#C9CDD1` | `≥450 m` 高海拔山体 + 三座坝体 | **10.7581%**（31,936 + 44 坝体） |
| 3 | 蓝 `#2F76B5` | 四级水平水面（上库 382.0 / 下库 59.0 / 中游 39.43 / 下游 32.16 m） | **7.9641%**（23,642） |

3MF 仍为 Aira 同款结构：仅 `[Content_Types].xml`、`_rels/.rels`、`3D/3dmodel.model` 三个 ZIP 条目；`basematerials` 与 `m:colorgroup` 三色一致；object `pid="2"`；每个三角形显式写 `p1/p2/p3`；无父 assembly、无 `Metadata/model_settings.config`。

## 3. 导入 Bambu Studio

1. **File → Open** 选 `out/geo-relief-pushihe-v5.3mf`。
2. 若弹出 **Standard 3mf Import color**：点 **Append**，不要点 **Color match**。
3. 打开后为单对象三色，槽位 1–3 分别对应深灰、浅灰、蓝。需单独选坝体时用 `geo-relief-pushihe-v5-parts.3mf`。

## 4. 关键几何与坝体

- 尺寸：**150.0 × 139.89265 × 31.331 mm**，7 mm 底座，256×256 mm 打印板居中，0.376 mm/格。
- 单文件 **301,526 三角形 / 150,771 顶点**；parts：Terrain 301,482 + Dams 44；闭合 2-流形，`bad_edges=0`。

| 坝 | OSM | 平面缩放 | 坝顶高程 | 说明 |
| --- | --- | ---: | ---: | --- |
| 下水库主坝 | `way/672451672` | 1.0（332.2 m） | **70.1 m** | 公开值覆盖，衔接下库 59.0 m 与中游 39.43 m |
| 上水库坝 | `way/956430432` | 1.0（710.8 m） | **394.0 m** | 上库水面 382.0 + 12 m |
| 下游坝/溢流堰 | `way/672450878` | 1.0（167.7 m） | **51.43 m** | 中游水位 39.43 + 12 m，衔接中游 39.43 m 与下游 32.16 m |

## 5. 复现与校验

```bash
cd /workspace/VibeCoding/geo-relief
PYTHONPATH=print/.deps:print/research/_env/site HOME=$PWD/.home TMPDIR=$PWD/.tmp python3 print/scripts/build-v5.py
PYTHONPATH=print/.deps:print/research/_env/site python3 print/scripts/verify-v5.py
# 期望：{"verdict": "PASS", "total": 69, "failed": 0}
python3 print/scripts/package-v5.py
```
