"""The search leg against real sqlite rows: scope rungs, the two rounds,
the overlay, records, the two-read protocol, ordering laws and the mask.

Direct backend tests — capability declaration is a router concern, so
these rows call ``storage.search`` straight through the seam. The
overlay serves everything until ``rebuild()`` runs; several rows run
in both worlds because the answer must not depend on which side served.
"""

from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, insert, select, true, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import AllowListSpy, _url, purge, writer_engine
from tests.support.oracles.lexical import pure_overlay_postings, pure_score_blocks
from tests.support.oracles.postings import decode_postings
from tests.support.partial_callers import BOB, SYSTEM, partial_store
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement
from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.deadline import WALL_TIME_BUDGET, WALL_TIME_CAUSE, Deadline
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry, SearchRegion
from vfs.models.lexical import OverlayPostings, encode_block
from vfs.models.rows import build_vfs_tables
from vfs.paths import Path
from vfs.pattern_matching import ScopeChannel
from vfs.pattern_matching import glob as glob_module
from vfs.results import ErrorKind, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import indexing as indexing_module
from vfs.storage.backends.database import lexical as lexical_module
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database import rights as rights_module
from vfs.storage.backends.database import scope as scope_module
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE, membership_budget
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.lexical import TermStatistics
from vfs.storage.backends.database.reads import AdmittedScope
from vfs.storage.backends.database.rights import (
    Clause,
    Resolution,
    RightsCache,
    Visibility,
    resolve_authority,
    visibility_clauses,
)
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GrantRow, Pieces, pieces

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator, Sequence

    from vfs.models import GrepHit
    from vfs.results import Ranking, Rows

# The overlay's three SQL legs as SQLite spells them: the body fetch (the
# preview fetch takes the same shape), the surrogate-id fetch and the
# path-ordered nominee fetch.
# A profile with no row constructors in IN, so the tail fetch takes its OR arms over SQLite's compiler.
NO_TUPLES = replace(SQLITE, tuple_in=False)

_BODY_FETCH = re.compile(r"\bFROM vfs_content\b")
_SURROGATE_FETCH = re.compile(r"^SELECT vfs_entries\.entry_id, vfs_entries\.id\s+FROM vfs_entries\b")
_NOMINEE_FETCH = re.compile(r"\bFROM vfs_entries\b.*\bORDER BY vfs_entries\.path\b", re.S)
# The text read of the answer's chunks: the one statement of a lexical search that reads the chunk table.
_CHUNK_FETCH = re.compile(r"\bFROM vfs_chunks\b")
# Any statement that reads the content table, whichever side of a join it stands on.
_CONTENT_READ = re.compile(r"\bvfs_content\b")

CORPUS = {
    "/src/parser.py": "def parse_tokens(stream):\n    return tokens_from(stream)\n",
    "/src/lexer.py": "def lex(stream):\n    tokens = split(stream)\n    return tokens\n",
    "/src/deep/router.py": "def route(request):\n    return dispatch(request)\n",
    "/docs/tokens.md": "Tokens are produced by the lexer and consumed by the parser.\n",
    "/docs/routing.md": "Routing dispatches a request to the mount that owns its path.\n",
    "/notes.txt": "A stream of tokens, tokens, tokens.\n",
}

# The parity corpus: a project two directories deep beside a sibling tree
# no scope reaches, held far under the scope budget and the fusion window.
PARITY_FILES = {
    "/proj/src/parser.py": "def parse_tokens(stream):\n    return tokens_from(stream)\n",
    "/proj/src/lexer.py": "def lex(stream):\n    tokens = split(stream)\n    return tokens\n",
    "/proj/src/deep/router.py": "def route(request):\n    return dispatch(request, tokens)\n",
    "/proj/src/deep/notes.txt": "tokens and streams, a request in passing\n",
    "/proj/docs/tokens.md": "Tokens are produced by the lexer and consumed by the parser.\n",
    "/proj/Makefile": "tokens:\n\tstream request\n",
    "/other/src/lexer.py": "def lex(stream):\n    return tokens tokens tokens\n",
}
# Scopes as a caller names them: a directory, a file, two roots, and a root beneath another.
PARITY_ROOTS = (
    ("/proj/src",),
    ("/proj/src/lexer.py",),
    ("/proj/src", "/proj/docs"),
    ("/proj/src", "/proj/src/deep"),
)
PARITY_QUERIES = ("tokens", "stream request", "dispatch")


async def _fresh(tmp_path: Any, files: dict[str, str] | None = None, **kwargs: Any) -> DatabaseStorage:
    storage = DatabaseStorage(url=_url(tmp_path), **kwargs)
    entries = [Entry(path=Path(path), content=body) for path, body in (files or CORPUS).items()]
    assert (await storage.write(entries=entries, parents=True)).success is True
    return storage


async def _indexed(tmp_path: Any, files: dict[str, str] | None = None, **kwargs: Any) -> DatabaseStorage:
    storage = await _fresh(tmp_path, files, **kwargs)
    assert (await storage.rebuild()).success is True
    return storage


def _paths(result: Rows[Any]) -> list[str]:
    return [str(o.path) for o in result.rows]


class _JudgedSet:
    """A native set wrapped to record each hop's thread, or to report every hop unfinished."""

    def __init__(self, inner: Any, spy: _SetSpy) -> None:
        self._inner = inner
        self._spy = spy

    def judge(self, rows: Sequence[tuple[str, str]], *, budget: float | None) -> tuple[list[int | None], bool]:
        self._spy.threads.append(threading.current_thread().name)
        verdicts, completed = self._inner.judge(rows, budget=budget)
        return verdicts, completed and not self._spy.unfinished


class _SetSpy:
    """Stands in for the pattern layer's ``glob_set``: counts builds, wraps each set."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, unfinished: bool = False) -> None:
        self._real = glob_module.glob_set
        self.builds = 0
        self.threads: list[str] = []
        self.unfinished = unfinished
        monkeypatch.setattr(glob_module, "glob_set", self)

    def __call__(self, programs: Any, groups: Any, *, budget: float | None, fold: bool = False) -> Any:
        self.builds += 1
        built = self._real(programs, groups, budget=budget, fold=fold)
        return None if built is None else _JudgedSet(built, self)


def _walls(result: Ranking) -> list[Any]:
    return [error for error in result.errors if WALL_TIME_CAUSE in error.message]


def _scores(result: Ranking) -> list[float]:
    return [o.score for o in result.rows]


def _ranked(result: Ranking) -> list[tuple[str, float]]:
    return [(str(o.path), o.score) for o in result.rows]


@contextmanager
def _recorded(storage: DatabaseStorage) -> Generator[list[str]]:
    """Every statement the store issues inside the block, the planner-statistics step's left out."""
    recorded: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if not is_statistics_statement(statement):
            recorded.append(statement)

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield recorded
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _overlay_legs(statements: Sequence[str]) -> tuple[int, int, int]:
    """``(body fetches, surrogate fetches, nominee fetches)`` among *statements*; a preview fetch is a body fetch."""
    bodies = sum(1 for sql in statements if _BODY_FETCH.search(sql))
    surrogates = sum(1 for sql in statements if _SURROGATE_FETCH.search(sql))
    nominees = sum(1 for sql in statements if _NOMINEE_FETCH.search(sql))
    return bodies, surrogates, nominees


async def _entry_ids(storage: DatabaseStorage, paths: Sequence[str]) -> set[Any]:
    entry = storage._host.tables.entry
    stmt = select(entry.c.entry_id).where(entry.c.path.in_(list(paths)))
    async with storage._host.session_factory() as session:
        return set((await session.execute(stmt)).scalars().all())


def _seen(result: Ranking) -> tuple[Any, ...]:
    """What a caller observes: paths, order and scores, every error whole, and the search envelope's two exports."""
    observed = [(str(o.path), o.score) for o in result.rows]
    errors = [(e.kind, e.severity, e.data, e.message) for e in result.errors]
    return observed, errors, result.lexical_stats, result.legs


async def _twenty_folders(tmp_path: Any, readable: Sequence[str], hidden: Sequence[str]) -> DatabaseStorage:
    """bob reads twenty folders ``/f00`` to ``/f19``, indexed, then *readable* and *hidden* written as dirty files."""
    storage = DatabaseStorage(url=_url(tmp_path))
    folders = [f"/f{n:02}" for n in range(20)]
    docs = [Entry(path=Path(f"{folder}/doc.md"), content="plain words\n") for folder in folders]
    assert (await storage.write(entries=docs, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for folder in folders:
        granted = await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)
        assert granted.success is True, granted.errors
    assert (await storage.rebuild()).success is True
    dirty = [Entry(path=Path(path), content="lantern hidden\n") for path in hidden]
    dirty += [Entry(path=Path(path), content="lantern readable\n") for path in readable]
    assert (await storage.write(entries=dirty, parents=True, authority=SYSTEM)).success is True
    return storage


async def _read_clauses(storage: DatabaseStorage, authority: Authority, parameter_budget: int) -> list[Clause]:
    """*authority*'s compiled read clauses on the store's entries table at *parameter_budget*."""
    host = storage._host
    async with host.session_factory() as session:
        resolved = await resolve_authority(
            session, host.tables, host.profile, host.membership_budget, authority, RightsCache()
        )
    assert isinstance(resolved, Resolution), resolved
    return visibility_clauses(host.tables.entry, resolved.at("read"), host.profile, parameter_budget) or []


async def test_the_backend_answers_search_with_its_own_op_name(tmp_path: Any) -> None:
    # Mutant: leave the answer or the refusal on the old op name.
    storage = await _fresh(tmp_path)
    answer = await storage.search(query="tokens")
    refusal = await storage.search(query="tokens", globs=("a**b",))
    no_term = await storage.search(query="!!!")
    assert answer.success is True and refusal.errors[0].kind == ErrorKind.invalid
    assert answer.ops == refusal.ops == no_term.ops == ("search",)
    await storage.close()


def test_the_wall_budget_is_spelled_search(tmp_path: Any) -> None:
    # Mutant: accept the old keyword as an alias beside the new one.
    with pytest.raises(TypeError, match="glean_wall_seconds"):
        DatabaseStorage(url=_url(tmp_path), glean_wall_seconds=1.0)  # ty: ignore[unknown-argument]
    with pytest.raises(ValueError, match="search_wall_seconds"):
        DatabaseStorage(url=_url(tmp_path), search_wall_seconds=0)


class TestRefusals:
    async def test_a_query_with_no_term_classifies_invalid(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        result = await storage.search(query="!!! ...")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        await storage.close()

    async def test_a_defective_glob_classifies_invalid(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        result = await storage.search(query="tokens", globs=("a**b",))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        await storage.close()

    def test_the_wall_budget_must_be_positive(self, tmp_path: Any) -> None:
        with pytest.raises(ValueError, match="search_wall_seconds"):
            DatabaseStorage(url=_url(tmp_path), search_wall_seconds=0)


class TestRanking:
    async def test_entries_come_best_first_on_a_unit_scale(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert _paths(result)[0] == "/notes.txt"  # three occurrences in a short body
        scores = _scores(result)
        assert scores[0] == 1.0 and scores == sorted(scores, reverse=True)
        assert all(0.0 <= s <= 1.0 for s in scores)
        assert set(_paths(result)) == {"/notes.txt", "/src/lexer.py", "/src/parser.py", "/docs/tokens.md"}
        await storage.close()

    async def test_a_hit_carries_its_chunks_with_bounds_text_and_score(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        [row] = (await storage.search(query="dispatches", limit=1)).rows
        assert str(row.path) == "/docs/routing.md"
        [region] = row.regions
        assert (region.start, region.end) == (1, 1)
        assert isinstance(region, SearchRegion) and region.content is not None and "dispatches" in region.content
        assert region.score == row.score == 1.0
        assert {"path", "kind", "version", "score", "regions"} <= row.populated
        await storage.close()

    async def test_a_chunk_hit_carries_a_bolded_preview_inside_its_bounds(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        [row] = (await storage.search(query="Tokens", limit=1, globs=("src/**",))).rows
        for region in row.regions:
            assert region.preview is not None and "**tokens**" in region.preview
            assert region.preview_start is not None and region.preview_end is not None
            assert region.start <= region.preview_start <= region.preview_end <= region.end
        await storage.close()

    async def test_a_query_term_absent_from_a_chunk_leaves_its_head_unbolded(self, tmp_path: Any) -> None:
        # Both terms are in the index but only one occurs in the chunk that answers.
        files = {"/a.md": "stream of tokens\n", "/b.md": "a request arrives\nand a stream flows\n"}
        storage = await _indexed(tmp_path, files)
        result = await storage.search(query="tokens request")
        [b] = [o for o in result.rows if str(o.path) == "/b.md"]
        [region] = b.regions
        assert region.preview == "a **request** arrives\nand a stream flows"
        await storage.close()

    async def test_a_long_entry_carries_its_best_chunks_with_distinct_bounds(self, tmp_path: Any) -> None:
        sections = (f"## Section {i}\n\nlantern words in section {i}, plain prose sentence.\n\n" for i in range(120))
        storage = await _indexed(tmp_path, {"/doc/big.md": "".join(sections), "/doc/small.md": "no lantern here\n"})
        [row] = (await storage.search(query="lantern", limit=1)).rows
        assert str(row.path) == "/doc/big.md"
        regions = row.regions
        assert len(regions) == search_module.TOP_CHUNKS
        bounds = [(region.start, region.end) for region in regions]
        assert len(set(bounds)) == len(bounds) and bounds == sorted(bounds)
        assert regions[0].score == row.score == 1.0
        assert all(0.0 < region.score <= 1.0 for region in regions)
        await storage.close()

    async def test_the_limit_counts_entries_and_ties_break_by_path(self, tmp_path: Any) -> None:
        files = {"/b.txt": "same words here\n", "/a.txt": "same words here\n", "/c.txt": "same words here\n"}
        storage = await _indexed(tmp_path, files)
        result = await storage.search(query="same words", limit=2)
        assert _paths(result) == ["/a.txt", "/b.txt"]
        assert [o.score for o in result.rows] == [1.0, 1.0]
        await storage.close()

    async def test_columns_narrow_the_mask_and_identity_stays(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        [row] = (await storage.search(query="dispatches", limit=1, columns=frozenset({"path"}))).rows
        assert row.populated == {"path", "kind", "version", "vid", "score", "regions"}
        assert row.size_bytes is None
        await storage.close()

    async def test_term_statistics_ride_the_envelope(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        result = await storage.search(query="tokens unknownword")
        export = result.lexical_stats
        assert export is not None
        assert export["n_docs"] == len(CORPUS) and export["avg_dl"] > 0
        assert set(export["terms"]) == {"tokens"} and export["terms"]["tokens"]["df"] == 4
        await storage.close()

    async def test_an_indexed_term_absent_from_the_corpus_answers_empty(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        result = await storage.search(query="unknownword")
        assert result.success is True and result.rows == ()
        await storage.close()


class TestScope:
    async def test_globs_take_the_narrow_rung(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = await _indexed(tmp_path)
        narrowed: list[int] = []
        real = search_module.chunk_ids_for

        async def spying(session, tables, epoch, doc_ids, profile, budget):
            narrowed.append(len(doc_ids))
            return await real(session, tables, epoch, doc_ids, profile, budget)

        monkeypatch.setattr(search_module, "chunk_ids_for", spying)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert set(_paths(result)) == {"/src/lexer.py", "/src/parser.py"}
        assert narrowed == [4]  # the segment index nominated the src entries, the deep directory among them
        await storage.close()

    async def test_a_wide_scope_takes_the_probe_rung_and_answers_identically(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path)
        narrow = await storage.search(query="tokens", globs=("src/**",))
        monkeypatch.setattr(search_module, "SCOPE_ID_BUDGET", 1)
        narrowed: list[int] = []
        monkeypatch.setattr(search_module, "chunk_ids_for", lambda *a: narrowed.append(1))
        wide = await storage.search(query="tokens", globs=("src/**",))
        assert narrowed == []  # over the budget: no allow-list resolution
        assert _paths(wide) == _paths(narrow) and wide.errors == narrow.errors
        assert [o.score for o in wide.rows] == [o.score for o in narrow.rows]
        await storage.close()

    async def test_exclusions_and_ext_gate_every_row(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        assert set(_paths(await storage.search(query="tokens", globs_not=("src/**",)))) == {
            "/notes.txt",
            "/docs/tokens.md",
        }
        assert _paths(await storage.search(query="tokens", ext=("md",))) == ["/docs/tokens.md"]
        assert _paths(await storage.search(query="tokens", ext_not=("py", "md"))) == ["/notes.txt"]
        await storage.close()

    async def test_a_glob_contradicting_the_ext_channel_answers_empty_in_both_worlds(self, tmp_path: Any) -> None:
        # Every gate derives ``py`` while the channel wants ``md``: the
        # scan has no live arm and the index side has no admitted row.
        storage = await _fresh(tmp_path)
        for _world in ("overlay", "indexed"):
            result = await storage.search(query="tokens", globs=("*.py",), ext=("md",))
            assert result.success is True and result.rows == ()
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_the_meta_subtree_is_hidden_unless_addressed(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path, {"/a.txt": "tokens here\n"})
        assert (
            await storage.write(entries=[Entry(path=Path("/.vfs/hidden.txt"), content="tokens too\n")], parents=True)
        ).success
        assert (await storage.rebuild()).success is True
        assert _paths(await storage.search(query="tokens")) == ["/a.txt"]
        assert _paths(await storage.search(query="tokens", globs=("/.vfs/**",))) == ["/.vfs/hidden.txt"]
        await storage.close()

    async def test_a_found_files_own_path_as_the_glob_admits_that_file_alone(self, tmp_path: Any) -> None:
        # A second search narrowed to one file an earlier answer found names it by its exact path.
        storage = await _indexed(tmp_path)
        found = (await storage.search(query="tokens", globs=("docs/**", "notes.txt"))).paths
        assert len(found) == 2
        narrowed = await storage.search(query="tokens", globs=(str(found[0]),))
        assert _paths(narrowed) == [str(found[0])]
        await storage.close()

    async def test_the_same_scope_answers_identically_before_and_after_rebuild(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        before = await storage.search(query="tokens", globs=("src/**",))
        assert (await storage.rebuild()).success is True
        after = await storage.search(query="tokens", globs=("src/**",))
        assert _paths(before) == _paths(after) == ["/src/lexer.py", "/src/parser.py"]
        await storage.close()

    @pytest.mark.parametrize(
        ("arms", "composed", "pattern_arms"), [(20, 200, 200), (21, None, 0)], ids=["10-20", "10-21"]
    )
    async def test_the_prefilter_plan_switches_on_the_product(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, arms: int, composed: int | None, pattern_arms: int
    ) -> None:
        """Guards: search choosing its prefilter apart from the one answer
        ``AdmittedScope.composed`` gives every verb, the overlay's fetch left
        without the composed arms (so a scope beside an entry-wide glob loses
        every unindexed row beneath its roots), or either plan losing a scoped
        row before or after the index is built."""
        files = {"/d00/x.e00": "tokens here\n", "/d00/x.zz": "tokens there\n", "/e/x.e00": "tokens elsewhere\n"}
        storage = await _fresh(tmp_path, files)
        answers: list[int | None] = []
        real = AdmittedScope.composed

        def spied(self: AdmittedScope, *, trashed: bool) -> tuple[str, ...] | None:
            answer = real(self, trashed=trashed)
            answers.append(None if answer is None else len(answer))
            return answer

        built: list[Any] = []
        real_arm = scope_module.pattern_arm

        def counted(*args: Any, **kwargs: Any) -> Any:
            built.append(args)
            return real_arm(*args, **kwargs)

        monkeypatch.setattr(AdmittedScope, "composed", spied)
        monkeypatch.setattr(scope_module, "pattern_arm", counted)
        scope = ScopeChannel(
            roots=tuple(Path(f"/d{i:02}") for i in range(10)), arms=tuple(f"*.e{i:02}" for i in range(arms))
        )
        # Never rebuilt yet: the overlay serves the call and builds the scan side's prefilter.
        assert _paths(await storage.search(query="tokens", scope=scope)) == ["/d00/x.e00"]
        assert len(built) == pattern_arms
        beside = await storage.search(query="tokens", globs=("/d00",), scope=scope)
        assert _paths(beside) == ["/d00/x.e00"]
        assert (await storage.rebuild()).success is True
        assert _paths(await storage.search(query="tokens", scope=scope)) == ["/d00/x.e00"]
        assert answers == [composed, composed, composed]
        await storage.close()

    async def test_a_scoped_call_answers_the_same_with_the_allow_list_void(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an allow-list that leaves out a row the scope admits, so a
        scoped search ranks fewer rows, or scores them apart from the same
        call with no list. The corpus sits under the budgets that pick a rung."""
        storage = await _indexed(tmp_path, PARITY_FILES)
        fs = AsyncVirtualFileSystem(storage=storage)
        spy = AllowListSpy(search_module, monkeypatch)
        answered = 0
        for roots in PARITY_ROOTS:
            for query in PARITY_QUERIES:
                spy.void, spy.sizes = False, []
                built = await fs.search(query, paths=roots)
                assert spy.sizes and None not in spy.sizes, (roots, query)  # the pin is non-vacuous
                spy.void = True
                void = await fs.search(query, paths=roots)
                assert [(str(o.path), o.score) for o in built.rows] == [(str(o.path), o.score) for o in void.rows], (
                    roots,
                    query,
                )
                assert built.errors == void.errors, (roots, query)
                assert not [e for e in built.errors if e.kind == ErrorKind.truncated], (roots, query)
                answered += len(built.rows)
        assert answered >= 15
        await fs.close()

    async def test_a_small_scope_under_a_wide_parent_takes_the_exact_rung(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scope moved off the exact rung by a list that holds its
        parent's entries, and cut at the probe budget its own size never reaches."""
        # Neither value can be 1: the list holds the root beside its file,
        # and a window of 1 that fills records a truncation on the exact rung.
        monkeypatch.setattr(search_module, "SCOPE_ID_BUDGET", 2)
        monkeypatch.setattr(search_module, "FUSION_K", 2)
        filler = " ".join(f"word{i}" for i in range(200))
        files = {f"/big/n{i:02}.txt": "alpha alpha alpha alpha\n" for i in range(12)}
        files["/big/small/s.txt"] = f"alpha {filler}\n"
        storage = await _indexed(tmp_path, files)
        fs = AsyncVirtualFileSystem(storage=storage)
        result = await fs.search("alpha", paths=("/big/small",))
        assert _paths(result) == ["/big/small/s.txt"]
        assert [e for e in result.errors if e.kind == ErrorKind.truncated] == []
        await fs.close()


class TestRounds:
    async def test_a_term_past_the_head_blocks_is_fetched_by_key_in_round_two(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 140 docs share ``common`` (two blocks); the anchor sits in the
        # second block, so a one-block head cannot answer without round two.
        files = {f"/c/{i:04}.txt": f"common word number {i}\n" + ("anchor\n" if i == 130 else "") for i in range(140)}
        storage = await _indexed(tmp_path, files)
        reference = await storage.search(query="common anchor", limit=5)
        assert _paths(reference)[0] == "/c/0130.txt"
        wanted: list[dict[str, list[int]]] = []
        real = lexical_module.tail_block_statements

        def spying(postings, asked, *rest):
            wanted.append({term: list(nos) for (_epoch, term), nos in asked.items()})
            return real(postings, asked, *rest)

        monkeypatch.setattr(lexical_module, "tail_block_statements", spying)
        monkeypatch.setattr(lexical_module, "HEAD_BLOCKS", 1)
        result = await storage.search(query="common anchor", limit=5)
        assert wanted == [{"common": [1]}]  # one term wanting one block: the second block of ``common``
        assert [(str(o.path), o.score) for o in result.rows] == [(str(o.path), o.score) for o in reference.rows]
        await storage.close()

    async def test_the_tail_fetch_returns_every_terms_blocks_under_statistics(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Two terms of 300 documents (three blocks each), the anchor in each
        # term's last block, the later-sorting term asked first.
        files = {f"/z/{i:04}.txt": f"zeta word {i}\n" + ("anchor\n" if i == 290 else "") for i in range(300)}
        files |= {f"/a/{i:04}.txt": f"alpha word {i}\n" + ("anchor\n" if i == 290 else "") for i in range(300)}
        storage = await _indexed(tmp_path, files)
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.exec_driver_sql("ANALYZE")
            stat_rows = (await conn.exec_driver_sql("SELECT count(*) FROM sqlite_stat1")).scalar_one()
        assert stat_rows > 0
        selected: list[list[int]] = []
        scored: list[list[int]] = []
        real_select, real_score = lexical_module.select_blocks, lexical_module.score_blocks

        def recording_select(*args: Any, **kwargs: Any) -> Any:
            chosen = real_select(*args, **kwargs)
            selected.extend([no for no in competing if no >= lexical_module.HEAD_BLOCKS] for competing in chosen)
            return chosen

        def counting_score(blocks: Any, *args: Any, **kwargs: Any) -> Any:
            scored.append([block.term for block in blocks])
            return real_score(blocks, *args, **kwargs)

        monkeypatch.setattr(lexical_module, "select_blocks", recording_select)
        monkeypatch.setattr(lexical_module, "score_blocks", counting_score)
        monkeypatch.setattr(lexical_module, "HEAD_BLOCKS", 1)
        result = await storage.search(query="zeta alpha anchor", limit=5)
        assert result.success is True
        assert [len(tail) for tail in selected] == [2, 2]
        head, full = scored[0], scored[1]
        beyond_head = Counter(full)
        beyond_head.subtract(Counter(head))
        fetched = sum(beyond_head.values())
        assert sum(map(len, selected)) - fetched == 0  # every wanted block was scored
        assert beyond_head == Counter({0: 2, 1: 2})
        await storage.close()


class TestProbes:
    async def test_a_wide_rung_that_runs_short_deepens_then_records(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(search_module, "FUSION_K", 1)
        monkeypatch.setattr(search_module, "PROBE_DEEPEN", 1)
        result = await storage.search(query="tokens", limit=10)
        assert result.success is True
        [record] = [e for e in result.errors if e.severity == Severity.warning]
        assert record.kind == ErrorKind.truncated and record.severity == Severity.warning
        assert record.data == {"window": 1, "found": 1}
        assert "scope probe budget" in record.message
        await storage.close()

    async def test_a_truncation_records_the_window_its_last_probe_ranked(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the record naming the window a probe after the last would have ranked, four times the real one."""
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(search_module, "FUSION_K", 1)
        real = search_module.chunk_ranking
        depths: list[int] = []

        async def spied(*args: Any, **kwargs: Any) -> Any:
            depths.append(args[5])
            return await real(*args, **kwargs)

        monkeypatch.setattr(search_module, "chunk_ranking", spied)
        result = await storage.search(query="tokens", limit=10)
        [record] = [e for e in result.errors if e.kind == ErrorKind.truncated]
        assert depths == [1, search_module.PROBE_DEEPEN] and record.data == {"window": depths[-1], "found": 4}, record
        await storage.close()

    async def test_a_narrow_rung_with_a_full_window_records_it(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(search_module, "FUSION_K", 1)
        result = await storage.search(query="tokens", limit=3, globs=("src/**",))
        [record] = [e for e in result.errors if e.severity == Severity.warning]
        assert "candidate window" in record.message and record.data == {"window": 1, "found": 1}
        await storage.close()

    def test_round_two_arms_pack_under_the_parameter_budget(self) -> None:
        arms = [(3, true()), (3, true()), (5, true()), (2, true())]
        packed = lexical_module._packed_arms(arms, 6)
        assert [len(statement) for statement in packed] == [2, 1, 1]
        assert lexical_module._packed_arms([], 6) == []

    def test_the_tail_fetch_takes_the_tuple_form_where_declared(self) -> None:
        postings = build_vfs_tables().lex_postings
        wanted = {(1, "the"): [8, 9, 10], (1, "is"): [8, 9, 10, 11]}

        def compiled(profile: Any, dialect: Any, budget: int) -> list[tuple[str, int]]:
            statements = lexical_module.tail_block_statements(postings, wanted, profile, budget)
            rendered = [s.compile(dialect=dialect, compile_kwargs={"render_postcompile": True}) for s in statements]
            return [(str(c), len(c.params)) for c in rendered]

        # Each slot's block is one (epoch, term, block_no) triple, three binds, a third of the budget a statement.
        tuple_form = compiled(SQLITE, sqlite.dialect(), 7)
        assert [binds // 3 for _, binds in tuple_form] == [2, 2, 2, 1]
        assert all("IN (VALUES" in text and " OR " not in text for text, _ in tuple_form)
        # The arms pack under the membership budget, which nets the reserve, never the whole parameter budget.
        arms = compiled(NO_TUPLES, sqlite.dialect(), 8)
        assert [binds for _, binds in arms] == [5, 6]
        assert all(" OR " not in text and "VALUES" not in text for text, _ in arms)
        [(packed, binds)] = compiled(NO_TUPLES, sqlite.dialect(), 16)
        assert binds == 11 and " OR " in packed and "VALUES" not in packed

    def test_the_tail_fetch_keeps_the_reserve_under_a_tight_budget(self) -> None:
        """Guards: the ``OR`` arms packed to the whole parameter budget, leaving the driver's reserve no room."""
        postings = build_vfs_tables().lex_postings
        wanted = {(epoch, term): list(range(40)) for epoch in range(1, 97) for term in ("heron", "kestrel")}
        budget = membership_budget(NO_TUPLES, 2_099)
        statements = lexical_module.tail_block_statements(postings, wanted, NO_TUPLES, budget)
        compile_kwargs = {"render_postcompile": True}
        binds = [len(s.compile(dialect=sqlite.dialect(), compile_kwargs=compile_kwargs).params) for s in statements]
        assert sum(binds) == 96 * 2 * 42 and all(count <= budget for count in binds), (budget, binds)


class TestOverlay:
    async def test_a_never_indexed_store_serves_from_live_text(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert _paths(result)[0] == "/notes.txt"
        [region] = result.rows[0].regions
        assert (region.start, region.end, region.content) == (1, 1, None)
        # The overlay's preview is cut from the live body, read once more for the entries that answer — no chunk row.
        assert region.preview == "A stream of **tokens**, **tokens**, **tokens**."
        assert (region.preview_start, region.preview_end) == (1, 1)
        assert result.lexical_stats is not None and result.lexical_stats["n_docs"] == 0
        await storage.close()

    async def test_a_written_file_with_a_new_word_is_found_before_rebuild(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="zebra tokens\n")])).success
        result = await storage.search(query="zebra")
        assert _paths(result) == ["/fresh.txt"]
        # The overlay and the index share one scale: the fresh row ranks among indexed rows.
        mixed = await storage.search(query="tokens")
        assert "/fresh.txt" in _paths(mixed) and mixed.rows[0].score == 1.0
        await storage.close()

    async def test_a_dirty_row_out_of_scope_leaves_the_overlay_empty(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/docs/fresh.md"), content="tokens late\n")])).success
        admitted_sizes: list[int] = []
        real = search_module._overlay

        async def spying(session, tables, profile, budget, executor, admitted, terms, stats, deadline):
            admitted_sizes.append(len(admitted))
            return await real(session, tables, profile, budget, executor, admitted, terms, stats, deadline)

        monkeypatch.setattr(search_module, "_overlay", spying)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert set(_paths(result)) == {"/src/lexer.py", "/src/parser.py"}
        assert admitted_sizes == [0]  # the scan ran and nominated nothing in scope
        await storage.close()

    def test_the_overlay_reads_the_shared_scan_tier_budget(self) -> None:
        """Guards: either verb cutting the dirty rows at a count of its own, or holding a budget name of its own
        for the scan tier beside the shared one."""
        assert scope_module.SCAN_TIER_BUDGET == 25_000
        assert search_module.SCAN_TIER_BUDGET == grep_module.SCAN_TIER_BUDGET == scope_module.SCAN_TIER_BUDGET
        shared = {"SCAN_TIER_BUDGET", "CONTENT_BYTE_BUDGET", "WALL_TIME_BUDGET"}
        search_budgets = {name for name in vars(search_module) if name.endswith("_BUDGET")}
        grep_budgets = {name for name in vars(grep_module) if name.endswith("_BUDGET")}
        assert search_budgets == shared | {"SCOPE_ID_BUDGET"}
        assert grep_budgets == shared | {"POSTING_BYTE_BUDGET"}

    async def test_the_overlay_budget_truncates_loudly(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = await _fresh(tmp_path)
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 2)
        result = await storage.search(query="tokens")
        assert result.success is True
        [record] = [e for e in result.errors if e.severity == Severity.warning]
        assert record.kind == ErrorKind.truncated and record.data == {"scanned": 2, "budget": 2}
        await storage.close()

    async def test_two_stores_that_differ_only_in_hidden_dirty_rows_answer_alike(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the scan tier cut before the caller's view, so dirty rows it cannot read take the cut's places
        and move its record; the mutant is the packed group left out of the scan-tier statement."""
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 2)
        alone, beside = await partial_store(0), await partial_store(5)
        try:
            answers = [await store.search(query="lantern", authority=BOB) for store in (alone, beside)]
        finally:
            await alone.close()
            await beside.close()
        assert answers[0].success is True, answers[0].errors
        assert {"/pub/fresh0.md", "/pub/fresh1.md"} <= set(_paths(answers[0]))
        assert _seen(answers[1]) == _seen(answers[0])

    async def test_a_widened_clause_never_serves_a_hidden_dirty_row(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the view's check dropped from the scan tier's rows, so a pushdown that admits too much is
        trusted; both row_predicate and clauses are widened to admit every row, and the authority must still hold."""
        storage = await partial_store(5)
        monkeypatch.setattr(Visibility, "row_predicate", lambda _self, *, include_directories=False: (true(), 0))
        monkeypatch.setattr(Visibility, "clauses", lambda _self, entry=None: [Clause(true(), 0)])
        try:
            result = await storage.search(query="lantern", authority=BOB)
        finally:
            await storage.close()
        assert result.success is True, result.errors
        assert sorted(_paths(result)) == ["/pub/fresh0.md", "/pub/fresh1.md", "/pub/indexed.md"]

    async def test_a_fanned_view_keeps_every_readable_dirty_row(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: hidden dirty rows ahead of a caller whose rights fan out; on SQLite the single row_predicate
        handles the whole view in one statement, while on the generic floor (range_source=None) every packed
        group runs and merges without stopping early."""
        readable = [f"/f{n:02}/r.md" for n in range(3)]
        storage = await _twenty_folders(tmp_path, readable, [f"/a{n}/h.md" for n in range(5)])
        try:
            monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 3)
            monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
            with _recorded(storage) as statements:
                result = await storage.search(query="lantern", authority=BOB)
            assert result.success is True, result.errors
            assert sorted(_paths(result)) == readable
            assert [e.data for e in result.errors if e.kind == ErrorKind.truncated] == []
            assert sum("unlikely(" in statement for statement in statements) == 1

            # Generic floor (no range source) falls back to packed clause groups.
            no_range = replace(SQLITE, range_source=None)
            monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))
            with _recorded(storage) as floor_statements:
                floor_result = await storage.search(query="lantern", authority=BOB)
            assert floor_result.success is True, floor_result.errors
            assert sorted(_paths(floor_result)) == readable
            assert [e.data for e in floor_result.errors if e.kind == ErrorKind.truncated] == []
            # At 56 binds the depth half of the packing cap (936) is wider than the bind half.
            groups = scope_module._packed(await _read_clauses(storage, BOB, 56), 56 // 2)
            assert len(groups) > 1
            assert sum("unlikely(" in statement for statement in floor_statements) == len(groups)
        finally:
            await storage.close()

    async def test_a_fanned_views_merge_keeps_the_window_that_reports_its_overflow(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the merge across a fanned caller's packed groups pruned to the lowest ``limit`` paths, not
        ``limit + 1``, so readable rows past the cut vanish and no truncation record says so.

        Each readable dirty file sits under a folder another group admits, so
        no one statement overflows and only the merged window can.
        """
        readable = ["/f00/r.md", "/f06/r.md", "/f12/r.md", "/f18/r.md"]
        storage = await _twenty_folders(tmp_path, readable, [])
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 2)
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 2)
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        searched = await storage.search(query="lantern", authority=BOB)
        grepped = await storage.grep(pattern="lantern", authority=BOB)
        await storage.close()
        assert sorted(_paths(searched)) == readable[:2]
        assert [e.data for e in searched.errors if e.kind == ErrorKind.truncated] == [{"scanned": 2, "budget": 2}]
        assert _paths(grepped) == readable[:2]
        truncated = [e.data for e in grepped.errors if e.kind == ErrorKind.truncated]
        assert truncated == [{"scanned": 2, "index": 0, "budget": 2}]

    async def test_the_kernel_overlay_scores_as_the_oracle_does(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the kernel counting a term, a length or a body differently from tokenize-and-count,
        or the batched postings scoring differently from one pass over every body."""
        indexed = {
            "/idx/a.txt": "tokens of the parser stream\n",
            "/idx/b.txt": "a lexer stream\n",
            "/idx/c.txt": "tokens tokens everywhere\n",
        }
        storage = await _indexed(tmp_path, indexed)
        bodies = [f"{'tokens ' * (i % 4)}stream number {i} {'parser ' * (i % 3)}\n" for i in range(12)]
        dirty = [Entry(path=Path(f"/dirty/{i:02}.txt"), content=body) for i, body in enumerate(bodies)]
        assert (await storage.write(entries=dirty, parents=True)).success is True
        kernel = await storage.search(query="tokens parser stream", limit=20)
        assert kernel.success is True and len(kernel.rows) == 15

        def counted(docs: Any, terms: Any, *, budget: float | None) -> OverlayPostings:
            return pure_overlay_postings(docs, terms)

        monkeypatch.setattr(search_module, "overlay_postings", counted)
        monkeypatch.setattr(search_module, "score_blocks", pure_score_blocks)
        monkeypatch.setattr(lexical_module, "score_blocks", pure_score_blocks)
        oracle = await storage.search(query="tokens parser stream", limit=20)
        assert _ranked(kernel) == _ranked(oracle)
        await storage.close()

    async def test_the_overlay_fetches_bodies_in_byte_batches(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: every admitted body fetched in one statement whatever the byte budget,
        or a batch's surrogate ids fetched for the whole overlay at once."""
        files = {f"/d/{i}.txt": f"tokens body number {i}\n" for i in range(5)}
        storage = await _fresh(tmp_path, files)
        with _recorded(storage) as whole:
            reference = await storage.search(query="tokens")
        assert len(reference.rows) == 5
        # One nominee fetch, one surrogate fetch, one body fetch, plus the preview fetch.
        assert _overlay_legs(whole) == (2, 1, 1)
        monkeypatch.setattr(search_module, "CONTENT_BYTE_BUDGET", len(files["/d/0.txt"].encode()))
        with _recorded(storage) as batched:
            result = await storage.search(query="tokens")
        # One body and one surrogate fetch per batch of one, plus the preview; the nominee fetch stays one.
        assert _overlay_legs(batched) == (6, 5, 1)
        assert _ranked(result) == _ranked(reference)
        await storage.close()

    async def test_overlay_previews_come_from_one_bounded_fetch_of_the_answer(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the overlay keeping bodies past its batch, or the preview fetch reading
        every scored body instead of the entries in the answer."""
        files = {
            "/d/a.txt": "tokens tokens tokens\n",
            "/d/b.txt": "tokens tokens filler\n",
            "/d/c.txt": "tokens filler filler\n",
            "/d/d.txt": "nothing here\n",
            "/d/e.txt": "other words\n",
        }
        storage = await _fresh(tmp_path, files)
        returned: list[Any] = []
        real_overlay = search_module._overlay

        async def spying_overlay(*args: Any) -> Any:
            outcome = await real_overlay(*args)
            returned.append(outcome)
            return outcome

        fetched: list[list[Any]] = []
        real_fetch = search_module.content_for_entries

        async def spying_fetch(session, tables, profile, membership_budget, entry_ids):
            fetched.append(list(entry_ids))
            return await real_fetch(session, tables, profile, membership_budget, entry_ids)

        monkeypatch.setattr(search_module, "_overlay", spying_overlay)
        monkeypatch.setattr(search_module, "content_for_entries", spying_fetch)
        result = await storage.search(query="tokens", limit=2)
        assert _paths(result) == ["/d/a.txt", "/d/b.txt"]
        [(hits, completed)] = returned
        assert completed is True and set(hits) == await _entry_ids(storage, ["/d/a.txt", "/d/b.txt", "/d/c.txt"])
        assert all(isinstance(hit, search_module._Hit) for hit in hits.values())
        counted, previewed = fetched
        assert len(counted) == 5
        assert set(previewed) == await _entry_ids(storage, ["/d/a.txt", "/d/b.txt"])
        await storage.close()

    async def test_no_preview_fetch_when_the_overlay_does_not_answer(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a preview fetch issued for an answer that holds no overlay entry."""
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="nothing here\n")])).success
        fetched: list[list[Any]] = []
        real_fetch = search_module.content_for_entries

        async def spying_fetch(session, tables, profile, membership_budget, entry_ids):
            fetched.append(list(entry_ids))
            return await real_fetch(session, tables, profile, membership_budget, entry_ids)

        monkeypatch.setattr(search_module, "content_for_entries", spying_fetch)
        result = await storage.search(query="tokens")
        assert set(_paths(result)) == {"/notes.txt", "/src/lexer.py", "/src/parser.py", "/docs/tokens.md"}
        assert [len(ids) for ids in fetched] == [1]  # the dirty row was counted; nothing was previewed
        await storage.close()

    async def test_an_overlay_entry_purged_before_the_preview_read_is_absent(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a body missing from the preview read raising out of the call instead of leaving its
        entry absent, as grep leaves a body that did not come back."""
        files = {
            "/d/a.txt": "tokens tokens tokens\n",
            "/d/b.txt": "tokens tokens filler\n",
            "/d/c.txt": "tokens filler filler\n",
        }
        storage = await _fresh(tmp_path, files)
        real_fetch = search_module.content_for_entries
        calls = {"n": 0}

        async def purged_before_the_preview(session, tables, profile, membership_budget, entry_ids):
            calls["n"] += 1
            bodies = await real_fetch(session, tables, profile, membership_budget, entry_ids)
            if calls["n"] == 2:  # the preview read: the best entry's body is gone
                bodies.pop(next(iter(entry_ids)))
            return bodies

        monkeypatch.setattr(search_module, "content_for_entries", purged_before_the_preview)
        result = await storage.search(query="tokens", limit=2)
        assert result.success is True, result.errors
        assert calls["n"] == 2
        assert _paths(result) == ["/d/b.txt"]
        await storage.close()

    async def test_a_rival_publish_between_the_reads_is_redriven(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="tokens late\n")])).success
        moves = {"n": 0}

        async def rival() -> None:
            if moves["n"] == 0:
                moves["n"] += 1
                assert (await storage.rebuild()).success is True

        with installed("search:after-pointer-read", rival):
            result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert "/fresh.txt" in _paths(result) and moves["n"] == 1
        await storage.close()

    async def test_an_empty_overlay_verdict_is_reverified_after_the_fetch(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The race shape: the advisory read misses a fresh row the
        # authoritative read sees, and the overlay serves it mid-call.
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="tokens late\n")])).success
        real = search_module.pointer_with_overlay
        calls = {"n": 0}

        async def blind_preamble(session, tables):
            calls["n"] += 1
            snapshot = await real(session, tables)
            return snapshot._replace(overlay_empty=True) if calls["n"] == 1 else snapshot

        real_epoch = search_module.current_generation
        epoch_calls = {"n": 0}

        async def counting_epoch(session, tables):
            epoch_calls["n"] += 1
            return await real_epoch(session, tables)

        monkeypatch.setattr(search_module, "pointer_with_overlay", blind_preamble)
        monkeypatch.setattr(search_module, "current_generation", counting_epoch)
        result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert "/fresh.txt" in _paths(result)
        assert calls["n"] == 2  # advisory, then authoritative
        assert epoch_calls["n"] == 1  # a rescued verdict is never skip-verified
        await storage.close()

    async def test_a_pointer_that_never_settles_classifies_conflict(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)  # the classification is pinned, not the backoff
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="tokens late\n")])).success
        real = search_module.current_generation
        calls = {"n": 0}

        async def always_moving(session, tables):
            calls["n"] += 1
            return (await real(session, tables)) + calls["n"]

        monkeypatch.setattr(search_module, "current_generation", always_moving)
        result = await storage.search(query="tokens")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.conflict and result.errors[0].retryable is True
        assert result.errors[0].message.endswith("the index generation moved mid-search"), result.errors[0].message
        await storage.close()

    def test_overlay_blocks_take_counted_postings_and_local_statistics(self) -> None:
        """Guards: a block encoded in arrival order (path order) rather than doc-id order,
        or the local statistics counted over anything but the bodies the kernel reached."""
        assert search_module._text(b"alpha beta") == search_module._text("alpha beta") == "alpha beta"
        # Two bodies, "alpha beta" (id 1) and "beta beta gamma" (id 2), counted in reverse path order.
        counted = search_module._OverlayCount([[(2, 2, 3), (1, 1, 2)], []], 2, 5)
        blocks, idfs, avg_dl = search_module._overlay_blocks(
            counted, ["beta", "delta"], TermStatistics({}, 0, 0.0, 1.2, 0.75, {})
        )
        assert [block.term for block in blocks] == [0]  # delta occurs nowhere: no block
        assert blocks[0].doc_ids == encode_block([1, 2], [1, 2], [2, 3])[0]
        assert avg_dl == 2.5 and idfs[0] == pytest.approx(0.1823, abs=1e-3)
        assert idfs[1] > idfs[0]  # the rarer term (absent) takes the higher idf
        nothing = search_module._OverlayCount([[]], 0, 0)
        stats = TermStatistics({}, 0, 0.0, 1.2, 0.75, {})
        blocks, idfs, avg_dl = search_module._overlay_blocks(nothing, ["beta"], stats)
        assert blocks == [] and avg_dl == 0.0 and len(idfs) == 1

    async def test_an_overlay_hit_spans_its_whole_body_and_previews_the_best_window(self, tmp_path: Any) -> None:
        body = "".join(f"line {i} of prose\n" for i in range(1, 9)) + "the lantern line\nlast line\n"
        storage = await _fresh(tmp_path, {"/fresh.md": body})
        [row] = (await storage.search(query="lantern")).rows
        [region] = row.regions
        assert (region.start, region.end, region.content) == (1, 10, None)
        assert region.preview is not None and region.preview.endswith("line 8 of prose\nthe **lantern** line")
        assert (region.preview_start, region.preview_end) == (6, 9)  # the earliest window holding the hit
        await storage.close()


class TestBudgets:
    async def test_an_expired_wall_budget_truncates_and_skips_the_overlay(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path, search_wall_seconds=1e-9)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="tokens late\n")])).success
        result = await storage.search(query="tokens")
        assert result.success is True
        assert any("wall-time budget" in e.message for e in result.errors)
        assert "/fresh.txt" not in _paths(result)
        await storage.close()

    async def test_a_scan_the_wall_stops_records_the_wall(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: a scan stopped at the wall taken for a whole one: its loop breaks between statements
        and writes no record, and the stages after it finish at once over the rows it did not read."""
        storage = await _fresh(tmp_path)
        assert "/src/lexer.py" in _paths(await storage.search(query="tokens"))
        real = search_module.entries_for_scan
        scans: list[int] = []

        async def stopped(*args: Any, deadline: Any, **kwargs: Any) -> Any:
            # The clock passes the wall as the scan begins: it issues no statement and returns no row.
            object.__setattr__(deadline, "at", -1.0)
            nominees = await real(*args, deadline=deadline, **kwargs)
            scans.append(len(nominees.rows))
            return nominees

        monkeypatch.setattr(search_module, "entries_for_scan", stopped)
        result = await storage.search(query="tokens")
        assert scans == [0]
        assert result.success is True and _paths(result) == []
        assert len(_walls(result)) == 1
        await storage.close()

    async def test_a_wall_that_passes_after_its_read_does_not_skip_the_scan_unrecorded(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a second read of the clock deciding the skip: the wall passing between the two reads
        would leave the scan out with no record."""
        storage = await _indexed(tmp_path)
        made: list[Deadline] = []
        reads: list[int] = []
        real = search_module.pointer_with_overlay

        class Kept:
            @staticmethod
            def after(seconds: float) -> Deadline:
                made.append(Deadline.after(seconds))
                return made[-1]

        async def passed(*args: Any, **kwargs: Any) -> Any:
            again = await real(*args, **kwargs)
            reads.append(1)
            if len(reads) < 2:
                return again
            # During the second read the clock passes the wall and a write lands, so the scan is owed.
            object.__setattr__(made[-1], "at", -1.0)
            return again._replace(overlay_empty=False)

        monkeypatch.setattr(search_module, "Deadline", Kept)
        monkeypatch.setattr(search_module, "pointer_with_overlay", passed)
        result = await storage.search(query="tokens")
        assert len(reads) == 2 and result.success is True
        assert len(_walls(result)) == 1
        await storage.close()

    async def test_search_gates_judge_on_the_process_pool(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the gates built once per hop, or judged off the process pool."""
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/src/fresh.py"), content="tokens late\n")])).success
        spy = _SetSpy(monkeypatch)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert "/src/fresh.py" in _paths(result) and "/src/lexer.py" in _paths(result)
        assert spy.builds == 1 and len(spy.threads) >= 2
        assert all(name.startswith("vfs-offload") for name in spy.threads), spy.threads
        await storage.close()

    async def test_an_unfinished_gate_judgement_truncates_once(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an unfinished judgement recorded once per hop, or not at all."""
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/src/fresh.py"), content="tokens late\n")])).success
        spy = _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert len(spy.threads) >= 2
        [wall] = _walls(result)
        assert (wall.kind, wall.severity) == (ErrorKind.truncated, Severity.warning)
        await storage.close()

    async def test_an_expired_wall_and_an_unfinished_judgement_record_once(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the wall's two sites each appending their own record."""
        storage = await _indexed(tmp_path, search_wall_seconds=1e-9)
        _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert result.success is True
        assert len(_walls(result)) == 1
        await storage.close()

    async def test_an_unfinished_chunk_entry_judgement_records_the_wall(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the chunk entries' completion flag ignored: a fully indexed call makes no overlay hop."""
        storage = await _indexed(tmp_path)
        spy = _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert spy.threads and "/src/lexer.py" in _paths(result)
        assert len(_walls(result)) == 1
        await storage.close()

    async def test_an_unfinished_overlay_judgement_records_the_wall(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the overlay's completion flag ignored: a never-indexed store judges only there."""
        storage = await _fresh(tmp_path)
        spy = _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="tokens", globs=("src/**",))
        assert len(spy.threads) == 1 and "/src/lexer.py" in _paths(result)
        assert len(_walls(result)) == 1
        await storage.close()

    @pytest.mark.parametrize("scope", [{"globs": ("src/**",)}, {"globs_not": ("*.md",)}], ids=["allow", "wide"])
    async def test_an_unfinished_vector_judgement_records_the_wall(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, scope: dict[str, Any]
    ) -> None:
        """Guards: the vector leg's completion flag ignored, on its allow-list branch or its probe loop,
        or its record dropped: terms the index never saw leave the vector leg the only one judging."""
        storage = await _indexed(tmp_path, embedder=HashEmbeddingProvider())
        spy = _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="zebra quantum", **scope)
        assert spy.threads and _paths(result)
        assert len(_walls(result)) == 1
        await storage.close()

    async def test_a_wall_inside_the_overlay_hop_records_once_and_keeps_what_was_reached(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the kernel's completion flag ignored, a stopped batch's postings dropped,
        or the wall recorded once per batch instead of once per call."""
        storage = await _indexed(tmp_path, search_wall_seconds=WALL_TIME_BUDGET)
        dirty = [
            Entry(path=Path("/dirty/a.txt"), content="tokens early\n"),
            Entry(path=Path("/dirty/b.txt"), content="tokens later\n"),
        ]
        assert (await storage.write(entries=dirty, parents=True)).success is True
        real = search_module.overlay_postings
        budgets: list[float | None] = []

        def stopping(docs: Any, terms: Any, *, budget: float | None) -> OverlayPostings:
            budgets.append(budget)
            counted = real(docs[:1], terms, budget=budget)
            return OverlayPostings(counted.postings, 1, counted.total_dl, False)

        monkeypatch.setattr(search_module, "overlay_postings", stopping)
        # A clock that stands still: only the kernel's own stop ends the call, however slow the machine.
        monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0)
        result = await storage.search(query="tokens")
        assert result.success is True
        # The hop's budget is the wall's remainder cut at worker start, never unbounded.
        assert budgets == [WALL_TIME_BUDGET]
        [wall] = _walls(result)
        assert (wall.kind, wall.severity, wall.data) == (ErrorKind.truncated, Severity.warning, None)
        indexed = {"/notes.txt", "/src/lexer.py", "/src/parser.py", "/docs/tokens.md"}
        assert set(_paths(result)) == indexed | {"/dirty/a.txt"}
        await storage.close()

    async def test_a_wall_between_overlay_batches_records_once_and_keeps_the_batches_counted(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the deadline unread between batches, so an expired call keeps fetching bodies,
        or the batches counted before the wall dropped from the answer."""
        files = {f"/d/{i}.txt": f"tokens body number {i}\n" for i in range(5)}
        storage = await _fresh(tmp_path, files, search_wall_seconds=WALL_TIME_BUDGET)
        monkeypatch.setattr(search_module, "CONTENT_BYTE_BUDGET", len(files["/d/0.txt"].encode()))
        real_kernel = search_module.overlay_postings
        now = {"seconds": 0.0}

        def counting_kernel(docs: Any, terms: Any, *, budget: float | None) -> OverlayPostings:
            now["seconds"] = 1e6  # the wall passes, as search reads it, once the first batch is counted
            return real_kernel(docs, terms, budget=budget)

        monkeypatch.setattr(deadline_module, "monotonic", lambda: now["seconds"])
        monkeypatch.setattr(search_module, "overlay_postings", counting_kernel)
        with _recorded(storage) as statements:
            result = await storage.search(query="tokens")
        assert result.success is True
        assert len(_walls(result)) == 1
        assert _paths(result) == ["/d/0.txt"]  # the first batch's body, the only one fetched
        # The first batch's surrogate and body fetch, the preview fetch, the nominee fetch: no second batch ran.
        assert _overlay_legs(statements) == (2, 1, 1)
        await storage.close()

    async def test_traits_declare_the_lexical_leg_and_its_overlay(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path)
        traits = storage.traits()
        assert traits["search_signals"] == "lexical" and traits["search_staleness"] == "overlay"
        await storage.close()


# A partial caller's store: bob reads ``/d`` alone, and the file a whole caller ranks first is under ``/h``.
PARTIAL = {
    "/d/a.txt": "tokens once\n",
    "/d/b.txt": "tokens tokens and more words here\n",
    "/h/c.txt": "tokens tokens tokens\n",
}


async def _partial_store(tmp_path: Any = None) -> DatabaseStorage:
    """The partial caller's store, in memory or, for a node that commits a rival mid-call, on a file."""
    storage = InMemoryStorage() if tmp_path is None else DatabaseStorage(url=_url(tmp_path))
    entries = [Entry(path=Path(path), content=body) for path, body in PARTIAL.items()]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    assert (await storage.grant(path=Path("/d"), principal="bob", level="read", authority=SYSTEM)).success is True
    assert (await storage.rebuild()).success is True
    return storage


def _read_committed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Model an engine whose read statements each see the latest commit, as one at READ COMMITTED does.

    A read op's connection is told to issue no ``BEGIN``, so SQLite takes
    no snapshot for the call and a rival committed at a seam is seen by
    the statements after it. Writers keep their transaction.
    """
    real = backend_module.op_execution_options

    def unpinned(profile: Any, *, writer: bool) -> dict[str, str | bool]:
        options = real(profile, writer=writer)
        return options if writer else {**options, "vfs_no_begin": True}

    monkeypatch.setattr(backend_module, "op_execution_options", unpinned)


def _bump_the_chunk_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    """A chunk-generation bump as a release makes it: the next run re-splits every entry into fresh chunk ids."""
    real = indexing_module.chunk_generation
    monkeypatch.setattr(indexing_module, "chunk_generation", lambda: real() + "-bumped")


def _text_reads(monkeypatch: pytest.MonkeyPatch, *, lose: str = "never") -> list[int | None]:
    """The chunk double: the real text read, the smallest chunk id it returned removed from the result.

    *lose* is ``never`` (a spy), ``first`` (the first call only) or
    ``every``. The list gains one item per text read: the id removed, or
    ``None``.
    """
    real = search_module._chunk_texts
    reads: list[int | None] = []

    async def losing(session, tables, chunk_ids, profile, membership_budget):
        texts = await real(session, tables, chunk_ids, profile, membership_budget)
        removed = min(texts) if lose == "every" or (lose == "first" and not reads) else None
        reads.append(removed)
        return {chunk_id: row for chunk_id, row in texts.items() if chunk_id != removed}

    monkeypatch.setattr(search_module, "_chunk_texts", losing)
    return reads


def _body_reads(monkeypatch: pytest.MonkeyPatch, *, lose: str = "never") -> list[int]:
    """The body double: the real live-body read, its result emptied on the ``first`` call or on ``every`` call.

    With *lose* ``never`` it is a spy. The list gains one item per call:
    how many entries the read was asked for.
    """
    real = search_module._resplit_bodies
    reads: list[int] = []

    async def losing(session, tables, profile, membership_budget, entry_ids, view):
        bodies = await real(session, tables, profile, membership_budget, entry_ids, view)
        reads.append(len(entry_ids))
        return {} if lose == "every" or (lose == "first" and len(reads) == 1) else bodies

    monkeypatch.setattr(search_module, "_resplit_bodies", losing)
    return reads


async def _chunk_owner(storage: DatabaseStorage, chunk_id: int | None) -> str:
    """The path of the entry that owns chunk *chunk_id*."""
    entry, chunks = storage._host.tables.entry, storage._host.tables.chunks
    owner = select(entry.c.path).join(chunks, chunks.c.entry_id == entry.c.entry_id).where(chunks.c.id == chunk_id)
    async with storage._host.session_factory() as session:
        return (await session.execute(owner)).scalar_one()


def _regions(result: Ranking) -> dict[str, Any]:
    return {str(o.path): o.regions for o in result.rows}


def _kinds(result: Rows[Any]) -> list[Any]:
    return [error.kind for error in result.errors]


class TestVanishedChunks:
    """A chunk row a chunk pass or a destroy removed under a search: its entry answers from its live body, or the
    call runs again; it never raises."""

    async def test_search_after_a_chunk_generation_bump_answers_as_before(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a bump's run leaving the published epoch naming chunk rows it deleted, with a
        search that then raises for the first of them."""
        storage = await _indexed(tmp_path)
        settled = await storage.search(query="tokens")
        assert settled.success is True and len(settled.rows) == 4
        _bump_the_chunk_generation(monkeypatch)
        assert (await storage.rebuild()).success is True
        bumped = await storage.search(query="tokens")
        assert bumped.success is True, bumped.errors
        assert _ranked(bumped) == _ranked(settled)
        await storage.close()

    async def test_a_search_during_a_generation_bump_ranks_from_the_published_epoch(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a re-split entry dropped from the answer or redriven until the call gives up,
        where its unchanged body answers it in one bounded read."""
        storage = await _indexed(tmp_path)
        with _recorded(storage) as undisturbed:
            settled = await storage.search(query="tokens")
        reads = _text_reads(monkeypatch)
        _bump_the_chunk_generation(monkeypatch)
        during: list[tuple[Ranking, int]] = []

        async def observe() -> None:
            with _recorded(storage) as statements:
                result = await storage.search(query="tokens")
            during.append((result, len(statements)))

        with installed("rebuild:before-publish", observe):
            assert (await storage.rebuild()).success is True
        [(result, issued)] = during
        assert result.success is True, result.errors
        assert _ranked(result) == _ranked(settled) and result.errors == settled.errors
        for row in result.rows:
            [region] = row.regions
            assert (region.start, region.content) == (1, None)
        assert reads == [None]  # one text read: nothing was redriven
        assert (len(undisturbed), issued) == (9, 10)  # one bounded body read more than the settled search
        await storage.close()

    async def test_grep_and_search_stay_whole_through_a_generation_bump(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a re-split entry sent to the scan tier for the length of the build, where both
        verbs answer the first rows in path order and a truncation record."""
        files = {f"/d/f{i:02}.txt": f"plain words in file number {i}\n" for i in range(21)}
        files["/d/f18.txt"] = "a lantern hangs by the door\n"
        files["/d/f19.txt"] = "the lantern, the lantern\n"
        storage = await _indexed(tmp_path, files)
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 5)
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 5)
        searched = await storage.search(query="lantern")
        grepped = await storage.grep(pattern="lantern")
        assert set(_paths(searched)) == set(_paths(grepped)) == {"/d/f18.txt", "/d/f19.txt"}
        assert ErrorKind.truncated not in _kinds(searched) and ErrorKind.truncated not in _kinds(grepped)
        _bump_the_chunk_generation(monkeypatch)
        during: list[tuple[Ranking, Rows[GrepHit]]] = []

        async def observe() -> None:
            during.append((await storage.search(query="lantern"), await storage.grep(pattern="lantern")))

        with installed("rebuild:before-publish", observe):
            assert (await storage.rebuild()).success is True
        [(search_during, grep_during)] = during
        assert (_ranked(search_during), search_during.errors) == (_ranked(searched), searched.errors)
        assert (_paths(grep_during), grep_during.errors) == (_paths(grepped), grepped.errors)
        await storage.close()

    async def test_a_chunk_gone_before_its_text_read_answers_from_the_live_body(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a ranked chunk the text read did not return raising out of the call, redriving
        it, or dropping its entry; and a body read issued when no chunk is gone."""
        storage = await _indexed(tmp_path)
        with _recorded(storage) as undisturbed:
            settled = await storage.search(query="tokens")
        assert sum(1 for sql in undisturbed if _CHUNK_FETCH.search(sql)) == 1
        assert not [sql for sql in undisturbed if _CONTENT_READ.search(sql)]
        reads = _text_reads(monkeypatch, lose="first")
        with _recorded(storage) as disturbed:
            result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert _ranked(result) == _ranked(settled) and result.errors == settled.errors
        [removed] = reads
        assert await _chunk_owner(storage, removed) == "/notes.txt"
        assert (len(undisturbed), len(disturbed)) == (9, 10)
        assert sum(1 for sql in disturbed if _CONTENT_READ.search(sql)) == 1
        before, after = _regions(settled), _regions(result)
        [whole] = after.pop("/notes.txt")
        [chunk] = before.pop("/notes.txt")
        assert (whole.start, whole.end, whole.content, whole.score) == (1, 1, None, chunk.score)
        assert whole.preview == "A stream of **tokens**, **tokens**, **tokens**."
        assert after == before  # every other entry still answers from its chunk rows
        await storage.close()

    async def test_a_chunk_gone_with_its_body_redrives_once(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the redrive deleted, so an entry purged with its chunks reaches the assembly
        with chunk ids no row holds; or a redrive that leaves a record on a whole answer."""
        storage = await _indexed(tmp_path)
        with _recorded(storage) as undisturbed:
            settled = await storage.search(query="tokens")
        reads = _text_reads(monkeypatch, lose="first")
        asked = _body_reads(monkeypatch, lose="first")
        with _recorded(storage) as redriven:
            result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert _ranked(result) == _ranked(settled) and _regions(result) == _regions(settled)
        assert len(reads) == 2 and asked == [1, 0]
        assert (len(undisturbed), len(redriven)) == (9, 19)  # both attempts whole, and the one body read
        assert not {ErrorKind.conflict, ErrorKind.truncated} & set(_kinds(result))
        await storage.close()

    async def test_a_chunk_and_body_that_never_come_back_classify_conflict(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an exhausted redrive raising out of the call, classified as anything but the
        retryable conflict a pointer that never settles gets, or naming the row it lost."""
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)  # the classification is pinned, not the backoff
        reads = _text_reads(monkeypatch, lose="every")
        _body_reads(monkeypatch, lose="every")
        result = await storage.search(query="tokens")
        assert result.success is False and result.rows == ()
        [error] = result.errors
        assert (error.kind, error.retryable, error.path) == (ErrorKind.conflict, True, None)
        lost = "search kept losing to concurrent changes: an entry the answer carries is gone since it was ranked"
        assert error.message.endswith(lost)
        assert len(reads) == 4
        await storage.close()

    async def test_one_body_gone_among_several_redrives_the_call(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the redrive taken only when no live body came back at all, so one purged entry
        among several re-split ones reaches the assembly with chunk ids no row holds."""
        storage = await _indexed(tmp_path)
        settled = await storage.search(query="tokens")
        reads = _text_reads(monkeypatch)
        _bump_the_chunk_generation(monkeypatch)
        real = search_module._resplit_bodies
        asked: list[tuple[int, int]] = []

        async def losing_one(session, tables, profile, membership_budget, entry_ids, view):
            bodies = await real(session, tables, profile, membership_budget, entry_ids, view)
            if not asked:  # the first attempt: one of the re-split entries is purged as well
                del bodies[entry_ids[0]]
            asked.append((len(entry_ids), len(bodies)))
            return bodies

        monkeypatch.setattr(search_module, "_resplit_bodies", losing_one)
        during: list[Ranking] = []

        async def observe() -> None:
            during.append(await storage.search(query="tokens"))

        with installed("rebuild:before-publish", observe):
            assert (await storage.rebuild()).success is True
        [result] = during
        assert result.success is True, result.errors
        assert _ranked(result) == _ranked(settled)
        assert asked == [(4, 3), (4, 4)] and len(reads) == 2  # every hit re-split; one lost body ran the call again
        await storage.close()

    async def test_a_partial_callers_live_body_answer_keeps_its_view(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the live-body answer reaching past the caller's view, or changing what a
        partial caller is answered when one of its chunks is gone."""
        storage = await _partial_store()
        assert _paths(await storage.search(query="tokens"))[0] == "/h/c.txt"  # a whole caller's best hit
        undisturbed = await storage.search(query="tokens", authority=BOB)
        assert _paths(undisturbed) == ["/d/a.txt", "/d/b.txt"]
        reads = _text_reads(monkeypatch, lose="first")
        real = search_module._resplit_bodies
        views: list[Any] = []

        async def spying(session, tables, profile, membership_budget, entry_ids, view):
            views.append(view)
            return await real(session, tables, profile, membership_budget, entry_ids, view)

        monkeypatch.setattr(search_module, "_resplit_bodies", spying)
        result = await storage.search(query="tokens", authority=BOB)
        assert result.success is True, result.errors
        assert _ranked(result) == _ranked(undisturbed)
        assert not [path for path in _paths(result) if path.startswith("/h")]
        assert len(reads) == 1 and reads[0] is not None
        # The body read was handed bob's own view at the rung search reads at, never a wider one.
        [view] = views
        row = {"path": "/d/a.txt", "owner_id": None, "everyone_level": 0}
        assert view is not None and view.need == "read"
        assert view.holds(row, view.need) and not view.holds({**row, "path": "/h/c.txt"}, view.need)
        await storage.close()

    async def test_the_live_body_read_keeps_only_rows_the_view_holds(self) -> None:
        """Guards: the view test dropped from the live-body read, so it returns a body the call's
        resolution does not admit where the row sits."""
        storage = await _partial_store()
        host = storage._host
        by_path = {path: entry_id for path in PARTIAL for entry_id in await _entry_ids(storage, [path])}
        asked = [by_path["/d/a.txt"], by_path["/h/c.txt"]]
        resolution = Resolution.compile(
            {"bob": frozenset()}, [GrantRow("bob", "/d", "read")], owner_floor=True, pending=()
        )
        view = Visibility(resolution, "read", host.tables, SQLITE, 900, 2_099)
        # A second view that may name ``/h`` and not read it: the read judges at the view's rung, ``read``.
        naming = Resolution.compile(
            {"bob": frozenset()},
            [GrantRow("bob", "/d", "read"), GrantRow("bob", "/h", "list")],
            owner_floor=True,
            pending=(),
        )
        named = Visibility(naming, "read", host.tables, SQLITE, 900, 2_099)
        read, context = search_module._resplit_bodies, (host.tables, host.profile, host.membership_budget)
        async with host.session_factory() as session:
            held = await read(session, *context, asked, view)
            at_the_rung = await read(session, *context, asked, named)
            every = await read(session, *context, asked, None)
            nothing = await read(session, *context, [], view)
        assert held == at_the_rung == {by_path["/d/a.txt"]: "tokens once\n"}
        assert every == {by_path["/d/a.txt"]: "tokens once\n", by_path["/h/c.txt"]: "tokens tokens tokens\n"}
        assert nothing == {}
        await storage.close()

    async def test_the_live_body_read_pages_by_the_membership_budget(self) -> None:
        """Guards: the live-body read issued as one statement however many entries it is asked for."""
        storage = await _partial_store()
        host = storage._host
        asked = sorted(await _entry_ids(storage, list(PARTIAL)))
        async with host.session_factory() as session:
            with _recorded(storage) as paged:
                bodies = await search_module._resplit_bodies(session, host.tables, host.profile, 2, asked, None)
        assert sorted(bodies.values()) == sorted(PARTIAL.values())
        assert sum(1 for sql in paged if _CONTENT_READ.search(sql)) == 2  # three entries, two to a statement
        await storage.close()

    async def test_an_entry_with_one_chunk_gone_answers_whole(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an entry counted gone only when all its chunks are, so one that kept some reaches
        the assembly with a chunk id no row holds; or its whole match scored by a chunk other than its best."""
        sections = [f"## Section {i}\n\nlantern words in section {i}, plain prose sentence.\n\n" for i in range(120)]
        storage = await _indexed(tmp_path, {"/doc/big.md": "".join(sections), "/doc/small.md": "no lantern here\n"})
        [settled] = (await storage.search(query="lantern", limit=1)).rows
        chunks = settled.regions
        assert len(chunks) == search_module.TOP_CHUNKS and chunks[-1].score != chunks[0].score == settled.score
        reads = _text_reads(monkeypatch, lose="first")
        [row] = (await storage.search(query="lantern", limit=1)).rows
        assert (str(row.path), row.score) == ("/doc/big.md", settled.score)
        [whole] = row.regions
        assert (whole.start, whole.end, whole.content) == (1, "".join(sections).count("\n"), None)
        assert whole.score == row.score  # the best chunk's score, on the entry's scale
        assert len(reads) == 1 and reads[0] is not None
        await storage.close()

    async def test_a_destroy_committed_at_the_seam_is_hidden_by_the_read_snapshot(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the window before the text read left without its seam, or the seam awaited
        after the read, so no rival can be committed between the ranking and the read."""
        storage = await _indexed(tmp_path)
        settled = await storage.search(query="tokens")
        reads = _text_reads(monkeypatch)
        fired: list[tuple[int, bool]] = []

        async def rival() -> None:
            destroyed = await purge(storage, "/notes.txt")
            fired.append((len(reads), destroyed.success))

        with installed("search:before-chunk-texts", rival):
            raced = await storage.search(query="tokens")
        assert fired == [(0, True)]  # once, before the text read, and the purge committed
        # SQLite's read snapshot was taken at the call's first read: the purge is not seen by it.
        assert raced.success is True and len(reads) == 1
        assert (_ranked(raced), _regions(raced)) == (_ranked(settled), _regions(settled))
        assert "/notes.txt" not in _paths(await storage.search(query="tokens"))
        await storage.close()

    async def test_the_live_body_read_is_asked_for_the_answer_alone(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the gone entries drawn from every ranked entry and not from the answer's, so a
        search with more hits than its limit reads the whole body of each hit it does not answer."""
        storage = await _indexed(tmp_path)
        assert len((await storage.search(query="tokens")).rows) == 4  # four hits, and two are asked for
        asked = _body_reads(monkeypatch)
        with _recorded(storage) as undisturbed:
            answer = await storage.search(query="tokens", limit=2)
        assert len(answer.rows) == 2 and asked == [0]
        assert not [sql for sql in undisturbed if _CONTENT_READ.search(sql)]
        reads = _text_reads(monkeypatch, lose="first")
        with _recorded(storage) as disturbed:
            again = await storage.search(query="tokens", limit=2)
        assert _ranked(again) == _ranked(answer) and len(reads) == 1
        assert asked == [0, 1]  # the answered entry whose chunk is gone, never a hit beyond the limit
        assert sum(1 for sql in disturbed if _CONTENT_READ.search(sql)) == 1
        await storage.close()

    async def test_the_live_body_read_leaves_out_an_entry_that_holds_no_text(self, tmp_path: Any) -> None:
        """Guards: an empty body returned as a body, or a body that is not there (a bytes write
        leaves no text row) decoded, where each must be absent so the caller redrives."""
        storage = await _fresh(tmp_path)
        emptied = Entry(path=Path("/notes.txt"), content="")
        binary = Entry(path=Path("/docs/tokens.md"), data=b"\x89PNG\r\n\x00\xff\xfe")
        assert (await storage.write(entries=[emptied, binary])).success is True
        host = storage._host
        asked = sorted(await _entry_ids(storage, ["/notes.txt", "/docs/tokens.md", "/src/lexer.py"]))
        [kept] = await _entry_ids(storage, ["/src/lexer.py"])
        async with host.session_factory() as session:
            read = search_module._resplit_bodies
            bodies = await read(session, host.tables, host.profile, host.membership_budget, asked, None)
        assert bodies == {kept: CORPUS["/src/lexer.py"]}
        await storage.close()

    @pytest.mark.parametrize("emptied", ["empty", "bytes"])
    async def test_an_entry_emptied_of_text_before_its_body_read_redrives(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, emptied: str
    ) -> None:
        """Guards: an entry left with no text inside the call's window answered from that body,
        an empty preview under its old score, or raising, where the call must run again."""
        storage = await _indexed(tmp_path)
        _read_committed(monkeypatch)
        reads = _text_reads(monkeypatch)
        path = Path("/notes.txt")
        body = Entry(path=path, content="") if emptied == "empty" else Entry(path=path, data=b"\x89PNG\r\n\x00\xff\xfe")
        committed: list[bool] = []

        async def rival() -> None:
            if not committed:  # once: the second attempt meets the state this left
                written = await storage.write(entries=[body])
                committed.append(written.success and (await storage.rebuild()).success)

        with installed("search:before-chunk-texts", rival):
            raced = await storage.search(query="tokens")
        assert committed == [True]
        assert raced.success is True, raced.errors
        assert len(reads) == 2 and "/notes.txt" not in _paths(raced)
        settled = await storage.search(query="tokens")
        assert (_ranked(raced), _regions(raced)) == (_ranked(settled), _regions(settled))
        await storage.close()

    async def test_an_entry_moved_out_of_the_view_before_its_body_read_redrives(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the live-body read handed no view, so a partial caller is answered the new body
        of an entry that left its view after it was ranked."""
        storage = await _partial_store(tmp_path)
        assert set(_paths(await storage.search(query="tokens", authority=BOB))) == {"/d/a.txt", "/d/b.txt"}
        _read_committed(monkeypatch)
        reads = _text_reads(monkeypatch)
        committed: list[bool] = []

        async def rival() -> None:
            if not committed:
                pair = ResolvedPair(src=Path("/d/a.txt"), dest=Path("/h/a.txt"))
                moved = await storage.move(operations=[pair], authority=SYSTEM)
                rewritten = [Entry(path=Path("/h/a.txt"), content="tokens moved\n")]
                written = await storage.write(entries=rewritten, authority=SYSTEM)
                committed.append(moved.success and written.success and (await storage.rebuild()).success)

        with installed("search:before-chunk-texts", rival):
            raced = await storage.search(query="tokens", authority=BOB)
        assert committed == [True]
        assert raced.success is True, raced.errors
        assert _paths(raced) == ["/d/b.txt"] and len(reads) == 2  # the moved entry ran the call again and left
        assert not [region for o in raced.rows for region in o.regions if "moved" in (region.preview or "")]
        await storage.close()


async def _refreshed(storage: DatabaseStorage, files: dict[str, str]) -> None:
    entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.refresh()).success is True


async def _live_docs(storage: DatabaseStorage) -> list[Any]:
    """Every ``vfs_lex_docs`` row of the live set, with its entry's path."""
    tables = storage._host.tables
    docs, entry = tables.lex_docs, tables.entry
    async with storage._host.session_factory() as session:
        pointer = (await session.execute(select(tables.index_state.c.current_gram_epoch))).scalar_one()
        live = await indexing_module.live_set(session, tables, pointer)
        stmt = select(docs.c.epoch, docs.c.chunk_id, docs.c.lex_ordinal, docs.c.dl, entry.c.path).join(
            entry, entry.c.entry_id == docs.c.entry_id
        )
        return [row for row in (await session.execute(stmt)).all() if row.epoch in live]


async def _live_blocks(storage: DatabaseStorage) -> list[Any]:
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        pointer = (await session.execute(select(tables.index_state.c.current_gram_epoch))).scalar_one()
        live = await indexing_module.live_set(session, tables, pointer)
        rows = (await session.execute(select(tables.lex_postings))).all()
    return [row for row in rows if row.epoch in live]


async def _live_partial_store(tmp_path: Any, *, hidden: bool) -> DatabaseStorage:
    """bob reads ``/d``; a base and two deltas, the second store with hidden ``/h`` files in the base and a delta."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    storage = await _partial_store(tmp_path)
    if hidden:
        await _refreshed(storage, {"/h/base.txt": "tokens kestrel tokens tokens\n"})
        assert (await storage.rebuild()).success is True
    hidden_delta = {"/h/y.txt": "kestrel kestrel"} if hidden else {}
    await _refreshed(storage, {"/d/x.txt": "kestrel tokens words\n", **hidden_delta})
    await _refreshed(storage, {"/d/z.txt": "kestrel only here\n"})
    return storage


async def _raw_scores(
    storage: DatabaseStorage,
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    callers: dict[str, Authority],
    limit: int = 50,
) -> tuple[dict[str, dict[str, float]], dict[str, Ranking]]:
    """Each caller's lexical hits by path with the raw score the leg gave them before fusion, and its answer."""
    raw: dict[str, dict[str, float]] = {}
    real = search_module._entries_for_chunks
    current = ""

    async def recorded_scores(*args: Any, **kwargs: Any) -> Any:
        hits, rows, completed = await real(*args, **kwargs)
        raw[current] = {str(rows[entry_id]["path"]): hit.score for entry_id, hit in hits.items()}
        return hits, rows, completed

    answers: dict[str, Ranking] = {}
    with monkeypatch.context() as patched:
        patched.setattr(search_module, "_entries_for_chunks", recorded_scores)
        for current, authority in callers.items():
            answers[current] = await storage.search(query=query, limit=50, authority=authority)
            assert answers[current].success is True, answers[current].errors
    return raw, answers


class TestLiveSet:
    async def test_a_re_split_entry_ranks_from_its_new_chunks(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        old = {row.chunk_id for row in await _live_docs(storage) if row.path == "/notes.txt"}
        await _refreshed(storage, {"/notes.txt": "A river of tokens, tokens and more tokens.\n"})
        result = await storage.search(query="tokens")
        assert result.success is True, result.errors
        assert _paths(result)[0] == "/notes.txt"
        live = await _live_docs(storage)
        assert not {row.chunk_id for row in live} & old
        assert {row.epoch for row in live if row.path == "/notes.txt"} == {max(row.epoch for row in live)}
        await storage.close()

    async def test_a_moved_generation_redrives_search_once(self, tmp_path: Any, monkeypatch) -> None:
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="tokens late\n")])).success
        real, pointers = search_module.current_generation, []
        index_state = storage._host.tables.index_state

        async def one_ahead(session, tables):
            pointers.append((await session.execute(select(index_state.c.current_gram_epoch))).scalar_one())
            generation = await real(session, tables)
            return generation + 1 if len(pointers) == 1 else generation

        monkeypatch.setattr(search_module, "current_generation", one_ahead)
        attempts: list[int] = []

        async def counted() -> None:
            attempts.append(len(attempts))

        with installed("search:after-pointer-read", counted):
            result = await storage.search(query="tokens")
        assert "/fresh.txt" in _paths(result)
        assert (len(attempts), pointers) == (2, [1, 1])
        await storage.close()

    async def test_a_generation_moved_at_the_empty_overlay_recheck_redrives_search(
        self, tmp_path: Any, monkeypatch
    ) -> None:
        # A quiet store skips the scan tier on its second combined read: a publish there redrives the call once.
        storage = await _indexed(tmp_path)
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        real, calls = search_module.pointer_with_overlay, []

        async def moved_at_recheck(session, tables):
            calls.append(len(calls))
            snapshot = await real(session, tables)
            return snapshot._replace(generation=snapshot.generation + 1) if len(calls) == 2 else snapshot

        monkeypatch.setattr(search_module, "pointer_with_overlay", moved_at_recheck)
        result = await storage.search(query="tokens")
        assert result.success is True and _paths(result)[0] == "/notes.txt", result.errors
        assert len(calls) == 4  # two combined reads an attempt: exactly one redrive
        await storage.close()

    async def test_the_view_and_scope_paths_read_the_live_set(self, tmp_path: Any) -> None:
        storage = await _partial_store(tmp_path)
        await _refreshed(storage, {"/d/fresh.txt": "kestrel tokens\n"})
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            assert (await conn.execute(select(entry.c.encoded).where(entry.c.path == "/d/fresh.txt"))).scalar_one()
        viewed = await storage.search(query="kestrel", authority=BOB)
        scoped = await storage.search(query="kestrel", globs=("/d/**",))
        for result in (viewed, scoped):
            assert result.success is True and _paths(result) == ["/d/fresh.txt"], result.errors
            assert result.legs is not None and result.legs["lexical"]["hits"] == 1
        await storage.close()

    async def test_the_export_reports_the_live_set(self, tmp_path: Any) -> None:
        storage = await _indexed(tmp_path)
        await _refreshed(storage, {"/q1.txt": "quokka one\n", "/q2.txt": "quokka two\n"})
        await _refreshed(storage, {"/q3.txt": "quokka three\n"})
        stats = storage._host.tables.lex_stats
        async with storage._host.engine.connect() as conn:
            corpus = {row.epoch: row for row in await conn.execute(select(stats))}
        result = await storage.search(query="quokka")
        export = result.lexical_stats
        assert export is not None
        assert export["terms"]["quokka"]["df"] == 3
        assert export["n_docs"] == sum(row.n_docs for row in corpus.values())
        assert export["avg_dl"] == corpus[min(corpus)].avg_dl
        await storage.close()

    async def test_a_kept_chunk_id_is_posted_once(self, tmp_path: Any) -> None:
        files = {"/a.txt": "apricot body\n", "/b.txt": "bilberry body\n", "/c.txt": "cloudberry body\n"}
        storage = await _indexed(tmp_path, files)
        words = ("apricot", "bilberry", "cloudberry")
        scores = {word: (await storage.search(query=word)).rows[0].score for word in words}
        tables = storage._host.tables
        lex = (tables.posting_list, tables.lex_docs, tables.lex_postings, tables.lex_df)
        async with storage._host.engine.connect() as conn:
            counts = {t.name: (await conn.execute(select(func.count()).select_from(t))).scalar_one() for t in lex}
        await _refreshed(storage, {"/a.txt": "apricot body\n"})
        assert (await storage.delete(path=Path("/b.txt"))).success is True
        assert (await storage.restore(path=Path("/b.txt"))).success is True
        assert (await storage.delete(path=Path("/c.txt"))).success is True
        assert (await storage.restore(path=Path("/c.txt"))).success is True
        await _refreshed(storage, {"/c.txt": "cloudberry body\n"})
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            assert all((await conn.execute(select(entry.c.encoded).where(entry.c.path.in_(files)))).scalars())
            after = {t.name: (await conn.execute(select(func.count()).select_from(t))).scalar_one() for t in lex}
        assert after == counts
        segments: dict[int, set[int]] = {}
        for row in await _live_blocks(storage):
            for chunk_id in decode_postings(bytes(row.doc_ids)):
                segments.setdefault(chunk_id, set()).add(row.epoch)
        assert segments and all(len(epochs) == 1 for epochs in segments.values())
        for word, score in scores.items():
            assert (await storage.search(query=word)).rows[0].score == score
        await storage.close()

    @pytest.mark.parametrize("budget", [None, 2], ids=["whole", "one-epoch-a-statement"])
    async def test_a_partial_callers_reach_holds_its_live_set_and_scores_as_the_system_does(
        self, tmp_path: Any, monkeypatch, budget: int | None
    ) -> None:
        storage = await _live_partial_store(tmp_path, hidden=True)
        if budget is not None:  # every live-set read then merges one statement per segment
            monkeypatch.setattr(EngineHost, "membership_budget", property(lambda self: budget))
        reaches: list[Any] = []
        real_reach = search_module.visible_reach

        async def captured(*args: Any) -> Any:
            reaches.append(await real_reach(*args))
            return reaches[-1]

        monkeypatch.setattr(search_module, "visible_reach", captured)
        raw, answers = await _raw_scores(storage, monkeypatch, "kestrel tokens", {"system": SYSTEM, "bob": BOB})
        [reach] = reaches
        docs = await _live_docs(storage)
        base_epoch = min(row.epoch for row in docs)
        visible = [row for row in docs if row.path.startswith("/d/")]
        expanded = [number for lo, hi in reach.base for number in range(lo, hi + 1)]
        assert expanded == sorted(int(row.lex_ordinal) for row in visible if row.epoch == base_epoch)
        assert reach.ordinals == len(expanded)
        delta_ids = [number for lo, hi in reach.deltas for number in range(lo, hi + 1)]
        assert delta_ids == sorted(int(row.chunk_id) for row in visible if row.epoch != base_epoch)
        seen = {str(row.path) for row in visible}
        assert raw["bob"] and set(raw["bob"]) == seen & set(raw["system"])
        assert raw["bob"] == {path: score for path, score in raw["system"].items() if path in seen}
        assert _paths(answers["bob"]) == [path for path in _paths(answers["system"]) if path in seen]
        await storage.close()

    async def test_many_segments_issue_bounded_statements(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: a statistics probe whose binds grow with the live set, so a long live set leaves few terms a probe.

        The live set is one bound value beside its two ends, so twenty terms at a budget of sixteen are two probes.
        """
        storage = InMemoryStorage()
        base = [Entry(path=Path("/s/base.txt"), content="kestrel base\n")]
        assert (await storage.write(entries=base, parents=True)).success
        assert (await storage.rebuild()).success is True
        for n in range(39):
            await _refreshed(storage, {f"/s/d{n:02}.txt": f"kestrel delta {n} words\n"})
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            pointer = await indexing_module.current_epoch(session, tables)
            assert len(await indexing_module.live_set(session, tables, pointer)) == 40
        monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 16))
        query = " ".join(["kestrel", *(f"term{n:02}" for n in range(19))])
        with _recorded(storage) as statements:
            found = await storage.search(query=query)
        assert found.success is True and found.rows, found.errors
        probes = [sql for sql in statements if "FROM vfs_lex_df" in sql and "vfs_lex_df.term IN" in sql]
        assert len(probes) == 2, len(probes)
        await storage.close()

    async def test_a_zero_mean_length_never_fails_a_search(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the scorer's zero-mean guard deleted, so a delta on a base with no text divides by its mean.

        The refusal that keeps a refresh off such a base is patched away, so the pass publishes the delta.
        """

        async def no_refusal(*_args: Any, **_kwargs: Any) -> None:
            return None

        storage = InMemoryStorage()
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/d"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        monkeypatch.setattr(maintenance_module, "refresh_refusal", no_refusal)
        await _refreshed(storage, {"/d/a.txt": "kestrel tokens here\n", "/h/b.txt": "kestrel hidden\n"})
        assert (await storage.write(entries=[Entry(path=Path("/d/fresh.txt"), content="kestrel fresh\n")])).success
        everyone, bob = ["/d/a.txt", "/d/fresh.txt", "/h/b.txt"], ["/d/a.txt", "/d/fresh.txt"]
        for authority, paths in ((SYSTEM, everyone), (BOB, bob)):
            found = await storage.search(query="kestrel tokens", authority=authority)
            assert found.success is True and sorted(_paths(found)) == paths, found.errors
            assert all(math.isfinite(o.score) for o in found.rows)
        await storage.close()

    async def test_a_hidden_document_moves_a_partial_callers_numbers_as_it_moves_the_system_callers(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every caller is scored under the whole live set: hidden rows count for bob exactly as for the system."""
        alone = await _live_partial_store(tmp_path / "alone", hidden=False)
        beside = await _live_partial_store(tmp_path / "beside", hidden=True)
        bob_scores = []
        for store in (alone, beside):
            raw, _answers = await _raw_scores(store, monkeypatch, "kestrel tokens", {"system": SYSTEM, "bob": BOB})
            assert raw["bob"] and raw["bob"] == {p: score for p, score in raw["system"].items() if p.startswith("/d/")}
            bob_scores.append(raw["bob"])
            await store.close()
        assert bob_scores[0].keys() == bob_scores[1].keys() and bob_scores[0] != bob_scores[1]


# A body no renderer claims: the row stays pending until a pass settles it as unsupported.
PENDING_BODY = b"\x00\x01\x02 opaque payload "
PENDING_REASON = "pending_rendering"


def _pending_records(result: Ranking) -> list[Any]:
    return [error for error in result.errors if (error.data or {}).get("reason") == PENDING_REASON]


async def _write_pending(storage: DatabaseStorage, paths: Sequence[str]) -> None:
    entries = [Entry(path=Path(path), data=PENDING_BODY + path.encode()) for path in paths]
    assert (await storage.write(entries=entries, parents=True)).success is True


class TestUnrendered:
    async def test_pending_binaries_in_scope_add_one_record_with_their_count(self, tmp_path: Any) -> None:
        """Guards: the pending records left out of the result's error list."""
        storage = await _indexed(tmp_path)
        before = await storage.search(query="tokens")
        await _write_pending(storage, ["/bin/a.bin", "/bin/b.bin"])
        result = await storage.search(query="tokens")
        assert result.success is True
        assert _ranked(result) == _ranked(before)
        [record] = _pending_records(result)
        assert (record.kind, record.severity, record.retryable, record.path) == (
            ErrorKind.unavailable,
            Severity.warning,
            True,
            None,
        )
        assert record.data == {"reason": PENDING_REASON, "unrendered": 2, "exact": True}
        assert record.message.endswith("run refresh")
        await storage.close()

    async def test_the_count_adds_no_statement(self, tmp_path: Any) -> None:
        """Guards: a statement added to count the pending rows (``count_unrendered`` called by the search),
        on the path that holds pending rows or on the one that holds none."""
        counts: dict[str, tuple[int, int]] = {}
        reported: dict[str, int] = {}
        for name, dirty in (
            ("clean", []),
            ("text", ["/dirty.txt"]),
            ("one", ["/bin/a.bin"]),
            ("many", [f"/bin/{n:02}.bin" for n in range(40)]),
        ):
            (tmp_path / name).mkdir()
            storage = await _indexed(tmp_path / name)
            for path in dirty:
                if path.endswith(".txt"):
                    assert (await storage.write(entries=[Entry(path=Path(path), content="other words\n")])).success
                else:
                    await _write_pending(storage, [path])
            await storage.search(query="tokens")
            with _recorded(storage) as statements:
                result = await storage.search(query="tokens")
            counts[name] = (len(statements), _overlay_legs(statements)[2])
            reported[name] = len(_pending_records(result))
            await storage.close()
        # Today's counts: nothing awaiting the index skips the scan tier; a dirty row runs one nominee fetch.
        assert counts == {"clean": (9, 0), "text": (12, 1), "one": (12, 1), "many": (12, 1)}, counts
        assert reported == {"clean": 0, "text": 0, "one": 1, "many": 1}, reported

    async def test_the_count_follows_the_scope_and_its_exclusions(self, tmp_path: Any) -> None:
        """Guards: the nominee rows counted in place of the admitted rows the gates passed."""
        storage = await _indexed(tmp_path)
        await _write_pending(storage, ["/docs/a.bin", "/src/b.bin", "/src/c.bin"])
        scoped = await storage.search(query="tokens", globs=("/docs/**",))
        assert [r.data["unrendered"] for r in _pending_records(scoped)] == [1]
        excluded = await storage.search(query="tokens", globs_not=("/docs/**",))
        assert [r.data["unrendered"] for r in _pending_records(excluded)] == [2]
        assert _pending_records(await storage.search(query="tokens", ext=("py",))) == []
        await storage.close()

    async def test_a_projected_search_counts_and_keeps_its_mask(self, tmp_path: Any) -> None:
        """Guards: ``render_status`` left off the nominee fetch under a projection, or leaked into the mask."""
        storage = await _indexed(tmp_path)
        await _write_pending(storage, ["/bin/a.bin", "/bin/b.bin"])
        result = await storage.search(query="tokens", columns=frozenset({"path"}))
        assert [r.data["unrendered"] for r in _pending_records(result)] == [2]
        assert result.rows
        assert all("render_status" not in o.populated for o in result.rows)
        await storage.close()

    async def test_settled_binaries_and_text_stores_carry_no_record(self, tmp_path: Any) -> None:
        """Guards: the predicate widened to every bytes row, so a settled binary is counted."""
        storage = await _indexed(tmp_path)
        assert (await storage.write(entries=[Entry(path=Path("/dirty.txt"), content="tokens\n")])).success
        assert _pending_records(await storage.search(query="tokens")) == []
        await _write_pending(storage, ["/bin/a.bin", "/bin/b.bin"])
        assert (await storage.refresh()).success is True
        for path in ("/bin/a.bin", "/bin/b.bin"):
            stat = await storage.stat(path=Path(path))
            assert stat.rows[0].render_status != "pending"
        assert (await storage.write(entries=[Entry(path=Path("/dirty2.txt"), content="tokens\n")])).success
        assert _pending_records(await storage.search(query="tokens")) == []
        await storage.close()

    async def test_a_cut_scan_reports_a_floor(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: ``exact`` fixed at true, or the overflow term dropped from it."""
        storage = await _indexed(tmp_path)
        await _write_pending(storage, ["/bin/a.bin", "/bin/b.bin", "/bin/c.bin"])
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 2)
        result = await storage.search(query="tokens")
        [record] = _pending_records(result)
        assert record.data == {"reason": PENDING_REASON, "unrendered": 2, "exact": False}
        assert any("overlay budget" in e.message for e in result.errors if e.kind == ErrorKind.truncated), result.errors
        await storage.close()

    async def test_an_unfinished_gate_judgement_reports_a_floor(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the judgement's completion term dropped from ``exact``."""
        storage = await _indexed(tmp_path)
        await _write_pending(storage, ["/bin/a.bin"])
        _SetSpy(monkeypatch, unfinished=True)
        result = await storage.search(query="tokens", globs=("/bin/**",))
        assert [r.data["exact"] for r in _pending_records(result)] == [False]
        await storage.close()

    async def test_a_scan_that_ends_past_the_wall_reports_a_floor(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the wall term dropped from ``exact``: a fetch past the wall may have stopped between statements."""
        storage = await _indexed(tmp_path, search_wall_seconds=WALL_TIME_BUDGET)
        await _write_pending(storage, ["/bin/a.bin"])
        now = {"seconds": 0.0}
        real = search_module.entries_for_scan

        async def passing_the_wall(*args: Any, **kwargs: Any) -> Any:
            fetched = await real(*args, **kwargs)
            now["seconds"] = 1e6
            return fetched

        monkeypatch.setattr(deadline_module, "monotonic", lambda: now["seconds"])
        monkeypatch.setattr(search_module, "entries_for_scan", passing_the_wall)
        result = await storage.search(query="tokens")
        assert [r.data["exact"] for r in _pending_records(result)] == [False]
        await storage.close()

    async def test_a_search_that_skips_the_scan_tier_reports_no_count(self, tmp_path: Any) -> None:
        """Guards: the record built before the scan tier's guard, from rows it never fetched."""
        storage = await _indexed(tmp_path, search_wall_seconds=1e-9)
        await _write_pending(storage, ["/bin/a.bin"])
        result = await storage.search(query="tokens")
        assert _walls(result)
        assert _pending_records(result) == []
        await storage.close()


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_partial_callers_candidate_list_travels_in_slices_of_the_budget(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: every candidate chunk sent in one array, a statement that grows with the terms' document frequency."""
    budget = 8
    async with _engine_leg(env_var) as storage:
        files = [Entry(path=Path(f"/pub/f{n:02d}.md"), content=f"lantern {n}\n") for n in range(30)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: budget))
        lists: list[int] = []

        def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            values = parameters.values() if isinstance(parameters, dict) else parameters
            lists.extend(len(found) for value in values if (found := _unpacked(value)) is not None)

        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", record)
        try:
            result = await storage.search(query="lantern", limit=30, authority=BOB)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        assert result.success is True and len(result.rows) == 30, result.errors
        assert lists and max(lists) <= budget, lists


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_partial_caller_is_scored_under_the_whole_corpus_statistics(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a partial caller's scores counted over the rows it may see, so a hidden row moves them.

    bob reads two granted folders, one granted file, a public folder with a posture hole of ``none`` inside it and
    a file he owns outside his grants; hidden files hold the same words. After a partial pass, every row bob is
    returned carries the raw score the system caller's search gives the same row, and bob's rows are the system's
    answer kept to the rows bob may read, in the same order: one corpus's statistics for every caller.
    """
    bob = Authority.of(Principal("bob"))
    async with _engine_leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/o"), principal="bob", level="read_write", authority=SYSTEM)).success
        own = Entry(path=Path("/o/own.md"), content="kestrel owned tern words\n")
        assert (await storage.write(entries=[own], parents=True, authority=bob)).success is True
        assert (await storage.revoke(path=Path("/o"), principal="bob", authority=SYSTEM)).success is True
        files = {
            **{f"/a/f{n}.md": "kestrel tern " * (n + 1) + "shared\n" for n in range(4)},
            **{f"/b/f{n}.md": f"kestrel {'tern ' * n}other words {n}\n" for n in range(3)},
            **{f"/c/f{n}.md": "kestrel lone\n" for n in range(2)},
            **{f"/pub/p{n}.md": f"tern public {'kestrel ' * n}\n" for n in range(3)},
            **{f"/pub/hole/s{n}.md": "kestrel tern tern secret\n" for n in range(3)},
            **{f"/h/h{n}.md": "kestrel kestrel tern hidden\n" for n in range(6)},
        }
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        for target in ("/a", "/c", "/b/f1.md"):
            assert (await storage.grant(path=Path(target), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/pub/hole"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        await _refreshed(
            storage, {"/a/f0.md": "kestrel tern rewritten\n", "/h/h0.md": "tern tern hidden again\n", "/c/n.md": "tern"}
        )
        raw, answers = await _raw_scores(storage, monkeypatch, "kestrel tern", {"system": SYSTEM, "bob": bob})
        visible = {"/o/own.md", *(p for p in files if p.startswith(("/a/", "/c/", "/pub/p"))), "/b/f1.md", "/c/n.md"}
        assert set(raw["system"]) >= visible and set(raw["bob"]) == visible
        assert {path: raw["system"][path] for path in visible} == raw["bob"]
        assert _paths(answers["bob"]) == [path for path in _paths(answers["system"]) if path in visible]


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("hybrid", [False, True], ids=["lexical", "hybrid"])
async def test_a_partial_search_builds_the_clause_fan_only_where_a_leg_reads_it(
    env_var: str | None, hybrid: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the visibility clauses built on every partial search and thrown away where the visible set serves
    the read, or built again by a second leg; built once at most, and only by the vector leg of an unfenced engine."""
    embedder = HashEmbeddingProvider(16) if hybrid else None
    async with _engine_leg(env_var, embedder=embedder) as storage:
        files = [Entry(path=Path(f"/f{n}/doc.md"), content=f"lantern {n}\n") for n in range(4)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in ("/f0", "/f2"):
            assert (await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        real = rights_module.visibility_clauses
        builds: list[int] = []

        def counting(*args: Any, **kwargs: Any) -> Any:
            builds.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(rights_module, "visibility_clauses", counting)
        result = await storage.search(query="lantern", authority=BOB)
        assert result.success is True, result.errors
        assert sorted(_paths(result)) == ["/f0/doc.md", "/f2/doc.md"]
        read_by_a_leg = hybrid and storage._host.profile.range_fence is None
        assert len(builds) == (1 if read_by_a_leg else 0)


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_partial_search_whose_words_no_file_holds_reads_no_reach(env_var: str | None) -> None:
    """Guards: the reach read on every partial search, where no query term is in the index and no leg ranks by it.

    bob reads two of four folders. A hybrid search whose words no file holds sends none of the statements that
    find his numbers, which a search whose words a file holds sends, and answers his two files from the vector leg.
    """
    async with _engine_leg(env_var, embedder=HashEmbeddingProvider(16)) as storage:
        files = [Entry(path=Path(f"/f{n}/doc.md"), content=f"lantern {n}\n") for n in range(4)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in ("/f0", "/f2"):
            assert (await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        reached: dict[str, int] = {}
        for query in ("lantern", "quokka zephyr"):
            with _recorded(storage) as statements:
                result = await storage.search(query=query, authority=BOB)
            assert result.success is True and sorted(_paths(result)) == ["/f0/doc.md", "/f2/doc.md"], result.errors
            reached[query] = sum(1 for sql in statements if "vfs_lex_entry_ranges" in sql)
    assert reached["quokka zephyr"] == 0 < reached["lantern"], reached


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_storage_sends_its_statistics_to_the_system_caller_alone(env_var: str | None) -> None:
    """Guards: the statistics export sent to every caller, so a df counts documents the caller cannot read.

    A named caller who reads one folder, an anonymous caller of a public folder and a named caller who reads
    every row are each sent no ``lexical_stats`` by the storage; the system caller is sent the whole index's.
    """
    async with _engine_leg(env_var) as storage:
        files = {"/a/f.md": "kestrel tern\n", "/pub/p.md": "kestrel\n", "/h/s.md": "kestrel quarantine\n"}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/a"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/"), principal="carol", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        carol, anonymous = Authority.of(Principal("carol")), Authority.anonymous()
        callers = (
            (BOB, (), ["/a/f.md", "/pub/p.md"]),
            (anonymous, ("/pub/**",), ["/pub/p.md"]),
            (carol, (), sorted(files)),
        )
        for who, globs, paths in callers:
            found = await storage.search(query="kestrel quarantine", globs=globs, authority=who)
            assert found.success is True and sorted(_paths(found)) == paths, found.errors
            assert found.lexical_stats is None, who
        whole = await storage.search(query="kestrel quarantine", authority=SYSTEM)
        assert whole.lexical_stats is not None and whole.lexical_stats["n_docs"] == 3
        assert whole.lexical_stats["terms"]["quarantine"]["df"] == 1


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_an_answer_names_to_a_partial_caller_only_the_terms_a_row_it_was_sent_holds(env_var: str | None) -> None:
    """Guards: the lexical leg's list of query terms naming one that only a file the caller cannot read holds.

    bob reads ``/pub``, and anonymous reads ``/open``; only a hidden file holds ``zanzibar``, and no file holds
    ``qwertyuiop``. Each is answered the same terms for both queries, and a term of a row it was sent is named;
    the system caller is named every term the index holds.
    """
    async with _engine_leg(env_var) as storage:
        files = {"/pub/a.txt": "common words\n", "/open/o.txt": "common words\n", "/secret/s.txt": "zanzibar\n"}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/open"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True

        async def terms(query: str, who: Authority, globs: tuple[str, ...] = ()) -> list[str]:
            found = await storage.search(query=query, globs=globs, authority=who)
            assert found.success is True and found.legs is not None, found.errors
            return list(found.legs["lexical"]["terms"])

        for who, globs in ((BOB, ()), (Authority.anonymous(), ("/open/**",))):
            assert await terms("common zanzibar", who, globs) == ["common"]
            assert await terms("common qwertyuiop", who, globs) == ["common"]
            assert await terms("common words", who, globs) == ["common", "words"]
        assert await terms("common zanzibar", SYSTEM) == ["common", "zanzibar"]


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_partial_callers_search_after_a_partial_pass_counts_no_doc_rows(env_var: str | None) -> None:
    """Guards: a partial caller's search counting the doc rows of the epochs it may see, which after a partial pass
    read every doc row of a delta for each visible row, its cost following the caller's grants and the day's writes.
    Under whole-corpus statistics no aggregate over the doc rows is issued, before a partial pass or after one."""
    async with _engine_leg(env_var) as storage:
        files = [Entry(path=Path(f"/d{n % 10}/f{n}.md"), content=f"lantern {n}\n") for n in range(200)]
        files += [Entry(path=Path(f"/pub/p{n}.md"), content="lantern\n") for n in range(3)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        for changed in (0, 40):
            await _refreshed(storage, {f"/d{n % 10}/f{n}.md": f"lantern again {n}\n" for n in range(changed)})
            with _recorded(storage) as statements:
                result = await storage.search(query="lantern", authority=BOB)
            assert result.success is True and len(result.rows) == 3, result.errors
            aggregates = [sql for sql in statements if "count(*)" in sql and "vfs_lex_docs" in sql]
            assert aggregates == [], (changed, aggregates)


def _unpacked(value: Any) -> list[Any] | None:
    """*value* as the list it binds, a list or a JSON array; ``None`` for a scalar."""
    if isinstance(value, list | tuple):
        return list(value)
    if isinstance(value, str) and value.startswith("["):
        try:
            decoded = json.loads(value)
        except ValueError:
            return None
        return decoded if isinstance(decoded, list) else None
    return None


@asynccontextmanager
async def _engine_leg(env_var: str | None, **options: Any) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on SQLite in memory, or on the server *env_var* names, built with *options*."""
    if env_var is not None:
        async with server_storage(env_var, **options) as storage:
            yield storage
        return
    storage = InMemoryStorage(**options)
    try:
        yield storage
    finally:
        await storage.close()


async def test_chunk_id_membership_and_an_anonymous_callers_delta_chunks_at_a_tight_budget(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_chunk_id_membership renders per-dialect binds, and a delta epoch's visible chunks resolve at a budget of 2."""
    tables = build_vfs_tables()
    pg_sql = str(
        select(tables.lex_docs.c.chunk_id)
        .where(lexical_module._chunk_id_membership(tables.lex_docs.c.chunk_id, [1, 2, 3], POSTGRESQL))
        .compile(dialect=postgresql.dialect())
    )
    assert "= ANY" in pg_sql
    sq_sql = str(
        select(tables.lex_docs.c.chunk_id)
        .where(lexical_module._chunk_id_membership(tables.lex_docs.c.chunk_id, [1, 2, 3], SQLITE))
        .compile(dialect=sqlite.dialect())
    )
    assert "json_each" in sq_sql

    anon = Authority.anonymous()
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries = [
            Entry(path=Path("/pub/a.txt"), content="lantern public"),
            Entry(path=Path("/priv/b.txt"), content="lantern secret"),
        ]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/priv"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        await _refreshed(storage, {"/pub/d.txt": "lantern delta", "/priv/d.txt": "lantern hidden delta"})
        monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 2))
        result = await storage.search(query="lantern", authority=anon)
        assert result.success is True, result.errors
        assert sorted(_paths(result)) == ["/pub/a.txt", "/pub/d.txt"]
    finally:
        await storage.close()


class TestPathOrderedOrdinals:
    """Path-ordered ordinals: O(spans) visibility, hole isolation, drift reconciliation, and GENERIC parity."""

    async def test_a_hole_and_a_sealed_folder_inside_a_visible_tree_return_no_hit(self, tmp_path: Any) -> None:
        """A posture-narrowing (none) hole and a sealed /tmp folder inside a visible tree return no hit of theirs."""
        base_files = {
            "/shared/a_before.txt": "kestrel aurora alpha\n",
            "/shared/z_after.txt": "kestrel aurora omega\n",
            "/solo.txt": "kestrel solo point grant\n",
            "/other/hidden.txt": "kestrel secret hidden\n",
        }
        hole_files = {
            "/shared/m_hole/secret1.txt": "kestrel aurora secret1\n",
            "/shared/m_hole/secret2.txt": "kestrel secret2 extra words here\n",
            "/tmp/alice/s1/note.txt": "kestrel aurora sealed tmp\n",
        }
        results: list[Any] = []
        for name, extra in (("clean", {}), ("with_holes", hole_files)):
            (tmp_path / name).mkdir()
            storage = DatabaseStorage(url=_url(tmp_path / name))
            try:
                files = {**base_files, **extra}
                entries = [Entry(path=Path(p), content=c) for p, c in files.items()]
                assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
                assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
                assert (
                    await storage.set_posture(path=Path("/shared/m_hole"), posture="none", authority=SYSTEM)
                ).success is True
                assert (
                    await storage.grant(path=Path("/shared"), principal="bob", level="read", authority=SYSTEM)
                ).success is True
                assert (
                    await storage.grant(path=Path("/solo.txt"), principal="bob", level="read", authority=SYSTEM)
                ).success is True
                # Carve an explicit none hole inside /shared via a subordinate posture (bob has no grant inside it
                # once a separate principal/posture narrows; here we test everyone posture on /shared + none on m_hole).
                assert (await storage.set_posture(path=Path("/shared"), posture="read", authority=SYSTEM)).success
                assert (await storage.revoke(path=Path("/shared"), principal="bob", authority=SYSTEM)).success
                assert (await storage.rebuild()).success is True
                res = await storage.search(query="kestrel aurora", authority=BOB)
                assert res.success is True, res.errors
                results.append(res)
            finally:
                await storage.close()
        clean_res, hole_res = results
        assert sorted(_paths(clean_res)) == ["/shared/a_before.txt", "/shared/z_after.txt", "/solo.txt"]
        assert sorted(_paths(hole_res)) == sorted(_paths(clean_res))

    async def test_a_partial_callers_reach_stays_two_statements_as_its_folder_quadruples(self, tmp_path: Any) -> None:
        """The reach is two statements, spans then owner floor, and no ``vfs_lex_docs`` read as a folder grows 4x."""
        counts: dict[int, tuple[int, int]] = {}
        for size in (20, 80):
            (tmp_path / f"s{size}").mkdir()
            storage = DatabaseStorage(url=_url(tmp_path / f"s{size}"))
            try:
                entries = [
                    *(Entry(path=Path(f"/team/f{i:03}.txt"), content=f"quartz doc {i}\n") for i in range(size)),
                    *(Entry(path=Path(f"/hidden/h{i:03}.txt"), content=f"quartz secret {i}\n") for i in range(20)),
                ]
                assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
                assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
                assert (
                    await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)
                ).success is True
                assert (await storage.rebuild()).success is True
                with _recorded(storage) as stmts:
                    res = await storage.search(query="quartz", limit=5, authority=BOB)
                assert res.success is True and len(res.rows) == 5
                lex_docs_scans = [
                    s for s in stmts if "vfs_lex_docs" in s and "lex_ordinal IN" not in s and "json_each" not in s
                ]
                range_seeks = [s for s in stmts if "vfs_lex_entry_ranges" in s]
                counts[size] = (len(lex_docs_scans), len(range_seeks))
            finally:
                await storage.close()
        assert counts[20] == (0, 2) and counts[80] == (0, 2), counts

    async def test_drift_reconciliation_across_move_restore_destroy_refresh_and_owner_floor(
        self, tmp_path: Any
    ) -> None:
        """Post-rebuild move, moved restore, destroy, refresh, and owner-floor moves keep exactly the visible hits."""
        bob = Authority.of(Principal("bob"))
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (
                await storage.grant(path=Path("/shared"), principal="bob", level="read_write", authority=SYSTEM)
            ).success
            assert (
                await storage.write(
                    entries=[
                        Entry(path=Path("/shared/stay.txt"), content="kestrel stay one\n"),
                        Entry(path=Path("/shared/out.txt"), content="kestrel move out two words\n"),
                        Entry(path=Path("/shared/reloc.txt"), content="kestrel relocate inside\n"),
                        Entry(path=Path("/shared/purge.txt"), content="kestrel destroy soon\n"),
                        Entry(path=Path("/shared/upd.txt"), content="kestrel original body\n"),
                        Entry(path=Path("/secret/in.txt"), content="kestrel move into shared\n"),
                        Entry(path=Path("/secret/stay_hidden.txt"), content="kestrel never visible\n"),
                    ],
                    parents=True,
                    authority=SYSTEM,
                )
            ).success
            # Bob owns a file inside /shared, then system moves it outside /shared -> owner floor keeps it visible once.
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/shared/owned.txt"), content="kestrel bob owned\n")],
                    parents=True,
                    authority=bob,
                )
            ).success
            assert (await storage.rebuild()).success is True

            # 1. Overwrite /shared/out.txt (chunked=False, indexed_epoch still set) then move it out, plus other moves.
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/shared/out.txt"), content="kestrel edited before move\n")],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.mkdir(path=Path("/shared/sub"), parents=True, authority=SYSTEM)).success
            assert (await storage.mkdir(path=Path("/vault"), parents=True, authority=SYSTEM)).success
            assert (
                await storage.move(
                    operations=[
                        ResolvedPair(Path("/shared/out.txt"), Path("/secret/out.txt")),
                        ResolvedPair(Path("/secret/in.txt"), Path("/shared/in.txt")),
                        ResolvedPair(Path("/shared/reloc.txt"), Path("/shared/sub/reloc.txt")),
                        ResolvedPair(Path("/shared/owned.txt"), Path("/vault/owned.txt")),
                    ],
                    authority=SYSTEM,
                )
            ).success
            # 2. Delete + moved restore out of shared, and delete + destroy.
            assert (await storage.delete(path=Path("/shared/purge.txt"), authority=SYSTEM)).success
            assert (await storage.destroy(path=Path("/.vfs/trash/shared/purge.txt"), authority=SYSTEM)).success
            assert (await storage.delete(path=Path("/shared/in.txt"), authority=SYSTEM)).success
            assert (
                await storage.restore(
                    path=Path("/.vfs/trash/shared/in.txt"), to=Path("/shared/restored_in.txt"), authority=SYSTEM
                )
            ).success
            # 3. Overwrite + refresh into a delta epoch (replaces base doc row).
            await _refreshed(storage, {"/shared/upd.txt": "kestrel refreshed delta body\n"})

            res = await storage.search(query="kestrel", limit=20, authority=bob)
            assert res.success is True, res.errors
            expected_visible = [
                "/shared/restored_in.txt",
                "/shared/stay.txt",
                "/shared/sub/reloc.txt",
                "/shared/upd.txt",
                "/vault/owned.txt",
            ]
            assert sorted(_paths(res)) == expected_visible

            # The generic floor, which judges every hit, yields the same hits and scores.
            real_profile = storage._host._profile
            storage._host._profile = replace(GENERIC, statistics_listing=SQLITE.statistics_listing)
            try:
                gen = await storage.search(query="kestrel", limit=20, authority=bob)
            finally:
                storage._host._profile = real_profile
            assert gen.success is True, gen.errors
            assert _seen(gen) == _seen(res)
            assert gen.lexical_stats == res.lexical_stats
        finally:
            await storage.close()

    async def test_the_reach_builders_seek_one_hull_a_grant_and_merge_in_the_engine(self, tmp_path: Any) -> None:
        """_reach_stmt and _beside_spans_stmt compile per dialect, with a delta beside the base: one hull a grant
        sought for the stale rows inside it, each piece for its base numbers, merged by one window."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
            assert (
                await storage.grant(path=Path("/d"), principal="bob", level="read", authority=SYSTEM)
            ).success is True
            assert (
                await storage.grant(path=Path("/one.txt"), principal="bob", level="read", authority=SYSTEM)
            ).success is True
            host = storage._host
            tables = host.tables
            async with host.session_factory() as session:
                resolved = await resolve_authority(
                    session, tables, host.profile, host.membership_budget, BOB, cache=RightsCache()
                )
                assert isinstance(resolved, Resolution)
                view_sq = Visibility(resolved, "read", tables, SQLITE, host.membership_budget, host.parameter_budget)
                view_pg = Visibility(
                    resolved, "read", tables, POSTGRESQL, host.membership_budget, host.parameter_budget
                )
                sq = lexical_module._reach_stmt(tables, SQLITE, (1, 2), view_sq).compile(dialect=sqlite.dialect())
                pg = lexical_module._reach_stmt(tables, POSTGRESQL, (1, 2), view_pg).compile(
                    dialect=postgresql.dialect()
                )
                sq_sql, pg_sql = str(sq), str(pg)
                hulls = [["/d", "/d0", 0], ["/one.txt", "/one.txt0", 0]]
                assert json.dumps(hulls) in sq.params.values()
                assert json.dumps(["/d", "/one.txt"]) in sq.params.values()
                assert json.dumps([["/d/", "/d0"], ["/one.txt/", "/one.txt0"]]) in sq.params.values()
                lists = [value for value in pg.params.values() if isinstance(value, list)]
                assert ["/d", "/one.txt"] in lists and ["/d0", "/one.txt0"] in lists
                for sql in (sq_sql, pg_sql):
                    assert sql.count("FROM vfs_lex_drift") <= 1 and sql.count("vfs_lex_drift") >= 1
                    assert sql.count("OVER (PARTITION BY raw.k") == 1 and "GROUP BY" not in sql
                assert "MATERIALIZED" in sq_sql and "LATERAL" in pg_sql
                extra_p = pieces((("/pub/", "/pub0"), ("/solo.txt", "/solo.txt\x00")))
                beside_sq = lexical_module._beside_spans_stmt(tables, SQLITE, (1, 2), view_sq, extra_p)
                beside_pg = lexical_module._beside_spans_stmt(tables, POSTGRESQL, (1, 2), view_pg, extra_p)
                assert beside_sq is not None and beside_pg is not None
                ext_sq = str(beside_sq.compile(dialect=sqlite.dialect()))
                ext_pg = str(beside_pg.compile(dialect=postgresql.dialect()))
            assert "UNION ALL" in ext_sq and "LATERAL" in ext_pg
        finally:
            await storage.close()

    async def test_the_reach_sorts_its_numbers_once_on_sqlite(self, tmp_path: Any) -> None:
        """Guards: a merge that sorts every arm's row three times, two windows and a grouping, and a subtree's
        bounds read from the bind at each seek, which SQLite then sorts once a piece.

        bob holds twenty single files and a folder; the reach statement's plan on SQLite holds one temporary
        b-tree, the merge's one window, and the answer is the merged runs his grants cover: his folder's file and
        his first file are numbered side by side, so they are one run.
        """
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            files = {f"/g/f{n:02d}.txt": f"kestrel {n}\n" for n in range(40)} | {"/d/x.txt": "kestrel d\n"}
            entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            for granted in ["/d", *(f"/g/f{n:02d}.txt" for n in range(0, 40, 2))]:
                assert (
                    await storage.grant(path=Path(granted), principal="bob", level="read", authority=SYSTEM)
                ).success
            assert (await storage.rebuild()).success is True
            host = storage._host
            tables = host.tables
            async with host.session_factory() as session:
                resolved = await resolve_authority(
                    session, tables, host.profile, host.membership_budget, BOB, cache=RightsCache()
                )
                assert isinstance(resolved, Resolution)
                view = Visibility(resolved, "read", tables, SQLITE, host.membership_budget, host.parameter_budget)
                pointer = await indexing_module.current_epoch(session, tables)
                live = await indexing_module.live_set(session, tables, pointer)
                statement = lexical_module._reach_stmt(tables, SQLITE, live, view)
                compiled = statement.compile(dialect=sqlite.dialect(), compile_kwargs={"render_postcompile": True})
                binds = tuple(compiled.params[name] for name in compiled.positiontup or ())
                connection = await session.connection()
                plan = await connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {compiled}", binds)
                details = [str(row[3]) for row in plan]
                reach = await lexical_module.visible_reach(session, tables, SQLITE, live, view)
            assert sum("TEMP B-TREE" in detail for detail in details) == 1, details
            assert reach is not None and reach.deltas == ()
            assert reach.ordinals == 21 and reach.base == ((1, 2), *((n, n) for n in range(4, 41, 2))), reach
        finally:
            await storage.close()

    def test_hulls_join_a_point_to_its_subtree_and_cuts_leave_what_no_cut_holds(self) -> None:
        """A point beside its subtree's open range is one half-open hull; any other piece is a hull of its own,
        overlapping hulls merge, and an interval less its cuts keeps every number no cut holds."""
        found = Pieces(("/", "/a", "/a/x", "/b"), (("/", "0"), ("/a/", "/a/m"), ("/a/n", "/a0")))
        assert lexical_module._hulls(found) == [("/", "0", False)]
        apart = Pieces(("/a", "/c"), (("/a/", "/a0"), ("/b/", "/b0")))
        assert lexical_module._hulls(apart) == [("/a", "/a0", False), ("/b/", "/b0", False), ("/c", "/c", True)]
        nested = Pieces(("/a", "/a0"), (("/a/", "/a0"),))
        assert lexical_module._hulls(nested) == [("/a", "/a0", True)]
        without = lexical_module._without
        assert without([(1, 10), (20, 30)], [(0, 2), (5, 6), (9, 21), (30, 40)]) == [(3, 4), (7, 8), (22, 29)]
        assert without([(1, 10)], []) == [(1, 10)] and without([(5, 6)], [(1, 2), (8, 9)]) == [(5, 6)]

    async def test_an_owner_floor_reaches_its_file_beside_a_delta_without_the_term(self, tmp_path: Any) -> None:
        """An owner floor beside a sealed /tmp reaches the owned file, and a delta holding no query term is skipped."""
        bob = Authority.of(Principal("bob"))
        storage = DatabaseStorage(url=_url(tmp_path))
        storage._host.keeps_folders = True
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (
                await storage.grant(path=Path("/work"), principal="bob", level="read_write", authority=SYSTEM)
            ).success
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/work/owned.txt"), content="kestrel owner_unique\n")],
                    parents=True,
                    authority=bob,
                )
            ).success
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/work/other.txt"), content="kestrel shared_only\n")],
                    parents=True,
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.rebuild()).success
            # Revoke /work so bob sees /work/owned.txt solely through his undrifted owner floor (with /tmp sealed).
            assert (await storage.revoke(path=Path("/work"), principal="bob", authority=SYSTEM)).success
            # Refresh an unrelated delta file so delta epoch exists while querying a base-only term (empty delta union).
            await _refreshed(storage, {"/work/delta.txt": "unrelated_delta_word\n"})
            res = await storage.search(query="owner_unique", authority=bob)
            assert res.success is True and _paths(res) == ["/work/owned.txt"]
            # Delta hit dropped by ext pushdown covers unresolved delta hit skip in _entries_for_chunks.
            dropped = await storage.search(query="unrelated_delta_word", ext=("md",), authority=SYSTEM)
            assert dropped.success is True and dropped.rows == ()
        finally:
            await storage.close()

    async def test_replace_copy_accept_body_and_rebuild_drift_cleanup(self, tmp_path: Any) -> None:
        """After copy(replace=True), accept_body, a move out and a purge no old body answers; a rebuild clears drift."""
        bob = Authority.of(Principal("bob"))
        storage = DatabaseStorage(url=_url(tmp_path), embedder=HashEmbeddingProvider(16))
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (await storage.set_posture(path=Path("/shared"), posture="read", authority=SYSTEM)).success
            assert (
                await storage.write(
                    entries=[
                        Entry(path=Path("/shared/keep.txt"), content="kestrel steady anchor\n"),
                        Entry(path=Path("/shared/move_me.txt"), content="kestrel move_canary_token alpha\n"),
                        Entry(path=Path("/shared/kill_me.txt"), content="kestrel destroy_canary_token beta\n"),
                        Entry(path=Path("/shared/accept_me.txt"), content="kestrel accept_canary_secret gamma\n"),
                        Entry(path=Path("/vault/src.txt"), content="replacement text without canary\n"),
                    ],
                    parents=True,
                    authority=SYSTEM,
                )
            ).success
            # A row recorded before the first rebuild has no base to serve, so the rebuild drops it.
            tables = storage._host.tables
            moved = {"epoch": 0, "path": "/shared/gone.txt", "entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FA1"}
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(insert(tables.lex_drift), [moved])
            assert (await storage.rebuild()).success
            async with storage._host.engine.connect() as conn:
                assert (await conn.execute(select(tables.lex_drift))).all() == []

            # 1. copy(replace=True) clears chunked & indexed_epoch, then move/destroy must never leak canary df.
            assert (
                await storage.copy(
                    operations=[
                        ResolvedPair(Path("/vault/src.txt"), Path("/shared/move_me.txt")),
                        ResolvedPair(Path("/vault/src.txt"), Path("/shared/kill_me.txt")),
                    ],
                    replace=True,
                    authority=SYSTEM,
                )
            ).success
            assert (
                await storage.move(
                    operations=[ResolvedPair(Path("/shared/move_me.txt"), Path("/vault/moved_out.txt"))],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.delete(path=Path("/shared/kill_me.txt"), authority=SYSTEM)).success
            assert (await storage.destroy(path=Path("/.vfs/trash/shared/kill_me.txt"), authority=SYSTEM)).success

            # 2. accept_body clears chunked & indexed_epoch, then move to hidden /vault must never leak canary df.
            async with writer_engine(storage._host.engine).begin() as conn:
                acc_eid = (
                    await conn.execute(
                        select(tables.entry.c.entry_id).where(tables.entry.c.path == "/shared/accept_me.txt")
                    )
                ).scalar_one()
                await conn.execute(
                    update(tables.content)
                    .where(tables.content.c.entry_id == acc_eid)
                    .values(content="tampered body accepted later\n")
                )
            assert (await storage.accept_body(path=Path("/shared/accept_me.txt"), authority=SYSTEM)).success
            assert (
                await storage.move(
                    operations=[ResolvedPair(Path("/shared/accept_me.txt"), Path("/vault/accepted_out.txt"))],
                    authority=SYSTEM,
                )
            ).success

            for q in ("kestrel", "move_canary_token", "destroy_canary_token", "accept_canary_secret"):
                fast = await storage.search(query=q, authority=bob)
                saved = storage._host._profile
                storage._host._profile = replace(saved, range_source=None)
                try:
                    truth = await storage.search(query=q, authority=bob)
                finally:
                    storage._host._profile = saved
                assert fast.success and truth.success
                assert _seen(fast) == _seen(truth), q
                assert set(_paths(fast)) <= {"/shared/keep.txt"}, q

            # 3. Full rebuild seals prior drift onto previous epoch and reclaims it, leaving lex_drift empty.
            assert (await storage.rebuild()).success
            async with storage._host.engine.connect() as conn:
                assert (await conn.execute(select(tables.lex_drift))).all() == []
            clean = await storage.search(query="kestrel", authority=bob)
            assert clean.success and _paths(clean) == ["/shared/keep.txt"]
            # 4. A no-op rebuild with zero dirty entries still seals pre-build drift onto the live epoch safely.
            assert (
                await storage.move(
                    operations=[ResolvedPair(Path("/shared/keep.txt"), Path("/shared/keep2.txt"))],
                    authority=SYSTEM,
                )
            ).success
            assert (await storage.rebuild()).success
            moved_res = await storage.search(query="kestrel", authority=bob)
            assert moved_res.success and _paths(moved_res) == ["/shared/keep2.txt"]
        finally:
            await storage.close()


# ---------------------------------------------------------------------------
# Files whose number no longer lies where they are
# ---------------------------------------------------------------------------


@contextmanager
def _shipped(storage: DatabaseStorage) -> Generator[list[tuple[str, int]]]:
    """Every statement the store issues inside the block with the rows it returned, the statistics step's left out."""
    shipped: list[tuple[str, int]] = []

    def after(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if not is_statistics_statement(statement):
            shipped.append((statement, len(getattr(cursor, "_rows", None) or ())))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "after_cursor_execute", after)
    try:
        yield shipped
    finally:
        event.remove(engine, "after_cursor_execute", after)


STALE_CHANGED = 1_000


@pytest.mark.slow
@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_callers_search_reads_the_same_rows_however_many_files_changed_outside_its_grant(
    env_var: str | None,
) -> None:
    """Guards: a search that reads every file changed since the rebuild, wherever it lies.

    bob reads one folder nobody touches. His search sends the same statements and receives the same rows
    after one file elsewhere is overwritten and a partial pass runs as after 1,000, and after one file
    elsewhere is moved as after 1,000: what it reads follows his folder, not the day's writes.
    """
    team = {f"/team/t{n:04d}.md": f"kestrel lantern team {n}\n" for n in range(STALE_CHANGED)}
    mine = {f"/mine/m{n}.md": f"kestrel lantern mine {n}\n" for n in range(5)}
    counts: dict[tuple[str, int], tuple[int, int]] = {}
    for change in ("overwrite", "move"):
        for changed in (1, STALE_CHANGED):
            async with _engine_leg(env_var) as storage:
                entries = [Entry(path=Path(path), content=body) for path, body in {**team, **mine}.items()]
                assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
                assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
                assert (
                    await storage.grant(path=Path("/mine"), principal="bob", level="read", authority=SYSTEM)
                ).success
                assert (await storage.rebuild()).success is True
                touched = sorted(team)[:changed]
                if change == "overwrite":
                    await _refreshed(storage, {path: f"kestrel lantern again {path}\n" for path in touched})
                else:
                    pairs = [ResolvedPair(Path(path), Path(path.replace("/team/", "/team/moved_"))) for path in touched]
                    assert (await storage.move(operations=pairs, authority=SYSTEM)).success is True
                with _shipped(storage) as shipped:
                    found = await storage.search(query="kestrel lantern", limit=10, authority=BOB)
                assert found.success is True and sorted(_paths(found)) == sorted(mine), found.errors
                counts[(change, changed)] = (len(shipped), sum(rows for _sql, rows in shipped))
    for change in ("overwrite", "move"):
        assert counts[(change, 1)] == counts[(change, STALE_CHANGED)], (change, counts)


# The statement that reads the live set returns one row an epoch: it is the list every other read is told.
_LIVE_SET_READ = "SELECT vfs_gram_epochs.epoch FROM"
_SCHEMA_NAME = re.compile(r"vfs_t_[0-9a-f]+\.")


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_callers_search_reads_as_much_beside_32_delta_epochs_as_beside_one(env_var: str | None) -> None:
    """Guards: statistics read a row an epoch, and a stale file's newest numbers sought once an epoch.

    bob reads one folder; each partial pass posts one hidden file holding the query's words, so 1 or 32 delta
    epochs stand beside the base. His search sends the same statements, and each the same rows, but the live
    set's own read, which returns its epochs.
    """
    team = {f"/team/t{n:02d}.md": f"kestrel lantern team {n}\n" for n in range(32)}
    mine = {f"/mine/m{n}.md": f"kestrel lantern mine {n}\n" for n in range(5)}
    shipped_at: dict[int, list[tuple[str, int]]] = {}
    for passes in (1, 32):
        async with _engine_leg(env_var) as storage:
            entries = [Entry(path=Path(path), content=body) for path, body in {**team, **mine}.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (await storage.grant(path=Path("/mine"), principal="bob", level="read", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            for n in range(passes):
                await _refreshed(storage, {f"/team/t{n:02d}.md": f"kestrel lantern again {n}\n"})
            with _shipped(storage) as shipped:
                found = await storage.search(query="kestrel lantern", limit=10, authority=BOB)
            assert found.success is True and sorted(_paths(found)) == sorted(mine), found.errors
            shipped_at[passes] = [(_SCHEMA_NAME.sub("", " ".join(sql.split()))[:40], rows) for sql, rows in shipped]
            live = [rows for sql, rows in shipped_at[passes] if sql.startswith(_LIVE_SET_READ)]
            assert live == [passes + 1], shipped_at[passes]
    one = [(sql, rows) for sql, rows in shipped_at[1] if not sql.startswith(_LIVE_SET_READ)]
    many = [(sql, rows) for sql, rows in shipped_at[32] if not sql.startswith(_LIVE_SET_READ)]
    assert one == many, (one, many)


# The verbs that change a path, a tombstone, a body or a right, each from the same store.
async def _stale_moved_in(storage: DatabaseStorage) -> None:
    pairs = [ResolvedPair(Path("/h/x.md"), Path("/mine/x.md")), ResolvedPair(Path("/mine/a.md"), Path("/h/a.md"))]
    assert (await storage.move(operations=pairs, authority=SYSTEM)).success is True


async def _stale_directory_renamed(storage: DatabaseStorage) -> None:
    assert (await storage.move(operations=[ResolvedPair(Path("/h/dir"), Path("/mine/dir"))], authority=SYSTEM)).success


async def _stale_trashed(storage: DatabaseStorage) -> None:
    assert (await storage.delete(path=Path("/mine/b.md"), authority=SYSTEM)).success is True


async def _stale_restored_elsewhere(storage: DatabaseStorage) -> None:
    assert (await storage.delete(path=Path("/h/y.md"), authority=SYSTEM)).success is True
    back = await storage.restore(path=Path("/.vfs/trash/h/y.md"), to=Path("/mine/y.md"), authority=SYSTEM)
    assert back.success is True, back.errors


async def _stale_purged(storage: DatabaseStorage) -> None:
    assert (await storage.delete(path=Path("/mine/b.md"), authority=SYSTEM)).success is True
    assert (await storage.destroy(path=Path("/.vfs/trash/mine/b.md"), authority=SYSTEM)).success is True


async def _stale_copied_over(storage: DatabaseStorage) -> None:
    pair = [ResolvedPair(Path("/h/x.md"), Path("/mine/a.md"))]
    assert (await storage.copy(operations=pair, replace=True, authority=SYSTEM)).success is True


async def _stale_accepted(storage: DatabaseStorage) -> None:
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        found = select(tables.entry.c.entry_id).where(tables.entry.c.path == "/mine/a.md")
        entry_id = (await conn.execute(found)).scalar_one()
        body = "kestrel kestrel lantern accepted\n"
        await conn.execute(update(tables.content).where(tables.content.c.entry_id == entry_id).values(content=body))
    assert (await storage.accept_body(path=Path("/mine/a.md"), authority=SYSTEM)).success is True


async def _stale_overwritten(storage: DatabaseStorage) -> None:
    body = [Entry(path=Path("/mine/a.md"), content="kestrel lantern lantern rewritten\n")]
    assert (await storage.write(entries=body, authority=SYSTEM)).success is True


async def _stale_granted(storage: DatabaseStorage) -> None:
    assert (await storage.grant(path=Path("/h/dir"), principal="bob", level="read", authority=SYSTEM)).success


async def _stale_revoked(storage: DatabaseStorage) -> None:
    assert (await storage.revoke(path=Path("/g"), principal="bob", authority=SYSTEM)).success is True


async def _stale_posture_changed(storage: DatabaseStorage) -> None:
    assert (await storage.set_posture(path=Path("/h/dir"), posture="read", authority=SYSTEM)).success is True


STALE_VERBS = {
    "move": _stale_moved_in,
    "directory_rename": _stale_directory_renamed,
    "trash": _stale_trashed,
    "restore_elsewhere": _stale_restored_elsewhere,
    "purge": _stale_purged,
    "copy_replace": _stale_copied_over,
    "accept": _stale_accepted,
    "overwrite": _stale_overwritten,
    "grant": _stale_granted,
    "revoke": _stale_revoked,
    "posture": _stale_posture_changed,
}

STALE_FILES = {
    "/mine/a.md": "kestrel lantern alpha\n",
    "/mine/b.md": "kestrel kestrel bravo\n",
    "/mine/sub/c.md": "lantern charlie words here\n",
    "/g/g.md": "kestrel granted then revoked\n",
    "/h/x.md": "kestrel lantern lantern xray\n",
    "/h/y.md": "kestrel yankee lantern lantern lantern\n",
    "/h/dir/z.md": "kestrel zulu\n",
    "/h/dir/deep/w.md": "lantern whiskey kestrel kestrel\n",
    "/h/v.md": "kestrel victor hidden\n",
}


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("partial_pass", [False, True], ids=["dirty", "refreshed"])
@pytest.mark.parametrize("verb", list(STALE_VERBS))
async def test_a_partial_callers_answer_is_the_system_callers_kept_to_what_it_may_read(
    env_var: str | None, partial_pass: bool, verb: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a file whose number no longer lies where it is, missed or mis-scored by a partial caller.

    After each verb that changes a path, a tombstone, a body or a right, with and without a partial pass, bob's
    lexical hits are the system caller's, at a depth that holds every hit, kept to the files bob may read, with
    the same raw scores: a file moved, renamed or restored into his folder is found under its old number.
    """
    bob = Authority.of(Principal("bob"))
    async with _engine_leg(env_var) as storage:
        entries = [Entry(path=Path(path), content=body) for path, body in STALE_FILES.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for granted in ("/mine", "/g"):
            assert (await storage.grant(path=Path(granted), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        await STALE_VERBS[verb](storage)
        if partial_pass:
            assert (await storage.refresh()).success is True
        listed = await storage.glob(patterns=("/**",), kind="file", authority=bob)
        visible = {str(row.path) for row in listed.rows}
        raw, _answers = await _raw_scores(storage, monkeypatch, "kestrel lantern", {"system": SYSTEM, "bob": bob})
        assert len(raw["system"]) < 50 and raw["bob"], raw
        assert raw["bob"] == {path: score for path, score in raw["system"].items() if path in visible}, visible


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_rebuild_reads_its_chunks_in_path_order_by_pages_and_never_by_a_list_of_files(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a rebuild holding every covered file's path in memory and sending one list of files per page.

    The corpus grows fourfold and the build sends the same number of statements that name files by a list,
    none; its pages are read in path order, and the numbers it gives follow the paths.
    """
    monkeypatch.setattr(lexical_module, "_PATH_PAGE_ENTRIES", 4)
    real = indexing_module.build_lexical_epoch
    listed: dict[int, int] = {}
    held: dict[int, list[bool]] = {}
    building: list[bool] = []
    held_paths: list[bool] = []
    pages: list[str] = []

    async def watched(*args: Any, **kwargs: Any) -> None:
        covered = args[4]
        held_paths.append(any(isinstance(value, str) for value in getattr(covered, "values", dict)()))
        building.append(True)
        try:
            await real(*args, **kwargs)
        finally:
            building.clear()

    def before(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if building and "vfs_chunks" in statement and not statement.lstrip().upper().startswith("INSERT"):
            pages.append(statement)

    monkeypatch.setattr(indexing_module, "build_lexical_epoch", watched)
    for files in (16, 64):
        held_paths.clear()
        pages.clear()
        async with _engine_leg(env_var) as storage:
            bodies = {f"/d{n % 4}/f{n:03d}.md": f"kestrel page {n}\n" for n in range(files)}
            entries = [Entry(path=Path(path), content=body) for path, body in bodies.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", before)
            try:
                assert (await storage.rebuild()).success is True
            finally:
                event.remove(engine, "before_cursor_execute", before)
            tables = storage._host.tables
            docs, entry = tables.lex_docs, tables.entry
            joined = docs.join(entry, entry.c.entry_id == docs.c.entry_id)
            async with storage._host.engine.connect() as conn:
                numbered = await conn.execute(select(entry.c.path).select_from(joined).order_by(docs.c.lex_ordinal))
                in_number_order = [str(path) for path in numbered.scalars()]
        assert in_number_order == sorted(bodies, key=lambda path: path.encode()), in_number_order
        assert pages, "the build read no chunk page"
        listed[files] = sum(1 for page in pages if " IN (" in page.upper() or "JSON_EACH" in page.upper())
        held[files] = list(held_paths)
    assert listed[16] == listed[64], listed
    assert held == {16: [False], 64: [False]}, held


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_an_owners_reach_receives_a_row_a_folder_and_never_a_row_a_file(env_var: str | None) -> None:
    """Guards: the reach sending one row for every file the caller owns outside its grants.

    dave owns ten files and then a hundred in one folder he holds no grant on, numbered side by side. The
    statements that find his numbers receive as many rows either way, one a run of adjacent numbers, and his
    search still answers from his own files.
    """
    dave = Authority.of(Principal("dave"))
    received: dict[int, list[int]] = {}
    for owned in (10, 100):
        async with _engine_leg(env_var) as storage:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (
                await storage.grant(path=Path("/dave"), principal="dave", level="read_write", authority=SYSTEM)
            ).success
            assert (await storage.grant(path=Path("/g"), principal="dave", level="read", authority=SYSTEM)).success
            shared = [Entry(path=Path(f"/g/x{n}.txt"), content=f"zebra shared {n}\n") for n in range(3)]
            assert (await storage.write(entries=shared, parents=True, authority=SYSTEM)).success
            mine = [Entry(path=Path(f"/dave/d/f{n:03d}.txt"), content=f"zebra mine {n}\n") for n in range(owned)]
            assert (await storage.write(entries=mine, parents=True, authority=dave)).success
            assert (await storage.revoke(path=Path("/dave"), principal="dave", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            with _shipped(storage) as shipped:
                found = await storage.search(query="zebra mine", limit=5, authority=dave)
            assert found.success is True and len(found.rows) == 5, found.errors
            assert all(path.startswith("/dave/d/") for path in _paths(found)), _paths(found)
            received[owned] = [rows for sql, rows in shipped if "vfs_lex_entry_ranges" in sql]
    assert received[10] == received[100], received


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_callers_reach_seeks_the_deltas_and_the_moved_files_inside_its_spans_and_no_others(
    env_var: str,
) -> None:
    """Guards: the planner hashing or scanning every delta range row, or every moved file, for one span.

    bob reads one folder. The statistics are taken at the rebuild, before any delta or move, as a day's
    writes outrun the engine's. After 300 files elsewhere are overwritten and a partial pass runs, and
    after 300 are moved, each statement that finds his numbers reads, from the range and moved tables, only
    the rows inside his folder: as many as before any change. Scans are refused, as at scale they cost most.
    """
    team = {f"/team/t{n:03d}.md": f"kestrel lantern team {n}\n" for n in range(300)}
    mine = {f"/mine/m{n}.md": f"kestrel lantern mine {n}\n" for n in range(5)}
    read: dict[str, int] = {}
    captured: list[tuple[str, Any]] = []

    def grab(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if "vfs_lex_entry_ranges" in statement:
            captured.append((statement, parameters))

    for change in ("none", "overwrite", "move"):
        async with _engine_leg(env_var) as storage:
            entries = [Entry(path=Path(path), content=body) for path, body in {**team, **mine}.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (await storage.grant(path=Path("/mine"), principal="bob", level="read", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            tables = storage._host.tables
            async with storage._host.engine.begin() as conn:
                for table in (tables.lex_entry_ranges, tables.lex_drift):
                    await conn.exec_driver_sql(f"ANALYZE {table.fullname}")
                    await conn.exec_driver_sql(f"ALTER TABLE {table.fullname} SET (autovacuum_enabled = false)")
            await _refreshed(storage, {"/mine/m0.md": "kestrel lantern mine again\n"})
            if change == "overwrite":
                await _refreshed(storage, {path: f"kestrel lantern again {path}\n" for path in team})
            elif change == "move":
                pairs = [ResolvedPair(Path(path), Path(path.replace("/team/", "/team/moved_"))) for path in team]
                assert (await storage.move(operations=pairs, authority=SYSTEM)).success is True
            captured.clear()
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", grab)
            try:
                found = await storage.search(query="kestrel lantern", limit=10, authority=BOB)
            finally:
                event.remove(engine, "before_cursor_execute", grab)
            assert found.success is True and sorted(_paths(found)) == sorted(mine), found.errors
            async with storage._host.engine.connect() as conn:
                await conn.exec_driver_sql("SET enable_seqscan = off")
                total = 0
                for statement, parameters in captured:
                    explained = "EXPLAIN (ANALYZE, FORMAT JSON) " + statement
                    plan = (await conn.exec_driver_sql(explained, parameters)).scalar_one()
                    total += _rows_read_from(plan, ("vfs_lex_entry_ranges", "vfs_lex_drift"))
            read[change] = total
    assert read["overwrite"] == read["none"] and read["move"] == read["none"], read


def _rows_read_from(plan: Any, tables: tuple[str, ...]) -> int:
    """The rows every scan of *tables* in a JSON plan returned, before any join filter, over all its loops."""
    nodes = plan if isinstance(plan, list) else [plan]
    total = 0
    for node in nodes:
        inner = node.get("Plan", node)
        if inner.get("Relation Name") in tables:
            total += int(inner.get("Actual Rows", 0)) * int(inner.get("Actual Loops", 1))
            total += int(inner.get("Rows Removed by Filter", 0))
        total += _rows_read_from(inner.get("Plans", []), tables)
    return total


# ---------------------------------------------------------------------------
# Numbers a span holds that are no longer its files'
# ---------------------------------------------------------------------------

# A probe window this small lets a few dozen hidden numbers fill it: the window is the fusion depth, then four times it.
_SMALL_WINDOW = 10
_WEAK = "alpha " + " ".join(f"filler{n}" for n in range(40)) + "\n"
_STRONG = "alpha alpha alpha\n"


async def _crowd_moved_out(storage: DatabaseStorage) -> None:
    assert (await storage.move(operations=[ResolvedPair(Path("/team/h"), Path("/secret/h"))], authority=SYSTEM)).success


async def _crowd_trashed(storage: DatabaseStorage) -> None:
    assert (await storage.delete(path=Path("/team/h"), authority=SYSTEM)).success is True


async def _crowd_trashed_file_by_file(storage: DatabaseStorage) -> None:
    paths = [Path(f"/team/h/f{n:03d}.txt") for n in range(_CROWD)]
    assert (await storage.delete(paths=paths, authority=SYSTEM)).success is True


async def _crowd_overwritten(storage: DatabaseStorage) -> None:
    bodies = {f"/team/h/f{n:03d}.txt": f"bravo {n}\n" for n in range(_CROWD)}
    entries = [Entry(path=Path(path), content=body) for path, body in bodies.items()]
    assert (await storage.write(entries=entries, authority=SYSTEM)).success is True


async def _crowd_moved_into_a_sibling(storage: DatabaseStorage) -> None:
    pair = [ResolvedPair(Path("/secret/s"), Path("/team.bak/s"))]
    assert (await storage.move(operations=pair, authority=SYSTEM)).success is True


async def _crowd_trashed_in_a_sibling(storage: DatabaseStorage) -> None:
    assert (await storage.delete(path=Path("/team.bak/t"), authority=SYSTEM)).success is True


async def _crowd_resident(_storage: DatabaseStorage) -> None:
    return None


_CROWD = 60
CROWDS = {
    "moved_out": _crowd_moved_out,
    "trashed": _crowd_trashed,
    "trashed_file_by_file": _crowd_trashed_file_by_file,
    "overwritten": _crowd_overwritten,
    "moved_into_a_sibling": _crowd_moved_into_a_sibling,
    "trashed_in_a_sibling": _crowd_trashed_in_a_sibling,
    "resident_in_a_sibling": _crowd_resident,
    "resident_in_a_dashed_sibling": _crowd_resident,
}


# Where each crowd's strong matches are numbered at the rebuild, when not inside the caller's folder.
_CROWD_HOMES = {
    "moved_into_a_sibling": "/secret/s",
    "trashed_in_a_sibling": "/team.bak/t",
    "resident_in_a_sibling": "/team.bak/r",
    "resident_in_a_dashed_sibling": "/team-x/r",
}

# An overwritten body is served by the overlay until a partial pass posts it, so it crowds only after one.
_CROWD_CASES = [
    pytest.param(crowd, partial_pass, id=f"{crowd}-{'refreshed' if partial_pass else 'dirty'}")
    for crowd in CROWDS
    for partial_pass in (False, True)
    if partial_pass or crowd != "overwritten"
]


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize(("crowd", "partial_pass"), _CROWD_CASES)
async def test_numbers_that_left_a_callers_span_never_crowd_its_answer(
    env_var: str | None, partial_pass: bool, crowd: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a span's interval keeping the numbers of files that left it, which outrank its own and fill the window.

    bob reads ``/team``: eight weak matches, beside sixty strong ones numbered inside his span at the rebuild and
    then moved out, trashed as a folder or file by file, or overwritten, or numbered outside it and then moved into
    ``/team.bak``, or numbered at the rebuild in ``/team.bak`` or ``/team-x`` and never changed: hidden siblings
    that sort between ``/team`` and ``/team/``. He is answered five rows and no truncation, before a partial pass
    and after one; an overwrite is the index's news only once the pass has posted it.
    """
    monkeypatch.setattr(search_module, "FUSION_K", _SMALL_WINDOW)
    async with _engine_leg(env_var) as storage:
        files = {f"/team/v{n}.txt": _WEAK for n in range(8)} | {"/team.bak/keep.txt": "other\n"}
        files |= {"/secret/keep.txt": "other\n"}
        strong = _CROWD_HOMES.get(crowd, "/team/h")
        files |= {f"{strong}/f{n:03d}.txt": _STRONG for n in range(_CROWD)}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        await CROWDS[crowd](storage)
        if partial_pass:
            assert (await storage.refresh()).success is True
        found = await storage.search(query="alpha", limit=5, authority=BOB)
        assert found.success is True, found.errors
        assert [e.data for e in found.errors if e.kind == ErrorKind.truncated] == []
        assert len(found.rows) == 5 and all(path.startswith("/team/v") for path in _paths(found)), _paths(found)


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("sibling", ["/team.bak", "/team-x"])
async def test_a_hidden_sibling_never_crowds_a_caller_whose_statements_read_its_grants(
    env_var: str | None, sibling: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a grant's reach running from ``/team`` up to ``/team0`` past the siblings that sort between them.

    bob reads ``/team`` and ten files elsewhere, more open ranges than a statement is sent, so on PostgreSQL his
    statements read his grants themselves. Sixty strong matches numbered at the rebuild in a hidden sibling never
    take the window from his eight weak ones: he is answered five rows and no truncation.
    """
    monkeypatch.setattr(search_module, "FUSION_K", _SMALL_WINDOW)
    async with _engine_leg(env_var) as storage:
        files = {f"/team/v{n}.txt": _WEAK for n in range(8)} | {f"/other/o{n}.txt": "other\n" for n in range(10)}
        files |= {f"{sibling}/r/f{n:03d}.txt": _STRONG for n in range(_CROWD)}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for granted in ["/team", *(f"/other/o{n}.txt" for n in range(10))]:
            assert (await storage.grant(path=Path(granted), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        found = await storage.search(query="alpha", limit=5, authority=BOB)
        assert found.success is True, found.errors
        assert [e.data for e in found.errors if e.kind == ErrorKind.truncated] == []
        assert len(found.rows) == 5 and all(path.startswith("/team/v") for path in _paths(found)), _paths(found)


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_hidden_files_between_a_callers_own_files_never_crowd_its_answer(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the reach summing a caller's own files of a folder to one interval that holds every file between them.

    bob writes twelve weak matches in ``/drop``, six sorting before sixty strong hidden ones and six after; his
    grant is revoked, so he reads only what he owns. After a rebuild he is answered ten rows and no truncation,
    and every number his reach sends is a number of one of his own files.
    """
    monkeypatch.setattr(search_module, "FUSION_K", _SMALL_WINDOW)
    real = search_module.visible_reach
    sent: list[Any] = []

    async def spied(*args: Any, **kwargs: Any) -> Any:
        reach = await real(*args, **kwargs)
        sent.append(reach)
        return reach

    monkeypatch.setattr(search_module, "visible_reach", spied)
    async with _engine_leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        mine = [f"/drop/{side}{n:02d}.txt" for side in "az" for n in range(6)]
        owned = [Entry(path=Path(p), content=_WEAK) for p in mine]
        written = await storage.write(entries=owned, parents=True, authority=BOB)
        assert written.success is True, written.errors
        hidden = [Entry(path=Path(f"/drop/m{n:03d}.txt"), content=_STRONG) for n in range(_CROWD)]
        assert (await storage.write(entries=hidden, authority=SYSTEM)).success is True
        assert (await storage.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        found = await storage.search(query="alpha", limit=10, authority=BOB)
        assert found.success is True, found.errors
        assert [e.data for e in found.errors if e.kind == ErrorKind.truncated] == []
        assert len(found.rows) == 10 and set(_paths(found)) <= set(mine), _paths(found)
        tables = storage._host.tables
        docs, entry = tables.lex_docs, tables.entry
        numbered = select(docs.c.lex_ordinal, entry.c.path).join(entry, entry.c.entry_id == docs.c.entry_id)
        async with storage._host.engine.connect() as conn:
            owner_of = {int(n): str(path) for n, path in (await conn.execute(numbered)).all() if n is not None}
    (reach,) = sent
    unreadable = [n for lo, hi in reach.base for n in range(lo, hi + 1) if owner_of.get(n) not in mine]
    assert unreadable == [] and reach.ordinals == len(mine) and reach.deltas == (), reach


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("indexed", ["rebuilt", "in_a_delta"])
@pytest.mark.parametrize("partial_pass", [False, True], ids=["dirty", "refreshed"])
async def test_a_callers_own_trashed_files_never_crowd_its_answer(
    env_var: str | None, indexed: str, partial_pass: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the reach adding the numbers of every file the caller owns outside its spans, trashed ones too.

    bob owns twelve weak matches in ``/drop`` and sixty strong ones in ``/drop/m``, numbered by the rebuild or
    by a partial pass after it; his grant is revoked, so he reads only what he owns, and the system trashes the
    strong ones. He is answered ten rows and no truncation, before a partial pass and after one.
    """
    monkeypatch.setattr(search_module, "FUSION_K", _SMALL_WINDOW)
    async with _engine_leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)).success
        mine = [Entry(path=Path(f"/drop/a{n:02d}.txt"), content=_WEAK) for n in range(12)]
        doomed = [Entry(path=Path(f"/drop/m/f{n:03d}.txt"), content=_STRONG) for n in range(_CROWD)]
        assert (await storage.write(entries=mine, parents=True, authority=BOB)).success is True
        if indexed == "in_a_delta":
            assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=doomed, parents=True, authority=BOB)).success is True
        assert (await storage.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success is True
        assert (await (storage.rebuild() if indexed == "rebuilt" else storage.refresh())).success is True
        assert (await storage.delete(path=Path("/drop/m"), authority=SYSTEM)).success is True
        if partial_pass:
            assert (await storage.refresh()).success is True
        found = await storage.search(query="alpha", limit=10, authority=BOB)
        assert found.success is True, found.errors
        assert [e.data for e in found.errors if e.kind == ErrorKind.truncated] == []
        assert len(found.rows) == 10 and all(path.startswith("/drop/a") for path in _paths(found)), _paths(found)


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("indexed", ["rebuilt", "in_a_delta"])
@pytest.mark.parametrize("posture", ["default", "none"])
async def test_a_callers_own_overwritten_files_never_crowd_its_answer(
    env_var: str | None, posture: str, indexed: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the reach adding every number an owned file ever had in the live set, the ones an overwrite replaced too.

    bob owns twelve weak matches in ``/drop`` and sixty strong ones in ``/drop/m``, numbered by the rebuild or by
    a partial pass after it. He overwrites the strong ones with text that does not match, and a partial pass
    posts it. He is answered ten rows and no truncation, in a store nobody configured and in one where he reads
    only what he owns.
    """
    monkeypatch.setattr(search_module, "FUSION_K", _SMALL_WINDOW)
    async with _engine_leg(env_var) as storage:
        if posture == "none":
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            granted = await storage.grant(path=Path("/drop"), principal="bob", level="read_write", authority=SYSTEM)
            assert granted.success is True, granted.errors
        mine = [Entry(path=Path(f"/drop/a{n:02d}.txt"), content=_WEAK) for n in range(12)]
        crowd = [Entry(path=Path(f"/drop/m/f{n:03d}.txt"), content=_STRONG) for n in range(_CROWD)]
        assert (await storage.write(entries=mine, parents=True, authority=BOB)).success is True
        if indexed == "in_a_delta":
            assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=crowd, parents=True, authority=BOB)).success is True
        if posture == "none":
            assert (await storage.revoke(path=Path("/drop"), principal="bob", authority=SYSTEM)).success is True
        assert (await (storage.rebuild() if indexed == "rebuilt" else storage.refresh())).success is True
        replaced = [Entry(path=entry.path, content=f"bravo {n}\n") for n, entry in enumerate(crowd)]
        overwritten = await storage.write(entries=replaced, authority=BOB)
        assert overwritten.success is True, overwritten.errors
        assert (await storage.refresh()).success is True
        found = await storage.search(query="alpha", limit=10, authority=BOB)
        assert found.success is True, found.errors
        assert [e.data for e in found.errors if e.kind == ErrorKind.truncated] == []
        assert len(found.rows) == 10 and all(path.startswith("/drop/a") for path in _paths(found)), _paths(found)


@pytest.mark.slow
@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_rename_inside_a_callers_folder_sends_its_reach_the_same_rows_however_many_files_moved(
    env_var: str | None,
) -> None:
    """Guards: the reach sending a row for every file renamed inside the caller's own folder until the rebuild.

    A folder of 1,000 files and one of 10,000 are renamed inside bob's folder. The statements that find his
    numbers receive as many rows either way, at most two more than with nothing renamed: one run cut where the
    files were numbered and one run where they now are.
    """
    received: dict[int, int] = {}
    for renamed in (0, 1_000, 10_000):
        async with _engine_leg(env_var) as storage:
            files = {"/team/v.txt": "alpha beta\n", "/team/archive/keep.txt": "kept\n"}
            files |= {f"/team/proj/f{n:05d}.txt": f"gamma {n}\n" for n in range(renamed)}
            entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
            for start in range(0, len(entries), 5_000):
                written = await storage.write(entries=entries[start : start + 5_000], parents=True, authority=SYSTEM)
                assert written.success is True, written.errors
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            if renamed:
                pair = [ResolvedPair(Path("/team/proj"), Path("/team/archive/proj"))]
                assert (await storage.move(operations=pair, authority=SYSTEM)).success is True
            with _shipped(storage) as shipped:
                found = await storage.search(query="alpha", limit=10, authority=BOB)
            assert found.success is True and _paths(found)[:1] == ["/team/v.txt"], found.errors
            received[renamed] = sum(rows for sql, rows in shipped if "vfs_lex_entry_ranges" in sql)
    assert received[1_000] == received[10_000] <= received[0] + 2, received


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_files_moved_out_of_a_callers_folder_are_never_ranked_for_it(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a search ranking, resolving and judging the numbers of every file moved out of the caller's folder.

    200 and then 400 matching files move out of bob's folder, and a partial pass runs. His search ranks the
    twelve matches he may read, once, whichever number moved: the rows it resolves and judges follow his
    folder, not the files that left it.
    """
    monkeypatch.setattr(search_module, "FUSION_K", 50)
    real = search_module._entries_for_chunks
    ranked: list[int] = []

    async def counted(session: Any, tables: Any, live: Any, ranking: Any, *args: Any, **kwargs: Any) -> Any:
        ranked.append(len(ranking))
        return await real(session, tables, live, ranking, *args, **kwargs)

    monkeypatch.setattr(search_module, "_entries_for_chunks", counted)
    seen: dict[int, list[int]] = {}
    for moved in (200, 400):
        async with _engine_leg(env_var) as storage:
            files = {f"/team/v{n:02d}.txt": "alpha beta\n" for n in range(12)}
            files |= {f"/team/h/f{n:04d}.txt": "alpha gamma\n" for n in range(moved)}
            files |= {"/out/x.txt": "x\n"}
            entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            pair = [ResolvedPair(Path("/team/h"), Path("/out/h"))]
            assert (await storage.move(operations=pair, authority=SYSTEM)).success is True
            assert (await storage.refresh()).success is True
            ranked.clear()
            found = await storage.search(query="alpha", limit=10, authority=BOB)
            assert found.success is True and len(found.rows) == 10, found.errors
            seen[moved] = list(ranked)
    assert seen == {200: [12], 400: [12]}, seen


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_search_during_a_rebuild_reaches_a_file_moved_in_before_it_began(env_var: str | None) -> None:
    """Guards: the search reading only the unsealed stale rows, so a rebuild's seal hides every earlier move.

    A file moves into bob's folder after the rebuild; a second rebuild seals that record onto the base it
    replaces, and a search before it publishes still finds the file, as does one after.
    """
    async with _engine_leg(env_var) as storage:
        files = {"/team/a.txt": "other\n", "/secret/in.txt": "kestrel arriving\n"}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        pair = [ResolvedPair(Path("/secret/in.txt"), Path("/team/in.txt"))]
        assert (await storage.move(operations=pair, authority=SYSTEM)).success is True
        dirty = [Entry(path=Path("/team/dirty.txt"), content="dirty\n")]
        assert (await storage.write(entries=dirty, authority=SYSTEM)).success is True
        during: list[tuple[list[str], int]] = []

        async def observe() -> None:
            found = await storage.search(query="kestrel", limit=10, authority=BOB)
            assert found.success is True and found.legs is not None, found.errors
            during.append((_paths(found)[:1], found.legs["lexical"]["hits"]))

        with installed("rebuild:before-publish", observe):
            assert (await storage.rebuild()).success is True
        after = await storage.search(query="kestrel", limit=10, authority=BOB)
        assert after.legs is not None
        lexical = after.legs["lexical"]["hits"]
        assert during == [(["/team/in.txt"], 1)] and (_paths(after)[:1], lexical) == (["/team/in.txt"], 1), during


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
@pytest.mark.parametrize("window", ["rebuild:before-publish", "rebuild:before-reclaim"])
async def test_files_moved_in_while_a_rebuild_runs_are_reached_after_it(env_var: str | None, window: str) -> None:
    """Guards: a rebuild dropping the stale rows written while it ran, whose files it numbered where they lay before.

    A file and a folder move into bob's folder after the rebuild numbered them outside it, before it publishes
    or before it reclaims. bob's lexical leg finds both files once it is done, and again after a partial pass:
    the file under the moved folder is indexed at once, and the file moved by itself only when the pass marks it so.
    """
    async with _engine_leg(env_var) as storage:
        files = ["/team/a.txt", "/secret/in.txt", "/secret/d/under.txt"]
        entries = [Entry(path=Path(path), content="kestrel\n") for path in files]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        pairs = [
            ResolvedPair(Path("/secret/in.txt"), Path("/team/in.txt")),
            ResolvedPair(Path("/secret/d"), Path("/team/d")),
        ]

        async def move_in() -> None:
            moved = await storage.move(operations=pairs, authority=SYSTEM)
            assert moved.success is True, moved.errors

        with installed(window, move_in):
            assert (await storage.rebuild()).success is True
        answers = [await storage.search(query="kestrel", limit=10, authority=BOB)]
        assert (await storage.refresh()).success is True
        answers.append(await storage.search(query="kestrel", limit=10, authority=BOB))
    reached = ["/team/a.txt", "/team/d/under.txt", "/team/in.txt"]
    # The vector leg finds a file without its numbers, so the lexical leg's own hits are counted.
    found = [(sorted(_paths(answer)), (answer.legs or {})["lexical"]["hits"]) for answer in answers]
    assert found == [(reached, 3), (reached, 3)], found


def _scan_blocks(plan: Any, tables: tuple[str, ...]) -> int:
    """The shared blocks every scan of *tables* in a JSON plan touched, over all its loops."""
    nodes = plan if isinstance(plan, list) else [plan]
    total = 0
    for node in nodes:
        inner = node.get("Plan", node)
        if inner.get("Relation Name") in tables:
            total += int(inner.get("Shared Hit Blocks", 0)) + int(inner.get("Shared Read Blocks", 0))
        total += _scan_blocks(inner.get("Plans", []), tables)
    return total


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_callers_reach_reads_as_many_blocks_after_eight_partial_passes_as_after_one(env_var: str) -> None:
    """Guards: the reach seeking each span once for every live delta, its work growing through a working day.

    A partial pass runs every fifteen minutes, so a span's seeks into each delta's range rows grow by evening.
    After one partial pass over a file outside bob's folder, and after eight, the statements that find his
    numbers read as many blocks of the range and stale tables: one seek of the stale rows a span.
    """
    mine = {f"/mine/m{n}.md": f"kestrel lantern mine {n}\n" for n in range(5)}
    read: dict[int, int] = {}
    captured: list[tuple[str, Any]] = []

    def grab(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if "vfs_lex_entry_ranges" in statement:
            captured.append((statement, parameters))

    for passes in (1, 8):
        async with _engine_leg(env_var) as storage:
            files = {**mine, **{f"/team/t{n}.md": f"kestrel lantern team {n}\n" for n in range(8)}}
            entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            assert (await storage.grant(path=Path("/mine"), principal="bob", level="read", authority=SYSTEM)).success
            assert (await storage.rebuild()).success is True
            for n in range(passes):
                await _refreshed(storage, {f"/team/t{n}.md": f"kestrel lantern again {n}\n"})
            captured.clear()
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", grab)
            try:
                found = await storage.search(query="kestrel lantern", limit=10, authority=BOB)
            finally:
                event.remove(engine, "before_cursor_execute", grab)
            assert found.success is True and sorted(_paths(found)) == sorted(mine), found.errors
            async with storage._host.engine.connect() as conn:
                total = 0
                for statement, parameters in captured:
                    explained = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement
                    plan = (await conn.exec_driver_sql(explained, parameters)).scalar_one()
                    total += _scan_blocks(plan, ("vfs_lex_entry_ranges", "vfs_lex_drift"))
            read[passes] = total
    assert read[8] == read[1], read


# A plan node's rows a loop: those it returned, and those its filter or a bitmap's recheck removed.
_READ_KEYS = ("Actual Rows", "Rows Removed by Filter", "Rows Removed by Index Recheck")


def _rows_read(plan: Any, table: str) -> int:
    """The rows every scan of *table* in a JSON plan read: those it returned and those its filters removed."""
    nodes = plan if isinstance(plan, list) else [plan]
    total = 0
    for node in nodes:
        inner = node.get("Plan", node)
        if inner.get("Relation Name") == table:
            seen = sum(float(inner.get(key, 0)) for key in _READ_KEYS)
            total += round(seen * float(inner.get("Actual Loops", 0)))
        total += _rows_read(inner.get("Plans", []), table)
    return total


def _scans_of(plan: Any, tables: tuple[str, ...]) -> list[tuple[str, str, int, int]]:
    """Each scan of *tables* in a JSON plan: its table, node type, heap fetches and blocks, executed or not."""
    nodes = plan if isinstance(plan, list) else [plan]
    found: list[tuple[str, str, int, int]] = []
    for node in nodes:
        inner = node.get("Plan", node)
        if inner.get("Relation Name") in tables:
            blocks = int(inner.get("Shared Hit Blocks", 0)) + int(inner.get("Shared Read Blocks", 0))
            found.append((inner["Relation Name"], str(inner["Node Type"]), int(inner.get("Heap Fetches", 0)), blocks))
        found.extend(_scans_of(inner.get("Plans", []), tables))
    return found


_UNREAD = range(20_000)

# The range rows a search of bob's may read: his folder's files and those moved in, each a few times, far under 20,000.
_READ_BOUND = 1_000

# The scans that read a table through its index; which one is planned rests on pages other transactions keep unmarked.
_INDEX_READS = frozenset({"Index Only Scan", "Index Scan", "Bitmap Heap Scan"})


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_rebuild_leaves_a_callers_reach_reading_its_indexes_alone(env_var: str) -> None:
    """Guards: a rebuild leaving its range rows unsettled, or a span's seek that reads the base epoch whole.

    Beside 20,000 range rows of an epoch no search reads and, after a rebuild, 20,000 of the base epoch sorting
    after bob's folder, with the planner's statistics absent and then gathered, and then with files moved into
    bob's folder beside a working day's 20,000 stale rows elsewhere, each scan of the range table in the
    statements that find his numbers reads it through an index, together at most 1,000 rows a search, and the
    stale table is read by its index once it holds rows. Whether a read visits the heap, and so which index scan
    is planned, is left unpinned: other transactions in a shared database hold back the pages a vacuum marks.
    """
    team = {f"/team/t{n:03d}.md": f"kestrel lantern team {n}\n" for n in range(300)}
    mine = {f"/mine/m{n}.md": f"kestrel lantern mine {n}\n" for n in range(5)}
    captured: list[tuple[str, Any]] = []

    def grab(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if "vfs_lex_entry_ranges" in statement:
            captured.append((statement, parameters))

    async with _engine_leg(env_var) as storage:
        entries = [Entry(path=Path(path), content=body) for path, body in {**team, **mine}.items()]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/mine"), principal="bob", level="read", authority=SYSTEM)).success
        tables = storage._host.tables
        # Range rows of an epoch no search reads, so a scan of the table costs more than the seeks would.
        unread = [
            {"epoch": 999_999, "entry_path": f"/zz/f{n:05d}.md", "entry_id": f"{n:026d}", "ord_lo": n, "ord_hi": n}
            for n in _UNREAD
        ]
        async with storage._host.engine.begin() as conn:
            await conn.execute(tables.lex_entry_ranges.insert(), unread)
        assert (await storage.rebuild()).success is True
        # Base rows past bob's folder in path order: a span's last seek that cannot seek by path reads them all.
        ranges = tables.lex_entry_ranges
        async with storage._host.engine.begin() as conn:
            base = (await conn.execute(select(func.max(ranges.c.epoch)).where(ranges.c.epoch != 999_999))).scalar_one()
            await conn.execute(
                ranges.insert(), [{**row, "epoch": base, "entry_path": f"/zz{row['entry_path']}"} for row in unread]
            )
        scans: dict[str, list[tuple[str, str, int, int]]] = {}
        read: dict[str, int] = {}
        for stage in ("absent", "gathered", "moved"):
            if stage == "moved":
                pairs = [ResolvedPair(Path(f"/team/t{n:03d}.md"), Path(f"/mine/t{n:03d}.md")) for n in range(50)]
                pairs += [ResolvedPair(Path(f"/team/t{n:03d}.md"), Path(f"/away/t{n:03d}.md")) for n in range(50, 300)]
                assert (await storage.mkdir(path=Path("/away"), authority=SYSTEM)).success is True
                assert (await storage.move(operations=pairs, authority=SYSTEM)).success is True
                # A working day's stale rows elsewhere, so a scan of the table costs more than the seeks would.
                day = [{"path": f"/elsewhere/f{n:05d}.md", "epoch": 0, "entry_id": f"{n:026d}"} for n in _UNREAD]
                async with storage._host.engine.begin() as conn:
                    await conn.execute(tables.lex_drift.insert(), day)
            if stage != "absent":
                async with storage._host.engine.begin() as conn:
                    for table in (tables.lex_entry_ranges, tables.lex_drift):
                        await conn.exec_driver_sql(f"ANALYZE {table.fullname}")
            captured.clear()
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", grab)
            try:
                found = await storage.search(query="kestrel lantern", limit=10, authority=BOB)
            finally:
                event.remove(engine, "before_cursor_execute", grab)
            assert found.success is True and len(found.rows) == (10 if stage == "moved" else 5), found.errors
            async with storage._host.engine.connect() as conn:
                for statement, parameters in captured:
                    explained = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement
                    plan = (await conn.exec_driver_sql(explained, parameters)).scalar_one()
                    scans.setdefault(stage, []).extend(_scans_of(plan, ("vfs_lex_entry_ranges", "vfs_lex_drift")))
                    read[stage] = read.get(stage, 0) + _rows_read(plan, "vfs_lex_entry_ranges")
        for stage, seen in scans.items():
            ranges = [node for table, node, _, _ in seen if table == "vfs_lex_entry_ranges"]
            assert ranges and all(node in _INDEX_READS for node in ranges), (stage, seen)
            # An empty stale table is planned as a scan of its no pages; one holding rows is sought.
            stale = [(node, blocks) for table, node, _, blocks in seen if table == "vfs_lex_drift"]
            assert all(node != "Seq Scan" or blocks == 0 for node, blocks in stale), (stage, seen)
            assert stage != "moved" or (stale and all(node != "Seq Scan" for node, _ in stale)), (stage, seen)
        assert all(rows <= _READ_BOUND for rows in read.values()), read


async def test_a_rebuild_sends_the_profiles_settling_statements_and_carries_a_failure_as_a_warning(
    tmp_path: Any,
) -> None:
    """Guards: the settling statements never sent, or a failed one failing a rebuild whose index is published.

    A profile's statement is sent for the range table after the reclaim; one that fails leaves the rebuild a
    success that carries one warning naming it.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries = [Entry(path=Path(f"/f{n}.md"), content=f"kestrel {n}\n") for n in range(3)]
        assert (await storage.write(entries=entries, authority=SYSTEM)).success is True
        real = storage._host._profile
        sent: list[str] = []

        def grab(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
            if statement.startswith("ANALYZE"):
                sent.append(statement)

        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", grab)
        try:
            storage._host._profile = replace(real, rebuild_settling=("ANALYZE {table}",))
            settled = await storage.rebuild()
            assert (
                await storage.write(entries=[Entry(path=Path("/g.md"), content="kestrel lantern\n")], authority=SYSTEM)
            ).success
            storage._host._profile = replace(real, rebuild_settling=("ANALYZE {table}", "DELETE FROM no_{table}"))
            unsettled = await storage.rebuild()
        finally:
            storage._host._profile = real
            event.remove(engine, "before_cursor_execute", grab)
        assert settled.success is True and settled.errors == [], settled.errors
        assert [statement for statement in sent if statement.startswith("ANALYZE vfs_")] == [
            "ANALYZE vfs_lex_entry_ranges"
        ] * 2
        assert unsettled.success is True
        warnings = [error for error in unsettled.errors if "settling statement" in error.message]
        assert len(warnings) == 1, unsettled.errors
        (warning,) = warnings
        assert warning.severity == Severity.warning and "DELETE FROM no_vfs_lex_entry_ranges" in warning.message
    finally:
        await storage.close()
