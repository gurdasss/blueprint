"""Named layouts (data, not code) and placing a page spec's visuals into their regions.

A layout is ``<search path>/<name>.yaml``, written as rows:

    rows:
      - { role: header }
      - { role: kpi-row, columns: 3 }
      - { role: main,    columns: 3, visual: [line, column, table] }

``name`` is optional: it is the file name, and if written it must equal it. A row's ``height``
is optional: left out, it is the guidelines' ``layouts.row_heights`` for the row's role
(Blueprint's defaults: header 64, kpi-row 160), and ``fill`` for a role not listed there.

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
- ``columns: N``: a row's columns are equal, and so are the gaps between them; every edge is on
  the grid, each gap is at least the gutter, and the columns are the widest that fill the row
  exactly. A gap wider than the gutter is how equal columns fill the width (3 columns of 400
  with 24px gaps on 1248px).
- ``columns: [48, fill]``: one width per column, pixels or ``fill``, at least one ``fill``.
  Gaps are the gutter (rounded up to the grid). A pixel width is a minimum rounded up to the
  grid (noted), as a row height is; ``fill`` columns share what is left equally, each rounded
  down to the grid, and the last ``fill`` column takes the remainder (less than one grid step
  per ``fill`` column), so the row still fills the content width exactly. This is how a header
  holds an icon beside its title.
- Regions are numbered ``<role>#<n>`` top to bottom, left to right.

Visuals fill regions **in declaration order**: each takes the next unused region whose role
matches the visual's role: its spec's ``region:`` if it has one, else its type's region (from
its slot contract). Running out of regions is an error, never a
reflow. ``blueprint: ignore`` visuals take no region. A region left with no visual leaves a gap
on the page; ``bp apply`` warns and names layouts that fit (:func:`unused`), but never stretches
other regions into it.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from blueprint.model import Rect
from blueprint.slots import Contract, Needs, box_text, contracts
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
    # False: its row left `height` out and took layouts.row_heights (what a size message names as
    # the fix). Not part of equality: the same rectangle is the same region.
    height_stated: bool = field(default=True, compare=False)


@dataclass(frozen=True)
class Layout:
    name: str
    width: int
    height: int
    regions: tuple[Region, ...]
    source: str = ""
    notes: tuple[str, ...] = ()  # what resolving it decided that the client should hear


@dataclass(frozen=True)
class Frame:
    """What a rows layout takes from the guidelines: the canvas and the spacing."""
    width: int | None
    height: int | None
    grid: int
    margin: int
    gutter: int
    # A row's height when its layout leaves ``height`` out, by role (``layouts.row_heights``):
    # pixels, or None for fill. None here: Blueprint's own, from defaults.yaml.
    row_heights: tuple[tuple[str, int | None], ...] | None = None

    def height_for(self, role: str) -> int | None:
        """The height of a row of ``role`` whose layout doesn't state one (None: fill)."""
        heights = dict(self.row_heights if self.row_heights is not None else _builtin_row_heights())
        return heights.get(role)

    @classmethod
    def of(cls, rules: Any, *, tooltip: bool = False) -> Frame:
        """The frame a :class:`blueprint.guidelines.Guidelines` gives (no import: no cycle): its
        canvas, or for a tooltip page its ``canvas.tooltip``, with the same spacing."""
        c = rules.canvas
        w, h = (c.tooltip_width, c.tooltip_height) if tooltip else (c.width, c.height)
        return cls(w, h, rules.spacing.grid, rules.spacing.margin, rules.spacing.gutter,
                   rules.layouts.row_heights)


def _builtin_row_heights() -> tuple[tuple[str, int | None], ...]:
    from blueprint import guidelines  # guidelines never imports layouts: no cycle
    return guidelines.builtin().layouts.row_heights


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
    """Load a layout and resolve it against ``frame`` (:meth:`Frame.of` the guidelines in force)."""
    path = find(name, search_path)
    try:
        data = yaml.safe_load(path.read_bytes())  # bytes: PyYAML detects UTF-8, BOM and UTF-16
    except (OSError, yaml.YAMLError) as exc:
        raise LayoutError(f"{path}: {exc}") from exc
    return parse(data, str(path), expected_name=name, frame=frame)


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
    # One width per column (pixels, or None for fill) for ``columns: [48, fill]``; empty: the
    # ``columns`` are equal.
    widths: tuple[int | None, ...] = ()
    # False: the layout left ``height`` out and it came from ``layouts.row_heights`` (a file
    # written back leaves it out too, so it keeps following the guidelines).
    stated: bool = True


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
    name = data.get("name", expected_name)
    if not isinstance(name, str) or (expected_name is not None and name != expected_name):
        problems.append(f"name: must be {expected_name!r} (the file name), or left out" if expected_name
                        else "name: required")
    return _parse_rows(data, name, problems, source, frame)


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
            problems.append(f"{at}: needs a role, and optionally height, columns and visual")
            continue
        unknown = sorted(set(r) - set(ROW_KEYS), key=str)
        if unknown:
            problems.append(f"{at} ({r['role']}): unknown key(s) {', '.join(map(str, unknown))}; "
                            f"a row takes {', '.join(ROW_KEYS)}")
        stated = "height" in r  # left out: the guidelines' height for the role (frame None: refused below)
        height = r.get("height") if stated else (frame and frame.height_for(r["role"])) or FILL
        if height != FILL and not (isinstance(height, int) and not isinstance(height, bool)
                                   and height > 0):
            problems.append(f"{at} ({r['role']}): height must be pixels (an integer > 0) or "
                            f"{FILL!r}")
            continue
        columns, widths = r.get("columns", 1), ()
        if isinstance(columns, list):
            ok = columns and all(c == FILL or (isinstance(c, int) and not isinstance(c, bool) and c > 0)
                                 for c in columns)
            if not ok or FILL not in columns:
                problems.append(f"{at} ({r['role']}): a list of columns is one width per column, "
                                f"pixels or {FILL!r}, with at least one {FILL!r} (the row fills the "
                                "content width), e.g. [48, fill]")
                continue
            widths = tuple(None if c == FILL else c for c in columns)
            columns = len(widths)
        elif not (isinstance(columns, int) and not isinstance(columns, bool) and columns > 0):
            problems.append(f"{at} ({r['role']}): columns must be an integer > 0, or a list of "
                            f"widths (pixels or {FILL!r}), e.g. [48, fill]")
            continue
        visual = _row_visual(r.get("visual"), columns)
        if visual is None:
            problems.append(f"{at} ({r['role']}): visual must be one visual type, or a list of "
                            f"{columns} (one per column)")
            continue
        rows.append(Row(r["role"], None if height == FILL else height, columns, visual, widths=widths,
                        stated=stated))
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


def _widths(span: int, widths: tuple[int | None, ...], gap: int, grid: int) -> list[int] | None:
    """Columns of the given widths (pixels already on the grid, None for fill) one ``gap``
    apart, filling ``span`` exactly: fills share the rest, rounded down, the last one taking
    the remainder. None if a fill column would be under a grid cell."""
    fills = sum(w is None for w in widths)
    room = span - sum(w for w in widths if w is not None) - gap * (len(widths) - 1)
    each = _down(room // fills, grid) if room > 0 else 0
    if each < grid:
        return None
    last = max(i for i, w in enumerate(widths) if w is None)
    out = [w if w is not None else each for w in widths]
    out[last] += room - each * fills
    return out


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
    narrow = [f"{r.role} {w} -> {_up(w, grid)}" for r in rows for w in r.widths
              if w is not None and w % grid]
    if narrow:
        notes.append(f"layout {name!r}: fixed column widths rounded up to the {grid}px grid "
                     f"({', '.join(narrow)})")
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
        if row.widths:
            sizes = _widths(right - start, tuple(None if w is None else _up(w, grid) for w in row.widths),
                            gap, grid)
            if sizes is None:
                raise LayoutError(f"{fail}: {row.role} columns {list(row.widths)} leave no room for "
                                  f"a {FILL} column in {right - start}px")
            col_gap = gap
        else:
            cols = _columns(right - start, row.columns, gap, grid)
            if cols is None:
                raise LayoutError(f"{fail}: {row.columns} {row.role} columns don't fit in "
                                  f"{right - start}px")
            sizes, col_gap = [cols[0]] * row.columns, cols[1]
        x = start
        for c in range(row.columns):
            per_role[row.role] = per_role.get(row.role, 0) + 1
            rect = Rect(x, y, sizes[c], height)
            x += sizes[c] + col_gap
            regions.append(Region(row.role, rect, f"{row.role}#{per_role[row.role]}",
                                  row.visual[c] if row.visual else None, row.stated))
        y += height + gap
    if w - right != frame.margin:
        notes.append(f"layout {name!r}: the right margin is {w - right}px, not {frame.margin}px: "
                     f"{w} - 2x{frame.margin} isn't a multiple of the {grid}px grid")
    end = y - gap
    if fills and h - end != frame.margin:
        notes.append(f"layout {name!r}: the bottom margin is {h - end}px, not {frame.margin}px, "
                     f"to keep every row on the {grid}px grid")
    return Layout(name, w, h, tuple(regions), source, notes=tuple(notes))


# A `kpi-row` region shorter than this clips what the visuals meant for it draw: measured on the
# Desktop bridge (2026-11-10 screenshots), where a 120px row cut off a KPI visual's goal line and
# a titled card's label. Every shipped layout is 160px for that reason. A warning, never a
# refusal: probes 9, 14, 17 and 19 built `standard-4-up` at 120px and Desktop saved those reports,
# so `tests/pinned-layouts/` still re-applies them and must keep working.
KPI_ROW_MIN_HEIGHT = 160
KPI_ROW_ROLE = "kpi-row"


def cramped(layout: Layout) -> list[str]:
    """Regions too small for what their role holds — a warning for the layout's author.

    Nothing here refuses the layout: the guidelines say nothing about region heights, and a report
    Desktop has already saved may use a shorter row.
    """
    return [f"region {r.key} is {r.rect.height:g}px high, under {KPI_ROW_MIN_HEIGHT}px: Desktop "
            "clips a KPI visual's goal line and a titled card's label at that height (measured), "
            f"so a {KPI_ROW_ROLE} region wants {KPI_ROW_MIN_HEIGHT}px or more"
            for r in layout.regions
            if r.role == KPI_ROW_ROLE and r.rect.height < KPI_ROW_MIN_HEIGHT]


PROVISIONAL = ("provisional: not yet measured in Desktop (scripts/probe_size_floors.py measures it)")


def floor_message(what: str, width: float, height: float, contract: Any, which: str,
                  role: str | None = None, stated: bool | None = None,
                  needs: Needs | None = None) -> str:
    """Why ``what`` (a visual, ``width`` x ``height``) is under its type's ``which`` floor
    (``comfortable`` or ``hard``), and how to fix it: a taller row, fewer columns, or another
    layout. ``role``: the region role it was placed in (None: unknown). ``stated``: whether that
    row writes its own ``height:`` (True), takes layouts.row_heights (False), or unknown (None:
    `check` reads a report, not the layout file), so the message names only a fix that works.
    ``needs``: what this visual's own fields need, where that is above the comfortable floor."""
    floor = contract.min_size
    w, h = getattr(floor, which)
    counted = needs is not None and which == "comfortable" and bool(needs.fields)
    if counted:
        w, h = needs.box
        # the floor's own reason too, when the visual is under the floor whatever its fields
        whys = [needs.why] + ([floor.why] if floor.short(width, height, which) else [])
        size, why = f"at least about {box_text(w, h)}", "; ".join(filter(None, whys))
    article = "an" if contract.type[0] in "aeiou" else "a"
    if counted:
        say = (f"{what} is {width:g}x{height:g}; {article} {contract.type} needs {size} for "
               f"{needs.fields}" + (f" ({why})" if why else ""))
    else:
        say = (f"{what} is {width:g}x{height:g}; {article} {contract.type} needs at least {floor.text(which)}"
               + (f" ({floor.why})" if floor.why and which == "comfortable" else ""))
    fixes = []
    if h is not None and height < h:
        where = ("its `height:` in the layout" if stated else
                 f"layouts.row_heights.{role} in the guidelines, or a `height:` on the row"
                 if stated is False else "in the layout")
        fixes.append(f"a taller {role} row ({where})" if role else "more height")
    if w is not None and width < w:
        fixes.append(f"fewer columns in the {role} row, or fewer {role} visuals" if role
                     else "more width")
    if counted:
        fixes.append(f"fewer fields in `{needs.slot}`")
    fix = ("; use " + " or ".join(fixes) + ", or a different layout" if role else
           f"; use {' or '.join(fixes)}" if counted else "")
    return say + fix + (f" [{PROVISIONAL}]" if floor.provisional else "")


def size_problem(what: str, width: float, height: float, contract: Contract,
                 fields: Mapping[str, Sequence[Any]], options: Mapping[str, Collection[str]],
                 role: str | None = None, stated: bool | None = None) -> tuple[str, str] | None:
    """What is wrong with this visual's size: ("hard", message), ("comfortable", message) or None.
    The one definition `apply` and `check` share. ``fields`` and ``options``: Contract.needs."""
    floor = contract.min_size
    if floor is None:
        return None
    if floor.short(width, height, "hard"):
        return "hard", floor_message(what, width, height, contract, "hard", role, stated)
    needs = contract.needs(fields, options, width)
    w, h = needs.box
    if (w is not None and width < w) or (h is not None and height < h):
        return "comfortable", floor_message(what, width, height, contract, "comfortable", role,
                                            stated, needs)
    return None


def size_problems(placements: list[Placement], visual_dirs: tuple[Path, ...] = (),
                  fields: Mapping[str, Mapping[str, Sequence[Any]]] | None = None,
                  options: Mapping[str, Mapping[str, Collection[str]]] | None = None,
                  ) -> tuple[list[str], list[str]]:
    """Each placed visual against its type's ``min_size``: (under a hard floor, which `apply`
    refuses; under what it needs, a warning). ``fields``: visual id -> query role -> bound fields;
    ``options``: visual id -> options the report already sets, which the spec's own override."""
    known = contracts(visual_dirs)
    hard, soft = [], []
    for p in placements:
        contract = known[p.visual.type]
        r = p.region.rect
        what = f"{p.visual.id} ({p.visual.type}) in region {p.region.key}"
        set_here = {**(options or {}).get(p.visual.id, {}),
                    **{name: (value,) for name, value in p.visual.options.items()}}
        if found := size_problem(what, r.width, r.height, contract, (fields or {}).get(p.visual.id, {}),
                                 set_here, p.region.role, p.region.height_stated):
            (hard if found[0] == "hard" else soft).append(found[1])
    return hard, soft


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
        if role is None:
            problems.append(f"visuals[{v.index}] ({v.type}): a {v.type} has no region of its own; "
                            f"say where it goes with region: (layout {layout.name!r} has "
                            f"{', '.join(roles)})")
            continue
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


def rows_text(name: str, rows: tuple[Row, ...], comments: str = "") -> str:
    """A rows layout file, laid out like the shipped ones. ``comments`` (the original file's
    leading comment lines) go first, unchanged. A height the layout left out
    (:attr:`Row.stated`) stays out, so the file keeps following ``layouts.row_heights``."""
    width = max(len(r.role) for r in rows) + 1
    lines = [f"name: {name}", "rows:"]
    for r in rows:
        parts = [f"height: {FILL if r.height is None else r.height}"] if r.stated else []
        if r.widths:
            parts.append(f"columns: [{', '.join(FILL if w is None else str(w) for w in r.widths)}]")
        elif r.columns != 1:
            parts.append(f"columns: {r.columns}")
        if len(set(r.visual)) == 1:
            parts.append(f"visual: {r.visual[0]}")
        elif r.visual:
            parts.append(f"visual: [{', '.join(r.visual)}]")
        role = f"{r.role + ',':<{width}} {', '.join(parts)}" if parts else r.role
        lines.append(f"  - {{ role: {role} }}")
    return comments + "\n".join(lines) + "\n"
