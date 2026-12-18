"""Defaults first: one defaults file, layers over it, provenance, the version pin, and the
defaults a layout and a spec may leave to Blueprint.

That moving a default changes no output is tests/test_defaults_regression.py's job.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines, layouts, scaffold, spec
from blueprint.cli import main

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
PINNED = ROOT / "tests" / "pinned-layouts"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- one defaults file, layered ---------------------------------------------------------------


def test_defaults_version_in_the_file_is_the_one_the_code_ships():
    shipped = yaml.safe_load(guidelines.DEFAULTS.read_text(encoding="utf-8"))
    assert shipped["defaults_version"] == guidelines.DEFAULTS_VERSION


def test_every_fallback_the_loader_uses_is_in_defaults_yaml():
    """No default lives in Python: what a file leaves out is defaults.yaml's value."""
    raw = guidelines.builtin().raw
    g = guidelines.builtin()
    assert g.check.severity == raw["extensions"]["severity"]
    assert g.check.decorative_types == tuple(raw["extensions"]["decorative_types"])
    assert g.max_resize == raw["extensions"]["max_resize"]
    assert dict(g.layouts.row_heights) == raw["layouts"]["row_heights"]
    # `extensions: null` (or `severity: null`) in a layer still falls back to the file's values
    assert guidelines._severity({}) == raw["extensions"]["severity"]


def test_later_layers_win_and_lists_are_replaced_not_merged(tmp_path: Path):
    org = _write(tmp_path / "org.yaml", "version: 1\nname: Org\nspacing: {margin: 16, gutter: 16}\n"
                 "palette: {categorical: ['#111111', '#222222']}\n"
                 "extensions: {decorative_types: [image]}\n")
    report = tmp_path / "R.Report"
    _write(report / ".blueprint.yaml", "spacing: {gutter: 24}\npalette: {categorical: ['#333333']}\n")
    g = guidelines.load(org, report, guidelines.overrides_from(["spacing.margin=8"]))
    assert (g.spacing.grid, g.spacing.margin, g.spacing.gutter) == (8, 8, 24)
    assert g.palette.categorical == ("#333333",)  # replaced whole, not appended to the org's
    assert g.check.decorative_types == ("image",)  # replaces the default list
    assert g.check.severity["grid"] == "error"  # a mapping merges: the defaults' other keys stay


def test_provenance_names_the_layer_that_set_each_value(tmp_path: Path):
    org = _write(tmp_path / "org.yaml", "version: 1\nname: Org\nspacing: {margin: 16, gutter: 16}\n"
                 "extensions: {severity: {grid: warning}}\n")
    report = tmp_path / "R.Report"
    override = _write(report / ".blueprint.yaml", "spacing: {gutter: 24}\n")
    g = guidelines.load(org, report, guidelines.overrides_from(["palette.text=#333333"]))
    assert g.source_of("spacing.grid") == "defaults"
    assert g.source_of("spacing.margin") == str(org)
    assert g.source_of("spacing.gutter") == str(override)
    assert g.source_of("palette.text") == "command line"
    assert g.source_of("extensions.severity.grid") == str(org)
    assert g.source_of("extensions.severity.bounds") == "defaults"
    assert g.source_of("palette.categorical") == "defaults"  # a list is one value


def test_a_layer_replacing_a_mapping_with_a_scalar_takes_its_keys():
    p = guidelines.provenance([("a", {"x": {"y": 1, "z": 2}}), ("b", {"x": None})])
    assert p == {"x": "b"}


# --- the version pin ---------------------------------------------------------------------------


def test_no_pin_or_the_shipped_pin_says_nothing(tmp_path: Path):
    assert guidelines.defaults_note(guidelines.load(GUIDE)) is None
    pinned = _write(tmp_path / "g.yaml", f"defaults_version: {guidelines.DEFAULTS_VERSION}\n")
    g = guidelines.load(pinned)
    assert g.defaults_pin == guidelines.DEFAULTS_VERSION and guidelines.defaults_note(g) is None


def test_an_older_pin_is_a_check_note_and_an_apply_note(tmp_path: Path, monkeypatch, capsys,
                                                       card_chart_fixture: Path):
    monkeypatch.setattr(guidelines, "DEFAULTS_VERSION", guidelines.DEFAULTS_VERSION + 1)
    shipped = guidelines.DEFAULTS_VERSION
    old = _write(tmp_path / "g.yaml", GUIDE.read_text(encoding="utf-8").replace(
        'search_path: ["layouts"]', f'search_path: ["{ROOT / "guidelines" / "layouts"}"]')
        + f"defaults_version: {shipped - 1}\n")
    note = guidelines.defaults_note(guidelines.load(old))
    assert note and f"pin defaults_version {shipped - 1}" in note and f"version {shipped}" in note
    shutil.copytree(card_chart_fixture.parent, tmp_path / "proj")
    report = tmp_path / "proj" / "Fixture.Report"
    main(["check", "--report", str(report), "--guidelines", str(old)])
    assert f"note: {note}" in capsys.readouterr().out
    assert main(["apply", str(ROOT / "examples" / "sales-overview.yaml"), "--report", str(report),
                 "--guidelines", str(old), "--dry-run"]) == 0
    assert note in capsys.readouterr().out


@pytest.mark.parametrize("value, match", [
    (guidelines.DEFAULTS_VERSION + 1, "upgrade Blueprint"), (0, "integer >= 1"), ("one", "integer")])
def test_a_newer_or_malformed_pin_is_refused(tmp_path: Path, value, match):
    with pytest.raises(guidelines.GuidelinesError, match=match):
        guidelines.load(_write(tmp_path / "g.yaml", f"defaults_version: {value!r}\n"))


# --- layouts: name and height may be left to the defaults ---------------------------------------


FRAME = layouts.Frame(1280, 720, 8, 16, 16)


def test_a_row_without_a_height_takes_its_roles_default_and_others_fill():
    short = layouts.parse({"rows": [{"role": "header"}, {"role": "kpi-row", "columns": 2},
                                    {"role": "main"}]}, expected_name="x", frame=FRAME)
    long = layouts.parse({"rows": [{"role": "header", "height": 64},
                                   {"role": "kpi-row", "height": 160, "columns": 2},
                                   {"role": "main", "height": "fill"}]}, expected_name="x", frame=FRAME)
    assert short.regions == long.regions and short.name == "x"


def test_the_guidelines_row_heights_change_a_layout_that_leaves_heights_out(tmp_path: Path):
    g = guidelines.load(_write(tmp_path / "g.yaml", "canvas: {width: 1280, height: 720}\n"
                               "spacing: {margin: 16, gutter: 16}\n"
                               "layouts: {row_heights: {header: 80, band: 48}}\n"))
    assert dict(g.layouts.row_heights) == {"header": 80, "kpi-row": 160, "band": 48}  # merged
    rows = {"rows": [{"role": "header"}, {"role": "band"}, {"role": "main"}]}
    heights = [r.rect.height for r in layouts.parse(rows, expected_name="x",
                                                    frame=layouts.Frame.of(g)).regions]
    assert heights[:2] == [80, 48]
    stated = {"rows": [{"role": "header", "height": 64}, {"role": "main"}]}
    assert layouts.parse(stated, expected_name="x", frame=layouts.Frame.of(g)).regions[0].rect.height == 64


@pytest.mark.parametrize("value", ["tall", 0, -8, True])
def test_a_bad_row_height_default_is_refused(tmp_path: Path, value):
    with pytest.raises(guidelines.GuidelinesError, match="layouts.row_heights"):
        guidelines.load(_write(tmp_path / "g.yaml", f"layouts: {{row_heights: {{header: {value}}}}}\n"))


def test_a_written_name_must_still_match_the_file():
    with pytest.raises(layouts.LayoutError, match="must be 'x'"):
        layouts.parse({"name": "y", "rows": [{"role": "main"}]}, expected_name="x", frame=FRAME)


def test_rows_text_leaves_out_a_height_the_layout_left_out():
    text = layouts.rows_text("x", (scaffold.parse_row("header"), scaffold.parse_row("main:fillx2")))
    assert text == "name: x\nrows:\n  - { role: header }\n  - { role: main,   height: fill, columns: 2 }\n"


# --- specs: a header's title is the page name -------------------------------------------------


def test_a_header_without_a_title_shows_the_page_name():
    ps = spec.parse({"page": "Sales", "visuals": [{"type": "header"}]})
    assert ps.visuals[0].title == "Sales"
    ps = spec.parse({"page": "Sales", "visuals": [{"type": "header", "title": "Other"}]})
    assert ps.visuals[0].title == "Other"


def test_describe_spec_shows_where_each_visual_lands_and_what_was_defaulted(tmp_path: Path, capsys):
    path = _write(tmp_path / "sales.yaml", "page: Sales\nvisuals:\n  - type: header\n"
                  "  - {type: card, id: total, slots: {value: '[Total Amount]'}}\n")
    assert main(["describe", "--guidelines", str(GUIDE), "--spec", str(path), "--json"]) == 0
    s = json.loads(capsys.readouterr().out)["resolved"]["specs"][0]
    assert (s["id"], s["layout"], s["defaulted"]) == ("sales", "standard-4-up",
                                                      {"id": "the file name", "layout": "layouts.default"})
    header, card = s["visuals"]
    assert header["title"] == "Sales" and set(header["defaulted"]) == {"id", "region", "title"}
    assert (card["region"], card["position"], set(card["defaulted"])) == ("main#1", [16, 272, 616, 432],
                                                                          {"region"})


def test_describe_resolved_splits_what_a_file_set_from_the_defaults(capsys):
    assert main(["describe", "--guidelines", str(GUIDE), "--section", "resolved", "--json"]) == 0
    r = json.loads(capsys.readouterr().out)["resolved"]
    assert r["set"]["spacing.margin"] == {"value": 16, "by": str(GUIDE)}
    assert r["defaults"]["canvas.tooltip.width"] == 400 and "spacing.margin" not in r["defaults"]


# Each shipped defaults_version and the digest of every default it covers: defaults.yaml's values. Changing a default
# without raising DEFAULTS_VERSION fails here, so a pinned project is never changed silently.
# To change a default: raise DEFAULTS_VERSION and defaults.yaml's defaults_version, add the new
# version and its digest here, and say what changed in the CHANGELOG and defaults.yaml's header.
DEFAULTS_DIGESTS = {1: "b9f4aa40b635762c546a954b5a646f020c9a821c45242dd8ec4291c315be33d0"}


def test_a_changed_default_raises_defaults_version():
    import hashlib
    data = {"defaults": yaml.safe_load(guidelines.DEFAULTS.read_text(encoding="utf-8"))}
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    assert DEFAULTS_DIGESTS.get(guidelines.DEFAULTS_VERSION) == digest, (
        "a default changed: raise DEFAULTS_VERSION (and defaults.yaml's defaults_version), then "
        f"record {guidelines.DEFAULTS_VERSION + 1}: {digest!r} in DEFAULTS_DIGESTS")
