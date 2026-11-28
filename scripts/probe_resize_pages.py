"""Build the Desktop probe for `bp apply --resize-pages`: does Desktop take an existing page whose
size Blueprint changed (probe 53)?

Usage:
    python scripts/probe_resize_pages.py <dest folder> <cache.abf>
    # then, with the report open in Desktop:
    python scripts/probe_resize_pages.py --resize <dest folder>

Ran 2026-11-28: R1-R4 held (results in `blueprint/pbir/schema.md`, "Resizing a page Blueprint
built"; evidence `docs/probes/53-resize-pages.diff`).

Probe 52 showed Desktop keeps a page size Blueprint chose when it **creates** the page. This one
is the other write: **changing** an existing page's `width`/`height`, which is what
`--resize-pages` does after a client changes the guidelines' canvas. The pages are built at
1280x720 first and opened in Desktop. Then, with the report still open, Blueprint resizes one
page up and one down and re-places its own visuals. Desktop reloads the change through the
bridge, and the user saves.

  Page     Built at   Resized to   Layout
  Grow     1280x720   1920x1080    dashboard-6
  Shrink   1280x720   960x720      kpi-row-plus-detail (KPIs 288px -> 208px wide)

Guidelines: `guidelines/example.yaml` (grid 8, margin 16, gutter 16) with `--set canvas.*`.
Nothing is patched by hand.

PREDICTIONS (written before the probe is opened):

 R1  After the resize, the bridge `reload` (Desktop's "apply external changes") shows Grow at
     1920x1080 and Shrink at 960x720. Format -> Canvas settings shows Type 16:9 for Grow and
     4:3 for Shrink (both presets), not Custom.
 R2  Every visual draws where Blueprint put it on the new canvas, matching probe 52's pages built
     at those sizes: Grow's columns 608px wide, Shrink's KPIs 208px wide, each KPI still showing
     its goal line. Desktop doesn't scale or move anything itself.
 R3  Ctrl+S keeps both `page.json` files exactly as Blueprint wrote them (the new `width`/`height`
     and nothing else changed) and every `visual.json` position byte for byte. At most Desktop
     rewrites `pages.json` `activePageName` and touches `report.json` the way probe 52's save did.
 R4  Re-running `bp apply` on the saved report at the new canvases says "No changes", with or
     without `--resize-pages`. `bp check` at each canvas finds nothing on that page's visuals.

All content is fixture 02's invented data.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "guidelines" / "example.yaml"

KPI = ("  - {type: kpi, title: %s, slots: {value: '[Total Amount]', trend: 'Sales[Country]', "
       "target: '[Total Amount]'}}\n")
CARD = "  - {type: card, region: kpi-row, title: %s, slots: {value: '[Total Amount]'}}\n"
COLUMN = ("  - {type: column, title: %s, "
          "slots: {category: 'Sales[Country]', value: '[Total Amount]'}}\n")
TABLE = ("  - {type: table, title: Amount by Country, "
         "slots: {columns: ['Sales[Country]', '[Total Amount]']}}\n")

SPECS = {
    "grow.yaml": ("page: Grow\nlayout: dashboard-6\nvisuals:\n  - {type: header, title: Grow}\n"
                  + KPI % "KPI one" + KPI % "KPI two" + CARD % "Card one"
                  + COLUMN % "First chart" + TABLE + COLUMN % "Second chart"),
    "shrink.yaml": ("page: Shrink\nlayout: kpi-row-plus-detail\nvisuals:\n"
                    "  - {type: header, title: Shrink}\n"
                    + KPI % "KPI one" + KPI % "KPI two" + CARD % "Card one" + CARD % "Card two"
                    + TABLE),
}
RESIZE = {"grow.yaml": (1920, 1080), "shrink.yaml": (960, 720)}

STEPS = """\
# Probe 53: resizing pages Blueprint built

Blueprint built two pages at 1280x720, **Grow** and **Shrink**. Claude opens the report and
captures them, then, with the report still open, resizes Grow to 1920x1080 and Shrink to 960x720
and reloads Desktop through the bridge. You only:

1. When Claude says the resize is loaded, open **Format -> Canvas settings** on **Grow** and on
   **Shrink**, and tell Claude the Type and size of each.
2. Look at **Shrink**: does each KPI show its goal line? Don't move or resize anything.
3. **Ctrl+S**.

Tell Claude when it is saved.
"""


def build(dest: Path, cache: Path) -> None:
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    folder = dest / "specs"
    folder.mkdir()
    for name, body in SPECS.items():
        (folder / name).write_text(body, encoding="utf-8")
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ at 1280x720")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")


def resize(dest: Path) -> None:
    for name, (width, height) in RESIZE.items():
        if bp(["apply", str(dest / "specs" / name), "--report", str(dest), "--guidelines", str(GUIDE),
               "--set", f"canvas.width={width}", "--set", f"canvas.height={height}",
               "--resize-pages"]) != 0:
            sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: --resize-pages Grow to 1920x1080, Shrink to 960x720")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--resize":
        resize(Path(sys.argv[2]))
    elif len(sys.argv) == 3:
        build(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
