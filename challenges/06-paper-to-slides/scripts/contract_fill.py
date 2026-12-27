#!/usr/bin/env python3
"""contract_fill.py — make `output_contract` self-sufficient.

The case decides which keys `result.json` must carry, and different cases use
different names (`answer`, `conclusions`, `questions`, `rules_applied`, ...).  Filling
them by hand while running the Skill burns tokens and leaves nulls behind.

`fill(result, case)` resolves each requested key from what the run already produced:

  already present in result.json   -> left alone
  another name for a section       -> aliased (recorded)
  a name pattern it recognises     -> generated from summary / findings / caveats /
                                      steps / artifacts
  anything else                    -> generic assembled answer, marked as fallback

No number is computed here; every builder quotes fields that already exist, and
`result.contract` records, per key, whether it was present, aliased or generated.

    python3 scripts/contract_fill.py --out /app/output --input-dir /input [--check]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SYNONYMS = {
    "conclusions": "findings", "conclusion": "findings", "findings": "findings",
    "results": "findings", "summary": "summary",
    "limitations": "uncertainty", "caveats": "uncertainty", "uncertainty": "uncertainty",
    "risks": "uncertainty", "steps": "change_log", "ledger": "change_log",
    "workflow": "change_log", "change_log": "change_log",
    "selfcheck": "selfcheck", "self_check": "selfcheck", "verification": "selfcheck",
    "figures": "figures", "charts": "figures", "plots": "figures",
    "sources": "sources", "inputs": "sources", "environment": "environment",
    "case_id": "case_id", "status": "status", "errors": "errors",
    "rules": "rules_applied", "rules_applied": "rules_applied",
    "field_issues": "field_issues", "quality_report": "quality_report",
    "chart_selection": "chart_selection", "style": "style",
    "cleaned_table": "cleaned_table", "numbers": "numbers",
    "slides": "slides", "outline": "outline",
}

PATTERNS = [
    (r"^(answer|answers|response|reply|final_answer)$", "answer"),
    (r"^(question|questions|open_questions|open_issues|follow_?ups?|next_steps)$", "questions"),
    (r"^(methods?|approach|procedure|pipeline|how|methodology|steps_taken|recipe)$", "methods"),
    (r"^(reproduce|reproducibility|how_to_reproduce|rerun|commands?|reproduction)$", "reproduce"),
    (r"^(tables?|artifacts?|deliverables?|outputs?|files?)$", "artifacts"),
    (r"^(conclusions?|findings?|takeaways?|key_findings?|key_points?|bottom_line)$", "conclusions"),
    (r"^(summary|abstract|tl;?dr|overview|executive_summary|brief)$", "summary"),
    (r"^(numbers?|metrics?|estimates?|statistics)$", "numbers"),
    (r"^(limitations?|caveats?|risks?|uncertaint(y|ies)|assumptions?)$", "limitations"),
    (r"^(figures?|charts?|plots?|visuals?)$", "figures"),
    (r"^(data|dataset|cleaned_data|cleaned_table)$", "artifacts"),
]


def _norm(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")


def contract_keys(case: dict) -> list:
    """output_contract may be a list of names, a dict name -> hint, or a list of dicts."""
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
    cur = result
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _findings(result: dict) -> list:
    """Plain sentences taken from whatever this run produced, most specific first."""
    out = []
    for c in (result.get("inference") or {}).get("group_comparisons") or []:
        t = c.get("test") or {}
        if t.get("p") is None:
            out.append(f"{c.get('outcome')}（按 {c.get('group')} 分组）：{c.get('status')}，未做检验。")
            continue
        out.append(f"{c.get('outcome')}：{c.get('chosen_test')}，p = {t.get('p')}。")
    for r in result.get("rules_applied") or []:
        if isinstance(r, dict):
            head = r.get("field") or r.get("rule_id") or r.get("rule") or ""
            body = (r.get("rule_text") or r.get("description") or r.get("action")
                    or r.get("reason") or "")
            rid = r.get("rule_id") or ""
            out.append(f"{head}（{rid}）：{body}".strip("：") if body else str(head))
        else:
            out.append(str(r))
    for a in (result.get("actions_taken") or []) if isinstance(result.get("actions_taken"), list) else []:
        out.append(str(a))
    for d in (result.get("chart_selection") or {}).get("decisions") or []:
        out.append(f"{d.get('kind')}：{d.get('reason')}")
    for f in result.get("figures") or []:
        if isinstance(f, dict) and f.get("caption"):
            cap = str(f["caption"]).replace("\n", " ")
            out.append(f"{f.get('id')}: " + (cap[:240] + "…" if len(cap) > 240 else cap))
    for s in result.get("slides") or []:
        if isinstance(s, dict):
            out.append(f"slide {s.get('index', s.get('no', ''))}: "
                       f"{s.get('claim') or s.get('title') or s.get('headline') or ''}".strip())
    for f in result.get("field_issues") or []:
        if isinstance(f, dict):
            bits = [f"{k}={v}" for k, v in f.items()
                    if k in ("missing", "missing_rate", "invalid", "out_of_ref_range",
                             "unit_converted", "format_normalised") and v]
            out.append(f"field {f.get('field')}: " + ", ".join(bits))
    if not out:
        for ch in result.get("change_log") or []:
            out.append(f"{ch.get('step')}: {ch.get('action')}")
    return out[:40]


def _caveats(result: dict) -> list:
    out = []
    for u in result.get("uncertainty") or []:
        if isinstance(u, dict):
            item, reason = u.get("item"), u.get("reason")
            out.append(f"{item}: {reason}" if item else str(reason))
        else:
            out.append(str(u))
    for e in result.get("errors") or []:
        out.append(str(e) if not isinstance(e, dict)
                   else f"error in {e.get('step')}: {e.get('error')}")
    return out[:40]


def _questions(result: dict) -> list:
    out = []
    for u in result.get("uncertainty") or []:
        if isinstance(u, dict) and u.get("needs_human_confirmation"):
            out.append(f"{u.get('item')}: {u.get('reason')}")
    if not out:
        out = [f"确认口径: {c}" for c in _caveats(result)[:5]]
    return out[:20]


def _steps(result: dict) -> list:
    return [f"{c.get('step')}: {c.get('action')}（{c.get('reason')}）"
            for c in result.get("change_log") or []]


def _artifacts(result: dict) -> dict:
    keys = ("cleaned_table", "quality_report", "field_issues", "rules_applied",
            "figures", "slides", "chart_selection", "selfcheck")
    out = {k: result.get(k) for k in keys if result.get(k) not in (None, "", [], {})}
    for k in ("report", "tables", "figures", "result_path"):
        if result.get(k) not in (None, "", [], {}):
            out[k] = result[k]
    return out


def _answer(result: dict) -> dict:
    return {
        "headline": (result.get("report") or {}).get("headline") or result.get("summary"),
        "summary": result.get("summary"),
        "key_findings": _findings(result),
        "caveats": _caveats(result),
        "open_questions": _questions(result),
        "how_to_reproduce": "see the Skill's SKILL.md for the one-line command; "
                            "seed and versions are in result.environment",
        "where": _artifacts(result),
        "note": "assembled from fields already in result.json; no number was computed here",
    }


def _reproduce(result: dict) -> dict:
    env = result.get("environment") or {}
    return {"command": "see SKILL.md（主命令）", "seed": env.get("seed"),
            "skill_version": env.get("skill_version"), "python": env.get("python"),
            "steps": [c.get("step") for c in result.get("change_log") or []],
            "sources": [s.get("path") for s in result.get("sources") or []]}


BUILDERS = {
    "answer": _answer,
    "conclusions": lambda r: _findings(r),
    "questions": _questions,
    "limitations": _caveats,
    "methods": _steps,
    "reproduce": _reproduce,
    "artifacts": _artifacts,
    "figures": lambda r: r.get("figures"),
    "numbers": lambda r: r.get("numbers"),
    "summary": lambda r: {"summary": r.get("summary"),
                          "headline": (r.get("report") or {}).get("headline") or r.get("summary")},
}


def fill(result: dict, case: dict) -> tuple:
    """Fill every requested key.  Never overwrites a key that already has content."""
    keys = contract_keys(case)
    report = {"requested": keys, "filled": {}, "generated": [], "unrecognised": [],
              "missing": []}
    for key in keys:
        nk = _norm(key)
        if result.get(key) not in (None, "", [], {}):
            report["filled"][key] = "already present"
            continue
        src = SYNONYMS.get(nk)
        if src:
            found, val = _resolve(result, src)
            if found and val not in (None, "", [], {}):
                result[key] = val
                report["filled"][key] = f"alias of {src}"
                continue
        placed = False
        for pat, builder in PATTERNS:
            if re.match(pat, nk):
                result[key] = BUILDERS[builder](result)
                report["filled"][key] = f"generated by pattern /{pat}/ ({builder})"
                report["generated"].append(key)
                placed = True
                break
        if not placed:
            generic = _answer(result)
            generic["note"] = ("generic fallback: this key name was not recognised; the "
                               "content is the assembled answer, nothing new was computed")
            result[key] = generic
            report["filled"][key] = "generated by generic fallback (answer)"
            report["generated"].append(key)
            report["unrecognised"].append(key)
    result["contract"] = report
    oc = result.setdefault("output_contract", {})
    if not isinstance(oc, dict):
        oc = {}
        result["output_contract"] = oc
    for key in keys:
        if oc.get(key) in (None, "", [], {}):
            oc[key] = result.get(key)
    oc.setdefault("case_id", result.get("case_id"))
    oc.setdefault("status", result.get("status"))
    return result, report


def check(result: dict, case: dict) -> dict:
    keys = contract_keys(case)
    missing = [k for k in keys if result.get(k) in (None, "", [], {})]
    return {"ok": not missing, "requested": keys, "missing": missing}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case", default="")
    ap.add_argument("--pretty", action="store_true")
    ap.add_argument("--check", action="store_true")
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
