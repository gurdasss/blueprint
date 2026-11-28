#!/usr/bin/env bash
# Save what an agent did to a Copilot eval folder (scripts/copilot_eval_setup.sh), then reset the
# folder for the next task:
#
#   bash scripts/copilot_eval_capture.sh [--chat] /mnt/c/Users/<you>/bp-copilot-eval task1
#
# Writes one file, <folder>-runs/<YYYYmmdd-HHMMSS>-<label>.txt, holding
# scripts/copilot_eval_report.py's grade and the full diff against the baseline, new files
# included. The runs folder sits beside the eval folder, not in it, so an agent can't read an
# earlier run. Then `git reset --hard && git clean -fd`, unless --keep is given.
# --chat also adds the chat you copied from Copilot (the Windows clipboard) to the file, as
# scripts/copilot_eval_chat.py does; that script adds one to a run already saved.
# Uses the repository's .venv when no virtualenv is active.
set -euo pipefail
keep=0; chat=0
while [[ "${1:-}" == --* ]]; do
  case "$1" in
    --keep) keep=1 ;;
    --chat) chat=1 ;;
    *) echo "unknown option $1 (nothing was written)" >&2; exit 2 ;;
  esac
  shift
done
dir="${1:?usage: copilot_eval_capture.sh [--keep] [--chat] <eval folder> <label>}"
label="${2:?usage: copilot_eval_capture.sh [--keep] [--chat] <eval folder> <label>}"
dir="$(cd "$dir" && pwd)"
if [[ ! -f "$dir/baseline-check.txt" || ! -d "$dir/.git" ]]; then
  echo "$dir isn't an eval folder (no baseline-check.txt or .git); nothing was written" >&2
  exit 2
fi
here="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -z "${VIRTUAL_ENV:-}" && -f "$here/.venv/bin/activate" ]]; then
  source "$here/.venv/bin/activate"
fi

runs="$dir-runs"
mkdir -p "$runs"
out="$runs/$(date +%Y%m%d-%H%M%S)-${label//[^A-Za-z0-9._-]/_}.txt"

grade="$(python3 "$here/scripts/copilot_eval_report.py" "$dir")"   # before the index below

# A throwaway index, so new files show in the diff without touching the folder's own index.
index="$(mktemp)"; rm -f "$index"   # git makes it; an empty file is no index
trap 'rm -f "$index"' EXIT
GIT_INDEX_FILE="$index" git -C "$dir" read-tree HEAD
GIT_INDEX_FILE="$index" git -C "$dir" add -A
{
  echo "# $label  $(date '+%Y-%m-%d %H:%M:%S')"
  echo
  echo "$grade"
  echo
  echo "## Files changed"
  GIT_INDEX_FILE="$index" git -C "$dir" diff --cached --stat=200 HEAD
  echo
  echo "## Diff"
  GIT_INDEX_FILE="$index" git -C "$dir" diff --cached HEAD
} > "$out"
if [[ "$chat" == 1 ]]; then
  python3 "$here/scripts/copilot_eval_chat.py" "$dir" "$(basename "$out")" </dev/null ||
    echo "The run is saved without the chat; add it with scripts/copilot_eval_chat.py." >&2
fi

if [[ "$keep" == 0 ]]; then
  git -C "$dir" reset -q --hard
  git -C "$dir" clean -qfd
  echo "Saved $out; $dir is reset to its baseline."
  echo "If Power BI Desktop has the report open on a page the task made, it now reports" \
       "'ActivePageName not found': close it without saving and reopen. The files are fine."
else
  echo "Saved $out; $dir was left as it is (--keep)."
fi
