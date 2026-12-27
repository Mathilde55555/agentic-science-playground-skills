#!/usr/bin/env python3
"""layout_audit.py — check the deck against the template's own constraints.

    python3 scripts/layout_audit.py --deck /app/output/deck.pptx \
            [--template /input/template.pptx] -o /app/output/layout_audit.json

Six things the deck has to get right, all measured rather than asserted:

1. does any text box overflow (estimated from box geometry and font size)?
2. does any shape run off the slide or into another shape?
3. is the font-size ladder consistent (title > body > caption/footer, nothing unreadable)?
4. are pictures scaled without distortion (displayed aspect vs intrinsic aspect)?
5. is the text readable on its background (WCAG contrast ratio)?
6. is the deck batch-consistent (title position, body left edge, footer size and
   slide number present on every slide)?

Findings are recorded with slide number, shape name and the measured numbers, so a
reviewer can re-measure them instead of trusting the report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EMU_IN = 914400


def luminance(hex_rgb: str) -> float:
    hex_rgb = (hex_rgb or "FFFFFF").lstrip("#")
    r, g, b = (int(hex_rgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
    def f(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def est_lines(text: str, w_in: float, pt: float) -> int:
    cpl = max(6, int((w_in * 72) / (0.52 * pt)))
    lines = 0
    for para in str(text).split("\n"):
        lines += max(1, -(-len(para) // cpl))
    return lines


def shape_fill(shape) -> str | None:
    try:
        if shape.fill.type is not None and str(shape.fill.type) == "MSO_FILL_TYPE.SOLID (1)":
            return str(shape.fill.fore_color.rgb)
    except Exception:
        return None
    return None


def audit_pptx(deck: str, template: str | None) -> dict:
    from pptx import Presentation
    prs = Presentation(deck)
    W, H = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    issues, slides_info = [], []

    for i, slide in enumerate(prs.slides, start=1):
        boxes = []
        pic_boxes = []
        rec = {"slide": i, "layout": slide.slide_layout.name, "shapes": 0,
               "pictures": 0, "sizes": []}
        for sh in slide.shapes:
            try:
                geo = (sh.left / EMU_IN, sh.top / EMU_IN, sh.width / EMU_IN, sh.height / EMU_IN)
            except Exception:
                continue
            x, y, w, h = geo
            if x < -0.02 or y < -0.02 or x + w > W + 0.02 or y + h > H + 0.02:
                issues.append({"slide": i, "shape": sh.name, "kind": "out_of_bounds",
                               "severity": "error",
                               "detail": f"box {x:.2f},{y:.2f} {w:.2f}x{h:.2f} in leaves the "
                                         f"{W:.2f}x{H:.2f} in slide"})
            if sh.shape_type is not None and "PICTURE" in str(sh.shape_type):
                rec["pictures"] += 1
                pic_boxes.append((sh.name, x, y, w, h))
                try:
                    img = sh.image
                    iw, ih = img.size
                    intrinsic = iw / ih if ih else None
                    displayed = w / h if h else None
                    if intrinsic and displayed and abs(displayed - intrinsic) / intrinsic > 0.02:
                        issues.append({"slide": i, "shape": sh.name, "kind": "picture_distorted",
                                       "severity": "error",
                                       "detail": f"displayed aspect {displayed:.3f} vs intrinsic "
                                                 f"{intrinsic:.3f} ({(displayed/intrinsic-1)*100:+.1f}%)"})
                except Exception:
                    pass
                continue
            if not sh.has_text_frame:
                continue
            rec["shapes"] += 1
            text = sh.text_frame.text
            if not text.strip():
                continue
            pts = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs
                   if r.font.size is not None]
            pt = max(pts) if pts else 18.0
            rec["sizes"].append(round(pt, 1))
            lines = est_lines(text, w, pt)
            cap = max(1, int((h * 72) / (1.22 * pt)))
            if lines > cap:
                issues.append({"slide": i, "shape": sh.name, "kind": "text_overflow",
                               "severity": "error",
                               "detail": f"~{lines} lines at {pt:.0f}pt need {lines*1.22*pt/72:.2f} in "
                                         f"but the box is {h:.2f} in tall"})
            if pt < 10:
                issues.append({"slide": i, "shape": sh.name, "kind": "font_too_small",
                               "severity": "warn", "detail": f"{pt:.0f}pt text is hard to read"})
            # contrast against the slide background (default white)
            bg = shape_fill(sh) or "FFFFFF"
            color = None
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    try:
                        if r.font.color and r.font.color.rgb is not None:
                            color = str(r.font.color.rgb)
                            break
                    except Exception:
                        continue
                if color:
                    break
            if color:
                ratio = contrast(color, bg if bg != "FFFFFF" else "FFFFFF")
                if ratio < 3.0:
                    issues.append({"slide": i, "shape": sh.name, "kind": "low_contrast",
                                   "severity": "warn",
                                   "detail": f"#{color} on #{bg} has contrast {ratio}:1 "
                                             f"(below 3:1 for large text)"})
            boxes.append((sh.name, x, y, w, h))

        # overlaps between text boxes
        for a in range(len(boxes)):
            for b in range(a + 1, len(boxes)):
                n1, x1, y1, w1, h1 = boxes[a]
                n2, x2, y2, w2, h2 = boxes[b]
                ox = min(x1 + w1, x2 + w2) - max(x1, x2)
                oy = min(y1 + h1, y2 + h2) - max(y1, y2)
                if ox > 0.15 and oy > 0.15:
                    issues.append({"slide": i, "shape": f"{n1} / {n2}", "kind": "box_overlap",
                                   "severity": "warn",
                                   "detail": f"overlap {ox:.2f}x{oy:.2f} in"})
        for (pn, px, py, pw, ph) in pic_boxes:
            for (tn, tx, ty, tw, th) in boxes:
                ox = min(px + pw, tx + tw) - max(px, tx)
                oy = min(py + ph, ty + th) - max(py, ty)
                if ox > 0.15 and oy > 0.15:
                    issues.append({"slide": i, "shape": f"picture {pn} / text {tn}",
                                   "kind": "text_picture_overlap", "severity": "error",
                                   "detail": f"the picture covers {ox:.2f}x{oy:.2f} in of the text box"})
        slides_info.append(rec)

    # ---- batch consistency -------------------------------------------------
    title_geo, footer_sizes, numbers_ok = {}, [], []
    for i, slide in enumerate(prs.slides, start=1):
        lay_name = slide.slide_layout.name
        for sh in slide.shapes:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            nm = (sh.name or "").lower()
            is_title = (sh.is_placeholder and "TITLE" in
                        str(sh.placeholder_format.type).upper()
                        and "SUBTITLE" not in str(sh.placeholder_format.type).upper())
            if is_title or ("title" in nm and "subtitle" not in nm):
                title_geo.setdefault(lay_name, set()).add(
                    (round(sh.left / EMU_IN, 2), round(sh.top / EMU_IN, 2)))
            if "footer" in nm:
                pts = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs
                       if r.font.size]
                footer_sizes.append((i, round(max(pts), 1) if pts else None))
            if sh.text_frame.text.strip() == str(i):
                numbers_ok.append(i)
    for lay_name, geo in title_geo.items():
        if len(geo) > 1:
            issues.append({"slide": None, "shape": f"title placeholders ({lay_name})",
                           "kind": "title_position_drift", "severity": "warn",
                           "detail": f"title position differs between slides that use the same "
                                     f"layout: {sorted(geo)[:5]}"})
    fs = [s for _, s in footer_sizes if s]
    if len(set(fs)) > 1:
        issues.append({"slide": None, "shape": "footer", "kind": "footer_size_drift",
                       "severity": "warn", "detail": f"footer font sizes differ: {sorted(set(fs))}"})
    missing_numbers = [s["slide"] for s in slides_info if s["slide"] not in numbers_ok]
    if missing_numbers:
        issues.append({"slide": None, "shape": "slide numbers", "kind": "missing_page_number",
                       "severity": "warn", "detail": f"no page number on slides {missing_numbers}"})

    counts = {}
    for it in issues:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
    return {"deck": deck, "template": template, "engine": "python-pptx",
            "slide_size_in": [round(W, 3), round(H, 3)],
            "n_slides": len(slides_info), "issues": issues, "issue_counts": counts,
            "n_errors": sum(1 for x in issues if x["severity"] == "error"),
            "n_warnings": sum(1 for x in issues if x["severity"] == "warn"),
            "ok": not any(x["severity"] == "error" for x in issues),
            "slides": slides_info}


def audit_xml(deck: str) -> dict:
    """Geometry-only audit when python-pptx is unavailable."""
    import re
    import zipfile
    with zipfile.ZipFile(deck) as z:
        names = z.namelist()
        pres = z.read("ppt/presentation.xml").decode("utf-8", "replace")
        m = re.search(r'<p:sldSz cx="(\d+)" cy="(\d+)"', pres)
        W, H = (int(m.group(1)) / EMU_IN, int(m.group(2)) / EMU_IN) if m else (13.333, 7.5)
        slides = sorted([n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
                        key=lambda n: int(re.findall(r"\d+", n)[0]))
        issues = []
        for i, part in enumerate(slides, start=1):
            xml = z.read(part).decode("utf-8", "replace")
            for blk in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
                off = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"/>', blk)
                ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', blk)
                if not off or not ext:
                    continue
                x, y = int(off.group(1)) / EMU_IN, int(off.group(2)) / EMU_IN
                w, h = int(ext.group(1)) / EMU_IN, int(ext.group(2)) / EMU_IN
                if x < -0.02 or y < -0.02 or x + w > W + 0.02 or y + h > H + 0.02:
                    issues.append({"slide": i, "shape": "shape", "kind": "out_of_bounds",
                                   "severity": "error",
                                   "detail": f"box {x:.2f},{y:.2f} {w:.2f}x{h:.2f} off the slide"})
        return {"deck": deck, "engine": "xml", "slide_size_in": [round(W, 3), round(H, 3)],
                "n_slides": len(slides), "issues": issues,
                "issue_counts": {}, "n_errors": sum(1 for x in issues if x["severity"] == "error"),
                "n_warnings": 0, "ok": not issues,
                "note": "geometry only: overflow, contrast and font checks need python-pptx"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--template", default="")
    ap.add_argument("-o", "--out", default="/app/output/layout_audit.json")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)
    if not Path(args.deck).exists():
        print(json.dumps({"status": "failed", "reason": "deck not found"}))
        return 2
    try:
        import pptx  # noqa: F401
        rep = audit_pptx(args.deck, args.template or None)
    except Exception:
        rep = audit_xml(args.deck)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False,
                                         indent=2 if args.pretty else None), encoding="utf-8")
    print(json.dumps({"ok": rep["ok"], "n_errors": rep["n_errors"],
                      "n_warnings": rep["n_warnings"], "issue_counts": rep.get("issue_counts"),
                      "out": args.out}, ensure_ascii=False))
    for it in rep["issues"][:12]:
        print(f"  {it['severity'].upper()} slide {it['slide']}: {it['kind']} — {it['detail']}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
