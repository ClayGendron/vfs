"""The lexical index's storage half: path-ordered epoch build, statistics, and interval-pruned reads.

The reads are the leg's two rounds over the posting blocks
(:func:`chunk_ranking`, :func:`tail_block_statements`), the narrow rung's
scoped ordinals and chunk ids (:func:`chunk_ids_for`), and a partial
caller's reach, the numbers its leg may score (:func:`visible_reach`).
Every caller is scored under the statistics of the whole live index
(:func:`lexical_stats`).

During a full rebuild, chunks stream in ascending bytewise
``(entry.path, chunk_index)`` order, read joined to their entries by
keyset pages of the path key and kept where the posting scan covered the
entry, receiving dense 1-based ``lex_ordinal`` ids so every subtree path
span maps to one contiguous ordinal interval. Each file's first and last
number land in ``vfs_lex_entry_ranges`` keyed by its path, so a partial
caller's pieces resolve to intervals by index seeks, one a path and two
a subtree, and the base posting blocks that overlap none of them are
never fetched. Delta epochs keep insertion-order ``chunk_id`` postings
until the next full rebuild folds them, and write the same range rows,
which a search reads by file. A file whose base numbers no longer say
where or what it is, moved, trashed, or indexed again by a delta, is
recorded in ``vfs_lex_drift`` under each path where that matters
(:func:`record_stale`); a search reads the rows inside each of its hulls
once, cuts their base numbers out of its intervals and adds the live
numbers of the files it may read, so a file is reached where it now is,
and its old numbers crowd no answer.

The build's CPU — tokenizing each batch, fixing the statistics, and
assembling every drained row — hops through the process's offload pool
so the loop keeps serving while it runs.
"""

from __future__ import annotations

import json
from functools import partial
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Text,
    and_,
    any_,
    bindparam,
    case,
    collate,
    delete,
    func,
    insert,
    literal,
    literal_column,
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
from vfs.ops import RUNGS
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.dialects import chunked, upsert_constructor
from vfs.storage.backends.database.membership import live_chunks, membership
from vfs.storage.backends.database.ranges import (
    FULL_PIECES_TUPLE,
    NO_PIECES,
    in_pieces,
    in_restated_grants,
    one_of,
    open_rows,
    pinned_join,
    point_rows,
    restated_hulls,
    restated_pieces,
    span_rows,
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
    from datetime import datetime

    from sqlalchemy import Column, ColumnElement, Delete, FromClause, Insert, Select, Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.lexical import LexicalBuilder
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.ranges import GrantsRead, Span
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


# The values one test of a live set of more than one epoch binds (:func:`_in_live`): its two ends and the set.
_LIVE_BINDS: Final = 3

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
    the scorer; or, where no delta is ranked, its row in the first segment
    alone. ``terms`` maps each term present in any segment to its first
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
    number the caller may read, and perhaps some it may not. The old
    numbers of a file moved, trashed or indexed again are left out, but
    a file whose new text holds no chunk keeps them until a rebuild.
    """

    base: tuple[tuple[int, int], ...]
    deltas: tuple[tuple[int, int], ...]

    @property
    def ordinals(self) -> int:
        """How many base numbers the intervals hold."""
        return sum(hi - lo + 1 for lo, hi in self.base)


# ---------------------------------------------------------------------------
# Files whose base numbers are stale
# ---------------------------------------------------------------------------


async def record_stale(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    stale: Sequence[tuple[str, str]],
) -> None:
    """Record each ``(entry_id, path)`` as a file whose base number no longer says where or what it is there.

    One ``vfs_lex_drift`` row a file and path, unsealed (epoch ``0``), in
    inserts of three binds a row chunked by the membership budget; a row
    already there is kept. A move records the file under the path it
    left and the one it took, and a delete under the path it was
    deleted at; a delta's publish records each file it posted where it
    lies (:func:`record_indexed`). A search
    reads the rows inside its spans: it cuts each file's base numbers
    where its row is, and adds the live numbers of each file it may
    read where its row is. No statement is issued for no file, nor on
    the generic floor, whose search sends no range and so reads no row
    here.
    """
    rows = list(dict.fromkeys(stale))
    if not rows or profile.range_source is None:
        return
    drift, upsert = tables.lex_drift, upsert_constructor(profile)
    for chunk in chunked(rows, max(1, membership_budget // len(_DRIFT_KEY))):
        values = [{"epoch": 0, "path": path, "entry_id": entry_id} for entry_id, path in chunk]
        await session.execute(upsert(drift).values(values).on_conflict_do_nothing(index_elements=_DRIFT_KEY))


async def record_trashed_beneath(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    roots: Sequence[str],
    at: datetime,
) -> None:
    """Record every file a delete stamped at *at* beneath the directories *roots* name, in the engine.

    One insert a chunk of roots reads the rows the delete stamped with
    each root and its time, through the trash-root key, so no row
    passes through the process; directories hold no number and are
    left out. Nothing is issued for no root, nor on the generic floor.
    """
    if not roots or profile.range_source is None:
        return
    entry, drift, upsert = tables.entry, tables.lex_drift, upsert_constructor(profile)
    for chunk in chunked(list(roots), membership_budget):
        trashed = select(literal(0), entry.c.path, entry.c.entry_id).where(
            membership(entry.c.trash_root_id, chunk, profile),
            entry.c.deleted_at == at,
            entry.c.kind != "directory",
        )
        await session.execute(upsert(drift).from_select(list(_DRIFT_KEY), trashed).on_conflict_do_nothing())


async def record_indexed(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, posted: Sequence[str]
) -> None:
    """Record each file a delta posted, chunks or none, where it lies as the delta goes live, in the engine.

    Its base numbers no longer say what it holds, so a search cuts them
    and adds the delta's. One insert a chunk of entry ids reads their
    paths through the entry key, in the publish's own transaction, so
    the record and the delta's numbers go live together, and at the
    publish's read-committed level, where a row a rival records at once
    is kept, never a serialization failure. Nothing is issued for no
    file, nor on the generic floor.
    """
    if not posted or profile.range_source is None:
        return
    entry, drift, upsert = tables.entry, tables.lex_drift, upsert_constructor(profile)
    for chunk in chunked(list(posted), membership_budget):
        indexed = select(literal(0), entry.c.path, entry.c.entry_id).where(membership(entry.c.entry_id, chunk, profile))
        await session.execute(upsert(drift).from_select(list(_DRIFT_KEY), indexed).on_conflict_do_nothing())


async def seal_stale(session: AsyncSession, tables: VFSTables, profile: DialectProfile, base: int | None) -> None:
    """Move the unsealed rows onto *base*, the epoch a rebuild about to start replaces, in the engine.

    A rebuild numbers every file where it then lies and as it then is,
    so the rows written before it began serve only the base it replaces
    and its deltas; those written while it builds stay unsealed for its
    publish to relabel. No row passes
    through the process, and the statements are the last of their
    transaction, so the rows they lock are held for its commit. With no
    *base* the rows are dropped.
    """
    for statement in _sealing_statements(tables.lex_drift, profile, base):
        await session.execute(statement)


def _sealing_statements(drift: Table, profile: DialectProfile, base: int | None) -> list[Delete | Insert]:
    """The statements :func:`seal_stale` issues on *profile*'s engine.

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
    seeks by the file once the publish records it stale
    (:func:`record_indexed`). Their content is read by slices of those ids in order,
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
    *,
    deltas: bool = True,
) -> TermStatistics:
    """Summary rows for *terms* in the segments of *live*, the base first, and the live set's corpus: two reads.

    With *deltas* every segment's row of each term is read, for a
    ranking that reads the deltas' blocks; without, each term's row in
    the first segment that holds it, its ``df`` summed over the live set
    in the engine, so the rows read follow the query's terms and not the
    passes since the rebuild. The terms are probed by chunked membership
    on the ``(term, epoch)`` key, one range of it a term. The corpus is
    one row: the base's mean length and weights, and the live set's
    document count summed in the engine. A live set whose base has no
    statistics row (none, or never built) answers zero documents; the
    caller decides what an empty corpus means.
    """
    df, stats = tables.lex_df, tables.lex_stats
    slots: dict[str, list[tuple[int, SummaryRow]]] = {}
    spent = _LIVE_BINDS if len(live) > 1 else 1
    probes = chunked(list(dict.fromkeys(terms)), max(1, membership_budget - spent)) if live else []
    for probe in probes:
        for row in await session.execute(_summary_rows(df, profile, live, probe, deltas=deltas)):
            summary = SummaryRow(row.term, row.df, row.idf, row.max_weight, bytes(row.blocks))
            slots.setdefault(row.term, []).append((row.epoch, summary))
    for held in slots.values():
        held.sort(key=lambda slot: slot[0])
    found = {term: held[0][1]._replace(df=sum(row.df for _, row in held)) for term, held in slots.items()}
    if not live:
        return TermStatistics(found, 0, 0.0, BM25_K1, BM25_B, slots)
    documents = select(func.sum(stats.c.n_docs)).where(*_in_live(stats.c.epoch, live, profile)).scalar_subquery()
    corpus = select(stats.c.avg_dl, stats.c.k1, stats.c.b, documents.label("n_docs")).where(stats.c.epoch == live[0])
    base = (await session.execute(corpus)).one_or_none()
    if base is None:
        return TermStatistics(found, 0, 0.0, BM25_K1, BM25_B, slots)
    return TermStatistics(found, int(base.n_docs), base.avg_dl, base.k1, base.b, slots)


def _summary_rows(
    df: Table, profile: DialectProfile, live: Sequence[int], probe: Sequence[str], *, deltas: bool
) -> Select[Any]:
    """The summary rows :func:`lexical_stats` reads for *probe*: every live segment's, or each term's first, summed."""
    columns = (df.c.idf, df.c.max_weight, df.c.blocks)
    in_live = _in_live(df.c.epoch, live, profile)
    if deltas:
        return select(df.c.epoch, df.c.term, df.c.df, *columns).where(membership(df.c.term, probe, profile), *in_live)
    first, total = func.min(df.c.epoch).label("first"), func.sum(df.c.df).label("total")
    held = select(df.c.term, first, total).where(membership(df.c.term, probe, profile), *in_live)
    summed = held.group_by(df.c.term).subquery("summed")
    row = df.alias("first_row")
    on = and_(row.c.epoch == summed.c.first, row.c.term == summed.c.term)
    picked = (row.c.idf, row.c.max_weight, row.c.blocks)
    return select(row.c.epoch, row.c.term, summed.c.total.label("df"), *picked).select_from(
        pinned_join(summed, row, on, profile)
    )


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

    The base numbers its chunks in path order, and keeps one row a file
    in ``vfs_lex_entry_ranges``, keyed by its path, with the first and
    last number of its chunks. Each of the caller's pieces is sought
    exactly: a path by one index seek, and a range, such as a grant's
    subtree, by two, from the first file's number in it to the last's.
    A sibling that sorts between a grant's prefix and its subtree, such
    as ``P.bak``, lends the intervals none of its numbers. The
    stale-number table holds a row for every file whose base number no
    longer says where and what the file is: moved in or out, trashed,
    or indexed again in a delta. One seek a hull, a grant's prefix up
    to its subtree's end, reads the rows inside it: each one's base
    numbers are cut out of the intervals, and each file the caller may read where its row
    says is added back by its live numbers, a delta's chunk ids where a
    delta indexed it last. The regions everyone may read and the
    caller's own files beside its spans are added the same way.

    The engine merges the intervals of each kind, so the rows received
    follow the merged runs, not the spans or the files. The intervals
    may hold a number the caller cannot read, since every hit is judged
    against its live row before it is returned; they never miss one it
    can. The generic floor sends no range bind, so there every hit is
    judged instead and ``None`` restricts nothing.
    """
    if profile.range_source is None:
        return None
    postures: dict[str, GrantLevel] = {}
    edges: list[tuple[int, int, int | None]] = []
    for row in await session.execute(_reach_stmt(tables, profile, live, view)):
        if row.k == _POSTURE:
            postures[str(row.prefix)] = RUNGS[int(row.n1)]
        else:
            edges.append((int(row.k), int(row.n1), None if row.n2 is None else int(row.n2)))
    found = _runs(edges)
    rights = view.rights
    everyone = _everyone_spans(postures, rights.need, rights.sealed)
    extra = pieces(subtract(everyone, rights.spans)) if everyone else NO_PIECES
    beside = _beside_spans_stmt(tables, profile, live, view, extra)
    if beside is not None:
        rows = await session.execute(beside)
        found.extend(_runs((int(row.k), int(row.n1), None if row.n2 is None else int(row.n2)) for row in rows))
    return _reach_of(found)


# The kinds of the reach statements' rows, told apart by their first column: a posture row, a span's
# base interval, a stale file's base numbers cut from it, a held file's base numbers, a held file's chunk ids.
_POSTURE: Final = 0
_SPANNED: Final = 1
_CUT: Final = 2
_ADDED: Final = 3
_DELTA: Final = 4

# Added to an epoch so the live set's test reads the value and is no seek of a key; spelled, so it binds nothing.
_ZERO: Final = literal_column("0", BigInteger)

# A number past every chunk's, which closes each kind's last run in the merge.
_PAST: Final = literal_column(str(2**63 - 1), BigInteger)

# One row of each kind past every number: the merge's last row of the kind, whose prior end closes its last run.
_LAST_ROWS: Final = tuple(
    select(literal_column(str(kind), BigInteger).label("k"), _PAST.label("n1"), _PAST.label("n2"))
    for kind in (1, 2, 3, 4)
)

# The posture rows' levels and their ranks, spelled in the statement text: a closed vocabulary.
_LEVEL_TEXT: Final = {level: literal_column(f"'{level}'", Text) for level in RUNGS}
_RANK_TEXT: Final = {level: literal_column(str(int(LEVEL_RANK[level])), BigInteger) for level in RUNGS}


def _reach_stmt(tables: VFSTables, profile: DialectProfile, live: Sequence[int], view: Visibility) -> Any:
    """The posture rows, and the merged numbers of the caller's spans, cut and added: no entry row.

    The spans are sent as hulls, or, where the caller's statements read
    its grants themselves (:attr:`~vfs.storage.backends.database.rights.Visibility.grants_read`),
    restated by the statement from the grants and never sent.
    """
    grants = tables.grants
    rank = case(*((grants.c.level == _LEVEL_TEXT[level], _RANK_TEXT[level]) for level in RUNGS))
    posture = select(
        literal(_POSTURE).label("k"),
        sa_cast(grants.c.path_prefix, Text).label("prefix"),
        sa_cast(rank, BigInteger).label("n1"),
        sa_cast(null(), BigInteger).label("n2"),
    ).where(grants.c.principal_id == EVERYONE_NAME)
    read = view.grants_read
    if read is not None:
        arms = _restated_arms(tables, read, live, profile)
    else:
        arms = _piece_arms(tables, view.rights.span_pieces(), live, profile, name="spans")
    return union_all(posture, _merged(arms)) if arms else posture


def _beside_spans_stmt(
    tables: VFSTables, profile: DialectProfile, live: Sequence[int], view: Visibility, extra: Pieces
) -> Select[Any] | None:
    """The merged numbers of the regions everyone reads outside the caller's spans and of its own files beside them.

    Each of the caller's own files lends its own interval, sought through
    the owner's index, so no file between two it owns lends a number. A
    trashed file lends none, wherever it was numbered, and a file a later
    delta indexed again lends that delta's numbers and none before them:
    no span holds a file here, so nothing else would cut its stale ones.
    Beside a delta the later rows are sought by the file, one seek a
    range row. The merge folds the files whose numbers are adjacent into
    one run, so the rows received follow the runs and the rows read the
    files. ``None`` when the caller holds neither, so no statement is
    issued.

    The cost is linear in the caller's own files outside its spans: each
    is read, and where hidden files interleave them in path order each is
    a run and a row received, whatever the search returns. The ways
    forward are a table of each owner's number runs, written by the
    rebuild and kept by the partial passes, or the owner carried beside
    each number in the postings, so no owned file is sought at all.
    """
    ranges, entry = tables.lex_entry_ranges, tables.entry
    arms = _piece_arms(tables, extra, live, profile, name="extra")
    rights, read = view.rights, view.grants_read
    span_pieces = rights.span_pieces()
    grouped: dict[Pieces, list[str]] = {}
    for owner, owned in rights.owner_road_pieces():
        if owned.points or owned.opens:
            grouped.setdefault(owned, []).append(owner)
    on_own = and_(ranges.c.entry_id == entry.c.entry_id, *_in_live(ranges.c.epoch, live, profile))
    kind = case((ranges.c.epoch == live[0], literal(_ADDED)), else_=literal(_DELTA))
    newer = ranges.alias("own_newer")
    again = (newer.c.entry_id == ranges.c.entry_id, newer.c.epoch > ranges.c.epoch)
    superseded = select(literal(1)).where(*again, *_in_live(newer.c.epoch, live, profile)).correlate(ranges).exists()
    for owned, owners in grouped.items():
        conds: list[ColumnElement[bool]] = [one_of(entry.c.owner_id, owners, profile), entry.c.deleted_at.is_(None)]
        if len(live) > 1:
            conds.append(not_(superseded))
        if read is not None:
            conds.append(not_(in_restated_grants(entry.c.path, read, profile)[0]))
        elif span_pieces.points or span_pieces.opens:
            conds.append(not_(in_pieces(entry.c.path, span_pieces, profile)))
        if (owned.points, owned.opens) != FULL_PIECES_TUPLE:
            conds.append(in_pieces(entry.c.path, owned, profile))
        owned_in = select(kind.label("k"), _number(ranges.c.ord_lo, "n1"), _number(ranges.c.ord_hi, "n2"))
        arms.append(owned_in.select_from(pinned_join(entry, ranges, on_own, profile)).where(*conds))
    return _merged(arms) if arms else None


def _piece_arms(
    tables: VFSTables, found: Pieces, live: Sequence[int], profile: DialectProfile, *, name: str
) -> list[Select[Any]]:
    """The arms of :func:`_span_arms` over *found*, its pieces sent as rows of a bind each; none for no piece.

    The base numbers are sought over the pieces exactly, so a sibling
    such as ``P.bak`` that sorts between a point ``P`` and its subtree
    lends the interval none of its numbers; the stale rows are sought
    once a hull (:func:`_hulls`).
    """
    if not (found.points or found.opens):
        return []
    source = profile.range_source
    assert source is not None
    rows, lo, hi, closed = span_rows(_hulls(found), source, alias=f"{name}_hulls")

    def inside(path: ColumnElement[Any]) -> list[ColumnElement[bool]]:
        return [path >= lo, path <= hi, or_(closed, path < hi)]

    ranges, base = tables.lex_entry_ranges, live[0]
    bounds: list[Select[Any]] = []
    if found.points:
        points, at = point_rows(found.points, source, alias=f"{name}_points")
        bounds.append(_pointed_arm(ranges, points, at, base, profile, name=f"{name}_point"))
    if found.opens:
        opens, open_lo, open_hi = open_rows(found.opens, source, alias=f"{name}_opens")
        bounded = select(open_lo.label("lo"), open_hi.label("hi")).select_from(opens)
        each = bounded.cte(f"{name}_opened").prefix_with("MATERIALIZED", dialect="sqlite")

        def between(rows: FromClause, path: ColumnElement[Any]) -> list[ColumnElement[bool]]:
            return [path > rows.c.lo, path < rows.c.hi]

        bounds.append(_spanned_arm(ranges, each, between, base, profile, name=f"{name}_bounds"))
    held = partial(in_pieces, found=found, profile=profile)
    return _span_arms(tables, profile, live, rows, inside, held, bounds, name=name)


def _restated_arms(
    tables: VFSTables, read: GrantsRead, live: Sequence[int], profile: DialectProfile
) -> list[Select[Any]]:
    """The arms of :func:`_span_arms` over the pieces the statement restates from the caller's grants.

    The base numbers are sought over the exact pieces (:func:`restated_pieces`),
    a path at a time where a piece is one path, and the stale rows once
    a hull (:func:`restated_hulls`); each is restated once, in a common
    table its arms read.
    """
    found = select(restated_hulls(read).c.r).cte("spans")
    exact = select(restated_pieces(read).c.r).cte("exact")
    lo, hi = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")

    def inside(path: ColumnElement[Any]) -> list[ColumnElement[bool]]:
        # The closed bounds lead the seek; an open end costs one row read past it.
        lower = or_(func.lower_inc(found.c.r), path > lo)
        upper = or_(func.upper_inc(found.c.r), path < hi)
        return [path >= lo, path <= hi, lower, upper]

    one_path = func.lower(exact.c.r) == func.upper(exact.c.r)
    points = select(exact.c.r).where(one_path).subquery("exact_points")
    ranged = select(exact.c.r).where(not_(one_path)).subquery("exact_ranged")

    def between(rows: FromClause, path: ColumnElement[Any]) -> list[ColumnElement[bool]]:
        ranged_lo, ranged_hi = collate(func.lower(rows.c.r), "C"), collate(func.upper(rows.c.r), "C")
        lower = or_(func.lower_inc(rows.c.r), path > ranged_lo)
        upper = or_(func.upper_inc(rows.c.r), path < ranged_hi)
        return [path >= ranged_lo, path <= ranged_hi, lower, upper]

    ranges, base = tables.lex_entry_ranges, live[0]
    at = collate(func.lower(points.c.r), "C")
    bounds = [
        _pointed_arm(ranges, points, at, base, profile, name="read_point"),
        _spanned_arm(ranges, ranged, between, base, profile, name="read_bounds"),
    ]
    held = partial(_restated_held, read=read, profile=profile)
    return _span_arms(tables, profile, live, found, inside, held, bounds, name="read")


def _restated_held(path: ColumnElement[Any], *, read: GrantsRead, profile: DialectProfile) -> ColumnElement[bool]:
    """*path* lies in the caller's own pieces as *read* restates them."""
    return in_restated_grants(path, read, profile)[0]


def _span_arms(
    tables: VFSTables,
    profile: DialectProfile,
    live: Sequence[int],
    spans: FromClause,
    inside: Callable[[ColumnElement[Any]], list[ColumnElement[bool]]],
    held: Callable[[ColumnElement[Any]], ColumnElement[bool]],
    bounds: Sequence[Select[Any]],
    *,
    name: str,
) -> list[Select[Any]]:
    """The base intervals *bounds* seek, the stale numbers inside each hull of *spans* cut, and the live numbers of
    the files the caller holds.

    The stale rows are sought once a hull, by path, whatever the number
    of live deltas. A stale file's base numbers where its row is are
    cut, matched on the file so a number another file took is kept; a
    file live where its row is, indexed, and *held* by the caller is
    added by the newest live epoch's numbers, sought by the file.
    """
    base = live[0]
    ranges, drift = tables.lex_entry_ranges, tables.lex_drift
    within = and_(drift.c.epoch.in_([0, base]), *inside(drift.c.path))
    joined, at = _sought(spans, drift, within, drift.c.path, profile, name=f"{name}_sought")
    stale = (
        select(at.c.path.label("stale_path"), at.c.entry_id.label("stale_id"))
        .select_from(joined)
        .cte(f"{name}_stale")
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )
    cut_at = ranges.alias(f"{name}_cut")
    on_cut = and_(
        cut_at.c.epoch == base, cut_at.c.entry_path == stale.c.stale_path, cut_at.c.entry_id == stale.c.stale_id
    )
    cut = select(literal(_CUT).label("k"), _number(cut_at.c.ord_lo, "n1"), _number(cut_at.c.ord_hi, "n2"))
    return [
        *bounds,
        cut.select_from(pinned_join(stale, cut_at, on_cut, profile)),
        _added_arm(tables, profile, live, stale, name=name).where(held(stale.c.stale_path)),
    ]


def _added_arm(
    tables: VFSTables, profile: DialectProfile, live: Sequence[int], stale: FromClause, *, name: str
) -> Select[Any]:
    """The newest live numbers of each file live and indexed where a stale row says it is: a seek a row.

    Where the engine takes a lateral subquery the file and then its
    newest range row are each one, so the stale rows drive both seeks
    whatever the planner believes of their number; elsewhere pinned
    joins drive them, the newest epoch found by a seek of its own.
    """
    ranges, entry, base = tables.lex_entry_ranges, tables.entry, live[0]
    here = (
        entry.c.entry_id == stale.c.stale_id,
        entry.c.path == stale.c.stale_path,
        entry.c.deleted_at.is_(None),
        entry.c.encoded,
    )
    added_at = ranges.alias(f"{name}_add")
    if profile.target_seek == "lateral":
        found = select(entry.c.entry_id).where(*here).limit(1).lateral(f"{name}_live")
        newest = (
            select(added_at.c.epoch, added_at.c.ord_lo, added_at.c.ord_hi)
            .where(added_at.c.entry_id == found.c.entry_id, *_in_live(added_at.c.epoch, live, profile))
            .order_by(added_at.c.epoch.desc())
            .limit(1)
            .lateral(f"{name}_newest")
        )
        joined: FromClause = stale.join(found, true()).join(newest, true())
        epoch, lo, hi = newest.c.epoch, newest.c.ord_lo, newest.c.ord_hi
    else:
        newest_at = ranges.alias(f"{name}_n")
        newest_epoch = (
            select(newest_at.c.epoch)
            .where(newest_at.c.entry_id == entry.c.entry_id, *_in_live(newest_at.c.epoch, live, profile))
            .order_by(newest_at.c.epoch.desc())
            .limit(1)
            .correlate(entry)
            .scalar_subquery()
        )
        on_added = and_(added_at.c.entry_id == entry.c.entry_id, added_at.c.epoch == newest_epoch)
        joined = pinned_join(pinned_join(stale, entry, and_(*here), profile), added_at, on_added, profile)
        epoch, lo, hi = added_at.c.epoch, added_at.c.ord_lo, added_at.c.ord_hi
    kind = case((epoch == base, literal(_ADDED)), else_=literal(_DELTA))
    return select(kind.label("k"), _number(lo, "n1"), _number(hi, "n2")).select_from(joined)


def _pointed_arm(
    ranges: Table, rows: FromClause, at: ColumnElement[Any], base: int, profile: DialectProfile, *, name: str
) -> Select[Any]:
    """Each path *at* names, its own base numbers: one index seek a path, and no row where no file was numbered."""
    own_at = ranges.alias(name)
    on = and_(own_at.c.epoch == base, own_at.c.entry_path == at)
    if profile.target_seek == "lateral":
        own = select(own_at.c.ord_lo, own_at.c.ord_hi).where(on).limit(1).lateral(f"{name}_own")
        joined: FromClause = rows.join(own, true())
        lo, hi = own.c.ord_lo, own.c.ord_hi
    else:
        joined, lo, hi = pinned_join(rows, own_at, on, profile), own_at.c.ord_lo, own_at.c.ord_hi
    return select(literal(_SPANNED).label("k"), _number(lo, "n1"), _number(hi, "n2")).select_from(joined)


def _spanned_arm(
    ranges: Table,
    spans: FromClause,
    inside: Callable[[FromClause, ColumnElement[Any]], list[ColumnElement[bool]]],
    base: int,
    profile: DialectProfile,
    *,
    name: str,
) -> Select[Any]:
    """Each span's first file's first base number and last file's last: two index seeks a span, one where it is empty.

    *inside* says, for a source of span rows, that a path lies in the span
    of its row. Where the engine takes no lateral subquery the first seek
    is taken for every span and kept in a table of its own, and the last
    only for a span whose first found a row.
    """
    first_at, last_at = ranges.alias(f"{name}_f"), ranges.alias(f"{name}_l")

    def first(rows: FromClause) -> Select[Any]:
        sought = select(first_at.c.ord_lo).where(first_at.c.epoch == base, *inside(rows, first_at.c.entry_path))
        return sought.order_by(first_at.c.entry_path.asc()).limit(1)

    def last(rows: FromClause) -> Select[Any]:
        sought = select(last_at.c.ord_hi).where(last_at.c.epoch == base, *inside(rows, last_at.c.entry_path))
        return sought.order_by(last_at.c.entry_path.desc()).limit(1)

    if profile.target_seek == "lateral":
        found, ended = first(spans).lateral(f"{name}_lo"), last(spans).lateral(f"{name}_hi")
        columns = (literal(_SPANNED).label("k"), _number(found.c.ord_lo, "n1"), _number(ended.c.ord_hi, "n2"))
        return select(*columns).select_from(spans.join(found, true()).join(ended, true()))
    opened = select(*spans.c, first(spans).correlate(spans).scalar_subquery().label("n1")).select_from(spans)
    started = opened.cte(f"{name}_started").prefix_with("MATERIALIZED", dialect="sqlite")
    ends = last(started).correlate(started).scalar_subquery().label("n2")
    bounds = (
        select(started.c.n1, ends)
        .where(started.c.n1.isnot(None))
        .cte(name)
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )
    columns = (literal(_SPANNED).label("k"), _number(bounds.c.n1, "n1"), _number(bounds.c.n2, "n2"))
    return select(*columns)


def _merged(arms: Sequence[Select[Any]]) -> Select[Any]:
    """The rows of *arms*, ``(k, n1, n2)``, as one row a run of each kind's intervals: where it starts, and where
    the run before it ended.

    One window, in number order, takes the largest end before each row;
    a row past it by more than one starts a run. A last row of each
    kind, past every number, carries the last run's end, so the rows
    received follow the merged runs and :func:`_runs` pairs them: the
    same on every engine that takes a range bind.
    """
    raw = union_all(*arms, *_LAST_ROWS).subquery("raw")
    prior = func.max(raw.c.n2).over(partition_by=raw.c.k, order_by=raw.c.n1, rows=(None, -1))
    edges = select(raw.c.k, raw.c.n1, prior.label("prior")).subquery("edges")
    starts = or_(edges.c.prior.is_(None), edges.c.n1 > edges.c.prior + 1)
    columns = (
        edges.c.k,
        sa_cast(null(), Text).label("prefix"),
        _number(edges.c.n1, "n1"),
        _number(edges.c.prior, "n2"),
    )
    return select(*columns).where(starts)


def _number(value: ColumnElement[Any], label: str) -> ColumnElement[Any]:
    """*value* typed as a number column of the reach rows, so every arm of a union agrees."""
    return sa_cast(value, BigInteger).label(label)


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


def _hulls(found: Pieces) -> list[Span]:
    """*found* as hulls, sorted and disjoint: each point joined to the open range of its subtree.

    A point ``p`` and the open range from ``p/`` become one span from
    ``p`` up to the range's end, which holds the siblings that sort
    between them, such as ``p.bak``; another point is a closed span of
    itself, and another open range a span from its low bound, which it
    holds too. Each is a superset of the pieces: the stale rows are
    sought once a hull, and a stale row's file is added only where the
    pieces hold its path.
    """
    subtrees = dict(found.opens)
    joined: set[str] = set()
    raw: list[Span] = []
    for point in found.points:
        below = point.rstrip("/") + "/"
        if below in subtrees:
            joined.add(below)
            raw.append((point, subtrees[below], False))
        else:
            raw.append((point, point, True))
    raw.extend((lo, hi, False) for lo, hi in found.opens if lo not in joined)
    merged: list[Span] = []
    for lo, hi, closed in sorted(raw):
        if merged and lo <= merged[-1][1]:
            _lo, end, shut = merged[-1]
            merged[-1] = (_lo, max(end, hi), (shut and end >= hi) or (closed and hi >= end))
        else:
            merged.append((lo, hi, closed))
    return merged


def _everyone_spans(postures: Mapping[str, GrantLevel], need: Rank, sealed: RangeSet) -> RangeSet:
    """The paths everyone holds at least *need* on, less *sealed*."""
    regions = posture_regions(postures)
    spans = [span for level, region in regions.items() if LEVEL_RANK[level] >= need for span in region]
    if not spans:
        return NO_SPANS
    merged = normalise(spans)
    return subtract(merged, sealed) if sealed else merged


def _runs(edges: Iterable[tuple[int, int, int | None]]) -> list[tuple[int, int, int]]:
    """The runs the merge's rows say (:func:`_merged`), ``(kind, lo, hi)``: a row's start to the next row's prior.

    Each kind's rows are put in number order; its last row, past every
    number, starts no run.
    """
    by_kind: dict[int, list[tuple[int, int | None]]] = {}
    for kind, start, prior in edges:
        by_kind.setdefault(kind, []).append((start, prior))
    found: list[tuple[int, int, int]] = []
    for kind, rows in by_kind.items():
        rows.sort(key=lambda row: row[0])
        for (start, _prior), (_next, end) in pairwise(rows):
            assert end is not None
            found.append((kind, start, end))
    return found


def _reach_of(found: Iterable[tuple[int, int, int]]) -> Reach:
    """The reach the rows *found* say: the spans' base intervals less the cut numbers, then the added ones."""
    kinds: dict[int, list[tuple[int, int]]] = {_SPANNED: [], _CUT: [], _ADDED: [], _DELTA: []}
    for kind, lo, hi in found:
        kinds[kind].append((lo, hi))
    kept = _without(_merge_intervals(kinds[_SPANNED]), _merge_intervals(kinds[_CUT]))
    base = _merge_intervals([*kept, *kinds[_ADDED]])
    return Reach(tuple(base), tuple(_merge_intervals(kinds[_DELTA])))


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


def _without(kept: Sequence[tuple[int, int]], cuts: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """The numbers of *kept* that no interval of *cuts* holds; both sorted, disjoint and inclusive."""
    out: list[tuple[int, int]] = []
    first = 0
    for lo, hi in kept:
        while first < len(cuts) and cuts[first][1] < lo:
            first += 1
        at, start = first, lo
        while at < len(cuts) and cuts[at][0] <= hi:
            cut_lo, cut_hi = cuts[at]
            if cut_lo > start:
                out.append((start, cut_lo - 1))
            start = max(start, cut_hi + 1)
            at += 1
        if start <= hi:
            out.append((start, hi))
    return out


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


def _in_live(column: ColumnElement[Any], live: Sequence[int], profile: DialectProfile) -> list[ColumnElement[bool]]:
    """*column* is an epoch of *live*: one range of a key from the base to the newest delta, the set tested on each row.

    The test is on the column's value as an expression, so no engine
    seeks the key once an epoch of the set. A set of one epoch is that
    epoch, one bound value.
    """
    if len(live) == 1:
        return [column == live[0]]
    return [column >= live[0], column <= live[-1], _epochs_in(column + _ZERO, live, profile)]


def _epochs_in(column: ColumnElement[Any], epochs: Sequence[int], profile: DialectProfile) -> ColumnElement[bool]:
    """*column* is one of *epochs*, in one bound value however long the live set grows."""
    return _chunk_id_membership(column, epochs, profile)
