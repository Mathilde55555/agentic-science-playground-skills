#!/usr/bin/env python3
"""verify_numbers.py — every number on a slide must come from the paper.

    python3 scripts/verify_numbers.py --paper /app/work/paper_text.json \
            --outline /app/work/outline.json -o /app/output/number_check.json

For each slide it takes every numeric token (with its unit) from the claim and the
bullets and looks for it in the paper:

    verified       the same token (ignoring spacing / × vs x) occurs in the paper text
    rounded        the slide shows a rounded version of a paper number (0.8234 -> 0.82);
                   flagged as rounded so the rounding is a decision, not an accident
    unverified     no such number in the paper — this is the failure mode where a
                   value is remembered wrong or invented; it must be fixed or moved
                   out of the slide

It also checks figure/table mentions inside slide text against the paper index.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_paper import NUM_RE, norm_id  # noqa: E402


def canon(tok: str) -> str:
    t = str(tok)
    t = t.replace("−", "-").replace("–", "-").replace("μ", "u").replace("µ", "u")
    t = t.replace("×", "x").replace(" ", "").lower().rstrip(",.")
    return t


def plain_number(tok: str) -> float | None:
    m = re.match(r"[-+]?\d+(?:[.,]\d+)?", str(tok).replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def decimals(tok: str) -> int:
    m = re.search(r"\.(\d+)", str(tok))
    return len(m.group(1)) if m else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--outline", required=True)
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--allow-rounded", action="store_true", default=True)
    args = ap.parse_args(argv)

    paper = json.loads(Path(args.paper).read_text(encoding="utf-8"))
    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    paper_text = "\n".join(p["text"] for p in paper.get("pages", []))
    paper_canon = canon(paper_text)
    paper_nums = []
    for n in paper.get("numbers", []):
        v = plain_number(n["value"])
        if v is not None:
            paper_nums.append({"raw": n["value"], "canon": canon(n["value"]), "value": v,
                               "dec": decimals(n["value"]), "page": n.get("page")})
    known_ids = {f["id"] for f in paper.get("figures", []) + paper.get("tables", [])}

    slides_report, n_ok, n_round, n_bad = [], 0, 0, 0
    for i, s in enumerate(outline.get("slides", []), start=1):
        sid = s.get("id") or f"S{i}"
        text = " ".join([s.get("claim") or ""] + [str(b) for b in s.get("bullets") or []])
        rows = []
        for m in NUM_RE.finditer(text):
            tok = m.group(0).strip()
            if not re.search(r"\d", tok):
                continue
            c = canon(tok)
            if c in paper_canon:
                status = "verified"
                n_ok += 1
            else:
                v, d = plain_number(tok), decimals(tok)
                hit = None
                if v is not None and args.allow_rounded:
                    for pn in paper_nums:
                        if pn["value"] is not None and abs(pn["value"] - v) <= 0.5 * 10 ** (-d) + 1e-12 \
                                and pn["value"] != v:
                            hit = pn
                            break
                if hit:
                    status = "rounded"
                    n_round += 1
                else:
                    status = "unverified"
                    n_bad += 1
                rows.append({"token": tok, "status": status,
                             "paper_match": (hit or {}).get("raw"),
                             "paper_page": (hit or {}).get("page")})
        refs = [{"ref": m.group(1), "norm": norm_id(m.group(1)),
                 "exists": norm_id(m.group(1)) in known_ids}
                for m in re.finditer(r"\b(Fig(?:ure)?\.?\s*\d+[a-zA-Z]?|Table\s*\d+[a-zA-Z]?)", text)]
        bad_refs = [r for r in refs if not r["exists"]]
        slides_report.append({"slide": sid, "numbers": rows,
                              "n_verified": sum(1 for r in rows if r["status"] == "verified"),
                              "n_rounded": sum(1 for r in rows if r["status"] == "rounded"),
                              "n_unverified": sum(1 for r in rows if r["status"] == "unverified"),
                              "figure_refs": refs, "bad_refs": bad_refs})

    report = {"n_slides": len(slides_report), "n_verified": n_ok, "n_rounded": n_round,
              "n_unverified": n_bad,
              "bad_refs_total": sum(len(s["bad_refs"]) for s in slides_report),
              "ok": n_bad == 0 and all(not s["bad_refs"] for s in slides_report),
              "slides": slides_report}
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("ok", "n_verified", "n_rounded", "n_unverified",
                                             "bad_refs_total")}, ensure_ascii=False))
    for s in slides_report:
        for r in s["numbers"]:
            if r["status"] == "unverified":
                print(f"  UNVERIFIED {s['slide']}: {r['token']!r} not found in the paper")
        for r in s["bad_refs"]:
            print(f"  BAD REF {s['slide']}: {r['ref']} does not exist in the paper")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
