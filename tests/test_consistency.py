"""Sweep: the things that drifted apart three times while the template was being built.

Each test here pins a claim the shipped files make against what the code actually does. They are
cheap, and they fail on the kind of change that is easy to make and hard to notice: a key renamed
in code but not in the file a client copies, a new contract directory that the wheel doesn't
ship, a message naming a key the loader refuses.
"""

import ast
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from blueprint import guidelines
from blueprint.cli import build_parser
from blueprint.slots import CORE_TYPES, VISUALS_DIR, contracts

ROOT = Path(__file__).resolve().parent.parent
SHIPPED_YAML = sorted(
    p for d in ("guidelines", "template", "examples") for p in (ROOT / d).rglob("*.yaml")
)


def test_there_is_shipped_yaml_to_check():
    assert len(SHIPPED_YAML) > 5  # guard against the globs silently finding nothing


def test_template_holds_only_what_a_client_copies():
    """`template/` is the folder a client copies from, so only the templates and the README
    belong in it. It had drifted into holding reference docs (interactions.md, visuals.md), a
    parked sketch (extensions.md) and the rewrite's work log (plan.md) — to the point that
    README.md spent two rows of its file table telling readers to skip files in the folder it
    had just pointed them at. Those live in docs/ now; this keeps them there."""
    found = sorted(p.name for p in (ROOT / "template").iterdir() if p.is_file())
    assert found == ["README.md", "guidelines.template.yaml", "layout.template.yaml",
                     "page.template.yaml"], (
        "template/ should hold only *.template.yaml and README.md; reference docs go in docs/")


@pytest.mark.parametrize("path", SHIPPED_YAML, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_shipped_file_uses_a_retired_key(path: Path):
    """A key the loader refuses must not survive in a file the repo ships: a client copying it
    gets an error, and a test fixture using it hides whatever it was meant to check."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return  # a layout or spec list, not a guidelines file
    for old, _ in guidelines.RETIRED:
        assert guidelines._get(data, old, guidelines._MISSING) is guidelines._MISSING, old


def _extensions_text(path: Path) -> str:
    """Only the part of a file that documents `extensions:` — the core has its own
    `typography:` key, so searching the whole file makes the check vacuous."""
    text = path.read_text(encoding="utf-8")
    marker = re.search(r"^#*\s*extensions:", text, re.MULTILINE)
    assert marker, f"{path} documents no extensions: block at all"
    return text[marker.start():]


@pytest.mark.parametrize("module", ["probe_annotations", "probe_card_theme"])
def test_the_guidelines_a_probe_script_writes_still_load(module: str, tmp_path: Path):
    """Both times a retired key survived, it was in scripts/: probe_card_theme's GUIDELINES and
    probe_annotations' BLUEPRINT_YAML. Re-running such a probe would fail at guidelines load."""
    src = (ROOT / "scripts" / f"{module}.py").read_text(encoding="utf-8")
    bodies = re.findall(r'^(?:GUIDELINES|BLUEPRINT_YAML) = (?:"""\\?\n(.*?)"""|"(.*?)")',
                        src, re.MULTILINE | re.DOTALL)
    found = [b[0] or b[1].encode().decode("unicode_escape") for b in bodies]
    assert found, f"{module}: no guidelines constant found (did it move?)"
    for i, body in enumerate(found):
        path = tmp_path / f"{module}-{i}.yaml"
        path.write_text(body, encoding="utf-8")
        guidelines.load(path)  # raises GuidelinesError on a retired key


@pytest.mark.parametrize("path", [Path("blueprint/defaults.yaml"),
                                  Path("template/guidelines.template.yaml")],
                         ids=str)
def test_every_extension_key_the_core_reads_is_documented(path: Path):
    """Both the built-in defaults and the template a client starts from list them: this is the
    drift that happened twice (custom_visuals, and the typography roles before it)."""
    text = _extensions_text(ROOT / path)
    for key in guidelines.EXTENSION_KEYS:
        assert f"{key}:" in text, f"{path} doesn't document extensions.{key}"
    for role in guidelines.EXTENSION_ROLES:  # the block, not just the word "typography"
        assert f"{role}:" in text, f"{path} doesn't document extensions.typography.{role}"


def test_extension_keys_lists_exactly_what_the_loader_reads():
    """EXTENSION_KEYS is hand-written, so tie it to the `ext` lookups in guidelines.py: a new
    extensions sub-key read by the code but missing from the tuple would otherwise go
    undocumented, which is the drift this file exists for."""
    tree = ast.parse((ROOT / "blueprint" / "guidelines.py").read_text(encoding="utf-8"))
    read: set[str] = set()
    for node in ast.walk(tree):
        # ext.get("key"[, default])
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get" and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "ext" and node.args
                and isinstance(node.args[0], ast.Constant)):
            read.add(node.args[0].value)
        # ext["key"]
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                and node.value.id == "ext" and isinstance(node.slice, ast.Constant)):
            read.add(node.slice.value)
        # "key" in ext
        if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant)
                and any(isinstance(op, ast.In) for op in node.ops)
                and any(isinstance(c, ast.Name) and c.id == "ext" for c in node.comparators)):
            read.add(node.left.value)
    assert read == set(guidelines.EXTENSION_KEYS), (
        f"guidelines.py reads {sorted(read)}, EXTENSION_KEYS says "
        f"{sorted(guidelines.EXTENSION_KEYS)}")


def test_the_documented_extension_keys_are_all_accepted(tmp_path: Path):
    """And the other direction: a key the docs show must load, not raise."""
    mine = tmp_path / "my-visuals"
    mine.mkdir()
    (mine / "gauge.yaml").write_text("type: gauge\nvisual_type: gaugeChart\nregion: main\nslots:\n  value: { role: Y, accepts: measure, required: true }\n", encoding="utf-8")
    body = (
        "extensions:\n"
        "  severity: {grid: warning}\n"
        "  decorative_types: [image, shape]\n"
        "  max_resize: 0.25\n"
        "  typography:\n"
        "    subtitle: {font: Segoe UI, size: 12}\n"
        "    callout: {font: Segoe UI Light, size: 32}\n"
        "    card_label: {font: Arial, size: 14}\n"
        "  custom_visuals:\n"
        f'    search_path: ["{mine}"]\n'
    )
    path = tmp_path / "extensions.yaml"
    path.write_text(body, encoding="utf-8")
    rules = guidelines.load(path)
    assert rules.check.severity["grid"] == "warning"
    assert rules.check.decorative_types == ("image", "shape")
    assert rules.max_resize == 0.25
    assert {"subtitle", "callout", "card_label"} <= set(rules.typography)
    assert rules.visuals == (mine,)


def test_the_core_contract_set_matches_its_constant():
    assert sorted(contracts()) == sorted(CORE_TYPES)
    assert sorted(p.stem for p in VISUALS_DIR.glob("*.yaml")) == sorted(CORE_TYPES)


def test_every_yaml_blueprint_loads_at_runtime_is_packaged():
    """package-data globs don't recurse, so YAML in a nested directory would need a glob of its
    own or go missing from a pip install, which a repo checkout hides (that is how the archived
    contracts went unpackaged in v0.6)."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    globs = data["tool"]["setuptools"]["package-data"]["blueprint"]
    pkg = ROOT / "blueprint"
    for path in sorted(pkg.rglob("*.yaml")):
        rel = path.relative_to(pkg)
        assert any(rel.match(g) for g in globs), f"{rel} matches no package-data glob: {globs}"


def test_no_stale_file_lingers_in_the_build_directory():
    """setuptools copies into build/lib and never removes anything, so a wheel built in a tree
    with a stale build/ ships files whose source is gone. That shipped the eight archived
    contracts as `blueprint/visuals/*.yaml` — a pip install would see 15 core types and no
    archive. Harmless in a fresh checkout (build/ is gitignored); this catches the local case."""
    lib = ROOT / "build" / "lib" / "blueprint"
    if not lib.is_dir():
        pytest.skip("no build/ directory")
    stale = [str(p.relative_to(lib)) for p in lib.rglob("*")
             if p.is_file() and not (ROOT / "blueprint" / p.relative_to(lib)).exists()]
    assert stale == [], f"run `rm -rf build` before packaging; stale: {stale}"


def test_no_message_in_the_code_names_a_retired_key():
    """`bp fmt` warned about "grid.max_resize" long after that key stopped loading. Only string
    literals count: `rules.check.severity[...]` is attribute access, not something a user reads."""
    retired = {old for old, _ in guidelines.RETIRED}
    offenders = []
    for path in sorted((ROOT / "blueprint").rglob("*.py")):
        if path.name == "guidelines.py":
            continue  # it owns the RETIRED table and names them on purpose
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for key in retired:
                    if key in node.value:
                        offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {key}")
    assert offenders == []


def test_every_rule_id_has_a_severity_and_the_ids_are_the_ci_contract():
    """Rule ids and exit codes are a CI contract (CLAUDE.md), so a rule may not appear without a
    severity, and a severity may not name a rule that doesn't exist."""
    assert set(guidelines.DEFAULT_SEVERITY) == set(guidelines.RULES)
    assert set(guidelines.DEFAULT_SEVERITY.values()) <= set(guidelines.SEVERITIES)


def _readme_commands() -> dict[str, set[str]]:
    """{subcommand: every --flag the README writes on a `bp <cmd>` line}."""
    out: dict[str, set[str]] = {}
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        # Each command owns the flags up to the next `bp <command>` on the same line.
        hits = list(re.finditer(r"\bbp (apply|check|describe|new)\b", line))
        for m, nxt in zip(hits, [*hits[1:], None][:len(hits)], strict=True):
            part = line[m.end():nxt.start() if nxt else len(line)]
            out.setdefault(m.group(1), set()).update(re.findall(r"(--[a-z][a-z-]+)", part))
    return out


def _flags_of(subcommand: str) -> set[str]:
    """What that subcommand's own parser accepts, straight from cli.build_parser()."""
    sub = next(a for a in build_parser()._subparsers._group_actions if a.choices)
    return {f for f in sub.choices[subcommand]._option_string_actions if f.startswith("--")}


def test_the_extractor_reads_past_the_first_flag():
    """Guard for this file's own test: `--report` comes first on nearly every README line, so a
    lazy pattern would only ever see that one and the check below would be vacuous."""
    assert "--visuals" in _readme_commands()["apply"]


@pytest.mark.parametrize("subcommand", sorted(_readme_commands()))
def test_the_readme_quotes_flags_that_exist(subcommand: str):
    """Agents copy these command lines, and a flag renamed in cli.py has to fail here."""
    unknown = _readme_commands()[subcommand] - _flags_of(subcommand)
    assert unknown == set(), f"bp {subcommand}: README uses {sorted(unknown)}"


def test_no_core_write_path_module_names_a_pbir_visual_type():
    """Per-type PBIR facts belong in the contract YAML, not in Python. `render.ACTIVE_BY_TYPE`
    used to map "slicer" and "pivotTable" to the roles Desktop marks `active`, so core code held
    the shape of two types and a custom visual couldn't declare the same fact without a code
    change; it is a `Slot` field now (`slots.Contract.active_roles`). The write path builds every
    visual from a contract, so it should never need a PBIR type name. Only the write path is
    covered: `pbir/reader.py`, `formatting.py` and `validate.py` read *any* report, including
    visuals no contract describes, so they legitimately name PBIR types."""
    # Only PBIR names that aren't also a spec type: `kpi` and `slicer` are both, and
    # `slots.CORE_TYPES` lists the spec types on purpose.
    pbir_types = {c.visual_type for c in contracts().values()} - set(CORE_TYPES)
    assert len(pbir_types) >= 10
    core_written = [ROOT / "blueprint" / "pbir" / "render.py", ROOT / "blueprint" / "slots.py",
                    ROOT / "blueprint" / "spec.py", ROOT / "blueprint" / "layouts.py",
                    ROOT / "blueprint" / "commands" / "apply.py"]
    offenders = []
    for path in core_written:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and node.value in pbir_types):
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.value!r}")
    assert offenders == [], f"PBIR visual types named in core write-path code: {offenders}"


def test_which_well_carries_active_is_declared_by_each_contract():
    """Desktop marks a column projection `"active": true` in a chart's Category, the slicer's
    Values and the matrix's Rows/Columns, and nowhere else (probes 04, 08, 12, 20). That is a
    fact about one well of one type, so each contract declares it."""
    c = contracts()
    assert {t: sorted(c[t].active_roles) for t in CORE_TYPES} == {
        "area": ["Category"], "bar": ["Category"], "card": [], "column": ["Category"],
        "donut": ["Category"], "header": [], "kpi": [], "line": ["Category"],
        "matrix": ["Columns", "Rows"], "pie": ["Category"], "slicer": ["Values"],
        "map": ["Category"], "multi-row-card": [], "scatter": ["Category"],
        "stacked-bar": ["Category"], "stacked-column": ["Category"],
        "stacked-column-100": ["Category"], "table": []}


def test_the_client_template_shows_every_core_guideline_key():
    """`template/guidelines.template.yaml` is the annotated file a client starts from, so a core
    key missing from it is a key nobody finds. (`page.title_region` and `palette.extra` were.)
    Typography is the exception: `defaults.yaml` only comments the roles, because nothing is
    checked until a client names a font."""
    def flat(obj, prefix=""):
        for key, value in (obj or {}).items():
            if isinstance(value, dict):
                yield from flat(value, f"{prefix}{key}.")
            else:
                yield f"{prefix}{key}"
    template = set(flat(yaml.safe_load((ROOT / "template" / "guidelines.template.yaml").read_text(
        encoding="utf-8"))))
    defaults = set(flat(yaml.safe_load((ROOT / "blueprint" / "defaults.yaml").read_text(
        encoding="utf-8"))))
    assert defaults - template == set(), f"core keys missing from the client template: {sorted(defaults - template)}"


def test_every_command_that_loads_guidelines_takes_the_same_layer_4_flag():
    """Layer 4 of the documented layering used to be `--grid` on `check` and `fmt` only. A
    command that reads guidelines but can't be overridden makes the layering a half-truth."""
    sub = {name: p for action in build_parser()._subparsers._group_actions
           for name, p in getattr(action, "choices", {}).items()}
    flags = {name: {o for a in p._actions for o in a.option_strings} for name, p in sub.items()}
    takes_guidelines = {name for name, f in flags.items() if "--guidelines" in f}
    assert takes_guidelines == {"check", "describe", "apply", "new"}
    assert {name for name, f in flags.items() if "--set" in f} == takes_guidelines
    assert [name for name, f in flags.items() if "--grid" in f and name not in takes_guidelines] == []


def test_the_retired_grid_flag_names_its_replacement(tmp_path, capsys):
    """Refused by name, like a retired guidelines key: argparse alone would say
    "unrecognized arguments", which doesn't say what to write instead."""
    from blueprint.cli import main
    assert main(["check", "--report", str(tmp_path), "--grid", "8"]) == 2
    assert "--grid was replaced by --set spacing.grid=8" in capsys.readouterr().err
