"""Try the draft of the marking script on a copy of ``agents/``, and print what its check says before and after.

The copy is in a temporary directory. The list is made up for the trial: its states are not the sort's.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import draft_mark_the_heads as marker  # noqa: E402

AGENTS = HERE.parents[2]
DAY = [["2026-12-11", 130]]
TWO = [["2026-12-07", 125], ["2026-12-11", 130]]
SUCCESSOR = [["the plan", "2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md"]]
FIELDS = {
    "built": {"built": DAY},
    "in part": {"built": DAY, "what": "one half", "left": "the other half"},
    "as another page": {"built": TWO, "successors": SUCCESSOR},
    "in part as another page": {"built": DAY, "successors": SUCCESSOR, "left": "its decision 4"},
    "closed": {"day": "2026-12-25", "why": "the edge stays"},
    "early": {"stale": ["resources"]},
    "early in part": {"what": "one half", "left": "the other half"},
    "stale alone": {"day": "2026-12-25", "stale": ["reach"]},
    "not built": {"reason": "nothing of it is in the tree"},
}


def copied(to: Path) -> Path:
    for path in AGENTS.rglob("*"):
        if path.is_file() and path.suffix in {".md", ".json"}:
            target = to / "agents" / path.relative_to(AGENTS)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return to / "agents"


with tempfile.TemporaryDirectory() as folder:
    agents = copied(Path(folder))
    states = list(FIELDS)
    rows = []
    for number, name in enumerate(sorted(marker.covered(agents))):
        state = states[number % len(states)]
        rows.append({"file": name, "state": state, **FIELDS[state]})
    listed = Path(folder) / "heads.json"
    listed.write_text(json.dumps(rows), encoding="utf-8")
    before = {row["file"]: (agents / row["file"]).read_text(encoding="utf-8").splitlines() for row in rows}

    def run(name: str, *flags: str) -> None:
        done = subprocess.run(
            [sys.executable, str(HERE / "draft_mark_the_heads.py"), str(agents), str(listed), *flags],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        lines = [line for line in done.stdout.splitlines() if "fault" in line or ": 2026" in line]
        shown = [*lines[:1], *lines[-1:]] if len(lines) > 1 else lines
        print(f"- {name}: exit {done.returncode}; {shown} {done.stderr.strip()[:160]}")

    def spoiled(name: str, change: Callable[[list[str]], list[str]], state: str) -> None:
        path = agents / next(row["file"] for row in rows if row["state"] == state)
        kept = path.read_text(encoding="utf-8")
        path.write_text("\n".join(change(kept.split("\n"))), encoding="utf-8")
        run(name, "--check")
        path.write_text(kept, encoding="utf-8")

    print(f"- files covered: {len(rows)}; states tried: {len(states)}")
    run("the check before the sweep", "--check")
    run("the sweep")
    run("the check after the sweep", "--check")
    lost = sum(
        any(line not in after for line in lines)
        for name, lines in before.items()
        if (after := set((agents / name).read_text(encoding="utf-8").splitlines())) is not None
    )
    print(f"- files that lost a line: {lost}")
    run("the sweep a second time")
    spoiled("one sentence with another number", lambda ls: [*ls[:2], ls[2].replace("130", "131"), *ls[3:]], "built")
    spoiled("one sentence taken out", lambda ls: ls[:2] + ls[4:], "closed")
    stray = marker.sentence(rows[0])
    spoiled("a sentence on a file listed as not built", lambda ls: [*ls[:2], stray, "", *ls[2:]], "not built")
    listed.write_text(json.dumps(rows[1:]), encoding="utf-8")
    run("a file left out of the list", "--check")
    print("\n## One sentence of each state\n")
    for row in rows[: len(states) - 1]:
        print(f"- {row['state']}: {marker.sentence(row)}")
