"""Ranked search over the lexical index — the BM25 leg of ``search``.

The verb is grep's shape with a scorer where grep has a matcher: one
session, SELECTs only, the backend's redrive around it, scope crossing
the seam in one shape: the ``globs`` channels entry-wide, roots beside
the arms (``scope``), and the ``ext`` channels beside both. A query's
terms go through the index's tokenizer;
**round one** probes their summary rows (``lex_df`` with the epoch's
statistics) and fetches every term's head blocks (``block_no <
lexical.HEAD_BLOCKS``); the engine scores what it has at the fusion depth;
**round two** asks the engine which later blocks of the overflowing
terms can still change that top-k (:func:`~vfs.models.lexical.select_blocks`)
and fetches exactly those by key — as one ``(term, block_no)`` tuple
membership under the epoch equality where the engine accepts the form,
else as OR arms each a full primary-key prefix
(:func:`~vfs.storage.backends.database.lexical.tail_block_statements`) — then scores again. No scoring SQL
runs on any dialect; every statement is a key fetch.

The ladder has two rungs. The channel's allow-list (grep's nomination
pruning: one path lookup for every literal path beneath a directory,
the segment postings for every other arm) prices the scope, so a small
scope under a wide parent is priced at its own size. When the list
holds at most :data:`SCOPE_ID_BUDGET` entries their chunk ids become the
scorer's candidate set (**filter, then fetch** — exact); a wider or
unprunable scope scores first and gates the top chunks' entries as
their rows are fetched (**fetch, then filter**), one deeper probe when
the first runs short, then a loud record. Either way
:func:`~vfs.storage.backends.database.scope.passes_gates` is the
authority on every row that answers, over verdicts judged in one hop
per fetched set on the offload pool, under the call's wall; a row the
engine did not judge in time is dropped, with one wall record.

Freshness is grep's: ``encoded=True`` on a content row means the
entry's terms are in the current lexical epoch (a directory, with
nothing to index, is always ``encoded``); the ``NOT encoded`` rows the
gates admit are the overlay — nominated in path order up to the scan
tier's shared count and counted in byte batches under the call's wall.
A pending file has a fresh row, and the row of a file written in a small
enough call holds the file's words: its terms counted a chunk at a time
(:func:`~vfs.storage.backends.database.fresh.words_for_entries`). Such a
file is counted from them, a document a chunk, and none of its text is
read until it answers; any other's live body is fetched and counted as one document
(tokenized with the index's own rules, the query terms counted in place,
no body kept past its batch). The postings are encoded as blocks at
query time and scored by the same engine with the epoch's statistics, so
the two sides share one formula, one accumulation order and one scale,
and a file takes the score of its best chunk as an indexed one does. A pending
binary the gates admit is counted on one retryable record, never scored. The
regions of the overlay entries that answer come from one bounded read
of those entries' live bodies after the order is settled. A body that
hashes to what its words name is split again as the write split it, in
one hop on the offload pool, and carries its ranked chunks; any other
answers as one whole document. The generation
read is advisory and re-issued after the fetch (the two-read protocol);
a moved generation raises :class:`StaleSnapshot` for the backend to
redrive. A carried chunk the text read no longer finds answers from its
entry's live body as one whole document; an entry whose
body is gone too raises :class:`StaleSnapshot`.

The **vector leg** is one in-engine statement on every supported
dialect — ``ORDER BY <cosine distance> LIMIT k`` with the scope
predicate inside it, only the distance function's spelling varying
(:mod:`~vfs.storage.backends.database.distance`) — over the chunks of
live, chunked entries that carry a vector. The backend embeds the
query with the mount's own provider and hands the vector in; the leg
takes the same ladder as the lexical one (an allow-list narrows it to
per-chunk statements merged client-side; a wide scope fetches, gates,
and deepens once).

Entries out: each leg aggregates to entries by its best chunk (MaxP)
and is normalised to the unit interval by its own law — cosine by its
theoretical range, BM25 by min-max over the candidate union — then the
mount's :class:`~vfs.storage.ranking.Fusion` combines the legs; the
fused scores are min-max scaled, rounded, ordered ``score DESC, path
ASC``. Every chunk either leg ranked of an answering entry may ride as
one of its ``regions``, with its line bounds and text. The answer holds
one total of them, :data:`~vfs.storage.ranking.CHUNK_FACTOR` for each
entry asked for: every entry keeps its best chunk, and the rest go to the
highest scores of the whole answer
(:func:`~vfs.storage.ranking.chunks_within`). The cut is made on scores
alone, so only the chunks the answer carries have their texts read.
"""

from __future__ import annotations

import math
from enum import IntEnum
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from pydantic_core import PydanticUndefined
from sqlalchemy import LargeBinary, cast, select, text

from vfs.batching import byte_chunked
from vfs.deadline import WALL_TIME_BUDGET, WALL_TIME_CAUSE, Deadline
from vfs.models import SearchHit, SearchRegion
from vfs.models.fresh import WordsRow, chunk_pieces, overlay_words
from vfs.models.lexical import (
    BLOCK_SIZE,
    ScoreBlock,
    encode_block,
    idf,
    overlay_postings,
    score_blocks,
    term_weight,
    tokenize,
)
from vfs.models.version import content_digest
from vfs.offload import CONTENT_BYTE_BUDGET, call_offloaded, judge_rows, wall_truncation
from vfs.paths import Path
from vfs.pattern_matching import PatternError, compile_gates
from vfs.pattern_matching.grep import split_lines
from vfs.results import ErrorKind, Ranking, ResultError, Severity, classified, refused
from vfs.results.preview import select_preview
from vfs.storage.backends.database.descent import reported_rows
from vfs.storage.backends.database.dialects import StaleSnapshot, arm_budget, chunked
from vfs.storage.backends.database.distance import cosine_distance, nearest
from vfs.storage.backends.database.fresh import words_for_entries
from vfs.storage.backends.database.indexing import current_generation, live_set, pointer_with_overlay
from vfs.storage.backends.database.lexical import (
    ChunkId,
    ChunkRanking,
    Lexicon,
    TermStatistics,
    chunk_ids_for,
    chunk_ranking,
    lexical_stats,
    visible_lexicon,
)
from vfs.storage.backends.database.membership import live_chunks, membership
from vfs.storage.backends.database.pathterms import allow_list_ids
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.reads import (
    CHANNEL_ARM_BINDS,
    DERIVED_FIELDS,
    content_for_entries,
    effective_columns,
    kind_membership,
    meta_scoped,
    scope_facts,
    side_scope,
    vid_of,
)
from vfs.storage.backends.database.render import unrendered_records
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.backends.database.scope import (
    FETCH_RIDE,
    SCAN_TIER_BUDGET,
    entries_for_scan,
    passes_gates,
    pushdown_terms,
    scope_channels,
    scope_exclusions,
    stored_size,
    trash_scope,
)
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.signals import signal_factors
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.storage.ranking import (
    CHUNK_FACTOR,
    REFINE_GUIDANCE,
    SCORE_DECIMALS,
    Ranker,
    chunks_within,
    min_max,
    unit_cosine,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import ColumnElement
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.lexical import OverlayPostings
    from vfs.models.rows import EntryId, VFSTables
    from vfs.pattern_matching import Body, GlobGates
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.reads import AdmittedScope
    from vfs.storage.backends.database.rights import Clause, Visibility
    from vfs.storage.backends.database.scope import Pushdown
    from vfs.vid import VidMint

FUSION_K: Final = 1000
"""Chunk depth scored per query, the fusion leg's K; entries come from these chunks."""

VECTOR_DEPTH_FACTOR: Final = 10
"""The vector leg fetches this many chunks per entry asked for …"""

VECTOR_DEPTH_FLOOR: Final = 100
"""… and never fewer than this: a short list starves fusion of candidates."""

SCOPE_ID_BUDGET: Final = 5_000
"""Entries an allow-list may nominate before the scope counts as wide."""

PROBE_DEEPEN: Final = 4
"""The wide rung's second probe scores this many times the fusion depth."""

_SEARCH_HIT_DEFAULTS: Final[dict[str, Any]] = {
    name: field.default for name, field in SearchHit.model_fields.items() if field.default is not PydanticUndefined
}
_SEARCH_REGION_FIELDS: Final[frozenset[str]] = frozenset(
    {"start", "end", "score", "content", "preview", "preview_start", "preview_end"}
)


class _Gates(NamedTuple):
    """The call's structural scope: its gates (glob and ext channels), the fetch pushdown, the tombstone side."""

    gates: GlobGates
    pushdown: Pushdown
    trashed: bool

    def admits(self, mapping: RowMapping, verdict: int | None) -> bool:
        return passes_gates(mapping, self.gates, verdict, trashed=self.trashed)

    async def judge(
        self, executor: Executor, rows: Sequence[RowMapping], deadline: Deadline
    ) -> tuple[dict[EntryId, int | None], bool]:
        """Each distinct entry's verdict among *rows*, judged in one hop, and whether all were judged.

        An entry's rows (one per chunk) share its path and name, so each entry is judged once.
        """
        subjects = {mapping["entry_id"]: (mapping["path"], mapping["name"]) for mapping in rows}
        verdicts, completed = await judge_rows(executor, self.gates, list(subjects.values()), deadline=deadline)
        return dict(zip(subjects, verdicts, strict=True)), completed


class VectorLeg(NamedTuple):
    """The vector leg's inputs, minted by the backend per call.

    ``query`` is the embedded query in the mount's space; ``tier`` names
    what will serve it (``native_exact`` or ``native_ann``); ``prelude``
    is a session-scoped statement to run first, or ``None`` (pgvector's
    iterative scan, where the version allows it).
    """

    query: list[float]
    model_id: str
    tier: str
    prelude: str | None


class PartKind(IntEnum):
    """Where the text of a ranked part of an entry is found."""

    indexed = 0
    pending = 1
    whole = 2


class ChunkPart(NamedTuple):
    """One ranked part of an entry, which is one region where the answer carries it.

    ``number`` is the row id of an indexed chunk, the place of a pending
    chunk among the chunks of its body, counted from 0, and 0 for a whole
    body.
    """

    kind: PartKind
    number: int


_WHOLE: Final = ChunkPart(PartKind.whole, 0)


class _Hit(NamedTuple):
    """One entry's raw leg score and every part of it the leg ranked, ``(part, score)``, best first."""

    score: float
    chunks: list[tuple[ChunkPart, float]]


class _Answered(NamedTuple):
    """One entry of the answer: its score, the parts it carries, best first, and the number that were ranked.

    The scores are the ones the hit shows.
    """

    score: float
    chunks: list[tuple[ChunkPart, float]]
    ranked: int

    def numbers(self, kind: PartKind) -> list[int]:
        """The numbers of the parts of *kind* the entry carries."""
        return [part.number for part, _ in self.chunks if part.kind is kind]

    def whole(self) -> _Answered:
        """The entry answering as one whole document, at its best chunk's score."""
        return _Answered(self.score, [(_WHOLE, self.chunks[0][1])], 1)


class _Piece(NamedTuple):
    """One region's text and its first and last line, whichever part it came from."""

    content: str
    start: int
    end: int


class _Sources(NamedTuple):
    """The text a region is cut from: pieces by entry and part, whole bodies by entry, the query's terms."""

    pieces: dict[tuple[EntryId, ChunkPart], _Piece]
    bodies: dict[EntryId, str]
    terms: Sequence[str]


class _PendingEntry(NamedTuple):
    """What cuts one answering overlay entry again: the hash its words name, and the places it carries."""

    content_hash: str | None
    places: list[int]


class _PendingTexts(NamedTuple):
    """The overlay entries' texts: each body decoded, the pieces cut from them, the entries that carry places
    and were not cut, which answer whole, and whether the wall let every one be reached."""

    bodies: dict[EntryId, str]
    pieces: dict[tuple[EntryId, ChunkPart], _Piece]
    uncut: list[EntryId]
    completed: bool


class _OverlayCount(NamedTuple):
    """What the overlay's kernel batches counted: per query term, the ``(doc_id, tf, dl)`` postings
    in arrival order; the documents reached; their summed token count."""

    postings: list[list[tuple[int, int, int]]]
    reached: int
    total_dl: int

    def plus(self, outcome: OverlayPostings) -> _OverlayCount:
        """This count with *outcome*'s added; the postings are extended in place."""
        for postings, found in zip(self.postings, outcome.postings, strict=True):
            postings.extend(found)
        return _OverlayCount(self.postings, self.reached + outcome.reached, self.total_dl + outcome.total_dl)


# ---------------------------------------------------------------------------
# The verb
# ---------------------------------------------------------------------------


async def search_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    executor: Executor,
    *,
    query: str,
    limit: int,
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    globs: tuple[str, ...],
    globs_not: tuple[str, ...],
    columns: frozenset[str] | None,
    wall_seconds: float = WALL_TIME_BUDGET,
    dialect_name: str = "sqlite",
    vector: VectorLeg | None = None,
    ranker: Ranker | None = None,
    records: Sequence[ResultError] = (),
    view: Visibility | None = None,
    scope: AdmittedScope | None = None,
    index_bounds: Sequence[ColumnElement[bool]] = (),
    mint: VidMint,
) -> Ranking:
    """One row per entry, best first: the legs fused, the index side unioned with the overlay.

    Scoping arrives in grep's one shape: the ``globs`` channels
    entry-wide and the roots beside the arms as *scope*, in the same one
    call and snapshot, read by the allow-list, the pushdown, the
    overlay's fan and the gates exactly as grep reads them, under the
    prefilter the scope's side chose. *limit* counts entries. *wall_seconds* is the
    caller-configured wall-clock budget; the declared default keeps
    direct callers honest. *vector* is the embedded query and its tier,
    or ``None`` for a lexical-only answer; *ranker* names the fusion;
    *records* are the backend's per-call notes (an absent provider, a
    stale space) that ride the envelope; the admitted pending binaries add
    one ``pending_rendering`` record (``unrendered``, ``exact``).

    Under a partial *view* the statistics are the visible set's — ``N``,
    mean length and every term's ``df`` counted over the rows the caller
    can see, so a hidden row never moves a visible score — and the
    lexical leg scores only visible chunks; see :func:`~vfs.storage.backends.database.lexical.visible_lexicon`
    for what that costs. Both legs and the overlay pass every row
    through the view. *index_bounds* ride the pushdown of both ranked
    legs and the overlay's nomination, so a row they leave out is
    returned by no leg whatever index rows it holds.
    """
    ranker = ranker or Ranker()
    terms = list(dict.fromkeys(tokenize(query)))
    if not terms:
        detail = f"search query {query!r} has no searchable term after folding"
        return refused("search", classified(ErrorKind.invalid, detail=detail))
    try:
        admissions, trashed = trash_scope(globs, scope)
        exclusions = scope_exclusions(globs_not, trashed=trashed)
    except PatternError as exc:
        return refused("search", classified(ErrorKind.invalid, detail=str(exc)))
    side = side_scope(scope, trashed=trashed)
    entry = tables.entry
    channels = scope_channels(admissions, side, None if scope is None else scope.composed(trashed=trashed))
    channel = channels.allowed
    fan_arms = arm_budget(profile, parameter_budget, CHANNEL_ARM_BINDS)
    gates = compile_gates(admissions, exclusions, ext=ext, ext_not=ext_not, marked=meta_scoped, scope=side)
    pushdown = pushdown_terms(
        entry,
        profile,
        fan_arms,
        membership_budget,
        channels.facts,
        gates.wanted,
        hide_meta=not (gates.admissions or gates.scoped),
        trashed=trashed,
        index_bounds=index_bounds,
    )
    gated = _Gates(gates, pushdown, trashed)
    fetched = effective_columns(columns, content=False)
    deadline = Deadline.after(wall_seconds)
    truncations: list[tuple[str, dict[str, Any] | None]] = []

    snapshot = await pointer_with_overlay(session, tables)
    epoch, overlay_empty = snapshot.pointer, snapshot.overlay_empty
    live = await live_set(session, tables, epoch)
    await seam("search:after-pointer-read")
    stats = await lexical_stats(session, tables, profile, live, terms, membership_budget)
    lexicon: Lexicon | None = None
    if view is not None and epoch is not None:
        lexicon = await visible_lexicon(session, tables, profile, membership_budget, live, stats, terms, view)
        stats = lexicon.stats
    present = [term for term in terms if term in stats.terms]

    hits: dict[EntryId, _Hit] = {}
    rows: dict[EntryId, RowMapping] = {}
    overlay: dict[EntryId, _Hit] = {}
    allow: list[int] | None = None
    if (epoch is not None and present) or vector is not None:
        allow = await allow_list_ids(
            session, tables, profile, membership_budget, channel, fan_arms=fan_arms, deadline=deadline
        )
    if epoch is not None and present:
        candidates: list[ChunkId] | None = None
        if allow is not None and len(allow) <= SCOPE_ID_BUDGET:
            candidates = await chunk_ids_for(session, tables, live, allow, profile, membership_budget)
        if lexicon is not None:
            candidates = lexicon.visible if candidates is None else sorted(set(candidates) & set(lexicon.visible))
        if candidates is None or candidates:
            depth, window_full = FUSION_K, False
            for _probe in range(2):
                if lexicon is not None:
                    ranking = score_blocks(lexicon.blocks, lexicon.idfs, stats.avg_dl, depth, candidates=candidates)
                else:
                    ranking = await chunk_ranking(
                        session,
                        tables,
                        live,
                        stats,
                        present,
                        depth,
                        candidates,
                        profile,
                        membership_budget,
                    )
                hits, rows, completed = await _entries_for_chunks(
                    session,
                    tables,
                    live,
                    ranking,
                    fetched,
                    gated,
                    profile,
                    membership_budget,
                    executor,
                    deadline,
                    view,
                )
                if not completed:
                    _record_wall(truncations)
                window_full = len(ranking) >= depth
                short = window_full and len(hits) < limit
                if not short or candidates is not None or deadline.expired():
                    break
                depth *= PROBE_DEEPEN
            if window_full and len(hits) < limit:
                reason = "candidate window" if candidates is not None else "scope probe budget"
                truncations.append((reason, {"window": depth, "found": len(hits)}))

    vector_hits: dict[EntryId, _Hit] = {}
    vector_depth = min(max(VECTOR_DEPTH_FACTOR * limit, VECTOR_DEPTH_FLOOR), SQL_INT_MAX)
    if vector is not None and not deadline.expired():
        vector_hits, vector_rows, completed = await _vector_leg(
            session,
            tables,
            dialect_name,
            vector,
            vector_depth,
            allow,
            limit,
            fetched,
            gated,
            profile,
            membership_budget,
            executor,
            deadline,
            view,
        )
        if not completed:
            _record_wall(truncations)
        for entry_id, mapping in vector_rows.items():
            rows.setdefault(entry_id, mapping)

    if walled := deadline.expired():
        _record_wall(truncations)
    skip_verified, pending = False, []
    if overlay_empty:
        again = await pointer_with_overlay(session, tables)
        if again.generation != snapshot.generation:
            raise StaleSnapshot("the index generation moved mid-search")
        skip_verified = again.overlay_empty
    if not skip_verified and not walled:
        nominees = await entries_for_scan(
            session,
            tables,
            profile,
            parameter_budget,
            membership_budget,
            (*gated.gates.admissions, *channels.prefilter),
            gated.gates.wanted,
            everything=False,
            fetched=fetched | {"render_status", "content_hash", "render_generation"},
            limit=SCAN_TIER_BUDGET,
            deadline=deadline,
            trashed=gated.trashed,
            scope_roots=channels.roots,
            scope_facts=scope_facts(entry, profile, parameter_budget, membership_budget, channels.arms),
            view=view,
            index_bounds=index_bounds,
        )
        verdicts, completed = await gated.judge(executor, nominees.rows, deadline)
        # The scan stops between statements at the wall and writes no record of its own.
        if not completed or deadline.expired():
            _record_wall(truncations)
        admitted = [m for m in nominees.rows if gated.admits(m, verdicts[m["entry_id"]])]
        exact = completed and not nominees.overflow and not deadline.expired()
        pending = [] if gated.trashed else unrendered_records(admitted, exact=exact)
        overlay, completed = await _overlay(
            session, tables, profile, membership_budget, executor, admitted, terms, stats, deadline
        )
        if not completed:
            _record_wall(truncations)
        hits.update(overlay)
        rows.update({mapping["entry_id"]: mapping for mapping in admitted if mapping["entry_id"] in overlay})
        if nominees.overflow:
            truncations.append(("overlay budget", {"scanned": len(nominees.rows), "budget": SCAN_TIER_BUDGET}))
    if not skip_verified and epoch is not None and await current_generation(session, tables) != snapshot.generation:
        raise StaleSnapshot("the index generation moved mid-search")

    fused = _fuse(ranker, hits, vector_hits)
    signals = await signal_factors(session, tables, profile, membership_budget, ranker, list(fused.entries))
    for entry_id, factor in signals.factors.items():
        fused.entries[entry_id] *= factor
    ordered = _order(fused.entries, rows)[:limit]
    answered = _answered(fused, ordered, ranker.aggregate.chunks_per_entry, CHUNK_FACTOR * limit)
    wanted = [chunk_id for entry in answered.values() for chunk_id in entry.numbers(PartKind.indexed)]
    await seam("search:before-chunk-texts")
    texts = await _chunk_texts(session, tables, wanted, profile, membership_budget)
    # An entry whose ranked chunk is gone was re-split or purged: its live body answers it whole, or it redrives.
    gone = [eid for eid, held in answered.items() if any(n not in texts for n in held.numbers(PartKind.indexed))]
    resplit = await _resplit_bodies(session, tables, profile, membership_budget, gone, view)
    if len(resplit) < len(gone):
        raise StaleSnapshot("an entry the answer carries is gone since it was ranked")
    answered.update({entry_id: answered[entry_id].whole() for entry_id in resplit})
    answering = [entry_id for entry_id in answered if entry_id in overlay]
    pending_bodies = await _overlay_bodies(session, tables, profile, membership_budget, answering)
    asked = {
        eid: _PendingEntry(rows[eid]["content_hash"], answered[eid].numbers(PartKind.pending))
        for eid in pending_bodies
        if eid not in resplit
    }
    pending_texts = _PendingTexts({}, {}, [], completed=True)
    if asked:
        pending_texts = await call_offloaded(executor, partial(_pending_pieces, pending_bodies, asked, deadline))
        if not pending_texts.completed:
            _record_wall(truncations)
    answered.update({entry_id: answered[entry_id].whole() for entry_id in pending_texts.uncut})
    bodies = {**pending_texts.bodies, **resplit}
    # An overlay body that did not come back was purged between the count and
    # the preview read: absent, as grep leaves a body that did not come back.
    answered = {eid: held for eid, held in answered.items() if eid not in overlay or eid in bodies}
    mask = frozenset(fetched | {"score", "regions", "region_count"})
    projected = tuple(fetched - {"content"} - DERIVED_FIELDS)
    stored = {
        (eid, part): texts[part.number]
        for eid, held in answered.items()
        for part, _ in held.chunks
        if part.kind is PartKind.indexed
    }
    sources = _Sources({**stored, **pending_texts.pieces}, bodies, terms)
    observed = [_observe(rows[eid], held, sources, projected, mask, mint) for eid, held in answered.items()]
    errors = [
        *records,
        *signals.records,
        *(_truncation_record(reason, data) for reason, data in truncations),
        *pending,
    ]
    export = {
        "n_docs": stats.n_docs,
        "avg_dl": stats.avg_dl,
        "terms": {term: {"df": stats.terms[term].df, "idf": stats.terms[term].idf} for term in present},
    }
    legs: dict[str, Any] = {
        "lexical": {"hits": len(hits), "terms": present},
        "vector": None
        if vector is None
        else {"tier": vector.tier, "model": vector.model_id, "depth": vector_depth, "hits": len(vector_hits)},
        "fusion": repr(ranker.fusion),
        "fused": "client",
        "signals": signals.explain,
    }
    observed = reported_rows(observed, trashed=trashed)
    return Ranking(ops=("search",), rows=observed, errors=errors, lexical_stats=export, legs=legs)


async def _entries_for_chunks(
    session: AsyncSession,
    tables: VFSTables,
    live: Sequence[int],
    ranking: ChunkRanking,
    fetched: frozenset[str],
    scope: _Gates,
    profile: DialectProfile,
    membership_budget: int,
    executor: Executor,
    deadline: Deadline,
    view: Visibility | None = None,
) -> tuple[dict[EntryId, _Hit], dict[EntryId, RowMapping], bool]:
    """MaxP: the ranked chunks resolved to their live, encoded, admitted entries' rows.

    One join per id chunk — ``lex_docs`` names the chunk's entry and the
    entry row supplies the facts — carrying the content-kind gate,
    ``encoded`` and the scope's pushdown; the authoritative gate then
    runs on every fetched entry, judged in one hop. Each entry keeps
    every chunk of it that was ranked; its score is the best one's. The
    flag says whether every entry was judged before the wall.
    """
    entry, docs = tables.entry, tables.lex_docs
    columns = [
        docs.c.chunk_id,
        *(entry.c[field] for field in sorted((fetched | FETCH_RIDE | {"entry_id"}) - {"content", "vid"})),
    ]
    kinds = kind_membership(entry)
    per_chunk = max(1, membership_budget - scope.pushdown.binds - kinds.binds)
    owner: dict[ChunkId, EntryId] = {}
    rows: dict[EntryId, RowMapping] = {}
    found: list[RowMapping] = []
    for epochs, chunk in live_chunks(live, [chunk_id for chunk_id, _ in ranking], per_chunk):
        stmt = (
            select(*columns)
            .select_from(docs.join(entry, entry.c.entry_id == docs.c.entry_id))
            .where(
                membership(docs.c.epoch, epochs, profile),
                membership(docs.c.chunk_id, chunk, profile),
                entry.c.encoded,
                kinds.predicate,
                *scope.pushdown.terms,
            )
        )
        found.extend((await session.execute(stmt)).mappings())
    verdicts, completed = await scope.judge(executor, found, deadline)
    for mapping in found:
        entry_id = mapping["entry_id"]
        if entry_id not in rows and not (
            scope.admits(mapping, verdicts[entry_id]) and (view is None or view.holds(mapping, view.need))
        ):
            continue
        owner[mapping["chunk_id"]] = entry_id
        rows.setdefault(entry_id, mapping)
    hits: dict[EntryId, _Hit] = {}
    for chunk_id, score in ranking:  # already best first
        entry_id = owner.get(chunk_id)
        if entry_id is None:
            continue
        hits.setdefault(entry_id, _Hit(score, [])).chunks.append((ChunkPart(PartKind.indexed, chunk_id), score))
    return hits, {entry_id: rows[entry_id] for entry_id in hits}, completed


# ---------------------------------------------------------------------------
# The vector leg — one in-engine statement, the scope inside it
# ---------------------------------------------------------------------------


async def _vector_leg(
    session: AsyncSession,
    tables: VFSTables,
    dialect_name: str,
    vector: VectorLeg,
    depth: int,
    allow: Sequence[int] | None,
    limit: int,
    fetched: frozenset[str],
    scope: _Gates,
    profile: DialectProfile,
    membership_budget: int,
    executor: Executor,
    deadline: Deadline,
    view: Visibility | None = None,
) -> tuple[dict[EntryId, _Hit], dict[EntryId, RowMapping], bool]:
    """The *depth* nearest chunks by cosine, resolved to admitted entries and MaxP'd.

    One statement shape on every dialect: the chunk table joined to its entry, ``embedding IS NOT NULL`` and the kind
    and pushdown predicates (the liveness term rides in the pushdown) inside, ordered by the engine's cosine distance
    then chunk id, limited, so a sort the index does not serve keeps its bound. On a mount whose tier is ``native_ann``
    the wide rung of a caller with no visibility clause is instead read by the distance alone with the edge's ties kept
    and ordered outside (:func:`~vfs.storage.backends.database.distance.nearest`), so the index serves it on every
    version. A narrow allow-list runs it once per id chunk and merges the lists client-side (a per-chunk top-k is not
    the union's, so every chunk's list is kept whole); a wide scope runs it once, gates the rows it fetched, and deepens
    once when the gate leaves fewer entries than asked. Scores are similarities (``1 - distance``), best first. Under a
    partial *view* a wide read on an engine that fences the visible set (the profile's ``range_fence``) joins it once,
    the set computed before any chunk is ranked; otherwise each statement runs once per visibility clause — the
    distance is computed only on rows a clause admits — and the lists merge by distance. On Postgres the joined set
    is misestimated and the planner sorts every chunk before the join, so it keeps the clauses. Each ranked set is
    judged against the gates in one hop, and the flag says whether every hop judged all its entries before the wall.
    """
    chunks, entry = tables.chunks, tables.entry
    if vector.prelude is not None:
        await session.execute(text(vector.prelude))
    distance = cosine_distance(dialect_name, chunks.c.embedding, vector.query).label("distance")
    columns = [
        chunks.c.id.label("chunk_id"),
        distance,
        *(entry.c[field] for field in sorted((fetched | FETCH_RIDE | {"entry_id"}) - {"content", "vid"})),
    ]
    kinds = kind_membership(entry)
    narrow = allow is not None and len(allow) <= SCOPE_ID_BUDGET
    # Where the engine fences the visible set, a wide partial read joins it once; elsewhere a
    # planner may sort every chunk before the join, so each clause keeps its own bounded sort.
    visible = None if view is None or narrow or profile.range_fence is None else view.entries()
    source = chunks.join(entry, entry.c.entry_id == chunks.c.entry_id)
    if visible is not None:
        on_visible = pinned_join(visible, entry, entry.c.entry_id == visible.c.entry_id, profile)
        source = on_visible.join(chunks, chunks.c.entry_id == entry.c.entry_id)
    base = (
        select(*columns)
        .select_from(source)
        .where(
            chunks.c.embedding.isnot(None),
            entry.c.chunked,
            kinds.predicate,
            *scope.pushdown.terms,
        )
    )
    window_of = partial(nearest, distance=distance, chunk_id=chunks.c.id, approximate=False)
    clauses: list[Clause] | None = None if view is None or visible is not None else view.clauses()
    statements = [base] if clauses is None else [base.where(clause.predicate) for clause in clauses]
    # The index's shape only where the index serves the read; a clause or an allow-list keeps a bounded sort.
    walked = vector.tier == "native_ann" and visible is None and clauses is None
    spend = max((clause.binds for clause in clauses or ()), default=0)

    verdicts: dict[EntryId, int | None] = {}

    def passes(mapping: RowMapping) -> bool:
        return scope.admits(mapping, verdicts[mapping["entry_id"]]) and (view is None or view.holds(mapping, view.need))

    ranked: list[RowMapping] = []
    finished = True
    if narrow:
        assert allow is not None
        per_chunk = max(1, membership_budget - scope.pushdown.binds - kinds.binds - spend)
        for ids in chunked(list(allow), per_chunk):
            for statement in statements:
                stmt = window_of(statement.where(membership(entry.c.id, ids, profile)), window=depth)
                ranked.extend((await session.execute(stmt)).mappings().all())
        ranked = _nearest(ranked, depth)
        verdicts, finished = await scope.judge(executor, ranked, deadline)
    else:
        window = depth
        for _probe in range(2):
            lists = [
                list((await session.execute(window_of(statement, window=window, approximate=walked))).mappings().all())
                for statement in statements
            ]
            ranked = _nearest([mapping for found in lists for mapping in found], window)
            verdicts, completed = await scope.judge(executor, ranked, deadline)
            finished = finished and completed
            admitted = {mapping["entry_id"] for mapping in ranked if passes(mapping)}
            if len(admitted) >= limit or all(len(found) < window for found in lists):
                break
            window *= PROBE_DEEPEN
    hits: dict[EntryId, _Hit] = {}
    rows: dict[EntryId, RowMapping] = {}
    for mapping in ranked:
        entry_id = mapping["entry_id"]
        if entry_id not in rows and not passes(mapping):
            continue
        similarity = 1.0 - float(mapping["distance"])
        rows.setdefault(entry_id, mapping)
        part = ChunkPart(PartKind.indexed, mapping["chunk_id"])
        hits.setdefault(entry_id, _Hit(similarity, [])).chunks.append((part, similarity))
    return hits, rows, finished


def _nearest(rows: Sequence[RowMapping], depth: int) -> list[RowMapping]:
    """The *depth* nearest rows with finite distance, each chunk once, by distance then chunk id."""
    unique = {
        mapping["chunk_id"]: mapping
        for mapping in rows
        if (dist := mapping["distance"]) is not None and not math.isnan(float(dist))
    }
    return sorted(unique.values(), key=lambda mapping: (mapping["distance"], mapping["chunk_id"]))[:depth]


# ---------------------------------------------------------------------------
# The overlay — words or live bodies as query-time blocks
# ---------------------------------------------------------------------------


async def _overlay(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    executor: Executor,
    admitted: Sequence[RowMapping],
    terms: Sequence[str],
    stats: TermStatistics,
    deadline: Deadline,
) -> tuple[dict[EntryId, _Hit], bool]:
    """The admitted ``NOT encoded`` rows scored on the epoch's scale, and whether all were counted.

    The rows are taken in ``CONTENT_BYTE_BUDGET`` batches metered by
    stored size, sequentially. A batch's words are read first and
    counted, each chunk a document; then the bodies of the entries that
    have none are fetched and counted, each a document whole. The
    deadline is consulted before each of the two reads and cut again at
    worker start inside each kernel hop, so what a batch read is all that
    is resident and none of it outlives the batch. Words whose bytes are
    damaged cost a body read: the batch is counted from its bodies.

    The documents are numbered in the order they are counted, from 1
    because the codec's first id is one past zero, and each names its
    entry. An entry takes its best document's score. Every document that
    matched is ranked, so one long file's chunks leave no other out.

    A term the epoch never saw — a word first written since the last
    rebuild, or every term of a never-indexed store — takes its idf from
    the overlay itself (its document frequency there, over the epoch's
    corpus size plus the documents counted); with no epoch at all the
    overlay is the corpus, mean length included. A wall reached before or
    inside a batch stops there: what was counted so far is scored, the
    rest are absent, and the flag says so.

    Hits only come back, and no text. A document counted from words is a
    chunk of its entry, named by its place in the body, and one counted
    from a body is that body whole. The text of an entry that answers is
    a second read of its live body (:func:`_overlay_bodies`), cut again
    there (:func:`_pending_pieces`), so a write landing between the count
    and that read answers whole, from the newer body. An entry with words
    is ranked by the text its row names, so a body altered behind the
    store changes its region and not its rank.
    """
    if not admitted:
        return {}, True
    counted = _OverlayCount([[] for _ in terms], 0, 0)
    owners: list[tuple[EntryId, ChunkPart]] = []
    completed = True
    for batch in byte_chunked(admitted, stored_size, CONTENT_BYTE_BUDGET):
        if deadline.expired():
            completed = False
            break
        held = await words_for_entries(session, tables, profile, membership_budget, batch)
        rows: list[WordsRow] = []
        worded: list[tuple[EntryId, ChunkPart]] = []
        for entry_id, words in held.items():
            rows.append(WordsRow(len(owners) + len(worded) + 1, *words))
            worded.extend((entry_id, ChunkPart(PartKind.pending, place)) for place in range(words.chunks))
        outcome = await call_offloaded(executor, partial(_count_words, rows, terms, deadline)) if rows else None
        if outcome is None:
            held = {}
        else:
            owners.extend(worded)
            counted = counted.plus(outcome)
            if not outcome.completed:
                completed = False
                break
        bare = [mapping["entry_id"] for mapping in batch if mapping["entry_id"] not in held]
        if not bare:
            continue
        if deadline.expired():
            completed = False
            break
        bodies = await content_for_entries(session, tables, profile, membership_budget, bare)
        present = [entry_id for entry_id in bare if entry_id in bodies]
        docs = [(at, _text(bodies[entry_id])) for at, entry_id in enumerate(present, len(owners) + 1)]
        outcome = await call_offloaded(executor, partial(_count_overlay, docs, terms, deadline))
        owners.extend((entry_id, _WHOLE) for entry_id in present)
        counted = counted.plus(outcome)
        if not outcome.completed:
            completed = False
            break
    return await call_offloaded(executor, partial(_overlay_hits, counted, owners, terms, stats)), completed


def _count_words(rows: Sequence[WordsRow], terms: Sequence[str], deadline: Deadline) -> OverlayPostings | None:
    """One batch's words through the engine's kernel, or ``None`` when a row's bytes are damaged."""
    try:
        return overlay_words(rows, terms, budget=deadline.remaining())
    except ValueError:
        return None


def _count_overlay(docs: Sequence[tuple[int, str]], terms: Sequence[str], deadline: Deadline) -> OverlayPostings:
    """One batch's bodies through the engine's kernel, the budget cut at worker start so queue time shortens it."""
    return overlay_postings(docs, terms, budget=deadline.remaining())


async def _overlay_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[EntryId],
) -> dict[EntryId, Body]:
    """The live bodies of the overlay entries in the ordered answer, as read, for their regions.

    The caller passes at most its ``limit`` of them; no statement runs
    when no overlay entry answers.
    """
    if not entry_ids:
        return {}
    return await content_for_entries(session, tables, profile, membership_budget, entry_ids)


def _pending_pieces(
    bodies: Mapping[EntryId, Body], asked: Mapping[EntryId, _PendingEntry], deadline: Deadline
) -> _PendingTexts:
    """The texts of the *asked* entries' *bodies*, each cut again where its words name it — the offloaded CPU.

    The words of a fresh row are counted over the chunks of the plain
    splitter, so the same split of the same text finds the text of a
    place. A body that does not hash to what the words name, or that has
    no chunk at a place, is not cut: its scores were earned on another
    text. The deadline is consulted before each cut.
    """
    texts: dict[EntryId, str] = {}
    pieces: dict[tuple[EntryId, ChunkPart], _Piece] = {}
    uncut: list[EntryId] = []
    completed = True
    for entry_id, (content_hash, places) in asked.items():
        body = bodies[entry_id]
        texts[entry_id] = _text(body)
        if not places:
            continue
        reached = not deadline.expired()
        completed = completed and reached
        named = reached and content_digest(body) == content_hash
        held = chunk_pieces(texts[entry_id]) if named else []
        if max(places) >= len(held):
            uncut.append(entry_id)
            continue
        pieces.update({(entry_id, ChunkPart(PartKind.pending, place)): _Piece(*held[place]) for place in places})
    return _PendingTexts(texts, pieces, uncut, completed)


async def _resplit_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[EntryId],
    view: Visibility | None,
) -> dict[EntryId, str]:
    """The live bodies of the answer's entries whose ranked chunks are gone, each a row *view* admits where it sits.

    At most the answer's entries, one read per membership chunk, none when no chunk is gone. An entry
    purged, holding no text, or moved out of the view is absent, and the caller redrives.
    """
    entry, content = tables.entry, tables.content
    body = cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content
    columns = [entry.c.entry_id, body, entry.c.path, *(entry.c[name] for name in sorted(RIGHTS_FIELDS))]
    out: dict[EntryId, str] = {}
    for chunk in chunked(list(entry_ids), membership_budget):
        stmt = select(*columns).select_from(tables.content_joined()).where(membership(entry.c.entry_id, chunk, profile))
        found = (await session.execute(stmt)).mappings()
        # A body that is missing or empty holds no text: absent, as a purged entry is.
        kept = [m for m in found if m["content"] and (view is None or view.holds(m, view.need))]
        out.update({m["entry_id"]: _text(m["content"]) for m in kept})
    return out


def _text(body: Body) -> str:
    """*body* as text, each byte that is not UTF-8 replaced: one damaged row must not end the call."""
    return body if isinstance(body, str) else body.decode("utf-8", "replace")


def _overlay_hits(
    counted: _OverlayCount, owners: Sequence[tuple[EntryId, ChunkPart]], terms: Sequence[str], stats: TermStatistics
) -> dict[EntryId, _Hit]:
    """Each entry that matched, by its best document's score, with every document of it that did — the offloaded CPU.

    *owners* names each document's entry, and the part of it the document is.
    """
    blocks, idfs, avg_dl = _overlay_blocks(counted, terms, stats)
    hits: dict[EntryId, _Hit] = {}
    for doc_id, score in score_blocks(blocks, idfs, avg_dl, len(owners)):  # best first
        entry_id, part = owners[doc_id - 1]
        hits.setdefault(entry_id, _Hit(score, [])).chunks.append((part, score))
    return hits


def _overlay_blocks(
    counted: _OverlayCount, terms: Sequence[str], stats: TermStatistics
) -> tuple[list[ScoreBlock], list[float], float]:
    """Every query term's counted postings as blocks, with the idfs and mean
    length they score under.

    The codec needs increasing ids within a block, so each term's postings
    are sorted by doc id once before paging. The statistics count the
    documents the kernels reached: a document a wall left uncounted is in
    neither ``n_docs`` nor the mean length.
    """
    n_docs = stats.n_docs + counted.reached
    avg_dl = stats.avg_dl if stats.n_docs else (counted.total_dl / counted.reached if counted.reached else 0.0)
    idfs = [
        stats.terms[term].idf if term in stats.terms else idf(len(counted.postings[position]), n_docs)
        for position, term in enumerate(terms)
    ]
    blocks: list[ScoreBlock] = []
    for position, postings in enumerate(counted.postings):
        for page in chunked(sorted(postings), BLOCK_SIZE):
            ids, tfs, dls = zip(*page, strict=True)
            bound = max(term_weight(tf, dl, avg_dl, idfs[position]) for tf, dl in zip(tfs, dls, strict=True))
            blocks.append(ScoreBlock(position, bound, *encode_block(ids, tfs, dls)))
    return blocks, idfs, avg_dl


# ---------------------------------------------------------------------------
# Assembly — normalise, order, observe
# ---------------------------------------------------------------------------


class _Fused(NamedTuple):
    """The fused entry scores and, per entry, its parts ``(part, fused score)`` best first."""

    entries: dict[EntryId, float]
    chunks: dict[EntryId, list[tuple[ChunkPart, float]]]


def _fuse(ranker: Ranker, lexical: dict[EntryId, _Hit], vector: dict[EntryId, _Hit]) -> _Fused:
    """Normalise each leg by its own law, fuse entries, then fuse each entry's chunks the same way.

    BM25 is min-max scaled over the lexical candidate union — chunks by
    the entries' range, so no chunk outranks its own entry — and cosine
    by its theoretical range. A leg with no hits is absent, and the
    fusion's weights renormalise over the legs present; an entry the
    fusion did not score (its only leg carries no weight) is dropped
    with its chunks. Chunk keys are ``(entry, part)``: a pending chunk's
    place and a whole document name a part of one entry only.
    """
    legs: dict[str, dict[EntryId, float]] = {}
    chunk_legs: dict[str, dict[tuple[EntryId, ChunkPart], float]] = {}
    if lexical:
        raw = {entry_id: hit.score for entry_id, hit in lexical.items()}
        low, high = min(raw.values()), max(raw.values())
        span = high - low
        legs["lexical"] = min_max(raw)
        chunk_legs["lexical"] = {
            (entry_id, part): (1.0 if span == 0.0 else max(0.0, (score - low) / span))
            for entry_id, hit in lexical.items()
            for part, score in hit.chunks
        }
    if vector:
        legs["vector"] = {entry_id: unit_cosine(hit.score) for entry_id, hit in vector.items()}
        chunk_legs["vector"] = {
            (entry_id, part): unit_cosine(score) for entry_id, hit in vector.items() for part, score in hit.chunks
        }
    entries = ranker.fusion.fuse(legs)
    fused_chunks = ranker.fusion.fuse(chunk_legs)
    chunks: dict[EntryId, list[tuple[ChunkPart, float]]] = {entry_id: [] for entry_id in entries}
    for (entry_id, part), score in fused_chunks.items():
        if entry_id in chunks:
            chunks[entry_id].append((part, score))
    for scored in chunks.values():
        scored.sort(key=lambda item: (-item[1], item[0]))
    return _Fused(entries, chunks)


def _order(scores: dict[EntryId, float], rows: dict[EntryId, RowMapping]) -> list[tuple[EntryId, float]]:
    """Entries by fused score, then path: min-max over the union, rounded — the unit scale every answer keeps."""
    scaled = {entry_id: round(score, SCORE_DECIMALS) for entry_id, score in min_max(scores).items()}
    return sorted(scaled.items(), key=lambda item: (-item[1], rows[item[0]]["path"]))


def _answered(
    fused: _Fused, ordered: Sequence[tuple[EntryId, float]], per_entry: int | None, total: int
) -> dict[EntryId, _Answered]:
    """The *ordered* entries with the chunks the answer carries of each: *per_entry* at most, *total* in all.

    A chunk is shown on the scale of its entry's score. The best chunk may
    show less than the entry: the entry's score can come from its words in
    one chunk and its meaning in another, and signals and a fusion by rank
    raise the entry alone. The cut is made on the shown scores, before any
    text is read.
    """
    shown: list[_Answered] = []
    for entry_id, score in ordered:
        best = fused.entries[entry_id]
        ratio = score / best if best else 0.0
        ranked = fused.chunks[entry_id]
        held = [(part, round(raw * ratio, SCORE_DECIMALS)) for part, raw in ranked[:per_entry]]
        shown.append(_Answered(score, held, len(ranked)))
    kept = chunks_within([[raw for _, raw in entry.chunks] for entry in shown], total)
    return {
        entry_id: entry._replace(chunks=entry.chunks[:count])
        for (entry_id, _), entry, count in zip(ordered, shown, kept, strict=True)
    }


async def _chunk_texts(
    session: AsyncSession,
    tables: VFSTables,
    chunk_ids: Sequence[ChunkId],
    profile: DialectProfile,
    membership_budget: int,
) -> dict[ChunkId, _Piece]:
    """The winning chunks' text and line bounds — only what the answer carries."""
    chunks = tables.chunks
    out: dict[ChunkId, _Piece] = {}
    for page in chunked(sorted(chunk_ids), membership_budget):
        stmt = select(chunks.c.id, chunks.c.content, chunks.c.line_start, chunks.c.line_end).where(
            membership(chunks.c.id, page, profile)
        )
        out.update({chunk_id: _Piece(*piece) for chunk_id, *piece in await session.execute(stmt)})
    return out


def _observe(
    mapping: RowMapping,
    held: _Answered,
    sources: _Sources,
    projected: tuple[str, ...],
    mask: frozenset[str],
    mint: VidMint,
) -> SearchHit:
    """One entry row with the chunks the answer carries of it as its ``regions``, best first.

    Every region carries its preview, cut from text already in hand: a
    chunk's own row, a pending chunk's piece of its live body, or that
    body itself. An overlay entry counted from its body or not cut again,
    and an entry whose chunks are gone, answer as one whole document —
    bounds over the whole body, no ``content`` (a file is not a chunk),
    the preview alone.
    """
    values: dict[str, Any] = {field: mapping[field] for field in projected}
    values["path"] = Path._brand(mapping["path"])
    regions: list[SearchRegion] = []
    for part, score in held.chunks:
        if part.kind is PartKind.whole:
            body = sources.bodies[mapping["entry_id"]]
            start, end, content = 1, max(1, len(split_lines(body))), None
            excerpt = select_preview(body, 1, sources.terms)
        else:
            content, start, end = sources.pieces[mapping["entry_id"], part]
            excerpt = select_preview(content, start, sources.terms)
        regions.append(
            SearchRegion.model_construct(
                _fields_set=set(_SEARCH_REGION_FIELDS),
                start=start,
                end=end,
                score=score,
                content=content,
                preview=excerpt.text,
                preview_start=excerpt.start,
                preview_end=excerpt.end,
            )
        )
    values["score"] = held.score
    values["regions"] = tuple(regions)
    values["region_count"] = held.ranked
    if "vid" in mask:
        values["vid"] = vid_of(mint, mapping)
    values["populated"] = mask
    return SearchHit.model_construct(_fields_set=set(values), **{**_SEARCH_HIT_DEFAULTS, **values})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _record_wall(truncations: list[tuple[str, dict[str, Any] | None]]) -> None:
    """Note the wall once: every site that reaches it writes the same record, and the first one stands."""
    if all(reason != WALL_TIME_CAUSE for reason, _data in truncations):
        truncations.append((WALL_TIME_CAUSE, None))


def _truncation_record(reason: str, data: dict[str, Any] | None) -> ResultError:
    """One truncation cause as its record: the wall's from its one mint, any other with its data."""
    if reason == WALL_TIME_CAUSE:
        return wall_truncation(REFINE_GUIDANCE)
    detail = f"at the {reason}; {REFINE_GUIDANCE}"
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data=data)
