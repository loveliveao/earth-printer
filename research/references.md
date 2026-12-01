# 参考链接（references）

> 配套文档：[aira-teardown.md](aira-teardown.md)。所有链接均为 2026-11-30 实测可访问（除特别注明"需登录/需 key"）。

## 1. 调研对象 Aira

| 链接 | 说明 |
|---|---|
| <https://aira.realoptima.cn/> | Aira 主站（Vite+React SPA，"臻一智云旗下地形AI助手"） |
| <https://aira.realoptima.cn/assets/e-B6FMjIzi.js> | 前端主 bundle（2,464,038 B），API 端点/参数/导出逻辑全部在此 |
| <https://aira.realoptima.cn/assets/a-DWFAKx9n.css> | 样式（配色、字体 HarmonyOS Sans SC） |
| <https://aira.realoptima.cn/api/health> | 健康检查（只读） |
| <https://cloudless.eox.at/documentation/license> | EOxCloudless 许可摘要（非商用 CC BY-NC-SA 4.0 / 商用需 EOX 许可） |

注：Aira 的 `/api/export/model`、`/api/usage/*`、`/api/auth/*` 需登录，本任务未调用。

## 2. 地形数据（DEM）

| 链接 | 说明 |
|---|---|
| <https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N40_00_E124_00_DEM/Copernicus_DSM_COG_10_N40_00_E124_00_DEM.tif> | **主选**：Copernicus GLO-30 COG，覆盖 40–41N/124–125E，48,416,238 B，3600×3600，30 m |
| <https://registry.opendata.aws/copernicus-dem/> | AWS Open Data 上的 Copernicus DEM 说明（免费开放、需署名） |
| <https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM> | Copernicus DEM 官方集合与许可说明 |
| <https://portal.opentopography.org/> | OpenTopography（Aira 的 DEM 实际来源；API 需 key） |
| <https://api.opentopodata.org/v1/srtm30m?locations=40.4205,124.6997> | 免 key 点高程（SRTM 30 m，1 req/s） |
| <https://api.open-elevation.com/api/v1/lookup?locations=40.4205,124.6997> | 免 key 点高程（SRTM） |
| <https://www.eorc.jaxa.jp/ALOS/en/dataset/aw3d30/aw3d30_e.htm> | ALOS AW3D30（备选，需注册） |

## 3. 卫星影像

| 链接 | 说明 |
|---|---|
| <https://tiles.maps.eox.at/wmts/1.0.0/WMTSCapabilities.xml> | EOX WMTS 能力文档（s2cloudless-2017…2025、terrain、overlay 图层清单） |
| <https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2020_3857/default/g/14/6178/13866.jpg> | 任务书指定的 2020 层实测：z14/6178/13866 → 200 image/jpeg **4783 B**（z16/24714/55466 → 2839 B），256×256 |
| <https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg> | 最新 2025 层模板（同服务；z14 同位置约 5694 B），可替代 2020 层 |
| <https://cloudless.eox.at/> | EOxCloudless 产品站（含付费/商业许可入口） |
| <https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items?bbox=124.60,40.37,124.74,40.45&limit=3> | **主选影像的检索入口**（匿名 STAC，Sentinel-2 L2A） |
| <https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/51/T/XE/2026/11/S2A_51TXE_20261110_1_L2A/TCI.tif> | Sentinel-2 真彩 COG 样本（10 m，183.9 MB，免 key） |
| <https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L2A.html> | Sentinel-2 L2A 数据说明（Copernicus 开放许可） |
| <https://www.tianditu.gov.cn/> | 天地图（备选，需 tk 密钥；CGCS2000 坐标系） |
| <https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer> | Esri World Imagery（仅预览；服务目录对脚本返回 403，须在浏览器内引用，ToS 限制离线/衍生分发） |

## 4. 矢量与地名

| 链接 | 说明 |
|---|---|
| <https://overpass-api.de/api/interpreter> | Overpass API（裸 GET 返回 406 属正常，POST 查询须带 User-Agent） |
| <https://api.openstreetmap.org/api/0.6/way/956430431/full.json> | 上水库水面（way 956430431） |
| <https://api.openstreetmap.org/api/0.6/way/956430432/full.json> | 上库坝（way 956430432） |
| <https://api.openstreetmap.org/api/0.6/way/672451672/full.json> | 下库坝（way 672451672） |
| <https://api.openstreetmap.org/api/0.6/way/672450878/full.json> | 下游坝/堰（way 672450878） |
| <https://api.openstreetmap.org/api/0.6/way/274898018/full.json> | 蒲石河电站隧道（way 274898018） |
| <https://www.openstreetmap.org/copyright> | ODbL 署名要求 |

## 5. 蒲石河电站公开资料

| 链接 | 说明 |
|---|---|
| <https://zh.wikipedia.org/wiki/中华人民共和国抽水蓄能电站列表> | 中文维基「抽水蓄能电站列表」：蒲石河行给出 120 万千瓦、4 台×30 万、18.6 亿度、额定水头 308 m、上库坝高 78.5 m、下库 34.1 m、库容 1351/2905 万 m³ |
| <https://en.wikipedia.org/wiki/Pushihe_Pumped_Storage_Power_Station> | 英文维基：站坐标 40.42096 N, 124.68359 E；坝型重力坝、2009 年建成 |
| <https://www.mee.gov.cn/gkml/sthjbgw/spwj1/201405/t20140521_275390.htm> | 生态环境部验收意见（上/下库位置、库容、生态流量、投资） |
| <http://www.chinawater.com.cn/newscenter/df/ln/201112/t20111231_208677.html> | 中国水利报：上库面板堆石坝 76.5 m / 392 m；下库重力坝 34.1 m / 66 m；距丹东约 40 km |
| <https://baike.baidu.com/item/%E8%92%B2%E7%9F%B3%E6%B2%B3%E6%8A%BD%E6%B0%B4%E8%93%84%E8%83%BD%E7%94%B5%E7%AB%99> | 百度百科：机组（ALSTOM 4×300 MW 可逆混流式）、投产年份（反爬，需浏览器打开，curl 返回 403） |

## 6. 复刻用技术栈

| 链接 | 说明 |
|---|---|
| <https://threejs.org/docs/> | three.js 文档 |
| <https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/jsm/exporters/GLTFExporter.js> | GLB 导出器（已验证存在） |
| <https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/jsm/exporters/STLExporter.js> | STL 导出器（已验证存在） |
| <https://github.com/3MFConsortium/spec_core> | 3MF Core Specification（自研 3MF 导出依据） |
| <https://github.com/google/draco> / <https://github.com/zeux/meshoptimizer> | GLB 网格压缩（可选） |
| <https://gdal.org/> | GDAL：DEM/影像重投影与裁剪（若环境可用） |
| <https://cdn.jsdelivr.net/npm/three@latest/> | 仅作参考；**离线交付必须本地 vendored，不用 CDN** |
