"""Call log: every verb, shell line, and mount change leaves one row written behind."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select

from tests.support.kernel_store import START, SteppedClock, statements_of
from vfs import (
    AsyncVirtualFileSystem,
    Entry,
    InMemoryStorage,
    SQLiteStorage,
    VirtualFileSystem,
    call_ids,
    call_log,
    policy,
)
from vfs.authority import MAX_SUBJECTS, Authority, Principal, effective_caller, owner_key
from vfs.call_ids import (
    SessionLabel,
    call_scope,
    client_scope,
    current_call,
    current_call_id,
    current_session,
    session_scope,
    ulid_at,
)
from vfs.call_log import CALL_PATHS, LOG_PATHS, LOG_PATHS_CHARS, MOUNT_METHODS, OP_PATHS, PathShape
from vfs.deadline import Stopwatch
from vfs.decisions import Decision
from vfs.models import Edge, EntryRow
from vfs.ops import ALL_OPS, FRONT_METHODS, TwoPathOperation
from vfs.params import PARAMS
from vfs.results import ErrorKind, Rows, Run, classified, refused
from vfs.steps import Step
from vfs.storage.backends.database import seams

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

    from vfs.kernel_store import KernelStore, Transaction

ALICE = Authority.of(Principal("alice@example.com"))
BOB = Authority.of(Principal("bob@example.com"))
SYSTEM = Authority.system()


class _FakeMonotonic:
    """Deterministic fake clock patched onto ``vfs.deadline.monotonic``."""

    def __init__(self, start: float = 100.0, step: float = 0.0025) -> None:
        self._now = start
        self._step = step

    def __call__(self) -> float:
        value = self._now
        self._now += self._step
        return value


async def _fetch_calls(store: KernelStore) -> list[dict[str, Any]]:
    """Drain pending behind rows and return every ``vfs_calls`` row ordered by ``call_id``."""
    await store.drain()
    calls = store.tables.calls

    async def read(transaction: Transaction) -> list[dict[str, Any]]:
        result = await transaction.execute(select(calls).order_by(calls.c.call_id))
        return [dict(row) for row in result.mappings().all()]

    return await store.query(read)


async def _fetch_subjects(store: KernelStore) -> list[dict[str, Any]]:
    """Drain pending behind rows and return every ``vfs_call_subjects`` row ordered by key."""
    await store.drain()
    subjects = store.tables.call_subjects

    async def read(transaction: Transaction) -> list[dict[str, Any]]:
        result = await transaction.execute(select(subjects).order_by(subjects.c.call_id, subjects.c.principal_id))
        return [dict(row) for row in result.mappings().all()]

    return await store.query(read)


def _sqlite_fs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    name: str = "calls.db",
    default_authority: Authority | None = None,
    policies: Iterable[Any] = (),
) -> tuple[AsyncVirtualFileSystem, SteppedClock, _FakeMonotonic]:
    """Build a SQLite-backed kernel with deterministic store and elapsed-time clocks."""
    clock = SteppedClock(START)
    watch = _FakeMonotonic()
    monkeypatch.setattr("vfs.deadline.monotonic", watch)
    storage = SQLiteStorage(path=str(tmp_path / name))
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=default_authority, policies=policies)
    fs._kernel_store.clock = clock
    return fs, clock, watch


class _RaisingStorage:
    """Minimal storage whose ``read`` raises and whose ``stat`` blocks until cancelled."""

    name = "raising"
    description = "Test storage raising or waiting"

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        raise RuntimeError("boom from storage")

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        self.entered.set()
        await self.release.wait()
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=())

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=())


class _ExecCallingOtherFS:
    """Storage whose ``exec`` invokes a verb on a second file system."""

    name = "exec-other"
    description = "Test exec storage calling a second filesystem"

    def __init__(self, other: AsyncVirtualFileSystem) -> None:
        self._other = other

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree", "exec"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("read", classified(ErrorKind.not_found))

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=())

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=())

    async def exec(self, **_kwargs: Any) -> Run:
        await self._other.read("/other.txt", authority=ALICE)
        return Run(ops=("exec",), stdout="ok\n", exit_code=0)


class _BadKindStorage:
    """Minimal storage returning an oversized vendor error kind to verify truncation."""

    name = "bad-kind"
    description = "Returns a vendor error kind longer than 64 chars"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        long_kind = "x.vendor." + "k" * 90
        return Rows[EntryRow](
            ops=("read",), errors=[classified(ErrorKind.not_found).model_copy(update={"kind": long_kind})]
        )

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=())

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=())


# ---------------------------------------------------------------------------
# Spec-mandated tests
# ---------------------------------------------------------------------------


async def test_every_op_leaves_exactly_one_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every op in ALL_OPS, cli, and the three mount methods leaves one row; non-calls leave none."""
    fs, clock, _ = _sqlite_fs(tmp_path, monkeypatch)
    sub = InMemoryStorage(name="sub")

    async def step_call(coro: Any) -> Any:
        clock.step(1)
        return await coro

    # Seed initial state and exercise every logged method at least once.
    await step_call(fs.mkdir("/dir", authority=SYSTEM))
    await step_call(fs.write(path="/dir/a.txt", content="hello world", authority=SYSTEM))
    await step_call(fs.write(path="/dir/b.txt", content="second", authority=SYSTEM))
    await step_call(fs.edit(path="/dir/a.txt", old="world", new="vfs", authority=SYSTEM))
    await step_call(fs.read("/dir/a.txt", authority=SYSTEM))
    await step_call(fs.stat("/dir/a.txt", authority=SYSTEM))
    await step_call(fs.versions("/dir/a.txt", authority=SYSTEM))
    await step_call(fs.ls("/dir", authority=SYSTEM))
    await step_call(fs.tree("/dir", authority=SYSTEM))
    await step_call(fs.glob("*.txt", paths=["/dir"], authority=SYSTEM))
    await step_call(fs.grep("vfs", paths=["/dir"], allow_scan=True, authority=SYSTEM))
    await step_call(fs.search("vfs", paths=["/dir"], authority=SYSTEM))
    await step_call(fs.mkedge(source="/dir/a.txt", target="/dir/b.txt", edge_type="rel", authority=SYSTEM))
    await step_call(fs.traverse("outbound", path="/dir/a.txt", authority=SYSTEM))
    await step_call(fs.rmedge(source="/dir/a.txt", target="/dir/b.txt", edge_type="rel", authority=SYSTEM))
    await step_call(fs.copy(src="/dir/a.txt", dest="/dir/c.txt", authority=SYSTEM))
    await step_call(fs.move(src="/dir/c.txt", dest="/dir/d.txt", authority=SYSTEM))
    await step_call(fs.chmod("/dir/d.txt", executable=True, authority=SYSTEM))
    await step_call(fs.accept_body("/dir/d.txt", authority=SYSTEM))
    await step_call(fs.delete("/dir/d.txt", authority=SYSTEM))
    await step_call(fs.restore("/dir/d.txt", authority=SYSTEM))
    await step_call(fs.delete("/dir/d.txt", authority=SYSTEM))
    await step_call(fs.destroy("/.vfs/trash/dir/d.txt", authority=SYSTEM))
    await step_call(fs.exec("/dir/a.txt", authority=SYSTEM))
    await step_call(fs.grant("/dir", "alice@example.com", "read", authority=SYSTEM))
    await step_call(fs.grants("/dir", authority=SYSTEM))
    await step_call(fs.revoke("/dir", "alice@example.com", authority=SYSTEM))
    await step_call(fs.set_posture("/dir", "read_write", authority=SYSTEM))
    await step_call(fs.add_member("group:eng", "alice@example.com", authority=SYSTEM))
    await step_call(fs.remove_member("group:eng", "alice@example.com", authority=SYSTEM))
    await step_call(fs.cli("true", authority=ALICE))
    await step_call(fs.add_mount(sub, authority=SYSTEM))
    await step_call(fs.update_mount("/sub", no_overlay=True, authority=SYSTEM))
    await step_call(fs.remove_mount("/sub", authority=SYSTEM))

    rows_before_non_calls = await _fetch_calls(fs._kernel_store)

    # Non-calls must leave zero rows of their own.
    await fs.install_extensions("/", authority=SYSTEM)
    await fs.locate("/dir/a.txt", exists=True, authority=SYSTEM)
    await fs.locate_edge("/dir/a.txt", "/dir/b.txt", exists=True, authority=SYSTEM)
    await fs.open_mounts()
    rows_after_non_calls = await _fetch_calls(fs._kernel_store)

    await sub.close()
    await fs.close()

    seen_verbs = {row["verb"] for row in rows_before_non_calls}
    expected_verbs = set(ALL_OPS) | set(FRONT_METHODS) | set(MOUNT_METHODS)
    assert seen_verbs == expected_verbs
    assert len(rows_after_non_calls) == len(rows_before_non_calls)

    # Verify default paths were captured for cli, add_member, remove_member, and add_mount storage.name fallback.
    by_verb = {row["verb"]: row for row in rows_before_non_calls}
    assert (by_verb["cli"]["path"], by_verb["cli"]["path_count"]) == ("/", 1)
    assert (by_verb["add_member"]["path"], by_verb["add_member"]["path_count"]) == ("/", 1)
    assert (by_verb["remove_member"]["path"], by_verb["remove_member"]["path_count"]) == ("/", 1)
    assert (by_verb["add_mount"]["path"], by_verb["add_mount"]["path_count"], by_verb["add_mount"]["status"]) == (
        "/sub",
        1,
        "ok",
    )
    assert (by_verb["remove_mount"]["status"], by_verb["update_mount"]["status"]) == ("ok", "ok")
    # Default path on destroy() with no arguments.
    fs2, _, _ = _sqlite_fs(tmp_path, monkeypatch, name="destroy-default.db")
    assert (await fs2.destroy(authority=SYSTEM)).success
    drows = await _fetch_calls(fs2._kernel_store)
    await fs2.close()
    assert (drows[0]["verb"], drows[0]["path"], drows[0]["path_count"]) == ("destroy", "/.vfs/trash", 1)


async def test_a_read_is_a_row_and_a_refused_call_is_a_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Reads, paged listings, gate refusals, bad-authority refusals, and rights refusals each leave one row."""
    fs, clock, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    clock.step(5)

    assert (await fs.read("/a.txt", authority=SYSTEM)).success
    clock.step(1)
    assert (await fs.ls("/", limit=1, authority=SYSTEM)).success
    clock.step(1)
    bad_path = await fs.read("/bad\x00path", authority=ALICE)
    assert not bad_path.success
    clock.step(1)
    bad_auth = await fs.read("/a.txt", authority="not-an-authority")  # ty: ignore[invalid-argument-type]
    assert not bad_auth.success
    clock.step(1)
    denied = await fs.write(path="/a.txt", content="nope", authority=ALICE)
    assert not denied.success

    rows = await _fetch_calls(fs._kernel_store)
    await fs.close()

    tail = rows[-5:]
    assert [
        (r["verb"], r["status"], r["error_kind"], r["mounts"], r["mount"], r["path"], r["path_count"]) for r in tail
    ] == [
        ("read", "ok", None, 1, "/", "/a.txt", 1),
        ("ls", "ok", None, 1, "/", "/", 1),
        ("read", "error", "vfs.invalid", 0, None, None, 1),
        ("read", "error", "vfs.invalid", 0, None, "/a.txt", 1),
        ("write", "error", "vfs.permission_denied", 1, "/", "/a.txt", 1),
    ]
    assert all(r["elapsed_ns"] == 2_500_000 for r in tail)
    assert all(r["clipped"] is False for r in tail)
    assert [r["arguments"] for r in tail] == [
        None,
        '{"limit":1}',
        None,
        None,
        '{"content":{"chars":4}}',
    ]
    assert tail[0]["error_message"] is None
    assert tail[1]["error_message"] is None
    assert isinstance(tail[2]["error_message"], str) and tail[2]["error_message"].startswith("Invalid")
    assert isinstance(tail[3]["error_message"], str) and tail[3]["error_message"].startswith("Invalid")
    assert tail[4]["error_message"] == "Permission denied"
    for col in (
        "turn_id",
        "job_id",
        "line",
        "stdout",
        "stderr",
        "stdout_chars",
        "stderr_chars",
        "version",
        "vid",
    ):
        assert all(r[col] is None for r in tail), col


async def test_no_statement_is_sent_for_the_row_before_the_call_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A verb call puts its row behind and sends zero kernel-store statements before returning."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    sent = statements_of(fs._kernel_store)
    gate = asyncio.Event()

    async def hold_flush() -> None:
        await gate.wait()

    with seams.installed("kernel-store:before-flush", hold_flush):
        assert (await fs.write(path="/a.txt", content="hi", authority=SYSTEM)).success
        assert (await fs.read("/a.txt", authority=SYSTEM)).success
        before_flush = len(sent)
        gate.set()
        rows = await _fetch_calls(fs._kernel_store)

    await fs.close()
    assert before_flush == 0
    assert len(sent) > 0
    assert [r["verb"] for r in rows] == ["write", "read"]


async def test_a_verb_inside_a_line_names_the_lines_row_as_its_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Inner verbs of cli and remove_mount carry parent_call_id of their enclosing call."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="from line\n", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    run = await fs.cli("cat /a.txt", authority=ALICE)
    assert run.success and run.stdout == "from line\n"
    rows = await _fetch_calls(fs._kernel_store)

    cli_rows = [r for r in rows if r["verb"] == "cli"]
    assert len(cli_rows) == 1
    cli_row = cli_rows[0]
    assert (cli_row["parent_call_id"], cli_row["mounts"], cli_row["mount"], cli_row["exit_code"]) == (None, 0, None, 0)
    children = [r for r in rows if r["parent_call_id"] == cli_row["call_id"]]
    assert children
    assert any(
        r["verb"] == "read" and r["path"] == "/a.txt" and r["mounts"] == 1 and r["mount"] == "/" for r in children
    )

    # remove_mount's internal delete also carries remove_mount's call_id as parent_call_id and actor='system'.
    sub = InMemoryStorage(name="sub")
    await fs.add_mount(sub, "/sub", authority=SYSTEM)
    await fs.remove_mount("/sub", authority=ALICE)
    all_rows = await _fetch_calls(fs._kernel_store)
    await sub.close()
    await fs.close()

    rm_row = next(r for r in all_rows if r["verb"] == "remove_mount")
    del_rows = [r for r in all_rows if r["verb"] == "delete" and r["parent_call_id"] == rm_row["call_id"]]
    assert len(del_rows) == 1
    assert (del_rows[0]["actor"], del_rows[0]["path"]) == ("system", "/sub")


async def test_a_call_through_another_file_system_has_no_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A call entered on a second kernel while a first kernel's call is active takes no parent_call_id."""
    other, _, _ = _sqlite_fs(tmp_path, monkeypatch, name="other.db")
    assert (await other.write(path="/other.txt", content="there", authority=SYSTEM)).success
    await other._kernel_store.drain()

    first = AsyncVirtualFileSystem(storage=_ExecCallingOtherFS(other))
    s = await first.session("ses-first", authority=ALICE)
    run = await s.exec("/tool")
    assert run.success and run.stdout == "ok\n"

    first_rows = await _fetch_calls(first._kernel_store)
    other_rows = await _fetch_calls(other._kernel_store)
    await first.close()
    await other.close()

    assert len(first_rows) == 1 and first_rows[0]["verb"] == "exec" and first_rows[0]["session_id"] == "ses-first"
    read_row = next(r for r in other_rows if r["verb"] == "read")
    assert (read_row["parent_call_id"], read_row["session_id"]) == (None, None)


async def test_the_row_names_the_actor_and_each_subject_is_a_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Actor, kind, provenance, owner_key, source_identity, and subject rows (up to 64) are recorded without scopes."""
    svc_actor = Principal("agent-7", kind="service", scopes=frozenset({"secret:scope"}))
    members = frozenset(
        Principal(f"user-{i:02d}@example.com", scopes=frozenset({"vfs:read"})) for i in range(MAX_SUBJECTS)
    )
    delegated = Authority.on_behalf_of(members, actor=svc_actor, source_identity="idp|agent-7")
    fs, clock, _ = _sqlite_fs(tmp_path, monkeypatch, default_authority=ALICE)

    caplog.set_level(logging.DEBUG, logger="vfs.authority")
    assert (await fs.write(path="/a.txt", content="ok", authority=delegated)).success
    clock.step(2)
    caplog.clear()
    # Calling with authority=None uses default_authority without the call log emitting a second DEBUG record.
    assert (await fs.read("/a.txt")).success
    debug_records = [rec for rec in caplog.records if rec.levelno == logging.DEBUG and rec.name == "vfs.authority"]

    calls = await _fetch_calls(fs._kernel_store)
    subjects = await _fetch_subjects(fs._kernel_store)
    await fs.close()

    assert len(debug_records) == 1
    first = calls[0]
    assert (first["actor"], first["actor_kind"], first["provenance"], first["owner_key"], first["source_identity"]) == (
        "agent-7",
        "service",
        "constructed",
        owner_key(delegated),
        "idp|agent-7",
    )
    first_subjects = [s for s in subjects if s["call_id"] == first["call_id"]]
    assert len(first_subjects) == MAX_SUBJECTS
    assert [s["principal_id"] for s in first_subjects] == sorted(p.sub for p in members)
    assert all(s["started_at"] == first["started_at"] for s in first_subjects)
    # Scopes are never stored in any column of either row set.
    assert "secret:scope" not in str(first) and "vfs:read" not in str(first_subjects)


async def test_the_system_actor_writes_no_subject_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A call as Authority.system() records actor='system' and writes zero rows to vfs_call_subjects."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/sys.txt", content="s", authority=SYSTEM)).success
    calls = await _fetch_calls(fs._kernel_store)
    subjects = await _fetch_subjects(fs._kernel_store)
    await fs.close()

    assert len(calls) == 1
    row = calls[0]
    assert (row["actor"], row["actor_kind"], row["provenance"], row["owner_key"]) == (
        "system",
        "system",
        "system",
        owner_key(SYSTEM),
    )
    assert subjects == []


@pytest.mark.slow
async def test_the_first_sixteen_paths_of_a_batch_are_kept_and_all_are_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 10,000-entry batch keeps at most 16 normalized paths (<= 2,048 JSON chars) and counts all 10,000."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    entries = [Entry(path=f"/b/{i:05d}.txt", content="x") for i in range(10_000)]
    res = await fs.write(entries=entries, parents=True, authority=SYSTEM)
    assert res.success and len(res) == 10_000

    # Long paths exceeding LOG_PATHS_CHARS trim trailing elements to stay <= 2,048 JSON characters.
    long_paths = [f"/{'a' * 200}/{i:02d}.txt" for i in range(LOG_PATHS)]
    await fs.stat(paths=long_paths, authority=SYSTEM)

    # Unnormalizable paths in a batch are counted and omitted from stored JSON; empty-after-trim yields None.
    await fs.stat(paths=["/bad\x00one", "/ok.txt", "/bad\x00two"], authority=SYSTEM)
    await fs.stat(paths=[], authority=SYSTEM)
    await fs.stat(paths=["/ok.txt"], authority=SYSTEM)

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    batch_row = calls[0]
    assert (batch_row["path"], batch_row["target"], batch_row["path_count"]) == (None, None, 10_000)
    kept = json.loads(batch_row["paths"])
    assert kept == [f"/b/{i:05d}.txt" for i in range(LOG_PATHS)]
    assert len(batch_row["paths"]) <= LOG_PATHS_CHARS

    trimmed = calls[1]
    assert trimmed["path_count"] == LOG_PATHS
    assert trimmed["paths"] is not None and len(trimmed["paths"]) <= LOG_PATHS_CHARS
    assert len(json.loads(trimmed["paths"])) < LOG_PATHS

    unnorm = calls[2]
    assert unnorm["path_count"] == 3
    assert json.loads(unnorm["paths"]) == ["/ok.txt"]
    assert (calls[3]["path"], calls[3]["path_count"], calls[3]["paths"]) == (None, 0, None)
    assert (calls[4]["path"], calls[4]["path_count"], calls[4]["paths"]) == ("/ok.txt", 1, None)


async def test_an_iterator_given_as_a_batch_still_reaches_the_verb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passthrough batch iterators reach the verb unconsumed while being counted; path_seq generators stay rejected."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)

    gen = (Entry(path=f"/g{i}.txt", content=f"v{i}") for i in range(3))
    wrote = await fs.write(entries=gen, authority=SYSTEM)
    assert wrote.success and len(wrote) == 3

    # Empty, 1-element, and >LOG_PATHS generators; list-pair move iterator extracts src path.
    assert (await fs.write(entries=(e for e in ()), authority=SYSTEM)).success
    one_gen = (Entry(path="/solo.txt", content="one") for _ in range(1))
    assert (await fs.write(entries=one_gen, authority=SYSTEM)).success
    many_gen = (Entry(path=f"/m{i:02d}.txt", content="m") for i in range(LOG_PATHS + 2))
    assert (await fs.write(entries=many_gen, authority=SYSTEM)).success
    move_gen = ([f"/g{i}.txt", f"/m{i}.txt"] for i in range(2))
    assert (await fs.move(moves=move_gen, authority=SYSTEM)).success  # ty: ignore[invalid-argument-type]

    # Raising generator after yielding one item propagates unchanged and logs status='raised'.
    def exploding() -> Iterator[Entry]:
        yield Entry(path="/boom0.txt", content="ok")
        raise RuntimeError("iterator exploded")

    with pytest.raises(RuntimeError, match="iterator exploded"):
        await fs.write(entries=exploding(), authority=SYSTEM)

    # Generator on path_seq (grep.paths) is NOT coerced and remains refused as invalid.
    bad_grep = await fs.grep("x", paths=(p for p in ()), authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not bad_grep.success and bad_grep.errors[0].kind == ErrorKind.invalid

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert (calls[0]["path_count"], json.loads(calls[0]["paths"])) == (3, ["/g0.txt", "/g1.txt", "/g2.txt"])
    assert (calls[1]["path"], calls[1]["path_count"], calls[1]["paths"]) == (None, 0, None)
    assert (calls[2]["path"], calls[2]["path_count"], calls[2]["paths"]) == ("/solo.txt", 1, None)
    assert calls[3]["path_count"] == LOG_PATHS + 2 and len(json.loads(calls[3]["paths"])) == LOG_PATHS
    assert (calls[4]["verb"], calls[4]["path_count"], json.loads(calls[4]["paths"])) == (
        "move",
        2,
        ["/g0.txt", "/g1.txt"],
    )
    assert (calls[5]["status"], calls[5]["path_count"], calls[5]["path"]) == ("raised", 1, "/boom0.txt")
    assert (calls[6]["verb"], calls[6]["status"], calls[6]["error_kind"]) == ("grep", "error", "vfs.invalid")


async def test_a_policys_refusal_is_an_error_of_the_policy_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A policy refusal records status='error' and error_kind='vfs.permission_denied.policy'."""

    @policy(name="no-secrets")
    async def block_secrets(step: Step) -> Decision:
        return Decision.deny("blocked by policy")

    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch, policies=[block_secrets])
    assert (await fs.write(path="/secret.txt", content="x", authority=SYSTEM)).success
    refused_read = await fs.read("/secret.txt", authority=ALICE)
    assert not refused_read.success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    row = calls[-1]
    assert (row["verb"], row["status"], row["error_kind"]) == ("read", "error", "vfs.permission_denied.policy")


async def test_a_line_that_exits_one_is_ok_with_exit_code_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A cli line that runs and exits 1 logs status='ok', exit_code=1; a syntax failure logs status='error'."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    ran = await fs.cli("false", authority=ALICE)
    assert ran.success and ran.exit_code == 1
    bad = await fs.cli("if then", authority=ALICE)
    assert not bad.success and bad.exit_code == 2

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert (calls[0]["verb"], calls[0]["status"], calls[0]["exit_code"], calls[0]["error_kind"]) == (
        "cli",
        "ok",
        1,
        None,
    )
    assert (calls[0]["rows"], calls[0]["rows_changed"]) == (None, None)
    assert (calls[1]["verb"], calls[1]["status"], calls[1]["exit_code"], calls[1]["error_kind"]) == (
        "cli",
        "error",
        2,
        "vfs.invalid.syntax",
    )


async def test_a_raise_and_a_cancellation_pass_through_and_are_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exceptions and cancellations propagate unchanged and leave status='raised' and status='cancelled' rows."""
    monkeypatch.setattr("vfs.deadline.monotonic", _FakeMonotonic())
    storage = _RaisingStorage()
    fs = AsyncVirtualFileSystem(storage=storage)

    with pytest.raises(RuntimeError, match="boom from storage"):
        await fs.read("/a.txt", authority=ALICE)

    task = asyncio.create_task(fs.stat("/a.txt", authority=ALICE))
    await storage.entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert [
        (r["verb"], r["status"], r["error_kind"], r["exit_code"], r["rows"], r["rows_changed"], r["mounts"])
        for r in calls
    ] == [
        ("read", "raised", None, None, None, None, 1),
        ("stat", "cancelled", None, None, None, None, 1),
    ]


async def test_rows_changed_counts_what_changed_and_is_null_for_a_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rows_changed counts created/updated/deleted/destroyed rows and is null for READ_OPS and rowless answers."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="same", authority=SYSTEM)).success
    # Batch writing 1 unchanged + 2 created => rows=3, rows_changed=2.
    batch = await fs.write(
        entries=[
            Entry(path="/a.txt", content="same"),
            Entry(path="/b.txt", content="new1"),
            Entry(path="/c.txt", content="new2"),
        ],
        authority=SYSTEM,
    )
    assert batch.success
    assert (await fs.read(paths=["/a.txt", "/b.txt"], authority=SYSTEM)).success
    assert (await fs.delete(paths=["/b.txt", "/c.txt"], authority=SYSTEM)).success
    assert (await fs.grants("/", authority=SYSTEM)).success
    assert (await fs.traverse("outbound", path="/a.txt", authority=SYSTEM)).success
    # Partial refusal across two mounts: one succeeds, one fails (read-only) => status='error', rows < path_count.
    ro = InMemoryStorage(name="ro")
    await fs.add_mount(ro, "/ro", permissions="read", authority=SYSTEM)
    partial = await fs.read(paths=["/a.txt", "/ro/missing.txt"], authority=SYSTEM)
    assert not partial.success

    calls = await _fetch_calls(fs._kernel_store)
    await ro.close()
    await fs.close()

    by_idx = calls
    assert (by_idx[0]["rows"], by_idx[0]["rows_changed"]) == (1, 1)
    assert (by_idx[1]["rows"], by_idx[1]["rows_changed"]) == (3, 2)
    assert (by_idx[2]["verb"], by_idx[2]["rows"], by_idx[2]["rows_changed"]) == ("read", 2, None)
    assert (by_idx[3]["verb"], by_idx[3]["rows"], by_idx[3]["rows_changed"]) == ("delete", 2, 2)
    assert (by_idx[4]["verb"], by_idx[4]["rows"], by_idx[4]["rows_changed"]) == ("grants", None, None)
    assert (by_idx[5]["verb"], by_idx[5]["rows"], by_idx[5]["rows_changed"]) == ("traverse", None, None)
    last = by_idx[-1]
    assert (last["verb"], last["status"], last["rows"], last["path_count"], last["mounts"], last["mount"]) == (
        "read",
        "error",
        1,
        2,
        2,
        None,
    )


async def test_a_call_through_a_session_names_the_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AsyncSession (direct verbs and inner cli verbs) and sync Session stamp session_id; direct calls leave it null."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="hi\n", authority=ALICE)).success
    ses = await fs.session("conv-42", authority=ALICE)
    assert (await ses.read("/a.txt")).success
    assert (await ses.cli("cat /a.txt")).success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert calls[0]["session_id"] is None
    assert calls[1]["verb"] == "read" and calls[1]["session_id"] == "conv-42"
    cli_row = next(r for r in calls if r["verb"] == "cli")
    inner_read = next(r for r in calls if r["parent_call_id"] == cli_row["call_id"] and r["verb"] == "read")
    assert (cli_row["session_id"], inner_read["session_id"]) == ("conv-42", "conv-42")


def _labels(rows: Iterable[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """What each call row names of its session: the verb, then the four columns of its label."""
    names = ("verb", "session_owner_id", "session_id", "turn_id", "turn_number")
    return [tuple(row[name] for name in names) for row in rows]


async def test_a_call_in_a_turn_names_its_sessions_owner_its_session_its_turn_and_its_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    ses = await fs.session("conv-42", authority=ALICE)
    await ses.start_turn("msg_1")
    turn = await ses.start_turn("msg_2")
    assert (await ses.write(path="/a.txt", content="hi\n")).success
    assert (await ses.read("/a.txt")).success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert turn.number == 2
    owner = "alice@example.com"
    assert _labels(calls) == [("write", owner, "conv-42", "msg_2", 2), ("read", owner, "conv-42", "msg_2", 2)]


async def test_a_call_outside_any_turn_has_no_turn_id_and_number_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a handle that looks the session's latest turn up: one that started none files under no turn."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    in_a_turn = await fs.session("conv-42", authority=ALICE)
    await in_a_turn.start_turn("msg_1")
    outside = await fs.session("conv-42", authority=ALICE)
    assert (await outside.stat("/")).success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert _labels(calls) == [("stat", "alice@example.com", "conv-42", None, 0)]


async def test_a_call_through_no_session_has_none_of_the_four(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    ses = await fs.session("conv-42", authority=ALICE)
    await ses.start_turn("msg_1")
    assert (await fs.stat("/", authority=ALICE)).success
    assert (await fs.cli("true", authority=ALICE)).success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert _labels(calls) == [("stat", None, None, None, None), ("cli", None, None, None, None)]


async def test_a_verb_inside_a_line_carries_its_lines_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a verb a line runs that reads the handle's turn when it runs, and not when its line began."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="hi\n", authority=ALICE)).success
    ses = await fs.session("conv-42", authority=ALICE)
    await ses.start_turn("msg_1")
    assert (await ses.cli("cat /a.txt")).success
    await ses.start_turn("msg_2")
    assert (await ses.cli("cat /a.txt")).success

    calls = (await _fetch_calls(fs._kernel_store))[1:]
    await fs.close()

    owner = "alice@example.com"
    lines = [row for row in calls if row["verb"] == "cli"]
    assert _labels(lines) == [("cli", owner, "conv-42", "msg_1", 1), ("cli", owner, "conv-42", "msg_2", 2)]
    for line in lines:
        inner = [row for row in calls if row["parent_call_id"] == line["call_id"]]
        assert inner and {label[1:] for label in _labels(inner)} == {_labels([line])[0][1:]}


async def test_two_sessions_of_one_id_under_two_owners_are_told_apart_in_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The leak test of the label: one id said by two owners is two sessions, and a row names which."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    hers, his = await fs.session("conv-42", authority=ALICE), await fs.session("conv-42", authority=BOB)
    await hers.start_turn("msg_1")
    await his.start_turn("msg_1")
    assert (await hers.stat("/")).success
    assert (await his.stat("/")).success

    store = fs._kernel_store
    calls, table = await _fetch_calls(store), store.tables.calls
    of_hers = select(table.c.call_id).where(
        table.c.session_owner_id == "alice@example.com", table.c.session_id == "conv-42", table.c.turn_id == "msg_1"
    )
    found = [row.call_id for row in await store.query(lambda transaction: transaction.execute(of_hers))]
    await fs.close()

    assert _labels(calls) == [
        ("stat", "alice@example.com", "conv-42", "msg_1", 1),
        ("stat", "bob@example.com", "conv-42", "msg_1", 1),
    ]
    assert found == [calls[0]["call_id"]]


async def test_start_turn_and_turns_leave_no_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    ses = await fs.session("conv-42", authority=ALICE)
    await ses.start_turn("msg_1")
    assert len((await ses.turns()).rows) == 1

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert calls == []


def test_a_sync_session_names_the_session(tmp_path: Path) -> None:
    """Sync Session forwards through AsyncSession and stamps session_id on the underlying kernel's call log."""
    sync_db = tmp_path / "sync-ses.db"
    with VirtualFileSystem(storage=SQLiteStorage(path=str(sync_db))) as vfs_sync:
        s_sync = vfs_sync.session("sync-ses-7", authority=ALICE)
        assert s_sync.write(path="/s.txt", content="ok").success
        assert s_sync.read("/s.txt").success

    async def inspect() -> list[dict[str, Any]]:
        inspect_fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(sync_db)))
        try:
            return await _fetch_calls(inspect_fs._kernel_store)
        finally:
            await inspect_fs.close()

    sync_calls = asyncio.run(inspect())
    assert [(r["verb"], r["session_id"]) for r in sync_calls] == [("write", "sync-ses-7"), ("read", "sync-ses-7")]


async def test_a_keyed_call_names_its_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A valid request_key is recorded on keyed ops; an invalid request_key is left null."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    assert (await fs.write(path="/a.txt", content="v1", request_key="req/42", authority=ALICE)).success
    bad = await fs.write(path="/b.txt", content="v2", request_key="has space", authority=ALICE)
    assert not bad.success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert (calls[0]["request_key"], calls[1]["request_key"]) == ("req/42", None)


async def test_a_failure_while_building_the_row_changes_no_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """An internal error while building or putting the log row logs one warning, counts a drop, and keeps answers."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch)
    caplog.set_level(logging.WARNING, logger="vfs.call_log")

    def broken_put(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("buffer fault")

    monkeypatch.setattr(fs._kernel_store, "put_behind", broken_put)
    first = await fs.write(path="/a.txt", content="kept", authority=SYSTEM)
    second = await fs.read("/a.txt", authority=SYSTEM)
    assert first.success and second.success and second.one().content == "kept"
    assert fs._kernel_store.dropped == 2
    warnings = [rec for rec in caplog.records if rec.levelno == logging.WARNING and rec.name == "vfs.call_log"]
    assert len(warnings) == 1
    await fs.close()


def test_every_name_in_the_path_table_is_a_path_parameter_of_its_op() -> None:
    """Every parameter name in OP_PATHS belongs to PARAMS[op] with a path-shaped kind."""
    path_kinds = frozenset({"path", "path_seq", "pairs", "entries", "edges"})
    for op, shape in OP_PATHS.items():
        by_name = {spec.name: spec for spec in PARAMS[op]}
        for field_name in (shape.one, shape.target, shape.batch):
            if field_name is None:
                continue
            assert field_name in by_name, (op, field_name)
            spec = by_name[field_name]
            assert spec.kind in path_kinds or (spec.kind == "str_seq" and spec.name == "paths"), (op, spec)


def test_every_op_is_in_the_path_table() -> None:
    """OP_PATHS covers every op of ALL_OPS, and CALL_PATHS covers cli and the three mount methods."""
    assert set(OP_PATHS) == ALL_OPS
    assert set(CALL_PATHS) == ALL_OPS | FRONT_METHODS | MOUNT_METHODS


# ---------------------------------------------------------------------------
# Edge cases and branch coverage
# ---------------------------------------------------------------------------


async def test_call_log_edge_cases_and_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Covers Stopwatch, ulid_at ordering/carry, cross-kernel session isolation, bind TypeError, and kind clipping."""
    watch_clock = _FakeMonotonic(start=10.0, step=0.004)
    monkeypatch.setattr("vfs.deadline.monotonic", watch_clock)
    sw = Stopwatch.start()
    assert sw.elapsed_ns() == 4_000_000

    # Same-millisecond ULIDs rise strictly in order; past instants are not clamped upward; naive instants normalize UTC.
    t_same = START
    ids = [ulid_at(t_same) for _ in range(5)]
    assert ids == sorted(ids) and len(set(ids)) == 5
    past = START - timedelta(days=30)
    assert ulid_at(past) < ids[0]
    naive_id = ulid_at(START.replace(tzinfo=None))
    assert len(naive_id) == 26

    # Verify effective_caller covers explicit, default, and anonymous without logging.
    assert effective_caller(ALICE, BOB) is ALICE
    assert effective_caller(None, BOB) is BOB
    assert effective_caller(None, None).is_anonymous

    # Cross-kernel session isolation and global session_scope.
    k1, k2 = object(), object()
    one, any_kernel = SessionLabel("ann", "s-k1", "msg_4", 4), SessionLabel("ann", "s-any", None, 0)
    with session_scope(one, kernel=k1):
        assert current_session(k1) is one
        assert current_session(k2) is None
        assert current_session() is one
    with session_scope(any_kernel):
        assert current_session(k2) is any_kernel
    assert current_session(k1) is None
    assert current_call() is None and current_call_id() is None

    # Bad TypeError signature binding, unnamed add_mount fallback, oversized error_kind, and target-only move.
    fs = AsyncVirtualFileSystem(storage=_BadKindStorage())
    over = await fs.read("/a.txt", authority=ALICE)
    assert not over.success
    with pytest.raises(TypeError):
        await fs.read(no_such_kwarg=1)  # ty: ignore[unknown-argument]
    unnamed = InMemoryStorage(name="")
    with pytest.raises(ValueError, match="named storage"):
        await fs.add_mount(unnamed, authority=SYSTEM)
    await unnamed.close()
    await fs.move(dest="/only-dest.txt", authority=ALICE)
    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert calls[0]["error_kind"] is not None and len(calls[0]["error_kind"]) == 64
    assert (calls[1]["verb"], calls[1]["status"], calls[1]["path_count"]) == ("read", "raised", 0)
    assert (calls[2]["verb"], calls[2]["status"], calls[2]["path"], calls[2]["path_count"]) == (
        "add_mount",
        "raised",
        None,
        0,
    )
    assert (calls[3]["verb"], calls[3]["path"], calls[3]["target"], calls[3]["path_count"]) == (
        "move",
        None,
        "/only-dest.txt",
        1,
    )


async def test_policy_admit_probes_record_mount(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With a host policy registered, replay hits and rights proofs in _admit still note the mount."""

    @policy(name="allow-all")
    async def allow_all(step: Step) -> Decision:
        return Decision.allow()

    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch, policies=[allow_all])
    assert (await fs.write(path="/a.txt", content="v1", request_key="k1", authority=ALICE)).success
    # Second call with same key settles in _admit's replay_lookup without calling _call_storage.
    replay = await fs.write(path="/a.txt", content="v1", request_key="k1", authority=ALICE)
    assert replay.success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    # Rights proof in _admit refuses Bob (non-owner) before _call_storage.
    denied = await fs.write(path="/a.txt", content="v2", authority=BOB)
    assert not denied.success

    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    assert (calls[1]["mounts"], calls[1]["mount"]) == (1, "/")
    assert (calls[3]["mounts"], calls[3]["mount"], calls[3]["status"]) == (1, "/", "error")


@pytest.mark.parametrize("verdict", ["allow", "deny"])
async def test_cross_mount_copy_under_host_policy_counts_both_mounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verdict: str
) -> None:
    """Cross-mount copy under a host policy notes the destination mount during cross_copy_refusal."""

    @policy(name="cross-check")
    async def check_cross(step: Step) -> Decision:
        return Decision.allow() if verdict == "allow" else Decision.deny("blocked")

    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch, name=f"cross-{verdict}.db", policies=[check_cross])
    other = InMemoryStorage(name="other")
    try:
        assert (await fs.write(path="/src.txt", content="hello", authority=SYSTEM)).success
        await fs.add_mount(other, "/other", posture="read", authority=SYSTEM)
        refused_copy = await fs.copy(src="/src.txt", dest="/other/dst.txt", authority=ALICE)
        assert not refused_copy.success
        calls = await _fetch_calls(fs._kernel_store)
    finally:
        await other.close()
        await fs.close()

    copy_row = calls[-1]
    assert (copy_row["verb"], copy_row["status"], copy_row["mounts"], copy_row["mount"]) == (
        "copy",
        "error",
        2,
        None,
    )


async def test_a_failing_store_clock_falls_back_without_failing_the_verb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A custom KernelStore.clock that raises falls back to UTC wall time with one deduplicated warning."""
    fs, _, _ = _sqlite_fs(tmp_path, monkeypatch, name="bad-clock.db")
    await fs._kernel_store.ensure_ready()

    def broken_clock() -> Any:
        raise RuntimeError("clock fault")

    fs._kernel_store.clock = broken_clock
    caplog.set_level(logging.WARNING, logger="vfs.call_log")
    first = await fs.ls("/", authority=SYSTEM)
    second = await fs.ls("/", authority=SYSTEM)
    assert first.success and second.success
    calls = await _fetch_calls(fs._kernel_store)
    await fs.close()

    warnings = [rec for rec in caplog.records if rec.levelno == logging.WARNING and rec.name == "vfs.call_log"]
    assert len(warnings) == 1
    assert len(calls) == 2 and all(r["verb"] == "ls" and r["status"] == "ok" for r in calls)


def test_call_log_handles_empty_json_paths_and_unlawful_client_defensively(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Defensive guards on LOG_PATHS_CHARS overflow, unlawful client contextvar, and MonotonicUlid carry."""
    # Simulate an 80-bit random overflow carry and independent stream monotonicity on MonotonicUlid.
    gen = call_ids.MonotonicUlid()
    other = call_ids.MonotonicUlid()
    t = START
    ms = call_ids._epoch_ms(t)
    first_id = gen.at(t)
    other.at(t + timedelta(days=1))
    second_id = gen.at(t)
    assert first_id < second_id

    gen._last_ms = ms
    gen._last_rand = (1 << 80) - 1
    carried = gen.at(t)
    assert gen._last_ms == ms + 1
    assert len(carried) == 26

    # Verify _encode_paths returns None for empty input and when every kept entry exceeds the character cap.
    assert call_log._encode_paths([]) is None
    assert call_log._summarize_paths("stat", {"paths": []}) == (None, None, 0, None)
    monkeypatch.setattr(call_log, "LOG_PATHS_CHARS", 4)
    assert call_log._encode_paths(["/longer-than-four"]) is None

    # Verify unlawful client in client_scope is discarded by CallLog.
    with client_scope("bad\nclient"):
        assert call_log._validated_client() is None
    with client_scope("ok-client/1.0"):
        assert call_log._validated_client() == "ok-client/1.0"

    # Verify _element_path handles Edge and unknown objects.
    edge = Edge(source="/s.txt", target="/t.txt", edge_type="rel")
    assert call_log._element_path(edge) == "/s.txt"
    assert call_log._element_path(TwoPathOperation("/a", "/b")) == "/a"
    assert call_log._element_path(object()) is None

    # Verify PathShape defaults and _logs_calls guard on missing method name.
    assert PathShape().one is None
    with pytest.raises(AttributeError):
        call_log.logs_calls(type("Empty", (), {}))

    # Verify call_scope sets and resets current_call.
    dummy = call_ids.Call(call_id=ulid_at(START), parent_call_id=None, kernel=object())
    with call_scope(dummy) as active:
        assert active is dummy and current_call() is dummy and current_call_id() == dummy.call_id
    assert current_call() is None
