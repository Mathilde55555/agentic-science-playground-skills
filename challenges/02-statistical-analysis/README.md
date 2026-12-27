# research-stats（v2.0） — 统计分析与结果解读 Skill

一个可被 Agent 调用的统计分析 Skill：把一份带缺失值、异常值、重复记录的科研数据，
按"先检查假设、再选检验、同时给效应量与区间、明确标注不确定性"的口径做成可复核结果。

- 入口：`SKILL.md`
- 主脚本：`scripts/run_analysis.py`（一条命令跑完整套分析）
- 图件：`scripts/figures.py` + `scripts/figcore.py`（箱线面板 / 直方图、配色、图注、导出）
- 复核脚本：`scripts/verify_contract.py`（契约 + 图件 + 数字复算）
- 统计内核：`scripts/stats_core.py`（可单独 import）
- 数据字典：`scripts/dictionary.py`（中英列名别名、范围/枚举/缺失码/必填、覆盖率与单位优先级）
- 测试：`tests/test_stats_core.py`（48 条，与 SciPy 交叉验证）+ `tests/test_analysis_extra.py`（26 条，回归/配对/契约映射） + `tests/test_v2_blocks.py`（46 条，字典/两组分支/配对检出/区间一致性）

## 依赖与版本

| 组件 | 版本/说明 |
|---|---|
| Python | ≥ 3.9（开发与验证用 3.12） |
| numpy / pandas | 必需，安装时自带版本即可（验证过 numpy 1.26 / pandas 2.2） |
| scipy | 必需（Shapiro、Levene、t、F、H、chi2、bootstrap 用 numpy） |
| matplotlib + Pillow | 出图用；缺失时 `figure_errors` 记录并跳过 `figures/`，其余结果不受影响 |
| sqlite3 | 标准库，读 `.sqlite/.db` 输入 |

无网络依赖，无本地路径依赖，全部随机性来自固定种子 `20240101`（bootstrap B=2000）。

## 安装与调用

```bash
# Skill 被平台安装到 /skills/weekly-skill
python3 /skills/weekly-skill/scripts/run_analysis.py \
        --input-dir /input -o /app/output --pretty
python3 /skills/weekly-skill/scripts/verify_contract.py \
        --input-dir /input --out /app/output
```

可选参数：

| 参数 | 作用 |
|---|---|
| `--plan path.json` | 指定分析计划（分组列、结果列、α、校正方法、`regression`、`paired`），覆盖自动计划 |
| `--case-id ID` | 覆盖 `case.json` 里的 `case_id` |
| `--no-figures` | 不画图（无 matplotlib 时自动跳过） |
| `--pretty` | 缩进输出 JSON |

## 输入

- `/input/case.json`：`case_id` 与 `output_contract`（必填字段清单）
- `/input/task.md`：任务说明（问题、口径、需要的证据）
- 数据：`*.csv` / `*.tsv` / `*.sqlite|*.db`（自动选行数最多的表作为主表）
- 可选：`plan.json`、数据字典 `*.csv`（只用于读单位注释，不参与计算）

## 输出（`/app/output`）

| 文件 | 内容 |
|---|---|
| `result.json` | 主结果：清洗、描述统计、推断、效应量、置信区间、解释、不确定性、来源、变更记录、自检、环境 |
| `plan.json` | 实际生效的分析计划（可复跑） |
| `tables/cleaned_table.csv` | 清洗后用于分析的表 |
| `tables/descriptive.csv` | 总体与分组描述统计 |
| `tables/tests.csv` | 每个比较的检验、p、效应量、CI、家族校正后 p |
| `tables/correlations.csv` | 数值列两两相关 + CI + Holm 校正 |
| `figures/*.pdf` `*.png` | 箱线面板 + 分组直方图（矢量 PDF + 300 dpi PNG，含图型理由与图注） |
| `run.log` | 版本、种子、计划、自检结论 |
| `selfcheck.json` | 从清洗表重算 n/均值/中位数并逐项比对 |

## 关键方法

1. **清洗**：缺失码 → NaN（不填补）；`1,250`/`7,4`/`1 480.0` 按分隔符约定显式解析；
   整行重复去重并报数；异常值只标注（Tukey 1.5 IQR、MAD z>3.5）。
2. **假设检查**：每组 Shapiro–Wilk，Levene（Brown–Forsythe）。
3. **选检验**：见 `SKILL.md` §4 的决策表；选择理由写进 `why`。
4. **效应量**：Cohen's d/Hedges g、η²/ω²、ε²、rank-biserial、Cramér's V，均带 bootstrap CI。
5. **多重比较**：事后 Holm、跨指标 Holm、相关家族 Holm，家族范围写明。
6. **解释**：每条结论包含检验、统计量、df、p、效应量量级、事后比较结果，并写明"相关非因果"。

## 适用边界

- 适用：横断面观测数据的分组比较与相关分析；CSV/TSV/SQLite 导出；2–10 个分组水平；
  每格至少 2 个观测。
- 不适用：配对/重复测量设计（`paired_t`、`wilcoxon` 存在但要显式调用）、生存分析、
  混合效应模型、缺失机制建模、因果推断、样本量估算。
- 明确不做：不填补缺失、不把未检出当 0、不因为 p<0.05 就说"有效/导致"。

## 自查

```bash
python3 tests/test_stats_core.py          # 48 条断言
python3 scripts/verify_contract.py --self-test
python3 scripts/run_analysis.py --input-dir examples/demo_case -o /tmp/demo_out --pretty
python3 scripts/verify_contract.py --input-dir examples/demo_case --out /tmp/demo_out
```

## 版本

1.1（见 `CHANGELOG.md`、`characterization.json`）。
