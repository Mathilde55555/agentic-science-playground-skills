#!/usr/bin/env python3
"""rechart.py — redraw a chart from a data table that the paper actually prints.

    python3 scripts/rechart.py --data /app/work/table1.csv --spec /app/work/chart_spec.json

Why this exists: a slide should show the real evidence.  When the paper gives the
numbers in a table (or in a data file), the chart can be rebuilt exactly; when the
paper only gives a picture, the picture is cropped and shown as is — nothing is
redrawn from an image and nothing is invented.

chart_spec.json
    {"chart": "bar" | "line" | "scatter" | "box",
     "x": "column", "y": "column" or ["c1", "c2"], "yerr": "column or null",
     "xlabel": "...", "ylabel": "...", "title": "...",
     "source": "Table 1, p. 2", "out": "chart_table1.png"}

Every output records the plotted values, the source pointer and the fact that it is
a redrawn chart (`redrawn: true`) so the deck can label it honestly.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442"]


def load_table(path: Path) -> list[dict]:
    if path.suffix.lower() in (".json",):
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("rows", [])
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [dict(r) for r in csv.DictReader(f)]


def num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("-o", "--out-dir", default="/app/output/figures")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args(argv)

    rows = load_table(Path(args.data))
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    if not rows:
        print(json.dumps({"status": "failed", "reason": "data table is empty"}))
        return 2
    xcol = spec.get("x") or list(rows[0])[0]
    ycols = spec.get("y")
    ycols = [ycols] if isinstance(ycols, str) else (ycols or [c for c in rows[0] if c != xcol])
    xs = [str(r.get(xcol, "")) for r in rows]
    series = []
    for yc in ycols:
        ys = [num(r.get(yc)) for r in rows]
        if all(v is None for v in ys):
            print(json.dumps({"status": "failed", "reason": f"column {yc!r} has no numeric values"}))
            return 2
        series.append({"name": yc, "values": ys})
    err = spec.get("yerr")
    errs = [num(r.get(err)) for r in rows] if err else None

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as e:
        print(json.dumps({"status": "failed", "reason": f"matplotlib missing: {e}"}))
        return 2

    kind = (spec.get("chart") or "bar").lower()
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=args.dpi)
    if kind == "bar":
        width = 0.8 / max(1, len(series))
        for i, s in enumerate(series):
            vals = [v if v is not None else 0.0 for v in s["values"]]
            xs_i = range(len(xs))
            ax.bar([x + (i - (len(series) - 1) / 2) * width for x in xs_i], vals, width=width,
                   color=PALETTE[i % len(PALETTE)], label=s["name"], edgecolor="black", linewidth=0.4)
            if errs:
                ax.errorbar([x + (i - (len(series) - 1) / 2) * width for x in xs_i], vals,
                            yerr=errs, fmt="none", ecolor="black", capsize=2, lw=0.7)
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs)
    elif kind == "line":
        for i, s in enumerate(series):
            ax.plot(xs, [v if v is not None else float("nan") for v in s["values"]],
                    marker="o", ms=3.5, lw=1.4, color=PALETTE[i % len(PALETTE)], label=s["name"])
            if errs:
                ax.errorbar(xs, [v if v is not None else float("nan") for v in s["values"]],
                            yerr=errs, fmt="none", ecolor="black", capsize=2, lw=0.7)
    elif kind == "box":
        ax.boxplot([[v for v in s["values"] if v is not None] for s in series],
                   tick_labels=[s["name"] for s in series])
    else:  # scatter
        for i, s in enumerate(series):
            xs_n = [num(x) for x in xs]
            ax.scatter(xs_n if all(v is not None for v in xs_n) else xs,
                       s["values"], s=16, color=PALETTE[i % len(PALETTE)], label=s["name"])
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=8)
    ax.set_xlabel(spec.get("xlabel") or xcol)
    ax.set_ylabel(spec.get("ylabel") or (ycols[0] if len(ycols) == 1 else "value"))
    if spec.get("title"):
        ax.set_title(spec["title"], loc="left", fontsize=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    src = spec.get("source") or ""
    if src:
        ax.figure.text(0.01, 0.01, f"Redrawn from {src}", fontsize=7, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = spec.get("out") or f"chart_{Path(args.data).stem}.png"
    out = out_dir / name
    fig.savefig(out)
    plt.close(fig)

    rep_path = out_dir / "chart_report.json"
    rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.exists() else {"charts": []}
    rep["charts"] = [c for c in rep["charts"] if c.get("file") != name] + [{
        "file": name, "path": str(out), "chart": kind, "x": xcol, "y": ycols,
        "x_values": xs, "y_values": {s["name"]: s["values"] for s in series},
        "yerr": errs, "source": src, "redrawn": True,
        "note": "values copied from the printed table; nothing estimated from a picture",
    }]
    rep_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "chart": kind, "file": str(out),
                      "n_points": len(xs), "source": src}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
