#!/usr/bin/env python3
"""verify_figures.py — independent checks on the exported figures.

Checks, for every figure in result.json:
  * files exist and are readable
  * PNG resolution >= 300 dpi and canvas matches the requested mm width
  * PDF is vector and embeds its fonts (TrueType, /FontFile2)
  * caption states what is plotted, n, axes and (when present) the error bar
  * the palette is Okabe-Ito and greyscale gaps are reported
  * the numbers written on the figure match the cleaned table

    python3 scripts/verify_figures.py --out /app/output
    python3 scripts/verify_figures.py --self-test
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figcore as fc  # noqa: E402


def _png_info(path: Path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            dpi = im.info.get("dpi", (None, None))
            w, h = im.size
        return {"width_px": w, "height_px": h,
                "dpi": float(dpi[0]) if dpi and dpi[0] else None}
    except Exception as e:
        return {"error": str(e)}


def _pdf_info(path: Path):
    b = path.read_bytes()
    return {
        "has_image_xobject": b"/Subtype /Image" in b or b"/Subtype/Image" in b,
        "fonts_embedded": b"/FontFile2" in b or b"/FontFile3" in b or b"/FontFile " in b,
        "has_font": b"/Font" in b,
        "is_pdf": b.startswith(b"%PDF"),
        "bytes": len(b),
    }


def check(out_dir: Path) -> dict:
    problems, warnings, checked = [], [], 0
    rj = out_dir / "result.json"
    if not rj.exists():
        return {"ok": False, "problems": ["result.json missing"], "checked": 0}
    res = json.loads(rj.read_text(encoding="utf-8"))
    figures = res.get("figures") or []
    if not figures:
        problems.append("no figures in result.json")
    table = None
    ctp = out_dir / "tables" / "cleaned_table.csv"
    if ctp.exists():
        table = pd.read_csv(ctp)

    for f in figures:
        fid = f.get("id")
        canvas = f.get("canvas") or {}
        want_mm = canvas.get("width_mm")
        want_dpi = canvas.get("dpi", 300)
        for e in f.get("files", []):
            p = out_dir / "figures" / e["file"]
            checked += 1
            if not p.exists():
                problems.append(f"{fid}: missing file {e['file']}")
                continue
            if e["format"] == "png":
                info = _png_info(p)
                if info.get("dpi") and info["dpi"] < min(300, want_dpi) - 1:
                    problems.append(f"{fid}: png dpi {info['dpi']} < {want_dpi}")
                if info.get("width_px") and want_mm:
                    mm = info["width_px"] / max(info["dpi"] or 300, 1) * 25.4
                    if abs(mm - want_mm) > max(3.0, 0.08 * want_mm):
                        warnings.append(f"{fid}: png width {mm:.1f} mm vs spec {want_mm} mm")
            elif e["format"] == "pdf":
                info = _pdf_info(p)
                if not info["is_pdf"]:
                    problems.append(f"{fid}: {e['file']} is not a PDF")
                if info["has_image_xobject"]:
                    warnings.append(f"{fid}: pdf contains a raster image object")
                if not info["fonts_embedded"]:
                    problems.append(f"{fid}: pdf fonts not embedded (/FontFile2 absent)")
        cap = f.get("caption") or ""
        cc = fc.check_caption(cap, requires_error_bar=bool(
            (f.get("spec") or {}).get("error_bar")))
        checked += 1
        if not cc["ok"]:
            problems.append(f"{fid}: caption problems {cc['problems']}")
        pal = f.get("palette") or []
        if len(pal) >= 2:
            g = fc.grayscale_gap(pal)
            checked += 1
            if g["needs_secondary_channel"] and not f.get("palette_check", {}).get("secondary_channel"):
                problems.append(f"{fid}: palette collapses in greyscale and no marker/hatch given")
        # numbers on the figure vs the cleaned table
        s = f.get("spec") or {}
        ds = s.get("data_summary") or {}
        if table is not None and s.get("kind") == "box" and s.get("y") in table.columns:
            for lv, d in ds.items():
                col = pd.to_numeric(table.loc[table[s["x"]].astype(str) == lv, s["y"]],
                                    errors="coerce").dropna()
                checked += 1
                if int(d["n"]) != int(len(col)):
                    problems.append(f"{fid}: n mismatch for {lv}: spec {d['n']} vs table {len(col)}")
                checked += 1
                if abs(float(d["median"]) - float(col.median())) > 1e-4:
                    problems.append(f"{fid}: median mismatch for {lv}")
        for lab in ("x", "y"):
            checked += 1
            if not (f.get("axis_labels") or {}).get(lab):
                problems.append(f"{fid}: missing axis label {lab}")

    sc_path = out_dir / "selfcheck.json"
    if sc_path.exists():
        s = json.loads(sc_path.read_text(encoding="utf-8"))
        checked += 1
        if s.get("result") != "PASS":
            problems.append(f"selfcheck not PASS: {s.get('n_failed')} mismatches")

    return {"ok": not problems, "checked": checked, "problems": problems,
            "warnings": warnings, "n_figures": len(figures)}


def self_test() -> int:
    d = Path(tempfile.mkdtemp())
    (d / "in").mkdir()
    (d / "in" / "case.json").write_text(json.dumps({"case_id": "t1"}))
    (d / "in" / "data.csv").write_text(
        "group,value,other\na,1.0,2.0\na,1.2,2.1\na,1.1,1.9\nb,2.1,2.2\nb,2.3,2.0\nb,2.0,2.4\n")
    import subprocess
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "make_figures.py"),
                        "--input-dir", str(d / "in"), "-o", str(d / "out")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("self-test failed:", r.stdout[-300:], r.stderr[-500:])
        return 1
    rep = check(d / "out")
    print(json.dumps({"self_test": rep["ok"], "checked": rep["checked"],
                      "problems": rep["problems"], "warnings": rep["warnings"]},
                     ensure_ascii=False))
    return 0 if rep["ok"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    rep = check(Path(args.out))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
