# 合成 demo（自备样例，非官方测试案例）

官方 4 个测试案例（`case-G04R01`…`R04-input`）在本环境无法下载
（`playground task download` 报 `no SDK Vouch session at /root/.vouch/state.json`），
所以这里用一张自制的 SVG 图演示整条流程。

## 输入

| 文件 | 说明 |
|---|---|
| `demo_figure.svg` | 文本可读的示意折线图：含 4 个待修标签（`Temprature (degC)`、`Rate (umol/min)`、`k = 0.42 +/- 0.03 /min`、`n=12, p<0.05`） |
| `case.json` | 目标语言 `zh-en`、4 条标签的 old/new/zh/en 与 bbox、字体 16 px / 最小 12 px、`output_contract` |
| `task.md` | 一句话任务说明 |

## 跑一遍

```bash
python3 scripts/plan_labels.py --input-dir examples/demo_case -o /tmp/plan --pretty
python3 scripts/check_labels.py --plan /tmp/plan/plan.json \
        --observed examples/expected/observed_text_ok.json -o /tmp/label_check.json
# 模拟生成图（这里用占位文件），再组装 result.json
python3 scripts/make_result.py --plan /tmp/plan/plan.json --check /tmp/label_check.json \
        --image /tmp/figure_zh-en.png --language zh-en --input-dir examples/demo_case \
        -o /tmp/result.json --pretty
python3 tests/test_text_tools.py        # 57 条断言
```

## 期望输出（`examples/expected/`，纯文本快照）

| 文件 | 内容 |
|---|---|
| `plan.json` | 4 条标签的排版计划：字号、换行、字号是否放得下、lint 与语言检查结果 |
| `prompt.md` | 交给生图/改图模型的提示词（逐条替换 + 保留约束 + 语言规则 + 输出规格） |
| `label_table.csv` | id/old/new/zh/en/字号/行数 |
| `label_check.json` | 回读核对结果（正确回读 4/4 通过） |
| `observed_text_ok.json` | 模拟"从生成图里读回来的文字" |
| `result.json` | 平台约定的结果文件（status success，4 条标签全部 text_match） |

一份故意写错的回读（`L2` 用 `umol`，`L4` 缺英文行）会得到
`failed_ids: ["L2", "L4"]`，`L2` 报 `first_diff_at: 6`、期望 `μ` 实际 `u`。
