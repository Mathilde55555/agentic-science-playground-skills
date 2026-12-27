#!/usr/bin/env python3
"""Tests for the editing side of the skill: reading an existing deck, anchored text
edits that leave the rest of the package alone, versioning with diff and rollback,
and redrawing a chart from a data table."""
from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pptx_min as pm  # noqa: E402
import deck_io as dio  # noqa: E402
import deck_edit as de  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILED.append(name)


def make_deck(path: Path) -> Path:
    d = pm.Deck()
    s1 = d.add_slide()
    s1.set_title("Old claim about 87.3% removal")
    s1.add_bullets(["First 30 days, three replicates", "Second bullet"])
    s1.set_notes("Original speaker note that goes on for a while so it is long enough.")
    s2 = d.add_slide()
    s2.set_title("Second slide claim")
    s2.add_bullets(["point one"])
    s2.set_notes("Notes for slide two.")
    d.save(path)
    return path


print("deck_io")
td = Path(tempfile.mkdtemp())
deck = make_deck(td / "deck.pptx")
dump = dio.dump_pptx(str(deck))
check("deck is read", dump["n_slides"] == 2, dump["n_slides"])
check("title text is found", "87.3%" in json.dumps(dump, ensure_ascii=False))
check("notes are read", "Original speaker note" in json.dumps(dump, ensure_ascii=False))
t = dio.pick_target(dump["slides"][0], "title")
check("title target is the title shape", t and "87.3%" in t["text"], t)
b = dio.pick_target(dump["slides"][0], "body")
check("body target carries the bullets", b and "First 30 days" in b["text"], b)
check("notes is not a shape target", dio.pick_target(dump["slides"][0], "notes") is None)
n2 = dio.pick_target(dump["slides"][0], "shape:2")
check("shape:N addressing works", n2 is not None)

print("anchored editing")
out = td / "deck_v2.pptx"
rep, errs = dio.apply_ops(str(deck), str(out), [
    {"slide": 1, "target": "title", "old": "Old claim about 87.3% removal", "new": "New claim: 87.3%"},
    {"slide": 2, "target": "notes", "old": "Notes for slide two.", "new": "Rewritten notes."},
])
check("two ops applied without error", not errs, errs)
check("both ops report a change", sum(1 for r in rep if r["changed"]) == 2, rep)
d2 = dio.dump_pptx(str(out))
check("new title is written", any("New claim: 87.3%" in s["text"] for s in d2["slides"][0]["shapes"]))
check("old title is gone", not any("Old claim about 87.3% removal" in s["text"]
                                   for s in d2["slides"][0]["shapes"]))
check("other slide untouched", any("Second slide claim" in s["text"] for s in d2["slides"][1]["shapes"]))
check("notes replaced", "Rewritten notes." in d2["slides"][1]["notes"], d2["slides"][1]["notes"])

rep2, errs2 = dio.apply_ops(str(deck), str(td / "deck_bad.pptx"),
                            [{"slide": 1, "target": "title", "old": "NOT IN THE DECK", "new": "x"}])
check("a wrong anchor is an error", bool(errs2) and not rep2, (rep2, errs2))
check("the wrong anchor is named in the error", "anchor" in errs2[0], errs2)

rep3, errs3 = dio.apply_ops(str(deck), str(td / "deck_oob.pptx"),
                            [{"slide": 9, "target": "title", "new": "x"}])
check("an out-of-range slide is an error", bool(errs3))

print("masters and media survive an edit")
with zipfile.ZipFile(deck) as z_in, zipfile.ZipFile(out) as z_out:
    names_in, names_out = set(z_in.namelist()), set(z_out.namelist())
    check("same part list after editing", names_in == names_out,
          (sorted(names_in - names_out), sorted(names_out - names_in)))
    unchanged = [n for n in names_in if n.startswith(("ppt/slideMasters/", "ppt/slideLayouts/",
                                                      "ppt/theme/")) and
                 z_in.read(n) == z_out.read(n)]
    changed_parts = [n for n in names_in if z_in.read(n) != z_out.read(n)]
check("masters, layouts and theme are byte-identical",
      len(unchanged) >= 4 and all(not c.startswith(("ppt/slideMasters", "ppt/slideLayouts",
                                                     "ppt/theme")) for c in changed_parts),
      changed_parts)
check("only slide and notes parts changed",
      all(c.startswith(("ppt/slides/", "ppt/notesSlides/")) for c in changed_parts), changed_parts)

print("versions, diff, rollback")
work = td / "work"
log = de.load_log(work)
de.register(work, log, "v1", deck, "initial")
de.save_log(work, log)
check("v1 is registered with a hash", json.loads((work / "versions.json").read_text())
      ["versions"][0]["sha256"] != "")
edits = td / "edits.json"
edits.write_text(json.dumps({"ops": [
    {"slide": 1, "target": "title", "old": "Old claim about 87.3% removal", "new": "Short claim"}]}),
    encoding="utf-8")
rc = de.main(["--work", str(work), "--deck", str(deck), "--edits", str(edits),
              "--version", "v2", "--reason", "compress"])
lg = json.loads((work / "versions.json").read_text())
check("v2 recorded a change", lg["versions"][-1]["version"] == "v2" and
      lg["versions"][-1]["n_changed"] == 1, lg["versions"][-1])
check("reason is stored", lg["versions"][-1]["reason"] == "compress")
diff = de.diff_versions(str(work / "versions" / "v1.pptx"), str(work / "versions" / "v2.pptx"))
check("diff finds one changed slide", len(diff) == 1 and diff[0]["slide"] == 1, diff)
check("diff carries before and after", diff[0]["fields"]["title"]["before"].startswith("Old claim")
      and diff[0]["fields"]["title"]["after"] == "Short claim", diff[0]["fields"])
rb = work / "rolled.pptx"
de.main(["--work", str(work), "--rollback", "v1", "--deck", str(rb)])
check("rollback restores the v1 text",
      any("Old claim about 87.3% removal" in s["text"] for s in
          dio.dump_pptx(str(rb))["slides"][0]["shapes"]))
lg2 = json.loads((work / "versions.json").read_text())
check("rollback is recorded as a new version", lg2["versions"][-1].get("rolled_back_to") == "v1")
check("history keeps every version", {v["version"] for v in lg2["versions"]} >= {"v1", "v2"})

print("rechart")
import rechart  # noqa: E402
csv_path = td / "table1.csv"
csv_path.write_text("Site,Sulfate_mg_L,Removal_pct\nA,42,87.3\nB,96,68.7\nC,148,63.4\n",
                    encoding="utf-8")
spec = td / "spec.json"
spec.write_text(json.dumps({"chart": "bar", "x": "Site", "y": "Removal_pct",
                            "xlabel": "Field site", "ylabel": "Nitrate removal (%)",
                            "source": "Table 1, p. 1", "out": "chart_table1.png"}),
                encoding="utf-8")
rc = rechart.main(["--data", str(csv_path), "--spec", str(spec), "-o", str(td / "figs")])
check("chart is produced", (td / "figs" / "chart_table1.png").exists())
crep = json.loads((td / "figs" / "chart_report.json").read_text())
c = crep["charts"][0]
check("plotted values are recorded", c["y_values"]["Removal_pct"] == [87.3, 68.7, 63.4], c)
check("source pointer is recorded", c["source"] == "Table 1, p. 1")
check("chart is marked as redrawn", c["redrawn"] is True)
spec_bad = td / "spec_bad.json"
spec_bad.write_text(json.dumps({"chart": "bar", "x": "Site", "y": "NotAColumn"}), encoding="utf-8")
check("a missing column fails loudly",
      rechart.main(["--data", str(csv_path), "--spec", str(spec_bad), "-o", str(td / "figs")]) == 2)

print("figure matching")
import deck_builder as db  # noqa: E402
figdir = td / "figdir"; figdir.mkdir(exist_ok=True)
for n in ("fig1.png", "fig10.png", "fig2b.png", "chart_table1.png"):
    (figdir / n).write_bytes(b"x")
check("Fig. 1 matches fig1.png only",
      Path(db.find_figure({"evidence": [{"kind": "figure", "id": "Fig. 1"}]}, figdir)).name == "fig1.png")
check("Fig. 2b matches fig2b.png",
      Path(db.find_figure({"evidence": [{"kind": "figure", "id": "Fig. 2b"}]}, figdir)).name == "fig2b.png")
check("Table 1 matches the redrawn chart",
      Path(db.find_figure({"evidence": [{"kind": "table", "id": "Table 1"}]}, figdir)).name
      == "chart_table1.png")
check("Fig. 1 never picks the table chart",
      "chart" not in Path(db.find_figure({"evidence": [{"kind": "figure", "id": "Fig. 1"}]},
                                         figdir)).name)
check("Fig. 10 does not match fig1.png",
      Path(db.find_figure({"evidence": [{"kind": "figure", "id": "Fig. 10"}]}, figdir)).name == "fig10.png")
check("no evidence means no picture",
      db.find_figure({"evidence": []}, figdir) is None)

print("make_result carries versions")
import make_result as mr  # noqa: E402
res = {"case_id": "c1", "status": "success", "versions": [], "slides": [], "evidence_map": []}
out2 = mr.apply_contract(dict(res), {"output_contract": ["case_id", "versions", "revisions"]})
check("revisions maps to versions", out2["revisions"] == [] and
      out2["output_contract"]["contract_mapping"].get("revisions") == "versions")

print()
if FAILED:
    print(f"{len(FAILED)} TEST(S) FAILED: {FAILED}")
    sys.exit(1)
print("ALL EDIT AND CHART TESTS PASSED")
