"""Defaults-first must not change output: a byte-for-byte record of what Blueprint builds today.

`tests/golden/defaults-regression.json` holds a SHA-256 of every file the demo (all ten demo specs
on all six shipped layouts, plus `--snap` and `--theme`) and the two example specs write, and every
region each shipped layout resolves to on several canvases. A change that moves a default from a
file into Blueprint (a layout's row heights, a header's title, a value moving into defaults.yaml)
must leave every entry as it is. Regenerate it only for an intended output change, with
BLUEPRINT_UPDATE_GOLDEN=1, and review the diff.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from blueprint import __version__, layouts, manifest
from blueprint.cli import main

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = Path(__file__).resolve().parent / "golden" / "defaults-regression.json"
GUIDE = ROOT / "guidelines" / "example.yaml"
LAYOUT_DIRS = (ROOT / "guidelines" / "layouts", ROOT / "blueprint" / "starter" / "layouts",
               Path(__file__).resolve().parent / "pinned-layouts")
FRAMES = {  # canvas, grid, margin, gutter: the example's, Desktop's default and probe 52's sizes
    "1280x720/8/16/16": layouts.Frame(1280, 720, 8, 16, 16),
    "1920x1080/8/16/16": layouts.Frame(1920, 1080, 8, 16, 16),
    "1366x768/8/16/24": layouts.Frame(1366, 768, 8, 16, 24),
    "960x720/4/8/8": layouts.Frame(960, 720, 4, 8, 8),
    "400x300/8/8/8": layouts.Frame(400, 300, 8, 8, 8),
}
EPOCH = "1767225600"  # 2026-01-01T00:00:00Z: a deterministic manifest


def _bytes(path: Path) -> bytes:
    data = path.read_bytes()
    if path.name == manifest.FILE:  # the manifest names Blueprint's version: a release isn't a change
        data = data.replace(f'"blueprint_version": "{__version__}"'.encode(), b'"blueprint_version": ""')
    return data


def _digests(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(_bytes(p)).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and ".pbi" not in p.parts}


def _layouts() -> dict[str, object]:
    out: dict[str, object] = {}
    for directory in LAYOUT_DIRS:
        for path in sorted(directory.glob("*.yaml")):
            for label, frame in FRAMES.items():
                key = f"{directory.relative_to(ROOT).as_posix()}/{path.stem}@{label}"
                try:
                    layout = layouts.load(path.stem, (directory,), frame)
                except layouts.LayoutError as exc:
                    out[key] = f"error: {str(exc).replace(str(ROOT), '<root>')}"
                    continue
                out[key] = {"regions": [[r.key, r.rect.x, r.rect.y, r.rect.width, r.rect.height,
                                         r.visual] for r in layout.regions],
                            "notes": list(layout.notes)}
    return out


def _examples(tmp_path: Path) -> dict[str, object]:
    out: dict[str, object] = {}
    for spec in sorted((ROOT / "examples").glob("*.yaml")):
        dest = tmp_path / spec.stem
        shutil.copytree(ROOT / "fixtures" / "02-card-and-chart", dest)
        report = dest / "Fixture.Report"
        assert main(["apply", str(spec), "--report", str(report), "--guidelines", str(GUIDE)]) == 0
        out[spec.name] = _digests(report)
    return out


def _demo(tmp_path: Path) -> dict[str, str]:
    env = {**os.environ, "DEMO": str(tmp_path / "demo"), "SOURCE_DATE_EPOCH": EPOCH,
           "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    done = subprocess.run(["bash", str(ROOT / "scripts" / "demo.sh")], env=env, capture_output=True,
                          text=True, check=False, timeout=300)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    return _digests(tmp_path / "demo" / "project" / "Fixture.Report")


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_output_is_unchanged_byte_for_byte(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", EPOCH)
    got = {"layouts": _layouts(), "examples": _examples(tmp_path), "demo": _demo(tmp_path)}
    if os.environ.get("BLUEPRINT_UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for section in expected:
        assert sorted(got[section]) == sorted(expected[section]), f"{section}: set of entries changed"
        for key in expected[section]:
            assert got[section][key] == expected[section][key], f"{section}: {key} changed"
