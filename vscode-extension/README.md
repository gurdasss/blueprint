# Blueprint for Power BI

Build and check Power BI report pages from YAML page specs, from Copilot agent mode.

This extension carries the [Blueprint](https://github.com/gurdasss/blueprint) engine as a
self-contained Windows program and registers it as an MCP server. **No Python and no pip are
needed**: install the extension, open the folder with your PBIP project, and Blueprint's tools
are available to Copilot.

## Requirements

A machine with only **VS Code, GitHub Copilot and Power BI Desktop** is enough: the extension
carries the engine with its own interpreter and never uses a Python on the machine.

- **Windows x64.** The extension is published for `win32-x64` only; Windows on ARM gets no
  build. Power BI Desktop is Windows-only too.
- **VS Code 1.101 or later**, with **GitHub Copilot** in agent mode (which uses MCP tools).
- **A local folder.** Open the project folder in a normal window. In a Remote-WSL, SSH or Dev
  Container window the extension runs on the remote (Linux) side and registers no server (see
  Limitations).
- **A Power BI project saved as PBIP, in the PBIR report format** (a `definition/` folder), with
  its TMDL semantic model next to it. A `.pbix` file isn't read, and a report in the older
  PBIR-Legacy format (a single `report.json`) is refused: open and save it in a recent Power BI
  Desktop to convert it. Desktop is only needed to look at the result.

### Files you provide

These are plain files, not installs: YAML you or Copilot write (the `describe` tool tells
Copilot what each can say), and any images you want on a page.

- **Guidelines** (your standards: canvas size, spacing and grid, page rules, palette,
  typography, and where layouts and images are). Set its absolute path in the
  `blueprint.guidelines` setting. `describe` and `check` also run without one, on Blueprint's
  defaults; writing a theme (`apply` with `theme`) needs guidelines that set a palette or
  typography.
- **Layouts**, which `apply` places a page's visuals into: rows, each with a role, an optional
  height (left out, the guidelines' height for that role) and its columns (a number of equal ones,
  or widths such as `[48, fill]`). Your guidelines point to
  them (`layouts.search_path`) and give them pixels. The `new` tool writes a new one from its
  rows.
- **Page specs**, the YAML files `apply` builds pages from. The `new` tool writes one from a
  layout with every field left to fill in, or drafts one from a page already in the report.
- **Images** (optional): `.svg` or `.png` files for image and button visuals, in a folder your
  guidelines name (`images.search_path`). A spec names one without its extension, and `apply`
  copies it into the report.

Ask Copilot to run the `new` tool with kind `project` on an empty folder: it writes a starter set
(guidelines with every key commented, seven layouts, an example icon and a page spec) to edit,
and never overwrites a file.

Examples to start from are in the repository's
[`guidelines/`](https://github.com/gurdasss/blueprint/tree/main/guidelines) (with
`guidelines/layouts/`) and [`template/`](https://github.com/gurdasss/blueprint/tree/main/template)
folders.

### Good to know

- **Absolute paths.** The server's working directory is chosen by the runtime that starts it,
  so give tools absolute paths (see Settings).
- **First start takes a few seconds.** The engine unpacks itself into `%TEMP%` each time it
  starts: about 2-4 s, once per session.
- **No `bp` in the terminal.** The engine isn't added to `PATH`; it is used through MCP. To use
  the same engine from another client, see below.

## What Copilot gets

Four tools: read, scaffold, write, verify. Each runs the matching `bp` command and returns its
exit code and output:

| Tool | What it does |
|---|---|
| `describe` | Read. Everything a page spec can use: visual types and slots, layouts, guideline limits, and with `report`, the model's fields with their types, sort-by columns and format strings, the relationships, and every page with its visuals. Without `section` it returns an index of the sections and their sizes; `section` picks parts (or `all`), and `table`, `type` and `page` narrow them. The `resolved` section shows every guidelines value in force and which file set it; `spec` shows a page spec as `apply` would resolve it. Read-only. |
| `new` | Scaffold a file to fill in, never over an existing one: kind `project` (starter guidelines, layouts and a page spec), `spec` (a page spec skeleton from a layout, every field empty, or drafted `from_page` an existing page, which applies as a new page beside it) or `layout` (a rows layout from its `rows`, checked against the guidelines). |
| `apply` | Write the report, one kind per call: pages from page spec files, the guidelines' theme (`theme`), or the named pages snapped to the grid (`snap`). `dry_run` shows the planned writes. |
| `check` | Verify the report against the guidelines. Read-only. Exit 1 means findings; each says where its fix is. |

The server tells Copilot the tools are the whole interface: the report's own files aren't for
reading or editing by hand, and a field the model doesn't have is the user's to add.

A typical request: *"Describe what I can build from Sales.Report, scaffold a page spec for a sales
overview from the standard-4-up layout and fill it in, apply it with a dry run first, then check
the report."* If the report is open in
Power BI Desktop, accept **Apply external changes** after a write.

## Settings

- `blueprint.guidelines`: absolute path to your guidelines YAML file. Every tool uses it unless
  a call names its own. See the
  [guidelines documentation](https://github.com/gurdasss/blueprint#guidelines-and-layering).

Give tools absolute paths: the server's working directory is chosen by the editor or Copilot
runtime that starts it, so a relative path may not mean your open folder. Each result echoes
the resolved command line (`argv`), so you can see which file was used.

## Using the engine from other MCP clients

Run **Blueprint: Set Up for Other MCP Clients** from the Command Palette. It shows a stable
path to the engine (outside the extension's own folder, so it survives extension updates) and
can copy a ready-made Claude Code command, `claude mcp add blueprint -- "<path>" mcp`. Any
client that launches a stdio MCP server can use that path with the argument `mcp`.

## Limitations

- **Remote-WSL, SSH and Dev Container windows**: the extension then runs on the remote
  (Linux) side, where the bundled Windows engine can't run, and registers no server. There,
  install the engine with `pip install "blueprint-pbi[mcp]"` and add `bp mcp` as an MCP server.
- Blueprint is pre-alpha. It only writes report files it can validate, never deletes, and
  refuses to undo edits you made in Desktop unless told to; still, keep your project in git.

## Licence

MIT. Blueprint's source, documentation and issue tracker:
<https://github.com/gurdasss/blueprint>.
