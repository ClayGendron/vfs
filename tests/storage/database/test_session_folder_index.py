"""Nothing beneath ``/tmp`` of a keeper is indexed or returned by a search, and a row that crosses is stamped."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from sqlalchemy import func, select, update

from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.models.edge import EXTRACTED_PROVENANCE
from vfs.models.links import LINK_EDGE_TYPE
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database.indexing import pointer_with_overlay
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
FOLDER = "/tmp/ann/s1"
IN_S1 = ANN.in_session(FOLDER)
IN_S2 = ANN.in_session("/tmp/ann/s2")
LIFE = "a" * 26
SECRET = "zanzibar"
REPORT = f"# Report\n\nThe {SECRET} figures are in [the appendix](/docs/appendix.md).\n"
ENGINES = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
CROSSINGS = ["move", "restore"]
BESIDE = ("/docs/appendix.md", "/docs/other.md")


class Facts(NamedTuple):
    """What the index holds of one live row."""

    chunked: bool
    indexable: bool
    encoded: bool
    fingerprint: tuple[Any, ...]
    chunks: int
    vectors: int
    lexical: int
    links: int


@asynccontextmanager
async def keeper_on(url_var: str | None) -> AsyncGenerator[DatabaseStorage]:
    """A keeper with ``/docs/appendix.md`` and a made folder, on SQLite or the server *url_var* names."""
    if url_var is None:
        storage = InMemoryStorage()
        try:
            yield await _prepared(storage)
        finally:
            await storage.close()
        return
    async with server_storage(url_var, embedder=HashEmbeddingProvider()) as storage:
        yield await _prepared(storage)


async def _prepared(storage: DatabaseStorage) -> DatabaseStorage:
    storage.keep_session_folders()
    assert await storage.make_session_folder(FOLDER, life=LIFE) == LIFE
    await written(storage, "/docs/appendix.md", "# Appendix\n\nNothing here.\n")
    return storage


async def written(storage: DatabaseStorage, path: str, body: str) -> None:
    assert (await storage.write(entries=[Entry(path=Path(path), content=body)], parents=True, authority=SYSTEM)).success


async def passed(storage: DatabaseStorage) -> None:
    done = await storage.rebuild()
    assert done.success, done.errors


async def facts(storage: DatabaseStorage, path: str) -> Facts:
    tables = storage._host.tables
    entry, chunks, docs, edges = tables.entry, tables.chunks, tables.lex_docs, tables.edges
    async with storage._host.session_factory() as session:
        row = (await session.execute(select(entry).where(entry.c.path == path, entry.c.deleted_at.is_(None)))).one()
        own = chunks.c.entry_id == row.entry_id
        newest = select(func.max(tables.gram_epochs.c.epoch)).scalar_subquery()
        extracted = (edges.c.edge_type == LINK_EDGE_TYPE) & (edges.c.provenance == EXTRACTED_PROVENANCE)
        counts = [
            select(func.count()).select_from(chunks).where(own),
            select(func.count()).select_from(chunks).where(own, chunks.c.embedding.isnot(None)),
            select(func.count()).select_from(docs).where(docs.c.entry_id == row.entry_id, docs.c.epoch == newest),
            select(func.count()).select_from(edges).where(edges.c.source_id == row.entry_id, extracted),
        ]
        chunk_rows, vectors, lexical, links = [(await session.execute(count)).scalar_one() for count in counts]
    fingerprint = (
        row.chunk_source_hash,
        row.chunk_generation,
        row.link_source_hash,
        row.link_generation,
        row.indexed_epoch,
    )
    return Facts(row.chunked, row.indexable, row.encoded, fingerprint, chunk_rows, vectors, lexical, links)


async def found(storage: DatabaseStorage, authority: Authority = SYSTEM, **scope: Any) -> list[str]:
    """The paths a search for the secret word returns, the appendix aside, which the vector leg may rank."""
    ranked = await storage.search(query=SECRET, authority=authority, **scope)
    assert ranked.success, ranked.errors
    return sorted(str(row.path) for row in ranked.rows if str(row.path) not in BESIDE)


async def crossed(storage: DatabaseStorage, how: str, source: str, dest: str) -> None:
    """Land the row at *source* at *dest*, by a move or by a delete and a restore with a destination."""
    if how == "move":
        moved = await storage.move(operations=[ResolvedPair(src=Path(source), dest=Path(dest))], authority=SYSTEM)
        assert moved.success, moved.errors
        return
    assert (await storage.delete(path=Path(source), authority=SYSTEM)).success
    restored = await storage.restore(path=Path(source), to=Path(dest), authority=SYSTEM)
    assert restored.success, restored.errors


# ---------------------------------------------------------------------------
# The chunk pass and the build
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_chunk_pass_stamps_a_file_beneath_tmp_and_makes_no_chunk(url_var: str | None) -> None:
    async with keeper_on(url_var) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await written(storage, "/docs/report.md", REPORT)

        await passed(storage)

        inside, outside = await facts(storage, f"{FOLDER}/report.md"), await facts(storage, "/docs/report.md")
        assert (inside.chunked, inside.indexable) == (True, False)
        assert (inside.chunks, inside.vectors, inside.lexical, inside.links) == (0, 0, 0, 0)
        assert (outside.chunked, outside.indexable, outside.encoded) == (True, True, True)
        assert outside.chunks >= 1 and outside.vectors == outside.chunks and outside.lexical >= 1
        assert outside.links == 1


async def test_a_rebuild_reads_no_row_beneath_tmp() -> None:
    """Guards a build that reads a row by its flags alone: one stamped as an indexed row is still passed over."""
    async with keeper_on(None) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await passed(storage)
        entry = storage._host.tables.entry
        as_indexed = update(entry).where(entry.c.path == f"{FOLDER}/report.md").values(indexable=True, encoded=False)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(as_indexed)
        await written(storage, "/docs/other.md", "another body\n")

        await passed(storage)

        inside = await facts(storage, f"{FOLDER}/report.md")
        assert (inside.lexical, inside.encoded, inside.fingerprint[-1]) == (0, False, None)
        assert (await facts(storage, "/docs/other.md")).lexical == 1


async def test_a_refresh_posts_no_row_beneath_tmp() -> None:
    """Guards the partial pass's two scans: a row stamped as awaiting its posting is posted by neither."""
    async with keeper_on(None) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await passed(storage)
        entry = storage._host.tables.entry
        as_indexed = update(entry).where(entry.c.path == f"{FOLDER}/report.md").values(indexable=True, encoded=False)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(as_indexed)
        await written(storage, "/docs/other.md", "another body\n")

        assert (await storage.refresh()).success

        inside = await facts(storage, f"{FOLDER}/report.md")
        assert (inside.lexical, inside.encoded, inside.fingerprint[-1]) == (0, False, None)
        assert (await facts(storage, "/docs/other.md")).encoded


async def test_a_storage_that_keeps_no_folders_indexes_its_own_tmp() -> None:
    storage = InMemoryStorage()
    try:
        await written(storage, f"{FOLDER}/report.md", f"the {SECRET} figures\n")
        assert await found(storage) == [f"{FOLDER}/report.md"]

        await passed(storage)

        inside = await facts(storage, f"{FOLDER}/report.md")
        assert (inside.chunked, inside.indexable, inside.encoded) == (True, True, True)
        assert inside.chunks == 1 and inside.lexical == 1
        assert await found(storage) == [f"{FOLDER}/report.md"]
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# Search and grep
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_search_returns_a_file_beneath_tmp_before_or_after_a_pass_to_any_caller(url_var: str | None) -> None:
    async with keeper_on(url_var) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await written(storage, "/docs/report.md", REPORT)
        assert (await storage.grant(path=Path("/"), principal="ann", level="read", authority=SYSTEM)).success

        for _ in ("before the pass", "after the pass"):
            for caller in (SYSTEM, ANN, IN_S1, IN_S2):
                assert await found(storage, caller) == ["/docs/report.md"], caller
            assert await found(storage, IN_S1, globs=(f"{FOLDER}/**",)) == []
            await passed(storage)


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_row_landed_beneath_tmp_with_its_index_rows_is_returned_by_no_search(url_var: str | None) -> None:
    """Guards the term on both ranked legs: a path rewritten by hand keeps its chunks, vectors and documents."""
    async with keeper_on(url_var) as storage:
        await written(storage, "/docs/report.md", REPORT)
        await passed(storage)
        assert await found(storage) == ["/docs/report.md"]
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(
                update(entry).where(entry.c.path == "/docs/report.md").values(path=f"{FOLDER}/landed.md")
            )

        assert await found(storage) == []
        assert await found(storage, IN_S1) == []


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_file_beneath_tmp_awaits_no_index_after_a_pass_and_its_session_still_greps_it(
    url_var: str | None,
) -> None:
    """Mutant: leave a passed file awaiting the index, and every caller's grep visits every file of every folder."""
    async with keeper_on(url_var) as storage:
        for number in range(8):
            await written(storage, f"{FOLDER}/report-{number}.md", REPORT)
        await written(storage, "/tmp/ann/s2/report.md", REPORT)
        await passed(storage)

        host = storage._host
        async with host.session_factory() as session:
            snapshot = await pointer_with_overlay(session, host.tables)
        assert snapshot.overlay_empty and (await facts(storage, f"{FOLDER}/report-0.md")).encoded
        own = await storage.grep(pattern=SECRET, authority=IN_S1)
        assert [str(row.path) for row in own.rows] == [f"{FOLDER}/report-{number}.md" for number in range(8)]
        other = await storage.grep(pattern=SECRET, authority=IN_S2)
        assert [str(row.path) for row in other.rows] == ["/tmp/ann/s2/report.md"]
        assert [str(row.path) for row in (await storage.grep(pattern=SECRET, authority=ANN)).rows] == []
        every = await storage.grep(pattern=SECRET, authority=SYSTEM)
        assert len(every.rows) == 9
        # A file written after the pass awaits it, and is found beside the passed ones.
        await written(storage, f"{FOLDER}/late.md", REPORT)
        again = await storage.grep(pattern=SECRET, authority=IN_S1)
        assert len(again.rows) == 9 and str(again.rows[0].path) == f"{FOLDER}/late.md"


async def test_a_grep_through_no_session_visits_no_passed_file_beneath_tmp() -> None:
    """Counted: the statements of a grep by a caller with no folder are the same at any number of passed files."""
    counts = []
    for files in (0, 40):
        async with keeper_on(None) as storage:
            for number in range(files):
                await written(storage, f"{FOLDER}/report-{number}.md", REPORT)
            await passed(storage)
            granted = await storage.grant(path=Path("/docs"), principal="ann", level="read", authority=SYSTEM)
            assert granted.success
            log = recorded(storage)
            assert (await storage.grep(pattern=SECRET, authority=ANN)).success
            counts.append(len(log.verbs()))
    assert counts[0] == counts[1]


async def test_grep_finds_a_sessions_own_text() -> None:
    async with keeper_on(None) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await written(storage, "/tmp/ann/s2/report.md", REPORT)

        own = await storage.grep(pattern=SECRET, authority=IN_S1)
        other = await storage.grep(pattern=SECRET, authority=IN_S2)

        assert [str(row.path) for row in own.rows] == [f"{FOLDER}/report.md"]
        assert [str(row.path) for row in other.rows] == ["/tmp/ann/s2/report.md"]


# ---------------------------------------------------------------------------
# A row that crosses /tmp
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", CROSSINGS)
@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_file_moved_into_a_folder_is_in_no_build_and_returned_by_no_search(
    url_var: str | None, how: str
) -> None:
    async with keeper_on(url_var) as storage:
        await written(storage, "/docs/report.md", REPORT)
        await passed(storage)
        before = await facts(storage, "/docs/report.md")
        assert (before.chunks, before.vectors, before.lexical, before.links) == (1, 1, 1, 1)

        await crossed(storage, how, "/docs/report.md", f"{FOLDER}/report.md")

        landed = await facts(storage, f"{FOLDER}/report.md")
        assert (landed.chunked, landed.indexable, landed.encoded) == (False, False, False)
        assert landed.fingerprint == (None, None, None, None, None)
        assert (landed.chunks, landed.vectors, landed.links) == (0, 0, 0)
        assert await found(storage) == []
        await written(storage, "/docs/other.md", "another body\n")
        await passed(storage)
        after = await facts(storage, f"{FOLDER}/report.md")
        assert (after.chunked, after.indexable) == (True, False)
        assert (after.chunks, after.vectors, after.lexical, after.links) == (0, 0, 0, 0)
        assert await found(storage) == []


@pytest.mark.parametrize("how", CROSSINGS)
@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_file_moved_out_of_a_folder_is_indexed_by_the_next_pass(url_var: str | None, how: str) -> None:
    async with keeper_on(url_var) as storage:
        await written(storage, f"{FOLDER}/report.md", REPORT)
        await passed(storage)
        inside = await facts(storage, f"{FOLDER}/report.md")
        assert (inside.chunked, inside.indexable, inside.chunks) == (True, False, 0)

        await crossed(storage, how, f"{FOLDER}/report.md", "/docs/report.md")

        landed = await facts(storage, "/docs/report.md")
        assert (landed.chunked, landed.encoded, landed.chunks) == (False, False, 0)
        assert landed.fingerprint == (None, None, None, None, None)
        assert await found(storage) == ["/docs/report.md"]
        await passed(storage)
        after = await facts(storage, "/docs/report.md")
        assert (after.chunked, after.indexable, after.encoded) == (True, True, True)
        assert (after.chunks, after.vectors, after.lexical, after.links) == (1, 1, 1, 1)
        assert await found(storage) == ["/docs/report.md"]


@pytest.mark.parametrize("how", CROSSINGS)
async def test_a_file_that_stays_on_one_side_of_tmp_keeps_its_index_rows(how: str) -> None:
    async with keeper_on(None) as storage:
        await written(storage, "/docs/report.md", REPORT)
        await passed(storage)
        before = await facts(storage, "/docs/report.md")

        await crossed(storage, how, "/docs/report.md", "/docs/kept.md")

        after = await facts(storage, "/docs/kept.md")
        assert (after.chunks, after.vectors, after.links) == (before.chunks, before.vectors, before.links)
        assert after.fingerprint[:4] == before.fingerprint[:4]


async def test_a_directory_moved_into_a_folder_carries_no_index_row_of_any_file_beneath_it() -> None:
    async with keeper_on(None) as storage:
        for n in range(3):
            await written(storage, f"/docs/set/part{n}.md", REPORT)
        await passed(storage)

        await crossed(storage, "move", "/docs/set", f"{FOLDER}/set")

        for n in range(3):
            landed = await facts(storage, f"{FOLDER}/set/part{n}.md")
            assert (landed.chunked, landed.indexable, landed.chunks, landed.links) == (False, False, 0, 0)
        directory = await facts(storage, f"{FOLDER}/set")
        assert directory.encoded
        assert await found(storage) == []
