"""Count what real reports use for container formatting and filters. Counts only.

    python scripts/survey_formatting.py [samples/]

Walks every ``*.Report`` folder under the given folder (default ``samples/``) and prints, as
counts and never as field names, text or data values:

- visual container objects (``visual.visualContainerObjects``): how many visuals carry each
  object, and how often each property appears in it, with the expression kind of its value
  (``Literal``, ``ThemeDataColor``, ...);
- the same per visual type for ``visual.objects``;
- filters at report, page and visual level: their ``type``, ``howCreated``, the kind of
  condition each holds (``In``, ``Comparison``, ``Not``...) and the other keys a filter carries;
- the theme's ``visualStyles`` objects at ``["*"]["*"]``, per custom theme file.

This is the step-32 survey method (README, "How the PBIP format is learned"): what ends up in a
file, counted, so a feature is ranked by use before it is probed. Nothing it prints names a
table, a column, a measure or a value, so its output may be quoted in commits and docs.
"""

from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def value_kind(value) -> str:
    """The expression kind of a formatting property's value, e.g. ``Literal``."""
    if isinstance(value, dict):
        if "expr" in value and isinstance(value["expr"], dict):
            return next(iter(value["expr"]), "?")
        if "solid" in value:
            color = value["solid"].get("color", {})
            expr = color.get("expr", {}) if isinstance(color, dict) else {}
            return "solid." + next(iter(expr), "?")
        return "{" + ",".join(sorted(value)) + "}"
    return type(value).__name__


def condition_kind(condition) -> str:
    if not isinstance(condition, dict):
        return "?"
    kind = next(iter(condition), "?")
    inner = condition.get(kind)
    if kind in ("Not",) and isinstance(inner, dict):
        return "Not(" + condition_kind(inner.get("Expression")) + ")"
    if kind in ("And", "Or") and isinstance(inner, dict):
        return f"{kind}({condition_kind(inner.get('Left'))},{condition_kind(inner.get('Right'))})"
    if kind == "Comparison" and isinstance(inner, dict):
        return (f"Comparison[{inner.get('ComparisonKind', '?')}:"
                f"{expr_kind(inner.get('Left'))}~{expr_kind(inner.get('Right'))}]")
    if kind == "In" and isinstance(inner, dict):
        exprs = ",".join(expr_kind(e) for e in inner.get("Expressions", []))
        return f"In[{exprs}:{len(inner.get('Values', []))} values]"
    return kind


def expr_kind(expr) -> str:
    """The kind of a query expression, e.g. ``Column`` or ``Aggregation(Column)``."""
    if not isinstance(expr, dict) or not expr:
        return "?"
    kind = next(iter(expr))
    if kind == "Aggregation":
        return f"Aggregation({expr_kind(expr[kind].get('Expression'))})"
    if kind == "Literal":
        value = str(expr[kind].get("Value", ""))
        shape = ("datetime" if value.startswith("datetime") else "string" if value.startswith("'")
                 else "number" if re.match(r"^-?[0-9.]+[DLM]?$", value) else "other")
        return f"Literal({shape})"
    return kind


class Survey:
    def __init__(self):
        self.visuals = 0
        self.types = collections.Counter()
        self.container = collections.Counter()           # object -> visuals carrying it
        self.container_props = collections.Counter()     # (object, property, kind)
        self.objects = collections.Counter()             # (type, object)
        self.filters = collections.Counter()             # (level, type, howCreated)
        self.conditions = collections.Counter()          # (level, type, condition kind)
        self.filter_keys = collections.Counter()         # (level, key)
        self.theme_styles = collections.Counter()        # object under visualStyles["*"]["*"]
        self.reports = 0

    def filters_in(self, level: str, doc):
        config = doc.get("filterConfig") if isinstance(doc, dict) else None
        if not isinstance(config, dict):
            return
        for f in config.get("filters", []):
            if not isinstance(f, dict):
                continue
            self.filters[(level, f.get("type", "-"), f.get("howCreated", "-"))] += 1
            for key in f:
                if key not in ("name", "field", "filter", "type", "howCreated"):
                    self.filter_keys[(level, key)] += 1
            where = (f.get("filter") or {}).get("Where", [])
            if not where:
                self.conditions[(level, f.get("type", "-"), "no condition")] += 1
            for w in where:
                self.conditions[(level, f.get("type", "-"), condition_kind(w.get("Condition")))] += 1

    def visual(self, doc):
        self.visuals += 1
        v = doc.get("visual") or {}
        vtype = v.get("visualType") or ("group" if "visualGroup" in doc else "?")
        self.types[vtype] += 1
        for name, entries in (v.get("visualContainerObjects") or {}).items():
            self.container[name] += 1
            for entry in entries if isinstance(entries, list) else []:
                for prop, value in (entry.get("properties") or {}).items():
                    self.container_props[(name, prop, value_kind(value))] += 1
        for name in v.get("objects") or {}:
            self.objects[(vtype, name)] += 1
        self.filters_in("visual", doc)

    def report(self, folder: Path):
        self.reports += 1
        definition = folder / "definition"
        report = load(definition / "report.json")
        if isinstance(report, dict):
            self.filters_in("report", report)
        for page in definition.glob("pages/*/page.json"):
            doc = load(page)
            if isinstance(doc, dict):
                self.filters_in("page", doc)
        for path in definition.glob("pages/*/visuals/*/visual.json"):
            doc = load(path)
            if isinstance(doc, dict):
                self.visual(doc)
        for theme in folder.glob("StaticResources/RegisteredResources/*.json"):
            doc = load(theme)
            styles = (doc or {}).get("visualStyles", {}) if isinstance(doc, dict) else {}
            for name in (styles.get("*") or {}).get("*") or {}:
                self.theme_styles[name] += 1

    def print(self):
        print(f"{self.reports} reports, {self.visuals} visuals")
        section("visual types", self.types)
        section("container objects (visuals carrying each)", self.container)
        section("container properties (object, property, value kind)", self.container_props)
        section("visual objects (type, object)", self.objects)
        section("filters (level, type, howCreated)", self.filters)
        section("filter conditions (level, type, kind)", self.conditions)
        section("other filter keys (level, key)", self.filter_keys)
        section('custom theme visualStyles["*"]["*"] objects', self.theme_styles)


def section(title: str, counter: collections.Counter):
    print(f"\n## {title}")
    if not counter:
        print("  (none)")
    for key, n in sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        label = " / ".join(key) if isinstance(key, tuple) else key
        print(f"  {n:4}  {label}")


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "samples")
    survey = Survey()
    for folder in sorted(root.glob("*/*.Report")):
        survey.report(folder)
    survey.print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
