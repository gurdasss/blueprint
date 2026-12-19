"""Build new PBIR documents (page.json, visual.json) from model-level inputs.

Each shape is the minimal subset of what Desktop wrote when the same object was created by hand
in probe 04 (schema.md "Creating pages and visuals"), with keys in Desktop's order. What
Desktop adds on its own (``sortDefinition``, ``filterConfig`` filters,
``drillFilterOtherVisuals``) is left out. Probe 05 confirmed Desktop accepts these minimal
documents as written and doesn't add those keys on save.

Documents declare the newest *vendored* schema version for their kind, so they validate
exactly, and the writer refuses to create anything that doesn't.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from blueprint.model import AGGREGATE_VERBS, Rect, shown_name
from blueprint.pbir import schemas
from blueprint.pbir.filters import mark as filters_mark
from blueprint.pbir.reader import (
    BINDINGS_ANNOTATION,
    GROUP_ANNOTATION,
    GUIDELINES_ANNOTATION,
    LAYOUT_ANNOTATION,
    PAGE_ANNOTATION,
    REGION_ANNOTATION,
    SPEC_ANNOTATION,
    VISUAL_ANNOTATION,
)

if TYPE_CHECKING:
    from blueprint.slots import Contract

_KIND = "item/report/definition"


def schema_url(kind: str) -> str:
    """URL of the newest vendored version of ``kind`` (e.g. "visualContainer")."""
    versions = schemas.vendored_versions(f"{_KIND}/{kind}")
    if not versions:
        raise LookupError(f"no vendored schema for {kind}")
    return schemas.SchemaRef(f"{_KIND}/{kind}", versions[-1]).url


# An implicit aggregate of a column, exactly as Desktop wrote each one on a fresh field
# (probe 29): function label -> (Function code, queryRef function, nativeQueryRef verb). The codes
# don't follow the menu order, and Desktop's own "Count" is 5 while "Count (Distinct)" is 2.
# The labels are reader.AGGREGATE_FUNCTIONS', so a re-read round-trips.
AGGREGATIONS: dict[str, tuple[int, str, str]] = {
    "Sum": (0, "Sum", AGGREGATE_VERBS["Sum"]),
    "Average": (1, "Avg", AGGREGATE_VERBS["Average"]),
    "DistinctCount": (2, "Count", AGGREGATE_VERBS["DistinctCount"]),
    "Min": (3, "Min", AGGREGATE_VERBS["Min"]),
    "Max": (4, "Max", AGGREGATE_VERBS["Max"]),
    "Count": (5, "CountNonNull", AGGREGATE_VERBS["Count"]),
}
# On a text column Desktop names some functions differently: the Min of `Region` it picked for a
# text column in a Tooltips well is `First Region` (probe 61, same code and queryRef).
TEXT_VERBS = {"Min": "First"}


@dataclass(frozen=True)
class Binding:
    kind: str  # "measure" | "column" | "hierarchy_level" | "aggregation"
    table: str
    name: str  # the measure, column or hierarchy
    level: str | None = None  # hierarchy_level only
    function: str | None = None  # aggregation only, a key of AGGREGATIONS (probe 29)
    format: str | None = None  # format string scoped to the visual (probe 29)
    # Colour-scale stops, lowest first (2: min, max; 3: min, mid, max), already resolved from the
    # guidelines' palette. A column's background formatting, not part of its identity (probe 44).
    gradient: tuple[str, ...] | None = None
    text: bool = False  # aggregation only: the column is text (TMDL dataType string), TEXT_VERBS

    @property
    def shown_name(self) -> str:
        return shown_name(self.name, self.level, self.function)

    def field(self) -> dict:
        source = {"SourceRef": {"Entity": self.table}}
        if self.kind == "hierarchy_level":
            # probe 16: a level of a hierarchy built in the model
            return {"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression": source, "Hierarchy": self.name}},
                                       "Level": self.level}}
        column = {"Column": {"Expression": source, "Property": self.name}}
        if self.kind == "aggregation":
            # probe 10 shape, every code from probe 29
            return {"Aggregation": {"Expression": column, "Function": AGGREGATIONS[self.function][0]}}
        key = "Measure" if self.kind == "measure" else "Column"
        return {key: {"Expression": source, "Property": self.name}}

    def projection(self, active: bool | None = None) -> dict:
        if self.kind == "hierarchy_level":
            refs = {"queryRef": f"{self.table}.{self.name}.{self.level}",
                    "nativeQueryRef": f"{self.name} {self.level}"}
        elif self.kind == "aggregation":
            _, func, verb = AGGREGATIONS[self.function]
            if self.text:
                verb = TEXT_VERBS.get(self.function, verb)
            refs = {"queryRef": f"{func}({self.table}.{self.name})",
                    "nativeQueryRef": f"{verb} {self.name}"}
        else:
            refs = {"queryRef": f"{self.table}.{self.name}", "nativeQueryRef": self.name}
        p: dict[str, Any] = {"field": self.field(), **refs}
        if self.format:
            p["format"] = self.format  # probe 29: beside the refs, inside the projection
        if active is not None:
            p["active"] = active
        return p


GRADIENT_STOPS = {2: ("min", "max"), 3: ("min", "mid", "max")}


def gradient_entry(binding: Binding) -> dict:
    """One ``visual.objects.values`` entry colouring a column's background by value, as Desktop
    saved a conditional-format gradient (probe 44): ``backColor`` a ``FillRule`` over the field,
    its colours hex literals (the theme's divergent colours are only the defaults of a *new* rule),
    ``nullColoringStrategy`` ``asZero``, and a selector naming the projection's ``queryRef``."""
    stops = binding.gradient or ()
    names = GRADIENT_STOPS[len(stops)]
    rule = {name: {"color": {"Literal": {"Value": _quote(colour)}}} for name, colour in zip(names, stops, strict=True)}
    rule["nullColoringStrategy"] = {"strategy": {"Literal": {"Value": "'asZero'"}}}
    return {
        "properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
            "Input": binding.field(),
            "FillRule": {f"linearGradient{len(stops)}": rule}}}}}}},
        "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}],
                     "metadata": binding.projection()["queryRef"]},
    }


def _gradient_ref(entry: Any) -> str | None:
    """The ``queryRef`` a ``values`` entry's gradient is for, or None if it isn't a gradient."""
    try:
        if "FillRule" not in entry["properties"]["backColor"]["solid"]["color"]["expr"]:
            return None
        return entry["selector"]["metadata"]
    except (KeyError, TypeError):
        return None


def _gradient_bindings(bindings: dict[str, list[Binding]]) -> list[Binding]:
    return [b for _, fields in sorted(bindings.items()) for b in fields if b.gradient]


def with_gradients(visual_doc: dict, bindings: dict[str, list[Binding]]) -> tuple[dict, list[str]]:
    """``visual_doc`` with a gradient entry in ``objects.values`` for each bound field that asks
    for one, replacing the entry for the same field if its colours differ, and every other
    ``values`` entry (the user's font or colour choices) left as it is. Returns the document and
    the ``queryRef`` of each gradient written or changed. A field the spec gives no gradient keeps
    whatever gradient it has: that is Desktop's (or the user's) to change."""
    wanted = _gradient_bindings(bindings)
    body = dict(visual_doc.get("visual") or {})
    objects = dict(body.get("objects") or {})
    entries = list(objects.get("values") or [])
    changed: list[str] = []
    for b in wanted:
        entry, ref = gradient_entry(b), b.projection()["queryRef"]
        at = next((i for i, e in enumerate(entries) if _gradient_ref(e) == ref), None)
        if at is None:
            entries.append(entry)
        elif entries[at] != entry:
            entries[at] = entry
        else:
            continue
        changed.append(ref)
    if not changed:
        return visual_doc, []
    objects["values"] = entries
    body["objects"] = objects
    return {**visual_doc, "visual": body}, changed


def _projections(role: str, fields: list[Binding], active_roles: frozenset[str],
                 all_level_roles: frozenset[str] = frozenset()) -> list[dict]:
    """Projections for one role. In an active role every column is "active": true, as in Desktop's
    own drill-down (fixture 02), and a hierarchy's levels are active only on its first level, as
    Desktop created them (probe 16, and its own matrix in probe 39; the rest is drill view state)
    — unless the role is in ``all_level_roles``, where every level is active, as Desktop wrote a
    hierarchy in a slicer's Field (probe 39).

    Both sets come from the visual's contract (``slots.Contract.active_roles`` and
    ``all_level_roles``), because which well carries the flag, and how many levels it marks, is a
    fact about one visual type: Category on every chart, the slicer's Values, the matrix's Rows
    and Columns, and nothing on a table or KPI."""
    out, seen = [], set()
    marked = role in active_roles
    every_level = role in all_level_roles
    for b in fields:
        active = None
        if marked and b.kind == "column":
            active = True
        elif marked and b.kind == "hierarchy_level":
            active = every_level or (b.table, b.name) not in seen
            seen.add((b.table, b.name))
        out.append(b.projection(active))
    return out


def _literal(value: str) -> dict:
    return {"expr": {"Literal": {"Value": value}}}


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def page_annotations(spec_page: str, layout: str, guidelines: str, spec: str) -> list[dict]:
    return [{"name": PAGE_ANNOTATION, "value": spec_page},
            {"name": SPEC_ANNOTATION, "value": spec},
            {"name": LAYOUT_ANNOTATION, "value": layout},
            {"name": GUIDELINES_ANNOTATION, "value": guidelines}]


def visual_annotations(spec_id: str, region: str) -> list[dict]:
    return [{"name": VISUAL_ANNOTATION, "value": spec_id}, {"name": REGION_ANNOTATION, "value": region}]


def bindings_fingerprint(bound: dict[str, list[tuple]]) -> str:
    """A short, stable digest of role -> (kind, table, name, level) per field, in field order.
    Drill state (``active``) and Desktop's extras don't enter it, only what is bound where."""
    canonical = json.dumps([[role, [list(f) for f in fields]] for role, fields in sorted(bound.items())],
                           ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def bindings_annotation(mark: str) -> list[dict]:
    return [{"name": BINDINGS_ANNOTATION, "value": mark}]


def with_annotations(doc: dict, wanted: list[dict]) -> dict:
    """``doc`` with Blueprint's annotations set to ``wanted``; any other annotations are kept."""
    names = {a["name"] for a in wanted}
    others = [a for a in doc.get("annotations", []) if not (isinstance(a, dict) and a.get("name") in names)]
    return {**doc, "annotations": [*others, *wanted]}


def page(name: str, display_name: str, width: int, height: int, spec_page: str, layout: str,
         guidelines: str, spec: str) -> dict:
    return {
        "$schema": schema_url("page"),
        "name": name,
        "displayName": display_name,
        "displayOption": "FitToPage",
        "height": height,
        "width": width,
        "annotations": page_annotations(spec_page, layout, guidelines, spec),
    }


def text_style(font: str | None, size: float | None, bold: bool | None = None) -> dict:
    """A textbox run's ``textStyle`` (probe 03: ``{"fontFamily": "Arial", "fontSize": "20pt",
    "fontWeight": "bold"}``). Desktop drops ``"normal"`` weights, so not-bold writes nothing."""
    style: dict = {}
    if font:
        style["fontFamily"] = font
    if size is not None:
        style["fontSize"] = f"{int(size) if float(size).is_integer() else size}pt"
    if bold:
        style["fontWeight"] = "bold"
    return style


def textbox_objects(text: str, style: dict | None = None) -> dict:
    run: dict = {"value": text}
    if style:
        run["textStyle"] = style
    return {"general": [{"properties": {"paragraphs": [{"textRuns": [run]}]}}]}


STYLE_KEYS = ("fontFamily", "fontSize", "fontWeight")


def with_textbox(visual_doc: dict, text: str, style: dict) -> dict | None:
    """``visual_doc`` with its single text run set to ``text`` and the style keys Blueprint owns
    (font, size, weight) set to ``style``. Other style keys, like colour, are kept. Returns None if
    the textbox no longer has exactly one paragraph with one run (edited by hand: leave it)."""
    body = visual_doc.get("visual") or {}
    try:
        general = body["objects"]["general"]
        paragraphs = general[0]["properties"]["paragraphs"]
        [para] = paragraphs
        [run] = para["textRuns"]
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    kept = {k: v for k, v in (run.get("textStyle") or {}).items() if k not in STYLE_KEYS}
    new_style = {**kept, **style}
    new_run = {k: v for k, v in run.items() if k != "textStyle"}
    new_run["value"] = text
    if new_style:
        new_run["textStyle"] = new_style
    new_para = {**para, "textRuns": [new_run]}
    props = {**general[0]["properties"], "paragraphs": [new_para]}
    new_general = [{**general[0], "properties": props}, *general[1:]]
    return {**visual_doc, "visual": {**body, "objects": {**body["objects"], "general": new_general}}}


def title_objects(title: str) -> dict:
    return {"title": [{"properties": {"show": _literal("true"), "text": _literal(_quote(title))}}]}


def sort_definition(field: Binding, direction: str) -> dict:
    """``query.sortDefinition`` for a sort the spec asked for.

    Probe 31: a sort the user chose carries no ``isDefaultSort``; that flag marks only the sort
    Desktop adds by itself, and it doesn't come back when the sort is set to what Desktop would
    have chosen. A sort Blueprint writes is an explicit one, so the flag stays off."""
    return {"sort": [{"field": field.field(), "direction": direction}]}


def visual(name: str, visual_type: str, rect: Rect, z: int, tab_order: int, spec_id: str,
           region: str, *,
           bindings: dict[str, list[Binding]] | None = None, title: str | None = None,
           text: str | None = None, text_style: dict | None = None,
           options: list[tuple[str, str, str]] | None = None, bindings_mark: str | None = None,
           sort: tuple[Binding, str] | None = None,
           active_roles: frozenset[str] = frozenset(),
           all_level_roles: frozenset[str] = frozenset()) -> dict:
    """A visual container. ``bindings``: query role -> ordered fields. ``text``: textbox content.
    ``options``: (object, property, literal) formatting choices from the contract.
    ``active_roles``/``all_level_roles``: the contract's, see ``_projections``."""
    body: dict[str, Any] = {"visualType": visual_type}
    if bindings:
        # Desktop writes roles in alphabetical order (probe 10: Goal, Indicator, TrendLine).
        body["query"] = {"queryState": {role: {"projections": _projections(role, fields, active_roles,
                                                                            all_level_roles)}
                                        for role, fields in sorted(bindings.items())}}
        if sort is not None:
            body["query"]["sortDefinition"] = sort_definition(*sort)
    if text is not None:
        body["objects"] = textbox_objects(text, text_style)
    if options:
        objects = body.setdefault("objects", {})
        for obj, prop, literal in options:
            entry = (objects.setdefault(obj, [{"properties": {}}]))[0]
            entry.setdefault("properties", {})[prop] = _literal(literal)
    if bindings:
        gradients = [gradient_entry(b) for b in _gradient_bindings(bindings)]
        if gradients:
            body.setdefault("objects", {})["values"] = gradients
    if title is not None:
        body["visualContainerObjects"] = title_objects(title)
    return {
        "$schema": schema_url("visualContainer"),
        "name": name,
        "position": {"x": rect.x, "y": rect.y, "z": z, "height": rect.height, "width": rect.width,
                     "tabOrder": tab_order},
        "visual": body,
        "annotations": visual_annotations(spec_id, region)
        + (bindings_annotation(bindings_mark) if bindings_mark else []),
    }


def with_bindings(visual_doc: dict, bindings: dict[str, list[Binding]],
                  active_roles: frozenset[str] = frozenset(),
                  all_level_roles: frozenset[str] = frozenset()) -> dict:
    """``visual_doc`` with its query replaced by what a new visual with these bindings gets, and
    the state Desktop keeps about the old fields cleared, so the visual is as Blueprint would
    create it apart from what the user formatted:

    - ``query.queryState``: rendered as for a new visual (the verified shapes);
    - ``query.sortDefinition``: kept only if every field it sorts on is still bound;
    - ``filterConfig`` filters Desktop adds on its own (no ``filter`` condition, no ``howCreated``,
      probe 21) on fields no longer bound: dropped (Desktop adds them again on save); filters with
      a condition or made by the user, and Blueprint's own (``blueprint.filters``), are kept;
    - ``expansionStates`` (a slicer's expanded nodes, probe 20) naming a field no longer bound:
      dropped.

    A new Blueprint visual has none of the dropped parts, and Desktop takes it (probes 05-24)."""
    body = dict(visual_doc.get("visual") or {})
    state = {role: {"projections": _projections(role, fields, active_roles, all_level_roles)}
             for role, fields in sorted(bindings.items())}
    bound = [p["field"] for entry in state.values() for p in entry["projections"]]
    refs = {p["queryRef"] for entry in state.values() for p in entry["projections"]}
    query: dict[str, Any] = {"queryState": state}
    sort = (body.get("query") or {}).get("sortDefinition")
    if isinstance(sort, dict) and all(s.get("field") in bound for s in sort.get("sort") or [] if isinstance(s, dict)):
        query["sortDefinition"] = sort
    body["query"] = query
    if "expansionStates" in body:
        kept = [e for e in body["expansionStates"] if isinstance(e, dict) and all(
            ref in refs for lv in e.get("levels") or [] for ref in (lv.get("queryRefs") or []))]
        if kept:
            body["expansionStates"] = kept
        else:
            del body["expansionStates"]
    values = (body.get("objects") or {}).get("values")
    if isinstance(values, list):
        # a gradient on a field that is no longer bound would name a projection that is gone
        kept = [e for e in values if _gradient_ref(e) is None or _gradient_ref(e) in refs]
        if len(kept) != len(values):
            objects = dict(body["objects"])
            if kept:
                objects["values"] = kept
            else:
                del objects["values"]
            body["objects"] = objects
    out = {**visual_doc, "visual": body}
    config = visual_doc.get("filterConfig")
    if isinstance(config, dict) and isinstance(config.get("filters"), list):
        # Blueprint's own filters are the spec's to keep or drop (pbir/filters.py), whatever
        # Desktop did to their howCreated (probe 55)
        recorded = filters_mark(visual_doc)
        ours = set(recorded or {})
        filters = [f for f in config["filters"] if not (
            isinstance(f, dict) and "filter" not in f and "howCreated" not in f and f.get("field") not in bound
            and f.get("name") not in ours)]
        if filters:
            out["filterConfig"] = {**config, "filters": filters}
        else:
            out = {k: v for k, v in out.items() if k != "filterConfig"}
    return out


def with_sort(visual_doc: dict, sort: tuple[Binding, str] | None) -> dict:
    """``visual_doc`` with the spec's sort written into ``visual.query.sortDefinition``.

    ``None`` leaves whatever is there: a spec that says nothing about sorting leaves Desktop's
    own default sort, or the user's, alone."""
    if sort is None:
        return visual_doc
    body = dict(visual_doc.get("visual") or {})
    query = dict(body.get("query") or {})
    query["sortDefinition"] = sort_definition(*sort)
    body["query"] = query
    return {**visual_doc, "visual": body}


def current_sort(visual_doc: dict) -> dict | None:
    """The visual's ``sortDefinition``, or None."""
    sort = ((visual_doc.get("visual") or {}).get("query") or {}).get("sortDefinition")
    return sort if isinstance(sort, dict) else None


def with_option(visual_doc: dict, obj: str, prop: str, literal: str,
                clear: Iterable[str] = ()) -> dict:
    """``visual_doc`` with ``visual.objects.<obj>[0].properties.<prop>`` set to ``literal``,
    leaving every other formatting property as it is, except the ``clear`` ones (the option's
    other values' properties), which are removed."""
    body = dict(visual_doc.get("visual") or {})
    objects = dict(body.get("objects") or {})
    entries = list(objects.get(obj) or [{}])
    first = dict(entries[0] or {})
    props = dict(first.get("properties") or {})
    for other in clear:
        props.pop(other, None)
    props[prop] = _literal(literal)
    entries[0] = {**first, "properties": props}
    objects[obj] = entries
    body["objects"] = objects
    return {**visual_doc, "visual": body}


def option_literal(visual_doc: dict, obj: str, prop: str) -> str | None:
    """The literal at ``visual.objects.<obj>[0].properties.<prop>``, or None."""
    try:
        return visual_doc["visual"]["objects"][obj][0]["properties"][prop]["expr"]["Literal"]["Value"]
    except (KeyError, IndexError, TypeError):
        return None


def options_in_force(visual_doc: dict, contract: Contract) -> dict[str, set[str]]:
    """Option -> the contract's values the visual's formatting holds. More than one where Desktop
    keeps both: a legend given a position, then hidden, is `top` and `off`."""
    return {name: {value for value, literal in o.values.items()
                   if option_literal(visual_doc, o.object, o.prop(value)) == literal}
            for name, o in contract.options.items()}


def with_title(visual_doc: dict, title: str) -> dict:
    """``visual_doc`` with its title text set (and shown), leaving other title formatting alone."""
    body = dict(visual_doc.get("visual") or {})
    vco = dict(body.get("visualContainerObjects") or {})
    entries = list(vco.get("title") or [{}])
    props = dict((entries[0] or {}).get("properties") or {})
    props["show"] = _literal("true")
    props["text"] = _literal(_quote(title))
    entries[0] = {**(entries[0] or {}), "properties": props}
    vco["title"] = entries
    body["visualContainerObjects"] = vco
    return {**visual_doc, "visual": body}


def group(name: str, display_name: str, rect: Rect, z: int, tab_order: int) -> dict:
    """A group container, in the shape Desktop wrote in probe 57: a position (the box around its
    children, in the coordinates of what holds it), ``visualGroup`` and no ``visual``. Its
    children name it in ``parentGroupName`` (:func:`with_parent`) and are placed relative to
    its top-left corner. ``blueprint.group`` records the spec's name for it."""
    return {
        "$schema": schema_url("visualContainer"),
        "name": name,
        "position": {"x": rect.x, "y": rect.y, "z": z, "height": rect.height, "width": rect.width,
                     "tabOrder": tab_order},
        "visualGroup": {"displayName": display_name, "groupMode": "ScaleMode"},
        "annotations": [{"name": GROUP_ANNOTATION, "value": display_name}],
    }


def with_parent(doc: dict, group_name: str | None) -> dict:
    """``doc`` in the group ``group_name`` (None: in none). ``parentGroupName`` goes where
    Desktop put it (probe 57): after ``visual``, before ``filterConfig`` and ``annotations``."""
    out: dict = {}
    for key, value in doc.items():
        if key == "parentGroupName":
            continue
        out[key] = value
        if key == "visual" and group_name is not None:
            out["parentGroupName"] = group_name
    if group_name is not None and "parentGroupName" not in out:  # no `visual`: after position
        items = list(out.items())
        at = next((i + 1 for i, (k, _) in enumerate(items) if k == "position"), len(items))
        out = dict([*items[:at], ("parentGroupName", group_name), *items[at:]])
    return out


# ── Elements: images, buttons and shapes (probe 59) ────────────────────────────────────────────
# Where each part goes is the type's contract's (slots.Entry/ImagePart/TextPart); these write the
# shapes probe 59 recorded, whatever the type.

# A part Blueprint owns: (container, object, selector id or None, properties) where container is
# "objects" or "visualContainerObjects".
Part = tuple[str, str, "str | None", dict]
_BODY_ORDER = ("visualType", "query", "objects", "visualContainerObjects")


def image_ref(file_name: str, stored_name: str, package: str) -> dict:
    """``{image: {name, url, scaling}}``: an image stored in ``package`` (probe 59)."""
    return {"image": {
        "name": _literal(_quote(file_name)),
        "url": {"expr": {"ResourcePackageItem": {"PackageName": package, "PackageType": 1,
                                                  "ItemName": stored_name}}},
        "scaling": _literal("'Normal'"),
    }}


def element_parts(contract: Any, image: dict | None, text: str | None, page: str | None) -> list[Part]:
    """What a spec's ``image:``/``icon:``, ``text:`` and ``page:`` write, in the order Desktop
    wrote them. ``image`` is an :func:`image_ref`; ``page`` the target page's folder name."""
    out: list[Part] = []
    if image is not None and contract.image is not None:
        part = contract.image
        out.append(("objects", part.object, part.selector,
                    {**{k: _literal(v) for k, v in part.with_.items()}, part.property: image}))
    if text is not None and contract.text is not None:
        out.append(("objects", contract.text.object, None, {"show": _literal("true")}))
        out.append(("objects", contract.text.object, contract.text.selector, {"text": _literal(_quote(text))}))
    if page is not None:
        out.append(("visualContainerObjects", "visualLink", None,
                    {"show": _literal("true"), "type": _literal("'PageNavigation'"),
                     "navigationSection": _literal(_quote(page))}))
    return out


def _ordered(body: dict) -> dict:
    head = {k: body[k] for k in _BODY_ORDER if k in body}
    return {**head, **{k: v for k, v in body.items() if k not in head}}


def _matches(entry: Any, selector: str | None) -> bool:
    if not isinstance(entry, dict):
        return False
    return entry.get("selector") == {"id": selector} if selector else "selector" not in entry


def with_parts(visual_doc: dict, parts: list[Part]) -> tuple[dict, bool]:
    """``visual_doc`` with each part's properties set in its entry (the one with its selector,
    appended if there is none), every other property and entry left as it is; and whether
    anything changed."""
    body = dict(visual_doc.get("visual") or {})
    changed = False
    for container, obj, selector, props in parts:
        objects = dict(body.get(container) or {})
        entries = list(objects.get(obj) or [])
        at = next((i for i, e in enumerate(entries) if _matches(e, selector)), None)
        if at is None:
            entries.append({"properties": dict(props), **({"selector": {"id": selector}} if selector else {})})
            changed = True
        else:
            have = dict(entries[at].get("properties") or {})
            if any(have.get(k) != v for k, v in props.items()):
                entries[at] = {**entries[at], "properties": {**have, **props}}
                changed = True
        objects[obj] = entries
        body[container] = objects
    return {**visual_doc, "visual": _ordered(body)}, changed


def element(visual_doc: dict, contract: Any, parts: list[Part]) -> dict:
    """A fresh visual of an element type: the contract's own entries, the spec's parts, its
    ``visual`` flags last in ``visual`` and ``howCreated`` last in the container (probe 59)."""
    fixed: list[Part] = [("objects", e.object, e.selector, {k: _literal(v) for k, v in e.properties.items()})
                         for e in contract.objects]
    doc, _ = with_parts(visual_doc, [*fixed, *parts])
    body = {k: v for k, v in doc["visual"].items() if k not in contract.visual_flags}
    doc = {**doc, "visual": {**body, **contract.visual_flags}}
    if contract.how_created is not None:
        doc = {**{k: v for k, v in doc.items() if k != "howCreated"}, "howCreated": contract.how_created}
    return doc
