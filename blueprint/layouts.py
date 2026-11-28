"""Named layouts (data, not code) and placing a page spec's visuals into their regions.

A layout is ``<search path>/<name>.yaml``, written as rows:

    name: dashboard-6
    rows:
      - { role: header,  height: 64 }
      - { role: kpi-row, height: 160, columns: 3 }
      - { role: main,    height: fill, columns: 3, visual: [line, column, table] }

A row's optional ``visual:`` (one type, or one per column) is the type ``bp new spec`` writes in
the row's regions when it scaffolds a page; placement never reads it (:attr:`Region.visual`).

A layout says only its structure; the guidelines give it pixels (:func:`resolve`): the canvas
from ``canvas``, and the margin, gaps and grid from ``spacing``. Change the canvas or the
spacing and every layout follows, with no file to edit. The rules are fixed and stated:

- The content area starts at the margin (rounded up to the grid) and ends at the largest grid
  line that leaves at least the margin. A canvas the grid doesn't divide puts its leftover
  pixels (less than one grid step) in the right and bottom margins, and ``apply`` notes it.
- Rows are ``spacing.gutter`` apart (rounded up to the grid). A fixed ``height`` is pixels and
  never scales with the canvas: 64 is a title, 160 is what a KPI needs (measured). It is a
  minimum, so a grid it isn't a multiple of rounds it up (noted). ``fill`` rows share what is
  left equally, each rounded down to the grid; the remainder goes to the bottom margin.
- A row's columns are equal, and so are the gaps between them; every edge is on the grid, each
  gap is at least the gutter, and the columns are the widest that fill the row exactly. A gap
  wider than the gutter is how equal columns fill the width (3 columns of 400 with 24px gaps
  on 1248px).
- Regions are numbered ``<role>#<n>`` top to bottom, left to right.

The older form states every pixel (``canvas:`` plus ``regions:`` of ``x, y, w, h``). It still
loads, so pages built from it keep working, but it is deprecated (:data:`DEPRECATED`): it is
tied to one canvas and one set of spacing guidelines.

Visuals fill regions **in declaration order**: each takes the next unused region whose role
matches the visual's role: its spec's ``region:`` if it has one, else its type's region (from
its slot contract). Running out of regions is an error, never a
reflow. ``blueprint: ignore`` visuals take no region. A region left with no visual leaves a gap
on the page; ``bp apply`` warns and names layouts that fit (:func:`unused`), but never stretches
other regions into it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml

from blueprint.model import Rect
from blueprint.slots import contracts
from blueprint.spec import PageSpec, VisualSpec


class LayoutError(Exception):
    pass


@dataclass(frozen=True)
class Region:
    role: str
    rect: Rect
    key: str = ""  # "<role>#<n>": the n-th region of that role, in declaration order
    # The visual type the layout suggests here (a row's ``visual:``). Only `bp new spec` reads
    # it, to seed a page skeleton; placement never does, so a spec may put any visual here.
    visual: str | None = None


@dataclass(frozen=True)
class Layout:
    name: str
    width: int
    height: int
    regions: tuple[Region, ...]
    source: str = ""
    rows: bool = False          # written as rows, resolved against the guidelines
    notes: tuple[str, ...] = ()  # what resolving it decided that the client should hear


@dataclass(frozen=True)
class Frame:
    """What a rows layout takes from the guidelines: the canvas and the spacing."""
    width: int | None
    height: int | None
    grid: int
    margin: int
    gutter: int

    @classmethod
    def of(cls, rules: Any) -> Frame:
        """The frame a :class:`blueprint.guidelines.Guidelines` gives (no import: no cycle)."""
        return cls(rules.canvas.width, rules.canvas.height, rules.spacing.grid,
                   rules.spacing.margin, rules.spacing.gutter)


DEPRECATED = ("is written with fixed coordinates (canvas: and regions:), which are deprecated: "
              "they fit one canvas and one set of spacing guidelines. Write it as rows (role, "
              "height in px or fill, columns) and it follows the guidelines (README \"Layouts\")")


@dataclass(frozen=True)
class Placement:
    visual: VisualSpec
    region: Region


def find(name: str, search_path: tuple[Path, ...]) -> Path:
    for directory in search_path:
        candidate = directory / f"{name}.yaml"
        if candidate.is_file():
            return candidate
    if not search_path:
        raise LayoutError(f"layout {name!r} not found: layouts.search_path is empty. Layouts are files "
                          "your guidelines point to (layouts: {search_path: [<folder>]}); `bp new project` "
                          "writes a starter guidelines file with seven layouts beside it")
    raise LayoutError(f"layout {name!r} not found in {', '.join(str(d) for d in search_path)}")


def available(search_path: tuple[Path, ...]) -> list[str]:
    """Names of the layouts on the search path, sorted. A name found in several directories is
    listed once (the first one wins, as in :func:`find`)."""
    return sorted({p.stem for d in search_path if d.is_dir() for p in d.glob("*.yaml")})


def load(name: str, search_path: tuple[Path, ...], frame: Frame | None = None) -> Layout:
    """Load a layout. A rows layout is resolved against ``frame`` (:meth:`Frame.of` the
    guidelines in force); a fixed-coordinate one ignores it."""
    path = find(name, search_path)
    try:
        data = yaml.safe_load(path.read_bytes())  # bytes: PyYAML detects UTF-8, BOM and UTF-16
    except (OSError, yaml.YAMLError) as exc:
        raise LayoutError(f"{path}: {exc}") from exc
    return parse(data, str(path), expected_name=name, frame=frame)


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


ROW_KEYS = ("role", "height", "columns", "visual")
FILL = "fill"


@dataclass(frozen=True)
class Row:
    role: str
    height: int | None  # None: fill
    columns: int
    # Suggested visual type per column (``visual:``, one name for every column or a list of one
    # per column): a default for `bp new spec`, never a constraint on what a spec places here.
    visual: tuple[str, ...] = ()


def _row_visual(raw: Any, columns: int) -> tuple[str, ...] | None:
    """``visual:`` as one type per column, or None if it isn't one name or a list of
    ``columns`` names. Whether each name is a known type is the scaffold's check: custom
    contracts aren't known here."""
    if raw is None:
        return ()
    names = raw if isinstance(raw, list) else [raw] * columns
    if len(names) != columns or not all(isinstance(n, str) and n for n in names):
        return None
    return tuple(names)


def parse(data: Any, source: str = "<layout>", expected_name: str | None = None,
          frame: Frame | None = None) -> Layout:
    problems: list[str] = []
    if not isinstance(data, dict):
        raise LayoutError(f"{source}: top level must be a mapping with name and rows")
    name = data.get("name")
    if not isinstance(name, str) or (expected_name is not None and name != expected_name):
        problems.append(f"name: must be {expected_name!r} (the file name)" if expected_name
                        else "name: required")
    if "rows" in data:
        return _parse_rows(data, name, problems, source, frame)
    canvas = data.get("canvas")
    canvas = canvas if isinstance(canvas, dict) else {}
    width, height = canvas.get("width"), canvas.get("height")
    if not (isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0):
        problems.append("canvas: needs integer width and height > 0")
        width = height = 0
    regions: list[Region] = []
    per_role: dict[str, int] = {}
    raw_regions = data.get("regions")
    if not isinstance(raw_regions, list) or not raw_regions:
        problems.append("regions: required, a non-empty list")
        raw_regions = []
    for i, r in enumerate(raw_regions):
        at = f"regions[{i}]"
        if not isinstance(r, dict) or not isinstance(r.get("role"), str):
            problems.append(f"{at}: needs a role and x, y, w, h")
            continue
        if not all(_num(r.get(k)) for k in ("x", "y", "w", "h")) or r["w"] <= 0 or r["h"] <= 0:
            problems.append(f"{at}: x, y, w, h must be numbers, with w and h > 0")
            continue
        rect = Rect(r["x"], r["y"], r["w"], r["h"])
        if width and (rect.x < 0 or rect.y < 0 or rect.right > width or rect.bottom > height):
            problems.append(f"{at} ({r['role']}): extends outside the {width}x{height} canvas")
        per_role[r["role"]] = per_role.get(r["role"], 0) + 1
        regions.append(Region(r["role"], rect, f"{r['role']}#{per_role[r['role']]}"))
    if problems:
        raise LayoutError(f"{source}: {len(problems)} problem(s)\n  " + "\n  ".join(problems))
    return Layout(name, width, height, tuple(regions), source)


def _parse_rows(data: dict, name: Any, problems: list[str], source: str,
                frame: Frame | None) -> Layout:
    extra = sorted(set(data) - {"name", "rows"}, key=str)
    if extra:
        problems.append(f"{', '.join(map(str, extra))}: a rows layout takes only name and rows "
                        "(its size and spacing come from the guidelines)")
    raw_rows = data.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        problems.append("rows: required, a non-empty list")
        raw_rows = []
    rows: list[Row] = []
    for i, r in enumerate(raw_rows):
        at = f"rows[{i}]"
        if not isinstance(r, dict) or not isinstance(r.get("role"), str) or not r["role"]:
            problems.append(f"{at}: needs a role, a height and optionally columns and visual")
            continue
        unknown = sorted(set(r) - set(ROW_KEYS), key=str)
        if unknown:
            problems.append(f"{at} ({r['role']}): unknown key(s) {', '.join(map(str, unknown))}; "
                            f"a row takes {', '.join(ROW_KEYS)}")
        height = r.get("height")
        if height != FILL and not (isinstance(height, int) and not isinstance(height, bool)
                                   and height > 0):
            problems.append(f"{at} ({r['role']}): height must be pixels (an integer > 0) or "
                            f"{FILL!r}")
            continue
        columns = r.get("columns", 1)
        if not (isinstance(columns, int) and not isinstance(columns, bool) and columns > 0):
            problems.append(f"{at} ({r['role']}): columns must be an integer > 0")
            continue
        visual = _row_visual(r.get("visual"), columns)
        if visual is None:
            problems.append(f"{at} ({r['role']}): visual must be one visual type, or a list of "
                            f"{columns} (one per column)")
            continue
        rows.append(Row(r["role"], None if height == FILL else height, columns, visual))
    if problems:
        raise LayoutError(f"{source}: {len(problems)} problem(s)\n  " + "\n  ".join(problems))
    if frame is None:
        raise LayoutError(f"{source}: layout {name!r} is written as rows, so it needs the "
                          "guidelines to size it")
    return resolve(name, tuple(rows), frame, source)


def _up(v: int, grid: int) -> int:
    return -(-v // grid) * grid


def _down(v: int, grid: int) -> int:
    return v // grid * grid


def _columns(span: int, n: int, gap: int, grid: int) -> tuple[int, int] | None:
    """Equal columns and equal gaps that fill ``span`` exactly, every size a multiple of the
    grid, each gap at least ``gap``: the widest such columns, or None if they'd be under a
    grid cell. ``span`` is a multiple of the grid, so a solution exists while columns fit."""
    if n == 1:
        return (span, 0) if span >= grid else None
    for width in range(_down((span - (n - 1) * gap) // n, grid), 0, -grid):
        slack = span - n * width
        if slack % (n - 1) == 0 and (g := slack // (n - 1)) % grid == 0 and g >= gap:
            return width, g
    return None


def resolve(name: str, rows: tuple[Row, ...], frame: Frame, source: str = "<layout>") -> Layout:
    """Pixels for a rows layout under ``frame`` (the module docstring states the rules)."""
    w, h, grid = frame.width, frame.height, frame.grid
    if not (w and h):
        raise LayoutError(f"{source}: layout {name!r} takes its size from the guidelines, which "
                          "set no canvas: set canvas.width and canvas.height (Desktop's default "
                          "page is 1920x1080; the starter guidelines use 1280x720)")
    fail = f"{source}: layout {name!r} doesn't fit a {w}x{h} canvas with grid {grid}, margin " \
           f"{frame.margin} and gutter {frame.gutter}"
    start = _up(frame.margin, grid)
    right, bottom = _down(w - frame.margin, grid), _down(h - frame.margin, grid)
    gap = _up(frame.gutter, grid)
    notes: list[str] = []
    if start != frame.margin:
        notes.append(f"layout {name!r}: content starts at {start}px, the first {grid}px grid line "
                     f"outside the {frame.margin}px margin")
    if right - start < grid or bottom - start < grid:
        raise LayoutError(f"{fail}: the margins leave no room")

    off = [f"{r.role} {r.height} -> {_up(r.height, grid)}" for r in rows
           if r.height is not None and r.height % grid]
    if off:
        notes.append(f"layout {name!r}: fixed row heights rounded up to the {grid}px grid "
                     f"({', '.join(off)})")
    rows = tuple(r if r.height is None else replace(r, height=_up(r.height, grid)) for r in rows)
    fixed = sum(r.height for r in rows if r.height is not None)
    fills = sum(r.height is None for r in rows)
    room = bottom - start - fixed - gap * (len(rows) - 1)
    fill = _down(room // fills, grid) if fills else 0
    if room < 0 or (fills and fill < grid):
        need = fixed + gap * (len(rows) - 1) + grid * fills
        raise LayoutError(f"{fail}: its rows need {need}px of height and the margins leave "
                          f"{bottom - start}px")

    regions: list[Region] = []
    per_role: dict[str, int] = {}
    y = start
    for row in rows:
        height = fill if row.height is None else row.height
        cols = _columns(right - start, row.columns, gap, grid)
        if cols is None:
            raise LayoutError(f"{fail}: {row.columns} {row.role} columns don't fit in "
                              f"{right - start}px")
        width, col_gap = cols
        for c in range(row.columns):
            per_role[row.role] = per_role.get(row.role, 0) + 1
            rect = Rect(start + c * (width + col_gap), y, width, height)
            regions.append(Region(row.role, rect, f"{row.role}#{per_role[row.role]}",
                                  row.visual[c] if row.visual else None))
        y += height + gap
    if w - right != frame.margin:
        notes.append(f"layout {name!r}: the right margin is {w - right}px, not {frame.margin}px: "
                     f"{w} - 2x{frame.margin} isn't a multiple of the {grid}px grid")
    end = y - gap
    if fills and h - end != frame.margin:
        notes.append(f"layout {name!r}: the bottom margin is {h - end}px, not {frame.margin}px, "
                     f"to keep every row on the {grid}px grid")
    return Layout(name, w, h, tuple(regions), source, rows=True, notes=tuple(notes))


# A `kpi-row` region shorter than this clips what the visuals meant for it draw: measured on the
# Desktop bridge (2026-11-10 screenshots), where a 120px row cut off a KPI visual's goal line and
# a titled card's label. Every shipped layout is 160px for that reason. A warning, never a
# refusal: probes 9, 14, 17 and 19 built `standard-4-up` at 120px and Desktop saved those reports,
# so `tests/pinned-layouts/` still re-applies them and must keep working.
KPI_ROW_MIN_HEIGHT = 160
KPI_ROW_ROLE = "kpi-row"


def cramped(layout: Layout) -> list[str]:
    """Regions too small for what their role holds — a warning for the layout's author.

    Unlike :func:`conflicts`, nothing here refuses the layout: the guidelines say nothing about
    region heights, and a report Desktop has already saved may use a shorter row.
    """
    return [f"region {r.key} is {r.rect.height:g}px high, under {KPI_ROW_MIN_HEIGHT}px: Desktop "
            "clips a KPI visual's goal line and a titled card's label at that height (measured), "
            f"so a {KPI_ROW_ROLE} region wants {KPI_ROW_MIN_HEIGHT}px or more"
            for r in layout.regions
            if r.role == KPI_ROW_ROLE and r.rect.height < KPI_ROW_MIN_HEIGHT]


def conflicts(layout: Layout, grid: int, margin: int, gutter: int = 0) -> list[str]:
    """Ways ``layout`` breaks the guidelines it's used with. A region off the grid or inside the
    margin would make `bp apply` and `bp apply --snap` undo each other forever (behaviour audit); regions
    closer than the gutter would build pages `bp check` flags."""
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


def place(spec: PageSpec, layout: Layout, visual_dirs: tuple[Path, ...] = ()) -> list[Placement]:
    """Assign each non-ignored visual the next free region of its role, in spec order."""
    known = contracts(visual_dirs)
    free = list(layout.regions)
    placements: list[Placement] = []
    problems: list[str] = []
    roles = sorted({r.role for r in layout.regions})
    for v in spec.visuals:
        if v.ignore:
            continue
        role = v.region or known[v.type].region
        region = next((r for r in free if r.role == role), None)
        if region is None and v.region and role not in roles:
            problems.append(f"visuals[{v.index}].region: layout {layout.name!r} has no {role!r} "
                            f"region (it has {', '.join(roles)})")
            continue
        if region is None:
            total = sum(r.role == role for r in layout.regions)
            problems.append(f"visuals[{v.index}] ({v.type}): no free {role!r} region left in layout "
                            f"{layout.name!r} (it has {total}); remove a visual, choose another "
                            "layout, or mark it blueprint: ignore")
            continue
        free.remove(region)
        placements.append(Placement(v, region))
    if problems:
        raise LayoutError(f"{spec.source}: " + "\n  ".join(problems))
    return placements


def unused(layout: Layout, placements: list[Placement]) -> list[Region]:
    """Regions no visual was placed in, in declaration order: each is a gap on the page."""
    taken = {p.region.key for p in placements}
    return [r for r in layout.regions if r.key not in taken]


# --- converting a fixed-coordinate layout to rows (`bp new layout --from`) ---------------------

MAX_CONVERT_ROWS = 12  # every split of rows into fixed and fill is tried: 2**rows resolves


def _region_text(r: Region) -> str:
    return f"{r.key} {r.rect.x:g},{r.rect.y:g} {r.rect.width:g}x{r.rect.height:g}"


def to_rows(layout: Layout, frame: Frame) -> tuple[tuple[Row, ...], Layout]:
    """The rows that reproduce ``layout``'s regions **exactly** under ``frame``, and the layout
    they resolve to. Nothing approximate: every region's key and rectangle must come out the same,
    or this raises LayoutError saying what differs.

    Regions sharing a top edge and a height form a row; a row needs one role and equal widths.
    Which rows become ``fill`` is the one choice the fixed form doesn't state, so every split is
    resolved and, of those that reproduce the layout, the one with the most fill rows wins, then
    the one whose fill rows are tallest: a page's main area follows the canvas, a header and a KPI
    row keep their pixels.
    """
    rows_by_edge: dict[tuple[float, float], list[Region]] = {}
    for r in layout.regions:
        rows_by_edge.setdefault((r.rect.y, r.rect.height), []).append(r)
    edges = sorted(rows_by_edge)
    for upper, lower in pairwise(edges):
        if upper[0] + upper[1] > lower[0]:
            a, b = rows_by_edge[upper][0], rows_by_edge[lower][0]
            raise LayoutError(f"layout {layout.name!r}: regions {a.key} and {b.key} overlap "
                              "vertically without sharing a row, so they don't form rows (a region "
                              "spanning several rows, such as a side panel, has no rows form)")
    shape: list[tuple[str, float, int]] = []
    for edge in edges:
        regions = rows_by_edge[edge]
        roles = sorted({r.role for r in regions})
        if len(roles) > 1:
            raise LayoutError(f"layout {layout.name!r}: the row at y={edge[0]:g} mixes roles "
                              f"({', '.join(roles)}); a row holds one role")
        widths = sorted({r.rect.width for r in regions})
        if len(widths) > 1:
            raise LayoutError(f"layout {layout.name!r}: the row at y={edge[0]:g} has columns of "
                              f"different widths ({', '.join(f'{w:g}' for w in widths)}); a row's "
                              "columns are equal")
        if any(not float(v).is_integer() for v in (edge[1], *widths)):
            raise LayoutError(f"layout {layout.name!r}: the row at y={edge[0]:g} isn't whole pixels")
        shape.append((roles[0], edge[1], len(regions)))
    if len(shape) > MAX_CONVERT_ROWS:
        raise LayoutError(f"layout {layout.name!r}: {len(shape)} rows; at most {MAX_CONVERT_ROWS} "
                          "are converted")

    want = [(r.key, r.rect) for r in layout.regions]
    best: tuple[tuple[int, float], tuple[Row, ...], Layout] | None = None
    closest: Layout | None = None
    for mask in range(1 << len(shape)):
        rows = tuple(Row(role, None if mask >> i & 1 else int(h), n)
                     for i, (role, h, n) in enumerate(shape))
        try:
            got = resolve(layout.name, rows, frame, layout.source)
        except LayoutError:
            continue
        if [(r.key, r.rect) for r in got.regions] == want:
            score = (mask.bit_count(), sum(h for i, (_, h, _) in enumerate(shape) if mask >> i & 1))
            if best is None or score > best[0]:
                best = (score, rows, got)
        elif mask == 0:
            closest = got
    if best is not None:
        return best[1], best[2]
    reason = ""
    if closest is not None:
        diff = next(((a, b) for a, b in zip(layout.regions, closest.regions)
                     if (a.key, a.rect) != (b.key, b.rect)), None)
        if diff:
            reason = (f": {_region_text(diff[0])} is drawn there, but as rows it would be "
                      f"{_region_text(diff[1])}")
    raise LayoutError(f"layout {layout.name!r} can't be written as rows that reproduce it exactly "
                      f"on its {layout.width}x{layout.height} canvas with grid {frame.grid}, margin "
                      f"{frame.margin} and gutter {frame.gutter}{reason}. Rows give equal columns "
                      "with equal gaps filling the width, one gutter between rows; keep this "
                      "layout in the fixed form or redraw it as rows")


def rows_text(name: str, rows: tuple[Row, ...], comments: str = "") -> str:
    """A rows layout file, laid out like the shipped ones. ``comments`` (the original file's
    leading comment lines) go first, unchanged."""
    width = max(len(r.role) for r in rows) + 1
    lines = [f"name: {name}", "rows:"]
    for r in rows:
        height = FILL if r.height is None else str(r.height)
        cols = f", columns: {r.columns}" if r.columns != 1 else ""
        if not r.visual:
            visual = ""
        elif len(set(r.visual)) == 1:
            visual = f", visual: {r.visual[0]}"
        else:
            visual = f", visual: [{', '.join(r.visual)}]"
        lines.append(f"  - {{ role: {r.role + ',':<{width}} height: {height}{cols}{visual} }}")
    return comments + "\n".join(lines) + "\n"
