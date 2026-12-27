#!/usr/bin/env python3
"""A deliberately NAIVE cleaning baseline, used only for the demo comparison.

This mirrors what a generic script does when it does not read the data
dictionary or the cleaning workorder:
  * no encoding / BOM / mojibake repair
  * treats "ND" as 0 and fills numeric blanks with the column mean
  * removes only byte-identical duplicate rows
  * no unit conversion, no physical bounds

It is NOT part of the Skill and is not used on the fixed cases.  Run it on the
demo case to see the difference the Skill makes:

    python3 examples/baseline_naive.py examples/demo_case/aggregate_table.csv
"""
import csv
import re
import sys
from pathlib import Path


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "examples/demo_case/aggregate_table.csv")
    text = path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
    delim = ";" if text.count(";") > text.count(",") else ","
    rows = list(csv.reader(text.splitlines(), delimiter=delim))
    header = [h.strip() for h in rows[0]]
    body = [r for r in rows[1:] if any(c.strip() for c in r)]

    # exact (byte-identical) duplicate removal only
    seen, dedup = set(), []
    for r in body:
        key = tuple(r)
        if key in seen:
            continue
        seen.add(key)
        dedup.append(r)

    # fill numeric columns with the column mean; treat ND as 0
    numish = re.compile(r"^[+-]?[\d.,]+$")
    numeric_cols = [i for i in range(len(header))
                    if sum(1 for r in dedup
                           if numish.match(r[i].strip()) or r[i].strip().upper() == "ND")
                    >= 0.6 * len(dedup)]
    filled, imputed, nd_zero = 0, 0, 0
    for i in numeric_cols:
        vals = []
        for r in dedup:
            v = r[i].strip().replace(",", ".")
            if v.upper() == "ND":
                r[i] = "0"
                nd_zero += 1
                vals.append(0.0)
                continue
            try:
                vals.append(float(v))
            except ValueError:
                pass
        mean = sum(vals) / len(vals) if vals else 0.0
        for r in dedup:
            v = r[i].strip()
            try:
                float(v.replace(",", "."))
            except ValueError:
                if v != "" and v.upper() != "ND":
                    passthrough = True
                r[i] = str(round(mean, 3))
                imputed += 1

    print(f"rows_in={len(body)} rows_out={len(dedup)} "
          f"imputed_cells={imputed} nd_as_zero={nd_zero} "
          f"numeric_cols={len(numeric_cols)}")
    print("note: exact-duplicate removal only, no unit conversion, no range check, "
          "no quality report, no consistency check")


if __name__ == "__main__":
    main()
