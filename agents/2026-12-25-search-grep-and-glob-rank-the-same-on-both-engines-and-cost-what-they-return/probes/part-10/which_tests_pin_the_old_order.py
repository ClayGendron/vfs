"""Which existing lines and recorded cases print another order once a served `grep -r` and `find` print in path order.

`_grep_order` is patched to answer the path's own text, and `find`'s sort key is patched the same way through
`_relative`'s split, by sorting on the joined path. Each line of the two test tables and each recorded case that starts
with grep or find is run as `dev` serves it and as patched.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch

from tests.shell import test_programs as t
from vfs.shell import run_line, served
from vfs.shell.host import ENVIRONMENT


class Whole(str):
    """A path whose segments sort as the path's own text does, and join back to it."""

    def split(self, sep: Any = None, maxsplit: Any = -1) -> list[str]:  # type: ignore[override]
        return [Keyed(one, self) for one in str(self).split("/")]


class Keyed(str):
    whole: str

    def __new__(cls, text: str, whole: str) -> Keyed:
        made = super().__new__(cls, text)
        made.whole = str(whole)
        return made

    def __lt__(self, other: Any) -> bool:
        return self.whole < other.whole

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Keyed) and self.whole == other.whole

    __hash__ = str.__hash__


relative = served._relative


async def both(world: Any, line: str) -> tuple[Any, Any]:
    answers = []
    for changed in (False, True):
        fs = await world()
        order = (lambda root, path: ((0, path),)) if changed else served._grep_order
        rel = (lambda root, path: Whole(relative(root, path))) if changed else relative
        with patch.object(served, "_grep_order", order), patch.object(served, "_relative", rel):
            ran = await run_line(fs, line, t.AGENT, cwd="/work", env=ENVIRONMENT)
        answers.append((ran.stdout, ran.stderr, ran.exit_code))
        await fs.close()
    return answers[0], answers[1]


def verdict(before: Any, after: Any) -> str:
    if before == after:
        return "same"
    same_lines = sorted(before[0].splitlines()) == sorted(after[0].splitlines()) and before[1:] == after[1:]
    return "the same lines in another order" if same_lines else "other lines"


async def main() -> None:
    print("# Which tests pin the old order\n")
    tables = (("SERVED_GREP", t.SERVED_GREP, t._world), ("SERVED_FIND", t.SERVED_FIND, t._world))
    tables += (("SERVED_LINES", tuple(one[0] for one in t.SERVED_LINES), t._lines_world),)
    for name, lines, world in tables:
        moved = [(line, v) for line in lines if (v := verdict(*await both(world, line))) != "same"]
        print(f"\n## `{name}`: {len(moved)} of {len(lines)} lines move\n")
        for line, said in moved:
            print(f"- `{line}`: {said}")
    # Only a served line can move: `grep` with -r, or `find`.
    cases = [case for case in t._grep_and_find_cases() if "find" in case[1] or " -r" in case[1] or "-R" in case[1]]
    print(f"\n## Recorded cases that hold a `find` or a `grep -r`: {len(cases)}\n")
    for name, source, _record, seed, _exact in cases:
        said = verdict(*await both(lambda: t._seeded(seed), source))  # noqa: B023
        if said != "same":
            print(f"- `{name}`: {said}")
    print("\nEvery case not named prints the same.")


asyncio.run(main())
