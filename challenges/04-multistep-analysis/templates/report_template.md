# 报告模板（占位符由 report_builder.Numbers 填充）

规则：

- `{{key}}` 只能是已注册的数字（`pipeline.py` 的 `step_report` 里 `nums.add(...)`），
  未注册的占位符会直接报错，不允许"手写数字"进正文；
- 每个数字都记 `source`（`result.json` 内的路径），报告末尾的"数字索引"逐条列出；
- 表格（台账、描述统计、统计结果、图件）由 `report_builder` 从 results 直接渲染，不经过人手；
- 校验器 `verify_pipeline.py` 会要求每个注册数字出现在**正文**（索引小节之前）。

```
# {{CASE_ID}} 分析报告
## 1. 概要               -> {{n_rows_in}} {{n_rows_out}} {{n_tables}} {{n_missing_total}}
                            {{n_dict_fields}} {{n_documented}} {{n_undocumented}} {{n_violations}}
                            {{n_rows_violating}} {{n_outlier_rows}} {{n_comparisons}} {{n_figures}}
## 2. 数据与字段对齐      -> {{ALIGNMENT}}
## 3. 数据字典与字段覆盖   -> {{DICTIONARY_SECTION}}
## 4. 清洗与步骤台账       -> {{LEDGER_TABLE}}
## 5. 质量检查：约束与离群  -> {{QC_SECTION}}
## 6. 描述统计             -> {{DESCRIPTIVE_TABLE}}
## 7. 统计结果             -> {{RESULTS_TABLE}}
## 8. 图件与图表选型       -> {{CHART_CHOICES}} {{FIGURES}}
## 9. 解释与结论           -> {{CONCLUSIONS}}
## 10. 不确定性            -> {{UNCERTAINTY}}
## 11. 复现说明            -> {{REPRO}}
## 12. 数字索引            -> {{NUMBER_INDEX}}
```
