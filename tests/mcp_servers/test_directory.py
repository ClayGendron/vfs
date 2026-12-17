"""Directory visibility, rights questions, road discovery, stale warnings, grep/glob/tree, and exec refusal."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.support.server_schemas import server_storage
from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, SQLiteStorage, policy, tool
from vfs import deadline as vfs_deadline
from vfs.mcp_servers.snapshot import ResourceReadResult, ServerSnapshot, build_snapshot, resource_id_of
from vfs.offload import MEASURE_OFFLOAD_ITEMS
from vfs.ops import GRANT_OPS
from vfs.results import ErrorKind, Rungs, Severity
from vfs.steps import ExecStep, ReadStep
from vfs.storage import TransportError
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path as FsPath

    from vfs.deadline import Deadline
    from vfs.ops import Op
    from vfs.paths import Path

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
ANON = Authority.anonymous()

ENGINES = [pytest.param("sqlite", id="sqlite"), pytest.param("postgres", marks=pytest.mark.postgres, id="postgres")]


@asynccontextmanager
async def _engine_fs(name: str, tmp_path: FsPath, tag: str = "dir") -> AsyncGenerator[AsyncVirtualFileSystem, None]:
    if name == "sqlite":
        storage = SQLiteStorage(path=tmp_path / f"{tag}.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield fs
        finally:
            await fs.close()
        return
    async with server_storage("VFS_TEST_POSTGRES_URL") as server:
        fs = AsyncVirtualFileSystem(storage=server)
        try:
            yield fs
        finally:
            await fs.close()


class FakeOwner:
    """In-memory stand-in for a connected server owner — imports no SDK."""

    def __init__(
        self,
        snapshot: ServerSnapshot,
        *,
        connected: bool = True,
        last_walk_failed: bool = False,
        bodies: dict[str, ResourceReadResult] | None = None,
    ) -> None:
        self._snapshot = snapshot
        self._connected = connected
        self._last_walk_failed = last_walk_failed
        self._bodies = bodies or {}
        self.refresh_calls = 0
        self.read_calls: list[str] = []

    @property
    def name(self) -> str:
        return self._snapshot.server

    @property
    def snapshot(self) -> ServerSnapshot:
        return self._snapshot

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def last_walk_failed(self) -> bool:
        return self._last_walk_failed

    @property
    def is_stale(self) -> bool:
        return (not self._connected) or self._last_walk_failed

    def maybe_refresh(self) -> None:
        self.refresh_calls += 1

    async def read_resource(self, uri: str, deadline: Deadline) -> ResourceReadResult:
        self.read_calls.append(uri)
        return self._bodies.get(
            uri,
            ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server refused the read"),
        )

    def signal_stop(self) -> None:
        pass

    async def stop(self, *, timeout: float) -> None:
        pass


def _maps_snapshot(name: str = "maps") -> ServerSnapshot:
    return build_snapshot(
        server=name,
        tools=(
            {
                "name": "geocode",
                "description": "Find coordinates for a place.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"query": {"type": "string", "description": "street or city"}},
                    "required": ["query"],
                },
            },
            {
                "name": "distance",
                "description": "Measure distance between two points.",
                "inputSchema": {"type": "object"},
            },
        ),
        resources=(
            {
                "uri": "maps://legend",
                "name": "legend",
                "mimeType": "text/plain",
                "size": 42,
                "description": "Map symbols reference",
            },
        ),
        templates=(
            {
                "uriTemplate": "maps://tile/{z}",
                "name": "tile",
                "description": "One map tile",
            },
        ),
        prompts=(
            {
                "name": "route",
                "description": "Plan a route between two places.",
                "arguments": [{"name": "origin", "required": True}],
            },
        ),
        taken_at=100.0,
        min_ttl_ms=0,
    )


def _install_fake(fs: AsyncVirtualFileSystem, owner: FakeOwner) -> None:
    cast("Any", fs._mcp.servers)[owner.name] = owner


@pytest.mark.parametrize("engine", ENGINES)
async def test_the_rows_at_each_rung(engine: str, tmp_path: FsPath) -> None:
    snap = _maps_snapshot()
    legend_id = resource_id_of("maps://legend")
    owner = FakeOwner(
        snap,
        bodies={
            "maps://legend": ResourceReadResult(
                text="legend body",
                mime_type="text/plain",
                size_bytes=len(b"legend body"),
            )
        },
    )
    async with _engine_fs(engine, tmp_path, "rungs") as fs:
        _install_fake(fs, owner)
        await fs.set_posture("/mcp", "none", authority=SYSTEM)

        tool_path = "/mcp/maps/tools/geocode"
        prompt_path = "/mcp/maps/prompts/route"
        index_path = "/mcp/maps/resources/index"
        res_path = f"/mcp/maps/resources/{legend_id}"

        # 1. System sees everything without grants; tools are executable at contribute while non-tools are not.
        for p in (tool_path, prompt_path, index_path, res_path):
            st = await fs.stat(p, authority=SYSTEM)
            assert st.success and st.one().executable is (p == tool_path)
            rd = await fs.read(p, authority=SYSTEM)
            assert rd.success and rd.one().content is not None

        # 2. Named caller below list -> not_found at path asked.
        for p in ("/mcp/maps", "/mcp/maps/tools", tool_path, prompt_path, index_path, res_path):
            st = await fs.stat(p, authority=ALICE)
            assert not st.success and st.errors[0].kind is ErrorKind.not_found and str(st.errors[0].path) == p
            rd = await fs.read(p, authority=ALICE)
            assert not rd.success and rd.errors[0].kind is ErrorKind.not_found and str(rd.errors[0].path) == p

        # 3. Named caller at list -> bare row on stat; read is permission_denied.
        await fs.grant("/mcp/maps", "alice", "list", authority=SYSTEM)
        for p in (tool_path, prompt_path, index_path, res_path):
            st = await fs.stat(p, authority=ALICE)
            assert st.success
            row = st.one()
            assert row.kind == "file" and row.populated == frozenset({"path", "kind"})
            rd = await fs.read(p, authority=ALICE)
            assert not rd.success and rd.errors[0].kind is ErrorKind.permission_denied
        for d in ("/mcp/maps", "/mcp/maps/tools", "/mcp/maps/resources", "/mcp/maps/prompts"):
            st = await fs.stat(d, authority=ALICE)
            assert st.success and st.one().kind == "directory" and st.one().populated == frozenset({"path", "kind"})

        # 4. Named caller at read -> full metadata (executable=False, can_write=False) and readable.
        await fs.grant("/mcp/maps", "alice", "read", authority=SYSTEM)
        for p in (tool_path, prompt_path, index_path, res_path):
            st = await fs.stat(
                p,
                columns=frozenset({"path", "kind", "size_bytes", "executable", "can_read", "can_write"}),
                authority=ALICE,
            )
            assert st.success
            row = st.one()
            assert row.executable is False and row.can_read is True and row.can_write is False
            rd = await fs.read(p, authority=ALICE)
            assert rd.success and rd.one().content is not None

        # 5. Anonymous below list -> unauthenticated.
        for p in ("/mcp", "/mcp/maps", "/mcp/maps/tools", tool_path, res_path):
            st = await fs.stat(p, authority=ANON)
            assert not st.success and st.errors[0].kind is ErrorKind.unauthenticated
            rd = await fs.read(p, authority=ANON)
            assert not rd.success and rd.errors[0].kind is ErrorKind.unauthenticated

        # 6. Anonymous at list on leaf -> bare row on stat, unauthenticated on read.
        await fs.set_posture(tool_path, "list", authority=SYSTEM)
        st_anon = await fs.stat(tool_path, authority=ANON)
        assert st_anon.success and st_anon.one().populated == frozenset({"path", "kind"})
        rd_anon = await fs.read(tool_path, authority=ANON)
        assert not rd_anon.success and rd_anon.errors[0].kind is ErrorKind.unauthenticated

        # 7. Anonymous at read on leaf -> full row & readable directly.
        await fs.set_posture(tool_path, "read", authority=SYSTEM)
        rd_anon_ok = await fs.read(tool_path, authority=ANON)
        assert rd_anon_ok.success and "runs on maps" in (rd_anon_ok.one().content or "")


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_hidden_server_answers_as_an_unconnected_name(engine: str, tmp_path: FsPath) -> None:
    async with _engine_fs(engine, tmp_path, "with") as fs_with, _engine_fs(engine, tmp_path, "without") as fs_without:
        # Install a hidden server that is ALSO down and whose snapshot is due.
        hidden_owner = FakeOwner(_maps_snapshot("secret"), connected=False, last_walk_failed=True)
        _install_fake(fs_with, hidden_owner)
        await fs_with.set_posture("/mcp", "none", authority=SYSTEM)
        await fs_without.set_posture("/mcp", "none", authority=SYSTEM)

        legend_id = resource_id_of("maps://legend")
        targets = (
            "/mcp",
            "/mcp/secret",
            "/mcp/secret/tools",
            "/mcp/secret/tools/geocode",
            "/mcp/secret/resources",
            "/mcp/secret/resources/index",
            f"/mcp/secret/resources/{legend_id}",
            "/mcp/secret/prompts",
            "/mcp/secret/prompts/route",
        )
        for caller in (ALICE, ANON):
            for path in targets:
                for op, kwargs in (
                    ("stat", {}),
                    ("ls", {}),
                    ("ls", {"limit": 5}),
                    ("tree", {}),
                    ("tree", {"limit": 5}),
                    ("read", {}),
                ):
                    a = await getattr(fs_with, op)(path, authority=caller, **kwargs)
                    b = await getattr(fs_without, op)(path, authority=caller, **kwargs)
                    assert a.rows == b.rows, (caller, op, path)
                    assert a.errors == b.errors, (caller, op, path)
                    assert a.next_after == b.next_after, (caller, op, path)

            for scope in ("/mcp", "/mcp/secret", "/mcp/secret/tools"):
                ga = await fs_with.glob("**", paths=(scope,), authority=caller)
                gb = await fs_without.glob("**", paths=(scope,), authority=caller)
                assert (ga.rows, ga.errors, ga.next_after) == (gb.rows, gb.errors, gb.next_after)
                gra = await fs_with.grep("place", paths=(scope,), authority=caller)
                grb = await fs_without.grep("place", paths=(scope,), authority=caller)
                assert (gra.rows, gra.errors) == (grb.rows, grb.errors)

        assert hidden_owner.refresh_calls == 0
        assert hidden_owner.read_calls == []


@pytest.mark.parametrize("engine", ENGINES)
async def test_one_granted_tool_shows_its_road_and_nothing_beside_it(engine: str, tmp_path: FsPath) -> None:
    async with _engine_fs(engine, tmp_path, "road") as fs:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/geocode", "alice", "read", authority=SYSTEM)

        assert (await fs.ls("/mcp", authority=ALICE)).paths == ("/mcp/maps",)
        assert (await fs.stat("/mcp/maps", authority=ALICE)).paths == ("/mcp/maps",)
        assert (await fs.ls("/mcp/maps", authority=ALICE)).paths == ("/mcp/maps/tools",)
        assert (await fs.stat("/mcp/maps/tools", authority=ALICE)).paths == ("/mcp/maps/tools",)
        assert (await fs.ls("/mcp/maps/tools", authority=ALICE)).paths == ("/mcp/maps/tools/geocode",)
        assert not (await fs.stat("/mcp/maps/prompts", authority=ALICE)).success
        assert not (await fs.stat("/mcp/maps/resources", authority=ALICE)).success
        assert not (await fs.stat("/mcp/maps/tools/distance", authority=ALICE)).success


async def test_the_rights_questions_are_counted() -> None:
    asked_batches: list[list[Path]] = []

    class CountingStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            asked_batches.append(list(paths))
            return await super().rungs_at(paths=paths, authority=authority)

    storage = CountingStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        # 20 servers, 5 tools each.
        for idx in range(20):
            snap = build_snapshot(
                server=f"srv_{idx:02d}",
                tools=tuple({"name": f"t{j}", "inputSchema": {"type": "object"}} for j in range(5)),
                resources=(),
                templates=(),
                prompts=(),
                taken_at=0.0,
                min_ttl_ms=0,
            )
            _install_fake(fs, FakeOwner(snap))

        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        # Grant alice list on 10 servers directly, and 1 tool on server 15.
        for idx in range(10):
            await fs.grant(f"/mcp/srv_{idx:02d}", "alice", "list", authority=SYSTEM)
        await fs.grant("/mcp/srv_15/tools/t0", "alice", "read", authority=SYSTEM)

        # 1. Point read of a leaf asks 1 question of 1 path.
        asked_batches.clear()
        rd = await fs.read("/mcp/srv_15/tools/t0", authority=ALICE)
        assert rd.success
        assert len(asked_batches) == 1 and len(asked_batches[0]) == 1

        # 2. ls /mcp with 20 servers asks the head + 80 dirs first, then only the leaves of the 10 undecided servers.
        asked_batches.clear()
        listed = await fs.ls("/mcp", authority=ALICE)
        assert listed.success and len(listed.paths) == 11
        assert len(asked_batches) == 2
        # First batch: head + 4 * 20 = 81 (or 80 dirs without head).
        assert len(asked_batches[0]) <= 81
        # Second batch: only the 10 undecided servers' leaves (10 * (5 tools + 1 index) = 60).
        assert len(asked_batches[1]) == 60

        # 3. stat of a server's directory by a caller with one granted tool asks at most 2 questions.
        asked_batches.clear()
        st = await fs.stat("/mcp/srv_15", authority=ALICE)
        assert st.success and st.paths == ("/mcp/srv_15",)
        assert len(asked_batches) == 2
        assert len(asked_batches[0]) == 4  # server + prompts + resources + tools

        # 4. System asks 0 questions.
        asked_batches.clear()
        assert (await fs.ls("/mcp", authority=SYSTEM)).success
        assert asked_batches == []

        # 5. ls /mcp with limit=10 over 300 servers where alice is granted ONLY the last -> at most 2 questions!
        fs._mcp.servers.clear()
        for idx in range(300):
            snap = build_snapshot(
                server=f"s{idx:03d}",
                tools=({"name": "ping", "inputSchema": {"type": "object"}},),
                resources=(),
                templates=(),
                prompts=(),
                taken_at=0.0,
                min_ttl_ms=0,
            )
            _install_fake(fs, FakeOwner(snap))
        await fs.grant("/mcp/s299/tools/ping", "alice", "read", authority=SYSTEM)

        asked_batches.clear()
        paged = await fs.ls("/mcp", limit=10, authority=ALICE)
        assert paged.success and paged.paths == ("/mcp/s299",)
        assert len(asked_batches) == 2
    finally:
        await fs.close()


async def test_an_incomplete_rights_answer_is_unavailable_beneath_mcp() -> None:
    class DroppingStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            answered = await super().rungs_at(paths=paths, authority=authority)
            assert answered.rungs is not None
            rungs = dict(answered.rungs)
            del rungs[next(iter(rungs))]
            return answered.model_copy(update={"rungs": rungs})

    fs = AsyncVirtualFileSystem(storage=DroppingStorage())
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        for answer in (
            await fs.ls("/mcp", authority=ALICE),
            await fs.stat("/mcp/maps/tools/geocode", authority=ALICE),
            await fs.read("/mcp/maps/tools/geocode", authority=ALICE),
            await fs.glob("*", paths=["/mcp"], authority=ALICE),
            await fs.exec("/mcp/maps/tools/geocode", authority=ALICE),
        ):
            assert not answer.success
            assert [(e.kind, e.message) for e in answer.errors] == [
                (ErrorKind.unavailable, "Unavailable: incomplete rungs_at response")
            ]
    finally:
        await fs.close()


async def test_a_server_that_is_down_is_listed_with_a_warning() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        down = FakeOwner(_maps_snapshot("maps"), connected=False)
        _install_fake(fs, down)
        listed = await fs.ls("/mcp/maps/tools", authority=SYSTEM)
        assert listed.success  # warning is non-fatal
        assert listed.paths == ("/mcp/maps/tools/distance", "/mcp/maps/tools/geocode")
        assert len(listed.errors) == 1
        assert listed.errors[0].severity is Severity.warning
    finally:
        await fs.close()


async def test_exec_beneath_the_head_is_unsupported_for_every_name() -> None:
    rungs_asked = 0
    policy_called = 0

    class SpyStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            nonlocal rungs_asked
            rungs_asked += 1
            return await super().rungs_at(paths=paths, authority=authority)

    @policy(name="spy")
    async def spy_policy(step: ExecStep) -> Decision:
        nonlocal policy_called
        policy_called += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=SpyStorage(), deny_ops={"exec"}, policies=(spy_policy,))
    try:
        owner = FakeOwner(_maps_snapshot("maps"))
        _install_fake(fs, owner)
        assert "exec" not in fs.capabilities()

        paths = (
            "/mcp",
            "/mcp/maps",
            "/mcp/maps/tools/geocode",
            "/mcp/unconnected/tools/anything",
        )
        for p in paths:
            answers = [await fs.exec(p, authority=who) for who in (SYSTEM, ALICE, ANON)]
            for ans in answers:
                assert not ans.success
                assert ans.exit_code == 126
                assert len(ans.errors) == 1
                assert ans.errors[0].kind is ErrorKind.unsupported
                assert str(ans.errors[0].path) == p
                assert "exec is disabled on this mount" in ans.errors[0].message
            assert answers[0] == answers[1] == answers[2]

        assert rungs_asked == 0
        assert policy_called == 0
        assert owner.refresh_calls == 0
        assert owner.read_calls == []
    finally:
        await fs.close()


async def test_grep_reads_manuals_and_never_a_body() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        owner = FakeOwner(
            _maps_snapshot("maps"),
            bodies={
                "maps://legend": ResourceReadResult(
                    text="SECRET_BODY_TOKEN",
                    mime_type="text/plain",
                    size_bytes=17,
                )
            },
        )
        _install_fake(fs, owner)
        hits = await fs.grep("coordinates", paths=("/mcp",), authority=SYSTEM)
        assert hits.success and hits.paths == ("/mcp/maps/tools/geocode",)
        index_hits = await fs.grep("maps://legend", paths=("/mcp",), authority=SYSTEM)
        assert index_hits.success and index_hits.paths == ("/mcp/maps/resources/index",)
        body_hits = await fs.grep("SECRET_BODY_TOKEN", paths=("/mcp",), authority=SYSTEM)
        assert body_hits.success and body_hits.paths == ()
        assert owner.read_calls == []
    finally:
        await fs.close()


async def test_tree_of_the_meta_root_stops_at_the_head() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        root_tree = await fs.tree("/", authority=SYSTEM)
        assert root_tree.success
        assert "/mcp" in root_tree.paths
        assert not any(p.startswith("/mcp/") for p in root_tree.paths)

        mcp_tree = await fs.tree("/mcp", authority=SYSTEM)
        assert mcp_tree.success
        assert "/mcp/maps" in mcp_tree.paths
        assert "/mcp/maps/tools/geocode" in mcp_tree.paths
    finally:
        await fs.close()


async def test_a_caller_with_no_name_is_shown_no_road() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.set_posture("/mcp/maps/tools/geocode", "read", authority=SYSTEM)

        for verb, path in (
            ("ls", "/mcp"),
            ("ls", "/mcp/maps"),
            ("ls", "/mcp/maps/tools"),
            ("stat", "/mcp/maps"),
            ("stat", "/mcp/maps/tools"),
        ):
            ans = await getattr(fs, verb)(path, authority=ANON)
            assert not ans.success and ans.errors[0].kind is ErrorKind.unauthenticated

        # The leaf itself is still directly reachable by its path.
        direct = await fs.read("/mcp/maps/tools/geocode", authority=ANON)
        assert direct.success and "runs on maps" in (direct.one().content or "")
    finally:
        await fs.close()


async def test_a_path_beneath_a_leaf() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)

        deeper = "/mcp/maps/tools/geocode/sub"
        # Named caller below list -> not_found at path asked.
        hidden = await fs.stat(deeper, authority=ALICE)
        assert not hidden.success and hidden.errors[0].kind is ErrorKind.not_found
        assert str(hidden.errors[0].path) == deeper

        # Anonymous below list -> unauthenticated at path asked.
        anon_hidden = await fs.stat(deeper, authority=ANON)
        assert not anon_hidden.success and anon_hidden.errors[0].kind is ErrorKind.unauthenticated

        # Named caller at list or above -> wrong_kind at the leaf.
        await fs.grant("/mcp/maps/tools/geocode", "alice", "list", authority=SYSTEM)
        wrong = await fs.stat(deeper, authority=ALICE)
        assert not wrong.success and wrong.errors[0].kind is ErrorKind.wrong_kind
        assert str(wrong.errors[0].path) == "/mcp/maps/tools/geocode"
        wrong_read = await fs.read(deeper, authority=ALICE)
        assert not wrong_read.success and wrong_read.errors[0].kind is ErrorKind.wrong_kind
        assert str(wrong_read.errors[0].path) == "/mcp/maps/tools/geocode"
    finally:
        await fs.close()


async def test_the_warning_of_a_server_that_is_down() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps"), connected=False))
        ans = await fs.ls("/mcp", authority=SYSTEM)
        assert ans.success and ans.paths == ("/mcp/maps",)
        assert len(ans.errors) == 1
        err = ans.errors[0]
        assert err.kind is ErrorKind.backend_unavailable
        assert err.severity is Severity.warning
        assert str(err.path) == "/mcp/maps"
        assert "the list shown for maps is the last one read; the server could not be reached" in err.message
    finally:
        await fs.close()


async def test_the_head_is_admitted_as_a_read_of_the_root() -> None:
    denied_paths: list[str] = []

    @policy(name="deny_mcp_read")
    async def deny_read(step: ReadStep) -> Decision:
        if step.path is not None and step.path.startswith("/mcp"):
            denied_paths.append(step.path)
            return Decision.deny("blocked by policy")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=(deny_read,))
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        # mounts() lists only root, never /mcp.
        assert [str(m.path) for m in fs.mounts()] == ["/"]
        # Policy denies reads beneath /mcp for named callers.
        blocked = await fs.read("/mcp/maps/tools/geocode", authority=ALICE)
        assert not blocked.success and blocked.errors[0].kind is ErrorKind.policy_denied
        assert denied_paths == ["/mcp/maps/tools/geocode"]

        # Inside a mount, /data/mcp is an ordinary absent path.
        await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
        ordinary = await fs.stat("/data/mcp", authority=SYSTEM)
        assert not ordinary.success and ordinary.errors[0].kind is ErrorKind.not_found

        # Root storage without grep capability refuses grep at /mcp as unsupported.
        class NoGrepStorage(InMemoryStorage):
            def capabilities(self) -> frozenset[Op]:
                return super().capabilities() - {"grep"}

        fs_nogrep = AsyncVirtualFileSystem(storage=NoGrepStorage())
        try:
            _install_fake(fs_nogrep, FakeOwner(_maps_snapshot("maps")))
            refused = await fs_nogrep.grep("place", paths=("/mcp",), authority=SYSTEM)
            assert not refused.success and refused.errors[0].kind is ErrorKind.unsupported
        finally:
            await fs_nogrep.close()
    finally:
        await fs.close()


async def test_glob_grep_and_search_at_and_above_the_head() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        assert (await fs.write(path="/note.txt", content="coordinates in a file", authority=SYSTEM)).success

        # glob scoped to /mcp finds rows under /mcp.
        scoped_glob = await fs.glob("**/geocode", paths=("/mcp",), authority=SYSTEM)
        assert scoped_glob.success and scoped_glob.paths == ("/mcp/maps/tools/geocode",)

        # glob and grep scoped to / or to nothing return no row at or beneath /mcp.
        for paths_arg in (None, ("/",)):
            g = await fs.glob("**", paths=paths_arg, authority=SYSTEM)
            assert g.success and not any(p == "/mcp" or p.startswith("/mcp/") for p in g.paths)
            gr = await fs.grep("coordinates", paths=paths_arg, authority=SYSTEM)
            assert gr.success and gr.paths == ("/note.txt",)

        # A search scoped to /mcp ranks the tool whose manual holds the word.
        sr = await fs.search("coordinates", paths=("/mcp",), authority=SYSTEM)
        assert sr.success and sr.paths == ("/mcp/maps/tools/geocode",)
    finally:
        await fs.close()


async def test_traverse_and_storage_rights_modes() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        # Single and batched traverse for system, named, and anonymous.
        assert (await fs.traverse("outbound", "/mcp", authority=SYSTEM)).success
        assert (await fs.traverse("outbound", "/mcp/maps/tools/geocode", authority=ALICE)).success
        assert (await fs.traverse("outbound", paths=("/mcp", "/mcp/maps"), authority=ALICE)).success
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        anon_refused = await fs.traverse("outbound", "/mcp", authority=ANON)
        assert not anon_refused.success and anon_refused.errors[0].kind is ErrorKind.unauthenticated
        anon_batch_refused = await fs.traverse("outbound", paths=("/mcp", "/mcp/maps"), authority=ANON)
        assert not anon_batch_refused.success and len(anon_batch_refused.errors) == 2

        await fs.set_posture("/mcp", "read", authority=SYSTEM)
        assert (await fs.traverse("outbound", "/mcp", authority=ANON)).success
        assert (await fs.traverse("outbound", paths=("/mcp", "/mcp/maps"), authority=ANON)).success
    finally:
        await fs.close()

    # Minimal StorageBackend proxy that does NOT implement SupportsRungsAt.
    class _DelegatingStorage:
        name = "delegating"
        description = "delegating test storage"

        def __init__(self, inner: InMemoryStorage, *, keep_grants: bool) -> None:
            self._inner = inner
            self._keep_grants = keep_grants

        def capabilities(self) -> frozenset[str]:
            caps = self._inner.capabilities()
            return caps if self._keep_grants else caps - GRANT_OPS

        async def stat(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.stat(*args, **kwargs)

        async def read(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.read(*args, **kwargs)

        async def ls(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.ls(*args, **kwargs)

        async def tree(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.tree(*args, **kwargs)

        async def glob(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.glob(*args, **kwargs)

        async def grep(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.grep(*args, **kwargs)

        async def search(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.search(*args, **kwargs)

        async def versions(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.versions(*args, **kwargs)

        async def traverse(self, *args: Any, **kwargs: Any) -> Any:
            return await self._inner.traverse(*args, **kwargs)

        async def close(self) -> None:
            await self._inner.close()

    # 1. Storage without SupportsRungsAt AND without GRANT_OPS (no_grants mode) grants read_write.
    fs_no_grants = AsyncVirtualFileSystem(storage=cast("Any", _DelegatingStorage(InMemoryStorage(), keep_grants=False)))
    try:
        _install_fake(fs_no_grants, FakeOwner(_maps_snapshot("maps")))
        res = await fs_no_grants.read("/mcp/maps/tools/geocode", authority=ALICE)
        assert res.success and "geocode" in (res.one().content or "")
    finally:
        await fs_no_grants.close()

    # 2. Storage declaring GRANT_OPS without SupportsRungsAt refuses with vfs.unsupported.
    fs_unreadable = AsyncVirtualFileSystem(storage=cast("Any", _DelegatingStorage(InMemoryStorage(), keep_grants=True)))
    try:
        _install_fake(fs_unreadable, FakeOwner(_maps_snapshot("maps")))
        for ans in (
            await fs_unreadable.ls("/mcp", authority=ALICE),
            await fs_unreadable.traverse("outbound", paths=("/mcp", "/mcp/maps"), authority=ALICE),
            await fs_unreadable.glob("**", paths=("/mcp",), authority=ALICE),
            await fs_unreadable.grep("place", paths=("/mcp",), authority=ALICE),
            await fs_unreadable.search("place", paths=("/mcp",), authority=ALICE),
        ):
            assert not ans.success and ans.errors[0].kind is ErrorKind.unsupported
    finally:
        await fs_unreadable.close()

    # 3. TransportError and failed Rungs from rungs_at propagate refusals cleanly.
    mode = ["transport"]

    class FailingRungsStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            if mode[0] == "transport":
                raise TransportError("wire lost")
            if mode[0] == "failed_empty":
                return Rungs(ops=("rungs_at",), rungs=None, errors=[])
            return await super().rungs_at(paths=paths, authority=authority)

    fs_fail = AsyncVirtualFileSystem(storage=FailingRungsStorage())
    try:
        _install_fake(fs_fail, FakeOwner(_maps_snapshot("maps")))
        t_err = await fs_fail.ls("/mcp", authority=ALICE)
        assert not t_err.success and t_err.errors[0].kind is ErrorKind.backend_unavailable
        mode[0] = "failed_empty"
        f_err = await fs_fail.ls("/mcp", authority=ALICE)
        assert not f_err.success and f_err.errors[0].kind is ErrorKind.unavailable
    finally:
        await fs_fail.close()


async def test_batches_mixed_views_budgets_ceilings_and_versions() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        bin_id = resource_id_of("maps://legend")
        stale_owner = FakeOwner(
            _maps_snapshot("maps"),
            connected=False,
            bodies={
                "maps://legend": ResourceReadResult(
                    data=b"0123456789", mime_type="application/octet-stream", size_bytes=10
                )
            },
        )
        _install_fake(fs, stale_owner)

        @tool(name="ping")
        def _ping() -> str:
            """Ping tool."""
            return "pong"

        fs.add_tool(_ping)

        # Batched read over two stale server paths deduplicates the stale warning.
        batch_read = await fs.read(
            paths=("/mcp/maps/tools/geocode", "/mcp/maps/prompts/route"),
            authority=SYSTEM,
        )
        assert batch_read.success and len(batch_read.rows) == 2
        stale_warnings = [
            e for e in batch_read.errors if e.severity is Severity.warning and e.kind is ErrorKind.backend_unavailable
        ]
        assert len(stale_warnings) == 1

        # Batched read with read_budget stops and emits a truncated warning (for text, bytes, and non-content columns).
        with vfs_deadline.read_budget(15):
            capped = await fs.read(
                paths=(f"/mcp/maps/resources/{bin_id}", "/mcp/maps/tools/geocode", "/mcp/maps/prompts/route"),
                authority=SYSTEM,
            )
            assert any(e.kind is ErrorKind.truncated and e.severity is Severity.warning for e in capped.errors)
            assert len(capped.rows) == 1

        # Columns without content/data charge 0 bytes against read_budget.
        with vfs_deadline.read_budget(100):
            meta_only = await fs.read(
                paths=("/mcp/maps/tools/geocode", "/mcp/maps/prompts/route"),
                columns=frozenset({"path", "size_bytes"}),
                authority=SYSTEM,
            )
            assert meta_only.success and len(meta_only.rows) == 2

        # Batched ls with row_ceiling caps rows and warns once.
        with vfs_deadline.row_ceiling(2):
            capped_ls = await fs.ls(paths=("/mcp/maps", "/mcp/maps/tools", "/mcp/maps/prompts"), authority=SYSTEM)
            assert len(capped_ls.rows) == 2
            assert any(e.kind is ErrorKind.truncated and e.severity is Severity.warning for e in capped_ls.errors)

        # Batched versions and single versions/version= on dirs and leaves.
        assert not (await fs.versions(paths=("/mcp", "/mcp/maps/tools/geocode"), authority=SYSTEM)).success
        assert not (await fs.versions("/mcp/maps", authority=SYSTEM)).success
        assert not (await fs.versions("/mcp/maps/tools", authority=SYSTEM)).success
        assert not (await fs.versions("/mcp/maps/tools/geocode", authority=SYSTEM)).success
        assert not (await fs.read("/mcp/maps", authority=SYSTEM)).success
        assert not (await fs.read("/mcp/maps/tools", authority=SYSTEM)).success
        assert not (await fs.read("/mcp/maps/tools/geocode", version=1, authority=SYSTEM)).success

        # Ranged manual read and list-rung caller columns (can_read=False, can_write=False).
        ranged_manual = await fs.read("/mcp/maps/tools/geocode", range=(0, 7), authority=SYSTEM)
        assert ranged_manual.success and ranged_manual.one().content == "geocode"
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/geocode", "alice", "list", authority=SYSTEM)
        list_stat = await fs.stat(
            "/mcp/maps/tools/geocode", columns=frozenset({"path", "can_read", "can_write"}), authority=ALICE
        )
        assert list_stat.success and list_stat.one().can_read is False and list_stat.one().can_write is False

        # Unknown subdir leaf falls through _find_leaf cleanly to not_found.
        assert not (await fs.stat("/mcp/maps/bogus/leaf", authority=SYSTEM)).success

        # Mixed /mcp + /bin batches and fanouts in both orders.
        mixed_batch_1 = await fs.stat(paths=("/mcp/maps/tools/geocode", "/bin/ping"), authority=SYSTEM)
        mixed_batch_2 = await fs.stat(paths=("/bin/ping", "/mcp/maps/tools/geocode"), authority=SYSTEM)
        assert mixed_batch_1.success and set(mixed_batch_1.paths) == {"/mcp/maps/tools/geocode", "/bin/ping"}
        assert mixed_batch_2.success and set(mixed_batch_2.paths) == {"/mcp/maps/tools/geocode", "/bin/ping"}

        mixed_glob = await fs.glob("**", paths=("/mcp/maps/tools", "/bin"), max_count=2, authority=SYSTEM)
        assert mixed_glob.success and len(mixed_glob.rows) == 2
        mixed_glob_all = await fs.glob("**", paths=("/bin", "/mcp/maps/tools"), authority=SYSTEM)
        assert mixed_glob_all.success and "/mcp/maps/tools/geocode" in mixed_glob_all.paths
        mixed_grep = await fs.grep("ping|geocode", paths=("/mcp/maps/tools", "/bin"), authority=SYSTEM)
        assert mixed_grep.success and set(mixed_grep.paths) == {"/mcp/maps/tools/geocode", "/bin/ping"}
        mixed_search = await fs.search("geocode", paths=("/mcp/maps", "/bin"), authority=SYSTEM)
        assert mixed_search.success
    finally:
        await fs.close()


async def test_tree_ls_pagination_depths_ceilings_and_anonymous_roads() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        # 1. Server with 265 tools (exceeds MCP_SLICE=256) and empty prompts subdir + stale server.
        many_tools = tuple({"name": f"t_{i:03d}", "inputSchema": {"type": "object"}} for i in range(265))
        big_snap = build_snapshot(
            server="big",
            tools=many_tools,
            resources=(),
            templates=(),
            prompts=(),
            taken_at=0.0,
            min_ttl_ms=0,
        )
        big_owner = FakeOwner(big_snap, connected=False)
        _install_fake(fs, big_owner)

        # Empty subdir ls as system triggers maybe_refresh.
        before = big_owner.refresh_calls
        empty_ls = await fs.ls("/mcp/big/prompts", authority=SYSTEM)
        assert empty_ls.success and empty_ls.paths == ()
        assert big_owner.refresh_calls == before + 1

        # Paged subdir ls past slice1 into rest (need_for_page) and road check past granted leaf (need_for_road).
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/big/tools/t_000", "alice", "list", authority=SYSTEM)
        await fs.grant("/mcp/big/tools/t_264", "alice", "list", authority=SYSTEM)
        page1 = await fs.ls("/mcp/big/tools", limit=1, authority=ALICE)
        assert page1.success and page1.paths == ("/mcp/big/tools/t_000",) and page1.next_after == "/mcp/big/tools/t_000"
        page2 = await fs.ls("/mcp/big/tools", after=page1.next_after, limit=1, authority=ALICE)
        assert page2.success and page2.paths == ("/mcp/big/tools/t_264",) and page2.next_after is None
        # After past the last visible leaf still proves the road via `earlier` and returns empty page (not not_found).
        page3 = await fs.ls("/mcp/big/tools", after="/mcp/big/tools/t_264", limit=1, authority=ALICE)
        assert page3.success and page3.paths == ()

        # Row ceiling on unpaged ls /mcp, ls /mcp/big/tools, and tree /mcp.
        with vfs_deadline.row_ceiling(2):
            ls_tools_cap = await fs.ls("/mcp/big/tools", authority=SYSTEM)
            assert len(ls_tools_cap.rows) == 2
            assert any(e.kind is ErrorKind.truncated for e in ls_tools_cap.errors)
            tree_cap = await fs.tree("/mcp", authority=SYSTEM)
            assert len(tree_cap.rows) == 2
            assert any(e.kind is ErrorKind.truncated for e in tree_cap.errors)
            assert any(
                e.severity is Severity.warning and e.kind is ErrorKind.backend_unavailable for e in tree_cap.errors
            )

        # tree /mcp max_depth=2 and /mcp/<server> max_depth=1 when one subdir is open and another has only a leaf grant.
        await fs.grant("/mcp/big/prompts", "alice", "list", authority=SYSTEM)
        t_head_d2 = await fs.tree("/mcp", max_depth=2, authority=ALICE)
        assert "/mcp/big" in t_head_d2.paths
        assert "/mcp/big/prompts" in t_head_d2.paths
        assert "/mcp/big/tools" in t_head_d2.paths
        assert "/mcp/big/resources" not in t_head_d2.paths
        assert "/mcp/big/tools/t_000" not in t_head_d2.paths

        t_srv_d1 = await fs.tree("/mcp/big", max_depth=1, authority=ALICE)
        assert set(t_srv_d1.paths) == {"/mcp/big/prompts", "/mcp/big/tools"}
        t_srv_d2 = await fs.tree("/mcp/big", max_depth=2, authority=ALICE)
        assert "/mcp/big/tools/t_000" in t_srv_d2.paths

        # Anonymous tree & ls head with 265 servers: head open list, only last server open list, closed subdir skipped.
        fs2 = AsyncVirtualFileSystem()
        try:
            for i in range(265):
                _install_fake(fs2, FakeOwner(_maps_snapshot(f"s_{i:03d}")))
            await fs2.set_posture("/mcp", "list", authority=SYSTEM)
            for i in range(264):
                await fs2.set_posture(f"/mcp/s_{i:03d}", "none", authority=SYSTEM)
            await fs2.set_posture("/mcp/s_264", "list", authority=SYSTEM)
            await fs2.set_posture("/mcp/s_264/prompts", "none", authority=SYSTEM)

            anon_ls = await fs2.ls("/mcp", limit=5, authority=ANON)
            assert anon_ls.success and anon_ls.paths == ("/mcp/s_264",)
            anon_tree_head = await fs2.tree("/mcp", authority=ANON)
            assert anon_tree_head.success and "/mcp/s_264/tools/geocode" in anon_tree_head.paths
            assert "/mcp/s_264/prompts" not in anon_tree_head.paths
            assert "/mcp/s_000" not in anon_tree_head.paths
            anon_tree_srv = await fs2.tree("/mcp/s_264", authority=ANON)
            assert anon_tree_srv.success and "/mcp/s_264/tools/geocode" in anon_tree_srv.paths
            assert "/mcp/s_264/prompts" not in anon_tree_srv.paths
            anon_glob_head = await fs2.glob("**", paths=("/mcp",), authority=ANON)
            assert anon_glob_head.success and "/mcp/s_264/tools/geocode" in anon_glob_head.paths
            assert "/mcp/s_264/prompts" not in anon_glob_head.paths

            # Named ls /mcp with limit=2 when first 3 servers are already visible avoids Q2.
            for i in range(5):
                await fs2.grant(f"/mcp/s_{i:03d}", "alice", "list", authority=SYSTEM)
            fast_page = await fs2.ls("/mcp", limit=2, authority=ALICE)
            assert fast_page.success and fast_page.paths == ("/mcp/s_000", "/mcp/s_001")
            assert fast_page.next_after == "/mcp/s_001"
            with vfs_deadline.row_ceiling(2):
                head_cap = await fs2.ls("/mcp", authority=SYSTEM)
                assert len(head_cap.rows) == 2 and any(e.kind is ErrorKind.truncated for e in head_cap.errors)
        finally:
            await fs2.close()
    finally:
        await fs.close()


async def test_glob_grep_and_search_roots_options_offload_and_wall_truncation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = AsyncVirtualFileSystem()
    try:
        many_tools = tuple(
            {"name": f"tool_{i:03d}", "description": f"needle item {i}", "inputSchema": {"type": "object"}}
            for i in range(MEASURE_OFFLOAD_ITEMS + 5)
        )
        big_snap = build_snapshot(
            server="maps",
            tools=many_tools,
            resources=({"uri": "maps://doc", "name": "doc", "mimeType": "text/plain"},),
            templates=(),
            prompts=({"name": "route", "description": "needle prompt"},),
            taken_at=0.0,
            min_ttl_ms=0,
        )
        owner = FakeOwner(big_snap, connected=False)
        _install_fake(fs, owner)
        res_id = resource_id_of("maps://doc")

        # glob root variants: server, subdir, unknown subdir, leaf, deeper, missing, hidden, anonymous.
        g_srv = await fs.glob("**/tool_000", paths=("/mcp/maps",), kind="file", authority=SYSTEM)
        assert g_srv.success and g_srv.paths == ("/mcp/maps/tools/tool_000",)
        g_sub = await fs.glob("tool_00*", paths=("/mcp/maps/tools",), limit=2, authority=SYSTEM)
        assert g_sub.success and len(g_sub.rows) == 2 and g_sub.next_after == "/mcp/maps/tools/tool_001"
        g_leaf = await fs.glob("tool_000", paths=("/mcp/maps/tools/tool_000",), authority=SYSTEM)
        assert g_leaf.success and g_leaf.paths == ("/mcp/maps/tools/tool_000",)
        g_bad_roots = await fs.glob(
            "**",
            paths=("/mcp/missing", "/mcp/maps/bogus", "/mcp/maps/tools/tool_000/deeper"),
            limit=5,
            authority=SYSTEM,
        )
        assert not g_bad_roots.success and len(g_bad_roots.errors) == 3
        with vfs_deadline.row_ceiling(2):
            g_cap = await fs.glob("**", paths=("/mcp/maps/tools",), authority=SYSTEM)
            assert len(g_cap.rows) == 2 and any(e.kind is ErrorKind.truncated for e in g_cap.errors)

        # Hidden server/subdir/leaf roots and anonymous roots on glob/grep/search.
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        for bad_root in ("/mcp/maps", "/mcp/maps/tools", "/mcp/maps/tools/tool_000"):
            assert not (await fs.glob("**", paths=(bad_root,), authority=ALICE)).success
            assert not (await fs.grep("needle", paths=(bad_root,), authority=ALICE)).success
            assert not (await fs.search("needle", paths=(bad_root,), authority=ALICE)).success
            anon_g = await fs.glob("**", paths=(bad_root,), authority=ANON)
            assert not anon_g.success and anon_g.errors[0].kind is ErrorKind.unauthenticated
        assert not (await fs.glob("**", paths=("/mcp",), authority=ANON)).success
        assert not (await fs.glob("**", paths=("/mcp/missing",), authority=ANON)).success
        assert not (await fs.search("needle", paths=("/mcp/maps/tools/tool_000/deeper",), authority=SYSTEM)).success

        # Anonymous grep directly on an open subdir succeeds even when server dir is closed, and closed subdir skips.
        await fs.set_posture("/mcp/maps/tools", "read", authority=SYSTEM)
        anon_sub_grep = await fs.grep("needle item 0", paths=("/mcp/maps/tools",), authority=ANON)
        assert anon_sub_grep.success and "/mcp/maps/tools/tool_000" in anon_sub_grep.paths
        await fs.set_posture("/mcp", "read", authority=SYSTEM)
        await fs.set_posture("/mcp/maps", "none", authority=SYSTEM)
        anon_head_grep = await fs.grep("needle", paths=("/mcp",), authority=ANON)
        assert anon_head_grep.success and anon_head_grep.paths == ()
        await fs.set_posture("/mcp/maps", "read", authority=SYSTEM)
        await fs.set_posture("/mcp/maps/prompts", "none", authority=SYSTEM)
        anon_srv_grep = await fs.grep("needle prompt", paths=("/mcp/maps",), authority=ANON)
        assert anon_srv_grep.success and anon_srv_grep.paths == ()

        # grep options: invalid regex, count/files output modes, content column, globs filter, offload, leaf root.
        bad_re = await fs.grep("[unclosed", paths=("/mcp/maps",), authority=SYSTEM)
        assert not bad_re.success and bad_re.errors[0].kind is ErrorKind.invalid

        count_grep = await fs.grep("needle item 0", paths=("/mcp/maps/tools",), output_mode="count", authority=SYSTEM)
        assert count_grep.success and count_grep.one().count == 1
        files_grep = await fs.grep(
            "needle",
            paths=("/mcp/maps/tools/tool_000",),
            globs=("tool_*",),
            output_mode="files",
            authority=SYSTEM,
        )
        assert files_grep.success and files_grep.paths == ("/mcp/maps/tools/tool_000",)
        empty_filter = await fs.grep("needle", paths=("/mcp/maps/tools",), globs=("nomatch*",), authority=SYSTEM)
        assert empty_filter.success and empty_filter.paths == ()
        content_grep = await fs.grep(
            "needle item 0",
            paths=("/mcp/maps/tools/tool_000",),
            columns=frozenset({"path", "content"}),
            authority=SYSTEM,
        )
        assert content_grep.success and "needle item 0" in (content_grep.one().content or "")
        # Grep over resource leaf skips without reading body.
        res_grep = await fs.grep("anything", paths=(f"/mcp/maps/resources/{res_id}",), authority=SYSTEM)
        assert res_grep.success and res_grep.paths == () and owner.read_calls == []
        # Offloaded grep over >= MEASURE_OFFLOAD_ITEMS manuals succeeds and attaches stale warning.
        offloaded = await fs.grep("needle item", paths=("/mcp/maps/tools",), authority=SYSTEM)
        assert offloaded.success and len(offloaded.rows) == MEASURE_OFFLOAD_ITEMS + 5
        assert any(e.severity is Severity.warning and e.kind is ErrorKind.backend_unavailable for e in offloaded.errors)

        # Wall-time truncation in glob and grep (both gate filtering and match_texts).
        monkeypatch.setattr(vfs_deadline, "WALL_TIME_BUDGET", -1.0)
        g_wall = await fs.glob("**", paths=("/mcp/maps/tools",), authority=SYSTEM)
        assert any(e.kind is ErrorKind.truncated for e in g_wall.errors)
        gr_wall = await fs.grep("needle", paths=("/mcp/maps/tools",), globs=("tool_*",), authority=SYSTEM)
        assert any(e.kind is ErrorKind.truncated for e in gr_wall.errors)
    finally:
        await fs.close()


async def test_batch_reads_use_at_most_two_rungs_at_questions_and_one_snapshot() -> None:
    asked_batches: list[list[Path]] = []

    class CountingStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            asked_batches.append(list(paths))
            return await super().rungs_at(paths=paths, authority=authority)

    snap = build_snapshot(
        server="maps",
        tools=tuple({"name": f"t{idx:02d}", "inputSchema": {"type": "object"}} for idx in range(50)),
        resources=({"uri": "maps://doc", "name": "doc"},),
        templates=(),
        prompts=({"name": "p0"},),
        taken_at=0.0,
        min_ttl_ms=0,
    )
    owner = FakeOwner(
        snap,
        connected=False,
        bodies={
            "maps://doc": ResourceReadResult(text="doc body", mime_type="text/plain", size_bytes=8),
        },
    )
    fs = AsyncVirtualFileSystem(storage=CountingStorage())
    try:
        _install_fake(fs, owner)
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools", "alice", "read", authority=SYSTEM)

        # 1. 50-path leaf batch stat asks exactly 1 rungs_at question!
        leaf_paths = tuple(f"/mcp/maps/tools/t{idx:02d}" for idx in range(50))
        asked_batches.clear()
        st = await fs.stat(paths=leaf_paths, authority=ALICE)
        assert st.success and len(st.rows) == 50
        assert len(asked_batches) == 1
        assert len(asked_batches[0]) == 50
        # Stale warning is deduplicated to one warning per server.
        stale_warns = [e for e in st.errors if e.severity is Severity.warning]
        assert len(stale_warns) == 1

        # 2. 50-path leaf batch read also asks 1 rungs_at question.
        asked_batches.clear()
        rd = await fs.read(paths=leaf_paths, authority=ALICE)
        assert rd.success and len(rd.rows) == 50
        assert len(asked_batches) == 1

        # 3. Mixed batch with server dir + subdir + head + missing + deeper + versions/ls uses <= 2 questions.
        asked_batches.clear()
        mixed_stat = await fs.stat(
            paths=(
                "/mcp",
                "/mcp/maps",
                "/mcp/maps/tools",
                "/mcp/maps/prompts",
                "/mcp/maps/badsub",
                "/mcp/unknown",
                "/mcp/unknown/tools/x",
                "/mcp/maps/tools/t00/extra",
            ),
            authority=ALICE,
        )
        assert len(asked_batches) <= 2
        assert "/mcp" in mixed_stat.paths
        assert "/mcp/maps" in mixed_stat.paths
        assert "/mcp/maps/tools" in mixed_stat.paths
        assert any(e.kind is ErrorKind.wrong_kind and str(e.path) == "/mcp/maps/tools/t00" for e in mixed_stat.errors)
        assert any(e.kind is ErrorKind.not_found and str(e.path) == "/mcp/maps/prompts" for e in mixed_stat.errors)

        # 4. Batch ls covering head, server dir, subdir, and leaf with road discovery (<= 2 questions).
        await fs.revoke("/mcp/maps/tools", "alice", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/t00", "alice", "read", authority=SYSTEM)
        asked_batches.clear()
        mixed_ls = await fs.ls(
            paths=("/mcp", "/mcp/maps", "/mcp/maps/tools", "/mcp/maps/tools/t00"),
            authority=ALICE,
        )
        assert len(asked_batches) <= 2
        assert "/mcp/maps" in mixed_ls.paths
        assert "/mcp/maps/tools" in mixed_ls.paths
        assert "/mcp/maps/tools/t00" in mixed_ls.paths

        # 5. Batch stat & read for anonymous and batch versions / wrong_kind / resource read error / missing version.
        asked_batches.clear()
        anon_batch = await fs.stat(
            paths=("/mcp", "/mcp/maps", "/mcp/maps/tools", "/mcp/maps/badsub", "/mcp/missing", "/mcp/maps/tools/t00"),
            authority=ANON,
        )
        assert len(asked_batches) == 1
        assert all(e.kind is ErrorKind.unauthenticated for e in anon_batch.errors)

        await fs.grant("/mcp/maps", "alice", "list", authority=SYSTEM)
        batch_rd_err = await fs.read(
            paths=("/mcp", "/mcp/maps", "/mcp/maps/tools", "/mcp/maps/tools/t01", "/mcp/maps/tools/t00"),
            authority=ALICE,
        )
        assert any(e.kind is ErrorKind.wrong_kind and str(e.path) == "/mcp" for e in batch_rd_err.errors)
        assert any(e.kind is ErrorKind.wrong_kind and str(e.path) == "/mcp/maps" for e in batch_rd_err.errors)
        assert any(e.kind is ErrorKind.wrong_kind and str(e.path) == "/mcp/maps/tools" for e in batch_rd_err.errors)
        assert any(
            e.kind is ErrorKind.permission_denied and str(e.path) == "/mcp/maps/tools/t01" for e in batch_rd_err.errors
        )
        assert "/mcp/maps/tools/t00" in batch_rd_err.paths

        res_path = f"/mcp/maps/resources/{resource_id_of('maps://doc')}"
        batch_res_rd = await fs.read(paths=(res_path, "/mcp/maps/tools/t00"), authority=SYSTEM)
        assert batch_res_rd.success and {str(r.path): r.content for r in batch_res_rd.rows}[res_path] == "doc body"
        owner._bodies.clear()
        batch_res_fail = await fs.read(paths=(res_path,), authority=SYSTEM)
        assert not batch_res_fail.success and batch_res_fail.errors[0].kind is ErrorKind.backend_unavailable

        batch_vers = await fs.versions(paths=("/mcp/maps/tools/t00", "/mcp/maps"), authority=SYSTEM)
        assert not batch_vers.success
        assert [e.kind for e in batch_vers.errors] == [ErrorKind.not_found, ErrorKind.wrong_kind]

        # Batch ls with anonymous on head + server + subdir.
        await fs.set_posture("/mcp", "list", authority=SYSTEM)
        anon_ls_batch = await fs.ls(paths=("/mcp", "/mcp/maps", "/mcp/maps/tools"), authority=ANON)
        assert (
            anon_ls_batch.success
            and "/mcp/maps" in anon_ls_batch.paths
            and "/mcp/maps/tools/t00" in anon_ls_batch.paths
        )

        # Batch stat of hidden server subdir when named caller has only deep grant triggers Q2 road discovery.
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.revoke("/mcp/maps", "alice", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/t00", "alice", "list", authority=SYSTEM)
        asked_batches.clear()
        road_batch = await fs.stat(paths=("/mcp/maps", "/mcp/maps/tools"), authority=ALICE)
        assert road_batch.success and road_batch.paths == ("/mcp/maps", "/mcp/maps/tools")
        assert len(asked_batches) == 2

        # Batch ls on hidden server root for named caller with no grants returns not_found.
        await fs.revoke("/mcp/maps/tools/t00", "alice", authority=SYSTEM)
        hidden_batch = await fs.ls(paths=("/mcp/maps", "/mcp/maps/tools", "/mcp/maps/tools/t00"), authority=ALICE)
        assert not hidden_batch.success and all(e.kind is ErrorKind.not_found for e in hidden_batch.errors)
    finally:
        await fs.close()


async def test_locate_under_mcp_routes_through_mcp_rights() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/geocode", "alice", "read", authority=SYSTEM)

        loc_tool = await fs.locate("/mcp/maps/tools/geocode", exists=True, authority=ALICE)
        assert (loc_tool.exists, loc_tool.kind, loc_tool.note) == (True, "file", None)

        loc_srv = await fs.locate("/mcp/maps", exists=True, authority=ALICE)
        assert (loc_srv.exists, loc_srv.kind, loc_srv.note) == (True, "directory", None)

        loc_hidden = await fs.locate("/mcp/maps/tools/distance", exists=True, authority=ALICE)
        assert (loc_hidden.exists, loc_hidden.kind, loc_hidden.note) == (False, None, None)

        loc_anon = await fs.locate("/mcp", exists=True, authority=ANON)
        assert loc_anon.exists is None and loc_anon.note is not None

        loc_anon_tool = await fs.locate("/mcp/maps/tools/geocode", exists=True, authority=ANON)
        assert loc_anon_tool.exists is None and loc_anon_tool.note is not None
    finally:
        await fs.close()


async def test_anonymous_deeper_leaf_path_does_not_leak_existence() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        # Open posture ONLY at the 5-segment paths beneath existing, missing, and unconnected leaves.
        for deep in (
            "/mcp/maps/tools/geocode/sub",
            "/mcp/maps/tools/missing/sub",
            "/mcp/unconnected/tools/geocode/sub",
        ):
            await fs.set_posture(deep, "read", authority=SYSTEM)
            st = await fs.stat(deep, authority=ANON)
            assert not st.success and st.errors[0].kind is ErrorKind.unauthenticated, deep
            gr = await fs.glob("**", paths=(deep,), authority=ANON)
            assert not gr.success and gr.errors[0].kind is ErrorKind.unauthenticated, deep
            tr = await fs.traverse("outbound", deep, authority=ANON)
            assert not tr.success and tr.errors[0].kind is ErrorKind.unauthenticated, deep
    finally:
        await fs.close()


async def test_anonymous_fanout_sibling_roots_and_search_root_only_questions() -> None:
    asked_batches: list[list[Path]] = []

    class CountingStorage(InMemoryStorage):
        async def rungs_at(self, *, paths: Any, authority: Authority | None = None) -> Any:
            asked_batches.append(list(paths))
            return await super().rungs_at(paths=paths, authority=authority)

    fs = AsyncVirtualFileSystem(storage=CountingStorage())
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.set_posture("/mcp/maps/tools", "read", authority=SYSTEM)

        # Anonymous mixed glob/grep with blocked /mcp and authorized sibling /mcp/maps/tools returns sibling hits!
        g = await fs.glob("**", paths=("/mcp", "/mcp/maps/tools"), authority=ANON)
        assert any(e.kind is ErrorKind.unauthenticated and str(e.path) == "/mcp" for e in g.errors)
        assert "/mcp/maps/tools/geocode" in g.paths

        gr = await fs.grep("coordinates", paths=("/mcp", "/mcp/maps/tools"), authority=ANON)
        assert any(e.kind is ErrorKind.unauthenticated and str(e.path) == "/mcp" for e in gr.errors)
        assert gr.paths == ("/mcp/maps/tools/geocode",)

        # search on /mcp asks a named caller one question, of the tools; an anonymous refusal asks only root seams.
        asked_batches.clear()
        sr_alice = await fs.search("coordinates", paths=("/mcp",), authority=ALICE)
        assert sr_alice.success and sr_alice.paths == ("/mcp/maps/tools/geocode",)
        assert len(asked_batches) == 1

        asked_batches.clear()
        sr_anon = await fs.search("coordinates", paths=("/mcp", "/mcp/maps"), authority=ANON)
        assert not sr_anon.success and all(e.kind is ErrorKind.unauthenticated for e in sr_anon.errors)
        assert len(asked_batches) == 1 and len(asked_batches[0]) == 2

        # search on server/subdir root by named caller with deep grant discovers road cleanly.
        await fs.grant("/mcp/maps/tools/geocode", "alice", "read", authority=SYSTEM)
        sr_road = await fs.search("coordinates", paths=("/mcp/maps", "/mcp/maps/tools"), authority=ALICE)
        assert sr_road.success and sr_road.paths == ("/mcp/maps/tools/geocode",)
    finally:
        await fs.close()


async def test_mixed_mcp_and_bin_views_enforce_row_ceiling_and_sequential_read_budget() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))

        @tool(name="alpha")
        def alpha_tool() -> str:
            """Alpha tool body."""
            return "a"

        @tool(name="beta")
        def beta_tool() -> str:
            """Beta tool body."""
            return "b"

        fs.add_tool(alpha_tool)
        fs.add_tool(beta_tool)

        # 1. Mixed /mcp + /bin glob obeys row_ceiling both when each half caps (2) and when only the merge caps (4).
        with vfs_deadline.row_ceiling(2):
            mixed_glob = await fs.glob("**", paths=("/mcp/maps/tools", "/bin"), authority=SYSTEM)
            assert len(mixed_glob.rows) == 2
            assert sum(1 for e in mixed_glob.errors if e.kind is ErrorKind.truncated) == 1
        # /bin also lists the words vfs ships, so the ceiling that only the merge crosses is /bin's own count.
        in_bin = len((await fs.glob("**", paths=("/bin",), authority=SYSTEM)).rows)
        with vfs_deadline.row_ceiling(in_bin):
            merged_glob = await fs.glob("**", paths=("/mcp/maps/tools", "/bin"), authority=SYSTEM)
            assert len(merged_glob.rows) == in_bin
            assert sum(1 for e in merged_glob.errors if e.kind is ErrorKind.truncated) == 1

        # 2. Mixed /mcp + /bin batch ls obeys row_ceiling, where each half caps (2) and where only the merge does.
        with vfs_deadline.row_ceiling(2):
            mixed_ls = await fs.ls(paths=("/mcp/maps/tools", "/bin"), authority=SYSTEM)
            assert len(mixed_ls.rows) == 2
            assert sum(1 for e in mixed_ls.errors if e.kind is ErrorKind.truncated) == 1
        with vfs_deadline.row_ceiling(in_bin):
            merged_ls = await fs.ls(paths=("/mcp/maps/tools", "/bin"), authority=SYSTEM)
            assert len(merged_ls.rows) == in_bin
            assert sum(1 for e in merged_ls.errors if e.kind is ErrorKind.truncated) == 1

        # 3. Mixed /mcp + /bin batch read obeys read_budget sequentially and skips the second view once truncated.
        with vfs_deadline.read_budget(1):
            mixed_rd = await fs.read(paths=("/mcp/maps/tools/geocode", "/bin/alpha"), authority=SYSTEM)
            assert mixed_rd.paths == ("/mcp/maps/tools/geocode",)
            assert sum(1 for e in mixed_rd.errors if e.kind is ErrorKind.truncated) == 1
        with vfs_deadline.read_budget(1):
            early_stop = await fs.read(
                paths=("/mcp/maps/tools/geocode", "/mcp/maps/tools/distance", "/bin/alpha"),
                authority=SYSTEM,
            )
            assert early_stop.paths == ("/mcp/maps/tools/geocode",)
            assert sum(1 for e in early_stop.errors if e.kind is ErrorKind.truncated) == 1
        with vfs_deadline.read_budget(10_000):
            mixed_rd_ok = await fs.read(paths=("/mcp/maps/tools/geocode", "/bin/alpha"), authority=SYSTEM)
            assert mixed_rd_ok.success and len(mixed_rd_ok.rows) == 2
    finally:
        await fs.close()


async def test_one_deadline_bounds_a_batched_read_of_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    uris = [f"maps://r{idx}" for idx in range(5)]
    handed: list[Deadline] = []

    class SlowOwner(FakeOwner):
        async def read_resource(self, uri: str, deadline: Deadline) -> ResourceReadResult:
            handed.append(deadline)
            now[0] += 12.0
            return await super().read_resource(uri, deadline)

    snap = build_snapshot(
        server="maps",
        tools=(),
        resources=tuple({"uri": u, "name": f"r{idx}"} for idx, u in enumerate(uris)),
        templates=(),
        prompts=(),
        taken_at=0.0,
        min_ttl_ms=0,
    )
    bodies = {u: ResourceReadResult(text="x", mime_type="text/plain", size_bytes=1) for u in uris}
    owner = SlowOwner(snap, bodies=bodies)
    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, owner)
        faces = [f"/mcp/maps/resources/{resource_id_of(u)}" for u in uris]
        res = await fs.read(paths=faces, authority=SYSTEM)

        # Fetches start at +0, +12 and +24 s of one 30 s bound; the rest are answered timed out, unsent.
        assert owner.read_calls == uris[:3]
        assert len({id(d) for d in handed}) == 1
        assert handed[0].at == 1030.0
        assert res.paths == tuple(faces[:3])
        timed_out = [e for e in res.errors if e.kind is ErrorKind.timeout]
        assert [e.path for e in timed_out] == faces[3:]
    finally:
        await fs.close()


@pytest.mark.slow
async def test_point_batched_and_fanout_routes_agree_on_what_each_caller_sees() -> None:
    rid = resource_id_of("maps://legend")
    callers = {"system": SYSTEM, "anonymous": ANON}
    callers |= {name: Authority.of(Principal(name)) for name in ("alice", "bob", "carol", "dave", "erin", "nobody")}
    paths = [
        "/mcp",
        "/mcp/maps",
        "/mcp/maps/tools",
        "/mcp/maps/resources",
        "/mcp/maps/templates",
        "/mcp/maps/prompts",
        "/mcp/maps/tools/geocode",
        "/mcp/maps/tools/distance",
        "/mcp/maps/tools/geocode/x",
        f"/mcp/maps/resources/{rid}",
        "/mcp/maps/resources/index",
        "/mcp/maps/nope",
        "/mcp/maps/nope/x",
        "/mcp/maps/tools/missing",
        "/mcp/ghost/tools/x",
        "/mcp/ghost",
    ]

    def errors_at(res: Any, path: str) -> list[tuple[str, str]]:
        return sorted(
            (e.kind.value, str(e.path)) for e in res.errors if str(e.path) == path and e.severity is Severity.error
        )

    def rows_at(res: Any, path: str, op: str) -> list[str]:
        if op == "ls":
            return sorted(str(row.path) for row in res.rows if str(row.path).rsplit("/", 1)[0] == path)
        return sorted(str(row.path) for row in res.rows if str(row.path) == path)

    fs = AsyncVirtualFileSystem()
    try:
        _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools/geocode", "alice", "read", authority=SYSTEM)
        await fs.grant("/mcp/maps/resources", "bob", "list", authority=SYSTEM)
        await fs.grant("/mcp/maps", "carol", "list", authority=SYSTEM)
        await fs.grant("/mcp/maps/tools", "dave", "read", authority=SYSTEM)
        await fs.grant(f"/mcp/maps/resources/{rid}", "erin", "read", authority=SYSTEM)
        differences: list[str] = []
        for label, who in callers.items():
            for path in paths:
                for op in ("stat", "read", "ls"):
                    point = await getattr(fs, op)(path, authority=who)
                    other = "/mcp/maps/tools" if path == "/mcp/maps/prompts" else "/mcp/maps/prompts"
                    batch = await getattr(fs, op)(paths=[path, other], authority=who)
                    seen_point = (rows_at(point, path, op), errors_at(point, path))
                    if seen_point != (rows_at(batch, path, op), errors_at(batch, path)):
                        differences.append(f"{label} {op} {path}: point and batch differ")
                stat = await fs.stat(path, authority=who)
                glob_root = await fs.glob("x", paths=[path], authority=who)
                if sorted((e.kind, e.path) for e in stat.errors if e.severity is Severity.error) != sorted(
                    (e.kind, e.path) for e in glob_root.errors if e.severity is Severity.error
                ):
                    differences.append(f"{label} {path}: stat and a glob root differ")
            for root in ("/mcp", "/mcp/maps", "/mcp/maps/tools", "/mcp/maps/resources"):
                tree = await fs.tree(root, authority=who)
                globbed = await fs.glob("**", paths=[root], authority=who)
                if sorted(tree.paths) != sorted(p for p in globbed.paths if p != root):
                    differences.append(f"{label} {root}: tree and glob differ")
        assert differences == []
    finally:
        await fs.close()
