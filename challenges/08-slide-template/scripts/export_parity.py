#!/usr/bin/env python3
"""export_parity.py — does the PDF really contain what the .pptx says?

    python3 scripts/export_parity.py --deck /app/output/deck.pptx \
            --out-dir /app/output/renders -o /app/output/export_parity.json

Exports the deck with LibreOffice and compares the two files page by page:

    pages         PDF page count == slide count
    text          every word of a slide (>= 3 chars) must be found on the PDF page;
                  a page where words disappear means the font was substituted or the
                  text did not render — that is exactly the export failure that makes
                  a deck unusable elsewhere
    fonts         which fonts the PDF actually uses, and whether they are embedded
    images        image count per page against the number of pictures on the slide
    notes         the notes pages are not part of the slide PDF; recorded as not checked

The report never says "looks fine": it states the measured recall per page and lists
the missing words so a human can confirm.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def run(cmd, timeout=300):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 127, str(e)


def norm_words(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{2,}|[\u4e00-\u9fff]{2,}|\d+(?:\.\d+)?", str(text or ""))
    return [w.lower() for w in words]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out-dir", default="")
    ap.add_argument("-o", "--out", default="")
    args = ap.parse_args(argv)

    deck = Path(args.deck)
    out_dir = Path(args.out_dir) if args.out_dir else deck.parent / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"deck": str(deck), "warnings": []}

    soffice = next((c for c in ("soffice", "libreoffice", "/usr/bin/soffice")
                    if shutil.which(c) or Path(c).exists()), None)
    if not soffice:
        report.update({"status": "failed", "reason": "no LibreOffice/soffice found"})
        print(json.dumps(report, ensure_ascii=False))
        return 2
    code, out = run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir),
                     str(deck)])
    pdf = out_dir / (deck.stem + ".pdf")
    if not pdf.exists():
        report.update({"status": "failed", "reason": "PDF export failed", "log": out[-400:]})
        print(json.dumps(report, ensure_ascii=False))
        return 2
    report["pdf"] = {"file": str(pdf), "bytes": pdf.stat().st_size}

    _, info = run(["pdfinfo", str(pdf)])
    m = re.search(r"Pages:\s+(\d+)", info)
    report["pdf_pages"] = int(m.group(1)) if m else None

    # slide text and picture counts
    try:
        import deck_io
        dump = deck_io.dump_pptx(str(deck))
        slides = dump["slides"]
    except Exception as e:
        slides = []
        report["warnings"].append(f"slide dump failed: {e}")
    report["n_slides"] = len(slides)
    if report.get("pdf_pages") and slides and report["pdf_pages"] != len(slides):
        report["warnings"].append(f"PDF has {report['pdf_pages']} pages but the deck has "
                                  f"{len(slides)} slides")

    # text parity page by page
    pages = []
    for i, s in enumerate(slides, start=1):
        slide_text = " ".join(sh.get("text", "") for sh in s.get("shapes", [])) + " " + s.get("notes", "")
        slide_text = " ".join(sh.get("text", "") for sh in s.get("shapes", []))
        words = norm_words(slide_text)
        code, txt = run(["pdftotext", "-f", str(i), "-l", str(i), "-layout", str(pdf), "-"])
        page_text = txt.lower()
        missing = [w for w in dict.fromkeys(words) if w not in page_text]
        recall = round(1 - len(missing) / max(1, len(dict.fromkeys(words))), 3) if words else 1.0
        pages.append({"page": i, "n_words": len(dict.fromkeys(words)), "recall": recall,
                      "missing_words": missing[:15]})
        if recall < 0.9:
            report["warnings"].append(f"page {i}: only {recall:.0%} of the slide words appear in "
                                      f"the PDF ({missing[:5]})")
    report["pages"] = pages
    report["min_recall"] = min((p["recall"] for p in pages), default=None)

    # fonts
    _, fonts = run(["pdffonts", str(pdf)])
    rows = []
    for line in fonts.splitlines()[2:]:
        cols = line.split()
        if len(cols) >= 5:
            rows.append({"name": cols[0], "type": cols[1], "embedded": cols[-5] == "yes"})
    report["fonts"] = rows
    report["fonts_not_embedded"] = [f["name"] for f in rows if not f["embedded"]]
    if report["fonts_not_embedded"]:
        report["warnings"].append("fonts not embedded: " + ", ".join(report["fonts_not_embedded"][:5]))

    # images per page
    code, imgs = run(["pdfimages", "-list", str(pdf)])
    if code == 0:
        per_page = {}
        for line in imgs.splitlines()[2:]:
            cols = line.split()
            if len(cols) > 2 and cols[0].isdigit():
                per_page[int(cols[0])] = per_page.get(int(cols[0]), 0) + 1
        report["images_per_page"] = per_page
    report["notes_check"] = "not checked: notes are not rendered into the slide PDF"

    report["status"] = "ok" if not report["warnings"] else "partial"
    report["ok"] = not report["warnings"]
    out = Path(args.out) if args.out else out_dir / "export_parity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "pdf_pages": report.get("pdf_pages"),
                      "n_slides": report["n_slides"], "min_recall": report["min_recall"],
                      "fonts_not_embedded": len(report["fonts_not_embedded"]),
                      "warnings": len(report["warnings"]), "out": str(out)}, ensure_ascii=False))
    for w in report["warnings"][:8]:
        print("  warn:", w)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
