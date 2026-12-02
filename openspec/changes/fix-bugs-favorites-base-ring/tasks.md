# Tasks

## 1. M0 — 规范工作流初始化（前置门禁）

- [x] 1.1 在 `/workspace/geo-relief` 初始化 `openspec`（`@fission-ai/openspec@2.2.0`）与 `onespec`（`@kafka0102/onespec@0.2.7`）项目脚手架
- [x] 1.2 编写 `openspec/changes/fix-bugs-favorites-base-ring/` 下的 `proposal.md`、`design.md`、`tasks.md` 与 3 份能力规范 `specs/*/spec.md`
- [x] 1.3 通过 `openspec validate` 与 `onespec doctor` 检查，并在任何业务代码修改前完成首笔规范提交（`chore(workflow): initialize openspec and onespec change specs`）

## 2. M1 — 后端水体修复、水平校验、反地理编码与底座信息圈导出

- [ ] 2.1 在 `server/data_fetcher.py` 抽取 `compute_flat_level_m`，修复 NDWI 陡坡水库规则、空洞填充与形态学 `"flat"` 判别；修复 OSM `_water_kind` 水库关键字优先序与 `level_m` 填充；新增带 4s 超时与 7 天缓存的 `reverse_geocode`
- [ ] 2.2 在 `server/engine.py` 实现平滑支持域 `flat_support` 严格压平、全路径 `face_body_ids` 追踪与顶点 Z 锁定，在 `extrude_closed_solid` 后执行 `validate_water_flatness`，并支持附加 `baseRing` 几何及 `glb-satellite` 多材质侧面/底座渲染
- [ ] 2.3 新增 `server/base_ring.py`，实现 `rect`/`circle`/`hexagon` 外围环带、奇偶孔洞文字轮廓提取（含圆形弧排与六边形斜边排版）、`raised`/`engraved`/`flat` 三种 2-流形实体生成及南向箭头/比例尺图元
- [ ] 2.4 在 `server/app.py` 新增 `GET /api/reverse-geocode`、`BaseRingRequest` 可选参数接入、预览 DEM 水体同步压平与 `waterValidation` 字段返回，优化 `_sanitize_title` 下划线折叠
- [ ] 2.5 在 `server/tests/test_api.py` 补充清原水库压平与校验测试、外围信息圈形状×工艺×格式流形矩阵测试、反地理编码与标题清洗测试，确保全部后端测试通过

## 3. M2 — 前端修复、本地收藏、智能坐标解析与底座信息圈预览

- [ ] 3.1 更新 `web/src/types.ts`、`web/src/api.ts` 与 `web/src/geo.ts`：新增 `BaseRingOptions`、`WaterValidation`、`formatCoordinateName`、`parseCoordinateInput`、`reverseGeocode`
- [ ] 3.2 新增 `web/src/favorites.ts` 实现 `georelief.favorites.v1` 持久化读取/校验/增删逻辑
- [ ] 3.3 更新 `web/src/App.tsx`：引入 `namedAnchorRef` 与 `resetExportJob()`、接入反地理编码与默认 `baseRing` 配置、修正顶部 GitHub 链接为 `https://github.com/loveliveao/geo-relief`
- [ ] 3.4 更新 `web/src/three/TerrainEngine.ts` 与 `web/src/styles.css`：相机逆矩阵正北投影 + 最短路径连续角度解缠，移除 `.compass-dial` 过渡动画；实现实时 3D 底座信息圈网格、高 DPI 纹理/凹凸贴图与 3D 正南箭头
- [ ] 3.5 更新 `web/src/components/SelectionPanel.tsx`、`TerrainViewport.tsx` 与 `ExportPanel.tsx`：智能坐标解析跳转、经纬度草稿防误跳保护、在线地点编辑、收藏夹 UI、水体水平校验徽标、底座外围信息圈控制面板及打印规格/耗材汇总卡

## 4. M3 — 文档更新、构建打包、E2E 实测验收与公开仓库发布

- [ ] 4.1 编写 `docs/aira-video-analysis.md` 记录 `BV1vWJv6GENP` 可借鉴设计分析与后续建议清单，更新 `README.md`、`docs/project-handoff.md`、`data/README.md` 中遗留路径引用
- [ ] 4.2 编写 `verify/e2e_webapp.mjs`，运行前端 `tsc --noEmit` 与 `npm run build`，启动 `server/run.sh` 完成浏览器端到端全项实测（地点命名、收藏持久化、指南针跨零连续性、清原水体水平与 3MF 验证、底座信息圈预览与 3MF 流形验证）
- [ ] 4.3 核对仓库卫生与 `/workspace/VibeCoding/geo-relief` 清理状态，替换 `origin` 远端为公开 GitHub 仓库 `loveliveao/geo-relief` 并推送全部提交
