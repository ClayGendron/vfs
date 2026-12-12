"""W3: `to_call_tool_result`'s docstring says any revision outside the placed ones raises ValueError; a non-str raises TypeError.

Q27's rule (a wrong type raises TypeError, a refused value ValueError) is what the code does; the docstring of
`vfs.mcp.reply.to_call_tool_result` (src/vfs/mcp/reply.py:174-175) still names ValueError for every other revision.
Run from the worktree: uv run --no-sync python <this file>
"""
import inspect

from vfs.mcp.reply import to_call_tool_result
from vfs.results import Run

doc = inspect.getdoc(to_call_tool_result) or ""
says_type_error = "TypeError" in doc.split("*pageable*")[0]
broken = 0
for revision, expected in ((2025, TypeError), (None, TypeError), (b"2025-06-18", TypeError), ("2099-01-01", ValueError)):
    try:
        to_call_tool_result(Run(ops=("cli",)), revision=revision)  # type: ignore[arg-type]
        got = None
    except (TypeError, ValueError) as exc:
        got = type(exc)
    print(f"{'HOLDS ' if got is expected else 'BROKEN'}: revision={revision!r} raises {got.__name__ if got else None}, the rule says {expected.__name__}")
    broken += got is not expected
print(f"{'HOLDS ' if says_type_error else 'BROKEN'}: the docstring's revision sentence names TypeError for a value that is not text")
broken += not says_type_error
print(f"total: {broken} broken")
