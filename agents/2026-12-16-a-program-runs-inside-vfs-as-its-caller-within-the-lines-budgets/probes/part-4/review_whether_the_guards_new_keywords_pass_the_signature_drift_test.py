"""Review probe for part 4, round 2: does decision 24's change to SessionGuard pass tests/test_params.py's drift test?

Run from the repository root:

    timeout 60 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-4/review_whether_the_guards_new_keywords_pass_the_signature_drift_test.py

It changes no file. It rebuilds `SessionGuard.write`'s signature with `if_vid` added at the kernel's own place, and
applies the two assertions of `test_a_guarded_verb_takes_the_kernels_arguments_but_the_preconditions_it_fills`.
"""

import inspect

from vfs import AsyncVirtualFileSystem
from vfs.session import AsyncSession
from vfs.session_guard import SessionGuard

PRECONDITIONS = frozenset({"if_vid", "if_vids", "if_dest_vid", "if_dest_vids"})


def shape(params, without):  # noqa: ANN001, ANN201
    return [(p.name, p.default, p.kind) for p in params if p.name not in without]


for op, added in (("write", ("if_vid",)), ("delete", ("if_vid",)), ("move", ("if_vid", "if_dest_vid"))):
    kernel = list(inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters.values())
    guard_now = list(inspect.signature(getattr(SessionGuard, op)).parameters.values())
    keep = {p.name for p in guard_now} | set(added)
    guard_new = [p for p in kernel if p.name in keep]
    first = shape(guard_new, set()) == shape(kernel, PRECONDITIONS)
    session = shape(inspect.signature(getattr(AsyncSession, op)).parameters.values(), set())
    second = session == [each for each in shape(guard_new, set()) if each[0] != "authority"]
    print(f"{op}: today passes {shape(guard_now, set()) == shape(kernel, PRECONDITIONS)}; "
          f"with {added}: guard == kernel without preconditions {first}; AsyncSession == guard without authority {second}")
