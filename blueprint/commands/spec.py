"""`bp spec new <out.yaml> [--layout NAME] [--page TITLE]`: write a page spec skeleton.

The skeleton has one visual per region of the layout, in region order, with the layout's
suggested types (``blueprint.scaffold`` says how a type is chosen) and every required slot left
empty. So the writer only fills in fields, titles and any options, and changes a type where the
data calls for another; ``bp apply`` refuses the skeleton until every empty value is filled.

The file's name is the spec's id (as for any spec). Nothing is overwritten. The skeleton is also
printed, so an agent has it without reading the file back.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from blueprint import guidelines, layouts, scaffold
from blueprint.slots import contracts

ACTIONS = ("new",)


def _title(path: Path) -> str:
    """A page name from the file name: sales-overview.yaml -> Sales Overview."""
    words = re.split(r"[-_\s]+", path.stem.strip("-_ "))
    return " ".join(w[:1].upper() + w[1:] for w in words if w) or "Page"


def run(args: argparse.Namespace) -> int:
    path: Path = args.out
    if path.suffix != ".yaml":
        raise scaffold.ScaffoldError(f"{path}: a page spec is a .yaml file (its name is the spec id)")
    if path.exists():
        raise scaffold.ScaffoldError(f"{path} exists; nothing was written. Edit it, or choose "
                                     "another name")
    rules = guidelines.load(args.guidelines, None, guidelines.overrides_from(args.overrides),
                            visuals=getattr(args, "visuals", None) or ())
    name = args.layout or rules.layouts.default
    if not name:
        available = layouts.available(rules.layouts.search_path)
        raise scaffold.ScaffoldError("which layout? Pass --layout (the guidelines set no "
                                     "layouts.default); available: "
                                     + (", ".join(available) or "none on layouts.search_path"))
    layout = layouts.load(name, rules.layouts.search_path, layouts.Frame.of(rules))
    known = contracts(rules.visuals)
    unknown = scaffold.unknown_visuals([r.visual for r in layout.regions if r.visual], known)
    if unknown:
        raise scaffold.ScaffoldError(f"layout {name!r} suggests unknown visual type(s) "
                                     f"{', '.join(unknown)} (known: {', '.join(sorted(known))})")
    text = scaffold.page_text(args.page or _title(path), layout, known)
    print(text, end="")
    open_types = sum(scaffold.default_type(r.role, r.visual, known) is None for r in layout.regions)
    if open_types:
        print(f"note: {open_types} visual(s) have no type yet: layout {name!r} suggests none for "
              "their row (a row's `visual:` would)")
    if args.dry_run:
        print("Dry run: nothing was written.")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))  # bytes: the same file on Windows (no CRLF)
    print(f"Wrote {path}. Fill the empty values, then: bp apply {path} --report <report>")
    return 0
