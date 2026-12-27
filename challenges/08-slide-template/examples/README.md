# 合成 demo（自备样例，非官方测试案例）

官方 3 个固定案例在本环境没有下发（`datasets: []`），所以用一篇自制 1 页论文 +
一份自建模板演示"论文 + 模板 → pptx + PDF"。**.pptx 是二进制，不进包**，模板由
`make_demo_template.py` 现场生成。

## 输入

| 文件 | 说明 |
|---|---|
| `paper.txt` | 合成论文：Abstract + 4 节 + 2 张图注 + 1 张表注，含 55 个带单位数字 |
| `outline.json` | 8 页示例大纲（一页一个 claim、每条挂证据、每页有讲稿） |
| `table1.csv` / `chart_spec.json` | 论文 Table 1 的数值与重绘规格（来源写 `Table 1, p. 1`） |
| `edits_v2.json` | 第 2 轮编辑指令（起始稿场景） |
| `case.json` | `slide_budget: 8`、语言 en、`output_contract` |
| `make_demo_template.py` | 生成 16:9 模板（11 套版式、母版、主题字体与主题色） |

## 上手命令

```bash
python3 examples/make_demo_template.py /tmp/template.pptx
python3 scripts/template_inspect.py --template /tmp/template.pptx -o /tmp/work/template_profile.json --pretty
python3 scripts/extract_paper.py --input examples/demo_case/paper.txt -o /tmp/work/paper_text.json --pretty
python3 scripts/outline_lint.py --paper /tmp/work/paper_text.json --outline examples/demo_case/outline.json -o /tmp/work/outline_lint.json
python3 scripts/verify_numbers.py --paper /tmp/work/paper_text.json --outline examples/demo_case/outline.json -o /tmp/number_check.json
python3 scripts/rechart.py --data examples/demo_case/table1.csv --spec examples/demo_case/chart_spec.json -o /tmp/figures
python3 scripts/fill_template.py --template /tmp/template.pptx --outline examples/demo_case/outline.json \
        --profile /tmp/work/template_profile.json --figures-dir /tmp/figures -o /tmp/deck.pptx \
        --info /tmp/build_info.json --binding /tmp/template_binding.json
python3 scripts/layout_audit.py --deck /tmp/deck.pptx --template /tmp/template.pptx -o /tmp/layout_audit.json
python3 scripts/export_parity.py --deck /tmp/deck.pptx --out-dir /tmp/renders -o /tmp/export_parity.json
```

## 期望输出（`examples/expected/`，纯文本快照）

| 文件 | 内容 |
|---|---|
| `template_profile.json` | 11 套版式、58 个占位符、主题字体 Calibri、9 个主题色、13.333×7.5 in |
| `template_binding.json` | 8 页的 slide→layout→占位符绑定；`layouts_used = {Title Slide:1, Title and Content:7}` |
| `layout_audit.json` | `ok: true`，0 error 0 warning |
| `export_parity.json` | 8 页 PDF，`min_recall: 1.0`，字体全部嵌入 |
| `outline_lint.json` / `number_check.json` | 0 错 0 警；27 个数字全部 verified |
| `result.json` | `status: success`，含 `template`、`template_binding`、`layout_audit`、`export_parity` |
| `number_check.json` / `outline_lint.json` | 27 个数字全 verified；大纲 0 错 0 警 |
| （基线）| 朴素段落切块基线由 `baseline_naive.py` 现场生成，同一论文上 `outline_lint` 报 41 错 3 警 |
| `versions.json` / `diff_v1_v2.txt` | 起始稿场景的版本记录与逐页 diff |
