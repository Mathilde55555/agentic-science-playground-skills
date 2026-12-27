# paper-to-academic-slides

把一篇论文变成**可讲、可核验、可编辑**的学术汇报 PPT：先建证据索引，再写页级主张与讲稿，
脚本自动核对每个数字与图表编号是否真来自论文，按模板生成 `.pptx`，渲染成 PDF/PNG 复核，
最后输出带页级证据映射的 `result.json`。

## 包内容

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 入口：触发条件、运行契约、七步流程、字段表、备注写法、异常速查、自查清单 |
| `scripts/extract_paper.py` | PDF/文本 → 分页文本 + 章节/图/表/公式/数字索引（`paper_text.json`） |
| `scripts/extract_figures.py` | 按图注位置裁出图件 PNG（`pdftotext -bbox` + PIL），带失败报告 |
| `scripts/outline_lint.py` | 大纲规则检查 + `--scaffold` 脚手架 |
| `scripts/verify_numbers.py` | 页面数字/图号回查论文（verified / rounded / unverified / bad_refs） |
| `scripts/deck_builder.py` | 大纲 → `.pptx`；优先 python-pptx（可用模板版式），否则内置写入器 |
| `scripts/pptx_min.py` | 无第三方依赖的 pptx 写入器（主题、母版、两版式、图片、备注页） |
| `scripts/render_check.py` | soffice 导出 PDF + PNG，核页数、嵌入字体 |
| `scripts/make_result.py` | 组装 `result.json`、`output_contract` 映射、`uncertainty` |
| `templates/` | 大纲模板、规则参数、证据映射表、备注写法、result schema |
| `tests/test_paper_to_ppt.py` | 48 条断言 |
| `examples/` | 合成论文（含 2 图 1 表）+ 示例大纲 + 期望输出 + 朴素基线 |

## 快速开始

```bash
python3 /skills/weekly-skill/scripts/extract_paper.py --input /input/paper.pdf -o /app/work/paper_text.json --pretty
python3 /skills/weekly-skill/scripts/extract_figures.py --pdf /input/paper.pdf --paper /app/work/paper_text.json -o /app/output/figures
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --scaffold -o /app/work/outline.starter.json
#   写 /app/work/outline.json（一页一个 claim，每条挂证据）
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/work/outline_lint.json
python3 /skills/weekly-skill/scripts/verify_numbers.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/output/number_check.json
python3 /skills/weekly-skill/scripts/deck_builder.py --outline /app/work/outline.json --paper /app/work/paper_text.json [--template /input/template.pptx] -o /app/output/deck.pptx
python3 /skills/weekly-skill/scripts/render_check.py --deck /app/output/deck.pptx --out-dir /app/output/renders --expect-slides 8
python3 /skills/weekly-skill/scripts/make_result.py --outline /app/work/outline.json --paper /app/work/paper_text.json \
    --deck /app/output/deck.pptx --outline-report /app/work/outline_lint.json --number-report /app/output/number_check.json \
    --render-info /app/output/renders/render_info.json --build-info /app/output/build_info.json -o /app/output/result.json --pretty
python3 /skills/weekly-skill/tests/test_paper_to_ppt.py
```

## 依赖

Python 3.9+；`python-pptx` 与 `Pillow` 可选（没有 python-pptx 时用内置写入器，没有 Pillow
时跳过图件裁剪并在结果里说明）；系统工具 `pdftotext`/`pdftoppm`/`pdfinfo`/`pdffonts` 与
`soffice`（渲染检查）。不需要联网。

## 边界

- 只搬运论文里的证据：图号、页码、数字都必须在索引里存在（脚本强制）。
- 不重画图；裁剪失败就放编号+图注，如实记录。
- 不替代人的学理判断：claim 措辞由 Agent 写，脚本只核数字、图号、长度与备注重复。
