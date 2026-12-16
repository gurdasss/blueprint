"""A page spec drafted from a page already in the report (``bp new spec --from-page``).

Only what a spec can say **exactly** is carried over, in spec terms: each visual's type (by its
contract), title, fields by slot (aggregates, format strings and whole hierarchies included),
options whose literal matches a contract value, its own sort, and the filters a spec can express
(``spec.FILTER_CONDITIONS``), on the visuals and on the page. Nothing is inferred: the layout is
left for the writer to choose (a hand-built page's free positions are not a layout, and picking
one for it would be a judgement call), and every visual's original position is kept as a note
beside it. Everything else is listed as not carried over, never dropped silently: a visual type
no contract describes, a text box (Blueprint doesn't guess which one is the title), a field in
a well the contract has no slot for, a filter or sort a spec can't express.

``bp apply`` of the draft builds a **new page**: the page it came from is a hand-built page,
which Blueprint never takes over (v0.15.0 removed adoption: Blueprint can't tell its own work
from an edit there), so the two sit side by side and the user removes the old one.

This module reads PBIR shapes (filter conditions, sort definitions, option literals), which is
why it lives in ``pbir/``; ``scaffold.draft_text`` writes the YAML.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from blueprint import spec
from blueprint.model import Field, Page, Visual
from blueprint.pbir import render, tooltips
from blueprint.pbir.filters import COMPARISON_KIND
from blueprint.pbir.semantic import ModelError, SemanticModel
from blueprint.slots import Contract

_UNQUOTED_TABLE = re.compile(r"^[A-Za-z_][\w ]*$")
_COMPARISON = {code: name for name, code in COMPARISON_KIND.items()}
_AGGREGATE_BY_CODE = {code: label for label, (code, _, _) in render.AGGREGATIONS.items()}
_SPEC_AGGREGATE = {label: name for name, label in spec.AGGREGATIONS.items()}


@dataclass
class DraftVisual:
    type: str
    where: str  # the original position, for the writer choosing a layout
    title: str | None = None
    slots: dict[str, Any] = field(default_factory=dict)  # slot -> spec value, or None (to fill)
    options: dict[str, str] = field(default_factory=dict)
    sort: dict[str, Any] | None = None
    filters: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what wasn't carried over from it
    tooltip_page: str | None = None  # the tooltip page it shows on hover, by display name


@dataclass
class Draft:
    page: Page
    visuals: list[DraftVisual]
    filters: list[dict[str, Any]]
    left_out: list[str]  # visuals not carried over at all
    notes: list[str]  # page filters not carried over
    tooltip: list[str] | None = None  # a tooltip page's own fields (spec syntax); None: a report page
    hidden: bool = False


def table_ref(table: str, column: str) -> str:
    """``Table[Column]`` in spec syntax, quoting a table name the short form can't hold."""
    t = table if _UNQUOTED_TABLE.match(table) else "'" + table.replace("'", "''") + "'"
    return f"{t}[{column}]"


def _where(v: Visual) -> str:
    if v.parent_group:
        return f"in group {v.parent_group} (position relative to it)"
    if not v.positioned:
        return "no position"
    r = v.rect
    return f"at {r.x:g},{r.y:g} {r.width:g}x{r.height:g}"


def draft(page: Page, known: dict[str, Contract], model: SemanticModel,
          pages: dict[str, str] | None = None) -> Draft:
    """``page`` as a spec, as far as a spec can say it exactly. Visuals in reading order.
    ``pages``: folder -> display name, to name the tooltip page a visual shows."""
    by_visual_type = {c.visual_type: c for c in known.values()}
    visuals, left_out = [], []
    for v in sorted(page.visuals, key=lambda v: (v.rect.y, v.rect.x, v.name)):
        if v.is_group:
            left_out.append(f"group {v.name} {_where(v)}: its visuals are listed one by one")
            continue
        contract = by_visual_type.get(v.visual_type or "")
        if contract is None:
            left_out.append(f"{v.visual_type or 'a visual'} {_where(v)}"
                            + (f" titled {v.title!r}" if v.title else "")
                            + ": no visual type of Blueprint's describes it")
            continue
        if contract.image or contract.text or contract.link or contract.objects:
            # Its image is the report's own copy, and no guidelines image name says which file it
            # was; its link and text could be read, but an element half carried over isn't exact.
            left_out.append(f"{contract.type} {_where(v)}: an image, button or shape is left out; "
                            "add it to the spec by hand (images by their name in the guidelines)")
            continue
        if not contract.slots:  # a text box: which one is the title is the writer's call
            text = (v.text or "").strip().replace("\n", " ")
            left_out.append(f"text box {_where(v)}"
                            + (f": {text[:60]!r}{'...' if len(text) > 60 else ''}" if text else ""))
            continue
        visuals.append(_visual(v, contract, model, pages or {}))
    doc = page.source.data if page.source else {}
    tip, tip_filters = None, set()
    if page.is_tooltip:  # its own tooltip fields are a page binding and its filters (probe 61)
        tip, notes = [], []
        for t, c in tooltips.bound_columns(doc):
            problem = _missing(Field("column", t, c), model)
            if problem:
                notes.append(f"tooltip field {table_ref(t, c)}: {problem}")
            else:
                tip.append(table_ref(t, c))
        tip_filters = tooltips.bound_filters(doc)
    page_filters, more = _filters({**doc, "filterConfig": {"filters": [
        f for f in ((doc.get("filterConfig") or {}).get("filters") or [])
        if not (isinstance(f, dict) and f.get("name") in tip_filters)]}}, None, model)
    return Draft(page, visuals, page_filters, left_out, (notes if page.is_tooltip else []) + more,
                 tip, page.visibility == tooltips.HIDDEN)


def _visual(v: Visual, contract: Contract, model: SemanticModel, pages: dict[str, str]) -> DraftVisual:
    out = DraftVisual(contract.type, _where(v), title=v.title)
    section = tooltips.linked(v.source.data) if v.source else None
    if section:
        if contract.tooltip_page and section in pages:
            out.tooltip_page = pages[section]
        else:
            out.notes.append(f"its tooltip page ({pages.get(section, section)})")
    if v.hidden:
        out.notes.append("it is hidden on the original page")
    role_to_slot = {s.role: name for name, s in contract.slots.items()}
    for role, fields in v.fields.items():
        name = role_to_slot.get(role)
        if name is None:
            out.notes.append(f"well {role} ({', '.join(map(str, fields))}): {contract.type} has no slot for it")
            continue
        values, problem = _slot_values(fields, model)
        if problem is None and len(values) > 1 and not contract.slots[name].ordered:
            problem = f"{len(values)} fields, but {name} takes one"
        if problem:
            out.notes.append(f"{name}: {problem}")
            out.slots[name] = None
        else:
            out.slots[name] = values[0] if len(values) == 1 else values
    doc = v.source.data if v.source else {}
    for name, opt in contract.options.items():
        matches = [value for value, literal in opt.values.items()
                   if render.option_literal(doc, opt.object, opt.prop(value)) == literal]
        if len(matches) == 1:
            out.options[name] = matches[0]
    out.sort, problem = _sort(doc)
    if out.sort is not None and not _bound(out.sort["by"], out.slots):
        # Desktop keeps a sort on a field in a well no slot carries (its tooltips, say); a spec
        # sorts only on a field the visual shows (probe 31)
        problem, out.sort = f"its sort on {_shown(out.sort['by'])}, a field no slot here carries", None
    if problem:
        out.notes.append(problem)
    out.filters, notes = _filters(doc, v, model)
    out.notes += notes
    if ((doc.get("visual") or {}).get("objects") or {}).get("values"):
        out.notes.append("conditional formatting on its values (a gradient can be asked for again "
                         "with a slot's gradient:)")
    return out


def _key(value: Any) -> tuple:
    return (value["field"], value.get("aggregate")) if isinstance(value, dict) else (value, None)


def _shown(value: Any) -> str:
    field, aggregate = _key(value)
    return f"{aggregate} of {field}" if aggregate else field


def _bound(by: Any, slots: dict[str, Any]) -> bool:
    values = [v for value in slots.values() if value is not None
              for v in (value if isinstance(value, list) else [value])]
    return _key(by) in {_key(v) for v in values}


def _field_value(f: Field) -> Any:
    if f.kind == "measure":
        ref: Any = f"[{f.name}]"
    elif f.kind == "aggregation":
        ref = {"field": table_ref(f.table, f.name), "aggregate": _SPEC_AGGREGATE[f.function]}
    else:
        ref = table_ref(f.table, f.name)
    if f.format:
        ref = {**(ref if isinstance(ref, dict) else {"field": ref}), "format": f.format}
    return ref


def _slot_values(fields: list[Field], model: SemanticModel) -> tuple[list[Any], str | None]:
    """A well's fields as spec values. Levels of a hierarchy built in the model are one value,
    the hierarchy, when they are all its levels in order (that is what a spec binds, probe 16)."""
    out: list[Any] = []
    i = 0
    while i < len(fields):
        f = fields[i]
        if f.kind == "date_level":
            return [], f"{f} is a level of an automatic date hierarchy, which a spec can't bind"
        if f.kind == "aggregation" and f.function not in _SPEC_AGGREGATE:
            return [], f"{f}: an aggregation a spec can't ask for"
        if f.kind == "hierarchy_level":
            run = [g for g in fields[i:] if g.kind == "hierarchy_level" and (g.table, g.name) == (f.table, f.name)]
            levels = tuple(g.level for g in run)
            if model.hierarchies.get((f.table, f.name)) != levels:
                return [], (f"levels {', '.join(levels)} of hierarchy {table_ref(f.table, f.name)}; "
                            "a spec binds a hierarchy's every level")
            out.append(table_ref(f.table, f.name))
            i += len(run)
            continue
        missing = _missing(f, model)
        if missing:
            return [], missing
        out.append(_field_value(f))
        i += 1
    return out, None


def _missing(f: Field, model: SemanticModel) -> str | None:
    """Why ``f`` isn't in the model, or None: a draft carries only fields `apply` can bind."""
    try:
        if f.kind == "measure":
            model.measure_table(f.name)
        else:
            model.check_column(f.table, f.name)
    except ModelError as exc:
        return f"{exc} (the original visual can't draw it either)"
    return None


def _expr_ref(expr: Any, aliases: dict[str, str] | None = None) -> tuple[Any, str] | None:
    """A query expression as (spec field value, kind), kind "column", "measure" or "sum", or None.
    ``aliases`` maps a condition's ``Source`` names to their tables."""
    if not isinstance(expr, dict) or len(expr) != 1:
        return None
    kind, body = next(iter(expr.items()))
    if not isinstance(body, dict):
        return None
    if kind == "Aggregation":
        inner = _expr_ref(body.get("Expression"), aliases)
        label = _AGGREGATE_BY_CODE.get(body.get("Function"))
        if inner is None or inner[1] != "column" or label not in _SPEC_AGGREGATE:
            return None
        return {"field": inner[0], "aggregate": _SPEC_AGGREGATE[label]}, _SPEC_AGGREGATE[label]
    if kind not in ("Column", "Measure"):
        return None
    source = (body.get("Expression") or {}).get("SourceRef") or {}
    table = source.get("Entity") or (aliases or {}).get(source.get("Source"))
    prop = body.get("Property")
    if not isinstance(table, str) or not isinstance(prop, str):
        return None
    if kind == "Measure":
        return f"[{prop}]", "measure"
    return table_ref(table, prop), "column"


def _sort(doc: dict) -> tuple[dict[str, Any] | None, str | None]:
    """The visual's own sort; Desktop's default one (``isDefaultSort``) is left to Desktop."""
    sort = ((doc.get("visual") or {}).get("query") or {}).get("sortDefinition")
    if not isinstance(sort, dict) or sort.get("isDefaultSort") or not sort.get("sort"):
        return None, None
    items = sort["sort"]
    if len(items) != 1 or not isinstance(items[0], dict):
        return None, "a sort on several fields (a spec sorts on one)"
    ref = _expr_ref(items[0].get("field"))
    direction = str(items[0].get("direction", "")).lower()
    if ref is None or direction not in spec.DIRECTIONS:
        return None, "its sort, on a field a spec can't name"
    return {"by": ref[0], "direction": direction}, None


def _literal(expr: Any) -> str | int | None:
    value = (expr or {}).get("Literal", {}).get("Value") if isinstance(expr, dict) else None
    if not isinstance(value, str):
        return None
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if re.fullmatch(r"-?\d+L", value):
        return int(value[:-1])
    return None  # a decimal, a date: no probe has verified a spec value for them


def _equals(cond: Any, aliases: dict[str, str]) -> tuple[Any, list] | None:
    """An `Or` tree of Equal comparisons on one column (an older Desktop's way of writing what
    `In` says now, as the samples hold it), as (field, values)."""
    if not isinstance(cond, dict) or len(cond) != 1:
        return None
    kind, body = next(iter(cond.items()))
    if kind == "Comparison" and isinstance(body, dict) and body.get("ComparisonKind") == 0:
        ref, value = _expr_ref(body.get("Left"), aliases), _literal(body.get("Right"))
        return (ref[0], [value]) if ref and ref[1] == "column" and value is not None else None
    if kind == "Or" and isinstance(body, dict):
        left, right = _equals(body.get("Left"), aliases), _equals(body.get("Right"), aliases)
        if left and right and left[0] == right[0]:
            return left[0], left[1] + right[1]
    return None


def _condition(f: dict) -> tuple[dict[str, Any] | None, str | None]:
    """A filter container's condition in spec terms: {condition: values} (possibly empty)."""
    query = f.get("filter")
    if query is None:
        return {}, None
    where = query.get("Where") if isinstance(query, dict) else None
    aliases = {s.get("Name"): s.get("Entity") for s in (query.get("From") or []) if isinstance(s, dict)} \
        if isinstance(query, dict) else {}
    if not isinstance(where, list) or len(where) != 1:
        return None, "several conditions"
    cond = (where[0] or {}).get("Condition") if isinstance(where[0], dict) else None
    negate = isinstance(cond, dict) and set(cond) == {"Not"}
    inner = (cond["Not"] or {}).get("Expression") if negate else cond
    if isinstance(inner, dict) and set(inner) == {"In"}:
        body = inner["In"] or {}
        exprs, rows = body.get("Expressions") or [], body.get("Values") or []
        values = [_literal(r[0]) if isinstance(r, list) and len(r) == 1 else None for r in rows]
        if len(exprs) != 1 or not values:
            return None, "a condition a spec can't say"
        if None in values:
            return None, _NOT_A_SPEC_VALUE
        return {"not_in" if negate else "in": values}, None
    if negate:
        eq = _equals(inner, aliases)
        return ({"not_in": eq[1]}, None) if eq else (None, "a condition a spec can't say")
    eq = _equals(inner, aliases)
    if eq:
        return {"in": eq[1]}, None
    if isinstance(inner, dict) and set(inner) == {"Comparison"}:
        body = inner["Comparison"] or {}
        name, value = _COMPARISON.get(body.get("ComparisonKind")), _literal(body.get("Right"))
        if name and isinstance(value, int) and not isinstance(value, bool):
            return {name: value}, None
        if value is None and (name or body.get("ComparisonKind") == 0):
            return None, _NOT_A_SPEC_VALUE
    return None, "a condition a spec can't say"


_NOT_A_SPEC_VALUE = "a value that isn't text or a whole number (a decimal or a date)"


def _filters(doc: dict, v: Visual | None,
             model: SemanticModel | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """The filters a spec can say, on a visual (``v``) or a page; Desktop's own automatic ones
    (no condition, no ``howCreated``) are its view of the pane, not a filter, and stay out."""
    config = doc.get("filterConfig")
    items = config.get("filters") if isinstance(config, dict) else None
    out, notes, seen = [], [], set()
    for f in items if isinstance(items, list) else []:
        if not isinstance(f, dict) or ("filter" not in f and "howCreated" not in f):
            continue
        how = f.get("howCreated")
        ref = _expr_ref(f.get("field"))
        label = str(ref[0]) if ref else "a field"
        if how not in (None, "User"):
            notes.append(f"filter on {label} made by {how} (Desktop's own state, not a filter)")
            continue
        if ref is None or ref[1] not in ("column", "sum"):
            notes.append(f"filter on {label}: a spec filters a column, or a visual's sum of one")
            continue
        condition, problem = _condition(f)
        if problem is None and model is not None:
            column = (f.get("field") or {}).get("Column") or \
                ((f.get("field") or {}).get("Aggregation") or {}).get("Expression", {}).get("Column") or {}
            problem = _missing(Field("column", (column.get("Expression") or {}).get("SourceRef", {}).get("Entity"),
                                     column.get("Property")), model)
        if problem:
            notes.append(f"filter on {label}: {problem}")
            continue
        entry: dict[str, Any] = dict(ref[0]) if isinstance(ref[0], dict) else {"field": ref[0]}
        if ref[1] == "sum" and (v is None or not set(condition) & set(spec.COMPARISONS)):
            notes.append(f"filter on sum of {entry['field']}: a spec filters a visual's sum with a comparison")
            continue
        key = (entry["field"], entry.get("aggregate"))
        if key in seen:
            notes.append(f"a second filter on {entry['field']} (a spec has one per field)")
            continue
        seen.add(key)
        out.append({**entry, **condition})
    return out, notes
