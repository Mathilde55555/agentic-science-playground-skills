# CHANGELOG — research-stats

## v2.0（本轮优化）

新增（对应题面点名的"缺失值/异常值/重复记录/统计假设/图表选择/代码运行/数据库字段"
与五个突破方向里 v1 薄弱的部分）：

- `scripts/dictionary.py`：读数据字典（`data_dictionary.csv|json`、`fields.*`、`codebook.*`
  或 `case.json` 内联），中英列名别名（字段/列名、含义、单位、取值范围、允许值、缺失码、必填），
  范围支持 `0-14`/`0 至 14`/`>= 0`/`<=14`，枚举支持 `; | , 、`；覆盖率、未用字段、单位冲突。
- `run_analysis.py`：**两组走两样本分支**（原来两组也被当成 k 组做 ANOVA）：Student t / Welch t /
  Mann–Whitney，t 检验给出 `mean_difference`（估计 + 95% CI + 方向 + 单位）与
  `practical_significance`（各水平均值、最大均值差、效应量量级、`min_important_difference: null`）；
  秩检验不编均值差区间并写明原因。
- **配对结构自动识别**：`detect_paired` 支持长表（id × 两水平因子）与宽表（pre/post 列名对）
  与显式 `plan.paired`；`_paired_one` 检验差值正态性 → 配对 t（均值差 + 95% CI）或 Wilcoxon；
  `effect_size_dz`（d_z + bootstrap CI）；结果写 `paired_detection` 与 `paired_auto`。
- **数据字典接入**：`DICT_UNITS` 让字典单位优先于列名解析；字典缺失码并入 `coerce_frame`；
  `dictionary_check_block` 做 `required_missing`/`out_of_range`/`out_of_domain`/`unit_conflict`
  检查，`mutated_data: false`；字典文件在 `discover` 里跳过并记 `input.files_skipped`。
- **一致性自检** `consistency_block`：95% CI 排除 0 ⇔ p<0.05，逐条核对两组、配对与相关，
  不一致进 `mismatches` 并让校验器失败。
- `verify_contract.py`：新增字典覆盖率加总、QC 未改数据、区间与检验一致、配对检出必有分析、
  两组必有差值（t 检验必有区间）等检查（demo 下 26 → 50 项）。
- `effect_size_caliber`：效应量口径表；`stats_core.magnitude_label` 增加 rank-biserial 分级。
- 契约块：`output_contract` 里为每个请求键都写条目（指针），新增同义词
  `dictionary`/`consistency`/`paired_structure`/`qc`/`paired` 等。
- 状态语义：清洗不再把 `status` 降级为 `partial`，改为记 `status_notes`；`partial` 只留给
  样本不足与不可判定项。
- 示例：`examples/demo_case` 增加 `data_dictionary.csv` 与 1 个超范围 pH 值；
  新增 `examples/paired_demo`（24 受试者 × 2 时点长表）与 `examples/expected_paired/`；
  `templates/data_dictionary_template.csv` 补齐 range/values/missing_codes/required。
- **SQLite 字段交代**：`load_sqlite` 现在逐表记 `sql_queries`（`sqlite_master`、`PRAGMA table_info`、
  每列 `typeof`、`SELECT *`，各自返回行数），主结果新增 `database_fields`：逐列
  `declared_type` / `storage_classes` / `cleaned_dtype` / `numeric_stored_as_text`；
  `verify_contract` 在 SQLite 输入下要求查询日志与类型记录齐全。
- 测试：新增 `tests/test_v2_blocks.py`（46 条断言），合计 48 + 26 + 46 = **120 条**。

修复：

- `magnitude_label(..., "rb")` 原来返回空字符串，秩检验的效应量量级显示为空。
- `_parse_range` 旧写法把 `0-14` 的连字符当负号（沿用上一轮修复的同一处逻辑）。
- 配对长表的水平顺序原先按字典序（`post` 排在 `pre` 前，差值方向反着写），改为按出现顺序。
- `coerce_frame` 只认内置缺失词表，字典声明的自定义缺失码（如 `-99`、`未测`）会被当成有效值。

## v1.1

- 新增 `scripts/figures.py`：箱线面板（原始点 + 均值 95% CI + 每组 n + 面板编号）与
  分组直方图（颜色 + 填充纹理双通道）；PDF 矢量 + 300 dpi PNG；每张图带 `why`
  （图型选择与被否掉的替代）和含 n / 误差线定义的 `caption`。
- 新增 `scripts/figcore.py`：主题（8 pt 基准、去上右边框、点线网格）、Okabe-Ito 配色、
  灰度亮度差检查、mm 画布与导出。
- 新增 `regression`（OLS：系数、SE、t、p、95% CI、R²、调整 R²、F 检验）与
  `paired`（差值正态性 → 配对 t / Wilcoxon，均值差 CI、d_z）两个 plan 开关。
- 新增 `assumption_checks`、`methods`、`tables` 三个顶层小节。
- 新增 `apply_contract()`：按同义词表把 `output_contract` 的缺失键映射到已有小节，
  映射写入 `output_contract.contract_mapping`，映射不到的列在 `contract_missing` 并
  置 null + 追加 `uncertainty`，不编数字。
- `verify_contract.py` 增加图件存在性、`why`、图注含 `n=`、`assumption_checks`/`methods` 检查。
- 新增 `tests/test_analysis_extra.py`（26 条断言：回归系数/CI/F、配对块、契约映射）。


## v1.0

- `scripts/stats_core.py`：描述统计（含缺失计数、偏度峰度、IQR/MAD 异常值）、
  Shapiro/D'Agostino、Levene、Welch/Student t、Mann–Whitney、配对 t/Wilcoxon、
  ANOVA/Welch ANOVA/Kruskal–Wallis、事后两两比较（Holm）、Cohen's d/Hedges g、
  η²/ω²、ε²、rank-biserial、Cramér's V、Pearson/Spearman（Fisher z CI）、
  均值 CI、Wilson CI、Holm/BH 校正、检验选择规则（`decide_two_group` / `decide_k_group`）。
- `scripts/run_analysis.py`：输入发现（CSV/TSV/SQLite）、清洗（缺失码、五种分隔符约定、
  重复行）、自动计划与 `plan.json` 覆盖、逐比较假设检查、家族校正、解释句生成、
  箱线图、`result.json` / `tables/*.csv` / `run.log` / `selfcheck.json`。
- `scripts/verify_contract.py`：契约字段 + 从清洗表重算 n/均值/中位数 + 产物存在性；
  带 `--self-test`。
- `tests/test_stats_core.py`：48 条断言，t/F/H/χ² 与 SciPy 交叉验证，BH 与
  `scipy.stats.false_discovery_control` 对齐。
- `templates/`、`examples/demo_case`、`examples/expected`、`examples/baseline_naive.py`。

### 已修的两个坑（记录在案）

1. 类别列以整数 1/2/3 存储时被当成数值结果变量 → 自动计划选不到分组，比较数变 0。
   现在 2–10 个取值的整数列也进入分组候选，且不再作为结果变量和相关家族成员。
2. 某组方差为 0 时 Welch ANOVA 的分母为零、p 为 NaN → 现在改判秩检验并记录，
   全部取值相同则返回 `zero_variance` 不出检验；输出前统一把 NaN/inf 清洗为 null。

### 已知限制

- 自动计划只做组间比较与相关；配对检验、回归、生存分析需要显式调用。
- 单位只从列名解析提示，无法从数据本身判定。
- 缺失按完整病例处理，不做 MAR/MNAR 建模。
- 图只出箱线图；没有 matplotlib 时跳过并记录。
