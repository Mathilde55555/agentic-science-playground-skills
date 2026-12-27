# CHANGELOG — academic-slides-studio

## v1.1（契约字段自查）

- 新增 `scripts/contract_fill.py`：读 `case.json` 的 `output_contract`（列表/字典/字典列表三种写法），逐键填充——已有的保留、异名的按 `SYNONYMS` 指向已有小节、陌生名字按 `PATTERNS` 生成（`answer`/`questions`/`methods`/`limitations`/`conclusions`/`artifacts`/`reproducibility`），再不认识的给通用兜底并标 `contract.unrecognised`；每个键的来源写在 `result.contract.filled`，不再留 null。
- `make_result.py` 在写 `result.json` 前调用 `cf.fill(result, case)`；`output_contract` 块镜像每个请求键。
- 新增 `tests/test_contract_fill.py`（17 条断言）；`examples/demo_case/case.json` 追加了 `answer`/`questions`/`methods` 三个陌生键来演示填充。

## v1.0

- `SKILL.md`：两条入口（A 从论文生成 / B 改已有稿），七步与五步流程、按受众与语言的改写规则、
  图表重绘边界、异常速查、自查清单。
- `scripts/extract_paper.py`：分页文本 + 章节/图/表/公式/带单位数字索引（延续自上一版，修复
  章节编号误切与带单位数字的正则边界）。
- `scripts/extract_figures.py`：图注 bbox 裁图。
- `scripts/rechart.py`（新）：**从论文数据表重绘图表**，图上标注来源、报告记录画进去的数值。
- `scripts/outline_lint.py`、`scripts/verify_numbers.py`：大纲规则与数字/图号溯源。
- `scripts/deck_builder.py` + `scripts/pptx_min.py`：可编辑 pptx 生成（模板版式优先）。
- `scripts/deck_io.py`（新）：读已有 pptx，按 `title/body/notes/shape:N` 定位改文本；
  python-pptx 保存后用原包重建，**母版/版式/主题字节不变**。
- `scripts/deck_edit.py`（新）：锚定编辑指令、版本目录与 `versions.json`（sha256/reason/
  before-after）、`--diff` 逐页对比、`--rollback` 回退（登记为新版本）、`--register` 登记起始稿。
- `scripts/render_check.py`、`scripts/make_result.py`（`result.json` 增加 `versions`）。
- `tests/test_paper_to_ppt.py`（48 条）+ `tests/test_edit_and_chart.py`（39 条）。
- `templates/edits_template.json`、`templates/chart_spec_template.json`（新）。
