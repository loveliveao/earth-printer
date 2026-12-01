# 蒲石河四色地形 · 精细版 -fine 交付说明

日期：2026-12-01。本版按反馈修正三点，旧文件全部保留、哈希未变。

| 反馈 | 修正 |
| --- | --- |
| 山体交界有马赛克 | DEM 200×187 → **400×373**（148,428 格，0.376 mm/格，接近 0.4 mm 喷嘴） |
| 大坝坝体过高 | 三座坝改 **平顶坝**，坝顶只略高于最近水面，不再用 `地面最高点 + 20 m × 8` |
| 隧道出口偏大突兀 | 隧道口建筑 6 m/×3 → **4 m/×1.5**；开关站 5 m/×3 → **3 m/×1.5** |

## 推荐文件

| 文件 | 用途 | 大小 | SHA-256 |
| --- | --- | --- | --- |
| `geo-relief-pushihe-4color-bambu-aira-single-fine.3mf` | **Bambu Studio 优先**：单顶层对象、每三角四色 | 7,169,984 B | `1bb3b832dee44c0357248f7e7bc179280cecdc6ea13514989be86b30004ab11d` |
| `geo-relief-pushihe-4color-bambu-aira-parts-fine.3mf` | 备选：Terrain / Water / Buildings / Roads 4 个顶层对象 | 7,166,205 B | `41677d0b6ee48a8f636837d9f85e1c9016bb049eb936d4a7a6ca30432395d757` |
| `geo-relief-pushihe-4color-bwgb-fine.3mf` | 六 part + `model_settings` 原始结构，供检查或非 Bambu 切片器 | 7,002,041 B | `1c8da09a5da84b689009f2d41ae02ea81bef4f67151167d84d310bbab20b841d` |
| `geo-relief-pushihe-4color-bwgb-bambu-fine.3mf` | 六 part + `m:colorgroup` 中间文件 | 7,007,298 B | `d9db467a81c3fbf3c618c278792f957eaedfe67f9d0577b8bebab41e15679183` |
| `stl-4color-bwgb-fine/` | 每色独立 STL（6 个，仅检查/单独切片） | — | — |
| `geo-relief-pushihe-4color-bwgb-fine-preview.png` | 精细版预览 | 922 KB | — |
| `geo-relief-pushihe-fine-comparison.png` | 修改前/后预览对照（200×187 vs 400×373） | — | — |

## Bambu Studio 导入

1. File → Open，选择 `...-aira-single-fine.3mf`。
2. 若弹出 **Standard 3mf Import color**，Quick set 点 **Append**，不要点 **Color match**（Color match 会把文件颜色映射到当前耗材，单耗材时四色会塌缩成同色）。
3. 打开后应看到黑 / 灰 / 白 / 蓝四色；四色来自每三角 `p1/p2/p3` + `m:colorgroup`，不是贴图。

## 模型数据

- 尺寸：**150.0 × 139.893 × 31.331 mm**；板中心 (128,128)，256×256 板可用。
- 三角：**694,052**；水密体积：**310,344.429 mm³**；六个 part 全部 watertight。
- 色彩语义：低山 `#1A1A1A` / 中山 `#8A9096` / 高山 `#F2F2F2` / 水体 `#2F76B5`；建筑与高山同色，道路与低山同色（仍可按 part 单独换耗材）。
- 标高：上库水面 382.7 m / 坝顶 394.7 m；下库水面 59.0 m / 坝顶 71.0 m；下游坝顶 117.26 m（周边 1.42 km 内无水，采用坝址局部最高地面 +12 m）。

## 校验

`print/verify-report-bwgb-fine.json`：单位、六 part、四色、每 part 三角/水密/体积、尺寸、板中心、原四格式与 v1 3MF 未变、五构筑物、水体 10,289 格，全部 PASS。`print/verify-report-bambu-aira-fine.json`：两个 Aira 文件结构/颜色/几何 PASS。

> 已知限制：本机无 Bambu Studio 可执行文件，颜色为源码逻辑 + 静态结构校验 + 上一版用户实机确认；本版几何改动未改变颜色结构。正式打印前仍建议在 Bambu Studio 里切片预览薄壁与擦拭塔。
