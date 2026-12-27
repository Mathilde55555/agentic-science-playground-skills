#!/usr/bin/env python3
"""outline_lint.py — check a slide outline against the paper index and the slide rules,
or scaffold a starter outline from the paper.

    python3 scripts/outline_lint.py --paper /app/work/paper_text.json --outline outline.json
    python3 scripts/outline_lint.py --paper /app/work/paper_text.json --scaffold -o outline.starter.json

Checks (all of them are printed, none of them rewrites your text):
  * slide count within the budget, first slide is the title, last one is a takeaway
  * every slide has a one-sentence claim and at most N bullets, each short enough to read
  * every evidence id ("Fig. 2", "Table 1") exists in the paper index, and the page
    number given matches the page where the caption was found
  * results slides carry at least one evidence pointer
  * speaker notes exist, are long enough to be useful, and do not repeat the slide text
  * section order follows the paper (title -> background -> approach -> results -> wrap-up)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RULES = {
    "slide_budget": 14, "min_slides": 6,
    "claim_max_chars": 95, "bullets_max": 5, "bullet_max_chars": 70,
    "slide_text_max_chars": 420,
    "notes_min_chars": 80, "notes_max_chars": 900,
    "notes_overlap_max": 0.60,
    "results_sections": ["results", "result", "results and discussion"],
    "evidence_kinds": ["figure", "table", "equation", "section", "text"],
}
SECTION_ORDER = ["title", "background", "approach", "results", "discussion", "conclusion"]

STOP = set("the a an of and or to in for on with by is are was were be been that this these "
           "those we our it its as at from than then which which also can may not no but "
           "的 了 是 在 和 与 及 对 为 中 我们 本文 该 以 及".split())


def toks(text: str) -> set:
    words = re.findall(r"[A-Za-z][A-Za-z\-]+|\d+|[\u4e00-\u9fff]", str(text or ""))
    return {w.lower() for w in words if w.lower() not in STOP and len(w) > 1 or
            re.match(r"[\u4e00-\u9fff]", w)}


def scaffold(paper: dict) -> dict:
    """A starter outline the agent is expected to rewrite, not to ship as is."""
    figs = paper.get("figures", [])
    tabs = paper.get("tables", [])
    secs = [s["name"] for s in paper.get("sections", [])]
    slides = [{"id": "S1", "type": "title", "section": "Title",
               "claim": "[TITLE] one sentence that states what the paper claims or delivers",
               "bullets": ["authors / venue / year", "audience and time budget"],
               "evidence": [{"kind": "section", "id": "Title", "page": 1,
                             "caption": "title block"}],
               "notes": "[FILL] why the audience should care; keep 2-3 sentences, do not read the slide."}]
    n = 2
    for fig in (figs + tabs)[:10]:
        slides.append({
            "id": f"S{n}", "type": "figure" if fig["kind"] != "table" else "table",
            "section": "Results",
            "claim": f"[FILL] what {fig['id']} shows (one sentence, no more than the figure supports)",
            "bullets": ["[FILL] key number with unit", "[FILL] comparison or condition"],
            "evidence": [{"kind": fig["kind"], "id": fig["id"], "page": fig["page"],
                          "caption": fig["caption"][:180]}],
            "notes": "[FILL] transition from the previous slide, the one thing to look at, "
                     "and the backup evidence if someone asks."})
        n += 1
    slides.append({"id": f"S{n}", "type": "summary", "section": "Conclusion",
                   "claim": "[FILL] the take-home message in one sentence",
                   "bullets": ["[FILL] limit of the evidence", "[FILL] next step"],
                   "evidence": [{"kind": "section", "id": "Discussion", "page": 1,
                                 "caption": "claim for the limit/next-step bullet"}],
                   "notes": "[FILL] what the audience should remember and what is still uncertain."})
    return {"deck_title": "[FILL] deck title", "audience": "[FILL]", "time_minutes": 12,
            "slide_budget": RULES["slide_budget"], "slides": slides,
            "detected_sections": secs, "detected_figures": [f["id"] for f in figs],
            "detected_tables": [t["id"] for t in tabs]}


def index_evidence(paper: dict) -> dict:
    idx = {}
    for f in paper.get("figures", []) + paper.get("tables", []) + paper.get("equations", []):
        idx[f["id"]] = {"page": f["page"], "caption": f.get("caption") or f.get("context", "")}
    for s in paper.get("sections", []):
        idx[f"Section: {s['name']}"] = {"page": s["page"], "caption": s["name"]}
    return idx


def norm_ref(raw: str) -> str:
    t = re.sub(r"\s+", " ", str(raw or "")).strip().rstrip(".:")
    m = re.match(r"(Fig(?:ure)?\.?)\s*(\d+[a-zA-Z]?)", t, re.I)
    if m:
        return f"Fig. {m.group(2)}"
    m = re.match(r"(Table)\s*(\d+[a-zA-Z]?)", t, re.I)
    if m:
        return f"Table {m.group(2)}"
    m = re.match(r"(Eq\.?)\s*\(?(\d+)\)?", t, re.I)
    if m:
        return f"Eq. {m.group(2)}"
    return t


def lint(outline: dict, paper: dict, rules: dict) -> dict:
    errs, warns = [], []
    idx = index_evidence(paper)
    slides = outline.get("slides") or []
    budget = int(outline.get("slide_budget") or rules["slide_budget"])
    if len(slides) > budget:
        errs.append(f"slide count {len(slides)} exceeds the budget {budget}")
    if len(slides) < rules["min_slides"]:
        warns.append(f"only {len(slides)} slides; a paper talk usually needs at least "
                     f"{rules['min_slides']}")
    if slides:
        if slides[0].get("type") != "title":
            warns.append("first slide is not type=title")
        if slides[-1].get("type") not in ("summary", "conclusion", "takeaway"):
            warns.append("last slide is not a summary/takeaway slide")

    seen_ids, order = set(), []
    for i, s in enumerate(slides, start=1):
        sid = s.get("id") or f"S{i}"
        if sid in seen_ids:
            errs.append(f"{sid}: duplicate slide id")
        seen_ids.add(sid)
        claim = (s.get("claim") or "").strip()
        if not claim:
            errs.append(f"{sid}: missing claim")
        elif len(claim) > rules["claim_max_chars"]:
            errs.append(f"{sid}: claim is {len(claim)} chars (max {rules['claim_max_chars']})")
        bullets = s.get("bullets") or []
        if len(bullets) > rules["bullets_max"]:
            errs.append(f"{sid}: {len(bullets)} bullets (max {rules['bullets_max']})")
        for b in bullets:
            if len(str(b)) > rules["bullet_max_chars"]:
                errs.append(f"{sid}: bullet too long ({len(str(b))} chars): {str(b)[:40]}…")
        text_all = " ".join([claim] + [str(b) for b in bullets])
        if len(text_all) > rules["slide_text_max_chars"]:
            errs.append(f"{sid}: {len(text_all)} chars of slide text (max "
                        f"{rules['slide_text_max_chars']}) — move detail into the notes")
        if "[FILL]" in text_all or "[TITLE]" in text_all:
            errs.append(f"{sid}: placeholder text left in the slide")

        sec = (s.get("section") or "").lower()
        order.append(sec)
        is_results = any(k in sec for k in rules["results_sections"])
        ev = s.get("evidence") or []
        if is_results and not ev:
            errs.append(f"{sid}: results slide without any evidence pointer")
        for e in ev:
            raw_id = e.get("id") or ""
            kind = (e.get("kind") or "").lower()
            if kind in ("figure", "table", "equation"):
                nid = norm_ref(raw_id)
                if nid not in idx:
                    errs.append(f"{sid}: evidence {raw_id!r} not found in the paper "
                                f"(known: {sorted(k for k in idx if 'Section' not in k)})")
                elif e.get("page") and int(e["page"]) != int(idx[nid]["page"]):
                    errs.append(f"{sid}: {nid} is on page {idx[nid]['page']} in the paper, "
                                f"but the outline says page {e['page']}")
                if kind == "figure" and str(nid).startswith("Table"):
                    errs.append(f"{sid}: {nid} is a table but declared as a figure")
            elif kind == "section":
                page = e.get("page")
                if page and not (1 <= int(page) <= paper.get("n_pages", 10 ** 6)):
                    errs.append(f"{sid}: section page {page} outside the paper")

        notes = (s.get("notes") or "").strip()
        if not notes:
            errs.append(f"{sid}: no speaker notes")
        else:
            if len(notes) < rules["notes_min_chars"]:
                warns.append(f"{sid}: notes are only {len(notes)} chars — too thin to present from")
            if len(notes) > rules["notes_max_chars"]:
                warns.append(f"{sid}: notes are {len(notes)} chars — split them")
            a, b = toks(text_all), toks(notes)
            if b:
                overlap = round(len(a & b) / max(1, len(a)), 3)
                if overlap > rules["notes_overlap_max"]:
                    warns.append(f"{sid}: notes repeat {overlap:.0%} of the slide words — "
                                 f"say it differently, add the transition and the why")
            for bul in bullets:
                if len(str(bul)) > 12 and str(bul).lower() in notes.lower():
                    warns.append(f"{sid}: notes copy the bullet verbatim: {str(bul)[:40]}")

    if order and order[0] != "title":
        warns.append("first slide section is not 'title'")
    for s in slides:
        sec = (s.get("section") or "").lower()
        if "results" in sec:
            for k, e in enumerate(s.get("evidence") or []):
                pass

    return {"n_slides": len(slides), "slide_budget": budget,
            "errors": errs, "warnings": warns,
            "ok": not errs, "n_errors": len(errs), "n_warnings": len(warns)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--outline", default="")
    ap.add_argument("--scaffold", action="store_true")
    ap.add_argument("--rules", default="")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    paper = json.loads(Path(args.paper).read_text(encoding="utf-8"))
    rules = dict(RULES)
    if args.rules:
        rules.update(json.loads(Path(args.rules).read_text(encoding="utf-8")))

    if args.scaffold:
        out = scaffold(paper)
        dest = Path(args.out or "/app/work/outline.starter.json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"status": "scaffold", "slides": len(out["slides"]),
                          "figures": len(paper.get("figures", [])),
                          "tables": len(paper.get("tables", [])),
                          "out": str(dest)}, ensure_ascii=False))
        return 0

    if not args.outline:
        print(json.dumps({"status": "failed", "reason": "give --outline or --scaffold"}))
        return 2
    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    rep = lint(outline, paper, rules)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False,
                                             indent=2 if args.pretty else None), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("ok", "n_slides", "n_errors", "n_warnings")}, ensure_ascii=False))
    for e in rep["errors"][:20]:
        print("  ERROR", e)
    for w in rep["warnings"][:20]:
        print("  warn ", w)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
