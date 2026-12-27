#!/usr/bin/env python3
"""deck_edit.py — edit an existing deck by instruction and keep every version.

    # 1. register the starting deck as v1 and apply one round of edits as v2
    python3 scripts/deck_edit.py --work /app/work --deck /app/work/deck.pptx \
            --edits /app/work/edits_v2.json --version v2 --reason "compress for 10 min"

    # 2. see what changed between two versions (per slide)
    python3 scripts/deck_edit.py --work /app/work --diff v1 v3

    # 3. go back to an earlier version (the previous state is kept as a new version,
    #    so nothing is ever lost)
    python3 scripts/deck_edit.py --work /app/work --rollback v1 --deck /app/output/deck.pptx

edits_v2.json
    {"ops": [
       {"slide": 3, "target": "title", "old": "the old title", "new": "the shorter title"},
       {"slide": 4, "target": "body",  "old": "long bullet", "new": "short bullet"},
       {"slide": 6, "target": "notes", "new": "rewritten speaker note"}
     ]}

Every op is anchored: `old` must be present in the target, otherwise the op is
recorded as an error and the deck is not silently "edited".  All versions live in
<work>/versions/ with a sha256 and the reason for the change in versions.json.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_io  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def load_log(work: Path) -> dict:
    p = work / "versions.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"versions": [], "active": None}


def save_log(work: Path, log: dict):
    (work / "versions.json").write_text(json.dumps(log, ensure_ascii=False, indent=2),
                                        encoding="utf-8")


def register(work: Path, log: dict, version: str, file: Path, reason: str,
             report=None, errors=None, ops=None, **extra) -> dict:
    vdir = work / "versions"
    vdir.mkdir(parents=True, exist_ok=True)
    target = vdir / f"{version}.pptx"
    shutil.copyfile(file, target)
    entry = {"version": version, "file": str(target), "sha256": sha(target),
             "bytes": target.stat().st_size,
             "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "reason": reason, "n_ops": len(ops or []), "n_changed": sum(
                 1 for r in (report or []) if r.get("changed")),
             "ops": ops or [], "report": report or [], "errors": errors or []}
    entry.update(extra)
    log["versions"] = [v for v in log["versions"] if v["version"] != version] + [entry]
    log["active"] = version
    return entry


def slide_texts(path: str) -> list[dict]:
    d = deck_io.dump_pptx(path)
    out = []
    for s in d["slides"]:
        t = deck_io.pick_target(s, "title")
        title_text = (t or {}).get("text", "")
        out.append({"index": s["index"], "title": title_text,
                    "body": "\n".join(sh["text"] for sh in s["shapes"] if sh is not t),
                    "notes": s.get("notes") or ""})
    return out


def diff_versions(path_a: str, path_b: str) -> list[dict]:
    a, b = slide_texts(path_a), slide_texts(path_b)
    n = max(len(a), len(b))
    out = []
    for i in range(n):
        sa = a[i] if i < len(a) else {"title": "", "body": "", "notes": ""}
        sb = b[i] if i < len(b) else {"title": "", "body": "", "notes": ""}
        rec = {"slide": i + 1, "changed": False, "fields": {}}
        for f in ("title", "body", "notes"):
            if sa.get(f, "") != sb.get(f, ""):
                rec["changed"] = True
                rec["fields"][f] = {
                    "before": sa.get(f, ""),
                    "after": sb.get(f, ""),
                    "chars_before": len(sa.get(f, "")),
                    "chars_after": len(sb.get(f, "")),
                }
        if rec["changed"]:
            out.append(rec)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--deck", default="", help="the deck to edit (registers it as v1 if new)")
    ap.add_argument("--edits", default="")
    ap.add_argument("--version", default="")
    ap.add_argument("--reason", default="")
    ap.add_argument("--diff", nargs=2, default=None, metavar=("V_A", "V_B"))
    ap.add_argument("--rollback", default="")
    ap.add_argument("--register", action="store_true",
                    help="record the given deck as the first version without editing it")
    ap.add_argument("--out", default="", help="where the new deck file should be written")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    log = load_log(work)

    if args.diff:
        va, vb = args.diff
        pa, pb = work / "versions" / f"{va}.pptx", work / "versions" / f"{vb}.pptx"
        for p in (pa, pb):
            if not p.exists():
                print(json.dumps({"status": "failed", "reason": f"version file missing: {p}"}))
                return 2
        d = diff_versions(str(pa), str(pb))
        print(json.dumps({"from": va, "to": vb, "n_changed_slides": len(d),
                          "changed_slides": [x["slide"] for x in d]}, ensure_ascii=False))
        if args.pretty:
            for rec in d:
                print(f"--- slide {rec['slide']} ---")
                for f, v in rec["fields"].items():
                    print(f"  [{f}] {v['chars_before']} -> {v['chars_after']} chars")
                    print("   - " + v["before"][:160].replace("\n", " / "))
                    print("   + " + v["after"][:160].replace("\n", " / "))
        return 0

    if args.rollback:
        target = work / "versions" / f"{args.rollback}.pptx"
        if not target.exists():
            print(json.dumps({"status": "failed", "reason": f"no such version: {args.rollback}"}))
            return 2
        dest = Path(args.deck or (work / "deck.pptx"))
        shutil.copyfile(target, dest)
        newver = f"r{len(log['versions']) + 1}"
        register(work, log, newver, dest, f"rollback to {args.rollback}", rolled_back_to=args.rollback)
        save_log(work, log)
        print(json.dumps({"status": "rolled_back", "to": args.rollback, "deck": str(dest),
                          "registered_as": newver}, ensure_ascii=False))
        return 0

    if args.register and not args.edits:
        deck = Path(args.deck or (work / "deck.pptx"))
        if not deck.exists():
            print(json.dumps({"status": "failed", "reason": f"deck not found: {deck}"}))
            return 2
        version = args.version or f"v{len(log['versions']) + 1}"
        entry = register(work, log, version, deck, args.reason or "registered")
        save_log(work, log)
        print(json.dumps({"status": "registered", "version": version, "sha256": entry["sha256"],
                          "file": entry["file"]}, ensure_ascii=False))
        return 0

    if not args.edits:
        print(json.dumps({"status": "failed", "reason": "give --edits, --diff, --register or --rollback"}))
        return 2

    deck = Path(args.deck or (work / "deck.pptx"))
    if not deck.exists():
        print(json.dumps({"status": "failed", "reason": f"deck not found: {deck}"}))
        return 2
    if not any(v["sha256"] == sha(deck) for v in log["versions"]):
        register(work, log, "v1", deck, "starting deck")
        save_log(work, log)
    log = load_log(work)

    spec = json.loads(Path(args.edits).read_text(encoding="utf-8"))
    ops = spec.get("ops") or []
    version = args.version or f"v{len(log['versions']) + 1}"
    out = Path(args.out) if args.out else (work / f"deck_{version}.pptx")
    report, errors = deck_io.apply_ops(str(deck), str(out), ops)
    entry = register(work, log, version, out, args.reason or spec.get("reason") or "",
                     report=report, errors=errors, ops=ops)
    save_log(work, log)
    changed = [r["slide"] for r in report if r.get("changed")]
    print(json.dumps({"status": "ok" if not errors else "partial", "version": version,
                      "file": str(out), "n_ops": len(ops), "n_changed": len(changed),
                      "changed_slides": sorted(set(changed)), "errors": errors},
                     ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
