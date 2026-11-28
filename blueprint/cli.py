"""`bp` command-line entry point. Argument parsing only; the work happens in the commands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from blueprint import __version__
from blueprint.commands import apply as apply_cmd
from blueprint.commands import check as check_cmd
from blueprint.commands import describe as describe_cmd
from blueprint.commands import init as init_cmd
from blueprint.commands import new as new_cmd
from blueprint.commands.snap import SnapError
from blueprint.guidelines import GuidelinesError
from blueprint.layouts import LayoutError
from blueprint.pbir.reader import ReportFormatError
from blueprint.pbir.registry import RegistryError
from blueprint.pbir.semantic import ModelError
from blueprint.pbir.theme import ThemeError
from blueprint.pbir.writer import WriteError
from blueprint.scaffold import ROW_SYNTAX, ScaffoldError
from blueprint.slots import ContractError
from blueprint.spec import SpecError

REPORT_HELP = "a .Report folder, a .pbip file, or a folder containing one .Report"
VISUALS_HELP = ("try a directory of your own visual contracts for this run, e.g. ./my-visuals "
                "(repeatable; added to extensions.custom_visuals.search_path, which is where a "
                "lasting opt-in belongs)")
SET_HELP = ("override one guidelines key for this run, e.g. --set spacing.grid=8 "
            "(repeatable; the key is a dotted path, the value is read as YAML)")


def _guideline_flags(p: argparse.ArgumentParser, *, visuals: bool = True) -> None:
    """The flags every command that loads guidelines takes: the file, layer-4 overrides, and
    (where contracts are read) extra visual directories."""
    p.add_argument("--guidelines", type=Path,
                   help="guidelines file (default: $BLUEPRINT_GUIDELINES)")
    p.add_argument("--set", dest="overrides", action="append", metavar="KEY=VALUE", help=SET_HELP)
    # Retired: it was the only key with a flag, so layer 4 existed for one key on two commands.
    p.add_argument("--grid", type=int, help=argparse.SUPPRESS)
    if visuals:
        p.add_argument("--visuals", type=Path, action="append", metavar="DIR", help=VISUALS_HELP)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bp", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("describe", help="read: what a page spec can use (syntax, visual types, "
                                        "layouts, guideline limits) and, with --report, the model's "
                                        "fields and every page's visuals (read-only)")
    p.add_argument("--report", type=Path, help=REPORT_HELP + "; adds its model fields and pages")
    _guideline_flags(p)
    p.add_argument("--section", action="append", choices=describe_cmd.SECTIONS, metavar="NAME",
                   help="only this part (repeatable): " + ", ".join(describe_cmd.SECTIONS)
                        + " (model and pages need --report)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=describe_cmd.run)

    p = sub.add_parser("new", help="scaffold: write a file to fill in, never a report and never "
                                   "over a file: a project's starter set, a page spec skeleton, or "
                                   "a rows layout")
    p.add_argument("kind", choices=new_cmd.KINDS,
                   help="project: starter guidelines, layouts and a page spec, into the folder "
                        "TARGET; spec: a page spec skeleton, one visual per region of --layout, every "
                        "field empty, at the .yaml path TARGET (its name is the spec id); layout: a "
                        "rows layout named TARGET (a bare name goes into layouts.search_path), from "
                        "--row values or --from a fixed-coordinate layout")
    p.add_argument("target", type=Path,
                   help="project: a folder (created if missing); spec: a .yaml path, e.g. "
                        "pages/sales-overview.yaml; layout: a name, or a path ending in .yaml")
    p.add_argument("--layout", help="spec: the layout to scaffold from (default: the guidelines' "
                                    "layouts.default)")
    p.add_argument("--page", help="spec: the page name (default: from the file name)")
    p.add_argument("--row", dest="rows", action="append", metavar="ROW",
                   help=f"layout: one row, top to bottom (repeatable): {ROW_SYNTAX}. The visual is "
                        "the type `bp new spec` suggests there")
    p.add_argument("--from", dest="source", type=Path, metavar="FILE",
                   help="layout: rewrite this fixed-coordinate (canvas + regions) layout as rows, "
                        "only if the rows reproduce every region; TARGET may be its own name, to "
                        "rewrite it in place")
    _guideline_flags(p)
    p.add_argument("--dry-run", action="store_true", help="print what it would write; write nothing")
    p.set_defaults(func=new_cmd.run)

    p = sub.add_parser("apply", help="write the report, one kind per run: pages from page specs, "
                                     "the guidelines' theme (--theme), or named pages snapped to "
                                     "the grid (--snap)")
    p.add_argument("spec", type=Path, nargs="*",
                   help="page spec YAML file(s), or folders of them; all are checked before any is "
                        "written")
    p.add_argument("--report", type=Path, required=True, help=REPORT_HELP)
    p.add_argument("--theme", action="store_true",
                   help="write a custom theme from the guidelines' palette and typography and use "
                        "it (what clears check's theme findings)")
    p.add_argument("--replace-theme", action="store_true",
                   help="with --theme: switch away from the report's existing custom theme (its "
                        "file is kept)")
    p.add_argument("--snap", action="append", metavar="PAGE",
                   help="snap the visuals on this page (display name or id; repeatable) to the "
                        "grid, hand-placed ones included. There is no all-pages form: name each")
    _guideline_flags(p)
    p.add_argument("--dry-run", action="store_true", help="print the planned writes; change nothing")
    p.add_argument("--force-schema", action="store_true",
                   help="write even when a file's schema major version is unknown")
    p.add_argument("--take-over", action="store_true",
                   help="specs: build a page that another spec built (it becomes this spec's page)")
    p.add_argument("--overwrite-edits", action="store_true",
                   help="specs: rebind Blueprint visuals whose fields were changed in Desktop to "
                        "what the spec says")
    p.add_argument("--resize-pages", action="store_true",
                   help="specs: resize a page built at another canvas to the guidelines' canvas "
                        "and re-place its Blueprint visuals; hand-placed visuals stay where they are")
    p.set_defaults(func=apply_cmd.run)

    p = sub.add_parser("check", help="verify against the guidelines (read-only; exit 1 on errors)")
    p.add_argument("--report", type=Path, required=True, help=REPORT_HELP)
    _guideline_flags(p)
    out = p.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true", help="machine-readable output")
    out.add_argument("--github", action="store_true",
                     help="also print GitHub Actions annotations, one per finding")
    p.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    p.set_defaults(func=check_cmd.run)

    p = sub.add_parser("mcp", help="serve describe, new, apply and check as MCP tools over stdio "
                                   "(needs the optional extra: pip install blueprint-pbi[mcp])")
    p.set_defaults(func=_run_mcp)
    return parser


def _run_mcp(args: argparse.Namespace) -> int:
    # Imported here, not at the top: `mcp` is an optional extra, and every other command must
    # work without it.
    try:
        from blueprint.commands import mcp_server
    except ModuleNotFoundError as exc:
        if exc.name is None or exc.name.split(".")[0] not in {"mcp", "pydantic"}:
            raise
        print(f"bp: error: bp mcp needs the optional MCP extra ({exc.name} is not installed): "
              "pip install 'blueprint-pbi[mcp]'", file=sys.stderr)
        return 2
    return mcp_server.run(args)


# Commands the four verbs replaced (v0.14), refused by name with what to run instead, never
# silently aliased: an agent or a script must learn the new command, not keep the old one alive.
RETIRED = {
    "init": "bp new project <dir>",
    "inspect": "bp describe --report <report> --section pages",
    "manifest": "nothing: every bp apply rebuilds the manifest",
    "theme": "bp apply --theme --report <report>",
    "fmt": "bp apply --snap <page> --report <report> (name each page to snap)",
    "layout": "bp new layout <name> --row ... (to convert a fixed-coordinate layout: "
              "bp new layout <name> --from <file>)",
    "spec": "bp new spec <file> --layout <name>",
}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in RETIRED:
        print(f"bp: error: `bp {argv[0]}` was replaced; use {RETIRED[argv[0]]}", file=sys.stderr)
        return 2
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, "grid", None) is not None:
            raise GuidelinesError(f"--grid was replaced by --set spacing.grid={args.grid}")
        return args.func(args)
    except (ReportFormatError, GuidelinesError, WriteError, SpecError, LayoutError, ModelError,
            RegistryError, ThemeError, ContractError, apply_cmd.ApplyError,
            init_cmd.InitError, describe_cmd.DescribeError, ScaffoldError, SnapError) as exc:
        print(f"bp: error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:  # e.g. permission denied, read-only folder, disk full
        where = f" ({exc.filename})" if getattr(exc, "filename", None) else ""
        print(f"bp: error: {exc.strerror or exc}{where}; nothing was changed", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
