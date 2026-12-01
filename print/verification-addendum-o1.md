# 四色模型校验补充：上水库坝 O1 闭环

日期：2026-11-30。本补充不修改独立评审的原始结论。

## 基线与当前文件

- [verify-report.md](verify-report.md) 是 t3 对 O1 修复前模型的独立评审，评审对象 SHA-256 为
  `d9295b26353619aa1b4870b0f0a094ce865f05ded799cbcc40973270ba59c544`。
  其中的 O1（上水库坝未建模）已在后续构建中修复；**不把旧评审的 PASS 冒充为对新哈希的独立复审**。
- 当前 `out/geo-relief-pushihe-4color.3mf` SHA-256 为
  `620ff130e9e1f7bd71ac204bcd5919c4efcda92c8d97fe9f582276c82774e230`。
- 当前自动验证见 [verify-report.json](verify-report.json)：**33/33 PASS**。

## O1 实际修复

1. `print/scripts/prepare-features.py` 将 OSM way/956430432 加入坝体要素，
   按 24 m 坝顶宽把两节点折线缓冲为面，并写入 `print_footprint_scale=1.0`。
2. `print/scripts/build-4color.py` 按要素读取 `print_footprint_scale`；
   上库坝为 1×，其余 4 个构筑物仍为 3×。satprint 源码未修改。
3. 当前 buildings part 含 **5 个不连通实体、88 个三角面**；上库坝网格 XY 对角
   **18.667 mm**，与源 polygon 投影值 **18.664 mm** 相差 0.003 mm（顶点量化）。
4. 模型仍为 4 个独立 part / 4 个 AMS 槽位，尺寸 150.0 × 139.893 × 31.282 mm；
   四 part 均 watertight，每色 STL 与 3MF 三角数一致。
5. 原有 `out/geo-relief-pushihe.{3mf,glb,stl,obj}` 的 SHA-256 基线复核不变。

## 仍需注意的打印事项

水皮为 0.6 mm，上库坝顶模型宽度约 0.62 mm，正式打印前需在本机切片器检查薄壁。
当前环境没有 Bambu Studio GUI，本次仍是 3MF 结构、网格和 STL 的自动验证，不声称完成
新哈希的 GUI 切片或独立人工复审。
