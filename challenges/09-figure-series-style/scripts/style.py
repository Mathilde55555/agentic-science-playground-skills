#!/usr/bin/env python3
"""style.py — the single style configuration every figure in the series is drawn with.

    python3 scripts/style.py --emit -o /app/work/style.json      # write the default theme
    python3 scripts/style.py --check /app/work/style.json        # validate a style file

One file holds: the canvas and margin, the colour palette (named roles, not literal
hex values sprinkled through the figures), the typography ladder (font stack + one
size per semantic level), stroke widths, node geometry and grid spacing, legend and
arrow metrics.  Figures never set colours or font sizes themselves — they name a
role or a level, so a change here propagates to the whole series.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT = {
    "name": "journal-clean",
    "version": "1.0",
    "canvas": {"margin": 28, "bg": "#FFFFFF",
               "border": {"color": "#DCE3EA", "width": 1.0, "rx": 14}},
    "palette": {
        "ink": "#1F2933", "ink_soft": "#52606D", "grid": "#D9DEE5", "paper": "#F5F7FA",
        "roles": {"stage": "#0072B2", "material": "#009E73", "energy": "#D55E00",
                  "product": "#CC79A7", "data": "#4C72B0", "warning": "#E69F00",
                  "neutral": "#7B8794", "water": "#56B4E9"},
    },
    "typography": {
        "family": ["Noto Sans CJK SC", "Source Sans Pro", "DejaVu Sans", "Arial", "sans-serif"],
        "ladder": {"title": 20, "panel": 15, "label": 12, "annotation": 10.5,
                   "legend": 11, "micro": 9},
        "weights": {"title": "bold", "panel": "bold", "label": "normal"},
        "color_roles": {"title": "ink", "panel": "ink", "label": "ink",
                        "annotation": "ink_soft", "legend": "ink", "micro": "ink_soft"},
    },
    "stroke": {"node": 1.4, "connector": 1.6, "frame": 1.0, "thin": 1.0, "dash": "5 4"},
    "node": {"w": 168, "h": 96, "gap_x": 56, "gap_y": 40, "rx": 12,
             "icon_box": 40, "label_pad": 8, "text_pad": 6, "tint": 0.12},
    "panel": {"gap": 18, "pad": 8},
    "legend": {"swatch": 14, "gap": 18, "row_h": 22},
    "arrow": {"size": 8},
    "rules": {"max_label_lines": 2, "min_font": 9, "fit_step": 0.5,
              "edge_pad": 4, "text_pad": 6},
}


def deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    style = deep_merge(DEFAULT, {})
    if path:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"style file not found: {p}")
        style = deep_merge(style, json.loads(p.read_text(encoding="utf-8")))
    if overrides:
        style = deep_merge(style, overrides)
    return style


def font_family(style: dict) -> str:
    fams = style["typography"]["family"]
    return ", ".join("'%s'" % f if " " in f and f not in ("sans-serif", "serif") else f
                     for f in fams)


def role_color(style: dict, name: str) -> str:
    """Resolve a role name (or pass a literal #hex through)."""
    if isinstance(name, str) and name.startswith("#"):
        return name
    roles = style["palette"]["roles"]
    if name in roles:
        return roles[name]
    if name in style["palette"]:
        return style["palette"][name]
    raise KeyError(f"unknown colour role: {name!r}")


def all_colors(style: dict) -> set[str]:
    out = {style["canvas"]["bg"], style["canvas"]["border"]["color"],
           style["palette"]["ink"], style["palette"]["ink_soft"],
           style["palette"]["grid"], style["palette"]["paper"]}
    out |= set(style["palette"]["roles"].values())
    return {c.upper() for c in out}


def size_for(style: dict, level: str) -> float:
    ladder = style["typography"]["ladder"]
    if level in ladder:
        return float(ladder[level])
    raise KeyError(f"unknown type level: {level!r}")


def validate(style: dict) -> list[str]:
    problems = []
    for key in ("canvas", "palette", "typography", "stroke", "node"):
        if key not in style:
            problems.append(f"missing section: {key}")
    if problems:
        return problems
    for name, size in style["typography"]["ladder"].items():
        if not isinstance(size, (int, float)) or size <= 0:
            problems.append(f"ladder size for {name!r} is not a positive number")
        if size < style["rules"]["min_font"]:
            problems.append(f"ladder size {name}={size} is below min_font "
                            f"{style['rules']['min_font']}")
    for name, col in style["palette"]["roles"].items():
        if not (isinstance(col, str) and col.startswith("#") and len(col) == 7):
            problems.append(f"palette role {name!r} is not a #RRGGBB colour: {col!r}")
    for key in ("title", "label", "annotation"):
        if key not in style["typography"]["color_roles"]:
            problems.append(f"typography.color_roles has no entry for {key!r}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--emit", action="store_true", help="write the default style")
    ap.add_argument("--check", default="", help="validate a style file")
    ap.add_argument("-o", "--out", default="/app/work/style.json")
    args = ap.parse_args(argv)
    if args.check:
        st = load(args.check)
        probs = validate(st)
        print(json.dumps({"status": "ok" if not probs else "failed", "problems": probs,
                          "roles": sorted(st["palette"]["roles"]),
                          "ladder": st["typography"]["ladder"]}, ensure_ascii=False, indent=2))
        return 0 if not probs else 1
    if args.emit:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(DEFAULT, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"status": "ok", "out": str(out), "name": DEFAULT["name"]}))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
