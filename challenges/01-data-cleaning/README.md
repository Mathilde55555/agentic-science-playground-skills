# research-data-clean

规则驱动的科研表格数据清洗 Skill：读数据字典 + 逐指标单位/QC 规则 + 清洗工单，
完成缺失值、异常值、重复记录、格式与单位转换、数据质量报告五类处理，
并输出可复跑、可逐字段核对的结构化结果。

> 不填补缺失/无效值，不推断总体统计量，不静默修改任何单元格。

## 1. 依赖与安装

- Python ≥ 3.8，**只用标准库**（无第三方包）。
- 无系统依赖、无需联网。
- 把本目录（含 `SKILL.md`）放到 Agent 的 skill 目录即可；运行脚本直接
  `python3 scripts/clean_table.py`。

```
SKILL.md                      Skill 本体（评测器安装的文件）
README.md                     本文件
CHANGELOG.md                  版本与改动记录
characterization.json         能力、失败模式、实测范围
resources.yaml                资源清单（入口文件）
scripts/clean_table.py        主清洗流水线
scripts/verify_consistency.py 报告↔表一致性独立复核
templates/                    数据字典 / QC 规则 / result 输出契约模板
tests/test_clean_table.py     21 条单元测试
examples/demo_case/           带注入故障的合成 demo（非正式案例）
examples/expected/            demo 输出（示例，非正式案例答案）
```

## 2. 快速开始

```bash
# 在 3 个固定案例上（输入在 /input，输出在 /app/output）
python3 scripts/clean_table.py --input-dir /input -o /app/output --pretty

# 一致性复核
python3 scripts/verify_consistency.py --out /app/output

# 用自己的 demo 跑
python3 scripts/clean_table.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
```

脚本会自动识别 `/input` 中的表、字典、QC 规则与工单；也可显式指定：

```bash
python3 scripts/clean_table.py \
  --input-dir /input \
  --table /input/aggregate_table.csv \
  --dictionary /input/data_dictionary.csv \
  --rules /input/qc_rules.csv \
  --workorder /input/workorder.md \
  --key sample_id \
  -o /app/output --pretty
```

## 3. 输入

| 文件 | 作用 | 关键字段 |
|-|-|-|
| 汇总表（CSV/TSV） | 待清洗数据 | 任意列；可含 BOM/分号/全角/小数逗号/科学计数法/行内单位 |
| 数据字典 | 字段语义 | `field, unit, dtype, valid_min, valid_max, missing_codes, nd_codes, is_key` |
| 逐指标 QC 规则 | 单位与物理/参考界 | `field, canonical_unit, valid_min, valid_max, hard_min, hard_max, rule_id, rule_text` |
| 清洗工单 | 这次要清什么、禁止什么 | 自由文本（Markdown） |
| `case.json` | 案例标识与输出契约 | `case_id`, `output_contract` |
| `task.md` | 题面 | `output_contract` 字段 |

## 4. 输出

| 文件 | 内容 |
|-|-|
| `result.json` | `case_id` + `output_contract` 字段 + `status` + `field_issues` + `records_affected` + `duplicates` + `uncertainty` + `sources` + `change_log` + `selfcheck` |
| `cleaned_table.csv` | 清洗后的表；`__row__` 回指原行号，`__flags__` 标出该行所有异常 |
| `quality_report.json` | 字段级问题清单与动作汇总 |
| `conversion_map.csv` | 每个改动：`row, field, original, new, rule_id, action, reason` |
| `selfcheck.json` | 报告数字 vs 清洗表的逐项重算比对 |

## 5. 关键方法

1. **编码与存储修复**：BOM 剥离、UTF-8/Latin-1 双重编码（mojibake）回解、GB18030 回退、
   分隔符嗅探；每个修复都进 `conversion_map.csv`。
2. **单元格状态机**：`numeric / missing / not_detected / censored / invalid / empty`。
   `missing_codes` 与 `nd_codes` 分开，`ND` 不等于 `0`；`<x` 保留界值。
3. **双层界**：`hard_min/hard_max` 物理不可能 → `invalid`（置空留原值）；
   `valid_min/valid_max` 学科参考 → 保留数值 + `out_of_range`。
4. **单位换算**：质量浓度/摩尔/长度/质量量纲内的精确因子换算；
   `ppm` 与温度不猜，进 `uncertainty`。
5. **主键去重**：归一化（大小写/空格/全半角/内部多空格）后分组；保留信息最完整记录，
   并列取最早行；依据写入 `duplicates[]`。
6. **一致性自检**：`selfcheck.json` 从清洗表重算每个字段的缺失/非空计数并与报告比对。

## 6. 适用与边界

- **适用**：已发表汇总表转录、仪器导出宽表、监测/临床汇总表。
- **不适用**：原始逐样本记录（无字典）、统计建模与假设检验、图像/自由文本。
- **边界**：不填补、不外推统计量；`ppm`/温度不换算；日期歧义按声明约定解释。
