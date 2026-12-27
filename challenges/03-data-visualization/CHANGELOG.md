# CHANGELOG — research-figures

## v1.1（契约字段自查）

- 新增 `scripts/contract_fill.py`：读 `case.json` 的 `output_contract`（列表/字典/字典列表三种写法），逐键填充——已有的保留、异名的按 `SYNONYMS` 指向已有小节、陌生名字按 `PATTERNS` 生成（`answer`/`questions`/`methods`/`limitations`/`conclusions`/`artifacts`/`reproducibility`），再不认识的给通用兜底并标 `contract.unrecognised`；每个键的来源写在 `result.contract.filled`，不再留 null。
- `make_figures.py` 在写 `result.json` 前调用 `cf.fill(result, case)`；`output_contract` 块镜像每个请求键。
- 新增 `tests/test_contract_fill.py`（17 条断言）；`examples/demo_case/case.json` 追加了 `answer`/`questions`/`methods` 三个陌生键来演示填充。

## v1.0

- `scripts/make_figures.py`：输入发现（CSV/TSV/SQLite）、清洗（缺失码、千分位/小数逗号/
  空格千分位、重复行）、自动计划（line → box 面板 → scatter → heatmap → hist）、
  `plan.json` 覆盖、6 种图型构建器、面板编号、显著性括号、图注生成、导出、
  `result.json` / `figure_spec.json` / `selfcheck.json` / `run.log`。
- `scripts/figcore.py`：Okabe-Ito 配色、灰度最小亮度差检查、相对亮度与对比度、
  字体解析（CJK 检测）、主题（8 pt 基准、去上右边框、点线网格）、mm 画布、导出、
  图注构建与检查。
- `scripts/verify_figures.py`：PNG dpi/宽度、PDF 矢量与字体嵌入、图注要素、
  配色灰度通道、图上数字与清洗表一致性；带 `--self-test`。
- `scripts/stats_core.py`：假设检查、效应量、置信区间（供箱线图显著性标注）。
- `tests/test_figcore.py`：45 条断言。
- `templates/`、`examples/demo_case`、`examples/expected`、`examples/baseline_naive.py`。

### 过程中修掉的坑

1. 多面板图按 89 mm 单栏宽出图 → 3 个面板互相压字。现在 2 面板用 ≥120 mm、
   3 面板用 ≥180 mm（双栏），高度固定 62–65 mm，并按面板数重排 y 轴上限给显著性括号留白。
2. 图注检查对每张图都要求"误差线定义" → 折线/散点/热图本就没有误差线，被误报。
   现在按该图是否真的画了误差线决定是否要求这条。
3. PNG 实际宽度因 tight bbox 小于标称 mm 宽 → 规格里同时记 `width_mm`（标称）与
   `actual_width_mm`（实测），校验只对偏差报警告而不误判失败。
4. 校验脚本把 dpi 的 299.9994 当成 < 300 报错 → 加 1 dpi 容差。

### 已知限制

- 单位只从列名解析，不在列名里的需要人工对照数据字典。
- 热图色标固定 [-1,1]（相关矩阵口径），不适用于其他连续量。
- 多面板仅支持单行排布（最多 3–4 个面板可读）。
- 未做真正的色觉障碍模拟（deuteranopia 等）；只做了 Okabe-Ito 选择 + 亮度差检查 +
  第二通道（标记/纹理/线型）。
