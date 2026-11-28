"""`bp apply --resize-pages`: a page built at another canvas follows the guidelines' canvas.

The page's `width`/`height` are rewritten and the Blueprint visuals the spec still has are placed
where the layout puts them on the new canvas (nothing is scaled). Hand-placed, ignored and dropped
visuals are not Blueprint's to move: they stay, and a resize that would leave one outside the
page is refused before anything is written.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from blueprint import guidelines, layouts
from blueprint.cli import main
from blueprint.pbir import jsonfmt
from blueprint.pbir.reader import read_report
from blueprint.validate import check_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
SPEC = ("page: R\nlayout: dashboard-6\nvisuals:\n  - {type: header, title: R}\n"
        "  - {type: card, id: kpi, region: kpi-row, slots: {value: '[Total Amount]'}}\n"
        "  - {type: column, id: chart, slots: {category: 'Sales[Country]', value: '[Total Amount]'}}\n")


def _size(width: int, height: int) -> list[str]:
    return ["--set", f"canvas.width={width}", "--set", f"canvas.height={height}"]


def _apply(proj: Path, spec: Path, *extra: str) -> int:
    return main(["apply", str(spec), "--report", str(proj), "--guidelines", str(GUIDE), *extra])


@pytest.fixture
def built(tmp_path: Path, capsys) -> tuple[Path, Path]:
    proj = tmp_path / "proj"
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", proj)
    spec = tmp_path / "r.yaml"
    spec.write_text(SPEC)
    assert _apply(proj, spec) == 0
    capsys.readouterr()
    return proj, spec


def _page(proj: Path):
    return next(p for p in read_report(proj).pages if p.spec == "r")


def _files(proj: Path) -> dict[str, bytes]:
    return {p.relative_to(proj).as_posix(): p.read_bytes() for p in sorted(proj.rglob("*")) if p.is_file()}


def test_without_the_flag_a_size_mismatch_is_refused_and_names_the_flag(built, capsys):
    proj, spec = built
    before = _files(proj)
    assert _apply(proj, spec, *_size(1920, 1080)) == 2
    err = capsys.readouterr().err
    assert "page 'R' is 1280x720 but the guidelines' canvas is 1920x1080" in err
    assert "--resize-pages" in err
    assert _files(proj) == before


@pytest.mark.parametrize("width, height", [(1920, 1080), (960, 720), (1366, 768)])
def test_resize_writes_the_size_and_places_visuals_as_a_fresh_build_would(built, tmp_path, capsys,
                                                                       width, height):
    """A resized page ends up exactly where a page built at that canvas would: the same size,
    and every Blueprint visual in the region the layout gives it there."""
    proj, spec = built
    assert _apply(proj, spec, *_size(width, height), "--resize-pages") == 0
    out = capsys.readouterr().out
    assert f"page: resize 1280x720 -> {width}x{height}" in out
    page = _page(proj)
    assert (page.width, page.height) == (width, height)

    fresh = tmp_path / "fresh"
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", fresh)
    assert _apply(fresh, spec, *_size(width, height)) == 0
    rects = {v.spec_id: v.rect for v in _page(fresh).visuals}
    assert {v.spec_id: v.rect for v in page.visuals} == rects

    rules = guidelines.load(GUIDE, overrides=guidelines.overrides_from(
        [f"canvas.width={width}", f"canvas.height={height}"]))
    assert [f for f in check_report(read_report(proj), rules).findings if f.page == page.name] == []
    capsys.readouterr()
    assert _apply(proj, spec, *_size(width, height), "--resize-pages") == 0  # nothing left to do
    assert "No changes" in capsys.readouterr().out


def test_resize_changes_only_width_and_height_in_page_json(built):
    proj, spec = built
    path = read_report(proj).root / _page(proj).source.path
    before = jsonfmt.load(path)
    assert _apply(proj, spec, *_size(1920, 1080), "--resize-pages") == 0
    after = jsonfmt.load(path)
    assert list(after) == list(before)  # same keys, same order
    assert {k: v for k, v in after.items() if before[k] != v} == {"width": 1920, "height": 1080}


def test_the_flag_does_nothing_when_the_size_already_matches(built, capsys):
    proj, spec = built
    assert _apply(proj, spec, "--resize-pages") == 0
    assert "No changes" in capsys.readouterr().out


def _hand_place(proj: Path, x: float, y: float, w: float = 200, h: float = 100) -> str:
    """Copy a visual from the fixture's hand-built page onto Blueprint's page, as a user would
    add one: no Blueprint annotations, its own position."""
    report = read_report(proj)
    source = next(p for p in report.pages if not p.spec)
    page = next(p for p in report.pages if p.spec == "r")
    visual = source.visuals[0]
    src = report.root / visual.source.path
    dest_dir = (report.root / page.source.path).parent / "visuals" / "handmade0000000000000"
    shutil.copytree(src.parent, dest_dir)
    doc = jsonfmt.load(dest_dir / "visual.json")
    doc["name"] = "handmade0000000000000"
    doc["position"] = {**doc["position"], "x": x, "y": y, "width": w, "height": h}
    (dest_dir / "visual.json").write_bytes(jsonfmt.dump_bytes(doc))
    return "handmade0000000000000"


def test_a_hand_placed_visual_inside_the_new_page_stays_exactly_where_it_is(built):
    proj, spec = built
    name = _hand_place(proj, 600, 600)  # inside both 1280x720 and 960x720
    path = next(proj.rglob(f"{name}/visual.json"))
    before = path.read_bytes()
    assert _apply(proj, spec, *_size(960, 720), "--resize-pages") == 0
    assert path.read_bytes() == before


def test_a_visual_the_resize_moves_onto_a_hand_placed_one_is_warned_about(built, capsys):
    """At 1280x720 the chart (main#1) ends at x=416; at 1920x1080 it is 608 wide, so it reaches a
    hand-placed visual at x=500 that it used to clear. apply says so, as for a new visual."""
    proj, spec = built
    name = _hand_place(proj, 500, 300, 100, 100)
    assert _apply(proj, spec, *_size(1920, 1080), "--resize-pages") == 0
    assert f"chart: overlaps hand-placed visual {name}" in capsys.readouterr().out


def test_a_hand_placed_visual_the_new_page_would_cut_off_is_refused(built, capsys):
    proj, spec = built
    name = _hand_place(proj, 1000, 400)  # right edge 1200: outside a 960px page
    before = _files(proj)
    assert _apply(proj, spec, *_size(960, 720), "--resize-pages") == 2
    err = capsys.readouterr().err
    assert f"visual {name}" in err and "it is hand-placed or ignored" in err
    assert "outside the 960x720 page (right=1200" in err
    assert "move it in Desktop first" in err
    assert _files(proj) == before
    # Growing the page leaves it inside, so that is fine.
    assert _apply(proj, spec, *_size(1920, 1080), "--resize-pages") == 0


def test_a_visual_dropped_from_the_spec_is_not_moved_and_can_block_a_shrink(built, tmp_path, capsys):
    proj, spec = built
    assert _apply(proj, spec, *_size(1920, 1080), "--resize-pages") == 0
    chart = next(v for v in _page(proj).visuals if v.spec_id == "chart")
    assert chart.rect.bottom > 720  # a 1920x1080 main row is taller than a 720px page
    spec.write_text(SPEC.replace("  - {type: column, id: chart, slots: {category: 'Sales[Country]', "
                                 "value: '[Total Amount]'}}\n", ""))
    capsys.readouterr()
    assert _apply(proj, spec, *_size(960, 720), "--resize-pages") == 2
    err = capsys.readouterr().err
    assert f"visual {chart.name} ({chart.visual_type})" in err
    assert "Blueprint visual 'chart' is no longer in the spec" in err


def test_the_mcp_apply_tool_takes_the_flag():
    from blueprint.commands import mcp_server
    assert "resize_pages" not in mcp_server.EXCLUDED


def test_layouts_resolve_is_what_the_resize_places_against():
    """The resize adds no geometry of its own: the regions are `layouts.load` at the new frame."""
    layout = layouts.load("dashboard-6", (ROOT / "guidelines" / "layouts",),
                          layouts.Frame(960, 720, 8, 16, 16))
    assert max(r.rect.right for r in layout.regions) <= 960 - 16
