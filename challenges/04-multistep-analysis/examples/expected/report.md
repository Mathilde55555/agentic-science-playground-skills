# demo-pipeline-001 分析报告

## 1. 概要

数据表 `measurements.csv` 共 38 行，去重后 37 行用于分析；
读入 2 张表，缺失单元格 3 个（不填补，按完整病例分析）。
数据字典定义 6 个字段，覆盖 6 列、未覆盖 0 列；
约束检查 1 项违反（涉及 1 行），
IQR 规则标记 2 行离群（不删除）。
以 `site_code` 分组，对 pH, hardness_mg_L, nitrate_mg_L, elevation_m 做假设检查后的组间比较，共 4 个比较，
多重比较采用 Holm 校正；产出 2 张图。

## 2. 数据与字段对齐

- 表 `site_lookup.csv` 以 `site_code` 为主键左连接，新增列 site_name, climate, elevation_m；未匹配 0 行。

## 3. 数据字典与字段覆盖

- 数据字典来源：`data_dictionary.csv`，共 6 个字段定义；读入 6 列，其中 6 列有定义，0 列无定义。
- 对齐后新增、字典未定义的列：site_name, climate, elevation_m（多为查表字段，只描述不检验）。
- 字典声明的缺失码：-999, NA, 空（与内置缺失词表一起转成 NaN，不填补）。
- 单位取自数据字典：`pH`=SU, `hardness_mg_L`=mg/L, `nitrate_mg_L`=mg/L。

| 字段 | 含义 | 单位 | 范围/枚举 | 必填 |
| --- | --- | --- | --- | --- |
| `sample_id` | 样品编号 | — | — | 是 |
| `site_code` | 样点代码 | — | N, S, W | 是 |
| `sampling_date` | 采样日期 | — | — | 是 |
| `pH` | 酸碱度 | SU | [0.0, 14.0] | 否 |
| `hardness_mg_L` | 总硬度 | mg/L | [0.0, 2000.0] | 否 |
| `nitrate_mg_L` | 硝酸盐浓度 | mg/L | [0.0, 500.0] | 否 |

## 4. 清洗与步骤台账

| 步骤 | 状态 | 行数(前) | 行数(后) | 去掉 | 规则 |
|-|-|-|-|-|-|
| import | ok | — | 38 | — | read ['measurements.csv', 'site_lookup.csv'] table(s) |
| dictionary | ok | 38 | — | — | 6 field definition(s) read; 6 of 6 columns documented |
| align | ok | — | 38 | — | 1 join(s); 0 unmapped table(s) |
| clean | ok | 38 | 37 | 1 | missing tokens -> NaN (1 duplicate rows dropped); separator conventions resolved explicitly; 3 missing code(s) from the dictionary |
| qc | ok | 37 | 37 | 0 | 1 constraint violation(s) (flag only); 2 row(s) flagged as outliers (kept) |
| describe | ok | 37 | 37 | 0 | descriptive statistics, no imputation |
| infer | ok | 37 | 37 | 0 | Shapiro + Levene decide the test; Holm correction across the family |
| figures | ok | 37 | 37 | 0 | chart types chosen by rules: box_panel, scatter; vector PDF + 300 dpi PNG |

## 5. 质量检查：字段约束与离群值

- 数据字典约束检查：1 项违反，涉及 1 行；规则集 required_missing, out_of_range, out_of_domain, unit_conflict；**检查不修改数据**（violations 只记录）。
  - `pH` out_of_range：1 value(s) outside [0.0, 14.0]，示例 [15.4]
- 离群值判定规则：tukey_iqr k=1.5（value < Q1 - 1.5*IQR or value > Q3 + 1.5*IQR (per column)）；策略 = flag_not_remove，共标记 2 个单元格 / 2 行，**未删除**。
  - `pH`：1 个超出 [5.5, 8.98]（Q1=6.805, Q3=7.675, IQR=0.87），示例 [15.4]。
  - `hardness_mg_L`：1 个超出 [24.7625, 235.4625]（Q1=103.775, Q3=156.45, IQR=52.675），示例 [1480.0]。
- 行数台账（QC 前后）：38 行入，去重 1 行 → 37 行；QC 删除 0 行；涉违规 1 行、涉离群 2 行。

## 6. 描述统计

| 变量 | n | 缺失 | 均值 | 标准差 | 中位数 | Q1–Q3 |
|-|-|-|-|-|-|-|
| pH | 36 | 1 | 7.426944 | 1.4787 | 7.255000000000001 | 6.805000000000001–7.675 |
| hardness_mg_L | 36 | 1 | 162.566667 | 227.871281 | 122.94999999999999 | 103.77499999999999–156.45 |
| nitrate_mg_L | 36 | 1 | 3.704444 | 1.553708 | 3.1550000000000002 | 2.4924999999999997–5.4125 |
| elevation_m | 37 | 0 | 130.810811 | 24.986483 | 130.0 | 100.0–160.0 |

## 7. 统计结果

| 变量 | 检验 | 统计量 | p | 效应量 | 事后校正 |
|-|-|-|-|-|-|
| elevation_m | 跳过 | — | — | — | 组内恒定（查表字段），不检验 |
| pH | kruskal_wallis | H(2) = 20.6098 | 3.34682e-05 | ε² = 0.5639 | 3.34682e-05 |
| hardness_mg_L | kruskal_wallis | H(2) = 28.759 | 5.68929e-07 | ε² = 0.8109 | 1.13786e-06 |
| nitrate_mg_L | oneway_anova | F(2, 33) = 93.9149 | 2.39071e-14 | η² = 0.8506 | 7.17213e-14 |

## 8. 图件与图表选型

- `box_panel`（→ fig1）：3 个分组水平、每组至少 12 个观测，要比较的是分布的差异 → 箱线面板（原始点 + 每组 n）。不适用情形：no grouping column, or a level has fewer than 2 observations (then report the counts instead)。
- `scatter`（→ fig2）：两个连续变量、n=37 → 散点加最小二乘线，标注 Pearson r 与 p。不适用情形：either variable is categorical, or n < 10 (a table is clearer)。

**fig1**（box_panel，`fig1_box.pdf`, `fig1_box.png`）

**pH, hardness_mg_L 按 site_code 的分布** 箱体为四分位距、须为 1.5×IQR，点为原始观测，刻度下标注每组 n。横轴为 site_code，纵轴为变量（含单位）。

**fig2**（scatter，`fig2_scatter.pdf`, `fig2_scatter.png`）

**hardness_mg_L 对 pH 的散点** 每点为一条记录（n=35），虚线为最小二乘拟合，标注 Pearson r 与 p。


## 9. 解释与结论

- `elevation_m`：在每个组内取值恒定（多为查表字段），不做组间检验。
- `pH`：kruskal_wallis，p = 3.35e-05，在 α=0.05 下差异有统计学意义（选择依据：non-normal with a small group -> Kruskal-Wallis）。
  事后两两比较 3 对（Holm 校正）中 3 对显著。
- `hardness_mg_L`：kruskal_wallis，p = 5.69e-07，在 α=0.05 下差异有统计学意义（选择依据：non-normal with a small group -> Kruskal-Wallis）。
  事后两两比较 3 对（Holm 校正）中 3 对显著。
- `nitrate_mg_L`：oneway_anova，p = 2.39e-14，在 α=0.05 下差异有统计学意义（选择依据：all groups normal and equal variance）。
  事后两两比较 3 对（Holm 校正）中 3 对显著。
- 以上均为观测数据的关联，不是因果结论；统计显著不等于实际意义。

## 10. 不确定性、局限与需要人工确认

- `pH` 有 1 个缺失值，按完整病例分析，n 会相应减少。
- `hardness_mg_L` 有 1 个缺失值，按完整病例分析，n 会相应减少。
- `nitrate_mg_L` 有 1 个缺失值，按完整病例分析，n 会相应减少。
- 删除 1 条整行重复记录（口径：所有列完全相同）。
- 单位来自列名解析，未在列名中出现的单位需要人工对照数据字典确认。

## 11. 复现说明

- 环境：Python 3.12.4 · numpy 2.3.2 · pandas 2.3.1 · matplotlib 3.10.9 · seed 20240101
- 命令：`python3 /skills/weekly-skill/scripts/pipeline.py --input-dir /input -o /app/output --pretty`
- 步骤状态与断点：`/app/work/state.json`、台账 `ledger.json`
- 中间结果：`tables/descriptive.csv`、`figures/*.pdf|png`、`report.md`
- 报告中的每个数字都能在 `result.json` 的 `report.numbers` 里找到来源路径。

## 12. 数字索引（报告中的每个数字与其来源）

| 数字 | 值 | 来源（result.json 路径） |
|-|-|-|
| `n_rows_in` | 38 | `cleaning.n_rows_in` |
| `n_rows_out` | 37 | `cleaning.n_rows_after_dedup` |
| `n_dups` | 1 | `cleaning.n_duplicate_rows` |
| `n_missing_total` | 3 | `cleaning.per_column#sum` |
| `n_tables` | 2 | `import.tables_found` |
| `n_dict_fields` | 6 | `data_dictionary.n_fields` |
| `n_documented` | 6 | `data_dictionary.n_documented` |
| `n_undocumented` | 0 | `data_dictionary.n_undocumented` |
| `n_violations` | 1 | `quality_control.dictionary_check.n_violations` |
| `n_rows_violating` | 1 | `quality_control.dictionary_check.rows_affected` |
| `n_outlier_rows` | 2 | `quality_control.outlier_flag.n_flagged_rows` |
| `n_outlier_cells` | 2 | `quality_control.outlier_flag.n_flagged_cells` |
| `n_figures` | 2 | `figures` |
| `n_comparisons` | 4 | `inference.group_comparisons` |
| `p_1` | 3.34682e-05 | `inference.group_comparisons[1].test.p` |
| `stat_1` | 20.6098 | `inference.group_comparisons[1].test.H` |
| `es_1` | 0.5639 | `inference.group_comparisons[1].effect_size.epsilon_squared` |
| `padj_1` | 3.34682e-05 | `inference.group_comparisons[1].p_after_family_correction` |
| `p_2` | 5.68929e-07 | `inference.group_comparisons[2].test.p` |
| `stat_2` | 28.759 | `inference.group_comparisons[2].test.H` |
| `es_2` | 0.8109 | `inference.group_comparisons[2].effect_size.epsilon_squared` |
| `padj_2` | 1.13786e-06 | `inference.group_comparisons[2].p_after_family_correction` |
| `p_3` | 2.39071e-14 | `inference.group_comparisons[3].test.p` |
| `stat_3` | 93.9149 | `inference.group_comparisons[3].test.F` |
| `es_3` | 0.8506 | `inference.group_comparisons[3].effect_size.eta_squared` |
| `padj_3` | 7.17213e-14 | `inference.group_comparisons[3].p_after_family_correction` |
