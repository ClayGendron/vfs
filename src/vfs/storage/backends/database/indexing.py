"""Batch gram-index maintenance: assess the dirty, build postings, publish.

The rebuild verb's phases, each run by the backend in its own writer
transaction: re-derive per-entry state for entries whose rows no
longer reflect their content (semantic chunk rows for the embedding
pipeline, plus the ``indexable`` gram-eligibility stamp), build the
full posting set under a fresh epoch (invisible until published),
publish by flipping per-entry ``encoded`` flags and the current-epoch
pointer together, then reclaim dead epochs. Flag flips are
version-guarded but never attributed — a miss just leaves the row on
the scan side, which is always correct — while the epoch pointer flip
is a compare-and-set so concurrent rebuilders cannot publish over each
other.

Gram extraction is entry-grain: one pass over each entry's full folded
body, posted under the entry's surrogate row id, run by the active
engine behind the :mod:`vfs.native` seam (Rust where the extension is
present, the pure reference otherwise — byte-identical output either
way). The extraction invariant: **every trigram of the entry's folded
body is in the entry's posted gram set** — no split, cut, or dropped
span can remove a trigram from the nomination stream. Chunk rows are
semantic-only (vector/BM25 retrieval units) and no gram-path code reads
them; the lexical (BM25) index is built over them under the same epoch
(:mod:`~vfs.storage.backends.database.lexical`), so one publish and one
reclaim govern both indexes.

Eligibility gates bound index bloat, never coverage: an oversized,
gram-saturated, or sub-trigram body is stamped ``NOT indexable`` and
stays scan-side forever. (Binary bodies need no gate here — the entry
model refuses NUL content at the one write door.)

The flag algebra's invariant: **``encoded=True`` means nothing of the
row awaits the gram index: for a content row, its grams are present in
the current epoch; for a directory, which has nothing to index, it is
always true.** Every coverage exit demotes a content row's flag — a
content write resets both flags, and the delete claim demotes
``encoded`` as it stamps ``deleted_at`` — so no reachable state hides a
live or trashed row from both tiers: an uncovered content row is always
``NOT encoded``, which is exactly the scan side's partition. A directory
a store wrote false before this rule is repaired by its next rebuild
(:func:`~vfs.storage.backends.database.flags.collect_flag_drift`,
:func:`~vfs.storage.backends.database.flags.repair_flag_drift`).

One rebuild runs at a time, arbitrated by a crash-safe lease on the
index-state row, which :mod:`~vfs.storage.backends.database.maintenance`
holds and whose phases claim, beat, fence and release it: the verb
claims it up front (a live rival refuses loudly, naming the running
lease's age), heartbeats it between phases, and releases it
best-effort at the end — a crashed run just stops
heartbeating, and the lease frees itself after the TTL with nothing
to clean up, because unpublished build rows are already inert. The
lease lives with the pointer on that row, apart from the admin lock,
and fences what the index rests on: a run whose lease was taken
commits no render landing, chunk pass, embed write or publish after
it. The build and the reclaims stay arbitrated by the epoch mint and
the live pointer.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import and_, bindparam, case, column, delete, func, insert, literal, or_, select, tuple_, update, values
from sqlalchemy.exc import IntegrityError

from vfs.batching import ByteBatcher
from vfs.deadline import Deadline
from vfs.grammar import Fault, NoWorker, WorkerShortage
from vfs.models.chunk import Chunk
from vfs.models.chunking import chunk_generation, plain_chunk_generation
from vfs.models.code_grams import GRAM_SIZE, distinct_gram_count, folded_bytes, gram_fold_digest, normalize_content
from vfs.models.lexical import options_fingerprint
from vfs.models.links import MARKDOWN_EXTENSIONS, link_generation, plain_link_generation, plan_links
from vfs.models.postings import postings_builder
from vfs.models.rows import ENCODING_DELTA_VARINT
from vfs.native import extension
from vfs.offload import call_offloaded
from vfs.paths import Path, beneath_tmp
from vfs.results import ErrorKind, Maintenance, ResultError, Severity, classified, refused
from vfs.storage.backends.database.attempts import ended_with_the_caller
from vfs.storage.backends.database.bulk import bulk_insert, bulk_insert_tuples
from vfs.storage.backends.database.dialects import (
    StaleSnapshot,
    chunked,
    is_unique_violation,
    statement_budget,
    supports_values_update,
)
from vfs.storage.backends.database.fresh import reclaim_encoded
from vfs.storage.backends.database.lexical import build_lexical_delta, build_lexical_epoch
from vfs.storage.backends.database.links import LinkOutcome, LinkWork, needs_links, publish_links
from vfs.storage.backends.database.membership import live_chunks, membership, rare
from vfs.storage.backends.database.reads import kind_membership
from vfs.storage.backends.database.seams import seam

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import ColumnElement, Row, Select, Table, Update
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.grammar import GrammarPool, Request
    from vfs.models.chunking import SplitPlan
    from vfs.models.links import ReferencePlan
    from vfs.models.postings import PostingsBuilder
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile

# The format half of the epoch fingerprint: every extraction-grain, gram-extraction
# or lexical-table change must hand-bump this to force the rebuild.
INDEX_FORMAT_VERSION: Final = 4

# The digits of each half of the options hash: the gram half first, then the search half.
OPTIONS_HALF: Final = 32

# What a stale fingerprint can be, as the refusals name it: refresh compares both halves, grep the gram half.
ANY_DRIFT: Final = "a format, gram-option or chunk-generation change"
GRAM_DRIFT: Final = "a format or gram-option change"

Epoch = Annotated[int, "one published gram-index generation; a missing pointer means no index side"]

# Zoekt's ingestion gates, entry-level: an ineligible body is stamped
# NOT indexable and served by the scan side forever — bloat, not coverage.
MAX_INDEXABLE_BYTES: Final = 2 * 1024 * 1024
MAX_DISTINCT_GRAMS: Final = 20_000

# SQLAlchemy's insertmanyvalues splits by bind-parameter count but takes no
# position on blob payload bytes; this budget bounds one insert's payload.
_POSTING_BATCH_BYTES: Final = 1 << 20

# One engine feed's content payload; bounds what a single extraction call
# copies across the seam, independent of corpus size.
_EXTRACT_BATCH_BYTES: Final = 32 * 1024 * 1024

# The most entries one chunk-pass transaction holds: it bounds a foreground
# write's wait behind the pass and the slice's locks, never the dirty set.
CHUNK_SLICE_ENTRIES: Final = 256

# The most stored body one slice splits: encoding bytes on Postgres (exact where UTF-8), characters on SQLite,
# within a factor of four on both; past it an entry is a slice of one.
CHUNK_SLICE_BYTES: Final = 1 << 20

# The seconds after which a slice hands no further body to a grammar worker: on SQLite a slice holds the
# one writer while it splits. The entries left over are the next slice's, and no file is cut differently for it.
SLICE_SECONDS: Final = 1.0

# The build scan's rows carry whole bodies and a page is held at once, before the extract budget
# meters it: a page is at most this many rows times the largest indexable body.
_SCAN_YIELD_ROWS: Final = 256
_POSTING_COLUMNS: Final = ("epoch", "gram_key", "postings", "encoding", "doc_count", "byte_size")


def index_options_hash() -> str:
    """The options part of the epoch fingerprint: the gram half, then the search half; any change forces rebuild.

    The chunk generation is part of the search half: a bump re-splits every entry into fresh chunk ids, so the
    run that re-splits must also rebuild and publish. A grep reads the gram half alone, since a change to search's
    options leaves every gram as it was.
    """
    return gram_options_digest() + search_options_digest()


def gram_options_digest() -> str:
    """The gram half: what decides the gram index's bytes, the gram size, the fold table and the two caps."""
    grams = f"gram={GRAM_SIZE};fold=nl+{gram_fold_digest()};bytes={MAX_INDEXABLE_BYTES};grams={MAX_DISTINCT_GRAMS}"
    return hashlib.sha256(grams.encode()).hexdigest()[:OPTIONS_HALF]


def search_options_digest() -> str:
    """The search half: the lexical options and the chunk generation."""
    search = f"{options_fingerprint()};chunks={chunk_generation()}"
    return hashlib.sha256(search.encode()).hexdigest()[:OPTIONS_HALF]


def index_options_refusal(drift: str) -> ResultError:
    """The refusal of a verb that will not read an index built under other options, naming the *drift*."""
    detail = f"the published index was built under other index options ({drift}); run rebuild"
    return classified(ErrorKind.unavailable, retryable=False, detail=detail)


@dataclass
class RebuildState:
    """Carry-over between the rebuild phases' separate transactions, for the run holding *token*'s lease."""

    token: str
    previous_epoch: Epoch | None = None
    epoch: Epoch | None = None
    covered: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class DeltaState:
    """Carry-over between a refresh's build and its publish, for the run holding *token*'s lease: the base the
    delta was built on, its epoch (``None`` when nothing was posted), and the kept and posted ``(entry, version)``."""

    token: str
    base: Epoch | None = None
    epoch: Epoch | None = None
    kept: list[tuple[str, int]] = field(default_factory=list)
    posted: list[tuple[str, int]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase A — chunk the dirty
# ---------------------------------------------------------------------------


class Stamps(NamedTuple):
    """The pair of generations an entry is stamped with: its chunks' and its references'."""

    chunks: str
    links: str


def ordinary_stamps() -> Stamps:
    """The stamps of an entry whose parses were done, failed by a fault, or not needed."""
    return Stamps(chunk_generation(), link_generation())


def plain_stamps() -> Stamps:
    """The stamps of an entry split plainly, and read for no reference, because the host could start no worker."""
    return Stamps(plain_chunk_generation(), plain_link_generation())


class _Flip(NamedTuple):
    """What one group of a slice's entries is stamped with: gram eligibility, and plain or ordinary stamps."""

    indexable: bool
    plain: bool


@dataclass
class _ChunkWork:
    """One slice's CPU product: flag pairs by their stamps, resplit ids, fresh rows, and what its parses met.

    ``unparsed`` counts the entries no worker could be started for, and ``reason`` says why. ``cut`` is the row id
    of the first entry whose bodies were not all handed out, which with every entry past it waits for the next
    slice. ``slow`` is whether the parses outlasted :data:`SLICE_SECONDS`.
    """

    slow: bool
    flips: dict[_Flip, list[tuple[str, int]]] = field(default_factory=dict)
    resplit_ids: list[str] = field(default_factory=list)
    chunk_rows: list[dict[str, object]] = field(default_factory=list)
    links: list[LinkWork] = field(default_factory=list)
    faults: Counter[str] = field(default_factory=Counter)
    unparsed: int = 0
    reason: str | None = None
    cut: int | None = None


# A pass's link counts before its first slice commits.
_NO_LINKS: Final = LinkOutcome(0, 0, 0)


@dataclass
class ChunkCursor:
    """Where the sliced chunk pass stands between its slices' transactions.

    ``pending`` carries the candidates an earlier slice left, cut by its bytes or by its second, with their
    meters, at most one read's worth (fewer than :data:`CHUNK_SLICE_ENTRIES`), so each is measured once a pass;
    ``links`` sums the committed slices' link counts, ``faults`` their failed parses, by grammar and kind, and
    ``unparsed`` the entries no worker could be started for. ``accepted`` holds the stamps the pass reads as
    current: the ordinary ones, and on a host found to have no worker the plain ones beside them. A
    slice writes the ``next_*`` values, adopted once it commits, so a redrive re-reads from the same place.
    ``resplit`` holds every entry a committed slice split, a new file's first chunking among them: one
    26-character id a split entry, held until the embed step, so it grows with the pass's dirty set; the direction
    is to embed each committed slice's ids as that slice commits.
    """

    stale: bool = False
    accepted: tuple[Stamps, ...] = field(default_factory=lambda: (ordinary_stamps(),))
    after: int = 0
    pending: list[Row[Any]] = field(default_factory=list)
    links: LinkOutcome = _NO_LINKS
    faults: Counter[str] = field(default_factory=Counter)
    unparsed: int = 0
    reason: str | None = None
    resplit: list[str] = field(default_factory=list)
    done: bool = False
    next_after: int = 0
    next_pending: list[Row[Any]] = field(default_factory=list)
    next_links: LinkOutcome = _NO_LINKS
    next_faults: Counter[str] = field(default_factory=Counter)
    next_unparsed: int = 0
    next_reason: str | None = None
    next_resplit: list[str] = field(default_factory=list)
    next_slow: bool = False

    def adopt(self) -> None:
        """Take the committed slice's place, carried candidates, counts and split entries as the pass's own."""
        self.after, self.pending, self.links = self.next_after, self.next_pending, self.next_links
        self.faults.update(self.next_faults)
        self.unparsed += self.next_unparsed
        self.reason = self.reason or self.next_reason
        self.resplit.extend(self.next_resplit)

    def records(self) -> list[ResultError]:
        """What the committed slices have to say: at most one record of links and one of grammars."""
        return [*self.links_record(), *self.grammar_record()]

    def links_record(self) -> list[ResultError]:
        """The pass's one info record of extracted references that name no live entry, when there are any."""
        sources, edges, unresolved = self.links
        if not unresolved:
            return []
        detail = f"{unresolved} markdown references across {sources} documents name no live entry"
        data = {"leg": "links", "sources": sources, "edges": edges, "unresolved": unresolved}
        return [classified(ErrorKind.not_found, severity=Severity.info, detail=detail, data=data)]

    def grammar_record(self) -> list[ResultError]:
        """The pass's one record of what its parses met, when they met anything.

        It is a warning that no worker could be started, with why and how many
        files that left unparsed, or a note of the parses that failed, by
        ``grammar:kind``. A pass meets one of the two at most: its pool finds
        out that it can start no worker before any worker has read a body.
        """
        if self.unparsed:
            files = "file was" if self.unparsed == 1 else "files were"
            detail = f"{self.unparsed} {files} split as plain text without references: {self.reason}"
            data = {"leg": "grammar", "unparsed": self.unparsed, "reason": self.reason}
            return [classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail, data=data)]
        failed = self.faults.total()
        if not failed:
            return []
        rule = "a file whose parse fails is split as plain text or gives no references"
        detail = f"{failed} {'parse' if failed == 1 else 'parses'} failed; {rule}"
        data = {"leg": "grammar", "failed": failed, "by": dict(sorted(self.faults.items()))}
        return [classified(ErrorKind.budget_exhausted, severity=Severity.info, detail=detail, data=data)]


async def stale_generation(session: AsyncSession, tables: VFSTables) -> bool:
    """Whether any chunked row bears stamps other than the ordinary ones — the generation law's probe, a
    lock-free read once a run, so a steady state's slices carry no generation term, which no index supports."""
    entry = tables.entry
    probe = select(literal(1)).where(entry.c.chunked, _stale_generation(entry, (ordinary_stamps(),))).limit(1)
    return (await session.execute(probe)).first() is not None


async def chunk_dirty(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    executor: Executor,
    *,
    cursor: ChunkCursor,
    grammars: GrammarPool,
    carry_embeddings: bool = True,
    verb: Literal["rebuild", "refresh"] = "rebuild",
    seek: bool = False,
    keeps_folders: bool = False,
) -> Maintenance:
    """Re-derive per-entry state for the next slice of live content entries that are stale.

    *verb* names the running pass in the seams and the op; with *seek* the size read also pins ``NOT encoded``
    and ``NOT indexable``, which every row vfs leaves ``NOT chunked`` already holds, so it seeks the pending index.

    One slice a transaction: the cursor's carried candidates, then the
    next entries past them, at most :data:`CHUNK_SLICE_ENTRIES` and no
    more than fit :data:`CHUNK_SLICE_BYTES` of the text the chunker will
    split, always at least one; the bodies are re-read by id under the
    same terms, so a carried meter can only mis-size a slice. The
    **generation law**: when the run's probe (:func:`stale_generation`)
    found a chunked row of another generation, the slice also reads those
    entries, each keeping its old chunk rows until its own slice replaces
    them; otherwise it reads ``NOT chunked`` alone. The
    **fingerprint-skip law**: an entry whose ``content_hash`` equals its
    stamped ``chunk_source_hash`` under the current generation keeps its
    chunk rows and only re-stamps its flags. Gram eligibility is stamped
    from the body just read, and ``chunked`` flips guarded on the version
    read and on the row being live, before any chunk or edge row is
    written, so the slice takes each entry's row before its derived rows,
    the purge's order; a guard miss leaves the entry dirty for the next
    run. The fresh chunk rows then replace the old; a rival chunk pass's
    rows met there raise :class:`StaleSnapshot`. The **extracted links**
    ride the slice: markdown bodies their stamp pair does not cover parse
    in the same offload hop, their out-edges are rewritten
    (:func:`~vfs.storage.backends.database.links.publish_links`), and the
    stamps flip with ``chunked``; the counts add to the cursor's. With
    *keeps_folders* a row beneath ``/tmp`` is a body the index does not
    take: it is stamped ``chunked``, ``NOT indexable`` and ``encoded``,
    since it awaits nothing, and gets no chunk row and no extracted
    link. A grep reaches such a row by its path and never by the rows
    awaiting the index.

    Every body that needs a parse goes to the workers of *grammars* in one
    call, an entry's chunks and then its references, in id order. After
    :data:`SLICE_SECONDS` no other is handed out: the entries whose bodies
    were not all parsed leave the slice unwritten and are carried like a
    byte cut's, and the first that needs a parse is always kept, so each
    slice moves the pass on. A body whose parse failed is split plainly, or
    gives no reference, under the ordinary stamps, so it is not tried again
    until it changes. A pool that had a worker and can start no other
    answers ``unavailable``, retryable, and the slice rolls back. A pool that
    never had one leaves the entries that asked it for a parse split plainly
    under the plain stamps, which a host that can start a worker reads as
    stale. An entry that keeps chunks or references so stamped keeps the
    stamps with them.

    The CPU runs on the offload pool (:func:`~vfs.offload.call_offloaded`),
    inline only across a shutdown of the captured pool. Residency,
    honestly: a slice peaks at ~6.1x its content on the measured shapes
    (the chunk-insert executemany); an entry past the byte budget is a
    slice of one, its own body the bound — never a designed cap. **The
    chunk row is the embedding cache**: with *carry_embeddings* each
    re-split entry's stored vectors are carried onto the fresh rows with
    the same ``content_hash``.
    """
    entry, content, chunks = tables.entry, tables.content, tables.chunks
    awaiting = or_(~entry.c.chunked, _stale_generation(entry, cursor.accepted)) if cursor.stale else ~entry.c.chunked
    terms = [kind_membership(entry).predicate, entry.c.deleted_at.is_(None), awaiting]
    wanted = min(membership_budget, CHUNK_SLICE_ENTRIES) - len(cursor.pending)
    past = cursor.pending[-1].id if cursor.pending else cursor.after
    fresh = (await session.execute(_size_read(tables, profile, terms, past=past, wanted=wanted, seek=seek))).all()
    candidates = [*cursor.pending, *fresh]
    kept = _slice_ids(candidates)
    cursor.next_links, cursor.next_faults, cursor.next_resplit, cursor.next_slow = cursor.links, Counter(), [], False
    cursor.next_unparsed, cursor.next_reason = 0, None
    if not kept:
        cursor.next_after, cursor.next_pending, cursor.done = cursor.after, [], True
        return Maintenance(ops=(verb,))
    dirty = (
        select(
            entry.c.id,
            entry.c.entry_id,
            entry.c.version,
            entry.c.path,
            entry.c.ext,
            entry.c.content_hash,
            entry.c.chunk_source_hash,
            entry.c.chunk_generation,
            entry.c.link_source_hash,
            entry.c.link_generation,
            content.c.content,
        )
        .select_from(tables.content_joined())
        .where(membership(entry.c.id, kept, profile), *terms)
        .order_by(entry.c.id)
    )
    rows = (await session.execute(dirty)).all()
    await seam(f"{verb}:before-chunk-split")
    # A keeper's rows beneath /tmp are stamped as bodies the index does not take, and are never parsed.
    kept_out = [row for row in rows if beneath_tmp(row.path)] if keeps_folders else []
    taken = [row for row in rows if not beneath_tmp(row.path)] if kept_out else rows
    split = partial(_assess_and_split, taken, cursor.accepted, grammars)
    try:
        with ended_with_the_caller(grammars.stop):
            work = await call_offloaded(executor, split)
    except WorkerShortage as shortage:
        detail = f"a grammar worker ended and no other could be started: {shortage}"
        return refused(verb, classified(ErrorKind.unavailable, retryable=True, detail=detail))
    ends = len(kept) if work.cut is None else kept.index(work.cut)
    cursor.next_after, cursor.next_pending = kept[ends - 1], candidates[ends:]
    cursor.done = len(fresh) < wanted and not cursor.next_pending
    left_out = [(row.entry_id, row.version) for row in kept_out if row.id <= cursor.next_after]
    await seam(f"{verb}:before-chunk-flip")
    for flip, pairs in sorted(work.flips.items(), reverse=True):
        stamp = _assignments(entry, flip)
        await _flip_flags(session, entry, profile, parameter_budget, membership_budget, pairs, assignments=stamp)
    # A row the index never takes awaits nothing, so it leaves the side every grep scans.
    stamp = {**_assignments(entry, _Flip(indexable=False, plain=False)), "encoded": True}
    await _flip_flags(session, entry, profile, parameter_budget, membership_budget, left_out, assignments=stamp)
    if verb == "refresh":
        await reclaim_encoded(session, tables, profile, membership_budget, [entry_id for entry_id, _ in left_out])
    # A re-split entry's stamp goes before its rows do, keyed by the primary key the flips hold:
    # a seek of the entry_id index here would wait on a relabel that holds it and waits on us.
    surrogate, unstamped = {row.entry_id: row.id for row in rows}, update(entry).values(indexed_epoch=None)
    for ids in chunked([surrogate[entry_id] for entry_id in work.resplit_ids], membership_budget):
        await session.execute(unstamped.where(membership(entry.c.id, ids, profile)))
    carried = await _carried_embeddings(session, chunks, work, profile, membership_budget) if carry_embeddings else {}
    for ids in chunked(work.resplit_ids, membership_budget):
        await session.execute(delete(chunks).where(membership(chunks.c.entry_id, ids, profile)))
    if work.chunk_rows:
        try:
            await bulk_insert(session, chunks, work.chunk_rows)
        except IntegrityError as exc:
            if not is_unique_violation(exc):
                raise
            raise StaleSnapshot("a rival chunk pass wrote the same entries' chunk rows") from exc
    if carried:
        await _carry_embeddings(session, chunks, work, carried)
    links = await publish_links(session, tables, profile, membership_budget, work.links)
    cursor.next_links = LinkOutcome(*(total + count for total, count in zip(cursor.links, links, strict=True)))
    cursor.next_faults, cursor.next_resplit, cursor.next_slow = work.faults, work.resplit_ids, work.slow
    cursor.next_unparsed, cursor.next_reason = work.unparsed, work.reason
    return Maintenance(ops=(verb,))


# ---------------------------------------------------------------------------
# Phase B — build the next epoch (or decide there is nothing to do)
# ---------------------------------------------------------------------------


async def build_epoch(
    session: AsyncSession,
    tables: VFSTables,
    state: RebuildState,
    executor: Executor,
    index_bounds: Sequence[ColumnElement[bool]] = (),
) -> Maintenance:
    """Build the full posting set under a fresh epoch, or no-op.

    The no-op check: no live entry awaits encoding and the current
    epoch's two-part fingerprint matches. Anything else rebuilds whole —
    posting rows are a regenerable cache, and format or options drift is
    a drop-and-rebuild, never a migration. ``state.epoch`` stays ``None``
    on the no-op path.

    The fresh epoch is minted past every *built* epoch, not just the
    published pointer, so a build that committed and then died before
    publishing never poisons the number line — its rows are skipped now
    and reclaimed once a later publish moves the pointer past them. A
    rival building the same number concurrently collides on the posting
    PK; that collision is a stale snapshot, redriven whole, and an
    exhausted redrive leaves as a clean ``conflict`` — driver text never
    reaches a public answer.

    Extraction and posting encode run in the active engine
    (:mod:`vfs.native`): content streams through in bounded batches in
    ascending row-id order, and the builder's gram-ordered drain feeds
    byte-capped inserts. The lexical index builds under the same epoch
    after the postings drain, from the chunk rows of exactly the entries
    the posting scan covered, chosen by that set and never by their flags,
    so both indexes hold one set of entries whatever commits between the
    reads. The build's CPU — the fold-and-feed of each
    batch and every drain call — hops through the process's offload
    pool, so the loop keeps serving while the engine works — except
    across a shutdown of the captured pool, after which the
    remaining feeds and drains run inline, correct and classified.
    Peak build memory is the accumulated posting set — compressed
    delta blobs in the Rust engine, raw id lists in the pure fallback
    — held for the whole build and paid whenever any entry is dirty. A
    known
    suboptimality, deliberately not converted into a designed corpus
    cap; gram-range partitioned passes are the future direction if a
    deployment ever needs a tighter bound.
    """
    entry = tables.entry
    state.previous_epoch = await current_epoch(session, tables)
    if not await _work_pending(session, tables, state.previous_epoch, index_bounds):
        return Maintenance(ops=("rebuild",))
    built = (await session.execute(select(func.max(tables.gram_epochs.c.epoch)))).scalar_one()
    epoch = max(built or 0, state.previous_epoch or 0) + 1
    scan = (
        select(entry.c.id, entry.c.entry_id, entry.c.version, tables.content.c.content)
        .select_from(tables.content_joined())
        .where(entry.c.chunked, entry.c.indexable, entry.c.deleted_at.is_(None), tables.content.c.content.isnot(None))
        .where(*index_bounds)
        .order_by(entry.c.id)
    )
    try:
        covered = await _post_epoch(session, tables, scan, epoch, executor)
        state.covered = list(covered.items())
        await seam("rebuild:before-lexical")
        await build_lexical_epoch(session, tables, epoch, executor, covered)
        await session.execute(
            insert(tables.gram_epochs),
            [{"epoch": epoch, "format_version": INDEX_FORMAT_VERSION, "options_hash": index_options_hash()}],
        )
    except IntegrityError as exc:
        raise StaleSnapshot(f"a rival rebuild already built epoch {epoch}") from exc
    state.epoch = epoch
    return Maintenance(ops=("rebuild",))


async def build_delta(
    session: AsyncSession,
    tables: VFSTables,
    state: DeltaState,
    executor: Executor,
    profile: DialectProfile,
    membership_budget: int,
    index_bounds: Sequence[ColumnElement[bool]] = (),
) -> Maintenance:
    """List the dirty entries a live segment already holds, and post the rest under a fresh delta on the base.

    A *kept* entry's stamp is at or above the base, so it is flipped at the publish and read for its
    ``(entry_id, version)`` alone. The delta's lexical rows are the chunks of exactly the entries the posting
    scan posted, read by id and never by their flags, whatever commits between the reads. No epoch is minted
    when nothing is posted; every read seeks the pending index, and residency is the posted set's alone.
    """
    state.base = await current_epoch(session, tables)
    assert state.base is not None
    kept, posting = _delta_scans(tables, state.base, index_bounds)
    state.kept = [(row.entry_id, row.version) for row in await session.execute(kept)]
    built = (await session.execute(select(func.max(tables.gram_epochs.c.epoch)))).scalar_one()
    epoch = max(built or 0, state.base) + 1
    try:
        posted = await _post_epoch(session, tables, posting, epoch, executor)
        state.posted = list(posted.items())
        if not posted:
            return Maintenance(ops=("refresh",))
        await seam("refresh:before-lexical")
        lexical = partial(build_lexical_delta, session, tables, epoch, state.base, list(posted), executor)
        await lexical(profile, membership_budget)
        fingerprint = {"format_version": INDEX_FORMAT_VERSION, "options_hash": index_options_hash()}
        await session.execute(insert(tables.gram_epochs), [{"epoch": epoch, "base_epoch": state.base, **fingerprint}])
    except IntegrityError as exc:
        raise StaleSnapshot(f"a rival refresh already built epoch {epoch}") from exc
    state.epoch = epoch
    return Maintenance(ops=("refresh",))


async def current_epoch(session: AsyncSession, tables: VFSTables) -> Epoch | None:
    """The published epoch pointer; ``None`` before the first publish."""
    pointer = select(tables.index_state.c.current_gram_epoch).where(tables.index_state.c.id == 1)
    return (await session.execute(pointer)).scalar_one_or_none()


async def current_generation(session: AsyncSession, tables: VFSTables) -> int:
    """The generation every publish bumps, full or delta; 0 before the first and on a missing row."""
    generation = select(tables.index_state.c.index_generation).where(tables.index_state.c.id == 1)
    return (await session.execute(generation)).scalar_one_or_none() or 0


async def live_set(session: AsyncSession, tables: VFSTables, pointer: Epoch | None) -> tuple[Epoch, ...]:
    """The base *pointer* names and its published deltas, ascending, the base first; ``()`` with no pointer.
    One statement over the built epochs' rows: the live set and the residue of builds that lost their publish."""
    if pointer is None:
        return ()
    stmt = select(tables.gram_epochs.c.epoch).where(is_live(tables, pointer)).order_by(tables.gram_epochs.c.epoch)
    return tuple((await session.execute(stmt)).scalars())


def is_live(tables: VFSTables, pointer: Epoch) -> ColumnElement[bool]:
    """The rows of the live set: the base *pointer* names, and each delta published on it."""
    epochs = tables.gram_epochs
    return or_(epochs.c.epoch == pointer, and_(epochs.c.base_epoch == pointer, epochs.c.published_at.isnot(None)))


async def refresh_refusal(session: AsyncSession, tables: VFSTables) -> ResultError | None:
    """Why a refresh may not run, naming the rebuild that clears it: no published base, a base that holds no
    text, whose statistics no delta can weigh under, or one built under other index options, whose deltas
    would mix formats; ``None`` when it may."""
    pointer = await current_epoch(session, tables)
    if pointer is None:
        return classified(ErrorKind.unavailable, retryable=False, detail="no index is published yet; run rebuild")
    lexical = select(tables.lex_stats.c.n_docs).where(tables.lex_stats.c.epoch == pointer)
    if not (await session.execute(lexical)).scalar_one_or_none():
        detail = "the published index holds no text yet; run rebuild"
        return classified(ErrorKind.unavailable, retryable=False, detail=detail)
    if await _fingerprint_matches(session, tables, pointer):
        return None
    return index_options_refusal(ANY_DRIFT)


class IndexSnapshot(NamedTuple):
    """One read of the index-state row: the pointer, the generation, and the overlay-emptiness verdict."""

    pointer: Epoch | None
    generation: int
    overlay_empty: bool


async def pointer_with_overlay(session: AsyncSession, tables: VFSTables) -> IndexSnapshot:
    """The epoch pointer and the generation plus an overlay-emptiness verdict, one statement.

    Issued twice on the skip path, once when the preamble verdict is
    non-empty: the preamble read is advisory (non-empty settles it —
    the scan tier will run, and no second combined read is issued),
    while the authoritative post-fetch read's empty verdict alone
    permits skipping the scan — with results identical to scanning —
    and doubles as the generation recheck. The predicate stays ORM-built — the
    negation renders as an inline literal on every dialect, which keeps
    the seek on the composite (encoded, kind) index reachable; the CASE
    wrapper is what lets an engine without boolean select-list
    expressions carry the EXISTS.
    """
    entry, state = tables.entry, tables.index_state
    pending = select(entry.c.id).where(~entry.c.encoded, kind_membership(entry).predicate).exists()
    stmt = select(state.c.current_gram_epoch, state.c.index_generation, case((pending, 1), else_=0))
    row = (await session.execute(stmt.where(state.c.id == 1))).one_or_none()
    if row is None:
        return IndexSnapshot(None, 0, False)
    pointer, generation, has_pending = row
    return IndexSnapshot(pointer, generation, not has_pending)


# ---------------------------------------------------------------------------
# Phase C — publish: encoded flips and the pointer CAS, one transaction
# ---------------------------------------------------------------------------


async def publish_epoch(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    state: RebuildState,
) -> Maintenance:
    """Flip covered entries' ``encoded`` and the epoch pointer together.

    Both in one transaction: a flag flip published before the pointer
    would let a reader treat an entry as index-side while its grams are
    still invisible. The pointer flip is a CAS on the epoch this build
    started from and on the lease holder, so a rival publishing first,
    or a rival that claimed this run's lease, classifies as conflict and
    a run whose lease was taken publishes nothing. The flip stamps every
    covered entry with the epoch, whether or not its flag lands, and the
    same statement as the pointer bumps the generation.
    """
    entry, index = tables.entry, tables.index_state
    if state.covered:
        stamp = {"indexed_epoch": state.epoch}
        flip = partial(_flip_flags, session, entry, profile, parameter_budget, membership_budget, state.covered)
        await flip(assignments={"encoded": True}, stamp=stamp)
    pointer = index.c.current_gram_epoch
    started = pointer.is_(None) if state.previous_epoch is None else pointer == state.previous_epoch
    cas = update(index).where(index.c.id == 1, started, index.c.lease_holder == state.token)
    bumped = {"current_gram_epoch": state.epoch, "index_generation": index.c.index_generation + 1}
    result = cast("CursorResult[Any]", await session.execute(cas.values(**bumped)))
    if result.rowcount != 1:
        detail = f"rebuild lost the index publish race for epoch {state.epoch}"
        return refused("rebuild", classified(ErrorKind.conflict, detail=detail))
    return Maintenance(ops=("rebuild",))


async def publish_delta(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    state: DeltaState,
) -> Maintenance:
    """Make a delta live, or only its kept flips when nothing was posted, in one transaction.

    Kept entries flip version-guarded; posted ones flip the same way and are stamped with the delta whether or
    not their flag lands; their old ``vfs_lex_docs`` rows leave the live set, so a replaced chunk id resolves to
    no entry; the delta is marked published; the fresh rows of the entries now marked are deleted, by key; the
    generation moves in a compare-and-set on the base and the lease holder, the index-state row last. A miss is the
    publish race, not retryable, rolled back whole.
    """
    entry, index, docs = tables.entry, tables.index_state, tables.lex_docs
    flip = partial(_flip_flags, session, entry, profile, parameter_budget, membership_budget)
    await flip(state.kept, assignments={"encoded": True})
    if state.epoch is not None:
        await flip(state.posted, assignments={"encoded": True}, stamp={"indexed_epoch": state.epoch})
        posted = [entry_id for entry_id, _version in state.posted]
        for epochs, ids in live_chunks(await live_set(session, tables, state.base), posted, membership_budget):
            where = (membership(docs.c.epoch, epochs, profile), membership(docs.c.entry_id, ids, profile))
            await session.execute(delete(docs).where(*where))
        marked = update(tables.gram_epochs).where(tables.gram_epochs.c.epoch == state.epoch)
        await session.execute(marked.values(published_at=datetime.now(UTC)))
    encoded = [entry_id for entry_id, _version in (*state.kept, *state.posted)]
    await reclaim_encoded(session, tables, profile, membership_budget, encoded)
    cas = update(index).where(index.c.id == 1, index.c.current_gram_epoch == state.base)
    cas = cas.where(index.c.lease_holder == state.token).values(index_generation=index.c.index_generation + 1)
    if cast("CursorResult[Any]", await session.execute(cas)).rowcount != 1:
        detail = f"refresh lost the index publish race for epoch {state.base if state.epoch is None else state.epoch}"
        return refused("refresh", classified(ErrorKind.conflict, detail=detail))
    return Maintenance(ops=("refresh",))


async def reclaim_epochs(session: AsyncSession, tables: VFSTables) -> Maintenance:
    """Drop every epoch-scoped row — postings, lexical, fingerprint — strictly below the live pointer.

    The pointer is re-read inside this transaction, never taken from the
    caller's memory: reclaim runs after publish in its own transaction,
    and a rival publishing in that window would have its fresh epoch
    destroyed by a stale ``!= mine`` sweep. Strictly-below is safe under
    any interleaving — epochs are minted monotonically past every built
    number, so nothing at or above the live pointer is ever dead.
    """
    current = await current_epoch(session, tables)
    if current is None:
        return Maintenance(ops=("rebuild",))
    for table in tables.epoch_scoped():
        await session.execute(delete(table).where(table.c.epoch < current))
    return Maintenance(ops=("rebuild",))


async def reclaim_built_epoch(session: AsyncSession, tables: VFSTables, built: Epoch) -> Maintenance:
    """Drop a build that lost its publish — never rows the pointer names."""
    current = await current_epoch(session, tables)
    if current == built:
        return Maintenance(ops=("rebuild",))
    for table in tables.epoch_scoped():
        await session.execute(delete(table).where(table.c.epoch == built))
    return Maintenance(ops=("rebuild",))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _stale_generation(entry: Table, accepted: Sequence[Stamps]) -> ColumnElement[bool]:
    """A row's stored chunks or links bear a generation that none of the *accepted* stamps holds."""
    return or_(
        entry.c.chunk_generation.is_(None),
        and_(*(entry.c.chunk_generation != stamps.chunks for stamps in accepted)),
        entry.c.link_generation.is_(None),
        and_(*(entry.c.link_generation != stamps.links for stamps in accepted)),
    )


def _assignments(entry: Table, flip: _Flip) -> dict[str, Any]:
    """The columns a chunked entry's flip sets: its flags, and the text its chunks and references derive from."""
    stamps = plain_stamps() if flip.plain else ordinary_stamps()
    return {
        "chunked": True,
        "indexable": flip.indexable,
        "chunk_source_hash": entry.c.content_hash,
        "chunk_generation": stamps.chunks,
        "link_source_hash": entry.c.content_hash,
        "link_generation": stamps.links,
    }


def _size_read(
    tables: VFSTables, profile: DialectProfile, terms: list[Any], *, past: int, wanted: int, seek: bool = False
) -> Select[Any]:
    """The next *wanted* candidates past *past* with their meters: chosen in a derived table that carries the
    limit, and only then joined to their stored text and sized by the profile's stored-length function. With
    *seek* the pick also pins ``NOT encoded``, marked rare where the profile names a hint, so a planner with
    averaged statistics seeks the pending index under the limit rather than walking the primary key."""
    entry, content = tables.entry, tables.content
    pinned = [*terms, rare(profile, ~entry.c.encoded), ~entry.c.indexable] if seek else terms
    picked = select(entry.c.id, entry.c.entry_id, entry.c.source, entry.c.size_bytes).where(entry.c.id > past, *pinned)
    chosen = picked.order_by(entry.c.id).limit(wanted).subquery("candidates")
    stored = func.coalesce(getattr(func, profile.stored_length)(content.c.content), 0)
    meter = case((chosen.c.source == "bytes", stored), else_=chosen.c.size_bytes).label("meter")
    joined = chosen.outerjoin(content, content.c.entry_id == chosen.c.entry_id)
    return select(chosen.c.id, meter).select_from(joined).order_by(chosen.c.id)


def _slice_ids(candidates: Sequence[Any]) -> list[int]:
    """The leading candidates' ids while their running meter stays within the byte budget; the first always."""
    kept: list[int] = []
    total = 0
    for row in candidates:
        total += row.meter
        if kept and total > CHUNK_SLICE_BYTES:
            break
        kept.append(row.id)
    return kept


class _PlannedEntry(NamedTuple):
    """One entry of a slice before its parses: what it asks for, whether its chunk rows are replaced, and whether
    what it keeps bears a plain stamp."""

    row: Any
    indexable: bool
    resplit: bool
    keeps_plain: bool
    split: SplitPlan | None
    links: ReferencePlan | None

    @property
    def requests(self) -> list[Request[Any]]:
        """The entry's requests in the order its answers are read back: its chunks, then its references."""
        return [plan.request for plan in (self.split, self.links) if plan is not None and plan.request is not None]


def _assess_and_split(rows: Sequence[Any], accepted: Sequence[Stamps], grammars: GrammarPool) -> _ChunkWork:
    """The chunk pass's CPU pipeline, whole — runs on the offload pool.

    Assess eligibility and the fingerprint skip per row, ask *grammars* once
    for every parse the slice needs, and assemble the fresh chunk rows and
    the references the link stamps do not cover, up to the first entry
    whose bodies were not all handed out. Where a row bears a plain stamp the
    pool is asked whether this host can start a worker, which decides whether
    that stamp is read as current beside the *accepted* ones. It holds no
    session and no state but the pool's.
    """
    ordinary, plain = ordinary_stamps(), plain_stamps()
    if any(row.chunk_generation == plain.chunks or row.link_generation == plain.links for row in rows):
        accepted = (ordinary,) if grammars.able() else (ordinary, plain)
    planned = [_plan_entry(row, accepted, plain) for row in rows]
    asked = [entry.requests for entry in planned]
    first = next((len(requests) for requests in asked if requests), 0)
    second = Deadline.after(SLICE_SECONDS)
    answers = iter(grammars.ask([each for requests in asked for each in requests], seconds=SLICE_SECONDS, first=first))
    slow = second.remaining() == 0.0
    work = _ChunkWork(slow=slow)
    for entry, requests in zip(planned, asked, strict=True):
        given = [next(answers) for _request in requests]
        if any(answer is None for answer in given):
            work.cut = entry.row.id
            break
        _gather(work, entry, given)
    return work


def _plan_entry(row: Any, accepted: Sequence[Stamps], plain: Stamps) -> _PlannedEntry:
    """Assess *row* and plan its parses: none for chunks its stamps cover, nor for a body the index never takes."""
    current: Collection[str] = {stamps.chunks for stamps in accepted}
    indexable = row.content is not None and _indexable(row.content)
    same = row.content_hash is not None and row.content_hash == row.chunk_source_hash
    resplit = not (same and row.chunk_generation in current)
    split = Chunk.plan(row.content, row.ext) if resplit and indexable else None
    links = plan_links(row.content) if needs_links(row, {stamps.links for stamps in accepted}) else None
    keeps_chunks = not resplit and row.chunk_generation == plain.chunks
    keeps_links = links is None and row.ext in MARKDOWN_EXTENSIONS and row.link_generation == plain.links
    return _PlannedEntry(row, indexable, resplit, keeps_chunks or keeps_links, split, links)


def _gather(work: _ChunkWork, entry: _PlannedEntry, given: list[Any]) -> None:
    """Add *entry*'s share to *work* from the answers its requests were given, in their order."""
    row = entry.row
    refusals = [answer.reason for answer in given if isinstance(answer, NoWorker)]
    if refusals:
        work.unparsed += 1
        work.reason = refusals[0]
    flip = _Flip(entry.indexable, plain=entry.keeps_plain or bool(refusals))
    work.flips.setdefault(flip, []).append((row.entry_id, row.version))
    if entry.resplit:
        work.resplit_ids.append(row.entry_id)
    if entry.split is not None:
        answer = given.pop(0) if entry.split.request is not None else None
        _count_fault(work.faults, entry.split.label, answer)
        pieces = Chunk.of_pieces(Path(row.path), entry.split.pieces(answer))
        work.chunk_rows.extend(
            {
                "entry_id": row.entry_id,
                "chunk_index": piece.chunk_index,
                "line_start": piece.line_start,
                "line_end": piece.line_end,
                "content_hash": piece.content_hash,
                "encoded": False,
                "content": piece.content,
            }
            for piece in pieces
        )
    if entry.links is not None:
        answer = given.pop(0) if entry.links.request is not None else None
        _count_fault(work.faults, "links", answer)
        work.links.append(LinkWork(row.entry_id, Path(row.path), entry.links.refs(answer)))


def _count_fault(faults: Counter[str], label: str, answer: Any) -> None:
    if isinstance(answer, Fault):
        faults[f"{label}:{answer.why}"] += 1


async def _carried_embeddings(
    session: AsyncSession, chunks: Table, work: _ChunkWork, profile: DialectProfile, membership_budget: int
) -> dict[str, list[float]]:
    """``content_hash → vector`` for the re-split entries' embedded rows whose hash a fresh row keeps."""
    wanted = {cast("str", row["content_hash"]) for row in work.chunk_rows}
    carried: dict[str, list[float]] = {}
    if not wanted:
        return carried
    for ids in chunked(work.resplit_ids, membership_budget):
        stmt = select(chunks.c.content_hash, chunks.c.embedding).where(
            membership(chunks.c.entry_id, ids, profile), chunks.c.embedding.isnot(None)
        )
        for row in await session.execute(stmt):
            if row.content_hash in wanted and row.content_hash not in carried:
                carried[row.content_hash] = list(row.embedding)
    return carried


async def _carry_embeddings(
    session: AsyncSession, chunks: Table, work: _ChunkWork, carried: dict[str, list[float]]
) -> None:
    """Land the carried vectors on the fresh rows by ``(entry, hash)`` — an UPDATE, never part of the bulk insert.

    The bulk insert may be a binary COPY, and a native vector column has
    no binary codec on that path; an executemany UPDATE binds the vector
    through the column's own type on every engine.
    """
    targets = {
        (cast("str", row["entry_id"]), cast("str", row["content_hash"]))
        for row in work.chunk_rows
        if cast("str", row["content_hash"]) in carried
    }
    stmt = (
        update(chunks)
        .where(chunks.c.entry_id == bindparam("b_entry"), chunks.c.content_hash == bindparam("b_hash"))
        .values(embedding=bindparam("b_vec"))
    )
    params = [{"b_entry": entry_id, "b_hash": digest, "b_vec": carried[digest]} for entry_id, digest in sorted(targets)]
    await session.execute(stmt, params)


def _doc_size(doc: tuple[int, str]) -> int:
    """The extract batcher's metering: content length, chars as byte proxy."""
    _row_id, content = doc
    return len(content)


def _feed_docs(builder: PostingsBuilder, batch: list[tuple[int, str]]) -> None:
    """Fold and feed one extract batch — the build's CPU, off the loop."""
    try:
        builder.add_raw_docs(batch)
    except UnicodeEncodeError:
        builder.add_docs([(row_id, folded_bytes(content)) for row_id, content in batch])


def _indexable(content: str) -> bool:
    data = normalize_content(content)
    if not (GRAM_SIZE <= len(data) <= MAX_INDEXABLE_BYTES):
        return False
    return distinct_gram_count(extension().gram_fold(data), MAX_DISTINCT_GRAMS) <= MAX_DISTINCT_GRAMS


async def _work_pending(
    session: AsyncSession, tables: VFSTables, current: Epoch | None, index_bounds: Sequence[ColumnElement[bool]] = ()
) -> bool:
    """A dirty live entry, fingerprint drift, live deltas to fold back into one epoch, or a re-split entry no
    epoch holds: the chunks of an entry whose text did not change can be cut again, and its ``encoded`` then stands
    while the index still names the rows that went. That read is made last, since no index serves it."""
    if current is None or not await _fingerprint_matches(session, tables, current):
        return True
    epochs = tables.gram_epochs
    deltas = select(literal(1)).where(epochs.c.base_epoch == current, epochs.c.published_at.isnot(None)).limit(1)
    if (await session.execute(deltas)).first() is not None:
        return True
    if (await session.execute(_pending_probe(tables.entry).where(*index_bounds))).first() is not None:
        return True
    return (await session.execute(_unpublished_probe(tables.entry).where(*index_bounds))).first() is not None


async def _fingerprint_matches(session: AsyncSession, tables: VFSTables, epoch: Epoch) -> bool:
    """Whether *epoch* was built under the running code's format and options."""
    epochs = tables.gram_epochs
    fingerprint = select(epochs.c.format_version, epochs.c.options_hash).where(epochs.c.epoch == epoch)
    row = (await session.execute(fingerprint)).one_or_none()
    return row is not None and row._tuple() == (INDEX_FORMAT_VERSION, index_options_hash())


async def _post_epoch(
    session: AsyncSession, tables: VFSTables, scan: Select[Any], epoch: Epoch, executor: Executor
) -> dict[str, int]:
    """Stream *scan*'s bodies into the postings builder in byte-bounded feeds and drain its grams under *epoch*.

    Answers the posted ``entry_id → version``. Content length in characters
    is the feed's byte proxy (exact for ASCII-dominant code); the fold
    itself runs inside the hop.
    """
    builder = postings_builder()
    covered: dict[str, int] = {}
    batcher: ByteBatcher[tuple[int, str]] = ByteBatcher(_doc_size, _EXTRACT_BATCH_BYTES)
    rows = await session.stream(scan.execution_options(yield_per=_SCAN_YIELD_ROWS))
    async for partition in rows.partitions(_SCAN_YIELD_ROWS):
        for row_id, entry_id, version, content in partition:
            covered[entry_id] = version
            full = batcher.add((row_id, content))
            if full is not None:
                await call_offloaded(executor, partial(_feed_docs, builder, full))
    final = batcher.flush()
    if final is not None:
        await call_offloaded(executor, partial(_feed_docs, builder, final))
    drain = partial(builder.next_posting_rows, epoch, ENCODING_DELTA_VARINT, _POSTING_BATCH_BYTES)
    while (drained := await call_offloaded(executor, drain)) is not None:
        await bulk_insert_tuples(session, tables.posting_list, _POSTING_COLUMNS, drained)
    return covered


def _delta_scans(
    tables: VFSTables, base: Epoch, index_bounds: Sequence[ColumnElement[bool]] = ()
) -> tuple[Select[Any], Select[Any]]:
    """The dirty live content rows awaiting the gram index, as two scans: the kept ones a live segment already
    posted, by ``(entry_id, version)`` alone, and the rest with their bodies, both in id order."""
    entry, content = tables.entry, tables.content
    dirty = (~entry.c.encoded, entry.c.chunked, entry.c.indexable, entry.c.deleted_at.is_(None), *index_bounds)
    kept = select(entry.c.entry_id, entry.c.version).where(*dirty, entry.c.indexed_epoch >= base)
    unposted = or_(entry.c.indexed_epoch.is_(None), entry.c.indexed_epoch < base)
    posting = select(entry.c.id, entry.c.entry_id, entry.c.version, content.c.content).select_from(
        tables.content_joined()
    )
    posting = posting.where(*dirty, unposted, content.c.content.isnot(None))
    return kept.order_by(entry.c.id), posting.order_by(entry.c.id)


async def _flip_flags(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: list[tuple[str, int]],
    *,
    assignments: dict[str, Any],
    stamp: dict[str, Any] | None = None,
) -> None:
    """Version-guarded set-based flag stamp; a miss leaves rows scan-side.

    Set-based on every declared engine — a VALUES join where the profile
    proves it, a row-constructor IN where tuples are accepted — because
    the per-pair executemany degrades to one round trip per row on some
    drivers. The executemany stays as the generic floor.
    A flip lands only on a live row, since a delete's descendants and a
    restore's members change ``deleted_at`` with no version bump. With a
    *stamp*, its columns land on every row whose ``entry_id`` matches and
    the version and liveness guard moves into a CASE on each assignment.
    """
    if not pairs:
        return
    live = entry.c.deleted_at.is_(None)
    dialect = session.get_bind().dialect
    if supports_values_update(profile, dialect):
        per_statement = statement_budget(
            lambda rows: _values_flip_stmt(entry, rows, assignments=assignments, stamp=stamp),
            pairs[0],
            dialect,
            parameter_budget=parameter_budget,
            row_width=2,
            row_cap=membership_budget,
        )
        for chunk in chunked(pairs, per_statement):
            await session.execute(_values_flip_stmt(entry, chunk, assignments=assignments, stamp=stamp))
        return
    if profile.tuple_in:
        # Rows found by entry_id and liveness kept in a CASE: SQLite walks on the pairs alone or on deleted_at.
        for chunk in chunked(pairs, max(1, membership_budget // 3)):
            pair = tuple_(entry.c.entry_id, entry.c.version).in_(chunk)
            selected = update(entry).where(membership(entry.c.entry_id, [eid for eid, _ver in chunk], profile))
            if stamp is None:
                await session.execute(selected.where(pair).values(**_guarded(entry, live, assignments)))
            else:
                await session.execute(selected.values(**_guarded(entry, and_(pair, live), assignments), **stamp))
        return
    matched = and_(entry.c.version == bindparam("b_ver"), live)
    stmt = update(entry).where(entry.c.entry_id == bindparam("b_id"))
    if stamp is None:
        stmt = stmt.where(matched).values(**assignments)
    else:
        stmt = stmt.values(**_guarded(entry, matched, assignments), **stamp)
    await session.execute(stmt, [{"b_id": eid, "b_ver": ver} for eid, ver in pairs])


def _values_flip_stmt(
    entry: Table, rows: Sequence[tuple[str, int]], *, assignments: dict[str, Any], stamp: dict[str, Any] | None
) -> Update:
    """One guarded flag stamp over a VALUES join carrying *rows*, landing on live rows alone, or with a *stamp*
    landing on every matched row and guarding the flags in a CASE."""
    incoming = values(
        column("v_id", entry.c.entry_id.type),
        column("v_ver", entry.c.version.type),
        name="incoming",
    ).data(list(rows))
    matched = and_(entry.c.version == incoming.c.v_ver, entry.c.deleted_at.is_(None))
    selected = update(entry).where(entry.c.entry_id == incoming.c.v_id)
    if stamp is None:
        return selected.where(matched).values(**assignments)
    return selected.values(**_guarded(entry, matched, assignments), **stamp)


def _guarded(entry: Table, matched: ColumnElement[bool], assignments: dict[str, Any]) -> dict[str, Any]:
    """Each assignment as a CASE that takes its value only where *matched* holds, its own column otherwise."""
    return {name: case((matched, value), else_=entry.c[name]) for name, value in assignments.items()}


def _pending_probe(entry: Table) -> Select[tuple[int]]:
    """Row-presence probe for entries awaiting encoding, legal on every dialect.

    Kept as row presence — a bare ``SELECT EXISTS (...)`` is invalid on
    engines where an EXISTS predicate may only sit inside a WHERE.
    """
    return (
        select(literal(1))
        .where(entry.c.chunked, ~entry.c.encoded, entry.c.indexable, entry.c.deleted_at.is_(None))
        .limit(1)
    )


def _unpublished_probe(entry: Table) -> Select[tuple[int]]:
    """Row-presence probe for entries split again since the epoch that holds them was published."""
    return (
        select(literal(1))
        .where(
            entry.c.encoded,
            entry.c.chunked,
            entry.c.indexable,
            entry.c.indexed_epoch.is_(None),
            entry.c.deleted_at.is_(None),
        )
        .limit(1)
    )
