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
