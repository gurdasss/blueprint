"""Tooltip pages (probe 61): a page's own tooltip fields, and a visual's link to a tooltip page.

A tooltip page is ``page.json`` ``type: "Tooltip"``. Its own tooltip fields are two halves, as
Desktop wrote them when a column was dragged into the page's Tooltip fields well:

- a page filter on the column with no condition, ``type: "Categorical"``, ``howCreated:
  "Drillthrough"``;
- ``pageBinding`` = ``{name, type: "Tooltip", parameters: [{name, boundFilter: <that filter's
  name>, asAggregation: false, qnaSingleSelectRequired: false, fieldExpr: <the column>}]}``.

Blueprint names both from the page and the column (never at random), and records the fields it
wrote in the ``blueprint.tooltip`` annotation, so a re-run is a no-op and fields changed in
Desktop are refused rather than undone. A visual points at a tooltip page through
``visualContainerObjects.visualTooltip[0].properties.section``: the page's folder name, alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from blueprint.pbir import ids

ANNOTATION = "blueprint.tooltip"
TYPE = "Tooltip"
HIDDEN = "HiddenInViewMode"
# Desktop's key order on a tooltip page (probe 61); annotations last, as on every Blueprint page
ORDER = ("$schema", "name", "displayName", "displayOption", "height", "width", "filterConfig",
         "pageBinding", "visibility", "type", "annotations")


@dataclass
class Outcome:
    doc: dict
    notes: list[str] = field(default_factory=list)
    edited: list[str] = field(default_factory=list)


def _column(table: str, column: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}}


def key(fields: list[tuple[str, str]]) -> str:
    return ",".join(f"{t}[{c}]" for t, c in fields)


def parts(page: str, fields: list[tuple[str, str]]) -> tuple[list[dict], dict | None]:
    """The page filters and the ``pageBinding`` for ``fields`` (table, column), as probe 61."""
    filters, params = [], []
    for t, c in fields:
        fname = ids.derive("tooltip-filter", page, f"{t}[{c}]")
        filters.append({"name": fname, "field": _column(t, c), "type": "Categorical",
                        "howCreated": "Drillthrough"})
        params.append({"name": ids.derive("tooltip-field", page, f"{t}[{c}]"), "boundFilter": fname,
                       "asAggregation": False, "qnaSingleSelectRequired": False,
                       "fieldExpr": _column(t, c)})
    if not fields:
        return [], None
    return filters, {"name": ids.derive("tooltip-binding", page), "type": TYPE, "parameters": params}


def _bound(doc: dict) -> tuple[list[tuple[str, str]], set[str]]:
    """The columns the page's ``pageBinding`` binds, and the filters its parameters name."""
    binding = doc.get("pageBinding")
    params = binding.get("parameters") if isinstance(binding, dict) else None
    cols, filters = [], set()
    for p in params if isinstance(params, list) else []:
        if not isinstance(p, dict):
            continue
        col = (p.get("fieldExpr") or {}).get("Column") if isinstance(p.get("fieldExpr"), dict) else None
        if isinstance(col, dict):
            table = ((col.get("Expression") or {}).get("SourceRef") or {}).get("Entity")
            cols.append((str(table), str(col.get("Property"))))
        if isinstance(p.get("boundFilter"), str):
            filters.add(p["boundFilter"])
    return cols, filters


def bound_columns(doc: dict) -> list[tuple[str, str]]:
    """The columns a page's ``pageBinding`` binds (its own tooltip fields), in order."""
    return _bound(doc)[0]


def bound_filters(doc: dict) -> set[str]:
    """The page filters a page's ``pageBinding`` parameters are bound to."""
    return _bound(doc)[1]


def recorded(doc: dict) -> str | None:
    for a in doc.get("annotations", []):
        if isinstance(a, dict) and a.get("name") == ANNOTATION and isinstance(a.get("value"), str):
            return a["value"]
    return None


def ordered(doc: dict) -> dict:
    """``doc`` with the keys a tooltip page has in Desktop's order; any other key after them."""
    keys = [k for k in ORDER if k in doc] + [k for k in doc if k not in ORDER]
    return {k: doc[k] for k in keys}


def reconcile(doc: dict, page: str, fields: list[tuple[str, str]], *, overwrite: bool = False) -> Outcome:
    """``doc`` (a tooltip page) with ``fields`` as its own tooltip fields.

    Unchanged when the page binds what Blueprint recorded and that is what the spec asks. Fields
    that differ from the record were changed in Desktop: refused unless ``overwrite``."""
    have, have_filters = _bound(doc)
    rec = recorded(doc)
    want = key(fields)
    if rec == want and key(have) == want:
        return Outcome(doc)
    changed = (rec is not None and key(have) != rec) or (rec is None and have and key(have) != want)
    if changed and not overwrite:
        said = (f"its tooltip fields are now {key(have) or '(none)'}, not what Blueprint wrote "
                f"({rec or '(no record)'})")
        return Outcome(doc, edited=[said])
    filters, binding = parts(page, fields)
    config = doc.get("filterConfig") if isinstance(doc.get("filterConfig"), dict) else {}
    current = [f for f in (config.get("filters") or []) if isinstance(f, dict)]
    ours = have_filters | {f["name"] for f in filters}
    kept = [f for f in current if f.get("name") not in ours]
    out = {k: v for k, v in doc.items() if k not in ("filterConfig", "pageBinding", "annotations")}
    if kept or filters:
        out["filterConfig"] = {**config, "filters": [*kept, *filters]}
    if binding is not None:
        out["pageBinding"] = binding
    others = [a for a in doc.get("annotations", []) if not (isinstance(a, dict) and a.get("name") == ANNOTATION)]
    out["annotations"] = [*others, {"name": ANNOTATION, "value": want}]
    notes = [] if key(have) == want else [f"tooltip fields {want or '(none)'}"
                                          + (f" (were {key(have)})" if have else "")]
    return Outcome(ordered(out), notes)


def link(section: str) -> dict:
    """The ``visualTooltip`` entry pointing a visual at the page in folder ``section``."""
    return {"properties": {"section": {"expr": {"Literal": {"Value": f"'{section}'"}}}}}


def linked(doc: dict) -> str | None:
    """The tooltip page folder a visual container points at, or None (Auto)."""
    entries = ((doc.get("visual") or {}).get("visualContainerObjects") or {}).get("visualTooltip")
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        return None
    value = (((entries[0].get("properties") or {}).get("section") or {}).get("expr") or {}).get("Literal", {}).get("Value")
    return value[1:-1] if isinstance(value, str) and len(value) >= 2 else None


def with_link(doc: dict, section: str) -> dict:
    """``doc`` pointing at tooltip page ``section``; the entry's other properties are kept."""
    visual = dict(doc.get("visual") or {})
    objects = dict(visual.get("visualContainerObjects") or {})
    entries = list(objects.get("visualTooltip") or [])
    first = dict(entries[0]) if entries and isinstance(entries[0], dict) else {}
    first["properties"] = {**(first.get("properties") or {}), **link(section)["properties"]}
    objects["visualTooltip"] = [first, *entries[1:]]
    visual["visualContainerObjects"] = objects
    return {**doc, "visual": visual}


def page_doc(base: dict, *, hidden: bool) -> dict:
    """A new page document made a tooltip page: ``ActualSize`` (what Desktop wrote, probe 61),
    ``type`` and, if ``hidden``, ``visibility``."""
    out = {**base, "displayOption": "ActualSize", "type": TYPE}
    if hidden:
        out["visibility"] = HIDDEN
    return ordered(out)
