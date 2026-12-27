#!/usr/bin/env python3
"""make_result.py — assemble /app/output/result.json from the outline, the checks,
the build record and the render record.

    python3 scripts/make_result.py --outline /app/work/outline.json \
        --paper /app/work/paper_text.json --deck /app/output/deck.pptx \
        --outline-report /app/work/outline_lint.json \
        --number-report /app/output/number_check.json \
        --render-info /app/output/renders/render_info.json \
        --build-info /app/output/build_info.json -o /app/output/result.json

Only facts that exist on disk are claimed; missing files and failed checks land in
`uncertainty`, and `status` drops to partial/failed accordingly.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SYNONYMS = {
    "deck": "deck", "deck_path": "deck", "pptx": "deck", "output_deck": "deck",
    "slides": "slides", "slide_list": "slides", "outline": "slides",
    "evidence_map": "evidence_map", "evidence": "evidence_map", "sources": "evidence_map",
    "renders": "renders", "render": "renders", "preview": "renders",
    "status": "status", "case_id": "case_id", "summary": "summary",
    "checks": "checks", "verification": "checks", "uncertainty": "uncertainty",
    "notes": "uncertainty", "limitations": "uncertainty",
    "paper": "paper", "source_paper": "paper", "template": "template",
    "change_log": "change_log", "version_log": "versions", "versions": "versions",
    "revisions": "versions", "diff": "versions",
    "template_binding": "template_binding", "binding": "template_binding",
    "layout_audit": "layout_audit", "layout": "layout_audit",
    "export_parity": "export_parity", "export_check": "export_parity",
    "template_profile": "template", "layout_rules": "layout_audit",
}


def apply_contract(result: dict, case: dict) -> dict:
    contract = case.get("output_contract") or []
    if isinstance(contract, dict):
        contract = list(contract)
    mapped, missing = {}, []
    for key in contract:
        if key in result:
            continue
        src = SYNONYMS.get(str(key).lower())
        if src and src in result:
            result[key] = result[src]
            mapped[key] = src
        else:
            result[key] = None
            missing.append(key)
    for key in missing:
        result.setdefault("uncertainty", []).append(
            {"item": f"contract_field:{key}",
             "reason": "no matching section in result.json; fill it from the deck or outline"})
    result["output_contract"] = {"case_id": result.get("case_id"),
                                 "status": result.get("status"),
                                 "contract_keys": list(contract),
                                 "contract_mapping": mapped,
                                 "contract_missing": missing}
    return result


def load(path: str, default=None):
    p = Path(path) if path else None
    if p and p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--deck", default="/app/output/deck.pptx")
    ap.add_argument("--outline-report", default="")
    ap.add_argument("--number-report", default="")
    ap.add_argument("--render-info", default="")
    ap.add_argument("--build-info", default="")
    ap.add_argument("--figures-report", default="")
    ap.add_argument("--versions", default="", help="versions.json written by deck_edit.py")
    ap.add_argument("--binding", default="", help="template_binding.json from fill_template.py")
    ap.add_argument("--layout-audit", default="")
    ap.add_argument("--export-parity", default="")
    ap.add_argument("--template-profile", default="")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--notes", default="")
    ap.add_argument("-o", "--out", default="/app/output/result.json")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    outline = load(args.outline, {}) or {}
    paper = load(args.paper, {}) or {}
    lint = load(args.outline_report, {}) or {}
    num = load(args.number_report, {}) or {}
    render = load(args.render_info, {}) or {}
    build = load(args.build_info, {}) or {}
    figs = load(args.figures_report, {}) or {}
    vlog = load(args.versions, {}) or {}
    bind = load(args.binding, {}) or {}
    audit = load(args.layout_audit, {}) or {}
    parity = load(args.export_parity, {}) or {}
    tprof = load(args.template_profile, {}) or {}
    case = load(str(Path(args.input_dir) / "case.json"), {}) or {}

    uncertainty, change_log = [], []
    deck = Path(args.deck)
    deck_info = {"path": str(deck), "exists": deck.exists(),
                 "bytes": deck.stat().st_size if deck.exists() else 0,
                 "engine": build.get("engine"), "mode": build.get("mode"),
                 "template": build.get("template")}
    if not deck.exists():
        uncertainty.append({"item": "deck", "reason": "deck.pptx was not produced"})

    slides, evidence_map = [], []
    for i, s in enumerate(outline.get("slides", []), start=1):
        ev = s.get("evidence") or []
        slides.append({
            "index": i, "id": s.get("id"), "section": s.get("section"),
            "type": s.get("type"), "claim": s.get("claim"),
            "bullets": s.get("bullets") or [],
            "evidence": [{"kind": e.get("kind"), "id": e.get("id"), "page": e.get("page"),
                          "caption": (e.get("caption") or "")[:200]} for e in ev],
            "notes_chars": len(str(s.get("notes") or "")),
        })
        for e in ev:
            evidence_map.append({"slide": i, "slide_id": s.get("id"),
                                 "paper_item": e.get("id"), "page": e.get("page"),
                                 "kind": e.get("kind"),
                                 "caption": (e.get("caption") or "")[:200],
                                 "used_for": s.get("claim")})

    checks = {
        "template": {"mode": build.get("template_mode"), "layouts_used": bind.get("layouts_used"),
                     "n_bindings": len(bind.get("bindings") or []),
                     "n_textboxes_created": sum(1 for b in (bind.get("bindings") or [])
                                                if b.get("created_textbox")),
                     "warnings": bind.get("warnings")},
        "layout_audit": {"ok": audit.get("ok"), "errors": audit.get("n_errors"),
                         "warnings": audit.get("n_warnings"),
                         "issue_counts": audit.get("issue_counts")},
        "export_parity": {"ok": parity.get("ok"), "pdf_pages": parity.get("pdf_pages"),
                          "min_recall": parity.get("min_recall"),
                          "fonts_not_embedded": parity.get("fonts_not_embedded"),
                          "warnings": parity.get("warnings")},
        "outline": {"ok": lint.get("ok"), "errors": lint.get("n_errors"),
                    "warnings": lint.get("n_warnings"),
                    "detail": (lint.get("errors") or [])[:10] + (lint.get("warnings") or [])[:10]},
        "numbers": {"ok": num.get("ok"), "verified": num.get("n_verified"),
                    "rounded": num.get("n_rounded"), "unverified": num.get("n_unverified"),
                    "bad_refs": num.get("bad_refs_total")},
        "render": {"ok": render.get("ok"), "pages": render.get("pages"),
                   "png_count": len(render.get("png") or []),
                   "fonts_not_embedded": render.get("fonts_not_embedded"),
                   "warnings": render.get("warnings")},
        "figures": {"extracted": figs.get("n_extracted"),
                    "not_extracted": figs.get("n_not_extracted"),
                    "detail": figs.get("not_extracted")},
    }
    if audit.get("ok") is False:
        uncertainty.append({"item": "layout_audit",
                            "reason": f"{audit.get('n_errors')} layout error(s): "
                                      f"{audit.get('issue_counts')}"})
    if parity.get("ok") is False:
        uncertainty.append({"item": "export_parity",
                            "reason": f"PDF export warnings: {parity.get('warnings')}"})
    if build.get("template_mode") in ("none", "theme-only", None):
        uncertainty.append({"item": "template",
                            "reason": f"the template layouts were not used "
                                      f"(mode={build.get('template_mode')}); the deck uses "
                                      f"built-in or theme-only layout"})
    for key, label in (("outline", "outline lint"), ("numbers", "number provenance")):
        if checks[key]["ok"] is False:
            uncertainty.append({"item": label,
                                "reason": "the check reported problems; see checks." + key})
    if not num:
        uncertainty.append({"item": "numbers", "reason": "number provenance was not run"})
    if not render:
        uncertainty.append({"item": "render", "reason": "the PDF/PNG export was not checked"})
    if figs.get("n_not_extracted"):
        uncertainty.append({"item": "figures",
                            "reason": f"{figs['n_not_extracted']} figure(s) could not be cropped: "
                                      f"{figs.get('not_extracted')}"})
    uncertainty.append({"item": "visual_quality",
                        "reason": "overlap, cropping and legibility are checked by looking at "
                                  "the PNG previews, not automatically"})
    uncertainty.append({"item": "scientific_summary",
                        "reason": "the main-line narrative was written by the agent from the "
                                  "paper text; claim wording is not machine-verified, only the "
                                  "numbers and the figure/table pointers are"})

    status = "success"
    if not deck.exists() or checks["numbers"]["ok"] is False or \
            checks["outline"]["ok"] is False:
        status = "partial"
    if not deck.exists() and not render:
        status = "failed"

    change_log = [
        {"step": "extract_paper", "detail": f"{paper.get('n_pages')} page(s), "
                                             f"{len(paper.get('figures', []))} figure caption(s), "
                                             f"{len(paper.get('tables', []))} table caption(s)"},
        {"step": "outline", "detail": f"{len(slides)} slide(s), outline lint ok={lint.get('ok')}"},
        {"step": "build", "detail": f"engine={build.get('engine')}, mode={build.get('mode')}, "
                                    f"bytes={deck_info['bytes']}"},
        {"step": "render", "detail": f"pages={render.get('pages')}, png={len(render.get('png') or [])}"},
    ]

    result = {
        "case_id": case.get("case_id") or outline.get("case_id") or "unknown",
        "status": status,
        "language": outline.get("language") or case.get("language") or "en",
        "summary": (f"{len(slides)} editable slides from a {paper.get('n_pages')}-page paper; "
                    f"{len(evidence_map)} page-level evidence pointers; "
                    f"{checks['numbers']['verified']} numbers traced to the paper; "
                    f"rendered to {checks['render']['pages']} PDF page(s)."),
        "paper": {"path": paper.get("source"), "pages": paper.get("n_pages"),
                  "text_layer": paper.get("text_layer"),
                  "figures": [f["id"] for f in paper.get("figures", [])],
                  "tables": [t["id"] for t in paper.get("tables", [])],
                  "sections": [s["name"] for s in paper.get("sections", [])]},
        "template": {"path": build.get("template"), "mode": build.get("template_mode"),
                     "slide_size_in": (tprof.get("slide_size_in") or build.get("slide_size_in")),
                     "n_layouts": tprof.get("n_layouts"),
                     "theme_fonts": (tprof.get("theme") or {}).get("fonts"),
                     "theme_colors": (tprof.get("theme") or {}).get("colors"),
                     "layouts_used": bind.get("layouts_used"),
                     "n_placeholder_bindings": len(bind.get("bindings") or [])},
        "deck": deck_info,
        "slides": slides,
        "evidence_map": evidence_map,
        "renders": {"pdf": (render.get("pdf") or {}).get("file"), "pages": render.get("pages"),
                    "png": render.get("png") or [],
                    "fonts": [f.get("name") for f in (render.get("fonts") or [])]},
        "template_binding": {"layouts_used": bind.get("layouts_used"),
                             "bindings": (bind.get("bindings") or [])[:80],
                             "warnings": bind.get("warnings")},
        "layout_audit": {"ok": audit.get("ok"), "issue_counts": audit.get("issue_counts"),
                         "issues": (audit.get("issues") or [])[:40]},
        "export_parity": {"ok": parity.get("ok"), "pdf_pages": parity.get("pdf_pages"),
                          "min_recall": parity.get("min_recall"),
                          "fonts": [f.get("name") for f in (parity.get("fonts") or [])],
                          "fonts_not_embedded": parity.get("fonts_not_embedded"),
                          "warnings": parity.get("warnings")},
        "versions": [{"version": v.get("version"), "sha256": v.get("sha256"),
                      "created": v.get("created"), "reason": v.get("reason"),
                      "n_ops": v.get("n_ops"), "n_changed": v.get("n_changed"),
                      "errors": v.get("errors"),
                      "rolled_back_to": v.get("rolled_back_to")}
                     for v in (vlog.get("versions") or [])],
        "checks": checks,
        "change_log": change_log,
        "uncertainty": uncertainty,
    }
    if args.notes:
        result["notes"] = args.notes
    result = apply_contract(result, case)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None),
                   encoding="utf-8")
    print(json.dumps({"status": status, "out": str(out), "slides": len(slides),
                      "evidence_pointers": len(evidence_map),
                      "contract_missing": result["output_contract"]["contract_missing"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
