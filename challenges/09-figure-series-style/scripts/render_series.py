#!/usr/bin/env python3
"""render_series.py — render every figure of the series with one style and one
asset library, and keep a manifest that records what was drawn.

    python3 scripts/render_series.py --figures-dir work/figures --style work/style.json \
            --assets-dir assets -o output/figures --manifest output/series.json --png

    # add or replace one figure in an existing series: same style, same assets
    python3 scripts/render_series.py --figures-dir work/figures --style work/style.json \
            -o output/figures --manifest output/series.json --png --only fig3

Each figure is rendered to <id>.svg, a PNG preview is produced beside it, and the
manifest stores: canvas, node/edge counts, label sizes chosen, assets used, palette
roles used, sha256 of the SVG and the rasteriser engine.  Re-running after adding a
figure rewrites the manifest, so "which figures belong to the series" is never guessed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style as ST  # noqa: E402
import assets as AS  # noqa: E402
import render_figure as RF  # noqa: E402
import to_png as TP  # noqa: E402


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--figures-dir", required=True, help="directory with <id>.json specs")
    ap.add_argument("--style", default="")
    ap.add_argument("--assets-dir", default=str(AS.DEFAULT_DIR))
    ap.add_argument("-o", "--out", default="/app/output/figures")
    ap.add_argument("--manifest", default="/app/output/series.json")
    ap.add_argument("--png", action="store_true", help="also write PNG previews")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--only", default="", help="render just this figure id")
    args = ap.parse_args(argv)

    fdir = Path(args.figures_dir)
    specs = sorted(fdir.glob("*.json"))
    if args.only:
        specs = [p for p in specs if p.stem == args.only or
                 json.loads(p.read_text(encoding="utf-8")).get("figure_id") == args.only]
        if not specs:
            print(json.dumps({"status": "failed", "reason": f"no spec for {args.only}"}))
            return 2
    if not specs:
        print(json.dumps({"status": "failed", "reason": f"no figure specs in {fdir}"}))
        return 2

    st = ST.load(args.style or None)
    problems = ST.validate(st)
    if problems:
        print(json.dumps({"status": "failed", "problems": problems}, ensure_ascii=False))
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    man_path = Path(args.manifest)
    man_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"style": args.style, "style_name": st["name"], "figures": [], "warnings": []}
    if man_path.exists():
        try:
            old = json.loads(man_path.read_text(encoding="utf-8"))
            if old.get("style_name") == st["name"]:
                manifest["figures"] = [f for f in old.get("figures", [])]
                manifest["warnings"] = list(old.get("warnings", []))
        except Exception:
            pass

    if not args.only:
        # a full run describes exactly the specs present now
        manifest["figures"], manifest["warnings"] = [], []
    by_id = {f["figure_id"]: f for f in manifest["figures"]}
    ok = True
    for p in specs:
        spec = json.loads(p.read_text(encoding="utf-8"))
        fid = spec.get("figure_id") or p.stem
        spec.setdefault("figure_id", fid)
        try:
            svg, rep = RF.render(spec, st, args.assets_dir)
        except (KeyError, FileNotFoundError) as e:
            manifest["warnings"].append(f"{fid}: {type(e).__name__}: {e}")
            ok = False
            continue
        svg_path = out_dir / f"{fid}.svg"
        svg_path.write_text(svg, encoding="utf-8")
        entry = {"figure_id": fid, "spec": str(p), "svg": str(svg_path),
                 "sha256": sha256_text(svg), "canvas": rep["canvas"],
                 "n_nodes": rep["n_nodes"], "n_edges": rep["n_edges"],
                 "assets": rep["assets_used"], "roles": rep["palette_roles"],
                 "label_sizes": sorted(set(rep["label_sizes"])),
                 "node_ids": [n["id"] for n in rep["nodes"]],
                 "nodes": rep["nodes"], "edges": rep["edges"],
                 "annotations": rep["annotations"]}
        if args.png:
            res = TP.rasterise(svg_path, svg_path.with_suffix(".png"), args.scale)
            entry["png"] = str(svg_path.with_suffix(".png"))
            entry["png_result"] = res
            if res["status"] != "ok":
                manifest["warnings"].append(f"{fid}: PNG preview failed: {res.get('reason')}")
                ok = False
            elif res.get("approximate"):
                manifest["warnings"].append(
                    f"{fid}: PNG preview drawn by {res['engine']} (approximate for arrows/rounded corners)")
        by_id[fid] = entry
        print(json.dumps({"figure": fid, "svg": str(svg_path), "canvas": rep["canvas"],
                          "n_nodes": rep["n_nodes"], "assets": rep["assets_used"],
                          "png": entry.get("png_result", {}).get("engine")}, ensure_ascii=False))

    manifest["figures"] = [by_id[k] for k in sorted(by_id)]
    manifest["n_figures"] = len(manifest["figures"])
    manifest["status"] = "ok" if ok else "partial"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "n_figures": manifest["n_figures"],
                      "manifest": str(man_path), "warnings": manifest["warnings"]},
                     ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
