#!/usr/bin/env python3
"""svgkit.py — small SVG helpers shared by the renderer and the checker.

No third-party dependency: the whole pipeline emits plain SVG text, so the figures
stay editable in any editor and can be diffed in a text review.
"""
from __future__ import annotations

import html
import math
import re

W_EM = {"latin": 0.52, "cjk": 1.0}


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def n(v: float) -> str:
    """compact number formatting (2 decimals, no trailing zeros)"""
    s = f"{float(v):.3f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def text_width(text: str, size: float, weight: str = "normal") -> float:
    """Approximate rendered text width in px. CJK glyphs are one em, Latin ~0.52 em."""
    w = 0.0
    for ch in str(text):
        if ord(ch) > 0x2E80:
            w += W_EM["cjk"]
        elif ch in " .,:;'|!":
            w += 0.28
        elif ch.isupper():
            w += 0.62
        else:
            w += W_EM["latin"]
    if weight in ("bold", "600", "700"):
        w *= 1.05
    return w * size


def wrap_text(text: str, size: float, max_w: float, max_lines: int = 3) -> list[str]:
    """Greedy wrap on spaces for Latin and per character for CJK. Truncates with …"""
    text = str(text)
    lines, cur = [], ""
    tokens = re.findall(r"[\u4e00-\u9fff]|[^\s\u4e00-\u9fff]+|\s+", text)
    for tok in tokens:
        trial = cur + tok
        if text_width(trial.strip(), size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur.strip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.strip())
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines and text_width(lines[-1] + "…", size) > max_w and len(lines[-1]) > 2:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1] + "…"
    return lines or [""]


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(c)))):02X}" for c in rgb)


def mix(a: str, b: str, t: float) -> str:
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex([ra[i] + (rb[i] - ra[i]) * t for i in range(3)])


def luminance(h: str) -> float:
    r, g, b = (c / 255 for c in hex_to_rgb(h))
    f = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def is_light(h: str) -> bool:
    return luminance(h) > 0.5


def svg_open(w: float, h: float, title: str = "") -> list[str]:
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
             f'width="{n(w)}" height="{n(h)}" viewBox="0 0 {n(w)} {n(h)}">']
    if title:
        parts.append(f"  <title>{esc(title)}</title>")
    return parts


def arrow_marker_def(marker_id: str, color: str, size: float = 8.0) -> str:
    return (f'  <defs><marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="{n(size)}" markerHeight="{n(size)}" orient="auto-start-reverse">'
            f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{color}"/></marker></defs>')


def hline(x1: float, x2: float, y: float) -> float:
    return y


def dist(p, q) -> float:
    return math.hypot(q[0] - p[0], q[1] - p[1])
