"""Build the acceptance probe for tooltips: everything written by `bp apply` (probe 62).

Usage:
    python scripts/probe_accept_tooltips.py <dest folder> <data cache .abf>

Ran 2026-12-16; evidence `docs/probes/62-accept-tooltips.diff`, results in
`blueprint/pbir/schema.md` ("Tooltips written by Blueprint, probe 62"). The predictions below are
as written before it was opened: P4 failed for the line (with no `tooltip_page`, it showed the
Country tip card too, since the page's own field is its category); the rest held, P2 fully
(every page and visual file byte for byte).

Why: probe 61 was the by-hand half: Desktop wrote the Tooltips well, a tooltip page and a chart's
link to it, and Blueprint learned the shapes. This is the acceptance half: `bp apply` writes all
of it, from two specs, and Desktop has to draw it, show the tooltip page on hover and save it
without undoing any of it.

What Blueprint builds:

- **Country tip** (`country-tip.yaml`): a tooltip page (`tooltip: {fields: [Sales[Country]]}`,
  `hidden: true`, layout `one-up`) at the example guidelines' `canvas.tooltip`, 400x300 (the
  default), with a header and a card of `[Total Amount]`.
- **Tips** (`tips.yaml`, layout `grid-2x3`): four charts on `Sales[Country]` and `[Total Amount]`,
  each with a Tooltips well:
  - column: `[Total Amount]` (a measure), `tooltip_page: Country tip`;
  - bar: `{Sales[Amount], aggregate: sum}`, `tooltip_page: Country tip`;
  - pie: `[Total Amount]`, `tooltip_page: Country tip`;
  - line: `{Sales[Region], aggregate: min}` (probe 61: "First Region"), **no** `tooltip_page`
    (Auto, the default tooltip).

PREDICTIONS (written before the probe is opened):

 P1  Desktop opens it with no error or repair prompt. Tips draws four charts. Country tip shows
     as a hidden page in edit mode (the tab's eye icon), at 400x300 (Canvas settings: Tooltip).
 P2  Step 01 (refresh, visit both pages, save) leaves Country tip's page.json byte for byte
     (least sure: Desktop may rewrite `pageBinding` or its filter, e.g. drop `howCreated` or add
     `ordinal`, as it does to some filters, probe 55). Its card and header are unchanged.
 P3  Step 01 leaves each chart's `visualTooltip` and `Tooltips` projections as written. Desktop's
     own habits (the condition-less automatic filter cards it adds to charts, probe 55;
     `$schema` versions) are the only other changes.
 P4  Step 02 (hover): a bar of the column chart, a bar of the bar chart and a pie slice each show
     the Country tip card for that country; a point of the line shows the default tooltip,
     including a "First Region" row.
 P5  `bp apply` of both specs after the save writes nothing but possibly the manifest (the
     bindings and tooltip records still match), and `bp check` finds no `format` problem in any
     file Blueprint wrote (report.json keeps probe 54's 3.4.0 warning).

Not probed here: tooltip formatting, unhiding a page, a tooltip page's fields changed in Desktop
(the refusal is tested without Desktop), and a hierarchy or measure as a tooltip page field.

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "62"
GUIDE = ROOT / "guidelines" / "example.yaml"

SPECS = {
    "country-tip.yaml": "page: Country tip\nlayout: one-up\n"
    "tooltip: {fields: [\"Sales[Country]\"]}\nhidden: true\nvisuals:\n"
    "  - {type: header, title: \"Country\"}\n"
    "  - {type: card, id: tip-card, title: \"Amount\", region: main, slots: {value: \"[Total Amount]\"}}\n",
    "tips.yaml": "page: Tips\nlayout: grid-2x3\nvisuals:\n"
    "  - {type: header, title: \"Tooltips by Blueprint\"}\n"
    "  - {type: column, id: t-column, title: \"Column: tooltip page\", tooltip_page: Country tip,\n"
    "     slots: {category: \"Sales[Country]\", value: \"[Total Amount]\", tooltips: [\"[Total Amount]\"]}}\n"
    "  - {type: bar, id: t-bar, title: \"Bar: tooltip page\", tooltip_page: Country tip,\n"
    "     slots: {category: \"Sales[Country]\", value: \"[Total Amount]\",\n"
    "             tooltips: [{field: \"Sales[Amount]\", aggregate: sum}]}}\n"
    "  - {type: pie, id: t-pie, title: \"Pie: tooltip page\", tooltip_page: Country tip,\n"
    "     slots: {category: \"Sales[Country]\", value: \"[Total Amount]\", tooltips: [\"[Total Amount]\"]}}\n"
    "  - {type: line, id: t-line, title: \"Line: default tooltip\",\n"
    "     slots: {category: \"Sales[Country]\", value: \"[Total Amount]\",\n"
    "             tooltips: [{field: \"Sales[Region]\", aggregate: min}]}}\n",
}

STEPS = f"""\
# Probe {PROBE}: tooltips written by Blueprint

Blueprint built two pages: **Tips** (four charts with tooltips) and **Country tip** (a hidden
tooltip page). Claude opens `Fixture.pbip` in Power BI Desktop for you
(`C:\\Users\\<user>\\blueprint-probes\\{PROBE}-accept-tooltips\\`). After the save: in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-accept-tooltips
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Tips** and **Country tip**. **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | On **Tips**, hover a bar of the **column chart**, a bar of the **bar chart**, a **pie** slice and a point of the **line**. Nothing to save. | (nothing) |

Then tell Claude "probe {PROBE} done", with what each hover showed (the Country tip card, or the
default tooltip and its rows), and anything Desktop complained about.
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
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (Tips, Country tip)")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
