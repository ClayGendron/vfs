"""Exercise bounded native builders, body-free compaction and one-page durable restart.

Run only on an empty disposable database. SQL identifiers are benchmark constants.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import sqlite3
import struct
import subprocess
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import LiteralString, cast

import psycopg

from vfs.models.code_grams import folded_bytes
from vfs.models.lexical import lexical_builder
from vfs.models.postings import postings_builder

WIDTH = 1000
CHUNKS = 10
LENGTH = struct.Struct("<I")


def block(b):
    return LENGTH.pack(len(b)) + b


def fields(buf):
    start = 0
    while start < len(buf):
        size = LENGTH.unpack_from(buf, start)[0]
        start += LENGTH.size
        yield buf[start : start + size]
        start += size
    assert start == len(buf)


def chunk_texts(i, version):
    tag = "needle" if (i + 5 * version) % 73 == 0 else "stable"
    # 4,096 ASCII bytes per file. Each file has ten explicit chunks, no split cost.
    word = f"group{i % 17} doc{i % 257} {tag} omega " if version == 1 else f"group{i % 11} {tag} delta delta omega "
    common = (word * 17)[:409]
    return [common] * 9 + [f"{i:08d} " + common[:406]]


def build(docs):
    """Re-use the two shipping Rust builders. Persist raw frequencies, never per-page IDF."""
    gram = postings_builder()
    lex = lexical_builder()
    bodies = []
    chunks = []
    for i, version in docs:
        if version:
            parts = chunk_texts(i, version)
            chunks.extend(((i - 1) * CHUNKS + j, s) for j, s in enumerate(parts, 1))
            bodies.append((i, folded_bytes("".join(parts))))
    gram.add_docs(bodies)
    lengths = lex.add_docs(chunks)
    n, _ = lex.finish()
    out: defaultdict[bytes, bytes | bytearray] = defaultdict(bytearray)
    while rows := gram.next_batch(1 << 20):
        for key, data, _ in rows:
            out[b"g" + key.to_bytes(3, "big")] = data
    while rows := lex.next_batch(8192):
        for term, _, _, ids, tf, dl in rows:
            out[b"t" + term.encode()] += block(ids) + block(tf) + block(dl)
    out[b"m"] = b"".join(
        struct.pack("<QI10I", i, version, *lengths[offset * 10 : offset * 10 + 10])
        for offset, (i, version) in enumerate(d for d in docs if d[1])
    )
    return {k: bytes(v) for k, v in out.items()}, (n, sum(lengths))


def pack(rows):
    return b"".join(block(k) + block(v) for k, v in sorted(rows.items()))


class Fold:
    def __init__(self, exe):
        self.proc = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def close(self):
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.close()
        assert self.proc.wait(timeout=15) == 0
        self.proc.stdout.close()

    def merge(self, old, new, dead):
        meta = dict()
        for side, docs in enumerate((old.pop(b"m"), new.pop(b"m"))):
            for at in range(0, len(docs), 52):
                i = struct.unpack_from("<Q", docs, at)[0]
                if i not in dead or side == 1:
                    meta[i] = docs[at : at + 52]
        replaced = b"".join(struct.pack("<Q", i) for i in dead)
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(block(block(replaced) + block(pack(old)) + block(pack(new))))
        self.proc.stdin.flush()
        n = LENGTH.unpack(self.proc.stdout.read(4))[0]
        payload = self.proc.stdout.read(n)
        assert len(payload) == n
        stream = fields(payload)
        return {**dict(zip(stream, stream, strict=True)), b"m": b"".join(meta[i] for i in sorted(meta))}


class Store:
    def __init__(self, target):
        self.pg = target.startswith("dbname=")
        if self.pg:
            self.db = psycopg.connect(target, autocommit=True)
        else:
            self.db = sqlite3.connect(target, isolation_level=None, timeout=0)
            self.db.execute("pragma journal_mode=wal")
            self.db.execute("pragma synchronous=full")
            self.db.execute("pragma cache_size=-8192")
        self.calls = 0

    def sql(self, stmt, *args):
        self.calls += 1
        return self.db.execute(stmt.replace("?", "%s") if self.pg else stmt, args)

    def close(self):
        self.db.close()

    def one(self, stmt, *args):
        return self.sql(stmt, *args).fetchone()[0]

    def setup(self):
        self.sql("create table progress(id int primary key,base int,done int,live int,fence int)")
        self.sql("insert into progress values(1,0,0,0,1)")
        for name in ("base", "next"):
            self.sql(f"create table {name}_part(p int, k bytea, v bytea, primary key(p,k))")
            self.sql(f"create index {name}_lookup on {name}_part(k,p)")
        self.sql("create table source(i integer primary key, path text, ver int, changed int)")
        self.sql("create index pending on source(i) where changed=1")

    def put(self, table, p, items):
        rows = [(p, k, v) for k, v in sorted(items.items())]
        if self.pg:
            self.calls += 1
            assert isinstance(self.db, psycopg.Connection)
            # Names are fixed harness prefixes and numeric page identifiers.
            command = cast(LiteralString, f"copy {table}_part from stdin (format binary)")
            with self.db.cursor().copy(command) as c:
                c.set_types(["int4", "bytea", "bytea"])
                for row in rows:
                    c.write_row(row)
        else:
            for j in range(0, len(rows), 200):
                values = rows[j : j + 200]
                self.sql(
                    f"insert into {table}_part values " + ",".join(["(?,?,?)"] * len(values)),
                    *(x for row in values for x in row),
                )

    def get(self, table, p):
        return dict(self.sql(f"select k,v from {table}_part where p=?", p).fetchall())

    def size(self):
        if self.pg:
            return self.one(
                "select coalesce(sum(pg_total_relation_size(oid)),0)::bigint from pg_class where relname in ('base_part','next_part')"
            )
        return (self.one("pragma page_count") - self.one("pragma freelist_count")) * self.one("pragma page_size")

    def checkpoint(self, p, table, data, fence=1, fail=False):
        self.sql("begin")
        self.put(table, p, data)
        if fail:
            os._exit(42)
        col = "base" if table == "base" else "done"
        n = self.sql(f"update progress set {col}=? where id=1 and {col}=? and fence=?", p, p - 1, fence).rowcount
        self.sql("commit" if n else "rollback")
        return n

    def seed(self, n):
        if self.pg:
            self.sql(
                "insert into source select i,'/team/' || lpad(i::text,9,'0'),1,0 from generate_series(1,?) as g(i)", n
            )
            self.sql("analyze source")
        else:
            self.sql(
                """with recursive ids(i) as (select 1 union all select i+1 from ids where i<?)
                     insert into source select i,printf('/team/%09d',i),1,0 from ids""",
                n,
            )
            self.sql("analyze source")


def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def report(phase, db, start, **metrics):
    print(
        json.dumps(
            dict(
                phase=phase,
                engine="pg" if db.pg else "sqlite",
                seconds=round(time.monotonic() - start, 4),
                client_peak_kib=rss(),
                sql=db.calls,
                **metrics,
            )
        ),
        flush=True,
    )


def cold(db, n):
    db.setup()
    db.seed(n)
    db.calls = 0
    size0 = db.size()
    t = time.monotonic()
    payload = rows = chunks = 0
    for p in range(1, n // WIDTH + 1):
        docs = db.sql("select i,ver from source where i>? and i<=? order by i", (p - 1) * WIDTH, p * WIDTH).fetchall()
        data, (nc, _) = build(docs)
        assert db.checkpoint(p, "base", data)
        payload += sum(map(len, data.values()))
        rows += len(data)
        chunks += nc
        if p % 100 == 0:
            report("cold_progress", db, t, files=p * WIDTH)
    report("cold", db, t, files=n, chunks=chunks, rows=rows, payload=payload, bytes=db.size() - size0)
    assert chunks == CHUNKS * n


def daily(db, fold, n, crash):
    done = db.one("select done from progress")
    assert db.one("select base from progress") == n // WIDTH
    db.calls = 0
    t = time.monotonic()
    rows = payload = 0
    digest = hashlib.sha256()
    tests = 0
    cpu = time.process_time()
    for p in range(done + 1, n // WIDTH + 1):
        old = db.get("base", p)
        # One in ten changes. A tenth of those are removed.
        changes = [(i, 2 if i % 100 else 0) for i in range((p - 1) * WIDTH + 10, p * WIDTH + 1, 10)]
        delta, _ = build(changes)
        data = fold.merge(old, delta, dict(changes))
        if p in {1, 2, n // WIDTH // 2, n // WIDTH}:
            versions = dict(changes)
            check, _ = build([(i, versions.get(i, 1)) for i in range((p - 1) * WIDTH + 1, p * WIDTH + 1)])
            assert check == data, (p, set(check) ^ set(data))
            tests += 1
        digest.update(pack(data))
        assert db.checkpoint(p, "next", data, fail=(p == crash))
        payload += sum(map(len, data.values()))
        rows += len(data)
        if p % 100 == 0:
            report("fold_progress", db, t, files=p * WIDTH)
    assert db.sql("update progress set live=1 where live=0 and done=base and fence=1").rowcount == 1
    report(
        "fold",
        db,
        t,
        restart=done,
        pages=n // WIDTH - done,
        rows=rows,
        payload=payload,
        clean_pages=tests,
        bytes=db.size(),
        digest=digest.hexdigest(),
        cpu=round(time.process_time() - cpu, 4),
        fold_peak_kib=int(Path(f"/proc/{fold.proc.pid}/status").read_text().split("VmHWM:")[1].split()[0]),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("phase", choices=["cold", "fold"])
    parser.add_argument("n", type=int)
    parser.add_argument("--crash", type=int)
    parser.add_argument("--exe", default="../fold")
    args = parser.parse_args()
    assert args.n % WIDTH == 0
    with closing(Store(args.target)) as db:
        if args.phase == "cold":
            cold(db, args.n)
        else:
            with closing(Fold(args.exe)) as fold:
                daily(db, fold, args.n, args.crash)


if __name__ == "__main__":
    main()
