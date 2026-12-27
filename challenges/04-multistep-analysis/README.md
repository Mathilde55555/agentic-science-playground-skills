# research-pipeline（v3.0） — 科研多步骤数据分析 Skill

一条命令跑完「导入 → 字段对齐 → 清洗 → 描述统计 → 假设检查后的推断 → 出图 → 报告 → 校验」，
把每一步的行数变化、规则、产物与失败原因都写进台账，并让报告里的每个数字都能回溯到
`result.json` 的字段。

- 入口：`SKILL.md`
- 编排器：`scripts/pipeline.py`（8 步，支持 `--resume` 断点续跑）
- 数字回填与表格渲染：`scripts/report_builder.py`
- 校验：`scripts/verify_pipeline.py`（契约、台账算术、报告正文数字、溯源路径、图件、复算）
- 内核：`scripts/stats_core.py`（假设检查/效应量/CI）、`scripts/figcore.py`（主题/配色/导出）
- 测试：`tests/test_pipeline.py`

## 依赖与版本

| 组件 | 版本/说明 |
|---|---|
| Python | ≥ 3.9（验证环境 3.12） |
| numpy / pandas / scipy | 必需 |
| matplotlib | 必需（出图；`pdf.fonttype=42` 嵌字体） |
| Pillow | matplotlib 保存 PNG 时使用 |
| sqlite3 | 标准库 |

无网络依赖；随机性来自固定种子 `20240101`。

## 调用

```bash
python3 scripts/pipeline.py --input-dir /input -o /app/output --work /app/work --pretty
python3 scripts/verify_pipeline.py --input-dir /input --out /app/output
```

| 参数 | 作用 |
|---|---|
| `--resume` | 复用 `/app/work/state.json` 中已成功的步骤，只跑剩下的 |
| `--force` | 忽略断点，全部重跑 |
| `--case-id ID` | 覆盖 `case.json` 的 `case_id` |
| `--pretty` | 缩进输出 JSON |

## 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `report.md` | 10 节报告：概要、字段对齐、清洗台账、描述统计、统计结果、图件、结论、不确定性、复现说明、数字索引 |
| `result.json` | 全部结构化结果 + `steps` 台账 + `report.numbers` + `selfcheck` |
| `ledger.json` | 独立的步骤台账（来自各步的 `rows_in/rows_out/rows_dropped/rules/seconds`） |
| `figures/*.pdf` `figures/*.png` | 箱线面板与散点，矢量 + 300 dpi |
| `tables/descriptive.csv` | 描述统计长表 |
| `run.log` | 版本、种子、步骤状态、数字条数 |

## 设计要点

1. **数字注册表**：报告正文的数字都要先 `Numbers.add(key, value, fmt, source)` 才能写进
   模板；未注册的占位符会直接报错。
2. **校验不看索引**：数字索引小节按构造会重复所有值，校验时会先切掉它再比对正文。
3. **台账算术**：每步记录 `rows_in/rows_out/rows_dropped`，校验器检查
   `rows_in - dropped == rows_out`。
4. **字段对齐**：副表有唯一完整共享列时左连接并报未匹配行；组内恒定的列（查表字段）
   只做描述统计，不做组间检验。
5. **断点续跑**：`/app/work/state.json` 记录每步状态与产物；import/align/clean 失败即停，
   修好后 `--resume` 从失败处继续；彻底失败也会写出一份说明原因的"未完成报告"。

## 适用边界

- 适用：1–3 张表（CSV/TSV/SQLite）、单分组（2–8 水平）、横断面数据的完整分析链。
- 不适用：时间序列/生存分析/混合效应/因果推断/实验设计与论文写作。
- 明确不做：不填补缺失、不手写报告数字、不隐藏失败步骤。

## 自查

```bash
python3 tests/test_pipeline.py
python3 scripts/verify_pipeline.py --self-test
python3 scripts/pipeline.py --input-dir examples/demo_case -o /tmp/demo_out --work /tmp/demo_work --pretty
python3 scripts/verify_pipeline.py --input-dir examples/demo_case --out /tmp/demo_out
```

## 版本

1.0（见 `CHANGELOG.md`、`characterization.json`）。
