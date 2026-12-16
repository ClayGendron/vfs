"""The embed step of ``rebuild`` — fill ``chunks.embedding`` in short, resumable batches.

Embedding is one of the indexes vfs builds, so it runs under the same
``rebuild`` call as the chunks, grams and lexical postings — but not as
one of their phases. A 10,000-file store is ~10⁵ chunks and, against a
hosted provider at a low rate-limit tier, tens of minutes of network
wait: no writer transaction spans that, and the event loop is never
held. The step is a streaming loop instead: a short read selects one
page of ``embedding IS NULL`` rows past the last id seen (keyset, so
the loop always advances), the page is cut into token- and
input-bounded batches, the batches embed with **no transaction open**
under a small semaphore, and a short write lands each vector with
``UPDATE … WHERE id = :id AND embedding IS NULL`` — a rival's identical
write is a no-op. Between pages the lease's ``lost`` flag is checked; a
crash loses at most the batches in flight, and the next run resumes at
the first NULL row.

Two laws keep the provider bill honest. **The chunk row is the cache**:
before a batch is sent, any already-embedded row sharing a
``content_hash`` — a license header, a vendored copy — lends its vector
(:func:`cached_vectors`), and ``chunk_dirty`` carries vectors across a
re-split onto the fresh rows with the same hash. **Identity is
durable**: the meta row names the space the stored vectors live in;
when the configured provider differs, every embedding is cleared and
the pair re-stamped by the first batch written under the new identity
(:func:`clear_embeddings`) — model swap is a re-embed by the verb that
owns regeneration, never a read-time migration.

A batch the provider **refuses for its input** (HTTP 400, 413 or 422 with
no ``Retry-After``) is halved until its acceptable rows embed; a row still
refused alone is a candidate refusal. A page's candidates are recorded
only after one canary request, sent once the page's batches have all
answered, succeeds: a provider refusing a fixed short text is failing,
not refusing content, and the step ends as for any transient failure.
Recorded refusals live in ``vfs_embed_refusals``, keyed by the text's
hash with the model and its declared caps, so a refused text is never
sent again while those stand, across re-splits, twins and files; a
model change clears them, and a changed cap is a new key.
"""

from __future__ import annotations

import asyncio
import json
import math
from asyncio import sleep
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    LargeBinary,
    Text,
    and_,
    bindparam,
    cast,
    delete,
    exists,
    func,
    insert,
    literal,
    select,
    update,
)

from vfs.models.rows import PGVECTOR_INDEX_MAX_DIMENSION
from vfs.results import EmbeddingReport, ErrorKind, Maintenance, ResultError, Severity, classified
from vfs.storage.backends.database.dialects import PGVECTOR_ANN_VERSION, PGVECTOR_ITERATIVE_SCAN, chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.pages import covered_chunk_page
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.search import VectorLeg

if TYPE_CHECKING:
    from collections import OrderedDict
    from collections.abc import Awaitable, Callable, Iterator, Sequence

    from sqlalchemy import Select, Table, Update
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.embedding import EmbeddingProvider
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.engine import EngineHost

EMBED_CONCURRENCY: Final = 4
"""Provider requests in flight per rebuild; TPM binds long before latency, so more buys only 429s."""

EMBED_PAGE_ROWS: Final = 4_096
"""Chunk rows one short read selects — bounds the loop's residency, never the corpus."""

EMBED_TIMEOUT_SECONDS: Final = 120.0
"""One provider request's wall budget; a hung socket ends the step classified, not stalled."""

EMBED_HEADROOM: Final = (5, 6)
"""The fraction of a token cap a batch plans to — provider counts drift past any estimate."""

RETRY_AFTER_CAP_SECONDS: Final = 60.0
"""The longest one ``Retry-After`` is honoured for before the step gives the rest to the next run."""

EMBED_CANARY: Final = "vfs embedding canary"
"""The fixed text sent once per page that would record a refusal: refused too, the provider is failing."""

_INPUT_REFUSAL_STATUSES: Final = frozenset({400, 413, 422})

_UNDECLARED_CAP: Final = -1

ChunkId = int
ContentHash = str

Identity = tuple[str, int]
"""``(model_id, dimension)`` — the pair the meta row stamps."""

RefusalKey = tuple[str, int, int]
"""``(model_id, max_input_tokens, max_batch_tokens)`` a refusal holds under, ``-1`` for an undeclared cap."""


class EmbedRow(NamedTuple):
    """One unembedded chunk: its id, its body hash, its text, its entry."""

    id: ChunkId
    content_hash: ContentHash | None
    content: str
    entry_id: str | None = None


@dataclass
class EmbedReport:
    """What the step did, counted as it runs — the ``embedding`` report of the pass's answer."""

    embedded: int = 0
    cached: int = 0
    tokens: int = 0
    requests: int = 0
    truncated: int = 0
    unembedded: int = 0
    refused: int = 0
    stopped_by: str | None = None
    """The provider failure that ended the step early, if one did."""
    refusal: str | None = None
    """The first input refusal the step recorded, for the warning."""

    def embedding(self, model_id: str) -> EmbeddingReport:
        """The counts, beside the model they were embedded with, as the ``embedding`` report the answer holds."""
        return EmbeddingReport(
            model=model_id,
            embedded=self.embedded,
            cached=self.cached,
            tokens=self.tokens,
            requests=self.requests,
            truncated=self.truncated,
            unembedded=self.unembedded,
            refused=self.refused,
        )


# ---------------------------------------------------------------------------
# Batching — the token-bounded sibling of ``byte_chunked``
# ---------------------------------------------------------------------------


def token_batched(rows: Sequence[EmbedRow], provider: EmbeddingProvider) -> Iterator[list[EmbedRow]]:
    """*rows* cut into batches within the provider's input and token caps, in order.

    Tokens are the provider's own estimate metered against
    ``max_batch_tokens`` with :data:`EMBED_HEADROOM` (~5/6 of the cap);
    inputs against ``max_batch_inputs`` exactly. A row over the token
    budget on its own rides alone — the budget shapes batches, never
    eligibility — and the provider's per-input cap decides its fate.
    """
    budget = None if provider.max_batch_tokens is None else _with_headroom(provider.max_batch_tokens)
    batch: list[EmbedRow] = []
    spent = 0
    for row in rows:
        cost = provider.estimate_tokens(row.content)
        full = len(batch) >= provider.max_batch_inputs or (budget is not None and batch and spent + cost > budget)
        if full:
            yield batch
            batch, spent = [], 0
        batch.append(row)
        spent += cost
    if batch:
        yield batch


def refusal_key(provider: EmbeddingProvider) -> RefusalKey:
    """The provider facts a refusal depends on: its model and its declared caps."""

    def declared(cap: int | None) -> int:
        return _UNDECLARED_CAP if cap is None else cap

    return (provider.model_id, declared(provider.max_input_tokens), declared(provider.max_batch_tokens))


def truncated_for(text: str, provider: EmbeddingProvider) -> str:
    """*text* cut to the provider's per-input cap by its own estimator; unchanged when it fits."""
    cap = provider.max_input_tokens
    if cap is None or provider.estimate_tokens(text) <= cap:
        return text
    keep = len(text)
    while keep > 0 and provider.estimate_tokens(text[:keep]) > cap:
        keep = int(keep * cap / provider.estimate_tokens(text[:keep]))
    return text[:keep]


# ---------------------------------------------------------------------------
# The statements — every one short, none growing with the corpus
# ---------------------------------------------------------------------------


async def read_identity(session: AsyncSession, tables: VFSTables) -> Identity | None:
    """The stamped ``(model_id, dimension)``, or ``None`` before the first embed."""
    meta = tables.meta
    row = (
        await session.execute(select(meta.c.embedding_model, meta.c.embedding_dimension).where(meta.c.id == 1))
    ).one_or_none()
    if row is None or row.embedding_model is None or row.embedding_dimension is None:
        return None
    return (row.embedding_model, row.embedding_dimension)


async def clear_embeddings(session: AsyncSession, tables: VFSTables) -> Maintenance:
    """The migration: every vector NULL and the identity unstamped, in one writer transaction."""
    await session.execute(update(tables.chunks).values(embedding=None))
    await session.execute(delete(tables.embed_refusals))
    await session.execute(
        update(tables.meta).where(tables.meta.c.id == 1).values(embedding_model=None, embedding_dimension=None)
    )
    return Maintenance(ops=("rebuild",))


async def select_unembedded(
    session: AsyncSession, tables: VFSTables, after: ChunkId, limit: int, key: RefusalKey, profile: DialectProfile
) -> list[EmbedRow]:
    """The next *limit* live, chunked entries' rows past *after* with no vector and no refusal, ascending id."""
    stmt = unembedded_page(tables, after, limit, key, profile)
    return [EmbedRow(row.id, row.content_hash, row.content, row.entry_id) for row in await session.execute(stmt)]


def unembedded_page(
    tables: VFSTables, after: ChunkId, limit: int, key: RefusalKey, profile: DialectProfile
) -> Select[Any]:
    """The keyset page :func:`select_unembedded` reads, in the shape *profile* declares for a covered chunk page."""
    chunks, entry = tables.chunks, tables.entry
    return covered_chunk_page(
        tables,
        profile,
        [chunks.c.id, chunks.c.content_hash, chunks.c.content, chunks.c.entry_id],
        [entry.c.chunked, entry.c.deleted_at.is_(None)],
        after=after,
        limit=limit,
        chunk_terms=[chunks.c.embedding.is_(None), ~_refused(tables, key)],
    )


class PassRows(NamedTuple):
    """A refresh's own chunk rows still without a vector: the ids to embed, and the rows whose text is refused."""

    ids: list[ChunkId]
    refused: int


async def pass_unembedded(
    session: AsyncSession,
    tables: VFSTables,
    key: RefusalKey,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
) -> PassRows:
    """The rows without a vector of *entry_ids*' live, chunked entries, and which of their texts are refused.

    Two reads, each keyed by what the pass holds: the rows through
    ``entry_id`` on both tables, then the refusals by their key over the
    rows' hashes. Neither orders nor limits, so no planner walks a key in
    order whatever its statistics say, and no read reaches past the pass.

    The refusal probe joins ``json_each`` on SQLite, uses :func:`membership`
    on Postgres, and falls back to typed-cast ``IN`` on the generic floor;
    each batch is chunked by *membership_budget*.

    It holds an id and a 64-character hash for every chunk row the pass
    left without a vector, about 0.3 KB a row, so about 120 MB for a
    45,000-file pass; the direction is to embed each committed slice's
    rows as it commits.
    """
    rows = await _pass_rows(session, tables, profile, membership_budget, entry_ids)
    refusals = tables.embed_refusals
    refused: set[ContentHash] = set()
    texts = sorted({row.content_hash for row in rows if row.content_hash is not None})
    for hashes in chunked(texts, membership_budget):
        stmt = _refusals_probe_stmt(refusals, hashes, key, profile)
        refused.update((await session.execute(stmt)).scalars())
    kept = sorted(row.id for row in rows if row.content_hash not in refused)
    return PassRows(kept, len(rows) - len(kept))


def _refusals_probe_stmt(
    refusals: Table, hashes: Sequence[ContentHash], key: RefusalKey, profile: DialectProfile
) -> Select[Any]:
    """Primary-key lookup of refused *hashes* under *key*, avoiding per-hash CAST ASTs on known dialects."""
    model_id, input_cap, batch_cap = key
    if profile.range_source == "json_each":
        u_rows = func.json_each(json.dumps(list(hashes))).table_valued("value", name="h_ids")
        on = and_(
            refusals.c.content_hash == u_rows.c.value,
            refusals.c.model_id == model_id,
            refusals.c.max_input_tokens == input_cap,
            refusals.c.max_batch_tokens == batch_cap,
        )
        return select(refusals.c.content_hash).select_from(pinned_join(u_rows, refusals, on, profile))
    if profile.range_source == "unnest":
        keyed = membership(refusals.c.content_hash, hashes, profile)
    else:
        # Each key cast to the column's type, so it binds as the key does and the column is never converted.
        keyed = refusals.c.content_hash.in_([cast(literal(text), refusals.c.content_hash.type) for text in hashes])
    return select(refusals.c.content_hash).where(
        keyed,
        refusals.c.model_id == model_id,
        refusals.c.max_input_tokens == input_cap,
        refusals.c.max_batch_tokens == batch_cap,
    )


async def select_pass_page(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, chunk_ids: Sequence[ChunkId]
) -> list[EmbedRow]:
    """The rows of *chunk_ids*, one page of :func:`pass_unembedded`'s ids, read by the primary key, ascending id."""
    chunks = tables.chunks
    columns = (chunks.c.id, chunks.c.content_hash, chunks.c.content, chunks.c.entry_id)
    stmt = select(*columns).where(membership(chunks.c.id, chunk_ids, profile), chunks.c.embedding.is_(None))
    found = await session.execute(stmt.order_by(chunks.c.id))
    return [EmbedRow(row.id, row.content_hash, row.content, row.entry_id) for row in found]


async def cached_vectors(
    session: AsyncSession,
    tables: VFSTables,
    hashes: Sequence[ContentHash],
    profile: DialectProfile,
    membership_budget: int,
) -> dict[ContentHash, list[float]]:
    """One stored vector per hash in *hashes* that some embedded row already carries.

    Two chunked probes: the lowest embedded id per hash, then those
    rows' vectors — so a hash shared by a thousand copies costs one
    vector, not a thousand.
    """
    chunks = tables.chunks
    lowest: dict[ContentHash, ChunkId] = {}
    for page in chunked(list(dict.fromkeys(hashes)), membership_budget):
        stmt = (
            select(chunks.c.content_hash, func.min(chunks.c.id))
            .where(membership(chunks.c.content_hash, page, profile), chunks.c.embedding.isnot(None))
            .group_by(chunks.c.content_hash)
        )
        lowest.update({row[0]: row[1] for row in await session.execute(stmt)})
    found: dict[ContentHash, list[float]] = {}
    for page in chunked(sorted(lowest.values()), membership_budget):
        stmt = select(chunks.c.content_hash, chunks.c.embedding).where(membership(chunks.c.id, page, profile))
        found.update({row.content_hash: list(row.embedding) for row in await session.execute(stmt)})
    return found


async def write_vectors(
    session: AsyncSession,
    tables: VFSTables,
    pairs: Sequence[tuple[ChunkId, list[float]]],
    stamp: Identity | None,
    *,
    refused: Sequence[ContentHash],
    key: RefusalKey,
    profile: DialectProfile,
    membership_budget: int,
) -> Maintenance:
    """Land *pairs* on rows still NULL, stamping *stamp* on the meta row when it is unclaimed.

    *refused* hashes are recorded under *key* in the same transaction:
    deleted first in chunks of *membership_budget*, then inserted once
    each, so a text refused again under a new key takes the new key and
    the insert never meets the primary key.

    On engines declaring ``range_source == "unnest"`` (Postgres), vectors land
    in one 2-parameter ``unnest`` UPDATE per chunk; elsewhere one executemany.
    """
    chunks = tables.chunks
    if pairs:
        if profile.range_source == "unnest":
            dialect = session.get_bind().dialect
            for chunk in chunked(pairs, membership_budget):
                await session.execute(_write_vectors_unnest_stmt(chunks, chunk, dialect))
        else:
            stmt = (
                update(chunks)
                .where(chunks.c.id == bindparam("b_id"), chunks.c.embedding.is_(None))
                .values(embedding=bindparam("b_vec"))
            )
            await session.execute(stmt, [{"b_id": chunk_id, "b_vec": vector} for chunk_id, vector in pairs])
    if stamp is not None:
        meta = tables.meta
        model_id, dimension = stamp
        await session.execute(
            update(meta)
            .where(meta.c.id == 1, meta.c.embedding_model.is_(None))
            .values(embedding_model=model_id, embedding_dimension=dimension)
        )
    hashes = list(dict.fromkeys(refused))
    if hashes:
        table = tables.embed_refusals
        for page in chunked(hashes, membership_budget):
            await session.execute(delete(table).where(membership(table.c.content_hash, page, profile)))
        model_id, input_cap, batch_cap = key
        rows = [
            {"content_hash": h, "model_id": model_id, "max_input_tokens": input_cap, "max_batch_tokens": batch_cap}
            for h in hashes
        ]
        await session.execute(insert(table), rows)
    return Maintenance(ops=("rebuild",))


def _write_vectors_unnest_stmt(chunks: Table, rows: Sequence[tuple[ChunkId, list[float]]], dialect: Any) -> Update:
    """Two-bind ``unnest`` UPDATE landing *rows* of ``(chunk_id, vector)`` on Postgres."""
    bp = chunks.c.embedding.type.dialect_impl(dialect).bind_processor(dialect)
    encoded = [vector if bp is None else bp(vector) for _chunk_id, vector in rows]
    vec_bind = (
        bindparam("u_vecs", encoded, type_=ARRAY(LargeBinary))
        if isinstance(encoded[0], (bytes, bytearray, memoryview))
        else bindparam("u_vecs", encoded, type_=ARRAY(Text))
    )
    incoming = (
        func.unnest(
            bindparam("u_ids", [chunk_id for chunk_id, _vector in rows], type_=ARRAY(BigInteger)),
            vec_bind,
        )
        .table_valued("v_id", "v_vec")
        .render_derived(name="incoming")
    )
    return (
        update(chunks)
        .where(chunks.c.id == incoming.c.v_id, chunks.c.embedding.is_(None))
        .values(embedding=cast(incoming.c.v_vec, chunks.c.embedding.type))
    )


async def count_unembedded(session: AsyncSession, tables: VFSTables, key: RefusalKey) -> int:
    """Live, chunked entries' rows still without a vector and not refused — the ``unembedded`` count."""
    return await _count_null(session, tables, ~_refused(tables, key))


async def count_refused(session: AsyncSession, tables: VFSTables, key: RefusalKey) -> int:
    """Live, chunked entries' rows without a vector whose text is refused under *key* — the ``refused`` count."""
    return await _count_null(session, tables, _refused(tables, key))


async def refused_paths(
    session: AsyncSession, tables: VFSTables, entry_ids: Sequence[str], profile: DialectProfile, membership_budget: int
) -> list[str]:
    """The paths of *entry_ids*, in their order, read in chunks of *membership_budget*."""
    entry = tables.entry
    paths: dict[str, str] = {}
    for page in chunked(list(dict.fromkeys(entry_ids)), membership_budget):
        stmt = select(entry.c.entry_id, entry.c.path).where(membership(entry.c.entry_id, page, profile))
        paths.update({row.entry_id: row.path for row in await session.execute(stmt)})
    return [paths[entry_id] for entry_id in dict.fromkeys(entry_ids) if entry_id in paths]


# ---------------------------------------------------------------------------
# One page's worth of provider calls
# ---------------------------------------------------------------------------


class Embedding(NamedTuple):
    """A page's outcome: vectors landed per chunk id, the failure that cut it short, the rows refused."""

    vectors: list[tuple[ChunkId, list[float]]]
    failure: BaseException | None
    refused: tuple[EmbedRow, ...] = ()


async def embed_page(
    page: Sequence[EmbedRow],
    provider: EmbeddingProvider,
    known: dict[ContentHash, list[float]],
    report: EmbedReport,
    semaphore: asyncio.Semaphore,
    *,
    timeout: float = EMBED_TIMEOUT_SECONDS,
) -> Embedding:
    """Vectors for every row of *page*: lent from *known* by hash, else embedded in batches.

    Rows sharing a hash embed once; each request runs under *semaphore*
    with its own *timeout*, one ``Retry-After`` honoured by sleeping. A
    batch refused for its input is halved outside the semaphore until
    its rows embed or stand refused alone; those candidates, with their
    in-page twins, come back as ``refused`` only when the page met no
    transient failure and the canary answered. A transient failure ends
    the page — the batches and halves already answered still land.
    """
    vectors: list[tuple[ChunkId, list[float]]] = []
    pending: list[EmbedRow] = []
    seen: set[ContentHash] = set()
    for row in page:
        if row.content_hash is not None and row.content_hash in known:
            vectors.append((row.id, known[row.content_hash]))
            report.cached += 1
        elif row.content_hash is None or row.content_hash not in seen:
            pending.append(row)
            if row.content_hash is not None:
                seen.add(row.content_hash)
    by_hash: dict[ContentHash, list[ChunkId]] = {}
    for row in page:
        if row.content_hash is not None and row.content_hash not in known:
            by_hash.setdefault(row.content_hash, []).append(row.id)
    texts = {row.id: truncated_for(row.content, provider) for row in pending}
    report.truncated += sum(1 for row in pending if len(texts[row.id]) != len(row.content))
    refusals: list[BaseException] = []

    async def one(batch: list[EmbedRow]) -> Embedding:
        try:
            async with semaphore:
                answer = await _embed_with_retry(provider, [texts[row.id] for row in batch], timeout)
        except Exception as exc:
            # Halved outside the semaphore, so refused batches never hold slots while they wait.
            if not _input_refusal(exc):
                return Embedding([], exc)
            refusals.append(exc)
            if len(batch) == 1:
                return Embedding([], None, tuple(batch))
            middle = len(batch) // 2
            left = await one(batch[:middle])
            if left.failure is not None:
                return left
            right = await one(batch[middle:])
            # A half that answered lands beside its sibling's failure.
            return Embedding(left.vectors + right.vectors, right.failure, left.refused + right.refused)
        report.requests += 1
        report.tokens += answer.tokens
        landed: list[tuple[ChunkId, list[float]]] = []
        for row, vector in zip(batch, answer.vectors, strict=True):
            unit = unit_vector(vector)
            targets = by_hash.get(row.content_hash, [row.id]) if row.content_hash is not None else [row.id]
            for target in targets:
                landed.append((target, unit))
                if row.content_hash is not None:
                    known[row.content_hash] = unit
            report.embedded += 1
            report.cached += len(targets) - 1
        return Embedding(landed, None)

    failure: BaseException | None = None
    candidates: list[EmbedRow] = []
    # A provider's malformed answer raises past `one`; it fails the page classified, never raw.
    batches = token_batched(pending, provider)
    for outcome in await asyncio.gather(*(one(batch) for batch in batches), return_exceptions=True):
        if isinstance(outcome, BaseException):
            failure = failure or outcome
            continue
        failure = failure or outcome.failure
        vectors.extend(outcome.vectors)
        candidates.extend(outcome.refused)
    if failure is not None or not candidates:
        return Embedding(vectors, failure)
    try:
        async with semaphore:
            await asyncio.wait_for(provider.embed_documents([EMBED_CANARY]), timeout)
    except Exception:
        return Embedding(vectors, refusals[0])
    report.refusal = report.refusal or f"{type(refusals[0]).__name__}: {refusals[0]}"
    refused_hashes = {row.content_hash for row in candidates if row.content_hash is not None}
    return Embedding(vectors, None, tuple(row for row in page if row.content_hash in refused_hashes))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _with_headroom(cap: int) -> int:
    numerator, denominator = EMBED_HEADROOM
    return max(1, cap * numerator // denominator)


def unit_vector(vector: Sequence[float]) -> list[float]:
    """The vector scaled to unit length — cosine becomes a dot product; a zero vector stays zero."""
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        return list(vector)
    return [value / norm for value in vector]


async def _embed_with_retry(provider: EmbeddingProvider, texts: list[str], timeout: float) -> Any:
    """One request under *timeout*; a refusal naming ``Retry-After`` is slept once and retried.

    The sleep is this module's own name, so a test can make the retry
    instant without touching the loop's other sleepers (the lease heartbeat).
    """
    try:
        return await asyncio.wait_for(provider.embed_documents(texts), timeout)
    except Exception as exc:
        delay = _retry_after_seconds(exc)
        if delay is None:
            raise
        await sleep(min(delay, RETRY_AFTER_CAP_SECONDS))
        return await asyncio.wait_for(provider.embed_documents(texts), timeout)


def _refused(tables: VFSTables, key: RefusalKey) -> Any:
    """Whether a chunk's text has a refusal under *key*, as a correlated ``EXISTS``."""
    chunks, table = tables.chunks, tables.embed_refusals
    model_id, input_cap, batch_cap = key
    return exists().where(
        table.c.content_hash == chunks.c.content_hash,
        table.c.model_id == model_id,
        table.c.max_input_tokens == input_cap,
        table.c.max_batch_tokens == batch_cap,
    )


async def _count_null(session: AsyncSession, tables: VFSTables, refusal: Any) -> int:
    """Live, chunked entries' rows without a vector that meet *refusal*."""
    chunks, entry = tables.chunks, tables.entry
    stmt = (
        select(func.count())
        .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
        .where(chunks.c.embedding.is_(None), entry.c.chunked, entry.c.deleted_at.is_(None), refusal)
    )
    return (await session.execute(stmt)).scalar_one()


class _PassRow(NamedTuple):
    id: ChunkId
    content_hash: ContentHash | None


async def _pass_rows(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, budget: int, entry_ids: Sequence[str]
) -> list[_PassRow]:
    """The rows without a vector of *entry_ids*' live, chunked entries, one membership slice of the entries a read."""
    chunks, entry = tables.chunks, tables.entry
    joined = chunks.join(entry, entry.c.entry_id == chunks.c.entry_id)
    rows: list[_PassRow] = []
    for ids in chunked(list(dict.fromkeys(entry_ids)), budget):
        stmt = (
            select(chunks.c.id, chunks.c.content_hash)
            .select_from(joined)
            .where(membership(chunks.c.entry_id, ids, profile), chunks.c.embedding.is_(None))
            .where(entry.c.chunked, entry.c.deleted_at.is_(None))
        )
        rows.extend(_PassRow(row.id, row.content_hash) for row in await session.execute(stmt))
    return rows


def _input_refusal(exc: BaseException) -> bool:
    """An HTTP 400, 413 or 422 with no ``Retry-After``: the provider refused the batch's input."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return status in _INPUT_REFUSAL_STATUSES and _retry_after_seconds(exc) is None


def _retry_after_seconds(exc: BaseException) -> float | None:
    """The ``Retry-After`` seconds an HTTP-shaped exception carries, if any."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    raw = headers.get("retry-after-ms") or headers.get("retry-after")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value / 1000.0 if headers.get("retry-after-ms") else value


def ann_indexed(host: EngineHost) -> bool:
    """Whether *host* provisions an ANN index — pgvector's, within its width cap, today."""
    native = host.native_embedding
    return host.profile.name == "postgresql" and native is not None and native.dimension <= PGVECTOR_INDEX_MAX_DIMENSION


async def vector_leg_for(
    host: EngineHost,
    embed_query: Callable[[EmbeddingProvider, str], Awaitable[list[float]]],
    query: str,
    *,
    scoped: bool,
) -> tuple[VectorLeg | None, list[ResultError]]:
    """Embed *query* in *host*'s space and name the tier that will serve it.

    No provider, a stale stored space, or a provider that fails to embed the query each answer ``None`` with a
    record — the lexical leg alone serves, and the envelope says why.
    """
    provider = host.embedder
    if provider is None:
        note = classified(
            ErrorKind.unavailable,
            severity=Severity.info,
            detail="no embedding provider is configured; the lexical leg alone answered",
            data={"leg": "vector", "reason": "no_provider"},
        )
        return None, [note]
    stored = host.embedding_identity
    if host.embedding_stale and stored is not None:
        note = classified(
            ErrorKind.conflict,
            severity=Severity.warning,
            detail=(
                f"the stored embeddings belong to {stored[0]!r} at {stored[1]} but the mount is configured for "
                f"{provider.model_id!r}; the lexical leg alone answered; run rebuild to migrate"
            ),
            data={
                "leg": "vector",
                "reason": "stale_identity",
                "stored": stored[0],
                "configured": provider.model_id,
            },
        )
        return None, [note]
    try:
        embedded = await embed_query(provider, query)
    except Exception as exc:  # the provider's failure is an operating condition, never a raise
        note = classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail=f"embedding the query failed ({type(exc).__name__}: {exc}); the lexical leg alone answered",
            retryable=True,
            data={"leg": "vector", "reason": "embed_failed", "provider": provider.model_id},
        )
        return None, [note]
    profile = host.profile
    indexed = host.native_embedding is not None and ann_indexed(host)
    filled = (host.vector_version or ()) >= PGVECTOR_ANN_VERSION
    ann = profile.vector_distance == "ann" and indexed and filled and (not scoped or profile.ann_honours_scope)
    prelude = PGVECTOR_ITERATIVE_SCAN if ann else None
    return VectorLeg(embedded, provider.model_id, "native_ann" if ann else "native_exact", prelude), []


async def embed_query_cached(
    cache: OrderedDict[tuple[str, str], list[float]],
    provider: EmbeddingProvider,
    query: str,
    *,
    wall_seconds: float,
    limit: int,
) -> list[float]:
    """Return *query*'s unit vector, memoised per space under *wall_seconds*."""
    key = (provider.model_id, query)
    cached = cache.get(key)
    if cached is not None:
        cache.move_to_end(key)
        return cached
    vector = unit_vector(await asyncio.wait_for(provider.embed_query(query), wall_seconds))
    cache[key] = vector
    while len(cache) > limit:
        cache.popitem(last=False)
    return vector
