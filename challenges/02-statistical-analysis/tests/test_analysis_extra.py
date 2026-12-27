#!/usr/bin/env python3
"""Tests for the v1.1 additions: regression, paired block, contract mapping."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_analysis as ra  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


rng = np.random.default_rng(7)
n = 80
x1 = rng.normal(0, 1, n)
x2 = rng.normal(0, 1, n)
y = 1.5 * x1 - 0.7 * x2 + 2 + rng.normal(0, 0.2, n)
df = pd.DataFrame({"y": y, "x1": x1, "x2": x2})

print("regression")
r = ra.regression_block(df, {"y": "y", "x": ["x1", "x2"]})
check("status ok", r["status"] == "ok", r)
check("n recorded", r["n"] == n, r.get("n"))
check("df_resid = n - k", r["df_resid"] == n - 3, r.get("df_resid"))
check("r2 high for a strong linear model", r["r_squared"] > 0.9, r.get("r_squared"))
slopes = {c["term"]: c for c in r["coefficients"]}
check("slope x1 near 1.5", abs(slopes["x1"]["estimate"] - 1.5) < 0.15, slopes["x1"])
check("slope x2 near -0.7", abs(slopes["x2"]["estimate"] + 0.7) < 0.15, slopes["x2"])
check("intercept near 2", abs(slopes["intercept"]["estimate"] - 2) < 0.2, slopes["intercept"])
check("CI brackets the estimate",
      all(c["ci_low"] < c["estimate"] < c["ci_high"] for c in r["coefficients"]))
check("coefficients significant", all(c["p"] < 0.01 for c in r["coefficients"]
                                      if c["term"] != "intercept"))
check("F test present", r["f_statistic"] is not None and r["f_p"] is not None)
small = ra.regression_block(df.head(2), {"y": "y", "x": ["x1"]})
check("too few rows -> insufficient", small["status"] == "insufficient_data", small)

print("paired block")
a = rng.normal(10, 1, 40)
b = a + rng.normal(1.0, 0.5, 40)
dp = pd.DataFrame({"a": a, "b": b})
p = ra.paired_block(dp, {"a": "a", "b": "b"})
check("paired status ok", p["status"] == "ok", p)
check("n_pairs correct", p["n_pairs"] == 40)
check("paired test selected", p["chosen_test"] in ("paired_t", "wilcoxon_signed_rank"))
check("mean diff near -1 (a-b)", abs(p["test"].get("mean_diff", 0) + 1.0) < 0.4, p["test"])
check("paired CI brackets diff", p["test"]["ci_low"] < p["test"]["mean_diff"] < p["test"]["ci_high"])
check("small n -> insufficient", ra.paired_block(dp.head(2), {"a": "a", "b": "b"})["status"]
      == "insufficient_data")

print("contract mapping")
res = {"case_id": "c1", "status": "success", "summary": "s",
       "interpretation": ["i"], "descriptive_statistics": {"a": 1},
       "inference": {"x": 1}, "assumption_checks": {"y": 1}, "uncertainty": [],
       "change_log": [], "methods": {"m": 1}, "figures": []}
case = {"output_contract": ["case_id", "summary", "conclusions", "assumptions",
                            "tests", "methods", "unknown_field"]}
out = ra.apply_contract(dict(res), case)
check("synonym conclusions -> interpretation", out.get("conclusions") == ["i"], out.get("conclusions"))
check("synonym assumptions -> assumption_checks", out.get("assumptions") == {"y": 1})
check("synonym tests -> inference", out.get("tests") == {"x": 1})
check("existing key untouched", out.get("summary") == "s")
check("unknown key set to None", "unknown_field" in out and out["unknown_field"] is None)
check("unknown key recorded in uncertainty",
      any(u.get("item") == "contract_field:unknown_field" for u in out["uncertainty"]))
check("mapping reported", out["output_contract"]["contract_mapping"].get("conclusions")
      == "interpretation", out["output_contract"])
check("missing list reported", out["output_contract"]["contract_missing"] == ["unknown_field"])
check("change_log records the mapping",
      any(e.get("step") == "contract" for e in out["change_log"]))

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL EXTRA ANALYSIS TESTS PASSED")
