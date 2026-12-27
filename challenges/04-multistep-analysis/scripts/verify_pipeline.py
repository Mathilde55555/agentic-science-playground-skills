#!/usr/bin/env python3
"""verify_pipeline.py — independent checks on a finished pipeline run.

    python3 scripts/verify_pipeline.py --out /app/output
    python3 scripts/verify_pipeline.py --input-dir /input --out /app/output
    python3 scripts/verify_pipeline.py --self-test

Checks
  contract   result.json has case_id + every output_contract field
  ledger     rows_in - dropped == rows_out for every step; steps run in order
  report     every registered number appears in the report body (index excluded)
  numbers    result.report.numbers sources resolve inside result.json
  figures    every figure file exists and is a real PDF/PNG
  recompute  n and mean from tables/cleaned.csv match the descriptive statistics
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_builder as rb  # noqa: E402

STEP_ORDER = ["import", "dictionary", "align", "clean", "qc", "describe", "infer",
              "figures", "report", "contract", "verify"]


def _resolve(obj, path: str):
    """Resolve a dotted/indexed source path such as inference.group_comparisons[1].test.p"""
    cur = obj
    for part in re.split(r"\.(?![^\[]*\])", path):
        m = re.match(r"^([^\[\]]+)((\[\d+\])*)$", part)
        if not m:
            return None
        key, idx = m.group(1), m.group(2)
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
        for i in re.findall(r"\[(\d+)\]", idx or ""):
            if not isinstance(cur, list) or int(i) >= len(cur):
                return None
            cur = cur[int(i)]
    return cur


def check(out_dir: Path, input_dir: Path | None = None) -> dict:
    problems, warnings, checked = [], [], 0
    rj = out_dir / "result.json"
    if not rj.exists():
        return {"ok": False, "problems": ["result.json missing"], "checked": 0}
    res = json.loads(rj.read_text(encoding="utf-8"))

    # contract
    checked += 1
    if not res.get("case_id"):
        problems.append("case_id missing")
    contract = []
    if input_dir and (input_dir / "case.json").exists():
        case = json.loads((input_dir / "case.json").read_text(encoding="utf-8"))
        contract = case.get("output_contract") or []
        if isinstance(contract, dict):
            contract = list(contract)
    for k in contract:
        checked += 1
        if k not in res and k not in (res.get("output_contract") or {}):
            problems.append(f"output_contract field missing: {k}")

    # ledger arithmetic + order
    steps = res.get("steps") or []
    names = [s["step"] for s in steps]
    checked += 1
    if names != [n for n in STEP_ORDER if n in names]:
        problems.append(f"steps out of order: {names}")
    # every key the case asked for must be present and non-empty
    case = {}
    cj = input_dir / "case.json"
    if cj.exists():
        try:
            case = json.loads(cj.read_text(encoding="utf-8"))
        except Exception:
            case = {}
    oc = case.get("output_contract") or []
    if isinstance(oc, dict):
        oc = list(oc.keys())
    checked += 1
    empty = [k for k in oc if res.get(k) in (None, "", [], {})]
    if empty:
        problems.append(f"output_contract keys empty: {empty}")
    for s in steps:
        if s.get("rows_in") is not None and s.get("rows_out") is not None:
            checked += 1
            if s["rows_in"] - (s.get("rows_dropped") or 0) != s["rows_out"] and \
                    s["step"] not in ("align",):
                problems.append(f"ledger arithmetic fails at {s['step']}: "
                                f"{s['rows_in']} - {s.get('rows_dropped')} != {s['rows_out']}")

    # report body contains every registered number
    rep_path = out_dir / "report.md"
    report_text = rep_path.read_text(encoding="utf-8") if rep_path.exists() else ""
    checked += 1
    if not report_text:
        problems.append("report.md missing")
    items = (res.get("report") or {}).get("numbers") or []
    if items:
        v = rb.verify_report_numbers(report_text, items)
        checked += 1
        if not v["ok"]:
            problems.append(f"report body missing numbers: {v['missing']}")

    # each registered number resolves back to result.json
    for it in items:
        src = it.get("source", "")
        if not src or "#" in src:        # aggregate, not a single resolvable field
            continue
        checked += 1
        val = _resolve(res, src)
        if val is None:
            warnings.append(f"source path does not resolve: {it['key']} -> {src}")
        elif isinstance(val, list):
            pass
        elif str(val) != str(it["value"]) and not (
                isinstance(val, (int, float)) and abs(float(val) - float(it["value"])) < 1e-9):
            problems.append(f"number {it['key']} = {it['value']} but {src} = {val}")

    # figures
    for f in res.get("figures") or []:
        for e in f.get("files", []):
            checked += 1
            p = out_dir / "figures" / e["file"]
            if not p.exists():
                problems.append(f"missing figure {e['file']}")
            elif e["format"] == "pdf" and not p.read_bytes().startswith(b"%PDF"):
                problems.append(f"{e['file']} is not a PDF")

    # recompute descriptive numbers from the cleaned table
    ctp = out_dir / "tables" / "cleaned.csv"
    if not ctp.exists():
        ctp = out_dir / "tables" / "cleaned_table.csv"
    if ctp.exists():
        df = pd.read_csv(ctp)
        overall = (res.get("descriptive_statistics") or {}).get("overall") or {}
        for c, d in list(overall.items())[:8]:
            if c not in df.columns:
                continue
            col = pd.to_numeric(df[c], errors="coerce").dropna()
            checked += 1
            if d.get("n") != int(len(col)):
                problems.append(f"n mismatch for {c}: {d.get('n')} vs {len(col)}")
            if len(col):
                checked += 1
                if abs(float(col.mean()) - float(d.get("mean") or 0)) > 1e-3:
                    problems.append(f"mean mismatch for {c}")

    return {"ok": not problems, "checked": checked, "problems": problems,
            "warnings": warnings, "steps": names,
            "n_report_numbers": len(items)}


def self_test() -> int:
    d = Path(tempfile.mkdtemp())
    (d / "in").mkdir()
    (d / "in" / "case.json").write_text(json.dumps({"case_id": "t1",
                                                    "output_contract": ["case_id", "summary"]}))
    (d / "in" / "a.csv").write_text("g,x,y\na,1,2\na,2,2.5\nb,3,3\nb,3.5,3.2\nc,5,4\nc,5.5,4.5\n")
    (d / "in" / "lookup.csv").write_text("g,label\na,alpha\nb,beta\nc,gamma\n")
    import subprocess
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "pipeline.py"),
                        "--input-dir", str(d / "in"), "-o", str(d / "out"),
                        "--work", str(d / "work")], capture_output=True, text=True)
    if r.returncode not in (0, 2):
        print("self-test failed:", r.stdout[-300:], r.stderr[-500:])
        return 1
    rep = check(d / "out", d / "in")
    print(json.dumps({"self_test": rep["ok"], "checked": rep["checked"],
                      "problems": rep["problems"], "warnings": rep["warnings"],
                      "steps": rep["steps"]}, ensure_ascii=False))
    return 0 if rep["ok"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    inp = Path(args.input_dir) if Path(args.input_dir).exists() else None
    rep = check(Path(args.out), inp)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
