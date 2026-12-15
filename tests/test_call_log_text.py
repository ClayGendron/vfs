"""Call-log arguments, lines, stream outputs, error messages, versions, shedding, and log_text toggle."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import select, text

from tests.support.kernel_store import BOTH_ENGINES, IN_A_FILE, START, Gate, SteppedClock
from tests.support.server_schemas import server_storage
from vfs import (
    AsyncVirtualFileSystem,
    InMemoryStorage,
    PostgresStorage,
    RecordPlace,
    SQLiteStorage,
    VirtualFileSystem,
    call_log,
    policy,
)
from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.call_ids import ulid_at
from vfs.decisions import Decision
from vfs.kernel_store import FLUSH_ROWS, KernelStore
from vfs.kernel_store.calls import SUBJECTS_FIELD
from vfs.models import Change, Entry, EntryRow
from vfs.ops import ALL_OPS, ByteRange
from vfs.permissions import read_only
from vfs.result_errors import ENGINE_ERROR_KEY, ErrorKind, ResultError, classified
from vfs.results import Rows, Run, refused
from vfs.steps import ParamKind, Step
from vfs.storage.backends.database import seams
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from vfs.kernel_store import Transaction

ALICE = Authority.of(Principal("alice@example.com"))
SYSTEM = Authority.system()
_SERVER_URLS = {"postgres": "VFS_TEST_POSTGRES_URL", "postgres_psycopg": "VFS_TEST_POSTGRES_PSYCOPG_URL"}


class _SteppedStopwatch:
    """Deterministic fake clock for deadline.monotonic during call-log tests."""

    def __init__(self, start: float = 100.0, step: float = 0.001) -> None:
        self.now = start
        self._step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self._step
        return value


@pytest.fixture
async def place(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[RecordPlace]:
    """Provide a SQLite file or live Postgres schema place for call-log text tests."""
    kind = request.param
    if kind == "file":
        found = SQLiteStorage(path=str(tmp_path / "call_log_text.db")).record_place
        assert found is not None
        yield found
        return
    async with server_storage(_SERVER_URLS[kind]) as storage:
        found = storage.record_place
        assert found is not None
        yield found


def _storage_for(place: RecordPlace) -> SQLiteStorage | PostgresStorage:
    if place.schema is None:
        return SQLiteStorage(path=str(place.label))
    return PostgresStorage(url=place.url, schema=place.schema)


def _make_fs(
    place: RecordPlace,
    monkeypatch: pytest.MonkeyPatch,
    *,
    log_text: bool = True,
    policies: tuple[Any, ...] = (),
) -> tuple[AsyncVirtualFileSystem, SteppedClock]:
    monkeypatch.setattr(deadline_module, "monotonic", _SteppedStopwatch())
    fs = AsyncVirtualFileSystem(storage=_storage_for(place), log_text=log_text, policies=policies)
    clock = SteppedClock(START)
    fs._kernel_store.clock = clock
    return fs, clock


async def _fetch_calls(place: RecordPlace) -> list[dict[str, Any]]:
    store = KernelStore(place)
    try:
        calls = store.tables.calls

        async def load(transaction: Transaction) -> list[dict[str, Any]]:
            result = await transaction.execute(select(calls).order_by(calls.c.call_id))
            return [dict(row._mapping) for row in result.all()]

        return await store.query(load)
    finally:
        await store.close()


async def _fetch_losses(place: RecordPlace) -> list[dict[str, Any]]:
    store = KernelStore(place)
    try:
        losses = store.tables.call_losses

        async def load(transaction: Transaction) -> list[dict[str, Any]]:
            result = await transaction.execute(select(losses).order_by(losses.c.writer, losses.c.episode))
            return [dict(row._mapping) for row in result.all()]

        return await store.query(load)
    finally:
        await store.close()


def _synthetic_call(started_at: Any) -> dict[str, object]:
    return {
        "call_id": ulid_at(started_at),
        "parent_call_id": None,
        "started_at": started_at,
        "elapsed_ns": 1_000,
        "verb": "ls",
        "status": "ok",
        "error_kind": None,
        "exit_code": None,
        "rows": 0,
        "rows_changed": None,
        "actor": "system",
        "actor_kind": "system",
        "provenance": "system",
        "owner_key": None,
        "source_identity": None,
        "mount": "/",
        "mounts": 1,
        "path": "/",
        "target": None,
        "path_count": 1,
        "paths": None,
        "session_owner_id": None,
        "session_id": None,
        "turn_id": None,
        "turn_number": None,
        "job_id": None,
        "request_key": None,
        "client": None,
        "arguments": None,
        "line": None,
        "stdout": None,
        "stderr": None,
        "error_message": None,
        "stdout_chars": None,
        "stderr_chars": None,
        "clipped": False,
        "version": None,
        "vid": None,
        SUBJECTS_FIELD: (),
    }


class _ExecDoubleStorage:
    """Minimal storage serving exec and programmable read/write answers for call-log tests."""

    name = "exec-double"
    description = "Programmable exec and error storage double"

    def __init__(
        self,
        *,
        exec_stdout: str = "tool-out\n",
        exec_stderr: str = "tool-err\n",
        exec_exit_code: int = 0,
        read_answer: Rows[EntryRow] | None = None,
        read_raises: BaseException | None = None,
        write_answer: Rows[Change] | None = None,
    ) -> None:
        self.exec_stdout = exec_stdout
        self.exec_stderr = exec_stderr
        self.exec_exit_code = exec_exit_code
        self.read_answer = read_answer
        self.read_raises = read_raises
        self.write_answer = write_answer

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree", "write", "exec"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        if self.read_raises is not None:
            raise self.read_raises
        if self.read_answer is not None:
            return self.read_answer
        return refused("read", classified(ErrorKind.not_found))

    async def write(self, **_kwargs: Any) -> Rows[Change]:
        if self.write_answer is not None:
            return self.write_answer
        return Rows[Change](ops=("write",), rows=())

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=())

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=())

    async def exec(self, **_kwargs: Any) -> Run:
        return Run(
            ops=("exec",),
            stdout=self.exec_stdout,
            stderr=self.exec_stderr,
            exit_code=self.exec_exit_code,
        )


class _CountingMapping(Mapping[str, str]):
    """Sized mapping counting every iteration step over its items."""

    def __init__(self, size: int) -> None:
        self._size = size
        self.steps = 0

    def __len__(self) -> int:
        return self._size

    def __getitem__(self, key: str) -> str:
        return "0" * 20

    def __iter__(self) -> Iterator[str]:
        for idx in range(self._size):
            self.steps += 1
            yield f"/k/{idx:05d}.txt"


class _CountingSequence(Sequence[str]):
    """Sized sequence counting every iteration step."""

    def __init__(self, size: int) -> None:
        self._size = size
        self.steps = 0

    def __len__(self) -> int:
        return self._size

    def __getitem__(self, index: Any) -> Any:
        return f"ext{index}"

    def __iter__(self) -> Iterator[str]:
        for idx in range(self._size):
            self.steps += 1
            yield f"ext{idx}"


class _CountingEdits(Sequence[EditOperation]):
    """Sized edit sequence counting every iteration step."""

    def __init__(self, size: int) -> None:
        self._size = size
        self.steps = 0

    def __len__(self) -> int:
        return self._size

    def __getitem__(self, index: Any) -> Any:
        return EditOperation(old=f"old-secret-{index}", new=f"new-secret-{index}")

    def __iter__(self) -> Iterator[EditOperation]:
        for idx in range(self._size):
            self.steps += 1
            yield EditOperation(old=f"old-secret-{idx}", new=f"new-secret-{idx}")


# ---------------------------------------------------------------------------
# Spec-named tests (all 19)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_writes_content_is_written_as_its_size(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """write content and data are written as character/byte sizes, including empty bodies, alongside options."""
    fs, clock = _make_fs(place, monkeypatch)
    body = "secret-write-body-" * 100
    assert (await fs.write(path="/a.txt", content=body, if_absent=True, authority=SYSTEM)).success
    clock.step(1)
    assert (await fs.write(path="/b.bin", data=b"\x01\x02\x03\x04\x05", authority=SYSTEM)).success
    clock.step(1)
    assert (await fs.write(path="/empty.txt", content="", authority=SYSTEM)).success
    clock.step(1)
    assert (await fs.write(path="/empty.bin", data=b"", authority=SYSTEM)).success
    await fs.close()

    rows = await _fetch_calls(place)
    assert len(rows) == 4
    assert json.loads(rows[0]["arguments"]) == {"content": {"chars": len(body)}, "if_absent": True}
    assert "secret-write-body" not in rows[0]["arguments"]
    assert json.loads(rows[1]["arguments"]) == {"data": {"bytes": 5}}
    assert json.loads(rows[2]["arguments"]) == {"content": {"chars": 0}}
    assert json.loads(rows[3]["arguments"]) == {"data": {"bytes": 0}}
    assert all(r["clipped"] is False for r in rows)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_edits_old_and_new_are_sizes_in_every_operation(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """edit records old/new as character sizes for single edits, multi-item edits, and multi-match refusals."""
    fs, clock = _make_fs(place, monkeypatch)
    marker = "UNIQUE_BODY_MARKER_7002"
    assert (
        await fs.write(
            path="/e.txt",
            content=f"first {marker}\nsecond {marker}\nthird line\n",
            authority=SYSTEM,
        )
    ).success
    clock.step(1)
    assert (await fs.edit(path="/e.txt", old="third line", new="THIRD LINE!", authority=SYSTEM)).success
    clock.step(1)
    edits = [
        EditOperation(old="first", new="FIRST_REPLACED", replace_all=False),
        EditOperation(old="second", new="SECOND", replace_all=True),
    ]
    assert (await fs.edit(path="/e.txt", edits=edits, authority=SYSTEM)).success
    clock.step(1)
    ambiguous = await fs.edit(path="/e.txt", old=marker, new="NEVER_APPLIED", authority=SYSTEM)
    assert not ambiguous.success
    await fs.close()

    rows = await _fetch_calls(place)
    edit_rows = [r for r in rows if r["verb"] == "edit"]
    assert len(edit_rows) == 3
    assert json.loads(edit_rows[0]["arguments"]) == {"old": {"chars": 10}, "new": {"chars": 11}}
    assert json.loads(edit_rows[1]["arguments"]) == {
        "edits": {
            "length": 2,
            "first": [
                {"old": {"chars": 5}, "new": {"chars": 14}, "replace_all": False},
                {"old": {"chars": 6}, "new": {"chars": 6}, "replace_all": True},
            ],
        }
    }
    assert json.loads(edit_rows[2]["arguments"]) == {"old": {"chars": len(marker)}, "new": {"chars": 13}}
    assert edit_rows[2]["error_kind"] == "vfs.invalid"
    assert isinstance(edit_rows[2]["error_message"], str)
    assert "Found 2 matches" in edit_rows[2]["error_message"]
    assert "Match at line" not in edit_rows[2]["error_message"]
    for row in rows:
        for val in row.values():
            assert marker not in str(val)


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_no_row_holds_a_body_for_any_op(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every op called with a marked body string leaves the marker in no column of any row."""
    fs, clock = _make_fs(place, monkeypatch)
    exec_double = _ExecDoubleStorage(exec_stdout="ok\n", exec_stderr="")
    await fs.add_mount(exec_double, "/tools", authority=SYSTEM)
    marker = "NEVER_LEAK_BODY_9911"

    # Seed files for every op to act on.
    assert (await fs.write(path="/f1.txt", content=f"line1 {marker}\nline2 {marker}\n", authority=SYSTEM)).success
    assert (await fs.write(path="/f2.bin", data=f"bin-{marker}".encode(), authority=SYSTEM)).success
    assert (await fs.write(entries=[Entry(path="/f3.txt", content=f"batch-{marker}")], authority=SYSTEM)).success
    assert (await fs.write(path="/f4.txt", content="unique-old\n", authority=SYSTEM)).success
    clock.step(1)

    # Call every routed op in ALL_OPS plus cli, passing the body marker into every body channel.
    await fs.read("/f1.txt", authority=SYSTEM)
    await fs.stat("/f1.txt", authority=SYSTEM)
    await fs.versions("/f1.txt", authority=SYSTEM)
    await fs.ls("/", authority=SYSTEM)
    await fs.tree("/", authority=SYSTEM)
    await fs.glob("*.txt", authority=SYSTEM)
    await fs.grep("unique", authority=SYSTEM)
    await fs.search("unique", authority=SYSTEM)
    await fs.mkdir("/d", authority=SYSTEM)
    await fs.edit(path="/f4.txt", old="unique-old", new=f"new-{marker}", authority=SYSTEM)
    await fs.edit(
        path="/f4.txt",
        edits=[EditOperation(old=f"new-{marker}", new=f"edited-{marker}")],
        authority=SYSTEM,
    )
    # Ambiguous multi-match edit must not leak surrounding file lines via error_message.
    await fs.edit(path="/f1.txt", old=marker, new="x", authority=SYSTEM)
    await fs.chmod(path="/f4.txt", executable=True, authority=SYSTEM)
    await fs.copy(src="/f4.txt", dest="/f4_copy.txt", authority=SYSTEM)
    await fs.move(src="/f4_copy.txt", dest="/f4_moved.txt", authority=SYSTEM)
    await fs.mkedge(source="/f1.txt", target="/f4.txt", edge_type="refs", authority=SYSTEM)
    await fs.traverse("outbound", path="/f1.txt", authority=SYSTEM)
    await fs.rmedge(source="/f1.txt", target="/f4.txt", edge_type="refs", authority=SYSTEM)
    await fs.grant("/f1.txt", "alice@example.com", "read", authority=SYSTEM)
    await fs.grants("/f1.txt", authority=SYSTEM)
    await fs.revoke("/f1.txt", "alice@example.com", authority=SYSTEM)
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.add_member("eng", "alice@example.com", authority=SYSTEM)
    await fs.remove_member("eng", "alice@example.com", authority=SYSTEM)
    await fs.accept_body("/f1.txt", authority=SYSTEM)
    await fs.delete("/f4_moved.txt", authority=SYSTEM)
    await fs.restore("/.vfs/trash/f4_moved.txt", authority=SYSTEM)
    await fs.delete("/f4_moved.txt", authority=SYSTEM)
    await fs.destroy("/.vfs/trash/f4_moved.txt", authority=SYSTEM)
    await fs.exec(
        "/tools/run",
        stdin=f"stdin-{marker}".encode(),
        env={"SECRET_ENV": f"env-{marker}"},
        authority=SYSTEM,
    )
    await fs.cli("true", stdin=f"cli-stdin-{marker}".encode(), authority=SYSTEM)
    await fs.close()

    rows = await _fetch_calls(place)
    recorded_ops = {r["verb"] for r in rows}
    assert recorded_ops >= ALL_OPS
    assert "cli" in recorded_ops
    for row in rows:
        for col, val in row.items():
            assert marker not in str(val), (row["verb"], col, val)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_greps_pattern_and_a_searchs_query_are_kept(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kept text, non-column path args, mount options (including PermissionMap), and de-duplicated paths work."""
    fs, clock = _make_fs(place, monkeypatch)
    assert (await fs.write(path="/notes/a.md", content="hello TODO world\n", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/notes/b.md", content="other note\n", authority=SYSTEM)).success
    clock.step(1)

    await fs.grep("TODO", paths=["/notes"], ext=("md",), case_mode="insensitive", authority=SYSTEM)
    await fs.search("hello world", paths=["/notes"], limit=5, authority=SYSTEM)
    await fs.glob("*.md", paths=["/notes"], after="/notes/a.md", authority=SYSTEM)
    await fs.ls("/notes", after="/notes/a.md", authority=SYSTEM)
    await fs.read("/notes/a.md", range=ByteRange(0, 5), columns=frozenset({"content", "vid"}), authority=SYSTEM)
    await fs.delete("/notes/b.md", authority=SYSTEM)
    await fs.restore("/.vfs/trash/notes/b.md", to="/notes/b_restored.md", authority=SYSTEM)
    await fs.grant("/notes", "alice@example.com", "read", authority=SYSTEM)
    exec_storage = _ExecDoubleStorage()
    await fs.add_mount(exec_storage, "/m_perm", permissions=read_only(write=["/writable"]), authority=SYSTEM)
    await fs.update_mount("/m_perm", permissions="read", deny_ops=("write",), authority=SYSTEM)
    await fs.exec("/m_perm/run", cwd="/work", args=("--flag",), authority=SYSTEM)
    await fs.remove_mount("/m_perm", authority=SYSTEM)
    await fs.close()

    rows = await _fetch_calls(place)
    by_verb: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_verb.setdefault(row["verb"], []).append(row)

    grep_args = json.loads(by_verb["grep"][0]["arguments"])
    assert grep_args == {"pattern": "TODO", "ext": {"length": 1, "first": ["md"]}, "case_mode": "insensitive"}
    assert "paths" not in grep_args
    assert by_verb["grep"][0]["path"] == "/notes"

    search_args = json.loads(by_verb["search"][0]["arguments"])
    assert search_args == {"query": "hello world", "limit": 5}
    assert "paths" not in search_args

    glob_args = json.loads(by_verb["glob"][0]["arguments"])
    assert glob_args == {"pattern": "*.md", "after": "/notes/a.md"}
    assert "paths" not in glob_args

    assert json.loads(by_verb["ls"][0]["arguments"]) == {"after": "/notes/a.md"}
    assert json.loads(by_verb["read"][0]["arguments"]) == {
        "columns": {"length": 2, "first": ["content", "vid"]},
        "range": [0, 5],
    }
    assert json.loads(by_verb["restore"][0]["arguments"]) == {"to": "/notes/b_restored.md"}
    assert json.loads(by_verb["grant"][0]["arguments"]) == {"principal": "alice@example.com", "level": "read"}
    assert json.loads(by_verb["add_mount"][0]["arguments"]) == {
        "storage": "_ExecDoubleStorage",
        "permissions": {"default": "read", "overrides": {"length": 1, "first": [["/writable", "read_write"]]}},
    }
    assert json.loads(by_verb["update_mount"][0]["arguments"]) == {
        "permissions": "read",
        "deny_ops": {"length": 1, "first": ["write"]},
    }
    assert json.loads(by_verb["exec"][0]["arguments"]) == {
        "args": {"length": 1, "first": ["--flag"]},
        "cwd": "/work",
    }
    assert by_verb["remove_mount"][0]["arguments"] is None


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_collection_is_its_length_and_its_first_sixteen(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 10,000-entry if_vids mapping records its exact length and only its first 16 pairs."""
    fs, _ = _make_fs(place, monkeypatch)
    big_vids = {f"/etl/f-{n:05d}.md": f"{n:020x}" for n in range(10_000)}
    # Fails ingress shape rule fast (both entries and path omitted, or wrong content type) without writing 10k rows.
    res = await fs.write(content=123, if_vids=big_vids, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res.success
    await fs.close()

    rows = await _fetch_calls(place)
    assert len(rows) == 1
    parsed = json.loads(rows[0]["arguments"])
    assert parsed["if_vids"]["length"] == 10_000
    assert len(parsed["if_vids"]["first"]) == 16
    assert parsed["if_vids"]["first"][0] == ["/etl/f-00000.md", f"{0:020x}"]
    assert parsed["if_vids"]["first"][15] == ["/etl/f-00015.md", f"{15:020x}"]
    assert len(rows[0]["arguments"]) <= call_log.LOG_TEXT_CHARS


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_a_collection_is_not_walked_past_sixteen(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Collections are never iterated past 16 items and non-sized generators are never iterated at all."""
    fs, _ = _make_fs(place, monkeypatch)
    counting_vids = _CountingMapping(10_000)
    # Invalid content fails param_violation before _check_vids runs, isolating call_log iteration count.
    res1 = await fs.write(content=123, if_vids=counting_vids, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res1.success
    assert counting_vids.steps == 16

    counting_tool_args = _CountingMapping(5_000)
    res2 = await fs.exec("/tools/x", arguments=counting_tool_args, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res2.success
    assert counting_tool_args.steps == 16

    counting_seq = _CountingSequence(5_000)
    res3 = await fs.grep("abc", ext=counting_seq, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res3.success
    assert counting_seq.steps == 16

    gen_steps = 0

    def counting_gen() -> Iterator[str]:
        nonlocal gen_steps
        for idx in range(100):
            gen_steps += 1
            yield f"g{idx}"

    res4 = await fs.grep("abc", ext=counting_gen(), authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res4.success
    assert gen_steps == 0

    # A set larger than 16 is sliced via islice (never sorted whole).
    big_set = frozenset(f"col{idx}" for idx in range(200))
    res5 = await fs.read("/missing.txt", columns=big_set, authority=SYSTEM)
    assert not res5.success

    # exec.env, edit.edits, and PermissionMap.overrides are each capped at 16 without walking past 16.
    counting_env_direct = _CountingMapping(1_000)
    encoded_env, env_clipped = call_log._encode_arguments("exec", {"env": counting_env_direct}, {})
    assert counting_env_direct.steps == 16
    assert encoded_env is not None and env_clipped is False
    assert (json.loads(encoded_env)["env"]["length"], len(json.loads(encoded_env)["env"]["first"])) == (1_000, 16)

    big_env = {f"VAR_{idx:04d}": f"secret-{idx}" for idx in range(1_000)}
    res6 = await fs.exec(123, env=big_env, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res6.success

    counting_edits_direct = _CountingEdits(1_000)
    encoded_edits, edits_clipped = call_log._encode_arguments("edit", {"edits": counting_edits_direct}, {})
    assert counting_edits_direct.steps == 16
    assert encoded_edits is not None and edits_clipped is False
    assert (json.loads(encoded_edits)["edits"]["length"], len(json.loads(encoded_edits)["edits"]["first"])) == (
        1_000,
        16,
    )

    big_edits = [EditOperation(old=f"old-secret-{idx}", new=f"new-secret-{idx}") for idx in range(1_000)]
    res7 = await fs.edit(123, edits=big_edits, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res7.success

    big_pmap = read_only(write=[f"/p/{idx:04d}" for idx in range(500)])
    await fs.add_mount(InMemoryStorage(name="pm500"), "/pm500", permissions=big_pmap, authority=SYSTEM)
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["parent_call_id"] is None]
    assert len(rows) == 8
    assert json.loads(rows[0]["arguments"])["if_vids"]["length"] == 10_000
    assert json.loads(rows[1]["arguments"])["arguments"]["length"] == 5_000
    assert json.loads(rows[2]["arguments"])["ext"]["length"] == 5_000
    assert json.loads(rows[3]["arguments"])["ext"] == {"type": "generator"}
    assert json.loads(rows[4]["arguments"])["columns"]["length"] == 200
    assert len(json.loads(rows[4]["arguments"])["columns"]["first"]) == 16

    env_args = json.loads(rows[5]["arguments"])["env"]
    assert (env_args["length"], len(env_args["first"]), rows[5]["clipped"]) == (1_000, 16, False)
    edits_args = json.loads(rows[6]["arguments"])["edits"]
    assert (edits_args["length"], len(edits_args["first"]), rows[6]["clipped"]) == (1_000, 16, False)
    assert "secret" not in rows[6]["arguments"]
    pmap_overrides = json.loads(rows[7]["arguments"])["permissions"]["overrides"]
    assert (pmap_overrides["length"], len(pmap_overrides["first"]), rows[7]["clipped"]) == (500, 16, False)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_tools_arguments_are_kept_as_given_one_level_deep(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """exec.arguments keeps scalars, expands depth-1 lists/dicts to 16, and collapses depth-2 collections."""
    fs, _ = _make_fs(place, monkeypatch)
    await fs.add_mount(_ExecDoubleStorage(), "/tools", authority=SYSTEM)

    class _CustomObj:
        pass

    payload: dict[str, Any] = {
        "q": "Paris",
        "count": 3,
        "flag": True,
        "empty": None,
        "ratio": 1.5,
        "nan_val": float("nan"),
        "huge": 10**5000,
        "blob": b"bytes-payload",
        "mv": memoryview(b"123456").cast("H"),
        "ids": list(range(50)),
        "nested": {"a": [1, 2, 3], "b": {"x": 1}, "label": "ok"},
        "obj": _CustomObj(),
    }
    res = await fs.exec("/tools/run", arguments=payload, authority=SYSTEM)
    assert res.success
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["verb"] == "exec"]
    assert len(rows) == 1
    args = json.loads(rows[0]["arguments"])["arguments"]
    assert args["length"] == len(payload)
    entries = dict(args["first"])
    assert entries["q"] == "Paris"
    assert entries["count"] == 3
    assert entries["flag"] is True
    assert entries["empty"] is None
    assert entries["ratio"] == 1.5
    assert entries["nan_val"] == "nan"
    assert entries["huge"] == {"type": "int", "bits": (10**5000).bit_length()}
    assert entries["blob"] == {"bytes": 13}
    assert entries["mv"] == {"bytes": 6}
    assert entries["ids"] == {"length": 50, "first": list(range(16))}
    assert entries["nested"] == {
        "length": 3,
        "first": [
            ["a", {"type": "list", "length": 3}],
            ["b", {"type": "dict", "length": 1}],
            ["label", "ok"],
        ],
    }
    assert entries["obj"] == {"type": "_CustomObj"}


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_environments_values_are_sizes(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """exec.env keeps variable names and value character lengths only, never values (even malformed)."""
    fs, _ = _make_fs(place, monkeypatch)
    await fs.add_mount(_ExecDoubleStorage(), "/tools", authority=SYSTEM)
    secret = "sk-live-secret-token-98765"
    res = await fs.exec("/tools/run", env={"API_KEY": secret, "LANG": "C"}, authority=SYSTEM)
    assert res.success
    bad = await fs.exec(
        "/tools/run",
        env={b"BYTES_KEY": b"BYTES_VAL", "OBJ_KEY": 42},  # ty: ignore[invalid-argument-type]
        authority=SYSTEM,
    )
    assert not bad.success
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["verb"] == "exec"]
    assert len(rows) == 2
    assert json.loads(rows[0]["arguments"])["env"] == {
        "length": 2,
        "first": [["API_KEY", {"chars": len(secret)}], ["LANG", {"chars": 1}]],
    }
    assert secret not in rows[0]["arguments"]
    assert json.loads(rows[1]["arguments"])["env"] == {
        "length": 2,
        "first": [[{"bytes": 9}, {"bytes": 9}], ["OBJ_KEY", {"type": "int"}]],
    }
    assert "BYTES_KEY" not in rows[1]["arguments"]
    assert "BYTES_VAL" not in rows[1]["arguments"]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_arguments_over_the_bound_cut_their_text_and_keep_every_name(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Arguments over 8,192 chars halve kept strings down to 64 first, then omit longest values if still over."""
    fs, _ = _make_fs(place, monkeypatch)
    await fs.add_mount(_ExecDoubleStorage(), "/tools", authority=SYSTEM)
    big_pat = "p" * 20_000
    await fs.grep(big_pat, ext=("md",), case_mode="insensitive", authority=SYSTEM)

    # Oversized dynamic class name also obeys Step 1 cutting rather than dropping the whole argument.
    huge_cls = type("C" * 12_000, (), {})
    await fs.exec("/tools/run", arguments={"k": huge_cls(), "short": "ok"}, authority=SYSTEM)

    # Multi-step halving fitting at 2,048: exact 2,048 strings stay plain while the 4,500-char string is cut.
    await fs.exec(
        "/tools/run",
        arguments={"a": "a" * 2_048, "b": "b" * 2_048, "c": "c" * 4_500},
        authority=SYSTEM,
    )

    # Multi-step halving all the way down to 64: 12 keys x 5 strings of 200 chars exceeds 8,192 at 128, fits at 64.
    fit_at_64 = {f"k{i:02d}": ["v" * 200 for _ in range(5)] for i in range(12)}
    await fs.exec("/tools/run", arguments=fit_at_64, authority=SYSTEM)

    # Nested exec arguments (16 keys x 16 strings of 100 chars) exceed 8,192 even at 64-char cuts -> Step 2 omission.
    nested_big = {f"k{i:02d}": ["x" * 100 for _ in range(16)] for i in range(16)}
    await fs.exec("/tools/run", arguments=nested_big, args=("--keep",), authority=SYSTEM)
    await fs.close()

    rows = await _fetch_calls(place)
    grep_rows = [r for r in rows if r["verb"] == "grep"]
    exec_rows = [r for r in rows if r["verb"] == "exec"]

    # Step 1 cut: pattern cut to 4,096 chars while ext and case_mode stay intact.
    assert len(grep_rows[0]["arguments"]) <= call_log.LOG_TEXT_CHARS
    assert grep_rows[0]["clipped"] is True
    g0 = json.loads(grep_rows[0]["arguments"])
    assert g0["pattern"] == {"cut": "p" * 4_096, "chars": 20_000}
    assert g0["ext"] == {"length": 1, "first": ["md"]}
    assert g0["case_mode"] == "insensitive"

    # Oversized class name cut inside arguments while sibling "short" stays intact.
    assert len(exec_rows[0]["arguments"]) <= call_log.LOG_TEXT_CHARS
    assert exec_rows[0]["clipped"] is True
    e0 = dict(json.loads(exec_rows[0]["arguments"])["arguments"]["first"])
    assert e0["short"] == "ok"
    assert e0["k"]["type"]["chars"] == 12_000

    # Halving to 2,048 keeps every key, preserves exact-limit strings without wrapping, and never omits whole args.
    assert len(exec_rows[1]["arguments"]) <= call_log.LOG_TEXT_CHARS
    assert exec_rows[1]["clipped"] is True
    e1_top = json.loads(exec_rows[1]["arguments"])
    assert "omitted_chars" not in e1_top["arguments"]
    e1 = dict(e1_top["arguments"]["first"])
    assert e1["a"] == "a" * 2_048
    assert e1["b"] == "b" * 2_048
    assert e1["c"] == {"cut": "c" * 2_048, "chars": 4_500}

    # Halving down to 64 keeps all 12 keys and their 64-character string heads without falling into Step 2 omission.
    assert len(exec_rows[2]["arguments"]) <= call_log.LOG_TEXT_CHARS
    assert exec_rows[2]["clipped"] is True
    e2_top = json.loads(exec_rows[2]["arguments"])
    assert "omitted_chars" not in e2_top["arguments"]
    e2 = dict(e2_top["arguments"]["first"])
    assert list(e2) == [f"k{i:02d}" for i in range(12)]
    assert e2["k00"]["first"][0] == {"cut": "v" * 64, "chars": 200}

    # Step 2 omission when even 64-char cuts exceed LOG_TEXT_CHARS: arguments omitted, sibling args kept.
    assert len(exec_rows[3]["arguments"]) <= call_log.LOG_TEXT_CHARS
    assert exec_rows[3]["clipped"] is True
    e3 = json.loads(exec_rows[3]["arguments"])
    assert "omitted_chars" in e3["arguments"]
    assert e3["args"] == {"length": 1, "first": ["--keep"]}


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_arguments_are_always_valid_json(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every recorded arguments string is valid RFC 8259 JSON (and valid jsonb on Postgres) with accurate clipped."""
    fs, _ = _make_fs(place, monkeypatch)
    await fs.add_mount(_ExecDoubleStorage(), "/tools", authority=SYSTEM)

    # Literal '"cut":' in pattern must NOT trigger a false clipped=True.
    await fs.grep('"cut":', authority=SYSTEM)
    # Refused calls with wrong types and non-finite float / huge int still produce valid JSON.
    await fs.read("/a.txt", verify="bad", version="bad", range="bad", authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    await fs.exec(
        "/tools/run",
        arguments={"inf": float("inf"), "ninf": float("-inf"), "big": 10**5000},
        authority=SYSTEM,
    )
    await fs.close()

    rows = await _fetch_calls(place)
    for row in rows:
        raw = row["arguments"]
        if raw is not None:
            assert len(raw) <= call_log.LOG_TEXT_CHARS
            json.loads(raw)

    grep_row = next(r for r in rows if r["verb"] == "grep")
    assert json.loads(grep_row["arguments"]) == {"pattern": '"cut":'}
    assert grep_row["clipped"] is False

    # On Postgres, also assert every non-null arguments column casts cleanly to jsonb.
    if place.schema is not None:
        store = KernelStore(place)
        try:

            async def check_jsonb(transaction: Transaction) -> int:
                res = await transaction.execute(
                    text(f'SELECT COUNT(arguments::jsonb) FROM "{place.schema}".vfs_calls WHERE arguments IS NOT NULL')
                )
                return int(res.scalar_one())

            assert await store.query(check_jsonb) >= 3
        finally:
            await store.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_lines_text_and_each_stream_are_cut_at_the_bound_and_counted_whole(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """cli line/stdout/stderr cut independently at 8,192 with whole char counts; printed text outlives destroy."""
    fs, clock = _make_fs(place, monkeypatch)
    marker = "PRINTED_FILE_MARKER_7011"
    exact_text = marker + ("a" * (call_log.LOG_TEXT_CHARS - len(marker)))
    over_text = "b" * (call_log.LOG_TEXT_CHARS + 5)
    assert (await fs.write(path="/exact.txt", content=exact_text, authority=SYSTEM)).success
    assert (await fs.write(path="/over.txt", content=over_text, authority=SYSTEM)).success
    clock.step(1)

    # Exact 8,192 stdout -> clipped=False, stdout_chars=8192; inner read has line=None.
    r1 = await fs.cli("cat /exact.txt", authority=ALICE)
    assert r1.success and r1.exit_code == 0
    clock.step(1)

    # 8,197 stdout + 8,197 stderr -> both cut independently at 8,192, clipped=True, whole lengths kept.
    r2 = await fs.cli("cat /over.txt; cat /over.txt >&2", stdin=b"in", limits={"verb_calls": 500}, authority=ALICE)
    assert r2.success and r2.exit_code == 0
    clock.step(1)

    # Single-stream overflow on stdout alone and stderr alone each set clipped=True independently.
    r2_out = await fs.cli("cat /over.txt", authority=ALICE)
    assert r2_out.success and r2_out.exit_code == 0
    clock.step(1)
    r2_err = await fs.cli("cat /over.txt >&2", authority=ALICE)
    assert r2_err.success and r2_err.exit_code == 0
    clock.step(1)

    # Line > 8,192 chars -> line cut at 8,192, clipped=True.
    long_line = "true " + ("z" * call_log.LOG_TEXT_CHARS)
    r3 = await fs.cli(long_line, authority=ALICE)
    assert r3.success and r3.exit_code == 0
    clock.step(1)

    # Destroy /exact.txt: its printed text in cli stdout outlives destroy.
    assert (await fs.delete("/exact.txt", authority=SYSTEM)).success
    assert (await fs.destroy("/.vfs/trash/exact.txt", authority=SYSTEM)).success
    await fs.close()

    rows = await _fetch_calls(place)
    cli_rows = [r for r in rows if r["verb"] == "cli"]
    assert len(cli_rows) == 5

    assert cli_rows[0]["line"] == "cat /exact.txt"
    assert cli_rows[0]["stdout"] == exact_text
    assert cli_rows[0]["stdout_chars"] == call_log.LOG_TEXT_CHARS
    assert cli_rows[0]["stderr"] == ""
    assert cli_rows[0]["stderr_chars"] == 0
    assert cli_rows[0]["clipped"] is False
    assert marker in cli_rows[0]["stdout"]

    # Inner verb row inside the cli line has line=None.
    inner_reads = [r for r in rows if r["parent_call_id"] == cli_rows[0]["call_id"]]
    assert inner_reads and all(r["line"] is None for r in inner_reads)

    assert len(cli_rows[1]["stdout"]) == call_log.LOG_TEXT_CHARS
    assert len(cli_rows[1]["stderr"]) == call_log.LOG_TEXT_CHARS
    assert cli_rows[1]["stdout_chars"] == call_log.LOG_TEXT_CHARS + 5
    assert cli_rows[1]["stderr_chars"] == call_log.LOG_TEXT_CHARS + 5
    assert cli_rows[1]["clipped"] is True
    assert json.loads(cli_rows[1]["arguments"]) == {
        "stdin": {"bytes": 2},
        "limits": {"length": 1, "first": [["verb_calls", 500]]},
    }

    assert len(cli_rows[2]["stdout"]) == call_log.LOG_TEXT_CHARS
    assert cli_rows[2]["stdout_chars"] == call_log.LOG_TEXT_CHARS + 5
    assert (cli_rows[2]["stderr"], cli_rows[2]["stderr_chars"], cli_rows[2]["clipped"]) == ("", 0, True)

    assert (cli_rows[3]["stdout"], cli_rows[3]["stdout_chars"]) == ("", 0)
    assert len(cli_rows[3]["stderr"]) == call_log.LOG_TEXT_CHARS
    assert (cli_rows[3]["stderr_chars"], cli_rows[3]["clipped"]) == (call_log.LOG_TEXT_CHARS + 5, True)

    assert len(cli_rows[4]["line"]) == call_log.LOG_TEXT_CHARS
    assert cli_rows[4]["clipped"] is True


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_execs_output_is_kept_as_a_lines_is(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """exec keeps stdout/stderr cut independently at 8,192 with whole char counts and line=None."""
    fs, _ = _make_fs(place, monkeypatch)
    short_exec = _ExecDoubleStorage(exec_stdout="short-out", exec_stderr="short-err", exec_exit_code=3)
    long_exec = _ExecDoubleStorage(
        exec_stdout="o" * (call_log.LOG_TEXT_CHARS + 10),
        exec_stderr="e" * (call_log.LOG_TEXT_CHARS + 20),
        exec_exit_code=0,
    )
    stdout_only_exec = _ExecDoubleStorage(
        exec_stdout="o" * (call_log.LOG_TEXT_CHARS + 1),
        exec_stderr="ok",
        exec_exit_code=0,
    )
    stderr_only_exec = _ExecDoubleStorage(
        exec_stdout="ok",
        exec_stderr="e" * (call_log.LOG_TEXT_CHARS + 1),
        exec_exit_code=0,
    )
    await fs.add_mount(short_exec, "/t1", authority=SYSTEM)
    await fs.add_mount(long_exec, "/t2", authority=SYSTEM)
    await fs.add_mount(stdout_only_exec, "/t3", authority=SYSTEM)
    await fs.add_mount(stderr_only_exec, "/t4", authority=SYSTEM)

    assert (await fs.exec("/t1/bin", authority=SYSTEM)).exit_code == 3
    assert (await fs.exec("/t2/bin", authority=SYSTEM)).exit_code == 0
    assert (await fs.exec("/t3/bin", authority=SYSTEM)).exit_code == 0
    assert (await fs.exec("/t4/bin", authority=SYSTEM)).exit_code == 0
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["verb"] == "exec"]
    assert len(rows) == 4
    assert rows[0]["line"] is None
    assert (rows[0]["stdout"], rows[0]["stderr"], rows[0]["stdout_chars"], rows[0]["stderr_chars"]) == (
        "short-out",
        "short-err",
        9,
        9,
    )
    assert rows[0]["exit_code"] == 3
    assert rows[0]["clipped"] is False

    assert rows[1]["line"] is None
    assert rows[1]["stdout"] == "o" * call_log.LOG_TEXT_CHARS
    assert rows[1]["stderr"] == "e" * call_log.LOG_TEXT_CHARS
    assert rows[1]["stdout_chars"] == call_log.LOG_TEXT_CHARS + 10
    assert rows[1]["stderr_chars"] == call_log.LOG_TEXT_CHARS + 20
    assert rows[1]["clipped"] is True

    assert rows[2]["stdout"] == "o" * call_log.LOG_TEXT_CHARS
    assert (rows[2]["stdout_chars"], rows[2]["stderr"], rows[2]["stderr_chars"], rows[2]["clipped"]) == (
        call_log.LOG_TEXT_CHARS + 1,
        "ok",
        2,
        True,
    )

    assert (rows[3]["stdout"], rows[3]["stdout_chars"]) == ("ok", 2)
    assert rows[3]["stderr"] == "e" * call_log.LOG_TEXT_CHARS
    assert (rows[3]["stderr_chars"], rows[3]["clipped"]) == (call_log.LOG_TEXT_CHARS + 1, True)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_engine_failures_message_is_not_kept_and_its_kind_is(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Engine, internal, unsupported, unavailable.*, alias, and vendor errors omit error_message while keeping kind."""
    fs, _ = _make_fs(place, monkeypatch)
    secret = "DRIVER_ROW_LEAK_7013"
    double = _ExecDoubleStorage()
    await fs.add_mount(double, "/m", authority=SYSTEM)

    omitted_cases: list[ResultError] = [
        classified(ErrorKind.conflict, detail=f"driver said {secret}", data={ENGINE_ERROR_KEY: {"code": "23505"}}),
        classified(ErrorKind.internal, detail=f"internal {secret}"),
        classified(ErrorKind.unsupported, detail=f"unsupported {secret}"),
        classified(ErrorKind.unavailable, detail=f"down {secret}"),
        classified(ErrorKind.backend_unavailable, detail=f"backend {secret}"),
        classified(ErrorKind.schema_mismatch, detail=f"schema {secret}"),
        classified(ErrorKind.integrity, detail=f"integrity {secret}"),
        classified(ErrorKind.in_doubt, detail=f"doubt {secret}"),
        classified(ErrorKind.not_found, detail=f"dns {secret}").model_copy(update={"kind": "vfs.unavailable.dns"}),
        classified(ErrorKind.not_found, detail=f"alias {secret}").model_copy(
            update={"kind": "vfs.backend_unavailable"}
        ),
        classified(ErrorKind.not_found, detail=f"vendor {secret}").model_copy(update={"kind": "x.acme.custom"}),
    ]
    for err in omitted_cases:
        double.read_answer = Rows[EntryRow](ops=("read",), errors=[err])
        assert not (await fs.read("/m/a.txt", authority=SYSTEM)).success

    # Kept core kinds retain their message, and a >8,192-char kept message is clipped.
    double.read_answer = Rows[EntryRow](ops=("read",), errors=[classified(ErrorKind.not_found)])
    assert not (await fs.read("/m/missing.txt", authority=SYSTEM)).success
    double.read_answer = Rows[EntryRow](
        ops=("read",),
        errors=[classified(ErrorKind.invalid, detail="d" * (call_log.LOG_TEXT_CHARS + 50))],
    )
    assert not (await fs.read("/m/long_err.txt", authority=SYSTEM)).success
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["verb"] == "read"]
    assert len(rows) == len(omitted_cases) + 2
    for row, err in zip(rows[: len(omitted_cases)], omitted_cases, strict=True):
        assert row["error_kind"] == str(err.kind)
        assert row["error_message"] is None
        assert secret not in str(row)

    assert rows[-2]["error_kind"] == "vfs.not_found"
    assert rows[-2]["error_message"] == "Not found"
    assert rows[-2]["clipped"] is False

    assert rows[-1]["error_kind"] == "vfs.invalid"
    assert len(rows[-1]["error_message"]) == call_log.LOG_TEXT_CHARS
    assert rows[-1]["clipped"] is True


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_raise_keeps_its_class_name_and_no_text(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """A raised exception records only its class name (clipped if over 8,192) and never its text."""
    fs, _ = _make_fs(place, monkeypatch)
    secret = "RAISED_SECRET_VALUE_7014"
    double = _ExecDoubleStorage(read_raises=RuntimeError(f"boom {secret}"))
    await fs.add_mount(double, "/m", authority=SYSTEM)

    with pytest.raises(RuntimeError, match=secret):
        await fs.read("/m/a.txt", authority=SYSTEM)

    huge_exc_cls = type("E" * (call_log.LOG_TEXT_CHARS + 10), (RuntimeError,), {})
    double.read_raises = huge_exc_cls(secret)
    with pytest.raises(RuntimeError):
        await fs.read("/m/b.txt", authority=SYSTEM)
    await fs.close()

    rows = [r for r in await _fetch_calls(place) if r["verb"] == "read"]
    assert len(rows) == 2
    assert rows[0]["status"] == "raised"
    assert rows[0]["error_kind"] is None
    assert rows[0]["error_message"] == "RuntimeError"
    assert rows[0]["clipped"] is False
    assert secret not in str(rows[0])

    assert rows[1]["status"] == "raised"
    assert len(rows[1]["error_message"]) == call_log.LOG_TEXT_CHARS
    assert rows[1]["clipped"] is True
    assert secret not in str(rows[1])


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_policys_refusal_keeps_its_reason_and_its_name(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host @policy denial keeps both the policy's reason and the policy's name in error_message."""

    @policy(name="no-secrets-dir")
    async def block_secrets(step: Step) -> Decision:
        if step.verb == "read":
            return Decision.deny("secrets directory is off-limits")
        return Decision.allow()

    fs, _ = _make_fs(place, monkeypatch, policies=(block_secrets,))
    res = await fs.read("/secrets/key.txt", authority=ALICE)
    assert not res.success
    await fs.close()

    rows = await _fetch_calls(place)
    assert len(rows) == 1
    assert rows[0]["error_kind"] == "vfs.permission_denied.policy"
    assert isinstance(rows[0]["error_message"], str)
    assert "secrets directory is off-limits" in rows[0]["error_message"]
    assert "no-secrets-dir" in rows[0]["error_message"]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_nul_and_a_lone_surrogate_are_replaced_and_the_flush_lands(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NUL bytes and lone surrogates in any text column are replaced with U+FFFD and flush cleanly on both engines."""
    fs, _ = _make_fs(place, monkeypatch)
    dirty = "a\x00b\ud800c\udfffd"
    clean = "a\ufffdb\ufffdc\ufffdd"

    double = _ExecDoubleStorage(
        exec_stdout=f"out-{dirty}",
        exec_stderr=f"err-{dirty}",
        read_answer=Rows[EntryRow](
            ops=("read",),
            errors=[classified(ErrorKind.invalid, detail=f"msg-{dirty}")],
        ),
    )
    await fs.add_mount(double, "/m", authority=SYSTEM)

    await fs.grep(dirty, authority=SYSTEM)
    await fs.exec("/m/tool", arguments={"k\x00\ud800": dirty}, authority=SYSTEM)
    await fs.read("/m/err.txt", authority=SYSTEM)
    # Vendor error kind with NUL/surrogate must also sanitize cleanly without poisoning the flush.
    double.read_answer = Rows[EntryRow](
        ops=("read",),
        errors=[classified(ErrorKind.not_found).model_copy(update={"kind": "x.bad\x00\ud800.kind"})],
    )
    await fs.read("/m/bad_kind.txt", authority=SYSTEM)
    # cli line with NUL / lone surrogate (shell rejects or fails encoding, but call-log row still lands cleanly).
    with contextlib.suppress(UnicodeEncodeError):
        await fs.cli(f"echo {dirty}", authority=SYSTEM)
    await fs.close()

    rows = await _fetch_calls(place)
    assert await _fetch_losses(place) == []

    grep_row = next(r for r in rows if r["verb"] == "grep")
    assert json.loads(grep_row["arguments"]) == {"pattern": clean}

    exec_row = next(r for r in rows if r["verb"] == "exec")
    assert exec_row["stdout"] == f"out-{clean}"
    assert exec_row["stderr"] == f"err-{clean}"
    assert dict(json.loads(exec_row["arguments"])["arguments"]["first"]) == {"k\ufffd\ufffd": clean}

    read_rows = [r for r in rows if r["verb"] == "read"]
    assert read_rows[0]["error_message"] == f"Invalid: msg-{clean}"
    assert read_rows[1]["error_kind"] == "x.bad\ufffd\ufffd.kind"
    assert read_rows[1]["error_message"] is None

    cli_row = next(r for r in rows if r["verb"] == "cli")
    assert cli_row["line"] == f"echo {clean}"


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_one_file_change_names_its_version_and_a_batch_names_none(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Single-entry changes record version and vid; batch, unchanged, EdgeChange, malformed, and read record None."""
    fs, _ = _make_fs(place, monkeypatch)
    w1 = await fs.write(path="/one.txt", content="v1", authority=SYSTEM)
    assert w1.success and len(w1.rows) == 1
    e1 = await fs.edit(path="/one.txt", old="v1", new="v2", authority=SYSTEM)
    assert e1.success and len(e1.rows) == 1
    # Unchanged write (same content) -> rows_changed == 0 -> version/vid None.
    w_same = await fs.write(path="/one.txt", content="v2", authority=SYSTEM)
    assert w_same.success
    # Multi-file batch write -> rows_changed == 2 -> version/vid None.
    w_batch = await fs.write(
        entries=[Entry(path="/b1.txt", content="1"), Entry(path="/b2.txt", content="2")],
        authority=SYSTEM,
    )
    assert w_batch.success
    # Read -> version/vid None.
    assert (await fs.read("/one.txt", authority=SYSTEM)).success
    # Single EdgeChange -> not an EntryRow -> version/vid None.
    assert (await fs.mkedge(source="/one.txt", target="/b1.txt", edge_type="refs", authority=SYSTEM)).success
    # Single delete -> Change(status="deleted") -> version/vid populated when present.
    d1 = await fs.delete("/b2.txt", authority=SYSTEM)
    assert d1.success and len(d1.rows) == 1

    # Malformed storage vid / out-of-range positive and negative versions must not poison Postgres flush.
    valid_vid = "0" * 20
    bad_changes = {
        "/x.txt": Change(path="/bad/x.txt", status="created", version=2**40, vid="not-a-valid-vid-at-all-too-long"),
        "/neg.txt": Change(path="/bad/neg.txt", status="created", version=-(2**40), vid=valid_vid),
    }

    class _BadWriteStorage(InMemoryStorage):
        async def write(self, **kwargs: Any) -> Rows[Change]:
            rel = str(kwargs["entries"][0].path) if kwargs.get("entries") else str(kwargs.get("path", "/x.txt"))
            return Rows[Change](ops=("write",), rows=(bad_changes[rel],))

    await fs.add_mount(_BadWriteStorage(name="bad-write"), "/bad", authority=SYSTEM)
    assert (await fs.write(path="/bad/x.txt", content="x", authority=SYSTEM)).success
    assert (await fs.write(path="/bad/neg.txt", content="x", authority=SYSTEM)).success
    await fs.close()

    rows = await _fetch_calls(place)
    assert await _fetch_losses(place) == []

    by_verb_path = [(r["verb"], r["path"], r["version"], r["vid"]) for r in rows]
    assert ("write", "/one.txt", w1.rows[0].version, w1.rows[0].vid) in by_verb_path
    assert ("edit", "/one.txt", e1.rows[0].version, e1.rows[0].vid) in by_verb_path
    assert ("write", "/one.txt", None, None) in by_verb_path
    batch_row = next(r for r in rows if r["verb"] == "write" and r["path_count"] == 2)
    assert (batch_row["version"], batch_row["vid"]) == (None, None)
    read_row = next(r for r in rows if r["verb"] == "read")
    assert (read_row["version"], read_row["vid"]) == (None, None)
    edge_row = next(r for r in rows if r["verb"] == "mkedge")
    assert (edge_row["version"], edge_row["vid"]) == (None, None)
    del_row = next(r for r in rows if r["verb"] == "delete")
    assert (del_row["version"], del_row["vid"]) == (d1.rows[0].version, d1.rows[0].vid)
    bad_row = next(r for r in rows if r["verb"] == "write" and r["path"] == "/bad/x.txt")
    assert (bad_row["version"], bad_row["vid"]) == (None, None)
    neg_row = next(r for r in rows if r["verb"] == "write" and r["path"] == "/bad/neg.txt")
    assert (neg_row["version"], neg_row["vid"]) == (None, valid_vid)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_log_text_false_stores_no_text_and_keeps_the_counts(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """log_text=False leaves all five text columns null and clipped False while keeping lengths, counts, and version."""
    with pytest.raises(TypeError, match="log_text"):
        AsyncVirtualFileSystem(log_text="no")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="log_text"):
        VirtualFileSystem(log_text=1)  # ty: ignore[invalid-argument-type]

    fs, clock = _make_fs(place, monkeypatch, log_text=False)
    marker = "NO_TEXT_MARKER_7018"
    w = await fs.write(path="/f.txt", content=f"body-{marker}\n", authority=SYSTEM)
    assert w.success
    clock.step(1)
    await fs.grep(marker, authority=SYSTEM)
    clock.step(1)
    cli_res = await fs.cli("cat /f.txt", authority=ALICE)
    assert cli_res.success and marker in cli_res.stdout
    clock.step(1)
    denied = await fs.read("/missing.txt", authority=ALICE)
    assert not denied.success
    clock.step(1)

    # Even while >= 1,024 records wait, log_text=False keeps clipped=False.
    account, kind = fs._call_log._account, fs._call_log._kind
    assert account is not None and kind is not None
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        try:
            batch: list[dict[str, object]] = []
            for _ in range(FLUSH_ROWS):
                rec = _synthetic_call(START)
                account.put_record(str(rec["call_id"]), START)
                batch.append(rec)
            fs._kernel_store.put_behind(kind, batch)
            await fs.grep(f"backpressure-{marker}", authority=SYSTEM)
        finally:
            gate.open()
        await fs._kernel_store.drain()
    await fs.close()

    rows = await _fetch_calls(place)
    real_rows = [r for r in rows if r["verb"] != "ls"]
    for row in real_rows:
        for col in ("arguments", "line", "stdout", "stderr", "error_message"):
            assert row[col] is None, (row["verb"], col)
        assert row["clipped"] is False
        assert marker not in str(row)

    write_row = next(r for r in real_rows if r["verb"] == "write")
    assert (write_row["rows"], write_row["rows_changed"]) == (1, 1)
    assert (write_row["version"], write_row["vid"]) == (w.rows[0].version, w.rows[0].vid)
    cli_row = next(r for r in real_rows if r["verb"] == "cli")
    assert cli_row["stdout_chars"] == len(cli_res.stdout)
    assert cli_row["stderr_chars"] == len(cli_res.stderr)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_text_is_shed_while_1024_records_wait_and_kept_below(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Text is kept at 1,023 waiting records and shed with clipped=True at 1,024 waiting (flight included)."""
    fs, clock = _make_fs(place, monkeypatch)
    account, kind = fs._call_log._account, fs._call_log._kind
    assert account is not None and kind is not None
    assert (await fs.write(path="/s.txt", content="hello\n", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    # 1,023 waiting -> text is kept.
    gate1 = Gate()
    with seams.installed("kernel-store:before-flush", gate1):
        try:
            batch1: list[dict[str, object]] = []
            for _ in range(FLUSH_ROWS - 1):
                rec = _synthetic_call(START)
                account.put_record(str(rec["call_id"]), START)
                batch1.append(rec)
            fs._kernel_store.put_behind(kind, batch1)
            assert fs._call_log.waiting_count == FLUSH_ROWS - 1
            await fs.grep("kept_at_1023", authority=SYSTEM)
        finally:
            gate1.open()
        await fs._kernel_store.drain()

    # 1,024 in flight (buffer empty, paused at before-try before BEGIN IMMEDIATE) -> text shed with clipped=True.
    flight_gate = Gate()
    with seams.installed("kernel-store:before-try", flight_gate):
        try:
            batch2: list[dict[str, object]] = []
            for _ in range(FLUSH_ROWS):
                rec = _synthetic_call(START)
                account.put_record(str(rec["call_id"]), START)
                batch2.append(rec)
            fs._kernel_store.put_behind(kind, batch2)
            await flight_gate.reached.wait()
            assert len(fs._kernel_store._writer._buffer) == 0
            assert fs._call_log.waiting_count == FLUSH_ROWS
            clock.step(1)
            await fs.grep("shed_at_1024", authority=SYSTEM)
            shed_write = await fs.write(path="/s.txt", content="updated\n", authority=SYSTEM)
            assert shed_write.success
            shed_cli = await fs.cli("cat /s.txt", authority=ALICE)
            assert shed_cli.success
            shed_missing = await fs.read("/missing.txt", authority=ALICE)
            assert not shed_missing.success
        finally:
            flight_gate.open()
        await fs._kernel_store.drain()
    await fs.close()

    rows = await _fetch_calls(place)
    grep_rows = [r for r in rows if r["verb"] == "grep"]
    assert len(grep_rows) == 2
    assert json.loads(grep_rows[0]["arguments"]) == {"pattern": "kept_at_1023"}
    assert grep_rows[0]["clipped"] is False

    assert grep_rows[1]["arguments"] is None
    assert grep_rows[1]["clipped"] is True

    write_rows = [r for r in rows if r["verb"] == "write"]
    assert write_rows[-1]["arguments"] is None
    assert write_rows[-1]["clipped"] is True
    assert (write_rows[-1]["version"], write_rows[-1]["vid"]) == (shed_write.rows[0].version, shed_write.rows[0].vid)

    cli_row = next(r for r in rows if r["verb"] == "cli")
    assert (cli_row["line"], cli_row["stdout"], cli_row["stderr"], cli_row["arguments"]) == (None, None, None, None)
    assert cli_row["clipped"] is True
    assert cli_row["stdout_chars"] == len(shed_cli.stdout)
    assert cli_row["stderr_chars"] == len(shed_cli.stderr)

    missing_row = next(r for r in rows if r["verb"] == "read" and r["path"] == "/missing.txt")
    assert (missing_row["status"], missing_row["error_kind"], missing_row["error_message"], missing_row["clipped"]) == (
        "error",
        "vfs.not_found",
        None,
        True,
    )


# ---------------------------------------------------------------------------
# Cross-face parity and defensive branch coverage
# ---------------------------------------------------------------------------


def test_arguments_parity_across_async_sync_and_session_faces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AsyncVirtualFileSystem, VirtualFileSystem, and AsyncSession write identical arguments for the same calls."""
    monkeypatch.setattr(deadline_module, "monotonic", _SteppedStopwatch())
    db = tmp_path / "parity.db"

    async def run_async_and_session() -> None:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(db)))
        try:
            await fs.write(path="/p.txt", content="hello", authority=ALICE)
            await fs.read("/p.txt", authority=ALICE)
            await fs.grep("hello", authority=ALICE)
            await fs.cli("true", authority=ALICE)
            await fs.add_mount(InMemoryStorage(name="mem1"), "/mem1", authority=SYSTEM)
            session = await fs.session(authority=ALICE)
            await session.write(path="/p2.txt", content="hello")
            await session.read("/p2.txt")
            await session.grep("hello")
            await session.cli("true")
        finally:
            await fs.close()

    asyncio.run(run_async_and_session())

    with VirtualFileSystem(storage=SQLiteStorage(path=str(db)), log_text=True) as sync_fs:
        sync_fs.write(path="/p3.txt", content="hello", authority=ALICE)
        sync_fs.read("/p3.txt", authority=ALICE)
        sync_fs.grep("hello", authority=ALICE)
        sync_fs.cli("true", authority=ALICE)
        sync_fs.add_mount(InMemoryStorage(name="mem2"), "/mem2", authority=SYSTEM)

    # Also confirm VirtualFileSystem forwards log_text=False cleanly.
    db_off = tmp_path / "sync_off.db"
    with VirtualFileSystem(storage=SQLiteStorage(path=str(db_off)), log_text=False) as sync_off:
        sync_off.write(path="/x.txt", content="secret", authority=SYSTEM)
        sync_off.grep("secret", authority=SYSTEM)

    place = SQLiteStorage(path=str(db)).record_place
    assert place is not None
    rows = asyncio.run(_fetch_calls(place))
    for verb in ("write", "read", "grep", "cli", "add_mount"):
        verb_args = [r["arguments"] for r in rows if r["verb"] == verb]
        assert len(verb_args) >= 2
        assert len(set(verb_args)) == 1, (verb, verb_args)

    place_off = SQLiteStorage(path=str(db_off)).record_place
    assert place_off is not None
    rows_off = asyncio.run(_fetch_calls(place_off))
    assert all(r["arguments"] is None and r["clipped"] is False for r in rows_off)


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_defensive_argument_encoding_branches(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise every ParamKind fallback, non-op fallback, hostile subclass, and shrinking edge case."""
    state = call_log._CutState()
    # Unknown ParamKind hits assert_never.
    with pytest.raises(AssertionError):
        call_log._encode_param(
            "read",
            "x",
            cast("ParamKind", "not_a_kind"),
            1,
            frozenset(),
            call_log.LOG_TEXT_CHARS,
            state,
        )

    # Malformed values across every ParamKind and non-op rule stay safe and valid JSON.
    assert call_log._encode_param("read", "verify", "bool", 1, frozenset(), 64, state) == {"type": "int"}
    assert call_log._encode_param("read", "version", "int", True, frozenset(), 64, state) == {"type": "bool"}
    assert call_log._encode_param("write", "if_vid", "vid", 123, frozenset(), 64, state) == {"type": "int"}
    assert call_log._encode_param("read", "range", "range", (True, 1), frozenset(), 64, state) == {"type": "tuple"}
    assert call_log._encode_param("read", "range", "range", "bad", frozenset(), 64, state) == {"type": "str"}
    assert call_log._encode_param("grep", "pattern", "str", 123, frozenset(), 64, state) == {"type": "int"}
    assert call_log._encode_param("write", "content", "str", b"abc", frozenset(), 64, state) == {"bytes": 3}
    assert call_log._encode_param("write", "content", "str", 123, frozenset(), 64, state) == {"type": "int"}
    assert call_log._encode_param("write", "data", "bytes", "abc", frozenset(), 64, state) == {"chars": 3}
    assert call_log._encode_param("read", "columns", "str_set", [1, "a"], frozenset(), 64, state) == {
        "length": 2,
        "first": [{"type": "int"}, "a"],
    }
    assert call_log._encode_param("read", "columns", "str_set", {1, "a"}, frozenset(), 64, state) == {
        "length": 2,
        "first": [{"type": "int"}, "a"],
    } or call_log._encode_param("read", "columns", "str_set", {1, "a"}, frozenset(), 64, state) == {
        "length": 2,
        "first": ["a", {"type": "int"}],
    }
    assert call_log._encode_param("write", "if_vids", "vids", "bad", frozenset(), 64, state) == {"type": "str"}
    assert call_log._encode_param("write", "if_vids", "vids", {"/a": 1}, frozenset(), 64, state) == {
        "length": 1,
        "first": [["/a", {"type": "int"}]],
    }
    assert call_log._encode_param("exec", "env", "str_map", "bad", frozenset(), 64, state) == {"type": "str"}
    assert call_log._encode_param("edit", "edits", "edits", "bad", frozenset(), 64, state) == {"type": "str"}
    assert call_log._encode_param("edit", "edits", "edits", [{"old": "secret"}], frozenset(), 64, state) == {
        "length": 1,
        "first": [{"type": "dict"}],
    }
    assert call_log._encode_param("restore", "to", "path", 123, frozenset(), 64, state) == {"type": "int"}
    # Undeclared str parameters fail closed as sizes rather than text.
    assert call_log._encode_param("write", "unlisted_body", "str", "SECRET", frozenset(), 64, state) == {"chars": 6}
    # Exact-limit strings stay plain without setting cut.
    exact_state = call_log._CutState()
    assert call_log._cut_text("a" * 64, 64, exact_state) == "a" * 64
    assert exact_state.cut is False

    # Exact-type default filtering rejects bool/int equality and hostile __eq__ without raising.
    class _HostileEq:
        def __eq__(self, _other: object) -> bool:
            raise RuntimeError("hostile __eq__")

    assert call_log._encode_arguments("read", {"verify": 1}, {"verify": True}) == ('{"verify":{"type":"int"}}', False)
    assert call_log._encode_arguments("read", {"verify": _HostileEq()}, {"verify": True}) == (
        '{"verify":{"type":"_HostileEq"}}',
        False,
    )

    # Hostile __len__ on str/bytes/bytearray subclasses, overflowing collections/mappings, and non-bool replace_all.
    class _HostileLenStr(str):
        __slots__ = ()

        def __len__(self) -> int:
            raise RuntimeError("hostile str __len__")

    class _LyingLenStr(str):
        __slots__ = ()

        def __len__(self) -> int:
            return 999_999

    class _HostileLenBytes(bytes):
        __slots__ = ()

        def __len__(self) -> int:
            raise RuntimeError("hostile bytes __len__")

    class _HostileLenBytearray(bytearray):
        def __len__(self) -> int:
            raise RuntimeError("hostile bytearray __len__")

    class _BadLenMapping(Mapping[str, str]):
        def __len__(self) -> int:
            raise OverflowError("too large")

        def __getitem__(self, key: str) -> str:
            raise KeyError(key)

        def __iter__(self) -> Iterator[str]:
            return iter(())

    class _HostileBool:
        def __bool__(self) -> bool:
            raise RuntimeError("hostile __bool__")

    assert call_log._size_only(_HostileLenStr("secret"), 64, state) == {"chars": 6}
    assert call_log._size_only(_LyingLenStr("secret"), 64, state) == {"chars": 6}
    assert call_log._size_only(_HostileLenBytes(b"abcd"), 64, state) == {"bytes": 4}
    assert call_log._size_only(_HostileLenBytearray(b"abcde"), 64, state) == {"bytes": 5}

    # Tool-value depth-2 collections, non-str dict keys, hostile str set sorting, and empty-remaining tiny bound.
    class _HostileSortStr(str):
        __slots__ = ()

        def __lt__(self, _other: str) -> bool:
            raise AssertionError("custom __lt__ must not be called")

    tool_encoded = call_log._encode_tool_value(
        {
            "s": {_HostileSortStr("b"), _HostileSortStr("a")},
            "big_s": frozenset(range(20)),
            "deep_l": [[1, 2]],
            "deep_range": [range(10**100)],
            "bad_map": _BadLenMapping(),
            123: "int-key",
        },
        64,
        state,
        depth=0,
    )
    assert isinstance(tool_encoded, dict)
    tool_pairs = tool_encoded.get("first")
    assert isinstance(tool_pairs, list)
    assert ["s", {"length": 2, "first": ["a", "b"]}] in tool_pairs
    assert [{"type": "int"}, "int-key"] in tool_pairs
    assert ["deep_l", {"length": 1, "first": [{"type": "list", "length": 2}]}] in tool_pairs
    assert ["deep_range", {"length": 1, "first": [{"type": "range"}]}] in tool_pairs
    assert ["bad_map", {"type": "_BadLenMapping"}] in tool_pairs

    # Non-op fallback rules (add_mount bad permissions/posture/bool, unknown param names, cli non-str line).
    encoded_non_op, _ = call_log._encode_arguments(
        "add_mount",
        {"storage": InMemoryStorage(), "permissions": 123, "posture": 123, "parents": "yes", "extra": 1},
        {},
    )
    assert encoded_non_op is not None
    assert json.loads(encoded_non_op) == {
        "storage": "InMemoryStorage",
        "permissions": {"type": "int"},
        "posture": {"type": "int"},
        "parents": {"type": "str"},
    }
    # Unknown parameter on a routed op and unknown verb name both fall back cleanly.
    assert call_log._encode_arguments("read", {"extra_unknown": 1}, {}) == (None, False)
    assert call_log._encode_arguments("unknown_verb", {"a": 1}, {}) == (None, False)
    # Tiny bound where even omitted placeholders cannot fit returns (None, True).
    with monkeypatch.context() as m:
        m.setattr(call_log, "LOG_TEXT_CHARS", 5)
        assert call_log._encode_arguments("grep", {"pattern": "hello"}, {}) == (None, True)

    # End-to-end hardening: range(10**100), hostile __len__, bad-len mappings, non-bool replace_all, verify=1, cli 123.
    fs, _ = _make_fs(place, monkeypatch)
    await fs.add_mount(_ExecDoubleStorage(), "/tools", authority=SYSTEM)
    assert (await fs.exec("/tools/run", arguments={"r": range(10**100)}, authority=SYSTEM)).success
    assert (await fs.exec("/tools/run", env={"K": _HostileLenStr("secret")}, authority=SYSTEM)).success
    assert (await fs.write(path="/ll.txt", content=_LyingLenStr("secret"), authority=SYSTEM)).success
    assert not (await fs.grep("x", ext=range(10**100), authority=SYSTEM)).success  # ty: ignore[invalid-argument-type]
    with pytest.raises(OverflowError):
        await fs.edit("/ll.txt", edits=range(10**100), authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    bad_edits = [
        EditOperation("a", "b", replace_all="false"),  # ty: ignore[invalid-argument-type]
        EditOperation("c", "d", replace_all=_HostileBool()),  # ty: ignore[invalid-argument-type]
    ]
    assert not (await fs.edit("/ll.txt", edits=bad_edits, authority=SYSTEM)).success
    assert not (await fs.write(content=123, if_vids=_BadLenMapping(), authority=SYSTEM)).success  # ty: ignore[invalid-argument-type]
    assert not (await fs.exec("/tools/run", args=123, env=_BadLenMapping(), authority=SYSTEM)).success  # ty: ignore[invalid-argument-type]
    counting_exec_env = _CountingMapping(20)
    assert (await fs.exec("/tools/run", env=counting_exec_env, authority=SYSTEM)).success
    assert counting_exec_env.steps == 20
    assert not (await fs.read("/ll.txt", verify=1, authority=SYSTEM)).success  # ty: ignore[invalid-argument-type]
    res = await fs.cli(123, authority=SYSTEM)  # ty: ignore[invalid-argument-type]
    assert not res.success
    await fs.close()

    assert await _fetch_losses(place) == []
    rows = await _fetch_calls(place)
    exec_rows = [r for r in rows if r["verb"] == "exec"]
    assert dict(json.loads(exec_rows[0]["arguments"])["arguments"]["first"])["r"] == {"type": "range"}
    assert json.loads(exec_rows[1]["arguments"])["env"] == {"length": 1, "first": [["K", {"chars": 6}]]}
    assert json.loads(exec_rows[2]["arguments"])["env"] == {"type": "_BadLenMapping"}
    observed_env = json.loads(exec_rows[3]["arguments"])["env"]
    assert (observed_env["length"], len(observed_env["first"])) == (20, 16)

    write_rows = [r for r in rows if r["verb"] == "write"]
    assert json.loads(write_rows[0]["arguments"]) == {"content": {"chars": 6}}
    assert json.loads(write_rows[1]["arguments"])["if_vids"] == {"type": "_BadLenMapping"}

    grep_row = next(r for r in rows if r["verb"] == "grep")
    assert json.loads(grep_row["arguments"])["ext"] == {"type": "range"}

    edit_rows = [r for r in rows if r["verb"] == "edit"]
    assert json.loads(edit_rows[0]["arguments"]) == {"edits": {"type": "range"}}
    assert json.loads(edit_rows[1]["arguments"]) == {
        "edits": {
            "length": 2,
            "first": [
                {"old": {"chars": 1}, "new": {"chars": 1}, "replace_all": {"type": "str"}},
                {"old": {"chars": 1}, "new": {"chars": 1}, "replace_all": {"type": "_HostileBool"}},
            ],
        }
    }

    read_row = next(r for r in rows if r["verb"] == "read")
    assert read_row["arguments"] == '{"verify":{"type":"int"}}'
    cli_row = next(r for r in rows if r["verb"] == "cli")
    assert cli_row["line"] is None
