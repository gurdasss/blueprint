"""Scaffolds: the boilerplate of a layout or a page spec, so a writer (an LLM agent, mostly)
spends its effort on the structure and the fields, not on the file around them.

Two pure functions, no files: ``parse_row`` reads the compact row syntax ``bp new layout``
takes, and ``page_text`` writes the skeleton ``bp new spec`` creates from a layout.

A page skeleton has one visual per region of the layout, in region order, so the visuals land
where the skeleton says when it's applied. Each visual's type is the region's suggested
``visual:`` (from the layout row), else the one type whose contract defaults to that role (a
``header`` row holds a header, a ``kpi-row`` a kpi), else it is left **empty** with the types to
choose from in a comment. Nothing is guessed that a spec would then build: every required slot
is written empty, and ``bp apply`` refuses an empty type or slot, so an unfilled skeleton can't
make a page. Optional slots and options are written as comments to uncomment.
"""

from __future__ import annotations

import json
import re

import yaml

from blueprint.layouts import FILL, Layout, Row
from blueprint.slots import Contract

ROW_SYNTAX = "role[:height][xN|xW+W...][:visual,...], e.g. kpi-row:x4:kpi, header:64x48+fill"
_WIDTH = r"(?:[1-9][0-9]*|fill)"
_ROW = re.compile(r"^(?P<role>[a-z0-9][a-z0-9-]*)(?::(?P<height>fill|[1-9][0-9]*)?"
                  rf"(?:x(?P<columns>[1-9][0-9]*|{_WIDTH}(?:\+{_WIDTH})+))?(?::(?P<visual>[a-z0-9,-]+))?)?$")


class ScaffoldError(Exception):
    pass


def parse_row(text: str) -> Row:
    """One ``--row`` value as a layout row (:data:`ROW_SYNTAX`)."""
    m = _ROW.match(text.strip())
    if not m:
        raise ScaffoldError(f"--row {text!r}: expected {ROW_SYNTAX}")
    widths: tuple[int | None, ...] = ()
    if m["columns"] and "+" in m["columns"]:
        widths = tuple(None if w == FILL else int(w) for w in m["columns"].split("+"))
        if None not in widths:
            raise ScaffoldError(f"--row {text!r}: a list of widths needs at least one fill (the "
                                "row fills the content width), e.g. header:64x48+fill")
    columns = len(widths) or int(m["columns"] or 1)
    visual: tuple[str, ...] = ()
    if m["visual"]:
        names = m["visual"].split(",")
        if len(names) == 1:
            names = names * columns
        if len(names) != columns or not all(names):
            raise ScaffoldError(f"--row {text!r}: give one visual type for the row, or {columns} "
                                "(one per column, comma-separated)")
        visual = tuple(names)
    if m["height"] is None:  # left out: the layout follows the guidelines' layouts.row_heights
        return Row(m["role"], None, columns, visual, widths=widths, stated=False)
    height = None if m["height"] == FILL else int(m["height"])
    return Row(m["role"], height, columns, visual, widths=widths)


def unknown_visuals(names: list[str] | tuple[str, ...], known: dict[str, Contract]) -> list[str]:
    return sorted({n for n in names if n not in known})


def candidates(role: str, known: dict[str, Contract]) -> list[str]:
    """The types whose contract fills ``role`` by default, in name order."""
    return sorted(t for t, c in known.items() if c.region == role)


def default_type(role: str, suggested: str | None, known: dict[str, Contract]) -> str | None:
    """The type a skeleton writes in a region: the layout's suggestion, else the role's only
    type, else None (the writer chooses)."""
    if suggested:
        return suggested
    only = candidates(role, known)
    return only[0] if len(only) == 1 else None


def scalar(text: str) -> str:
    """``text`` as a YAML scalar that reads back as itself (quoted only when it must be)."""
    try:
        if yaml.safe_load(f"k: {text}") == {"k": text}:
            return text
    except yaml.YAMLError:
        pass
    return json.dumps(text, ensure_ascii=False)


def _kinds(slot) -> str:
    kinds = " or ".join(slot.accepts)
    return f"{kinds}, a list allowed" if slot.ordered else kinds


COMMENT_AT = 26  # the column trailing comments start at, so a skeleton reads as one table


def _line(text: str, comment: str) -> str:
    return f"{text:<{COMMENT_AT - 1}} # {comment}"


def _visual_lines(region, vtype: str | None, page: str, known: dict[str, Contract]) -> list[str]:
    roles = candidates(region.role, known)
    if vtype is None:
        choose = ", ".join(roles or sorted(t for t in known if t != "header"))
        out = [_line("  - type:", f"{region.key}: choose one of {choose}"), "    title:"]
        if not roles:
            out.append(f"    region: {region.role}")
        out.append(_line("    slots:", "`bp describe --section types` lists each type's slots"))
        return out
    contract = known[vtype]
    out = [_line(f"  - type: {vtype}", region.key)]
    if contract.region != region.role:
        out.append(f"    region: {region.role}")
    if vtype == "header":
        out.append(f"    title: {scalar(page)}")
        return out
    out.append("    title:")
    if contract.slots:
        out.append("    slots:")
        for name, slot in contract.slots.items():
            if slot.required:
                out.append(_line(f"      {name}:", f"required: {_kinds(slot)}"))
            else:
                out.append(_line(f"      # {name}:", f"optional: {_kinds(slot)}"))
    if contract.options:
        out.append("    # options:")
        for name, option in contract.options.items():
            out.append(f"    #   {name}: {' | '.join(option.values)}")
    return out


def page_text(page: str, layout: Layout, known: dict[str, Contract]) -> str:
    """The page spec skeleton for ``layout`` (module docstring)."""
    lines = [f"# Page spec scaffolded from layout {layout.name!r} by `bp new spec`. Fill every",
             "# empty value (fields are Table[Column] or [Measure]; `bp describe --section model`",
             "# lists them), change a type if the data calls for another, then `bp apply`.",
             f"page: {scalar(page)}",
             f"layout: {layout.name}",
             "visuals:"]
    for region in layout.regions:
        vtype = default_type(region.role, region.visual, known)
        lines += _visual_lines(region, vtype, page, known)
    return "\n".join(lines) + "\n"


def _flow(value) -> str:
    """A value as YAML flow: JSON is valid YAML, and reads back exactly."""
    return json.dumps(value, ensure_ascii=False)


def _comment(text: str) -> str:
    return " ".join(str(text).split())  # one line, whatever the report held


def draft_text(d, page_name: str, layouts_available: list[str]) -> str:
    """A page spec drafted from a page in the report (``pbir/draft.py``). ``layout`` is left
    empty, so ``bp apply`` refuses it until the writer has chosen one."""
    p = d.page
    size = f"{p.width:g}x{p.height:g}" if p.width and p.height else "of no fixed size"
    lines = [f"# Drafted by `bp new spec --from-page` from page {p.display_name!r} ({p.name}), {size}.",
             "# `bp apply` builds it as a NEW page beside that one, which it never changes: compare",
             "# the two, then delete the old page in Power BI Desktop. Choose a layout first",
             "# (`bp describe --section layouts`); each visual's place on the original page is noted.",
             ]
    left_out = d.left_out + [f"page filter: {n}" for n in d.notes]
    if left_out:
        lines.append("# Not carried over:")
        lines += [f"#   - {_comment(n)}" for n in left_out]
    lines += [f"page: {scalar(page_name)}",
              f"layout: \"\"  # choose one: {', '.join(layouts_available) or 'none on layouts.search_path'}"]
    if d.tooltip is not None:
        lines.append(f"tooltip: {_flow({'fields': d.tooltip})}  # a tooltip page, sized by canvas.tooltip")
    if d.hidden:
        lines.append("hidden: true")
    if d.filters:
        lines.append("filters:")
        lines += [f"  - {_flow(f)}" for f in d.filters]
    lines.append("visuals:")
    for v in d.visuals:
        lines.append(f"  # was {_comment(v.where)}")
        lines.append(f"  - type: {v.type}")
        if v.title:
            lines.append(f"    title: {_flow(v.title)}")
        if v.slots:
            lines.append("    slots:")
            for name, value in v.slots.items():
                lines.append(f"      {name}:" + ("" if value is None else f" {_flow(value)}"))
        if v.options:
            lines.append(f"    options: {_flow(v.options)}")
        if v.sort:
            lines.append(f"    sort: {_flow(v.sort)}")
        if v.tooltip_page:
            lines.append(f"    tooltip_page: {_flow(v.tooltip_page)}")
        if v.filters:
            lines.append("    filters:")
            lines += [f"      - {_flow(f)}" for f in v.filters]
        lines += [f"    # not carried over: {_comment(n)}" for n in v.notes]
    return "\n".join(lines) + "\n"
