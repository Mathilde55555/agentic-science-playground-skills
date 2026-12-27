# 合成 demo（自备样例，非官方测试案例）

官方 3 个固定案例在本环境没有下发（`datasets: []`），所以用一篇自制 1 页论文 +
一份自建 deck 演示两条入口。

## 输入

| 文件 | 说明 |
|---|---|
| `paper.txt` | 合成论文：Abstract + 4 节 + 2 张图注 + 1 张表注，含 55 个带单位数字 |
| `outline.json` | 8 页示例大纲（一页一个 claim、每条挂证据、每页有讲稿） |
| `table1.csv` | 论文 Table 1 的数值（3 行） |
| `chart_spec.json` | 从 `table1.csv` 重绘柱状图的规格（来源写 `Table 1, p. 1`） |
| `edits_v2.json` | 第 2 轮编辑指令（压标题、改要点、换一页中文、改备注） |
| `case.json` | `slide_budget: 8`、语言 en、`output_contract` |

## 路径 A：从论文生成

```bash
python3 scripts/extract_paper.py --input examples/demo_case/paper.txt -o /tmp/paper_text.json --pretty
python3 scripts/outline_lint.py --paper /tmp/paper_text.json --outline examples/demo_case/outline.json -o /tmp/outline_lint.json
python3 scripts/verify_numbers.py --paper /tmp/paper_text.json --outline examples/demo_case/outline.json -o /tmp/number_check.json
python3 scripts/deck_builder.py --outline examples/demo_case/outline.json -o /tmp/deck.pptx
python3 scripts/deck_edit.py --work /tmp/work --register --deck /tmp/deck.pptx --version v1 --reason initial
```

## 路径 B：改稿与迭代

```bash
python3 scripts/deck_io.py --deck /tmp/deck.pptx --dump -o /tmp/deck_dump.json
python3 scripts/deck_edit.py --work /tmp/work --deck /tmp/deck.pptx --edits examples/demo_case/edits_v2.json --version v2
python3 scripts/deck_edit.py --work /tmp/work --diff v1 v2 --pretty
python3 scripts/deck_edit.py --work /tmp/work --rollback v1 --deck /tmp/rolled_back.pptx
```

## 图表重绘（数据表 → 图）

```bash
python3 scripts/rechart.py --data examples/demo_case/table1.csv --spec examples/demo_case/chart_spec.json -o /tmp/figures
```

## 期望输出（`examples/expected/`，纯文本快照）

| 文件 | 内容 |
|---|---|
| `outline_lint.json` / `number_check.json` | 0 错 0 警；27 个数字全部 verified |
| `build_info.json` / `render_info.json` | 8 页；PDF 8 页 + 8 张 PNG，字体全嵌入 |
| `versions.json` | v1 起始稿、v2（4 个 op，3 页变化）与其 sha256/reason |
| `diff_v1_v2.txt` | 逐页 before/after 与字符数变化 |
| `result.json` | `status: success`，含 `versions`、`evidence_map`、`checks` |
| `baseline_outline.json` / `baseline_lint.json` | 朴素基线（段落切块）与其 41 个错误 |
