#!/usr/bin/env python3
"""Unit tests for clean_table.py helpers (stdlib unittest, no third-party deps).

Run:  python3 tests/test_clean_table.py
"""
import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

spec = importlib.util.spec_from_file_location(
    "clean_table", HERE.parent / "scripts" / "clean_table.py")
ct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ct)


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    return cond


def main():
    ok = True

    # --- number parsing -------------------------------------------------
    ok &= check("plain", ct.parse_number("12.4", False)[0] == Decimal("12.4"))
    ok &= check("decimal comma", ct.parse_number("12,4", True)[0] == Decimal("12.4"))
    ok &= check("thousands comma", ct.parse_number("1,234.5", False)[0] == Decimal("1234.5"))
    ok &= check("sci E", ct.parse_number("1.2E+01", False)[0] == Decimal("12"))
    ok &= check("sci x10^", ct.parse_number("1.2x10^3", False)[0] == Decimal("1200"))
    ok &= check("thousands space", ct.parse_number("1 234", False)[0] == Decimal("1234"))
    ok &= check("negative", ct.parse_number("-0.32", False)[0] == Decimal("-0.32"))

    # --- full width / NFKC ----------------------------------------------
    ok &= check("fullwidth digits", ct.clean_token("１３.６") == "13.6")

    # --- units -----------------------------------------------------------
    v, f, st = ct.convert_unit(Decimal("1.2"), "mg/L", "ug/L")
    ok &= check("mg/L -> ug/L x1000", v == Decimal("1200") and f == Decimal("1000"))
    v, f, st = ct.convert_unit(Decimal("5"), "ug/L", "ug/L")
    ok &= check("same unit", st == "same-unit")
    v, f, st = ct.convert_unit(Decimal("5"), "ppm", "mg/L")
    ok &= check("ppm refused", v is None and st == "ppm-requires-density-assumption")

    # --- mojibake repair -------------------------------------------------
    fixed, did = ct.repair_mojibake_text("RÃ\u00ado Bravo")
    ok &= check("mojibake repaired", did and fixed == "Río Bravo")

    # --- dates -----------------------------------------------------------
    ok &= check("iso date", ct.parse_iso_date("2021-03-04")[0] == "2021-03-04")
    ok &= check("day-first date", ct.parse_iso_date("04/03/2021")[0] == "2021-03-04")

    # --- cell classification ---------------------------------------------
    meta = {"missing_codes": "-999,NA", "nd_codes": "ND,n.d."}
    c = ct.classify_cell("-999", meta, False, {})
    ok &= check("sentinel -999 is missing", c["state"] == ct.STATE_MISSING)
    c = ct.classify_cell("ND", meta, False, {})
    ok &= check("ND is not_detected, not 0", c["state"] == ct.STATE_NOT_DETECTED)
    c = ct.classify_cell("<0.05", meta, False, {})
    ok &= check("censored keeps bound", c["state"] == ct.STATE_CENSORED
                and c["value"] == Decimal("0.05"))
    c = ct.classify_cell("0", meta, False, {})
    ok &= check("true zero stays numeric", c["state"] == ct.STATE_NUMERIC
                and c["value"] == Decimal("0"))
    c = ct.classify_cell("1,250", meta, True, {})
    ok &= check("ambiguous comma group not guessed", c["state"] == ct.STATE_INVALID)
    c = ct.classify_cell("1,2 mg/L", meta, True, {})
    ok &= check("inline unit parsed", c["state"] == ct.STATE_NUMERIC
                and c["value"] == Decimal("1.2") and c["unit"] == "mg/L")

    # --- key normalisation ------------------------------------------------
    ok &= check("key case/space insensitive", ct.norm_key(" s-01 ") == ct.norm_key("S-01"))

    print("\nALL CLEAN_TABLE TESTS PASSED" if ok else "\nSOME TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
