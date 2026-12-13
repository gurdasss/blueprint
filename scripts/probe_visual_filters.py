"""Build the Desktop probe for visual and page filters, made by hand in Desktop (probe 54).

Usage:
    python scripts/probe_visual_filters.py <dest folder> <data cache .abf>

Ran 2026-12-13; evidence `docs/probes/54-visual-filters.diff`, results in `blueprint/pbir/schema.md`
("Filters, probe 54"). The predictions below are as written before it was opened: P4 failed (the
condition's left side is an `Aggregation`, not the column), and step 8 was redone with the page
filter cleared, because with it on the Region card offered no values.

Why it is core: `scripts/survey_formatting.py` on the three sample reports (78 visuals, counts
only) found **63 user-made filters**, 37 on pages and 26 on visuals: the most-used feature
outside what Blueprint already writes. Every condition was a column compared with literals:
`Comparison` Equal (`ComparisonKind` 0) on a string or a number, `In`, `Not(In)`, and `Or` chains
of Equals. 30 of the 37 page filters had no condition at all (a field put in the Filters pane,
nothing selected). There were no report-level filters, no Top N, no relative dates, no filter on
a measure, and no `isHiddenInViewMode` / `isLockedInViewMode`, so this probe doesn't ask about
them. The samples are older reports: Desktop today may write `In` where they hold `Or` chains of
Equals, which is why this probe asks Desktop rather than copying their shape.

This is the **by-hand half** (like probes 16 and 39's steps 2-3): you make every filter in
Desktop's UI, which is the authority on the shape. Blueprint only builds the page the filters go
on. A candidate and an acceptance probe built by `bp apply` follow once the shapes are known.

Already verified, so not predicted here:
- automatic filters exist only once the Filters pane has been expanded, and Desktop removes them
  again from visuals that never had the pane open (probe 05 / probe 21 notes in `schema.md`);
- a column's automatic filter is `Categorical`, a measure's `Advanced` (probe 33);
- a drill writes `howCreated: "Drill"` and an `In` condition on the drilled value (probe 11);
- filter names are 20 lowercase hex characters, unique across the report, and a paste gives
  fresh ones (probe 21);
- `render.with_bindings` drops, on a rebind, only filters with no `filter` and no `howCreated`
  on a field no longer bound (probe 21's automatic filters), so a `User` filter survives it.

The data, invented in fixture 02: UK/North 100, UK/South 200, FR/East 150, FR/West 50.

PREDICTIONS (written before the probe is opened):

 P1  **Expanding the pane** (step 2) gives each data visual one condition-less automatic filter
     per bound field (`field` the same expression as the projection, `type` per probe 33), with
     no `howCreated` and no `filter`, in `filterConfig.filters` in well order.
 P2  **Ticking UK** on the chart's Country card (step 3) **keeps that filter's `name`** and adds
     `filter = {Version: 2, From: [{Name: "s", Entity: "Sales", Type: 0}], Where: [{Condition:
     {In: {Expressions: [{Column: {Expression: {SourceRef: {Source: "s"}}, Property:
     "Country"}}], Values: [[{Literal: {Value: "'UK'"}}]]}}}]}` — `In`, not the samples'
     `Comparison` Equal. Least sure: whether the filter gains `howCreated: "User"` at this point.
     I predict it does **not** (it was automatic and stays so, now with a condition); if it does,
     `howCreated` is what tells a filter anyone made from Desktop's automatic ones.
 P3  **Select all, then untick UK** (step 4) writes `Not(In ['UK'])` and
     `objects.general[0].properties.isInvertedSelectionMode = Literal "true"` (the schema has the
     property; the samples have one `Not(In)` page filter). The filter's `name` is still step 2's.
 P4  **Advanced filtering, Amount is greater than 100** on the table (step 5): `type` "Advanced",
     `Comparison` with `ComparisonKind` 1 (greater than), `Left` the **column** `Amount` (not an
     `Aggregation`, although the table sums it: the card filters rows), `Right` `Literal "100L"`
     (an int64 literal, as `Amount` is `int64`). The table then shows UK/South and FR/East only.
 P5  **A page filter on Region, nothing ticked** (step 6) adds to the **page's** `page.json` a
     `filterConfig.filters` list holding one filter: `howCreated: "User"`, `type` "Categorical",
     `field` = `Region`'s column expression, no `filter`. (Survey: 30 such page filters.)
 P6  **Ticking North** in it (step 7) keeps its `name` and adds an `In ['North']` condition of
     the P2 shape. Both visuals redraw with UK/North only.
 P7  **A visual filter on a field the visual doesn't bind** (step 8: Region dragged onto the
     chart's "Filters on this visual", East ticked) is `howCreated: "User"` with an `In` condition,
     appended after the automatic ones. The chart then shows FR only... and with step 7's page
     filter (North) still on, **the chart shows no bars**: page and visual filters combine with
     AND. (If it shows bars, the page filter isn't applied to the chart, which matters more.)
 P8  **Names are kept**: every filter's `name` from the save that created it survives every
     later save, since nothing is pasted. That is what Blueprint would recognise its own filters
     by (a filter container takes no `annotations`; `FilterContainer` in the vendored
     `filterConfiguration` 1.3.0 schema has none).
 P9  Nothing else changes: no `queryState` edit on either visual, apart from what every save does
     (`$schema` 2.13.0 -> 2.14.0, `pages.json` `activePageName`, `report.json` pane state).
     `bp check` reports no `format` findings on the saved report.

If they hold: a spec gets `filters:` per visual and per page (a field plus `in` / `not_in` values,
or a comparison), written in Desktop's shape with names from `pbir/ids.py`, and re-apply knows
its own filters by name. A candidate probe then writes that shape by hand, and an acceptance
probe builds it entirely with `bp apply`.

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "54"
GUIDE = ROOT / "guidelines" / "example.yaml"

SPECS = {
    "filters.yaml": """\
page: Filters
layout: two-up
visuals:
  - {type: header, title: "Filters made by hand in Desktop"}
  - {type: column, id: f-column, title: "Amount by country",
     slots: {category: "Sales[Country]", value: "[Total Amount]"}}
  - {type: table, id: f-table, title: "Rows",
     slots: {columns: ["Sales[Country]", "Sales[Region]", {field: "Sales[Amount]", aggregate: sum}]}}
""",
}

STEPS = f"""\
# Probe {PROBE}: visual and page filters, made by hand

Blueprint built one page, **Filters**: a column chart (Amount by country) and a table (Country,
Region, Amount). The data: UK/North 100, UK/South 200, FR/East 150, FR/West 50. You add every
filter yourself in the **Filters** pane, which is the authority on what Desktop writes.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-visual-filters
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Filters** so it draws. Don't click inside a visual. **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | Expand the **Filters** pane. Click the column chart, then the table, so each shows its "Filters on this visual". Change nothing. **Ctrl+S**. | `bash snap.sh "02 expand the filters pane"` |
| 3 | Click the column chart. In its **Country** card (Basic filtering), tick **UK** only. **Ctrl+S**. | `bash snap.sh "03 chart country is UK"` |
| 4 | Same card: tick **Select all**, then untick **UK**, so only FR shows. **Ctrl+S**. | `bash snap.sh "04 chart country is not UK"` |
| 5 | Click the table. In its **Amount** card choose **Advanced filtering**, **is greater than**, `100`, then **Apply filter**. Write down which rows remain. **Ctrl+S**. | `bash snap.sh "05 table amount greater than 100"` |
| 6 | Drag **Region** from the Data pane into **Filters on this page**. Tick nothing. **Ctrl+S**. | `bash snap.sh "06 page filter region nothing ticked"` |
| 7 | In that page card, tick **North**. Write down what each visual shows. **Ctrl+S**. | `bash snap.sh "07 page filter region is North"` |
| 8 | Click the column chart. Drag **Region** into its **Filters on this visual** and tick **East**. Write down what the chart shows (bars or none). **Ctrl+S**. | `bash snap.sh "08 chart filter on unbound region is East"` |

Then tell Claude "probe {PROBE} done", with what you wrote down in steps 5, 7 and 8, and anything
Desktop showed that you didn't expect.

What it settles: the shape Desktop writes for a basic, an inverted and an advanced visual filter,
and for a page filter with and without a selection; whether a filter keeps its name across saves
(how Blueprint would know its own); and whether a filter anyone makes is marked `howCreated`.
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
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (a column chart and a table to filter)")

    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
