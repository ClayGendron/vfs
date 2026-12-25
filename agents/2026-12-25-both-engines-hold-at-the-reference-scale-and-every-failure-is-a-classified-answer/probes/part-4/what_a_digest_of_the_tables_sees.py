"""The digest of every statement ``create_all`` sends, on both engines, and which changes of a table move it."""

from __future__ import annotations

import hashlib
import sys

from sqlalchemy import Column, Index, Integer, MetaData, create_mock_engine

from vfs.models.kernel_rows import build_kernel_tables
from vfs.models.rows import build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig


def statements(metadata: MetaData, url: str) -> list[str]:
    sent: list[str] = []
    engine = create_mock_engine(url, lambda element, *_a, **_k: sent.append(str(element.compile(dialect=engine.dialect))))
    metadata.create_all(engine, checkfirst=False)
    return sent


def digest(*families: MetaData, ordered: bool = True) -> str:
    text = [
        s
        for metadata in families
        for url in ("sqlite://", "postgresql://")
        for s in (sorted(statements(metadata, url)) if ordered else statements(metadata, url))
    ]
    return hashlib.sha256("\n".join(text).encode()).hexdigest()[:16]


def mount() -> tuple[MetaData, MetaData]:
    # The family is cached and this probe changes one, so each call builds it again.
    build_vfs_tables.cache_clear()
    return (
        build_vfs_tables().metadata,
        build_vfs_tables(native_embedding=NativeEmbeddingConfig(dimension=8)).metadata,
    )


def main() -> None:
    print("# What a digest of the tables sees\n")
    for name, family in (("mount", mount()[0]), ("mount, a native vector column", mount()[1]),
                         ("kernel", build_kernel_tables().metadata)):
        for url in ("sqlite://", "postgresql://"):
            sent = statements(family, url)
            print(f"- {name}, {url}: {len(sent)} statements, {len('\n'.join(sent))} characters")
    pg = statements(mount()[1], "postgresql://")
    for word in ("CREATE TYPE", "SET STORAGE", "USING hnsw", "VECTOR("):
        print(f"- Postgres statements that hold {word}: {sum(word in s for s in pg)}")
    print(f"- driver modules imported: {[m for m in ('psycopg2', 'asyncpg', 'psycopg') if m in sys.modules]}")
    whole = digest(*mount())
    print(f"- the mount's digest at 0b0dbfda: {whole}")
    print(f"- the kernel's digest at 0b0dbfda: {digest(build_kernel_tables().metadata)}")
    print(f"- without the native family it is: {digest(mount()[0])}")
    # An index is hashed by its address, so each family built beside the last gives its set of indexes an order of its own.
    built = [mount() for _ in range(12)]
    print(f"- twelve families, statements in the order create_all sends them: {len({digest(*f, ordered=False) for f in built})} digests")
    print(f"- the same twelve, statements sorted: {len({digest(*f) for f in built})} digest")

    family = mount()
    family[0].tables["vfs_lock"].append_column(Column("one_more", Integer))
    print(f"- one column more moves it: {digest(*family) != whole}")
    family = mount()
    Index("ix_one_more", family[0].tables["vfs_entries"].c.version)
    print(f"- one index more moves it: {digest(*family) != whole}")
    print(f"- the same tables again give the same digest: {digest(*mount()) == whole}")


main()
