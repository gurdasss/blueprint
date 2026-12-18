"""`bp layout new` and `bp spec new`: the scaffolds that leave a writer only the structure and
the fields to decide.

The property that matters: a page skeleton, once its empty values are filled, parses and places
every visual in the region its comment names, with no region left over; and an unfilled one
can't build (every empty value is refused, by name).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines, layouts, scaffold, spec
from blueprint.cli import main
from blueprint.layouts import Row
from blueprint.slots import contracts

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
SHIPPED = sorted(p.stem for p in (ROOT / "guidelines" / "layouts").glob("*.yaml"))
FIXTURE = ROOT / "fixtures" / "02-card-and-chart"


def _setup(tmp_path: Path) -> Path:
    """A guidelines file with its own layouts folder (a copy of the shipped ones)."""
    shutil.copytree(ROOT / "guidelines", tmp_path / "guidelines")
    return tmp_path / "guidelines" / "example.yaml"


def _rules(guide: Path = GUIDE):
    return guidelines.load(guide, None, {})


# --- the row syntax --------------------------------------------------------------------------

@pytest.mark.parametrize("text, row", [
    ("header:64", Row("header", 64, 1)),
    ("main:fill", Row("main", None, 1)),
    ("kpi-row:160x4:kpi", Row("kpi-row", 160, 4, ("kpi",) * 4)),
    ("main:fillx2:line,column", Row("main", None, 2, ("line", "column"))),
    # height left out: the layout follows the guidelines' layouts.row_heights
    ("header", Row("header", None, 1, stated=False)),
    ("kpi-row:x4:kpi", Row("kpi-row", None, 4, ("kpi",) * 4, stated=False)),
    ("main::line", Row("main", None, 1, ("line",), stated=False)),
])
def test_row_syntax(text, row):
    assert scaffold.parse_row(text) == row


@pytest.mark.parametrize("text, err", [
    ("header:0", r"role\[:height\]"), ("main:fillx0", r"role\[:height\]"),
    ("main:big", r"role\[:height\]"), ("Main:64", r"role\[:height\]"), ("main:line", r"role\[:height\]"),
    ("main:fillx2:line,column,table", "one per column"), ("main:fillx2:line,", "one per column"),
])
def test_a_bad_row_is_refused_saying_what_to_write(text, err):
    with pytest.raises(scaffold.ScaffoldError, match=err):
        scaffold.parse_row(text)


# --- the layout row key ----------------------------------------------------------------------

def test_a_rows_visual_reaches_every_region_and_round_trips_through_rows_text():
    rows = (Row("header", 64, 1), Row("kpi-row", 160, 2, ("kpi", "card")),
            Row("main", None, 2, ("line", "line")))
    text = layouts.rows_text("t", rows)
    assert "visual: [kpi, card]" in text and "visual: line }" in text
    layout = layouts.parse(yaml.safe_load(text), frame=layouts.Frame.of(_rules()))
    assert [r.visual for r in layout.regions] == [None, "kpi", "card", "line", "line"]


@pytest.mark.parametrize("visual", [["line"], ["line", 3], "", 7])
def test_a_rows_visual_of_the_wrong_shape_is_refused(visual):
    data = {"name": "t", "rows": [{"role": "main", "height": "fill", "columns": 2,
                                   "visual": visual}]}
    with pytest.raises(layouts.LayoutError, match="list of 2"):
        layouts.parse(data, frame=layouts.Frame.of(_rules()))


def test_placement_never_reads_the_suggestion():
    """A spec may put any visual of the role where the layout suggests another type."""
    rules = _rules()
    layout = layouts.load("two-up", rules.layouts.search_path, layouts.Frame.of(rules))
    assert [r.visual for r in layout.regions] == [None, "line", "column"]
    page = spec.parse({"page": "P", "visuals": [
        {"type": "header", "title": "P"},
        {"type": "table", "slots": {"columns": ["T[A]"]}},
        {"type": "pie", "slots": {"category": "T[B]", "value": "[M]"}}]})
    assert [p.region.key for p in layouts.place(page, layout)] == ["header#1", "main#1", "main#2"]


# --- bp spec new -----------------------------------------------------------------------------

def _fill(skeleton: str, known) -> dict:
    """The skeleton with every empty required slot filled with a reference of a kind it takes."""
    data = yaml.safe_load(skeleton)
    for v in data["visuals"]:
        for name, value in (v.get("slots") or {}).items():
            assert value is None, "a skeleton never writes a field"
            accepts = known[v["type"]].slots[name].accepts
            v["slots"][name] = "[Measure]" if accepts == ("measure",) else "Table[Column]"
    return data


@pytest.mark.parametrize("name", SHIPPED)
def test_every_shipped_layout_scaffolds_a_page_that_fills_every_region(name):
    rules = _rules()
    known = contracts(rules.visuals)
    layout = layouts.load(name, rules.layouts.search_path, layouts.Frame.of(rules))
    text = scaffold.page_text("Sales", layout, known)
    # unfilled: refused, each empty value by name, nothing else wrong
    with pytest.raises(spec.SpecError) as exc:
        spec.parse(yaml.safe_load(text))
    assert all("empty" in p for p in exc.value.problems), exc.value.problems
    # filled: every visual lands where its comment says, and no region is a gap
    page = spec.parse(_fill(text, known))
    placed = layouts.place(page, layout)
    assert [p.region.key for p in placed] == re.findall(r"# ((?:[a-z-]+)#\d+)", text)
    assert layouts.unused(layout, placed) == []


def test_every_shipped_main_row_suggests_a_type():
    """So a page scaffolded from a shipped layout has no visual left without a type."""
    rules = _rules()
    for name in SHIPPED:
        layout = layouts.load(name, rules.layouts.search_path, layouts.Frame.of(rules))
        assert all(r.visual for r in layout.regions if r.role == "main"), name


def test_a_role_with_one_type_needs_no_suggestion():
    known = contracts()
    assert scaffold.default_type("header", None, known) == "header"
    assert scaffold.default_type("kpi-row", None, known) == "kpi"
    assert scaffold.default_type("main", None, known) is None
    assert scaffold.default_type("main", "table", known) == "table"


def test_a_type_with_another_default_role_gets_region(tmp_path, capsys):
    guide = _setup(tmp_path)
    assert main(["new", "layout", "cards", "--guidelines", str(guide),
                 "--row", "kpi-row:160x2:card"]) == 0
    out = tmp_path / "p.yaml"
    assert main(["new", "spec", str(out), "--layout", "cards", "--guidelines", str(guide)]) == 0
    data = _fill(out.read_text(), contracts())
    assert [v.get("region") for v in data["visuals"]] == ["kpi-row", "kpi-row"]


def test_a_region_with_no_type_lists_the_choices_and_is_refused(tmp_path, capsys):
    guide = _setup(tmp_path)
    assert main(["new", "layout", "bare", "--guidelines", str(guide),
                 "--row", "header:64", "--row", "main:fillx2"]) == 0
    out = tmp_path / "pages" / "bare-page.yaml"
    assert main(["new", "spec", str(out), "--layout", "bare", "--guidelines", str(guide)]) == 0
    text = out.read_text()
    assert "# main#1: choose one of area, bar, card, column" in text
    assert "2 visual(s) have no type yet" in capsys.readouterr().out
    with pytest.raises(spec.SpecError, match=r"visuals\[1\].type: empty; choose one of"):
        spec.load(out)


def test_spec_new_names_the_page_from_the_file_and_quotes_what_yaml_would_misread(tmp_path, capsys):
    out = tmp_path / "sales-overview.yaml"
    assert main(["new", "spec", str(out), "--layout", "one-up", "--guidelines", str(GUIDE)]) == 0
    assert yaml.safe_load(out.read_text())["page"] == "Sales Overview"
    out2 = tmp_path / "q1.yaml"
    title = "Sales: Q1 # final"
    assert main(["new", "spec", str(out2), "--page", title, "--layout", "one-up",
                 "--guidelines", str(GUIDE)]) == 0
    data = yaml.safe_load(out2.read_text())
    assert data["page"] == data["visuals"][0]["title"] == title


def test_spec_new_uses_the_default_layout_never_overwrites_and_is_deterministic(tmp_path, capsys):
    out = tmp_path / "a.yaml"
    assert main(["new", "spec", str(out), "--guidelines", str(GUIDE)]) == 0
    first = out.read_bytes()
    assert b"layout: standard-4-up\n" in first and b"\r" not in first
    printed = capsys.readouterr().out
    assert printed.startswith(first.decode())  # the agent needn't read the file back
    assert main(["new", "spec", str(out), "--guidelines", str(GUIDE)]) == 2
    assert "exists; nothing was written" in capsys.readouterr().err
    assert out.read_bytes() == first
    out.unlink()
    assert main(["new", "spec", str(out), "--guidelines", str(GUIDE)]) == 0
    assert out.read_bytes() == first


def test_spec_new_dry_run_writes_nothing(tmp_path, capsys):
    out = tmp_path / "a.yaml"
    assert main(["new", "spec", str(out), "--guidelines", str(GUIDE), "--dry-run"]) == 0
    assert not out.exists() and "Dry run" in capsys.readouterr().out


def test_spec_new_refuses_an_unknown_suggested_type(tmp_path, capsys):
    guide = _setup(tmp_path)
    (tmp_path / "guidelines" / "layouts" / "odd.yaml").write_text(
        "name: odd\nrows:\n  - { role: main, height: fill, visual: colum }\n")
    assert main(["new", "spec", str(tmp_path / "p.yaml"), "--layout", "odd",
                 "--guidelines", str(guide)]) == 2
    assert "unknown visual type(s) colum" in capsys.readouterr().err


def test_a_filled_skeleton_builds_a_page(tmp_path, capsys):
    """End to end on fixture 02: scaffold, fill with the model's real fields, apply."""
    report = tmp_path / "report"
    shutil.copytree(FIXTURE, report)
    out = tmp_path / "pages" / "geo.yaml"
    assert main(["new", "spec", str(out), "--layout", "two-up", "--guidelines", str(GUIDE)]) == 0
    text = out.read_text()
    text = text.replace("      category:", '      category: "Sales[Country]"', 2)
    text = text.replace("      value:", '      value: "[Total Amount]"', 2)
    out.write_text(text)
    capsys.readouterr()
    assert main(["apply", str(out), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
    printed = capsys.readouterr()
    assert "A definition/pages/" in printed.out  # a new page was written
    assert "a gap" not in printed.out + printed.err  # apply's layouts.unused warning


# --- bp layout new ---------------------------------------------------------------------------

ROWS = ["--row", "header:64", "--row", "kpi-row:160x4:kpi,kpi,card,card",
        "--row", "main:fillx2:line,column"]


def test_layout_new_writes_into_the_search_path_and_shows_the_regions(tmp_path, capsys):
    guide = _setup(tmp_path)
    assert main(["new", "layout", "trend", "--guidelines", str(guide), *ROWS]) == 0
    path = tmp_path / "guidelines" / "layouts" / "trend.yaml"
    out = capsys.readouterr().out
    assert out.startswith(path.read_text())
    assert "kpi-row#3    656,96 288x160  visual card" in out
    rules = _rules(guide)
    layout = layouts.load("trend", rules.layouts.search_path, layouts.Frame.of(rules))
    assert [r.key for r in layout.regions][-1] == "main#2"


def test_layout_new_refuses_what_doesnt_fit_and_writes_nothing(tmp_path, capsys):
    guide = _setup(tmp_path)
    assert main(["new", "layout", "tall", "--guidelines", str(guide),
                 "--row", "header:680", "--row", "main:fill"]) == 2
    assert "doesn't fit" in capsys.readouterr().err
    assert not (tmp_path / "guidelines" / "layouts" / "tall.yaml").exists()


@pytest.mark.parametrize("name, err", [("two-up", "exists; nothing was written"),
                                       ("nope", "unknown visual type(s) colum")])
def test_layout_new_refuses_a_taken_name_or_an_unknown_type(tmp_path, capsys, name, err):
    guide = _setup(tmp_path)
    before = sorted((tmp_path / "guidelines" / "layouts").iterdir())
    assert main(["new", "layout", name, "--guidelines", str(guide),
                 "--row", "main:fill:colum" if name == "nope" else "main:fill"]) == 2
    assert err in capsys.readouterr().err
    assert sorted((tmp_path / "guidelines" / "layouts").iterdir()) == before


def test_layout_new_to_a_path_off_the_search_path_says_so(tmp_path, capsys):
    path = tmp_path / "elsewhere" / "x.yaml"
    assert main(["new", "layout", str(path), "--guidelines", str(GUIDE), "--row", "main:fill"]) == 0
    assert path.is_file() and "is not on layouts.search_path" in capsys.readouterr().out


def test_new_refuses_a_flag_of_another_kind(tmp_path, capsys):
    """Each `bp new` flag belongs to one kind; given with another it is refused, not ignored."""
    assert main(["new", "layout", "x", "--guidelines", str(GUIDE)]) == 2
    assert "needs its rows" in capsys.readouterr().err
    assert main(["new", "spec", str(tmp_path / "p.yaml"), "--guidelines", str(GUIDE),
                 "--row", "main:fill"]) == 2
    assert "--row is for `bp new layout`, not `bp new spec`" in capsys.readouterr().err
    assert main(["new", "layout", "x", "--guidelines", str(GUIDE), "--row", "main:fill",
                 "--layout", "two-up"]) == 2
    assert "--layout is for `bp new spec`, not `bp new layout`" in capsys.readouterr().err
    assert main(["new", "project", str(tmp_path / "p"), "--dry-run"]) == 2
    assert not (tmp_path / "p").exists()


def test_layout_new_dry_run_writes_nothing(tmp_path, capsys):
    guide = _setup(tmp_path)
    assert main(["new", "layout", "dry", "--guidelines", str(guide), *ROWS, "--dry-run"]) == 0
    assert not (tmp_path / "guidelines" / "layouts" / "dry.yaml").exists()
