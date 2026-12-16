"""`bp new project|spec|layout TARGET`: write the files Blueprint reads, to fill in rather than
write from scratch. It never touches a report and never overwrites a file.

- ``project DIR``: the starter set, guidelines + layouts + a page spec + an example icon (:func:`_project`);
- ``spec FILE --layout NAME``: a page spec skeleton, one visual per region (:func:`_spec`);
- ``layout NAME --row ...``: a rows layout from its rows (:func:`_layout`).

**project** copies ``blueprint/starter/``: a guidelines file with every core key (the template's), the
layouts it finds through ``layouts.search_path``, and a page spec in ``pages/``. Specs get a
folder of their own because ``bp apply <folder>`` reads every ``*.yaml`` in it as a spec.

Guidelines and layouts stay files the client owns: the starter set is only ever copied out,
never read in place, so nothing is used that the client hasn't got a copy of. Nothing is
overwritten: if any target exists, nothing is written.

The starter files are copies of ``template/`` and ``guidelines/layouts/``
(``tests/test_init.py`` keeps them byte-identical).

**spec**: the skeleton has one visual per region of the layout, in region order, with the layout's
suggested types (``blueprint.scaffold`` says how a type is chosen) and every required slot left
empty. So the writer only fills in fields, titles and any options, and changes a type where the
data calls for another; ``bp apply`` refuses the skeleton until every empty value is filled.

The file's name is the spec's id (as for any spec). Nothing is overwritten. The skeleton is also
printed, so an agent has it without reading the file back.

**spec --from-page PAGE --report R** drafts the spec from a page already in the report instead
(``pbir/draft.py``): what a spec can say exactly is carried over, the layout is left for the
writer to choose, and what can't be carried is listed in comments. The draft's page name gets
" (Blueprint)" so applying it builds a new page beside the original (``--page`` names it).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

from blueprint import guidelines, layouts, scaffold
from blueprint.pbir import draft, semantic
from blueprint.pbir.reader import read_report
from blueprint.scaffold import ScaffoldError
from blueprint.slots import contracts

KINDS = ("project", "spec", "layout")
# Each flag belongs to one kind: a flag given with another is refused, not ignored.
FLAGS = {"layout": "spec", "page": "spec", "from_page": "spec", "report": "spec", "rows": "layout"}
FLAG_NAMES = {"layout": "--layout", "page": "--page", "from_page": "--from-page", "report": "--report",
              "rows": "--row"}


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
        return _project(args)
    if args.kind == "spec":
        return _spec(args)
    return _layout(args)


# --- project ----------------------------------------------------------------------------------

STARTER_DIR = Path(__file__).resolve().parent.parent / "starter"


def starter_files() -> list[Path]:
    """The starter files, relative to ``STARTER_DIR``, in a stable order."""
    return sorted(p.relative_to(STARTER_DIR) for p in STARTER_DIR.rglob("*")
                  if p.is_file() and p.suffix in (".yaml", ".svg"))


def _project(args: argparse.Namespace) -> int:
    target = Path(args.target)
    files = starter_files()
    if not files:
        raise ScaffoldError(f"no starter files found in {STARTER_DIR} (a broken install?)")
    existing = [f for f in files if (target / f).exists()]
    if existing:
        raise ScaffoldError(f"{target}: would overwrite {', '.join(f.as_posix() for f in existing)}; "
                        "nothing was written. Use an empty folder, or move these files away")
    for rel in files:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_bytes((STARTER_DIR / rel).read_bytes())

    layouts = [f for f in files if f.parts[0] == "layouts"]
    print(f"Wrote {len(files)} starter file(s) in {target}:")
    print("  guidelines.yaml      your standards: canvas, spacing, page rules, palette, typography,")
    print("                       layouts. Every key is commented; edit the values")
    print(f"  layouts/             {len(layouts)} layouts, found by guidelines.yaml's layouts.search_path")
    print("  pages/overview.yaml  a page spec. Its field names are invented: replace them")
    print("  images/              icons and logos a spec names (image: <name>, icon: <name>)")
    print("Next:")
    print("  1. bp describe --report <your report> --guidelines guidelines.yaml")
    print("     lists the visual types, layouts and your model's real field names")
    print("  2. bp new spec pages/<page>.yaml --layout <name> --guidelines guidelines.yaml")
    print("     writes a page spec with one visual per layout region and every field empty;")
    print("     fill it in (pages/overview.yaml is a finished example to edit instead), then:")
    print("     bp apply pages --report <your report> --guidelines guidelines.yaml --dry-run")
    print("Tip: run `git init` in your report's folder first, so every change bp makes can be undone.")
    return 0


# --- spec -------------------------------------------------------------------------------------

def _title(path: Path) -> str:
    """A page name from the file name: sales-overview.yaml -> Sales Overview."""
    words = re.split(r"[-_\s]+", path.stem.strip("-_ "))
    return " ".join(w[:1].upper() + w[1:] for w in words if w) or "Page"


def _spec(args: argparse.Namespace) -> int:
    path: Path = args.target
    if path.suffix != ".yaml":
        raise ScaffoldError(f"{path}: a page spec is a .yaml file (its name is the spec id)")
    if path.exists():
        raise ScaffoldError(f"{path} exists; nothing was written. Edit it, or choose "
                                     "another name")
    if getattr(args, "from_page", None) or getattr(args, "report", None):
        return _from_page(args, path)
    rules = guidelines.for_command(args)
    name = args.layout or rules.layouts.default
    if not name:
        available = layouts.available(rules.layouts.search_path)
        raise ScaffoldError("which layout? Pass --layout (the guidelines set no "
                                     "layouts.default); available: "
                                     + (", ".join(available) or "none on layouts.search_path"))
    layout = layouts.load(name, rules.layouts.search_path, layouts.Frame.of(rules))
    known = contracts(rules.visuals)
    unknown = scaffold.unknown_visuals([r.visual for r in layout.regions if r.visual], known)
    if unknown:
        raise ScaffoldError(f"layout {name!r} suggests unknown visual type(s) "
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


def _from_page(args: argparse.Namespace, path: Path) -> int:
    if not args.from_page or not args.report:
        raise ScaffoldError("`bp new spec --from-page PAGE` drafts a spec from a page of --report: "
                            "give both")
    if args.layout:
        raise ScaffoldError("--layout is for a skeleton; a draft from a page leaves the layout for "
                            "you to choose (`bp describe --section layouts`), so drop --layout")
    report = read_report(args.report)
    rules = guidelines.for_command(args, report.root)
    found = [p for p in report.pages if p.name == args.from_page] or \
        [p for p in report.pages if p.display_name == args.from_page]
    if not found:
        raise ScaffoldError(f"no page {args.from_page!r} in the report (pages: "
                            + ", ".join(repr(p.display_name) for p in report.pages) + ")")
    if len(found) > 1:
        raise ScaffoldError(f"several pages are called {args.from_page!r}; give one's id: "
                            + ", ".join(p.name for p in found))
    page = found[0]
    if page.spec is not None:
        raise ScaffoldError(f"page {page.display_name!r} is built by spec {page.spec!r}: that spec "
                            "is the page's source, so edit it rather than drafting another")
    pbir = report.source.documents[Path("definition.pbir")].data
    try:
        model = semantic.load(semantic.model_dir_for(report.root, pbir))
    except semantic.ModelError as exc:
        raise ScaffoldError(f"the report's model can't be read ({exc}); a draft needs it to know "
                            "the hierarchies") from exc
    known = contracts(rules.visuals)
    d = draft.draft(page, known, model, {p.name: p.display_name for p in report.pages})
    if not d.visuals:
        raise ScaffoldError(f"page {page.display_name!r} has no visual Blueprint can build: "
                            + "; ".join(d.left_out or ["it is empty"]))
    name = args.page or f"{page.display_name} (Blueprint)"
    if any(p.display_name == name for p in report.pages):
        raise ScaffoldError(f"the report already has a page called {name!r}; pass --page with "
                            "another name for the new one")
    text = scaffold.draft_text(d, name, layouts.available(rules.layouts.search_path))
    print(text, end="")
    if args.dry_run:
        print("Dry run: nothing was written.")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))  # bytes: the same file on Windows (no CRLF)
    print(f"Wrote {path}. Choose its layout, fill anything left empty, then: "
          f"bp apply {path} --report <report>")
    return 0


# --- layout -----------------------------------------------------------------------------------

def _target(item: Path, search_path: tuple[Path, ...]) -> Path:
    """Where `new` writes: a path ending in .yaml as given, a bare name into the first
    directory on layouts.search_path (so `bp apply` finds it by name)."""
    if item.suffix == ".yaml":
        return item
    if item.name != str(item):
        raise ScaffoldError(f"{item}: give a layout name, or a path ending in .yaml")
    if not search_path:
        raise ScaffoldError(f"layout {item.name!r}: layouts.search_path is empty, so there "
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


def _layout(args: argparse.Namespace) -> int:
    """Write a rows layout from ``--row`` values, after resolving it against the guidelines in
    force: a layout that doesn't fit the canvas, or that `apply` would refuse, isn't written. The
    file's name is its ``name:``, and a bare name goes into ``layouts.search_path``, which are
    the two things a hand-written layout most often gets wrong."""
    if not getattr(args, "rows", None):
        raise ScaffoldError(f"`bp new layout` needs its rows: --row {scaffold.ROW_SYNTAX}")
    rules = guidelines.for_command(args)
    search_path = rules.layouts.search_path
    path = _target(args.target, search_path)
    name = path.stem
    if path.exists():
        raise ScaffoldError(f"{_shown(path)} exists; nothing was written. Edit it, or choose "
                                     "another name")
    on_path = [d / f"{name}.yaml" for d in search_path if (d / f"{name}.yaml").is_file()]
    if on_path:
        raise ScaffoldError(f"layout {name!r} already exists at {_shown(on_path[0])}; nothing was "
                                     "written. Edit it, or choose another name")
    rows = tuple(scaffold.parse_row(r) for r in args.rows)
    known = contracts(rules.visuals)
    unknown = scaffold.unknown_visuals([v for r in rows for v in r.visual], known)
    if unknown:
        raise ScaffoldError(f"--row: unknown visual type(s) {', '.join(unknown)} "
                                     f"(known: {', '.join(sorted(known))})")
    text = layouts.rows_text(name, rows, "# Written by `bp new layout`. Rows only: the guidelines "
                                         "give it pixels.\n")
    layout = layouts.parse(yaml.safe_load(text), str(path), expected_name=name,
                           frame=layouts.Frame.of(rules))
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
