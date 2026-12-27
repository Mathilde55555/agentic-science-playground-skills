#!/usr/bin/env python3
"""make_asset_map.py — write the reusable asset-to-figure mapping.

    python3 scripts/make_asset_map.py --manifest output/series.json \
            --assets-dir assets -o output/asset_map.json

Two views of the same information, both meant to be reused when a figure is added
or replaced:

    assets[asset_id]  = where the artwork comes from, how it is drawn, and which
                        figures / nodes use it
    figures[fig_id]   = node id -> label, asset, role, and the label size that was
                        actually drawn

A new figure that reuses `column` automatically inherits the same artwork, the same
colour role and the same drawing size; a replaced figure has to declare which asset
it uses and the check will compare it against the rest of the series.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assets as AS  # noqa: E402


def build(manifest: dict, assets_dir: str | Path, style_path: str = "") -> dict:
    idx = AS.load_index(assets_dir)
    assets, figures = {}, {}
    for f in manifest.get("figures", []):
        fid = f["figure_id"]
        nodes = {}
        for nd in f.get("nodes", []):
            a = nd.get("asset", "")
            nodes[nd["id"]] = {"label": nd.get("label", ""), "asset": a,
                               "role": nd.get("role", ""),
                               "label_size": nd.get("label_size")}
            if a:
                e = assets.setdefault(a, {
                    "title": idx.get(a, {}).get("title", a),
                    "source": idx.get(a, {}).get("source", "built-in"),
                    "file": idx.get(a, {}).get("file", ""),
                    "kind": idx.get(a, {}).get("kind", "line"),
                    "rule": "colour = palette role of the node; drawn at the style's "
                            "icon_box size; same artwork in every figure",
                    "figures": [], "nodes": []})
                if fid not in e["figures"]:
                    e["figures"].append(fid)
                e["nodes"].append(f"{fid}:{nd['id']}")
        figures[fid] = {"svg": f.get("svg", ""), "png": f.get("png", ""),
                        "canvas": f.get("canvas"), "n_nodes": f.get("n_nodes"),
                        "nodes": nodes}
    return {"style": style_path, "series_manifest": manifest.get("style"),
            "n_assets": len(assets), "n_figures": len(figures),
            "assets": assets, "figures": figures,
            "reuse_rule": "a figure added later refers to these asset ids and role "
                          "names; it must not introduce a new colour, font or icon size"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--assets-dir", default=str(AS.DEFAULT_DIR))
    ap.add_argument("--style", default="")
    ap.add_argument("-o", "--out", default="/app/output/asset_map.json")
    args = ap.parse_args(argv)
    man = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    amap = build(man, args.assets_dir, args.style)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(amap, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "n_assets": amap["n_assets"],
                      "n_figures": amap["n_figures"], "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
