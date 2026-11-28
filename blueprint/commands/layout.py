"""`bp layout convert <file or folder>...`: rewrite fixed-coordinate layouts as rows layouts.
`bp layout new <name> --row ...`: write a new rows layout from its rows alone (see ``run_new``).

A layout written before rows layouts states every region's pixels for one canvas
(``canvas:`` + ``regions:``). This rewrites it as rows (``layouts.to_rows``) **only when the rows
reproduce every region exactly** on the layout's own canvas, with the guidelines' grid, margin and
gutter. So a page built from the converted file is the same page, and from then on the layout
follows the guidelines' canvas. A layout that rows can't reproduce (unequal columns, a region
spanning rows, gaps other than the rows rule gives) is refused with the first region that would
move, and left as it is.

Every file is checked first; if any is refused, nothing is written (as `bp apply`). A file that is
already rows is left alone. The file keeps its name and its leading comment lines; comments
inside the old ``regions:`` list are not carried over (they describe pixels that are gone).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from blueprint import guidelines, layouts, scaffold
from blueprint.slots import contracts

ACTIONS = ("convert", "new")


def _files(items: list[Path]) -> list[Path]:
    out: list[Path] = []
    for item in items:
        if item.is_dir():
            out.extend(sorted(item.glob("*.yaml")))
        else:
            out.append(item)
    seen: set[Path] = set()
    return [p for p in out if not (p.resolve() in seen or seen.add(p.resolve()))]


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


def convert(path: Path, spacing: guidelines.Spacing) -> tuple[str | None, str]:
    """(new file text or None when there is nothing to do, what happened)."""
    text = path.read_bytes().decode("utf-8-sig")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise layouts.LayoutError(f"{path}: {exc}") from exc
    if isinstance(data, dict) and "rows" in data:
        return None, "already rows"
    layout = layouts.parse(data, str(path), expected_name=path.stem)
    frame = layouts.Frame(layout.width, layout.height, spacing.grid, spacing.margin, spacing.gutter)
    rows, _ = layouts.to_rows(layout, frame)
    fills = [f"{r.role}" for r in rows if r.height is None]
    what = (f"{len(rows)} row(s), {len(layout.regions)} region(s) identical at "
            f"{layout.width}x{layout.height}; " + (f"fill: {', '.join(fills)}" if fills else "no fill rows"))
    return layouts.rows_text(layout.name, rows, _comments(text)), what


def run(args: argparse.Namespace) -> int:
    if args.action == "new":
        return run_new(args)
    if getattr(args, "rows", None):
        print("bp: error: --row is for `bp layout new`; convert reads the rows from the file",
              file=sys.stderr)
        return 2
    rules = guidelines.load(args.guidelines, None, guidelines.overrides_from(args.overrides))
    paths = _files(args.layouts)
    if not paths:
        print("bp: error: no layout files given (a folder needs *.yaml files)", file=sys.stderr)
        return 2
    planned: list[tuple[Path, str]] = []
    problems: list[str] = []
    for path in paths:
        try:
            new, what = convert(path, rules.spacing)
        except layouts.LayoutError as exc:
            problems.append(str(exc))
            continue
        print(f"{'C' if new else '='} {path}\n    {what}")
        if new:
            planned.append((path, new))
    if problems:
        print(f"bp: error: {len(problems)} layout(s) can't be converted; nothing was written:\n  "
              + "\n  ".join(problems)
              + "\nA layout is checked against the guidelines' grid, margin and gutter. If it was "
              "drawn for other spacing, pass that with --set (e.g. --set spacing.gutter=16).",
              file=sys.stderr)
        return 1
    if args.dry_run:
        for path, new in planned:
            print(f"\n--- {path} (would become)\n{new}", end="")
        print("\nDry run: nothing was written.")
        return 0
    for path, new in planned:
        path.write_text(new, encoding="utf-8")
    print(f"\nConverted {len(planned)} layout(s). Their leading comments were kept as written: "
          "check any that describe pixels." if planned else "\nNothing to convert.")
    return 0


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
    if len(args.layouts) != 1:
        raise scaffold.ScaffoldError("`bp layout new` takes one layout name")
    if not getattr(args, "rows", None):
        raise scaffold.ScaffoldError(f"`bp layout new` needs its rows: --row {scaffold.ROW_SYNTAX}")
    rules = guidelines.load(args.guidelines, None, guidelines.overrides_from(args.overrides),
                            visuals=getattr(args, "visuals", None) or ())
    search_path = rules.layouts.search_path
    path = _target(args.layouts[0], search_path)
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
    text = layouts.rows_text(name, rows, "# Written by `bp layout new`. Rows only: the guidelines "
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
    print(f"Wrote {_shown(path)}. Next: bp spec new pages/<page>.yaml --layout {name}")
    return 0
