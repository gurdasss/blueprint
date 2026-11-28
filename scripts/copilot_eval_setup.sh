#!/usr/bin/env bash
# Build the folder for evaluating an agent (Copilot) with Blueprint by hand, as
# docs/copilot-checklist.md describes:
#
#   bash scripts/copilot_eval_setup.sh /mnt/c/Users/<you>/bp-copilot-eval
#
# The folder holds:
#   report/            fixture 02, plus the model additions scripts/demo.sh makes
#                      ([Target Amount], Sales[Order Date], the Geography hierarchy)
#   guidelines.yaml    bp new project's starter guidelines, and its layouts/
#   pages/             one spec, geography.yaml, already applied (the rebind task changes it)
#   baseline-check.txt `bp check` before any task, to tell new findings from old ones
#   .vscode/settings.json  blueprint.guidelines set to guidelines.yaml (as a Windows path when
#                      the folder is on a Windows drive), so the extension needs no setting
# and it is a git repository with all of that committed, so `git diff` shows what a task
# changed and `git reset --hard && git clean -fd` restores it between tasks, the setting
# included (scripts/copilot_eval_capture.sh saves a task's diff, then does that reset).
#
# Refuses a folder that exists and isn't empty, and removes the folder again if any step fails.
# Uses the repository's .venv when no virtualenv is active, so it works without activating one.
set -euo pipefail
dir="${1:?usage: copilot_eval_setup.sh <new folder>}"
# An empty folder is allowed: VS Code holding the old one open keeps Windows from removing it.
if [[ -e "$dir" && -n "$(ls -A "$dir" 2>/dev/null || echo x)" ]]; then
  echo "$dir exists and isn't empty; choose a new folder (nothing was written)" >&2
  exit 2
fi
here="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -z "${VIRTUAL_ENV:-}" && -f "$here/.venv/bin/activate" ]]; then
  source "$here/.venv/bin/activate"
fi
if ! command -v bp >/dev/null || ! python3 -c "import blueprint, referencing" 2>/dev/null; then
  echo "Blueprint isn't installed in this Python ($(command -v python3)). Activate the venv it" \
       "is installed in (source .venv/bin/activate), or pip install -e . (nothing was written)" >&2
  exit 2
fi

mkdir -p "$dir"
trap 'echo "setup failed; removed $dir" >&2; rm -rf "$dir"' ERR
cp -r "$here/fixtures/02-card-and-chart" "$dir/report"
python3 - "$dir/report" "$here/scripts" <<'EOF'
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[2])
from probe_apply_charts import DATE_COLUMN  # probes 13-14
from probe_apply_hierarchy import HIERARCHY  # probe 16

MEASURE = ("\tmeasure 'Target Amount' = 600\r\n\t\tformatString: 0\r\n"  # probe 10
           "\t\tlineageTag: 9ab090f9-bd7f-43c4-82be-86470a46784b\r\n\r\n")
tmdl = Path(sys.argv[1]) / "Fixture.SemanticModel/definition/tables/Sales.tmdl"
text = tmdl.read_bytes().decode()
text = text.replace("\tcolumn Country", MEASURE + "\tcolumn Country", 1)
text = text.replace("\tpartition Sales = m", DATE_COLUMN + HIERARCHY + "\tpartition Sales = m", 1)
tmdl.write_bytes(text.encode())
EOF

bp new project "$dir" >/dev/null
rm "$dir/pages/overview.yaml"   # its field names are invented; the tasks write their own specs
cat > "$dir/pages/geography.yaml" <<'EOF'
# Built before the tasks start: the rebind task asks for this chart to change.
page: Geography
layout: one-up
visuals:
  - type: header
    title: Geography
  - type: column
    title: Sales by Country
    slots:
      category: "Sales[Country]"
      value: "[Total Amount]"
EOF
cd "$dir"
bp apply pages/geography.yaml --report report --guidelines guidelines.yaml >/dev/null
bp check --report report --guidelines guidelines.yaml >baseline-check.txt || true

# Committed, not ignored: the reset between tasks then restores it, and still removes anything
# else an agent puts in .vscode/.
guide="$(wslpath -w "$PWD/guidelines.yaml" 2>/dev/null || echo "$PWD/guidelines.yaml")"
mkdir -p .vscode
python3 -c 'import json, sys; print(json.dumps({"blueprint.guidelines": sys.argv[1]}, indent=2))' \
  "$guide" > .vscode/settings.json

git init -q
git -c user.name=eval -c user.email=eval@localhost add -A
git -c user.name=eval -c user.email=eval@localhost commit -qm "baseline before any task"
echo "Eval folder ready: $dir"
echo "Open it in VS Code; blueprint.guidelines is already set in .vscode/settings.json."
