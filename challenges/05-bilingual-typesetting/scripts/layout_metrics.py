#!/usr/bin/env python3
"""layout_metrics.py — estimate how much room a label needs and wrap it to fit.

Widths are estimated in em units (1 em = font size):
  * CJK / full-width characters: 1.00 em
  * ASCII: 0.55 em (0.32 for i l . , space: 0.30)
These are approximations used for PLANNING a wrap and a font size before the
image model renders anything; they never replace looking at the result.
"""
from __future__ import annotations

import unicodedata

NARROW = set("il.,;:'|!·")
WIDE_PUNCT = set("，。；：？！（）【】《》、")
NO_LINE_START = set("，。；：？！）】》%、.,;:?!)]}·…")
NO_LINE_END = set("（【《([{")
SUBSCRIPTS = set("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
SUPERSCRIPTS = set("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")


def char_width(ch: str) -> float:
    if ch in NARROW:
        return 0.30
    if ch == " ":
        return 0.30
    if ch in SUBSCRIPTS or ch in SUPERSCRIPTS:
        return 0.60
    eaw = unicodedata.east_asian_width(ch)
    if eaw in ("W", "F"):
        return 1.00
    if ch in WIDE_PUNCT:
        return 1.00
    if ch.isupper():
        return 0.64
    return 0.55


def text_width_em(text: str) -> float:
    return round(sum(char_width(c) for c in text), 3)


def is_cjk(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F") or ch in WIDE_PUNCT


def tokens(text: str):
    """Split into wrap tokens: CJK characters are single tokens, Latin words whole."""
    out, buf = [], ""
    for ch in text:
        if is_cjk(ch):
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        elif ch == " ":
            if buf:
                out.append(buf)
                buf = ""
            out.append(" ")
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def wrap_text(text: str, max_em: float) -> list[str]:
    """Greedy wrap by estimated width; CJK breaks anywhere, Latin on spaces.

    Respects simple line-breaking rules: no punctuation at line start, no
    opening bracket at line end.  A single over-long token is kept whole.
    """
    if not text:
        return [""]
    if text_width_em(text) <= max_em:
        return [text]
    lines, cur, cur_w = [], "", 0.0
    for tok in tokens(text):
        w = text_width_em(tok)
        if cur and cur_w + w > max_em:
            # avoid starting the next line with closing punctuation
            if tok and tok[0] in NO_LINE_START:
                cur += tok
                lines.append(cur.rstrip())
                cur, cur_w = "", 0.0
                continue
            # avoid ending the line with an opening bracket
            if cur and cur[-1] in NO_LINE_END:
                cur = cur[:-1]
                tok = cur[-1] + tok if cur else tok
            lines.append(cur.rstrip())
            cur, cur_w = ("" if tok == " " else tok), (0.0 if tok == " " else w)
        else:
            cur += tok
            cur_w += w
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [text]


def fit_font_size(text: str, box_w_px: float, box_h_px: float,
                  start_px: float, min_px: float) -> dict:
    """Find the largest font size (<= start_px, >= min_px) that fits the box.

    Strategy: try one line first; if the text is too wide, wrap into up to 3
    lines and shrink only as far as the minimum allows.
    """
    started = max(1.0, float(start_px))
    minimum = max(1.0, float(min_px))
    size = started
    while size >= minimum:
        for n_lines in (1, 2, 3):
            max_em = box_w_px / size
            lines = wrap_text(text, max_em)
            if len(lines) <= n_lines:
                line_h = size * 1.2
                if line_h * len(lines) <= box_h_px:
                    return {"font_px": round(size, 1), "lines": lines,
                            "n_lines": len(lines), "fits": True,
                            "line_height_px": round(line_h, 1),
                            "width_em": text_width_em(text)}
        size -= max(0.5, started * 0.04)
    lines = wrap_text(text, box_w_px / minimum)
    return {"font_px": round(minimum, 1), "lines": lines, "n_lines": len(lines),
            "fits": False, "line_height_px": round(minimum * 1.2, 1),
            "note": "does not fit at the minimum font size; enlarge the text box, "
                    "move the label outward with a leader line, or split it into two labels"}


def overlap(a, b) -> float:
    """Intersection area of two [x0, y0, x1, y1] boxes (0 if disjoint)."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return round((x1 - x0) * (y1 - y0), 2)


def check_overlaps(boxes: dict, protected: dict | None = None) -> dict:
    """Report overlapping label boxes and label/protected-region collisions."""
    names = list(boxes)
    pairs = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            area = overlap(boxes[names[i]], boxes[names[j]])
            if area > 0:
                pairs.append({"a": names[i], "b": names[j], "area_px2": area})
    hits = []
    for name, b in boxes.items():
        for pname, pb in (protected or {}).items():
            area = overlap(b, pb)
            if area > 0:
                hits.append({"label": name, "protected": pname, "area_px2": area})
    return {"label_pairs": pairs, "protected_hits": hits,
            "ok": not pairs and not hits}
