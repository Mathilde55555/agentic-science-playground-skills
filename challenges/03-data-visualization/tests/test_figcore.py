#!/usr/bin/env python3
"""Unit tests for figcore.py and the chart-selection rules."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import figcore as fc  # noqa: E402
import make_figures as mf  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


print("greyscale / contrast")
g = fc.grayscale_gap(fc.OKABE_ITO[:4])
check("min gap reported", g["min_gap"] is not None, g)
check("okabe-ito 4 colours flagged for secondary channel", g["needs_secondary_channel"] is True)
check("worst pair identified", len(g["worst_pair"]) == 2)
same = fc.grayscale_gap(["#000000", "#000000"])
check("identical colours gap == 0", same["min_gap"] == 0.0)
check("contrast black/white = 21", abs(fc.contrast_ratio("#000000", "#FFFFFF") - 21.0) < 0.01)
check("luminance of white is 1", abs(fc.rel_luminance("#FFFFFF") - 1.0) < 1e-6)
check("luminance of black is 0", abs(fc.rel_luminance("#000000")) < 1e-6)

print("fonts")
fi = fc.resolve_font(need_cjk=False)
check("font resolved", isinstance(fi["family"], str) and len(fi["family"]) > 0, fi)
check("cjk detection: ascii is False", fc.has_cjk("pH by site") is False)
check("cjk detection: chinese is True", fc.has_cjk("分组比较") is True)
fi2 = fc.resolve_font(need_cjk=True)
check("cjk request reports availability", "cjk_available" in fi2, fi2)

print("captions")
cap = fc.build_caption("pH by site", {"A": 12, "B": 11}, "site", "pH (unitless)",
                       "均值 ± 95% 置信区间", "Kruskal–Wallis H=5.1, p=0.02")
check("caption contains n=", "n=12" in cap, cap)
check("caption contains error bar wording", "误差线" in cap, cap)
check("caption names axes", "x 轴" in cap and "y 轴" in cap, cap)
cc = fc.check_caption(cap)
check("caption passes checks", cc["ok"], cc)
bad = fc.check_caption("too short", requires_error_bar=True)
check("short caption flagged", not bad["ok"] and "caption shorter" in " ".join(bad["problems"]))
no_eb = fc.check_caption("**hardness vs pH** x 轴为 pH，y 轴为 hardness (mg/L)；A: n=34，散点与回归线。", requires_error_bar=True)
check("missing error bar flagged", not no_eb["ok"])
no_eb_needed = fc.check_caption("**hardness vs pH** x 轴为 pH，y 轴为 hardness (mg/L)；A: n=34，散点与回归线。", requires_error_bar=False)
check("error bar not required when none drawn", no_eb_needed["ok"], no_eb_needed)

print("axis labels and stars")
check("unit appended", fc.axis_label("hardness", "mg/L") == "hardness (mg/L)")
check("no unit -> plain label", fc.axis_label("pH", None) == "pH")
check("stars ***", fc.significance_stars(0.0005) == "***")
check("stars **", fc.significance_stars(0.005) == "**")
check("stars *", fc.significance_stars(0.03) == "*")
check("stars ns", fc.significance_stars(0.4) == "ns")

print("canvas")
w, h = fc.figure_size_mm(89.0, height_mm=65.0)
check("89 mm -> 3.50 in", abs(w - 89 / 25.4) < 1e-9, w)
check("height converted", abs(h - 65 / 25.4) < 1e-9, h)
check("single column is 89 mm", fc.COLUMN_WIDTH_MM["single"] == 89.0)
check("double column is 180 mm", fc.COLUMN_WIDTH_MM["double"] == 180.0)

print("units from column names")
check("mg_L", mf.unit_of("hardness_mg_L") == "mg/L", mf.unit_of("hardness_mg_L"))
check("ug_L", mf.unit_of("no3_ug_L") == "ug/L")
check("ppm", mf.unit_of("co2_ppm") == "ppm")
check("percent", mf.unit_of("moisture_pct") == "%")
check("no unit", mf.unit_of("pH") is None)
check("sepal length cm", mf.unit_of("sepal_length_cm") == "cm")

print("number normalisation")
check("thousands comma", mf.normalize_number_string("1,250") == "1250")
check("decimal comma", mf.normalize_number_string("7,4") == "7.4")
check("space thousands", mf.normalize_number_string("1 480.0") == "1480.0")
check("plain keeps", mf.normalize_number_string("12.5") == "12.5")

print("chart selection rules")
r1 = mf.choose_chart("compare", "categorical", "numeric", 3)
check("compare 3 levels -> box", r1["chart"] == "box", r1)
check("box rejects pie", any("饼图" in x for x in r1["rejected"]), r1)
r2 = mf.choose_chart("relation", "numeric", "numeric")
check("relation -> scatter", r2["chart"] == "scatter", r2)
r3 = mf.choose_chart("trend", "datetime", "numeric")
check("trend -> line", r3["chart"] == "line", r3)
r4 = mf.choose_chart("distribution", "numeric", "numeric")
check("distribution -> hist", r4["chart"] == "hist", r4)
r5 = mf.choose_chart("compare", "categorical", "numeric", 15)
check("many categories -> horizontal bar", r5["chart"] == "bar_h", r5)
r6 = mf.choose_chart("composition", "categorical", "numeric", 4)
check("composition -> stacked bar not pie", r6["chart"] == "stacked_bar" and
      any("饼图" in x for x in r6["rejected"]), r6)

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL FIGCORE TESTS PASSED")
