"""The vector leg of search against real sqlite rows (sqlite-vec): a hit only the vectors can
find, the fusion of both legs, the ladder's two rungs, the records a mount emits when the leg
cannot run, the tier inference, the query-vector cache, and the Rust referee's verdict."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import Column, Float, Integer, MetaData, Table, event, select
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import _url
from tests.support.embedding_doubles import ScriptedProvider
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.embedding import Embedded, HashEmbeddingProvider, estimate_tokens
from vfs.models import Entry, SearchHit
from vfs.models.vector import cosine_topk, pack_vector
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.dialects import PGVECTOR_ITERATIVE_SCAN, POSTGRESQL
from vfs.storage.backends.database.distance import cosine_distance, nearest
from vfs.storage.backends.database.embed import ann_indexed
from vfs.storage.backends.database.rights import Resolution, RightsCache, resolve_authority, visibility_clauses
from vfs.storage.ranking import RRF, Convex, Ranker

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

    from vfs.results import Ranking


class PlantedProvider:
    """Vectors from a table: a document's vector is the query's when the table pairs them.

    Every text embeds to the hash vector unless *plants* names it; a
    planted text embeds to the vector of the key it is planted under, so
    a query can be made semantically identical to one document and
    unrelated to every other, whatever the words say.
    """

    def __init__(self, plants: dict[str, str], dimension: int = 32) -> None:
        self._hash = HashEmbeddingProvider(dimension)
        self._plants = plants
        self.dimension = dimension
        self.model_id = f"planted/fake@{dimension}"
        self.max_input_tokens = None
        self.max_batch_inputs = 64
        self.max_batch_tokens = None
        self.queries: list[str] = []

    def estimate_tokens(self, text: str) -> int:
        return estimate_tokens(text)

    def _vector(self, text: str) -> list[float]:
        return self._hash.embed_batch([self._plants.get(text, text)])[0]

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._vector(text)

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        return Embedded([self._vector(text) for text in texts], len(texts))


FILES = {
    "/notes/one.md": "alpha bravo charlie\n",
    "/notes/two.md": "delta echo foxtrot\n",
    "/src/three.py": "golf hotel india\n",
    "/src/four.py": "juliet kilo lima\n",
}


async def _indexed(tmp_path: Any, files: dict[str, str] | None = None, **kwargs: Any) -> DatabaseStorage:
    storage = DatabaseStorage(url=_url(tmp_path), **kwargs)
    entries = [Entry(path=Path(path), content=body) for path, body in (files or FILES).items()]
    assert (await storage.write(entries=entries, parents=True)).success is True
    assert (await storage.rebuild()).success is True
    return storage


def _paths(result: Any) -> list[str]:
    return [str(o.path) for o in result.rows]


def _legs(result: Ranking) -> dict[str, Any]:
    assert result.legs is not None
    return result.legs


class TestTheLeg:
    async def test_a_document_only_the_vectors_know_is_found(self, tmp_path: Any) -> None:
        # "meaning" shares no word with any file; its vector is two.md's.
        provider = PlantedProvider({"meaning": FILES["/notes/two.md"]})
        storage = await _indexed(tmp_path, embedder=provider)
        result = await storage.search(query="meaning", limit=2)
        assert result.success is True, result.errors
        assert _paths(result)[0] == "/notes/two.md" and result.rows[0].score == 1.0
        legs = _legs(result)
        assert legs["lexical"] == {"hits": 0, "terms": []}
        assert legs["vector"]["tier"] == "native_exact" and legs["vector"]["model"] == provider.model_id
        assert legs["vector"]["hits"] == len(FILES) and legs["vector"]["depth"] == search_module.VECTOR_DEPTH_FLOOR
        assert legs["fusion"] == "Convex({'vector': 0.5, 'lexical': 0.5})"
        [region] = result.rows[0].regions
        assert region.content == FILES["/notes/two.md"] and region.preview is not None
        assert result.errors == []
        await storage.close()

    async def test_both_legs_fuse_and_a_document_both_know_wins(self, tmp_path: Any) -> None:
        # "alpha" is a word of one.md; its vector is planted as four.py's.
        provider = PlantedProvider({"alpha": FILES["/src/four.py"]})
        storage = await _indexed(tmp_path, embedder=provider)
        result = await storage.search(query="alpha", limit=4)
        paths = _paths(result)
        assert set(paths[:2]) == {"/notes/one.md", "/src/four.py"}
        lexical_only = await storage.search(query="alpha", limit=4, globs=("notes/**",))
        assert _paths(lexical_only)[0] == "/notes/one.md"
        heavy = DatabaseStorage(
            url=_url(tmp_path), embedder=provider, ranker=Ranker(fusion=Convex({"vector": 0.9, "lexical": 0.1}))
        )
        assert _paths(await heavy.search(query="alpha", limit=1)) == ["/src/four.py"]
        rank_only = DatabaseStorage(url=_url(tmp_path), embedder=provider, ranker=Ranker(fusion=RRF(k=1)))
        rrf = await rank_only.search(query="alpha", limit=4)
        assert set(_paths(rrf)[:2]) == {"/notes/one.md", "/src/four.py"}
        assert _legs(rrf)["fusion"] == "RRF(k=1, weights={'vector': 1.0, 'lexical': 1.0})"
        await storage.close()
        await heavy.close()
        await rank_only.close()

    async def test_scores_stay_on_the_unit_scale_best_first(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider(16))
        result = await storage.search(query="alpha bravo", limit=4)
        scores = [o.score for o in result.rows]
        assert scores[0] == 1.0 and scores == sorted(scores, reverse=True) and scores[-1] == 0.0
        for row in result.rows:
            assert row.regions and row.regions[0].score == row.score
        await storage.close()

    async def test_the_narrow_rung_merges_per_chunk_lists_and_the_wide_rung_gates(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = PlantedProvider({"meaning": FILES["/src/four.py"]})
        storage = await _indexed(tmp_path, embedder=provider)
        narrow = await storage.search(query="meaning", globs=("src/**",))
        assert _paths(narrow)[0] == "/src/four.py" and set(_paths(narrow)) == {"/src/four.py", "/src/three.py"}
        monkeypatch.setattr(search_module, "SCOPE_ID_BUDGET", 0)
        wide = await storage.search(query="meaning", globs=("src/**",))
        assert _paths(wide) == _paths(narrow)
        assert [o.score for o in wide.rows] == [o.score for o in narrow.rows]
        await storage.close()

    async def test_the_wide_rung_deepens_once_when_the_gate_starves_it(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        files = {f"/a/{i}.txt": f"alpha number {i}\n" for i in range(6)} | {"/b/target.txt": "bravo target\n"}
        storage = await _indexed(tmp_path, files, embedder=HashEmbeddingProvider(16))
        monkeypatch.setattr(search_module, "SCOPE_ID_BUDGET", 0)
        monkeypatch.setattr(search_module, "VECTOR_DEPTH_FLOOR", 2)
        monkeypatch.setattr(search_module, "VECTOR_DEPTH_FACTOR", 1)
        monkeypatch.setattr(search_module, "PROBE_DEEPEN", 8)
        # An exclusion is never pushed into SQL: the two nearest chunks to
        # "alpha number" are /a files the gate refuses, so the leg deepens.
        result = await storage.search(query="alpha number", limit=1, globs_not=("a/**",))
        assert _paths(result) == ["/b/target.txt"]
        await storage.close()

    async def test_a_long_entry_carries_several_chunks_from_the_vector_leg(self, tmp_path: Any) -> None:
        sections = "".join(f"## Section {i}\n\nlantern words in section {i}, plain prose.\n\n" for i in range(120))
        provider = PlantedProvider(
            {"nothing": "## Section 7\n\nlantern words in section 7, plain prose.\n\n"}, dimension=64
        )
        storage = await _indexed(tmp_path, {"/big.md": sections, "/small.md": "quiet river stone\n"}, embedder=provider)
        [row, *_] = (await storage.search(query="nothing", limit=1)).rows
        assert str(row.path) == "/big.md" and len(row.regions) == 3
        bounds = [(region.start, region.end) for region in row.regions]
        assert len(set(bounds)) == 3 and bounds == sorted(bounds)
        await storage.close()

    async def test_a_prelude_runs_before_the_statement(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider(8))
        real = storage._vector_leg_for

        async def with_prelude(query: str, *, scoped: bool):
            leg, records = await real(query, scoped=scoped)
            assert leg is not None
            return leg._replace(prelude="SELECT 1"), records

        monkeypatch.setattr(storage, "_vector_leg_for", with_prelude)
        result = await storage.search(query="alpha")
        assert result.success is True and _legs(result)["vector"]["hits"] == len(FILES)
        assert storage.ranker == Ranker()
        await storage.close()

    async def test_unembedded_and_trashed_rows_are_absent_from_the_leg(self, tmp_path: Any) -> None:
        provider = PlantedProvider({"meaning": FILES["/notes/two.md"]}, dimension=16)
        storage = await _indexed(tmp_path, embedder=provider)
        assert (await storage.delete(path=Path("/notes/two.md"))).success is True
        result = await storage.search(query="meaning", limit=1)
        assert "/notes/two.md" not in _paths(result)
        assert (await storage.write(entries=[Entry(path=Path("/late.md"), content="late arrival\n")])).success
        late = await storage.search(query="arrival", limit=2)
        assert _paths(late)[0] == "/late.md"  # the overlay serves it lexically; the vector leg has no row for it
        assert _legs(late)["vector"]["hits"] == len(FILES) - 1
        await storage.close()

    async def test_a_vector_chunk_gone_before_its_text_read_answers_from_the_live_body(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the gone-chunk check reading the lexical leg's ids alone, so a chunk only the
        vectors chose raises out of the call when its row is gone before the text read."""
        provider = PlantedProvider({"meaning": FILES["/notes/two.md"]})
        storage = await _indexed(tmp_path, embedder=provider)
        undisturbed = await storage.search(query="meaning", limit=2)
        assert _legs(undisturbed)["lexical"]["hits"] == 0
        real = search_module._chunk_texts
        reads: list[int] = []

        async def losing(session, tables, chunk_ids, profile, membership_budget):
            texts = await real(session, tables, chunk_ids, profile, membership_budget)
            reads.append(chunk_ids[0])
            if len(reads) == 1:  # the first text read: the best entry's chunk is gone
                del texts[chunk_ids[0]]
            return texts

        monkeypatch.setattr(search_module, "_chunk_texts", losing)
        result = await storage.search(query="meaning", limit=2)
        assert result.success is True, result.errors
        assert [(str(o.path), o.score) for o in result.rows] == [(str(o.path), o.score) for o in undisturbed.rows]
        assert _paths(result)[0] == "/notes/two.md"
        [whole] = result.rows[0].regions
        [chunk] = undisturbed.rows[0].regions
        assert (whole.start, whole.end, whole.content, whole.score) == (1, 1, None, chunk.score)
        assert whole.preview == chunk.preview == "delta echo foxtrot"
        assert len(reads) == 1
        await storage.close()

    async def test_zero_norm_chunk_embeddings_never_crash_or_poison_scores(self, tmp_path: Any) -> None:
        """Guards: tokenless chunks storing all-zero hash vectors causing NULL/NaN distances to crash _nearest."""
        files = {
            **FILES,
            "/tokenless/a.yaml": "---\n...\n",
            "/tokenless/b.yaml": "!!! ??? ---\n",
        }
        storage = await _indexed(tmp_path, files, embedder=HashEmbeddingProvider(16))
        try:
            result = await storage.search(query="alpha bravo", limit=6)
            assert result.success is True, result.errors
            assert "/notes/one.md" in _paths(result)
            assert "/tokenless/a.yaml" not in _paths(result)
            assert "/tokenless/b.yaml" not in _paths(result)
            assert all(0.0 <= row.score <= 1.0 for row in result.rows)
        finally:
            await storage.close()


class TestRecords:
    async def test_no_provider_is_an_info_record_and_a_lexical_answer(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        result = await storage.search(query="alpha")
        [note] = result.errors
        assert note.severity == Severity.info and note.kind == ErrorKind.unavailable
        assert note.data == {"leg": "vector", "reason": "no_provider"}
        assert _legs(result)["vector"] is None and _paths(result) == ["/notes/one.md"]
        assert storage.traits()["search_signals"] == "lexical"
        await storage.close()

    async def test_a_stale_space_is_a_conflict_record_and_a_lexical_answer(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path, embedder=ScriptedProvider(8, model="one"))
        await storage.close()
        other = DatabaseStorage(url=_url(tmp_path), embedder=ScriptedProvider(8, model="two"))
        result = await other.search(query="alpha")
        [note] = [e for e in result.errors if e.severity == Severity.warning]
        assert note.kind == ErrorKind.conflict and note.data is not None
        assert note.data["reason"] == "stale_identity" and note.data["stored"] == "scripted/one@8"
        assert _legs(result)["vector"] is None and _paths(result) == ["/notes/one.md"]
        assert other.traits()["search_signals"] == "hybrid"
        await other.close()

    async def test_a_failing_query_embed_is_a_warning_and_a_lexical_answer(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider(8))
        broken = ScriptedProvider(8)
        broken.model_id = "hash/blake2b-tokens-bigrams@8"  # the same space: only the call fails

        async def failing(text: str) -> list[float]:
            raise RuntimeError("provider down")

        monkeypatch.setattr(broken, "embed_query", failing)
        storage._host.embedder = broken
        result = await storage.search(query="alpha")
        [note] = result.errors
        assert note.severity == Severity.warning and note.retryable is True
        assert note.data == {"leg": "vector", "reason": "embed_failed", "provider": "hash/blake2b-tokens-bigrams@8"}
        assert _paths(result) == ["/notes/one.md"]
        await storage.close()

    async def test_the_query_vector_is_memoised_per_space(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        provider = PlantedProvider({}, dimension=8)
        storage = await _indexed(tmp_path, embedder=provider)
        await storage.search(query="alpha")
        await storage.search(query="alpha")
        await storage.search(query="bravo")
        assert provider.queries == ["alpha", "bravo"]
        monkeypatch.setattr(backend_module, "QUERY_VECTOR_CACHE", 1)
        await storage.search(query="charlie")
        await storage.search(query="alpha")  # evicted: embedded again
        assert provider.queries == ["alpha", "bravo", "charlie", "alpha"]
        await storage.close()


class TestTiers:
    async def test_sqlite_serves_exact_and_never_a_prelude(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider(8))
        leg, records = await storage._vector_leg_for("alpha", scoped=False)
        assert leg is not None and records == []
        assert (leg.tier, leg.prelude, leg.model_id) == ("native_exact", None, "hash/blake2b-tokens-bigrams@8")
        await storage.close()

    async def test_the_ann_tier_is_inferred_from_configuration(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider(8))
        monkeypatch.setattr(storage._host, "_profile", POSTGRESQL)
        storage._host.vector_version = (0, 8, 1)
        leg, _ = await storage._vector_leg_for("alpha", scoped=False)
        assert leg is not None and (leg.tier, leg.prelude) == ("native_ann", PGVECTOR_ITERATIVE_SCAN)
        scoped, _ = await storage._vector_leg_for("alpha", scoped=True)
        assert scoped is not None and scoped.tier == "native_ann"  # pgvector filters inside the index scan
        storage._host.vector_version = (0, 7, 4)
        older, _ = await storage._vector_leg_for("alpha", scoped=False)
        assert older is not None and (older.tier, older.prelude) == ("native_exact", None)  # no window past ef_search
        storage._host.vector_version = (0, 8)
        floor, _ = await storage._vector_leg_for("alpha", scoped=False)
        assert floor is not None and (floor.tier, floor.prelude) == (leg.tier, leg.prelude)
        storage._host.vector_version = (0, 8, 1)
        monkeypatch.setattr(storage._host, "_profile", replace(POSTGRESQL, ann_honours_scope=False))
        dropped, _ = await storage._vector_leg_for("alpha", scoped=True)
        assert dropped is not None and dropped.tier == "native_exact"
        wide = DatabaseStorage(url=_url(tmp_path), embedder=HashEmbeddingProvider(4096))
        monkeypatch.setattr(wide._host, "_profile", POSTGRESQL)
        assert ann_indexed(wide._host) is False  # over pgvector's index cap: the column, an exact scan
        await storage.close()
        await wide.close()


class TestTheStatement:
    """The vector statement's order and cut, compiled per engine; no server is needed to read them."""

    @staticmethod
    def _compiled(dialect_name: str, *, approximate: bool) -> tuple[str, dict[str, Any]]:
        chunks = Table("vfs_chunks", MetaData(), Column("id", Integer), Column("embedding", Float))
        distance = cosine_distance(dialect_name, chunks.c.embedding, [0.6, 0.8]).label("distance")
        statement = select(chunks.c.id.label("chunk_id"), distance).where(chunks.c.embedding.isnot(None))
        dialect = postgresql.asyncpg.dialect() if dialect_name == "postgresql" else sqlite.dialect()
        compiled = nearest(statement, distance, chunks.c.id, 100, approximate=approximate).compile(dialect=dialect)
        return " ".join(str(compiled).split()), compiled.params

    def test_an_approximate_engine_reads_its_window_by_distance_with_ties(self) -> None:
        sql, params = self._compiled("postgresql", approximate=True)
        inner, outer = sql.split(") AS nearest ")
        assert "ORDER BY distance FETCH FIRST" in inner and inner.endswith("ROWS WITH TIES")
        assert outer.startswith("ORDER BY nearest.distance, nearest.chunk_id LIMIT")
        assert sorted(value for value in params.values() if value == 100) == [100, 100]

    def test_an_exact_engine_keeps_its_two_key_order(self) -> None:
        sql, _ = self._compiled("sqlite", approximate=False)
        assert "ORDER BY distance NULLS LAST, vfs_chunks.id LIMIT" in sql
        assert "FETCH" not in sql and "nearest" not in sql


class TestReferee:
    async def test_the_engines_order_is_the_rust_kernels_order(self, tmp_path: Any) -> None:
        """sqlite-vec's ranking is the kernel's: every answered chunk scores at least the kernel's
        tenth-best, in non-increasing kernel order — the exact referee, tolerant only of float32 ties."""
        files = {f"/d/{i:02}.txt": f"word{i} word{i % 3} shared token {i * 7 % 5}\n" for i in range(40)}
        provider = HashEmbeddingProvider(24)
        storage = await _indexed(tmp_path, files, embedder=provider)
        chunks, entry = storage._host.tables.chunks, storage._host.tables.entry
        async with storage._host.session_factory() as session:
            joined = select(chunks.c.id, entry.c.path, chunks.c.embedding).select_from(
                chunks.join(entry, entry.c.entry_id == chunks.c.entry_id)
            )
            rows = (await session.execute(joined.order_by(chunks.c.id))).all()
        ids = [row.id for row in rows]
        packed = b"".join(pack_vector(list(row.embedding)) for row in rows)
        query = await storage._embed_query(provider, "shared token 3")
        kernel = dict(cosine_topk(query, ids, packed, len(ids)))
        tenth = sorted(kernel.values(), reverse=True)[9]
        chunk_of = {row.path: row.id for row in rows}
        vector_only = DatabaseStorage(
            url=_url(tmp_path), embedder=provider, ranker=Ranker(fusion=Convex({"vector": 1.0}))
        )
        answer = await vector_only.search(query="shared token 3", limit=10, globs=("d/**",))
        scores = [kernel[chunk_of[path]] for path in _paths(answer)]
        assert len(scores) == 10 and all(score >= tenth - 1e-6 for score in scores)
        assert all(earlier >= later - 1e-6 for earlier, later in pairwise(scores))
        await storage.close()
        await vector_only.close()

    async def test_partial_view_vector_leg_judges_by_clause_or_fenced_visible_set_and_matches_model_validate(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Below the exact threshold the Rust bypass ranks; above it a narrow read carries the clause inline and a
        wide one on SQLite joins the fenced visible set once."""
        system = Authority.system()
        bob = Authority.of(Principal("bob"))
        files = {
            **{f"/f{i:02}/doc.md": f"alpha lantern topic {i}\n" for i in range(20)},
            **{f"/h{i:02}/secret.md": f"alpha lantern secret {i}\n" for i in range(10)},
        }
        storage = await _indexed(tmp_path, files, embedder=HashEmbeddingProvider(16))
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success is True
            for i in range(20):
                assert (
                    await storage.grant(path=Path(f"/f{i:02}"), principal="bob", level="read", authority=system)
                ).success

            executed: list[str] = []

            def on_exec(_conn: Any, _cur: Any, stmt: str, _params: Any, _ctx: Any, _em: Any) -> None:
                executed.append(stmt)

            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
            try:
                # 0. Below exact_vector_threshold: wide partial search uses exact Rust cosine_topk (0 vec SQL).
                executed.clear()
                bypass = await storage.search(query="alpha lantern", limit=5, authority=bob)
                assert bypass.success is True and len(bypass.rows) == 5
                assert all(p.startswith("/f") for p in _paths(bypass))
                assert not [s for s in executed if "vec_distance_cosine" in s]

                # 1. A narrow scope: the clause rides beside the allow-list.
                executed.clear()
                narrow = await storage.search(query="alpha lantern", globs=("/f00/**",), limit=5, authority=bob)
                assert narrow.success is True and _paths(narrow) == ["/f00/doc.md"]
                vec_sql = [s for s in executed if "vec_distance_cosine" in s]
                assert len(vec_sql) == 1 and "WITH visible" not in vec_sql[0]

                # Disable the exact bypass to pin the above-threshold native_exact and native_ann statements.
                monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, exact_vector_threshold=0))

                # 2. A wide exact read: SQLite fences the visible set, so the statement joins it once.
                executed.clear()
                wide = await storage.search(query="alpha lantern", limit=5, authority=bob)
                assert wide.success is True and _paths(wide) == _paths(bypass)
                vec_sql = [s for s in executed if "vec_distance_cosine" in s]
                assert len(vec_sql) == 1 and vec_sql[0].startswith("WITH visible AS MATERIALIZED")

                # 3. A wide native_ann read: the visible set keeps it off the index's order, with a bounded sort.
                real_leg = storage._vector_leg_for

                async def as_ann(query: str, *, scoped: bool):
                    leg, recs = await real_leg(query, scoped=scoped)
                    assert leg is not None
                    return leg._replace(tier="native_ann", prelude=None), recs

                monkeypatch.setattr(storage, "_vector_leg_for", as_ann)
                executed.clear()
                ann = await storage.search(query="alpha lantern", limit=5, authority=bob)
                assert ann.success is True and _paths(ann) == _paths(wide)
                vec_sql = [s for s in executed if "vec_distance_cosine" in s]
                assert len(vec_sql) == 1 and vec_sql[0].startswith("WITH visible") and "LIMIT" in vec_sql[0]

                # 4. model_construct SearchHit and SearchRegion match full model_validate parity.
                for hit in wide.rows:
                    validated = SearchHit.model_validate(hit.model_dump(exclude_unset=True))
                    assert hit == validated and hit.model_fields_set == validated.model_fields_set
                    for reg, vreg in zip(hit.regions, validated.regions, strict=True):
                        assert reg == vreg and reg.model_fields_set == vreg.model_fields_set
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
        finally:
            await storage.close()

    async def test_exact_vector_bypass_handles_empty_zero_norm_holes_and_deepening(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Exact Rust cosine bypass skips 0-visible/zero-norm chunks, deepens on gate drops, and respects holes."""
        system = Authority.system()
        bob = Authority.of(Principal("bob"))
        carol = Authority.of(Principal("carol"))
        dave = Authority.of(Principal("dave"))
        long_body = ("alpha lantern multi chunk paragraph line\n" * 80) + "tail marker\n"
        files = {
            "/shared/a.md": "alpha lantern bright\n",
            "/shared/z.md": "alpha lantern calm\n",
            "/shared/long.md": long_body,
            "/shared/hole/secret.md": "alpha lantern secret\n",
            "/shared/zero.md": "!!!\n",  # tokenless -> zero embedding vector
        }
        storage = await _indexed(tmp_path, files, embedder=HashEmbeddingProvider(16))
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success

            # 1. Zero visible chunks for carol takes the zero-visible vector shortcut.
            empty = await storage.search(query="alpha lantern", authority=carol)
            assert empty.success is True and empty.rows == ()

            # 2. All visible chunks zero-norm for dave skips exact cosine cleanly.
            assert (
                await storage.grant(path=Path("/shared/zero.md"), principal="dave", level="read", authority=system)
            ).success
            zero_only = await storage.search(query="alpha lantern", authority=dave)
            assert zero_only.success is True and zero_only.rows == ()

            assert (await storage.set_posture(path=Path("/shared"), posture="read", authority=system)).success
            assert (await storage.set_posture(path=Path("/shared/hole"), posture="none", authority=system)).success

            # 3. Pushdown filter returning zero vectors takes the empty fetched_vecs shortcut.
            no_ext = await storage.search(query="alpha lantern", ext=("rs",), authority=bob)
            assert no_ext.success is True and no_ext.rows == ()

            # 4. Posture hole never leaks, zero-norm chunk never crashes, and multi-chunk file aggregates via MaxP.
            monkeypatch.setattr(search_module, "_SINGLE_BIND_THRESHOLD", 1)
            res = await storage.search(query="alpha lantern", limit=5, authority=bob)
            assert res.success is True
            assert sorted(_paths(res)) == ["/shared/a.md", "/shared/long.md", "/shared/z.md"]

            # 5. Zero-norm embedding query skips exact cosine cleanly without NaN.
            real_embed = storage._embed_query

            async def zero_embed(_provider: Any, _text: str) -> list[float]:
                return [0.0] * 16

            monkeypatch.setattr(storage, "_embed_query", zero_embed)
            zero_q = await storage.search(query="unmatched_token", limit=5, authority=bob)
            assert zero_q.success is True and zero_q.rows == ()
            monkeypatch.setattr(storage, "_embed_query", real_embed)

            # 6. Force wide-path probe deepening inside _exact_vector_leg when depth=1 drops on post-gate filter.
            async def wide_allow(*_args: Any, **_kwargs: Any) -> None:
                return None

            monkeypatch.setattr(search_module, "allow_list_ids", wide_allow)
            monkeypatch.setattr(search_module, "VECTOR_DEPTH_FLOOR", 1)
            monkeypatch.setattr(search_module, "VECTOR_DEPTH_FACTOR", 1)
            deep = await storage.search(query="alpha lantern", globs=("**/*z.md",), limit=2, authority=bob)
            assert deep.success is True and _paths(deep) == ["/shared/z.md"]

            # 7. Anonymous caller on a partial-posture mount above exact_vector_threshold falls back to view.clauses().
            assert (await storage.set_posture(path=Path("/"), posture="read", authority=system)).success
            monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, exact_vector_threshold=0))
            fallback = await storage.search(query="alpha lantern", limit=5, authority=Authority.anonymous())
            assert fallback.success is True
            assert sorted(_paths(fallback)) == ["/shared/a.md", "/shared/long.md", "/shared/z.md"]
        finally:
            await storage.close()


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("granted", [10, 100])
async def test_a_partial_callers_wide_vector_read_takes_its_engines_shape_without_an_ancestor_walk(
    tmp_path: Any, granted: int, env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the grant predicate as a recursive walk of each row's ancestors, opaque to the planner's estimate;
    a statement per packed clause, each scanning every chunk on SQLite, where the fenced visible set serves; and
    the visible set joined on Postgres, which misestimates it and sorts every chunk before the join."""
    system, carol = Authority.system(), Authority.of(Principal("carol"))
    files = {f"/d{n % 10}/f{n:03d}.md": f"alpha lantern topic {n}\n" for n in range(200)}
    async with _embedded_leg(env_var, tmp_path, files) as storage:
        # The read is above the exact bypass's threshold, so the statement's shape is the one pinned.
        monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, exact_vector_threshold=0))
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success is True
        for path in list(files)[:: 200 // granted]:
            assert (await storage.grant(path=Path(path), principal="carol", level="read", authority=system)).success
        executed: list[str] = []

        def on_exec(_conn: Any, _cur: Any, stmt: str, _params: Any, _ctx: Any, _em: Any) -> None:
            executed.append(stmt)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
        try:
            result = await storage.search(query="alpha lantern", limit=5, authority=carol)
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
        assert result.success is True and len(result.rows) == 5
        host = storage._host
        distance = "<=>" if host.profile.range_fence is None else "vec_distance_cosine"
        vectors = [statement for statement in executed if distance in statement]
        assert vectors and not any("WITH RECURSIVE" in statement for statement in vectors), vectors
        if host.profile.range_fence is not None:
            assert len(vectors) == 1 and vectors[0].startswith(f"WITH visible AS {host.profile.range_fence}"), vectors
        else:
            async with host.session_factory() as session:
                resolved = await resolve_authority(
                    session, host.tables, host.profile, host.membership_budget, carol, RightsCache()
                )
            assert isinstance(resolved, Resolution), resolved
            clauses = visibility_clauses(host.tables.entry, resolved.at("read"), host.profile, host.parameter_budget)
            assert clauses is not None
            assert len(vectors) == len(clauses) and not any("visible" in statement for statement in vectors), vectors


@asynccontextmanager
async def _embedded_leg(env_var: str | None, tmp_path: Any, files: dict[str, str]) -> AsyncGenerator[DatabaseStorage]:
    """*files* written and indexed with a hashing embedder, on SQLite or on the server *env_var* names."""
    if env_var is None:
        storage = await _indexed(tmp_path, files, embedder=HashEmbeddingProvider(16))
        try:
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var, embedder=HashEmbeddingProvider(16)) as storage:
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await storage.rebuild()).success is True
        yield storage
