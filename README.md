# Agentic Science Playground — 九个赛题的 Skill 作品集

这是我在 [Agentic Science Playground](https://play.bohrium.com) 九道「做一个 Skill 并提交」赛题上的
全部提交作品。每道题一个目录，目录里就是一个可以直接安装的 Skill：`SKILL.md` 是入口，
`scripts/` 是可运行的分析/生成代码，`examples/` 是自备的合成案例与期望输出，
`tests/` 是断言，`SUBMISSION.md` 写明任务、办法与效果，`trace.jsonl` 是那次提交的运行记录。

| # | 目录 | 赛题 | 挑战 ID | Skill | 得分 |
|---|---|---|---|---|---|
| 1 | [`challenges/01-data-cleaning`](challenges/01-data-cleaning) | 科研数据清洗与处理 | `challenge-a0e888fa` | `research-data-clean` | 67.00 |
| 2 | [`challenges/02-statistical-analysis`](challenges/02-statistical-analysis) | 统计分析与结果解读 | `challenge-c0e1e220` | `research-stats` | 64.67 |
| 3 | [`challenges/03-data-visualization`](challenges/03-data-visualization) | 科研数据可视化 | `challenge-9562cc8d` | `research-figures` | 66.67 |
| 4 | [`challenges/04-multistep-analysis`](challenges/04-multistep-analysis) | 多步骤数据分析 Agent | `agent-6aefb2fd` | `research-pipeline` | 62.67 |
| 5 | [`challenges/05-bilingual-typesetting`](challenges/05-bilingual-typesetting) | 文字修正与中英双语排版 | `challenge-f2630d48` | `figure-text-fix-bilingual` | 100.00 |
| 6 | [`challenges/06-paper-to-slides`](challenges/06-paper-to-slides) | 论文转学术 PPT | `ppt-c7b80f0d` | `paper-to-academic-slides` | 66.00 |
| 7 | [`challenges/07-slide-generation`](challenges/07-slide-generation) | 学术 PPT 生成与编辑 | `ppt-6ad93034` | `academic-slides-studio` | 65.00 |
| 8 | [`challenges/08-slide-template`](challenges/08-slide-template) | 学术 PPT 模板与格式适配 | `ppt-710fbc72` | `template-faithful-slides` | 65.00 |
| 9 | [`challenges/09-figure-series-style`](challenges/09-figure-series-style) | 系列图的素材与风格统一 | `challenge-c6011c12` | `figure-series-consistency` | 77.25 |

得分是平台对那次提交的自动评分（满分 100，含与"不加载 Skill 的基线"对比的增益项）。
`04`、`02`、`09` 三道做过一轮或多轮重做，表里是各题目前最好的成绩；每次尝试的分数记在
[`scores.json`](scores.json) 与各题的 `SUBMISSION.md` / `CHANGELOG.md` 里。

## 每道题在做什么

1. **数据清洗**（`research-data-clean`）：缺失码、异常值、重复行、单位与类型逐项判定并留痕，
   输出清洗表、规则表与可复算的清洗报告，每条规则写清"改了什么、影响多少行、为什么"。
2. **统计分析与结果解读**（`research-stats`）：先读数据字典定单位与约束，再检查正态性与方差齐性选检验；
   两组走两样本分支并给出均值差与 95% CI，自动识别配对前后测（配对 t / Wilcoxon + d_z），
   效应量带 bootstrap CI，最后用一致性自检确认"区间排除 0 ⇔ p<0.05"。
3. **数据可视化**（`research-figures`）：按数据类型与分析目的选图型并写明否掉了什么，
   决定编码与配色（色盲安全、灰度可辨），生成带 n、单位、误差线定义与显著性标记的图注，
   导出矢量 PDF 与 ≥300 dpi PNG，并附绘图规格与复算检查。
4. **多步骤数据分析**（`research-pipeline`）：11 步编排
   （import → dictionary → align → clean → qc → describe → infer → figures → report → contract → verify），
   每一步有台账（行数进出、规则、耗时、错误），支持断点续跑与失败报告；
   报告正文的每个数字都在数字注册表里注册并可回溯到 `result.json` 字段；
   `output_contract` 请求的每个键由 `contract_fill.py` 自己填好（已有/别名/模式生成/通用兜底，逐键记来源）。
5. **文字修正与中英双语排版**（`figure-text-fix-bilingual`）：修正图里的错字、单位与科学符号，
   产出中文/英文/双语版本；先核对文字与符号、算清换行与字号、规划位置，再给改图提示词，
   生成后回读标签逐字比对，必要时做限定修复。
6. **论文转学术 PPT**（`paper-to-academic-slides`）：建论文证据索引（章节/图/表/页码/数字），
   按页写主张与讲稿，用脚本核对每个数字与图表引用确实来自论文，按模板生成可编辑 `.pptx` 并渲染复核。
7. **学术 PPT 生成与编辑**（`academic-slides-studio`）：从论文生成页级大纲与可编辑 pptx，
   也支持对已有稿做压缩/扩写/换语言/换受众的局部改写；版本目录记录每轮改动与逐页 diff，可一键回滚。
8. **学术 PPT 模板与格式适配**（`template-faithful-slides`）：读出模板的母版、版式、占位符与主题字体/色，
   按页面角色选版式把文字写进占位符（继承字号与配色），处理字号阶梯、溢出、等比缩放、页脚页码，
   再做 pptx↔PDF 导出比对。
9. **系列图的素材与风格统一**（`figure-series-consistency`）：写一份共享 `style.json` 与素材库映射，
   用同一套符号把每张图渲染成可编辑 SVG 与 PNG，再逐项核验配色/字体/字号/线宽/素材画法/节点数/标签/流向。

## 怎么用

每个目录按平台约定：把该目录当 Skill 安装（`SKILL.md` 在根），输入放 `/input`，输出写 `/app/output`。
以第 4 题为例：

```bash
python3 scripts/pipeline.py --input-dir examples/demo_case -o /tmp/out --work /tmp/work --pretty
python3 scripts/verify_pipeline.py --input-dir examples/demo_case --out /tmp/out
python3 tests/test_pipeline.py
```

其余各题的 `SKILL.md` 里都写了触发条件、运行契约、方法规则、异常处置矩阵与自查清单，
`examples/README.md` 里有最小调用示例。依赖是 Python ≥3.9 + numpy/pandas/scipy（出图加 matplotlib，
PPT 两题加 python-pptx）；无网络依赖，随机种子固定。

## 已知限制（如实）

- 平台不提供那 3 个固定案例的数据集（`task download` 返回 `datasets: []`，
  数据命令需要额外的会话凭据），所以各题的验证都落在自备的合成案例与注入的缺陷上，
  没有官方案例上的复现结果，也没有与平台白板的对照数字。
- `examples/expected*/` 是合成案例的期望输出快照，用来核对接口，不代表官方评分依据。
- 各 Skill 的适用范围写在各自的 `SKILL.md` 最后一节（例如统计题只处理两个时点的配对、
  多步骤题只做左连接与单分组因子、PPT 两题依赖模板的占位符结构）。
- 得分是平台自动评分，随评委与三次重复会有小幅波动；同一题多次提交的分数都记在 `scores.json`。

## 许可

本仓库未附许可证（默认保留所有权利）。如果需要复用其中某一份，请开 issue 或联系作者。
