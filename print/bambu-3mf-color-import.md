# Bambu Studio 第三方 3MF 颜色导入：排障记录与可复用规范

> **状态（2026-12-01）**：用户已在 Bambu Studio 中实际导入 `out/geo-relief-pushihe-4color-bambu-aira-single.3mf`，确认黑/灰/白/蓝四色正常显示。本文件把从“导入无颜色”到最终成功的根因、操作步骤和可复用检查清单固定下来，供后续生成类似 3MF 时直接套用。
>
> 本文件是 [README-bambu-aira.md](README-bambu-aira.md) 的“复盘 + 规范”版；后者保留为本次修复包的原始交付说明。

## 0. 先给结论

Bambu Studio 对**第三方 3MF** 的颜色导入，不是“只要 XML 里有颜色就能显示”。同时满足下面三条，才稳定：

1. **几何结构**：颜色对象必须是**顶层独立 mesh object**，不要在顶层再用一个父 assembly object 通过 `<components>` 引用子对象；也不要依赖 satprint 那种 `Metadata/model_settings.config` 槽位文件。
2. **颜色通道**：写 `m:colorgroup`，并让**每个三角形**都带 `p1/p2/p3`；object 的 `pid` 指向该 color group。`basematerials` 可以同时保留，供标准 3MF 查看器使用，但它不是 Bambu 唯一入口。
3. **导入操作**：弹出 **“Standard 3mf Import color”** 时，Quick set 选 **Append**，不要选 **Color match**。Append 会把文件里的颜色作为新耗材加入；Color match 会把文件颜色匹配到当前已有耗材，当前只有默认 1 个耗材时四色会全映射成同一种，看起来就是“没有颜色”。

只做 XML 静态检查很容易误判为“文件没问题”；必须结合 Bambu 的实际导入路径判断。这次就是静态检查通过、实机仍无颜色，最后靠结构改造 + Append 才解决。

## 1. 这次遇到的三个问题

### 1.1 旧 satprint 四色文件：有 part 和 `model_settings.config`，但 Bambu 不显色

旧文件：`out/geo-relief-pushihe-4color.3mf`

- 4 个顶层对象 `land / water / buildings / roads`，颜色写在 `basematerials`；
- 另有 `Metadata/model_settings.config`，记录 Bambu 的 part → extruder 1/2/3/4 映射；
- 但颜色只是对象级 `pid/pindex`，没有 `m:colorgroup` 的逐三角颜色数据；
- Bambu 第三方导入分支不会把 `model_settings.config` 当作颜色来源，最终看不到四色。

**结论**：`model_settings.config` 是 Bambu 自家工程文件的一部分，不是第三方 3MF 的通用颜色通道；不能只靠它。

### 1.2 第一次补丁：加了 `m:colorgroup`，仍然没有颜色

补丁文件：`out/geo-relief-pushihe-4color-bwgb-bambu.3mf`

- 已有 `xmlns:m`、`m:colorgroup id=9`、6 个 part 的 `pid=9` 和逐三角 `p1`；
- 但顶层仍是**父 assembly object id=8**，通过 `<components>` 引用 6 个子对象；
- 还保留 `Metadata/model_settings.config`。

Bambu 的标准 3MF 颜色路径只遍历 model 顶层对象里的 `is_model_part` volume；父 assembly + component 的结构会让颜色/体积映射走偏。**所以“补了 color group”仍不等于“Bambu 能读到每个 part 的颜色”。**

### 1.3 导入弹窗的 Color match 会造成“假性无颜色”

即使文件本身完全正确，如果导入时点 **Color match**，而当前工程里只有默认一个耗材，Bambu 会把文件里的黑/灰/白/蓝全部匹配到同一个耗材，视觉上就是单色。正确做法是点 **Append**，让文件颜色变成 4 个新耗材。

## 2. 最终可用结构（Aira 同款）

成功文件：`out/geo-relief-pushihe-4color-bambu-aira-single.3mf`

ZIP 只保留 3 个标准条目：

```text
[Content_Types].xml
_rels/.rels
3D/3dmodel.model
```

`3D/3dmodel.model` 的关键结构：

```xml
<model unit="millimeter" xml:lang="en-US"
       xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
       xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <resources>
    <basematerials id="1">
      <base name="Terrain_Low"  displaycolor="#1A1A1AFF"/>
      <base name="Terrain_Mid"  displaycolor="#8A9096FF"/>
      <base name="Terrain_High" displaycolor="#F2F2F2FF"/>
      <base name="Water"        displaycolor="#2F76B5FF"/>
    </basematerials>
    <m:colorgroup id="2">
      <m:color color="#1A1A1AFF"/>
      <m:color color="#8A9096FF"/>
      <m:color color="#F2F2F2FF"/>
      <m:color color="#2F76B5FF"/>
    </m:colorgroup>
    <object id="3" type="model" name="Terrain" pid="2">
      <mesh>
        <vertices>...</vertices>
        <triangles>
          <triangle v1="0" v2="1" v3="2" p1="1" p2="1" p3="1"/>
          ...
        </triangles>
      </mesh>
    </object>
  </resources>
  <build>
    <item objectid="3" transform="1 0 0 0 1 0 0 0 1 53.0000 58.0537 0"/>
  </build>
</model>
```

要点：

- 只有一个顶层 `Terrain` object，没有父 assembly、没有 `<components>`、没有 `Metadata/model_settings.config`；
- `pid="2"` 指向 `m:colorgroup id="2"`；
- 每个 triangle 的 `p1/p2/p3` 都显式写出，取值 0–3；
- `basematerials` 与 `m:colorgroup` 颜色顺序完全一致；
- `Application` 可以写 `satprint`，不要写成 `BambuStudio-` 开头，否则 Bambu 会把它当作自家工程文件（BBS）而不是第三方 3MF，颜色导入路径会不同；
- ZIP 内 DOS 时间戳固定为 2024-01-01，重复构建字节稳定。

## 3. Bambu 源码依据（本工作区解包的版本）

以下路径位于本工作区的 `scratch/bambu-src/`，用于说明为什么这样写；不必在最终产物中引用：

- `files/bbs_3mf.cpp` 的 `_handle_start_triangle`（约 4440–4500 行）：只有在 `!m_is_bbl_3mf` 时生成 `TriangleColor`；triangle 的 `p1/p2/p3` 缺省时跟随 object 的 `pindex`。
- `files/bbs_3mf.cpp` 的 `_generate_volumes_new`（约 5825–5836 行）：只有 `triangle_colors.size() == triangles_count` 时才写 `m_volume_color_data`。
- `files/ObjColorUtils.cpp`：`standard_3mf_corner_color` 用 binding 的 `pid` + `indices[corner]` 到 `color_group_map` 取色；缺失时回退 object 的 `pid/pindex`。
- `files/ObjColorUtils.cpp`：`standard_3mf_to_textured_meshes` 只遍历 model 顶层 objects 的 `is_model_part` volumes。
- `Plater.cpp`（约 8893 行）：只有 `load_model && !color_group_map.empty() && !volume_color_data.empty() && en_3mf_file_type != From_BBS` 时才弹 “Standard 3mf Import color” 对话框。

**推论**：第三方 3MF 想显色，最好同时提供 `m:colorgroup` + 每三角 `p1/p2/p3`，并且保持顶层 mesh object 结构；如果文件被识别为 BBS 或没有 color group/volume color data，就可能完全不弹颜色导入框。

## 4. 操作步骤（下次直接照做）

1. 打开 Bambu Studio，**File → Open** 选择 `out/geo-relief-pushihe-4color-bambu-aira-single.3mf`（或把文件拖进打印板）。
2. 若弹出 **“Standard 3mf Import color”**：
   - Quick set 选 **Append**；
   - 检查 Matching 表：黑/灰/白/蓝分别映射到 4 个不同耗材；
   - 点 **OK**。
3. 若没有弹窗：
   - 先确认 Bambu Studio 版本支持标准 3MF 颜色导入；
   - 用 `out/bambu-four-color-test.3mf` 做对照：四个 10 mm 小方块能显四色，说明流程正常，问题在大文件结构；小方块也不显色，说明是版本/操作/耗材配置问题；
   - 必要时改用备选 `out/geo-relief-pushihe-4color-bambu-aira-parts.3mf`（4 个顶层对象）。
4. 导入后在对象列表确认对象/颜色，切片预览确认四色分布，再切片打印。

## 5. 本项目里的文件选择

| 文件 | 结构 | 颜色语义 | 何时用 |
| --- | --- | --- | --- |
| `out/geo-relief-pushihe-4color.3mf` | satprint 原结构，4 个 part + `model_settings.config` | 山体 #8A9A5B、水 #2F6FB3、建筑 #E8E8E8、道路 #4A4A4A | 支持 Bambu 原生工程或 Orca 的 part 导入时；Bambu 第三方导入可能不显色 |
| `out/geo-relief-pushihe-4color-bambu-aira-single.3mf` | 1 个顶层 Terrain object，每三角四色 | 黑=低地形/道路，灰=中地形，白=高地形/建筑，蓝=水 | **Bambu Studio 优先用这个**；2026-12-01 已实机确认 |
| `out/geo-relief-pushihe-4color-bambu-aira-parts.3mf` | 4 个顶层对象 Terrain/Water/Buildings/Roads | 同上 | single 版不显色时的备选；需要按对象单独选中时用 |
| `out/bambu-four-color-test.3mf` | 4 个 10 mm 立方体 | 黑/灰/白/蓝 | 排除环境/版本问题 |

> 注意：Aira 风格把地形按高程分为低/中/高三色，建筑并入白色、道路并入黑色；如果要把“建筑/道路”作为独立颜色，优先用 satprint 原结构文件，或在 Bambu 里按对象/耗材重新指定。两种方案不要混为一谈。

## 6. 生成、校验与打包命令

在 `geo-relief-pushihe/` 根目录：

```bash
# 生成 Aira 同款 single/parts 两个变体（纯 Python 标准库）
python3 print/scripts/build-bambu-aira-style.py

# 生成四色小方块测试件
python3 print/scripts/build-bambu-color-test.py

# 离线结构校验 → print/verify-report-bambu-aira.json
python3 print/scripts/verify-bambu-aira-style.py

# 重新打修复包
python3 print/scripts/package-bambu-aira-fix.py
```

离线校验会检查：

- ZIP 无坏条目，只有标准三条目；
- 无 `Metadata/model_settings.config`，无父 `components`；
- `basematerials` 与 `m:colorgroup` 四色一致；
- 与源文件逐顶点最大偏差 0.0 mm；
- 所有三角形 `p1/p2/p3` 正确；
- 总三角数 185,836；包围盒 150.0 × 139.8927 × 31.282 mm。

## 7. 复用时最容易踩的坑

- **只加 `m:colorgroup` 不够**：还要每个 triangle 有 `p1/p2/p3`，且 object `pid` 指向 group。
- **保留父 assembly 会翻车**：第三方导入吃顶层 mesh object，父 assembly 可能让颜色/体积丢失。
- **不要给第三方文件写 `Metadata/model_settings.config`**：它是 BBS 工程配置，不是标准颜色通道；除非你就是要做 Bambu 自家工程。
- **不要让 `Application` 以 `BambuStudio-` 开头**：会被判为 BBS 文件，绕过标准 3MF 颜色导入。
- **导入时点 Append，不要点 Color match**：尤其当前只有默认单耗材时。
- **静态 XML 验证 ≠ 实机验证**：最终以 Bambu Studio / OrcaSlicer 的导入预览为准。
- **单对象和 parts 不是一回事**：单对象按三角上色，parts 按顶层对象拆分；需要逐 part 换耗材时用 parts。

## 8. 相关文件

- [README-bambu-aira.md](README-bambu-aira.md)：本次修复包的原始操作说明与文件哈希；
- [verify-report-bambu-aira.json](verify-report-bambu-aira.json)：离线校验结果；
- [build-report-bambu-aira.json](build-report-bambu-aira.json)：构建统计；
- [scripts/build-bambu-aira-style.py](scripts/build-bambu-aira-style.py)：Aira 同款 3MF 生成脚本；
- [scripts/verify-bambu-aira-style.py](scripts/verify-bambu-aira-style.py)：结构校验脚本；
- [scripts/build-bambu-color-test.py](scripts/build-bambu-color-test.py)：四色测试件生成脚本。

> 本文件是项目经验沉淀，不改变任何模型数据；精度仍受 Copernicus GLO-30 ≈30 m 与 Sentinel-2 10 m 限制，模型仅供可视化/展示打印，不是测绘或工程设计成果。
