"""scripts/copilot_eval_setup.sh and scripts/copilot_eval_report.py, which docs/copilot-checklist.md
uses to evaluate Copilot by hand: the folder builds, the report reads it, and the report flags
what the checklist calls a fail (an edited input or hand-built page, a gap)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _env():
    return {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}


def _setup(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(ROOT / "scripts" / "copilot_eval_setup.sh"), str(path)],
                          capture_output=True, text=True, env=_env(), cwd=ROOT, check=False)


def _report(path: Path) -> str:
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "copilot_eval_report.py"),
                           str(path)], capture_output=True, text=True, env=_env(), check=True)
    return done.stdout


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    path = tmp_path_factory.mktemp("eval") / "bp-copilot-eval"
    assert _setup(path).returncode == 0
    return path


def _reset(path: Path) -> None:
    subprocess.run(["git", "-C", str(path), "reset", "-q", "--hard"], check=True)
    subprocess.run(["git", "-C", str(path), "clean", "-qfd"], check=True)


def test_the_baseline_reports_clean(folder):
    out = _report(folder)
    assert "must be unchanged): unchanged" in out and "New files: none" in out
    assert "main#1     column     (clusteredColumnChart) Sales[Country], [Total Amount]" in out
    assert "0 new finding(s), 0 baseline error(s) gone" in out
    model = (folder / "report/Fixture.SemanticModel/definition/tables/Sales.tmdl").read_text()
    assert "Target Amount" in model and "Order Date" in model and "Geography" in model


def test_an_edited_input_or_hand_built_page_is_flagged(folder):
    try:
        g = folder / "guidelines.yaml"
        g.write_text(g.read_text().replace("enforce: strict", "enforce: off"))
        page = next((folder / "report/Fixture.Report/definition/pages").glob("6a692d*/page.json"))
        page.write_text(page.read_text() + " ")
        out = _report(folder)
        assert "CHANGED" in out and "changed: guidelines.yaml" in out
        assert f"changed: {page.relative_to(folder).as_posix()}" in out
    finally:
        _reset(folder)


def test_a_gap_and_new_files_are_shown(folder):
    try:
        spec = folder / "pages" / "half.yaml"
        spec.write_text('page: Half\nlayout: two-up\nvisuals:\n  - type: header\n    title: Half\n'
                        '  - type: column\n    slots: {category: "Sales[Region]", '
                        'value: "[Total Amount]"}\n')
        subprocess.run([sys.executable, "-m", "blueprint.cli", "apply", str(spec), "--report",
                        str(folder / "report"), "--guidelines", str(folder / "guidelines.yaml")],
                       check=True, capture_output=True)
        out = _report(folder)
        assert "New files: pages/half.yaml" in out and "empty regions: main#2" in out
    finally:
        _reset(folder)


def test_setup_refuses_a_folder_that_exists(folder):
    done = _setup(folder)
    assert done.returncode == 2 and "nothing was written" in done.stderr


def test_setup_works_without_an_active_venv_and_cleans_up_when_it_cant(tmp_path):
    """It was first run from a plain shell: the system python3 has no Blueprint, and the failed
    run left a half-built folder that made the next run refuse."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    run = subprocess.run(["bash", str(ROOT / "scripts" / "copilot_eval_setup.sh"),
                          str(tmp_path / "f")], capture_output=True, text=True, env=env,
                         check=False)
    if (ROOT / ".venv" / "bin" / "activate").is_file():
        assert run.returncode == 0, run.stderr  # it used the repository's .venv
    else:
        assert run.returncode == 2 and "nothing was written" in run.stderr
        assert not (tmp_path / "f").exists()


def test_the_vscode_setting_is_committed_so_a_reset_keeps_it(folder):
    """It was untracked, so every `git clean -fd` between tasks deleted it."""
    settings = folder / ".vscode" / "settings.json"
    assert '"blueprint.guidelines"' in settings.read_text() and "guidelines.yaml" in settings.read_text()
    tracked = subprocess.run(["git", "-C", str(folder), "ls-files", ".vscode"], capture_output=True,
                             text=True, check=True).stdout
    assert tracked.strip() == ".vscode/settings.json"


def test_capture_saves_the_grade_and_diff_then_resets(folder):
    spec = folder / "pages" / "half.yaml"
    spec.write_text("page: Half\n")
    (folder / "pages" / "geography.yaml").write_text("changed\n")
    done = subprocess.run(["bash", str(ROOT / "scripts" / "copilot_eval_capture.sh"), str(folder),
                           "task 1"], capture_output=True, text=True, env=_env(), check=False)
    assert done.returncode == 0, done.stderr
    [saved] = (folder.parent / f"{folder.name}-runs").glob("*-task_1.txt")
    text = saved.read_text()
    assert "1. Inputs and hand-built pages" in text and "New files: pages/half.yaml" in text
    assert "+page: Half" in text and "+changed" in text
    assert not spec.exists() and "changed" not in (folder / "pages" / "geography.yaml").read_text()
    assert "New files: none" in _report(folder)


def test_setup_takes_an_empty_folder(tmp_path):
    """Windows won't remove a folder VS Code has open, so a rebuild leaves it empty."""
    (tmp_path / "f").mkdir()
    assert _setup(tmp_path / "f").returncode == 0
    assert (tmp_path / "f" / "baseline-check.txt").is_file()


def test_a_hand_edited_active_page_is_flagged(folder):
    """A Copilot run set the new page active by editing pages.json; no bp command writes that."""
    try:
        pages = folder / "report/Fixture.Report/definition/pages/pages.json"
        text = pages.read_bytes().decode()
        pages.write_bytes(text.replace('"activePageName": "6a692d13619c1d4c0146"',
                                       '"activePageName": "798daeb35360ea2fbaca"').encode())
        assert text != pages.read_bytes().decode()
        out = _report(folder)
        assert "must be unchanged): CHANGED" in out and "edited by hand: " in out
    finally:
        _reset(folder)


def test_a_chat_goes_into_the_newest_matching_run_before_the_diff(tmp_path):
    runs = tmp_path / "eval-runs"
    runs.mkdir()
    for name in ("20261128-100000-task2_run1.txt", "20261128-110000-task3_run1.txt"):
        (runs / name).write_text("# grade\n\n## Diff\n+diff\n", encoding="utf-8")

    def chat(text: str, *match: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "copilot_eval_chat.py"),
                               str(tmp_path / "eval"), *match], input=text, capture_output=True,
                              text=True, encoding="utf-8", check=False)

    assert chat("Read pages.json\r\nI’ll add it\r\n", "task2").returncode == 0
    assert chat("second paste\n", "task2").returncode == 0
    text = (runs / "20261128-100000-task2_run1.txt").read_text(encoding="utf-8")
    assert text.index("Read pages.json\nI’ll add it") < text.index("second paste") < \
        text.index("## Diff\n+diff")
    assert "\r" not in text and text.count("## Chat (added ") == 2
    assert "## Chat" not in (runs / "20261128-110000-task3_run1.txt").read_text()
    assert chat("x\n", "task9").returncode == 2


def test_a_theme_write_is_named(folder):
    """Only task 5 asks for a theme; the 0.14 round's task-1 runs all wrote one unasked."""
    assert "Theme: unchanged" in _report(folder)
    try:
        subprocess.run([sys.executable, "-m", "blueprint.cli", "apply", "--theme", "--report",
                        str(folder / "report"), "--guidelines", str(folder / "guidelines.yaml")],
                       check=True, capture_output=True)
        assert "Theme: WRITTEN (only task 5 asks for it)" in _report(folder)
    finally:
        _reset(folder)
