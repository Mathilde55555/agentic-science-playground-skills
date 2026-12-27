# template-faithful-slides

把论文内容**真正套进**给定的学术 PPT 模板：读出模板的母版 / 版式 / 占位符 / 主题字体与主题色，
按页面角色挑版式、把文字写进占位符（继承主题字号配色），量版式约束（溢出、越界、字号阶梯、
图片拉伸、对比度、整册一致性），再做 pptx↔PDF 导出比对（逐页文字召回、嵌入字体、图片数），
最后输出记录**模板继承链**、页级证据与偏差的 `result.json`。

## 包内容

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 入口：五步流程（读模板 → 读论文 → 大纲 → 填模板 → 量版式与比导出）、约束表、异常速查、自查清单 |
| `scripts/template_inspect.py` | 模板 → `template_profile.json`：版式清单、每个占位符（idx/type/几何）、主题字体（latin+ea）、主题色、页面尺寸 |
| `scripts/fill_template.py` | 按角色选版式 → 填占位符（title/body/picture）→ 页脚与页码（占位符或统一几何新建）→ 备注；写 `template_binding.json`（slide→layout→占位符→内容） |
| `scripts/layout_audit.py` | 溢出 / 越界 / 字号阶梯 / 图片拉伸 / 文字压图 / 对比度 / 整册一致性，逐条给出量出来的数字 |
| `scripts/export_parity.py` | soffice 导出 PDF 后逐页比文字召回、嵌入字体、每页图片数 |
| `scripts/extract_paper.py` `extract_figures.py` `rechart.py` | 论文文本/图/表索引、裁图、按数据表重绘 |
| `scripts/outline_lint.py` `verify_numbers.py` | 大纲规则、数字与图号溯源 |
| `scripts/deck_builder.py` `pptx_min.py` | 无模板时的内置生成器，也是 `fill_template` 的降级路径 |
| `scripts/deck_io.py` `deck_edit.py` | 读已有稿、锚定编辑、版本/diff/回滚（起始稿场景） |
| `scripts/render_check.py` `make_result.py` | 导出 PDF/PNG 与 `result.json` |
| `templates/` | `reference.json`（大纲模板、编辑指令、图表规格、字号阶梯与版式规则、备注写法、证据映射列）与 `result.schema.json` |
| `tests/` | 121 条断言（模板读数、占位符绑定、版式审计、导出比对、大纲规则、数字溯源、编辑与重绘） |
| `examples/` | 合成论文 + 示例大纲 + 表格 + 图表规格 + 编辑指令 + 模板生成脚本 + 期望输出 |

## 快速开始

```bash
python3 examples/make_demo_template.py /tmp/template.pptx          # 本包不带 .pptx（二进制）

python3 scripts/template_inspect.py --template /tmp/template.pptx -o work/template_profile.json --pretty
python3 scripts/extract_paper.py --input paper.pdf -o work/paper_text.json --pretty
python3 scripts/extract_figures.py --pdf paper.pdf --paper work/paper_text.json -o out/figures
python3 scripts/outline_lint.py --paper work/paper_text.json --outline work/outline.json -o work/outline_lint.json
python3 scripts/verify_numbers.py --paper work/paper_text.json --outline work/outline.json -o out/number_check.json
python3 scripts/fill_template.py --template /tmp/template.pptx --outline work/outline.json \
        --profile work/template_profile.json --figures-dir out/figures -o out/deck.pptx \
        --info out/build_info.json --binding out/template_binding.json
python3 scripts/layout_audit.py --deck out/deck.pptx --template /tmp/template.pptx -o out/layout_audit.json
python3 scripts/export_parity.py --deck out/deck.pptx --out-dir out/renders -o out/export_parity.json
python3 scripts/make_result.py --outline work/outline.json --paper work/paper_text.json --deck out/deck.pptx \
    --outline-report work/outline_lint.json --number-report out/number_check.json \
    --render-info out/renders/render_info.json --build-info out/build_info.json \
    --binding out/template_binding.json --layout-audit out/layout_audit.json \
    --export-parity out/export_parity.json --template-profile work/template_profile.json \
    -o out/result.json --pretty

for t in tests/*.py; do python3 "$t"; done
```

## 依赖

Python 3.9+；`python-pptx`（套模板版式必须，缺了会降级并如实记录 `template_mode`）、
`Pillow`/`matplotlib`（裁剪与重绘，可选）；系统工具 `soffice`、`pdftotext`/`pdftoppm`/
`pdfinfo`/`pdffonts`/`pdfimages`。不联网。

## 边界

- 不改模板设计（母版/版式/主题）；只往里填内容。
- 不改数字：`verify_numbers` 把每个数字回查论文。
- 不从图像估读数值；数据表有数才重绘。
- 版式的"好不好看"不自动判：脚本量可量化的约束，最终由人看 `renders/*.png`。
