"""The Tooltips well (probe 61): a `tooltips` slot on the column, bar, line and pie charts.

Desktop stores it as role `Tooltips`, its projections the shape of any measure well; a text
column's Min is what it labels "First" (`Min(Sales.Region)`, `First Region`).
"""

import shutil
from pathlib import Path

import pytest

from blueprint.cli import main
from blueprint.pbir import jsonfmt

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"


@pytest.fixture
def report(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    return tmp_path / "proj" / "Fixture.Report"


def _apply(report: Path, visual: str, name: str = "tips.yaml") -> int:
    spec = report.parent.parent / name
    spec.write_text("page: Tips\nlayout: two-up\nvisuals:\n  - {type: header, title: Tips}\n"
                    + visual, encoding="utf-8")
    return main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)])


def _state(report: Path, visual_type: str) -> dict:
    for f in report.glob("definition/pages/*/visuals/*/visual.json"):
        doc = jsonfmt.load(f)
        if doc["visual"]["visualType"] == visual_type and doc.get("annotations"):
            return doc["visual"]["query"]["queryState"]
    raise AssertionError(visual_type)


@pytest.mark.parametrize(("spec_type", "visual_type"), [
    ("column", "clusteredColumnChart"), ("bar", "clusteredBarChart"),
    ("line", "lineChart"), ("pie", "pieChart")])
def test_tooltips_are_written_as_desktop_wrote_them(report: Path, spec_type, visual_type):
    assert _apply(report, f"  - type: {spec_type}\n    title: T\n    slots:\n"
                          "      category: Sales[Country]\n      value: \"[Total Amount]\"\n"
                          "      tooltips: [\"[Total Amount]\", {field: \"Sales[Amount]\", aggregate: sum},\n"
                          "                 {field: \"Sales[Region]\", aggregate: min}]\n") == 0
    state = _state(report, visual_type)
    assert list(state) == sorted(state)  # Desktop's order: Category, Tooltips, Y
    measure, summed, text = state["Tooltips"]["projections"]
    assert measure == {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}},
                                             "Property": "Total Amount"}},
                       "queryRef": "Sales.Total Amount", "nativeQueryRef": "Total Amount"}
    assert summed["field"]["Aggregation"]["Function"] == 0
    assert (summed["queryRef"], summed["nativeQueryRef"]) == ("Sum(Sales.Amount)", "Sum of Amount")
    assert text["field"]["Aggregation"]["Function"] == 3
    assert (text["queryRef"], text["nativeQueryRef"]) == ("Min(Sales.Region)", "First Region")
    assert not any("active" in p for p in state["Tooltips"]["projections"])


def test_min_of_a_number_keeps_its_name(report: Path):
    assert _apply(report, "  - type: column\n    title: T\n    slots:\n"
                          "      category: Sales[Country]\n      value: \"[Total Amount]\"\n"
                          "      tooltips: [{field: \"Sales[Amount]\", aggregate: min}]\n") == 0
    [p] = _state(report, "clusteredColumnChart")["Tooltips"]["projections"]
    assert p["nativeQueryRef"] == "Min of Amount"


def test_a_reapply_with_tooltips_changes_nothing(report: Path, capsys):
    visual = ("  - type: pie\n    title: T\n    slots:\n      category: Sales[Country]\n"
              "      value: \"[Total Amount]\"\n      tooltips: [{field: \"Sales[Region]\", aggregate: min}]\n")
    assert _apply(report, visual) == 0
    capsys.readouterr()
    assert _apply(report, visual) == 0
    assert [ln for ln in capsys.readouterr().out.splitlines() if ln[:2] in ("A ", "M ")] == []


def test_adding_a_tooltip_rebinds_in_place(report: Path):
    base = "  - type: line\n    title: T\n    slots:\n      category: Sales[Country]\n      value: \"[Total Amount]\"\n"
    assert _apply(report, base) == 0
    assert "Tooltips" not in _state(report, "lineChart")
    assert _apply(report, base + "      tooltips: \"[Total Amount]\"\n") == 0
    assert [p["queryRef"] for p in _state(report, "lineChart")["Tooltips"]["projections"]] == ["Sales.Total Amount"]


def test_a_bare_column_in_tooltips_is_refused(report: Path, capsys):
    """The well takes what a measure well takes: a measure, or a column the visual summarises."""
    assert _apply(report, "  - type: column\n    title: T\n    slots:\n"
                          "      category: Sales[Country]\n      value: \"[Total Amount]\"\n"
                          "      tooltips: Sales[Region]\n") == 2
    assert "tooltips" in capsys.readouterr().err
