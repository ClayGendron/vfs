"""Five small facts, each run on dev at bd9bc4d1 on SQLite: a per-generation flag computed in the statement that
reads the generations; what a grep answers at the seam of a chunk-generation bump; what the options hash costs as one
digest and as two halves; what the verb and the bare binding answer for patterns the walk's defensive rules name; and
how many lines the matcher finds for the rows tests/models/test_code_grams.py sets up through Python re.

    uv run --no-sync python p07_small_facts_the_amendment_rests_on.py
"""

from __future__ import annotations

import asyncio
import hashlib
import pathlib
import tempfile
import timeit
import warnings

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.dialects import postgresql, sqlite

from vfs import AsyncVirtualFileSystem, DatabaseStorage
from vfs.native import extension
from vfs.pattern_matching.grep import PatternError, compile_verifier
from vfs.storage.backends.database import indexing
from vfs.storage.backends.database.seams import installed


def flagged(tables, pointer: int, version: int, gram_half: str):
    """The statement of live_set, with one flag a row: the format version and the hash's first 32 characters."""
    epochs = tables.gram_epochs
    delta = and_(epochs.c.base_epoch == pointer, epochs.c.published_at.isnot(None))
    current = and_(epochs.c.format_version == version, func.substr(epochs.c.options_hash, 1, 32) == gram_half)
    live = or_(epochs.c.epoch == pointer, delta)
    return select(epochs.c.epoch, case((current, 1), else_=0)).where(live).order_by(epochs.c.epoch)


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{pathlib.Path(tmp) / 'p07.db'}")
        fs = AsyncVirtualFileSystem(storage=storage)
        for i in range(5):
            assert (await fs.write(path=f"/u/f{i}.c", content=f"p{i} = kmalloc({i});\n", parents=True)).success
        assert (await storage.rebuild()).success
        assert (await fs.write(path="/u/new.c", content="q = kmalloc(9);\n")).success
        assert (await storage.refresh()).success
        tables, version, whole = storage._host.tables, indexing.INDEX_FORMAT_VERSION, indexing.index_options_hash()

        print("1. the flag a generation, computed in the statement")
        async with storage._host.session_factory() as session:
            pointer = await indexing.current_epoch(session, tables)
            statement = flagged(tables, pointer, version, whole[:32])
            print("   sqlite  :", " ".join(str(statement.compile(dialect=sqlite.dialect())).split()))
            print("   postgres:", " ".join(str(statement.compile(dialect=postgresql.dialect())).split()))
            print("   live_set today:", await indexing.live_set(session, tables, pointer))
            for label, other in (
                ("the running code's first half", flagged(tables, pointer, version, whole[:32])),
                ("another first half", flagged(tables, pointer, version, "0" * 32)),
                ("another format version", flagged(tables, pointer, version + 1, whole[:32])),
            ):
                print(f"   rows under {label}:", [tuple(row) for row in await session.execute(other)])

        print("2. a grep at rebuild:before-publish, the chunk generation bumped")
        real, seen = indexing.chunk_generation, []

        async def observe() -> None:
            async with storage._host.session_factory() as session:
                pointer = await indexing.current_epoch(session, tables)
                matches = await indexing._fingerprint_matches(session, tables, pointer)
            grepped = await fs.grep("kmalloc", paths=("/u",), output_mode="files")
            seen.append((pointer, matches, len(grepped.observations), [e.message for e in grepped.errors]))

        indexing.chunk_generation = lambda: real() + "-bumped"
        try:
            with installed("rebuild:before-publish", observe):
                assert (await storage.rebuild()).success
        finally:
            indexing.chunk_generation = real
        print("   pointer, whole fingerprint matches, grep rows, grep errors:", seen)

        await fs.close()

    print("3. the options hash, seconds a call")

    def halves() -> str:
        grams = f"gram=3;fold=nl+f36474f9f808b2ba;bytes={indexing.MAX_INDEXABLE_BYTES};grams={indexing.MAX_DISTINCT_GRAMS}"
        rest = f"{indexing.options_fingerprint()};chunks={indexing.chunk_generation()}"
        return hashlib.sha256(grams.encode()).hexdigest()[:32] + hashlib.sha256(rest.encode()).hexdigest()[:32]

    calls = 200_000
    print(f"   today, one digest: {timeit.timeit(indexing.index_options_hash, number=calls) / calls:.2e}")
    print(f"   two halves, each string built in the call: {timeit.timeit(halves, number=calls) / calls:.2e}")
    print(f"   length of the two halves: {len(halves())}")

    print("4. the verb and the bare binding")
    warnings.simplefilter("ignore", FutureWarning)
    for pattern in (r"(?-u:\xff)abc", r"(?i-u)k", r"[^\s\S]x", "abc\ud800def", r"\<x", r"\b{start-half}x", "a\\rb"):
        try:
            compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            verb = "admitted"
        except PatternError as exc:
            verb = f"refused ({str(exc)[:60]})"
        try:
            extension().ContentMatcher(pattern, False)
            binding = "admitted"
        except (ValueError, UnicodeEncodeError) as exc:
            binding = f"refused ({str(exc).splitlines()[-1][:60]})"
        print(f"   {pattern!r}: the verb {verb}; the binding alone {binding}")

    print("5. lines the matcher finds, where the gram tests ask Python re")
    for pattern, body in (
        ("(?i)iii", "zz\u0131\u0131\u0131zz"),
        ("(?i)\u0131\u0131\u0131", "zzIIIzz"),
        ("\u0131\u0131\u0131", "zz\u0131\u0131\u0131zz"),
        ("(?i)\u0130bc", "zzibczz"),
        ("(?i)ibc", "zz\u0130bczz"),
        ("caf\u00e9", "cafe\u0301 au lait"),
        (r"foo\bbar", "foobar"),
    ):
        verifier = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
        counts, _ = verifier.count_lines([body], cap=None, invert=False, budget=None)
        print(f"   {pattern!r} in {body!r}: {counts[0]}")


asyncio.run(main())
