"""A spec's `group:` (probe 57's shapes): visuals sharing a name are one Desktop group."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from blueprint import spec
from blueprint.cli import main
from blueprint.model import Rect
from blueprint.pbir import jsonfmt
from blueprint.pbir.reader import read_report
from tests.conftest import fixture_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
CHART = '{category: "Sales[Country]", value: "[Total Amount]"}'
SPEC = f"""\
page: Grouped
layout: grid-2x3
visuals:
  - {{type: header, title: Grouped, group: banner}}
  - {{type: card, id: a, title: A, slots: {{value: "[Total Amount]"}}, group: banner}}
  - {{type: card, id: b, title: B, slots: {{value: "[Total Amount]"}}}}
  - {{type: column, id: c, title: C, slots: {CHART}, group: pair}}
  - {{type: bar, id: d, title: D, slots: {CHART}, group: pair}}
  - {{type: pie, id: e, title: E, slots: {CHART}, group: pair}}
"""


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "proj"
    shutil.copytree(fixture_report("02-card-and-chart").parent, p)
    (p / "specs").mkdir()
    (p / "specs" / "grouped.yaml").write_text(SPEC)
    return p


def _apply(proj, capsys, *extra, spec_text=None):
    if spec_text is not None:
        (proj / "specs" / "grouped.yaml").write_text(spec_text)
    capsys.readouterr()
    code = main(["apply", str(proj / "specs"), "--report", str(proj), "--guidelines", str(GUIDE), *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def _page(proj):
    [page] = [p for p in read_report(proj / "Fixture.Report").pages if p.display_name == "Grouped"]
    return page, {v.group_name or v.spec_id: v for v in page.visuals}


@pytest.mark.parametrize("visuals, match", [
    ('[{type: card, slots: {value: "[X]"}, group: solo}]', "group 'solo' has only this visual"),
    ('[{type: card, blueprint: ignore, group: g}, {type: card, slots: {value: "[X]"}, group: g}]',
     "an ignored visual is never written"),
    ('[{type: card, slots: {value: "[X]"}, group: " g"}, {type: card, slots: {value: "[X]"}, group: " g"}]',
     "must be a group name"),
])
def test_spec_refusals(visuals, match):
    with pytest.raises(spec.SpecError, match=match):
        spec.parse(yaml.safe_load(f"page: P\nlayout: one-up\nvisuals: {visuals}\n"))


def test_a_group_is_written_in_desktops_shape_around_its_visuals(proj, capsys):
    code, out = _apply(proj, capsys)
    assert code == 0, out
    assert "new group 'pair' around c, d, e at 16,96 1248x608" in out
    page, vs = _page(proj)
    pair = vs["pair"]
    doc = pair.source.data
    assert list(doc) == ["$schema", "name", "position", "visualGroup", "annotations"]
    assert doc["visualGroup"] == {"displayName": "pair", "groupMode": "ScaleMode"}
    assert "visual" not in doc and pair.rect == Rect(16, 96, 1248, 608)
    for sid in ("c", "d", "e"):
        v = vs[sid]
        assert v.parent_group == pair.name and page.placed_by_blueprint(v)
        assert list(v.source.data)[:5] == ["$schema", "name", "position", "visual", "parentGroupName"]
    # each child sits where its region is, as an offset from the group's corner (probe 57)
    assert vs["c"].rect == Rect(848, 0, 400, 296) and page.page_rect(vs["c"]) == Rect(864, 96, 400, 296)
    assert page.page_rect(vs["header-1"]) == Rect(16, 16, 1248, 64)
    assert vs["b"].parent_group is None and vs["b"].rect == Rect(440, 96, 400, 296)
    # z and tabOrder come after the page's visuals, as Desktop numbered a new group
    assert pair.z > max(v.z for v in page.visuals if not v.is_group)

    assert _apply(proj, capsys, "--dry-run")[1].count("No changes.") == 1  # a re-run changes nothing
    capsys.readouterr()
    assert main(["check", "--report", str(proj), "--guidelines", str(GUIDE)]) in (0, 1)
    out = capsys.readouterr().out
    assert "groups made in Desktop" not in out  # Blueprint's grouped visuals are checked...
    assert "Grouped (" not in out  # ...and the page has no finding


def test_a_visual_leaving_a_group_goes_back_to_the_page_and_the_box_shrinks(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    changed = SPEC.replace("title: E, slots: " + CHART + ", group: pair}", "title: E, slots: " + CHART + "}")
    code, out = _apply(proj, capsys, spec_text=changed)
    assert code == 0, out
    assert "out of its group" in out
    page, vs = _page(proj)
    assert vs["e"].parent_group is None and vs["e"].rect == Rect(440, 408, 400, 296)
    assert vs["pair"].rect == Rect(16, 96, 1248, 608)  # c and d alone still span it
    assert page.page_rect(vs["d"]) == Rect(16, 408, 400, 296)


def test_a_group_dropped_from_the_spec_is_refused(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    code, out = _apply(proj, capsys, spec_text=SPEC.replace(", group: banner", ""))
    assert code == 2 and "group 'banner' is in the report but no longer in the spec" in out
    assert "Ungroup" in out


def test_a_visual_a_user_grouped_is_refused_into_a_spec_group(proj, capsys):
    plain = SPEC.replace(", group: pair", "")
    assert _apply(proj, capsys, spec_text=plain)[0] == 0
    _, vs = _page(proj)
    c_file = proj / "Fixture.Report" / vs["c"].source.path
    # what Desktop wrote in probe 57 step 02: a group container, and c inside it
    gdir = c_file.parent.parent / "aaaaaaaaaaaaaaaaaaaa"
    gdir.mkdir()
    (gdir / "visual.json").write_bytes(jsonfmt.dump_bytes({
        "$schema": vs["c"].source.data["$schema"], "name": "aaaaaaaaaaaaaaaaaaaa",
        "position": {"x": 800, "y": 96, "z": 9000, "height": 296, "width": 464, "tabOrder": 9000},
        "visualGroup": {"displayName": "Group 1", "groupMode": "ScaleMode"}}))
    doc = dict(vs["c"].source.data)
    doc["position"] = {**doc["position"], "x": 64, "y": 0}
    c_file.write_bytes(jsonfmt.dump_bytes(
        {**{k: doc[k] for k in ("$schema", "name", "position", "visual")}, "parentGroupName": "aaaaaaaaaaaaaaaaaaaa",
         "annotations": doc["annotations"]}))
    code, out = _apply(proj, capsys, "--dry-run")
    assert code == 0 and "c: in a group made in Desktop" in out and "overlaps" not in out
    code, out = _apply(proj, capsys, "--dry-run", spec_text=SPEC)
    assert code == 2 and "(c): is in a group made in Desktop, and the spec puts it in group 'pair'" in out


def test_page_rect_adds_every_enclosing_groups_offset(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    page, vs = _page(proj)
    for sid, region in (("a", Rect(16, 96, 400, 296)), ("d", Rect(16, 408, 400, 296))):
        assert page.page_rect(vs[sid]) == region
