"""Build the Desktop probe for images, buttons and shapes made by hand (probe 59).

Usage:
    python scripts/probe_elements.py <dest folder> <data cache .abf>

Ran 2026-12-13; evidence `docs/probes/59-elements.diff`, results in `blueprint/pbir/schema.md`
("Images, buttons and shapes, probe 59"). The predictions below are as written before it was
opened: P1 failed on the image's shape (`objects.image[].sourceFile.image`, not the samples'
`general.imageUrl`) and P4 in part (a blank button writes `icon.shapeType 'blank'` and
`howCreated`); the rest held. The elements landed on the fixture's Overview page.

Why: a header or footer with an icon, a button that goes to a page, a background shape: none of
it can be built yet. The survey (2026-12-13, three samples, 78 visuals) found 3 `image` visuals
and nothing else of the kind (0 shapes, 0 buttons, 0 navigators). Each image has one property,
`objects.general[0].properties.imageUrl`, an `expr.ResourcePackageItem` naming a PNG in the
report's `RegisteredResources` package (`report.json` `resourcePackages`, the package the custom
theme lives in, probe 03). So Desktop has to show what inserting each element writes before a
spec can ask for one.

This is the **by-hand half**: `bp apply` builds two pages, **Elements** (a header and a card)
and **Second** (a header, the button's destination), and the user inserts every element in
Desktop. The probe folder holds two invented icons to insert: `icon.png` (32x32, one teal square)
and `icon.svg` (a teal circle), both written by this script.

PREDICTIONS (written before the probe is opened):

 P1  Step 02 (Insert -> Image, icon.png) copies the file into
     `StaticResources/RegisteredResources/` under a new name (the base name plus generated digits,
     as the theme file got in probe 03: `icon<digits>.png`), byte for byte, and adds an item
     `{name, path, type: "Image"}` to the `RegisteredResources` package in `report.json`
     (creating the package, since the fixture has none). The visual is `visualType: "image"` with
     `objects.general[0].properties.imageUrl.expr.ResourcePackageItem` =
     `{PackageName: "RegisteredResources", PackageType: 1, ItemName: <the file's name>}`, the
     samples' shape, and a `position` where Desktop dropped it.
 P2  Step 03 (the same with icon.svg) is the same with an `.svg` file, kept byte for byte, item
     `type: "Image"`: Desktop stores an SVG like a PNG.
 P3  Step 04 (Insert -> Image, icon.png again) adds a **second** file and item: Desktop doesn't
     reuse the first. (Least sure: it may reuse a file whose bytes match.)
 P4  Step 05 (Insert -> Buttons -> Blank) adds `visualType: "actionButton"` with no `objects`, or
     only Desktop's defaults (least sure which).
 P5  Step 06 (that button: icon Custom with icon.svg, text "Go", action Page navigation to
     Second) writes the icon under `objects.icon` (a `shapeType` and an image reference in the
     same `ResourcePackageItem` shape, adding a resource file as in P1), the text under
     `objects.text` as a literal `'Go'`, and the action under `visualContainerObjects.visualLink`:
     `show` true, `type` 'PageNavigation', and `navigationSection` = the Second page's **folder
     name** (not its display name). Least sure where the icon's image goes.
 P6  Step 07 (Insert -> Shapes -> Rectangle) adds `visualType: "shape"` with
     `objects.shape[0].properties.tileShape` = `'rectangle'` (least sure of every name here).
 P7  Step 08 (the PNG image from step 02: Action on, Page navigation to Second) writes the same
     `visualContainerObjects.visualLink` as P5 on the image.
 P8  No step changes a Blueprint visual or page beyond `$schema` versions, and `bp check` finds
     no `format` problem in any new `visual.json` (report.json keeps probe 54's 3.4.0 warning).

Not probed here: a shape's or button's fill and outline colours, button states (hover, press),
bookmark actions, an image's scaling, and anything Blueprint writes (the acceptance half).

All content is invented.
"""

import shutil
import struct
import sys
import zlib
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "59"
GUIDE = ROOT / "guidelines" / "example.yaml"

SPECS = {
    "elements.yaml": "page: Elements\nlayout: two-up\nvisuals:\n"
    "  - {type: header, title: \"Elements made by hand\"}\n"
    "  - {type: card, id: e-card, title: \"A card\", slots: {value: \"[Total Amount]\"}}\n"
    "  - {type: column, id: e-chart, title: \"A chart\", slots: {category: \"Sales[Country]\", "
    "value: \"[Total Amount]\"}}\n",
    "second.yaml": "page: Second\nlayout: one-up\nvisuals:\n"
    "  - {type: header, title: \"The button's destination\"}\n"
    "  - {type: table, id: s-table, title: \"A table\", slots: {columns: [\"Sales[Country]\", "
    "\"[Total Amount]\"]}}\n",
}

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">'
       '<circle cx="16" cy="16" r="14" fill="#1A7F86"/></svg>\n')


def png(size: int = 32, rgb: tuple[int, int, int] = (0x1A, 0x7F, 0x86)) -> bytes:
    """A square PNG of one colour, written with the standard library."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\x00" + bytes(rgb) * size
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * size)) + chunk(b"IEND", b""))


STEPS = f"""\
# Probe {PROBE}: images, buttons and shapes made by hand

Blueprint built two pages, **Elements** and **Second**. You insert every element on
**Elements**. The two icons to insert are in this folder: `icon.png` (a teal square) and
`icon.svg` (a teal circle): `C:\\Users\\<user>\\blueprint-probes\\{PROBE}-elements\\`.

Put each new element somewhere empty (anywhere is fine; don't move the charts). Open
`Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-elements
bash snap.sh "<step>"
```

| # | In Power BI Desktop, on page **Elements** | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit both pages. **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | **Insert -> Image**, choose `icon.png`. **Ctrl+S**. | `bash snap.sh "02 insert icon.png"` |
| 3 | **Insert -> Image**, choose `icon.svg`. **Ctrl+S**. | `bash snap.sh "03 insert icon.svg"` |
| 4 | **Insert -> Image**, choose `icon.png` again. **Ctrl+S**. | `bash snap.sh "04 insert icon.png again"` |
| 5 | **Insert -> Buttons -> Blank**. **Ctrl+S**. | `bash snap.sh "05 insert a blank button"` |
| 6 | Select that button. In **Format button**: **Icon** -> Icon type **Custom**, image `icon.svg`; **Text** on, text **Go**; **Action** on, Type **Page navigation**, Destination **Second**. **Ctrl+S**. | `bash snap.sh "06 button: svg icon, text Go, go to Second"` |
| 7 | **Insert -> Shapes -> Rectangle**. **Ctrl+S**. | `bash snap.sh "07 insert a rectangle"` |
| 8 | Select the **first** image (the teal square from step 2). In **Format image**: **Action** on, Type **Page navigation**, Destination **Second**. **Ctrl+S**. | `bash snap.sh "08 image goes to Second"` |

Then tell Claude "probe {PROBE} done", with anything that differed: a menu that wasn't there, an
icon that didn't show (the SVG especially), what the button looked like after step 6.

What it settles: how an image is stored (file, resource item, reference), whether SVG is stored
like PNG, whether a repeated file is reused, and what a button's icon, text and page action and a
rectangle shape write.
"""


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, cache = Path(sys.argv[1]), Path(sys.argv[2])
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    (dest / "icon.png").write_bytes(png())
    (dest / "icon.svg").write_bytes(SVG.encode())
    specs = dest / "specs"
    specs.mkdir()
    for name, body in SPECS.items():
        (specs / name).write_text(body, encoding="utf-8")
    if bp(["apply", str(specs), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (Elements, Second) and the two icons")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
