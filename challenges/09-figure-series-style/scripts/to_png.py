#!/usr/bin/env python3
"""to_png.py — rasterise an SVG into the PNG preview that ships beside it.

    python3 scripts/to_png.py fig1.svg -o fig1.png [--scale 2]

Tries the converters that keep vector fidelity, in this order:
cairosvg -> rsvg-convert -> inkscape -> ImageMagick convert.
The engine actually used is printed and must be recorded in result.json: a preview
made by ImageMagick's internal renderer can differ in arrowheads and rounded corners,
so "the PNG looks right" is not a claim the tool makes on its own.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def png_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def rasterise(svg: str | Path, png: str | Path, scale: float = 2.0) -> dict:
    svg, png = Path(svg), Path(png)
    png.parent.mkdir(parents=True, exist_ok=True)
    attempts = []

    try:
        import cairosvg
        cairosvg.svg2png(url=str(svg), write_to=str(png), scale=scale)
        if png.exists() and png.stat().st_size > 0:
            return {"status": "ok", "engine": "cairosvg", "scale": scale,
                    "size": png_size(png), "bytes": png.stat().st_size, "attempts": attempts}
    except Exception as e:  # noqa: BLE001
        attempts.append(f"cairosvg: {type(e).__name__}")

    for cmd, name in (
        (["rsvg-convert", "-z", str(scale), "-o"], "rsvg-convert"),
        (["inkscape", "--export-type=png", f"--export-dpi={96*scale}", "-o"], "inkscape"),
    ):
        exe = shutil.which(cmd[0])
        if not exe:
            attempts.append(f"{name}: not installed")
            continue
        try:
            subprocess.run(cmd[:-1] + [cmd[-1], str(png), str(svg)], check=True,
                           capture_output=True, timeout=180)
            if png.exists() and png.stat().st_size > 0:
                return {"status": "ok", "engine": name, "scale": scale,
                        "size": png_size(png), "bytes": png.stat().st_size,
                        "attempts": attempts}
        except Exception as e:  # noqa: BLE001
            attempts.append(f"{name}: {type(e).__name__}")

    exe = shutil.which("convert") or shutil.which("magick")
    if exe:
        try:
            dpi = int(96 * scale)
            subprocess.run([exe, "-density", str(dpi), str(svg), str(png)],
                           check=True, capture_output=True, timeout=180)
            if png.exists() and png.stat().st_size > 0:
                return {"status": "ok", "engine": "imagemagick", "scale": scale,
                        "size": png_size(png), "bytes": png.stat().st_size,
                        "approximate": True, "attempts": attempts}
        except Exception as e:  # noqa: BLE001
            attempts.append(f"imagemagick: {type(e).__name__}")
    else:
        attempts.append("imagemagick: not installed")

    return {"status": "failed", "reason": "no SVG rasteriser produced a PNG",
            "attempts": attempts}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("svg")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--scale", type=float, default=2.0)
    args = ap.parse_args(argv)
    out = args.out or str(Path(args.svg).with_suffix(".png"))
    res = rasterise(args.svg, out, args.scale)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["status"] == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
