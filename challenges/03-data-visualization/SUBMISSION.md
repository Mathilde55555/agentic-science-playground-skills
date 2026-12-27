# 提交说明 — research-figures（科研数据可视化）

## 好任务

从一张数据表到一张能投稿的图，中间隔着很多"画完看起来还挺漂亮"的坑：
图型与数据结构不匹配（比较用饼图、时间序列用柱状）、坐标轴没有单位、
误差线不写是 SD 还是 95% CI、配色在灰度打印或色觉障碍读者眼里糊成一片、
类别太多还硬塞进一张图、只有 100 dpi 的位图没有矢量版、
换台机器重跑得到另一张图、图注脱离正文根本读不懂。

这道题要的不是"多画几张图"，而是一条**每个视觉元素都能追到源数据**的制图链：
先清洗并说明口径 → 按数据类型与分析目的选图型（并说清否掉了什么）→
编码与配色（色盲安全 + 灰度可辨的第二通道）→ 标注与独立可读的图注 →
按栏宽导出矢量与 ≥300 dpi 位图 → 出图规格与数字复算记录。
它的价值在于可检查：评审可以逐元素核对图上的 n、单位、误差线、星号是不是真的。

## 好作品

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 触发条件、运行契约、五步流程、字段语义、图型决策表、异常矩阵、自查、边界 |
| `scripts/make_figures.py` | 主流水线：读 `/input` → 清洗 → 自动计划 → 出图 → 图注 → 导出 → `result.json` |
| `scripts/figcore.py` | 主题、Okabe-Ito 配色、灰度亮度差检查、字体解析（CJK）、mm 画布、导出、图注构建与检查 |
| `scripts/stats_core.py` | 假设检查 / 效应量 / 置信区间，供箱线图误差棒与显著性标注 |
| `scripts/verify_figures.py` | 独立复核：PNG dpi 与宽度、PDF 矢量与字体嵌入、图注要素、配色灰度通道、图上数字 |
| `templates/` | `figure_plan` 模板、图注模板、`result` schema |
| `tests/test_figcore.py` | 45 条断言（配色/对比度/字体/图注/画布/单位/图型规则） |
| `examples/` | 带故障的合成 demo、示例输出（标明为示例）、朴素基线 |

**用法**：

```bash
python3 /skills/weekly-skill/scripts/make_figures.py --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_figures.py --out /app/output
```

**输入**：`/input/case.json`、`task.md`、CSV/TSV/SQLite 表、可选 `plan.json`。
**输出**：`figures/*.pdf`（矢量、嵌 TrueType 字体）+ `figures/*.png`（300 dpi）+
`figures/figure_spec.json` + `result.json`（图清单、图注、图型选择理由、样式与字体、
自检、不确定性、来源）+ `tables/cleaned_table.csv` + `plan.json` + `selfcheck.json` + `run.log`。

**关键流程**：

1. **清洗**：缺失码 → NaN（不填补，图上标每组 n）；`1,250`/`7,4`/`1 480.0` 按分隔符约定解析；
   整行重复去重并报数。
2. **选图型**：分布→直方图；分类×连续（≤8 类）→箱线图+原始点+均值 95% CI；
   数值×数值→散点+回归线+r/p；多变量→相关热图（色标固定 [-1,1]）；
   时间→折线；>8 类→横向条形。**被否掉的替代图型写进 `chart_selection`**。
3. **编码**：Okabe-Ito 色盲安全板 + 标记形状/填充纹理/线型作为第二通道；
   灰度最小亮度差自动计算，低于阈值时强制加第二通道并在 `uncertainty` 记录。
4. **标注与图注**：坐标轴"变量 (单位)"、每组 `n=`、误差线在图上画出并在图注写明
   是 SD/SE/95% CI、显著性括号 + α 与 Holm 校正说明、面板编号 A/B/C；
   图注由 `figcore.build_caption` 生成并由 `check_caption` 逐项检查。
5. **导出**：单面板 89 mm、2 面板 ≥120 mm、3 面板 ≥180 mm（双栏），高 62–65 mm；
   PDF 用 `pdf.fonttype=42` 嵌字体，PNG 300 dpi；标称宽度与实测宽度都写进 `canvas`。
6. **复核**：`selfcheck` 把图上的 n/中位数/均值从清洗表重算；`verify_figures.py` 再独立核
   dpi、矢量、字体嵌入、图注要素、配色与数字。

**适用条件**：横断面/观测数据的分组比较、分布、相关、趋势、频数；单栏/双栏发表级导出。
**不适用**：示意图与流程图、图像后期美化、交互式仪表盘、3D 图、因果图、实验设计。

## 好效果

**demo 对照**（`examples/demo_case`，合成数据：37 行、3 站点、4 个采样日期，
注入 1 条重复、`NA`、`-999`、空单元格、`7,4`、`1 480.0`）：

```bash
python3 scripts/make_figures.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_figures.py --out /tmp/demo_out
python3 examples/baseline_naive.py examples/demo_case/sites_demo.csv
```

| 项目 | 朴素基线 | 本 Skill |
|---|---|---|
| 输出 | 2 张 100 dpi PNG | 5 张图：矢量 PDF + 300 dpi PNG（10 个文件） |
| 清洗 | 无（`-999` 当真实值、重复行保留） | 去 1 条重复；按分隔符约定解析；缺失逐列报数 |
| 图型 | 习惯性柱状 + **饼图**（计数） | 折线 / 箱线面板（3 面板 A–C）/ 散点 / 热图 / 直方图，且记录被否掉的替代图型 |
| 单位 | 无 | 轴标 `hardness_mg_L (mg/L)`、`nitrate_mg_L (mg/L)` |
| 样本量 | 无 | 每组 `n=` 标在刻度下，并写进图注 |
| 误差线 | 无 | 均值 ± 95% CI（图注写明是 t 区间） |
| 显著性 | 无 | 括号 + 星号；标注 α 与 Holm 校正 |
| 配色 | matplotlib 默认色 | Okabe-Ito + 标记/纹理第二通道；自动算灰度最小亮度差 |
| 图注 | 无 | 每张图独立可读图注，`caption_check.ok = true` |
| 复算 | 无 | `selfcheck` PASS（18 项）；`verify_figures` ok（35 项检查） |
| 版面 | 无尺寸概念 | 标称 89 / 180 mm，实测宽度写入 `canvas.actual_width_mm` |

**可核验性**：`figures/figure_spec.json` 记录每张图的变量、n、误差线定义、
统计句子与 `data_summary`；`selfcheck.json` 用清洗表重算图上出现的 n 与中位数；
`verify_figures.py` 独立检查 dpi、矢量、字体嵌入、图注要素与配色灰度。

**限制（如实）**：demo 是合成数据、非正式案例；单位只从列名解析，不在列名里的需人工核对；
热图色标固定 [-1,1] 只适用于相关矩阵；多面板目前为单行排布；
未做完整色觉障碍模拟（用 Okabe-Ito + 亮度差检查 + 第二通道替代）——
这些都写进 `uncertainty` 与 `characterization.json`。
