"""Tool entries conformance: the mark, the read and write of tools, and the cap at ``read`` beneath the heads.

``ToolEntriesContract`` mixes into every storage conformance leg, so the
in-memory, SQLite-file and server engines answer each question alike.
Every test builds its world through the public verbs as the system, on a
root open at ``read_write`` with ``ann`` granted ``read_write`` at ``/``:

    /bin/a              a word's entry
    /mcp/s/tools/b      a connected server's tool
    /docs/a.md          an ordinary file beside them
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import event, func, select

from tests.support.integrity_contract import plant_rewrite
from tests.support.legs import Leg, asked_again_on
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.models.version import measure_text
from vfs.paths import ROOT, Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair, StorageBackend, StoredTool, ToolText
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights import RightsCache
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.results import Outcome
    from vfs.storage.grants import GrantLevel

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
    # The mark
    # ------------------------------------------------------------------

    async def test_a_new_row_holds_no_mark(self, storage: StorageBackend) -> None:
        store = await _open_world(storage)
        assert (await store.write_tools([ToolText("/bin/t", "t: a tool\n")])).success
        assert (await store.set_posture(path=Path("/bin/t"), posture="read", authority=SYSTEM)).success
        steps = [
            await store.write(entries=[Entry(path=Path("/data/w"), content="w")], parents=True, authority=ANN),
            await store.mkdir(path=Path("/data/d"), authority=ANN),
            await store.chmod(path=Path("/data/w"), executable=True, authority=ANN),
            await store.copy(operations=[ResolvedPair(Path("/bin/t"), Path("/data/x"))], authority=ANN),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        assert await _marks(store, "/data/w", "/data/d", "/data/x", "/bin/t") == [False, False, False, True]

    @asked_again_on(Leg.SECOND_DRIVER, "the storage reads the driver's own row count")
    async def test_the_write_of_tools_marks_each_entry_and_no_directory(self, storage: StorageBackend) -> None:
        store = cast("DatabaseStorage", storage)
        store.keep_tools()
        written = await store.write_tools([ToolText("/bin/a", "a\n"), ToolText("/mcp/s/tools/b", "b\n")])
        assert written.success is True, written.errors
        assert {str(change.path) for change in written.rows if change.kind == "file"} == {"/bin/a", "/mcp/s/tools/b"}
        heads = ("/bin", "/mcp", "/mcp/s", "/mcp/s/tools")
        assert await _marks(store, "/bin/a", "/mcp/s/tools/b", *heads) == [True, True, False, False, False, False]
        stored = await store.stored_tools(["/bin/a"])
        assert isinstance(stored, dict) and stored["/bin/a"].executable is True, stored
        grants = store._host.tables.grants

        async def read(session: AsyncSession) -> list[str]:
            return list((await session.execute(select(grants.c.path_prefix))).scalars())

        rights = await store._record_read("rights", read)
        assert isinstance(rights, list), rights
        assert [path for path in rights if path.startswith(("/bin", "/mcp"))] == [], rights
        changed: list[int] = []

        @event.listens_for(store._host.engine.sync_engine, "after_cursor_execute")
        def count(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.startswith(("INSERT", "UPDATE", "DELETE")):
                changed.append(cursor.rowcount)

        assert (await store.write_tools([ToolText("/bin/a", "a\n")])).success
        event.remove(store._host.engine.sync_engine, "after_cursor_execute", count)
        assert changed and set(changed) == {0}, changed

    async def test_no_ordinary_verb_sets_clears_or_carries_the_mark(self, storage: StorageBackend) -> None:
        store = await _open_world(storage, tools=True)
        a = Path("/bin/a")
        steps = [
            await store.write(entries=[Entry(path=a, content="a: changed\n")], authority=SYSTEM),
            await store.edit(path=a, edits=[EditOperation(old="changed", new="edited")], authority=SYSTEM),
            await store.chmod(path=a, executable=False, authority=SYSTEM),
        ]
        first = await store.read(path=a, version=1, authority=SYSTEM)
        steps.append(await store.write(entries=[Entry(path=a, content=first.one().content)], authority=SYSTEM))
        await plant_rewrite(store, "/bin/a", "a: rewritten beside the storage\n")
        steps.append(await store.accept_body(path=a, authority=SYSTEM))
        assert all(step.success for step in steps), [step.errors for step in steps]
        assert await _marks(store, "/bin/a") == [True]
        assert (await store.delete(path=a, authority=SYSTEM)).success
        assert (await store.restore(path=Path("/.vfs/trash/bin/a"), authority=SYSTEM)).success
        assert await _marks(store, "/bin/a") == [True]
        steps = [
            await store.mkdir(path=Path("/data"), authority=SYSTEM),
            await store.copy(operations=[ResolvedPair(a, Path("/data/d"))], authority=SYSTEM),
            await store.write_tools([ToolText("/bin/m", "m\n"), ToolText("/mcp/s/tools/n", "n\n")]),
            await store.move(operations=[ResolvedPair(Path("/bin/m"), Path("/bin/c"))], authority=SYSTEM),
            await store.move(operations=[ResolvedPair(Path("/mcp/s"), Path("/data/s"))], authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        assert await _marks(store, "/bin/a", "/data/d", "/bin/c", "/data/s/tools/n") == [True, False, False, False]
        assert (await store.write_tools([ToolText("/bin/e", "e\n"), ToolText("/bin/f/g", "g\n")])).success
        for gone in ("/bin/a", "/bin/e", "/bin/f"):
            assert (await store.delete(path=Path(gone), authority=SYSTEM)).success
        steps = [
            await store.restore(path=Path("/.vfs/trash/bin/a"), to=Path("/data/a"), authority=SYSTEM),
            await store.restore(path=Path("/.vfs/trash/bin/e"), to=Path("/bin/h"), authority=SYSTEM),
            await store.restore(path=Path("/.vfs/trash/bin/f"), to=Path("/data/f"), authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        assert await _marks(store, "/data/a", "/bin/h", "/data/f/g") == [False, False, False]

    async def test_the_mark_is_in_no_answer(self, storage: StorageBackend) -> None:
        store = await _open_world(storage, tools=True)
        text = WORLD["/bin/a"]
        assert (await store.write(entries=[Entry(path=Path("/bin/plain"), content=text)], authority=SYSTEM)).success
        assert (await store.chmod(path=Path("/bin/plain"), executable=True, authority=SYSTEM)).success
        answers: list[list[dict[str, Any]]] = []
        for path in (Path("/bin/a"), Path("/bin/plain")):
            read = await store.read(path=path, authority=ANN)
            stat = await store.stat(path=path, authority=ANN)
            listed = await store.ls(path=Path("/bin"), authority=ANN)
            globbed = await store.glob(patterns=(f"/bin/{path.name}",), authority=ANN)
            versions = await store.versions(path=path, authority=SYSTEM)
            dumps = [row.model_dump() for row in (*read.rows, *stat.rows, *globbed.rows, *versions.rows)]
            dumps += [row.model_dump() for row in listed.rows if row.path == path]
            answers.append(dumps)
        for marked, plain in zip(*answers, strict=True):
            assert "tool" not in marked and set(marked) == set(plain), (marked, plain)
        for path in ("/bin/a", "/bin/plain"):
            assert (await store.delete(path=Path(path), authority=SYSTEM)).success
        trash = await store.ls(path=Path("/.vfs/trash"), authority=SYSTEM)
        assert trash.success is True and len(trash.rows) == 2, trash
        assert all("tool" not in row.model_dump() for row in trash.rows)

    # ------------------------------------------------------------------
    # The read and the write of tools
    # ------------------------------------------------------------------

    async def test_stored_tools_reads_hashes_in_one_statement_a_slice(
        self, storage: StorageBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = cast("DatabaseStorage", storage)
        store.keep_tools()
        texts = {f"/bin/t{n:03}": f"t{n}: a tool\n" for n in range(108)}
        assert (await store.write_tools([ToolText(path, text) for path, text in texts.items()])).success
        assert (await store.mkdir(path=Path("/bin/dir"), authority=SYSTEM)).success
        for gone in ("/bin/t000", "/bin/t001"):
            assert (await store.delete(path=Path(gone), authority=SYSTEM)).success
        asked = [*texts, "/bin/dir", "/bin/x", "/bin/y", "/mcp/z"]
        expected = {
            path: StoredTool(kind="file", content_hash=measure_text(text).content_hash, executable=True, tool=True)
            for path, text in texts.items()
            if path not in {"/bin/t000", "/bin/t001"}
        }
        expected["/bin/dir"] = StoredTool(kind="directory", content_hash=None, executable=False, tool=False)
        for budget, reads in ((store._host.membership_budget, 1), (50, 3)):
            monkeypatch.setattr(type(store._host), "membership_budget", property(lambda _self, b=budget: b))
            statements = recorded(store)
            stored = await store.stored_tools(asked)
            assert stored == expected, stored
            assert statements.verbs() == ["SELECT"] * reads, statements

    async def test_the_write_of_tools_refuses_outside_the_heads_and_before_keep_tools(
        self, storage: StorageBackend
    ) -> None:
        store = cast("DatabaseStorage", storage)
        statements = recorded(store)
        early = await store.write_tools([ToolText("/bin/a", "a\n")])
        assert early.errors[0].kind == ErrorKind.invalid, early
        store.keep_tools()
        for path in ("/data/a", "/bin", "/mcp", "/binx/a", "/", "/bin/../data/a", "bin/a", "/bin/a\x00"):
            refused = await store.write_tools([ToolText("/bin/ok", "ok\n"), ToolText(path, "x\n")])
            assert refused.success is False and refused.errors[0].kind == ErrorKind.invalid, (path, refused)
        for text in ("a\x00b", "\ud800"):
            refused = await store.write_tools([ToolText("/bin/ok", "ok\n"), ToolText("/bin/h", text)])
            assert refused.success is False and refused.errors[0].kind == ErrorKind.invalid, (text, refused)
        assert statements.verbs() == [], statements

    async def test_the_mark_alone_writes_no_version(self, storage: StorageBackend) -> None:
        store = await _open_world(storage)
        text = WORLD["/bin/a"]
        assert await _marks(store, "/bin/a") == [False]
        plain = await store.write(entries=[Entry(path=Path("/bin/a"), content=text, executable=True)], authority=SYSTEM)
        assert plain.success is True, plain.errors
        marked = await store.write_tools([ToolText("/bin/a", text)])
        assert marked.success is True, marked.errors
        assert await _marks(store, "/bin/a") == [True]
        versions = await store.versions(path=Path("/bin/a"), authority=SYSTEM)
        assert len(versions.rows) == 1, versions
        again = await store.write(entries=[Entry(path=Path("/bin/a"), content=text)], authority=SYSTEM)
        statuses = [[c.status for c in answer.rows if c.path == Path("/bin/a")] for answer in (marked, again)]
        assert statuses == [["unchanged"], ["unchanged"]], statuses

    @asked_again_on(Leg.ONE_CONNECTION, "callers at once wait for the one connection and meet no busy database")
    @asked_again_on(Leg.SECOND_DRIVER, "the driver names the error a rival's row raises")
    async def test_writers_of_the_same_tools_at_once_leave_one_row_each(self, storage: StorageBackend) -> None:
        store = cast("DatabaseStorage", storage)
        store.keep_tools()
        first = [ToolText(f"/bin/t{n:03}", f"t{n}: first\n") for n in range(112)]
        changed = [ToolText(text.path, text.text.replace("first", "changed")) for text in first]
        answers = await asyncio.gather(*(store.write_tools(first) for _ in range(4)))
        assert all(answer.success for answer in answers), [answer.errors for answer in answers]
        stored = await store.stored_tools([text.path for text in first])
        assert isinstance(stored, dict) and len(stored) == 112 and all(t.tool for t in stored.values())
        versions = await store.versions(paths=[Path(text.path) for text in first], authority=SYSTEM)
        assert len(versions.rows) == 112, versions
        rounds = (changed, first, list(reversed(changed)), list(reversed(first)))
        answers = await asyncio.gather(*(store.write_tools(texts) for texts in rounds))
        assert all(answer.success for answer in answers), [answer.errors for answer in answers]
        hashes = {measure_text(text.text).content_hash for text in (*first, *changed)}
        stored = await store.stored_tools([text.path for text in first])
        assert isinstance(stored, dict) and len(stored) == 112
        assert all(tool.tool and tool.content_hash in hashes for tool in stored.values())

    async def test_a_tool_entry_keeps_versions_and_goes_to_the_trash(self, storage: StorageBackend) -> None:
        store = await _open_world(storage, tools=True)
        assert (await store.write_tools([ToolText("/bin/a", "a: changed\n")])).success
        versions = await store.versions(path=Path("/bin/a"), authority=SYSTEM)
        assert len(versions.rows) == 2, versions
        assert (await store.delete(path=Path("/bin/a"), authority=SYSTEM)).success
        trash = await store.ls(path=Path("/.vfs/trash"), authority=SYSTEM)
        assert [str(row.path) for row in trash.rows] == ["/.vfs/trash/bin/a"], trash
        assert (await store.restore(path=Path("/.vfs/trash/bin/a"), authority=SYSTEM)).success
        assert await _marks(store, "/bin/a") == [True]
        versions = await store.versions(path=Path("/bin/a"), authority=SYSTEM)
        assert len(versions.rows) == 2, versions

    async def test_the_systems_retention_pass_removes_a_tools_tombstone_and_versions(
        self, storage: StorageBackend
    ) -> None:
        store = await _open_world(storage, tools=True)
        assert (await store.write_tools([ToolText("/bin/a", "a: changed\n")])).success
        entry, versions = store._host.tables.entry, store._host.tables.versions

        async def count(session: AsyncSession) -> int:
            ids = select(entry.c.entry_id).where(entry.c.path == "/bin/a")
            statement = select(func.count()).select_from(versions).where(versions.c.entry_id.in_(ids))
            return (await session.execute(statement)).scalar_one()

        assert await store._record_read("versions", count) == 2
        assert (await store.set_trash_days(0)).success
        assert (await store.delete(path=Path("/bin/a"), authority=SYSTEM)).success
        expired = await store.destroy(path=Path("/.vfs/trash"), authority=SYSTEM)
        assert [str(row.path) for row in expired.rows] == ["/.vfs/trash/bin/a"], expired
        gone = await store.stat(path=Path("/.vfs/trash/bin/a"), authority=SYSTEM)
        assert gone.errors[0].kind == ErrorKind.not_found, gone
        assert await store._record_read("versions", count) == 0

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

    @pytest.mark.parametrize(
        ("posture", "granted", "revoked"),
        [("read_write", True, True), ("read", True, True), ("list", False, True), ("none", False, True)],
    )
    @pytest.mark.parametrize("head", ["/bin", "/bin/a", "/mcp/s"])
    async def test_a_grant_at_the_root_is_refused_only_where_it_would_open_a_closed_tool(
        self, storage: StorageBackend, head: str, posture: GrantLevel, granted: bool, revoked: bool
    ) -> None:
        # Ann may write everywhere but beneath a head, which holds her at read whatever stands there.
        store = await _open_world(storage)
        assert (await store.grant(path=ROOT, principal="bob", level="read", authority=SYSTEM)).success
        assert (await store.set_posture(path=ROOT, posture="none", authority=SYSTEM)).success
        assert (await store.set_posture(path=Path(head), posture=posture, authority=SYSTEM)).success
        gave = await store.grant(path=ROOT, principal="carol", level="read_write", authority=ANN)
        took = await store.revoke(path=ROOT, principal="bob", authority=ANN)
        assert (gave.success, took.success) == (granted, revoked), (gave.errors, took.errors)
        assert [e.kind for e in gave.errors] == ([] if granted else [ErrorKind.permission_denied])
        assert await _rungs(store, CAROL, "/bin/a", "/docs/a.md") == (
            ["read", "read_write"] if granted else [posture if head != "/mcp/s" else "none", "none"]
        )

    async def test_a_closed_file_beside_the_heads_still_refuses_a_grant_and_a_revoke_at_the_root(
        self, storage: StorageBackend
    ) -> None:
        store = await _open_world(storage)
        steps = [
            await store.revoke(path=ROOT, principal="ann", authority=SYSTEM),
            await store.set_posture(path=Path("/bin"), posture="read", authority=SYSTEM),
            await store.set_posture(path=Path("/binder"), posture="none", authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        refused = [
            await store.grant(path=ROOT, principal="bob", level="read", authority=ANN),
            await store.revoke(path=ROOT, principal="bob", authority=ANN),
        ]
        assert [r.errors[0].kind for r in refused] == [ErrorKind.permission_denied] * 2

    async def test_a_posture_beneath_bin_is_judged_as_any_other_where_no_tools_are_kept(
        self, storage: StorageBackend
    ) -> None:
        store = await _open_world(storage, keeping=False)
        assert (await store.revoke(path=ROOT, principal="ann", authority=SYSTEM)).success
        assert (await store.set_posture(path=Path("/bin"), posture="read", authority=SYSTEM)).success
        refused = await store.grant(path=ROOT, principal="bob", level="read", authority=ANN)
        assert refused.errors[0].kind == ErrorKind.permission_denied

    async def test_a_posture_closes_a_tool_to_a_posture_and_never_to_a_grant_above_it(
        self, storage: StorageBackend
    ) -> None:
        store = await _open_world(storage)
        assert (await store.set_posture(path=Path("/bin/a"), posture="none", authority=SYSTEM)).success
        held = [(await store.rungs_at(paths=[Path("/bin/a")], authority=who)).rungs for who in (ANN, BOB)]
        assert held == [{"/bin/a": "read"}, {"/bin/a": "none"}], "ann holds a grant at the root"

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
        assert (await store.set_posture(path=Path("/bin/a"), posture="read_write", authority=SYSTEM)).success
        assert (await store.write_tools([ToolText("/bin/a", WORLD["/bin/a"])])).success
        assert (await store.set_trash_days(0)).success
        for path in ("/bin/a", "/docs/a.md"):
            assert (await store.delete(path=Path(path), authority=SYSTEM)).success
        expired = await store.destroy(path=Path("/.vfs/trash"), authority=ANN)
        assert expired.success is True, expired.errors
        assert [str(row.path) for row in expired.rows] == ["/.vfs/trash/docs/a.md"], expired
        kept = await store.stat(path=Path("/.vfs/trash/bin/a"), authority=SYSTEM)
        assert kept.success is True, kept.errors

    async def test_the_cap_costs_a_subtree_delete_two_reads_and_nothing_else(self, storage: StorageBackend) -> None:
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


async def _open_world(storage: StorageBackend, *, keeping: bool = True, tools: bool = False) -> DatabaseStorage:
    """The module docstring's world, kept as a root storage that keeps tools unless *keeping* is false.

    With *tools*, the two tools' entries are written by the system's write of tools and marked.
    """
    store = cast("DatabaseStorage", storage)
    if tools:
        store.keep_tools()
        made = await store.write_tools([ToolText(p, t) for p, t in WORLD.items() if p.startswith(("/bin", "/mcp"))])
        assert made.success is True, made.errors
    written = [path for path in WORLD if not tools or path == "/docs/a.md"]
    entries = [Entry(path=Path(path), content=WORLD[path]) for path in written]
    steps = [
        await store.write(entries=entries, parents=True, authority=SYSTEM),
        await store.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM),
        await store.grant(path=Path("/"), principal="ann", level="read_write", authority=SYSTEM),
    ]
    assert all(step.success for step in steps), [step.errors for step in steps]
    if keeping:
        store.keep_tools()
    return store


async def _marks(store: DatabaseStorage, *paths: str) -> list[bool]:
    """The mark of the live row at each of *paths*, read straight from the table in the storage's own read."""
    entry = store._host.tables.entry

    async def read(session: AsyncSession) -> dict[str, bool]:
        statement = select(entry.c.path, entry.c.tool).where(entry.c.path.in_(paths), entry.c.deleted_at.is_(None))
        return {row.path: bool(row.tool) for row in await session.execute(statement)}

    marks = await store._record_read("marks", read)
    assert isinstance(marks, dict), marks
    return [marks[path] for path in paths]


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
