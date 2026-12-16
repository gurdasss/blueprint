"""Build the Desktop probe for tooltips made by hand (probe 61).

Usage:
    python scripts/probe_tooltips.py <dest folder> <data cache .abf>

Ran 2026-12-16; evidence `docs/probes/61-tooltips.diff`, results in `blueprint/pbir/schema.md`
("Tooltips, probe 61"). The predictions below are as written before it was opened: P3 failed (a
text column gets Min, labelled "First Region"), P4 in part (the Tooltip canvas is 400x300, and
no `pageBinding` until fields are added), P6 on the shape (a `Drillthrough` page filter plus a
`pageBinding` parameter bound to it, no `acceptsFilterContext`), P8 in part (only `section` is
written) and P9 (Auto writes nothing); the rest held.

Why: "tooltip" is two features in PBIR, and neither can be built yet. (1) The **Tooltips well**:
extra fields a chart shows on hover, a `queryState` role. (2) **Report-page tooltips**: a small
page marked for use as a tooltip, which a chart shows on hover in place of the default one. The
vendored schemas have room for both: page.json has a `type` enum (`Drillthrough`, `Tooltip`), a
`pageBinding` whose own `type` enum has `Tooltip`, and `visibility`; a visual's
`visualContainerObjects.visualTooltip` has `show`, `type` and `section`. The survey (2026-12-16,
three samples, 78 visuals, 13 pages, counts only) found 1 visual with a Tooltips field (a
`filledMap`, one projection), **0** tooltip pages, **0** `visualTooltip` settings, and 3 pages
with a `pageBinding` of type `Default` (keys `acceptsFilterContext`, `name`, `parameters`,
`type`). So Desktop has to show what each step writes.

This is the **by-hand half**: `bp apply` builds one page, **Tips** (a header, a column, a line
and a pie chart, all on `Sales[Country]` and `[Total Amount]`), and the user does every tooltip
step in Desktop, making the tooltip page by hand too, so its page.json is Desktop's own.

PREDICTIONS (written before the probe is opened):

 P1  Step 02 (`[Total Amount]` into the column chart's Tooltips well) adds
     `query.queryState.Tooltips.projections` with one projection in the shape of a `Y`
     projection (`field.Measure`, `queryRef` `Sales.Total Amount`, `nativeQueryRef`), no
     `active`. The role is named `Tooltips`, as on the sample's filledMap.
 P2  Step 03 (`Sales[Amount]` into the line chart's Tooltips well) writes the summed column as
     probe 29's `Aggregation` shape with `Function: 0` (Sum), `queryRef` `Sum(Sales.Amount)`,
     `nativeQueryRef` `Sum of Amount`: the same as in a `Y` well.
 P3  Step 04 (`Sales[Region]` into the pie's Tooltips well) writes a text column with an
     aggregation Desktop picks itself, **First** (least sure of the code: not in probe 29's
     table; candidates 6 or 7), queryRef `First(Sales.Region)`.
 P4  Step 05 (a new page, renamed **Country tip**, Page information -> Allow use as tooltip on,
     Canvas settings -> Type **Tooltip**) writes a new page folder with `displayName`
     `Country tip`, `width` 320, `height` 240, and `displayOption` `ActualSize` (least sure).
     The tooltip switch writes **`type: "Tooltip"`** at the top level and a `pageBinding` with
     `type: "Tooltip"` and a generated `name` (least sure whether both, or which one). `pages.json`
     gains the page at the end of `pageOrder`.
 P5  Step 06 (a card with `[Total Amount]` on Country tip) is an ordinary `cardVisual`, as
     Blueprint writes one (probe 07), positioned inside 320x240.
 P6  Step 07 (`Sales[Country]` into Country tip's own Tooltip fields well, "Keep all filters" left
     on) adds `pageBinding.parameters` with one entry naming the column (a `fieldExpr` with
     `Column`/`SourceRef`), and `acceptsFilterContext` (least sure of its value).
 P7  Step 08 (hide Country tip) writes `visibility: "HiddenInViewMode"` on its page.json only.
 P8  Step 09 (column chart: Format -> General -> Tooltips, Type **Report page**, Page **Country
     tip**) writes `visual.visualContainerObjects.visualTooltip[0].properties` =
     `{show: true, type: 'Canvas', section: '<Country tip's folder name>'}` as literals (least sure
     of `type`'s value and whether `show` is written). The chart's query is untouched.
 P9  Step 10 (line chart: Type Report page, Page **Auto**) writes `type` and no `section`.
 P10 No step changes a Blueprint visual or page beyond what the step asks and `$schema` versions,
     and `bp check` finds no `format` problem in any new file (report.json keeps probe 54's 3.4.0
     warning). Hovering the column chart (step 11) shows the card for that country.

Not probed here: tooltip formatting (`visualTooltip` background and fonts), the help-icon
tooltip (`visualHeaderTooltip`), drillthrough pages, a tooltip page reached by a field it doesn't
list, and anything Blueprint writes (the acceptance half).

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "61"
GUIDE = ROOT / "guidelines" / "example.yaml"

SPECS = {
    "tips.yaml": "page: Tips\nlayout: grid-2x3\nvisuals:\n"
    "  - {type: header, title: \"Tooltips made by hand\"}\n"
    "  - {type: line, id: t-line, title: \"A line\", slots: {category: \"Sales[Country]\", "
    "value: \"[Total Amount]\"}}\n"
    "  - {type: column, id: t-column, title: \"A column chart\", slots: {category: \"Sales[Country]\", "
    "value: \"[Total Amount]\"}}\n"
    "  - {type: pie, id: t-pie, title: \"A pie\", slots: {category: \"Sales[Country]\", "
    "value: \"[Total Amount]\"}}\n",
}

STEPS = f"""\
# Probe {PROBE}: tooltips made by hand

Blueprint built one page, **Tips**, with a line, a column chart and a pie. You add every tooltip
in Desktop, and make the tooltip page yourself. Open `Fixture.pbip` in Power BI Desktop
(`C:\\Users\\<user>\\blueprint-probes\\{PROBE}-tooltips\\`). After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-tooltips
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit every page. **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | On **Tips**, select the **column chart**. Drag **Total Amount** into its **Tooltips** well. **Ctrl+S**. | `bash snap.sh "02 column: Total Amount in Tooltips"` |
| 3 | Select the **line**. Drag the column **Amount** (not the measure) into its **Tooltips** well; leave it as Sum. **Ctrl+S**. | `bash snap.sh "03 line: Sum of Amount in Tooltips"` |
| 4 | Select the **pie**. Drag **Region** into its **Tooltips** well; leave whatever Desktop picks (note what it says, e.g. "First Region"). **Ctrl+S**. | `bash snap.sh "04 pie: Region in Tooltips"` |
| 5 | Add a new page (**+** at the bottom), rename it **Country tip**. With nothing selected, **Format page -> Page information -> Allow use as tooltip: On**, then **Canvas settings -> Type: Tooltip**. **Ctrl+S**. | `bash snap.sh "05 new page Country tip, allowed as tooltip, Tooltip canvas"` |
| 6 | On **Country tip**, add a **Card** with **Total Amount**. **Ctrl+S**. | `bash snap.sh "06 Country tip: a card"` |
| 7 | On **Country tip**, with nothing selected, drag **Country** into the page's **Tooltip fields** well (Visualizations pane, bottom; in some builds it is under **Build visual -> Tooltips**). Leave **Keep all filters** as it is. **Ctrl+S**. | `bash snap.sh "07 Country tip: Country in its tooltip fields"` |
| 8 | Right-click the **Country tip** tab -> **Hide page**. **Ctrl+S**. | `bash snap.sh "08 hide Country tip"` |
| 9 | On **Tips**, select the **column chart**. **Format visual -> General -> Tooltips**: Type **Report page**, Page **Country tip**. **Ctrl+S**. | `bash snap.sh "09 column: tooltip page Country tip"` |
| 10 | Select the **line**. **Format visual -> General -> Tooltips**: Type **Report page**, Page **Auto**. **Ctrl+S**. | `bash snap.sh "10 line: tooltip page Auto"` |
| 11 | Hover a bar of the column chart, then a point of the line. Nothing to save. | (nothing) |

Then tell Claude "probe {PROBE} done", with anything that differed: a menu that wasn't there,
what Desktop picked for Region in step 4, the canvas size step 5 showed, and what each hover in
step 11 showed (the Country tip card, or the default tooltip).

What it settles: the Tooltips well's role and projection shape per chart (a measure, a summed
column, a text column), what marks a page as a tooltip (page type, page binding, canvas), the
page's own tooltip fields, a hidden page, and how a chart points at a tooltip page.
"""


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, cache = Path(sys.argv[1]), Path(sys.argv[2])
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    specs = dest / "specs"
    specs.mkdir()
    for name, body in SPECS.items():
        (specs / name).write_text(body, encoding="utf-8")
    if bp(["apply", str(specs), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (Tips)")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
