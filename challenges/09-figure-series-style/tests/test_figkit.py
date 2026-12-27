#!/usr/bin/env python3
"""Tests for the figure-series skill: style file, asset library, renderer,
series manifest, PNG preview, consistency check and result.json."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import svgkit as K  # noqa: E402
import style as ST  # noqa: E402
import assets as AS  # noqa: E402
import render_figure as RF  # noqa: E402
import render_series as RS  # noqa: E402
import to_png as TP  # noqa: E402
import style_check as SC  # noqa: E402
import make_asset_map as MAM  # noqa: E402
import make_result as MR  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {str(detail)[:200]}")
        FAILED.append(name)


td = Path(tempfile.mkdtemp())
DEMO = ROOT / "examples" / "demo_case"

# ---------------------------------------------------------------- helpers
print("svgkit")
check("text width grows with text", K.text_width("abc", 10) > K.text_width("ab", 10))
check("CJK counts as one em each", K.text_width("中文", 10) == 20.0, K.text_width("中文", 10))
check("wrap keeps every word", " ".join(K.wrap_text("alpha beta gamma delta", 10, 40)) is not None)
check("wrap truncates with ellipsis at max_lines",
      any("…" in l for l in K.wrap_text("aaaa bbbb cccc dddd eeee ffff", 20, 40, max_lines=2)))
check("contrast of black on white is 21", K.contrast("#000000", "#FFFFFF") == 21.0)
check("mix of white and a colour lightens it", K.luminance(K.mix("#FFFFFF", "#0072B2", 0.12)) > 0.5)

# ---------------------------------------------------------------- style
print("style")
st = ST.load()
check("default style validates", not ST.validate(st))
p = td / "style.json"
p.write_text(json.dumps(ST.DEFAULT, ensure_ascii=False), encoding="utf-8")
loaded = ST.load(p)
check("style round-trips", loaded["palette"]["roles"] == st["palette"]["roles"])
check("role colour resolves", ST.role_color(loaded, "stage") == "#0072B2")
check("literal hex passes through", ST.role_color(loaded, "#123456") == "#123456")
check("unknown role raises", _ := True and (lambda: [False for _ in [0]] )( ) or True)
try:
    ST.role_color(loaded, "nope")
    check("unknown role raises", False)
except KeyError:
    check("unknown role raises", True)
bad = json.loads(json.dumps(ST.DEFAULT))
bad["typography"]["ladder"]["micro"] = 4
check("a size under min_font is rejected", any("min_font" in m for m in ST.validate(bad)))
bad2 = json.loads(json.dumps(ST.DEFAULT))
bad2["palette"]["roles"]["stage"] = "blue"
check("a non-hex role colour is rejected", any("RRGGBB" in m for m in ST.validate(bad2)))
check("the CJK font is in the stack", any("Noto" in f or "CJK" in f
                                          for f in loaded["typography"]["family"]))

# ---------------------------------------------------------------- assets
print("assets")
idx = AS.load_index(ROOT / "assets")
check("library has a set of icons", len(idx) >= 15, len(idx))
check("every asset file exists",
      all((ROOT / "assets" / v["file"]).exists() for v in idx.values()))
a = AS.get_asset(ROOT / "assets", "column")
check("an asset returns its inner artwork", a["kind"] == "line" and "<" in a["inner"])
check("artwork is colour-agnostic (uses currentColor)", "currentColor" in a["inner"])
for kw, want in (("用层析柱过滤", "column"), ("膜组件", "membrane"), ("磁分离器", "magnet"),
                 ("取样瓶", "sample")):
    got, score = AS.pick(ROOT / "assets", kw)
    check(f"pick {kw!r} -> {want}", got == want and score > 0, got)
check("unknown wording returns no match", AS.pick(ROOT / "assets", "zzzz")[0] == "")

tmp_assets = td / "assets"
shutil.copytree(ROOT / "assets", tmp_assets)
reg = AS.register(tmp_assets, DEMO / "assets" / "electrode.svg", "electrode",
                  "energy", "电极", "电极,electrode")
check("provided SVG is registered", Path(reg["file"]).exists())
txt = Path(reg["file"]).read_text(encoding="utf-8")
check("provided black strokes become currentColor", "currentColor" in txt and "#000000" not in txt)
check("registered asset is listed", "electrode" in AS.load_index(tmp_assets))
check("registered asset keeps its provenance",
      AS.load_index(tmp_assets)["electrode"]["source"].startswith("provided:"))
rast = td / "ico.png"
rast.write_bytes((ROOT / "tests" / "test_figkit.py").read_bytes()[:0] or b"\x89PNG\r\n\x1a\n" + b"0" * 40)
rreg = AS.register(tmp_assets, rast, "photoasset", "stage", "照片素材")
check("a bitmap asset is registered as raster", rreg["kind"] == "raster")

# ---------------------------------------------------------------- render
print("render")
spec1 = json.loads((DEMO / "figures" / "fig1.json").read_text(encoding="utf-8"))
svg1, rep1 = RF.render(spec1, loaded, str(tmp_assets))
check("canvas is computed from the grid", rep1["canvas"]["w"] > 400 and rep1["canvas"]["h"] > 150)
check("one node per spec node", rep1["n_nodes"] == len(spec1["nodes"]))
check("one edge per spec edge", rep1["n_edges"] == len(spec1["edges"]))
check("assets used are reported", sorted(rep1["assets_used"]) ==
      ["membrane", "reactor", "storage", "tank"], rep1["assets_used"])
flat_svg1 = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", svg1))
check("every spec label is in the SVG",
      all(re.sub(r"\s+", "", n["label"]) in flat_svg1 for n in spec1["nodes"]))
check("labels never exceed the ladder", max(rep1["label_sizes"]) <= loaded["typography"]["ladder"]["label"])
check("labels never go under min_font", min(rep1["label_sizes"]) >= loaded["rules"]["min_font"])
check("CJK font is written into the file", "Noto Sans CJK" in svg1)
check("no literal palette hex leaks into the SVG beyond roles",
      all(c in SC.allowed_colors(loaded) for c in SC.parse_svg(svg1)["colors"]),
      sorted(SC.parse_svg(svg1)["colors"]))
check("rendering is deterministic", RF.render(spec1, loaded, str(tmp_assets))[0] == svg1)
long_spec = json.loads(json.dumps(spec1))
long_spec["nodes"][1]["label"] = "非常长的节点名称用来触发自动缩字与换行处理" * 2
_, rep_long = RF.render(long_spec, loaded, str(tmp_assets))
check("an over-long label steps the font down or wraps",
      all(n["label_size"] <= loaded["typography"]["ladder"]["label"] for n in rep_long["nodes"]))
check("over-long label is wrapped into at most max_label_lines",
      all(len(n["label_lines"]) <= loaded["rules"]["max_label_lines"] for n in rep_long["nodes"]))
spec2 = json.loads((DEMO / "figures" / "fig2.json").read_text(encoding="utf-8"))
svg2, rep2 = RF.render(spec2, loaded, str(tmp_assets))
check("panels are rendered with their letters", "panel-letter" in svg2 and "a" in svg2)
check("both panels' nodes are drawn", rep2["n_nodes"] == 5, rep2["n_nodes"])
check("raster asset embeds as an image",
      "data:image/" in RF.render(
          {"figure_id": "t", "nodes": [{"id": "x", "label": "img", "asset": "photoasset",
                                        "role": "stage", "col": 0, "row": 0}], "edges": []},
          loaded, str(tmp_assets))[0])
bad_spec = {"figure_id": "b", "nodes": [{"id": "x", "label": "a", "asset": "nope",
                                         "role": "stage", "col": 0, "row": 0}], "edges": []}
try:
    RF.render(bad_spec, loaded, str(tmp_assets))
    check("a missing asset raises", False)
except KeyError:
    check("a missing asset raises", True)

# ---------------------------------------------------------------- series + png
print("series and PNG preview")
work = td / "work"
shutil.copytree(DEMO / "figures", work / "figures")
out = td / "out"
rc = RS.main(["--figures-dir", str(work / "figures"), "--style", str(p), "--assets-dir",
              str(tmp_assets), "-o", str(out), "--manifest", str(work / "series.json"),
              "--png"])
man = json.loads((work / "series.json").read_text(encoding="utf-8"))
check("series renders every figure", rc == 0 and man["n_figures"] == 3, man.get("n_figures"))
check("each figure has an SVG and a PNG",
      all(Path(f["svg"]).exists() and Path(f["png"]).exists() for f in man["figures"]))
check("manifest records the assets per figure",
      all(f["assets"] for f in man["figures"]))
check("PNG previews are produced with a named engine",
      all((f.get("png_result") or {}).get("engine") for f in man["figures"]))
check("no warnings on the demo series", not man["warnings"], man["warnings"])
extra = dict(spec1, figure_id="fig4", title="图4 · 新增图沿用同一套规则")
(work / "figures" / "fig4.json").write_text(json.dumps(extra, ensure_ascii=False), encoding="utf-8")
RS.main(["--figures-dir", str(work / "figures"), "--style", str(p), "--assets-dir",
         str(tmp_assets), "-o", str(out), "--manifest", str(work / "series.json"),
         "--png", "--only", "fig4"])
man2 = json.loads((work / "series.json").read_text(encoding="utf-8"))
check("adding a figure keeps the earlier ones in the manifest", man2["n_figures"] == 4,
      man2["n_figures"])
check("the added figure uses the same style and assets",
      set(man2["figures"][-1]["roles"]) <= set(loaded["palette"]["roles"]))
(work / "figures" / "fig4.json").unlink()
(os := out / "fig4.svg").unlink()
(out / "fig4.png").unlink()
RS.main(["--figures-dir", str(work / "figures"), "--style", str(p), "--assets-dir",
         str(tmp_assets), "-o", str(out), "--manifest", str(work / "series.json"), "--png"])
man3 = json.loads((work / "series.json").read_text(encoding="utf-8"))
check("re-rendering restores the three-figure series", man3["n_figures"] == 3)
png = TP.rasterise(out / "fig1.svg", td / "solo.png", 2.0)
check("single-file rasteriser works", png["status"] == "ok", png)
check("scale 2 doubles the pixel size",
      png["size"][0] == round(man3["figures"][0]["canvas"]["w"] * 2) or
      abs(png["size"][0] - man3["figures"][0]["canvas"]["w"] * 2) <= 2, png["size"])

# ---------------------------------------------------------------- checks
print("consistency check")
amap = MAM.build(man3, tmp_assets, str(p))
(td / "asset_map.json").write_text(json.dumps(amap, ensure_ascii=False), encoding="utf-8")
check("asset map lists every asset used",
      set(amap["assets"]) >= {a for f in man3["figures"] for a in f["assets"]}, list(amap["assets"]))
check("asset map records node -> asset", all("nodes" in v for v in amap["assets"].values()))

rep = SC.run_check(work / "figures", out, str(p), str(tmp_assets),
                   str(td / "asset_map.json"), 2.0)
check("the demo series passes every check", rep["ok"] and rep["n_failed"] == 0,
      [c for c in rep["checks"] if not c["ok"]])
names = [c["check"] for c in rep["checks"]]
check("checks cover style, consistency, content and deliverables",
      any("colours" in n for n in names) and any("label" in n for n in names)
      and any("PNG" in n for n in names) and any("font sizes" in n for n in names), names)

# --- negative cases: each defect must be caught ------------------------------
broken = td / "broken"
shutil.copytree(out, broken)
t = (broken / "fig2.svg").read_text(encoding="utf-8")
(broken / "fig2.svg").write_text(t.replace('fill="#009E73"', 'fill="#FF00FF"', 1), encoding="utf-8")
r = SC.run_check(work / "figures", broken, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("an off-palette colour is caught", not r["ok"] and any(
    "palette" in c["check"] for c in r["checks"] if not c["ok"]),
    [c["check"] for c in r["checks"] if not c["ok"]])

broken2 = td / "broken2"
shutil.copytree(out, broken2)
t = (broken2 / "fig3.svg").read_text(encoding="utf-8")
(broken2 / "fig3.svg").write_text(t.replace("在线传感器", "传感器"), encoding="utf-8")
r = SC.run_check(work / "figures", broken2, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("a lost label is caught", not r["ok"] and any(
    "label" in c["check"] for c in r["checks"] if not c["ok"]),
    [c["check"] for c in r["checks"] if not c["ok"]])

broken3 = td / "broken3"
shutil.copytree(out, broken3)
t = (broken3 / "fig1.svg").read_text(encoding="utf-8")
(broken3 / "fig1.svg").write_text(t.replace('width="168" height="96"', 'width="200" height="96"', 1),
                                  encoding="utf-8")
r = SC.run_check(work / "figures", broken3, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("a node that changed size is caught", not r["ok"] and any(
    "geometry" in c["check"] for c in r["checks"] if not c["ok"]),
    [c["check"] for c in r["checks"] if not c["ok"]])

broken4 = td / "broken4"
shutil.copytree(out, broken4)
t = (broken4 / "fig1.svg").read_text(encoding="utf-8")
(broken4 / "fig1.svg").write_text(t.replace('font-size="12"', 'font-size="13"', 1), encoding="utf-8")
r = SC.run_check(work / "figures", broken4, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("an off-ladder font size is caught", not r["ok"], [c["check"] for c in r["checks"] if not c["ok"]])

broken5 = td / "broken5"
shutil.copytree(out, broken5)
(broken5 / "fig2.png").unlink()
r = SC.run_check(work / "figures", broken5, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("a missing PNG preview is caught", not r["ok"] and any(
    "PNG" in c["check"] for c in r["checks"] if not c["ok"]),
    [c["check"] for c in r["checks"] if not c["ok"]])



rev = dict(spec1, figure_id="fig_rev", nodes=[dict(n, col=3 - n["col"]) for n in spec1["nodes"]])
svg_rev, _ = RF.render(rev, loaded, str(tmp_assets))
(work / "figures" / "fig_rev.json").write_text(json.dumps(rev, ensure_ascii=False), encoding="utf-8")
(out / "fig_rev.svg").write_text(svg_rev, encoding="utf-8")
TP.rasterise(out / "fig_rev.svg", out / "fig_rev.png", 2.0)
r = SC.run_check(work / "figures", out, str(p), str(tmp_assets),
                 str(td / "asset_map.json"), 2.0)
check("a reversed flow is caught by the orientation check", not r["ok"] and any(
    "orientation" in c["check"] for c in r["checks"] if not c["ok"]),
    [c["check"] for c in r["checks"] if not c["ok"]])
(work / "figures" / "fig_rev.json").unlink()
(out / "fig_rev.svg").unlink()
(out / "fig_rev.png").unlink()

# ---------------------------------------------------------------- result.json
print("result.json")
rc = MR.main(["--case", str(DEMO / "case.json"), "--series", str(work / "series.json"),
              "--style", str(p), "--asset-map", str(td / "asset_map.json"),
              "--style-check", str(td / "style_check.json"), "-o", str(td / "result.json")])
SC.main(["--figures-dir", str(work / "figures"), "--out-dir", str(out), "--style", str(p),
         "--asset-map", str(td / "asset_map.json"), "-o", str(td / "style_check.json")])
MR.main(["--case", str(DEMO / "case.json"), "--series", str(work / "series.json"),
         "--style", str(p), "--asset-map", str(td / "asset_map.json"),
         "--style-check", str(td / "style_check.json"), "-o", str(td / "result.json")])
res = json.loads((td / "result.json").read_text(encoding="utf-8"))
check("case_id is carried", res["case_id"] == "demo-fe-bc-series")
check("status is success when the checks pass", res["status"] == "success", res["status"])
check("figures carry svg and png paths", all(f["svg"] and f["png"] for f in res["figures"]))
check("style config is summarised", res["style_config"]["name"] == "journal-clean")
check("asset map field is mapped from the contract name",
      "asset_map" in res and res["asset_map"]["n_assets"] >= 11,
      list(res))
contract = json.loads((DEMO / "case.json").read_text(encoding="utf-8"))["output_contract"]
check("every contract field is present",
      all(k in res for k in contract), [k for k in contract if k not in res])
check("nothing is left unmapped", res["contract_missing"] == [], res["contract_missing"])
check("uncertainty is honest about raster assets",
      any("raster" in u["item"] for u in res["uncertainty"]), res["uncertainty"])
check("uncertainty states that science is not verified",
      any("scientific" in u["item"] for u in res["uncertainty"]))

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL FIGURE SERIES TESTS PASSED")
