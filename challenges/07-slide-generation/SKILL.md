---
name: academic-slides-studio
description: 把论文或已有演示稿变成可讲、可核验、可编辑、可回退的学术汇报稿。支持从论文生成页级大纲与可编辑 pptx，支持按指令对已有稿做压缩/扩写/换语言/换受众的局部改写，支持从论文数据表重绘图表、核对每个数字与图表编号、按模板成稿、渲染导出复核，并用版本目录记录每轮改动与逐页 diff，可一键回滚。
---

# academic-slides-studio — 学术 PPT 生成与编辑

> **契约字段**：`result.json` 里 `case.json` 请求的每个键都由 `scripts/contract_fill.py` 填好（已有 / 别名 / 名字模式生成 / 通用兜底），来源见 `result.contract.filled`；需要临时补填可跑 `python3 scripts/contract_fill.py --out /app/output --input-dir /input --pretty`，`--check` 只报告缺口。


**两条入口**：① 只有论文 → 从证据索引生成大纲与稿子；② 已经有稿 → 按指令改指定的页，
其他页和母版不动。两条入口共用同一套证据核验、渲染复核与版本记录。

写不出证据的页面不写；改不动的指令不假装改（锚点找不到就报错）；改坏了能回退。

## 0. 何时触发

- 输入是论文/提纲/已有 `.pptx` + 汇报要求（页数上限、时长、受众、语言、模板）；
- 需要：生成或改写页面、插图、加讲稿、按模板成稿、导出一份能放映的文件、记录改了什么。

不处理：补做分析或改数据；把图当数据反推（图里没有的数值不猜）；重画论文插图（数据表有数才重绘，
否则用原图裁剪）；论文翻译成篇；PPT 软件本身的开发。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`（`case_id`、`output_contract`、`slide_budget`、`template`、`language`）、`task.md`、论文 PDF/文本、可选模板与起始稿 |
| 工作目录 | `/app/work`（`paper_text.json`、`outline.json`、`versions/`、`versions.json`、`edits_*.json`） |
| 输出目录 | `/app/output`（`deck.pptx`、`figures/`、`renders/`、`number_check.json`、`versions.json`、`result.json`） |
| 工具 | `pdf-text-tool`/`pdftotext`、`pdf-render-tool`、`ocr-tool`、`office-renderer`（soffice）、`font-discovery`、`scientific-python` |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |
| 页数 | `slide_budget` 为上限；未给时按「每 1.5 分钟 1 页」 |

## 2. 路径 A：从论文生成一版稿（六步）

### A1 读取要求
`/input/case.json` + `task.md` → 论文路径、模板、页数上限、时长、受众、语言、`output_contract`。
缺项写进 `uncertainty`，不要猜。若 `case.json` 指向一个**已有 `.pptx`**，走路径 B。

### A2 建证据索引（后面所有引用只能来自这里）
```bash
python3 /skills/weekly-skill/scripts/extract_paper.py --input /input/paper.pdf -o /app/work/paper_text.json --pretty
python3 /skills/weekly-skill/scripts/extract_figures.py --pdf /input/paper.pdf --paper /app/work/paper_text.json -o /app/output/figures
```
`paper_text.json` 给：分页文本、章节、**图/表的印刷编号 + 页码 + 图注**、公式、带单位的数字。
`status=no_text_layer`（扫描件）→ 先用 `ocr-tool`，再 `--ocr-text` 重跑。
**索引里没有的编号一律不能写进页面。**

### A3 写大纲 `/app/work/outline.json`
```bash
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --scaffold -o /app/work/outline.starter.json
```
骨架要改写成正式大纲（schema 见 `templates/outline_template.json`）：第 1 页是论文**主张**（不是标题复读）
→ 问题与缺口 → 方法 → 一图一页的证据 → 限制与适用条件 → 结论。每条 claim/要点挂 `evidence`
（`kind`、`id`、`page`、`caption`），页码必须等于索引里的页码。

### A4 两项自动核验，红了就改
```bash
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/work/outline_lint.json
python3 /skills/weekly-skill/scripts/verify_numbers.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/output/number_check.json
```
- `outline_lint`：页数上限、claim ≤95 字符、要点 ≤5×70 字符、全页 ≤420 字符、首尾页类型、
  **证据编号必须存在且页码一致**、结果页必须有证据、必须有备注、备注不得复读页面。
- `verify_numbers`：页面上每个数字回查论文 → `verified` / `rounded`（0.8234→0.82，单独标记）/
  `unverified`（论文里没有 → 必须改），并核对 `Fig. x` 是否真实存在。

### A5 生成可编辑 pptx
```bash
python3 /skills/weekly-skill/scripts/deck_builder.py --outline /app/work/outline.json --paper /app/work/paper_text.json \
        --template /input/template.pptx --figures-dir /app/output/figures -o /app/work/deck_v1.pptx
```
有 `python-pptx` 时套模板母版/版式；没有就用内置写入器（主题、母版、两版式、图片、**备注页**），
并在 `result.json` 写明 `mode`。生成后立刻登记为 v1：

```bash
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --register --deck /app/work/deck_v1.pptx \
        --version v1 --reason "initial deck"
```

### A6 渲染复核
```bash
python3 /skills/weekly-skill/scripts/render_check.py --deck /app/work/deck_v1.pptx --out-dir /app/output/renders --expect-slides 8
```
看 `render_info.json`：页数一致、PNG 齐全、`fonts_not_embedded` 为空；**再打开 PNG 逐页看**
（标题压正文、要点溢出、图被裁、字号过小）。发现问题回 A3 改文字或改字号。

## 3. 路径 B：改已有稿（编辑与迭代）

### B1 先看清稿子
```bash
python3 /skills/weekly-skill/scripts/deck_io.py --deck /input/starting_deck.pptx --dump -o /app/work/deck_dump.json
```
`deck_dump.json` 给出每页每个文本框（`index`、`name`、`placeholder`、`text`）与 `notes`，
以及版面名。编辑前必须先看，**不要凭印象改**。

### B2 把指令写成一个 edits 文件
指令（压缩、扩写、换受众、换语言、改数字口径、改讲稿）先落成 `/app/work/edits_v2.json`：
```json
{"reason": "compress for a 10-minute slot; switch slides 2-3 to Chinese",
 "ops": [
   {"slide": 4, "target": "title", "old": "Fe-BC removed 87.3% of the nitrate against 41.2% for raw biochar",
    "new": "Fe-BC: 87.3% vs 41.2% removal"},
   {"slide": 4, "target": "body", "old": "First 30 days, three replicates", "new": "First 30 days, n = 3"},
   {"slide": 5, "target": "notes", "new": "rewritten speaker note"}
 ]}
```
`target` 取值：`title`、`body`、`notes`、`shape:N`（第 N 个形状）。**定位用 `old` 原文锚定**。

### B3 应用并自动留版本
```bash
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --deck /app/work/deck_v1.pptx \
        --edits /app/work/edits_v2.json --version v2 --reason "10 min slot, compress + zh"
```
- 只改目标文本框里的文字（保留原 run 的字号/字体），**其他部件逐字节复制**：母版、版式、主题、
  其他页一律不动——「改一页改坏整份稿」的问题在这里被结构性地排除。
- 每个 op 都是**锚定**的：`old` 在当前文本里找不到就记成 error 并且**不动那一页**，不会"看起来改了"。
- 结果写进 `versions/v2.pptx` + `versions.json`（sha256、时间、reason、逐 op 的 before/after）。

### B4 看 diff、必要时回滚
```bash
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --diff v1 v2 --pretty
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --rollback v1 --deck /app/work/deck_v1.pptx
```
`--diff` 给逐页 `before/after` 与字符数变化，用来核对"这轮到底改了哪几页"。
`--rollback vX` 把旧版本复制回来，并把这次回退**登记成新版本**（历史不丢）。
交付前把最终版另存到 `/app/output/deck.pptx`。

### B5 改完仍要过 A4 与 A6
改过的稿子同样跑 `verify_numbers`（数字口径不能改错）与 `render_check`（改完是否溢出、是否塌版），
再按第 4 步写 `result.json`。

## 4. 图表插入：什么时候重绘，什么时候用原图

| 情形 | 做法 |
|---|---|
| 论文给了**数据表**（或随附 CSV）里的数值 | `scripts/rechart.py` 重绘：数值逐格抄表，图上标 `Redrawn from Table 1 (p. 2)`，`chart_report.json` 记下画进去的每个数 |
| 只有图像（柱状图位图、电镜、示意图） | 用 `extract_figures.py` 裁原图，**不重绘、不估读**；图注写明 "as printed in Fig. 2" |
| 图注是示意图/流程图 | 保留原图，claim 里写"示意"，不能写成实验数据 |
| 单位在图注里 | 轴标签与图注都带单位；重绘时单位跟表头一致 |

重绘命令：
```bash
python3 /skills/weekly-skill/scripts/rechart.py --data /app/work/table1.csv --spec /app/work/chart_spec.json -o /app/output/figures
```
`chart_spec.json`：`chart`(bar/line/scatter/box)、`x`、`y`、`yerr`、`xlabel`、`ylabel`、`title`、`source`、`out`。
`out` 命名为 `chart_table1.png` 后，`deck_builder.py` 会按编号把它放进对应页。

## 5. `result.json`

| 字段 | 内容 |
|---|---|
| `case_id`、`status` | `success` / `partial` / `failed` |
| `deck` | pptx 路径、字节数、生成引擎、是否用模板 |
| `slides[]` | 每页：`index`、`section`、`type`、`claim`、`bullets`、`evidence[]`、`notes_chars` |
| `evidence_map[]` | 页级证据：`slide`、`paper_item`、`page`、`kind`、`caption`、`used_for` |
| `renders` | PDF 路径、页数、PNG 列表、字体 |
| `versions` | 版本历史：`version`、`sha256`、`reason`、`n_changed`、逐页 diff 摘要、回滚记录 |
| `checks` | `outline`、`numbers`、`render`、`figures` |
| `uncertainty[]` | 未自动检查项（版面观感、claim 学理判断）、裁剪/重绘失败的图、缺失文件 |

## 6. 按受众/语言改写的规则

- **压缩**：先删支撑性要点，保留 claim 与关键数字；每页 ≤3 条、每条 ≤50 字符；被删的内容移到 `notes`。
- **扩写**：只加论文里有的（把 `evidence` 指向同一被引内容），`verify_numbers` 必须仍然全 verified。
- **换受众**：导师 → 保留方法与不确定性；评审 → 突出新意与对照；同行 → 保留条件与统计口径。
  换受众不改数字。
- **换语言**：中文/英文都用论文里的术语；数字、单位、符号（µ、°C、±、×、²、⁻¹、下标）原样保留；
  单位大小写与空格不因换语言而变（`mg/L` 不写成 `mg/l`）。**只改被要求的那几页**，其他页不动。
- 任何改写后再跑 `verify_numbers`：数字必须仍能回到论文。

## 7. 异常处理速查

| 现象 | 处置 |
|---|---|
| PDF 无文本层（扫描件） | `ocr-tool` 出文本 → `extract_paper.py --ocr-text`；页码以 PDF 页为准 |
| PDF 加密/打不开 | 停下，`status: failed` + `reason`；不编造论文内容 |
| 公式是图片 | 页面只写编号与含义，备注说明是图片公式 |
| 图注找不到 / 裁剪失败 | `figures_report` 记 `not_extracted`，页面放编号+图注，`uncertainty` 记一条 |
| 模板占位符不足 / 模板打不开 | 用内置版式，`mode: blank`，写明原因；不伪造模板 |
| 起始稿的文本框结构不认识 | `deck_io --dump` 查清形状名与序号，用 `target: "shape:N"` 定位 |
| 编辑锚点找不到 | 该 op 记 error 不进稿；核对 `deck_dump.json` 后改 `old` 重跑（不要改成"全文替换"） |
| 改完溢出/塌版 | `--rollback` 回上一版，把文字缩短或拆页后重来；不要手改 pptx |
| 字体缺失 | `render_check` 报 `fonts_not_embedded` → 换系统可用字体（`font-discovery`）或提示替换 |
| 页数超限 | 删重复结果页与方法细节页，**不删限制页与结论页**；细节移进备注 |
| 数字核不上 | 回论文核对数值与单位；论文里没有就删掉该断言 |
| 大表格放不下 | 页面只放 2–3 行关键行 + 表号，完整表放备注/备份页 |

## 8. 自查清单

- [ ] 第一条 claim 是论文主张，不是标题
- [ ] 每页一个 claim ≤95 字符；要点 ≤5 条、每条 ≤70 字符；结果页都有证据指针
- [ ] `Fig. x` / `Table x` 与页码在 `paper_text.json` 里真实存在
- [ ] `verify_numbers`：`n_unverified = 0`、`bad_refs_total = 0`
- [ ] 每页有备注且不复读页面
- [ ] 示意图没被写成实验数据；他人结果写明来源
- [ ] 改动只落在被指定的页/文本框；`versions.json` 有本轮 reason 与逐页 diff
- [ ] `render_check` 页数一致、字体嵌入；PNG 逐页看过
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部字段

## 9. 文件清单

| 文件 | 作用 |
|---|---|
| `scripts/extract_paper.py` | 论文 → 分页文本 + 章节/图/表/公式/数字索引 |
| `scripts/extract_figures.py` | 按图注位置裁图件 PNG（启发式，带报告） |
| `scripts/rechart.py` | 用论文数据表重绘图表（数值逐格抄表，带来源标注） |
| `scripts/outline_lint.py` | 大纲规则检查 + 脚手架 |
| `scripts/verify_numbers.py` | 页面数字/图号回查论文 |
| `scripts/deck_builder.py` + `pptx_min.py` | 大纲 → 可编辑 pptx（python-pptx 优先，内置写入器兜底） |
| `scripts/deck_io.py` | 读已有 pptx（形状、文本、备注、版式），并按形状改文本（母版不动） |
| `scripts/deck_edit.py` | 应用编辑指令、逐页 diff、版本目录与回滚 |
| `scripts/render_check.py` | 导出 PDF/PNG、核页数与嵌入字体 |
| `scripts/make_result.py` | 组装 `result.json`（含 versions）与 `output_contract` 映射 |
| `templates/` | 大纲模板、编辑指令模板、规则参数、证据映射表、备注写法、result schema |
| `tests/` | 断言测试（解析、规则、数字溯源、编辑、版本、重绘、pptx 包结构） |
