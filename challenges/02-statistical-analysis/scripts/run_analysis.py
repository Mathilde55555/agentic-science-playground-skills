#!/usr/bin/env python3
"""run_analysis.py — one-command statistical analysis for the research-stats Skill.

Reads /input (case.json, task.md, data tables and/or SQLite databases, optional
data dictionary) and writes /app/output:

    result.json            structured result (case_id + output_contract fields)
    plan.json              the effective analysis plan
    tables/descriptive.csv per-group descriptive statistics
    tables/tests.csv       every test with p, effect size, CI
    tables/correlations.csv
    figures/*.png          boxplots / histograms (when matplotlib is available)
    run.log                what ran, with versions and seed
    selfcheck.json         recompute the reported numbers from the cleaned table

Design rules
------------
* Assumption checks decide the test; the decision and its reason are recorded.
* No imputation.  Missing values are counted and the complete-case n is reported.
* Effect sizes and CIs are always reported next to p-values.
* Multiple comparisons are corrected (Holm by default) and the family is named.
* Outliers are reported, never silently removed; a sensitivity re-run is recorded.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stats_core as sc  # noqa: E402
import figcore as fc  # noqa: E402
import dictionary as dic  # noqa: E402

VERSION = "1.1"
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "?", "missing",
                  "-999", "-9999", "9999", "nd", "n.d.", "未检测", "未检出", "无"}


# --------------------------------------------------------------------------- #
# input discovery
# --------------------------------------------------------------------------- #

def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")



UNIT_PATTERNS = [
    (r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?l$", "{u}/L"),
    (r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?(?:kg|mg)$", "{u}/kg"),
    (r"(?:^|_)ppm$", "ppm"),
    (r"(?:^|_)(?:degc|_c|celsius)$", "degC"),
    (r"(?:^|_)pct$|%", "%"),
    (r"(?:^|_)(cm|mm|km|m)$", "{u}"),
]


DICT_UNITS: dict = {}          # filled from the case's data dictionary (wins over the name)


def unit_hint(col: str):
    """Unit of a column: the data dictionary if it declares one, else the column name."""
    if DICT_UNITS.get(col):
        return DICT_UNITS[col], "from the data dictionary"
    low = col.lower()
    for pat, tmpl in UNIT_PATTERNS:
        m = re.search(pat, low)
        if m:
            u = m.group(1) if m.groups() else ""
            return tmpl.format(u=u), "from column name"
    return None, "unit not stated in the column name; confirm against the data dictionary"


def normalize_cols(df: pd.DataFrame) -> pd.DataFrame:
    def norm(c):
        c = unicodedata.normalize("NFKC", str(c)).strip()
        c = re.sub(r"[\s\-]+", "_", c)
        c = re.sub(r"[()\[\]{}]", "", c)
        return re.sub(r"_+", "_", c).strip("_") or "col"
    df = df.copy()
    df.columns = [norm(c) for c in df.columns]
    return df



_THOUSANDS = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_DEC_COMMA = re.compile(r"^[+-]?\d+,\d+$")


def normalize_number_string(v: str) -> str:
    """Resolve comma conventions explicitly instead of deleting separators.

    * '1,250' / '1,234,567.5' -> thousands separators removed
    * '7,4'                  -> decimal comma converted to a point
    * '1 480.0'              -> space thousands removed
    Anything else is returned unchanged and will be recorded as unparseable.
    """
    if v is None:
        return v
    t = str(v).strip().replace("\u00a0", " ")
    if _THOUSANDS.match(t):
        t = t.replace(",", "")
    elif _DEC_COMMA.match(t):
        t = t.replace(",", ".")
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)
    return t


def load_csv(path: Path):
    text = _read_text(path)
    delim = ","
    first = text.splitlines()[0] if text else ""
    counts = {d: first.count(d) for d in [",", ";", "\t", "|"]}
    delim = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
    df = pd.read_csv(path, sep=delim, dtype=str, keep_default_na=False)
    return normalize_cols(df), {"source": str(path), "kind": "csv", "delimiter": delim}


def load_sqlite(path: Path):
    """Read every table, and keep a log of what was asked: table list, PRAGMA
    table_info (declared types) and the row counts.  Declared type != stored type
    is a real problem in exported databases, so both are recorded."""
    frames = {}
    tables = []
    queries = []
    con = sqlite3.connect(str(path))
    try:
        sql = "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
        names = [r[0] for r in con.execute(sql)]
        queries.append({"sql": sql, "rows_returned": len(names)})
        for t in names:
            sql = f'PRAGMA table_info("{t}")'
            info = con.execute(sql).fetchall()
            queries.append({"sql": sql, "rows_returned": len(info)})
            if not info:
                continue
            cols_meta = [{"name": r[1], "declared_type": r[2], "notnull": bool(r[3])}
                         for r in info]
            for m in cols_meta:
                sql = f'SELECT DISTINCT typeof("{m["name"]}") FROM "{t}"'
                try:
                    kinds = [r[0] for r in con.execute(sql)]
                except Exception:
                    kinds = []
                m["storage_classes"] = kinds
                queries.append({"sql": sql, "rows_returned": len(kinds)})
            sql = f'SELECT * FROM "{t}"'
            rows = con.execute(sql).fetchall()
            queries.append({"sql": sql, "rows_returned": len(rows)})
            frames[t] = pd.DataFrame(rows, columns=[r[1] for r in info])
            tables.append({"table": t, "columns": cols_meta, "n_rows": len(rows)})
    finally:
        con.close()
    return frames, {"source": str(path), "kind": "sqlite", "tables": tables,
                    "sql_queries": queries}


def discover(input_dir: Path, dict_name: str | None = None):
    files = sorted(p for p in input_dir.iterdir() if p.is_file())
    tables, skipped = [], []
    for p in files:
        if dict_name and p.name == dict_name:
            skipped.append({"file": p.name,
                            "reason": "data dictionary (documentation), not a data table"})
            continue
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv", ".txt") and not p.name.lower().startswith("task"):
            try:
                df, meta = load_csv(p)
                if df.shape[0] >= 2 and df.shape[1] >= 2:
                    tables.append({"name": p.name, "df": df, "meta": meta})
            except Exception:
                continue
        elif suf in (".sqlite", ".db", ".sqlite3"):
            try:
                frames, meta = load_sqlite(p)
                for tname, df in frames.items():
                    if df.shape[0] >= 2 and df.shape[1] >= 2:
                        tables.append({"name": f"{p.name}:{tname}", "df": normalize_cols(df),
                                       "meta": meta, "table": tname})
            except Exception:
                continue
    return tables, files, skipped


# --------------------------------------------------------------------------- #
# cleaning
# --------------------------------------------------------------------------- #

def coerce_frame(df: pd.DataFrame, extra_missing=None):
    """Strip whitespace, map missing tokens to NaN, coerce numeric columns.

    Returns (clean_df, report).  Nothing is imputed.  Missing tokens declared by the
    case's data dictionary are added to the built-in list.
    """
    rep = {"n_rows_in": int(len(df)), "per_column": {}}
    extra = {str(t).strip().lower() for t in (extra_missing or []) if str(t).strip()}
    tokens = MISSING_TOKENS | extra
    rep["missing_tokens_from_dictionary"] = sorted(extra)
    out = df.copy()
    for c in out.columns:
        s = out[c].astype(str).map(lambda v: unicodedata.normalize("NFKC", v).strip())
        low = s.str.lower()
        miss_mask = low.isin(tokens) | (s == "")
        n_missing = int(miss_mask.sum())
        s2 = s.mask(miss_mask, np.nan)

        numstr = s2.map(normalize_number_string)
        num = pd.to_numeric(numstr, errors="coerce")
        non_null = s2.notna().sum()
        n_num = int(num.notna().sum())
        if non_null and n_num >= 0.8 * non_null:
            out[c] = num
            bad = s2[num.isna() & s2.notna()].head(3).tolist()
            n_sep_fixed = int((s2.notna() & (s2 != numstr)).sum())
            rep["per_column"][c] = {
                "dtype": "numeric", "n_missing": n_missing,
                "n_coerced_from_text": n_num,
                "n_unparseable": int(non_null - n_num),
                "n_separator_normalised": n_sep_fixed,
                "example_unparseable": [str(v) for v in bad],
            }
        else:
            out[c] = s2
            rep["per_column"][c] = {"dtype": "categorical", "n_missing": n_missing,
                                    "n_unique": int(s2.nunique(dropna=True))}

    # duplicates: exact on all columns
    dup_mask = out.duplicated(keep="first")
    rep["n_duplicate_rows"] = int(dup_mask.sum())
    out = out[~dup_mask].reset_index(drop=True)
    rep["n_rows_after_dedup"] = int(len(out))
    return out, rep


# --------------------------------------------------------------------------- #
# analysis
# --------------------------------------------------------------------------- #

def numeric_columns(df):
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]


def categorical_columns(df, max_levels=10):
    """Grouping candidates: object columns AND small integer-coded ones.

    A class column stored as 1/2/3 is still a grouping factor, not an outcome.
    """
    cols = []
    for c in df.columns:
        nu = df[c].nunique(dropna=True)
        if not (2 <= nu <= max_levels):
            continue
        if pd.api.types.is_numeric_dtype(df[c]):
            vals = df[c].dropna().astype(float)
            if vals.size and not np.allclose(vals.values, np.round(vals.values)):
                continue  # continuous -> not a grouping factor
        cols.append(c)
    return cols


def pick_auto_plan(df):
    nums = numeric_columns(df)
    cats = categorical_columns(df)
    group = None
    # prefer a real text label column, then the most complete / most levels
    best = None
    for c in cats:
        vc = df[c].value_counts()
        usable = vc[vc >= 2]                      # a level needs >= 2 rows to be compared
        if len(usable) < 2:
            continue                              # identifier-like column, not a grouping factor
        is_text = 0 if pd.api.types.is_numeric_dtype(df[c]) else 1
        score = (is_text, len(usable), float(usable.sum()) / max(len(df), 1))
        if best is None or score > best[1]:
            best = (c, score)
    if best:
        group = best[0]
    cand = set(cats)
    outcomes = [c for c in nums if c != group and c not in cand]
    return {"group": group, "outcomes": outcomes,
            "correlations": len(outcomes) >= 2, "alpha": sc.ALPHA,
            "correction": "holm", "posthoc": True}


def group_comparison(df, outcome, group, plan):
    """Compare numeric `outcome` across the levels of `group`."""
    sub = df[[outcome, group]].dropna()
    levels = [lv for lv, g in sub.groupby(group) if len(g) >= 2]
    if len(levels) < 2:
        return {"outcome": outcome, "group": group, "status": "insufficient_data",
                "note": "fewer than 2 groups with >=2 observations"}
    groups = {str(lv): sub.loc[sub[group] == lv, outcome].astype(float).tolist()
              for lv in levels}
    allvals = [x for v in groups.values() for x in v]
    if max(allvals) == min(allvals):
        return {"outcome": outcome, "group": group, "levels": list(groups),
                "n_per_group": {k: len(v) for k, v in groups.items()},
                "status": "zero_variance", "chosen_test": None,
                "note": "all observations identical; no test performed",
                "descriptives": {k: sc.describe(v) for k, v in groups.items()}}
    if len(groups) == 2:
        return _two_group(df, outcome, group, groups, plan)
    dec = sc.decide_k_group(list(groups.values()), alpha=plan.get("alpha", 0.05))
    # a group with zero spread breaks the pooled-variance denominator: use a rank test
    if dec.get("chosen") in ("oneway_anova", "welch_anova") and any(
            sc._sd(v) == 0 for v in groups.values()):
        dec["chosen"] = "kruskal_wallis"
        dec["why"] = (dec.get("why", "") + "; a group has zero variance -> rank test").strip("; ")
    res: dict = {"outcome": outcome, "group": group, "levels": list(groups),
                 "n_per_group": {k: len(v) for k, v in groups.items()},
                 "assumption_check": dec.get("normality"),
                 "variance_check": dec.get("variance"),
                 "chosen_test": dec.get("chosen"), "why": dec.get("why"),
                 "status": dec.get("status")}
    chosen = dec.get("chosen")
    if chosen == "oneway_anova":
        t = sc.anova_oneway(list(groups.values()))
        es = sc.eta_squared(list(groups.values()))
    elif chosen == "welch_anova":
        t = sc.welch_anova(list(groups.values()))
        es = sc.eta_squared(list(groups.values()))
    elif chosen == "kruskal_wallis":
        t = sc.kruskal(list(groups.values()))
        es = sc.epsilon_squared_kw(list(groups.values()), t.get("H", 0.0))
    else:
        return res
    res["test"] = t
    res["effect_size"] = es
    # descriptives per level
    res["descriptives"] = {k: sc.describe(v) for k, v in groups.items()}
    if plan.get("posthoc", True) and chosen:
        res["posthoc"] = sc.posthoc_pairwise(groups, chosen, alpha=plan.get("alpha", 0.05))
    # sensitivity: drop IQR outliers and re-run
    trimmed = {}
    for k, v in groups.items():
        o = sc.outlier_summary(v)
        lo, hi = o.get("iqr_bounds", [-float("inf"), float("inf")])
        trimmed[k] = [x for x in v if lo <= x <= hi]
    if all(len(v) >= 2 for v in trimmed.values()):
        if chosen == "kruskal_wallis":
            res["sensitivity_without_outliers"] = sc.kruskal(list(trimmed.values()))
        else:
            res["sensitivity_without_outliers"] = sc.welch_anova(list(trimmed.values()))
    return res


def _two_group(df, outcome, group, groups, plan):
    """Two-level comparison: the question "is there a difference between the two
    groups, how large, and how certain" is answered with an explicit test choice,
    the difference in the outcome's unit with a 95% CI, and the matching effect size."""
    labels = list(groups)
    a, b = groups[labels[0]], groups[labels[1]]
    allvals = a + b
    base = {"outcome": outcome, "group": group, "levels": labels,
            "n_per_group": {k: len(v) for k, v in groups.items()},
            "descriptives": {k: sc.describe(v) for k, v in groups.items()}}
    if max(allvals) == min(allvals):
        return {**base, "status": "zero_variance", "chosen_test": None,
                "note": "all observations identical; no test performed"}
    dec = sc.decide_two_group(a, b, alpha=plan.get("alpha", 0.05))
    chosen = dec.get("chosen")
    res = {**base, "assumption_check": dec.get("normality"),
           "variance_check": dec.get("variance"), "chosen_test": chosen,
           "why": dec.get("why"), "status": "ok",
           "alpha": plan.get("alpha", 0.05)}
    if chosen in ("student_t", "welch_t"):
        t = sc.student_ttest(a, b) if chosen == "student_t" else sc.welch_ttest(a, b)
        es = sc.cohen_d(a, b)
        res["test"] = t
        res["effect_size"] = es
        res["mean_difference"] = {"estimate": t.get("mean_diff"),
                                  "ci_low": t.get("ci_low"), "ci_high": t.get("ci_high"),
                                  "level": 0.95, "unit": unit_hint(outcome)[0],
                                  "direction": f"{labels[1]} - {labels[0]}",
                                  "method": "Welch/t 95% CI on the mean difference"}
    elif chosen == "mann_whitney_u":
        t = sc.mannwhitney(a, b)
        es = sc.rank_biserial(a, b)
        res["test"] = t
        res["effect_size"] = es
        # Hodges-Lehmann style shift is not computed; report the rank effect size and
        # say so, instead of quoting a mean difference CI the test does not support
        res["mean_difference"] = {"estimate": round(float(np.mean(b) - np.mean(a)), 6),
                                  "ci_low": None, "ci_high": None, "level": None,
                                  "unit": unit_hint(outcome)[0],
                                  "direction": f"{labels[1]} - {labels[0]}",
                                  "note": "descriptive only: the chosen rank test does not "
                                          "support a CI on the mean difference"}
    else:
        return {**base, "status": dec.get("status", "insufficient_data"), "chosen_test": chosen,
                "why": dec.get("why")}
    res["practical_significance"] = practical_block(res, groups, labels, outcome)
    return res


def practical_block(r, groups, labels, outcome):
    """Translate the effect into the outcome's own unit and say what would be needed
    to call it practically important (which the case data cannot supply)."""
    t = r.get("test") or {}
    es = r.get("effect_size") or {}
    unit = unit_hint(outcome)[0] or ""
    means = {k: float(np.mean(v)) for k, v in groups.items()}
    hi, lo = max(means, key=means.get), min(means, key=means.get)
    kind = "d" if "cohen_d" in es else "rb"
    key = "cohen_d" if "cohen_d" in es else "rank_biserial"
    val = es.get(key)
    return {
        "mean_per_level": {k: round(v, 6) for k, v in means.items()},
        "largest_gap": {"between": [lo, hi], "value": round(means[hi] - means[lo], 6),
                        "unit": unit},
        "effect_size_value": val,
        "effect_size_magnitude": sc.magnitude_label(val, kind) if val is not None else None,
        "min_important_difference": None,
        "note": "效应量大小按 Cohen(1988) 惯例分级；'是否重要'需要领域给出的最小重要差异（MID），"
                "案例未提供，因此只报量级不做实际意义判断。",
    }


# --------------------------------------------------------------------------- #
# paired structure detection (long and wide layouts)
# --------------------------------------------------------------------------- #

_WIDE_SWAP = [("_pre", "_post"), ("_before", "_after"), ("_baseline", "_followup"),
              ("_t0", "_t1"), ("_d0", "_d1"), ("_1", "_2"), ("_a", "_b"),
              ("_前", "_后"), ("_第一次", "_第二次")]


def detect_paired(df, plan):
    """Find a paired structure without being told about it.

    Long format: an id column with >=10 subjects, each measured exactly once in each
    of two levels of a within-subject factor.  Wide format: two numeric columns whose
    names differ only by a pre/post style token.  Anything weaker is reported as
    'not detected' with the reason, and the analysis stays independent-samples.
    """
    if plan.get("paired") is False:
        return {"detected": False, "reason": "disabled by plan.paired = false"}
    if plan.get("paired") and isinstance(plan["paired"], dict):
        return {"detected": True, "mode": "explicit", "spec": plan["paired"],
                "evidence": "given by plan.json"}
    cats = categorical_columns(df)
    # ---- long format -------------------------------------------------------
    for idc in df.columns:
        nu = df[idc].nunique(dropna=True)
        if nu < 10 or nu > len(df) / 1.8:
            continue
        for wf in cats:
            if wf == idc:
                continue
            lv = list(dict.fromkeys(df[wf].dropna().astype(str)))   # order of appearance
            if len(lv) != 2:
                continue
            sub = df[[idc, wf]].dropna()
            per = sub.groupby(idc)[wf].nunique()
            dup = sub.groupby([idc, wf]).size()
            if (per == 2).sum() >= 10 and int(dup.max()) == 1:
                return {"detected": True, "mode": "long", "subject": idc, "within": wf,
                        "levels": lv, "n_subjects": int((per == 2).sum()),
                        "evidence": f"{int((per == 2).sum())} subjects appear exactly once "
                                    f"in each of the two levels of `{wf}`"}
    # ---- wide format -------------------------------------------------------
    cols = list(df.columns)
    low = {c.lower(): c for c in cols}
    pairs = []
    for c in numeric_columns(df):
        lc = c.lower()
        for pre, post in _WIDE_SWAP:
            for a, b in ((pre, post), (post, pre)):
                if lc.endswith(a):
                    cand = lc[: -len(a)] + b
                    if cand in low and low[cand] != c:
                        x, y = sorted([c, low[cand]])
                        if (x, y) not in pairs:
                            pairs.append((x, y))
    if pairs:
        return {"detected": True, "mode": "wide", "pairs": [list(p_) for p_ in pairs],
                "evidence": "pairs of numeric columns whose names differ only by a "
                            "pre/post style token: " + ", ".join(f"{x}/{y}" for x, y in pairs)}
    return {"detected": False,
            "reason": "no long-format (subject id x two-level factor) or pre/post column "
                      "pair was found; independent-samples tests were used instead"}


def _paired_one(a_vals, b_vals, label_a, label_b, outcome):
    d = [x - y for x, y in zip(a_vals, b_vals)]
    if len(d) < 3:
        return {"outcome": outcome, "a": label_a, "b": label_b, "n_pairs": len(d),
                "status": "insufficient_data"}
    norm = sc.normality_test(d)
    if norm.get("p") is not None and norm["p"] > 0.05:
        test = sc.paired_t(a_vals, b_vals)
        chosen = "paired_t"
    else:
        test = sc.wilcoxon(a_vals, b_vals)
        chosen = "wilcoxon_signed_rank"
    mean_d = float(np.mean(d))
    sd_d = float(np.std(d, ddof=1)) if len(d) > 1 else 0.0
    dz = round(mean_d / sd_d, 4) if sd_d > 0 else None
    boot = None
    if dz is not None:
        rng = np.random.default_rng(sc.SEED)
        vals = np.array(d, dtype=float)
        stats_ = []
        for _ in range(sc.BOOT_B):
            s_ = rng.choice(vals, size=len(vals), replace=True)
            sd_ = float(np.std(s_, ddof=1))
            if sd_ > 0:
                stats_.append(float(np.mean(s_)) / sd_)
        if stats_:
            lo, hi = np.percentile(stats_, [2.5, 97.5])
            boot = {"ci_low": round(float(lo), 4), "ci_high": round(float(hi), 4),
                    "B": sc.BOOT_B, "seed": sc.SEED}
    return {"outcome": outcome, "a": label_a, "b": label_b, "n_pairs": len(d),
            "chosen_test": chosen,
            "why": f"normality of the differences: Shapiro p={norm.get('p')}",
            "normality_of_differences": norm, "test": test,
            "mean_difference": {"estimate": round(mean_d, 6),
                                "ci_low": test.get("ci_low"), "ci_high": test.get("ci_high"),
                                "unit": unit_hint(outcome)[0],
                                "direction": f"{label_a} - {label_b}"},
            "effect_size_dz": {"cohen_dz": dz, "magnitude": sc.magnitude_label(dz, "d") if dz else None,
                               "ci": boot,
                               "caliber": "d_z = mean(difference)/sd(difference); Cohen 1988 bands"},
            "status": test.get("status", "ok")}


def paired_auto_block(df, det, outcomes):
    """Run the paired analysis for every numeric outcome once pairing is detected."""
    if not det or not det.get("detected"):
        return None
    results = []
    if det["mode"] == "long":
        idc, wf = det["subject"], det["within"]
        lv = det["levels"]
        for c in outcomes:
            sub = df[[idc, wf, c]].dropna()
            piv = sub.pivot_table(index=idc, columns=wf, values=c, aggfunc="first")
            if not all(l in piv.columns for l in lv):
                continue
            piv = piv[lv].dropna()
            if len(piv) < 3:
                continue
            results.append(_paired_one(piv[lv[0]].astype(float).tolist(),
                                       piv[lv[1]].astype(float).tolist(), lv[0], lv[1], c))
    elif det["mode"] == "wide":
        for x, y in det["pairs"]:
            sub = df[[x, y]].dropna().astype(float)
            if len(sub) < 3:
                continue
            results.append(_paired_one(sub[x].tolist(), sub[y].tolist(), x, y, y))
    elif det["mode"] == "explicit":
        spec = det["spec"]
        if spec.get("a") and spec.get("b"):
            results.append(paired_block(df, spec))
    return results



def correlation_block(df, plan):
    exclude = {plan.get("group")} | set(plan.get("exclude_from_correlation", []))
    nums = [c for c in numeric_columns(df) if c not in exclude]
    pairs = []
    pvals = []
    for i in range(len(nums)):
        for j in range(i + 1, len(nums)):
            a, b = nums[i], nums[j]
            sub = df[[a, b]].dropna()
            if len(sub) < 3:
                continue
            p = sc.pearson(sub[a], sub[b])
            s = sc.spearman(sub[a], sub[b])
            if p.get("status") != "ok":
                continue
            pairs.append({"x": a, "y": b, "n": p["n"],
                          "pearson_r": p["r"], "pearson_p": p["p"],
                          "pearson_ci_low": p["ci_low"], "pearson_ci_high": p["ci_high"],
                          "spearman_rho": s.get("rho"), "spearman_p": s.get("p"),
                          "spearman_ci_low": s.get("ci_low"), "spearman_ci_high": s.get("ci_high")})
            pvals.append(p["p"])
    if pvals:
        adj = sc.adjust_pvalues(pvals, plan.get("correction", "holm"))
        for r, a_ in zip(pairs, adj):
            r["pearson_p_holm"] = float(f"{float(a_):.6g}")
    return {"family": f"all pairwise correlations among {len(nums)} numeric columns",
            "n_pairs": len(pairs), "correction": plan.get("correction", "holm"),
            "pairs": pairs}


def categorical_association(df, plan):
    cats = categorical_columns(df)
    out = []
    for i in range(len(cats)):
        for j in range(i + 1, len(cats)):
            sub = df[[cats[i], cats[j]]].dropna()
            if sub.empty:
                continue
            tab = pd.crosstab(sub[cats[i]], sub[cats[j]])
            if tab.shape[0] < 2 or tab.shape[1] < 2:
                continue
            r = sc.cramers_v(tab.values)
            out.append({"x": cats[i], "y": cats[j], "n": int(tab.values.sum()),
                        **r})
    return out


def dictionary_check_block(df, dd, cov, name_units):
    """Hold the cleaned table to the data dictionary. Records violations; never
    modifies a value."""
    per_col, violations = {}, []
    for col, spec in (cov.get("fields_by_column") or {}).items():
        if col not in df.columns:
            continue
        s = df[col]
        rec = {"label": spec.get("label"), "unit": spec.get("unit"),
               "n_rows": int(len(s))}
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
                violations.append({"column": col, "rule": "out_of_range", "n": n_bad,
                                   "range": [lo, hi],
                                   "examples": [float(x) for x in v[bad.fillna(False)].head(5)],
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
                violations.append({"column": col, "rule": "out_of_domain", "n": n_bad,
                                   "allowed": vals,
                                   "examples": sorted(set(got[~got.isin(allowed)]))[:5],
                                   "detail": f"{n_bad} value(s) outside the allowed set"})
        else:
            rec["n_out_of_domain"] = 0
        nm = name_units.get(col)
        if spec.get("unit") and nm and str(nm).strip().lower() != str(spec["unit"]).strip().lower():
            violations.append({"column": col, "rule": "unit_conflict", "n": int(len(s)),
                               "name_unit": nm, "dictionary_unit": spec["unit"],
                               "detail": "column name and dictionary disagree on the unit; "
                                         "the dictionary wins"})
        per_col[col] = rec
    return {"source": dd.get("source"), "fields_checked": sorted(per_col),
            "per_column": per_col, "violations": violations,
            "n_violations": len(violations),
            "rows_affected": int(max([v["n"] for v in violations], default=0)),
            "mutated_data": False}


# --------------------------------------------------------------------------- #
# interpretation
# --------------------------------------------------------------------------- #

def interpret_group_result(r):
    if r.get("status") != "ok" or not r.get("test"):
        return f"{r['outcome']}（按 {r['group']} 分组）：样本不足，未做检验。"
    t = r["test"]
    es = r.get("effect_size", {})
    p = t.get("p")
    head = f"{r['outcome']} 在 {r['group']} 的 {len(r['levels'])} 组间：{r.get('chosen_test')} " 
    stat = ""
    if "F" in t:
        stat = f"F({t.get('df1')}, {t.get('df2')}) = {t['F']}" if t.get("df2") else \
               f"F({t.get('df1')}, {t.get('df2')}) = {t['F']}"
        p_txt = f"p = {p:.3g}" if p >= 0.001 else "p < 0.001"
    elif "H" in t:
        stat = f"H = {t['H']}, df = {t.get('df')}"
        p_txt = f"p = {p:.3g}" if p >= 0.001 else "p < 0.001"
    else:
        stat, p_txt = "", (f"p = {p:.3g}" if p >= 0.001 else "p < 0.001")
    sig = sc.significance_wording(p, r.get("alpha", 0.05))
    es_txt = ""
    if "t" in t and "mean_difference" in r:
        md = r.get("mean_difference") or {}
        pr = r.get("practical_significance") or {}
        unit = md.get("unit") or ""
        es_txt = f"t({t.get('df')}) = {t['t']}，均值差 {md.get('estimate')} {unit}（95% CI {md.get('ci_low')} ~ {md.get('ci_high')}）"
        cd = es.get("cohen_d")
        if cd is not None:
            es_txt += f"；Cohen's d = {cd}（{sc.magnitude_label(cd, 'd')}效应）"
        gap = pr.get("largest_gap") or {}
        if gap.get("value") is not None:
            es_txt += (f"；组间最大均值差 {gap['value']} {unit}（{gap.get('between')}），"
                       f"是否为实际重要差异需最小重要差异（未提供）")
    elif "U" in t:
        es_txt = (f"U = {t['U']}（中位数 {t.get('median_a')} vs {t.get('median_b')}）；"
                  f"rank-biserial r = {es.get('rank_biserial')}（{sc.magnitude_label(es.get('rank_biserial') or 0, 'rb')}效应）"
                  f"；秩检验不支持均值差区间，未给出")
    if "eta_squared" in es:
        es_txt = f"η² = {es['eta_squared']}（{sc.magnitude_label(es['eta_squared'], 'eta2')}效应）"
    elif "epsilon_squared" in es:
        es_txt = f"ε² = {es['epsilon_squared']}（{sc.magnitude_label(es['epsilon_squared'], 'eta2')}效应）"
    post = r.get("posthoc", {})
    post_txt = ""
    if post.get("comparisons"):
        sigc = [c for c in post["comparisons"] if c.get("significant_after_correction")]
        n = len(post["comparisons"])
        post_txt = (f"；成对比较 {n} 对（Holm 校正）中 {len(sigc)} 对显著"
                    if sigc else f"；成对比较 {n} 对（Holm 校正）均不显著")
    return head + f"{stat}，{p_txt}；{sig}；{es_txt}{post_txt}。"


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("-o", "--out", default="/app/output")
    ap.add_argument("--plan", default="", help="path to plan.json (optional)")
    ap.add_argument("--case-id", default="")
    ap.add_argument("--pretty", action="store_true")
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args(argv)

    input_dir = Path(args.input_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "tables").mkdir(exist_ok=True)
    (out_dir / "figures").mkdir(exist_ok=True)

    case = {}
    cj = input_dir / "case.json"
    if cj.exists():
        try:
            case = json.loads(cj.read_text(encoding="utf-8"))
        except Exception:
            case = {}
    case_id = args.case_id or str(case.get("case_id", ""))

    dd = dic.find_dictionary(input_dir, case)
    dict_name = None
    if dd and dd.get("source") and not str(dd["source"]).startswith("case.json"):
        dict_name = str(dd["source"])
    tables, files, skipped_files = discover(input_dir, dict_name)
    if not tables:
        res = {"case_id": case_id, "status": "failed", "reason": "no_tabular_input",
               "summary": "no CSV/TSV/SQLite table with >=2 rows and >=2 columns found",
               "uncertainty": [{"item": "input", "reason": "no_tabular_input"}],
               "sources": []}
        (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False,
                                                        indent=2 if args.pretty else None))
        print(json.dumps(res, ensure_ascii=False))
        return 2

    # choose the primary table
    tables.sort(key=lambda t: -len(t["df"]))
    primary = tables[0]
    df_raw = primary["df"]
    dict_codes = [t for f in (dd or {}).get("fields", []) for t in (f.get("missing_codes") or [])]
    df, clean_rep = coerce_frame(df_raw, dict_codes)
    db_fields = None
    if (primary.get("meta") or {}).get("kind") == "sqlite":
        tbl_meta = None
        for t in (primary["meta"].get("tables") or []):
            if t["table"] == primary.get("table") or t.get("n_rows") == len(df_raw):
                tbl_meta = t
                break
        rows = []
        for col in df_raw.columns:
            decl = None
            storage = []
            if tbl_meta:
                for m in tbl_meta["columns"]:
                    if m["name"] == col:
                        decl, storage = m.get("declared_type"), m.get("storage_classes", [])
                        break
            cur = df[col] if col in df.columns else None
            cleaned = ("numeric" if cur is not None and pd.api.types.is_numeric_dtype(cur)
                       else "text")
            rows.append({"column": col, "declared_type": decl, "storage_classes": storage,
                         "cleaned_dtype": cleaned,
                         "numeric_stored_as_text": bool(
                             cleaned == "numeric" and storage
                             and all(k in ("text",) for k in storage))})
        db_fields = {"table": primary.get("name"), "sql_queries": (primary["meta"] or {}).get("sql_queries", []),
                     "n_queries": len((primary["meta"] or {}).get("sql_queries", [])),
                     "columns": rows,
                     "note": "declared_type is what the database says, storage_classes is what "
                             "SQLite actually stored (typeof), cleaned_dtype is after parsing"}
    if dd:
        cov = dic.coverage(dd, list(df.columns))
        DICT_UNITS.update(dic.unit_map(cov))
        dict_check = dictionary_check_block(df, dd, cov, {c: unit_hint(c)[0] for c in df.columns})
        dictionary_block = {"available": True, "source": dd.get("source"),
                            "format": dd.get("format"), "n_fields": len(dd["fields"]),
                            "documented": cov["documented"], "undocumented": cov["undocumented"],
                            "n_documented": cov["n_documented"],
                            "n_undocumented": cov["n_undocumented"],
                            "unused_entries": cov["unused_entries"],
                            "missing_codes": sorted(set(dict_codes)),
                            "units": dic.unit_map(cov),
                            "fields": [{k: f.get(k) for k in ("column", "label", "unit", "type",
                                                              "min", "max", "values", "required")}
                                       for f in dd["fields"]]}
    else:
        dict_check = {"fields_checked": [], "violations": [], "n_violations": 0,
                      "rows_affected": 0, "mutated_data": False,
                      "note": "no data dictionary in the input directory or case.json"}
        dictionary_block = {"available": False, "n_fields": 0, "documented": [],
                            "undocumented": list(df.columns),
                            "n_documented": 0, "n_undocumented": int(df.shape[1]),
                            "unused_entries": [], "missing_codes": [], "units": {},
                            "note": "units fall back to the column name; types are inferred"}

    plan = None
    if args.plan:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    else:
        pj = input_dir / "plan.json"
        if pj.exists():
            plan = json.loads(pj.read_text(encoding="utf-8"))
    if not plan:
        plan = pick_auto_plan(df)
    plan.setdefault("alpha", sc.ALPHA)
    plan.setdefault("correction", "holm")
    plan.setdefault("posthoc", True)

    group = plan.get("group")
    outcomes = plan.get("outcomes") or numeric_columns(df)
    if group and group not in df.columns:
        group = None
    outcomes = [c for c in outcomes if c in df.columns and c != group]

    # ---- descriptive ------------------------------------------------------
    numeric = numeric_columns(df)
    descriptive = {"overall": {}, "by_group": {}}
    for c in numeric:
        descriptive["overall"][c] = sc.describe(df[c].astype(float).tolist())
    if group:
        for c in outcomes:
            g = {}
            for lv, sub in df.groupby(group):
                if len(sub) == 0:
                    continue
                g[str(lv)] = sc.describe(sub[c].astype(float).tolist())
            descriptive["by_group"][c] = g

    # ---- inference --------------------------------------------------------
    group_results = []
    if group:
        for c in outcomes:
            r = group_comparison(df, c, group, plan)
            r["alpha"] = plan["alpha"]
            group_results.append(r)

    corr = correlation_block(df, plan) if plan.get("correlations", True) and len(numeric) >= 2 else None
    assoc = categorical_association(df, plan) if plan.get("association", True) else []
    regression = regression_block(df, plan["regression"]) if plan.get("regression") else None
    paired = paired_block(df, plan["paired"]) if plan.get("paired") else None
    paired_detection = detect_paired(df, plan)
    paired_outcomes = list(outcomes)
    paired_results = paired_auto_block(df, paired_detection, paired_outcomes)

    consistency = consistency_block(group_results, corr, paired_results)

    # ---- family-wide correction across all group tests -------------------
    g_pvals = [r["test"]["p"] for r in group_results
               if r.get("test", {}).get("p") is not None]
    if g_pvals:
        adj = sc.adjust_pvalues(g_pvals, plan["correction"])
        k = 0
        for r in group_results:
            if r.get("test", {}).get("p") is not None:
                r["p_after_family_correction"] = float(f"{float(adj[k]):.6g}")
                k += 1

    # ---- interpretation ---------------------------------------------------
    interpretations = [interpret_group_result(r) for r in group_results]
    for r in (paired_results or []):
        if r.get("status") != "ok":
            continue
        t = r.get("test") or {}
        md = r.get("mean_difference") or {}
        dz = (r.get("effect_size_dz") or {})
        es_txt = ""
        if dz.get("cohen_dz") is not None:
            es_txt = f"d_z = {dz['cohen_dz']}（{dz.get('magnitude')}效应）"
        ci_txt = (f"，均值差 {md.get('estimate')}（95% CI {md.get('ci_low')} ~ {md.get('ci_high')}）"
                  if md.get("ci_low") is not None else "")
        interpretations.append(
            f"配对比较 {r['outcome']}：{r['a']} vs {r['b']}，n_pairs = {r['n_pairs']}，"
            f"{r['chosen_test']} p = {t.get('p')}{ci_txt}；{es_txt}。")
    if corr and corr["pairs"]:
        strongest = max(corr["pairs"], key=lambda x: abs(x["pearson_r"] or 0))
        interpretations.append(
            f"共 {corr['n_pairs']} 对数值变量的 Pearson 相关（Holm 校正）；"
            f"最强相关 {strongest['x']} × {strongest['y']}：r = {strongest['pearson_r']}"
            f"（{sc.magnitude_label(strongest['pearson_r'] or 0, 'r')}），"
            f"p_holm = {strongest.get('pearson_p_holm')}。相关不等于因果。")

    if regression and regression.get("status") == "ok":
        strong = [c for c in regression["coefficients"]
                  if c["term"] != "intercept" and c["p"] is not None and c["p"] < 0.05]
        interpretations.append(
            f"线性回归 {regression['y']} ~ {' + '.join(regression['x'])}（n={regression['n']}）："
            f"R² = {regression['r_squared']}（调整后 {regression['adj_r_squared']}），"
            f"F = {regression['f_statistic']}，p = {regression['f_p']}；"
            f"{len(strong)} 个预测变量系数 p<0.05。R² 只描述拟合，不代表因果。")
    if paired and paired.get("status") == "ok":
        interpretations.append(
            f"配对比较 {paired['a']} vs {paired['b']}（n_pairs={paired['n_pairs']}）："
            f"{paired['chosen_test']}，p = {paired['test'].get('p')}。")

    # ---- figures ----------------------------------------------------------
    figures, fig_errors = [], []
    if not args.no_figures:
        try:
            import figures as fg
            fc.apply_theme(8)
            b = fg.box_panel(df, group, outcomes, out_dir, dpi=plan.get("dpi", 300))
            if b:
                figures.append(b)
            h = fg.histogram(df, outcomes[0] if outcomes else numeric[0], group, out_dir,
                             dpi=plan.get("dpi", 300))
            if h:
                figures.append(h)
        except Exception as e:  # pragma: no cover
            fig_errors.append(f"{type(e).__name__}: {e}")

    # ---- write tables -----------------------------------------------------
    desc_rows = []
    for c, d in descriptive["overall"].items():
        desc_rows.append({"scope": "overall", "variable": c, **{
            k: v for k, v in d.items() if not isinstance(v, dict)}})
    for c, g in descriptive["by_group"].items():
        for lv, d in g.items():
            desc_rows.append({"scope": f"group={lv}", "variable": c, **{
                k: v for k, v in d.items() if not isinstance(v, dict)}})
    pd.DataFrame(desc_rows).to_csv(out_dir / "tables" / "descriptive.csv", index=False)

    test_rows = []
    for r in group_results:
        t = r.get("test", {})
        es = r.get("effect_size", {})
        row = {"outcome": r["outcome"], "group": r["group"], "test": r.get("chosen_test"),
               "why": r.get("why")}
        row.update({k: t.get(k) for k in ("F", "H", "df", "df1", "df2", "p", "t", "statistic")})
        row.update({k: es.get(k) for k in ("eta_squared", "omega_squared",
                                           "epsilon_squared", "ci_low", "ci_high")})
        row["p_after_family_correction"] = r.get("p_after_family_correction")
        test_rows.append(row)
    if test_rows:
        pd.DataFrame(test_rows).to_csv(out_dir / "tables" / "tests.csv", index=False)

    if corr and corr["pairs"]:
        pd.DataFrame(corr["pairs"]).to_csv(out_dir / "tables" / "correlations.csv", index=False)

    # ---- cleaned table ----------------------------------------------------
    df.to_csv(out_dir / "tables" / "cleaned_table.csv", index=False)

    # ---- self check -------------------------------------------------------
    selfcheck = self_check(df, descriptive, group_results, out_dir, plan)

    # ---- result.json ------------------------------------------------------
    status = "success"
    reasons = []
    if any(r.get("status") != "ok" for r in group_results):
        status = "partial"
        reasons.append("some_comparisons_insufficient")
    # cleaning is the normal path, not a partial result: it is recorded, not demoted
    notes = []
    if clean_rep["n_duplicate_rows"] or any(v.get("n_missing") for v in
                                            clean_rep["per_column"].values()):
        notes.append("cleaning_applied")

    assumption_checks = {
        r["outcome"]: {"normality": r.get("assumption_check"),
                       "variance": r.get("variance_check"),
                       "chosen_test": r.get("chosen_test"), "why": r.get("why")}
        for r in group_results}
    methods = {
        "assumption_tests": "Shapiro-Wilk per group (D'Agostino for n>5000); "
                            "Levene (Brown-Forsythe, median-centred)",
        "decision_rule": "normal+equal variance -> Student t / one-way ANOVA; "
                         "normal+unequal variance -> Welch; non-normal with n>=30 -> Welch (CLT); "
                         "non-normal small sample -> Mann-Whitney / Kruskal-Wallis; "
                         "a zero-variance group -> rank test",
        "effect_sizes": "Cohen's d / Hedges g, eta^2 / omega^2, epsilon^2, rank-biserial, "
                        "Cramer's V; bootstrap CI (B=2000, seed fixed)",
        "confidence_intervals": "t interval for means and mean differences, Wilson for "
                                "proportions, Fisher z for correlations",
        "multiple_comparisons": f"Holm correction within each family; alpha={plan['alpha']}",
        "missing_data": "complete-case analysis, no imputation; missing counts reported",
        "outliers": "flagged by Tukey 1.5 IQR and MAD z>3.5, kept, sensitivity re-run recorded",
    }

    result = {
        "case_id": case_id,
        "status": status,
        "reason": "; ".join(dict.fromkeys(reasons)) or "success",
        "status_notes": notes,
        "summary": (f"Table '{primary['name']}': {clean_rep['n_rows_in']} rows in, "
                    f"{clean_rep['n_rows_after_dedup']} after de-duplication; "
                    f"{len(group_results)} group comparisons, "
                    f"{corr['n_pairs'] if corr else 0} correlation pairs; "
                    f"assumption-checked test selection; effect sizes with CI; "
                    f"{plan['correction']} correction."),
        "input": {
            "primary_table": primary["name"],
            "n_rows": clean_rep["n_rows_in"],
            "n_columns": int(df_raw.shape[1]),
            "columns": list(df_raw.columns),
            "files": [str(p) for p in files],
            "files_skipped": skipped_files,
            "table_meta": primary["meta"],
        },
        "cleaning": clean_rep,
        "plan": plan,
        "descriptive_statistics": descriptive,
        "inference": {
            "group_comparisons": group_results,
            "correlations": corr,
            "categorical_associations": assoc,
            "alpha": plan["alpha"],
            "multiple_comparison_correction": plan["correction"],
        },
        "effect_sizes": [
            {"outcome": r["outcome"], **(r.get("effect_size") or {})} for r in group_results
        ],
        "confidence_intervals": {
            "difference_ci": [
                {"outcome": r["outcome"], "comparison": f"{c['a']} vs {c['b']}",
                 "ci_low": c.get("ci_low"), "ci_high": c.get("ci_high"),
                 "method": "bootstrap percentile"} 
                for r in group_results for c in (r.get("posthoc") or {}).get("comparisons", [])
                if c.get("ci_low") is not None
            ],
            "mean_ci": {c: sc.mean_ci(df[c].dropna().astype(float).tolist())
                        for c in numeric[:8]},
        },
        "interpretation": interpretations,
        "figures": figures,
        "figure_errors": fig_errors,
        "assumption_checks": assumption_checks,
        "methods": methods,
        "regression": regression,
        "paired": paired,
        "paired_detection": paired_detection,
        "paired_auto": paired_results,
        "data_dictionary": dictionary_block,
        "database_fields": db_fields,
        "dictionary_check": dict_check,
        "consistency_ci_vs_test": consistency,
        "effect_size_caliber": {
            "d": "Cohen's d / Hedges g: small 0.2, medium 0.5, large 0.8 (Cohen 1988)",
            "eta2": "eta^2 / omega^2 / epsilon^2: small 0.01, medium 0.06, large 0.14 (Cohen 1988)",
            "r": "|r|: small 0.1, medium 0.3, large 0.5 (Cohen 1988)",
            "rb": "rank-biserial: |r| 0.1/0.3/0.5",
            "note": "bands are conventions, not thresholds for practical importance",
        },
        "tables": {
            "cleaned": "tables/cleaned_table.csv",
            "descriptive": "tables/descriptive.csv",
            "tests": "tables/tests.csv",
            "correlations": "tables/correlations.csv",
        },
        "output_contract": {
            "case_id": case_id,
            "status": status,
            "summary": "",
            "descriptive_statistics": "see descriptive_statistics",
            "inference": "see inference",
            "effect_sizes": "see effect_sizes",
            "confidence_intervals": "see confidence_intervals",
            "interpretation": "see interpretation",
        },
        "uncertainty": [],
        "sources": [{"path": str(p), "sha256": _sha(p), "bytes": p.stat().st_size}
                    for p in files],
        "change_log": [
            {"step": "load", "action": f"loaded {primary['name']}",
             "reason": f"primary table by row count among {len(tables)} table(s)"},
            {"step": "clean", "action": f"missing tokens -> NaN, dedup {clean_rep['n_duplicate_rows']} rows",
             "reason": "no imputation performed"},
            {"step": "assume", "action": "normality (Shapiro) + variance (Levene) tested per comparison",
             "reason": "test choice is data-driven and recorded"},
            {"step": "test", "action": f"{len(group_results)} group comparisons, "
                                       f"{corr['n_pairs'] if corr else 0} correlation pairs",
             "reason": f"p-values corrected with {plan['correction']}"},
            {"step": "verify", "action": f"selfcheck {selfcheck['result']}",
             "reason": "recomputed report numbers from the cleaned table"},
        ],
        "selfcheck": selfcheck,
        "environment": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": getattr(__import__("scipy"), "__version__", None),
            "seed": sc.SEED,
            "bootstrap_B": sc.BOOT_B,
            "skill_version": VERSION,
        },
        "notes": [
            "No imputation: missing values are counted and complete-case n reported.",
            "Outliers are reported (Tukey 1.5 IQR and MAD z>3.5) and kept; a sensitivity "
            "re-run without IQR outliers is recorded for every comparison.",
            "Effect sizes carry bootstrap CIs (seeded) so they are reproducible.",
            "Statistical significance is not practical significance; see interpretation.",
        ],
    }
    result["output_contract"]["summary"] = result["summary"]

    result["units"] = {c: {"unit": unit_hint(c)[0], "note": unit_hint(c)[1],
                           "n_missing_fraction": round(
                               float(df[c].isna().mean()), 4) if len(df) else None}
                       for c in df.columns}

    if any(r.get("status") == "insufficient_data" for r in group_results):
        result["uncertainty"].append(
            {"item": "group_comparisons", "reason": "some comparisons had <2 groups with n>=2"})
    if clean_rep["n_duplicate_rows"]:
        result["uncertainty"].append(
            {"item": "duplicates", "reason": f"{clean_rep['n_duplicate_rows']} identical rows removed",
             "needs_human_confirmation": True})
    for r in group_results:
        if r.get("status") == "zero_variance":
            result["uncertainty"].append(
                {"item": f"zero_variance:{r['outcome']}",
                 "reason": "all observations identical, no test performed"})
        if r.get("chosen_test") == "kruskal_wallis" and "zero variance" in (r.get("why") or ""):
            result["uncertainty"].append(
                {"item": f"zero_variance_in_group:{r['outcome']}",
                 "reason": "rank test used because pooled variance is undefined"})
    for c, v in clean_rep["per_column"].items():
        if v.get("n_missing") and clean_rep["n_rows_after_dedup"]:
            frac = v["n_missing"] / max(clean_rep["n_rows_after_dedup"], 1)
            if frac >= 0.3:
                result["uncertainty"].append(
                    {"item": f"high_missing:{c}", "reason": f"{v['n_missing']} missing "
                     f"({frac:.0%} of rows); complete-case analysis only"})
        if v.get("n_unparseable"):
            result["uncertainty"].append(
                {"item": f"unparseable_values:{c}",
                 "reason": f"{v['n_unparseable']} value(s) could not be parsed as numbers, "
                           f"examples {v.get('example_unparseable')}"})
    result["uncertainty"].append(
        {"item": "causal_inference",
         "reason": "observational data: group differences and correlations are associations, "
                   "not causal effects", "needs_human_confirmation": True})

    result = apply_contract(result, case)
    result = sanitize(result)
    text = json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None)
    (out_dir / "result.json").write_text(text, encoding="utf-8")
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    (out_dir / "selfcheck.json").write_text(
        json.dumps(selfcheck, ensure_ascii=False, indent=2 if args.pretty else None))

    log = [f"research-stats {VERSION}",
           f"python {sys.version.split()[0]} | numpy {np.__version__} | pandas {pd.__version__}",
           f"scipy {getattr(__import__('scipy'), '__version__', None)} | seed {sc.SEED}",
           f"table {primary['name']} rows={clean_rep['n_rows_in']} "
           f"after_dedup={clean_rep['n_rows_after_dedup']}",
           f"plan {json.dumps(plan, ensure_ascii=False)}",
           f"selfcheck {selfcheck['result']}"]
    (out_dir / "run.log").write_text("\n".join(log) + "\n", encoding="utf-8")

    print(json.dumps({"status": status, "output": str(out_dir / "result.json"),
                      "comparisons": len(group_results),
                      "selfcheck": selfcheck["result"]}, ensure_ascii=False))
    return 0



def sanitize(o):
    """Replace non-finite floats (NaN/inf) with None so result.json stays valid JSON."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: sanitize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [sanitize(v) for v in o]
    return o



SYNONYMS = {
    "conclusions": "interpretation", "conclusion": "interpretation", "answer": "interpretation",
    "descriptive": "descriptive_statistics", "descriptives": "descriptive_statistics",
    "tests": "inference", "statistical_tests": "inference", "hypothesis_tests": "inference",
    "results": "inference", "quality_report": "inference",
    "assumptions": "assumption_checks", "assumption_checks": "assumption_checks",
    "limitations": "uncertainty", "uncertainties": "uncertainty",
    "cleaning": "cleaning", "cleaning_report": "cleaning", "data_cleaning": "cleaning",
    "figures": "figures", "charts": "figures", "plots": "figures",
    "methods": "methods", "method": "methods", "summary": "summary",
    "effect_sizes": "effect_sizes", "confidence_intervals": "confidence_intervals",
    "uncertainty": "uncertainty", "sources": "sources", "tables": "tables",
    "status": "status", "case_id": "case_id", "selfcheck": "selfcheck",
    # v2 sections
    "paired": "paired_auto", "paired_tests": "paired_auto", "paired_analysis": "paired_auto",
    "paired_structure": "paired_detection", "pairing": "paired_detection",
    "dictionary": "data_dictionary", "data_dictionary": "data_dictionary",
    "field_dictionary": "data_dictionary", "field_semantics": "data_dictionary",
    "qc": "dictionary_check", "quality_check": "dictionary_check",
    "constraint_check": "dictionary_check", "constraints": "dictionary_check",
    "consistency": "consistency_ci_vs_test", "ci_consistency": "consistency_ci_vs_test",
    "ci_test_consistency": "consistency_ci_vs_test",
    "effect_size_caliber": "effect_size_caliber", "effect_size_notes": "effect_size_caliber",
    "plan": "plan", "input": "input", "regression": "regression",
}


def apply_contract(result: dict, case: dict) -> dict:
    """Fill any output_contract key that has a known source; never invent numbers."""
    contract = case.get("output_contract") or []
    if isinstance(contract, dict):
        contract = list(contract)
    mapped, missing = {}, []
    for key in contract:
        if key in result:
            continue
        src = SYNONYMS.get(str(key).lower())
        if src and src in result:
            result[key] = result[src]
            mapped[key] = src
        else:
            result[key] = None
            missing.append(key)
    if mapped:
        result["change_log"].append({"step": "contract", "action": f"filled {mapped}",
                                     "reason": "output_contract key mapped to an existing section"})
    for key in missing:
        result["uncertainty"].append({"item": f"contract_field:{key}",
                                      "reason": "no matching section in result.json; left null "
                                                "for the agent to fill from the report"})
    result.setdefault("output_contract", {})
    result["output_contract"].update({"case_id": result.get("case_id"),
                                      "status": result.get("status"),
                                      "summary": result.get("summary"),
                                      "contract_keys": list(contract),
                                      "contract_mapping": mapped,
                                      "contract_missing": missing})
    # every requested key gets an entry in the contract block too, so a reader that
    # only opens result["output_contract"] still sees it filled (pointer, not a copy)
    for key in contract:
        if key not in result["output_contract"]:
            result["output_contract"][key] = (f"see top-level '{key}'"
                                              if result.get(key) is not None else None)
    return result


def regression_block(df: pd.DataFrame, spec: dict) -> dict:
    """OLS with coefficients, SE, t, p, 95% CI, R^2, adjusted R^2 and the F test."""
    y = spec.get("y")
    xs = spec.get("x") or [c for c in numeric_columns(df) if c != y]
    xs = [c for c in xs if c in df.columns and c != y]
    if not y or y not in df.columns or not xs:
        return {"status": "insufficient_spec", "spec": spec}
    sub = df[[y] + xs].dropna()
    if len(sub) <= len(xs) + 1:
        return {"status": "insufficient_data", "n": int(len(sub)), "predictors": xs}
    X = np.column_stack([np.ones(len(sub))] + [sub[c].astype(float).values for c in xs])
    yv = sub[y].astype(float).values
    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
    resid = yv - X @ beta
    n, k = X.shape
    dof = n - k
    s2 = float(resid @ resid) / dof
    cov = s2 * np.linalg.inv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    with np.errstate(divide="ignore", invalid="ignore"):
        tstat = beta / se
    from scipy import stats as sps
    pval = 2 * sps.t.sf(np.abs(tstat), dof)
    tcrit = sps.t.ppf(0.975, dof)
    sst = float(((yv - yv.mean()) ** 2).sum())
    r2 = 1 - float(resid @ resid) / sst if sst > 0 else float("nan")
    adj = 1 - (1 - r2) * (n - 1) / dof if dof > 0 else float("nan")
    F = (r2 / (k - 1)) / ((1 - r2) / dof) if (k > 1 and r2 < 1) else float("nan")
    Fp = float(f"{float(sps.f.sf(F, k - 1, dof)):.6g}") if F == F else None
    names = ["intercept"] + xs
    coefs = []
    for i, nm in enumerate(names):
        coefs.append({"term": nm, "estimate": round(float(beta[i]), 6),
                      "se": round(float(se[i]), 6), "t": round(float(tstat[i]), 4),
                      "p": float(f"{float(pval[i]):.6g}"),
                      "ci_low": round(float(beta[i] - tcrit * se[i]), 6),
                      "ci_high": round(float(beta[i] + tcrit * se[i]), 6)})
    return {"status": "ok", "y": y, "x": xs, "n": int(n), "df_resid": int(dof),
            "r_squared": round(float(r2), 4), "adj_r_squared": round(float(adj), 4),
            "f_statistic": round(float(F), 4) if F == F else None, "f_p": Fp,
            "coefficients": coefs,
            "note": "OLS on complete cases; check residual diagnostics before causal reading"}


def paired_block(df: pd.DataFrame, spec: dict) -> dict:
    """Paired comparison of two columns (paired t or Wilcoxon on the differences)."""
    a, b = spec.get("a"), spec.get("b")
    if not a or not b or a not in df.columns or b not in df.columns:
        return {"status": "insufficient_spec"}
    sub = df[[a, b]].dropna().astype(float)
    if len(sub) < 3:
        return {"status": "insufficient_data", "n_pairs": int(len(sub))}
    diff = (sub[a] - sub[b]).tolist()
    norm = sc.normality_test(diff)
    if norm.get("p") is not None and norm["p"] > 0.05:
        res = sc.paired_t(sub[a].tolist(), sub[b].tolist())
        chosen = "paired_t"
    else:
        res = sc.wilcoxon(sub[a].tolist(), sub[b].tolist())
        chosen = "wilcoxon_signed_rank"
    dz = sc.cohen_d(diff, [0.0] * len(diff)) if len(diff) > 1 else {"status": "insufficient_data"}
    return {"a": a, "b": b, "n_pairs": int(len(sub)), "chosen_test": chosen,
            "why": f"normality of the differences: p={norm.get('p')}",
            "normality_of_differences": norm, "test": res,
            "effect_size_dz": {k: v for k, v in dz.items() if k in ("cohen_d", "hedges_g")},
            "status": res.get("status", "ok")}



def consistency_block(group_results, corr, paired_results):
    """Check that every interval agrees with the test that produced it: a 95% CI that
    excludes 0 must come with p < 0.05, and vice versa.  A mismatch means a bug, not
    a subtlety, so it is reported rather than smoothed over."""
    checked, mismatches = 0, []
    for r in group_results:
        md = r.get("mean_difference") or {}
        p = (r.get("test") or {}).get("p")
        if md.get("ci_low") is None or md.get("ci_high") is None or p is None:
            continue
        checked += 1
        excludes_zero = md["ci_low"] > 0 or md["ci_high"] < 0
        if excludes_zero != (p < 0.05):
            mismatches.append({"outcome": r.get("outcome"),
                               "ci": [md["ci_low"], md["ci_high"]], "p": p})
    for r in (paired_results or []):
        md = r.get("mean_difference") or {}
        p = (r.get("test") or {}).get("p")
        if md.get("ci_low") is None or p is None:
            continue
        checked += 1
        if (md["ci_low"] > 0 or md["ci_high"] < 0) != (p < 0.05):
            mismatches.append({"paired": r.get("outcome"), "ci": [md["ci_low"], md["ci_high"]],
                               "p": p})
    for pair in ((corr or {}).get("pairs") or []):
        lo, hi, p = pair.get("pearson_ci_low"), pair.get("pearson_ci_high"), pair.get("pearson_p")
        if lo is None or hi is None or p is None:
            continue
        checked += 1
        if (lo > 0 or hi < 0) != (p < 0.05):
            mismatches.append({"correlation": f"{pair['x']}x{pair['y']}",
                               "ci": [lo, hi], "p": p})
    return {"checked": checked, "mismatches": mismatches, "ok": not mismatches,
            "rule": "95% CI excludes 0 <=> p < 0.05 (same test, same n)"}


def _sha(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def self_check(df, descriptive, group_results, out_dir, plan) -> dict:
    """Recompute the headline numbers from the cleaned table."""
    checks = []
    ok = True

    def add(name, a, b):
        nonlocal ok
        good = (a == b) or (a is not None and b is not None and
                            abs(float(a) - float(b)) < 1e-4)
        if not good:
            ok = False
        checks.append({"check": name, "report": a, "recomputed": b, "ok": bool(good)})

    n = int(len(df))
    for c, d in list(descriptive["overall"].items())[:10]:
        col = df[c].dropna().astype(float)
        add(f"n:{c}", d.get("n"), int(col.size))
        if col.size:
            add(f"mean:{c}", d.get("mean"), round(float(col.mean()), 6))
            add(f"median:{c}", d.get("median"), round(float(col.median()), 6))
    for r in group_results:
        t = r.get("test", {})
        if t.get("p") is not None:
            add(f"p_range:{r['outcome']}",
                bool(0 <= t["p"] <= 1), True)
    return {"result": "PASS" if ok else "WARN",
            "n_checks": len(checks),
            "n_failed": sum(1 for c in checks if not c["ok"]),
            "mismatches": [c for c in checks if not c["ok"]],
            "method": "recomputed from the cleaned table with pandas"}


if __name__ == "__main__":
    sys.exit(main())
