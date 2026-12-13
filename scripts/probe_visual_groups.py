"""Build the Desktop probe for visual groups made by hand (probe 57).

Usage:
    python scripts/probe_visual_groups.py <dest folder> <data cache .abf>

Ran 2026-12-13; evidence `docs/probes/57-visual-groups.diff`, results in `blueprint/pbir/schema.md`
("Groups, probe 57"). The predictions below are as written before it was opened: P1-P6 and P8
held (positions are relative to the group); P7 held only in part (Desktop dropped `tabOrder`
from a moved group and its children and renumbered `z`/`tabOrder` across the page).

Why: none of the three sample reports has a group (0 of 78 visuals, survey 2026-12-13), so the
shape is known only from the vendored schema: a container with `visualGroup {displayName,
groupMode: ScaleMode|ScrollMode, objects?}` and children naming it in `parentGroupName`. The
one question that matters to every command is still open in `schema.md` (Visual containers,
"Open"): **is a child's position relative to its group or to the page?** `grid` and `validate`
skip grouped visuals because of it, `apply._outside_after_resize` assumes "relative" with no
probe behind it, and `apply` re-places a Blueprint visual from its layout even after a user put
it in a group, which is right only if positions are page coordinates. Before a spec can say
`group:`, Desktop has to show what grouping writes, what moving, nesting, renaming, hiding and
resizing a group change, and what the files look like after each.

This is the **by-hand half**: `bp apply` builds one page, and the user makes every group in
Desktop. Each step's diff is the evidence.

Page **Groups** (`grid-2x3`, 1280x720): a header and six visuals, titled so they can be found:
`A card`, `B card`, `C column`, `D bar`, `E pie`, `F table` (Country by Total Amount, the cards
Total Amount; fixture 02's invented data).

PREDICTIONS (written before the probe is opened):

 P1  Step 02 (group C and D) adds **one new visual folder** whose `visual.json` has
     `visualGroup: {displayName: "Group 1"?, groupMode: "ScaleMode"}` (least sure of the name and
     the mode), a `position` that is the **bounding box** of C and D, and no `visual`. C and D gain
     `parentGroupName` = the new folder's name. Their annotations (`blueprint.visual`,
     `blueprint.region`, `blueprint.bindings`) are kept.
 P2  **Children's positions become relative to the group**: C's and D's `x`/`y` are rewritten as
     their offset from the group's top-left corner, `width`/`height` unchanged. (The question the
     probe exists for. The opposite, page coordinates kept as they were, is the other answer; the
     step-03 move tells them apart either way.)
 P3  Step 03 (drag the group) rewrites **only the group's** `x`/`y` if P2 holds (children
     untouched), or every child's too if positions are page coordinates.
 P4  Step 04 (group the group with A) adds a second group whose children are A and the first
     group; the first group gains `parentGroupName`, and its own children's positions stay
     relative to **it**, not to the outer group.
 P5  Step 05: renaming changes only the inner group's `displayName`; hiding the outer group
     writes `isHidden: true` on the outer group only, not on its children.
 P6  Step 06: un-hiding removes `isHidden`; resizing the inner group in `ScaleMode` rewrites the
     group's `width`/`height` **and** scales its children's positions and sizes (sub-pixel
     floats). In `ScrollMode` the children would be untouched.
 P7  Each group's `position` has a `z` and a `tabOrder` like any visual; a child's `z` is kept.
 P8  `bp check` finds no `format` problem in any group's `visual.json`; Blueprint's own visuals
     stay readable (`blueprint.visual` still found) at every step.

Not probed here: a group's `objects` (background, the schema's `VisualGroupFormattingObjects`),
ungrouping, copy-paste of a group, and groups Blueprint writes (the acceptance half, once this
says what to write).

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "57"
GUIDE = ROOT / "guidelines" / "example.yaml"

CHART = '{category: "Sales[Country]", value: "[Total Amount]"}'
SPEC = f"""\
page: Groups
layout: grid-2x3
visuals:
  - {{type: header, title: "Groups made by hand"}}
  - {{type: card, id: g-a, title: "A card", slots: {{value: "[Total Amount]"}}}}
  - {{type: card, id: g-b, title: "B card", slots: {{value: "[Total Amount]"}}}}
  - {{type: column, id: g-c, title: "C column", slots: {CHART}}}
  - {{type: bar, id: g-d, title: "D bar", slots: {CHART}}}
  - {{type: pie, id: g-e, title: "E pie", slots: {CHART}}}
  - {{type: table, id: g-f, title: "F table", slots: {{columns: ["Sales[Country]", "[Total Amount]"]}}}}
"""

STEPS = f"""\
# Probe {PROBE}: visual groups made by hand

Blueprint built one page, **Groups**, with six visuals titled A to F. You make every group.
Open **View -> Selection** in Desktop once the report is open: it lists the visuals and groups,
and every step below is easiest from there.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-visual-groups
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Groups**. **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | Select **C column**, then Ctrl+click **D bar**. Right-click one of them -> **Group -> Group**. Change nothing else. **Ctrl+S**. | `bash snap.sh "02 group C and D"` |
| 3 | Select the new group in the Selection pane and drag it on the canvas about 100px to the right (any distance; don't resize). **Ctrl+S**. | `bash snap.sh "03 move the group"` |
| 4 | In the Selection pane select the group, then Ctrl+click **A card**. Right-click -> **Group -> Group**. **Ctrl+S**. | `bash snap.sh "04 group the group with A"` |
| 5 | In the Selection pane, double-click the **inner** group (the one holding C and D) and rename it **Pair**. Then click the eye icon of the **outer** group to hide it. **Ctrl+S**. | `bash snap.sh "05 rename inner, hide outer"` |
| 6 | Click the outer group's eye icon again to show it. Select **Pair** and drag its bottom-right corner handle to make it clearly smaller. **Ctrl+S**. | `bash snap.sh "06 show outer, resize Pair"` |

Then tell Claude "probe {PROBE} done", with anything that didn't go as described: for example
whether Desktop offered **Group** at all, what it called each group, and in step 6 whether C and D
shrank with the group or kept their size (scroll bars).

What it settles: whether a grouped visual's position is relative to its group or to the page,
what a group container holds, and what moving, nesting, renaming, hiding and resizing change.
"""


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dest, cache = Path(sys.argv[1]), Path(sys.argv[2])
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    specs = dest / "specs"
    specs.mkdir()
    (specs / "groups.yaml").write_text(SPEC, encoding="utf-8")
    if bp(["apply", str(specs), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/groups.yaml (six visuals, A to F)")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
