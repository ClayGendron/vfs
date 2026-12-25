"""What the agent reads when a storage is away under an approved batch, with and without a fact about the whole.

The answers are built by hand, as part 5's decision 8 says ``_admit`` gives
them: the facts of the mount that is away and no other. Printed for a write of
two paths and for one of many, whose facts the wire bounds; and what a user
would read of one fact above a question.

Run: uv run python <this file>
"""

from __future__ import annotations

from vfs.mcp.reply import to_call_tool_result
from vfs.paths import Path
from vfs.results import classified, refused
from vfs.results.kinds import ErrorKind

REVISION = "2026-07-28"
WHOLE = classified(
    ErrorKind.unavailable,
    Path("/a/x.md"),
    detail="no part of this call was carried out; make the whole call again as it was",
    retryable=True,
)


def shown(*facts: object) -> list[str]:
    reply = to_call_tool_result(refused("write", *facts), revision=REVISION)
    text = "\n".join(block.text for block in reply.content)
    print(f"      error {reply.is_error}; {len(text.splitlines())} lines")
    return text.splitlines()


for count in (1, 1000):
    away = [classified(ErrorKind.unavailable, Path(f"/b/{n}.md"), retryable=True) for n in range(count)]
    print(f"{count} paths away")
    for label, facts in (("the facts alone", away), ("the whole first", [WHOLE, *away])):
        print(f"   {label}")
        lines = shown(*facts)
        for line in lines[:3]:
            print(f"      | {line}")
        print(f"      names /a/x.md: {any('/a/x.md' in line for line in lines)}")
fact = classified(ErrorKind.unavailable, Path("/b/x.md"), retryable=True)
print("a fact above a question, by its message:", repr(fact.message), "| with its path:", repr(f"{fact.path}: {fact.message}"))
