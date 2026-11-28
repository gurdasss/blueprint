"""`bp new layout NAME --from FILE`: a fixed-coordinate layout rewritten as rows, only when exact.

The converted file must build the same page the old one did (every region's key and rectangle,
on the old file's canvas); anything rows can't reproduce is refused, and then nothing is written.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import layouts
from blueprint.cli import main
from blueprint.layouts import Frame, LayoutError

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = ROOT / "guidelines" / "layouts"
GUIDE = ROOT / "guidelines" / "example.yaml"
FRAME = Frame(1280, 720, 8, 16, 16)


def fixed_text(layout: layouts.Layout) -> str:
    """The deprecated form of a layout: its canvas and every region's pixels."""
    lines = [f"name: {layout.name}", f"canvas: {{ width: {layout.width}, height: {layout.height} }}",
             "regions:"]
    lines += [f"  - {{ role: {r.role}, x: {r.rect.x:g}, y: {r.rect.y:g}, w: {r.rect.width:g}, "
              f"h: {r.rect.height:g} }}" for r in layout.regions]
    return "\n".join(lines) + "\n"


def _body(text: str) -> str:
    return "".join(ln for ln in text.splitlines(keepends=True) if not ln.startswith("#"))


def _convert(path: Path, extra: tuple[str, ...] = ()) -> int:
    """Rewrite ``path`` in place: NAME is the --from file itself, the one overwrite allowed."""
    return main(["new", "layout", str(path), "--from", str(path), "--guidelines", str(GUIDE), *extra])


@pytest.mark.parametrize("name", sorted(p.stem for p in SHIPPED.glob("*.yaml")))
def test_every_shipped_layout_round_trips_through_its_fixed_form(name, tmp_path, capsys):
    """Each shipped rows layout, written out as the fixed pixels it gives at 1280x720, converts
    back to exactly the rows file that ships."""
    layout = layouts.load(name, (SHIPPED,), FRAME)
    path = tmp_path / f"{name}.yaml"
    path.write_text(fixed_text(layout))
    assert _convert(path) == 0
    # A row's `visual:` is a scaffold suggestion with no pixels, so the fixed form can't carry it
    # and convert can't bring it back: compare everything else.
    shipped = re.sub(r", visual: (\[[^]]*\]|[a-z0-9-]+)", "",
                     _body((SHIPPED / f"{name}.yaml").read_text()))
    assert path.read_text() == shipped
    assert "identical at 1280x720" in capsys.readouterr().out


def test_the_probe_pinned_120px_layout_converts_with_its_own_kpi_height(tmp_path):
    path = tmp_path / "standard-4-up.yaml"
    shutil.copy(ROOT / "tests" / "pinned-layouts" / "standard-4-up.yaml", path)
    assert _convert(path) == 0
    rows = yaml.safe_load(path.read_text())["rows"]
    assert rows == [{"role": "header", "height": 64}, {"role": "kpi-row", "height": 120},
                    {"role": "main", "height": "fill", "columns": 2}]


def test_leading_comments_are_kept_and_the_regions_are_gone(tmp_path):
    layout = layouts.load("two-up", (SHIPPED,), FRAME)
    path = tmp_path / "two-up.yaml"
    path.write_text("# Our house layout.\n# Two charts.\n\n" + fixed_text(layout))
    assert _convert(path) == 0
    text = path.read_text()
    assert text.startswith("# Our house layout.\n# Two charts.\nname: two-up\nrows:\n")
    assert "regions" not in text and "canvas" not in text


def test_the_converted_layout_builds_the_same_page(tmp_path, capsys):
    """Apply with the fixed layout, convert it, apply again: nothing changes."""
    lay = tmp_path / "layouts"
    lay.mkdir()
    (lay / "house.yaml").write_text(fixed_text(layouts.load("dashboard-6", (SHIPPED,), FRAME))
                                    .replace("dashboard-6", "house"))
    guide = tmp_path / "g.yaml"
    guide.write_text(GUIDE.read_text().replace('search_path: ["layouts"]', f"search_path: ['{lay}']"))
    proj = tmp_path / "proj"
    shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", proj)
    spec = tmp_path / "house-page.yaml"
    spec.write_text("page: H\nlayout: house\nvisuals:\n  - {type: header, title: H}\n"
                    "  - {type: card, region: kpi-row, slots: {value: '[Total Amount]'}}\n"
                    "  - {type: column, slots: {category: 'Sales[Country]', value: '[Total Amount]'}}\n")
    args = ["apply", str(spec), "--report", str(proj), "--guidelines", str(guide)]
    assert main(args) == 0
    assert "deprecated" in capsys.readouterr().out
    house = lay / "house.yaml"
    assert main(["new", "layout", str(house), "--from", str(house), "--guidelines", str(guide)]) == 0
    capsys.readouterr()
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "No changes" in out and "deprecated" not in out


@pytest.mark.parametrize("regions, match", [
    ([(  "main", 16, 16, 600, 688), ("main", 632, 16, 632, 688)],
     "columns of different widths"),
    ([("header", 16, 16, 616, 64), ("main", 648, 16, 616, 64)], r"mixes roles \(header, main\)"),
    ([("main", 16, 16, 400, 688), ("main", 432, 16, 832, 336), ("main", 432, 368, 832, 336)],
     "don't form rows"),
    # Six columns of 192 with 16px gaps leave slack: rows fill the width (168 with 48px gaps).
    ([("main", 16 + i * 208, 16, 192, 688) for i in range(6)],
     r"main#1 16,16 192x688 is drawn there, but as rows it would be main#1 16,16 168x688"),
    # Declared right to left: rows number left to right, so the keys would move.
    ([("main", 648, 16, 616, 688), ("main", 16, 16, 616, 688)], "can't be written as rows"),
])
def test_what_rows_cannot_reproduce_is_refused_and_nothing_is_written(tmp_path, capsys, regions,
                                                                       match):
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: bad\ncanvas: {width: 1280, height: 720}\nregions:\n" + "".join(
        f"  - {{role: {r}, x: {x}, y: {y}, w: {w}, h: {h}}}\n" for r, x, y, w, h in regions))
    before = bad.read_bytes()
    assert _convert(bad) == 2
    err = capsys.readouterr().err
    assert "Nothing was written" in err
    assert re.search(match, err), err
    assert bad.read_bytes() == before
    # Under another name, too: nothing is written there either.
    assert main(["new", "layout", str(tmp_path / "other.yaml"), "--from", str(bad),
                 "--guidelines", str(GUIDE)]) == 2
    assert not (tmp_path / "other.yaml").exists()


def test_other_spacing_is_given_with_set(tmp_path, capsys):
    """A layout drawn for a 24px gutter doesn't reproduce under the example's 16px one, and the
    error says how to name the spacing it was drawn for."""
    layout = layouts.load("dashboard-6", (SHIPPED,), Frame(1280, 720, 8, 16, 24))
    path = tmp_path / "dashboard-6.yaml"
    path.write_text(fixed_text(layout))
    assert _convert(path) == 2
    assert "--set spacing.gutter" in capsys.readouterr().err
    assert _convert(path, extra=("--set", "spacing.gutter=24")) == 0


def test_already_rows_dry_run_and_errors(tmp_path, capsys):
    rows = tmp_path / "one-up.yaml"
    shutil.copy(SHIPPED / "one-up.yaml", rows)
    before = rows.read_bytes()
    assert _convert(rows) == 2
    assert rows.read_bytes() == before and "already a rows layout" in capsys.readouterr().err

    fixed = tmp_path / "two-up.yaml"
    fixed.write_text(fixed_text(layouts.load("two-up", (SHIPPED,), FRAME)))
    before = fixed.read_bytes()
    assert _convert(fixed, extra=("--dry-run",)) == 0
    out = capsys.readouterr().out
    assert "Dry run: nothing was written" in out and "height: fill, columns: 2" in out
    assert fixed.read_bytes() == before

    # A new name never overwrites another file.
    other = tmp_path / "taken.yaml"
    other.write_text("keep\n")
    assert main(["new", "layout", str(other), "--from", str(fixed), "--guidelines", str(GUIDE)]) == 2
    assert other.read_text() == "keep\n" and "exists; nothing was written" in capsys.readouterr().err


def test_from_writes_a_new_name_and_keeps_the_old_file(tmp_path, capsys):
    fixed = tmp_path / "old.yaml"
    fixed.write_text(fixed_text(layouts.load("two-up", (SHIPPED,), FRAME)).replace("two-up", "old"))
    before = fixed.read_bytes()
    assert main(["new", "layout", str(tmp_path / "fresh.yaml"), "--from", str(fixed),
                 "--guidelines", str(GUIDE)]) == 0
    assert fixed.read_bytes() == before
    assert yaml.safe_load((tmp_path / "fresh.yaml").read_text())["name"] == "fresh"


def test_to_rows_says_which_rows_fill():
    """The one choice the fixed form doesn't state: of the splits that reproduce it, the most
    fill rows, then the tallest. standard-4-up reproduces with either the header or the main
    row as fill at 1280x720; main wins."""
    layout = layouts.parse(yaml.safe_load(fixed_text(layouts.load("standard-4-up", (SHIPPED,), FRAME))))
    rows, got = layouts.to_rows(layout, FRAME)
    assert [r.height for r in rows] == [64, 160, None]
    assert [(r.key, r.rect) for r in got.regions] == [(r.key, r.rect) for r in layout.regions]
    with pytest.raises(LayoutError):
        layouts.to_rows(layout, Frame(1280, 720, 8, 16, 32))
