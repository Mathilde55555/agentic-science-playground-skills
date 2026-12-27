#!/usr/bin/env python3
"""Tests for contract_fill: every key the case asks for must end up with content."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import contract_fill as cf  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


print("contract key parsing")
check("list form", cf.contract_keys({"output_contract": ["a", "b"]}) == ["a", "b"])
check("dict form", cf.contract_keys({"output_contract": {"answer": "x"}}) == ["answer"])
check("list of dicts", cf.contract_keys({"output_contract": [{"name": "answer"}]}) == ["answer"])
check("duplicates removed", cf.contract_keys({"output_contract": ["a", "a"]}) == ["a"])
check("missing contract", cf.contract_keys({}) == [])

fake = {"case_id": "x1", "status": "success",
        "summary": "table: 10 rows -> 9; 2 figures",
        "change_log": [{"step": "read", "action": "read table.csv", "reason": "detect faults"}],
        "uncertainty": [{"item": "units", "reason": "parsed from names",
                         "needs_human_confirmation": True}],
        "rules_applied": [{"field": "pH", "rule_id": "R-pH", "rule_text": "0-14 hard range"}],
        "figures": [{"id": "fig1", "caption": "pH by site, n=12"}],
        "selfcheck": {"result": "PASS"}, "errors": []}
case = {"output_contract": ["case_id", "summary", "conclusions", "answer", "questions",
                            "methods", "limitations", "artifacts", "weird_key"]}
res, rep = cf.fill(json.loads(json.dumps(fake)), case)
check("existing keys stay", rep["filled"]["case_id"] == "already present")
check("no key is left empty", not rep["missing"] and all(res.get(k) for k in case["output_contract"]))
check("conclusions generated from the run", any("pH" in x for x in res["conclusions"]), res["conclusions"])
check("answer is a structured dict", isinstance(res["answer"], dict) and res["answer"]["headline"])
check("answer quotes the rules", any("0-14" in x for x in res["answer"]["key_findings"]), res["answer"]["key_findings"])
check("answer carries the caveats", any("units" in c for c in res["answer"]["caveats"]))
check("questions come from needs_human_confirmation", any("units" in q for q in res["questions"]))
check("methods come from the change log", res["methods"] and res["methods"][0].startswith("read"))
check("limitations is the uncertainty list", isinstance(res["limitations"], list) and res["limitations"])
check("artifacts collects the outputs", "figures" in res["artifacts"] or "selfcheck" in res["artifacts"])
check("unknown key got a flagged fallback",
      res["weird_key"]["note"].startswith("generic fallback") and rep["unrecognised"] == ["weird_key"])
check("provenance recorded for every key", len(rep["filled"]) == len(case["output_contract"]))
check("contract block mirrors the request",
      all(k in res["output_contract"] for k in case["output_contract"]))
check("check() passes after filling", cf.check(res, case)["ok"])
check("check() reports gaps before filling", not cf.check(fake, case)["ok"])
res2, rep2 = cf.fill(res, {"output_contract": ["answer"]})
check("fill is idempotent", rep2["filled"]["answer"] == "already present")

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL CONTRACT_FILL TESTS PASSED")
