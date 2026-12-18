"""`bp mcp`: serve the four bp verbs (describe, new, apply, check) as MCP tools over stdio.

Each tool runs the CLI itself (``cli.main``) with the argv its arguments spell, and returns what
the CLI would have printed: ``{exit_code, stdout, stderr, argv}``. So a tool does exactly what the
command does, and the exit-code contract carries over: 0 is success, 1 is ``check`` reporting
findings (a normal result, not a failure), and 2 (unreadable input, a refused write) is returned
as a tool error with the CLI's message so the model can correct the call.

Every flag of every command is a tool parameter named after the flag's argparse ``dest``, with the
flag's own help text, except those in ``EXCLUDED``. ``tests/test_mcp_server.py`` walks the parser
and fails if a flag is neither, so a new flag can't be silently missing from the server.

Needs the optional ``mcp`` extra (``pip install blueprint-pbi[mcp]``): ``cli.py`` imports this
module only when ``bp mcp`` runs, so a plain install never imports ``mcp``. Written against
mcp 2.3.0 (``mcp.server.mcpserver.MCPServer``; mcp 2.x removed ``FastMCP``).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import threading
import traceback
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from blueprint import __version__, cli, slots
from blueprint.commands import describe as describe_cmd
from blueprint.commands import new as new_cmd

# argparse dests that are deliberately not tool parameters, and why.
EXCLUDED = {
    "json": "always passed where a command has it: a tool's caller is a program",
    # The CLI keeps these. Over MCP every parameter is sent with every request, and an agent has
    # no use for them: a lasting override or custom contract belongs in the guidelines file.
    "overrides": "--set, a one-run guidelines override; the guidelines file is the agent's input",
    "visuals": "--visuals, a one-run contracts folder; extensions.custom_visuals is the lasting one",
    "force_schema": "--force-schema writes past an unknown schema version; a person's call",
    "github": "GitHub Actions annotations; for CI, not for an agent",
    "help": "argparse's own",
}

# Parameters that are file or folder paths: made absolute before the CLI sees them, because the
# server's working directory is wherever the client started it, not the user's shell.
PATH_PARAMS = {"report", "guidelines", "spec", "target"}

# The tools, in the order the server lists them: read, scaffold, write, verify.
TOOLS = ("describe", "new", "apply", "check")

# The rules an agent must follow live in the tool descriptions, which every client sends to the
# model with each request. Asked to repeat the server instructions, Copilot (VS Code 1.146)
# recited describe's output and none of the rules that were only here, so these instructions keep
# the workflow and the rules are repeated where they are seen.
INSTRUCTIONS = """\
Blueprint builds and checks Power BI PBIP/PBIR report pages from YAML page specs and a
guidelines file. `describe` reads, `new` scaffolds files, `apply` writes the report, `check`
verifies it; they are the whole interface, so don't read or edit the .Report and .SemanticModel
folders. Flow: `describe` with the `section`s you need, `new` kind `spec` for a page skeleton,
fill in its fields, `apply` (`dry_run` first), `check`. Pass absolute paths. `guidelines`
defaults to $BLUEPRINT_GUIDELINES. If the report is open in Power BI Desktop, the user accepts
'Apply external changes' after a write."""

# Appended to the tool descriptions (MCP only: `bp --help` stays short).
DESCRIBE_RULES = (
    ". Call it first, before reading any file: these four tools are the whole interface to the "
    "report. Without `section` it returns an index: ask for the sections needed; `table`, "
    "`type`, `page` narrow them. Don't read or edit the report's own files (the .Report and .SemanticModel folders): "
    "sections `pages` and `model` say what they hold, and a hand edit is one `check` and `apply` "
    "know nothing about. A spec binds only the fields `model` lists; one the model lacks "
    "(year-over-year, % of total, a month column) is the user's to add in Power BI Desktop: tell "
    "them, never write it. In `types`, a slot without `required` or `list` is optional and takes "
    "one field")
NEW_RULES = (". Start a page with kind `spec` rather than writing its YAML from scratch; a layout "
             "none fits is kind `layout` with `rows`. `spec` with `from_page` drafts one from an "
             "existing page (applied, a page beside it)")
APPLY_RULES = (". The only way to change the report: never edit its files by hand. `theme` and "
               "`snap` change parts of the report the request may not be about (the whole "
               "report's look; a page's visuals, hand-placed ones included): use them only when "
               "the user asks, and say what changed")
CHECK_RULES = (". Exit 1 means findings were reported (a normal result); read stdout. Each "
               "finding says where its fix is; a fix that changes the report beyond the request "
               "(the theme, snapping a page) is the user's call")

# The CLI writes to the process-wide sys.stdout/sys.stderr, and the server runs synchronous tools
# in worker threads (mcp 2.3.0, func_metadata.call_fn: anyio.to_thread.run_sync), so calls are
# serialised to keep one call's output out of another's.
_LOCK = threading.Lock()


def _parser_actions() -> dict[str, dict[str, argparse.Action]]:
    """Each subcommand's argparse actions by dest. The one place the tools read the CLI's flags."""
    sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return {name: {a.dest: a for a in p._actions} for name, p in sub.choices.items()}


ACTIONS = _parser_actions()


def _help(command: str, dest: str) -> str:
    text = ACTIONS[command][dest].help or ""
    if command == "apply" and dest == "spec":
        text += (". A spec's identity is its file name (or its id: key), so pass the same file "
                 "again to update the page it built")
    return text


def _argv(command: str, values: dict[str, Any]) -> list[str]:
    """The bp argv for ``command`` with these tool arguments, built from the parser's own flags."""
    argv = [command]
    for dest, value in values.items():
        if value is None or value is False or value == []:
            continue
        action = ACTIONS[command][dest]
        if dest in PATH_PARAMS and not _is_name(command, dest, values):
            value = ([str(Path(v).expanduser().absolute()) for v in value] if isinstance(value, list)
                     else str(Path(value).expanduser().absolute()))
        if not action.option_strings:  # positional (apply's spec)
            argv.extend(value if isinstance(value, list) else [value])
        elif value is True:
            argv.append(action.option_strings[0])
        else:
            for v in value if isinstance(value, list) else [value]:
                argv.extend([action.option_strings[0], str(v)])
    if "json" in ACTIONS[command]:
        argv.append("--json")
    return argv


def _is_name(command: str, dest: str, values: dict[str, Any]) -> bool:
    """`new layout` takes a layout *name* (written into layouts.search_path): a bare name must
    reach the CLI as written, not as a path in the server's folder."""
    if (command, dest) != ("new", "target") or values.get("kind") != "layout":
        return False
    v = values[dest]
    return Path(v).name == v and Path(v).suffix != ".yaml"


def run_tool(command: str, values: dict[str, Any]) -> dict[str, Any]:
    """Run one bp command in-process and return its exit code and output."""
    argv = _argv(command, values)
    out, err = io.StringIO(), io.StringIO()
    with _LOCK:
        # The CLI loads contracts once per process; a server lives for a whole session, in which
        # the user may edit their own --visuals contracts. The core ones never change.
        slots.contracts.cache_clear()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as exc:  # argparse rejected the arguments
                code = exc.code if isinstance(exc.code, int) else 2
            except Exception:  # noqa: BLE001 -- cli.main lets an unexpected error escape; the
                # server must outlive it, and the traceback goes back to the caller as stderr
                traceback.print_exc()
                code = 2
    result = {"exit_code": code, "stdout": out.getvalue(), "stderr": err.getvalue(), "argv": argv}
    if code not in (0, 1):
        raise ToolError(f"bp {' '.join(argv)} failed (exit {code}):\n{result['stderr']}"
                        + (f"\n{result['stdout']}" if result["stdout"] else ""))
    return result


def _p(command: str, dest: str, default: Any = None):
    """A tool parameter's pydantic Field, described by the CLI flag's own help text."""
    return Field(default=default, description=_help(command, dest))


READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def _writes(idempotent: bool) -> ToolAnnotations:
    return ToolAnnotations(read_only_hint=False, destructive_hint=True,
                           idempotent_hint=idempotent, open_world_hint=False)


Str = str | None
Strs = list[str] | None
# describe --section's choices, so the tool schema lists them as an enum
Sections = list[Literal[describe_cmd.CHOICES]] | None  # type: ignore[valid-type]


Kinds = Literal[new_cmd.KINDS]  # type: ignore[valid-type]


def build_server() -> MCPServer:
    server = MCPServer(name="blueprint", version=__version__, instructions=INSTRUCTIONS)

    @server.tool(name="describe", description=_sub_help("describe") + DESCRIBE_RULES,
                 annotations=READ_ONLY)
    def describe(
        report: Annotated[Str, _p("describe", "report")] = None,
        guidelines: Annotated[Str, _p("describe", "guidelines")] = None,
        section: Annotated[Sections, _p("describe", "section")] = None,
        table: Annotated[Strs, _p("describe", "table")] = None,
        type: Annotated[Strs, _p("describe", "type")] = None,
        page: Annotated[Strs, _p("describe", "page")] = None,
        spec: Annotated[Strs, _p("describe", "spec")] = None,
    ) -> dict[str, Any]:
        return run_tool("describe", locals())

    @server.tool(name="new", description=_sub_help("new") + NEW_RULES,
                 annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                             idempotent_hint=False, open_world_hint=False))
    def new(
        kind: Annotated[Kinds, _p("new", "kind", ...)],
        target: Annotated[str, _p("new", "target", ...)],
        layout: Annotated[Str, _p("new", "layout")] = None,
        page: Annotated[Str, _p("new", "page")] = None,
        from_page: Annotated[Str, _p("new", "from_page")] = None,
        report: Annotated[Str, _p("new", "report")] = None,
        rows: Annotated[Strs, _p("new", "rows")] = None,
        guidelines: Annotated[Str, _p("new", "guidelines")] = None,
        dry_run: Annotated[bool, _p("new", "dry_run", False)] = False,
    ) -> dict[str, Any]:
        return run_tool("new", locals())

    @server.tool(name="apply", description=_sub_help("apply") + APPLY_RULES,
                 annotations=_writes(True))
    def apply(
        report: Annotated[str, _p("apply", "report", ...)],
        spec: Annotated[Strs, _p("apply", "spec")] = None,
        theme: Annotated[bool, _p("apply", "theme", False)] = False,
        replace_theme: Annotated[bool, _p("apply", "replace_theme", False)] = False,
        snap: Annotated[Strs, _p("apply", "snap")] = None,
        guidelines: Annotated[Str, _p("apply", "guidelines")] = None,
        dry_run: Annotated[bool, _p("apply", "dry_run", False)] = False,
        take_over: Annotated[bool, _p("apply", "take_over", False)] = False,
        overwrite_edits: Annotated[bool, _p("apply", "overwrite_edits", False)] = False,
        resize_pages: Annotated[bool, _p("apply", "resize_pages", False)] = False,
    ) -> dict[str, Any]:
        return run_tool("apply", locals())

    @server.tool(name="check", description=_sub_help("check") + CHECK_RULES,
                 annotations=READ_ONLY)
    def check(
        report: Annotated[str, _p("check", "report", ...)],
        guidelines: Annotated[Str, _p("check", "guidelines")] = None,
        strict: Annotated[bool, _p("check", "strict", False)] = False,
    ) -> dict[str, Any]:
        return run_tool("check", locals())

    return server


def _sub_help(command: str) -> str:
    """A subcommand's one-line help, as `bp --help` shows it."""
    sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return next(a.help for a in sub._choices_actions if a.dest == command)


def run(args: argparse.Namespace) -> int:
    build_server().run("stdio")
    return 0
