"""The limits the spec decides after its review, and one parse of the probe under them."""

from __future__ import annotations

import json
import re
import resource
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "01"))

LIMITS = {
    "budget": (256, 192, 65_536),
    "recover": (1_024, 288, 16_384),
    "state": (1 << 20, 80 << 10, 48 << 20),
    "memory": (256 << 20, 0, 256 << 20),
}
READS = (1_024, 160, 32_768)
OWN_READS = dict.fromkeys(("d", "fsharp", "gleam", "julia"), (1_024, 1_024, 262_144))
OWN_READS |= {"markdown": (1_024, 192, 65_536), "rst": (256, 16, 4_096)}
COUNTS = {"budget": "calls", "recover": "recover", "state": "state", "memory": "heap", "reads": "reads"}


def limits(grammar: str) -> dict[str, tuple[int, int, int]]:
    return LIMITS | {"reads": OWN_READS.get(grammar, READS)}


def options(grammar: str, *without: str) -> list[str]:
    named = [f"{k}={','.join(map(str, v))}" for k, v in limits(grammar).items() if k not in without]
    return [*named, "chunk=1024", "aligned"]


def share(row: dict, name: str) -> float:
    """How much of the limit *name* the parse in *row* spent; over 1 is a stop."""
    floor, per_kb, cap = limits(row["grammar"])[name]
    return row[COUNTS[name]] / min(floor + per_kb * row["bytes"] // 1024, cap)


def parse(probe: str, grammar: str, path: str, chosen: list[str], *, stack_kb: int = 2048, deadline: int = 40) -> dict:
    """One parse in a child with 4 GB, a deadline, and the stack of a rayon worker unless told otherwise.

    ``ok``, ``stopped`` (with ``by``, empty for a scanner's own error), ``died`` or ``deadline``. The heap is not
    judged after the parse: it is a peak, and the parser judges it only at a callback.
    """

    def bound() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_STACK, (stack_kb << 10, stack_kb << 10))

    row = {"grammar": grammar, "path": path, "by": [], "total_s": 0.0}
    command = [probe, "one", grammar, path, *chosen]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=deadline, preexec_fn=bound)
    except subprocess.TimeoutExpired:
        return row | {"outcome": "deadline", "total_s": float(deadline)}
    if done.returncode:
        return row | {"outcome": "died", "said": f"{done.returncode} {done.stderr.strip()[-70:]}"}
    row |= json.loads(done.stdout)
    if seen := re.search(r"merge depth (\d+) scanner stack (\d+)", done.stderr):
        row["merge_depth"], row["scanner_stack"] = int(seen[1]), int(seen[2])
    late = share(row, "reads") > 1 and any(option.startswith("reads=") for option in chosen)
    row["outcome"] = "ok" if row["parsed"] and not late else "stopped"
    if row["outcome"] == "stopped":
        row["by"] = [name for name in COUNTS if share(row, name) > 1]
    return row
