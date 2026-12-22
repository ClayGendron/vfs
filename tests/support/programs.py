"""What stands for wasiverse where a test runs a word and no program: each run recorded, its answer the test's.

:class:`ProgramDouble` is what ``shared_wasiverse()`` answers, and the fixture ``double`` puts it there:

    double.act = answering(completed(exit_code=3))
    assert (await fs.exec("/bin/perl", authority=ANN)).exit_code == 3
    assert [run.word for run in double.runs] == ["perl"]
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple

from wasiverse import Completed

from vfs.programs.store import PROGRAM_WORDS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.programs.caller_files import CallerFiles


class Handed(NamedTuple):
    """What one run was handed: its word, its words and every keyword."""

    word: str
    args: Any
    keywords: dict[str, Any]

    @property
    def files(self) -> CallerFiles:
        """The provider the run's one mount serves."""
        (mount,) = self.keywords["mounts"]
        return mount.source


class ProgramDouble:
    """The one object of wasiverse, of which vfs runs programs alone; ``act`` answers each run, or raises.

    ``downloaded`` is what a file system that starts now finds in the program store.
    """

    def __init__(self) -> None:
        self.downloaded = frozenset(PROGRAM_WORDS.values())
        self.runs: list[Handed] = []
        self.act: Callable[[Handed], Awaitable[Completed]] = answering(completed())

    async def run_async(self, word: str, args: Any, **keywords: Any) -> Completed:
        run = Handed(word, args, keywords)
        self.runs.append(run)
        return await self.act(run)


def completed(**changes: Any) -> Completed:
    """A program that wrote nothing and exited 0, *changes* made to it."""
    plain: dict[str, Any] = {"exit_code": 0, "stdout": b"", "stderr": b"", "stopped": None, "fuel_used": 0}
    return Completed(**{**plain, **changes})


def answering(answer: Completed | Exception) -> Callable[[Handed], Awaitable[Completed]]:
    """An ``act`` that answers *answer* each time, or raises it."""

    async def act(run: Handed) -> Completed:
        if isinstance(answer, Exception):
            raise answer
        return answer

    return act
