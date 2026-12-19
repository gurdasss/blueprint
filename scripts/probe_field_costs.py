"""Build the Desktop probe that measures what each extra field costs in size (probe 65).

Usage (from the repo root):
    python scripts/probe_field_costs.py <dest folder> <the financial demo PBIP folder>

Probes 63 and 64 gave each visual type one floor, right for a visual with few fields. A spec says
how many fields a visual has, so a floor can grow with them. This probe measures by how much.

WHAT THE NUMBERS ARE FOR, decided before the probe. A contract's `min_size` keeps `comfortable` as
its base and gains a cost for each field past the first in a named slot, on one axis, e.g.
`per_field: {columns: {width: N}}`. A warning only, never a refusal. So each slot needs a line: is
the cost the same from 1 to 10 fields, and what is it? A multi-row card isn't a line (its values
sit side by side until they run out of room, then wrap): its model is a tile, width x height, and
the height needed is the number of lines times the tile's. A KPI's goal is on or off, so it isn't here.

Fixture 02's report shell (default theme) on a fresh copy of the financial sample's model, canvas
1920x1080. Every page sweeps widths for one case; a visual's title is its size. The threshold is the
first width with nothing cut off and no sideways scrollbar.

  table-N, matrix-N   N = 1, 3, 6, 10 columns (matrix: values, beside one row field), long values
                      (the sample's own: 11,87,26,350.26, Indian digit grouping)
  ...-short           the same with `format: '0,,'`, so the header is wider than the numbers
  column-N, line-6, bar-N   N measures: their legend names are known from the spec
  slicer              1, 2 and 3 drill-down levels
  mrc-N               multi-row card with 3, 6 and 10 values

PREDICTIONS (written before the probe is opened):

 E1  table, long values: 185px for Country alone (padding plus "United States of America"), then
     about 108px a column: 401 for 3, 725 for 6, 1157 for 10. A straight line.
 E2  table, short values: the header decides ("Sum of Sales" to "Sum of Manufacturing Price"), so
     the cost is uneven, about 75 to 170px a column, averaging near 110. If so, a column's cost is
     a conservative constant and not exact: Blueprint knows the header, never the values.
 E3  matrix: as a table with one column more (the row field).
 E4  column, line with N measures: the legend needs about 120px a name (330 for 3, 700 for 6, 1150
     for 10), else it gets an arrow. The plot itself doesn't scroll sooner with more measures: the
     bars get thinner.
 E5  bar with N measures: the categories scroll sooner in height with more measures. Low confidence.
 E6  slicer: each level indents its items by about 20px, so it costs about 20px of width.
 E7  multi-row card: a tile is about 130px wide and 48px high, whatever the number of values.

WHO READS WHAT, decided before the probe: Claude reads every page from bridge captures. A cost ships
`provisional: false` only if the user has also looked at its pages in Desktop, or says the captures
are enough; schema.md says which. Nothing needs saving.

Ran 2026-12-19: results in blueprint/pbir/schema.md "What a field costs in size".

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
CONTENT, GUTTER = 1888, 16
GUIDELINES = """\
version: 1
name: Field cost probe
canvas: {width: 1920, height: 1080}
spacing: {grid: 8, margin: 16, gutter: 16}
layouts: {search_path: ["layouts"]}
"""
NUMBERS = ("Sales", "Profit", "COGS", "Gross Sales", "Discounts", "Units Sold", "Sale Price",
           "Manufacturing Price", "Month Number", "Year")
COUNTRY = "'financials[Country]'"


def total(name: str, short: bool = False) -> str:
    return f"{{field: 'financials[{name}]', aggregate: sum{', format: ' + repr('0,,') if short else ''}}}"


def values(n: int, short: bool = False) -> str:
    return "[" + ", ".join(total(x, short) for x in NUMBERS[:n]) + "]"


def table(n: int, short: bool = False) -> str:
    return f"columns: [{', '.join([COUNTRY, *(total(x, short) for x in NUMBERS[:n - 1])])}]"


def matrix(n: int, short: bool = False) -> str:
    return f"rows: {COUNTRY}, values: {values(n, short)}"


def chart(n: int) -> str:
    return f"category: {COUNTRY}, value: {values(n)}"


def levels(n: int) -> str:
    return "field: [" + ", ".join(f"'financials[{x}]'" for x in ("Country", "Segment", "Product")[:n]) + "]"


# page: (type, [(row height, [widths], slots), ...]); a fill column takes what a row has left
def sweep(slots: str, height: int, *rows: list[int]) -> list[tuple[int, list[int], str]]:
    return [(height, list(r), slots) for r in rows]


W1 = [160, 200, 240, 280, 320]
W3 = [[320, 360, 400, 440], [480, 520, 560]]
W6 = [[600, 640], [680, 720], [760, 800], [840, 880]]
W10 = [[1040], [1120], [1200], [1280], [1360], [1480]]
PAGES = {
    "table-1-3": ("table", sweep(table(1), 160, W1) + sweep(table(3), 160, *W3)
                  + sweep(table(3, True), 160, *W3)),
    "table-6": ("table", sweep(table(6), 160, *W6)),
    "table-6-short": ("table", sweep(table(6, True), 160, *W6)),
    "table-10": ("table", sweep(table(10), 160, *W10)),
    "table-10-short": ("table", sweep(table(10, True), 160, *W10)),
    "matrix-1-3": ("matrix", sweep(matrix(1), 160, [240, 280, 320, 360])
                   + sweep(matrix(3), 160, [440, 480, 520], [560, 600, 640])),
    "matrix-6": ("matrix", sweep(matrix(6), 160, [720, 760], [800, 840], [880], [920], [960])),
    "matrix-10": ("matrix", sweep(matrix(10), 160, [1120], [1200], [1280], [1360], [1440], [1520])),
    "column-3": ("column", sweep(chart(3), 240, [200, 240, 280, 320, 360], [400, 440, 480])),
    "column-6": ("column", sweep(chart(6), 240, [440, 520, 600], [680, 760], [840], [920])),
    "column-10": ("column", sweep(chart(10), 240, [880], [1000], [1120], [1240])),
    "line-6": ("line", sweep(chart(6), 240, [440, 520, 600], [680, 760], [840], [920])),
    "bar-n": ("bar", [(h, [464, 464, 464], (chart(1), chart(3), chart(6), chart(10)))
                      for h in (160, 240, 560)]),
    "slicer": ("slicer", [(320, [120, 160, 200, 240, 280, 320], levels(n)) for n in (1, 2, 3)]),
    "mrc": ("multi-row-card", [(h, [200, 280, 360, 440], f"fields: {values(n)}")
                               for n, h in ((3, 200), (6, 320), (10, 480))]),
}
STEPS = "# Probe 65: what a field costs\n\nClaude opens and captures it. Nothing to save.\n"


def page(name: str) -> tuple[str, str]:
    """The layout and the spec of one page."""
    vtype, rows = PAGES[name]
    layout, spec = ["rows:"], [f"page: Cost {name}", f"layout: {name}", "visuals:"]
    for i, (height, widths, slots) in enumerate(rows):
        layout.append(f"  - {{ role: sweep, height: {height}, columns: [{', '.join(map(str, widths))}, fill] }}")
        all_widths = [*widths, CONTENT - sum(widths) - GUTTER * len(widths)]
        for j, w in enumerate(all_widths):
            fields = slots[j] if isinstance(slots, tuple) else slots
            spec.append(f"  - {{type: {vtype}, id: {name}-{i}-{j}, region: sweep, title: '{w}x{height}', "
                        f"slots: {{{fields}}}}}")
    return "\n".join(layout) + "\n", "\n".join(spec) + "\n"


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
    specs = []
    for name in PAGES:
        layout, spec = page(name)
        (work / "layouts" / f"{name}.yaml").write_text(layout, encoding="utf-8")
        specs.append(work / f"{name}.yaml")
        specs[-1].write_text(spec, encoding="utf-8")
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
    git(dest, "commit", "-q", "-m", "blueprint: apply probe-inputs/*.yaml")
    print(f"Probe ready: {dest}")
