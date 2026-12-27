#!/usr/bin/env python3
"""render_figure.py — draw one figure of the series from a spec, a style file and
the shared asset library.

    python3 scripts/render_figure.py --spec figures/fig1.json --style work/style.json \
            --assets-dir assets -o output/figures/fig1.svg --report work/fig1.report.json

The spec says WHAT is in the figure (which objects, in which order, with which
labels and connections).  The style file says HOW everything looks (palette roles,
type ladder, stroke widths, node geometry, grid spacing).  Nothing in the spec sets
a colour, a font size or a node size, which is what keeps a series uniform and makes
"replace one figure" a spec edit rather than a redesign.

Spec keys
    figure_id, title, orientation ("left-to-right" | "right-to-left" | "top-to-bottom")
    nodes: [{id, label, asset, role, col, row, shape?}]        (or explicit x, y)
    edges: [{from, to, label?, dashed?, arrow?}]
    annotations: [{text, at?, x?, y?, position?}]
    legend: [{role, label}]
    canvas: {w?, h?}         (optional; otherwise computed from the grid)
    panels: [{letter, title, nodes, edges, annotations}]        (optional multi-panel)

Output: an SVG that keeps every element as an element (editable, diffable) and a
report that records what the renderer decided (chosen label size, per-node geometry,
colours, assets), so the consistency check can verify the drawn file rather than
trusting the spec.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import svgkit as K  # noqa: E402
import style as ST  # noqa: E402
import assets as AS  # noqa: E402


class Ctx:
    def __init__(self, style: dict, assets_dir: str, report: dict):
        self.s = style
        self.assets_dir = assets_dir
        self.report = report
        self.parts: list[str] = []

    def add(self, s: str):
        self.parts.append("  " + s)


def legend_height(legend: list, style: dict, canvas_w: float, margin: float) -> float:
    """Height of the legend block: one row per wrapped line (same wrap as the drawing)."""
    if not legend:
        return 0.0
    sw = float(style["legend"]["swatch"])
    gap = float(style["legend"]["gap"])
    rh = float(style["legend"]["row_h"])
    lsize = ST.size_for(style, "legend")
    lx, rows = margin, 1
    for item in legend:
        iw = sw + 8 + K.text_width(item["label"], lsize)
        if lx + iw > canvas_w - margin and lx > margin:
            lx, rows = margin, rows + 1
        lx += iw + gap
    return rh * rows + 10


def node_tint(color: str, t: float) -> str:
    return K.mix("#FFFFFF", color, t)


def draw_asset(ctx: Ctx, asset_id: str, cx: float, cy: float, box: float, color: str) -> None:
    a = AS.get_asset(ctx.assets_dir, asset_id)
    x, y = cx - box / 2, cy - box / 2
    if a["kind"] == "line":
        sc = box / 100.0
        inner = a["inner"].replace("currentColor", color)
        ctx.add(f'<g class="asset" data-asset="{K.esc(asset_id)}" '
                f'transform="translate({K.n(x)},{K.n(y)}) scale({K.n(sc)})">{inner}</g>')
    else:
        ext = Path(a["file"]).suffix.lower().lstrip(".")
        mime = "png" if ext == "png" else ("jpeg" if ext in ("jpg", "jpeg") else ext)
        b64 = base64.b64encode(Path(a["file"]).read_bytes()).decode("ascii")
        ctx.add(f'<image class="asset raster" data-asset="{K.esc(asset_id)}" x="{K.n(x)}" '
                f'y="{K.n(y)}" width="{K.n(box)}" height="{K.n(box)}" '
                f'preserveAspectRatio="xMidYMid meet" '
                f'href="data:image/{mime};base64,{b64}"/>')
    ctx.report["assets_used"].add(asset_id)


def fit_label(text: str, width: float, style: dict) -> tuple[float, list[str]]:
    """Largest ladder size (stepping down by fit_step, never below min_font) whose
    wrapped label fits `width` in at most max_label_lines lines."""
    base = ST.size_for(style, "label")
    step = float(style["rules"]["fit_step"])
    min_font = float(style["rules"]["min_font"])
    max_lines = int(style["rules"]["max_label_lines"])
    def wrap(t, sz):
        out = []
        for chunk in str(t).split("\n"):
            out += K.wrap_text(chunk, sz, width, max_lines=max_lines)
        return out[:max_lines] or [""]
    size = base
    while True:
        lines = wrap(text, size)
        widest = max(K.text_width(l, size) for l in lines)
        if widest <= width or size <= min_font:
            return size, lines
        size = max(min_font, size - step)


def draw_node(ctx: Ctx, node: dict, x: float, y: float, style: dict, geom: dict) -> dict:
    s = style
    w, h, rx = geom["w"], geom["h"], geom["rx"]
    role = node.get("role", "stage")
    color = ST.role_color(s, role)
    fill = node_tint(color, float(s["node"]["tint"]))
    ctx.add(f'<g class="node" data-node="{K.esc(node["id"])}" data-role="{K.esc(role)}" '
            f'data-asset="{K.esc(node.get("asset", ""))}">')
    ctx.add(f'  <rect class="node-box" x="{K.n(x)}" y="{K.n(y)}" width="{K.n(w)}" '
            f'height="{K.n(h)}" rx="{K.n(rx)}" fill="{fill}" stroke="{color}" '
            f'stroke-width="{K.n(s["stroke"]["node"])}"/>')
    icon = float(s["node"]["icon_box"])
    cx = x + w / 2
    cy = y + float(s["node"]["label_pad"]) + icon / 2 + 2
    if node.get("asset"):
        draw_asset(ctx, node["asset"], cx, cy, icon, color)
    label = str(node.get("label", ""))
    size, lines = fit_label(label, w - 2 * float(s["node"]["text_pad"]), s)
    lx, ly = cx, y + h - float(s["node"]["label_pad"]) - (len(lines) - 1) * size * 1.15
    spans = "".join(
        f'<tspan x="{K.n(lx)}" dy="{K.n(0 if i == 0 else size * 1.15)}">{K.esc(t)}</tspan>'
        for i, t in enumerate(lines))
    ctx.add(f'  <text class="node-label" x="{K.n(lx)}" y="{K.n(ly)}" '
            f'font-family="{ST.font_family(s)}" font-size="{K.n(size)}" '
            f'fill="{ST.role_color(s, s["typography"]["color_roles"]["label"])}" '
            f'text-anchor="middle">{spans}</text>')
    ctx.add("</g>")
    return {"id": node["id"], "x": round(x, 2), "y": round(y, 2), "w": w, "h": h,
            "role": role, "asset": node.get("asset", ""), "label_size": size,
            "label_lines": lines}


def edge_anchor(a: dict, b: dict, geom: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    """Connect box border to box border along the centre line (axis-aligned)."""
    ax, ay = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
    bx, by = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    if abs(bx - ax) < 1e-6 or abs(by - ay) < 1e-6:
        if abs(bx - ax) >= abs(by - ay):      # horizontal
            sx = a["x"] + (a["w"] if bx > ax else 0)
            ex = b["x"] + (0 if bx > ax else b["w"])
            return (sx, ay), (ex, by)
        sy = a["y"] + (a["h"] if by > ay else 0)
        ey = b["y"] + (0 if by > ay else b["h"])
        return (ax, sy), (bx, ey)
    # elbow: leave from the right (or left) edge, arrive at the vertical side of b
    going_right = bx > ax
    sx = a["x"] + (a["w"] if going_right else 0)
    ex = b["x"] + (0 if going_right else b["w"])
    return (sx, ay), (ex, by)


def draw_edge(ctx: Ctx, e: dict, nodes_by_id: dict, style: dict, marker_id: str) -> dict:
    s = style
    a, b = nodes_by_id.get(e["from"]), nodes_by_id.get(e["to"])
    if not a or not b:
        raise KeyError(f"edge refers to an unknown node: {e}")
    (x1, y1), (x2, y2) = edge_anchor(a, b, s["node"])
    color = ST.role_color(s, s["typography"]["color_roles"]["annotation"])
    dash = f' stroke-dasharray="{s["stroke"]["dash"]}"' if e.get("dashed") else ""
    if abs(y1 - y2) < 1e-6 or abs(x1 - x2) < 1e-6:
        d = f"M {K.n(x1)} {K.n(y1)} L {K.n(x2)} {K.n(y2)}"
    else:
        mid = x1 + (x2 - x1) / 2
        d = f"M {K.n(x1)} {K.n(y1)} H {K.n(mid)} V {K.n(y2)} H {K.n(x2)}"
    mk = f' marker-end="url(#{marker_id})"' if e.get("arrow", True) else ""
    ctx.add(f'<path class="edge" data-from="{K.esc(e["from"])}" data-to="{K.esc(e["to"])}" '
            f'd="{d}" fill="none" stroke="{color}" '
            f'stroke-width="{K.n(s["stroke"]["connector"])}"{dash}{mk}/>')
    if e.get("label"):
        size = ST.size_for(s, "annotation")
        # the label sits under the connector, never on top of a box
        mx = (x1 + x2) / 2
        my = max(a["y"] + a["h"], b["y"] + b["h"]) + size + 4
        ctx.add(f'<text class="edge-label" x="{K.n(mx)}" y="{K.n(my)}" '
                f'font-family="{ST.font_family(s)}" font-size="{K.n(size)}" '
                f'fill="{color}" text-anchor="middle">{K.esc(e["label"])}</text>')
    return {"from": e["from"], "to": e["to"], "dashed": bool(e.get("dashed")),
            "label": e.get("label", "")}


def draw_block(ctx: Ctx, block: dict, style: dict, x0: float, y0: float,
               marker_id: str, geom: dict) -> dict:
    """Draw nodes / edges / annotations of one block starting at (x0, y0)."""
    s = style
    nodes, placed = [], {}
    for nd in block.get("nodes", []):
        if "col" in nd or "row" in nd:
            x = x0 + float(nd.get("col", 0)) * (geom["w"] + geom["gap_x"])
            y = y0 + float(nd.get("row", 0)) * (geom["h"] + geom["gap_y"])
        else:
            x = x0 + float(nd.get("x", 0))
            y = y0 + float(nd.get("y", 0))
        placed[nd["id"]] = {"id": nd["id"], "x": x, "y": y, "w": geom["w"], "h": geom["h"]}
        nodes.append((nd, x, y))
    # edges first so boxes sit on top of the line ends
    edges = [draw_edge(ctx, e, placed, s, marker_id) for e in block.get("edges", [])]
    out_nodes = [draw_node(ctx, nd, x, y, s, geom) for nd, x, y in nodes]
    notes = []
    for an in block.get("annotations", []):
        size = ST.size_for(s, "annotation")
        pos = an.get("position", "below")
        if an.get("at") and an["at"] in placed:
            p = placed[an["at"]]
            ax = p["x"] + p["w"] / 2
            ay = p["y"] + p["h"] + size + 6 if pos == "below" else p["y"] - 8
        else:
            ax, ay = x0 + float(an.get("x", 0)), y0 + float(an.get("y", 0))
        ctx.add(f'<text class="annotation" x="{K.n(ax)}" y="{K.n(ay)}" '
                f'font-family="{ST.font_family(s)}" font-size="{K.n(size)}" '
                f'fill="{ST.role_color(s, s["typography"]["color_roles"]["annotation"])}" '
                f'text-anchor="middle">{K.esc(an["text"])}</text>')
        notes.append({"text": an["text"], "x": round(ax, 2), "y": round(ay, 2)})
    xs = [n["x"] + n["w"] for n in placed.values()] or [x0]
    ys = [n["y"] + n["h"] for n in placed.values()] or [y0]
    bbox = {"w": max(xs) - x0, "h": max(ys) - y0}
    ann = ST.size_for(s, "annotation")
    for e in block.get("edges", []):
        if e.get("label"):
            bbox["h"] = max(bbox["h"], bbox["h"] + ann + 6)
    # annotations below the last row still take space
    for nt in notes:
        bbox["h"] = max(bbox["h"], nt["y"] + 6 - y0)
    return {"nodes": out_nodes, "edges": edges, "annotations": notes, "bbox": bbox}


def render(spec: dict, style: dict, assets_dir: str) -> tuple[str, dict]:
    s = style
    margin = float(s["canvas"]["margin"])
    geom = {"w": float(s["node"]["w"]), "h": float(s["node"]["h"]),
            "lx": float(s["node"]["gap_x"]), "ly": float(s["node"]["gap_y"]),
            "rx": float(s["node"]["rx"]), "gap_x": float(s["node"]["gap_x"]),
            "gap_y": float(s["node"]["gap_y"])}
    marker_id = "arrow"
    report = {"figure_id": spec.get("figure_id", ""), "assets_used": set(),
              "label_sizes": [], "nodes": [], "edges": [], "annotations": [],
              "canvas": {}, "asset_sizes": {}}
    ctx = Ctx(style, assets_dir, report)

    title = spec.get("title", "")
    t_size = ST.size_for(s, "title")
    title_h = t_size * 1.7 if title else 0.0
    top = margin + title_h

    panels = spec.get("panels")
    if panels:
        n_cols = int(spec.get("panel_cols", len(panels)))
        per_cell = []
        for pnl in panels:
            tmp = Ctx(style, assets_dir, {"assets_used": set()})
            probe = draw_block(tmp, pnl, s, 0.0, 0.0, marker_id, geom)
            per_cell.append({"panel": pnl, "bbox": probe["bbox"]})
        cell_w = max(c["bbox"]["w"] for c in per_cell)
        cell_h = max(c["bbox"]["h"] for c in per_cell)
        gap = float(s["panel"]["gap"]) + 20
        n_rows = (len(per_cell) + n_cols - 1) // n_cols
        content_w = n_cols * cell_w + (n_cols - 1) * gap
        content_h = n_rows * cell_h + (n_rows - 1) * gap
        legend = spec.get("legend") or []
        canvas_w = (spec.get("canvas") or {}).get("w") or content_w + 2 * margin
        leg_h = legend_height(legend, s, canvas_w, margin)
        canvas_h = (spec.get("canvas") or {}).get("h") or content_h + top + margin + leg_h
        report["canvas"] = {"w": round(canvas_w, 1), "h": round(canvas_h, 1)}
        ctx.parts.append(f'  <rect class="bg" x="0" y="0" width="{K.n(canvas_w)}" '
                         f'height="{K.n(canvas_h)}" fill="{s["canvas"]["bg"]}"/>')
        ctx.parts.append("  " + K.arrow_marker_def(marker_id, ST.role_color(s, s["typography"]["color_roles"]["annotation"]), float(s["arrow"]["size"])).strip())
        ctx.parts.append(f'  <rect class="frame" x="0.5" y="0.5" width="{K.n(canvas_w - 1)}" '
                         f'height="{K.n(canvas_h - 1)}" rx="{K.n(s["canvas"]["border"]["rx"])}" '
                         f'fill="none" stroke="{s["canvas"]["border"]["color"]}" '
                         f'stroke-width="{K.n(s["canvas"]["border"]["width"])}"/>')
        if title:
            ctx.parts.append(f'  <text class="fig-title" x="{K.n(margin)}" y="{K.n(margin + t_size)}" '
                             f'font-family="{ST.font_family(s)}" font-size="{K.n(t_size)}" '
                             f'font-weight="{s["typography"]["weights"].get("title", "bold")}" '
                             f'fill="{ST.role_color(s, s["typography"]["color_roles"]["title"])}" '
                             f'text-anchor="start">{K.esc(title)}</text>')
        psize = ST.size_for(s, "panel")
        for i, cell in enumerate(per_cell):
            r, c = divmod(i, n_cols)
            px = margin + c * (cell_w + gap)
            py = top + r * (cell_h + gap) + psize + 8
            pnl = cell["panel"]
            if pnl.get("letter"):
                ctx.add(f'<text class="panel-letter" x="{K.n(px)}" y="{K.n(py - 8)}" '
                        f'font-family="{ST.font_family(s)}" font-size="{K.n(psize)}" '
                        f'font-weight="{s["typography"]["weights"].get("panel", "bold")}" '
                        f'fill="{ST.role_color(s, s["typography"]["color_roles"]["panel"])}" '
                        f'text-anchor="start">{K.esc(pnl["letter"])}</text>')
            if pnl.get("title"):
                lw = K.text_width(pnl["letter"] + " ", psize) if pnl.get("letter") else 0
                ctx.add(f'<text class="panel-title" x="{K.n(px + lw + (4 if lw else 0))}" '
                        f'y="{K.n(py - 8)}" font-family="{ST.font_family(s)}" font-size="{K.n(psize)}" '
                        f'fill="{ST.role_color(s, s["typography"]["color_roles"]["panel"])}" '
                        f'text-anchor="start">{K.esc(pnl["title"])}</text>')
            res = draw_block(ctx, pnl, s, px, py, marker_id, geom)
            report["nodes"] += res["nodes"]
            report["edges"] += res["edges"]
            report["annotations"] += res["annotations"]
        leg_y = canvas_h - margin - leg_h + 8
    else:
        probe = Ctx(style, assets_dir, {"assets_used": set()})
        bbox = draw_block(probe, spec, s, 0.0, 0.0, marker_id, geom)["bbox"]
        legend = spec.get("legend") or []
        canvas_w = (spec.get("canvas") or {}).get("w") or bbox["w"] + 2 * margin
        leg_h = legend_height(legend, s, canvas_w, margin)
        canvas_h = (spec.get("canvas") or {}).get("h") or bbox["h"] + top + margin + leg_h
        report["canvas"] = {"w": round(canvas_w, 1), "h": round(canvas_h, 2)}
        ctx.parts.append(f'  <rect class="bg" x="0" y="0" width="{K.n(canvas_w)}" '
                         f'height="{K.n(canvas_h)}" fill="{s["canvas"]["bg"]}"/>')
        ctx.parts.append("  " + K.arrow_marker_def(marker_id, ST.role_color(s, s["typography"]["color_roles"]["annotation"]), float(s["arrow"]["size"])).strip())
        ctx.parts.append(f'  <rect class="frame" x="0.5" y="0.5" width="{K.n(canvas_w - 1)}" '
                         f'height="{K.n(canvas_h - 1)}" rx="{K.n(s["canvas"]["border"]["rx"])}" '
                         f'fill="none" stroke="{s["canvas"]["border"]["color"]}" '
                         f'stroke-width="{K.n(s["canvas"]["border"]["width"])}"/>')
        if title:
            ctx.parts.append(f'  <text class="fig-title" x="{K.n(margin)}" y="{K.n(margin + t_size)}" '
                             f'font-family="{ST.font_family(s)}" font-size="{K.n(t_size)}" '
                             f'font-weight="{s["typography"]["weights"].get("title", "bold")}" '
                             f'fill="{ST.role_color(s, s["typography"]["color_roles"]["title"])}" '
                             f'text-anchor="start">{K.esc(title)}</text>')
        res = draw_block(ctx, spec, s, margin, top, marker_id, geom)
        report["nodes"] += res["nodes"]
        report["edges"] += res["edges"]
        report["annotations"] += res["annotations"]
        leg_y = canvas_h - margin - leg_h + 8

    if legend:
        sw = float(s["legend"]["swatch"])
        gap = float(s["legend"]["gap"])
        rh = float(s["legend"]["row_h"])
        lsize = ST.size_for(s, "legend")
        lx, ly, row = margin, leg_y, 0
        for item in legend:
            iw = sw + 8 + K.text_width(item["label"], lsize)
            if lx + iw > canvas_w - margin and lx > margin:
                lx, ly, row = margin, ly + rh, row + 1
            col = ST.role_color(s, item["role"])
            ctx.add(f'<g class="legend-item"><rect x="{K.n(lx)}" y="{K.n(ly)}" width="{K.n(sw)}" '
                    f'height="{K.n(sw)}" rx="3" fill="{node_tint(col, float(s["node"]["tint"]))}" '
                    f'stroke="{col}" stroke-width="{K.n(s["stroke"]["thin"])}"/>'
                    f'<text x="{K.n(lx + sw + 8)}" y="{K.n(ly + sw - 3)}" '
                    f'font-family="{ST.font_family(s)}" font-size="{K.n(lsize)}" '
                    f'fill="{ST.role_color(s, s["typography"]["color_roles"]["legend"])}">'
                    f'{K.esc(item["label"])}</text></g>')
            lx += iw + gap

    report["label_sizes"] = [n["label_size"] for n in report["nodes"]]
    report["assets_used"] = sorted(report["assets_used"])
    head = K.svg_open(report["canvas"]["w"], report["canvas"]["h"], title or spec.get("figure_id", ""))
    svg = "\n".join(head + ctx.parts + ["</svg>", ""])
    report["n_nodes"] = len(report["nodes"])
    report["n_edges"] = len(report["edges"])
    report["palette_roles"] = sorted({n["role"] for n in report["nodes"]})
    return svg, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--style", default="")
    ap.add_argument("--assets-dir", default=str(AS.DEFAULT_DIR))
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    st = ST.load(args.style or None, spec.get("style_overrides"))
    problems = ST.validate(st)
    if problems:
        print(json.dumps({"status": "failed", "problems": problems}, ensure_ascii=False))
        return 2
    try:
        svg, report = render(spec, st, args.assets_dir)
    except (KeyError, FileNotFoundError) as e:
        print(json.dumps({"status": "failed", "reason": f"{type(e).__name__}: {e}"},
                         ensure_ascii=False))
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    rep_path = Path(args.report) if args.report else out.with_suffix(".report.json")
    rep_path.parent.mkdir(parents=True, exist_ok=True)
    rep_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "figure": spec.get("figure_id"), "svg": str(out),
                      "canvas": report["canvas"], "n_nodes": report["n_nodes"],
                      "n_edges": report["n_edges"], "assets": report["assets_used"],
                      "label_sizes": sorted(set(report["label_sizes"]))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
