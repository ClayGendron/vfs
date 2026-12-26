"""Identity through the router: absence is anonymous by name, the default
is a named privilege, storage always receives an authority, the control
plane runs as the system actor, and the session is sugar over the funnel."""

from __future__ import annotations

import ast
import inspect
import logging
import pathlib
import re
from typing import TYPE_CHECKING, Any

import pytest

import vfs.authority
from tests.support.base_doubles import RecorderFS, RecorderStorage
from tests.support.integrity_contract import plant_rewrite
from tests.support.statements import recorded
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Change, Entry, EntryRow
from vfs.ops import ACCEPT_BODY_SYSTEM_ONLY, ALL_OPS, Op
from vfs.paths import Path
from vfs.results import ANSWERS, ErrorKind, Rows
from vfs.session import AsyncSession
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import Session, VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import Callable

ALICE = Authority.of(Principal("alice"))
SYSTEM = Authority.system()
ANON = Authority.anonymous()

# The smallest well-formed call per verb — enough to pass the param gate.
CALLS: dict[Op, dict[str, Any]] = {
    "read": {"path": "/f.txt"},
    "stat": {"path": "/f.txt"},
    "versions": {"path": "/f.txt"},
    "ls": {"path": "/"},
    "tree": {"path": "/"},
    "write": {"path": "/f.txt", "content": "x"},
    "edit": {"path": "/f.txt", "old": "a", "new": "b"},
    "delete": {"path": "/f.txt"},
    "restore": {"path": "/f.txt"},
    "destroy": {},
    "accept_body": {"path": "/f.txt"},
    "mkdir": {"path": "/d"},
    "mkedge": {"source": "/a.py", "target": "/b.py", "edge_type": "ref"},
    "rmedge": {"source": "/a.py", "target": "/b.py", "edge_type": "ref"},
    "move": {"src": "/a", "dest": "/b"},
    "copy": {"src": "/a", "dest": "/b"},
    "chmod": {"path": "/f.txt", "executable": True},
    "glob": {"pattern": "*"},
    "grep": {"pattern": "x"},
    "search": {"query": "x"},
    "traverse": {"method": "outbound", "path": "/f.txt"},
    "exec": {"path": "/t"},
    "grant": {"path": "/d", "principal": "bob", "level": "read"},
    "revoke": {"path": "/d", "principal": "bob"},
    "grants": {"path": "/d"},
    "set_posture": {"path": "/d", "posture": "read"},
    "add_member": {"group": "group:eng", "member": "bob"},
    "remove_member": {"group": "group:eng", "member": "bob"},
}


def seen(storage: RecorderStorage) -> list[tuple[str, Authority | None]]:
    """Each recorded call paired with the authority it arrived under."""
    return [(op, authority) for (op, _), authority in zip(storage.calls, storage.authorities, strict=True)]


class RecordingMemory(InMemoryStorage):
    """A real in-memory backend that notes the authority behind the admin verbs."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[tuple[str, Authority | None]] = []

    async def stat(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[EntryRow]:
        self.seen.append(("stat", authority))
        return await super().stat(authority=authority, **kwargs)

    async def ls(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[EntryRow]:
        self.seen.append(("ls", authority))
        return await super().ls(authority=authority, **kwargs)

    async def mkdir(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Change]:
        self.seen.append(("mkdir", authority))
        return await super().mkdir(authority=authority, **kwargs)

    async def delete(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Change]:
        self.seen.append(("delete", authority))
        return await super().delete(authority=authority, **kwargs)


def test_the_call_table_covers_every_op() -> None:
    assert set(CALLS) == ALL_OPS


# ---------------------------------------------------------------------------
# Absence is a name
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", sorted(ALL_OPS))
async def test_a_verb_with_no_authority_and_no_default_runs_as_anonymous(op: Op) -> None:
    # Nobody in particular still has a name: storage sees the anonymous
    # authority, never a blank, and the call is not refused here — a
    # mount whose posture wants a name is the one that refuses.
    # accept_body alone is reserved to Authority.system() at the router.
    fs = RecorderFS()
    result = await getattr(fs, op)(**CALLS[op])
    if op == "accept_body":
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.permission_denied]
        assert result.errors[0].path is None
        assert seen(fs.backend) == []
        return
    assert result.success is True
    assert seen(fs.backend) and all(authority == ANON for _op, authority in seen(fs.backend))


async def test_garbage_is_still_refused_first() -> None:
    result = await RecorderFS().read("/f.txt", columns=123)  # ty: ignore[invalid-argument-type]
    assert result.errors[0].kind is ErrorKind.invalid


async def test_a_non_authority_value_is_invalid_not_unauthenticated() -> None:
    result = await RecorderFS().read("/f.txt", authority="alice")  # ty: ignore[invalid-argument-type]
    assert result.errors[0].kind is ErrorKind.invalid
    assert "must be an Authority" in result.errors[0].message


async def test_unauthenticated_is_its_own_kind_beside_permission_denied() -> None:
    assert ErrorKind.unauthenticated.value == "vfs.unauthenticated"
    assert ErrorKind.unauthenticated is not ErrorKind.permission_denied


# ---------------------------------------------------------------------------
# Storage always receives an authority
# ---------------------------------------------------------------------------


async def test_the_default_authority_reaches_storage() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM)
    assert (await fs.read("/f.txt")).success is True
    assert seen(storage) == [("read", SYSTEM)]


async def test_an_explicit_authority_beats_the_default() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM)
    await fs.read("/f.txt", authority=ALICE)
    assert seen(storage) == [("read", ALICE)]


def test_a_system_default_is_warned_of_once_when_the_file_system_is_made(caplog: pytest.LogCaptureFixture) -> None:
    # The sync face builds one kernel, so it warns once too, never twice.
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=SYSTEM)
        with VirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM):
            pass
    warnings = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert [record.name for record in warnings] == ["vfs.authority", "vfs.authority"]


def test_a_kernel_that_cannot_be_made_warns_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"), pytest.raises(ValueError):
        AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=SYSTEM, deny_ops={"read"})
    assert caplog.records == []


async def test_locate_that_asks_no_storage_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    fs = RecorderFS(default_authority=SYSTEM)
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        await fs.locate("/f.txt")
    assert caplog.records == []


@pytest.mark.parametrize("default", [None, ALICE, ANON], ids=["none", "alice", "anon"])
def test_no_other_default_warns(default: Authority | None, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=default)
    assert caplog.records == []


async def test_each_call_that_falls_back_to_the_default_logs_at_debug_and_no_body(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
    secret = "the body of a file, which no log record carries"
    caplog.clear()  # the warning as the kernel is made is the test above's
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        assert (await fs.write(path="/f.txt", content=secret)).success is True
        assert (await fs.read("/f.txt", authority=ALICE)).success is True
    [record] = caplog.records
    assert record.levelno == logging.DEBUG and "write" in record.getMessage()
    assert secret not in record.getMessage()


async def test_the_authority_is_threaded_not_cached() -> None:
    # Two calls, two authorities: each dispatch carries its own value.
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    bob = Authority.of(Principal("bob"))
    await fs.read("/f.txt", authority=ALICE)
    await fs.read("/f.txt", authority=bob)
    assert seen(storage) == [("read", ALICE), ("read", bob)]


_NEEDS_A_NAME = "write request_key needs a named caller: the anonymous caller is shared by everyone"


async def test_a_keyed_call_needs_a_named_caller(caplog: pytest.LogCaptureFixture) -> None:
    """Breaks if the anonymous test is dropped from the gate, or reads the default the way ``caller_for`` logs it."""
    bare = RecorderStorage(replay=True)
    over_alice = RecorderStorage(replay=True)
    refusals = (
        (bare, RecorderFS(bare).write(path="/f.txt", content="x", request_key="k")),
        (
            over_alice,
            RecorderFS(over_alice, default_authority=ALICE).write(
                path="/f.txt", content="x", request_key="k", authority=ANON
            ),
        ),
        (bare, RecorderFS(bare).write([], request_key="k")),
    )
    for storage, call in refusals:
        caplog.clear()
        with caplog.at_level(logging.DEBUG, logger="vfs.authority"):
            result = await call
        [error] = result.errors
        assert (error.kind, error.path) == (ErrorKind.invalid, None)
        assert error.message.endswith(f": {_NEEDS_A_NAME}")
        assert storage.calls == []
        assert caplog.records == []
    for default, authority, expected in ((None, ALICE, ALICE), (ALICE, None, ALICE), (None, SYSTEM, SYSTEM)):
        storage = RecorderStorage(replay=True)
        result = await RecorderFS(storage, default_authority=default).write(
            path="/f.txt", content="x", request_key="k", authority=authority
        )
        assert result.success is True
        assert seen(storage) == [("write", expected)]
    storage = RecorderStorage(replay=True)
    fs = RecorderFS(storage)
    session = await fs.session(authority=ALICE)
    assert (await session.write(path="/f.txt", content="x", request_key="k")).success is True
    assert seen(storage) == [("write", ALICE)]
    # Without a key, the anonymous calls run as they always have.
    for unkeyed in (RecorderFS(storage).write(path="/f.txt", content="x"), RecorderFS(storage).write([])):
        assert (await unkeyed).success is True
    assert seen(storage)[1:] == [("write", ANON)]


# ---------------------------------------------------------------------------
# A declared owner
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("owner", ["*", "anon", "system", "group:eng", "", "   "])
@pytest.mark.parametrize("authority", [SYSTEM, ALICE, None], ids=["system", "alice", "none"])
async def test_a_reserved_owner_refuses_the_whole_write_before_any_storage(
    owner: str, authority: Authority | None
) -> None:
    fs = RecorderFS()
    entries = [
        Entry(path=Path("/ok.txt"), content="a"),
        Entry(path=Path("/f.txt"), content="a", owner_id=owner),
    ]
    result = await fs.write(entries=entries, authority=authority)
    assert result.success is False
    [error] = result.errors
    assert (error.kind, error.path) == (ErrorKind.invalid, "/f.txt")
    assert repr(owner) in error.message
    assert fs.calls == []


async def test_any_other_declared_owner_reaches_the_storage() -> None:
    fs = RecorderFS()
    entry = Entry(path=Path("/f.txt"), content="a", owner_id="carol")
    assert (await fs.write(entries=[entry], authority=SYSTEM)).success is True
    [(op, kwargs)] = fs.calls
    assert op == "write" and [e.owner_id for e in kwargs["entries"]] == ["carol"]


async def test_a_mount_change_makes_its_directory_as_the_caller_and_does_its_own_work_as_the_system_actor() -> None:
    # The caller makes the mount-point directory, as their own mkdir would. The check of the mount
    # point and the delete of its directory are the kernel's own work, whoever the caller is.
    storage = RecordingMemory()
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=ALICE)
    # Warm the one-time root shadowed-row probe before measuring mount-change calls.
    await fs.stat("/", authority=SYSTEM)
    storage.seen.clear()
    await fs.add_mount(RecorderStorage(name="child"), "/m", parents=True)
    await fs.remove_mount("/m")
    assert set(storage.seen) == {("mkdir", ALICE), ("stat", SYSTEM), ("ls", SYSTEM), ("delete", SYSTEM)}
    await fs.close()


async def test_locate_probes_existence_as_the_caller_not_the_system() -> None:
    # A caller must not learn through locate that a row it cannot see
    # exists: the probe runs as the caller, else the default, else anonymous.
    storage = RecordingMemory()
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=ALICE)
    # Warm the one-time root shadowed-row probe before measuring locate calls.
    await fs.stat("/", authority=SYSTEM)
    storage.seen.clear()
    bob = Authority.of(Principal("bob"))
    await fs.locate("/x", exists=True, authority=bob)
    await fs.locate_edge("/x", "/y", exists=True)
    await fs.locate("/x")
    assert storage.seen == [("stat", bob), ("stat", ALICE), ("stat", ALICE)]
    await fs.close()


# ---------------------------------------------------------------------------
# The session facade
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", sorted(ALL_OPS))
async def test_a_session_verb_is_the_direct_call_with_the_authority_filled_in(op: Op) -> None:
    direct_storage, session_storage = RecorderStorage(), RecorderStorage()
    direct = AsyncVirtualFileSystem(storage=direct_storage)
    routed = AsyncVirtualFileSystem(storage=session_storage)
    expected = await getattr(direct, op)(**CALLS[op], authority=ALICE)
    s = await routed.session("c", authority=ALICE)
    assert s.authority == ALICE and s.id == "c"
    result = await getattr(s, op)(**CALLS[op])
    assert result == expected
    assert seen(session_storage) == seen(direct_storage)
    assert all(authority == ALICE for _op, authority in seen(session_storage))


@pytest.mark.parametrize("op", sorted(ALL_OPS))
def test_session_verbs_take_no_identity_argument(op: Op) -> None:
    # The session signature is the verb's, minus the authority and the vids a session fills in itself,
    # so the two surfaces cannot drift apart silently.
    fs_params = dict(inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters)
    session_params = dict(inspect.signature(getattr(AsyncSession, op)).parameters)
    withheld = {"authority", "if_vid", "if_vids", "if_dest_vid", "if_dest_vids"}
    assert withheld.isdisjoint(session_params)
    fs_params = {name: param for name, param in fs_params.items() if name not in withheld}
    assert [(n, p.kind, p.default) for n, p in fs_params.items()] == [
        (n, p.kind, p.default) for n, p in session_params.items()
    ]


@pytest.mark.parametrize("face", [AsyncSession, Session])
def test_a_session_cannot_reach_a_mount(face: type) -> None:
    # A mount carries its storage, and reaching the storage would go around permissions.
    # A session is the verbs, cli, its turns, its fork, its authority, its name and its people.
    public = {name for name in dir(face) if not name.startswith("_")}
    turns = {"fork", "parent", "rewind", "start_turn", "turn", "turns"}
    assert public == ALL_OPS | turns | {"audience", "authority", "cli", "id", "owner_id", "temp_path", "write_guard"}
    facts = {"authority": "Authority", "id": "str", "owner_id": "str", "audience": f"{face.__name__}Audience"}
    facts |= {"temp_path": "str | None", "write_guard": "bool"}
    facts |= {"rewind": "Rewind", "start_turn": "Turn", "turn": "Turn | None", "turns": "TurnPage"}
    facts |= {"fork": face.__name__, "parent": "SessionParent | None"}
    for name in sorted(public):
        member = inspect.getattr_static(face, name)
        returns = inspect.signature(member.fget if isinstance(member, property) else member).return_annotation
        # A verb answers with the type the table of answers names for it, and nothing wider.
        expected = ANSWERS[name].__name__ if name in ANSWERS else facts[name]
        assert returns == expected, name
    lifecycle = {"close", "closed", "__enter__", "__exit__", "__aenter__", "__aexit__"}
    assert lifecycle.isdisjoint(dir(face))


async def test_a_session_needs_no_default_on_the_filesystem() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    s = await fs.session(authority=ALICE)
    assert (await s.ls("/")).success is True
    assert seen(storage) == [("ls", ALICE)]


async def test_accept_body_discloses_nothing_to_other_actors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every non-system caller gets identical pathless permission_denied with zero SQL and zero worker calls."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.write(path="/f.txt", content="v1", authority=ALICE)).success is True
        assert (await fs.grant("/f.txt", "bob", "read_write", authority=SYSTEM)).success is True
        await plant_rewrite(storage, "/f.txt", "out-of-band")

        bob = Authority.of(Principal("bob"))
        delegated = Authority.on_behalf_of({Principal("alice")}, actor=Principal("agent-1"))
        hops: list[int] = []
        real_hop = offload_module.call_offloaded

        async def trap_hop(executor: Any, fn: Any) -> Any:
            hops.append(1)
            return await real_hop(executor, fn)

        monkeypatch.setattr(offload_module, "call_offloaded", trap_hop)

        # A session is made before the count: making it makes its folder, which is the storage's work.
        bound = await fs.session(authority=ALICE)
        stmts = recorded(storage)
        refusals = [
            await fs.accept_body("/f.txt", authority=ALICE),  # owner
            await fs.accept_body("/f.txt", authority=bob),  # read_write grant
            await fs.accept_body("/f.txt", authority=delegated),  # delegated
            await fs.accept_body("/f.txt", authority=ANON),  # explicit anonymous
            await fs.accept_body("/f.txt"),  # omitted authority (no system default)
            await fs.accept_body("/does-not-exist.txt", authority=ALICE),  # nonexistent path -> identical refusal
            await bound.accept_body("/f.txt"),  # bound non-system session
            await storage.accept_body(path=Path("/f.txt"), authority=None),  # direct storage authority=None
            await storage.accept_body(path=Path("/f.txt"), authority=ALICE),  # direct storage non-system
        ]
        expected_shape = (False, ("accept_body",), (), [(ErrorKind.permission_denied, None)])
        for res in refusals:
            assert (res.success, res.ops, res.rows, [(e.kind, e.path) for e in res.errors]) == expected_shape
            assert ACCEPT_BODY_SYSTEM_ONLY in res.errors[0].message
        assert stmts == [] and hops == []

        # Default system authority and bound system sessions (async + sync) succeed.
        sys_fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM)
        ans = await (await sys_fs.session(authority=SYSTEM)).accept_body("/f.txt")
        assert ans.success is True and ans.one().status == "updated" and ans.one().version == 2
        again = await sys_fs.accept_body("/f.txt")
        assert again.success is True and again.one().status == "unchanged" and again.one().version == 2
    finally:
        await fs.close()


def test_accept_body_authority_on_sync_face() -> None:
    with VirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM) as sync_fs:
        assert sync_fs.write(path="/s.txt", content="hello").success is True
        denied = sync_fs.session(authority=ALICE).accept_body("/s.txt")
        assert denied.success is False and denied.errors[0].kind is ErrorKind.permission_denied
        ok = sync_fs.session(authority=SYSTEM).accept_body("/s.txt")
        assert ok.success is True and ok.one().status == "unchanged"


# ---------------------------------------------------------------------------
# One construction site
# ---------------------------------------------------------------------------


def test_only_the_authority_module_constructs_the_types_bare() -> None:
    # The doors of vfs.authority are the only construction sites; a bare ``Authority(``, a
    # reserved-kind ``Principal(`` or the door token anywhere else in src/ is a door nobody agreed to.
    package = pathlib.Path(vfs.authority.__file__).parent
    bare = re.compile(r"(?<![\w.])Authority\(|Principal\([^)]*kind=\"(system|anonymous)\"|\b_DOOR\b")
    offenders = [
        f"{path.relative_to(package)}:{n}"
        for path in sorted(package.rglob("*.py"))
        if path.name != "authority.py"
        for n, line in enumerate(path.read_text().splitlines(), start=1)
        if bare.search(line)
    ]
    assert offenders == []


def _door_function(entry: str) -> Callable[..., object]:
    owner: object = Authority if entry.startswith("Authority.") else vfs.authority
    return getattr(owner, entry.removeprefix("Authority."))


def test_each_door_passes_the_token_at_exactly_one_site() -> None:
    """A door that drops the token, passes it twice or through a local name, or a token used outside a door fails.

    So does a door that takes a provenance on its own, and a rebuild door that is public or exported:
    the one public rebuild door is ``in_session``, which only the kernel calls and a lint holds to that.
    """
    doors = (*vfs.authority._DOORS, *vfs.authority._REBUILD_DOORS)
    for entry in doors:
        assert inspect.getsource(_door_function(entry)).count("door=_DOOR") == 1, entry
        assert "provenance" not in inspect.signature(_door_function(entry)).parameters, entry
    source = pathlib.Path(vfs.authority.__file__).read_text()
    assert len(re.findall(r"\b_DOOR\b", source)) == len(doors) + 2
    for entry in vfs.authority._REBUILD_DOORS:
        private = entry.startswith("_") and inspect.isfunction(getattr(vfs.authority, entry))
        assert private or entry == "Authority.in_session", entry
        assert entry not in vfs.authority._DOORS and entry not in vfs.__all__, entry


def test_only_the_token_door_mints_edge() -> None:
    """A second constructor call that writes ``provenance="edge"``, or one outside the token door, fails here."""
    package = pathlib.Path(vfs.authority.__file__).parent
    sites = [
        (path.relative_to(package).as_posix(), _enclosing_function(tree, keyword))
        for path in sorted(package.rglob("*.py"))
        for tree in [ast.parse(path.read_text())]
        for keyword in ast.walk(tree)
        if isinstance(keyword, ast.keyword)
        and keyword.arg == "provenance"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value == "edge"
    ]
    assert sites == [("authority.py", "authority_from_token")]


def test_only_the_attestation_door_mints_attested() -> None:
    """A second constructor call that writes ``provenance="attested"``, or one outside the attestation door, fails."""
    package = pathlib.Path(vfs.authority.__file__).parent
    sites = [
        (path.relative_to(package).as_posix(), _enclosing_function(tree, keyword))
        for path in sorted(package.rglob("*.py"))
        for tree in [ast.parse(path.read_text())]
        for keyword in ast.walk(tree)
        if isinstance(keyword, ast.keyword)
        and keyword.arg == "provenance"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value == "attested"
    ]
    assert sites == [("authority.py", "authority_from_attestation")]


def _enclosing_function(tree: ast.Module, target: ast.AST) -> str | None:
    """The name of the function whose body holds *target*, or ``None`` at module level."""
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and any(n is target for n in ast.walk(node)):
            return node.name
    return None


async def test_a_key_discloses_no_other_callers_receipt() -> None:
    """A second caller reusing request_key on an unauthorized path learns nothing of the first caller's receipt."""
    bob = Authority.of(Principal("bob"))
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await root.mkdir("/team")).success is True
        assert (await root.set_posture("/team", "none")).success is True
        assert (await root.grant("/team", "alice", "read_write", authority=SYSTEM)).success is True

        alice_write = await root.write(
            path="/team/file.txt", content="secret", request_key="shared-write-key", authority=ALICE
        )
        assert alice_write.success is True
        system_grant = await root.grant("/team", "carol", "read", request_key="shared-grant-key", authority=SYSTEM)
        assert system_grant.success is True

        bob_write_plain = await root.write(path="/team/file.txt", content="secret", authority=bob)
        bob_write_keyed = await root.write(
            path="/team/file.txt", content="secret", request_key="shared-write-key", authority=bob
        )
        bob_write_other = await root.write(
            path="/team/file.txt", content="other", request_key="shared-write-key", authority=bob
        )
        assert bob_write_keyed.success is False and bob_write_keyed.rows == ()
        assert not [e for e in bob_write_keyed.errors if e.kind is ErrorKind.replayed]
        assert bob_write_keyed.errors == bob_write_plain.errors
        assert bob_write_other.errors == bob_write_plain.errors

        bob_grant_plain = await root.grant("/team", "carol", "read", authority=bob)
        bob_grant_keyed = await root.grant("/team", "carol", "read", request_key="shared-grant-key", authority=bob)
        bob_grant_other = await root.grant("/team", "dave", "read", request_key="shared-grant-key", authority=bob)
        assert bob_grant_keyed.success is False
        assert bob_grant_keyed.grants is None and not bob_grant_keyed.model_extra
        assert not [e for e in bob_grant_keyed.errors if e.kind is ErrorKind.replayed]
        assert bob_grant_keyed.errors == bob_grant_plain.errors
        assert bob_grant_other.errors == bob_grant_plain.errors
    finally:
        await root.close()
