# research-figures — 科研数据可视化 Skill

把一份科研数据表做成可发表的图件：选图型 → 定编码 → 标注与图注 → 可读性 →
矢量/300 dpi 导出，并交出可复核的绘图规格与自检结果。

- 入口：`SKILL.md`
- 主脚本：`scripts/make_figures.py`（一条命令出全部图）
- 复核脚本：`scripts/verify_figures.py`（分辨率、矢量、字体嵌入、图注、配色灰度、图上数字）
- 主题与工具：`scripts/figcore.py`（配色、字体、画布、图注、导出）
- 统计内核：`scripts/stats_core.py`（假设检查、效应量、置信区间，供显著性标注用）
- 测试：`tests/test_figcore.py`（45 条断言）

## 依赖与版本

| 组件 | 版本/说明 |
|---|---|
| Python | ≥ 3.9（验证环境 3.12） |
| matplotlib | 必需（验证 3.10）；`pdf.fonttype=42` 保证 TrueType 嵌入 |
| numpy / pandas / scipy | 必需（数据整理与统计标注） |
| Pillow | 必需（matplotlib 保存 PNG 时使用；`verify_figures.py` 读 dpi） |
| sqlite3 | 标准库，读 `.sqlite/.db` |
| 字体 | 优先 DejaVu Sans；标签含中文时自动找 CJK 字体（Noto Sans CJK / WenQuanYi / SimHei 等），找不到会在 `uncertainty` 记录 |

无网络依赖；随机抖动与 bootstrap 都来自固定种子 `20240101`。

## 调用

```bash
python3 /skills/weekly-skill/scripts/make_figures.py --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_figures.py --out /app/output
```

| 参数 | 作用 |
|---|---|
| `--plan path.json` | 指定图型/变量/画布/格式（覆盖自动计划） |
| `--case-id ID` | 覆盖 `case.json` 的 `case_id` |
| `--pretty` | 缩进输出 JSON |

## 支持的图型

`box`（箱线+散点+均值 95% CI+显著性括号）、`bar`（均值±误差或类别计数）、
`hist`（可分组叠加）、`scatter`（分组着色+回归线+r/p）、`heatmap`（相关矩阵，色标固定 [-1,1]）、
`line`（时间趋势）。多面板用 `"panels": [...]`，自动加 A/B/C 编号。

## 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `result.json` | 主结果：清洗、图清单、图注、图型选择理由、样式与字体、自检、不确定性、来源 |
| `figures/*.pdf` `figures/*.png` | 矢量 PDF（嵌字体）+ 300 dpi PNG |
| `figures/figure_spec.json` | 每张图的规格：变量、n、误差线定义、统计句子、画布、配色 |
| `tables/cleaned_table.csv` | 用于出图的清洗后数据 |
| `plan.json` `selfcheck.json` `run.log` | 生效计划、复算检查、运行日志（版本/字体/种子） |

## 适用边界

- 适用：分组比较、分布、相关、趋势、频数的发表级图件；单栏 89 mm / 双栏 180 mm。
- 不适用：示意图与流程图、图像后期美化、交互式仪表盘、3D 图、因果图。
- 明确不做：不在图上编造数字；不把误差线含义留白；不用饼图表示连续变量比较；
  不在灰度下不可辨的配色上交差。

## 自查

```bash
python3 tests/test_figcore.py
python3 scripts/verify_figures.py --self-test
python3 scripts/make_figures.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_figures.py --out /tmp/demo_out
```

## 版本

1.0（见 `CHANGELOG.md`、`characterization.json`）。
