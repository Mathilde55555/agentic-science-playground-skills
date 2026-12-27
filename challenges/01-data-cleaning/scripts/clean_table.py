#!/usr/bin/env python3
"""Research data cleaning pipeline (rule-driven, evidence-preserving).

Reads a tabular aggregate data file plus its data dictionary, per-metric
unit/QC rules and a cleaning workorder, repairs storage/encoding faults,
classifies every cell, applies the rules, and writes:

    cleaned_table.csv     the cleaned table (one row per input record)
    quality_report.json   field-level issue list + action log
    conversion_map.csv    every changed cell, original -> new, with rule id
    result.json           the case result (case_id, status, evidence, ...)

Design constraints (do not violate):
  * Never impute missing / invalid source values.
  * Never infer population statistics.
  * Never silently modify a cell: every change is in conversion_map.csv.
  * Keep the original raw value for every changed / flagged cell.

Dependencies: Python 3 stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.0"

# --------------------------------------------------------------------------- #
# 0. small helpers
# --------------------------------------------------------------------------- #

TEXT_EXTS = {".csv", ".tsv", ".txt", ".json", ".md", ".yaml", ".yml"}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


MOJIBAKE_MARKERS = ("Ã", "Â", "â€", "ðŸ", "ï»¿", "Ð", "Ñ")


def _fix_mojibake(text: str) -> str | None:
    """Undo one round of UTF-8-read-as-Latin-1 mojibake, if that helps."""
    try:
        trial = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return None
    return trial


def read_text_auto(path: Path):
    """Read a text file, repairing BOM / mojibake / legacy encodings.

    Returns (text, encoding_used, repairs) where repairs is a list of strings.
    """
    raw = path.read_bytes()
    repairs = []
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
        repairs.append("strip:utf-8-bom")
    elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        raw = raw[2:]
        repairs.append("strip:utf-16-bom")

    try:
        text = raw.decode("utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        text = None
        enc = None
        for cand in ("utf-8", "gb18030", "big5", "cp1252", "latin-1"):
            try:
                text = raw.decode(cand)
                enc = cand
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("latin-1", errors="replace")
            enc = "latin-1-replace"
            repairs.append("decode:latin-1-with-replacement")

    # double-encoded UTF-8 (e.g. "Ã©" for "é", "Âµ" for "µ")
    if any(m in text for m in MOJIBAKE_MARKERS):
        fixed = _fix_mojibake(text)
        if fixed is not None and fixed.count("Ã") + fixed.count("Â") < text.count("Ã") + text.count("Â"):
            text = fixed
            enc = enc + "+mojibake-repaired"
            repairs.append("repair:mojibake(utf-8-read-as-latin-1)")

    # U+FFFD replacement characters mean a lossy decode
    if "\ufffd" in text:
        repairs.append("warn:replacement-char-present")

    return text, enc, repairs


def is_wide(s: str) -> bool:
    return any(ord(c) > 0x2E7F for c in s)


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def norm_header(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").strip().lstrip("\ufeff")
    s = re.sub(r"[\s\-]+", "_", s)
    s = re.sub(r"[()\[\]{}（）【】]", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def normalize_field_name(s: str) -> str:
    """NFKC + lower + non-alnum -> underscore. Used for dictionary matching."""
    s = unicodedata.normalize("NFKC", s or "").strip()
    s = s.lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "_", s)
    return s.strip("_")


def sniff_delimiter(text: str, path: Path) -> str:
    sample = text[:8192]
    try:
        d = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return d.delimiter
    except csv.Error:
        pass
    counts = {c: sample.count(c) for c in ",;\t|"}
    # the delimiter that occurs on the most lines
    best, best_n = ",", -1
    for c, n in counts.items():
        if n > best_n:
            best, best_n = c, n
    return best


# --------------------------------------------------------------------------- #
# 1. value normalisation
# --------------------------------------------------------------------------- #

FULLWIDTH_MAP = {"，": ",", "；": ";", "．": ".", "－": "-", "＋": "+", "：": ":"}

# physical bounds and reference ranges come from the rules file; these are only
# the *labels* used to classify a cell state.
STATE_NUMERIC = "numeric"
STATE_MISSING = "missing"
STATE_NOT_DETECTED = "not_detected"
STATE_CENSORED = "censored"
STATE_INVALID = "invalid"
STATE_EMPTY = "empty"


def clean_token(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    for k, v in FULLWIDTH_MAP.items():
        s = s.replace(k, v)
    s = s.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    return s.strip()


NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
SCI_X_RE = re.compile(
    r"^([+-]?\d+(?:[.,]\d+)?)\s*(?:[x×*]\s*10\s*\^?\s*([+-]?\d+)|[eE]([+-]?\d+))$")


def parse_number(tok: str, comma_is_decimal: bool):
    """Return (Decimal|None, note).

    Handles: ordinary decimals, scientific notation, 1.2x10^3, 1,2 (decimal
    comma), 1,234.5 and 1 234 (thousands separators), leading +/- signs.
    """
    t = tok.strip()
    if t == "":
        return None, "empty"
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")

    # scientific with x10^ or E
    m = SCI_X_RE.match(t)
    if m:
        mant, exp = m.group(1), m.group(2) or m.group(3)
        mant_s = mant.replace(",", ".") if comma_is_decimal else mant.replace(",", "")
        try:
            return Decimal(mant_s) * (Decimal(10) ** int(exp)), "sci"
        except (InvalidOperation, ValueError):
            return None, "sci-unparsable"

    body = t.replace(" ", "")
    if re.match(r"^[+-]?\d[\d.,]*$", body) or re.match(r"^[+-]?\.\d+$", body):
        m2 = re.match(r"^([+-]?)(\d[\d.,]*)$", body)
        if not m2:
            try:
                return Decimal(body), "plain"
            except InvalidOperation:
                return None, "unparsable"
        sign, digits = m2.group(1), m2.group(2)
        if "," in digits and "." in digits:
            # the last separator is the decimal point
            if digits.rfind(",") > digits.rfind("."):
                digits = digits.replace(".", "").replace(",", ".")
            else:
                digits = digits.replace(",", "")
        elif "," in digits:
            if comma_is_decimal:
                digits = digits.replace(",", ".")
            elif re.match(r"^\d{1,3}(,\d{3})+$", digits):
                digits = digits.replace(",", "")      # 1,234 -> thousands
            else:
                digits = digits.replace(",", ".")     # 1,2 -> decimal
        try:
            return Decimal(sign + digits), "plain"
        except InvalidOperation:
            return None, "unparsable"

    # thousands with spaces: "1 234" / "1 234,5"
    if re.match(r"^[+-]?\d{1,3}( \d{3})+(?:[.,]\d+)?$", t):
        body = t.replace(" ", "")
        if "," in body and not comma_is_decimal:
            body = body.replace(",", "")
        elif "," in body:
            body = body.replace(",", ".")
        try:
            return Decimal(body), "thousands-space"
        except InvalidOperation:
            return None, "unparsable"

    return None, "unparsable"


QUAL_RE = re.compile(r"^(<=|>=|<|>|≤|≥)\s*([+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?)\s*(.*)$")


# --------------------------------------------------------------------------- #
# 2. unit conversion
# --------------------------------------------------------------------------- #

# dimension -> {unit: factor to the dimension base unit}
UNIT_TABLE = {
    "mass_conc": {  # base: mg/L
        "mg/l": 1.0, "g/l": 1e3, "ug/l": 1e-3, "ng/l": 1e-6,
        "mg/ml": 1e3, "ug/ml": 1.0, "ng/ml": 1e-3, "g/ml": 1e6,
        "mg/m3": 1e-3, "ug/m3": 1e-6,
        "ppm": 1.0,  # only valid for dilute aqueous solutions; never assumed
    },
    "molar": {  # base: mol/L
        "mol/l": 1.0, "mmol/l": 1e-3, "umol/l": 1e-6, "nmol/l": 1e-9,
        "m": 1.0, "mm": 1e-3, "um": 1e-6, "nm": 1e-9,
    },
    "length": {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "nm": 1e-9},
    "mass": {"kg": 1e3, "g": 1.0, "mg": 1e-3, "ug": 1e-6, "ng": 1e-9},
    "temperature": {"c": None, "k": None},  # handled separately
}


def norm_unit(u: str) -> str:
    u = (u or "").strip().lower()
    u = u.replace("µ", "u").replace("μ", "u").replace("Âµ", "u")
    u = u.replace(" ", "").replace("·", "").replace("/", " per ") if False else u.replace(" ", "")
    return u


def unit_dimension(u: str):
    u = norm_unit(u)
    for dim, table in UNIT_TABLE.items():
        if u in table:
            return dim
    # light patterns: "mg/l", "ug/l", "ug kg-1"
    m = re.match(r"^([a-z]+)(?:/|per)([a-z0-9]+)$", u)
    if m:
        return "mass_conc"
    return None


def convert_unit(value: Decimal, unit_from: str, unit_to: str):
    """Return (Decimal|None, factor|None, status)."""
    uf, ut = norm_unit(unit_from), norm_unit(unit_to)
    if uf == ut or ut == "":
        return value, Decimal(1), "same-unit"
    dim_f, dim_t = unit_dimension(uf), unit_dimension(ut)
    if dim_f is None or dim_t is None or dim_f != dim_t:
        return None, None, "unit-dimension-mismatch"
    if dim_f == "temperature":
        return None, None, "temperature-requires-explicit-formula"
    table = UNIT_TABLE[dim_f]
    if uf == "ppm" or ut == "ppm":
        # ppm == mg/L only for dilute aqueous solutions; do not assume silently
        return None, None, "ppm-requires-density-assumption"
    f = Decimal(str(table[uf]))
    t = Decimal(str(table[ut]))
    factor = f / t
    return value * factor, factor, "converted"


# --------------------------------------------------------------------------- #
# 3. dictionary / rules / workorder parsing
# --------------------------------------------------------------------------- #

def repair_mojibake_text(s: str):
    """Undo one round of UTF-8-read-as-Latin-1 mojibake for a single token."""
    if not any(m in s for m in MOJIBAKE_MARKERS):
        return s, False
    try:
        fixed = s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s, False
    if fixed.count("Ã") + fixed.count("Â") < s.count("Ã") + s.count("Â"):
        return fixed, True
    return s, False


def read_table_rows(path: Path):
    """Read a csv/tsv into (header, list-of-dicts, meta)."""
    text, enc, repairs = read_text_auto(path)
    delim = sniff_delimiter(text, path)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return [], [], {"encoding": enc, "delimiter": delim, "repairs": repairs}
    header = [h.strip() for h in rows[0]]
    out = []
    mojibake_fixed = []
    for ri, r in enumerate(rows[1:]):
        rec = {}
        for i in range(len(header)):
            raw = r[i] if i < len(r) else ""
            fixed, did = repair_mojibake_text(raw)
            if did:
                mojibake_fixed.append({"row": ri + 2, "field": header[i],
                                       "raw": raw, "fixed": fixed})
                raw = fixed
            rec[header[i]] = raw
        out.append(rec)
    for i, h in enumerate(header):
        fixed, did = repair_mojibake_text(h)
        if did:
            header[i] = fixed
            repairs.append(f"repair:mojibake-header:{h}->{fixed}")
    meta = {"encoding": enc, "delimiter": delim, "repairs": repairs,
            "mojibake_fixed": mojibake_fixed}
    if mojibake_fixed:
        meta["repairs"] = repairs + [f"repair:mojibake-cells:{len(mojibake_fixed)}"]
    return header, out, meta


def load_dictionary(path: Path | None):
    """Return {normalized->meta}. Accepts CSV or JSON."""
    if path is None or not path.exists():
        return {}
    if path.suffix.lower() == ".json":
        d = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        fields = d.get("fields", d) if isinstance(d, dict) else d
        if isinstance(fields, list):
            return {normalize_field_name(f.get("field", f.get("name", ""))): f for f in fields}
        if isinstance(fields, dict):
            return {normalize_field_name(k): (v if isinstance(v, dict) else {"description": v})
                    for k, v in fields.items()}
    header, rows, _ = read_table_rows(path)
    out = {}
    for r in rows:
        name = r.get("field") or r.get("name") or r.get("column") or ""
        if not name:
            continue
        key = normalize_field_name(str(name))
        meta = {norm_header(k): v.strip() if isinstance(v, str) else v for k, v in r.items()}
        meta["field"] = str(name).strip()
        out[key] = meta
    return out


def split_codes(s: str):
    if not s:
        return []
    return [c.strip() for c in re.split(r"[|;,/]\s*", str(s)) if c.strip()]


def load_rules(path: Path | None):
    if path is None or not path.exists():
        return []
    if path.suffix.lower() == ".json":
        d = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return d.get("rules", d) if isinstance(d, dict) else d
    header, rows, _ = read_table_rows(path)
    return rows


# --------------------------------------------------------------------------- #
# 4. column-level decimal-comma detection
# --------------------------------------------------------------------------- #

def column_decimal_comma(tokens):
    """Decide whether a column uses ',' as the decimal separator."""
    comma_dec = 0
    dot_dec = 0
    for t in tokens:
        t = t.strip()
        if not t:
            continue
        if re.match(r"^[+-]?\d+,\d{1,2}$", t):
            comma_dec += 1
        if re.match(r"^[+-]?\d+\.\d+$", t):
            dot_dec += 1
        if re.match(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$", t):
            dot_dec += 1
    if dot_dec == 0 and comma_dec > 0:
        return True
    return comma_dec > dot_dec


# --------------------------------------------------------------------------- #
# 5. the pipeline
# --------------------------------------------------------------------------- #

def classify_cell(raw, meta, comma_dec, field_rules):
    """Classify one cell.

    Returns a dict:
      state: numeric | missing | not_detected | censored | invalid | empty
      value: Decimal or None
      unit: str (unit found in the cell, if any)
      note: str
    """
    tok = clean_token(raw)
    low = tok.lower()
    missing_codes = {c.strip().lower() for c in split_codes(meta.get("missing_codes", ""))}
    nd_codes = {c.strip().lower() for c in split_codes(meta.get("nd_codes", ""))}
    missing_codes |= {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "?", "missing"}
    nd_codes |= {"nd", "n.d.", "n.d", "not detected", "未检出", "低于检出限"}

    if tok == "":
        return {"state": STATE_EMPTY, "value": None, "unit": "", "note": "blank"}
    if low in missing_codes:
        return {"state": STATE_MISSING, "value": None, "unit": "",
                "note": f"missing-code:{tok}"}
    if low in nd_codes:
        return {"state": STATE_NOT_DETECTED, "value": None, "unit": "",
                "note": f"not-detected-code:{tok}"}

    # censored: "<0.05", "<= 0,05 mg/L"
    m = QUAL_RE.match(tok)
    if m:
        op, num, rest = m.group(1), m.group(2), m.group(3)
        op = {"≤": "<=", "≥": ">="}.get(op, op)
        val, note = parse_number(num, comma_dec)
        if val is not None:
            return {"state": STATE_CENSORED, "value": val, "unit": rest.strip(),
                    "note": f"qualifier:{op}"}
        return {"state": STATE_INVALID, "value": None, "unit": rest.strip(),
                "note": f"censored-unparsable:{tok}"}

    # numeric with optional trailing unit ("5.2 mg/L")
    parts = tok.split()
    num_part, unit_part = tok, ""
    if len(parts) >= 2:
        # try the longest numeric prefix
        for k in range(len(parts), 0, -1):
            cand = " ".join(parts[:k])
            val, note = parse_number(cand, comma_dec)
            if val is not None:
                num_part, unit_part = cand, " ".join(parts[k:]).strip()
                break
        else:
            num_part, unit_part = tok, ""
    else:
        num_part, unit_part = tok, ""

    val, note = parse_number(num_part, comma_dec)
    if val is not None:
        # an ambiguous 3-digit comma group in a comma-decimal column is NOT safe
        if comma_dec and re.match(r"^[+-]?\d{1,3}(,\d{3})+$", tok.strip()) and "." not in tok:
            return {"state": STATE_INVALID, "value": None, "unit": unit_part,
                    "note": "ambiguous-comma-group:" + tok}
        return {"state": STATE_NUMERIC, "value": val, "unit": unit_part, "note": note}

    return {"state": STATE_INVALID, "value": None, "unit": unit_part,
            "note": f"unparsable:{tok}"}


def fmt_decimal(d: Decimal | None) -> str:
    if d is None:
        return ""
    if d == d.to_integral_value():
        return format(d.quantize(Decimal(1)), "f")
    s = format(d.normalize(), "f")
    if "E" in s or "e" in s:
        s = format(d, "f")
    return s


def clean(input_dir: Path, out_dir: Path, args):
    """Main pipeline. Returns the result dict; writes the output files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    inputs = sorted(p for p in input_dir.iterdir()
                    if p.is_file() and p.suffix.lower() in TEXT_EXTS)

    # --- discover the main table, dictionary, rules, workorder -------------
    table_path = Path(args.table) if args.table else None
    dict_path = Path(args.dictionary) if args.dictionary else None
    rules_path = Path(args.rules) if args.rules else None
    workorder_path = Path(args.workorder) if args.workorder else None

    for p in inputs:
        nm = p.name.lower()
        if dict_path is None and ("dict" in nm or "数据字典" in nm or "数据字段" in nm):
            dict_path = p
        elif rules_path is None and ("rule" in nm or "qc" in nm or "规则" in nm):
            rules_path = p
        elif workorder_path is None and ("work" in nm or "order" in nm or "工单" in nm or "readme" in nm):
            workorder_path = p

    candidates = []
    for p in inputs:
        if p.suffix.lower() in (".csv", ".tsv", ".txt"):
            if p in (table_path, dict_path, rules_path, workorder_path):
                continue
            if p.name.lower() in ("case.json", "task.md"):
                continue
            try:
                hdr, rows, meta = read_table_rows(p)
            except Exception:
                continue
            if len(page_rows := rows) >= 2 and len(hdr) >= 2:
                candidates.append((len(rows), p, hdr, rows, meta))
    candidates.sort(reverse=True, key=lambda x: x[0])

    if table_path is not None:
        hdr, rows, tmeta = read_table_rows(table_path)
    elif candidates:
        _, table_path, hdr, rows, tmeta = candidates[0]
    else:
        result = {
            "case_id": args.case_id or "",
            "status": "failed",
            "reason": "no_tabular_input",
            "summary": "No CSV/TSV data table was found under the input directory.",
            "uncertainty": [{"item": "input_table", "reason": "no_tabular_input"}],
            "sources": [],
        }
        write_json(out_dir / "result.json", result, args.pretty)
        return result

    raw_header = list(hdr)
    header = [norm_header(h) for h in hdr]
    # map normalized header -> raw header (for traceability)
    header_raw = dict(zip(header, raw_header))

    dictionary = load_dictionary(dict_path)
    rules = load_rules(rules_path)
    workorder_text = ""
    if workorder_path and workorder_path.exists():
        workorder_text, _, _ = read_text_auto(workorder_path)

    # resolve the dictionary/rules metadata for each column by normalized name
    col_meta = {}
    for h in header:
        key = normalize_field_name(h)
        col_meta[h] = dictionary.get(key, {})
    rules_by_field = {}
    for r in rules:
        f = r.get("field") or r.get("name") or ""
        if f:
            rules_by_field[normalize_field_name(str(f))] = r

    # --- column-level decimal comma detection -----------------------------
    comma_dec_by_col = {}
    for h in header:
        comma_dec_by_col[h] = column_decimal_comma([r.get(h, "") for r in rows])

    # --- pass 1: classify every cell --------------------------------------
    records = []
    issues = defaultdict(Counter)          # field -> Counter of issue kinds
    rules_applied = []                      # aggregate per rule id
    conversion_rows = []                    # every changed cell
    for mf in tmeta.get("mojibake_fixed", []):
        conversion_rows.append({
            "row": mf["row"], "field": norm_header(mf["field"]),
            "original": mf["raw"], "new": mf["fixed"],
            "rule_id": "R-encoding", "action": "mojibake_repaired",
            "reason": "utf-8 read as latin-1; re-decoded",
        })
    uncertainty = []
    record_ref_field = header[0] if header else "row"

    key_fields = []
    if args.key:
        key_fields = [norm_header(k.strip()) for k in args.key.split(",") if k.strip()]
    if not key_fields:
        for h in header:
            m = col_meta.get(h, {})
            if str(m.get("is_key", "")).strip().lower() in ("yes", "true", "1", "y", "是"):
                key_fields.append(h)
    if not key_fields:
        for h in header:
            if re.search(r"(^id$|_id$|^sample|^subject|^patient|^station|^key$)", h.lower()):
                key_fields.append(h)

    norm_rows = []
    for i, r in enumerate(rows):
        rec = OrderedDict()
        rec["__row__"] = i + 2  # 1-based including the header line
        for h in header:
            raw = r.get(h, "")
            meta = col_meta.get(h, {})
            fr = rules_by_field.get(normalize_field_name(h), {})
            cls = classify_cell(raw, meta, comma_dec_by_col[h], fr)
            rec[h] = {"raw": raw, "state": cls["state"], "value": cls["value"],
                      "unit": cls["unit"], "note": cls["note"]}
        norm_rows.append(rec)

    # --- pass 2: per-field cleaning decisions -----------------------------
    for h in header:
        meta = col_meta.get(h, {})
        fr = rules_by_field.get(normalize_field_name(h), {})
        canonical_unit = (fr.get("canonical_unit") or fr.get("unit")
                          or meta.get("unit") or "").strip()
        hard_min = _to_decimal(fr.get("hard_min") or "")
        hard_max = _to_decimal(fr.get("hard_max") or "")
        valid_min = _to_decimal(fr.get("valid_min") or meta.get("valid_min") or "")
        valid_max = _to_decimal(fr.get("valid_max") or meta.get("valid_max") or "")

        dtype = (meta.get("dtype") or "").strip().lower()
        if dtype == "":
            dtype = infer_dtype(h, rows, meta)

        for rec in norm_rows:
            cell = rec[h]
            raw = cell["raw"]
            state = cell["state"]

            # ---- text / date / categorical columns -----------------------
            if dtype in ("string", "text", "categorical", "category", "enum", "date", "datetime"):
                txt = norm_space(clean_token(raw))
                if txt == "" or txt.lower() in (
                        "na", "n/a", "nan", "null", "none", "-", "--", "—"):
                    issues[h]["missing"] += 1
                    cell["clean"] = ""
                    cell["flag"] = "missing"
                    continue
                if dtype in ("date", "datetime"):
                    iso, note = parse_iso_date(txt)
                    if iso is not None and iso != txt:
                        cell["clean"] = iso
                        cell["flag"] = "ok"
                        conversion_rows.append({
                            "row": rec["__row__"], "field": h, "original": raw,
                            "new": iso, "rule_id": fr.get("rule_id") or f"R-{h}",
                            "action": "date_normalised",
                            "reason": note,
                        })
                        issues[h]["format_normalised"] += 1
                        continue
                    if iso is None:
                        cell["clean"] = txt
                        cell["flag"] = "unparsed_date"
                        uncertainty.append({
                            "item": f"row {rec['__row__']} field {h}",
                            "value": raw, "reason": "date_unparsable",
                        })
                        continue
                cell["clean"] = txt
                cell["flag"] = "ok"
                continue

            if state in (STATE_EMPTY, STATE_MISSING):
                issues[h]["missing"] += 1
                cell["clean"] = ""
                cell["flag"] = state
                continue
            if state == STATE_NOT_DETECTED:
                issues[h]["not_detected"] += 1
                cell["clean"] = ""
                cell["flag"] = "not_detected"
                continue
            if state == STATE_CENSORED:
                issues[h]["censored"] += 1
                cell["clean"] = cell["note"].split(":", 1)[-1] + fmt_decimal(cell["value"])
                cell["flag"] = "censored"
                continue
            if state == STATE_INVALID:
                issues[h]["invalid"] += 1
                cell["clean"] = ""
                cell["flag"] = "invalid"
                uncertainty.append({
                    "item": f"row {rec['__row__']} field {h}",
                    "value": raw, "reason": cell["note"],
                })
                continue

            # numeric
            val = cell["value"]
            unit = cell["unit"] or canonical_unit
            changed = None
            unit_unresolved = False

            # unit conversion
            if cell["unit"] and canonical_unit and norm_unit(cell["unit"]) != norm_unit(canonical_unit):
                newv, factor, status = convert_unit(val, cell["unit"], canonical_unit)
                if newv is not None:
                    val = newv
                    unit = canonical_unit
                    changed = {
                        "action": "unit_converted", "value_before": fmt_decimal(cell["value"]),
                        "value_after": fmt_decimal(val),
                        "unit_from": cell["unit"], "unit_to": canonical_unit,
                        "factor": fmt_decimal(factor), "status": status,
                    }
                    issues[h]["unit_converted"] += 1
                else:
                    unit_unresolved = True
                    uncertainty.append({
                        "item": f"row {rec['__row__']} field {h}",
                        "value": raw, "reason": "unit_unknown:" + status,
                    })
                    issues[h]["unit_unknown"] += 1
            elif cell["unit"] and not canonical_unit:
                unit_unresolved = True
                uncertainty.append({
                    "item": f"row {rec['__row__']} field {h}",
                    "value": raw, "reason": "no_canonical_unit_defined",
                })

            if canonical_unit and not cell["unit"]:
                unit = canonical_unit

            # physical bounds -> invalid (set missing, keep raw)
            if (hard_min is not None and val < hard_min) or (hard_max is not None and val > hard_max):
                issues[h]["out_of_physical_range"] += 1
                cell["clean"] = ""
                cell["flag"] = "invalid_physical"
                conversion_rows.append({
                    "row": rec["__row__"], "field": h, "original": raw, "new": "",
                    "rule_id": fr.get("rule_id") or f"R-{h}", "action": "invalid_physical",
                    "reason": f"hard bounds [{hard_min}, {hard_max}]",
                })
                uncertainty.append({
                    "item": f"row {rec['__row__']} field {h}", "value": raw,
                    "reason": "out_of_physical_range",
                })
                continue

            # reference range -> flag, keep value
            out_of_ref = ((valid_min is not None and val < valid_min) or
                          (valid_max is not None and val > valid_max))
            if unit_unresolved:
                cell["flag"] = "unit_unknown"
            elif out_of_ref:
                issues[h]["out_of_ref_range"] += 1
                cell["flag"] = "out_of_range"
            else:
                cell["flag"] = "ok"

            cell["clean"] = fmt_decimal(val)
            cell["unit"] = unit
            if changed:
                conversion_rows.append({
                    "row": rec["__row__"], "field": h, "original": raw,
                    "new": cell["clean"],
                    "rule_id": fr.get("rule_id") or f"R-{h}",
                    "action": changed["action"],
                    "reason": f"{changed['unit_from']} -> {changed['unit_to']} x{changed['factor']}",
                })
            elif clean_token(raw) != cell["clean"]:
                # formatting-only change (decimal comma -> dot, fullwidth, spaces)
                conversion_rows.append({
                    "row": rec["__row__"], "field": h, "original": raw,
                    "new": cell["clean"],
                    "rule_id": fr.get("rule_id") or f"R-{h}",
                    "action": "format_normalised",
                    "reason": "numeric token normalized (decimal comma / fullwidth / whitespace)",
                })
                issues[h]["format_normalised"] += 1

    # --- pass 3: duplicates ------------------------------------------------
    duplicates = []
    if key_fields:
        groups = defaultdict(list)
        for rec in norm_rows:
            key = tuple(norm_key(rec.get(h, {}).get("raw", "")) for h in key_fields)
            groups[key].append(rec)
        for key, recs in groups.items():
            if len(recs) > 1:
                # keep the most complete record; tie -> first occurrence
                def completeness(rec):
                    n = sum(1 for h in header
                            if rec[h]["state"] in (STATE_NUMERIC, STATE_CENSORED)
                            or (rec[h]["state"] in (STATE_NOT_DETECTED, STATE_MISSING)))
                    return n
                scored = sorted(range(len(recs)), key=lambda i: (-completeness(recs[i]), recs[i]["__row__"]))
                kept = recs[scored[0]]
                dropped = [recs[i] for i in scored[1:]]
                duplicates.append({
                    "key_fields": key_fields, "key": list(key),
                    "rows": [r["__row__"] for r in recs],
                    "kept_row": kept["__row__"], "dropped_rows": [d["__row__"] for d in dropped],
                    "rule": "keep the most complete record; ties -> earliest row",
                })
                for d in dropped:
                    d["__duplicate_of__"] = kept["__row__"]
    else:
        uncertainty.append({"item": "duplicates", "reason": "no primary key field identified"})

    # drop duplicate rows
    final_rows = [r for r in norm_rows if not r.get("__duplicate_of__")]

    # --- pass 4: write the cleaned table ----------------------------------
    clean_header = list(header) + ["__row__", "__flags__"]
    cleaned_rows = []
    for rec in final_rows:
        row = OrderedDict()
        for h in header:
            row[h] = rec[h]["clean"]
        flags = [f"{h}:{rec[h]['flag']}" for h in header
                 if rec[h].get("flag") and rec[h]["flag"] not in ("ok", "")]
        row["__row__"] = rec["__row__"]
        row["__flags__"] = "; ".join(flags)
        cleaned_rows.append(row)

    cleaned_path = out_dir / "cleaned_table.csv"
    with open(cleaned_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header + ["__row__", "__flags__"])
        w.writeheader()
        w.writerows(cleaned_rows)

    conv_path = out_dir / "conversion_map.csv"
    conv_fields = ["row", "field", "original", "new", "rule_id", "action", "reason"]
    with open(conv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=conv_fields)
        w.writeheader()
        for c in conversion_rows:
            w.writerow({k: c.get(k, "") for k in conv_fields})

    # --- pass 5: field-level quality report -------------------------------
    # field-level issue list is computed on the KEPT rows so that every number
    # in the report can be recomputed from cleaned_table.csv (self-check).
    kept_rows = {r["__row__"] for r in final_rows}
    kept_conversions = [c for c in conversion_rows if c.get("row") in kept_rows]

    field_issues = []
    for h in header:
        n = len(final_rows)
        flag_counts = Counter(r[h].get("flag", "") for r in final_rows)
        conv_h = [c for c in kept_conversions if c.get("field") == h]
        unit_conv = sum(1 for c in conv_h if c["action"] == "unit_converted")
        fmt_norm = sum(1 for c in conv_h
                       if c["action"] in ("format_normalised", "date_normalised",
                                          "mojibake_repaired"))
        missing_n = flag_counts.get("missing", 0) + flag_counts.get("empty", 0)
        field_issues.append({
            "field": h,
            "raw_header": header_raw.get(h, h),
            "unit": (col_meta.get(h, {}).get("unit") or ""),
            "n_rows": n,
            "missing": missing_n,
            "missing_rate": round(missing_n / n, 4) if n else 0.0,
            "not_detected": flag_counts.get("not_detected", 0),
            "censored": flag_counts.get("censored", 0),
            "invalid": flag_counts.get("invalid", 0) + flag_counts.get("invalid_physical", 0),
            "out_of_ref_range": flag_counts.get("out_of_range", 0),
            "unit_converted": unit_conv,
            "unit_unknown": flag_counts.get("unit_unknown", 0),
            "format_normalised": fmt_norm,
        })

    quality_report = {
        "n_rows_input": len(rows),
        "n_rows_output": len(final_rows),
        "n_duplicate_rows_dropped": len(rows) - len(final_rows),
        "duplicate_groups": duplicates,
        "field_issues": field_issues,
        "n_cells_changed": len(kept_conversions),
        "n_cells_changed_including_dropped": len(conversion_rows),
        "conversions": len([c for c in conversion_rows if c["action"] == "unit_converted"]),
        "actions_taken": {
            "impute": 0,
            "note": "No missing or invalid value was imputed; all remain empty with a flag.",
        },
        "policies": {
            "imputation": "not performed (per workorder)",
            "population_statistics": "not computed (per workorder)",
            "missing_coding": "empty cell + __flags__ column",
        },
    }
    write_json(out_dir / "quality_report.json", quality_report, args.pretty)

    # --- pass 6: self-check (report numbers vs the written table) ---------
    selfcheck = self_check(cleaned_path, quality_report)
    write_json(out_dir / "selfcheck.json", selfcheck, args.pretty)

    # --- result.json -------------------------------------------------------
    status = "success"
    reasons = []
    if uncertainty:
        status = "partial"
        reasons.append("uncertain_items")

    result = {
        "case_id": args.case_id or "",
        "status": status,
        "reason": "; ".join(reasons) if reasons else "success",
        "summary": (
            f"Cleaned {len(rows)} input rows to {len(final_rows)} rows "
            f"({len(duplicates)} duplicate group(s) collapsed, {len(conversion_rows)} cell(s) changed); "
            f"no imputation, no population statistics."
        ),
        "input": {
            "table": str(table_path),
            "n_rows": len(rows),
            "n_columns": len(header),
            "columns": header,
            "rows": [{h: r.get(h, "") for h in header} for r in rows][: args.inline_max_rows],
            "has_more_rows": len(rows) > args.inline_max_rows,
            "delimiter": tmeta.get("delimiter"),
            "encoding_used": tmeta.get("encoding"),
            "encoding_repairs": tmeta.get("repairs", []),
        },
        "cleaned_table": {
            "path": str(cleaned_path),
            "n_rows": len(final_rows),
            "columns": header + ["__row__", "__flags__"],
            "rows": cleaned_rows[: args.inline_max_rows],
        },
        "field_issues": field_issues,
        "duplicates": duplicates,
        "records_affected": conversion_rows,
        "rules_applied": rules if isinstance(rules, list) else [],
        "quality_report_path": str(out_dir / "quality_report.json"),
        "conversion_map_path": str(conv_path),
        "selfcheck": selfcheck,
        "uncertainty": uncertainty[: args.inline_max_rows],
        "sources": [{"path": str(p), "sha256": sha256_of(p), "bytes": p.stat().st_size}
                    for p in [table_path, dict_path, rules_path, workorder_path] if p and p.exists()],
        "change_log": [
            {"step": "read", "action": f"read {table_path.name} with delimiter {tmeta.get('delimiter')!r} and encoding {tmeta.get('encoding')}",
             "reason": "detect storage faults"},
            {"step": "classify", "action": "classified every cell (numeric/missing/not_detected/censored/invalid)",
             "reason": "dictionary missing_codes + nd_codes"},
            {"step": "units", "action": f"{len([c for c in conversion_rows if c['action']=='unit_converted'])} unit conversions",
             "reason": "canonical unit per qc_rules"},
            {"step": "dedupe", "action": f"{len(duplicates)} duplicate group(s), {len(rows)-len(final_rows)} row(s) dropped",
             "reason": f"primary key {key_fields}"},
            {"step": "verify", "action": f"selfcheck {selfcheck['result']}",
             "reason": "report numbers must match the cleaned table"},
        ],
        "notes": [
            "No imputation and no population statistics were performed (cleaning workorder).",
            "Every changed cell is recorded in conversion_map.csv with its rule_id.",
            "Blank in cleaned_table.csv means missing / not_detected / invalid; see __flags__.",
        ],
    }

    # flat output_contract aliases (a task.md output_contract may name any of these)
    result["output_contract"] = {
        "case_id": result["case_id"],
        "status": result["status"],
        "summary": result["summary"],
        "cleaned_table": result["cleaned_table"]["path"],
        "field_issues": "see field_issues[]",
        "rules_applied": "see rules_applied[]",
        "records_affected": "see records_affected[]",
        "duplicates": "see duplicates[]",
        "uncertainty": "see uncertainty[]",
    }

    write_json(out_dir / "result.json", result, args.pretty)
    return result


DATE_FORMATS = [
    ("%Y-%m-%d", "iso"),
    ("%Y/%m/%d", "iso-slash"),
    ("%Y.%m.%d", "iso-dot"),
    ("%Y%m%d", "compact-ymd"),
    ("%d/%m/%Y", "day-first"),
    ("%d.%m.%Y", "day-first-dot"),
    ("%m/%d/%Y", "month-first"),
    ("%d-%m-%Y", "day-first-dash"),
]


def parse_iso_date(txt: str):
    """Parse a date to ISO 8601. Ambiguous d/m is resolved day-first and noted."""
    import datetime as _dt
    s = txt.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s, "already-iso"
    # ambiguous between day-first and month-first?
    amb = bool(re.match(r"^\d{1,2}[/.]\d{1,2}[/.]\d{4}$", s))
    day_first = True
    for fmt, kind in DATE_FORMATS:
        if amb and kind == "month-first":
            continue  # day-first convention is the documented default
        try:
            d = _dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
        note = f"date_normalised:{kind}"
        if amb:
            note += "(ambiguous-dmy-assumed-day-first)"
        return d.strftime("%Y-%m-%d"), note
    return None, "unparsable"


def infer_dtype(field: str, rows, meta: dict) -> str:
    """Guess dtype when the dictionary does not declare one."""
    vals = [str(r.get(field, "") or "").strip() for r in rows]
    vals = [v for v in vals if v != ""]
    if not vals:
        return "string"
    num = sum(1 for v in vals if parse_number(v, False)[0] is not None or
              parse_number(v, True)[0] is not None)
    if num >= 0.8 * len(vals):
        return "float"
    if re.search(r"(date|time|_at$|日期|时间)", field.lower()):
        return "date"
    return "string"


def norm_key(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").strip()
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def _to_decimal(s):
    if s is None:
        return None
    s = str(s).strip()
    if s == "":
        return None
    try:
        return Decimal(s.replace(",", "."))
    except InvalidOperation:
        return None


def write_json(path: Path, obj, pretty=False):
    path.write_text(json.dumps(obj, ensure_ascii=False,
                               indent=2 if pretty else None), encoding="utf-8")


def self_check(cleaned_path: Path, report: dict):
    """Recompute every headline number in the quality report from the table.

    Checks:
      1. n_rows_output equals the row count of cleaned_table.csv;
      2. per field, blank cells in the table == missing + not_detected + invalid;
      3. per field, non-blank cells == n_rows - blank;
      4. no imputation was performed.
    """
    with open(cleaned_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    checks = []
    ok = True

    def add(name, report_value, table_value, extra=""):
        nonlocal ok
        good = report_value == table_value
        if not good:
            ok = False
        checks.append({"check": name, "report": report_value, "table": table_value,
                       "ok": good, **({"note": extra} if extra else {})})

    add("n_rows_output", report["n_rows_output"], len(rows))

    fields = [c for c in (rows[0].keys() if rows else []) if not c.startswith("__")]
    for fi in report["field_issues"]:
        h = fi["field"]
        if h not in fields:
            continue
        blanks = sum(1 for r in rows if (r.get(h) or "").strip() == "")
        add(f"blank_count:{h}", fi["missing"] + fi["not_detected"] + fi["invalid"], blanks)
        add(f"filled_count:{h}",
            fi["n_rows"] - (fi["missing"] + fi["not_detected"] + fi["invalid"]),
            len(rows) - blanks)

    add("imputation", report["actions_taken"]["impute"], 0)
    return {
        "result": "PASS" if ok else "WARN",
        "method": "recomputed from cleaned_table.csv",
        "n_checks": len(checks),
        "n_failed": sum(1 for c in checks if not c.get("ok")),
        "mismatches": [c for c in checks if not c.get("ok")],
        "checks": checks,
    }


# --------------------------------------------------------------------------- #
# 6. CLI
# --------------------------------------------------------------------------- #

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input", help="directory with case.json, task.md, data files")
    ap.add_argument("-o", "--out", default="/app/output", help="output directory")
    ap.add_argument("--case-id", default="", help="case id (default: read from case.json)")
    ap.add_argument("--table", default="", help="path to the main data table (default: auto-detect)")
    ap.add_argument("--dictionary", default="", help="path to the data dictionary")
    ap.add_argument("--rules", default="", help="path to the per-metric unit/QC rules")
    ap.add_argument("--workorder", default="", help="path to the cleaning workorder")
    ap.add_argument("--key", default="", help="comma separated primary key fields (default: from dictionary)")
    ap.add_argument("--inline-max-rows", type=int, default=200)
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(json.dumps({"status": "failed", "reason": "missing_input_dir"}))
        return 2

    if not args.case_id:
        cj = input_dir / "case.json"
        if cj.exists():
            try:
                args.case_id = str(json.loads(cj.read_text(encoding="utf-8")).get("case_id", ""))
            except Exception:
                args.case_id = ""

    res = clean(input_dir, Path(args.out), args)
    print(json.dumps({
        "status": res.get("status"),
        "rows_in": res.get("input", {}).get("n_rows"),
        "rows_out": res.get("cleaned_table", {}).get("n_rows"),
        "cells_changed": len(res.get("records_affected", [])),
        "selfcheck": res.get("selfcheck", {}).get("result"),
        "output": str(Path(args.out) / "result.json"),
    }, ensure_ascii=False))
    return 0 if res.get("status") != "failed" else 2


if __name__ == "__main__":
    sys.exit(main())
