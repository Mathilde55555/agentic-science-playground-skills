# 最小调用示例（合成 demo，非正式案例）

> **这是合成样例**：`examples/demo_case/` 是人为构造的数据，用来演示接口与完整流程，
> **不是平台的 3 个固定案例**。`examples/expected/` 是它的示例输出（文本快照，
> 图件本身在运行时重新生成，包里不放二进制），**不代表正式案例结果**。

## 输入

| 文件 | 说明 |
|---|---|
| `sites_demo.csv` | 37 行：3 个站点 × 4 个采样日期 × 3 重复；注入 1 条整行重复、`NA`、`-999`、空单元格、`7,4`（小数逗号）、`1 480.0`（空格千分位，极端值） |
| `case.json` | `case_id` = `demo-fig-001`，`output_contract` 字段清单 |
| `task.md` | 任务：三站点分布比较（带 n 与显著性）、pH 时间趋势、hardness–nitrate 关系、独立可读图注、PDF+300 dpi PNG、89 mm 单栏 |

## 调用

```bash
python3 scripts/make_figures.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_figures.py --out /tmp/demo_out
python3 tests/test_figcore.py
```

## 示意输出（节选）

```json
{"status": "partial", "figures": 5, "selfcheck": "PASS", "errors": 0}
```

```json
{"ok": true, "checked": 35, "problems": [], "n_figures": 5}
```

| id | 图型 | 画布 | 说明 |
|---|---|---|---|
| fig1 | 折线 | 89 × 65 mm | pH 随采样日期变化，逐点标记 |
| fig2 | 箱线面板 A–C | 180 × 62 mm | pH / hardness / nitrate 按站点比较，含原始点、均值 95% CI、Holm 校正星号 |
| fig3 | 散点 | 89 × 65 mm | hardness vs pH，按站点着色 + 回归线 + r/p |
| fig4 | 相关热图 | 89 × 65 mm | 3 个数值变量的 Pearson r，色标固定 [-1,1] |
| fig5 | 直方图 | 89 × 65 mm | pH 分布按站点叠加 |

每张图导出 `fig1.pdf`（矢量、嵌字体）+ `fig1.png`（300 dpi），并带一段可独立读懂的图注
（见 `examples/expected/captions.md`）。

## 与朴素基线的对照（同一 demo）

```bash
python3 examples/baseline_naive.py examples/demo_case/sites_demo.csv
# figures=2 dpi=100 formats=png units=none n_labels=none caption=none
# cleaning=none (-999 kept, duplicates kept: 1)
```

| 项目 | 基线 | 本 Skill |
|---|---|---|
| 输出 | 2 张 100 dpi PNG | 5 张图，PDF（矢量）+ PNG（300 dpi） |
| 图型 | 默认柱状 + 饼图 | 折线/箱线面板/散点/热图/直方图 + 否掉的替代图型 |
| 单位 / n / 误差线 / 显著性 | 全无 | 全有，且写进图注与 `figure_spec.json` |
| 配色 | matplotlib 默认 | Okabe-Ito + 标记/纹理第二通道 + 灰度亮度差检查 |
| 复算 | 无 | selfcheck PASS（18）+ verify ok（35） |
