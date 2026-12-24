"""Which arguments of each verb a program can reach are left out of that verb's step class.

Asks: part 14 binds an answer to `sha256(step.canonical())`, and the ask directory's decision 6
builds the canonical form from the step's parameters. An argument the verb takes and the step
does not hold could change a call's effect without changing its digest. For each verb a program's
file calls or door calls make, and for `exec`, which arguments of the kernel's verb are not fields
of its step, and which fields of the step are not arguments of the verb?

Run from /home/user/vfs:
    timeout 60 uv run --no-sync python \
      agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14-review/review_r2_which_arguments_of_a_verb_a_step_leaves_out.py
"""

from __future__ import annotations

import dataclasses
import inspect

from vfs import AsyncVirtualFileSystem
from vfs.steps import STEPS

for op in ["write", "edit", "delete", "move", "copy", "mkdir", "exec", "read", "stat", "ls", "glob", "grep", "search"]:
    cls = STEPS[op]
    fields = {f.name for f in dataclasses.fields(cls)}
    verb = set(inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters) - {"self"}
    print(f"{op:7} in the verb, not in the step: {sorted(verb - fields)} | in the step only: {sorted(fields - verb)}")
