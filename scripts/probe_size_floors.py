"""Build the Desktop probe for size floors: at what size does each visual type stop being readable?

Usage (from the repo root):
    python scripts/probe_size_floors.py <dest folder> <cache.abf>

Ran 2026-12-19 as probe 63: results in blueprint/pbir/schema.md "Size floors". The build no longer
runs as it is: the hard floors it led to make `bp apply` refuse the 80 and 120px charts.

Each visual type's contract may carry `min_size:` (blueprint/slots.py MinSize): a *comfortable*
floor (under it the type draws but loses something; `apply` and `check` warn) and a *hard* floor
(under it the type is unreadable; `apply` refuses the plan and `check` reports `size-floor`). Only
kpi and card had a number before this probe, a comfortable height of 160, measured once (bridge screenshots,
2026-11-10: at 120px Desktop clips a KPI's goal line and a titled card's label). Every other type
had none, and Blueprint ships none it hasn't measured. This probe measured them.

Base: fixture 02 (Sales[Country], Sales[Region], [Total Amount]). One page per visual type, each
built entirely by `bp apply`, nothing patched. Every page uses one layout, `size-sweep`: four rows
80, 120, 160 and 240px tall, each split into columns 120, 200, 320px wide and one that fills the
rest (560px at 1280x720 with margin and gutter 16), so each page holds 16 copies of its type at
every width x height pair. Each copy is titled with its own size ("200x120"), because a visual's
title takes height and the spec-built visuals Blueprint places carry one. Slots hold the fewest
fields that make the type draw: [Total Amount] for a measure, Sales[Country] for a column. A kpi
also gets its optional target, because the goal line is what F2 is about.

Left out: `image` and `shape` (decorative: they scale, there is nothing to read) and `header`'s
own row (it is a 20pt textbox; its page still sweeps it).

PREDICTIONS (written before the probe is opened):

 F1  Desktop opens every page with no error and Ctrl+S keeps every position byte for byte
     (probe 52 kept every page size and position Blueprint chose).
 F2  kpi: the goal line is clipped at 80 and 120 high at every width and drawn at 160 and 240
     (the 2026-11-10 measurement, which was at 1248px wide only). At 120px wide the value's text
     shrinks or truncates at every height: a width floor exists between 120 and 200.
 F3  card (titled): the label is clipped at 80 and 120 high and drawn at 160 (as measured);
     at 120px wide the value still draws (Desktop auto-sizes the callout).
 F4  Charts (column, bar, line, area, stacked-*, pie, donut, scatter, map): at 80px high the
     plot area is gone or a sliver under the title and axis; they read from 160 high. At 120px
     wide the category axis labels are dropped or rotated. No chart is *unreadable* at 160x200.
 F5  table and matrix: at 80px high only the header row (and maybe one data row) shows, with a
     scrollbar; they read from 160 high. multi-row-card shows one row at 80.
 F6  slicer: a list slicer shows its header and one or two items at 80 high; it is usable there.
 F7  button with text: readable at every size in the sweep.

WHAT TO RECORD, per type (the user, from the page; Claude, from captures): the smallest width and
height where nothing is lost (comfortable), and the largest where the type tells you nothing
(hard: a blank plot, a value cut off). "Nothing lost at any size" is a result too.

When it has run (unverified-probes/README.md, "When a probe has run"): record the results in
`blueprint/pbir/schema.md`, then set each type's `min_size` in its contract with
`provisional: false` and the probe cited. A type whose numbers came only from captures, with no
reading by the user, keeps `provisional: true`.

How that last rule was settled (2026-12-19): the user gave numbers for the axis charts, scatter,
donut and map from these pages, and asked what more data does to the rest. Probe 64 answered that
from captures alone, and the user approved the resulting table without reading its pages. Those floors
ship `provisional: false` on that approval: they are measured in Desktop, which is what the flag's
message denies. schema.md says which floors are which.

All content is fixture 02's invented data.
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from _probe import git, make_probe

from blueprint.cli import main as bp
from blueprint.slots import contracts

PROBE = "63"
HEIGHTS = (80, 120, 160, 240)
WIDTHS = (120, 200, 320)  # and a fill column: 1248 - 640 - 3 * 16 = 560
SKIPPED = ("image", "shape")
ALSO = {("kpi", "target")}  # optional slots to fill too: F2 needs a goal line to look at

GUIDELINES = """\
version: 1
name: Size floor probe
canvas: {width: 1280, height: 720}
spacing: {grid: 8, margin: 16, gutter: 16}
layouts: {search_path: ["layouts"], default: size-sweep}
"""
LAYOUT = "rows:\n" + "".join(
    f"  - {{ role: sweep, height: {h}, columns: [{', '.join(map(str, WIDTHS))}, fill] }}\n"
    for h in HEIGHTS)
FIELD = {"measure": "'[Total Amount]'", "column": "'Sales[Country]'", "hierarchy": "'Sales[Country]'"}


def slots(vtype: str) -> str:
    """The required slots of ``vtype`` (and those in ALSO), each with the first kind it accepts."""
    parts = []
    for slot in contracts()[vtype].slots.values():
        if slot.required or (vtype, slot.name) in ALSO:
            field = FIELD[slot.accepts[0]]
            parts.append(f"{slot.name}: [{field}]" if slot.ordered else f"{slot.name}: {field}")
    return "{" + ", ".join(parts) + "}"


def spec(vtype: str) -> str:
    fill = 1248 - sum(WIDTHS) - 16 * len(WIDTHS)
    lines = [f"page: Sizes {vtype}", "visuals:"]
    for h in HEIGHTS:
        for w in (*WIDTHS, fill):
            extra = (", text: Go" if vtype == "button" else
                     "" if vtype == "header" else f", slots: {slots(vtype)}")
            lines.append(f"  - {{type: {vtype}, id: {vtype[:24]}-{w}x{h}, region: sweep, "
                         f"title: '{w}x{h}'{extra}}}")
    return "\n".join(lines) + "\n"


STEPS = f"""\
# Probe {PROBE}: size floors

Blueprint built one page per visual type ("Sizes <type>"), each with 16 copies of the type at
widths 120, 200, 320, 560 and heights 80, 120, 160, 240 (each copy's title is its size). Claude
opens the report through the bridge and captures each page. You only:

1. When Desktop shows the report, click **Refresh now** if it asks.
2. Go through the pages. For each type, tell Claude two sizes: the smallest where **nothing is
   lost** (no clipped text, no missing goal line, labels readable), and the largest where it
   tells you **nothing** (a blank plot, a value cut off). "Fine at every size" is an answer.
   Don't move or resize anything. If the map page is blank at every size, that is Desktop's
   "Map and filled map visuals" security setting, not a size: say so and skip it.
3. **Ctrl+S**.

Tell Claude when it is saved.
"""

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, cache = Path(sys.argv[1]), Path(sys.argv[2])
    if not cache.is_file():
        sys.exit(f"no data cache at {cache}")
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)

    work = dest / "probe-inputs"
    (work / "layouts").mkdir(parents=True)
    (work / "specs").mkdir()
    (work / "guidelines.yaml").write_text(GUIDELINES, encoding="utf-8")
    (work / "layouts" / "size-sweep.yaml").write_text(LAYOUT, encoding="utf-8")
    for vtype in sorted(t for t in contracts() if t not in SKIPPED):
        path = work / "specs" / f"sizes-{vtype}.yaml"
        path.write_text(spec(vtype), encoding="utf-8")
        if bp(["apply", str(path), "--report", str(dest),
               "--guidelines", str(work / "guidelines.yaml")]) != 0:
            sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply probe-inputs/specs (one size sweep per type)")

    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
