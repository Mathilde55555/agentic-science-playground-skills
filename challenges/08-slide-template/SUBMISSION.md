# SUBMISSION — 学术 PPT 模板与格式适配（学术汇报：组织页面，也保留证据映射）

## 好任务

**要解决的真实问题**：把论文内容塞进一份单位/会议给的模板，看起来容易，实际有四道坎：
① **模板有没有真被套上**——不少"生成"只是新建一个白板再把字放上去，母版、版式、占位符
根本没参与，交付时套不上统一版式；② **版式约束**——长标题、密要点在固定版心里溢出，
常见做法是把字号压到看不清；③ **图表适配**——图片被拉伸变形、图号与正文引用错位；
④ **整册一致与导出**——只修好封面和前三页，其余页还是旧的；导出 PDF 后字体被替换、文字消失。

**适用对象与场景**：研究生与科研人员做组会、开题、答辩、评审汇报。典型输入是一篇论文（PDF/文本）、
一个 `.pptx` 模板（可能有起始稿）、页数上限与受众时长。典型产出：套好模板的可编辑 `deck.pptx`、
导出 PDF/PNG、页级证据映射、**模板继承记录**与 `result.json`。

**明确不处理**：从零设计模板或改模板设计；补做分析改数据；从图像估读数值；判断 claim 的学理对错。

**为什么值得做**：这道题的成败只有三件事——模板是否被真实套用（继承关系可查）、页内内容与论文是否
对得上、整册能否被他人按记录复跑。这三件事都能用读数而不是用形容词回答：版式名、占位符 idx、
主题字体、字号、几何、PDF 每页的词召回率。把读数固化成脚本，就把"像一份 PPT"和"能进真实汇报
流程的 PPT"区分开了。

## 好作品

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 五步流程（读模板 → 读论文 → 写大纲并核验 → 填模板 → 量版式与比导出）、版式约束表、异常速查、自查清单；另含"起始稿先给"的编辑路径 |
| `template_inspect.py` | 读模板：幻灯片尺寸、**每套版式的名字与每个占位符（idx / type / 几何）**、主题字体（`major/minor` 的 latin 与 east-asian）、主题色（dk/lt/accent1-6）。python-pptx 与 XML 两条路径 |
| `fill_template.py` | **按页面角色选版式**（title → title slide，其余 → title+content，有 PICTURE 占位符就 `insert_picture`），把 claim 写进 title 占位符、要点写进 body 占位符（继承主题字号配色）、讲稿写进备注页；页脚（证据行）与页码优先用占位符，没有就用**统一几何**的新建文本框；有图时把 body 占位符收窄、图放另一列；把 `slide → layout → placeholder(idx/type) → 内容` 写进 `template_binding.json`，被迫新建文本框的地方标 `created_textbox` + `warnings` |
| `layout_audit.py` | 量六件事：**文本溢出**（按框几何与字号估行数 vs 容量）、越界、**字号阶梯与最小字号**、**图片拉伸**（显示宽高比 vs 像素宽高比，>2% 报错）、**文字压图**（文本框与图片重叠）、**对比度**（WCAG）、**整册一致性**（同一版式内标题位置、页脚字号、页码是否每页都在） |
| `export_parity.py` | 导出 PDF 后比：页数、**逐页文字词召回**（每页 ≥3 字符词有多少出现在该页，<90% 报警）、嵌入字体、每页图片数 |
| `extract_paper.py` `extract_figures.py` `rechart.py` | 论文文本/图/表索引、按图注 bbox 裁图、按论文数据表重绘（数值逐格抄表、图上印来源） |
| `outline_lint.py` `verify_numbers.py` | 大纲规则（长度、证据编号与页码、备注不复读）与数字/图号溯源 |
| `deck_io.py` `deck_edit.py` | 起始稿场景：读稿、锚定改文本（母版主题逐字节保留）、版本 / diff / 回滚 |
| `deck_builder.py` `pptx_min.py` | 无模板或 python-pptx 缺失时的内置生成器（也是降级路径） |
| `render_check.py` `make_result.py` | 导出 PDF/PNG；组装 `result.json`（含 `template_binding`、`layout_audit`、`export_parity`、`versions`、契约映射） |

**三处"靠实现而不是靠叮嘱"的约束**：

1. **模板真被套上**：每一页由 `prs.slides.add_slide(template_layout)` 实例化，文字写进该版式的
   占位符（`placeholder_idx` 可查），任务不写死文本框位置。测试里直接断言标题/正文绑定到了
   占位符、且第 1 页用的是 Title Slide 版式。
2. **溢出与压图**：有图时把 body 占位符收窄（保留原几何的 top/left/height）给图留列，而不是
   把文字压小；`layout_audit` 把"图压住文字"直接判为 error——这条规则是**实际踩到并修掉的**
   （第一次出图时图表盖住了右侧文字，`uncertainty` 里能看到修复前后的差别）。
3. **导出一致**：`export_parity` 逐页比对 PDF 文本与幻灯片文本（词召回），而不是只看页数。

## 好效果

**做过的验证（本机可复现）**

1. **单元测试三套 121 条断言全过**：
   - `tests/test_template_fit.py`（34 条）：模板读数（版式数、占位符 idx 与几何、主题字体、
     主题色、页面尺寸）；填模板（每页一个 slide、标题/正文绑定到真实占位符、第 1 页用 Title Slide、
     页脚每页都有、备注写进备注页、无占位符告警）；版式审计（干净稿 `ok=true`；故意造的溢出文本、
     被拉伸的图片、7 pt 小字分别被判 `text_overflow` / `picture_distorted` / `font_too_small`）；
     导出比对（PDF 页数=页数、`min_recall ≥ 0.9`、字体全部嵌入）；`output_contract` 的
     `template_binding` / `layout` / `export_check` 映射。
   - `tests/test_paper_to_ppt.py`（48 条）与 `tests/test_edit_and_chart.py`（39 条）：论文解析、
     大纲规则、数字溯源、编辑锚定与版本回滚、图表重绘与图表-页匹配。
2. **端到端演示**（`examples/`，自备合成材料 + `make_demo_template.py` 现场生成的 16:9 模板）：
   - 模板读数：11 套版式、58 个占位符、主题字体 Calibri、9 个主题色、尺寸 13.333×7.5 in。
   - 填模板：8 页，`layouts_used = {Title Slide: 1, Title and Content: 7}`，0 条告警
     （全部内容都进了占位符；页脚/页码按统一几何新建）。
   - 版式审计：`n_errors = 0, n_warnings = 0`；渲染出的第 6 页肉眼核对：标题两行、两条要点
     在左列、重绘图表在右列不重叠、页脚 `Evidence: Table 1 · p. 1`、右下角页码 6。
   - 导出比对：PDF 8 页 = 8 张幻灯片，`min_recall = 1.0`，字体全部嵌入，0 条告警。
   - 大纲与数字：`outline_lint` 0 错 0 警；`verify_numbers` 27 个数字全部 verified、0 bad refs。
3. **与"段落切块"朴素基线的对照**（同一篇论文，`examples/baseline_naive.py`）：基线 8 页、
   每页约 386 字符、**0 页有证据指针、0 页有备注**，`outline_lint` 报 **41 个错误 + 3 个警告**；
   本 Skill 在同一论文上 0 错 0 警、8 页全部有证据与备注、27 个数字全部可回溯，并且整册套在模板版式上。

**限制与没做到的（如实说明）**

- **官方 3 个固定案例没有下发**（`datasets: []`），所有验证都在自备合成论文与 `make_demo_template.py`
  生成的模板上完成，没有官方分数，也没有与平台"基础 Agent"的同输入对照。
- **版式审计是估算**：溢出按 0.52 em/字符估行数，不解析真实字形宽度；不同字体下会有偏差，
  所以最终仍要求看 `renders/*.png`（`result.json` 的 `uncertainty` 里写明）。
- **"好不好看"不自动判**：对比度、字号阶梯、几何一致性是量出来的，视觉平衡仍需人看。
- **图片裁剪是启发式**（图注上方一条带）：跨栏、图注在上方的 PDF 会裁错，失败会被记为
  `not_extracted` 并退回"编号+图注"。
- **模板支持分两档**：有 python-pptx 才能实例化模板版式；没有时降级到内置写入器（或仅继承主题
  色与字体），`result.json` 的 `template_mode` 会写明是 `layouts` / `theme-only` / `none`，
  并把这一条进 `uncertainty`——不假装套了模板。
- **导出比对只覆盖文字与字体**：图形对象是否被裁、备注是否错位不自动判（备注不渲染进 slide PDF）。
- **claim 的学理没有自动校验**：脚本只保证数字、图号、页码与论文一致。
