# academic-slides-studio

论文 → 可讲、可核验、可编辑、**可回退**的学术汇报稿。两条入口：

- **路径 A**：只有论文 → 证据索引 → 页级大纲 → 自动核验 → 生成可编辑 `.pptx` → 渲染复核。
- **路径 B**：已经有稿 → `deck_io --dump` 看清结构 → 写 `edits.json`（锚定改哪一页哪个框）→
  应用并按版本存档 → `--diff` 看逐页变化 → 需要就 `--rollback`。改文字只动那个文本框，
  母版、版式、主题、其他页字节不变。

## 包内容

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 入口：两条路径的完整步骤、判断规则、异常速查、自查清单 |
| `scripts/extract_paper.py` | 论文 → 分页文本 + 章节/图/表/公式/数字索引 |
| `scripts/extract_figures.py` | 按图注 bbox 裁出图件 PNG（启发式 + 失败报告） |
| `scripts/rechart.py` | 用论文**数据表**重绘图表，图上标 `Redrawn from Table 1 (p. 2)`，并记录画进去的每个数 |
| `scripts/outline_lint.py` | 大纲规则检查（长度、证据编号与页码、备注不复读）+ `--scaffold` |
| `scripts/verify_numbers.py` | 页面数字与图号回查论文（verified / rounded / unverified） |
| `scripts/deck_builder.py` + `pptx_min.py` | 大纲 → `.pptx`（python-pptx 优先、可用模板版式；内置写入器兜底） |
| `scripts/deck_io.py` | 读已有 `.pptx`（文本框、备注、版式）并按目标改文本；母版/版式/主题保持原样 |
| `scripts/deck_edit.py` | 应用编辑指令、写版本目录与 `versions.json`、逐页 diff、回滚 |
| `scripts/render_check.py` | soffice 导出 PDF/PNG、核页数、报未嵌入字体 |
| `scripts/make_result.py` | 组装 `result.json`（含 `versions`）与 `output_contract` 映射 |
| `templates/` | 大纲模板、编辑指令模板、图表规格模板、规则参数、证据映射、备注写法、result schema |
| `tests/` | 87 条断言（解析/规则/数字溯源/生成/编辑/版本/重绘） |
| `examples/` | 合成论文 + 示例大纲 + 表格 + 图表规格 + 编辑指令 + 期望输出 |

## 快速开始

```bash
# A. 从论文生成
python3 /skills/weekly-skill/scripts/extract_paper.py --input /input/paper.pdf -o /app/work/paper_text.json --pretty
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --scaffold -o /app/work/outline.starter.json
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --outline /app/work/outline.json
python3 /skills/weekly-skill/scripts/verify_numbers.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/output/number_check.json
python3 /skills/weekly-skill/scripts/deck_builder.py --outline /app/work/outline.json -o /app/work/deck_v1.pptx
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --register --deck /app/work/deck_v1.pptx --version v1 --reason "initial"

# B. 改稿与迭代
python3 /skills/weekly-skill/scripts/deck_io.py --deck /app/work/deck_v1.pptx --dump -o /app/work/deck_dump.json
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --deck /app/work/deck_v1.pptx --edits /app/work/edits_v2.json --version v2 --reason "10 min slot"
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --diff v1 v2 --pretty
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --rollback v1 --deck /app/work/deck_rollback.pptx

# 收尾
python3 /skills/weekly-skill/scripts/render_check.py --deck /app/work/deck_v2.pptx --out-dir /app/output/renders --expect-slides 8
python3 /skills/weekly-skill/scripts/make_result.py --outline /app/work/outline.json --paper /app/work/paper_text.json \
    --deck /app/work/deck_v2.pptx --outline-report /app/work/outline_lint.json --number-report /app/output/number_check.json \
    --render-info /app/output/renders/render_info.json --build-info /app/output/build_info.json \
    --versions /app/work/versions.json -o /app/output/result.json --pretty

python3 /skills/weekly-skill/tests/test_paper_to_ppt.py
python3 /skills/weekly-skill/tests/test_edit_and_chart.py
```

## 依赖

Python 3.9+；`python-pptx` 与 `Pillow`、`matplotlib` 可选（缺了都有降级路径并如实记录）；
系统工具 `pdftotext`/`pdftoppm`/`pdfinfo`/`pdffonts`、`soffice`。不联网。

## 边界

- 数字只搬不改：`verify_numbers` 会核每个数字是否能回到论文。
- 图只从数据表重绘，或直接用原图；**不从图像估读数值**。
- 只改被指定的文本框；锚点找不到就报错，不做全文替换。
- 不判断 claim 的学理性对错，只核数字、图号、长度与备注重复。
