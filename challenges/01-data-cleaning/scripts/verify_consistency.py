#!/usr/bin/env python3
"""Independent consistency check for a cleaning result directory.

Reads result.json, quality_report.json and cleaned_table.csv, then recomputes
the report numbers from the table and re-applies every conversion in
conversion_map.csv to check that the cleaned table holds the converted value.

Exit code 0 if everything matches, 2 otherwise.

Usage:
    python3 verify_consistency.py --out /app/output
"""
import argparse
import csv
import json
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    out = Path(args.out)
    problems = []
    checked = 0

    res_path = out / "result.json"
    if not res_path.exists():
        print(json.dumps({"ok": False, "problems": ["result.json missing"]}))
        return 2
    result = json.loads(res_path.read_text(encoding="utf-8"))

    table = out / "cleaned_table.csv"
    if not table.exists():
        print(json.dumps({"ok": False, "problems": ["cleaned_table.csv missing"]}))
        return 2
    with open(table, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    # 1) field_issues numbers vs the table
    fi = result.get("field_issues", [])
    fields = [c for c in (rows[0].keys() if rows else []) if not c.startswith("__")]
    for item in fi:
        h = item["field"]
        if h not in fields:
            continue
        blanks = sum(1 for r in rows if (r.get(h) or "").strip() == "")
        checked += 1
        if item["missing"] + item["not_detected"] + item["invalid"] != blanks:
            problems.append(f"blank count mismatch on {h}: report="
                            f"{item['missing'] + item['not_detected'] + item['invalid']} table={blanks}")
        checked += 1
        if item["n_rows"] != len(rows):
            problems.append(f"n_rows mismatch on {h}: report={item['n_rows']} table={len(rows)}")

    # 2) every conversion that changed a value must be in the table
    conv_path = out / "conversion_map.csv"
    if conv_path.exists():
        with open(conv_path, newline="", encoding="utf-8") as f:
            convs = list(csv.DictReader(f))
        by_row = {int(r["__row__"]): r for r in rows if r.get("__row__", "").isdigit()}
        for c in convs:
            if c.get("action") in ("invalid_physical",):
                continue
            rn = int(c["row"]) if c.get("row", "").isdigit() else None
            if rn is None or rn not in by_row:
                continue  # row was dropped as a duplicate
            checked += 1
            got = (by_row[rn].get(c["field"]) or "").strip()
            want = (c.get("new") or "").strip()
            if got != want:
                problems.append(
                    f"conversion mismatch row {rn} {c['field']}: "
                    f"conversion_map={want!r} table={got!r}")

    # 3) no imputation claimed / performed
    actions = result.get("quality_report", {}).get("actions_taken") or {}
    if (out / "quality_report.json").exists():
        qr = json.loads((out / "quality_report.json").read_text(encoding="utf-8"))
        actions = qr.get("actions_taken", actions)
    checked += 1
    if actions.get("impute", 0) != 0:
        problems.append("imputation was performed although the workorder forbids it")

    # 4) selfcheck recorded in result.json
    sc = result.get("selfcheck", {})
    checked += 1
    if sc.get("result") not in ("PASS", None):
        problems.append(f"result.json selfcheck is {sc.get('result')}")

    report = {"ok": not problems, "checked": checked, "problems": problems,
              "n_rows": len(rows)}
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.json else None))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
