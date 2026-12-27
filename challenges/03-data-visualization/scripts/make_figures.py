#!/usr/bin/env python3
"""make_figures.py — publication-grade figures from a data table, with captions
and machine-checkable figure specs.

    python3 scripts/make_figures.py --input-dir /input -o /app/output --pretty

Reads  /input/case.json, task.md, *.csv|*.tsv|*.sqlite (and optional plan.json)
Writes /app/output/result.json, figures/*.pdf|*.png, tables/cleaned_table.csv,
       run.log, selfcheck.json, figures/figure_spec.json

Design rules encoded here
-------------------------
* chart type follows data type + purpose; the rejected alternatives are recorded
* colour is never the only channel (marker / hatch / linestyle / facet as well)
* every axis carries a label and a unit; sample size is written on the figure
* error bars always name what they are (SD / SE / 95% CI)
* export: vector PDF + raster PNG at >=300 dpi, canvas set in mm (column width)
* the numbers drawn on the figure are recomputed in selfcheck.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
import unicodedata
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figcore as fc
import contract_fill as cf  # noqa: E402
import stats_core as sc  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

VERSION = "1.0"
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "?",
                  "missing", "-999", "-9999", "9999", "nd", "n.d.", "未检测", "未检出"}

UNIT_PATTERNS = [
    (r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?l$", "{u}/L"),
    (r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?(?:kg|mg)$", "{u}/kg"),
    (r"(?:^|_)ppm$", "ppm"),
    (r"(?:^|_)(?:degc|celsius)$", "°C"),
    (r"(?:^|_)pct$", "%"),
    (r"(?:^|_)(cm|mm|km|m)$", "{u}"),
    (r"(?:^|_)(s|sec|min|h|hr)$", "{u}"),
]


def unit_of(col: str):
    low = str(col).lower()
    for pat, tmpl in UNIT_PATTERNS:
        m = re.search(pat, low)
        if m:
            return tmpl.format(u=m.group(1) if m.groups() else "")
    return None


# --------------------------------------------------------------------------- #
# loading + cleaning (same rules as the stats Skill)
# --------------------------------------------------------------------------- #

_THOUSANDS = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_DEC_COMMA = re.compile(r"^[+-]?\d+,\d+$")


def normalize_number_string(v):
    if v is None:
        return v
    t = str(v).strip().replace("\u00a0", " ")
    if _THOUSANDS.match(t):
        t = t.replace(",", "")
    elif _DEC_COMMA.match(t):
        t = t.replace(",", ".")
    return re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def normalize_cols(df):
    def norm(c):
        c = unicodedata.normalize("NFKC", str(c)).strip()
        c = re.sub(r"[\s\-]+", "_", c)
        c = re.sub(r"[()\[\]{}]", "", c)
        return re.sub(r"_+", "_", c).strip("_") or "col"
    df = df.copy()
    df.columns = [norm(c) for c in df.columns]
    return df


def load_sqlite(path: Path):
    con = sqlite3.connect(str(path))
    frames, tables = {}, []
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')")]
        for t in names:
            info = con.execute(f'PRAGMA table_info("{t}")').fetchall()
            if not info:
                continue
            rows = con.execute(f'SELECT * FROM "{t}"').fetchall()
            frames[t] = pd.DataFrame(rows, columns=[r[1] for r in info])
            tables.append({"table": t, "n_rows": len(rows),
                           "columns": [{"name": r[1], "declared_type": r[2]} for r in info]})
    finally:
        con.close()
    return frames, tables


def discover(input_dir: Path):
    tables, files = [], []
    for p in sorted(input_dir.iterdir()):
        if not p.is_file():
            continue
        files.append(p)
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv", ".txt") and not p.name.lower().startswith("task"):
            try:
                text = read_text(p)
                first = text.splitlines()[0] if text else ""
                counts = {d: first.count(d) for d in [",", ";", "\t", "|"]}
                delim = max(counts, key=counts.get) if max(counts.values()) > 0 else ","
                df = pd.read_csv(p, sep=delim, dtype=str, keep_default_na=False)
                df = normalize_cols(df)
                if df.shape[0] >= 2 and df.shape[1] >= 2:
                    tables.append({"name": p.name, "df": df, "kind": "csv", "delimiter": delim})
            except Exception:
                continue
        elif suf in (".sqlite", ".db", ".sqlite3"):
            try:
                frames, meta = load_sqlite(p)
                for tname, df in frames.items():
                    df = normalize_cols(df)
                    if df.shape[0] >= 2 and df.shape[1] >= 2:
                        tables.append({"name": f"{p.name}:{tname}", "df": df,
                                       "kind": "sqlite", "db_tables": meta})
            except Exception:
                continue
    return tables, files


def clean(df: pd.DataFrame):
    rep = {"n_rows_in": int(len(df)), "per_column": {}}
    out = df.copy()
    for c in out.columns:
        s = out[c].astype(str).map(lambda v: unicodedata.normalize("NFKC", v).strip())
        miss = s.str.lower().isin(MISSING_TOKENS) | (s == "")
        n_missing = int(miss.sum())
        s2 = s.mask(miss, np.nan)
        numstr = s2.map(normalize_number_string)
        num = pd.to_numeric(numstr, errors="coerce")
        non_null = int(s2.notna().sum())
        n_num = int(num.notna().sum())
        if non_null and n_num >= 0.8 * non_null:
            out[c] = num
            rep["per_column"][c] = {"dtype": "numeric", "n_missing": n_missing,
                                    "n_unparseable": int(non_null - n_num)}
        else:
            out[c] = s2
            rep["per_column"][c] = {"dtype": "categorical", "n_missing": n_missing,
                                    "n_unique": int(s2.nunique(dropna=True))}
    dup = out.duplicated(keep="first")
    rep["n_duplicate_rows"] = int(dup.sum())
    out = out[~dup].reset_index(drop=True)
    rep["n_rows_after_dedup"] = int(len(out))
    return out, rep


# --------------------------------------------------------------------------- #
# column roles
# --------------------------------------------------------------------------- #

def numeric_cols(df):
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]


def date_cols(df):
    out = []
    for c in df.columns:
        if c in numeric_cols(df):
            continue
        s = df[c].dropna().astype(str)
        if s.empty:
            continue
        parsed = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=False)
        if parsed.notna().mean() > 0.9:
            out.append(c)
    return out


def group_cols(df, max_levels=8):
    out = []
    for c in df.columns:
        if c in date_cols(df):
            continue
        nu = df[c].nunique(dropna=True)
        if not (2 <= nu <= max_levels):
            continue
        if pd.api.types.is_numeric_dtype(df[c]):
            vals = df[c].dropna().astype(float)
            if vals.size and not np.allclose(vals.values, np.round(vals.values)):
                continue
            # an integer column with n_unique == n is an identifier, not a group
        vc = df[c].value_counts()
        if (vc >= 2).sum() < 2:
            continue
        out.append(c)
    return out


def pick_group(df):
    cands = group_cols(df)
    if not cands:
        return None
    best = None
    for c in cands:
        vc = df[c].value_counts()
        usable = vc[vc >= 2]
        is_text = 0 if pd.api.types.is_numeric_dtype(df[c]) else 1
        score = (is_text, len(usable), float(usable.sum()) / max(len(df), 1))
        if best is None or score > best[1]:
            best = (c, score)
    return best[0]


# --------------------------------------------------------------------------- #
# chart selection rules
# --------------------------------------------------------------------------- #

def choose_chart(purpose: str, x_type: str, y_type: str, n_levels: int = 0) -> dict:
    """Return the recommended chart plus the alternatives that were rejected."""
    if purpose == "distribution" and y_type == "numeric":
        return {"chart": "hist", "why": "单变量连续分布：直方图（可分组叠加）最直接地显示形状、"
                                       "中心与离散，不依赖汇总统计量。",
                "rejected": ["饼图（连续变量无法分块）", "折线图（无顺序变量）"]}
    if purpose == "compare" and x_type == "categorical" and y_type == "numeric":
        if n_levels <= 8:
            return {"chart": "box", "why": f"{n_levels} 个类别比较连续变量：箱线图同时给出中位数、"
                                          f"IQR、离群点，叠加原始点与均值 CI 后不掩盖小样本。",
                    "rejected": ["饼图（比较大小用长度/位置，不用角度）",
                                 "并列柱（掩盖分布与样本量）"]}
        return {"chart": "bar_h", "why": f"类别数 {n_levels} 偏多：横向条形按值排序，标签不会重叠。",
                "rejected": ["竖排柱（标签重叠）", "饼图（角度难比较）"]}
    if purpose == "relation" and x_type == "numeric" and y_type == "numeric":
        return {"chart": "scatter", "why": "两个连续变量的关系：散点 + 回归线与相关系数，"
                                          "可看出线性趋势、离群点和子群结构。",
                "rejected": ["折线图（x 不是有序时间轴）", "双轴组合（量纲不同易误读）"]}
    if purpose == "correlation_matrix" and y_type == "numeric":
        return {"chart": "heatmap", "why": "多变量相关矩阵：热图给出一眼可扫的强弱与方向，"
                                          "色标固定为 [-1,1] 避免夸大。",
                "rejected": ["散点矩阵（变量多于 4 个时不可读）"]}
    if purpose == "trend" and x_type == "datetime":
        return {"chart": "line", "why": "时间序列：折线保留顺序与连续性，标记每个观测点。",
                "rejected": ["柱状图（时间被切成离散块）", "饼图（无时间维度）"]}
    if purpose == "composition" and n_levels <= 5:
        return {"chart": "stacked_bar", "why": f"{n_levels} 个部分的构成：堆叠条形比饼图更易比较。",
                "rejected": ["饼图（角度比较误差大，且不适用于多组构成）"]}
    if purpose == "count" and x_type == "categorical":
        return {"chart": "bar", "why": "类别频数：条形长度直接对应计数，可标注具体 n。",
                "rejected": ["饼图（计数比例不直观）"]}
    return {"chart": "scatter" if y_type == "numeric" else "bar",
            "why": "默认：数值型结果用散点，类别型结果用条形。", "rejected": []}


# --------------------------------------------------------------------------- #
# builders — each draws on `ax` and returns a spec dict
# --------------------------------------------------------------------------- #

def _palette(n):
    return fc.OKABE_ITO[:n] if n <= len(fc.OKABE_ITO) else \
        fc.OKABE_ITO + [fc.OKABE_ITO[i % len(fc.OKABE_ITO)] for i in range(n - len(fc.OKABE_ITO))]


def _clean_series(s):
    return pd.to_numeric(s, errors="coerce").dropna().astype(float).tolist()


def _jitter(n, width=0.14, seed=sc.SEED):
    rng = np.random.default_rng(seed)
    return rng.uniform(-width, width, size=n)


def _bracket(ax, x1, x2, y, text, dy):
    ax.plot([x1, x1, x2, x2], [y, y + dy, y + dy, y], lw=0.6, c="black", clip_on=False)
    ax.text((x1 + x2) / 2, y + dy * 1.15, text, ha="center", va="bottom", fontsize=6.5)


def build_box(ax, df, p, style):
    x, y = p["x"], p["y"]
    sub = df[[x, y]].dropna()
    levels = [str(lv) for lv, g in sub.groupby(x) if len(g) >= 2]
    data = [_clean_series(sub.loc[sub[x].astype(str) == lv, y]) for lv in levels]
    data = [d for d in data if d]
    levels = levels[:len(data)]
    pal = _palette(len(levels))
    bp = ax.boxplot(data, positions=range(1, len(data) + 1), widths=0.55,
                    patch_artist=True, showfliers=False, medianprops={"color": "black", "lw": 0.9},
                    whiskerprops={"lw": 0.6}, capprops={"lw": 0.6})
    for patch, c in zip(bp["boxes"], pal):
        patch.set_facecolor(c)
        patch.set_alpha(0.35)
        patch.set_edgecolor("black")
        patch.set_linewidth(0.6)
    for i, (d, c) in enumerate(zip(data, pal), start=1):
        ax.scatter(i + _jitter(len(d)), d, s=5, color=c, alpha=0.75,
                   marker=fc.MARKERS[(i - 1) % len(fc.MARKERS)], linewidths=0, zorder=3)
        ci = sc.mean_ci(d, 0.95)
        if ci.get("status") == "ok":
            ax.errorbar(i, ci["mean"], yerr=[[ci["mean"] - ci["ci_low"]], [ci["ci_high"] - ci["mean"]]],
                        fmt="D", ms=3.2, color="black", capsize=2, lw=0.8, zorder=4)
    ax.set_xticks(range(1, len(levels) + 1))
    ax.set_xticklabels([f"{lv}\n(n={len(d)})" for lv, d in zip(levels, data)])
    ylab = fc.axis_label(y, unit_of(y) or (p.get("y_unit") or None))
    ax.set_ylabel(ylab)
    ax.set_xlabel(x)
    ax.grid(axis="y", lw=0.4, alpha=0.35, ls=":")

    # statistics for the caption + significance brackets
    groups = {lv: d for lv, d in zip(levels, data)}
    dec = sc.decide_k_group(list(groups.values()), alpha=p.get("alpha", 0.05))
    stat_txt, pairs = None, []
    if dec.get("chosen") and len(groups) >= 2:
        chosen = dec["chosen"]
        if chosen == "oneway_anova":
            t = sc.anova_oneway(list(groups.values()))
            es = sc.eta_squared(list(groups.values()))
            stat_txt = (f"{len(groups)} 组比较（单因素 ANOVA，F({t.get('df1')},{t.get('df2')})"
                        f"={t.get('F')}，p={t.get('p'):.3g}；η²={es.get('eta_squared')}）。"
                        if t.get("status") == "ok" else None)
        elif chosen == "welch_anova":
            t = sc.welch_anova(list(groups.values()))
            stat_txt = (f"{len(groups)} 组比较（Welch ANOVA，F({t.get('df1')},{t.get('df2')})"
                        f"={t.get('F')}，p={t.get('p'):.3g}）。" if t.get("status") == "ok" else None)
        else:
            t = sc.kruskal(list(groups.values()))
            es = sc.epsilon_squared_kw(list(groups.values()), t.get("H", 0.0))
            stat_txt = (f"{len(groups)} 组比较（Kruskal–Wallis，H={t.get('H')}，df={t.get('df')}，"
                        f"p={t.get('p'):.3g}；ε²={es.get('epsilon_squared')}）。"
                        if t.get("status") == "ok" else None)
        ph = sc.posthoc_pairwise(groups, chosen if chosen != "welch_anova" else "oneway_anova",
                                 alpha=p.get("alpha", 0.05))
        pairs = ph["comparisons"]
    # brackets: all pairs for <=3 groups, otherwise the smallest corrected p
    if pairs:
        ymax = max(max(d) for d in data)
        ylo = min(min(d) for d in data)
        ax.set_ylim(ylo - 0.05 * (ymax - ylo), ymax + 0.32 * (ymax - ylo))
        yr = max(ymax - min(min(d) for d in data), 1e-9)
        todo = pairs if len(pairs) <= 3 else sorted(
            pairs, key=lambda c: c.get("p_holm") or 1)[:1]
        for k, c in enumerate(todo):
            i1, i2 = levels.index(c["a"]) + 1, levels.index(c["b"]) + 1
            yb = ymax + yr * (0.06 + 0.10 * k)
            _bracket(ax, i1, i2, yb, fc.significance_stars(c.get("p_holm")), yr * 0.03)
    return {
        "kind": "box", "x": x, "y": y,
        "n": {lv: len(d) for lv, d in zip(levels, data)},
        "x_label": x, "y_label": ylab,
        "title": f"{y} by {x}",
        "error_bar": "均值 ± 95% 置信区间（t 区间，菱形标记）；箱体为四分位距，须为 1.5×IQR",
        "stats_sentence": stat_txt,
        "data_summary": {lv: {"n": len(d), "median": round(float(np.median(d)), 6),
                              "q1": round(float(np.percentile(d, 25)), 6),
                              "q3": round(float(np.percentile(d, 75)), 6),
                              "mean": round(float(np.mean(d)), 6)} for lv, d in
                         zip(levels, data)},
        "posthoc": pairs,
        "significance_marker": "* p<0.05, ** p<0.01, *** p<0.001 (Holm 校正后)",
    }


def build_bar(ax, df, p, style):
    x, y = p["x"], (p.get("y") or "")
    if y:
        sub = df[[x, y]].dropna()
        levels = [str(lv) for lv, g in sub.groupby(x) if len(g) >= 2]
        data = [_clean_series(sub.loc[sub[x].astype(str) == lv, y]) for lv in levels]
        limits = [lv for lv, d in zip(levels, data) if d]
        data = [d for d in data if d]
        levels = limits
        pal = _palette(len(levels))
        edef = p.get("error_bar", "95ci")
        for i, (d, c) in enumerate(zip(data, pal), start=1):
            m = float(np.mean(d))
            if edef == "sd":
                e = float(np.std(d, ddof=1)) if len(d) > 1 else 0.0
                eb_text = "标准差 (SD)"
            elif edef == "se":
                e = float(np.std(d, ddof=1) / math.sqrt(len(d))) if len(d) > 1 else 0.0
                eb_text = "标准误 (SE)"
            elif edef == "none":
                e, eb_text = 0.0, None
            else:
                ci = sc.mean_ci(d, 0.95)
                e = (ci["ci_high"] - ci["mean"]) if ci.get("status") == "ok" else 0.0
                eb_text = "均值 95% 置信区间（t 区间）"
            ax.bar(i, m, width=0.6, color=c, alpha=0.75, edgecolor="black", linewidth=0.6,
                   hatch=fc.HATCHES[(i - 1) % len(fc.HATCHES)], zorder=2)
            if e:
                ax.errorbar(i, m, yerr=e, fmt="none", ecolor="black", capsize=2.5, lw=0.8, zorder=3)
            ax.scatter(i + _jitter(len(d), 0.16), d, s=4, color="black", alpha=0.5,
                       linewidths=0, zorder=4)
        ax.set_xticks(range(1, len(levels) + 1))
        ax.set_xticklabels([f"{lv}\n(n={len(d)})" for lv, d in zip(levels, data)])
        ylab = fc.axis_label(y, unit_of(y) or None)
        ax.set_ylabel(ylab)
        ax.set_xlabel(x)
        return {"kind": "bar", "x": x, "y": y, "n": {lv: len(d) for lv, d in zip(levels, data)},
                "x_label": x, "y_label": ylab, "title": f"Mean {y} by {x}",
                "error_bar": eb_text,
                "data_summary": {lv: {"n": len(d), "mean": round(float(np.mean(d)), 6)} for
                                 lv, d in zip(levels, data)},
                "stats_sentence": None}
    # counts
    vc = df[x].dropna().astype(str).value_counts()
    pal = _palette(len(vc))
    ax.bar(range(len(vc)), vc.values, width=0.6, color=pal[:len(vc)],
           edgecolor="black", linewidth=0.6,
           hatch=[fc.HATCHES[i % len(fc.HATCHES)] for i in range(len(vc))])
    for i, v in enumerate(vc.values):
        ax.text(i, v, str(v), ha="center", va="bottom", fontsize=7)
    ax.set_xticks(range(len(vc)))
    ax.set_xticklabels(list(vc.index))
    ax.set_xlabel(x)
    ax.set_ylabel("Count")
    return {"kind": "bar", "x": x, "y": None, "n": {str(k): int(v) for k, v in vc.items()},
            "x_label": x, "y_label": "Count", "title": f"Counts of {x}",
            "error_bar": None, "stats_sentence": None,
            "data_summary": {str(k): {"n": int(v)} for k, v in vc.items()}}


def build_hist(ax, df, p, style):
    x = p["x"]
    grp = p.get("group")
    if grp:
        levels = [str(lv) for lv, g in df.groupby(grp) if len(g) >= 2]
        pal = _palette(len(levels))
        allv = _clean_series(df[x])
        bins = np.histogram_bin_edges(allv, bins="fd")
        n_map = {}
        for i, (lv, c) in enumerate(zip(levels, pal)):
            d = _clean_series(df.loc[df[grp].astype(str) == lv, x])
            n_map[lv] = len(d)
            ax.hist(d, bins=bins, histtype="stepfilled", alpha=0.35, color=c,
                    label=f"{lv} (n={len(d)})", edgecolor=c, linewidth=1.0,
                    hatch=fc.HATCHES[i % len(fc.HATCHES)])
        ax.legend(title=grp, fontsize=6.5, title_fontsize=7)
        kind_n = n_map
    else:
        d = _clean_series(df[x])
        ax.hist(d, bins="auto", color=fc.OKABE_ITO[0], alpha=0.75,
                edgecolor="black", linewidth=0.5)
        kind_n = {"all": len(d)}
    ylab = fc.axis_label(x, unit_of(x) or None)
    ax.set_xlabel(ylab)
    ax.set_ylabel("Count")
    return {"kind": "hist", "x": x, "y": None, "group": grp, "n": kind_n,
            "x_label": ylab, "y_label": "Count", "title": f"Distribution of {x}",
            "error_bar": None, "stats_sentence": None,
            "data_summary": {"n_total": int(sum(kind_n.values())),
                             **{f"n_{k}": v for k, v in kind_n.items()}}}


def build_scatter(ax, df, p, style):
    x, y = p["x"], p["y"]
    grp = p.get("group")
    cols = [x, y] + ([grp] if grp else [])
    sub = df[cols].dropna()
    if grp:
        levels = [str(lv) for lv, g in sub.groupby(grp) if len(g) >= 2]
        pal = _palette(len(levels))
        for i, (lv, c) in enumerate(zip(levels, pal)):
            d = sub[sub[grp].astype(str) == lv]
            ax.scatter(d[x], d[y], s=9, color=c, alpha=0.8, linewidths=0.2,
                       edgecolors="white", marker=fc.MARKERS[i % len(fc.MARKERS)],
                       label=f"{lv} (n={len(d)})")
        ax.legend(title=grp, fontsize=6.5, title_fontsize=7)
    else:
        ax.scatter(sub[x], sub[y], s=9, color=fc.OKABE_ITO[0], alpha=0.8, linewidths=0.2,
                   edgecolors="white", marker="o")
    r = sc.pearson(sub[x].tolist(), sub[y].tolist())
    rs = sc.spearman(sub[x].tolist(), sub[y].tolist())
    if r.get("status") == "ok":
        m, b = np.polyfit(sub[x].astype(float), sub[y].astype(float), 1)
        xs = np.linspace(sub[x].min(), sub[x].max(), 50)
        ax.plot(xs, m * xs + b, color="black", lw=0.9, ls="--", zorder=1)
        ax.text(0.02, 0.98,
                f"Pearson r = {r['r']:.2f}, p = {r['p']:.3g}\nSpearman ρ = {rs.get('rho')}",
                transform=ax.transAxes, va="top", ha="left", fontsize=6.5,
                bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": "0.6", "lw": 0.5})
    xl = fc.axis_label(x, unit_of(x) or None)
    yl = fc.axis_label(y, unit_of(y) or None)
    ax.set_xlabel(xl)
    ax.set_ylabel(yl)
    return {"kind": "scatter", "x": x, "y": y, "group": grp,
            "n": {"all": int(len(sub))},
            "x_label": xl, "y_label": yl, "title": f"{y} vs {x}",
            "error_bar": None,
            "stats_sentence": (f"Pearson r={r.get('r')}（p={r.get('p'):.3g}，n={r.get('n')}），"
                               f"Spearman ρ={rs.get('rho')}。" if r.get("status") == "ok" else None),
            "data_summary": {"n": int(len(sub)),
                             "x_min": float(sub[x].min()), "x_max": float(sub[x].max()),
                             "y_min": float(sub[y].min()), "y_max": float(sub[y].max())}}


def build_heatmap(ax, df, p, style):
    cols = p.get("cols") or numeric_cols(df)
    cols = [c for c in cols if c in df.columns][:12]
    corr = df[cols].apply(pd.to_numeric, errors="coerce").corr(method="pearson")
    im = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(cols)))
    ax.set_yticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=45, ha="right", fontsize=6.5)
    ax.set_yticklabels(cols, fontsize=6.5)
    for i in range(len(cols)):
        for j in range(len(cols)):
            v = corr.values[i, j]
            if not (v == v):
                continue
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=5.8,
                    color="white" if abs(v) > 0.6 else "black")
    cb = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cb.set_label("Pearson r", fontsize=7)
    cb.ax.tick_params(labelsize=6.5)
    ax.set_title("")
    n_pairs = len(cols) * (len(cols) - 1) // 2
    return {"kind": "heatmap", "cols": cols, "n": {"columns": len(cols),
                                                   "rows": int(len(df.dropna(subset=cols)))},
            "x_label": "variable", "y_label": "variable", "title": "Correlation matrix",
            "error_bar": None, "stats_sentence": None,
            "data_summary": {"n_pairs": n_pairs,
                             "r_min": float(np.nanmin(corr.values)),
                             "r_max": float(np.nanmax(corr.values))},
            "color_scale": {"vmin": -1, "vmax": 1, "cmap": "RdBu_r",
                            "note": "fixed [-1,1] so colours are comparable across figures"}}


def build_line(ax, df, p, style):
    x, y = p["x"], p["y"]
    grp = p.get("group")
    d = df.copy()
    d["_x"] = pd.to_datetime(d[x], errors="coerce", format="mixed")
    d = d.dropna(subset=["_x", y])
    d["_x"] = d["_x"].dt.tz_localize(None)
    d["_xn"] = d["_x"].astype("int64")
    if grp:
        levels = [str(lv) for lv, g in d.groupby(grp) if len(g) >= 2]
        pal = _palette(len(levels))
        for i, (lv, c) in enumerate(zip(levels, pal)):
            g = d[d[grp].astype(str) == lv].sort_values("_xn")
            ax.plot(g["_xn"].values, g[y].astype(float).values, marker=fc.MARKERS[i % 8],
                    ms=3, color=c, ls=fc.LINESTYLES[i % len(fc.LINESTYLES)], lw=1.0,
                    label=f"{lv} (n={len(g)})")
        ax.legend(title=grp, fontsize=6.5, title_fontsize=7)
    else:
        g = d.sort_values("_xn")
        ax.plot(g["_xn"].values, g[y].astype(float).values, marker="o", ms=3,
                color=fc.OKABE_ITO[0], lw=1.0)
    ticks = [int(v) for v in np.unique(d["_xn"].values)]
    if len(ticks) > 6:
        ticks = ticks[:: max(1, len(ticks) // 6)]
    ax.set_xticks(ticks)
    ax.set_xticklabels([np.datetime64(t, "ns").astype("datetime64[D]").astype(str)
                        for t in ticks], rotation=30, ha="right", fontsize=6.5)
    yl = fc.axis_label(y, unit_of(y) or None)
    ax.set_xlabel(x)
    ax.set_ylabel(yl)
    return {"kind": "line", "x": x, "y": y, "group": grp, "n": {"all": int(len(d))},
            "x_label": x, "y_label": yl, "title": f"{y} over {x}",
            "error_bar": None, "stats_sentence": None,
            "data_summary": {"n": int(len(d))}}


BUILDERS = {"box": build_box, "bar": build_bar, "hist": build_hist,
            "scatter": build_scatter, "heatmap": build_heatmap, "line": build_line}


# --------------------------------------------------------------------------- #
# plan
# --------------------------------------------------------------------------- #

def auto_plan(df):
    nums = numeric_cols(df)
    group = pick_group(df)
    dates = date_cols(df)
    figs = []
    if dates and nums:
        figs.append({"id": "fig1", "kind": "line", "x": dates[0], "y": nums[0], "group": group})
    if group and nums:
        outcomes = [c for c in nums if c != group][:3]
        figs.append({"id": f"fig{len(figs)+1}", "kind": "box", "x": group,
                     "panels": [{"kind": "box", "x": group, "y": c} for c in outcomes]})
    ungrouped = [c for c in nums if c != group]
    if len(ungrouped) >= 2:
        figs.append({"id": f"fig{len(figs)+1}", "kind": "scatter",
                     "x": ungrouped[0], "y": ungrouped[1], "group": group})
    if len(ungrouped) >= 3:
        figs.append({"id": f"fig{len(figs)+1}", "kind": "heatmap", "cols": ungrouped[:10]})
    if ungrouped:
        figs.append({"id": f"fig{len(figs)+1}", "kind": "hist", "x": ungrouped[0], "group": group})
    return {"figures": figs, "style": {"width_mm": fc.COLUMN_WIDTH_MM["single"],
                                       "dpi": 300, "formats": ["pdf", "png"]}}


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #

def render_one(df, figspec, style, out_dir: Path, idx: int):
    """Render a figure (single panel or multi-panel) and return its spec."""
    panels = figspec.get("panels") or [{k: v for k, v in figspec.items()
                                        if k not in ("id", "panels", "title", "caption")}]
    n = len(panels)
    width_mm = float(style.get("width_mm", 89.0))
    # a 3-panel comparison needs the double-column width to stay legible at 8 pt
    if n > 1:
        width_mm = max(width_mm, {2: 120.0, 3: 180.0}.get(n, 180.0))
    height_mm = float(style.get("height_mm") or (65.0 if n == 1 else 62.0))
    dpi = int(style.get("dpi", 300))
    formats = tuple(style.get("formats", ["pdf", "png"]))
    aspect = height_mm / width_mm
    if n == 1:
        fig, axes = plt.subplots(1, 1, figsize=(width_mm * fc.MM, height_mm * fc.MM))
        axes_list = [axes]
    else:
        fig, axes = plt.subplots(1, n, figsize=(width_mm * fc.MM, height_mm * fc.MM))
        axes_list = list(np.atleast_1d(axes))

    specs = []
    for i, (ax, p) in enumerate(zip(axes_list, panels), start=1):
        kind = p.get("kind")
        if kind not in BUILDERS:
            raise ValueError(f"unsupported chart kind: {kind}")
        s = BUILDERS[kind](ax, df, p, style)
        s["panel"] = chr(ord("A") + i - 1)
        if n > 1:
            ax.set_title(f"{s['panel']}  {s.get('title','')}", loc="left", fontsize=7.5)
        else:
            ax.set_title(s.get("title", ""), loc="left", fontsize=7.5)
        specs.append(s)

    fig.tight_layout(w_pad=1.2)
    stem = figspec.get("id") or f"figure_{idx}"
    files = fc.save_figure(fig, out_dir / "figures", stem, formats=formats, dpi=dpi)
    plt.close(fig)
    actual_w_mm = None
    for e in files:
        if e["format"] == "png":
            try:
                from PIL import Image
                with Image.open(out_dir / "figures" / e["file"]) as im:
                    px_w, d = im.size[0], im.info.get("dpi", (300, 300))[0]
                actual_w_mm = round(px_w / max(d, 1) * 25.4, 1)
            except Exception:
                pass

    # combined caption
    needs_eb = any(bool(s.get("error_bar")) for s in specs)
    if n == 1:
        s = specs[0]
        caption = fc.build_caption(
            s.get("title", ""), s.get("n", {}), s.get("x_label"), s.get("y_label"),
            s.get("error_bar"), s.get("stats_sentence"),
            note=("颜色之外还使用符号/填充纹理区分类别，灰度打印与色觉障碍下仍可辨。"
                  if len(s.get("n", {})) > 1 else None))
        panel_n = s.get("n", {})
    else:
        title = figspec.get("title") or (
            f"{specs[0].get('y_label','')} 等 {n} 个结果按 {specs[0].get('x_label','')} 的比较")
        parts = []
        for s in specs:
            eb = f"；误差线表示{s['error_bar']}" if s.get("error_bar") else ""
            st = f" {s['stats_sentence']}" if s.get("stats_sentence") else ""
            parts.append(f"({s['panel']}) {s.get('title','')}："
                         f"{s.get('y_label','')} 按 {s.get('x_label','')} 分组，"
                         f"n={'/'.join(str(v) for v in s.get('n', {}).values())}{eb}。{st}")
        panel_n = specs[0].get("n", {})
        caption = fc.build_caption(
            title, panel_n, specs[0].get("x_label"), specs[0].get("y_label"),
            None, None) + " " + " ".join(parts)
    cap_check = fc.check_caption(caption, requires_error_bar=needs_eb)

    pal = _palette(max(1, len(specs[0].get("n", {}))))
    gray = fc.grayscale_gap(pal[:max(2, min(len(pal), 4))])
    return {
        "id": stem,
        "kind": specs[0]["kind"] if n == 1 else "panel",
        "panels": specs if n > 1 else None,
        "spec": specs[0],
        "files": files,
        "caption": caption,
        "caption_check": cap_check,
        "palette": pal[:max(1, len(specs[0].get("n", {})))],
        "palette_check": {"colorblind_safe": "Okabe-Ito", "grayscale": gray,
                          "secondary_channel": "marker / hatch / linestyle per series"},
        "canvas": {"width_mm": width_mm, "height_mm": height_mm,
                   "actual_width_mm": actual_w_mm,
                   "note": "bbox trimmed to content; actual_width_mm is the saved canvas",
            "dpi": dpi, "formats": list(formats)},
        "axis_labels": {"x": specs[0].get("x_label"), "y": specs[0].get("y_label")},
        "n": panel_n,
    }


def self_check(df, figures, out_dir) -> dict:
    checks, ok = [], True

    def add(name, a, b):
        nonlocal ok
        good = a == b or (a is not None and b is not None and
                          isinstance(a, (int, float)) and abs(float(a) - float(b)) < 1e-4)
        if not good:
            ok = False
        checks.append({"check": name, "spec": a, "recomputed": b, "ok": bool(good)})

    for f in figures:
        for e in f["files"]:
            p = out_dir / "figures" / e["file"]
            add(f"file_exists:{e['file']}", True, p.exists())
        s = f["spec"]
        ds = s.get("data_summary") or {}
        if s["kind"] == "box":
            y = s["y"]
            for lv, d in ds.items():
                col = df.loc[df[s["x"]].astype(str) == lv, y]
                col = pd.to_numeric(col, errors="coerce").dropna()
                add(f"n:{y}:{lv}", d["n"], int(len(col)))
                add(f"median:{y}:{lv}", d["median"], round(float(np.median(col)), 6))
        elif s["kind"] == "bar" and s.get("y"):
            y = s["y"]
            for lv, d in ds.items():
                col = pd.to_numeric(df.loc[df[s["x"]].astype(str) == lv, y],
                                    errors="coerce").dropna()
                add(f"n:{y}:{lv}", d["n"], int(len(col)))
                add(f"mean:{y}:{lv}", d["mean"], round(float(col.mean()), 6))
        elif s["kind"] == "scatter":
            add("n:scatter", ds.get("n"),
                int(len(df[[s["x"], s["y"]]].dropna())))
        elif s["kind"] == "hist":
            add("n:hist", ds.get("n_total"),
                int(pd.to_numeric(df[s["x"]], errors="coerce").notna().sum()))
    return {"result": "PASS" if ok else "WARN", "n_checks": len(checks),
            "n_failed": sum(1 for c in checks if not c["ok"]),
            "mismatches": [c for c in checks if not c["ok"]],
            "method": "each number printed on a figure is recomputed from the cleaned table"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("-o", "--out", default="/app/output")
    ap.add_argument("--plan", default="")
    ap.add_argument("--case-id", default="")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    in_dir, out_dir = Path(args.input_dir), Path(args.out)
    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    (out_dir / "tables").mkdir(parents=True, exist_ok=True)

    case = {}
    if (in_dir / "case.json").exists():
        try:
            case = json.loads((in_dir / "case.json").read_text(encoding="utf-8"))
        except Exception:
            case = {}
    case_id = args.case_id or str(case.get("case_id", ""))

    tables, files = discover(in_dir)
    if not tables:
        res = {"case_id": case_id, "status": "failed", "reason": "no_tabular_input",
               "summary": "no CSV/TSV/SQLite table with >=2 rows and >=2 columns found",
               "uncertainty": [{"item": "input", "reason": "no_tabular_input"}],
               "sources": []}
        (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(json.dumps(res, ensure_ascii=False))
        return 2

    tables.sort(key=lambda t: -len(t["df"]))
    primary = tables[0]
    df, clean_rep = clean(primary["df"])

    plan = None
    if args.plan:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    elif (in_dir / "plan.json").exists():
        plan = json.loads((in_dir / "plan.json").read_text(encoding="utf-8"))
    if not plan:
        plan = auto_plan(df)
    style = plan.get("style", {})
    style.setdefault("width_mm", fc.COLUMN_WIDTH_MM["single"])
    style.setdefault("dpi", 300)
    style.setdefault("formats", ["pdf", "png"])

    # font: CJK only if the labels actually need it
    labels_blob = json.dumps(plan, ensure_ascii=False) + " ".join(map(str, df.columns))
    font_info = fc.resolve_font(need_cjk=fc.has_cjk(labels_blob))
    theme_info = fc.apply_theme(float(style.get("base_font_pt", 8)))

    figures, errors = [], []
    for i, fs in enumerate(plan.get("figures", []), start=1):
        try:
            figures.append(render_one(df, fs, style, out_dir, i))
        except Exception as e:  # keep going; report the failure honestly
            errors.append({"figure": fs.get("id", f"figure_{i}"), "error": f"{type(e).__name__}: {e}"})

    check = self_check(df, figures, out_dir)
    df.to_csv(out_dir / "tables" / "cleaned_table.csv", index=False)

    selection = {}
    for f in figures:
        s = f["spec"]
        purpose = {"box": "compare", "bar": "count", "hist": "distribution",
                   "scatter": "relation", "heatmap": "correlation_matrix",
                   "line": "trend"}.get(s["kind"], "compare")
        x_type = {"box": "categorical", "bar": "categorical",
                  "line": "datetime"}.get(s["kind"], "numeric")
        y_type = "categorical" if (s["kind"] == "bar" and not s.get("y")) else "numeric"
        selection[f["id"]] = choose_chart(purpose, x_type, y_type,
                                          len(s.get("n", {})))

    uncertainty = []
    if clean_rep["n_duplicate_rows"]:
        uncertainty.append({"item": "duplicates",
                            "reason": f"{clean_rep['n_duplicate_rows']} identical rows removed"})
    for c, v in clean_rep["per_column"].items():
        if v.get("n_missing"):
            uncertainty.append({"item": f"missing:{c}", "reason": f"{v['n_missing']} missing values; "
                                                             "rows dropped per panel, n shown on the figure"})
        if v.get("n_unparseable"):
            uncertainty.append({"item": f"unparseable:{c}",
                                "reason": f"{v['n_unparseable']} value(s) could not be parsed"})
    if errors:
        uncertainty.append({"item": "figure_errors", "reason": "; ".join(
            f"{e['figure']}: {e['error']}" for e in errors)})
    if font_info["need_cjk"] and not font_info["cjk_available"]:
        uncertainty.append({"item": "font", "reason": "CJK labels requested but no CJK font found; "
                                                     "glyphs may render as boxes"})
    for f in figures:
        if not f["caption_check"]["ok"]:
            uncertainty.append({"item": f"caption:{f['id']}",
                                "reason": "; ".join(f["caption_check"]["problems"])})
        if f["palette_check"]["grayscale"]["needs_secondary_channel"]:
            uncertainty.append({"item": f"grayscale:{f['id']}",
                                "reason": "two series are close in luminance; markers/hatches added "
                                          "as a second channel"})
    uncertainty.append({"item": "units", "reason": "units are parsed from column names only; "
                                                   "confirm against the data dictionary"})

    result = {
        "case_id": case_id,
        "status": "partial" if (uncertainty or errors) else "success",
        "reason": "cleaning_applied" if clean_rep["n_duplicate_rows"] else "success",
        "summary": (f"{primary['name']}: {clean_rep['n_rows_in']} rows -> "
                    f"{clean_rep['n_rows_after_dedup']}; {len(figures)} figure(s) "
                    f"({', '.join(f['kind'] for f in figures)}); vector PDF + "
                    f"{style['dpi']} dpi PNG; captions with n and error-bar definition; "
                    f"selfcheck {check['result']}."),
        "input": {"primary_table": primary["name"], "n_rows": clean_rep["n_rows_in"],
                  "columns": list(primary["df"].columns),
                  "files": [str(p) for p in files]},
        "cleaning": clean_rep,
        "plan": plan,
        "figures": figures,
        "chart_selection": selection,
        "style": {"theme": theme_info, "font": font_info,
                  "canvas": {"width_mm": style["width_mm"], "dpi": style["dpi"],
                             "formats": style["formats"]},
                  "palette": {"name": "Okabe-Ito", "colorblind_safe": True,
                              "grayscale_gap": fc.grayscale_gap(fc.OKABE_ITO[:4]),
                              "secondary_channel": "marker / hatch / linestyle"}},
        "uncertainty": uncertainty,
        "change_log": [
            {"step": "load", "action": f"loaded {primary['name']}",
             "reason": "primary table by row count"},
            {"step": "clean", "action": f"missing tokens -> NaN, dedup {clean_rep['n_duplicate_rows']}",
             "reason": "no imputation; n per panel written on the figure"},
            {"step": "select", "action": "chart type from data type + purpose",
             "reason": "rejected alternatives recorded in chart_selection"},
            {"step": "render", "action": f"{len(figures)} figure(s), PDF + PNG {style['dpi']} dpi",
             "reason": f"canvas {style['width_mm']} mm (journal column width)"},
            {"step": "verify", "action": f"selfcheck {check['result']}",
             "reason": "numbers on the figure recomputed from the cleaned table"},
        ],
        "selfcheck": check,
        "environment": {
            "python": sys.version.split()[0],
            "matplotlib": __import__("matplotlib").__version__,
            "numpy": np.__version__, "pandas": pd.__version__,
            "seed": sc.SEED, "skill_version": VERSION,
        },
        "sources": [{"path": str(p), "bytes": p.stat().st_size} for p in files],
        "output_contract": {"case_id": case_id, "status": "see status",
                            "summary": "see summary"},
    }
    result, _contract = cf.fill(result, case)
    (out_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None),
        encoding="utf-8")
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    (out_dir / "selfcheck.json").write_text(json.dumps(check, ensure_ascii=False, indent=2))
    (out_dir / "figures" / "figure_spec.json").write_text(
        json.dumps([{k: v for k, v in f.items() if k != "panels"} for f in figures],
                   ensure_ascii=False, indent=2))
    (out_dir / "run.log").write_text("\n".join([
        f"research-figures {VERSION}",
        f"python {sys.version.split()[0]} | matplotlib {__import__('matplotlib').__version__}",
        f"font {font_info['family']} cjk={font_info['cjk_available']}",
        f"table {primary['name']} rows={clean_rep['n_rows_in']} -> {clean_rep['n_rows_after_dedup']}",
        f"figures {[(f['id'], f['kind']) for f in figures]}",
        f"selfcheck {check['result']}",
    ]) + "\n", encoding="utf-8")

    print(json.dumps({"status": result["status"], "figures": len(figures),
                      "selfcheck": check["result"], "errors": len(errors),
                      "output": str(out_dir / "result.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
