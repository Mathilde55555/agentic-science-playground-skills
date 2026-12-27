#!/usr/bin/env python3
"""template_inspect.py — read a .pptx template and record what it actually offers:
slide size, masters, layouts, the placeholders inside each layout (with geometry),
the theme fonts (latin + East Asian) and the theme colours.

    python3 scripts/template_inspect.py --template /input/template.pptx \
            -o /app/work/template_profile.json

The profile is what later steps bind to: fill_template.py chooses a layout from it
and records which placeholder each text box came from, so the inheritance chain
slide -> layout -> master -> theme can be checked afterwards.

Works with python-pptx when installed; otherwise it reads the XML parts directly.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

EMU_IN = 914400


def _geom(shape) -> list[float] | None:
    try:
        if shape.left is None or shape.width is None:
            return None
        return [round(shape.left / EMU_IN, 2), round(shape.top / EMU_IN, 2),
                round(shape.width / EMU_IN, 2), round(shape.height / EMU_IN, 2)]
    except Exception:
        return None


def profile_pptx(path: str) -> dict:
    from pptx import Presentation
    prs = Presentation(path)
    layouts = []
    for i, lay in enumerate(prs.slide_layouts):
        phs = []
        for sh in lay.shapes:
            if not sh.is_placeholder:
                continue
            pf = sh.placeholder_format
            phs.append({"idx": pf.idx, "type": str(pf.type), "name": sh.name,
                        "geom": _geom(sh)})
        layouts.append({"index": i, "name": lay.name,
                        "type": str(getattr(lay, "type", "") or ""),
                        "n_placeholders": len(phs), "placeholders": phs})
    masters = []
    for m in prs.slide_masters:
        masters.append({"name": m.name, "n_layouts": len(m.slide_layouts),
                        "n_shapes": len(m.shapes)})
    theme = {}
    try:
        theme["colors"] = _theme_colors_pptx(prs)
        theme["fonts"] = _theme_fonts_pptx(prs)
    except Exception:
        pass
    return {"engine": "python-pptx", "path": path,
            "slide_size_in": [round(prs.slide_width / EMU_IN, 3),
                              round(prs.slide_height / EMU_IN, 3)],
            "masters": masters, "layouts": layouts, "theme": theme,
            "n_layouts": len(layouts),
            "n_placeholders": sum(l["n_placeholders"] for l in layouts)}


def _theme_colors_pptx(prs) -> dict:
    from pptx.oxml.ns import qn
    out = {}
    for m in prs.slide_masters:
        el = m.element
        # the theme part lives next to the master, reachable through its rels
        for rel in m.part.rels.values():
            if "theme" in rel.reltype:
                xml = rel.target_part.blob.decode("utf-8", "replace")
                for name, val in re.findall(r"<a:(dk1|lt1|dk2|lt2|accent\d|hlink)>\s*"
                                            r"<a:srgbClr val=\"([0-9A-Fa-f]{6})\"", xml):
                    out[name] = val.upper()
                break
        if out:
            break
    return out


def _theme_fonts_pptx(prs) -> dict:
    out = {}
    for m in prs.slide_masters:
        for rel in m.part.rels.values():
            if "theme" in rel.reltype:
                xml = rel.target_part.blob.decode("utf-8", "replace")
                for tag, key in (("majorFont", "major"), ("minorFont", "minor")):
                    m2 = re.search(rf"<a:{tag}>\s*<a:latin typeface=\"([^\"]*)\"", xml)
                    m3 = re.search(rf"<a:{tag}>.*?<a:ea typeface=\"([^\"]*)\"", xml, re.S)
                    out[f"{key}_latin"] = m2.group(1) if m2 else ""
                    out[f"{key}_ea"] = m3.group(1) if m3 else ""
                break
        if out:
            break
    return out


def profile_xml(path: str) -> dict:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        pres = z.read("ppt/presentation.xml").decode("utf-8", "replace")
        m = re.search(r'<p:sldSz cx="(\d+)" cy="(\d+)"', pres)
        size = [round(int(m.group(1)) / EMU_IN, 3), round(int(m.group(2)) / EMU_IN, 3)] if m else []
        layouts = []
        for i, name in enumerate(sorted([n for n in names
                                         if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n)],
                                        key=lambda n: int(re.findall(r"\d+", n)[0]))):
            xml = z.read(name).decode("utf-8", "replace")
            nm = re.search(r'<p:cSld name="([^"]*)"', xml)
            phs = []
            for blk in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
                ph = re.search(r'<p:ph([^/]*)/>', blk)
                if not ph:
                    continue
                attrs = ph.group(1)
                idx = re.search(r'idx="(\d+)"', attrs)
                tp = re.search(r'type="([^"]+)"', attrs)
                phs.append({"idx": int(idx.group(1)) if idx else 0,
                            "type": tp.group(1) if tp else "body",
                            "name": None, "geom": None})
            layouts.append({"index": i, "name": nm.group(1) if nm else f"layout{i}",
                            "type": "", "n_placeholders": len(phs), "placeholders": phs})
        theme = {"colors": {}, "fonts": {}}
        th = [n for n in names if n.startswith("ppt/theme/theme") and n.endswith(".xml")]
        if th:
            xml = z.read(th[0]).decode("utf-8", "replace")
            for name_, val in re.findall(r"<a:(dk1|lt1|dk2|lt2|accent\d|hlink)>\s*"
                                         r"<a:srgbClr val=\"([0-9A-Fa-f]{6})\"", xml):
                theme["colors"][name_] = val.upper()
            for tag, key in (("majorFont", "major"), ("minorFont", "minor")):
                m2 = re.search(rf"<a:{tag}>\s*<a:latin typeface=\"([^\"]*)\"", xml)
                m3 = re.search(rf"<a:{tag}>.*?<a:ea typeface=\"([^\"]*)\"", xml, re.S)
                theme["fonts"][f"{key}_latin"] = m2.group(1) if m2 else ""
                theme["fonts"][f"{key}_ea"] = m3.group(1) if m3 else ""
        return {"engine": "xml", "path": path, "slide_size_in": size,
                "masters": [{"name": "master1", "n_layouts": len(layouts)}],
                "layouts": layouts, "theme": theme, "n_layouts": len(layouts),
                "n_placeholders": sum(l["n_placeholders"] for l in layouts)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True)
    ap.add_argument("-o", "--out", default="/app/work/template_profile.json")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)
    p = Path(args.template)
    if not p.exists():
        print(json.dumps({"status": "failed", "reason": f"template not found: {p}"}))
        return 2
    try:
        import pptx  # noqa: F401
        prof = profile_pptx(str(p))
    except Exception:
        prof = profile_xml(str(p))
    prof["status"] = "ok"
    prof["n_layouts"] = len(prof["layouts"])
    prof["n_placeholders"] = sum(l["n_placeholders"] for l in prof["layouts"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(prof, ensure_ascii=False, indent=2 if args.pretty else None),
                   encoding="utf-8")
    print(json.dumps({"status": "ok", "engine": prof["engine"],
                      "slide_size_in": prof["slide_size_in"],
                      "n_layouts": prof["n_layouts"], "n_placeholders": prof["n_placeholders"],
                      "fonts": prof["theme"].get("fonts", {}),
                      "n_colors": len(prof["theme"].get("colors", {})),
                      "out": str(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
