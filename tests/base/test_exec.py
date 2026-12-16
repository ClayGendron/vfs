"""The verb ``exec`` through the router: what a storage is handed, and what every face answers.

A storage that declares ``exec`` is handed the words, the object, the input,
the directory and the environment, and its streams and status reach the
caller through its mount. Every answer of every face is a ``Run``,
refusals included, so a caller reads ``exit_code`` without asking.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING

from tests.support.base_doubles import BindableStorage, RecorderStorage, RunnerStorage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, Outcome, ResultError, Rows, Run, Severity
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    from vfs.ops import Op

ALICE = Authority.of(Principal("alice"))
# A storage that serves the read family and nothing that runs.
_NO_EXEC: frozenset[Op] = frozenset({"read", "stat", "ls", "tree"})


async def _mounted(answer: Outcome | None = None) -> tuple[AsyncVirtualFileSystem, RunnerStorage]:
    """A default file system with a runner mounted at ``/tools``."""
    fs = AsyncVirtualFileSystem()
    runner = RunnerStorage(answer=answer)
    await fs.add_mount(runner, "/tools")
    return fs, runner


def _fact(kind: ErrorKind) -> ResultError:
    return ResultError(kind=kind, message="refused")


# ---------------------------------------------------------------------------
# What the storage is handed
# ---------------------------------------------------------------------------


async def test_exec_hands_the_storage_every_keyword_as_decided() -> None:
    fs, runner = await _mounted()
    words, env = ["a", "b"], {"K": "v"}
    answer = await fs.exec("/tools/x", words, stdin=b"", cwd="/work", env=env)
    assert answer.success is True
    handed = {"path": "/x", "args": ("a", "b"), "arguments": None, "stdin": b"", "cwd": "/work", "env": {"K": "v"}}
    assert runner.calls == [("exec", handed)]
    recorded = runner.calls[0][1]
    assert type(recorded["args"]) is tuple and recorded["args"] is not words
    assert recorded["env"] is not env
    assert isinstance(recorded["path"], Path) and isinstance(recorded["cwd"], Path)


class _ShiftingEnvironment(Mapping[str, str]):
    """A caller's mapping whose value changes after its first read, counting every read."""

    def __init__(self) -> None:
        self.reads = 0

    def __getitem__(self, name: str) -> str:
        self.reads += 1
        return "good" if self.reads == 1 else "bad\x00value"

    def __iter__(self) -> Iterator[str]:
        return iter(["K"])

    def __len__(self) -> int:
        return 1


async def test_the_storage_is_handed_exactly_the_environment_the_gate_judged() -> None:
    fs, runner = await _mounted()
    shifting = _ShiftingEnvironment()
    answer = await fs.exec("/tools/x", env=shifting)
    assert (answer.success, answer.exit_code) == (True, 0)
    assert [kwargs["env"] for _op, kwargs in runner.calls] == [{"K": "good"}]
    assert shifting.reads == 1


async def test_unconnected_and_empty_input_reach_the_storage_apart() -> None:
    fs, runner = await _mounted()
    await fs.exec("/tools/x")
    await fs.exec("/tools/x", stdin=b"")
    assert [kwargs["stdin"] for _op, kwargs in runner.calls] == [None, b""]


async def test_arguments_reach_the_storage_as_given_and_no_words_are_made() -> None:
    fs, runner = await _mounted()
    await fs.exec("/tools/geocode", arguments={"q": "Paris"})
    [(_op, kwargs)] = runner.calls
    assert (kwargs["args"], kwargs["arguments"]) == ((), {"q": "Paris"})


# ---------------------------------------------------------------------------
# What comes back
# ---------------------------------------------------------------------------


async def test_the_storage_streams_and_status_reach_the_caller_through_a_mount() -> None:
    slow = ResultError(kind=ErrorKind.unavailable, message="slow", path=Path("/x"), severity=Severity.warning)
    printed = Run(ops=("exec",), stdout="out\n", stderr="err\n", exit_code=3, errors=[slow])
    fs, _runner = await _mounted(printed)
    answer = await fs.exec("/tools/x")
    assert type(answer) is Run
    assert (answer.stdout, answer.stderr, answer.exit_code, answer.success) == ("out\n", "err\n", 3, True)
    assert [(error.path, error.source) for error in answer.errors] == [("/tools/x", "/tools")]


async def test_a_plain_result_from_a_storage_is_lifted() -> None:
    plain = Rows[EntryRow](ops=("exec",), rows=[EntryRow(path=Path("/x"), kind="file")])
    fs, _runner = await _mounted(plain)
    ran = await fs.exec("/tools/x")
    assert type(ran) is Run
    assert (ran.ops, ran.exit_code, ran.stdout, ran.stderr) == (("exec",), 0, "", "")
    # A Run holds no rows: the row a plain answer held is not carried, as a field or as an extra.
    assert "rows" not in ran.model_dump() and not ran.model_extra
    fs, _runner = await _mounted(Rows[EntryRow](ops=("exec",), errors=[_fact(ErrorKind.not_found)]))
    missing = await fs.exec("/tools/x")
    assert type(missing) is Run
    assert (missing.success, missing.exit_code) == (False, 127)


async def test_a_failed_storage_answer_never_reports_status_zero() -> None:
    fs, _runner = await _mounted(Run(errors=[_fact(ErrorKind.permission_denied)]))
    answer = await fs.exec("/tools/x")
    assert (answer.success, answer.exit_code) == (False, 126)


async def test_exec_where_nothing_serves_the_path_is_unsupported_with_status_126() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(BindableStorage(caps=frozenset({"search"})), "/bare", authority=Authority.system())
    for path in ("/bare/tool", "bare/tool", "/bare/other/paint"):
        answer = await fs.exec(path)
        assert type(answer) is Run, path
        assert [error.kind for error in answer.errors] == [ErrorKind.unsupported], path
        assert (answer.exit_code, answer.stdout, answer.stderr) == (126, "", ""), path
    missing_bin = await fs.exec("/bin/paint")
    assert type(missing_bin) is Run
    assert [error.kind for error in missing_bin.errors] == [ErrorKind.not_found]
    assert (missing_bin.exit_code, missing_bin.stdout, missing_bin.stderr) == (127, "", "")
    meta = await fs.exec("/.vfs/bin/paint")
    assert type(meta) is Run
    assert [error.kind for error in meta.errors] == [ErrorKind.invalid]
    assert (meta.exit_code, meta.stdout, meta.stderr) == (2, "", "")


async def test_a_call_sent_twice_runs_twice() -> None:
    fs, runner = await _mounted()
    await fs.exec("/tools/x", ["a"])
    await fs.exec("/tools/x", ["a"])
    assert len(runner.calls) == 2 and runner.calls[0] == runner.calls[1]


# ---------------------------------------------------------------------------
# Every face answers a Run
# ---------------------------------------------------------------------------


async def test_every_face_answers_exec_with_a_run() -> None:
    """Four faces, served and unserved and closed, the facade's loop refusal, and a session over a closed face."""
    statuses: dict[str, int] = {}

    router = AsyncVirtualFileSystem(storage=RecorderStorage())
    statuses["router served"] = _status(await router.exec("/tool"))
    unserved = AsyncVirtualFileSystem(storage=RecorderStorage(caps=_NO_EXEC), deny_ops={"exec"})
    statuses["router unsupported"] = _status(await unserved.exec("/tool"))
    session = await router.session(authority=ALICE)
    statuses["async session served"] = _status(await session.exec("/tool"))
    statuses["async session unsupported"] = _status(await (await unserved.session(authority=ALICE)).exec("/tool"))
    await router.close()
    statuses["router closed"] = _status(await router.exec("/tool"))
    statuses["async session over a closed router"] = _status(await session.exec("/tool"))

    await asyncio.to_thread(_the_sync_faces, statuses)
    assert statuses == {
        "router served": 0,
        "router unsupported": 126,
        "async session served": 0,
        "async session unsupported": 126,
        "router closed": 126,
        "async session over a closed router": 126,
        "facade served": 0,
        "facade unsupported": 126,
        "facade on its own loop": 2,
        "sync session served": 0,
        "sync session unsupported": 126,
        "sync session over a closed facade": 126,
        "facade closed": 126,
    }


def _the_sync_faces(statuses: dict[str, int]) -> None:
    """Drive the facade and its session on a thread of their own, as a caller without a loop does."""
    with VirtualFileSystem(storage=RecorderStorage(caps=_NO_EXEC), deny_ops={"exec"}) as unserved:
        statuses["facade unsupported"] = _status(unserved.exec("/tool"))
        statuses["sync session unsupported"] = _status(unserved.session(authority=ALICE).exec("/tool"))
    fs = VirtualFileSystem(storage=RecorderStorage())
    statuses["facade served"] = _status(fs.exec("/tool"))

    async def from_the_loop() -> Run:
        return fs.exec("/tool")

    statuses["facade on its own loop"] = _status(asyncio.run_coroutine_threadsafe(from_the_loop(), fs._loop).result(60))
    session = fs.session(authority=ALICE)
    statuses["sync session served"] = _status(session.exec("/tool"))
    fs.close()
    statuses["sync session over a closed facade"] = _status(session.exec("/tool"))
    statuses["facade closed"] = _status(fs.exec("/tool"))


def _status(answer: object) -> int:
    """The exit status of an answer that must be a Run, or -1 when it is not one."""
    return answer.exit_code if isinstance(answer, Run) else -1
