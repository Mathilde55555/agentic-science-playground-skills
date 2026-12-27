#!/usr/bin/env python3
"""Tests for the v2.0 additions: data dictionary, two-group branch, paired-structure
detection and the CI-vs-test consistency check."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sps

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dictionary as dic  # noqa: E402
import run_analysis as ra  # noqa: E402
import stats_core as sc  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


# --------------------------------------------------------------------------- #
print("data dictionary")
check("range '0-14'", dic._parse_range("0-14") == (0.0, 14.0), dic._parse_range("0-14"))
check("range '>= 0'", dic._parse_range(">= 0") == (0.0, None))
check("range '<=14'", dic._parse_range("<=14") == (None, 14.0))
check("values split on flags", dic._parse_values("North;South;West") == ["North", "South", "West"])
td = Path(tempfile.mkdtemp())
(td / "data_dictionary.csv").write_text(
    "字段,含义,单位,取值范围,允许值,缺失码,必填\n"
    "site,站点,,,North;South,NA,是\n"
    "pH,酸碱度,SU,0-14,,NA;-999,否\n", encoding="utf-8")
d = dic.load_dictionary(td / "data_dictionary.csv")
check("Chinese aliases parsed", len(d["fields"]) == 2, d)
check("label mapped", d["fields"][1]["label"] == "酸碱度")
check("unit mapped", d["fields"][1]["unit"] == "SU")
check("allowed values mapped", d["fields"][0]["values"] == ["North", "South"])
check("required mapped", d["fields"][0]["required"] is True)
cov = dic.coverage(d, ["site", "pH", "extra"])
check("coverage documented", cov["n_documented"] == 2 and cov["undocumented"] == ["extra"])
check("unit map", dic.unit_map(cov) == {"pH": "SU"})

print("dictionary unit wins over the column name")
ra.DICT_UNITS.clear()
check("name-derived unit without dictionary", ra.unit_hint("hardness_mg_L")[0] == "mg/L")
ra.DICT_UNITS["hardness_mg_L"] = "mg-eq/L"
check("dictionary unit overrides the name", ra.unit_hint("hardness_mg_L")[0] == "mg-eq/L")
ra.DICT_UNITS.clear()

print("dictionary check records violations without touching the data")
frame = pd.DataFrame({"site": ["North", "South", "East", None],
                      "pH": [7.0, 15.4, -0.5, 7.2]})
cov2 = dic.coverage(d, list(frame.columns))
chk = ra.dictionary_check_block(frame, d, cov2, {"pH": "SU", "site": None})
rules = {v["rule"] for v in chk["violations"]}
check("out_of_range reported", "out_of_range" in rules, chk["violations"])
check("out_of_domain reported", "out_of_domain" in rules, chk["violations"])
check("required_missing reported", "required_missing" in rules, chk["violations"])
check("values unchanged", frame["pH"].tolist()[1] == 15.4 and chk["mutated_data"] is False)

# --------------------------------------------------------------------------- #
print("two-group branch")
rng = np.random.default_rng(3)
a = rng.normal(50, 4, 30).tolist()
b = (rng.normal(50, 4, 30) + 5).tolist()
df2 = pd.DataFrame({"grp": ["a"] * 30 + ["b"] * 30, "y": a + b})
plan = {"alpha": 0.05, "correction": "holm", "posthoc": True}
r = ra.group_comparison(df2, "y", "grp", plan)
check("two levels use a two-group test", r["chosen_test"] in ("student_t", "welch_t"), r["chosen_test"])
tt, pp = sps.ttest_ind(a, b, equal_var=r["chosen_test"] == "student_t")
check("p matches scipy", abs(r["test"]["p"] - pp) < 1e-3 * max(pp, 1e-12) or r["test"]["p"] == float(f"{pp:.6g}"), (r["test"]["p"], pp))
md = r["mean_difference"]
check("mean difference present", md["estimate"] is not None)
check("95% CI brackets the estimate", md["ci_low"] < md["estimate"] < md["ci_high"], md)
if r["chosen_test"] == "student_t":
    ci = r["test"]["ci_low"], r["test"]["ci_high"]
    ci_lo, ci_hi = sps.ttest_ind(a, b, equal_var=True).confidence_interval(0.95)
    check("CI matches scipy confidence_interval", abs(ci[0] - ci_lo) < 1e-3 and abs(ci[1] - ci_hi) < 1e-3, (ci, ci_lo, ci_hi))
pr = r["practical_significance"]
check("practical block reports the largest gap", pr["largest_gap"]["value"] > 0, pr)
check("MID is explicitly not assumed", pr["min_important_difference"] is None)
check("effect magnitude labelled", pr["effect_size_magnitude"] in ("可忽略", "小", "中", "大", "弱", "强"), pr)

print("rank branch when the two samples are not normal")
small = pd.DataFrame({"grp": ["a"] * 6 + ["b"] * 6, "y": [1, 2, 3, 4, 5, 60, 2, 3, 4, 5, 6, 7]})
r2 = ra.group_comparison(small, "y", "grp", plan)
check("non-normal small samples use the rank test", r2["chosen_test"] == "mann_whitney_u", r2["chosen_test"])
check("no mean-difference CI is invented for a rank test",
      r2["mean_difference"]["ci_low"] is None and "rank" in r2["mean_difference"]["note"])
check("rank-biserial recorded", "rank_biserial" in (r2.get("effect_size") or {}), r2.get("effect_size"))

print("CI vs test consistency")
ok = ra.consistency_block([r], {"pairs": []}, [])
check("consistent result passes", ok["ok"] and ok["checked"] == 1, ok)
bad = [dict(r, mean_difference={"ci_low": 0.5, "ci_high": 1.0}, test={"p": 0.4})]
bad2 = ra.consistency_block(bad, {"pairs": []}, [])
check("an inconsistent interval is caught", not bad2["ok"] and bad2["mismatches"], bad2)
corr_ok = {"pairs": [{"x": "a", "y": "b", "pearson_ci_low": 0.1, "pearson_ci_high": 0.5,
                      "pearson_p": 0.01}]}
check("correlation interval checked", ra.consistency_block([], corr_ok, [])["ok"])
corr_bad = {"pairs": [{"x": "a", "y": "b", "pearson_ci_low": -0.1, "pearson_ci_high": 0.5,
                       "pearson_p": 0.01}]}
check("correlation mismatch caught", not ra.consistency_block([], corr_bad, [])["ok"])

# --------------------------------------------------------------------------- #
print("paired structure detection")
n = 20
subj = [f"P{i:02d}" for i in range(n)]
base = rng.normal(50, 6, n)
long = pd.DataFrame(
    [{"sid": s, "visit": v, "y": float(base[i] + (5 if v == "post" else 0) + rng.normal(0, 1))}
     for i, s in enumerate(subj) for v in ("pre", "post")])
det = ra.detect_paired(long, {})
check("long format detected", det["detected"] and det["mode"] == "long", det)
check("subject and within factor identified", det["subject"] == "sid" and det["within"] == "visit", det)
check("n_subjects counted", det["n_subjects"] == n, det)
res = ra.paired_auto_block(long, det, ["y"])
check("paired analysis produced", len(res) == 1 and res[0]["n_pairs"] == n, res)
pt = res[0]
check("paired t used on normal differences", pt["chosen_test"] == "paired_t", pt["chosen_test"])
piv = long.pivot_table(index="sid", columns="visit", values="y")
t_true, p_true = sps.ttest_rel(piv["pre"], piv["post"])
check("paired p matches scipy", abs(pt["test"]["p"] - p_true) < 1e-6 * max(p_true, 1e-6) or pt["test"]["p"] == float(f"{p_true:.6g}"), (pt["test"]["p"], p_true))
check("CI on the mean difference present", pt["mean_difference"]["ci_low"] < pt["mean_difference"]["ci_high"])
check("d_z with bootstrap CI", pt["effect_size_dz"]["cohen_dz"] is not None and pt["effect_size_dz"]["ci"])

wide = pd.DataFrame({"id": [f"q{i}" for i in range(10)],
                     "score_pre": rng.normal(10, 2, 10), "score_post": rng.normal(12, 2, 10),
                     "other": rng.normal(0, 1, 10)})
det2 = ra.detect_paired(wide, {})
check("wide format detected", det2["detected"] and det2["mode"] == "wide", det2)
check("wide pair found", det2["pairs"] == [["score_post", "score_pre"]], det2["pairs"])
wide_res = ra.paired_auto_block(wide, det2, ["score_pre", "score_post"])
check("wide paired analysis runs", len(wide_res) == 1 and wide_res[0]["n_pairs"] == 10, wide_res)

plain = pd.DataFrame({"site": ["A", "B", "A", "B", "C", "C"] * 4, "y": rng.normal(0, 1, 24)})
det3 = ra.detect_paired(plain, {})
check("no pairing is invented for independent data", det3["detected"] is False, det3)
check("reason is recorded", bool(det3.get("reason")))
check("plan can switch pairing off", ra.detect_paired(long, {"paired": False})["detected"] is False)

print("paired interpretation and sensitivity")
ra.DICT_UNITS.clear()
txt = ra._paired_one(piv["pre"].tolist(), piv["post"].tolist(), "pre", "post", "y")
check("mean difference signed as a - b", txt["mean_difference"]["estimate"] < 0, txt["mean_difference"])

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL V2 BLOCK TESTS PASSED")
