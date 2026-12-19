# PBIR format notes

Living record of what is **verified** about the on-disk format. Each entry says how it was
established. Anything not listed here is unverified: don't write code that depends on it.

Sources:
- **[sample]**: `samples/retail-analysis` (Microsoft "Retail Analysis Sample", saved as PBIP
  by Power BI Desktop **2.159.1231.0 64-bit (October 2026)**, 2026-11-08). Local only, not committed.
- **[learn]**: Microsoft Learn, "Power BI Desktop project report folder" (ms.date 2026-09-23).
- **[schema]**: vendored JSON schemas under `schemas/` (microsoft/json-schemas, MIT).

## File encoding

**Verified [sample], all 31 JSON files under the `.Report` folder:**

- UTF-8, no BOM. CRLF line endings throughout. No newline after the final `}`.
- Two-space indent, `"key": value`. Empty containers are written inline: `[]`, `{}`.
- Non-ASCII is written raw, not `\u`-escaped. No `\/` escaping.
- Floats are not Python-`repr` compatible. `9.7990430622009566` (17 significant digits)
  appears next to `643.9103869653768` (shortest round-trip). `jsonfmt` therefore keeps the raw text of every
  number it parses.
- `jsonfmt.load` → `jsonfmt.dumps` reproduces all 31 files byte-for-byte
  (`tests/test_jsonfmt.py`).

**Verified 2026-11-09, Desktop 2.159.1231.0 (by hand):** after `bp fmt` rewrote 17 `visual.json`
files with integer coordinates, the report opened in Desktop without errors. Saving
produced **no diff**: Desktop doesn't re-serialise unchanged files (README Q13), and it keeps
our integers (`"x": 640`) as written. This also confirms the writer's output is accepted
on load.

## What Desktop changes on its own when saving

**Verified 2026-11-09, Desktop 2.159.1231.0 (by hand):** the untouched sample was copied into a
git repo, opened, browsed, and saved. Desktop modified exactly two files:

- `definition/pages/pages.json`: `activePageName` became the page on screen at save time
  (`ReportSection` → `ReportSection3`). This is UI state: any save can change it. **Blueprint
  must never treat `activePageName` as owned**, and golden tests must not depend on it.
- `definition/report.json`: appended `"settings": {"useEnhancedTooltips": false}`. Desktop
  adds a default setting that was missing from the older file. Expect similar one-off
  upgrades the first time Desktop saves an older report.

Probe 02's first save (no edits) rewrote, by mtime, every report- and model-level file
(`.pbip`, `.platform`, `definition.pbir`, `report.json`, `pages.json`, all TMDL,
`.pbi/*`), but **no `page.json` or `visual.json`**. Only `pages.json` and `report.json`
changed in content. So Desktop rewrites per-page and per-visual files only when they change.

Both rewritten files still use CRLF line endings with no trailing newline. `jsonfmt`
round-trips both byte for byte, and both validate. **New keys go in Desktop's own
order, not at the end:** in probe 01, `settings` was inserted *before* an existing
`annotations` key. So anything Blueprint adds to a document that Desktop also writes may
move on Desktop's next save. That's churn but not breakage, since Desktop never drops the key.
Git prints `^M` only on *added* lines, which is a display artefact; `git config
core.whitespace cr-at-eol` hides it.

## Report folder

**Verified [sample]:**

```
<Name>.pbip                       {"version":"1.0","artifacts":[{"report":{"path":"<Name>.Report"}}],"settings":{...}}
<Name>.Report/
  .pbi/localSettings.json         per-user, gitignored (contains a securityBindingsSignature)
  .platform                       $schema gitIntegration/platformProperties/2.0.0; config.logicalId is a GUID
  definition.pbir                 {"version":"4.0","datasetReference":{"byPath":{"path":"../<Name>.SemanticModel"}}}
  StaticResources/RegisteredResources/<files>
  definition/
    version.json                  versionMetadata/1.0.0, "version": "2.0.0"
    report.json                   report/3.3.0: theme, resourcePackages, report-level objects
    pages/pages.json              pagesMetadata/1.1.0: pageOrder[], activePageName
    pages/<page>/page.json        page/2.1.0
    pages/<page>/visuals/<visual>/visual.json   visualContainer/2.14.0
<Name>.SemanticModel/             TMDL under definition/; .pbi/cache.abf (9.7 MB, gitignored)
```

- The sample's `definition.pbir` has **no `$schema`** key. The [learn] example has one.
- PBIR-Legacy (`definition.pbir` version `"1.0"`, or no `definition/` folder) is refused by
  the reader.

## Names and IDs

- **[learn]:** names must be word characters or hyphens. Desktop silently ignores files or folders
  whose names don't comply. New objects get 20-character hex IDs (`90c2e07d8e84e7d5c026`).
- **[schema]:** page `name` and visual `name` have `maxLength: 50`.
- **[sample]:** reports converted from older files keep legacy names: pages
  `ReportSection`, `ReportSection2`; visuals `VisualContainer`, `VisualContainer1`, …
  Folder name == `name` property in every case. Readers must not assume hex IDs.

**README Q4:** Desktop gives new objects 20 hex characters, and accepts Blueprint's derived 20-hex
names (probe 05, below).

## Pages

**Verified [sample] + [schema]:**

- `page.json` required keys: `$schema`, `name`, `displayName`, `displayOption`.
- `width`/`height` are required unless `displayOption` is `DeprecatedDynamic`.
  `ReportSection2` in the sample is `DeprecatedDynamic` and has no size.
- Page order comes from `pages.json` `pageOrder`, which lists folder names.

**Open (Q2/Q3/Q5):** does a page folder that is missing from `pageOrder` still appear in
Desktop?

### Page sizes Blueprint chose (probe 52)

**Verified 2026-11-28, probe 52** (`scripts/probe_canvas_sizes.py`, acceptance probe, built
entirely by `bp apply` on fixture 02; evidence `docs/probes/52-canvas-sizes.diff`; captures in
`blueprint-probes\_screenshots\52\`). Six pages from unchanged rows layouts
(`kpi-row-plus-detail`, `dashboard-6`), each built with `--set canvas.width/height` at
1920x1080, 1366x768 or 960x720 (grid 8, margin 16, gutter 16).

- **Desktop keeps a page size it didn't choose, byte for byte**, including 1366x768, which the
  8px grid doesn't divide (S1, S4). Canvas settings on that page show **Type: Custom, 1366 x
  768**. The save touched no `page.json` and no `visual.json`: every size and every position
  Blueprint worked out survived as written. It changed only `pages.json` `activePageName` and
  `report.json`. In `report.json` it bumped `$schema` 3.3.0 -> 3.4.0 and added a top-level
  `"linguisticSchemaSyncVersion": 2`, which the vendored 3.3.0 schema doesn't know (`check`
  gives its usual single per-file warning for an unvendored minor version). Neither was predicted,
  and neither concerns page size.
- **Regions drew cleanly on every canvas (S2, S3).** At 448px (1920 wide) and 320px (1366 wide) per
  KPI, and at **208px** (960 wide, four KPIs), each KPI drew its value, its goal line ("Goal: 300
  (+0%)") and its trend, and each titled card drew its title and label at the 160px KPI-row
  height. The only text Desktop shortened is a KPI's automatic subtitle ("Total Amount and
  Tota…", with an ellipsis). So the KPI row needs no width floor down to 208px. Whether Desktop shrank the value's font (S3's
  second half) can't be told from a capture.
- **Re-apply and check (S5):** each spec re-applied at its own canvas gives "No changes", and `bp
  check` at that canvas finds nothing on those pages' visuals.
- Seen, not predicted, not Blueprint's: Canvas settings showed **Vertical alignment: Middle** on
  a page whose `page.json` sets none, while `report.json` has `objects.section.verticalAlignment =
  'Top'`. Blueprint writes neither. Not investigated.

### Resizing a page Blueprint built (probe 53)

**Verified 2026-11-28, probe 53** (`scripts/probe_resize_pages.py`, acceptance probe, built
entirely by `bp apply` on fixture 02; evidence `docs/probes/53-resize-pages.diff`; captures in
`blueprint-probes\_screenshots\53\`). Two pages were built at 1280x720 and opened in Desktop.
With the report still open, `bp apply --resize-pages` rewrote **Grow** to 1920x1080
(`dashboard-6`) and **Shrink** to 960x720 (`kpi-row-plus-detail`): each `page.json` changed only
in `width`/`height`, and each Blueprint visual was re-placed. Desktop reloaded it through the
bridge and the user saved.

- **Desktop takes a changed size on an existing page** (R1). Canvas settings show Grow as **Type
  16:9, "1920 x 1080 (Full HD)"** and Shrink as **Type 4:3, "960 x 720 (Power BI)"**. A size
  that matches a preset shows as that preset, with no other key written; 1366x768 (probe 52)
  shows as Custom the same way.
- The re-placed visuals drew where Blueprint put them, and Desktop didn't scale or move them (R2).
  Shrink's 208px KPIs drew their goal line, as in probe 52.
- **The save kept both `page.json` files and every `visual.json` byte for byte** (R3). It changed
  only `pages.json` `activePageName` and `report.json`, the same `$schema` 3.4.0 and
  `linguisticSchemaSyncVersion` change as probe 52's save.
- Re-applying at the new canvas gives "No changes" with and without `--resize-pages`, and `bp check`
  finds nothing on either page (R4).

## Visuals

**Verified [sample] + [schema] (visualContainer 2.13.0):**

- Required: `$schema`, `name`, `position`. `additionalProperties: false`, so unknown
  top-level keys are schema errors.
- `position`: `x`, `y`, `z`, `width`, `height` (+ optional `tabOrder`). Unit is page pixels.
  Values may be non-integral.
- Optional top-level: `visual`, `visualGroup`, `parentGroupName`, `filterConfig`,
  `isHidden`, `annotations`, `howCreated`.
- `visual.visualType` is the type string. Seen in the sample: `areaChart`, `card`, `clusteredColumnChart`,
  `columnChart`, `image`, `lineChart`, `map`, `pieChart`, `scatterChart`, `slicer`, `textbox`.
- Title: `visual.visualContainerObjects.title[0].properties.text.expr.Literal.Value`, a
  single-quoted literal, e.g. `"'Total Sales Variance by …'"`.
- `annotations`: `[{"name": str, "value": str}]`, no other keys. Blueprint uses
  `blueprint.ignore` = `"true"` for the escape hatch.

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 01** (`scripts/probe_annotations.py`; evidence
`docs/probes/01-annotations-desktop-save.diff`). This answers README Q14:

- Annotations survive a Desktop save at **report, page and visual level**, including on
  a visual Desktop *rewrote* because the user moved it. Values and order are unchanged.
- Desktop rewrites only the visual that was edited. The other 16 files Blueprint wrote were left
  byte-identical, so integer coordinates stay integers until a human drags that visual.
- Dragging a visual in Desktop rewrites **all four** of x/y/width/height with
  sub-pixel floats (`912` → `911.63049495393955`), even though only the position was
  meant to change. This is the drift `bp fmt` exists to undo; a dry run snaps it back to the
  exact pre-drag values.
- Desktop keeps files it doesn't know in the `.Report` folder (`.blueprint.yaml` survived).

**Open:** does copy/paste of a visual keep its annotations, and what name does the copy
get? (Probe 01 step 4 was not done.) Grouped visuals' positions: settled by probe 57, below
("Groups, probe 57").

## Groups, probe 57

**Verified 2026-12-13, probe 57** (`scripts/probe_visual_groups.py`; evidence
`docs/probes/57-visual-groups.diff`, fixture 02, by hand: `bp apply` built one page of six
visuals, A to F, and the user grouped, moved, nested, renamed, hid and resized groups in Desktop;
all content invented). None of the three samples has a group (0 of 78 visuals).

- **Grouping** (C and D) added one visual folder: `visualGroup: {displayName: "Group 1",
  groupMode: "ScaleMode"}`, no `visual`, and a `position` that is the children's **bounding box**
  (C at 864,96 and D at 16,408, each 400x296, gave 16,96 1248x608), with `z` and `tabOrder` one
  above the page's highest (6001). Each child gained `parentGroupName` (the folder name) and kept
  its annotations, bindings and size (P1).
- **A child's position is relative to its group's top-left corner** (P2, the question the probe
  existed for): C became 848,0 and D 0,312. Moving the group rewrote **only the group's**
  position (P3); the children's offsets were unchanged. The drag also changed the group's size
  by under a pixel (1248x608 to 1247.35x607.89), as any drag does (probe 01).
- **Nesting** (the group with A) added `Group 2` around both; `Group 1` gained `parentGroupName`
  and a position relative to `Group 2` (16.93,0.06), A became 0,0, and C and D stayed relative to
  `Group 1` (P4). `Group 2` was 1264.28 wide from x 16, so 0.28px outside the 1280 page: Desktop
  doesn't clamp a group's box.
- **Renaming** changed only `displayName` (`"Pair"`). **Hiding** the outer group wrote
  `isHidden: true` on that group only, its children untouched; showing it removed the key (P5).
- **Resizing** `Pair` in `ScaleMode` rewrote its size and **scaled its children's positions and
  sizes** (400x296 to 324.77x196.43, sub-pixel floats); the outer group's box shrank to fit too
  (P6).
- **P7 partly failed:** groups carry `z` and `tabOrder` like any visual, but Desktop dropped
  `tabOrder` from the moved group and its children (step 03) and renumbered every visual's `z`
  and `tabOrder` on the page in later steps. Neither is a Blueprint field.
- Clicking charts with the Filters pane in some state added or removed Desktop's automatic
  filter cards on some visuals (probe 55's habit); not group related.
- `bp check` found no `format` problem in any group's file (P8).
- **What it means for Blueprint:** a visual's page position is its own plus every enclosing
  group's offset (`model.Page.page_rect`). A Blueprint visual a user put in a group is placed by
  the group now: `apply` leaves its position alone and says so, because writing the layout's
  page coordinates there would move it out of the group by the group's offset (before probe 57
  it did). `check` and `apply --snap` still skip grouped visuals.

**Open:** a group's `objects` (background), ungrouping, copy-paste of a group, `ScrollMode`.

## Spec groups accepted, probe 58

**Verified 2026-12-13, probe 58** (`scripts/probe_accept_groups.py`; evidence
`docs/probes/58-accept-groups.diff`, fixture 02, an **acceptance** probe: `bp apply` wrote both
groups from a spec's `group:`; all content invented). Page Grouped (`grid-2x3`): `banner` (header
and card A, 16,16 1248x376) and `pair` (C, D, E, 16,96 1248x608, covering B and F).

- **Step 01 (refresh and save) rewrote no visual file** (P2): both group containers
  (`visualGroup`, `ScaleMode`, position, the `blueprint.group` annotation) and every child's
  `parentGroupName` and relative position were kept byte for byte. Every visual drew in its
  region and the Selection pane showed both groups by name (P1; the user reported nothing
  different).
- **Step 02 (drag `pair`)** rewrote only `pair`'s file: its position (by about 15px, and its size
  by under 1.4px), `tabOrder` dropped, and **the `blueprint.group` annotation kept** (P3), the
  one fact no earlier probe had shown for a group container. C, D and E were untouched.
- **The re-apply** (E taken out of `pair` in the spec) put `pair` back at 16,96 1248x608 and
  moved E to its page position 440,408 without `parentGroupName` (P4). Desktop reloaded and drew
  it; **step 03 changed only E's automatic filter cards** (Desktop's habit once a visual is
  clicked, probe 55), and a re-apply after it changes nothing (P5).
- `bp check` found nothing on page Grouped at any step (P6): visuals in Blueprint's groups are
  checked where they are on the page.

## Colours, fonts and theme

**Verified [sample]:** colour and font values come in at least two encodings:

- **Textbox text runs**: plain strings in
  `visual.objects.general[0].properties.paragraphs[i].textRuns[j].textStyle`, e.g.
  `{"fontFamily": "Segoe UI Light", "fontSize": "28pt", "fontStyle": "normal",
  "fontWeight": "normal"}` and `{"fontSize": "15pt", "color": "#2da2bf"}`. Font size is a
  string with a `pt` unit. Hex can be lowercase. `"fontFamily": "Heading"` appears too and is
  presumably a theme font token (unverified).
- **Formatting objects** (`objects` / `visualContainerObjects`): expression literals, e.g.
  title colour `fontColor = {"solid": {"color": {"expr": {"Literal": {"Value": "'#000000'"}}}}}`
  and the same shape for `visualContainerObjects.background[0].properties.color`. The hex is
  inside a single-quoted literal.
- **Theme:** `report.json` `themeCollection.customTheme = {"name": "Concourse", "type":
  "RegisteredResources", …}`, but **no theme file exists** in `StaticResources` and none
  is listed in `resourcePackages`. Desktop opens the report anyway, so a referenced theme
  can be missing. A palette check can't assume the theme's colours are readable.

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 02 phase 1** (`scripts/probe_formatting.py`;
evidence `docs/probes/02-formatting-phase1.diff`, redacted). One step per visual. Each
step rewrote only its own file:

| Step | Where it landed | Encoding |
|---|---|---|
| Custom hex data colour (single-series column chart) | `visual.objects.dataPoint[0].properties.fill` | `{"solid":{"color":{"expr":{"Literal":{"Value":"'#E15759'"}}}}}`, no `selector`, so it applies to the whole series |
| Theme colour on ONE pie slice | `visual.objects.dataPoint[0]` | `fill.solid.color.expr = {"ThemeDataColor":{"ColorId":2,"Percent":0.4}}` plus `selector.data[0].scopeId.Comparison` (`Left`: column ref, `Right`: `Literal` **category value from the data**) |
| Title font size, bold, colour | `visual.visualContainerObjects.title[0].properties` | `fontSize = Literal "18D"`, `bold = Literal "true"`, `fontColor` = hex literal as above |
| Card callout size + theme colour | `visual.objects.labels[0].properties` | `fontSize = Literal "28D"`, `color.solid.color.expr = {"ThemeDataColor":{"ColorId":0,"Percent":-0.1}}` |
| Page canvas background | `page.json objects.background[0].properties.color` | hex literal. `transparency` 0% was **not** written (default values are omitted) |
| Theme colour on textbox text | `…paragraphs[0].textRuns[0].textStyle` | **resolved to plain hex** `"color": "#f7c1a4"`; the theme reference is lost. Desktop also **dropped** `fontStyle`/`fontWeight: "normal"` from the run |

What follows for a palette or typography check:

- **Three colour forms:** a hex `Literal` inside `…solid.color.expr`; a theme reference
  `ThemeDataColor {ColorId, Percent}` (a shade, where `Percent` is lighter > 0 and darker < 0);
  and a plain hex string in textbox `textStyle.color`. Textbox colours chosen from the theme
  are stored as their resolved hex, which may be a *shade* that isn't in any palette list.
- Colours are found by **shape** (`solid.color.expr`), under many property names (`fill`,
  `color`, `fontColor`, `background.color`). A walker shouldn't hard-code property names.
- Formatting-object numbers are typed literals: `"18D"` (pt, double). Textbox sizes are
  `"28pt"` strings. Booleans are `"true"`/`"false"`. Strings are `"'…'"`.
- The title font family (set to Segoe UI) was **not written**, presumably because it
  equals the default. Default-valued properties are omitted, so a missing key means "theme or
  default", not "unset".
- **Per-category formatting puts data values in report files** (`'<value>'` in the
  selector). This confirms Learn's warning. Fixtures and committed evidence must be redacted.
- Mapping picker grid positions to `ColorId`/`Percent`: settled in probe 47 (see there). Probe 03's
  "1st column, 1st row gave `ColorId 0, Percent -0.1`" fits it: column 1 is white and `-0.1` a darker shade.
- Map visuals were unavailable in this Desktop (step 7 skipped). Desktop didn't rewrite
  or convert the existing map `visual.json` files.

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 02 phase 2** (evidence
`docs/probes/02-formatting-phase2-theme.diff`). Switching to the built-in "Dark" theme
("Classic" isn't offered in this version):

- Only `report.json` changed. **No `visual.json` was rewritten.** Theme references
  (`ThemeDataColor`) stay as they are and resolve against the new theme, while hex literals
  (and textbox hex) stay fixed.
- `themeCollection` has two layers: `baseTheme` (`Fluent2-CY26SU10`, type
  `SharedResources`) and `customTheme` (`ReportThemeDark`, type `SharedResources`, which
  replaced `Concourse`/`RegisteredResources`). Both gain `reportVersionAtImport`
  `{"visual":"2.14.0","report":"3.4.0","page":"2.3.1"}`. Note that `report` 3.4.0 is
  newer than the file's own `$schema` (3.3.0).
- Desktop **copies the theme files into the report**:
  `StaticResources/SharedResources/BaseThemes/Fluent2-CY26SU10.json` and
  `…/BuiltInThemes/ReportThemeDark.json`. It registers them in `resourcePackages` as package
  `SharedResources` with items `{name, path, type: "BaseTheme" | "CustomTheme"}`. A theme
  file's location is `StaticResources/<package name>/<item path>`.
- Theme files are standard Power BI theme JSON with no `$schema`: `dataColors` (32 in the base
  theme, 31 in Dark), `foreground`, `background`, `tableAccent`, `good`/`bad`/`neutral`,
  `textClasses` (`callout`, `title`, `header`, `label` with `fontSize`, `fontFace`, `color`)
  and `visualStyles`. The custom theme overrides the base theme: Dark's `textClasses` set
  only `color`. They're written in Desktop's JSON format, so `jsonfmt` round-trips them byte for
  byte, which means they could be patched like any other file.
- Earlier finding still stands: the sample's original `Concourse` theme had no file. A theme
  reference whose file is missing must be reported, not assumed.

**Settled in probe 47:** `ThemeDataColor.ColorId` 0 is a fixed white and 1 a fixed black (not the
theme's `background`/`foreground`), and `n >= 2` is `dataColors[n-2]` up to `ColorId 9`; `Percent` is
an RGB tint (details under probe 47). A check that only needs "is this a theme reference" doesn't
depend on any of it.

## Typography

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 03 phase 1** (`scripts/probe_typography.py`;
evidence `docs/probes/03-typography-phase1.diff`). One visual per step. Each step rewrote only
its own file:

| Step | Stored as |
|---|---|
| Title font **Segoe UI Semibold**, size 14 | `title.fontFamily = Literal "'''Segoe UI Semibold'', wf_segoe-ui_semibold, helvetica, arial, sans-serif'"`, `fontSize = Literal "14D"` |
| Title font **Arial**, size untouched | `title.fontFamily = Literal "'Arial'"`, **no `fontSize` written** |
| Subtitle on, "Probe subtitle", size 12 | `visualContainerObjects.subTitle[0].properties` = `show "true"`, `text "'Probe subtitle'"`, `fontSize "12D"` |
| Title on, "Probe title", **Segoe UI**, size 12 | `title.text` and `fontSize "12D"` only: **no `fontFamily`, no `show`** |
| Textbox **Arial 20 Bold Italic** | `textStyle = {"fontWeight": "bold", "fontFamily": "Arial", "fontStyle": "italic", "fontSize": "20pt"}` |
| Textbox **Segoe UI** (no theme font was offered) | `textStyle = {"fontFamily": "Segoe UI", "fontSize": "28pt"}` |

What follows for a typography check:

- **A weight is a font face, not a property.** "Semibold" is the family name `Segoe UI
  Semibold`. `bold` is a separate on/off (`Literal "true"`, seen in probe 02) and textbox
  `fontWeight: "bold"`.
- **Formatting-object `fontFamily` is a CSS font stack inside a single-quoted literal**, with
  `''` escaping quotes inside it. The first family in the stack is the face. Plain names
  can be bare: `'Arial'`.
- **Textbox `fontFamily` is a plain name** (`"Arial"`, `"Segoe UI"`), and sizes are `"20pt"`
  strings. Formatting-object sizes are `"14D"` literals (pt).
- **Default values are omitted.** Choosing Segoe UI for a title wrote no `fontFamily`.
  Turning a title on wrote no `show`. A size the user *sets* is written even if it might equal
  the default. A missing key means "theme or default", not a violation.
- Desktop **drops `fontStyle`/`fontWeight: "normal"`** and **reorders keys** in a textbox
  run it rewrites.
- **Theme font tokens:** this Desktop offered none in the textbox font list. The sample's older
  `"fontFamily": "Heading"` stays unexplained; treat unknown families as unresolved, not as
  violations.
**Verified 2026-11-09, probe 03 phase 2** (evidence `docs/probes/03-typography-phase2.diff`):

- Card callout font (step 4 redone; DIN wasn't offered, so Arial was used) is
  `visual.objects.labels[0].properties.fontFamily = Literal "'Arial'"`, the same literal form as titles.
- Desktop's **theme "Update" prompt** (shown under *Customize current theme* as new theme defaults
  being available) added `themeCollection.baseTheme = {"name": "Fluent2-CY26SU10", "type":
  "SharedResources", …}` to `report.json` **without copying the theme file or adding a
  `resourcePackages` entry**. When switching to the built-in Dark theme (probe 02), Desktop did copy both. So
  a built-in (`SharedResources`) theme can be referenced with no file in the report, and Desktop
  resolves it from its own install. "Theme file missing" is therefore normal for built-in themes. It is not
  corruption.
- *Customize current theme* → Text changes (General Segoe UI 11, Title Segoe UI Semibold 16)
  **did not persist** on a report whose custom theme (`Concourse`) has no file. Where a
  customised theme's text classes are saved was answered in phase 3 below.

**Verified 2026-11-09, probe 03 phase 3** (evidence `docs/probes/03-typography-phase3.diff`).
Switching to the built-in **Bloom** theme and then *Customize current theme* → Text (General
Segoe UI 11, Title Segoe UI Semibold 16):

- A **customised theme is saved as a new custom theme file**:
  `StaticResources/RegisteredResources/Bloom03249907182487033.json` (base name plus a generated
  number). `report.json` sets `customTheme = {"name": "Bloom03249907182487033.json", "type":
  "RegisteredResources"}` (the *name* includes `.json`) and adds a `RegisteredResources` item
  `{name, path, type: "CustomTheme"}`. The **base theme file was embedded this time**
  (`SharedResources/BaseThemes/Fluent2-CY26SU10.json`) with its `resourcePackages` entry.
- The file stores **only the overrides on top of the base theme**: `name: "Bloom"`, `dataColors` (480
  entries), `tableAccent`, `maximum`/`center`/`minimum`, `visualStyles`, and `textClasses`
  `{"label": {"fontSize": 11}, "title": {"fontFace": "'Segoe UI Semibold', wf_segoe-ui_semibold,
  helvetica, arial, sans-serif", "fontSize": 16}}`. This confirms the layering: custom fields override
  base fields. Values equal to the base (label font Segoe UI) are omitted.
- **"General" in the UI is `textClasses.label`**, and "Title" is `textClasses.title`.
- **Theme `fontFace` comes in two forms:** a plain name in the base theme (`"Segoe UI Semibold"`,
  `"DIN"`) and a CSS font stack in the customised theme. Neither is wrapped in quote characters the
  way formatting-object literals are. The first family in the stack is the face.
- The file is 3.2 MB in Desktop's JSON format and round-trips through `jsonfmt`.

### The new card (`cardVisual`)

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 07** (`scripts/probe_card_fonts.py`; evidence
`docs/probes/07-card-fonts.diff`, fixture 02's card "Total", all content invented). Desktop's
sections are *Callout value* and *Category label*.

| Change in Desktop | Written to `visual.json` (`visual.objects`, unless noted) |
|---|---|
| Nothing (defaults shown: value Segoe UI Semibold 21 #242424, label Segoe UI 12 #616161) | nothing in the card |
| Callout value **Arial, 28, Bold, #E15759** | `value = [{"properties": {"fontFamily": Literal "'Arial'", "fontSize": Literal "28D", "bold": Literal "true", "fontColor": {"solid": {"color": hex literal}}}, "selector": {"id": "default"}}]` |
| Category label size **14** | `label = [{"properties": {"fontSize": Literal "14D"}, "selector": {"id": "default"}}]` |
| Title size **16** | `visual.visualContainerObjects.title[0].properties.fontSize = Literal "16D"`, as on every other visual |

What follows:

- **The callout value is `objects.value`** (not `labels`, as on the legacy `card`), with the same
  literal forms as titles. Bold is a separate `bold` property, as it is for titles. It doesn't change the face.
- **Each entry has a `selector` of `{"id": "default"}`**. The theme writes the same tag as
  `"$id": "default"`. Other selectors (presumably per measure) were not observed.
- **Defaults come from the theme:** the base theme's `visualStyles.cardVisual["*"].value` is
  `[{"$id": "default", "textClass": "callout"}]`, and the shown value matches `textClasses.callout`
  exactly (21, Segoe UI Semibold, #242424). `visualStyles.cardVisual["*"].label` sets `fontSize: 12`,
  `textClass: "label"`, `fontColor: foregroundNeutralSecondary` (#616161). That outranks
  `textClasses.label` (10.5), which is the same layering as titles in probe 06.
- Colours are found by shape (`fontColor.solid.color.expr`), so the palette rule already covers them.
- The typography role `card_label` covers `objects.label`. Its theme default is read from
  `visualStyles.cardVisual["*"].label[0]` over `textClasses.label`.
- **Verified, probe 15** (`scripts/probe_card_theme.py`; evidence `docs/probes/15-card-theme.diff`):
  a custom theme entry `visualStyles.cardVisual["*"].label = [{"$id": "default", "fontSize": 14,
  "fontFamily": "'Arial', helvetica, arial, sans-serif"}]` made Desktop show the Category label in
  Arial 14. The entry **merges with the base one key by key**: the label stayed above the value, in grey
  (#616161), and the card kept its rounded border, all from the base theme. Other visuals were
  unaffected (the column chart's axis labels stayed Segoe UI). Desktop's open and save changed no file,
  the theme included. **Open:** the label's `bold` in a theme, and the legacy `card`'s category label.
- **A custom theme's `textClasses.callout` reaches the card's value (probe 15).** `bp theme` with
  `callout: {font: Segoe UI Light, size: 32}` made Desktop show the value in Segoe UI Light 32.
- Step 1, an open and save with no changes, also rewrote unrelated state. A slicer projection's
  `active` went from `true` to `false`, and `report.json` gained `objects.outspacePane[0].expanded =
  false`, recording the collapsed Filters pane. That's view state Desktop persists on save.

## Creating pages and visuals

**Verified 2026-11-09, Desktop 2.159.1231.0, probe 04** (`scripts/probe_apply.py`; evidence
`docs/probes/04-apply-from-scratch.diff`, one commit per step, all content invented). This answers
README Q1–Q3 and Q5–Q11. Every file Desktop wrote validates and round-trips through `jsonfmt`.

### A new report (Q1)

- Files: `Fixture.pbip`, `.gitignore` (Desktop writes one that ignores only
  `**/.pbi/localSettings.json` and `**/.pbi/cache.abf`), `Fixture.Report/{.platform,
  definition.pbir, definition/{version.json, report.json, pages/pages.json,
  pages/<id>/page.json}, StaticResources/SharedResources/BaseThemes/Fluent2-CY26SU10.json}`, and
  `Fixture.SemanticModel/{.platform, definition.pbism, diagramLayout.json, .pbi/editorSettings.json,
  definition/{database,model}.tmdl, definition/cultures/<locale>.tmdl}`. The culture file is
  named after the Desktop locale (`en-IN` here).
- **The default canvas is 1920×1080** (`displayOption: FitToPage`), not 1280×720.
- `report.json` embeds the base theme file and its `resourcePackages` entry, sets
  `objects.section.verticalAlignment = 'Top'`, and has `settings` `{useStylableVisualContainerHeader,
  exportDataMode: "AllowSummarized", defaultDrillFilterOtherVisuals, allowChangeFilterTypes,
  useEnhancedTooltips, useDefaultAggregateDisplayName}` (all `true` except `exportDataMode`).
- `definition.pbir` has no `$schema`, even in a new report.

### IDs (Q4, partly)

- Pages, visuals and **filters** (`filterConfig.filters[].name`) all get **20 lowercase hex
  characters** (`6a692d13619c1d4c0146`). They look random. A pasted visual gets a new ID, and
  so does each of its filters.
- Desktop **accepts Blueprint-generated names** (deterministic, still 20 hex) for new objects:
  see probe 05 below.

### Pages (Q2, Q3, Q5)

- **Add:** a new folder `pages/<id>/page.json` with exactly `$schema`, `name` (= the folder),
  `displayName` (`"Page 2"`), `displayOption`, `height`, `width`. **`pages.json` is updated** too:
  the ID is appended to `pageOrder` and `activePageName` is set to the new page. A page folder
  on its own is therefore not enough: `bp apply` must update the registry.
- **Rename:** `displayName` only. The ID and folder stay the same.
- **Reorder:** `pageOrder` only. Folder names never imply order.
- **Delete:** the page folder is removed and its ID is removed from `pageOrder`. `activePageName`
  was left alone (another page was active).

### Visuals (Q6–Q11)

- **Add:** a new folder `visuals/<id>/visual.json`. No other file changes, except
  `activePageName` following the page on screen.
- **Defaults:** a new card is placed at `x 10, y 0`, size `280×280`; a column chart is `696×329`.
  `z` and `tabOrder` are the next integer on the page (0, 1, 2, …).
- **The card type is `cardVisual`** (the newer card), with its field in role **`Data`**. Older
  reports use `card` with role `Values`. The typography `callout` role covers `card` `labels`
  and `cardVisual` `value` (probe 07).
- Desktop adds the following to every bound visual: `query.sortDefinition` (`isDefaultSort: true`;
  descending on the measure for the card, ascending on each category level for the chart),
  `visual.drillFilterOtherVisuals: true`, and **`filterConfig.filters`**, one per bound field
  (`type: "Advanced"` for a measure, `"Categorical"` for a column), each with its own 20-hex
  `name`.
- **Bindings (Q9):** `{"field": {"Measure"|"Column": {"Expression": {"SourceRef": {"Entity":
  "<table>"}}, "Property": "<name>"}}, "queryRef": "<table>.<name>", "nativeQueryRef": "<name>"}`.
  Category columns also have `"active": true`.
- **Drill-down (Q11):** an **ordered list of projections in one role** (`Category`: Country,
  then Region). The order is the hierarchy. `sortDefinition` has one entry per level.
- **Field wells (Q10):** column chart roles are `Category` and `Y`; the card's is `Data`.
- **Title (Q8):** `visualContainerObjects.title[0].properties` = `show "true"` + `text
  "'Total'"`.
- **Pie, table and KPI (probe 08):** verified 2026-11-09, Desktop 2.159.1231.0
  (`scripts/probe_pie_table_kpi.py`; evidence `docs/probes/08-pie-table-kpi.diff`, fixture 02,
  all content invented). Each type was added on a new page with no other changes:

  | Desktop name: wells | `visualType` | `queryState` roles | Added by Desktop |
  |---|---|---|---|
  | Pie chart: Legend, Values | `pieChart` | `Category` (column, `"active": true`), `Y` (measure) | `sortDefinition` descending on the measure, `drillFilterOtherVisuals` |
  | Table: Columns | `tableEx` | `Values`: columns and measures mixed in one role, in well order, **no `active`** | `drillFilterOtherVisuals` only (no sort) |
  | KPI: Value, Trend axis, Target | `kpi` | `Indicator` (measure), `TrendLine` (column, **no `active`**) | `drillFilterOtherVisuals` only (no sort) |

  - **`"active": true` belongs to `Category` projections only** (column chart, probe 04, and pie).
    A table's or KPI's column projections don't carry it.
  - **Reordering the table's Columns well only reorders the `Values` projections.** Nothing else
    changes, so projection order is column order.
  - New visuals default to `280×280` at `x 10`, stacked downwards with a 10px gap (`y` 0, 290,
    580). `z`/`tabOrder` are the next integer, as in probe 04.
  - No `filterConfig` was written, because the filter pane stayed collapsed (probe 05).
  - **Pie Legend drill-down and Details (probe 11,** `scripts/probe_pie_legend.py`; evidence
    `docs/probes/11-pie-legend.diff`). Desktop accepts **several Legend columns as an ordered
    drill-down**, stored as an ordered list of `Category` projections (Country, then Region), the same
    as the column chart (probe 04). The **Details** well is role **`Series`**. Its column projection
    has no `active` key, and roles stay alphabetical (`Category`, `Series`, `Y`). With Region in
    Details, each country's slice is split by region ("UK:North").
  - **`active` is drill view state:** right after adding the second Legend field it was Country `false`,
    Region `true`; drilling into a slice set Country to `true`. Desktop's own column chart (fixture 02)
    and Blueprint's output (probe 05) have every level `true`, which Desktop accepts as written.
  - **Drilling writes a filter holding a data value** into the visual: `filterConfig.filters[]` with
    `"howCreated": "Drill"`, `"type": "Categorical"` and an `In` condition on the drilled value
    (`'UK'`). Drilling back up and changing the wells removed it. `apply` ignores `filterConfig`,
    and evidence files must redact these values for real reports.
  - **KPI Target (probe 10,** `scripts/probe_kpi_target.py`; evidence `docs/probes/10-kpi-target.diff`):
    the Target well is role **`Goal`**, holding a measure projection of the usual shape. The KPI shows
    the Value at the **last trend-axis point** (300, not the 500 total) against the goal (600, "-50%",
    red). A new measure is written to TMDL as `measure 'Target Amount' = 600` with `formatString: 0`
    and a `lineageTag`.
  - **Target also accepts a column**, which Desktop stores as an implicit aggregation: `{"field":
    {"Aggregation": {"Expression": {"Column": {"Expression": {"SourceRef": {"Entity": "Sales"}},
    "Property": "Amount"}}, "Function": 0}}, "queryRef": "Sum(Sales.Amount)", "nativeQueryRef":
    "Sum of Amount"}` (Desktop shows "Sum of Amount"; `Function` 0 is Sum, and probe 13 adds 1 for
    Average and 5 for Count). Specs have no syntax for this, so the `target` slot accepts measures only. The
    reader reads it as an `aggregation` field, shown as `Sum(Sales[Amount])` in the manifest.
  - **`queryState` roles are written in alphabetical order**, not well order: `Goal`, `Indicator`,
    `TrendLine` (the wells read Value, Trend axis, Target). That matches every type seen so far
    (`Category`/`Y`, `Values`, `Data`), so `render` sorts roles.
  - **Desktop accepts Blueprint's line, bar and drill-down pie as written (probe 14,**
    `scripts/probe_apply_charts.py`; evidence `docs/probes/14-apply-charts.diff`). Two specs were
    applied to fixture 02 plus a calculated date column added straight to `Sales.tmdl` (the DAX from
    probe 13, without the automatic date tables). Then the user opened, saved, inspected and
    drilled:
    - Every chart was drawn with its title. The bar and pie drill-downs worked down and back up.
    - **A date column bound as a plain `Column` works:** the line chart drew it, and Desktop kept the
      binding. Desktop **did not create the automatic date tables** for a column added outside it
      (no TMDL changed). So `Order Date` had no Date Hierarchy, and the chart couldn't drill by year.
    - On save Desktop changed only UI state on Blueprint's visuals. It added the automatic `filterConfig` filters to three
      of the four, raised their `$schema` to 2.14.0, and flipped drill `active` flags. Re-running
      `bp apply` with both specs then reported **no changes**, and `bp check` found nothing on either
      page.
  - **Line and clustered bar charts (probe 12,** `scripts/probe_line_bar.py`; evidence
    `docs/probes/12-line-bar.diff`). Desktop's names are Line chart and Clustered bar chart.

    | Wells | `visualType` | `queryState` roles | Added by Desktop |
    |---|---|---|---|
    | Line chart: X-axis, Y-axis, Legend | `lineChart` | `Category` (column, `"active": true`), `Y` (measure), `Series` (Legend, no `active`) | `sortDefinition` descending on the measure |
    | Clustered bar chart: Y-axis, X-axis | `clusteredBarChart` | `Category` = the **Y-axis** (categories, an ordered drill-down: Country then Region), `Y` = the **X-axis** (measure) | `sortDefinition` ascending on each category level, as for the column chart |

    - **A bar chart is stored like the column chart:** the roles are named by meaning, not by screen
      axis, so the categories are `Category` even though they're drawn on the Y-axis.
    - Drilling back up set Region's `active` to `false` (drill state, probe 11). Both charts also got
      the automatic `filterConfig` filters, which is filter-pane state (probe 05). The plain open and save
      changed nothing this time.
    - A drill-down of plain columns on the line chart's X-axis, and a second Legend column: settled
      by probe 27 (below).
  - **Desktop accepts Blueprint's pie, table and KPI as written (probe 09,** `scripts/probe_apply_types.py`;
    evidence `docs/probes/09-apply-types.diff`). `bp apply examples/sales-mix.yaml` on fixture 02,
    then open and save: **no visual or page file changed**. Only `activePageName` and
    `outspacePane.expanded` changed, which is UI state as in probe 07. The wells showed each
    field where the spec put it: KPI Value/Trend axis, pie Legend/Values, and the table's
    Columns in spec order.
- **Move/resize (Q7):** only `position` changes, as sub-pixel floats.
- **Paste:** an identical file apart from `name`, filter `name`s, `position`, and the next
  `z`/`tabOrder`. (Whether annotations are copied is untested.)
- **Delete:** the visual's folder is removed. Nothing else changes.

### Blueprint-created pages and visuals in Desktop (probe 05)

**Verified 2026-11-09, Desktop 2.159.1231.0** (`scripts/probe_apply_output.py`; evidence
`docs/probes/05-apply-output.diff`). `bp apply` added a page (1280×720) with a header textbox, a
card and a column chart with a drill-down to fixture 02. The user opened it, saved without
changes, then dragged the card and saved:

- **Desktop accepts Blueprint's derived 20-hex names** for new pages and visuals (README Q4).
  Folder names and `name` values were kept, and nothing was renamed or dropped.
- **Annotations survived** on the page and all three visuals (`blueprint.page`/`blueprint.visual`).
- **Desktop added nothing to the minimal visuals:** no `sortDefinition`, no `filterConfig`, no
  `drillFilterOtherVisuals`. The textbox with a bare `{"value": …}` text run and the page.json
  were left byte-identical. So the minimal shapes in `pbir/render.py` are sufficient.
- On the same save, Desktop **removed the auto-created `filterConfig.filters`** from the
  hand-made fixture visuals. That matches Learn: visual automatic filters persist only after the
  filter pane has been expanded. They are pane state, not something a generator must write.
- **Desktop renumbers `z` and `tabOrder` in steps of 1000** on save (0, 1, 2 became
  0, 1000, 2000 on both pages). Blueprint now writes 1000-steps, so this rewrite doesn't happen.
- Files Desktop rewrote got their `$schema` raised from vendored `visualContainer/2.13.0` to
  `2.14.0`. Untouched files kept 2.13.0. An older minor version is accepted as written.
- A drag changed only the card's `position` (sub-pixel floats). **Re-running `bp apply` restored
  the layout position exactly** and changed nothing else. A third run reported no changes.

### A Blueprint-written theme in Desktop (probe 06)

**Verified 2026-11-09, Desktop 2.159.1231.0, phase 1** (`scripts/probe_theme.py`; evidence
`docs/probes/06-theme-phase1.diff`). `bp apply` + `fmt` + `theme` (example guidelines) on fixture 02:

- **Desktop accepted the theme file as written.** It didn't rewrite `blueprint-theme.json` or the
  `customTheme`/`RegisteredResources` entries. The user saw the theme name in *Customize current
  theme* over base "Fluent 2", with data colours in order (#4E79A7, #F28E2B, #E15759, …), and
  titles in the theme's `textClasses.title.fontFace` (Segoe UI Semibold).
- **But titles were 15pt, not 18.** The base theme sets `visualStyles["*"]["*"].title =
  {"show": true, "fontSize": 15}` (and `subTitle` `fontSize: 12`), which **outranks
  `textClasses.title.fontSize`**. The font face came through because the base doesn't set one at that
  level. So `bp theme` must also write sizes at `visualStyles["*"]["*"].title/subTitle`, and the
  check must read that level: it had reported 0 errors (a false pass) while titles were 15pt.
- Desktop added `filterConfig.filters` to Blueprint's visuals on this save (the filter pane had
  been opened: `report.json` gained `objects.outspacePane.expanded = false`), and a drill-down
  changed a category projection's `"active"` to `false`. Both are UI state. `apply` compares
  only which fields are bound, so neither affects a re-run.

**Verified, probe 06 phase 2:** with `visualStyles["*"]["*"].title = [{"fontSize": 18}]` (and
`subTitle` 12) added to Blueprint's theme, titles show at **18pt** in Segoe UI Semibold. They're
still shown on charts and the card and still hidden on the textbox, so the custom theme overrides
only the keys it sets and the base theme's `show` survives. Opening and saving then produced
**no diff at all**: Desktop re-serialised `blueprint-theme.json` (new mtime) to byte-identical
content, so Blueprint's theme file matches Desktop's format exactly.

## Field bindings

**Verified [sample]** (`ReportSection3/visuals/VisualContainer4`):

```json
"query": {"queryState": {
  "Category": {"projections": [{"field": {"Column": {"Expression": {"SourceRef": {"Entity": "Time"}},
                                                     "Property": "FiscalMonth"}},
                                "queryRef": "Time.FiscalMonth", "active": true}]},
  "Y": {"projections": [{"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}},
                                               "Property": "Total Sales Variance"}},
                         "queryRef": "Sales.Total Sales Variance"}]}}}
```

- Some sample visuals use `"queryRef": "select"`, `"select1"`, … instead of
  `Table.Column` (older report). Readers must not parse meaning out of `queryRef`.
- Measures and columns are both bound with their **home table** (`Entity`). So a spec
  that says `"[Total Sales]"` needs the semantic model to find that table.
- The semantic model is TMDL: `tables/<Table>.tmdl` with `measure <Name> = …` lines.

**Verified 2026-11-09, probe 13** (`scripts/probe_field_shapes.py`; evidence
`docs/probes/13-field-shapes.diff`, fixture 02 with automatic date/time on, all content invented):

- **A calculated date column** (`Order Date = DATE(…)`, added in Desktop) is written to TMDL as
  `column 'Order Date' = DATE(…)` with a `variation Variation` block (`isDefault`, a `relationship`,
  `defaultHierarchy: LocalDateTable_<guid>.'Date Hierarchy'`). Desktop also added two hidden tables,
  `DateTableTemplate_<guid>` and `LocalDateTable_<guid>`, plus their `ref table` lines in
  `model.tmdl` and a `relationships.tmdl`. `semantic.py` reads this model and resolves
  `Sales[Order Date]`.
- **Dragging the date column into an axis binds its date hierarchy, one projection per level**:
  `{"field": {"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression":
  {"PropertyVariationSource": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Name":
  "Variation", "Property": "Order Date"}}, "Hierarchy": "Date Hierarchy"}}, "Level": "Year"}},
  "queryRef": "Sales.Order Date.Variation.Date Hierarchy.Year", "nativeQueryRef": "Order Date
  Year"}`, then Quarter, Month and Day. Only Year was `active` at first. Choosing *Order Date* in the
  well's menu set every level `active` (expand) and **did not switch to the plain column**.
  Probe 14 settled how Blueprint binds a date: `Table[Column]` as a plain `Column`, which Desktop draws
  and keeps as written.

**Verified 2026-11-11, probe 40** (`scripts/probe_accept_options_hierarchy.py`; evidence
`docs/probes/40-accept-options-hierarchy.diff`). The acceptance half for probes 37-39: five pages
where **every visual, every option and both hierarchies came from a spec** through the shipped
contracts, with nothing patched onto the files. A candidate probe says Desktop takes a shape;
this says Desktop takes what Blueprint writes. All seven predictions held.

- **Every legend value drew on all four types** — `top`, `bottom`, `left`, `right` and `off` on
  `pie`, `donut`, `scatterChart` and `map`. That includes the cells no earlier probe had seen:
  `'Bottom'` and `'Left'` on pie and donut, `'Left'` on scatter and map. The contracts declare
  the four positions from one property's literals, and this is the probe that tested them.
- **`labels: "on"`/`"off"` showed and removed the detail labels on pie and donut**, the pair
  probe 37 licensed, now written by `bp apply` rather than patched.
- **A matrix with `rows: Sales[Geography]` and a slicer with `field: Sales[Geography]`, both from
  a spec, drew as Desktop's own did** in probe 39: the matrix expandable from Country to Region
  (FR 200 -> East 150, West 50; total 500), the slicer showing `Country, Region` with expanders.
  `render` wrote the matrix's Rows first-level-active with an explicit `false` below, and the
  slicer's Field with every level active (`active_levels: all`).
- **The save changed no option object and no projection Blueprint wrote.** Only Desktop's own
  additions appeared: `"active": true` on each scatter's `X` (probes 34, 36, 38), the matrix's
  `Region` flipped active with `expansionStates` where the user expanded it, the `$schema` bump
  on the files it rewrote, and `pages.json` `activePageName`.
- **A hierarchy slicer draws expanded with nothing saved for it.** The user expanded the matrix
  here and **not** the slicer, yet the slicer rendered `FR` and `UK` open to their regions and
  the file carries no `expansionStates` — so what Blueprint writes (`active_levels: all`) is
  already the expanded state, and the expanders in probe 39's capture of the candidate slicer
  need no saved state behind them either. A matrix is the opposite: its deeper level stays
  `false` until someone expands it, which is then recorded.
- **`bp check` reports no `format` findings**, and **re-applying the same specs over Desktop's
  save changed nothing at all** — not even the manifest, so the bindings fingerprint survives
  Desktop's flags and expansion state.


**Verified 2026-11-11, probe 39** (`scripts/probe_hierarchy_matrix_slicer.py`; evidence
`docs/probes/39-hierarchy-matrix-slicer.diff`). Binding a hierarchy built in the model has been
core since probes 16-19, but `matrix` and `slicer` refused one for lack of a probe, and both
contracts said so. This probe made both claims at once: the user built Desktop's own matrix and
slicer on `Geography` by hand (the authority on the shape), and `bp apply`'s matrix and slicer
carried candidate projections copied from Blueprint's own column chart. The user's three steps
landed in one save, so the evidence has one Desktop step. Predictions P1-P7 are in the script.

- **Dragging the hierarchy into either well shows `Geography` as a root with `Country` and
  `Region` under it** — one field in the UI, levels underneath, as on a chart's axis.
- **Desktop's own matrix** writes one `HierarchyLevel` projection per level in `queryState.Rows`,
  in level order, exactly the shape probe 16 recorded (`queryRef` `Sales.Geography.Country`,
  `nativeQueryRef` `Geography Country`). P1 held.
- **Only the first level is active in a matrix's Rows, and the deeper one carries an explicit
  `"active": false`** — not an omitted flag. P2 held in substance (I was least sure of it, since
  a matrix expands rather than drills), and the explicit `false` is the part worth having.
- **Desktop's own slicer** writes both levels in `queryState.Values` with **`"active": true` on
  each**, as probe 20 recorded for two plain columns in a slicer. P3 held.
- **Desktop accepts the candidates unchanged, and they are its own shape exactly.** Compared
  projection by projection, the candidates as written equal Desktop's own — same keys, same
  order, same flags — in the matrix's `Rows` and the slicer's `Values` alike. The save did not
  rewrite the candidate slicer at all, and changed the candidate matrix only by flipping `Region`
  to `"active": true`, which the user's expand explains (Desktop's own matrix, left unexpanded,
  kept `false`), plus `expansionStates`. P4 held.
- **But only the matrix's flags are `render`'s today.** The candidate matrix's projections are
  `render`'s column-chart output moved across (first level active, the rest an explicit `false`),
  and that is what Desktop writes for a matrix. The candidate **slicer**'s every-level-active was
  set by the probe on purpose, because probe 20 suggested it — so what this settles is that
  Desktop writes and accepts that shape, **not** that `render` emits it. Letting `slicer.field`
  take a hierarchy therefore needs a `render` change as well as an `accepts:` entry.
- **`expansionStates` is written at `visual.expansionStates`, not under `query`.** Desktop's own
  slicer gained one when the user expanded a node (P3's second half held); its own matrix, never
  expanded, has none and kept `Region` inactive; the candidate matrix gained one when expanded.
  The candidate slicer has none — probe 40 then showed why: a hierarchy slicer Blueprint writes
  draws **expanded** with nothing saved for it.
- **Both drew.** The matrix shows `FR`/`UK` with expanders (FR -> East 150, West 50; total 500);
  the slicer shows `Country, Region` with `FR` and `UK` expanding to their regions.
- Otherwise only what any save changes: `$schema` 2.13.0 -> 2.14.0 on the files it rewrote and
  the condition-less auto `filterConfig` on the control column chart (P7).


**Verified 2026-11-11, probe 38** (`scripts/probe_scatter_map_options.py`; evidence
`docs/probes/38-scatter-map-options.diff`). `scatter` and `map` came into the core with probes 34
and 36 carrying **no options at all**, while the other seven chart types take `labels` and
`legend`. The bindings were written by `bp apply` from the shipped contracts; only the option
objects were candidates, and a control with no `objects` on each page settles the default.
Predictions P1-P8 are in the script.

- **`objects.legend[0].properties.position` moves the legend on `scatterChart` _and_ on `map`**
  (`'Right'`, `'Top'`), and **`show = false` leaves no legend** on either. The map was P4, the
  least sure prediction of the three probes: it renders through a different control, so it might
  have had its own property names or no formatting object at all. It takes the same one.
- **`objects.labels` is not an object these two types have, and Desktop _deletes_ it.** It
  changed nothing visible on either, and the save removed the object from all four visuals that
  carried it — on the active scatter page and on the map page alike, the latter otherwise
  untouched. P3 (data labels on a scatter) **failed**; P5 (a no-op on the map) held and is
  stronger than predicted: writing `labels` there is not ignored, it is undone. So neither
  contract gets `labels`. Which object *does* carry a scatter's point labels is open: the script
  named `categoryLabels` as its candidate, and nothing here probed it.
- **Both default to a legend at the bottom and no labels.** Pie and donut default to a legend at
  the **right** (probe 37), so the default legend position is per type, not one theme-wide value.
- **Desktop re-added `"active": true` to each scatter's `X` projection**, as probes 34 and 36
  found; Blueprint still leaves that flag to Desktop.
- **What a save rewrites is still open.** Here Desktop rewrote all six visuals on the active
  scatter page and, on the map page, only the two carrying the rejected object; the three map
  legend visuals it left alone, so their objects are on disk byte for byte. That does *not*
  settle a rule: all six scatters also had a change Desktop had to make (the `active` flag), so
  "the active page" and "only what must change" both fit this probe. Probe 37's save rewrote **no
  visual at all** although `activePageName` moved to a candidate page, which rules the first one
  out; probe 35 rewrote two visuals whose only change was the `$schema` bump and an auto
  `filterConfig`, which the second doesn't explain. No `filterConfig` appeared here. Treat each
  probe's observation as a fact and the rule as unsettled.


**Verified 2026-11-11, probe 37** (`scripts/probe_pie_donut_options.py`; evidence
`docs/probes/37-pie-donut-options.diff`). `pie` and `donut` were the last two core chart types
with no options at all: they were promoted (probes 08, 11, 22-24) for their *bindings*, and the
parity pass probe 35 made before promoting the area and stacked charts never covered them. The
bindings were written by `bp apply` from the shipped contracts, so only the option objects were
candidates; a control with no `objects` on each page settles the type's default. Predictions
P1-P8 are in the script.

- **`objects.labels[0].properties.show` controls the detail labels on `pieChart` and
  `donutChart`**, the same object name the cartesian charts use. P5 (that these types might keep
  them under another object, since Desktop's pane calls them "Detail labels") **failed**, which
  was the point of writing it.
- **Their default is labels _on_**, unlike every charted type probed before: the control showed
  `200 (40%)` / `300 (60%)` on its slices, `show = false` removed them, and `show = true` was
  indistinguishable from the control. So a `labels` option on these two types needs **both**
  values (`"on": "true"` and `"off": "false"`), where `column` ships only `"on"` (probe 23).
- **`objects.legend[0].properties.position = 'Top'` moves the legend above both types**, and
  **`show = false` leaves no legend**, as on the core's other seven chart types (probes 23, 32,
  35).
- **Their default legend sits at the _right_**, not at the theme's bottom that probe 35's area
  control showed. So `position = 'Right'` is indistinguishable from the default on these two, and
  the default position is per type, not a single theme-wide one.
- **`pieChart` and `donutChart` behaved identically in every cell**, as probe 22 found for their
  bindings: the two differ only in `visualType`.
- **The save rewrote no `visual.json` at all.** Every candidate is still on disk byte for byte,
  without the `$schema` 2.13.0 -> 2.14.0 bump or the condition-less auto `filterConfig` that
  probe 35 saw on its active page; only `pages.json` `activePageName` changed. P7 predicted that
  bump and filter and was wrong in this direction: what Desktop rewrites on a save is narrower
  than "the active page", so neither is owed on a save that touches nothing.

**Verified 2026-11-11, probe 36** (`scripts/probe_apply_scatter_card_map.py`; evidence
`docs/probes/36-apply-scatter-card-map.diff`). The acceptance probe for probe 34's three types:
every visual built by `bp apply` from a spec, nothing patched. All four predictions held.

- **Desktop draws and keeps Blueprint's own `scatterChart`, `multiRowCard` and `map`.** The save
  rewrote only the three scatters; the two cards and the two maps it did not touch.
- **Desktop adds `"active": true` to a scatter's `X` projection itself**, on all three, and
  changed nothing else. Blueprint leaves it out on purpose (`active` marks a column's drill
  state and `X` takes a measure), so the flag is Desktop's, like a Category list's drill state.
- **Re-applying the same specs on the saved report changed nothing at all** — not even the
  manifest — so the `active` Desktop added is not fought over.
- `bp check` reports no `format` findings on the result.
- The maps drew without the security setting being touched again, so it had stuck across a
  Desktop restart (probe 34 saw the message return after a refresh).

**Verified 2026-11-11, probe 35** (`scripts/probe_even_chart_options.py`; evidence
`docs/probes/35-even-chart-options.diff`). `labels` and `legend` were verified unevenly across the
charts still in the archive, by which probe happened to cover which type — area had no options at
all, `stacked-column` had no verified legend position, and none of the four had `legend: off`
(probe 32 wrote that only on the core's clustered column, clustered bar and line). This probe
closed the seven missing cells so they could be promoted without carrying the gap in. The
bindings were written by `bp apply` from the archived contracts, so they are acceptance-verified
too; only the option objects were candidates.

- **`objects.labels[0].properties.show = true` shows data labels on an `areaChart`** — on both
  series (600/600 and 200/300). It was the open one: probe 23 only ever put that object on the
  column and the three stacked charts.
- **`objects.legend[0].properties.position = 'Right'`** moved the legend on the `areaChart` and on
  the stacked column (`columnChart`), the two the earlier probes missed.
- **`objects.legend[0].properties.show = false` hides the legend** on `areaChart`, `columnChart`,
  `hundredPercentStackedColumnChart` and `barChart`, as it does on the core's three (probe 32). A
  control with no `legend` object kept its legend at the theme's default (bottom), so the hidden
  ones are genuinely changed.
- **The save rewrote only the two visuals on the active page**, keeping their objects exactly and
  adding Desktop's usual `$schema` bump and condition-less auto `filterConfig`; the other six
  files it did not touch at all, so what was written is still on disk byte for byte. (Probes 33
  and 34 showed the same: Desktop rewrites some visuals on a save and leaves others alone.)

**Verified 2026-11-11, probe 34** (`scripts/probe_map_scatter_card.py`; evidence
`docs/probes/34-map-scatter-card.diff`). The three types real reports use that no contract covers,
written as candidates and drawn by Desktop, then kept through a refresh and save. A survey of the
three sample reports (counts only) is what picked them: `multiRowCard` 6, `map` 4, `scatterChart`
3. Predictions P1-P7 are in the script.

- **`multiRowCard`**: role `Values`, no `active`, no objects. One measure draws one value; **two
  measures draw both, side by side in one row**; a **column beside a measure draws one row per
  value** (FR 200, UK 300) — grouping, which is what the type is for. The samples only ever
  showed one field, so all three were open.
- **`scatterChart`**: `Category` (column, `"active": true`, and a drill list works), `Series`
  (column, no `active`), `Size` (measure), `X` (measure), `Y` (measure). Roles alphabetical.
- **Desktop adds `"active": true` to the scatter chart's `X` projection.** It was written without
  one and the save added it to all three scatters — and both sample files carry it, so it is
  Desktop's convention for that well, not drill view state. A `scatter` contract therefore needs
  `active: true` on **both** `category` and `x` (`slots.Slot.active`).
- **`map`**: `Category` (column, `"active": true`), `Series` (column), `Size` (measure). Desktop
  geocoded `FR`/`UK` from the **column name alone** — the fixture's `Country` has no
  `dataCategory` in TMDL — and drew a bubble per country sized by the measure, the `Series`
  variant splitting each bubble into segments with a legend.
- **Map visuals are off by default in Desktop** ("Map and filled map visuals are disabled. To
  enable them, go to File > Options and settings > Options > Global > Security"). Until that is
  switched on, Desktop never reads the shape, and after a data refresh the message came back
  although the setting was still on (it appears to need a restart). So a map Blueprint writes
  draws only where that setting is on: the contract has to say so, and a probe on a map needs it
  enabled first.
- The save also wrote `settings.customMemoryLimit`, `customTimeoutLimit` and `queryLimitOption`
  into `report.json` — from opening the Options dialog, not from anything Blueprint wrote. The
  writer patches documents in place, so properties like these survive untouched.

**Verified 2026-11-11, probe 33** (`scripts/probe_apply_legend_totals.py`; evidence
`docs/probes/33-apply-legend-totals.diff`, the demo's model on fixture 02). The acceptance probe
for probe 32's shapes: **everything was written by `bp apply`**, nothing patched by hand, then
drawn, refreshed and saved by Desktop (predictions A1-A4 are in the script).

- **Desktop draws and keeps what Blueprint wrote.** A Legend `Series` on a clustered column and bar
  (alone, beside a drill-down, with `legend: bottom`/`right`), `legend: off` (`show: false`) on a
  column, a bar and a line, `legend: top`, and a table's `totals: "off"`/`"on"` all drew as in probe
  32, with no error. The save changed no `Series`, `objects.legend` or `objects.total`
  (`tests/test_probe_replay.py::test_33_desktop_keeps_the_legend_column_legend_off_and_totals`).
- **What the save did change:** 11 of the 15 data visuals had `$schema` raised 2.13.0 -> 2.14.0 and
  gained condition-less auto `filterConfig` entries (Categorical for a column, Advanced for a
  measure); 4 were untouched (`lb-col`, `lb-bar`, `tt-off`, `tt-on`; the reason is not known).
  On the bar drill-down it flipped the second Category level `active` true -> false: that is drill
  view state (probe 11), and the reader ignores it.
- **Re-applying the same specs on the saved report changed nothing**, not even the manifest.
- **`legend: off` -> `legend: top` on re-apply** rewrote only that visual (`show: false` removed,
  `position: 'Top'` written) and Desktop, reloaded through the bridge, drew its legend on top. A
  capture taken right after a reload can be blank (a mid-reload frame); the next one drew every chart.

**Verified 2026-11-11, probe 32** (`scripts/probe_legend_totals.py`; evidence
`docs/probes/32-legend-totals.diff`, the demo's model on fixture 02). Candidates written by hand
after `bp apply` built verified shapes, drawn by Desktop, then kept through a real refresh and save
(which changed nothing but `pages.json` `activePageName`). Predictions P1-P6 are in the script.

- **A Legend column on a clustered column and a clustered bar** is `queryState.Series.projections =
  [<Column>]`, no `active`, roles alphabetical (`Category`, `Series`, `Y`), `visualType` unchanged
  (`clusteredColumnChart`, `clusteredBarChart`). Desktop draws one colour per Legend value, side by
  side, with the legend below the chart. Both types behave alike, so `bar` can keep inheriting
  `column`.
- **A drill-down `Category` (Country, Region, both `active`) together with a Legend (Order Date)**
  draws on both: the axis expanded, one colour per Legend value, as on the stacked charts (probe 28).
- **Several measures together with a Legend column are refused** on the clustered charts too: the
  tile shows only "There's too many columns in the Legend bucket. Please remove some.". So are
  **two Legend columns** (probe 27 showed this on line). The contract needs `list_excludes:
  [legend]` on `value` and a single-column `legend` slot, as `line` has.
- **`objects.legend[0].properties.show = Literal false` hides the legend** on a clustered column, a
  clustered bar and a line chart (each with two measures, so a legend of measure names would show),
  alone and beside `position: 'Right'`. Written `show: true` beside `position: 'Top'` it shows at
  the top; with no `legend` object the legend shows at the theme's default (bottom here). All kept
  as written through the save.
- **`objects.total[0].properties.totals = Literal false` removes a table's Total row**; `true`
  and no `total` object both show it (Desktop's default is on), so only the `false` needs
  writing. Kept as written through the save.

**Verified 2026-11-10, probe 31** (`scripts/probe_bar_line_sort.py`; evidence
`docs/probes/31-bar-line-sort.diff`, fixture 02 plus probe 20's `Target Amount`).

- **`labels` and `legend` work on the clustered bar and the line.** Probe 23 verified
  `objects.labels[0].properties.show = true` and `objects.legend[0].properties.position` on the
  column and stacked charts only. Written here onto a `clusteredBarChart` (legend `'Right'`) and a
  `lineChart` (legend `'Top'`) as candidates, Desktop drew both — data labels and the legend where
  asked — and its save changed nothing but `pages.json` `activePageName`. So the shapes are the
  same across the core chart types.
- **An explicit sort writes no `isDefaultSort`.** `query.sortDefinition` is
  `{"sort": [{"field": <field>, "direction": "Ascending"|"Descending"}]}`, and the
  `"isDefaultSort": true` seen until now marks only the sort **Desktop** adds by itself. The
  user's own "Sort axis" choice (step 02, a measure descending; step 03, a table column
  ascending) wrote the key without it.
- **Sorting back to Desktop's own default does not restore it** (step 04: back to Country
  ascending changed only `field` and `direction`). So the flag says who chose the sort, not what
  the sort is — in the same saved report, the two visuals the user sorted have no `isDefaultSort`
  while the untouched card and chart still carry `isDefaultSort: true`.
- A sort Blueprint writes from a spec is therefore an explicit one: the key without
  `isDefaultSort`.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 41** (by hand; evidence
`docs/probes/41-sort-by-aggregate.diff`, a financial PBIP built by `bp apply`, not fixture 02, so
it is not replayed). The user set a table's sort to its `Sum of Profit` column, descending, and
saved.

- **A sort on an aggregated column is an `Aggregation` field**, not the bare column:
  `sortDefinition.sort[0].field = {"Aggregation": {"Expression": {"Column": …}, "Function": 0}}`,
  the same `Function` code as the projection it sorts on (here Sum = 0), and no `isDefaultSort`
  (as probe 31). Before this, a spec `sort.by` on an aggregated column wrote the bare `Column`,
  which no Desktop save produced.
- **Every aggregate follows the same rule.** Five more steps on the same table, each changing the
  aggregate of the Profit column and sorting on it: Count (5), Average (1), Max (4), Count
  (Distinct) (2) and Min (3). In each, the sort's `Aggregation.Function` equals the projection's.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 42** (by hand, on the financial demo PBIP, not
fixture 02, so not replayed; predictions committed beforehand in the demo repo's `PROBE-42.md`;
evidence `docs/probes/42-sentiment-colors.diff`; bridge captures local only). Sentiment colours in a
custom theme:

- **`good`, `neutral` and `bad` are top-level keys of a theme file**, beside `foreground` and
  `background`, each a hex string. Fluent2's defaults are pastels (`good #9FD89F`, `neutral
  #FDCFB4`, `bad #EEACB2`). A custom theme that sets them overrides them: after a bridge `reload`
  of `blueprint-theme.json` with `good #00E000`, `neutral #00B7FF`, `bad #8000FF`, both KPIs
  (each below its goal) changed from the pastel pink to violet `#8000FF`, the value, the "!"
  marker and the trend area alike, with no `visual.json` change.
- **Desktop keeps them as written.** Open and Ctrl+S, and *Customize current theme* (cancelled)
  and Ctrl+S, wrote nothing. The dialog's sentiment colours showed Negative `#8000FF`, Positive
  `#00E000` and Neutral `#00B7FF`.
- **A KPI's direction is a visual object**: flipping it on one KPI wrote
  `visual.objects.status[0].properties.direction = Literal "'Negative'"` and nothing else
  (the `$schema` moved 2.13.0 → 2.14.0 and `pages.json` `activePageName` changed, as on any save).
  Before the flip the visual has no `objects`, so "positive" (the default) is the absence of the
  key. The user reported the colour prediction held (the flipped KPI took the other sentiment
  colour); a second KPI was left alone. The predicted property name was wrong (`indicator.direction`).
- **Desktop rewrote the theme when a colour was changed in the dialog** (the user changed `good`
  to `#E8A33D`, a palette amber), as probe 03 found for any customisation: a new file
  `Harbour_&_Finch_Reporting_Stan4755042702932635.json` (name truncated to 30 characters plus
  digits) replaced `blueprint-theme.json`, which was deleted; `report.json` `customTheme.name` and
  the `resourcePackages` item changed to the new name. The new file holds the overrides only:
  `name`, `dataColors` (the five colours extended to **480**, the same expansion as probe 03),
  `foreground`, `background`, **`good`, `neutral` and `bad`**, `textClasses` and `visualStyles`. It
  wrote all three sentiment keys although only one changed, but they were already in the file
  Desktop read. `minimum`, `center`, `maximum` and the other keys the file never set were not
  added.
- **Not observed:** `neutral` on screen (no KPI here equals its goal); a waterfall's increase and
  decrease colours (no waterfall, no contract); whether Desktop writes sentiment keys it
  wasn't given. `bp theme` doesn't know these keys and would drop them if it regenerated the file.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 43** (`scripts/probe_accept_sentiment.py`;
evidence `docs/probes/43-accept-sentiment.diff`; the financial demo PBIP, not fixture 02, so not
replayed; bridge captures local only). The acceptance half of probe 42: everything was written by
Blueprint (`bp theme --replace-theme` with `palette.good|neutral|bad`, then `bp apply`), nothing by
hand.

- **Desktop draws and keeps what `bp theme` wrote.** The theme (`good #2E9E4F`, `neutral
  #F0C419`, `bad #B3124B`, none in the palette or Fluent2's pastels) opened with no error. A KPI
  below its goal drew crimson with the "!" marker, one above its goal drew green with a check mark,
  in value, marker and trend area. After Ctrl+S `blueprint-theme.json` was unchanged, `report.json`
  still names it as the custom theme, no second theme file appeared, and no `visual.json`
  changed (not even a `$schema` bump). What did change: `pages.json` `activePageName`, and Desktop
  **deleted the old, no-longer-referenced theme file** that `bp theme --replace-theme` had left
  behind (it keeps the old file) and removed its `resourcePackages` item. Re-running `bp theme`
  and `bp apply` on the saved report: No changes. `bp check` with the same guidelines: 0 errors,
  0 warnings.
- **A KPI level with its goal (+0%) draws `good`**, not `neutral`: "at or above goal" is good.
  This disproved the prediction that it would be neutral.
- **A KPI with no goal draws no sentiment colour at all**: the value is in the text colour and the
  trend area plain light grey. This also disproved the prediction that it would be neutral. (Seen
  after a bridge reload of a Blueprint-built page; Desktop didn't save that page.)
- **`neutral` has not been seen on screen** in either probe: not on a KPI below, at or above its
  goal, and not on one without a goal. Open candidates: a waterfall's total bar and conditional
  formatting. Blueprint still writes the key (Desktop keeps it and shows it in the Customize
  dialog, probe 42), so a client's `neutral` is stored, but no probe has yet shown what reads it.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 44** (`scripts/probe_theme_divergent.py`;
evidence `docs/probes/44-divergent-colors.diff`; the financial demo PBIP, not fixture 02, so not
replayed; by hand, the theme edits are candidates; bridge captures local only). Divergent colours:
the theme keys `minimum`, `center`, `maximum` (Fluent2: `#FCE4D6`, `#FAFAFA`, `#D4EDFC`; `null`
`#FF7F48` is a fourth key for missing values, **not** probed).

- **Desktop reads the three keys from a custom theme** and shows them in *Customize current theme*
  under "Divergent colors" (Minimum / Center / Maximum), as written, upper-case hex. The
  theme file was not rewritten by a save.
- **A new gradient pre-fills its swatches from the theme.** With set A in the theme
  (`#6A00FF`, `#00E5D8`, `#FF5E00`), a conditional-format gradient's dialog (Cell elements ->
  Background color -> fx -> Gradient) showed Lowest `#6A00FF` and Highest `#FF5E00`, and with
  "Add a middle color" ticked Middle `#00E5D8`, read by the user before touching anything. After
  the theme was swapped to set B and Desktop reloaded, a new gradient dialog (cancelled, not
  saved) showed Lowest `#FF00C8`, Middle `#B7FF00`, Highest `#0030FF`.
- **Desktop stores the colours as hex literals, not a theme reference.** Per table column,
  `visual.objects.values[]` has one entry with `properties.backColor.solid.color.expr.FillRule`
  `{Input, FillRule}`, `Input` the field as in the projection (here `Aggregation` of the
  `financials` column, `Function` 0), and `selector = {"data": [{"dataViewWildcard":
  {"matchingOption": 1}}], "metadata": "<the projection's queryRef>"}`. The two shapes:
  - two colours: `FillRule.linearGradient2 = {min: {color: Literal "'#6A00FF'"}, max: {color:
    Literal "'#FF5E00'"}, nullColoringStrategy: {strategy: Literal "'asZero'"}}`;
  - with a middle colour: `linearGradient3` with `min`, `mid`, `max` (the key is `mid`, not
    `center`) and the same `nullColoringStrategy`.
  Desktop also wrote no `min`/`max` number: the gradient runs over the column's own lowest and
  highest value (the table drew violet at the lowest cell and orange at the highest).
- **So the theme only feeds the defaults of a rule made afterwards.** After the swap to set B and
  a full redraw (the first capture after the reload was blank; wait, then capture again) both
  saved gradients still drew set A. Their colours are fixed in the visual: changing the theme's
  divergent colours does not recolour a conditional format that already exists.
- `bp check` doesn't look inside the gradient: the page passes with the note "2 colour
  expression(s) not checked".
- **Not probed:** `null`, a rules-based or field-value conditional format (also stored in
  `objects`, probably), data bars, and whether a gradient with an explicit number (Lowest value:
  Number) keeps the same shape.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 45** (`scripts/probe_accept_divergent.py`;
evidence `docs/probes/45-accept-divergent.diff`; the financial demo PBIP, not fixture 02, so not
replayed; bridge captures local only). The acceptance half of probe 44: everything was written by
Blueprint (`bp theme` with `palette.minimum|center|maximum`, `bp apply` of a table with `{aggregate:
sum, gradient: 2}` and `{aggregate: sum, gradient: 3}`), nothing by hand.

- **Desktop draws and keeps what Blueprint wrote.** The two shapes (`linearGradient2` with `min`,
  `max`; `linearGradient3` with `min`, `mid`, `max`; hex literals; `nullColoringStrategy asZero`;
  selector `dataViewWildcard` + the projection's `queryRef`) opened with no error and drew as probe
  44's hand-built gradients did, and the Customize dialog showed the three divergent colours.
  Ctrl+S changed **only** `pages.json` `activePageName`: no `visual.json` (not even a `$schema`
  bump), no theme file. Re-running `bp theme` and `bp apply`: No changes. `bp check`: 0 errors,
  0 warnings, the note "2 colour expression(s) not checked".
- **Recolouring from the guidelines works on Blueprint's own gradients.** Editing the three
  palette colours and re-running `bp theme` and `bp apply` rewrote the two entries **in place**
  (the five colour lines and the theme's three values changed, nothing appended), and after a
  bridge reload the table drew the new colours. This is the difference from probe 44, where a
  theme change alone left a saved gradient untouched.
- A Ctrl+S after that wrote nothing: Desktop treated the reloaded state as unmodified, so this
  step shows no more than "Desktop didn't rewrite it".
- **Not probed:** a gradient on a plain (unaggregated) column or on a model measure (the spec
  refuses both: probe 44 saw an aggregated column only), a gradient on a matrix's values, a rules
  or field-value conditional format, data bars, and `null`.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 46** (`scripts/probe_theme_structural.py`;
evidence `docs/probes/46-structural-colors.diff`; the financial demo PBIP, not fixture 02, so not
replayed; by hand, the theme edit is a candidate; bridge captures local only). Structural colours:
the theme keys that are neither data, sentiment nor divergent. Each of nine keys got its own loud
hex (none elsewhere in the theme), so a readout maps a label to a key exactly.

- **The Structural section of *Customize current theme* shows six entries**, labelled and mapped
  (read by the user): **First-level elements** = `foreground`, **Second-level elements** =
  `foregroundNeutralSecondary`, **Third-level elements** = **`backgroundLight`**, **Fourth-level
  elements** = `foregroundNeutralTertiary`, **Background** = `background`, **Secondary background**
  = `backgroundNeutral`. (The third and fourth levels are not what their names suggest: the third
  is a *background* key and the fourth a *foreground* one.)
- **Five keys have no entry in the dialog**: `foregroundNeutralLight`, `backgroundDark`,
  `tableAccent`, `shapeStroke`, `disabledText`. Desktop still **keeps them**, as written and in the
  order written, when it saves: the user changed one colour in the dialog, and the new theme file
  carried all nine keys plus the sentiment and divergent ones, nothing added or dropped.
- **Desktop writes a structural key under the base theme's JSON name**: Third-level changed from
  `#B6FF3B` to `#4639FF` was saved as `"backgroundLight": "#4639FF"`. As in probes 03, 42 and 45 a
  save from the dialog replaced `blueprint-theme.json` by a new custom theme file (name truncated
  to 30 characters plus digits) and repointed `report.json`.
- **Only two of the nine keys changed anything on the four pages captured.** Judged by exact
  pixel counts of control against candidate captures (a page with 4.5 million pixels):
  `foregroundNeutralSecondary`: every `#616161` pixel became `#FF2D95` (9,866 of 9,866 on one page,
  8,838 of 8,838 and 12,656 of 12,656 on two others): the secondary grey text (a visual's subtitle,
  axis labels, "Goal:" lines). `disabledText`: every pixel of a thin vertical line `#B3B3B3` became
  `#808000` (3,144 px on every page, at the Filters pane's left edge: Desktop's own chrome, not
  report content). The other seven left no trace: their candidate colours appear nowhere. Five of
  the seven do have their Fluent default colour on screen in the control (`backgroundDark`
  `#E6E6E6` 13,618 px on one page, `backgroundNeutral` `#C7C7C7`, `foregroundNeutralTertiary`,
  `foregroundNeutralLight`, `shapeStroke`), so something other than the theme key draws it,
  most likely the base theme's own literal hex in `visualStyles`. `backgroundLight` and
  `tableAccent` have no pixels of their Fluent colour in the control and none of the candidate's
  in the capture (no visual here shows them). "Unchanged" is not "ignores the key": a higher layer can pin it.
- **Existing visuals follow the theme**: reloading changed no `visual.json`.
- **A page's background is not the theme's `background`**: the pages draw `#F7F7F7` (sampled), not
  this theme's `#F7F4EC`. Not investigated.
- Not recorded: whether a plain open-and-save leaves the theme file alone (the step was not
  committed on its own); where `foregroundNeutralLight`, `backgroundLight`, `backgroundNeutral`,
  `backgroundDark`, `foregroundNeutralTertiary`, `tableAccent` and `shapeStroke` paint; and
  `ColorId` (probe 47).

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 47** (`scripts/probe_colorid.py`; evidence
`docs/probes/47-colorid.diff`; the financial demo PBIP, not fixture 02, so not replayed; picks by the
user in Desktop's own picker, then by-hand candidates in the same shape; card fills sampled from
original-resolution bridge captures, local only). `ThemeDataColor {ColorId, Percent}`:

- **The picker's "Theme colors" grid is 10 columns by 6 rows. Its top row is white, black, then
  Theme color 1 to 8** (the first eight data colours of the theme: here `#0B6E75` ... `#A66999`);
  further rows are shades, and a swatch's tooltip reads e.g. `#95b162, Theme color 5, 20% lighter`
  (a base-row swatch only `#5B7DB1, Theme color 4`).
- **`ColorId` is the column, 0-based: 0 white, 1 black, `n` (2 to 9) = `dataColors[n - 2]`**, i.e.
  Theme color N is `ColorId N + 1`. Saved by Desktop: Theme color 2 (40% lighter) -> `ColorId 3`;
  Theme color 7 (20% lighter) -> `ColorId 8`; Theme color 7 and 8 from the base row -> `ColorId 8`
  and `9`, each with an explicit `Percent 0`. Drawn, sampled: each resolves against the theme's
  **custom** data colours (`ColorId 2` drew `#0B6E75`, not Fluent's `#118DFF`).
- **`ColorId` 0 and 1 are fixed white and black, not the theme's `background`/`foreground`** (hand-
  written, drawn): `0, 0` drew `#FFFFFF`, `1, 0` `#000000`, `0, -0.5` `#808080` and `1, 0.5`
  `#808080`, while this theme's `background` is `#F7F4EC` and `foreground` `#1F2A33`. Fits the
  base theme using `ColorId 0` for pie and donut slice borders.
- **`ColorId` 10, 11 and 12 do not resolve** (hand-written): the card drew its default fill
  (`#F7F4EC`). The picker offers no such colour: there is no Theme color 9 or 10. So the colours
  a `ThemeDataColor` can name are the first **eight** data colours, however many the theme has
  (this one has 480).
- **`Percent` is a signed fraction, an RGB tint per channel, rounded half up**: positive lightens
  towards white, `c + (255 - c) * p`; negative darkens, `c * (1 + p)`. Desktop's tooltip for
  `#7A9E3B` "20% lighter" read `#95B162` and `#E8A33D` "50% darker" `#74521F`; drawn: `3, 0.4`
  `#F1C88B`, `8, 0.2` `#FEAB85`, and a hand-written `3, -0.5` `#74521F`. Which `Percent` each
  grid row uses was not mapped (seen: 0.2 and 0.4 lighter, 0.5 darker).
- **Shape for a card's own fill** (Visual > Cards, not the container's General > Background): `visual.
  objects.fillCustom[]` entry `{"properties": {"fillColor": {"solid": {"color": {"expr":
  {"ThemeDataColor": {"ColorId": 3, "Percent": 0.4}}}}}}, "selector": {"id": "default"}}`, and
  for one card Desktop also wrote a first entry `{"properties": {"show": {"expr": {"Literal":
  {"Value": "true"}}}}}`. Desktop also wrote `visualContainerObjects.background[0].properties.
  show = false` on the first two cards it edited (not on the last two, which already carried a
  hand-written fill), and bumped each edited file's `$schema` 2.13.0 -> 2.14.0.
- The base theme's 24 `ThemeDataColor` references now read: `ColorId 0` (pie/donut `borderColor`,
  slicer fills) is white; `ColorId 2` shaded -0.2, -0.4 and -0.6 (button fills, accent bars) is the
  **first data colour** darkened, not a grey.
- **Not probed:** a `ThemeDataColor` in another property, whether the grid's rows 2 to 6 use
  fixed steps, and how a hierarchical theme with fewer than eight data colours resolves a high
  `ColorId`.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 48** (`scripts/probe_gallery.py`, measured with
`scripts/probe_pixels.py`; the financial demo PBIP, not fixture 02, so not replayed and there is no
evidence diff: nothing was saved, the report is Blueprint's own output and the captures are local
only). Where the structural keys paint. Probe 46's final theme already gave each unmapped key its
own loud hex, so one capture of two pages built by `bp apply` from specs (Gallery A: table, matrix,
list and dropdown slicers, column, bar, line, pie, donut, scatter, multi-row card, KPI; Gallery B:
stacked column, 100% stacked column, stacked bar, area, card, list slicer) shows which key
paints where: any pixel of a candidate colour proves the key draws it. Exact-colour pixel counts,
with the bounding box of the near matches:

- **`foregroundNeutralTertiary` (Fourth-level elements)** `#9B30FF`: 600 px, a 2 px vertical bar,
  displayed x 1008, y 857-1030: the **multi-row card's left accent bars**.
- **`backgroundLight` (Third-level elements)** `#4639FF` (the value the user set in probe 46): 721
  exact px (1,323 within 6 per channel) at displayed x 1465-1898, y 271-312: the **dropdown
  slicer's border** (the closed "All" box).
- Both probe 46 findings repeat: `foregroundNeutralSecondary` (13,668 px on Gallery A, 11,647 on B,
  the secondary grey text) and `disabledText` (3,144 px, the Filters pane's left edge).
- **Nothing was seen of `foregroundNeutralLight`, `backgroundNeutral` (Secondary background),
  `backgroundDark`, `tableAccent` and `shapeStroke`**: zero exact pixels and zero near pixels on
  either page, though the pages hold a table, a matrix, a list slicer, every chart type above and a
  KPI. Static captures only: hover, selection, focus, disabled and error states, and visual types
  Blueprint doesn't build (buttons, shapes, images, text boxes) were not looked at, so this is
  "not seen", never "unused". In those static states the list slicer's checkboxes, the table and matrix
  grids and rules, and the chart axes and gridlines show none of the five.
- Predictions: H1 held (two more keys paint). H2's guesses were wrong in detail: the slicer border is
  `backgroundLight`, not `backgroundNeutral` or `shapeStroke`, and the table and matrix grids take no
  `tableAccent`. H4 (a reload changes no `visual.json`) was not retested: the report was freshly
  opened and nothing on disk changed.
- Updates probe 46's "Not recorded" list: of the seven keys not seen painting there, two now are.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 49** (`scripts/probe_accept_structural.py`,
measured with `scripts/probe_pixels.py`; evidence `docs/probes/49-accept-structural.diff`; the
financial demo PBIP, not fixture 02, so not replayed; bridge captures local only). The acceptance
half of probes 46 and 48: the theme was written by `bp theme --replace-theme` from
`palette.second_level|third_level|fourth_level|disabled_text`, nothing by hand. Set E was chosen at
Chebyshev distance >= 59 from every colour used in this theme before, so a drawn pixel proves
Blueprint's value and not probe 46's hand-written one.

- **Desktop draws what `bp theme` wrote, in the places probe 48 measured.** Exact pixel counts on
  Gallery A: `second_level` `#00E5FF` 13,681 px of secondary text (13,668 in probe 48),
  `third_level` `#FF00FF` 721 px of the dropdown slicer's border and `fourth_level` `#7CFC00`
  600 px of the multi-row card's accent bars (both the same count **and the same bounding box** as
  probe 48), `disabled_text` `#8B008B` 3,144 px of the Filters pane edge. **Zero** pixels of all
  four hand-written values remain.
- **The dialog shows them**: First-level `#1F2A33`, Second-level `#00E5FF`, Third-level `#FF00FF`,
  Fourth-level `#7CFC00`, Background `#F7F4EC`.
- **A key the guidelines don't set falls back to the base theme**: `bp theme` regenerates the whole
  file, so probe 46's hand-written `foregroundNeutralLight`, `backgroundNeutral`, `backgroundDark`,
  `tableAccent` and `shapeStroke` were not written again, and the dialog showed Secondary
  background as Fluent2's `#C7C7C7`. Dropping them changed nothing visible, which is what probe 48's
  zero pixel counts predicted.
- **Ctrl+S kept `blueprint-theme.json` byte for byte** and wrote no second theme file. Desktop
  deleted the old, no-longer-referenced theme file that `--replace-theme` leaves behind and removed
  its `resourcePackages` item (as in probes 43 and 45), and rewrote `pages.json` `activePageName`.
- **One `visual.json` changed, for a reason that is not about colour**: the scatter chart's `X`
  projection gained `"active": true`, which Desktop adds itself on save (probes 34, 36; the one flag
  Blueprint leaves to it). No visual gained any colour property: a structural colour is not stored
  in a visual. This refuted the prediction "changes no `visual.json`", which overlooked the known
  scatter behaviour.
- Re-running `bp theme` and `bp apply` on the saved report: No changes. `bp check`: no `palette`
  finding (the one warning is the gallery page's 12 visuals against `max_visuals`, by design).

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 50** (`scripts/probe_hover.py`, captured with
`scripts/hover_capture.ps1` and measured with `scripts/probe_pixels.py`; probe 48's report
unchanged, nothing written and nothing saved, so there is **no evidence diff**: the result is the
pixel counts here; captures local only). The five structural keys probes 46 and 48 saw no pixels of,
in the states those probes could not reach. The bridge can only screenshot a report page, which
never shows a transient state, so this probe drives the real cursor and photographs the whole
screen (1536x864, where a bridge capture is 2834x1587).

- **None of `foregroundNeutralLight` `#FF6A00`, `backgroundNeutral` `#3BFFD0`, `backgroundDark`
  `#8A5A2B`, `tableAccent` `#0000FF` or `shapeStroke` `#FF0000` appeared in any state tried**:
  zero exact pixels in all 15 captures (one stray near-match of `backgroundDark` was a single
  pixel in the right-hand pane, Desktop chrome). Tried: **hover** over a table row, a matrix row, a
  table header, a list slicer item, the dropdown slicer, a column bar, a bar, a line, a pie slice
  and a multi-row card; **selection** of a slicer item and of a column bar; **focus** (Tab); a
  table **style preset** ("Bold header"); and an inserted **rectangle shape** and **blank button**.
- **The captures do catch these states**, so the zeros are evidence and not a missed state: hovering
  a table row changed 3,089 px, a slicer item 7,097 px, a column bar 35,131 px (its tooltip), and
  clicking a slicer item changed 45,145 px across the page (the cross-filter). A hover whose target
  has no hover styling changed 0 px (the multi-row card).
- What those states *do* use: the tooltip and hover chrome draw in dark greys (`#1D1D1D`,
  `#292929`, this Desktop's dark UI theme) and a chart tooltip's body takes the theme's
  **`background`** (18,755 px of `#F7F4EC` appeared when hovering a column bar).
- **A table's "Bold header" style preset paints the header with the theme's `foreground`**
  (`#1F2A33` sampled), not `tableAccent`.
- **A shape's border defaults to the shape's own fill colour**, not `shapeStroke`: the inserted
  rectangle's border was on by default (Format > Shape > Style > Border) and the same colour as the
  fill (the first data colour).
- Consistent with probe 47: the base theme styles `actionButton`, `pageNavigator`,
  `bookmarkNavigator`, `textSlicer` and `advancedSlicerVisual` with `ThemeDataColor` references,
  which resolve to **data colours**, not to structural keys. So a button or a new-style slicer
  takes the palette, which is why inserting one showed none of the five.
- **Still not seen, and still not "unused".** Not tried: a Power BI theme's modern structural key
  names (`firstLevelElements`, `secondLevelElements`, `thirdLevelElements`, `fourthLevelElements`,
  `secondaryBackground`), which may be the live names and these five the legacy aliases of a
  retired slot — a hypothesis for a later probe, not evidence; conditional formatting; the
  service rather than Desktop; and a light Desktop UI theme.

**Verified 2026-11-13, Desktop 2.159.1231.0, probe 51** (`scripts/probe_modern_structural.py`,
measured with `scripts/probe_pixels.py`; evidence `docs/probes/51-modern-structural.diff`; probe
49's report, the financial demo PBIP, not fixture 02, so not replayed; captures local only).
Power BI's **modern** structural key names, and which form Desktop writes. The four legacy keys
`bp theme` had written were replaced by modern names with new loud colours, and `disabledText`
was dropped and not replaced.

- **Desktop reads the modern names.** `secondLevelElements` `#0000D2` drew 14,932 px of secondary
  text, `thirdLevelElements` `#00FF00` 721 px of the dropdown slicer's border (the same bounding
  box and count as the legacy key in probes 48 and 49) and `fourthLevelElements` `#F000A5` the
  multi-row card's 600 px of accent bars. The dialog showed all of them. So
  `foregroundNeutralSecondary` = `secondLevelElements`, `backgroundLight` = `thirdLevelElements`
  and `foregroundNeutralTertiary` = `fourthLevelElements` are alias pairs, which is why probe 46's
  dialog labels looked mismatched against the legacy names.
- **`secondaryBackground` `#00FF69` and `tableAccent` `#5AFF5A` still paint nothing**, as their
  legacy forms did (probes 48, 50). Modern names reach no element the legacy ones didn't.
- **`disabledText` is a narrower override of `fourthLevelElements`.** With `disabledText` gone, the
  Filters pane's left edge drew `fourthLevelElements`, 3,144 px: the exact count `disabledText`
  drew in probes 48, 49 and 46. So that element falls back from `disabledText` to the fourth-level
  colour, rather than to the base theme.
- **Desktop writes the legacy name.** Setting Third-level to `#FF0000` in *Customize current theme*
  saved `"backgroundLight": "#FF0000"` **appended at the very end of the file, after
  `visualStyles`**, while **keeping** `thirdLevelElements: "#00FF00"`. A theme file can therefore
  hold both forms of one colour with different values.
- **The legacy name wins, by name and not by file order.** With both present the slicer border drew
  `#FF0000` (721 px, modern green zero), both when `backgroundLight` was last in the file and after
  it was moved above `thirdLevelElements`.
- **So writing the legacy names is right** (`guidelines.STRUCTURAL`): they are what Desktop itself
  writes, and what wins if a hand-edited theme carries both. Writing modern names would work until
  someone touched the dialog, after which Blueprint's value would be shadowed by Desktop's.
- Not probed: `firstLevelElements` (`bp theme` pins every text class's colour from `palette.text`,
  which would mask it), the modern names in the service rather than Desktop, and whether a
  `hyperlink`, `null` or `shapeStroke` modern alias exists.

**Verified 2026-11-10, probe 29** (`scripts/probe_aggregate_format.py`; evidence
`docs/probes/29-aggregate-format.diff`, fixture 02, all content invented). Each aggregation was
chosen on a **fresh** field, because an aggregation changed in place keeps the field's old
`queryRef` (probe 13, and seen again here in step 08).

- **Every `Function` code**, from Desktop's own output. The codes do **not** follow the menu
  order, and the two counts are the trap: the UI's "Count" is 5 and "Count (Distinct)" is 2.

  | Desktop's menu | `Function` | `queryRef` | `nativeQueryRef` |
  |---|---|---|---|
  | Sum | 0 | `Sum(Sales.Amount)` | `Sum of Amount` |
  | Average | 1 | `Avg(Sales.Amount)` | `Average of Amount` |
  | Count (Distinct) | 2 | `Count(Sales.Amount)` | `Count of Amount` |
  | Minimum | 3 | `Min(Sales.Amount)` | `Min of Amount` |
  | Maximum | 4 | `Max(Sales.Amount)` | `Max of Amount` |
  | Count | 5 | `CountNonNull(Sales.Amount)` | `Count of Amount` |

- **`nativeQueryRef` is a display name, unique within the visual.** Count and distinct count of
  one column are both "Count of <Column>" (the user saw "Count of Country" for both in the
  wells), so when the second one collided Desktop wrote `Count of Amount1`. A spec binding both
  of the same column in one visual is refused rather than guessing that suffix rule.
- **Changing an aggregation in place leaves a stale `queryRef`:** step 08's distinct count of
  `Country` still said `"queryRef": "Sales.Country"`. Never copy a shape from a changed field.
- **A per-visual data format is a projection key**, exactly where the vendored schema
  (visualConfiguration 2.8.0) describes it: `"format"`, a format string "scoped to the visual",
  beside `queryRef`/`nativeQueryRef`. Desktop wrote a three-part positive;negative;zero string
  carrying the **locale's** currency symbol:
  `"format": "\"₹\" #,0.###############;\"₹\" -#,0.###############;\"₹\" #,0.###############"`.
  So a format is a string the client gives, not a name Blueprint maps: a `currency` alias would
  have to invent a symbol that the probe shows is the user's choice.
- **A measure's format is a different thing:** setting Format on the ribbon (Measure tools)
  changed TMDL only — `formatString: \$#,0.###############;(\$#,0.###############);…` — and left
  the report untouched. The model is read-only to Blueprint, so `format:` is the report-side one.
- **No "Display units" on the new card** in this build: that part of the probe (step 10) was
  skipped, so display units stay unverified.

**Verified 2026-11-10, probe 30** (`scripts/probe_apply_aggregate.py`; evidence
`docs/probes/30-apply-aggregate.diff`). Probe 29 recorded Desktop's own shapes; this one is the
other claim, that **Desktop accepts them from Blueprint**. `bp apply` built two pages on fixture
02 — all six aggregations across cards and column charts, and four format strings across cards, a
column chart and a table mixing an aggregated column with a measure — and the user refreshed and
saved.

- **Desktop drew every one** (bridge captures, `_screenshots/30-apply-aggregate/`): Sum 500,
  Average 125.00, distinct count 4, Min FR 50 / UK 100, Max FR 150 / UK 200, Count 2 / 2, and the
  formats as `500`, `500.00`, `$ 500.00`, a percent axis, and `$200.00`/`$300.00` on the
  aggregated table column beside an unformatted measure. Desktop wrote its own subtitles from the
  bindings ("Min of Amount by Country"), so it read them as its own.
- **The save changed nothing Blueprint wrote.** No `queryRef`, `nativeQueryRef`, `format`,
  `Aggregation` or `Function` differs. Desktop only raised each changed file's `$schema`
  2.13.0 -> 2.14.0, added its usual condition-less auto `filterConfig` (here an `Advanced` filter
  on the aggregated field) and rewrote `pages.json` `activePageName`, all of which it does to any
  visual it touches.

- **Aggregation codes:** "Average of Amount" is `Function: 1` and "Count of Region" (a text column) is
  `Function: 5`. Desktop kept the field's old `queryRef` (`Sum(Sales.Amount)` on the Average,
  `Sales.Region` on the Count), so a `queryRef` says nothing reliable about the aggregation.
- The reader reads these as `date_level` fields (`Sales[Order Date].Year` in the manifest) and
  `aggregation` fields (`Average(Sales[Amount])`).

**Verified 2026-11-09, probe 16** (`scripts/probe_user_hierarchy.py`; evidence
`docs/probes/16-user-hierarchy.diff`, fixture 02, all content invented). A hierarchy built in the
Data pane (Create hierarchy on Country, renamed Geography, then Region added):

- **TMDL:** a table member `hierarchy Geography` (one tab, with a `lineageTag`) holding `level
  Country` and `level Region` (two tabs), each with `lineageTag` and `column: <column>`, in level
  order. `semantic.py` reads it as `hierarchies[("Sales", "Geography")] = ("Country", "Region")`.
- **In a visual each level is its own projection**, the same `HierarchyLevel` as a date hierarchy
  but on the table directly: `{"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression":
  {"SourceRef": {"Entity": "Sales"}}, "Hierarchy": "Geography"}}, "Level": "Country"}}`,
  `"queryRef": "Sales.Geography.Country"`, `"nativeQueryRef": "Geography Country"`. On a column
  chart's X-axis the levels are a drill-down (Country `active`, Region not). `sortDefinition` sorts by
  the same `HierarchyLevel` fields.
- **Dragging one level into a table added the whole hierarchy** (Country and Region, no `active`).
- The reader reads these as `hierarchy_level` fields, shown as `Sales[Geography].Country`. A spec
  binds one by writing it like a column (`Sales[Geography]`). `apply` expands it to these level
  projections, matching Desktop's step 03 and 04 queries exactly (first level `active` in `Category`,
  no `active` in a table's `Values`). It's allowed in the column chart's category and the table's
  columns, and (probe 18) in the bar, pie and line charts' categories; elsewhere it's refused as unverified.
- **Desktop accepts these as written (probe 17,** `scripts/probe_apply_hierarchy.py`; evidence
  `docs/probes/17-apply-hierarchy.diff`). Probe 16's hierarchy was added to fixture 02's TMDL, then
  `bp apply` ran with a column chart and a table on `Sales[Geography]`. Both were drawn: the column
  chart showed UK and FR and drilled to regions, and the table showed Country, Region and Total Amount.
  The X-axis well showed Geography. On save Desktop kept the queries apart from the drill `active` flags,
  kept the annotations, and added only the automatic `filterConfig` filters. It also raised both visuals'
  `$schema` from 2.13.0 to 2.14.0, so a re-apply rewrites **only the manifest**, which records schema
  versions and is now stale.
- **Bar, pie and line charts bind it the same way (probe 18,** `scripts/probe_bar_pie_hierarchy.py`;
  evidence `docs/probes/18-bar-pie-hierarchy.diff`). With Geography dragged onto a clustered bar
  chart's Y-axis, a pie's Legend and a line chart's X-axis, each got `Category` = the two
  `HierarchyLevel` projections (Country `active`, Region not) plus `Y` = the measure, the same as the
  column chart in probe 16. All three drilled from Country to Region. On the line chart this verified a
  drill-down *through a hierarchy*; a list of plain columns came with probe 27.
- **Desktop accepts Blueprint's bar, pie and line charts on a hierarchy (probe 19,**
  `scripts/probe_apply_hierarchy_charts.py`; evidence `docs/probes/19-apply-hierarchy-charts.diff`).
  All three were drawn with their titles, showed UK and FR, and drilled to regions and back. On save
  Desktop kept their queries apart from the drill `active` flags, kept the annotations, and added only
  the automatic `filterConfig` filters.
- **Slicer, matrix, and charts with two measures (probe 20,** `scripts/probe_slicer_matrix_measures.py`;
  evidence `docs/probes/20-slicer-matrix-measures.diff`). Built in Desktop on fixture 02 after
  adding `Target Amount = 600` (TMDL as in probe 10). The user saved without snapping between
  steps, so the evidence is one section, the final state; what plain open-and-save rewrites isn't
  re-recorded here (probe 12 did).

  | Desktop (wells) | `visualType` | `queryState` | Desktop adds |
  |---|---|---|---|
  | Slicer (plain): Field = Country, Region | `slicer` | `Values`: both columns, in well order, **each `"active": true`** | `expansionStates` (an expanded node, view state), `filterConfig`, `drillFilterOtherVisuals` (no sort) |
  | Matrix: Rows, Columns, Values | `pivotTable` | `Columns` (Region, `active`), `Rows` (Country, `active`), `Values` (Total Amount, Target Amount in well order, no `active`); roles alphabetical | `filterConfig` (Categorical for columns, Advanced for measures), `drillFilterOtherVisuals` (no sort) |
  | Clustered column / bar, line: two measures on the value axis | unchanged | `Category` as before; `Y`: **one projection per measure**, no `active` | `sortDefinition` descending on the first `Y` measure (`isDefaultSort`), `filterConfig` |

  - Slicer style **Dropdown** is `visual.objects.data[0].properties.mode = Literal "'Dropdown'"`.
    Blueprint doesn't write it (Desktop's default style applies).
  - Each chart showed two series with a legend (user). The charts' `Y` lists Target Amount first
    and the matrix Total Amount first: that's the order the fields were dropped in. **Desktop
    doesn't reorder `Y`** (probe 21: Blueprint wrote Total first, and Desktop's save kept it).
  - Not probed, so not accepted by the contracts: a model hierarchy in a slicer or matrix, and a
    line chart with a Legend and more than one measure (Desktop allows one `Y` value then).
  - Blueprint renders all five exactly as Desktop wrote them, `active` included
    (`tests/test_probe_replay.py::test_20_spec_writes_desktops_queries`). `active` depends on the
    visual type: chart `Category`, slicer `Values`, matrix `Rows`/`Columns` (`render.ACTIVE_BY_TYPE`).
- **Desktop accepts Blueprint's slicer, matrix and two-measure charts (probe 21,**
  `scripts/probe_apply_slicer_matrix.py`; evidence `docs/probes/21-apply-slicer-matrix.diff`). The
  first probe driven through the Desktop Bridge CLI (`scripts/desktop.sh`): opened, inspected with
  two page captures, then the user refreshed the data and saved. All five visuals drew with their
  titles; the slicer as a list (FR > East, West; UK > North, South), the matrix with Region across
  and both values under each, each chart two series with the legend Total Amount, Target Amount.
  On save Desktop changed no query (`test_21_desktop_kept_every_query_blueprint_wrote`), kept the
  annotations, and only added `filterConfig` and raised `$schema` to 2.14.0 on the bar and line
  charts (as in probes 17, 19); the slicer, matrix and column chart files weren't rewritten.
- **Chart variants and the Dropdown slicer, as candidate shapes (probe 22,**
  `scripts/probe_chart_variants.py`; evidence `docs/probes/22-chart-variants.diff`). Blueprint wrote
  each candidate as a verified sibling's query under another `visualType`, and Desktop opened them:

  | Spec type | `visualType` | `queryState` (as written and drawn) |
  |---|---|---|
  | `stacked-column` | `columnChart` | `Category` (column, `active`), `Series` (Legend column, no `active`), `Y` |
  | `stacked-column-100` | `hundredPercentStackedColumnChart` | as `columnChart` |
  | `stacked-bar` | `barChart` | as `columnChart` |
  | `donut` | `donutChart` | `Category` (Legend, `active`), `Y`, as the pie |
  | `area` | `areaChart` | `Category` (`active`), `Series` (Legend), `Y`, as the line chart |
  | slicer `options: {style: dropdown}` | `slicer` | `objects.data[0].properties.mode = 'Dropdown'` (probe 20's literal) |

  One page capture showed each drawn correctly with data and no error (the stacks by Region, the
  donut's shares, the slicer as a dropdown; the area chart as one point per region, because each
  region belongs to one country in the fixture). Desktop reported no unsaved changes, and a Ctrl+S
  wrote nothing: **an untouched open isn't dirty, so it doesn't save** (probe 21's first save
  attempt was the same). So the evidence is "drawn as written, nothing to change", not a save
  diff. Verified only as probed: one category column, one measure, the donut without Details.
- **Drill-downs, measure lists, Details, data labels and legend position on candidates (probe 23,**
  `scripts/probe_chart_options.py`; evidence `docs/probes/23-chart-options.diff`). Opened through
  the bridge, then changed on disk and **reloaded** (`file.reload`) four times, one page capture per
  round; every candidate drew as written, with no error and nothing dirty.

  | Verified | On | How Desktop drew it |
  |---|---|---|
  | `Category` drill list (Country, Region, both `active`) | `columnChart`, `hundredPercentStackedColumnChart`, `barChart`, `donutChart` | expanded to Country > Region |
  | `Y` with two measures | `barChart`, `columnChart`, `hundredPercentStackedColumnChart`, `areaChart` | the measures stacked (100%: as percentages), or two areas |
  | Details `Series` = Region | `donutChart` | Region segments within each country |
  | `objects.labels[0].properties.show = Literal "true"` | `clusteredColumnChart`, `columnChart`, `hundredPercentStackedColumnChart`, `barChart` | data labels on the bars |
  | `objects.legend[0].properties.position = Literal "'Right'"`, `"'Top'"`, `"'Left'"` | Right and Top on `clusteredColumnChart`, Top on `hundredPercentStackedColumnChart`, Left on `barChart` | the legend moved there |

  - `'Bottom'` drew like every other chart because the theme's default is bottom, so it was
    settled by probe 28 (below). The positions are treated as verified on the chart types that
    offer the option (the property is the same object on each).
  - Several measures together with a Legend on the stacked and area charts: refused by Desktop
    (probe 28).
- **Desktop saves bp apply's chart variants and options unchanged (probe 24,**
  `scripts/probe_apply_variants.py`; evidence `docs/probes/24-apply-variants.diff`). Probes 22 and
  23 had no save diff (nothing dirty). Here `bp apply` built every shape they verified from the
  shipped contracts (14 visuals on two pages, no data cache); the user clicked Refresh now and
  saved. The save landed (the model, base theme and cache were rewritten, byte-identical), and **no
  page or visual file was rewritten**: no `filterConfig` added, no `$schema` raised
  (`test_24_desktops_save_kept_every_blueprint_file`). Re-applying the specs afterwards changes
  nothing. This completes probes 22 and 23's evidence with a real save.
- **Desktop takes Blueprint visuals rebound in place (probe 26,** evidence
  `docs/probes/26-rebind.diff`; built on a copy of probe 21's final state, so its sections replay
  21 first). A re-applied spec rebound three charts (Country with two measures → Region with one),
  swapped a matrix's rows and columns, and cut a slicer to one field. `render.with_bindings`
  rewrote each query as for a new visual and dropped Desktop's own condition-less `filterConfig`
  filters on fields no longer bound (the bar and line charts had them from probe 21's save), the
  sort if it named a gone field, and stale `expansionStates`; formatting, title and position were
  kept. Opened through the bridge: every visual drew with its new fields (one page capture), with
  Desktop's automatic subtitles following the new bindings. Nothing dirty, so no save.
- **A drill-down of plain columns on line and area charts; one Legend column only (probe 27,**
  `scripts/probe_line_drill_legend.py`; evidence `docs/probes/27-line-drill-legend.diff`). Candidates
  on fixture 02 plus probe 14's Order Date, opened through the bridge; the user clicked Refresh now
  and saved, and one page capture followed.

  | Candidate | `visualType` | How Desktop drew it |
  |---|---|---|
  | `Category` drill list (Country, Region, both `active`), the column chart's shape | `lineChart`, `areaChart` | expanded: East, West under FR; North, South under UK |
  | `Series` = Country, Region (two Legend columns, no `active`) | `lineChart`, `areaChart` | no chart, only the error "There's too many columns in the Legend bucket. Please remove some." |

  - The save landed (the data cache was rewritten) and **changed no report or model file**, the
    erroring visuals included (`test_27_desktops_save_kept_every_file`).
  - So `line` and `area` take a list on `category` (a drill-down), rendered exactly as drawn
    (`test_27_drill_down_specs_write_what_desktop_drew`), and the Legend stays one column: a list is
    refused before anything is written. A drill-down together with a Legend: drawn (probe 28).
- **Legend combinations and the 'Bottom' position (probe 28,** `scripts/probe_legend_combos.py`;
  evidence `docs/probes/28-legend-combos.diff`). Candidates on the demo's model with its refreshed
  data cache, opened through the bridge, one capture per page; nothing dirty, so no save. The
  guidelines theme (`bp theme`) had its default legend position set to Top.

  | Candidate | `visualType` | How Desktop drew it |
  |---|---|---|
  | `Category` drill list (Country, Region, both `active`) + `Series` = Order Date | `lineChart`, `areaChart`, `columnChart`, `hundredPercentStackedColumnChart`, `barChart` | expanded Country > Region, one colour per order date |
  | `Y` = two measures + `Series` = Region | `columnChart`, `hundredPercentStackedColumnChart`, `barChart`, `areaChart` | no chart, only "There's too many columns in the Legend bucket. Please remove some." |
  | `objects.legend[0].properties.position = Literal "'Bottom'"`, theme default Top | `clusteredColumnChart` | legend below the chart (the same chart without it: on top) |

  - So a drill-down may go with a Legend on line, area and the stacked charts, several measures
    with a Legend stay refused (now Desktop's own error; on the line chart Desktop's UI allows one
    `Y` value with a Legend, probe 20), and `legend: bottom` is offered with top, left and right.
  - A theme's `visualStyles["*"]["*"].legend = [{"position": "Top"}]` set every chart's default
    legend position (seen on the control chart); Blueprint doesn't write it.

## Filters, probe 54

**Verified 2026-12-13, probe 54** (`scripts/probe_visual_filters.py`; evidence
`docs/probes/54-visual-filters.diff`, fixture 02, by hand: every filter made in Desktop's Filters
pane, on a column chart and a table `bp apply` built; all content invented). Ranked first by
`scripts/survey_formatting.py` on the three samples (counts only): 63 user-made filters, 37 on
pages and 26 on visuals, every condition a column compared with literals.

- **Expanding the pane** gave each visual one automatic filter per bound field, in well order:
  `{name, field, type}`, no `howCreated`, no `filter`. `field` is the projection's expression
  without `queryRef`s: a column is `Categorical`, a measure `Advanced` (as probe 33), and a column
  **summarised in the visual is an `Aggregation`** (`Function` 0 for the table's sum) and also
  `Advanced`.
- **Every condition** is `filter = {Version: 2, From: [{Name: "s", Entity: "Sales", Type: 0}],
  Where: [{Condition: ...}]}`, its field written against the alias (`SourceRef: {Source: "s"}`).
  - Ticking one value in a basic card: `In: {Expressions: [<column>], Values: [[Literal
    "'UK'"]]}` (one inner list per value). Current Desktop writes `In`; the samples' `Or` chains
    of `Comparison` Equal are an older Desktop's.
  - Select all, then untick a value: `Not: {Expression: {In: ...}}` **plus**
    `objects.general[0].properties.isInvertedSelectionMode = Literal "true"` on the filter.
  - Advanced, "is greater than 100" on the summed column: `Comparison: {ComparisonKind: 1, Left:
    <the Aggregation>, Right: Literal "100L"}`. **Prediction P4 failed**: the left side is the
    `Aggregation`, not the column, so it filters the visual's summed values, not the rows (with
    fixture 02 the two agree: UK/South 200 and FR/East 150 remained). `100L` is an int64 literal.
- **`howCreated: "User"` marks only a filter dragged into the pane** (a page filter, a visual
  filter on a field the visual doesn't bind). A filter edited inside an automatic card gains a
  `filter` but **never** `howCreated`; Desktop doesn't tell it from one it made itself by any key.
- **A page filter** lives in `page.json` `filterConfig.filters`, same shape, `howCreated: "User"`.
  Nothing ticked is a filter with no `filter`; ticking North added `In ['North']`; **Clear filter
  removed the `filter` and kept the filter** (no condition, still `User`).
- **A visual filter on a field the visual doesn't bind** (Region on the Country chart, East
  ticked) is appended after the automatic ones with `howCreated: "User"` and an `In`. Adding it
  made Desktop write **`ordinal` 0, 1, 2 on every filter of that visual** and
  **`filterSortOrder: "Custom"`** on its `filterConfig`, though the order didn't change. Page and
  visual filters combine with AND: with North on the page, the not-UK chart and the over-100
  table drew nothing, and the chart's Region card offered no values to tick (step 8 was redone
  with the page filter cleared: one FR bar, 150).
- **Names are kept** across every later save (P8): the only key that can say a filter is
  Blueprint's, since a filter container takes no `annotations` (`filterConfiguration` 1.3.0).
- **Re-apply keeps them all**: `bp apply` of the unchanged spec over Desktop's save writes only
  the manifest, and rebinding the chart (Country to Region) leaves its `filterConfig` byte for
  byte, because `render.with_bindings` drops only condition-less filters without `howCreated` on
  fields no longer bound (`tests/test_probe_replay.py::test_54_rebinding_keeps_every_filter_the_user_made`).
- Not probed: filters on a measure, Top N, relative dates, report-level filters, locked/hidden
  filters, `requireSingleSelect` (all at 0 in the survey).

## Filters Blueprint writes, probe 55

**Verified 2026-12-13, probe 55** (`scripts/probe_filter_candidates.py`; evidence
`docs/probes/55-filter-candidates.diff`, fixture 02, candidates: `bp apply` built seven column
charts (Country by Total Amount) on two pages, then the probe added `filterConfig` in probe 54's
shapes with names from `pbir/ids.py`; all content invented). Step 01 was a refresh and save with
the **Filters pane never opened**; step 02 opened it and clicked every chart.

- **Every chart drew as predicted** (the user checked each against the table in the probe's
  STEPS). `In`, `Not(In)` + `isInvertedSelectionMode`, `In` on a field the chart doesn't bind,
  and two page filters (Region with no condition, Country `In ['FR']`) all applied.
- **An advanced filter on the plain column filters rows** (P1): `Comparison` `ComparisonKind` 1,
  `Left` the **column** `Amount`, `Right` `Literal "100L"`, `type` "Advanced", on a chart that
  doesn't bind Amount, drew UK 200 and FR 150 (the rows over 100). Probe 54's form, with the
  visual's `Aggregation` on the left, compares the visual's sums instead. The left side decides.
- **Kept byte for byte through both saves, pane collapsed or not:** every condition; every name
  Blueprint wrote (P8); a condition-less `howCreated: "User"` filter **on a visual** and **on a
  page** (P3, the question the probe existed for); `ordinal: 0` with `filterSortOrder: "Custom"`
  (P5); and the `Not(In)` + `isInvertedSelectionMode` filter on a bound field, `User` and all.
- **P4 failed: a save with the pane collapsed still rewrote two charts.** Both held a basic `In`
  on **Country, which the chart binds**. Desktop treated each as its own automatic card for that
  field: on the one marked `"User"` it **removed `howCreated`**, and on both it **appended the
  automatic filter for the bound measure** (`Total Amount`, `Advanced`, no condition), with a
  fresh name. The condition and the name of Blueprint's filter were untouched. The `Not(In)`
  filter on the same bound field was not rewritten, and nothing here says why.
- **P6 held only in part:** step 02 added the automatic filters (Country, Total Amount) only to
  the chart that had **no** `filterConfig` (on Page Filters). The six charts that had one gained
  nothing, though each was clicked with the pane open (the user saw Country and Total Amount
  cards on the Page Filters chart). No chart got a second filter on a field it already had.
- No `ordinal` was added anywhere (P7). `bp check` found no `format` problem in any `visual.json`
  or `page.json` (P9); `report.json` has probe 54's 3.4.0 warning.
- **What this means for a writer:** write every filter with `howCreated: "User"` (a
  condition-less one survives only with it; probes 05 and 21 saw unmarked ones dropped), expect
  Desktop to take `howCreated` off a basic filter on a bound field and to add automatic filters
  beside Blueprint's, and know Blueprint's filters by name alone. A re-apply of both specs over
  the save writes only the manifest
  (`tests/test_probe_replay.py::test_55_what_desktop_kept_of_the_filters_blueprint_wrote`).

## Spec filters accepted, probe 56

**Verified 2026-12-13, probe 56** (`scripts/probe_accept_filters.py`; evidence
`docs/probes/56-accept-filters.diff`, fixture 02, an **acceptance** probe: every filter came from a
spec through `bp apply`, nothing was written by hand; all content invented). Three pages, nine
Country-by-Total-Amount charts. Steps: 01 refresh and save with the Filters pane collapsed, 02
pane open and every chart clicked, 03 a filter edited in the pane, then a Blueprint re-apply of
changed specs while Desktop had the report open (reloaded through the bridge), 04 a save. The
user reported no chart that differed from the expected bars in the probe's STEPS.

- **Every condition Blueprint wrote drew as specified and was kept byte for byte**, names
  included: `ComparisonKind` **2, 3 and 4** on a plain column mean greater-or-equal, less-than and
  less-or-equal (P1, P2: `>= 150` kept FR/East 150, `<= 150` kept it and `< 150` didn't); whole
  numbers inside `In` (`100L`, `150L`); the doubled apostrophe `'O''Neil'`; the alias `s`; a
  page's `not_in` (`Not(In)` + `isInvertedSelectionMode`, P3); and an advanced filter on the
  visual's `Aggregation` written with `howCreated: "User"` (P4, it filtered the sums).
- **P5 failed: the step-01 save, pane collapsed, changed no visual at all.** In probe 55 the
  same kind of save took `howCreated` off a basic `In` on a bound field and added an automatic
  filter beside it; here a-quote (the same shape) was untouched until step 02. What decides it
  is not known; a writer must allow either.
- **P6 failed: step 02 appended Desktop's automatic cards to every chart**, Blueprint filter or
  not: Country (`Categorical`) and Total Amount (`Advanced`), no condition, no `howCreated`, fresh
  names, after Blueprint's own. Probe 55 saw them added only to the chart with no
  `filterConfig`. Step 02 also took `howCreated` off the two Blueprint filters **on a bound
  field**: a-quote's `In` on Country, and a-sum's comparison on the bound sum, which got no
  Total Amount card (the chart binds no measure). Filters on unbound fields kept `howCreated`.
- **A Desktop edit (P7)** changed only the `In` value (North to South): no `ordinal`, same
  name. `bp apply` with the unchanged specs refused, naming only edit-me's Sales[Region].
- **The re-apply (P8)** with changed specs and `--overwrite-edits` put Blueprint's Country filter
  **in place of** Desktop's empty automatic Country card on auto-later (the Total Amount card
  kept, Blueprint's filter now after it), removed a-quote's dropped filter (Desktop's automatic
  filter kept), rewrote a-lt's value and put edit-me back to North. Desktop drew it all.
- **Step 04 (P9) rewrote no page or visual file**: Desktop saved only the report- and
  model-level files, byte for byte. A re-apply of the final specs changes nothing, the manifest
  included.
- `bp check` found no `format` problem in any `visual.json` or `page.json` (P10); `report.json`
  keeps the 3.4.0 warning.

**Still open:** the query alias for a table whose name doesn't start with `s` (Blueprint uses
the first letter lowercased, `t` if it isn't a letter; fixture 02 has one table), and what makes
Desktop rewrite a bound field's filter on one save and not another (P5).

## Images, buttons and shapes, probe 59

**Verified 2026-12-13, probe 59** (`scripts/probe_elements.py`; evidence
`docs/probes/59-elements.diff`, fixture 02, by hand: `bp apply` built pages Elements and Second,
the probe wrote two invented icons, `icon.png` (32x32 teal) and `icon.svg` (a teal circle), and
the user inserted every element in Desktop; all content invented). The elements landed on the
fixture's own **Overview** page (1920x1080), the page Desktop opened on; that changes none of the
shapes. The survey had found 3 images in the samples (each `general.imageUrl`, an older form),
and no buttons or shapes.

- **An inserted image is its file** (P1, P2): Desktop copied `icon.png` byte for byte to
  `StaticResources/RegisteredResources/icon<digits>.png` (`icon2888382142243149.png`), and
  `icon.svg` the same way (`icon464284311169176.svg`): **an SVG is stored exactly like a PNG**.
  `report.json` gained the `RegisteredResources` package (the fixture had none) with an item
  `{name, path, type: "Image"}`, `name` equal to `path`. Desktop keeps the items **sorted by
  name**, not in insertion order.
- **A repeated file is copied again** (P3): inserting `icon.png` a second time added a second
  file and item with new digits.
- **The image visual** (P1 failed on the shape): `visualType: "image"`, and
  `objects.image[0].properties.sourceFile.image` = `{name: Literal "'icon.png'"` (the original
  file name), `url: {expr: {ResourcePackageItem: {PackageName: "RegisteredResources",
  PackageType: 1, ItemName: <the stored name>}}}`, `scaling: Literal "'Normal'"}`, plus
  `visual.drillFilterOtherVisuals: true`; no `howCreated`. The samples' `general.imageUrl` is an
  older form Desktop no longer writes.
- **A blank button** (P4, in part): `visualType: "actionButton"`, `objects.icon[0]` =
  `{properties: {shapeType: Literal "'blank'"}, selector: {id: "default"}}`,
  `howCreated: "InsertVisualButton"`, dropped at 0,0 100x40.
- **A custom icon, text and a page link on it** (P5): `icon[0].properties` became
  `shapeType: 'custom'` plus `image: {image: {name, url, scaling}}`, the image's own shape, with
  a **new** resource file for the SVG (not the one step 03 stored). Text is two entries in
  `objects.text`: `{properties: {show: true}}` with no selector, and `{properties: {text:
  'Go'}, selector: {id: "default"}}`. The action is `visualContainerObjects.visualLink[0]` =
  `{show: true, type: 'PageNavigation', navigationSection: '<the page's folder name>'}` (not
  its display name).
- **A rectangle** (P6): `visualType: "shape"`, `objects.shape[0].properties.tileShape =
  'rectangle'` and `objects.rotation[0].properties.shapeAngle = 0L`,
  `howCreated: "InsertVisualButton"`.
- **An image's page link** (P7) is the same `visualLink` as the button's.
- No step changed a Blueprint page or visual, a re-apply of both specs changes nothing, and
  `bp check` found no `format` problem in any new file (P8).

**Open:** a shape's or button's fill and outline, button states (hover, press), bookmark and URL
actions, an image's other scalings. (An image Blueprint writes: accepted by probe 60.)

## Images, buttons and shapes accepted, probe 60

**Verified 2026-12-13, probe 60** (`scripts/probe_accept_elements.py`; evidence
`docs/probes/60-accept-elements.diff`, fixture 02, acceptance: everything built by `bp apply`
from two specs, with the probe's own layout `icon-header` (`[48, fill, 160]` header) and images
through the report's `.blueprint.yaml`; all content invented). Every prediction held.

- Desktop drew every element in its region (logo in the 48px cell, an icon button with text, a
  blank button, a rectangle, a PNG and an SVG image) and **followed every page link** (P1, P3):
  `navigationSection` = the page's folder name works when Blueprint writes it.
- Its save kept every element `visual.json`, the three stored images and the `RegisteredResources`
  items **byte for byte** (P2). **A stored image Blueprint named** (`logo<16 digits>.svg`) is
  kept as Desktop's own are, and **one stored file referenced by two visuals** stays one file:
  Desktop made no second copy (it copies a repeated *insert*, probe 59, not a shared reference).
  It changed only `activePageName`, `report.json`'s `$schema` (3.4.0) and
  `linguisticSchemaSyncVersion`, its own habits.
- **A stored image rewritten in place** (`reapply`: the logo recoloured, a button's text
  changed) drew after a plain reload, in both places, with no reopen (P4); Desktop caches
  nothing that hides it. The re-apply wrote those two files and Blueprint's manifest.
- Step 02's save changed nothing, a re-apply after it changes nothing, and `bp check` found
  nothing on either page (P5, P6).

## Tooltips, probe 61

**Verified 2026-12-16, probe 61** (`scripts/probe_tooltips.py`; evidence
`docs/probes/61-tooltips.diff`, fixture 02, by hand: `bp apply` built page Tips with a line, a
column chart and a pie, and the user did every tooltip step in Desktop, making the tooltip page
too; all content invented). The survey had found 1 Tooltips-well field in 78 visuals, no tooltip
page and no `visualTooltip`.

- **The Tooltips well** (P1, P2 held): role **`Tooltips`** in `queryState`, its projections the
  shape of any measure well, no `active`: a measure as in `Y`, a summed column as probe 29's
  `Aggregation` (`Function: 0`, `Sum(Sales.Amount)`, `Sum of Amount`). Same on the column, line
  and pie.
- **A text column in it** (P3 failed): Desktop chose what it labels **First**, which is
  `Function: 3` (**Min**), `queryRef` `Min(Sales.Region)`, but `nativeQueryRef`
  **`First Region`**, not `Min of Region`. So a text column's Min is named "First"; a numeric one
  (probe 29) is "Min of". No new code.
- Each well edit also made Desktop add its default `sortDefinition` (`isDefaultSort: true`) to
  that chart, its usual habit on a bound visual ("Visuals (Q6–Q11)").
- **A tooltip page** (P4 in part): a new page with *Allow use as tooltip* on and the *Tooltip*
  canvas is `page.json` `type: "Tooltip"`, `displayOption: "ActualSize"`, **`width` 400,
  `height` 300** (this Desktop's Tooltip preset, not the 320x240 predicted). No `pageBinding`
  until fields are added: the top-level `type` alone marks the page.
- A card on it (P5) is an ordinary `cardVisual`, dropped at 10,0 280x280.
- **The page's own tooltip fields** (P6 failed on the shape): dragging `Sales[Country]` into the
  page's well added a page filter `{name, field: Column, type: "Categorical",
  howCreated: "Drillthrough"}` (no condition) **and** `pageBinding` =
  `{name, type: "Tooltip", parameters: [{name, boundFilter: <that filter's name>,
  asAggregation: false, qnaSingleSelectRequired: false, fieldExpr: <the same Column>}]}`. No
  `acceptsFilterContext` (the samples' `Default` bindings have one).
- **Hiding the page** (P7 held) wrote `visibility: "HiddenInViewMode"` on it alone.
- **A chart pointing at it** (P8 in part): `visualContainerObjects.visualTooltip[0].properties`
  = `{section: Literal "'<the page's folder>'"}` only: no `show`, no `type`. The chart's query
  was untouched.
- **Type Report page, Page Auto** (P9) saved **nothing**: Auto is the state with no
  `visualTooltip`.
- No step changed a Blueprint page or visual beyond the step and `$schema`, and `bp check` found
  no `format` problem in any new file (P10). A re-apply of the Tips spec **refuses** all three
  charts: a Tooltips field added in Desktop is a Desktop edit to the bindings fingerprint.

- **Hovering** (step 11, the user): the column chart showed the Country tip card for the hovered
  country; the line showed the default tooltip.

**Open:** whether `visualTooltip` needs a `type` once the default tooltip is chosen, tooltip
formatting, `visualHeaderTooltip` and drillthrough pages. The acceptance half is probe 62.

### Tooltips written by Blueprint, probe 62

**Verified 2026-12-16, probe 62** (`scripts/probe_accept_tooltips.py`; evidence
`docs/probes/62-accept-tooltips.diff`, fixture 02, an **acceptance probe**: `bp apply` wrote
everything). It built a hidden 400x300 tooltip page **Country tip** (`tooltip: {fields:
[Sales[Country]]}`, a header and a card) and a page **Tips** with four charts on `Sales[Country]`,
each with a Tooltips well: a column (a measure) and a bar (a summed column) and a pie (a measure)
with `tooltip_page: Country tip`, and a line (Min of the text column `Sales[Region]`) with none.

- Desktop opened it with no complaint, and the refresh-and-save (P2, P3) left **every page and
  visual file byte for byte**, the tooltip page's `pageBinding` and `Drillthrough` filter
  included. Only `pages.json` (`activePageName`) and `report.json` (`$schema` 3.5.0 and a new
  `linguisticSchemaSyncVersion`, Desktop's own) changed.
- **Hovering** (the user): the column, bar and pie charts showed the Country tip card (P4 held
  for them). The **line showed the Country tip card too** (P4 **failed** there): a chart with
  no `visualTooltip` (Auto) uses a tooltip page whose own fields match what it is hovering
  (here `Sales[Country]`, its category). So `tooltip_page:` is needed only to choose a page,
  not for a matching page to appear. Probe 61's line, also with no `visualTooltip`, showed the
  default tooltip; why the two differ is **open** (the files didn't differ in `visualTooltip`).
- A re-apply of both specs after the save wrote only the manifest, recording `report.json`'s new
  schema version (P5); `bp check` found no `format` problem in any file Blueprint wrote.

**Open:** what makes Auto skip a matching tooltip page (probe 61's line), unhiding a page, a
tooltip page field that is a hierarchy or a measure, and tooltip formatting.

## Size floors, probes 63 and 64

**Verified 2026-12-19, probe 63** (`scripts/probe_size_floors.py`; Desktop's save in
`docs/probes/63-size-floors.diff`; fixture 02: two countries) and **probe 64**
(`scripts/probe_size_floors_data.py`; a measurement, nothing saved; the financial sample: 5
countries, 5 segments, 12 months). `bp apply` built one page per type or case with 16 copies, widths
120, 200, 320 and 560, heights 80 or 120 to 240 or 320, each titled, on the default theme
(Fluent2-CY26SU10). Desktop kept every position through the save.

**Who read what.** The user gave the floors of the axis charts, scatter, donut and map from probe
63, and 320x160 for a pie. The pie's 320x240, and the matrix, table, slicer, multi-row card, kpi and
card widths, come from bridge captures of probes 63 and 64 only: the user approved the table of
floors, not those pages.

- **column, bar, line, area, stacked-*, scatter:** nothing but the title at 80px high, only an icon
  at 120, at every width and with 2, 5 or 12 categories; they draw at 160. At 160 the category axis
  goes (a bar keeps some labels), at 120px wide the value axis. Where between 120 and 160 they start
  to draw isn't measured.
- **Categories that don't fit scroll; none is dropped.** Of 12 month names (a text axis): column,
  line, area and both stacked columns showed 5 at 200px wide, 11 at 320, 12 at 560, whatever the
  height; bar showed 2 at 160px high, 4 at 240, 8 at 320, whatever the width, and a stacked bar with
  a legend 2, 3 and 7. Labels rotate, and long ones are shortened.
- **A legend of five** (below the chart) showed 1 name at 200px wide, 3 at 320, all 5 at 560, with an
  arrow for the rest; at 160px high there was no legend.
- **pie, donut** (legend at the right): two legend names and an arrow at 160px high, all five at 240;
  names are cut at 200px wide. A donut's **centre total is the theme's `callout` class**: "118.73M"
  was cut at 320x240 by default and whole with `textClasses.callout` at 12pt (cut at 160px high in both).
- **matrix, table:** header and Total stay in view and the rows scroll: 1 row at 160px high, 4 at 240.
  At 200px wide the first value column was out of view; a table's two columns needed 320, four 560.
- **slicer:** a drill-down list opened expanded, its second level cut to three letters at 120px wide.
  A dropdown drew whole from 120x120 (not tried lower).
- **multi-row-card:** one column and one value take about 80px a row; values sit side by side while
  they fit, else stack. Numbers are cut at 120px wide.
- **card, kpi:** the label and the goal line drew at 120px high from 200px wide, unlike 2026-11-10
  (another report; fonts are the likely difference, not tested). At 120px wide a card's "118.73M" is
  cut and a KPI's goal wraps.
- **map:** blank until Desktop's map security setting was on; then at 200x240 both bubbles drew, one
  partly under the copyright notice.
- **button, header:** whole at every size.

Predictions that **failed**: F2 and F3 (kpi and card clipped at 120px high), F4 in part (charts at
120px high are an icon, not a sliver), D1 (a donut's total at 320x240, and at 320x160 with 12pt),
D2 (a matrix at 200px wide hides its values), D4 (the drill-down opened expanded) and D8 in part
(line and area scroll too).

**Open:** line and area on a real date axis, other themes and fonts, and what each extra field costs.

## What a field costs in size, probe 65

**Verified 2026-12-19, probe 65** (`scripts/probe_field_costs.py`; a measurement, nothing saved, no
evidence diff; the financial sample, default theme, canvas 1920x1080). Each case was swept over
widths with 1, 3, 6 and 10 fields. Read from bridge captures only; the user hasn't read these pages.
"Needs" is the widest width that failed and the narrowest that fit (no sideways scrollbar, no name
shortened).

| Fields | table, long values | table, short values | matrix values | legend of measures |
|---|---|---|---|---|
| 1 | about 200 | | 320-360 | no legend |
| 3 | 400-440 | 360-400 | 520-560 | 280-320 |
| 6 | 760-800 | 720-760 | 880-912 | 600-680 |
| 10 | 1360-1480 | 1280-1360 | 1440-1520 | 1120-1240 |

- **The names set the width**, about 7px a character plus 10 (default theme). This is what the
  contracts use (`min_size.names`, `min_size.lines` for the multi-row card; warnings only):
  - a legend is its names plus 11px each: 285, 675 and 1230px for these 3, 6 and 10 names, each
    inside the measured range.
  - a table or matrix is its headers plus about 40px: 294, 639 and 1232px for these tables of 3, 6
    and 10. That is the least it needs, 50 to 250px under what these did, because a long text
    ("United States of America" under "Country") or a long number widens its column and is data.
    So a warning can come late, but is not false.
  - probe 33's table of Country, Region and Total Amount confirms it: 205px by this rule, 208 drawn.
    A flat 120px a field, the first reading of this probe, also fitted the sweep but asked 440px of
    that table: it only holds for names as long as "Sum of Gross Sales".
- The user accepted these readings on 2026-12-19 as read from the captures, without viewing the
  pages, for the flat 120px; the names rule came after, from the same captures and probe 33's.
- **The header decides more than the data.** The same table with two-digit numbers needed only 40 to
  120px less than with `11,87,26,350.26` (Indian digit grouping). Blueprint knows the header's text.
- **Legend:** column swept with 3, 6 and 10 measures, line with 6; they matched at 6. Below "needs",
  names are shortened first, then an arrow hides the rest. More measures never made the categories
  scroll sooner, on column or bar: the bars get thinner (hairlines at 10 in a 240px high bar chart).
  A bar chart with any legend showed 3 categories at 240px high, not 4.
- **slicer:** the first drill-down level adds about 25px (its arrow) and each level 20px of indent.
  The length of the item names matters more, and that is data.
- **multi-row-card:** values fill lines of as many as fit at about 110px each, every line about 52px
  high: 1 a line at 200px wide, 2 at 280 and 360, 3 at 440, 4 at 544 (three values stayed at 3). With
  a title the lines start about 51px down. Long numbers are still cut in lines that tight.

Predictions that **failed**: E1 (401, 725 and 1157px for a table: 7 to 15% low), E5 (a bar chart does
not scroll sooner with more measures) and E7 in part (a tile is 110x52, not 130x48).

**Open:** text columns after the first, area and stacked charts with several measures, a legend on
the right or left, other fonts, a field renamed in the visual (its model name is
measured), and whether a multi-row card's 110px depends on its labels.

## Schema versions

- Desktop wrote `visualContainer/2.14.0`, but microsoft/json-schemas only publishes up to
  2.13.0 (changelog: monthly minor bumps, mostly `visualConfiguration` formatting).
- By probe 54 (2026-12-13) Desktop writes `visualContainer/2.15.0` and `report/3.4.0`, which
  adds `linguisticSchemaSyncVersion: 2` to `report.json`. Vendored 3.3.0 rejects that key, so
  `check` warns (as below); vendor 3.4.0 once Microsoft publishes it.
- Each schema pins `$schema` with `const`, so validating against a different minor version means
  substituting the URL. `schemas.resolve()` picks the nearest vendored version with the same
  major version. All 31 sample files validate this way.
- Policy: same major version, newer minor: read and write, report it as "validated as X".
  Unknown major version: refused for writing unless `--force-schema`.
- A file with a newer, unvendored minor version can legitimately fail the older schema (new
  properties). So the writer blocks only on errors **its own change introduces**, compared with
  the file as read from disk. `check` reports such files as a single **warning** per file,
  pointing to `scripts/vendor_schemas.py`, not as errors. Errors on an exactly vendored version
  stay errors.
