"""Images, buttons and shapes (probe 59's shapes): `type: image|button|shape`, images named from
the guidelines' `images.search_path`, a page link by the target page's name."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from blueprint import images
from blueprint.cli import main
from blueprint.pbir import jsonfmt, resources
from blueprint.pbir.reader import read_report
from tests.conftest import fixture_report

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle cx="4" cy="4" r="3"/></svg>'
LAYOUT = """\
name: icon-header
rows:
  - { role: header, height: 64, columns: [48, fill, 120] }
  - { role: main,   height: fill }
"""
HOME = """\
page: Home
layout: icon-header
visuals:
  - { type: image, id: logo, image: logo, region: header }
  - { type: header, id: title, title: Home }
  - { type: button, id: go, icon: arrow, text: Detail, page: Detail, region: header }
  - { type: shape, id: band, region: main }
"""
DETAIL = """\
page: Detail
layout: icon-header
visuals:
  - { type: image, id: logo, image: logo, region: header }
  - { type: header, id: title, title: Detail }
  - { type: button, id: back, text: Home, page: Home, region: header }
  - { type: shape, id: band, region: main }
"""


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "proj"
    shutil.copytree(fixture_report("02-card-and-chart").parent, p)
    (p / "specs").mkdir()
    (p / "specs" / "home.yaml").write_text(HOME)
    (p / "specs" / "detail.yaml").write_text(DETAIL)
    (p / "layouts").mkdir()
    (p / "layouts" / "icon-header.yaml").write_text(LAYOUT)
    (p / "images").mkdir()
    (p / "images" / "logo.svg").write_bytes(SVG)
    (p / "images" / "arrow.png").write_bytes(b"\x89PNG\r\n\x1a\n-not-a-real-png-")
    return p


def _flags(proj):
    return ["--guidelines", str(GUIDE),
            "--set", (f"layouts.search_path=[{json.dumps(str(proj / 'layouts'))}, "
                      f"{json.dumps(str(ROOT / 'guidelines' / 'layouts'))}]"),
            "--set", f"images.search_path=[{json.dumps(str(proj / 'images'))}]"]


def _apply(proj, capsys, *specs, extra=()):
    capsys.readouterr()
    paths = [str(proj / "specs" / s) for s in specs] or [str(proj / "specs")]
    code = main(["apply", *paths, "--report", str(proj), *_flags(proj), *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def _visuals(proj, page_name):
    report = read_report(proj / "Fixture.Report")
    [page] = [p for p in report.pages if p.display_name == page_name]
    return report, page, {v.spec_id: v for v in page.visuals}


def _report_json(proj):
    return jsonfmt.load(proj / "Fixture.Report" / "definition" / "report.json")


def test_apply_writes_the_shapes_probe_59_recorded_and_a_rerun_is_a_no_op(proj, capsys):
    code, out = _apply(proj, capsys)
    assert code == 0, out
    _, home, v = _visuals(proj, "Home")
    _, detail, _ = _visuals(proj, "Detail")
    logo, arrow = images.stored_name("logo", ".svg"), images.stored_name("arrow", ".png")
    stored = proj / "Fixture.Report" / "StaticResources" / "RegisteredResources"
    assert (stored / logo).read_bytes() == SVG  # byte for byte, as Desktop stores it
    assert (stored / arrow).read_bytes() == (proj / "images" / "arrow.png").read_bytes()
    items = resources.items(_report_json(proj))
    assert items[logo] == {"name": logo, "path": logo, "type": "Image"} and arrow in items

    image = v["logo"].source.data
    assert "howCreated" not in image and image["visual"]["drillFilterOtherVisuals"] is True
    src = image["visual"]["objects"]["image"][0]["properties"]["sourceFile"]["image"]
    assert src["name"]["expr"]["Literal"]["Value"] == "'logo.svg'"
    assert src["url"]["expr"]["ResourcePackageItem"] == {
        "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": logo}

    button = v["go"].source.data
    assert list(button)[-2:] == ["annotations", "howCreated"]  # the schema's order, Desktop's
    assert button["howCreated"] == "InsertVisualButton"
    icon = button["visual"]["objects"]["icon"]
    assert len(icon) == 1 and icon[0]["selector"] == {"id": "default"}
    assert list(icon[0]["properties"]) == ["shapeType", "image"]  # Desktop's order
    assert icon[0]["properties"]["shapeType"]["expr"]["Literal"]["Value"] == "'custom'"
    text = button["visual"]["objects"]["text"]
    assert text == [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}},
                    {"properties": {"text": {"expr": {"Literal": {"Value": "'Detail'"}}}},
                     "selector": {"id": "default"}}]
    link = button["visual"]["visualContainerObjects"]["visualLink"][0]["properties"]
    # the page this run built after it: the link names its folder, as Desktop's does
    assert link["navigationSection"]["expr"]["Literal"]["Value"] == f"'{detail.name}'"
    assert list(button["visual"]) == ["visualType", "objects", "visualContainerObjects",
                                      "drillFilterOtherVisuals"]

    _, _, d = _visuals(proj, "Detail")
    blank = d["back"].source.data["visual"]["objects"]["icon"]  # no icon: Desktop's blank button
    assert blank == [{"properties": {"shapeType": {"expr": {"Literal": {"Value": "'blank'"}}}},
                      "selector": {"id": "default"}}]
    back = d["back"].source.data["visual"]["visualContainerObjects"]["visualLink"][0]["properties"]
    assert back["navigationSection"]["expr"]["Literal"]["Value"] == f"'{home.name}'"

    shape = v["band"].source.data
    assert shape["howCreated"] == "InsertVisualButton"
    assert shape["visual"]["objects"] == {
        "shape": [{"properties": {"tileShape": {"expr": {"Literal": {"Value": "'rectangle'"}}}}}],
        "rotation": [{"properties": {"shapeAngle": {"expr": {"Literal": {"Value": "0L"}}}}}]}

    # the icon cell is 48px and the title takes the rest, as the layout's widths say
    assert (v["logo"].rect.width, v["title"].rect.x) == (48, 80)
    code, out = _apply(proj, capsys, extra=("--dry-run",))
    assert code == 0 and out.count("No changes.") == 2, out
    capsys.readouterr()
    assert main(["check", "--report", str(proj), *_flags(proj)]) in (0, 1)
    found = capsys.readouterr().out
    assert not any(name in found for name in {x.name for p in (home, detail) for x in p.visuals})


def test_two_visuals_share_one_stored_copy_and_an_edited_image_rewrites_it(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    stored = proj / "Fixture.Report" / "StaticResources" / "RegisteredResources"
    assert sorted(p.name for p in stored.iterdir() if p.suffix in (".svg", ".png")) == sorted(
        [images.stored_name("logo", ".svg"), images.stored_name("arrow", ".png")])
    (proj / "images" / "logo.svg").write_bytes(SVG.replace(b'r="3"', b'r="2"'))
    code, out = _apply(proj, capsys, "home.yaml")
    assert code == 0 and f"M StaticResources/RegisteredResources/{images.stored_name('logo', '.svg')}" in out
    assert "report.json" not in out  # the item is already there
    assert (stored / images.stored_name("logo", ".svg")).read_bytes().endswith(b'r="2"/></svg>')


def test_a_changed_text_or_link_is_rewritten_in_place_keeping_the_rest(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    (proj / "specs" / "home.yaml").write_text(HOME.replace("text: Detail, page: Detail", "text: Back, page: Home"))
    code, out = _apply(proj, capsys)
    assert code == 0 and "text 'Back', goes to page 'Home'" in out, out
    _, home, v = _visuals(proj, "Home")
    vis = v["go"].source.data["visual"]
    assert [e["properties"] for e in vis["objects"]["text"]][1]["text"]["expr"]["Literal"]["Value"] == "'Back'"
    assert len(vis["objects"]["text"]) == 2 and len(vis["visualContainerObjects"]["visualLink"]) == 1
    link = vis["visualContainerObjects"]["visualLink"][0]["properties"]["navigationSection"]
    assert link["expr"]["Literal"]["Value"] == f"'{home.name}'"


def test_a_link_follows_a_renamed_page_by_its_spec(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    _, detail, _ = _visuals(proj, "Detail")
    (proj / "specs" / "detail.yaml").write_text(DETAIL.replace("page: Detail", "page: Details", 1))
    (proj / "specs" / "home.yaml").write_text(HOME.replace("page: Detail,", "page: Details,"))
    code, out = _apply(proj, capsys)
    assert code == 0, out
    _, _, v = _visuals(proj, "Home")
    link = v["go"].source.data["visual"]["visualContainerObjects"]["visualLink"][0]["properties"]
    assert link["navigationSection"]["expr"]["Literal"]["Value"] == f"'{detail.name}'"


def test_the_theme_and_the_images_keep_each_other_in_registered_resources(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    assert main(["apply", "--theme", "--report", str(proj), *_flags(proj)]) == 0
    names = list(resources.items(_report_json(proj)))
    assert names == sorted(names, key=str.casefold) and "blueprint-theme.json" in names
    assert {images.stored_name("logo", ".svg"), images.stored_name("arrow", ".png")} <= set(names)
    (proj / "images" / "logo.svg").unlink()
    (proj / "images" / "logo.png").write_bytes(b"\x89PNG-other")  # a new image after the theme
    assert _apply(proj, capsys)[0] == 0
    names = set(resources.items(_report_json(proj)))
    assert {"blueprint-theme.json", images.stored_name("logo", ".png")} <= names


@pytest.mark.parametrize("visual, match", [
    ("{type: image, region: header}", "a image needs one: the name of an image"),
    ("{type: image, image: logo.svg, region: header}", "its file name without .svg or .png"),
    ("{type: image, image: logo, icon: logo, region: header}", "a image has no icon; a image takes image:"),
    ("{type: card, slots: {value: '[Total Amount]'}, page: Detail}", "a card can't link to a page"),
    ("{type: header, title: T, text: T}", "a header's text is its title"),
    ("{type: shape, text: T, region: main}", "a shape has no text"),
    ("{type: shape}", "a shape has no region of its own; say where it goes with region:"),
    ("{type: image, image: nope, region: header}", "no nope.svg or nope.png in images.search_path"),
    ("{type: button, page: Nowhere, region: header}", "no page 'Nowhere' in the report"),
])
def test_what_an_element_spec_refuses(proj, capsys, visual, match):
    (proj / "specs" / "detail.yaml").unlink()
    (proj / "specs" / "home.yaml").write_text(f"page: Home\nlayout: icon-header\nvisuals:\n  - {visual}\n")
    code, out = _apply(proj, capsys)
    assert code != 0 and match in out, out


def test_an_image_in_both_formats_is_refused(proj, capsys):
    (proj / "images" / "logo.png").write_bytes(b"\x89PNG")
    code, out = _apply(proj, capsys)
    assert code != 0 and "holds both logo.svg and logo.png; keep one" in out


def test_describe_lists_the_images_and_what_each_element_takes(proj, capsys):
    capsys.readouterr()
    assert main(["describe", *_flags(proj), "--json", "--section", "guidelines", "--section", "types"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["guidelines"]["images"] == ["arrow", "logo"]
    assert out["types"]["image"]["takes"] == ["image (required)", "page"]
    assert out["types"]["button"]["takes"] == ["icon", "text", "page"]
    assert out["types"]["image"]["region"] is None and "takes" not in out["types"]["card"]


def test_a_missing_images_folder_offers_none_and_is_named_when_an_image_is_asked_for(tmp_path):
    assert images.available((tmp_path / "nope",)) == []
    with pytest.raises(images.ImageError, match="it holds no images"):
        images.find("logo", (tmp_path / "nope",))
    with pytest.raises(images.ImageError, match="set no images.search_path"):
        images.find("logo", ())


def test_a_draft_leaves_elements_out_by_name(proj, capsys):
    assert _apply(proj, capsys)[0] == 0
    # draft() itself takes any page (`bp new spec --from-page` refuses a spec-built one)
    report = read_report(proj / "Fixture.Report")
    from blueprint.pbir import semantic
    from blueprint.pbir.draft import draft
    from blueprint.slots import contracts
    [home] = [p for p in report.pages if p.display_name == "Home"]
    pbir = report.source.documents[Path("definition.pbir")].data
    d = draft(home, contracts(), semantic.load(semantic.model_dir_for(report.root, pbir)))
    kinds = {line.split(" ")[0] for line in d.left_out}
    assert {"image", "button", "shape"} <= kinds
    assert all("left out; add it to the spec by hand" in line for line in d.left_out
               if line.split(" ")[0] in ("image", "button", "shape"))
