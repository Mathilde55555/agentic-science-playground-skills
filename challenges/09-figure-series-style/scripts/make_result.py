#!/usr/bin/env python3
"""make_result.py — assemble /app/output/result.json for one case.

    python3 scripts/make_result.py --case /input/case.json --series output/series.json \
            --style work/style.json --asset-map output/asset_map.json \
            --style-check output/style_check.json -o output/result.json

The result always carries: case_id, status, the generated figures (SVG + PNG), the
style configuration path, the asset mapping path, the measured checks, honest
uncertainty, and a flat copy of every field the case's output_contract asks for
(unknown contract names are mapped through a small synonym table, unmapped names are
listed in `contract_missing` instead of being invented).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SYNONYMS = {
    "figures": "figures", "figure_files": "figures", "outputs": "figures",
    "style": "style_config", "style_config": "style_config", "theme": "style_config",
    "style_json": "style_config", "style_rules": "style_config",
    "asset_map": "asset_mapping", "assets": "asset_mapping",
    "asset_mapping": "asset_mapping", "mapping": "asset_mapping",
    "material_map": "asset_mapping",
    "checks": "checks", "qa": "checks", "verification": "checks",
    "style_check": "checks",
    "uncertainty": "uncertainty", "limitations": "uncertainty", "limits": "uncertainty",
    "notes": "uncertainty",
    "status": "status", "case_id": "case_id",
    "series": "series", "manifest": "series",
}


def load(p: str, default=None):
    if p and Path(p).exists():
        return json.loads(Path(p).read_text(encoding="utf-8"))
    return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--series", default="")
    ap.add_argument("--style", default="")
    ap.add_argument("--asset-map", default="")
    ap.add_argument("--style-check", default="")
    ap.add_argument("-o", "--out", default="/app/output/result.json")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    case = load(args.case, {}) or {}
    man = load(args.series, {}) or {}
    st = load(args.style, {}) or {}
    amap = load(args.asset_map, {}) or {}
    chk = load(args.style_check, {}) or {}

    figures = []
    for f in man.get("figures", []):
        figures.append({
            "figure_id": f.get("figure_id"),
            "svg": f.get("svg"),
            "png": f.get("png"),
            "canvas": f.get("canvas"),
            "n_nodes": f.get("n_nodes"),
            "n_edges": f.get("n_edges"),
            "assets": f.get("assets"),
            "roles": f.get("roles"),
            "label_sizes": f.get("label_sizes"),
            "sha256": f.get("sha256"),
            "png_engine": (f.get("png_result") or {}).get("engine"),
            "spec": f.get("spec"),
        })

    checks = {"style_check": {"ok": chk.get("ok"), "n_checks": chk.get("n_checks"),
                              "n_failed": chk.get("n_failed"),
                              "failed": [c["check"] for c in chk.get("checks", [])
                                         if not c.get("ok")]},
              "series": {"n_figures": man.get("n_figures"),
                         "warnings": man.get("warnings", [])}}

    uncertainty = []
    if not chk:
        uncertainty.append({"item": "style_check", "reason": "no consistency report was produced"})
    elif not chk.get("ok"):
        uncertainty.append({"item": "style_check",
                            "reason": f"{chk.get('n_failed')} checks failed: "
                                      f"{[c['check'] for c in chk.get('checks', []) if not c.get('ok')]}"})
    if any((f.get("png_engine") == "imagemagick") for f in figures):
        uncertainty.append({"item": "png_preview",
                            "reason": "PNG previews were rasterised by ImageMagick, whose SVG "
                                      "renderer is approximate for arrowheads and rounded corners"})
    if not figures:
        uncertainty.append({"item": "figures", "reason": "no figure was generated"})
    uncertainty.append({"item": "raster_assets",
                        "reason": "artworks supplied as bitmaps cannot be recoloured to the "
                                  "palette; they are placed in the same frame and recorded as "
                                  "kind=raster in the asset map"})
    uncertainty.append({"item": "scientific_content",
                        "reason": "the pipeline draws what the spec says and checks that every "
                                  "label and count survives; it does not verify the science"})

    result = {
        "case_id": case.get("case_id") or case.get("id") or "",
        "status": "success" if (figures and chk.get("ok")) else
                  ("partial" if figures else "failed"),
        "figures": figures,
        "style_config": {"path": args.style, "name": st.get("name"),
                         "version": st.get("version"),
                         "palette_roles": sorted((st.get("palette") or {}).get("roles", {})),
                         "typography": (st.get("typography") or {}).get("ladder"),
                         "font_family": (st.get("typography") or {}).get("family")},
        "asset_mapping": {"path": args.asset_map, "n_assets": amap.get("n_assets"),
                          "assets": {k: {"source": v.get("source"), "figures": v.get("figures")}
                                     for k, v in (amap.get("assets") or {}).items()},
                          "reuse_rule": amap.get("reuse_rule")},
        "series": {"manifest": args.series, "n_figures": man.get("n_figures"),
                   "style_name": man.get("style_name")},
        "checks": checks,
        "uncertainty": uncertainty,
    }

    contract = case.get("output_contract") or []
    missing = []
    for field in contract:
        if field in result:
            continue
        key = SYNONYMS.get(str(field).lower())
        if key and key in result:
            result[field] = result[key]
        else:
            missing.append(field)
    result["contract_missing"] = missing
    result["output_contract"] = contract

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False,
                              indent=2 if args.pretty else None), encoding="utf-8")
    print(json.dumps({"status": result["status"], "case_id": result["case_id"],
                      "figures": len(figures), "style_check_ok": chk.get("ok"),
                      "contract_missing": missing, "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
