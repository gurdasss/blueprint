"""Pie, table and KPI (probe 08): `bp apply` writes the query shapes Desktop wrote for them."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines
from blueprint.cli import main
from blueprint.pbir import jsonfmt
from blueprint.pbir.reader import read_report
from blueprint.slots import ContractError, contracts
from blueprint.validate import check_report
from tests.builders import snap_args

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"

# What examples/sales-mix.yaml held when pie was core: probe 08's three types on one page.
SPEC_TEXT = """\
page: Sales Mix
layout: standard-4-up
visuals:
  - type: kpi
    title: Total by Country
    slots: {value: "[Total Amount]", trend: "Sales[Country]"}
  - type: pie
    title: Share by Region
    slots: {category: "Sales[Region]", value: "[Total Amount]"}
  - type: table
    title: Detail
    slots: {columns: ["Sales[Country]", "Sales[Region]", "[Total Amount]"]}
"""


def col(name: str, active: bool = False) -> dict:
    p = {"field": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": name}},
         "queryRef": f"Sales.{name}", "nativeQueryRef": name}
    return {**p, "active": True} if active else p


MEASURE = {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Total Amount"}},
           "queryRef": "Sales.Total Amount", "nativeQueryRef": "Total Amount"}

# queryState exactly as Desktop wrote it in probe 08 (docs/probes/08-pie-table-kpi.diff; the table
# after step 06's reorder). Desktop's own extras (sortDefinition, drillFilterOtherVisuals) are left
# out, as for every type (probe 05).
DESKTOP = {
    "pieChart": {"Category": {"projections": [col("Region", active=True)]}, "Y": {"projections": [MEASURE]}},
    "tableEx": {"Values": {"projections": [col("Country"), col("Region"), MEASURE]}},
    "kpi": {"Indicator": {"projections": [MEASURE]}, "TrendLine": {"projections": [col("Country")]}},
}


def test_the_core_ships_every_probe_verified_type():
    """Types move into the core as their Desktop evidence is confirmed; what is left in the
    archive still needs an opt-in. `slicer` and `matrix` came first (probe 20 recorded the shapes,
    probe 21 showed Desktop accepts what `bp apply` writes), then `pie` and `donut` (probes 08 and
    11 for the shapes and the Legend drill-down, 22-24 for the rest and Desktop's save)."""
    assert sorted(contracts()) == [
        "area", "bar", "card", "column", "donut", "header", "kpi", "line", "map", "matrix",
        "multi-row-card", "pie", "scatter", "slicer", "stacked-bar", "stacked-column",
        "stacked-column-100", "table"]


def test_contracts_ship_the_probed_types():
    c = contracts()
    assert (c["pie"].visual_type, c["table"].visual_type, c["kpi"].visual_type) == ("pieChart", "tableEx", "kpi")
    assert c["table"].slots["columns"].accepts == ("column", "measure", "hierarchy")


def test_apply_writes_desktops_query_shapes(tmp_path: Path):
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    spec_path = tmp_path / "sales-mix.yaml"
    spec_path.write_text(SPEC_TEXT)
    assert main(["apply", str(spec_path), "--report", str(report), "--guidelines", str(GUIDE)]) == 0

    made = {}
    for f in report.glob("definition/pages/*/visuals/*/visual.json"):
        doc = jsonfmt.load(f)
        if any(a.get("name") == "blueprint.visual" for a in doc.get("annotations", [])):
            made[doc["visual"]["visualType"]] = doc
    assert set(made) == set(DESKTOP)
    for vtype, doc in made.items():
        assert doc["visual"]["query"]["queryState"] == DESKTOP[vtype], vtype
    # kpi fills the kpi-row region; pie and table take the two main regions in spec order.
    pos = {t: (d["position"]["x"], d["position"]["y"]) for t, d in made.items()}
    assert pos == {"kpi": (16, 96), "pieChart": (16, 272), "tableEx": (648, 272)}

    # bp check passes what apply built (the fixture's hand-made page and base theme have findings).
    names = {d["name"] for d in made.values()}
    findings = check_report(read_report(report), guidelines.load(GUIDE)).findings
    assert [f for f in findings if f.visual in names] == []


def _fixture_with_target(tmp_path: Path) -> Path:
    """Fixture 02 plus the measure probe 10 created in Desktop, inserted where Desktop put it."""
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    tmdl = tmp_path / "proj" / "Fixture.SemanticModel" / "definition" / "tables" / "Sales.tmdl"
    text = tmdl.read_bytes().decode()
    measure = ("\tmeasure 'Target Amount' = 600\r\n\t\tformatString: 0\r\n"
               "\t\tlineageTag: 9ab090f9-bd7f-43c4-82be-86470a46784b\r\n\r\n")
    tmdl.write_bytes(text.replace("\tcolumn Country", measure + "\tcolumn Country", 1).encode())
    return tmp_path / "proj" / "Fixture.Report"


def _made(report: Path) -> dict[str, dict]:
    out = {}
    for f in report.glob("definition/pages/*/visuals/*/visual.json"):
        doc = jsonfmt.load(f)
        if any(a.get("name") == "blueprint.visual" for a in doc.get("annotations", [])):
            out[doc["visual"]["visualType"]] = doc
    return out


def test_kpi_target_matches_probe_10(tmp_path: Path):
    report = _fixture_with_target(tmp_path)
    spec = tmp_path / "kpi-target.yaml"
    spec.write_text('page: K\nlayout: standard-4-up\nvisuals:\n  - type: kpi\n    title: T\n'
                    '    slots: {value: "[Total Amount]", trend: "Sales[Country]", target: "[Target Amount]"}\n')
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    state = _made(report)["kpi"]["visual"]["query"]["queryState"]
    target = {**MEASURE, "field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}},
                                               "Property": "Target Amount"}},
              "queryRef": "Sales.Target Amount", "nativeQueryRef": "Target Amount"}
    # Desktop's queryState from probe 10 step 03, in its order: roles sorted, not in well order.
    assert list(state.items()) == [("Goal", {"projections": [target]}),
                                   ("Indicator", {"projections": [MEASURE]}),
                                   ("TrendLine", {"projections": [col("Country")]})]


def test_roles_are_written_in_alphabetical_order_whatever_the_spec_order(tmp_path: Path):
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    spec = tmp_path / "order.yaml"
    spec.write_text('page: O\nlayout: standard-4-up\nvisuals:\n  - type: column\n    title: C\n'
                    '    slots: {value: "[Total Amount]", category: "Sales[Region]"}\n')
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    assert list(_made(report)["clusteredColumnChart"]["visual"]["query"]["queryState"]) == ["Category", "Y"]


def test_target_takes_a_measure_not_a_column(tmp_path: Path):
    report = _fixture_with_target(tmp_path)
    spec = tmp_path / "bad.yaml"
    spec.write_text('page: B\nvisuals:\n  - type: kpi\n'
                    '    slots: {value: "[Total Amount]", trend: "Sales[Country]", target: "Sales[Amount]"}\n')
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) != 0


def test_reapply_refuses_a_target_swapped_for_a_column_in_desktop(tmp_path: Path, capsys):
    """A Desktop edit to a Blueprint visual's fields is refused, not silently undone (its
    blueprint.bindings fingerprint no longer matches); --overwrite-edits puts the spec back."""
    report = _fixture_with_target(tmp_path)
    spec = tmp_path / "kpi-target.yaml"
    spec.write_text('page: K\nlayout: standard-4-up\nvisuals:\n  - type: kpi\n    title: T\n'
                    '    slots: {value: "[Total Amount]", trend: "Sales[Country]", target: "[Target Amount]"}\n')
    args = ["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]
    assert main(args) == 0
    # probe 10 step 04, done to Blueprint's KPI: Target becomes "Sum of Amount"
    path = next(f for f in report.glob("definition/pages/*/visuals/*/visual.json")
                if jsonfmt.load(f)["visual"]["visualType"] == "kpi")
    doc = jsonfmt.load(path)
    doc["visual"]["query"]["queryState"]["Goal"]["projections"] = [{
        "field": {"Aggregation": {"Expression": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}},
                                                            "Property": "Amount"}}, "Function": 0}},
        "queryRef": "Sum(Sales.Amount)", "nativeQueryRef": "Sum of Amount"}]
    path.write_bytes(jsonfmt.dump_bytes(doc))
    capsys.readouterr()
    assert main(args) != 0
    err = capsys.readouterr().err
    assert "its fields were changed in Desktop since Blueprint wrote them" in err
    assert main(["describe", "--report", str(report), "--section", "pages", "--json"]) == 0
    pages = json.loads(capsys.readouterr().out)["pages"]
    [kpi] = [v for p in pages for v in p["visuals"] if v["type"] == "kpi"]
    assert kpi["slots"]["target"] == "Sum(Sales[Amount])"  # describe shows the Desktop edit
    capsys.readouterr()
    assert main([*args, "--overwrite-edits"]) == 0
    assert "rebind" in capsys.readouterr().out
    assert jsonfmt.load(path)["visual"]["query"]["queryState"]["Goal"]["projections"][0]["field"] == {
        "Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Target Amount"}}
    capsys.readouterr()
    assert main(args) == 0 and capsys.readouterr().out.startswith("No changes.")


def test_pie_drill_down_and_details_match_probe_11(tmp_path: Path):
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    spec = tmp_path / "pie.yaml"
    spec.write_text('page: P\nlayout: standard-4-up\nvisuals:\n'
                    '  - type: pie\n    title: Drill\n'
                    '    slots: {category: ["Sales[Country]", "Sales[Region]"], value: "[Total Amount]"}\n'
                    '  - type: pie\n    title: Split\n'
                    '    slots: {category: "Sales[Country]", details: "Sales[Region]", value: "[Total Amount]"}\n')
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    pies = {}
    for f in report.glob("definition/pages/*/visuals/*/visual.json"):
        doc = jsonfmt.load(f)
        if doc["visual"]["visualType"] == "pieChart":
            pies[doc["visual"]["visualContainerObjects"]["title"][0]["properties"]["text"]["expr"]["Literal"]["Value"]] = doc
    # probe 11 step 02: an ordered drill-down in Category. Every level active, as in Desktop's own
    # column chart (fixture 02), which Desktop accepted from Blueprint in probe 05.
    assert pies["'Drill'"]["visual"]["query"]["queryState"] == {
        "Category": {"projections": [col("Country", active=True), col("Region", active=True)]},
        "Y": {"projections": [MEASURE]}}
    # probe 11 step 04: Details is role Series, with no "active", and roles in alphabetical order.
    state = pies["'Split'"]["visual"]["query"]["queryState"]
    assert list(state.items()) == [("Category", {"projections": [col("Country", active=True)]}),
                                   ("Series", {"projections": [col("Region")]}),
                                   ("Y", {"projections": [MEASURE]})]


def test_line_and_bar_match_probe_12(tmp_path: Path):
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    spec = tmp_path / "charts.yaml"
    spec.write_text('page: C\nlayout: standard-4-up\nvisuals:\n'
                    '  - type: line\n    title: Line\n'
                    '    slots: {category: "Sales[Country]", value: "[Total Amount]", legend: "Sales[Region]"}\n'
                    '  - type: bar\n    title: Bar\n'
                    '    slots: {category: ["Sales[Country]", "Sales[Region]"], value: "[Total Amount]"}\n')
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    made = _made(report)
    # probe 12 step 05 (line with Legend) and step 04 (bar drill-down), roles in Desktop's order
    assert list(made["lineChart"]["visual"]["query"]["queryState"].items()) == [
        ("Category", {"projections": [col("Country", active=True)]}),
        ("Series", {"projections": [col("Region")]}),
        ("Y", {"projections": [MEASURE]})]
    assert made["clusteredBarChart"]["visual"]["query"]["queryState"] == {
        "Category": {"projections": [col("Country", active=True), col("Region", active=True)]},
        "Y": {"projections": [MEASURE]}}



# --- inherits: (docs/visuals.md) -------------------------------------------------------

def _dir(tmp_path: Path, **files: str) -> tuple[Path, ...]:
    """A directory of contract YAMLs, as a client's extensions.custom_visuals.search_path."""
    d = tmp_path / "my-visuals"
    d.mkdir(exist_ok=True)
    for name, text in files.items():
        (d / f"{name}.yaml").write_text(text)
    return (d,)


def test_inherits_copies_slots_options_and_region(tmp_path: Path):
    """The documented behaviour: slots, options and region come from the parent; the child
    declares its own type and visual_type."""
    extra = _dir(tmp_path, waterfall="type: waterfall\nvisual_type: waterfallChart\n"
                                     "inherits: column\n")
    c = contracts(extra)["waterfall"]
    parent = contracts()["column"]
    assert (c.type, c.visual_type) == ("waterfall", "waterfallChart")
    assert (c.slots, c.options, c.region) == (parent.slots, parent.options, parent.region)


def test_a_child_overrides_slot_by_slot_and_adds_its_own(tmp_path: Path):
    extra = _dir(tmp_path, trend="""\
type: trend
visual_type: trendChart
inherits: column
region: kpi-row
slots:
  value: { role: Y, accepts: measure, required: true }   # no longer a list
  legend: { role: Series, accepts: column }              # restated (column has one since probe 32)
options: {}                                              # this type has none
""")
    c = contracts(extra)["trend"]
    assert c.region == "kpi-row"
    assert list(c.slots) == ["category", "value", "legend"]          # parent's first, then new
    assert c.slots["category"] == contracts()["column"].slots["category"]  # untouched
    assert c.slots["value"].ordered is False                          # overridden
    # a section the child writes as empty is empty: a client's file is followed to the letter,
    # and an inherited option it can't drop would be a guess about its own visual
    assert c.options == {} and contracts()["column"].options


def test_inherits_chains(tmp_path: Path):
    extra = _dir(tmp_path,
                 mid="type: mid\nvisual_type: midChart\ninherits: column\nregion: kpi-row\n",
                 leaf="type: leaf\nvisual_type: leafChart\ninherits: mid\n")
    c = contracts(extra)["leaf"]
    assert (c.region, list(c.slots)) == ("kpi-row", ["category", "value", "legend"])


def test_type_and_visual_type_are_never_inherited(tmp_path: Path):
    extra = _dir(tmp_path, clone="type: clone\ninherits: column\n")
    with pytest.raises(ContractError, match="visual_type is never inherited"):
        contracts(extra)


def test_a_cycle_is_refused(tmp_path: Path):
    extra = _dir(tmp_path,
                 a="type: a\nvisual_type: aChart\ninherits: b\n",
                 b="type: b\nvisual_type: bChart\ninherits: a\n")
    with pytest.raises(ContractError, match="inherits is a cycle"):
        contracts(extra)


def test_inheriting_itself_is_refused(tmp_path: Path):
    extra = _dir(tmp_path, me="type: me\nvisual_type: meChart\ninherits: me\n")
    with pytest.raises(ContractError, match="inherits is a cycle"):
        contracts(extra)


def test_an_unknown_parent_names_what_is_loaded(tmp_path: Path):
    extra = _dir(tmp_path, odd="type: odd\nvisual_type: oddChart\ninherits: gauge\n")
    with pytest.raises(ContractError, match="inherits unknown type 'gauge' .*loaded: area"):
        contracts(extra)


def test_two_types_may_not_claim_one_pbir_visual(tmp_path: Path):
    """The manifest and the probe replays key by visual_type, so a duplicate would shadow."""
    extra = _dir(tmp_path, twin="type: twin\nvisual_type: clusteredColumnChart\n"
                                "inherits: column\n")
    with pytest.raises(ContractError, match="'clusteredColumnChart' is claimed by both"):
        contracts(extra)


def test_a_duplicate_type_name_is_refused(tmp_path: Path):
    extra = _dir(tmp_path, column="type: column\nvisual_type: other\nregion: main\n")
    with pytest.raises(ContractError, match="visual type 'column' is defined twice"):
        contracts(extra)


def test_a_core_contract_can_be_a_parent_of_a_clients_own_type(tmp_path: Path):
    """A client's own type, in its own directory, may inherit a core one."""
    extra = _dir(tmp_path, ring="type: ring\nvisual_type: ringChart\ninherits: donut\n")
    c = contracts(extra)["ring"]
    assert list(c.slots) == list(contracts()["donut"].slots)


def test_bar_inherits_column_now_that_a_probe_covers_its_options():
    """Why this took a probe rather than an edit: bar's slots were always column's, but `options`
    are not slots. Probe 23 verified data labels and legend position on the column and stacked
    charts, never on the clustered bar, so inheriting them would have shipped a guess. Probe 31
    wrote them onto a bar, Desktop drew and kept them, and only then did the two become the same
    contract apart from the PBIR type."""
    core = contracts()
    bar, column = core["bar"], core["column"]
    assert (bar.slots, bar.options, bar.region) == (column.slots, column.options, column.region)
    assert (bar.visual_type, column.visual_type) == ("clusteredBarChart", "clusteredColumnChart")
    raw = yaml.safe_load((ROOT / "blueprint" / "visuals" / "bar.yaml").read_text())
    assert raw["inherits"] == "column" and "slots" not in raw and "options" not in raw


def test_line_states_its_own_slots_because_it_differs():
    """line adds a legend slot and excludes a measure list beside it (probes 27, 28), so it says
    so itself rather than inheriting and restating most of what it overrides."""
    line = contracts()["line"]
    assert "legend" in line.slots and line.slots["value"].list_excludes == ("legend",)


# --- the opt-in has to reach every command that touches the manifest -----------------------

PIE_SPEC = """\
page: Pie Page
layout: standard-4-up
visuals:
  - {type: header, title: Pie Page}
  - {type: pie, title: Share, slots: {category: "Sales[Region]", value: "[Total Amount]"}}
"""


def _pie_entry(report: Path) -> dict:
    data = json.loads((report / ".blueprint.manifest.json").read_text(encoding="utf-8"))
    return next(v for p in data["pages"] for v in p["visuals"]
                if v.get("type") in ("pie", "pieChart"))


def _report_with_a_pie(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    spec = tmp_path / "pie.yaml"
    spec.write_text(PIE_SPEC)
    assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    assert _pie_entry(report)["type"] == "pie"
    return report


def test_snap_keeps_the_manifests_spec_types(tmp_path: Path):
    """The manifest is built from contracts: for a type no contract describes, `bp apply --snap` rewrites
    the entry as its PBIR type with raw query roles ("pieChart", Category/Y) and `bp check` then
    calls the manifest stale. Every probe-verified type is core now, so a plain run keeps them."""
    report = _report_with_a_pie(tmp_path)
    assert main(["apply", "--report", str(report), *snap_args(str(report)), "--guidelines", str(GUIDE)]) == 0
    entry = _pie_entry(report)
    assert (entry["type"], list(entry["slots"])) == ("pie", ["category", "value"])


def test_the_flag_adds_to_the_guidelines_opt_in_instead_of_replacing_it(tmp_path: Path):
    """`merge()` replaces a list, so a plain override layer would drop the report's own
    search_path and turn its pages into "unknown type"."""
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "ring.yaml").write_text("type: ring\nvisual_type: ringChart\ninherits: donut\n")
    theirs = tmp_path / "theirs"
    theirs.mkdir()
    (theirs / "gauge.yaml").write_text(
        "type: gauge\nvisual_type: gaugeChart\nregion: main\n"
        "slots:\n  value: { role: Y, accepts: measure, required: true }\n")
    g = tmp_path / "g.yaml"
    g.write_text(f'extensions:\n  custom_visuals:\n    search_path: ["{theirs}"]\n')
    rules = guidelines.load(g, visuals=[mine])
    assert set(rules.visuals) == {theirs, mine}
    assert {"gauge", "ring"} <= set(contracts(rules.visuals))  # both reachable


def test_a_visuals_directory_that_does_not_exist_is_refused_by_either_route(tmp_path: Path,
                                                                           capsys):
    """Both ways in are checked the same way. `--visuals` used to load nothing and exit 0, so a
    path that had gone away (`blueprint/visuals/archive`, removed in v0.8.0) looked like it
    worked — a test in this repo carried one for a release before anyone noticed."""
    gone = tmp_path / "gone"
    with pytest.raises(guidelines.GuidelinesError, match="--visuals: .*gone is not a directory"):
        guidelines.load(GUIDE, visuals=[gone])

    g = tmp_path / "g.yaml"
    g.write_text(f'extensions:\n  custom_visuals:\n    search_path: ["{gone}"]\n')
    with pytest.raises(guidelines.GuidelinesError,
                       match="search_path: .*gone is not a directory"):
        guidelines.load(g)

    assert main(["describe", "--guidelines", str(GUIDE), "--visuals", str(gone)]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_active_levels_is_refused_unless_it_is_first_or_all(tmp_path: Path):
    extra = _dir(tmp_path, odd="type: odd\nvisual_type: oddChart\nregion: main\nslots:\n"
                               "  field: { role: Values, accepts: column, active: true, active_levels: deepest }\n")
    with pytest.raises(ContractError, match="active_levels must be first or all"):
        contracts(extra)


def test_active_levels_all_needs_an_active_slot(tmp_path: Path):
    """On a well Desktop doesn't mark at all it says nothing, so it is a typo, not a setting."""
    extra = _dir(tmp_path, odd="type: odd\nvisual_type: oddChart\nregion: main\nslots:\n"
                               "  field: { role: Values, accepts: column, active_levels: all }\n")
    with pytest.raises(ContractError, match="active_levels needs active: true"):
        contracts(extra)


def test_the_two_hierarchy_wells_say_how_many_levels_they_mark():
    """Probes 39 and 40: a matrix's Rows marks the first level, a slicer's Field every level."""
    c = contracts()
    assert c["matrix"].slots["rows"].active_levels == "first"
    assert c["matrix"].all_level_roles == frozenset()
    assert c["slicer"].slots["field"].active_levels == "all"
    assert c["slicer"].all_level_roles == frozenset({"Values"})
    assert "hierarchy" in c["matrix"].slots["rows"].accepts
    assert "hierarchy" in c["slicer"].slots["field"].accepts
    # probe 39 never put a hierarchy in a matrix's Columns, so it still refuses one
    assert "hierarchy" not in c["matrix"].slots["columns"].accepts


# --- what docs/visuals.md says about loading, checked rather than read ----------------------
# Each of these was a sentence in that file before it was a test. Prose has no test, and the first
# version of the file described a loader that didn't exist, so the claims that can be run are.

def test_an_empty_slots_section_clears_the_parents_slots_but_not_its_options(tmp_path: Path):
    """The doc's "what inherits copies" table: mentioned but empty means none, per section."""
    extra = _dir(tmp_path, bare="type: bare\nvisual_type: bareChart\ninherits: column\nslots: {}\n")
    c = contracts(extra)["bare"]
    assert c.slots == {}
    assert c.options == contracts()["column"].options  # a section it didn't mention is inherited


def test_a_contracts_file_name_must_equal_its_type(tmp_path: Path):
    extra = _dir(tmp_path, wrong="type: other\nvisual_type: otherChart\nregion: main\nslots: {}\n")
    with pytest.raises(ContractError, match="type 'other' must match the file name"):
        contracts(extra)


def test_a_core_contract_cannot_inherit_from_outside_the_core(tmp_path: Path, monkeypatch):
    """The core must load on its own, whatever directories a client adds. The loader decides
    "core" by directory, so point it at a throwaway one rather than editing a shipped file."""
    from blueprint import slots

    core = tmp_path / "core"
    outside = tmp_path / "outside"
    core.mkdir()
    outside.mkdir()
    (outside / "q.yaml").write_text("type: q\nvisual_type: qChart\nregion: main\nslots: {}\n")
    (core / "c.yaml").write_text("type: c\nvisual_type: cChart\ninherits: q\n")
    monkeypatch.setattr(slots, "VISUALS_DIR", core)
    slots.contracts.cache_clear()
    try:
        with pytest.raises(ContractError, match="a core contract can't inherit 'q'"):
            contracts((outside,))
    finally:
        slots.contracts.cache_clear()  # don't leave a cache built from the fake core behind


def test_only_hierarchy_taking_types_say_so_in_category():
    """docs/visuals.md says the stacked charts and area take a plain column in `category`, not a
    model hierarchy, which is why they are not `inherits: column`."""
    c = contracts()
    assert "hierarchy" in c["column"].slots["category"].accepts
    for name in ("stacked-column", "stacked-bar", "stacked-column-100", "area"):
        assert c[name].slots["category"].accepts == ("column",), name


def test_the_examples_in_visuals_md_load(tmp_path: Path):
    """The "Adding a new visual" examples are what a client copies, so they have to be accepted
    by the loader as written. Pull every fenced yaml block headed `# my-visuals/<type>.yaml` out
    of the doc instead of repeating them here, where they could drift from it."""
    import re

    text = (ROOT / "docs" / "visuals.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```yaml\n# my-visuals/([a-z0-9-]+)\.yaml\n(.*?)```", text, re.DOTALL)
    assert {name for name, _ in blocks} >= {"waterfall", "gauge"}, "the doc's examples moved"
    extra = _dir(tmp_path, **{name: f"# my-visuals/{name}.yaml\n{body}" for name, body in blocks})
    loaded = contracts(extra)
    assert list(loaded["waterfall"].slots) == list(contracts()["column"].slots)
    assert list(loaded["gauge"].slots) == ["value", "target"]
    assert loaded["gauge"].slots["target"].accepts == ("measure",)


def test_the_documented_custom_visuals_block_resolves_against_the_guidelines_file(tmp_path: Path):
    """The `extensions: custom_visuals: search_path: ["my-visuals"]` block in the doc, in a
    guidelines file, from a directory that is not the current one."""
    folder = tmp_path / "client"
    (folder / "my-visuals").mkdir(parents=True)
    (folder / "my-visuals" / "waterfall.yaml").write_text(
        "type: waterfall\nvisual_type: waterfallChart\ninherits: column\n")
    (folder / "g.yaml").write_text(
        'version: 1\nname: x\nextensions:\n  custom_visuals:\n    search_path: ["my-visuals"]\n')
    rules = guidelines.load(folder / "g.yaml")
    assert rules.visuals == ((folder / "my-visuals").resolve(),)
    assert "waterfall" in contracts(rules.visuals)
    assert "waterfall" not in contracts()


@pytest.mark.parametrize("command, with_manifest, reads", [
    (["check", "--guidelines", str(GUIDE)], False, False),
    (["check", "--guidelines", str(GUIDE)], True, True),
    (["apply", "--snap", "6a692d13619c1d4c0146", "--dry-run", "--guidelines", str(GUIDE)], True, False),
    (["apply", "--snap", "6a692d13619c1d4c0146", "--guidelines", str(GUIDE)], True, True),
    (["describe", "--guidelines", str(GUIDE)], False, True),
])
def test_contracts_are_read_lazily_not_at_startup(command, with_manifest, reads, tmp_path: Path):
    """docs/visuals.md says the contracts are read the first time something asks and cached, so
    a command with no use for a visual type never reads them. check and `apply --snap` read them
    only when the report carries a Blueprint manifest (they compare against it, or refresh it after
    writing); describe always does (so does apply with specs, covered everywhere else).

    The first version of this test had no manifest case, so it passed on a report where check
    reads nothing and the doc said check never reads contracts: wrong, and nothing noticed. A
    fresh interpreter, because this process has long since filled the cache, and clearing it
    first would hide a load at import time, which is exactly what "not at startup" rules out."""
    import subprocess
    import sys

    # A copy: `card_chart_fixture` is the committed fixture itself, and `apply` writes.
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    if with_manifest:
        spec_path = ROOT / "examples" / "sales-overview.yaml"
        assert main(["apply", str(spec_path), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    code = ("import sys; from blueprint import cli, slots\n"
            "try: cli.main(sys.argv[1:])\nexcept SystemExit: pass\n"
            "print(slots.contracts.cache_info().misses)")
    out = subprocess.run([sys.executable, "-c", code, command[0], "--report", str(report),
                          *command[1:]], capture_output=True, text=True, cwd=ROOT, check=True)
    assert (int(out.stdout.strip().splitlines()[-1]) > 0) is reads
