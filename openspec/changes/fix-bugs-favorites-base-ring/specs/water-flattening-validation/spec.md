# Spec Delta

## Purpose

准确识别高差较大的蓄水型水库与湖泊（如清原抽水蓄能电站上水库），确保在预览与多格式 3D 导出中整个水体着色覆盖区均被严格压平为水平面，并在生成后执行可量化的水体水平校验向前端展示。

## ADDED Requirements

### Requirement: 蓄水型水库与湖泊的形态学及光谱识别
水体提取管线 MUST 同时结合 NDWI 光谱强度、地形坡度、形态学内切半宽、紧凑度与贯通窄河排除规则识别 `"flat"` 静水体，确保 DEM 蓄水前存在明显谷坡高差的水库不再被误判为 `"river"`。

#### Scenario: 清原抽水蓄能电站上水库区域（124.679, 42.1419, 6.8 km）识别
- **WHEN** 系统对 `124.679, 42.1419`（跨度 `6.8 km`）执行 NDWI 水体提取
- **THEN** 上、下水库连通分量 SHALL 被分类为 `kind = "flat"` 并填补内部 `<= 25` 像素 Steep-Wall 空洞，且 `compute_flat_level_m` SHALL 计算出符合库岸/坝顶高程的 `level_m`，同时窄长贯通的普通河流仍保持 `"river"` 分类

#### Scenario: OSM 水体标签与名称优先级判别
- **WHEN** OSM 要素名称或标签同时包含水库关键字与河流关键字（例如 `"蒲石河水库"` 或 `water=reservoir`）
- **THEN** `_water_kind` MUST 优先判定为 `"flat"` 并在传入 DEM 时填充 `level_m`

### Requirement: 预览与导出水体支持域严格水平压平
系统 MUST 在网格生成及预览载荷构建阶段将每个 `"flat"` 水体的全部着色支持域（含平滑轮廓 `phi >= 0` 扩展区）压平至对应 `level_m`，并在面片分割全流程中追踪面片所属水体 ID，保证导出三角形与浏览器预览水体均呈现严格水平且按水体着色。

#### Scenario: 清原上水库生成 3D 预览与导出 3MF 模型
- **WHEN** 系统为 `124.679, 42.1419`（跨度 `6.8 km`）生成预览数据或导出 `3mf` / `stl` / `glb` 模型
- **THEN** 预览 DEM 中的 `"flat"` 水体区域像素高程偏差 SHALL 不超过 `0.05 m`；导出模型中所有属于 `"flat"` 水体的表面三角形均 MUST 涂为水体色槽且任意单面及同水体整体 Z 轴跨度均不超过 `0.02 mm`

### Requirement: 生成后水体水平校验与状态展示
后端在完成预览构建或实体网格生成（裁剪之后、底座圈附加之前）后 MUST 执行 `validate_water_flatness` 校验，并将结构化校验结果回传至前端视口与导出面板。

#### Scenario: 模型包含至少一个水平水体时的校验反馈
- **WHEN** 生成的预览或导出任务包含 `"flat"` 水体且所有 `"flat"` 水体三角形与整体 Z 跨度均满足 `<= tolerance_mm`（默认 `0.02 mm`）
- **THEN** 返回的 `waterValidation` MUST 包含 `checked: true`、`passed: true`、`flatWaterCount >= 1`、`maxTriZSpanMm <= 0.02` 与 `maxBodyZSpanMm <= 0.02`，前端视口与导出面板 SHALL 显示 `"水面水平校验通过"`（未通过时显示 `"水面未完全水平"`）
