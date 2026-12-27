#!/usr/bin/env python3
"""fill_template.py — put the outline INTO the template: every slide is created
from one of the template's own layouts, its text goes into the layout's
placeholders, and the binding (slide -> layout -> placeholder -> master) is
written down so the inheritance can be checked afterwards.

    python3 scripts/fill_template.py --template /input/template.pptx \
        --outline /app/work/outline.json --profile /app/work/template_profile.json \
        --figures-dir /app/output/figures -o /app/output/deck.pptx \
        --binding /app/output/template_binding.json

What it does per slide
    * picks a layout by the slide role (title / section / content / figure)
    * title text -> the layout's title placeholder
    * bullets    -> the layout's body placeholder (or the subtitle placeholder on a
                    title slide), so the theme's font, size and colour are inherited
    * picture    -> the layout's picture placeholder when there is one (fill, not float)
    * footer     -> the layout's footer placeholder, slide number -> its number placeholder,
                    or a text box at the same geometry on every slide when the layout has none
    * notes      -> the notes pane

Without python-pptx the template's layouts cannot be instantiated, so the script says
so and falls back to the built-in writer (the deck is still produced, but the result
records template_mode="none" and the reason).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_builder as db  # noqa: E402

ROLE_RULES = {
    "title": ["title slide", "title only", "titelfolie", "cover"],
    "section": ["section header", "section", "titel"],
    "content": ["title and content", "content", "title, content", "title and body",
                "two content", "one content"],
    "figure": ["title and content", "content", "picture", "image", "figure"],
}
TITLE_HINTS = ("title", "cover", "封面")
BODY_TYPES = ("BODY", "OBJECT", "SUBTITLE", "TEXT")
PIC_TYPES = ("PICTURE", "OBJECT")


def pick_layout(layouts: list[dict], role: str) -> dict:
    names = ROLE_RULES.get(role, ROLE_RULES["content"])
    for needle in names:
        for lay in layouts:
            if needle in (lay.get("name") or "").lower():
                return lay
    # by placeholder structure
    if role == "title":
        cands = [l for l in layouts
                 if any("TITLE" in (p["type"] or "").upper() for p in l["placeholders"])
                 and any("SUBTITLE" in (p["type"] or "").upper() for p in l["placeholders"])]
    else:
        cands = [l for l in layouts
                 if any("TITLE" in (p["type"] or "").upper() for p in l["placeholders"])
                 and any(any(k in (p["type"] or "").upper() for k in BODY_TYPES)
                         for p in l["placeholders"])]
    if cands:
        return cands[0]
    return layouts[min(1, len(layouts) - 1)] if len(layouts) > 1 else layouts[0]


def fill_with_pptx(outline: dict, template: str, profile: dict, figdir: Path | None,
                   out: Path) -> tuple[dict, dict]:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation(template)
    geometries = {}
    bindings, warnings = [], []
    n_used = {}
    for i, s in enumerate(outline.get("slides", []), start=1):
        role = s.get("type") or ("title" if i == 1 else "content")
        role = {"title": "title", "section": "section", "summary": "content",
                "claim": "content", "figure": "figure", "table": "figure"}.get(role, "content")
        lay_prof = pick_layout(profile["layouts"], role)
        layout = prs.slide_layouts[lay_prof["index"]]
        n_used[layout.name] = n_used.get(layout.name, 0) + 1
        slide = prs.slides.add_slide(layout)

        by_type = {}
        for ph in slide.placeholders:
            t = str(ph.placeholder_format.type)
            by_type.setdefault(t, ph)

        def find(kind: str):
            for t, ph in by_type.items():
                if kind in t.upper():
                    return ph
            return None

        title_ph = find("TITLE")
        claim = str(s.get("claim") or "")
        if title_ph is not None:
            title_ph.text_frame.text = claim
            bindings.append({"slide": i, "shape": title_ph.name,
                             "placeholder_idx": title_ph.placeholder_format.idx,
                             "placeholder_type": str(title_ph.placeholder_format.type),
                             "layout": layout.name, "content": "claim",
                             "chars": len(claim)})
        else:
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.35),
                                          prs.slide_width / 914400 - 1.2, Inches(0.9))
            tb.text_frame.text = claim
            warnings.append(f"slide {i}: layout {layout.name!r} has no title placeholder; "
                            f"added a text box instead")
            bindings.append({"slide": i, "shape": tb.name, "placeholder_idx": None,
                             "placeholder_type": None, "layout": layout.name,
                             "content": "claim", "created_textbox": True})

        bullets = [str(b) for b in (s.get("bullets") or [])]
        pic = db.find_figure(s, figdir)
        body_ph = None
        for t, ph in by_type.items():
            if ph is title_ph:
                continue
            if any(k in t.upper() for k in BODY_TYPES) and "PICTURE" not in t.upper():
                body_ph = ph
                break
        pic_ph = None
        for t, ph in by_type.items():
            if "PICTURE" in t.upper():
                pic_ph = ph
                break

        if pic and pic_ph is not None:
            try:
                pic_ph.insert_picture(pic)
                bindings.append({"slide": i, "shape": pic_ph.name,
                                 "placeholder_idx": pic_ph.placeholder_format.idx,
                                 "placeholder_type": str(pic_ph.placeholder_format.type),
                                 "layout": layout.name, "content": "picture",
                                 "file": Path(pic).name, "native_placeholder": True})
                pic = None
            except Exception as e:
                warnings.append(f"slide {i}: picture placeholder failed ({e}); floating picture used")

        if pic and body_ph is not None:
            # narrow the template's body placeholder so the figure gets its own column
            # instead of covering the text (the placeholder is still the template's own)
            W_in = prs.slide_width / 914400
            new_w = Inches(round(W_in * 0.44, 2))
            if body_ph.width > new_w:
                _h, _t, _l = body_ph.height, body_ph.top, body_ph.left
                body_ph.width = new_w
                body_ph.height = _h
                body_ph.top, body_ph.left = _t, _l
                warnings.append(f"slide {i}: body placeholder narrowed to {W_in*0.44:.2f} in "
                                f"to leave a column for the figure")

        if bullets and body_ph is not None:
            tf = body_ph.text_frame
            tf.clear()
            for k, b in enumerate(bullets):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                p.text = b
                p.level = 0
            bindings.append({"slide": i, "shape": body_ph.name,
                             "placeholder_idx": body_ph.placeholder_format.idx,
                             "placeholder_type": str(body_ph.placeholder_format.type),
                             "layout": layout.name, "content": "bullets",
                             "n_bullets": len(bullets)})
        elif bullets:
            box = slide.shapes.add_textbox(Inches(0.6), Inches(1.5),
                                           prs.slide_width / 914400 - 1.2,
                                           prs.slide_height / 914400 - 2.4)
            box.text_frame.word_wrap = True
            for k, b in enumerate(bullets):
                p = box.text_frame.paragraphs[0] if k == 0 else box.text_frame.add_paragraph()
                p.text = "• " + b
            warnings.append(f"slide {i}: layout {layout.name!r} has no body placeholder; "
                            f"bullets written to a text box")
            bindings.append({"slide": i, "shape": box.name, "placeholder_idx": None,
                             "placeholder_type": None, "layout": layout.name,
                             "content": "bullets", "created_textbox": True})

        if pic:
            W_in = prs.slide_width / 914400
            if body_ph is not None:
                x_in = round(body_ph.left / 914400 + body_ph.width / 914400 + 0.35, 2)
                y_in = round(body_ph.top / 914400, 2)
                w_in = round(W_in - x_in - 0.5, 2)
            else:
                x_in, y_in, w_in = round(W_in * 0.52, 2), 1.4, round(W_in * 0.44, 2)
            slide.shapes.add_picture(pic, Inches(x_in), Inches(y_in), width=Inches(w_in))
            bindings.append({"slide": i, "shape": Path(pic).name, "placeholder_idx": None,
                             "placeholder_type": None, "layout": layout.name,
                             "content": "picture", "file": Path(pic).name,
                             "native_placeholder": False})

        # footer / slide number -------------------------------------------------
        ev = s.get("evidence") or []
        ev_txt = "; ".join(f"{e.get('id')}" for e in ev if e.get("id"))
        pages = sorted({int(e["page"]) for e in ev if e.get("page")})
        footer = ("Evidence: " + ev_txt + (f" · p. {', '.join(map(str, pages))}" if pages else "")
                  ) if ev_txt else ""
        ftl_ph, num_ph = find("FOOTER"), find("SLIDE_NUMBER")
        if ftl_ph is not None:
            ftl_ph.text_frame.text = footer
        if num_ph is not None:
            try:
                num_ph.text_frame.text = str(i)
            except Exception:
                pass
        if ftl_ph is None or num_ph is None:
            geo = geometries.setdefault("footer", (0.55, prs.slide_height / 914400 - 0.55,
                                                   prs.slide_width / 914400 - 1.9, 0.3))
            if ftl_ph is None and footer:
                fb = slide.shapes.add_textbox(Inches(geo[0]), Inches(geo[1]),
                                              Inches(geo[2]), Inches(geo[3]))
                fb.text_frame.text = footer
                for p in fb.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)
                bindings.append({"slide": i, "shape": fb.name, "placeholder_idx": None,
                                 "placeholder_type": None, "layout": layout.name,
                                 "content": "footer", "created_textbox": True})
            if num_ph is None:
                geon = geometries.setdefault("number", (prs.slide_width / 914400 - 1.05,
                                                        prs.slide_height / 914400 - 0.55, 0.55, 0.3))
                nb = slide.shapes.add_textbox(Inches(geon[0]), Inches(geon[1]),
                                              Inches(geon[2]), Inches(geon[3]))
                nb.text_frame.text = str(i)
                for p in nb.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)
                bindings.append({"slide": i, "shape": nb.name, "placeholder_idx": None,
                                 "placeholder_type": None, "layout": layout.name,
                                 "content": "slide_number", "created_textbox": True})

        notes = str(s.get("notes") or "")
        slide.notes_slide.notes_text_frame.text = notes
        bindings.append({"slide": i, "shape": "(notes)", "placeholder_idx": None,
                         "placeholder_type": "NOTES", "layout": layout.name,
                         "content": "notes", "chars": len(notes)})

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    info = {"status": "ok", "engine": "python-pptx", "template": template,
            "template_mode": "layouts", "slides": len(outline.get("slides", [])),
            "layouts_used": n_used, "warnings": warnings,
            "slide_size_in": [round(prs.slide_width / 914400, 3),
                              round(prs.slide_height / 914400, 3)],
            "bytes": out.stat().st_size}
    binding = {"template": template, "n_slides": info["slides"],
               "layouts_used": n_used, "theme": profile.get("theme", {}),
               "bindings": bindings, "warnings": warnings}
    return info, binding


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", default="")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--profile", default="")
    ap.add_argument("--paper", default="")
    ap.add_argument("--figures-dir", default="")
    ap.add_argument("-o", "--out", default="/app/output/deck.pptx")
    ap.add_argument("--info", default="")
    ap.add_argument("--binding", default="")
    args = ap.parse_args(argv)

    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    figdir = Path(args.figures_dir) if args.figures_dir else None
    out = Path(args.out)
    info_path = Path(args.info) if args.info else out.parent / "build_info.json"
    bind_path = Path(args.binding) if args.binding else out.parent / "template_binding.json"

    template = args.template
    profile = {}
    if template and Path(template).exists():
        if args.profile and Path(args.profile).exists():
            profile = json.loads(Path(args.profile).read_text(encoding="utf-8"))
        else:
            import template_inspect as ti
            try:
                profile = ti.profile_pptx(template)
            except Exception:
                profile = ti.profile_xml(template)
        try:
            info, binding = fill_with_pptx(outline, template, profile, figdir, out)
        except Exception as e:
            info = db.build_with_min(outline, template, figdir, out)
            info["template_mode"] = "theme-only"
            info["fallback_reason"] = f"template layout fill failed: {type(e).__name__}: {e}"
            binding = {"template": template, "n_slides": info.get("slides", 0),
                       "layouts_used": {}, "bindings": [],
                       "warnings": [info["fallback_reason"]]}
    else:
        info = db.build_with_min(outline, None, figdir, out)
        info["template_mode"] = "none"
        binding = {"template": None, "n_slides": info.get("slides", 0), "layouts_used": {},
                   "bindings": [], "warnings": ["no template given: built-in layout used"]}
        info.setdefault("warnings", [])
        info["warnings"] = list(info.get("warnings") or []) + ["no template given"]

    info_path.parent.mkdir(parents=True, exist_ok=True)
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    bind_path.parent.mkdir(parents=True, exist_ok=True)
    bind_path.write_text(json.dumps(binding, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": info.get("status", "ok"), "engine": info.get("engine"),
                      "template_mode": info.get("template_mode"),
                      "slides": info.get("slides"), "layouts_used": binding.get("layouts_used"),
                      "warnings": len(info.get("warnings") or [])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
