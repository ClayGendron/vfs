"""The candidate stored shapes of a gram fresh tier. Each one says its tables, its rows for a write, and how a read nominates.

A write is `[(entry id, distinct grams ascending), ...]`. A plan is grep's own: AND-groups of gram keys, OR
between groups. `nominate` returns a superset of the entries that hold every gram of one group.
"""

from __future__ import annotations

from array import array
from typing import Any

from vfs.models.postings import encode_postings, postings_builder
from vfs.native import extension

GROUP_GRAMS = 4  # grep's own intersection width
SIGNATURE_GRAMS = 16
MAX_IDS = 1 << 30

Write = list[tuple[int, array]]
Rows = dict[str, tuple[tuple[str, ...], list[tuple]]]


def gram_hash(gram: int) -> int:
    return (gram * 0x9E3779B1) & 0xFFFFFFFF


def integer(engine: str) -> str:
    return "INTEGER" if engine == "sqlite" else "BIGINT"


def blob(engine: str) -> str:
    return "BLOB" if engine == "sqlite" else "BYTEA"


def clustered(engine: str) -> str:
    """A table whose rows live in its key's tree on SQLite; Postgres keeps a heap beside the key's index."""
    return " WITHOUT ROWID" if engine == "sqlite" else ""


class Shape:
    name = ""
    tables: list[str] = []

    def stored(self, engine: str) -> list[str]:
        """The tables whose bytes are the shape's bytes."""
        return self.tables

    def ddl(self, engine: str) -> list[str]:
        raise NotImplementedError

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        raise NotImplementedError

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        raise NotImplementedError


def rarest(groups: list[list[int]], df: dict[int, int], width: int) -> list[list[int]]:
    """Each group's rarest grams by the base index's own counts, which a read holds before it reads the fresh tier."""
    return [sorted(group, key=lambda g: df.get(g, 0))[:width] for group in groups]


class Loose(Shape):
    """A: one row per (gram, entry)."""

    def __init__(self, *, by_entry: bool) -> None:
        self.by_entry = by_entry
        self.name = "A-loose+entry-index" if by_entry else "A-loose"
        self.tables = ["loose"]

    def ddl(self, engine: str) -> list[str]:
        out = [f"CREATE TABLE loose (gram INTEGER, entry {integer(engine)}, PRIMARY KEY (gram, entry)){clustered(engine)}"]
        return [*out, "CREATE INDEX loose_entry ON loose (entry)"] if self.by_entry else out

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        rows = [(gram, entry) for entry, grams in write for gram in grams]
        if len(write) > 1:
            rows.sort()
        return {"loose": (("gram", "entry"), rows)}

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        found: set[int] = set()
        for group in rarest(groups, df, GROUP_GRAMS):
            marks = ",".join(map(str, group))
            sql = f"SELECT entry FROM loose WHERE gram IN ({marks}) GROUP BY entry HAVING count(*) = {len(group)}"
            found.update(entry for (entry,) in await db.fetch(sql))
        return found


class Tiny(Shape):
    """B: one row per (gram, write), a posting blob of the write's entries: a segment a write."""

    name = "B-tiny-segments"
    tables = ["tiny"]

    def ddl(self, engine: str) -> list[str]:
        return [
            f"CREATE TABLE tiny (gram INTEGER, segment {integer(engine)}, postings {blob(engine)} NOT NULL,"
            f" PRIMARY KEY (gram, segment)){clustered(engine)}"
        ]

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        if len(write) == 1:
            entry, grams = write[0]
            one = encode_postings([entry])
            rows = [(gram, write_id, one) for gram in grams]
        else:
            assert bodies is not None
            builder, rows = postings_builder(), []
            builder.add_raw_docs([(entry, body) for (entry, _), body in zip(write, bodies, strict=True)])
            while (batch := builder.next_batch(1 << 24)) is not None:
                rows += [(gram, write_id, postings) for gram, postings, _count in batch]
        return {"tiny": (("gram", "segment", "postings"), rows)}

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        chosen = rarest(groups, df, GROUP_GRAMS)
        wanted = sorted({g for group in chosen for g in group})
        held = {(s, g): p for g, s, p in await db.fetch_in("SELECT gram, segment, postings FROM tiny WHERE gram", wanted)}
        segments = {s for s, _ in held}
        fed = [[held[s, g] for g in group] for group in chosen for s in segments if all((s, g) in held for g in group)]
        return set(extension().candidate_ids(fed, None, MAX_IDS)[0])


class Buckets(Shape):
    """C: `count` rows a write, each the sorted (gram, place in the write) pairs whose gram hashes to that bucket."""

    def __init__(self, count: int) -> None:
        self.count = count
        self.name = f"C-buckets-{count}"
        self.tables = ["buckets", "bucket_writes"]

    def ddl(self, engine: str) -> list[str]:
        return [
            f"CREATE TABLE buckets (bucket INTEGER, segment {integer(engine)}, pairs {blob(engine)} NOT NULL,"
            f" PRIMARY KEY (bucket, segment)){clustered(engine)}",
            f"CREATE TABLE bucket_writes (segment {integer(engine)} PRIMARY KEY, entries {blob(engine)} NOT NULL)",
        ]

    def bucket(self, gram: int) -> int:
        return (gram_hash(gram) >> 16) % self.count

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        width = len(write)
        held: list[list[int]] = [[] for _ in range(self.count)]
        for place, (_entry, grams) in enumerate(write, 1):
            for gram in grams:
                held[(((gram * 0x9E3779B1) & 0xFFFFFFFF) >> 16) % self.count].append(gram * width + place)
        if width > 1:
            for one in held:
                one.sort()
        rows = [(bucket, write_id, encode_postings(one)) for bucket, one in enumerate(held) if one]
        ids = array("q", [entry for entry, _ in write]).tobytes()
        return {
            "buckets": (("bucket", "segment", "pairs"), rows),
            "bucket_writes": (("segment", "entries"), [(write_id, ids)]),
        }

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        chosen = rarest(groups, df, GROUP_GRAMS)
        wanted = sorted({self.bucket(g) for group in chosen for g in group})
        writes = {s: array("q", ids) for s, ids in await db.fetch("SELECT segment, entries FROM bucket_writes")}
        rows = await db.fetch_in("SELECT bucket, segment, pairs FROM buckets WHERE bucket", wanted)
        held = {(s, b): p for b, s, p in rows}
        decode, found = extension().candidate_ids, set()
        for segment, entries in writes.items():
            width = len(entries)
            for group in chosen:
                places: set[int] | None = None
                for gram in group:
                    pairs = held.get((segment, self.bucket(gram)))
                    if pairs is None:
                        places = None
                        break
                    low = gram * width
                    hits, _ = decode([[pairs]], list(range(low + 1, low + width + 1)), width)
                    here = {h - low for h in hits}
                    places = here if places is None else places & here
                    if not places:
                        break
                if places:
                    found.update(entries[p - 1] for p in places)
        return found


class Forward(Shape):
    """D: one row per entry, its distinct grams as one delta blob; a read tests every row."""

    name = "D-forward"
    tables = ["forward"]

    def ddl(self, engine: str) -> list[str]:
        return [f"CREATE TABLE forward (entry {integer(engine)} PRIMARY KEY, grams {blob(engine)} NOT NULL)"]

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        return {"forward": (("entry", "grams"), [(e, encode_postings([g + 1 for g in grams])) for e, grams in write])}

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        wanted = [(sorted({g + 1 for g in group}), len(set(group))) for group in groups]
        test, found = extension().candidate_ids, set()
        for entry, grams in await db.fetch("SELECT entry, grams FROM forward"):
            if any(test([[grams]], keys, 0)[1] == need for keys, need in wanted):
                found.add(entry)
        return found


class Signature(Shape):
    """D, as a Bloom filter with one hash: one row per entry. `size` bytes, or scaled to 2.5 bits a gram or more."""

    def __init__(self, size: int | None) -> None:
        self.fixed = size
        self.name = f"D-signature-{size}" if size else "D-signature-scaled"
        self.tables = ["signature"]

    def ddl(self, engine: str) -> list[str]:
        return [
            f"CREATE TABLE signature (entry {integer(engine)} PRIMARY KEY, lg SMALLINT NOT NULL, bits {blob(engine)} NOT NULL)"
        ]

    def one(self, grams: array) -> tuple[int, bytes]:
        """The log of the bit count, and the bits: a gram sets the bit its hash's top `lg` bits name."""
        lg = (self.fixed * 8).bit_length() - 1 if self.fixed else max(9, (len(grams) * 5 // 2 - 1).bit_length())
        out, shift = bytearray(1 << (lg - 3)), 32 - lg
        for gram in grams:
            at = ((gram * 0x9E3779B1) & 0xFFFFFFFF) >> shift
            out[at >> 3] |= 1 << (at & 7)
        return lg, bytes(out)

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        return {"signature": (("entry", "lg", "bits"), [(e, *self.one(grams)) for e, grams in write])}

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        hashes = [[gram_hash(g) for g in group] for group in rarest(groups, df, SIGNATURE_GRAMS)]
        if db.name == "postgres":
            return {entry for (entry,) in await db.fetch(self.server_side(hashes))}
        # One table of (byte, mask) per size; a compiled test would replace this loop.
        tests: dict[int, list[list[tuple[int, int]]]] = {}
        found = set()
        for entry, lg, bits in await db.fetch("SELECT entry, lg, bits FROM signature"):
            test = tests.get(lg)
            if test is None:
                at = [[h >> (32 - lg) for h in group] for group in hashes]
                test = tests[lg] = [[(a >> 3, 1 << (a & 7)) for a in group] for group in at]
            for group in test:
                for byte, mask in group:
                    if not bits[byte] & mask:
                        break
                else:
                    found.add(entry)
                    break
        return found

    @staticmethod
    def server_side(hashes: list[list[int]]) -> str:
        """The test in SQL: only the entries that pass cross the wire. Every number is drawn from a hash."""
        groups = [" AND ".join(f"get_bit(bits, ({h}::bigint >> (32 - lg))::int) = 1" for h in g) for g in hashes]
        return "SELECT entry FROM signature WHERE " + " OR ".join(f"({g})" for g in groups)


class Native(Shape):
    """F: the engine's own inverted index fed vfs's own keys, never its trigram tokenizer.

    Postgres: an integer array under a GIN index, whose pending list takes a write as one item. SQLite: a
    contentless FTS5 table, each key one six-letter token, which writes one segment a transaction.
    """

    name = "F-native"
    tables = ["native"]

    def stored(self, engine: str) -> list[str]:
        if engine == "postgres":
            return self.tables
        return ["native_data", "native_idx", "native_docsize", "native_config"]

    def ddl(self, engine: str) -> list[str]:
        if engine == "sqlite":
            options = "content='', contentless_delete=1, detail=none, tokenize='ascii'"
            return [f"CREATE VIRTUAL TABLE native USING fts5(grams, {options})"]
        return [
            "CREATE TABLE native (entry BIGINT PRIMARY KEY, grams INTEGER[] NOT NULL)",
            "CREATE INDEX native_grams ON native USING gin (grams)",
        ]

    @staticmethod
    def token(gram: int) -> str:
        return "".join(chr(97 + ((gram >> shift) & 15)) for shift in (20, 16, 12, 8, 4, 0))

    engine = ""

    def encode(self, write: Write, write_id: int, bodies: list[str] | None = None) -> Rows:
        if self.engine == "postgres":
            return {"native": (("entry", "grams"), [(e, list(grams)) for e, grams in write])}
        token = self.token
        return {"native": (("rowid", "grams"), [(e, " ".join(map(token, grams))) for e, grams in write])}

    async def nominate(self, db: Any, groups: list[list[int]], df: dict[int, int]) -> set[int]:
        found: set[int] = set()
        for group in rarest(groups, df, GROUP_GRAMS):
            if db.name == "sqlite":
                rows = await db.fetch(
                    "SELECT rowid FROM native WHERE native MATCH ?", (" AND ".join(map(self.token, group)),)
                )
            else:
                rows = await db.fetch(f"SELECT entry FROM native WHERE grams @> ARRAY[{','.join(map(str, group))}]")
            found.update(entry for (entry,) in rows)
        return found


def every_shape() -> dict[str, Shape]:
    shapes = [
        Loose(by_entry=False),
        Loose(by_entry=True),
        Tiny(),
        Buckets(16),
        Buckets(64),
        Buckets(256),
        Forward(),
        Signature(1024),
        Signature(4096),
        Signature(None),
        Native(),
    ]
    return {shape.name: shape for shape in shapes}
