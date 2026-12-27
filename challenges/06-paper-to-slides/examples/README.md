# 合成 demo（自备样例，非官方测试案例）

官方 3 个固定案例在本环境没有下发（`playground task download` 的 `datasets: []`），
所以用一篇自制的 1 页论文演示整条链路。

## 输入

| 文件 | 说明 |
|---|---|
| `paper.txt` | 合成论文：Abstract + 4 节 + 2 张图注 + 1 张表注，含 55 个带单位数字 |
| `outline.json` | 8 页示例大纲（一页一个 claim，每条挂证据指针，每页有讲稿） |
| `case.json` | `slide_budget: 8`、语言 en、`output_contract` 字段 |

## 一键跑

```bash
python3 scripts/extract_paper.py --input examples/demo_case/paper.txt -o /tmp/paper_text.json --pretty
python3 scripts/outline_lint.py --paper /tmp/paper_text.json --outline examples/demo_case/outline.json -o /tmp/outline_lint.json
python3 scripts/verify_numbers.py --paper /tmp/paper_text.json --outline examples/demo_case/outline.json -o /tmp/number_check.json
python3 scripts/deck_builder.py --outline examples/demo_case/outline.json --paper /tmp/paper_text.json -o /tmp/deck.pptx
python3 scripts/render_check.py --deck /tmp/deck.pptx --out-dir /tmp/renders --expect-slides 8
python3 scripts/make_result.py --outline examples/demo_case/outline.json --paper /tmp/paper_text.json \
    --deck /tmp/deck.pptx --outline-report /tmp/outline_lint.json --number-report /tmp/number_check.json \
    --render-info /tmp/renders/render_info.json --build-info /tmp/build_info.json -o /tmp/result.json --pretty
python3 tests/test_paper_to_ppt.py
```

## 期望输出（`examples/expected/`，纯文本快照）

| 文件 | 内容 |
|---|---|
| `outline_lint.json` | ok=true，0 错误 0 警告 |
| `number_check.json` | 27 个数字全部 verified，0 unverified，0 bad refs |
| `build_info.json` | 8 页，引擎、每页字号与拟合情况 |
| `render_info.json` | 8 页 PDF + 8 张 PNG，字体全部嵌入 |
| `result.json` | `status: success`，8 页 slides、8 条 evidence_map、checks 全 true |
| `baseline_outline.json` / `baseline_lint.json` | 朴素基线（段落切块）大纲与其 41 个错误 |

## PDF 路径（图件裁剪）

论文为 PDF 时先 `extract_paper.py --input paper.pdf`，再
`extract_figures.py --pdf paper.pdf --paper paper_text.json -o figures`。本地用 matplotlib
生成的 2 页示例 PDF 试过：抽到 6 章节 / 1 图 / 20 个数字，裁出的 `fig1.png` 为 1217×862 px。
