"""One parse in one child: an address-space limit, a deadline, and an outcome read from the exit status."""

from __future__ import annotations

import json
import resource
import signal
import subprocess
import tempfile
from pathlib import Path

GIB = 1024**3

# Each limit is FLOOR,PER_KB,CAP, at about twice the most any ordinary file of the corpus spent.
SHARED = {
    "budget": (256, 192, 65_536),
    "bad": (4_096, 0, 4_096),
    "state": (65_536, 20_480, 16 << 20),
    "memory": (256 << 20, 0, 256 << 20),
}
READS = (1_024, 160, 32_768)
WIDE_READS = (1_024, 1_024, 262_144)
WIDE = {"d", "fsharp", "gleam", "julia"}
COUNTED = {"budget": "calls", "bad": "bad", "state": "state", "reads": "reads"}


def limits(grammar: str) -> dict[str, tuple[int, int, int]]:
    """The counted limits *grammar* parses under; four grammars whose scanners re-read a line's start get wider reads."""
    return SHARED | {"reads": WIDE_READS if grammar in WIDE else READS}


def stopped_by(row: dict) -> str:
    """The limit whose count passed it; the core's memory where no other did."""
    for name, key in COUNTED.items():
        floor, per_kb, cap = limits(row["grammar"])[name]
        if row[key] > min(floor + per_kb * row["bytes"] // 1024, cap):
            return name
    return "memory"


def _limits(memory: int):
    def apply() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply


def parse(probe: str, grammar: str, body: bytes, *options: str, memory: int = 2 * GIB, deadline: float = 10.0) -> dict:
    """Run ``probe one`` on *body* and classify it: ok, stopped, abort, memory, deadline.

    The option ``limits`` stands for every counted limit of *grammar*, the shim, and 1 KB reads.
    """
    limited = "limits" in options
    if limited:
        named = [f"{name}={','.join(map(str, triple))}" for name, triple in limits(grammar).items()]
        options = (*(option for option in options if option != "limits"), *named, "chunk=1024", "shim")
    with tempfile.NamedTemporaryFile(dir=Path(probe).parent) as handle:
        handle.write(body)
        handle.flush()
        command = [probe, "one", grammar, handle.name, *options]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=deadline, preexec_fn=_limits(memory))
        except subprocess.TimeoutExpired:
            return {"grammar": grammar, "bytes": len(body), "outcome": "deadline"}
    said = done.stderr.strip().splitlines()[-1][:160] if done.stderr.strip() else ""
    if done.returncode == 0:
        row = json.loads(done.stdout)
        row["outcome"] = "ok" if row["parsed"] else ("overflow" if row["overflow"] else "stopped")
        if limited and row["outcome"] == "stopped":
            row["stopped_by"] = stopped_by(row)
        return row
    name = signal.Signals(-done.returncode).name if done.returncode < 0 else f"exit {done.returncode}"
    starved = "allocate" in said or "allocation" in said
    outcome = "memory" if starved else "abort"
    return {"grammar": grammar, "bytes": len(body), "outcome": outcome, "signal": name, "said": said}
