#!/usr/bin/env python3
"""dictionary.py — read the data dictionary that the case supplies, and hold every
column to it.

    python3 scripts/dictionary.py --input-dir /input [--case /input/case.json] --pretty

A data dictionary is the only place that says what a column means: its label, its
unit, its allowed range or category set, which tokens mean "missing", and whether the
field is required.  The pipeline reads it before cleaning, so the rules come from the
case instead of from a guess.

Accepted shapes (auto-detected, first match wins):
  * CSV/TSV with a header (aliases below):  column,label,unit,type,range,values,missing_codes,required,description
  * JSON:  {"fields": [ {...}, ... ]}  or  [ {...}, ... ]
  * case.json keys: "data_dictionary" / "fields" / "dictionary" (path or inline list)

Column aliases are matched case-insensitively in English and Chinese.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ALIASES = {
    "column": {"column", "field", "name", "column_name", "字段", "列名", "变量", "变量名", "key"},
    "label": {"label", "title", "名称", "中文名", "显示名", "alias", "含义", "字段含义"},
    "unit": {"unit", "units", "单位"},
    "type": {"type", "dtype", "数据类型", "类型", "kind"},
    "range": {"range", "allowed_range", "valid_range", "范围", "取值范围", "min_max", "bounds"},
    "min": {"min", "minimum", "最小值", "lower", "low"},
    "max": {"max", "maximum", "最大值", "upper", "high"},
    "values": {"values", "allowed_values", "categories", "levels", "枚举", "允许值", "可选值"},
    "missing_codes": {"missing_codes", "missing", "na_codes", "缺失码", "缺失编码",
                      "missing_tokens", "na_values"},
    "required": {"required", "必填", "mandatory", "nullable"},
    "description": {"description", "note", "notes", "说明", "备注", "comment", "定义"},
}
DICT_NAME_HINTS = ("data_dictionary", "dictionary", "data_dict", "fields", "schema",
                   "codebook", "字段", "数据字典", "变量说明")
_SPLIT = re.compile(r"[;|/,，、\s]+")


def _key_of(name: str) -> str | None:
    n = str(name).strip().lower().replace(" ", "_")
    for key, names in ALIASES.items():
        if n in names:
            return key
    return None


def _parse_range(text) -> tuple[float | None, float | None]:
    if text is None or text == "":
        return None, None
    if isinstance(text, (list, tuple)) and len(text) == 2:
        try:
            return float(text[0]), float(text[1])
        except Exception:
            return None, None
    s = str(text).strip().replace("～", "-").replace("~", "-").replace("至", "-")
    s = s.replace("–", "-").replace("—", "-").replace("－", "-").replace(" ", "")
    num = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
    # one-sided bounds: ">=0", ">0", "<=14", "<14", "min 0", "max 14"
    m = re.fullmatch(rf"(?:>=|≥|>) *({num})", s)
    if m:
        return float(m.group(1)), None
    m = re.fullmatch(rf"(?:<=|≤|<) *({num})", s)
    if m:
        return None, float(m.group(1))
    m = re.fullmatch(rf"min *({num})", s, re.I)
    if m:
        return float(m.group(1)), None
    m = re.fullmatch(rf"max *({num})", s, re.I)
    if m:
        return None, float(m.group(1))
    # "lo-hi" / "lo…hi" / "lo to hi": split first, so the hyphen is never a sign
    m = re.fullmatch(rf"({num}) *[-–—\.至]{{1,2}} *({num})", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.fullmatch(rf"({num}) *, *({num})", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    nums = re.findall(num, s)
    if len(nums) >= 2:
        return float(nums[0]), float(nums[1])
    return None, None


def _parse_values(text) -> list[str]:
    if text is None or text == "":
        return []
    if isinstance(text, (list, tuple)):
        return [str(v).strip() for v in text if str(v).strip()]
    return [v for v in _SPLIT.split(str(text).strip()) if v]


def _parse_missing(text) -> list[str]:
    if text is None or text == "":
        return []
    if isinstance(text, (list, tuple)):
        return [str(v).strip() for v in text]
    return [v for v in re.split(r"[;|/,，\s]+", str(text).strip()) if v]


def _norm_field(row: dict) -> dict | None:
    out = {"column": None, "label": "", "unit": "", "type": "", "min": None, "max": None,
           "values": [], "missing_codes": [], "required": False, "description": "",
           "range_text": ""}
    for raw_key, raw_val in row.items():
        key = _key_of(raw_key)
        if key is None or raw_val is None:
            continue
        val = raw_val.strip() if isinstance(raw_val, str) else raw_val
        if key in ("column", "label", "unit", "type", "description"):
            out[key] = str(val) if val is not None else ""
        elif key == "range":
            out["range_text"] = str(val)
            lo, hi = _parse_range(val)
            if lo is not None:
                out["min"], out["max"] = lo, hi
        elif key == "min":
            try:
                out["min"] = float(val)
            except Exception:
                pass
        elif key == "max":
            try:
                out["max"] = float(val)
            except Exception:
                pass
        elif key == "values":
            out["values"] = _parse_values(val)
        elif key == "missing_codes":
            out["missing_codes"] = _parse_missing(val)
        elif key == "required":
            out["required"] = str(val).strip().lower() in ("1", "true", "yes", "y", "是", "必填", "required")
    if not out["column"]:
        return None
    out["type"] = (out["type"] or "").lower()
    out["label"] = out["label"] or out["column"]
    return out


def _read_csv(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    first = text.splitlines()[0] if text else ""
    delim = max([",", ";", "\t", "|"], key=lambda d: first.count(d)) if first else ","
    rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
    return [r for r in rows if any((v or "").strip() for v in r.values())]


def find_dictionary(input_dir: str | Path, case: dict | None = None) -> dict | None:
    """Locate a dictionary: inline in case.json, or a file in the input directory."""
    input_dir = Path(input_dir)
    case = case or {}
    for key in ("data_dictionary", "dictionary", "fields", "schema"):
        v = case.get(key)
        if isinstance(v, list) and v:
            return {"source": f"case.json:{key}", "fields": [_norm_field(r) for r in v
                                                             if _norm_field(r)]}
        if isinstance(v, str) and v:
            p = Path(v)
            if not p.is_absolute():
                p = input_dir / p
            if p.exists():
                return load_dictionary(p)
    for p in sorted(input_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".csv", ".tsv", ".json"):
            continue
        low = p.stem.lower()
        if any(h in low for h in DICT_NAME_HINTS) and p.name.lower() != "case.json":
            got = load_dictionary(p)
            if got and got.get("fields"):
                return got
    return None


def load_dictionary(path: str | Path) -> dict | None:
    path = Path(path)
    try:
        if path.suffix.lower() == ".json":
            raw = json.loads(path.read_text(encoding="utf-8"))
            rows = raw.get("fields") if isinstance(raw, dict) else raw
            if not isinstance(rows, list):
                return None
        else:
            rows = _read_csv(path)
    except Exception:
        return None
    fields = [f for f in (_norm_field(r) for r in rows) if f]
    if not fields:
        return None
    return {"source": path.name, "format": path.suffix.lower().lstrip("."), "fields": fields}


def coverage(dictionary: dict | None, columns: list[str]) -> dict:
    """Which columns are documented, and which dictionary entries match no column."""
    if not dictionary:
        return {"available": False, "n_fields": 0, "documented": [], "undocumented": list(columns),
                "unused_entries": [], "n_documented": 0, "n_undocumented": len(columns)}
    by_col = {}
    for f in dictionary["fields"]:
        for name in (f["column"], f.get("label")):
            if name:
                by_col[str(name).strip().lower()] = f
    documented, docs = [], {}
    for c in columns:
        f = by_col.get(str(c).strip().lower())
        if f:
            documented.append(c)
            docs[c] = f
    used = {id(v) for v in docs.values()}
    unused = [f["column"] for f in dictionary["fields"] if id(f) not in used]
    return {"available": True, "source": dictionary.get("source"), "n_fields": len(dictionary["fields"]),
            "documented": documented, "undocumented": [c for c in columns if c not in docs],
            "unused_entries": unused, "n_documented": len(documented),
            "n_undocumented": len(columns) - len(documented), "fields_by_column": docs}


def unit_map(cov: dict) -> dict:
    """Dictionary units win over units parsed from the column name."""
    return {c: f.get("unit", "") for c, f in (cov.get("fields_by_column") or {}).items()
            if f.get("unit")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case", default="")
    ap.add_argument("--columns", default="", help="comma separated, to check coverage only")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)
    case = {}
    cpath = Path(args.case) if args.case else Path(args.input_dir) / "case.json"
    if cpath.exists():
        try:
            case = json.loads(cpath.read_text(encoding="utf-8"))
        except Exception:
            case = {}
    d = find_dictionary(args.input_dir, case)
    if not d:
        print(json.dumps({"status": "not_found",
                          "note": "no data dictionary in the input directory or case.json; "
                                  "the pipeline then falls back to its own defaults"},
                         ensure_ascii=False))
        return 1
    out = {"status": "ok", "source": d.get("source"), "n_fields": len(d["fields"]),
           "fields": d["fields"]}
    if args.columns:
        out["coverage"] = coverage(d, [c.strip() for c in args.columns.split(",") if c.strip()])
    print(json.dumps(out, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
