#!/usr/bin/env python3
"""chart_select.py — decide which figure to draw from the shape of the data, and
write the reason down.

    python3 scripts/chart_select.py --csv cleaned.csv --pretty

The rules are fixed and printed with every decision, so a reviewer can disagree with
a choice and see exactly why it was made:

    box_panel   2-8 group levels, at least one numeric outcome, >=2 observations per
                level  ->  distribution comparison (box shows median/IQR, points show
                every observation)
    scatter     at least two numeric columns, n >= 10  ->  association between two
                continuous variables with a least-squares line
    bar_counts  a categorical column with 2-10 levels and no usable numeric outcome,
                or a single numeric column  ->  counts per level

Each decision also says when it would be the wrong chart, which is what stops the
"one chart type for every dataset" habit.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

RULES = {
    "box_panel": {
        "when": "2-8 group levels x numeric outcome, >=2 observations per level",
        "not_when": "no grouping column, or a level has fewer than 2 observations "
                    "(then report the counts instead)",
        "shows": "median, IQR, 1.5xIQR whiskers, every observation as a point, n per level",
    },
    "scatter": {
        "when": "two numeric columns, n >= 10 complete pairs",
        "not_when": "either variable is categorical, or n < 10 (a table is clearer)",
        "shows": "one point per record, least-squares line, Pearson r and p",
    },
    "bar_counts": {
        "when": "a categorical column with 2-10 levels, or a single numeric column "
                "with no second outcome",
        "not_when": "more than 10 levels (use a table) or a numeric outcome exists "
                    "(use the box panel)",
        "shows": "number of records per level, counts printed on the bars",
    },
}


def profile(df, group=None, nums=None) -> dict:
    import pandas as pd
    nums = nums or [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cats = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])
            and 2 <= df[c].nunique(dropna=True) <= 10]
    levels = int(df[group].nunique(dropna=True)) if group and group in df.columns else 0
    per_level = (df.groupby(group).size().min() if group and group in df.columns else 0)
    return {"n_rows": int(len(df)), "n_numeric": len(nums), "numeric_columns": nums[:6],
            "categorical_columns": cats[:6], "group": group, "n_levels": levels,
            "min_per_level": int(per_level) if levels else 0}


def choose(prof: dict) -> list[dict]:
    decisions = []
    if prof.get("group") and 2 <= prof["n_levels"] <= 8 and prof["n_numeric"] >= 1 \
            and prof["min_per_level"] >= 2:
        decisions.append({
            "figure": "fig1", "kind": "box_panel",
            "data_shape": {"group": prof["group"], "levels": prof["n_levels"],
                           "outcomes": prof["n_numeric"], "min_per_level": prof["min_per_level"]},
            "reason": f"{prof['n_levels']} 个分组水平、每组至少 {prof['min_per_level']} 个观测，"
                      f"要比较的是分布的差异 → 箱线面板（原始点 + 每组 n）",
            "rule": RULES["box_panel"]})
    if prof["n_numeric"] >= 2 and prof["n_rows"] >= 10:
        decisions.append({
            "figure": "fig2", "kind": "scatter",
            "data_shape": {"x": prof["numeric_columns"][0], "y": prof["numeric_columns"][1],
                           "n_rows": prof["n_rows"]},
            "reason": f"两个连续变量、n={prof['n_rows']} → 散点加最小二乘线，"
                      f"标注 Pearson r 与 p",
            "rule": RULES["scatter"]})
    no_box = not any(d["kind"] == "box_panel" for d in decisions)
    if no_box and prof["categorical_columns"] and prof["n_numeric"] <= 1:
        cat = prof["categorical_columns"][0]
        decisions.append({
            "figure": "fig1", "kind": "bar_counts",
            "data_shape": {"category": cat, "levels": prof["n_levels"] or None},
            "reason": f"没有可比较的连续结果，但 `{cat}` 有分类水平 → 用计数柱状图说明样本构成",
            "rule": RULES["bar_counts"]})
    if not decisions:
        decisions.append({"figure": None, "kind": "table_only",
                          "data_shape": prof,
                          "reason": "数据不满足任何图型的条件（水平过多或样本过少）→ 只出表格",
                          "rule": {"when": "no rule matched", "not_when": "—", "shows": "table"}})
    return decisions


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--group", default="")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)
    import pandas as pd
    df = pd.read_csv(args.csv)
    prof = profile(df, args.group or None)
    print(json.dumps({"profile": prof, "decisions": choose(prof)},
                     ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
