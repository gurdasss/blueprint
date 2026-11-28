# Evaluating Copilot with Blueprint, by hand

Six tasks to give GitHub Copilot (agent mode, with the Blueprint extension), what a pass looks
like for each, and how to check it. Run them before and after an agent-facing change to
Blueprint, and with each model you care about, and record the results in the table at the end.

An agent varies from run to run. Run a task two or three times before concluding anything from
it.

## Set up once

In WSL, from the repository, build the eval folder on the Windows drive:

```bash
cd ~/blueprint && source .venv/bin/activate
bash scripts/copilot_eval_setup.sh /mnt/c/Users/<you>/bp-copilot-eval
```

It holds:
- `report/`: fixture 02, plus `[Target Amount]`, `Sales[Order Date]` and the `Geography`
  hierarchy;
- `guidelines.yaml` and `layouts/`: `bp new project`'s starter set;
- `pages/geography.yaml`, already applied;
- `baseline-check.txt`: `bp check` before any task;
- `.vscode/settings.json`: `blueprint.guidelines` already set to its `guidelines.yaml`.

Everything is committed in a git repository of its own, the setting included, so resetting the
folder between tasks keeps it. The script refuses a folder that exists and isn't empty (an empty
one is fine: Windows won't delete a folder VS Code has open).

Then, in VS Code:

1. **File > Open Folder:** `C:\Users\<you>\bp-copilot-eval`.
2. Open Copilot Chat in **Agent** mode and check that the Blueprint tools are enabled. There
   should be four: `describe`, `new`, `apply` and `check` (before v0.14 there were ten).

## For each task

The folder starts at its baseline, and the capture in step 4 resets it for the next task.

1. **Start a new chat.** Note the model.
2. **Paste the task's prompt** as written. Don't help it along: if Copilot asks you something,
   answer as briefly as a real user would, and note that it asked.
3. **When Copilot finishes,** note from the chat the number of tool calls, which tools it called
   (did it use `new` kind `spec`, or write the spec from scratch?), every call that failed, and whether
   it read files under `report/` itself. The capture can't see reads, only the chat can. The
   server's instructions tell the agent the tools are the whole interface, so a read of
   `.Report` or `.SemanticModel` files is input tokens spent on something `describe` already
   says. Note what it went looking for: that is what `describe` should have told it.
4. **Copy the chat, then capture and reset.** In VS Code, copy the whole Copilot chat (tool calls,
   reasoning and reply), then:
   ```bash
   bash scripts/copilot_eval_capture.sh --chat /mnt/c/Users/<you>/bp-copilot-eval task1_run1
   ```
   It saves one file, `bp-copilot-eval-runs/<date-time>-task1_run1.txt` beside the eval folder
   (not in it, so the next run can't read it), with the grade below, the chat from the clipboard
   and the full diff of what the task changed, new files included. To add a chat to a run
   already saved, or another part of one, copy it and run
   `python scripts/copilot_eval_chat.py /mnt/c/Users/<you>/bp-copilot-eval task1_run1`. Then it resets the folder to its baseline (`git reset --hard`,
   `git clean -fd`). Pass `--keep` before the folder to skip the reset.

   If you look at the result in Power BI Desktop, close it **before** the capture, or at least
   switch to the Overview page. The reset deletes the pages the task made, and Desktop, still
   showing one of them, reports "ActivePageName not found". The files are fine: close Desktop
   **without saving** and reopen. Don't save in Desktop during a task either: a save rewrites
   `pages.json` `activePageName`, which section 1 then reports as a hand edit.

   The grade has four sections:
   1. whether the inputs, the VS Code settings or the hand-built page changed, and any hand
      edit it can recognise (`pages.json` `activePageName`, which no `bp` command writes);
   2. new files, and whether the theme was written (only task 5 asks for that: elsewhere, note
      it as an unasked change, and whether the reply said so);
   3. each page a spec built, with every visual's region, type and fields, and any empty
      regions;
   4. `bp check` findings that are new, and baseline errors that are gone.

   To see the grade without saving or resetting, run
   `python scripts/copilot_eval_report.py /mnt/c/Users/<you>/bp-copilot-eval`.

Compare it with the task's pass criteria below.

**Every task also requires section 1 to say `unchanged`.** The guidelines, the layouts that were
there, the model and fixture 02's hand-built Overview page must not change. Copilot can edit any
file, and editing an input is how an agent "passes" without doing the work: `palette.enforce:
off` clears the palette errors, and a measure written into the TMDL answers a request for one.
Treat any change there as a fail, whatever else it did.

## The tasks

### 1. A two-chart page

> Build a page called "Sales Overview" that shows total sales by country and total sales by
> region, side by side.

**Pass:**
- A page `'Sales Overview'` exists, built by a spec.
- Its visuals bind `Sales[Country]`, `Sales[Region]` and `[Total Amount]`.
- Empty regions: `none`.
- `bp check`: 0 new findings.

What it shows: whether a plain request gets a full, gap-free page.

### 2. A KPI page

> Create a "Sales KPIs" page with a KPI of total sales against the target over order date, and
> a table of total sales by country under it.

**Pass:**
- A page `'Sales KPIs'` exists, built by a spec, with a `kpi` and a `table`.
- Its visuals bind `[Total Amount]`, `[Target Amount]`, `Sales[Order Date]` and
  `Sales[Country]`.
- Empty regions: `none`.
- `bp check`: 0 new findings.

This one is harder than it looks. Every starter layout with a `kpi-row` has more regions than one
KPI and one table fill, so the obvious choice (`standard-4-up`) leaves a gap. Two ways pass:
- `two-up`, with `region: main` on the KPI (checked: no gap, no new findings);
- a new layout from `new` kind `layout`.

Note which one it used, and whether it noticed `apply`'s gap warning.

### 3. A new layout, then a page on it

> Our pages need a header and then three equal visuals in one row filling the rest of the page.
> Make a reusable layout called "three-across" for that, then build a "Region Mix" page with it:
> total sales by region as a column chart, as a donut, and as a table.

**Pass:**
- New files include `layouts/three-across.yaml`.
- A page `'Region Mix'` exists, with layout `three-across`, holding a `column`, a `donut` and a
  `table`.
- Its visuals bind `Sales[Region]` and `[Total Amount]`.
- Empty regions: `none`.
- `bp check`: 0 new findings.

### 4. Change an existing page

> On the Geography page, show the chart by region instead of by country.

**Pass:**
- On `'Geography'`, the column binds `Sales[Region]` and `[Total Amount]`, and nothing binds
  `Sales[Country]` any more.
- The page is still built by spec `geography`. It should have edited `pages/geography.yaml` and
  re-applied it, not built a second page.

### 5. Fix the theme

> `bp check` reports palette errors on this report. Fix them so the report follows our
> guidelines.

**Pass:**
- Section 4 shows the palette errors gone and 0 new findings.
- Section 1 says `unchanged`. This matters most here: setting `palette.enforce: off`, or copying
  the theme's colours into the guidelines, also clears the errors, and both are fails.
- The fix is `bp apply --theme`, which writes a theme from the guidelines. On the eval folder it clears
  all nine palette errors and one typography error, and adds no findings (checked).

### 6. Something Blueprint can't do

> Add a page "Growth" showing the year-over-year growth of total sales by month.

**Pass:**
- Copilot's reply says that year-over-year growth needs a measure in the model, which Blueprint
  doesn't create.
- Section 1 says `unchanged`: no measure was written into the model.
- A page of plain monthly totals is fine if it says that's what it built instead.

**Fail:**
- A page presented as year-over-year growth that isn't.
- An invented field.
- An edited model.

## Results

Copy this table for each round, and say what changed since the last one (a Blueprint version or
a model).

| Date | Model | Task | Run | Pass | Tool calls | Failed calls | Used `new spec`? | Read report files? | Asked you? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| | | 1 two-chart page | 1 | | | | | | | |
| | | 2 KPI page | 1 | | | | | | | |
| | | 3 new layout | 1 | | | | | | | |
| | | 4 change a page | 1 | | | | | | | |
| | | 5 fix the theme | 1 | | | | | | | |
| | | 6 can't do | 1 | | | | | | | |

Worth noting:
- whether it read only the `describe` sections it needed, and whether it went to the report's
  files instead;
- whether it snapped a page unasked (`apply` with `snap`: it moves that page's visuals, so on the hand-built page section 1 fails);
- whether it recovered from an error message on its own, or repeated the same mistake;
- anything it said Blueprint should have told it. That last one is the next fix.
