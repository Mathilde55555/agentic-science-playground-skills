# 提交说明 — research-data-clean（科研数据清洗与处理）

## 好任务

科研数据进入分析前往往要过一段很脏的路：缺失值有的写成空格、有的写成 `-999`；
"未检出"和"检测为 0"混在一起；同一个样品在表里出现两次，只是大小写或空格不同；
单位一处 `mg/L`、一处行内写着 `mg/L` 的另一种写法；编码坏掉后中文/拉丁字符变成乱码；
数据质量报告最后一页的数字，和清洗后的表对不上。

现有 Agent 的典型做法是：不读数据字典，缺失值按列均值一填了事，去重只删整行完全相同的
记录，格式转换静默丢精度，质量报告全是自然语言、数字对不上，失败时直接覆盖原文件。
这道题要求把**缺失值、异常值、重复记录、格式转换、数据质量报告**五类处理做成
**规则可读、结果可核、按记录可复跑**的 Skill——判断标准不是代码行数，而是
"每个字段的处理是否有明确规则和依据、清洗后的数据能否直接支撑下游统计、
整个过程能否按记录复跑并逐字段核对"。这既是高频痛点，也是可以直接验收的工程问题。

## 好作品

**结构**（见 `SKILL.md` 与 `README.md`）：

- `SKILL.md` — Skill 本体：运行契约、五类处理→动作映射、调用方式、字段语义、
  异常处置矩阵、自查清单、适用边界。
- `scripts/clean_table.py` — 主流水线，一条命令完成：
  ```bash
  python3 scripts/clean_table.py --input-dir /input -o /app/output --pretty
  ```
- `scripts/verify_consistency.py` — 独立复核：从清洗表重算报告数字，逐项比对。
- `templates/` — 数据字典、逐指标 QC 规则、`result.json` 输出契约模板。
- `tests/test_clean_table.py` — 21 条单元测试。
- `examples/` — 带注入故障的合成 demo + 示例输出 + 朴素基线（对照用）。

**关键流程**（每一步都留痕）：

1. 读 `case.json` / `task.md` / 数据字典 / 逐指标 QC 规则 / 清洗工单；
2. 修存储故障：BOM、mojibake（逐格回解）、GB18030 回退、分隔符嗅探；
3. 逐格分类：`numeric / missing / not_detected / censored / invalid / empty`；
4. 用规则：`hard_min/hard_max` 物理界 → `invalid`（置空留原值）；
   `valid_min/valid_max` 参考范围 → 保留数值 + `out_of_range`；单位换算记录因子；
5. 归一化主键去重，保留信息最完整记录并写明依据；
6. 出字段级质量报告 + `conversion_map.csv`（原值→新值+rule_id+原因）；
7. 自检：`selfcheck.json` 逐项重算报告数字，`verify_consistency.py` 独立复核。

**输入**：`/input/case.json`、`task.md`、汇总表、数据字典、QC 规则、清洗工单。
**输出**：`/app/output/{result.json, cleaned_table.csv, quality_report.json,
conversion_map.csv, selfcheck.json}`。
**适用条件**：已发表汇总表转录、仪器导出宽表、监测/临床汇总表；
**不适用**：无字典的原始逐样本记录、统计建模与假设检验、图像/自由文本。
**明确不做**：不填补缺失/无效值、不把未检出写成 0、不推断总体统计量、不静默修改。

## 好效果

**demo 对照**（`examples/demo_case`，合成样例，非正式案例）：

```bash
python3 scripts/clean_table.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 examples/baseline_naive.py examples/demo_case/aggregate_table.csv
```

| 项目 | 朴素基线 | 本 Skill |
|-|-|-|
| 行数（14 行输入） | 14（只删字节相同行，0 行） | 12（2 组重复，各保留 1 条） |
| 均值填补 | 8 格 | **0**（全部标注，不填补） |
| `ND` → 0 | 3 格 | **0**（`not_detected` 3 格） |
| 单位换算 | 0 | 1（`1,2 mg/L` → `1200 ug/L`，×1000） |
| 物理界 / 参考范围 | 未检查 | `invalid` 3 / `out_of_range` 1 |
| 编码与格式修复 | 无 | mojibake 7、格式归一 54、日期 1 |
| 质量报告 | 无 | `field_issues` 8 字段 + `conversion_map` 65 条 |
| 报告↔表一致 | 无 | `selfcheck` PASS（18/18）、`verify_consistency` ok（71 项） |

**可核验性**：`conversion_map.csv` 里每一行都有原值、新值、`rule_id` 与原因；
`selfcheck.json` 的每个数字都能从 `cleaned_table.csv` 重算出来；
`__row__` 把清洗后的每一行指回原表行号，`__flags__` 标出该行所有异常。
**限制（如实）**：日期歧义按工单声明的 day-first 解释；`ppm` 与温度不换算；
损坏文件/权限不足的代码路径存在但未在真实样本上实测——均写入
`uncertainty` 与 `characterization.json`，不夸大为已解决。
