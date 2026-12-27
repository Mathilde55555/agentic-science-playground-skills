#!/usr/bin/env python3
"""figcore.py — theme, palettes, font resolution, caption builder, export helpers.

Everything a figure needs that is not the plot itself: a colourblind-safe and
greyscale-distinguishable palette, a point-size floor, mm-based canvas sizes,
vector + 300 dpi export, and a caption that can be read on its own.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

# Okabe-Ito: colourblind-safe, seen in Nature methods recommendations
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7",
             "#E69F00", "#56B4E9", "#000000", "#999933"]
# markers / hatches cycling in the same order -> readable in greyscale
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
HATCHES = ["", "//", "..", "xx", "\\\\", "++", "oo", "--"]
LINESTYLES = ["-", "--", "-.", ":", (0, (3, 1, 1, 1)), (0, (5, 1))]

MM = 1 / 25.4  # mm -> inch
COLUMN_WIDTH_MM = {"single": 89.0, "1.5": 120.0, "double": 180.0}

MIN_FONT_PT = 7.0


# --------------------------------------------------------------------------- #
# contrast / greyscale
# --------------------------------------------------------------------------- #

def _srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    r, g, b = (_srgb_to_lin(x) for x in (r, g, b))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def grayscale_gap(palette) -> dict:
    """Minimum luminance gap between any two colours of the palette.

    A gap below 0.06 means two series can collapse to the same grey, so the
    caller must add a marker or hatch as a second channel.
    """
    lums = [(c, rel_luminance(c)) for c in palette]
    worst = (None, None, 9.9)
    for i in range(len(lums)):
        for j in range(i + 1, len(lums)):
            d = abs(lums[i][1] - lums[j][1])
            if d < worst[2]:
                worst = (lums[i][0], lums[j][0], d)
    if len(lums) < 2:
        return {"min_gap": None, "needs_secondary_channel": False, "pairs": []}
    pairs = [{"a": a, "b": b, "gap": round(d, 4)} for a, b, d in
             [(lums[i][0], lums[j][0], abs(lums[i][1] - lums[j][1]))
              for i in range(len(lums)) for j in range(i + 1, len(lums))]]
    return {"min_gap": round(worst[2], 4), "worst_pair": [worst[0], worst[1]],
            "needs_secondary_channel": worst[2] < 0.06, "pairs": pairs}


def contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = rel_luminance(c1), rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


# --------------------------------------------------------------------------- #
# fonts
# --------------------------------------------------------------------------- #

CJK_CANDIDATES = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
                  "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "SimHei",
                  "Microsoft YaHei", "Arial Unicode MS", "AR PL UMing CN"]
LATIN_CANDIDATES = ["DejaVu Sans", "Arial", "Helvetica", "Liberation Sans"]


def _available_fonts() -> set:
    return {f.name for f in font_manager.fontManager.ttflist}


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff\u3000-\u303f]", text or ""))


def resolve_font(need_cjk: bool = False) -> dict:
    """Pick a font family; report whether CJK glyphs are actually available."""
    avail = _available_fonts()
    cjk = next((f for f in CJK_CANDIDATES if f in avail), None)
    latin = next((f for f in LATIN_CANDIDATES if f in avail), None)
    if need_cjk:
        family = cjk or latin or "sans-serif"
    else:
        family = latin or cjk or "sans-serif"
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = [f for f in [family, latin, cjk] if f] + ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    return {"family": family, "cjk_font": cjk, "cjk_available": bool(cjk),
            "need_cjk": bool(need_cjk),
            "ok": (not need_cjk) or bool(cjk)}


# --------------------------------------------------------------------------- #
# theme
# --------------------------------------------------------------------------- #

def apply_theme(base_size: float = 8.0) -> dict:
    """Publication-ish rcParams: small but readable text, thin lines, no chartjunk."""
    base = max(base_size, MIN_FONT_PT)
    plt.rcParams.update({
        "font.size": base,
        "axes.titlesize": base + 1,
        "axes.labelsize": base,
        "xtick.labelsize": base - 1,
        "ytick.labelsize": base - 1,
        "legend.fontsize": base - 1,
        "figure.titlesize": base + 1,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "grid.linewidth": 0.4,
        "grid.alpha": 0.35,
        "grid.linestyle": ":",
        "lines.linewidth": 1.2,
        "lines.markersize": 4,
        "legend.frameon": False,
        "legend.handlelength": 1.6,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
        "pdf.fonttype": 42,      # TrueType embedded -> editable, no Type-3
        "ps.fonttype": 42,
        "svg.fonttype": "none",  # keep text as text in SVG
        "figure.dpi": 120,
    })
    return {"base_size_pt": base, "min_font_pt": MIN_FONT_PT,
            "spines": "top/right removed", "grid": "dotted, alpha 0.35"}


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #

def save_figure(fig, out_dir: Path, stem: str, formats=("pdf", "png"),
                dpi: int = 300, width_mm: float | None = None) -> list[dict]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for fmt in formats:
        p = out_dir / f"{stem}.{fmt}"
        fig.savefig(p, format=fmt, dpi=dpi if fmt in ("png", "tif", "tiff", "jpg") else None)
        files.append({"format": fmt, "file": str(p.name), "bytes": p.stat().st_size,
                      "dpi": dpi if fmt in ("png", "tif", "tiff", "jpg") else None,
                      "vector": fmt in ("pdf", "svg", "eps")})
    return files


def figure_size_mm(width_mm: float, height_mm: float = None, aspect: float = 0.72):
    """Canvas in inches from a target width in mm (journal column width)."""
    w = width_mm * MM
    h = (height_mm * MM) if height_mm else w * aspect
    return (w, h)


# --------------------------------------------------------------------------- #
# captions
# --------------------------------------------------------------------------- #

def build_caption(title: str, panel_n: dict, x_label: str, y_label: str,
                  error_bar: str | None, stats_sentence: str | None,
                  note: str | None = None) -> str:
    """Standalone caption: what is plotted, n, error bar meaning, test, units."""
    parts = [f"**{title}**"]
    desc = []
    if x_label and y_label:
        desc.append(f"x 轴为 {x_label}，y 轴为 {y_label}")
    elif y_label:
        desc.append(f"y 轴为 {y_label}")
    if panel_n:
        n_txt = "，".join(f"{k}: n={v}" for k, v in panel_n.items())
        desc.append(n_txt)
    if desc:
        parts.append("；".join(desc) + "。")
    if error_bar:
        parts.append(f"误差线表示 {error_bar}。")
    if stats_sentence:
        parts.append(stats_sentence if stats_sentence.endswith("。") else stats_sentence + "。")
    if note:
        parts.append(note)
    return " ".join(p.strip() for p in parts if p)


def check_caption(text: str, requires_error_bar: bool = True) -> dict:
    """Heuristics a caption must satisfy to stand alone."""
    problems = []
    if len(text) < 40:
        problems.append("caption shorter than 40 characters")
    if "n=" not in text and "n =" not in text:
        problems.append("caption does not state the sample size (n=)")
    if requires_error_bar and not re.search(r"误差线|error bar", text, re.I):
        problems.append("caption does not define the error bar")
    if not re.search(r"轴|axis", text, re.I):
        problems.append("caption does not name the axes")
    return {"ok": not problems, "problems": problems, "length": len(text),
            "requires_error_bar": bool(requires_error_bar)}


def axis_label(name: str, unit: str | None) -> str:
    """'hardness (mg/L)' style label; unit stays next to the quantity."""
    if unit:
        return f"{name} ({unit})"
    return name


def significance_stars(p: float | None) -> str:
    if p is None:
        return "ns"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"
