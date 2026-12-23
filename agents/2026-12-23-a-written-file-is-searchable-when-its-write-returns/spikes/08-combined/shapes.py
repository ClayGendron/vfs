"""The lexical fresh shapes: the rows one write stores, and how a query turns them back into scored chunks.

``none``    no lexical row: body, chunks and gram signature alone.
``text``    the same rows as ``none``: a query counts its terms in the pending chunks' own text, with vfs's overlay kernel.
``B``       one block row per (term, write call), the segment's own encoding. ``B+ix`` adds an index by write.
``Bk16``    one row per (term-hash bucket, write call): the bucket's terms and postings in one blob.
``C-col``   a forward term->tf blob as a column of the chunk row. ``C-tab`` the same in a table keyed (entry, chunk).
``C+``      C-tab and a 512-bit term signature in eight integers, tested by the engine itself.
``C-file``  one forward blob a file. ``C-file+`` the same with a scaled term signature.
``merged``  C-file+ and the gram signature in one row, so a write adds one row in all.

A forward blob is ``\\x01 term \\x02 tf \\x01 ...``; a term cannot hold either byte. A file's or a bucket's blob gives
``ordinal:tf`` pairs in place of the tf.
"""

from __future__ import annotations

from array import array
from collections import defaultdict
from typing import TYPE_CHECKING, Any
from zlib import crc32

from vfs.models.lexical import BLOCK_SIZE, BM25_K1, ScoreBlock, encode_block, lexical_builder, overlay_postings

if TYPE_CHECKING:
    from data import Piece
    from kit import Write

Postings = dict[int, list[tuple[int, int, int]]]
Read = tuple[list[tuple], "Any"]


def weight(rows: list[tuple]) -> int:
    return sum(len(v) if isinstance(v, bytes | str) else 8 for row in rows for v in row)


def forward(tfs: dict[str, int]) -> bytes:
    return b"\x01" + b"".join(b"%b\x02%d\x01" % (t.encode(), n) for t, n in sorted(tfs.items()))


def pooled(pieces: list[Piece]) -> dict[str, list[str]]:
    held: dict[str, list[str]] = defaultdict(list)
    for no, piece in enumerate(pieces):
        for term, tf in piece.tfs.items():
            held[term].append(f"{no}:{tf}")
    return held


def pooled_blob(held: dict[str, list[str]], terms: list[str]) -> bytes:
    return b"\x01" + b"".join(b"%b\x02%b\x01" % (t.encode(), ",".join(held[t]).encode()) for t in terms)


def lengths(pieces: list[Piece]) -> bytes:
    return array("H", [min(p.dl, 65_535) for p in pieces]).tobytes()


def blocks_of(held: Postings, bounds: list[float]) -> list[ScoreBlock]:
    out = []
    for i, postings in held.items():
        postings.sort()
        for at in range(0, len(postings), BLOCK_SIZE):
            ids, tfs, dls = zip(*postings[at : at + BLOCK_SIZE], strict=True)
            out.append(ScoreBlock(i, bounds[i], *encode_block(ids, tfs, dls)))
    return out


def pairs(blob: bytes, needle: bytes) -> list[tuple[int, int]]:
    at = blob.find(needle)
    if at < 0:
        return []
    at += len(needle)
    return [(int(o), int(n)) for o, _, n in (p.partition(b":") for p in blob[at : blob.index(b"\x01", at)].split(b","))]


class Shape:
    name = "none"
    tables: tuple[str, ...] = ()
    merged = False
    chunk_columns: tuple[str, ...] = ()

    def chunk_extra(self, piece: Piece) -> tuple:
        return ()

    def ddl(self, engine: str) -> list[str]:
        return []

    def rows(self, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
        return []

    async def drop_entry(self, conn: Any, w: Write) -> None:
        """Delete the lexical rows of an earlier write of one file, as the writer replacing them does."""

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        raise NotImplementedError

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        raise NotImplementedError


class ChunkText(Shape):
    """No stored term at all: today's overlay kernel, fed chunk rows in place of whole bodies."""

    name = "text"

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        return await db.fetch(
            "SELECT c.id, c.content FROM vfs_entries e JOIN vfs_chunks c ON c.entry_id = e.entry_id"
            " WHERE NOT e.encoded AND e.chunked AND e.indexable AND e.deleted_at IS NULL"
        )

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        held = overlay_postings(rows, terms, budget=None).postings
        return blocks_of({i: list(postings) for i, postings in enumerate(held) if postings}, bounds)


def big(engine: str) -> str:
    return "BIGINT" if engine == "postgres" else "INTEGER"


def raw(engine: str) -> str:
    return "BYTEA" if engine == "postgres" else "BLOB"


def tail(engine: str) -> str:
    return "" if engine == "postgres" else " WITHOUT ROWID"


async def remove(db: Any, sql: str, *args: Any) -> None:
    if db.name == "sqlite":
        db.db.execute(sql.replace("$1", "?1").replace("$2", "?2"), args)
    else:
        await db.db.execute(sql, *args)


class Block(Shape):
    tables = ("fresh_block",)

    def __init__(self, *, by_write: bool = False) -> None:
        self.by_write, self.name = by_write, "B+ix" if by_write else "B"

    def ddl(self, engine: str) -> list[str]:
        term = 'VARCHAR(64) COLLATE "C"' if engine == "postgres" else "TEXT"
        out = [
            f"CREATE TABLE fresh_block (term {term}, seq {big(engine)}, block_no INTEGER, doc_count INTEGER NOT NULL,"
            f" doc_ids {raw(engine)} NOT NULL, tfs {raw(engine)} NOT NULL, dls {raw(engine)} NOT NULL,"
            f" PRIMARY KEY (term, seq, block_no)){tail(engine)}"
        ]
        return [*out, "CREATE INDEX fresh_block_seq ON fresh_block (seq)"] if self.by_write else out

    def rows(self, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
        builder = lexical_builder()
        builder.add_docs([(w.first + n, p.text) for n, p in enumerate(w.file.pieces)])
        builder.finish()
        out = []
        while (batch := builder.next_batch(20_000)) is not None:
            out += [(term, w.stamp, no, count, ids, tfs, dls) for term, no, count, ids, tfs, dls in batch]
        return [("fresh_block", ("term", "seq", "block_no", "doc_count", "doc_ids", "tfs", "dls"), out)]

    async def drop_entry(self, db: Any, w: Write) -> None:
        if self.by_write:
            await remove(db, "DELETE FROM fresh_block WHERE seq = $1", w.stamp)

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        sql = "SELECT term, doc_ids, tfs, dls FROM fresh_block WHERE term"
        if db.name == "sqlite":
            return await db.fetch(f"{sql} IN ({','.join('?' * len(terms))})", tuple(terms))
        return await db.fetch(f"{sql} = ANY($1::varchar[])", (terms,))

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        at = {t: i for i, t in enumerate(terms)}
        return [ScoreBlock(i := at[t], bounds[i], ids, tfs, dls) for t, ids, tfs, dls in rows]


class Bucket(Shape):
    tables = ("fresh_bucket",)

    def __init__(self, count: int) -> None:
        self.count, self.name = count, f"Bk{count}"

    def ddl(self, engine: str) -> list[str]:
        return [
            f"CREATE TABLE fresh_bucket (bucket SMALLINT, seq {big(engine)}, first {big(engine)} NOT NULL,"
            f" dls {raw(engine)} NOT NULL, terms {raw(engine)} NOT NULL, PRIMARY KEY (bucket, seq)){tail(engine)}"
        ]

    def rows(self, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
        held, by = pooled(w.file.pieces), defaultdict(list)
        for term in sorted(held):
            by[crc32(term.encode()) % self.count].append(term)
        dls = lengths(w.file.pieces)
        rows = [(b, w.stamp, w.first, dls, pooled_blob(held, terms)) for b, terms in sorted(by.items())]
        return [("fresh_bucket", ("bucket", "seq", "first", "dls", "terms"), rows)]

    async def drop_entry(self, db: Any, w: Write) -> None:
        listed = ",".join(map(str, range(self.count)))
        await remove(db, f"DELETE FROM fresh_bucket WHERE bucket IN ({listed}) AND seq = $1", w.stamp)

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        wanted = ",".join(map(str, sorted({crc32(t.encode()) % self.count for t in terms})))
        return await db.fetch(f"SELECT first, dls, terms FROM fresh_bucket WHERE bucket IN ({wanted})")

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        return blocks_of(pooled_postings(rows, terms), bounds)


def pooled_postings(rows: list[tuple], terms: list[str]) -> Postings:
    held: Postings = defaultdict(list)
    needles = [(i, b"\x01%b\x02" % t.encode()) for i, t in enumerate(terms)]
    for first, dls, blob in rows:
        size = None
        for i, needle in needles:
            if found := pairs(blob, needle):
                size = size or array("H", dls)
                held[i] += [(first + no, tf, size[no]) for no, tf in found]
    return held


def chunk_postings(rows: list[tuple], terms: list[str]) -> Postings:
    held: Postings = defaultdict(list)
    needles = [(i, b"\x01%b\x02" % t.encode()) for i, t in enumerate(terms)]
    for chunk, dl, blob in rows:
        for i, needle in needles:
            if (at := blob.find(needle)) >= 0:
                at += len(needle)
                held[i].append((chunk, int(blob[at : blob.index(b"\x01", at)]), dl))
    return held


class Column(Shape):
    """C as two columns of ``vfs_chunks``; a query reaches the fresh chunks through the pending entries."""

    name = "C-col"
    chunk_columns = ("tokens", "terms")

    def ddl(self, engine: str) -> list[str]:
        return [f"ALTER TABLE vfs_chunks ADD COLUMN {c}" for c in ("tokens INTEGER", f"terms {raw(engine)}")]

    def chunk_extra(self, piece: Piece) -> tuple:
        return piece.dl, forward(piece.tfs)

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        return await db.fetch(
            "SELECT c.id, c.tokens, c.terms FROM vfs_entries e JOIN vfs_chunks c ON c.entry_id = e.entry_id"
            " WHERE NOT e.encoded AND e.chunked AND e.indexable AND e.deleted_at IS NULL"
        )

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        return blocks_of(chunk_postings(rows, terms), bounds)


WORDS = tuple(f"w{i}" for i in range(8))


def word_bits(term: str) -> tuple[int, int]:
    """A term's word and its mask as a signed 64-bit integer, from the top nine bits of its hash."""
    bit = crc32(term.encode()) >> 23
    mask = 1 << (bit & 63)
    return bit >> 6, mask - (1 << 64) if mask >= 1 << 63 else mask


class Forward(Shape):
    """C in a table of its own keyed (entry, chunk number), with or without the eight signature words."""

    tables = ("fresh_forward",)

    def __init__(self, *, signed: bool = False) -> None:
        self.signed, self.name = signed, "C+" if signed else "C-tab"

    def ddl(self, engine: str) -> list[str]:
        words = "".join(f" {w} {big(engine)} NOT NULL," for w in WORDS) if self.signed else ""
        return [
            f"CREATE TABLE fresh_forward (entry {big(engine)}, chunk_no INTEGER, chunk {big(engine)} NOT NULL,"
            f" stamp {big(engine)} NOT NULL, dl INTEGER NOT NULL,{words} terms {raw(engine)} NOT NULL,"
            f" PRIMARY KEY (entry, chunk_no)){tail(engine)}"
        ]

    def rows(self, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
        out = []
        for no, p in enumerate(w.file.pieces):
            words: tuple = ()
            if self.signed:
                held = [0] * 8
                for term in p.tfs:
                    bit = crc32(term.encode()) >> 23
                    held[bit >> 6] |= 1 << (bit & 63)
                words = tuple(v - (1 << 64) if v >= 1 << 63 else v for v in held)
            out.append((w.entry, no, w.first + no, w.stamp, p.dl, *words, forward(p.tfs)))
        columns = ("entry", "chunk_no", "chunk", "stamp", "dl", *(WORDS if self.signed else ()), "terms")
        return [("fresh_forward", columns, out)]

    async def drop_entry(self, db: Any, w: Write) -> None:
        await remove(db, "DELETE FROM fresh_forward WHERE entry = $1", w.entry)

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        where = ""
        if self.signed:
            tests = [f"(w{word} & {mask}) <> 0" for word, mask in map(word_bits, terms)]
            where = " WHERE " + " OR ".join(tests)
        return await db.fetch(f"SELECT chunk, dl, terms FROM fresh_forward{where}")

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        return blocks_of(chunk_postings(rows, terms), bounds)


class PerFile(Shape):
    """One forward blob a file; the table keeps the name ``fresh_file`` whether or not signatures ride in it."""

    tables = ("fresh_file",)

    def __init__(self, *, signed: bool = False, merged: bool = False) -> None:
        self.signed, self.merged = signed or merged, merged
        self.name = "merged" if merged else "C-file+" if signed else "C-file"

    def ddl(self, engine: str) -> list[str]:
        grams = f" lg SMALLINT NOT NULL, bits {raw(engine)} NOT NULL," if self.merged else ""
        signed = f" tlg SMALLINT NOT NULL, tbits {raw(engine)} NOT NULL," if self.signed else ""
        return [
            f"CREATE TABLE fresh_file (entry {big(engine)} PRIMARY KEY, stamp {big(engine)} NOT NULL,"
            f" first {big(engine)} NOT NULL,{grams}{signed} dls {raw(engine)} NOT NULL, terms {raw(engine)} NOT NULL)"
        ]

    def columns(self) -> tuple[str, ...]:
        grams = ("lg", "bits") if self.merged else ()
        signed = ("tlg", "tbits") if self.signed else ()
        return ("entry", "stamp", "first", *grams, *signed, "dls", "terms")

    def rows(self, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
        held = pooled(w.file.pieces)
        row: tuple = (w.entry, w.stamp, w.first)
        if self.merged:
            row += (w.file.lg, w.file.bits)
        if self.signed:
            lg = max(9, (len(held) * 5 // 2 - 1).bit_length() if held else 0)
            bits = bytearray(1 << (lg - 3))
            for term in held:
                at = crc32(term.encode()) >> (32 - lg)
                bits[at >> 3] |= 1 << (at & 7)
            row += (lg, bytes(bits))
        row += (lengths(w.file.pieces), pooled_blob(held, sorted(held)))
        return [("fresh_file", self.columns(), [row])]

    async def drop_entry(self, db: Any, w: Write) -> None:
        await remove(db, "DELETE FROM fresh_file WHERE entry = $1", w.entry)

    async def fetch(self, db: Any, terms: list[str]) -> list[tuple]:
        if not self.signed:
            return await db.fetch("SELECT first, dls, terms FROM fresh_file")
        hashes = [crc32(t.encode()) for t in terms]
        if db.name == "postgres":
            tests = " OR ".join(f"get_bit(tbits, ({h}::bigint >> (32 - tlg))::int) = 1" for h in hashes)
            return await db.fetch(f"SELECT first, dls, terms FROM fresh_file WHERE {tests}")
        found, by = [], {}
        for entry, lg, bits in await db.fetch("SELECT entry, tlg, tbits FROM fresh_file"):
            test = by.get(lg) or by.setdefault(lg, [((h >> (32 - lg)) >> 3, 1 << ((h >> (32 - lg)) & 7)) for h in hashes])
            if any(bits[byte] & mask for byte, mask in test):
                found.append(entry)
        return await db.fetch_in("SELECT first, dls, terms FROM fresh_file WHERE entry", found) if found else []

    def blocks(self, rows: list[tuple], terms: list[str], bounds: list[float]) -> list[ScoreBlock]:
        return blocks_of(pooled_postings(rows, terms), bounds)


def ceiling(idf: float) -> float:
    return idf * (BM25_K1 + 1.0)


SHAPES: dict[str, Shape] = {
    s.name: s
    for s in (
        Shape(),
        ChunkText(),
        Block(),
        Block(by_write=True),
        Bucket(16),
        Column(),
        Forward(),
        Forward(signed=True),
        PerFile(),
        PerFile(signed=True),
        PerFile(merged=True),
    )
}
