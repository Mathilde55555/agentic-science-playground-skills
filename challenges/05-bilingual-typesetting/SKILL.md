---
name: figure-text-fix-bilingual
description: 修正科研图片里的错字、单位与科学符号，并按案例要求输出中文、英文或中英双语版本。适用于给定了准确替换文字或中英对照表的图稿编辑任务：先核对文字与符号、算清换行与字号、规划文字位置，再给出可直接交给生图/改图模型的提示词，生成后回读标签与要求逐字比对并在必要时做限定修复。不自行翻译术语、不删科学限定语、不改动目标文字以外的图形与关系。
---

# figure-text-fix-bilingual — 文字修正与中英双语排版

修正图上的文字，是本 Skill 唯一的改动范围。**文字内容由案例给定，不由你决定**：
你负责核对、排版、生成和回读校验，不负责改写或翻译科学内容。

## 0. 何时触发

- 输入是一张科研图（PNG/PDF/PPT 截图/SVG 等）加一张**标签修正表**或**中英对照表**；
- 任务是"把错字/单位/符号改对"、"出中文版/英文版/双语版"、"长标签重新排版"；
- 需要给出修改后的图、标签核对结果和 `result.json`。

不处理：需要重新绘制图形或改数据；案例没给译文、需要你自行翻译专业术语；改图表的
配色、坐标范围、图例顺序。遇到这类要求，说明超出范围并保留原样。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`、`/input/task.md`，原图与（可选）标签表 |
| 工作目录 | `/app/work`（计划、提示词、回读文本） |
| 输出目录 | `/app/output`（生成图、`label_check.json`、`result.json`） |
| 必需交付 | `/app/output/result.json`（含 `case_id` 与 `output_contract` 全部字段）+ 案例要求语言版本的图 + 标签核对结果 |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 tokens |

## 2. 五步流程（按顺序做，别跳步）

### 第 1 步 — 读题，抽出一张"标签计划"

从 `/input/case.json` 与 `task.md` 里读出这五样，缺一样都要记进 `uncertainty`：

1. `source_image`：要改的原图路径；
2. **语言版本**：`zh` / `en` / `zh-en`（中英双语）。判断依据是案例文字
   （"中文版"、"English version"、"中英对照"、"bilingual"），**不要**按提问语言猜；
   案例只要一个版本，就只生成那一个版本，多余版本不加分还可能判为不合要求；
3. 标签清单：每条含 `id`、`old`（原图上的错误文字）、`new`（准确替换文字）或
   `zh`/`en` 对照，以及位置（bbox 或 like "bottom axis" 的口径）；
4. 字体要求（字族、原字号、最小字号）；
5. `output_contract` 字段清单。

自动抽取：`case.json` 常见键（`labels`/`targets`/`edits`、`language`/`target_language`、
`font`、`bilingual_pairs`/`glossary`）脚本能识别；**schema 不认识时，不要硬凑**：
按 `templates/plan_template.json` 手写一份 `plan.json`，把上面五项填进去。

```bash
python3 /skills/weekly-skill/scripts/plan_labels.py --input-dir /input -o /app/work/label_plan --pretty
# 或： --plan /app/work/plan.json
```

产出 `plan.json`、`label_table.csv`（id/old/new/zh/en/字号/行数/是否放得下）、
`prompt.md`（可直接交给改图模型）、`lint.json`。

### 第 2 步 — 核对文字与符号（只核对给定文字，不改写）

跑 `plan_labels.py` 会做两类检查，结果都要读：

- **符号与单位 lint**：`ug`→`µg`、`uM`→`µM`、`mg/l`→`mg/L`、`+/-`→`±`、
  `3 x 4`→`3×4`、`m/s2`→`m/s²`、`R2`→`R²`、`P < 0.05`→`p < 0.05`、双空格。
- **限定语丢失检测**：原标签里有 `± ≈ ≤ ≥ × °C % n = SD SEM 95% CI P < log kDa rpm`
  之类，而给的替换文字里没有 → 必须回到案例原文确认；**确认不了的，按案例文字
  照抄并在 `uncertainty` 里写明，绝不为了排版删限定语**。

你这一步的职责是"照抄 + 报警"，不是"润色"。给定文字即使不合你的习惯（例如案例
写 `°C` 而你习惯 `℃`），也以案例为准，逐字符复制——µ(U+00B5)、°、±、×、上标
⁻¹、下标 ₂、全角括号都要保留。

### 第 3 步 — 排版规划（换行、字号、位置）

`plan_labels.py` 已按每个标签的 bbox 用 `layout_metrics.py` 算出字号与换行；
没有 bbox 的标签用原字号作起点。规则如下，脚本给不出可行解时按这些规则人工定：

| 情形 | 做法 |
|---|---|
| 文字比原来的框宽 | 先换行（英文按词断、中文按字断、遵守禁则），再降字号 |
| 英文长标签 | 最多 3 行；每行 20–32 字符最易读；不要在 `± 0.03`、`n = 12` 中间断开 |
| 中文长标签 | 每行 8–14 个字；行首不放 `，。）%`，行尾不留 `（` |
| 字号 | 起点 = 原字号；最小 ≥ 原字号 70% 且 ≥ 图高的 1.6%（以 480 px 高为例约 10 px）|
| 仍放不下 | 把标签**外移**（放到框外，必要时加一条同色细指引线），或拆成两行/两个标签；不要删字 |
| 中英双语 | 中文行在上、英文行在下；两行同字号、行距 1.2×；两行共用原标签的水平锚点；标签整体可再外移 8–16 px 避免压到曲线 |
| 与图形/其他标签重叠 | 优先外移与换行，不优先缩字号；缩字号不得超过最小字号 |
| 符号标签（如 `k = 0.42 ± 0.03 min⁻¹`）| 中英同形，只写一行 |

`layout_metrics.check_overlaps()` 可用来核对候选框：`label_pairs` 与 `protected_hits`
都必须为空。

### 第 4 步 — 调用生图/改图模型

用 `prompt.md` 作为提示词（模板见 `templates/edit_prompt_template.md`），按工具能力选最快的
可行路径，**三条路线按优先级**：

1. **局部重绘（首选）**：把每条标签的 bbox 当 mask，只重绘文字区域，其余像素不动。
   提示词里逐个区域写清"replace `old` with `new`"，字号与换行用算出的值。
2. **参考图 + 约束**（工具只能整图生成时）：附上原图，提示词开头三句强调
   "只改下列文字、其他一切保持像素级一致、保持画布尺寸与长宽比"。
3. **两段式**（模型把字写错时）：先要一张把目标文字区域抹成底色的干净底图，
   再在指定位置写入给定文字；或二次编辑只重跑失败的标签。

每次调用都要求：画布尺寸/长宽比与原图一致；不要新增边框、水印、说明文字；
不要动图例、刻度、误差棒、箭头、比例尺等未列出的元素。案例只要一个语言版本，就
只回一张图。

### 第 5 步 — 回读标签并逐字核对（必做，不可跳过）

从生成的图里**重新读一遍**所有目标标签（用你的视觉能力或 OCR），把所有可能读错的
标签都写进 `/app/work/observed_text.json`（`{"L1": "…", "L2": "…"}`，双语标签按
"中文行\n英文行"记），然后：

```bash
python3 /skills/weekly-skill/scripts/check_labels.py \
    --plan /app/work/label_plan/plan.json \
    --observed /app/work/observed_text.json \
    -o /app/output/label_check.json
```

- `all_ok: true` → 进入第 6 步。
- 有 `failed_ids` → 写一条**只针对失败标签**的修复提示词（"仅把 L2 的 `umol` 改成
  `µmol`，其余不变"），重跑一次，最多 2 轮；仍失败就在 `result.json` 的 `uncertainty`
  里写清哪个标签、错在哪个字符（`check_labels.py` 会给出 `first_diff_at` 与
  期望/实际字符）。
- `extra_labels` 非空 → 图里出现了清单外的文字，说明模型改多了，回退到上一版或在
  提示词里点名"不要改这几个"。

### 第 6 步 — 写 `result.json`

```bash
python3 /skills/weekly-skill/scripts/make_result.py \
    --plan /app/work/label_plan/plan.json --check /app/output/label_check.json \
    --image /app/output/figure_zh-en.png --language zh-en --input-dir /input \
    -o /app/output/result.json --pretty
```

`make_result.py` 只记录真实发生的事：图不存在就写进 `uncertainty`，标签没对上就
`status: partial`，`output_contract` 的键按同义表映射（`labels`←`labels`、
`label_check`←`label_check`、`images`←`images`…），映射不到的键置 null 并列出。

## 3. 结果字段（`result.json`）

| 字段 | 内容 |
|---|---|
| `case_id` | 案例 ID |
| `status` | `success`（全部标签对上且有图）/ `partial` / `failed` |
| `language` | `zh` / `en` / `zh-en`，与案例要求一致 |
| `images[]` | 生成的图路径（只写真实存在的文件） |
| `labels[]` | 每条：old / new / zh / en / 换行 / 字号 / 回读文本 / `text_match` / `language_ok` |
| `label_check` | `n_ok`、`n_failed`、`failed_ids`、`extra_labels`、逐条比对明细 |
| `layout` | 字体、是否溢出、lint 警告数、语言问题 |
| `prompt_file` | 交给生图模型的提示词文件 |
| `uncertainty[]` | 没做自动化检查的项（如"图形是否保持原样"需目视确认）、未读清的标签、缺失文件 |

## 4. 异常处理速查

| 现象 | 处理 |
|---|---|
| `case.json` 没有可识别的标签列表 | 手写 `plan.json`（`templates/plan_template.json`），`--plan` 传入；不要猜 |
| 案例没给某个语言版本 | 只生成要求的那一个，并在 `uncertainty` 说明 |
| 给的译文和原标签语义不一致 | 按案例照抄，`uncertainty` 记一条"译文由案例给定，未复核" |
| 模型把 `µ` 写成 `u`、`°` 丢了、`±` 变 `+/-` | 属于文字不准确，进入第 5 步修复；修复提示词里直接写字符码（`\u00b5`、`\u00b0`） |
| 模型把英文字体或字号改了 | 提示词补"keep the original font family and size"；仍不行记入 `uncertainty` |
| 文字溢出框 | 换行 → 外移 → 加指引线；不得低于最小字号，不得删词 |
| 生成图尺寸/长宽比变了 | 要求按原尺寸重出；或后处理裁回原尺寸，并在 `uncertainty` 记录 |
| 中英双语里英文写错 | 只修英文行；中文行保持不动 |
| 图片读不出文字（分辨率太低） | 要求 2× 超分重出；仍读不出就写 `uncertainty`，不要标 `text_match: true` |

## 5. 自查清单（交付前逐条打勾）

- [ ] 每条标签的文字与案例**逐字符**一致（含 µ ° ± × ² ⁻¹ ₂ 与全角/半角）
- [ ] 语言版本与案例要求一致，未多出未要求的版本
- [ ] `label_check.all_ok` 为 true，或 `failed_ids` 已写进 `uncertainty`
- [ ] 无文字溢出、重叠、压住关键图形；双语两行同字号、中文在上
- [ ] 非目标元素（图形、颜色、图例、刻度、箭头、比例尺）未改
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部字段（`contract_missing` 为空）

## 6. 脚本与资源

| 文件 | 作用 |
|---|---|
| `scripts/plan_labels.py` | 抽标签、符号/单位 lint、限定语丢失检测、字号与换行、生成 `prompt.md` |
| `scripts/layout_metrics.py` | 字宽估算（em）、按宽换行（含中文禁则）、字号适配、框重叠检查 |
| `scripts/check_labels.py` | 回读文本与要求逐字比对（NFKC/µ-μ/全半角归一），输出逐条明细 |
| `scripts/make_result.py` | 组装 `result.json`，做 `output_contract` 映射与不确定性登记 |
| `templates/` | 提示词模板、plan 模板、result schema、标签表模板 |
| `tests/` | 三个脚本的单元测试 |

只有这三个 python 脚本是硬依赖（标准库）；不联网、不读凭据。
