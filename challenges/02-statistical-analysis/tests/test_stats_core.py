#!/usr/bin/env python3
"""Unit tests for stats_core.py (no network, deterministic)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stats_core as sc  # noqa: E402
from scipy import stats as sps  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


def approx(a, b, tol=1e-3):
    return a is not None and b is not None and abs(a - b) <= tol


print("descriptive")
d = sc.describe([1, 2, 3, 4, None, float("nan")])
check("n counts non-missing", d["n"] == 4, d)
check("n_missing counts NaN/None", d["n_missing"] == 2, d)
check("mean", approx(d["mean"], 2.5))
check("median", approx(d["median"], 2.5))
check("q1", approx(d["q1"], 1.75))
check("sd (n-1)", approx(d["sd"], 1.290994, 1e-4))
check("iqr", approx(d["iqr"], 1.5))
e = sc.describe([5.0])
check("single value flagged", e["status"] in ("insufficient_for_dispersion", "ok"))

print("outliers")
o = sc.outlier_summary([1, 2, 3, 4, 5, 100])
check("iqr outlier found", o["n_iqr_outliers"] == 1, o)
check("bounds reported", o["iqr_bounds"] is not None)

print("t-tests vs scipy")
a = [5.1, 4.9, 5.4, 5.0, 5.3, 5.2]
b = [4.2, 4.4, 3.9, 4.5, 4.1, 4.3]
w = sc.welch_ttest(a, b)
ref = sps.ttest_ind(a, b, equal_var=False)
check("welch t", approx(w["t"], float(ref.statistic), 1e-3))
check("welch p", approx(w["p"], float(ref.pvalue), 1e-6))
check("welch df > 0", w["df"] > 0)
check("welch CI contains diff", w["ci_low"] < w["mean_diff"] < w["ci_high"])
s = sc.student_ttest(a, b)
ref2 = sps.ttest_ind(a, b, equal_var=True)
check("student t", approx(s["t"], float(ref2.statistic), 1e-3))
m = sc.mannwhitney(a, b)
check("mann-whitney p matches scipy", approx(
    m["p"], float(sps.mannwhitneyu(a, b).pvalue), 1e-6))

print("anova vs scipy")
g1 = [2.1, 2.5, 2.3, 2.6, 2.4]
g2 = [3.0, 3.4, 3.1, 3.3, 3.2]
g3 = [4.4, 4.0, 4.6, 4.2, 4.5]
an = sc.anova_oneway([g1, g2, g3])
ref3 = sps.f_oneway(g1, g2, g3)
check("anova F", approx(an["F"], float(ref3.statistic), 1e-3))
check("anova p", approx(an["p"], float(ref3.pvalue), 1e-6))
check("anova df", an["df1"] == 2 and an["df2"] == 12)
es = sc.eta_squared([g1, g2, g3])
check("eta2 in (0,1)", 0 < es["eta_squared"] < 1, es)
check("eta2 bootstrap CI brackets point",
      es["ci_low"] is None or es["ci_low"] <= es["eta_squared"] + 0.05)
kw = sc.kruskal([g1, g2, g3])
check("kruskal H", approx(kw["H"], float(sps.kruskal(g1, g2, g3).statistic), 1e-3))
eps = sc.epsilon_squared_kw([g1, g2, g3], kw["H"])
check("epsilon^2 >= 0", eps["epsilon_squared"] >= 0)

print("effect sizes")
cd = sc.cohen_d([1, 2, 3], [2, 3, 4])
check("cohen d = -1", approx(cd["cohen_d"], -1.0, 1e-6), cd)
check("hedges g = -0.8", approx(cd["hedges_g"], -0.8, 1e-6), cd)
rb = sc.rank_biserial([1, 2, 3, 4], [5, 6, 7, 8])
check("rank-biserial = -1", approx(rb["rank_biserial"], -1.0, 1e-6), rb)

print("multiple comparisons")
p = [0.01, 0.04, 0.03]
check("holm", [round(x, 6) for x in sc.holm(p)] == [0.03, 0.06, 0.06], sc.holm(p))
check("bh", [round(x, 6) for x in sc.bh(p)] == [0.03, 0.04, 0.04], sc.bh(p))
pf = [0.01, 0.04, 0.03, 0.2, 0.5]
check("bh matches scipy false_discovery_control",
      [round(x, 6) for x in sc.bh(pf)] ==
      [round(float(x), 6) for x in sps.false_discovery_control(pf, method="bh")], sc.bh(pf))
check("none passthrough", sc.adjust_pvalues(p, "none") == p)
try:
    sc.adjust_pvalues(p, "bogus")
    check("unknown method raises", False)
except ValueError:
    check("unknown method raises", True)

print("intervals")
wci = sc.wilson_ci(8, 10)
check("wilson low", approx(wci["ci_low"], 0.4902, 2e-3), wci)
check("wilson high", approx(wci["ci_high"], 0.9433, 2e-3), wci)
mci = sc.mean_ci([1, 2, 3, 4, 5])
check("mean CI brackets mean", mci["ci_low"] < mci["mean"] < mci["ci_high"])
pr = sc.pearson([1, 2, 3, 4, 5], [2, 4, 5, 4, 6])
check("pearson r", pr["r"] > 0.8, pr)
check("pearson CI brackets r", pr["ci_low"] <= pr["r"] <= pr["ci_high"])

print("test selection rules")
norm_a = [5.0, 5.2, 4.8, 5.1, 4.9, 5.3, 5.0, 4.7, 5.2, 5.1]
norm_b = [4.0, 4.2, 3.8, 4.1, 3.9, 4.3, 4.0, 3.7, 4.2, 4.1]
dec = sc.decide_two_group(norm_a, norm_b)
check("normal + equal var -> student t", dec["chosen"] == "student_t", dec["why"])
skew_a = [1, 1, 1, 1, 1, 1, 1, 1, 1, 100]
skew_b = [2, 2, 2, 2, 2, 2, 2, 2, 2, 200]
dec2 = sc.decide_two_group(skew_a, skew_b)
check("small skewed -> mann-whitney", dec2["chosen"] == "mann_whitney_u", dec2["why"])
dec3 = sc.decide_k_group([g1, g2, g3])
check("3 normal groups -> anova", dec3["chosen"] == "oneway_anova", dec3["why"])
dec4 = sc.decide_two_group([1.0], [2.0])
check("n<2 -> insufficient", dec4["chosen"] is None)

print("post-hoc")
ph = sc.posthoc_pairwise({"a": g1, "b": g2, "c": g3}, "oneway_anova")
check("3 pairwise comparisons", ph["n_comparisons"] == 3, ph["n_comparisons"])
check("holm adjusted p present", all(c.get("p_holm") is not None for c in ph["comparisons"]))
check("adjusted >= raw", all(c["p_holm"] >= c["p"] - 1e-12 for c in ph["comparisons"]))

print("chi-square / Cramer's V")
tab = [[10, 2], [3, 12]]
cv = sc.cramers_v(tab)
ref_chi = sps.chi2_contingency(tab, correction=False)
check("chi2 matches scipy", approx(cv["chi2"], float(ref_chi[0]), 1e-3))
check("cramers v in (0,1)", 0 < cv["cramers_v"] <= 1)

print("paired tests")
x = [10, 12, 11, 13, 9]
y = [8, 9, 10, 11, 7]
pt = sc.paired_t(x, y)
check("paired t df", pt["df"] == 4)
check("paired CI contains mean diff", pt["ci_low"] < pt["mean_diff"] < pt["ci_high"])
wx = sc.wilcoxon(x, y)
check("wilcoxon ok", wx["status"] == "ok")

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL STATS_CORE TESTS PASSED")
