from pathlib import Path

import pytest
import yaml

from blueprint import guidelines


def test_defaults():
    g = guidelines.load()
    assert (g.spacing, g.max_resize, g.sources) == (
        guidelines.Spacing(grid=8, margin=0, gutter=0), 0.25, ("defaults",))
    shipped = yaml.safe_load(guidelines.DEFAULTS.read_text(encoding="utf-8"))["extensions"]
    assert g.check.severity == shipped["severity"]  # every default lives in defaults.yaml
    assert g.check.decorative_types == tuple(shipped["decorative_types"])
    assert g.max_resize == shipped["max_resize"]


def test_max_resize_null_disables(tmp_path: Path):
    f = tmp_path / "g.yaml"
    f.write_text("extensions: {max_resize: null}\n")
    assert guidelines.load(f).max_resize is None


def test_layering_order(tmp_path: Path, monkeypatch):
    org = tmp_path / "org.yaml"
    org.write_text("name: Org\nspacing: {grid: 4}\n")
    report = tmp_path / "R.Report"
    report.mkdir()
    (report / ".blueprint.yaml").write_text("spacing: {grid: 12}\n")

    assert guidelines.load(org).spacing.grid == 4
    g = guidelines.load(org, report)
    assert (g.name, g.spacing.grid, g.spacing.margin) == ("Org", 12, 0)  # margin still from defaults
    assert guidelines.load(org, report, {"spacing": {"grid": 16}}).spacing.grid == 16

    monkeypatch.setenv(guidelines.ENV_VAR, str(org))
    assert guidelines.load().spacing.grid == 4


@pytest.mark.parametrize("body", [
    "spacing: {grid: 0}", "spacing: {grid: '8'}", "spacing: {margin: '16'}",
    "extensions: {max_resize: -1}", "extensions: {max_resize: '25%'}", "- a",
    "extensions: [severity]",
])
def test_invalid_values_rejected(tmp_path: Path, body: str):
    f = tmp_path / "g.yaml"
    f.write_text(body)
    with pytest.raises(guidelines.GuidelinesError):
        guidelines.load(f)


@pytest.mark.parametrize(("body", "match"), [
    ("extensions: {severity: {colour: error}}", "unknown rule 'colour'"),
    ("extensions: {severity: {grid: fatal}}", "extensions.severity.grid must be one of"),
    ("page: {density_policy: lenient}", "page.density_policy must be one of all, data, visible"),
    ("spacing: {margin: -1}", "spacing.margin"),
    ("extensions: {decorative_types: image}", "decorative_types"),
])
def test_check_config_rejected(tmp_path: Path, body: str, match: str):
    f = tmp_path / "g.yaml"
    f.write_text(body)
    with pytest.raises(guidelines.GuidelinesError, match=match):
        guidelines.load(f)


@pytest.mark.parametrize(("body", "match"), [
    ("page: {density_policy: {visible: true}}\n", "page.density_policy must be one of"),
    ("extensions: {severity: {grid: [error]}}\n", r"extensions.severity.grid must be one of"),
    ("palette: {enforce: {strict: true}}\n", "palette.enforce must be strict, warn or off"),
    ("typography: {visual_title: {font: Arial, 1: x, null: y}}\n",
     "typography.visual_title: unknown keys 1, None"),
])
def test_wrong_types_are_errors_not_crashes(tmp_path: Path, body: str, match: str):
    """Found by fuzzing guidelines files: a mapping where a name was expected, or keys that
    aren't text, raised TypeError tracebacks instead of a GuidelinesError (exit 2)."""
    f = tmp_path / "g.yaml"
    f.write_text(body)
    with pytest.raises(guidelines.GuidelinesError, match=match):
        guidelines.load(f)


# --- unknown keys: refused, naming what is allowed there -------------------------------------

@pytest.mark.parametrize(("body", "match"), [
    # Keys from before the current schema are unknown keys like any other: refused, naming what
    # is allowed there (and the closest real key when there is one), never ignored.
    ("grid: {size: 8}\n", r"unknown key grid\. Known here: canvas, defaults_version, extensions"),
    ("canvas: {margin: 16}\n", r"unknown key canvas\.margin\. Known here: height, tooltip, width"),
    ("check: {severity: {grid: warning}}\n", r"unknown key check\."),
    ("typography: {title: {size: 12}}\n", (r"unknown key typography\.title\. Known here: body, "
                                           r"page_title, visual_title")),
    ("typography: {callout: {size: 28}}\n", r"unknown key typography\.callout\..*extensions:"),
    ("spacing: {margn: 16}\n", r"unknown key spacing\.margn \(did you mean margin\?\)"),
])
def test_an_unknown_key_is_refused_with_what_is_allowed_there(tmp_path: Path, body: str, match: str):
    f = tmp_path / "g.yaml"
    f.write_text(body)
    with pytest.raises(guidelines.GuidelinesError, match=match):
        guidelines.load(f)


def test_an_unknown_key_names_the_file_that_carries_it(tmp_path: Path):
    org = tmp_path / "org.yaml"
    org.write_text("name: Org\n")
    report = tmp_path / "R.Report"
    report.mkdir()
    (report / ".blueprint.yaml").write_text("canvas: {margin: 16}\n")
    with pytest.raises(guidelines.GuidelinesError, match=r"\.blueprint\.yaml: unknown key canvas\.margin"):
        guidelines.load(org, report)


def test_the_shipped_template_and_example_load():
    """template/guidelines.template.yaml is what a client starts from: it must be accepted as
    written, and so must the example this repo ships."""
    root = Path(__file__).resolve().parent.parent
    template = guidelines.load(root / "template" / "guidelines.template.yaml")
    assert (template.spacing, template.page.density_policy) == (
        guidelines.Spacing(grid=8, margin=16, gutter=16), "data")
    assert sorted(template.typography) == ["header", "textbox", "title"]
    example = guidelines.load(root / "guidelines" / "example.yaml")
    assert (example.spacing.margin, example.page.max_visuals) == (16, 6)


# --- typography: three core roles, mapped to the internal checking roles ------------------

def test_core_roles_map_to_internal_roles(tmp_path: Path):
    f = tmp_path / "g.yaml"
    f.write_text("typography:\n"
                 "  page_title: {font: Segoe UI Semibold, size: 20}\n"
                 "  visual_title: {font: Segoe UI, size: 12}\n"
                 "  body: {font: Segoe UI, size: 10}\n")
    g = guidelines.load(f)
    assert sorted(g.typography) == ["header", "textbox", "title"]
    assert g.typography["header"] == guidelines.FontRule(("Segoe UI Semibold",), (20.0,))


def test_extension_roles_come_from_extensions(tmp_path: Path):
    f = tmp_path / "g.yaml"
    f.write_text("typography: {visual_title: {size: 12}}\n"
                 "extensions:\n"
                 "  typography:\n"
                 "    callout: {font: Segoe UI Light, size: 32}\n"
                 "    card_label: {font: Arial, size: 14}\n")
    g = guidelines.load(f)
    assert sorted(g.typography) == ["callout", "card_label", "title"]
    assert g.typography["callout"].sizes == (32.0,)


def test_a_core_role_under_extensions_is_refused(tmp_path: Path):
    f = tmp_path / "g.yaml"
    f.write_text("extensions: {typography: {page_title: {size: 20}}}\n")
    with pytest.raises(guidelines.GuidelinesError,
                       match="extensions.typography.page_title: unknown role"):
        guidelines.load(f)


# --- the core 20%: a key outside it is refused, never silently ignored ----------------------


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "g.yaml"
    path.write_text("version: 1\nname: T\n" + body, encoding="utf-8")
    return path


@pytest.mark.parametrize(("body", "names"), [
    ("spacing: {grid: 8, margn: 16}", ("spacing.margn", "margin")),       # a typo in a core sub-key
    ("palette: {categoricals: ['#FFFFFF']}", ("palette.categoricals", "categorical")),
    ("page: {max_visual: 6}", ("page.max_visual", "max_visuals")),
    ("spacingg: {grid: 8}", ("spacingg", "spacing")),                      # a typo in a section
    ("canvas: {width: 8, bleed: 4}", ("canvas.bleed", "")),                # a key the core doesn't have
])
def test_a_key_outside_the_core_is_refused_with_the_closest_one_named(tmp_path, body, names):
    """It used to load: `spacing: {margn: 16}` left margin at its default and checked nothing, so
    the client's file said one thing and `bp check` did another. "Refuse rather than surprise"."""
    key, suggestion = names
    with pytest.raises(guidelines.GuidelinesError) as err:
        guidelines.load(_write(tmp_path, body))
    assert key in str(err.value)
    if suggestion:
        assert f"did you mean {suggestion}" in str(err.value)


def test_extensions_stay_open_so_an_extension_can_add_its_own_keys(tmp_path):
    """`extensions:` is the pass-through (docs/extensions.md): the core reads five sub-keys
    and must not refuse the rest, or no extension could ship without a core change."""
    rules = guidelines.load(_write(tmp_path, "extensions:\n  conditional_formatting: {rules: []}\n"))
    assert rules.raw["extensions"]["conditional_formatting"] == {"rules": []}


def test_core_keys_lists_exactly_what_defaults_yaml_ships():
    """CORE_KEYS is what the loader accepts and defaults.yaml is what ships: a key in one and not
    the other means a client can write something the defaults never mention, or the reverse."""
    defaults = yaml.safe_load(guidelines.DEFAULTS.read_text(encoding="utf-8"))
    for section, value in defaults.items():
        if section == guidelines.PASS_THROUGH:  # the defaults of the extension keys the core reads
            assert set(value) <= set(guidelines.EXTENSION_KEYS)
            continue
        assert section in guidelines.CORE_KEYS, f"defaults.yaml ships {section}, CORE_KEYS doesn't"
        if isinstance(value, dict):
            assert set(value) <= set(guidelines.CORE_KEYS[section]), section


# --- layer 4: one flag for the whole core file ----------------------------------------------


def test_set_reads_each_value_as_yaml():
    """`--set KEY=VALUE` is the whole file: the key is a dotted path and the value keeps its
    type, including a hex colour, which YAML alone would read as a comment."""
    assert guidelines.overrides_from([
        "spacing.grid=8", "page.require_title=true", "page.max_visuals=null",
        "palette.text=#333333", 'palette.categorical=["#4E79A7", "#F28E2B"]',
        "typography.body.font=Segoe UI Light", "extensions.severity.grid=warning",
    ]) == {
        "spacing": {"grid": 8},
        "page": {"require_title": True, "max_visuals": None},
        "palette": {"text": "#333333", "categorical": ["#4E79A7", "#F28E2B"]},
        "typography": {"body": {"font": "Segoe UI Light"}},
        "extensions": {"severity": {"grid": "warning"}},
    }


def test_set_merges_rather_than_replaces_a_section():
    assert guidelines.overrides_from(["spacing.grid=8", "spacing.margin=16"]) == {
        "spacing": {"grid": 8, "margin": 16}}


def test_no_settings_is_no_layer():
    assert guidelines.overrides_from(None) is None and guidelines.overrides_from([]) is None


@pytest.mark.parametrize("setting", ["spacing.grid", "=8", "spacing..grid=8", " =8"])
def test_a_malformed_setting_is_refused(setting):
    with pytest.raises(guidelines.GuidelinesError, match="--set"):
        guidelines.overrides_from([setting])


def test_set_is_the_highest_layer_and_is_checked_like_a_file(tmp_path):
    """It outranks the guidelines file, and a key outside the core is refused there too — the
    layer is named 'command line' so the message says where the bad key came from."""
    path = _write(tmp_path, "spacing: {grid: 8, margin: 16}")
    assert guidelines.load(path, overrides=guidelines.overrides_from(["spacing.grid=4"])).spacing.grid == 4
    with pytest.raises(guidelines.GuidelinesError, match="command line: unknown key spacing.margn"):
        guidelines.load(path, overrides=guidelines.overrides_from(["spacing.margn=4"]))
