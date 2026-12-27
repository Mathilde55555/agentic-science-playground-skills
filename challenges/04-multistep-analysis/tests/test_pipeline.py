#!/usr/bin/env python3
"""Unit tests for report_builder.py and the pipeline's number contract."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pandas as pd  # noqa: E402
import chart_select as cs  # noqa: E402
import dictionary as dic  # noqa: E402
import qc as qcmod  # noqa: E402
import contract_fill as cf  # noqa: E402
import pipeline as pl  # noqa: E402
import report_builder as rb  # noqa: E402
import verify_pipeline as vp  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


print("number registry")
n = rb.Numbers()
n.add("n_rows_in", 37, source="cleaning.n_rows_in")
n.add("p_0", 2.25165e-09, "raw", source="inference.group_comparisons[0].test.p")
n.add("es_0", 0.7119, "raw", source="inference.group_comparisons[0].effect_size.eta_squared")
n.add("mean", 7.199143, "{:.3f}", source="descriptive.overall.pH.mean")
n.add("missing", None, "raw", source="x")
check("int renders as int", n.text("n_rows_in") == "37", n.text("n_rows_in"))
check("raw keeps full precision", n.text("p_0") == "2.25165e-09", n.text("p_0"))
check("raw float", n.text("es_0") == "0.7119", n.text("es_0"))
check("formatted float", n.text("mean") == "7.199", n.text("mean"))
check("None -> NA", n.text("missing") == "NA", n.text("missing"))
check("template substitution", n.render("a={{n_rows_in}}, b={{es_0}}") == "a=37, b=0.7119")
try:
    n.render("{{not_registered}}")
    check("unknown placeholder raises", False)
except KeyError:
    check("unknown placeholder raises", True)

print("report number verification")
items = n.index()
body = "# 报告\n\n共 37 行，p = 2.25165e-09，eta2 = 0.7119，mean = 7.199，缺失 NA。\n"
body += rb.INDEX_MARKER + "\n\n| key | 37 | 2.25165e-09 |\n"
ok = rb.verify_report_numbers(body, items)
check("all numbers found in body", ok["ok"], ok)
bad_body = body.replace("2.25165e-09", "0.000000002")
bad = rb.verify_report_numbers(bad_body, items)
check("missing number detected", not bad["ok"], bad)

print("ledger and table rendering")
led = [{"step": "import", "status": "ok", "rows_in": None, "rows_out": 37, "rows_dropped": None,
        "rules": ["read 2 table(s)"]},
       {"step": "clean", "status": "ok", "rows_in": 37, "rows_out": 36, "rows_dropped": 1,
        "rules": ["drop duplicates"]}]
tbl = rb.ledger_table(led)
check("ledger table has header", tbl.startswith("| 步骤 |")) 
check("ledger renders None as dash", "| — |" in tbl, tbl)
check("ledger rows present", tbl.count("\n") == 3, tbl)
res_tbl = rb.results_table([
    {"outcome": "pH", "chosen_test": "oneway_anova",
     "test": {"F": 39.5, "df1": 2, "df2": 32, "p": 1e-9},
     "effect_size": {"eta_squared": 0.71}, "p_after_family_correction": 3e-9},
    {"outcome": "elev", "status": "skipped_group_constant"}])
check("results table shows F and eta2", "F(2, 32) = 39.5" in res_tbl and "η² = 0.71" in res_tbl,
      res_tbl)
check("skipped column labelled", "组内恒定" in res_tbl, res_tbl)
desc_tbl = rb.descriptive_table({"overall": {"pH": {"n": 35, "n_missing": 1, "mean": 7.2,
                                                    "sd": 0.5, "median": 7.2, "q1": 6.8,
                                                    "q3": 7.6}}})
check("descriptive table row", "| pH | 35 | 1 | 7.2 |" in desc_tbl, desc_tbl)
figs = rb.figure_block([{"id": "fig1", "kind": "box_panel",
                         "files": [{"file": "fig1_box.pdf"}], "caption": "caption text"}])
check("figure block has id and caption", "**fig1**" in figs and "caption text" in figs, figs)
idx_tbl = rb.number_index_table(items)
check("number index lists sources", "cleaning.n_rows_in" in idx_tbl, idx_tbl)


print("data dictionary")
check("range '0-14' parses to (0, 14)", dic._parse_range("0-14") == (0.0, 14.0),
      dic._parse_range("0-14"))
check("range '0 – 2000' parses", dic._parse_range("0 – 2000") == (0.0, 2000.0))
check("range '>= 0' is lower-bounded only", dic._parse_range(">= 0") == (0.0, None))
check("range '<=14' is upper-bounded only", dic._parse_range("<=14") == (None, 14.0))
check("range '0 至 14' parses", dic._parse_range("0 至 14") == (0.0, 14.0))
check("empty range -> (None, None)", dic._parse_range("") == (None, None))
check("values split on ;", dic._parse_values("N;S;W") == ["N", "S", "W"])
check("values split on Chinese enumerators", dic._parse_values("低、中、高") == ["低", "中", "高"])
td = Path(tempfile.mkdtemp())
(td / "data_dictionary.csv").write_text(
    "字段,含义,单位,取值范围,允许值,缺失码,必填\n"
    "site_code,样点,,,N|S|W,NA,是\n"
    "pH,酸碱度,SU,0-14,,NA;-999,否\n", encoding="utf-8")
d = dic.load_dictionary(td / "data_dictionary.csv")
check("Chinese header aliases are recognised", d and len(d["fields"]) == 2, d)
check("Chinese alias maps column", d["fields"][0]["column"] == "site_code")
check("Chinese alias maps required", d["fields"][0]["required"] is True)
check("Chinese alias maps range", (d["fields"][1]["min"], d["fields"][1]["max"]) == (0.0, 14.0))
case = {"data_dictionary": [{"column": "a", "unit": "mg/L", "range": "0-5"}]}
d2 = dic.find_dictionary(td, case)
check("inline dictionary in case.json is read", d2["source"] == "case.json:data_dictionary")
cov = dic.coverage(d, ["site_code", "pH", "extra_col"])
check("coverage counts documented columns", cov["n_documented"] == 2, cov["n_documented"])
check("coverage lists undocumented columns", cov["undocumented"] == ["extra_col"])
check("coverage lists unused dictionary entries", cov["unused_entries"] == [])
check("units come from the dictionary", dic.unit_map(cov) == {"pH": "SU"}, dic.unit_map(cov))
check("no dictionary -> coverage not available",
      dic.coverage(None, ["a"])["n_undocumented"] == 1)

print("dictionary conformance (qc.validate)")
frame = pd.DataFrame({"site_code": ["N", "S", "X", None], "pH": [7.0, 15.4, -1.0, 7.2],
                      "note": ["a", "b", "c", "d"]})
cov2 = dic.coverage(d, list(frame.columns))
rep = qcmod.validate(frame, cov2, {"pH": "pH"})
kinds = {v["rule"] for v in rep["violations"]}
check("out-of-range values are reported", "out_of_range" in kinds, rep["violations"])
check("values outside the allowed set are reported", "out_of_domain" in kinds, rep["violations"])
check("a missing required field is reported", "required_missing" in kinds, rep["violations"])
check("violations carry counts", all(isinstance(v["n"], int) and v["n"] > 0
                                     for v in rep["violations"]))
check("validate never mutates the data",
      frame["pH"].tolist()[1] == 15.4 and rep["mutated_data"] is False)
check("out-of-range count is right",
      [v["n"] for v in rep["violations"] if v["column"] == "pH" and v["rule"] == "out_of_range"] == [2],
      rep["violations"])
check("fields without a dictionary entry are not checked",
      "note" not in rep["fields_checked"])

print("outlier flagging")
big = pd.DataFrame({"x": list(range(1, 21)) + [500.0]})
fl = qcmod.flag_outliers(big, ["x"])
check("an extreme value is flagged", fl["n_flagged_cells"] == 1, fl["per_column"]["x"])
check("the flagged row index is recorded", fl["flagged_row_index"] == [20])
check("the rule is Tukey IQR 1.5", fl["rule"]["method"] == "tukey_iqr" and fl["rule"]["k"] == 1.5)
check("the policy is flag, not remove", fl["rule"]["policy"] == "flag_not_remove")
check("bounds are reported", fl["per_column"]["x"]["bounds"][0] < 500)
check("a small column is skipped with a reason",
      qcmod.flag_outliers(pd.DataFrame({"y": [1.0, 2.0, 3.0]}), ["y"])["per_column"]["y"]["n_flagged"] == 0)
check("a constant column is skipped with a reason",
      "IQR is 0" in qcmod.flag_outliers(pd.DataFrame({"z": [5.0] * 12}), ["z"])["per_column"]["z"]["skipped"])
check("rows are not dropped", len(big) == 21)

print("chart selection")
prof = cs.profile(pd.DataFrame({"g": ["a"] * 5 + ["b"] * 5, "v": list(range(10)),
                                "w": list(range(10))}), "g")
dec = cs.choose(prof)
kinds = [x["kind"] for x in dec]
check("box panel chosen for a grouped numeric outcome", "box_panel" in kinds, kinds)
check("scatter chosen for two numeric columns", "scatter" in kinds, kinds)
check("every decision carries a reason", all(x["reason"] for x in dec))
check("every decision states when it is wrong", all(x["rule"].get("not_when") for x in dec))
prof2 = cs.profile(pd.DataFrame({"cat": ["a", "b", "a", "c"]}))
dec2 = cs.choose(prof2)
check("counts bar chosen when there is no numeric outcome",
      dec2[0]["kind"] == "bar_counts", [x["kind"] for x in dec2])
prof3 = cs.profile(pd.DataFrame({"cat": [f"l{i}" for i in range(15)],
                                 "v": range(15)}))
check("a 15-level category does not become a bar chart",
      all(x["kind"] != "bar_counts" for x in cs.choose(prof3)))
prof4 = cs.profile(pd.DataFrame({"g": ["a", "a", "b"], "v": [1.0, 2.0, 3.0]}), "g")
check("a level with one observation blocks the box panel",
      all(x["kind"] != "box_panel" for x in cs.choose(prof4)),
      [x["kind"] for x in cs.choose(prof4)])


print("task.md reading")
cols = ["sample_id", "site_code", "pH", "hardness_mg_L"]
task = ("这份记录按 site_code 分组比较 pH 与 hardness_mg_L 的差异。\n"
        "数据里有重复和 -999，请说明怎么处理。\n"
        "output: answer, conclusions")
tk = pl.parse_task_md(task, cols, ["answer", "conclusions", "figures"])
check("columns named in task.md are found", set(tk["columns_mentioned"]) == {"site_code", "pH", "hardness_mg_L"}, tk["columns_mentioned"])
check("grouping column recognised next to a grouping word", tk["group_columns_mentioned"] == ["site_code"], tk["group_columns_mentioned"])
check("sentences are split into asks", tk["n_asks"] >= 2, tk["asks"])
check("requested outputs mentioned are matched", set(tk["outputs_mentioned"]) == {"answer", "conclusions"}, tk["outputs_mentioned"])
check("empty task gives an empty analysis", pl.parse_task_md("", cols, [])["n_asks"] == 0)
tcheck = {"group_columns_mentioned": ["site_code"], "columns_mentioned": ["site_code"]}
import pandas as pd  # noqa: E402
df_g = pd.DataFrame({"site_code": ["A", "A", "B", "B", "C", "C"],
                     "sampling_date": [f"2021-01-0{i}" for i in range(1, 6)] + ["2021-01-06"],
                     "pH": [7.0, 7.2, 7.1, 7.3, 6.9, 7.4]})
check("task.md grouping column wins the tie", pl._group_col(df_g, tcheck) == "site_code",
      pl._group_col(df_g, tcheck))
check("without a hint the complete factor is still chosen", pl._group_col(df_g, {}) == "site_code",
      pl._group_col(df_g, {}))

print("file inventory")
inv_dir = Path(tempfile.mkdtemp())
(inv_dir / "a.csv").write_text("x,y\n1,2\n")
(inv_dir / "b.md").write_text("# notes\n")
inv = {i["file"]: i for i in pl.file_inventory(inv_dir)}
check("csv recognised", inv["a.csv"]["kind"] == "delimited", inv)
check("markdown recognised as a document", inv["b.md"]["kind"] == "document")
check("size recorded", inv["a.csv"]["bytes"] > 0)

print("contract keys")
check("list contract", cf._contract_keys({"output_contract": ["a", "b"]}) == ["a", "b"])
check("dict contract uses the key names", cf._contract_keys({"output_contract": {"answer": "x", "n": 2}}) == ["answer", "n"])
check("list of dicts contract", cf._contract_keys({"output_contract": [{"name": "answer"}, {"key": "figures"}]}) == ["answer", "figures"])
check("duplicates collapsed", cf._contract_keys({"output_contract": ["a", "a", "b"]}) == ["a", "b"])
check("tolerant of missing contract", cf._contract_keys({}) == [])

fake = {
    "case_id": "x1", "status": "success", "summary": "tbl: 10 rows -> 9; 1 comparisons",
    "report": {"headline": "10 行输入、9 行用于分析。",
               "numbers": [{"key": "n_rows_in", "value": 10, "text": "10",
                            "source": "cleaning.n_rows_in"}]},
    "inference": {"group_comparisons": [
        {"outcome": "pH", "group": "site", "status": "ok", "chosen_test": "kruskal_wallis",
         "test": {"H": 7.5, "df": 2, "p": 0.02}, "effect_size": {"epsilon_squared": 0.42}}]},
    "uncertainty": [{"item": "units", "reason": "parsed from column names",
                     "needs_human_confirmation": True}],
    "steps": [{"step": "import", "status": "ok", "rules": ["read 1 table"]},
              {"step": "report", "status": "ok", "rules": ["26 numbers"]}],
    "environment": {"seed": 20240101, "skill_version": "2.0"},
    "sources": [{"path": "/input/t.csv", "bytes": 10}],
    "data_dictionary": {"available": False},
    "quality_control": {"dictionary_check": {"n_violations": 0}},
    "figures": [{"id": "fig1", "kind": "box_panel", "files": ["fig1.pdf"]}],
}
case = {"output_contract": ["case_id", "conclusions", "answer", "questions", "methods",
                            "limitations", "numbers", "reproducibility", "figures",
                            "weird_key"]}
res, rep = cf.fill(json.loads(json.dumps(fake)), case)
check("existing key left alone", rep["filled"]["case_id"] == "already present")
check("unknown-but-patterned keys are all filled", not rep["missing"], rep["missing"])
check("generated list records the built keys", "answer" in rep["generated"] and "questions" in rep["generated"], rep["generated"])
check("answer carries the headline", res["answer"]["headline"] == "10 行输入、9 行用于分析。")
check("answer lists the findings as sentences", any("pH" in x and "0.02" in x for x in res["answer"]["key_findings"]), res["answer"]["key_findings"])
check("answer repeats the registered numbers only",
      res["answer"]["numbers"] == {"n_rows_in": "10"}, res["answer"]["numbers"])
check("answer carries the caveats", any("units" in c for c in res["answer"]["caveats"]), res["answer"]["caveats"])
check("questions names the undated dictionary", any("数据字典" in q for q in res["questions"]), res["questions"])
check("methods comes from the ledger", res["methods"][0].startswith("import"), res["methods"])
check("limitations is the uncertainty list", isinstance(res["limitations"], list) and res["limitations"])
check("numbers points at the registered numbers", res["numbers"] == fake["report"]["numbers"])
check("reproducibility names the command", "pipeline.py" in res["reproducibility"]["command"])
check("unrecognised key still gets content, flagged",
      res["weird_key"]["note"].startswith("generic fallback") and rep["unrecognised"] == ["weird_key"], rep["unrecognised"])
check("contract block mirrors every requested key", all(k in res["output_contract"] for k in case["output_contract"]))
check("source of each key is recorded", len(rep["filled"]) == len(case["output_contract"]))
chk = cf.check(res, case)
check("check() passes after the fill", chk["ok"], chk)
chk2 = cf.check(fake, case)
check("check() reports the empty keys before the fill", not chk2["ok"] and "answer" in chk2["missing"], chk2)
res2, rep2 = cf.fill(json.loads(json.dumps(fake)), {"output_contract": ["answer"]})
check("fill is idempotent (second pass finds it present)",
      cf.fill(res2, {"output_contract": ["answer"]})[1]["filled"]["answer"] == "already present")

print("source path resolution")
obj = {"inference": {"group_comparisons": [{"test": {"p": 1.0}}, {"test": {"p": 2.0}}]},
       "cleaning": {"n_rows_in": 37}}
check("resolves scalar", vp._resolve(obj, "cleaning.n_rows_in") == 37)
check("resolves list index", vp._resolve(obj, "inference.group_comparisons[1].test.p") == 2.0)
check("missing path -> None", vp._resolve(obj, "inference.group_comparisons[5].test.p") is None)
check("missing key -> None", vp._resolve(obj, "nope.x") is None)

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL PIPELINE TESTS PASSED")
