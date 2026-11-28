# How the three templates interact

> Guidelines → Layout → Page Spec: a dependency chain where each file
> constrains the next. The guidelines own the numbers (canvas, grid,
> margin, gutter). The layout states structure: rows, roles, columns,
> heights. The engine works out each region's pixels from the two and
> places the spec's visuals into those regions.

---

## The dependency chain

```
┌─────────────┐       feeds into       ┌──────────┐     constrains     ┌───────────┐
│  Guidelines  │ ──────────────────────▶│  Engine   │ ──────────────────▶│ Page Spec │
│              │                        │           │                    │           │
│  canvas      │   canvas, grid,        │  resolves │   region count,    │  layout   │
│  spacing     │   margin, gutter       │  the      │   roles, sizes     │  visuals  │
│  page rules  │   ─────────────────▶   │  layout,  │   constrain what   │  slots    │
│  palette     │                        │  places   │   the spec can do  │           │
│  typography  │       ┌──────────┐     │  visuals  │                    │           │
│  layouts     │       │  Layout  │────▶│  into its │                    │           │
│              │       │          │     │  regions  │                    │           │
│              │       │  rows    │     └──────────┘                    └───────────┘
│              │       │  roles   │          ▲                               │
│              │       │  heights │          │         references            │
│              │       │  columns │          └───────────────────────────────┘
└─────────────┘       └──────────┘            (page spec names a layout)
```

---

## 1. Guidelines + Layout → Engine (resolving, by fixed rules)

The layout states **structure**. The guidelines state the **numbers**
(canvas size, grid, margin and gutter). The engine turns the two into
pixels before anything is written (`layouts.resolve`). A client who
changes the canvas or the spacing edits no layout.

### The rules the engine applies

Given guidelines `canvas: 1280×720` and `spacing: {grid: 8, margin: 16, gutter: 16}`:

```
Content area      From the margin (rounded up to the grid) to the last
                  grid line that leaves at least the margin. A canvas
                  the grid doesn't divide leaves under one grid step
                  extra in the right/bottom margin (noted by apply).

Rows              One gutter apart. A pixel height is kept (rounded up
                  to the grid if it isn't a multiple); `fill` rows share
                  what is left equally, rounded down to the grid.

Columns           Equal widths, equal gaps, every edge on the grid, each
                  gap at least the gutter, the widest columns that fill
                  the row exactly: 2 → 616/16, 3 → 400/24, 4 → 288/32.

Refusals          No canvas in the guidelines; rows taller than the
                  canvas; columns narrower than one grid step. Each
                  message names the numbers.
```

`bp describe` prints every layout's resolved regions for the guidelines in
force, which is exactly what `bp apply` will build.

One thing is only a **warning**: a `kpi-row` region under 160px. At 120px
Desktop clips a KPI visual's goal line and a titled card's label (measured),
so `bp apply` says so and builds the page anyway.

### The deprecated fixed-coordinate form

A layout with `canvas:` and `regions:` of `x, y, w, h` still loads; `bp
apply` warns that it is deprecated each time it uses one. Its regions are
*checked* rather than worked out (`layouts.conflicts`): each edge on the grid,
at least the margin from the page edge, and at least the gutter from
neighbours. A failure refuses the layout, because a region off the grid
would make `bp apply` and `bp apply --snap` undo each other forever. A rows layout
passes these checks by construction.

### What guidelines provide to the engine

| Guideline key | What the engine uses it for |
|---|---|
| `canvas.width` / `canvas.height` | The page size, and the size every rows layout is resolved to. Required for a rows layout. `bp check` compares every page against it (`page-size`). |
| `spacing.grid` | Every region edge lands on a multiple. |
| `spacing.margin` | Where the content area starts, and its minimum distance from the page edge. |
| `spacing.gutter` | The gap between rows, and the smallest gap between columns. |
| `layouts.search_path` | Where to find layout files. |
| `layouts.default` | The layout used when a page spec doesn't name one. |

### What the layout provides to the engine

| Layout key | What the engine uses it for |
|---|---|
| `name` | Identity — what the page spec references. Must match the file name. |
| `rows[].role` | The region role visuals fill (`header`, `kpi-row`, `main`, or any lowercase name of the client's own). |
| `rows[].height` | Pixels (a size the content needs, never scaled with the canvas) or `fill`. |
| `rows[].columns` | How many equal regions the row splits into (default 1). |

A page keeps the size it was built at. On a re-run `bp apply` errors if the
page it finds isn't the guidelines' canvas size, unless `--resize-pages` is
passed. Then the page takes the canvas, and its Blueprint visuals are placed
again; hand-placed ones stay where they are (and one the new page would cut
off is refused).

### What neither file provides

Which visual goes where. That is the spec's job, matched by role.

---

## 2. Regions → Page Spec

A layout's regions **constrain** what a page spec can ask for.

| Region property | What it constrains on the page spec |
|---|---|
| Region count per role | The spec can place at most N visuals of a given role. Exceeding the count is an error ("running out of regions"), never a reflow. |
| Region roles available | A spec can only use roles the layout defines. If the layout has no `kpi-row` region, a KPI visual (whose default role is `kpi-row`) needs an explicit `region: main` override or a different layout. |
| Region dimensions | The visual gets exactly the region's size. No stretching, no splitting, no spanning two regions. |

Visuals fill regions **in declaration order**: each takes the next unused
region whose role matches — the visual's own `region:` if it has one, else the
role its type's contract declares. A `blueprint: ignore` visual takes no
region.

A region no visual was placed in is a gap on the page. `bp apply` warns
(`layouts.unused`) and names layouts that place the spec with every region
filled, but it never stretches other regions into the gap.

**What the regions do NOT constrain:** which visual types go in a region, what
fields are bound, or the visual's title. Those are the spec's job.

---

## 3. Page Spec → Layout (the back-reference)

The page spec **references** a layout by name.

```yaml
# in the page spec
layout: standard-dashboard    # ← must exist on the guidelines search_path
```

`bp apply` resolves this name against the guidelines' `layouts.search_path`
directories. If the layout file isn't found, the error names the directories
it searched. Entries on that search path resolve relative to the guidelines
file that declares them, not the current directory.

When the spec omits `layout:`, the guidelines' `layouts.default` is used.
If that's also unset, it's an error.

---

## 4. Page Spec ↔ Guidelines (direct constraints)

Some guideline keys constrain the page spec directly, without going through
the layout.

| Guideline key | What it constrains on the page spec |
|---|---|
| `page.require_title` | If `true`, the spec must include a `type: header` visual. |
| `page.title_region` | The region role that header must sit in. |
| `page.max_visuals` | A page over this count is reported by `bp check` under the `density` rule. `bp apply` doesn't count: it will build a page that exceeds the limit, and `check` is what says so. |
| `page.density_policy` | How visuals are counted for that rule: `all`, `visible`, or `data` (excludes headers/textboxes). |
| `palette.*` | `bp check` validates that the built page's colours match the palette. |
| `typography.page_title` | `bp apply` writes this onto the header textbox it creates. |
| `typography.*` | `bp check` validates that fonts and sizes match the typography rules. |

The title rules are the one place `apply` warns rather than refuses: a spec
that would fail `page.require_title` or `page.title_region` is still applied,
with a warning naming what `bp check` will report. Whether a page must have a
title is the guidelines' call, and `check` is what enforces it.

---

## 5. The semantic model (external input)

The page spec's `slots` reference fields from the Power BI semantic model
(TMDL), which is outside all three templates. `bp apply` resolves field
references against the model before writing anything:

```
Page Spec                    Semantic Model (TMDL)
─────────                    ────────────────────
"[Total Revenue]"    ──────▶  measures in the model
"Geography[Region]"  ──────▶  columns in the model
"Sales[Geography]"   ──────▶  hierarchies in the model
```

A field that doesn't exist in the model is an error from `bp apply`, not a
confusing result in Desktop. This is validated before any file is written.

---

## What each file is responsible for

| Concern | Guidelines | Layout | Engine | Page Spec |
|---|:---:|:---:|:---:|:---:|
| Page dimensions | ✅ declares | — | ✅ applies | — |
| Grid / margin / gutter | ✅ declares | — | ✅ resolves with | — |
| Rows, columns, row heights | — | ✅ declares | ✅ resolves to pixels | — |
| Region roles | — | ✅ declares | ✅ passes through | ✅ fills |
| Which layout to use | ✅ default | — | — | ✅ selects |
| Visual types | — | — | — | ✅ declares |
| Data bindings (fields) | — | — | — | ✅ declares |
| Colour rules | ✅ declares | — | — | — (checked after) |
| Font rules | ✅ declares | — | — | — (checked after) |
| Density limit | ✅ declares | — | — | ✅ must obey |
| Title requirement | ✅ declares | — | — | ✅ should obey |

---

## The runtime flow

```
1. Client writes guidelines.yaml, layouts/*.yaml, and page-spec.yaml
2. `bp apply page-spec.yaml --report R --guidelines guidelines.yaml`

   a. Load guidelines (defaults ← org file ← report override ← --set flags)
   b. Parse the page spec
   c. Resolve the layout name → load the layout from search_path
   d. Check the layout's regions against the guidelines
      (grid, margin, gutter) — refuse the layout if any edge is off
   e. Check the page spec's header against the title rules (a warning)
   f. Resolve field references against the TMDL model
   g. Place visuals into regions by role
   h. Write PBIR files (or refuse if anything failed)
   i. Regenerate the manifest
```

Steps c–g happen **before** any file is written. Every problem is collected
with its location and reported together. Nothing is half-written. Given
several specs, all of them are pre-flighted and nothing is written if any
one fails.

`bp apply` does not run the `bp check` rules on what it wrote. It reports what
it changed, warns about the title rules and about a new visual overlapping a
hand-placed one, and leaves the rest to `bp check`.

---

## Minimal working set

The smallest complete set of files a client needs:

```
my-guidelines.yaml           ← 8 sections, ~30 lines
layouts/
  standard-dashboard.yaml    ← name + rows, ~5 lines
pages/
  overview.yaml              ← page name + layout + visuals, ~20 lines
```

Plus the PBIP project folder and its TMDL model (which already exist —
Blueprint doesn't create those).
