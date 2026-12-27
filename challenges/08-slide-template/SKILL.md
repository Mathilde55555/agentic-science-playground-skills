---
name: template-faithful-slides
description: 把论文内容真正套进给定的学术 PPT 模板：先读出模板的母版、版式、占位符与主题字体/主题色，按页面角色挑选版式并把文字写进占位符（继承字号与配色），处理字号阶梯、文本框溢出、图片等比缩放、页脚页码与整册一致性，再做 pptx↔PDF 导出比对（逐页文字召回、嵌入字体、图片数），最后输出记录模板继承链、页级证据与偏差的 result.json。
---

# template-faithful-slides — 学术 PPT 模板与格式适配

这道题的核心不是"生成幻灯片"，而是**模板有没有真的被套上**：每一页是不是从模板的版式
实例化出来的、文字是不是写进了版式里的占位符、主题字体与主题色有没有继承下来、整册的
标题位置 / 页脚 / 页码 / 字号层级是否一致、导出 PDF 之后字有没有丢。

**没有任何一步靠"看起来对"**：版式与占位符来自 `template_inspect.py` 的读数，绑定关系写进
`template_binding.json`，版式问题由 `layout_audit.py` 量出来，导出差异由 `export_parity.py` 比对。

## 0. 何时触发

- 输入是"论文/提纲 + 一个 `.pptx` 模板"（可选：起始稿、页数上限、受众、时长、语言）；
- 需要交付：套好模板的可编辑 `.pptx`、导出 PDF/PNG、页级证据映射、模板继承记录、`result.json`。

不处理：从零设计模板；改母版/版式的设计；补做分析或改数据；从图像估读数值；判断 claim 的学理对错。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`（`case_id`、`output_contract`、`slide_budget`、`template`、`language`）、`task.md`、论文、模板 `.pptx`、可选起始稿 |
| 工作目录 | `/app/work`（`paper_text.json`、`outline.json`、`template_profile.json`、`versions/`） |
| 输出目录 | `/app/output`（`deck.pptx`、`figures/`、`renders/`、`template_binding.json`、`layout_audit.json`、`export_parity.json`、`result.json`） |
| 工具 | `office-renderer`(soffice)、`pdftotext/pdftoppm/pdffonts/pdfimages`、`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`font-discovery`、`scientific-python` |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |

## 2. 五步流程

### T1 先把模板读明白（不要猜版式名）

```bash
python3 /skills/weekly-skill/scripts/template_inspect.py --template /input/template.pptx \
        -o /app/work/template_profile.json --pretty
```

`template_profile.json` 给：幻灯片尺寸、每套版式的名字与**每个占位符（idx / type / 几何）**、
主题字体（`major/minor` 的 latin 与 east-asian）与主题色（`dk1/lt1/accent1..6`）。
先看这几件事，再决定内容怎么写：

- 有没有 title slide 版式（title + subtitle）？有没有 section header？有没有 Title and Content？
- 正文占位符是 `BODY` 还是 `OBJECT`？有没有 `PICTURE` 占位符？
- 有没有 footer / slide-number 占位符？没有的话页脚要自己排，**但整册几何必须一致**（见 T4）。
- 主题里有中文字体（`minor_ea`）吗？没有而内容含中文 → 需要在 fill 后用 `font-discovery`
  指定可用的 CJK 字体，并在 `result.json` 记录。

### T2 读论文，建证据索引

```bash
python3 /skills/weekly-skill/scripts/extract_paper.py --input /input/paper.pdf -o /app/work/paper_text.json --pretty
python3 /skills/weekly-skill/scripts/extract_figures.py --pdf /input/paper.pdf --paper /app/work/paper_text.json -o /app/output/figures
```
论文给的是**数据表**时才用 `rechart.py` 重绘（数值逐格抄表），只有图像时用 `extract_figures.py` 裁原图。
索引里没有的图号不能写进页面。

### T3 写大纲并跑两项核验

```bash
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --scaffold -o /app/work/outline.starter.json
#   改写成 /app/work/outline.json：一页一个 claim（≤95 字符），要点 ≤5 条、每条 ≤70 字符，
#   每条挂 evidence（kind/id/page/caption），每页有 notes
python3 /skills/weekly-skill/scripts/outline_lint.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/work/outline_lint.json
python3 /skills/weekly-skill/scripts/verify_numbers.py --paper /app/work/paper_text.json --outline /app/work/outline.json -o /app/output/number_check.json
```
`outline_lint` 红在证据编号/页码/长度/备注重复上；`verify_numbers` 红在论文里找不到的数字
（`unverified`）或不存在的图号（`bad_refs`）。两者都要到 0。

### T4 填模板（版式 + 占位符 + 页脚页码 + 备注）

```bash
python3 /skills/weekly-skill/scripts/fill_template.py --template /input/template.pptx \
        --outline /app/work/outline.json --profile /app/work/template_profile.json \
        --figures-dir /app/output/figures -o /app/output/deck.pptx \
        --info /app/output/build_info.json --binding /app/output/template_binding.json
```

按页面角色挑版式（title → title slide；其余 → title+content；有 PICTURE 占位符就 `insert_picture`
而不是浮在页面上）。每页写进去的东西都登记在 `template_binding.json`：
`slide → layout → placeholder(idx/type) → 内容类型`，**没有占位符而被迫新建文本框的地方会标
`created_textbox: true` 并进入 `warnings`**——这就是"占位符缺失时的替代方案"的可查记录。

页脚（证据行）与页码：版式有 `FOOTER`/`SLIDE_NUMBER` 占位符就用它；没有就用统一几何的新建
文本框（第 1 页定下几何，后面每页照抄，字号一致）。

### T5 量版式 + 比对导出

```bash
python3 /skills/weekly-skill/scripts/layout_audit.py --deck /app/output/deck.pptx \
        --template /input/template.pptx -o /app/output/layout_audit.json
python3 /skills/weekly-skill/scripts/export_parity.py --deck /app/output/deck.pptx \
        --out-dir /app/output/renders -o /app/output/export_parity.json
```

`layout_audit` 量六件事：**文本溢出**（按框几何与字号算行数 vs 容量）、越界、字号阶梯与最小字号、
**图片是否被拉伸**（显示宽高比 vs 原始像素宽高比，>2% 即报）、**对比度**（WCAG，<3:1 报警）、
**整册一致性**（同一版式内标题位置、页脚字号、页码是否每页都在）。`n_errors` 必须为 0；
`warnings` 里属于"字号偏小/对比度不足"的，改大纲文字或换主题色后再跑。

`export_parity` 导出 PDF 后比：页数、**逐页文字召回**（每页 ≥3 字符的词有多少出现在 PDF 该页）、
嵌入字体、每页图片数。召回 <90% 通常是字体替换导致字没渲染出来——换字体或减小字符集后重导。
**最后打开 `renders/` 里的 PNG 逐页看一遍**（脚本不判版面"好不好看"）。

### T6 写 `result.json`

```bash
python3 /skills/weekly-skill/scripts/make_result.py --outline /app/work/outline.json --paper /app/work/paper_text.json \
    --deck /app/output/deck.pptx --outline-report /app/work/outline_lint.json --number-report /app/output/number_check.json \
    --render-info /app/output/renders/render_info.json --build-info /app/output/build_info.json \
    --binding /app/output/template_binding.json --layout-audit /app/output/layout_audit.json \
    --export-parity /app/output/export_parity.json --template-profile /app/work/template_profile.json \
    --input-dir /input -o /app/output/result.json --pretty
```

## 3. 版式约束（脚本量，人可复核）

| 约束 | 规则 | 谁检查 |
|---|---|---|
| 文本不溢出 | 估算行数 ≤ 框高/行距；超了就**缩短文字或换版式**，不准把字号压到 <10 pt | `layout_audit` |
| 字号阶梯 | 标题 > 正文 > 页脚；正文 ≥ 14 pt（信息密时 ≥ 12 pt），页脚 ≥ 9 pt | `layout_audit` |
| 页面边界 | 任何形状不得越出幻灯片（外扩 ≤0.02 in 容差） | `layout_audit` |
| 图片等比 | 显示宽高比与像素宽高比差 ≤2%；不许拉伸 | `layout_audit` |
| 对比度 | 文字与其背景 WCAG ≥ 3:1（大字号）/ 4.5:1（正文） | `layout_audit` |
| 整册一致 | 同一版式的标题位置、页脚字号、页码存在性一致 | `layout_audit` |
| 主题继承 | 文字写进占位符 → 继承主题字体与主题色，不在 run 上硬写字号/颜色 | `fill_template` 绑定记录 |
| 占位符替代 | 缺占位符就建统一几何的文本框，并记 `created_textbox` + `warnings` | `fill_template` |
| 导出一致 | PDF 页数=页数、逐页词召回 ≥90%、字体嵌入 | `export_parity` |

**改文字优先于改字号**：claim ≤95 字符、要点 ≤70 字符本来就是为这个定的；真放不下就拆页或
把细节移进备注。

## 4. 如果起始稿本来就给了（改而不是重做）

```bash
python3 /skills/weekly-skill/scripts/deck_io.py --deck /input/starting_deck.pptx --dump -o /app/work/deck_dump.json
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --register --deck /input/starting_deck.pptx --version v1
python3 /skills/weekly-skill/scripts/deck_edit.py --work /app/work --deck /input/starting_deck.pptx \
        --edits /app/work/edits_v2.json --version v2 --reason "fill the empty placeholders"
```
`deck_edit` 锚定改文字（找不到 `old` 就报错不动那一页），只替换目标文本框、母版与主题逐字节保留，
版本、逐页 diff、`--rollback` 都在 `versions.json` 里。改完同样要过 T5 的两个检查。

## 5. 异常处理速查

| 现象 | 处置 |
|---|---|
| 模板打不开 / 不是 pptx | 停下，`status: failed` + `reason`；不伪造模板 |
| 模板只有一两套版式 | 用现有版式；缺 body 占位符就新建文本框并记 `created_textbox` |
| 没有 footer / 页码占位符 | 统一几何新建（第 1 页定稿，后面照抄），字号一致 |
| 主题没有中文字体 | `font-discovery` 找可用 CJK 字体写进 run；导出后查 `export_parity.fonts` |
| 标题过长溢出 | 缩到 ≤95 字符；仍溢出就换 title-only 版式或拆页；**不缩字号** |
| 多图并排 | 各图等比缩放到容器内（`insert_picture` 已保持比例），必要时一页一图 |
| 图片拉伸报警 | 用 `insert_picture` 或按原始宽高比重算尺寸，别用固定 w/h 硬设 |
| 导出 PDF 页数不符 | 多半是隐藏页/空占位符；核对页数后重导并在 `uncertainty` 记 |
| 导出文字召回 <90% | 字体被替换：换嵌入字体或改用主题字体，重导复查 |
| 论文 PDF 无文本层 | `ocr-tool` → `extract_paper.py --ocr-text` |
| 页数超限 | 删重复结果页与方法细节页，不删限制页与结论页 |

## 6. 自查清单

- [ ] `template_binding.json` 里每页都有 `layout`，正文与标题都绑到占位符（`created_textbox` 越少越好）
- [ ] `layouts_used` 至少覆盖 title 与 content 两类版式
- [ ] `layout_audit.n_errors = 0`；字号 ≥10 pt；无越界；无拉伸图片
- [ ] `export_parity`：页数一致、`min_recall ≥ 0.9`、`fonts_not_embedded` 为空
- [ ] `verify_numbers`：`n_unverified = 0`、`bad_refs_total = 0`；`outline_lint.n_errors = 0`
- [ ] 每页有备注且不复读页面；示意图未写成实验数据
- [ ] `result.json` 含 `case_id`、`template_binding`、`layout_audit`、`export_parity`、`output_contract`

## 7. 文件清单

| 文件 | 作用 |
|---|---|
| `scripts/template_inspect.py` | 读模板：版式、占位符（idx/type/几何）、主题字体与主题色、页面尺寸 |
| `scripts/fill_template.py` | 按角色选版式 → 填占位符 → 页脚/页码 → 备注；写 `template_binding.json` |
| `scripts/layout_audit.py` | 溢出 / 越界 / 字号阶梯 / 图片拉伸 / 对比度 / 整册一致性 |
| `scripts/export_parity.py` | 导出 PDF 并逐页比文字召回、嵌入字体、图片数 |
| `scripts/extract_paper.py`、`extract_figures.py`、`rechart.py` | 论文文本/图/表索引、裁图、按数据表重绘 |
| `scripts/outline_lint.py`、`verify_numbers.py` | 大纲规则与数字/图号溯源 |
| `scripts/deck_builder.py`、`pptx_min.py` | 无模板时的内置生成器（也是 `fill_template` 的降级路径） |
| `scripts/deck_io.py`、`deck_edit.py` | 读已有稿、锚定编辑、版本/diff/回滚 |
| `scripts/render_check.py`、`make_result.py` | 导出 PDF/PNG 与 `result.json` |
| `templates/` | `reference.json`（大纲模板、编辑指令、图表规格、字号阶梯与规则参数、备注写法、证据映射列）与 `result.schema.json` |
| `tests/` | 断言测试（模板读数、占位符绑定、版式审计、导出比对、大纲规则、数字溯源） |
