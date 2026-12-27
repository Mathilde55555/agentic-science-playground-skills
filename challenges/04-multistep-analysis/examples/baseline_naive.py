#!/usr/bin/env python3
"""Naive baseline used ONLY for the demo comparison in SUBMISSION.md.

What a one-shot agent usually returns for "clean this table, compare the groups,
plot it and write a short report": read the first CSV, ignore the lookup table,
treat -999 as a number, drop NaNs silently, run an ANOVA without checking
assumptions, plot with defaults, and type the numbers into the report by hand.
Not part of the Skill; never use it for real analysis.

    python3 examples/baseline_naive.py examples/demo_case
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from scipy import stats

d = Path(sys.argv[1] if len(sys.argv) > 1 else "examples/demo_case")
csvs = sorted(d.glob("*.csv"), key=lambda p: -p.stat().st_size)   # largest table
df = pd.read_csv(csvs[0])                      # only the first table, lookup ignored
num = [c for c in df.columns
       if pd.api.types.is_numeric_dtype(df[c])]
n_raw = len(df)
n_dropped = int(df.isna().any(axis=1).sum())
df = df.dropna()                                # silent row dropping, no ledger
print(f"tables_used=1 of {len(csvs)}  rows={n_raw} silently_dropped={n_dropped} "
      f"rows_left={len(df)} duplicates_kept={int(df.duplicated().sum())}")
lines = ["# report", ""]
for c in num:
    groups = [g[c].tolist() for _, g in df.groupby("site_code")] if "site_code" in df else []
    if len(groups) >= 2:
        f, p = stats.f_oneway(*groups)          # no normality / variance check
        lines.append(f"- {c}: ANOVA F={f:.2f}, p={p:.4g}")   # numbers typed by hand
print("\n".join(lines))
fig, ax = plt.subplots()
df.groupby("site_code")[num[0]].mean().plot.bar(ax=ax)   # defaults, no units, no n
fig.savefig("baseline_fig.png", dpi=100)
print("figures=1 dpi=100 formats=png ledger=none resume=none traceable_numbers=0")
