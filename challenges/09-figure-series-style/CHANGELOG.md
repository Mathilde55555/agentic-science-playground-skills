# CHANGELOG — figure-series-consistency

## v1.0（本题首发）

- `SKILL.md`：六步流程（读案例 → style → 素材库 → 图规格 → 渲染+PNG → 核验+result）、默认样式阶梯、
  新增/替换图规则、异常速查、自查清单、关于生图模型的边界说明。
- `scripts/style.py`（配色角色/字体栈/字号阶梯/几何/线宽/规则，`--emit` 与 `--check`）。
- `scripts/svgkit.py`（文本宽度估算与折行、颜色混合与对比度、SVG 头与箭头 marker）。
- `scripts/assets.py`（17 个内置符号的库与 `--list/--pick/--register`；案例 SVG 归一为 `currentColor`，位图记 `raster`）。
- `scripts/render_figure.py`（栅格/多面板布局、设备类节点、自动缩字、边标签不压框、图例折行、注释）。
- `scripts/render_series.py`（批量渲染、`series.json`、`--only` 单图重画、增量并入系列）。
- `scripts/to_png.py`（cairosvg → rsvg-convert → inkscape → ImageMagick，记录引擎与近似标记）。
- `scripts/style_check.py`（18 项检查：配色/字体/字号/线宽/节点几何/素材画法一致/角色合法/标题基线/
  标签齐全/节点数与 id/边数/流向/PNG 存在与尺寸/asset_map 覆盖）。
- `scripts/make_asset_map.py`、`scripts/make_result.py`（`output_contract` 同义映射 + `contract_missing`）。
- `assets/icons/*.svg`（17 个）、`templates/`（2 个）、`tests/test_figkit.py`（74 条断言）、
  `examples/demo_case/`（3 张图 + 案例给定素材）与 `examples/expected/`（SVG + JSON 快照）。

修复（开发中实测发现）：

- 内置符号索引的路径写成 `assets/icons/...` 导致找不到素材 → 改为相对素材库根目录。
- cairosvg 无 CJK 字面时中文渲染成豆腐块 → 默认字体栈加入 `Noto Sans CJK SC`。
- 图例固定按"每项一行"预留高度 → 改为按画布宽度折行并算出真实行数，画布不再留大片空白。
- 边标签画在连线中点会压在节点框上 → 改到连线下方并计入 block 包围盒。
- 流向检查原先按 `col` 排序比较，恒成立（等于没查）→ 改为比较规格节点顺序与画出的坐标。
- `render_series` 全量运行时会保留已删除图的旧条目 → 全量运行重建 manifest，`--only` 才合并。
