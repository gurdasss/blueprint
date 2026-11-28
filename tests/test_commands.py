"""The four verbs (describe, new, apply, check) and the commands they replaced.

A retired command is refused by name with its replacement (as a retired guidelines key is),
and no text Blueprint shows names a command that doesn't exist: agents follow hints, and a stale
one sends them to a refusal."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from blueprint.cli import RETIRED, build_parser, main

ROOT = Path(__file__).resolve().parent.parent
VERBS = {"describe", "new", "apply", "check", "mcp"}
# Where a `bp <word>` may name a retired command: the refusal table itself, and history.
HISTORY = {"blueprint/pbir/schema.md"}  # probe records: what each command did when it ran


def _subcommands() -> set[str]:
    sub = next(a for a in build_parser()._actions if getattr(a, "choices", None))
    return set(sub.choices)


def test_the_cli_is_four_verbs_and_the_server():
    assert _subcommands() == VERBS


@pytest.mark.parametrize("old", sorted(RETIRED))
def test_a_retired_command_is_refused_with_its_replacement(old, capsys):
    assert main([old, "--report", "x"]) == 2
    err = capsys.readouterr().err
    assert f"`bp {old}` was replaced; use " in err
    named = re.findall(r"\bbp ([a-z]+)", RETIRED[old])
    assert named and set(named) <= VERBS, RETIRED[old]


def _shipped_text() -> list[Path]:
    files = [*ROOT.glob("blueprint/**/*.py"), *ROOT.glob("blueprint/**/*.yaml"),
             *ROOT.glob("blueprint/**/*.md"), *ROOT.glob("template/*"),
             ROOT / "action.yml", *ROOT.glob("scripts/*.sh"), ROOT / "README.md",
             ROOT / "vscode-extension" / "README.md", ROOT / "docs" / "copilot-checklist.md"]
    return [f for f in files if f.is_file() and "schemas" not in f.parts
            and f.relative_to(ROOT).as_posix() not in HISTORY]


def test_no_shipped_text_names_a_command_that_is_gone():
    """`bp <word>` in code, hints, templates and docs is one of the verbs, except in a sentence
    that says what replaced it."""
    stale = []
    for f in _shipped_text():
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for word in re.findall(r"\bbp ([a-z][a-z-]*)", line):
                if word in RETIRED and not re.search(r"replaced|now `bp|old `bp|before v0\.14|"
                                                     r"\(now ", line):
                    stale.append(f"{f.relative_to(ROOT)}:{n}: bp {word}")
    assert stale == []


@pytest.mark.parametrize("argv, flag", [
    (["apply", "--report", "r", "--theme", "--take-over"], "--take-over"),
    (["apply", "--report", "r", "--theme", "--visuals", "v"], "--visuals"),
    (["apply", "--report", "r", "--snap", "Overview", "--replace-theme"], "--replace-theme"),
    (["apply", "spec.yaml", "--report", "r", "--replace-theme"], "--replace-theme"),
    (["new", "project", "p", "--guidelines", "g.yaml"], "--guidelines"),
    (["new", "project", "p", "--set", "spacing.grid=4"], "--set"),
])
def test_a_flag_that_does_nothing_here_is_refused(argv, flag, tmp_path, capsys, monkeypatch):
    """Refuse rather than ignore: a flag given with a kind it doesn't belong to."""
    monkeypatch.chdir(tmp_path)
    assert main(argv) == 2
    assert flag in capsys.readouterr().err
    assert not (tmp_path / "p").exists()


def test_apply_takes_one_kind_per_run(capsys):
    assert main(["apply", "--report", "r"]) == 2
    assert "nothing to apply" in capsys.readouterr().err
    assert main(["apply", "s.yaml", "--report", "r", "--theme"]) == 2
    assert "specs and --theme in one run" in capsys.readouterr().err
