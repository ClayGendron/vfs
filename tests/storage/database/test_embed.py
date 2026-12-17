"""The embed step of rebuild against real sqlite rows: every chunk embedded and the
space stamped, the chunk-row cache (dedup and carry-over), migration on a model
change, resume after a provider failure, the timeout and ``Retry-After``, the lease
through a slow batch, the batcher's laws, and the identity refusals at first touch.
"""

from __future__ import annotations

import asyncio
from itertools import chain
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import _url, writer_engine
from tests.support.embedding_doubles import InputRefusedError, RateLimitedError, ResponseStatusError, ScriptedProvider
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.embedding import Embedded, HashEmbeddingProvider
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig
from vfs.paths import Path
from vfs.results import ErrorKind, Maintenance, ResultError, Severity, refused
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import embed as embed_module
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.embed import EmbedRow, token_batched, truncated_for
from vfs.storage.backends.database.maintenance import claim_index_lease, lease_lost
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.results import EmbeddingReport
    from vfs.storage.backends.database.dialects import DialectProfile

CORPUS = {
    "/a.txt": "alpha bravo charlie\n",
    "/b.txt": "delta echo foxtrot\n",
    "/c.txt": "golf hotel india\n",
    "/d.txt": "juliet kilo lima\n",
    "/e.txt": "mike november oscar\n",
}


def _long_body(tail: str) -> str:
    paragraphs = [f"paragraph {i} " + "word " * 120 + "\n\n" for i in range(8)]
    return "".join(paragraphs) + tail


class _WaitsForBeats(ScriptedProvider):
    """A provider whose batch returns once *beaten* is set, when the rebuild heartbeat has fired enough times.

    Proves the loop stayed free while the provider waited: a held loop
    cannot beat, so the event is never set and the run's deadline ends
    the test.
    """

    def __init__(self, beaten: asyncio.Event) -> None:
        super().__init__()
        self._beaten = beaten

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        await self._beaten.wait()
        return await super().embed_documents(texts)


async def _fresh(tmp_path: Any, files: dict[str, str] | None = None, **kwargs: Any) -> DatabaseStorage:
    storage = DatabaseStorage(url=_url(tmp_path), **kwargs)
    entries = [Entry(path=Path(path), content=body) for path, body in (files or CORPUS).items()]
    assert (await storage.write(entries=entries, parents=True)).success is True
    return storage


async def _vectors(storage: DatabaseStorage) -> dict[int, list[float] | None]:
    chunks = storage._host.tables.chunks
    async with storage._host.engine.connect() as conn:
        rows = await conn.execute(select(chunks.c.id, chunks.c.embedding).order_by(chunks.c.id))
        return {row.id: (None if row.embedding is None else list(row.embedding)) for row in rows}


async def _identity(storage: DatabaseStorage) -> tuple[str | None, int | None]:
    meta = storage._host.tables.meta
    async with storage._host.engine.connect() as conn:
        row = (await conn.execute(select(meta.c.embedding_model, meta.c.embedding_dimension))).one()
        return (row.embedding_model, row.embedding_dimension)


async def _landed(storage: DatabaseStorage) -> list[tuple[str, list[float] | None]]:
    """Every chunk row's text with its vector, in id order."""
    chunks = storage._host.tables.chunks
    async with storage._host.engine.connect() as conn:
        rows = await conn.execute(select(chunks.c.content, chunks.c.embedding).order_by(chunks.c.id))
        return [(row.content, None if row.embedding is None else list(row.embedding)) for row in rows]


def _near(stored: list[float], expected: list[float]) -> bool:
    return len(stored) == len(expected) and all(abs(a - b) < 1e-5 for a, b in zip(stored, expected, strict=True))


async def _made_stale(storage: DatabaseStorage) -> None:
    """Backdate the running lease past its TTL, as a run stalled past it leaves the row; the holder stays."""
    index_state = storage._host.tables.index_state
    stale = maintenance_module._now_ms() - maintenance_module.INDEX_LEASE_TTL_MS - 1_000
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(index_state).values(lease_heartbeat=stale))


class _SpacedProvider(ScriptedProvider):
    """A scripted provider whose vectors depend on its model, so two models of one width land apart."""

    def vector(self, text: str) -> list[float]:
        return super().vector(f"{self.model_id}\n{text}")


def _embedding(result: Maintenance) -> EmbeddingReport:
    """The embedding report of an index pass, which a pass with a provider always holds."""
    report = result.embedding
    assert report is not None
    return report


class TestStep:
    async def test_rebuild_embeds_every_chunk_and_stamps_the_space(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(max_batch_inputs=2)
        storage = await _fresh(tmp_path, embedder=provider)
        result = await storage.rebuild()
        assert result.success is True, result.errors
        vectors = await _vectors(storage)
        assert len(vectors) == len(CORPUS) and all(v is not None and len(v) == 4 for v in vectors.values())
        assert all(abs(sum(x * x for x in v) - 1.0) < 1e-6 for v in vectors.values() if v is not None)
        assert _embedding(result).model_dump() == {
            "model": "scripted/fake@4",
            "embedded": 5,
            "cached": 0,
            "tokens": sum(provider.estimate_tokens(body) for body in CORPUS.values()),
            "requests": 3,
            "truncated": 0,
            "unembedded": 0,
            "refused": 0,
        }
        assert await _identity(storage) == ("scripted/fake@4", 4)
        assert storage._host.embedding_identity == ("scripted/fake@4", 4)
        again = await storage.rebuild()
        assert again.success is True and _embedding(again).embedded == 0 and _embedding(again).requests == 0
        await storage.close()

    async def test_no_provider_means_no_step_and_no_report(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        result = await storage.rebuild()
        assert result.success is True and result.embedding is None and result.rendering is None
        assert not result.model_extra
        assert all(v is None for v in (await _vectors(storage)).values())
        assert await _identity(storage) == (None, None)
        assert storage.embedder is None
        await storage.close()

    async def test_identical_text_across_entries_embeds_once(self, tmp_path: Any) -> None:
        provider = ScriptedProvider()
        files = {"/x/LICENSE": "license text\n", "/y/LICENSE": "license text\n", "/z/LICENSE": "license text\n"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert provider.batches == [["license text\n"]]
        assert (_embedding(result).embedded, _embedding(result).cached) == (1, 2)
        vectors = await _vectors(storage)
        assert len({tuple(v) for v in vectors.values() if v is not None}) == 1
        await storage.close()

    async def test_a_later_page_borrows_a_vector_already_stored(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "EMBED_PAGE_ROWS", 1)
        provider = ScriptedProvider()
        files = {"/x/LICENSE": "license text\n", "/y/LICENSE": "license text\n", "/other.txt": "other\n"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert sorted(chain.from_iterable(provider.batches)) == ["license text\n", "other\n"]
        assert (_embedding(result).embedded, _embedding(result).cached) == (2, 1)
        await storage.close()

    async def test_a_hash_embedded_in_an_earlier_run_is_lent_from_the_table(self, tmp_path: Any) -> None:
        provider = ScriptedProvider()
        storage = await _fresh(tmp_path, {"/x/LICENSE": "license text\n"}, embedder=provider)
        assert (await storage.rebuild()).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/y/LICENSE"), content="license text\n")], parents=True)
        ).success
        result = await storage.rebuild()
        assert (_embedding(result).embedded, _embedding(result).cached, _embedding(result).requests) == (0, 1, 0)
        assert len({tuple(v) for v in (await _vectors(storage)).values() if v is not None}) == 1
        await storage.close()

    def test_the_zero_vector_stays_zero_under_normalisation(self) -> None:
        assert embed_module.unit_vector([0.0, 0.0]) == [0.0, 0.0]
        assert embed_module.unit_vector([3.0, 4.0]) == [0.6, 0.8]

    async def test_a_failed_write_back_ends_the_step_with_its_failure(self, tmp_path: Any, monkeypatch) -> None:
        provider = ScriptedProvider()
        storage = await _fresh(tmp_path, embedder=provider)
        failure = refused("rebuild", ResultError(kind=ErrorKind.internal, message="write broke"))

        async def failing(session: Any, **_kwargs: Any) -> Maintenance:
            return failure

        monkeypatch.setattr(maintenance_module, "write_vectors", failing)
        result = await storage.rebuild()
        assert result.success is False and result.errors[0].message == "write broke"
        await storage.close()

    async def test_a_failed_migration_ends_the_step_with_its_failure(self, tmp_path: Any, monkeypatch) -> None:
        storage = await _fresh(tmp_path, embedder=ScriptedProvider(model="one"))
        assert (await storage.rebuild()).success is True
        await storage.close()
        other = DatabaseStorage(url=_url(tmp_path), embedder=ScriptedProvider(model="two"))
        failure = refused("rebuild", ResultError(kind=ErrorKind.internal, message="clear broke"))

        async def failing(session: Any, tables: Any) -> Maintenance:
            return failure

        monkeypatch.setattr(maintenance_module, "clear_embeddings", failing)
        result = await other.rebuild()
        assert result.success is False and result.errors[0].message == "clear broke"
        await other.close()

    async def test_a_resplit_carries_vectors_onto_unchanged_chunks(self, tmp_path: Any) -> None:
        provider = ScriptedProvider()
        storage = await _fresh(tmp_path, {"/doc.md": _long_body("first ending\n")}, embedder=provider)
        assert (await storage.rebuild()).success is True
        before = await _vectors(storage)
        assert len(before) >= 3
        sent = sum(len(batch) for batch in provider.batches)
        assert sent == len(before)
        rewritten = Entry(path=Path("/doc.md"), content=_long_body("second ending\n"))
        assert (await storage.write(entries=[rewritten])).success is True
        result = await storage.rebuild()
        after = await _vectors(storage)
        assert len(after) == len(before) and all(v is not None for v in after.values())
        resent = sum(len(batch) for batch in provider.batches) - sent
        assert resent == 1 and _embedding(result).embedded == 1  # only the changed tail chunk
        assert _embedding(result).cached == 0  # carry-over is not a provider-side cache hit
        await storage.close()

    async def test_a_model_change_migrates_the_whole_space(self, tmp_path: Any) -> None:
        first = ScriptedProvider(model="one")
        storage = await _fresh(tmp_path, embedder=first)
        assert (await storage.rebuild()).success is True
        old = await _vectors(storage)
        await storage.close()
        second = ScriptedProvider(model="two")
        storage = DatabaseStorage(url=_url(tmp_path), embedder=second)
        assert (await storage.first_touch()).success is True
        assert storage._host.embedding_stale is True
        result = await storage.rebuild()
        assert result.success is True, result.errors
        assert _embedding(result).embedded == len(CORPUS) and len(second.batches) >= 1
        assert await _identity(storage) == ("scripted/two@4", 4)
        assert storage._host.embedding_stale is False
        new = await _vectors(storage)
        assert set(new) == set(old) and all(v is not None for v in new.values())
        await storage.close()

    async def test_a_provider_failure_stops_the_step_and_the_next_run_resumes(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(max_batch_inputs=2, fail_after=1)
        storage = await _fresh(tmp_path, embedder=provider, embed_concurrency=1)
        result = await storage.rebuild()
        assert result.success is True
        [record] = result.errors
        assert record.kind == ErrorKind.unavailable and record.severity == Severity.warning
        assert record.retryable is True and record.data == {"provider": "scripted/fake@4"}
        assert "RuntimeError: provider down" in record.message
        assert (_embedding(result).embedded, _embedding(result).unembedded) == (2, 3)
        assert await _identity(storage) == ("scripted/fake@4", 4)  # the first batch stamped
        provider.fail_after = None
        resumed = await storage.rebuild()
        assert resumed.success is True and resumed.errors == []
        assert (_embedding(resumed).embedded, _embedding(resumed).unembedded) == (3, 0)
        assert all(v is not None for v in (await _vectors(storage)).values())
        await storage.close()

    async def test_a_failure_before_any_vector_leaves_the_space_unstamped(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(fail_after=0)
        storage = await _fresh(tmp_path, embedder=provider)
        result = await storage.rebuild()
        assert result.success is True and _embedding(result).unembedded == len(CORPUS)
        assert await _identity(storage) == (None, None)
        assert storage._host.embedding_identity is None
        await storage.close()

    async def test_a_timeout_is_classified_and_the_rest_stays_null(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(delay=0.5)
        storage = await _fresh(tmp_path, embedder=provider, embed_timeout_seconds=0.01)
        result = await storage.rebuild()
        assert result.success is True
        [record] = result.errors
        assert record.kind == ErrorKind.unavailable and "TimeoutError" in record.message
        assert _embedding(result).unembedded == len(CORPUS)
        await storage.close()

    async def test_retry_after_is_honoured_once(self, tmp_path: Any, monkeypatch) -> None:
        slept: list[float] = []
        real_sleep = asyncio.sleep

        async def recording(delay: float) -> None:
            slept.append(delay)
            await real_sleep(0)

        # The retry's own sleep, never the loop's: patching asyncio.sleep itself would make the
        # heartbeat spin without yielding and starve the rebuild, which once hung the suite.
        monkeypatch.setattr(embed_module, "sleep", recording)
        provider = ScriptedProvider(max_batch_inputs=3, failures=[RateLimitedError({"retry-after-ms": "250"})])
        storage = await _fresh(tmp_path, embedder=provider, embed_concurrency=1)
        result = await storage.rebuild()
        assert result.success is True and result.errors == []
        assert slept == [0.25]
        assert _embedding(result).requests == 2 and _embedding(result).unembedded == 0
        await storage.close()

    async def test_a_refusal_that_keeps_refusing_ends_the_step(self, tmp_path: Any, monkeypatch) -> None:
        async def instant(delay: float) -> None:
            return None

        monkeypatch.setattr(embed_module, "sleep", instant)
        provider = ScriptedProvider(fail_after=0, error=RateLimitedError({"retry-after": "1"}))
        storage = await _fresh(tmp_path, embedder=provider)
        result = await storage.rebuild()
        assert "RateLimitedError" in result.errors[0].message
        await storage.close()

    def test_retry_after_is_read_only_from_an_http_shaped_refusal(self) -> None:
        assert embed_module._retry_after_seconds(RuntimeError("x")) is None
        assert embed_module._retry_after_seconds(RateLimitedError({"retry-after": "soon"})) is None
        assert embed_module._retry_after_seconds(RateLimitedError({})) is None
        assert embed_module._retry_after_seconds(RateLimitedError({"retry-after": "2.5"})) == 2.5

    async def test_a_lost_lease_stops_between_pages(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "EMBED_PAGE_ROWS", 2)
        provider = ScriptedProvider(fail_after=0)
        storage = await _fresh(tmp_path, embedder=provider)
        assert (await storage.rebuild()).success is True  # chunk rows exist, every vector NULL
        provider.fail_after = None
        lost = asyncio.Event()
        tables = storage._host.tables
        claimed = await storage._execute_maintenance(
            "rebuild", lambda s: claim_index_lease(s, tables, "MINE"), Maintenance
        )
        assert claimed.success is True

        async def rival() -> None:
            lost.set()

        with installed("rebuild:before-embed", rival):
            result = await maintenance_module._embed_step(storage._maintenance(), tables, lost, "MINE")
        assert result.success is False and result.errors[0].kind == ErrorKind.conflict
        vectors = await _vectors(storage)
        assert sum(v is not None for v in vectors.values()) == 2  # the page in flight landed; nothing more
        await storage.close()

    async def test_the_beat_keeps_ticking_through_a_slow_batch(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "INDEX_LEASE_HEARTBEAT_SECONDS", 0.02)
        beats = 0
        paged = False
        beaten = asyncio.Event()
        provider = _WaitsForBeats(beaten)
        storage = await _fresh(tmp_path, {"/a.txt": "slow body\n"}, embedder=provider)

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            # A fence is the same UPDATE as a beat: count only after the step's first page is read.
            nonlocal beats, paged
            paged = paged or (statement.startswith("SELECT") and "vfs_chunks.embedding IS NULL" in statement)
            beat = statement.startswith("UPDATE") and "lease_heartbeat" in statement
            if paged and beat and "lease_holder=" not in statement:
                beats += 1
                if beats == 5:
                    beaten.set()

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        result = await storage.rebuild()
        assert result.success is True and _embedding(result).unembedded == 0
        assert beats >= 5  # the heartbeat ran while the provider waited: the loop stayed free
        await storage.close()

    async def test_trashed_entries_are_not_embedded_nor_counted(self, tmp_path: Any) -> None:
        provider = ScriptedProvider()
        storage = await _fresh(tmp_path, embedder=provider)
        assert (await storage.rebuild()).success is True
        chunks = storage._host.tables.chunks
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(update(chunks).values(embedding=None))
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        result = await storage.rebuild()
        assert (_embedding(result).embedded, _embedding(result).unembedded) == (len(CORPUS) - 1, 0)
        await storage.close()

    async def test_the_in_memory_default_is_the_hashing_provider(self) -> None:
        storage = InMemoryStorage()
        assert isinstance(storage.embedder, HashEmbeddingProvider)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha beta")])).success is True
        result = await storage.rebuild()
        assert _embedding(result).model == "hash/blake2b-tokens-bigrams@64" and _embedding(result).unembedded == 0
        await storage.close()

    async def test_the_phases_failure_short_circuits_the_step(self, tmp_path: Any, monkeypatch) -> None:
        provider = ScriptedProvider()
        storage = await _fresh(tmp_path, embedder=provider)

        async def broken(session, tables, profile, parameter_budget, membership_budget, executor, **_kw):
            return refused("rebuild", ResultError(kind=ErrorKind.internal, message="chunk broke"))

        monkeypatch.setattr(maintenance_module, "chunk_dirty", broken)
        result = await storage.rebuild()
        assert result.success is False and provider.batches == []
        await storage.close()

    async def test_a_landing_after_the_lease_was_taken_commits_nothing(self, tmp_path: Any) -> None:
        """Guards: the embed landing taken out of the fence, so a lapsed run lands a retired model's vectors
        on rows the holder's migration cleared, under the holder's identity, for good."""
        old, new = _SpacedProvider(model="old"), _SpacedProvider(model="new")
        files = {**CORPUS, "/f.txt": "papa quebec romeo\n"}
        early, late = dict(list(files.items())[:3]), dict(list(files.items())[3:])
        lapsed = await _fresh(tmp_path, early, embedder=old)
        assert (await lapsed.rebuild()).success is True
        assert (await lapsed.write(entries=[Entry(path=Path(p), content=b) for p, b in late.items()])).success
        holder = DatabaseStorage(url=_url(tmp_path), embedder=new)
        arrived, released = [asyncio.Event(), asyncio.Event()], [asyncio.Event(), asyncio.Event()]

        async def hold() -> None:
            for arrival, release in zip(arrived, released, strict=True):
                if not arrival.is_set():
                    arrival.set()
                    await release.wait()
                    return

        with installed("rebuild:before-embed", hold):
            first = asyncio.create_task(lapsed.rebuild())
            await arrived[0].wait()
            await _made_stale(lapsed)
            second = asyncio.create_task(holder.rebuild())
            await arrived[1].wait()
            released[0].set()
            lost = await first
            released[1].set()
            won = await second
        assert lease_lost(lost), lost.errors
        assert won.success is True, won.errors
        assert await _identity(holder) == (new.model_id, 4)
        landed = await _landed(holder)
        assert len(landed) == len(files)
        for content, vector in landed:
            assert vector is not None and _near(vector, embed_module.unit_vector(new.vector(content))), content
        await holder.close()
        await lapsed.close()

    async def test_a_migration_after_the_lease_was_taken_clears_nothing(self, tmp_path: Any) -> None:
        """Guards: the embed migration taken out of the fence, so a lapsed run on a new model clears
        every vector and the identity the holder's run just left."""
        old, new = _SpacedProvider(model="old"), _SpacedProvider(model="new")
        holder = await _fresh(tmp_path, embedder=old)
        assert (await holder.rebuild()).success is True
        lapsed = DatabaseStorage(url=_url(tmp_path), embedder=new)
        assert (await lapsed.write(entries=[Entry(path=Path("/late.txt"), content="sierra tango uniform\n")])).success
        arrived, released = asyncio.Event(), asyncio.Event()

        async def hold() -> None:
            if not arrived.is_set():
                arrived.set()
                await released.wait()

        with installed("rebuild:before-reclaim", hold):
            first = asyncio.create_task(lapsed.rebuild())
            await arrived.wait()
            await _made_stale(lapsed)
            assert (await holder.rebuild()).success is True
            released.set()
            lost = await first
        assert lease_lost(lost), lost.errors
        assert await _identity(holder) == (old.model_id, 4)
        landed = await _landed(holder)
        assert len(landed) == len(CORPUS) + 1
        for content, vector in landed:
            assert vector is not None and _near(vector, embed_module.unit_vector(old.vector(content))), content
        await holder.close()
        await lapsed.close()


class TestBatcher:
    @staticmethod
    def _rows(*sizes: int) -> list[EmbedRow]:
        return [EmbedRow(i, f"h{i}", "x" * size) for i, size in enumerate(sizes)]

    def test_inputs_cap_cuts_exactly(self) -> None:
        provider = ScriptedProvider(max_batch_inputs=2)
        batches = list(token_batched(self._rows(4, 4, 4, 4, 4), provider))
        assert [len(batch) for batch in batches] == [2, 2, 1]

    def test_tokens_cut_at_the_headroom_and_a_giant_rides_alone(self) -> None:
        # 120 tokens of cap plan to 100; rows of 40/40/40 tokens fill two per batch.
        provider = ScriptedProvider(max_batch_inputs=100, max_batch_tokens=120)
        batches = list(token_batched(self._rows(160, 160, 160, 4000, 160), provider))
        assert [[row.id for row in batch] for batch in batches] == [[0, 1], [2], [3], [4]]

    def test_empty_input_yields_nothing(self) -> None:
        assert list(token_batched([], ScriptedProvider())) == []

    def test_truncation_cuts_to_the_per_input_cap_by_the_estimator(self) -> None:
        provider = ScriptedProvider(max_input_tokens=10)
        assert truncated_for("short", provider) == "short"
        cut = truncated_for("y" * 400, provider)
        assert provider.estimate_tokens(cut) <= 10 and len(cut) == 40
        assert truncated_for("z" * 400, ScriptedProvider()) == "z" * 400  # no cap

    async def test_over_cap_inputs_are_truncated_and_counted(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(max_input_tokens=2)
        storage = await _fresh(tmp_path, {"/a.txt": "a" * 40 + "\n", "/b.txt": "bb\n"}, embedder=provider)
        result = await storage.rebuild()
        assert _embedding(result).truncated == 1
        sent = sorted(chain.from_iterable(provider.batches), key=len)
        assert [len(sent[0]), provider.estimate_tokens(sent[1])] == [3, 2] and 6 <= len(sent[1]) <= 8
        await storage.close()


class TestIdentity:
    def test_a_native_column_and_an_embedder_of_different_widths_refuse_at_construction(self, tmp_path: Any) -> None:
        with pytest.raises(ValueError, match="8-wide column"):
            DatabaseStorage(
                url=_url(tmp_path), embedder=ScriptedProvider(4), native_embedding=NativeEmbeddingConfig(dimension=8)
            )

    def test_the_step_knobs_are_validated(self, tmp_path: Any) -> None:
        with pytest.raises(ValueError, match="embed_concurrency"):
            DatabaseStorage(url=_url(tmp_path), embed_concurrency=0)
        with pytest.raises(ValueError, match="embed_timeout_seconds"):
            DatabaseStorage(url=_url(tmp_path), embed_timeout_seconds=0)

    async def test_a_stored_width_other_than_the_native_columns_refuses_at_first_touch(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path, embedder=ScriptedProvider(4))
        assert (await storage.rebuild()).success is True
        await storage.close()
        wider = DatabaseStorage(url=_url(tmp_path), native_embedding=NativeEmbeddingConfig(dimension=8))
        result = await wider.first_touch()
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid and "8 wide" in result.errors[0].message
        await wider.close()

    async def test_a_stored_model_mismatch_is_stale_not_refused(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path, embedder=ScriptedProvider(4, model="one"))
        assert (await storage.rebuild()).success is True
        await storage.close()
        other = DatabaseStorage(url=_url(tmp_path), embedder=ScriptedProvider(4, model="two"))
        assert (await other.first_touch()).success is True
        assert other._host.embedding_identity == ("scripted/one@4", 4) and other._host.embedding_stale is True
        await other.close()
        none = DatabaseStorage(url=_url(tmp_path))
        assert (await none.first_touch()).success is True
        assert none._host.embedding_stale is False  # nothing configured, nothing to compare
        await none.close()


# ---------------------------------------------------------------------------
# Refusals — a batch refused for its input is split, a text refused alone is set aside
# ---------------------------------------------------------------------------

CJK = "漢" * 200
LONG_MD = f"# One\n\n{CJK}\n\n# Two\n\n" + "alpha bravo " * 250 + "\n\n# Three\n\n" + "charlie delta " * 200 + "\n"


def _non_ascii(text: str) -> int:
    """The double's real count: one token per non-ASCII character, ASCII free."""
    return sum(1 for ch in text if ord(ch) > 127)


def _sent(provider: ScriptedProvider) -> list[str]:
    return [text for call in provider.calls for text in call]


def _refusal_warnings(result: Maintenance) -> list[ResultError]:
    return [e for e in result.errors if e.kind is ErrorKind.invalid]


async def _refusal_rows(storage: DatabaseStorage) -> list[tuple[str, str, int, int]]:
    table = storage._host.tables.embed_refusals
    async with storage._host.engine.connect() as conn:
        rows = await conn.execute(
            select(table.c.content_hash, table.c.model_id, table.c.max_input_tokens, table.c.max_batch_tokens)
        )
        return [tuple(row) for row in rows]


class TestRefusals:
    async def test_a_batch_refused_for_its_size_is_split_until_it_fits(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=len, real_batch_tokens=300, max_batch_tokens=300, max_batch_inputs=64)
        files = {f"/alice/{i}.txt": "漢" * 30 + f"{i:02d}" for i in range(40)}
        files.update({f"/bob/{i}.txt": f"bob file {i}" for i in range(10)})
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert result.errors == []
        assert (_embedding(result).unembedded, _embedding(result).refused) == (0, 0)
        assert all(v is not None for v in (await _vectors(storage)).values())
        assert embed_module.EMBED_CANARY not in _sent(provider)
        await storage.close()

    async def test_a_text_refused_alone_is_set_aside_and_never_resent(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        files = {"/w/long.md": CJK + "\n", **{f"/w/{i}.txt": f"plain file {i}\n" for i in range(9)}}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert _embedding(result).refused == 1 and _embedding(result).unembedded == 0
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]
        [warning] = _refusal_warnings(result)
        assert warning.severity is Severity.warning and warning.retryable is False
        assert str(warning.path) == "/w/long.md" and warning.data is not None
        assert warning.data["paths"] == ["/w/long.md"]
        assert sum(v is not None for v in (await _vectors(storage)).values()) == 9
        provider.calls.clear()
        again = await storage.rebuild()
        assert provider.calls == [] and _refusal_warnings(again) == []
        assert _embedding(again).refused == 1
        await storage.close()

    async def test_a_refusal_survives_the_resplit_and_covers_twins(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        storage = await _fresh(tmp_path, {"/w/long.md": LONG_MD}, embedder=provider)
        first = await storage.rebuild()
        assert _embedding(first).refused == 1
        refused_text = next(text for text in _sent(provider) if CJK in text)
        provider.calls.clear()
        edited = LONG_MD.replace("charlie delta", "echo foxtrot")
        copy = LONG_MD.replace("alpha bravo", "golf hotel")
        writes = [Entry(path=Path("/w/long.md"), content=edited), Entry(path=Path("/w/copy.md"), content=copy)]
        assert (await storage.write(entries=writes)).success is True
        second = await storage.rebuild()
        assert second.success is True
        assert refused_text not in _sent(provider)
        assert provider.calls != []
        assert _embedding(second).refused == 2 and _embedding(second).unembedded == 0
        await storage.close()

    async def test_a_provider_refusing_the_canary_ends_the_step_and_records_nothing(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(refuse_all=True, max_batch_inputs=8)
        files: dict[str, str] = {f"/{name}.txt": f"{name} body\n" for name in "abcd"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert len(provider.calls) == 8 and provider.calls[-1] == [embed_module.EMBED_CANARY]
        [record] = result.errors
        assert record.kind is ErrorKind.unavailable and "InputRefusedError" in record.message
        assert await _refusal_rows(storage) == []
        assert _embedding(result).unembedded == 4
        await storage.close()

    async def test_a_provider_turning_mid_step_records_nothing(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "EMBED_PAGE_ROWS", 2)
        provider = ScriptedProvider(refuse_all_after=1, max_batch_inputs=8)
        files: dict[str, str] = {f"/{name}.txt": f"{name} body\n" for name in "abcd"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert sum(v is not None for v in (await _vectors(storage)).values()) == 2
        assert await _refusal_rows(storage) == []
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        await storage.close()

    async def test_an_auth_refusal_is_transient(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(status_error=InputRefusedError(401))
        storage = await _fresh(tmp_path, embedder=provider)
        result = await storage.rebuild()
        assert len(provider.calls) == 1
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        assert await _refusal_rows(storage) == []
        await storage.close()

    async def test_a_model_change_gives_refused_texts_another_try(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        files = {"/w/long.md": CJK + "\n", "/w/a.txt": "plain\n"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        assert _embedding(await storage.rebuild()).refused == 1
        provider.model_id, provider.real_input_tokens = "scripted/two@4", None
        provider.calls.clear()
        result = await storage.rebuild()
        assert any(CJK in text for text in _sent(provider))
        assert (_embedding(result).refused, _embedding(result).unembedded) == (0, 0)
        assert await _refusal_rows(storage) == []
        await storage.close()
        lone = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        (tmp_path / "solo").mkdir()
        solo = await _fresh(tmp_path / "solo", {"/w/long.md": CJK + "\n"}, embedder=lone)
        assert _embedding(await solo.rebuild()).refused == 1
        assert await _identity(solo) == ("scripted/fake@4", 4)
        lone.model_id, lone.real_input_tokens = "scripted/two@4", None
        assert _embedding(await solo.rebuild()).refused == 0
        assert all(v is not None for v in (await _vectors(solo)).values())
        await solo.close()

    @pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
    async def test_a_raised_cap_gives_refused_texts_another_try(self, tmp_path: Any, env_var: str | None) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50, max_input_tokens=1_000)
        files = {"/w/long.md": CJK + "\n", "/w/a.txt": "plain\n"}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        if env_var is None:
            storage = await _fresh(tmp_path, files, embedder=provider)
            await self._raise_the_cap(storage, provider)
            await storage.close()
            return
        async with server_storage(env_var, embedder=provider) as storage:
            assert (await storage.write(entries=entries, parents=True)).success is True
            await self._raise_the_cap(storage, provider)

    @staticmethod
    async def _raise_the_cap(storage: DatabaseStorage, provider: ScriptedProvider) -> None:
        assert _embedding(await storage.rebuild()).refused == 1
        provider.max_input_tokens = 2_000
        provider.calls.clear()
        again = await storage.rebuild()
        assert any(CJK in text for text in _sent(provider))
        assert again.success is True and [e.kind for e in again.errors] == [ErrorKind.invalid]
        rows = await _refusal_rows(storage)
        assert [(model, cap) for _, model, cap, _ in rows] == [("scripted/fake@4", 2_000)]
        provider.calls.clear()
        await storage.rebuild()
        assert provider.calls == []

    async def test_a_transient_failure_beside_a_refusal_records_nothing(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(max_batch_inputs=1, failures=[InputRefusedError(400), RuntimeError("down")])
        storage = await _fresh(tmp_path, embedder=provider, embed_concurrency=1)
        result = await storage.rebuild()
        assert embed_module.EMBED_CANARY not in _sent(provider)
        assert await _refusal_rows(storage) == []
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        await storage.close()

    async def test_a_recorded_refusal_never_stops_the_step(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "EMBED_PAGE_ROWS", 1)
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        storage = await _fresh(tmp_path, {"/w/long.md": CJK + "\n"}, embedder=provider)
        plain = [Entry(path=Path(f"/w/{i}.txt"), content=f"plain file {i}\n") for i in range(3)]
        assert (await storage.write(entries=plain)).success is True
        result = await storage.rebuild()
        vectors = await _vectors(storage)
        assert vectors[min(vectors)] is None  # the refused chunk is on the first page
        assert _embedding(result).unembedded == 0
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]
        await storage.close()

    async def test_splitting_never_holds_a_slot_at_concurrency_one(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=len, real_batch_tokens=300, max_batch_tokens=300, max_batch_inputs=64)
        files = {f"/alice/{i}.txt": "漢" * 30 + f"{i:02d}" for i in range(40)}
        storage = await _fresh(tmp_path, files, embedder=provider, embed_concurrency=1)
        # A split that held its slot would wait on itself forever, until the run's deadline ends the test.
        result = await storage.rebuild()
        assert result.errors == [] and _embedding(result).unembedded == 0
        await storage.close()

    @pytest.mark.parametrize("status", [400, 413, 422])
    @pytest.mark.parametrize("shape", ["exception", "response"])
    async def test_an_input_refusal_is_read_from_either_place(self, tmp_path: Any, status: int, shape: str) -> None:
        def refusal() -> Exception:
            return InputRefusedError(status) if shape == "exception" else ResponseStatusError(status)

        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50, refusal_error=refusal)
        storage = await _fresh(tmp_path, {"/w/long.md": CJK + "\n", "/w/a.txt": "plain\n"}, embedder=provider)
        result = await storage.rebuild()
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]
        assert len(await _refusal_rows(storage)) == 1
        await storage.close()

    @pytest.mark.parametrize(
        "error",
        [ResponseStatusError(400, {"retry-after": "0"}), ResponseStatusError(404)],
        ids=["retry-after", "not-found"],
    )
    async def test_a_refusal_with_retry_after_or_another_status_is_transient(
        self, tmp_path: Any, monkeypatch, error: Exception
    ) -> None:
        async def instant(delay: float) -> None:
            return None

        monkeypatch.setattr(embed_module, "sleep", instant)
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50, refusal_error=lambda: error)
        storage = await _fresh(tmp_path, {"/w/long.md": CJK + "\n"}, embedder=provider)
        result = await storage.rebuild()
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        assert await _refusal_rows(storage) == []
        await storage.close()

    async def test_a_raised_batch_cap_gives_refused_texts_another_try(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50, max_batch_tokens=8_000)
        storage = await _fresh(tmp_path, {"/w/long.md": CJK + "\n"}, embedder=provider)
        assert _embedding(await storage.rebuild()).refused == 1
        provider.max_batch_tokens = 9_000
        provider.calls.clear()
        await storage.rebuild()
        assert any(CJK in text for text in _sent(provider))
        assert [cap for _, _, _, cap in await _refusal_rows(storage)] == [9_000]
        await storage.close()

    async def test_the_warning_names_every_refused_entry_in_chunk_order(self, tmp_path: Any) -> None:
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        storage = await _fresh(tmp_path, {"/w/a.md": CJK + "\n"}, embedder=provider)
        for path, body in (("/w/b.md", CJK + "\n"), ("/w/z.md", "字" * 200 + "\n"), ("/w/p.txt", "plain\n")):
            assert (await storage.write(entries=[Entry(path=Path(path), content=body)])).success is True
        result = await storage.rebuild()
        [warning] = result.errors
        assert warning.kind is ErrorKind.invalid and str(warning.path) == "/w/a.md"
        assert warning.data is not None and warning.data["refused"] == 3
        assert warning.data["paths"] == ["/w/a.md", "/w/b.md", "/w/z.md"]
        await storage.close()

    async def test_the_warning_lists_at_most_a_page_of_paths(self, tmp_path: Any, monkeypatch) -> None:
        monkeypatch.setattr(maintenance_module, "EMBED_PAGE_ROWS", 2)
        provider = ScriptedProvider(token_of=_non_ascii, real_input_tokens=50)
        files = {f"/w/{i}.md": chr(0x4E00 + i) * 200 + "\n" for i in range(3)}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        [warning] = result.errors
        assert warning.data is not None and warning.data["refused"] == 3 and len(warning.data["paths"]) == 2
        await storage.close()

    async def test_a_half_that_answered_lands_beside_its_siblings_failure(self, tmp_path: Any) -> None:
        # One batch of four is refused for its size; the left half answers, the right half fails transiently.
        provider = ScriptedProvider(
            max_batch_inputs=8, failures=[InputRefusedError(400)], token_of=len, real_batch_tokens=10_000
        )
        files: dict[str, str] = {f"/{name}.txt": f"{name} body\n" for name in "abcd"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        real = provider.embed_documents

        async def right_half_fails(texts: Sequence[str]) -> Embedded:
            if len(provider.calls) == 2:
                provider.calls.append(list(texts))
                raise RuntimeError("down")
            return await real(texts)

        provider.embed_documents = right_half_fails
        result = await storage.rebuild()
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        assert sum(v is not None for v in (await _vectors(storage)).values()) == 2
        await storage.close()

    async def test_a_left_half_that_fails_transiently_ends_the_split(self, tmp_path: Any) -> None:
        # The batch of four is refused; its left half fails transiently, so the right half is never sent.
        provider = ScriptedProvider(max_batch_inputs=8, failures=[InputRefusedError(400), RuntimeError("down")])
        files: dict[str, str] = {f"/{name}.txt": f"{name} body\n" for name in "abcd"}
        storage = await _fresh(tmp_path, files, embedder=provider)
        result = await storage.rebuild()
        assert len(provider.calls) == 2
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        assert await _refusal_rows(storage) == []
        await storage.close()

    async def test_a_provider_answering_too_few_vectors_ends_the_step_classified(self, tmp_path: Any) -> None:
        class Short(ScriptedProvider):
            async def embed_documents(self, texts: Sequence[str]) -> Embedded:
                answer = await super().embed_documents(texts)
                return Embedded(answer.vectors[:-1], answer.tokens)

        storage = await _fresh(tmp_path, embedder=Short(max_batch_inputs=8))
        result = await storage.rebuild()
        [record] = result.errors
        assert record.kind is ErrorKind.unavailable and "ValueError" in record.message
        await storage.close()


class TestEmbedDialectPaths:
    def test_refusals_probe_uses_engine_specific_key_shape(self) -> None:
        tables = build_vfs_tables()
        hashes = ["a" * 64, "b" * 64]
        key = ("model/v1", 8_192, -1)
        sq_sql = str(
            embed_module._refusals_probe_stmt(tables.embed_refusals, hashes, key, SQLITE).compile(
                dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        pg_sql = str(
            embed_module._refusals_probe_stmt(tables.embed_refusals, hashes, key, POSTGRESQL).compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        gen_sql = str(
            embed_module._refusals_probe_stmt(tables.embed_refusals, hashes, key, GENERIC).compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        assert "json_each" in sq_sql and "CROSS JOIN" in sq_sql
        assert " IN (" in pg_sql and "CAST(" not in pg_sql
        assert "CAST(" in gen_sql

    @pytest.mark.parametrize("native_cfg", [NativeEmbeddingConfig(dimension=4), None], ids=["pgvector", "bytea"])
    @pytest.mark.parametrize("profile", [POSTGRESQL, SQLITE], ids=["postgres", "sqlite"])
    async def test_a_page_of_vectors_binds_one_vector_to_a_row(
        self, native_cfg: NativeEmbeddingConfig | None, profile: DialectProfile
    ) -> None:
        """Guards: a page of vectors packed into one statement, a message and a memory peak that grow with the page.

        At 4,096 rows of 1,536 dimensions that was one 133.8 MB message, refused whole under a statement timeout.
        """
        pg_dialect = postgresql.dialect()
        executed: list[tuple[Any, Any]] = []

        class _Bind:
            dialect = pg_dialect

        class _Session:
            def get_bind(self) -> _Bind:
                return _Bind()

            async def execute(self, stmt: Any, params: Any = None, **_kwargs: Any) -> None:
                executed.append((stmt, params))

        tables = build_vfs_tables(native_embedding=native_cfg)
        pairs = [(n, [float(n), 0.0, 0.0, 0.0]) for n in range(1, 6)]
        await embed_module.write_vectors(
            cast("Any", _Session()),
            tables,
            pairs,
            None,
            refused=(),
            key=("m", -1, -1),
            profile=profile,
            membership_budget=100,
        )
        [(stmt, params)] = executed
        packed = [value for value in stmt.compile(dialect=pg_dialect).params.values() if isinstance(value, list)]
        assert packed == []
        assert [(row["b_id"], row["b_vec"]) for row in params] == pairs
