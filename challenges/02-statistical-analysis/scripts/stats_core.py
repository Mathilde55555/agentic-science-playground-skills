#!/usr/bin/env python3
"""Core statistics for the research-stats Skill.

Deterministic, seeded, every function returns plain dicts so results can be
dumped to JSON and re-checked.  Uses numpy/scipy when available (the
scientific-python tool provides them) and degrades with explicit
``insufficient_data`` / ``unavailable`` records instead of guessing.

Conventions
-----------
* All p-values are two-sided unless stated.
* Normality: Shapiro-Wilk for 3 <= n <= 5000, D'Agostino otherwise.
* Variance homogeneity: Levene (Brown-Forsythe, center=median).
* Effect sizes always carry a CI obtained by a seeded percentile bootstrap
  (B=2000, seed=20240101) so the CI is reproducible.
"""
from __future__ import annotations

import math
import random
from typing import Any, Sequence

try:
    import numpy as np
    from scipy import stats as sps
    HAS_SCIPY = True
except Exception:  # pragma: no cover
    np = None
    sps = None
    HAS_SCIPY = False

ALPHA = 0.05
SEED = 20240101
BOOT_B = 2000

def _pf(x):
    """Format a p-value with 6 significant digits (keeps tiny p non-zero)."""
    try:
        return float(f"{float(x):.6g}")
    except Exception:
        return x


SEVERITY = {"ok": 0, "info": 1, "warn": 2, "fail": 3}


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _arr(x):
    if not HAS_SCIPY:
        raise RuntimeError("numpy/scipy not available")
    return np.asarray([float(v) for v in x if v is not None and v == v], dtype=float)


def _finite(x):
    return [float(v) for v in x if v is not None and v == v and math.isfinite(float(v))]


def quantile(sorted_x: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (numpy default, 'linear')."""
    n = len(sorted_x)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_x[0]
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_x[lo] * (1 - frac) + sorted_x[hi] * frac


def _mean(x):
    return sum(x) / len(x) if x else float("nan")


def _sd(x):
    n = len(x)
    if n < 2:
        return float("nan")
    m = _mean(x)
    return math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1))


def _skew(x):
    n = len(x)
    if n < 3:
        return float("nan")
    m = _mean(x)
    s = _sd(x)
    if s == 0:
        return 0.0
    m3 = sum((v - m) ** 3 for v in x) / n
    return m3 / (s ** 3)


def _kurt(x):
    """Excess kurtosis (0 = normal)."""
    n = len(x)
    if n < 4:
        return float("nan")
    m = _mean(x)
    s = _sd(x)
    if s == 0:
        return 0.0
    m4 = sum((v - m) ** 4 for v in x) / n
    return m4 / (s ** 4) - 3.0


# --------------------------------------------------------------------------- #
# descriptive statistics
# --------------------------------------------------------------------------- #

def describe(x: Sequence[float], with_outliers: bool = True) -> dict:
    """Descriptive statistics with an explicit sample-size / missing record."""
    vals = _finite(x)
    n_raw = len(x)
    n = len(vals)
    out: dict[str, Any] = {
        "n_raw": n_raw,
        "n_missing": n_raw - n,
        "n": n,
    }
    if n == 0:
        out["status"] = "insufficient_data"
        return out
    s = sorted(vals)
    mean = _mean(vals)
    sd = _sd(vals)
    out.update({
        "mean": round(mean, 6),
        "sd": round(sd, 6) if n > 1 else None,
        "se": round(sd / math.sqrt(n), 6) if n > 1 else None,
        "cv": round(sd / mean, 6) if (n > 1 and mean != 0) else None,
        "min": s[0],
        "max": s[-1],
        "median": quantile(s, 0.5),
        "q1": quantile(s, 0.25),
        "q3": quantile(s, 0.75),
        "iqr": round(quantile(s, 0.75) - quantile(s, 0.25), 6),
        "skew": None if math.isnan(_skew(vals)) else round(_skew(vals), 4),
        "kurtosis_excess": None if math.isnan(_kurt(vals)) else round(_kurt(vals), 4),
        "status": "ok" if n >= 2 else "insufficient_for_dispersion",
    })
    if with_outliers:
        out["outliers"] = outlier_summary(vals)
    return out


def outlier_summary(vals: Sequence[float]) -> dict:
    """IQR (Tukey 1.5) and modified-z (MAD, |z|>3.5) outliers.

    Outliers are REPORTED, not removed by default: the caller decides and
    records the decision.  This function never alters the data.
    """
    s = sorted(vals)
    n = len(s)
    if n < 4:
        return {"n": n, "iqr_outliers": [], "mad_outliers": [], "status": "insufficient_data"}
    q1, q3 = quantile(s, 0.25), quantile(s, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    iqr_out = [v for v in vals if v < lo or v > hi]
    med = quantile(s, 0.5)
    mad = quantile(sorted(abs(v - med) for v in vals), 0.5)
    if mad == 0:
        mad_z = []
    else:
        mad_z = [v for v in vals if abs(0.6745 * (v - med) / mad) > 3.5]
    return {
        "n": n,
        "iqr_bounds": [round(lo, 6), round(hi, 6)],
        "iqr_outliers": [round(v, 6) for v in iqr_out],
        "n_iqr_outliers": len(iqr_out),
        "mad_outliers": [round(v, 6) for v in mad_z],
        "n_mad_outliers": len(mad_z),
        "rule": "Tukey 1.5*IQR and modified z-score (MAD) > 3.5; reported, not removed",
    }


# --------------------------------------------------------------------------- #
# assumption checks
# --------------------------------------------------------------------------- #

def normality_test(x: Sequence[float]) -> dict:
    vals = _finite(x)
    n = len(vals)
    if n < 3:
        return {"test": None, "p": None, "n": n, "status": "insufficient_data"}
    if not HAS_SCIPY:
        return {"test": None, "p": None, "n": n, "status": "unavailable"}
    if n <= 5000:
        try:
            w, p = sps.shapiro(vals)
            return {"test": "shapiro_wilk", "statistic": round(float(w), 6),
                    "p": _pf(p), "n": n, "status": "ok"}
        except Exception as e:  # pragma: no cover
            return {"test": "shapiro_wilk", "p": None, "n": n, "status": f"error:{e}"}
    stat, p = sps.normaltest(vals)
    return {"test": "dagostino_pearson", "statistic": round(float(stat), 6),
            "p": _pf(p), "n": n, "status": "ok"}


def levene_test(*groups) -> dict:
    gs = [_finite(g) for g in groups if len(_finite(g)) >= 2]
    if len(gs) < 2 or not HAS_SCIPY:
        return {"test": "levene", "p": None, "status": "insufficient_data"}
    stat, p = sps.levene(*gs, center="median")
    return {"test": "levene_brown_forsythe", "statistic": round(float(stat), 6),
            "p": _pf(p), "status": "ok",
            "groups": [len(g) for g in gs]}


# --------------------------------------------------------------------------- #
# effect sizes with bootstrap CIs
# --------------------------------------------------------------------------- #

def _boot_ci(stat_fn, samples, b=BOOT_B, seed=SEED):
    """Percentile bootstrap CI over per-group sample arrays."""
    rng = random.Random(seed)
    vals = []
    for _ in range(b):
        res = []
        for s in samples:
            res.append([s[rng.randrange(len(s))] for _ in range(len(s))])
        v = stat_fn(res)
        if v is not None and v == v:
            vals.append(v)
    if len(vals) < 50:
        return None, None
    vals.sort()
    return round(quantile(vals, 0.025), 6), round(quantile(vals, 0.975), 6)


def cohen_d(a, b) -> dict:
    """Standardized mean difference (a - b), pooled SD; Hedges g corrected."""
    a, b = _finite(a), _finite(b)
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return {"status": "insufficient_data", "n_a": na, "n_b": nb}
    ma, mb = _mean(a), _mean(b)
    va, vb = _sd(a) ** 2, _sd(b) ** 2
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    if sp == 0:
        return {"status": "zero_pooled_sd", "n_a": na, "n_b": nb}
    d = (ma - mb) / sp
    j = 1 - 3 / (4 * (na + nb) - 9)  # Hedges correction
    g = d * j
    lo, hi = _boot_ci(lambda s: (sum(s[0]) / len(s[0]) - sum(s[1]) / len(s[1])) /
                      math.sqrt(((len(s[0]) - 1) * _sd(s[0]) ** 2 +
                                 (len(s[1]) - 1) * _sd(s[1]) ** 2) /
                                (len(s[0]) + len(s[1]) - 2))
                      if _sd(s[0]) * _sd(s[1]) > 0 else None, [a, b])
    return {
        "cohen_d": round(d, 4), "hedges_g": round(g, 4),
        "ci_low": lo, "ci_high": hi, "ci_method": "bootstrap percentile (B=2000)",
        "direction": "a-b", "n_a": na, "n_b": nb, "status": "ok",
    }


def rank_biserial(a, b) -> dict:
    """Rank-biserial correlation for Mann-Whitney (a vs b)."""
    a, b = _finite(a), _finite(b)
    if not a or not b or not HAS_SCIPY:
        return {"status": "insufficient_data"}
    u = sps.mannwhitneyu(a, b, alternative="two-sided").statistic
    rb = 2 * u / (len(a) * len(b)) - 1
    return {"rank_biserial": round(float(rb), 4),
            "direction": "positive means a tends to be larger", "status": "ok"}


def eta_squared(groups) -> dict:
    """eta^2 and omega^2 for a one-way layout, with bootstrap CI for eta^2."""
    gs = [_finite(g) for g in groups if len(_finite(g)) >= 2]
    if len(gs) < 2 or not HAS_SCIPY:
        return {"status": "insufficient_data"}
    allv = [v for g in gs for v in g]
    grand = _mean(allv)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in gs)
    ssw = sum(sum((v - _mean(g)) ** 2 for v in g) for g in gs)
    sst = ssb + ssw
    if sst == 0:
        return {"status": "zero_variance"}
    eta2 = ssb / sst
    k = len(gs)
    n = len(allv)
    omega2 = max(0.0, (ssb - (k - 1) * (ssw / (n - k))) / (sst + ssw / (n - k)))
    lo, hi = _boot_ci(
        lambda s: _eta_of(s), gs)
    return {"eta_squared": round(eta2, 4), "omega_squared": round(omega2, 4),
            "ci_low": lo, "ci_high": hi, "ci_method": "bootstrap percentile (B=2000)",
            "status": "ok"}


def _eta_of(samples):
    allv = [v for s in samples for v in s]
    if not allv:
        return None
    grand = sum(allv) / len(allv)
    ssb = sum(len(s) * (sum(s) / len(s) - grand) ** 2 for s in samples)
    ssw = 0.0
    for s in samples:
        m = sum(s) / len(s)
        ssw += sum((v - m) ** 2 for v in s)
    sst = ssb + ssw
    return ssb / sst if sst > 0 else None


def epsilon_squared_kw(groups, H: float) -> dict:
    """epsilon^2 for Kruskal-Wallis: (H - k + 1) / (n - k)."""
    gs = [_finite(g) for g in groups]
    n = sum(len(g) for g in gs)
    k = len(gs)
    if n <= k:
        return {"status": "insufficient_data"}
    eps = max(0.0, (H - k + 1) / (n - k))
    return {"epsilon_squared": round(eps, 4),
            "note": "effect size for Kruskal-Wallis; CI not distribution-free",
            "status": "ok"}


def cramers_v(table) -> dict:
    """Cramer's V for an r x c contingency table (bias-corrected variant)."""
    if not HAS_SCIPY:
        return {"status": "unavailable"}
    t = np.asarray(table, dtype=float)
    chi2, p, dof, _ = sps.chi2_contingency(t, correction=False)
    n = t.sum()
    r, c = t.shape
    v = math.sqrt(chi2 / (n * (min(r, c) - 1))) if n > 0 and min(r, c) > 1 else float("nan")
    # bias-corrected Cramer's V (Bergsma)
    phi2 = chi2 / n
    phi2c = max(0.0, phi2 - (r - 1) * (c - 1) / (n - 1)) if n > 1 else phi2
    vc = math.sqrt(phi2c / (min(r - 1, c - 1))) if min(r - 1, c - 1) > 0 else float("nan")
    return {"chi2": round(float(chi2), 4), "dof": int(dof), "p": _pf(p),
            "cramers_v": round(v, 4), "cramers_v_bias_corrected": round(vc, 4),
            "n": int(n), "status": "ok"}


# --------------------------------------------------------------------------- #
# inference: two groups / k groups / correlation / proportions
# --------------------------------------------------------------------------- #

def welch_ttest(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    if len(a) < 2 or len(b) < 2:
        return {"test": "welch_t", "status": "insufficient_data"}
    va, vb = _sd(a) ** 2, _sd(b) ** 2
    na, nb = len(a), len(b)
    se2 = va / na + vb / nb
    if se2 == 0:
        return {"test": "welch_t", "status": "zero_variance"}
    t = (_mean(a) - _mean(b)) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * sps.t.sf(abs(t), df)
    tcrit = sps.t.ppf(0.975, df)
    diff = _mean(a) - _mean(b)
    return {
        "test": "welch_t", "t": round(float(t), 4), "df": round(float(df), 2),
        "p": _pf(p), "mean_diff": round(diff, 6),
        "ci_low": round(diff - tcrit * math.sqrt(se2), 6),
        "ci_high": round(diff + tcrit * math.sqrt(se2), 6),
        "ci_level": 0.95, "status": "ok",
    }


def student_ttest(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    if len(a) < 2 or len(b) < 2:
        return {"test": "student_t", "status": "insufficient_data"}
    na, nb = len(a), len(b)
    sp2 = ((na - 1) * _sd(a) ** 2 + (nb - 1) * _sd(b) ** 2) / (na + nb - 2)
    if sp2 == 0:
        return {"test": "student_t", "status": "zero_variance"}
    se = math.sqrt(sp2 * (1 / na + 1 / nb))
    t = (_mean(a) - _mean(b)) / se
    df = na + nb - 2
    p = 2 * sps.t.sf(abs(t), df)
    tcrit = sps.t.ppf(0.975, df)
    diff = _mean(a) - _mean(b)
    return {"test": "student_t", "t": round(float(t), 4), "df": int(df),
            "p": _pf(p), "mean_diff": round(diff, 6),
            "ci_low": round(diff - tcrit * se, 6), "ci_high": round(diff + tcrit * se, 6),
            "ci_level": 0.95, "status": "ok"}


def mannwhitney(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    if len(a) < 1 or len(b) < 1:
        return {"test": "mann_whitney_u", "status": "insufficient_data"}
    u, p = sps.mannwhitneyu(a, b, alternative="two-sided")
    return {"test": "mann_whitney_u", "U": round(float(u), 4), "p": _pf(p),
            "n_a": len(a), "n_b": len(b),
            "median_a": round(quantile(sorted(a), .5), 6),
            "median_b": round(quantile(sorted(b), .5), 6), "status": "ok"}


def anova_oneway(groups) -> dict:
    gs = [_finite(g) for g in groups]
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        return {"test": "oneway_anova", "status": "insufficient_data"}
    if not HAS_SCIPY:
        return {"test": "oneway_anova", "status": "unavailable"}
    f, p = sps.f_oneway(*gs)
    k, n = len(gs), sum(len(g) for g in gs)
    return {"test": "oneway_anova", "F": round(float(f), 4),
            "df1": k - 1, "df2": n - k, "p": _pf(p), "status": "ok"}


def welch_anova(groups) -> dict:
    gs = [_finite(g) for g in groups]
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        return {"test": "welch_anova", "status": "insufficient_data"}
    k = len(gs)
    n = sum(len(g) for g in gs)
    means = np.array([_mean(g) for g in gs])
    vars_ = np.array([_sd(g) ** 2 for g in gs])
    ns = np.array([len(g) for g in gs])
    w = ns / vars_
    num = np.sum(w * (means - np.sum(w * means) / np.sum(w)) ** 2) / (k - 1)
    lam = (3 * np.sum((1 - w / np.sum(w)) ** 2 / (ns - 1))) / (k ** 2 - 1)
    denom = 1 + 2 * (k - 2) / 3 * lam
    F = float(num / denom)
    df1, df2 = k - 1, float(1 / lam)
    p = float(sps.f.sf(F, df1, df2))
    return {"test": "welch_anova", "F": round(F, 4), "df1": df1,
            "df2": round(df2, 2), "p": round(p, 6), "status": "ok"}


def kruskal(groups) -> dict:
    gs = [_finite(g) for g in groups]
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        return {"test": "kruskal_wallis", "status": "insufficient_data"}
    h, p = sps.kruskal(*gs)
    n = sum(len(g) for g in gs)
    return {"test": "kruskal_wallis", "H": round(float(h), 4),
            "df": len(gs) - 1, "p": _pf(p), "n": n, "status": "ok"}


def paired_t(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    n = min(len(a), len(b))
    if n < 2:
        return {"test": "paired_t", "status": "insufficient_data"}
    d = [a[i] - b[i] for i in range(n)]
    t, p = sps.ttest_rel(a[:n], b[:n])
    m = _mean(d)
    se = _sd(d) / math.sqrt(n)
    tc = sps.t.ppf(0.975, n - 1)
    return {"test": "paired_t", "t": round(float(t), 4), "df": n - 1,
            "p": _pf(p), "mean_diff": round(m, 6),
            "ci_low": round(m - tc * se, 6), "ci_high": round(m + tc * se, 6),
            "n_pairs": n, "status": "ok"}


def wilcoxon(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    n = min(len(a), len(b))
    if n < 2:
        return {"test": "wilcoxon_signed_rank", "status": "insufficient_data"}
    try:
        s, p = sps.wilcoxon(a[:n], b[:n])
        return {"test": "wilcoxon_signed_rank", "statistic": round(float(s), 4),
                "p": _pf(p), "n_pairs": n, "status": "ok"}
    except Exception as e:
        return {"test": "wilcoxon_signed_rank", "status": f"error:{e}"}


def pearson(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    n = min(len(a), len(b))
    if n < 3:
        return {"test": "pearson", "status": "insufficient_data"}
    if _sd(a[:n]) == 0 or _sd(b[:n]) == 0:
        return {"test": "pearson", "status": "zero_variance"}
    r, p = sps.pearsonr(a[:n], b[:n])
    out = {"test": "pearson", "r": round(float(r), 4), "p": _pf(p), "n": n,
           "ci_low": None, "ci_high": None, "ci_method": "Fisher z", "status": "ok"}
    if n > 3:
        z = math.atanh(max(min(r, 0.999999), -0.999999))
        se = 1 / math.sqrt(n - 3)
        out["ci_low"] = round(math.tanh(z - 1.96 * se), 4)
        out["ci_high"] = round(math.tanh(z + 1.96 * se), 4)
    else:
        out["ci_method"] = "not available for n<=3"
    return out


def spearman(a, b) -> dict:
    a, b = _finite(a), _finite(b)
    n = min(len(a), len(b))
    if n < 3:
        return {"test": "spearman", "status": "insufficient_data"}
    if _sd(a[:n]) == 0 or _sd(b[:n]) == 0:
        return {"test": "spearman", "status": "zero_variance"}
    rho, p = sps.spearmanr(a[:n], b[:n])
    z = math.atanh(max(min(rho, 0.999999), -0.999999))
    se = 1 / math.sqrt(max(n - 3, 1))
    return {"test": "spearman", "rho": round(float(rho), 4), "p": _pf(p),
            "n": n, "ci_low": round(math.tanh(z - 1.96 * se), 4),
            "ci_high": round(math.tanh(z + 1.96 * se), 4),
            "ci_method": "Fisher z (approximate)", "status": "ok"}


def mean_ci(x, level: float = 0.95) -> dict:
    v = _finite(x)
    n = len(v)
    if n < 2:
        return {"status": "insufficient_data", "n": n}
    m, sd = _mean(v), _sd(v)
    tc = sps.t.ppf(1 - (1 - level) / 2, n - 1)
    half = tc * sd / math.sqrt(n)
    return {"mean": round(m, 6), "ci_low": round(m - half, 6),
            "ci_high": round(m + half, 6), "level": level, "n": n,
            "method": "t interval", "status": "ok"}


def wilson_ci(k: int, n: int, level: float = 0.95) -> dict:
    if n == 0:
        return {"status": "insufficient_data"}
    z = 1.959963984540054
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return {"proportion": round(p, 6), "ci_low": round(centre - half, 6),
            "ci_high": round(centre + half, 6), "level": level, "method": "Wilson",
            "k": k, "n": n, "status": "ok"}


# --------------------------------------------------------------------------- #
# multiple-comparison correction
# --------------------------------------------------------------------------- #

def holm(pvals):
    """Holm-Bonferroni adjusted p-values (returns list in input order)."""
    idx = sorted(range(len(pvals)), key=lambda i: pvals[i])
    m = len(pvals)
    adj = [None] * m
    running = 0.0
    for rank, i in enumerate(idx):
        v = (m - rank) * pvals[i]
        running = max(running, v)
        adj[i] = min(1.0, running)
    return adj


def bh(pvals):
    """Benjamini-Hochberg FDR adjusted p-values."""
    m = len(pvals)
    idx = sorted(range(m), key=lambda i: pvals[i], reverse=True)
    adj = [None] * m
    prev = 1.0
    for rank_rev, i in enumerate(idx):
        k = m - rank_rev          # rank from the largest
        v = pvals[i] * m / k
        prev = min(prev, v)
        adj[i] = min(1.0, prev)
    return adj


def adjust_pvalues(pvals, method: str = "holm"):
    p = [float(v) for v in pvals]
    if method == "holm":
        return holm(p)
    if method == "bh":
        return bh(p)
    if method in ("none", "raw"):
        return p
    raise ValueError(f"unknown correction {method}")


# --------------------------------------------------------------------------- #
# decision rules
# --------------------------------------------------------------------------- #

def decide_two_group(a, b, alpha: float = ALPHA) -> dict:
    """Pick the test from normality + variance checks; record why."""
    a, b = _finite(a), _finite(b)
    na, nb = len(a), len(b)
    rec: dict[str, Any] = {"n_a": na, "n_b": nb}
    if na < 2 or nb < 2:
        rec.update({"chosen": None, "status": "insufficient_data",
                    "rule": "need >= 2 observations per group"})
        return rec
    norm_a, norm_b = normality_test(a), normality_test(b)
    lev = levene_test(a, b)
    normal_ok = all(g.get("p") is not None and g["p"] > alpha for g in (norm_a, norm_b))
    var_ok = lev.get("p") is not None and lev["p"] > alpha
    large = na >= 30 and nb >= 30
    rec["normality"] = {"a": norm_a, "b": norm_b}
    rec["variance"] = lev
    if normal_ok and var_ok:
        chosen, why = "student_t", "normal (Shapiro p>0.05) and equal variance (Levene p>0.05)"
    elif normal_ok and not var_ok:
        chosen, why = "welch_t", "normal but unequal variance -> Welch"
    elif large:
        chosen, why = "welch_t", "non-normal but both n>=30 (CLT) -> Welch t"
    else:
        chosen, why = "mann_whitney_u", "non-normal and small samples -> Mann-Whitney"
    rec.update({"chosen": chosen, "why": why, "status": "ok"})
    return rec


def decide_k_group(groups, alpha: float = ALPHA) -> dict:
    gs = [_finite(g) for g in groups]
    rec: dict[str, Any] = {"k": len(gs), "n_per_group": [len(g) for g in gs]}
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        rec.update({"chosen": None, "status": "insufficient_data"})
        return rec
    norms = [normality_test(g) for g in gs]
    lev = levene_test(*gs)
    normal_ok = all(n.get("p") is not None and n["p"] > alpha for n in norms)
    var_ok = lev.get("p") is not None and lev["p"] > alpha
    small = min(len(g) for g in gs) < 30
    rec["normality"] = norms
    rec["variance"] = lev
    if normal_ok and var_ok:
        chosen, why = "oneway_anova", "all groups normal and equal variance"
    elif normal_ok and not var_ok:
        chosen, why = "welch_anova", "normal but unequal variance -> Welch ANOVA"
    elif not small:
        chosen, why = "welch_anova", "non-normal but every group n>=30 -> Welch ANOVA (CLT)"
    else:
        chosen, why = "kruskal_wallis", "non-normal with a small group -> Kruskal-Wallis"
    rec.update({"chosen": chosen, "why": why, "status": "ok"})
    return rec


def posthoc_pairwise(groups: dict, method_choice: str, alpha: float = ALPHA) -> dict:
    """All pairwise comparisons with Holm correction.

    groups: {label: values}.  Uses Welch t for normal-ish layouts and
    Mann-Whitney for rank layouts; both are corrected with Holm.
    """
    labels = list(groups)
    rows = []
    pvals = []
    use_rank = method_choice == "kruskal_wallis"
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            la, lb = labels[i], labels[j]
            a, b = _finite(groups[la]), _finite(groups[lb])
            if len(a) < 2 or len(b) < 2:
                continue
            if use_rank:
                t = mannwhitney(a, b)
                es = rank_biserial(a, b)
                rows.append({"a": la, "b": lb, "test": t["test"], "p": t.get("p"),
                             "U": t.get("U"), **{k: v for k, v in es.items() if k != "status"}})
            else:
                t = welch_ttest(a, b)
                es = cohen_d(a, b)
                rows.append({"a": la, "b": lb, "test": t["test"], "p": t.get("p"),
                             "t": t.get("t"), "df": t.get("df"),
                             "mean_diff": t.get("mean_diff"),
                             "ci_low": t.get("ci_low"), "ci_high": t.get("ci_high"),
                             **{k: v for k, v in es.items()
                                if k in ("cohen_d", "hedges_g", "ci_low", "ci_high")}})
            pvals.append(rows[-1]["p"] if rows[-1]["p"] is not None else 1.0)
    adj = adjust_pvalues(pvals, "holm")
    for r, p_adj in zip(rows, adj):
        r["p_holm"] = round(float(p_adj), 6)
        r["significant_after_correction"] = bool(p_adj < alpha) if p_adj is not None else None
    return {"comparisons": rows, "correction": "holm", "alpha": alpha,
            "n_comparisons": len(rows)}


# --------------------------------------------------------------------------- #
# interpretation text
# --------------------------------------------------------------------------- #

def interpret_p(p) -> str:
    if p is None:
        return "p 不可计算"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}" if p >= 0.001 else f"p = {p:.4g}"


def significance_wording(p, alpha=ALPHA) -> str:
    if p is None:
        return "无法判断"
    return "在 α=0.05 下差异有统计学意义" if p < alpha else "在 α=0.05 下未观察到统计学差异"


def magnitude_label(v: float, kind: str = "d") -> str:
    a = abs(v)
    if kind == "d":
        return "可忽略" if a < 0.2 else "小" if a < 0.5 else "中" if a < 0.8 else "大"
    if kind == "eta2":
        return "可忽略" if a < 0.01 else "小" if a < 0.06 else "中" if a < 0.14 else "大"
    if kind == "r":
        return "可忽略" if a < 0.1 else "弱" if a < 0.3 else "中" if a < 0.5 else "强"
    if kind == "rb":
        return "可忽略" if a < 0.1 else "小" if a < 0.3 else "中" if a < 0.5 else "大"
    return ""
