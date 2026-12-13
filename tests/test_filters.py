"""Spec filters, on a page and on a visual: parsing, the model checks, the shapes `bp apply` writes
(probes 54 and 55) and how a re-run reconciles them with what Desktop did to the report."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from blueprint import spec
from blueprint.cli import main
from blueprint.pbir import filters, jsonfmt, render
from blueprint.pbir.reader import read_report
from blueprint.validate import check_report
from tests.conftest import fixture_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"

SPEC = """\
page: Filtered
layout: two-up
filters:
  - field: "Sales[Region]"
  - {field: "Sales[Country]", in: [FR]}
visuals:
  - {type: header, title: Filtered}
  - type: column
    id: chart
    slots: {category: "Sales[Country]", value: "[Total Amount]"}
    filters:
      - {field: "Sales[Country]", not_in: [UK]}
      - {field: "Sales[Amount]", greater_than: 100}
  - type: table
    id: rows
    slots: {columns: ["Sales[Country]", "Sales[Region]", {field: "Sales[Amount]", aggregate: sum}]}
    filters:
      - {field: "Sales[Amount]", aggregate: sum, less_or_equal: 150}
"""


def _parse(text: str) -> spec.PageSpec:
    import yaml
    return spec.parse(yaml.safe_load(text))


def _problems(text: str) -> list[str]:
    with pytest.raises(spec.SpecError) as exc:
        _parse(text)
    return exc.value.problems


def _visual(filters_yaml: str, slots: str = '{category: "Sales[Country]", value: "[Total Amount]"}') -> str:
    return f"page: P\nvisuals:\n  - type: column\n    slots: {slots}\n    filters: {filters_yaml}\n"


# --- spec ----------------------------------------------------------------------------------------

def test_spec_reads_page_and_visual_filters():
    s = _parse(SPEC)
    assert [str(f) for f in s.filters] == ["Sales[Region] (nothing selected)", "Sales[Country] in [FR]"]
    chart, table = s.visuals[1], s.visuals[2]
    assert [str(f) for f in chart.filters] == ["Sales[Country] not_in [UK]", "Sales[Amount] greater_than 100"]
    [agg] = table.filters
    assert (agg.field.aggregate, agg.condition, agg.values) == ("sum", "less_or_equal", (150,))


@pytest.mark.parametrize("filters_yaml, match", [
    ('[{field: "[Total Amount]", in: [1]}]', "is a measure; a filter takes a column"),
    ('[{field: "Sales[Country]", in: [UK], not_in: [FR]}]', "one condition per filter"),
    ('[{field: "Sales[Country]", in: []}]', "a list of one or more values"),
    ('[{field: "Sales[Country]", in: UK}]', "a list of one or more values"),
    ('[{field: "Sales[Amount]", greater_than: [1, 2]}]', "one value, not a list"),
    ('[{field: "Sales[Country]", in: [NO]}]', "was read as true/false; quote the value"),
    ('[{field: "Sales[Country]", in: [1.5]}]', "must be text or a whole number"),
    ('[{field: "Sales[Country]", in: [UK, UK]}]', "a value is listed twice"),
    ('[{field: "Sales[Country]"}, {field: "Sales[Country]", in: [UK]}]', "already filtered by"),
    ('[{field: "Sales[Country]", equals: UK}]', "unknown keys equals"),
    ('[{field: "Sales[Amount]", aggregate: sum, greater_than: 1}]', "the visual doesn't show sum of Sales[Amount]"),
    ('[{field: "Sales[Amount]", aggregate: average, greater_than: 1}]', "only sum"),
    ('{field: "Sales[Country]"}', "must be a list of filters"),
])
def test_spec_refuses_what_no_probe_verified(filters_yaml, match):
    assert any(match in p for p in _problems(_visual(filters_yaml))), _problems(_visual(filters_yaml))


def test_an_aggregate_filter_needs_a_comparison_and_a_visual():
    slots = '{columns: ["Sales[Country]", {field: "Sales[Amount]", aggregate: sum}]}'
    text = _visual('[{field: "Sales[Amount]", aggregate: sum, in: [1]}]', slots).replace("column", "table", 1)
    assert any("needs a comparison" in p for p in _problems(text))
    page = 'page: P\nfilters: [{field: "Sales[Amount]", aggregate: sum, greater_than: 1}]\nvisuals: [{type: header, title: P}]\n'
    assert any("a page filter filters rows" in p for p in _problems(page))


def test_a_header_takes_no_filters():
    text = 'page: P\nvisuals:\n  - {type: header, title: P, filters: [{field: "Sales[Country]"}]}\n'
    assert any("binds no fields, so it takes no filters" in p for p in _problems(text))


# --- writing -------------------------------------------------------------------------------------

@pytest.fixture
def report(tmp_path):
    proj = tmp_path / "proj"
    shutil.copytree(fixture_report("02-card-and-chart").parent, proj)
    (proj / "specs").mkdir()
    (proj / "specs" / "filtered.yaml").write_text(SPEC, encoding="utf-8")
    return proj


def _apply(proj: Path, capsys, *extra: str) -> tuple[int, str]:
    capsys.readouterr()
    code = main(["apply", str(proj / "specs" / "filtered.yaml"), "--report", str(proj),
                 "--guidelines", str(GUIDE), *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def _docs(proj: Path) -> dict[str, tuple[Path, dict]]:
    """Blueprint's documents on the page: 'page' and each visual by spec id."""
    out = {}
    for path in (proj / "Fixture.Report" / "definition" / "pages").glob("*/page.json"):
        doc = jsonfmt.load(path)
        if doc.get("displayName") == "Filtered":
            out["page"] = (path, doc)
            for vpath in path.parent.glob("visuals/*/visual.json"):
                vdoc = jsonfmt.load(vpath)
                sid = next(a["value"] for a in vdoc["annotations"] if a["name"] == "blueprint.visual")
                out[sid] = (vpath, vdoc)
    return out


def _save(path: Path, doc: dict) -> None:
    path.write_bytes(jsonfmt.dump_bytes(doc))


def _conditions(doc: dict) -> list[tuple]:
    return [(f["field"], f.get("howCreated"), f.get("filter", {}).get("Where"))
            for f in doc.get("filterConfig", {}).get("filters", [])]


def test_apply_writes_probe_shapes_and_a_rerun_changes_nothing(report, capsys):
    code, out = _apply(report, capsys)
    assert code == 0, out
    assert "a value that isn't in the data selects nothing" in out
    docs = _docs(report)
    page = docs["page"][1]
    assert [f["howCreated"] for f in page["filterConfig"]["filters"]] == ["User", "User"]
    assert list(page)[-2:] == ["filterConfig", "annotations"]  # where Desktop puts it (probe 54)
    chart = docs["chart"][1]["filterConfig"]["filters"]
    assert [f["type"] for f in chart] == ["Categorical", "Advanced"]
    assert chart[0]["objects"]["general"][0]["properties"]["isInvertedSelectionMode"]["expr"]["Literal"]["Value"] == "true"
    assert chart[1]["filter"]["Where"][0]["Condition"]["Comparison"]["Right"] == {"Literal": {"Value": "100L"}}
    [agg] = docs["rows"][1]["filterConfig"]["filters"]
    assert agg["field"] == {"Aggregation": {"Expression": {"Column": {
        "Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Amount"}}, "Function": 0}}
    assert agg["filter"]["Where"][0]["Condition"]["Comparison"]["ComparisonKind"] == 4
    found = check_report(read_report(report / "Fixture.Report"), _rules()).findings
    assert [f for f in found if f.rule == "format"] == []
    code, out = _apply(report, capsys)
    assert code == 0 and out.startswith("No changes."), out


def _rules():
    from blueprint import guidelines
    return guidelines.load(GUIDE)


def test_names_are_derived_from_page_visual_and_field(report, capsys):
    _apply(report, capsys)
    first = {k: [f["name"] for f in d.get("filterConfig", {}).get("filters", [])] for k, (_, d) in _docs(report).items()}
    shutil.rmtree(report / "Fixture.Report")
    shutil.copytree(fixture_report("02-card-and-chart"), report / "Fixture.Report")
    _apply(report, capsys)
    again = {k: [f["name"] for f in d.get("filterConfig", {}).get("filters", [])] for k, (_, d) in _docs(report).items()}
    assert first == again and len({n for ns in first.values() for n in ns}) == 5


def test_what_desktop_does_on_its_own_is_not_an_edit(report, capsys):
    """Probe 55: Desktop took `howCreated` off a basic filter on a bound field, appended its own
    automatic filters, and (probe 54) numbered filters with `ordinal`."""
    _apply(report, capsys)
    path, doc = _docs(report)["chart"]
    fs = doc["filterConfig"]["filters"]
    del fs[0]["howCreated"]
    for i, f in enumerate(fs):
        f["ordinal"] = i
    fs.append({"name": "aaaaaaaaaaaaaaaaaaaa", "ordinal": 2, "field": {"Measure": {"Expression": {
        "SourceRef": {"Entity": "Sales"}}, "Property": "Total Amount"}}, "type": "Advanced"})
    doc["filterConfig"]["filterSortOrder"] = "Custom"
    _save(path, doc)
    code, out = _apply(report, capsys)
    assert code == 0 and out.startswith("No changes."), out


def test_a_spec_change_rewrites_adds_and_removes_only_blueprints_filters(report, capsys):
    _apply(report, capsys)
    path, doc = _docs(report)["chart"]
    user = {"name": "bbbbbbbbbbbbbbbbbbbb", "field": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}},
            "Property": "Region"}}, "type": "Categorical", "howCreated": "User"}
    doc["filterConfig"]["filters"].insert(0, user)
    doc["filterConfig"]["filters"][1]["ordinal"] = 7
    _save(path, doc)
    s = report / "specs" / "filtered.yaml"
    s.write_text(SPEC.replace('{field: "Sales[Country]", not_in: [UK]}', '{field: "Sales[Country]", in: [UK, FR]}')
                 .replace('      - {field: "Sales[Amount]", greater_than: 100}\n', ""))
    code, out = _apply(report, capsys)
    assert code == 0, out
    assert "filter Sales[Country] in [UK, FR]" in out and "remove filter Sales[Amount]" in out
    after = _docs(report)["chart"][1]["filterConfig"]["filters"]
    assert after[0] == user  # someone else's filter, untouched and first
    assert after[1]["ordinal"] == 7 and "objects" not in after[1]  # in place; not_in's flag gone
    assert after[1]["filter"]["Where"][0]["Condition"]["In"]["Values"] == [[{"Literal": {"Value": "'UK'"}}],
                                                                         [{"Literal": {"Value": "'FR'"}}]]
    assert len(after) == 2
    code, out = _apply(report, capsys)
    assert out.startswith("No changes."), out


def test_a_desktop_edit_is_refused_until_overwrite(report, capsys):
    _apply(report, capsys)
    path, doc = _docs(report)["chart"]
    doc["filterConfig"]["filters"][1]["filter"]["Where"][0]["Condition"]["Comparison"]["Right"] = \
        {"Literal": {"Value": "50L"}}
    _save(path, doc)
    code, out = _apply(report, capsys)
    assert code == 2 and "changed in Desktop (Sales[Amount])" in out, out  # only the one edited
    code, out = _apply(report, capsys, "--overwrite-edits")
    assert code == 0 and "filter Sales[Amount] greater_than 100 (was changed in Desktop)" in out, out
    assert _apply(report, capsys)[1].startswith("No changes.")


def test_a_filter_deleted_in_desktop_is_an_edit(report, capsys):
    _apply(report, capsys)
    path, doc = _docs(report)["page"]
    del doc["filterConfig"]["filters"][0]
    _save(path, doc)
    code, out = _apply(report, capsys)
    assert code == 2 and "now deleted" in out, out
    assert _apply(report, capsys, "--overwrite-edits")[0] == 0
    assert len(_docs(report)["page"][1]["filterConfig"]["filters"]) == 2


def test_desktops_empty_card_on_the_same_field_is_replaced(report, capsys):
    """Decision 3: an automatic card (no condition, no howCreated) on a field the spec filters is
    Desktop's view of the pane, not a filter: the spec's filter takes its place, not a second card."""
    s = report / "specs" / "filtered.yaml"
    s.write_text(SPEC.replace('      - {field: "Sales[Country]", not_in: [UK]}\n', ""))
    _apply(report, capsys)
    path, doc = _docs(report)["chart"]
    auto = {"name": "cccccccccccccccccccc", "field": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}},
            "Property": "Country"}}, "type": "Categorical"}
    doc["filterConfig"]["filters"].insert(0, auto)
    _save(path, doc)
    s.write_text(SPEC)
    code, out = _apply(report, capsys)
    assert code == 0, out
    names = [f["name"] for f in _docs(report)["chart"][1]["filterConfig"]["filters"]]
    assert "cccccccccccccccccccc" not in names and len(names) == 2


def test_a_rebind_keeps_a_blueprint_filter_desktop_unmarked(report, capsys):
    """A condition-less filter with no howCreated looks like Desktop's automatic one; a rebind
    away from its field must still keep it when it is Blueprint's."""
    s = report / "specs" / "filtered.yaml"
    s.write_text(SPEC.replace('{field: "Sales[Country]", not_in: [UK]}', '{field: "Sales[Country]"}'))
    _apply(report, capsys)
    path, doc = _docs(report)["chart"]
    del doc["filterConfig"]["filters"][0]["howCreated"]
    _save(path, doc)
    s.write_text(s.read_text().replace('category: "Sales[Country]"', 'category: "Sales[Region]"'))
    code, out = _apply(report, capsys)
    assert code == 0 and "rebind" in out, out
    assert len(_docs(report)["chart"][1]["filterConfig"]["filters"]) == 2


def test_dropping_every_filter_removes_them_and_the_mark(report, capsys):
    _apply(report, capsys)
    s = report / "specs" / "filtered.yaml"
    s.write_text("\n".join(ln for ln in SPEC.splitlines()
                           if not ln.strip().startswith(("filters:", "- field:", "- {field:"))) + "\n")
    code, out = _apply(report, capsys)
    assert code == 0, out
    for _, doc in _docs(report).values():
        assert "filterConfig" not in doc
        assert all(a["name"] != "blueprint.filters" for a in doc.get("annotations", []))


@pytest.mark.parametrize("line, match", [
    ('{field: "Sales[Country]", greater_than: 1}', "is text; a comparison needs a whole-number column"),
    ('{field: "Sales[Region]"}\n      - {field: "Sales[Amount]", in: [UK]}', "values are whole numbers, not 'UK'"),
    ('{field: "Sales[Country]", in: [1]}', "values are text, not 1 (quote a number"),
    ('{field: "Sales[Nope]", in: [UK]}', "has no column 'Nope'"),
])
def test_values_are_checked_against_the_columns_type(report, capsys, line, match):
    s = report / "specs" / "filtered.yaml"
    s.write_text(SPEC.replace('{field: "Sales[Country]", not_in: [UK]}', line)
                 .replace('      - {field: "Sales[Amount]", greater_than: 100}\n', ""))
    code, out = _apply(report, capsys)
    assert code == 2 and match in out, out


def test_a_column_of_another_type_is_refused(report, capsys, tmp_path):
    tmdl = report / "Fixture.SemanticModel" / "definition" / "tables" / "Sales.tmdl"
    tmdl.write_bytes(tmdl.read_bytes().replace(b"dataType: int64", b"dataType: double"))
    code, out = _apply(report, capsys)
    assert code == 2 and "is double; filters are verified on text (string) and whole-number" in out, out


# --- the module on its own -----------------------------------------------------------------------

def test_text_literals_double_their_quotes():
    f = filters.Filter("Sales", "Country", "in", ("O'Neil",))
    cond = filters.container(("p",), f)["filter"]["Where"][0]["Condition"]
    assert cond["In"]["Values"] == [[{"Literal": {"Value": "'O''Neil'"}}]]


def test_comparison_kinds_are_the_schemas():
    """The codes as the vendored semanticQuery schema names them (QueryComparisonKind)."""
    path = ROOT / "blueprint" / "pbir" / "schemas" / "item" / "report" / "definition" / "semanticQuery" / "1.4.0" / "schema.json"
    kinds = {k["description"]: k["const"] for k in json.loads(path.read_text())["definitions"]["QueryComparisonKind"]["anyOf"]}
    names = {"greater_than": "GreaterThan", "greater_or_equal": "GreaterThanOrEqual",
             "less_than": "LessThan", "less_or_equal": "LessThanOrEqual"}
    assert filters.COMPARISON_KIND == {k: kinds[v] for k, v in names.items()}
    assert set(filters.COMPARISON_KIND) == set(spec.COMPARISONS)


def test_the_annotation_holds_one_digest_per_filter():
    f = filters.container(("p",), filters.Filter("Sales", "Country", "in", ("UK",)))
    a = filters.annotation([f])
    assert a["value"] == f"{f['name']}={filters.digest(f)}"
    assert filters.mark({"annotations": [a]}) == {f["name"]: filters.digest(f)}
    assert filters.digest({**f, "howCreated": None, "ordinal": 3}) == filters.digest(f)


def test_nothing_to_do_leaves_the_document_as_it_is():
    doc = {"name": "x", "annotations": [{"name": "blueprint.visual", "value": "v"}]}
    assert filters.reconcile(doc, ("p", "v"), []).doc is doc


def test_rebind_drops_desktops_empty_cards_but_not_recorded_ones():
    col = {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Country"}}
    doc = {"visual": {"visualType": "clusteredColumnChart"}, "filterConfig": {"filters": [
        {"name": "ours", "field": col, "type": "Categorical"}, {"name": "auto", "field": col, "type": "Categorical"}]},
        "annotations": [{"name": "blueprint.filters", "value": "ours=0123456789abcdef"}]}
    out = render.with_bindings(doc, {"Category": [render.Binding("column", "Sales", "Region")]})
    assert [f["name"] for f in out["filterConfig"]["filters"]] == ["ours"]
    assert json.dumps(out["annotations"]) == json.dumps(doc["annotations"])
