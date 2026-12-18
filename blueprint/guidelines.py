"""Layered guideline resolution.

Layers, later overriding earlier (mappings merge key by key; anything else is replaced):

1. ``blueprint/defaults.yaml``                  ships with the tool
2. organisation guidelines                      ``--guidelines`` or ``$BLUEPRINT_GUIDELINES``
3. ``<report>/.blueprint.yaml``                 committed with the report
4. command-line overrides                       e.g. ``--set spacing.grid=8``

Core keys (v1): version, name, canvas (with canvas.tooltip), spacing, page, palette, typography,
layouts, images.
Everything else is opt-in under ``extensions:`` (see ``docs/extensions.md``): extra
typography roles, severity overrides, decorative types, ``max_resize`` and
``custom_visuals.search_path`` (directories of visual contracts beyond the core). Keys the core
doesn't know inside ``extensions:`` are passed through untouched.

Any other key is refused, naming the closest real one, rather than ignored: ignoring it would
silently change what is checked.
"""

from __future__ import annotations

import copy
import difflib
import functools
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from blueprint.policies import DENSITY

DEFAULTS = Path(__file__).resolve().parent / "defaults.yaml"
# The version of defaults.yaml this Blueprint ships. Raise it (and say what changed in the
# CHANGELOG and in defaults.yaml's header) whenever a default value changes, so a project that
# pins an older ``defaults_version`` is told by `bp check` rather than changing silently.
DEFAULTS_VERSION = 1
REPORT_OVERRIDE = ".blueprint.yaml"
ENV_VAR = "BLUEPRINT_GUIDELINES"

SEVERITIES = ("error", "warning", "off")
RULES = ("format", "bounds", "grid", "margin", "gutter", "overlap", "page-size", "density", "typography",
         "title", "size", "size-floor")

# Each rule's severity, the decorative types and max_resize are defaults like any other: they
# live in defaults.yaml under extensions: (severity, decorative_types, max_resize), so one file
# holds every default. `extensions.severity` in a guidelines file overrides one rule at a time.


def _builtin_ext(key: str) -> Any:
    """defaults.yaml's ``extensions.<key>``: what a layer that sets ``extensions: null`` (or
    ``severity: null``) falls back to."""
    return (_builtin_raw().get("extensions") or {}).get(key)


@functools.cache
def _builtin_raw() -> dict[str, Any]:
    return _read(DEFAULTS)


# The extensions.* sub-keys the core itself reads. Anything else under extensions: is passed
# through untouched for an extension validator, so this is documentation, not a whitelist.
EXTENSION_KEYS = ("severity", "decorative_types", "max_resize", "typography", "custom_visuals")

class GuidelinesError(Exception):
    pass


@dataclass(frozen=True)
class Spacing:
    grid: int
    margin: int  # minimum distance from visual edges to the page edge
    gutter: int  # minimum gap between neighbouring visuals; 0: not checked


@dataclass(frozen=True)
class Canvas:
    width: int | None  # None: page size isn't checked
    height: int | None
    # A tooltip page's size (canvas.tooltip, probe 61: Desktop's Tooltip canvas is 400x300). A
    # spec's `tooltip:` page is built at it, and `check` holds tooltip pages to it.
    tooltip_width: int | None = None
    tooltip_height: int | None = None


@dataclass(frozen=True)
class PageRules:
    max_visuals: int | None
    density_policy: str  # a name from blueprint.policies.DENSITY
    require_title: bool  # pages built from a spec must have a header
    title_region: str | None  # the region role that header must be in; None: any


# Structural colours (probes 46, 48): the guideline key -> the theme key Desktop writes and keeps.
# The guideline keys are the labels of Desktop's *Customize current theme* dialog (First-level is
# `palette.text`, Background is `palette.background`); `disabled_text` has no entry there, so it is
# the theme's own name. What each paints, in the static states captured: second_level the secondary
# grey text, third_level the dropdown slicer's border, fourth_level the multi-row card's accent
# bars, disabled_text the Filters pane's left edge.
STRUCTURAL = {
    "second_level": "foregroundNeutralSecondary",
    "third_level": "backgroundLight",
    "fourth_level": "foregroundNeutralTertiary",
    "disabled_text": "disabledText",
}


@dataclass(frozen=True)
class Palette:
    categorical: tuple[str, ...]  # uppercase hex; empty = palette rule inactive
    background: str | None
    text: str | None
    extra: tuple[str, ...]  # further allowed colours, e.g. sanctioned shades
    enforce: str  # strict (error) | warn (warning) | off
    # Sentiment colours (probe 42): the theme's good/neutral/bad, which a KPI's indicator reads.
    # None leaves the theme's default (the base theme's pastels) alone.
    good: str | None = None
    neutral: str | None = None
    bad: str | None = None
    # Divergent colours (probe 44): the theme's minimum/center/maximum, the defaults of every new
    # conditional-format gradient, and the colours Blueprint writes into a spec's `gradient:`.
    minimum: str | None = None
    center: str | None = None
    maximum: str | None = None
    second_level: str | None = None
    third_level: str | None = None
    fourth_level: str | None = None
    disabled_text: str | None = None

    @property
    def structural(self) -> dict[str, str]:
        """The structural colours the guidelines set, keyed by the *theme's* key names."""
        return {theme_key: value for key, theme_key in STRUCTURAL.items()
                if (value := getattr(self, key))}

    @property
    def sentiment(self) -> dict[str, str]:
        """The sentiment colours the guidelines set, keyed by the theme's own key names."""
        return {k: v for k, v in (("good", self.good), ("neutral", self.neutral),
                                  ("bad", self.bad)) if v}

    @property
    def divergent(self) -> dict[str, str]:
        """The divergent colours the guidelines set, keyed by the theme's own key names."""
        return {k: v for k, v in (("minimum", self.minimum), ("center", self.center),
                                  ("maximum", self.maximum)) if v}

    def gradient(self, colours: int) -> tuple[str, ...] | None:
        """The stops of a two- (min, max) or three-colour (min, center, max) gradient, or None
        when the guidelines don't set every one of them."""
        keys = ("minimum", "maximum") if colours == 2 else ("minimum", "center", "maximum")
        stops = tuple(getattr(self, k) for k in keys)
        return stops if all(stops) else None

    @property
    def allowed(self) -> frozenset[str]:
        return frozenset([*self.categorical, *self.extra, *self.sentiment.values(),
                          *self.divergent.values(), *self.structural.values(),
                          *(c for c in (self.background, self.text) if c)])

    @property
    def severity(self) -> str:
        return {"strict": "error", "warn": "warning", "off": "off"}[self.enforce]


# The core's three client-facing roles, each mapped to the internal checking role it covers
# (the names `formatting.fonts_in` produces). page_title is the textbox `bp apply` creates for
# a `type: header` visual, visual_title a visual's own title, body any other textbox.
CORE_ROLES = {"page_title": "header", "visual_title": "title", "body": "textbox"}
# Further internal roles, opt-in under `extensions.typography` (docs/extensions.md):
# subtitle, the old card's value and the new card's value (callout) and its Category label.
EXTENSION_ROLES = ("subtitle", "callout", "card_label")
# Internal role -> the client's name for it, for messages: a finding or note must name a key the
# client can actually write (the internal names are refused by the loader).
ROLE_LABEL = {**{internal: client for client, internal in CORE_ROLES.items()},
              **{role: role for role in EXTENSION_ROLES}}
ROLE_KEY = {**{internal: f"typography.{client}" for client, internal in CORE_ROLES.items()},
            **{role: f"extensions.typography.{role}" for role in EXTENSION_ROLES}}


@dataclass(frozen=True)
class FontRule:
    fonts: tuple[str, ...]  # allowed faces, exact names from Desktop's font list; () = any
    sizes: tuple[float, ...]  # allowed sizes in pt; () = any


@dataclass(frozen=True)
class Layouts:
    search_path: tuple[Path, ...]  # absolute; relative entries resolve against their own file
    default: str | None
    # A layout row's height when the layout leaves ``height`` out, by role: pixels, or None for
    # ``fill``. A role not listed fills (layouts.Frame.height_for).
    row_heights: tuple[tuple[str, int | None], ...] = ()


@dataclass(frozen=True)
class CheckRules:
    severity: dict[str, str]  # rule id -> error | warning | off
    decorative_types: tuple[str, ...]  # may contain other visuals; exempt from margin and gutter


@dataclass(frozen=True)
class Guidelines:
    name: str
    version: int
    canvas: Canvas
    spacing: Spacing
    page: PageRules
    palette: Palette
    typography: dict[str, FontRule]  # keyed by internal role (see CORE_ROLES)
    layouts: Layouts
    images: tuple[Path, ...]  # images.search_path: folders of <name>.svg|.png, absolute
    check: CheckRules
    visuals: tuple[Path, ...]  # extra directories of visual contracts; the core always load
    max_resize: float | None
    sources: tuple[str, ...]
    raw: dict[str, Any] = field(repr=False)
    # Which layer set each value: dotted key -> a name from ``sources`` ("defaults" for one no
    # file sets). A list is one value (a later layer replaces it whole).
    provenance: dict[str, str] = field(default_factory=dict, repr=False)
    # ``defaults_version`` a guidelines layer pins (None: none does); the shipped one is
    # :data:`DEFAULTS_VERSION`.
    defaults_pin: int | None = None

    def source_of(self, dotted: str) -> str:
        """The layer that set ``dotted`` (or the deepest key above it that a layer set)."""
        key = dotted
        while key:
            if key in self.provenance:
                return self.provenance[key]
            key = key.rpartition(".")[0]
        prefix = dotted + "."
        found = {v for k, v in self.provenance.items() if k.startswith(prefix)}
        return found.pop() if len(found) == 1 else "defaults"


def merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def leaves(layer: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Every value ``layer`` sets, by dotted key. A mapping is walked into; anything else (a
    list included: :func:`merge` replaces lists) is one value."""
    out: dict[str, Any] = {}
    for k, v in layer.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v:
            out.update(leaves(v, key + "."))
        else:
            out[key] = v
    return out


def provenance(layers: Sequence[tuple[str, dict[str, Any]]]) -> dict[str, str]:
    """Dotted key -> the last layer that sets it: the layer whose value :func:`merge` keeps.
    A layer that replaces a whole mapping with a scalar drops the keys under it."""
    out: dict[str, str] = {}
    for name, layer in layers:
        for key in leaves(layer):
            for old in [k for k in out if k.startswith(key + ".")]:
                del out[old]
            out[key] = name
    return out


def _read(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_bytes())  # bytes: PyYAML detects UTF-8, BOM and UTF-16
    except (OSError, yaml.YAMLError) as exc:
        raise GuidelinesError(f"{path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise GuidelinesError(f"{path}: top level must be a mapping")
    return data


def load(
    guidelines: Path | None = None,
    report_dir: Path | None = None,
    overrides: dict[str, Any] | None = None,
    visuals: Sequence[Path] = (),
) -> Guidelines:
    """``visuals``: command-line ``--visuals DIR`` entries. They are **added** to whatever
    ``extensions.custom_visuals.search_path`` already names, rather than layered over it:
    ``merge()`` replaces a list, so a layer would otherwise drop the report's own opt-in and
    turn its pages into "unknown type"."""
    layers: list[tuple[str, dict[str, Any]]] = [("defaults", copy.deepcopy(_builtin_raw()))]
    if guidelines is None and os.environ.get(ENV_VAR):
        guidelines = Path(os.environ[ENV_VAR])
    if guidelines is not None:
        layers.append((str(guidelines), _anchor(_read(guidelines), guidelines)))
    if report_dir is not None and (report_dir / REPORT_OVERRIDE).is_file():
        override = report_dir / REPORT_OVERRIDE
        layers.append((str(override), _anchor(_read(override), override)))
    if overrides:
        layers.append(("command line", overrides))

    for name, layer in layers:
        _refuse_unknown_keys(layer, name)

    raw: dict[str, Any] = {}
    for _, layer in layers:
        raw = merge(raw, layer)
    pins = [layer["defaults_version"] for _, layer in layers[1:] if "defaults_version" in layer]
    return _build(raw, tuple(name for name, _ in layers),
                  tuple(Path(d).resolve() for d in visuals),
                  provenance=provenance(layers), pin=_pin(pins[-1]) if pins else None)


def defaults_note(rules: Guidelines) -> str | None:
    """What `bp check` (and `bp apply`) say when the guidelines pin an older ``defaults_version``
    than this Blueprint ships: a default may have changed under them."""
    if rules.defaults_pin is None or rules.defaults_pin == DEFAULTS_VERSION:
        return None
    return (f"the guidelines pin defaults_version {rules.defaults_pin}; this Blueprint ships "
            f"defaults version {DEFAULTS_VERSION}, and output follows it. The CHANGELOG says which "
            f"defaults changed; set a value in the guidelines to keep its old one, then set "
            f"defaults_version: {DEFAULTS_VERSION}")


@functools.cache
def builtin() -> Guidelines:
    """Blueprint's own defaults (defaults.yaml) alone: no guidelines file, no environment."""
    raw = copy.deepcopy(_builtin_raw())
    return _build(raw, ("defaults",), provenance=provenance([("defaults", raw)]))


def _pin(value: Any) -> int:
    """A guidelines layer's ``defaults_version``: one this Blueprint ships, or an older one."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise GuidelinesError(f"defaults_version must be an integer >= 1, got {value!r}")
    if value > DEFAULTS_VERSION:
        raise GuidelinesError(f"defaults_version {value}: this Blueprint ships defaults version "
                              f"{DEFAULTS_VERSION}, which is older; upgrade Blueprint (pip install -U "
                              "blueprint-pbi) or pin the version it ships")
    return value


def for_command(args: Any, report_dir: Path | None = None) -> Guidelines:
    """The guidelines a command runs with, from its flags: ``--guidelines`` (or the environment),
    the report's own layer, ``--set`` and ``--visuals``. Every command loads them this way, so a
    flag can't be honoured by one command and dropped by another."""
    return load(getattr(args, "guidelines", None), report_dir,
                overrides_from(getattr(args, "overrides", None)),
                visuals=getattr(args, "visuals", None) or ())


def overrides_from(settings: Sequence[str] | None) -> dict[str, Any] | None:
    """Layer 4 (``--set KEY=VALUE``, repeatable) as a guidelines layer.

    One flag for the whole core file. The key is a dotted path into the file
    (``spacing.grid``, ``typography.body.font``, ``extensions.severity.grid``) and the loader
    refuses a path outside the core, naming the closest real key."""
    if not settings:
        return None
    out: dict[str, Any] = {}
    for setting in settings:
        key, sep, text = setting.partition("=")
        if not sep:
            raise GuidelinesError(f"--set {setting}: expected KEY=VALUE, e.g. --set spacing.grid=8")
        parts = key.strip().split(".")
        if not all(parts) or not key.strip():
            raise GuidelinesError(f"--set {setting}: {key.strip()!r} is not a guidelines key "
                                  "(a dotted path, e.g. spacing.grid or typography.body.font)")
        nested: dict[str, Any] = {parts[-1]: _setting_value(text, setting)}
        for part in reversed(parts[:-1]):
            nested = {part: nested}
        out = merge(out, nested)
    return out


def _setting_value(text: str, setting: str) -> Any:
    """``--set``'s value, read as YAML so a number, a boolean, null and a list all work."""
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise GuidelinesError(f"--set {setting}: {exc}") from exc
    # YAML reads a leading # as a comment, and a colour is the one core value that starts with
    # one: `--set palette.text=#333333` means the string, not nothing.
    return text if value is None and text.strip() not in ("null", "~", "") else value


# The whole core file: section -> its sub-keys (``()``: the section is a scalar). This is the
# "core 20%" in one place, and the loader refuses anything else so a typo can't pass silently:
# `spacing: {margn: 16}` used to load with the default margin and check nothing. `typography`'s
# sub-keys are its client roles (an extension role such as `callout` belongs under
# extensions.typography), and `extensions:` is a pass-through for keys the core doesn't know.
CORE_KEYS: dict[str, tuple[str, ...]] = {
    "version": (),
    "defaults_version": (),
    "name": (),
    "canvas": ("width", "height", "tooltip"),
    "spacing": ("grid", "margin", "gutter"),
    "page": ("max_visuals", "density_policy", "require_title", "title_region"),
    "palette": ("categorical", "background", "text", "extra", "enforce",
                "good", "neutral", "bad", "minimum", "center", "maximum",
                *STRUCTURAL),
    "typography": tuple(CORE_ROLES),
    "layouts": ("search_path", "default", "row_heights"),
    "images": ("search_path",),
}
PASS_THROUGH = "extensions"
TOOLTIP_KEYS = ("width", "height")


def _unknown(name: str, known: Sequence[str], where: str, source: str) -> GuidelinesError:
    pool = sorted(known)
    same = [k for k in pool if k.lower() == name.lower()]
    close = same or difflib.get_close_matches(name, pool, n=2, cutoff=0.7)
    hint = f" (did you mean {' or '.join(close)}?)" if close else ""
    return GuidelinesError(f"{source}: unknown key {where}{name}{hint}. "
                           f"Known here: {', '.join(pool)}. Anything else goes under extensions:")


def _refuse_unknown_keys(layer: dict[str, Any], source: str) -> None:
    """Refuse a key the core doesn't implement, naming the closest one it does.

    Only `extensions:` is open: the core reads five sub-keys there and passes the rest through
    untouched (docs/extensions.md), so an extension's own keys must not be refused here."""
    for key, value in layer.items():
        if key == PASS_THROUGH:
            continue
        if key not in CORE_KEYS:
            raise _unknown(str(key), [*CORE_KEYS, PASS_THROUGH], "", source)
        sub_keys = CORE_KEYS[key]
        if sub_keys and isinstance(value, dict):
            for inner in value:
                if inner not in sub_keys:
                    raise _unknown(str(inner), sub_keys, f"{key}.", source)
    # canvas.tooltip is the one core key a level deeper: its own keys are refused the same way
    tip = (layer.get("canvas") or {}).get("tooltip") if isinstance(layer.get("canvas"), dict) else None
    if isinstance(tip, dict):
        for inner in tip:
            if inner not in TOOLTIP_KEYS:
                raise _unknown(str(inner), TOOLTIP_KEYS, "canvas.tooltip.", source)


def _build(raw: dict[str, Any], sources: tuple[str, ...],
           extra_visuals: tuple[Path, ...] = (), *, provenance: dict[str, str] | None = None,
           pin: int | None = None) -> Guidelines:
    ext = _get(raw, "extensions", {})
    if ext is None:
        ext = {}
    if not isinstance(ext, dict):
        raise GuidelinesError("extensions must be a mapping")

    declared = _visuals(ext)
    extra = tuple(_contract_dir(d, "--visuals") for d in extra_visuals)

    tip = _get(raw, "canvas.tooltip")
    if tip is not None and not isinstance(tip, dict):
        raise GuidelinesError(f"canvas.tooltip must be a mapping {{width, height}}, got {tip!r}")
    policy = _get(raw, "page.density_policy")
    if not isinstance(policy, str) or policy not in DENSITY:
        raise GuidelinesError(
            f"page.density_policy must be one of {', '.join(sorted(DENSITY))}, got {policy!r}")

    return Guidelines(
        name=str(raw.get("name", "")),
        version=_int(raw, "version", minimum=1),
        canvas=Canvas(width=_int(raw, "canvas.width", minimum=1, nullable=True),
                      height=_int(raw, "canvas.height", minimum=1, nullable=True),
                      tooltip_width=_int(raw, "canvas.tooltip.width", minimum=1, nullable=True),
                      tooltip_height=_int(raw, "canvas.tooltip.height", minimum=1, nullable=True)),
        spacing=Spacing(grid=_int(raw, "spacing.grid", minimum=1),
                        margin=_int(raw, "spacing.margin", minimum=0),
                        gutter=_int(raw, "spacing.gutter", minimum=0)),
        page=PageRules(max_visuals=_int(raw, "page.max_visuals", minimum=1, nullable=True),
                       density_policy=policy,
                       require_title=_bool(raw, "page.require_title"),
                       title_region=_title_region(raw)),
        palette=_palette(raw),
        typography=_typography(raw, ext),
        layouts=_layouts(raw),
        images=_images(raw),
        check=CheckRules(severity=_severity(ext), decorative_types=_decorative(ext)),
        visuals=declared + tuple(d for d in extra if d not in declared),
        max_resize=_max_resize(ext),
        sources=sources,
        raw=raw,
        provenance=provenance or {},
        defaults_pin=pin,
    )


def _get(raw: dict[str, Any], dotted: str, default: Any = None) -> Any:
    node: Any = raw
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _int(raw: dict[str, Any], key: str, *, minimum: int, nullable: bool = False) -> int | None:
    value = _get(raw, key)
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        null = " or null" if nullable else ""
        raise GuidelinesError(f"{key} must be an integer >= {minimum}{null}, got {value!r}")
    return value


def _bool(raw: dict[str, Any], key: str) -> bool:
    value = _get(raw, key)
    if not isinstance(value, bool):
        raise GuidelinesError(f"{key} must be true or false, got {value!r}")
    return value


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _hex(value: Any, key: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not _HEX.match(value):
        raise GuidelinesError(f"{key} must be a #RRGGBB colour, got {value!r}")
    return value.upper()


def _hex_list(raw: dict[str, Any], key: str) -> tuple[str, ...]:
    value = _get(raw, key, [])
    if value is None:
        return ()
    if not isinstance(value, list):
        raise GuidelinesError(f"{key} must be a list of #RRGGBB colours")
    return tuple(_hex(v, f"{key}[{i}]") or "" for i, v in enumerate(value))


def _severity(ext: dict[str, Any]) -> dict[str, str]:
    severity = dict(_builtin_ext("severity"))
    raw_severity = ext.get("severity", {})
    if raw_severity is None:
        return severity
    if not isinstance(raw_severity, dict):
        raise GuidelinesError("extensions.severity must be a mapping of rule -> error|warning|off")
    for rule, level in raw_severity.items():
        level = "off" if level is False else level  # YAML 1.1: unquoted off -> False
        if rule not in RULES:
            raise GuidelinesError(
                f"extensions.severity: unknown rule {rule!r} (known: {', '.join(RULES)})")
        if not isinstance(level, str) or level not in SEVERITIES:
            raise GuidelinesError(
                f"extensions.severity.{rule} must be one of {', '.join(SEVERITIES)}")
        severity[rule] = level
    return severity


def _decorative(ext: dict[str, Any]) -> tuple[str, ...]:
    value = ext.get("decorative_types", _builtin_ext("decorative_types"))
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise GuidelinesError("extensions.decorative_types must be a list of visual type names")
    return tuple(value)


def _contract_dir(entry: str | Path, label: str) -> Path:
    """A directory of visual contracts, from guidelines or from ``--visuals``. A missing one is
    refused here rather than later as a confusing "unknown type" (or, for ``--visuals``, as
    nothing happening at all)."""
    path = Path(entry)
    if not path.is_dir():
        raise GuidelinesError(f"{label}: {entry} is not a directory")
    return path


def _visuals(ext: dict[str, Any]) -> tuple[Path, ...]:
    """extensions.custom_visuals.search_path: directories holding further visual contracts."""
    section = ext.get("custom_visuals")
    if section is None:
        return ()
    if not isinstance(section, dict):
        raise GuidelinesError("extensions.custom_visuals must be a mapping with search_path")
    unknown = set(section) - {"search_path"}
    if unknown:
        raise GuidelinesError("extensions.custom_visuals: unknown keys "
                              + ", ".join(sorted(map(str, unknown))))
    search = section.get("search_path", [])
    if not isinstance(search, list) or not all(isinstance(p, str) and p for p in search):
        raise GuidelinesError("extensions.custom_visuals.search_path must be a list of directories")
    return tuple(_contract_dir(entry, "extensions.custom_visuals.search_path")
                 for entry in search)


def _max_resize(ext: dict[str, Any]) -> float | None:
    if "max_resize" not in ext:
        return _builtin_ext("max_resize")
    value = ext["max_resize"]
    if value is None:
        return None  # explicit null: no limit
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise GuidelinesError(
            f"extensions.max_resize must be a number >= 0 or null, got {value!r}")
    return float(value)


def _palette(raw: dict[str, Any]) -> Palette:
    enforce = _get(raw, "palette.enforce")
    enforce = "off" if enforce is False else enforce  # unquoted YAML `off` parses as false
    if not isinstance(enforce, str) or enforce not in ("strict", "warn", "off"):
        raise GuidelinesError(f"palette.enforce must be strict, warn or off, got {enforce!r}")
    return Palette(
        categorical=_hex_list(raw, "palette.categorical"),
        background=_hex(_get(raw, "palette.background"), "palette.background", nullable=True),
        text=_hex(_get(raw, "palette.text"), "palette.text", nullable=True),
        extra=_hex_list(raw, "palette.extra"),
        enforce=enforce,
        good=_hex(_get(raw, "palette.good"), "palette.good", nullable=True),
        neutral=_hex(_get(raw, "palette.neutral"), "palette.neutral", nullable=True),
        bad=_hex(_get(raw, "palette.bad"), "palette.bad", nullable=True),
        minimum=_hex(_get(raw, "palette.minimum"), "palette.minimum", nullable=True),
        center=_hex(_get(raw, "palette.center"), "palette.center", nullable=True),
        maximum=_hex(_get(raw, "palette.maximum"), "palette.maximum", nullable=True),
        **{key: _hex(_get(raw, f"palette.{key}"), f"palette.{key}", nullable=True) for key in STRUCTURAL},
    )


def _typography(raw: dict[str, Any], ext: dict[str, Any]) -> dict[str, FontRule]:
    """Core roles from `typography:`, extension roles from `extensions.typography:`, both keyed
    by the internal role name the checking code and the theme writer use."""
    out: dict[str, FontRule] = {}
    for section, prefix, allowed in (
            (_get(raw, "typography"), "typography", CORE_ROLES),
            (ext.get("typography"), "extensions.typography",
             {r: r for r in EXTENSION_ROLES})):
        if section is None:
            continue
        if not isinstance(section, dict):
            raise GuidelinesError(f"{prefix} must be a mapping of role -> {{font, size}}")
        for role, spec in section.items():
            key = f"{prefix}.{role}"
            if role not in allowed:
                raise GuidelinesError(f"{key}: unknown role (known: {', '.join(allowed)})")
            out[allowed[role]] = _font_rule(spec, key)
    return out


def _font_rule(spec: Any, key: str) -> FontRule:
    if not isinstance(spec, dict):
        raise GuidelinesError(f"{key} must be a mapping with font and/or size")
    for banned in ("weight", "bold"):
        if banned in spec:
            raise GuidelinesError(f"{key}.{banned}: Power BI has no separate weight or bold; it is "
                                  "part of the font face. Use the exact name from Desktop's font "
                                  "list, e.g. font: Segoe UI Semibold")
    unknown = set(spec) - {"font", "size"}
    if unknown:
        raise GuidelinesError(f"{key}: unknown keys {', '.join(sorted(map(str, unknown)))}")
    fonts = spec.get("font", [])
    fonts = [fonts] if isinstance(fonts, str) else fonts
    if not isinstance(fonts, list) or not all(isinstance(f, str) and f.strip() for f in fonts):
        raise GuidelinesError(f"{key}.font must be a font name or a list of names")
    sizes = spec.get("size", [])
    sizes = [sizes] if isinstance(sizes, (int, float)) and not isinstance(sizes, bool) else sizes
    if not isinstance(sizes, list) or not all(
            isinstance(z, (int, float)) and not isinstance(z, bool) and z > 0 for z in sizes):
        raise GuidelinesError(f"{key}.size must be a positive number (pt) or a list of them")
    return FontRule(tuple(f.strip() for f in fonts), tuple(float(z) for z in sizes))


def _title_region(raw: dict[str, Any]) -> str | None:
    value = _get(raw, "page.title_region")
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise GuidelinesError(f"page.title_region must be a region role (e.g. header) or null, got {value!r}")
    return value.strip() if value else None


def _anchor(layer: dict[str, Any], path: Path) -> dict[str, Any]:
    """Resolve a layer's relative search_path entries (layouts, images, extensions.custom_visuals)
    against the file declaring them, so a guidelines file works from any current directory."""
    base = path.resolve().parent
    out = layer
    for key in ("layouts", "images"):
        section = out.get(key)
        if isinstance(section, dict) and isinstance(section.get("search_path"), list):
            out = {**out, key: {**section, "search_path": _resolve_paths(section["search_path"], base)}}
    ext = out.get("extensions")
    visuals = ext.get("custom_visuals") if isinstance(ext, dict) else None
    if isinstance(visuals, dict) and isinstance(visuals.get("search_path"), list):
        out = {**out, "extensions": {
            **ext, "custom_visuals": {**visuals,
                                      "search_path": _resolve_paths(visuals["search_path"], base)}}}
    return out


def _resolve_paths(entries: list[Any], base: Path) -> list[Any]:
    return [str((base / p).resolve()) if isinstance(p, str) else p for p in entries]


def _images(raw: dict[str, Any]) -> tuple[Path, ...]:
    search = _get(raw, "images.search_path", [])
    if not isinstance(search, list) or not all(isinstance(p, str) and p for p in search):
        raise GuidelinesError("images.search_path must be a list of directories")
    return tuple(Path(p) for p in search)


def _layouts(raw: dict[str, Any]) -> Layouts:
    search = _get(raw, "layouts.search_path", [])
    if not isinstance(search, list) or not all(isinstance(p, str) and p for p in search):
        raise GuidelinesError("layouts.search_path must be a list of directories")
    default = _get(raw, "layouts.default")
    if default is not None and (not isinstance(default, str) or not default.strip()):
        raise GuidelinesError("layouts.default must be a layout name")
    heights = _get(raw, "layouts.row_heights") or {}
    if not isinstance(heights, dict):
        raise GuidelinesError("layouts.row_heights must be a mapping of role -> height, e.g. "
                              "{header: 64, kpi-row: 160}")
    out: list[tuple[str, int | None]] = []
    for role, h in sorted(heights.items(), key=lambda kv: str(kv[0])):
        if not (h == "fill" or h is None or (isinstance(h, int) and not isinstance(h, bool) and h > 0)):
            raise GuidelinesError(f"layouts.row_heights.{role}: a height is pixels (an integer > 0) "
                                  f"or fill, got {h!r}")
        out.append((str(role), None if h in ("fill", None) else h))
    return Layouts(tuple(Path(p) for p in search), default, tuple(out))
