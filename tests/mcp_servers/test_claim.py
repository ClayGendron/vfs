"""Tests for MCP tool-call claim commits, settlement, retention, and schema on SQLite and Postgres."""

from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server
from sqlalchemy import DateTime, Integer, String, inspect, select

from mcp import Client
from tests.support.server_schemas import absent_schema, server_storage
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, PostgresStorage, Principal, SQLiteStorage
from vfs.call_ids import ulid_at
from vfs.kernel_store.claims import claims_destroyer, commit_claim
from vfs.kernel_store.destroy import PassCursor
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.mcp_servers import owner as owner_module
from vfs.models.kernel_rows import MAX_ERROR_KIND_LENGTH, MAX_LABEL_LENGTH
from vfs.models.rows import MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey
from vfs.results import ErrorKind, Severity, classified

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable
    from pathlib import Path as FsPath

    from vfs.kernel_store import KernelStore, Transaction

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()

ENGINES = [
    pytest.param("sqlite", id="sqlite"),
    pytest.param("postgres", marks=pytest.mark.postgres, id="postgres"),
]


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self.current = start

    def __call__(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta) -> None:
        self.current = self.current + delta


@asynccontextmanager
async def _engine_fs(
    engine: str,
    tmp_path: FsPath,
    tag: str,
    *,
    log: bool = True,
    log_lifetime: timedelta | None = timedelta(days=90),
    clock: Callable[[], datetime] | None = None,
) -> AsyncGenerator[AsyncVirtualFileSystem, None]:
    if engine == "sqlite":
        storage: Any = SQLiteStorage(path=tmp_path / f"{tag}.db")
        fs = AsyncVirtualFileSystem(storage=storage, log=log, log_lifetime=log_lifetime)
        if clock is not None:
            fs._kernel_store.clock = clock
        try:
            yield fs
        finally:
            await fs.close()
        return

    async with server_storage("VFS_TEST_POSTGRES_URL") as pg:
        fs = AsyncVirtualFileSystem(storage=pg, log=log, log_lifetime=log_lifetime)
        if clock is not None:
            fs._kernel_store.clock = clock
        try:
            yield fs
        finally:
            await fs.close()


def _patch_server(monkeypatch: pytest.MonkeyPatch, factory: Callable[[Any], Server[Any]]) -> None:
    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        async with Client(factory(target), cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


def _echo_server(
    on_call: Callable[[dict[str, Any]], Any] | None = None,
    *,
    schema: dict[str, Any] | None = None,
) -> Server[Any]:
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name="act", input_schema=schema or {"type": "object", "properties": {"x": {"type": "string"}}}
                )
            ]
        )

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        args = params.arguments or {}
        if on_call is not None:
            res = on_call(args)
            if asyncio.iscoroutine(res):
                return await res
            return res
        return types.CallToolResult(content=[types.TextContent(type="text", text="done")])

    return Server("claim-srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)


async def _read_claims(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    claims = fs._kernel_store.tables.call_claims

    async def _q(tx: Any) -> list[dict[str, Any]]:
        res = await tx.execute(select(claims).order_by(claims.c.call_id))
        return [dict(row) for row in res.mappings().all()]

    return await fs._kernel_store.query(_q)


@pytest.mark.parametrize("engine", ENGINES)
async def test_the_columns_of_the_table(engine: str, tmp_path: FsPath) -> None:
    """vfs_call_claims holds the exact 11 columns, types, nullability, PK, and zero secondary indexes."""
    async with _engine_fs(engine, tmp_path, "cols") as fs:
        await fs._kernel_store.ensure_ready()
        table = fs._kernel_store.tables.call_claims
        assert table.name == "vfs_call_claims"
        assert [c.name for c in table.columns] == [
            "call_id",
            "claimed_at",
            "server",
            "tool",
            "actor",
            "actor_kind",
            "session_owner_id",
            "session_id",
            "answered_at",
            "exit_code",
            "error_kind",
        ]
        assert [c.name for c in table.primary_key.columns] == ["call_id"]
        assert not table.indexes
        assert {c.name for c in table.columns if not c.nullable} == {
            "call_id",
            "claimed_at",
            "server",
            "tool",
            "actor",
            "actor_kind",
        }
        assert isinstance(table.c.call_id.type, ULIDKey)
        assert isinstance(table.c.claimed_at.type, DateTime) and table.c.claimed_at.type.timezone is True
        assert isinstance(table.c.server.type, BytewiseString) and table.c.server.type.length == 64
        assert isinstance(table.c.tool.type, BytewiseString) and table.c.tool.type.length == 255
        assert isinstance(table.c.actor.type, BytewiseString) and table.c.actor.type.length == MAX_PRINCIPAL_ID_LENGTH
        assert isinstance(table.c.actor_kind.type, String) and table.c.actor_kind.type.length == 16
        assert (
            isinstance(table.c.session_owner_id.type, BytewiseString)
            and table.c.session_owner_id.type.length == MAX_PRINCIPAL_ID_LENGTH
        )
        assert (
            isinstance(table.c.session_id.type, BytewiseString) and table.c.session_id.type.length == MAX_LABEL_LENGTH
        )
        assert isinstance(table.c.answered_at.type, DateTime) and table.c.answered_at.type.timezone is True
        assert isinstance(table.c.exit_code.type, Integer)
        assert isinstance(table.c.error_kind.type, String) and table.c.error_kind.type.length == MAX_ERROR_KIND_LENGTH

        # Inspect live database table on both SQLite and Postgres.
        schema = fs._kernel_store.tables.call_claims.schema

        async def _inspect(tx: Any) -> tuple[list[str], list[str], dict[str, bool]]:
            conn = await tx.connection()

            def _sync(c: Any) -> tuple[list[str], list[str], dict[str, bool]]:
                insp = inspect(c)
                cols = insp.get_columns("vfs_call_claims", schema=schema)
                idxs = insp.get_indexes("vfs_call_claims", schema=schema)
                return (
                    [col["name"] for col in cols],
                    [idx["name"] for idx in idxs],
                    {col["name"]: bool(col["nullable"]) for col in cols},
                )

            return await conn.run_sync(_sync)

        db_cols, db_idxs, db_null = await fs._kernel_store.query(_inspect)
        assert db_cols == [c.name for c in table.columns]
        assert db_idxs == []
        for col in ("call_id", "claimed_at", "server", "tool", "actor", "actor_kind"):
            assert db_null[col] is False
        for col in ("session_owner_id", "session_id", "answered_at", "exit_code", "error_kind"):
            assert db_null[col] is True


@pytest.mark.parametrize("engine", ENGINES)
async def test_the_claim_is_committed_before_the_request_is_handed_on(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the server receives tools/call, the claim row is already committed and no store transaction is open."""
    observed: dict[str, Any] = {}

    async with _engine_fs(engine, tmp_path, "committed-first") as fs:

        async def on_call(_args: dict[str, Any]) -> types.CallToolResult:
            observed["writers_open"] = len(fs._kernel_store._writers)
            observed["rows_during_call"] = await _read_claims(fs)
            return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

        _patch_server(monkeypatch, lambda _t: _echo_server(on_call))
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        # The call log writes the grant's record behind the call: its flush is a writer of the same store.
        await fs._kernel_store.drain()

        run = await fs.exec("/mcp/srv/tools/act", ["--x", "hello"], authority=ANN)
        assert (run.success, run.exit_code) == (True, 0)
        assert observed["writers_open"] == 0
        assert len(observed["rows_during_call"]) == 1
        during = observed["rows_during_call"][0]
        assert during["server"] == "srv" and during["tool"] == "act"
        assert during["actor"] == "ann" and during["actor_kind"] == "user"
        assert during["answered_at"] is None and during["exit_code"] is None and during["error_kind"] is None

        after = await _read_claims(fs)
        assert len(after) == 1
        assert after[0]["answered_at"] is not None and after[0]["exit_code"] == 0 and after[0]["error_kind"] is None


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_claim_that_cannot_be_committed_sends_nothing(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A store that raises or an already-claimed call_id refuses with 126 and sends zero tools/call."""
    calls = 0

    def on_call(_args: dict[str, Any]) -> types.CallToolResult:
        nonlocal calls
        calls += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text="never")])

    _patch_server(monkeypatch, lambda _t: _echo_server(on_call))

    async with _engine_fs(engine, tmp_path, "commit-fail") as fs:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # 1. Store unreachable -> vfs.unavailable, 126, 0 calls.
        real_commit = fs._kernel_store.commit

        async def broken_commit(*_a: Any, **_kw: Any) -> Any:
            raise KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="disk down"))

        monkeypatch.setattr(fs._kernel_store, "commit", broken_commit)
        r_down = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_down.success, r_down.exit_code, calls) == (False, 126, 0)
        assert r_down.errors[0].kind is ErrorKind.unavailable

        # 2. Store schema mismatch -> vfs.unavailable.schema, 126, 0 calls.
        async def bad_schema(*_a: Any, **_kw: Any) -> Any:
            raise KernelStoreUnavailable(classified(ErrorKind.schema_mismatch, detail="wrong format"))

        monkeypatch.setattr(fs._kernel_store, "commit", bad_schema)
        r_schema = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_schema.success, r_schema.exit_code, calls) == (False, 126, 0)
        assert r_schema.errors[0].kind is ErrorKind.schema_mismatch

        # 3. Duplicate call_id -> vfs.conflict, 126, 0 calls.
        monkeypatch.setattr(fs._kernel_store, "commit", real_commit)
        fixed_id = ulid_at(datetime(2026, 12, 16, 12, 0, tzinfo=UTC))
        await commit_claim(
            fs._kernel_store,
            call_id=fixed_id,
            server="srv",
            tool="act",
            actor="ann",
            actor_kind="user",
            session_owner_id=None,
            session_id=None,
        )
        orig_begin = fs._call_log.begin

        def same_id_begin(*args: Any, **kwargs: Any) -> Any:
            call_obj, started, watch = orig_begin(*args, **kwargs)
            return (
                type(call_obj)(
                    call_id=fixed_id,
                    parent_call_id=call_obj.parent_call_id,
                    kernel=call_obj.kernel,
                    request_key=call_obj.request_key,
                ),
                started,
                watch,
            )

        monkeypatch.setattr(fs._call_log, "begin", same_id_begin)
        r_dup = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_dup.success, r_dup.exit_code, calls) == (False, 126, 0)
        assert r_dup.errors[0].kind is ErrorKind.conflict


async def test_every_caller_and_every_root_writes_a_claim(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    """System, anonymous, log=False, and InMemoryStorage each write a claim row."""
    _patch_server(monkeypatch, lambda _t: _echo_server())

    # 1 & 2: SQLite root with system and anonymous callers.
    fs_sql = AsyncVirtualFileSystem(storage=SQLiteStorage(path=tmp_path / "all.db"))
    try:
        await fs_sql.add_mcp("srv", "https://srv.example/mcp")
        await fs_sql.set_posture("/mcp/srv/tools", "contribute", authority=SYSTEM)
        assert (await fs_sql.exec("/mcp/srv/tools/act", authority=SYSTEM)).success
        assert (await fs_sql.exec("/mcp/srv/tools/act", authority=ANON)).success
        rows = await _read_claims(fs_sql)
        assert [(r["actor"], r["actor_kind"]) for r in rows] == [("system", "system"), ("anon", "anonymous")]
    finally:
        await fs_sql.close()

    # 3: log=False on SQLite touches store on first call and writes claim.
    fs_nolog = AsyncVirtualFileSystem(storage=SQLiteStorage(path=tmp_path / "nolog.db"), log=False)
    try:
        await fs_nolog.add_mcp("srv", "https://srv.example/mcp")
        await fs_nolog.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert fs_nolog._kernel_store.opened is False
        assert (await fs_nolog.exec("/mcp/srv/tools/act", authority=ANN)).success
        rows = await _read_claims(fs_nolog)
        assert len(rows) == 1 and rows[0]["actor"] == "ann" and rows[0]["answered_at"] is not None
    finally:
        await fs_nolog.close()

    # 4: InMemoryStorage writes claim in its in-memory store.
    fs_mem = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        await fs_mem.add_mcp("srv", "https://srv.example/mcp")
        await fs_mem.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert (await fs_mem.exec("/mcp/srv/tools/act", authority=ANN)).success
        rows = await _read_claims(fs_mem)
        assert len(rows) == 1 and rows[0]["actor"] == "ann"
    finally:
        await fs_mem.close()


@pytest.mark.parametrize("engine", ENGINES)
async def test_the_claim_and_the_call_log_row_share_an_id(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The claim's call_id equals the call log row's call_id for the same exec."""
    _patch_server(monkeypatch, lambda _t: _echo_server())

    async with _engine_fs(engine, tmp_path, "shared-id") as fs:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert (await fs.exec("/mcp/srv/tools/act", ["--x", "secret-val"], authority=ANN)).success
        await fs._kernel_store.drain()

        claims = await _read_claims(fs)
        calls_tbl = fs._kernel_store.tables.calls

        async def _q_calls(tx: Any) -> list[dict[str, Any]]:
            res = await tx.execute(select(calls_tbl).where(calls_tbl.c.verb == "exec"))
            return [dict(r) for r in res.mappings().all()]

        call_rows = await fs._kernel_store.query(_q_calls)
        assert len(claims) == 1 and len(call_rows) == 1
        assert claims[0]["call_id"] == call_rows[0]["call_id"]


async def test_a_claim_holds_no_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    """No argument name or value appears anywhere in vfs_call_claims."""
    _patch_server(monkeypatch, lambda _t: _echo_server())

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert (await fs.exec("/mcp/srv/tools/act", ["--x", "TOP_SECRET_VALUE"], authority=ANN)).success
        rows = await _read_claims(fs)
        assert len(rows) == 1
        assert "arguments" not in rows[0]
        assert "TOP_SECRET_VALUE" not in repr(rows[0])
    finally:
        await fs.close()


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_process_that_ends_after_the_send_leaves_a_claim_in_doubt(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the owner ends mid-call before a reply, a second fs on the same DB reads an unsettled claim."""
    entered = asyncio.Event()
    never = asyncio.Event()

    async def stall(_args: dict[str, Any]) -> types.CallToolResult:
        entered.set()
        await never.wait()
        return types.CallToolResult(content=[])

    _patch_server(monkeypatch, lambda _t: _echo_server(stall))

    db_path = tmp_path / "doubt.db"
    if engine == "sqlite":
        fs1 = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db_path))
        try:
            await fs1.add_mcp("srv", "https://srv.example/mcp")
            await fs1.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
            task = asyncio.create_task(fs1.exec("/mcp/srv/tools/act", authority=ANN))
            await entered.wait()
            await fs1.remove_mcp("srv")
            run = await task
            assert (run.success, run.exit_code) == (False, 1)
            assert run.errors[0].kind is ErrorKind.in_doubt
        finally:
            await fs1.close()

        fs2 = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db_path))
        try:
            rows = await _read_claims(fs2)
            assert len(rows) == 1
            assert rows[0]["answered_at"] is None and rows[0]["exit_code"] is None and rows[0]["error_kind"] is None
        finally:
            await fs2.close()
        return

    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, schema):
        fs1 = AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema=schema))
        try:
            await fs1.add_mcp("srv", "https://srv.example/mcp")
            await fs1.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
            task = asyncio.create_task(fs1.exec("/mcp/srv/tools/act", authority=ANN))
            await entered.wait()
            await fs1.remove_mcp("srv")
            run = await task
            assert (run.success, run.exit_code) == (False, 1)
            assert run.errors[0].kind is ErrorKind.in_doubt
        finally:
            await fs1.close()

        fs2 = AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema=schema))
        try:
            rows = await _read_claims(fs2)
            assert len(rows) == 1
            assert rows[0]["answered_at"] is None and rows[0]["exit_code"] is None and rows[0]["error_kind"] is None
        finally:
            await fs2.close()


async def test_a_failed_settle_is_a_warning_and_the_run_is_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If settling the claim fails, the Run is returned whole with the store's warning and claim stays in doubt."""
    _patch_server(monkeypatch, lambda _t: _echo_server())

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        async def failing_record_after(_fn: Any) -> Any:
            return classified(
                ErrorKind.unavailable,
                severity=Severity.warning,
                detail="the change is committed, and the kernel's record of it was not written: simulated",
            )

        monkeypatch.setattr(fs._kernel_store, "record_after", failing_record_after)
        run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (run.success, run.exit_code, run.stdout) == (True, 0, "done\n")
        assert len(run.errors) == 1 and run.errors[0].severity is Severity.warning
        assert run.errors[0].kind is ErrorKind.unavailable
        rows = await _read_claims(fs)
        assert len(rows) == 1 and rows[0]["answered_at"] is None
    finally:
        await fs.close()


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("log_enabled", [True, False], ids=["log-on", "log-off"])
async def test_destroy_removes_expired_claims_in_chunks(
    engine: str,
    log_enabled: bool,
    tmp_path: FsPath,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """destroy removes expired claims in DESTROY_CHUNK steps on a moved clock, with log=True and log=False."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    monkeypatch.setattr("vfs.kernel_store.destroy.DESTROY_CHUNK", 3)

    async with _engine_fs(
        engine,
        tmp_path,
        f"chunks-{log_enabled}",
        log=log_enabled,
        log_lifetime=timedelta(hours=1),
        clock=clock,
    ) as fs:
        for i in range(7):
            cid = ulid_at(start + timedelta(seconds=i))
            await commit_claim(
                fs._kernel_store,
                call_id=cid,
                server="srv",
                tool="act",
                actor="ann",
                actor_kind="user",
                session_owner_id=None,
                session_id=None,
            )
        clock.advance(timedelta(minutes=50))
        fresh_id = ulid_at(clock())
        await commit_claim(
            fs._kernel_store,
            call_id=fresh_id,
            server="srv",
            tool="act",
            actor="ann",
            actor_kind="user",
            session_owner_id=None,
            session_id=None,
        )
        # Advance past lifetime of first 7, while fresh_id is still within lifetime.
        clock.advance(timedelta(minutes=20))
        original = fs._kernel_store._destroyers["call_claims"]
        chunks: list[tuple[int, int]] = []

        async def counted(
            store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
        ) -> int:
            removed = await original(store, transaction, now, limit, cursor)
            chunks.append((limit, removed))
            return removed

        fs._kernel_store._destroyers["call_claims"] = counted
        assert (await fs.destroy(authority=SYSTEM)).success
        left = await _read_claims(fs)
        assert [r["call_id"] for r in left] == [fresh_id]
        assert chunks == [(3, 3), (3, 3), (3, 1), (3, 0)]


async def test_a_commit_that_did_not_answer_refuses_with_the_call_was_not_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In-doubt commit -> vfs.unavailable 126 'the call was not sent'; cancel -> CancelledError; timeout -> 124."""
    calls = 0

    def on_call(_args: dict[str, Any]) -> types.CallToolResult:
        nonlocal calls
        calls += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text="x")])

    _patch_server(monkeypatch, lambda _t: _echo_server(on_call))

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # 1. KernelStoreUnavailable(in_doubt) -> vfs.unavailable (never in_doubt), 126, "the call was not sent".
        async def in_doubt_commit(*_a: Any, **_kw: Any) -> Any:
            raise KernelStoreUnavailable(classified(ErrorKind.in_doubt, detail="lost ack"))

        monkeypatch.setattr(fs._kernel_store, "commit", in_doubt_commit)
        r_doubt = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_doubt.success, r_doubt.exit_code, calls) == (False, 126, 0)
        assert r_doubt.errors[0].kind is ErrorKind.unavailable
        assert "the call was not sent" in r_doubt.errors[0].message

        # 2. Caller cancelled during commit -> CancelledError propagates, 0 calls.
        started = asyncio.Event()
        hold = asyncio.Event()

        async def blocking_commit(*_a: Any, **_kw: Any) -> Any:
            started.set()
            await hold.wait()

        monkeypatch.setattr(fs._kernel_store, "commit", blocking_commit)
        task = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert calls == 0

        # 3. Deadline passes during commit -> vfs.timeout, 124, "the call was not sent", 0 calls.
        fs_short = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 50})
        try:
            await fs_short.add_mcp("srv", "https://srv.example/mcp")
            await fs_short.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
            monkeypatch.setattr(fs_short._kernel_store, "commit", blocking_commit)
            r_to = await fs_short.exec("/mcp/srv/tools/act", authority=ANN)
            assert (r_to.success, r_to.exit_code, calls) == (False, 124, 0)
            assert r_to.errors[0].kind is ErrorKind.timeout
            assert "the call was not sent" in r_to.errors[0].message
        finally:
            await fs_short.close()
    finally:
        await fs.close()


async def test_the_blocks_are_saved_before_the_claim_is_settled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Binary block write completes before settle_claim's record_after starts."""
    events: list[str] = []

    def img(_args: dict[str, Any]) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.ImageContent(type="image", data=base64.b64encode(b"img").decode(), mime_type="image/png")]
        )

    _patch_server(monkeypatch, lambda _t: _echo_server(img))

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        session = await fs.session("s1", principal="ann")

        real_write = fs.write
        real_record_after = fs._kernel_store.record_after

        async def spy_write(*args: Any, **kwargs: Any) -> Any:
            events.append("write_start")
            res = await real_write(*args, **kwargs)
            events.append("write_end")
            return res

        async def spy_record_after(fn: Any) -> Any:
            events.append("settle_start")
            res = await real_record_after(fn)
            events.append("settle_end")
            return res

        monkeypatch.setattr(fs, "write", spy_write)
        monkeypatch.setattr(fs._kernel_store, "record_after", spy_record_after)

        run = await session.exec("/mcp/srv/tools/act")
        assert run.success and len(run.saved) == 1
        assert events == ["write_start", "write_end", "settle_start", "settle_end"]
    finally:
        await fs.close()


async def test_a_closing_file_system_refuses_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """When current_call() is None or belongs to another kernel, the call is refused vfs.unavailable 126 unsent."""
    calls = 0

    def on_call(_args: dict[str, Any]) -> types.CallToolResult:
        nonlocal calls
        calls += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text="x")])

    _patch_server(monkeypatch, lambda _t: _echo_server(on_call))

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # Simulate closing kernel / absent call context.
        monkeypatch.setattr("vfs.mcp_servers.call.current_call", lambda: None)
        run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (run.success, run.exit_code, calls) == (False, 126, 0)
        assert run.errors[0].kind is ErrorKind.unavailable
    finally:
        await fs.close()


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_claim_is_removed_in_the_pass_that_removes_its_calls_row(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One destroy pass removes both expired claim and expired call-log row; log_lifetime=None removes none."""
    start = datetime(2026, 2, 1, 0, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    _patch_server(monkeypatch, lambda _t: _echo_server())

    async with _engine_fs(engine, tmp_path, "same-pass", log=True, log_lifetime=timedelta(hours=1), clock=clock) as fs:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).success
        await fs._kernel_store.drain()
        assert len(await _read_claims(fs)) == 1

        clock.advance(timedelta(hours=2))
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()
        assert await _read_claims(fs) == []
        calls_tbl = fs._kernel_store.tables.calls

        async def _exec_calls(tx: Any) -> list[Any]:
            return list((await tx.execute(select(calls_tbl.c.call_id).where(calls_tbl.c.verb == "exec"))).scalars())

        assert await fs._kernel_store.query(_exec_calls) == []

    # log_lifetime=None keeps claims forever.
    clock2 = _FakeClock(start)
    async with _engine_fs(engine, tmp_path, "forever", log=True, log_lifetime=None, clock=clock2) as fs_keep:
        await fs_keep.add_mcp("srv", "https://srv.example/mcp")
        await fs_keep.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        assert (await fs_keep.exec("/mcp/srv/tools/act", authority=ANN)).success
        clock2.advance(timedelta(days=3650))
        assert (await fs_keep.destroy(authority=SYSTEM)).success
        assert len(await _read_claims(fs_keep)) == 1


@pytest.mark.parametrize("engine", ENGINES)
async def test_the_claim_names_the_sessions_owner_and_id(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Principal session, audience session, and no-session calls record matching session_owner_id and session_id."""
    _patch_server(monkeypatch, lambda _t: _echo_server())

    async with _engine_fs(engine, tmp_path, "sess-label") as fs:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        await fs.grant("/mcp/srv/tools", "bob", "contribute", authority=SYSTEM)

        # 1. Principal session
        s_ann = await fs.session("solo-1", principal="ann")
        assert (await s_ann.exec("/mcp/srv/tools/act")).success

        # 2. Audience session
        s_room = await fs.session("room-1", audience=("ann", "bob"), actor="bot")
        assert (await s_room.exec("/mcp/srv/tools/act")).success

        # 3. Direct call (no session)
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).success

        rows = await _read_claims(fs)
        assert len(rows) == 3
        assert (rows[0]["session_owner_id"], rows[0]["session_id"]) == (s_ann.owner_id, "solo-1")
        assert (rows[1]["session_owner_id"], rows[1]["session_id"]) == (s_room.owner_id, "room-1")
        assert (rows[2]["session_owner_id"], rows[2]["session_id"]) == (None, None)


async def test_claims_destroyer_overflow_and_cursor_wrap() -> None:
    """claims_destroyer handles datetime underflow cleanly and wraps around when cursor.after passes older rows."""
    fs = AsyncVirtualFileSystem()
    try:
        store = fs._kernel_store
        await store.ensure_ready()
        early = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        cid_old = ulid_at(early)
        await commit_claim(
            store,
            call_id=cid_old,
            server="srv",
            tool="act",
            actor="ann",
            actor_kind="user",
            session_owner_id=None,
            session_id=None,
        )
        destroy = claims_destroyer(timedelta(days=10))

        # 1. datetime underflow -> returns 0 without deleting.
        async def _underflow(tx: Any) -> int:
            return await destroy(store, tx, datetime(1, 1, 2, tzinfo=UTC), 10, PassCursor())

        assert await store.commit(_underflow) == 0
        assert len(await _read_claims(fs)) == 1

        # 2. cursor.after past cid_old wraps around to find and delete cid_old.
        cursor = PassCursor()
        cursor.stage(ulid_at(early + timedelta(minutes=5)))
        cursor.promote()

        async def _wrap(tx: Any) -> int:
            return await destroy(store, tx, early + timedelta(days=20), 10, cursor)

        assert await store.commit(_wrap) == 1
        assert await _read_claims(fs) == []
    finally:
        await fs.close()
