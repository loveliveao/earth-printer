# 蒲石河四色地形 3MF —— 多色地形开源项目调研与上游选型

> 任务：t1（研究员 / print-researcher）。目标：为辽宁蒲石河抽水蓄能地形选出一个可复用的开源上游，做到 **水体/山体(地形)/建筑物为可单独选中、并可分别指定耗材的独立部件**，避免重复造轮子。
> 本文所有"实测"结论均在本机 (python 3.13.5 / node 24 / 无 go、无 gdal) 实际跑出，产物见文末附件清单。

---

## 1. 结论（TL;DR）

**推荐上游：`satprint`（github.com/suchanek/satprint，BSD-3-Clause）。**

- 它是唯一在本机**真跑通**、且直接产出"一个 3MF 里 land / water / buildings / roads(/border) 各自是独立 part、并带 Bambu AMS 耗材槽位映射"的工具；CLI 优先、依赖轻（纯 pip wheel，无需 GDAL/Go）。
- 已在 **蒲石河 AOI 本体** 上生成四色 3MF（水库水面 6% 成功着色，水/山/路分部件），并在威尼斯样例上验证 land+water+buildings 三色同 3MF，全部 watertight。
- 需要少量改造点（见 §5）即可完全满足"水体/山体/建筑分别指定耗材"的目标，主要是：**(a) 让 `--bbox` 流程支持注入本地高精 DEM；(b) 处理 >40 km² 时 buildings/roads 的面积上限；(c) 核对蒲石河下库水体在 OSM/OpenFreeMap 的标注**。

**备选：`MapToMesh` 能力最强**（每个颜色一个 watertight part、Bambu/Orca 槽位预分配已做好），但**仅 Web 应用无 CLI**、且许可证是 **PolyForm Noncommercial**（软件本身不可商用），更适合作为"水密分件策略"的参照实现，而非本项目直接嵌入。

**`topo-shadow-box` 实测不满足需求**：能编译（Go 1.27.4）能运行，但其 3MF 导出器**实际只输出单个 `Terrain` 网格，不写 basematerials / 不给 part 上色 / 不写 model_settings.config**（源码 `go/internal/exporters/threemf.go` 的 `buildModelXML` 完全忽略 `MeshExport.Color`），README 宣称的"multi-material 3MF"在 CLI 产物里没有落地。要拿它做四色需重写导出器，等于二次开发。

**`terrology`**：uv-only（本机无 uv），输出是"按面逐面上色"而非"每色一个 watertight 实体"，建筑与地形共用同一材质，最不符合"独立可选中部件"要求；仅作备选参考。

---

## 2. 候选对比表

| 维度 | **satprint** | MapToMesh | topo-shadow-box | terrology |
|---|---|---|---|---|
| 许可证 | **BSD-3-Clause**（宽松，可商用/可改） | **PolyForm Noncommercial 1.0.0**（软件非商用；但"生成的模型/打印件可商用/可卖"，附加许可明确） | **MIT**（宽松） | **Apache-2.0**（宽松） |
| 语言/运行方式 | Python ≥3.12,<3.14；**CLI**（也可 `serve` Web） | Python 3.11+；**仅 Web 应用** `python run.py`（无 CLI，无头需打 HTTP API） | **Go**（MCP 服务 + 一次性 CLI） | Python；**uv** 管理（`uv tool install`），也有 Web |
| 本机依赖可装性 | ✅ **实测装通**：pip 装 satprint 0.5.2（numpy/pillow/requests/shapely/mapbox-vector-tile/fastapi 等；GeoTIFF 可选 rasterio）。无系统 GDAL/Go 需求 | ✅ **实测装通**：pip 装齐 requirements（rasterio 1.5.2 自带 GDAL 3.12.2 wheel、laspy 2.7.0、scipy 1.18 等，**无需系统 GDAL**）。首次启动另下载 NRCan LiDAR 索引 ~230MB | ✅ **实测装通并编译**：下载 Go 1.27.4 工具链，`go build ./cmd/topo-shadow-box` 成功；Release v1.5.0 仅源码包，无预编译二进制 | ⚠️ **未实测**：项目强制 uv（本机无）；依赖重（geopandas/manifold3d/osmnx/overturemaps/rasterio/trimesh/matplotlib/…)但均有 manylinux wheel，理论上可 pip 等价安装 |
| 自定义 DEM | ✅ `--file x.tif/.tiff/.png`（PNG/TIFF/GeoTIFF，GeoTIFF 需 rasterio extra）。⚠️ **但 `--file` 模式禁用 `--3mf/--buildings/--roads`**（见 §5 改造点 a） | ✅ 丰富：LiDAR 点云 / 各国 0.25–10m DEM / 全球 Copernicus 30m；可"仅高程模型"模式 | ✅ AWS Terrain-RGB（全球） | ✅ `--dem glo30/srtm/aw3d30`（默认 GLO-30 免 key） |
| 自定义 bbox / 区域 | ✅ `--bbox S W N E` | ✅ 地图绘制矩形/圆/六边形 | ✅ `--north/--south/--east/--west` 或 `--lat/--lon/--radius` 或 `--gpx` | ✅ `--area geojson` / `--radius` / 两点矩形 / `--route gpx` |
| OSM 水体 | ✅ OpenFreeMap `water` 图层（ocean/sea/lake/river/pond/reservoir/basin/dock），水库可着色（实测蒲石河上库 water=6.09%） | ✅ 湖泊/海/港/河/溪，水面平坦微凹、岸线干净 | ⚠️ README 宣称有 water，但**实测产物未含水体几何**（见 §4.3） | ✅ 水体按 face 上色 |
| OSM 建筑 | ✅ `--buildings`（OpenFreeMap 矢量瓦片，Overpass 兜底），限制 ≤40 km² | ✅ 建筑 footprint（含 LiDAR 建筑高度） | ⚠️ 宣称有 buildings，实测产物未含 | ✅ osmnx/overture 建筑 |
| 是否输出"可单独选中部件"的 3MF | ✅ **每个颜色一个独立 `<part>`**（父 object 下 `components`），真实可单独选中 | ✅ **每色一个 watertight part**（最规范） | ❌ 实测为**单个 `Terrain` 网格**，无分件 | ❌ 按 face 逐面上色，非独立实体 |
| 拓竹 AMS 耗材槽位映射 | ✅ `Metadata/model_settings.config` 里 `part→extruder=1..N`（按颜色首次使用顺序编号，同色共用耗材） | ✅ 打开即映射到槽位 1..N（Bambu/Orca 预分配） | ❌ 无任何 extruder/color 元数据 | ⚠️ 3MF 用 Bambu 逐面颜色元数据，建筑与地形同材质，可能弹"自定义预设"对话框 |
| **本机实测结论** | **✅ 跑通（蒲石河 + 威尼斯），推荐** | 未跑（Web-only，装齐依赖已证可行） | ✅ 编译并运行，但产物单色不达标 | 未跑（无 uv，契合度低） |

---

## 3. 项目速览（能力与关键事实）

### 3.1 satprint（首选）
- PyPI 包 `satprint==0.5.2`，`python -m satprint.cli build ...`；也提供 `satprint serve`（FastAPI Web）。
- 高程：AWS Terrain Tiles（SRTM/ASTER/GMTED，免 key，缓存 `~/.cache/satprint/tiles`）；建筑/道路/水体：OpenFreeMap 矢量瓦片（OSM 周更）+ Overpass 兜底；影像 Esri。
- 颜色定义 `satprint/water.py: PART_COLORS`：`land #8A9A5B / water #2F6FB3 / buildings #E8E8E8 / roads #4A4A4A / border #8A9A5B`；`WATER_SKIN_MM=0.6`（水体只做顶层 0.6mm 薄皮，底层沿用 land，减少换料）。
- 3MF 写入器 `satprint/mesh.py: write_3mf`（关键逻辑，供下游了解映射）：
  - `filament = {color: i+1 for i,c in enumerate(dict.fromkeys(part_color))}` → **按颜色首次出现顺序编号 1,2,3…，同色共用一根耗材**；
  - 每个颜色 `<object id=i+2>`，父 object 用 `<components>` 聚合 → slicer 打开是"一个对象多个 part"；
  - `Metadata/model_settings.config` 写 `part id=N subtype=normal_part` + `metadata extruder=N`；空网格 part 会被丢弃，**后续颜色整体前移**。
- CLI 关键参数：`--bbox S W N E` / `--file PNG|TIFF|GeoTIFF` / `--synthetic`；`--resolution 32-1024`、`--width mm`、`--base mm`、`--exaggeration/--relief`、`--smoothing`、`--frame W`、`--3mf PATH`、`--plate {256,180}`（Bambu A1/P1/X1=256 vs A1 mini=180）、`--buildings`、`--roads`、`--bridges`、`--building-source {openfreemap|overpass|overture}`、`--preview`（输出山体阴影 PNG）。
- 限制：`buildings.py: MAX_BUILDING_AREA_KM2 = 40.0`（建筑/道路/桥 面积上限 40 km²，Overpass 响应体积原因）。

### 3.2 MapToMesh（能力最强备选）
- 一款 Web 应用：地图上画框 → 生成。**每色一个 watertight part，Bambu Studio / OrcaSlicer 打开即映射槽位 1..N**，PrusaSlicer 按 part 名（如 `Water`）分挤出机。
- 高程按区域自动挑最优：加拿大/US/法/瑞士/波兰/斯洛文尼亚的 LiDAR 点云 → 各国 0.25–10m DEM → 全球 Copernicus 30m；可"仅高程模型"。
- 输出：一个 3MF（每色一 watertight part）+ 每色 STL 打包 + 缩略图 + Web 预览。
- 依赖：`requirements.txt` = numpy/scipy/laspy[lazrs]/pyproj/requests/pyshp/fastapi/uvicorn/pydantic/psutil/**rasterio**；首次启动下载 NRCan LiDAR 索引 ~230MB。
- 许可：PolyForm Noncommercial 1.0.0 + 附加许可——**软件仅限非商用**，"**生成的模型和打印件可商用/可卖**"（第三方数据署名仍需遵守）。属 source-available，非 OSI 开源。

### 3.3 topo-shadow-box
- Go 1.25 模块；MCP 服务（Claude/Codex 插件）+ 一次性 CLI。CLI 参数：`--north/south/east/west` 或 `--lat/--lon/--radius` 或 `--gpx`；`--width/--vertical-scale/--base-height/--shape/--resolution/--features roads,water,buildings/--color-*`；`--output x.3mf|.scad|.svg`。
- 高程 AWS Terrain-RGB；OSM 叠置 road/water/building。
- **实测缺陷**（见 §4.3）：3MF 导出器 `go/internal/exporters/threemf.go: buildModelXML` 只把各 mesh 写成并列 `<object>`（各自 build item），**完全不写 `<basematerials>`、不设 pid/pindex、不写 model_settings/extruder，`collectMeshes` 采集到的 `Color` 字段被丢弃**。⇒ 产物在 Bambu 中默认单色，需手工逐对象指定耗材，且不是"一个对象的多个 part"。

### 3.4 terrology
- uv-only；`terrology "地点" --radius 500` / `--area geojson` / `--route gpx` / `--dem glo30|srtm|aw3d30` / `--colors N`。
- 输出 `terrain.stl` + 每色 surface patch STL（水/公园/道路薄片）+ `model.obj/.mtl` + `model.3mf`（Bambu 逐面颜色元数据）。
- 本质是"**逐面上色**"：建筑与地形共用 terrain 材质，不存在"每色独立实体"，且 3MF 可能触发 Bambu "自定义预设"对话框（CLAUDE.md 自述）。

---

## 4. 本机实测记录（可复现）

### 4.0 环境引导（无 pip 的机器上如何装 satprint）
本机 `/usr/bin/python3` 无 pip/ensurepip/venv。做法（全部落在 `print/research/_env/`，不污染系统）：

```bash
cd geo-relief-pushihe/print/research/_env
curl -fsSL https://bootstrap.pypa.io/get-pip.py -o get-pip.py
python3 get-pip.py --target py                     # 得到 pip 26.x 于 _env/py
python3 -m pip install --target site satprint==0.5.2
# 运行时前缀：
export HOME=_env/home TMPDIR=_env/tmp XDG_CACHE_HOME=_env/home/.cache
export PYTHONPATH=_env/py:_env/site
python3 -m satprint.cli build ...
```
> 说明：`HOME`/`TMPDIR` 指向 `_env` 内是因为系统 HOME 只读、`/tmp` 非持久；satprint 缓存写 `~/.cache/satprint`。

### 4.1 satprint — 蒲石河上库（真实 AOI，四色 3MF）✅
```bash
python3 -m satprint.cli build --bbox 40.405 124.685 40.432 124.715 \
  --width 150 --resolution 256 --exaggeration 1.5 \
  --buildings --roads --frame 5 \
  --3mf satprint-sample/pushihe-upper-4color.3mf \
  --preview satprint-sample/pushihe-upper-hillshade.png \
  -o satprint-sample/pushihe-upper.stl
```
实测输出（stdout 统计）：`min_elev 153.6 m / max_elev 678.4 m`，`buildings=0`，`roads=2`，`water_fraction=0.0609`，`triangles=172978`，`watertight: true`。
产物 `pushihe-upper-4color.3mf`（3.49 MB）解析：
- basematerials：`land #8A9A5B / water #2F6FB3 / roads #4A4A4A / border #8A9A5B`
- model_settings：`land→extruder 1 / water→2 / roads→3 / border→1`（border 与 land 共用 1 号耗材）
- ⇒ **直接满足"水/山/路 独立可选中 + 分别指定耗材"**。

### 4.2 satprint — 威尼斯能力样例（land+water+buildings 三色同 3MF）✅
```bash
python3 -m satprint.cli build --bbox 45.4300 12.3200 45.4460 12.3430 \
  --width 150 --resolution 256 --exaggeration 1.2 --buildings --frame 5 \
  --3mf satprint-sample/venice-4part-demo.3mf --preview satprint-sample/venice-hillshade.png -o satprint-sample/venice.stl
```
统计：`buildings=3536`，`water_fraction=0.2599`，`watertight: true`。解析：basematerials `land/water/buildings/border`，extruder `land1 / water2 / buildings3 / border1`。
> 证明 **land+water+buildings 三种部件同处一个 3MF 且各占独立耗材槽**。

### 4.3 topo-shadow-box — 编译 + 运行（但产物单色）✅(编译) / ❌(多色)
```bash
# 装 Go 工具链（Release 无二进制，只能源码编译）
curl -fsSL https://go.dev/dl/go1.27.4.linux-amd64.tar.gz | tar -C _env/go --strip-components=1 -xz
cd _src/topo-shadow-box/go && _env/go/bin/go build -o _env/topo-shadow-box ./cmd/topo-shadow-box   # BUILD_OK
# 蒲石河上库 + 威尼斯各跑一次
_env/topo-shadow-box -north 40.432 -south 40.405 -east 124.715 -west 124.685 \
  -width 150 -resolution 200 -vertical-scale 1.5 -base-height 4 \
  -features roads,water,buildings -o toposhadowbox-sample/pushihe-upper-tsb.3mf
```
两次运行均 8 秒完成、退出码 0；但解析 3MF：`FILES=[Content_Types.xml,_rels/.rels,3D/3dmodel.model]`，`basematerials=0, color=0, components=0`，只有 1 个 `object name="Terrain"`、1 个 build item。**即无论蒲石河还是威尼斯（OSM 要素极密），产物都是单色 Terrain、无分件、无耗材映射。** 源码证实（`threemf.go` 从不使用 `MeshExport.Color`；`collectMeshes` 也没取到任何 `FeatureMeshes`，说明 CLI 路径未把 OSM 要素 mesh 纳入导出）。

### 4.4 MapToMesh — 依赖可装性验证（未跑生成）✅
```bash
python3 -m pip install --target _env/mtm-site -r _src/MapToMesh/requirements.txt
PYTHONPATH=_env/mtm-site python3 -c "import rasterio,laspy; print(rasterio.__version__, rasterio.__gdal_version__, laspy.__version__)"
# → rasterio 1.5.2  GDAL 3.12.2  laspy 2.7.0   (全 wheel，无需系统 GDAL)
```
依赖全部装通；真正的门槛是"Web-only + PolyForm Noncommercial"，非依赖。

---

## 5. 推荐上游与改造点（面向蒲石河四色 3MF）

**选定 satprint 作为上游**，理由：许可证最宽松(BSD-3)、CLI 优先便于流水线、依赖最轻、且**已直接产出"每色独立 part + AMS 槽位映射"的 3MF**（目标核心诉求已满足）。改造点按优先级：

- **改造点 a（高，DEM 保真）**：satprint 目前 `--file` 本地 DEM 与 `--bbox` OSM 要素互斥（`cli.py`：`--glb/--buildings/--roads/--3mf 需要 --bbox`）。若要用蒲石河本地高精 DEM（如既有 GLO-30）同时拿到水/建筑分件，需给 `_build()` 增加"`--file` + `--bbox` 同时给定"的分支：`hm = load_heightmap_file(...)` 后 `hm.bbox = BBox(*args.bbox)`，让后续 buildings/roads/water 的要素抓取走 bbox。否则纯 `--bbox` 走 AWS Terrarium（≈SRTM 30m），对山区等高线够用但对精细地形略糙。
- **改造点 b（高，面积上限）**：`MAX_BUILDING_AREA_KM2=40`。完整 AOI 124.635–124.735E / 40.378–40.444N ≈ **62 km² > 40**，会被拒。对策：①切成 ≤40 km² 的子块分别出水/建筑再拼；②或核心区 124.643–124.712/40.383–40.432 ≈ **31.8 km²** 直接可跑；③或按需调高该常量（注意 Overpass 限流）。
- **改造点 c（中，水体验证）**：上库水库实测 water=6.09% 正常着色；但**下库 bbox 实测 water_fraction=0.0**（`pushihe-lower-4color.3mf`，仅 land/roads）。需核对下库（OSM way 672451672 一带）在 OpenFreeMap 的 `water` 图层是否被标为 reservoir/lake；若缺失，走 `--building-source overpass` 或直接用 OSM 水体多边形补一块，确保"下库水体"也是独立 part。
- **改造点 d（中，建筑）**：蒲石河为山区、上库 bbox 实测 `buildings=0`（抽水蓄能电站/厂房可能未被 OSM 标注）。若要"建筑物"为独立可选中部件，需补 OSM/Overture 建筑，或在 AOI 内手工补厂房/坝体轮廓后再 `--buildings`。
- **改造点 e（低，AMS 固定槽）**：satprint 按"颜色首次出现顺序"分配 extruder，空 part 会使其后颜色前移（如无水的块 buildings 会掉到 2 号槽）。下游若需固定 `1 land / 2 water / 3 buildings / 4 roads`，应读取 `model_settings.config` 的 `extruder` 值而非假设槽号；或保证四色几何都存在。
- **改造点 f（低，机型）**：用 `--plate 256`（A1/P1/X1）或 `--plate 180`（A1 mini）匹配实际打印床。
- **改造点 g（可选策略参照）**：若将来要更极致的 watertight 分件质量，可参考 MapToMesh 的"每色独立 watertight part + 槽位预分配"实现思路（但注意其非商用许可，仅借鉴算法，不复制其代码）。

---

## 6. 风险与数据许可

- **高程精度**：satprint 默认 AWS Terrarium（SRTM/ASTER/GMTED，30–90m）。蒲石河落差 153–678m 表现正常；若要更高保真需改造点 a 注入本地 DEM。
- **OSM 覆盖稀疏**：山区水库周边建筑/道路稀疏（上库实测 buildings=0、roads=2；下库 water=0）。"独立水体/建筑部件"能否成立取决于 OSM 是否有该要素，缺则需补数据（改造点 c/d）。
- **面积上限 40 km²**（改造点 b）。
- **数据许可/署名**：satprint 自身 BSD-3（可商用可改）；生成数据来自 **OSM © OpenStreetMap contributors (ODbL)**、AWS Terrain Tiles、OpenFreeMap、Esri 影像 —— 对外分发/售卖打印件时需保留归属声明（satprint 会把 attribution 写进 3MF 的 `Copyright` 元数据）。MapToMesh 的 FABDEM 30m 为 CC BY-NC-SA（非商用），若走 MapToMesh 需避开。
- **3MF 槽位动态**：见改造点 e，下游解析务必以 `model_settings.config` 为准。

---

## 7. 附件清单（均在 `geo-relief-pushihe/print/research/`）

**satprint 实测样例 `satprint-sample/`**
- `pushihe-upper-4color.3mf` (3.49MB) —— **蒲石河上库四色 3MF**（land/water/roads/border，槽 1/2/3/1），watertight
- `pushihe-upper.stl` / `pushihe-upper-hillshade.png` —— 同模型 STL 与山体阴影截图
- `venice-4part-demo.3mf` (5.05MB) —— land/water/buildings 三色同 3MF 能力样例
- `venice.stl` / `venice-hillshade.png`
- `changdian-buildings-4color.3mf` —— 长甸镇样例，证明 buildings 独立 part（buildings=19）
- `pushihe-lower-4color.3mf` —— 下库样例（water=0，用于暴露"下库水体缺失"问题）
- 各自对应 `.stl` / `-hillshade.png`

**topo-shadow-box 实测样例 `toposhadowbox-sample/`**
- `pushihe-upper-tsb.3mf`、`venice-tsb.3mf` —— 均为**单色 Terrain**（用以证明其 3MF 不满足多色分件）

**源码与原始资料**
- `_src/{satprint,MapToMesh,topo-shadow-box,terrology}/` —— 四个仓库 `git clone --depth 1` 源码（含 `satprint/satprint/mesh.py: write_3mf`、`topo-shadow-box/go/internal/exporters/threemf.go` 等关键文件）
- `_raw/*.README.md` —— 四个项目 README 原文
- `_env/` —— 本机隔离环境（pip/satprint 安装、Go 工具链、MapToMesh 依赖验证），约 0.5–1 GB，可清理

---

## 8. 一句话给下游

> 用 **satprint** 起步最快：`satprint build --bbox <蒲石河> --3mf out.3mf --buildings --roads --frame 5` 直接得到"水/山/路独立可选中、各占 AMS 槽位"的 3MF；随后按改造点 a–f 处理本地 DEM、40 km² 上限、下库水体与建筑补齐，即可交付蒲石河四色 3MF。
