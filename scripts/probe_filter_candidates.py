"""Build the Desktop probe for filters Blueprint writes itself, saved with the pane collapsed (probe 55).

Usage:
    python scripts/probe_filter_candidates.py <dest folder> <data cache .abf>

Ran 2026-12-13; evidence `docs/probes/55-filter-candidates.diff`, results in `blueprint/pbir/schema.md`
("Filters Blueprint writes, probe 55"). The predictions below are as written before it was opened:
P4 failed (the save with the pane collapsed added an automatic filter to two charts and took
`howCreated` off one), and P6 held only in part (step 2 added automatic filters only to the chart
that had none).

Why: probe 54 recorded the shapes Desktop writes for visual and page filters (`schema.md`,
"Filters, probe 54"), but every one of them was made with the Filters pane open. Desktop removes
condition-less filters with no `howCreated` from visuals whose pane was never expanded (probes 05
and 21), and `render.with_bindings` drops that same shape on a rebind. 30 of the survey's 37 page
filters have no condition. So before any spec can write a filter, this probe asks which shapes
survive a save **without the pane ever being opened**, and so whether every filter Blueprint
writes must carry `howCreated: "User"`.

This is the **candidate half**: `bp apply` builds the pages, then the probe adds `filterConfig`
entries in probe 54's shapes (copied from its evidence, not invented), with names from
`pbir/ids.py`. An acceptance probe built entirely by `bp apply` follows once a spec can say
`filters:`.

The data, invented in fixture 02: UK/North 100, UK/South 200, FR/East 150, FR/West 50, so the
charts' totals are UK 300 and FR 200 unfiltered.

Page **Filter Candidates** (six column charts, Country by Total Amount, one filter each):

| Chart | Filter | Should draw |
|---|---|---|
| `fc-in-plain` | Country `In ['UK']`, **no** `howCreated` (probe 54 step 3's shape) | UK 300 |
| `fc-in-user` | Country `In ['UK']`, `howCreated: "User"` | UK 300 |
| `fc-user-nocond` | Region, `howCreated: "User"`, **no condition** (probe 54 step 6's shape, on a visual) | UK 300, FR 200 |
| `fc-not-in` | Country `Not(In ['UK'])` + `isInvertedSelectionMode`, `"User"` (probe 54 step 4) | FR 200 |
| `fc-adv-column` | Advanced, plain **column** `Amount` > `100L`, `"User"` — the survey's 4 Advanced filters, a shape probe 54 didn't produce | UK 200, FR 150 |
| `fc-ordinal` | Region `In ['North', 'East']`, `"User"`, with `ordinal: 0` and `filterSortOrder: "Custom"` (probe 54 step 8's keys) | UK 100, FR 150 |

Page **Page Filters** (one chart, no visual filter) with two page filters, both `"User"`:
Region with no condition, and Country `In ['FR']`. Should draw FR 200.

PREDICTIONS (written before the probe is opened):

 P1  Every chart draws as in the table, and the page filter limits **Page Filters** to FR 200.
     `fc-adv-column` filters **rows** (UK 200, FR 150), unlike probe 54's advanced filter on a
     summed column, which compared the visual's sums: the left side decides which.
 P2  **Step 1, saved with the pane collapsed, keeps every filter with a condition**, marked or
     not, byte for byte (`fc-in-plain`, `fc-in-user`, `fc-not-in`, `fc-adv-column`, `fc-ordinal`,
     and the page's Country filter). Probes 05 and 21 only ever saw Desktop drop condition-less
     ones.
 P3  It keeps the **condition-less `"User"` filters** too, on the visual (`fc-user-nocond`) and on
     the page (Region). This is the prediction the probe exists for. If either is dropped, a spec
     can't put a field in the pane without a selection, which is 30 of the survey's 37 page
     filters.
 P4  Step 1 adds **nothing** to Blueprint's filters: no `ordinal`, no `filterSortOrder`, no
     automatic filters (the pane stayed collapsed). In probe 54 Desktop numbered the filters when
     one was dragged in, a UI action; a save alone does not.
 P5  `fc-ordinal`'s `ordinal` and `filterSortOrder: "Custom"` are kept as written.
 P6  **Step 2, the pane expanded and each chart clicked**, adds the automatic filters (Country
     and Total Amount) the way probe 54 step 2 did, **except** that a chart which already has a
     filter on Country (`fc-in-plain`, `fc-in-user`, `fc-not-in`) gets **no second Country
     filter**: Desktop shows the existing one as the field's card. Least sure for the two marked
     `"User"`: Desktop may treat a User filter as an extra card and add its own automatic one
     beside it, which would make a re-apply see a filter it didn't write.
 P7  Step 2 adds no `ordinal` to any chart but `fc-ordinal`, whose numbering, if Desktop
     extends it, covers the new automatic filters too.
 P8  Every filter name Blueprint wrote survives both saves.
 P9  `bp check` on the saved report has no `format` findings on any `visual.json` or
     `page.json` (`report.json` keeps probe 54's 3.4.0 warning).

If they hold: a spec's filters are written with `howCreated: "User"` (P3) and without `ordinal`
(P4), a re-apply treats Desktop's automatic filters beside them as Desktop's (P6), and the
spec syntax has to say whether an advanced filter compares rows (a column) or the visual's
values (an aggregate), since P1 says they differ.

All content is invented.
"""

import copy
import shutil
import sys
from pathlib import Path

from _probe import git, make_probe, rebuild_manifest

from blueprint.cli import main as bp
from blueprint.pbir import ids, jsonfmt

ROOT = Path(__file__).resolve().parent.parent

PROBE = "55"
GUIDE = ROOT / "guidelines" / "example.yaml"

CHART = '{category: "Sales[Country]", value: "[Total Amount]"}'
CHARTS = [
    ("fc-in-plain", "Country in UK, unmarked"),
    ("fc-in-user", "Country in UK, User"),
    ("fc-user-nocond", "Region, User, no condition"),
    ("fc-not-in", "Country not UK, User"),
    ("fc-adv-column", "Amount (column) > 100, User"),
    ("fc-ordinal", "Region in North, East, ordinal"),
]
SPECS = {
    "filter-candidates.yaml": "page: Filter Candidates\nlayout: grid-2x3\nvisuals:\n"
    "  - {type: header, title: \"Filters written by the probe, saved with the pane collapsed\"}\n"
    + "".join(f"  - {{type: column, id: {sid}, title: \"{title}\", slots: {CHART}}}\n"
              for sid, title in CHARTS),
    "page-filters.yaml": "page: Page Filters\nlayout: one-up\nvisuals:\n"
    "  - {type: header, title: \"Page filters: Region (no condition), Country in FR\"}\n"
    f"  - {{type: column, id: pf-chart, title: \"Should show FR 200\", slots: {CHART}}}\n",
}


# --- probe 54's shapes (docs/probes/54-visual-filters.diff) --------------------------------------

def column(prop: str, source: dict) -> dict:
    return {"Column": {"Expression": {"SourceRef": source}, "Property": prop}}


def field(prop: str) -> dict:
    return column(prop, {"Entity": "Sales"})


def literal(value: str) -> dict:
    return {"Literal": {"Value": value}}


def where(condition: dict) -> dict:
    return {"Version": 2, "From": [{"Name": "s", "Entity": "Sales", "Type": 0}],
            "Where": [{"Condition": condition}]}


def in_(prop: str, *values: str) -> dict:
    return {"In": {"Expressions": [column(prop, {"Source": "s"})],
                   "Values": [[literal(f"'{v}'")] for v in values]}}


INVERTED = {"general": [{"properties": {"isInvertedSelectionMode": {"expr": literal("true")}}}]}


def container(owner: str, prop: str, ftype: str, condition: dict | None, *, user: bool = True,
              ordinal: int | None = None, objects: dict | None = None) -> dict:
    """One filter, its keys in the order Desktop wrote them in probe 54."""
    f = {"name": ids.derive("probe55", owner, prop)}
    if ordinal is not None:
        f["ordinal"] = ordinal
    f["field"] = field(prop)
    f["type"] = ftype
    if condition is not None:
        f["filter"] = where(condition)
    if objects is not None:
        f["objects"] = copy.deepcopy(objects)
    if user:
        f["howCreated"] = "User"
    return f


VISUAL_FILTERS = {
    "fc-in-plain": {"filters": [container("fc-in-plain", "Country", "Categorical", in_("Country", "UK"),
                                          user=False)]},
    "fc-in-user": {"filters": [container("fc-in-user", "Country", "Categorical", in_("Country", "UK"))]},
    "fc-user-nocond": {"filters": [container("fc-user-nocond", "Region", "Categorical", None)]},
    "fc-not-in": {"filters": [container("fc-not-in", "Country", "Categorical",
                                        {"Not": {"Expression": in_("Country", "UK")}}, objects=INVERTED)]},
    "fc-adv-column": {"filters": [container("fc-adv-column", "Amount", "Advanced", {"Comparison": {
        "ComparisonKind": 1, "Left": column("Amount", {"Source": "s"}), "Right": literal("100L")}})]},
    "fc-ordinal": {"filters": [container("fc-ordinal", "Region", "Categorical",
                                         in_("Region", "North", "East"), ordinal=0)],
                   "filterSortOrder": "Custom"},
}
PAGE_FILTERS = {"filters": [
    container("page-filters", "Region", "Categorical", None),
    container("page-filters", "Country", "Categorical", in_("Country", "FR")),
]}


STEPS = f"""\
# Probe {PROBE}: filters Blueprint wrote, saved with the Filters pane collapsed

Blueprint built two pages, then the probe added filters in the shapes Desktop wrote in probe 54.
The data: UK/North 100, UK/South 200, FR/East 150, FR/West 50.

**Keep the Filters pane collapsed until step 2.** If it is open when the report opens, collapse
it before anything else, and tell Claude.

Open `Fixture.pbip` in Power BI Desktop. After each step: **Ctrl+S**, then in WSL:

```bash
cd /mnt/c/Users/<user>/blueprint-probes/{PROBE}-filter-candidates
bash snap.sh "<step>"
```

| # | In Power BI Desktop | Then run |
|---|---|---|
| 1 | Click **Refresh now** on the banner (or **Home -> Refresh**). Visit **Filter Candidates**, then **Page Filters**. Don't click inside a visual and **don't open the Filters pane**. Write down each chart's bars (its title says what it holds). **Ctrl+S**. | `bash snap.sh "01 refresh and save, pane collapsed"` |
| 2 | Expand the **Filters** pane. On **Filter Candidates**, click each of the six charts in turn; then go to **Page Filters**. Change nothing. Write down, for one chart, which cards *Filters on this visual* shows. **Ctrl+S**. | `bash snap.sh "02 expand the pane, click each chart"` |

Expected bars, for checking step 1 against:

| Chart title | Expected |
|---|---|
| Country in UK, unmarked | UK 300 |
| Country in UK, User | UK 300 |
| Region, User, no condition | UK 300, FR 200 |
| Country not UK, User | FR 200 |
| Amount (column) > 100, User | UK 200, FR 150 |
| Region in North, East, ordinal | UK 100, FR 150 |
| Should show FR 200 (Page Filters) | FR 200 |

Then tell Claude "probe {PROBE} done", with any chart that differed from the table, whether the
pane was collapsed when the report opened, and the cards you saw in step 2.

What it settles: which filter shapes survive a save when the pane was never opened, whether a
Blueprint filter must carry `howCreated: "User"`, whether Desktop numbers Blueprint's filters,
and whether a plain-column advanced filter compares rows.
"""


def add_filters(report: Path) -> list[str]:
    done = []
    for f in sorted(report.glob("definition/pages/*/visuals/*/visual.json")):
        doc = jsonfmt.load(f)
        sid = next((a["value"] for a in doc.get("annotations", []) if a.get("name") == "blueprint.visual"), None)
        if sid in VISUAL_FILTERS:
            doc = insert_before_annotations(doc, VISUAL_FILTERS[sid])
            f.write_bytes(jsonfmt.dump_bytes(doc))
            done.append(f"{sid}: {len(VISUAL_FILTERS[sid]['filters'])} filter(s)")
    for f in sorted(report.glob("definition/pages/*/page.json")):
        doc = jsonfmt.load(f)
        if doc.get("displayName") == "Page Filters":
            f.write_bytes(jsonfmt.dump_bytes(insert_before_annotations(doc, PAGE_FILTERS)))
            done.append("page Page Filters: 2 filters")
    assert len(done) == len(VISUAL_FILTERS) + 1, done
    return done


def insert_before_annotations(doc: dict, config: dict) -> dict:
    """`filterConfig` where Desktop put it in probe 54: just before `annotations`."""
    out = {}
    for key, value in doc.items():
        if key == "annotations":
            out["filterConfig"] = copy.deepcopy(config)
        out[key] = value
    if "filterConfig" not in out:
        out["filterConfig"] = copy.deepcopy(config)
    return out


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
    git(dest, "commit", "-q", "-m", "blueprint: apply specs/ (seven column charts on two pages)")

    print("\n".join(add_filters(dest / "Fixture.Report")))
    if rebuild_manifest(str(dest), str(GUIDE)) != 0:
        sys.exit(1)
    if bp(["check", "--report", str(dest), "--guidelines", str(GUIDE)]) == 2:
        sys.exit(1)
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "probe: candidate filters in probe 54's shapes")

    shutil.copy2(cache, dest / "Fixture.SemanticModel" / ".pbi" / "cache.abf")
    print(f"data cache copied from {cache}\nProbe ready: {dest}")
