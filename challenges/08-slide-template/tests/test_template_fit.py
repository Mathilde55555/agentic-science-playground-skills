#!/usr/bin/env python3
"""Tests for the template side of the skill: reading a template, filling its
layouts/placeholders, measuring the layout constraints, and checking that the
exported PDF still contains the slide text."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import template_inspect as ti  # noqa: E402
import fill_template as ft  # noqa: E402
import layout_audit as la  # noqa: E402
import export_parity as ep  # noqa: E402
import make_result as mr  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


td = Path(tempfile.mkdtemp())

# ---- a template to work with: the built-in python-pptx default ---------------
from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

template = td / "template.pptx"
prs = Presentation()
prs.save(template)

print("template_inspect")
prof = ti.profile_pptx(str(template))
check("layouts are listed", prof["n_layouts"] >= 8, prof["n_layouts"])
check("placeholders are listed with idx and geometry",
      any(p["idx"] == 0 for l in prof["layouts"] for p in l["placeholders"]),
      prof["layouts"][0])
check("placeholder geometry is present",
      any(p.get("geom") for l in prof["layouts"] for p in l["placeholders"]))
check("theme fonts are read", "major_latin" in prof["theme"].get("fonts", {}), prof["theme"])
check("theme colours are read", len(prof["theme"].get("colors", {})) >= 4, prof["theme"])
check("slide size is read", prof["slide_size_in"][0] > 5, prof["slide_size_in"])
lay_names = [l["name"] for l in prof["layouts"]]
check("a title layout exists", any("Title" in n for n in lay_names), lay_names)
check("a content layout exists", any("Content" in n for n in lay_names), lay_names)

print("fill_template")
outline = {"slides": [
    {"id": "S1", "type": "title", "section": "Title",
     "claim": "Iron-modified biochar removed 87.3% of nitrate",
     "bullets": ["Column study, three field sites"],
     "evidence": [{"kind": "section", "id": "Title", "page": 1}],
     "notes": "Open with the headline number and say what the audience will get."},
    {"id": "S2", "type": "claim", "section": "Introduction",
     "claim": "Conventional treatment leaves a brine",
     "bullets": ["Ion exchange leaves concentrate", "Native biochar adsorbs little"],
     "evidence": [{"kind": "section", "id": "Introduction", "page": 1}],
     "notes": "Frame the operational problem before showing any data."},
    {"id": "S3", "type": "figure", "section": "Results",
     "claim": "Removal reached 87.3% over 48 days",
     "bullets": ["48 days of operation"],
     "evidence": [{"kind": "figure", "id": "Fig. 1", "page": 2}],
     "notes": "Point at the gap between the curves rather than reading the numbers."},
]}
deck = td / "deck.pptx"
info, binding = ft.fill_with_pptx(outline, str(template), prof, None, deck)
check("one slide per outline slide", info["slides"] == 3, info)
check("layouts were actually used", bool(binding["layouts_used"]), binding["layouts_used"])
check("each slide records its layout",
      len({b["slide"] for b in binding["bindings"]}) == 3)
title_binds = [b for b in binding["bindings"] if b["content"] == "claim" and b.get("placeholder_idx") is not None]
check("titles are bound to a real placeholder", len(title_binds) >= 2,
      [b for b in binding["bindings"] if b["content"] == "claim"])
body_binds = [b for b in binding["bindings"] if b["content"] == "bullets" and b.get("placeholder_idx") is not None]
check("bullets are bound to a real placeholder", len(body_binds) >= 2, body_binds)
check("slide 1 uses the title layout",
      "Title Slide" in [b["layout"] for b in binding["bindings"] if b["slide"] == 1],
      binding["layouts_used"])
check("footer is created once per content slide",
      sum(1 for b in binding["bindings"] if b["content"] == "footer") >= 2)
check("notes were written", sum(1 for b in binding["bindings"] if b["content"] == "notes") == 3)
check("no layout warning for the default template", not binding["warnings"], binding["warnings"])

p2 = Presentation(str(deck))
check("deck opens and has 3 slides", len(p2.slides) == 3)
check("slide 1 keeps the template's title placeholder text",
      any("87.3%" in sh.text_frame.text for sh in p2.slides[0].shapes if sh.has_text_frame))
check("notes are in the notes pane",
      "headline number" in p2.slides[0].notes_slide.notes_text_frame.text)

print("layout_audit")
rep = la.audit_pptx(str(deck), str(template))
check("a clean deck passes the audit", rep["ok"] and rep["n_errors"] == 0, rep["issues"][:3])
check("every slide records its layout", all(s.get("layout") for s in rep["slides"]))

# -- a deliberately bad deck: overflowing text, distorted picture, tiny font ----
bad = td / "bad.pptx"
prs = Presentation()
s = prs.slides.add_slide(prs.slide_layouts[6])          # blank
tb = s.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(2.0), Inches(0.4))
tb.text_frame.text = "word " * 200
for p in tb.text_frame.paragraphs:
    for r in p.runs:
        r.font.size = Pt(18)
img = td / "wide.png"
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(4, 2)); ax.plot([1, 2, 3]); fig.savefig(img, dpi=80); plt.close(fig)
except Exception:
    img = None
if img and img.exists():
    s.shapes.add_picture(str(img), Inches(5), Inches(4), width=Inches(2), height=Inches(2))
small = s.shapes.add_textbox(Inches(0.5), Inches(6.5), Inches(3), Inches(0.3))
small.text_frame.text = "tiny"
for p in small.text_frame.paragraphs:
    for r in p.runs:
        r.font.size = Pt(7)
prs.save(bad)
rep_bad = la.audit_pptx(str(bad), None)
kinds = {i["kind"] for i in rep_bad["issues"]}
check("text overflow is detected", "text_overflow" in kinds, kinds)
check("a stretched picture is detected", "picture_distorted" in kinds, kinds)
check("tiny text is flagged", "font_too_small" in kinds, kinds)
check("an audited deck with errors reports ok=False", rep_bad["ok"] is False)

print("export_parity")
par = td / "renders"
rc = ep.main(["--deck", str(deck), "--out-dir", str(par), "-o", str(par / "export_parity.json")])
prep = json.loads((par / "export_parity.json").read_text(encoding="utf-8"))
check("PDF export runs", rc == 0, prep.get("warnings"))
check("page count matches the slides", prep["pdf_pages"] == prep["n_slides"], prep["pdf_pages"])
check("slide text survives the export", prep["min_recall"] >= 0.9, prep["min_recall"])
check("fonts are embedded", not prep["fonts_not_embedded"], prep["fonts_not_embedded"])
check("fonts are listed", len(prep["fonts"]) >= 1, prep["fonts"])

print("result.json wiring")
res = {"case_id": "c1", "status": "success", "slides": [], "evidence_map": [],
       "template_binding": {"layouts_used": {"Title Slide": 1}},
       "layout_audit": {"ok": True}, "export_parity": {"ok": True}, "uncertainty": []}
out = mr.apply_contract(dict(res), {"output_contract": ["case_id", "template_binding",
                                                        "layout", "export_check"]})
check("template_binding is kept", out["template_binding"]["layouts_used"])
check("layout maps to layout_audit", out["layout"] == {"ok": True})
check("export_check maps to export_parity", out["export_check"] == {"ok": True})

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL TEMPLATE FIT TESTS PASSED")
