"""Add a Copilot chat (its tool calls, reasoning and reply, as copied from VS Code) to a run file
that scripts/copilot_eval_capture.sh saved, so the run's grade, diff and chat sit together:

    python scripts/copilot_eval_chat.py /mnt/c/Users/<you>/bp-copilot-eval [run]

Copy the chat in VS Code first: the text comes from the Windows clipboard, or from stdin when
something is piped in (`... < chat.txt`) and isn't empty. It goes into the newest run file in
<folder>-runs/, or the newest one whose name contains [run] (e.g. task2_run1), as a `## Chat`
section before `## Diff`. Run it again to add more: each paste follows the last.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

CLIPBOARD = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
             "Get-Clipboard -Raw")


def _clipboard() -> str:
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", CLIPBOARD],
                          capture_output=True, check=False)
    if done.returncode != 0:
        raise SystemExit("couldn't read the Windows clipboard; pipe the chat in instead "
                         "(nothing was written)")
    return done.stdout.decode("utf-8")


def add_chat(run_file: Path, chat: str) -> None:
    chat = chat.replace("\r\n", "\n").strip()
    if not chat:
        raise SystemExit("the chat is empty; copy it first (nothing was written)")
    text = run_file.read_text(encoding="utf-8")
    block = f"## Chat (added {datetime.now():%Y-%m-%d %H:%M:%S})\n\n{chat}\n\n"
    at = text.find("\n## Diff\n")
    text = text + "\n" + block if at < 0 else text[:at + 1] + block + text[at + 1:]
    run_file.write_text(text, encoding="utf-8")


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print(__doc__)
        return 2
    runs = Path(f"{Path(argv[0]).resolve()}-runs")
    match = argv[1] if len(argv) == 2 else ""
    files = sorted(f for f in runs.glob("*.txt") if match in f.name)
    if not files:
        where = f" with {match!r} in the name" if match else ""
        print(f"no run file{where} in {runs} (nothing was written)", file=sys.stderr)
        return 2
    chat = "" if sys.stdin.isatty() else sys.stdin.read()
    chat = chat or _clipboard()
    add_chat(files[-1], chat)
    print(f"Added the chat ({len(chat.splitlines())} lines) to {files[-1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
