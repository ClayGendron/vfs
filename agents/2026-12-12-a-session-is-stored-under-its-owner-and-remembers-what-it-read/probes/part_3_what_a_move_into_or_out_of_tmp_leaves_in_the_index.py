"""What a move or a restore with ``to`` into or out of ``/tmp`` leaves in the index, on dev and with the stamp of decision 16.

Run from the repository root, with the scratch Postgres up:

    uv run --no-sync python <this file>

It runs on SQLite in memory and on Postgres, in a schema of its own that it drops, each with the
hashing embedder, so ``rebuild`` writes a vector for each chunk row and ``search`` runs its vector
leg, which ranks every chunk with a vector whatever the word. Three designs:

- dev as it is: no rule for ``/tmp`` at all.
- the review's stamp: a prototype of decision 16's chunk-pass rule and search term, with a move
  into ``/tmp`` stamped ``chunked``, ``encoded`` and ``indexable`` false and its chunk rows deleted,
  and a move out stamped ``chunked`` and ``encoded`` false; the fingerprint the chunk pass skips on
  (``chunk_source_hash``, ``chunk_generation``) and the link stamps are kept.
- the stamp decided: the same, with the fingerprint, the link stamps and ``indexed_epoch`` cleared
  in both directions, as a replacing copy clears them (``topology.py:1104-1111``), and, into
  ``/tmp``, the row's extracted ``links`` out-edges deleted by source as the chunk pass deletes them
  (``links.py:134-142``), as the second review asked.

``/docs/report.md`` holds one markdown link to ``/docs/target.md``, so the first rebuild extracts
one ``links`` out-edge for it, with its ``context`` line; each row's extracted out-edges are counted.

The prototype stands in for the design in three places, each a patch of this process alone: the
chunk pass's ``_assess_and_split`` sorts a row beneath ``/tmp`` as a body the index does not take
and makes no chunk row for it; ``search``'s scan side drops a row beneath ``/tmp`` after
``entries_for_scan`` returns; and the stamp is one transaction sent right after the verb commits,
where the design sends it inside the verb's transaction. Nothing of ``src/`` is changed.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from vfs import AsyncVirtualFileSystem, Authority
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import indexing, search
from vfs.storage.backends.database.scope import ScanNominees
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
SCHEMA = "amend_part_3"
TMP_LOW, TMP_HIGH = "/tmp/", "/tmp0"

_ORIGINAL_SPLIT = indexing._assess_and_split
_ORIGINAL_SCAN = search.entries_for_scan


def beneath_tmp(path: str) -> bool:
    return TMP_LOW < path < TMP_HIGH


# ---------------------------------------------------------------------------
# The prototype of decision 16
# ---------------------------------------------------------------------------


def split_with_tmp_rule(rows: Any, generation: str, links_generation: str) -> Any:
    """A row beneath /tmp is a body the index does not take: no chunk row, no link, stamped NOT indexable."""
    outside = [row for row in rows if not beneath_tmp(row.path)]
    work = _ORIGINAL_SPLIT(outside, generation, links_generation)
    for row in rows:
        if beneath_tmp(row.path):
            work.ineligible.append((row.entry_id, row.version))
            fresh = row.content_hash == row.chunk_source_hash and row.chunk_generation == generation
            if not fresh:
                work.resplit_ids.append(row.entry_id)
    return work


async def scan_with_tmp_term(*args: Any, **kwargs: Any) -> ScanNominees:
    found = await _ORIGINAL_SCAN(*args, **kwargs)
    return ScanNominees([row for row in found.rows if not beneath_tmp(row["path"])], found.overflow)


def prototype(on: bool) -> None:
    indexing._assess_and_split = split_with_tmp_rule if on else _ORIGINAL_SPLIT  # type: ignore[assignment]
    search.entries_for_scan = scan_with_tmp_term if on else _ORIGINAL_SCAN  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# The stamp a move or a restore with `to` sends
# ---------------------------------------------------------------------------

FINGERPRINT = (
    "chunk_source_hash = NULL, chunk_generation = NULL, link_source_hash = NULL, "
    "link_generation = NULL, indexed_epoch = NULL"
)


async def stamp(
    engine: AsyncEngine, prefix: str, path: str, *, into: bool, clear_fingerprint: bool, drop_links: bool
) -> None:
    where = "deleted_at IS NULL AND (path = :p OR (path > :lo AND path < :hi))"
    binds = {"p": path, "lo": path + "/", "hi": path + "0", "f": False}
    sets = ["chunked = :f", "encoded = (kind = 'directory')"]
    if into:
        sets.append("indexable = :f")
    if clear_fingerprint:
        sets.append(FINGERPRINT)
    async with engine.begin() as c:
        if into:
            ids = f"SELECT entry_id FROM {prefix}vfs_entries WHERE {where}"
            await c.execute(text(f"DELETE FROM {prefix}vfs_chunks WHERE entry_id IN ({ids})"), binds)
            if drop_links:
                extracted = "edge_type = 'links' AND provenance = 'extracted'"
                await c.execute(
                    text(f"DELETE FROM {prefix}vfs_edges WHERE source_id IN ({ids}) AND {extracted}"), binds
                )
        await c.execute(text(f"UPDATE {prefix}vfs_entries SET {', '.join(sets)} WHERE {where}"), binds)


# ---------------------------------------------------------------------------
# What is read back
# ---------------------------------------------------------------------------


def engine_of(storage: object) -> AsyncEngine:
    for holder in (storage, getattr(storage, "_host", None)):
        if holder is not None and hasattr(holder, "__dict__"):
            for value in vars(holder).values():
                if isinstance(value, AsyncEngine):
                    return value
    raise LookupError("no engine")


async def state(engine: AsyncEngine, prefix: str, path: str) -> str:
    async with engine.connect() as c:
        row = (
            await c.execute(
                text(
                    f"SELECT entry_id, chunked, indexable, encoded FROM {prefix}vfs_entries "
                    "WHERE path = :p AND deleted_at IS NULL"
                ),
                {"p": path},
            )
        ).one()
        chunks = (
            await c.execute(text(f"SELECT count(*) FROM {prefix}vfs_chunks WHERE entry_id = :e"), {"e": row.entry_id})
        ).scalar_one()
        vectors = (
            await c.execute(
                text(f"SELECT count(*) FROM {prefix}vfs_chunks WHERE entry_id = :e AND embedding IS NOT NULL"),
                {"e": row.entry_id},
            )
        ).scalar_one()
        epoch = (
            await c.execute(text(f"SELECT current_gram_epoch FROM {prefix}vfs_index_state WHERE id = 1"))
        ).scalar_one_or_none()
        docs = (
            await c.execute(
                text(f"SELECT count(*) FROM {prefix}vfs_lex_docs WHERE epoch = :ep AND entry_id = :e"),
                {"ep": epoch, "e": row.entry_id},
            )
        ).scalar_one()
        links = (
            await c.execute(
                text(
                    f"SELECT count(*) FROM {prefix}vfs_edges WHERE source_id = :e "
                    "AND edge_type = 'links' AND provenance = 'extracted'"
                ),
                {"e": row.entry_id},
            )
        ).scalar_one()
    flags = f"chunked={bool(row.chunked)} indexable={bool(row.indexable)} encoded={bool(row.encoded)}"
    lexical = f"lexical docs in the published epoch {docs}"
    return f"{flags}, chunk rows {chunks} ({vectors} with a vector), {lexical}, extracted out-edges {links}"


async def found(fs: AsyncVirtualFileSystem, word: str) -> list[str]:
    result = await fs.search(word, authority=SYSTEM)
    return [str(row.path) for row in result.rows]


# ---------------------------------------------------------------------------
# One design on one engine
# ---------------------------------------------------------------------------


async def run(engine_name: str, design: str) -> None:
    pg = engine_name == "Postgres 16"
    if pg:
        admin = create_async_engine(URL)
        async with admin.begin() as c:
            await c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await admin.dispose()
    embedder = HashEmbeddingProvider()
    storage = PostgresStorage(url=URL, schema=SCHEMA, embedder=embedder) if pg else InMemoryStorage(embedder=embedder)
    prefix = f"{SCHEMA}." if pg else ""
    fs = AsyncVirtualFileSystem(storage=storage)
    on = design != "dev as it is"
    clear = design == "the stamp decided"
    prototype(on)
    print(f"### {engine_name}, {design}\n")
    try:
        await fs.write(path="/docs/target.md", content="a target\n", parents=True, authority=SYSTEM)
        report = "okapiword in a report, see [the target](/docs/target.md)\n"
        await fs.write(path="/docs/report.md", content=report, authority=SYSTEM)
        await fs.write(path="/docs/old.md", content="wombatword in an old note\n", authority=SYSTEM)
        await fs.mkdir("/tmp/ann/s1", parents=True, authority=SYSTEM)
        await fs.write(path="/tmp/ann/s1/cut.txt", content="quokkaword in cut output\n", authority=SYSTEM)
        await fs.write(path="/tmp/ann/s1/kept.txt", content="numbatword in a kept file\n", authority=SYSTEM)
        engine = engine_of(storage)
        print("- first rebuild:", (await storage.rebuild()).success)
        for path in ("/docs/report.md", "/tmp/ann/s1/cut.txt"):
            print(f"- {path} after it: {await state(engine, prefix, path)}")
        print("- search quokkaword:", await found(fs, "quokkaword"))
        print("- move /docs/report.md into /tmp/ann/s1:", (await fs.move("/docs/report.md", "/tmp/ann/s1/report.md", authority=SYSTEM)).success)
        print("- move /tmp/ann/s1/cut.txt out to /docs:", (await fs.move("/tmp/ann/s1/cut.txt", "/docs/cut.txt", authority=SYSTEM)).success)
        await fs.delete("/docs/old.md", authority=SYSTEM)
        await fs.delete("/tmp/ann/s1/kept.txt", authority=SYSTEM)
        print("- restore /docs/old.md with to into /tmp/ann/s1:", (await fs.restore("/docs/old.md", to="/tmp/ann/s1/old.md", authority=SYSTEM)).success)
        print("- restore /tmp/ann/s1/kept.txt with to out to /docs:", (await fs.restore("/tmp/ann/s1/kept.txt", to="/docs/kept.txt", authority=SYSTEM)).success)
        if on:
            for path in ("/tmp/ann/s1/report.md", "/tmp/ann/s1/old.md"):
                await stamp(engine, prefix, path, into=True, clear_fingerprint=clear, drop_links=clear)
            for path in ("/docs/cut.txt", "/docs/kept.txt"):
                await stamp(engine, prefix, path, into=False, clear_fingerprint=clear, drop_links=False)
        print(f"- /tmp/ann/s1/report.md before the next pass: {await state(engine, prefix, '/tmp/ann/s1/report.md')}")
        print("- search okapiword before the next pass:", await found(fs, "okapiword"))
        print("- second rebuild:", (await storage.rebuild()).success)
        for path in ("/tmp/ann/s1/report.md", "/tmp/ann/s1/old.md", "/docs/cut.txt", "/docs/kept.txt"):
            print(f"- {path} after it: {await state(engine, prefix, path)}")
        for word in ("okapiword", "wombatword", "quokkaword", "numbatword"):
            print(f"- search {word} after it:", await found(fs, word))
        print()
    finally:
        prototype(False)
        await fs.close()
        if pg:
            admin = create_async_engine(URL)
            async with admin.begin() as c:
                await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            await admin.dispose()


async def main() -> None:
    for engine_name in ("SQLite in memory", "Postgres 16"):
        for design in ("dev as it is", "the review's stamp", "the stamp decided"):
            await run(engine_name, design)


if __name__ == "__main__":
    asyncio.run(main())
