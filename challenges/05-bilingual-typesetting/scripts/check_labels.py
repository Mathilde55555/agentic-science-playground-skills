#!/usr/bin/env python3
"""check_labels.py — compare the text actually rendered in the output figure
with the text the case requires, and report per-label pass/fail.

    python3 scripts/check_labels.py --plan /app/work/label_plan/plan.json \
            --observed /app/work/observed_text.json -o /app/output/label_check.json

`--observed` is what the agent read back from the generated image (by vision or
OCR): either {"L1": "text", "L2": "text"} or {"labels": [{"id": "L1", "text": "..."}]}
or a plain list of strings in reading order (then labels are matched by similarity).

Normalisation used for the comparison (and only for the comparison):
  NFKC, collapse whitespace, micro sign µ vs Greek μ, full-width punctuation,
  en/em dash vs hyphen, non-breaking space.
Case sensitivity is kept (mg/L != MG/L) unless --ignore-case is given.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path


def normalize(text: str, ignore_case: bool = False) -> str:
    t = unicodedata.normalize("NFKC", str(text or ""))
    t = t.replace("\u00b5", "μ").replace("\u2212", "-").replace("–", "-").replace("—", "-")
    t = t.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    t = re.sub(r"\s+", " ", t).strip()
    if ignore_case:
        t = t.lower()
    return t


def load_observed(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "labels" in data and isinstance(data["labels"], list):
        out = {}
        for i, item in enumerate(data["labels"], start=1):
            if isinstance(item, dict):
                out[str(item.get("id") or f"L{i}")] = item.get("text") or item.get("new") or ""
            else:
                out[f"L{i}"] = str(item)
        return out
    if isinstance(data, list):
        return {f"__ordinal_{i}": str(t) for i, t in enumerate(data, start=1)}
    return {str(k): str(v) for k, v in data.items()}


def expected_text(lab: dict, language: str) -> str:
    """The primary expected string (shown in the report)."""
    cands = candidates(lab, language)
    return cands[0] if cands else ""


def candidates(lab: dict, language: str) -> list[str]:
    """All acceptable renderings of one label.

    zh-en: the Chinese line, the English line, or the two-line block.  Symbol-only
    labels (zh and en identical apart from punctuation) legitimately appear as one
    line, so all three forms are accepted.
    """
    zh, en = lab.get("zh") or "", lab.get("en") or ""
    new = lab.get("new") or en or zh
    if language == "zh-en":
        # a label may be rendered as the two-line block, or as one line when the
        # Chinese and English text coincide (symbol-only labels)
        cands = [f"{zh}\n{en}".strip()]
        for c in (zh, en, new):
            if c:
                cands.append(c)
    elif language == "zh":
        cands = [zh or new]
    else:
        cands = [en or new]
    out, seen = [], set()
    for c in cands:
        key = re.sub(r"\s+", "", normalize(c)).lower()
        if key and key not in seen:
            seen.add(key)
            out.append(c)
    return out


def compare(expected: str, observed: str, ignore_case=False) -> dict:
    e, o = normalize(expected, ignore_case), normalize(observed, ignore_case)
    if e == o:
        return {"match": True, "similarity": 1.0}
    ratio = round(difflib.SequenceMatcher(None, e, o).ratio(), 3)
    first = next((i for i, (a, b) in enumerate(zip(e, o)) if a != b), min(len(e), len(o)))
    return {"match": False, "similarity": ratio, "first_diff_at": first,
            "expected_char": e[first:first + 1], "observed_char": o[first:first + 1],
            "diff": list(difflib.ndiff([e], [o]))[:4]}


def language_ok(text: str, language: str) -> bool:
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", text))
    if language == "en":
        return not has_cjk
    if language == "zh":
        return has_cjk
    return has_cjk and bool(re.search(r"[A-Za-z]", text))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--observed", required=True)
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--ignore-case", action="store_true")
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    language = plan.get("language") or "en"
    labels = plan.get("labels") or []
    observed = load_observed(Path(args.observed))

    ordinal = [k for k in observed if k.startswith("__ordinal_")]
    results, failures = [], []
    for lab in labels:
        exp = expected_text(lab, language)
        if lab["id"] in observed:
            obs = observed.pop(lab["id"])
        elif ordinal:
            best = max(ordinal, key=lambda k: difflib.SequenceMatcher(
                None, normalize(exp, args.ignore_case), normalize(observed[k], args.ignore_case)).ratio())
            obs = observed.pop(best)
            ordinal.remove(best)
        else:
            obs = None
        if obs is None:
            results.append({"id": lab["id"], "expected": exp, "observed": None,
                            "match": False, "reason": "label not found in the output image"})
            failures.append(lab["id"])
            continue
        cands = candidates(lab, language)
        cmp_ = max((compare(c, obs, args.ignore_case) | {"expected": c} for c in cands),
                   key=lambda r: (r["match"], r.get("similarity", 0)))
        lang_ok = language_ok(obs, language)
        if language == "zh-en":
            tight = lambda t: re.sub(r"\s+", "", normalize(t))  # noqa: E731
            neutral = tight(lab.get("zh") or "") == tight(lab.get("en") or "")
            lang_ok = bool(re.search(r"[\u4e00-\u9fff]", obs)) or neutral
        row = {"id": lab["id"], "expected": exp, "observed": obs, **cmp_,
               "language_ok": lang_ok}
        if not cmp_["match"] or not lang_ok:
            failures.append(lab["id"])
        results.append(row)

    extra = [{"id": k, "text": v} for k, v in observed.items() if not k.startswith("__ordinal_")]
    n_ok = sum(1 for r in results if r.get("match") and r.get("language_ok", True))
    report = {
        "language": language,
        "n_labels": len(labels),
        "n_ok": n_ok,
        "n_failed": len(results) - n_ok,
        "failed_ids": failures,
        "all_ok": len(failures) == 0 and not extra,
        "extra_labels": extra,
        "results": results,
        "next_action": ("done" if len(failures) == 0 and not extra else
                        "re-generate with a repair prompt limited to the failed labels"),
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({k: report[k] for k in
                      ("language", "n_labels", "n_ok", "n_failed", "failed_ids",
                       "all_ok", "next_action")}, ensure_ascii=False))
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
