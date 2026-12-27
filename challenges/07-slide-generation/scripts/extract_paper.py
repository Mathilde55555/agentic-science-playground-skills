#!/usr/bin/env python3
"""extract_paper.py — turn the input paper into an indexed, page-numbered JSON
so that every later slide can point back to a real figure, table, section or page.

    python3 scripts/extract_paper.py --input /input/paper.pdf -o /app/work/paper_text.json

Works on a PDF with a text layer (pdftotext, or the harness pdf-text tool), on a
plain .txt/.md/.tex source, or on OCR text that the agent obtained with the OCR
tool (`--ocr-text`).  When no text layer exists the output says so explicitly
(`text_layer: false`) instead of guessing.

Output fields
    pages[]      page number + raw text
    sections[]   heading + page (Abstract / Introduction / Methods / Results / ...)
    figures[]    id (as printed, e.g. "Fig. 2"), page, caption text
    tables[]     id ("Table 1"), page, caption text
    equations[]  id ("Eq. 3"), page, context
    numbers[]    numeric token + unit + page + short context (for provenance checks)
    refs[]       every "Fig. N" / "Table N" mention in the body text + page
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SECTION_WORDS = [
    "abstract", "introduction", "background", "related work", "methods", "method",
    "materials and methods", "methodology", "experimental", "results", "results and discussion",
    "discussion", "conclusion", "conclusions", "limitations", "future work",
    "acknowledgements", "references", "supplementary", "appendix",
]

CAPTION_RE = re.compile(
    r"^\s*(Fig(?:ure)?\.?\s*\d+[a-zA-Z]?|Table\s*\d+[a-zA-Z]?|Scheme\s*\d+[a-zA-Z]?)"
    r"[\s.:|]+(.+)$")
REF_RE = re.compile(r"\b(Fig(?:ure)?\.?\s*\d+[a-zA-Z]?|Table\s*\d+[a-zA-Z]?|Eq\.?\s*\(?\d+\)?)")
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?:\s?[×x]\s?10[-−]?\d+)?"
                    r"\s?(?:%|‰|°C|K|mg/L|mg/kg|µg/mL|μg/mL|ug/mL|g/L|g|kg|mg|µg|μg|ng|"
                    r"mL|µL|μL|L|mM|µM|μM|nM|mol/L|M|cm|mm|µm|μm|nm|km|m|s|ms|min|h|Hz|kHz|"
                    r"MHz|V|mV|W|kW|Pa|kPa|MPa|J|kJ|cal|kcal|Da|kDa|bp|kb|rpm|pM|ppb|ppm|"
                    r"fold|×|x)?(?![A-Za-z0-9])")


def norm_id(raw: str) -> str:
    """'Figure 2a' -> 'Fig. 2a'; 'Table 1' stays."""
    t = re.sub(r"\s+", " ", str(raw or "")).strip().rstrip(".:")
    m = re.match(r"(Fig(?:ure)?\.?)\s*(\d+[a-zA-Z]?)", t, re.I)
    if m:
        return f"Fig. {m.group(2)}"
    m = re.match(r"(Table)\s*(\d+[a-zA-Z]?)", t, re.I)
    if m:
        return f"Table {m.group(2)}"
    m = re.match(r"(Scheme)\s*(\d+[a-zA-Z]?)", t, re.I)
    if m:
        return f"Scheme {m.group(2)}"
    m = re.match(r"(Eq\.?)\s*\(?(\d+)\)?", t, re.I)
    if m:
        return f"Eq. {m.group(2)}"
    return t


def read_pdf_pages(path: Path) -> list[str]:
    """pdftotext -layout per page; returns [''] * n when there is no text layer."""
    exe = None
    for cand in ("pdftotext", "/usr/bin/pdftotext"):
        try:
            subprocess.run([cand, "-v"], capture_output=True, timeout=10)
            exe = cand
            break
        except Exception:
            continue
    if exe is None:
        raise RuntimeError("pdftotext not found; pass --ocr-text or a .txt source")
    out = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=180)
    text = out.stdout.decode("utf-8", errors="replace")
    return [t for t in text.split("\f")]


def read_text_source(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if "\\clearpage" in text or "\\section" in text:  # rough LaTeX handling
        text = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", " ", text)
        text = text.replace("{", "").replace("}", "").replace("~", " ")
    return [text]


def split_sections(pages: list[str]) -> list[dict]:
    secs = []
    for i, page in enumerate(pages, start=1):
        for line in page.splitlines():
            s = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+", "", line).strip().rstrip(".")
            low = s.lower()
            if 2 <= len(s) <= 60 and low in SECTION_WORDS:
                secs.append({"name": s, "page": i})
    # keep the first occurrence of each name, in page order
    seen, out = set(), []
    for s in secs:
        k = s["name"].lower()
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def find_captions(pages: list[str]) -> tuple[list[dict], list[dict]]:
    figs, tabs = [], []
    for i, page in enumerate(pages, start=1):
        lines = page.splitlines()
        for j, line in enumerate(lines):
            m = CAPTION_RE.match(line)
            if not m:
                continue
            raw_id, first = m.group(1), m.group(2).strip()
            cid = norm_id(raw_id)
            # caption continues on following lines until a blank line or a new caption
            cont = []
            for k in range(j + 1, min(j + 4, len(lines))):
                nxt = lines[k].strip()
                if not nxt or CAPTION_RE.match(nxt) or len(nxt) < 20:
                    break
                cont.append(nxt)
            caption = " ".join([first] + cont).strip()
            rec = {"id": cid, "page": i, "caption": re.sub(r"\s+", " ", caption)[:600],
                   "kind": "table" if cid.startswith("Table") else
                           ("scheme" if cid.startswith("Scheme") else "figure")}
            bucket = tabs if rec["kind"] == "table" else figs
            if not any(b["id"] == cid for b in bucket):
                bucket.append(rec)
    return figs, tabs


def find_refs(pages: list[str]) -> list[dict]:
    refs = []
    for i, page in enumerate(pages, start=1):
        for m in REF_RE.finditer(page):
            s = max(0, m.start() - 40)
            refs.append({"id": norm_id(m.group(1)), "page": i,
                         "context": re.sub(r"\s+", " ", page[s:m.end() + 40]).strip()})
    return refs


def find_equations(pages: list[str]) -> list[dict]:
    out = []
    for i, page in enumerate(pages, start=1):
        for m in re.finditer(r"\((\d{1,2})\)\s*$", page, re.M):
            out.append({"id": f"Eq. {m.group(1)}", "page": i,
                        "context": re.sub(r"\s+", " ", page[max(0, m.start() - 80):m.end()])})
    uniq, seen = [], set()
    for e in out:
        if e["id"] not in seen:
            seen.add(e["id"])
            uniq.append(e)
    return uniq


def find_numbers(pages: list[str]) -> list[dict]:
    out = []
    for i, page in enumerate(pages, start=1):
        for m in NUM_RE.finditer(page):
            tok = re.sub(r"\s+", " ", m.group(0)).strip()
            if not re.search(r"\d", tok):
                continue
            out.append({"value": tok, "page": i,
                        "context": re.sub(r"\s+", " ", page[max(0, m.start() - 45):m.end() + 45]).strip()})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="paper PDF / txt / md / tex")
    ap.add_argument("--ocr-text", default="", help="OCR text file when the PDF has no text layer")
    ap.add_argument("-o", "--out", default="/app/work/paper_text.json")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.input)
    ocr = Path(args.ocr_text) if args.ocr_text else None
    notes = []
    if ocr and ocr.exists():
        pages = ocr.read_text(encoding="utf-8", errors="replace").split("\f")
        origin = f"ocr:{ocr.name}"
        text_layer = True
    elif src.suffix.lower() == ".pdf":
        try:
            pages = read_pdf_pages(src)
        except Exception as e:
            print(json.dumps({"status": "failed", "reason": f"pdf_read_error:{e}"}))
            return 2
        chars = sum(len(p.strip()) for p in pages)
        text_layer = chars > 200 * max(1, len(pages)) // 10
        origin = "pdftotext"
        if not text_layer:
            notes.append("no usable text layer (scanned PDF?): run the OCR tool, then re-run "
                         "with --ocr-text or write the OCR text to work/ocr.txt")
    else:
        pages = read_text_source(src)
        origin = "text"
        text_layer = True

    pages = [p for p in pages] or [""]
    # drop a trailing empty page produced by the form feed
    while len(pages) > 1 and not pages[-1].strip():
        pages.pop()

    figures, tables = find_captions(pages)
    doc = {
        "source": str(src),
        "origin": origin,
        "text_layer": text_layer,
        "n_pages": len(pages),
        "n_chars": sum(len(p) for p in pages),
        "pages": [{"page": i, "text": p} for i, p in enumerate(pages, start=1)],
        "sections": split_sections(pages),
        "figures": figures,
        "tables": tables,
        "equations": find_equations(pages),
        "refs": find_refs(pages),
        "numbers": find_numbers(pages),
        "notes": notes,
        "status": "ok" if text_layer else "no_text_layer",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2 if args.pretty else None),
                   encoding="utf-8")
    (out.parent / "paper_text.txt").write_text(
        "\n".join(f"===== page {p['page']} =====\n{p['text']}" for p in doc["pages"]),
        encoding="utf-8")
    print(json.dumps({"status": doc["status"], "pages": doc["n_pages"],
                      "sections": len(doc["sections"]), "figures": len(figures),
                      "tables": len(tables), "numbers": len(doc["numbers"]),
                      "out": str(out)}, ensure_ascii=False))
    return 0 if text_layer else 1


if __name__ == "__main__":
    sys.exit(main())
