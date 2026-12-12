"""W2: each claim the pages and the `Step` docstring now make about `paths` and `reach`, checked on hand-built steps, and
every example under documentation/, docs/ and README.md searched for a `.paths` read on a step.

Run from the worktree: uv run --no-sync python <this file>
"""
import dataclasses
import pathlib
import re
import subprocess

from vfs import steps
from vfs.authority import Authority, Principal

ALICE = Authority.of(Principal("alice", kind="user"))
P = steps.Path if hasattr(steps, "Path") else None
broken = 0


def check(ok: bool, what: str) -> None:
    global broken
    broken += not ok
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {what}")


classes = [c for c in vars(steps).values() if isinstance(c, type) and issubclass(c, steps.Step) and dataclasses.is_dataclass(c) and hasattr(c, "verb") and isinstance(getattr(c, "verb", None), str)]
with_paths = sorted(c.verb for c in classes if "paths" in {f.name for f in dataclasses.fields(c)})
check(len(with_paths) == 12, f"twelve step classes have a paths field: {len(with_paths)} {with_paths}")
batched = {"read", "stat", "versions", "ls", "chmod", "edit", "delete", "restore", "traverse"}
scoped = {"glob", "grep", "search"}
check(set(with_paths) == batched | scoped, "they are the nine batched path verbs and the three scoped searches the pages name")
check("move" not in with_paths and "copy" not in with_paths, "MoveStep and CopyStep have no paths field")

trash, original = "/.vfs/trash/contracts/old.md", "/contracts/old.md"
for cls in (steps.ReadStep, steps.StatStep, steps.VersionsStep, steps.RestoreStep):
    step = cls(authority=ALICE, paths=(steps._canonical_path(trash),))
    check(step.touches("/contracts") and str(original) in map(str, step.reach) and original not in map(str, step.paths),
          f"{cls.__name__} on a batched trash address: reach holds the original, paths does not, touches('/contracts')")
single = steps.ReadStep(authority=ALICE, path=steps._canonical_path("/contracts/a.md"))
check(single.paths is None and single.touches("/contracts"), "a single-path read has paths None and still touches the folder")
restore_to = steps.RestoreStep(authority=ALICE, path=steps._canonical_path(trash), to=steps._canonical_path("/contracts/new.md"))
check(restore_to.paths is None and "/contracts/new.md" in map(str, restore_to.reach), "a restore with to holds the destination in reach, paths None")
move = steps.MoveStep(authority=ALICE, src=steps._canonical_path("/a.md"), dest=steps._canonical_path("/contracts/b.md"))
check(move.touches("/contracts") and not hasattr(move, "paths"), "a move into the folder touches it and has no paths")

text_files = [*pathlib.Path("documentation").rglob("*.md"), *pathlib.Path("docs").rglob("*.md"), pathlib.Path("README.md")]
reads = []
for path in text_files:
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if re.search(r"\bstep\.paths\b|\.paths\s+(for|in|if)|in\s+\w+\.paths\b", line) and "never" not in line and "`step.paths`" not in line:
            reads.append(f"{path}:{number}: {line.strip()[:120]}")
check(not reads, f"no example reads .paths on a step to decide: {reads[:5]}")
src_reads = subprocess.run(["git", "grep", "-n", r"step\.paths", "--", "src/vfs", ":!src/vfs/steps.py"], capture_output=True, text=True, timeout=30).stdout.strip()
check(not src_reads, f"no src module outside steps.py (where reach is built from paths) reads step.paths: {src_reads[:200]!r}")
print(f"total: {broken} broken")
