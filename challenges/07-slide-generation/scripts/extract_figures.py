#!/usr/bin/env python3
"""extract_figures.py — cut each figure out of the paper PDF so a slide can show
the real figure instead of describing it.

    python3 scripts/extract_figures.py --pdf /input/paper.pdf \
            --paper /app/work/paper_text.json -o /app/output/figures

Method (heuristic, and it says so in the report): the caption line is located with
pdftotext -bbox, and the figure is the band above that caption, starting below the
previous caption on the same page (or the top margin, keeping a header strip).
The crop is then written as fig<N>.png so deck_builder.py can find it by number.

If the PDF has no text layer or the caption coordinates cannot be found, the report
lists the figure as `not_extracted` with the reason; the deck then shows the caption
line instead of an image.  Nothing is invented.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

CAP_RE = re.compile(r"^\s*(Fig(?:ure)?\.?\s*\d+[a-zA-Z]?|Table\s*\d+[a-zA-Z]?|Scheme\s*\d+[a-zA-Z]?)")


def bbox_lines(pdf: Path, page: int) -> list[dict]:
    """Word boxes for one page, grouped into lines: [{text, x0, y0, x1, y1}]."""
    out = subprocess.run(["pdftotext", "-bbox", "-f", str(page), "-l", str(page),
                          str(pdf), "-"], capture_output=True, timeout=120)
    xml = out.stdout.decode("utf-8", errors="replace")
    lines = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>',
                         xml):
        x0, y0, x1, y1, word = (float(m.group(1)), float(m.group(2)),
                                float(m.group(3)), float(m.group(4)), m.group(5))
        placed = False
        for ln in lines:
            if abs(ln["y0"] - y0) < 3.0:
                ln["x0"] = min(ln["x0"], x0)
                ln["x1"] = max(ln["x1"], x1)
                ln["y1"] = max(ln["y1"], y1)
                ln["text"] += " " + word
                placed = True
                break
        if not placed:
            lines.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": word})
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    return lines


def page_size(pdf: Path, page: int) -> tuple[float, float]:
    out = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), str(pdf)],
                         capture_output=True, timeout=60)
    txt = out.stdout.decode("utf-8", errors="replace")
    m = re.search(r"Page\s+\d+\s+size:\s+([\d.]+)\s+x\s+([\d.]+)", txt)
    return (float(m.group(1)), float(m.group(2))) if m else (612.0, 792.0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--paper", required=True, help="paper_text.json from extract_paper.py")
    ap.add_argument("-o", "--out", default="/app/output/figures")
    ap.add_argument("--dpi", type=int, default=170)
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    paper = json.loads(Path(args.paper).read_text(encoding="utf-8"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = {"engine": "pdftotext -bbox + PIL crop (heuristic)", "extracted": [],
           "not_extracted": []}

    if pdf.suffix.lower() != ".pdf" or not paper.get("text_layer", True):
        rep["not_extracted"] = [{"id": f["id"], "reason": "no text layer / not a PDF"} for f in
                                paper.get("figures", []) + paper.get("tables", [])]
        rep["status"] = "skipped"

    else:
        try:
            from PIL import Image
        except Exception as e:  # pragma: no cover
            rep["not_extracted"] = [{"id": f["id"], "reason": f"PIL missing: {e}"} for f in
                                    paper.get("figures", [])]
            rep["status"] = "failed"
            Image = None

        if Image is not None:
            targets = [f for f in paper.get("figures", []) + paper.get("tables", [])
                       if f.get("kind") != "table"]
            by_page = {}
            for t in targets:
                by_page.setdefault(int(t["page"]), []).append(t)
            for page, items in by_page.items():
                try:
                    lines = bbox_lines(pdf, page)
                    W, H = page_size(pdf, page)
                except Exception as e:
                    for t in items:
                        rep["not_extracted"].append({"id": t["id"], "reason": f"bbox failed: {e}"})
                    continue
                cap_lines = [ln for ln in lines if CAP_RE.match(ln["text"])]
                for t in items:
                    cand = [ln for ln in cap_lines
                            if re.match(r"^\s*(Fig(?:ure)?\.?\s*" + re.escape(
                                re.sub(r"\D", "", t["id"])) + r"\b)", ln["text"], re.I)]
                    if not cand:
                        rep["not_extracted"].append({"id": t["id"],
                                                     "reason": "caption line not found in the PDF text layer"})
                        continue
                    cap = cand[0]
                    above = [ln["y1"] for ln in cap_lines if ln["y1"] < cap["y0"]]
                    top = max(above) + 4 if above else 40.0
                    bottom = cap["y0"] - 2
                    if bottom - top < 40:
                        rep["not_extracted"].append({"id": t["id"],
                                                     "reason": f"crop band too small ({bottom - top:.0f} pt)"})
                        continue
                    left, right = 40.0, W - 40.0
                    scale = args.dpi / 72.0
                    try:
                        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page),
                                        "-r", str(args.dpi), "-png", "-singlefile",
                                        str(pdf), str(out_dir / "_page")],
                                       capture_output=True, timeout=180)
                        img = Image.open(out_dir / "_page.png")
                        box = (int(left * scale), int(top * scale),
                               int(right * scale), int(bottom * scale))
                        crop = img.crop(box)
                        if crop.width < 80 or crop.height < 60:
                            rep["not_extracted"].append({"id": t["id"], "reason": "crop too small"})
                            continue
                        name = re.sub(r"[^a-z0-9]", "", t["id"].lower().replace("fig.", "fig")
                                      .replace("figure", "fig")) + ".png"
                        crop.save(out_dir / name)
                        rep["extracted"].append({"id": t["id"], "file": name,
                                                 "page": page, "size_px": [crop.width, crop.height],
                                                 "band_pt": [round(top), round(bottom)]})
                    except Exception as e:
                        rep["not_extracted"].append({"id": t["id"], "reason": f"crop failed: {e}"})
                try:
                    (out_dir / "_page.png").unlink()
                except OSError:
                    pass
            rep["status"] = "ok" if rep["extracted"] else "nothing_extracted"

    rep["n_extracted"] = len(rep["extracted"])
    rep["n_not_extracted"] = len(rep["not_extracted"])
    rp = Path(args.report) if args.report else out_dir / "figures_report.json"
    rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": rep.get("status"), "extracted": rep["n_extracted"],
                      "not_extracted": rep["n_not_extracted"], "out": str(out_dir)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
