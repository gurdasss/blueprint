"""Build the acceptance probe for spec filters: every filter written by `bp apply` (probe 56).

Usage:
    python scripts/probe_accept_filters.py build <dest folder> <data cache .abf>
    python scripts/probe_accept_filters.py reapply <dest folder>     # after step 03, Desktop open

Ran 2026-12-13; evidence `docs/probes/56-accept-filters.diff`, results in `blueprint/pbir/schema.md`
("Spec filters accepted, probe 56"). The predictions below are as written before it was opened:
P5 failed (the step-01 save changed no visual) and P6 failed (step 02 added Desktop's automatic
cards to every chart, and took `howCreated` off a-quote's and a-sum's filters); the rest held.

Why: probes 54 and 55 showed Desktop's filter shapes and which of them survive a save, and
`pbir/filters.py` writes those shapes from a spec's `filters:`. This is the **acceptance half**:
nothing here is written by hand. `bp apply` builds three pages from `specs/`, and later re-applies
changed specs over Desktop's saves. It settles the items `schema.md` lists as open after probe 55
("Filters Blueprint writes, probe 55", Open) and the three behaviours the re-apply has to get
right over Desktop's habits: replacing Desktop's empty automatic card on a field the spec now
filters, removing a filter dropped from the spec, and refusing a filter edited in Desktop.

The data, invented in fixture 02: UK/North 100, UK/South 200, FR/East 150, FR/West 50. Every chart
is Country by Total Amount, unless its title says otherwise.

Page **Comparisons** (six column charts):

| Chart | Spec filter | Should draw |
|---|---|---|
| `a-gte` | `{field: Sales[Amount], greater_or_equal: 150}` (code 2) | UK 200, FR 150 |
| `a-lt` | `{field: Sales[Amount], less_than: 150}` (code 3) | UK 100, FR 50 |
| `a-le` | `{field: Sales[Amount], less_or_equal: 150}` (code 4) | UK 100, FR 200 |
| `a-in-int` | `{field: Sales[Amount], in: [100, 150]}` | UK 100, FR 150 |
| `a-sum` | value `{field: Sales[Amount], aggregate: sum}`; `{field: Sales[Amount], aggregate: sum, greater_than: 250}` | UK 300 |
| `a-quote` | `{field: Sales[Country], in: ["O'Neil", UK]}` | UK 300 |

Page **Page Not In** (one chart, `p-chart`): page filter `{field: Sales[Region], not_in: [South]}`.
Should draw UK 100, FR 200.

Page **Edits** (two charts): `auto-later` has no filter (UK 300, FR 200); `edit-me` has
`{field: Sales[Region], in: [North]}` (UK 100).

Steps: 01 refresh and save with the Filters pane collapsed; 02 expand the pane and click every
chart; 03 in the pane, change `edit-me`'s Region from North to South. Then, Desktop still open,
`reapply`: runs `bp apply` on the saved report as it is (it must refuse, naming only edit-me's
Region filter), then changes the specs (`auto-later` gains `Sales[Country] in [FR]`; `a-quote`'s
filter is dropped; `a-lt` becomes `less_than: 100`) and applies with `--overwrite-edits`, which
puts `edit-me` back to North. Claude reloads Desktop; 04 is the save of that.

PREDICTIONS (written before the probe is opened):

 P1  Step 01: every chart draws as in the tables above. Codes 2, 3 and 4 mean what the vendored
     `semanticQuery` schema says (GreaterThanOrEqual, LessThan, LessThanOrEqual): `a-le` differs
     from `a-lt` only by FR/East 150, and `a-gte` keeps it.
 P2  Step 01 keeps every condition byte for byte: the three comparison codes as written (not
     rewritten as 1 with a `Not`), the whole numbers inside `In` as `100L`/`150L`, the doubled
     apostrophe `'O''Neil'`, the alias `s`, and every filter name Blueprint derived.
 P3  The page's `not_in` (`Not(In)` + `isInvertedSelectionMode`, `howCreated: "User"`) is kept
     and applies to the page, as probe 54's visual one did.
 P4  `a-sum`'s advanced filter on the `Aggregation`, written with `howCreated: "User"` (probe 54's
     own had none), is kept **with** `howCreated` and filters the visual's sums: UK 300 only.
 P5  `a-quote` (a basic `In` on Country, which the chart binds) is treated as in probe 55: on the
     save its `howCreated` goes and an automatic Total Amount filter is added beside it; `edit-me`'s
     `In` on Region (not bound) keeps `howCreated`. `a-in-int` (a basic `In` on Amount, not bound)
     keeps it too. A re-apply of the unchanged specs after 01 writes only the manifest.
 P6  Step 02 adds Desktop's automatic cards (Country and Total Amount, no condition, no
     `howCreated`) only to the charts with no `filterConfig`: `auto-later` and nothing else.
 P7  Step 03 changes only `edit-me`'s Region filter: its `In` value becomes `'South'`, its name
     stays, and it may gain `ordinal`s (probe 54 saw them added when a filter was added in the
     pane, not when one was changed: least sure here). The chart draws UK 200. `bp apply` then
     refuses, naming `edit-me` and Sales[Region] and no other filter.
 P8  After `reapply` and the reload, before 04: `auto-later` draws FR 200, with Blueprint's
     Country filter **in place of** Desktop's automatic Country card and the automatic Total Amount
     card kept; `a-quote` draws UK 300, FR 200 (its filter removed, Desktop's automatic Total
     Amount filter kept); `a-lt` draws FR 50; `edit-me` draws UK 100 again.
 P9  Step 04 keeps what `reapply` wrote byte for byte, apart from the habits P5 already names
     (`auto-later`'s Country filter is a basic `In` on a bound field, so it may lose
     `howCreated`). A re-apply of the final specs after 04 writes only the manifest.
 P10 `bp check` finds no `format` problem in any `visual.json` or `page.json` at any step
     (`report.json` keeps probe 54's 3.4.0 warning).

Not settled here: the alias for a table not starting with `s` (fixture 02 has one table, so the
alias is Desktop's own `s`), dates and decimals (Blueprint writes neither).

All content is invented.
"""

import shutil
import sys
from pathlib import Path

from _probe import git, make_probe

from blueprint.cli import main as bp

ROOT = Path(__file__).resolve().parent.parent

PROBE = "56"
GUIDE = ROOT / "guidelines" / "example.yaml"

CHART = '{category: "Sales[Country]", value: "[Total Amount]"}'
SUM_CHART = '{category: "Sales[Country]", value: {field: "Sales[Amount]", aggregate: sum}}'


def chart(sid: str, title: str, filters: list[str], slots: str = CHART) -> str:
    out = f"  - type: column\n    id: {sid}\n    title: \"{title}\"\n    slots: {slots}\n"
    if filters:
        out += "    filters:\n" + "".join(f"      - {f}\n" for f in filters)
    return out


def specs(after: bool) -> dict[str, str]:
    """The specs as built (``after`` False) and as changed by ``reapply``."""
    lt = '{field: "Sales[Amount]", less_than: 100}' if after else '{field: "Sales[Amount]", less_than: 150}'
    quote = [] if after else ['{field: "Sales[Country]", in: ["O\'Neil", UK]}']
    return {
        "comparisons.yaml": "page: Comparisons\nlayout: grid-2x3\nvisuals:\n"
        "  - {type: header, title: \"Filters written by bp apply: comparisons, whole numbers, quotes\"}\n"
        + chart("a-gte", "Amount >= 150", ['{field: "Sales[Amount]", greater_or_equal: 150}'])
        + chart("a-lt", "Amount < 100" if after else "Amount < 150", [lt])
        + chart("a-le", "Amount <= 150", ['{field: "Sales[Amount]", less_or_equal: 150}'])
        + chart("a-in-int", "Amount in 100, 150", ['{field: "Sales[Amount]", in: [100, 150]}'])
        + chart("a-sum", "Sum of Amount > 250", ['{field: "Sales[Amount]", aggregate: sum, greater_than: 250}'],
                SUM_CHART)
        + chart("a-quote", "No filter" if after else "Country in O'Neil, UK", quote),
        "page-not-in.yaml": "page: Page Not In\nlayout: one-up\n"
        "filters:\n  - {field: \"Sales[Region]\", not_in: [South]}\nvisuals:\n"
        "  - {type: header, title: \"Page filter: Region not South\"}\n"
        + chart("p-chart", "Should show UK 100, FR 200", []),
        "edits.yaml": "page: Edits\nlayout: two-up\nvisuals:\n"
        "  - {type: header, title: \"Desktop's automatic cards, and a filter edited in Desktop\"}\n"
        + chart("auto-later", "Country in FR" if after else "No filter yet",
                ['{field: "Sales[Country]", in: [FR]}'] if after else [])
        + chart("edit-me", "Region in North (edit me)", ['{field: "Sales[Region]", in: [North]}']),
    }


STEPS = f"""\
# Probe {PROBE}: filters written entirely by bp apply

Blueprint built three pages from `specs/`; every filter on them is from a spec. The data:
UK/North 100, UK/South 200, FR/East 150, FR/West 50.

**Keep the Filters pane collapsed until step 2.** If it is open when the report opens, collapse
it before anything else, and tell Claude.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-accept-filters
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Comparisons**, **Page Not In** and **Edits**. Don't click inside a visual and **don't open the Filters pane**. Check each chart against the table below. **Ctrl+S**. | `bash snap.sh "01 refresh and save, pane collapsed"` |
| 2 | Expand the **Filters** pane. Click every chart on the three pages in turn. Change nothing. **Ctrl+S**. | `bash snap.sh "02 expand the pane, click each chart"` |
| 3 | On **Edits**, click the chart **Region in North (edit me)**. In *Filters on this visual*, open the **Region** card and change the selection from North to **South** (untick North, tick South). The chart should show UK 200. **Ctrl+S**. | `bash snap.sh "03 edit me: Region North to South"` |

Then tell Claude "step 3 done" and leave Desktop open. Claude re-applies changed specs and
reloads Desktop, then asks you to check the charts again and press **Ctrl+S** (step 4).

Expected bars at step 1:

| Page | Chart title | Expected |
|---|---|---|
| Comparisons | Amount >= 150 | UK 200, FR 150 |
| Comparisons | Amount < 150 | UK 100, FR 50 |
| Comparisons | Amount <= 150 | UK 100, FR 200 |
| Comparisons | Amount in 100, 150 | UK 100, FR 150 |
| Comparisons | Sum of Amount > 250 | UK 300 |
| Comparisons | Country in O'Neil, UK | UK 300 |
| Page Not In | Should show UK 100, FR 200 | UK 100, FR 200 |
| Edits | No filter yet | UK 300, FR 200 |
| Edits | Region in North (edit me) | UK 100 |

Expected at step 4, after Claude's re-apply (only these change):

| Page | Chart title | Expected |
|---|---|---|
| Comparisons | Amount < 100 | FR 50 |
| Comparisons | No filter | UK 300, FR 200 |
| Edits | Country in FR | FR 200 |
| Edits | Region in North (edit me) | UK 100 |

Tell Claude any chart that differed, and whether the pane was collapsed when the report opened.
"""


def build(dest: Path, cache: Path) -> None:
    make_probe(ROOT / "fixtures" / "02-card-and-chart", dest, STEPS, snap=True)
    folder = dest / "specs"
    folder.mkdir()
    for name, body in specs(after=False).items():
        (folder / name).write_text(body, encoding="utf-8")
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE)]) != 0:
        sys.exit(1)
    if bp(["check", "--report", str(dest), "--guidelines", str(GUIDE)]) == 2:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (nine charts, filters from the specs)")
    (dest / "Fixture.SemanticModel" / ".pbi").mkdir(exist_ok=True)
    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")


def reapply(dest: Path) -> None:
    folder = dest / "specs"
    print("--- the specs as built, over the saved report (expected: refused, edit-me's Region only)", flush=True)
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE), "--dry-run"]) != 2:
        sys.exit("expected a refusal: was edit-me's filter changed in Desktop and saved?")
    for name, body in specs(after=True).items():
        (folder / name).write_text(body, encoding="utf-8")
    print("--- the changed specs, with --overwrite-edits", flush=True)
    if bp(["apply", str(folder), "--report", str(dest), "--guidelines", str(GUIDE),
           "--overwrite-edits"]) != 0:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "blueprint: spec changed, re-applied with --overwrite-edits")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "reapply":
        reapply(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
