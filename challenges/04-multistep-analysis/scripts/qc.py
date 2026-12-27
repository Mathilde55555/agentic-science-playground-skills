#!/usr/bin/env python3
"""qc.py — hold the cleaned table to the dictionary, and flag (never silently drop)
statistical outliers.

Two separate things, both recorded with counts so the effect on n is visible:

  validate(df, cov, dtype_map)   range violations, values outside the dictionary's
                                 category set, required fields that are missing,
                                 unit mismatches (dictionary unit vs column-name unit)
  flag_outliers(df, columns)     robust IQR rule (Tukey 1.5 x IQR per column),
                                 outliers are *flagged* and kept; the caller decides

The rule and the counts go into result.json, so "how many rows were affected and by
which rule" is answerable without re-running anything.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

OUTLIER_RULE = {"method": "tukey_iqr", "k": 1.5,
                "formula": "value < Q1 - 1.5*IQR or value > Q3 + 1.5*IQR (per column)",
                "policy": "flag_not_remove"}


def validate(df: pd.DataFrame, cov: dict, name_unit: dict | None = None) -> dict:
    """Check the columns against the dictionary. Never mutates the frame."""
    fields = cov.get("fields_by_column") or {}
    per_column, violations = {}, []
    for col, spec in fields.items():
        if col not in df.columns:
            continue
        s = df[col]
        rec = {"label": spec.get("label"), "unit": spec.get("unit"),
               "role": spec.get("type") or "", "n_rows": int(len(s))}
        if spec.get("required"):
            n_missing = int(s.isna().sum())
            rec["required_missing"] = n_missing
            if n_missing:
                violations.append({"column": col, "rule": "required_missing", "n": n_missing,
                                   "detail": f"required field has {n_missing} missing value(s)"})
        lo, hi = spec.get("min"), spec.get("max")
        if (lo is not None or hi is not None) and pd.api.types.is_numeric_dtype(s):
            v = pd.to_numeric(s, errors="coerce")
            bad = pd.Series(False, index=v.index)
            if lo is not None:
                bad |= v < lo
            if hi is not None:
                bad |= v > hi
            n_bad = int(bad.fillna(False).sum())
            rec["range"] = [lo, hi]
            rec["n_out_of_range"] = n_bad
            if n_bad:
                examples = [float(x) for x in v[bad.fillna(False)].head(5)]
                violations.append({"column": col, "rule": "out_of_range", "n": n_bad,
                                   "range": [lo, hi], "examples": examples,
                                   "detail": f"{n_bad} value(s) outside [{lo}, {hi}]"})
        else:
            rec["n_out_of_range"] = 0
        vals = spec.get("values") or []
        if vals:
            allowed = {str(v).strip().lower() for v in vals}
            got = s.dropna().astype(str).str.strip().str.lower()
            n_bad = int((~got.isin(allowed)).sum())
            rec["allowed_values"] = vals
            rec["n_out_of_domain"] = n_bad
            if n_bad:
                seen = sorted(set(got[~got.isin(allowed)]))[:5]
                violations.append({"column": col, "rule": "out_of_domain", "n": n_bad,
                                   "allowed": vals, "examples": seen,
                                   "detail": f"{n_bad} value(s) not in {vals}: {seen}"})
        else:
            rec["n_out_of_domain"] = 0
        if spec.get("unit") and name_unit and name_unit.get(col) and \
                str(name_unit[col]).strip().lower() not in str(spec["unit"]).lower():
            violations.append({"column": col, "rule": "unit_conflict", "n": int(len(s)),
                               "name_unit": name_unit[col], "dictionary_unit": spec["unit"],
                               "detail": f"column name says {name_unit[col]!r} but the "
                                         f"dictionary says {spec['unit']!r}; dictionary wins"})
        per_column[col] = rec
    return {"fields_checked": sorted(per_column), "per_column": per_column,
            "violations": violations, "n_violations": len(violations),
            "rows_affected": int(max([v["n"] for v in violations], default=0)),
            "rules": ["required_missing", "out_of_range", "out_of_domain", "unit_conflict"],
            "mutated_data": False}


def flag_outliers(df: pd.DataFrame, columns: list[str], k: float = 1.5) -> dict:
    """Flag outliers per numeric column with Tukey's rule; rows are kept."""
    per_column, flagged_rows = {}, set()
    for c in columns:
        if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
            continue
        v = pd.to_numeric(df[c], errors="coerce")
        vv = v.dropna()
        if len(vv) < 8:                      # too few points: the rule says nothing
            per_column[c] = {"n": int(len(vv)), "n_flagged": 0, "bounds": None,
                             "skipped": "fewer than 8 non-missing values"}
            continue
        q1, q3 = float(np.percentile(vv, 25)), float(np.percentile(vv, 75))
        iqr = q3 - q1
        if iqr == 0:
            per_column[c] = {"n": int(len(vv)), "n_flagged": 0, "bounds": [q1, q3],
                             "skipped": "IQR is 0"}
            continue
        lo, hi = q1 - k * iqr, q3 + k * iqr
        mask = (v < lo) | (v > hi)
        idx = [int(i) for i in np.where(mask.fillna(False).to_numpy())[0]]
        flagged_rows |= set(idx)
        per_column[c] = {"n": int(len(vv)), "n_flagged": len(idx), "bounds": [round(lo, 4), round(hi, 4)],
                         "q1": round(q1, 4), "q3": round(q3, 4), "iqr": round(iqr, 4),
                         "examples": [float(x) for x in v.iloc[idx].head(5)], "rows": idx[:50]}
    total = sum(v.get("n_flagged", 0) for v in per_column.values())
    return {"rule": OUTLIER_RULE, "per_column": per_column,
            "n_flagged_cells": int(total), "n_flagged_rows": len(flagged_rows),
            "flagged_row_index": sorted(flagged_rows),
            "note": "outliers are flagged, not removed; the sensitivity re-test in the "
                    "inference step shows whether excluding them changes the conclusion"}
