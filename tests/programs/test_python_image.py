"""The image every run of Python starts from: when it is loaded or made, who waits for it, and what a failure answers.

A double stands for wasiverse, so nothing here makes an image. ``test_python_runs`` starts real runs from a real one.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
from typing import TYPE_CHECKING, Any, Final

import pytest
from wasiverse import NotDownloaded, Snapshot, SnapshotFailed, SnapshotMismatch

from tests.support.caller_files import ANN
from tests.support.programs import Handed, ImageDouble, ProgramDouble, completed, raising
from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.programs import PROGRAMS_LOGGER, image
from vfs.programs.image import IMAGE_THREAD, python_image
from vfs.result_errors import ErrorKind
from vfs.url import kernel_from_url

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path as FsPath

    from wasiverse import Completed

    from vfs.results import Run

FILE: Final = "/srv/app/python.image"
SECRET: Final = "/srv/private/python.wasm"


async def _python(fs: AsyncVirtualFileSystem, *words: str, **asked: Any) -> Run:
    return await fs.exec("/bin/python3", list(words or ("-c", "1")), authority=ANN, **asked)


def _once(gate: threading.Event) -> Callable[[], ImageDouble]:
    """A load that ends once *gate* is open."""

    def read() -> ImageDouble:
        gate.wait()
        return ImageDouble()

    return read


async def _until(done: Callable[[], bool]) -> None:
    """Let the loop run until *done*; the test's own deadline bounds the wait."""
    while not done():
        await asyncio.sleep(0.001)


# ---------------------------------------------------------------------------
# The load
# ---------------------------------------------------------------------------


async def test_a_file_system_made_loads_no_image(double: ProgramDouble) -> None:
    """Guards 237 MiB held by every process that never runs Python, and by a server before it forks."""
    fs = AsyncVirtualFileSystem(python_image=FILE)
    assert (await fs.ls("/bin", authority=ANN)).success
    assert (await fs.exec("/bin/jq", authority=ANN)).exit_code == 0
    assert (await fs.exec("/bin/python3", ["--help"], authority=ANN)).exit_code == 0
    assert (double.loads, double.makings) == ([], [])


async def test_the_first_run_loads_the_file_and_the_second_does_not(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(python_image=FILE)
    for _ in range(2):
        assert (await _python(fs)).exit_code == 0
    assert (await AsyncVirtualFileSystem(python_image=FILE).exec("/bin/python", authority=ANN)).exit_code == 0
    assert [work.asked for work in double.loads] == [FILE]
    assert double.makings == []
    first, second, other = (run.keywords["snapshot"] for run in double.runs)
    assert first is second is other


async def test_runs_at_once_share_one_load(double: ProgramDouble, thread_gate: Callable[[], threading.Event]) -> None:
    gate = thread_gate()
    double.read = _once(gate)
    fs = AsyncVirtualFileSystem(python_image=FILE)
    runs = [asyncio.create_task(_python(fs)) for _ in range(3)]
    await _until(lambda: fs._lines.run_places.held_count == 3 and bool(double.loads))
    gate.set()
    assert [run.exit_code for run in await asyncio.gather(*runs)] == [0, 0, 0]
    assert len(double.loads) == 1


def test_two_loops_share_one_load(double: ProgramDouble, thread_gate: Callable[[], threading.Event]) -> None:
    """Guards the synchronous file systems of one process, each with a loop of its own, holding an image each."""
    gate, ready, images = thread_gate(), threading.Barrier(3), []
    double.read = _once(gate)

    async def waits() -> None:
        asked = asyncio.ensure_future(python_image(FILE))
        await asyncio.sleep(0)
        ready.wait()
        images.append(await asked)

    loops = [threading.Thread(target=asyncio.run, args=(waits(),)) for _ in range(2)]
    for loop in loops:
        loop.start()
    ready.wait()
    gate.set()
    for loop in loops:
        loop.join()
    assert images[0] is images[1]
    assert len(double.loads) == 1


@pytest.mark.parametrize("path", [FILE, None], ids=["loaded", "made"])
async def test_the_image_is_loaded_on_a_thread_of_its_own(double: ProgramDouble, path: str | None) -> None:
    """Guards a making of ten seconds that holds a worker of grep's pool, or a process that waits for it to end."""
    await python_image(path)
    assert [(work.thread, work.daemon) for work in (*double.loads, *double.makings)] == [(IMAGE_THREAD, True)]
    assert IMAGE_THREAD == "vfs-python-image"


# A parent holds the table's lock with a load that never ends in it; the child exits 1 if it inherited either.
_FORK_SCRIPT = """
import json, os
from concurrent.futures import Future
from vfs.programs import image

image._images["/a"] = Future()
image._lock.acquire()
pid = os.fork()
if pid == 0:
    os._exit(1 if image._images or image._lock.locked() else 0)
image._lock.release()
_, status = os.waitpid(pid, 0)
print(json.dumps([os.waitstatus_to_exitcode(status), list(image._images)]))
"""


@pytest.mark.skipif(not hasattr(os, "fork"), reason="the platform has no fork to guard")
def test_a_forked_child_starts_with_no_load() -> None:
    """Guards a run of the child that waits for ever for a load of its parent's."""
    ran = subprocess.run([sys.executable, "-c", _FORK_SCRIPT], capture_output=True, text=True, check=False, timeout=120)
    assert ran.returncode == 0, ran.stderr[-800:]
    assert json.loads(ran.stdout) == [0, ["/a"]]


# ---------------------------------------------------------------------------
# The wait
# ---------------------------------------------------------------------------


async def test_a_deadline_during_the_load_answers_124_gives_the_place_back_and_keeps_the_load(
    double: ProgramDouble, thread_gate: Callable[[], threading.Event]
) -> None:
    gate = thread_gate()
    double.read = _once(gate)
    quick = AsyncVirtualFileSystem(python_image=FILE, shell_budgets={"deadline_ms": 30, "program_runs": 1})
    late = await _python(quick)
    assert (late.exit_code, late.errors[0].kind, double.runs) == (124, ErrorKind.timeout, [])
    await _until(lambda: quick._lines.run_places.held_count == 0)
    waiting = asyncio.create_task(_python(AsyncVirtualFileSystem(python_image=FILE)))
    await asyncio.sleep(0)
    gate.set()
    assert (await waiting).exit_code == 0
    assert len(double.loads) == 1


async def test_the_image_is_awaited_before_the_program_is_called(double: ProgramDouble) -> None:
    done: list[str] = []

    async def runs(run: Handed) -> Completed:
        done.append("run")
        return completed()

    double.act = runs
    double.read = lambda: done.append("loaded") or ImageDouble()
    await _python(AsyncVirtualFileSystem(python_image=FILE))
    assert done == ["loaded", "run"]


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------


async def test_no_file_makes_the_image_in_memory_and_logs_once(
    double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    fs = AsyncVirtualFileSystem()
    with caplog.at_level(logging.WARNING, image.logger.name):
        for _ in range(2):
            assert (await _python(fs)).exit_code == 0
    assert [work.asked for work in double.makings] == [("python", {"packages": True, "root": True})]
    assert double.loads == []
    (told,) = caplog.records
    assert (told.name, told.levelname) == ("vfs.programs.image", "WARNING")
    assert "vfs python-image" in told.getMessage()


async def _made_again(double: ProgramDouble, caplog: pytest.LogCaptureFixture, reason: str) -> None:
    """Two runs, and one of a file system that names no file, over a file refused for *reason*."""
    with caplog.at_level(logging.WARNING, image.logger.name):
        for path in (FILE, FILE, None):
            assert (await _python(AsyncVirtualFileSystem(python_image=path))).exit_code == 0
    assert (len(double.loads), len(double.makings)) == (1, 1)
    (told,) = caplog.messages
    assert reason in told and "vfs python-image" in told


REFUSALS: Final = {
    "a mismatch": SnapshotMismatch("the file is cut short"),
    "a plain ValueError": ValueError("the file is cut short"),
    "an OSError": OSError("the file is cut short"),
}


@pytest.mark.parametrize("error", REFUSALS.values(), ids=REFUSALS.keys())
async def test_an_image_refused_at_the_load_is_made_again(
    double: ProgramDouble, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    double.read = raising(error)
    await _made_again(double, caplog, "the file is cut short")


async def test_an_image_refused_at_the_check_is_made_again(
    double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    """Guards an image of another release, which loads without a word."""
    double.read = lambda: ImageDouble(refused=SnapshotMismatch("made with library 00, this program's is 82"))
    await _made_again(double, caplog, "made with library 00")


async def test_an_image_of_another_program_is_made_again(
    double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    """Guards an image of ``js``, which passes its own check and then fails every run of Python."""
    double.read = lambda: ImageDouble(program="js")
    await _made_again(double, caplog, "made from 'js'")


@pytest.mark.skipif(os.name != "posix", reason="the mode is a POSIX one")
async def test_a_file_others_may_write_is_not_loaded(
    double: ProgramDouble, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: FsPath
) -> None:
    """Guards an image another user could fill with code that runs as every caller of Python."""
    monkeypatch.setattr(image, "Snapshot", Snapshot)
    saved = tmp_path / "python.image"
    saved.write_bytes(b"not an image")
    saved.chmod(0o664)
    with caplog.at_level(logging.WARNING, image.logger.name):
        assert (await _python(AsyncVirtualFileSystem(python_image=saved))).exit_code == 0
    assert len(double.makings) == 1
    (told,) = caplog.messages
    assert "mode=664" in told


@pytest.mark.skipif(os.name != "posix", reason="a symbolic link needs a right on Windows")
async def test_a_symbolic_link_is_handed_over_as_one(double: ProgramDouble, tmp_path: FsPath) -> None:
    """Guards a link followed as the path is made absolute, which hides it from wasiverse's own refusal."""
    link = tmp_path / "link.image"
    link.symlink_to(tmp_path / "python.image")
    await _python(AsyncVirtualFileSystem(python_image=link))
    assert [work.asked for work in double.loads] == [str(link)]


async def test_the_path_is_made_absolute_as_the_file_system_is_made(
    double: ProgramDouble, monkeypatch: pytest.MonkeyPatch, tmp_path: FsPath
) -> None:
    monkeypatch.chdir(tmp_path)
    made = (
        AsyncVirtualFileSystem(python_image="a.image"),
        kernel_from_url("sqlite+aiosqlite:///:memory:", python_image="a.image"),
    )
    with VirtualFileSystem(python_image="a.image") as sync:
        assert sync._fs._python_image == str(tmp_path / "a.image")
    monkeypatch.chdir("/")
    for fs in made:
        await _python(fs)
        await fs.close()
    assert [work.asked for work in double.loads] == [str(tmp_path / "a.image")]
    assert double.makings == []


@pytest.mark.parametrize(("given", "refused"), [("", ValueError), (b"a.image", TypeError), (3, TypeError)])
def test_a_path_that_names_no_file_is_refused_as_the_file_system_is_made(given: Any, refused: type[Exception]) -> None:
    with pytest.raises(refused, match="python_image"):
        AsyncVirtualFileSystem(python_image=given)


# ---------------------------------------------------------------------------
# The failures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", [None, FILE], ids=["a making", "a load"])
async def test_a_failed_making_answers_126_and_the_next_run_tries_again(
    double: ProgramDouble,
    caplog: pytest.LogCaptureFixture,
    thread_gate: Callable[[], threading.Event],
    path: str | None,
) -> None:
    gate = thread_gate()

    def breaks() -> ImageDouble:
        gate.wait()
        raise SnapshotFailed(f"the engine broke at {SECRET}")

    double.make = double.read = breaks
    fs = AsyncVirtualFileSystem(python_image=path)
    with caplog.at_level(logging.WARNING):
        runs = [asyncio.create_task(_python(fs)) for _ in range(2)]
        await _until(lambda: fs._lines.run_places.held_count == 2 and bool(double.makings or double.loads))
        gate.set()
        answers = await asyncio.gather(*runs)
    for ran in answers:
        (error,) = ran.errors
        assert (ran.exit_code, error.kind, str(error.path)) == (126, ErrorKind.unavailable, "/bin/python3")
        assert error.retryable is True
        told = "python3: Unavailable: its image could not be made; the host's log holds the cause\n"
        assert (ran.stderr, SECRET in str(ran)) == (told, False)
    (record,) = caplog.records
    assert (record.name, record.levelname, SECRET in record.getMessage()) == ("vfs.programs.image", "WARNING", True)
    double.make = double.read = ImageDouble
    assert (await _python(fs)).exit_code == 0
    assert len(double.makings) + len(double.loads) == 2


class EnginePanic(BaseException):
    """What stands for a panic of wasiverse's Rust, which reaches Python as no ``Exception``."""


async def test_a_making_that_panics_is_not_kept(double: ProgramDouble) -> None:
    """Guards a load that nothing settles, which every later run would wait for until its deadline."""
    double.make = raising(EnginePanic("the engine broke"))
    fs = AsyncVirtualFileSystem()
    await _python(fs)
    double.make = ImageDouble
    assert (await _python(fs)).exit_code == 0


async def test_a_thread_that_cannot_start_is_not_kept(
    double: ProgramDouble, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Guards a machine at its limit of threads for a moment, which would end Python for the life of the process."""
    start = threading.Thread.start

    def refused(thread: threading.Thread) -> None:
        if thread.name == IMAGE_THREAD:
            raise RuntimeError("can't start new thread")
        start(thread)

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 2_000})
    with monkeypatch.context() as full, caplog.at_level(logging.WARNING, image.logger.name):
        full.setattr(threading.Thread, "start", refused)
        assert (await _python(fs)).exit_code == 126
    told = [record.getMessage() for record in caplog.records if record.name == image.logger.name]
    assert told == ["the image of Python could not be made: RuntimeError: can't start new thread"]
    assert (await _python(fs)).exit_code == 0


async def test_a_making_with_no_program_answers_as_files_gone(
    double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    double.make = raising(NotDownloaded(f"python is not at {SECRET}"))
    with caplog.at_level(logging.WARNING):
        ran = await _python(AsyncVirtualFileSystem())
    assert (ran.exit_code, ran.errors[0].kind) == (126, ErrorKind.program_unavailable)
    assert [record.name for record in caplog.records] == [PROGRAMS_LOGGER.name]
    assert SECRET not in str(ran)


async def test_a_budget_under_the_image_refuses_python_and_runs_jq(double: ProgramDouble) -> None:
    double.read = lambda: ImageDouble(248_774_656)
    limit = 128 << 20
    fs = AsyncVirtualFileSystem(python_image=FILE, shell_budgets={"program_memory_bytes": limit})
    ran = await _python(fs)
    (error,) = ran.errors
    assert (ran.exit_code, error.kind) == (137, ErrorKind.budget_exhausted)
    assert error.data == {"budget": "program_memory_bytes", "limit": limit}
    assert ran.stderr == (
        "python3: Budget exhausted: its image needs 248774656 bytes, "
        f"more than its program_memory_bytes budget of {limit}\n"
    )
    assert double.runs == []
    assert (await fs.exec("/bin/jq", authority=ANN)).exit_code == 0
    even = AsyncVirtualFileSystem(python_image=FILE, shell_budgets={"program_memory_bytes": 248_774_656})
    assert (await _python(even)).exit_code == 0


# ---------------------------------------------------------------------------
# The words
# ---------------------------------------------------------------------------


async def test_the_python_row_is_the_image_and_local_imports(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(python_image=FILE)
    await _python(fs)
    await fs.exec("/bin/jq", authority=ANN)
    python, jq = (run.keywords for run in double.runs)
    assert python.keys() - jq.keys() == {"snapshot", "local_imports"}
    assert isinstance(python["snapshot"], ImageDouble)
    assert python["local_imports"] is True


@pytest.mark.parametrize(
    "words",
    [
        ["-Xhost-results"],
        ["-B", "-Xhost-results", "-c", "1"],
        ["-Xhost-other"],
        ["-X", "dev", "-Xhost-results=figures"],
    ],
)
async def test_a_host_flag_is_refused_before_the_run(double: ProgramDouble, words: list[str]) -> None:
    fs = AsyncVirtualFileSystem()
    for word in ("python", "python3"):
        ran = await fs.exec(f"/bin/{word}", words, authority=ANN)
        assert (ran.exit_code, ran.errors[0].kind, str(ran.errors[0].path)) == (2, ErrorKind.invalid, f"/bin/{word}")
        assert ran.errors[0].message.endswith("flags beginning -Xhost belong to the program runner")
    assert (double.runs, double.makings, fs._lines._run_places) == ([], [], None)


@pytest.mark.parametrize(
    "words",
    [
        ["-c", "pass", "-Xhost-results"],
        ["-m", "mod", "-Xhost-results"],
        ["-", "-Xhost-results"],
        ["s.py", "-Xhost-results"],
        ["", "-Xhost-results"],
        ["-X", "host-results"],
        ["-X", "-Xhost-results", "s.py"],
        ["-X"],
        [],
    ],
)
async def test_a_word_that_is_no_host_flag_reaches_python(double: ProgramDouble, words: list[str]) -> None:
    ran = await AsyncVirtualFileSystem().exec("/bin/python3", words, authority=ANN)
    assert (ran.exit_code, [run.args for run in double.runs]) == (0, [words])


async def test_a_host_flag_is_an_ordinary_word_of_another_program(double: ProgramDouble) -> None:
    await AsyncVirtualFileSystem().exec("/bin/rev", ["-Xhost-results"], authority=ANN)
    assert [run.args for run in double.runs] == [["-Xhost-results"]]


async def test_python_in_its_own_librarys_folder_is_refused_and_rev_is_not(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem()
    said = "python cannot run in /usr/local/lib, where its own library is; start it from another directory"
    assert (await fs.write(path="/usr/local/lib/deep/a", content="x", parents=True)).success
    for cwd in ("/usr/local/lib", "/usr/local/lib/deep"):
        ran = await _python(fs, cwd=cwd)
        assert (ran.exit_code, ran.errors[0].kind) == (2, ErrorKind.invalid)
        assert ran.errors[0].message.endswith(said)
        typed = await fs.cli("python3 -c 1; echo $?", cwd=cwd, authority=ANN)
        assert (typed.stdout, said in typed.stderr) == ("2\n", True)
    assert (double.runs, double.makings, fs._lines._run_places) == ([], [], None)
    for cwd in ("/usr/local", "/usr/local/library"):
        assert (await _python(fs, cwd=cwd)).exit_code == 0
    assert (await fs.exec("/bin/rev", cwd="/usr/local/lib", authority=ANN)).exit_code == 0
