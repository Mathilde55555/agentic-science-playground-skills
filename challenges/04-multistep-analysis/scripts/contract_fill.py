#!/usr/bin/env python3
"""contract_fill.py — make `output_contract` self-sufficient.

The case decides which keys `result.json` must carry; the case is written by someone
else and the key names differ between cases (`answer`, `conclusions`, `questions`,
`methods`, ...).  Leaving them to whoever drives the Skill means the harness has to
improvise under a token budget, and an unfilled key reads as a missing deliverable.

This module fills every requested key from what the pipeline already computed:

  * already present in result.json            -> left alone
  * known synonym of an existing section      -> aliased (and recorded)
  * otherwise, a name pattern decides a        -> generated from report.headline,
    structured fallback                          inference, uncertainty, steps

Nothing here recomputes or invents a number: fallbacks quote the registered report
numbers and the fields they came from, so `contract.fill_report` shows, for each key,
whether it was already there, aliased, or generated — and from what.

CLI:
    python3 scripts/contract_fill.py --out /app/output --input-dir /input --pretty
    python3 scripts/contract_fill.py --out /app/output --check   # 1 if a key stays empty
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------- #
# 1. keys that are just another name for a section the pipeline already writes
# --------------------------------------------------------------------------- #
SYNONYMS = {
    "conclusions": "narrative.CONCLUSIONS", "conclusion": "narrative.CONCLUSIONS",
    "findings": "narrative.CONCLUSIONS", "interpretation": "narrative.CONCLUSIONS",
    "results": "inference", "tests": "inference", "statistical_tests": "inference",
    "inferences": "inference", "hypothesis_tests": "inference",
    "descriptive": "descriptive_statistics", "descriptives": "descriptive_statistics",
    "descriptive_stats": "descriptive_statistics", "summary_statistics": "descriptive_statistics",
    "cleaning": "cleaning", "cleaning_report": "cleaning", "data_cleaning": "cleaning",
    "qc": "quality_control", "quality_control": "quality_control",
    "quality_check": "quality_control", "constraints": "quality_control",
    "dictionary": "data_dictionary", "data_dictionary": "data_dictionary",
    "field_dictionary": "data_dictionary", "field_semantics": "data_dictionary",
    "alignment": "alignment", "field_alignment": "alignment", "joins": "alignment",
    "figures": "figures", "charts": "figures", "plots": "figures", "visuals": "figures",
    "chart_selection": "chart_selection", "chart_choices": "chart_selection",
    "steps": "steps", "ledger": "steps", "workflow": "steps", "trace": "steps",
    "limitations": "uncertainty", "uncertainties": "uncertainty", "caveats": "uncertainty",
    "uncertainty": "uncertainty", "risks": "uncertainty",
    "errors": "errors", "sources": "sources", "inputs": "sources",
    "selfcheck": "selfcheck", "self_check": "selfcheck", "verification": "selfcheck",
    "case_id": "case_id", "status": "status", "summary": "summary",
    "change_log": "change_log", "environment": "environment", "report": "report",
    "numbers": "report.numbers", "report_numbers": "report.numbers",
    "headline": "report.headline",
}

# --------------------------------------------------------------------------- #
# 2. fallbacks: a name pattern decides what to build when nothing matches
# --------------------------------------------------------------------------- #
# (pattern, builder name) — first match wins, so the specific ones come first
PATTERNS = [
    (r"^(answer|answers|response|reply|final_answer|answer_text)$", "answer"),
    (r"^(question|questions|open_questions|open_issues|follow_?ups?|"
     r"pending_questions|next_steps)$", "questions"),
    (r"^(methods?|approach|procedure|pipeline|analysis_plan|how|methodology|"
     r"reasoning_steps)$", "methods"),
    (r"^(reproduce|reproducibility|how_to_reproduce|rerun|commands?|"
     r"reproduction)$", "reproduce"),
    (r"^(tables?|artifacts?|deliverables?|outputs?|files?)$", "artifacts"),
    (r"^(conclusions?|findings?|takeaways?|key_findings?|key_points?|"
     r"messages?|bottom_line|results?)$", "conclusions"),
    (r"^(summary|abstract|tl;?dr|overview|executive_summary|brief)$", "summary"),
    (r"^(numbers?|metrics?|estimates?|statistics|statistics_table)$", "numbers"),
    (r"^(limitations?|caveats?|risks?|uncertaint(y|ies)|assumptions?|"
     r"caveats_and_limits)$", "limitations"),
    (r"^(steps?|ledger|workflow|process|log|trace)$", "steps"),
    (r"^(figures?|charts?|plots?|visuals?|figures?_.*)$", "figures"),
    (r"^(tables?|data|dataset|cleaned_data)$", "artifacts"),
]


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")


def _contract_keys(case: dict) -> list:
    """output_contract may be a list of names, a dict (name -> hint/description)
    or a list of dicts ({name|key, ...}).  Read all three."""
    oc = case.get("output_contract") or case.get("outputs") or []
    keys = []
    if isinstance(oc, dict):
        keys = list(oc.keys())
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                keys.append(item)
            elif isinstance(item, dict):
                for k in ("name", "key", "field", "id"):
                    if item.get(k):
                        keys.append(str(item[k]))
                        break
    return [k for k in dict.fromkeys(keys) if k]


def _resolve(result: dict, path: str):
    """Walk a dotted path; returns (found, value)."""
    cur = result
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


# --------------------------------------------------------------------------- #
# 3. builders — every string below comes from a field of result.json
# --------------------------------------------------------------------------- #

def _findings(result: dict) -> list:
    """One plain sentence per comparison, quoting only what the pipeline computed."""
    out = []
    inf = result.get("inference") or {}
    for c in inf.get("group_comparisons") or []:
        outcome, group = c.get("outcome"), c.get("group")
        if c.get("status") != "ok" or not c.get("test"):
            out.append(f"{outcome}（按 {group} 分组）：{c.get('status')}，未做检验。")
            continue
        t = c["test"]
        p = t.get("p")
        es = c.get("effect_size") or {}
        label = c.get("chosen_test")
        bits = [f"{outcome} 在 {group} 各组间（{label}）"]
        if t.get("F") is not None:
            bits.append(f"F({t.get('df1')}, {t.get('df2')}) = {t['F']}")
        elif t.get("H") is not None:
            bits.append(f"H = {t['H']} (df = {t.get('df')})")
        elif t.get("t") is not None:
            bits.append(f"t({t.get('df')}) = {t['t']}")
        elif t.get("U") is not None:
            bits.append(f"U = {t['U']}")
        if p is not None:
            bits.append("p < 0.001" if p < 0.001 else f"p = {p}")
        for k in ("eta_squared", "epsilon_squared", "cohen_d", "rank_biserial"):
            if es.get(k) is not None:
                bits.append(f"{k} = {es[k]}")
                break
        out.append("，".join(bits) + "。")
    for c in (inf.get("correlations") or {}).get("pairs") or []:
        out.append(f"{c.get('x')} 与 {c.get('y')}：r = {c.get('pearson_r')}，"
                   f"p_holm = {c.get('pearson_p_holm')}。")
    return out


def _caveats(result: dict) -> list:
    out = []
    for u in result.get("uncertainty") or []:
        if isinstance(u, dict):
            item, reason = u.get("item"), u.get("reason")
        else:
            item, reason = None, str(u)
        out.append(f"{item}: {reason}" if item else str(reason))
    for e in result.get("errors") or []:
        out.append(f"error in {e.get('step')}: {e.get('error')}")
    return out


def _questions(result: dict) -> list:
    """What a human still has to settle: the recorded uncertainty items plus the
    columns the case never documented."""
    out = []
    dd = result.get("data_dictionary") or {}
    if dd.get("available"):
        un = dd.get("undocumented") or []
        if un:
            out.append("未在数据字典中定义的列需要确认语义与单位：" + "、".join(map(str, un)))
    else:
        out.append("未提供数据字典：单位仅由列名解析，需要人工核对。")
    qc = (result.get("quality_control") or {}).get("dictionary_check") or {}
    if qc.get("n_violations"):
        cols = sorted({v.get("column") for v in qc.get("violations") or []})
        out.append("字段约束违反需确认是否订正原始记录：" + "、".join(map(str, cols))
                   + f"（{qc['n_violations']} 项，未修改数据）")
    for u in result.get("uncertainty") or []:
        if isinstance(u, dict) and u.get("needs_human_confirmation"):
            out.append(f"{u.get('item')}: {u.get('reason')}")
    return out


def _methods(result: dict) -> list:
    out = []
    for s in result.get("steps") or []:
        rules = s.get("rules") or []
        out.append(f"{s.get('step')}: {', '.join(rules) if rules else s.get('status')}")
    return out


def _answer(result: dict) -> dict:
    return {
        "headline": (result.get("report") or {}).get("headline"),
        "summary": result.get("summary"),
        "key_findings": _findings(result),
        "caveats": _caveats(result),
        "open_questions": _questions(result),
        "numbers": {(n.get("key")): n.get("text") for n in
                    (result.get("report") or {}).get("numbers") or []},
        "how_to_reproduce": "python3 /skills/weekly-skill/scripts/pipeline.py "
                            "--input-dir /input -o /app/output --work /app/work --pretty",
        "where": {"report": "report.md", "result": "result.json", "ledger": "ledger.json"},
        "note": "assembled from report.headline, inference, quality_control and uncertainty; "
                "no new numbers were computed here",
    }


def _reproduce(result: dict) -> dict:
    env = result.get("environment") or {}
    return {
        "command": "python3 /skills/weekly-skill/scripts/pipeline.py --input-dir /input "
                   "-o /app/output --work /app/work --pretty",
        "verify": "python3 /skills/weekly-skill/scripts/verify_pipeline.py --input-dir /input "
                  "--out /app/output",
        "resume": "add --resume to reuse finished steps from /app/work/state.json",
        "seed": env.get("seed"), "skill_version": env.get("skill_version"),
        "sources": [s.get("path") for s in result.get("sources") or []],
        "steps": [s.get("step") for s in result.get("steps") or []],
    }


def _artifacts(result: dict) -> dict:
    return {
        "result": "result.json", "report": "report.md", "ledger": "ledger.json",
        "tables": sorted((result.get("descriptive_statistics") or {}).keys()) and
                  ["tables/descriptive.csv", "tables/cleaned.csv"],
        "figures": [f.get("files") for f in result.get("figures") or []],
        "run_log": "run.log", "state": "/app/work/state.json",
        "how_to_fill": "contract_fill.py --out /app/output",
    }


BUILDERS = {
    "answer": _answer,
    "conclusions": lambda r: _findings(r),
    "summary": lambda r: {"headline": (r.get("report") or {}).get("headline"),
                          "summary": r.get("summary"),
                          "n_numbers": len((r.get("report") or {}).get("numbers") or [])},
    "questions": _questions,
    "limitations": _caveats,
    "methods": _methods,
    "steps": lambda r: r.get("steps"),
    "numbers": lambda r: (r.get("report") or {}).get("numbers"),
    "figures": lambda r: r.get("figures"),
    "reproduce": _reproduce,
    "artifacts": _artifacts,
}


def fill(result: dict, case: dict) -> tuple:
    """Return (result, report).  Never overwrites a key that already has content."""
    keys = _contract_keys(case)
    report = {"requested": keys, "filled": {}, "generated": [], "missing": [],
              "unrecognised": []}
    for key in keys:
        nk = _norm_key(key)
        existing = result.get(key)
        if existing not in (None, "", [], {}):
            report["filled"][key] = "already present"
            continue
        src = SYNONYMS.get(nk)
        if src:
            found, val = _resolve(result, src)
            if found and val is not None:
                result[key] = val
                report["filled"][key] = f"alias of {src}"
                continue
        for pat, builder in PATTERNS:
            if re.match(pat, nk):
                result[key] = BUILDERS[builder](result)
                report["filled"][key] = f"generated by pattern /{pat}/ ({builder})"
                report["generated"].append(key)
                break
        else:
            # an unrecognised key name still gets content a reader can use: the
            # assembled answer, marked as a fallback rather than silently passed off
            generic = _answer(result)
            generic["note"] = ("generic fallback: this key name was not recognised; the "
                               "content is the assembled answer, nothing new was computed")
            result[key] = generic
            report["filled"][key] = "generated by generic fallback (answer)"
            report["generated"].append(key)
            report["unrecognised"].append(key)
    result.setdefault("contract", {})
    result["contract"].update(report)
    oc = result.setdefault("output_contract", {})
    for key in keys:
        oc[key] = result.get(key) if key in result else None
    oc["case_id"] = result.get("case_id")
    oc["status"] = result.get("status")
    return result, report


def check(result: dict, case: dict) -> dict:
    """Read-only: which requested keys are still empty?"""
    keys = _contract_keys(case)
    missing = [k for k in keys if result.get(k) in (None, "", [], {})]
    return {"ok": not missing, "requested": keys, "missing": missing}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="/app/output", help="directory holding result.json")
    ap.add_argument("--input-dir", default="/input", help="directory holding case.json")
    ap.add_argument("--case", default="", help="path to case.json (overrides --input-dir)")
    ap.add_argument("--pretty", action="store_true")
    ap.add_argument("--check", action="store_true", help="report only, do not write")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    rj = out_dir / "result.json"
    if not rj.exists():
        print(json.dumps({"ok": False, "error": "result.json missing"}, ensure_ascii=False))
        return 2
    result = json.loads(rj.read_text(encoding="utf-8"))
    cj = Path(args.case) if args.case else Path(args.input_dir) / "case.json"
    case = json.loads(cj.read_text(encoding="utf-8")) if cj.exists() else {}
    if args.check:
        rep = check(result, case)
        print(json.dumps(rep, ensure_ascii=False, indent=2 if args.pretty else None))
        return 0 if rep["ok"] else 1
    result, rep = fill(result, case)
    rj.write_text(json.dumps(result, ensure_ascii=False,
                             indent=2 if args.pretty else None, default=str), encoding="utf-8")
    print(json.dumps({"ok": not rep["missing"], **rep}, ensure_ascii=False,
                     indent=2 if args.pretty else None))
    return 0 if not rep["missing"] else 1


if __name__ == "__main__":
    sys.exit(main())
