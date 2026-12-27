#!/usr/bin/env python3
"""plan_labels.py — build the label plan, lint the text, size and wrap it,
and write the edit prompt for the image model.

    python3 scripts/plan_labels.py --input-dir /input --out /app/work/label_plan

Reads  /input/case.json (+ task.md, optional label table csv) or a hand-made plan
Writes plan.json, label_table.csv, prompt.md, lint.json

Rules encoded here (from the task statement):
  * the replacement text and the language version are GIVEN: never paraphrase,
    never translate beyond the given pairs, never drop a scientific qualifier
    ("±", "n =", "°C", "%", "P <", "95% CI", "SD", ...)
  * symbol/unit lint is advisory: it flags suspicious spellings for the agent to
    confirm against the case text, it does not rewrite the given text
  * layout: wrap on word/character boundaries with CJK line-break rules, keep the
    font as large as the text box allows, never go below the minimum size
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout_metrics as lm  # noqa: E402

VERSION = "1.0"

QUALIFIERS = ["±", "≈", "≤", "≥", "×", "°C", "%", "n =", "n=", "N =", "SD", "SEM",
              "SE", "95% CI", "CI", "P <", "p <", "P =", "p =", "mg/L", "µg/mL",
              "mg/kg", "×10", "log", "ln", "kDa", "rpm", "min", "h"]

SYMBOL_HINTS = [
    (r"(?<![A-Za-z])u(g|mol|L|l|M|m)(?![A-Za-z0-9])", "µg / µmol / µL / µM / µm",
     "micro sign µ (U+00B5) instead of a plain u"),
    (r"(?<![A-Za-z])uM(?![A-Za-z])", "µM", "µM not uM"),
    (r"deg\s*C\b|\boC\b|°\s+C", "°C", "degree sign + C for Celsius"),
    (r"\bmg/l\b|\bmg/ml\b|\bµg/ml\b|\bug/l\b", "mg/L / mg/mL / µg/mL / µg/L",
     "litre is capital L in SI-style units"),
    (r"\s\+/-\s|\+/-", "±", "use the ± sign"),
    (r"(\d)\s*[xX]\s*(\d)", r"\1×\2", "use × (U+00D7) between numbers"),
    (r"\bm/s2\b|\bcm2\b|\bcm3\b|\bm2\b|\bm3\b", "m/s² / cm² / cm³ / m² / m³",
     "exponents should be superscript characters"),
    (r"\bR2\b|\br2\b", "R²", "R² not R2"),
    (r"\bP\s*[<>=]\s*0?\.|[pP][<>=]0?\.", "p < 0.05",
     "italic lower-case p with spaces around the operator"),
    (r"  +", "single space", "double space inside a label"),
]


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or ""))).strip().lower()


def detect_language(case: dict) -> str:
    raw = " ".join(str(case.get(k, "")) for k in
                   ("language", "target_language", "languages", "lang", "version"))
    low = raw.lower()
    if any(k in low for k in ("zh-en", "zh_en", "zh+en", "bilingual", "双语", "中英")):
        return "zh-en"
    if any(k in raw for k in ("中文", "汉语")) or re.search(r"\bzh\b|\bchinese\b", low):
        return "zh"
    if any(k in raw for k in ("英文",)) or re.search(r"\benglish\b", low) or low.strip() == "en":
        return "en"
    return "en"


def pick_labels(case: dict) -> list[dict]:
    """Collect label entries from the many shapes a case file may use."""
    out = []
    for key in ("labels", "label_list", "targets", "edits", "texts", "annotations"):
        if isinstance(case.get(key), list):
            out = case[key]
            break
    if not out and isinstance(case.get("label_table"), list):
        out = case["label_table"]
    norm = []
    for i, item in enumerate(out, start=1):
        if not isinstance(item, dict):
            continue
        def pick(*names):
            for n in names:
                if item.get(n) not in (None, ""):
                    return item[n]
            return None
        old = pick("old", "old_text", "original", "original_text", "src", "before", "from")
        new = pick("new", "new_text", "corrected", "correct", "target", "to", "replacement")
        zh = pick("zh", "chinese", "cn", "zh_text")
        en = pick("en", "english", "en_text")
        if new is None and (zh or en):
            new = en or zh
        norm.append({
            "id": str(pick("id", "label_id", "name") or f"L{i}"),
            "old": None if old is None else str(old),
            "new": None if new is None else str(new),
            "zh": None if zh is None else str(zh),
            "en": None if en is None else str(en),
            "bbox": item.get("bbox") or item.get("box") or item.get("position"),
            "side": item.get("side") or item.get("anchor") or item.get("location"),
            "note": pick("note", "notes", "comment") or "",
            "protected": bool(item.get("protected", False)),
        })
    # a glossary-only case: build labels from en/zh pairs
    if not norm:
        pairs = case.get("bilingual_pairs") or case.get("glossary") or case.get("terms") or []
        for i, p in enumerate(pairs, start=1):
            if isinstance(p, dict) and (p.get("zh") or p.get("en")):
                norm.append({"id": str(p.get("id", f"L{i}")), "old": p.get("old") or p.get("en"),
                             "new": p.get("en") or p.get("zh"), "zh": p.get("zh"),
                             "en": p.get("en"), "bbox": p.get("bbox"),
                             "side": p.get("side"), "note": "", "protected": False})
    for n in norm:
        if n["id"] and " " in n["id"]:
            n["id"] = n["id"].replace(" ", "_")
    return norm


def lint_text(labels: list[dict]) -> dict:
    warnings = []
    for lab in labels:
        for field in ("new", "zh", "en"):
            text = lab.get(field)
            if not text:
                continue
            for pat, suggestion, why in SYMBOL_HINTS:
                m = re.search(pat, text)
                if m:
                    warnings.append({"label": lab["id"], "field": field, "found": m.group(0),
                                     "suggest": suggestion, "why": why, "text": text})
            if text != text.strip():
                warnings.append({"label": lab["id"], "field": field, "found": "leading/trailing space",
                                 "suggest": text.strip(), "why": "trim the label", "text": text})
        if lab.get("old") and lab.get("new"):
            old_tight = re.sub(r"\s+", "", lab["old"])
            new_tight = re.sub(r"\s+", "", lab["new"])
            lost = [q for q in QUALIFIERS
                    if re.sub(r"\s+", "", q) in old_tight
                    and re.sub(r"\s+", "", q) not in new_tight]
            if lost:
                warnings.append({"label": lab["id"], "field": "new", "found": f"qualifier lost: {lost}",
                                 "suggest": "confirm against the given correct text; do NOT drop a "
                                            "qualifier to shorten the label",
                                 "why": "scientific qualifier present in the old label, missing in the new",
                                 "text": lab["new"]})
    return {"n_warnings": len(warnings), "warnings": warnings}


def language_check(labels: list[dict], language: str) -> dict:
    problems = []
    for lab in labels:
        if language == "zh-en":
            if not lab.get("zh") or not lab.get("en"):
                problems.append(f"{lab['id']}: bilingual output needs both zh and en")
        elif language == "zh":
            if not (lab.get("zh") or _looks_chinese(lab.get("new"))):
                problems.append(f"{lab['id']}: Chinese text missing")
        else:
            if not (lab.get("en") or lab.get("new")):
                problems.append(f"{lab['id']}: English text missing")
            elif _looks_chinese(lab.get("en") or lab.get("new")):
                problems.append(f"{lab['id']}: English version contains CJK characters")
    for lab in labels:
        zh = lab.get("zh")
        if language in ("zh", "zh-en") and zh and not _looks_chinese(zh):
            # a symbol-only label (e.g. "k = 0.42 ± 0.03 min⁻¹") is identical in both
            # languages on purpose: only flag when the Chinese line differs from English
            tight = lambda t: re.sub(r"\s+", "", _norm_key(t))  # noqa: E731
            if tight(zh) != tight(lab.get("en") or lab.get("new") or ""):
                problems.append(f"{lab['id']}: zh field has no CJK characters and differs "
                                f"from the English line")
    return {"language": language, "ok": not problems, "problems": problems}


def _looks_chinese(text) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def layout(labels: list[dict], font_spec: dict) -> list[dict]:
    """Attach lines / font size to each label from its bbox (if provided)."""
    start = float(font_spec.get("start_px") or font_spec.get("size_px") or 28)
    minimum = float(font_spec.get("min_px") or max(10.0, start * 0.55))
    out = []
    for lab in labels:
        texts = [("new", lab.get("new"))]
        bbox = lab.get("bbox")
        if isinstance(bbox, dict):
            w = float(bbox.get("w") or bbox.get("width") or 0)
            h = float(bbox.get("h") or bbox.get("height") or 0)
        elif isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            w = float(bbox[2]) - float(bbox[0])
            h = float(bbox[3]) - float(bbox[1])
        else:
            w = h = 0.0
        rec = {"id": lab["id"], "old": lab.get("old"), "new": lab.get("new"),
               "zh": lab.get("zh"), "en": lab.get("en"), "side": lab.get("side"),
               "bbox": bbox}
        if w > 0 and h > 0 and lab.get("new"):
            rec["fit"] = lm.fit_font_size(lab["new"], w, h, start, minimum)
        else:
            rec["fit"] = {"font_px": start, "lines": [lab.get("new") or ""],
                          "n_lines": 1, "fits": None,
                          "note": "no bbox given: keep the original font size as the start value"}
        out.append(rec)
    return out


def build_prompt(case_id: str, language: str, labels: list[dict], layout_rows: list[dict],
                 font_spec: dict, image_name: str | None) -> str:
    lang_text = {"zh": "中文（简体）", "en": "English", "zh-en": "中英双语（中文在上、英文在下）"}[language]
    lines = [
        "You are editing an existing scientific figure. Change ONLY the text of the listed labels.",
        "",
        f"- Case: {case_id}",
        f"- Target language version: {lang_text}",
        f"- Source image: {image_name or 'the attached input figure'}",
        "- Keep the canvas size, aspect ratio, colours, geometry, error bars, legends, tick marks,",
        "  arrows and every relationship between elements exactly as they are.",
        "- Do not add, remove or rearrange any graphic element. Do not change any label that is not listed.",
        "- Copy the target strings character by character (including µ, °, ±, ×, ², ³, subscripts).",
        "  Never paraphrase, abbreviate, translate beyond the given table, or drop a qualifier such as",
        "  ±, n =, °C, %, 95% CI, scale bars and units.",
        "",
        "## Labels to replace (old -> new)",
    ]
    for row in layout_rows:
        lab = next(l for l in labels if l["id"] == row["id"])
        if language == "zh-en":
            new_text = f"{lab.get('zh')}\\n{lab.get('en')}".replace("\\n", " / ")
        elif language == "zh":
            new_text = lab.get("zh") or lab.get("new")
        else:
            new_text = lab.get("en") or lab.get("new")
        old = lab.get("old") or "(new label)"
        it = row.get("fit", {})
        size = it.get("font_px")
        wrap = " / ".join(it.get("lines") or []) if it.get("lines") else new_text
        lines.append(f"{row['id']}: replace \"{old}\" with \"{new_text}\"")
        lines.append(f"    - line break after: {wrap}")
        if size:
            lines.append(f"    - font size: about {size} px (keep the ORIGINAL font family)")
        if lab.get("side"):
            lines.append(f"    - anchor/position: keep it on the {lab['side']} of its element")
        if it.get("fits") is False:
            lines.append("    - NOTE: the text does not fit at the minimum font size; enlarge the "
                         "label area outward or split into two lines, but do not drop any word")
    lines += [
        "",
        "## Bilingual rule (only when the target is zh-en)",
        "- Chinese line first, English line second, same font size, line spacing about 1.2x.",
        "- Keep both lines horizontally aligned to the same anchor as the original label.",
        "",
        "## Output",
        "- One image, same dimensions and aspect ratio as the input, high resolution (>= 2x the",
        "  original pixel size if the model supports super-resolution without changing the layout).",
        "- No extra borders, watermarks, captions or legend changes.",
        f"- Minimum font size: {font_spec.get('min_px', 'keep legible')} px; never below 70% of the original.",
    ]
    return "\n".join(lines)


def write_csv(rows: list[dict], path: Path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "old", "new", "zh", "en", "font_px", "n_lines", "lines", "fits", "side"])
        for r in rows:
            fit = r.get("fit", {})
            w.writerow([r["id"], r.get("old") or "", r.get("new") or "", r.get("zh") or "",
                        r.get("en") or "", fit.get("font_px"), fit.get("n_lines"),
                        " | ".join(fit.get("lines") or []), fit.get("fits"), r.get("side") or ""])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case", default="")
    ap.add_argument("--plan", default="", help="hand-made normalised plan (overrides case parsing)")
    ap.add_argument("-o", "--out", default="/app/work/label_plan")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    in_dir = Path(args.input_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    case_path = Path(args.case) if args.case else in_dir / "case.json"
    case = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(json.dumps({"status": "failed", "reason": f"case.json unreadable: {e}"}))
            return 2

    if args.plan:
        plan_in = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        case_id = plan_in.get("case_id") or case.get("case_id", "unknown")
        language = plan_in.get("language") or detect_language(case)
        labels = plan_in.get("labels", [])
        font_spec = plan_in.get("font", {})
        image = plan_in.get("source_image")
    else:
        case_id = str(case.get("case_id") or case.get("id") or "unknown")
        language = detect_language(case)
        labels = pick_labels(case)
        font_spec = case.get("font") or case.get("font_spec") or {}
        image = case.get("image") or case.get("source_image") or case.get("input_image")

    if not labels:
        res = {"status": "failed", "reason": "no_labels_found",
               "hint": "case.json has no recognisable label list; write a normalised plan.json "
                       "(see templates/plan_template.json) and pass --plan"}
        (out_dir / "plan.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
        print(json.dumps(res, ensure_ascii=False))
        return 2

    lint = lint_text(labels)
    lang = language_check(labels, language)
    rows = layout(labels, font_spec)
    overflow = [r["id"] for r in rows if r.get("fit", {}).get("fits") is False]
    prompt = build_prompt(case_id, language, labels,
                          rows, font_spec, Path(str(image)).name if image else None)

    plan = {"case_id": case_id, "language": language, "source_image": image,
            "font": font_spec, "n_labels": len(labels),
            "labels": rows, "lint": lint, "language_check": lang,
            "overflow": overflow,
            "status": "ok" if (lang["ok"] and not overflow) else "needs_attention"}
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False,
                                                  indent=2 if args.pretty else None),
                                       encoding="utf-8")
    (out_dir / "prompt.md").write_text(prompt, encoding="utf-8")
    write_csv(rows, out_dir / "label_table.csv")
    (out_dir / "lint.json").write_text(json.dumps(lint, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(json.dumps({"status": plan["status"], "language": language,
                      "n_labels": len(labels), "lint_warnings": lint["n_warnings"],
                      "language_problems": len(lang["problems"]),
                      "overflow": overflow,
                      "out": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
