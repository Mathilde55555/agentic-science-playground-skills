---
name: research-data-clean
description: >-
  科研数据清洗与处理：按数据字典、字段语义与逐指标 QC 规则清洗表格数据，处理缺失值、
  异常值、重复记录、格式与单位转换并生成字段级质量报告，产出可复跑、可逐字段核对、
  不填补缺失值的结构化结果。触发：清洗数据、数据清洗、数据质量报告、缺失值/异常值/
  重复记录处理、单位换算、编码修复、clean this table、data cleaning、data quality report、
  missing values、unit conversion、duplicate records、科研数据分析前置清洗。
---

# research-data-clean — 规则驱动的科研表格数据清洗

> **契约字段**：`result.json` 里 `case.json` 请求的每个键都由 `scripts/contract_fill.py` 填好（已有 / 别名 / 名字模式生成 / 通用兜底），来源见 `result.contract.filled`；需要临时补填可跑 `python3 scripts/contract_fill.py --out /app/output --input-dir /input --pretty`，`--check` 只报告缺口。


把一份**带存储/编码故障的汇总表**清洗成**可直接进入下游分析、且能逐字段核对**的结果。
本 Skill 的核心不是"写个通用脚本"，而是把**数据字典 + 逐指标单位/QC 规则 + 清洗工单**
当成唯一事实来源：每个字段怎么处理、依据是什么、影响了哪些记录、原值是什么，全部留痕。

遵守三条硬约束（题目口径）：

1. **不填补**缺失/无效源值；不把"未检出"写成 0。
2. **不推断总体统计量**（均值、方差、显著性等）——清洗只做记录级处理。
3. **不静默修改**：任何改动都进 `conversion_map.csv`（原值 → 新值 + rule_id + 原因）。

## 0. 运行契约（先读，再动手）

- 输入在 `/input/`：`case.json`（含 `case_id` 与 `output_contract`）、`task.md`（题面）、以及
  数据文件——通常是**汇总表 + 数据字典 + 逐指标单位/QC 规则 + 清洗工单**。先读 `task.md`
  与字典，**逐字确认 `output_contract` 要求返回哪些字段**，不要凭标签臆造。
- 工作目录 `/app/work`，最终结果写 `/app/output/result.json`，必须包含 `case_id` 与
  `output_contract` 要求的全部字段，并附带状态、来源、不确定性与变更记录。
- **输入文件与原文是事实依据**：材料缺失、单位不明、主键冲突时如实标注，不得补造数据。
- 预算：64 次模型请求 / 900 秒 / 单响应 ≤16384 token。**能脚本化的全部交给脚本**，
  LLM 的判断力只用在"核对字段语义、判定规则、解释异常"。

## 1. 五类处理 → 本 Skill 的对应动作

| 题目要求的处理 | 本 Skill 的做法 | 产物字段 |
|-|-|-|
| 缺失值 | 用字典 `missing_codes` + 空串识别；记为 `missing`；**不填补** | `field_issues[].missing`、`__flags__` |
| 低于检出限 / 未检出 | `nd_codes` → `not_detected`；`<x` / `<=x` → `censored` 并保留界值；**不写成 0** | `field_issues[].not_detected/censored` |
| 异常值 | 物理上下限（`hard_min/hard_max`）→ `invalid`（置空并保留原值）；参考范围（`valid_min/valid_max`）→ 保留数值并标 `out_of_range` | `field_issues[].invalid/out_of_ref_range`、`uncertainty[]` |
| 重复记录 | 用主键（字典 `is_key` / 命名推断 / `--key`）归一化后分组；保留信息最完整的一条，其余删除并记录 | `duplicates[]`（含 `kept_row`/`dropped_rows`/`rule`） |
| 格式与单位转换 | BOM/mojibake/全角/小数逗号/千分位/科学计数法/行内单位；单位换算到规范单位并记录因子；单位不明不猜 | `conversion_map.csv`、`field_issues[].unit_converted` |
| 数据质量报告 | 逐字段缺失率、未检出、删失、无效、超参考范围、转换数 | `quality_report.json` + `field_issues[]` |
| 一致性自检 | 从清洗表**重算**报告里每个数字并逐项比对 | `selfcheck.json`、`result.json.selfcheck` |

> 规则来源优先级：`qc_rules`（逐指标） > 数据字典 > 清洗工单文本 > 脚本默认。
> 规则里写了什么就用什么，不要自己发明阈值；缺规则时在 `uncertainty` 里说明缺口。

## 2. 主路径：一条命令完成清洗

```bash
python3 scripts/clean_table.py \
  --input-dir /input \
  -o /app/output \
  --case-id "$CASE_ID" \
  --pretty
```

脚本自动完成：

1. **发现输入**：在 `/input` 中按文件名识别数据表、数据字典（`*dict*`/`数据字典`）、
   QC 规则（`*rule*`/`*qc*`/`规则`）、清洗工单（`*work*`/`*order*`/`工单`），
   也可用 `--table --dictionary --rules --workorder --key` 显式指定。
2. **读入并修存储故障**：BOM、UTF-8/Latin-1 双重编码（mojibake）、GB18030 回退、
   分隔符嗅探（`, ; \t |`）；每个修复都写进 `conversion_map.csv`。
3. **逐格分类**：`numeric / missing / not_detected / censored / invalid / empty`。
4. **按字段应用规则**：文本/日期/数值分型处理；数值列做小数逗号归一、单位换算、
   物理界与参考范围判定。
5. **去重**：归一化主键（大小写、首尾空格、全半角、内部多空格）后分组，
   保留信息最完整记录（并列取最早行）。
6. **写产物**：`cleaned_table.csv`、`quality_report.json`、`conversion_map.csv`、
   `selfcheck.json`、`result.json`。
7. **自检**：从清洗表重算报告数字，逐项比对，`mismatches` 为空才算 PASS。

输出目录：

```
/app/output/
  result.json          主结果（case_id / status / summary / field_issues / ...）
  cleaned_table.csv    清洗后的表；空单元格 = missing/not_detected/invalid，见 __flags__
  quality_report.json  字段级质量报告
  conversion_map.csv   每个改动：row,field,original,new,rule_id,action,reason
  selfcheck.json       报告数字 vs 清洗表的逐项校验
```

## 3. 字段语义（清洗后表的约定）

- `cleaned_table.csv` 带两列内部列：`__row__`（原表行号，含表头行，用于回指原记录）、
  `__flags__`（该行所有非 ok 标志，形如 `pH:out_of_range; TP_ug_L:not_detected`）。
- 空单元格**有语义**，不是"没算"：
  - `missing` = 字典 missing code / 空串 → 未填；
  - `not_detected` = 未检出（低于检出限，**不是 0**）；
  - `invalid` / `invalid_physical` = 无法解析或超出物理上下限（原值在 `conversion_map.csv`）。
- `censored` 保留限定符与界值（如 `<0.5`）；`out_of_range` 保留数值，仅打标。
- 单位一律换算到 `qc_rules.canonical_unit`；换算因子写在 `conversion_map.csv.reason`。

## 4. 规则与字典长什么样

可直接复制 `templates/`：

- `templates/data_dictionary_template.csv`：
  `field, unit, dtype, description, valid_min, valid_max, missing_codes, nd_codes, is_key, notes`
- `templates/qc_rules_template.csv`：
  `field, canonical_unit, valid_min, valid_max, hard_min, hard_max, rule_id, rule_text`

- `missing_codes` / `nd_codes` 用 `, | ; /` 任一分隔；**两列语义不同，不要混用**
  （`NA` 是未填，`ND` 是未检出）。
- `hard_min/hard_max` 是**物理不可能**的界，越界 → `invalid` 且置空；
  `valid_min/valid_max` 是**学科参考范围**，越界 → 保留数值 + `out_of_range`。
- 没有 `hard_*` 列时，脚本不臆造物理界，只在参考范围上打标并在 `uncertainty` 说明。

## 5. 异常处置矩阵（失败不猜）

| 输入情况 | 行为 |
|-|-|
| 找不到表格 | `status=failed, reason=no_tabular_input`，写明缺什么 |
| 空表 / 0 行 | `status=failed`，不产出空壳结论 |
| 编码乱码（无法回解） | 保留原文 + `uncertainty.reason=encoding_unresolved`，不猜字符 |
| 单位不明（`ppm`、无单位、跨量纲） | 不换算，标 `unit_unknown`，进 `uncertainty` |
| 主键缺失/冲突 | 无法唯一确定主键时 `uncertainty` 记 `no_primary_key`，不硬去重 |
| 数值歧义（如 `1,250` 在小数逗号列） | 判 `invalid`，标 `ambiguous-comma-group`，**不猜是 1250 还是 1.25** |
| 日期歧义（`04/03/2021`） | 按字典/工单声明的 day-first 解析并注明；没有声明就进 `uncertainty` |
| 全列缺失 | 仍出报告：`missing_rate=1.0`，不填补 |
| 文件损坏 / 权限不足 | `status=failed`，记录路径与原因 |

## 6. 交付前自查

```bash
# 1) 单元测试（数字解析/单位/编码/单元格状态）
python3 tests/test_clean_table.py

# 2) 报告数字 vs 清洗表（独立复核，非脚本自带口径）
python3 scripts/verify_consistency.py --out /app/output
# 期望 {"ok": true, "problems": []}

# 3) 看关键字段
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'], d['selfcheck']['result'], len(d['records_affected']), len(d['duplicates']))"
```

自查清单：

- [ ] `task.md` 的 `output_contract` 字段全部出现在 `result.json` 里（含 `case_id`）。
- [ ] 没有填补任何缺失/无效值（`actions_taken.impute == 0`）。
- [ ] 未检出/低于检出限没有被写成 0；`__flags__` 里能看见。
- [ ] 每个改动都能在 `conversion_map.csv` 找到原值、新值、rule_id、原因。
- [ ] 去重用了真实主键，且写清保留哪条、依据是什么。
- [ ] `selfcheck.result == "PASS"` 且 `mismatches` 为空。
- [ ] `uncertainty` 里写清了读不出的项、单位不明、歧义值。

## 7. 适用边界

**适用**：已发表汇总表的转录、仪器导出宽表、监测数据表、临床/实验汇总表——只要字段有
字典或可推断语义、缺失与单位有规则可言。

**不适用**：原始逐样本实验记录（缺少字典）、需要统计建模/假设检验的任务、
纯图像/自由文本数据、需要专业校验（如谱学归属）的判断。

**局限（如实告知）**：日期歧义只能按声明约定解释；单位换算表只覆盖常见质量/摩尔/长度/质量
量纲，`ppm`（需密度假设）与温度（需公式）不换算；规则缺失时不会替你发明阈值。
