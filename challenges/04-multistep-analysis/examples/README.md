# 最小调用示例（合成 demo，非正式案例）

> **这是合成样例**：`examples/demo_case/` 是人为构造的两张表，用来演示"字段对齐 +
> 清洗 + 统计 + 出图 + 报告"整条链，**不是平台的 3 个固定案例**。
> `examples/expected/` 是示例输出（文本快照；图件运行时重新生成，包里不放二进制）。

## 输入

| 文件 | 说明 |
|---|---|
| `measurements.csv` | 38 行：3 个站点 × 3–4 个日期；注入 1 条整行重复、`NA`、`-999`、空单元格、`7,4`、`1 480.0`、1 个越界值 pH=15.4 |
| `site_lookup.csv` | 3 行查表：`site_code → site_name, climate, elevation_m` |
| `data_dictionary.csv` | 6 个字段定义：标签、单位、范围、枚举、缺失码、必填（演示字典驱动的约束检查）|
| `case.json` | `case_id` = `demo-pipeline-001`，`output_contract` 字段清单 |
| `task.md` | 要求：字段对齐 → 清洗并记行数影响 → 假设检查后的分组比较 → 出图 → 生成可回溯的报告 |

## 调用

```bash
python3 scripts/pipeline.py --input-dir examples/demo_case -o /tmp/demo_out \
        --work /tmp/demo_work --pretty
python3 scripts/verify_pipeline.py --input-dir examples/demo_case --out /tmp/demo_out
python3 tests/test_pipeline.py
```

## 示意输出（节选）

```json
{"status": "success", "steps": [["import","ok"],["dictionary","ok"],["align","ok"],["clean","ok"],
 ["qc","ok"],["describe","ok"],["infer","ok"],["figures","ok"],["report","ok"],["contract","ok"],
 ["verify","ok"]], "numbers": 26}
```

`examples/expected/` 里的快照：`report.md`（12 节）、`result.json`（含 `data_dictionary`、
`quality_control`、`chart_selection`、`narrative`、`contract`）、`ledger.json`（**11 步**台账）、
`tables/descriptive.csv`、`run.log`。

`demo_case/case.json` 的 `output_contract` 里特意放了几个"陌生键"（`answer`、`conclusions`、
`questions`、`methods`）：它们由 `contract` 步骤生成/别名，`result.contract.filled` 写明来源，例如

```json
{"requested": ["case_id","status","summary","report","figures","steps","data_dictionary",
               "quality_control","chart_selection","uncertainty","answer","conclusions",
               "questions","methods"],
 "generated": ["answer","questions","methods"], "unrecognised": [], "missing": []}
```

```json
{"ok": true, "checked": 39, "problems": [], "n_report_numbers": 18}
```

步骤台账（`ledger.json` 摘录）：

| 步骤 | 行数(前) | 行数(后) | 去掉 | 规则 |
|-|-|-|-|-|
| import | — | 37 | — | 读入 measurements.csv 与 site_lookup.csv |
| align | 37 | 37 | 0 | 以 site_code 左连接，新增 site_name / climate / elevation_m，未匹配 0 行 |
| clean | 37 | 36 | 1 | 缺失码 → NaN（不填补）；`7,4`→7.4、`1 480.0`→1480 |
| describe→verify | 36 | 36 | 0 | 假设检查、Holm 校正、出图、报告、校验 |

`report.md` 共 10 节，正文数字与 `result.json` 的 `report.numbers` 逐字一致
（18 个数字，每个都带 `source` 路径；见 `examples/expected/report.md`）。

## 与朴素基线的对照（同一 demo）

```bash
python3 examples/baseline_naive.py examples/demo_case
# tables_used=1 of 2  rows=37 silently_dropped=2 rows_left=35 duplicates_kept=1
# - nitrate_mg_L: ANOVA F=1.01, p=0.3761
# figures=1 dpi=100 formats=png ledger=none resume=none traceable_numbers=0
```

| 项目 | 基线 | 本 Skill |
|---|---|---|
| 用到的表 | 2 张里只用 1 张 | 左连接查表，新增 3 列 |
| 行数记录 | 静默丢 2 行 | 台账 37→36，`rows_dropped=1` |
| nitrate p | 0.376（`-999` 当真实值） | 2.66e-15（η² = 0.88） |
| 报告数字 | 手打，无来源 | 18 个注册数字，全部可回溯 |
| 图件 | 1 张 100 dpi PNG | 2 张，PDF 矢量 + 300 dpi PNG |
| 校验 / 续跑 | 无 | verify 39 项 + state.json 断点 |
