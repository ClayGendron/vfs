"""Shared by every spike of study 11: databases, the write with its index rows, the settle step, and a slow provider.

``FreshSQLite`` and ``FreshPostgres`` are the tree's storages with three functions of ``writes`` wrapped in this process:
a text write also lands its chunk rows (kept by hash), its fresh row (signature and words) and the entry's chunk stamps, all
in the write's own transaction. ``settle`` fills the vectors of named entries. Nothing under ``src/`` is edited.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import pathlib
import random
import sys
import time
from collections import Counter, defaultdict
from contextvars import ContextVar
from hashlib import sha256
from types import SimpleNamespace
from typing import NamedTuple

import asyncpg
from sqlalchemy import Column, Integer, LargeBinary, Table, bindparam, delete, func, select, text, update

from vfs import PostgresStorage, SQLiteStorage
from vfs.embedding import Embedded, HashEmbeddingProvider
from vfs.models.chunk import Chunk
from vfs.models.chunking import chunk_generation
from vfs.models.lexical import tokenize
from vfs.models.rows import ULIDKey
from vfs.offload import call_offloaded, offload_pool
from vfs.paths import Path
from vfs.storage.backends.database import backend, writes
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.commits import commit
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.embed import (
    EmbedReport,
    EmbedRow,
    cached_vectors,
    embed_page,
    read_identity,
)
from vfs.storage.backends.database.indexing import _indexable
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.render import RenderReport, RenderRow, land_renderings, load_blobs, render_rows

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE / "results"
SCRATCH = pathlib.Path("/tmp/claude-0/s/006390282487/scratchpad/11") / pathlib.Path(sys.argv[0]).stem
PG = "vfs:vfs@localhost:15419"
sys.path[:0] = [str(HERE.parent / "06-embed"), str(HERE.parent / "02-baseline")]

GRAMMAR_LIMIT = 256 * 1024
"""Characters past which a body is cut by the plain splitter, when ``bounded`` is set."""


def save(name: str, data: object) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=1, default=str) + "\n")


def spread(seconds: list[float], *, tail: int = 200) -> dict:
    """Milliseconds at p50, p95 and, from *tail* samples up, p99; always the count and the worst."""
    ordered = sorted(seconds)

    def at(q: float) -> float:
        return round(ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)] * 1e3, 2)

    out = {"n": len(ordered), "p50": at(0.5), "p95": at(0.95), "max": round(ordered[-1] * 1e3, 2)}
    return out | ({"p99": at(0.99)} if len(ordered) >= tail else {})


# ---------------------------------------------------------------------------
# What a text write derives
# ---------------------------------------------------------------------------


class Derived(NamedTuple):
    eligible: bool
    pieces: list[tuple[str, int, int, str]]  # text, first line, last line, hash
    fresh: dict[str, object] | None
    seconds: dict[str, float]


def signature(body: str) -> tuple[int, bytes]:
    """The first round's signature, 2.5 bits a trigram. A Python stand-in: its time is reported apart."""
    data = body.lower().encode("utf-8", "surrogatepass")
    grams = {data[i : i + 3] for i in range(len(data) - 2)}
    lg = max(9, (len(grams) * 5 // 2 - 1).bit_length())
    out, shift = bytearray(1 << (lg - 3)), 32 - lg
    for gram in grams:
        at = ((int.from_bytes(gram, "big") * 0x9E3779B1) & 0xFFFFFFFF) >> shift
        out[at >> 3] |= 1 << (at & 7)
    return lg, bytes(out)


def split_all(bodies: list[tuple[str, str, str | None]], *, bounded: bool) -> dict[str, list[Chunk]]:
    """Many bodies' chunks in one call, which the engine parses in parallel."""
    batch = [(Path("/x/file"), b, None if bounded and len(b) > GRAMMAR_LIMIT else ext) for _, b, ext in bodies]
    return dict(zip((digest for digest, *_ in bodies), Chunk.split_batch(batch), strict=True))


def derive(body: str, ext: str | None, *, bounded: bool, signed: bool = True, cut: list[Chunk] | None = None) -> Derived:
    """Chunks, signature and words of one body; ``signed`` off leaves the stand-in signature at its smallest size."""
    clock, spent = time.perf_counter, {}
    began = clock()
    eligible = _indexable(body)
    spent["gate"] = clock() - began
    if not eligible:
        return Derived(False, [], None, spent)
    began = clock()
    plain = bounded and len(body) > GRAMMAR_LIMIT
    cut = Chunk.split_batch([(Path("/x/file"), body, None if plain else ext)])[0] if cut is None else cut
    pieces = [(c.content, c.line_start, c.line_end, c.content_hash) for c in cut]
    spent["split"] = clock() - began
    began = clock()
    held: dict[str, list[bytes]] = defaultdict(list)
    lengths = []
    for no, (piece, *_rest) in enumerate(pieces):
        terms = tokenize(piece)
        lengths.append(len(terms))
        for term, tf in Counter(terms).items():
            held[term].append(b"%d:%d" % (no, tf))
    words = b"\x01" + b"".join(b"%b\x02%b\x01" % (t.encode(), b",".join(at)) for t, at in sorted(held.items()))
    spent["words"] = clock() - began
    began = clock()
    lg, bits = signature(body) if signed else (14, os.urandom(2048))
    spent["signature"] = clock() - began
    fresh = {"lg": lg, "bits": bits, "lens": b"".join(n.to_bytes(4, "little") for n in lengths), "words": words}
    return Derived(True, pieces, fresh, spent)


# ---------------------------------------------------------------------------
# The write, with its index rows
# ---------------------------------------------------------------------------


class Work:
    """One call's derivations by body hash, and what landing them cost."""

    def __init__(self, storage) -> None:
        self.storage, self.by_hash = storage, {}
        self.seconds: Counter[str] = Counter()
        self.rows: Counter[str] = Counter()
        self.pending: list[str] = []  # entries left holding a chunk with no vector


WORK: ContextVar[Work | None] = ContextVar("study11_work", default=None)
_apply, _material = writes._apply, writes._material_values
STAMPS = ("chunk_source_hash", "chunk_generation", "indexed_epoch")
writes._CLOBBER_COLUMNS = (*writes._CLOBBER_COLUMNS, *STAMPS)


def _stamped(staged, now):
    work = WORK.get()
    held = None if work is None or staged.source != "text" else work.by_hash.get(staged.content_hash)
    values = _material(staged, now) | dict.fromkeys(STAMPS)
    if held is not None:
        values |= {"chunked": True, "indexable": held.eligible}
        values |= {"chunk_source_hash": staged.content_hash, "chunk_generation": chunk_generation()}
    return values


async def _applied(session, tables, profile, parameter_budget, membership_budget, plan, *, overwrite):
    work = WORK.get()
    if work is not None:
        for staged in plan.staged.values():
            if staged.persistence != "adopt" and staged.kind != "directory" and staged.content is not None:
                if staged.content_hash not in work.by_hash:  # an edit or an append: the body was made just now
                    await work.storage.derived(work, [(staged.content_hash, staged.content, staged.ext)], where="inside")
    outcome = await _apply(session, tables, profile, parameter_budget, membership_budget, plan, overwrite=overwrite)
    if work is not None and not outcome[0]:
        began = time.perf_counter()
        await _land(session, tables, work, profile, membership_budget, plan)
        work.seconds["index rows"] += time.perf_counter() - began
    return outcome


writes._apply, writes._material_values = _applied, _stamped


def keep(old: list, new: list[tuple[str, int, int, str]]) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Match new pieces to old rows of the same hash, in order: ``(kept (row, piece) pairs, dead rows, new pieces)``."""
    places: dict[str, list[int]] = defaultdict(list)
    for at, row in enumerate(old):
        places[row.content_hash].append(at)
    kept, last, fresh = [], -1, []
    for at, piece in enumerate(new):
        spot = next((p for p in places.get(piece[3], ()) if p > last), None)
        if spot is None:
            fresh.append(at)
        else:
            kept.append((spot, at))
            last = spot
    held = {spot for spot, _ in kept}
    return kept, [at for at in range(len(old)) if at not in held], fresh


async def _land(session, tables, work: Work, profile, budget, plan) -> None:
    """Chunk rows by the keep rule, and the fresh row replaced whole."""
    chunks, fresh_table = tables.chunks, work.storage.fresh
    staged = [s for s in plan.staged.values() if s.persistence != "adopt" and s.content_hash in work.by_hash]
    if not staged:
        return
    work.pending.clear()
    updated = [s.entry_id for s in staged if s.persistence == "update"]
    old: dict[str, list] = defaultdict(list)
    for ids in chunked(updated, budget):
        read = select(
            chunks.c.id, chunks.c.entry_id, chunks.c.chunk_index, chunks.c.line_start, chunks.c.line_end, chunks.c.content_hash
        ).where(membership(chunks.c.entry_id, ids, profile))
        for row in await session.execute(read.order_by(chunks.c.entry_id, chunks.c.chunk_index)):
            old[row.entry_id].append(row)
    inserts, dead, up, down, fresh = [], [], [], [], []
    for s in staged:
        made = work.by_hash[s.content_hash]
        kept, gone, new = keep(old[s.entry_id], made.pieces)
        dead += [old[s.entry_id][at].id for at in gone]
        for spot, at in kept:
            row, piece = old[s.entry_id][spot], made.pieces[at]
            if (row.chunk_index, row.line_start, row.line_end) != (at, piece[1], piece[2]):
                (up if at > row.chunk_index else down).append({"b_id": row.id, "b_i": at, "b_s": piece[1], "b_e": piece[2]})
        inserts += [
            {"entry_id": s.entry_id, "chunk_index": at, "line_start": made.pieces[at][1], "line_end": made.pieces[at][2],
             "content_hash": made.pieces[at][3], "encoded": False, "content": made.pieces[at][0]}
            for at in new
        ]  # fmt: skip
        if new:
            work.pending.append(s.entry_id)
        if made.fresh is not None:
            fresh.append({"entry_id": s.entry_id, "stamp": s.version, **made.fresh})
    for ids in chunked(dead, budget):
        await session.execute(delete(chunks).where(membership(chunks.c.id, ids, profile)))
    moved = [*sorted(up, key=lambda m: -m["b_i"]), *sorted(down, key=lambda m: m["b_i"])]
    if moved:  # ordered, so no row lands on an index its neighbour still holds
        shift = update(chunks).where(chunks.c.id == bindparam("b_id"))
        await session.execute(
            shift.values(chunk_index=bindparam("b_i"), line_start=bindparam("b_s"), line_end=bindparam("b_e")), moved
        )
    await bulk_insert(session, chunks, inserts)
    for ids in chunked(updated, budget):
        await session.execute(delete(fresh_table).where(membership(fresh_table.c.entry_id, ids, profile)))
    await bulk_insert(session, fresh_table, fresh)
    work.rows += Counter({"chunks in": len(inserts), "chunks out": len(dead), "moved": len(moved), "fresh": len(fresh)})


class _Fresh:
    """Mixed into both storages: derive before the transaction where the body is known, and report what is pending."""

    bounded = True
    signed = False
    together = True  # split a batch's bodies in one parallel call
    indexing = True
    on_pending = None  # called after the commit with the entries that hold a chunk with no vector
    last: Work | None = None

    @property
    def fresh(self) -> Table:
        metadata = self._host.tables.metadata
        found = metadata.tables.get("study11_fresh")
        if found is not None:
            return found
        return Table(
            "study11_fresh", metadata, Column("entry_id", ULIDKey(), primary_key=True), Column("stamp", Integer),
            Column("lg", Integer), Column("bits", LargeBinary), Column("lens", LargeBinary), Column("words", LargeBinary),
        )  # fmt: skip

    async def prepare(self) -> None:
        """First touch, the fresh table, and the partial index over chunks with no vector."""
        touched = await self.first_touch()
        assert touched.success, touched.errors
        table = self.fresh
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda sync: table.create(sync, checkfirst=True))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS study11_null ON vfs_chunks (id) WHERE embedding IS NULL"))

    async def derived(self, work: Work, bodies: list[tuple[str, str, str | None]], *, where: str) -> None:
        def run() -> list[Derived]:
            cut = split_all(bodies, bounded=self.bounded) if len(bodies) > 1 and self.together else {}
            return [derive(body, ext, bounded=self.bounded, signed=self.signed, cut=cut.get(digest)) for digest, body, ext in bodies]

        began = time.perf_counter()
        made = await call_offloaded(offload_pool(), run)
        work.seconds[f"derive {where}"] += time.perf_counter() - began
        for (digest, _, _), one in zip(bodies, made, strict=True):
            work.by_hash[digest] = one
            work.seconds += Counter({f"cpu {name}": value for name, value in one.seconds.items()})

    async def _with_rows(self, call, bodies):
        if not self.indexing:
            return await call()
        work = Work(self)
        token = WORK.set(work)
        try:
            if bodies:
                await self.derived(work, bodies, where="before")
            answer = await call()
        finally:
            WORK.reset(token)
        self.last = work
        if answer.success and work.pending and self.on_pending is not None:
            self.on_pending(list(work.pending))
        return answer

    async def write(self, *, entries, append=False, **kwargs):
        bodies = [
            (sha256(e.content.encode("utf-8", "surrogatepass")).hexdigest(), e.content, e.ext)
            for e in entries
            if not append and e.kind != "directory" and e.content is not None and e.data is None
        ]
        return await self._with_rows(lambda: super(_Fresh, self).write(entries=entries, append=append, **kwargs), bodies)

    async def edit(self, **kwargs):
        return await self._with_rows(lambda: super(_Fresh, self).edit(**kwargs), [])


class FreshSQLite(_Fresh, SQLiteStorage):
    pass


class FreshPostgres(_Fresh, PostgresStorage):
    pass


# ---------------------------------------------------------------------------
# Databases
# ---------------------------------------------------------------------------


async def pg_admin(sql: str) -> None:
    conn = await asyncpg.connect(f"postgresql://{PG}/vfs")
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


async def drop(engine: str) -> None:
    if engine == "postgres":
        await pg_admin("DROP DATABASE IF EXISTS spike_11 WITH (FORCE)")
    else:
        for file in SCRATCH.glob("s11.db*"):
            file.unlink()


async def storage_on(engine: str, **options):
    """A provisioned storage on an empty database, made as vfs configures it."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    await drop(engine)
    if engine == "sqlite":
        storage = FreshSQLite(path=SCRATCH / "s11.db", **options)
    else:
        await pg_admin("CREATE DATABASE spike_11")
        conn = await asyncpg.connect(f"postgresql://{PG}/spike_11")
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.close()
        storage = FreshPostgres(url=f"postgresql+asyncpg://{PG}/spike_11", **options)
    await storage.prepare()
    return storage


# ---------------------------------------------------------------------------
# The settle step
# ---------------------------------------------------------------------------


class Settled(NamedTuple):
    landed: int
    asked: int
    requests: int
    tokens: int
    failure: BaseException | None


async def claim_space(storage) -> None:
    """Record the vector space once, in a transaction of its own, so no landing upgrades a shared lock (study 06, s10)."""
    host = storage._host
    identity = (storage.embedder.model_id, storage.embedder.dimension)
    if host.embedding_identity == identity:
        return
    meta = host.tables.meta
    async with host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(
            update(meta).where(meta.c.id == 1, meta.c.embedding_model.is_(None))
            .values(embedding_model=identity[0], embedding_dimension=identity[1])
        )  # fmt: skip
        await session.commit()
    host.embedding_identity = await storage._rows("settle", lambda s: read_identity(s, host.tables))


async def settle(storage, entry_ids: list[str], *, timeout: float) -> Settled:
    """Embed the chunks of *entry_ids* that hold no vector, and land each only on the row whose text was embedded.

    Holds no transaction and no lease while the provider works. The landing is guarded three ways: the chunk id, the text
    hash, and ``embedding IS NULL``, under a shared lock on the row that records the vector space.
    """
    host = storage._host
    tables, profile, budget = host.tables, host.profile, host.membership_budget
    chunks, meta = tables.chunks, tables.meta
    identity = (storage.embedder.model_id, storage.embedder.dimension)

    async def waiting(session):
        rows = []
        for ids in chunked(sorted(set(entry_ids)), budget):
            read = select(chunks.c.id, chunks.c.content_hash, chunks.c.content, chunks.c.entry_id)
            rows += await session.execute(read.where(membership(chunks.c.entry_id, ids, profile), chunks.c.embedding.is_(None)))
        return [EmbedRow(r.id, r.content_hash, r.content, r.entry_id) for r in rows]

    page = await storage._rows("settle", waiting)
    if not page:
        return Settled(0, 0, 0, 0, None)
    hashes = [row.content_hash for row in page]
    known = await storage._rows("settle", lambda s: cached_vectors(s, tables, hashes, profile, budget))
    report = EmbedReport()
    found = await embed_page(page, storage.embedder, known, report, asyncio.Semaphore(4), timeout=timeout)
    landed = 0
    if found.vectors:
        await claim_space(storage)
        digest = {row.id: row.content_hash for row in page}
        pairs = [{"b_id": i, "b_hash": digest[i], "b_vec": v} for i, v in sorted(found.vectors, key=lambda pair: pair[0])]

        async def attempt() -> int:
            async with host.session_factory() as session:
                await session.connection(execution_options=storage_options(storage))
                held = (await session.execute(
                    select(meta.c.embedding_model, meta.c.embedding_dimension).where(meta.c.id == 1).with_for_update(read=True)
                )).one()  # fmt: skip
                if tuple(held) != identity:
                    return 0
                land = update(chunks).where(
                    chunks.c.id == bindparam("b_id"), chunks.c.content_hash == bindparam("b_hash"), chunks.c.embedding.is_(None)
                )
                await session.execute(land.values(embedding=bindparam("b_vec")), pairs)
                await commit(session, profile, host.engine.dialect)
                return len(pairs)

        landed = await host.with_retry(attempt)
    return Settled(landed, len(page), report.requests, report.tokens, found.failure)


def storage_options(storage) -> dict:
    return backend.topology_execution_options(storage._host.profile)


async def null_vectors(storage) -> int:
    chunks = storage._host.tables.chunks
    count = select(func.count()).select_from(chunks).where(chunks.c.embedding.is_(None))
    return await storage._rows("count", lambda s: _one(s, count))


async def _one(session, stmt):
    return (await session.execute(stmt)).scalar_one()


# ---------------------------------------------------------------------------
# A provider behind a network
# ---------------------------------------------------------------------------

SIGMA = {"fast": (0.1, 1.0), "middle": (0.2, 2.0), "slow": (0.3, 3.0)}
"""Assumed request times: ``(p50, p99)`` in seconds of a log-normal law."""


class Remote(HashEmbeddingProvider):
    """The hashing provider behind a delay: a log-normal round trip, a hang, or a refusal, chosen by ``mode``."""

    max_batch_inputs = 2_048
    max_batch_tokens = 300_000

    def __init__(self, p50: float, p99: float, *, dimension: int = 256, seed: int = 11) -> None:
        super().__init__(dimension=dimension)
        self.mu, self.sigma, self.rng = math.log(p50), math.log(p99 / p50) / 2.3263, random.Random(seed)
        self.mode = "up"
        self.quick_queries = False  # a probe that must not spend, or change, the documents' delays
        self.requests = self.inputs = self.tokens = self.cancelled = self.running = self.most = 0

    async def _trip(self) -> None:
        if self.mode == "hang":
            await asyncio.sleep(3_600)
        await asyncio.sleep(self.rng.lognormvariate(self.mu, self.sigma))
        if self.mode == "limited":
            raise RuntimeError("429 from the fake provider")

    async def embed_documents(self, texts) -> Embedded:
        self.requests += 1
        self.inputs += len(texts)
        cost = sum(map(self.estimate_tokens, texts))
        self.tokens += cost
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            await self._trip()
            return Embedded(self.embed_batch(texts), cost)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.running -= 1

    async def embed_query(self, text_: str) -> list[float]:
        if not self.quick_queries:
            await self._trip()
        return self.embed_batch([text_])[0]


# ---------------------------------------------------------------------------
# The settle step for binaries
# ---------------------------------------------------------------------------


def _rendered(rows, blobs, registry, limits):
    """Render, then derive from each rendering: the whole of a binary's CPU, off the loop."""
    made = render_rows(rows, blobs, registry, limits, {})
    ext = {row.entry_id: "md" for row in rows}
    return made, {m.content_hash: derive(m.rendering.text, ext[m.entry_id], bounded=True, signed=False) for m in made if m.rendering.text}


async def settle_binaries(storage, entry_ids: list[str], pool) -> dict[str, float]:
    """Render the pending binaries among *entry_ids* and land text, chunks and fresh row in one guarded transaction.

    The rendering lands only where the bytes still stand and the rendering is not already there. No embedding here: the chunks
    it leaves with no vector are the text settle step's.
    """
    host = storage._host
    tables, profile, budget = host.tables, host.profile, host.membership_budget
    entry, clock, spent = tables.entry, time.perf_counter, {}

    async def waiting(session):
        read = select(entry.c.id, entry.c.entry_id, entry.c.name, entry.c.mime_type, entry.c.content_hash, entry.c.size_bytes)
        rows = []
        for ids in chunked(sorted(entry_ids), budget):
            rows += await session.execute(read.where(membership(entry.c.entry_id, ids, profile), entry.c.render_status == "pending"))
        rows = [RenderRow(r.id, r.entry_id, r.name, r.mime_type, r.content_hash, r.size_bytes) for r in rows]
        return rows, await load_blobs(session, tables, profile, budget, [r.entry_id for r in rows])

    began = clock()
    rows, blobs = await storage._rows("settle", waiting)
    spent["read"] = clock() - began
    if not rows:
        return spent
    began = clock()
    loop = asyncio.get_running_loop()
    made, derived = await loop.run_in_executor(pool, _rendered, rows, blobs, storage._renderers, storage._render_limits)
    spent["render and derive"] = clock() - began
    began = clock()

    async def attempt() -> None:
        async with host.session_factory() as session:
            await session.connection(execution_options=storage_options(storage))
            await land_renderings(session, tables, profile, budget, made, RenderReport())
            stands = {row.entry_id: row for row in await session.execute(
                select(entry.c.entry_id, entry.c.content_hash, entry.c.version)
                .where(membership(entry.c.entry_id, [m.entry_id for m in made], profile), entry.c.chunked.is_(False),
                       entry.c.render_source_hash == entry.c.content_hash)
            )}  # fmt: skip
            work = Work(storage)
            work.by_hash = derived
            staged = {
                m.entry_id: SimpleNamespace(persistence="update", content_hash=m.content_hash, entry_id=m.entry_id, version=stands[m.entry_id].version)
                for m in made
                if m.entry_id in stands and stands[m.entry_id].content_hash == m.content_hash and m.content_hash in derived
            }
            await _land(session, tables, work, profile, budget, SimpleNamespace(staged=staged))
            stamp = update(entry).where(entry.c.entry_id == bindparam("b_id"))
            values = {"chunked": True, "indexable": True, "chunk_source_hash": entry.c.content_hash, "chunk_generation": chunk_generation()}
            if staged:
                await session.execute(stamp.values(**values), [{"b_id": entry_id} for entry_id in staged])
            await commit(session, profile, host.engine.dialect)

    await host.with_retry(attempt)
    spent["land"] = clock() - began
    return spent
