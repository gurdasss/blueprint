"""Filters a spec owns, on a page (``page.json``) or a visual (``visual.json``): their PBIR shape,
and how a re-run reconciles them with what is in the report.

Every shape is one Desktop wrote (``schema.md``, "Filters, probe 54" and "Filters Blueprint
writes, probe 55"):

- a filter container is ``{name, field, type, filter?, objects?, howCreated}``, in that key order,
  in ``filterConfig.filters``;
- ``field`` is the column (or, on a visual, the ``Aggregation`` it shows) against the table;
  the condition repeats it against the query's alias (``From [{Name, Entity, Type 0}]``);
- ``in`` is ``In`` with one inner list per value; ``not_in`` is ``Not(In)`` plus
  ``objects.general.isInvertedSelectionMode = true``; a comparison is ``Comparison`` with
  ``ComparisonKind`` and a literal on the right (``'text'``, or ``100L`` for a whole number);
- a basic or no-condition filter is ``Categorical``, a comparison ``Advanced``.

Blueprint writes every filter with ``howCreated: "User"``: a condition-less filter without it is
one Desktop drops (probes 05, 21), and with it Desktop kept every one, pane open or not (probe
55). Desktop may take the mark off a basic filter on a field the visual binds and may add its
own automatic filters beside Blueprint's (probe 55), so **Blueprint knows its filters by name
alone**: each name is derived from the page, the visual and the field (``pbir/ids.py``), and the
``blueprint.filters`` annotation records each name it wrote with a digest of what that filter said
(``name=digest,...``), so an edit made in Desktop is pinned to the one filter that changed.

On a re-run (``reconcile``): filters the spec still has are rewritten in place when they changed,
ones it dropped are removed, new ones are appended. Anybody else's filters are kept, except
Desktop's empty automatic card (no condition, no ``howCreated``) on a field the spec now filters,
which the spec's filter replaces so the pane doesn't show the field twice. A Blueprint filter
whose digest no longer matches was edited in Desktop: the caller refuses to
change it unless told to overwrite.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from blueprint.pbir import ids
from blueprint.pbir.reader import FILTERS_ANNOTATION

# Power BI's ComparisonKind codes, as the vendored semanticQuery 1.4.0 schema names them
# (QueryComparisonKind: 0 Equal, 1 GreaterThan, 2 GreaterThanOrEqual, 3 LessThan, 4
# LessThanOrEqual). Desktop wrote 1 (probe 54) and drew and kept 2-4 as Blueprint wrote them (probe 56).
COMPARISON_KIND = {"greater_than": 1, "greater_or_equal": 2, "less_than": 3, "less_or_equal": 4}
# What Desktop keeps changing on a filter that isn't the filter: left out of a filter's digest.
_VOLATILE = ("howCreated", "ordinal")


@dataclass(frozen=True)
class Filter:
    """A filter resolved against the model: ready to render."""
    table: str
    column: str
    condition: str | None  # spec.FILTER_CONDITIONS, or None for nothing selected
    values: tuple[str | int, ...] = ()
    aggregate_code: int | None = None  # the Aggregation Function code, for a visual's sum
    label: str = ""  # how the spec wrote it, for the plan

    @property
    def key(self) -> str:
        return f"{self.table}[{self.column}]" + (f"#{self.aggregate_code}" if self.aggregate_code is not None else "")


def _alias(table: str) -> str:
    # Desktop's alias for Sales was "s" (probes 54, 55): the table's first letter, lowercased.
    first = table[:1].lower()
    return first if first.isascii() and first.isalpha() else "t"


def _expr(f: Filter, source: dict) -> dict:
    column = {"Column": {"Expression": {"SourceRef": source}, "Property": f.column}}
    if f.aggregate_code is None:
        return column
    return {"Aggregation": {"Expression": column, "Function": f.aggregate_code}}


def _literal(value: str | int) -> dict:
    text = f"{value}L" if isinstance(value, int) else "'" + value.replace("'", "''") + "'"
    return {"Literal": {"Value": text}}


def _condition(f: Filter) -> dict:
    target = _expr(f, {"Source": _alias(f.table)})
    if f.condition in ("in", "not_in"):
        cond: dict = {"In": {"Expressions": [target], "Values": [[_literal(v)] for v in f.values]}}
        return {"Not": {"Expression": cond}} if f.condition == "not_in" else cond
    return {"Comparison": {"ComparisonKind": COMPARISON_KIND[f.condition], "Left": target,
                           "Right": _literal(f.values[0])}}


def name(owner: tuple[str, ...], f: Filter) -> str:
    """A filter's name: from its page, its visual (if any) and its field, so the same spec always
    names it the same way (Desktop keeps a filter's name across saves, probes 54 and 55)."""
    return ids.derive("filter", *owner, f.key)


def container(owner: tuple[str, ...], f: Filter) -> dict:
    out: dict[str, Any] = {"name": name(owner, f), "field": _expr(f, {"Entity": f.table}),
                           "type": "Categorical" if f.condition in (None, "in", "not_in") else "Advanced"}
    if f.condition is not None:
        out["filter"] = {"Version": 2, "From": [{"Name": _alias(f.table), "Entity": f.table, "Type": 0}],
                         "Where": [{"Condition": _condition(f)}]}
    if f.condition == "not_in":
        out["objects"] = {"general": [{"properties": {
            "isInvertedSelectionMode": {"expr": {"Literal": {"Value": "true"}}}}}]}
    out["howCreated"] = "User"
    return out


def digest(f: dict) -> str:
    """What one filter says, without the keys Desktop changes on its own."""
    canonical = json.dumps({k: v for k, v in f.items() if k not in _VOLATILE},
                           ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def mark(doc: dict) -> dict[str, str] | None:
    """The ``blueprint.filters`` annotation: each filter Blueprint wrote, name -> digest, in the
    order written; None if there is none."""
    for a in doc.get("annotations", []):
        if isinstance(a, dict) and a.get("name") == FILTERS_ANNOTATION and isinstance(a.get("value"), str):
            pairs = (item.partition("=") for item in a["value"].split(",") if item)
            return {n: d for n, _, d in pairs}
    return None


def annotation(filters: list[dict]) -> dict:
    return {"name": FILTERS_ANNOTATION, "value": ",".join(f"{f['name']}={digest(f)}" for f in filters)}


def _filters(doc: dict) -> list[dict]:
    config = doc.get("filterConfig")
    items = config.get("filters") if isinstance(config, dict) else None
    return [f for f in items if isinstance(f, dict)] if isinstance(items, list) else []


@dataclass
class Outcome:
    doc: dict
    notes: list[str]
    edited: list[str]  # Blueprint filters changed in Desktop (only when not overwritten)


def reconcile(doc: dict, owner: tuple[str, ...], wanted: list[Filter], *, overwrite: bool = False) -> Outcome:
    """``doc`` with the spec's filters in it, and the notes for the plan.

    Nothing changes (and no annotation is added) when the spec has no filters and Blueprint never
    wrote any. Desktop's changes that aren't the filter (``howCreated``, ``ordinal``, automatic
    filters beside Blueprint's) never count as an edit.
    """
    current = _filters(doc)
    recorded = mark(doc) or {}
    want = [container(owner, f) for f in wanted]
    want_names = {w["name"] for w in want}
    if not want and not recorded:
        return Outcome(doc, [], [])

    by_name = {f.get("name"): f for f in current}
    # A Blueprint filter whose digest no longer matches was edited in Desktop; one that is gone
    # was deleted there. A name Blueprint would write that is already in the report without a
    # record of it (a copied page, a lost annotation) isn't provably Blueprint's either.
    edited = [f"{_label(by_name[n])}" for n, d in recorded.items() if n in by_name and digest(by_name[n]) != d]
    edited += [f"a filter Blueprint wrote ({n}), now deleted" for n in recorded if n not in by_name]
    edited += [f"{_label(by_name[n])} (not recorded as Blueprint's)"
               for n in sorted(want_names - set(recorded)) if n in by_name]
    # Unchanged: the same filters saying the same things. Their order in the pane isn't the
    # spec's to keep (Desktop numbers them, probe 54).
    if not edited and set(recorded) == want_names and all(recorded[w["name"]] == digest(w) for w in want):
        return Outcome(doc, [], [])
    if edited and not overwrite:
        return Outcome(doc, [], edited)
    old_names = set(recorded)

    labels = {container(owner, f)["name"]: f.label for f in wanted}
    want_by_name = {w["name"]: w for w in want}
    want_fields = [json.dumps(w["field"], sort_keys=True) for w in want]
    notes, out, placed = [], [], set()
    for f in current:
        n = f.get("name")
        if n in want_by_name:
            new = dict(want_by_name[n])
            if "ordinal" in f:  # Desktop's custom pane order (probe 54) stays as it was
                new = {"name": n, "ordinal": f["ordinal"], **{k: v for k, v in new.items() if k != "name"}}
            if {k: v for k, v in f.items() if k not in _VOLATILE} != \
                    {k: v for k, v in new.items() if k not in _VOLATILE}:
                was_edited = n in recorded and digest(f) != recorded[n]
                notes.append(f"filter {labels[n]}" + (" (was changed in Desktop)" if was_edited else ""))
            out.append(new)
            placed.add(n)
        elif n in old_names:
            notes.append(f"remove filter {_label(f)} (no longer in the spec)")
        elif ("filter" not in f and "howCreated" not in f
              and json.dumps(f.get("field"), sort_keys=True) in want_fields):
            continue  # Desktop's empty automatic card on a field the spec now filters
        else:
            out.append(f)
    for w in want:
        if w["name"] not in placed:
            out.append(w)
            notes.append(f"filter {labels[w['name']]}")

    config = doc.get("filterConfig") if isinstance(doc.get("filterConfig"), dict) else {}
    result = {k: v for k, v in doc.items() if k not in ("filterConfig", "annotations")}
    if out:
        result["filterConfig"] = {**config, "filters": out}
    others = [a for a in doc.get("annotations", [])
              if not (isinstance(a, dict) and a.get("name") == FILTERS_ANNOTATION)]
    result["annotations"] = [*others, *([annotation([w for w in out if w["name"] in want_names])] if want else [])]
    if not result["annotations"]:
        del result["annotations"]
    return Outcome(_ordered(doc, result), notes, [])


def _ordered(before: dict, after: dict) -> dict:
    """``after`` with its keys in ``before``'s order, ``filterConfig`` where Desktop puts it (just
    before ``annotations``, probe 54) if it is new."""
    keys = [k for k in before if k in after]
    if "filterConfig" in after and "filterConfig" not in keys:
        at = keys.index("annotations") if "annotations" in keys else len(keys)
        keys.insert(at, "filterConfig")
    keys += [k for k in after if k not in keys]
    return {k: after[k] for k in keys}


def _label(f: dict) -> str:
    """A filter in the report, said briefly: its column (the plan never prints a value)."""
    field = f.get("field") if isinstance(f.get("field"), dict) else {}
    inner = field.get("Aggregation", {}).get("Expression", field) if "Aggregation" in field else field
    col = inner.get("Column", {}) if isinstance(inner, dict) else {}
    table = (col.get("Expression") or {}).get("SourceRef", {}).get("Entity", "?")
    return f"{table}[{col.get('Property', '?')}]"
