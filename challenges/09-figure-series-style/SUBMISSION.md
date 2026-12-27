# SUBMISSION — 科研绘图｜G01 系列图的素材与风格统一

## 好任务

**面向的任务**：一套科研示意图（流程图、机理图、装置图、面板图）常常是好几个人分头画的，
同一类对象在不同图里画法不同、配色不统一、字号不一致；新增或替换一张图时又要重新对齐一遍。
本 Skill 处理的是**系列图的素材复用与风格统一**：把"什么对象用哪个素材、画成什么颜色和大小、
标签用什么字号"沉淀成一份可复用的样式配置与素材映射，此后每张图（包括新增/替换的）都由它渲染。

**典型输入**：一组图稿的对象与连接说明、案例给出的可用素材（SVG 或位图，或文字描述）、参考样式要求
（配色、字体、字号、线宽、间距）、案例明说不得改动的部分（节点数、标签、流向、布局方向）。

**典型产出**：统一后的每张图（可编辑 `SVG` + `PNG` 预览）、共享的 `style.json`、
可复用的 `asset_map.json`（素材 → 图 → 节点，含来源与复用规则）、`style_check.json` 逐项检查读数、
以及含 `case_id` 与 `output_contract` 全字段的 `result.json`。

**明确不处理**：编造或改动科学内容、数字与标签含义；把示意图改成写实插画；判断"是否顶刊风格/去 AI 味"。
案例没给的样式细节按默认阶梯补全并写明；不假装做了案例没要求的检查。

**为什么值得做**：这项工作每周都在发生，而且**几乎每条要求都能被机器核**——
颜色是不是调色板里的角色、字号是不是在阶梯上、同一素材是不是每处都同一画法、
节点数与标签是不是原样、流向是不是和声明一致、PNG 是不是和画布对得上。
把这些固化成"一个样式文件 + 一个素材库 + 一个检查器"，一致性就从"每张图各自小心"变成"结构上保证"。

## 好作品

### 分工

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 入口：六步流程（读案例 → 写 style → 建素材库 → 写图规格 → 渲染+PNG → 核验+result）、默认样式阶梯、新增/替换规则、异常速查、自查清单 |
| `scripts/style.py` | 生成/校验 `style.json`：命名配色角色、字体栈、字号阶梯、节点几何、线宽档位、最小字号等规则 |
| `scripts/assets.py` | 素材库：`--list` / `--pick`（把文字描述映射到符号）/ `--register`（案例素材入库，黑色描边归一为 `currentColor`，位图记为 `kind=raster` 并保留来源） |
| `scripts/render_figure.py` | 图规格 → SVG：栅格与多面板布局、节点框+图标+标签（自动换行/在阶梯内缩字）、边（直/折线、虚线、箭头、标签不压框）、注释、图例（按行折行） |
| `scripts/render_series.py` | 批量渲染整套图并写 `series.json`（画布、节点/边数、实际字号、素材、sha256、PNG 引擎）；`--only <id>` 只重画一张且保留系列其余部分 |
| `scripts/to_png.py` | SVG→PNG 转换链 cairosvg → rsvg-convert → inkscape → ImageMagick，记录实际引擎与"近似"警告 |
| `scripts/style_check.py` | **18 项检查，读数直接来自画出来的 SVG**：颜色只来自调色板、字体族唯一、字号在阶梯上、线宽在档位内、节点几何唯一、同一素材在各图缩放/颜色/图形哈希一致、用到的角色合法、标题基线一致、规格里每个标签都在、节点 id 与数量一致、边数一致、流向符合声明、SVG 有非空 PNG、PNG 像素=画布×scale、asset_map 覆盖全部素材 |
| `scripts/make_asset_map.py` | 可复用素材映射：`assets[素材] = 来源/画法/用在哪些图哪些节点`，`figures[图] = 节点→标签→素材→角色→实际字号`，并写 `reuse_rule` |
| `scripts/make_result.py` | 组装 `result.json`：`case_id`、`status`、`figures`（svg/png/画布/节点数/素材/sha256/PNG 引擎）、`style_config`、`asset_mapping`、`checks`、`uncertainty`，并对齐 `output_contract`（未知字段进 `contract_missing`，不编造） |
| `assets/icons/*.svg` + `assets/index.json` | 17 个内置线条符号（容器/反应器/膜/柱/泵/分子/催化/磁/电/热/传感/数据/取样/液滴等），统一 6 px 圆头描边、`currentColor`、关键词可检索 |
| `templates/` | `style_template.json`、`figure_spec_template.json` |
| `tests/test_figkit.py` | 74 条断言 |

### 关键设计判断

1. **样式与内容分离**：图规格里没有颜色、字号、几何，只有"这张图有什么"。改配色只改 `style.json`
   一处，全册跟着变；反之任何一张图都无法偷偷引入新颜色——检查器会报 FAIL。
2. **一个素材只有一份画法**：素材是库里一个文件，渲染时按其 `role` 上色、按 `icon_box` 缩放；
   检查器对每个素材的**内联图形做哈希**，跨图比较（还比缩放系数与颜色），画法不一致立刻暴露。
3. **一致性从"看起来像"变成"量出来"**：`style_check.py` 读的是 SVG 文本而不是规格，
   所以手改 SVG、漏写标签、改了节点大小、PNG 没生成、流向反了都会被抓住（测试里注入了 5 类缺陷验证）。
4. **新增/替换图不重新设计**：新图只是一个新 spec；`--only` 渲染后 `series.json` 把它并入原系列，
   随后再跑一次检查——它必须与既有图共享同一套角色、字号、几何与素材画法。
5. **如实记录**：位图素材不能改色、ImageMagick 渲染近似、PNG 用的哪个引擎、哪些 case 字段没被
   `output_contract` 映射到，都写进 `result.json`。

### 怎么用（三步）

```bash
python3 scripts/style.py --emit -o /app/work/style.json
python3 scripts/assets.py --register <案例素材.svg> --name <id> --role stage
python3 scripts/render_series.py --figures-dir /app/work/figures --style /app/work/style.json \
        -o /app/output/figures --manifest /app/work/series.json --png
python3 scripts/style_check.py --figures-dir /app/work/figures --out-dir /app/output/figures \
        --style /app/work/style.json --asset-map /app/output/asset_map.json -o /app/output/style_check.json
```

## 好效果

**实际做过的验证（本机可复现）**

1. **单元测试 74 条断言全过**（`tests/test_figkit.py`）：
   - 样式：默认样式校验通过；字号低于 `min_font` 被拒；非 `#RRGGBB` 角色色被拒；未知角色抛错；字体栈含 CJK。
   - 素材库：17 个内置符号文件齐备；`currentColor` 归一；`--pick` 对"用层析柱过滤""膜组件""磁分离器""取样瓶"
     四个中文描述都选中正确符号；案例 SVG 注册后 `#000000` → `currentColor` 且保留来源；位图注册为 `raster`。
   - 渲染：画布由栅格算出；节点/边数与规格一致；规格标签全部出现在 SVG；标签字号不超阶梯、不低于 `min_font`；
     CJK 字体写进文件；调色板之外的十六进制色不出现；同一规格两次渲染**逐字节相同**；
     超长标签自动换行/缩字且行数不超 `max_label_lines`；多面板带字母；位图素材内嵌为 `data:image`；缺素材报错。
   - 系列与 PNG：3 张图全部出 SVG+PNG 且无警告；加一张 `fig4` 后 manifest 变 4 张、删回后恢复 3 张；
     `--only` 只重画指定图；PNG 像素尺寸 = 画布 × 2。
   - 检查器：demo 系列 18 项全过；然后**注入缺陷**验证——改成调色板外的 `#FF00FF`（配色被抓）、
     删掉一个标签（标签被抓）、把节点框宽度改成 200（几何被抓）、把字号改成 13（阶梯被抓）、
     删掉一个 PNG（交付被抓）、把节点列号翻转（流向被抓）。每条都对应一个具体 FAIL。
   - `result.json`：`case_id`、`status`、`figures`(svg+png)、`style_config`、`asset_mapping` 齐全；
     `output_contract` 6 个字段全部命中（`asset_map` 经同义表映射到 `asset_mapping`），`contract_missing` 为空；
     `uncertainty` 明确写出"位图素材不可改色"与"不校验科学内容"。
2. **端到端 demo（自备合成案例，3 张图）**：工艺流程图（4 节点、3 条带标签的边、图例）、
   两面板机理图（a 表面吸附 / b 磁分离，共 5 节点）、在线监测图（3 节点 + 注释 + 图例，含案例给定素材
   `electrode.svg`）。产物：3 个 SVG（画布 896×267 / 1326×251 / 672×251）、3 张 2× PNG、
   `series.json`、`asset_map.json`（11 个素材，记来源与所在图/节点）、`style_check.json`（18/18 通过）、
   `result.json`（`status: success`）。三张图渲染后逐张看过 PNG：中文无豆腐块、标签不压框、
   边标签在连线下方、图例按行折行、给定素材被改成了 `energy` 角色色（橙）。
3. **人眼与机器各管一段**：脚本量规则（配色/字号/几何/素材一致/节点数与标签/流向/交付），
   排版观感（间距是否舒服、箭头指向是否符合语义）由人看 PNG 确认——`result.json` 的 `uncertainty` 写明这条。

**限制与没做到的（如实说明）**

- **官方 4 个测试案例（case-0101..0104）在本环境没有下发**：`playground task download` 的数据集为空，
  `playground data list/pull` 报 `no SDK Vouch session`（无法拉取），所以没有在官方案例上跑过、没有官方分数，
  也没有与平台白板对照。所有验证都基于自备合成案例与缺陷注入。
- **文字宽度是估算**（CJK 1 em、拉丁 0.52 em），自动缩字/换行的判断在不同字体下可能有偏差；
  渲染后的真实换行以 PNG 为准。
- **位图素材不能统一改色**：只能放进同样的画框并记录为 `raster`，这会让"配色统一"在该素材上打折。
- **PNG 预览取决于环境里的 SVG 引擎**：有 cairosvg 时是保真的；只有 ImageMagick 时箭头/圆角近似（会写进 warnings）。
- **流向检查依赖"规格里节点按阅读顺序排列"这一约定**；多面板图按面板块内顺序检查，跨面板顺序不判。
- **不校验科学内容**：只保证规格给的标签、数量、连接原样出现在图里，标签本身对不对、图是否符合论文结论，脚本不判。
- **生图模型未被使用**：本 Skill 走确定性矢量路径（题目交付要求是"可编辑 SVG + PNG 预览"，且节点数/标签/画法需要可核）；
  若案例明确要求写实位图，SKILL.md §6 给出受限用法（模型只出一张素材，结构仍由 spec 决定），但这条路径我没有实测。
