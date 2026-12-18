"""`bp describe`: everything needed to write a valid page spec, in one read-only call.

Meant for whoever writes specs, usually an LLM agent: the spec syntax, the visual types and their
slots, the layouts the guidelines can use (with their regions), the guideline limits a page must
respect, and, with ``--report``, the model's fields written in spec syntax and the pages specs
have already built. ``--json`` gives the same content in machine-readable form.

With no ``--section``, it prints only an **index**: each section, what it holds and how big it is,
so a reader asks for the parts it needs (``--section all`` for everything). ``--table``, ``--type``
and ``--page`` narrow the model, types and pages sections to the named tables, visual types and
pages, and ask for their section by themselves.

The model section gives each field's type, sort-by column, default summarization and format
string, as the TMDL writes them, and the relationships. A property the TMDL doesn't write is an
explicit ``null`` ("checked: there is none"), never a missing key ("unknown"), so a reader never
has to guess. It is structure only, read fresh from the files: no data, no counts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from blueprint import guidelines, images, layouts, manifest, spec
from blueprint.guidelines import Guidelines
from blueprint.model import Report, Visual
from blueprint.pbir import semantic, tooltips
from blueprint.pbir.reader import read_report
from blueprint.slots import contracts

SPEC_SYNTAX = {
    "start": "don't write a spec from scratch: `bp new spec pages/<id>.yaml --layout <name>` "
             "writes a skeleton with one visual per region of the layout (its suggested types, "
             "every field empty) and prints it. Fill the empty values from the model section, "
             "change a type if the data calls for another, then `bp apply`. For a layout none of "
             "these fit: `bp new layout <name> --row header --row main:x2:line,column`",
    # Defaults first: what a spec must say, then what it may leave out and what that means.
    "required": {
        "page": "the page's display name",
        "visuals": "a non-empty list; each visual needs `type`, plus the slots its type marks "
                   "required (see types). An image, button or shape also needs `region:`",
    },
    "defaults": {
        "id": "the file name",
        "layout": "the guidelines' layouts.default",
        "visual id": "<type>-<n>",
        "visual region": "its type's region (see types)",
        "header title": "the page name",
        "options, sort, filters, hidden": "left as they are (Desktop's defaults on a new page)",
    },
    "page_keys": {
        "page": "required; the page's display name",
        "layout": "optional; a layout name (default: the guidelines' layouts.default)",
        "id": "optional; the spec's stable identity (default: the file name). Lowercase letters, "
              "digits, hyphens. Re-applying a spec updates the page it built",
        "visuals": "required; a list. Visuals fill free layout regions of their role in list order",
        "filters": "optional; the page's filters (\"Filters on this page\"), a list (see filter_keys)",
        "tooltip": "optional; makes the page a tooltip page, sized by the guidelines' "
                   "canvas.tooltip: {fields: [Table[Column], ...]}, the columns a chart's hover "
                   "must carry for Desktop to show it ({} for none). A chart shows it through "
                   "tooltip_page",
        "hidden": "optional; true hides the page in view mode (usual for a tooltip page). Left "
                  "out, a page is left as it is",
    },
    "visual_keys": {
        "type": "required; one of the visual types",
        "id": "optional; stable identity within the page (default: <type>-<n>)",
        "title": "optional text; a header's text (default: the page name)",
        "region": "optional; a region role in the layout, overriding the type's default role",
        "slots": "mapping of slot name -> field reference, or a list where the slot allows one. "
                 "A slot entry may also be a mapping {field, aggregate, format} (see slot_keys)",
        "options": "optional mapping of option name -> value, from the type's options "
                   "(left out: Desktop's default)",
        "sort": "optional {by: <field>, direction: ascending|descending}; the field must be one "
                "this visual binds. `by` may be a slot-style mapping {field, aggregate} to sort on an "
                "aggregated column (a plain Table[Column] follows the visual's only aggregate of it; "
                "probe 41). Left out: Desktop's own default sort (probe 31)",
        "blueprint": "`ignore`: leave this visual alone (it takes no region)",
        "filters": "optional; the visual's filters (\"Filters on this visual\"), a list (see "
                   "filter_keys). Not on a header",
        "group": "optional group name; visuals sharing it (two or more) become one Desktop group "
                 "around their regions. Each is still placed in its own region",
        "image": "an image's picture (required there): the name of one of the guidelines' images "
                 "(see guidelines.images), never a path",
        "icon": "optional; a button's icon: the name of one of the guidelines' images",
        "text": "optional; a button's text",
        "page": "optional, on an image or a button: the name of the page it goes to when clicked "
                "(a page in the report, or one this run's specs build)",
        "tooltip_page": "optional, on a column, bar, line or pie chart: the name of a tooltip page "
                        "shown on hover instead of the default tooltip (one in the report, or one "
                        "this run's specs build with `tooltip:`). Left out: whatever is set",
    },
    "fields": {
        "Table[Column]": "a column ('Table name'[Column] when the name has spaces or symbols)",
        "[Measure]": "a measure; its table is found in the model",
        "Table[Hierarchy]": "a hierarchy built in the model; binds all its levels in order",
    },
    "types_section": "each type's slots say `accepts` (field kinds). `required: true`, `list: true` "
                     "(a list of fields is allowed) and `list_excludes` (a list only without these "
                     "slots) appear only when they apply: left out, a slot is optional, takes one "
                     "field and excludes nothing",
    "slot_keys": {
        "field": "required; the field reference, exactly as in the short form",
        "aggregate": "optional; summarise a column in this visual: "
                     + ", ".join(sorted(spec.AGGREGATIONS))
                     + ". `count` counts non-null values and `distinctcount` distinct ones "
                       "(probe 29). Only where the slot takes a measure. It gives the plain total: "
                       "for year-over-year, % of total, running totals or Top N, bind a model "
                       "measure that computes it (Blueprint never creates measures)",
        "format": "optional; a Power BI format string scoped to this visual, e.g. \"#,0.00\" or "
                  "'\"$\" #,0.00;(\"$\" #,0.00);\"$\" #,0.00' (probe 29). Blueprint writes the "
                  "string as given: it never invents a currency symbol",
    },
    "filter_keys": {
        "field": "required; a column, Table[Column] (not a measure or a hierarchy). One filter per "
                 "field in a list. With none of the condition keys, the field is in the pane with "
                 "nothing selected",
        "aggregate": "optional, on a visual only: `sum` filters the visual's sums instead of the "
                     "rows, for a sum the visual shows; needs a comparison",
        "in": "a list of values to keep (Desktop's basic filtering)",
        "not_in": "a list of values to leave out (\"Select all\", then untick them)",
        "greater_than": "one whole number; a comparison, on a whole-number column",
        "greater_or_equal": "one whole number",
        "less_than": "one whole number",
        "less_or_equal": "one whole number",
    },
    "filter_rules": "at most one condition key per filter. Values are text for a text column and "
                    "whole numbers for a whole-number column (other column types are refused). "
                    "Blueprint reads no data, so a value that isn't there selects nothing. Filters "
                    "made in Desktop are left alone; one Blueprint wrote and the user edited is "
                    "refused unless --overwrite-edits",
    "filter_example": "filters: [{field: \"Sales[Region]\"}, {field: \"Sales[Country]\", in: [UK, FR]}, "
                      "{field: \"Sales[Amount]\", greater_than: 100}]",
    "example": (
        "page: Sales Overview\n"
        "layout: standard-4-up\n"
        "visuals:\n"
        "  - type: header\n"
        "  - type: card\n"
        "    title: Total\n"
        "    region: kpi-row\n"
        "    slots: {value: \"[Total Amount]\"}\n"
        "  - type: column\n"
        "    title: By Country\n"
        "    slots: {category: [\"Sales[Country]\", \"Sales[Region]\"], value: \"[Total Amount]\"}\n"
        "  - type: bar\n"
        "    title: Share by Region\n"
        "    slots: {category: \"Sales[Region]\", value: \"[Total Amount]\"}\n"
    ),
}


MODEL_BOUNDARY = ("a spec can bind only the fields listed here. Blueprint never creates or edits "
                  "measures, columns or tables, and the .SemanticModel files aren't for editing by "
                  "hand: a request that needs a field that isn't listed (year-over-year, % of "
                  "total, running totals, a month or year column) needs the model changed in Power "
                  "BI Desktop first, so tell the user that and build only what the listed fields "
                  "can show")


SECTIONS = ("spec", "guidelines", "resolved", "types", "layouts", "model", "pages")
REPORT_SECTIONS = ("model", "pages")  # only with --report
CHOICES = (*SECTIONS, "all")
# What each section holds, for the index a bare `describe` prints.
ABOUT = {
    "spec": "how to write a page spec: page and visual keys, field syntax, slot and filter keys, "
            "an example",
    "guidelines": "the canvas, spacing and page rules a page must respect, and the default layout",
    "resolved": "every guidelines value in force and the file that set it, apart from Blueprint's "
                "defaults; with --spec FILE, where each of its visuals lands and what it left to "
                "a default",
    "types": "each visual type's slots and options (narrow with --type NAME)",
    "layouts": "each layout's region roles and the visual types it suggests",
    "model": "the report's tables, columns, measures, hierarchies and relationships: what a spec "
             "can bind (narrow with --table NAME)",
    "pages": "every page of the report and its visuals: type, region, title, fields, position "
             "(narrow with --page NAME)",
}
# A narrowing flag -> the section it narrows (and asks for).
NARROWS = {"table": "model", "type": "types", "page": "pages"}


class DescribeError(Exception):
    pass


def run(args: argparse.Namespace) -> int:
    asked = list(getattr(args, "section", None) or [])
    narrow = {flag: list(getattr(args, flag, None) or []) for flag in NARROWS}
    implied = [NARROWS[flag] for flag, names in narrow.items() if names]
    spec_paths = tuple(getattr(args, "spec", None) or ())
    if spec_paths:
        implied.append("resolved")
    needs_report = [f"--{flag}" for flag in ("table", "page") if narrow[flag]]
    needs_report += [f"--section {s}" for s in asked if s in REPORT_SECTIONS]
    if needs_report and not args.report:
        raise DescribeError(f"{', '.join(needs_report)} needs --report")
    report = read_report(args.report) if args.report else None
    rules = guidelines.for_command(args, report.root if report else None)
    if not asked and not implied:
        data = index(rules, report, args.json)
    else:
        wanted = SECTIONS if "all" in asked else tuple(dict.fromkeys([*asked, *implied]))
        data = describe(rules, report, wanted, tables=tuple(narrow["table"]),
                        types=tuple(narrow["type"]), pages=tuple(narrow["page"]), specs=spec_paths)
    # Compact: --json is read by programs and agents, and indentation was half of its size.
    print(json.dumps(data, ensure_ascii=False, separators=(",", ":")) if args.json
          else to_text(data))
    return 0


def index(rules: Guidelines, report: Report | None, as_json: bool) -> dict[str, Any]:
    """What a bare `describe` prints: each section, what it holds and its size in characters, in
    the output format asked for, so a reader can tell what is worth asking for."""
    full = describe(rules, report, SECTIONS)
    entries: dict[str, Any] = {}
    for name in SECTIONS:
        entry: dict[str, Any] = {"about": ABOUT[name]}
        if name in full:
            part = {name: full[name]}
            entry["size"] = len(json.dumps(part, ensure_ascii=False, separators=(",", ":")) if as_json
                                else to_text(part))
        else:
            entry["needs"] = "--report"
        entries[name] = entry
    return {"index": entries,
            "usage": "ask for the sections you need: --section NAME (repeatable), or --section all; "
                     "--table, --type and --page narrow model, types and pages"}


def describe(rules: Guidelines, report: Report | None,
             sections: tuple[str, ...] = SECTIONS, *, tables: tuple[str, ...] = (),
             types: tuple[str, ...] = (), pages: tuple[str, ...] = (),
             specs: tuple[Path, ...] = ()) -> dict[str, Any]:
    """The named sections, in SECTIONS order. Only those are built: the model reads the TMDL and
    the pages walk every visual, which an agent asking for `types` alone shouldn't pay for.
    ``tables``, ``types`` and ``pages`` keep only the named ones in their section."""
    build = {
        "spec": lambda: SPEC_SYNTAX,
        "guidelines": lambda: _guidelines(rules),
        "resolved": lambda: _resolved(rules, specs),
        "types": lambda: _types(rules.visuals, types),
        "layouts": lambda: _layouts(rules),
        "model": lambda: _model(report, tables),
        "pages": lambda: _pages(report, rules.visuals, pages),
    }
    return {name: build[name]() for name in SECTIONS
            if name in sections and (report is not None or name not in REPORT_SECTIONS)}


def _pick(what: str, names: tuple[str, ...], known: list[str]) -> None:
    """Refuse a name that isn't there, naming what is."""
    for name in names:
        if name not in known:
            raise DescribeError(f"no {what} {name!r}" + semantic._did_you_mean(name, known, repr)
                                + f" ({what}s: {', '.join(known) or 'none'})")


def _pages(report: Report, visual_dirs: tuple[Path, ...], names: tuple[str, ...] = ()) -> list[dict]:
    """Every page, or the ones named (by display name or id)."""
    _pick("page", tuple(n for n in names if n not in {p.name for p in report.pages}),
          [p.display_name for p in report.pages])
    shown = {p.name: p.display_name for p in report.pages}
    out = []
    for p in report.pages:
        if names and p.display_name not in names and p.name not in names:
            continue
        page: dict[str, Any] = {"name": p.display_name, "id": p.name, "spec": p.spec,
                                "layout": p.layout, "size": [p.width, p.height]}
        # Keys that don't apply are left out: a report page that is shown has neither.
        if p.is_tooltip:
            page["tooltip"] = {"fields": [f"{t}[{c}]" for t, c in tooltips.bound_columns(p.source.data)]}
        if p.visibility == tooltips.HIDDEN:
            page["hidden"] = True
        visuals = []
        for v in sorted(p.visuals, key=lambda v: (v.rect.y, v.rect.x, v.name)):
            entry = _visual(v, visual_dirs)
            section = tooltips.linked(v.source.data) if v.source is not None else None
            if section:
                entry["tooltip_page"] = shown.get(section, section)
            visuals.append(entry)
        page["visuals"] = visuals
        out.append(page)
    return out


def _visual(v: Visual, visual_dirs: tuple[Path, ...]) -> dict[str, Any]:
    """A visual as the manifest describes it, compacted: the spec type for a visual Blueprint
    built (else the PBIR type), its region, title and fields by slot, and its position as
    [x, y, w, h]. Keys that don't apply are left out: no region means Blueprint didn't place it."""
    m = manifest.visual_summary(v, visual_dirs)
    # A group container has no visual type of its own.
    out: dict[str, Any] = {"id": m["id"], "type": m["type"] or ("group" if v.is_group else "-")}
    for key in ("region", "title"):
        if m.get(key):
            out[key] = m[key]
    if m["slots"]:
        out["slots"] = m["slots"]
    if v.group_name:
        out["group"] = v.group_name
    if v.parent_group:
        # Its position is relative to the group (probe 57), so it isn't shown as a page position.
        out["in_group"] = v.parent_group
    elif m["position"]:
        pos = m["position"]
        out["position"] = [pos["x"], pos["y"], pos["w"], pos["h"]]
    if m.get("ignored"):
        out["ignored"] = True
    return out


def _guidelines(rules: Guidelines) -> dict[str, Any]:
    return {
        "name": rules.name, "version": rules.version, "sources": list(rules.sources),
        "canvas": {"width": rules.canvas.width, "height": rules.canvas.height,
                   "tooltip": {"width": rules.canvas.tooltip_width, "height": rules.canvas.tooltip_height}},
        "spacing": {"grid": rules.spacing.grid, "margin": rules.spacing.margin,
                    "gutter": rules.spacing.gutter},
        "max_visuals": rules.page.max_visuals,
        "density_policy": rules.page.density_policy,
        "require_title": rules.page.require_title,
        "title_region": rules.page.title_region,
        "default_layout": rules.layouts.default,
        # what a spec's `image:` or `icon:` may name
        "images": images.available(rules.images),
    }


def _resolved(rules: Guidelines, specs: tuple[Path, ...]) -> dict[str, Any]:
    """Every guidelines value in force, split by where it came from: ``set`` (a guidelines file,
    the report's .blueprint.yaml or --set, each value with the layer that set it) and
    ``defaults`` (Blueprint's own, defaults.yaml). With ``specs``, each spec as `apply` would
    resolve it, nothing written."""
    values = guidelines.leaves(rules.raw)
    set_by = {k: {"value": v, "by": rules.source_of(k)} for k, v in values.items()
              if rules.source_of(k) != "defaults"}
    out: dict[str, Any] = {
        "defaults_version": {"shipped": guidelines.DEFAULTS_VERSION, "pinned": rules.defaults_pin},
        "set": set_by,
        "defaults": {k: v for k, v in values.items() if k not in set_by},
    }
    if specs:
        out["specs"] = [_resolved_spec(path, rules) for path in specs]
    return out


def _resolved_spec(path: Path, rules: Guidelines) -> dict[str, Any]:
    """One spec as `apply` resolves it: the layout and each visual's region, position, id and
    title, and which of those the spec left to a default. Fields aren't checked against a model
    here: `apply --dry-run` does that."""
    try:
        page_spec = spec.load(path, rules.visuals)
        raw = yaml.safe_load(path.read_bytes())
        layout_name = page_spec.layout or rules.layouts.default
        if not layout_name:
            raise DescribeError(f"{path}: no layout (set `layout:` or layouts.default in guidelines)")
        frame = layouts.Frame.of(rules, tooltip=page_spec.tooltip is not None)
        layout = layouts.load(layout_name, rules.layouts.search_path, frame)
        placed = {p.visual.index: p.region for p in layouts.place(page_spec, layout, rules.visuals)}
    except (spec.SpecError, layouts.LayoutError) as exc:
        raise DescribeError(str(exc)) from exc
    known = contracts(rules.visuals)
    visuals = []
    for v in page_spec.visuals:
        given = raw["visuals"][v.index]
        entry: dict[str, Any] = {"id": v.id, "type": v.type}
        if v.ignore:
            entry["ignored"] = True
        elif v.index in placed:
            region = placed[v.index]
            entry["region"] = region.key
            entry["position"] = [region.rect.x, region.rect.y, region.rect.width, region.rect.height]
        if v.title is not None:
            entry["title"] = v.title
        defaults = {"id": "<type>-<n>", "region": f"{v.type}'s region ({known[v.type].region})"}
        if v.type == "header":
            defaults["title"] = "the page name"
        left = {k: why for k, why in defaults.items() if k not in given and not (v.ignore and k == "region")}
        if left:
            entry["defaulted"] = left
        visuals.append(entry)
    out: dict[str, Any] = {"spec": str(path), "id": page_spec.id, "page": page_spec.page,
                           "layout": layout_name, "size": [layout.width, layout.height]}
    defaulted = {k: why for k, why in (("id", "the file name"), ("layout", "layouts.default"))
                 if k not in raw}
    if defaulted:
        out["defaulted"] = defaulted
    if layout.notes:
        out["notes"] = list(layout.notes)
    out["visuals"] = visuals
    return out


def _types(visual_dirs: tuple[Path, ...] = (), names: tuple[str, ...] = ()) -> dict[str, Any]:
    known = contracts(visual_dirs)
    _pick("visual type", names, list(known))
    out = {}
    for name, c in known.items():
        if names and name not in names:
            continue
        out[name] = {
            "visual_type": c.visual_type,
            "region": c.region,
            "slots": {s.name: _slot(s) for s in c.slots.values()},
            "options": {o.name: list(o.values) for o in c.options.values()},
        }
        takes = ([f"{c.image.key}" + (" (required)" if c.image.required else "")] if c.image else []) \
            + (["text"] if c.text else []) + (["page"] if c.link else []) \
            + (["tooltip_page"] if c.tooltip_page else [])
        if takes:
            out[name]["takes"] = takes
    return out


def _slot(s) -> dict[str, Any]:
    """Defaults left out, as SPEC_SYNTAX["types_section"] says: false and empty are most slots."""
    out: dict[str, Any] = {"accepts": list(s.accepts)}
    if s.required:
        out["required"] = True
    if s.ordered:
        out["list"] = True
    if s.list_excludes:
        out["list_excludes"] = list(s.list_excludes)
    return out


def _layouts(rules: Guidelines) -> dict[str, Any]:
    """What choosing a layout takes: its roles and how many regions each has, and the types it
    suggests for `bp new spec`. No pixels: a rows layout's come from the guidelines, `apply` places
    the visuals, and the rectangles were most of this section's size."""
    out: dict[str, Any] = {}
    for name in layouts.available(rules.layouts.search_path):
        entry: dict[str, Any] = {"default": True} if name == rules.layouts.default else {}
        try:
            layout = layouts.load(name, rules.layouts.search_path, layouts.Frame.of(rules))
        except layouts.LayoutError as exc:
            out[name] = {**entry, "usable": False, "problems": [str(exc)]}
            continue
        roles: dict[str, int] = {}
        for r in layout.regions:
            roles[r.role] = roles.get(r.role, 0) + 1
        entry["roles"] = roles
        # A row with column widths ([48, fill]) has regions of its role that differ in width: give
        # those widths, the one thing about such a row the roles don't say (which region is the icon).
        by_row: dict[tuple[str, int], list] = {}
        for r in layout.regions:
            by_row.setdefault((r.role, r.rect.y), []).append(r)
        widths = {r.key: r.rect.width for row in by_row.values()
                  if len({r.rect.width for r in row}) > 1 for r in row}
        if widths:
            entry["widths"] = widths
        suggests = {r.key: r.visual for r in layout.regions if r.visual}
        if suggests:
            entry["suggests"] = suggests
        if layout.notes:
            entry["notes"] = list(layout.notes)
        out[name] = entry
    return out


def _quote(table: str) -> str:
    return table if table.replace("_", "a").isalnum() else "'" + table.replace("'", "''") + "'"


def _ref(model: semantic.SemanticModel, quoted_table: str, name: str, is_measure: bool) -> str:
    """A field in spec syntax, flagged when a measure name lives in several tables."""
    if not is_measure:
        return f"{quoted_table}[{name}]"
    homes = model.measures.get(name, [])
    return f"[{name}]" + (f"  (ambiguous: in {', '.join(homes)})" if len(homes) > 1 else "")


def _model(report: Report, names: tuple[str, ...] = ()) -> dict[str, Any]:
    pbir = report.source.documents.get(Path("definition.pbir"))
    try:
        model = semantic.load(semantic.model_dir_for(report.root, pbir.data if pbir else {}))
    except semantic.ModelError as exc:
        return {"available": False, "problem": str(exc), "tables": {}}
    # Hidden columns and measures are listed apart: what a report author sees in Desktop's Data
    # pane comes first. A hidden table's columns count as hidden, but its own visible measures are
    # listed (a hidden table holding the measures is a common pattern: the Procurement sample's
    # visuals use them). A hidden table with nothing visible (auto-date tables) is left out.
    _pick("table", names, sorted(model.tables))
    tables: dict[str, Any] = {}
    left_out = []
    for table in sorted(model.tables):
        q = _quote(table)
        measures = sorted(m for m, homes in model.measures.items() if table in homes)
        columns = sorted(model.tables[table])
        hidden = {n for t, n in model.hidden if t == table}
        if table in model.hidden_tables:
            hidden |= set(columns)
            if not [m for m in measures if m not in hidden]:
                left_out.append(table)
                continue
        tables[table] = {
            "columns": [_ref(model, q, c, False) for c in columns if c not in hidden],
            "measures": [_ref(model, q, m, True) for m in measures if m not in hidden],
            "hierarchies": {f"{q}[{h}]": list(levels)
                            for (t, h), levels in sorted(model.hierarchies.items()) if t == table},
            "hidden": [_ref(model, q, n, n in measures) for n in sorted(set(columns) | set(measures))
                       if n in hidden],
            "fields": {_ref(model, q, n, n in measures).split("  (")[0]:
                       _field(model, table, q, n, n in measures, n in hidden)
                       for n in sorted(set(columns) | set(measures))},
        }
    shown = set(tables)
    rels = [r for r in model.relationships if r.from_table in shown and r.to_table in shown]
    rels_left_out = len(model.relationships) - len(rels)  # an end in a table that isn't listed
    if names:  # the named tables, and the relationships that touch them
        tables = {t: v for t, v in tables.items() if t in names}
        rels = [r for r in rels if r.from_table in names or r.to_table in names]
        left_out = [t for t in left_out if t in names]
    # Always there: a Copilot eval asked for year-over-year growth and every run wrote a measure
    # into the TMDL itself, because nothing it read said that is not Blueprint's to do.
    notes = [MODEL_BOUNDARY]
    if not any(t["measures"] for t in tables.values()):
        notes.append("the model has no visible measures: visuals can only summarise columns "
                     "(slot `aggregate:`), so year-over-year, % of total, running totals and Top N "
                     "are out of reach until the model has measures for them (Blueprint never "
                     "creates measures; the Power BI Modeling MCP can)")
    return {"available": True, "tables": tables, "hidden_tables": left_out, "notes": notes,
            "relationships": [{"from": f"{_quote(r.from_table)}[{r.from_column}]",
                               "to": f"{_quote(r.to_table)}[{r.to_column}]",
                               "properties": r.properties} for r in rels],
            "relationships_left_out": rels_left_out}


def _field(model: semantic.SemanticModel, table: str, q: str, name: str, is_measure: bool,
           hidden: bool) -> dict[str, Any]:
    """One field's structure, every key always present: None means the TMDL doesn't write it."""
    props = model.properties.get((table, name), {})
    out: dict[str, Any] = {"kind": "measure" if is_measure else "column", "hidden": hidden}
    for key, label in semantic.FIELD_PROPERTIES.items():
        out[label] = props.get(key)
    if out["sort_by"] is not None:
        out["sort_by"] = f"{q}[{out['sort_by']}]"
    return out


def to_text(data: dict[str, Any]) -> str:
    lines: list[str] = []
    if "index" in data:
        lines.append("Sections (bp describe --section NAME, repeatable; --section all for everything)")
        width = max(map(len, data["index"]))
        for name, entry in data["index"].items():
            size = f"{entry['size']:>6} chars" if "size" in entry else f"needs {entry['needs']:<6}"
            lines.append(f"  {name:<{width}}  {size}  {entry['about']}")
        lines.append(f"  {data['usage']}")
    if "guidelines" in data:
        lines += _text_guidelines(data["guidelines"])
    if "resolved" in data:
        lines += _text_resolved(data["resolved"])
    if "spec" in data:
        lines += _text_spec(data["spec"])
    if "types" in data:
        lines += _text_types(data["types"])
    if "layouts" in data:
        lines += _text_layouts(data["layouts"])
    if "model" in data:
        lines += _text_model(data["model"])
    if "pages" in data:
        lines += _text_pages(data["pages"])
    return "\n".join(lines).rstrip()


def _text_guidelines(g: dict[str, Any]) -> list[str]:
    c, sp = g["canvas"], g["spacing"]
    return [f"Guidelines: {g['name'] or '(unnamed)'} v{g['version']}  [{' < '.join(g['sources'])}]",
             (f"  canvas {c['width'] or '*'}x{c['height'] or '*'} (tooltip pages "
              f"{c['tooltip']['width'] or '*'}x{c['tooltip']['height'] or '*'}), grid {sp['grid']}px, "
             f"margin {sp['margin']}px, gutter {sp['gutter']}px, max_visuals {g['max_visuals'] or 'none'} "
             f"(policy {g['density_policy']})"),
             *(["  every page needs a `type: header` visual (page.require_title)"
                + (f", in a {g['title_region']!r} region" if g["title_region"] else "")]
               if g["require_title"] else
               [f"  a header must be in a {g['title_region']!r} region"] if g["title_region"] else []),
             ""]


def _text_resolved(r: dict[str, Any]) -> list[str]:
    v = r["defaults_version"]
    pin = f", pinned {v['pinned']}" if v["pinned"] is not None else ", not pinned"
    lines = [f"Resolved guidelines (defaults version {v['shipped']}{pin})"]
    width = max(map(len, r["set"]), default=0)
    lines += [f"  {k:<{width}}  {_yaml_value(e['value'])}  <- {e['by']}" for k, e in r["set"].items()]
    if not r["set"]:
        lines.append("  nothing set: every value is Blueprint's default")
    lines.append(f"  {len(r['defaults'])} more from Blueprint's defaults (--json lists them): "
                 + ", ".join(r["defaults"]))
    for s in r.get("specs", []):
        left = "".join(f"; {k} from {why}" for k, why in s.get("defaulted", {}).items())
        lines.append(f"Spec {s['spec']}: page {s['page']!r}, layout {s['layout']} at "
                     f"{s['size'][0]}x{s['size'][1]}{left}")
        lines += [f"  note: {n}" for n in s.get("notes", [])]
        for vis in s["visuals"]:
            where = ("ignored" if vis.get("ignored") else
                     f"{vis['region']} at {','.join(f'{n:g}' for n in vis['position'][:2])} "
                     f"{vis['position'][2]:g}x{vis['position'][3]:g}")
            title = f" {vis['title']!r}" if "title" in vis else ""
            left = "".join(f"; {k} from {why}" for k, why in vis.get("defaulted", {}).items())
            lines.append(f"  {vis['id']} ({vis['type']}){title}: {where}{left}")
    lines.append("")
    return lines


def _yaml_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value


def _text_spec(s: dict[str, Any]) -> list[str]:
    lines = ["Spec syntax (YAML)", f"  start: {s['start']}", "  required:"]
    lines += [f"    {k}: {v}" for k, v in s["required"].items()]
    lines.append("  left out, each of these defaults: "
                 + "; ".join(f"{k}: {v}" for k, v in s["defaults"].items()))
    lines.append("  page keys:")
    lines += [f"    {k}: {v}" for k, v in s["page_keys"].items()]
    lines.append("  each visual:")
    lines += [f"    {k}: {v}" for k, v in s["visual_keys"].items()]
    lines.append("  field references:")
    lines += [f"    {k:<17} {v}" for k, v in s["fields"].items()]
    lines.append("  a slot entry as a mapping:")
    lines += [f"    {k}: {v}" for k, v in s["slot_keys"].items()]
    lines.append("  each filter (page or visual filters:):")
    lines += [f"    {k}: {v}" for k, v in s["filter_keys"].items()]
    lines += [f"    {s['filter_rules']}", f"    e.g. {s['filter_example']}"]
    lines.append("  example:")
    lines += [f"    {ln}" for ln in s["example"].splitlines()]
    lines.append("")
    return lines


def _text_types(types: dict[str, Any]) -> list[str]:
    lines = ["Visual types (type -> default region, (set): the spec says; slots: accepted kinds, * required, [] list allowed)"]
    for name, t in types.items():
        slots = ", ".join(f"{n}{'*' if sl.get('required') else ''}{'[]' if sl.get('list') else ''}: "
                          f"{'|'.join(sl['accepts'])}"
                          + (f" (a list only without {'/'.join(sl['list_excludes'])})"
                             if sl.get("list_excludes") else "")
                          for n, sl in t["slots"].items())
        options = "; options " + ", ".join(f"{n}: {'|'.join(v)}" for n, v in t["options"].items()) \
            if t["options"] else ""
        takes = "takes " + ", ".join(t["takes"]) if t.get("takes") else ""
        width = max(map(len, types))
        region = t["region"] or "(set)"  # no default: the spec's region: says
        body = slots or takes or "(no slots)"
        extra = f"; {takes}" if slots and takes else ""
        lines.append(f"  {name:<{width}} region {region:<8} {body}{options}{extra}")
    lines.append("")
    return lines


def _text_layouts(lays: dict[str, Any]) -> list[str]:
    lines = ["Layouts"]
    if not lays:
        lines.append("  (none: layouts.search_path is empty; `bp new project <dir>` writes a starter set)")
    for name, lay in lays.items():
        flag = " (default)" if lay.get("default") else ""
        if "roles" not in lay:
            lines.append(f"  {name}{flag}: unusable: {lay['problems'][0]}")
            continue
        roles = ", ".join(f"{n} {r}" for r, n in lay["roles"].items())
        size = "{}x{}; ".format(*lay["canvas"]) if "canvas" in lay else ""
        form = f" [{lay['form']}]" if "form" in lay else ""
        lines.append(f"  {name}{flag}: {size}{roles}{form}")
        if lay.get("suggests"):
            lines.append(f"    suggests (for `bp new spec`): "
                         f"{', '.join(f'{k} {v}' for k, v in lay['suggests'].items())}")
        lines += [f"    note: {n}" for n in lay.get("notes", [])]
    lines.append("")
    return lines


def _text_model(m: dict[str, Any]) -> list[str]:
    lines = ["Model fields"]
    if not m["available"]:
        lines.append(f"  not available: {m['problem']}")
    for table, t in m["tables"].items():
        lines.append(f"  {table}")
        if t["measures"]:
            lines.append(f"    measures: {', '.join(t['measures'])}")
        if t["columns"]:
            lines.append(f"    columns:  {', '.join(t['columns'])}")
        for h, levels in t["hierarchies"].items():
            lines.append(f"    hierarchy {h}: {' > '.join(levels)}")
        if t["hidden"]:
            lines.append(f"    hidden:   {', '.join(t['hidden'])}")
        for ref, f in t["fields"].items():
            if f["sort_by"]:
                lines.append(f"    {ref} sorts by {f['sort_by']}")
    if m.get("hidden_tables"):
        lines.append(f"  ({len(m['hidden_tables'])} hidden table(s) with nothing visible, not listed: "
                     f"{', '.join(m['hidden_tables'])})")
    for note in m.get("notes", []):
        lines.append(f"  note: {note}")
    if m.get("relationships"):
        lines.append("  relationships:")
        lines += [f"    {r['from']} -> {r['to']}" for r in m["relationships"]]
    lines.append("  (types, summarization and format strings: --json --section model)")
    lines.append("")
    return lines


def _text_pages(pages: list[dict[str, Any]]) -> list[str]:
    lines = ["Pages (spec = the spec id that built it)"]
    for p in pages:
        w, h = p["size"]
        size = f"{w:g}x{h:g}" if w is not None and h is not None else "no fixed size"
        built = f"spec {p['spec']}, layout {p['layout']}" if p["spec"] else "not built by a spec"
        kind = ("; tooltip page" + (f", fields {', '.join(p['tooltip']['fields'])}" if p["tooltip"]["fields"] else "")
                if "tooltip" in p else "")
        lines.append(f"  {p['name']}  ({size}; {built}{kind}{'; hidden' if p.get('hidden') else ''})")
        for v in p["visuals"]:
            pos = "x={:g} y={:g} w={:g} h={:g}".format(*v["position"]) if "position" in v else "-"
            slots = "; ".join(f"{k}: {', '.join(f) if isinstance(f, list) else f}"
                              for k, f in v.get("slots", {}).items())
            lines.append(f"    {v['id']:<22} {v.get('region', '-'):<10} {v['type']:<16} {pos}"
                         + (f"  {v['title']!r}" if "title" in v else "")
                         + (f"  {slots}" if slots else "")
                         + (f"  [in group {v['in_group']}]" if "in_group" in v else "")
                         + (f"  [tooltip page {v['tooltip_page']!r}]" if "tooltip_page" in v else "")
                         + ("  [ignored]" if v.get("ignored") else ""))
    lines.append("")
    return lines
