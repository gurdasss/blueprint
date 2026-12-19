# Changelog

Blueprint is pre-alpha: anything can change between releases. Every Power BI format fact the
code relies on was verified in Desktop first (`blueprint/pbir/schema.md`, evidence in
`docs/probes/`).

## v0.18.0 (2026-12-19)

- **Defaults first.** Every default lives in `blueprint/defaults.yaml`, each marked as Desktop's
  behaviour (with its probe) or a Blueprint choice: the rule severities, decorative types and
  `max_resize` moved there from code, with the same values. Guidelines, layouts and specs state
  only what they choose, and the same specs, guidelines and layouts build byte-identical reports
  (`tests/test_defaults_regression.py` holds a digest of every file the demo and the examples
  write, and every shipped layout's regions on five canvases).
- **`defaults_version`.** Defaults are versioned (1 today). A guidelines file pins the version it
  was written against; when a later release changes a default, `bp check` and `bp apply` say so
  instead of the output changing silently. A pin newer than the installed Blueprint is refused.
- **Layouts: `name` and `height` are optional.** A layout's name is its file name. A row that
  leaves out `height` takes the guidelines' new `layouts.row_heights` for its role (defaults:
  header 64, kpi-row 160), and any other role fills. The shipped layouts are written that way
  now, and so is the layout template; `bp new layout --row kpi-row:x4` leaves the height out too.
- **A header's text defaults to the page name.** `- type: header` with no `title:` shows `page:`.
- **Thin starter guidelines.** `bp new project` writes only the client's choices (canvas, margin,
  gutter, palette, fonts, layouts, images); every other key is shown as a commented default.
- **`bp describe --section resolved`** lists every guidelines value in force with the file that
  set it, and Blueprint's defaults apart. `--spec FILE` (also a `describe` tool parameter over
  MCP) shows a spec as `apply` resolves it, nothing written: where each visual lands and which
  values came from a default. The `spec` section now opens with what a spec must say and what
  each left-out key defaults to.
- **Size floors.** A visual type's contract may carry `min_size`: under its comfortable size
  `apply` and `check` warn (new rule `size`), under a hard floor `apply` refuses the plan and
  `check` reports `size-floor` (an error), each naming the fix. Every data visual has a
  comfortable floor, measured in Desktop (probes 63 and 64; the table is in `docs/visuals.md`): it
  replaces `apply`'s old KPI-row warning with one about the visual that is actually cramped. A
  column, bar, line, area, stacked or scatter chart 120px high or less is refused, because Desktop
  draws only an icon there.
- **What a visual's own fields need.** The same `size` warning now counts fields: a table or
  matrix whose headers can't fit side by side, a column, bar or line chart whose legend can't name
  its measures, a multi-row card whose values don't fit its height. The width comes from the
  fields' names (probe 65), so it is the least they need: long values can still need more. Never a
  refusal.

## v0.17.0 (2026-12-16)

- **Tooltips well.** The column, bar, line and pie charts take a `tooltips` slot: the fields
  shown on hover, a list of measures or summarised columns, written in the shape Desktop wrote in
  probe 61 (role `Tooltips`). `aggregate: min` of a text column is named as Desktop names it,
  `First Region`; a number's stays `Min of Amount`.

- **Tooltip pages.** A spec's `tooltip: {fields: [...]}` builds a tooltip page, at the size the
  guidelines' new `canvas.tooltip` gives (400x300 by default, Desktop's Tooltip canvas), with its
  own tooltip fields written as Desktop writes them (a page filter and the page binding naming
  it, probe 61). `hidden: true` hides a page. A column, bar, line or pie chart's
  `tooltip_page: <name>` shows that page on hover. Fields changed in Desktop are refused unless
  `--overwrite-edits`; a page never changes kind. `check` holds tooltip pages to
  `canvas.tooltip`, `describe` marks them and the chart that points at each, and
  `new spec --from-page` carries all three keys over. Acceptance probe 62: Desktop drew it,
  showed the page on hover and saved every file Blueprint wrote byte for byte.

## v0.16.0 (2026-12-16)

- **Images, buttons and shapes.** `type: image` (`image: <name>`), `type: button` (`icon:`,
  `text:`, `page:`) and `type: shape` (a rectangle), in the shapes Desktop wrote in probe 59.
  Images come from the guidelines' new `images.search_path` (folders of `<name>.svg` or
  `<name>.png`), named as layouts are; `bp apply` stores each file byte for byte in the report's
  `RegisteredResources`, shared by every visual using it and rewritten when the file changes.
  `page:` links to a page by name (one in the report, or one the same run builds). These three
  have no default region: a spec says `region:`. `describe` lists the images and what each type
  takes; `bp new project` adds an example icon. Acceptance probe 60, built entirely by `bp
  apply`, showed Desktop drawing and keeping every element and stored image byte for byte (one
  image shared by two visuals stayed one file), following every page link, and drawing a
  rewritten image after a reload.
- **Column widths in a layout row.** `columns: [48, fill]` gives each column its own width,
  pixels (a minimum, rounded up to the grid) or `fill`, the gaps one gutter, so a header can
  hold an icon beside its title; `bp new layout --row header:64x48+fill` writes one, and
  `describe` gives such a row's region widths. A `columns: N` row places exactly as before.
- **Groups.** A visual's `group: <name>` puts it, with the other visuals sharing the name, in one
  Desktop group (probe 57's shapes, accepted by probe 58: `visualGroup` with `ScaleMode`, the box around the visuals'
  regions, each child relative to it). A re-run moves the group with its visuals and takes a
  visual that left the group back to the page; a group the spec no longer has is refused
  (Blueprint never deletes). `check` now checks visuals in Blueprint's groups where they are on
  the page; the manifest and `describe` name Blueprint's groups.
- **Fixed: a re-apply moved a Blueprint visual out of a group made in Desktop.** A grouped
  visual's position is relative to its group (probe 57), and `apply` wrote the layout's page
  coordinates there, throwing it off by the group's offset. It now leaves a grouped visual where
  the group put it, with a note, and checks overlaps in page coordinates, so a visual no longer
  "overlaps" its own group.
- **Filters.** A spec's top-level `filters:` (the page's) and a visual's `filters:` write Desktop's
  own filter shapes (probes 54 and 55): a column with nothing selected, `in`, `not_in`, or a
  comparison (`greater_than`, `greater_or_equal`, `less_than`, `less_or_equal`) with one whole
  number; on a visual, `aggregate: sum` filters the visual's sums rather than the rows. Values are
  checked against the column's data type in the model (text and whole numbers only). Each filter
  is named from the page, the visual and the field, and a `blueprint.filters` annotation records
  what was written, so a re-run rewrites, adds and removes only Blueprint's own filters and
  refuses one edited in Desktop unless `--overwrite-edits`. Filters made in Desktop, and the
  automatic ones it adds, are left alone. Acceptance probe 56, built entirely by `bp apply`,
  showed Desktop drawing and keeping every condition (all four comparisons included), and a
  re-apply over its saves replacing an automatic card, removing a dropped filter and refusing a
  filter edited in Desktop.
- **`bp new spec FILE --from-page PAGE --report R`** drafts a page spec from a page already in
  the report: types, titles, fields by slot (aggregates, format strings, whole hierarchies),
  options, sort and filters carried over exactly, `layout:` left empty to choose, each visual's
  original position as a comment and everything not carried over listed (text boxes, types no
  contract describes, fields the model lacks, filters a spec can't say). `bp apply` builds it as
  a new page beside the original, which it never takes over; a page Blueprint built is refused
  (edit its spec). Over MCP: `new` with `from_page` and `report`. An empty `layout:` is refused
  by name.
- **`describe` with no `--section` prints only an index**: each section, what it holds and its size in the output format asked for, so an agent asks for what it needs. `--section all` prints everything (what a bare `describe` used to). `--table`, `--type` and `--page` (repeatable; over MCP `table`, `type`, `page`) keep only the named tables, visual types and pages, and ask for their section themselves; a name that isn't there is refused with the names that are. The text form of the spec section now shows the slot and filter keys too.
- `scripts/survey_formatting.py` counts container formatting and filter shapes in real reports
  (counts only, never names or values).

## v0.15.1 (2026-11-28)

- `layouts.conflicts`, the check that a layout's regions are on the grid, inside the margin and a
  gutter apart, is gone from `apply`, `describe` and `new layout`. A rows layout can't fail it,
  because those are what its pixels are worked out from, so it could never refuse anything. The
  property is still tested, for every shipped layout on many canvases and spacings.
- An audit for what was left over:
  - **Gone:** `check`'s "not checked yet" note and the list behind it (a guideline key is
    implemented or refused, so it was always empty), and the template's and starter guidelines'
    sketches of extension keys nothing reads.
  - **`describe`** builds only the sections asked for: `--section types` no longer reads the
    model or walks every visual.
  - **A typography rule's `bold:` or `weight:`** gets one message, that Power BI has no separate
    weight and it is part of the font face.
  - **In the code:** `init`, `spec` and `layout` were folded into the one `new` command, a single
    helper now loads every command's guidelines from its flags, unused functions are removed, and
    the docs and test names no longer use the old command names. `docs/plan.md`, a history record,
    is removed.

## v0.15.0 (2026-11-28)

**Breaking: the legacy features are gone.** Blueprint is new and barely used, so what was kept
only for older files and commands is removed rather than carried.

- **A layout is rows only.** The fixed-coordinate form (`canvas:` plus `regions:` of `x, y, w, h`),
  deprecated since 0.13, is refused like any other unknown key ("a rows layout takes only name
  and rows"), and `bp new layout --from`, which converted it, is gone. The layout probes 9, 14,
  17 and 19 built (a 120px KPI row) is now a rows file that gives the same regions, checked
  region for region before the converter went.
- **Guideline keys from before v0.6** (`grid:`, `canvas.margin`, `canvas.gutter`, `check:`, the
  old typography role names) are no longer answered with their replacement: they are unknown
  keys like any other, refused with the keys allowed there and the closest one named. The hidden
  `--grid` flag is gone (`--set spacing.grid=8`).
- **The commands before 0.14** (`init`, `inspect`, `manifest`, `theme`, `fmt`, `layout`, `spec`)
  are no longer answered with their replacement: they are argparse's `invalid choice`, which
  lists the four verbs.
- **No more adoption by name.** A Blueprint page without a spec id (from an early Blueprint) is no
  longer taken over by a spec of the same page name on re-apply: it is refused, and
  `--take-over` makes the spec its owner. A visual without a bindings fingerprint is no longer
  assumed unedited: a spec that binds it differently is refused until `--overwrite-edits`, since
  Blueprint can't tell its own binding from a Desktop edit there.

## v0.14.2 (2026-11-28)

- The rules an agent must follow are in the MCP tool descriptions, which every client sends to
  the model, not only in the server instructions, which Copilot doesn't seem to receive: asked to
  repeat them, it recited `describe`'s output and none of the rules only the instructions held.
  `describe` says to call it first and not to read or edit the .Report and .SemanticModel files,
  and that a field the model lacks is the user's to add; `apply` that it is the only way to change
  the report and that `theme` and `snap` are for when the user asks; `check` that a fix beyond
  the request is the user's call; `new` to start a page from a skeleton. The instructions keep
  only the workflow (595 bytes, from 1,418); the tool list is 7.6 KB.

## v0.14.1 (2026-11-28)

From the 0.14 round of Copilot evaluations (17 of 18 runs passed; 11 of 15 on 0.13):

- A hint that changes the report is an option, not an order. `check`'s theme findings said "run
  `bp apply --theme`", and every run of a task that only asked for a page changed the report's
  theme, mostly without saying so. They now say the theme changes the whole report's look, so to
  run it when the user asks for the report to follow the guidelines. The snap hint says the same.
- A `--report` folder that isn't a report, but holds one a folder or two down, names it: `not a
  PBIP report folder (no definition.pbir); did you mean <...>/report/Sales.Report?`. It never
  picks one. Two runs passed the workspace root and lost a call to it.

## v0.14.0 (2026-11-28)

**Breaking: four verbs.** `bp` is now `describe` (read), `new` (scaffold), `apply` (write) and
`check` (verify), plus `bp mcp`, and the MCP server has those four tools instead of ten. One
command per job had grown into ten commands; each verb now covers a family of related jobs with
the same few flags, for agents (including local models) and people alike. Each old command is
refused by name with its replacement (exit 2):

| Before | Now |
|---|---|
| `bp init <dir>` | `bp new project <dir>` (the folder is now required: `.` for the current one) |
| `bp spec new <file>` | `bp new spec <file>` |
| `bp layout new <name> --row ...` | `bp new layout <name> --row ...` |
| `bp layout convert <files or folders>` | `bp new layout <name> --from <file>`: one file; give its own name to rewrite it in place |
| `bp inspect` | `bp describe --section pages`: every page with its visuals' type, region, title, fields and position |
| `bp theme` | `bp apply --theme` |
| `bp fmt` | `bp apply --snap PAGE`, repeatable. **Pages are named**: there is no all-pages form, because an agent ran `fmt` unasked and it moved a hand-built page |
| `bp manifest` | nothing: every `bp apply` with specs rebuilds the manifest |

- `bp apply` does one kind of write per run (specs, `--theme` or `--snap`) and refuses a flag
  that belongs to another kind (`--take-over` with `--theme`, `--replace-theme` with specs).
- Over MCP, `--set`, `--visuals` and `--force-schema` are left to the CLI (a lasting override or
  contract belongs in the guidelines file), and the path note is said once in the instructions:
  the tool list went from 16,557 to 6,567 bytes, the instructions from 1,926 to 1,418.
- `check` findings name the new commands: `bp apply --theme`, and `bp apply --snap '<page>'` with
  the page the finding is on. A stale manifest is a note only (the next `bp apply` of the
  specs rebuilds it): there is no command that rebuilds just the manifest, and a re-apply would
  undo a Desktop edit, so nothing tells you to run one.

Tell the agent where Blueprint's work ends. In a hand evaluation of GitHub Copilot
(`docs/copilot-checklist.md`), every run of two tasks edited files Blueprint owns: to clear
`bp check`'s findings it resized a hand-built page in its `page.json`, and asked for
year-over-year growth it wrote a measure into the TMDL. Nothing it read said either wasn't
Blueprint's to do. What `apply` writes is unchanged.

- `describe --section model` always notes that a spec binds only the fields listed, that
  Blueprint never creates measures or columns, and that a request needing one (year-over-year,
  % of total, a month column) needs the model changed in Desktop first: tell the user.
- A `bp check` finding about a page no spec built (`page-size`, `bounds`, `margin`, `gutter`,
  `overlap`, `density`) ends by saying its author changes it in Desktop and its files aren't
  for editing by hand. A `page-size` finding on a spec-built page names
  `bp apply --resize-pages`. Rule ids, severities and exit codes are unchanged.
- "bp fmt fixes this", and `fmt`'s help, say that it snaps every visual on every page,
  hand-placed ones included.
- `describe --json` is a third of its size: asking for every section of the eval report went
  from 26,848 to 10,855 bytes. The JSON is compact (no indentation); a `types` slot leaves out
  `required`, `list` and `list_excludes` when they are false or empty (the `spec` section's
  `types_section` says so); a layout is its `roles` and the types it `suggests`, without the
  pixel rectangle of every region. The model section is unchanged: its keys are always present.
- The MCP server's instructions say the tools are the whole interface (don't read or edit the
  `.Report` and `.SemanticModel` folders) and to run `fmt` only when the user asks.

## v0.13.0 (2026-11-28)

Layouts follow the guidelines, and scaffolds write the boilerplate. A layout now states structure, and the guidelines give it pixels,
so changing the canvas or the spacing no longer means recalculating every layout by hand.
What `apply` writes at 1280x720 is unchanged: the six shipped layouts, rewritten as rows, resolve
to the same pixels, and the golden output, the demo and every probe replay are byte-identical.

- **Rows layouts**: `rows:` of `{role, height, columns}`, where `height` is pixels or `fill`.
  `bp apply` works out each region from `canvas` and `spacing` by fixed rules. Columns are equal
  and gaps are equal, each gap at least the gutter, every edge on the grid. Pixel heights are
  kept (rounded up to the grid). `fill` rows share the rest. A canvas the grid doesn't divide
  (1366x768) puts the leftover pixels in the right and bottom margins, and `apply` notes it.
  Guidelines with no canvas, or rows that don't fit, are refused with the numbers.
- Every shipped layout, the starter set and `template/layout.template.yaml` are rows layouts.
  Each is unit-tested at 1280x720, 1920x1080, 960x720, 1366x768, a 10px grid, zero spacing and
  more. **Probe 52** (an acceptance probe, built entirely by `bp apply`) put them in Desktop
  at 1920x1080, 1366x768 and 960x720. Desktop kept every page size and position byte for byte,
  and a KPI 208px wide still drew its goal line.
- **Breaking**: guidelines with no `canvas:` used to work with the shipped layouts, because the
  layout carried its own size. A rows layout takes its size from the guidelines, so `bp apply`
  now refuses and asks for `canvas.width` and `canvas.height`. The starter and example
  guidelines set both.
- **Deprecated**: a layout with `canvas:` and `regions:` of `x, y, w, h`. It still loads, and
  `bp apply` warns each time it uses one.
- **`bp layout convert <file or folder>...`** rewrites deprecated layouts as rows, only where the
  rows reproduce every region exactly on the layout's own canvas (with the guidelines' spacing;
  `--set` for other spacing). Otherwise it refuses, names the first region that would move, and
  writes nothing. It is also the MCP `layout` tool.
- **Scaffolds, so an agent spends its tokens on the page, not the file.** A layout row may
  suggest its visuals (`visual: table`, or `visual: [line, column]` per column); placement
  ignores it. **`bp spec new <file.yaml> [--layout NAME] [--page TITLE]`** writes a page spec
  skeleton: one visual per region in placement order, the suggested types, `region:` where a
  type isn't the row's default (a card in a KPI row), required slots empty and optional slots
  and options as comments. It never overwrites and prints what it wrote. An unfilled skeleton
  can't build: `bp apply` refuses an empty `type:` or slot as "empty" by name. **`bp layout new
  <name> --row role:height[xcolumns][:visual,...]`** writes a rows layout into
  `layouts.search_path` under its own name, after resolving it against the guidelines (rows
  that don't fit, or a taken name, write nothing), and prints its regions in pixels. Every
  shipped layout now suggests a type for each `main` region, and `bp describe` lists the
  suggestions. Over MCP: the new `spec` tool, and `rows` on the `layout` tool.
- `bp describe` gives each layout's `form` and `notes`, and its regions in pixels for the
  guidelines in force (`--set canvas.width=...` shows another canvas).
- **`bp apply --resize-pages`**: a page built at another canvas is resized to the guidelines'
  canvas. Its `page.json` changes only in `width`/`height`, and its Blueprint visuals are placed
  where the layout puts them at the new size, exactly as a fresh build would place them. Nothing
  is scaled. Hand-placed, ignored and dropped visuals stay where they are. A resize that would
  leave one of them outside the page is refused, and nothing is written. Without the flag, a
  size mismatch is still an error, and it now names the guidelines' canvas and the flag. Over
  MCP, it is the `apply` tool's `resize_pages`. **Probe 53** (acceptance, built entirely by
  `bp apply`) resized pages while Desktop had them open. Desktop drew them and saved them byte
  for byte, and showed the sizes as its own presets (16:9 1920x1080, 4:3 960x720).

## v0.12.0 (2026-11-19)

Tell the agent more, earlier: six fixes from a real run in which an LLM agent drove `bp` and
struggled. Nothing about what `apply` writes to PBIR changes (the golden outputs and probe
replays are unchanged).

- **`bp init [dir]`**: writes a starter set to edit. It holds guidelines with every core key
  commented, seven layouts the guidelines find, and a page spec. It never overwrites a file, and
  it suggests `git init` so changes can be undone. The files ship inside the package
  (`blueprint/starter/`, byte-identical copies of `template/` and `guidelines/layouts/`), so an
  installed `bp` has them, and the Windows exe too. Over MCP it is the `init` tool, which requires
  a folder.
- **`bp describe`'s model section**: each field's `data_type`, `sort_by` (a month column sorted
  by its number), `summarize_by` and `format_string`, as the TMDL writes them, and the model's
  relationships. A property the model doesn't set is an explicit `null`, never a missing key. It
  is structure only, read fresh: no data, no counts.
- **`bp describe --section NAME`** (repeatable): `spec`, `guidelines`, `types`, `layouts`, `model`,
  `pages`. The full output of a real model is about 45 KB; one section is 0.5-23 KB.
- **`bp check`**: a finding about the report's theme file says to run `bp theme`, because no
  spec can change a theme. `bp theme` clears every such finding (tested).
- **Where a spec ends**: `bp apply` notes when a visual summarises a column. That draws the plain
  total; year-over-year, % of total, running totals and Top N need a measure in the model, which
  Blueprint never creates. `bp describe` also notes a model with no visible measures.
- The "layouts.search_path is empty" error now points to `bp init`.

## v0.11.1 (2026-11-19)

Error handling only; no other behaviour change.

- A broken input file is a clear error (`bp: error: ...`, exit 2) instead of a Python
  traceback with exit 1, which the exit-code contract reserves for findings. This covers a
  custom visual contract (`--visuals` or `extensions.custom_visuals`) that isn't valid YAML,
  isn't UTF-8 or inherits an unknown type, and a `.pbip` passed as `--report` that isn't valid
  JSON.

## v0.11.0 (2026-11-19)

Blueprint as an MCP server, for any MCP client. No change to the core: guidelines keys, visual
contracts, the PBIR layer, layouts, validation and the manifest are as in 0.10.1, and a plain
`pip install blueprint-pbi` installs the same dependencies as before.

- **`bp mcp`**: every command as an MCP tool over stdio, through the optional extra
  `pip install "blueprint-pbi[mcp]"` (the official `mcp` SDK, 2.x). One tool per command
  (`describe`, `inspect`, `check`, `apply`, `fmt`, `theme`, `manifest`), every flag a parameter
  (a test fails if a new flag isn't one), and each tool returns exactly what the CLI prints,
  with its exit code: exit 1 from `check` is a result, exit 2 a tool error. Paths are made
  absolute and echoed in the result. A plain install never imports `mcp`.
- **Windows without Python**: the VS Code extension
  [Blueprint for Power BI](https://marketplace.visualstudio.com/items?itemName=gurdasss.blueprint-pbi)
  (`gurdasss.blueprint-pbi`, released separately on `ext-v*` tags) bundles a standalone `bp.exe`
  (PyInstaller: engine, interpreter and the MCP server in one file) and registers it as an MCP
  server for Copilot. It keeps a copy at a stable path for other MCP clients. CI builds the exe
  and checks it against the pip-installed `bp`, byte for byte, with no Python on PATH.

## v0.10.1 (2026-11-14)

Packaging only; no behaviour change. First release published to PyPI as `blueprint-pbi`:
`pip install blueprint-pbi` gives the `bp` command, the 18 visual contracts, `defaults.yaml`
and the vendored PBIR schemas, and nothing else. Release metadata (SPDX licence, classifiers,
keywords, project URLs) and a `MANIFEST.in` that keeps the test suite out of the sdist, since
it needs `fixtures/` and the probe evidence that a release artifact doesn't carry.

## v0.10.0 (2026-11-13)

The rest of a Power BI theme's colour palette, and the one piece of conditional formatting a
real-report survey justified. Every fact was verified in Desktop as a candidate and then accepted
from Blueprint's own output (probes 42-51).

- **Sentiment colours: `palette.good`, `palette.neutral`, `palette.bad`.** `bp theme` writes them
  as the theme's own top-level keys. A KPI draws `good` at or **at-or-above** its goal and `bad`
  below it; a KPI with no goal draws no sentiment colour at all. **Nothing was ever seen to draw
  `neutral`** — it is written and kept, but what reads it is still open (probes 42, 43).
- **Divergent colours: `palette.minimum`, `palette.center`, `palette.maximum`.** They go to the
  theme, which makes them the defaults of every conditional-format gradient a person adds in
  Desktop. A **saved** gradient stores plain hex and does not follow a later theme change, so a
  theme key alone can only change future gradients (probe 44).
- **A table column can ask for a gradient**: `{field: ..., aggregate: sum, gradient: 2|3}` writes a
  `FillRule` background built from those three colours, so a client's colours land in the visual
  itself. Re-applying after the guidelines change rewrites the stops in place; a gradient the spec
  stops asking for is left alone, the user's other `values` entries survive, and rebinding a field
  drops the gradient that named it. Declared per contract (`gradient: true` on a table's `columns`)
  and verified from `bp apply` in probe 45.
- **Structural colours: `palette.second_level`, `third_level`, `fourth_level`, `disabled_text`**,
  named as Power BI's *Customize current theme* dialog labels them (first-level is `palette.text`,
  background is `palette.background`). Measured, not guessed: `second_level` paints the secondary
  grey text, `third_level` a dropdown slicer's border, `fourth_level` a multi-row card's accent
  bars, `disabled_text` the Filters pane edge (probes 46, 48, 49).
- **`bp check` compares all of these with the report's theme** and names the client's key, not the
  theme's internal one. The colours also count as approved colours for the palette rule. A
  gradient's own colours inside a visual are still an unchecked "colour expression".

**Deliberately not added**, each because a probe showed there was nothing to promise: the five
structural keys `backgroundNeutral`, `foregroundNeutralLight`, `backgroundDark`, `tableAccent` and
`shapeStroke`. A gallery of every visual type Blueprint builds showed **zero** pixels of them, and
probe 50 then ruled out hover, selection, focus, a table style preset, an inserted shape and an
inserted button too.

**Format facts settled along the way**, now in `blueprint/pbir/schema.md`:

- `ThemeDataColor.ColorId`, open since probe 02, is resolved: **0 is a fixed white and 1 a fixed
  black** (not the theme's background and foreground), `n >= 2` is `dataColors[n-2]` for the
  **first eight** data colours only, and `Percent` is a signed RGB tint (probe 47).
- Power BI's **modern** structural names (`secondLevelElements`, ...) are read by Desktop, but it
  writes the **legacy** names back and the legacy value wins when a file holds both — which is why
  Blueprint writes the legacy form (probe 51).

**New probe tooling**, both standard-library or built-in only:

- `scripts/probe_pixels.py` — a PNG reader that samples a pixel or counts a colour across a
  capture, so "what does this theme key paint?" is answered by measurement rather than by eye.
- `scripts/hover_capture.ps1` — moves the real cursor, optionally clicks or sends Tab, then
  photographs the screen, because the Desktop bridge's page screenshot can never show a hover,
  selection or focus state.

## v0.9.0 (2026-11-11)

The options and hierarchy wells the core was still missing, each verified in Desktop as a
candidate and then accepted from `bp apply` (probes 37-40).

- **`pie` and `donut` take `labels` and `legend`.** Their `labels` carries **both** values
  (`"on"` and `"off"`), because Desktop's default on these two types is labels *on* — every
  other chart ships `"on"` alone. Probe 37.
- **`scatter` and `map` take `legend`**, including on the map, which renders through a different
  control and might have had its own properties. They deliberately take **no `labels`**: probe 38
  wrote that object on both and Desktop's save *deleted* it.
- **A matrix's `rows` and a slicer's `field` accept a model hierarchy** (`Table[Hierarchy]`),
  which every chart's category already did. Probe 39 recorded Desktop's two shapes, which differ:
  a matrix marks the first level active and writes an explicit `"active": false` below it, a
  slicer marks every level. `matrix.columns` still refuses one — no probe has put a hierarchy
  there. A contract says which it wants with `active_levels: first|all` on the slot.
- **Probe 40 is the acceptance half**: five pages where every visual, option and hierarchy came
  from a spec, with nothing patched. Desktop changed no option and no projection Blueprint wrote,
  `bp check` found nothing, and a re-apply over its save changed nothing at all. Every legend
  position drew on every type, including the cells the candidate probes never saw.

## v0.8.1 (2026-11-11)

A fix and a documentation pass. The fix changes behaviour, so it is worth a line even though
nothing it refuses was ever doing anything: a wrong `--visuals` path now says so.

- `--visuals DIR` refuses a directory that doesn't exist, naming the flag, the way
  `extensions.custom_visuals.search_path` already did. It used to load nothing and exit 0, so a
  path that had gone away — `blueprint/visuals/archive`, removed in v0.8.0 — looked like it
  still worked.
- The docs caught up to v0.8.0, where the archive's removal and the three new types had left
  claims that were no longer true: `template/visuals.md` described a core of seven with the rest
  "deferred", the README's probe range stopped at 31, and `blueprint/defaults.yaml` offered
  `custom_visuals` as a way to reach types that are core now.

## v0.8.0 (2026-11-11)

Every visual type a Desktop probe has verified is now core. **Breaking:**
`blueprint/visuals/archive/` is gone, so a guidelines file that opts into it fails (see below).

- **Three new visual types**: `scatter` (`category`, `x`, `y`, `size`, `legend`),
  `multi-row-card` (one `fields` well taking columns and measures mixed — a column makes one row
  per value) and `map` (`category`, `size`, `legend`). Verified in probe 34 and accepted from
  `bp apply` in probe 36. **`map` draws only where Desktop's "Map and filled map visuals"
  security setting is on**, which is off by default.
- **Every probe-verified visual type is core**, so a spec uses all 18 with no opt-in and
  `bp describe` lists them: `area`, `bar`, `card`, `column`, `donut`, `header`, `kpi`, `line`,
  `map`, `matrix`, `multi-row-card`, `pie`, `scatter`, `slicer`, `stacked-bar`, `stacked-column`,
  `stacked-column-100`, `table`. The archive was a holding pen for the v0.6 refactor, not a
  permanent split: its eight types were promoted in batches as their Desktop evidence was
  confirmed (slicer and matrix: probes 20-21; pie and donut: 08, 11, 22-24; area and the stacked
  charts: 22-24 and 35).
- `area`, `stacked-column`, `stacked-column-100` and `stacked-bar` gained the `labels` and
  `legend` options (positions and `off`) the core's charts already had, so all seven chart types
  behave alike (probe 35).
- Hand-built visuals are unaffected: the manifest has always named those by PBIR type and query
  role, whatever contracts are loaded.

### Breaking: `blueprint/visuals/archive/` is gone

Every type it held is core, so nothing needs the opt-in any more. `--visuals DIR` and
`extensions.custom_visuals.search_path` stay — they are for contracts of **your own** now.

**Upgrading:** a guidelines file or `.blueprint.yaml` that still points a `search_path` at
`blueprint/visuals/archive` now fails with `... is not a directory`. Delete that
`custom_visuals` entry; the types it used to load are in the core.

## v0.7.0 (2026-11-11)

What a core-20% audit of the codebase found and fixed. **Breaking twice:** a guidelines file with
a key Blueprint doesn't implement is now refused instead of loading, and `--grid` is gone.

- **Guidelines: a key outside the core is refused, not ignored.** `spacing: {margn: 16}` used to
  load with the default margin, so the file said one thing and `bp check` did another. Unknown
  keys and sub-keys are now an error naming the closest real key (`did you mean margin?`).
  `extensions:` stays open, so an extension's own keys still pass through untouched.
- **Layer 4 covers the whole guidelines file.** `--set KEY=VALUE` (repeatable, value read as
  YAML) on every command that reads guidelines — `check`, `fmt`, `apply`, `describe`, `manifest`,
  `theme` — instead of `--grid` on two of them. `--grid` is refused by name, with `--set
  spacing.grid=N` given as its replacement. `fmt` and `apply` now pass the same overrides to the
  manifest they rebuild afterwards, which silently used the un-overridden guidelines.
- Which query well carries Desktop's `"active"` flag is declared by each visual contract
  (`active: true` on the slot) instead of a table of visual-type names in core code. No output
  changes; a custom visual can now declare it without a code change, and core code no longer
  carries the shape of the archived types a client never opted into.
- `template/guidelines.template.yaml`, the annotated file a client starts from, was missing two
  implemented core keys (`page.title_region`, `palette.extra`).

### Upgrading from v0.6.x

- Run `bp check` once against each guidelines file you keep. A key Blueprint doesn't implement
  now fails with the closest real key named, where before it loaded and quietly did nothing.
- Replace `--grid N` with `--set spacing.grid=N`. It is refused by name, so nothing fails silently.

## v0.6.0 (2026-11-11)

The template rewrite: Blueprint's input files redone from the client's side. **Breaking:** the
guidelines schema changed, and the old keys are refused with the replacement named.

### Breaking: guidelines schema

- Core keys are `version`, `name`, `canvas` (width, height), `spacing` (`grid`, `margin`,
  `gutter`), `page`, `palette`, `typography` and `layouts`. Rule severities are baked into code.
- Retired keys: `grid.size` → `spacing.grid`; `canvas.margin`/`canvas.gutter` →
  `spacing.margin`/`spacing.gutter`; `grid.snap` (gone, `bp fmt` always snaps); `grid.max_resize`,
  `check.severity`, `check.decorative_types` → `extensions.*`.
- Typography roles are `page_title`, `visual_title` and `body`; `subtitle`, `callout` and
  `card_label` live under `extensions.typography`. `bold` is gone (a weight is part of the face
  name), which drops the check of a textbox run's own `fontWeight`.
- Opt-in settings live under `extensions:` (`severity`, `decorative_types`, `max_resize`,
  `typography`, `custom_visuals`). Findings and theme notes name the client's key.
- `bp describe` reports `spacing: {grid, margin, gutter}`.

### Visual types

- The core ships seven types: `header`, `card`, `kpi`, `column`, `line`, `bar`, `table`. The
  other eight (`pie`, `donut`, `slicer`, `matrix`, `area`, `stacked-column`,
  `stacked-column-100`, `stacked-bar`) are archived in `blueprint/visuals/archive/` and load only
  through `extensions.custom_visuals.search_path` or `--visuals DIR` on `apply`, `describe` and
  `manifest`. Their behaviour is unchanged.
- A visual contract can `inherits:` another; `bar` now inherits `column`.

### Specs

- A slot entry may be `{field, aggregate, format}`. `aggregate` (`sum`, `average`, `min`, `max`,
  `count`, `distinctcount`) summarises a column in the visual; `format` is a Power BI format
  string, written as given (probes 29 and 30).
- `sort: {by, direction}` per visual (probe 31). `by` must be a field the visual binds. A spec
  without `sort` leaves Desktop's or the user's sort alone; before, a user's sort was discarded
  when a re-apply changed the fields.
- `labels` and `legend` options now work on `bar` and `line` as well as `column` (probe 31).
- A Legend column on `column` and `bar` (`legend: "Sales[Region]"`), one column, with a
  drill-down allowed beside it. Several measures with it, or a second Legend column, are
  refused, as Desktop does (probe 32).
- `legend: off` on `column`, `bar` and `line` (`legend.show = false`). One option is one state:
  choosing it removes `position`, and choosing a position removes `show`.
- `totals: on|off` on `table` (`total.totals`; Desktop's default is on).
- Desktop accepts what `bp apply` writes for all of these, and keeps it through a refresh and save
  (probe 33, which also showed `legend: off` -> `top` on re-apply leaves the legend visible).

### Under the hood

- Probe replays and tests extended through probe 31 (687 tests). Apply's golden output is
  byte-identical to v0.5.1 apart from the version in the manifest.

## v0.5.1 (2026-11-10)

Fixes from an audit (fresh installs, a real report, fuzzing, Windows-style input, Desktop checks):

- Specs, guidelines and layouts in UTF-16 (Windows PowerShell 5's default) or with a BOM load;
  undecodable bytes are a clear error. They crashed with a traceback.
- Fuzzing found tracebacks on spec keys that are numbers or null, and on wrong-typed guidelines
  values; both are clear errors now (0 crashes in 6000 specs, 4800 guidelines, 1500 layouts).
- A field the model doesn't have gets a suggestion: the same name in the model's case, or close
  spellings (`no measure [total amount] … (did you mean [Total Amount]?)`).
- `bp describe` shows which slot lists exclude another slot (several measures with a Legend).
- `bp theme --replace-theme` works on a report with no base theme (Microsoft's Retail sample).
- The CI action: a notice when GitHub won't annotate every finding (10 errors and 10 warnings per
  step), and `reports` lines may be globs.
- The README's spec example used a `kpi-row` visual type that never existed; README specs and
  guidelines are now tested. The quick start's spec and `describe`'s example no longer leave a
  gap. Clearer messages for a spec marking several pages and for an empty layouts search path.

## v0.5.0 (2026-11-10)

- `line` and `area` take a drill-down of plain columns on `category`
  (`category: ["Sales[Country]", "Sales[Region]"]`), verified in Desktop (probe 27).
- Probe 27 also showed Desktop refuses a second Legend column on line and area charts ("too many
  columns in the Legend bucket"), so the Legend stays one column.
- A drill-down together with a Legend is allowed on line, area and the stacked charts (probe 28).
  Several measures together with a Legend stay refused: Desktop draws the same error.
- Chart option `legend: bottom` (probe 28, against a theme defaulting to Top).

## v0.4.0 (2026-11-10)

The first release, covering roadmap v0.1–v0.4: read, align, validate, generate and bind.

### Commands

- `bp inspect`: pages, visuals, IDs and positions (`--json`).
- `bp fmt`: snap visuals to the guidelines grid, idempotently. Skips `blueprint.ignore`
  visuals, grouped visuals and pages with no fixed size.
- `bp check`: validate against guidelines. Rules `bounds`, `grid`, `margin`, `gutter`,
  `overlap`, `page-size`, `density`, `palette`, `typography`, `title` and `format`
  (schema validation against vendored Microsoft schemas). Exit 0 clean, 1 failing findings,
  2 unreadable; `--strict`, `--json`, `--github`.
- `bp apply`: build or update pages from YAML page specs; several specs or folders at once,
  all checked before anything is written. Re-applying updates positions, titles, fields and
  options in place, and refuses to undo edits made in Desktop unless `--overwrite-edits`.
- `bp describe`: everything a spec writer (or an LLM agent) can use, in one call, including the
  model's fields in spec syntax (`--json`).
- `bp manifest`: the `.blueprint.manifest.json` handoff file, rebuilt from the report.
- `bp theme`: a custom theme from the guidelines (palette, text colour, title, callout and card
  label fonts), as overrides on the base theme.

### Visuals and bindings

- 15 visual types: card, column, bar, line, area, pie, donut, table, matrix, KPI (with target),
  slicer (list or dropdown), stacked column, 100% stacked column, stacked bar, and the page
  header textbox.
- Bindings: measures, columns, drill-downs, date columns and model hierarchies; several
  measures on column, bar and line values; chart options `labels` and `legend`.

### Layouts

- `standard-4-up`, `dashboard-6`, `kpi-row-plus-detail`, `grid-2x3`, `two-up` and `one-up`,
  all 1280×720 on the 8px grid. KPI rows are 160px.
- A spec visual's `region:` can override its type's role (cards in a KPI row).
- `bp apply` warns when a layout leaves a region empty and names the layouts that fit the spec
  with no gap. Layouts are never reflowed.

### CI

- A composite GitHub Action: `uses: gurdasss/blueprint@v0.4.0` runs `bp check` over one or
  more reports, annotating each finding on its `page.json` or `visual.json`, with each
  report's output in the job summary.

### Known limits

- PBIP projects in the PBIR format only (PBIR-Legacy is refused), with the TMDL model
  alongside; thin reports are out of scope.
- Open format questions (not yet used by the code) are listed in `blueprint/pbir/schema.md`.
