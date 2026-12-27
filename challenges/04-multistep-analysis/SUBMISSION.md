# 提交说明 — research-pipeline（科研多步骤数据分析，v3.0）

## 好任务

科研人员交给 Agent 的不是一道干净的编程题，而是一批原始表格加一句话：
"这份实验记录里缺失和重复怎么处理、几个组之间有没有差异、结果画什么图，最后给我一份能放进组会材料的说明"。
真实形态是**多步骤编排**：导入、核对字段、清洗、统计、出图、写报告，每一步都依赖上一步的产物，
任何一步口径走偏，后面的数字与图形整体失真。

现有方案的典型失败不是算错，而是**接不上**：数据字典被当成普通 CSV 或干脆没读、
副表被忽略、字段对不齐、`-999` 当真实值、缺失整行静默删除、不去重、
不做假设检查、异常值要么不管要么悄悄删掉、图型一套模板套所有数据、
报告里的数字是手打进去的（改一次数据就要重打一遍）、清洗掉了多少行说不清、失败之后只能从头再来。

这道题要的是一个能把这条链**串通、留痕、可回算**的 Skill：
先读数据字典并逐列做约束检查（范围/枚举/必填/单位），每一步都有台账（行数进出、规则、耗时、错误），
离群只标记不删除并给出剔除后的敏感性重算，出什么图由数据形态按规则决定并写下理由，
报告里的每个数字都能回溯到结果字段，任何一步失败都能定位并从断点继续。
它的价值在于可检查——换一个人、换一份同结构的数据，应当跑出同样一套数字与同一份报告。

## 好作品

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 触发条件、运行契约、标准流程、字段语义、步骤规则、异常矩阵、自查、边界 |
| `scripts/pipeline.py` | **10 步**编排器：import → **dictionary** → align → clean → **qc** → describe → infer → figures → report → verify；带 `--resume` 断点、失败即停、失败时写出"未完成报告" |
| `scripts/dictionary.py` | **读数据字典**（CSV/TSV/JSON 或 `case.json` 内联，中英列名别名都认）：字段标签、单位、取值范围（`0-14`/`0 至 14`/`>= 0`/`<=14`）、允许值（`;|,、` 分隔）、缺失码、必填；输出字段覆盖率、未覆盖列、未用到的字典字段、单位冲突 |
| `scripts/qc.py` | **字段约束检查**（required_missing / out_of_range / out_of_domain / unit_conflict，只记录不改数据）+ **离群标记**（Tukey 1.5×IQR 逐列，标记不删除；n<8 或 IQR=0 明确跳过）；每列给 Q1/Q3/IQR/边界与示例 |
| `scripts/chart_select.py` | **图表选型规则**：按分组水平数、每组观测数、连续变量个数选 box_panel / scatter / bar_counts / 只出表；每条决定带 `reason` 与 `rule.not_when` |
| `scripts/contract_fill.py` | **契约填充**：`case.json` 请求的每个输出键都由脚本自己填好——已有键保留、异名键按同义词指向已有小节、陌生键按名字模式生成（`answer`/`questions`/`methods`/`reproducibility`/…），再不认识的键给通用兜底；每个键的来源写在 `result.contract` |
| `scripts/report_builder.py` | 数字注册表 `Numbers`（正文数字必须先注册才能写进模板）+ 台账/描述统计/统计结果/图件/数字索引五类表格渲染 + 正文数字校验 |
| `scripts/verify_pipeline.py` | 独立校验：契约字段、**台账算术**、报告正文数字（切掉索引小节）、`source` 路径解析、图件文件、描述统计复算 |
| `scripts/stats_core.py` | 假设检查、效应量、置信区间、Holm 校正 |
| `scripts/figcore.py` | 主题、Okabe-Ito 配色、mm 画布、PDF/PNG 导出 |
| `templates/` | 报告模板（12 节，含字典与 QC 两节）、`result` schema、字段字典模板（含 range/values/missing_codes/required） |
| `tests/test_pipeline.py` | **94 条断言**（数字注册表、索引剔除、台账渲染、源路径解析、字典解析与覆盖率、约束检查、离群规则、图表选型规则、**契约填充的别名/模式/兜底/幂等、task.md 解析、文件清单与嗅探**） |
| `examples/` | 两表对齐 demo、示例输出（report/result/ledger 文本快照）、朴素基线 |

**用法**：

```bash
python3 /skills/weekly-skill/scripts/pipeline.py --input-dir /input -o /app/output \
        --work /app/work --pretty
python3 /skills/weekly-skill/scripts/verify_pipeline.py --input-dir /input --out /app/output
# 断点续跑（某步失败修好后，不重跑已完成步骤）
python3 /skills/weekly-skill/scripts/pipeline.py --input-dir /input -o /app/output --work /app/work --resume
```

**输入**：`/input/case.json`、`task.md`、1–3 张 CSV/TSV/SQLite 表。
**输出**：`report.md`（10 节，含数字索引）、`result.json`（步骤台账 + 全部结构化结果 +
`report.numbers` + `selfcheck`）、`ledger.json`、`tables/descriptive.csv`、
`figures/*.pdf|png`、`run.log`。

**契约适配改为脚本承担（本轮新增）**：

- `contract` 是流水线的第 10 步（11 步全链），**不再依赖跑 Skill 的 Agent 现编**：
  `contract_fill.py` 读 `case.json` 的 `output_contract`（列表 / 字典 / 字典列表三种写法都认），
  逐键解决，`result.contract.filled[key]` 写明"原本就有 / 别名于 X / 由模式生成"，
  `contract.missing` 为空即所有请求键都有内容；认不出名字的键进 `contract.unrecognised`，
  内容为通用兜底并带 `note`，不会留 `null`。
- 别名表覆盖 `conclusions`/`findings`/`limitations`/`numbers`/`tests`/`cleaning`/`dictionary`/
  `chart_choices`/`ledger` 等常见叫法；生成器覆盖 `answer`（组装 headline + 逐条发现 + caveats +
  open_questions + 已注册数字 + 复现命令）、`questions`、`methods`、`reproducibility`、
  `artifacts`、`summary`。
- 生成器**只引用已注册的数字与已有字段**，不新算任何数；`answer.numbers` 就是
  `report.numbers` 的 key→text。
- 新增 `result.narrative`（报告正文五节：结论/不确定性/对齐/选型/复现），供 `conclusions` 这类键直接引用。
- 命令行的 `--check` 只报告不写：`python3 scripts/contract_fill.py --out /app/output --input-dir /input --check`，
  `ok: true` 表示契约无缺口。

**输入发现改为"清单 + 任务书"（本轮新增）**：

- `import.inventory` 列出输入目录里**每个文件**（字节数 + 判定类型：delimited / sqlite / json / document）；
  判定按内容：SQLite 看文件头 `SQLite format 3`（`.bin` 也能读），文本看首行分隔符
  （`.dat`、无后缀也能读）；`case.json`/`plan.json`/`task.md`/`README.md`/`*.md`/`*.yaml` 只读不解析为表。
- `task.md` 被解析成 `import.task`：提到的列、挨着分组词提到的分组列、问句条数与前 8 句、
  被点名的输出键；`_group_col` 把任务书点名的分组列排在前面（在"文本列 + 每水平 ≥2 观测"之后）。
- 实测：一份 `.dat` 文本表 + 一个扩展名为 `.bin` 的 SQLite 库 + 一句"按 site_code 分组比较 pH"的任务书，
  两个表都被读进来、分组列选中 `site_code`、`selfcheck ok`。

**关键流程**：

1. **import**：**先做文件清单与内容嗅探**，再读 CSV/TSV/SQLite（编码回退、分隔符嗅探、`PRAGMA table_info` 记声明类型，
   并把 `sqlite_master`/`PRAGMA`/`SELECT *` 逐条写进 `sql_queries` 查询日志），
   列名归一，从列名解析单位，主表 = 行数最多者；**数据字典文件不会被当成数据表**
   （`import.files_skipped` 记录）。
1b. **dictionary**：读案例给的数据字典，得到逐列规范；覆盖不到的列标 `undocumented`
   （仍分析，但置信度低），字典里有而未出现的字段、单位冲突也都记下来。
2. **align**：比较各表共享列；副表有唯一完整共享列则作连接键左连接，报新增列与未匹配行数；
   无可用键则记冲突。**组内恒定的列（查表字段）只描述不检验。**
3. **clean**：缺失码（内置词表 **+ 字典声明的缺失码**）→ NaN（不填补）；
   `1,250`/`7,4`/`1 480.0` 按分隔符约定解析；整行去重并记 `rows_dropped`。
3b. **qc**：按字典做约束检查（**只记录不改数据**，`mutated_data: false`）；Tukey 1.5×IQR
   标记离群（**只标记不删除**），记每列 Q1/Q3/IQR/边界与示例；`accounting` 给出
   "入/去重/出、涉违规行、涉离群行、QC 删除 0 行"的完整台账。
4. **describe / infer**：Shapiro + Levene 决定检验；某组方差为 0 改秩检验；
   效应量带 bootstrap CI；事后与跨指标家族均用 Holm 校正；
   **敏感性重算**——同一检验在剔除 IQR 标记的离群行后重算，给出 `sensitivity.p` 与
   `conclusion_changes`；分组列按"2–8 水平、每水平 ≥2 观测、水平数更少优先"挑选
   （近乎唯一的日期/编号列不会抢位）。
5. **figures**：按 `chart_select.py` 的规则选图型（箱线面板 / 散点 / 计数柱状 / 只出表），
   每条决定写下理由与不适用情形；单位用字典声明的单位；PDF 矢量 + 300 dpi PNG。
6. **report**：数字由注册表填入模板，表格由 results 直接渲染，末尾附数字索引（key → 值 → 路径）。
7. **verify**：台账算术、**QC 台账（不得删行）**、**字段覆盖率加总**、**图表选型与出图一致**、
   正文数字、源路径、图件、复算共八类检查。

**适用条件**：1–3 张表、单分组（2–8 水平）、横断面数据的完整分析链。
**不适用**：时间序列/生存分析/混合效应/因果推断/实验设计与论文写作；配对设计需显式调用内核。

## 好效果

**demo 对照**（`examples/demo_case`，合成数据：`measurements.csv` 38 行 +
`site_lookup.csv` 3 行查表 + **`data_dictionary.csv` 6 个字段定义**，注入 1 条重复、`NA`、`-999`、
空单元格、`7,4`、`1 480.0`、以及 1 个越界值 pH=15.4）：

```bash
python3 scripts/pipeline.py --input-dir examples/demo_case -o /tmp/demo_out --work /tmp/demo_work --pretty
python3 scripts/verify_pipeline.py --input-dir examples/demo_case --out /tmp/demo_out
python3 examples/baseline_naive.py examples/demo_case
```

| 项目 | 朴素基线 | 本 Skill v2.0 |
|---|---|---|
| 数据字典 | 不读，字典文件反而被当成第一张表 | 识别并解析 6 个字段（单位/范围/枚举/缺失码/必填），**字典文件不参与分析**（`files_skipped` 记录）|
| 用到的表 | 3 个文件里只用 1 张，查表字段丢失 | 左连接 `site_code`，新增 3 列，未匹配 0 行；对齐后新增列标为"字典未定义" |
| 行数记录 | 静默 dropna，丢 2 行不说 | 台账 38 → 37，`rows_dropped=1`（重复）；缺失逐列报数；`accounting` 完整 |
| 字段约束 | 无 | 1 项违反（`pH`=15.4 超 `[0,14]`），**只记录不改数据**（`mutated_data: false`）|
| 异常值 | 不管 | Tukey 1.5×IQR 逐列：标记 2 个单元格 / 2 行（pH 15.4、hardness 1480），**不删除**；每列给 Q1/Q3/IQR/边界 |
| 数值识别 | 只有 1 列被认成数值（`7,4`、`1 480.0` 让整列变文本） | 分隔符约定显式解析，3 列数值 + 1 列查表字段 |
| 分组因子 | 写死 `site_code`，遇到无此列直接崩 | 规则挑"2–8 水平、每水平 ≥2 观测、水平更少优先"→ 选中 `site_code`（日期列不会抢位）|
| nitrate 组间差异 | ANOVA p = 0.405（`-999` 当真实值，**方向错**） | ANOVA p = 2.39e-14（η² = 0.851，bootstrap CI 0.788–0.920）|
| 假设检查 | 无 | 每组 Shapiro + Levene；pH 与 hardness 因非正态改 Kruskal–Wallis（p = 3.35e-05、5.69e-07）|
| 离群敏感性 | 无 | 剔除 2 行离群后重算：nitrate p = 1.14e-14，三个比较 `conclusion_changes` 均为 false |
| 图型选择 | 固定一张默认柱状图，100 dpi，无单位无 n | 规则选图：箱线面板（原始点 + 每组 n）+ 散点（拟合线 + r/p），每条决定带 `reason` 与 `not_when`；PDF 矢量 + 300 dpi PNG |
| 报告数字 | 手打进字符串，无来源 | **26 个数字**全部注册，`source` 指向 `result.json` 字段，正文与表格逐字一致 |
| 校验 | 无 | `verify_pipeline` ok（50 项）+ `selfcheck` ok（32 项），含 QC 台账与覆盖率加总 |
| 失败与续跑 | 报错即终止，只能从头再来 | 每步落 `state.json`，`--resume` 复用已完成步骤；import 失败会写出"未完成报告" |

**SQLite 路径也实测过**：把同一份数据灌进 `measurements.sqlite` 跑一遍，`import.sql_queries`
记下 3 条实际执行的 SQL（`sqlite_master` 列表、`PRAGMA table_info`、`SELECT *`）与各自返回行数，
`declared_types` 拿到全部 `TEXT` 声明类型（说明列类型在库里是文本，需要清洗阶段解析），
10 步全部 `ok`、`selfcheck ok`。

**校验做了什么**（`verify_pipeline.py`，50 项）：契约字段、台账算术（`rows_in - dropped == rows_out`）、
**QC 台账（`rows_removed_by_qc == 0`，涉违规/离群行数不得超过总行数）**、
**字段覆盖率加总（对齐前 6+0、对齐后 6+3）**、**图表选型与出图一致（决定了没画 / 没有理由都要报）**、
报告正文含全部注册数字（索引小节不计）、每个数字的 `source` 能解析回同一个值、
图件文件存在、描述统计能从 `cleaned.csv` 复算。

**单元测试**：`tests/test_pipeline.py` **61 条断言**全过——数字注册表与索引剔除、台账渲染、
源路径解析、**字典解析**（中英列名别名、`0-14`/`0 至 14`/`>= 0`/`<=14` 范围、`;` 与 `、` 枚举、
内联 `case.json` 字典、覆盖率与未用字段）、**约束检查**（越界/越枚举/必填缺失计数正确、不改数据）、
**离群规则**（标记 1 个极值、记录行号、规则与策略、n<8 与 IQR=0 明确跳过、不删行）、
**图表选型规则**（分组连续→箱线、两连续→散点、无连续→计数柱、15 水平不画柱、单观测水平不画箱线）。

**限制（如实）**：官方 3 个固定案例在本环境没有下发（`datasets: []`，`playground data list/pull`
报 `no SDK Vouch session`），所有验证都在合成 demo 与缺陷注入上；demo 的"字典"也是我自己写的。
只支持单分组因子（2–8 水平）；连接只做左连接且要求键唯一完整；描述统计复算抽查前 6 列以控时长；
离群规则固定 Tukey 1.5×IQR（换 MAD/z 会改名单，规则写在 `outlier_flag.rule` 里）；
字典约束只做记录，不替案例决定"该删该改"；报告只出 Markdown；
时间序列、生存分析、混合效应、因果推断不在范围内——这些都写进 `uncertainty` 与 `characterization.json`。
