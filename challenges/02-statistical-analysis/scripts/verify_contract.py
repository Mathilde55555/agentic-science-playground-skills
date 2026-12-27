#!/usr/bin/env python3
"""verify_contract.py — independent check that result.json matches the case contract
and that the reported numbers can be recomputed from the cleaned table.

Usage:
    python3 scripts/verify_contract.py --input-dir /input --out /app/output
    python3 scripts/verify_contract.py --self-test

Exit code 0 when ok, 1 when problems are found.  Prints a JSON report.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

REQUIRED_ALWAYS = ["case_id", "status"]


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def check(input_dir: Path, out_dir: Path) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    checked = 0

    case = {}
    cj = input_dir / "case.json"
    if cj.exists():
        case = json.loads(cj.read_text(encoding="utf-8"))
    contract = case.get("output_contract") or []
    if isinstance(contract, dict):
        contract = list(contract.keys())

    rj = out_dir / "result.json"
    if not rj.exists():
        return {"ok": False, "problems": ["result.json missing"], "checked": 0}
    res = json.loads(rj.read_text(encoding="utf-8"))

    for k in REQUIRED_ALWAYS:
        checked += 1
        if k not in res:
            problems.append(f"missing top-level field: {k}")
    if case.get("case_id") and res.get("case_id") != case.get("case_id"):
        problems.append(f"case_id mismatch: {res.get('case_id')} != {case.get('case_id')}")
    checked += 1

    for k in contract:
        checked += 1
        if k not in res and k not in (res.get("output_contract") or {}):
            problems.append(f"output_contract field missing: {k}")

    for f in ("selfcheck.json", "tables/cleaned_table.csv", "tables/descriptive.csv",
              "plan.json", "run.log"):
        checked += 1
        if not (out_dir / f).exists():
            problems.append(f"missing artifact: {f}")

    # recompute descriptive numbers from the cleaned table
    ctp = out_dir / "tables" / "cleaned_table.csv"
    if ctp.exists() and isinstance(res.get("descriptive_statistics"), dict):
        rows = list(csv.DictReader(ctp.open(encoding="utf-8")))
        overall = res["descriptive_statistics"].get("overall", {})
        for col, d in overall.items():
            vals = []
            for row in rows:
                v = row.get(col)
                n = _num(v)
                if n is not None and not math.isnan(n):
                    vals.append(n)
            checked += 1
            if d.get("n") != len(vals):
                problems.append(f"n mismatch for {col}: report {d.get('n')} vs table {len(vals)}")
            if vals:
                m = sum(vals) / len(vals)
                checked += 1
                if abs(m - (d.get("mean") or 0)) > 1e-3:
                    problems.append(f"mean mismatch for {col}: report {d.get('mean')} vs {m:.6f}")

    # selfcheck file agreement
    sc = out_dir / "selfcheck.json"
    if sc.exists():
        s = json.loads(sc.read_text(encoding="utf-8"))
        checked += 1
        if s.get("result") not in ("PASS", "WARN"):
            problems.append("selfcheck.json has no result")

    # figures listed must exist (new shape: files[]; old shape: file)
    for fig in res.get("figures", []):
        entries = fig.get("files") or ([{"file": fig["file"]}] if fig.get("file") else [])
        for e in entries:
            checked += 1
            pth = out_dir / "figures" / e["file"] if not str(e["file"]).startswith("figures/") \
                else out_dir / e["file"]
            if not pth.exists():
                problems.append(f"figure listed but missing: {e['file']}")
        checked += 1
        if not fig.get("why"):
            problems.append(f"figure {fig.get('id')} has no chart-choice rationale")
        cap = fig.get("caption") or ""
        checked += 1
        if "n=" not in cap:
            problems.append(f"figure {fig.get('id')} caption has no sample size")

    for key in ("assumption_checks", "methods", "data_dictionary", "dictionary_check",
                "paired_detection", "consistency_ci_vs_test", "effect_size_caliber"):
        checked += 1
        if key not in res:
            problems.append(f"missing section: {key}")

    # ---- v2 blocks -------------------------------------------------------
    dd = res.get("data_dictionary") or {}
    if dd.get("available"):
        checked += 1
        n_cols = (res.get("input") or {}).get("n_columns")
        if dd.get("n_documented", 0) + dd.get("n_undocumented", 0) != n_cols:
            problems.append("data_dictionary coverage does not add up: "
                            f"{dd.get('n_documented')} + {dd.get('n_undocumented')} != {n_cols}")
        checked += 1
        if not dd.get("source"):
            problems.append("data_dictionary.available but no source recorded")

    dc = res.get("dictionary_check") or {}
    checked += 1
    if dc.get("mutated_data") is not False:
        problems.append("dictionary_check must not modify the data (mutated_data flag missing)")
    checked += 1
    n_rows = (res.get("cleaning") or {}).get("n_rows_after_dedup")
    if n_rows is not None and dc.get("rows_affected", 0) > n_rows:
        problems.append("dictionary_check reports more affected rows than the table has")

    cons = res.get("consistency_ci_vs_test") or {}
    checked += 1
    if not cons.get("ok"):
        problems.append(f"confidence interval contradicts its test: {cons.get('mismatches')}")
    checked += 1
    n_two = sum(1 for r in (res.get("inference") or {}).get("group_comparisons", [])
                if len(r.get("levels") or []) == 2 and r.get("status") == "ok"
                and r.get("chosen_test") in ("student_t", "welch_t"))
    n_pairs = len(res.get("paired_auto") or [])
    n_corr = len(((res.get("inference") or {}).get("correlations") or {}).get("pairs") or [])
    if cons.get("checked", 0) < 1:
        msg = "consistency check compared nothing: no interval to check against a test"
        if n_two or n_pairs or n_corr:
            problems.append(msg)
        else:
            warnings.append(msg)

    pd_ = res.get("paired_detection") or {}
    checked += 1
    if pd_.get("detected") and not (res.get("paired_auto") or res.get("paired")):
        problems.append("pairing detected but no paired analysis was run")
    checked += 1
    for r in res.get("paired_auto") or []:
        md = r.get("mean_difference") or {}
        if md.get("ci_low") is not None and md.get("ci_high") is not None and md["ci_low"] > md["ci_high"]:
            problems.append(f"paired interval inverted for {r.get('outcome')}")

    # SQLite inputs must leave a query log and a declared-vs-stored type record
    meta = (res.get("input") or {}).get("table_meta") or {}
    if meta.get("kind") == "sqlite":
        checked += 1
        dbf = res.get("database_fields") or {}
        if not dbf.get("sql_queries"):
            problems.append("SQLite input but no SQL query log recorded")
        checked += 1
        if not dbf.get("columns"):
            problems.append("SQLite input but no declared-vs-stored type record")
        checked += 1
        for c in dbf.get("columns") or []:
            if c.get("numeric_stored_as_text") and not c.get("cleaned_dtype") == "numeric":
                problems.append(f"{c.get('column')}: numbers stored as text were not parsed")

    # every two-group result must carry the difference and its interval (or say why not)
    for r in (res.get("inference") or {}).get("group_comparisons", []):
        if len(r.get("levels") or []) == 2 and r.get("status") == "ok":
            checked += 1
            md = r.get("mean_difference") or {}
            if md.get("estimate") is None:
                problems.append(f"two-group result {r.get('outcome')} has no mean difference")
            if r.get("chosen_test") in ("student_t", "welch_t") and md.get("ci_low") is None:
                problems.append(f"two-group result {r.get('outcome')} has no interval on the difference")

    return {"ok": not problems, "checked": checked, "problems": problems,
            "warnings": warnings,
            "case_id": res.get("case_id"), "status": res.get("status")}


def self_test() -> int:
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "in").mkdir()
    (d / "out").mkdir()
    (d / "in" / "case.json").write_text(json.dumps({"case_id": "x1",
                                                    "output_contract": ["summary"]}))
    (d / "in" / "data.csv").write_text("g,v\na,1\na,2\nb,3\nb,4\n")
    rc = __import__("subprocess").run(
        [sys.executable, str(Path(__file__).resolve().parent / "run_analysis.py"),
         "--input-dir", str(d / "in"), "-o", str(d / "out"), "--no-figures"],
        capture_output=True, text=True)
    if rc.returncode != 0:
        print("self-test failed: run_analysis exited", rc.returncode, rc.stderr[-500:])
        return 1
    rep = check(d / "in", d / "out")
    print(json.dumps({"self_test": rep["ok"], "checked": rep["checked"],
                      "problems": rep["problems"]}, ensure_ascii=False))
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
    rep = check(Path(args.input_dir), Path(args.out))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
