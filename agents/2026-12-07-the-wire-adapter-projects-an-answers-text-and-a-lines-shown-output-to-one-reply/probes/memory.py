"""The transient memory of one budgeted render of a line's largest output, the budget's profile that every reply crosses.

A measurement for the Cost section, never a test. Run from the worktree:
    uv run python agents/2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/probes/memory.py
"""

import tracemalloc

from vfs.results import Run
from vfs.results.cut import RENDER_CHARACTER_BUDGET

LIMIT = 16 * 1024 * 1024
line = "x" * 28 + "\n"
stdout = line * (LIMIT // len(line))
run = Run(ops=("cli",), stdout=stdout)
tracemalloc.start()
text = run.to_str(budget=RENDER_CHARACTER_BUDGET)
_, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()
print("output", len(stdout), "characters,", stdout.count("\n"), "lines; text", len(text), "characters")
print("peak traced during the render", round(peak / 2**20, 1), "MiB; output", round(len(stdout) / 2**20, 1), "MiB; ratio", round(peak / len(stdout), 1))
