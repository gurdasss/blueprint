"""`bp apply <spec>...`: create or update pages from page specs, one page per spec.

Several specs (or folders of ``*.yaml`` specs) can be given at once. All of them are checked
first (spec, layout, bindings, page ownership), and if any can't be applied nothing is written
and every problem is reported. Then they're applied in order and the manifest is regenerated once.

First run: a new page (sized to the guidelines' canvas) is created and registered in pages.json,
and one visual per placed spec entry, in the layout region it was assigned.

Re-run: the page and visuals Blueprint created are found again by their annotations, and only
what Blueprint owns is updated: positions (the layout is the source of truth) and titles.
Anything that would need guessing or destroying is refused or reported instead:

- page size differs from the layout's canvas (the guidelines' canvas for a rows layout): error,
  unless ``--resize-pages``, which writes the page's new ``width``/``height`` and re-places the
  Blueprint visuals the spec still has. Nothing is scaled: each visual goes where the layout puts
  it on the new canvas. Hand-placed, ignored and dropped visuals stay where they are; one that
  would end up outside the new page is an error;
- a visual's type changed in the spec: error (delete it in Desktop, re-apply); changed field
  bindings or options are rebound or set in place (render.with_bindings, with_option);
- a Blueprint-created visual is no longer in the spec: warning, left in place (never delete);
- a new visual lands on a hand-placed one: warning (`bp check` reports the overlap).

Hand-placed visuals are never touched, and `blueprint: ignore` entries are never created or changed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from blueprint import guidelines, images, layouts, manifest, spec
from blueprint.commands import snap as snap_cmd
from blueprint.commands import theme as theme_cmd
from blueprint.grid import EPS
from blueprint.model import Page, Rect, Report, Visual
from blueprint.pbir import filters as pbir_filters
from blueprint.pbir import ids, registry, render, resources, semantic, tooltips, writer
from blueprint.pbir.reader import read_report
from blueprint.plan import Plan, tell_written
from blueprint.slots import contracts
from blueprint.validate import _intersects

PAGES = Path("definition/pages")


class ApplyError(Exception):
    pass


def _resolve(placements: list[layouts.Placement], report: Report, visual_dirs: tuple[Path, ...] = (),
             palette: guidelines.Palette | None = None) -> tuple[dict[str, dict[str, list[render.Binding]]],
                        dict[str, tuple[render.Binding, str]]]:
    """Spec field references -> PBIR bindings by query role, and each visual's sort, both checked
    against the semantic model."""
    if not any(p.visual.slots for p in placements):
        return {}, {}
    pbir = report.source.documents[Path("definition.pbir")].data
    model = semantic.load(semantic.model_dir_for(report.root, pbir))
    known = contracts(visual_dirs)
    out: dict[str, dict[str, list[render.Binding]]] = {}
    sorts: dict[str, tuple[render.Binding, str]] = {}
    problems: list[str] = []
    for p in placements:
        v = p.visual
        roles: dict[str, list[render.Binding]] = {}
        for slot_name, refs in v.slots.items():
            slot = known[v.type].slots[slot_name]
            for j, ref in enumerate(refs):
                at = f"visuals[{v.index}].slots.{slot_name}" + (f"[{j}]" if len(refs) > 1 else "")
                levels = model.hierarchies.get((ref.table, ref.name)) if ref.kind == "column" else None
                if levels is not None:
                    # Table[Name] names a hierarchy built in the model (names are unique in a table):
                    # it binds all its levels in order, as Desktop does when one is dragged (probe 16).
                    if "hierarchy" not in slot.accepts:
                        problems.append(f"{at}: {ref} is a hierarchy, but {v.type}'s {slot_name} doesn't "
                                        "take one (no Desktop probe has verified it there)")
                        continue
                    roles.setdefault(slot.role, []).extend(
                        render.Binding("hierarchy_level", ref.table, ref.name, lvl) for lvl in levels)
                    continue
                try:
                    if ref.kind == "measure":
                        table = model.measure_table(ref.name)
                    else:
                        model.check_column(ref.table, ref.name)
                        table = ref.table
                except semantic.ModelError as exc:
                    problems.append(f"{at}: {exc}")
                    continue
                if ref.aggregate:
                    stops = None
                    if ref.gradient:
                        stops = palette.gradient(ref.gradient) if palette else None
                        if stops is None:
                            need = ("palette.minimum and palette.maximum" if ref.gradient == 2 else
                                    "palette.minimum, palette.center and palette.maximum")
                            problems.append(f"{at}: gradient: {ref.gradient} needs {need} in the "
                                            "guidelines, which supply the colours")
                            continue
                    text = model.properties.get((table, ref.name), {}).get("dataType") == "string"
                    roles.setdefault(slot.role, []).append(render.Binding(
                        "aggregation", table, ref.name, function=spec.AGGREGATIONS[ref.aggregate],
                        format=ref.format, gradient=stops, text=text))
                else:
                    roles.setdefault(slot.role, []).append(
                        render.Binding(ref.kind, table, ref.name, format=ref.format))
        if v.sort is not None:
            ref = v.sort.by
            try:
                table = model.measure_table(ref.name) if ref.kind == "measure" else ref.table
                if ref.kind != "measure":
                    model.check_column(ref.table, ref.name)
            except semantic.ModelError as exc:
                problems.append(f"visuals[{v.index}].sort.by: {exc}")
            else:
                if ref.aggregate:  # probe 41: Desktop sorts on the Aggregation, same Function code
                    target = render.Binding("aggregation", table, ref.name,
                                            function=spec.AGGREGATIONS[ref.aggregate])
                else:
                    target = render.Binding(ref.kind, table, ref.name)
                sorts[v.id] = (target, spec.DIRECTIONS[v.sort.direction])
        for role, fields in roles.items():
            names = [f.projection()["nativeQueryRef"] for f in fields]
            clashes = sorted({n for n in names if names.count(n) > 1})
            for n in clashes:
                problems.append(
                    f"visuals[{v.index}]: two fields in {role} would both be called {n!r}. Desktop "
                    "names count and distinct count of a column the same and adds a digit by hand "
                    "(probe 29); Blueprint won't guess that, so bind one of them")
        out[v.id] = roles
    if problems:
        raise ApplyError("field references don't match the semantic model:\n  " + "\n  ".join(problems))
    return out, sorts


# Column data types a filter's values have been verified for (probes 54, 55): text, and whole
# numbers written as `100L`. A comparison needs a number.
FILTER_TYPES = {"string": str, "int64": int}


def _resolve_filters(page_spec: spec.PageSpec, report: Report) -> tuple[
        list[pbir_filters.Filter], dict[str, list[pbir_filters.Filter]]]:
    """The spec's page and visual filters, checked against the semantic model: the column exists,
    isn't a hierarchy, and its data type takes the values given."""
    lists = [("filters", None, page_spec.filters)] + [
        (f"visuals[{v.index}].filters", v.id, v.filters) for v in page_spec.visuals if v.filters and not v.ignore]
    if not any(fs for _, _, fs in lists):
        return [], {}
    pbir = report.source.documents[Path("definition.pbir")].data
    model = semantic.load(semantic.model_dir_for(report.root, pbir))
    problems: list[str] = []
    page_out: list[pbir_filters.Filter] = []
    visual_out: dict[str, list[pbir_filters.Filter]] = {}
    for at, vid, specs in lists:
        out = page_out if vid is None else visual_out.setdefault(vid, [])
        for j, f in enumerate(specs):
            where, ref = f"{at}[{j}]", f.field
            if (ref.table, ref.name) in model.hierarchies:
                problems.append(f"{where}: {ref.table}[{ref.name}] is a hierarchy; filter one of its "
                                "columns (no Desktop probe has verified a filter on a hierarchy)")
                continue
            try:
                model.check_column(ref.table, ref.name)
            except semantic.ModelError as exc:
                problems.append(f"{where}: {exc}")
                continue
            dtype = model.properties.get((ref.table, ref.name), {}).get("dataType")
            kind = FILTER_TYPES.get(dtype)
            if kind is None:
                problems.append(f"{where}: {ref.table}[{ref.name}] is {dtype or 'of no stated type'}; "
                                "filters are verified on text (string) and whole-number (int64) "
                                "columns only")
                continue
            if f.condition in spec.COMPARISONS and kind is not int:
                problems.append(f"{where}.{f.condition}: {ref.table}[{ref.name}] is text; a comparison "
                                "needs a whole-number column (use in or not_in for text)")
                continue
            wrong = [v for v in f.values if not isinstance(v, kind)]
            if wrong:
                what = "text" if kind is str else "whole numbers"
                problems.append(f"{where}.{f.condition}: {ref.table}[{ref.name}] is {dtype}, so its "
                                f"values are {what}, not {', '.join(map(repr, wrong))}"
                                + (" (quote a number to compare it as text)" if kind is str else ""))
                continue
            code = render.AGGREGATIONS[spec.AGGREGATIONS[ref.aggregate]][0] if ref.aggregate else None
            out.append(pbir_filters.Filter(ref.table, ref.name, f.condition, f.values, code, str(f)))
    if problems:
        raise ApplyError("filters don't match the semantic model:\n  " + "\n  ".join(problems))
    return page_out, visual_out


def _filter_edits(what: str, edited: list[str]) -> str:
    return (f"{what}: filter(s) Blueprint wrote were changed in Desktop ({', '.join(edited)}). Put "
            "the Desktop change in the spec, or pass --overwrite-edits to replace it")


# Said once when a spec filters on values: Blueprint reads no data, so it can't tell a value
# that isn't there, which silently filters everything out.
FILTER_VALUES = ("filter values are written as the spec gives them; Blueprint reads no data, so "
                 "it can't check they exist, and a value that isn't in the data selects nothing")


def _find_page(report: Report, page_spec: spec.PageSpec, take_over: bool) -> Page | None:
    """The page this spec builds: the one marked with its spec id (so renaming `page:` renames the
    page instead of creating a second one). A Blueprint page of the same name marked for another
    spec, or for none, is built only with --take-over."""
    sid, name = page_spec.id, page_spec.page
    mine = [p for p in report.pages if p.spec == sid]
    if len(mine) > 1:
        raise ApplyError(f"several pages are marked as built by spec {sid!r}: "
                         + ", ".join(f"{p.display_name!r} ({p.name})" for p in mine)
                         + ". Blueprint can't tell which one the spec owns (a page copied in Desktop "
                         "may carry the mark). Keep one: delete the others, or remove the "
                         "blueprint.spec annotation from their page.json")
    named = [p for p in report.pages if p.spec_page == name and p not in mine]
    if mine:
        if named:
            other = named[0]
            raise ApplyError(f"spec {sid!r} renames its page to {name!r}, but another Blueprint page "
                             f"already has that name (built by spec {other.spec!r}); choose another name")
        return mine[0]
    if len(named) > 1:
        raise ApplyError(f"several pages are marked as Blueprint page {name!r}: "
                         + ", ".join(p.name for p in named))
    if not named:
        return None
    page = named[0]
    if page.spec == sid or take_over:
        return page
    if page.spec is None:
        raise ApplyError(f"page {name!r} isn't marked with a spec id, so it isn't this spec's page. "
                         "Pass --take-over to make this spec build it, or use another page name")
    raise ApplyError(
        f"page {name!r} is built by spec {page.spec!r}, not {sid!r}. If it's the same spec (e.g. "
        f"the file was renamed), set `id: {page.spec}` in it; otherwise use another page name, or "
        "pass --take-over to make this spec build that page")


# Desktop renumbers z and tabOrder in steps of 1000 when it saves a page (probe 05: 0, 1, 2
# became 0, 1000, 2000), so Blueprint writes them that way to avoid a rewrite on the first save.
STEP = 1000


def _next(page: Page | None, key: str) -> int:
    positions = [v.source.data.get("position") for v in (page.visuals if page else [])]
    values = [p.get(key) for p in positions if isinstance(p, dict)]
    nums = [int(x) for x in values if isinstance(x, (int, float)) and not isinstance(x, bool)]
    return (max(nums) // STEP + 1) * STEP if nums else 0


def _bound(fields: dict) -> dict[str, list[tuple]]:
    """Role -> (kind, table, name, level-or-function) per field, for the report's fields or the
    spec's bindings. An aggregation has no level and a hierarchy level has no function, so the
    two share the slot: the tuple keeps its shape, and marks written before aggregations existed
    stay valid."""
    return {role: [(f.kind, f.table, f.name, f.level or f.function) for f in fs]
            for role, fs in fields.items()}


def _formats(fields: dict) -> dict[str, list[str | None]]:
    """Role -> each field's format string. Kept out of the fingerprint: the mark is what is
    *bound*, and a format is formatting that travels inside the projection (probe 29)."""
    return {role: [getattr(f, "format", None) for f in fs] for role, fs in fields.items()}


def _bindings_text(bound: dict[str, list[tuple]]) -> str:
    """Compactly, for the plan: Category [Country, Region]; Y [Total Amount]."""
    def name(kind: str, table: str, field: str, level: str | None) -> str:
        return f"{field}.{level}" if kind == "hierarchy_level" else field
    return "; ".join(f"{role} [{', '.join(name(*f) for f in fields)}]" for role, fields in sorted(bound.items()))


def _title_warnings(placements: list[layouts.Placement], rules: guidelines.Guidelines) -> list[str]:
    """What `bp check` will report under the title rules, said up front. A warning, not a refusal:
    like an overlap with a hand-placed visual, it's the guidelines' call, and check enforces it."""
    headers = [p for p in placements if p.visual.type == "header"]
    out = []
    if rules.page.require_title and not headers:
        out.append("no header: the guidelines require a page title (page.require_title); add a "
                   "`type: header` visual (its text is the page name, or its `title:`), or bp "
                   "check will fail")
    want = rules.page.title_region
    if want:
        out += [f"{p.visual.id}: header placed in region {p.region.key}, but page.title_region is "
                f"{want!r}; bp check will fail" for p in headers if p.region.role != want]
    return out


def _gap_warnings(page_spec: spec.PageSpec, layout: layouts.Layout,
                  placements: list[layouts.Placement], rules: guidelines.Guidelines,
                  frame: layouts.Frame) -> list[str]:
    """An empty region leaves a gap. Blueprint never reflows a layout, so it says so and names
    the layouts on the search path that place this spec, on the same canvas and within the
    guidelines, with every region filled."""
    empty = layouts.unused(layout, placements)
    if not empty:
        return []
    fits = []
    for name in layouts.available(rules.layouts.search_path):
        if name == layout.name:
            continue
        try:
            other = layouts.load(name, rules.layouts.search_path, frame)
            if not layouts.unused(other, layouts.place(page_spec, other, rules.visuals)):
                fits.append(name)
        except layouts.LayoutError:
            continue
    hint = (f"layout(s) that fit with no gap: {', '.join(fits)}" if fits
            else "no layout on the search path fits this spec with no gap")
    return [(f"layout {layout.name!r} leaves {', '.join(r.key for r in empty)} empty, a gap on "
            f"the page; {hint}")]


# Said when a spec summarises a column in a visual: the page is right, but this is where what a
# spec can express ends, and an agent should hear it here rather than find out from the result.
SUMMARISED_COLUMN = ("a column summarised in the visual. That draws the plain total; a spec can't "
                     "ask for year-over-year, % of total, running totals or a Top N filter. For "
                     "those, bind a model measure that computes it: Blueprint binds measures but "
                     "never creates them (the Power BI Modeling MCP can)")


def build_plan(args: argparse.Namespace, spec_path: Path) -> Plan:
    report = read_report(args.report)
    rules = guidelines.for_command(args, report.root)
    page_spec = spec.load(spec_path, rules.visuals)
    layout_name = page_spec.layout or rules.layouts.default
    if not layout_name:
        raise ApplyError(f"{page_spec.source}: no layout (set `layout:` or layouts.default in guidelines)")
    is_tooltip = page_spec.tooltip is not None
    frame = layouts.Frame.of(rules, tooltip=is_tooltip)
    if is_tooltip and (frame.width is None or frame.height is None):
        raise ApplyError(f"{page_spec.source}: a tooltip page takes its size from the guidelines' "
                         "canvas.tooltip, which sets none; set canvas.tooltip.width and height "
                         "(Desktop's Tooltip canvas is 400x300)")
    layout = layouts.load(layout_name, rules.layouts.search_path, frame)
    placements = layouts.place(page_spec, layout, rules.visuals)
    bindings, sorts = _resolve(placements, report, rules.visuals, rules.palette)
    page_filters, visual_filters = _resolve_filters(page_spec, report)
    found = {vs.image: images.find(vs.image, rules.images) for vs in page_spec.visuals
             if vs.image and not vs.ignore}
    run_pages = {page_spec.page: page_spec.id, **getattr(args, "run_pages", {})}
    links = _resolve_links(page_spec, report, run_pages)
    run_tips = {*getattr(args, "run_tooltips", set()), *([page_spec.page] if is_tooltip else [])}
    tips = _resolve_tooltip_pages(page_spec, report, run_pages, run_tips)
    tip_fields = _resolve_tooltip_fields(page_spec, report) if is_tooltip else []
    overwrite = getattr(args, "overwrite_edits", False)
    known = contracts(rules.visuals)
    plan = Plan(root=report.root)
    plan.warnings.extend(report.warnings)
    plan.warnings.extend(_title_warnings(placements, rules))
    plan.warnings.extend(_gap_warnings(page_spec, layout, placements, rules, frame))
    page = _find_page(report, page_spec, getattr(args, "take_over", False))
    placed = {p.visual.id: known[p.visual.type] for p in placements}
    drawn = {v.spec_id: render.options_in_force(v.source.data, placed[v.spec_id])
             for v in (page.visuals if page else []) if v.spec_id in placed}
    too_small, cramped = layouts.size_problems(placements, rules.visuals, bindings, drawn)
    if too_small:
        raise ApplyError(f"{page_spec.source}: " + "; ".join(too_small))
    plan.warnings.extend(cramped)
    plan.notes.extend(layout.notes)
    plan.notes.extend(n for n in [guidelines.defaults_note(rules)] if n)
    _store_images(plan, report, found, force_schema=args.force_schema)
    built_with = f"{rules.name}@{rules.version}"
    rule = rules.typography.get("header")
    header_style = render.text_style(rule.fonts[0] if rule and rule.fonts else None,
                                     rule.sizes[0] if rule and rule.sizes else None)

    if page is None:
        pid = ids.page_id(page_spec.page, {p.name for p in report.pages})
        page_doc = render.page(pid, page_spec.page, layout.width, layout.height, page_spec.page,
                               layout.name, built_with, page_spec.id)
        page_doc = pbir_filters.reconcile(page_doc, (pid,), page_filters).doc
        if is_tooltip:
            page_doc = tooltips.page_doc(page_doc, hidden=page_spec.hidden)
            page_doc = tooltips.reconcile(page_doc, pid, tip_fields).doc
        kind = "tooltip page" if is_tooltip else "page"
        writer.add_create(plan, PAGES / pid / "page.json", page_doc,
                          f"new {kind} {page_spec.page!r} ({layout.width}x{layout.height}, layout {layout.name})"
                          + _filters_said(page_filters)
                          + (f", tooltip fields {tooltips.key(tip_fields)}" if tip_fields else "")
                          + (", hidden" if is_tooltip and page_spec.hidden else ""))
        registry_doc = report.source.documents.get(PAGES / "pages.json")
        if registry_doc is None:
            raise ApplyError("definition/pages/pages.json is missing; open and save the report in "
                             "Power BI Desktop first")
        writer.add_modify(plan, registry_doc, registry.with_page(registry_doc.data, pid),
                          f"register page {pid} in pageOrder", force_schema=args.force_schema)
    else:
        pid = page.name
        data, notes = page.source.data, []
        if page.is_tooltip != is_tooltip:
            was, now = ("a tooltip page", "a report page") if page.is_tooltip else ("a report page", "a tooltip page")
            raise ApplyError(f"page {page.display_name!r} is {was} in the report, but the spec makes "
                             f"it {now} (`tooltip:`); Blueprint doesn't change a page's kind. Give "
                             "the spec another page name to build a new page, or change it in Desktop")
        if (page.width, page.height) != (layout.width, layout.height):
            size = (f"the guidelines' canvas is {layout.width}x{layout.height} (layout "
                    f"{layout.name!r} follows it)")
            if not getattr(args, "resize_pages", False):
                raise ApplyError(f"page {page.display_name!r} is {page.width}x{page.height} but "
                                 f"{size}. Pass --resize-pages to resize it and re-place the "
                                 "visuals Blueprint placed (hand-placed ones stay where they are), "
                                 "or choose a matching canvas.")
            data = {**data, "width": layout.width, "height": layout.height}
            notes.append(f"resize {page.width:g}x{page.height:g} -> {layout.width}x{layout.height}")
        have = (page.spec_page, page.spec, page.layout, page.guidelines)
        want = (page_spec.page, page_spec.id, layout.name, built_with)
        if have != want:
            data = render.with_annotations(data, render.page_annotations(
                page_spec.page, layout.name, built_with, page_spec.id))
            if page.spec_page != page_spec.page:
                data = {**data, "displayName": page_spec.page}
                notes.append(f"rename page {page.display_name!r} -> {page_spec.page!r}")
            if page.spec != page_spec.id:
                notes.append(f"built by spec {page_spec.id!r}" + (f" (was {page.spec!r})" if page.spec else ""))
            if (page.layout, page.guidelines) != (layout.name, built_with):
                notes.append(f"layout {layout.name}, guidelines {built_with} "
                             f"(was {page.layout}, {page.guidelines})")
        outcome = pbir_filters.reconcile(data, (pid,), page_filters, overwrite=overwrite)
        if outcome.edited:
            raise ApplyError(_filter_edits(f"page {page.display_name!r}", outcome.edited))
        data = outcome.doc
        notes.extend(outcome.notes)
        if is_tooltip:
            tip = tooltips.reconcile(data, pid, tip_fields, overwrite=overwrite)
            if tip.edited:
                raise ApplyError(f"page {page.display_name!r}: {tip.edited[0]}. Put the Desktop "
                                 "change in the spec's tooltip.fields, or pass --overwrite-edits to "
                                 "replace it")
            data = tip.doc
            notes.extend(tip.notes)
            # hiding is the one direction probed: a spec that drops `hidden:` leaves the page as is
            if page_spec.hidden and page.visibility != tooltips.HIDDEN:
                data = tooltips.ordered({**data, "visibility": tooltips.HIDDEN})
                notes.append("hide the page")
        if notes:
            writer.add_modify(plan, page.source, data, "page: " + "; ".join(notes),
                              force_schema=args.force_schema)

    existing: dict[str, Visual] = {v.spec_id: v for v in (page.visuals if page else []) if v.spec_id}
    # Groups Blueprint wrote, by the spec's name for them (the `blueprint.group` annotation)
    ours = {v.group_name: v for v in (page.visuals if page else []) if v.group_name}
    our_names = {g.name for g in ours.values()}
    hand_placed = [v for v in (page.visuals if page else []) if not v.spec_id and v.name not in our_names]
    # What a new or moved Blueprint visual may land on: every visual Blueprint doesn't place,
    # including its own once a user put them in a group, by page coordinates. A group container
    # is only the box around its children, so it isn't one.
    obstacles = [(v, page.page_rect(v)) for v in (page.visuals if page else [])
                 if not v.is_group and v.positioned
                 and (not v.spec_id or (v.parent_group and v.parent_group not in our_names))]
    taken = {v.name for v in (page.visuals if page else [])}
    z, tab = _next(page, "z"), _next(page, "tabOrder")
    problems: list[str] = []
    group_at, new_groups, shifted = _groups(page, pid, placements, ours, existing, taken)

    for p in placements:
        vs, contract, rect = p.visual, known[p.visual.type], p.region.rect
        want = bindings.get(vs.id, {})
        img = found.get(vs.image) if vs.image else None
        parts = render.element_parts(
            contract, render.image_ref(img.file_name, img.stored_name, resources.PACKAGE) if img else None,
            vs.text, links.get(vs.link) if vs.link else None)
        current = existing.pop(vs.id, None)
        if current is not None:
            if current.visual_type != contract.visual_type:
                problems.append(f"visuals[{vs.index}] ({vs.id}): is a {current.visual_type} in the "
                                f"report but {vs.type} ({contract.visual_type}) in the spec")
                continue
            # Bindings that differ are rebound in place: the query is rewritten as for a new
            # visual and Desktop's state about the old fields is cleared (render.with_bindings);
            # title, formatting and position are kept.
            have = _bound(current.fields)
            # No mark means Blueprint can't tell its own binding from a Desktop edit: treated as
            # edited, so a differing spec never silently undoes one.
            edited = current.bindings_mark != render.bindings_fingerprint(have)
            if have != _bound(want) or _formats(current.fields) != _formats(want):
                if edited and not getattr(args, "overwrite_edits", False):
                    why = ("its fields were changed in Desktop since Blueprint wrote them"
                           if current.bindings_mark is not None else
                           "it carries no record of what Blueprint bound, so a Desktop edit can't "
                           "be told apart")
                    problems.append(
                        f"visuals[{vs.index}] ({vs.id}): {why} (now {_bindings_text(have)}); the "
                        f"spec says {_bindings_text(_bound(want))}. Put the Desktop change in the "
                        "spec, or pass --overwrite-edits to replace it")
                    continue
                current.source.data = render.with_bindings(current.source.data, want, contract.active_roles,
                                                            contract.all_level_roles)
                if have != _bound(want):
                    current.notes.append(f"rebind {_bindings_text(have)} -> {_bindings_text(_bound(want))}")
                else:
                    current.notes.append("format changed")
            # A gradient the spec asks for is written in place, or its colours rewritten when the
            # guidelines' divergent colours changed; one it doesn't ask for is left alone.
            current.source.data, regraded = render.with_gradients(current.source.data, want)
            if regraded:
                current.notes.append("gradient " + ", ".join(regraded))
            # Record what is bound now: after a rebind, or over a stale mark. A visual with no
            # mark whose fields match the spec is left as it is (nothing to rewrite).
            if want and (have != _bound(want) or (edited and current.bindings_mark is not None)):
                mark = render.bindings_fingerprint(_bound(want))
                current.source.data = render.with_annotations(current.source.data,
                                                              render.bindings_annotation(mark))
            outcome = pbir_filters.reconcile(current.source.data, (pid, vs.id),
                                             visual_filters.get(vs.id, []), overwrite=overwrite)
            if outcome.edited:
                problems.append(_filter_edits(f"visuals[{vs.index}] ({vs.id})", outcome.edited))
                continue
            current.source.data = outcome.doc
            current.notes.extend(outcome.notes)
            # The sort the spec asks for is set in place. A spec that says nothing about sorting
            # leaves whatever is there: Desktop's own default sort, or the user's (probe 31).
            wanted_sort = sorts.get(vs.id)
            if wanted_sort is not None:
                want_def = render.sort_definition(*wanted_sort)
                if render.current_sort(current.source.data) != want_def:
                    current.source.data = render.with_sort(current.source.data, wanted_sort)
                    current.notes.append(f"sort {wanted_sort[0].name} {wanted_sort[1].lower()}")
            # An option the spec sets is set in place; one the spec leaves out is Desktop's (or
            # the user's) to set, and left alone.
            for name, value in vs.options.items():
                opt = contract.options[name]
                prop, others = opt.prop(value), opt.siblings(value)
                stale = any(render.option_literal(current.source.data, opt.object, o) is not None
                            for o in others)
                if stale or render.option_literal(current.source.data, opt.object, prop) != opt.values[value]:
                    current.source.data = render.with_option(current.source.data, opt.object, prop,
                                                             opt.values[value], clear=others)
                    current.notes.append(f"option {name} -> {value}")
            if current.parent_group and current.parent_group not in our_names:
                # Put in a group in Desktop: its position is now relative to the group (probe
                # 57), and the group, not the layout, places it. Writing the region's page
                # coordinates there would throw it out of the group, so it is left as it is.
                if vs.group:
                    problems.append(f"visuals[{vs.index}] ({vs.id}): is in a group made in Desktop, "
                                    f"and the spec puts it in group {vs.group!r}; ungroup it in "
                                    "Desktop first (Blueprint never moves a visual out of a group "
                                    "it didn't make)")
                    continue
                plan.notes.append(f"{vs.id}: in a group made in Desktop, which places it now; "
                                  "its position is left as it is (ungroup it in Desktop to give "
                                  "it back to the layout)")
            else:
                parent, at = _in_group(group_at, vs.group, rect)
                # a group's box can move with it, so compare where it sits, not only its offset
                moved = not current.positioned or current.rect != at or current.parent_group != parent \
                    or vs.group in shifted
                if current.parent_group != parent:
                    current.source.data = render.with_parent(current.source.data, parent)
                    current.notes.append(f"into group {vs.group!r}" if parent else "out of its group")
                current.rect = at
                current.positioned = True  # the layout owns this visual's position: restore it
                if moved:  # a resize or a layout change can put it on a hand-placed visual
                    plan.warnings.extend(_overlap_warnings(vs.id, rect, obstacles))
            if current.region != p.region.key:
                current.source.data = render.with_annotations(
                    current.source.data, render.visual_annotations(vs.id, p.region.key))
            if vs.tooltip_page and tooltips.linked(current.source.data) != tips[vs.tooltip_page]:
                current.source.data = tooltips.with_link(current.source.data, tips[vs.tooltip_page])
                current.notes.append(f"tooltip page {vs.tooltip_page!r}")
            if parts:
                current.source.data, changed = render.with_parts(current.source.data, parts)
                if changed:
                    current.notes.append("set " + _parts_said(vs))
            if vs.type == "header":
                updated = render.with_textbox(current.source.data, vs.title or "", header_style)
                if updated is None:
                    plan.warnings.append(f"{vs.id}: header textbox was edited by hand (not a single "
                                         "text run); its text and style were left as is")
                else:
                    current.source.data = updated
            elif vs.title is not None:
                current.title = vs.title
            continue

        vid = ids.visual_id(pid, vs.id, taken)
        taken.add(vid)
        is_header = vs.type == "header"
        parent, at = _in_group(group_at, vs.group, rect)
        doc = render.visual(vid, contract.visual_type, at, z, tab, vs.id, p.region.key,
                            bindings=want or None,
                            title=None if is_header else vs.title, text=vs.title if is_header else None,
                            text_style=header_style if is_header else None,
                            options=[(contract.options[n].object, contract.options[n].prop(val),
                                      contract.options[n].values[val]) for n, val in vs.options.items()],
                            bindings_mark=render.bindings_fingerprint(_bound(want)) if want else None,
                            sort=sorts.get(vs.id), active_roles=contract.active_roles,
                            all_level_roles=contract.all_level_roles)
        doc = pbir_filters.reconcile(doc, (pid, vs.id), visual_filters.get(vs.id, [])).doc
        if parts or contract.objects or contract.visual_flags or contract.how_created:
            doc = render.element(doc, contract, parts)
        if vs.tooltip_page:
            doc = tooltips.with_link(doc, tips[vs.tooltip_page])
        if parent is not None:
            doc = render.with_parent(doc, parent)
        writer.add_create(plan, PAGES / pid / "visuals" / vid / "visual.json", doc,
                          f"new {vs.type} {vs.id!r} in region {p.region.key} at "
                          f"{rect.x},{rect.y} {rect.width}x{rect.height}"
                          + (f", in group {vs.group!r}" if parent else "")
                          + (f", {_parts_said(vs)}" if parts else "")
                          + (f", tooltip page {vs.tooltip_page!r}" if vs.tooltip_page else "")
                          + _filters_said(visual_filters.get(vs.id, [])))
        z, tab = z + STEP, tab + STEP
        plan.warnings.extend(_overlap_warnings(vs.id, rect, obstacles))
    for name, gid, box, members in new_groups:
        writer.add_create(plan, PAGES / pid / "visuals" / gid / "visual.json",
                          render.group(gid, name, box, z, tab),
                          f"new group {name!r} around {', '.join(members)} at {box.x:g},{box.y:g} "
                          f"{box.width:g}x{box.height:g}")
        z, tab = z + STEP, tab + STEP
    if page is not None and (page.width, page.height) != (layout.width, layout.height):
        problems.extend(_outside_after_resize(page, [*hand_placed, *existing.values()],
                                              layout.width, layout.height))
    if problems:
        raise ApplyError("\n  ".join(problems))

    ignored = {v.id for v in page_spec.visuals if v.ignore}
    for sid, v in sorted(existing.items()):
        if sid not in ignored:
            plan.warnings.append(f"{sid}: Blueprint visual {v.name} is no longer in the spec; left "
                                 "in place (delete it in Desktop if it should go)")

    summarised = list(dict.fromkeys(f"{vs.id} ({ref})" for vs in page_spec.visuals if not vs.ignore
                                    for refs in vs.slots.values() for ref in refs if ref.aggregate))
    if summarised:
        plan.notes.append(f"{', '.join(summarised)}: {SUMMARISED_COLUMN}")
    if any(f.values for f in [*page_filters, *(f for fs in visual_filters.values() for f in fs)]):
        plan.notes.append(FILTER_VALUES)

    plan.writes.extend(writer.plan_writes(report, force_schema=args.force_schema).writes)
    return plan


def _filters_said(fs: list[pbir_filters.Filter]) -> str:
    return f", filter(s) {'; '.join(f.label for f in fs)}" if fs else ""


def _groups(page: Page | None, pid: str, placements, ours: dict[str, Visual],
            existing: dict[str, Visual], taken: set[str]):
    """The spec's groups (probe 57's shapes). Each is the box around its visuals' regions, and
    each visual is placed relative to its top-left corner. Returns ``{group: (container name,
    box)}`` for the placement loop, the containers to create, and the groups whose box moved. A group Blueprint wrote is moved
    to its new box in place. Blueprint never deletes, so a group the spec no longer has, one a
    user put in another group, or one holding a visual the spec dropped is refused."""
    wanted: dict[str, list] = {}
    for p in placements:
        if p.visual.group:
            wanted.setdefault(p.visual.group, []).append(p)
    problems = [f"group {name!r} is in the report but no longer in the spec; Blueprint never "
                "deletes, so ungroup it in Desktop (select it, then Group -> Ungroup), or put it "
                "back in the spec" for name in sorted(set(ours) - set(wanted))]
    placed = {p.visual.id for p in placements}
    for name, g in sorted(ours.items()):
        if g.parent_group:
            problems.append(f"group {name!r} was put in another group in Desktop; ungroup that one "
                            "in Desktop first (Blueprint never moves a group it didn't make)")
        stray = sorted(sid for sid, v in existing.items() if v.parent_group == g.name and sid not in placed)
        if stray:
            problems.append(f"group {name!r} holds {', '.join(stray)}, which the spec dropped; put "
                            "it back in the spec, or take it out of the group in Desktop")
    if problems:
        raise ApplyError("\n  ".join(problems))
    at, new, shifted = {}, [], set()
    for name, ps in wanted.items():
        rects = [p.region.rect for p in ps]
        x, y = min(r.x for r in rects), min(r.y for r in rects)
        box = Rect(x, y, max(r.right for r in rects) - x, max(r.bottom for r in rects) - y)
        g = ours.get(name)
        if g is None:
            gid = ids.unique(("group", pid, name), taken)
            taken.add(gid)
            new.append((name, gid, box, [p.visual.id for p in ps]))
        else:
            gid = g.name
            if g.rect != box:
                shifted.add(name)
            g.rect, g.positioned = box, True  # the layout owns the box around its visuals
        at[name] = (gid, box)
    return at, new, shifted


def _in_group(group_at: dict[str, tuple[str, Rect]], group: str | None, rect: Rect) -> tuple[str | None, Rect]:
    """The container a visual goes in and its position there: relative to the group's top-left
    corner (probe 57), or ``rect`` itself on the page when it is in no group."""
    if group is None:
        return None, rect
    gid, box = group_at[group]
    return gid, Rect(rect.x - box.x, rect.y - box.y, rect.width, rect.height)


def _overlap_warnings(spec_id: str, rect, obstacles: list[tuple[Visual, Rect]]) -> list[str]:
    return [f"{spec_id}: overlaps " + (f"grouped visual {other.spec_id!r}" if other.spec_id else
                                       f"hand-placed visual {other.name} ({other.visual_type})")
            for other, at in obstacles if _intersects(rect, at)]


def _outside_after_resize(page: Page, staying: list[Visual], width: int, height: int) -> list[str]:
    """Visuals a resize leaves where they are (hand-placed, ignored, or dropped from the spec)
    that would end up outside the new page. Blueprint never moves them, so it refuses instead.
    A visual inside a group is positioned relative to it (probe 57) and the group's box holds its
    children, so only top-level ones are checked."""
    out = []
    for v in staying:
        if not v.positioned or v.parent_group:
            continue
        if v.rect.right > width + EPS or v.rect.bottom > height + EPS:
            why = f"Blueprint visual {v.spec_id!r} is no longer in the spec" if v.spec_id and not \
                v.ignored else "it is hand-placed or ignored"
            out.append(f"--resize-pages: visual {v.name} ({v.visual_type or 'group'}) on page "
                       f"{page.display_name!r} stays where it is ({why}) and would be outside the "
                       f"{width}x{height} page (right={v.rect.right:g}, bottom={v.rect.bottom:g}); "
                       "move it in Desktop first")
    return out


def spec_paths(items: list[Path]) -> list[Path]:
    """Spec files from the command line: files as given, folders as their ``*.yaml``, sorted."""
    out: list[Path] = []
    for item in items:
        if item.is_dir():
            found = sorted(item.glob("*.yaml"))
            if not found:
                raise ApplyError(f"{item}: folder has no *.yaml page specs")
            out.extend(found)
        else:
            out.append(item)
    seen: set[Path] = set()
    return [p for p in out if not (p.resolve() in seen or seen.add(p.resolve()))]


def _print(paths: list[Path], plans: list[Plan]) -> None:
    if len(plans) == 1:
        print(plans[0].render())
        return
    print("\n\n".join(f"== {path}\n{plan.render()}" for path, plan in zip(paths, plans, strict=True)))


_SPEC_PROBLEMS = (spec.SpecError, layouts.LayoutError, semantic.ModelError, ApplyError, images.ImageError)


def _parts_said(vs: spec.VisualSpec) -> str:
    said = [f"image {vs.image!r}" if vs.image else "", f"text {vs.text!r}" if vs.text else "",
            f"goes to page {vs.link!r}" if vs.link else ""]
    return ", ".join(s for s in said if s)


def _resolve_links(page_spec: spec.PageSpec, report: Report, run_pages: dict[str, str]) -> dict[str, str]:
    """Each ``page:`` a visual links to, by display name, as the page's folder name: what
    ``visualLink.navigationSection`` holds (probe 59). A page another spec in this run builds
    gets the folder its spec built before (a renamed page keeps it), else the name it will be
    created with (``ids.page_id`` derives it from the page's name), so the pre-flight, which sees
    the report before any spec writes, can plan it. ``run_pages``: page name -> spec id."""
    out: dict[str, str] = {}
    for vs in page_spec.visuals:
        if not vs.link or vs.ignore or vs.link in out:
            continue
        built = [p for p in report.pages if vs.link in run_pages and p.spec == run_pages[vs.link]]
        named = built or [p for p in report.pages if p.display_name == vs.link]
        if len(named) > 1:
            raise ApplyError(f"visuals[{vs.index}] ({vs.id}).page: {len(named)} pages are named "
                             f"{vs.link!r}; rename one in Desktop so the link can say which")
        if named:
            out[vs.link] = named[0].name
        elif vs.link in run_pages:
            out[vs.link] = ids.page_id(vs.link, {p.name for p in report.pages})
        else:
            pages = ", ".join(repr(p.display_name) for p in report.pages)
            raise ApplyError(f"visuals[{vs.index}] ({vs.id}).page: no page {vs.link!r} in the report "
                             f"({pages}) or in the specs of this run; apply its spec with this one, "
                             "or name a page that exists")
    return out


def _resolve_tooltip_pages(page_spec: spec.PageSpec, report: Report, run_pages: dict[str, str],
                           run_tips: set[str]) -> dict[str, str]:
    """Each ``tooltip_page:`` as the page's folder name, what ``visualTooltip.section`` holds
    (probe 61), found as ``page:`` links are (``_resolve_links``). It must be a tooltip page: one
    in the report with ``type: "Tooltip"``, or one a spec of this run builds with ``tooltip:``."""
    out: dict[str, str] = {}
    for vs in page_spec.visuals:
        name = vs.tooltip_page
        if not name or vs.ignore or name in out:
            continue
        at = f"visuals[{vs.index}] ({vs.id}).tooltip_page"
        built = [p for p in report.pages if name in run_pages and p.spec == run_pages[name]]
        named = built or [p for p in report.pages if p.display_name == name]
        if len(named) > 1:
            raise ApplyError(f"{at}: {len(named)} pages are named {name!r}; rename one in Desktop "
                             "so the tooltip can say which")
        if named:
            if not named[0].is_tooltip and name not in run_tips:
                raise ApplyError(f"{at}: page {name!r} isn't a tooltip page (a page spec makes one "
                                 "with `tooltip:`; in Desktop, Page information -> Allow use as tooltip)")
            out[name] = named[0].name
        elif name in run_pages:
            if name not in run_tips:
                raise ApplyError(f"{at}: the spec building page {name!r} has no `tooltip:`, so it "
                                 "isn't a tooltip page")
            out[name] = ids.page_id(name, {p.name for p in report.pages})
        else:
            pages = ", ".join(repr(p.display_name) for p in report.pages if p.is_tooltip) or "none"
            raise ApplyError(f"{at}: no tooltip page {name!r} in the report (tooltip pages: "
                             f"{pages}) or in the specs of this run; apply its spec with this one")
    return out


def _resolve_tooltip_fields(page_spec: spec.PageSpec, report: Report) -> list[tuple[str, str]]:
    """A tooltip page's own fields, checked against the semantic model: columns, not hierarchies
    (probe 61 bound one column)."""
    if not page_spec.tooltip:
        return []
    pbir = report.source.documents[Path("definition.pbir")].data
    model = semantic.load(semantic.model_dir_for(report.root, pbir))
    out, problems = [], []
    for j, ref in enumerate(page_spec.tooltip):
        if (ref.table, ref.name) in model.hierarchies:
            problems.append(f"tooltip.fields[{j}]: {ref} is a hierarchy; name one of its columns "
                            "(no probe has bound a hierarchy there)")
            continue
        try:
            model.check_column(ref.table, ref.name)
        except semantic.ModelError as exc:
            problems.append(f"tooltip.fields[{j}]: {exc}")
            continue
        out.append((ref.table, ref.name))
    if problems:
        raise ApplyError("tooltip fields don't match the semantic model:\n  " + "\n  ".join(problems))
    return out


def _store_images(plan: Plan, report: Report, found: dict[str, images.Image], *, force_schema: bool) -> None:
    """Copy each image the spec names into RegisteredResources, byte for byte (probe 59), and
    list it in report.json. A copy whose source changed is rewritten in place."""
    if not found:
        return
    report_doc = report.source.documents.get(Path("definition/report.json"))
    if report_doc is None:
        raise ApplyError("definition/report.json is missing; open and save the report in Power BI "
                         "Desktop first")
    for img in sorted(found.values(), key=lambda i: i.name):
        writer.add_file(plan, Path("StaticResources") / resources.PACKAGE / img.stored_name,
                        img.path.read_bytes(), f"image {img.name!r} ({img.path.name}) stored as "
                        f"{img.stored_name}")
    have = resources.items(report_doc.data)
    wanted = [{"name": i.stored_name, "path": i.stored_name, "type": "Image"}
              for i in sorted(found.values(), key=lambda i: i.name)]
    missing = [w for w in wanted if have.get(w["name"]) != w]
    if missing:
        writer.add_modify(plan, report_doc, resources.with_items(report_doc.data, missing),
                          "register " + ", ".join(w["name"] for w in missing) + " in RegisteredResources",
                          force_schema=force_schema)


def _same_page_twice(paths: list[Path]) -> list[str]:
    """Two specs in one run that would build the same page: the second would fail half-way."""
    problems, ids_seen, pages_seen = [], {}, {}
    for path in paths:
        try:
            s = spec.load(path)
        except spec.SpecError:
            continue  # reported by the pre-flight
        for key, seen, what in ((s.id, ids_seen, "spec id"), (s.page, pages_seen, "page")):
            if key in seen:
                problems.append(f"{path}: {what} {key!r} is also used by {seen[key]}")
            seen.setdefault(key, path)
    return problems


def _run_tooltips(paths: list[Path]) -> set[str]:
    """The tooltip pages this run's specs build, by name: what a `tooltip_page:` may name."""
    out = set()
    for path in paths:
        try:
            s = spec.load(path)
        except spec.SpecError:
            continue
        if s.tooltip is not None:
            out.add(s.page)
    return out


def _run_pages(paths: list[Path]) -> dict[str, str]:
    """The pages this run's specs build (name -> spec id): what a `page:` link may name before
    the page exists, or before a renamed page has its new name."""
    out = {}
    for path in paths:
        try:
            s = spec.load(path)
        except spec.SpecError:
            continue
        out.setdefault(s.page, s.id)
    return out


# One kind of write per run, and each flag only with its kind: three separate plans of the same
# report can't be pre-flighted together (each would be built against the report before the
# others' writes), so combining them is refused rather than half-done.
SPEC_FLAGS = ("take_over", "overwrite_edits", "resize_pages")


def _kind(args: argparse.Namespace) -> str:
    given = [k for k, on in (("specs", bool(args.spec)), ("--theme", args.theme),
                              ("--snap", bool(args.snap))) if on]
    if not given:
        raise ApplyError("nothing to apply: give page spec file(s) or folder(s), --theme (write "
                         "the guidelines' theme) or --snap PAGE (snap a page's visuals to the "
                         "grid)")
    if len(given) > 1:
        raise ApplyError(f"{' and '.join(given)} in one run: run them one after another "
                         "(nothing was written)")
    misplaced = [f"--{f.replace('_', '-')}" for f in SPEC_FLAGS
                 if getattr(args, f, False) and given[0] != "specs"]
    if args.replace_theme and given[0] != "--theme":
        misplaced.append("--replace-theme")
    if getattr(args, "visuals", None) and given[0] == "--theme":
        misplaced.append("--visuals")  # a theme reads no visual contracts
    if misplaced:
        raise ApplyError(f"{', '.join(misplaced)} doesn't apply with "
                         f"{'page specs' if given[0] == 'specs' else given[0]}")
    return given[0]


def run(args: argparse.Namespace) -> int:
    kind = _kind(args)
    if kind == "--theme":
        return theme_cmd.run(args)
    if kind == "--snap":
        return snap_cmd.run(args)
    paths = spec_paths(args.spec)
    # Pre-flight: every spec against the report as it is now. Nothing is written unless all pass.
    problems = _same_page_twice(paths)
    args.run_pages = _run_pages(paths)
    args.run_tooltips = _run_tooltips(paths)
    plans: list[Plan] = []
    for path in paths:
        try:
            plans.append(build_plan(args, path))
        except _SPEC_PROBLEMS as exc:
            problems.append(str(exc) if str(exc).startswith(str(path)) else f"{path}: {exc}")
    if problems:
        if len(paths) == 1:
            raise ApplyError(problems[0])
        raise ApplyError(f"{len(problems)} problem(s) in {len(paths)} spec(s); nothing was "
                         "written:\n" + "\n".join(problems))

    multi = len(paths) > 1
    if args.dry_run:
        if any(p.writes for p in plans):
            plans[-1].warnings.append(f"{manifest.FILE} would be regenerated after these writes"
                                      + ("; later specs were checked against the report as it is "
                                         "now, before the earlier ones" if multi else ""))
        _print(paths, plans)
        return 0

    for i, path in enumerate(paths):
        if i:  # the first plan is still current; later ones must see what earlier specs wrote
            plans[i] = build_plan(args, path)
        try:
            writer.apply(plans[i])
        except Exception as exc:
            if i:
                done = ", ".join(str(p) for p in paths[:i])
                raise ApplyError(f"{path}: {exc}\n(already applied: {done}; the rest were not)") from exc
            raise
    # The manifest describes the report after the writes, so it's rebuilt from disk.
    report = read_report(args.report)
    follow = manifest.plan_for(report, guidelines.for_command(args, report.root))
    writer.apply(follow)
    if multi:
        _print([*paths, Path("manifest")], [*plans, follow])
    else:
        plans[0].writes.extend(follow.writes)
        _print(paths, plans)
    written = sum(len(p.writes) for p in plans) + (len(follow.writes) if multi else 0)
    tell_written(written)
    return 0

