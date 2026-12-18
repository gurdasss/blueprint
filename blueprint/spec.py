"""Page spec parsing and validation. Pure: no files other than the spec, no PBIR knowledge.

A page spec describes *intent* (README "Page specs"):

    id: sales-overview             # optional; defaults to the file name. Links this spec to its
                                   # page, so renaming `page:` renames the page (no duplicate)
    page: Sales Overview
    layout: standard-4-up          # optional; defaults to the guidelines' layouts.default
    visuals:
      - type: header               # its text is its title; left out, the page name
      - type: column
        id: by-country             # optional stable identity (default: <type>-<n>)
        title: Sales by Country
        slots:
          category: ["Sales[Country]", "Sales[Region]"]   # ordered list = drill-down
          value: "[Total Amount]"
      - type: card
        region: kpi-row            # optional; overrides the region role the type's contract sets
      - type: table
        blueprint: ignore          # hand-placed on purpose; never touched or placed
    filters:                       # optional: the page's own filters ("Filters on this page")
      - field: "Sales[Region]"     # in the pane, nothing selected
      - {field: "Sales[Country]", in: [UK, FR]}
    tooltip: {fields: ["Sales[Country]"]}   # optional: a tooltip page (canvas.tooltip, probe 61)
    hidden: true                   # optional: hidden in view mode

A chart shows a tooltip page with ``tooltip_page: <its name>`` (where its contract allows).

A visual takes ``filters:`` too, in the same form, plus ``aggregate:`` to filter the visual's
summarised values rather than the rows (probes 54 and 55; see ``FILTER_CONDITIONS``).

Field references are syntactic here: ``Table[Column]`` or ``'Table name'[Column]`` is a
column and ``[Name]`` is a measure (its table is resolved against the semantic model later).
``Table[Name]`` may also name a hierarchy built in the model; ``bp apply`` finds that out from the
model and binds its levels, where the slot accepts one.
All problems are collected and reported together, each with its location.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from blueprint.slots import Contract, contracts

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_COLUMN = re.compile(r"^(?:'(?P<qt>(?:[^']|'')+)'|(?P<t>[A-Za-z_][\w ]*?))\[(?P<c>[^\]]+)\]$")
_MEASURE = re.compile(r"^\[(?P<m>[^\]]+)\]$")
_SPEC_KEYS = {"id", "page", "layout", "visuals", "filters", "tooltip", "hidden"}
_VISUAL_KEYS = {"type", "id", "title", "region", "slots", "options", "sort", "blueprint", "filters", "group",
                "image", "icon", "text", "page", "tooltip_page"}
# An image's name in the guidelines' images.search_path: a file name without its extension.
IMAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_ROLE_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class SpecError(Exception):
    def __init__(self, source: str, problems: list[str]) -> None:
        self.source, self.problems = source, problems
        super().__init__(f"{source}: {len(problems)} problem(s)\n  " + "\n  ".join(problems))


# A visual-level aggregation of a column: spec name -> the label render.AGGREGATIONS uses, which
# is also what the reader calls the code Desktop writes (probe 29). `count` is Desktop's "Count"
# (non-null, code 5) and `distinctcount` its "Count (Distinct)" (code 2).
AGGREGATIONS = {"sum": "Sum", "average": "Average", "count": "Count",
                "distinctcount": "DistinctCount", "min": "Min", "max": "Max"}


@dataclass(frozen=True)
class FieldRef:
    kind: str  # "measure" | "column"
    name: str
    table: str | None = None  # None for a measure until resolved against the model
    aggregate: str | None = None  # a key of AGGREGATIONS; columns only (long form)
    format: str | None = None  # a Power BI format string scoped to the visual (long form)
    gradient: int | None = None  # 2 or 3: a colour-scale background on the column (long form)

    def __str__(self) -> str:
        ref = f"[{self.name}]" if self.table is None else f"{self.table}[{self.name}]"
        return f"{self.aggregate} of {ref}" if self.aggregate else ref


DIRECTIONS = {"ascending": "Ascending", "descending": "Descending"}


@dataclass(frozen=True)
class SortSpec:
    """`sort: {by: <field>, direction: ascending|descending}` — the visual's own sort.

    Desktop writes one `query.sortDefinition` per visual, so this is a visual key, not a slot
    key. The field must be one the visual binds (probe 31).
    """
    by: FieldRef
    direction: str  # a key of DIRECTIONS


# A filter's condition: spec key -> what it is. `in`/`not_in` take a list of values (Desktop's
# basic filtering: ticked values, or "Select all" with values unticked); the comparisons take one
# value (its advanced filtering). Probes 54 and 55 verified `in`, `not_in` and `greater_than`.
FILTER_CONDITIONS = ("in", "not_in", "greater_than", "greater_or_equal", "less_than", "less_or_equal")
COMPARISONS = FILTER_CONDITIONS[2:]
# Probe 54 saw a filter on a summarised column only as a sum, compared with a whole number.
FILTER_AGGREGATES = ("sum",)


@dataclass(frozen=True)
class FilterSpec:
    """One filter on a page or a visual: a column, optionally the visual's aggregate of it, and at
    most one condition. No condition puts the field in the Filters pane with nothing selected."""
    field: FieldRef
    condition: str | None = None  # one of FILTER_CONDITIONS
    values: tuple[str | int, ...] = ()  # one for a comparison; one or more for in/not_in

    def __str__(self) -> str:
        if self.condition is None:
            return f"{self.field} (nothing selected)"
        shown = ", ".join(map(str, self.values))
        return f"{self.field} {self.condition} [{shown}]" if self.condition in ("in", "not_in") \
            else f"{self.field} {self.condition} {shown}"


@dataclass(frozen=True)
class VisualSpec:
    index: int  # position in the spec's visuals list
    type: str
    id: str  # stable identity within the page
    title: str | None = None
    slots: dict[str, tuple[FieldRef, ...]] = field(default_factory=dict)
    ignore: bool = False
    region: str | None = None  # region role chosen in the spec; None: the contract's role
    options: dict[str, str] = field(default_factory=dict)  # option name -> value (contract options)
    sort: SortSpec | None = None  # the visual's sort; None: Desktop's own (probe 31)
    filters: tuple[FilterSpec, ...] = ()  # "Filters on this visual" the spec owns
    group: str | None = None  # the name of the group it is in; visuals sharing it are one group
    image: str | None = None  # an image's `image:` or a button's `icon:`: a name in images.search_path
    text: str | None = None  # a button's text
    link: str | None = None  # `page:`: the display name of the page it goes to
    tooltip_page: str | None = None  # the display name of the tooltip page it shows on hover


@dataclass(frozen=True)
class PageSpec:
    page: str
    layout: str | None
    visuals: tuple[VisualSpec, ...]
    source: str = "<spec>"
    id: str = "spec"  # stable identity: links the spec to the page it builds, across renames
    filters: tuple[FilterSpec, ...] = ()  # "Filters on this page" the spec owns
    # `tooltip:`: the page is a tooltip page (probe 61), sized by the guidelines' canvas.tooltip;
    # these are its own tooltip fields (columns), possibly none. None: a report page.
    tooltip: tuple[FieldRef, ...] | None = None
    hidden: bool = False  # `hidden: true`: hidden in view mode (probe 61)


def default_id(path: Path) -> str:
    """A spec's default id: its file name, e.g. sales-overview.yaml -> "sales-overview"."""
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")[:40].strip("-")
    return slug or "spec"


def parse_field(text: Any) -> FieldRef | None:
    if not isinstance(text, str):
        return None
    text = text.strip()
    if m := _MEASURE.match(text):
        return FieldRef("measure", m["m"].strip())
    if m := _COLUMN.match(text):
        table = m["qt"].replace("''", "'") if m["qt"] is not None else m["t"].strip()
        return FieldRef("column", m["c"].strip(), table)
    return None


_SLOT_KEYS = ("field", "aggregate", "format", "gradient")


def parse_slot(item: Any, at: str, problems: list[str]) -> FieldRef | None:
    """One slot entry: a field reference, or a mapping of a field plus per-slot decisions.

    ``"Sales[Amount]"`` and ``{field: "Sales[Amount]"}`` mean the same thing. The mapping is the
    only way to say more, so there is one way to write each thing.
    """
    if not isinstance(item, dict):
        ref = parse_field(item)
        if ref is None:
            problems.append(f"{at}: {item!r} is not a field reference "
                            "(use Table[Column], [Measure], or {field: …, aggregate: …, format: …})")
        return ref
    unknown = set(item) - set(_SLOT_KEYS)
    if unknown:
        problems.append(f"{at}: unknown keys {', '.join(sorted(map(str, unknown)))} "
                        f"(a slot mapping takes {', '.join(_SLOT_KEYS)})")
        return None
    ref = parse_field(item.get("field"))
    if ref is None:
        problems.append(f"{at}.field: {item.get('field')!r} is not a field reference "
                        "(use Table[Column] or [Measure])")
        return None
    aggregate = item.get("aggregate")
    if aggregate is not None:
        if not isinstance(aggregate, str) or aggregate not in AGGREGATIONS:
            problems.append(f"{at}.aggregate: {aggregate!r} isn't one of "
                            f"{', '.join(sorted(AGGREGATIONS))}")
            return None
        if ref.kind != "column":
            problems.append(f"{at}.aggregate: {ref} is a measure; an aggregation is Blueprint "
                            "summarising a column, so write the column, or drop aggregate")
            return None
    fmt = item.get("format")
    if fmt is not None and (not isinstance(fmt, str) or not fmt.strip()):
        problems.append(f"{at}.format: must be a Power BI format string, e.g. \"#,0.00\"")
        return None
    gradient = item.get("gradient")
    if gradient is not None:
        if isinstance(gradient, bool) or gradient not in (2, 3):
            problems.append(f"{at}.gradient: {gradient!r} must be 2 (lowest to highest) or 3 "
                            "(lowest, middle, highest): the number of colours")
            return None
        if aggregate is None:
            # Probe 44 saw a gradient on an aggregated column only; a plain column or a model
            # measure as the rule's input is another shape no probe has produced.
            problems.append(f"{at}.gradient: needs aggregate (probe 44 verified a gradient on an "
                            f"aggregated column), e.g. {{field: {ref}, aggregate: sum, gradient: {gradient}}}")
            return None
    return replace(ref, aggregate=aggregate, format=fmt.strip() if isinstance(fmt, str) else None,
                   gradient=gradient)


def load(path: Path, visual_dirs: tuple[Path, ...] = ()) -> PageSpec:
    try:
        data = yaml.safe_load(path.read_bytes())  # bytes: PyYAML detects UTF-8, BOM and UTF-16
    except (OSError, yaml.YAMLError) as exc:
        raise SpecError(str(path), [str(exc)]) from exc
    return parse(data, str(path), default_id=default_id(path), visual_dirs=visual_dirs)


def parse(data: Any, source: str = "<spec>", default_id: str = "spec",
          visual_dirs: tuple[Path, ...] = ()) -> PageSpec:
    problems: list[str] = []
    if not isinstance(data, dict):
        raise SpecError(source, ["top level must be a mapping with page, layout and visuals"])
    for key in sorted(set(data) - _SPEC_KEYS, key=str):  # YAML keys may be numbers or null
        problems.append(f"{key}: unknown key (expected: {', '.join(sorted(_SPEC_KEYS))})")

    page = data.get("page")
    if not isinstance(page, str) or not page.strip():
        problems.append("page: required, a non-empty page name")
    layout = data.get("layout")
    if isinstance(layout, str) and not layout.strip():  # a draft's (`bp new spec --from-page`)
        problems.append("layout: empty; choose one (`bp describe --section layouts` lists them)")
    elif layout is not None and not isinstance(layout, str):
        problems.append("layout: must be a layout name")
    spec_id = data.get("id", default_id)
    if not isinstance(spec_id, str) or not ID_RE.match(spec_id):
        problems.append(f"id: {spec_id!r} must be lowercase letters, digits and hyphens (max 40)")

    raw_visuals = data.get("visuals")
    visuals: list[VisualSpec] = []
    if not isinstance(raw_visuals, list) or not raw_visuals:
        problems.append("visuals: required, a non-empty list")
        raw_visuals = []
    known = contracts(visual_dirs)
    counts: dict[str, int] = {}
    seen_ids: dict[str, int] = {}
    for i, raw in enumerate(raw_visuals):
        v = _visual(i, raw, known, counts, problems, page if isinstance(page, str) else None)
        if v is None:
            continue
        if v.id in seen_ids:
            problems.append(f"visuals[{i}].id: {v.id!r} already used by visuals[{seen_ids[v.id]}]")
        seen_ids.setdefault(v.id, i)
        visuals.append(v)

    filters = _filters("filters", data.get("filters"), None, problems)
    tooltip = _tooltip(data.get("tooltip"), problems) if "tooltip" in data else None
    if tooltip:
        both = sorted({str(t) for t in tooltip} & {str(f.field) for f in filters})
        if both:
            problems.append(f"tooltip.fields: {', '.join(both)} is also a page filter; a tooltip "
                            "field filters the page already (no probe has put both on one column)")
    hidden = data.get("hidden", False)
    if not isinstance(hidden, bool):
        problems.append("hidden: must be true or false")
        hidden = False
    members: dict[str, list[int]] = {}
    for v in visuals:
        if v.group is not None:
            members.setdefault(v.group, []).append(v.index)
    for name, at in members.items():
        if len(at) < 2:
            problems.append(f"visuals[{at[0]}].group: group {name!r} has only this visual; a group "
                            "holds two or more (drop `group:` for a visual on its own)")

    if problems:
        raise SpecError(source, problems)
    return PageSpec(page.strip(), layout.strip() if layout else None, tuple(visuals), source, spec_id,
                    filters, tooltip, hidden)


def _tooltip(raw: Any, problems: list[str]) -> tuple[FieldRef, ...]:
    """``tooltip: {fields: [Table[Column], ...]}``: the tooltip page's own fields, the ones a
    chart's hover must match for Desktop to pick this page (probe 61 bound a column). ``tooltip:
    {}`` is a tooltip page with none."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        problems.append("tooltip: must be a mapping, e.g. {fields: [\"Sales[Country]\"]} (or {} for no fields)")
        return ()
    for key in sorted(set(raw) - {"fields"}, key=str):
        problems.append(f"tooltip.{key}: unknown key (expected: fields)")
    items = raw.get("fields") or []
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, list):
        problems.append("tooltip.fields: must be a list of columns")
        return ()
    out: list[FieldRef] = []
    for j, item in enumerate(items):
        ref = parse_field(item)
        if ref is None or ref.kind != "column":
            problems.append(f"tooltip.fields[{j}]: {item!r} must be a column, Table[Column] (probe "
                            "61 bound a column; a measure there is unprobed)")
        elif str(ref) in {str(r) for r in out}:
            problems.append(f"tooltip.fields[{j}]: {ref} is listed twice")
        else:
            out.append(ref)
    return tuple(out)


def _visual(i: int, raw: Any, known: dict[str, Contract], counts: dict[str, int],
            problems: list[str], page: str | None = None) -> VisualSpec | None:
    at = f"visuals[{i}]"
    if not isinstance(raw, dict):
        problems.append(f"{at}: must be a mapping with at least `type`")
        return None
    for key in sorted(set(raw) - _VISUAL_KEYS, key=str):  # YAML keys may be numbers or null
        problems.append(f"{at}.{key}: unknown key (expected: {', '.join(sorted(_VISUAL_KEYS))})")
    vtype = raw.get("type")
    if vtype is None:  # a skeleton's undecided visual (`bp new spec`)
        problems.append(f"{at}.type: empty; choose one of {', '.join(sorted(known))}")
        return None
    if not isinstance(vtype, str) or vtype not in known:
        problems.append(f"{at}.type: {vtype!r} is not a supported visual type "
                        f"(supported: {', '.join(sorted(known))})")
        return None
    counts[vtype] = counts.get(vtype, 0) + 1

    vid = raw.get("id", f"{vtype}-{counts[vtype]}")
    if not isinstance(vid, str) or not ID_RE.match(vid):
        problems.append(f"{at}.id: {vid!r} must be lowercase letters, digits and hyphens (max 40)")
        vid = f"{vtype}-{counts[vtype]}"
    title = raw.get("title")
    if title is not None and not isinstance(title, str):
        problems.append(f"{at}.title: must be text")
        title = None
    marker = raw.get("blueprint")
    if marker is not None and marker != "ignore":
        problems.append(f"{at}.blueprint: the only accepted value is `ignore`")
    ignore = marker == "ignore"
    region = raw.get("region")
    if region is not None and (not isinstance(region, str) or not _ROLE_RE.match(region)):
        problems.append(f"{at}.region: {region!r} must be a region role, e.g. main or kpi-row")
        region = None
    if vtype == "header" and "title" not in raw:
        title = page  # a header left without a title shows the page's name (a Blueprint default)
    elif vtype == "header" and not ignore and not title:
        problems.append(f"{at}.title: a header needs a title (it is the header's text); leave "
                        "`title` out to use the page name")

    slots = {} if ignore else _slots(at, raw.get("slots"), known[vtype], problems)
    options = {} if ignore else _options(at, raw.get("options"), known[vtype], problems)
    sort = None if ignore else _sort(at, raw.get("sort"), slots, problems)
    filters: tuple[FilterSpec, ...] = ()
    if not ignore and raw.get("filters") is not None:
        if not known[vtype].slots:
            problems.append(f"{at}.filters: a {vtype} binds no fields, so it takes no filters")
        else:
            filters = _filters(f"{at}.filters", raw.get("filters"), slots, problems)
    group = raw.get("group")
    if group is not None:
        if not isinstance(group, str) or not group.strip() or group != group.strip():
            problems.append(f"{at}.group: must be a group name (text, no spaces around it)")
            group = None
        elif ignore:
            problems.append(f"{at}.group: an ignored visual is never written, so it can't be in a group")
            group = None
    image, text, link = (None, None, None) if ignore else _element_keys(at, raw, known[vtype], problems)
    tooltip_page = raw.get("tooltip_page")
    if tooltip_page is not None:
        if not known[vtype].tooltip_page:
            problems.append(f"{at}.tooltip_page: a {vtype} can't show a tooltip page (no probe has "
                            "verified one on it)")
            tooltip_page = None
        elif not isinstance(tooltip_page, str) or not tooltip_page.strip():
            problems.append(f"{at}.tooltip_page: must be the name of a tooltip page")
            tooltip_page = None
        elif ignore:
            tooltip_page = None
    return VisualSpec(i, vtype, vid, title, slots, ignore, region, options, sort, filters, group,
                      image, text, link, tooltip_page)


def _element_keys(at: str, raw: dict, contract: Contract,
                  problems: list[str]) -> tuple[str | None, str | None, str | None]:
    """``image:``/``icon:``, ``text:`` and ``page:``, each only where the type's contract takes it."""
    part = contract.image
    for key in ("image", "icon"):
        if raw.get(key) is not None and (part is None or part.key != key):
            takes = f"; a {contract.type} takes {part.key}:" if part else ""
            problems.append(f"{at}.{key}: a {contract.type} has no {key}{takes}")
    image = raw.get(part.key) if part else None
    if image is not None and (not isinstance(image, str) or not IMAGE_NAME_RE.match(image)):
        problems.append(f"{at}.{part.key}: {image!r} must be an image's name in the guidelines' "
                        "images.search_path (its file name without .svg or .png)")
        image = None
    if part is not None and part.required and image is None and raw.get(part.key) is None:
        problems.append(f"{at}.{part.key}: a {contract.type} needs one: the name of an image in the "
                        "guidelines' images.search_path")
    text = raw.get("text")
    if text is not None:
        if contract.text is None:
            problems.append(f"{at}.text: a {contract.type} has no text"
                            + ("; a header's text is its title" if contract.type == "header" else ""))
            text = None
        elif not isinstance(text, str) or not text:
            problems.append(f"{at}.text: must be text")
            text = None
    link = raw.get("page")
    if link is not None:
        if not contract.link:
            problems.append(f"{at}.page: a {contract.type} can't link to a page (no probe has "
                            "verified a page link on one)")
            link = None
        elif not isinstance(link, str) or not link.strip():
            problems.append(f"{at}.page: must be the name of the page it goes to")
            link = None
    return image, text, link


_FILTER_KEYS = ("field", "aggregate", *FILTER_CONDITIONS)


def _filters(at: str, raw: Any, slots: dict[str, tuple[FieldRef, ...]] | None,
             problems: list[str]) -> tuple[FilterSpec, ...]:
    """A page's (``slots`` None) or a visual's ``filters:`` list. Each entry is a column, at most
    one condition, and on a visual optionally ``aggregate:``; one filter per field."""
    if raw is None:
        return ()
    if not isinstance(raw, list) or not raw:
        problems.append(f"{at}: must be a list of filters, e.g. - {{field: \"Sales[Country]\", in: [UK]}}")
        return ()
    out: list[FilterSpec] = []
    seen: dict[tuple, int] = {}
    for j, item in enumerate(raw):
        f = _filter(f"{at}[{j}]", item, slots, problems)
        if f is None:
            continue
        key = (f.field.table, f.field.name, f.field.aggregate)
        if key in seen:
            problems.append(f"{at}[{j}]: {f.field} is already filtered by {at}[{seen[key]}]; Desktop "
                            "keeps one filter card per field, and a filter takes one condition")
            continue
        seen[key] = j
        out.append(f)
    return tuple(out)


def _filter(at: str, item: Any, slots: dict[str, tuple[FieldRef, ...]] | None,
            problems: list[str]) -> FilterSpec | None:
    if not isinstance(item, dict):
        problems.append(f"{at}: must be a mapping with field and at most one condition "
                        f"({', '.join(FILTER_CONDITIONS)})")
        return None
    unknown = set(item) - set(_FILTER_KEYS)
    if unknown:
        problems.append(f"{at}: unknown keys {', '.join(sorted(map(str, unknown)))} "
                        f"(a filter takes {', '.join(_FILTER_KEYS)})")
        return None
    ref = parse_field(item.get("field"))
    if ref is None:
        problems.append(f"{at}.field: {item.get('field')!r} is not a column reference (use Table[Column])")
        return None
    if ref.kind != "column":
        # The survey of real reports found no filter on a measure, and no probe has made one.
        problems.append(f"{at}.field: {ref} is a measure; a filter takes a column (no Desktop probe "
                        "has verified a filter on a measure)")
        return None
    conditions = [c for c in FILTER_CONDITIONS if c in item]
    if len(conditions) > 1:
        problems.append(f"{at}: one condition per filter, not {' and '.join(conditions)} (no Desktop "
                        "probe has verified two conditions on one field)")
        return None
    condition = conditions[0] if conditions else None
    aggregate = item.get("aggregate")
    if aggregate is not None:
        if slots is None:
            problems.append(f"{at}.aggregate: a page filter filters rows; aggregate filters a "
                            "visual's summarised values, so it belongs in a visual's filters")
            return None
        if aggregate not in FILTER_AGGREGATES:
            problems.append(f"{at}.aggregate: {aggregate!r}: only {', '.join(FILTER_AGGREGATES)} "
                            "(probe 54 verified a filter on a sum)")
            return None
        if condition not in COMPARISONS:
            problems.append(f"{at}.aggregate: filters the visual's values, so it needs a comparison "
                            f"({', '.join(COMPARISONS)})")
            return None
        bound = [r for refs in slots.values() for r in refs]
        if not any(r.kind == "column" and r.table == ref.table and r.name == ref.name
                   and r.aggregate == aggregate for r in bound):
            problems.append(f"{at}: the visual doesn't show {aggregate} of {ref}; a filter on a "
                            "visual's values must be on one it binds (probe 54), or drop aggregate "
                            "to filter the rows")
            return None
        ref = replace(ref, aggregate=aggregate)
    if condition is None:
        return FilterSpec(ref)
    value = item[condition]
    if condition in ("in", "not_in"):
        values = value if isinstance(value, list) else None
        if not values:
            problems.append(f"{at}.{condition}: a list of one or more values, e.g. {condition}: [UK]")
            return None
    else:
        if isinstance(value, list):
            problems.append(f"{at}.{condition}: one value, not a list")
            return None
        values = [value]
    for v in values:
        if isinstance(v, bool):  # YAML 1.1 reads a bare yes/no/on/off as true/false
            problems.append(f"{at}.{condition}: {v!r} was read as true/false; quote the value "
                            "(e.g. \"NO\") to filter on that text")
            return None
        if not isinstance(v, (str, int)):
            problems.append(f"{at}.{condition}: {v!r} must be text or a whole number (no probe has "
                            "verified other values)")
            return None
    if len(set(values)) != len(values):
        problems.append(f"{at}.{condition}: a value is listed twice")
        return None
    return FilterSpec(ref, condition, tuple(values))


def _sort(at: str, raw: Any, slots: dict[str, tuple[FieldRef, ...]],
          problems: list[str]) -> SortSpec | None:
    """`sort: {by: <field>, direction: …}`. Desktop sorts on a field the visual binds, so `by`
    must be one of them — otherwise the sort would be silently ignored (probe 31)."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        problems.append(f"{at}.sort: must be a mapping with by and direction")
        return None
    unknown = set(raw) - {"by", "direction"}
    if unknown:
        problems.append(f"{at}.sort: unknown keys {', '.join(sorted(map(str, unknown)))} "
                        "(a sort takes by, direction)")
        return None
    by = parse_slot(raw["by"], f"{at}.sort.by", problems) if "by" in raw else None
    if by is None:
        if "by" not in raw:
            problems.append(f"{at}.sort.by: a sort needs a field to sort by")
        return None
    if by.format is not None:
        problems.append(f"{at}.sort.by: format has no meaning in a sort; drop it")
        return None
    direction = raw.get("direction")
    if not isinstance(direction, str) or direction not in DIRECTIONS:
        problems.append(f"{at}.sort.direction: {direction!r} isn't one of "
                        f"{', '.join(sorted(DIRECTIONS))}")
        return None
    bound = [ref for refs in slots.values() for ref in refs]
    same = [ref for ref in bound if ref.kind == by.kind and ref.name == by.name
            and (by.table is None or ref.table == by.table)]
    exact = [ref for ref in same if ref.aggregate == by.aggregate]
    if not exact and by.aggregate is None and len({ref.aggregate for ref in same}) == 1:
        # `by: "T[Col]"` where the visual shows only an aggregate of that column: Desktop sorts on
        # the aggregation (probe 41), so the sort follows what the visual draws.
        exact = same[:1]
    if not exact:
        names = ", ".join(str(ref) for ref in bound) or "nothing"
        problems.append(f"{at}.sort.by: {by} isn't bound by this visual (it binds {names}); "
                        "Desktop sorts on a field the visual shows")
        return None
    by = replace(by, aggregate=exact[0].aggregate)
    return SortSpec(by, direction)


def _options(at: str, raw: Any, contract: Contract, problems: list[str]) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{at}.options: must be a mapping of option name -> value")
        return {}
    out = {}
    for name, value in raw.items():
        if isinstance(value, bool):  # YAML 1.1 reads an unquoted on/off as true/false
            value = "on" if value else "off"
        option = contract.options.get(name)
        if option is None:
            allowed = ", ".join(contract.options) or "none"
            problems.append(f"{at}.options.{name}: {contract.type} has no option {name!r} (options: {allowed})")
        elif value not in option.values:
            problems.append(f"{at}.options.{name}: {value!r} isn't one of {', '.join(option.values)}")
        else:
            out[name] = value
    return out


def _slots(at: str, raw: Any, contract: Contract, problems: list[str]) -> dict[str, tuple[FieldRef, ...]]:
    raw = raw if raw is not None else {}
    if not isinstance(raw, dict):
        problems.append(f"{at}.slots: must be a mapping of slot name -> field reference(s)")
        return {}
    out: dict[str, tuple[FieldRef, ...]] = {}
    for name, value in raw.items():
        slot = contract.slots.get(name)
        where = f"{at}.slots.{name}"
        if slot is None:
            allowed = ", ".join(contract.slots) or "none"
            problems.append(f"{where}: {contract.type} has no slot {name!r} (slots: {allowed})")
            continue
        if value is None:  # a skeleton's unfilled slot (`bp new spec`)
            problems.append(f"{where}: empty; fill in a {' or '.join(slot.accepts)} "
                            "(Table[Column] or [Measure])"
                            + ("" if slot.required else ", or remove the slot"))
            continue
        values = value if isinstance(value, list) else [value]
        if isinstance(value, list) and not slot.ordered:
            problems.append(f"{where}: takes a single field, not a list")
            continue
        if not values:
            problems.append(f"{where}: empty list")
            continue
        refs = []
        for j, item in enumerate(values):
            item_at = f"{where}[{j}]" if isinstance(value, list) else where
            ref = parse_slot(item, item_at, problems)
            if ref is None:
                continue
            # An aggregated column is a summarised value, so it belongs where a measure does
            # (probe 29 put one in a table's Values well beside measures), not where a plain
            # column does: a drill-down category of "Sum of Amount" isn't a thing.
            if ref.gradient and not slot.gradient:
                problems.append(f"{item_at}: {contract.type}'s {name} takes no gradient "
                                "(no Desktop probe has verified one there)")
            elif ref.aggregate and "measure" not in slot.accepts:
                problems.append(f"{item_at}: {name} takes {' or '.join(slot.accepts)}, so it can't "
                                f"take an aggregation ({ref})")
            elif ref.aggregate:
                refs.append(ref)
            elif ref.kind not in slot.accepts:
                hint = ""
                if ref.kind == "column" and slot.accepts == ("measure",):
                    hint = f"; if {ref.name!r} is a measure, write it as [{ref.name}]"
                problems.append(f"{item_at}: {ref} is a {ref.kind}, but {name} accepts "
                                f"{' or '.join(slot.accepts)}{hint}")
            else:
                refs.append(ref)
        if len(refs) == len(values):
            out[name] = tuple(refs)
    for name, slot in contract.slots.items():
        if slot.required and name not in raw:
            problems.append(f"{at}.slots.{name}: required by {contract.type}")
        if len(out.get(name, ())) > 1:
            for other in slot.list_excludes:
                if other in raw:
                    problems.append(f"{at}.slots.{name}: takes one field when {other} is set "
                                    f"(Desktop doesn't draw a {name} list together with a {other} on "
                                    f"{contract.type})")
    return out
