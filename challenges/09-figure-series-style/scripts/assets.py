#!/usr/bin/env python3
"""assets.py — the shared asset library ("素材库") for the whole series.

    python3 scripts/assets.py --list
    python3 scripts/assets.py --pick "层析柱"
    python3 scripts/assets.py --register case_asset.svg --name filter-unit --role stage

Every asset is one file used by every figure: a line icon on a 100x100 grid whose
colour comes from the style's palette (`currentColor` is substituted at render time),
or — when a case hands over a bitmap — that bitmap placed in the same fixed frame.
Registering a provided asset copies it into the library and records where it came
from, so the asset->figure mapping can be replayed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DIR = HERE.parent / "assets"


def index_path(assets_dir: Path) -> Path:
    return Path(assets_dir) / "index.json"


def load_index(assets_dir: str | Path = DEFAULT_DIR) -> dict:
    p = index_path(Path(assets_dir))
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def save_index(assets_dir: str | Path, index: dict) -> None:
    index_path(Path(assets_dir)).write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def _inner(svg_text: str) -> str:
    m = re.search(r"<svg[^>]*>(.*)</svg>", svg_text, re.S)
    body = m.group(1) if m else svg_text
    body = re.sub(r"<title>.*?</title>", "", body, flags=re.S)
    body = re.sub(r"<desc>.*?</desc>", "", body, flags=re.S)
    return body.strip()


def get_asset(assets_dir: str | Path, name: str) -> dict:
    """Return {'name','kind','inner'|'file','title'} for an asset id."""
    d = Path(assets_dir)
    idx = load_index(d)
    entry = idx.get(name)
    if entry is None:
        for alt in (f"icons/{name}.svg", f"provided/{name}.svg"):
            if (d / alt).exists():
                entry = {"file": alt, "title": name}
                break
    if entry is None:
        raise KeyError(f"asset not found in library: {name!r}")
    f = d / entry["file"]
    if not f.exists():
        raise FileNotFoundError(f"asset file missing: {f}")
    if f.suffix.lower() == ".svg":
        return {"name": name, "kind": "line", "inner": _inner(f.read_text(encoding="utf-8")),
                "title": entry.get("title", name), "file": str(f),
                "source": entry.get("source", "built-in")}
    return {"name": name, "kind": "raster", "file": str(f),
            "title": entry.get("title", name), "source": entry.get("source", "provided")}


def pick(assets_dir: str | Path, text: str) -> tuple[str, float]:
    """Best asset for a free-text description; score is keyword overlap."""
    idx = load_index(assets_dir)
    text_l = str(text).lower()
    best, score = None, 0.0
    for name, e in idx.items():
        hits = sum(1 for k in ([name, e.get("title", "")] + e.get("keywords", []))
                   if k and str(k).lower() in text_l)
        if hits > score:
            best, score = name, float(hits)
    return (best or ""), score


def register(assets_dir: str | Path, src: str | Path, name: str = "", role: str = "",
             title: str = "", keywords: str = "") -> dict:
    """Copy a provided asset into the library and add it to the index."""
    d = Path(assets_dir)
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(f"asset source not found: {src}")
    name = name or re.sub(r"[^a-z0-9_]+", "_", src.stem.lower())
    if src.suffix.lower() == ".svg":
        out = d / "provided" / f"{name}.svg"
        out.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(encoding="utf-8")
        # normalise the supplied artwork onto the series palette: anything that was
        # black/currentColor becomes currentColor so the style file decides the colour
        text = re.sub(r'(fill|stroke)="(#000000|#000|black|#111111|#222222)"',
                      r'\1="currentColor"', text, flags=re.I)
        out.write_text(text, encoding="utf-8")
        kind = "line"
    else:
        out = d / "provided" / f"{name}{src.suffix.lower()}"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
        kind = "raster"
    idx = load_index(d)
    idx[name] = {"file": str(out.relative_to(d)), "title": title or name,
                 "use": "provided asset", "keywords": [k for k in re.split(r"[,，\s]+", keywords) if k],
                 "style": "supplied", "kind": kind, "source": f"provided:{src.name}"}
    save_index(d, idx)
    return {"name": name, "kind": kind, "file": str(out)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--assets-dir", default=str(DEFAULT_DIR))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--pick", default="")
    ap.add_argument("--register", default="")
    ap.add_argument("--name", default="")
    ap.add_argument("--role", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--keywords", default="")
    args = ap.parse_args(argv)
    if args.list:
        idx = load_index(args.assets_dir)
        print(json.dumps({k: {"title": v["title"], "use": v.get("use", "")}
                          for k, v in idx.items()}, ensure_ascii=False, indent=2))
        return 0
    if args.pick:
        name, score = pick(args.assets_dir, args.pick)
        print(json.dumps({"query": args.pick, "asset": name, "score": score,
                          "status": "ok" if name else "no_match"}, ensure_ascii=False))
        return 0 if name else 1
    if args.register:
        r = register(args.assets_dir, args.register, args.name, args.role,
                     args.title, args.keywords)
        print(json.dumps(r, ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
