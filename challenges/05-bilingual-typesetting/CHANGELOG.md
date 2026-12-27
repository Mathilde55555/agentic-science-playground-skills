# CHANGELOG — figure-text-fix-bilingual

## v1.0

- 首个版本：`SKILL.md` 五步流程（读题 → 核对文字与符号 → 排版规划 → 调生图模型 → 回读校验）
  + `result.json` 组装。
- `scripts/plan_labels.py`：标签抽取（多种 case schema）、符号/单位 lint 13 条、限定语
  丢失检测、按 bbox 的字号与换行规划、`prompt.md` 生成。
- `scripts/layout_metrics.py`：em 字宽、按宽换行（中文禁则）、字号适配、重叠检查。
- `scripts/check_labels.py`：逐字比对（NFKC/µ=μ/全半角归一）、首字符差异、extra labels、
  语言合规、多候选形式（双语两行块 / 单行 / 符号型）。
- `scripts/make_result.py`：`result.json` + `output_contract` 同义映射 + `uncertainty`。
- `tests/test_text_tools.py`：57 条断言。
- `examples/`：SVG 合成 demo（4 个错字标签，zh-en 目标）与期望输出（纯文本快照）。
