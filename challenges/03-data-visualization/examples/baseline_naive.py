#!/usr/bin/env python3
"""Naive baseline used ONLY for the demo comparison in SUBMISSION.md.

What a default plotting snippet does without a Skill: no cleaning, default
colours, 100 dpi PNG only, no units, no n, no error-bar definition, no caption,
and a chart type chosen by habit (bar of means, pie for composition).
Not part of the Skill; never use for real figures.

    python3 examples/baseline_naive.py examples/demo_case/sites_demo.csv
"""
from __future__ import annotations

import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

df = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "examples/demo_case/sites_demo.csv")
num = [c for c in df.columns if c not in ("sample_id", "site", "sampling_date")]
num = [c for c in num if pd.to_numeric(df[c], errors="coerce").notna().any()]
df[num] = df[num].apply(pd.to_numeric, errors="coerce")   # -999 stays a value

fig, ax = plt.subplots()
df.groupby("site")[num[0]].mean().plot.bar(ax=ax)          # default colours, no error bar
ax.set_title("mean")
fig.savefig("baseline_fig1.png", dpi=100)                   # raster only, 100 dpi

fig, ax = plt.subplots()
df["site"].value_counts().plot.pie(ax=ax)                   # pie for counts
fig.savefig("baseline_fig2.png", dpi=100)

print(f"figures=2 dpi=100 formats=png units=none n_labels=none caption=none "
      f"cleaning=none (-999 kept, duplicates kept: {int(df.duplicated().sum())})")
