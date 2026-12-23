"""Shared parts: opening a real store on either engine, metering a step, and the packed bridge to ``mergekit``."""

from __future__ import annotations

import ctypes
import json
import resource
import sys
import threading
import time
from array import array
from contextlib import asynccontextmanager
from pathlib import Path as FsPath

import asyncpg
from sqlalchemy import event, text

from corpus07 import SCRATCH, documents
from vfs.models import Entry
from vfs.models.chunk import Chunk
from vfs.models.lexical import lexical_builder
from vfs.models.postings import postings_builder
from vfs.paths import Path
from vfs.storage.backends import DatabaseStorage
from vfs.storage.backends.database import bulk

HERE = FsPath(__file__).parent
PG = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_07"
KIT = ctypes.CDLL(str(SCRATCH / "target2/release/libmergekit.so"))
for _name in ("encode_grams", "encode_terms", "merge_grams", "merge_terms", "column", "pack_files"):
    getattr(KIT, _name).restype = ctypes.c_void_p
KIT.explode.restype = KIT.files_holding.restype = ctypes.c_size_t
_WIDTH = {**dict.fromkeys((0, 1, 2, 9, 10), "I"), **dict.fromkeys((3, 4, 5, 13), "Q"), 11: "d", 12: "d"}

FRESH = {
    "sqlite": [
        "CREATE TABLE fresh_grams (gram_key INTEGER, entry_row INTEGER, PRIMARY KEY (gram_key, entry_row)) WITHOUT ROWID",
        "CREATE TABLE fresh_terms (term TEXT, chunk_id INTEGER, tf INTEGER, PRIMARY KEY (term, chunk_id)) WITHOUT ROWID",
        "CREATE TABLE fresh_docs (chunk_id INTEGER PRIMARY KEY, entry_id BLOB, dl INTEGER)",
    ],
    "postgresql": [
        "CREATE TABLE fresh_grams (gram_key int, entry_row bigint, PRIMARY KEY (gram_key, entry_row))",
        'CREATE TABLE fresh_terms (term text COLLATE "C", chunk_id bigint, tf int, PRIMARY KEY (term, chunk_id))',
        "CREATE TABLE fresh_docs (chunk_id bigint PRIMARY KEY, entry_id bytea, dl int)",
    ],
}


# ---------------------------------------------------------------------------
# Metering
# ---------------------------------------------------------------------------


class Work:
    """Statements, rows bound and rows copied since the last ``reset``; one per process."""

    statements = rows = widest = copies = 0

    @classmethod
    def reset(cls) -> None:
        cls.statements = cls.rows = cls.widest = cls.copies = 0


_exec_copy = bulk._exec_copy


async def _counted_copy(session, table, statement, records, page):  # noqa: ANN001, ANN202
    Work.copies += -(-len(records) // page)
    Work.rows += len(records)
    await _exec_copy(session, table, statement, records, page)


bulk._exec_copy = _counted_copy


def _watch(engine) -> None:  # noqa: ANN001
    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def seen(_conn, _cursor, _sql, parameters, _context, executemany) -> None:  # noqa: ANN001
        Work.statements += 1
        if executemany:
            Work.rows += len(parameters)
        else:
            Work.widest = max(Work.widest, len(parameters or ()))


def _rss() -> int:
    return int(FsPath("/proc/self/statm").read_text().split()[1]) * resource.getpagesize()


class Store:
    """A provisioned vfs store with the three fresh tables beside its own."""

    def __init__(self, engine: str, name: str) -> None:
        self.kind = engine
        self.file = SCRATCH / f"{name}.db"

    async def open(self) -> Store:
        if self.kind == "sqlite":
            for suffix in ("", "-wal", "-shm"):
                FsPath(f"{self.file}{suffix}").unlink(missing_ok=True)
            url = f"sqlite+aiosqlite:///{self.file}"
        else:
            await reset_postgres()
            url = PG
        self.storage = DatabaseStorage(url=url)
        if self.kind != "sqlite":
            await self.storage.install_extensions()
        assert (await self.storage.first_touch()).success
        self.host, self.tables = self.storage._host, self.storage._host.tables
        _watch(self.host.engine)
        async with self.host.engine.begin() as conn:
            for ddl in FRESH[self.kind]:
                await conn.execute(text(ddl))
        return self

    @asynccontextmanager
    async def begin(self):  # noqa: ANN201
        async with self.host.session_factory() as session, session.begin():
            yield session

    async def scalar(self, sql: str):  # noqa: ANN201
        async with self.host.engine.begin() as conn:
            return (await conn.execute(text(sql))).scalar_one()

    async def run(self, sql: str) -> None:
        async with self.host.engine.connect() as conn:
            raw = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await raw.exec_driver_sql(sql)

    async def wal(self) -> int:
        if self.kind == "sqlite":
            wal = FsPath(f"{self.file}-wal")
            return wal.stat().st_size if wal.exists() else 0
        return int(await self.scalar("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), '0/0')"))

    async def size(self, *names: str) -> int:
        if self.kind == "sqlite":
            wanted = ",".join(f"'{n}'" for n in names)
            index = f"SELECT name FROM sqlite_master WHERE tbl_name IN ({wanted})"
            return int(await self.scalar(f"SELECT coalesce(sum(pgsize),0) FROM dbstat WHERE name IN ({index})"))
        return sum([int(await self.scalar(f"SELECT pg_total_relation_size('{n}')")) for n in names])

    @asynccontextmanager
    async def meter(self, into: dict, label: str):  # noqa: ANN201
        if self.kind == "sqlite":
            await self.run("PRAGMA wal_checkpoint(TRUNCATE)")
        before = await self.wal()
        Work.reset()
        base, peak, stop = _rss(), [0], threading.Event()

        def poll() -> None:
            while not stop.wait(0.01):
                peak[0] = max(peak[0], _rss())

        thread = threading.Thread(target=poll, daemon=True)
        thread.start()
        wall, cpu = time.perf_counter(), time.process_time()
        cell: dict = {}
        yield cell
        cell |= {"seconds": round(time.perf_counter() - wall, 4), "client_cpu": round(time.process_time() - cpu, 4)}
        stop.set()
        thread.join()
        cell |= {"statements": Work.statements + Work.copies, "copies": Work.copies, "rows_written": Work.rows,
                 "widest_bind": Work.widest, "peak_mb": round(max(0, peak[0] - base) / 1e6, 1)}
        cell["wal_bytes"] = await self.wal() - before
        into[label] = cell

    async def write(self, start: int, stop: int, page: int = 5000) -> None:
        for at in range(start, stop, page):
            entries = [(Path(p), body) for p, body in documents(at, min(stop, at + page))]
            answer = await put(self.storage, entries)
            assert answer.success, answer.errors[:2]

    async def close(self) -> None:
        await self.storage.close()
        if self.kind == "sqlite":
            for suffix in ("", "-wal", "-shm"):
                FsPath(f"{self.file}{suffix}").unlink(missing_ok=True)
        else:
            await reset_postgres(create=False)


async def put(storage, entries):  # noqa: ANN001, ANN201
    return await storage.write(entries=[Entry(path=p, content=c) for p, c in entries], parents=True)


async def reset_postgres(*, create: bool = True) -> None:
    conn = await asyncpg.connect("postgresql://vfs:vfs@localhost:15419/vfs")
    await conn.execute("DROP DATABASE IF EXISTS spike_07 WITH (FORCE)")
    if create:
        await conn.execute("CREATE DATABASE spike_07")
    await conn.close()


def save(name: str, data: object) -> None:
    (HERE / "raw" / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")
    print(json.dumps(data, indent=1), file=sys.stderr)


# ---------------------------------------------------------------------------
# Kernel bridge
# ---------------------------------------------------------------------------


def ptr(values: array):  # noqa: ANN201
    return ctypes.c_void_p(values.buffer_info()[0]) if len(values) else None


def ends(blobs) -> tuple[array, bytes]:  # noqa: ANN001
    out, total = array("Q"), 0
    for blob in blobs:
        total += len(blob)
        out.append(total)
    return out, b"".join(blobs)


class Answer:
    """An ``Out``: columns copied out on demand, freed on ``free``."""

    def __init__(self, handle: int) -> None:
        self.handle = ctypes.c_void_p(handle)

    def column(self, which: int):  # noqa: ANN201
        size = ctypes.c_size_t()
        at = KIT.column(self.handle, which, ctypes.byref(size))
        code = _WIDTH.get(which)
        raw = ctypes.string_at(at, size.value * (array(code).itemsize if code else 1)) if size.value else b""
        return raw if code is None else array(code, raw)

    def blobs(self, which_ends: int, which_data: int) -> list[bytes]:
        data, at, out = self.column(which_data), 0, []
        for end in self.column(which_ends):
            out.append(data[at:end])
            at = end
        return out

    def free(self) -> None:
        KIT.release(self.handle)


def explode(rows: list[tuple[int, bytes, int]]) -> tuple[array, array]:
    """``(gram, blob, count)`` rows to the loose ``(gram, id)`` columns, in key order."""
    keys, total = array("I", [r[0] for r in rows]), sum(r[2] for r in rows)
    cuts, data = ends([r[1] for r in rows])
    out_key, out_id = array("I", bytes(4 * total)), array("q", bytes(8 * total))
    KIT.explode(len(rows), ptr(keys), ptr(cuts), data, len(data), ptr(out_key), ptr(out_id))
    return out_key, out_id


def chunks_of(files: list[tuple[str, str]]) -> list[list[str]]:
    rows = [(Path(p), body, p.rsplit(".", 1)[-1]) for p, body in files]
    return [[c.content for c in pieces] for pieces in Chunk.split_batch(rows)]


def gram_blobs(docs: list[tuple[int, str]]) -> list[tuple[int, bytes, int]]:
    builder = postings_builder()
    builder.add_raw_docs(docs)
    out = []
    while (batch := builder.next_batch(1 << 20)) is not None:
        out += batch
    return out


def term_rows(docs: list[tuple[int, str]]) -> tuple[list[tuple[str, int, int]], list[int]]:
    """The loose ``(term, chunk_id, tf)`` rows of *docs* in key order, and each document's length."""
    builder = lexical_builder()
    lengths = builder.add_docs(docs)
    builder.finish()
    out: list[tuple[str, int, int]] = []
    while (batch := builder.next_batch(20_000)) is not None:
        for term, _no, _count, ids, tfs, _dls in batch:
            out += [(term, i, tf) for i, tf in zip(varints(ids, ids=True), varints(tfs), strict=True)]
    return out, lengths


def varints(blob: bytes, *, ids: bool = False) -> list[int]:
    if ids and max(blob) < 0x80:
        total, out = 0, []
        for byte in blob[1:]:
            total += byte
            out.append(total)
        return out
    out, value, shift = [], 0, 0
    for byte in blob:
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            out.append(value)
            value = shift = 0
        else:
            shift += 7
    if ids:
        total, seen = 0, []
        for delta in out[1:]:
            total += delta
            seen.append(total)
        return seen
    return out

