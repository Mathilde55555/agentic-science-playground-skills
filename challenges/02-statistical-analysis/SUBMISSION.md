# 提交说明 — research-stats（统计分析与结果解读，v2.0）

## 好任务

科研数据进不了报告，往往不是因为不会算，而是因为算出来的数字不可信、不可复现、
也没说明能不能用：数据字典放在那里没人读，`-999` 被当成真实测量值，缺失格被均值一填了事，
重复行让样本量凭空变大，三组数据直接扔进 ANOVA，**两组比较被当成三组处理、给不出差值区间**，
**同一批受试者的前后测被当成两批独立样本**，正态性和方差齐性从没检查，
报告里只有 p 值没有效应量和置信区间，p=0.04 被写成"证明有效"，数据库里数值存成 TEXT 也没人交代。

这道题要求把**描述统计 → 假设检查 → 检验选择 → 效应量 → 置信区间 → 结果解释**做成
一个可被 Agent 调用、可被他人复跑、失败时说得清哪里失败的 Skill。
验收标准是"数字对不对、口径说不说得清、别人能不能复算出同一组数"，
这正是科研数据分析里最容易被跳过、又最需要被固定下来的部分。

## 好作品

**结构**（`SKILL.md` 为入口）：

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 触发条件、运行契约、流程、字段语义、方法决策表、异常矩阵、自查、边界 |
| `scripts/run_analysis.py` | 主流水线：一条命令读完 `/input` 并写满 `/app/output` |
| `scripts/stats_core.py` | 统计内核：描述、假设检验、效应量+bootstrap CI、多重比较、检验选择、配对检验 |
| `scripts/dictionary.py` | **读数据字典**（CSV/TSV/JSON 或 `case.json` 内联；中英列名别名）：标签、单位、范围、允许值、缺失码、必填；覆盖率与单位优先级 |
| `scripts/figures.py` + `figures/figcore.py` | 箱线面板与分组直方图：图型理由、图注（含 n 与误差线定义）、PDF 矢量 + 300 dpi PNG |
| `scripts/verify_contract.py` | 独立复核：契约字段、图件与图注、从清洗表重算 n/均值/中位数、**字典覆盖率、QC 未改数据、区间与检验一致、配对检出必有配对分析** |
| `templates/` | `plan` 模板、`result` schema、数据字典模板（含 range/values/missing_codes/required） |
| `tests/` | 3 个测试文件共 **120 条断言**：与 SciPy 交叉验证 t/F/H/χ²/配对 t、回归、契约映射、字典解析、两组分支、配对检出、一致性自检 |
| `examples/` | 两个带注入故障的合成 demo（分组比较 + 配对前后测）、示例输出、朴素基线 |

**用法**：

```bash
python3 /skills/weekly-skill/scripts/run_analysis.py --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_contract.py --input-dir /input --out /app/output
```

**输入**：`/input/case.json`（`case_id`、`output_contract`）、`task.md`、CSV/TSV/SQLite 数据表
（自动挑主表）、**可选数据字典**、可选 `plan.json`。
**输出**：`result.json` + `tables/*.csv` + `figures/*` + `run.log` + `selfcheck.json` + `plan.json`。

**关键流程**（每一步都留痕）：

1. **读字典**：先找 `data_dictionary.*` / `fields.*` / `codebook.*` 或 `case.json` 里的字典；
   字典文件不当数据表（记 `input.files_skipped`）。**字典声明的单位优先于列名解析**，
   范围/枚举/必填/单位冲突逐列检查，**只记录不改数据**（`dictionary_check.mutated_data: false`），
   违反项带计数与示例。
2. **清洗**：缺失码（内置词表 **+ 字典声明的缺失码**）→ NaN，**不填补**；
   `1,250`、`7,4`、`1 480.0` 按分隔符约定显式解析；整行去重并报数；
   异常值只标注（Tukey 1.5×IQR、MAD z>3.5），每个比较附"剔除异常后重算"的敏感性结果。
3. **假设检查**：每组 Shapiro–Wilk；Levene（Brown–Forsythe）。
4. **选检验**：**两组走两样本分支**（Student t / Welch t / Mann–Whitney；非正态且 n≥30 用 Welch t），
   ≥3 组走 ANOVA / Welch ANOVA / Kruskal–Wallis；某组方差为 0 → 改秩检验；全同 → `zero_variance`。
   理由写进 `why`。
5. **两组给差值**：t 检验给 `mean_difference`（估计、95% CI、方向、单位）与 `practical_significance`
   （各水平均值、最大均值差、效应量量级、`min_important_difference: null`）；
   秩检验只给 U、中位数与 rank-biserial，并写明"秩检验不支持均值差区间"——不编区间。
6. **配对结构**：自动识别长表（id 列 ≥10 受试者 × 两水平因子各出现一次）与宽表
   （`_pre/_post`、`_before/_after`、`_t0/_t1`、`_1/_2`、`_前/_后` 等列名对）；
   检出后检验**差值**正态性 → 配对 t（均值差 + 95% CI）或 Wilcoxon 符号秩，效应量 d_z + bootstrap CI；
   写 `paired_detection.evidence`；没检出就如实写原因并用独立样本检验（`plan.paired: false` 可关闭）。
7. **效应量**：Cohen's d / Hedges g、η²/ω²、ε²、rank-biserial、d_z、Cramér's V，全部带 bootstrap CI
   （B=2000，seed=20240101）；量级按 Cohen(1988) 惯例，口径写在 `effect_size_caliber`。
8. **置信区间**：均值与均值差用 t 区间，比例用 Wilson，相关用 Fisher z。
9. **一致性自检**：`consistency_ci_vs_test` 逐条核对"95% CI 是否排除 0"与"p<0.05"是否同向，
   不一致直接进 `mismatches` 并让 `verify_contract` 失败。
10. **多重比较**：事后 Holm、跨指标家族 Holm、相关家族 Holm，家族范围写在 `family`。
11. **图件**：分类×连续 → 箱线面板（原始点 + 均值 95% CI + 每组 n）；单变量 → 分组直方图
    （颜色 + 纹理双通道）；PDF 矢量 + 300 dpi PNG；每张图带 `why` 与含 `n=` 的 `caption`。
12. **可选分析**：`plan.json` 的 `regression`（OLS：系数、SE、t、p、95% CI、R²、调整 R²、F）。
13. **契约回填**：`output_contract` 键按同义词表映射到已有小节（`conclusions`←`interpretation`、
    `dictionary`←`data_dictionary`、`consistency`←`consistency_ci_vs_test`、
    `paired_structure`←`paired_detection` 等），映射写进 `contract_mapping`；
    `output_contract` 块里每个请求键都有条目（顶层已有则写指针），映射不到的列 `contract_missing` 并置 null。
14. **解释**：每条结论 = 检验 + 统计量 + df + p + 效应量量级 + 事后结果；两组给均值差与区间；
    配对给 n_pairs 与 d_z；固定写入"统计显著 ≠ 实际意义""相关不等于因果"。

**适用条件**：横断面/观测数据的组间比较、配对前后测、相关分析、描述统计；CSV/TSV/SQLite；
2–10 个分组水平；配对仅限**两个**时点。
**不适用**：三时点以上重复测量、混合效应/广义估计方程、生存分析、缺失机制建模、因果推断、样本量估算。

## 好效果

**demo A — 分组比较**（`examples/demo_case`，合成数据，51 行含 1 条重复、`NA`、`-999`、
1 个超范围值 pH=15.4、`7,4`、`1 480.0`、1 个空单元格；附 5 字段数据字典）：

| 项目 | 朴素基线 | 本 Skill v2.0 |
|---|---|---|
| 数据字典 | 不读 | 读 5 字段（单位/范围/枚举/缺失码/必填），覆盖率 5/5，字典文件不当数据表 |
| 行数 | 51（重复留着），4 格均值填补 | 51 → 50（去 1 重复并报数），0 填补 |
| 缺失码 `-999` | 当真实值 | 识别为缺失（内置词表 + 字典缺失码） |
| 约束检查 | 无 | pH=15.4 超 `[0,14]` → `out_of_range` 1 项（只记不改，`mutated_data: false`） |
| pH 组间差异 | ANOVA p = 0.256（非正态，**结论错**） | Kruskal–Wallis p = 3.27e-06（ε² = 0.506） |
| nitrate 组间差异 | ANOVA p = 0.441（**方向错**） | ANOVA p = 1.26e-15（η² = 0.775） |
| 检验选择 | 全部 ANOVA，无假设检查 | 每组 Shapiro + Levene；pH/hardness 非正态改秩检验，nitrate 走 ANOVA |
| 效应量 / CI | 无 | d、η²/ω²、ε² + bootstrap CI + 均值差 95% CI |
| 区间与检验一致 | 无 | `consistency_ci_vs_test` 3 项全部一致 |
| 图 | 无 | 箱线面板 + 分组直方图（PDF 矢量 + 300 dpi PNG），带 `why` 与含 n 的图注 |
| 数据库字段 | 不交代（读 SQLite 也不记类型） | SQLite 输入时 `database_fields` 给逐列 `declared_type`/`storage_classes`/`cleaned_dtype`/`numeric_stored_as_text`，并记 `sql_queries`（8 条 SQL 与返回行数）；实测把数值列声明成 TEXT 会标出 `numeric_stored_as_text: true` 并在清洗阶段解析成数值 |
| 复现证据 | 无 | `sources` sha256、`change_log`、`run.log`、`environment`、seed |
| 自检 | 无 | `selfcheck` PASS；`verify_contract` ok（50 项） |

**demo B — 配对前后测**（`examples/paired_demo`，合成数据，24 名受试者 × 2 个时点 = 48 行长表）：

```bash
python3 scripts/run_analysis.py --input-dir examples/paired_demo -o /tmp/paired_out --pretty
```

- **自动检出配对**：`paired_detection` = `{mode: "long", subject: "subject_id", within: "visit",
  levels: ["pre","post"], n_subjects: 24, evidence: "24 subjects appear exactly once in each of the
  two levels of visit"}`；`plan.json` 里没写过任何 paired 配置。
- **biomarker**：配对 t，n_pairs = 24，**pre − post = −5.40 ng/mL，95% CI −6.92 ~ −3.89**，
  p = 1.68e-07，**d_z = −1.51（bootstrap 95% CI −2.48 ~ −0.96）**——区间不含 0 与检验同向，
  `consistency_ci_vs_test` 5 项全部一致。
- **crp**（构造为无效应）对照：配对 t p = 0.53，d_z = −0.13，区间跨 0；两条结论一正一负，没有把"都没差"和"有差"混在一起说。
- 单位取自字典（`biomarker` = ng/mL、`crp` = mg/L）；`verify_contract` ok（44 项）。

**单元测试**：`tests/test_stats_core.py`（48）+ `tests/test_analysis_extra.py`（26）+
`tests/test_v2_blocks.py`（46）共 **120 条断言全过**——含与 SciPy 的 `ttest_rel`、`ttest_ind`
（含 `confidence_interval`）交叉验证、两组分支的均值差区间、秩检验不编区间、
一致性自检能抓出人为制造的矛盾、长表/宽表配对检出、独立数据不误判配对、字典中文别名与范围写法。

**可核验性**：`tables/tests.csv` 每个 p 值带检验名、统计量、df、效应量、CI 与家族校正后的 p；
`selfcheck.json` 用 pandas 从 `cleaned_table.csv` 重算 n/均值/中位数并逐项比对；
`verify_contract.py` 再独立核一遍契约字段、数字、字典覆盖率、区间一致性与配对检出。

**限制（如实）**：两个 demo 都是合成数据，用来说明接口与流程，**不是平台 3 个固定案例的结果**；
官方案例在本环境无法下载（`datasets: []`），所以没有官方白板对照；
配对只处理两个时点，自动检出要求"每个受试者恰好各一次"，多时点/缺失时点的重复测量需写 `plan`；
相关只做线性与秩相关，不做偏相关与因果推断；效应量量级是 Cohen(1988) 惯例，
"是否实际重要"需要领域给出的最小重要差异（案例未提供，`min_important_difference: null`）；
没有字典时单位只能由列名解析，必须人工核对——这些都写进 `uncertainty` 与 `characterization.json`。
