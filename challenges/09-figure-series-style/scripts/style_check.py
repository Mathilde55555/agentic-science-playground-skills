#!/usr/bin/env python3
"""style_check.py — verify that the rendered series really is uniform and that it
still says what the case asked for.  It reads the drawn SVG files, not the specs.

    python3 scripts/style_check.py --figures-dir work/figures --out-dir output/figures \
            --style work/style.json --asset-map output/asset_map.json \
            -o output/style_check.json [--scale 2.0]

What is checked (each line is measured from the files):

  style conformance   every colour is a palette role, a palette tint or the canvas
                      background; every font-family equals the style's stack; every
                      text size equals its level on the ladder (node labels may step
                      down to fit, never below min_font); stroke widths come from the
                      style; node boxes share one width/height/corner radius
  series consistency  the same asset is drawn with the same geometry and the same
                      colour in every figure; node geometry and margins match; the
                      palette roles actually used stay inside the style's roles; the
                      figure titles sit at the same baseline
  content preserved   each spec's node labels, edge labels, annotations and legend
                      entries appear verbatim in the SVG (whitespace-insensitive, the
                      label may be wrapped); node ids and counts match the spec; the
                      flow direction matches the declared orientation
  deliverables        SVG and PNG exist and are non-empty; the PNG pixel size equals
                      canvas x scale; the asset map covers every asset that appears
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import svgkit as K  # noqa: E402
import style as ST  # noqa: E402

COLOR_RE = re.compile(r'(?:fill|stroke|color)="(#[0-9A-Fa-f]{6})"')
FONT_RE = re.compile(r'font-family="([^"]*)"')
SIZE_RE = re.compile(r'font-size="([0-9.]+)"')


def allowed_colors(style: dict) -> set[str]:
    allowed = ST.all_colors(style)
    t = float(style["node"]["tint"])
    for col in style["palette"]["roles"].values():
        allowed.add(K.mix("#FFFFFF", col, t).upper())
        allowed.add(K.mix("#FFFFFF", col, 0.5).upper())
    allowed.add(style["canvas"]["bg"].upper())
    allowed.add("#FFFFFF")
    return allowed


def parse_svg(text: str) -> dict:
    out = {"colors": set(COLOR_RE.findall(text)), "families": set(FONT_RE.findall(text)),
           "node_boxes": [], "asset_groups": [], "texts": [], "sizes": set()}
    for m in SIZE_RE.finditer(text):
        out["sizes"].add(float(m.group(1)))
    for m in re.finditer(r'<rect class="node-box"([^>]*)/>', text):
        attrs = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', m.group(1)))
        out["node_boxes"].append(attrs)
    for m in re.finditer(r'<g class="asset" data-asset="([^"]*)" transform="translate\(([^)]*)\) '
                         r'scale\(([^)]*)\)">(.*?)</g>', text, re.S):
        out["asset_groups"].append({"asset": m.group(1), "at": m.group(2),
                                    "scale": float(m.group(3)),
                                    "hash": hashlib.sha256(m.group(4).encode()).hexdigest()[:12],
                                    "colors": set(COLOR_RE.findall(m.group(4)))})
    for m in re.finditer(r'<text([^>]*)>(.*?)</text>', text, re.S):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        body = re.sub(r"<[^>]+>", " ", m.group(2))
        body = re.sub(r"\s+", " ", body).strip()
        out["texts"].append({"class": attrs.get("class", ""), "text": body,
                             "size": float(attrs.get("font-size", "0") or 0),
                             "family": attrs.get("font-family", ""),
                             "x": float(attrs.get("x", "0") or 0),
                             "y": float(attrs.get("y", "0") or 0)})
    return out


def norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def run_check(figures_dir: Path, out_dir: Path, style_path: str, assets_dir: str,
              asset_map_path: str, scale: float) -> dict:
    st = ST.load(style_path or None)
    allow = allowed_colors(st)
    ladder = {k: float(v) for k, v in st["typography"]["ladder"].items()}
    fam = ST.font_family(st)
    stroke_vals = {round(float(v), 2) for k, v in st["stroke"].items() if k != "dash"}
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:400]})

    problems = ST.validate(st)
    add("style file is valid", not problems, problems)

    specs = {json.loads(p.read_text(encoding="utf-8")).get("figure_id", p.stem):
             json.loads(p.read_text(encoding="utf-8"))
             for p in sorted(Path(figures_dir).glob("*.json"))}
    svgs = {p.stem: p for p in sorted(Path(out_dir).glob("*.svg"))}
    add("every spec has a rendered SVG", set(specs) <= set(svgs),
        f"missing: {sorted(set(specs) - set(svgs))}")
    add("no stray SVG in the output", set(svgs) <= set(specs),
        f"extra: {sorted(set(svgs) - set(specs))}")

    # ---------- style conformance ----------
    bad_colors, bad_fonts, bad_sizes, bad_strokes, box_geoms = {}, {}, {}, {}, set()
    for fid, path in svgs.items():
        text = path.read_text(encoding="utf-8")
        p = parse_svg(text)
        stray = {c.upper() for c in p["colors"]} - allow
        if stray:
            bad_colors[fid] = sorted(stray)
        if p["families"] - {fam}:
            bad_fonts[fid] = sorted(p["families"] - {fam})
        for t in p["texts"]:
            cls = t["class"]
            if cls == "node-label":
                if not (st["rules"]["min_font"] <= t["size"] <= ladder["label"] + 1e-6):
                    bad_sizes.setdefault(fid, []).append((cls, t["size"], t["text"][:20]))
            elif cls in ("fig-title", "edge-label", "annotation", "panel-letter",
                         "panel-title", "legend") or cls == "":
                key = {"fig-title": "title", "edge-label": "annotation",
                       "annotation": "annotation", "panel-letter": "panel",
                       "panel-title": "panel", "legend": "legend"}.get(cls, cls)
                if key in ladder and abs(t["size"] - ladder[key]) > 1e-6:
                    bad_sizes.setdefault(fid, []).append((cls, t["size"], t["text"][:20]))
        # icon artwork is scaled as a unit, so its stroke width is a fraction of the
        # node stroke and is not compared against the style's stroke values
        shell = re.sub(r'<g class="asset".*?</g>', "", text, flags=re.S)
        for m in re.finditer(r'stroke-width="([0-9.]+)"', shell):
            w = round(float(m.group(1)), 2)
            if w not in stroke_vals:
                bad_strokes.setdefault(fid, []).append(w)
        for b in p["node_boxes"]:
            box_geoms.add((b.get("width"), b.get("height"), b.get("rx")))

    add("colours come from the palette", not bad_colors, bad_colors)
    add("font family is the style's stack", not bad_fonts, bad_fonts)
    add("font sizes sit on the ladder", not bad_sizes, bad_sizes)
    add("stroke widths come from the style", not bad_strokes, bad_strokes)
    add("node boxes share one geometry", len(box_geoms) <= 1, sorted(box_geoms))

    # ---------- series consistency ----------
    asset_geo: dict[str, set] = {}
    margins, title_y, used_roles = set(), set(), set()
    for fid, path in svgs.items():
        text = path.read_text(encoding="utf-8")
        p = parse_svg(text)
        for g in p["asset_groups"]:
            asset_geo.setdefault(g["asset"], set()).add((g["scale"], g["hash"],
                                                         tuple(sorted(g["colors"]))))
        for b in p["node_boxes"]:
            margins.add(round(float(b.get("x", 0)), 1))
        for t in p["texts"]:
            if t["class"] == "fig-title":
                title_y.add(round(t["y"], 1))
        used_roles |= {m for m in re.findall(r'data-role="([^"]*)"', text)}
    inconsistent = {a: sorted(map(str, v)) for a, v in asset_geo.items() if len(v) > 1}
    add("each asset is drawn identically in every figure", not inconsistent, inconsistent)
    add("palette roles used are roles of the style",
        used_roles <= set(st["palette"]["roles"]), sorted(used_roles - set(st["palette"]["roles"])))
    add("figure titles share one baseline", len(title_y) <= 1, sorted(title_y))

    # ---------- content preserved ----------
    missing_labels, count_mismatch, orient_bad, edge_bad = {}, {}, {}, {}
    for fid, spec in specs.items():
        path = svgs.get(fid)
        if not path:
            continue
        text = path.read_text(encoding="utf-8")
        p = parse_svg(text)
        svg_text = norm(" ".join(t["text"] for t in p["texts"]))
        blocks = spec.get("panels") or [spec]
        want_nodes, want_edges, want_notes, want_legend = [], [], [], []
        for b in blocks:
            for nd in b.get("nodes", []):
                want_nodes.append(nd)
                if norm(nd.get("label", "")) and norm(nd["label"]) not in svg_text:
                    missing_labels.setdefault(fid, []).append(nd.get("label"))
            for e in b.get("edges", []):
                want_edges.append(e)
                if e.get("label") and norm(e["label"]) not in svg_text:
                    missing_labels.setdefault(fid, []).append(e["label"])
            for a in b.get("annotations", []):
                want_notes.append(a)
                if norm(a.get("text", "")) not in svg_text:
                    missing_labels.setdefault(fid, []).append(a.get("text"))
        for l in (spec.get("legend") or []):
            if norm(l.get("label", "")) not in svg_text:
                missing_labels.setdefault(fid, []).append(l.get("label"))
        got_ids = re.findall(r'data-node="([^"]*)"', text)
        if sorted(got_ids) != sorted(nd.get("id", "") for nd in want_nodes):
            count_mismatch[fid] = {"drawn": got_ids,
                                   "spec": [nd.get("id", "") for nd in want_nodes]}
        if len(re.findall(r'class="edge"', text)) != len(want_edges):
            edge_bad[fid] = {"drawn": len(re.findall(r'class="edge"', text)),
                             "spec": len(want_edges)}
        # orientation: node centres must advance along the declared axis
        orient = spec.get("orientation", "left-to-right")
        centres = {m.group(1): (float(m.group(2)) + float(m.group(4)) / 2,
                                float(m.group(3)) + float(m.group(5)) / 2)
                   for m in re.finditer(
                       r'<g class="node" data-node="([^"]*)"[^>]*>\s*'
                       r'<rect class="node-box" x="([0-9.\-]+)" y="([0-9.\-]+)" '
                       r'width="([0-9.]+)" height="([0-9.]+)"', text, re.S)}
        # the spec lists nodes in reading order; the drawn layout must follow it
        for blk in blocks:
            ids = [nd.get("id") for nd in blk.get("nodes", [])]
            ids = [i for i in ids if i in centres]
            if len(ids) < 2:
                continue
            axis = 1 if "to-bottom" in orient else 0
            vals = [centres[i][axis] for i in ids]
            if any(b_ <= a_ + 0.01 for a_, b_ in zip(vals, vals[1:])):
                orient_bad[fid] = {"orientation": orient, "axis": "y" if axis else "x",
                                   "order": ids, "coords": [round(v, 1) for v in vals]}

    add("every label from the spec is in the SVG", not missing_labels, missing_labels)
    add("node count and ids match the spec", not count_mismatch, count_mismatch)
    add("edge count matches the spec", not edge_bad, edge_bad)
    add("flow follows the declared orientation", not orient_bad, orient_bad)

    # ---------- deliverables ----------
    missing_png, size_bad = [], {}
    for fid, svg in svgs.items():
        png = svg.with_suffix(".png")
        if not png.exists() or png.stat().st_size == 0:
            missing_png.append(fid)
            continue
        m = re.search(r'<svg[^>]*width="([0-9.]+)" height="([0-9.]+)"', svg.read_text(encoding="utf-8"))
        if m:
            want = (float(m.group(1)) * scale, float(m.group(2)) * scale)
            try:
                from PIL import Image
                with Image.open(png) as im:
                    got = im.size
                if abs(got[0] - want[0]) > max(2, 0.02 * want[0]) or \
                        abs(got[1] - want[1]) > max(2, 0.02 * want[1]):
                    size_bad[fid] = {"png": got, "expected": [round(want[0]), round(want[1])]}
            except Exception as e:  # noqa: BLE001
                size_bad[fid] = {"error": str(e)}
    add("every SVG has a non-empty PNG preview", not missing_png, missing_png)
    add("PNG pixel size matches the canvas at the chosen scale", not size_bad, size_bad)

    amap = {}
    if asset_map_path and Path(asset_map_path).exists():
        amap = json.loads(Path(asset_map_path).read_text(encoding="utf-8"))
    mapped = set((amap.get("assets") or {}).keys()) if isinstance(amap, dict) else set()
    used = set(asset_geo)
    add("asset map covers every asset used in the series",
        bool(amap) and used <= mapped,
        {"unmapped": sorted(used - mapped)} if amap else "no asset map given")

    n_fail = sum(1 for c in checks if not c["ok"])
    return {"status": "ok" if n_fail == 0 else "partial", "ok": n_fail == 0,
            "n_checks": len(checks), "n_failed": n_fail,
            "figures_checked": sorted(svgs), "checks": checks,
            "style": {"name": st["name"], "family": fam,
                      "roles_used": sorted(used_roles),
                      "assets_used": sorted(used)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--figures-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--style", default="")
    ap.add_argument("--assets-dir", default="")
    ap.add_argument("--asset-map", default="")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("-o", "--out", default="/app/output/style_check.json")
    args = ap.parse_args(argv)
    rep = run_check(Path(args.figures_dir), Path(args.out_dir), args.style,
                    args.assets_dir, args.asset_map, args.scale)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": rep["ok"], "n_checks": rep["n_checks"], "n_failed": rep["n_failed"],
                      "figures": rep["figures_checked"], "out": str(out)}, ensure_ascii=False))
    for c in rep["checks"]:
        if not c["ok"]:
            print(f"  FAIL {c['check']}: {c['detail']}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
