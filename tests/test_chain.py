"""The judge of rows a call already holds, pinned with no router and no storage."""

from __future__ import annotations

from vfs.chain import judge_in_hand
from vfs.deadline import Deadline
from vfs.models import Observation
from vfs.paths import Path
from vfs.pattern_matching import compile_gates


def _row(path: str) -> Observation:
    """A row as a call holds it: its path alone."""
    return Observation(path=Path(path), populated=frozenset({"path"}))


async def test_judging_in_hand_keeps_order_and_duplicates() -> None:
    """Guards: the judge folding duplicate rows into one, or reordering what it admits."""
    first, second, third = _row("/a.txt"), _row("/b.md"), _row("/a.txt")
    gates = compile_gates(("*.txt",), (), ext=(), ext_not=())
    kept, completed = await judge_in_hand(gates, [first, second, third], Deadline.never())
    assert (len(kept), completed) == (2, True)
    assert kept[0] is first
    assert kept[1] is third
