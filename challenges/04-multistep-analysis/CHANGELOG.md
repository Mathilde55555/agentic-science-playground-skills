# CHANGELOG — research-pipeline

## v3.0（本轮优化）

把契约适配从"跑 Skill 的 Agent 现编"改成脚本承担，并把输入发现从"认文件名"改成"清单 + 内容 + 任务书"。

- 新增 `scripts/contract_fill.py`：读 `case.json` 的 `output_contract`（列表/字典/字典列表三种写法），
  逐键解决——已有键保留、异名键走 `SYNONYMS`、陌生键走 `PATTERNS` 生成
  （`answer`/`questions`/`methods`/`reproducibility`/`artifacts`/`summary`/`numbers`/`figures`/`steps`）、
  再不认识的键给通用兜底并标 `contract.unrecognised`。来源逐键写进 `result.contract.filled`。
  生成器只引用已注册数字与已有字段，`answer.numbers` 即 `report.numbers`。
- 流水线新增第 10 步 `contract`（8/10 步 → **11 步**）；`result.json` 新增 `narrative`
  （报告正文五节）与 `contract`（填充台账）；`output_contract` 块镜像每个请求键。
- 主流程 `payload(ctx)` 抽出：`step_contract` 与 `main` 用同一个对象填契约与写文件，二者不会再分叉。
- `step_import` 新增 `inventory`（每个文件的字节数与判定类型）、按内容嗅探
  （SQLite 文件头 / 首行分隔符，`.dat`、`.bin`、无后缀也能读）、`import.task`
  （`parse_task_md`：提到的列、分组线索、问句、点名的输出键）与 `contract_keys_requested`。
- `_group_col` 增加"任务书提到"的次级排序位（在"文本列 + 每水平 ≥2 观测"之后），
  例：`按 site_code 分组比较 pH` 必然选中 `site_code`。
- `verify_pipeline` 新增契约检查（`output_contract` 每个键非空）与 `contract` 步的顺序校验（50 → 56 项）。
- 测试：`tests/test_pipeline.py` 61 → **94 条断言**（契约别名/模式/兜底/幂等、task.md 解析、
  文件清单与类型判定、分组列受任务书影响）。

## v2.0（本轮优化）

新增（四类新的可核查工作，对应题目点名的检查点）：

- `scripts/dictionary.py`：读数据字典（`data_dictionary.csv|json`、`fields.*`、`codebook.*`，
  或 `case.json` 的 `data_dictionary`/`fields`/`dictionary`），英/中列名别名都认
  （column/字段、unit/单位、range/取值范围、values/允许值、missing_codes/缺失码、required/必填）；
  范围支持 `0-14`、`0 至 14`、`>= 0`、`<=14`、`min/max`；枚举支持 `; | , 、`；
  输出字段覆盖率、未覆盖列、未用到的字典字段、缺失码、字典单位与列名单位的冲突。
- `scripts/qc.py`：**字段约束检查**（`required_missing` / `out_of_range` / `out_of_domain` /
  `unit_conflict`，只记录不改数据）与**离群标记**（Tukey 1.5×IQR 逐列，标记不删除；
  n<8 或 IQR=0 明确跳过并给原因）；`accounting` 行数台账。
- `scripts/chart_select.py`：**图表选型规则**（按分组水平数、每组观测数、连续变量个数），
  每条决定带 `reason` 与 `rule.not_when`；新增 `bar_counts` 计数柱状图。
- `scripts/pipeline.py`：新增 `dictionary`、`qc` 两个步骤（8 步 → 10 步）；
  `infer` 增加**剔除离群后的敏感性重算**（`sensitivity.p` 与 `conclusion_changes`）；
  `import` 增加 **SQL 查询日志**（`sqlite_master`/`PRAGMA table_info`/`SELECT *` 逐条记录）
  与 `declared_types_all`、`files_skipped`（数据字典文件不再被当成数据表）；
  `verify` 增加 QC 台账、字段覆盖率加总、图表选型与出图一致性三类检查；
  `result.json` 增加 `data_dictionary`、`quality_control`、`chart_selection` 三块；
  报告模板 10 节 → 12 节（新增"数据字典与字段覆盖""质量检查：字段约束与离群值"与选型理由）。
- `tests/test_pipeline.py`：24 → **61 条断言**（字典解析/覆盖率、约束检查、离群规则、选型规则）。
- `templates/field_dictionary_template.csv` 补齐 `range/values/missing_codes/required` 列。

修复（本轮实测发现）：

- `_parse_range("0-14")` 曾把连字符当成负号，解析成 `(0, -14)` → 改为先按分隔符切分，
  并支持单边范围与 `至`。
- `step_dictionary` 在 `align` 之前运行而 `ctx["df"]` 尚未建立 → 改用主表 `ctx["tables"][0]["df"]`。
- `step_qc` 的 `if d / else` 分支被上一次改动拆成悬空 `else`，导致约束检查结果被恒定为
  "无字典"空结果 → 合并分支。
- 分组列挑选会被近乎唯一的日期列抢走（水平数更多者胜）→ 改为"水平全覆盖优先、水平数少者优先"，
  现在稳定选中 `site_code`。
- 数据字典 CSV 会被 `import` 当成数据表分析 → 在 `import` 跳过并记 `files_skipped`。
- `examples/baseline_naive.py` 取字典排序第一张 CSV，会误读字典 → 改为取最大表（对基线更公平）。

## v1.0

- `scripts/pipeline.py`：8 步编排（import/align/clean/describe/infer/figures/report/verify）、
  步骤台账、`--resume`/`--force` 断点续跑、失败即停、失败时写出"未完成报告"、
  `result.json` 聚合。
- `scripts/report_builder.py`：`Numbers` 数字注册表（`raw`/格式化两种呈现）、模板渲染、
  台账/描述统计/统计结果/图件/数字索引五类表格渲染、正文数字校验（切掉索引小节）。
- `scripts/verify_pipeline.py`：契约字段、台账算术、报告正文数字、数字 `source` 路径解析、
  图件文件、描述统计复算；带 `--self-test`。
- `scripts/stats_core.py`、`scripts/figcore.py`：统计与绘图内核（同系列前作复用）。
- `tests/test_pipeline.py`：24 条断言。
- `templates/`（报告模板、result schema、字段字典模板）、`examples/demo_case`（两表对齐 demo）、
  `examples/expected`（report/result/ledger 文本快照）。

### 过程中修掉的坑

1. 报告里 `{{ALIGNMENT}}` 一类小节占位符被数字渲染器当成未知 key 报错 → 改为先用
   `ctx["sections"]` 替换小节占位符，再做数字渲染；主流程拆成"前 6 步 → 组装小节 → 后 2 步"。
2. 数字校验一开始把"数字索引"小节也算进去，导致注册数字总能"找到"（校验形同虚设）→
   校验前先按 `## 10. 数字索引` 切掉索引，只查正文；立刻暴露出表格与注册表格式不一致的问题，
   随后把注册值改成 `raw` 呈现，使正文与表格逐字一致。
3. `stat_i`/`es_i` 的 `source` 指向整个 `test`/`effect_size` 字典而不是标量 → 校验器报
   "value != source value"，改为指向 `.F`/`.H`/`.eta_squared`/`.epsilon_squared` 具体字段。
4. 查表字段 `elevation_m` 在每个组内恒定，被当成可比较变量并触发 Welch ANOVA 除零 →
   现在先检测"组内恒定列"，只做描述统计、不检验，并在结论里改写成"查表字段，不做组间检验"。
5. `import`/`align` 两行的台账 `rows_in` 是 None → 用上一步 `rows_out` 或本步 `n_rows` 补齐，
   表格里 None 渲染为 `—`。

### 已知限制

- 只支持单分组因子；多因子/交互作用不建模。
- 连接只做左连接，且要求副表连接键唯一完整；一对多不做聚合。
- 描述统计与复算只抽查前 6–8 列（用于控时长），完整数字在 `result.json` 里。
- 不生成 Word/PDF 报告，只出 Markdown（避免二进制与字体依赖）。
