#!/usr/bin/env python3
"""make_demo_template.py — build a small .pptx template for the demo.

A .pptx is a binary file and cannot be shipped inside the skill package, so the demo
template is generated on the spot: the built-in python-pptx template (masters, 11
layouts, theme fonts and theme colours) resized to 16:9.

    python3 examples/make_demo_template.py /tmp/template.pptx
"""
from __future__ import annotations

import sys

from pptx import Presentation
from pptx.util import Inches


def main(out: str = "/tmp/template.pptx") -> int:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.save(out)
    print(f"template written: {out} ({len(prs.slide_layouts)} layouts)")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
