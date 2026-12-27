# figure-series-consistency

一套样式 + 一个素材库 + 逐图规格 → 系列图（SVG + PNG）一致、可核、可复用。

## 包内容

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 入口：六步流程、默认样式阶梯、新增/替换规则、异常速查、自查清单 |
| `scripts/style.py` | 生成/校验 `style.json`（配色角色、字体栈、字号阶梯、几何、线宽、规则） |
| `scripts/svgkit.py` | SVG 小工具（转义、文本宽度/折行、颜色混合/对比度、箭头 marker） |
| `scripts/assets.py` | 素材库：`--list` / `--pick` / `--register` |
| `scripts/render_figure.py` | 图规格 → SVG（栅格/面板、节点、边、注释、图例、自动缩字） |
| `scripts/render_series.py` | 批量渲染 + `series.json`；`--only` 只重画一张 |
| `scripts/to_png.py` | SVG→PNG 转换链，记录所用引擎 |
| `scripts/style_check.py` | 18 项一致性/保真/交付检查（读 SVG 本身） |
| `scripts/make_asset_map.py` | 可复用素材映射 |
| `scripts/make_result.py` | 组装 `result.json` 并映射 `output_contract` |
| `assets/` | 17 个内置线条符号 + `index.json` |
| `templates/` | 样式模板与图规格模板 |
| `tests/test_figkit.py` | 74 条断言（含 6 类缺陷注入） |
| `examples/demo_case/` | 3 张图合成案例（含案例给定素材） |
| `examples/expected/` | 期望输出快照：3 个 SVG、`series.json`、`style_check.json`、`result.json` |

## 快速开始

```bash
python3 scripts/style.py --emit -o work/style.json
python3 scripts/assets.py --list
python3 scripts/assets.py --register examples/demo_case/assets/electrode.svg --name electrode --role energy
python3 scripts/render_series.py --figures-dir examples/demo_case/figures --style work/style.json \
        --assets-dir assets -o out/figures --manifest work/series.json --png
python3 scripts/make_asset_map.py --manifest work/series.json --assets-dir assets -o out/asset_map.json
python3 scripts/style_check.py --figures-dir examples/demo_case/figures --out-dir out/figures \
        --style work/style.json --asset-map out/asset_map.json -o out/style_check.json
python3 scripts/make_result.py --case examples/demo_case/case.json --series work/series.json \
        --style work/style.json --asset-map out/asset_map.json --style-check out/style_check.json \
        -o out/result.json --pretty
python3 tests/test_figkit.py
```

## 依赖

Python 3.9+；`cairosvg` 或 `rsvg-convert`/`inkscape`/ImageMagick 任一（出 PNG 预览）；
`Pillow` 用于核 PNG 像素尺寸；字体 `Noto Sans CJK SC`（或任何 `fc-list :lang=zh` 可见的 CJK 字体）。
不联网。

## 边界

- 不改科学内容：画什么由案例给的规格决定。
- 图里不写颜色/字号：一律来自 `style.json`，否则检查器报错。
- 位图素材不能改色（记 `kind=raster` 并在 `uncertainty` 说明）。
- 排版观感需人看 PNG：脚本量的是规则。
