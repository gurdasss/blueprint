"""Build the Desktop probe that re-tests probe 63's size floors with more data (probe 64).

Usage (from the repo root):
    python scripts/probe_size_floors_data.py <dest folder> <the financial demo PBIP folder>

Probe 63 swept every visual type over 16 sizes on fixture 02: two countries, one measure. The user
read the pages and asked what changes with more content: a donut with a smaller font, a matrix with
more rows, a table with more columns, a drill-down slicer, a multi-row card with more rows and
values. This page set answers with the financial sample's data (5 countries, 5 segments, values in
the millions), on fixture 02's report shell so the theme is the same default one.

A measurement, like probes 48 and 50: the result is what the captures show. One page per case, each
with 16 copies at widths 120, 200, 320, 560 and heights 120, 160, 240, 320. Built by `bp apply`.
The second half re-captures the donut after `bp apply --theme` with a 12pt callout
(probe-inputs/small-callout.yaml), to see whether the centre total follows the theme's callout.

PREDICTIONS (written before the probe is opened):

 D1  donut, 5 countries: the centre total is cut off at 320x160 and drawn at 320x240, as in 63.
     With a 12pt callout it is drawn at 320x160 too. Low confidence that the callout class drives it.
 D2  matrix, 5 rows: at 200x240 it scrolls, with the header, some rows and the Total row all
     readable. With a column field (5 segments) it also scrolls sideways at every width but 560.
 D3  table: 2 columns fit at 200 wide; 4 columns need more than 320 wide, else a sideways scrollbar.
 D4  slicer Country > Segment (drill-down list): collapsed it reads like the flat one, with a
     scrollbar at 120x160. A dropdown slicer reads at every size.
 D5  multi-row card: Country + 1 value reads at 120x160 (about 2 rows, then a scrollbar). Three
     values side by side are cut off or wrapped below 320 wide.
 D6  column and bar with 5 categories: at 200x240 bars and the value axis draw, the labels of some
     categories are rotated, shortened or dropped.
 D7  card and kpi at 120 high draw label and goal from 200 wide, as probe 63 showed, not clipped as
     on 2026-11-10 (the difference there would be the theme's fonts).
 D8  12 categories (month names): column and stacked columns scroll sideways at 200 wide (about 5 to
     7 of 12 visible) and show all 12 at 560. Bars scroll down at 240 high (about 5 visible).
     line and area never scroll on width: they draw every point and drop or rotate labels.
     A legend of 5 series takes a line of height and is itself cut off with an arrow at 200 wide.
 D9  (written after the other captures, before this page was built) pie, 5 countries: like the donut,
     at 320x160 the legend shows two names and an arrow; at 320x240 it shows all five.

Ran 2026-12-19: results in blueprint/pbir/schema.md "Size floors". The build no longer runs as it
is: the hard floors it led to make `bp apply` refuse the 120px charts.

All content is the demo's financial sample (Microsoft's public one).
"""

import json
import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp
from blueprint.pbir import jsonfmt

ROOT = Path(__file__).resolve().parents[1]
WIDTHS, HEIGHTS = (120, 200, 320), (120, 160, 240, 320)
FILL = 1248 - sum(WIDTHS) - 16 * len(WIDTHS)
GUIDELINES = """\
version: 1
name: Size floor probe, more data
canvas: {width: 1280, height: 920}
spacing: {grid: 8, margin: 16, gutter: 16}
layouts: {search_path: ["layouts"], default: size-sweep}
"""
CALLOUT = "extensions: {typography: {callout: {font: Segoe UI, size: 12}}}\n"
LAYOUT = "rows:\n" + "".join(
    f"  - {{ role: sweep, height: {h}, columns: [{', '.join(map(str, WIDTHS))}, fill] }}\n"
    for h in HEIGHTS)


def total(name: str) -> str:
    return f"{{field: 'financials[{name}]', aggregate: sum}}"


C, S, D = "'financials[Country]'", "'financials[Segment]'", "'financials[Date]'"
M = "'financials[Month Name]'"
SALES, PROFIT, COGS, GROSS = map(total, ("Sales", "Profit", "COGS", "Gross Sales"))
CASES = {  # id: (type, slots, options)
    "donut": ("donut", f"category: {C}, value: {SALES}", ""),
    "pie": ("pie", f"category: {C}, value: {SALES}", ""),  # added after the first captures: D9
    "matrix": ("matrix", f"rows: {C}, values: {SALES}", ""),
    "matrix-cols": ("matrix", f"rows: {C}, columns: {S}, values: {SALES}", ""),
    "table-2": ("table", f"columns: [{C}, {SALES}]", ""),
    "table-4": ("table", f"columns: [{C}, {S}, {SALES}, {PROFIT}]", ""),
    "slicer-drill": ("slicer", f"field: [{C}, {S}]", ""),
    "slicer-drop": ("slicer", f"field: [{C}, {S}]", ", options: {style: dropdown}"),
    "mrc-rows": ("multi-row-card", f"fields: [{C}, {SALES}]", ""),
    "mrc-values": ("multi-row-card", f"fields: [{SALES}, {PROFIT}, {COGS}]", ""),
    "mrc-both": ("multi-row-card", f"fields: [{C}, {SALES}, {PROFIT}, {COGS}]", ""),
    "column": ("column", f"category: {C}, value: {SALES}", ""),
    "bar": ("bar", f"category: {C}, value: {SALES}", ""),
    # The user's follow-up, before the probe was opened: how much is cut off or scrolls in a chart?
    "column-12": ("column", f"category: {M}, value: {SALES}", ""),
    "bar-12": ("bar", f"category: {M}, value: {SALES}", ""),
    "line-12": ("line", f"category: {M}, value: {SALES}", ""),
    "area-12": ("area", f"category: {M}, value: {SALES}", ""),
    "stack-col": ("stacked-column", f"category: {C}, value: {SALES}, legend: {S}", ""),
    "stack-col-12": ("stacked-column", f"category: {M}, value: {SALES}, legend: {S}", ""),
    "stack-100-12": ("stacked-column-100", f"category: {M}, value: {SALES}, legend: {S}", ""),
    "stack-bar-12": ("stacked-bar", f"category: {M}, value: {SALES}, legend: {S}", ""),
    "card": ("card", f"value: {SALES}", ""),
    "kpi": ("kpi", f"value: {SALES}, trend: {D}, target: {GROSS}", ""),
}
STEPS = "# Probe 64: size floors with more data\n\nClaude opens and captures it. Nothing to save.\n"


def spec(name: str) -> str:
    vtype, slots, options = CASES[name]
    return f"page: Data {name}\nvisuals:\n" + "".join(
        f"  - {{type: {vtype}, id: {name}-{w}x{h}, region: sweep, title: '{w}x{h}', "
        f"slots: {{{slots}}}{options}}}\n" for h in HEIGHTS for w in (*WIDTHS, FILL))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, demo = Path(sys.argv[1]), Path(sys.argv[2])
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    shutil.rmtree(dest / "Fixture.SemanticModel")
    shutil.copytree(demo / "financial.SemanticModel", dest / "Fixture.SemanticModel")

    work = dest / "probe-inputs"
    (work / "layouts").mkdir(parents=True)
    (work / "guidelines.yaml").write_text(GUIDELINES, encoding="utf-8")
    (work / "small-callout.yaml").write_text(GUIDELINES + CALLOUT, encoding="utf-8")
    (work / "layouts" / "size-sweep.yaml").write_text(LAYOUT, encoding="utf-8")
    specs = []
    for name in CASES:
        specs.append(work / f"data-{name}.yaml")
        specs[-1].write_text(spec(name), encoding="utf-8")
    if bp(["apply", *map(str, specs), "--report", str(dest),
           "--guidelines", str(work / "guidelines.yaml")]) != 0:
        sys.exit(1)
    # Fixture 02's own page binds the model that was replaced: drop it from this copy.
    pages = dest / "Fixture.Report" / "definition" / "pages"
    registry = json.loads((pages / "pages.json").read_bytes())
    old = registry["pageOrder"].pop(0)
    registry["activePageName"] = registry["pageOrder"][0]
    (pages / "pages.json").write_bytes(jsonfmt.dump_bytes(registry))
    shutil.rmtree(pages / old)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply probe-inputs/data-*.yaml")
    print(f"Probe ready: {dest}")
