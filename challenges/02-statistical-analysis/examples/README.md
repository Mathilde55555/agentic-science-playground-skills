# 最小调用示例（合成 demo，非正式案例）

> **这是合成样例**：`examples/demo_case/` 是人为构造的数据，用来演示接口与完整流程，
> **不是平台的 3 个固定案例**。`examples/expected/` 是它的示例输出，**不代表正式案例结果**。

## 输入

| 文件 | 说明 |
|---|---|
| `sites_demo.csv` | 51 行、3 个站点；注入 1 条整行重复、1 个空单元格、`NA`、`-999`、`7,4`（小数逗号）、`1 480.0`（空格千分位，极端值）、**1 个超范围值 pH=15.4** |
| `data_dictionary.csv` | 5 个字段：标签、单位、范围、枚举、缺失码、必填（演示字典驱动的单位与约束检查）|
| `case.json` | `case_id` = `demo-stats-001`，`output_contract` 字段清单 |
| `task.md` | 任务说明：描述统计、按站点比较、假设检查、效应量与 CI、多重比较校正、结果解释 |

## 调用

```bash
python3 scripts/run_analysis.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_contract.py --input-dir examples/demo_case --out /tmp/demo_out
python3 tests/test_stats_core.py
python3 tests/test_analysis_extra.py
python3 tests/test_v2_blocks.py
```

## 示意输出（节选）

```json
{"status": "success", "output": "/tmp/demo_out/result.json",
 "comparisons": 3, "selfcheck": "PASS"}
```

```json
{"ok": true, "checked": 50, "problems": [], "case_id": "demo-stats-001", "status": "success"}
```

## 第二个 demo：配对前后测

`examples/paired_demo/` 是 24 名受试者 × 2 个时点的长表（`subject_id, visit, biomarker, crp`），
没有在 `plan.json` 里写任何配对配置，脚本自己认出配对结构：

```bash
python3 scripts/run_analysis.py --input-dir examples/paired_demo -o /tmp/paired_out --pretty
```

- `paired_detection`：`mode=long`、`subject=subject_id`、`within=visit`、`n_subjects=24`
- `biomarker`：配对 t，n_pairs=24，pre − post = −5.40 ng/mL（95% CI −6.92 ~ −3.89），p = 1.68e-07，d_z = −1.51
- `crp`（构造为无效应）：p = 0.53，区间跨 0
- `verify_contract` ok（44 项）

`examples/expected_paired/` 是它的示例输出。

清洗摘要：50 行 → 49 行（去 1 条重复）；3 个缺失单元格（不填补）；
`7,4` → 7.4；`1 480.0` → 1480.0（标注为 IQR 异常值，保留并做敏感性重算）。

| 结果变量 | 检验 | 统计量 / p | 效应量 |
|---|---|---|---|
| pH | one-way ANOVA | F(2,45) = 41.70，p < 0.001 | η² = 0.65（CI 0.53–0.79） |
| hardness_mg_L | Kruskal–Wallis（非正态） | H = 28.43，df = 2，p < 0.001 | ε² = 0.59 |
| nitrate_mg_L | one-way ANOVA | F(2,45) = 88.61，p < 0.001 | η² = 0.80（CI 0.74–0.88） |

每条结论另附 3 对 Holm 校正的事后比较与"剔除异常值后重算"的敏感性结果。

## 与朴素基线的对照（同一 demo）

```bash
python3 examples/baseline_naive.py examples/demo_case/sites_demo.csv
# rows=50 duplicates_left_in=1 imputed_cells=4
# pH: anova p=1.84e-11 | hardness: anova p=1.66e-14 | nitrate: anova p=0.4523
```

| 项目 | 基线 | 本 Skill |
|---|---|---|
| 重复行 | 未去除（n 虚高） | 去除并报数 |
| 缺失 | 4 格均值填补 | 0 填补，逐列报缺失数 |
| `-999` | 当真实值 → nitrate p=0.452（方向错） | 识别为缺失 → p=2.5e-16 |
| 假设检查 | 无 | Shapiro + Levene，hardness 改判 Kruskal–Wallis |
| 效应量 / CI | 无 | 全部带 bootstrap CI |
| 多重比较 | 未校正 | Holm（事后 / 家族 / 相关） |
| 自检与契约 | 无 | selfcheck PASS + verify ok（26 项） |

## 图件与图注（v1.1）

主命令同时出 2 张图（PDF 矢量 + 300 dpi PNG，运行时生成，包里不放二进制）：
`fig1_by_group`（pH / hardness / nitrate 按 site 的箱线面板，含原始点、均值 95% CI、每组 n）
与 `fig2_distribution`（pH 分组直方图）。图型选择理由与图注见
`examples/expected/captions.md`；`result.json` 的 `figures[].why / caption` 是同一份内容。
