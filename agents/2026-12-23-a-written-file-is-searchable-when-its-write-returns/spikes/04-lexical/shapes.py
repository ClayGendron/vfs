"""The candidate fresh-tier tables, how a write call becomes their rows, and how a query reads them back as blocks.

``loose``  (A): one row per (term, chunk), its tf and dl inline.
``block``  (B): one row per (term, write call, block), the segment's own three blobs from vfs's ``LexicalBuilder``.
``forward``(C): one row per chunk holding every term and its tf in one blob, scanned whole by a query.
``body``   (D): no index row; the stored bodies are fetched and counted by vfs's overlay kernel, as today.
``docs`` and ``chunks`` are what A and B, and every shape, need beside them.
"""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from typing import NamedTuple

from common import Doc, File
from sqlalchemy import (
    BigInteger,
    Column,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    select,
)

from vfs.models.lexical import (
    BLOCK_SIZE,
    BM25_K1,
    ScoreBlock,
    encode_block,
    lexical_builder,
    overlay_postings,
    score_blocks,
)
from vfs.models.rows import BytewiseString, ULIDKey
from vfs.storage.backends.database.bulk import bulk_insert_tuples

metadata = MetaData()
ROWLESS = {"sqlite_with_rowid": False}


def _id(name: str) -> Column:
    return Column(name, BigInteger, primary_key=True, autoincrement=False)


docs = Table(
    "docs",
    metadata,
    _id("chunk_id"),
    Column("entry_id", ULIDKey(), nullable=False),
    Column("dl", Integer, nullable=False),
    Index("ix_docs_entry", "entry_id"),
    **ROWLESS,
)
loose = Table(
    "loose",
    metadata,
    Column("term", BytewiseString(64), primary_key=True),
    _id("chunk_id"),
    Column("tf", Integer, nullable=False),
    Column("dl", Integer, nullable=False),
    **ROWLESS,
)
block = Table(
    "block",
    metadata,
    Column("term", BytewiseString(64), primary_key=True),
    _id("seq"),
    Column("block_no", Integer, primary_key=True, autoincrement=False),
    Column("doc_count", Integer, nullable=False),
    Column("doc_ids", LargeBinary, nullable=False),
    Column("tfs", LargeBinary, nullable=False),
    Column("dls", LargeBinary, nullable=False),
    **ROWLESS,
)
forward = Table(
    "forward",
    metadata,
    _id("chunk_id"),
    Column("entry_id", ULIDKey(), nullable=False),
    Column("dl", Integer, nullable=False),
    Column("terms", LargeBinary, nullable=False),
    Index("ix_forward_entry", "entry_id"),
)
body = Table("body", metadata, _id("id"), Column("content", Text, nullable=False))
chunks = Table(
    "chunks",
    metadata,
    _id("id"),
    Column("entry_id", ULIDKey(), nullable=False, index=True),
    Column("chunk_index", Integer, nullable=False),
    Column("line_start", Integer, nullable=False),
    Column("line_end", Integer, nullable=False),
    Column("content_hash", String(64)),
    Column("content", Text, nullable=False),
    UniqueConstraint("entry_id", "chunk_index", name="uq_chunks_entry_index"),
    Index("ix_chunks_hash", "content_hash"),
)
SHAPES: dict[str, Table] = {t.name: t for t in (loose, block, forward, body, docs, chunks)}


class Written(NamedTuple):
    """One file as a write call sees it: its surrogate, its entry id, its body, its chunks under their row ids."""

    number: int
    entry_id: str
    file: File
    docs: list[tuple[int, Doc]]


def rows_for(shape: str, call: list[Written]) -> list[tuple]:
    """The rows one write call stores in *shape*."""
    flat = [(w, chunk_id, d) for w in call for chunk_id, d in w.docs]
    if shape == "docs":
        return [(chunk_id, w.entry_id, d.dl) for w, chunk_id, d in flat]
    if shape == "loose":
        return sorted((term, chunk_id, tf, d.dl) for _w, chunk_id, d in flat for term, tf in d.tfs.items())
    if shape == "block":
        if not flat:
            return []
        builder = lexical_builder()
        builder.add_docs([(chunk_id, d.text) for _w, chunk_id, d in flat])
        builder.finish()
        seq, out = flat[0][1], []
        while (rows := builder.next_batch(20_000)) is not None:
            out += [(term, seq, no, count, ids, tfs, dls) for term, no, count, ids, tfs, dls in rows]
        return out
    if shape == "forward":
        return [
            (
                chunk_id,
                w.entry_id,
                d.dl,
                b"".join(b"\0%b\1%d" % (t.encode(), n) for t, n in sorted(d.tfs.items())) + b"\0",
            )
            for w, chunk_id, d in flat
        ]
    if shape == "body":
        return [(w.number, w.file.body) for w in call]
    return [
        (chunk_id, w.entry_id, no, 1, 1, sha256(d.text.encode()).hexdigest(), d.text)
        for w in call
        for no, (chunk_id, d) in enumerate(w.docs)
    ]


async def store(session, shape: str, rows: list[tuple]) -> None:
    table = SHAPES[shape]
    await bulk_insert_tuples(session, table, tuple(c.name for c in table.columns), rows)


def payload(rows: list) -> int:
    """The bytes of the values a client receives: text and blob lengths, eight for any other."""
    return sum(len(v) if isinstance(v, (str, bytes)) else 8 for row in rows for v in row)


async def fetch(session, shape: str, terms: list[str], sizes: dict[int, int]) -> tuple[int, list]:
    """The statements issued and the rows a query for *terms* reads from *shape*."""
    if shape == "loose":
        stmt = select(loose).where(loose.c.term.in_(terms))
        return 1, (await session.execute(stmt)).all()
    if shape == "block":
        c = block.c
        stmt = select(c.term, c.doc_ids, c.tfs, c.dls).where(c.term.in_(terms))
        return 1, (await session.execute(stmt)).all()
    if shape == "forward":
        c = forward.c
        return 1, (await session.execute(select(c.chunk_id, c.dl, c.terms))).all()
    raise ValueError(shape)


def as_blocks(shape: str, rows: list, terms: list[str]) -> tuple[list[ScoreBlock], list[int]]:
    """Fetched rows as the scorer's blocks, every bound the formula's ceiling, and each term's document count."""
    ceiling = BM25_K1 + 1.0
    at = {term: i for i, term in enumerate(terms)}
    if shape == "block":
        counts = [0] * len(terms)
        out = []
        for term, ids, tfs, dls in rows:
            counts[at[term]] += 1
            out.append(ScoreBlock(at[term], ceiling * 20, ids, tfs, dls))
        return out, counts
    held: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    if shape == "loose":
        for term, chunk_id, tf, dl in rows:
            held[at[term]].append((chunk_id, tf, dl))
    else:
        needles = [(i, b"\0" + t.encode() + b"\1") for t, i in at.items()]
        for chunk_id, dl, blob in rows:
            for i, needle in needles:
                if (found := blob.find(needle)) >= 0:
                    start = found + len(needle)
                    held[i].append((chunk_id, int(blob[start : blob.index(b"\0", start)]), dl))
    return paged(held), [len(held[i]) for i in range(len(terms))]


def paged(held: dict[int, list[tuple[int, int, int]]]) -> list[ScoreBlock]:
    out = []
    for i, postings in held.items():
        postings.sort()
        for start in range(0, len(postings), BLOCK_SIZE):
            ids, tfs, dls = zip(*postings[start : start + BLOCK_SIZE], strict=True)
            out.append(ScoreBlock(i, (BM25_K1 + 1.0) * 20, *encode_block(ids, tfs, dls)))
    return out


async def overlay(session, terms: list[str], sizes: dict[int, int], batch_bytes: int) -> tuple[int, int, int, list]:
    """Today's leg over *sizes* (surrogate to body bytes): statements, rows, bytes, and the scorer's blocks."""
    held: dict[int, list] = defaultdict(list)
    statements = rows = total = 0
    batch: list[int] = []
    spent = 0

    async def flush() -> None:
        nonlocal statements, rows, total
        got = []
        for at in range(0, len(batch), 32_000):
            stmt = select(body.c.id, body.c.content).where(body.c.id.in_(batch[at : at + 32_000]))
            got += (await session.execute(stmt)).all()
            statements += 1
        rows += len(got)
        total += sum(len(content) for _id_, content in got)
        for i, found in enumerate(overlay_postings([tuple(r) for r in got], terms, budget=None).postings):
            held[i] += found

    for number, size in sizes.items():
        if batch and spent + size > batch_bytes:
            await flush()
            batch, spent = [], 0
        batch.append(number)
        spent += size
    await flush()
    return statements, rows, total, paged(held)


async def corpus_totals(session) -> tuple[int, int]:
    row = (await session.execute(select(func.count(), func.sum(docs.c.dl)))).one()
    return row[0], int(row[1] or 0)


def scored(blocks: list[ScoreBlock], terms: int) -> list[tuple[int, float]]:
    return score_blocks(blocks, [5.0] * terms, 221.0, 1000)
