"""Reusable storage contract for ``SupportsHistory.versions`` across memory, SQLite and Postgres."""

from __future__ import annotations

from typing import Any

from sqlalchemy import event

from tests.support.statements import is_statistics_statement
from tests.support.storage_contract import needs
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SYSTEM = Authority.system()
ANON = Authority.anonymous()


def _sql_spy(storage: Any) -> list[str]:
    statements: list[str] = []
    engine = getattr(getattr(storage, "_host", None), "engine", None)
    if engine is not None:

        def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
            if not is_statistics_statement(statement):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
    return statements


class HistoryContract:
    """Every storage declaring ``versions`` lists every body version newest first in body-free pages."""

    @needs("versions", "write", "move", "chmod")
    async def test_versions_pages_newest_first_including_live_head(self, storage: Any) -> None:
        # 25 body versions drain as 10, 10, 5 with two continuations and zero repeats.
        path = Path("/notes.md")
        for i in range(1, 26):
            body = "".join(f"line {k}\n" for k in range(i))
            who = ALICE if i % 2 == 1 else BOB
            assert (await storage.write(entries=[Entry(path=path, content=body)], authority=who)).success

        # Move and chmod create gaps that must not appear in versions().
        moved = Path("/notes-moved.md")
        assert (await storage.move(operations=[ResolvedPair(path, moved)], authority=SYSTEM)).success
        assert (await storage.chmod(path=moved, executable=True, authority=SYSTEM)).success

        seen: list[int] = []
        after: str | None = None
        pages = 0
        while True:
            page = await storage.versions(path=moved, after=after, limit=10, authority=ALICE)
            assert page.success is True, page.errors
            pages += 1
            seen.extend(r.version for r in page.rows)
            if moved not in page.next_versions:
                break
            after = page.next_versions[moved]

        assert pages == 3
        assert seen == list(range(25, 0, -1))

        # Exact multiple sets no continuation key.
        exact = await storage.versions(path=moved, limit=25, authority=ALICE)
        assert exact.success is True
        assert len(exact.rows) == 25
        assert exact.next_versions == {}

        # New v1-only file lists [v1] with exact attribution and diff stats, and touches no body tables.
        fresh = Path("/fresh.md")
        assert (await storage.write(entries=[Entry(path=fresh, content="a\nb\n")], authority=ALICE)).success
        sql = _sql_spy(storage)
        v1_page = await storage.versions(path=fresh, authority=ALICE)
        assert v1_page.success is True
        row = v1_page.one()
        assert (row.version, row.actor, row.subjects, row.lines_added, row.lines_removed) == (
            1,
            "alice",
            ("alice",),
            2,
            0,
        )
        assert row.created_at is not None and row.vid is not None and row.content_hash is not None
        assert not any("vfs_content" in s or "vfs_blobs" in s for s in sql), sql

    @needs("versions", "write")
    async def test_versions_batch_slices_and_order(self, storage: Any) -> None:
        paths = [Path(f"/b/f{i:02d}.md") for i in range(6)]
        for i, p in enumerate(paths):
            for step in range(1, 4):
                assert (
                    await storage.write(
                        entries=[Entry(path=p, content=f"file {i} rev {step}\n")], parents=True, authority=ALICE
                    )
                ).success

        # Default batch limit is 1 per file; duplicate paths count once in first-occurrence order.
        asked = [paths[3], paths[1], paths[3], paths[0]]
        batch = await storage.versions(paths=asked, authority=ALICE)
        assert batch.success is True
        assert [(r.path, r.version) for r in batch.rows] == [(paths[3], 3), (paths[1], 3), (paths[0], 3)]
        assert set(batch.next_versions) == {paths[3], paths[1], paths[0]}

        # Explicit limit=2 returns two versions per file in caller input order.
        wider = await storage.versions(paths=[paths[2], paths[0]], limit=2, authority=ALICE)
        assert [(r.path, r.version) for r in wider.rows] == [
            (paths[2], 3),
            (paths[2], 2),
            (paths[0], 3),
            (paths[0], 2),
        ]
        assert set(wider.next_versions) == {paths[2], paths[0]}

        # Empty batch succeeds with zero rows.
        empty = await storage.versions(paths=[], authority=ALICE)
        assert empty.success is True and empty.rows == () and empty.next_versions == {}

    @needs("versions", "write", "mkdir", "delete", "move", "grant", "set_posture")
    async def test_versions_rights_isolation_and_key_binding(self, storage: Any) -> None:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/sec"), authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/sec/a.md"), content="v1\n")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/sec/a.md"), content="v2\n")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/sec/b.md"), content="x1\n")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/sec/b.md"), content="x2\n")], authority=SYSTEM)).success

        # Hidden vs absent return identical not_found; anonymous returns unauthenticated.
        hidden = await storage.versions(path=Path("/sec/a.md"), authority=BOB)
        absent = await storage.versions(path=Path("/sec/missing.md"), authority=BOB)
        assert hidden.success is False and absent.success is False
        assert hidden.errors[0].kind == ErrorKind.not_found == absent.errors[0].kind
        anon = await storage.versions(path=Path("/sec/a.md"), authority=ANON)
        assert anon.success is False and anon.errors[0].kind == ErrorKind.unauthenticated

        # List-only gets permission_denied; directory gets wrong_kind.
        assert (await storage.grant(path=Path("/sec"), principal="bob", level="list", authority=SYSTEM)).success
        denied = await storage.versions(path=Path("/sec/a.md"), authority=BOB)
        assert denied.success is False and denied.errors[0].kind == ErrorKind.permission_denied
        assert (await storage.grant(path=Path("/sec"), principal="bob", level="read", authority=SYSTEM)).success
        wrong = await storage.versions(path=Path("/sec"), authority=BOB)
        assert wrong.success is False and wrong.errors[0].kind == ErrorKind.wrong_kind

        # Foreign-file continuation token is refused; token survives move of the same entry.
        page_a = await storage.versions(path=Path("/sec/a.md"), limit=1, authority=BOB)
        key_a = page_a.next_versions[Path("/sec/a.md")]
        foreign = await storage.versions(path=Path("/sec/b.md"), after=key_a, authority=BOB)
        assert foreign.success is False and foreign.errors[0].kind == ErrorKind.invalid
        assert "version key belongs to another file" in foreign.errors[0].message

        assert (
            await storage.move(operations=[ResolvedPair(Path("/sec/a.md"), Path("/sec/a2.md"))], authority=SYSTEM)
        ).success
        resumed = await storage.versions(path=Path("/sec/a2.md"), after=key_a, authority=BOB)
        assert resumed.success is True and [r.version for r in resumed.rows] == [1]

        # Deleted file and explicit trash address return not_found.
        assert (await storage.delete(path=Path("/sec/a2.md"), authority=SYSTEM)).success
        deleted = await storage.versions(path=Path("/sec/a2.md"), authority=BOB)
        assert deleted.success is False and deleted.errors[0].kind == ErrorKind.not_found
        trash = await storage.versions(path=Path("/.vfs/trash/sec/a2.md"), authority=BOB)
        assert trash.success is False and trash.errors[0].kind == ErrorKind.not_found

    @needs("versions", "write", "copy")
    async def test_versions_records_copy_append_source_switch_and_diff_stats(self, storage: Any) -> None:
        src = Path("/src.md")
        dst = Path("/dst.md")
        assert (await storage.write(entries=[Entry(path=src, content="a\nb\n")], authority=ALICE)).success
        assert (await storage.write(entries=[Entry(path=src, content="c\n")], append=True, authority=BOB)).success
        assert (await storage.copy(operations=[ResolvedPair(src, dst)], authority=ALICE)).success
        assert (await storage.write(entries=[Entry(path=dst, data=b"a\nb\nc\n")], authority=BOB)).success

        src_hist = await storage.versions(path=src, authority=ALICE)
        assert [(r.version, r.actor, r.lines_added, r.lines_removed) for r in src_hist.rows] == [
            (2, "bob", 1, 0),
            (1, "alice", 2, 0),
        ]
        dst_hist = await storage.versions(path=dst, authority=ALICE)
        assert [(r.version, r.actor, r.source, r.lines_added, r.lines_removed) for r in dst_hist.rows] == [
            (2, "bob", "bytes", None, None),
            (1, "alice", "text", 3, 0),
        ]
