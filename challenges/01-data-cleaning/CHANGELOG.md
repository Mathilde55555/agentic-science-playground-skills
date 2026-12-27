# CHANGELOG — research-data-clean

## v1.1（契约字段自查）

- 新增 `scripts/contract_fill.py`：读 `case.json` 的 `output_contract`（列表/字典/字典列表三种写法），逐键填充——已有的保留、异名的按 `SYNONYMS` 指向已有小节、陌生名字按 `PATTERNS` 生成（`answer`/`questions`/`methods`/`limitations`/`conclusions`/`artifacts`/`reproducibility`），再不认识的给通用兜底并标 `contract.unrecognised`；每个键的来源写在 `result.contract.filled`，不再留 null。
- `clean_table.py` 在写 `result.json` 前调用 `cf.fill(result, case)`；`output_contract` 块镜像每个请求键。
- 新增 `tests/test_contract_fill.py`（17 条断言）；`examples/demo_case/case.json` 追加了 `answer`/`questions`/`methods` 三个陌生键来演示填充。

所有数字来自 `examples/demo_case`（合成样例，**非正式案例**）的真实运行。

## v1.0 — 初版

- `scripts/clean_table.py`：规则驱动的清洗流水线
  - 编码/存储修复：BOM 剥离、UTF-8↔Latin-1 mojibake 回解（逐格）、GB18030 回退、分隔符嗅探
  - 单元格状态机：`numeric / missing / not_detected / censored / invalid / empty`
  - 逐指标规则：`hard_min/hard_max` → `invalid`；`valid_min/valid_max` → `out_of_range`
  - 单位换算（质量浓度 / 摩尔 / 长度 / 质量），`ppm` 与温度不猜
  - 主键去重（归一化后分组，保留信息最完整记录）
  - 产物：`result.json`、`cleaned_table.csv`、`quality_report.json`、
    `conversion_map.csv`、`selfcheck.json`
- `scripts/verify_consistency.py`：从清洗表重算报告数字并逐项比对
- `tests/test_clean_table.py`：21 条单元测试
- `templates/`：数据字典、QC 规则、result 输出契约模板
- `examples/demo_case` + `examples/expected`：带注入故障的合成 demo 与示例输出
- `examples/baseline_naive.py`：朴素基线（仅用于 demo 对照，不是 Skill 的一部分）

### demo 实测（14 行输入 → 12 行输出）

| 项目 | 基线 | 本 Skill |
|-|-|-|
| 重复识别 | 14 行（只删字节完全相同的行，0 行） | 12 行（2 组重复，各保留 1 条） |
| 填补 | 8 格被均值填补 | 0（全部标注，不填补） |
| `ND` → 0 | 3 格 | 0（`not_detected` 3 格） |
| 单位换算 | 0 | 1（`1,2 mg/L` → `1200 ug/L`，×1000） |
| 物理界 | 未检查 | `invalid` 3（pH 14.7、NO3 −0.32、歧义 `1,250`） |
| 参考范围 | 未检查 | `out_of_range` 1（pH 13.6） |
| 编码/格式修复 | 无 | mojibake 7、格式归一 54、日期 1 |
| 质量报告 | 无 | `field_issues` 8 字段 + `conversion_map` 65 条 |
| 报告↔表一致 | 无 | `selfcheck` PASS（18/18），`verify_consistency` ok（71 项） |

### 未验证 / 已知限制（如实标注）

- 加密/损坏文件、权限不足：代码路径存在（`status=failed` + `reason`），
  未在真实损坏样本上实测。
- 日期歧义（`04/03/2021`）：按工单声明 day-first 解析并注明；未声明则进 `uncertainty`。
- `ppm`、温度、跨量纲单位：不换算，进 `uncertainty`。
- 单位换算表只覆盖常见量纲，未覆盖的会明确报 `unit-dimension-mismatch`。
