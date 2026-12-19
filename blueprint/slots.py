"""Slot contracts per visual type: what a spec `type:` means, loaded from ``blueprint/visuals/*.yaml``.

A contract maps a spec type to its PBIR ``visualType``, the layout region role it fills by
default, and its typed slots (spec slot name -> query role, accepted field kind, required,
ordered). Only types whose PBIR shape has been verified in Desktop ship here; the YAML files
cite the probe that verified them.

The core ships seven types: header, card, kpi, column, line, bar, table. Further verified
contracts beyond the core load only when a guidelines file puts a directory
on the visuals search path (``extensions.custom_visuals.search_path``), which `contracts()`
takes as ``extra``. Loading is deterministic: the core directory first, then each extra in
the order given, each sorted by file name.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

VISUALS_DIR = Path(__file__).resolve().parent / "visuals"
CORE_TYPES = ("area", "bar", "button", "card", "column", "donut", "header", "image", "kpi", "line",
              "map", "matrix", "multi-row-card", "pie", "scatter", "shape", "slicer", "stacked-bar",
              "stacked-column", "stacked-column-100", "table")
# "hierarchy": a hierarchy built in the model, written like a column (Table[Hierarchy]). It's one
# field, as in Desktop's wells, that binds all its levels in order (probes 16, 18). So a slot that
# takes a single field can take one, without also allowing a list of columns there.
KINDS = ("measure", "column", "hierarchy")


class ContractError(Exception):
    pass


@dataclass(frozen=True)
class Slot:
    name: str
    role: str  # PBIR query role, e.g. "Category"
    accepts: tuple[str, ...]  # subset of KINDS
    required: bool = False
    ordered: bool = False  # an ordered list is allowed (e.g. a drill-down path)
    list_excludes: tuple[str, ...] = ()  # slots that must be empty when this one holds a list
    # Desktop marks this slot's column projections `"active": true` (every chart's Category,
    # probes 04/08/12; the slicer's Values and the matrix's Rows/Columns, probe 20). It is a fact
    # about one well of one visual type, so it belongs in the type's contract: the core must not
    # carry the shape of a type it doesn't ship, and a custom visual can declare it without a
    # code change.
    active: bool = False
    # Where a hierarchy's levels go, how many of them Desktop marks active. "first" is what it
    # wrote for a matrix's Rows and every chart's Category (probes 16, 39): the first level
    # `true` and each deeper one an explicit `false`. "all" is the slicer's Field, where every
    # level is `true` (probe 39). Another per-well fact, so it lives in the contract too.
    active_levels: str = "first"
    # A field here may carry `gradient: 2|3`, a colour-scale background (probe 44: a table's
    # Values). Another per-well fact about one visual type, so it lives in the contract.
    gradient: bool = False


@dataclass(frozen=True)
class Option:
    """A formatting choice a spec may make: each value is the literal written at
    ``visual.objects.<object>[0].properties.<property>`` (as Desktop wrote it in the cited probe).
    Leaving the option out leaves Desktop's default."""
    name: str
    object: str
    property: str
    values: dict[str, str]  # spec value -> PBIR literal, e.g. dropdown -> "'Dropdown'"
    # A value may write a different property of the same object than ``property`` (the legend's
    # `off` writes `show`, its positions write `position`): spec value -> property.
    properties: dict[str, str] = field(default_factory=dict)

    def prop(self, value: str) -> str:
        """The property ``value`` writes."""
        return self.properties.get(value, self.property)

    def siblings(self, value: str) -> frozenset[str]:
        """The other properties this option's values write. Choosing ``value`` removes them, so a
        legend moved from `off` to `top` isn't left hidden by the `show: false` `off` wrote."""
        return frozenset(self.prop(v) for v in self.values) - {self.prop(value)}


@dataclass(frozen=True)
class Entry:
    """One entry of ``visual.objects.<object>`` a fresh visual of the type carries (probe 59: a
    blank button's icon, a rectangle's shape): its selector id (None: no selector) and literals."""
    object: str
    selector: str | None
    properties: dict[str, str]  # property -> PBIR literal


@dataclass(frozen=True)
class ImagePart:
    """Where a spec's image goes (probe 59): ``objects.<object>`` entry ``selector``, property
    ``property`` = ``{image: {name, url, scaling}}``, beside the ``with`` literals."""
    key: str  # the spec key naming the image: `image` on an image, `icon` on a button
    object: str
    property: str
    selector: str | None = None
    with_: dict[str, str] = field(default_factory=dict)
    required: bool = False


@dataclass(frozen=True)
class TextPart:
    """Where a spec's ``text:`` goes (probe 59, a button): ``objects.<object>`` = a ``show: true``
    entry with no selector, then ``text`` under selector ``selector``."""
    object: str
    selector: str | None = None


@dataclass(frozen=True)
class Names:
    """The width the names of a visual's fields take side by side (``min_size.names``, probe 65):
    a table's headers, a legend. Each name is ``char`` px a character plus ``pad``, all inside
    ``inset``. It is the least the visual needs: values wider than their header need more, and
    Blueprint can't see them. Counted from ``least`` fields up (one measure has no legend), and
    not where an option has one of the ``unless`` values (a legend that is off)."""
    slots: dict[str, str]  # slot -> "all" its fields, or only the "first" (a matrix's rows share a column)
    char: int
    pad: int
    inset: int = 0
    least: int = 1
    unless: dict[str, tuple[str, ...]] = field(default_factory=dict)  # option -> values
    why: str = ""


@dataclass(frozen=True)
class Lines:
    """Values that fill lines, as a multi-row card's do (``min_size.lines``, probe 65): as many on a
    line as fit at ``value`` px each, every line ``line`` px high, inside ``inset`` (width, height)
    of padding and title. Plain columns aren't counted: they repeat the lines once per row of data,
    which Blueprint can't see, so the height is the least the visual needs."""
    slot: str
    value: int
    line: int
    inset: tuple[int, int]
    why: str = ""


def box_text(w: int | None, h: int | None) -> str:
    """A size with either side possibly unset, as words."""
    if w is not None and h is not None:
        return f"{w}x{h}"
    return f"{w}px of width" if w is not None else f"{h}px of height"


@dataclass(frozen=True)
class MinSize:
    """A visual type's size floors (``min_size:`` in its contract). ``comfortable``: under it the
    type draws but loses something (a warning). ``hard``: under it the type is unreadable, so
    `apply` refuses the plan. Each is (width, height), None where nothing is set. ``provisional``:
    the numbers aren't measured in Desktop yet (scripts/probe_size_floors.py), and messages say so.
    ``why`` is what is lost under ``comfortable``, for the message."""
    comfortable: tuple[int | None, int | None] = (None, None)
    hard: tuple[int | None, int | None] = (None, None)
    provisional: bool = True
    why: str = ""
    # What more fields cost on top of ``comfortable``; only ever a warning (Contract.needs)
    names: Names | None = None
    lines: Lines | None = None

    def short(self, width: float, height: float, which: str) -> bool:
        """Whether a ``width`` x ``height`` box is under the ``comfortable`` or ``hard`` floor."""
        w, h = getattr(self, which)
        return (w is not None and width < w) or (h is not None and height < h)

    def text(self, which: str) -> str:
        """The floor as words, e.g. "160px of height" or "200x160"."""
        return box_text(*getattr(self, which))


def _px(raw: Any, least: int = 1) -> bool:
    return isinstance(raw, int) and not isinstance(raw, bool) and raw >= least


def _names(raw: Any, where: str) -> Names | None:
    if raw is None:
        return None
    at = f"{where}: min_size.names"
    if (not isinstance(raw, dict)
            or set(raw) - {"slots", "char", "pad", "inset", "least", "unless", "why"}
            or not isinstance(raw.get("slots"), dict) or not raw["slots"]
            or any(v not in ("all", "first") for v in raw["slots"].values())
            or not _px(raw.get("char")) or not _px(raw.get("pad"), 0)
            or not _px(raw.get("inset", 0), 0) or not _px(raw.get("least", 1))):
        raise ContractError(f"{at} takes slots (slot: all or first), char, pad, inset, least, "
                            "unless and why")
    unless = raw.get("unless") or {}
    if not isinstance(unless, dict) or not all(
            isinstance(vs, list) and all(isinstance(v, str) for v in vs) for vs in unless.values()):
        raise ContractError(f"{at}.unless maps an option to a list of its values (quote \"off\")")
    return Names(dict(raw["slots"]), raw["char"], raw["pad"], raw.get("inset", 0), raw.get("least", 1),
                 {k: tuple(v) for k, v in unless.items()}, str(raw.get("why", "")))


def _lines(raw: Any, where: str) -> Lines | None:
    if raw is None:
        return None
    inset = raw.get("inset") if isinstance(raw, dict) else None
    if (not isinstance(raw, dict) or set(raw) - {"slot", "value", "line", "inset", "why"}
            or not isinstance(raw.get("slot"), str) or not _px(raw.get("value")) or not _px(raw.get("line"))
            or not isinstance(inset, dict) or set(inset) != {"width", "height"}
            or not all(_px(v, 0) for v in inset.values())):
        raise ContractError(f"{where}: min_size.lines takes slot, value, line, inset "
                            "{width, height} and why")
    return Lines(raw["slot"], raw["value"], raw["line"], (inset["width"], inset["height"]),
                 str(raw.get("why", "")))


def _min_size(raw: Any, where: str) -> MinSize | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"comfortable", "hard", "provisional", "why",
                                                "names", "lines"}:
        raise ContractError(f"{where}: min_size takes comfortable, hard, provisional, why, "
                            "names and lines")
    pairs = {}
    for which in ("comfortable", "hard"):
        box = raw.get(which) or {}
        if not isinstance(box, dict) or set(box) - {"width", "height"} or not all(
                isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in box.values()):
            raise ContractError(f"{where}: min_size.{which} is {{width, height}} in pixels")
        pairs[which] = (box.get("width"), box.get("height"))
    for i in (0, 1):  # a hard floor above the comfortable one would make the warning unreachable
        c, h = pairs["comfortable"][i], pairs["hard"][i]
        if c is not None and h is not None and h > c:
            raise ContractError(f"{where}: min_size.hard is above min_size.comfortable")
    if not isinstance(raw.get("provisional", True), bool):
        raise ContractError(f"{where}: min_size.provisional is true or false")
    return MinSize(pairs["comfortable"], pairs["hard"], raw.get("provisional", True),
                   str(raw.get("why", "")), _names(raw.get("names"), where),
                   _lines(raw.get("lines"), where))


@dataclass(frozen=True)
class Needs:
    """The size one visual needs, given its fields: the comfortable floor, or more."""
    box: tuple[int | None, int | None]
    fields: str = ""  # what it was counted from, e.g. "6 fields in `columns`"; "": the floor alone
    why: str = ""
    slot: str = ""


@dataclass(frozen=True)
class Contract:
    type: str
    visual_type: str
    region: str | None  # the role it fills by default; None: a spec must say (`region:`)
    slots: dict[str, Slot]
    options: dict[str, Option] = field(default_factory=dict)
    # Elements (probe 59): what a fresh visual of the type carries beside its objects, and the
    # spec keys it takes. A type with none of these is a data visual, as before.
    how_created: str | None = None  # the container's top-level `howCreated`
    visual_flags: dict[str, Any] = field(default_factory=dict)  # `visual.<key>` on a fresh one
    objects: tuple[Entry, ...] = ()  # objects entries on a fresh one
    image: ImagePart | None = None
    text: TextPart | None = None
    link: bool = False  # takes `page:`, a page link (`visualContainerObjects.visualLink`)
    # takes `tooltip_page:`, a report page shown on hover (`visualContainerObjects.visualTooltip`,
    # probe 61)
    tooltip_page: bool = False
    min_size: MinSize | None = None  # size floors (``min_size:``); None: none known

    def needs(self, fields: Mapping[str, Sequence[Any]], options: Mapping[str, Collection[str]],
              width: float) -> Needs:
        """What a visual ``width`` wide needs with ``fields`` (query role -> bound fields, a
        hierarchy as its levels) and ``options`` (option -> the values in force). The comfortable
        floor unless the fields need more than it."""
        floor = self.min_size
        if floor is None:
            return Needs((None, None))
        (w, h), said = floor.comfortable, Needs(floor.comfortable)
        if (names := floor.names) is not None and not any(
                set(options.get(o, ())) & set(values) for o, values in names.unless.items()):
            counted = {slot: len(fields.get(self.slots[slot].role, ()))
                       for slot, which in names.slots.items() if which == "all"}
            shown = [f.shown_name for slot, which in names.slots.items()
                     for f in list(fields.get(self.slots[slot].role, ()))[:1 if which == "first" else None]]
            need = names.inset + sum(names.char * len(n) + names.pad for n in shown)
            if sum(counted.values()) >= names.least and (w is None or need > w):
                slot = max(counted, key=counted.__getitem__)
                w = need
                said = Needs((need, h), f"the {counted[slot]} names in `{slot}`", names.why, slot)
        if (ln := floor.lines) is not None:
            n = sum(f.kind != "column" for f in fields.get(self.slots[ln.slot].role, ()))
            on_a_line = max(1, int(width - ln.inset[0]) // ln.value)
            need = ln.inset[1] + ln.line * -(-n // on_a_line)
            if n and (h is None or need > h):
                said = Needs((w, need), f"{n} values in `{ln.slot}`", ln.why, ln.slot)
        return said

    @property
    def active_roles(self) -> frozenset[str]:
        """The query roles whose column projections carry ``"active": true`` (see ``Slot.active``)."""
        return frozenset(s.role for s in self.slots.values() if s.active)

    @property
    def all_level_roles(self) -> frozenset[str]:
        """The active roles where *every* level of a hierarchy is active (``Slot.active_levels``)."""
        return frozenset(s.role for s in self.slots.values() if s.active and s.active_levels == "all")


def _read(path: Path) -> dict:
    """The raw YAML of one contract file, before ``inherits:`` is resolved."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ContractError(f"{path.name}: not a readable YAML contract: {exc}") from exc
    if not isinstance(data, dict):
        raise ContractError(f"{path.name}: top level must be a mapping")
    return data


def _resolve(name: str, raw: dict[str, tuple[Path, dict]], chain: tuple[str, ...] = ()) -> dict:
    """``name``'s raw contract with its ``inherits:`` chain merged in (docs/visuals.md).

    The parent's ``slots``, ``options`` and ``region`` are copied; the child overrides them key
    by key, so it can change one slot without restating the others. ``type`` and ``visual_type``
    are never inherited: a contract that didn't name its own PBIR type would silently claim its
    parent's, and only a probe can say what Desktop writes for a type.
    """
    path, data = raw[name]
    parent = data.get("inherits")
    if parent is None:
        return data
    if not isinstance(parent, str):
        raise ContractError(f"{path.name}: inherits must be a visual type name")
    if name in chain or parent == name:
        cycle = " -> ".join((*chain, name, parent))
        raise ContractError(f"{path.name}: inherits is a cycle ({cycle})")
    if parent not in raw:
        raise ContractError(f"{path.name}: inherits unknown type {parent!r} "
                            f"(loaded: {', '.join(sorted(raw))})")
    for required in ("type", "visual_type"):
        if required not in data:
            raise ContractError(f"{path.name}: {required} is never inherited; "
                                f"declare it alongside inherits: {parent}")
    if path.parent == VISUALS_DIR and raw[parent][0].parent != VISUALS_DIR:
        raise ContractError(f"{path.name}: a core contract can't inherit {parent!r} from "
                            f"{raw[parent][0].parent} (the core must load on its own)")
    base = _resolve(parent, raw, (*chain, name))
    merged = {**base, **data}
    merged.pop("inherits", None)
    for section in ("slots", "options"):
        if section not in data:  # not mentioned: the parent's, as they are
            continue
        child = data[section] or {}
        if not child:  # mentioned and empty: the child says it has none
            merged[section] = {}
            continue
        merged[section] = {**(base.get(section) or {}), **child}
    if "min_size" not in data and isinstance(merged.get("min_size"), dict):
        merged["min_size"] = _costs_that_apply(merged)
    return merged


def _costs_that_apply(merged: dict) -> dict:
    """An inherited ``min_size`` without the costs of slots the child dropped, and without the
    ``unless`` options or values it dropped. The child's author never wrote them."""
    slots, options = merged.get("slots") or {}, merged.get("options") or {}
    floor = dict(merged["min_size"])
    if names := floor.get("names"):
        kept = {s: which for s, which in names["slots"].items() if s in slots}
        unless = {o: have for o, values in (names.get("unless") or {}).items()
                  if (have := [v for v in values if v in (options.get(o) or {}).get("values", {})])}
        floor["names"] = {**names, "slots": kept, "unless": unless} if "all" in kept.values() else None
    if (floor.get("lines") or {}).get("slot") not in slots:
        floor.pop("lines", None)
    return floor


_ELEMENT_KEYS = ("how_created", "visual", "objects", "image", "text", "link")


def _literals(raw: Any, where: str) -> dict[str, str]:
    if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        raise ContractError(f"{where}: properties must map names to quoted PBIR literals")
    return dict(raw)


def _elements(data: dict, where: str) -> dict[str, Any]:
    """The element keys of a contract (probe 59), as ``Contract`` fields."""
    out: dict[str, Any] = {}
    if (hc := data.get("how_created")) is not None:
        if not isinstance(hc, str):
            raise ContractError(f"{where}: how_created must be text")
        out["how_created"] = hc
    if (flags := data.get("visual")) is not None:
        if not isinstance(flags, dict):
            raise ContractError(f"{where}: visual must be a mapping of visual-level keys")
        out["visual_flags"] = dict(flags)
    entries = []
    for e in data.get("objects") or []:
        entries.append(Entry(str(e["object"]), e.get("selector"), _literals(e["properties"], where)))
    out["objects"] = tuple(entries)
    if (img := data.get("image")) is not None:
        out["image"] = ImagePart(str(img["key"]), str(img["object"]), str(img["property"]),
                                 img.get("selector"), _literals(img.get("with") or {}, where),
                                 bool(img.get("required", False)))
        if out["image"].key not in ("image", "icon"):
            raise ContractError(f"{where}: image.key must be image or icon (the spec keys)")
    if (text := data.get("text")) is not None:
        out["text"] = TextPart(str(text["object"]), text.get("selector"))
    out["link"] = bool(data.get("link", False))
    return out


def _contract(data: dict, where: str, stem: str) -> Contract:
    try:
        slots = {}
        for name, spec in (data.get("slots") or {}).items():
            accepts = spec["accepts"]
            accepts = (accepts,) if isinstance(accepts, str) else tuple(accepts)
            if not accepts or any(a not in KINDS for a in accepts):
                raise ContractError(f"{where}: slot {name}: accepts must be from {KINDS}")
            levels = str(spec.get("active_levels", "first"))
            if levels not in ("first", "all"):
                raise ContractError(f"{where}: slot {name}: active_levels must be first or all")
            if levels == "all" and not spec.get("active", False):
                # It only says how many levels an *active* well marks, so on its own it is a typo,
                # not a setting: refuse it rather than ignore it (README, "Refuse rather than surprise").
                raise ContractError(f"{where}: slot {name}: active_levels needs active: true")
            slots[name] = Slot(name, spec["role"], accepts, bool(spec.get("required", False)),
                               bool(spec.get("ordered", False)), tuple(spec.get("list_excludes", ())),
                               bool(spec.get("active", False)), levels,
                               bool(spec.get("gradient", False)))
        options = {}
        for name, spec in (data.get("options") or {}).items():
            if not all(isinstance(k, str) for k in spec["values"]):
                # YAML 1.1 reads an unquoted on/off/yes/no as a boolean: quote it ("on")
                raise ContractError(f"{where}: option {name}: values keys must be strings (quote \"on\")")
            literals, props = {}, {}
            for key, raw in spec["values"].items():
                if isinstance(raw, dict):  # {property: show, literal: "false"}: another property
                    literals[key], props[key] = str(raw["literal"]), str(raw["property"])
                else:
                    literals[key] = str(raw)
            options[name] = Option(name, spec["object"], spec["property"], literals, props)
        contract = Contract(data["type"], data["visual_type"], data["region"], slots, options,
                            **_elements(data, where), tooltip_page=bool(data.get("tooltip_page", False)),
                            min_size=_min_size(data.get("min_size"), where))
        if (floor := contract.min_size) is not None:
            costed = [*(floor.names.slots if floor.names else ()),
                      *([floor.lines.slot] if floor.lines else [])]
            if unknown := [s for s in costed if s not in slots]:
                raise ContractError(f"{where}: min_size names no slot of this contract: "
                                    f"{', '.join(unknown)}")
            for o, values in (floor.names.unless if floor.names else {}).items():
                if o not in options or set(values) - set(options[o].values):
                    raise ContractError(f"{where}: min_size.names: unless names {o}: "
                                        f"{', '.join(values)}, not an option and its values here")
        for slot in slots.values():
            unknown = [s for s in slot.list_excludes if s not in slots]
            if unknown or (slot.list_excludes and not slot.ordered):
                raise ContractError(f"{where}: slot {slot.name}: list_excludes needs ordered: true "
                                    "and names of this contract's slots")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ContractError(f"{where}: malformed contract ({exc})") from exc
    if contract.type != stem:
        raise ContractError(f"{where}: type {contract.type!r} must match the file name")
    return contract


@cache
def contracts(extra: tuple[Path, ...] = ()) -> dict[str, Contract]:
    """The loaded contracts by spec type: the core (``CORE_TYPES``), plus any directory in ``extra``.

    ``extra`` is part of the cache key, so each distinct search path is loaded once. A type
    defined twice is refused, naming both files: silently shadowing one would change what a
    spec means depending on the search path order.
    """
    raw: dict[str, tuple[Path, dict]] = {}
    for directory in (VISUALS_DIR, *extra):
        for path in sorted(Path(directory).glob("*.yaml")):
            if path.stem in raw:
                raise ContractError(f"visual type {path.stem!r} is defined twice: "
                                    f"{raw[path.stem][0]} and {path}")
            raw[path.stem] = (path, _read(path))
    # every file is read before any inherits: is resolved, so a child may sit in any loaded
    # directory and name a parent from another one (a core parent, for a contract outside the core)
    out = {name: _contract(_resolve(name, raw), path.name, path.stem)
           for name, (path, _) in raw.items()}
    seen: dict[str, str] = {}
    for name, contract in out.items():
        if contract.visual_type in seen:
            raise ContractError(f"visual type {contract.visual_type!r} is claimed by both "
                                f"{seen[contract.visual_type]!r} and {name!r}: a spec's type must "
                                "say which PBIR visual it builds")
        seen[contract.visual_type] = name
    return out
