"""Build the acceptance probe for images, buttons and shapes: every element written by `bp apply`
(probe 60).

Usage:
    python scripts/probe_accept_elements.py build <dest folder> <data cache .abf>
    python scripts/probe_accept_elements.py reapply <dest folder>   # after step 01, Desktop open

Ran 2026-12-13; evidence `docs/probes/60-accept-elements.diff`, results in
`blueprint/pbir/schema.md` ("Images, buttons and shapes accepted, probe 60"). The predictions
below are as written before it was opened; all of them held (P4's re-apply also rewrote
Blueprint's manifest, as every apply does).

Why: probe 59 showed what Desktop writes when a user inserts an image, a button and a rectangle
(`schema.md`, "Images, buttons and shapes, probe 59"), and the `image`, `button` and `shape`
contracts write those shapes. This is the **acceptance half**: `bp apply` builds every element,
stores the images itself, links pages by folder name, and later rewrites an image and a
button's text over Desktop's save. Three things here no probe has shown: a stored image named by
Blueprint (`logo<digits>.svg`, derived, not Desktop's), **one** stored file referenced by two
visuals (Desktop copied a repeated file again, probe 59), and a stored file rewritten in place.

The guidelines are `guidelines/example.yaml` plus the report's own `.blueprint.yaml`, which adds
the probe's `layouts/` (layout `icon-header`: a header row `[48, fill, 160]`, then a main row of
two columns) and `images/` (`logo.svg`, a teal square with a white bar; `mark.png`, 32x32 orange;
`arrow.svg`, a white arrow on teal). All content is invented.

Page **Home**: `logo` (image, header#1, 48x64), the title "Elements written by bp apply"
(header#2), button `to-detail` (header#3: icon `arrow`, text "Detail", goes to Detail), shape
`band` (main#1, a rectangle) and card `total` (main#2).
Page **Detail**: `mark` (image, header#1, the PNG, goes to Home), the title "Detail" (header#2),
button `back` (header#3, no icon: Desktop's blank button, text "Home", goes to Home), table
`rows` (main#1) and image `logo-again` (main#2, `image: logo`), so `logo` is one stored file used
by two visuals on two pages.

Steps: 01 refresh, check, click the links (Ctrl+click in Desktop), save. Then, Desktop open,
`reapply` recolours `logo.svg` (teal -> purple) and changes Home's button text to "Details",
re-applies, and Claude reloads Desktop; 02 is the check and save of that.

PREDICTIONS (written before the probe is opened):

 P1  Step 01: every element draws in its region: on Home the teal logo in the 48x64 cell, the
     title beside it, a button with the arrow icon and the text "Detail" at the right, a
     rectangle in main#1 and the card in main#2; on Detail the orange mark, the title, a blank
     button reading "Home", the table and the teal logo again in main#2.
 P2  Step 01's save keeps every file Blueprint wrote byte for byte: each element's visual.json
     (at most `$schema` versions change), `report.json`'s `RegisteredResources` items, and the
     three stored images. Desktop does **not** copy `logo` a second time for its second visual,
     and renames no stored file.
 P3  Ctrl+click: Home's button opens Detail; Detail's mark image and Detail's button open Home.
 P4  `reapply` writes exactly two files: the stored `logo<digits>.svg` (new bytes) and Home's
     button visual.json (text "Details"). After the reload Desktop draws the purple logo in both
     places and the new text. (If the old logo still draws after a reload, Desktop caches stored
     images until the report is reopened: then reopen once and note it.)
 P5  Step 02's save keeps those bytes, and a re-apply after it changes nothing.
 P6  `bp check` reports no finding on Home or Detail at any step, and no `format` problem in any
     visual.json.
"""

import shutil
import struct
import sys
import zlib
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "60"
GUIDE = ROOT / "guidelines" / "example.yaml"

LAYOUT = """\
name: icon-header
rows:
  - { role: header, height: 64, columns: [48, fill, 160] }
  - { role: main,   height: fill, columns: 2 }
"""
OVERRIDE = """\
# probe 60: the probe's own layout and images, beside the example guidelines
layouts:
  search_path: ["../layouts"]
images:
  search_path: ["../images"]
"""


def logo(fill: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 64" width="48" height="64">'
            f'<rect width="48" height="64" fill="{fill}"/><rect x="10" y="28" width="28" height="8" '
            f'fill="#FFFFFF"/></svg>\n')


ARROW = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
         '<rect width="24" height="24" fill="#1A7F86"/><path d="M5 12h13M12 6l6 6-6 6" fill="none" '
         'stroke="#FFFFFF" stroke-width="2"/></svg>\n')


def png(size: int = 32, rgb: tuple[int, int, int] = (0xE6, 0x6C, 0x37)) -> bytes:
    """A solid ``size`` x ``size`` RGB PNG, from the standard library."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\x00" + bytes(rgb) * size
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * size)) + chunk(b"IEND", b""))


def home(text: str) -> str:
    return f"""\
page: Home
layout: icon-header
visuals:
  - {{type: image, id: logo, image: logo, region: header}}
  - {{type: header, title: "Elements written by bp apply"}}
  - {{type: button, id: to-detail, icon: arrow, text: {text}, page: Detail, region: header}}
  - {{type: shape, id: band, region: main}}
  - {{type: card, id: total, title: "Total", slots: {{value: "[Total Amount]"}}}}
"""


DETAIL = """\
page: Detail
layout: icon-header
visuals:
  - {type: image, id: mark, image: mark, page: Home, region: header}
  - {type: header, title: "Detail"}
  - {type: button, id: back, text: Home, page: Home, region: header}
  - {type: table, id: rows, title: "Rows", slots: {columns: ["Sales[Country]", "[Total Amount]"]}}
  - {type: image, id: logo-again, image: logo, region: main}
"""

STEPS = f"""\
# Probe {PROBE}: images, buttons and shapes written entirely by bp apply

Blueprint built two pages, **Home** and **Detail**, with images, buttons and a rectangle.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-accept-elements
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). On **Home** check: a teal logo top left, the title beside it, a button with an arrow icon and the text **Detail** top right, a rectangle below left, the card below right. **Ctrl+click** the button: it should open **Detail**. On **Detail** check: an orange square top left, the title, a plain button reading **Home**, a table, and the teal logo again bottom right. **Ctrl+click** the orange square (should open Home), go back, **Ctrl+click** the Home button (should open Home). **Ctrl+S**. | `bash snap.sh "01 refresh, click the links and save"` |

Then tell Claude "step 1 done" and leave Desktop open. Claude recolours the logo (teal to
purple), changes Home's button text to **Details**, re-applies and reloads Desktop. Then check
that the logo is purple on both pages and the button reads **Details**, and press **Ctrl+S**:

`bash snap.sh "02 check the re-applied elements and save"`

Tell Claude anything that differed: a missing or stale image, a link that didn't go where it said.
"""


def _apply(dest: Path) -> None:
    if bp(["apply", str(dest / "specs"), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)


def build(dest: Path, cache: Path) -> None:
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    (dest / "layouts").mkdir()
    (dest / "layouts" / "icon-header.yaml").write_text(LAYOUT, encoding="utf-8")
    (dest / "images").mkdir()
    (dest / "images" / "logo.svg").write_bytes(logo("#1A7F86").encode())
    (dest / "images" / "arrow.svg").write_bytes(ARROW.encode())
    (dest / "images" / "mark.png").write_bytes(png())
    (dest / "Fixture.Report" / ".blueprint.yaml").write_text(OVERRIDE, encoding="utf-8")
    (dest / "specs").mkdir()
    (dest / "specs" / "home.yaml").write_text(home("Detail"), encoding="utf-8")
    (dest / "specs" / "detail.yaml").write_text(DETAIL, encoding="utf-8")
    _apply(dest)
    if bp(["check", "--report", str(dest), "--guidelines", str(GUIDE)]) == 2:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (Home, Detail) with images, buttons, a shape")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")


def reapply(dest: Path) -> None:
    (dest / "images" / "logo.svg").write_bytes(logo("#6B007B").encode())
    (dest / "specs" / "home.yaml").write_text(home("Details"), encoding="utf-8")
    _apply(dest)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: logo recoloured, button text changed, re-applied")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "reapply":
        reapply(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
