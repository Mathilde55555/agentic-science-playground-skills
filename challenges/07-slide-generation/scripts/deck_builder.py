#!/usr/bin/env python3
"""deck_builder.py — turn the checked outline into an editable .pptx.

    python3 scripts/deck_builder.py --outline /app/work/outline.json \
            --paper /app/work/paper_text.json \
            [--template /input/template.pptx] [--figures-dir /app/output/figures] \
            -o /app/output/deck.pptx

Engine
    python-pptx (preferred, used to reuse the template's masters/layouts)
    pptx_min   (built-in, dependency free, used when python-pptx is missing)

What goes on a slide
    title            the slide claim, never a paragraph
    body             3-5 short bullets, auto font size from the body length
    figure / table   the extracted image if the file exists, plus a caption line with
                     the printed id and page ("Fig. 2 · p. 4")
    footer           "Evidence: Fig. 2, Table 1 · p. 4-5"
    speaker notes    the notes text, in the notes pane (not on the slide)

Every slide records what was placed so result.json can point at it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SLIDE_W, SLIDE_H = 13.333, 7.5
TITLE_PT, BODY_PT = 26.0, 16.0


def estimate_fit(text: str, w_in: float, h_in: float, pt: float) -> dict:
    cpl = max(8, int((w_in * 72) / (0.52 * pt)))
    lines = max(1, -(-len(text) // cpl))
    avail = max(1, int((h_in * 72) / (1.22 * pt)))
    return {"chars": len(text), "chars_per_line": cpl, "lines": lines,
            "lines_available": avail, "fits": lines <= avail}


def body_pt_for(bullets: list[str], w_in: float, h_in: float) -> float:
    for pt in (18.0, 17.0, 16.0, 15.0, 14.0, 13.0):
        total = sum(estimate_fit(b, w_in, h_in, pt)["lines"] for b in bullets) + len(bullets)
        if total <= estimate_fit("x" * 10 ** 6, w_in, h_in, pt)["lines_available"]:
            return pt
    return 12.0


def find_figure(outline_slide: dict, figures_dir: Path | None) -> str | None:
    """Match a slide's evidence to an image file in figures_dir.

    Figures match files named fig1.png / figure1b.png, tables match chart_table1.png
    (redrawn from the printed table).  The number is matched as a whole number, so
    Fig. 1 never picks up fig10.png and never picks up a chart drawn from Table 1.
    """
    if not figures_dir or not figures_dir.exists():
        return None
    files = sorted(figures_dir.iterdir())
    for e in (outline_slide.get("evidence") or []):
        kind = (e.get("kind") or "").lower()
        if kind not in ("figure", "table"):
            continue
        raw = str(e.get("id") or "")
        m = re.search(r"(\d+)([a-zA-Z]?)", raw)
        if not m:
            continue
        num, letter = m.group(1), m.group(2).lower()
        num_re = re.compile(rf"(?<!\d){num}(?!\d)")
        for f in files:
            stem = f.stem.lower()
            if kind == "table":
                if ("chart" in stem or "table" in stem) and num_re.search(stem):
                    return str(f)
            else:
                if stem.startswith("chart"):
                    continue
                if ("fig" in stem) and num_re.search(stem):
                    if letter and not re.search(rf"{num}{letter}", stem):
                        continue
                    return str(f)
    return None


# --------------------------------------------------------------------------- python-pptx
def build_with_pptx(outline: dict, template: str | None, figdir: Path | None,
                    out: Path) -> dict:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    if template and Path(template).exists():
        prs = Presentation(template)
        mode = "template"
    else:
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(SLIDE_W), Inches(SLIDE_H)
        mode = "blank"

    layouts = {l.name: l for l in prs.slide_layouts}

    def pick(*needles):
        for n in layouts:
            if any(k.lower() in n.lower() for k in needles):
                return layouts[n]
        return prs.slide_layouts[min(len(prs.slide_layouts) - 1, 1)] \
            if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]

    title_layout = pick("Title Slide", "Title Only", "Title")
    body_layout = pick("Title and Content", "Content", "Two Content", "Title and Content")

    W = prs.slide_width / 914400
    H = prs.slide_height / 914400
    info = {"engine": "python-pptx", "mode": mode, "template": template,
            "slide_w_in": round(W, 3), "slide_h_in": round(H, 3), "slides": []}

    for i, s in enumerate(outline.get("slides", []), start=1):
        is_title = (s.get("type") == "title") or i == 1
        layout = title_layout if is_title else body_layout
        slide = prs.slides.add_slide(layout)
        rec = {"index": i, "id": s.get("id"), "layout": layout.name, "warnings": []}

        # title
        title_ph = None
        for ph in slide.placeholders:
            if ph.placeholder_format.type is not None and "TITLE" in str(ph.placeholder_format.type):
                title_ph = ph
                break
        if title_ph is None:
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(W - 1.2), Inches(0.9))
            tf = tb.text_frame
        else:
            tf = title_ph.text_frame
        tf.text = str(s.get("claim") or "")
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(TITLE_PT if not is_title else 32)
                r.font.bold = True
        rec["title_pt"] = TITLE_PT if not is_title else 32

        # body
        bullets = [str(b) for b in (s.get("bullets") or [])]
        pic = find_figure(s, figdir)
        body_ph = None
        for ph in slide.placeholders:
            if ph is title_ph or ph.placeholder_format.type is None:
                continue
            tname = str(ph.placeholder_format.type)
            if any(k in tname for k in ("BODY", "OBJECT", "SUBTITLE", "TEXT")):
                body_ph = ph
                break
        if pic:
            w_in = round(W * 0.52, 2)
            h_in = round(H * 0.52, 2)
            slide.shapes.add_picture(pic, Inches(W - w_in - 0.55), Inches(1.5), width=Inches(w_in))
            rec["picture"] = pic
            box_w, box_h = W * 0.42, H - 2.6
            body_left, body_top = 0.55, 1.45
            if body_ph is not None:
                body_ph._element.getparent().remove(body_ph._element)
                body_ph = None
        elif is_title:
            box_w, box_h = (W - 2.0), 1.4
            body_left, body_top = 1.0, 4.3
        else:
            box_w, box_h = (W - 1.2), (H - 2.3)
            body_left, body_top = 0.6, 1.4

        pt = body_pt_for(bullets, box_w, box_h) if bullets else BODY_PT
        if bullets:
            if body_ph is not None:
                tf = body_ph.text_frame
                tf.clear()
                for k, b in enumerate(bullets):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    p.text = b
                    p.level = 0
                    for r in p.runs:
                        r.font.size = Pt(pt)
            else:
                tb = slide.shapes.add_textbox(Inches(body_left), Inches(body_top),
                                              Inches(box_w), Inches(box_h))
                tf = tb.text_frame
                tf.word_wrap = True
                for k, b in enumerate(bullets):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    p.text = "• " + b
                    for r in p.runs:
                        r.font.size = Pt(pt)
        rec["body_pt"] = pt

        # caption + evidence footer
        ev = s.get("evidence") or []
        ev_txt = "; ".join(f"{e.get('id')}" for e in ev if e.get("id"))
        pages = sorted({int(e["page"]) for e in ev if e.get("page")})
        caption = (f"{ev[0].get('id')} · p. {ev[0].get('page')}" if ev and ev[0].get("id") else "")
        if caption and pic:
            cb = slide.shapes.add_textbox(Inches(W - W * 0.52 - 0.55), Inches(H - 1.05),
                                          Inches(W * 0.5), Inches(0.35))
            cb.text_frame.text = caption
            for p in cb.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(11)
                    r.font.italic = True
        foot = ("Evidence: " + ev_txt + (f" · p. {', '.join(map(str, pages))}" if pages else "")) \
            if ev_txt else ""
        fb = slide.shapes.add_textbox(Inches(0.55), Inches(H - 0.5), Inches(W - 1.5), Inches(0.3))
        fb.text_frame.text = foot
        for p in fb.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(10)

        nb = slide.shapes.add_textbox(Inches(W - 1.1), Inches(H - 0.5), Inches(0.55), Inches(0.3))
        nb.text_frame.text = str(i)
        for p in nb.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(10)

        # notes
        notes = str(s.get("notes") or "")
        slide.notes_slide.notes_text_frame.text = notes
        rec["notes_chars"] = len(notes)

        # fit check
        if bullets:
            fit = estimate_fit(" ".join(bullets), box_w, box_h, pt)
            rec["fit"] = fit
            if not fit["fits"]:
                rec["warnings"].append("body text may overflow its box at the chosen size")
        info["slides"].append(rec)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    info["bytes"] = out.stat().st_size
    return info


# --------------------------------------------------------------------------- pptx_min
def build_with_min(outline: dict, template: str | None, figdir: Path | None,
                   out: Path) -> dict:
    import pptx_min as pm
    W, H = SLIDE_W, SLIDE_H
    accent, font, ea = "1F4E79", "Calibri", "Noto Sans CJK SC"
    theme_note = None
    if template and Path(template).exists():
        try:
            import zipfile
            import re as _re
            with zipfile.ZipFile(template) as z:
                names = [n for n in z.namelist() if n.startswith("ppt/theme/theme") and n.endswith(".xml")]
                if names:
                    xml = z.read(names[0]).decode("utf-8", "replace")
                    m = _re.search(r"<a:accent1>\s*<a:srgbClr val=\"([0-9A-Fa-f]{6})\"", xml)
                    accent = m.group(1) if m else accent
                    m = _re.search(r"<a:minorFont>\s*<a:latin typeface=\"([^\"]+)\"", xml)
                    font = m.group(1) if m else font
                    theme_note = "theme colours/fonts read from the template; template layouts not reused"
        except Exception as e:  # pragma: no cover
            theme_note = f"template theme unreadable: {e}"
    d = pm.Deck(width_in=W, height_in=H, title_pt=TITLE_PT, body_pt=BODY_PT,
                accent=accent, font=font, ea_font=ea)
    info = {"engine": "pptx_min", "mode": "template-theme" if theme_note else "blank",
            "template": template, "template_note": theme_note,
            "slide_w_in": W, "slide_h_in": H, "slides": []}
    for i, s in enumerate(outline.get("slides", []), start=1):
        sl = d.add_slide()
        sl.set_title(str(s.get("claim") or ""), 32 if i == 1 else TITLE_PT)
        bullets = [str(b) for b in (s.get("bullets") or [])]
        pic = find_figure(s, figdir)
        rec = {"index": i, "id": s.get("id"), "warnings": []}
        if pic:
            sl.add_picture(pic, W * 0.46, 1.35, W * 0.49, H * 0.55)
            rec["picture"] = pic
            box_w, box_h = W * 0.42, H - 2.6
            pt = body_pt_for(bullets, box_w, box_h) if bullets else BODY_PT
            sl.add_bullets(bullets, pt)
        else:
            pt = body_pt_for(bullets, W - 1.2, H - 2.3) if bullets else BODY_PT
            sl.add_bullets(bullets, pt)
        ev = s.get("evidence") or []
        ev_txt = "; ".join(f"{e.get('id')}" for e in ev if e.get("id"))
        pages = sorted({int(e["page"]) for e in ev if e.get("page")})
        if ev_txt:
            sl.add_footer("Evidence: " + ev_txt + (f" · p. {', '.join(map(str, pages))}" if pages else ""))
        sl.set_notes(str(s.get("notes") or ""))
        rec["body_pt"] = pt
        rec["notes_chars"] = len(str(s.get("notes") or ""))
        if bullets:
            fit = estimate_fit(" ".join(bullets), box_w if pic else W - 1.2,
                               box_h if pic else H - 2.3, pt)
            rec["fit"] = fit
            if not fit["fits"]:
                rec["warnings"].append("body text may overflow its box at the chosen size")
        info["slides"].append(rec)
    info["bytes"] = d.save(out)["bytes"]
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--paper", default="")
    ap.add_argument("--template", default="")
    ap.add_argument("--figures-dir", default="")
    ap.add_argument("-o", "--out", default="/app/output/deck.pptx")
    ap.add_argument("--info", default="")
    ap.add_argument("--engine", default="auto", choices=["auto", "pptx", "min"])
    args = ap.parse_args(argv)

    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    figdir = Path(args.figures_dir) if args.figures_dir else None
    out = Path(args.out)
    engine = args.engine
    if engine == "auto":
        try:
            import pptx  # noqa: F401
            engine = "pptx"
        except Exception:
            engine = "min"

    if engine == "pptx":
        try:
            info = build_with_pptx(outline, args.template or None, figdir, out)
        except Exception as e:
            info = build_with_min(outline, args.template or None, figdir, out)
            info["fallback_reason"] = f"python-pptx path failed: {type(e).__name__}: {e}"
    else:
        info = build_with_min(outline, args.template or None, figdir, out)

    info["outline"] = args.outline
    info["figures_dir"] = args.figures_dir or None
    if args.info or True:
        p = Path(args.info) if args.info else out.parent / "build_info.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    warns = sum(len(s["warnings"]) for s in info["slides"])
    print(json.dumps({"status": "ok", "engine": info["engine"], "mode": info["mode"],
                      "slides": len(info["slides"]), "bytes": info["bytes"],
                      "warnings": warns, "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
