"""Tooltip pages (probe 61): a spec's `tooltip:` page at the guidelines' canvas.tooltip, its own
tooltip fields, `hidden:`, and a chart's `tooltip_page:`."""

import shutil
from pathlib import Path

import pytest

from blueprint import guidelines
from blueprint.cli import main
from blueprint.pbir import jsonfmt, tooltips
from blueprint.pbir.reader import read_report
from blueprint.validate import check_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"

TIP = """page: Country tip
layout: one-up
tooltip: {fields: ["Sales[Country]"]}
hidden: true
visuals:
  - {type: header, title: Country}
  - {type: card, id: tip-card, title: Amount, region: main, slots: {value: "[Total Amount]"}}
"""
MAIN = """page: Tips
layout: two-up
visuals:
  - {type: header, title: Tips}
  - {type: column, id: c, title: C, tooltip_page: Country tip,
     slots: {category: "Sales[Country]", value: "[Total Amount]"}}
  - {type: line, id: l, title: L, slots: {category: "Sales[Country]", value: "[Total Amount]"}}
"""


@pytest.fixture
def proj(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    return tmp_path / "proj"


def _write(proj: Path, name: str, text: str) -> Path:
    path = proj / name
    path.write_text(text, encoding="utf-8")
    return path


def _apply(proj: Path, *specs: Path, extra: tuple[str, ...] = ()) -> int:
    return main(["apply", *map(str, specs), "--report", str(proj), "--guidelines", str(GUIDE), *extra])


def _page(proj: Path, name: str) -> dict:
    [doc] = [d for d in (jsonfmt.load(p) for p in proj.glob("Fixture.Report/definition/pages/*/page.json"))
             if d["displayName"] == name]
    return doc


def _visual(proj: Path, spec_id: str) -> dict:
    for p in proj.glob("Fixture.Report/definition/pages/*/visuals/*/visual.json"):
        doc = jsonfmt.load(p)
        if {"name": "blueprint.visual", "value": spec_id} in doc.get("annotations", []):
            return doc
    raise AssertionError(spec_id)


def _written(capsys) -> list[str]:
    return [ln[2:] for ln in capsys.readouterr().out.splitlines() if ln[:2] in ("A ", "M ")]


def test_a_tooltip_page_is_written_as_desktop_wrote_one(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    page = _page(proj, "Country tip")
    assert list(page) == ["$schema", "name", "displayName", "displayOption", "height", "width",
                          "filterConfig", "pageBinding", "visibility", "type", "annotations"]
    assert (page["displayOption"], page["width"], page["height"]) == ("ActualSize", 400, 300)
    assert (page["type"], page["visibility"]) == ("Tooltip", "HiddenInViewMode")
    [flt] = page["filterConfig"]["filters"]
    country = {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Country"}}
    assert flt == {"name": flt["name"], "field": country, "type": "Categorical", "howCreated": "Drillthrough"}
    binding = page["pageBinding"]
    assert set(binding) == {"name", "type", "parameters"} and binding["type"] == "Tooltip"
    assert binding["parameters"] == [{"name": binding["parameters"][0]["name"], "boundFilter": flt["name"],
                                      "asAggregation": False, "qnaSingleSelectRequired": False,
                                      "fieldExpr": country}]


def test_a_tooltip_page_with_no_fields_has_no_binding(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP.replace('{fields: ["Sales[Country]"]}', "{}")
                               .replace("hidden: true\n", ""))) == 0
    page = _page(proj, "Country tip")
    assert page["type"] == "Tooltip" and "pageBinding" not in page and "filterConfig" not in page
    assert "visibility" not in page


def test_a_chart_points_at_the_tooltip_page_by_folder(proj: Path, capsys):
    assert _apply(proj, _write(proj, "tip.yaml", TIP), _write(proj, "main.yaml", MAIN)) == 0
    folder = _page(proj, "Country tip")["name"]
    column = _visual(proj, "c")
    assert column["visual"]["visualContainerObjects"]["visualTooltip"] == [
        {"properties": {"section": {"expr": {"Literal": {"Value": f"'{folder}'"}}}}}]
    assert "visualTooltip" not in _visual(proj, "l")["visual"].get("visualContainerObjects", {})
    capsys.readouterr()
    assert _apply(proj, proj / "tip.yaml", proj / "main.yaml") == 0
    assert set(_written(capsys)) <= {".blueprint.manifest.json"}  # a re-run changes nothing


def test_the_tooltip_page_can_be_applied_first_or_already_there(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    assert _apply(proj, _write(proj, "main.yaml", MAIN)) == 0  # found in the report this time
    assert tooltips.linked(_visual(proj, "c")) == _page(proj, "Country tip")["name"]


@pytest.mark.parametrize(("specs", "match"), [
    (("main",), "no tooltip page 'Country tip'"),
    (("plain", "main"), "has no `tooltip:`, so it isn't a tooltip page"),
])
def test_a_tooltip_page_that_isnt_one_is_refused(proj: Path, capsys, specs, match):
    files = {"main": ("main.yaml", MAIN),
             "plain": ("tip.yaml", TIP.replace('tooltip: {fields: ["Sales[Country]"]}\nhidden: true\n', "")
                       .replace("layout: one-up", "layout: two-up"))}
    assert _apply(proj, *[_write(proj, *files[s]) for s in specs]) == 2
    assert match in capsys.readouterr().err


def test_an_existing_report_page_is_not_a_tooltip_page(proj: Path, capsys):
    assert _apply(proj, _write(proj, "main.yaml", MAIN.replace("tooltip_page: Country tip", "tooltip_page: Overview"))) == 2
    assert "page 'Overview' isn't a tooltip page" in capsys.readouterr().err


def test_a_card_cant_show_a_tooltip_page(proj: Path, capsys):
    spec = TIP.replace("region: main,", "region: main, tooltip_page: Country tip,")
    assert _apply(proj, _write(proj, "tip.yaml", spec)) == 2
    assert "a card can't show a tooltip page" in capsys.readouterr().err


def test_a_page_never_changes_kind(proj: Path, capsys):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    plain = TIP.replace('tooltip: {fields: ["Sales[Country]"]}\n', "")
    assert _apply(proj, _write(proj, "tip.yaml", plain)) == 2
    assert "is a tooltip page in the report, but the spec makes it a report page" in capsys.readouterr().err


def test_changed_fields_are_rewritten_and_an_edit_in_desktop_is_refused(proj: Path, capsys):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    assert _apply(proj, _write(proj, "tip.yaml", TIP.replace("Sales[Country]", "Sales[Region]"))) == 0
    page = _page(proj, "Country tip")
    assert [f["field"]["Column"]["Property"] for f in page["filterConfig"]["filters"]] == ["Region"]
    assert tooltips.bound_columns(page) == [("Sales", "Region")]
    # an edit in Desktop: the binding now names Country
    path = next(proj.glob(f"Fixture.Report/definition/pages/{page['name']}/page.json"))
    param = page["pageBinding"]["parameters"][0]
    param["fieldExpr"]["Column"]["Property"] = "Country"
    path.write_bytes(jsonfmt.dump_bytes(page))
    capsys.readouterr()
    assert _apply(proj, proj / "tip.yaml") == 2
    assert "tooltip fields are now Sales[Country]" in capsys.readouterr().err
    assert _apply(proj, proj / "tip.yaml", extra=("--overwrite-edits",)) == 0
    assert tooltips.bound_columns(_page(proj, "Country tip")) == [("Sales", "Region")]


def test_dropping_hidden_leaves_the_page_hidden(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    assert _apply(proj, _write(proj, "tip.yaml", TIP.replace("hidden: true\n", ""))) == 0
    assert _page(proj, "Country tip")["visibility"] == "HiddenInViewMode"  # unhiding isn't probed


def test_a_tooltip_field_that_is_also_a_page_filter_is_refused(proj: Path, capsys):
    spec = TIP.replace("hidden: true\n", 'hidden: true\nfilters: [{field: "Sales[Country]"}]\n')
    assert _apply(proj, _write(proj, "tip.yaml", spec)) == 2
    assert "is also a page filter" in capsys.readouterr().err


def test_a_measure_is_not_a_tooltip_field(proj: Path, capsys):
    assert _apply(proj, _write(proj, "tip.yaml", TIP.replace('"Sales[Country]"]', '"[Total Amount]"]'))) == 2
    assert "must be a column" in capsys.readouterr().err


def test_the_size_comes_from_canvas_tooltip(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP),
                  extra=("--set", "canvas.tooltip.width=320", "--set", "canvas.tooltip.height=240")) == 0
    page = _page(proj, "Country tip")
    assert (page["width"], page["height"]) == (320, 240)


def test_check_holds_a_tooltip_page_to_canvas_tooltip(proj: Path):
    assert _apply(proj, _write(proj, "tip.yaml", TIP)) == 0
    rules = guidelines.load(GUIDE)
    folder = _page(proj, "Country tip")["name"]
    tip = lambda r: [f for f in check_report(read_report(proj / "Fixture.Report"), r).findings
                     if f.rule == "page-size" and f.page == folder]
    assert tip(rules) == []
    small = guidelines.load(GUIDE, overrides={"canvas": {"tooltip": {"width": 320}}})
    [finding] = tip(small)
    assert "tooltip page is 400x300, canvas.tooltip is 320x300" in finding.message


def test_an_unknown_key_under_canvas_tooltip_is_refused(tmp_path: Path):
    g = tmp_path / "g.yaml"
    g.write_text("canvas: {width: 1280, height: 720, tooltip: {widht: 400}}\n", encoding="utf-8")
    with pytest.raises(guidelines.GuidelinesError, match=r"canvas\.tooltip\.widht \(did you mean width\?\)"):
        guidelines.load(g)


def test_a_draft_of_a_tooltip_page_says_it_is_one(proj: Path, capsys):
    assert _apply(proj, _write(proj, "tip.yaml", TIP), _write(proj, "main.yaml", MAIN)) == 0
    # drop Blueprint's marks so the pages read as hand-built
    for p in proj.glob("Fixture.Report/definition/pages/**/*.json"):
        doc = jsonfmt.load(p)
        if isinstance(doc, dict) and "annotations" in doc:
            doc["annotations"] = [a for a in doc["annotations"] if not a["name"].startswith("blueprint.")]
            if not doc["annotations"]:
                del doc["annotations"]
            p.write_bytes(jsonfmt.dump_bytes(doc))
    capsys.readouterr()
    assert main(["new", "spec", str(proj / "d1.yaml"), "--from-page", "Country tip", "--report", str(proj),
                 "--guidelines", str(GUIDE)]) == 0
    text = (proj / "d1.yaml").read_text(encoding="utf-8")
    assert 'tooltip: {"fields": ["Sales[Country]"]}' in text and "hidden: true" in text
    assert "Drillthrough" not in text  # the tooltip field's filter is the binding, not a filter
    assert main(["new", "spec", str(proj / "d2.yaml"), "--from-page", "Tips", "--report", str(proj),
                 "--guidelines", str(GUIDE)]) == 0
    assert 'tooltip_page: "Country tip"' in (proj / "d2.yaml").read_text(encoding="utf-8")
