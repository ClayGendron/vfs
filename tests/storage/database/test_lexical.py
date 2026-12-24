"""The lexical index's storage half: the epoch build, its publish and
reclaim parity with grams, the options fingerprint, the statistics
probe, the batch budgets, and the BM25 fidelity referees on sqlite.
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import partial
from typing import Any

from sqlalchemy import event, func, select, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import _url, begin_as_writer, writer_engine
from tests.support.lexical_fidelity import assert_lexical_fidelity, assert_two_round_fidelity
from tests.support.loop_ticks import LoopTicker
from tests.support.oracles.lexical import pure_score_blocks, pure_tokenize
from tests.support.oracles.postings import decode_postings, decode_varints
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models import lexical as lexical_model
from vfs.models.lexical import BM25_B, BM25_K1, SummaryRow, decode_summary, idf, term_weight
from vfs.models.rows import build_vfs_tables
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, indexing
from vfs.storage.backends.database import lexical as lexical_store
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.lexical import PageKey, TermStatistics, lexical_stats
from vfs.storage.backends.database.seams import installed

BODIES = {
    "/a.py": "def build_index(rows):\n    return PostingsBuilder(rows)\n",
    "/b.py": "rows = build_rows()\nrows.sort()\n",
    "/c.md": "The index is built from rows.\n",
}


async def _epoch(storage: DatabaseStorage) -> int | None:
    index_state = storage._host.tables.index_state
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(select(index_state.c.current_gram_epoch))).scalar_one()


async def _count(storage: DatabaseStorage, table: Any, epoch: int | None = None) -> int:
    stmt = select(func.count()).select_from(table)
    if epoch is not None:
        stmt = stmt.where(table.c.epoch == epoch)
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(stmt)).scalar_one()


async def _seeded(tmp_path) -> DatabaseStorage:
    storage = DatabaseStorage(url=_url(tmp_path))
    entries = [Entry(path=Path(path), content=body) for path, body in BODIES.items()]
    assert (await storage.write(entries=entries)).success is True
    assert (await storage.rebuild()).success is True
    return storage


async def _seed_lexical_rows(storage: DatabaseStorage, epoch: int) -> None:
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            tables.lex_stats.insert(), [{"epoch": epoch, "n_docs": 1, "avg_dl": 1.0, "k1": BM25_K1, "b": BM25_B}]
        )
        await conn.execute(
            tables.lex_df.insert(),
            [{"epoch": epoch, "term": "seed", "df": 1, "idf": 0.5, "max_weight": 0.5, "blocks": b""}],
        )
        await conn.execute(
            tables.lex_postings.insert(),
            [
                {
                    "epoch": epoch,
                    "term": "seed",
                    "block_no": 0,
                    "doc_count": 1,
                    "doc_ids": b"\x01\x01",
                    "tfs": b"\x01",
                    "dls": b"\x01",
                }
            ],
        )
        await conn.execute(
            tables.lex_docs.insert(), [{"epoch": epoch, "chunk_id": 1, "entry_id": "0" * 26, "dl": 1, "lex_ordinal": 1}]
        )
        await conn.execute(
            tables.lex_entry_ranges.insert(),
            [
                {
                    "epoch": epoch,
                    "entry_path": "/seeded.txt",
                    "entry_id": "0" * 26,
                    "ord_lo": 1,
                    "ord_hi": 1,
                    "entry_dl": 1,
                    "prefix_chunks": 1,
                    "prefix_dl": 1,
                }
            ],
        )


def _lexical_tables(storage: DatabaseStorage) -> tuple[Any, ...]:
    tables = storage._host.tables
    return (tables.lex_docs, tables.lex_entry_ranges, tables.lex_postings, tables.lex_df, tables.lex_stats)


class _Observed:
    """The active builder with a hook on every feed (a pyclass takes no new attributes)."""

    def __init__(self, inner: Any, on_add: Any) -> None:
        self._inner, self._on_add = inner, on_add

    def add_docs(self, docs: Any) -> Any:
        self._on_add(docs)
        return self._inner.add_docs(docs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class TestBuild:
    async def test_rebuild_builds_the_four_row_sets_under_the_gram_epoch(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        tables = storage._host.tables
        epoch = await _epoch(storage)
        assert epoch == 1
        async with storage._host.engine.connect() as conn:
            chunks = (
                await conn.execute(select(tables.chunks.c.id, tables.chunks.c.entry_id, tables.chunks.c.content))
            ).all()
            docs = (await conn.execute(select(tables.lex_docs).order_by(tables.lex_docs.c.chunk_id))).all()
            dfs = {row.term: row for row in await conn.execute(select(tables.lex_df))}
            blocks = (await conn.execute(select(tables.lex_postings))).all()
            stats = (await conn.execute(select(tables.lex_stats))).one()
        assert {row.epoch for row in docs} == {1} and {row.epoch for row in blocks} == {1} and stats.epoch == 1
        # One doc row per chunk with the exact emitted token count.
        tokens = {chunk.id: pure_tokenize(chunk.content) for chunk in chunks}
        assert {(row.chunk_id, row.entry_id, row.dl) for row in docs} == {
            (chunk.id, chunk.entry_id, len(tokens[chunk.id])) for chunk in chunks
        }
        n_docs = len(chunks)
        avg_dl = sum(len(t) for t in tokens.values()) / n_docs
        assert (stats.n_docs, stats.avg_dl, stats.k1, stats.b) == (n_docs, avg_dl, BM25_K1, BM25_B)
        # df/idf per term; every block decodes to the postings the tokens say.
        assert (dfs["rows"].df, dfs["rows"].idf) == (3, idf(3, n_docs))
        assert (dfs["postingsbuilder"].df, dfs["postingsbuilder"].idf) == (1, idf(1, n_docs))
        assert "the" in dfs and "is" in dfs  # no stop list
        postings = 0
        for row in blocks:
            assert row.block_no == 0  # three bodies: one block per term
            ids, tfs, dls = decode_postings(row.doc_ids), decode_varints(row.tfs), decode_varints(row.dls)
            assert row.doc_count == len(ids) == len(tfs) == len(dls)
            for chunk_id, tf, dl in zip(ids, tfs, dls, strict=True):
                assert tokens[chunk_id].count(row.term) == tf > 0
                assert len(tokens[chunk_id]) == dl
            summary = decode_summary(dfs[row.term].blocks)
            assert summary.first_ids.tolist() == [ids[0]]
            truth = max(term_weight(tf, dl, avg_dl, dfs[row.term].idf) for tf, dl in zip(tfs, dls, strict=True))
            assert summary.max_weights.tolist() == [truth] and dfs[row.term].max_weight == truth
            postings += row.doc_count
        assert postings == sum(len(set(t)) for t in tokens.values())
        await storage.close()

    async def test_the_fidelity_referee_holds_on_sqlite(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await assert_lexical_fidelity(storage)
        await storage.close()

    async def test_the_two_round_fetch_ranks_as_the_whole_fetch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await assert_two_round_fidelity(storage)
        await storage.close()

    async def test_an_empty_store_writes_the_stats_row_only(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.rebuild()).success is True
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            stats = (await conn.execute(select(tables.lex_stats))).one()
        assert (stats.epoch, stats.n_docs, stats.avg_dl, stats.k1, stats.b) == (1, 0, 0.0, BM25_K1, BM25_B)
        assert await _count(storage, tables.lex_docs) == 0
        assert await _count(storage, tables.lex_postings) == 0
        await storage.close()

    async def test_ineligible_entries_have_no_lexical_rows(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(indexing, "MAX_INDEXABLE_BYTES", 40)
        storage = DatabaseStorage(url=_url(tmp_path))
        small = Entry(path=Path("/small.py"), content="tiny_body = 1\n")
        big = Entry(path=Path("/big.py"), content="oversized_body = " + "x" * 80 + "\n")
        assert (await storage.write(entries=[small, big])).success is True
        assert (await storage.rebuild()).success is True
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            located = select(tables.entry.c.path, tables.entry.c.indexable, tables.lex_docs.c.chunk_id).select_from(
                tables.entry.outerjoin(tables.lex_docs, tables.lex_docs.c.entry_id == tables.entry.c.entry_id)
            )
            rows = {row.path: (row.indexable, row.chunk_id) for row in await conn.execute(located)}
            big_terms = (
                await conn.execute(select(tables.lex_df.c.term).where(tables.lex_df.c.term == "oversized_body"))
            ).all()
        assert rows["/small.py"][0] is True and rows["/small.py"][1] is not None
        assert rows["/big.py"] == (False, None)
        assert big_terms == []
        await storage.close()

    async def test_the_publish_invariant(self, tmp_path) -> None:
        """``encoded=True`` implies every chunk of the entry is in the current
        lexical epoch; an entry written after the build has no current rows."""
        storage = await _seeded(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/late.py"), content="late_arrival = True\n")])).success
        tables = storage._host.tables
        entry, chunks, docs = tables.entry, tables.chunks, tables.lex_docs

        def coverage(epoch: int) -> Any:
            joined = entry.outerjoin(chunks, chunks.c.entry_id == entry.c.entry_id).outerjoin(
                docs, (docs.c.chunk_id == chunks.c.id) & (docs.c.epoch == epoch)
            )
            columns = (entry.c.path, entry.c.encoded, chunks.c.id, docs.c.chunk_id)
            return select(*columns).select_from(joined).where(entry.c.kind == "file")

        async with storage._host.engine.connect() as conn:
            rows = (await conn.execute(coverage(1))).all()
        assert {row.path for row in rows} == {*BODIES, "/late.py"}
        for row in rows:
            if row.encoded:
                assert row.chunk_id == row.id, row.path  # every chunk of a covered entry is in the epoch
            else:
                assert row.path == "/late.py" and row.chunk_id is None
        assert (await storage.rebuild()).success is True
        async with storage._host.engine.connect() as conn:
            late = (await conn.execute(coverage(2).where(entry.c.path == "/late.py"))).all()
        assert len(late) == 1 and late[0].encoded is True and late[0].chunk_id == late[0].id
        await storage.close()

    async def test_a_trashed_entry_leaves_the_next_epoch(self, tmp_path) -> None:
        """Delete demotes ``encoded``; its chunk rows survive for restore but
        the next build must not index them (the scan's ``deleted_at`` gate).
        A delete alone pends no build — the invariant is one-directional —
        so a dirtying write forces the epoch that must exclude the trash."""
        storage = await _seeded(tmp_path)
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            trashed = (
                await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/a.py"))
            ).scalar_one()
        assert (await storage.delete(path=Path("/a.py"))).success is True
        assert (await storage.write(entries=[Entry(path=Path("/d.py"), content="fresh_body = 4\n")])).success
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 2
        async with storage._host.engine.connect() as conn:
            docs = (await conn.execute(select(tables.lex_docs).where(tables.lex_docs.c.entry_id == trashed))).all()
            dfs = {row.term: row.df for row in await conn.execute(select(tables.lex_df))}
        assert docs == []
        assert "postingsbuilder" not in dfs  # /a.py's own vocabulary is gone
        assert dfs["rows"] == 2  # df counts the two live bodies only
        await storage.close()

    def test_the_build_page_reads_no_entry_flag(self) -> None:
        """Guards: the build's page given back the entry terms, so the lexical feed re-tests the flags the
        posting scan already read, or a list of entries, so it grows a statement a page of them."""
        tables = build_vfs_tables()
        flags = ("chunked", "indexable", "encoded", "deleted_at", "indexed_epoch")
        for profile, dialect in ((SQLITE, sqlite.dialect()), (POSTGRESQL, postgresql.dialect())):
            for after in (None, PageKey("/a", 0, None), PageKey("/a", 0, 3)):
                sql = str(lexical_store.lexical_scan_page(tables, profile, after).compile(dialect=dialect))
                assert "vfs_chunks" in sql and "vfs_entries" in sql, (dialect.name, sql)
                assert not any(flag in sql for flag in flags) and " IN (" not in sql, (dialect.name, sql)
                assert ("LATERAL" in sql) == (profile is POSTGRESQL), (dialect.name, sql)

    async def test_the_build_cpu_hops_through_the_offload_pool(self, tmp_path, monkeypatch) -> None:
        hops: list[str] = []
        real = lexical_store.call_offloaded

        async def counting(executor: Any, fn: Any) -> Any:
            target = fn.func if isinstance(fn, partial) else fn
            hops.append(getattr(target, "__name__", repr(target)))
            return await real(executor, fn)

        monkeypatch.setattr(lexical_store, "call_offloaded", counting)
        storage = await _seeded(tmp_path)
        # One feed on three small bodies, the seal, then each drain until it answers None.
        assert hops == ["add_docs", "finish", "next_df_rows", "next_df_rows", "next_block_rows", "next_block_rows"]
        await storage.close()

    async def test_the_loop_keeps_ticking_through_a_slow_feed(self, tmp_path, monkeypatch) -> None:
        real_builder = lexical_store.lexical_builder
        ticker = LoopTicker()

        def hopping_builder() -> Any:
            return _Observed(real_builder(), lambda _d: ticker.hop())

        monkeypatch.setattr(lexical_store, "lexical_builder", hopping_builder)
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content="slow_body = 1\n")])).success is True
        ticker.start()
        result = await storage.rebuild()
        ticker.stop()
        assert result.success is True, result.errors
        assert ticker.hops >= 1  # the feed hopped off the loop and saw it turn
        await storage.close()


class TestFingerprint:
    async def test_a_bm25_constant_change_forces_a_rebuild(self, tmp_path, monkeypatch) -> None:
        storage = await _seeded(tmp_path)
        assert await _epoch(storage) == 1
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 1  # steady state is a no-op
        monkeypatch.setattr(lexical_model, "BM25_K1", 0.9)
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 2
        await storage.close()

    async def test_a_tokenizer_version_bump_forces_a_rebuild(self, tmp_path, monkeypatch) -> None:
        storage = await _seeded(tmp_path)
        monkeypatch.setattr(lexical_model, "TOKENIZER_VERSION", 2)
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 2
        await storage.close()

    async def test_a_block_size_or_codec_change_forces_a_rebuild(self, tmp_path, monkeypatch) -> None:
        storage = await _seeded(tmp_path)
        monkeypatch.setattr(lexical_model, "BLOCK_SIZE", 64)
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 2
        monkeypatch.setattr(lexical_model, "BLOCK_CODEC", "other")
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 3
        await storage.close()

    def test_the_declared_format_version(self) -> None:
        assert indexing.INDEX_FORMAT_VERSION == 5
        assert "tokenizer=1" in lexical_model.options_fingerprint()


class TestReclaim:
    async def test_a_rewrite_reclaims_the_old_epochs_lexical_rows(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content="rewritten_body = 2\n")])).success
        assert (await storage.rebuild()).success is True
        assert await _epoch(storage) == 2
        for table in _lexical_tables(storage):
            assert await _count(storage, table, epoch=1) == 0
            assert await _count(storage, table, epoch=2) > 0
        await storage.close()

    async def test_a_cas_loser_reclaims_its_lexical_build(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content="raced_body = 1\n")])).success
        index_state = storage._host.tables.index_state

        async def rival() -> None:
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(update(index_state).values(current_gram_epoch=99))

        with installed("rebuild:before-publish", rival):
            result = await storage.rebuild()
        assert result.success is False and result.errors[0].kind == ErrorKind.conflict
        for table in _lexical_tables(storage):
            assert await _count(storage, table) == 0
        await storage.close()

    async def test_reclaim_built_epoch_never_touches_the_published_rows(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        await _seed_lexical_rows(storage, 7)
        # Begun as a verb's writer is: a plain transaction that then writes is refused if the rebuild's statistics
        # pass commits in between.
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            assert (await indexing.reclaim_built_epoch(session, storage._host.tables, 7)).success is True
        for table in _lexical_tables(storage):
            assert await _count(storage, table, epoch=7) == 0
            assert await _count(storage, table, epoch=1) > 0
        await storage.close()

    async def test_a_rival_build_collides_into_a_clean_conflict(self, tmp_path, monkeypatch) -> None:
        """A rival's committed lexical rows at the minted epoch are a
        stale snapshot, redriven, and an exhausted redrive is a conflict."""
        storage = DatabaseStorage(url=_url(tmp_path))
        monkeypatch.setattr(storage._host, "_retry_attempts", 2)
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content="collide_body = 1\n")])).success
        await _seed_lexical_rows(storage, 1)  # only the lexical stats row: the postings insert never collides
        result = await storage.rebuild()
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.conflict
        await storage.close()


class TestTermStatistics:
    async def test_probes_the_summary_rows_and_the_corpus_row(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            probe = ["rows", "rows", "absent_term", "index"]
            stats = await lexical_stats(session, tables, storage._host.profile, (1,), probe, 100)
        assert isinstance(stats, TermStatistics)
        assert stats.n_docs == 3 and stats.avg_dl > 0 and (stats.k1, stats.b) == (BM25_K1, BM25_B)
        rows = stats.terms["rows"]
        assert isinstance(rows, SummaryRow) and (rows.df, rows.idf) == (3, idf(3, 3))
        assert rows.max_weight == max(decode_summary(rows.blocks).max_weights)
        assert stats.terms["index"].df == 2
        assert "absent_term" not in stats.terms
        await storage.close()

    async def test_an_unbuilt_epoch_answers_zero_documents(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        async with storage._host.session_factory() as session:
            stats = await lexical_stats(session, storage._host.tables, storage._host.profile, (42,), ["rows"], 100)
        assert stats == TermStatistics({}, 0, 0.0, BM25_K1, BM25_B, {})
        await storage.close()

    async def test_the_probe_chunks_by_the_membership_budget(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        probes: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            # A statistics pass's ANALYZE of the table can land in the window; it is not the probe's.
            if "lex_df" in statement and not is_statistics_statement(statement):
                probes.append(statement)

        terms = [f"t{i}" for i in range(7)] + ["rows"]
        async with storage._host.session_factory() as session:
            stats = await lexical_stats(session, storage._host.tables, storage._host.profile, (1,), terms, 3)
        assert len(probes) == 4  # eight distinct terms beside one epoch at a budget of three: two a statement
        assert set(stats.terms) == {"rows"}
        await storage.close()


class TestBatchBudgets:
    async def test_inserts_split_by_the_row_budget(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(lexical_store, "_LEXICAL_INSERT_ROWS", 2)
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path(path), content=body) for path, body in BODIES.items()]
        assert (await storage.write(entries=entries)).success is True
        inserts: list[tuple[str, int]] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.startswith("INSERT INTO vfs_lex_"):
                inserts.append((statement.split(" ")[2], len(parameters) if executemany else 1))

        assert (await storage.rebuild()).success is True
        by_table: dict[str, list[int]] = {}
        for table, rows in inserts:
            by_table.setdefault(table, []).append(rows)
        assert by_table["vfs_lex_stats"] == [1]
        assert by_table["vfs_lex_docs"] == [2, 1]  # three chunks at a budget of two
        assert by_table["vfs_lex_entry_ranges"] == [2, 1]
        assert all(rows <= 2 for rows in by_table["vfs_lex_df"]) and len(by_table["vfs_lex_df"]) > 1
        assert all(rows <= 2 for rows in by_table["vfs_lex_postings"]) and len(by_table["vfs_lex_postings"]) > 1
        await storage.close()

    async def test_feeds_flush_at_the_byte_budget(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(lexical_store, "_TOKENIZE_BATCH_BYTES", 8)
        feeds: list[int] = []
        real_builder = lexical_store.lexical_builder
        monkeypatch.setattr(
            lexical_store, "lexical_builder", lambda: _Observed(real_builder(), lambda docs: feeds.append(len(docs)))
        )
        storage = await _seeded(tmp_path)
        assert feeds == [1] * 3  # every body outsizes the budget: one per feed
        await storage.close()

    async def test_the_scan_reads_keyset_pages_never_an_open_cursor(self, tmp_path, monkeypatch) -> None:
        """A write between batches on a connection with an open cursor is
        refused by drivers without multiple active result sets; the scan
        must fetch each page whole before the build writes."""
        monkeypatch.setattr(lexical_store, "_SCAN_PAGE_ROWS", 1)
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path(path), content=body) for path, body in BODIES.items()]
        assert (await storage.write(entries=entries)).success is True
        pages: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.startswith("SELECT") and "vfs_chunks.content" in statement and "content_hash" not in statement:
                pages.append(statement)

        assert (await storage.rebuild()).success is True
        async with storage._host.engine.connect() as conn:
            rows = (await conn.execute(select(func.count()).select_from(storage._host.tables.entry))).scalar_one()
        assert len(pages) == rows + 1  # one row per page, a file's chunk or an entry with none, plus the empty page
        assert all("LIMIT" in p and "(vfs_entries.path, vfs_entries.name_generation) >" in p for p in pages[1:])
        await storage.close()

    def test_the_declared_budgets(self) -> None:
        assert lexical_store._LEXICAL_INSERT_ROWS == 20_000
        assert lexical_store._TOKENIZE_BATCH_BYTES == 4 * 1024 * 1024
        assert lexical_store._SCAN_PAGE_ROWS == 4_096


async def _summaries(storage: DatabaseStorage, epoch: int) -> dict[str, tuple[int, float]]:
    df = storage._host.tables.lex_df
    async with storage._host.engine.connect() as conn:
        rows = await conn.execute(select(df.c.term, df.c.df, df.c.idf).where(df.c.epoch == epoch))
        return {row.term: (row.df, row.idf) for row in rows}


async def _corpus(storage: DatabaseStorage, epoch: int) -> tuple[int, float, float, float]:
    stats = storage._host.tables.lex_stats
    stmt = select(stats.c.n_docs, stats.c.avg_dl, stats.c.k1, stats.c.b).where(stats.c.epoch == epoch)
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(stmt)).one()._tuple()


async def _refreshed(storage: DatabaseStorage, files: dict[str, str]) -> int:
    """*files* written and refreshed into one delta; its epoch."""
    entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
    assert (await storage.write(entries=entries)).success is True
    assert (await storage.refresh()).success is True
    epochs = storage._host.tables.gram_epochs
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(select(func.max(epochs.c.epoch)))).scalar_one()


class TestDeltaStatistics:
    async def test_delta_idfs_follow_the_overlay_law(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        base = await _summaries(storage, 1)
        base_n = (await _corpus(storage, 1))[0]
        delta = await _refreshed(storage, {"/d.txt": "rows wombat wombat\n", "/e.txt": "rows alone here\n"})
        found = await _summaries(storage, delta)
        delta_n = (await _corpus(storage, delta))[0]
        assert delta_n == 2 and found["rows"] == (2, base["rows"][1])
        assert found["wombat"] == (1, idf(1, base_n + delta_n))  # the delta's whole count, not the term's
        await storage.close()

    async def test_each_delta_counts_its_own_documents(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        base_row = await _corpus(storage, 1)
        first = await _refreshed(storage, {f"/q{n}.txt": f"quokka note {n}\n" for n in range(2)})
        second = await _refreshed(storage, {f"/r{n}.txt": f"quokka entry {n}\n" for n in range(3)})
        assert await _corpus(storage, 1) == base_row
        for epoch, count in ((first, 2), (second, 3)):
            n_docs, _avg, k1, b = await _corpus(storage, epoch)
            assert (n_docs, k1, b) == (count, base_row[2], base_row[3])
            assert (await _summaries(storage, epoch))["quokka"] == (count, idf(count, base_row[0] + count))
        await storage.close()

    async def test_concatenated_segments_rank_as_the_oracle_does(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        await _refreshed(storage, {"/q.txt": "quokka rows rows\n", "/s.txt": "quokka index\n"})
        await _refreshed(storage, {"/t.txt": "quokka quokka rows\n"})
        tables, host = storage._host.tables, storage._host
        postings, df = tables.lex_postings, tables.lex_df
        terms = ["quokka", "rows", "index"]
        async with host.session_factory() as session:
            live = await indexing.live_set(session, tables, 1)
            stats = await lexical_stats(session, tables, host.profile, live, terms, 100)
            present = [term for term in terms if term in stats.terms]
            ranked = await lexical_store.chunk_ranking(
                session, tables, live, stats, present, 10, None, host.profile, 100
            )
            slots = (await session.execute(select(df.c.epoch, df.c.term, df.c.idf, df.c.blocks))).all()
            blocks = (await session.execute(select(postings))).all()
        assert len(live) == 3 and stats.avg_dl == (await _corpus(storage, 1))[1]
        base_epoch = live[0]
        held = [row for row in slots if row.term in present]
        assert len(held) > len(present)  # a term held by more than one segment is more than one slot
        maxima = {(row.epoch, row.term): decode_summary(bytes(row.blocks)).max_weights for row in slots}

        def oracle_for(is_base: bool) -> list[lexical_store.SegmentHit]:
            seg = [row for row in held if (row.epoch == base_epoch) is is_base]
            idx = {(row.epoch, row.term): pos for pos, row in enumerate(seg)}
            seg_blocks = [
                lexical_model.ScoreBlock(
                    idx[(row.epoch, row.term)],
                    maxima[(row.epoch, row.term)][row.block_no],
                    bytes(row.doc_ids),
                    bytes(row.tfs),
                    bytes(row.dls),
                )
                for row in blocks
                if (row.epoch, row.term) in idx
            ]
            hits = pure_score_blocks(seg_blocks, [row.idf for row in seg], stats.avg_dl, 10)
            return [lexical_store.SegmentHit(is_base, doc_id, score) for doc_id, score in hits]

        expected = sorted(oracle_for(True) + oracle_for(False), key=lambda h: (-h.score, not h.is_base, h.doc_id))[:10]
        assert ranked == expected
        await storage.close()

    def test_a_slot_bound_fetches_a_superset_of_the_flat_bound(self) -> None:
        def summary(firsts: list[int], maxima: list[float]) -> lexical_model.BlockSummary:
            return decode_summary(lexical_model.encode_summary(firsts, maxima))

        base, delta, other = ([1, 300, 600], [0.5, 2.0, 0.4]), ([900, 1200], [1.8, 0.3]), ([5, 700], [0.6, 0.6])
        candidates, scores, theta = [10, 320, 650, 950, 1250], [1.0, 2.5, 0.6, 2.4, 0.4], 2.3
        flat = lexical_model.select_blocks(
            [summary(base[0] + delta[0], base[1] + delta[1]), summary(*other)], candidates, scores, theta
        )
        per_slot = [summary(*base), summary(*delta), summary(*other)]
        slots = lexical_model.select_blocks(per_slot, candidates, scores, theta)
        sliced = {*slots[0], *(len(base[0]) + number for number in slots[1])}
        assert set(flat[0]) <= sliced and set(flat[1]) <= set(slots[2])

    def test_base_term_idfs_stmt_uses_engine_specific_binding(self) -> None:
        tables = build_vfs_tables()
        probe = ["alpha", "beta"]
        sq_sql = str(
            lexical_store._base_term_idfs_stmt(tables.lex_df, 1, probe, SQLITE).compile(dialect=sqlite.dialect())
        )
        pg_sql = str(
            lexical_store._base_term_idfs_stmt(tables.lex_df, 1, probe, POSTGRESQL).compile(
                dialect=postgresql.dialect()
            )
        )
        gen_sql = str(
            lexical_store._base_term_idfs_stmt(tables.lex_df, 1, probe, GENERIC).compile(dialect=postgresql.dialect())
        )
        assert "json_each" in sq_sql and "CROSS JOIN" in sq_sql
        assert "ANY (" in pg_sql
        assert " IN (" in gen_sql and "json_each" not in gen_sql and "ANY (" not in gen_sql


class TestDriftTracking:
    async def test_record_stale_keeps_a_row_there_and_writes_nothing_on_the_generic_floor(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        tables, host = storage._host.tables, storage._host
        statements: list[str] = []
        e1 = "01ARZ3NDEKTSV4RRFFQ69G5FA1"
        e2 = "01ARZ3NDEKTSV4RRFFQ69G5FA2"
        e3 = "01ARZ3NDEKTSV4RRFFQ69G5FA3"

        @event.listens_for(host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        async with host.session_factory() as session:
            await lexical_store.record_stale(session, tables, SQLITE, 30, [])
            assert statements == []
            # The upsert path keeps a row already there, within a call and across calls.
            await lexical_store.record_stale(session, tables, SQLITE, 30, [(e1, "/x"), (e1, "/x"), (e2, "/y")])
            await lexical_store.record_stale(session, tables, SQLITE, 30, [(e2, "/y"), (e1, "/z")])
            # The generic floor sends no range, so it records nothing.
            statements.clear()
            await lexical_store.record_stale(session, tables, GENERIC, 30, [(e3, "/w")])
            assert statements == []
            await session.commit()
        drift = tables.lex_drift
        async with host.engine.connect() as conn:
            rows = (await conn.execute(select(drift.c.entry_id, drift.c.path).where(drift.c.epoch == 0))).all()
        assert sorted(tuple(row) for row in rows) == [(e1, "/x"), (e1, "/z"), (e2, "/y")]
        await storage.close()

    async def test_the_engine_side_recorders_send_nothing_for_no_file_nor_on_the_generic_floor(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        tables, host = storage._host.tables, storage._host
        # The seeding rebuild's statistics pass runs in a task of its own; its statements are not the recorders'.
        await host.settle_statistics()
        statements: list[str] = []
        held = "01ARZ3NDEKTSV4RRFFQ69G5FA1"

        @event.listens_for(host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        async with host.session_factory() as session:
            for profile, roots in ((SQLITE, []), (GENERIC, [held])):
                at = datetime.now(UTC)
                await lexical_store.record_trashed_beneath(session, tables, profile, 30, roots, at)
                await lexical_store.record_indexed(session, tables, profile, 30, roots)
            assert statements == []
            await lexical_store.record_indexed(session, tables, SQLITE, 30, [held])
            assert [sql.split()[0] for sql in statements] == ["BEGIN", "INSERT"]
        await storage.close()

    async def test_a_pass_a_delete_and_a_move_record_where_base_numbers_are_stale_and_a_rebuild_reclaims_them(
        self, tmp_path
    ) -> None:
        storage = await _seeded(tmp_path)
        tables, host = storage._host.tables, storage._host
        drift = tables.lex_drift

        async def held() -> list[tuple[int, str]]:
            async with host.engine.connect() as conn:
                return sorted(tuple(row) for row in await conn.execute(select(drift.c.epoch, drift.c.path)))

        assert (await storage.write(entries=[Entry(path=Path("/new.txt"), content="fresh delta words\n")])).success
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content="replaced alpha words\n")])).success
        # A write records nothing: the pass that posts it records where it indexed each file.
        assert await held() == []
        assert (await storage.refresh()).success
        assert await held() == [(0, "/a.py"), (0, "/new.txt")]
        assert (await storage.delete(paths=[Path("/b.py")])).success
        assert await held() == [(0, "/a.py"), (0, "/b.py"), (0, "/new.txt")]
        moved = [ResolvedPair(src=Path("/c.md"), dest=Path("/c_moved.md"))]
        assert (await storage.move(operations=moved)).success
        assert await held() == [(0, "/a.py"), (0, "/b.py"), (0, "/c.md"), (0, "/c_moved.md"), (0, "/new.txt")]
        assert (await storage.rebuild()).success
        assert await held() == []
        await storage.close()

    def test_sealing_is_one_statement_on_postgres_and_two_elsewhere(self) -> None:
        drift = build_vfs_tables().lex_drift
        (dropped,) = lexical_store._sealing_statements(drift, POSTGRESQL, None)
        assert str(dropped.compile(dialect=postgresql.dialect())).startswith("DELETE FROM vfs_lex_drift")
        (sealed,) = lexical_store._sealing_statements(drift, POSTGRESQL, 4)
        sql = str(sealed.compile(dialect=postgresql.dialect()))
        assert "DELETE FROM vfs_lex_drift" in sql and "RETURNING" in sql and "ON CONFLICT DO NOTHING" in sql
        moved, cleared = lexical_store._sealing_statements(drift, SQLITE, 4)
        sql = str(moved.compile(dialect=sqlite.dialect()))
        assert sql.startswith("INSERT INTO vfs_lex_drift") and "ON CONFLICT DO NOTHING" in sql
        assert str(cleared.compile(dialect=sqlite.dialect())).startswith("DELETE FROM vfs_lex_drift")
        (dropped,) = lexical_store._sealing_statements(drift, GENERIC, 4)
        assert str(dropped.compile(dialect=sqlite.dialect())).startswith("DELETE FROM vfs_lex_drift")

    async def test_reconcile_drift_returns_early_when_drifted_entries_not_in_base(self, tmp_path) -> None:
        storage = await _seeded(tmp_path)
        tables, host = storage._host.tables, storage._host
        system = Authority.system()
        bob = Authority.of(Principal("bob"))
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success
        assert (await storage.grant(path=Path("/a.py"), principal="bob", level="read", authority=system)).success
        assert (await storage.grant(path=Path("/delta.py"), principal="bob", level="read", authority=system)).success
        # A delta-only file moved: its row finds its numbers in the delta, not in the base.
        assert (
            await storage.write(entries=[Entry(path=Path("/delta.py"), content="delta_only_token\n")], authority=system)
        ).success
        assert (await storage.refresh()).success
        assert (
            await storage.move(
                operations=[ResolvedPair(src=Path("/delta.py"), dest=Path("/delta_moved.py"))], authority=system
            )
        ).success
        async with host.engine.connect() as conn:
            drifted = (await conn.execute(select(tables.lex_drift.c.path))).scalars().all()
        assert sorted(drifted) == ["/delta.py", "/delta_moved.py"]
        res = await storage.search(query="PostingsBuilder", limit=5, authority=bob)
        assert res.success is True
        assert [str(hit.path) for hit in res.rows] == ["/a.py"]
        await storage.close()
