# 最小调用示例（demo，非正式案例）

> **这是合成样例**：`examples/demo_case/aggregate_table.csv` 是人为构造的数据，
> 用来演示接口与流程，**不是平台固定的 3 个案例**。`examples/expected/` 是它的
> 示例输出，**不代表正式案例结果**。

## 输入

| 文件 | 说明 |
|-|-|
| `aggregate_table.csv` | 汇总表：UTF-8 BOM、分号分隔、表头带尾空格、小数逗号、全角数字、`-999`/`NA`/`未检测`/`ND`/`n.d.`/`<0,02`、`1,2 mg/L` 行内单位、mojibake 站点名、大小写重复键 |
| `data_dictionary.csv` | 字段语义 + `missing_codes` / `nd_codes` / `is_key` + 参考范围 |
| `qc_rules.csv` | 逐指标规范单位、`valid_min/max`、`hard_min/max`、`rule_id` |
| `workorder.md` | 清洗工单：五类处理 + 禁止填补 / 禁止推断总体统计 |

## 调用

```bash
python3 scripts/clean_table.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_consistency.py --out /tmp/demo_out
python3 tests/test_clean_table.py
```

## 示意输出（节选）

```json
{"status": "partial", "rows_in": 14, "rows_out": 12,
 "cells_changed": 65, "selfcheck": "PASS", "output": "/tmp/demo_out/result.json"}
{"ok": true, "checked": 71, "problems": [], "n_rows": 12}
```

清洗后（`cleaned_table.csv`，节选）：

| sample_id | site | sampling_date | pH | NO3_N_mg_L | NH4_N_mg_L | TP_ug_L | TOC_mg_L | __flags__ |
|-|-|-|-|-|-|-|-|-|
| S-01 | Río Bravo | 2021-03-04 | 7.2 | 12.4 | 0.85 |  | 3.4 | TP_ug_L:not_detected |
| S-02 | Río Bravo | 2021-03-04 | 7.5 |  |  | <0.5 | 2.9 | NO3:missing; NH4:missing; TP:censored |
| S-03 | Lago Sur | 2021-03-05 | 13.6 | 0.38 | 0.12 |  | 12 | pH:out_of_range; TP:not_detected |
| S-04 | Lago Sur | 2021-03-05 |  | 0.52 |  | 8.1 | 2.2 | pH:invalid_physical; NH4:missing |
| S-05 | Río Bravo | 2021-03-06 |  | 0.44 | 0.07 | 1200 | 3.1 | pH:empty |
| S-06 | Lago Sur | 2021-03-06 | 6.9 |  | 0.05 |  | 2.8 | NO3:invalid_physical; TP:invalid |

要点：

- `ND` / `n.d.` → `not_detected`（**不是 0**）；`<0,5` → `censored` `<0.5`；
- `-999` / `NA` / `未检测` / 空 → `missing`（**不填补**）；
- `14.7` pH、`-0.32` NO3 → 超物理界 → `invalid`（置空，原值在 `conversion_map.csv`）；
- `1,250` 在小数逗号列里歧义 → `invalid` + `ambiguous-comma-group`；
- `1,2 mg/L` → `1200` µg/L（×1000，因子写入 `conversion_map.csv`）；
- `0,14 ppm` → 不换算，`unit_unknown` + `uncertainty`；
- `RÃo Bravo`（mojibake）→ `Río Bravo`；
- `s-01 ` / `S-12 ` → 与主行同组重复，删除并记录 `kept_row`。

## 与朴素基线的对照（同一 demo）

```bash
python3 examples/baseline_naive.py examples/demo_case/aggregate_table.csv
# rows_in=14 rows_out=14 imputed_cells=8 nd_as_zero=3
```

| 项目 | 基线 | 本 Skill |
|-|-|-|
| 行数 | 14 | 12 |
| 均值填补 | 8 格 | 0 |
| `ND` → 0 | 3 格 | 0 |
| 单位换算 | 0 | 1 |
| 物理界/参考范围 | 未检查 | invalid 3 / out_of_range 1 |
| 质量报告 | 无 | 8 字段 + 65 条转换记录 |
| 报告↔表一致 | 无 | PASS（18/18） |
