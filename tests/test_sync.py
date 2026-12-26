"""The synchronous face: every kernel and session verb as a plain call, one loop on one thread per facade."""

from __future__ import annotations

import asyncio
import concurrent.futures
import gc
import inspect
import re
import sqlite3
import subprocess
import sys
import threading
import warnings
from datetime import timedelta
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any

import pytest
from jupyter_client.manager import KernelManager
from sqlalchemy import event

import vfs
import vfs.sync as sync_module
from tests.base.test_authority import ALICE, CALLS, seen
from tests.support.base_doubles import BindableStorage, CannedStorage, RecorderStorage
from tests.support.kernel_store import PROBE_TABLE, file_rows, files_in, probe_kind, probe_rows, probe_table
from tests.support.server_schemas import server_schema
from tests.support.statements import is_statistics_statement
from vfs import AsyncToolContext, Authority, Decision, Principal, Step, ToolContext, ToolError, WriteStep, policy, tool
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.exceptions import ValidationError, WriteConflictError
from vfs.models import Entry, EntryRow, SearchHit, SearchRegion
from vfs.mounts import Kernel
from vfs.ops import ALL_OPS, FRONT_METHODS, MANAGEMENT_METHODS, Op
from vfs.paths import Path
from vfs.results import ANSWERS, ErrorKind, Ranking, Rows
from vfs.session import AsyncSession
from vfs.session_guard import SessionGuard
from vfs.session_records import AsyncSessionAudience
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.sync import (
    CLOSED_MANAGEMENT_DETAIL,
    FOREIGN_LOOP_WARNING,
    LOOP_THREAD_DETAIL,
    LOOP_THREAD_NAME,
    Session,
    VirtualFileSystem,
)
from vfs.sync_session import SessionAudience

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.models import Change

REPO = FsPath(__file__).resolve().parents[1]

# A return or parameter annotation that names the async family maps to the sync one.
FAMILY = {"AsyncSession": "Session", "AsyncVirtualFileSystem": "VirtualFileSystem"}

SCRIPT = """\
from vfs import VirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage

with VirtualFileSystem(storage=InMemoryStorage()) as fs:
    written = fs.write(path="/a.txt", content="x")
    read = fs.read("/a.txt")
print(written.success, read.success)
"""

CELLS = (
    "from vfs import VirtualFileSystem\n"
    "from vfs.storage.backends.memory import InMemoryStorage\n"
    "fs = VirtualFileSystem(storage=InMemoryStorage())",
    'print(fs.write(path="/a.txt", content="x").success)',
    'print(fs.read("/a.txt").success)',
    "fs.close()",
    "import threading\nprint(sorted(t.name for t in threading.enumerate()))",
)

NOTICE = FOREIGN_LOOP_WARNING.split("{op}")[1]
"""The part of the notice after the verb's name, what a cell's stderr shows."""

STATS = {"n_docs": 50, "avg_dl": 3.0, "terms": {"lease": {"df": 5, "idf": 0.0}}}


def _row(path: str, score: float, text: str) -> SearchHit:
    return SearchHit(path=Path(path), score=score, regions=(SearchRegion(start=1, end=1, content=text, score=score),))


def _mount(rows: list[SearchHit]) -> CannedStorage:
    return CannedStorage({"search": Ranking(ops=("search",), rows=rows, lexical_stats=STATS, legs={"m": 1})})


def _loop_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == LOOP_THREAD_NAME]


def _normalized(signature: inspect.Signature) -> tuple[list[tuple[str, Any, Any, Any]], Any]:
    params = [
        (name, p.kind, p.default, FAMILY.get(p.annotation, p.annotation)) for name, p in signature.parameters.items()
    ]
    return params, FAMILY.get(signature.return_annotation, signature.return_annotation)


def _assert_twins(original: Any, twin: Any) -> None:
    """The twin's parameters are the original's; its return names the sync family where the original named the async."""
    o_params, o_return = _normalized(inspect.signature(original))
    t_params, t_return = _normalized(inspect.signature(twin))
    assert t_params == o_params
    assert t_return == o_return


class HangingReadStorage(RecorderStorage):
    """A read that never answers: the in-flight call a close or an interrupt must cancel."""

    def __init__(self) -> None:
        super().__init__(name="hanging", description="Hanging read storage double")
        self.started = threading.Event()

    async def read(self, *, authority: Any = None, **kwargs: Any) -> Rows[EntryRow]:
        self.started.set()
        await asyncio.Event().wait()
        return Rows[EntryRow](ops=("read",), rows=[])


class RespawningReadStorage(HangingReadStorage):
    """A read that, when cancelled, leaves a new task behind: the orphan only the runner's own sweep can end."""

    async def read(self, *, authority: Any = None, **kwargs: Any) -> Rows[EntryRow]:
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            asyncio.get_running_loop().create_task(asyncio.Event().wait())
        return Rows[EntryRow](ops=("read",), rows=[])


class DrainOrderStorage(HangingReadStorage):
    """A hanging read beside a background task of the storage's own; its close records which of the two is done.

    The read takes one more loop step to finish its cancellation, as a
    real statement does, so a drain that cancels and does not wait
    reaches the storage's close with the read still running.
    """

    def __init__(self) -> None:
        super().__init__()
        self.reading: asyncio.Task[Any] | None = None
        self.background: asyncio.Task[Any] | None = None
        self.record: tuple[bool, bool] | None = None

    async def read(self, *, authority: Any = None, **kwargs: Any) -> Rows[EntryRow]:
        self.reading = asyncio.current_task()
        self.background = asyncio.get_running_loop().create_task(asyncio.Event().wait())
        try:
            return await super().read(authority=authority, **kwargs)
        except asyncio.CancelledError:
            await asyncio.sleep(0)
            raise

    async def close(self) -> None:
        assert self.reading is not None and self.background is not None
        self.record = (self.reading.done(), self.background.done())
        self.background.cancel()


# Each management method that hops to the loop, called on a facade that holds a mount at /low.
MANAGEMENT_CALLS: dict[str, Callable[[VirtualFileSystem], Any]] = {
    "add_mount": lambda fs: fs.add_mount(RecorderStorage(), "/late"),
    "remove_mount": lambda fs: fs.remove_mount("/low"),
    "update_mount": lambda fs: fs.update_mount("/low", no_overlay=True),
    "install_extensions": lambda fs: fs.install_extensions("/low"),
    "locate": lambda fs: fs.locate("/low/l1"),
    "locate_edge": lambda fs: fs.locate_edge("/low/l1", "/high/h1"),
    "open_mounts": lambda fs: fs.open_mounts(),
    "session": lambda fs: fs.session("c", authority=ALICE),
    "sessions": lambda fs: fs.sessions(authority=Authority.system()),
    "remove_session": lambda fs: fs.remove_session("alice", "c", authority=Authority.system()),
    "add_mcp": lambda fs: fs.add_mcp("maps", "https://maps.example/mcp"),
    "remove_mcp": lambda fs: fs.remove_mcp("maps"),
    "remove_tool": lambda fs: fs.remove_tool("shout"),
}


class CallbackStage:
    """A reranker that reaches for the sync handle from the loop thread, the deadlock the facade refuses."""

    def __init__(self, management: str = "add_mount") -> None:
        self.fs: VirtualFileSystem | None = None
        self.seen: list[Any] = []
        self.management = MANAGEMENT_CALLS[management]

    async def rerank(self, query: str, candidates: Any, *, limit: int) -> Any:
        assert self.fs is not None
        self.seen.append(self.fs.read("/low/l1"))
        try:
            self.management(self.fs)
        except RuntimeError as exc:
            self.seen.append(exc)
        return candidates


# ---------------------------------------------------------------------------
# The notebook and the script
# ---------------------------------------------------------------------------


def test_write_then_read_through_the_facade() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        written = fs.write(path="/a.txt", content="x")
        read = fs.read("/a.txt")
    assert written.success is True
    assert read.success is True
    assert read.one().content == "x"


def test_the_facade_forwards_a_required_vid() -> None:
    """Mutation guarded: a twin that drops ``if_vid`` and writes over the file unguarded."""
    fs = vfs.VirtualFileSystem()
    try:
        assert fs.write(path="/a.txt", content="one").success is True
        seen = fs.stat(path="/a.txt").one().vid
        assert fs.write(path="/a.txt", content="two").success is True
        stale = fs.write(path="/a.txt", content="three", if_vid=seen)
        assert [error.kind for error in stale.errors] == [vfs.ErrorKind.conflict]
        assert fs.read(path="/a.txt").one().content == "two"
    finally:
        fs.close()


def test_the_facade_forwards_an_edits_required_vids() -> None:
    """Mutation guarded: an ``edit`` twin that drops ``if_vid`` or ``if_vids`` and edits the file unguarded."""
    fs = vfs.VirtualFileSystem()
    try:
        assert fs.write(path="/a.txt", content="alpha").success is True
        stale = "0" * 20
        single = fs.edit("/a.txt", old="alpha", new="beta", if_vid=stale)
        batch = fs.edit(paths=["/a.txt"], old="alpha", new="beta", if_vids={"/a.txt": stale})
        assert [error.kind for error in (*single.errors, *batch.errors)] == [vfs.ErrorKind.conflict] * 2
        assert fs.read(path="/a.txt").one().content == "alpha"
    finally:
        fs.close()


@pytest.mark.parametrize("verb", ["delete", "move", "copy", "restore"])
def test_the_facade_forwards_each_verbs_required_vid(verb: str) -> None:
    """Mutation guarded: a twin that drops ``if_vid`` or ``if_vids`` on a verb, which then changes the row unguarded."""
    fs = vfs.VirtualFileSystem()
    try:
        assert fs.write(path="/a.txt", content="alpha").success is True
        if verb in ("move", "copy"):
            assert fs.write(path="/src.txt", content="beta").success is True
        if verb == "restore":
            assert fs.delete(path="/a.txt").success is True
        stale = "0" * 20
        paths = ["/a.txt"]
        keyed = {"/a.txt": stale}
        calls = {
            "delete": (
                lambda: fs.delete("/a.txt", if_vid=stale),
                lambda: fs.delete(paths=paths, if_vids=keyed),
            ),
            "move": (
                lambda: fs.move("/a.txt", "/b.txt", if_vid=stale),
                lambda: fs.move(moves=[("/a.txt", "/b.txt")], if_vids=keyed),
                lambda: fs.move("/src.txt", "/a.txt", replace=True, if_dest_vid=stale),
                lambda: fs.move(moves=[("/src.txt", "/a.txt")], replace=True, if_dest_vids=keyed),
            ),
            "copy": (
                lambda: fs.copy("/a.txt", "/b.txt", if_vid=stale),
                lambda: fs.copy(copies=[("/a.txt", "/b.txt")], if_vids=keyed),
                lambda: fs.copy("/src.txt", "/a.txt", replace=True, if_dest_vid=stale),
                lambda: fs.copy(copies=[("/src.txt", "/a.txt")], replace=True, if_dest_vids=keyed),
            ),
            "restore": (
                lambda: fs.restore("/a.txt", if_vid=stale),
                lambda: fs.restore(paths=paths, if_vids=keyed),
            ),
        }
        for call in calls[verb]:
            assert [error.kind for error in call().errors] == [vfs.ErrorKind.conflict]
        assert fs.stat(path="/a.txt").success is (verb != "restore")
    finally:
        fs.close()


def test_a_plain_interpreter_with_no_loop_writes_and_reads() -> None:
    """A script with no asyncio.run harness: the facade's own loop is the only one."""
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, check=False, cwd=REPO)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "True True\n"


@pytest.mark.slow
def test_the_cells_run_in_a_real_ipykernel() -> None:
    """The kernel's loop is running on the main thread while each cell blocks on the facade."""
    assert not any("nest_asyncio" in cell for cell in CELLS)
    manager = KernelManager(kernel_name="python3")
    manager.start_kernel()
    client = manager.blocking_client()
    outputs: list[list[str]] = []
    try:
        client.start_channels()
        client.wait_for_ready()
        for cell in CELLS:
            lines: list[str] = []

            def hook(message: dict[str, Any], lines: list[str] = lines) -> None:
                if message["msg_type"] == "stream":
                    lines.append(message["content"]["text"])

            reply = client.execute_interactive(cell, output_hook=hook)
            assert reply["content"]["status"] == "ok", (cell, reply["content"], lines)
            outputs.append(lines)
    finally:
        client.stop_channels()
        manager.shutdown_kernel(now=True)
    assert "True" in "".join(outputs[1])
    assert "True" in "".join(outputs[2])
    assert LOOP_THREAD_NAME not in "".join(outputs[4])
    # The kernel's loop is foreign to the facade: the notice appears once across the cells, no more.
    assert "".join(line for lines in outputs for line in lines).count(NOTICE) == 1


async def test_close_works_from_inside_a_running_loop() -> None:
    """A notebook cell closes the facade while the kernel's loop runs on the same thread."""
    fs = VirtualFileSystem(storage=InMemoryStorage())
    assert fs.ls("/").success is True
    fs.close()
    assert fs.closed is True
    assert _loop_threads() == []


# ---------------------------------------------------------------------------
# Parity: the twins and the originals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(ALL_OPS | MANAGEMENT_METHODS | FRONT_METHODS))
def test_every_router_coroutine_has_a_sync_twin(name: str) -> None:
    """A verb that joins the router without its twin fails here by name."""
    original = getattr(AsyncVirtualFileSystem, name)
    twin = getattr(VirtualFileSystem, name)
    assert inspect.iscoroutinefunction(original)
    assert not inspect.iscoroutinefunction(twin)
    _assert_twins(original, twin)


SESSION_COROUTINES = sorted(
    name for name, _ in inspect.getmembers(AsyncSession, inspect.iscoroutinefunction) if not name.startswith("_")
)


@pytest.mark.parametrize("name", SESSION_COROUTINES)
def test_every_session_coroutine_has_a_sync_twin(name: str) -> None:
    twin = getattr(Session, name)
    assert not inspect.iscoroutinefunction(twin)
    _assert_twins(getattr(AsyncSession, name), twin)


def test_the_constructors_and_the_context_managers_are_twins() -> None:
    assert len(SESSION_COROUTINES) == len(ALL_OPS) + 5  # cli, fork, rewind, start_turn and turns, which are no op
    _assert_twins(AsyncVirtualFileSystem.__init__, VirtualFileSystem.__init__)
    _assert_twins(AsyncSession.__init__, Session.__init__)
    _assert_twins(AsyncVirtualFileSystem.session, VirtualFileSystem.session)
    _assert_twins(AsyncVirtualFileSystem.mounts, VirtualFileSystem.mounts)
    _assert_twins(AsyncVirtualFileSystem.capabilities, VirtualFileSystem.capabilities)
    _assert_twins(AsyncVirtualFileSystem.mcp_servers, VirtualFileSystem.mcp_servers)
    # The router has no async context manager; the facade's exists because it owns a thread.
    assert not hasattr(AsyncVirtualFileSystem, "__aenter__")
    assert callable(VirtualFileSystem.__enter__) and callable(VirtualFileSystem.__exit__)


def test_every_face_spells_the_verbs_search_and_traverse() -> None:
    # Mutant: leave an old method on one face, or answer under an old op name.
    for face in (AsyncVirtualFileSystem, AsyncSession, VirtualFileSystem, Session):
        assert callable(face.search) and callable(face.traverse), face.__name__
        assert not hasattr(face, "glean") and not hasattr(face, "graph"), face.__name__
    with VirtualFileSystem() as fs:
        fs.add_mount(InMemoryStorage(), "/m")
        assert fs.write(path="/m/a.md", content="a lantern").success is True
        assert fs.search("lantern", paths=("/m",)).ops == ("search",)
        assert fs.traverse("inbound", "/m/a.md").ops == ("traverse",)


# ---------------------------------------------------------------------------
# The deadlock guard
# ---------------------------------------------------------------------------


@pytest.mark.timeout(60, method="thread")
def test_a_verb_from_the_loop_thread_is_refused_not_hung() -> None:
    """Dropping the loop-thread check in `_result` makes this hang on its own loop; the timeout names it."""
    stage = CallbackStage()
    with VirtualFileSystem(rerankers=(stage,)) as fs:
        stage.fs = fs
        fs.add_mount(_mount([_row("/l1", 0.2, "lease lease"), _row("/l2", 0.1, "nothing")]), "/low")
        fs.add_mount(_mount([_row("/h1", 0.9, "unrelated"), _row("/h2", 0.8, "a lease")]), "/high")
        merged = fs.search("lease")
    assert merged.success is True
    refusal = stage.seen[0]
    assert isinstance(refusal, Rows)
    assert refusal.ops == ("read",)
    assert refusal.errors[0].kind is ErrorKind.invalid
    assert "loop thread" in refusal.errors[0].message


def test_every_management_method_that_hops_is_called_below() -> None:
    assert frozenset(MANAGEMENT_CALLS) == MANAGEMENT_METHODS - {"close"}


@pytest.mark.timeout(60, method="thread")
@pytest.mark.parametrize("method", sorted(MANAGEMENT_CALLS))
def test_a_management_call_from_the_loop_thread_raises(method: str) -> None:
    """Dropping the management hop or its loop-thread check makes this hang; the timeout names it."""
    stage = CallbackStage(method)
    with VirtualFileSystem(rerankers=(stage,)) as fs:
        stage.fs = fs
        fs.add_mount(_mount([_row("/l1", 0.2, "lease")]), "/low")
        fs.add_mount(_mount([_row("/h1", 0.9, "lease")]), "/high")
        assert fs.search("lease").success is True
        assert [str(mount.path) for mount in fs.mounts()] == ["/", "/high", "/low"]
        assert fs.mounts()[-1].no_overlay is False
    raised = stage.seen[1]
    assert isinstance(raised, RuntimeError)
    assert str(raised) == LOOP_THREAD_DETAIL


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def test_close_stops_the_loop_thread_and_is_idempotent() -> None:
    fs = VirtualFileSystem(storage=InMemoryStorage())
    assert fs.ls("/").success is True
    assert len(_loop_threads()) == 1
    assert fs.closed is False
    fs.close()
    assert fs.closed is True
    assert _loop_threads() == []
    assert fs.close() is None
    with VirtualFileSystem(storage=InMemoryStorage()) as other:
        assert len(_loop_threads()) == 1
    assert other.closed is True
    assert _loop_threads() == []


def test_the_facade_closes_the_kernel_store(tmp_path: FsPath) -> None:
    """Guards a facade whose close leaves rows written behind unwritten, the store's engine open, or its thread."""
    facade = VirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    store = facade._fs._kernel_store

    async def put() -> None:
        table = await probe_table(store)
        kind = probe_kind(table)
        store.register_behind(kind)
        store.put_behind(kind, probe_rows(3))

    asyncio.run_coroutine_threadsafe(put(), facade._loop).result(timeout=60)
    facade.close()
    written = file_rows(tmp_path / "knowledge.db", PROBE_TABLE)
    assert (written, files_in(tmp_path), _loop_threads()) == (3, ["knowledge.db"], [])


@pytest.mark.parametrize("op", sorted(ALL_OPS))
def test_a_verb_after_close_answers_the_closed_fact(op: Op) -> None:
    """The same fact the router mints after its own close, minted before any hop is attempted."""
    storage = RecorderStorage()
    fs = VirtualFileSystem(storage=storage)
    fs.close()
    result = getattr(fs, op)(**CALLS[op])
    assert type(result) is ANSWERS[op]
    assert result.ops == (op,)
    assert result.success is False
    assert [error.kind for error in result.errors] == [ErrorKind.backend_unavailable]
    assert result.errors[0].message.endswith("the filesystem is closed")
    assert storage.calls == []


@pytest.mark.parametrize("method", sorted(MANAGEMENT_CALLS))
def test_a_management_call_after_close_raises(method: str) -> None:
    fs = VirtualFileSystem(storage=RecorderStorage())
    fs.close()
    # Matched whole, so asyncio's own refusal of a stopped loop cannot pass for the facade's.
    with pytest.raises(RuntimeError, match=f"^{re.escape(CLOSED_MANAGEMENT_DETAIL)}$"):
        MANAGEMENT_CALLS[method](fs)
    assert fs.mounts() == ()
    assert fs.capabilities() == frozenset()


@pytest.mark.timeout(60)
def test_close_cancels_the_calls_other_threads_are_waiting_on() -> None:
    """A pooled worker mid-call sees a cancellation; dropping the drain and the runner's sweep hangs the join."""
    storage = HangingReadStorage()
    fs = VirtualFileSystem(storage=storage)
    outcome: list[BaseException | Rows[EntryRow]] = []

    def worker() -> None:
        try:
            outcome.append(fs.read("/a.txt"))
        except BaseException as exc:  # the whole point is which exception arrives
            outcome.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    storage.started.wait()
    fs.close()
    thread.join()
    assert _loop_threads() == []
    assert isinstance(outcome[0], concurrent.futures.CancelledError)


@pytest.mark.timeout(60)
def test_the_runner_sweeps_a_task_born_during_shutdown() -> None:
    """A task spawned as the drain cancels its parent outlives the drain; without the runner's sweep the join hangs."""
    storage = RespawningReadStorage()
    fs = VirtualFileSystem(storage=storage)
    outcome: list[BaseException | Rows[EntryRow]] = []

    def worker() -> None:
        try:
            outcome.append(fs.read("/a.txt"))
        except BaseException as exc:  # the whole point is which exception arrives
            outcome.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    storage.started.wait()
    fs.close()
    thread.join()
    assert _loop_threads() == []
    assert isinstance(outcome[0], concurrent.futures.CancelledError)


@pytest.mark.timeout(60)
def test_the_runner_cancels_a_task_still_pending_when_the_loop_stops() -> None:
    """A task the facade never launched outlives the drain; without the runner's cancel the join hangs.

    Without the runner's gather the task is still cancelling when the loop
    closes: its cleanup takes many loop steps. The test holds the task
    itself, so garbage collection cannot take it before the loop stops.
    """
    fs = VirtualFileSystem(storage=InMemoryStorage())

    async def linger() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            for _ in range(100):
                await asyncio.sleep(0)

    async def spawn() -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(linger())

    task = asyncio.run_coroutine_threadsafe(spawn(), fs._loop).result(timeout=60)
    fs.close()
    assert task.cancelled()
    assert _loop_threads() == []


@pytest.mark.timeout(60)
def test_the_drain_cancels_the_launched_call_and_leaves_the_background_task() -> None:
    """Guards: a drain that cancels nothing, or every task on the loop, or a call the facade never tracked or kept.

    The storage's close reads both tasks: the launched read is done, so no
    verb draws on what the router disposes, and the storage's own
    background task is still running, left to the storage's own close.
    """
    storage = DrainOrderStorage()
    fs = VirtualFileSystem(storage=storage)
    outcome: list[BaseException | Rows[EntryRow]] = []

    def worker() -> None:
        try:
            outcome.append(fs.read("/a.txt"))
        except BaseException as exc:  # the whole point is which exception arrives
            outcome.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    storage.started.wait()
    fs.close()
    thread.join()
    assert storage.record == (True, False)
    assert isinstance(outcome[0], concurrent.futures.CancelledError)
    assert _loop_threads() == []
    assert len(fs._calls) == 0


def test_close_under_load_on_a_real_storage_returns_cleanly() -> None:
    """The pooled shutdown: in-flight calls are cancelled and gathered before the router closes; close raises nothing.

    Without the drain, the router's close disposes the engine's pool while a worker's call still draws on it,
    and the pool's own error escapes from `close()` in most trials.
    """
    for _ in range(5):
        fs = VirtualFileSystem(storage=InMemoryStorage())
        outcomes: list[Rows[EntryRow] | BaseException] = []
        served: list[int] = []
        warm = threading.Event()

        def worker(
            fs: VirtualFileSystem = fs,
            outcomes: list[Rows[EntryRow] | BaseException] = outcomes,
            served: list[int] = served,
            warm: threading.Event = warm,
        ) -> None:
            while True:
                try:
                    result = fs.ls("/")
                except concurrent.futures.CancelledError as exc:
                    outcomes.append(exc)
                    return
                if not result.success:
                    outcomes.append(result)
                    return
                served.append(1)
                if len(served) >= 40:
                    warm.set()

        workers = [threading.Thread(target=worker) for _ in range(4)]
        for thread in workers:
            thread.start()
        warm.wait()
        fs.close()
        for thread in workers:
            thread.join()
        assert len(outcomes) == 4
        for outcome in outcomes:
            if isinstance(outcome, Rows):
                assert [error.kind for error in outcome.errors] == [ErrorKind.backend_unavailable]
            else:
                assert isinstance(outcome, concurrent.futures.CancelledError)
        assert _loop_threads() == []


def test_an_interrupt_in_the_waiting_thread_cancels_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Ctrl-C in the notebook must not leave the verb running on the loop behind the user's back."""
    storage = HangingReadStorage()
    futures: list[concurrent.futures.Future[Any]] = []
    real_wait = sync_module._wait

    def interrupted(future: concurrent.futures.Future[Any]) -> Any:
        if not futures:
            futures.append(future)
            raise KeyboardInterrupt
        return real_wait(future)

    monkeypatch.setattr(sync_module, "_wait", interrupted)
    with VirtualFileSystem(storage=storage) as fs:
        with pytest.raises(KeyboardInterrupt):
            fs.read("/a.txt")
        assert futures[0].cancelled()
        assert fs.ls("/").success is True


def test_a_call_cancelled_before_its_loop_ran_it_leaves_no_coroutine_unawaited(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: the verb's coroutine built before its task starts, so a cancel ahead of the first step strands it."""
    held, release = threading.Event(), threading.Event()
    futures: list[concurrent.futures.Future[Any]] = []

    def hold() -> None:
        held.set()
        release.wait(timeout=10)

    def interrupted(future: concurrent.futures.Future[Any]) -> Any:
        futures.append(future)
        raise KeyboardInterrupt

    with VirtualFileSystem(storage=InMemoryStorage()) as fs, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fs._loop.call_soon_threadsafe(hold)
        try:
            assert held.wait(timeout=10)
            with monkeypatch.context() as patch:
                patch.setattr(sync_module, "_wait", interrupted)
                with pytest.raises(KeyboardInterrupt):
                    fs.read("/a.txt")
        finally:
            release.set()
        # The loop runs callbacks in order, so this answer comes after the cancelled task's one step.
        assert fs.ls("/").success is True
        gc.collect()
    assert futures[0].cancelled()
    assert [str(w.message) for w in caught if "never awaited" in str(w.message)] == []


def test_one_thread_per_facade_not_per_call() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        [thread] = _loop_threads()
        for _ in range(100):
            assert fs.ls("/").success is True
        assert _loop_threads() == [thread]
    assert _loop_threads() == []


def test_the_facade_holds_no_call_it_has_answered() -> None:
    """Guards: a finished call kept in the facade's set, by a discard removed or run after the awaited return alone."""
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        for _ in range(100):
            assert fs.ls("/").success is True
        assert len(fs._calls) == 0
        with pytest.raises(ValueError, match="No mount"):
            fs.remove_mount("/nope")
        assert len(fs._calls) == 0


def test_the_management_twins_drive_the_mount_tree() -> None:
    """Each management method reaches the router through the hop and answers or raises as the router does."""
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        child = InMemoryStorage(name="child")
        fs.add_mount(child, "/m")
        assert [info.path for info in fs.mounts()] == ["/", "/m"]
        assert fs.locate("/m/x.md")[:5] == ("/m/x.md", "/m", "child", "InMemoryStorage", "/x.md")
        split = fs.locate_edge("/a/x.md", "/m/y.md")
        assert split.same_storage is False
        assert (split.source.mount, split.target.mount) == ("/", "/m")
        assert fs.install_extensions("/m").success is True
        with pytest.raises(ValueError, match="No mount"):
            fs.install_extensions("/nope")
        fs.update_mount("/m", permissions="read")
        assert fs.write(path="/m/x.md", content="x").errors[0].kind is ErrorKind.read_only
        mount = fs.remove_mount("/m")
        assert mount.storage is child
        assert [info.path for info in fs.mounts()] == ["/"]
        fs.add_mount(child, "/m")
        assert [info.path for info in fs.mounts()] == ["/", "/m"]
        fs.remove_mount("/m")
        assert [info.path for info in fs.mounts()] == ["/"]
        with pytest.raises(ValueError, match="No mount"):
            fs.remove_mount("/m")


def _kernel_argument(face: str) -> AsyncVirtualFileSystem | VirtualFileSystem:
    return AsyncVirtualFileSystem() if face == "async" else VirtualFileSystem()


@pytest.mark.parametrize("face", ["async", "sync"])
@pytest.mark.parametrize("intake", ["init", "add_mount"])
def test_the_facade_refuses_a_kernel_at_every_intake(intake: str, face: str) -> None:
    """Kills: the kernel branch deleted from require_storage, or VirtualFileSystem no longer a kernel."""
    argument = _kernel_argument(face)
    root = BindableStorage()
    try:
        if intake == "init":
            with pytest.raises(TypeError, match="is a kernel, not a storage"):
                VirtualFileSystem(storage=argument)  # ty: ignore[invalid-argument-type]
            return
        with VirtualFileSystem(storage=root) as fs:
            root.calls.clear()
            with pytest.raises(TypeError, match="is a kernel, not a storage"):
                fs.add_mount(argument, "/n")  # ty: ignore[invalid-argument-type]
            assert [info.path for info in fs.mounts()] == ["/"]
            assert root.calls == []
    finally:
        if isinstance(argument, VirtualFileSystem):
            argument.close()


@pytest.mark.parametrize("face", ["async", "sync"])
def test_a_refused_kernel_starts_no_loop_thread(face: str) -> None:
    argument = _kernel_argument(face)
    try:
        before = len(_loop_threads())
        with pytest.raises(TypeError, match="is a kernel, not a storage"):
            VirtualFileSystem(storage=argument)  # ty: ignore[invalid-argument-type]
        assert len(_loop_threads()) == before
    finally:
        if isinstance(argument, VirtualFileSystem):
            argument.close()


def test_both_faces_are_kernels_with_no_dict_and_no_export() -> None:
    """Kills: VirtualFileSystem no longer inheriting Kernel, or the marker's empty slots removed."""
    assert issubclass(AsyncVirtualFileSystem, Kernel)
    assert issubclass(VirtualFileSystem, Kernel)
    with VirtualFileSystem() as fs:
        assert not hasattr(fs, "__dict__")
    assert "Kernel" not in vfs.__all__


# ---------------------------------------------------------------------------
# Wrapping and the engines
# ---------------------------------------------------------------------------


def test_wrap_serves_a_router_touched_on_another_loop(tmp_path: FsPath) -> None:
    """The SQLite case ruling D27 allows: touched by one loop, then served and closed by the facade's."""
    router = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/wrapped.sqlite"))

    async def touch() -> Rows[Change]:
        return await router.write(path="/a.txt", content="x")

    assert asyncio.run(touch()).success is True
    fs = VirtualFileSystem.wrap(router)
    assert fs.read("/a.txt").one().content == "x"
    fs.close()
    assert fs.closed is True
    assert _loop_threads() == []
    assert router.mounts() == ()


@pytest.mark.postgres
def test_the_facade_owns_its_asyncpg_loop_beside_the_main_threads_own() -> None:
    """asyncpg binds an engine to the loop that first touches it; the facade's loop is that loop."""
    with server_schema("VFS_TEST_POSTGRES_URL") as (url, schema):
        storage = DatabaseStorage(url=url, schema=schema, embedder=HashEmbeddingProvider())
        with VirtualFileSystem(storage=storage) as fs:
            assert fs.write(path="/a.txt", content="x").success is True

            async def sibling_read() -> str | None:
                rival = DatabaseStorage(url=url, schema=schema, embedder=HashEmbeddingProvider())
                try:
                    return (await rival.read(path=Path("/a.txt"))).one().content
                finally:
                    await rival.close()

            assert asyncio.run(sibling_read()) == "x"
            assert fs.read("/a.txt").one().content == "x"


@pytest.mark.slow
def test_a_ten_thousand_entry_write_costs_what_the_async_path_costs(tmp_path: FsPath) -> None:
    """The hop adds a thread switch per call and no statement; both lists include first touch."""
    entries = [Entry(path=Path(f"/d{i % 100}/f{i}.txt"), content=f"row {i}") for i in range(10_000)]
    sync_storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/sync.sqlite")
    async_storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/async.sqlite")
    counts = {"sync": 0, "async": 0}
    for side, storage in (("sync", sync_storage), ("async", async_storage)):

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(
            conn: Any, cursor: Any, statement: Any, parameters: Any, context: Any, executemany: Any, side: str = side
        ) -> None:
            # The write's own statements: how far its statistics pass got before close differs by facade.
            if not is_statistics_statement(statement):
                counts[side] += 1

    # Disable call logging so the kernel store's writer startup on the same SQLite file cannot race first_touch.
    with VirtualFileSystem(storage=sync_storage, log=False) as fs:
        assert fs.write(entries=entries, parents=True).success is True

    async def through_the_router() -> Rows[Change]:
        router = AsyncVirtualFileSystem(storage=async_storage, log=False)
        try:
            return await router.write(entries=entries, parents=True)
        finally:
            await router.close()

    assert asyncio.run(through_the_router()).success is True
    assert counts["sync"] == counts["async"]
    assert counts["sync"] > 0


# ---------------------------------------------------------------------------
# The sync session
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", sorted(ALL_OPS))
def test_a_sync_session_verb_is_the_facade_call_with_the_authority_filled_in(op: Op) -> None:
    direct_storage, session_storage = RecorderStorage(), RecorderStorage()
    with (
        VirtualFileSystem(storage=direct_storage) as direct,
        VirtualFileSystem(storage=session_storage) as routed,
    ):
        expected = getattr(direct, op)(**CALLS[op], authority=ALICE)
        s = routed.session("c", authority=ALICE)
        assert isinstance(s, Session)
        assert s.authority == ALICE and s.id == "c"
        result = getattr(s, op)(**CALLS[op])
    assert result == expected
    assert seen(session_storage) == seen(direct_storage)
    assert all(authority == ALICE for _op, authority in seen(session_storage))


def test_the_synchronous_handle_rewinds_with_files_and_previews() -> None:
    system = Authority.system()
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        assert fs.write(path="/a.md", content="first\n", authority=system).success
        handle = fs.session("thread-7", principal="ann")
        handle.start_turn("t1")
        assert handle.write(path="/a.md", content="second\n").success

        preview = handle.rewind(before_turn="t1", files=True, preview=True)
        assert preview.files is not None and (preview.turns, preview.edges) == (0, 0)
        assert [(str(row.path), row.status) for row in preview.files.rows] == [("/a.md", "updated")]
        assert fs.read(path="/a.md", authority=system).rows[0].content == "second\n"

        answer = handle.rewind(before_turn="t1", files=True)
        assert answer.files is not None and answer.turns == 1
        assert fs.read(path="/a.md", authority=system).rows[0].content == "first\n"
        with pytest.raises(ValidationError, match="pass both"):
            handle.rewind(before_turn="t1", preview=True)


@pytest.mark.parametrize("op", sorted(ALL_OPS))
def test_a_sync_handle_on_a_closed_facade_answers_as_the_facade(op: Op) -> None:
    """One closed fact, the facade's: a handle has none of its own."""
    storage = RecorderStorage()
    fs = VirtualFileSystem(storage=storage)
    s = fs.session("c", authority=ALICE)
    fs.close()
    result = getattr(s, op)(**CALLS[op])
    assert type(result) is ANSWERS[op]
    assert result.success is False
    assert result == getattr(fs, op)(**CALLS[op], authority=ALICE)
    assert storage.calls == []


def test_a_change_through_the_synchronous_handle_is_recorded(tmp_path: FsPath) -> None:
    """Breaks if the sync face sends a handle's change around the kernel's filing."""
    place = tmp_path / "mount.sqlite"
    with VirtualFileSystem(storage=SQLiteStorage(path=str(place))) as fs:
        s = fs.session("c", authority=ALICE)
        s.start_turn("msg_1")
        assert s.write(path="/tmp/alice/c/a.md", content="x").success
    connection = sqlite3.connect(place)
    try:
        filed = connection.execute("SELECT turn_number, what, path FROM vfs_session_changes").fetchall()
    finally:
        connection.close()
    assert filed == [(1, "made", "/tmp/alice/c/a.md")]


def test_a_sync_session_holds_a_change_to_what_it_read_unless_the_guard_is_off() -> None:
    """Breaks if the sync face drops ``write_guard``, or sends a handle's change around the guard."""
    system = Authority.system()
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        held, unheld = fs.session("c", authority=ALICE), fs.session("c", authority=ALICE, write_guard=False)
        assert (held.write_guard, unheld.write_guard) == (True, False)
        with pytest.raises(AttributeError):
            held.write_guard = False  # ty: ignore[invalid-assignment]
        with pytest.raises(TypeError, match=r"^write_guard is True or False$"):
            fs.session("c", authority=ALICE, write_guard=1)  # ty: ignore[invalid-argument-type]
        assert fs.write(path="/f.txt", content="first", authority=system).success is True
        assert held.read("/f.txt").success is True
        assert fs.write(path="/f.txt", content="theirs", authority=system).success is True

        refused = held.write(path="/f.txt", content="mine")

        assert [(error.kind, str(error.path)) for error in refused.errors] == [(ErrorKind.changed, "/f.txt")]
        assert fs.read("/f.txt", authority=system).rows[0].content == "theirs"
        assert unheld.write(path="/f.txt", content="mine").success is True
        assert held.cli("cat /f.txt").stdout == "mine"
        assert fs.write(path="/f.txt", content="theirs", authority=system).success is True
        assert [error.kind for error in held.cli("echo mine > /f.txt").errors] == [ErrorKind.changed]


def test_the_sync_faces_forward_a_request_key() -> None:
    """Breaks if a sync twin, or the sync session, drops ``request_key`` on its way to the router."""
    storage = RecorderStorage(replay=True)
    with VirtualFileSystem(storage=storage) as fs:
        s = fs.session(authority=ALICE)
        for face in (fs, s):
            extra: dict[str, Any] = {"authority": ALICE} if face is fs else {}
            for key in ("K-1", None):
                storage.calls.clear()
                assert face.write(path="/f.txt", content="x", request_key=key, **extra).success is True
                assert face.move("/a", "/c", request_key=key, **extra).success is True
                keys = [kwargs.get("request_key") for _op, kwargs in storage.calls]
                assert keys == [key, key], (face, key)
                assert all("request_key" in kwargs for _op, kwargs in storage.calls) is (key is not None)


def _spy_on_router(monkeypatch: pytest.MonkeyPatch, name: str, answer: object) -> list[dict[str, object]]:
    """Stand in for *name* on the router and a session's guard: keep each call by argument name, return *answer*."""
    signature = inspect.signature(getattr(AsyncVirtualFileSystem, name))
    calls: list[dict[str, object]] = []

    async def kept(*args: object, **kwargs: object) -> object:
        calls.append(signature.bind(*args, **kwargs).arguments)
        return answer

    monkeypatch.setattr(AsyncVirtualFileSystem, name, kept)
    if hasattr(SessionGuard, name):
        monkeypatch.setattr(SessionGuard, name, kept)
    return calls


def _dropped(face: object, op: str, calls: list[dict[str, object]], answer: object, **fixed: object) -> list[str]:
    """What one call of *face*'s *op* lost: a parameter's own value, one of *fixed*, or the answer on its way back."""
    given = {name: object() for name in inspect.signature(getattr(face, op)).parameters}
    returned = getattr(face, op)(**given)
    [handed] = calls
    given |= fixed
    lost = [f"{op}({name})" for name, value in given.items() if handed.get(name) is not value]
    if isinstance(answer, AsyncSession):
        answered = isinstance(returned, Session) and returned.id == answer.id
    else:
        answered = returned is answer
    return lost if answered else [*lost, f"{op} -> its answer"]


def test_the_facade_hands_the_router_every_argument_of_every_method(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a keyword a facade method accepts and drops, renames or swaps, which reads as the default given."""
    lost: list[str] = []
    with VirtualFileSystem(storage=RecorderStorage()) as fs:
        handle = fs.session("c", authority=ALICE)._session
        with monkeypatch.context() as patch:
            for op in sorted((ALL_OPS | FRONT_METHODS | MANAGEMENT_METHODS) - {"close"}):
                answer = handle if op == "session" else object()
                lost += _dropped(fs, op, _spy_on_router(patch, op, answer), answer)
    assert lost == []


def test_a_sync_session_hands_the_router_every_argument_and_its_own_authority(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a keyword dropped by the sync handle or by the async one it calls, and a call sent as somebody else.

    Each verb is read where the async handle hands it on: at the guard that holds a change to what the
    session was shown, or at the router. No verb of a handle takes an authority, so the handle's must be sent.
    """
    inner = {"cli": "_session_cli", "exec": "_session_exec"}
    lost: list[str] = []
    with VirtualFileSystem(storage=RecorderStorage()) as fs:
        session = fs.session("c", authority=ALICE)
        with monkeypatch.context() as patch:
            for op in sorted(ALL_OPS | FRONT_METHODS):
                answer = object()
                calls = _spy_on_router(patch, inner.get(op, op), answer)
                lost += _dropped(session, op, calls, answer, authority=session.authority)
    assert lost == []


def test_the_sync_face_and_a_session_search_the_paths_handed_on() -> None:
    # Mutant: a face that drops ext on its way to the router.
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        for path in ("/a.md", "/b.txt"):
            assert fs.write(path=path, content="a lantern").success is True
        found = fs.glob("/*").paths
        assert found == ("/a.md", "/b.txt", "/bin")
        assert fs.search("lantern", paths=found, ext=("md",)).paths == ("/a.md",)
        s = fs.session(authority=ALICE)
        assert s.search("lantern", paths=found, ext=("md",)).paths == ("/a.md",)


# ---------------------------------------------------------------------------
# The tree around the facade
# ---------------------------------------------------------------------------


def test_the_management_allowlist_is_owned_by_ops() -> None:
    expected = {
        "add_mount",
        "remove_mount",
        "update_mount",
        "install_extensions",
        "close",
        "locate",
        "locate_edge",
        "open_mounts",
        "session",
        "sessions",
        "remove_session",
        "add_mcp",
        "remove_mcp",
        "remove_tool",
    }
    assert frozenset(expected) == MANAGEMENT_METHODS
    assert frozenset({"cli"}) == FRONT_METHODS
    assert "MANAGEMENT_METHODS = " not in (REPO / "tests" / "test_ops.py").read_text()


def test_the_facade_is_the_only_thread_hop_in_the_package() -> None:
    hops = sorted(
        str(path.relative_to(REPO))
        for path in (REPO / "src" / "vfs").rglob("*.py")
        if "run_coroutine_threadsafe" in path.read_text()
    )
    threads = sorted(
        str(path.relative_to(REPO))
        for path in (REPO / "src" / "vfs").rglob("*.py")
        if "threading.Thread(" in path.read_text()
    )
    assert hops == ["src/vfs/sync.py"]
    assert threads == ["src/vfs/grammar.py", "src/vfs/offload.py", "src/vfs/programs/image.py", "src/vfs/sync.py"]


def test_the_reference_page_is_in_the_nav() -> None:
    assert (REPO / "docs" / "reference" / "sync.md").exists()
    nav = (REPO / "mkdocs.yml").read_text()
    assert "- Kernel API (async): reference/api.md" in nav
    assert "- Synchronous face: reference/sync.md" in nav
    assert "- AsyncSession: reference/session.md" in nav


# ---------------------------------------------------------------------------
# The two faces named
# ---------------------------------------------------------------------------

OLD_NAMES = ("SyncVirtualFileSystem", "SyncSession")
TEXT = {".py", ".pyi", ".md", ".yml"}
HEADINGS = {
    "api.md": "# `AsyncVirtualFileSystem`: the kernel's API",
    "sync.md": "# `VirtualFileSystem` and `Session`: the synchronous face",
    "session.md": "# `AsyncSession`",
}


def _first_heading_and_paragraph(page: FsPath) -> tuple[str, str]:
    chunks = [chunk.strip() for chunk in page.read_text().split("\n\n") if chunk.strip()]
    index = next(i for i, chunk in enumerate(chunks) if chunk.startswith("# "))
    return chunks[index], chunks[index + 1]


def test_the_four_names_are_exported_and_the_old_ones_are_gone() -> None:
    assert {"VirtualFileSystem", "AsyncVirtualFileSystem", "Session", "AsyncSession"} <= set(vfs.__all__)
    assert vfs.VirtualFileSystem is VirtualFileSystem and vfs.Session is Session
    assert vfs.AsyncVirtualFileSystem is AsyncVirtualFileSystem and vfs.AsyncSession is AsyncSession
    roots = (REPO / "src" / "vfs", REPO / "docs", REPO / "context" / "standards")
    files = [REPO / "README.md", *(path for root in roots for path in root.rglob("*") if path.suffix in TEXT)]
    stale = sorted(str(path.relative_to(REPO)) for path in files if any(old in path.read_text() for old in OLD_NAMES))
    assert stale == []


def test_the_plain_name_is_the_synchronous_face() -> None:
    assert not inspect.iscoroutinefunction(VirtualFileSystem.read)
    assert inspect.iscoroutinefunction(AsyncVirtualFileSystem.read)
    assert sync_module.VirtualFileSystem is vfs.VirtualFileSystem
    assert vfs.base.AsyncVirtualFileSystem is vfs.AsyncVirtualFileSystem
    package = REPO / "src" / "vfs"
    assert (package / "base.py").exists() and (package / "sync.py").exists()
    assert not (package / "kernel.py").exists() and not (package / "facade.py").exists()


async def test_a_sync_verb_on_a_foreign_running_loop_warns_once_and_serves() -> None:
    """The test's own loop is the foreign one; the notice names the caller's file, then falls silent.

    Three fresh facades, whose first calls are a verb, the making of a session
    and a management method, so each hop is pinned as the first to warn.
    """
    with VirtualFileSystem(storage=InMemoryStorage()) as fs, warnings.catch_warnings(record=True) as first:
        warnings.simplefilter("always")
        written = fs.write(path="/a.txt", content="x")
        assert written.success is True
        with warnings.catch_warnings(record=True) as rest:
            warnings.simplefilter("always")
            assert fs.read("/a.txt").success is True
            assert fs.session(authority=ALICE).read("/a.txt").success is True
            fs.locate("/a.txt")
    assert [w.category for w in first] == [RuntimeWarning]
    assert "VirtualFileSystem.write" in str(first[0].message) and "AsyncVirtualFileSystem" in str(first[0].message)
    assert first[0].filename == __file__
    assert rest == []
    with VirtualFileSystem(storage=InMemoryStorage()) as other, warnings.catch_warnings(record=True) as again:
        warnings.simplefilter("always")
        assert other.session(authority=ALICE).ls("/").success is True
    assert [w.category for w in again] == [RuntimeWarning]
    assert "VirtualFileSystem.session" in str(again[0].message)
    assert again[0].filename == __file__
    with VirtualFileSystem(storage=InMemoryStorage()) as third, warnings.catch_warnings(record=True) as managed:
        warnings.simplefilter("always")
        third.locate("/")
    assert [w.category for w in managed] == [RuntimeWarning]
    assert "VirtualFileSystem.locate" in str(managed[0].message)
    assert managed[0].filename == __file__


def test_no_warning_without_a_running_loop() -> None:
    def hundred_reads(fs: VirtualFileSystem) -> list[warnings.WarningMessage]:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for _ in range(100):
                assert fs.read("/a.txt").success is True
        return caught

    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        assert fs.write(path="/a.txt", content="x").success is True
        assert hundred_reads(fs) == []
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(hundred_reads, fs).result() == []


def test_the_own_loop_refusal_comes_before_the_warning() -> None:
    """A callback on the facade's own loop is refused as today and never reaches the notice."""
    stage = CallbackStage()
    with VirtualFileSystem(rerankers=(stage,)) as fs, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        stage.fs = fs
        fs.add_mount(_mount([_row("/l1", 0.2, "lease")]), "/low")
        fs.add_mount(_mount([_row("/h1", 0.9, "lease")]), "/high")
        assert fs.search("lease").success is True
    refusal = stage.seen[0]
    assert isinstance(refusal, Rows) and refusal.errors[0].kind is ErrorKind.invalid
    assert caught == []


async def test_close_inside_a_running_loop_emits_no_warning() -> None:
    fs = VirtualFileSystem(storage=InMemoryStorage())
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fs.close()
    assert fs.closed is True
    assert caught == []


def test_the_docs_name_the_two_faces() -> None:
    reference = REPO / "docs" / "reference"
    for name, heading in HEADINGS.items():
        found, paragraph = _first_heading_and_paragraph(reference / name)
        assert found == heading, name
        if name == "api.md":
            assert "AsyncVirtualFileSystem" in paragraph and "VirtualFileSystem" in paragraph
    sync_page = (reference / "sync.md").read_text()
    assert "VirtualFileSystem" in sync_page and "Session" in sync_page
    assert sync_page.count("RuntimeWarning") == 1
    assert "AsyncSession" in (reference / "session.md").read_text()
    readme = (REPO / "README.md").read_text()
    sync_fence = readme.index("VirtualFileSystem(")
    assert "await" not in readme[readme.rfind("```python", 0, sync_fence) : sync_fence]
    assert sync_fence < readme.index("AsyncVirtualFileSystem(")


def test_the_policy_methods_have_plain_twins() -> None:
    @policy
    async def guard(step: Step) -> Decision:
        return Decision.allow()

    with VirtualFileSystem(policies=[guard]) as fs:
        assert fs.policies() == (guard,)
        fs.remove_policy(guard)
        assert fs.policies() == ()
        fs.add_policy(guard)
        assert fs.policies() == (guard,)


def test_a_policy_runs_on_the_facades_loop() -> None:
    seen_threads: list[str] = []

    @policy
    async def record_thread(step: WriteStep) -> Decision:
        seen_threads.append(threading.current_thread().name)
        return Decision.allow()

    with VirtualFileSystem(policies=[record_thread]) as fs:
        ans = fs.write(path="/a.txt", content="hi", authority=Authority.of(Principal("alice")))
        assert ans.success is True
    assert seen_threads == [LOOP_THREAD_NAME]


def test_a_policy_that_calls_the_synchronous_face_is_refused_not_hung() -> None:
    seen_refusal: list[Rows[EntryRow]] = []
    holder: list[VirtualFileSystem] = []

    @policy
    async def calls_sync(step: WriteStep) -> Decision:
        seen_refusal.append(holder[0].read("/a.txt", authority=Authority.system()))
        return Decision.allow()

    with VirtualFileSystem(policies=[calls_sync]) as fs:
        holder.append(fs)
        ans = fs.write(path="/a.txt", content="hi", authority=Authority.of(Principal("alice")))
        assert ans.success is True
    assert len(seen_refusal) == 1
    assert seen_refusal[0].success is False
    assert seen_refusal[0].errors[0].kind is ErrorKind.invalid


def test_the_session_calls_have_twins_that_answer_as_the_kernels_own() -> None:
    """Guards a facade whose ``session``, ``sessions`` or ``remove_session`` is missing or answers another way."""
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        room = fs.session("c", audience=["ann", "bob"], actor="bot")
        assert isinstance(room, Session) and isinstance(room.audience, SessionAudience)
        assert (room.owner_id, room.audience.id, room.audience.members) == (
            room.owner_id,
            room.owner_id,
            ("ann", "bob"),
        )
        assert room.owner_id.startswith("audience:")
        assert room.audience.add_member("cy").added == ("cy",)
        assert room.audience.remove_member("cy").removed == ("cy",)
        assert room.audience.set_members(["ann", "bob", "dee"]).members == ("ann", "bob", "dee")
        assert fs.session("c", audience=["dee", "bob", "ann"], actor="bot").owner_id == room.owner_id
        own = fs.session("c", principal="ann")
        with pytest.raises(ValidationError, match="takes no member"):
            own.audience.add_member("bob")
        page = fs.sessions(authority=Authority.system())
        assert [(row.owner_id, row.id) for row in page.rows] == [(room.owner_id, "c"), ("ann", "c")]
        assert [row.id for row in fs.sessions(subject="dee", limit=1, authority=Authority.system()).rows] == ["c"]
        with pytest.raises(WriteConflictError, match="only the system authority lists sessions"):
            fs.sessions()
        assert fs.remove_session("ann", "c", authority=Authority.system()) is True
        assert fs.remove_session("ann", "c", authority=Authority.system()) is False
    twins: list[tuple[type, type, str]] = [
        (VirtualFileSystem, AsyncVirtualFileSystem, name) for name in ("session", "sessions", "remove_session")
    ]
    twins += [(SessionAudience, AsyncSessionAudience, name) for name in ("add_member", "remove_member", "set_members")]
    for face, kernel, name in twins:
        ours, theirs = inspect.signature(getattr(face, name)), inspect.signature(getattr(kernel, name))
        assert list(ours.parameters) == list(theirs.parameters), name


def test_session_lifetime_is_passed_to_the_kernel() -> None:
    with VirtualFileSystem(storage=InMemoryStorage(), session_lifetime=None) as fs:
        fs.session("c", principal="ann")
        assert fs.sessions(authority=Authority.system()).rows[0].expires_at is None
    with pytest.raises(ValueError, match="session_lifetime must be None or a timedelta greater than zero"):
        VirtualFileSystem(storage=InMemoryStorage(), session_lifetime=timedelta(0))


def test_sync_exec_tools_system_exit_keyboard_interrupt_and_close() -> None:
    """Mutant: diverge sync exec from async, kill loop on SystemExit/KeyboardInterrupt, or hang close()."""
    release = threading.Event()
    entered = threading.Event()

    @tool
    def word_count(text: str) -> int:
        """Count whitespace-delimited words."""
        return len(text.split())

    @tool
    def sync_fail(msg: str) -> str:
        raise ToolError(msg)

    @tool
    def sync_exit() -> str:
        raise SystemExit(2)

    @tool
    async def async_exit() -> str:
        raise SystemExit(2)

    @tool
    def sync_kb() -> str:
        raise KeyboardInterrupt

    @tool
    async def async_kb() -> str:
        raise KeyboardInterrupt

    @tool(deadline=0.05)
    def sync_hang() -> str:
        entered.set()
        release.wait(timeout=5.0)
        return "late"

    sys_auth = Authority.system()
    ann = Authority.of(Principal("ann"))
    fs = VirtualFileSystem(storage=InMemoryStorage())
    for t in (word_count, sync_fail, sync_exit, async_exit, sync_kb, async_kb, sync_hang):
        fs.add_tool(t)
    assert fs.set_posture("/bin", "none", authority=sys_auth).success
    assert fs.grant("/bin/word_count", "ann", "contribute", authority=sys_auth).success

    # Admitted call matches async face.
    ok = fs.exec("/bin/word_count", arguments={"text": "two words"}, authority=ann)
    assert ok.success and ok.exit_code == 0 and ok.stdout == "2\n"

    # Refusal matches async face.
    refused = fs.exec("/bin/sync_fail", arguments={"msg": "x"}, authority=ann)
    assert not refused.success and refused.exit_code == 127

    # ToolError, SystemExit, and KeyboardInterrupt from both sync & async bodies return status 1 and keep loop alive.
    err_run = fs.exec("/bin/sync_fail", arguments={"msg": "no target"}, authority=sys_auth)
    assert err_run.success and err_run.exit_code == 1 and err_run.stderr == "no target\n"
    for name in ("sync_exit", "async_exit", "sync_kb", "async_kb"):
        failed = fs.exec(f"/bin/{name}", authority=sys_auth)
        assert failed.success and failed.exit_code == 1 and failed.stderr == f"{name}: tool failed\n"
        assert fs.ls("/", authority=sys_auth).success

    # Timeout returns 124 while plain body is held, and close() returns without waiting for the held thread.
    timed = fs.exec("/bin/sync_hang", authority=sys_auth)
    assert not timed.success and timed.exit_code == 124
    assert entered.is_set()
    fs.close()
    release.set()


def test_sync_exec_with_plain_and_async_tool_contexts() -> None:
    """Mutant: deadlock or fail when running plain ToolContext or AsyncToolContext tools via VirtualFileSystem."""

    @tool
    def plain_copy(src: str, dest: str, ctx: ToolContext) -> str:
        body = ctx.read(src).one().content or ""
        res = ctx.write(path=dest, content=body.upper())
        return f"plain:{res.success}"

    @tool
    async def async_copy(src: str, dest: str, ctx: AsyncToolContext) -> str:
        body = (await ctx.read(src)).one().content or ""
        res = await ctx.write(path=dest, content=body.lower())
        return f"async:{res.success}"

    sys_auth = Authority.system()
    ann = Authority.of(Principal("ann"))
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        fs.add_tool(plain_copy)
        fs.add_tool(async_copy)
        assert fs.mkdir("/work", authority=sys_auth).success
        assert fs.write(path="/work/in.txt", content="MiXeD", authority=sys_auth).success

        r1 = fs.exec("/bin/plain_copy", ["in.txt", "upper.txt"], cwd="/work", authority=ann)
        assert r1.success and r1.stdout == "plain:True"
        assert fs.read("/work/upper.txt", authority=ann).one().content == "MIXED"

        r2 = fs.exec("/bin/async_copy", ["upper.txt", "lower.txt"], cwd="/work", authority=ann)
        assert r2.success and r2.stdout == "async:True"
        assert fs.read("/work/lower.txt", authority=ann).one().content == "mixed"


def test_the_blocking_add_mcp_takes_credentials_and_caller_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    """The blocking twin hands both keywords on: a plain http endpoint and a lone pool size are each refused."""
    seen: list[dict[str, Any]] = []
    real_add = AsyncVirtualFileSystem.add_mcp

    async def _spy(self: AsyncVirtualFileSystem, *args: Any, **kwargs: Any) -> None:
        seen.append(kwargs)
        await real_add(self, *args, **kwargs)

    monkeypatch.setattr(AsyncVirtualFileSystem, "add_mcp", _spy)
    token = vfs.Credential.bearer("blocking-token")
    fs = vfs.VirtualFileSystem()
    try:
        with pytest.raises(ValueError, match="https"):
            fs.add_mcp("maps", "http://maps.example/mcp", credentials=token)
        with pytest.raises(ValueError, match="store alone"):
            fs.add_mcp("maps", "https://maps.example/mcp", caller_connections=4)
    finally:
        fs.close()
    assert [kwargs["credentials"] for kwargs in seen] == [token, None]
    assert [kwargs["caller_connections"] for kwargs in seen] == [None, 4]
