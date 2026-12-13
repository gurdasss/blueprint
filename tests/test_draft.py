"""`bp new spec --from-page`: a page spec drafted from a page already in the report."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import spec
from blueprint.cli import main
from blueprint.pbir import jsonfmt
from blueprint.pbir.reader import read_report
from blueprint.pbir.semantic import load as load_model
from blueprint.pbir.semantic import model_dir_for
from tests.conftest import fixture_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
# `hierarchy Geography` as Desktop wrote it in probe 16 (as scripts/probe_hierarchy_matrix_slicer.py)
HIERARCHY = (
    "\thierarchy Geography\r\n"
    "\t\tlineageTag: 1c532aa5-8b4d-4377-a0d9-2f88cbfd471d\r\n\r\n"
    "\t\tlevel Country\r\n"
    "\t\t\tlineageTag: 96a8fc60-b3a4-4c8d-ba60-fb8924982fbf\r\n"
    "\t\t\tcolumn: Country\r\n\r\n"
    "\t\tlevel Region\r\n"
    "\t\t\tlineageTag: 10795807-315b-45b3-ab90-5d16ec8ee6e2\r\n"
    "\t\t\tcolumn: Region\r\n\r\n"
)
SPEC = """\
page: Built
layout: grid-2x3
filters:
  - field: "Sales[Region]"
  - {field: "Sales[Country]", not_in: [UK]}
visuals:
  - {type: header, title: Built}
  - type: column
    title: By country
    slots: {category: "Sales[Geography]", value: "[Total Amount]"}
    options: {legend: top, labels: "on"}
    sort: {by: "[Total Amount]", direction: descending}
    filters:
      - {field: "Sales[Country]", in: [UK, FR]}
      - {field: "Sales[Amount]", greater_or_equal: 100}
  - type: table
    title: Rows
    slots: {columns: ["Sales[Country]", {field: "Sales[Amount]", aggregate: sum, format: "#,0"}]}
    filters:
      - {field: "Sales[Amount]", aggregate: sum, less_than: 300}
  - type: card
    slots: {value: "[Total Amount]"}
"""


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "proj"
    shutil.copytree(fixture_report("02-card-and-chart").parent, p)
    tmdl = p / "Fixture.SemanticModel" / "definition" / "tables" / "Sales.tmdl"
    text = tmdl.read_bytes().decode()
    tmdl.write_bytes(text.replace("\tpartition Sales = m", HIERARCHY + "\tpartition Sales = m", 1).encode())
    return p


def _new(capsys, proj: Path, target: Path, *extra: str) -> tuple[int, str]:
    capsys.readouterr()
    code = main(["new", "spec", str(target), "--report", str(proj), "--guidelines", str(GUIDE), *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def _hand_built(proj: Path) -> None:
    """Take Blueprint's marks off every page and visual: what a page made in Desktop looks like."""
    for path in (proj / "Fixture.Report" / "definition" / "pages").rglob("*.json"):
        if path.name not in ("page.json", "visual.json"):
            continue
        doc = jsonfmt.load(path)
        kept = [a for a in doc.get("annotations", []) if not a.get("name", "").startswith("blueprint.")]
        doc = {k: v for k, v in doc.items() if k != "annotations"} | ({"annotations": kept} if kept else {})
        path.write_bytes(jsonfmt.dump_bytes(doc))


def _semantic(s: spec.PageSpec) -> tuple:
    """What a spec says, without what a draft leaves to the writer (ids, layout, page name, the header)."""
    def visual(v):
        return (v.type, v.title, v.slots, v.options, v.sort, v.filters)
    return s.filters, [visual(v) for v in s.visuals if v.type != "header"]


def test_a_built_page_drafted_back_says_what_its_spec_said(proj, tmp_path, capsys):
    (proj / "specs").mkdir()
    (proj / "specs" / "built.yaml").write_text(SPEC)
    assert main(["apply", str(proj / "specs" / "built.yaml"), "--report", str(proj),
                 "--guidelines", str(GUIDE)]) == 0
    _hand_built(proj)
    target = tmp_path / "pages" / "drafted.yaml"
    code, out = _new(capsys, proj, target, "--from-page", "Built")
    assert code == 0, out
    text = target.read_text()
    assert "page: Built (Blueprint)" in text and 'layout: ""  # choose one: ' in text
    assert "text box at 16,16 1248x64: 'Built'" in text  # the header isn't guessed
    with pytest.raises(spec.SpecError, match="layout: empty; choose one"):
        spec.load(target)
    original = spec.parse(yaml.safe_load(SPEC))
    drafted = spec.parse(yaml.safe_load(text.replace('layout: ""', "layout: grid-2x3")))
    assert _semantic(drafted) == _semantic(original)


def test_applying_a_draft_builds_a_new_page_and_leaves_the_original_alone(proj, tmp_path, capsys):
    report = proj / "Fixture.Report"
    before = {p: p.read_bytes() for p in report.rglob("*") if p.is_file()}
    target = tmp_path / "overview.yaml"
    assert _new(capsys, proj, target, "--from-page", "Overview")[0] == 0
    target.write_text(target.read_text().replace('layout: ""', "layout: two-up"))
    capsys.readouterr()
    assert main(["apply", str(target), "--report", str(proj), "--guidelines", str(GUIDE)]) == 0
    out = capsys.readouterr().out
    assert "new page 'Overview (Blueprint)'" in out
    changed = {p for p, b in before.items() if p.read_bytes() != b}
    assert changed == {report / "definition" / "pages" / "pages.json"}  # only the new page registered
    pages = {p.display_name: p for p in read_report(report).pages}
    old, new = pages["Overview"], pages["Overview (Blueprint)"]
    assert sorted(map(str, (f for v in old.visuals for fs in v.fields.values() for f in fs))) == \
        sorted(map(str, (f for v in new.visuals for fs in v.fields.values() for f in fs)))


@pytest.mark.parametrize("extra, match", [
    (["--from-page", "Nope"], "no page 'Nope' in the report (pages: 'Overview')"),
    (["--from-page", "Overview", "--layout", "two-up"], "drop --layout"),
    (["--from-page", "Overview", "--page", "Overview"], "already has a page called 'Overview'"),
])
def test_refusals(proj, tmp_path, capsys, extra, match):
    code, out = _new(capsys, proj, tmp_path / "x.yaml", *extra)
    assert code == 2 and match in out, out
    assert not (tmp_path / "x.yaml").exists()


def test_from_page_needs_a_report(tmp_path, capsys):
    assert main(["new", "spec", str(tmp_path / "x.yaml"), "--from-page", "Overview",
                 "--guidelines", str(GUIDE)]) == 2
    assert "give both" in capsys.readouterr().err


def test_a_page_blueprint_built_is_refused(proj, tmp_path, capsys):
    (proj / "specs").mkdir()
    (proj / "specs" / "built.yaml").write_text(SPEC)
    assert main(["apply", str(proj / "specs" / "built.yaml"), "--report", str(proj),
                 "--guidelines", str(GUIDE)]) == 0
    code, out = _new(capsys, proj, tmp_path / "x.yaml", "--from-page", "Built")
    assert code == 2 and "is built by spec 'built'" in out, out


def _filter_doc(cond: dict, ftype="Categorical", how="User") -> dict:
    f = {"name": "f" * 20, "field": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}},
                                                "Property": "Country"}}, "type": ftype}
    if cond is not None:
        f["filter"] = {"Version": 2, "From": [{"Name": "s", "Entity": "Sales", "Type": 0}],
                       "Where": [{"Condition": cond}]}
    if how:
        f["howCreated"] = how
    return {"filterConfig": {"filters": [f]}}


def _col():
    return {"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": "Country"}}


def _eq(value: str) -> dict:
    return {"Comparison": {"ComparisonKind": 0, "Left": _col(), "Right": {"Literal": {"Value": value}}}}


@pytest.mark.parametrize("doc, filters, note", [
    # an older Desktop's Or chain of Equals (the samples) is what `in` says now
    (_filter_doc({"Or": {"Left": _eq("'UK'"), "Right": _eq("'FR'")}}), [{"field": "Sales[Country]", "in": ["UK", "FR"]}], None),
    (_filter_doc({"Not": {"Expression": _eq("'UK'")}}), [{"field": "Sales[Country]", "not_in": ["UK"]}], None),
    (_filter_doc(_eq("'O''Neil'")), [{"field": "Sales[Country]", "in": ["O'Neil"]}], None),
    (_filter_doc(_eq("1.5D"), "Advanced"), [], "a value that isn't text or a whole number"),
    (_filter_doc(None, how=None), [], None),  # Desktop's own automatic card: not a filter
    (_filter_doc({"In": {"Expressions": [_col()], "Values": [[{"Literal": {"Value": "'UK'"}}]]}}, how="Drill"),
     [], "made by Drill"),
])
def test_filter_shapes(doc, filters, note):
    from blueprint.pbir import draft
    out, notes = draft._filters(doc, None)
    assert out == filters
    assert (note is None and notes == []) or any(note in n for n in notes), notes


def test_every_sample_page_drafts_or_is_refused_cleanly(real_report, tmp_path, capsys):
    """On real reports: each page drafts (and the draft parses, every field resolving against the
    model, once a layout is chosen) or is refused with a reason. Prints nothing from the report."""
    report = read_report(real_report)
    model = load_model(model_dir_for(report.root, report.source.documents[Path("definition.pbir")].data))
    for i, page in enumerate(report.pages):
        target = tmp_path / f"p{i}.yaml"
        capsys.readouterr()
        code = main(["new", "spec", str(target), "--from-page", page.name, "--report", str(real_report),
                     "--guidelines", str(GUIDE)])
        err = capsys.readouterr().err
        if code != 0:
            assert code == 2 and "has no visual Blueprint can build" in err
            continue
        data = yaml.safe_load(target.read_text().replace('layout: ""', "layout: one-up"))
        # a slot left empty (a field the draft couldn't carry) is the writer's to fill: leave
        # those visuals out and check that everything else would bind
        data["visuals"] = [v for v in data["visuals"] if None not in (v.get("slots") or {}).values()]
        if not data["visuals"]:
            continue
        s = spec.parse(data)
        refs = [r for v in s.visuals for rs in v.slots.values() for r in rs] + \
            [f.field for f in s.filters] + [f.field for v in s.visuals for f in v.filters]
        for r in refs:
            if r.kind == "measure":
                model.measure_table(r.name)
            elif (r.table, r.name) not in model.hierarchies:
                model.check_column(r.table, r.name)
