#!/usr/bin/env python3
"""Unit tests for paper→slides: extraction parsing, outline rules, number provenance,
deck geometry, and the dependency-free pptx writer."""
from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import extract_paper as ep  # noqa: E402
import outline_lint as ol  # noqa: E402
import verify_numbers as vn  # noqa: E402
import deck_builder as db  # noqa: E402
import make_result as mr  # noqa: E402
import pptx_min as pm  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


PAPER = {
    "n_pages": 3, "text_layer": True,
    "pages": [{"page": 1, "text": "Abstract We removed 87.3% of nitrate over 48 days."},
              {"page": 2, "text": "Results were 87.3% (Fig. 1). Site B had 148 mg/L sulfate (Table 1)."},
              {"page": 3, "text": "Discussion"}],
    "sections": [{"name": "Abstract", "page": 1}, {"name": "Results", "page": 2}],
    "figures": [{"id": "Fig. 1", "page": 2, "caption": "Removal of nitrate", "kind": "figure"}],
    "tables": [{"id": "Table 1", "page": 2, "caption": "Water quality", "kind": "table"}],
    "numbers": [{"value": "87.3%", "page": 1}, {"value": "48", "page": 1},
                {"value": "148 mg/L", "page": 2}, {"value": "0.8234", "page": 2}],
}

print("extract_paper")
check("Figure 2a normalises", ep.norm_id("Figure 2a") == "Fig. 2a")
check("Table 1 stays a table", ep.norm_id("table 1") == "Table 1")
check("Eq. normalises", ep.norm_id("Eq. (3)") == "Eq. 3")
words = ep.read_text_source.__doc__
check("sections are detected from headings",
      any(s["name"] == "Results" for s in ep.split_sections(["3 Results\n87.3% removed"])))
check("a numbered heading keeps its first letter",
      ep.split_sections(["1 Introduction\nx"])[0]["name"] == "Introduction")
figs, tabs = ep.find_captions(["Fig. 1. Removal of nitrate over 48 days of operation.\n\nTable 1. Water quality"])
check("caption line becomes a figure", any(f["id"] == "Fig. 1" for f in figs), figs)
check("table caption separated", any(t["id"] == "Table 1" for t in tabs), tabs)
check("caption text captured", "Removal of nitrate" in figs[0]["caption"], figs)
refs = ep.find_refs(["see Fig. 1 and Table 1"])
check("in-text refs are indexed", {r["id"] for r in refs} == {"Fig. 1", "Table 1"}, refs)
nums = ep.find_numbers(["removed 87.3% at 148 mg/L for 48 days"])
check("numbers with units are found", any("87.3%" in n["value"] for n in nums), nums)
check("plain numbers are found", any(n["value"].strip() == "48" for n in nums), nums)

print("outline_lint")
good = {"slide_budget": 8, "slides": [
    {"id": "S1", "type": "title", "section": "Title", "claim": "Removal reached 87.3% in 48 days",
     "bullets": ["column study"], "evidence": [{"kind": "section", "id": "Title", "page": 1}],
     "notes": "Open with the headline number and say what the audience will get from the talk today."},
    {"id": "S2", "type": "claim", "section": "Introduction", "claim": "Nitrate needs a cheap treatment",
     "bullets": ["brine is hard to dispose of"],
     "evidence": [{"kind": "section", "id": "Introduction", "page": 1}],
     "notes": "Explain the operational problem and why an adsorbent is attractive before showing data."},
    {"id": "S3", "type": "claim", "section": "Materials and Methods", "claim": "Columns ran on site water",
     "bullets": ["120 g per column"], "evidence": [{"kind": "section", "id": "Methods", "page": 1}],
     "notes": "Keep the method slide short; the audience needs the setup, not the protocol details."},
    {"id": "S4", "type": "figure", "section": "Results", "claim": "Removal was 87.3% against 41.2%",
     "bullets": ["148 mg/L sulfate at site B"],
     "evidence": [{"kind": "figure", "id": "Fig. 1", "page": 2, "caption": "Removal of nitrate"}],
     "notes": "Point at the gap between the curves rather than reading the numbers off the slide aloud."},
    {"id": "S5", "type": "table", "section": "Results", "claim": "Site B had the most sulfate",
     "bullets": ["148 mg/L"], "evidence": [{"kind": "table", "id": "Table 1", "page": 2}],
     "notes": "Read only the sulfate row; the other ions did not track with performance."},
    {"id": "S6", "type": "summary", "section": "Conclusion", "claim": "Two of three sites passed",
     "bullets": ["limit 10 mg/L"], "evidence": [{"kind": "section", "id": "Conclusion", "page": 3}],
     "notes": "Close on the applicability window rather than the headline percentage at the start."}]}
rep = ol.lint(good, PAPER, ol.RULES)
check("a clean outline passes", rep["ok"] and rep["n_errors"] == 0, rep["errors"])
bad_fig = json.loads(json.dumps(good))
bad_fig["slides"][3]["evidence"][0]["id"] = "Fig. 7"
check("a figure that does not exist is an error",
      any("Fig. 7" in e for e in ol.lint(bad_fig, PAPER, ol.RULES)["errors"]))
bad_page = json.loads(json.dumps(good))
bad_page["slides"][3]["evidence"][0]["page"] = 9
check("a wrong page number is an error",
      any("page" in e for e in ol.lint(bad_page, PAPER, ol.RULES)["errors"]))
bad_claim = json.loads(json.dumps(good))
bad_claim["slides"][1]["claim"] = "x" * 200
check("an over-long claim is an error",
      any("claim is" in e for e in ol.lint(bad_claim, PAPER, ol.RULES)["errors"]))
many = json.loads(json.dumps(good))
many["slides"][1]["bullets"] = ["b"] * 9
check("too many bullets is an error",
      any("bullets" in e for e in ol.lint(many, PAPER, ol.RULES)["errors"]))
no_notes = json.loads(json.dumps(good))
no_notes["slides"][2]["notes"] = ""
check("missing notes is an error",
      any("no speaker notes" in e for e in ol.lint(no_notes, PAPER, ol.RULES)["errors"]))
copy_notes = json.loads(json.dumps(good))
copy_notes["slides"][2]["notes"] = copy_notes["slides"][2]["bullets"][0] + " " + \
    copy_notes["slides"][2]["claim"]
w = ol.lint(copy_notes, PAPER, ol.RULES)["warnings"]
check("notes that copy the bullets are flagged", any("copy the bullet" in x for x in w) or
      any("repeat" in x for x in w), w)
over = json.loads(json.dumps(good))
over["slides"] = over["slides"] + [dict(over["slides"][-1], id=f"S{i}") for i in range(9, 16)]
check("slide count over budget is an error",
      any("budget" in e for e in ol.lint(over, PAPER, ol.RULES)["errors"]))
no_ev = json.loads(json.dumps(good))
no_ev["slides"][3]["evidence"] = []
check("results slide without evidence is an error",
      any("without any evidence" in e for e in ol.lint(no_ev, PAPER, ol.RULES)["errors"]))
fill = json.loads(json.dumps(good))
fill["slides"][1]["claim"] = "[FILL] something"
check("placeholder text left behind is an error",
      any("placeholder" in e for e in ol.lint(fill, PAPER, ol.RULES)["errors"]))
sc = ol.scaffold(PAPER)
check("scaffold covers the figures it found",
      any(e["id"] == "Fig. 1" for s in sc["slides"] for e in s["evidence"]))
check("scaffold starts with a title slide", sc["slides"][0]["type"] == "title")

print("verify_numbers")
ok_outline = {"slides": [
    {"id": "S1", "claim": "Removal was 87.3% over 48 days", "bullets": []},
    {"id": "S2", "claim": "Sulfate was 148 mg/L at site B", "bullets": []},
]}
res = vn.main(["--paper", str(_p := Path(tempfile.mkdtemp()) / "p.json"),
               "--outline", str(_o := _p.parent / "o.json")]) if False else None
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    (td / "p.json").write_text(json.dumps(PAPER), encoding="utf-8")
    (td / "o.json").write_text(json.dumps(ok_outline), encoding="utf-8")
    rc = vn.main(["--paper", str(td / "p.json"), "--outline", str(td / "o.json"),
                  "-o", str(td / "n.json")])
    rep_n = json.loads((td / "n.json").read_text(encoding="utf-8"))
    check("numbers present in the paper verify", rep_n["ok"] and rep_n["n_unverified"] == 0,
          rep_n)
    check("verified count is right", rep_n["n_verified"] >= 2, rep_n["n_verified"])

    bad = {"slides": [{"id": "S1", "claim": "Removal was 91.5% over 48 days", "bullets": []}]}
    (td / "ob.json").write_text(json.dumps(bad), encoding="utf-8")
    vn.main(["--paper", str(td / "p.json"), "--outline", str(td / "ob.json"),
             "-o", str(td / "nb.json")])
    rep_b = json.loads((td / "nb.json").read_text(encoding="utf-8"))
    check("an invented number is caught", rep_b["n_unverified"] == 1, rep_b)
    check("the invented token is named",
          rep_b["slides"][0]["numbers"][0]["token"].startswith("91.5"), rep_b["slides"][0])

    rounded = {"slides": [{"id": "S1", "claim": "A value of 0.82 was reported", "bullets": []}]}
    (td / "or.json").write_text(json.dumps(rounded), encoding="utf-8")
    vn.main(["--paper", str(td / "p.json"), "--outline", str(td / "or.json"),
             "-o", str(td / "nr.json")])
    rep_r = json.loads((td / "nr.json").read_text(encoding="utf-8"))
    check("a rounded value is flagged as rounded, not invented",
          rep_r["n_unverified"] == 0 and rep_r["n_rounded"] == 1, rep_r)

    badref = {"slides": [{"id": "S1", "claim": "Shown in Fig. 9", "bullets": []}]}
    (td / "orf.json").write_text(json.dumps(badref), encoding="utf-8")
    vn.main(["--paper", str(td / "p.json"), "--outline", str(td / "orf.json"),
             "-o", str(td / "nrf.json")])
    rep_f = json.loads((td / "nrf.json").read_text(encoding="utf-8"))
    check("a figure reference that does not exist is caught", rep_f["bad_refs_total"] == 1, rep_f)

print("deck geometry")
check("short text fits", db.estimate_fit("Short bullet", 6.0, 4.0, 16)["fits"])
check("long text overflows a small box",
      not db.estimate_fit("word " * 400, 6.0, 2.0, 16)["fits"])
check("font shrinks as bullets get longer",
      db.body_pt_for(["short"] * 3, 6.0, 4.0) >= db.body_pt_for(["x " * 60] * 4, 6.0, 2.0))
check("font never drops below 12pt", db.body_pt_for(["x " * 200] * 5, 3.0, 1.5) >= 12.0)

print("pptx_min")
d = pm.Deck()
s = d.add_slide()
s.set_title("Claim")
s.add_bullets(["one", "two"])
s.set_notes("speaker notes")
with tempfile.TemporaryDirectory() as td:
    out = Path(td) / "t.pptx"
    info = d.save(out)
    check("a zip is written", out.exists() and info["slides"] == 1)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        check("presentation part exists", "ppt/presentation.xml" in names)
        check("slide part exists", "ppt/slides/slide1.xml" in names)
        check("notes part exists", "ppt/notesSlides/notesSlide1.xml" in names)
        check("content types cover slides", "[Content_Types].xml" in names)
        pres = z.read("ppt/presentation.xml").decode()
        check("slide ids are listed", "<p:sldIdLst>" in pres and 'r:id="rId11"' in pres, pres[-300:])
        sxml = z.read("ppt/slides/slide1.xml").decode()
        check("title text is in the slide", "Claim" in sxml)
        check("bullet text is in the slide", "one" in sxml and "two" in sxml)
        check("notes text is in the notes slide",
              "speaker notes" in z.read("ppt/notesSlides/notesSlide1.xml").decode())
        check("theme declares the East Asian font", "Noto Sans CJK SC" in
              z.read("ppt/theme/theme1.xml").decode())

print("make_result")
res = {"case_id": "c1", "status": "success", "slides": [], "evidence_map": [],
       "renders": {}, "deck": {}, "uncertainty": []}
out = mr.apply_contract(dict(res), {"output_contract": ["case_id", "deck", "evidence",
                                                        "template", "score"]})
check("existing keys kept", out["slides"] == [] and out["deck"] == {})
check("synonym evidence -> evidence_map", out["evidence"] == [])
check("unknown key becomes null", out["score"] is None)
check("missing key recorded", "score" in out["output_contract"]["contract_missing"],
      out["output_contract"]["contract_missing"])
check("missing key also recorded in uncertainty",
      any(u["item"] == "contract_field:score" for u in out["uncertainty"]))

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL PAPER-TO-PPT TESTS PASSED")
