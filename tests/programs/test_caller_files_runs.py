"""Real programs over the caller's files: what each prints, how many verbs it asks for, and that none is a fault."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.caller_files import ANN, CAROL, NOBODY, Provider, granted, put
from vfs import AsyncVirtualFileSystem
from vfs.programs.caller_files import WINDOW_BYTES, caller_mount
from vfs.programs.store import shared_wasiverse

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from wasiverse import Completed

    from vfs import Authority

BACKSTOP_SECONDS: Final = 120
"""Ends a wait for a run that hangs: a liveness bound, never a measure."""

FIVE_PATHS: Final = """
import os
for path in ("/work/none.txt", "/private/hidden.txt", "/listed/a.txt", "/work/a.txt", "/work"):
    for call in (lambda p: open(p).read(), os.listdir, lambda p: os.stat(p).st_size):
        try:
            print(path, call(path))
        except OSError as error:
            print(path, type(error).__name__)
"""


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


async def _run(made: Provider, word: str, *args: str) -> Completed:
    return await shared_wasiverse().run_async(word, list(args), mounts=[caller_mount(made.files)])


@pytest.mark.programs("jq")
async def test_jq_reads_a_json_file(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/d.json", '{"a": 41}\n')
    made = Provider(fs, ANN)
    done = await _run(made, "jq", ".a", "/work/d.json")
    assert (done.exit_code, done.stdout, done.files.faults) == (0, b"41\n", ())
    assert (made.router.verbs, made.charge.count) == ({"read": 2}, 2)


@pytest.mark.slow
@pytest.mark.programs("awk")
async def test_awk_reads_a_large_file_by_windows(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/big.txt", "a" * (WINDOW_BYTES - 1) + "é" + "b" * (2 * WINDOW_BYTES - 1))
    made = Provider(fs, ANN)
    done = await _run(made, "awk", "END{print NR, length($0)}", "/work/big.txt")
    assert (done.exit_code, done.stdout, done.files.faults) == (0, f"1 {3 * WINDOW_BYTES - 1}\n".encode(), ())
    assert (made.router.verbs, made.charge.count) == ({"read": 3}, 3)


@pytest.mark.programs("utils")
async def test_a_word_reads_only_what_its_caller_can(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/private/hidden.txt", "hidden\n")
    await granted(fs, work="read")
    made = Provider(fs, ANN)
    done = await _run(made, "rev", "/private/hidden.txt")
    assert (done.exit_code, done.stdout, done.files.faults) == (1, b"", ())
    assert b"neddih" not in done.stderr and b"hidden\n" not in done.stderr


@pytest.mark.programs("awk")
async def test_a_cancelled_run_cancels_its_verb_and_closes_its_handle(fs: AsyncVirtualFileSystem) -> None:
    """Guards a verb left running, or a file left open, by a run that its caller gave up."""
    await put(fs, "/work/big.txt", "x\n" * WINDOW_BYTES)
    held, ended = asyncio.Event(), asyncio.Event()

    class Holding:
        async def read(self, *_args: Any, **_asked: Any) -> Any:
            held.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()

    windows: Any = Holding()
    made = Provider(fs, windows=windows)
    async with asyncio.timeout(BACKSTOP_SECONDS):
        run = asyncio.create_task(_run(made, "awk", "END{print NR}", "/work/big.txt"))
        await held.wait()
        assert len(made.files._handles) == 1
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
        await ended.wait()
    assert made.files._handles == {}


@pytest.mark.slow
@pytest.mark.programs("python")
@pytest.mark.parametrize(
    ("who", "answers"),
    [
        (
            ANN,
            {
                "/work/none.txt": ["FileNotFoundError"] * 3,
                "/private/hidden.txt": ["FileNotFoundError"] * 3,
                "/listed/a.txt": ["PermissionError", "NotADirectoryError", "0"],
                "/work/a.txt": ["héllo", "NotADirectoryError", "6"],
                "/work": ["IsADirectoryError", "['a.txt']", "0"],
            },
        ),
        (CAROL, "FileNotFoundError"),
        (NOBODY, "PermissionError"),
    ],
    ids=["with grants", "with none", "with no name"],
)
async def test_python_reads_lists_and_stats_as_the_caller(
    fs: AsyncVirtualFileSystem, who: Authority, answers: dict[str, list[str]] | str
) -> None:
    await put(fs, "/work/a.txt", "héllo")
    await put(fs, "/private/hidden.txt", "hidden")
    await put(fs, "/listed/a.txt", "listed")
    await granted(fs, work="read", listed="list")
    made = Provider(fs, who)
    done = await _run(made, "python3", "-c", FIVE_PATHS)
    assert (done.exit_code, done.files.faults) == (0, ()), done.stderr
    paths = ("/work/none.txt", "/private/hidden.txt", "/listed/a.txt", "/work/a.txt", "/work")
    expected = {path: [answers] * 3 for path in paths} if isinstance(answers, str) else answers
    printed = done.stdout.decode().splitlines()
    assert printed == [f"{path} {answer}" for path in paths for answer in expected[path]]
    assert made.charge.count == len(made.router.asked)
