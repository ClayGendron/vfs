"""The fresh row: which changes of a file write it, what makes it valid, what grep skips by it, and who removes it.

Every case runs on SQLite and on each server leg. Costs are counted: bodies fetched, statements sent, pages read.
"""

from __future__ import annotations

import random
import re
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, literal_column, select, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.documents import pdf_bytes
from tests.support.integrity_contract import plant_blob_rewrite, plant_rewrite
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs import deadline as deadline_module
from vfs.deadline import WALL_TIME_CAUSE
from vfs.models import Entry
from vfs.models.fresh import pack_tests, signature_tag, signature_tests
from vfs.paths import Path
from vfs.pattern_matching import compile_verifier
from vfs.results import ErrorKind
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import fresh as fresh_module
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import indexing as indexing_module
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database import scope as scope_module
from vfs.storage.backends.database.dialects import GENERIC, StaleSnapshot
from vfs.storage.backends.database.fresh import SignatureTest, valid
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping, Sequence

    from vfs.results import Rows

LEGS = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

PLAIN = {f"/a/{n:03}.md": f"plain words number {n}\n" for n in range(20)}


@pytest.fixture(params=LEGS)
async def storage(request: pytest.FixtureRequest, tmp_path: Any) -> AsyncIterator[DatabaseStorage]:
    if request.param is None:
        made = SQLiteStorage(path=tmp_path / "vfs.db")
        yield made
        await made.close()
        return
    async with server_storage(request.param) as served:
        yield served


@pytest.fixture
def bodies(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The entry ids whose bodies grep fetched, in order."""
    fetched: list[str] = []
    inner = grep_module.content_for_entries

    async def spied(session: Any, tables: Any, profile: Any, budget: int, ids: Sequence[str]) -> Any:
        fetched.extend(ids)
        return await inner(session, tables, profile, budget, ids)

    monkeypatch.setattr(grep_module, "content_for_entries", spied)
    return fetched


# ---------------------------------------------------------------------------
# The write
# ---------------------------------------------------------------------------


class TestEveryChangeOfTextWritesTheRow:
    async def test_a_write_an_overwrite_an_edit_and_an_append(self, storage: DatabaseStorage) -> None:
        """Guards: a site that stores a text and leaves the row of the text before it."""
        path = Path("/a.md")
        await _write(storage, {"/a.md": "first words\n"})
        assert await _valid(storage) == {"/a.md"}
        # A text file names no rendering, on the entry's side and on the row's: two absent names are one name.
        assert [row["render_generation"] for row in await _rows(storage)] == [None]
        await _write(storage, {"/a.md": "second words\n"})
        assert await _valid(storage) == {"/a.md"}
        edited = await storage.edit(edits=[EditOperation(old="second", new="third")], path=path, authority=SYSTEM)
        assert edited.success is True and await _valid(storage) == {"/a.md"}
        tail = [Entry(path=path, content="and a tail\n")]
        assert (await storage.write(entries=tail, append=True, authority=SYSTEM)).success is True
        assert await _valid(storage) == {"/a.md"}
        assert await _admitted(storage, "third") == await _admitted(storage, "and a tail") == {"/a.md"}
        assert await _admitted(storage, "second") == set()
        (row,) = await _rows(storage)
        assert (row["words_tag"], row["words_ext"], row["chunk_lengths"], row["words"]) == (None,) * 4

    async def test_a_text_that_returns_to_an_earlier_one_has_a_valid_row(self, storage: DatabaseStorage) -> None:
        for text in ("zebracorn\n", "plain words\n", "zebracorn\n"):
            await _write(storage, {"/a.md": text})
        assert await _valid(storage) == {"/a.md"} == await _admitted(storage, "zebracorn")

    async def test_copies_a_move_a_delete_and_a_restore(self, storage: DatabaseStorage) -> None:
        await _write(storage, {"/d/a.md": "zebracorn\n", "/d/b.md": "plain words\n", "/x.md": "other\n"})
        assert (await storage.copy(operations=[_pair("/d", "/e")], authority=SYSTEM)).success is True
        assert await _valid(storage) == {"/d/a.md", "/d/b.md", "/e/a.md", "/e/b.md", "/x.md"}
        replacing = await storage.copy(operations=[_pair("/d/a.md", "/x.md")], replace=True, authority=SYSTEM)
        assert replacing.success is True
        assert await _admitted(storage, "zebracorn") == {"/d/a.md", "/e/a.md", "/x.md"}
        assert (await storage.move(operations=[_pair("/e", "/f")], authority=SYSTEM)).success is True
        assert (await storage.delete(path=Path("/d"), authority=SYSTEM)).success is True
        assert await _valid(storage) == {"/d/a.md", "/d/b.md", "/f/a.md", "/f/b.md", "/x.md"}
        assert (await storage.restore(path=Path("/d"), authority=SYSTEM)).success is True
        assert await _admitted(storage, "zebracorn") == {"/d/a.md", "/f/a.md", "/x.md"}

    async def test_a_purge_leaves_no_row(self, storage: DatabaseStorage) -> None:
        await _write(storage, {"/d/a.md": "zebracorn\n", "/b.md": "plain words\n"})
        assert (await storage.delete(path=Path("/d"), authority=SYSTEM)).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/d"), authority=SYSTEM)).success is True
        assert len(await _rows(storage)) == 1 and await _valid(storage) == {"/b.md"}

    async def test_a_landed_rendering_is_signed_and_its_copies_too(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        """Guards: a rendering whose row names the text's hash and not the generation that made it."""
        await _indexed(storage)
        await _write_bytes(storage, {"/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
        assert await _rows(storage) == []
        seen: list[Any] = []

        async def look() -> None:
            async with storage._host.engine.connect() as conn:
                fresh = storage._host.tables.fresh
                seen.extend((await conn.execute(select(fresh.c.render_generation))).scalars())
            seen.append(await _valid(storage))
            assert await _grep(storage, "zebracorn") == ["/a.pdf"] and len(bodies) == 1
            assert await _grep(storage, "quaggaling") == [] and len(bodies) == 1

        with installed("refresh:before-publish", look):
            assert (await storage.refresh()).success is True
        assert seen[0] is not None and seen[1] == {"/a.pdf"}
        await _write(storage, {"/b.pdf": "text for now\n"})
        assert (await storage.copy(operations=[_pair("/a.pdf", "/c.pdf")], authority=SYSTEM)).success is True
        replaced = await storage.copy(operations=[_pair("/a.pdf", "/b.pdf")], replace=True, authority=SYSTEM)
        assert replaced.success is True
        assert await _valid(storage) == {"/b.pdf", "/c.pdf"} == await _admitted(storage, "zebracorn")

    async def test_a_body_with_no_trigram_has_no_row(self, storage: DatabaseStorage) -> None:
        """Guards: a row of no bits, or the row of the longer text a two-byte one replaced."""
        await _write(storage, {"/a.md": "", "/b.md": "ab", "/c.md": "a\r\n", "/d.md": "abc"})
        assert await _valid(storage) == {"/d.md"}
        await _write(storage, {"/d.md": "ab"})
        assert await _rows(storage) == []


class TestAnEntryWithNoTextHasNoRow:
    async def test_the_same_bytes_as_a_binary_remove_the_texts_row(self, storage: DatabaseStorage) -> None:
        """Guards: the hash and the absent generation both stand, so the old row would speak for a text now gone."""
        await _write(storage, {"/a.md": "zebracorn\n", "/b.md": "zebracorn\n"})
        await _write_bytes(storage, {"/a.md": b"zebracorn\n"})
        assert await _valid(storage) == {"/b.md"} and len(await _rows(storage)) == 1
        copied = await storage.copy(operations=[_pair("/a.md", "/b.md")], replace=True, authority=SYSTEM)
        assert copied.success is True and await _rows(storage) == []
        assert (await storage.copy(operations=[_pair("/a.md", "/c.md")], authority=SYSTEM)).success is True
        assert await _rows(storage) == []

    async def test_a_landing_that_stores_no_text_leaves_no_row(self, storage: DatabaseStorage) -> None:
        await _indexed(storage)
        await _write(storage, {"/a.pdf": "zebracorn\n"})
        (row,) = await _rows(storage)
        del row["path"]
        await _write_bytes(storage, {"/a.pdf": b"%PDF-1.4 broken"})
        async with storage._host.engine.begin() as conn:
            await conn.execute(storage._host.tables.fresh.insert().values(**row))
        assert (await storage.refresh()).success is True
        assert await _rows(storage) == []

    async def test_accept_body_leaves_a_valid_row_or_none(self, storage: DatabaseStorage, bodies: list[str]) -> None:
        """Guards: the row of the displaced text admitted for the accepted one."""
        await _indexed(storage)
        await _write(storage, {"/a.md": "plain words\n"})
        await plant_rewrite(storage, "/a.md", "zebracorn\n")
        assert (await storage.accept_body(path=Path("/a.md"), authority=SYSTEM)).success is True
        assert await _valid(storage) == {"/a.md"}
        assert await _grep(storage, "zebracorn") == ["/a.md"] and len(bodies) == 1
        assert await _grep(storage, "plain words") == [] and len(bodies) == 1
        await _write_bytes(storage, {"/b.pdf": pdf_bytes(["first"])})

        async def swap() -> None:
            assert await _valid(storage) == {"/a.md", "/b.pdf"}
            await plant_blob_rewrite(storage, "/b.pdf", pdf_bytes(["second"]))
            assert (await storage.accept_body(path=Path("/b.pdf"), authority=SYSTEM)).success is True
            assert await _valid(storage) == {"/a.md"} and len(await _rows(storage)) == 1

        with installed("refresh:before-publish", swap):
            assert (await storage.refresh()).success is True


class TestWhatAWriteSends:
    async def test_the_values_are_made_before_the_transaction_opens(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: SQLite's one writer held while a batch's signatures are made."""
        assert (await storage.first_touch()).success is True
        # The first write of all files the storage's own folders, a transaction before the call's.
        await _write(storage, {"/first.md": "the first\n"})
        steps: list[str] = []
        inner = fresh_module.fresh_values

        def made(texts: Any) -> Any:
            steps.append("made")
            return inner(texts)

        monkeypatch.setattr(fresh_module, "fresh_values", made)

        @event.listens_for(storage._host.engine.sync_engine, "begin")
        def begun(_conn: Any) -> None:
            steps.append("begun")

        await _write(storage, {"/a.md": "plain words\n"})
        assert steps[0] == "made" and steps.count("made") == 1 and "begun" in steps
        steps.clear()
        await _write(storage, {path: text + "again\n" for path, text in PLAIN.items()})
        assert steps[0] == "made" and steps.count("made") == 1 and "begun" in steps

    async def test_a_store_adds_one_statement_and_an_unchanged_write_none(self, storage: DatabaseStorage) -> None:
        """Guards: a second statement for an overwrite, or one for a write that stores nothing."""
        assert (await storage.first_touch()).success is True

        async def sent(files: Mapping[str, str | bytes]) -> list[str]:
            statements = recorded(storage)
            entries = [
                Entry(path=Path(path), data=body) if isinstance(body, bytes) else Entry(path=Path(path), content=body)
                for path, body in files.items()
            ]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            return [sql.split()[0] for sql in statements if "vfs_fresh" in sql]

        assert await sent({"/a.md": "plain words\n", "/b.md": "more words\n"}) == ["INSERT"]
        assert await sent({"/a.md": "plain words\n", "/b.md": "more words\n"}) == []
        assert await sent({"/a.md": "other words\n"}) == ["INSERT"]
        assert await sent({"/a.md": b"\x00\x01"}) == ["DELETE"]
        assert await sent({"/made.bin": b"\x00\x01"}) == []

    @pytest.mark.slow
    async def test_a_batch_writes_its_rows_in_bounded_executions(self, storage: DatabaseStorage) -> None:
        """Guards: a driver call that grows with the batch, and rows sent one statement each."""
        executions: list[tuple[int, int]] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def widen(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, executemany: bool) -> None:
            if sql.startswith("INSERT INTO") and "vfs_fresh" in sql.split("(")[0]:
                rows = parameters if executemany else [parameters]
                blobs = sum(len(value) for row in rows for value in row if isinstance(value, bytes))
                executions.append((len(rows), blobs))

        counts = []
        for root, files in (("/ten", 10_000), ("/twenty", 20_000)):
            executions.clear()
            await _write(storage, {f"{root}/{n % 100}/{n}.md": f"plain words number {n}\n" for n in range(files)})
            assert sum(rows for rows, _ in executions) == files
            assert max(rows for rows, _ in executions) <= fresh_module.FRESH_BATCH_ROWS
            counts.append(len(executions))
        assert counts[1] <= 2 * counts[0]
        executions.clear()
        # Forty bodies of 24,000 distinct trigrams each: 16 KiB of bits a row, past the byte budget together.
        wide = "".join(chr(0x4E00 + n) for n in range(20_000))
        await _write(storage, {f"/wide/{n}.md": f"{n}{wide}" for n in range(300)})
        assert len(executions) == 2
        assert all(blobs <= fresh_module.FRESH_BATCH_BYTES for _, blobs in executions)

    async def test_rows_reach_the_drivers_own_executemany(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a statement SQLAlchemy sends a row at a time, a round trip each on a server."""
        flags: list[tuple[bool, int]] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def flag(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, executemany: bool) -> None:
            if "vfs_fresh" in sql and sql.startswith("INSERT"):
                flags.append((executemany, len(parameters)))

        await _write(storage, PLAIN)
        assert flags == [(True, len(PLAIN))]


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


class TestGrepReadsOnlyWhatASignatureAdmits:
    async def test_a_word_no_pending_file_holds_reads_no_body(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        await _write(storage, PLAIN)
        assert await _grep(storage, "zebracorn") == [] and bodies == []

    async def test_one_file_of_two_hundred_and_the_formats_own_false_candidates(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        """The format is exact, so its false candidates on a fixed corpus are a number: 0 for a word, 36 for a trigram.

        One trigram is the least a pattern can ask, and files of one size and one vocabulary miss together: over many
        such patterns the mean on this corpus is 13.6 files of 200.
        """
        rng = random.Random(200)
        words = ["".join(rng.choices("aeiourstlnbdkm", k=rng.randrange(3, 9))) for _ in range(3_000)]
        corpus = {f"/a/{n:03}.md": " ".join(rng.choices(words, k=400)) + "\n" for n in range(200)}
        await _write(storage, corpus | {"/a/077.md": corpus["/a/077.md"] + "zebracorn xqz\n"})
        assert await _grep(storage, "zebracorn") == ["/a/077.md"] and len(bodies) == 1
        bodies.clear()
        assert await _grep(storage, "xqz") == ["/a/077.md"] and len(bodies) == 1 + 36

    @pytest.mark.parametrize("damage", ["missing", "hash", "generation", "tag", "empty"])
    async def test_a_row_that_does_not_speak_for_the_text_is_ignored(
        self, storage: DatabaseStorage, bodies: list[str], damage: str
    ) -> None:
        """Guards: a damaged or stale row that hides a match, or fails the call."""
        await _write(storage, {"/a.md": "zebracorn\n", "/b.md": "plain words\n"})
        fresh = storage._host.tables.fresh
        blank = bytes(64)
        stmt = {
            "missing": fresh.delete(),
            "hash": update(fresh).values(body_hash="0" * 64, bits=blank),
            "generation": update(fresh).values(render_generation="another", bits=blank),
            "tag": update(fresh).values(sig_tag=signature_tag() + 1, bits=blank),
            "empty": update(fresh).values(bits=b""),
        }[damage]
        async with storage._host.engine.begin() as conn:
            await conn.execute(stmt)
        assert await _grep(storage, "zebracorn") == ["/a.md"]
        assert len(bodies) == 2

    async def test_a_row_equals_no_entry_whose_hash_is_absent(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        await _write(storage, {"/a.md": "zebracorn\n"})
        entry = storage._host.tables.entry
        async with storage._host.engine.begin() as conn:
            await conn.execute(update(entry).values(content_hash=None))
        assert await _valid(storage) == set()
        assert await _grep(storage, "quaggaling") == [] and len(bodies) == 1

    async def test_the_scan_budget_counts_bodies_and_not_pending_files(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 3)
        await _write(storage, PLAIN | {"/z.md": "zebracorn\n"})
        found = await storage.grep(pattern="zebracorn", authority=SYSTEM)
        assert ([str(row.path) for row in found.rows], found.errors) == (["/z.md"], [])
        cut = await storage.grep(pattern="plain words", authority=SYSTEM)
        assert len(cut.rows) == 3 and len(cut.errors) == 1

    async def test_a_scan_with_no_tests_is_the_scan_without_rows(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        """An inverted match and a pattern with no trigram read every pending body and never name the table."""
        await _write(storage, PLAIN)
        statements = recorded(storage)
        inverted = await storage.grep(pattern="zebracorn", invert_match=True, authority=SYSTEM)
        assert len(inverted.rows) == len(bodies) == len(PLAIN)
        short = await storage.grep(pattern="pl", allow_scan=True, authority=SYSTEM)
        assert len(short.rows) == len(PLAIN) and len(bodies) == 2 * len(PLAIN)
        assert [sql for sql in statements if "vfs_fresh" in sql] == []

    async def test_a_refused_file_is_read_only_by_a_grep_that_can_match_it(
        self, storage: DatabaseStorage, bodies: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(indexing_module, "MAX_INDEXABLE_BYTES", 4_000)
        await _write(storage, PLAIN | {"/big.txt": "zebracorn words " * 1_000})
        assert (await storage.rebuild()).success is True
        assert await _grep(storage, "quaggaling") == [] and bodies == []
        assert await _grep(storage, "zebracorn") == ["/big.txt"] and len(bodies) == 1

    async def test_a_partial_caller_learns_nothing_from_the_join(
        self, storage: DatabaseStorage, bodies: list[str]
    ) -> None:
        """Guards: a file the caller may not read that is read, answered, or counted because its signature admits."""
        await _write(
            storage, {"/pub/a.md": "zebracorn here\n", "/hr/b.md": "zebracorn there\n", "/pub/c.md": "plain\n"}
        )
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success is True
        found = await storage.grep(pattern="zebracorn", authority=BOB)
        assert ([str(row.path) for row in found.rows], found.errors, len(bodies)) == (["/pub/a.md"], [], 1)
        hidden = await storage.grep(pattern="there", authority=BOB)
        assert (list(hidden.rows), hidden.errors, len(bodies)) == ([], [], 1)
        async with storage._host.engine.begin() as conn:
            await conn.execute(storage._host.tables.fresh.delete())
        plain = await storage.grep(pattern="zebracorn", authority=BOB)
        assert [str(row.path) for row in plain.rows] == ["/pub/a.md"] and plain.errors == []


class TestTheFilteredScanIsPaged:
    async def test_the_only_match_stands_past_pages_that_admit_nothing(
        self, storage: DatabaseStorage, bodies: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a page whose every row is rejected read as the end of the scan, and one statement for any corpus."""
        monkeypatch.setattr(scope_module, "SCAN_PAGE_ROWS", 7)
        await _write(storage, PLAIN | {f"/seven/{n}.md": "plain words\n" for n in range(7)})
        await _write(storage, {"/z.md": "zebracorn\n"})
        statements = recorded(storage)
        assert await _grep(storage, "zebracorn") == ["/z.md"] and len(bodies) == 1
        # A page holds eight, one past the declared seven, so a scan of exactly seven rows needs no second look.
        assert len(_pages(statements)) == 4
        statements.clear()
        assert await _grep(storage, "zebracorn", globs=("/seven/**",)) == []
        assert len(_pages(statements)) == 1

    async def test_the_wall_is_read_between_two_pages(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scan of a large pending set that no wall stops, or that stops without saying so."""
        monkeypatch.setattr(scope_module, "SCAN_PAGE_ROWS", 7)
        await _write(storage, PLAIN | {"/z.md": "zebracorn\n"})
        monkeypatch.setattr(storage, "_grep_wall_seconds", 1_000.0)
        late, clock = [0.0], deadline_module.monotonic
        monkeypatch.setattr(deadline_module, "monotonic", lambda: clock() + late[0])
        statements = recorded(storage)

        @event.listens_for(storage._host.engine.sync_engine, "after_cursor_execute")
        def pass_the_wall(_conn: Any, _cursor: Any, sql: str, *_rest: Any) -> None:
            if "page_end" in sql:
                late[0] = 1e6

        found = await storage.grep(pattern="zebracorn", authority=SYSTEM)
        assert len(_pages(statements)) == 1 and list(found.rows) == []
        assert [WALL_TIME_CAUSE in (error.message or "") for error in found.errors] == [True]

    async def test_a_limit_met_by_one_page_reads_no_other(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(scope_module, "SCAN_PAGE_ROWS", 7)
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 3)
        await _write(storage, PLAIN)
        statements = recorded(storage)
        found = await storage.grep(pattern="plain words", authority=SYSTEM)
        assert len(found.rows) == 3 and len(_pages(statements)) == 1


class TestTheTestInTheStatement:
    async def test_ten_patterns_take_no_more_of_the_statement_cache_than_one(self, storage: DatabaseStorage) -> None:
        """Guards: a compiled statement kept for each pattern, each pushing out one that is used again."""
        await _write(storage, PLAIN)
        await _grep(storage, "zebracorn")
        cache = storage._host.engine.sync_engine._compiled_cache
        assert cache is not None
        kept = len(cache)
        for n in range(10):
            await _grep(storage, f"quagga{n}ling")
        assert len(cache) == kept

    def test_each_engine_spells_the_test_its_own_way(self) -> None:
        """The hash is scaled by the bits the row itself holds, so rows of every width answer one statement."""
        test = SignatureTest(literal_column("bits"), ((5, 6), (7,)))
        bit = "get_bit(bits, (({}::bigint * octet_length(bits)) >> 29)::int) = 1"
        first, second, third = (bit.format(value) for value in (5, 6, 7))
        assert str(test.compile(dialect=postgresql.dialect())) == f"(({first} AND {second}) OR ({third}))"
        registered = f"vfs_signature_admits(bits, '{pack_tests(((5, 6), (7,)))}')"
        assert str(test.compile(dialect=sqlite.dialect())) == str(test) == registered

    async def test_the_widest_plan_runs(self, storage: DatabaseStorage, bodies: list[str]) -> None:
        """Sixty-four branches of sixteen trigrams is the most a plan asks: 3,072 bit tests in one statement."""
        arms = ["".join(random.Random(n).choices("bcdfghjklmnpqrstvwxz", k=30)) for n in range(64)]
        pattern = "|".join(arms)
        verifier = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
        tests = signature_tests(verifier.gram_plan())
        assert tests is not None and sum(map(len, tests)) == 64 * 16 * 3
        await _write(storage, PLAIN | {"/z.md": f"{arms[63]}\n"})
        assert await _grep(storage, pattern) == ["/z.md"] and len(bodies) == 1

    @pytest.mark.slow
    async def test_the_rows_change_no_answer(self, storage: DatabaseStorage) -> None:
        """Guards: any disagreement between the plan, the test and the matcher that would lose a line."""
        rng = random.Random(3_000)
        letters = "abcdefghij KLMNİıſ日本語é_.\r\n"  # noqa: RUF001
        words = ["".join(rng.choices(letters, k=rng.randrange(2, 9))) for _ in range(400)]
        await _write(
            storage, {f"/a/{n:04}.md": " ".join(rng.choices(words, k=rng.randrange(60))) for n in range(3_000)}
        )
        patterns = [_pattern(rng, words) for _ in range(300)]
        signed = [await _lines(storage, *asked) for asked in patterns]
        async with storage._host.engine.begin() as conn:
            await conn.execute(storage._host.tables.fresh.delete())
        assert [await _lines(storage, *asked) for asked in patterns] == signed
        assert 50 < sum(bool(lines) for lines in signed) < 300


# ---------------------------------------------------------------------------
# The reclaim
# ---------------------------------------------------------------------------


class TestReclaim:
    async def test_a_refresh_removes_the_rows_of_what_it_encoded(self, storage: DatabaseStorage) -> None:
        await _write(storage, {"/a.md": "zebracorn\n"})
        assert (await storage.rebuild()).success is True
        assert await _rows(storage) == []
        await _write(storage, {"/b.md": "zebracorn again\n", "/tmp/c.md": "zebracorn at work\n"})
        assert (await storage.refresh()).success is True
        assert await _pending(storage) == set() and await _rows(storage) == []
        assert await _grep(storage, "zebracorn") == ["/a.md", "/b.md", "/tmp/c.md"]

    async def test_a_file_rewritten_while_a_refresh_ran_keeps_its_new_row(self, storage: DatabaseStorage) -> None:
        """Guards: a delete by the ids the pass read, which takes the row of the text a rival has just written."""
        await _indexed(storage)
        await _write(storage, {"/a.md": "plain words\n", "/b.md": "plain words\n"})

        async def rewrite() -> None:
            await _write(storage, {"/b.md": "zebracorn\n"})

        with installed("refresh:before-publish", rewrite):
            assert (await storage.refresh()).success is True
        assert await _pending(storage) == {"/b.md"} == await _valid(storage)
        assert len(await _rows(storage)) == 1

    async def test_a_refresh_costs_nothing_for_the_files_no_index_takes(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(indexing_module, "MAX_INDEXABLE_BYTES", 60)
        await _indexed(storage)
        sent = []
        for grown in (2, 40):
            await _write(storage, {f"/refused{grown}/{n}.md": f"{n} is over the bound " * 9 for n in range(grown)})
            assert (await storage.refresh()).success is True
            await _write(storage, {f"/a{grown}.md": "plain words\n"})
            statements = recorded(storage)
            assert (await storage.refresh()).success is True
            sent.append(len(statements.verbs()))
        assert sent[0] == sent[1] and len(await _rows(storage)) == 42

    @pytest.mark.parametrize("published", [True, False], ids=["a-publish", "nothing-to-publish"])
    async def test_a_rebuild_walks_every_row(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch, published: bool
    ) -> None:
        """Guards: orphans that outlive every pass, a refused file's row lost, and a walk the no-op rebuild skips."""
        monkeypatch.setattr(indexing_module, "MAX_INDEXABLE_BYTES", 60)
        monkeypatch.setattr(fresh_module, "FRESH_WALK_ROWS", 3)
        refused = {f"/keep/{n}.md": f"{n} is over the bound " * 9 for n in range(4)}
        dropped = {f"/drop/{n}.md": f"{n} is over the bound " * 9 for n in range(4)}
        await _write(storage, refused | dropped | {"/gone.md": "gone " * 30, "/stale.md": "stale " * 30})
        assert (await storage.rebuild()).success is True
        assert len(await _rows(storage)) == 10
        assert (await storage.delete(path=Path("/drop"), authority=SYSTEM)).success is True
        entry, fresh = storage._host.tables.entry, storage._host.tables.fresh
        async with storage._host.engine.begin() as conn:
            await conn.execute(entry.delete().where(entry.c.path == "/gone.md"))
            stale = select(entry.c.entry_id).where(entry.c.path == "/stale.md").scalar_subquery()
            await conn.execute(update(fresh).where(fresh.c.entry_id == stale).values(body_hash="0" * 64))
        if published:
            await _write(storage, {"/new.md": "plain words\n"})
        statements = recorded(storage)
        assert (await storage.rebuild()).success is True
        assert any("INSERT INTO" in sql and "vfs_gram_epochs" in sql for sql in statements) is published
        assert await _valid(storage) == set(refused) and len(await _rows(storage)) == len(refused)

    async def test_the_walk_stops_when_its_lease_is_lost(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(indexing_module, "MAX_INDEXABLE_BYTES", 60)
        monkeypatch.setattr(fresh_module, "FRESH_WALK_ROWS", 1)
        await _write(storage, {f"/keep/{n}.md": f"{n} is over the bound " * 9 for n in range(4)})
        assert (await storage.rebuild()).success is True
        calls: list[str | None] = []
        inner = fresh_module.walk_fresh

        async def losing(session: Any, tables: Any, profile: Any, after: str | None) -> str | None:
            calls.append(after)
            for beat in _beats:
                beat.set()
            return await inner(session, tables, profile, after)

        _beats: list[Any] = []
        monkeypatch.setattr(maintenance_module, "walk_fresh", losing)
        held = maintenance_module._held_index_lease

        def holding(*args: Any) -> Any:
            return _Watched(held(*args), _beats)

        monkeypatch.setattr(maintenance_module, "_held_index_lease", holding)
        lost = await storage.rebuild()
        assert lost.success is False and maintenance_module.lease_lost(lost) and calls == [None]

    async def test_a_walk_that_fails_is_the_rebuilds_answer(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a rebuild that answers success over rows it did not judge; the index it published stands."""
        await _write(storage, {"/a.md": "zebracorn\n"})

        async def stale(*_args: Any) -> str | None:
            raise StaleSnapshot("the walk lost its race")

        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        monkeypatch.setattr(maintenance_module, "walk_fresh", stale)
        failed = await storage.rebuild()
        assert failed.success is False and failed.errors[0].kind is ErrorKind.conflict
        assert await _pending(storage) == set() and await _grep(storage, "zebracorn") == ["/a.md"]

    async def test_the_reclaim_deletes_rows_and_locks_no_table(self, storage: DatabaseStorage) -> None:
        """No reader waits on a row delete; a table lock would hold every one of them."""
        await _write(storage, PLAIN)
        statements = recorded(storage)
        assert (await storage.rebuild()).success is True
        await _write(storage, {"/b.md": "plain words\n"})
        assert (await storage.refresh()).success is True
        reclaiming = [sql for sql in statements if "vfs_fresh" in sql and not sql.startswith("INSERT")]
        assert {sql.split()[0] for sql in reclaiming} == {"SELECT", "DELETE"}
        assert all(re.search(r"WHERE .*entry_id IN", sql, re.S) for sql in reclaiming if sql.startswith("DELETE"))
        assert [sql for sql in statements if re.match(r"\s*(LOCK|TRUNCATE)\b", sql)] == []

    @pytest.mark.parametrize("env_var", ENGINE_LEGS)
    async def test_a_reader_returns_and_a_writers_row_is_passed_over_while_a_slice_is_open(self, env_var: str) -> None:
        """Guards: a walk that waits for a writer while it holds rows, and a grep that waits for the walk."""
        async with server_storage(env_var) as storage:
            await _write(storage, {"/a.md": "zebracorn\n", "/b.md": "plain words\n"})
            tables, profile = storage._host.tables, storage._host.profile
            async with storage._host.engine.begin() as conn:
                await conn.execute(update(tables.fresh).values(body_hash="0" * 64))
            async with storage._host.engine.connect() as writer, storage._host.session_factory() as session:
                rows = {row["path"]: row["entry_id"] for row in await _rows(storage)}
                mine = tables.fresh.c.entry_id == rows["/b.md"]
                await writer.execute(update(tables.fresh).where(mine).values(body_hash="1" * 64))
                assert await fresh_module.walk_fresh(session, tables, profile, None) == max(rows.values())
                # The slice's delete is uncommitted here, and so is the writer's update.
                assert await _grep(storage, "zebracorn") == ["/a.md"]
                await session.commit()
                await writer.commit()
            assert [row["path"] for row in await _rows(storage)] == ["/b.md"]


# ---------------------------------------------------------------------------
# The generic floor
# ---------------------------------------------------------------------------


async def test_the_generic_floor_writes_no_row_and_reads_none(
    tmp_path: Any, bodies: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = SQLiteStorage(path=tmp_path / "vfs.db")
    assert (await storage.first_touch()).success is True
    monkeypatch.setattr(storage._host, "_profile", GENERIC)
    assert (await storage.rebuild()).success is True
    statements = recorded(storage)
    await _write(storage, PLAIN | {"/z.md": "zebracorn\n"})
    await _write(storage, {"/z.md": "zebracorn once more\n"})
    assert await _grep(storage, "zebracorn") == ["/z.md"] and len(bodies) == len(PLAIN) + 1
    assert (await storage.rebuild()).success is True
    await _write(storage, {"/y.md": "zebracorn\n"})
    assert (await storage.refresh()).success is True
    assert await _grep(storage, "zebracorn") == ["/y.md", "/z.md"]
    assert [sql for sql in statements if "vfs_fresh" in sql] == []
    await storage.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Watched:
    """A held lease whose lost event a test may set."""

    def __init__(self, held: Any, events: list[Any]) -> None:
        self._held, self._events = held, events

    async def __aenter__(self) -> Any:
        lost = await self._held.__aenter__()
        self._events.append(lost)
        return lost

    async def __aexit__(self, *exc: Any) -> Any:
        return await self._held.__aexit__(*exc)


def _pair(src: str, dest: str) -> ResolvedPair:
    return ResolvedPair(Path(src), Path(dest))


def _pages(statements: list[str]) -> list[str]:
    """The filtered scan's own statements."""
    return [sql for sql in statements if "page_end" in sql]


async def _write(storage: DatabaseStorage, files: Mapping[str, str]) -> None:
    entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
    written = await storage.write(entries=entries, parents=True, authority=SYSTEM)
    assert written.success is True, written.errors


async def _indexed(storage: DatabaseStorage) -> None:
    """An index that holds a text, which a refresh needs to add to."""
    await _write(storage, {"/first.md": "the first\n"})
    assert (await storage.rebuild()).success is True


async def _write_bytes(storage: DatabaseStorage, files: Mapping[str, bytes]) -> None:
    entries = [Entry(path=Path(path), data=body) for path, body in files.items()]
    written = await storage.write(entries=entries, parents=True, authority=SYSTEM)
    assert written.success is True, written.errors


async def _grep(storage: DatabaseStorage, pattern: str, **options: Any) -> list[str]:
    found = await storage.grep(pattern=pattern, authority=SYSTEM, **options)
    assert found.success is True, found.errors
    return [str(row.path) for row in found.rows]


async def _rows(storage: DatabaseStorage) -> list[dict[str, Any]]:
    """Every fresh row, with the path of its entry beside it where the entry stands."""
    entry, fresh = storage._host.tables.entry, storage._host.tables.fresh
    stmt = select(fresh, entry.c.path).select_from(fresh.outerjoin(entry, entry.c.entry_id == fresh.c.entry_id))
    async with storage._host.engine.connect() as conn:
        found = [dict(row) for row in (await conn.execute(stmt)).mappings()]
    return found


async def _paths(storage: DatabaseStorage, stmt: Any) -> set[str]:
    async with storage._host.engine.connect() as conn:
        return set((await conn.execute(stmt)).scalars())


async def _valid(storage: DatabaseStorage) -> set[str]:
    """The path of every entry whose row speaks for the text it holds, deleted ones included."""
    entry, fresh = storage._host.tables.entry, storage._host.tables.fresh
    return await _paths(storage, select(entry.c.path).join(fresh, valid(fresh.c, entry.c)))


async def _admitted(storage: DatabaseStorage, literal: str) -> set[str]:
    """The path of every entry whose valid row admits *literal*."""
    entry, fresh = storage._host.tables.entry, storage._host.tables.fresh
    verifier = compile_verifier(literal, fixed_strings=True, word_regexp=False, case_mode="sensitive")
    tests = signature_tests(verifier.gram_plan())
    assert tests is not None
    admitting = SignatureTest(fresh.c.bits, tests)
    return await _paths(storage, select(entry.c.path).join(fresh, valid(fresh.c, entry.c)).where(admitting))


async def _pending(storage: DatabaseStorage) -> set[str]:
    entry = storage._host.tables.entry
    return await _paths(storage, select(entry.c.path).where(entry.c.kind == "file", ~entry.c.encoded))


def _pattern(rng: random.Random, words: list[str]) -> tuple[str, dict[str, Any]]:
    """A literal, a cut of one, an alternation, a class or a gap, in one case mode or another, with its options."""
    word = re.escape(re.sub(r"[\r\n]", "", rng.choice(words)) or "abc")
    other = re.escape(re.sub(r"[\r\n]", "", rng.choice(words)) or "abc")
    shape = rng.choice([word, f"{word} {other}", f"({word}|{other})", f"[{'ab'}]{word}", f"{word}.*{other}"])
    options = {
        "case_mode": rng.choice(["sensitive", "insensitive"]),
        "word_regexp": rng.random() < 0.2,
        "allow_scan": True,
    }
    return shape, options


async def _lines(storage: DatabaseStorage, pattern: str, options: dict[str, Any]) -> list[Any]:
    found: Rows[Any] = await storage.grep(pattern=pattern, authority=SYSTEM, **options)
    assert found.success is True, (pattern, found.errors)
    return [(str(row.path), [tuple(line) for line in row.lines or ()]) for row in found.rows]
