"""`bp new layout NAME --row ...` (``run_new``): write a rows layout from its rows alone.
`bp new layout NAME --from FILE` (``run_from``): rewrite a fixed-coordinate layout as rows.

A layout written before rows layouts states every region's pixels for one canvas
(``canvas:`` + ``regions:``). ``--from`` rewrites it as rows (``layouts.to_rows``) **only when the
rows reproduce every region exactly** on the layout's own canvas, with the guidelines' grid,
margin and gutter. So a page built from the rewritten file is the same page, and from then on the
layout follows the guidelines' canvas. A layout that rows can't reproduce (unequal columns, a
region spanning rows, gaps other than the rows rule gives) is refused with the first region that
would move, and nothing is written. The new file keeps the old one's leading comment lines;
comments inside the old ``regions:`` list are not carried over (they describe pixels that are
gone). NAME may be the old file's own name: that rewrites it in place, the one overwrite
``bp new`` allows.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from blueprint import guidelines, layouts, scaffold
from blueprint.slots import contracts


def _comments(text: str) -> str:
    """The file's leading comment (and blank) lines, kept as written."""
    lines = []
    for line in text.splitlines(keepends=True):
        if line.strip() and not line.lstrip().startswith("#"):
            break
        lines.append(line)
    while lines and not lines[-1].strip():
        lines.pop()
    return "".join(lines)


def convert(path: Path, spacing: guidelines.Spacing, name: str | None = None) -> tuple[str, str]:
    """(the rows layout's file text, named ``name`` or the old layout's own, and what happened).
    Raises LayoutError when the file is already rows or rows can't reproduce it."""
    text = path.read_bytes().decode("utf-8-sig")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise layouts.LayoutError(f"{path}: {exc}") from exc
    if isinstance(data, dict) and "rows" in data:
        raise layouts.LayoutError(f"{path} is already a rows layout; nothing to convert")
    layout = layouts.parse(data, str(path), expected_name=path.stem)
    frame = layouts.Frame(layout.width, layout.height, spacing.grid, spacing.margin, spacing.gutter)
    rows, _ = layouts.to_rows(layout, frame)
    fills = [f"{r.role}" for r in rows if r.height is None]
    what = (f"{len(rows)} row(s), {len(layout.regions)} region(s) identical at "
            f"{layout.width}x{layout.height}; " + (f"fill: {', '.join(fills)}" if fills else "no fill rows"))
    return layouts.rows_text(name or layout.name, rows, _comments(text)), what


def _target(item: Path, search_path: tuple[Path, ...]) -> Path:
    """Where `new` writes: a path ending in .yaml as given, a bare name into the first
    directory on layouts.search_path (so `bp apply` finds it by name)."""
    if item.suffix == ".yaml":
        return item
    if item.name != str(item):
        raise scaffold.ScaffoldError(f"{item}: give a layout name, or a path ending in .yaml")
    if not search_path:
        raise scaffold.ScaffoldError(f"layout {item.name!r}: layouts.search_path is empty, so there "
                                     "is no folder to put it in. Set layouts.search_path in the "
                                     "guidelines, or give a path ending in .yaml")
    return search_path[0] / f"{item.name}.yaml"


def _shown(path: Path) -> str:
    """``path`` as the user would write it: relative to the working folder when inside it (the
    search path is absolute, and output must not depend on where the folder sits)."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(path)


def run_new(args: argparse.Namespace) -> int:
    """Write a rows layout from ``--row`` values, after resolving it against the guidelines in
    force: a layout that doesn't fit the canvas, or that `apply` would refuse, isn't written. The
    file's name is its ``name:``, and a bare name goes into ``layouts.search_path``, which are
    the two things a hand-written layout most often gets wrong."""
    if not getattr(args, "rows", None):
        raise scaffold.ScaffoldError(f"`bp new layout` needs its rows: --row {scaffold.ROW_SYNTAX} "
                                     "(or --from a fixed-coordinate layout file)")
    rules = guidelines.load(args.guidelines, None, guidelines.overrides_from(args.overrides),
                            visuals=getattr(args, "visuals", None) or ())
    search_path = rules.layouts.search_path
    path = _target(args.target, search_path)
    name = path.stem
    if path.exists():
        raise scaffold.ScaffoldError(f"{_shown(path)} exists; nothing was written. Edit it, or choose "
                                     "another name")
    on_path = [d / f"{name}.yaml" for d in search_path if (d / f"{name}.yaml").is_file()]
    if on_path:
        raise scaffold.ScaffoldError(f"layout {name!r} already exists at {_shown(on_path[0])}; nothing was "
                                     "written. Edit it, or choose another name")
    rows = tuple(scaffold.parse_row(r) for r in args.rows)
    known = contracts(rules.visuals)
    unknown = scaffold.unknown_visuals([v for r in rows for v in r.visual], known)
    if unknown:
        raise scaffold.ScaffoldError(f"--row: unknown visual type(s) {', '.join(unknown)} "
                                     f"(known: {', '.join(sorted(known))})")
    text = layouts.rows_text(name, rows, "# Written by `bp new layout`. Rows only: the guidelines "
                                         "give it pixels.\n")
    layout = layouts.parse(yaml.safe_load(text), str(path), expected_name=name,
                           frame=layouts.Frame.of(rules))
    problems = layouts.conflicts(layout, rules.spacing.grid, rules.spacing.margin,
                                 rules.spacing.gutter)
    if problems:
        raise layouts.LayoutError(f"layout {name!r} breaks the guidelines; nothing was written:\n  "
                                  + "\n  ".join(problems))
    print(text, end="")
    print(f"\nRegions at {layout.width}x{layout.height}:")
    for r in layout.regions:
        hint = f"  visual {r.visual}" if r.visual else ""
        print(f"  {r.key:<12} {r.rect.x:g},{r.rect.y:g} {r.rect.width:g}x{r.rect.height:g}{hint}")
    for note in (*layout.notes, *layouts.cramped(layout)):
        print(f"note: {note}")
    if path.parent.resolve() not in {d.resolve() for d in search_path}:
        print(f"note: {_shown(path.parent)} is not on layouts.search_path, so `bp apply` won't find "
              f"layout {name!r} until it is")
    if args.dry_run:
        print("Dry run: nothing was written.")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))  # bytes: the same file on Windows (no CRLF)
    print(f"Wrote {_shown(path)}. Next: bp new spec pages/<page>.yaml --layout {name}")
    return 0


def run_from(args: argparse.Namespace) -> int:
    """Write the rows form of the fixed-coordinate layout in ``--from``, as layout NAME. Never
    overwrites, except NAME resolving to the ``--from`` file itself (an in-place rewrite)."""
    rules = guidelines.load(args.guidelines, None, guidelines.overrides_from(args.overrides))
    source: Path = args.source
    path = _target(args.target, rules.layouts.search_path)
    in_place = path.exists() and path.resolve() == source.resolve()
    if path.exists() and not in_place:
        raise scaffold.ScaffoldError(f"{_shown(path)} exists; nothing was written. Choose another "
                                     "name, or give the --from file's own name to rewrite it")
    try:
        text, what = convert(source, rules.spacing, path.stem)
    except layouts.LayoutError as exc:
        raise layouts.LayoutError(f"{exc}\nNothing was written. A layout is checked against the "
                                  "guidelines' grid, margin and gutter: if it was drawn for other "
                                  "spacing, pass that with --set (e.g. --set spacing.gutter=16)") from exc
    print(f"{_shown(source)} -> {_shown(path)}: {what}")
    if args.dry_run:
        print(f"\n{text}", end="")
        print("\nDry run: nothing was written.")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    print(f"Wrote {_shown(path)}. Its leading comments were kept as written: check any that "
          "describe pixels.")
    return 0
