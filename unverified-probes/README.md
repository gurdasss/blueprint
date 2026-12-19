# Unverified probes

Probe scripts that have **never been opened in Power BI Desktop**: written, predictions on
record, nothing more. They sit here instead of in `scripts/` until Desktop has answered. Whether
Desktop is reachable depends on the machine — on the Windows host's WSL it is, through
`/mnt/c/.../blueprint-probes/` and `scripts/desktop.sh`.

**Nothing in this folder is evidence.** A prediction is a guess with a reason, and the method in
`README.md` ("How the PBIP format is learned") only counts what Desktop did:

- no contract in `blueprint/visuals/` may gain a slot, an `accepts:` entry or an option because
  something here predicts it;
- no fact may be written into `blueprint/pbir/schema.md` from here;
- nothing here is cited in a commit message as a reason a feature works.

They are written up front for one reason: the prediction has to exist **before** Desktop answers,
or the probe just confirms whatever we see. Writing them while the evidence is out of reach is
the one part of the loop that doesn't need Desktop.

## What is here

**`size-floors/`** (`PROBE = "63"`): one page per visual type, each type at 16 sizes (widths
120-560, heights 80-240), built entirely by `bp apply`. It settles each type's `min_size` (the
comfortable and hard floors in its contract, `docs/visuals.md`), which today only kpi and card
have (160px of height, measured 2026-11-10). Predictions F1-F7 are in its docstring.

## Run

**Probe 60** (`accept-elements/`) ran on 2026-12-13 and is now `scripts/probe_accept_elements.py`
(evidence `docs/probes/60-accept-elements.diff`, facts in `schema.md` "Images, buttons and shapes accepted, probe 60").

**Probe 59** (`elements/`) ran on 2026-12-13 and is now `scripts/probe_elements.py`
(evidence `docs/probes/59-elements.diff`, facts in `schema.md` "Images, buttons and shapes, probe 59").

**Probe 58** (`accept-groups/`) ran on 2026-12-13 and is now `scripts/probe_accept_groups.py`
(evidence `docs/probes/58-accept-groups.diff`, facts in `schema.md` "Spec groups accepted, probe 58").

**Probe 57** (`visual-groups/`) ran on 2026-12-13 and is now `scripts/probe_visual_groups.py`
(evidence `docs/probes/57-visual-groups.diff`, facts in `schema.md` "Groups, probe 57").

**Probe 56** (`accept-filters/`) ran on 2026-12-13 and is now `scripts/probe_accept_filters.py`
(evidence `docs/probes/56-accept-filters.diff`, facts in `schema.md` "Spec filters accepted, probe 56").

**Probe 54** (`visual-filters/`) ran on 2026-12-13 and is now `scripts/probe_visual_filters.py`
(evidence `docs/probes/54-visual-filters.diff`, facts in `schema.md` "Filters, probe 54").

## Earlier, run

**Probes 52 and 53** (`canvas-sizes/`, `resize-pages/`) ran on 2026-11-28 and are now
`scripts/probe_canvas_sizes.py` and `scripts/probe_resize_pages.py` (evidence in `docs/probes/`,
facts in `schema.md` "Page sizes Blueprint chose" and "Resizing a page Blueprint built").

## Earlier, all run

**All three have run** (2026-11-11), so this folder holds only these rules, for the next probe
that has to be written before Desktop is at hand:

| Was | Ran as | What it settled |
|---|---|---|
| `pie-donut-options/` | **probe 37** (`scripts/probe_pie_donut_options.py`, `docs/probes/37-pie-donut-options.diff`) | `pie` and `donut` take `labels` and `legend`; their default is labels **on** and a legend at the **right**, so `labels` there needs both values. P5 failed: the object really is `labels`. |
| `scatter-map-options/` | **probe 38** (`scripts/probe_scatter_map_options.py`, `docs/probes/38-scatter-map-options.diff`) | `scatter` and `map` take `legend`; Desktop **deletes** a `labels` object from both. Their default legend is at the **bottom**, so the default position is per type. P3 failed. |
| `hierarchy-matrix-slicer/` | **probe 39** (`scripts/probe_hierarchy_matrix_slicer.py`, `docs/probes/39-hierarchy-matrix-slicer.diff`) | Desktop writes a hierarchy in a matrix's Rows with the first level active and the deeper one an explicit `"active": false`, and in a slicer's Field with every level active — and it accepts Blueprint's own shape in both, unchanged. |

Each was the candidate half; **probe 40** (`scripts/probe_accept_options_hierarchy.py`,
`docs/probes/40-accept-options-hierarchy.diff`) is the acceptance half that followed, built
entirely by `bp apply`, the way 33 followed 32. The contracts carry all of it now: `labels` and
`legend` on pie and donut, `legend` on scatter and map, and a hierarchy in `matrix.rows` and
`slicer.field`.

## Deliberately not probed (reviewed 2026-11-13)

The counterpart to the rules above: a probe nobody should write, until evidence arrives. Each was
measured, not assumed — the counts come from a survey of the three sample reports (78 visuals),
and the colour entries from probes that ran. The **reopen** column is what would change the answer;
`docs/practitioner-survey.md` is the other route, because counting PBIR says what ended up in a
file and not what somebody fixed by hand forty times.

| Not probed | Why | Reopen when |
|---|---|---|
| Axis titles | 0 title properties on 24 `categoryAxis` objects | a report sets one, or a practitioner says they add them by hand |
| A matrix's subtotals | 0 matrix visuals in the sample reports | a report contains a matrix at all |
| A hierarchy in a matrix's `columns` | same: no matrix to put one in | as above (`matrix.rows` and `slicer.field` already take one, probes 39-40) |
| Conditional formatting rules, data bars | 1 visual of 78 uses any `FillRule`; the core writes a colour-scale gradient already (probes 44-45) | a report uses rules or data bars |
| What reads the theme's `neutral` | probes 42-43: Desktop keeps the key and shows it in its dialog, but a KPI draws `good` at or above goal and `bad` below, and one with no goal draws nothing | a visual type Blueprint does not build (a waterfall is the candidate) earns a contract |
| `backgroundNeutral`, `foregroundNeutralLight`, `backgroundDark`, `tableAccent`, `shapeStroke` | probes 46, 48, 50, 51: zero pixels in static captures, hover, selection, focus, a table style preset, an inserted shape and an inserted button — and the modern names behave the same | the Power BI *service* rather than Desktop, or a visual type Blueprint cannot build, shows one |

Closing a question is not answering it. The five structural keys and `neutral` are unresolved: four
probes each failed to find them, which is evidence about cost, not about meaning.

## Running one, when you are at a Windows machine with Desktop

Same as any probe in `scripts/` (CLAUDE.md, "Test data"):

```bash
# from the repo, with the venv active
python unverified-probes/<topic>/probe.py \
    /mnt/c/Users/<user>/blueprint-probes/41-<topic> \
    /mnt/c/Users/<user>/blueprint-probes/_cache/demo-cache.abf
```

The second argument is a data cache (`cache.abf`) for the same model, so the fixture has data
without a refresh; `scripts/demo.sh` documents which one. Then open the `.pbip`, follow the
probe's `STEPS.md`, and `bash snap.sh "<step>"` after each save.

Numbering: each script has `PROBE = "NN"` at the top — set it to the next free probe number
(41 after probe 40 ran) before you run it, so `STEPS.md` names the right folder.

## When a probe has run

1. Record what Desktop did in `blueprint/pbir/schema.md`, under a dated **Verified** heading
   citing the script and the evidence file — including any prediction that **failed**, which is
   the more valuable half.
2. Write the evidence: `python scripts/probe_evidence.py <probe folder> docs/probes/NN-name.diff`
   (byte-exact; a hand-edited diff won't replay).
3. Move `probe.py` to `scripts/probe_<name>.py` and delete its folder here. A probe that has run
   is not an unverified probe.
4. Add the number to `REPLAYED` in `tests/test_probe_replay.py` (and to `ACCEPTANCE` if Desktop
   saved something Blueprint built). Mind the step-naming rule: a section title that starts with
   two digits is treated as a Desktop save.
5. Only then change the contracts, and cite the probe in the YAML comment.
6. A candidate shape says "Desktop takes this"; it takes an **acceptance probe**, built entirely
   by `bp apply` with the new contract, to say "Desktop takes what Blueprint writes". Both of the
   options probes here are the first half; the second half is a new probe (as 33 followed 32).

## Deliberately not probed

Not because they're uninteresting — because nothing has shown they are in the core 20%, and the
repo's rule is a **survey of real reports first** (counts of `queryState` roles and `objects`
keys per visual type, never field names or data; `samples/` is gitignored and absent on some
machines). That survey is how step 32's features were ranked, and it is what should gate any of
these:

- **Matrix row/column subtotals** (`table` has `totals`; the matrix equivalent is unprobed).
  Desktop's default is on, which is the common case, and an option a spec leaves out is left to
  Desktop — so this costs nothing today.
- **Axis titles and conditional formatting.** Zero uses in the step-32 survey.
- **`labels`/`legend` on the non-chart types** (`card`, `kpi`, `table`, `matrix`, `slicer`,
  `multi-row-card`): either meaningless or theme-level.
- **A map's Latitude/Longitude wells, a scatter's Play Axis, a pie's `details` as a list.**
- **Re-apply and rebinding on the newest types.** Already covered, not open: probe 36's evidence
  replays in `tests/test_probe_replay.py`, and
  `test_reapply_after_desktop_saved_changes_nothing` asserts a re-apply over Desktop's own save
  of the scatter, multi-row card and map changes nothing but the manifest.
