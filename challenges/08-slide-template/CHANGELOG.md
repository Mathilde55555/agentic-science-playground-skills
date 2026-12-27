# CHANGELOG — template-faithful-slides

## v1.0（本题首发，基于前两版学术 PPT Skill 的生成与编辑部分重构为"模板优先"）

新增（本题的核心）：

- `scripts/template_inspect.py`：读模板的版式、占位符（idx/type/几何）、主题字体与主题色、页面尺寸；
  python-pptx 与 XML 两条路径。
- `scripts/fill_template.py`：按角色选版式 → 实例化模板版式 → 填 title/body/picture 占位符 →
  页脚与页码（占位符优先，否则统一几何新建）→ 备注；写 `template_binding.json`。
  有图时收窄 body 占位符给图留列（保留 top/left/height），而不是压缩字号。
- `scripts/layout_audit.py`：文本溢出、越界、字号阶梯、图片拉伸、文字压图、WCAG 对比度、
  整册一致性（同一版式内标题位置 / 页脚字号 / 页码）。
- `scripts/export_parity.py`：soffice 导出 PDF 后逐页比对文字词召回、嵌入字体、每页图片数。
- `templates/reference.json`（版式规则）：字号阶梯与版式上限的规则文件。
- `examples/make_demo_template.py`：现场生成 16:9 模板（.pptx 是二进制，不进包）。
- `tests/test_template_fit.py`（34 条断言）。

沿用（上一版已验）：`extract_paper.py`、`extract_figures.py`、`rechart.py`、`outline_lint.py`、
`verify_numbers.py`、`deck_builder.py`、`pptx_min.py`、`deck_io.py`、`deck_edit.py`、
`render_check.py`、`make_result.py`（新增 `template_binding`/`layout_audit`/`export_parity` 三段与
`template`/`layout`/`export_check` 等同义契约映射）、`tests/test_paper_to_ppt.py`（48 条）、
`tests/test_edit_and_chart.py`（39 条）。

修复：

- `layout_audit` 的整册一致性规则按版式分组并排除 subtitle，避免把标题页的居中标题误报为"标题位置漂移"。
- `fill_template` 收窄占位符时会清零高度 → 显式保留 `height/top/left`。
- 图表与页面匹配：`Fig. 1` 不会误配 `chart_table1.png`，`Fig. 10` 不会误配 `fig1.png`。
