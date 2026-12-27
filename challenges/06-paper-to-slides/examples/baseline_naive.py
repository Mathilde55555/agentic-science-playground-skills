#!/usr/bin/env python3
"""baseline_naive.py — the "paste the paragraphs into slides" baseline.

Reads paper_text.json, cuts the text into sentences, packs 6 sentences per slide and
writes an outline.json.  No outline rules, no evidence pointers, no speaker notes,
no number check.  Used only to show what the skill adds on the same paper.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def main(paper_json: str, out: str, per_slide: int = 6):
    paper = json.loads(Path(paper_json).read_text(encoding="utf-8"))
    text = "\n".join(p["text"] for p in paper["pages"])
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if len(s.strip()) > 40]
    slides = []
    for i in range(0, len(sents), per_slide):
        chunk = sents[i:i + per_slide]
        slides.append({"id": f"S{len(slides) + 1}", "type": "claim", "section": "Results",
                       "claim": chunk[0][:160], "bullets": [c[:160] for c in chunk[1:]],
                       "evidence": [], "notes": ""})
    out_doc = {"deck_title": slides[0]["claim"][:80] if slides else "", "slide_budget": 8,
               "slides": slides}
    Path(out).write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"slides": len(slides), "chars_per_slide":
                      round(sum(len(s["claim"]) + sum(len(b) for b in s["bullets"])
                                for s in slides) / max(1, len(slides))),
                      "with_evidence": sum(1 for s in slides if s["evidence"]),
                      "with_notes": sum(1 for s in slides if s["notes"]), "out": out}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
