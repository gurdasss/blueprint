# Changelog

## 0.1.11 (2026-12-19)

- Bundles Blueprint 0.18.0. Guidelines, layouts and specs state only their choices: the defaults
  live in one versioned file, a layout row may leave out its `height`, and a header's text
  defaults to the page name. `describe` can list every value in force and where it came from
  (`section: resolved`), and show a spec as `apply` would resolve it (`spec`), nothing written.
- `apply` and `check` warn when a visual is too small for its type or for its own fields (headers
  that don't fit side by side, a legend that can't name every measure). A column, bar, line, area,
  stacked or scatter chart 120px high or less is now refused, because Desktop draws only an icon.

## 0.1.10 (2026-12-16)

- Bundles Blueprint 0.17.0. Column, bar, line and pie charts take a `tooltips` slot (extra fields
  shown on hover), a spec can build a tooltip page (`tooltip:`, sized by the guidelines'
  `canvas.tooltip`, optionally `hidden:`), and a chart can show one on hover (`tooltip_page:`).
- An icon: a sheet of paper folded into a B, white on blueprint blue. The Marketplace listing
  says more accurately what the extension does: the description, categories (AI, Chat,
  Visualization), keywords, and links to the documentation and issue tracker. The README now
  lists images among the files you provide.

## 0.1.9 (2026-12-16)

- Bundles Blueprint 0.16.0. Specs can now add page and visual filters, group visuals, give a
  layout row's columns their own widths, and place images, buttons (with a page link) and
  rectangles. Images are named from a folder the guidelines list. `new` can draft a spec from a
  page already in the report (`from_page`), and `describe` with no section returns an index, with
  `table`, `type` and `page` narrowing it.

## 0.1.8 (2026-11-28)

- Bundles Blueprint 0.15.1, an audit release: dead code and leftovers removed, `describe` builds
  only the sections asked for, and a typography rule's `bold`/`weight` gets one clear message.
  The four tools are unchanged.

## 0.1.7 (2026-11-28)

- Bundles Blueprint 0.15.0, a fresh start with the legacy features removed. **Breaking:** a
  layout is rows only (`canvas:` with pixel `regions:` is refused, and `new` no longer converts
  one); guideline keys from before 0.6 are refused as unknown keys; a Blueprint page without a
  spec id is built only with `take_over`, and a visual with no record of its bindings is rebound
  only with `overwrite_edits`.

## 0.1.6 (2026-11-28)

- Bundles Blueprint 0.14.2. The rules Copilot should follow are now in the tool descriptions,
  which it receives with every request: call `describe` first and don't read or edit the
  report's own files; a field the model lacks is yours to add; `apply` is the only way to change
  the report, and its `theme` and `snap` are for when you ask. Copilot didn't appear to receive
  them as server instructions.

## 0.1.5 (2026-11-28)

- Bundles Blueprint 0.14.1. A `check` finding no longer reads as an order to change the report:
  the theme and grid hints say what they change and to run them when you ask. In 0.1.4, Copilot
  asked for a page would also rewrite the report's theme, usually without saying so.
- A wrong `report` path names the report it found a folder or two down, so Copilot corrects the
  call instead of searching for it.

## 0.1.4 (2026-11-28)

- Bundles Blueprint 0.14.0, and Copilot has **four tools** instead of ten: `describe` reads,
  `new` scaffolds (kind `project`, `spec` or `layout`), `apply` writes (page specs, or `theme`,
  or `snap` for the pages it names) and `check` verifies. The tool list Copilot carries on every
  request is 6.6 KB instead of 16.5 KB, and `describe`'s JSON is a third of its size.
- The server tells Copilot the tools are the whole interface: the report's own files aren't for
  reading or editing by hand, a field the model doesn't have is the user's to add, and snapping
  happens only to pages the user names. Each `check` finding says where its fix is.
- **Breaking:** the `init`, `inspect`, `spec`, `layout`, `fmt`, `theme` and `manifest` tools are
  gone; their jobs are kinds and flags of the four.

## 0.1.3 (2026-11-28)

- Bundles Blueprint 0.13.0, and Copilot has ten tools. Layouts follow your guidelines: a layout
  states rows (role, height in pixels or `fill`, columns), and the canvas and spacing give it
  pixels, so one layout works at any page size. `layout` writes a new layout from its rows
  (`action: new`) or converts an old pixel layout (`action: convert`). `spec` writes a page spec
  skeleton from a layout, one visual per region with every field left to fill in, so Copilot
  fills in fields instead of writing a spec from scratch. `apply` takes `resize_pages`.
- **Breaking:** guidelines must set `canvas.width` and `canvas.height`; `init`'s starter
  guidelines do.

## 0.1.2 (2026-11-19)

- Bundles Blueprint 0.12.0. Copilot gets an eighth tool, `init`, which writes starter guidelines,
  layouts and a page spec to edit. `describe` now gives each field's type, sort-by column,
  summarization and format string (null where there is none) and the relationships, and
  `section` returns only the parts you name. A theme finding says to run `theme`, and `apply`
  says when a spec has reached what only a model measure can do.
- README: what a machine with only VS Code, Copilot and Power BI Desktop needs, and the files
  you provide.

## 0.1.1 (2026-11-19)

- Marketplace tags: `power-bi`, `pbip`, `pbir`, `mcp`, `copilot` and the like, in place of the
  single `python` tag that `vsce` derived from the old description's "no Python needed".
- Bundles Blueprint 0.11.1: a broken custom visual contract or `.pbip` file is a clear error
  (`bp: error: ...`, exit 2) instead of a traceback.

## 0.1.0 (2026-11-18)

First version. Registers the bundled Blueprint engine (`bp.exe`, Blueprint 0.10.1 with
`bp mcp`) as an MCP server for Copilot agent mode, with a stable copy of the engine for other
MCP clients. Windows only.
