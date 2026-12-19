"""The lexical index's storage half: path-ordered epoch build, statistics, and interval-pruned reads.

The reads are the leg's two rounds over the posting blocks
(:func:`chunk_ranking`, :func:`tail_block_statements`), the narrow rung's
scoped ordinals and chunk ids (:func:`chunk_ids_for`), and a partial
caller's reach, the numbers its leg may score (:func:`visible_reach`).
Every caller is scored under the statistics of the whole live index
(:func:`lexical_stats`).

During a full rebuild, chunks stream in ascending bytewise
``(entry.path, chunk_index)`` order from ``vfs_chunks`` alone (driven by
the entry-id slices the posting scan covered), receiving dense 1-based
``lex_ordinal`` ids so every subtree path span maps to one contiguous
ordinal interval. Each file's first and last number land in
``vfs_lex_entry_ranges`` keyed by its path, so a partial caller's spans
resolve to intervals in two index seeks a span, and the base posting
blocks that overlap none of them are never fetched. Delta epochs keep
insertion-order ``chunk_id`` postings until the next full rebuild folds
them, and write the same range rows, which a span reads by path. A file
moved after the base was built keeps its number where its old path was;
the move records it in ``vfs_lex_drift`` under its new path
(:func:`record_moved`), and a span reads the rows inside it, so its new
place still reaches it and no other caller reads its row.

The build's CPU — tokenizing each batch, fixing the statistics, and
assembling every drained row — hops through the process's offload pool
so the loop keeps serving while it runs.
"""

from __future__ import annotations

import json
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Integer,
    Text,
    and_,
    any_,
    bindparam,
    collate,
    delete,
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
    decode_summary,
    idf,
    lexical_builder,
    score_blocks,
    select_blocks,
)
from vfs.offload import call_offloaded
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.dialects import chunked, upsert_constructor
from vfs.storage.backends.database.membership import live_chunks, membership
from vfs.storage.backends.database.ranges import (
    FULL_PIECES_TUPLE,
    in_pieces,
    in_restated_grants,
    one_of,
    open_rows,
    pinned_join,
    point_rows,
    restated_spans,
)
from vfs.storage.grants import (
    LEVEL_RANK,
    NO_SPANS,
    GrantLevel,
    Pieces,
    RangeSet,
    Rank,
    normalise,
    pieces,
    posture_regions,
    subtract,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Container, Iterable, Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import Column, ColumnElement, Delete, FromClause, Insert, Select, Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.lexical import LexicalBuilder
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.ranges import GrantsRead
    from vfs.storage.backends.database.rights import Visibility

# One tokenize call's content payload (chars as the byte proxy): bounds a
# hop's copy and the batch's transient token lists.
_TOKENIZE_BATCH_BYTES: Final = 4 * 1024 * 1024

# Rows per lexical insert. A doc or summary row is bounded-width and a
# block row holds at most a block's postings, so a row budget bounds bytes.
_LEXICAL_INSERT_ROWS: Final = 20_000

# Upper page size for the build's bounded chunk fetches (a page is one round trip).
_SCAN_PAGE_ROWS: Final = 4_096

# The entries one page of the build's path-ordered scan seeks, beside its cap of chunk rows.
_PATH_PAGE_ENTRIES: Final = 1_024


class PageKey(NamedTuple):
    """Where the build's path-ordered scan stopped: the last row's entry key, and its chunk or ``None``."""

    path: str
    generation: int
    chunk_index: int | None


_DOC_COLUMNS: Final = ("epoch", "chunk_id", "entry_id", "dl", "lex_ordinal")
_RANGE_COLUMNS: Final = ("epoch", "entry_path", "entry_id", "ord_lo", "ord_hi")
_DRIFT_KEY: Final = ("epoch", "path", "entry_id")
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


class Reach(NamedTuple):
    """The numbers a partial caller's lexical leg may score: sorted, disjoint, inclusive intervals.

    ``base`` holds ``lex_ordinal`` ranges of the base epoch, ``deltas``
    chunk-id ranges of its published deltas. Together they hold every
    number the caller may read, and perhaps some it may not.
    """

    base: tuple[tuple[int, int], ...]
    deltas: tuple[tuple[int, int], ...]

    @property
    def ordinals(self) -> int:
        """How many base numbers the intervals hold."""
        return sum(hi - lo + 1 for lo, hi in self.base)


# ---------------------------------------------------------------------------
# Files moved since the base was built
# ---------------------------------------------------------------------------


async def record_moved(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    moved: Sequence[tuple[str, str]],
) -> None:
    """Record each ``(entry_id, new path)`` as a file whose base number no longer lies where it is.

    One ``vfs_lex_drift`` row a file, unsealed (epoch ``0``) and keyed by
    its new path, in inserts of three binds a row chunked by the
    membership budget; a row already there is kept. A search reads the
    rows inside its spans, so a file moved into them is still reached by
    its old number. No statement is issued for no file, nor on the
    generic floor, whose search sends no range and so reads no row here.
    """
    rows = list(dict.fromkeys(moved))
    if not rows or profile.range_source is None:
        return
    drift, upsert = tables.lex_drift, upsert_constructor(profile)
    for chunk in chunked(rows, max(1, membership_budget // len(_DRIFT_KEY))):
        values = [{"epoch": 0, "path": path, "entry_id": entry_id} for entry_id, path in chunk]
        await session.execute(upsert(drift).values(values).on_conflict_do_nothing(index_elements=_DRIFT_KEY))


async def seal_moved(session: AsyncSession, tables: VFSTables, profile: DialectProfile, base: int | None) -> None:
    """Move the unsealed rows onto *base*, the epoch a rebuild about to start replaces, in the engine.

    A rebuild numbers every file where it then lies, so the rows written
    before it began serve only the base it replaces; those written while
    it builds stay unsealed for its publish to relabel. No row passes
    through the process, and the statements are the last of their
    transaction, so the rows they lock are held for its commit. With no
    *base* the rows are dropped.
    """
    for statement in _sealing_statements(tables.lex_drift, profile, base):
        await session.execute(statement)


def _sealing_statements(drift: Table, profile: DialectProfile, base: int | None) -> list[Delete | Insert]:
    """The statements :func:`seal_moved` issues on *profile*'s engine.

    On PostgreSQL one statement deletes the unsealed rows and inserts them
    under *base*, so a row committed meanwhile stays unsealed and is never
    dropped. On SQLite an insert and a delete run in one transaction,
    which its single writer lets no other write enter. The generic floor
    holds no row to seal.
    """
    unsealed = drift.c.epoch == 0
    if base is None or profile.range_source is None:
        return [delete(drift).where(unsealed)]
    upsert = upsert_constructor(profile)
    if profile.name == "postgresql":
        sealed = delete(drift).where(unsealed).returning(drift.c.path, drift.c.entry_id).cte("sealed")
        moved = select(literal(base), sealed.c.path, sealed.c.entry_id)
        return [upsert(drift).from_select(list(_DRIFT_KEY), moved).on_conflict_do_nothing()]
    moved = select(literal(base), drift.c.path, drift.c.entry_id).where(unsealed)
    return [upsert(drift).from_select(list(_DRIFT_KEY), moved).on_conflict_do_nothing(), delete(drift).where(unsealed)]


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


async def build_lexical_epoch(
    session: AsyncSession,
    tables: VFSTables,
    epoch: int,
    executor: Executor,
    profile: DialectProfile,
    covered: Container[str],
) -> None:
    """Stream every covered chunk in ascending ``(entry.path, chunk_index)`` order and write the epoch's row sets.

    The chunks are read joined to their entries by keyset pages in path
    order (:func:`lexical_scan_page`), and the feed keeps those of the
    *covered* entries alone, so memory holds one page and no list of
    entries is sent. Chunks are assigned dense 1-based ``lex_ordinal``
    ids fed into the builder, which returns each document's length for
    ``lex_docs``, and each entry's first and last number land in
    ``lex_entry_ranges`` as it goes; the fixed statistics then write
    ``lex_stats``, and the two drains write ``lex_df`` and
    ``lex_postings`` in term order. A rival building the same epoch
    collides on a primary key here exactly as on the postings table, and
    the caller's stale-snapshot redrive owns that.
    """
    builder = lexical_builder()
    batches = _path_ordered_batches(session, tables, profile, covered)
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
    """Write a delta's five row sets from the chunks of exactly the *posted* entries, weighted under *base*.

    The chunk ids are read with their entries' paths by membership slices
    of the entry ids and sorted; each entry's first and last chunk id
    are its ``lex_entry_ranges`` row, which a partial caller's search
    seeks by path. Their content is read by slices of those ids in order,
    so the builder sees strictly increasing ids and no entry flag is read. Every block's bound is
    taken under the base's mean length and, per term, the base's idf where
    the base holds the term, else ``idf(df, base_n + delta_n)``: the scale
    the overlay already scores unindexed bodies on. The delta's own document
    count and mean length are its ``lex_stats`` row, under the base's ``k1``
    and ``b``.
    """
    chunks, entry, df, stats = tables.chunks, tables.entry, tables.lex_df, tables.lex_stats
    ids: list[int] = []
    spans: dict[str, tuple[str, int, int]] = {}
    for entry_ids in chunked(list(posted), membership_budget):
        held = (
            select(chunks.c.id, chunks.c.entry_id, entry.c.path)
            .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
            .where(membership(chunks.c.entry_id, entry_ids, profile))
        )
        for chunk_id, entry_id, path in await session.execute(held):
            ids.append(chunk_id)
            _path, lo, hi = spans.get(entry_id, (path, chunk_id, chunk_id))
            spans[entry_id] = (path, min(lo, chunk_id), max(hi, chunk_id))
    ids.sort()
    range_rows = [(epoch, path, entry_id, lo, hi) for entry_id, (path, lo, hi) in spans.items()]
    for page in chunked(range_rows, _LEXICAL_INSERT_ROWS):
        await bulk_insert_tuples(session, tables.lex_entry_ranges, _RANGE_COLUMNS, list(page))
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


def lexical_scan_page(tables: VFSTables, profile: DialectProfile, after: PageKey | None) -> Select[Any]:
    """The build scan's next keyset page past *after*, in ``(path, name generation, chunk index)`` order.

    Entries are sought on the entry table's ``(path, name_generation)``
    key, tombstones included, and each one's chunks on the chunk key
    ``(entry_id, chunk_index)``; an entry with no chunk gives one row
    with none, so every page ends where its last row says. Where the
    engine takes a lateral subquery a page of entries is sought first and
    each one's chunks laterally, so the planner never hashes the whole
    chunk table for one page; elsewhere the entries drive the chunk key
    directly, an order every SQLite version reads with no sort. No entry
    flag is read: the feed keeps the entries the posting scan covered.
    """
    entry, chunks = tables.entry, tables.chunks
    key = tuple_(entry.c.path, entry.c.name_generation)
    since: list[ColumnElement[bool]] = []
    bound: ColumnElement[Any] | None = None
    stopped_in: int | None = None
    if after is not None:
        bound = tuple_(literal(after.path, entry.c.path.type), literal(after.generation, entry.c.name_generation.type))
        stopped_in = after.chunk_index
        since.append(key > bound if stopped_in is None else key >= bound)
    if profile.target_seek != "lateral":
        joined = entry.outerjoin(chunks, chunks.c.entry_id == entry.c.entry_id)
        rows = select(entry.c.path, entry.c.name_generation, chunks.c.chunk_index, chunks.c.id, entry.c.entry_id)
        rows = rows.add_columns(chunks.c.content).select_from(joined).where(*since)
        if bound is not None and stopped_in is not None:
            # The page starts at the entry it stopped in, so its chunks already read are passed over.
            rows = rows.where(or_(key > bound, chunks.c.chunk_index > stopped_in))
        return rows.order_by(entry.c.path, entry.c.name_generation, chunks.c.chunk_index).limit(_SCAN_PAGE_ROWS)
    entries = select(entry.c.entry_id, entry.c.path, entry.c.name_generation).where(*since)
    page = entries.order_by(entry.c.path, entry.c.name_generation).limit(_PATH_PAGE_ENTRIES).subquery("page")
    seek = select(chunks.c.id, chunks.c.chunk_index, chunks.c.content).where(chunks.c.entry_id == page.c.entry_id)
    # Its order keeps the planner from flattening the seek into a hash of the whole chunk table.
    own = seek.order_by(chunks.c.chunk_index).lateral("own")
    rows = select(page.c.path, page.c.name_generation, own.c.chunk_index, own.c.id, page.c.entry_id, own.c.content)
    rows = rows.select_from(page.outerjoin(own, true()))
    if bound is not None and stopped_in is not None:
        past = tuple_(page.c.path, page.c.name_generation) > bound
        rows = rows.where(or_(past, own.c.chunk_index > stopped_in))
    return rows.order_by(page.c.path, page.c.name_generation, own.c.chunk_index).limit(_SCAN_PAGE_ROWS)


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
    reach: Reach | None = None,
) -> list[SegmentHit]:
    """Top-``k`` hits across the base (ordinal-keyed) and delta (chunk-id-keyed) segments, never colliding ids.

    Under a partial caller's *reach* each segment reads only the blocks
    that overlap its intervals and scores only numbers inside them.
    Every caller is scored under *stats*, the whole live set's.
    """
    base, deltas = live[0], live[1:]
    base_candidates = None if scoped is None else scoped.base_ordinals
    on_base = None if reach is None else reach.base
    base_hits: list[SegmentHit] = []
    if (base_candidates is None or base_candidates) and (on_base is None or on_base):
        ranked = await _segment_ranking(
            session, tables, (base,), stats, present, k, base_candidates, profile, membership_budget, on_base
        )
        base_hits = [SegmentHit(True, doc_id, score) for doc_id, score in ranked]
    delta_candidates = None if scoped is None else scoped.delta_chunks
    on_deltas = None if reach is None else reach.deltas
    if not deltas or (delta_candidates is not None and not delta_candidates) or on_deltas == ():
        return base_hits
    delta_ranked = await _segment_ranking(
        session, tables, deltas, stats, present, k, delta_candidates, profile, membership_budget, on_deltas
    )
    if not delta_ranked:
        return base_hits
    merged = base_hits + [SegmentHit(False, chunk_id, score) for chunk_id, score in delta_ranked]
    merged.sort(key=lambda hit: (-hit.score, not hit.is_base, hit.doc_id))
    return merged[:k]


class _Slots(NamedTuple):
    """The ``(epoch, term)`` slots of one ranking, with each one's summary, decoded block summary and idf."""

    slots: list[tuple[int, str]]
    rows: dict[tuple[int, str], SummaryRow]
    summaries: dict[tuple[int, str], Any]
    idfs: list[float]

    @classmethod
    def of(cls, epochs: Sequence[int], stats: TermStatistics, present: Sequence[str]) -> _Slots:
        """Each present term's slot in each of *epochs*, in query order."""
        epoch_set = set(epochs)
        rows = {(epoch, term): row for term in present for epoch, row in stats.slots[term] if epoch in epoch_set}
        slots = list(rows)
        return cls(
            slots, rows, {slot: decode_summary(rows[slot].blocks) for slot in slots}, [rows[s].idf for s in slots]
        )

    def blocks(self, fetched: Iterable[Any]) -> list[ScoreBlock]:
        """*fetched* block rows as the scorer's blocks, each bound by its slot's stored block maximum."""
        index = {slot: position for position, slot in enumerate(self.slots)}
        return [
            ScoreBlock(
                index[(r.epoch, r.term)],
                self.summaries[(r.epoch, r.term)].max_weights[r.block_no],
                bytes(r.doc_ids),
                bytes(r.tfs),
                bytes(r.dls),
            )
            for r in fetched
        ]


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
    intervals: Sequence[tuple[int, int]] | None = None,
) -> ChunkRanking:
    """Two-round block fetch and BM25 ranking restricted to *epochs* (all sharing one doc-id space).

    Round one reads each term's first :data:`HEAD_BLOCKS` blocks, or,
    under *intervals*, its first that many blocks overlapping them, read
    by key; round two reads the blocks that can still change the top-k.
    """
    found = _Slots.of(epochs, stats, present)
    if not found.slots:
        return []
    postings = tables.lex_postings
    blocks: list[ScoreBlock] = []
    if intervals is None:
        terms = list(dict.fromkeys(term for _epoch, term in found.slots))
        head: dict[tuple[int, str], list[int]] = {slot: list(range(HEAD_BLOCKS)) for slot in found.slots}
        for epoch_slice, probe in live_chunks(epochs, terms, membership_budget):
            in_slots = (membership(postings.c.epoch, epoch_slice, profile), postings.c.term.in_(list(probe)))
            stmt = select(*posting_columns(postings)).where(*in_slots, postings.c.block_no < HEAD_BLOCKS)
            blocks += found.blocks((await session.execute(stmt)).all())
    else:
        overlapping = select_blocks(
            [found.summaries[slot] for slot in found.slots], [], [], 0.0, visible_intervals=intervals
        )
        head = {slot: nos[:HEAD_BLOCKS] for slot, nos in zip(found.slots, overlapping, strict=True) if nos}
        for stmt in tail_block_statements(postings, head, profile, membership_budget):
            blocks += found.blocks((await session.execute(stmt)).all())
    scored = score_blocks(blocks, found.idfs, stats.avg_dl, 10**9, candidates=candidates, visible_intervals=intervals)
    theta = scored[k - 1][1] if len(scored) >= k else 0.0
    score_of = dict(scored)
    sorted_candidates = sorted(score_of)
    tail = [score_of[chunk] for chunk in sorted_candidates]
    overflowing = [slot for slot in found.slots if len(found.summaries[slot].first_ids) > len(head.get(slot, ()))]
    selected = select_blocks(
        [found.summaries[slot] for slot in overflowing], sorted_candidates, tail, theta, visible_intervals=intervals
    )
    wanted = {}
    for slot, competing in zip(overflowing, selected, strict=True):
        read = set(head.get(slot, ()))
        wanted[slot] = [no for no in competing if no not in read]
    for statement in tail_block_statements(postings, wanted, profile, membership_budget):
        blocks += found.blocks((await session.execute(statement)).all())
    return score_blocks(blocks, found.idfs, stats.avg_dl, k, candidates=candidates, visible_intervals=intervals)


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
# A partial caller's reach: the numbers its lexical leg may score
# ---------------------------------------------------------------------------


async def visible_reach(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, live: Sequence[int], view: Visibility
) -> Reach | None:
    """The numbers a partial caller's lexical leg may score in the live set, or ``None`` on the generic floor.

    Each live epoch keeps one row a file in ``vfs_lex_entry_ranges``,
    keyed by its path, holding the first and last number of its chunks.
    The base numbers its chunks in path order, so each of the caller's
    spans is one interval, found by two index seeks; a delta numbers
    them by chunk id, so a span reads the delta's rows inside it. The
    regions everyone may read and the caller's own files beside its
    spans are added the same way, and so are the files whose number
    no longer lies where the file now is. The intervals may hold a
    number the caller cannot read, since every hit is judged against
    its live row before it is returned; they never miss one it can.
    The generic floor sends no range bind, so there every hit is
    judged instead and ``None`` restricts nothing.
    """
    if profile.range_source is None:
        return None
    base, deltas = live[0], live[1:]
    postures: dict[str, GrantLevel] = {}
    found: list[tuple[int, int, int]] = []
    for row in await session.execute(_reach_stmt(tables, profile, base, deltas, view)):
        if row.arm == _POSTURE_ARM:
            postures[str(row.t1)] = row.t2
        else:
            found.append((int(row.ep), int(row.n1), int(row.n2)))
    rights = view.rights
    everyone = _everyone_spans(postures, rights.need, rights.sealed)
    extra = pieces(subtract(everyone, rights.spans)) if everyone else Pieces((), ())
    beside = _beside_spans_stmt(tables, profile, base, deltas, view, extra)
    if beside is not None:
        found.extend((int(row.ep), int(row.n1), int(row.n2)) for row in await session.execute(beside))
    on_base = _merge_intervals((lo, hi) for epoch, lo, hi in found if epoch == base)
    on_deltas = _merge_intervals((lo, hi) for epoch, lo, hi in found if epoch != base)
    return Reach(tuple(on_base), tuple(on_deltas))


# The arms of the reach statements, told apart by their first column.
_POSTURE_ARM: Final = 0
_RANGE_ARM: Final = 1


def _reach_stmt(tables: VFSTables, profile: DialectProfile, base: int, deltas: Sequence[int], view: Visibility) -> Any:
    """The posture rows and the numbers of each of the caller's spans and of the files moved into them: no entry row.

    The spans are sent as pieces, or, where the caller's statements read
    its grants themselves (:attr:`~vfs.storage.backends.database.rights.Visibility.grants_read`),
    restated by the statement from the grants and never sent.
    """
    grants = tables.grants
    arms: list[Select[Any]] = [
        _arm(_POSTURE_ARM, t1=grants.c.path_prefix, t2=grants.c.level).where(grants.c.principal_id == EVERYONE_NAME),
    ]
    read = view.grants_read
    if read is not None:
        arms.extend(_restated_range_arms(tables, read, base, deltas, profile))
    else:
        arms.extend(_piece_range_arms(tables, view.rights.span_pieces(), base, deltas, profile, alias="spans"))
    return union_all(*arms)


def _beside_spans_stmt(
    tables: VFSTables, profile: DialectProfile, base: int, deltas: Sequence[int], view: Visibility, extra: Pieces
) -> Any | None:
    """The numbers of the regions everyone reads outside the caller's spans and of its own files beside them.

    The caller's own files are summed in the engine to one interval a
    folder and epoch, so the rows received follow the folders it owns
    files in, not the files. ``None`` when the caller holds neither, so
    no statement is issued.
    """
    ranges, entry = tables.lex_entry_ranges, tables.entry
    arms = _piece_range_arms(tables, extra, base, deltas, profile, alias="extra")
    rights, read = view.rights, view.grants_read
    span_pieces = rights.span_pieces()
    grouped: dict[Pieces, list[str]] = {}
    for owner, owned in rights.owner_road_pieces():
        if owned.points or owned.opens:
            grouped.setdefault(owned, []).append(owner)
    on_own = and_(ranges.c.entry_id == entry.c.entry_id, _epochs_in(ranges.c.epoch, [base, *deltas], profile))
    for owned, owners in grouped.items():
        conds: list[ColumnElement[bool]] = [one_of(entry.c.owner_id, owners, profile)]
        if read is not None:
            conds.append(not_(in_restated_grants(entry.c.path, read, profile)[0]))
        elif span_pieces.points or span_pieces.opens:
            conds.append(not_(in_pieces(entry.c.path, span_pieces, profile)))
        if (owned.points, owned.opens) != FULL_PIECES_TUPLE:
            conds.append(in_pieces(entry.c.path, owned, profile))
        owned_in = select(*_folder_columns(ranges)).select_from(pinned_join(entry, ranges, on_own, profile))
        arms.append(owned_in.where(*conds).group_by(entry.c.parent_id, ranges.c.epoch))
    if not arms:
        return None
    return arms[0] if len(arms) == 1 else union_all(*arms)


def _arm(arm: int, *, t1: ColumnElement[Any], t2: ColumnElement[Any]) -> Select[Any]:
    """A posture arm over the reach's columns, its number columns typed ``NULL``."""
    return select(
        literal(arm).label("arm"),
        sa_cast(t1, Text).label("t1"),
        sa_cast(t2, Text).label("t2"),
        sa_cast(null(), Integer).label("ep"),
        sa_cast(null(), BigInteger).label("n1"),
        sa_cast(null(), BigInteger).label("n2"),
    )


def _range_arm(at: FromClause) -> Select[Any]:
    """A range arm over the reach's columns: the epoch and the first and last numbers of *at*'s rows."""
    return select(
        literal(_RANGE_ARM).label("arm"),
        sa_cast(null(), Text).label("t1"),
        sa_cast(null(), Text).label("t2"),
        at.c.epoch.label("ep"),
        sa_cast(at.c.ord_lo, BigInteger).label("n1"),
        sa_cast(at.c.ord_hi, BigInteger).label("n2"),
    )


def _folder_columns(ranges: Table) -> tuple[ColumnElement[Any], ...]:
    """A range arm's columns for one folder's files in one epoch: their first number and their last.

    The interval may hold files of others in the folder, which the judge
    refuses; it never misses one of the folder's own.
    """
    return (
        literal(_RANGE_ARM).label("arm"),
        sa_cast(null(), Text).label("t1"),
        sa_cast(null(), Text).label("t2"),
        ranges.c.epoch.label("ep"),
        sa_cast(func.min(ranges.c.ord_lo), BigInteger).label("n1"),
        sa_cast(func.max(ranges.c.ord_hi), BigInteger).label("n2"),
    )


def _piece_range_arms(
    tables: VFSTables, found: Pieces, base: int, deltas: Sequence[int], profile: DialectProfile, *, alias: str
) -> list[Select[Any]]:
    """The numbers of *found* in every live epoch, and of each file moved into it since the base was built.

    A point is its file's row in each epoch; an open range is its first
    and last file's base numbers and the deltas' rows inside it.
    """
    source = profile.range_source
    assert source is not None
    ranges = tables.lex_entry_ranges
    live = [base, *deltas]
    arms: list[Select[Any]] = []
    if found.points:
        rows, path = point_rows(found.points, source, alias=f"{alias}_pts")
        on = and_(_epochs_in(ranges.c.epoch, live, profile), ranges.c.entry_path == path)
        arms.append(_range_arm(ranges).select_from(pinned_join(rows, ranges, on, profile)))
        arms.append(_moved_arm(tables, rows, lambda moved: moved == path, base, deltas, profile))
    if found.opens:
        rows, lo, hi = open_rows(found.opens, source)
        arms.append(_open_range_arm(ranges, rows, lo, hi, base, profile, name=f"{alias}_bounds"))
        if deltas:
            inside = and_(
                _epochs_in(ranges.c.epoch, deltas, profile), ranges.c.entry_path > lo, ranges.c.entry_path < hi
            )
            joined, at = _sought(rows, ranges, inside, ranges.c.entry_path, profile, name=f"{alias}_delta")
            arms.append(_range_arm(at).select_from(joined))
        arms.append(_moved_arm(tables, rows, lambda moved: and_(moved > lo, moved < hi), base, deltas, profile))
    return arms


def _sought(
    rows: FromClause,
    table: Table,
    within: ColumnElement[bool],
    order: ColumnElement[Any],
    profile: DialectProfile,
    *,
    name: str,
) -> tuple[FromClause, FromClause]:
    """*rows* joined to the rows of *table* each one seeks *within*, and what the join's columns are read from.

    Where the engine takes a lateral subquery the seek is one, ordered so
    the planner cannot flatten it into a scan of every row of *table*
    that it misjudges as few; elsewhere a pinned join drives it.
    """
    if profile.target_seek == "lateral":
        sought = select(table).where(within).order_by(order).lateral(name)
        return rows.join(sought, true()), sought
    return pinned_join(rows, table, within, profile), table


def _moved_arm(
    tables: VFSTables,
    rows: FromClause,
    within: Callable[[ColumnElement[Any]], ColumnElement[bool]],
    base: int,
    deltas: Sequence[int],
    profile: DialectProfile,
) -> Select[Any]:
    """The live numbers of each file moved since the base was built whose new path is *within* each of *rows*.

    The moved rows are sought by epoch and path, then each one's numbers
    by its entry id, so the rows read follow the files moved into the
    caller's paths and never those moved anywhere else.
    """
    drift, ranges = tables.lex_drift, tables.lex_entry_ranges
    at = ranges.alias("moved_at")
    into = and_(drift.c.epoch.in_([0, base]), within(drift.c.path))
    joined, moved = _sought(rows, drift, into, drift.c.path, profile, name="moved")
    on = and_(_epochs_in(at.c.epoch, [base, *deltas], profile), at.c.entry_id == moved.c.entry_id)
    return _range_arm(at).select_from(pinned_join(joined, at, on, profile))


def _open_range_arm(
    ranges: Table,
    rows: FromClause,
    lo: ColumnElement[Any],
    hi: ColumnElement[Any],
    base: int,
    profile: DialectProfile,
    *,
    name: str,
) -> Select[Any]:
    """Each open range's first file's first base number and last file's last: two index seeks a range."""
    first_at, last_at = ranges.alias("rf"), ranges.alias("rl")

    def inside(at: FromClause) -> tuple[ColumnElement[bool], ...]:
        return (at.c.epoch == base, at.c.entry_path > lo, at.c.entry_path < hi)

    if profile.target_seek == "lateral":
        first = select(first_at.c.ord_lo).where(*inside(first_at)).order_by(first_at.c.entry_path.asc()).limit(1)
        last = select(last_at.c.ord_hi).where(*inside(last_at)).order_by(last_at.c.entry_path.desc()).limit(1)
        found, ended = first.lateral(f"{name}_f"), last.lateral(f"{name}_l")
        joined = rows.join(found, true()).join(ended, true())
        return select(*_bounded_columns(base, found.c.ord_lo, ended.c.ord_hi)).select_from(joined)
    first_path = (
        select(first_at.c.entry_path)
        .where(*inside(first_at))
        .order_by(first_at.c.entry_path.asc())
        .limit(1)
        .correlate(rows)
        .scalar_subquery()
    )
    last_path = (
        select(last_at.c.entry_path)
        .where(*inside(last_at))
        .order_by(last_at.c.entry_path.desc())
        .limit(1)
        .correlate(rows)
        .scalar_subquery()
    )
    bounds = (
        select(first_path.label("p_lo"), last_path.label("p_hi"))
        .select_from(rows)
        .cte(name)
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )
    first_row, last_row = ranges.alias("f_row"), ranges.alias("l_row")
    on_first = and_(first_row.c.epoch == base, first_row.c.entry_path == bounds.c.p_lo)
    on_last = and_(last_row.c.epoch == base, last_row.c.entry_path == bounds.c.p_hi)
    joined = pinned_join(pinned_join(bounds, first_row, on_first, profile), last_row, on_last, profile)
    arm = select(*_bounded_columns(base, first_row.c.ord_lo, last_row.c.ord_hi)).select_from(joined)
    return arm.where(bounds.c.p_lo.isnot(None))


def _restated_range_arms(
    tables: VFSTables, read: GrantsRead, base: int, deltas: Sequence[int], profile: DialectProfile
) -> list[Select[Any]]:
    """The numbers of each span the statement restates from the caller's grants, and of the files moved into it.

    The spans are restated once, in a common table every arm reads.
    """
    ranges = tables.lex_entry_ranges
    restated = restated_spans(read)
    found = select(restated.c.r).cte("spans")
    lo, hi = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")

    def inside(path: ColumnElement[Any]) -> list[ColumnElement[bool]]:
        # The closed bounds lead the seek; an open end costs one row read past it.
        lower = or_(func.lower_inc(found.c.r), path > lo)
        upper = or_(func.upper_inc(found.c.r), path < hi)
        return [path >= lo, path <= hi, lower, upper]

    first_at, last_at = ranges.alias("rf"), ranges.alias("rl")
    first = (
        select(first_at.c.ord_lo)
        .where(first_at.c.epoch == base, *inside(first_at.c.entry_path))
        .order_by(first_at.c.entry_path.asc())
        .limit(1)
        .lateral("f_read")
    )
    last = (
        select(last_at.c.ord_hi)
        .where(last_at.c.epoch == base, *inside(last_at.c.entry_path))
        .order_by(last_at.c.entry_path.desc())
        .limit(1)
        .lateral("l_read")
    )
    joined = found.join(first, true()).join(last, true())
    arms = [
        select(*_bounded_columns(base, first.c.ord_lo, last.c.ord_hi)).select_from(joined),
        _moved_arm(tables, found, lambda moved: and_(*inside(moved)), base, deltas, profile),
    ]
    if deltas:
        within = and_(_epochs_in(ranges.c.epoch, deltas, profile), *inside(ranges.c.entry_path))
        joined, at = _sought(found, ranges, within, ranges.c.entry_path, profile, name="read_delta")
        arms.append(_range_arm(at).select_from(joined))
    return arms


def _bounded_columns(base: int, lo: ColumnElement[Any], hi: ColumnElement[Any]) -> tuple[ColumnElement[Any], ...]:
    """A range arm's columns for an interval of the base from *lo* to *hi*."""
    return (
        literal(_RANGE_ARM).label("arm"),
        sa_cast(null(), Text).label("t1"),
        sa_cast(null(), Text).label("t2"),
        sa_cast(literal(base), Integer).label("ep"),
        sa_cast(lo, BigInteger).label("n1"),
        sa_cast(hi, BigInteger).label("n2"),
    )


def _everyone_spans(postures: Mapping[str, GrantLevel], need: Rank, sealed: RangeSet) -> RangeSet:
    """The paths everyone holds at least *need* on, less *sealed*."""
    regions = posture_regions(postures)
    spans = [span for level, region in regions.items() if LEVEL_RANK[level] >= need for span in region]
    if not spans:
        return NO_SPANS
    merged = normalise(spans)
    return subtract(merged, sealed) if sealed else merged


def _merge_intervals(raw: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort inclusive ``(lo, hi)`` intervals and coalesce overlapping or adjacent runs."""
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(raw):
        if merged and lo <= merged[-1][1] + 1:
            if hi > merged[-1][1]:
                merged[-1] = (merged[-1][0], hi)
        else:
            merged.append((lo, hi))
    return merged


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _path_ordered_batches(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, covered: Container[str]
) -> AsyncIterator[list[tuple[int, str, str, str]]]:
    """Every chunk of *covered* entries in ascending ``(entry.path, chunk_index)`` order, in byte-bounded batches."""
    batcher: ByteBatcher[tuple[int, str, str, str]] = ByteBatcher(_path_doc_size, _TOKENIZE_BATCH_BYTES)
    after: PageKey | None = None
    while rows := (await session.execute(lexical_scan_page(tables, profile, after))).all():
        for row in rows:
            if row.id is not None and row.entry_id in covered:
                full = batcher.add((int(row.id), row.entry_id, row.path, row.content))
                if full is not None:
                    yield full
        last = rows[-1]
        after = PageKey(last.path, int(last.name_generation), last.chunk_index)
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
    run_entry, run_path, run_lo = "", "", 0
    range_rows: list[tuple[int, str, str, int, int]] = []
    async for batch in batches:
        start = ordinal + 1
        docs = [(start + i, content) for i, (_cid, _eid, _path, content) in enumerate(batch)]
        lengths = await call_offloaded(executor, partial(builder.add_docs, docs))
        doc_rows: list[tuple[int, int, str, int, int]] = []
        for doc_ord, ((chunk_id, entry_id, path, _content), dl) in enumerate(zip(batch, lengths, strict=True), start):
            doc_rows.append((epoch, chunk_id, entry_id, dl, doc_ord))
            if entry_id != run_entry:
                if run_entry:
                    range_rows.append((epoch, run_path, run_entry, run_lo, doc_ord - 1))
                run_entry, run_path, run_lo = entry_id, path, doc_ord
        ordinal += len(batch)
        for page in chunked(doc_rows, _LEXICAL_INSERT_ROWS):
            await bulk_insert_tuples(session, tables.lex_docs, _DOC_COLUMNS, list(page))
        if len(range_rows) >= _LEXICAL_INSERT_ROWS:
            await bulk_insert_tuples(session, tables.lex_entry_ranges, _RANGE_COLUMNS, range_rows)
            range_rows = []
    if run_entry:
        range_rows.append((epoch, run_path, run_entry, run_lo, ordinal))
    if range_rows:
        await bulk_insert_tuples(session, tables.lex_entry_ranges, _RANGE_COLUMNS, range_rows)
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
    column: ColumnElement[Any], chunk_ids: Sequence[ChunkId], profile: DialectProfile
) -> ColumnElement[bool]:
    """Single-bind membership predicate on integer *chunk_ids* using the dialect's range source."""
    if profile.range_source == "unnest":
        ids_param = bindparam(None, list(chunk_ids), type_=ARRAY(BigInteger))
        return column == any_(ids_param)
    u_rows = func.json_each(json.dumps(list(chunk_ids))).table_valued("value", name="u_ids")
    return column.in_(select(u_rows.c.value).select_from(u_rows))


def _epochs_in(column: ColumnElement[Any], epochs: Sequence[int], profile: DialectProfile) -> ColumnElement[bool]:
    """*column* is one of *epochs*, in one bound value however long the live set grows."""
    if len(epochs) == 1:
        return column == epochs[0]
    return _chunk_id_membership(column, epochs, profile)
