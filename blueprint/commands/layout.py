"""`bp layout convert <file or folder>...`: rewrite fixed-coordinate layouts as rows layouts.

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

from blueprint import guidelines, layouts

ACTIONS = ("convert",)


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
