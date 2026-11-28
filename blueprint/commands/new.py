"""`bp new project|spec|layout TARGET`: write the files Blueprint reads, to fill in rather than
write from scratch. It never touches a report and never overwrites a file.

- ``project DIR``: the starter set, guidelines + layouts + a page spec (``init.py``);
- ``spec FILE --layout NAME``: a page spec skeleton, one visual per region (``spec.py``);
- ``layout NAME --row ...``: a rows layout from its rows (``layout.run_new``);
- ``layout NAME --from FILE``: a fixed-coordinate layout rewritten as rows, only where the rows
  reproduce every region (``layout.run_from``).
"""

from __future__ import annotations

import argparse

from blueprint.commands import init as init_cmd
from blueprint.commands import layout as layout_cmd
from blueprint.commands import spec as spec_cmd
from blueprint.scaffold import ScaffoldError

KINDS = ("project", "spec", "layout")
# Each flag belongs to one kind: a flag given with another is refused, not ignored.
FLAGS = {"layout": "spec", "page": "spec", "rows": "layout", "source": "layout"}
FLAG_NAMES = {"layout": "--layout", "page": "--page", "rows": "--row", "source": "--from"}


def run(args: argparse.Namespace) -> int:
    wrong = [FLAG_NAMES[dest] for dest, kind in FLAGS.items()
             if getattr(args, dest, None) and kind != args.kind]
    if wrong:
        raise ScaffoldError(f"{', '.join(wrong)} is for `bp new "
                            f"{FLAGS[next(d for d, n in FLAG_NAMES.items() if n == wrong[0])]}`, "
                            f"not `bp new {args.kind}`")
    if args.kind == "project":
        given = [f for f, on in (("--guidelines", args.guidelines), ("--set", args.overrides),
                                 ("--visuals", getattr(args, "visuals", None))) if on]
        if given:
            raise ScaffoldError(f"{', '.join(given)} is not for `bp new project`: it copies the "
                                "starter guidelines rather than reading any")
        if args.dry_run:
            raise ScaffoldError("`bp new project` has no --dry-run: it only writes into a folder "
                                "that has none of its files")
        args.dir = args.target
        return init_cmd.run(args)
    if args.kind == "spec":
        args.out = args.target
        return spec_cmd.run(args)
    if args.rows and args.source:
        raise ScaffoldError("`bp new layout` takes --row (a new layout) or --from (an existing "
                            "fixed-coordinate one), not both")
    if args.source:
        return layout_cmd.run_from(args)
    return layout_cmd.run_new(args)
