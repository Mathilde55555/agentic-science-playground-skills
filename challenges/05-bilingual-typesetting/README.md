# figure-text-fix-bilingual

一个面向"科研图片文字修正 + 中英双语排版"的可复用 Skill：核对文字与符号、算清换行与
字号、给出可直接交给生图/改图模型的提示词，生成后**回读标签逐字比对**，再组装
`result.json`。

## 包内容

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 入口。触发条件、运行契约、五步流程、字段表、异常速查、自查清单 |
| `scripts/plan_labels.py` | 抽标签 → 符号/单位 lint → 限定语丢失检测 → 字号与换行 → 写 `prompt.md` |
| `scripts/layout_metrics.py` | 字宽（em）、换行（含中文禁则）、字号适配、框重叠检查 |
| `scripts/check_labels.py` | 回读文本与要求比对（NFKC、µ/μ、全半角归一），逐条明细 + 首字符差异 |
| `scripts/make_result.py` | 组装 `result.json`，`output_contract` 同义映射与不确定性登记 |
| `templates/` | 提示词模板、plan 模板、result schema、标签表模板 |
| `tests/test_text_tools.py` | 57 条断言（字宽/换行/适配/lint/归一/候选/mapping） |
| `examples/` | 合成 demo（SVG 图 + case.json + 回读文本 + 期望输出），非官方测试案例 |

## 快速调用

```bash
# 1 计划 + lint + 提示词
python3 /skills/weekly-skill/scripts/plan_labels.py --input-dir /input -o /app/work/label_plan --pretty
# 2 把 prompt.md 交给生图/改图模型，得到 /app/output/figure_<lang>.png
# 3 回读图上的标签，写成 observed_text.json，然后核对
python3 /skills/weekly-skill/scripts/check_labels.py \
    --plan /app/work/label_plan/plan.json --observed /app/work/observed_text.json \
    -o /app/output/label_check.json
# 4 组装结果
python3 /skills/weekly-skill/scripts/make_result.py \
    --plan /app/work/label_plan/plan.json --check /app/output/label_check.json \
    --image /app/output/figure_zh-en.png --language zh-en -o /app/output/result.json --pretty
# 测试
python3 /skills/weekly-skill/tests/test_text_tools.py
```

## 只依赖标准库

三个脚本都不需要 numpy/pandas，也不联网；生图模型由平台 harness 提供。

## 边界

- 文字内容以案例给定为准：不改写、不自行翻译、不删限定语。
- 语言版本严格按案例要求：只出要求的版本。
- 只改目标文字；图形、颜色、图例、刻度、箭头、比例尺保持原样（靠提示词约束 + 目视复核，
  不自动检测）。
- "图形是否保持原样"不在自动检查范围内，`result.json` 的 `uncertainty` 会写明这一点。
