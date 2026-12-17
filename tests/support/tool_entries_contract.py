"""Tool entries conformance: the cap at ``read`` beneath ``/bin`` and ``/mcp`` once a root storage keeps tools.

``ToolEntriesContract`` mixes into every storage conformance leg, so the
in-memory, SQLite-file and server engines answer each question alike.
Every test builds its world through the public verbs as the system, on a
root open at ``read_write`` with ``ann`` granted ``read_write`` at ``/``:

    /bin/a              a word's entry
    /mcp/s/tools/b      a connected server's tool
    /docs/a.md          an ordinary file beside them
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair, StorageBackend
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights import RightsCache
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.results import Outcome

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))

WORLD = {"/bin/a": "a: a word\n", "/mcp/s/tools/b": "b: a server's tool\n", "/docs/a.md": "a file\n"}
"""The files every test starts from, written by the system."""

CAPPED = ("/bin/a", "/bin", "/mcp/s/tools/b", "/bin/new")
"""Paths at or beneath a head that no caller but the system may change."""


class ToolEntriesContract:
    """What a root storage that keeps tools answers at and beneath its two heads."""

    # ------------------------------------------------------------------
    # The cap
    # ------------------------------------------------------------------

    async def test_the_cap_holds_every_caller_but_the_system_at_read(self, storage: StorageBackend) -> None:
        store = await _open_world(storage)
        assert (await store.add_member(group="group:ops", member="carol", authority=SYSTEM)).success
        granted = await store.grant(path=Path("/bin"), principal="group:ops", level="read_write", authority=SYSTEM)
        assert granted.success is True, granted.errors
        assert (await store.delete(path=Path("/bin/a"), authority=SYSTEM)).success
        assert (await store.restore(path=Path("/.vfs/trash/bin/a"), authority=SYSTEM)).success
        for old in ("/bin/old", "/bin/old2"):
            assert (await store.write(entries=[Entry(path=Path(old), content="o")], authority=SYSTEM)).success
            assert (await store.delete(path=Path(old), authority=SYSTEM)).success
        for who in (ANN, ANON, CAROL):
            for name, verb in _changes(store, who).items():
                answered = await verb()
                assert answered.success is False, (who, name)
                assert answered.errors[0].kind == ErrorKind.permission_denied, (who, name, answered.errors)
            for path in ("/bin/a", "/mcp/s/tools/b"):
                assert (await store.read(path=Path(path), authority=who)).success, (who, path)
                assert (await store.stat(path=Path(path), authority=who)).success, (who, path)
            assert (await store.ls(path=Path("/bin"), authority=who)).success, who
            rungs = await store.rungs_at(paths=[Path(p) for p in (*CAPPED, "/mcp", "/docs/a.md")], authority=who)
            assert rungs.rungs is not None, rungs.errors
            assert {str(p): r for p, r in rungs.rungs.items()} == {
                **dict.fromkeys((*CAPPED, "/mcp"), "read"),
                "/docs/a.md": "read_write",
            }, who
        for name, verb in _changes(store, SYSTEM).items():
            answered = await verb()
            assert answered.success is True, (name, answered.errors)

    async def test_a_grant_or_posture_above_read_beneath_a_head_answers_read(self, storage: StorageBackend) -> None:
        store = await _open_world(storage)
        steps = [
            await store.write(entries=[Entry(path=Path(p), content=p) for p in ("/bin/rm", "/bin/grep")]),
            await store.set_posture(path=Path("/"), posture="none", authority=SYSTEM),
            await store.grant(path=Path("/bin/a"), principal="bob", level="read_write", authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        listed = await store.grants(path=Path("/bin/a"), authority=SYSTEM)
        assert listed.grants is not None, listed.errors
        assert ("bob", "read_write") in {(g.principal_id, g.level) for g in listed.grants}, listed
        assert await _rungs(store, BOB, "/bin/a") == ["read"]
        assert (await store.set_posture(path=Path("/bin"), posture="read_write", authority=SYSTEM)).success
        assert await _rungs(store, ANON, "/bin/a", "/docs/a.md") == ["read", "none"]
        steps = [
            await store.set_posture(path=Path("/"), posture="read", authority=SYSTEM),
            await store.set_posture(path=Path("/bin"), posture="read", authority=SYSTEM),
            await store.set_posture(path=Path("/bin/rm"), posture="none", authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        assert await _rungs(store, CAROL, "/bin/rm", "/bin/grep") == ["none", "read"]

    async def test_only_the_system_sets_a_right_beneath_a_head(self, storage: StorageBackend) -> None:
        store = await _open_world(storage)
        for path in (Path("/bin/a"), Path("/mcp")):
            refused = [
                await store.grant(path=path, principal="bob", level="read", authority=ANN),
                await store.revoke(path=path, principal="bob", authority=ANN),
                await store.set_posture(path=path, posture="read", authority=ANN),
            ]
            assert [r.errors[0].kind for r in refused] == [ErrorKind.permission_denied] * 3, path
            done = [
                await store.grant(path=path, principal="bob", level="read", authority=SYSTEM),
                await store.revoke(path=path, principal="bob", authority=SYSTEM),
                await store.set_posture(path=path, posture="read_write", authority=SYSTEM),
            ]
            assert all(r.success for r in done), [r.errors for r in done]

    async def test_the_cap_holds_from_keep_tools_on(self, storage: StorageBackend) -> None:
        store = await _open_world(storage, keeping=False)
        assert (await store.write(entries=[Entry(path=Path("/bin/x"), content="1")], authority=ANN)).success
        assert await _rungs(store, ANN, "/bin/x") == ["read_write"], "a compile is cached before the call"
        store.keep_tools()
        written = await store.write(entries=[Entry(path=Path("/bin/x"), content="2")], authority=ANN)
        assert written.errors[0].kind == ErrorKind.permission_denied, written
        assert await _rungs(store, ANN, "/bin/x") == ["read"]

    async def test_a_named_callers_retention_pass_leaves_the_heads(self, storage: StorageBackend) -> None:
        store = await _open_world(storage, keeping=False)
        assert (await store.set_posture(path=Path("/bin/a"), posture="none", authority=SYSTEM)).success
        refused = await store.destroy(path=Path("/.vfs/trash"), authority=ANN)
        assert refused.errors[0].kind == ErrorKind.permission_denied, "a closed posture stops a named pass"
        store.keep_tools()
        passed = await store.destroy(path=Path("/.vfs/trash"), authority=ANN)
        assert passed.success is True, passed.errors

    async def test_the_cap_costs_no_statement(self, storage: StorageBackend) -> None:
        """A caller whose compile is not whole, counted cold and then warm, without the cap and with it.

        A write and a ``rungs_at`` send what they send without it; a subtree delete sends two reads
        more of the rows it judges, for the sealed ranges where a label admits nothing.
        """
        counts: list[list[tuple[int, int, int]]] = []
        for keeping in (False, True):
            store = await _open_world(storage, keeping=keeping)
            store._rights = RightsCache()
            counted: list[tuple[int, int, int]] = []
            for _ in range(2):
                statements = recorded(store)
                entries = [Entry(path=Path("/data/x"), content="x")]
                written = await store.write(entries=entries, parents=True, authority=BOB)
                after_write = len(statements)
                asked = [Path(f"/docs/{n}") for n in range(9)] + [Path("/bin/a")]
                rungs = await store.rungs_at(paths=asked, authority=BOB)
                after_rungs = len(statements)
                deleted = await store.delete(path=Path("/data"), authority=BOB)
                assert written.success and rungs.success and deleted.success, (written, rungs, deleted)
                counted.append((after_write, after_rungs - after_write, len(statements) - after_rungs))
            counts.append(counted)
            store._host.keeps_tools = False
        without, capped = counts
        assert [c[:2] for c in without] == [c[:2] for c in capped], counts
        assert [c[2] + 2 for c in without] == [c[2] for c in capped], counts


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _open_world(storage: StorageBackend, *, keeping: bool = True) -> DatabaseStorage:
    """The module docstring's world, kept as a root storage that keeps tools unless *keeping* is false."""
    store = cast("DatabaseStorage", storage)
    entries = [Entry(path=Path(path), content=text) for path, text in WORLD.items()]
    steps = [
        await store.write(entries=entries, parents=True, authority=SYSTEM),
        await store.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM),
        await store.grant(path=Path("/"), principal="ann", level="read_write", authority=SYSTEM),
    ]
    assert all(step.success for step in steps), [step.errors for step in steps]
    if keeping:
        store.keep_tools()
    return store


async def _rungs(store: DatabaseStorage, who: Authority, *paths: str) -> list[str]:
    """The rung *who* holds at each of *paths*, in order."""
    answered = await store.rungs_at(paths=[Path(p) for p in paths], authority=who)
    assert answered.rungs is not None, answered.errors
    return [str(rung) for rung in answered.rungs.values()]


def _changes(store: DatabaseStorage, who: Authority) -> dict[str, Callable[[], Awaitable[Outcome]]]:
    """Every verb that changes a row at or beneath a head, called by *who*; each is called once."""
    a, b, new, docs = Path("/bin/a"), Path("/mcp/s/tools/b"), Path("/bin/new"), Path("/docs/a.md")
    edit = [EditOperation(old="a word", new="a verb")]
    return {
        "edit": lambda: store.edit(path=a, edits=edit, authority=who),
        "write a": lambda: store.write(entries=[Entry(path=a, content="x")], authority=who),
        "write b": lambda: store.write(entries=[Entry(path=b, content="x")], authority=who),
        "write new": lambda: store.write(entries=[Entry(path=new, content="x")], authority=who),
        "chmod": lambda: store.chmod(path=a, executable=False, authority=who),
        "mkdir": lambda: store.mkdir(path=Path("/bin/dir"), authority=who),
        "mkedge": lambda: store.mkedge(edges=[Edge(source=a, target=docs, edge_type="ref")], authority=who),
        "move out": lambda: store.move(operations=[ResolvedPair(b, Path("/docs/z"))], authority=who),
        "copy in": lambda: store.copy(operations=[ResolvedPair(docs, Path("/bin/y"))], authority=who),
        "move in": lambda: store.move(operations=[ResolvedPair(docs, Path("/bin/z"))], authority=who),
        "restore": lambda: store.restore(path=Path("/.vfs/trash/bin/old"), authority=who),
        "destroy": lambda: store.destroy(path=Path("/.vfs/trash/bin/old2"), authority=who),
        "delete a": lambda: store.delete(path=a, authority=who),
        "delete bin": lambda: store.delete(path=Path("/bin"), authority=who),
    }
