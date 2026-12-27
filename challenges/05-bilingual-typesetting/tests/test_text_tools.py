#!/usr/bin/env python3
"""Unit tests for the four scripts of figure-text-fix-bilingual."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import layout_metrics as lm  # noqa: E402
import plan_labels as pl  # noqa: E402
import check_labels as cl  # noqa: E402
import make_result as mr  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


print("layout_metrics")
check("CJK char is one em", lm.char_width("温") == 1.0)
check("narrow char is narrower than a letter", lm.char_width("i") < lm.char_width("m"))
check("uppercase wider than lowercase", lm.char_width("M") > lm.char_width("m"))
w_en = lm.text_width_em("Temperature (°C)")
w_zh = lm.text_width_em("温度（°C）")
check("CJK label is wide (> 4 em for 6 glyphs)", w_zh > 4, w_zh)
check("CJK char wider than any Latin char", lm.char_width("温") > lm.char_width("m"))
check("width grows with length",
      lm.text_width_em("abc") < lm.text_width_em("abcdef"))

lines = lm.wrap_text("Concentration of nitrate in groundwater samples", 14)
check("long Latin label wraps on spaces", len(lines) > 1 and " " not in lines[0].strip()[-1:],
      lines)
check("no line starts with a comma", all(not l.startswith(",") for l in
                                         lm.wrap_text("Concentration, mg/L, measured daily", 10)))
zh_lines = lm.wrap_text("地下水中硝酸盐浓度的时空分布特征", 5)
check("Chinese wraps at any character", len(zh_lines) >= 3, zh_lines)
check("every wrapped line fits the width",
      all(lm.text_width_em(l) <= 5.2 for l in zh_lines), [lm.text_width_em(l) for l in zh_lines])
check("short text is not wrapped", lm.wrap_text("Rate (µmol/min)", 40) == ["Rate (µmol/min)"])

fit = lm.fit_font_size("Temperature (°C)", 300, 30, 16, 11)
check("fits on one line at the start size", fit["fits"] and fit["font_px"] == 16, fit)
fit2 = lm.fit_font_size("Concentration of nitrate in groundwater (mg/L)", 120, 26, 16, 11)
check("long label shrinks or wraps", fit2["fonts_px"] if False else fit2["n_lines"] >= 2, fit2)
check("never below the minimum font size", fit2["font_px"] >= 11, fit2)
fit3 = lm.fit_font_size("a very long label " * 8, 40, 20, 16, 12)
check("impossible box reports fits=False", fit3["fits"] is False, fit3)

a = {"L1": [0, 0, 100, 20]}
b = {"L2": [50, 0, 150, 20]}
c = {"L3": [200, 200, 260, 220]}
ov = lm.check_overlaps(a | b | c)
check("overlapping labels are detected", len(ov["label_pairs"]) == 1, ov)
check("disjoint labels are fine", not lm.check_overlaps(a | c)["label_pairs"])
hit = lm.check_overlaps(a, {"curve": [90, 5, 200, 30]})
check("label over a protected region is detected", len(hit["protected_hits"]) == 1, hit)
check("overlap of disjoint boxes is zero", lm.overlap([0, 0, 1, 1], [2, 2, 3, 3]) == 0.0)

print("plan_labels")
check("detect zh-en", pl.detect_language({"language": "中英双语"}) == "zh-en")
check("detect zh", pl.detect_language({"target_language": "中文"}) == "zh")
check("detect en", pl.detect_language({"language": "English version"}) == "en")
check("default is en", pl.detect_language({}) == "en")

labels = [
    {"id": "L1", "old": "Temprature (degC)", "new": "Temperature (°C)",
     "zh": "温度（°C）", "en": "Temperature (°C)", "bbox": [180, 370, 300, 30], "side": "bottom"},
    {"id": "L2", "old": "Rate (umol/min)", "new": "Rate (µmol/min)",
     "zh": "速率（µmol/min）", "en": "Rate (µmol/min)", "bbox": None, "side": "left"},
    {"id": "L3", "old": "k = 0.42 +/- 0.03 /min", "new": "k = 0.42 ± 0.03 min⁻¹",
     "zh": "k = 0.42 ± 0.03 min⁻¹", "en": "k = 0.42 ± 0.03 min⁻¹", "bbox": None, "side": "in"},
]
lint = pl.lint_text(labels)
check("clean text produces no lint warning", lint["n_warnings"] == 0, lint["warnings"])
bad = [{"id": "X", "old": "Rate (umol/min)", "new": "Rate (umol/min)", "zh": None, "en": None}]
lb = pl.lint_text(bad)
check("umol is flagged", any("µg" in w["suggest"] or "µ" in w["suggest"] for w in lb["warnings"]),
      lb["warnings"])
lost = [{"id": "Y", "old": "Rate ± 0.3 (mg/L)", "new": "Rate 0.3", "zh": None, "en": None}]
check("dropped qualifier is flagged",
      any("qualifier lost" in w["found"] for w in pl.lint_text(lost)["warnings"]),
      pl.lint_text(lost)["warnings"])

ok_bi = pl.language_check(labels, "zh-en")
check("complete bilingual labels pass", ok_bi["ok"], ok_bi["problems"])
missing_zh = [{"id": "Z", "new": "Rate", "zh": None, "en": "Rate"}]
check("missing Chinese line is caught",
      not pl.language_check(missing_zh, "zh-en")["ok"])
cjk_in_en = [{"id": "Z", "new": "速率", "zh": "速率", "en": "速率"}]
check("CJK in the English version is caught",
      not pl.language_check(cjk_in_en, "en")["ok"])
neutral = pl.language_check([{"id": "N", "new": "k = 0.42 ± 0.03 min⁻¹",
                              "zh": "k = 0.42 ± 0.03 min⁻¹",
                              "en": "k = 0.42 ± 0.03 min⁻¹"}], "zh-en")
check("symbol-only labels are language-neutral", neutral["ok"], neutral["problems"])

rows = pl.layout(labels, {"size_px": 16, "min_px": 11})
check("layout records font size for a bbox label", rows[0]["fit"]["font_px"] == 16.0, rows[0])
check("label without bbox keeps the start size", rows[1]["fit"]["font_px"] == 16.0)
check("no overflow in the demo labels", all(r["fit"]["fits"] is not False for r in rows))

print("check_labels")
check("micro sign and Greek mu compare equal",
      cl.normalize("Rate (µmol/min)") == cl.normalize("Rate (μmol/min)"))
check("full-width punctuation normalises",
      cl.normalize("温度（°C）") == cl.normalize("温度(°C)"))
check("extra spaces collapse", cl.normalize("n = 12") == cl.normalize("n  =  12"))
check("case is preserved unless asked", cl.normalize("mg/L") != cl.normalize("MG/L"))
check("case can be ignored", cl.normalize("mg/L", True) == cl.normalize("MG/L", True))
check("superscripts survive normalisation", "min-1" in cl.normalize("min⁻¹"), cl.normalize("min⁻¹"))

c_ok = cl.compare("Temperature (°C)", "Temperature (°C)")
check("identical text matches", c_ok["match"])
c_bad = cl.compare("Rate (µmol/min)", "Rate (umol/min)")
check("wrong symbol does not match", not c_bad["match"])
check("first differing character is reported", c_bad["first_diff_at"] == 6, c_bad)
check("similarity is below 1 for a mismatch", c_bad["similarity"] < 1.0)

cands = cl.candidates(labels[0], "zh-en")
check("bilingual label accepts the two-line block or either line", len(cands) == 3, cands)
cands2 = cl.candidates(labels[2], "zh-en")
check("symbol-only label also accepts the one-line reading",
      any(c == "k = 0.42 ± 0.03 min⁻¹" for c in cands2), cands2)
check("symbol-only label accepts the two-line reading too", len(cands2) == 2, cands2)
check("zh case uses the Chinese line", cl.candidates(labels[0], "zh") == ["温度（°C）"])
check("en case uses the English line", cl.candidates(labels[0], "en") == ["Temperature (°C)"])
check("language_ok rejects CJK in an English figure",
      not cl.language_ok("Temperature 温度", "en"))
check("language_ok requires CJK for Chinese",
      cl.language_ok("温度（°C）", "zh") and not cl.language_ok("Temperature", "zh"))

print("make_result")
res = {"case_id": "c1", "status": "success", "language": "zh-en", "labels": [],
       "label_check": {}, "images": [], "uncertainty": []}
out = mr.apply_contract(dict(res), {"output_contract": ["case_id", "labels", "label_check",
                                                        "images", "seed"]})
check("contract keys that exist are kept", out["labels"] == [] and out["images"] == [])
check("missing contract key becomes null", out["seed"] is None)
check("missing key is listed", out["output_contract"]["contract_missing"] == ["seed"])
check("missing key recorded in uncertainty",
      any(u["item"] == "contract_field:seed" for u in out["uncertainty"]))
out2 = mr.apply_contract(dict(res), {"output_contract": ["target_language", "output_image"]})
check("synonym target_language -> language", out2["target_language"] == "zh-en")
check("synonym output_image -> images", out2["output_image"] == [])

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL TEXT TOOL TESTS PASSED")
