# CHANGELOG — paper-to-academic-slides

## v1.1（契约字段自查）

- 新增 `scripts/contract_fill.py`：读 `case.json` 的 `output_contract`（列表/字典/字典列表三种写法），逐键填充——已有的保留、异名的按 `SYNONYMS` 指向已有小节、陌生名字按 `PATTERNS` 生成（`answer`/`questions`/`methods`/`limitations`/`conclusions`/`artifacts`/`reproducibility`），再不认识的给通用兜底并标 `contract.unrecognised`；每个键的来源写在 `result.contract.filled`，不再留 null。
- `make_result.py` 在写 `result.json` 前调用 `cf.fill(result, case)`；`output_contract` 块镜像每个请求键。
- 新增 `tests/test_contract_fill.py`（17 条断言）；`examples/demo_case/case.json` 追加了 `answer`/`questions`/`methods` 三个陌生键来演示填充。

## v1.0

- 首个版本：`SKILL.md` 七步流程（读题 → 证据索引 → 主线大纲 → 自动核验 → 生成 pptx →
  渲染复核 → result.json）。
- `extract_paper.py`：分页文本、章节、图/表印刷编号 + 页码 + 图注、公式、带单位数字；
  无文本层时 `text_layer: false` 并提示走 OCR。
- `extract_figures.py`：`pdftotext -bbox` 定位图注、按图带裁剪图件，失败逐条记录。
- `outline_lint.py`：大纲规则检查（页数、claim/要点长度、证据编号与页码、结果页必须有证据、
  备注存在且不复读）+ `--scaffold`。
- `verify_numbers.py`：数字溯源（verified / rounded / unverified）与图号引用核对。
- `deck_builder.py` + `pptx_min.py`：可编辑 pptx 生成；python-pptx 优先（模板版式），
  内置写入器兜底（主题、母版、两版式、图片、备注页、页脚与页码）。
- `render_check.py`：soffice 导出 PDF/PNG、页数核对、嵌入字体报告。
- `make_result.py`：`result.json` + 页级 `evidence_map` + `output_contract` 映射 + `uncertainty`。
- `tests/test_paper_to_ppt.py`：48 条断言。
- `examples/`：合成论文（2 图 1 表）、示例大纲、期望输出、朴素基线。
