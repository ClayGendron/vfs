"""Real programs that change the caller's files: what each saves, by which verbs, and what each is refused."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.caller_files import ANN, SYSTEM, Provider, body_of, granted, put
from vfs import AsyncVirtualFileSystem
from vfs.programs.caller_files import WINDOW_BYTES, caller_mount
from vfs.programs.store import shared_wasiverse
from vfs.result_errors import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from wasiverse import Completed

A = "/work/a.txt"
BACKSTOP_SECONDS: Final = 120
"""Ends a wait for a run that hangs: a liveness bound, never a measure."""

REWRITE: Final = """
import os
with open("/work/a.txt") as f:
    body = f.read()
if os.path.exists("/work/other"):
    os.mkdir("/work/now")
try:
    with open("/work/a.txt", "w") as f:
        f.write(body.upper())
except OSError as error:
    print(type(error).__name__, error.errno == 116 or error.strerror)
else:
    print("saved")
"""
"""Read a file and write it back, with a folder made in between where the test is to change the file there."""

STOPPED: Final = """
import os
for name in ("one", "two"):
    with open(f"/work/{name}", "w") as f:
        f.write(name)
f = open("/work/three", "w")
f.write("three")
f.flush()
os.mkdir("/work/ready")
while True:
    pass
"""
"""Two files written and closed, a third written and still open, and then no end."""


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


async def _run(made: Provider, word: str, *args: str, **limits: int) -> Completed:
    done = await shared_wasiverse().run_async(word, list(args), mounts=[caller_mount(made.files)], **limits)
    assert (done.files.faults, made.files._handles) == ((), {})
    assert made.charge.count == len(made.router.asked)
    return done


def _then_rewritten(fs: AsyncVirtualFileSystem, *after: str) -> Any:
    """Another caller rewrites the file once the program has made the call named by its verb and its path."""

    async def alter(verb: str, path: str, answer: Any) -> Any:
        if (verb, path) == after:
            await put(fs, A, "theirs")
        return answer

    return alter


@pytest.mark.programs("awk")
async def test_awk_writes_a_file_as_its_caller(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "a b\nc d\n")
    await put(fs, "/shown/old", "old\n")
    await granted(fs, work="read_write", shown="read")
    made = Provider(fs, ANN)
    done = await _run(made, "awk", '{print $2 > "/work/out"}', A)
    assert (done.exit_code, made.router.verbs["write"]) == (0, 1), done.stderr
    assert await body_of(fs, "/work/out") == "b\nd\n"

    made = Provider(fs, ANN)
    done = await _run(made, "awk", '{print $2 > "/shown/old"}', A)
    assert (done.exit_code, "write" in made.router.verbs) == (2, False), done.stderr
    assert await body_of(fs, "/shown/old") == "old\n"


@pytest.mark.programs("sed", "perl")
@pytest.mark.parametrize(("word", "args"), [("sed", ("-i", "s/one/two/", A)), ("perl", ("-pi", "-e", "s/one/two/", A))])
async def test_sed_and_perl_edit_in_place(fs: AsyncVirtualFileSystem, word: str, args: tuple[str, ...]) -> None:
    wrote = await fs.write(path=A, content="one\n", parents=True, executable=True, authority=SYSTEM)
    assert wrote.success
    await granted(fs, work="read_write")
    made = Provider(fs, ANN)
    done = await _run(made, word, *args)
    assert (done.exit_code, done.stderr, await body_of(fs, A)) == (0, b"", "two\n")
    changes = {verb: count for verb, count in made.router.verbs.items() if verb not in ("read", "stat", "ls")}
    assert changes == {"write": 1, "copy": 1, "delete": 1}
    assert (await fs.stat(A, columns=["executable"], authority=SYSTEM)).one().executable
    assert len((await fs.versions(A, authority=SYSTEM)).rows) == 2
    assert [str(row.path) for row in (await fs.ls("/work", authority=SYSTEM)).rows] == [A]


@pytest.mark.programs("perl")
async def test_a_save_cut_short_keeps_the_old_file(fs: AsyncVirtualFileSystem) -> None:
    """Guards a good file replaced by its own first half, by a script that checks no write."""
    await put(fs, A, "good bytes")
    made = Provider(fs, ANN, hold_bytes=100_000)
    script = f'open(F, ">", "{A}"); for (1..5000) {{ print F "x" x 99, "\\n" }} close(F); exit 0'
    done = await _run(made, "perl", "-e", script)
    assert (done.exit_code, "write" in made.router.verbs) == (0, False), done.stderr
    assert await body_of(fs, A) == "good bytes"
    [fact] = made.files.evidence
    assert (fact.kind, str(fact.path)) == (ErrorKind.budget_exhausted, A)


@pytest.mark.slow
@pytest.mark.programs("sqlite3")
async def test_sqlite3_reads_a_database_larger_than_it_may_hold(fs: AsyncVirtualFileSystem) -> None:
    database = "/work/data.db"
    await put(fs, A)
    filled = Provider(fs, ANN)
    fill = (
        "create table t(id integer primary key, body text);"
        "with recursive n(i) as (select 1 union all select i + 1 from n where i < 3000)"
        " insert into t select i, printf('%01000d', i) from n;"
    )
    done = await _run(filled, "sqlite3", database, fill)
    assert done.exit_code == 0, done.stderr
    size = (await fs.stat(database, authority=SYSTEM)).one().size_bytes
    assert size is not None and size > 2 * WINDOW_BYTES

    made = Provider(fs, ANN, hold_bytes=WINDOW_BYTES)
    done = await _run(made, "sqlite3", database, "select id, length(body) from t where id = 2900")
    assert (done.exit_code, done.stdout) == (0, b"2900|1000\n"), done.stderr
    assert "write" not in made.router.verbs


@pytest.mark.slow
@pytest.mark.programs("python")
async def test_python_saves_and_is_refused(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one")
    made = Provider(fs, ANN)
    done = await _run(made, "python3", "-c", REWRITE)
    assert (done.exit_code, done.stdout, await body_of(fs, A)) == (0, b"saved\n", "ONE"), done.stderr

    await put(fs, "/work/other")
    made = Provider(fs, ANN, alter=_then_rewritten(fs, "mkdir", "/work/now"))
    done = await _run(made, "python3", "-c", REWRITE)
    assert (done.exit_code, await body_of(fs, A)) == (0, "theirs"), (done.stdout, made.router.asked)
    assert done.stdout.startswith(b"OSError"), done.stdout

    made = Provider(fs, ANN)
    replace = f"""
import os
with open("/work/.tmp", "w") as f:
    f.write("replaced")
os.replace("/work/.tmp", "{A}")
"""
    done = await _run(made, "python3", "-c", replace)
    assert (done.exit_code, await body_of(fs, A)) == (0, "replaced"), done.stderr
    assert (await body_of(fs, "/work/.tmp"), made.router.verbs["copy"]) == (None, 1)


@pytest.mark.slow
@pytest.mark.programs("python")
@pytest.mark.parametrize("how", ["out of fuel", "cancelled"])
async def test_a_stopped_run_keeps_what_it_closed(fs: AsyncVirtualFileSystem, how: str) -> None:
    """Guards half a file saved by a run that was stopped, or a whole one lost."""
    await put(fs, A)
    ready = asyncio.Event()

    def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "mkdir":
            ready.set()
        return answer

    made = Provider(fs, ANN, alter=alter)
    if how == "out of fuel":
        done = await _run(made, "python3", "-c", STOPPED, max_fuel=2_000_000_000)
        assert done.exit_code != 0
    else:
        async with asyncio.timeout(BACKSTOP_SECONDS):
            run = asyncio.create_task(_run(made, "python3", "-c", STOPPED))
            await ready.wait()
            run.cancel()
            with pytest.raises(asyncio.CancelledError):
                await run
    assert ready.is_set() and (made.files._handles, made.files._bodies) == ({}, {})
    saved = [await body_of(fs, f"/work/{name}") for name in ("one", "two", "three")]
    assert (saved, made.router.verbs["write"]) == (["one", "two", None], 2)


@pytest.mark.slow
@pytest.mark.programs("js")
async def test_node_is_refused_at_the_open(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one")
    made = Provider(fs, ANN)
    done = await _run(made, "node", "-e", 'require("fs").writeFileSync("/work/none/a.txt", "x")')
    assert (done.exit_code, b"No such file" in done.stderr) == (1, True), done.stderr

    made = Provider(fs, ANN, alter=_then_rewritten(fs, "stat", A))
    done = await _run(made, "node", "-e", f'require("fs").writeFileSync("{A}", "mine")')
    assert (done.exit_code, await body_of(fs, A)) == (0, "theirs"), done.stderr
    assert [(fact.kind, str(fact.path)) for fact in made.files.evidence] == [(ErrorKind.conflict, A)]
