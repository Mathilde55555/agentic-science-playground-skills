#!/usr/bin/env python3
"""figures.py — the two figures a distribution / comparison analysis needs.

Every figure carries a `why` (chart choice + rejected alternatives), a caption
that names n and the error-bar meaning, and is exported as vector PDF plus a
300 dpi PNG on a journal column width.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

import figcore as fc
import stats_core as sc
import matplotlib.pyplot as plt


def _levels(df, group):
    vc = df[group].astype(str).value_counts()
    return [lv for lv in vc.index if vc[lv] >= 2]


def box_panel(df, group, outcomes, out_dir: Path, dpi=300) -> dict | None:
    outcomes = [c for c in outcomes if c in df.columns][:3]
    if not group or not outcomes:
        return None
    levels = _levels(df, group)
    if len(levels) < 2:
        return None
    n = len(outcomes)
    width_mm = max(89.0, {1: 89.0, 2: 120.0}.get(n, 180.0))
    fig, axes = plt.subplots(1, n, figsize=(width_mm * fc.MM, 62 * fc.MM))
    axes = np.atleast_1d(axes)
    pal = fc.OKABE_ITO
    specs = []
    for i, (ax, c) in enumerate(zip(axes, outcomes)):
        data = [pd.to_numeric(df.loc[df[group].astype(str) == lv, c],
                              errors="coerce").dropna().astype(float).tolist() for lv in levels]
        keep = [(lv, d) for lv, d in zip(levels, data) if d]
        levels_i = [k for k, _ in keep]
        data = [d for _, d in keep]
        bp = ax.boxplot(data, positions=range(1, len(data) + 1), widths=0.55,
                        patch_artist=True, showfliers=False,
                        medianprops={"color": "black", "lw": 0.9})
        for patch, col in zip(bp["boxes"], pal):
            patch.set_facecolor(col)
            patch.set_alpha(0.35)
            patch.set_edgecolor("black")
            patch.set_linewidth(0.6)
        for k, (d, col) in enumerate(zip(data, pal), start=1):
            rng = np.random.default_rng(sc.SEED + k)
            ax.scatter(k + rng.uniform(-0.12, 0.12, len(d)), d, s=5, color=col, alpha=0.75,
                       marker=fc.MARKERS[(k - 1) % len(fc.MARKERS)], linewidths=0, zorder=3)
            ci = sc.mean_ci(d, 0.95)
            if ci.get("status") == "ok":
                ax.errorbar(k, ci["mean"],
                            yerr=[[ci["mean"] - ci["ci_low"]], [ci["ci_high"] - ci["mean"]]],
                            fmt="D", ms=3, color="black", capsize=2, lw=0.8, zorder=4)
        ax.set_xticks(range(1, len(levels_i) + 1))
        ax.set_xticklabels([f"{lv}\n(n={len(d)})" for lv, d in zip(levels_i, data)])
        unit = _unit(c)
        ax.set_ylabel(f"{c} ({unit})" if unit else c)
        ax.set_xlabel(group)
        ax.set_title(f"{chr(65 + i)}  {c} by {group}", loc="left", fontsize=7.5)
        ax.grid(axis="y", lw=0.4, alpha=0.35, ls=":")
        specs.append({"variable": c, "n": {lv: len(d) for lv, d in zip(levels_i, data)}})
    fig.tight_layout(w_pad=1.2)
    files = fc.save_figure(fig, Path(out_dir) / "figures", "fig1_by_group",
                           formats=("pdf", "png"), dpi=dpi)
    plt.close(fig)
    n_map = specs[0]["n"]
    caption = fc.build_caption(
        f"{', '.join(outcomes)} 按 {group} 的分布", n_map, group, outcomes[0],
        "均值 ± 95% 置信区间（t 区间，菱形），箱体为四分位距、须为 1.5×IQR",
        None,
        note="颜色之外还用符号区分各组，灰度打印与色觉障碍下可辨；每组 n 标在刻度下。")
    return {"id": "fig1", "kind": "box_panel", "files": files, "caption": caption,
            "why": "分类 × 连续（≤8 类）：箱线图给出中位数/IQR 并叠加原始点与均值 CI，"
                   "不掩盖小样本与离群点；饼图（角度难比较）与并列柱（掩盖分布）被排除。",
            "panels": specs, "canvas_mm": width_mm, "dpi": dpi}


def histogram(df, x, group=None, out_dir: Path = None, dpi=300) -> dict | None:
    if x not in df.columns:
        return None
    vals = pd.to_numeric(df[x], errors="coerce").dropna().astype(float)
    if vals.empty:
        return None
    fig, ax = plt.subplots(figsize=(89 * fc.MM, 62 * fc.MM))
    n_map = {}
    if group and group in df.columns:
        levels = _levels(df, group)
        bins = np.histogram_bin_edges(vals.values, bins="fd") if len(vals) > 2 else 10
        for i, lv in enumerate(levels):
            d = pd.to_numeric(df.loc[df[group].astype(str) == lv, x],
                              errors="coerce").dropna().astype(float)
            if d.empty:
                continue
            n_map[lv] = int(len(d))
            ax.hist(d, bins=bins, histtype="stepfilled", alpha=0.35, color=fc.OKABE_ITO[i % 8],
                    edgecolor=fc.OKABE_ITO[i % 8], linewidth=1.0,
                    hatch=fc.HATCHES[i % len(fc.HATCHES)], label=f"{lv} (n={len(d)})")
        if n_map:
            ax.legend(title=group, fontsize=6.5, title_fontsize=7)
    else:
        n_map = {"all": int(len(vals))}
        ax.hist(vals, bins="auto", color=fc.OKABE_ITO[0], alpha=0.75,
                edgecolor="black", linewidth=0.5)
    unit = _unit(x)
    ax.set_xlabel(f"{x} ({unit})" if unit else x)
    ax.set_ylabel("Count")
    ax.set_title(f"Distribution of {x}", loc="left", fontsize=7.5)
    fig.tight_layout()
    files = fc.save_figure(fig, Path(out_dir) / "figures", "fig2_distribution",
                           formats=("pdf", "png"), dpi=dpi)
    plt.close(fig)
    caption = fc.build_caption(
        f"{x} 的分布", n_map, x, "Count", None, None,
        note="分组用颜色 + 填充纹理双重区分；直方图不依赖汇总统计量，优于用饼图切分连续变量。")
    return {"id": "fig2", "kind": "histogram", "files": files, "caption": caption,
            "why": "单变量连续分布：直方图直接显示形状、中心与离散；饼图与折线图不适用于"
                   "无顺序的连续变量。",
            "n": n_map, "canvas_mm": 89, "dpi": dpi}


def _unit(col):
    import re
    for pat, tmpl in [(r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?l$", "{u}/L"),
                      (r"(?:^|_)ppm$", "ppm"), (r"(?:^|_)(?:degc|celsius)$", "°C"),
                      (r"(?:^|_)pct$", "%"), (r"(?:^|_)(cm|mm|km|m)$", "{u}")]:
        m = re.search(pat, str(col).lower())
        if m:
            return tmpl.format(u=m.group(1) if m.groups() else "")
    return None
