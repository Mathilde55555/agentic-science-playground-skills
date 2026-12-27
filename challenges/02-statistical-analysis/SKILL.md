---
name: research-stats
description: 对科研数据做可复核的统计分析与结果解读。用于需要描述统计、假设检验、效应量、置信区间、多重比较校正和结果解释的任务（两组/多组比较、配对前后测、相关分析、SQLite 或 CSV 导出表、带缺失值/异常值/重复记录的实验数据）。先读数据字典定单位与约束，再检查正态性与方差齐性选检验，自动识别两组与配对结构，不填补缺失、不把未检出当 0，每个结论都带效应量、区间、口径与一致性自检。
---

# research-stats — 统计分析与结果解读

一切数字由 `scripts/run_analysis.py` 计算并写入 `/app/output`，模型只负责读题、
必要时写 `plan.json` 补正分析计划、核对 `output_contract` 并向用户解释结果。
**不要手算统计量，不要在没有检查假设的情况下报 p 值。**

## 0. 何时触发

满足任一条件即用本 Skill：

- 输入里有一份数值表（CSV / TSV / SQLite 表）和"比较/差异/相关/描述"类问题；
- 问题里出现分组变量（site / species / treatment / cultivar / group）与若干测量列；
- 需要给出 n、均值/中位数、SD/IQR、p 值、效应量、置信区间；
- 数据带缺失码、异常值、重复行、数值被存成文本、或来自 SQLite 导出；
- 需要给结果配一张能说清分布的图（图型选择与图注也由脚本给）。

不适用：随机对照设计的样本量估算、生存分析、贝叶斯/混合效应模型、因果推断。
遇到这类需求，先说明超出范围，再给出可用的替代（见 §7）。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`、`/input/task.md`，以及同目录的数据表 / SQLite 文件 / 可选数据字典 |
| 工作目录 | `/app/work`（临时文件、备选 plan） |
| 输出目录 | `/app/output` |
| 必需交付 | `/app/output/result.json`，含 `case_id` 与 `case.json` 中 `output_contract` 的全部字段 |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |

主命令（一条就能跑完整套分析：清洗 → 描述统计 → 假设检查 → 推断 → 效应量 → 区间 →
图件 → 解释 → 契约字段回填）：

```bash
python3 /skills/weekly-skill/scripts/run_analysis.py --input-dir /input -o /app/output --pretty
```

`output_contract` 的字段若本脚本已有对应小节会自动映射（如 `conclusions` ←
`interpretation`、`tests` ← `inference`、`assumptions` ← `assumption_checks`），
映射关系写在 `output_contract.contract_mapping`；映射不到的在
`output_contract.contract_missing` 列出并置 null，由你按题面补齐。

## 2. 标准流程

1. **读题**（1–2 步）：读 `/input/case.json` 与 `/input/task.md`，记下
   `case_id`、`output_contract` 字段、问题问的是哪几列、分组变量是谁、单位口径。
   若题目只要"描述统计"或只要"两组比较"，就直接跑主命令的自动计划，它会覆盖描述统计与分组比较；
   若题目要求特定列对（如"只看含糖量与酸度的相关"），写 `plan.json`（见 §4）。
2. **跑分析**：`python3 /skills/weekly-skill/scripts/run_analysis.py --input-dir /input -o /app/output --pretty`
   - 自动识别主表（行数最多的表）、识别分组列（2–10 个水平的文本列或小整数编码列）、
     对每个数值列做"正态性 → 方差齐性 → 选检验"；
   - 输出 `result.json`、`plan.json`、`tables/*.csv`、`figures/*.png`、`run.log`、`selfcheck.json`。
3. **核对契约**：`python3 /skills/weekly-skill/scripts/verify_contract.py --input-dir /input --out /app/output`
   - 若报 `output_contract field missing: X`，把 `result.json` 里对应内容复制到 `X` 键下
     （例如题目要 `conclusions` 就用 `interpretation` 的内容），再跑一次校验，直到 `ok: true`。
4. **补齐解释**：`result.json` 的 `interpretation` 是逐条结论句；若题面还有额外问句
   （"能否写进报告""是否满足假设""需要人确认什么"），在 `result.json` 的
   `answer`（或 `output_contract` 指定字段）里逐问作答，引用已算出的数字，不新造数字。
5. **收尾**：确认 `selfcheck.result == "PASS"`，`status` 与实际情况一致（`success` /
   `partial` / `failed`），把限制写进 `uncertainty`。

## 3. 输出字段（`result.json`）

| 字段 | 内容 |
|---|---|
| `case_id` | 来自 `/input/case.json` |
| `status` | `success` / `partial`（有样本不足或有不可判定项）/ `failed`（读不到表）；清洗本身不再降级为 partial，记在 `status_notes` |
| `summary` | 一句话：多少行入、多少行去重后、做了几个比较 |
| `cleaning` | 每列 dtype、缺失数、分隔符修正数、无法解析数；整表重复行数与去重后行数 |
| `descriptive_statistics` | `overall` 与 `by_group`：n、n_missing、mean、sd、se、cv、min、max、median、q1、q3、iqr、skew、kurtosis、异常值摘要 |
| `inference.group_comparisons[]` | 每个结论：`assumption_check`（各组 Shapiro）、`variance_check`（Levene）、`chosen_test`、`why`、`test`（F/H/p/df，两组时为 t/df 或 U）、`effect_size`、`descriptives`、`posthoc`、`sensitivity_without_outliers`、`p_after_family_correction`；**两组时**另有 `mean_difference`（估计值 + 95% CI + 方向 + 单位）与 `practical_significance`（各水平均值、最大均值差、效应量量级、`min_important_difference: null`） |
| `inference.correlations` | 全部数值列两两 Pearson/Spearman + CI + Holm 校正；`family` 写明校正家族 |
| `inference.categorical_associations[]` | 卡方 + Cramér's V（含偏倚校正） |
| `effect_sizes` | η²/ω²、ε²、Cohen's d/Hedges g、rank-biserial，带 bootstrap CI |
| `confidence_intervals` | 组间差值的 95% CI、各列均值的 95% CI |
| `interpretation[]` | 逐条中文结论：检验、统计量、p、效应量大小、事后比较结果；两组时给均值差与 95% CI、量级、最大组间差；配对时给 n_pairs、差值、区间与 d_z |
| `data_dictionary` | 字典来源与格式、字段定义（标签/单位/范围/允许值/缺失码/必填）、`documented` 与 `undocumented` 列、`unused_entries`、`units`（**字典单位优先**） |
| `dictionary_check` | 逐列约束检查：`required_missing` / `out_of_range` / `out_of_domain` / `unit_conflict`，含计数与示例；`mutated_data: false`（**只记录不改数据**） |
| `paired_detection` | 配对结构从哪来：`mode`（`long` 长表 / `wide` 前后测列名 / `explicit` plan）、`subject`、`within`、`levels`、`n_subjects`、`evidence`；未检出时给 `reason` 并说明用了独立样本检验 |
| `paired_auto[]` | 每个数值结果的配对分析：`chosen_test`（配对 t / Wilcoxon）、`test`、`mean_difference`（估计 + 95% CI + 方向）、`effect_size_dz`（Cohen d_z + bootstrap CI）、`why` |
| `consistency_ci_vs_test` | 区间与检验的一致性自检：`checked`、`mismatches`、`ok`，规则"95% CI 不含 0 ⇔ p<0.05（同一检验同一 n）" |
| `database_fields` | SQLite 输入时出现：`sql_queries`（实际执行的 SQL 与返回行数）、逐列 `declared_type` / `storage_classes`（`typeof` 实际存储）/ `cleaned_dtype` / `numeric_stored_as_text` |
| `effect_size_caliber` | 效应量口径表：d/g 0.2-0.5-0.8、η²/ε² 0.01-0.06-0.14、|r| 0.1-0.3-0.5（Cohen 1988），并声明"量级是惯例、不是实际意义阈值" |
| `units` | 从列名解析出的单位与缺失比例；没有单位的列写明"未声明" |
| `figures[]` | `id`/`kind`/`files`（格式、dpi、是否矢量）/`caption`/`why`/`panels` |
| `assumption_checks` | 每个结果的 Shapiro、Levene、所选检验与理由（顶层汇总） |
| `methods` | 假设检验、检验选择规则、效应量口径、区间方法、多重比较、缺失与异常值处置 |
| `regression` / `paired` | 仅在 `plan.json` 指定时出现：OLS 系数表 / 配对检验结果（配对现在也会自动检出，见 `paired_auto`） |
| `tables` | 四张 CSV 的路径 |
| `uncertainty[]` | 重复行、高缺失、无法解析值、零方差、相关非因果、需人工确认 |
| `sources` / `change_log` / `selfcheck` / `environment` | 输入文件 sha256、处理步骤、复算结果、版本与随机种子 |

## 4. 方法规则（脚本内部的判定，不要绕过）

- **数据字典**：`data_dictionary.csv|json`、`fields.*`、`codebook.*` 或 `case.json` 的
  `dictionary`/`fields`/`data_dictionary` 都会被读（中英列名别名：字段/列名、含义、单位、
  取值范围、允许值、缺失码、必填）。**字典文件不会被当成数据表**（`input.files_skipped` 记录）。
  字典声明的单位优先于列名解析；单位不一致记 `unit_conflict`。
- **缺失**：`NA` `N/A` `NaN` `null` `-` `—` `?` `-999` `-9999` `ND` `未检测` 等 **+ 字典声明的缺失码**
  → NaN。**不填补**；按完整病例分析，报告 `n` 与 `n_missing`。
- **数值文本**：`1,250`（千分位）→ `1250`；`7,4`（小数逗号）→ `7.4`；`1 480.0`（空格千分位）→ `1480`；
  解析失败的保留并记入 `uncertainty`。
- **重复**：整行完全相同的记录只保留一条，并在 `cleaning.n_duplicate_rows` 与 `uncertainty` 里报数。
- **异常值**：Tukey 1.5×IQR 与 MAD z>3.5 **只标注、不删除**；每个比较都附
  `sensitivity_without_outliers`（剔除 IQR 异常后重算）供对照。
- **正态性**：Shapiro–Wilk（3≤n≤5000）/ D'Agostino（n>5000）；每组分别检验。
- **方差齐性**：Levene（Brown–Forsythe，中位数中心）。
- **检验选择**：
  - **2 组**（走两样本分支，不再套 ANOVA）：正态+方差齐 → Student t；正态+方差不齐 → Welch t；
    非正态且两组 n≥30 → Welch t（CLT，记原因）；非正态且小样本 → Mann–Whitney U。
    t 检验给 `mean_difference`（估计 + 95% CI + 方向 + 单位）；秩检验只给 U、中位数与
    rank-biserial，并在 `note` 里写明"秩检验不支持均值差区间"，不退而求其次编一个区间。
  - ≥3 组：全正态+方差齐 → 单因素 ANOVA；全正态+方差不齐 → Welch ANOVA；
    非正态且有一组 n<30 → Kruskal–Wallis。
  - 某组方差为 0 → 改用秩检验并记录；全部取值相同 → `zero_variance`，不做检验。
- **效应量**：2 组 Cohen's d + Hedges g；≥3 组 η²/ω²；Kruskal → ε²；Mann–Whitney → rank-biserial；
  配对 → Cohen's d_z（均值差/SD差）；分类 → Cramér's V。全部带 bootstrap CI（B=2000，seed=20240101）。
  量级标签按 Cohen(1988) 惯例，口径写在 `effect_size_caliber`。
- **配对结构自动识别**（`detect_paired`）：长表 = 一个 id 列（≥10 个受试者、每个受试者在两水平
  因子里各出现恰好一次）；宽表 = 两个数值列名只差 `_pre/_post`、`_before/_after`、`_t0/_t1`、
  `_d0/_d1`、`_1/_2`、`_前/_后` 之类标记。都找不到就如实写"未检出，用独立样本检验"。
  检出后先检验**差值**的正态性：通过 → 配对 t（均值差 + 95% CI），否则 Wilcoxon 符号秩；
  效应量 d_z + bootstrap CI。`plan.json` 里 `paired: false` 可关掉自动识别。
- **置信区间**：均值和均值差用 t 区间，比例用 Wilson，相关用 Fisher z。
- **多重比较**：组内事后两两比较 Holm；跨指标一族用 Holm（`p_after_family_correction`）；
  相关家族用 Holm（`pearson_p_holm`）。家族范围写在 `family` 字段里。
- **一致性自检**：`consistency_ci_vs_test` 逐个比对"95% CI 是否排除 0"与"p 是否小于 0.05"，
  不一致就写进 `mismatches` 并让 `verify_contract` 报错——区间与检验必须说同一件事。
- **不做**：不推断总体统计量、不做因果断言、不因 p 值改写结论强度。

**图件**（`scripts/figures.py`，随主命令自动出）：
分类 × 连续 → 箱线面板（原始点 + 均值 95% CI + 每组 n，面板标 A/B/C）；
单变量分布 → 直方图（可分组叠加，颜色 + 填充纹理双通道）。
PDF 矢量（嵌字体）+ 300 dpi PNG，单面板 89 mm / 2 面板 120 mm / 3 面板 180 mm。
每张图都有 `why`（为什么选它、否掉了哪些图型）和 `caption`（含 n 与误差线定义）。

若题面要求不同口径或额外分析，写 `plan.json` 并加 `--plan` 重跑，plan 会原样写进
`result.json`：

```json
{"group": "species", "outcomes": ["petal_length"], "alpha": 0.01,
 "correction": "holm", "posthoc": true, "correlations": false,
 "regression": {"y": "petal_length_cm", "x": ["petal_width_cm", "sepal_length_cm"]},
 "paired": {"a": "before", "b": "after"}}
```

- `regression`：OLS，输出系数、SE、t、p、95% CI、R²、调整 R²、F 检验（`result.regression`）。
- `paired`：对两列之差先做正态性检验，选配对 t 或 Wilcoxon，给均值差 95% CI 与 d_z
  （`result.paired`）。题目写明"配对/同一批样本前后测"时必须开这个开关。

## 5. 异常处置矩阵

| 情况 | 脚本行为 | 你（模型）要做的 |
|---|---|---|
| `/input` 没有可解析表 | `status=failed`，`reason=no_tabular_input` | 如实报告失败原因，不要造数 |
| SQLite 打不开 / 表为空 | 该表被跳过，`input.files` 保留原路径 | 说明查询/连接失败，给出已尝试的表名 |
| 数值在库里存成 TEXT | `database_fields` 标 `numeric_stored_as_text: true`，清洗阶段解析成数值 | 在回答里说明"库里是字符串，已按数值解析"，并给声明类型 |
| 某组 n<2 | 该比较 `status=insufficient_data` | 在回答里点明样本量不足，不给 p 值 |
| 组内方差为 0 | 改秩检验或 `zero_variance` | 说明改判原因 |
| 某列缺失 ≥30% | `uncertainty` 记 `high_missing` | 提醒完整病例分析的适用范围 |
| 数值无法解析（如带单位文本） | 计入 `n_unparseable` 并举例 | 在解释里列出，必要时人工核对原始记录 |
| 只有一列、无法比较 | 只出描述统计 | 不做检验，说明数据不支持推断 |
| 没有数据字典 | `data_dictionary.available=false`，单位退回列名解析 | 在回答里说明单位未声明、需人工核对 |
| 值超出字典范围 / 枚举 | 记 `out_of_range` / `out_of_domain`（只记不改） | 指出这几行需人工确认，不要自行删改 |
| 查到配对结构 | 自动改配对检验并写 `paired_detection.evidence` | 在回答里说明配对依据（哪个 id、哪两个时点） |
| 有前后测但没识别出配对 | `paired_detection.detected=false` + `reason` | 不要口头假定配对；要么说明原因，要么写 `plan.paired` 重跑 |
| 缺 scipy/numpy | `status` 字段出现 `unavailable` | 报告环境缺少统计库，说明未完成的部分 |

## 6. 自查清单（交付前）

```bash
python3 /skills/weekly-skill/scripts/run_analysis.py --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_contract.py --input-dir /input --out /app/output
python3 /skills/weekly-skill/tests/test_stats_core.py
python3 /skills/weekly-skill/tests/test_analysis_extra.py
python3 /skills/weekly-skill/tests/test_v2_blocks.py
```

- `verify_contract.py` 输出 `ok: true`，`problems: []`；
- `selfcheck.json` 的 `result` 是 `PASS`（从清洗表重算 n/均值/中位数，逐项比对）；
- `consistency_ci_vs_test.ok` 为 true（区间与检验一致），`checked` ≥ 1；
- 两组的比较：`mean_difference` 有估计、区间与方向；效应量有量级标签；
- 有字典时：`data_dictionary.n_documented + n_undocumented == 读入列数`，`dictionary_check.mutated_data == false`；
- `paired_detection` 有结论（检出/未检出 + 依据），检出时 `paired_auto` 非空；
- 每张图都有 `why` 与含 `n=` 的 `caption`，文件为 PDF + 300 dpi PNG；
- `output_contract.contract_missing` 为空（或已由你补齐）；
- 每个 p 值身边有：检验名、统计量、df、效应量、CI、样本量；
- 每个结论句都能在 `inference` 里找到对应数字；
- `uncertainty` 至少包含"相关非因果"这一条；
- 报告里的每一个数都能由 `tables/*.csv` 复算出来。示例：`python3 /skills/weekly-skill/scripts/verify_contract.py --self-test`。

## 7. 适用边界

- 适用：横断面/观测数据的组间比较、相关分析、描述统计；CSV/TSV/SQLite 导出；
  样本量 3 以上、分组 2–10 个水平。
- 不适用：三时点以上的重复测量与混合效应/广义估计方程（自动配对只处理**两个**时点）、
  生存分析、缺失机制推断（MAR/MNAR 建模）、因果效应估计、样本量估算。
- 边界说明要写进回答：**统计显著 ≠ 实际意义**；观测数据只能说"关联"，不能说"导致"；
  置信区间是估计的不确定性区间，不是个体取值范围。
