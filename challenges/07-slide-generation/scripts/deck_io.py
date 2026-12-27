#!/usr/bin/env python3
"""deck_io.py — read and edit an existing .pptx without breaking its masters.

    python3 scripts/deck_io.py --deck deck.pptx --dump deck.json

python-pptx is used when available; otherwise the package is edited at the XML
level (only the text runs of the target shape are touched, every other part of
the package is copied byte for byte, so the master, the layouts and the theme stay
exactly as the author made them).

A shape is addressed by `slide` (1-based) plus `target`:
    "title"    the title placeholder (or the first shape when there is none)
    "body"     the largest text shape that is not the title
    "notes"    the speaker notes of that slide
    "shape:N"  the N-th shape (1-based, in document order)
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def have_pptx() -> bool:
    try:
        import pptx  # noqa: F401
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- reading
def dump_pptx(path: str) -> dict:
    """Structured view of the deck: per slide the text shapes and the notes."""
    if have_pptx():
        from pptx import Presentation
        prs = Presentation(path)
        slides = []
        for i, s in enumerate(prs.slides, start=1):
            shapes = []
            for j, sh in enumerate(s.shapes, start=1):
                if not sh.has_text_frame:
                    continue
                ph = None
                try:
                    if sh.is_placeholder:
                        ph = str(sh.placeholder_format.type)
                except Exception:
                    ph = None
                shapes.append({"index": j, "name": sh.name, "placeholder": ph,
                               "text": sh.text_frame.text})
            notes = ""
            if s.has_notes_slide:
                notes = s.notes_slide.notes_text_frame.text
            slides.append({"index": i, "shapes": shapes, "notes": notes,
                           "layout": (s.slide_layout.name if s.slide_layout else None)})
        return {"path": str(path), "engine": "python-pptx", "n_slides": len(slides),
                "slide_w_in": round(prs.slide_width / 914400, 3),
                "slide_h_in": round(prs.slide_height / 914400, 3), "slides": slides}

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        slide_parts = sorted([n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
                             key=lambda n: int(re.findall(r"\d+", n)[0]))
        slides = []
        for i, part in enumerate(slide_parts, start=1):
            xml = z.read(part).decode("utf-8", "replace")
            shapes = []
            for j, block in enumerate(re.findall(r"<p:sp>.*?</p:sp>", xml, re.S), start=1):
                paras = re.findall(r"<a:p>(.*?)</a:p>", block, re.S)
                text = "\n".join(_unescape("".join(re.findall(r"<a:t>(.*?)</a:t>", p, re.S)))
                                  for p in paras)
                ph = re.search(r'<p:ph[^>]*type="([^"]+)"', block)
                shapes.append({"index": j, "name": f"shape{j}",
                               "placeholder": ph.group(1) if ph else None,
                               "text": text})
            notes_part = f"ppt/notesSlides/notesSlide{i}.xml"
            notes = ""
            if notes_part in names:
                nxml = z.read(notes_part).decode("utf-8", "replace")
                notes = _notes_body_text(nxml)
            slides.append({"index": i, "shapes": shapes, "notes": notes, "layout": None})
        return {"path": str(path), "engine": "xml", "n_slides": len(slides),
                "slides": slides}



def _notes_body_block(xml: str) -> str:
    """The notes placeholder <p:sp> (ph type=body / idx=1), not the slide-number one."""
    for block in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
        if re.search(r'<p:ph[^>]*(type="body"|idx="1")', block):
            return block
    blocks = re.findall(r"<p:sp>.*?</p:sp>", xml, re.S)
    return blocks[0] if blocks else ""


def _notes_body_text(xml: str) -> str:
    block = _notes_body_block(xml)
    paras = re.findall(r"<a:p>(.*?)</a:p>", block, re.S)
    return "\n".join(_unescape("".join(re.findall(r"<a:t>(.*?)</a:t>", p, re.S)))
                      for p in paras).strip()


def _unescape(t: str) -> str:
    return (t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
            .replace("&quot;", '"').replace("&apos;", "'"))


def _escape(t: str) -> str:
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# --------------------------------------------------------------------------- editing

def _merge_text_parts(original: str, edited: str, dst: str):
    """Write dst = original package with only the slide / notes parts replaced.

    python-pptx re-serialises every part when it saves, which changes the bytes of
    the master, the layouts and the theme even when nothing in them changed.  The
    deck the user handed over should keep those parts exactly as they were, so the
    edited package is rebuilt from the original and only the text-bearing parts are
    taken from the python-pptx output.
    """
    text_part = re.compile(r"ppt/(slides/slide\d+\.xml|notesSlides/notesSlide\d+\.xml)$")
    with zipfile.ZipFile(original) as z0, zipfile.ZipFile(edited) as z1:
        names0 = z0.namelist()
        names1 = set(z1.namelist())
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for name in names0:
                blob = z0.read(name)
                if text_part.match(name) and name in names1:
                    blob = z1.read(name)
                zout.writestr(name, blob)
            for name in names1 - set(names0):
                if text_part.match(name):
                    zout.writestr(name, z1.read(name))


def pick_target(dump_slide: dict, target: str) -> dict | None:
    shapes = dump_slide.get("shapes") or []
    if not shapes:
        return None
    if target == "notes":
        return None
    if target.startswith("shape:"):
        n = int(target.split(":", 1)[1])
        return next((s for s in shapes if s["index"] == n), None)
    if target == "title":
        for s in shapes:
            if s.get("placeholder") and "TITLE" in str(s["placeholder"]).upper():
                return s
        for s in shapes:
            if "title" in str(s.get("name") or "").lower():
                return s
        nonempty = [s for s in shapes if (s.get("text") or "").strip()]
        return nonempty[0] if nonempty else shapes[0]
    if target == "body":
        title = pick_target(dump_slide, "title")
        cands = [s for s in shapes if s is not title and s is not None]
        for s in cands:
            if s.get("placeholder") and any(k in str(s["placeholder"]).upper()
                                            for k in ("BODY", "OBJECT", "SUBTITLE")):
                return s
        nonempty = [s for s in cands if (s.get("text") or "").strip()]
        if nonempty:
            return max(nonempty, key=lambda s: len(s.get("text") or ""))
        return cands[0] if cands else None
    return None


def apply_ops(src: str, dst: str, ops: list[dict]) -> tuple[list[dict], list[str]]:
    """Apply text edits to a copy of src and write it to dst.

    Each op: {slide, target, old?, new, note?}.  `old` is required for replace ops
    so the edit is anchored (if the current text does not contain it the op fails
    instead of silently doing nothing).
    """
    report, errors = [], []
    shutil.copyfile(src, dst)

    if have_pptx():
        from pptx import Presentation
        from pptx.util import Pt
        prs = Presentation(dst)
        slides = list(prs.slides)
        for op in ops:
            i = int(op["slide"])
            if not (1 <= i <= len(slides)):
                errors.append(f"slide {i} out of range (deck has {len(slides)})")
                continue
            s = slides[i - 1]
            if op["target"] == "notes":
                tf = s.notes_slide.notes_text_frame
                before = tf.text
                if op.get("old") and op["old"] not in before:
                    errors.append(f"slide {i} notes: anchor text not found: {op['old'][:40]!r}")
                    continue
                tf.text = op["new"] if not op.get("old") else before.replace(op["old"], op["new"])
                report.append({"slide": i, "target": "notes", "before": before[:200],
                               "after": tf.text[:200], "changed": before != tf.text})
                continue
            d = dump_pptx(dst)["slides"][i - 1]
            tgt = pick_target(d, op["target"])
            if tgt is None:
                errors.append(f"slide {i}: no shape for target {op['target']!r}")
                continue
            shape = None
            for sh in s.shapes:
                if sh.has_text_frame and sh.name == tgt["name"]:
                    shape = sh
                    break
            if shape is None:
                errors.append(f"slide {i}: shape {tgt['name']!r} not addressable")
                continue
            before = shape.text_frame.text
            if op.get("old") and op["old"] not in before:
                errors.append(f"slide {i}: anchor text not found in {tgt['name']!r}: "
                              f"{op['old'][:50]!r}")
                continue
            new_text = op["new"] if not op.get("old") else before.replace(op["old"], op["new"])
            _set_textframe_pptx(shape.text_frame, new_text)
            report.append({"slide": i, "target": op["target"], "shape": tgt["name"],
                           "before": before[:200], "after": new_text[:200],
                           "changed": before != new_text})
        tmp = str(dst) + ".tmp.pptx"
        prs.save(tmp)
        _merge_text_parts(src, tmp, dst)
        try:
            Path(tmp).unlink()
        except OSError:
            pass
        return report, errors

    # ---- XML fallback ---------------------------------------------------------
    with zipfile.ZipFile(src) as zin:
        parts = {n: zin.read(n) for n in zin.namelist()}
    slide_parts = sorted([n for n in parts if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
                         key=lambda n: int(re.findall(r"\d+", n)[0]))
    for op in ops:
        i = int(op["slide"])
        if not (1 <= i <= len(slide_parts)):
            errors.append(f"slide {i} out of range")
            continue
        part = slide_parts[i - 1]
        xml = parts[part].decode("utf-8")
        if op["target"] == "notes":
            npart = f"ppt/notesSlides/notesSlide{i}.xml"
            if npart not in parts:
                errors.append(f"slide {i}: no notes part")
                continue
            nxml = parts[npart].decode("utf-8")
            block = _notes_body_block(nxml)
            before = _notes_body_text(nxml)
            new = op["new"] if not op.get("old") else before.replace(op["old"], op["new"])
            rpr_m = re.search(r"<a:rPr[^>]*/>|<a:rPr[^>]*>.*?</a:rPr>", block, re.S)
            rpr = rpr_m.group(0) if rpr_m else ""
            paras = "".join(f'<a:p><a:r>{rpr}<a:t>{_escape(line)}</a:t></a:r></a:p>'
                            for line in new.split("\n"))
            block2 = re.sub(r"<p:txBody>.*</p:txBody>",
                            lambda m: re.sub(r"<a:p>.*</a:p>", paras, m.group(0), flags=re.S),
                            block, flags=re.S)
            parts[npart] = nxml.replace(block, block2).encode("utf-8")
            report.append({"slide": i, "target": "notes", "before": before[:200],
                           "after": new[:200], "changed": before != new})
            continue
        blocks = list(re.finditer(r"<p:sp>.*?</p:sp>", xml, re.S))
        d = dump_pptx(src)["slides"][i - 1] if False else None
        # resolve the target on the current xml
        shapes = []
        for j, b in enumerate(blocks, start=1):
            t = _unescape("".join(re.findall(r"<a:t>(.*?)</a:t>", b.group(0), re.S)))
            ph = re.search(r'<p:ph[^>]*type="([^"]+)"', b.group(0))
            shapes.append({"index": j, "placeholder": ph.group(1) if ph else None, "text": t})
        tgt = pick_target({"shapes": shapes}, op["target"])
        if tgt is None:
            errors.append(f"slide {i}: no shape for target {op['target']!r}")
            continue
        b = blocks[tgt["index"] - 1]
        before = tgt["text"]
        if op.get("old") and op["old"] not in before:
            errors.append(f"slide {i}: anchor not found in shape {tgt['index']}: "
                          f"{op['old'][:50]!r}")
            continue
        new = op["new"] if not op.get("old") else before.replace(op["old"], op["new"])
        block = b.group(0)
        # keep the first run's formatting, replace the paragraph list with one paragraph
        run_open = re.search(r"<a:rPr[^>]*/>|<a:rPr[^>]*>.*?</a:rPr>", block, re.S)
        rpr = run_open.group(0) if run_open else ""
        newpara = (f'<a:p><a:r>{rpr}<a:t>{_escape(new)}</a:t></a:r></a:p>' if rpr
                   else f'<a:p><a:r><a:t>{_escape(new)}</a:t></a:r></a:p>')
        block2 = re.sub(r"<p:txBody>(.*?)</p:txBody>",
                        lambda m: f"<p:txBody>{re.sub(r'<a:p>.*</a:p>', newpara, m.group(1), flags=re.S)}"
                                  f"</p:txBody>", block, flags=re.S)
        xml = xml.replace(block, block2)
        parts[part] = xml.encode("utf-8")
        report.append({"slide": i, "target": op["target"], "shape": f"shape{tgt['index']}",
                       "before": before[:200], "after": new[:200], "changed": before != new})

    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, blob in parts.items():
            zout.writestr(name, blob)
    return report, errors


def _set_textframe_pptx(tf, text: str):
    """Keep the first run's formatting; put the new text into one paragraph."""
    sizes, bold, fonts = [], [], []
    for p in tf.paragraphs:
        for r in p.runs:
            if r.font.size:
                sizes.append(r.font.size)
            bold.append(bool(r.font.bold))
            if r.font.name:
                fonts.append(r.font.name)
    tf.clear()
    lines = text.split("\n")
    for k, line in enumerate(lines):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = line
        if sizes:
            run.font.size = sizes[0]
        if fonts:
            run.font.name = fonts[0]
        if bold:
            run.font.bold = bold[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("-o", "--out", default="")
    args = ap.parse_args(argv)
    d = dump_pptx(args.deck)
    if args.out:
        Path(args.out).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"engine": d["engine"], "n_slides": d["n_slides"],
                      "out": args.out or None}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
