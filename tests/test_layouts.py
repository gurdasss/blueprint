from pathlib import Path

import pytest
import yaml

from blueprint import guidelines, layouts, spec
from blueprint.layouts import LayoutError
from blueprint.model import Rect
from tests.builders import snap_args

ROOT = Path(__file__).resolve().parent.parent


def _layout(*regions: tuple[str, int, int, int, int], name: str = "two") -> layouts.Layout:
    """A resolved layout with these (role, x, y, w, h) regions on 1280x720: placement and the
    checks work on regions, whatever rows they came from."""
    per: dict[str, int] = {}
    out = []
    for role, x, y, w, h in regions:
        per[role] = per.get(role, 0) + 1
        out.append(layouts.Region(role, Rect(x, y, w, h), f"{role}#{per[role]}"))
    return layouts.Layout(name, 1280, 720, tuple(out))


TWO = (("header", 16, 16, 1248, 64), ("main", 16, 96, 616, 608), ("main", 648, 96, 616, 608))
FRAME = layouts.Frame(1280, 720, 8, 16, 16)


def _spec(*visuals) -> spec.PageSpec:
    return spec.parse({"page": "P", "visuals": list(visuals)}, "p.yaml")


CARD = {"type": "card", "slots": {"value": "[A]"}}


def test_example_layout_and_spec_place_in_declaration_order(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # search_path must not depend on the current directory
    g = guidelines.load(ROOT / "guidelines" / "example.yaml")
    s = spec.load(ROOT / "examples" / "sales-overview.yaml")
    placed = layouts.place(s, layouts.load(s.layout, g.layouts.search_path, layouts.Frame.of(g)))
    assert [(p.visual.type, p.region.role, p.region.rect.x) for p in placed] == [
        ("header", "header", 16), ("card", "main", 16), ("column", "main", 648)]


def test_spec_region_overrides_the_contract_role():
    layout = _layout(*TWO, ("kpi-row", 16, 96, 400, 120))
    placed = layouts.place(_spec(CARD, {**CARD, "region": "kpi-row"}), layout)
    assert [p.region.key for p in placed] == ["main#1", "kpi-row#1"]


def test_spec_region_the_layout_lacks_is_an_error():
    with pytest.raises(LayoutError, match=r"visuals\[0\]\.region: layout 'two' has no 'kpi-row' region "
                                          r"\(it has header, main\)"):
        layouts.place(_spec({**CARD, "region": "kpi-row"}), _layout(*TWO))


@pytest.mark.parametrize("bad", ["", "KPI Row", 3, ["main"]])
def test_spec_region_must_be_a_role_name(bad):
    with pytest.raises(spec.SpecError, match=r"visuals\[0\]\.region: .* must be a region role"):
        _spec({**CARD, "region": bad})


SHIPPED = sorted(p.stem for p in (ROOT / "guidelines" / "layouts").glob("*.yaml"))


@pytest.mark.parametrize("name", SHIPPED)
def test_shipped_layouts_fit_the_example_guidelines(name):
    g = guidelines.load(ROOT / "guidelines" / "example.yaml")
    layout = layouts.load(name, g.layouts.search_path, layouts.Frame.of(g))
    assert (layout.width, layout.height) == (g.canvas.width, g.canvas.height)
    assert layouts.conflicts(layout, g.spacing.grid, g.spacing.margin, g.spacing.gutter) == []
    assert sum(r.role == "header" for r in layout.regions) == 1


def test_the_shipped_template_layout_fits_the_template_guidelines():
    """template/layout.template.yaml and template/guidelines.template.yaml are what a client
    starts from: the layout must parse and break none of the guidelines it ships beside."""
    g = guidelines.load(ROOT / "template" / "guidelines.template.yaml")
    data = yaml.safe_load((ROOT / "template" / "layout.template.yaml").read_text())
    layout = layouts.parse(data, "layout.template.yaml", "standard-dashboard", layouts.Frame.of(g))
    assert (layout.width, layout.height) == (g.canvas.width, g.canvas.height)
    assert layouts.conflicts(layout, g.spacing.grid, g.spacing.margin, g.spacing.gutter) == []
    assert [r.key for r in layout.regions] == [
        "header#1", "kpi-row#1", "kpi-row#2", "main#1", "main#2"]


def test_the_three_shipped_templates_fit_each_other():
    """The guard the other two template tests leave open: one parses the page template, one
    checks the layout template against the guidelines, and nothing put the page *through* the
    layout. So the page template could ask for a region the layout template doesn't have (or
    leave one empty, a gap `bp apply` warns about) and every test would still pass. A client
    copies all three together, so they have to place."""
    g = guidelines.load(ROOT / "template" / "guidelines.template.yaml")
    page = spec.parse(yaml.safe_load((ROOT / "template" / "page.template.yaml").read_text(
        encoding="utf-8")), "page.template.yaml")
    layout = layouts.parse(yaml.safe_load((ROOT / "template" / "layout.template.yaml").read_text()),
                           "layout.template.yaml", "standard-dashboard", layouts.Frame.of(g))
    assert page.layout == layout.name, "the page template must name the layout template"
    placements = layouts.place(page, layout)
    assert [(p.visual.type, p.region.key) for p in placements] == [
        ("header", "header#1"), ("kpi", "kpi-row#1"), ("card", "kpi-row#2"),
        ("column", "main#1"), ("table", "main#2")]
    assert layouts.unused(layout, placements) == [], "a region with no visual is a gap on the page"
    # The header the guidelines ask for, in the region they ask for.
    assert g.page.require_title and g.page.title_region == "header"
    assert placements[0].region.role == g.page.title_region


@pytest.mark.parametrize("name", SHIPPED)
def test_no_shipped_layout_has_a_cramped_kpi_row(name):
    """Every shipped KPI row is 160px, and the reason was a comment in six layout files until
    layouts.KPI_ROW_MIN_HEIGHT held it."""
    g = guidelines.load(ROOT / "guidelines" / "example.yaml")
    assert layouts.cramped(layouts.load(name, g.layouts.search_path, layouts.Frame.of(g))) == []


def test_a_short_kpi_row_warns_but_is_not_refused():
    """Probes 9, 14, 17 and 19 built standard-4-up with a 120px KPI row and Desktop saved those
    reports, so tests/pinned-layouts/ re-applies them. A refusal would break that replay, and
    the guidelines say nothing about region heights — so this is a warning, and `conflicts()`
    (which `bp apply` turns into an error) stays silent about it."""
    pinned = layouts.load("standard-4-up", (ROOT / "tests" / "pinned-layouts",), FRAME)
    assert [r.rect.height for r in pinned.regions if r.role == "kpi-row"] == [120]
    assert layouts.conflicts(pinned, 8, 16, 16) == []
    assert layouts.cramped(pinned) == [
        ("region kpi-row#1 is 120px high, under 160px: Desktop clips a KPI visual's goal line and "
         "a titled card's label at that height (measured), so a kpi-row region wants 160px or more")]


def test_a_kpi_row_exactly_at_the_minimum_is_fine():
    assert layouts.cramped(_layout(("kpi-row", 16, 16, 1248, 160))) == []
    assert len(layouts.cramped(_layout(("kpi-row", 16, 16, 1248, 152)))) == 1
    # Only the kpi-row role: nothing is measured about how short a chart or a header may be.
    assert layouts.cramped(_layout(("header", 16, 16, 1248, 64))) == []


def test_copying_the_layout_template_the_way_the_readme_says_works(tmp_path):
    """template/README.md tells a client to copy layout.template.yaml to
    `layouts/standard-dashboard.yaml` beside their guidelines, because the file name must equal
    the `name:` key and `layouts.search_path` resolves against the guidelines file rather than
    the current directory. Both halves of that instruction are behaviour, so pin it: copying the
    file under its own name is the first thing that bit, and a client who hits
    "layout 'standard-dashboard' not found" has no way to tell which of the two rules it broke."""
    (tmp_path / "layouts").mkdir()
    (tmp_path / "my-guidelines.yaml").write_text(
        (ROOT / "template" / "guidelines.template.yaml").read_text(encoding="utf-8"),
        encoding="utf-8")
    body = (ROOT / "template" / "layout.template.yaml").read_text(encoding="utf-8")
    (tmp_path / "layouts" / "standard-dashboard.yaml").write_text(body, encoding="utf-8")

    g = guidelines.load(tmp_path / "my-guidelines.yaml")
    assert g.layouts.search_path == (tmp_path / "layouts",), "search_path anchors to its own file"
    assert g.layouts.default == "standard-dashboard"
    layout = layouts.load(g.layouts.default, g.layouts.search_path, layouts.Frame.of(g))
    assert layouts.conflicts(layout, g.spacing.grid, g.spacing.margin, g.spacing.gutter) == []

    # Under its own name it is not found, which is the error the README warns about.
    (tmp_path / "layouts" / "standard-dashboard.yaml").rename(
        tmp_path / "layouts" / "layout.template.yaml")
    with pytest.raises(LayoutError, match="not found"):
        layouts.load("standard-dashboard", g.layouts.search_path)
    # And loading it by its file name is refused too: the name key must match.
    with pytest.raises(LayoutError, match="must be 'layout.template'"):
        layouts.load("layout.template", g.layouts.search_path)


def test_shipped_layouts():
    assert SHIPPED == ["dashboard-6", "grid-2x3", "kpi-row-plus-detail", "one-up", "standard-4-up", "two-up"]


def test_conflicts_include_the_gutter():
    assert layouts.conflicts(_layout(*TWO), 8, 16, 16) == []  # 16px apart
    assert layouts.conflicts(_layout(*TWO), 8, 16, 24) == [
        "regions header#1 and main#1 are 16px apart, less than the 24px gutter",
        "regions header#1 and main#2 are 16px apart, less than the 24px gutter",
        "regions main#1 and main#2 are 16px apart, less than the 24px gutter",
    ]


def test_running_out_of_regions_is_an_error_not_a_reflow():
    with pytest.raises(LayoutError, match=r"visuals\[2\] \(card\): no free 'main' region left in layout 'two' \(it has 2\)"):
        layouts.place(_spec(CARD, CARD, CARD), _layout(*TWO))


def test_ignored_visuals_take_no_region():
    s = _spec(CARD, {"type": "column", "blueprint": "ignore"}, CARD)
    assert [p.visual.index for p in layouts.place(s, _layout(*TWO))] == [0, 2]


def test_missing_role_region_is_an_error():
    with pytest.raises(LayoutError, match="no free 'header' region"):
        layouts.place(_spec({"type": "header", "title": "Hi"}), _layout(*TWO[1:]))


@pytest.mark.parametrize(("data", "match"), [
    ({"name": "x", "rows": []}, "rows: required"),
    ({"name": "x", "rows": [{"height": 64}]}, "needs a role"),
    ({"name": "x", "rows": [{"role": "main", "height": 0}]}, "height must be pixels"),
    ({"name": "x", "rows": [{"role": "main", "height": "fill", "columns": 0}]}, "columns must be"),
    # A layout is rows: a canvas and pixel regions are refused, not read.
    ({"name": "x", "canvas": {"width": 1280, "height": 720},
      "regions": [{"role": "main", "x": 16, "y": 16, "w": 1248, "h": 688}]},
     r"canvas, regions: a rows layout takes only name and rows[\s\S]*rows: required"),
])
def test_invalid_layouts(data, match):
    with pytest.raises(LayoutError, match=match):
        layouts.parse(data, frame=FRAME)


def test_name_must_match_file(tmp_path: Path):
    (tmp_path / "mine.yaml").write_text("name: other\nrows: [{role: main, height: fill}]\n")
    with pytest.raises(LayoutError, match="name: must be 'mine'"):
        layouts.load("mine", (tmp_path,), FRAME)


def test_not_found_lists_search_path(tmp_path: Path):
    with pytest.raises(LayoutError, match="layout 'nope' not found in"):
        layouts.load("nope", (tmp_path,))


def test_search_path_resolves_relative_to_declaring_file(tmp_path: Path, monkeypatch):
    org = tmp_path / "org"
    (org / "lay").mkdir(parents=True)
    (org / "g.yaml").write_text("layouts: {search_path: [lay], default: two}\n")
    monkeypatch.chdir(tmp_path)
    g = guidelines.load(org / "g.yaml")
    assert g.layouts.search_path == ((org / "lay").resolve(),)
    assert g.layouts.default == "two"


def test_region_rects():
    layout = layouts.parse({"name": "two", "rows": [{"role": "header", "height": 64},
                                                    {"role": "main", "height": "fill", "columns": 2}]},
                           frame=FRAME)
    assert [(r.key, r.rect) for r in layout.regions] == [(k, Rect(*xywh)) for k, *xywh in (
        ("header#1", 16, 16, 1248, 64), ("main#1", 16, 96, 616, 608), ("main#2", 648, 96, 616, 608))]


def test_conflicts_with_guidelines():
    """The check every layout passes before apply places a page. Rows resolved by the rules
    always pass it (tests/test_rows_layouts.py), so it is tested here on regions directly."""
    on_grid = _layout(*TWO)
    assert layouts.conflicts(on_grid, 8, 16) == []
    off = _layout(("header", 10, 16, 1250, 64), ("main", 8, 96, 616, 608))
    assert layouts.conflicts(off, 8, 16) == [
        "region header#1 is off the 8px grid (left=10, right=1260)",
        "region header#1 is inside the 16px margin (left)",
        "region main#1 is inside the 16px margin (left)",
    ]
    assert layouts.conflicts(off, 2, 0) == []  # the same layout is fine for a 2px grid, no margin


def test_apply_snap_apply_converges(tmp_path: Path, capsys):
    import shutil

    from blueprint.cli import main
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    args = ["--report", str(tmp_path / "proj"), "--guidelines", str(ROOT / "guidelines" / "example.yaml")]
    spec_path = str(ROOT / "examples" / "sales-overview.yaml")
    assert main(["apply", spec_path, *args]) == 0
    snap = ["apply", *args, *snap_args(tmp_path / "proj")]
    assert main(snap) == 0
    capsys.readouterr()
    assert main(["apply", spec_path, *args]) == 0
    assert "No changes." in capsys.readouterr().out
    assert main(snap) == 0
    assert "No changes." in capsys.readouterr().out


def test_changing_a_visuals_region_moves_it_on_re_apply(tmp_path: Path, capsys):
    import shutil

    from blueprint.cli import main
    from blueprint.pbir.reader import read_report
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    args = ["--report", str(tmp_path / "proj"), "--guidelines", str(ROOT / "guidelines" / "example.yaml")]
    s = tmp_path / "dash.yaml"
    body = ("page: Dash\nlayout: dashboard-6\nvisuals:\n  - {type: header, title: Hi}\n"
            "  - {type: card, id: total, %sslots: {value: '[Total Amount]'}}\n")

    def card():
        [page] = [p for p in read_report(tmp_path / "proj").pages if p.display_name == "Dash"]
        [v] = [v for v in page.visuals if v.visual_type == "cardVisual"]
        return v.region, (v.rect.x, v.rect.y)

    s.write_text(body % "")
    assert main(["apply", str(s), *args]) == 0
    assert card() == ("main#1", (16, 272))
    s.write_text(body % "region: kpi-row, ")
    assert main(["apply", str(s), *args]) == 0
    assert card() == ("kpi-row#1", (16, 96))
    from blueprint.validate import check_report
    report = read_report(tmp_path / "proj")
    [page] = [p.name for p in report.pages if p.display_name == "Dash"]
    found = check_report(report, guidelines.load(ROOT / "guidelines" / "example.yaml")).findings
    assert [f for f in found if f.page == page] == []


def test_an_empty_search_path_says_where_layouts_come_from():
    with pytest.raises(layouts.LayoutError, match="layouts.search_path is empty.*`bp new project`"):
        layouts.find("two-up", ())
