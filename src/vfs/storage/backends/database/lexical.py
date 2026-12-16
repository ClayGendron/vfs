"""The lexical index's storage half: path-ordered epoch build, statistics, and interval-pruned reads.

The reads are the leg's two rounds over the posting blocks
(:func:`chunk_ranking`, :func:`tail_block_statements`), the narrow rung's
scoped ordinals and chunk ids (:func:`chunk_ids_for`), and the visible
lexicon, the statistics a partial caller's leg is scored under
(:func:`visible_lexicon`).

During a full rebuild, chunks stream in ascending bytewise
``(entry.path, chunk_index)`` order from ``vfs_chunks`` alone (driven by
the entry-id slices the posting scan covered), receiving dense 1-based
``lex_ordinal`` ids so every subtree path span ``[lo, hi)`` maps to one
contiguous ordinal interval ``[ord_lo, ord_hi]``. Per-entry prefix sums
land in ``vfs_lex_entry_ranges`` so a partial caller resolves visible
``n_docs``, ``avg_dl``, and disjoint ordinal intervals in
``O(spans * log N)`` index seeks without scanning ``vfs_lex_docs``, then
prunes non-overlapping base posting blocks before fetching blobs from
``vfs_lex_postings``. Post-rebuild ``move``, moved ``restore``,
``destroy``, and delta ``refresh`` mutations record affected entry ids in
``vfs_lex_drift`` so visible statistics stay exact without renumbering
the base epoch. Delta epochs keep insertion-order ``chunk_id`` postings
until the next full rebuild folds them.

The build's CPU — tokenizing each batch, fixing the statistics, and
assembling every drained row — hops through the process's offload pool
so the loop keeps serving while it runs.
"""

from __future__ import annotations

import json
import sys
from bisect import bisect_right
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Text,
    and_,
    any_,
    bindparam,
    case,
    func,
    insert,
    literal,
    not_,
    null,
    or_,
    select,
    true,
    tuple_,
    union_all,
)
from sqlalchemy import cast as sa_cast

from vfs.authority import EVERYONE_NAME
from vfs.batching import ByteBatcher
from vfs.models.lexical import (
    BM25_B,
    BM25_K1,
    ScoreBlock,
    SummaryRow,
    count_in_intervals,
    decode_summary,
    idf,
    lexical_builder,
    score_blocks,
    select_blocks,
)
from vfs.native import extension
from vfs.offload import call_offloaded
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.dialects import chunked, upsert_constructor
from vfs.storage.backends.database.membership import live_chunks, membership
from vfs.storage.backends.database.ranges import (
    FULL_PIECES_TUPLE,
    in_materialized_spans_counted,
    in_pieces,
    open_rows,
    owner_in,
    pinned_join,
    point_rows,
)
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.grants import (
    LEVEL_RANK,
    NO_SPANS,
    GrantLevel,
    Pieces,
    RangeSet,
    Rank,
    Span,
    contains,
    normalise,
    pieces,
    posture_regions,
    subtract,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import CTE, Column, ColumnElement, FromClause, Select, Subquery, Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.lexical import LexicalBuilder
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility

# One tokenize call's content payload (chars as the byte proxy): bounds a
# hop's copy and the batch's transient token lists.
_TOKENIZE_BATCH_BYTES: Final = 4 * 1024 * 1024

# Rows per lexical insert. A doc or summary row is bounded-width and a
# block row holds at most a block's postings, so a row budget bounds bytes.
_LEXICAL_INSERT_ROWS: Final = 20_000

# Upper page size for the build's bounded chunk fetches (a page is one round trip).
_SCAN_PAGE_ROWS: Final = 4_096

# Entry slice cap per path-ordered chunk fetch so page residency stays bounded.
_PATH_PAGE_ENTRIES: Final = 1_024

_DOC_COLUMNS: Final = ("epoch", "chunk_id", "entry_id", "dl", "lex_ordinal")
_RANGE_COLUMNS: Final = (
    "epoch",
    "entry_path",
    "entry_id",
    "ord_lo",
    "ord_hi",
    "entry_dl",
    "prefix_chunks",
    "prefix_dl",
)
_DF_COLUMNS: Final = ("epoch", "term", "df", "idf", "max_weight", "blocks")
_BLOCK_COLUMNS: Final = ("epoch", "term", "block_no", "doc_count", "doc_ids", "tfs", "dls")

HEAD_BLOCKS: Final = 8
"""Blocks per term fetched in round one — a term of ≤ 1,024 postings is complete there."""

ChunkId = int
ChunkRanking = list[tuple[ChunkId, float]]


class ScopedIds(NamedTuple):
    """Allow-listed ids separated by segment numbering: base-epoch ordinals and delta-epoch chunk ids."""

    base_ordinals: list[int]
    delta_chunks: list[ChunkId]


class SegmentHit(NamedTuple):
    """One ranked posting hit: base-epoch ordinal (``is_base=True``) or delta chunk id (``is_base=False``)."""

    is_base: bool
    doc_id: int
    score: float


class TermStatistics(NamedTuple):
    """Corpus-wide BM25 inputs for a query's terms, from the live set: the base and its published deltas.

    ``slots`` holds each probed term's summary row in every live segment
    that has it, ``(epoch, row)`` in epoch order, each a term of its own to
    the scorer. ``terms`` maps each term present in any segment to its first
    slot's row with ``df`` summed over the live set; a term absent from the
    corpus is absent from both. ``n_docs`` sums every segment's count;
    ``avg_dl``, ``k1`` and ``b`` are the base's, which every slot was
    weighted under.
    """

    terms: dict[str, SummaryRow]
    n_docs: int
    avg_dl: float
    k1: float
    b: float
    slots: Mapping[str, Sequence[tuple[int, SummaryRow]]]


class Lexicon(NamedTuple):
    """A partial caller's lexical leg: visible-set statistics, pruned blocks, and ordinal intervals.

    ``base_blocks`` and ``delta_blocks`` index their term by position in
    ``idfs`` (query order with invisible terms dropped). ``base_intervals``
    are sorted, disjoint, inclusive base-epoch ``lex_ordinal`` intervals;
    ``delta_visible`` holds sorted visible delta-epoch ``chunk_id``s.
    """

    stats: TermStatistics
    base_blocks: list[ScoreBlock]
    delta_blocks: list[ScoreBlock]
    idfs: list[float]
    base_intervals: tuple[tuple[int, int], ...]
    delta_visible: list[ChunkId]
    visible_chunks: int
    drifted: bool


# ---------------------------------------------------------------------------
# Drift tracking
# ---------------------------------------------------------------------------


async def record_lex_drift(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
    *,
    epoch: int,
) -> None:
    """Idempotently record *entry_ids* in ``vfs_lex_drift`` under *epoch* (``0`` for unsealed mutations).

    Issues zero statements when *entry_ids* is empty, so mutations over
    unchunked entries pay nothing.
    """
    if not entry_ids:
        return
    unique = list(dict.fromkeys(entry_ids))
    drift = tables.lex_drift
    if profile.arbitration == "upsert":
        upsert = upsert_constructor(profile)
        for chunk in chunked(unique, max(1, membership_budget // 2)):
            rows = [{"epoch": epoch, "entry_id": entry_id} for entry_id in chunk]
            stmt = upsert(drift).values(rows).on_conflict_do_nothing(index_elements=["epoch", "entry_id"])
            await session.execute(stmt)
        return
    for chunk in chunked(unique, membership_budget):
        probe = select(drift.c.entry_id).where(drift.c.epoch == epoch, membership(drift.c.entry_id, chunk, profile))
        existing = set((await session.execute(probe)).scalars())
        missing = [{"epoch": epoch, "entry_id": entry_id} for entry_id in chunk if entry_id not in existing]
        if missing:
            await session.execute(insert(drift), missing)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


async def build_lexical_epoch(
    session: AsyncSession,
    tables: VFSTables,
    epoch: int,
    executor: Executor,
    covered: Mapping[str, str],
    membership_budget: int = 1_000,
) -> None:
    """Stream every covered chunk in ascending ``(entry.path, chunk_index)`` order and write the epoch's row sets.

    Chunks are assigned dense 1-based ``lex_ordinal`` ids fed into the
    builder, which returns each document's length for ``lex_docs`` and
    prefix-summed ``lex_entry_ranges`` as it goes; the fixed statistics
    then write ``lex_stats``, and the two drains write ``lex_df`` and
    ``lex_postings`` in term order. A rival building the same epoch
    collides on a primary key here exactly as on the postings table, and
    the caller's stale-snapshot redrive owns that.
    """
    builder = lexical_builder()
    batches = _path_ordered_batches(session, tables, covered, membership_budget)
    await _fed_path_ordered(session, tables, epoch, executor, builder, batches)
    n_docs, avg_dl = await call_offloaded(executor, builder.finish)
    stats = {"epoch": epoch, "n_docs": n_docs, "avg_dl": avg_dl, "k1": BM25_K1, "b": BM25_B}
    await session.execute(insert(tables.lex_stats), [stats])
    await _drained(session, tables, epoch, executor, builder)


async def build_lexical_delta(
    session: AsyncSession,
    tables: VFSTables,
    epoch: int,
    base: int,
    posted: Sequence[str],
    executor: Executor,
    profile: DialectProfile,
    membership_budget: int,
) -> None:
    """Write a delta's four row sets from the chunks of exactly the *posted* entries, weighted under *base*.

    The chunk ids are read by membership slices of the entry ids and sorted,
    then their content by slices of those ids in order, so the builder sees
    strictly increasing ids and no entry flag is read. Every block's bound is
    taken under the base's mean length and, per term, the base's idf where
    the base holds the term, else ``idf(df, base_n + delta_n)``: the scale
    the overlay already scores unindexed bodies on. The delta's own document
    count and mean length are its ``lex_stats`` row, under the base's ``k1``
    and ``b``.
    """
    chunks, df, stats = tables.chunks, tables.lex_df, tables.lex_stats
    ids: list[int] = []
    for entry_ids in chunked(list(posted), membership_budget):
        held = select(chunks.c.id).where(membership(chunks.c.entry_id, entry_ids, profile))
        ids.extend((await session.execute(held)).scalars())
    ids.sort()
    builder = lexical_builder()
    batches = _posted_batches(session, tables, ids, profile, membership_budget)
    fed = await _fed(session, tables, epoch, executor, builder, batches)
    base_row = select(stats.c.n_docs, stats.c.avg_dl, stats.c.k1, stats.c.b).where(stats.c.epoch == base)
    corpus = (await session.execute(base_row)).one()
    vocabulary = await call_offloaded(executor, builder.vocabulary)
    in_base: dict[str, float] = {}
    for probe in chunked([term for term, _count in vocabulary], membership_budget):
        lookup = _base_term_idfs_stmt(df, base, probe, profile)
        in_base.update((term, term_idf) for term, term_idf in await session.execute(lookup))
    idfs = [in_base[term] if term in in_base else idf(count, corpus.n_docs + fed) for term, count in vocabulary]
    n_docs, avg_dl = await call_offloaded(executor, partial(builder.finish_under, corpus.avg_dl, idfs))
    row = {"epoch": epoch, "n_docs": n_docs, "avg_dl": avg_dl, "k1": corpus.k1, "b": corpus.b}
    await session.execute(insert(stats), [row])
    await _drained(session, tables, epoch, executor, builder)


def _base_term_idfs_stmt(df: Table, base: int, probe: Sequence[str], profile: DialectProfile) -> Select[Any]:
    """Single-bind base-epoch IDF probe using the dialect's range source, or ``IN`` on the generic floor."""
    if profile.range_source == "unnest":
        terms_param = bindparam("probe_terms", list(probe), type_=ARRAY(Text))
        return select(df.c.term, df.c.idf).where(df.c.epoch == base, df.c.term == any_(terms_param))
    if profile.range_source == "json_each":
        u_rows = func.json_each(json.dumps(list(probe))).table_valued("value", name="t_ids")
        on = and_(df.c.epoch == base, df.c.term == u_rows.c.value)
        return select(df.c.term, df.c.idf).select_from(pinned_join(u_rows, df, on, profile))
    return select(df.c.term, df.c.idf).where(df.c.epoch == base, membership(df.c.term, probe, profile))


def lexical_scan_page(tables: VFSTables, entry_ids: Sequence[str]) -> Select[Any]:
    """One path-ordered slice's chunk fetch: chunk rows alone, ordered by ``(entry_id, chunk_index)``.

    Projects ``entry_id`` only on each entry's first chunk (``chunk_index == 0``) so continuation
    chunks carry ``NULL`` over the wire and inherit their owner from the preceding row in order.
    """
    chunks = tables.chunks
    owner = case((chunks.c.chunk_index == 0, chunks.c.entry_id), else_=null()).label("entry_id")
    return (
        select(chunks.c.id, owner, chunks.c.content)
        .where(chunks.c.entry_id.in_(list(entry_ids)))
        .order_by(chunks.c.entry_id, chunks.c.chunk_index)
    )


# ---------------------------------------------------------------------------
# Term statistics
# ---------------------------------------------------------------------------


async def lexical_stats(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    live: Sequence[int],
    terms: Sequence[str],
    membership_budget: int,
) -> TermStatistics:
    """Summary rows for *terms* in every segment of *live*, the base first: chunked membership probes on
    ``lex_df`` and the live set's ``lex_stats`` rows, each statement spending one budget on both lists.

    A live set whose base has no statistics row (none, or never built)
    answers zero documents; the caller decides what an empty corpus means.
    """
    df, stats = tables.lex_df, tables.lex_stats
    slots: dict[str, list[tuple[int, SummaryRow]]] = {}
    for epochs, probe in live_chunks(live, list(dict.fromkeys(terms)), membership_budget):
        columns = (df.c.epoch, df.c.term, df.c.df, df.c.idf, df.c.max_weight, df.c.blocks)
        lookup = select(*columns).where(membership(df.c.epoch, epochs, profile), membership(df.c.term, probe, profile))
        for row in await session.execute(lookup):
            summary = SummaryRow(row.term, row.df, row.idf, row.max_weight, bytes(row.blocks))
            slots.setdefault(row.term, []).append((row.epoch, summary))
    corpus: dict[int, Any] = {}
    for epochs in chunked(list(live), membership_budget):
        stmt = select(stats.c.epoch, stats.c.n_docs, stats.c.avg_dl, stats.c.k1, stats.c.b)
        rows = await session.execute(stmt.where(membership(stats.c.epoch, epochs, profile)))
        corpus.update((row.epoch, row) for row in rows)
    for held in slots.values():
        held.sort(key=lambda slot: slot[0])
    found = {term: held[0][1]._replace(df=sum(row.df for _, row in held)) for term, held in slots.items()}
    base = corpus.get(live[0]) if live else None
    if base is None:
        return TermStatistics(found, 0, 0.0, BM25_K1, BM25_B, slots)
    return TermStatistics(found, sum(row.n_docs for row in corpus.values()), base.avg_dl, base.k1, base.b, slots)


# ---------------------------------------------------------------------------
# Block reads
# ---------------------------------------------------------------------------


async def chunk_ranking(
    session: AsyncSession,
    tables: VFSTables,
    live: Sequence[int],
    stats: TermStatistics,
    present: Sequence[str],
    k: int,
    scoped: ScopedIds | None,
    profile: DialectProfile,
    membership_budget: int,
) -> list[SegmentHit]:
    """Top-``k`` hits across the base (ordinal-keyed) and delta (chunk-id-keyed) segments, never colliding ids."""
    base, deltas = live[0], live[1:]
    base_hits: list[SegmentHit] = []
    if scoped is None or scoped.base_ordinals:
        ranked = await _segment_ranking(
            session,
            tables,
            (base,),
            stats,
            present,
            k,
            None if scoped is None else scoped.base_ordinals,
            profile,
            membership_budget,
        )
        base_hits = [SegmentHit(True, doc_id, score) for doc_id, score in ranked]
    if not deltas or (scoped is not None and not scoped.delta_chunks):
        return base_hits
    delta_ranked = await _segment_ranking(
        session,
        tables,
        deltas,
        stats,
        present,
        k,
        None if scoped is None else scoped.delta_chunks,
        profile,
        membership_budget,
    )
    if not delta_ranked:
        return base_hits
    merged = base_hits + [SegmentHit(False, chunk_id, score) for chunk_id, score in delta_ranked]
    merged.sort(key=lambda hit: (-hit.score, not hit.is_base, hit.doc_id))
    return merged[:k]


async def _segment_ranking(
    session: AsyncSession,
    tables: VFSTables,
    epochs: Sequence[int],
    stats: TermStatistics,
    present: Sequence[str],
    k: int,
    candidates: Sequence[int] | None,
    profile: DialectProfile,
    membership_budget: int,
) -> ChunkRanking:
    """Two-round block fetch and BM25 ranking restricted to *epochs* (all sharing one doc-id space)."""
    epoch_set = set(epochs)
    slots = [(epoch, term) for term in present for epoch, _row in stats.slots[term] if epoch in epoch_set]
    if not slots:
        return []
    postings = tables.lex_postings
    columns = posting_columns(postings)
    slot_terms = list(dict.fromkeys(term for _epoch, term in slots))
    rows = {(epoch, term): row for term in present for epoch, row in stats.slots[term] if epoch in epoch_set}
    summaries = {slot: decode_summary(rows[slot].blocks) for slot in slots}
    idfs = [rows[slot].idf for slot in slots]
    index = {slot: position for position, slot in enumerate(slots)}

    def as_blocks(fetched: Sequence[Any]) -> list[ScoreBlock]:
        return [
            ScoreBlock(
                index[(r.epoch, r.term)],
                summaries[(r.epoch, r.term)].max_weights[r.block_no],
                bytes(r.doc_ids),
                bytes(r.tfs),
                bytes(r.dls),
            )
            for r in fetched
        ]

    blocks: list[ScoreBlock] = []
    for epoch_slice, probe in live_chunks(epochs, slot_terms, membership_budget):
        in_slots = (membership(postings.c.epoch, epoch_slice, profile), postings.c.term.in_(list(probe)))
        head = select(*columns).where(*in_slots, postings.c.block_no < HEAD_BLOCKS)
        blocks += as_blocks((await session.execute(head)).all())
    scored = score_blocks(blocks, idfs, stats.avg_dl, 10**9, candidates=candidates)
    theta = scored[k - 1][1] if len(scored) >= k else 0.0
    score_of = dict(scored)
    sorted_candidates = sorted(score_of)
    tail = [score_of[chunk] for chunk in sorted_candidates]
    overflowing = [slot for slot in slots if len(summaries[slot].first_ids) > HEAD_BLOCKS]
    selected = select_blocks([summaries[slot] for slot in overflowing], sorted_candidates, tail, theta)
    wanted = {
        slot: [no for no in competing if no >= HEAD_BLOCKS]
        for slot, competing in zip(overflowing, selected, strict=True)
    }
    for statement in tail_block_statements(postings, wanted, profile, membership_budget):
        blocks += as_blocks((await session.execute(statement)).all())
    return score_blocks(blocks, idfs, stats.avg_dl, k, candidates=candidates)


def tail_block_statements(
    postings: Table,
    wanted: Mapping[tuple[int, str], Sequence[int]],
    profile: DialectProfile,
    membership_budget: int,
) -> list[Select[Any]]:
    """The tail fetch: the statements that read the ``wanted`` blocks ((epoch, term) → block numbers) by key.

    Two spellings, chosen by the profile. Where the engine accepts a
    row-value constructor inside ``IN`` (``tuple_in``), every statement
    is ``(epoch, term, block_no) IN (triples)``, the triples chunked
    at a third of the membership budget because each binds three values, and no
    statement carries an ``OR``. Elsewhere the arms are
    ``epoch = ? AND term = ? AND block_no IN (...)``, one per slot and
    chunk of block numbers, packed into ``OR`` statements under the
    membership budget, which nets the driver's reserve; an arm over the whole live set would fetch blocks
    no slot chose.

    The tuple form exists because SQLite's planner loses rows from the OR
    form: over the postings table's ``WITHOUT ROWID`` key, once the store
    has planner statistics, a ``MULTI-INDEX OR`` whose later arm lists
    more than one block and names a term that sorts before an earlier
    arm's returns none of that arm's rows. A statement with no ``OR``
    cannot take that plan. The ranking harness driver calls this builder
    too, so the referee and the leg cannot drift apart.
    """
    columns = posting_columns(postings)
    if profile.tuple_in:
        triples = [(epoch, term, no) for (epoch, term), nos in wanted.items() for no in nos]
        key = tuple_(postings.c.epoch, postings.c.term, postings.c.block_no)
        per_statement = max(1, membership_budget // 3)
        return [select(*columns).where(key.in_(list(chunk))) for chunk in chunked(triples, per_statement)]
    arms: list[tuple[int, ColumnElement[bool]]] = []
    for (epoch, term), nos in wanted.items():
        for chunk in chunked(list(nos), max(1, membership_budget - 2)):
            arm = and_(postings.c.epoch == epoch, postings.c.term == term, postings.c.block_no.in_(list(chunk)))
            arms.append((len(chunk) + 2, arm))
    return [select(*columns).where(or_(*statement)) for statement in _packed_arms(arms, membership_budget)]


def posting_columns(postings: Table) -> tuple[Column[Any], ...]:
    """The six posting columns every block fetch projects, its slot's epoch first, in the scorer's reader's order."""
    return (postings.c.epoch, postings.c.term, postings.c.block_no, postings.c.doc_ids, postings.c.tfs, postings.c.dls)


async def chunk_ids_for(
    session: AsyncSession,
    tables: VFSTables,
    live: Sequence[int],
    doc_ids: Sequence[int],
    profile: DialectProfile,
    membership_budget: int,
) -> ScopedIds:
    """The live set's base-epoch ordinals and delta-epoch chunk ids for entries with surrogate ids *doc_ids*."""
    entry, docs = tables.entry, tables.lex_docs
    base = live[0]
    base_ordinals: list[int] = []
    delta_chunks: list[ChunkId] = []
    for epochs, chunk in live_chunks(live, list(doc_ids), membership_budget):
        stmt = (
            select(docs.c.epoch, docs.c.lex_ordinal, docs.c.chunk_id)
            .select_from(docs.join(entry, entry.c.entry_id == docs.c.entry_id))
            .where(membership(docs.c.epoch, epochs, profile), membership(entry.c.id, chunk, profile))
        )
        for row in await session.execute(stmt):
            if row.epoch == base and row.lex_ordinal is not None:
                base_ordinals.append(int(row.lex_ordinal))
            else:
                delta_chunks.append(int(row.chunk_id))
    base_ordinals.sort()
    delta_chunks.sort()
    return ScopedIds(base_ordinals, delta_chunks)


# ---------------------------------------------------------------------------
# The visible lexicon — O(spans * log N) base statistics + delta fallback
# ---------------------------------------------------------------------------


async def visible_lexicon(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    stats: TermStatistics,
    terms: Sequence[str],
    view: Visibility,
) -> Lexicon:
    """The query's BM25 inputs counted over the rows *view* admits, and the pruned blocks to score them.

    On supported dialects (SQLite and Postgres), base-epoch visible
    ``n_docs``, ``avg_dl``, and sorted disjoint ordinal intervals are
    resolved from prefix-summed ``vfs_lex_entry_ranges`` in
    ``O(spans * log N)`` index seeks (plus exact reconciliation of any
    entries in ``vfs_lex_drift``), and only base posting blocks whose
    ordinal range overlaps those intervals are fetched from
    ``vfs_lex_postings``. Delta epochs (if any) use insertion-order
    ``chunk_id`` postings via the caller's visibility predicate. On the
    generic floor, visible doc rows are resolved directly without range
    seeks. Every block's stored bound is rescaled to the visible
    ``(idf_v, avg_dl_v)`` so the scorer never prunes a winning posting.
    """
    probed = [term for term in terms if term in stats.terms]
    base, deltas = live[0], live[1:]
    if profile.range_source is None:
        return await _generic_visible_lexicon(session, tables, profile, membership_budget, live, stats, probed, view)
    base_intervals, n_base, dl_base, drifted = await _resolve_base_visible(
        session, tables, profile, membership_budget, base, view
    )
    delta_by_slot: dict[tuple[int, str], list[Any]] = {}
    n_delta, dl_delta, delta_visible = 0, 0, []
    if deltas:
        delta_terms = [t for t in probed if any(epoch != base for epoch, _ in stats.slots[t])]
        if delta_terms:
            delta_by_slot = await _all_blocks(session, tables, profile, deltas, delta_terms, membership_budget)
        n_delta, dl_delta, delta_visible = await _resolve_delta_visible(
            session, tables, profile, membership_budget, deltas, delta_by_slot, stats, delta_terms, view
        )
    n_docs = n_base + n_delta
    total_dl = dl_base + dl_delta
    avg_dl = total_dl / n_docs if n_docs else 0.0
    base_by_slot: dict[tuple[int, str], list[Any]] = {}
    base_df: dict[str, int] = {}
    if base_intervals and probed:
        base_probed = [(term, row) for term in probed for epoch, row in stats.slots[term] if epoch == base]
        if base_probed:
            base_summaries = [decode_summary(row.blocks) for _term, row in base_probed]
            selected = select_blocks(base_summaries, [], [], 0.0, visible_intervals=base_intervals)
            wanted = {(base, term): nos for (term, _row), nos in zip(base_probed, selected, strict=True) if nos}
            for stmt in tail_block_statements(tables.lex_postings, wanted, profile, membership_budget):
                for row in await session.execute(stmt):
                    base_by_slot.setdefault((row.epoch, row.term), []).append(row)
            for fetched in base_by_slot.values():
                fetched.sort(key=lambda row: row.block_no)
            df_terms = [term for term, _row in base_probed if (base, term) in base_by_slot]
            if df_terms:
                blobs = [[bytes(b.doc_ids) for b in base_by_slot[(base, term)]] for term in df_terms]
                counts = count_in_intervals(blobs, base_intervals)
                base_df = dict(zip(df_terms, counts, strict=True))
    return _assemble_lexicon(
        probed,
        stats,
        base,
        n_docs,
        avg_dl,
        base_intervals,
        base_by_slot,
        base_df,
        delta_visible,
        delta_by_slot,
        drifted=drifted,
    )


def _assemble_lexicon(
    probed: Sequence[str],
    stats: TermStatistics,
    base: int,
    n_docs: int,
    avg_dl: float,
    base_intervals: Sequence[tuple[int, int]],
    base_by_slot: Mapping[tuple[int, str], Sequence[Any]],
    base_df: Mapping[str, int],
    delta_visible: list[ChunkId],
    delta_by_slot: Mapping[tuple[int, str], Sequence[Any]],
    *,
    drifted: bool,
) -> Lexicon:
    """Combine base and delta visible document frequencies and rescale every fetched block's bound."""
    engine = extension()
    kept: dict[str, SummaryRow] = {}
    base_blocks: list[ScoreBlock] = []
    delta_blocks: list[ScoreBlock] = []
    idfs: list[float] = []
    lift = max(1.0, avg_dl / stats.avg_dl) if stats.avg_dl else 1.0
    for term in probed:
        term_base_df = base_df.get(term, 0)
        delta_slots = [(row, delta_by_slot.get((epoch, term), ())) for epoch, row in stats.slots[term] if epoch != base]
        term_delta_df = 0
        if delta_visible and delta_slots:
            held = [[bytes(b.doc_ids)] for _row, fetched in delta_slots for b in fetched]
            if held:
                term_delta_df = engine.candidate_ids(held, delta_visible, 0)[1]
        df = term_base_df + term_delta_df
        if not df:
            continue
        term_idf = idf(df, n_docs)
        first = stats.terms[term]
        kept[term] = SummaryRow(term, df, term_idf, first.max_weight * term_idf / first.idf * lift, first.blocks)
        position = len(idfs)
        idfs.append(term_idf)
        for epoch, row in stats.slots[term]:
            if epoch == base:
                fetched = base_by_slot.get((base, term), ())
                if not fetched:
                    continue
                maxima, scale = decode_summary(row.blocks).max_weights, term_idf / row.idf * lift
                base_blocks += [
                    ScoreBlock(position, maxima[b.block_no] * scale, bytes(b.doc_ids), bytes(b.tfs), bytes(b.dls))
                    for b in fetched
                ]
            else:
                fetched = delta_by_slot.get((epoch, term), ())
                maxima, scale = decode_summary(row.blocks).max_weights, term_idf / row.idf * lift
                delta_blocks += [
                    ScoreBlock(position, maxima[b.block_no] * scale, bytes(b.doc_ids), bytes(b.tfs), bytes(b.dls))
                    for b in fetched
                ]
    return Lexicon(
        TermStatistics(kept, n_docs, avg_dl, stats.k1, stats.b, {}),
        base_blocks,
        delta_blocks,
        idfs,
        tuple(base_intervals),
        delta_visible,
        n_docs,
        drifted,
    )


async def _generic_visible_lexicon(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    stats: TermStatistics,
    probed: Sequence[str],
    view: Visibility,
) -> Lexicon:
    """Generic-floor fallback for dialects without a range source: resolves base ordinals and delta chunks directly."""
    base, deltas = live[0], live[1:]
    all_by_slot = await _all_blocks(session, tables, profile, live, probed, membership_budget) if probed else {}
    base_by_slot = {key: rows for key, rows in all_by_slot.items() if key[0] == base}
    delta_by_slot = {key: rows for key, rows in all_by_slot.items() if key[0] != base}
    n_docs, total_dl = await _visible_corpus(session, tables, profile, live, view, membership_budget)
    avg_dl = total_dl / n_docs if n_docs else 0.0
    engine = extension()
    base_union: list[int] = []
    if base_by_slot:
        groups = [[bytes(b.doc_ids)] for fetched in base_by_slot.values() for b in fetched]
        cap = sum(row.df for term in probed for epoch, row in stats.slots[term] if epoch == base)
        base_union, _ = engine.candidate_ids(groups, None, cap)
    base_ords = sorted(
        await _visible_base_ordinals(session, tables, profile, membership_budget, base, base_union, view)
    )
    base_intervals = _merge_intervals((ordinal, ordinal) for ordinal in base_ords)
    base_df: dict[str, int] = {}
    if base_intervals and base_by_slot:
        df_terms = [term for term in probed if (base, term) in base_by_slot]
        if df_terms:
            blobs = [[bytes(b.doc_ids) for b in base_by_slot[(base, term)]] for term in df_terms]
            base_df = dict(zip(df_terms, count_in_intervals(blobs, base_intervals), strict=True))
    delta_visible: list[ChunkId] = []
    if deltas and delta_by_slot:
        groups = [[bytes(b.doc_ids)] for fetched in delta_by_slot.values() for b in fetched]
        cap = sum(row.df for term in probed for epoch, row in stats.slots[term] if epoch != base)
        delta_union, _ = engine.candidate_ids(groups, None, cap)
        delta_visible = sorted(
            await _visible_chunks(session, tables, profile, membership_budget, deltas, delta_union, view)
        )
    return _assemble_lexicon(
        probed,
        stats,
        base,
        n_docs,
        avg_dl,
        base_intervals,
        base_by_slot,
        base_df,
        delta_visible,
        delta_by_slot,
        drifted=True,
    )


# ---------------------------------------------------------------------------
# O(spans * log N) base-epoch range resolution and drift reconciliation
# ---------------------------------------------------------------------------


def _everyone_spans(postures: Mapping[str, GrantLevel], need: Rank, sealed: RangeSet) -> RangeSet:
    """Normalized path spans where everyone holds at least *need*, minus *sealed*."""
    by_level = posture_regions(postures)
    spans: list[Span] = []
    for level, region in by_level.items():
        if LEVEL_RANK[level] >= need and region:
            spans.extend(region)
    if not spans:
        return NO_SPANS
    merged = normalise(spans)
    return subtract(merged, sealed) if sealed else merged


def _merge_intervals(raw: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort inclusive ``(lo, hi)`` intervals and coalesce overlapping or adjacent runs."""
    ordered = sorted(raw)
    if not ordered:
        return []
    merged: list[tuple[int, int]] = [ordered[0]]
    last_lo, last_hi = ordered[0]
    for lo, hi in ordered[1:]:
        if lo <= last_hi + 1:
            if hi > last_hi:
                last_hi = hi
                merged[-1] = (last_lo, last_hi)
        else:
            last_lo, last_hi = lo, hi
            merged.append((lo, hi))
    return merged


def _interval_contains(intervals: Sequence[tuple[int, int]], lo: int, hi: int) -> bool:
    """Whether sorted disjoint *intervals* completely enclose inclusive ``[lo, hi]``."""
    idx = bisect_right(intervals, (lo, sys.maxsize)) - 1
    return idx >= 0 and intervals[idx][0] <= lo and hi <= intervals[idx][1]


def _subtract_intervals(intervals: Sequence[tuple[int, int]], cuts: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """Subtract sorted disjoint inclusive *cuts* from sorted disjoint inclusive *intervals* in one pass."""
    out: list[tuple[int, int]] = []
    j = 0
    for lo, hi in intervals:
        while j < len(cuts) and cuts[j][1] < lo:
            j += 1
        k = j
        cur = lo
        while k < len(cuts) and cuts[k][0] <= hi:
            cut_lo, cut_hi = cuts[k]
            if cut_lo > cur:
                out.append((cur, cut_lo - 1))
            cur = max(cur, cut_hi + 1)
            if cur > hi:
                break
            k += 1
        if cur <= hi:
            out.append((cur, hi))
    return out


def _open_range_arm(
    ranges: Table,
    spans_src: FromClause,
    lo_col: ColumnElement[Any],
    hi_col: ColumnElement[Any],
    base: int,
    profile: DialectProfile,
    drift_eid_type: Any,
    *,
    arm_id: int = 3,
    cte_name: str = "rng_bounds",
) -> Select[Any]:
    """Open-range prefix-sum seek over ``vfs_lex_entry_ranges``: two PK seeks per span, zero ``lex_docs`` scan."""
    r_first = ranges.alias("rf")
    r_last = ranges.alias("rl")
    if profile.target_seek == "lateral":
        first_lat = (
            select(r_first.c.ord_lo, r_first.c.entry_dl, r_first.c.prefix_dl)
            .where(r_first.c.epoch == base, r_first.c.entry_path > lo_col, r_first.c.entry_path < hi_col)
            .order_by(r_first.c.entry_path.asc())
            .limit(1)
            .lateral("f_rng")
        )
        last_lat = (
            select(r_last.c.ord_hi, r_last.c.prefix_dl)
            .where(r_last.c.epoch == base, r_last.c.entry_path > lo_col, r_last.c.entry_path < hi_col)
            .order_by(r_last.c.entry_path.desc())
            .limit(1)
            .lateral("l_rng")
        )
        return select(
            literal(arm_id).label("arm"),
            sa_cast(null(), Text).label("t1"),
            sa_cast(null(), Text).label("t2"),
            sa_cast(null(), drift_eid_type).label("eid"),
            first_lat.c.ord_lo.label("n1"),
            last_lat.c.ord_hi.label("n2"),
            (last_lat.c.prefix_dl - first_lat.c.prefix_dl + first_lat.c.entry_dl).label("n3"),
        ).select_from(spans_src.join(first_lat, true()).join(last_lat, true()))
    p_lo = (
        select(r_first.c.entry_path)
        .where(r_first.c.epoch == base, r_first.c.entry_path > lo_col, r_first.c.entry_path < hi_col)
        .order_by(r_first.c.entry_path.asc())
        .limit(1)
        .correlate(spans_src)
        .scalar_subquery()
    )
    p_hi = (
        select(r_last.c.entry_path)
        .where(r_last.c.epoch == base, r_last.c.entry_path > lo_col, r_last.c.entry_path < hi_col)
        .order_by(r_last.c.entry_path.desc())
        .limit(1)
        .correlate(spans_src)
        .scalar_subquery()
    )
    bounds_cte = (
        select(p_lo.label("p_lo"), p_hi.label("p_hi"))
        .select_from(spans_src)
        .cte(cte_name)
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )
    f_row = ranges.alias("f_row")
    l_row = ranges.alias("l_row")
    joined = pinned_join(
        pinned_join(bounds_cte, f_row, and_(f_row.c.epoch == base, f_row.c.entry_path == bounds_cte.c.p_lo), profile),
        l_row,
        and_(l_row.c.epoch == base, l_row.c.entry_path == bounds_cte.c.p_hi),
        profile,
    )
    return (
        select(
            literal(arm_id).label("arm"),
            sa_cast(null(), Text).label("t1"),
            sa_cast(null(), Text).label("t2"),
            sa_cast(null(), drift_eid_type).label("eid"),
            f_row.c.ord_lo.label("n1"),
            l_row.c.ord_hi.label("n2"),
            (l_row.c.prefix_dl - f_row.c.prefix_dl + f_row.c.entry_dl).label("n3"),
        )
        .select_from(joined)
        .where(bounds_cte.c.p_lo.isnot(None))
    )


def _base_visible_stmt(tables: VFSTables, profile: DialectProfile, base: int, view: Visibility) -> Any:
    """Single combined statement reading postures, drift, grant span seeks, and owner-floor ranges."""
    source = profile.range_source
    assert source is not None
    grants, drift, ranges, entry = tables.grants, tables.lex_drift, tables.lex_entry_ranges, tables.entry
    eid_type = drift.c.entry_id.type
    rights = view.rights
    span_pieces = rights.span_pieces()
    mat = view.materialized
    mat_rank = mat.rank_for(rights.level) if mat is not None else 0
    caller_spans = tables.caller_spans

    arms: list[Select[Any]] = [
        select(
            literal(0).label("arm"),
            sa_cast(grants.c.path_prefix, Text).label("t1"),
            sa_cast(grants.c.level, Text).label("t2"),
            sa_cast(null(), eid_type).label("eid"),
            sa_cast(null(), BigInteger).label("n1"),
            sa_cast(null(), BigInteger).label("n2"),
            sa_cast(null(), BigInteger).label("n3"),
        ).where(grants.c.principal_id == EVERYONE_NAME),
        select(
            literal(1).label("arm"),
            sa_cast(null(), Text).label("t1"),
            sa_cast(null(), Text).label("t2"),
            drift.c.entry_id.label("eid"),
            sa_cast(null(), BigInteger).label("n1"),
            sa_cast(null(), BigInteger).label("n2"),
            sa_cast(null(), BigInteger).label("n3"),
        ).where(drift.c.epoch.in_([0, base])),
    ]
    if span_pieces.points:
        if mat_rank and mat is not None:
            pt_src = (
                select(caller_spans.c.lo)
                .where(
                    caller_spans.c.principal_id == mat.principal_id,
                    caller_spans.c.stamp == mat.stamp,
                    caller_spans.c.keeps_folders == mat.keeps_folders,
                    caller_spans.c.level_rank == mat_rank,
                    caller_spans.c.kind == "pt",
                )
                .subquery("m_lex_pts")
            )
            on_pt = and_(ranges.c.epoch == base, ranges.c.entry_path == pt_src.c.lo)
            pt_join = pinned_join(pt_src, ranges, on_pt, profile)
        else:
            pt_rows, pt_val = point_rows(span_pieces.points, source, alias="l_pts")
            on_pt = and_(ranges.c.epoch == base, ranges.c.entry_path == pt_val)
            pt_join = pinned_join(pt_rows, ranges, on_pt, profile)
        arms.append(
            select(
                literal(2).label("arm"),
                sa_cast(null(), Text).label("t1"),
                sa_cast(null(), Text).label("t2"),
                sa_cast(null(), eid_type).label("eid"),
                ranges.c.ord_lo.label("n1"),
                ranges.c.ord_hi.label("n2"),
                sa_cast(ranges.c.entry_dl, BigInteger).label("n3"),
            ).select_from(pt_join)
        )
    if span_pieces.opens:
        if mat_rank and mat is not None:
            rng_src: FromClause = (
                select(caller_spans.c.lo, caller_spans.c.hi)
                .where(
                    caller_spans.c.principal_id == mat.principal_id,
                    caller_spans.c.stamp == mat.stamp,
                    caller_spans.c.keeps_folders == mat.keeps_folders,
                    caller_spans.c.level_rank == mat_rank,
                    caller_spans.c.kind == "rng",
                )
                .subquery("m_lex_rng")
            )
            lo_col: ColumnElement[Any] = rng_src.c.lo
            hi_col: ColumnElement[Any] = rng_src.c.hi
        else:
            rng_src, lo_col, hi_col = open_rows(span_pieces.opens, source)
        arms.append(_open_range_arm(ranges, rng_src, lo_col, hi_col, base, profile, eid_type))
    owner_pieces = rights.owner_road_pieces()
    if owner_pieces:
        not_in_spans: ColumnElement[bool] | None = None
        if span_pieces.points or span_pieces.opens:
            if mat_rank and mat is not None:
                in_mat, _ = in_materialized_spans_counted(
                    entry.c.path,
                    caller_spans,
                    mat,
                    mat_rank,
                    has_points=bool(span_pieces.points),
                    has_opens=bool(span_pieces.opens),
                )
                not_in_spans = not_(in_mat)
            else:
                not_in_spans = not_(in_pieces(entry.c.path, span_pieces, profile))
        grouped: dict[Pieces, list[str]] = {}
        for owner, found in owner_pieces:
            if found.points or found.opens:
                grouped.setdefault(found, []).append(owner)
        for found, group_owners in grouped.items():
            conds: list[ColumnElement[bool]] = [owner_in(entry.c.owner_id, group_owners, profile)]
            if not_in_spans is not None:
                conds.append(not_in_spans)
            if (found.points, found.opens) != FULL_PIECES_TUPLE:
                conds.append(in_pieces(entry.c.path, found, profile))
            own_join = pinned_join(
                entry, ranges, and_(ranges.c.epoch == base, ranges.c.entry_id == entry.c.entry_id), profile
            )
            arms.append(
                select(
                    literal(4).label("arm"),
                    sa_cast(entry.c.path, Text).label("t1"),
                    sa_cast(null(), Text).label("t2"),
                    ranges.c.entry_id.label("eid"),
                    ranges.c.ord_lo.label("n1"),
                    ranges.c.ord_hi.label("n2"),
                    sa_cast(ranges.c.entry_dl, BigInteger).label("n3"),
                )
                .select_from(own_join)
                .where(*conds)
            )
    return union_all(*arms)


def _extra_ranges_stmt(tables: VFSTables, profile: DialectProfile, base: int, found: Pieces) -> Any:
    """Prefix-sum range seeks for everyone-posture pieces not already covered by the caller's grants."""
    source = profile.range_source
    assert source is not None
    ranges = tables.lex_entry_ranges
    eid_type = tables.lex_drift.c.entry_id.type
    arms: list[Select[Any]] = []
    if found.points:
        pt_rows, pt_val = point_rows(found.points, source, alias="e_pts")
        on_pt = and_(ranges.c.epoch == base, ranges.c.entry_path == pt_val)
        pt_join = pinned_join(pt_rows, ranges, on_pt, profile)
        arms.append(
            select(
                literal(2).label("arm"),
                sa_cast(null(), Text).label("t1"),
                sa_cast(null(), Text).label("t2"),
                sa_cast(null(), eid_type).label("eid"),
                ranges.c.ord_lo.label("n1"),
                ranges.c.ord_hi.label("n2"),
                sa_cast(ranges.c.entry_dl, BigInteger).label("n3"),
            ).select_from(pt_join)
        )
    if found.opens:
        rng_rows, lo_col, hi_col = open_rows(found.opens, source)
        arms.append(_open_range_arm(ranges, rng_rows, lo_col, hi_col, base, profile, eid_type, cte_name="extra_bounds"))
    return arms[0] if len(arms) == 1 else union_all(*arms)


async def _resolve_base_visible(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    base: int,
    view: Visibility,
) -> tuple[list[tuple[int, int]], int, int, bool]:
    """Resolve base-epoch visible ordinal intervals, chunk count, total dl, and whether drift existed."""
    stmt = _base_visible_stmt(tables, profile, base, view)
    postures: dict[str, GrantLevel] = {}
    drifted_ids: list[str] = []
    raw_intervals: list[tuple[int, int]] = []
    owner_rows: list[tuple[str, str, int, int, int]] = []
    n_base = 0
    dl_base = 0
    for row in await session.execute(stmt):
        arm = int(row.arm)
        if arm == 0:
            postures[str(row.t1)] = row.t2
        elif arm == 1:
            drifted_ids.append(row.eid)
        elif arm in (2, 3):
            lo, hi, dl = int(row.n1), int(row.n2), int(row.n3)
            raw_intervals.append((lo, hi))
            n_base += hi - lo + 1
            dl_base += dl
        else:
            owner_rows.append((str(row.t1), row.eid, int(row.n1), int(row.n2), int(row.n3)))

    drifted_set = set(drifted_ids)
    rights = view.rights
    p_everyone = _everyone_spans(postures, rights.need, rights.sealed)
    extra = subtract(p_everyone, rights.spans) if p_everyone else NO_SPANS
    for path, eid, lo, hi, dl in owner_rows:
        if eid in drifted_set or (extra and contains(extra, path)):
            continue
        raw_intervals.append((lo, hi))
        n_base += hi - lo + 1
        dl_base += dl
    if extra:
        extra_pieces = pieces(extra)
        if extra_pieces.points or extra_pieces.opens:
            for row in await session.execute(_extra_ranges_stmt(tables, profile, base, extra_pieces)):
                lo, hi, dl = int(row.n1), int(row.n2), int(row.n3)
                raw_intervals.append((lo, hi))
                n_base += hi - lo + 1
                dl_base += dl

    intervals = _merge_intervals(raw_intervals)
    if drifted_set:
        intervals, n_base, dl_base = await _reconcile_drift(
            session, tables, profile, membership_budget, base, sorted(drifted_set), intervals, n_base, dl_base, view
        )
    return intervals, n_base, dl_base, bool(drifted_set)


async def _reconcile_drift(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    base: int,
    drifted_ids: Sequence[str],
    intervals: list[tuple[int, int]],
    n_base: int,
    dl_base: int,
    view: Visibility,
) -> tuple[list[tuple[int, int]], int, int]:
    """Subtract stale base ranges for *drifted_ids* and re-admit live base ``lex_docs`` via ``view.holds``."""
    ranges, docs, entry = tables.lex_entry_ranges, tables.lex_docs, tables.entry
    in_base: list[str] = []
    cuts: list[tuple[int, int]] = []
    for chunk in chunked(drifted_ids, membership_budget):
        stmt = select(ranges.c.entry_id, ranges.c.ord_lo, ranges.c.ord_hi, ranges.c.entry_dl).where(
            ranges.c.epoch == base, membership(ranges.c.entry_id, chunk, profile)
        )
        for row in await session.execute(stmt):
            in_base.append(row.entry_id)
            lo, hi = int(row.ord_lo), int(row.ord_hi)
            if _interval_contains(intervals, lo, hi):
                cuts.append((lo, hi))
                n_base -= hi - lo + 1
                dl_base -= int(row.entry_dl)
    if cuts:
        intervals = _subtract_intervals(intervals, sorted(cuts))
    if not in_base:
        return intervals, n_base, dl_base
    added: list[tuple[int, int]] = []
    fields = (docs.c.lex_ordinal, docs.c.dl, entry.c.path, *(entry.c[f] for f in sorted(RIGHTS_FIELDS)))
    for chunk in chunked(in_base, membership_budget):
        stmt = (
            select(*fields)
            .select_from(docs.join(entry, entry.c.entry_id == docs.c.entry_id))
            .where(docs.c.epoch == base, membership(docs.c.entry_id, chunk, profile))
        )
        for mapping in (await session.execute(stmt)).mappings():
            if view.holds(mapping, view.need) and mapping["lex_ordinal"] is not None:
                ordinal = int(mapping["lex_ordinal"])
                added.append((ordinal, ordinal))
                n_base += 1
                dl_base += int(mapping["dl"])
    if added:
        intervals = _merge_intervals([*intervals, *added])
    return intervals, n_base, dl_base


async def _resolve_delta_visible(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    deltas: Sequence[int],
    delta_by_slot: Mapping[tuple[int, str], Sequence[Any]],
    stats: TermStatistics,
    delta_terms: Sequence[str],
    view: Visibility,
) -> tuple[int, int, list[ChunkId]]:
    """Visible chunk count, total length, and sorted visible chunk ids across post-rebuild *deltas*."""
    engine = extension()
    union: list[int] = []
    if delta_by_slot:
        groups = [[bytes(b.doc_ids)] for fetched in delta_by_slot.values() for b in fetched]
        delta_set = set(deltas)
        cap = sum(row.df for term in delta_terms for epoch, row in stats.slots[term] if epoch in delta_set)
        union, _ = engine.candidate_ids(groups, None, cap)
    entries = view.entries()
    if entries is not None:
        n_delta, dl_delta, visible_set = await _visible_corpus_and_chunks(
            session, tables, profile, deltas, entries, union, membership_budget
        )
    else:
        n_delta, dl_delta = await _visible_corpus(session, tables, profile, deltas, view, membership_budget)
        visible_set = await _visible_chunks(session, tables, profile, membership_budget, deltas, union, view)
    return n_delta, dl_delta, sorted(visible_set)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _path_ordered_batches(
    session: AsyncSession, tables: VFSTables, covered: Mapping[str, str], membership_budget: int
) -> AsyncIterator[list[tuple[int, str, str, str]]]:
    """Every chunk of *covered* entries in ascending ``(entry.path, chunk_index)`` order, in byte-bounded batches."""
    ordered = sorted(covered.items(), key=lambda item: item[1])
    slice_size = max(1, min(membership_budget, _SCAN_PAGE_ROWS, _PATH_PAGE_ENTRIES))
    batcher: ByteBatcher[tuple[int, str, str, str]] = ByteBatcher(_path_doc_size, _TOKENIZE_BATCH_BYTES)
    for page in chunked(ordered, slice_size):
        by_entry: dict[str, list[tuple[int, str]]] = {entry_id: [] for entry_id, _path in page}
        current_entry: str | None = None
        for row in (await session.execute(lexical_scan_page(tables, [entry_id for entry_id, _ in page]))).all():
            if row.entry_id is not None:
                current_entry = row.entry_id
            assert current_entry is not None
            by_entry[current_entry].append((int(row.id), row.content))
        for entry_id, path in page:
            for chunk_id, content in by_entry[entry_id]:
                full = batcher.add((chunk_id, entry_id, path, content))
                if full is not None:
                    yield full
    final = batcher.flush()
    if final is not None:
        yield final


async def _posted_batches(
    session: AsyncSession, tables: VFSTables, ids: Sequence[ChunkId], profile: DialectProfile, membership_budget: int
) -> AsyncIterator[list[tuple[int, str, str]]]:
    """The chunk rows *ids* name, ascending, read by membership slices of the sorted ids, in byte-bounded batches."""
    chunks = tables.chunks
    batcher: ByteBatcher[tuple[int, str, str]] = ByteBatcher(_doc_size, _TOKENIZE_BATCH_BYTES)
    for page in chunked(ids, membership_budget):
        stmt = select(chunks.c.id, chunks.c.entry_id, chunks.c.content).where(membership(chunks.c.id, page, profile))
        for chunk_id, entry_id, content in (await session.execute(stmt.order_by(chunks.c.id))).all():
            full = batcher.add((chunk_id, entry_id, content))
            if full is not None:
                yield full
    final = batcher.flush()
    if final is not None:
        yield final


async def _fed_path_ordered(
    session: AsyncSession,
    tables: VFSTables,
    epoch: int,
    executor: Executor,
    builder: LexicalBuilder,
    batches: AsyncIterator[list[tuple[int, str, str, str]]],
) -> int:
    """Feed path-ordered chunks with dense 1-based ordinals, writing ``lex_docs`` and ``lex_entry_ranges``."""
    ordinal = 0
    cur_entry: str | None = None
    cur_path = ""
    cur_lo = 0
    cur_hi = 0
    cur_dl = 0
    running_dl = 0
    range_rows: list[tuple[int, str, str, int, int, int, int, int]] = []
    async for batch in batches:
        start = ordinal + 1
        docs = [(start + i, content) for i, (_cid, _eid, _path, content) in enumerate(batch)]
        lengths = await call_offloaded(executor, partial(builder.add_docs, docs))
        doc_rows: list[tuple[int, int, str, int, int]] = []
        for i, ((chunk_id, entry_id, path, _content), dl) in enumerate(zip(batch, lengths, strict=True)):
            doc_ord = start + i
            doc_rows.append((epoch, chunk_id, entry_id, dl, doc_ord))
            if cur_entry is None:
                cur_entry, cur_path, cur_lo, cur_hi, cur_dl = entry_id, path, doc_ord, doc_ord, dl
            elif entry_id == cur_entry:
                cur_hi = doc_ord
                cur_dl += dl
            else:
                running_dl += cur_dl
                range_rows.append((epoch, cur_path, cur_entry, cur_lo, cur_hi, cur_dl, cur_hi, running_dl))
                cur_entry, cur_path, cur_lo, cur_hi, cur_dl = entry_id, path, doc_ord, doc_ord, dl
        ordinal += len(batch)
        for page in chunked(doc_rows, _LEXICAL_INSERT_ROWS):
            await bulk_insert_tuples(session, tables.lex_docs, _DOC_COLUMNS, list(page))
        while len(range_rows) >= _LEXICAL_INSERT_ROWS:
            batch_ranges = range_rows[:_LEXICAL_INSERT_ROWS]
            await bulk_insert_tuples(session, tables.lex_entry_ranges, _RANGE_COLUMNS, batch_ranges)
            range_rows = range_rows[_LEXICAL_INSERT_ROWS:]
    if cur_entry is not None:
        running_dl += cur_dl
        range_rows.append((epoch, cur_path, cur_entry, cur_lo, cur_hi, cur_dl, cur_hi, running_dl))
    for page in chunked(range_rows, _LEXICAL_INSERT_ROWS):
        await bulk_insert_tuples(session, tables.lex_entry_ranges, _RANGE_COLUMNS, list(page))
    return ordinal


async def _fed(
    session: AsyncSession,
    tables: VFSTables,
    epoch: int,
    executor: Executor,
    builder: LexicalBuilder,
    batches: AsyncIterator[list[tuple[int, str, str]]],
) -> int:
    """Feed each delta batch to *builder* off the loop and write its doc rows under *epoch*; the documents fed."""
    fed = 0
    async for batch in batches:
        docs = [(chunk_id, content) for chunk_id, _entry_id, content in batch]
        lengths = await call_offloaded(executor, partial(builder.add_docs, docs))
        rows = [
            (epoch, chunk_id, entry_id, dl, None)
            for (chunk_id, entry_id, _content), dl in zip(batch, lengths, strict=True)
        ]
        for page in chunked(rows, _LEXICAL_INSERT_ROWS):
            await bulk_insert_tuples(session, tables.lex_docs, _DOC_COLUMNS, list(page))
        fed += len(batch)
    return fed


async def _drained(
    session: AsyncSession, tables: VFSTables, epoch: int, executor: Executor, builder: LexicalBuilder
) -> None:
    """The finished builder's summary rows, then its block rows, written under *epoch* in row-bounded inserts."""
    native: Any = builder
    drain_df = partial(native.next_df_rows, epoch, _LEXICAL_INSERT_ROWS)
    while (summaries := await call_offloaded(executor, drain_df)) is not None:
        await bulk_insert_tuples(session, tables.lex_df, _DF_COLUMNS, summaries)
    drain_blocks = partial(native.next_block_rows, epoch, _LEXICAL_INSERT_ROWS)
    while (blocks := await call_offloaded(executor, drain_blocks)) is not None:
        await bulk_insert_tuples(session, tables.lex_postings, _BLOCK_COLUMNS, blocks)


def _doc_size(doc: tuple[int, str, str]) -> int:
    """The tokenize batcher's metering: content length, chars as byte proxy."""
    _chunk_id, _entry_id, content = doc
    return len(content)


def _path_doc_size(doc: tuple[int, str, str, str]) -> int:
    """The path-ordered batcher's metering: content length, chars as byte proxy."""
    _chunk_id, _entry_id, _path, content = doc
    return len(content)


def _packed_arms(
    arms: Sequence[tuple[int, ColumnElement[bool]]], parameter_budget: int
) -> list[list[ColumnElement[bool]]]:
    """Round-two arms grouped into statements whose bind spend stays inside the budget."""
    statements: list[list[ColumnElement[bool]]] = []
    spend = 0
    for binds, arm in arms:
        if not statements or spend + binds > parameter_budget:
            statements.append([])
            spend = 0
        statements[-1].append(arm)
        spend += binds
    return statements


def _chunk_id_membership(
    column: Column[Any], chunk_ids: Sequence[ChunkId], profile: DialectProfile
) -> ColumnElement[bool]:
    """Single-bind membership predicate on integer *chunk_ids* using the dialect's range source."""
    if profile.range_source == "unnest":
        ids_param = bindparam(None, list(chunk_ids), type_=ARRAY(BigInteger))
        return column == any_(ids_param)
    u_rows = func.json_each(json.dumps(list(chunk_ids))).table_valued("value", name="u_ids")
    return column.in_(select(u_rows.c.value).select_from(u_rows))


async def _visible_corpus_and_chunks(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    live: Sequence[int],
    visible: Subquery | CTE,
    chunk_ids: Sequence[ChunkId],
    membership_budget: int,
) -> tuple[int, int, set[ChunkId]]:
    """Visible ``(chunk count, total length, visible subset of chunk_ids)`` in one CTE statement per live slice.

    The aggregate branch drives from *visible* via :func:`pinned_join` so SQLite
    seeks ``ix_vfs_lex_docs_entry`` in proportion to visible entries rather than
    scanning the whole epoch; the chunk-filter branch passes *chunk_ids* as a
    single bound array/JSON parameter and probes the same materialized CTE.
    """
    docs = tables.lex_docs
    on_agg = pinned_join(visible, docs, docs.c.entry_id == visible.c.entry_id, profile)
    on_ids = docs.join(visible, visible.c.entry_id == docs.c.entry_id)
    in_union = _chunk_id_membership(docs.c.chunk_id, chunk_ids, profile) if chunk_ids else None
    count, total = 0, 0
    kept: set[ChunkId] = set()
    slice_width = max(1, (membership_budget - 5) // 2) if in_union is not None else membership_budget
    for epochs in chunked(list(live), slice_width):
        in_live = membership(docs.c.epoch, epochs, profile)
        arm_agg = (
            select(
                literal(-1).label("cid"),
                func.count().label("n"),
                func.coalesce(func.sum(docs.c.dl), 0).label("dl"),
            )
            .select_from(on_agg)
            .where(in_live)
        )
        if in_union is not None:
            arm_ids = (
                select(docs.c.chunk_id.label("cid"), literal(0).label("n"), literal(0).label("dl"))
                .select_from(on_ids)
                .where(in_live, in_union)
            )
            for row in await session.execute(union_all(arm_agg, arm_ids)):
                if row.cid < 0:
                    count += int(row.n)
                    total += int(row.dl)
                else:
                    kept.add(int(row.cid))
        else:
            row = (await session.execute(arm_agg)).one()
            count += int(row.n)
            total += int(row.dl)
    return count, total, kept


async def _visible_corpus(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    live: Sequence[int],
    view: Visibility,
    membership_budget: int,
) -> tuple[int, int]:
    """``(chunk count, total length)`` for callers without a range CTE (empty grants or generic floor)."""
    docs, entry = tables.lex_docs, tables.entry
    aggregate = (func.count(), func.coalesce(func.sum(docs.c.dl), 0))
    joined = docs.join(entry, entry.c.entry_id == docs.c.entry_id)
    clauses = view.clauses() or []
    fields = (docs.c.chunk_id, docs.c.dl, entry.c.path, *(entry.c[field] for field in sorted(RIGHTS_FIELDS)))
    count, total, lengths = 0, 0, {}
    for epochs in chunked(list(live), membership_budget):
        in_live = membership(docs.c.epoch, epochs, profile)
        if len(clauses) == 1:
            stmt = select(*aggregate).select_from(joined).where(in_live, clauses[0].predicate)
            slice_count, slice_total = (await session.execute(stmt)).one()
            count, total = count + int(slice_count), total + int(slice_total)
        else:
            for clause in clauses:
                rows = await session.execute(select(*fields).select_from(joined).where(in_live, clause.predicate))
                lengths.update((m["chunk_id"], m["dl"]) for m in rows.mappings() if view.holds(m, view.need))
    return count + len(lengths), total + sum(lengths.values())


async def _all_blocks(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    live: Sequence[int],
    terms: Sequence[str],
    membership_budget: int,
) -> dict[tuple[int, str], list[Any]]:
    """Every block of each of *terms* in every live segment, keyed by slot, in block order."""
    postings = tables.lex_postings
    out: dict[tuple[int, str], list[Any]] = {}
    for epochs, probe in live_chunks(live, list(terms), membership_budget):
        stmt = (
            select(*posting_columns(postings))
            .where(membership(postings.c.epoch, epochs, profile), postings.c.term.in_(list(probe)))
            .order_by(postings.c.epoch, postings.c.term, postings.c.block_no)
        )
        for row in await session.execute(stmt):
            out.setdefault((row.epoch, row.term), []).append(row)
    return out


async def _visible_chunks(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    live: Sequence[int],
    chunk_ids: Sequence[ChunkId],
    view: Visibility,
) -> set[ChunkId]:
    """The *chunk_ids* whose entry the view admits, for callers without a range CTE."""
    docs, entry = tables.lex_docs, tables.entry
    vis_filter = view.row_predicate(include_directories=False)
    if vis_filter is not None and vis_filter[1] > max(0, membership_budget - 2) // 2:
        vis_filter = None
    vis_terms = (vis_filter[0],) if vis_filter is not None else ()
    vis_binds = vis_filter[1] if vis_filter is not None else 0
    room = max(2, membership_budget - vis_binds)
    visible: set[ChunkId] = set()
    for epochs, chunk in live_chunks(live, list(chunk_ids), room):
        stmt = (
            select(docs.c.chunk_id, entry.c.path, *(entry.c[field] for field in sorted(RIGHTS_FIELDS)))
            .select_from(docs.join(entry, entry.c.entry_id == docs.c.entry_id))
            .where(membership(docs.c.epoch, epochs, profile), membership(docs.c.chunk_id, chunk, profile), *vis_terms)
        )
        visible.update(m["chunk_id"] for m in (await session.execute(stmt)).mappings() if view.holds(m, view.need))
    return visible


async def _visible_base_ordinals(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    base: int,
    ordinals: Sequence[int],
    view: Visibility,
) -> set[int]:
    """The base-epoch *ordinals* whose entry the view admits, for the generic floor."""
    docs, entry = tables.lex_docs, tables.entry
    visible: set[int] = set()
    for chunk in chunked(list(ordinals), max(1, membership_budget - 1)):
        stmt = (
            select(docs.c.lex_ordinal, entry.c.path, *(entry.c[field] for field in sorted(RIGHTS_FIELDS)))
            .select_from(docs.join(entry, entry.c.entry_id == docs.c.entry_id))
            .where(docs.c.epoch == base, membership(docs.c.lex_ordinal, chunk, profile))
        )
        visible.update(
            int(m["lex_ordinal"])
            for m in (await session.execute(stmt)).mappings()
            if m["lex_ordinal"] is not None and view.holds(m, view.need)
        )
    return visible
