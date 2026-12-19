"""Defaults first: one defaults file, layers over it, provenance, the version pin, the defaults a
layout and a spec may leave to Blueprint, and size floors (warning vs refusal).

That moving a default changes no output is tests/test_defaults_regression.py's job.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines, layouts, scaffold, spec, validate
from blueprint.cli import main
from blueprint.model import Field
from blueprint.pbir import jsonfmt, render
from blueprint.pbir.reader import read_report
from blueprint.slots import contracts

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


# --- size floors: a warning under comfortable, a refusal under hard -------------------------------


def _kpi_row_spec(tmp_path: Path) -> Path:
    return _write(tmp_path / "floors.yaml", "page: Floors\nlayout: standard-4-up\nvisuals:\n"
                  "  - type: header\n"
                  "  - {type: card, id: total, region: kpi-row, slots: {value: '[Total Amount]'}}\n")


def _fixture(tmp_path: Path, card_chart_fixture: Path) -> Path:
    shutil.copytree(card_chart_fixture.parent, tmp_path / "proj")
    return tmp_path / "proj" / "Fixture.Report"


PINNED_LAYOUTS = ["--set", f"layouts.search_path=['{PINNED}']"]  # standard-4-up at 120px


def test_under_the_comfortable_floor_apply_and_check_warn(tmp_path, capsys, card_chart_fixture):
    report = _fixture(tmp_path, card_chart_fixture)
    assert main(["apply", str(_kpi_row_spec(tmp_path)), "--report", str(report),
                 "--guidelines", str(GUIDE), *PINNED_LAYOUTS]) == 0
    out = capsys.readouterr().out
    assert ("total (card) in region kpi-row#1 is 1248x120; a card needs at least 200x160 "
            "(Desktop clips a titled card's label or its value); use a taller kpi-row row") in out
    assert "provisional" not in out  # measured
    found = [f for f in validate.check_report(read_report(report), guidelines.load(GUIDE)).findings
             if f.rule.startswith("size")]
    assert [(f.rule, f.severity) for f in found] == [("size", "warning")]


def test_under_a_hard_floor_apply_refuses_and_check_errs(tmp_path, capsys, card_chart_fixture,
                                                         monkeypatch):
    report = _fixture(tmp_path, card_chart_fixture)
    floor = dataclasses.replace(contracts()["card"].min_size, hard=(None, 140), provisional=True)
    tall = {**contracts(), "card": dataclasses.replace(contracts()["card"], min_size=floor)}
    monkeypatch.setattr(layouts, "contracts", lambda *a: tall)
    before = {p: p.read_bytes() for p in report.rglob("*") if p.is_file()}
    assert main(["apply", str(_kpi_row_spec(tmp_path)), "--report", str(report),
                 "--guidelines", str(GUIDE), *PINNED_LAYOUTS]) == 2
    err = capsys.readouterr().err
    assert "a card needs at least 140px of height; use a taller kpi-row row" in err
    assert "provisional: not yet measured" in err
    assert {p: p.read_bytes() for p in report.rglob("*") if p.is_file()} == before  # nothing written

    monkeypatch.setattr(layouts, "contracts", contracts)
    assert main(["apply", str(_kpi_row_spec(tmp_path)), "--report", str(report),
                 "--guidelines", str(GUIDE), *PINNED_LAYOUTS]) == 0
    monkeypatch.setattr(validate, "contracts", lambda *a: tall)
    found = [f for f in validate.check_report(read_report(report), guidelines.load(GUIDE)).findings
             if f.rule.startswith("size")]
    assert [(f.rule, f.severity) for f in found] == [("size-floor", "error")]


@pytest.mark.parametrize("raw, match", [
    ({"comfortable": {"height": 100}, "hard": {"height": 120}}, "above"),
    ({"comfortable": {"depth": 1}}, "width, height"),
    ({"soft": {}}, "takes comfortable"),
])
def test_a_malformed_min_size_is_refused(raw, match):
    from blueprint.slots import ContractError, _min_size
    with pytest.raises(ContractError, match=match):
        _min_size(raw, "x.yaml")


def test_only_measured_floors_ship():
    """Every number in a shipped contract's min_size came from Desktop (provisional: false)."""
    floors = {n: c.min_size for n, c in contracts().items() if c.min_size}
    assert set(contracts()) - set(floors) == {"header", "button", "image", "shape"}
    assert all(not f.provisional and f.why for f in floors.values())
    # 120px high drew only an icon and 160 drew the chart (probes 63, 64): 120 or less is refused
    assert {n: f.hard for n, f in floors.items() if f.hard != (None, None)} == dict.fromkeys(
        ("column", "bar", "line", "area", "stacked-bar", "stacked-column", "stacked-column-100",
         "scatter"), (None, 121))


def test_a_chart_desktop_draws_as_an_icon_is_refused(tmp_path, capsys, card_chart_fixture):
    """The shipped hard floor, end to end: 120px high is refused, 160 is built with a warning."""
    report = _fixture(tmp_path, card_chart_fixture)
    spec = _write(tmp_path / "chart.yaml", "page: Chart\nlayout: standard-4-up\nvisuals:\n"
                  "  - {type: area, id: trend, region: kpi-row, "
                  "slots: {category: 'Sales[Country]', value: '[Total Amount]'}}\n")
    args = ["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]
    before = {p: p.read_bytes() for p in report.rglob("*") if p.is_file()}
    assert main([*args, *PINNED_LAYOUTS]) == 2
    assert "an area needs at least 121px of height; use a taller kpi-row row" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in report.rglob("*") if p.is_file()} == before
    assert main(args) == 0
    assert "an area needs at least 200x240 (Desktop drops an axis or its labels)" in \
        capsys.readouterr().out


def test_the_fix_a_size_message_names_is_one_that_works(tmp_path, capsys, card_chart_fixture):
    """A row that writes `height:` isn't changed by layouts.row_heights, so the message names only
    the setting that sizes that row; `check` reads the report, not the layout, so it says less."""
    spec_path = _kpi_row_spec(tmp_path)
    report = _fixture(tmp_path, card_chart_fixture)
    base = ["apply", str(spec_path), "--report", str(report), "--guidelines", str(GUIDE), "--dry-run"]
    assert main([*base, *PINNED_LAYOUTS]) == 0  # the pinned row writes `height: 120`
    assert "use a taller kpi-row row (its `height:` in the layout), or a different layout" in \
        capsys.readouterr().out
    assert main([*base, "--set", "layouts.row_heights.kpi-row=120"]) == 0  # shipped: no height
    assert ("use a taller kpi-row row (layouts.row_heights.kpi-row in the guidelines, or a "
            "`height:` on the row), or a different layout") in capsys.readouterr().out
    assert main(base[:-1] + ["--set", "layouts.row_heights.kpi-row=120"]) == 0
    found = [f for f in validate.check_report(read_report(report), guidelines.load(GUIDE)).findings
             if f.rule == "size"]
    assert [f.message.split("; use ")[1] for f in found] == [
        "a taller kpi-row row (in the layout), or a different layout"]


# --- what a visual's own fields need, on top of its floor (probe 65) -------------------------------

P65 = ["Sales", "Profit", "COGS", "Gross Sales", "Discounts", "Units Sold", "Sale Price",
       "Manufacturing Price", "Month Number", "Year"]


def _sums(n: int) -> list[Field]:
    return [Field("aggregation", "financials", c, "Sum") for c in P65[:n]]


def _needs(kind: str, fields: dict, width: float = 2000, **options) -> tuple:
    return contracts()[kind].needs(fields, {k: {v} for k, v in options.items()}, width).box


@pytest.mark.parametrize("kind, n, cut, whole", [
    ("column", 3, 280, 320), ("column", 6, 600, 680), ("column", 10, 1120, 1240),
    ("line", 6, 600, 680)])
def test_a_legend_needs_what_desktop_needed(kind, n, cut, whole):
    """Probe 65: names were still cut at ``cut`` and whole at ``whole``."""
    assert cut < _needs(kind, {"Y": _sums(n)})[0] <= whole


@pytest.mark.parametrize("kind, n, scrolled", [
    ("table", 3, 360), ("table", 6, 720), ("table", 10, 1280),  # its short-values sweep
    ("matrix", 3, 520), ("matrix", 6, 880), ("matrix", 10, 1440)])
def test_headers_never_ask_for_more_than_desktop_needed(kind, n, scrolled):
    """Data can only add width, so the names give the least a visual needs: at that width Desktop
    still scrolled (probe 65). So a warning can come late, but isn't false."""
    country = Field("column", "financials", "Country")
    fields = ({"Values": [country, *_sums(n - 1)]} if kind == "table" else
              {"Rows": [country], "Values": _sums(n)})
    assert 0.65 * scrolled < _needs(kind, fields)[0] <= scrolled


def test_three_short_names_fit_a_third_of_a_page():
    """Probe 33: Desktop drew this table in 208 of its 400px, so a warning would be false."""
    fields = {"Values": [Field("column", "Sales", "Country"), Field("column", "Sales", "Region"),
                         Field("measure", "Sales", "Total Amount")]}
    assert _needs("table", fields) == (320, 240)


def test_a_legend_that_is_off_or_beside_the_chart_costs_no_width():
    six = {"Y": _sums(6)}
    for kind in ("column", "bar", "line"):
        assert _needs(kind, six, legend="top") == _needs(kind, six) != (200, 240)
        for value in ("off", "left", "right"):
            assert _needs(kind, six, legend=value) == (200, 240)
    assert _needs("column", {"Y": [Field("measure", "T", "x" * 90)]}) == (200, 240)  # one: no legend


@pytest.mark.parametrize("n, width, short, enough", [
    (3, 200, 200, 240), (6, 200, 320, 400), (10, 200, 480, 600), (3, 440, 0, 160)])
def test_a_multi_row_card_needs_a_line_per_row_of_values(n, width, short, enough):
    assert short < _needs("multi-row-card", {"Values": _sums(n)}, width)[1] <= enough


def test_a_hierarchy_counts_its_levels_by_their_names():
    levels = [Field("hierarchy_level", "Geo", "Places", level="L" * 20) for _ in range(4)]
    assert _needs("table", {"Values": levels})[0] == 40 + 4 * (7 * 20 + 10)


def test_apply_and_check_say_the_same_about_too_many_names(tmp_path, capsys, card_chart_fixture):
    """End to end, and only ever a warning. A legend turned off in Desktop silences both."""
    report = _fixture(tmp_path, card_chart_fixture)
    values = ", ".join(f"{{field: 'Sales[Amount]', aggregate: {a}}}"
                       for a in ("sum", "average", "min", "max", "count"))
    spec = _write(tmp_path / "many.yaml", "page: Many\nlayout: grid-2x3\nvisuals:\n"
                  "  - {type: column, id: many, slots: {category: 'Sales[Country]', "
                  f"value: [{values}]}}}}\n")
    args = ["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]
    said = ("a column needs at least about 552x240 for the 5 names in `value` (the legend cuts or "
            "hides names); use fewer columns in the main row, or fewer main visuals or fewer fields "
            "in `value`, or a different layout")

    def found():
        return [f for f in validate.check_report(read_report(report), guidelines.load(GUIDE)).findings
                if f.rule.startswith("size")]
    assert main(args) == 0
    assert said in capsys.readouterr().out
    assert [(f.rule, f.severity) for f in found()] == [("size", "warning")] and said in found()[0].message

    visual = next(p for p in report.rglob("visual.json") if '"many"' in p.read_text(encoding="utf-8"))
    doc = jsonfmt.load(visual)
    visual.write_bytes(jsonfmt.dump_bytes(render.with_option(doc, "legend", "show", "false")))
    assert found() == []
    assert main(args) == 0
    assert "names in `value`" not in capsys.readouterr().out


@pytest.mark.parametrize("raw, match", [
    ({"names": {"slots": {"value": "some"}, "char": 7, "pad": 10}}, "names takes slots"),
    ({"names": {"slots": {"nope": "all"}, "char": 7, "pad": 10}}, "no slot of this contract: nope"),
    ({"names": {"slots": {"value": "all"}, "char": 7, "pad": 10, "unless": {"legend": ["of"]}}},
     "not an option and its values"),
    ({"lines": {"slot": "value", "value": 110}}, "lines takes slot"),
])
def test_a_malformed_field_cost_is_refused(tmp_path, raw, match):
    from blueprint.slots import ContractError
    _write(tmp_path / "v" / "mine.yaml",
           yaml.safe_dump({"type": "mine", "visual_type": "mineChart", "inherits": "column",
                           "min_size": raw}))
    with pytest.raises(ContractError, match=match):
        contracts((tmp_path / "v",))


def test_a_cost_on_a_floor_with_no_height_names_only_the_width(tmp_path):
    _write(tmp_path / "v" / "wide.yaml", "type: wide\nvisual_type: wideChart\ninherits: column\n"
           "min_size: {comfortable: {width: 200}, provisional: false, "
           "names: {slots: {value: all}, char: 7, pad: 11}}\n")
    which, message = layouts.size_problem("v", 300, 200, contracts((tmp_path / "v",))["wide"],
                                          {"Y": _sums(6)}, {})
    assert which == "comfortable" and "needs at least about 675px of width for the 6 names" in message
    assert "None" not in message


def test_a_child_contract_drops_the_cost_of_a_slot_or_option_it_dropped(tmp_path):
    _write(tmp_path / "v" / "bare.yaml", "type: bare\nvisual_type: bareChart\ninherits: column\nslots: {}\n")
    _write(tmp_path / "v" / "plain.yaml", "type: plain\nvisual_type: plainChart\ninherits: column\noptions: {}\n")
    known = contracts((tmp_path / "v",))
    assert known["bare"].min_size.names is None and known["bare"].min_size.hard == (None, 121)
    assert known["plain"].min_size.names.unless == {}


# Each shipped defaults_version and the digest of every default it covers: defaults.yaml's values
# and every contract's min_size (a new floor changes what `apply` accepts). Changing a default
# without raising DEFAULTS_VERSION fails here, so a pinned project is never changed silently.
# To change a default: raise DEFAULTS_VERSION and defaults.yaml's defaults_version, add the new
# version and its digest here, and say what changed in the CHANGELOG and defaults.yaml's header.
DEFAULTS_DIGESTS = {1: "d191e2482c51735fa4c2b17e2a33b26e285902b2ed9f4469646ceea8b48207f1"}


def test_a_changed_default_raises_defaults_version():
    import hashlib
    data = {"defaults": yaml.safe_load(guidelines.DEFAULTS.read_text(encoding="utf-8")),
            "min_size": {n: dataclasses.asdict(c.min_size) for n, c in sorted(contracts().items())
                         if c.min_size}}
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    assert DEFAULTS_DIGESTS.get(guidelines.DEFAULTS_VERSION) == digest, (
        "a default changed: raise DEFAULTS_VERSION (and defaults.yaml's defaults_version), then "
        f"record {guidelines.DEFAULTS_VERSION + 1}: {digest!r} in DEFAULTS_DIGESTS")
