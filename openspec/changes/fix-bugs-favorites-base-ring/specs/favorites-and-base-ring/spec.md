# Spec Delta

## Purpose

为网页端提供基于浏览器本地存储的常用地点收藏夹管理能力，并新增支持矩形、圆形与六边形的底座外围信息圈，允许用户在前端实时调节参数与预览经纬度、比例尺、正南朝向及自定义铭文，同时导出保持闭环 2-流形的多格式 3D 模型。

## ADDED Requirements

### Requirement: 浏览器本地存储地址收藏管理
前端 MUST 使用 `localStorage`（键名 `georelief.favorites.v1`）持久化用户收藏的地点，支持添加当前选区、页面刷新后恢复展示、点击一键切换选区以及删除收藏项。

#### Scenario: 添加、刷新保留、应用与删除收藏地址
- **WHEN** 用户将当前选区（如 `124.679, 42.1419`）保存至收藏夹、刷新页面后点击该收藏项，并随后删除该收藏项再次刷新页面
- **THEN** 收藏列表在首次刷新后 SHALL 完整保留名称、中心点、边界、形状与跨度并可一键恢复至地图与参数面板；删除并再次刷新后该条记录 SHALL 不再存在，且遇到损坏 JSON 时 `loadFavorites()` MUST 安全返回空列表而不报错

### Requirement: 底座外围信息圈参数化配置与前端实时 3D 预览
系统 MUST 在 `PreviewOptions` 与 `ExportRequest` 中提供向后兼容的 `baseRing` 可选配置，前端导出面板 SHALL 提供开关、宽度（`6–24 mm`）、高度（`2–15 mm`）、文字浮雕/刻字高度（`0.3–1.5 mm`）、工艺样式（`raised` / `engraved` / `flat`）、信息项开关（经纬度、比例尺、正南朝向）、自定义铭文（最多 24 字符）及环体/文字颜色控件，且 3D 视口 MUST 即时刷新预览效果。

#### Scenario: 开关及实时调整外围信息圈参数与切换底座形状
- **WHEN** 用户开启 `添加外围信息圈`，分别切换底座形状（`rect` / `rect43` / `circle` / `hexagon`）、切换工艺样式（`raised` / `engraved` / `flat`）、调整宽度/高度/浮雕深度、开关信息项或输入自定义铭文
- **THEN** 3D 视口 SHALL 即时重新生成对应形状的外围领圈、隐藏原有 `pedestalLip` 避免碰撞，并通过高分辨率纹理、凹凸贴图及实体 3D 正南箭头实时呈现所有选中信息且不产生 WebGL 错误

### Requirement: 底座外围信息圈闭环 2-流形多格式导出与打印规格汇总
后端 `engine.py` 与 `base_ring.py` MUST 按与前端一致的坐标系和图形排版规则（矩形四边、圆形切线弧排、六边形平直斜边与正南安全徽章）生成闭环 2-流形外围信息圈几何，并在前端导出面板提供物理尺寸、比例尺、活跃耗材色数与校验状态的汇总卡片。

#### Scenario: 全形状与全工艺多格式导出流形不变量验证
- **WHEN** 启用 `baseRing` 对 `rect`、`circle`、`hexagon` 分别以 `raised`、`engraved`、`flat` 工艺导出 `3mf`、`stl`、`glb` 与 `glb-satellite`
- **THEN** 导出网格外包盒 SHALL 遵循统一垂直领圈宽度 `widthMm` 的边界盒不变量：`rect` 与 `circle` 在 X/Y 两方向均 SHALL 向外扩展 `2 * widthMm`；尖顶朝上（pointy-top）的正六边形 SHALL 在 X（对边距，flat-to-flat）方向向外扩展 `2 * widthMm`，在 Y（顶点距，tip-to-tip）方向向外扩展 `4 * widthMm / sqrt(3)`；全部网格 MUST 满足 `check_manifold(faces) == (0, 0)`（零开放边与零非流形边），`3mf` MUST 包含有效的 `<basematerials>` 与 `<m:colorgroup>` 多色定义，且未开启 `baseRing` 时默认行为与既有接口保持完全兼容
