"""W3: each clause of the `to_call_tool_result` docstring, run: a value of the wrong type raises TypeError, a value of the
right type that is refused raises ValueError, and a bad projection raises on every answer type.

Run from the worktree: uv run --no-sync python <this file>
"""
from vfs.mcp.reply import STRUCTURED_REVISIONS, to_call_tool_result
from vfs.models import EntryRow
from vfs.paths import resolve_path
from vfs.results import Outcome, Rows, Run

REV = sorted(STRUCTURED_REVISIONS)[-1]
ROW = EntryRow(path=resolve_path("/a.md").path)
CASES = [
    ("revision 2025 (not text)", Rows(), {"revision": 2025}, TypeError),
    ("revision None (not text)", Rows(), {"revision": None}, TypeError),
    ("revision b'...' (not text)", Rows(), {"revision": REV.encode()}, TypeError),
    ("revision 'bogus' (text, unplaced)", Rows(), {"revision": "bogus"}, ValueError),
    ("pageable 1", Rows(), {"revision": REV, "pageable": 1}, TypeError),
    ("budgets None", Rows(), {"revision": REV, "budgets": None}, TypeError),
    ("terminal_row 'x'", Run(), {"revision": REV, "terminal_row": "x"}, TypeError),
    ("terminal_row beside Rows", Rows(), {"revision": REV, "terminal_row": ROW}, ValueError),
    ("projection 'path' (bare string)", Rows(), {"revision": REV, "projection": "path"}, TypeError),
    ("projection {'path'} (a set)", Rows(), {"revision": REV, "projection": {"path"}}, TypeError),
    ("projection [1] (not names)", Rows(), {"revision": REV, "projection": [1]}, TypeError),
    ("projection () (empty)", Rows(), {"revision": REV, "projection": ()}, ValueError),
    ("projection ('nope',) (unknown)", Rows(), {"revision": REV, "projection": ("nope",)}, ValueError),
    ("projection ('nope',) on a Run", Run(), {"revision": REV, "projection": ("nope",)}, ValueError),
    ("projection ('nope',) on an Outcome", Outcome(), {"revision": REV, "projection": ("nope",)}, ValueError),
    ("projection 'path' on a Run", Run(), {"revision": REV, "projection": "path"}, TypeError),
]
broken = 0
for what, answer, kwargs, expected in CASES:
    try:
        to_call_tool_result(answer, **kwargs)
        got = None
    except (TypeError, ValueError) as exc:
        got = type(exc)
    ok = got is expected
    broken += not ok
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {what}: raises {got.__name__ if got else 'nothing'}, docstring says {expected.__name__}")
ok_call = to_call_tool_result(Rows(), revision=REV)
print(f"{'HOLDS ' if ok_call is not None else 'BROKEN'}: a well-formed call returns a result")
print(f"total: {broken} broken")
