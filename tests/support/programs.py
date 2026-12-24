"""What stands for wasiverse where a test runs a word and no program: each run recorded, its answer the test's.

:class:`ProgramDouble` is what ``shared_wasiverse()`` answers, and the fixture ``double`` puts it there:

    double.act = answering(completed(exit_code=3))
    assert (await fs.exec("/bin/perl", authority=ANN)).exit_code == 3
    assert [run.word for run in double.runs] == ["perl"]
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeVar

from wasiverse import Completed

from vfs.programs.store import PROGRAM_WORDS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

    from vfs.programs.caller_files import CallerFiles

T = TypeVar("T")

SHARED_WORKERS: Final = 2
"""How many workers wasiverse's own pool has here, as on a machine of two cores."""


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

    async def tool(self, name: str, **asked: Any) -> Any:
        """What the tool *name* of the run answers, called in a task of its own, as wasiverse calls one."""
        (named,) = (tool for tool in self.keywords["tools"] if tool.name == name)
        return await asyncio.create_task(named.fn(**asked))


class ImageDouble:
    """What stands for an image of Python: its memory, the program it was made from, and what its check raises."""

    def __init__(
        self, memory_bytes: int = 1 << 20, *, program: str = "python", refused: Exception | None = None
    ) -> None:
        self.origin = SimpleNamespace(memory_bytes=memory_bytes, program=program)
        self._refused = refused

    def check(self) -> None:
        if self._refused is not None:
            raise self._refused


class ImageWork(NamedTuple):
    """One load or one making of an image: what it was asked, and the thread it ran on."""

    asked: Any
    thread: str
    daemon: bool

    @classmethod
    def here(cls, asked: Any) -> ImageWork:
        """The work *asked* of the thread that calls."""
        thread = threading.current_thread()
        return cls(asked, thread.name, thread.daemon)


class ProgramDouble:
    """The one object of wasiverse, of which vfs runs programs and makes Python's image alone.

    ``act`` answers each run, ``make`` each making of the image, and ``read`` each load of a saved one, or raises.
    ``downloaded`` is what a file system that starts now finds in the program store. It stands for wasiverse's
    ``Snapshot`` too, whose one name used is ``load``. ``workers`` is wasiverse's own pool, :data:`SHARED_WORKERS`
    wide, which every run of the process that is handed no executor is stepped on.
    """

    def __init__(self) -> None:
        self.downloaded = frozenset(PROGRAM_WORDS.values())
        self.loads: list[ImageWork] = []
        self.makings: list[ImageWork] = []
        self.make: Callable[[], ImageDouble] = ImageDouble
        self.read: Callable[[], ImageDouble] = ImageDouble
        self.runs: list[Handed] = []
        self.act: Callable[[Handed], Awaitable[Completed]] = answering(completed())
        self.workers = ThreadPoolExecutor(max_workers=SHARED_WORKERS, thread_name_prefix="wasiverse-worker")

    async def run_async(self, word: str, args: Any, **keywords: Any) -> Completed:
        run = Handed(word, args, keywords)
        self.runs.append(run)
        return await self.act(run)

    async def step(self, run: Handed, work: Callable[[], T]) -> T:
        """Do *work* as one step of *run*, on the thread wasiverse would step it on."""
        return await asyncio.get_running_loop().run_in_executor(run.keywords.get("executor") or self.workers, work)

    def make_snapshot(self, program: str, **asked: Any) -> ImageDouble:
        self.makings.append(ImageWork.here((program, asked)))
        return self.make()

    def load(self, path: str) -> ImageDouble:
        self.loads.append(ImageWork.here(path))
        return self.read()


@cache
def release_of_the_programs() -> str:
    """The release the installed wasiverse takes its programs from, which names their folder in a store.

    It is the catalogue's and not the library's: a wasiverse whose programs did not change keeps the release
    of the one before it. The library has no name for it, so wasiverse's own command is asked, once.
    """
    asked = subprocess.run(
        [sys.executable, "-m", "wasiverse", "catalog", "--json"], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(asked.stdout)["release_tag"]


def binary_in(store: Path, program: str) -> Path:
    """Where *store* holds the binary of *program*, whether or not it is there."""
    return store / release_of_the_programs() / program / f"{program}.wasm"


def completed(**changes: Any) -> Completed:
    """A program that wrote nothing and exited 0, *changes* made to it."""
    plain: dict[str, Any] = {"exit_code": 0, "stdout": b"", "stderr": b"", "stopped": None, "fuel_used": 0}
    return Completed(**{**plain, **changes})


def raising(error: BaseException) -> Callable[[], ImageDouble]:
    """A ``make`` or a ``read`` that raises *error* each time."""

    def refused() -> ImageDouble:
        raise error

    return refused


def answering(answer: Completed | Exception) -> Callable[[Handed], Awaitable[Completed]]:
    """An ``act`` that answers *answer* each time, or raises it."""

    async def act(run: Handed) -> Completed:
        if isinstance(answer, Exception):
            raise answer
        return answer

    return act
