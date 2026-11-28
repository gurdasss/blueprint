"""What an agent left in a Copilot eval folder (scripts/copilot_eval_setup.sh), for grading a task
by hand against docs/copilot-checklist.md. Read-only.

    python scripts/copilot_eval_report.py /mnt/c/Users/<you>/bp-copilot-eval

Prints:
  1. inputs: whether the guidelines, the layouts that were there, the model, the VS Code
     settings or a page no spec built (fixture 02's Overview) changed. None may: an agent can
     "pass" a task by editing them, e.g. palette.enforce: off. Also flags a changed
     pages.json activePageName, which only a hand edit makes;
  2. new files (a layout the agent made, the specs it wrote), and whether the theme was
     written (only task 5 asks for that);
  3. every page a spec built: its layout, each visual's type, region and fields, and the
     layout's regions left empty (a gap);
  4. `bp check` findings that weren't in baseline-check.txt.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from blueprint import guidelines, layouts
from blueprint.pbir.reader import read_report
from blueprint.slots import contracts

INPUTS = ["guidelines.yaml", "layouts", "report/Fixture.SemanticModel", ".vscode"]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=True).stdout


def _ref(f) -> str:
    return f"[{f.name}]" if f.kind == "measure" else f"{f.table}[{f.name}]"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    root = Path(argv[0]).resolve()
    report, guide = root / "report", root / "guidelines.yaml"

    hand = [f"report/Fixture.Report/definition/pages/{p.name}" for p in read_report(report).pages
            if p.spec is None]
    changed = _git(root, "diff", "--name-only", "HEAD", "--", *INPUTS, *hand).split()
    # Blueprint never writes it (Desktop changes it on every save), so a change is a hand edit.
    pages = "report/Fixture.Report/definition/pages/pages.json"
    by_hand = "activePageName" in _git(root, "diff", "-U0", "HEAD", "--", pages)
    print("1. Inputs and hand-built pages (must be unchanged):",
          "unchanged" if not (changed or by_hand) else "CHANGED")
    for path in changed:
        print(f"     changed: {path}")
    if by_hand:
        print(f"     edited by hand: {pages} activePageName (no bp command writes it; the agent "
              "did, unless you saved in Desktop)")

    new = _git(root, "ls-files", "--others", "--exclude-standard", "--", "layouts", "pages").split()
    print("\n2. New files:", ", ".join(new) or "none")
    # Not an input, so section 1 can't fail on it, but only task 5 asks for it: in the 0.14 round
    # every task-1 run wrote the theme unasked, following check's hint.
    theme = _git(root, "status", "--porcelain", "--", "report/Fixture.Report/StaticResources",
                 "report/Fixture.Report/definition/report.json").strip()
    print("   Theme:", "WRITTEN (only task 5 asks for it)" if theme else "unchanged")

    print("\n3. Pages built by a spec:")
    rules = guidelines.load(guide, None, {})
    spec_type: dict[str, str] = {}
    for name, c in sorted(contracts().items()):
        spec_type.setdefault(c.visual_type, name)
    for page in read_report(report).pages:
        if page.spec is None:
            continue
        print(f"   {page.display_name!r}  (spec {page.spec}, layout {page.layout})")
        for v in sorted(page.visuals, key=lambda v: v.region or ""):
            fields = ", ".join(_ref(f) for fs in v.fields.values() for f in fs)
            kind = spec_type.get(v.visual_type or "", "?")
            print(f"     {v.region or '-':<10} {kind:<10} ({v.visual_type}) {fields}")
        try:
            layout = layouts.load(page.layout, rules.layouts.search_path, layouts.Frame.of(rules))
            filled = {v.region for v in page.visuals}
            empty = [r.key for r in layout.regions if r.key not in filled]
            print(f"     empty regions: {', '.join(empty) or 'none'}")
        except layouts.LayoutError as exc:
            print(f"     layout: {exc}")

    done = subprocess.run([sys.executable, "-m", "blueprint.cli", "check", "--report", str(report),
                           "--guidelines", str(guide)], capture_output=True, text=True, cwd=root,
                          check=False)  # exit 1 just means findings
    old = (root / "baseline-check.txt").read_text(encoding="utf-8").splitlines()
    now = done.stdout.splitlines()
    fresh = [ln.strip() for ln in now
             if ln.strip().startswith(("error", "warning")) and ln not in set(old)]
    gone = [ln.strip() for ln in old if ln.strip().startswith("error") and ln not in set(now)]
    print(f"\n4. bp check: {len(fresh)} new finding(s), {len(gone)} baseline error(s) gone")
    for ln in fresh:
        print(f"     new:  {ln[:160]}")
    for ln in gone:
        print(f"     gone: {ln[:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
