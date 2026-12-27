#!/usr/bin/env python3
"""pipeline.py — one command runs the whole analysis chain and writes a report.

    python3 scripts/pipeline.py --input-dir /input -o /app/output --pretty

Steps (each one recorded in ledger.json with rows in/out and the rules applied):

    import -> align -> clean -> describe -> infer -> figures -> report -> verify

Every step writes its own outputs into /app/output and its state into
/app/work/state.json, so a failed step can be re-run with --resume without
redoing the earlier ones.  The report is assembled by report_builder.Numbers:
numbers are registered with their source path, never typed by hand, and the
verify step checks that each one made it into the report verbatim.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chart_select as cs
import contract_fill as cf  # noqa: E402
import dictionary as dic  # noqa: E402
import figcore as fc  # noqa: E402
import qc as qcmod  # noqa: E402
import report_builder as rb  # noqa: E402
import stats_core as sc  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

VERSION = "2.0"
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "—", "?",
                  "missing", "-999", "-9999", "9999", "nd", "n.d.", "未检测", "未检出"}
_THOUSANDS = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_DEC_COMMA = re.compile(r"^[+-]?\d+,\d+$")
UNIT_PATTERNS = [
    (r"(?:^|_)(mg|ug|\u00b5g|ng|kg|g)_?l$", "{u}/L"),
    (r"(?:^|_)ppm$", "ppm"), (r"(?:^|_)(?:degc|celsius)$", "°C"),
    (r"(?:^|_)pct$", "%"), (r"(?:^|_)(cm|mm|km|m)$", "{u}"),
]


def unit_of(col):
    for pat, tmpl in UNIT_PATTERNS:
        m = re.search(pat, str(col).lower())
        if m:
            return tmpl.format(u=m.group(1) if m.groups() else "")
    return None


def normalize_number_string(v):
    if v is None:
        return v
    t = str(v).strip().replace("\u00a0", " ")
    if _THOUSANDS.match(t):
        t = t.replace(",", "")
    elif _DEC_COMMA.match(t):
        t = t.replace(",", ".")
    return re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)


def read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def normalize_cols(df):
    def norm(c):
        c = unicodedata.normalize("NFKC", str(c)).strip()
        c = re.sub(r"[\s\-]+", "_", c)
        c = re.sub(r"[()\[\]{}]", "", c)
        return re.sub(r"_+", "_", c).strip("_") or "col"
    df = df.copy()
    df.columns = [norm(c) for c in df.columns]
    return df


# --------------------------------------------------------------------------- #
# steps
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# what the case actually asks for (task.md + the file inventory)
# --------------------------------------------------------------------------- #

GROUP_WORDS = ("按", "分组", "group", "grouped", "compare", "比较", "差异", "difference",
               "between", "各组", "不同")
ASK_WORDS = ("?", "？", "how many", "how much", "多少", "是否", "有没有", "which", "哪些",
             "what", "什么", "why", "为什么", "要求", "需要", "请", "比较", "compare",
             "说明", "分析", "判断")


def parse_task_md(text, columns, contract_keys):
    """Read task.md the way a reader would: which columns are named, which sentences
    ask something, which words point at a grouping, which requested outputs are
    mentioned.  Used only to break ties in plan choices and to be quoted in the
    report - it never invents data."""
    text = text or ""
    mentioned = [c for c in columns
                 if re.search(rf"(?<![0-9A-Za-z_]){re.escape(str(c))}(?![0-9A-Za-z_])", text)]
    sentences = [x.strip() for x in re.split(r"[。.!?！？\n;；]", text) if x.strip()]
    group_sentences = [x for x in sentences if any(w.lower() in x.lower() for w in GROUP_WORDS)]
    # a grouping column is the one the sentence sits next to a grouping word with:
    # "按 site_code 分组" / "group by site_code" / "site_code 分组", not every column
    # that happens to appear in the same sentence
    group_cols = []
    for sent in group_sentences:
        low = sent.lower()
        for marker in ("按", "依据", "根据", "by", "分组变量", "group"):
            idx = low.find(marker)
            while idx >= 0:
                tail = sent[idx:]
                cands = [(tail.find(c), c) for c in mentioned if tail.find(c) >= 0]
                if cands:
                    dist, col = min(cands)
                    if dist <= 24 and col not in group_cols:
                        group_cols.append(col)
                    break
                idx = low.find(marker, idx + 1)
    asks = [x for x in sentences if any(w.lower() in x.lower() for w in ASK_WORDS)]
    mentioned_outputs = [k for k in (contract_keys or [])
                         if k and k.lower().replace("_", " ") in text.lower().replace("_", " ")
                         or (k and str(k) in text)]
    return {"n_characters": len(text), "columns_mentioned": mentioned,
            "group_columns_mentioned": group_cols,
            "n_sentences": len(sentences), "n_asks": len(asks),
            "asks": asks[:8], "outputs_mentioned": mentioned_outputs,
            "first_line": (text.strip().splitlines() or [""])[0][:200]}


def file_inventory(input_dir):
    """Every file in the input directory, with what we made of it."""
    inv = []
    for p in sorted(Path(input_dir).iterdir()):
        if not p.is_file():
            continue
        head = p.open("rb").read(16)
        if head[:15] == b"SQLite format 3":
            kind = "sqlite"
        elif p.suffix.lower() in (".csv", ".tsv", ".txt", ".dat"):
            kind = "delimited"
        elif p.suffix.lower() in (".json",):
            kind = "json"
        elif p.suffix.lower() in (".md", ".yaml", ".yml"):
            kind = "document"
        else:
            kind = "unknown"
        inv.append({"file": p.name, "bytes": p.stat().st_size, "kind": kind})
    return inv


def step_import(ctx):
    tables, files, skipped = [], [], []
    # the data dictionary is documentation, not a data table: never analyse it
    dict_src = (dic.find_dictionary(ctx["input_dir"], ctx.get("case") or {}) or {}).get("source")
    dict_path = None
    if dict_src and not str(dict_src).startswith("case.json"):
        for q in ctx["input_dir"].iterdir():
            if q.is_file() and q.name == dict_src:
                dict_path = q
    inventory = file_inventory(ctx["input_dir"])
    inv_kind = {i["file"]: i["kind"] for i in inventory}
    for p in sorted(ctx["input_dir"].iterdir()):
        if not p.is_file():
            continue
        if dict_path is not None and p.name == dict_path.name:
            skipped.append({"file": p.name, "reason": "data dictionary (documentation), not a data table"})
            files.append(p)
            continue
        low = p.name.lower()
        if low in ("case.json", "plan.json", "task.md", "readme.md") or \
                low.endswith((".md", ".yaml", ".yml")):
            files.append(p)                      # documents are read, never parsed as tables
            continue
        files.append(p)
        suf = p.suffix.lower()
        # an unknown extension is sniffed, not rejected: databases start with a magic
        # string, tables start with a delimited header line
        sniffed = inv_kind.get(p.name, "unknown")
        is_table_text = suf in (".csv", ".tsv", ".txt", ".dat") or (sniffed == "delimited")
        if is_table_text:
            try:
                text = read_text(p)
                first = text.splitlines()[0] if text else ""
                cnt = {d: first.count(d) for d in [",", ";", "\t", "|"]}
                delim = max(cnt, key=cnt.get) if max(cnt.values()) > 0 else ","
                df = normalize_cols(pd.read_csv(p, sep=delim, dtype=str, keep_default_na=False))
                if df.shape[0] >= 2 and df.shape[1] >= 2:
                    tables.append({"name": p.name, "df": df, "kind": "csv",
                                   "delimiter": delim, "path": str(p)})
            except Exception as e:
                ctx["errors"].append({"step": "import", "file": p.name, "error": str(e)})
        elif suf in (".sqlite", ".db", ".sqlite3") or sniffed == "sqlite":
            try:
                con = sqlite3.connect(str(p))
                try:
                    # every statement that touched the database is written into the
                    # ledger, so a reviewer can re-run the queries and compare
                    q = "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                    names = [r[0] for r in con.execute(q)]
                    ctx.setdefault("sql_queries", []).append({"file": p.name, "sql": q,
                                                               "rows": len(names),
                                                               "purpose": "list tables/views"})
                    for t in names:
                        q_info = f'PRAGMA table_info("{t}")'
                        info = con.execute(q_info).fetchall()
                        q_rows = f'SELECT * FROM "{t}"'
                        rows = con.execute(q_rows).fetchall()
                        ctx.setdefault("sql_queries", []).append(
                            {"file": p.name, "sql": q_info, "rows": len(info),
                             "purpose": f"declared column types of {t}"})
                        ctx.setdefault("sql_queries", []).append(
                            {"file": p.name, "sql": q_rows, "rows": len(rows),
                             "purpose": f"full scan of {t} (no server-side filter: the "
                                        f"whole table is read, then cleaned in pandas)"})
                        df = normalize_cols(pd.DataFrame(rows, columns=[r[1] for r in info]))
                        if df.shape[0] >= 2 and df.shape[1] >= 2:
                            tables.append({"name": f"{p.name}:{t}", "df": df, "kind": "sqlite",
                                           "path": str(p),
                                           "declared_types": {r[1]: r[2] for r in info},
                                           "n_declared_columns": len(info)})
                finally:
                    con.close()
            except Exception as e:
                ctx["errors"].append({"step": "import", "file": p.name, "error": str(e)})
    # what does the case ask for?  task.md is read for the columns, group hints and
    # the requested outputs; case.json gives the output_contract key names
    task_text = ""
    for cand in ("task.md", "TASK.md", "task.txt", "README.md"):
        if (ctx["input_dir"] / cand).exists():
            try:
                task_text = read_text(ctx["input_dir"] / cand)
            except Exception:
                task_text = ""
            break
    case = ctx.get("case") or {}
    oc = case.get("output_contract") or []
    if isinstance(oc, dict):
        oc = list(oc.keys())
    cols_all = sorted({c for t in tables for c in t["df"].columns})
    ctx["task"] = parse_task_md(task_text, cols_all, oc)
    ctx["task"]["source"] = "task.md" if task_text else "absent"
    if not tables:
        raise RuntimeError("no tabular input found")
    tables.sort(key=lambda t: -len(t["df"]))
    primary = tables[0]
    df = primary["df"]
    schema = {c: {"unit": unit_of(c),
                  "n_unique": int(df[c].nunique(dropna=True)),
                  "example": str(df[c].dropna().iloc[0]) if df[c].notna().any() else None}
              for c in df.columns}
    ctx["tables"] = tables
    ctx["files"] = files
    for t in tables:
        t["df"].to_csv(ctx["work_dir"] / f"raw_{t['name'].replace(':', '_')}.csv", index=False)
    df.to_csv(ctx["work_dir"] / "primary_raw.csv", index=False)
    return {"table": primary["name"], "n_rows": int(len(df)), "n_columns": int(df.shape[1]),
            "tables_found": [t["name"] for t in tables], "schema": schema,
            "declared_types": primary.get("declared_types"),
            "declared_types_all": {t["name"]: t.get("declared_types") for t in tables
                                   if t.get("declared_types")},
            "sql_queries": ctx.get("sql_queries", []),
            "sources_kind": {t["name"]: t["kind"] for t in tables},
            "files_skipped": skipped,
            "inventory": inventory,
            "task": ctx.get("task"),
            "contract_keys_requested": oc}


def step_dictionary(ctx):
    """Read the case's data dictionary and hold every column to it.

    The dictionary is the only authority on meaning: label, unit, allowed range or
    category set, missing codes and requiredness come from the case, not from a guess.
    Units declared here override units parsed out of the column name.
    """
    d = dic.find_dictionary(ctx["input_dir"], ctx.get("case") or {})
    df0 = ctx.get("df") if ctx.get("df") is not None else ctx["tables"][0]["df"]
    cols = list(df0.columns)
    if not d:
        return {"available": False,
                "note": "no data dictionary supplied; the pipeline falls back to its own "
                        "defaults (column names for units, built-in missing tokens)",
                "n_fields": 0, "documented": [], "undocumented": cols,
                "n_documented": 0, "n_undocumented": int(len(cols)),
                "unused_entries": [], "missing_codes": [], "units": {}, "unit_conflicts": []}
    cov = dic.coverage(d, cols)
    missing_codes = sorted({t for f in d["fields"] for t in (f.get("missing_codes") or [])})
    units = dic.unit_map(cov)
    name_units = {c: unit_of(c) for c in cols}
    conflicts = [{"column": c, "name_unit": name_units.get(c), "dictionary_unit": u}
                 for c, u in units.items()
                 if name_units.get(c) and str(name_units[c]).strip().lower() != str(u).strip().lower()]
    ctx["dict_full"] = d
    ctx["units"] = {c: (u or name_units.get(c) or "") for c in cols for u in [units.get(c)]}
    fields = [{k: f.get(k) for k in ("column", "label", "unit", "type", "min", "max",
                                     "values", "missing_codes", "required", "description")}
              for f in d["fields"]]
    return {"available": True, "source": d.get("source"), "format": d.get("format"),
            "n_fields": len(d["fields"]), "fields": fields,
            "documented": cov["documented"], "undocumented": cov["undocumented"],
            "n_documented": cov["n_documented"], "n_undocumented": cov["n_undocumented"],
            "unused_entries": cov["unused_entries"],
            "missing_codes": missing_codes, "units": units, "unit_conflicts": conflicts}


def step_align(ctx):
    """Field alignment across tables: match names, check units, join on a key."""
    tables = ctx["tables"]
    primary = tables[0]
    df = primary["df"].copy()
    mapping, conflicts, joins = [], [], []
    primary_cols = {c.lower(): c for c in df.columns}
    for t in tables[1:]:
        other = t["df"]
        other_cols = {c.lower(): c for c in other.columns}
        shared = sorted(set(primary_cols) & set(other_cols))
        mapping.append({"table": t["name"], "shared_columns": shared,
                        "only_in_primary": sorted(set(primary_cols) - set(other_cols)),
                        "only_in_other": sorted(set(other_cols) - set(primary_cols))})
        # a shared column that is unique in the secondary table becomes a join key
        key = None
        for c in shared:
            pc, oc = primary_cols[c], other_cols[c]
            if other[oc].is_unique and other[oc].notna().all() and len(other) < len(df) * 0.8:
                key = (pc, oc)
                break
        if key is None:
            conflicts.append({"table": t["name"], "reason": "no usable join key (need a "
                              "unique shared column); table kept as an auxiliary source"})
            continue
        pc, oc = key
        # unit conflict check on the key column name
        new_cols = [c for c in other.columns if other_cols.get(c.lower()) != pc
                    and c.lower() not in primary_cols]
        if not new_cols:
            continue
        add = other[[oc] + new_cols].rename(columns={oc: pc})
        before = len(df)
        df = df.merge(add, on=pc, how="left")
        joins.append({"table": t["name"], "key": pc, "added_columns": new_cols,
                      "rows_before": before, "rows_after": int(len(df)),
                      "unmatched": int(df[new_cols[0]].isna().sum())})
    df.to_csv(ctx["work_dir"] / "aligned.csv", index=False)
    ctx["df"] = df
    return {"join_key_mapping": mapping, "joins": joins, "conflicts": conflicts,
            "n_rows": int(len(df)), "n_columns": int(df.shape[1]),
            "columns": list(df.columns)}


def step_clean(ctx):
    df = ctx["df"].copy()
    rep = {"per_column": {}}
    # missing tokens declared by the case's data dictionary join the built-in list
    dict_codes = {str(t).strip().lower() for t in
                  (ctx.get("dictionary", {}) or {}).get("missing_codes", []) if str(t).strip()}
    tokens = MISSING_TOKENS | dict_codes
    rep["missing_tokens"] = sorted(tokens)
    rep["missing_tokens_from_dictionary"] = sorted(dict_codes)
    for c in df.columns:
        s = df[c].astype(str).map(lambda v: unicodedata.normalize("NFKC", v).strip())
        miss = s.str.lower().isin(tokens) | (s == "")
        n_missing = int(miss.sum())
        s2 = s.mask(miss, np.nan)
        numstr = s2.map(normalize_number_string)
        num = pd.to_numeric(numstr, errors="coerce")
        non_null = int(s2.notna().sum())
        n_num = int(num.notna().sum())
        if non_null and n_num >= 0.8 * non_null:
            df[c] = num
            rep["per_column"][c] = {"dtype": "numeric", "n_missing": n_missing,
                                    "n_unparseable": int(non_null - n_num),
                                    "n_separator_normalised": int((s2.notna() & (s2 != numstr)).sum())}
        else:
            df[c] = s2
            rep["per_column"][c] = {"dtype": "categorical", "n_missing": n_missing,
                                    "n_unique": int(s2.nunique(dropna=True))}
    n_before = int(len(df))
    dup = df.duplicated(keep="first")
    rep["n_duplicate_rows"] = int(dup.sum())
    df = df[~dup].reset_index(drop=True)
    rep["n_rows_in"] = n_before
    rep["n_rows_after_dedup"] = int(len(df))
    df.to_csv(ctx["work_dir"] / "cleaned.csv", index=False)
    ctx["df"] = df
    return rep


def step_qc(ctx):
    """Dictionary conformance + outlier flags. Nothing is deleted here."""
    df = ctx["df"]
    d = ctx.get("dict_full")
    cols = list(df.columns)
    if d:
        cov = dic.coverage(d, cols)
        name_units = {c: unit_of(c) for c in cols}
        check = qcmod.validate(df, cov, name_units)
        final_cov = {"n_documented": cov["n_documented"],
                     "n_undocumented": cov["n_undocumented"],
                     "undocumented": cov["undocumented"],
                     "documented": cov["documented"]}
    else:
        final_cov = {"n_documented": 0, "n_undocumented": len(cols),
                     "undocumented": cols, "documented": []}
        check = {"fields_checked": [], "per_column": {}, "violations": [],
                 "n_violations": 0, "rows_affected": 0, "rules": [],
                 "mutated_data": False, "note": "no data dictionary; no constraint check ran"}
    nums = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    flag = qcmod.flag_outliers(df, nums)
    rep = ctx.get("clean", {})
    return {"dictionary_check": check, "outlier_flag": flag, "coverage_final": final_cov,
            "n_rows_in": int(rep.get("n_rows_in", len(df))),
            "n_rows_after": int(len(df)),
            "accounting": {"rows_in": int(rep.get("n_rows_in", len(df))),
                           "duplicates_dropped": int(rep.get("n_duplicate_rows", 0)),
                           "rows_out": int(len(df)),
                           "rows_with_violations": int(check.get("rows_affected", 0)),
                           "rows_with_outliers": int(flag.get("n_flagged_rows", 0)),
                           "rows_removed_by_qc": 0}}


def _numeric(df):
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]


def _group_col(df, task=None):
    mentioned = set((task or {}).get("group_columns_mentioned") or [])
    named = set((task or {}).get("columns_mentioned") or [])
    best = None
    for c in df.columns:
        nu = df[c].nunique(dropna=True)
        if not (2 <= nu <= 8):
            continue
        if pd.api.types.is_numeric_dtype(df[c]):
            v = df[c].dropna().astype(float)
            if v.size and not np.allclose(v.values, np.round(v.values)):
                continue
        vc = df[c].value_counts()
        if (vc >= 2).sum() < 2:
            continue
        is_text = 0 if pd.api.types.is_numeric_dtype(df[c]) else 1
        # a usable grouping factor has >=2 observations in every level: a nearly
        # unique text column (dates, ids) must not win over the real factor
        complete = bool((vc >= 2).all())
        # task.md naming the column next to a grouping word outranks a merely tidy column
        score = (is_text, complete, int(c in mentioned), int(c in named), -len(vc))
        if best is None or score > best[1]:
            best = (c, score)
    return best[0] if best else None


def step_describe(ctx):
    df = ctx["df"]
    group = _group_col(df, ctx.get("task"))
    nums = [c for c in _numeric(df) if c != group]
    # a column that is constant inside every group is a group-level attribute
    # (e.g. joined from a lookup table): keep it in the descriptives, never test it
    group_constant = []
    if group:
        for c in nums:
            sds = [float(pd.to_numeric(g[c], errors="coerce").dropna().std(ddof=1) or 0.0)
                   for _, g in df.groupby(group)]
            if sds and max(sds) == 0.0:
                group_constant.append(c)
    overall = {c: sc.describe(df[c].astype(float).tolist()) for c in nums}
    by_group = {}
    if group:
        for c in nums:
            by_group[c] = {str(lv): sc.describe(sub[c].astype(float).tolist())
                           for lv, sub in df.groupby(group)}
    desc = {"overall": overall, "by_group": by_group}
    (ctx["out_dir"] / "tables").mkdir(exist_ok=True)
    rows = [{"scope": "overall", "variable": c, **{k: v for k, v in d.items()
                                                   if not isinstance(v, dict)}}
            for c, d in overall.items()]
    for c, g in by_group.items():
        rows += [{"scope": f"group={lv}", "variable": c,
                  **{k: v for k, v in d.items() if not isinstance(v, dict)}} for lv, d in g.items()]
    pd.DataFrame(rows).to_csv(ctx["out_dir"] / "tables" / "descriptive.csv", index=False)
    return {"group": group, "variables": nums, "group_constant": group_constant,
            "descriptive": desc}


def step_infer(ctx):
    df = ctx["df"]
    group = ctx.get("describe", {}).get("group")
    nums = ctx.get("describe", {}).get("variables", [])
    comparisons = []
    group_constant = set(ctx.get("describe", {}).get("group_constant", []))
    for c in group_constant:
        comparisons.append({"outcome": c, "group": group, "status": "skipped_group_constant",
                            "note": "列在每个组内取值恒定（多为查表字段），不做组间检验"})
    if group:
        for c in [x for x in nums if x not in group_constant]:
            sub = df[[c, group]].dropna()
            levels = [lv for lv, g in sub.groupby(group) if len(g) >= 2]
            if len(levels) < 2:
                comparisons.append({"outcome": c, "group": group, "status": "insufficient_data"})
                continue
            groups = {str(lv): sub.loc[sub[group] == lv, c].astype(float).tolist()
                      for lv in levels}
            dec = sc.decide_k_group(list(groups.values()))
            if dec.get("chosen") in ("oneway_anova", "welch_anova") and any(
                    sc._sd(v) == 0 for v in groups.values()):
                dec["chosen"] = "kruskal_wallis"
                dec["why"] = (dec.get("why") or "") + "; 某组方差为 0 -> 改用秩检验"
            rec = {"outcome": c, "group": group, "chosen_test": dec.get("chosen"),
                   "why": dec.get("why"), "levels": list(groups),
                   "n_per_group": {k: len(v) for k, v in groups.items()},
                   "assumption_check": dec.get("normality"),
                   "variance_check": dec.get("variance"), "status": "ok"}
            chosen = dec.get("chosen")
            if chosen == "oneway_anova":
                rec["test"] = sc.anova_oneway(list(groups.values()))
                rec["effect_size"] = sc.eta_squared(list(groups.values()))
            elif chosen == "welch_anova":
                rec["test"] = sc.welch_anova(list(groups.values()))
                rec["effect_size"] = sc.eta_squared(list(groups.values()))
            elif chosen == "kruskal_wallis":
                t = sc.kruskal(list(groups.values()))
                rec["test"] = t
                rec["effect_size"] = sc.epsilon_squared_kw(list(groups.values()), t.get("H", 0.0))
            else:
                rec["status"] = "insufficient_data"
            if rec.get("test"):
                ph = sc.posthoc_pairwise(groups, chosen, alpha=0.05)
                rec["posthoc"] = ph
            comparisons.append(rec)
    # robustness: re-run the same test without the rows flagged by the IQR rule
    flag = (ctx.get("qc", {}) or {}).get("outlier_flag", {})
    rows_flagged = set(flag.get("flagged_row_index", []))
    if group and rows_flagged:
        keep = [i for i in range(len(df)) if i not in rows_flagged]
        for rec in comparisons:
            if rec.get("status") != "ok" or not rec.get("test", {}).get("p"):
                continue
            c = rec["outcome"]
            sub2 = df.iloc[keep][[c, group]].dropna()
            g2 = {str(lv): sub2.loc[sub2[group] == lv, c].astype(float).tolist()
                  for lv, g in sub2.groupby(group) if len(g) >= 2}
            if len(g2) < 2 or any(len(v) < 2 for v in g2.values()):
                rec["sensitivity"] = {"n_rows_excluded": len(rows_flagged),
                                      "status": "insufficient_data_after_exclusion"}
                continue
            dec2 = sc.decide_k_group(list(g2.values()))
            chosen2 = dec2.get("chosen")
            if chosen2 in ("oneway_anova", "welch_anova") and any(sc._sd(v) == 0 for v in g2.values()):
                chosen2 = "kruskal_wallis"
            try:
                if chosen2 == "oneway_anova":
                    t2 = sc.anova_oneway(list(g2.values()))
                elif chosen2 == "welch_anova":
                    t2 = sc.welch_anova(list(g2.values()))
                elif chosen2 == "kruskal_wallis":
                    t2 = sc.kruskal(list(g2.values()))
                else:
                    t2 = {}
            except Exception as e:  # noqa: BLE001
                rec["sensitivity"] = {"n_rows_excluded": len(rows_flagged),
                                      "status": f"failed: {type(e).__name__}"}
                continue
            p2 = t2.get("p")
            if p2 is None:
                rec["sensitivity"] = {"n_rows_excluded": len(rows_flagged), "status": "no_p"}
                continue
            p1 = rec["test"]["p"]
            rec["sensitivity"] = {
                "n_rows_excluded": len(rows_flagged), "test": chosen2, "p": p2,
                "p_full_data": p1,
                "conclusion_changes": bool((p1 < 0.05) != (p2 < 0.05)),
                "note": "同一检验在剔除 IQR 规则标记的离群行后重算；结论是否翻转由此判断"}
    pvals = [c["test"]["p"] for c in comparisons if c.get("test", {}).get("p") is not None]
    if pvals:
        adj = sc.adjust_pvalues(pvals, "holm")
        i = 0
        for c in comparisons:
            if c.get("test", {}).get("p") is not None:
                c["p_after_family_correction"] = float(f"{adj[i]:.6g}")
                i += 1
    return {"group_comparisons": comparisons, "correction": "holm", "alpha": 0.05}


def _unit(ctx, col):
    """Dictionary unit wins; otherwise the unit parsed from the column name."""
    return (ctx.get("units") or {}).get(col) or unit_of(col) or ""


def step_figures(ctx):
    df = ctx["df"]
    group = ctx.get("describe", {}).get("group")
    nums = ctx.get("describe", {}).get("variables", [])
    figs = []
    fig_dir = ctx["out_dir"] / "figures"
    fig_dir.mkdir(exist_ok=True)
    font = fc.resolve_font(need_cjk=False)
    fc.apply_theme(8)
    prof = cs.profile(df, group, nums)
    decisions = cs.choose(prof)
    kinds = {d["kind"] for d in decisions}
    if group and nums and "box_panel" in kinds:
        cols = nums[:2]
        w, h = 120 if len(cols) == 2 else 89, 62
        fig, axes = plt.subplots(1, len(cols), figsize=(w * fc.MM, h * fc.MM))
        axes = np.atleast_1d(axes)
        pal = fc.OKABE_ITO
        for i, (ax, c) in enumerate(zip(axes, cols)):
            levels = [str(lv) for lv, g in df.groupby(group) if len(g) >= 2]
            data = [df.loc[df[group].astype(str) == lv, c].astype(float).dropna().tolist()
                    for lv in levels]
            bp = ax.boxplot(data, positions=range(1, len(data) + 1), widths=0.55,
                            patch_artist=True, showfliers=False,
                            medianprops={"color": "black", "lw": 0.9})
            for patch, col in zip(bp["boxes"], pal):
                patch.set_facecolor(col)
                patch.set_alpha(0.35)
                patch.set_edgecolor("black")
                patch.set_linewidth(0.6)
            for k, (d, col) in enumerate(zip(data, pal), start=1):
                rng = np.random.default_rng(sc.SEED + k)
                ax.scatter(k + rng.uniform(-0.12, 0.12, len(d)), d, s=5, color=col,
                           marker=fc.MARKERS[(k - 1) % 8], linewidths=0, alpha=0.75)
            ax.set_xticks(range(1, len(levels) + 1))
            ax.set_xticklabels([f"{lv}\n(n={len(d)})" for lv, d in zip(levels, data)])
            unit = _unit(ctx, c)
            ax.set_ylabel(f"{c} ({unit})" if unit else c)
            ax.set_xlabel(group)
            ax.set_title(f"{chr(65 + i)}  {c} by {group}", loc="left", fontsize=7.5)
            ax.grid(axis="y", lw=0.4, alpha=0.35, ls=":")
        fig.tight_layout(w_pad=1.2)
        files = fc.save_figure(fig, fig_dir, "fig1_box", formats=("pdf", "png"), dpi=300)
        plt.close(fig)
        figs.append({"id": "fig1", "kind": "box_panel", "files": files,
                     "caption": f"**{', '.join(cols)} 按 {group} 的分布** 箱体为四分位距、须为 "
                                f"1.5×IQR，点为原始观测，刻度下标注每组 n。横轴为 {group}，"
                                f"纵轴为变量（含单位）。",
                     "n": {c: len(df) for c in cols}})
    if len(nums) >= 2 and "scatter" in kinds:
        xs, ys = nums[0], nums[1]
        sub = df[[xs, ys]].dropna()
        fig, ax = plt.subplots(figsize=(89 * fc.MM, 65 * fc.MM))
        ax.scatter(sub[xs], sub[ys], s=9, color=fc.OKABE_ITO[0], alpha=0.8,
                   linewidths=0.2, edgecolors="white")
        r = sc.pearson(sub[xs].tolist(), sub[ys].tolist())
        if r.get("status") == "ok":
            m, b = np.polyfit(sub[xs].astype(float), sub[ys].astype(float), 1)
            gl = np.linspace(sub[xs].min(), sub[xs].max(), 50)
            ax.plot(gl, m * gl + b, color="black", ls="--", lw=0.9)
            ax.text(0.02, 0.98, f"Pearson r = {r['r']:.2f}, p = {r['p']:.3g}",
                    transform=ax.transAxes, va="top", fontsize=6.5)
        ax.set_xlabel(f"{xs} ({_unit(ctx, xs)})" if _unit(ctx, xs) else xs)
        ax.set_ylabel(f"{ys} ({_unit(ctx, ys)})" if _unit(ctx, ys) else ys)
        ax.set_title(f"{ys} vs {xs}", loc="left", fontsize=7.5)
        fig.tight_layout()
        files = fc.save_figure(fig, fig_dir, "fig2_scatter", formats=("pdf", "png"), dpi=300)
        plt.close(fig)
        figs.append({"id": "fig2", "kind": "scatter", "files": files,
                     "caption": f"**{ys} 对 {xs} 的散点** 每点为一条记录（n={len(sub)}），"
                                f"虚线为最小二乘拟合，标注 Pearson r 与 p。",
                     "n": {"all": int(len(sub))}})
    if "bar_counts" in kinds:
        cat = next((d["data_shape"].get("category") for d in decisions
                    if d["kind"] == "bar_counts"), None)
        if cat and cat in df.columns:
            vc = df[cat].astype(str).value_counts().sort_index()
            fig, ax = plt.subplots(figsize=(89 * fc.MM, 62 * fc.MM))
            bars = ax.bar(range(len(vc)), vc.values, color=fc.OKABE_ITO[0], width=0.62,
                          edgecolor="black", linewidth=0.6)
            for b, v in zip(bars, vc.values):
                ax.text(b.get_x() + b.get_width() / 2, v, str(int(v)), ha="center",
                        va="bottom", fontsize=6.5)
            ax.set_xticks(range(len(vc)))
            ax.set_xticklabels(list(vc.index), rotation=0, fontsize=6.5)
            ax.set_xlabel(cat)
            ax.set_ylabel("records (n)")
            ax.set_title(f"records per {cat}", loc="left", fontsize=7.5)
            ax.grid(axis="y", lw=0.4, alpha=0.35, ls=":")
            fig.tight_layout()
            files = fc.save_figure(fig, fig_dir, "fig3_bar_counts",
                                   formats=("pdf", "png"), dpi=300)
            plt.close(fig)
            figs.append({"id": "fig3", "kind": "bar_counts", "files": files,
                         "caption": f"**`{cat}` 各水平的记录数** 柱上标注计数（n={int(len(df))}），"
                                    f"用于说明样本构成。",
                         "n": {"all": int(len(df))}})
    return {"figures": figs, "font": font, "chart_selection": {
        "profile": prof, "decisions": decisions,
        "note": "图型由数据形态按 chart_select.RULES 选出，每条决定都带理由与不适用情形"}}


def step_report(ctx):
    clean = ctx.get("clean", {})
    desc = ctx.get("describe", {})
    infer = ctx.get("infer", {})
    figs = ctx.get("figures", {}).get("figures", [])
    align = ctx.get("align", {})
    nums = rb.Numbers()

    n_in = clean.get("n_rows_in", 0)
    n_out = clean.get("n_rows_after_dedup", 0)
    nums.add("n_rows_in", int(n_in), source="cleaning.n_rows_in", label="输入行数")
    nums.add("n_rows_out", int(n_out), source="cleaning.n_rows_after_dedup", label="清洗后行数")
    nums.add("n_dups", int(clean.get("n_duplicate_rows", 0)),
             source="cleaning.n_duplicate_rows", label="去除的重复行")
    n_missing_total = sum(v.get("n_missing", 0) for v in clean.get("per_column", {}).values())
    nums.add("n_missing_total", int(n_missing_total),
             source="cleaning.per_column#sum", label="缺失单元格数")
    nums.add("n_tables", len(align.get("join_key_mapping", [])) + 1,
             source="import.tables_found", label="读入表数")
    dd = ctx.get("dictionary", {}) or {}
    qc = ctx.get("qc", {}) or {}
    nums.add("n_dict_fields", int(dd.get("n_fields", 0) or 0),
             source="data_dictionary.n_fields", label="数据字典字段数")
    nums.add("n_documented", int(dd.get("n_documented", 0) or 0),
             source="data_dictionary.n_documented", label="被数据字典覆盖的列")
    nums.add("n_undocumented", int(dd.get("n_undocumented", 0) or 0),
             source="data_dictionary.n_undocumented", label="数据字典未覆盖的列")
    nums.add("n_violations", int((qc.get("dictionary_check") or {}).get("n_violations", 0) or 0),
             source="quality_control.dictionary_check.n_violations", label="约束违反项")
    nums.add("n_rows_violating",
             int((qc.get("dictionary_check") or {}).get("rows_affected", 0) or 0),
             source="quality_control.dictionary_check.rows_affected", label="涉及约束违反的行")
    nums.add("n_outlier_rows", int((qc.get("outlier_flag") or {}).get("n_flagged_rows", 0) or 0),
             source="quality_control.outlier_flag.n_flagged_rows", label="被标记离群的行")
    nums.add("n_outlier_cells",
             int((qc.get("outlier_flag") or {}).get("n_flagged_cells", 0) or 0),
             source="quality_control.outlier_flag.n_flagged_cells", label="被标记离群的单元格")
    nums.add("n_figures", len(figs), source="figures", label="图件数")

    comps = infer.get("group_comparisons", [])
    nums.add("n_comparisons", len(comps), source="inference.group_comparisons", label="比较数")
    for i, c in enumerate(comps):
        t = c.get("test") or {}
        if t.get("p") is not None:
            nums.add(f"p_{i}", t["p"], "raw",
                     source=f"inference.group_comparisons[{i}].test.p", label=f"{c['outcome']} p")
            stat_key = "F" if t.get("F") is not None else "H"
            nums.add(f"stat_{i}", t.get(stat_key), "raw",
                     source=f"inference.group_comparisons[{i}].test.{stat_key}",
                     label=f"{c['outcome']} 统计量")
        es = c.get("effect_size") or {}
        es_key = ("eta_squared" if es.get("eta_squared") is not None
                  else "epsilon_squared" if es.get("epsilon_squared") is not None else None)
        v = es.get(es_key) if es_key else None
        if v is not None:
            nums.add(f"es_{i}", v, "raw",
                     source=f"inference.group_comparisons[{i}].effect_size.{es_key}",
                     label=f"{c['outcome']} 效应量")
        if c.get("p_after_family_correction") is not None:
            nums.add(f"padj_{i}", c["p_after_family_correction"], "raw",
                     source=f"inference.group_comparisons[{i}].p_after_family_correction",
                     label=f"{c['outcome']} 校正后 p")

    tmpl = ctx["template"]
    for key in ("ALIGNMENT", "CONCLUSIONS", "UNCERTAINTY", "REPRO"):
        tmpl = tmpl.replace("{{" + key + "}}", ctx.get("sections", {}).get(key, ""))
    body = tmpl
    body = body.replace("{{LEDGER_TABLE}}", rb.ledger_table(ctx.get("ledger_view", [])))
    body = body.replace("{{DESCRIPTIVE_TABLE}}", rb.descriptive_table(desc.get("descriptive", {})))
    body = body.replace("{{RESULTS_TABLE}}", rb.results_table(comps))
    body = body.replace("{{FIGURES}}", rb.figure_block(figs))
    body = body.replace("{{DICTIONARY_SECTION}}", ctx.get("sections", {}).get("DICTIONARY", ""))
    body = body.replace("{{QC_SECTION}}", ctx.get("sections", {}).get("QC", ""))
    body = body.replace("{{CHART_CHOICES}}", ctx.get("sections", {}).get("CHART_CHOICES", ""))
    body = body.replace("{{NUMBER_INDEX}}", rb.number_index_table(nums.index()))
    body = body.replace("{{CASE_ID}}", ctx["case_id"])
    body = body.replace("{{PRIMARY_TABLE}}", ctx.get("import", {}).get("table", ""))
    body = body.replace("{{GROUP}}", str(desc.get("group")))
    body = body.replace("{{VARIABLES}}", ", ".join(desc.get("variables", [])))
    body = body.replace("{{ENV}}", f"Python {sys.version.split()[0]} · numpy {np.__version__} · "
                                   f"pandas {pd.__version__} · matplotlib "
                                   f"{__import__('matplotlib').__version__} · seed {sc.SEED}")
    body = nums.render(body)
    (ctx["out_dir"] / "report.md").write_text(body, encoding="utf-8")
    return {"report_path": str(ctx["out_dir"] / "report.md"),
            "n_characters": len(body),
            "numbers": nums.index(),
            "headline": f"{nums.text('n_rows_in')} 行输入、{nums.text('n_rows_out')} 行用于分析，"
                        f"完成 {nums.text('n_comparisons')} 个组间比较。"}


def _summary(ctx):
    return (f"{ctx.get('import', {}).get('table', 'n/a')}: "
            f"{ctx.get('clean', {}).get('n_rows_in', 0)} rows -> "
            f"{ctx.get('clean', {}).get('n_rows_after_dedup', 0)}; "
            f"{len(ctx.get('infer', {}).get('group_comparisons', []))} comparisons; "
            f"{len(ctx.get('figures', {}).get('figures', []))} figures; "
            f"report with {len(ctx.get('report', {}).get('numbers', []))} traceable numbers")


def payload(ctx):
    """The scientific content of result.json (everything except status and the ledger).

    Shared by step_contract (so the contract is filled from the same object that is
    written out) and by main, so the two can never drift apart.
    """
    env = {"python": sys.version.split()[0], "numpy": np.__version__,
           "pandas": pd.__version__,
           "matplotlib": __import__("matplotlib").__version__,
           "seed": sc.SEED, "skill_version": VERSION}
    if ctx.get("t0") is not None:
        env["seconds"] = round(time.time() - ctx["t0"], 2)
    return {
        "import": ctx.get("import"),
        "data_dictionary": ctx.get("dictionary"),
        "alignment": ctx.get("align"),
        "cleaning": ctx.get("clean"),
        "quality_control": ctx.get("qc"),
        "descriptive_statistics": ctx.get("describe", {}).get("descriptive"),
        "inference": ctx.get("infer"),
        "figures": ctx.get("figures", {}).get("figures", []),
        "chart_selection": ctx.get("figures", {}).get("chart_selection"),
        "narrative": {k: (ctx.get("sections") or {}).get(k)
                      for k in ("CONCLUSIONS", "UNCERTAINTY", "ALIGNMENT",
                                "CHART_CHOICES", "REPRO")},
        "report": {"path": "report.md",
                   "n_characters": ctx.get("report", {}).get("n_characters"),
                   "headline": ctx.get("report", {}).get("headline"),
                   "numbers": ctx.get("report", {}).get("numbers", [])},
        "selfcheck": ctx.get("verify"),
        "uncertainty": ctx["uncertainty"] + [
            {"item": "units", "reason": "units parsed from column names only"
                                        if not (ctx.get("dictionary") or {}).get("available")
                                        else "units taken from the data dictionary where declared",
             "needs_human_confirmation": True},
            {"item": "causality", "reason": "associations only, no causal claim"}],
        "errors": ctx["errors"],
        "sources": [{"path": str(p), "bytes": p.stat().st_size} for p in ctx.get("files", [])],
        "environment": env,
        "task": ctx.get("task"),
    }


def step_contract(ctx):
    """Fill every key the case asks for, from what the run already produced.

    A key that exists is left alone; a key that is another name for a section is
    aliased; anything else is generated from report.headline, the comparisons,
    quality control, uncertainty and the ledger.  The provenance of each key is kept
    in result.contract so a reviewer can see what was computed and what was assembled.
    """
    view = {"case_id": ctx["case_id"], "status": "ok", "summary": _summary(ctx)}
    view.update(payload(ctx))
    view["steps"] = ctx.get("ledger_view") or ctx.get("steps") or []
    view["change_log"] = [{"step": x["step"], "action": x["status"]} for x in view["steps"]]
    filled, rep = cf.fill(view, ctx.get("case") or {})
    ctx["contract"] = rep
    ctx["contract_values"] = {k: filled.get(k) for k in rep["filled"]}
    return {"requested": rep["requested"], "n_filled": len(rep["filled"]),
            "generated": rep["generated"], "missing": rep["missing"],
            "rules": [f"{len(rep['requested'])} requested key(s) resolved: "
                      f"{len(rep['requested']) - len(rep['missing'])} filled, "
                      f"{len(rep['generated'])} generated, {len(rep['missing'])} missing"]}


def step_verify(ctx):
    problems = []
    contract = ctx.get("contract") or {}
    if contract.get("missing"):
        problems.append(f"output_contract keys left empty: {contract['missing']}")
    for key, val in (ctx.get("contract_values") or {}).items():
        if val in (None, "", [], {}):
            problems.append(f"contract key '{key}' filled with an empty value")
    clean = ctx.get("clean", {})
    if clean.get("n_rows_in", 0) - clean.get("n_duplicate_rows", 0) != clean.get(
            "n_rows_after_dedup", 0):
        problems.append("ledger arithmetic: rows_in - duplicates != rows_out")
    rep = ctx.get("report", {})
    rp = ctx["out_dir"] / "report.md"
    text = rp.read_text(encoding="utf-8") if rp.exists() else ""
    if not text:
        problems.append("report.md missing or empty")
    numbers_check = rb.verify_report_numbers(text, rep.get("numbers", []))
    if not numbers_check["ok"]:
        problems.append(f"report missing registered numbers: {numbers_check['missing']}")
    # recompute n/mean from the cleaned table
    df = ctx["df"]
    desc = ctx.get("describe", {}).get("descriptive", {}).get("overall", {})
    mismatches = []
    for c, d in list(desc.items())[:6]:
        col = pd.to_numeric(df[c], errors="coerce").dropna()
        if d.get("n") != int(len(col)):
            mismatches.append(f"n:{c}")
        if len(col) and abs(float(col.mean()) - float(d.get("mean") or 0)) > 1e-3:
            mismatches.append(f"mean:{c}")
    if mismatches:
        problems.append(f"descriptive mismatch: {mismatches}")
    for f in ctx.get("figures", {}).get("figures", []):
        for e in f["files"]:
            if not (ctx["out_dir"] / "figures" / e["file"]).exists():
                problems.append(f"missing figure file {e['file']}")
    # QC accounting: nothing may be dropped without being counted
    qc = ctx.get("qc", {}) or {}
    acc = qc.get("accounting", {}) or {}
    if acc:
        if acc.get("rows_in", 0) - acc.get("duplicates_dropped", 0) != acc.get("rows_out", 0):
            problems.append("qc accounting: rows_in - duplicates != rows_out")
        if acc.get("rows_removed_by_qc", 0) != 0:
            problems.append("qc accounting: rows were removed by qc, but the policy is flag-only")
        if acc.get("rows_with_violations", 0) > acc.get("rows_out", 0):
            problems.append("qc accounting: more rows violated constraints than exist")
        if acc.get("rows_with_outliers", 0) > acc.get("rows_out", 0):
            problems.append("qc accounting: more rows flagged as outliers than exist")
    dd = ctx.get("dictionary", {}) or {}
    if dd.get("available"):
        cols = list(ctx["df"].columns)
        n_cols_import = len(ctx.get("import", {}).get("schema", {}) or {})
        if dd.get("n_documented", 0) + dd.get("n_undocumented", 0) != n_cols_import:
            problems.append("dictionary coverage: documented + undocumented != columns read")
        cf = (qc.get("coverage_final") or {})
        if cf and cf.get("n_documented", 0) + cf.get("n_undocumented", 0) != len(cols):
            problems.append("dictionary coverage (after alignment) does not add up")
    sel = ctx.get("figures", {}).get("chart_selection", {}) or {}
    drawn = {f["kind"] for f in ctx.get("figures", {}).get("figures", [])}
    decided = {d["kind"] for d in sel.get("decisions", []) if d.get("figure")}
    if decided - drawn:
        problems.append(f"chart selection decided but not drawn: {sorted(decided - drawn)}")
    for d in sel.get("decisions", []):
        if not d.get("reason"):
            problems.append(f"chart selection without a reason: {d.get('kind')}")
    return {"ok": not problems, "problems": problems,
            "checked": 4 + len(rep.get("numbers", [])) + len(ctx.get(
                "figures", {}).get("figures", []))}


STEPS = [("import", step_import), ("dictionary", step_dictionary), ("align", step_align),
         ("clean", step_clean), ("qc", step_qc), ("describe", step_describe),
         ("infer", step_infer), ("figures", step_figures),
         ("report", step_report), ("contract", step_contract), ("verify", step_verify)]

DEFAULT_TEMPLATE = """# {{CASE_ID}} 分析报告

## 1. 概要

数据表 `{{PRIMARY_TABLE}}` 共 {{n_rows_in}} 行，去重后 {{n_rows_out}} 行用于分析；
读入 {{n_tables}} 张表，缺失单元格 {{n_missing_total}} 个（不填补，按完整病例分析）。
数据字典定义 {{n_dict_fields}} 个字段，覆盖 {{n_documented}} 列、未覆盖 {{n_undocumented}} 列；
约束检查 {{n_violations}} 项违反（涉及 {{n_rows_violating}} 行），
IQR 规则标记 {{n_outlier_rows}} 行离群（不删除）。
以 `{{GROUP}}` 分组，对 {{VARIABLES}} 做假设检查后的组间比较，共 {{n_comparisons}} 个比较，
多重比较采用 Holm 校正；产出 {{n_figures}} 张图。

## 2. 数据与字段对齐

{{ALIGNMENT}}

## 3. 数据字典与字段覆盖

{{DICTIONARY_SECTION}}

## 4. 清洗与步骤台账

{{LEDGER_TABLE}}

## 5. 质量检查：字段约束与离群值

{{QC_SECTION}}

## 6. 描述统计

{{DESCRIPTIVE_TABLE}}

## 7. 统计结果

{{RESULTS_TABLE}}

## 8. 图件与图表选型

{{CHART_CHOICES}}

{{FIGURES}}

## 9. 解释与结论

{{CONCLUSIONS}}

## 10. 不确定性、局限与需要人工确认

{{UNCERTAINTY}}

## 11. 复现说明

{{REPRO}}

## 12. 数字索引（报告中的每个数字与其来源）

{{NUMBER_INDEX}}
"""


def build_extras(ctx):
    """Fill the narrative sections that are not pure tables."""
    clean = ctx.get("clean", {})
    align = ctx.get("align", {})
    infer = ctx.get("infer", {})
    desc = ctx.get("describe", {})
    lines = []
    for j in align.get("joins", []):
        lines.append(f"- 表 `{j['table']}` 以 `{j['key']}` 为主键左连接，新增列 "
                     f"{', '.join(j['added_columns'])}；未匹配 {j['unmatched']} 行。")
    for cf in align.get("conflicts", []):
        lines.append(f"- 表 `{cf['table']}` 未参与连接：{cf['reason']}。")
    if not lines:
        lines.append("- 只有一张可读表，无需跨表对齐。")
    ctx["sections"] = {"ALIGNMENT": "\n".join(lines)}

    dd = ctx.get("dictionary", {}) or {}
    qc = ctx.get("qc", {}) or {}
    dlines = []
    if dd.get("available"):
        dlines.append(f"- 数据字典来源：`{dd.get('source')}`，共 {dd.get('n_fields')} 个字段定义；"
                      f"读入 {len(ctx.get('import', {}).get('schema', {}))} 列，其中 "
                      f"{dd.get('n_documented')} 列有定义，{dd.get('n_undocumented')} 列无定义。")
        if dd.get("undocumented"):
            dlines.append(f"- 未在字典中的列：{', '.join(dd['undocumented'])}（按列名推断单位与类型，"
                          f"结论里按低置信处理）。")
        cf = (qc.get("coverage_final") or {})
        if cf.get("undocumented"):
            dlines.append(f"- 对齐后新增、字典未定义的列：{', '.join(cf['undocumented'])}"
                          f"（多为查表字段，只描述不检验）。")
        if dd.get("unused_entries"):
            dlines.append(f"- 字典中未出现在数据里的字段：{', '.join(dd['unused_entries'])}。")
        if dd.get("missing_codes"):
            dlines.append(f"- 字典声明的缺失码：{', '.join(dd['missing_codes'])}"
                          f"（与内置缺失词表一起转成 NaN，不填补）。")
        if dd.get("units"):
            dlines.append("- 单位取自数据字典：" + ", ".join(f"`{k}`={v}" for k, v in
                                                          list(dd["units"].items())[:12]) + "。")
        for cf in dd.get("unit_conflicts", []):
            dlines.append(f"- 单位冲突：列名写 `{cf['name_unit']}`，字典写 "
                          f"`{cf['dictionary_unit']}`（列 `{cf['column']}`），以字典为准。")
        docs = dd.get("fields", [])[:12]
        rows = ["| 字段 | 含义 | 单位 | 范围/枚举 | 必填 |", "| --- | --- | --- | --- | --- |"]
        for f in docs:
            rng = ([f.get("min"), f.get("max")] if f.get("min") is not None else
                   (", ".join(f.get("values") or []) or "—"))
            rows.append(f"| `{f['column']}` | {f.get('label') or ''} | {f.get('unit') or '—'} | "
                        f"{rng} | {'是' if f.get('required') else '否'} |")
        dlines.append("")
        dlines += rows
    else:
        dlines.append("- **未提供数据字典**：案例输入目录与 `case.json` 里都没有字段定义，"
                      "单位按列名解析、类型按取值推断，这一条已写入不确定性与 `result.json`。")
    ctx["sections"]["DICTIONARY"] = "\n".join(dlines)

    chk = qc.get("dictionary_check", {}) or {}
    flg = qc.get("outlier_flag", {}) or {}
    qlines = []
    qlines.append(f"- 数据字典约束检查：{chk.get('n_violations', 0)} 项违反，"
                  f"涉及 {chk.get('rows_affected', 0)} 行；规则集 "
                  f"{', '.join(chk.get('rules') or []) or '（未提供字典，未执行）'}；"
                  f"**检查不修改数据**（violations 只记录）。")
    for v in (chk.get("violations") or [])[:10]:
        extra = ""
        if v.get("examples"):
            extra = f"，示例 {v['examples']}"
        qlines.append(f"  - `{v['column']}` {v['rule']}：{v['detail']}{extra}")
    qlines.append(f"- 离群值判定规则：{flg.get('rule', {}).get('method', '—')} "
                  f"k={flg.get('rule', {}).get('k', '—')}（{flg.get('rule', {}).get('formula', '')}）；"
                  f"策略 = {flg.get('rule', {}).get('policy', '—')}，"
                  f"共标记 {flg.get('n_flagged_cells', 0)} 个单元格 / "
                  f"{flg.get('n_flagged_rows', 0)} 行，**未删除**。")
    for c, r in (flg.get("per_column") or {}).items():
        if r.get("skipped"):
            qlines.append(f"  - `{c}`：未判定（{r['skipped']}）。")
        elif r.get("n_flagged"):
            qlines.append(f"  - `{c}`：{r['n_flagged']} 个超出 [{r['bounds'][0]}, {r['bounds'][1]}]"
                          f"（Q1={r['q1']}, Q3={r['q3']}, IQR={r['iqr']}），示例 {r.get('examples')}。")
    acc = qc.get("accounting", {}) or {}
    if acc:
        qlines.append(f"- 行数台账（QC 前后）：{acc.get('rows_in')} 行入，"
                      f"去重 {acc.get('duplicates_dropped')} 行 → {acc.get('rows_out')} 行；"
                      f"QC 删除 {acc.get('rows_removed_by_qc')} 行；"
                      f"涉违规 {acc.get('rows_with_violations')} 行、"
                      f"涉离群 {acc.get('rows_with_outliers')} 行。")
    ctx["sections"]["QC"] = "\n".join(qlines)

    sel = ctx.get("figures", {}).get("chart_selection", {}) or {}
    clines = []
    for d in sel.get("decisions", []):
        clines.append(f"- `{d['kind']}`（→ {d.get('figure') or '不出图'}）：{d['reason']}。"
                      f"不适用情形：{d['rule'].get('not_when', '—')}。")
    if not clines:
        clines.append("- 未记录图表选型（figures 步骤未产出决策）。")
    ctx["sections"]["CHART_CHOICES"] = "\n".join(clines)

    concl, unc = [], []
    for i, c in enumerate(infer.get("group_comparisons", [])):
        if c.get("status") == "skipped_group_constant":
            concl.append(f"- `{c['outcome']}`：在每个组内取值恒定（多为查表字段），"
                         f"不做组间检验。")
            continue
        t = c.get("test") or {}
        if t.get("p") is None:
            concl.append(f"- `{c['outcome']}`：样本不足，未做检验。")
            continue
        p = t["p"]
        sig = "差异有统计学意义" if p < 0.05 else "未观察到统计学差异"
        concl.append(f"- `{c['outcome']}`：{c['chosen_test']}，p = {p:.3g}，"
                     f"在 α=0.05 下{sig}（选择依据：{c.get('why')}）。")
        if c.get("posthoc", {}).get("comparisons"):
            n_sig = sum(1 for x in c["posthoc"]["comparisons"]
                        if x.get("significant_after_correction"))
            concl.append(f"  事后两两比较 {len(c['posthoc']['comparisons'])} 对（Holm 校正）中 "
                         f"{n_sig} 对显著。")
    if not concl:
        concl.append("- 没有可执行的组间比较（缺少分组列或每组样本不足）。")
    concl.append("- 以上均为观测数据的关联，不是因果结论；统计显著不等于实际意义。")
    ctx["sections"]["CONCLUSIONS"] = "\n".join(concl)

    for c, v in clean.get("per_column", {}).items():
        if v.get("n_missing"):
            unc.append(f"- `{c}` 有 {v['n_missing']} 个缺失值，按完整病例分析，n 会相应减少。")
        if v.get("n_unparseable"):
            unc.append(f"- `{c}` 有 {v['n_unparseable']} 个值无法解析为数值，已排除并记录。")
    if clean.get("n_duplicate_rows"):
        unc.append(f"- 删除 {clean['n_duplicate_rows']} 条整行重复记录（口径：所有列完全相同）。")
    for cf in align.get("conflicts", []):
        unc.append(f"- {cf['reason']}（表 `{cf['table']}`）。")
    for e in ctx.get("errors", []):
        unc.append(f"- 读取 `{e.get('file')}` 失败：{e.get('error')}。")
    from_pipeline_unc = ctx.get("uncertainty", [])
    unc += [f"- {u}" for u in from_pipeline_unc]
    unc.append("- 单位来自列名解析，未在列名中出现的单位需要人工对照数据字典确认。")
    ctx["sections"]["UNCERTAINTY"] = "\n".join(unc)

    ctx["sections"]["REPRO"] = "\n".join([
        f"- 环境：{ctx['env_line']}",
        "- 命令：`python3 /skills/weekly-skill/scripts/pipeline.py --input-dir /input "
        "-o /app/output --pretty`",
        "- 步骤状态与断点：`/app/work/state.json`、台账 `ledger.json`",
        "- 中间结果：`tables/descriptive.csv`、`figures/*.pdf|png`、`report.md`",
        "- 报告中的每个数字都能在 `result.json` 的 `report.numbers` 里找到来源路径。",
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("-o", "--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--plan", default="")
    ap.add_argument("--resume", action="store_true", help="reuse completed steps from state.json")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--case-id", default="")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    in_dir, out_dir, work_dir = Path(args.input_dir), Path(args.out), Path(args.work)
    for d in (out_dir, out_dir / "tables", out_dir / "figures", work_dir):
        d.mkdir(parents=True, exist_ok=True)

    case = {}
    if (in_dir / "case.json").exists():
        try:
            case = json.loads((in_dir / "case.json").read_text(encoding="utf-8"))
        except Exception:
            case = {}
    ctx = {"input_dir": in_dir, "out_dir": out_dir, "work_dir": work_dir, "case": case,
           "t0": t0,
           "case_id": args.case_id or str(case.get("case_id", "")),
           "errors": [], "uncertainty": [],
           "template": DEFAULT_TEMPLATE}

    state_path = work_dir / "state.json"
    state = {}
    if args.resume and state_path.exists() and not args.force:
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    ledger, skipped = [], []

    def run_steps(steps):
        for name, fn in steps:
            if name in state and state[name].get("status") == "ok" and not args.force:
                ctx[name] = state[name]["output"]
                skipped.append(name)
                ledger.append({**state[name]["ledger"], "status": "ok (resumed)"})
                continue
            started = time.time()
            rows_in = int(len(ctx["df"])) if ctx.get("df") is not None else None
            if rows_in is None and ledger:
                rows_in = ledger[-1].get("rows_out")
            try:
                out = fn(ctx)
                status, error = "ok", None
            except Exception as e:  # record the failure, keep the earlier steps
                out, status, error = {}, "failed", f"{type(e).__name__}: {e}"
                ctx["errors"].append({"step": name, "error": error})
            rows_out = int(len(ctx["df"])) if ctx.get("df") is not None else None
            if rows_out is None and isinstance(out, dict) and out.get("n_rows") is not None:
                rows_out = int(out["n_rows"])
            ledger.append({"step": name, "status": status, "rows_in": rows_in,
                           "rows_out": rows_out,
                           "rows_dropped": (rows_in - rows_out)
                           if (rows_in is not None and rows_out is not None) else None,
                           "rules": _rules_of(name, out),
                           "seconds": round(time.time() - started, 3), "error": error})
            state[name] = {"status": status, "output": out, "ledger": ledger[-1],
                           "error": error}
            ctx[name] = out
            if status == "failed" and name in ("import", "align", "clean", "qc"):
                return False   # later steps depend on this one; stop and report
        return True

    run_steps(STEPS[:8])
    ctx["ledger_view"] = ledger
    ctx["env_line"] = (f"Python {sys.version.split()[0]} · numpy {np.__version__} · pandas "
                       f"{pd.__version__} · matplotlib {__import__('matplotlib').__version__} · "
                       f"seed {sc.SEED}")
    if not any(s["status"] == "failed" for s in ledger):
        build_extras(ctx)          # fills ALIGNMENT / CONCLUSIONS / UNCERTAINTY / REPRO
        run_steps(STEPS[8:])       # report, contract, verify
    if not (out_dir / "report.md").exists():
        # honest partial deliverable: say what broke instead of leaving no report at all
        lines = [f"# {ctx['case_id']} 分析报告（未完成）", "",
                 "## 运行状态", "",
                 "本次运行在下列步骤失败，未生成完整报告：", ""]
        for s in ledger:
            if s["status"] == "failed":
                lines.append(f"- `{s['step']}`: {s.get('error')}")
        lines += ["", "## 已完成的步骤", ""] + [
            f"- `{s['step']}`: {s['status']}" for s in ledger if s["status"] != "failed"]
        lines += ["", "## 需要人工确认", "",
                  "- 检查输入目录是否包含可读的 CSV/TSV/SQLite 表；",
                  "- 确认文件编码与分隔符；确认表至少有 2 行 2 列。"]
        (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "ledger.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2),
                                         encoding="utf-8")

    failed = [s["step"] for s in ledger if s["status"] == "failed"]
    status = "failed" if "import" in failed else ("partial" if (failed or ctx["errors"] or
                                                                ctx["uncertainty"]) else "success")
    result = {
        "case_id": ctx["case_id"],
        "status": status,
        "summary": _summary(ctx),
        "steps": ledger,
        "resumed_steps": skipped,
        **payload(ctx),
        "change_log": [{"step": s["step"], "action": s["status"],
                        "reason": ", ".join(s["rules"]) or "—"} for s in ledger],
        "output_contract": {"case_id": ctx["case_id"], "status": status},
    }

    # the contract is filled from the very object that gets written out
    result, contract_report = cf.fill(result, ctx.get("case") or {})
    if ctx.get("contract_values"):
        for k, v in ctx["contract_values"].items():
            if k not in result or result[k] in (None, "", [], {}):
                result[k] = v
    result["contract"].update(contract_report)

    (out_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2 if args.pretty else None, default=str),
        encoding="utf-8")
    (out_dir / "run.log").write_text("\n".join([
        f"research-pipeline {VERSION}",
        ctx["env_line"],
        "steps: " + ", ".join(f"{s['step']}={s['status']}" for s in ledger),
        f"report numbers: {len(ctx.get('report', {}).get('numbers', []))}",
        f"selfcheck: {ctx.get('verify', {}).get('ok')}",
    ]) + "\n", encoding="utf-8")

    print(json.dumps({"status": status, "steps": [(s['step'], s['status']) for s in ledger],
                      "report": str(out_dir / "report.md"),
                      "numbers": len(ctx.get('report', {}).get('numbers', []))},
                     ensure_ascii=False))
    return 0 if status != "failed" else 2


def _rules_of(name, out):
    if name == "import":
        return [f"read {out.get('tables_found')} table(s)"]
    if name == "dictionary":
        return [f"{out.get('n_fields', 0)} field definition(s) read",
                f"{out.get('n_documented', 0)} of "
                f"{out.get('n_documented', 0) + out.get('n_undocumented', 0)} columns documented"]
    if name == "qc":
        c = out.get("dictionary_check", {})
        f = out.get("outlier_flag", {})
        return [f"{c.get('n_violations', 0)} constraint violation(s) (flag only)",
                f"{f.get('n_flagged_rows', 0)} row(s) flagged as outliers (kept)"]
    if name == "align":
        return [f"{len(out.get('joins', []))} join(s)",
                f"{len(out.get('conflicts', []))} unmapped table(s)"]
    if name == "clean":
        return [f"missing tokens -> NaN ({out.get('n_duplicate_rows', 0)} duplicate rows dropped)",
                "separator conventions resolved explicitly",
                f"{len(out.get('missing_tokens_from_dictionary', []))} missing code(s) from the dictionary"]
    if name == "describe":
        return ["descriptive statistics, no imputation"]
    if name == "infer":
        return ["Shapiro + Levene decide the test", "Holm correction across the family"]
    if name == "figures":
        kinds = [d["kind"] for d in (out.get("chart_selection", {}) or {}).get("decisions", [])]
        return [f"chart types chosen by rules: {', '.join(kinds) or 'none'}",
                "vector PDF + 300 dpi PNG"]
    if name == "report":
        return ["numbers injected from the registry, not typed"]
    if name == "verify":
        return ["ledger arithmetic, report numbers, recomputation"]
    return []


if __name__ == "__main__":
    sys.exit(main())
