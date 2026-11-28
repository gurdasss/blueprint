"""Build tiny synthetic PBIR reports in a temp dir, using the shapes observed in schema.md."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from blueprint.pbir import jsonfmt

S = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"


def write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jsonfmt.dump_bytes(doc))


def visual(name: str, x=0, y=0, w=100, h=100, vtype="card", **extra) -> dict:
    return {
        "$schema": f"{S}/visualContainer/2.13.0/schema.json",
        "name": name,
        "position": {"x": x, "y": y, "z": 0, "height": h, "width": w},
        "visual": {"visualType": vtype},
        **extra,
    }


def make_report(root: Path, pages: dict[str, list[dict]], order: list[str] | None = None) -> Path:
    rd = root / "Test.Report"
    write(rd / "definition.pbir", {"version": "4.0",
                                   "datasetReference": {"byPath": {"path": "../Test.SemanticModel"}}})
    d = rd / "definition"
    write(d / "version.json", {"$schema": f"{S}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    write(d / "report.json", {"$schema": f"{S}/report/3.3.0/schema.json",
                              "themeCollection": {}})
    names = list(pages)
    write(d / "pages" / "pages.json", {"$schema": f"{S}/pagesMetadata/1.1.0/schema.json",
                                       "pageOrder": order if order is not None else names,
                                       "activePageName": names[0] if names else None})
    for page_name, visuals in pages.items():
        pd = d / "pages" / page_name
        write(pd / "page.json", {"$schema": f"{S}/page/2.1.0/schema.json", "name": page_name,
                                 "displayName": page_name.title(), "displayOption": "FitToPage",
                                 "height": 720, "width": 1280})
        for v in visuals:
            write(pd / "visuals" / v["name"] / "visual.json", v)
    return rd


def add_theme(report_dir: Path, layer: str, name: str, theme: dict | None, package: str = "SharedResources",
              folder: str = "BuiltInThemes") -> None:
    """Register a theme the way Desktop does (probe 02 phase 2); theme=None leaves the file missing."""
    path = report_dir / "definition" / "report.json"
    doc = jsonfmt.load(path)
    key = "baseTheme" if layer == "base" else "customTheme"
    doc.setdefault("themeCollection", {})[key] = {"name": name, "type": package}
    pkgs = doc.setdefault("resourcePackages", [])
    pkg = next((p for p in pkgs if p["name"] == package), None)
    if pkg is None:
        pkg = {"name": package, "type": package, "items": []}
        pkgs.append(pkg)
    rel = f"{folder}/{name}.json"
    pkg["items"].append({"name": name, "path": rel, "type": "BaseTheme" if layer == "base" else "CustomTheme"})
    write(path, doc)
    if theme is not None:
        write(report_dir / "StaticResources" / package / rel, {"name": name, **theme})


def hex_color(value: str) -> dict:
    return {"solid": {"color": {"expr": {"Literal": {"Value": f"'{value}'"}}}}}


def theme_color(color_id: int, percent: float = 0) -> dict:
    return {"solid": {"color": {"expr": {"ThemeDataColor": {"ColorId": color_id, "Percent": percent}}}}}


def snap_args(report) -> list[str]:
    """`--snap` for every page of ``report``: what the old `bp fmt` swept (it took no pages)."""
    from blueprint.pbir.reader import read_report

    return [a for p in read_report(Path(report)).pages for a in ("--snap", p.name)]


def layout_problems(layout, grid: int, margin: int, gutter: int = 0) -> list[str]:
    """Ways ``layout`` breaks the guidelines it's used with: a region off the grid or inside the
    margin (`bp apply` and `bp apply --snap` would undo each other), or regions closer than the
    gutter (`bp check` would flag the page `apply` built). The rows rules (`layouts.resolve`) can't
    produce one, so this is the test-side proof of that, not a production check."""
    from blueprint.grid import EPS, off_grid_edges  # local: grid imports model only, no cycle
    from blueprint.validate import gutter_gap

    problems = []
    for r in layout.regions:
        off = off_grid_edges(r.rect, grid, layout.width, layout.height)
        if off:
            problems.append(f"region {r.key} is off the {grid}px grid ("
                            + ", ".join(f"{k}={v:g}" for k, v in off.items()) + ")")
        if margin:
            near = [k for k, d in (("left", r.rect.x), ("top", r.rect.y),
                                   ("right", layout.width - r.rect.right),
                                   ("bottom", layout.height - r.rect.bottom)) if d < margin]
            if near:
                problems.append(f"region {r.key} is inside the {margin}px margin ({', '.join(near)})")
    if gutter:
        for i, a in enumerate(layout.regions):
            for b in layout.regions[i + 1:]:
                gap = gutter_gap(a.rect, b.rect)
                if gap is not None and gap < gutter - EPS:
                    problems.append(f"regions {a.key} and {b.key} are {gap:g}px apart, "
                                    f"less than the {gutter}px gutter")
    return problems
