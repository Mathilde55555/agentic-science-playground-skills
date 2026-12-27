# CHANGELOG — paper-to-academic-slides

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
