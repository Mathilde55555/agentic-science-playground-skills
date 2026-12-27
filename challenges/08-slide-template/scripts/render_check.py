#!/usr/bin/env python3
"""render_check.py — export the deck to PDF/PNG and check that it opens, that the
page count matches, and which fonts were actually used.

    python3 scripts/render_check.py --deck /app/output/deck.pptx \
            --out-dir /app/output/renders [--expect-slides 8]

Writes render_info.json plus slide-<n>.png previews (and deck.pdf when a converter
is available).  Nothing here claims a visual pass: it records what the converter
did, and the numbers the agent still has to look at.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def run(cmd, timeout=300):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 127, str(e)


def find_soffice():
    for cand in ("soffice", "libreoffice", "/usr/bin/soffice",
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if shutil.which(cand) or Path(cand).exists():
            return cand
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--expect-slides", type=int, default=0)
    ap.add_argument("--dpi", type=int, default=70)
    args = ap.parse_args(argv)

    deck = Path(args.deck)
    out_dir = Path(args.out_dir) if args.out_dir else deck.parent / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = {"deck": str(deck), "deck_bytes": deck.stat().st_size if deck.exists() else 0,
           "out_dir": str(out_dir), "png": [], "warnings": [], "ok": False}

    if not deck.exists():
        rep["error"] = "deck file missing"
        print(json.dumps(rep, ensure_ascii=False))
        return 1

    soffice = find_soffice()
    rep["converter"] = soffice
    pdf = out_dir / (deck.stem + ".pdf")
    if soffice:
        code, out = run([soffice, "--headless", "--convert-to", "pdf",
                         "--outdir", str(out_dir), str(deck)])
        rep["convert_rc"] = code
        if not pdf.exists():
            rep["warnings"].append("LibreOffice did not produce a PDF: " + out[-300:])
    else:
        rep["warnings"].append("no LibreOffice/soffice found: PDF export not checked")

    if pdf.exists():
        rep["pdf"] = {"file": str(pdf), "bytes": pdf.stat().st_size}
        code, info = run(["pdfinfo", str(pdf)])
        m = re.search(r"Pages:\s+(\d+)", info)
        rep["pages"] = int(m.group(1)) if m else None
        m = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)", info)
        rep["page_size_pt"] = [float(m.group(1)), float(m.group(2))] if m else None
        code, fonts = run(["pdffonts", str(pdf)])
        rows = []
        for line in fonts.splitlines()[2:]:
            cols = line.split()
            if len(cols) >= 5:
                rows.append({"name": cols[0], "embedded": cols[-5] == "yes"})
        rep["fonts"] = rows
        rep["fonts_not_embedded"] = [f["name"] for f in rows if not f["embedded"]]
        if rep["fonts_not_embedded"]:
            rep["warnings"].append("fonts not embedded in the PDF: " +
                                   ", ".join(rep["fonts_not_embedded"][:5]))
        code, _ = run(["pdftoppm", "-r", str(args.dpi), "-png", str(pdf), str(out_dir / "slide")])
        rep["png"] = sorted(p.name for p in out_dir.glob("slide-*.png"))
        if rep["pages"] and rep["png"] and len(rep["png"]) != rep["pages"]:
            rep["warnings"].append("PNG count differs from the page count")

    if args.expect_slides and rep.get("pages") and rep["pages"] != args.expect_slides:
        rep["warnings"].append(f"PDF has {rep['pages']} pages but the outline has "
                               f"{args.expect_slides} slides")
    rep["ok"] = bool(rep.get("pdf")) and not any("did not produce" in w for w in rep["warnings"])
    rep["next_human_check"] = ("open the PNG previews and confirm: no overlap, font sizes legible, "
                               "figure crop shows the right panels, notes are in the notes pane")
    (out_dir / "render_info.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    print(json.dumps({k: rep.get(k) for k in ("ok", "pages", "png_count", "warnings")}
                     | {"png_count": len(rep["png"])}, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
