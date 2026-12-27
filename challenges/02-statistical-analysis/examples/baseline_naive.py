#!/usr/bin/env python3
"""Naive baseline used ONLY for the demo comparison in SUBMISSION.md.

It reproduces the mistakes the challenge statement lists: missing codes not
recognised, mean-imputation, no de-duplication, no assumption checks, no
effect size, no CI, no multiple-comparison correction.  It is not part of the
Skill and must not be used for real analysis.

    python3 examples/baseline_naive.py examples/demo_case/sites_demo.csv
"""
from __future__ import annotations

import sys

import pandas as pd
from scipy import stats


def main(path):
    df = pd.read_csv(path)
    n_rows = len(df)
    n_dups = int(df.duplicated().sum())

    # a plausible agent: coerce the columns that look numeric, fill NaN with the mean
    nums = []
    for c in df.columns:
        if c in ("sample_id", "site"):
            continue
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().sum() > 0:
            df[c] = s
            nums.append(c)

    imputed = 0
    for c in nums:
        imputed += int(df[c].isna().sum())
        df[c] = df[c].fillna(df[c].mean())

    print(f"rows={n_rows} duplicates_left_in={n_dups} imputed_cells={imputed}")
    for c in nums:
        groups = [g[c].tolist() for _, g in df.groupby("site")]
        if len(groups) == 2:
            stat, p = stats.ttest_ind(*groups)          # no normality / variance check
            label = "t-test"
        else:
            stat, p = stats.f_oneway(*groups)           # no normality / variance check
            label = "anova"
        print(f"{c}: {label} stat={stat:.4g} p={p:.4g}  "
              f"(no outlier handling, no effect size, no CI, no correction)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "examples/demo_case/sites_demo.csv")
