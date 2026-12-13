"""``report.json`` ``resourcePackages``: the ``RegisteredResources`` package that lists the
files Blueprint stores in ``StaticResources/RegisteredResources`` (its theme, and the
guidelines' images). The theme and the images both go through :func:`with_items`, so writing
one keeps the other's items.
"""

from __future__ import annotations

from typing import Any

PACKAGE = "RegisteredResources"


def with_items(report_doc: dict, items: list[dict]) -> dict:
    """``report.json`` with ``items`` in the ``RegisteredResources`` package (created if missing),
    replacing any of the same name and keeping the rest. Desktop keeps the items sorted by name
    (probe 03: the theme before an existing image; probe 59: four images)."""
    packages = [dict(p) if isinstance(p, dict) else p for p in report_doc.get("resourcePackages") or []]
    pkg = next((p for p in packages if isinstance(p, dict) and p.get("name") == PACKAGE), None)
    if pkg is None:
        pkg = {"name": PACKAGE, "type": PACKAGE, "items": []}
        packages.insert(0, pkg)
    names = {i["name"] for i in items}
    kept = [i for i in pkg.get("items") or [] if not (isinstance(i, dict) and i.get("name") in names)]
    pkg["items"] = sorted([*kept, *items],
                          key=lambda i: str(i.get("name", "")).casefold() if isinstance(i, dict) else "")
    if "resourcePackages" in report_doc:
        return {**report_doc, "resourcePackages": packages}
    # Desktop's key order is themeCollection, objects, resourcePackages, settings (probe 04).
    ordered: dict[str, Any] = {}
    for key, value in report_doc.items():
        if key == "settings":
            ordered["resourcePackages"] = packages
        ordered[key] = value
    ordered.setdefault("resourcePackages", packages)
    return ordered


def items(report_doc: dict) -> dict[str, dict]:
    """The ``RegisteredResources`` items by name."""
    for p in report_doc.get("resourcePackages") or []:
        if isinstance(p, dict) and p.get("name") == PACKAGE:
            return {i["name"]: i for i in p.get("items") or [] if isinstance(i, dict) and "name" in i}
    return {}
