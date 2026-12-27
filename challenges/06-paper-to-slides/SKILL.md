---
name: paper-to-academic-slides
description: 把一篇论文（PDF/文本）变成可讲、可核验、可编辑的学术汇报 PPT。先建立论文证据索引（章节、图、表、页码、数字），再按页写主张、要点和讲稿，用脚本检查每个数字与图表引用是否真的来自论文，按模板生成可编辑的 .pptx 并渲染成 PDF/PNG 复核，最后输出带页级证据映射的 result.json。适用于组会、会议、答辩的论文转幻灯片任务。
---

# paper-to-academic-slides — 论文转学术 PPT

> **契约字段**：`result.json` 里 `case.json` 请求的每个键都由 `scripts/contract_fill.py` 填好（已有 / 别名 / 名字模式生成 / 通用兜底），来源见 `result.contract.filled`；需要临时补填可跑 `python3 scripts/contract_fill.py --out /app/output --input-dir /input --pretty`，`--check` 只报告缺口。


论文是连续叙述，PPT 是页级主张。本 Skill 只做一件事：**把主线、证据、页面绑在一起**，
并保证页面上每个数字、每个"Fig. x"都能在论文里找到。写不出证据的页面不要写。

## 0. 何时触发

- 输入是一篇论文（PDF 或文本）+ 一份汇报要求（页数上限、时长、听众、模板、语言）；
- 需要产出可编辑的 .pptx、页级证据映射、渲染预览和 `result.json`。

不处理：改数据或补做分析；重画论文插图（只裁剪原图）；把论文翻译成另一种语言的长文；
推测论文没写的结论。案例没给模板时不造模板，用清晰的内置版式并在 `result.json` 说明。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`（含 `case_id`、`output_contract`）、`/input/task.md`、论文文件、可选模板 `.pptx` |
| 工作目录 | `/app/work`（`paper_text.json`、`outline.json`、检查报告） |
| 输出目录 | `/app/output`（`deck.pptx`、`figures/`、`renders/`、`number_check.json`、`result.json`） |
| 可用工具 | `pdf-text-tool` / `pdftotext`、`pdf-render-tool`、`ocr-tool`、`office-renderer`（LibreOffice）、`font-discovery` |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |
| 页数 | 以案例给的 `slide_budget` 为上限；没有给就按「每 1.5 分钟 1 页」算 |

## 2. 七步流程（按顺序做）

### 第 1 步 — 读题，抽出五件事

从 `/input/case.json` 与 `task.md` 读出：① 论文文件路径；② 模板（若有）；③ 页数上限与时长；
④ 听众与语言；⑤ `output_contract` 字段清单。任何一项缺失就记进 `uncertainty`，不要猜。

### 第 2 步 — 建论文证据索引（一切引用的来源）

```bash
python3 /skills/weekly-skill/scripts/extract_paper.py --input /input/paper.pdf \
        -o /app/work/paper_text.json --pretty
python3 /skills/weekly-skill/scripts/extract_figures.py --pdf /input/paper.pdf \
        --paper /app/work/paper_text.json -o /app/output/figures
```

得到 `paper_text.json`：`pages[]`（每页原文）、`sections[]`、`figures[]`/`tables[]`（**印刷编号 +
页码 + 图注**）、`refs[]`、`numbers[]`。`status` 必须是 `ok`；若是 `no_text_layer`（扫描件），
先用 `ocr-tool` 出文本，再 `--ocr-text /app/work/ocr.txt` 重跑。

`extract_figures.py` 会按"图注上方一条带"裁出 `fig1.png`、`fig2.png`…（启发式，报告写在
`figures/figures_report.json`）。裁剪失败不影响行文：在 `result.json` 里记 `not_extracted`，
页面只放编号与图注。

**这一步之后，你只允许引用索引里存在的编号与页码。** 索引里没有 "Fig. 3"，就绝不能写 "Fig. 3"。

### 第 3 步 — 写主线大纲（`/app/work/outline.json`）

先跑脚手架，再逐页改写（**不要把脚手架原样交出去**）：

```bash
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json \
        --scaffold -o /app/work/outline.starter.json
```

大纲 schema 见 `templates/outline_template.json`。页序遵循论文自身的贡献，不是段落顺序：

| 位置 | 页面类型 | 内容 |
|---|---|---|
| 第 1 页 | `title` | **论文的主结论或交付物**（不是论文标题复读）：一句 ≤95 字符 |
| 第 2 页 | `claim` | 问题与缺口：为什么这件事值得做 + 已有做法差在哪 |
| 第 3 页 | `claim` | 方法一句话 + 2–4 个关键设置（材料/样本/条件） |
| 中间 2–5 页 | `figure` / `table` | **一页一张图/表，对应一个结果**：把该图最能支持的一句写成 claim |
| 倒数第 2 页 | `claim` | 限制与适用条件： sulfate 上限、pH 区间、循环次数这类边界 |
| 最后 1 页 | `summary` | 结论 + 下一步；不再引入新数据 |

写页的三条硬规则：

1. **claim 一句话、可证伪、限于该图能支持的范围**。写"Fe-BC 在 48 天里去除 87.3% 硝酸盐，
   对照为 41.2%"，不要写"Fe-BC 是理想材料"。
2. **要点 3–5 条，每条 ≤70 字符**，只放数字、条件、对比，不放方法细节（细节进备注）。
   全页文字 ≤420 字符（脚本会算）。
3. **每条 claim/要点挂证据**：`evidence: [{kind: figure|table|section, id: "Fig. 1",
   page: 2, caption: "…"}]`。`kind` 与 `id` 必须与索引一致，`page` 必须等于索引里的页码
   （脚本会核）。结果页没有证据 = 不合格。

**图的类型要写清楚**：如果图注/正文说它是 schematic、diagram、illustration、conceptual，claim
里必须写 "示意" 或 "示意图"，不能当成实验数据（"示意图显示…"而不是"结果表明…"）。
如果某个数据是引用他人工作的，claim 里写明 "reported by …" / "as reported in …"，不能当本文结果。

### 第 4 步 — 两项自动检查，红了就改到不红

```bash
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json \
        --outline /app/work/outline.json -o /app/work/outline_lint.json
python3 /skills/weekly-skill/scripts/verify_numbers.py --paper /app/work/paper_text.json \
        --outline /app/work/outline.json -o /app/output/number_check.json
```

- `outline_lint` 管：页数上限、首尾页类型、claim/要点长度、占位符残留、**证据编号不存在**、
  **页码与论文不一致**、结果页无证据、缺备注、备注抄幻灯片、备注与页面词面重合 >60%。
- `verify_numbers` 管：**页面上每个数字是否真的来自论文**。`unverified` 说明这个数记错了或
  是编的——回到论文改成原值，不要删掉证据改成模糊说法。`rounded` 表示你把 0.8234 写成 0.82，
  这是允许的，但要在备注或 claim 里保持四舍五入口径一致。`bad_refs` 表示写了一个论文里不存在
  的图号，必须改。

### 第 5 步 — 生成可编辑 PPT

```bash
python3 /skills/weekly-skill/scripts/deck_builder.py --outline /app/work/outline.json \
        --paper /app/work/paper_text.json --template /input/template.pptx \
        --figures-dir /app/output/figures -o /app/output/deck.pptx
```

- 有 `python-pptx` 时用模板的母版/版式（`mode: template`），没有就退到内置写入器
  （`mode: blank` 或 `template-theme`，只继承模板的主题色与字体，不继承版式——这一点会写进
  `result.json`）。
- 每页：标题=claim；正文=要点（字号按文字量在 18→12 pt 间自动取能放下的最大档）；有图时
  图放在右侧、要点在左侧；图注 "Fig. 1 · p. 2"；页脚 "Evidence: Fig. 1, Table 1 · p. 2"；
  右下角页码；**讲稿写进备注页（notes），不印在幻灯片上**。
- 模板存在就**必须**用它：不要覆盖模板的母版、配色、页脚样式；不要新增模板没有的装饰。

### 第 6 步 — 渲染并看一眼

```bash
python3 /skills/weekly-skill/scripts/render_check.py --deck /app/output/deck.pptx \
        --out-dir /app/output/renders --expect-slides 8
```

检查 `render_info.json`：`pages` 等于页数、`png` 数量与页数一致、`fonts_not_embedded` 为空
（有未嵌入字体就换成可用字体或提示用户安装）。**然后用视觉能力打开生成的 PNG 逐页看**：
标题是否换行压到正文、要点是否溢出、图片裁剪是否切掉了坐标轴或图注、字号是否过小。发现问题
改 outline（缩短要点）再重跑第 5–6 步。渲染这一步只记录转换结果，不替你判断版面好不好。

### 第 7 步 — 组装 `result.json`

```bash
python3 /skills/weekly-skill/scripts/make_result.py --outline /app/work/outline.json \
    --paper /app/work/paper_text.json --deck /app/output/deck.pptx \
    --outline-report /app/work/outline_lint.json --number-report /app/output/number_check.json \
    --render-info /app/output/renders/render_info.json --build-info /app/output/build_info.json \
    --figures-report /app/output/figures/figures_report.json --input-dir /input \
    -o /app/output/result.json --pretty
```

## 3. `result.json` 字段

| 字段 | 内容 |
|---|---|
| `case_id`、`status` | `success` / `partial` / `failed`（缺图、检查未过即 partial） |
| `deck` | pptx 路径、字节数、生成引擎、是否用模板 |
| `slides[]` | 每页：`index`、`section`、`type`、`claim`、`bullets`、`evidence[]`、`notes_chars` |
| `evidence_map[]` | 页级证据映射：`slide`、`paper_item`（如 `Fig. 1`）、`page`、`kind`、`caption`、`used_for` |
| `renders` | PDF 路径、页数、PNG 列表、实际使用的字体 |
| `checks` | `outline`、`numbers`、`render`、`figures` 四项的 ok 与细节 |
| `uncertainty[]` | 未自动检查的事项（版面观感、claim 措辞的学理性判断）、裁剪失败的图、缺文件 |
| `output_contract` | 映射到的字段、`contract_missing` |

## 4. 讲稿（备注）怎么写

备注是给讲的人用的，不是页面的复读：**一句过渡 + 一句"让听众看哪里" + 一句被问到时的补充证据**，
80–400 字符。禁止把 bullet 原句复制进去（`outline_lint` 会报）。

- 好：`Point at the gap between the two curves, not at the mean. The error bars are SD of three
  replicates, so the separation is outside the noise.`
- 差：`Fe-BC removed 87.3% of the nitrate against 41.2% for raw biochar.`（重复页面）

## 5. 异常处理速查

| 现象 | 处置 |
|---|---|
| PDF 无文本层（扫描件） | `ocr-tool` 出文本 → `extract_paper.py --ocr-text`；页码以 PDF 页为准 |
| PDF 加密 / 打不开 | 不能解就停下，写 `status: failed` + `reason`；不要编造论文内容 |
| 公式是图片 | 页面上只写编号（`Eq. 3`)与含义，不猜符号；备注里说明这是图片公式 |
| 图注找不到或裁剪失败 | `figures_report` 记 `not_extracted`，页面保留编号+图注，`uncertainty` 记一条 |
| 模板占位符不足 / 模板无法打开 | 用内置版式，`mode: blank`，并写明原因；不要伪造模板 |
| 字体缺失 | `render_check` 报 `fonts_not_embedded`，改用系统可用字体（`font-discovery` 查）或提示替换 |
| 页数超限 | 先删重复结果页与"方法细节"页，绝不删限制页与结论页；把细节移进备注 |
| 数字核不上 | 回论文核对该数与该单位；确实不在论文里就删掉这条断言或换成论文里的表述 |
| 表格太大放不下 | 页面只放 2–3 行关键行 + 表号图注，完整表放备注或备份页 |
| 长标题溢出 | 把 claim 缩到 ≤95 字符（脚本限制），或拆成 claim + 副行 |

## 6. 自查清单

- [ ] 第一页说的是论文的主张，不是论文标题
- [ ] 每页一个 claim，≤95 字符；要点 ≤5 条、每条 ≤70 字符
- [ ] 每个 `Fig. x` / `Table x` 与 `page` 都在 `paper_text.json` 里真实存在
- [ ] `verify_numbers` 的 `n_unverified = 0`、`bad_refs_total = 0`
- [ ] 每页都有备注，且不是页面文字的复读
- [ ] 示意图没有被写成实验数据；他人结果写明了来源
- [ ] pptx 打开后 8 页（或预算页数）、字体嵌入、页码与证据页脚在位
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部字段

## 7. 文件清单

| 文件 | 作用 |
|---|---|
| `scripts/extract_paper.py` | 论文 → 分页文本 + 章节/图/表/公式/数字索引 |
| `scripts/extract_figures.py` | 按图注位置裁出图件 PNG（启发式，带报告） |
| `scripts/outline_lint.py` | 大纲规则检查 + 脚手架生成 |
| `scripts/verify_numbers.py` | 页面上每个数字/图号回查论文 |
| `scripts/deck_builder.py` | 大纲 → 可编辑 pptx（优先 python-pptx，含模板版式） |
| `scripts/pptx_min.py` | 无依赖的 pptx 写入器（备用引擎） |
| `scripts/render_check.py` | 导出 PDF/PNG，核页数与嵌入字体 |
| `scripts/make_result.py` | 组装 `result.json` 与 `output_contract` 映射 |
| `templates/` | 大纲模板、规则参数、证据映射表、备注写法示例 |
| `tests/` | 48 条断言 |
