"""Build the acceptance probe for spec groups: every group written by `bp apply` (probe 58).

Usage:
    python scripts/probe_accept_groups.py build <dest folder> <data cache .abf>
    python scripts/probe_accept_groups.py reapply <dest folder>     # after step 02, Desktop open

Ran 2026-12-13; evidence `docs/probes/58-accept-groups.diff`, results in `blueprint/pbir/schema.md`
("Spec groups accepted, probe 58"). The predictions below are as written before it was opened;
all of them held.

Why: probe 57 showed what Desktop writes when a user groups visuals (`schema.md`, "Groups, probe
57"), and `render.group`/`with_parent` write those shapes from a spec's `group:`. This is the
**acceptance half**: `bp apply` builds every group, and later re-applies a changed spec over
Desktop's saves. Unlike probe 57's, Blueprint's group containers carry an annotation
(`blueprint.group`), which no probe has shown Desktop keeping on a group.

Page **Grouped** (`grid-2x3`, 1280x720), fixture 02's invented data:

| Visual | Title | Group |
|---|---|---|
| header | "Groups written by bp apply" | `banner` |
| card `a` | A card | `banner` |
| card `b` | B card | none |
| column `c` | C column | `pair` |
| bar `d` | D bar | `pair` |
| pie `e` | E pie | `pair` |
| table `f` | F table | none |

`banner` is the box 16,16 1248x376 (header and A); `pair` is 16,96 1248x608 (C, D, E), so it
covers B and F, as probe 57's Group 1 covered visuals it didn't hold.

Steps: 01 refresh and save; 02 drag the group `pair` to the right and save. Then, Desktop open,
`reapply` changes the spec (E leaves `pair`) and applies it, which also puts `pair` back where
the layout says; Claude reloads Desktop, and 03 is the save of that.

PREDICTIONS (written before the probe is opened):

 P1  Step 01: every visual draws in its region exactly as on a page with no groups (positions are
     relative and Desktop adds the group's offset, probe 57). The Selection pane shows two groups
     named **banner** and **pair**, holding header + A and C + D + E.
 P2  Step 01's save keeps every file Blueprint wrote byte for byte: both group containers
     (`visualGroup`, `ScaleMode`, the position, the `blueprint.group` annotation), and each
     child's `parentGroupName` and relative position. At most `$schema` versions change.
 P3  Step 02 (drag `pair`) rewrites only `pair`'s `position` (x/y, and its size by under a pixel,
     as in probe 57); C, D and E are untouched; the `blueprint.group` annotation survives that
     rewrite, as annotations survive on a visual Desktop rewrites (probe 01). Desktop may drop
     `tabOrder` from `pair` and its children (probe 57 step 03).
 P4  `reapply`: `bp apply` puts `pair`'s box back at 16,96 1248x608 (C and D alone still span
     it: C is top right, D bottom left) and takes E out of the group, back to its page position
     440,408 with no `parentGroupName`. After the reload
     Desktop draws C, D and E in their regions again and the Selection pane shows E outside `pair`.
 P5  Step 03's save keeps what `reapply` wrote byte for byte, and a re-apply of the final spec
     after it changes nothing.
 P6  `bp check` reports no finding on page Grouped at any step (the grouped visuals are checked
     where they are on the page, and the layout put them on the grid), and no `format` problem in
     any `visual.json`.

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "58"
GUIDE = ROOT / "guidelines" / "example.yaml"

CHART = '{category: "Sales[Country]", value: "[Total Amount]"}'


def spec(after: bool) -> str:
    e_group = "" if after else ", group: pair"
    return f"""\
page: Grouped
layout: grid-2x3
visuals:
  - {{type: header, title: "Groups written by bp apply", group: banner}}
  - {{type: card, id: a, title: "A card", slots: {{value: "[Total Amount]"}}, group: banner}}
  - {{type: card, id: b, title: "B card", slots: {{value: "[Total Amount]"}}}}
  - {{type: column, id: c, title: "C column", slots: {CHART}, group: pair}}
  - {{type: bar, id: d, title: "D bar", slots: {CHART}, group: pair}}
  - {{type: pie, id: e, title: "E pie", slots: {CHART}{e_group}}}
  - {{type: table, id: f, title: "F table", slots: {{columns: ["Sales[Country]", "[Total Amount]"]}}}}
"""


STEPS = f"""\
# Probe {PROBE}: groups written entirely by bp apply

Blueprint built one page, **Grouped**, with two groups: **banner** (the header and A card) and
**pair** (C column, D bar, E pie). Open **View -> Selection** once the report is open.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-accept-groups
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Grouped**. Check that the visuals sit in a tidy 3x2 grid under the header, and that the Selection pane shows groups **banner** (header, A card) and **pair** (C, D, E). **Ctrl+S**. | `bash snap.sh "01 refresh and save"` |
| 2 | Select **pair** in the Selection pane and drag it on the canvas about 100px to the right (don't resize). **Ctrl+S**. | `bash snap.sh "02 move pair"` |

Then tell Claude "step 2 done" and leave Desktop open. Claude takes E out of `pair` in the spec,
re-applies (which also puts `pair` back) and reloads Desktop. Then check that C, D and E are back
in the grid and that E is no longer in `pair` in the Selection pane, and press **Ctrl+S** (step 3):

`bash snap.sh "03 check the re-applied page and save"`

Tell Claude anything that differed: names in the Selection pane, a visual out of its place.
"""


def build(dest: Path, cache: Path) -> None:
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    folder = dest / "specs"
    folder.mkdir()
    (folder / "grouped.yaml").write_text(spec(after=False), encoding="utf-8")
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    if bp(["check", "--report", str(dest), "--guidelines", str(GUIDE)]) == 2:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/grouped.yaml (two groups)")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")


def reapply(dest: Path) -> None:
    folder = dest / "specs"
    (folder / "grouped.yaml").write_text(spec(after=True), encoding="utf-8")
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: spec changed (E leaves pair), re-applied")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "reapply":
        reapply(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
