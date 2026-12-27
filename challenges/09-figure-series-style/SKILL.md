---
name: figure-series-consistency
description: 把一组科研插图统一成同一套素材与风格：先读案例的图稿、对象说明与可用素材，写一份共享 style.json（配色角色、字体栈、字号阶梯、节点几何、线宽）和一份素材库映射，再用同一套符号把每张图渲染成可编辑 SVG 与 PNG，逐项核验（配色/字体/字号/线宽/素材画法/节点数/标签/流向/交付物）后输出可复用的 asset_map.json 与 result.json。新增或替换图稿时沿用同一份样式与素材，不重新设计。
---

# figure-series-consistency — 系列图的素材与风格统一

**核心做法**：风格统一不是每张图各画一遍再调，而是**一套样式 + 一个素材库 + 逐图规格**：
`style.json` 决定怎么画（配色角色、字体栈、字号阶梯、节点几何、线宽、间距），
`assets/` 决定每个对象用什么图形，`figures/<id>.json` 只描述**这张图里有什么**。
一条命令把整套图渲染出来，再用一个检查器从**画出来的 SVG** 上量配色、字号、几何、素材画法是否一致，
以及标签、节点数、流向是否与规格一致。

## 0. 何时触发

- 输入是一组（或一组待增补的）科研示意图 + 参考样式/素材说明，要求统一风格并交付可编辑图稿；
- 要求交付：统一后的图（SVG + PNG 预览）、**可复用的素材对应关系**与**样式配置**、`result.json`；
- 只是给单张照片调色、或要生成写实插画（不是示意图）时不在本 Skill 范围。

**不处理**：编造科学内容或数据；改图里的事实、数字、标签含义；把示意图改成写实渲染；
不判断"顶刊风格/AI 味"。画什么由案例给的规格决定，本 Skill 只保证画得统一、画得对。

## 1. 运行契约

| 项 | 值 |
|---|---|
| Skill 位置 | `/skills/weekly-skill` |
| 输入 | `/input/case.json`（`case_id`、`output_contract`、图稿对象说明、可用素材、样式要求）、`task.md`、参考图/素材文件 |
| 工作目录 | `/app/work`（`style.json`、`figures/*.json`、`series.json`） |
| 输出目录 | `/app/output`（`figures/<id>.svg` + `.png`、`asset_map.json`、`style_check.json`、`result.json`） |
| 工具 | `official-deepseek-harness`；若案例明确要位图插画才调用生图模型（见 §6） |
| 预算 | 64 次模型请求 / 900 秒 / 单条 16384 token |

## 2. 六步流程（按顺序做，每步都有产物）

### S1 读案例，抽出三张清单

从 `/input/case.json` 与 `task.md` 读出并写进 `/app/work/case_notes.md`：

1. **图稿清单**：几张图、每张图的对象（节点）与连接、标签原文、朝向（左→右 / 上→下 / 多面板 a,b…）；
   案例明说的"不得改变"项（节点数、符号、顺序、标签）逐条抄下来。
2. **素材清单**：案例给了哪些素材文件或素材说明（"用层析柱表示过滤单元"），各属于哪类对象。
3. **样式要求**：配色、字体、字号、线宽、间距、图注位置等；没有明说的按 §3 的默认阶梯补全并记录。

```bash
cat /input/case.json; ls -R /input | head -50
```

### S2 写共享样式（一个文件管整册）

```bash
python3 /skills/weekly-skill/scripts/style.py --emit -o /app/work/style.json
python3 /skills/weekly-skill/scripts/style.py --check /app/work/style.json
```

`style.json` 里**只放规则**：`palette.roles`（命名角色，不写死在图里）、`typography.family`（字体栈）
与 `typography.ladder`（title/panel/label/annotation/legend/micro 各一个字号）、`stroke`（三档线宽 + 虚线）、
`node`（宽高、圆角、间距、图标框、标签内边距、淡色 tint）、`legend`/`arrow`/`panel` 度量、`rules`（最小字号、最大标签行数、缩字步长）。
案例给了样式要求就改这里，**不要**在图规格里覆盖颜色或字号。

### S3 建素材库（每个对象只用一种画法）

```bash
python3 /skills/weekly-skill/scripts/assets.py --list
python3 /skills/weekly-skill/scripts/assets.py --pick "层析柱过滤单元"      # 说明文字 → 素材
python3 /skills/weekly-skill/scripts/assets.py --register /input/asset/xxx.svg --name filter-unit \
        --title "过滤单元" --keywords "过滤,filter,膜" --role stage       # 案例给的素材入库
```

- 案例给的 SVG 素材：入库时把黑色描边统一改成 `currentColor`，渲染时由节点 `role` 上色 → 系列一致。
- 案例给的位图（png/jpg）**不能改色**：仍然入库并在 `asset_map.json` 里记 `kind=raster`，
  渲染时放进同样的图标框（等比、居中），`result.json` 的 `uncertainty` 会写明这条限制。
- 只有文字说明时用 `--pick` 找最接近的内置符号（17 个内置符号覆盖容器/反应器/膜/柱/泵/分子/催化/磁/电/热/传感/数据/取样等），
  选不到就自己画一个 100×100 的线条图标放进 `assets/icons/` 并登记（同样用 `currentColor`）。

### S4 写每张图的规格（只写内容，不写样式）

`templates/figure_spec_template.json` 是骨架。要点：

```json
{"figure_id": "fig1", "title": "图1 · 工艺流程", "orientation": "left-to-right",
 "nodes": [{"id": "n1", "label": "进水", "asset": "tank", "role": "water", "col": 0, "row": 0}],
 "edges": [{"from": "n1", "to": "n2", "label": "Q = 2 L/h"}],
 "annotations": [{"text": "pH 6.5-8.2", "at": "n1", "position": "below"}],
 "legend": [{"role": "water", "label": "进水单元"}]}
```

- `col`/`row` 给栅格位置（也可给 `x`/`y`）；**节点顺序 = 图的阅读顺序**，检查器会核对流向。
- 多面板用 `"panels": [{"letter": "a", "title": "…", "nodes": [...], "edges": [...]}]` + `"panel_cols": 2`。
- 标签用案例原文，换行用 `\n`；放不下时渲染器自己在阶梯内按 0.5 递减（不低于 `min_font`），
  **不要**在图规格里改字号。
- `role` 只能用 `style.json` 里的角色名：water / stage / material / energy / product / data / warning / neutral。

### S5 渲染并出 PNG 预览

```bash
python3 /skills/weekly-skill/scripts/render_series.py --figures-dir /app/work/figures \
        --style /app/work/style.json --assets-dir /skills/weekly-skill/assets \
        -o /app/output/figures --manifest /app/work/series.json --png --scale 2
# 新增或替换一张图：规则不变，只重画这一张
python3 /skills/weekly-skill/scripts/render_series.py --figures-dir /app/work/figures \
        --style /app/work/style.json -o /app/output/figures --manifest /app/work/series.json \
        --png --only fig3
```

PNG 由 `to_png.py` 的转换链产生（cairosvg → rsvg-convert → inkscape → ImageMagick），
实际用的引擎记在 `series.json` 的 `png_result.engine`；ImageMagick 的 SVG 渲染对箭头/圆角是近似，会进 `warnings`。

### S6 核验 + 写结果

```bash
python3 /skills/weekly-skill/scripts/make_asset_map.py --manifest /app/work/series.json \
        --assets-dir /skills/weekly-skill/assets --style /app/work/style.json -o /app/output/asset_map.json
python3 /skills/weekly-skill/scripts/style_check.py --figures-dir /app/work/figures \
        --out-dir /app/output/figures --style /app/work/style.json \
        --asset-map /app/output/asset_map.json -o /app/output/style_check.json
#   ok:false 时读 FAIL 行 → 回到 S4/S2 改，再渲染、再检查，直到 n_failed = 0
python3 /skills/weekly-skill/scripts/make_result.py --case /input/case.json \
        --series /app/work/series.json --style /app/work/style.json \
        --asset-map /app/output/asset_map.json --style-check /app/output/style_check.json \
        -o /app/output/result.json --pretty
```

`style_check.py` 量的是**画出来的 SVG**，不是规格自述：18 项检查覆盖

| 组 | 检查 |
|---|---|
| 样式一致 | 颜色只来自调色板角色/tint/背景；字体族唯一；字号在阶梯上（节点标签可缩不可低于 min_font）；线宽在档位内；节点框几何唯一 |
| 系列一致 | 同一素材在所有图里缩放/颜色/图形哈希一致；用到的角色都在 style 里；图标题基线一致 |
| 内容保真 | 规格里每个节点标签/边标签/注释/图例原文都出现在 SVG；节点 id 与数量一致；边数一致；流向与声明朝向一致 |
| 交付 | 每张 SVG 有非空 PNG；PNG 像素尺寸 = 画布 × scale；asset_map 覆盖系列里所有素材 |

**最后打开 `/app/output/figures/*.png` 看一眼**：脚本判的是规则，不是排版好不好看。

## 3. 默认样式（案例没给要求时用这套，并写进 `case_notes.md`）

- 画布：`margin 28`、白底、1 px 浅灰圆角外框。
- 配色（Okabe-Ito 血统，色盲友好）：water `#56B4E9`、stage `#0072B2`、material `#009E73`、
  energy `#D55E00`、product `#CC79A7`、data `#4C72B0`、warning `#E69F00`、neutral `#7B8794`；
  节点填充 = 角色色与白色按 0.12 混合，描边 = 角色色。**同一类对象永远同一角色**。
- 字体栈：`Noto Sans CJK SC, Source Sans Pro, DejaVu Sans, Arial, sans-serif`（含中文回退，避免豆腐块）。
- 字号阶梯：title 20 / panel 15 / label 12 / annotation 10.5 / legend 11 / micro 9；最小 9。
- 几何：节点 168×96、圆角 12、栅格间距 56×40、图标框 40、标签内边距 6。
- 线宽：框 1.0 / 节点 1.4 / 连接 1.6 / 细线 1.0，虚线 `5 4`。
- 标签最多 2 行，超长按 0.5 递减字号（≥9），仍放不下就在 S4 把标签写短（**先改字，不改字号**）。

## 4. 新增或替换一张图的规则（复用而不是重画）

1. 新图的 spec 只照 §2 S4 写 `nodes/edges/annotations`，**颜色、字体、字号、几何一律不写**；
2. `asset` 只能引用素材库里已有的 id；确实需要新符号就走 S3 `--register` 并写清来源；
3. 用 `--only <figure_id>` 渲染，`series.json` 会保留其余图并把新图并入系列；
4. 重新跑 `make_asset_map.py` 与 `style_check.py`——检查器会把新图和旧图放在一起比，
   任何新引入的颜色/字号/几何/素材画法都会报 FAIL；
5. 替换图（同一 `figure_id` 改内容）时保留 `figure_id`，版本差异可写进 `result.json` 的 `uncertainty` 或另存 `figures/v2/`。

## 5. 异常处理速查

| 现象 | 处置 |
|---|---|
| 案例素材是位图 | 入库为 `kind=raster`，等比放进同一图标框，`uncertainty` 写明不能改色 |
| 案例素材 SVG 带自己的颜色/字号 | 只保留图形，`fill/stroke` 归一为 `currentColor`；字号由 style 决定 |
| 找不到合适的符号 | 自己画 100×100 线条图标（6 px 圆头描边、`currentColor`）并 `--register` |
| 节点标签放不下 | 渲染器自动缩字/换行（≥min_font）；仍溢出就把标签写短或拆页，不改阶梯 |
| 中文变豆腐块 | 字体栈里没有 CJK 字面：加 `Noto Sans CJK SC`（或 `fc-list :lang=zh` 里有的）到 `typography.family` |
| PNG 缺失或引擎异常 | `to_png.py` 依次试 cairosvg/rsvg/inkscape/ImageMagick；都失败时 `result.json` 记 `status: partial` |
| 检查报 `font sizes` | 有文本不在阶梯上：改 spec 或 style，不要在 SVG 里手改 |
| 检查报 `orientation` | spec 里节点顺序与流向不符：按阅读顺序重排 `nodes`，或改 `orientation` |
| 检查报 `label` | 标签被截断或漏写：回到 S4 用案例原文 |
| 案例要求位图插画 | 才调用生图模型；产物放进 `figures/` 并记 `generated_by`，且仍需过同一套风格检查（走 SVG 的只限矢量） |
| 时间不够 | 先保证 1 张图的 SVG+PNG+style+asset_map 自洽，再逐张加，`result.json` 写 `partial` 与已完成的图 |

## 6. 关于"调用生图模型"

系列示意图的可核验性来自**节点数、标签、流向、画法一致**——这些都在矢量层可查，
所以本 Skill 默认用**确定性矢量渲染**（每个对象是同一份符号数据，硬条件可核对）。
只有案例明确要求位图/写实素材时才调用生图模型；届时它只负责那张位图素材，
构图、配色、字号仍由 `style.json` 与图规格约束，并在 `result.json` 记录
`generated_by: image-model`、模型名与该素材的适用范围，不让模型自由发挥整张图的结构。

## 7. 自查清单

- [ ] `/app/work/style.json` 通过 `style.py --check`，配色/字号/几何都在里面，不在图里
- [ ] 每张图的 spec 里只有内容（`nodes/edges/annotations/legend/panels`），没有颜色与字号
- [ ] `render_series.py` 无 warnings；每张图有 `.svg` 与 `.png`
- [ ] `style_check.py` 18 项全过（`n_failed = 0`），或 FAIL 项已在 `uncertainty` 说明
- [ ] `asset_map.json` 覆盖系列里出现的每个素材，且写了来源（内置/案例给定/自绘）
- [ ] `result.json` 有 `case_id`、`figures`、`style_config`、`asset_mapping`、`checks`、
      `uncertainty`，并满足 `output_contract`（缺的进 `contract_missing`）
- [ ] 新建/替换过至少一次图，并确认检查器仍然全过（证明规则可复用）
- [ ] 人眼看过 PNG：文字不重叠、箭头指向正确、图注在预期位置

## 8. 文件清单

| 文件 | 作用 |
|---|---|
| `scripts/style.py` | 生成/校验 `style.json`（配色角色、字体栈、字号阶梯、几何、线宽、规则） |
| `scripts/svgkit.py` | SVG 小工具：转义、文本宽度估算与折行、颜色混合/对比度、箭头 marker |
| `scripts/assets.py` | 素材库：`--list` / `--pick`（文字→素材）/ `--register`（案例素材入库并归一为 currentColor） |
| `scripts/render_figure.py` | 单图渲染器：栅格/面板布局、占位符几何、自动缩字、图例换行、边标签、注释 |
| `scripts/render_series.py` | 批量渲染 + `series.json`（画布、节点/边数、选中的字号、素材、sha256、PNG 引擎） |
| `scripts/to_png.py` | SVG→PNG 转换链（cairosvg → rsvg-convert → inkscape → ImageMagick），记录所用引擎 |
| `scripts/style_check.py` | 18 项一致性/保真/交付检查，读数来自 SVG 文件本身 |
| `scripts/make_asset_map.py` | 素材→图→节点 的可复用映射（含来源与复用规则） |
| `scripts/make_result.py` | 组装 `result.json` 并对齐 `output_contract` |
| `assets/icons/*.svg` + `assets/index.json` | 17 个内置符号（线条、`currentColor`、关键词可检索） |
| `templates/` | `style_template.json`、`figure_spec_template.json` |
| `tests/test_figkit.py` | 74 条断言：样式/素材/渲染/系列/PNG/检查（含 5 类缺陷注入）/result |
| `examples/demo_case/` | 3 张图的合成案例（含案例给定素材 `electrode.svg`）与期望输出 |
