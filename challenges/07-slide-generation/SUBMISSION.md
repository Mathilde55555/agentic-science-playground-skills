# SUBMISSION — 学术 PPT 生成与编辑（学术汇报：组织页面，也保留证据映射）

## 好任务

**要解决的真实问题**：同一份研究材料要反复变成不同场合的幻灯片（组会、开题、答辩、评审），
难点不是"生成页面"，而是四件事同时成立：**取舍与重排**（哪些结果单独占一页、方法压到几条）、
**数字与图表不跑偏**（数字不按印象取整、图号与页码对得上、图注与图上标注一致）、
**模板与版面不塌**（母版/字体/页脚不被覆盖，导出 PDF 不换字、不溢出、不裁图）、
**多轮迭代可回溯**（改一页别改坏整份稿；改坏了能回到上一版，说得清哪一版是交付版）。

**适用对象与场景**：科研人员与研究生做学术汇报。典型输入是一篇论文 PDF（或文本/提纲）、
可选模板 `.pptx` 与起始稿、汇报要求（页数上限、时长、受众、语言）；典型产出是可编辑
`deck.pptx`、页级证据映射、渲染预览、版本记录与 `result.json`。

**明确不处理**：补做分析或改数据；从图像里估读数值（图里没有的数值不猜）；重画论文插图
（数据表有数才重绘，否则用原图裁剪）；整篇翻译；PPT 软件本身的开发；判断 claim 的学理对错。

**为什么值得做**：这条链路每个课题组每周都在走，而且**几乎每一步都能自动核**——数字在不在原文、
图号存不存在、页码对不对、讲稿抄不抄页面、改完之后母版有没有被顺手改坏、导出的字体有没有嵌进去。
把这些固化成脚本，就把"看起来像 PPT"和"能进真实汇报流程的 PPT"之间的那道坎补上了。

## 好作品

**两条入口，同一套核验与版本记录**：`SKILL.md` 是流程与规则，脚本各管一段。

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 路径 A（从论文生成，六步）与路径 B（改已有稿，五步）的完整流程、字段表、图表重绘边界、按受众/语言改写规则、异常速查、自查清单 |
| `extract_paper.py` | 论文 → `paper_text.json`：分页文本、章节、**图/表印刷编号+页码+图注**、公式、带单位数字；无文本层明确报 `text_layer:false` 并提示走 OCR |
| `extract_figures.py` | `pdftotext -bbox` 定位图注，裁图注上方的图带 → `fig1.png`；失败逐条记原因 |
| `rechart.py` | **只从论文数据表重绘**：数值逐格抄表，图上印 `Redrawn from Table 1 (p. 1)`，`chart_report.json` 记下每个画进去的值；表里没有的列直接报错 |
| `outline_lint.py` | 页数上限、claim ≤95 字符、要点 ≤5×70 字符、全页 ≤420 字符、首尾页、**证据编号存在且页码一致**、结果页必须有证据、必须有备注且不复读页面 |
| `verify_numbers.py` | **数字溯源**：每个数字回查论文 → `verified` / `rounded`（0.8234→0.82 单独标）/ `unverified`（必须改）；核对 `Fig. x` 是否存在 |
| `deck_builder.py` + `pptx_min.py` | 大纲 → 可编辑 `.pptx`；python-pptx 优先（可用模板母版版式），内置 OOXML 写入器兜底（主题/母版/两版式/图片/**备注页**/页脚页码） |
| `deck_io.py` | 读已有 `.pptx`（每个文本框的 `index/name/placeholder/text` + `notes` + 版式名）；按 `title`/`body`/`notes`/`shape:N` 定位改文本，**保留原 run 字号字体** |
| `deck_edit.py` | 应用 `edits.json`（**op 用 `old` 原文锚定**，找不到就报错且不动那一页）；写 `versions/vN.pptx` + `versions.json`（sha256、时间、reason、逐 op before/after）；`--diff` 逐页 before/after；`--rollback` 回退并**把回退登记成新版本** |
| `render_check.py` | soffice 导出 PDF + 逐页 PNG，核页数与 `pdfinfo` 一致、`pdffonts` 报未嵌入字体 |
| `make_result.py` | 组装 `result.json`：`slides`、页级 `evidence_map`、`versions`、`checks`、`renders`、`uncertainty`，`output_contract` 同义映射 |

**几处"结构性保证"（不是靠叮嘱，是靠实现）**：

1. **改一页不会改坏整份稿**：`deck_io.apply_ops` 只重写目标文本框的文字（保留首个 run 的字号/字体），
   其余部件**逐字节复制**。python-pptx 存盘会重序列化所有部件，所以保存后再用原包重建、
   只替换 `ppt/slides/slideN.xml` 与 `ppt/notesSlides/notesSlideN.xml`——测试里直接断言
   母版/版式/主题的字节完全一致。
2. **编辑锚定**：`old` 不在当前文本里就报 error 且跳过该 op，不会"看起来改了"。
3. **版本可回退**：每版都有 sha256 与 reason；`--rollback v1` 复原并把回退记成新版本，历史不丢。
4. **数字溯源**：`verify_numbers` 白纸黑字区分"论文里的数（verified）""四舍五入（rounded）"
   "论文里没有（unverified）"，后者必须改。
5. **重绘边界**：只有论文印出数据表才重绘并标注来源；只有图像时用原图裁剪，绝不从像素估读数。

**复用到新案例**：换论文只改输入路径；换模板加 `--template`；改稿写新的 `edits_vN.json`；
换页数改 `case.json` 的 `slide_budget` 或 `templates/slide_rules.json`。

## 好效果

**做过的验证（本机可复现）**

1. **单元测试两套共 87 条断言全过**。
   - `tests/test_paper_to_ppt.py`（48 条）：图注/表注识别、`Figure 2a`→`Fig. 2a`、章节标题
     （修掉过 `1 Introduction` 被误切成 `ntroduction` 的 bug）、数字与单位抽取、大纲规则
     （不存在的图号、错页码、超长 claim、要点超量、缺备注、备注抄页面、超预算、结果页无证据、
     占位符残留全部判错）、数字溯源（`91.5%`→unverified、`0.82`→rounded、`Fig. 9`→bad_ref）、
     字号拟合、内置写入器的包结构（presentation/slide/notes/theme 齐全 + 中文字体声明）、契约映射。
   - `tests/test_edit_and_chart.py`（39 条）：读稿（文本框/备注/目标定位）、锚定编辑
     （成功 / 锚点错报错 / 页号越界报错）、**母版/版式/主题字节不变且只有 slide/notes 部件变化**、
     版本登记与 sha256、逐页 diff 的 before/after、回滚复原文本、重绘（数值写入报告、
     标记 `redrawn`、缺列报错）、`revisions`→`versions` 契约映射、图表与页的匹配规则
     （`Fig. 1` 不会误配 `chart_table1.png`，`Fig. 10` 不会误配 `fig1.png`）。
2. **端到端演示**（`examples/`，自备合成材料）：
   - 从 1 页文本论文抽到 6 章节 / 2 图 / 1 表 / 55 个数字；示例大纲 8 页通过
     `outline_lint`（0 错 0 警）与 `verify_numbers`（27 个数字全 verified、0 bad refs）。
   - 生成 `deck.pptx` 8 页 → 渲染出 8 页 PDF + 8 张 PNG，字体全嵌入。
   - **编辑迭代**：以 `edits_v2.json` 改 4 个 op（压标题、改要点措辞、换一页中文、改备注）→
     `n_changed=4`；`--diff v1 v2` 报 3 页变化并给出 before/after 与字符数（如 slide 4
     title 64→29 字符）；**故意写一个不存在的锚点 → 报 error 且该页未改**；`--rollback v1`
     复原并把回退登记为 `r4`；改后 `versions.json` 两条版本都被 `result.json` 收录。
   - **重绘**：`table1.csv`（3 行）→ `rechart.py` 出 `chart_table1.png`（300 dpi），
     报告记录 `y_values=[87.3, 68.7, 63.4]`、`source="Table 1, p. 1"`、`redrawn=true`；
     缺列的 spec 直接返回失败码。
3. **与"段落切块"朴素基线的对照**（同一篇论文，`examples/baseline_naive.py`）：
   基线 8 页、每页约 386 字符、**0 页有证据指针、0 页有备注**，`outline_lint` 报
   **41 个错误 + 3 个警告**；本 Skill 在同一篇论文上 0 错 0 警、8 页全部有证据与备注、
   27 个数字全部可回溯。基线逐字复制原文所以数字检查"通过"，这正好说明只搬文字能过数字检查，
   却做不出能讲的稿子。

**限制与没做到的（如实说明）**

- **官方 3 个固定案例没有下发**（`datasets: []`），所有验证都在自备合成论文与自建 deck 上完成，
  没有官方分数，也没有与平台"基础 Agent"的同输入对照——上面的基线是我自己写的段落切块脚本。
- **图像内容不自动判定**：版面是否溢出、图是否被裁、字号是否过小，只有生成前按字宽估算的
  `warnings` 与生成后的 PNG，需要人看一眼；`result.json` 的 `uncertainty` 明确写了这条。
- **图件裁剪是启发式**（图注上方一条带），跨栏排版、图注在图上方时会裁错；
  失败会被 `figures_report` 记为 `not_extracted`，页面退回"编号+图注"。
- **重绘只支持常见图型**（bar/line/scatter/box），带误差列；复杂图（热图、双轴、子图网格）
  不重绘，直接用原图。
- **claim 的学理性没有自动校验**：脚本只保证数字、图号、页码与论文一致，以及长度与备注重复；
  一条 claim 是否"论文真的这么说"仍需人判断。
- **模板支持分两档**：有 python-pptx 时用模板母版/版式；没有时只继承主题色与字体并在
  `result.json` 写明 `mode: template-theme`，不假装套了模板。
