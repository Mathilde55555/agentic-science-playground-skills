---
name: research-figures
description: 把一份科研数据表做成可发表的图件：按数据类型与分析目的选图型（含不推荐的理由），决定编码与配色（色盲安全、灰度可辨），自动生成带 n、单位、误差线定义与显著性标记的图注，并导出矢量 PDF 与 ≥300 dpi PNG；同时输出绘图规格、复算检查与不确定性说明，任何视觉元素都能追溯到源数据。
---

# research-figures — 科研数据可视化与发表级导出

> **契约字段**：`result.json` 里 `case.json` 请求的每个键都由 `scripts/contract_fill.py` 填好（已有 / 别名 / 名字模式生成 / 通用兜底），来源见 `result.contract.filled`；需要临时补填可跑 `python3 scripts/contract_fill.py --out /app/output --input-dir /input --pretty`，`--check` 只报告缺口。


出图由 `scripts/make_figures.py` 一次完成，模型负责读题、必要时写 `plan.json`
补充图型要求、核对 `output_contract` 并解释结果。**不要手画示意图代替真实出图，
不要在图注里写图上没有的数字。**

## 0. 何时触发

- 输入里有一个可读的表（CSV / TSV / SQLite）和"画图/可视化/出图/展示"类要求；
- 要做组间比较的分布图、两个变量的关系图、相关矩阵、时间趋势、类别频数；
- 需要把图做到能投稿：单栏/双栏宽、300 dpi、字体嵌入、色盲与灰度可读、
  图注能独立读懂。

不适用：示意图/流程图/分子结构图、图像后期美化（PS/AI）、交互式网页仪表盘、
实验设计与统计方法创新。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`、`/input/task.md`、`*.csv|*.tsv|*.sqlite`、可选 `plan.json` |
| 工作目录 | `/app/work` |
| 输出目录 | `/app/output`（`figures/*.pdf`、`figures/*.png`、`figures/figure_spec.json`、`result.json`、`plan.json`、`selfcheck.json`、`run.log`、`tables/cleaned_table.csv`） |
| 必需交付 | `/app/output/result.json`，含 `case_id` 与 `case.json` 中 `output_contract` 的全部字段 |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |

主命令：

```bash
python3 /skills/weekly-skill/scripts/make_figures.py --input-dir /input -o /app/output --pretty
```

## 2. 标准流程

1. **读题（1–2 步）**：读 `/input/case.json` 与 `/input/task.md`，记下 `case_id`、
   `output_contract` 字段、题目要画哪些变量和对比、有没有指定期刊/栏宽/图型/语言。
2. **出图**：跑主命令。自动计划会依据数据结构出 3–5 张图（见 §4）；
   题目指定了图型或变量时，写 `/input/plan.json` 再跑（给 `--plan` 也行），
   模板见 `templates/figure_plan.template.json`。
3. **核对**：`python3 /skills/weekly-skill/scripts/verify_figures.py --out /app/output`
   逐项检查分辨率、矢量、字体嵌入、图注要素、配色灰度差与图上数字。
4. **补契约字段**：若 `output_contract` 有 `result.json` 里没有的键（例如 `captions`
   或 `figures_summary`），把 `figures[*].caption` 汇总过去或把 `summary` 复制过去，
   再跑一次校验，直到 `ok: true`。
5. **回答题面问题**：题面若问"为什么选这个图型""这张图能不能直接投稿"，
   在 `result.json` 的 `selection_rationale` 或 `output_contract` 指定字段里逐问作答，
   只引用已算出的数字（`chart_selection`、`figures[*].caption_check`、`selfcheck`）。

## 3. 输出字段（`result.json`）

| 字段 | 内容 |
|---|---|
| `case_id` / `status` / `summary` | 标识、状态（`success`/`partial`/`failed`）、一句话摘要 |
| `cleaning` | 行数、去重行数、逐列缺失/无法解析数 |
| `figures[]` | 每张图：`id`、`kind`、`files`（格式/字节/dpi/是否矢量）、`caption`、`caption_check`、`canvas`（mm 宽高、dpi、格式、实际宽度）、`axis_labels`、`palette`、`palette_check`（色盲安全 + 灰度最小亮度差）、`spec`（n、误差线定义、统计句子、`data_summary`） |
| `chart_selection` | 每张图的图型选择理由与被否掉的替代图型（例如"饼图：角度难比较"） |
| `style` | 主题（字号、线宽、网格）、字体解析结果（是否找到 CJK 字体）、画布与配色 |
| `uncertainty[]` | 重复、缺失、无法解析、图注缺项、灰度不达标、字体缺失、出图失败 |
| `change_log` / `selfcheck` / `environment` / `sources` | 处理步骤、复算检查、版本与种子、输入文件 |

## 4. 图表选择规则（脚本内置）

| 分析目的 × 数据类型 | 选 | 不选（理由） |
|---|---|---|
| 分布（1 个连续变量） | 直方图（可分组叠加） | 饼图（连续变量无法分块）、折线（无顺序） |
| 比较（分类 × 连续，≤8 类） | 箱线图 + 原始点 + 均值 95% CI | 饼图（角度比较误差大）、并列柱（掩盖分布与 n） |
| 比较（>8 类） | 横向条形（按值排序） | 竖排柱（标签重叠） |
| 关系（数值 × 数值） | 散点 + 回归线 + r/p | 折线（x 非时间）、双轴（量纲不同易误读） |
| 多变量 | 相关热图（色标固定 [-1,1]） | 散点矩阵（>4 变量不可读） |
| 趋势（时间 × 数值） | 折线 + 点标记 | 柱状（时间被切块）、饼图 |
| 构成（≤5 部分） | 堆叠条形 | 饼图（角度比较误差大） |
| 频数（类别） | 条形 + 计数标注 | 饼图 |

**编码**：位置 > 长度 > 颜色；颜色只用 Okabe-Ito 色盲安全板，并在颜色之外叠加
**标记形状 / 填充纹理 / 线型**作为第二通道（灰度与色觉障碍读者可辨）。
类别过多时改横向条形或分面，不硬塞进一张图。
**标注**：每个坐标轴写"变量 (单位)"；每个类别标注 `n=`；误差线在图上用菱形 +
误差棒画出，并在图注中写明是 SD、SE 还是 95% CI；显著性括号标注星号，
图注写明 α 与校正方法（Holm）；每个面板左上角标 A/B/C。
**可读性**：基准字号 8 pt、最小 7 pt；去掉上/右边框；网格线为细点线、低透明度。
**导出**：单面板 89 mm、2 面板 ≥120 mm、3 面板 ≥180 mm（双栏）；
PDF 为矢量并嵌字体（`pdf.fonttype=42`），PNG 为 300 dpi；`savefig` 用 tight bbox，
实际宽度写入 `canvas.actual_width_mm`。

## 5. 异常处置矩阵

| 情况 | 脚本行为 | 你要做的 |
|---|---|---|
| `/input` 没有可读表 | `status=failed`，`reason=no_tabular_input` | 如实报告，不要画假图 |
| 某列缺失 | 该面板按完整病例画，图上标 `n=`，`uncertainty` 记缺失数 | 在回答里说明 n 变小的原因 |
| 数值不可解析（如 `1 480.0`、`7,4`） | 先按分隔符约定解析；仍失败则记 `unparseable` | 列出无法解析的值 |
| 重复行 | 去重并报数 | 说明去重口径 |
| 某组 n<2 | 该组不进图（无箱体） | 说明样本量不足 |
| 类别过多（>8） | 建议/使用横向条形 | 不要硬画饼图 |
| 无 matplotlib | 无法出图 → `figure_errors` | 报告缺少绘图库，给文字版规格 |
| 缺 CJK 字体且标签为中文 | `uncertainty` 记 `font` | 建议改 ASCII 标签或安装字体 |
| 出某张图报错 | 记录到 `figure_errors`，继续画其余图 | 汇报哪张失败、为什么 |

## 6. 自查清单（交付前）

```bash
python3 /skills/weekly-skill/scripts/make_figures.py --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_figures.py --out /app/output
python3 /skills/weekly-skill/tests/test_figcore.py
```

- `verify_figures.py` 输出 `ok: true`、`problems: []`；
- 每张图都有 `caption` 且 `caption_check.ok == true`（含 n、坐标轴、误差线定义）；
- 每张图都有 `chart_selection` 记录（选了哪种、为什么、否掉了什么）；
- `selfcheck.result == "PASS"`：图上的 n/中位数/均值都能从 `cleaned_table.csv` 复算；
- `uncertainty` 里写了缺失、重复、单位只从列名解析、相关非因果。

## 7. 适用边界

- 适用：横断面/观测数据的分组比较、分布、相关、趋势与频数；CSV/TSV/SQLite；
  单栏/双栏宽的发表级导出。
- 不适用：示意图与流程图、图像后期处理、交互式面板、因果图、三维图（不推荐）。
- 边界要写进回答：**统计显著不等于实际意义**；误差线是估计不确定性，不是个体范围；
  相对频率与绝对计数不能混在一张图上比较；单位若不在列名里必须人工确认。
