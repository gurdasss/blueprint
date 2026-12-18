"""Rows layouts: a layout states structure, the guidelines give it pixels (layouts.resolve).

Change the canvas or the spacing and every layout follows with no file edited. The rules are
fixed: equal columns and equal gaps (each at least the gutter) filling the row on the grid,
fixed row heights kept, `fill` rows sharing the rest, and a canvas the grid doesn't divide
leaving its leftover pixels in the right and bottom margins, noted.
"""

from __future__ import annotations

import shutil
from itertools import pairwise
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines, layouts
from blueprint.cli import main
from blueprint.layouts import Frame, LayoutError, Row
from blueprint.model import Rect
from blueprint.pbir.reader import read_report
from blueprint.validate import check_report
from tests.builders import layout_problems

ROOT = Path(__file__).resolve().parent.parent
LAYOUTS = ROOT / "guidelines" / "layouts"
SHIPPED = sorted(p.stem for p in LAYOUTS.glob("*.yaml"))
GUIDE = ROOT / "guidelines" / "example.yaml"

# Canvases and spacings a client might move to. Each shipped layout must resolve under every
# one of them to regions the guidelines accept (`builders.layout_problems`) with no cramped KPI row.
FRAMES = [
    Frame(1280, 720, 8, 16, 16),    # the example guidelines
    Frame(1920, 1080, 8, 16, 16),   # Desktop's default page
    Frame(1920, 1080, 8, 24, 16),
    Frame(960, 720, 8, 16, 16),     # 4:3
    Frame(1366, 768, 8, 16, 16),    # a canvas the grid doesn't divide
    Frame(1280, 720, 10, 16, 16),   # a grid that doesn't divide the margin
    Frame(1280, 720, 8, 0, 0),      # the defaults' spacing
    Frame(1600, 900, 4, 12, 8),
]


def _load(name: str, frame: Frame) -> layouts.Layout:
    return layouts.load(name, (LAYOUTS,), frame)


@pytest.mark.parametrize("frame", FRAMES, ids=lambda f: f"{f.width}x{f.height}g{f.grid}m{f.margin}u{f.gutter}")
@pytest.mark.parametrize("name", SHIPPED)
def test_every_shipped_layout_fits_every_frame(name, frame):
    layout = _load(name, frame)
    assert (layout.width, layout.height) == (frame.width, frame.height)
    assert layout_problems(layout, frame.grid, frame.margin, frame.gutter) == []
    assert layouts.cramped(layout) == []
    for r in layout.regions:  # inside the canvas, nothing collapsed
        assert r.rect.width >= frame.grid and r.rect.height >= frame.grid
        assert r.rect.right <= frame.width and r.rect.bottom <= frame.height


def test_the_shipped_layouts_resolve_to_the_pixels_they_were_drawn_with():
    """Converting the six hand-calculated layouts to rows changed nothing at 1280x720: the demo,
    the golden output and the probe replays depend on it."""
    frame = Frame(1280, 720, 8, 16, 16)
    drawn = {
        "standard-4-up": [(16, 16, 1248, 64), (16, 96, 1248, 160), (16, 272, 616, 432), (648, 272, 616, 432)],
        "two-up": [(16, 16, 1248, 64), (16, 96, 616, 608), (648, 96, 616, 608)],
        "one-up": [(16, 16, 1248, 64), (16, 96, 1248, 608)],
        "dashboard-6": [(16, 16, 1248, 64), (16, 96, 400, 160), (440, 96, 400, 160), (864, 96, 400, 160),
                        (16, 272, 400, 432), (440, 272, 400, 432), (864, 272, 400, 432)],
        "kpi-row-plus-detail": [(16, 16, 1248, 64), (16, 96, 288, 160), (336, 96, 288, 160),
                                (656, 96, 288, 160), (976, 96, 288, 160), (16, 272, 1248, 432)],
        "grid-2x3": [(16, 16, 1248, 64), (16, 96, 400, 296), (440, 96, 400, 296), (864, 96, 400, 296),
                     (16, 408, 400, 296), (440, 408, 400, 296), (864, 408, 400, 296)],
    }
    assert sorted(drawn) == SHIPPED
    for name, rects in drawn.items():
        layout = _load(name, frame)
        assert [(r.rect.x, r.rect.y, r.rect.width, r.rect.height) for r in layout.regions] == rects, name
        assert layout.notes == (), name


def test_regions_are_numbered_top_to_bottom_left_to_right():
    layout = _load("grid-2x3", Frame(1920, 1080, 8, 16, 16))
    assert [r.key for r in layout.regions] == ["header#1"] + [f"main#{i}" for i in range(1, 7)]
    mains = [r.rect for r in layout.regions if r.role == "main"]
    assert [(m.y, m.x) for m in mains] == sorted((m.y, m.x) for m in mains)


def test_a_canvas_the_grid_does_not_divide_puts_the_leftover_in_the_right_margin():
    layout = _load("dashboard-6", Frame(1366, 768, 8, 16, 16))
    assert max(r.rect.right for r in layout.regions) == 1344  # right margin 22 = 16 + 6
    assert min(r.rect.x for r in layout.regions) == 16
    note = ("layout 'dashboard-6': the right margin is 22px, not 16px: 1366 - 2x16 isn't a "
            "multiple of the 8px grid")
    assert layout.notes == (note,)


def test_a_grid_that_does_not_divide_the_margin_starts_at_the_next_grid_line():
    layout = _load("one-up", Frame(1280, 720, 10, 16, 16))
    assert layout.regions[0].rect.x == 20 and layout.regions[0].rect.y == 20
    assert any("content starts at 20px" in n for n in layout.notes)


def test_a_fixed_height_is_a_minimum_rounded_up_to_the_grid():
    layout = _load("standard-4-up", Frame(1280, 720, 10, 20, 20))
    assert [r.rect.height for r in layout.regions if r.role == "header"] == [70]
    assert [r.rect.height for r in layout.regions if r.role == "kpi-row"] == [160]
    assert any("header 64 -> 70" in n for n in layout.notes)


def test_gaps_grow_past_the_gutter_only_to_keep_equal_columns_on_the_grid():
    layout = _load("kpi-row-plus-detail", Frame(1280, 720, 8, 16, 16))
    kpis = [r.rect for r in layout.regions if r.role == "kpi-row"]
    assert {k.width for k in kpis} == {288}
    assert {b.x - a.right for a, b in pairwise(kpis)} == {32}


def test_no_canvas_in_the_guidelines_is_refused_not_guessed():
    with pytest.raises(LayoutError, match=r"set canvas\.width and canvas\.height"):
        _load("two-up", Frame(None, None, 8, 0, 0))


def test_rows_that_do_not_fit_are_refused_with_the_numbers():
    with pytest.raises(LayoutError, match=r"doesn't fit a 1280x200 canvas with grid 8, margin 16 "
                                          r"and gutter 16: its rows need 264px of height and the "
                                          r"margins leave 168px"):
        _load("standard-4-up", Frame(1280, 200, 8, 16, 16))  # 64 + 160 + 2x16 + one 8px fill row
    with pytest.raises(LayoutError, match="12 main columns don't fit in 80px"):
        layouts.resolve("x", (Row("main", None, 12),), Frame(112, 720, 8, 16, 16))


def test_a_row_and_its_layout_refuse_what_they_do_not_know():
    def parse(data):
        return layouts.parse(data, "l.yaml", frame=Frame(1280, 720, 8, 16, 16))
    with pytest.raises(LayoutError, match=r"canvas: a rows layout takes only name and rows"):
        parse({"name": "x", "canvas": {"width": 1280, "height": 720},
               "rows": [{"role": "main", "height": "fill"}]})
    with pytest.raises(LayoutError, match=r"rows\[0\] \(main\): unknown key\(s\) colums"):
        parse({"name": "x", "rows": [{"role": "main", "height": "fill", "colums": 2}]})
    with pytest.raises(LayoutError, match=r"height must be pixels .* or 'fill'"):
        parse({"name": "x", "rows": [{"role": "main", "height": None}]})
    with pytest.raises(LayoutError, match=r"height must be pixels"):
        parse({"name": "x", "rows": [{"role": "main", "height": "50%"}]})
    with pytest.raises(LayoutError, match=r"columns must be an integer > 0"):
        parse({"name": "x", "rows": [{"role": "main", "height": "fill", "columns": 0}]})
    with pytest.raises(LayoutError, match=r"rows: required, a non-empty list"):
        parse({"name": "x", "rows": []})


def test_a_rows_layout_needs_guidelines_to_size_it():
    with pytest.raises(LayoutError, match="needs the guidelines to size it"):
        layouts.parse({"name": "x", "rows": [{"role": "main", "height": "fill"}]})


def _copy_fixture(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", tmp_path / "proj")
    return tmp_path / "proj"


def test_apply_builds_a_page_on_the_guidelines_canvas_and_check_passes_it(tmp_path, capsys):
    """End to end: the same layout file, a canvas the grid doesn't divide, set on the command
    line. The page takes the canvas, the note says where the leftover went, and `bp check`
    finds nothing wrong with what `apply` built."""
    proj = _copy_fixture(tmp_path)
    spec = tmp_path / "odd.yaml"
    spec.write_text("page: Odd\nlayout: two-up\nvisuals:\n  - {type: header, title: Odd canvas}\n"
                    "  - {type: card, slots: {value: '[Total Amount]'}}\n"
                    "  - {type: card, slots: {value: '[Total Amount]'}}\n")
    size = ["--set", "canvas.width=1366", "--set", "canvas.height=768"]
    assert main(["apply", str(spec), "--report", str(proj), "--guidelines", str(GUIDE), *size]) == 0
    out = capsys.readouterr().out
    assert "the right margin is 22px, not 16px" in out
    page = next(p for p in read_report(proj).pages if p.display_name == "Odd")
    assert (page.width, page.height) == (1366, 768)
    assert max(v.rect.right for v in page.visuals) == 1344
    rules = guidelines.load(GUIDE, overrides=guidelines.overrides_from(
        ["canvas.width=1366", "canvas.height=768"]))
    found = [f for f in check_report(read_report(proj), rules).findings if f.page == page.name]
    assert found == []


def test_a_fixed_coordinate_layout_file_is_refused_cleanly(tmp_path, capsys):
    """A layout is rows. A file of canvas + pixel regions (the form before rows) is an error with
    exit 2 that says what a layout is, never a traceback, and nothing is written."""
    proj = _copy_fixture(tmp_path)
    lay = tmp_path / "layouts"
    lay.mkdir()
    (lay / "fixed.yaml").write_text(
        "name: fixed\ncanvas: {width: 1280, height: 720}\nregions:\n"
        "  - {role: header, x: 16, y: 16, w: 1248, h: 64}\n"
        "  - {role: main, x: 16, y: 96, w: 1248, h: 608}\n")
    guide = tmp_path / "g.yaml"
    guide.write_text(GUIDE.read_text().replace('search_path: ["layouts"]', f"search_path: ['{lay}']"))
    spec = tmp_path / "fixed-page.yaml"
    spec.write_text("page: F\nlayout: fixed\nvisuals:\n  - {type: header, title: F}\n")
    before = sorted(p for p in proj.rglob("*") if p.is_file())
    assert main(["apply", str(spec), "--report", str(proj), "--guidelines", str(guide)]) == 2
    err = capsys.readouterr().err
    assert "a rows layout takes only name and rows" in err and "rows: required" in err
    assert "Traceback" not in err and "deprecated" not in err
    assert sorted(p for p in proj.rglob("*") if p.is_file()) == before


def test_the_starter_guidelines_resolve_every_starter_layout(tmp_path: Path):
    assert main(["new", "project", str(tmp_path)]) == 0
    g = guidelines.load(tmp_path / "guidelines.yaml")
    for p in sorted((tmp_path / "layouts").glob("*.yaml")):
        assert "rows" in yaml.safe_load(p.read_text()), f"{p.name} is not a rows layout"
        assert layouts.load(p.stem, g.layouts.search_path, Frame.of(g)).notes == ()


def test_describe_gives_an_agent_the_notes_and_the_layout_resolves_to_the_canvas(capsys):
    """describe leaves the pixels out (apply places the visuals); its notes say what differs."""
    import json
    capsys.readouterr()
    assert main(["describe", "--guidelines", str(GUIDE), "--json", "--section", "layouts",
                 "--set", "canvas.width=1366", "--set", "canvas.height=768"]) == 0
    lay = json.loads(capsys.readouterr().out)["layouts"]["dashboard-6"]
    assert "form" not in lay and "usable" not in lay and "regions" not in lay  # a usable rows layout
    note = ("layout 'dashboard-6': the right margin is 22px, not 16px: 1366 - 2x16 isn't a "
            "multiple of the 8px grid")
    assert lay["notes"] == [note]
    g = guidelines.load(GUIDE, overrides={"canvas": {"width": 1366, "height": 768}})
    resolved = layouts.load("dashboard-6", g.layouts.search_path, Frame.of(g))
    assert max(r.rect.right for r in resolved.regions) == 1344


def test_any_rows_either_resolve_within_the_guidelines_or_are_refused():
    """Nothing checks a resolved layout at run time any more (layouts.conflicts went), so the
    rows rules themselves must make every layout apply-safe, not just the six shipped ones: any
    rows a client or `bp new layout` writes either resolve on the grid, inside the margin and a
    gutter apart, or are refused with a LayoutError. Seeded, so a failure is reproducible."""
    import random

    from tests.builders import layout_problems

    rng = random.Random(20261128)
    resolved = 0
    for _ in range(3000):
        frame = layouts.Frame(rng.randint(300, 2600), rng.randint(300, 1600),
                              rng.choice([1, 2, 4, 5, 8, 10, 12, 16]),
                              rng.choice([0, 4, 8, 13, 16, 24, 30]), rng.choice([0, 3, 8, 16, 24, 40]))
        rows = tuple(layouts.Row(rng.choice(["header", "main", "kpi-row"]),
                                 rng.choice([None, None, rng.randint(1, 300)]), rng.randint(1, 8))
                     for _ in range(rng.randint(1, 5)))
        try:
            layout = layouts.resolve("x", rows, frame)
        except layouts.LayoutError:
            continue
        resolved += 1
        assert layout_problems(layout, frame.grid, frame.margin, frame.gutter) == [], (frame, rows)
    assert resolved > 2500  # most cases resolve: the test isn't passing on refusals alone


def test_rows_with_column_widths_either_resolve_within_the_guidelines_or_are_refused():
    """The same property for `columns: [48, fill]` rows, mixed with equal ones: on the grid,
    inside the margin and a gutter apart, or refused. Seeded."""
    import random

    from tests.builders import layout_problems

    rng = random.Random(20261213)
    resolved = 0

    def row():
        role = rng.choice(["header", "main", "kpi-row"])
        height = rng.choice([None, None, rng.randint(1, 300)])
        if rng.random() < 0.5:
            return layouts.Row(role, height, rng.randint(1, 8))
        widths = [rng.choice([None, rng.randint(1, 400)]) for _ in range(rng.randint(1, 5))]
        if None not in widths:
            widths[rng.randrange(len(widths))] = None
        return layouts.Row(role, height, len(widths), widths=tuple(widths))

    for _ in range(3000):
        frame = layouts.Frame(rng.randint(300, 2600), rng.randint(300, 1600),
                              rng.choice([1, 2, 4, 5, 8, 10, 12, 16]),
                              rng.choice([0, 4, 8, 13, 16, 24, 30]), rng.choice([0, 3, 8, 16, 24, 40]))
        rows = tuple(row() for _ in range(rng.randint(1, 5)))
        try:
            layout = layouts.resolve("x", rows, frame)
        except layouts.LayoutError:
            continue
        resolved += 1
        assert layout_problems(layout, frame.grid, frame.margin, frame.gutter) == [], (frame, rows)
        # every row of a width list still ends where an equal row ends: the content's right edge
        ends = {g.rect.y: g.rect.right for g in layout.regions}
        assert len(set(ends.values())) == 1, (frame, rows)
    assert resolved > 2000


def test_a_width_list_puts_fixed_columns_beside_fill_columns():
    frame = Frame(1280, 720, 8, 16, 16)
    layout = layouts.resolve("x", (Row("header", 64, 2, widths=(48, None)),), frame)
    assert [g.rect for g in layout.regions] == [Rect(16, 16, 48, 64), Rect(80, 16, 1184, 64)]
    # a width off the grid rounds up, noted; the last fill takes the remainder
    layout = layouts.resolve("x", (Row("nav", 40, 4, widths=(None, 50, None, None)),), frame)
    assert [g.rect.width for g in layout.regions] == [376, 56, 376, 392]
    assert any("fixed column widths rounded up" in n for n in layout.notes)
    assert layout.regions[-1].rect.right == 1264


@pytest.mark.parametrize("columns, match", [
    ([48, 96], "at least one 'fill'"), ([], "at least one 'fill'"), ([0, "fill"], "one width per column"),
    ("2", "columns must be an integer > 0, or a list"),
])
def test_a_width_list_must_hold_a_fill(columns, match):
    with pytest.raises(layouts.LayoutError, match=match):
        layouts.parse({"name": "x", "rows": [{"role": "header", "height": 64, "columns": columns}]},
                      frame=Frame(1280, 720, 8, 16, 16))


def test_a_width_list_that_leaves_no_room_is_refused():
    with pytest.raises(layouts.LayoutError, match="leave no room for a fill column"):
        layouts.resolve("x", (Row("header", 64, 2, widths=(1300, None)),), Frame(1280, 720, 8, 16, 16))


def test_a_width_list_round_trips_through_the_layout_text():
    rows = (Row("header", 64, 2, widths=(48, None), visual=("image", "header")),)
    text = layouts.rows_text("x", rows)
    assert "columns: [48, fill]" in text
    assert layouts.parse(yaml.safe_load(text), frame=Frame(1280, 720, 8, 16, 16)).regions[0].rect.width == 48


def test_describe_gives_the_widths_of_a_row_with_column_widths(tmp_path, capsys):
    import json
    assert main(["new", "project", str(tmp_path)]) == 0
    g = tmp_path / "guidelines.yaml"
    assert main(["new", "layout", "icon-header", "--row", "header:64x48+fill:card,header",
                 "--row", "main:fillx2", "--guidelines", str(g)]) == 0
    assert "columns: [48, fill]" in (tmp_path / "layouts" / "icon-header.yaml").read_text()
    capsys.readouterr()
    assert main(["describe", "--guidelines", str(g), "--json", "--section", "layouts"]) == 0
    lay = json.loads(capsys.readouterr().out)["layouts"]
    assert lay["icon-header"]["widths"] == {"header#1": 48, "header#2": 1184}
    assert all("widths" not in v for k, v in lay.items() if k != "icon-header")  # equal rows: none
