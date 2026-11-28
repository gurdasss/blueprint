"""Build the Desktop probe for rows layouts on other canvases: does Desktop keep, and draw
cleanly, what `bp apply` builds when the guidelines' canvas changes (probe 52)?

Usage:
    python scripts/probe_canvas_sizes.py <dest folder> <cache.abf>

Ran 2026-11-28 (results in `blueprint/pbir/schema.md`, "Page sizes Blueprint chose"; evidence
`docs/probes/52-canvas-sizes.diff`). S1-S5 held, with S3's font-shrink claim not observable.

Rows layouts take their pixels from the guidelines (`layouts.resolve`). At 1280x720 they rebuild
the six hand-calculated layouts pixel for pixel, which every probe since 05 has covered. This probe
covers the new part: **other canvases**, with nothing in a layout file edited. The PBIR shape isn't
new (a page's `width`/`height` and a visual's `position` are verified since probe 04), so the
claims under test are these: Desktop keeps a page size it didn't choose (including one the grid
doesn't divide), and the regions Blueprint works out are big enough for what they hold, in
particular a KPI in a narrow column, which nobody has measured. The KPI row minimum (160px tall)
was measured on 1248px of width only (bridge, 2026-11-10).

Base: fixture 02. Guidelines: `guidelines/example.yaml` with `--set canvas.width/height` per page
(grid 8, margin 16, gutter 16). Six pages, each built entirely by `bp apply`, nothing patched:

  Page          Canvas      Layout               KPI row columns       Note
  Wide KPIs     1920x1080   kpi-row-plus-detail  4 x 448 (32px gaps)
  Wide Six      1920x1080   dashboard-6          3 x 608 (32px gaps)
  Odd KPIs      1366x768    kpi-row-plus-detail  4 x 320 (16px gaps)  right margin 22 (1366 isn't /8)
  Odd Six       1366x768    dashboard-6          3 x 432 (16px gaps)  right margin 22
  Narrow KPIs   960x720     kpi-row-plus-detail  4 x 208 (32px gaps)  the narrowest KPI yet
  Narrow Six    960x720     dashboard-6          3 x 288 (32px gaps)

Each KPI row holds two KPI visuals (value, trend, goal = the same measure, so +0%) and, where
there is room, titled cards (`region: kpi-row`). Main regions hold a column chart and a table.

PREDICTIONS (written before the probe is opened):

 S1  Desktop opens the report with no error. Each page is the size Blueprint wrote: Format ->
     Canvas settings shows 1920x1080 on the Wide pages, a Custom 1366x768 on the Odd pages and
     960x720 (4:3) on the Narrow pages. Every visual sits where `bp apply` placed it.
 S2  At 1920 and 1366 wide, every KPI visual draws its value, its goal line ("Goal: ... (+0%)")
     and its trend, and every titled card draws its title and label, with nothing clipped:
     448px and 320px are well above what a KPI needs.
 S3  At 960 wide (kpi-row-plus-detail, 208px per KPI), the KPI still draws its value and goal
     line at 160px tall. Desktop shrinks the value's font to fit (auto-size) rather than clip it.
     This is the prediction most likely to fail: if the goal text is truncated, the KPI row needs
     a width floor as well as a height floor (a `cramped` rule on width), not a layout change.
 S4  Ctrl+S keeps every `page.json` `width`/`height` (1366 and 768 included) and every visual's
     `position` byte for byte. At most Desktop bumps a `$schema` 2.13.0 -> 2.14.0, adds its usual
     `filterConfig`, and rewrites `pages.json` `activePageName`. It doesn't "snap" 1366 to a
     preset size.
 S5  Re-running `bp apply` on the saved report, each spec with its own `--set`, says
     "No changes". `bp check` per canvas finds no `grid`, `margin`, `gutter`, `bounds` or
     `overlap` findings on that canvas's pages (each page is `page-size` only against the
     others' canvas).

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
COLUMN = ("  - {type: column, title: Amount by Country, "
          "slots: {category: 'Sales[Country]', value: '[Total Amount]'}}\n")
TABLE = ("  - {type: table, title: Amount by Country, "
         "slots: {columns: ['Sales[Country]', '[Total Amount]']}}\n")

CANVASES = {"wide": (1920, 1080), "odd": (1366, 768), "narrow": (960, 720)}


def spec(page: str, layout: str, kpi_row: str, main: str) -> str:
    return (f"page: {page}\nlayout: {layout}\nvisuals:\n  - {{type: header, title: {page}}}\n"
            + kpi_row + main)


def specs(prefix: str) -> dict[str, str]:
    title = prefix.capitalize()
    return {
        f"{prefix}-kpis.yaml": spec(f"{title} KPIs", "kpi-row-plus-detail",
                                    KPI % "KPI one" + KPI % "KPI two" + CARD % "Card one"
                                    + CARD % "Card two", TABLE),
        f"{prefix}-six.yaml": spec(f"{title} Six", "dashboard-6",
                                   KPI % "KPI one" + KPI % "KPI two" + CARD % "Card one",
                                   COLUMN + TABLE + COLUMN.replace("Amount by Country", "Second chart")),
    }


STEPS = """\
# Probe 52: rows layouts on other canvases

Blueprint built six pages, two per canvas (1920x1080, 1366x768, 960x720), from the same layout
files with only the guidelines' canvas changed. Claude opens the report through the bridge and
captures each page. You only:

1. When Desktop shows the report, click **Refresh now** if it asks.
2. Open **Narrow KPIs**. Look at the four KPI-row visuals (208px wide): does each KPI show its
   goal line ("Goal: ..."), and does each card show its label? Tell Claude what is cut off, if
   anything. Don't move or resize anything.
3. On **Odd KPIs**, open **Format -> Canvas settings** and tell Claude the Type and the size.
4. **Ctrl+S**.

Tell Claude when it is saved.
"""

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, cache = Path(sys.argv[1]), Path(sys.argv[2])
    if not cache.is_file():
        sys.exit(f"no data cache at {cache}")
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)

    folder = dest / "specs"
    folder.mkdir()
    for prefix, (width, height) in CANVASES.items():
        for name, body in specs(prefix).items():
            (folder / name).write_text(body, encoding="utf-8")
            size = ["--set", f"canvas.width={width}", "--set", f"canvas.height={height}"]
            if bp(["apply", str(folder / name), "--report", str(dest), "--guidelines", str(GUIDE),
                   *size]) != 0:
                sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m",
        "blueprint: apply specs/ at 1920x1080, 1366x768 and 960x720 (rows layouts, --set canvas)")

    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
