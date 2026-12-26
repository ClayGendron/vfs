"""The fresh row: which changes of a file write it, what makes it valid, what each reader does with it, who removes it.

Every case runs on SQLite and on each server leg. Costs are counted: bodies fetched, statements sent, pages read.
"""

from __future__ import annotations

import random
import re
import threading
import uuid
from collections import Counter
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import Text, cast, event, literal, literal_column, select, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.documents import pdf_bytes
from tests.support.integrity_contract import plant_blob_rewrite, plant_rewrite
from tests.support.lantern_files import lantern_body
from tests.support.oracles.words import pure_chunk_words
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs import deadline as deadline_module
from vfs.deadline import WALL_TIME_CAUSE
from vfs.grammar import GrammarPool, NoWorker
from vfs.models import Entry, chunking
from vfs.models.chunking import split_with_line_ranges
from vfs.models.fresh import FreshText, pack_tests, signature_tag, signature_tests, words_tag
from vfs.models.lexical import idf, term_weight, tokenize
from vfs.native import extension
from vfs.offload import MEASURE_OFFLOAD_ITEMS
from vfs.paths import Path
from vfs.pattern_matching import compile_verifier
from vfs.results import ErrorKind
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import fresh as fresh_module
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import indexing as indexing_module
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database import scope as scope_module
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database import topology as topology_module
from vfs.storage.backends.database.dialects import GENERIC, SQLITE, StaleSnapshot
from vfs.storage.backends.database.fresh import DERIVE_OFFLOAD_BYTES, SignatureTest, valid
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.protocol import ResolvedPair, ToolText
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping, Sequence

    from vfs.models import SearchHit
    from vfs.results import Rows

LEGS = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
# Counting, scoring, splitting and the wall happen after the rows are fetched, so these are asked of one engine.
on_one_engine = pytest.mark.parametrize("storage", LEGS[:1], indirect=True)

# Code of several chunks, which its grammar would cut at other lines than the plain splitter does.
CODE = "".join(f"def handler_{n}(request):\n    return dispatch(request, {n})\n\n\n" for n in range(200))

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


@pytest.fixture
def searched_bodies(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The entry ids of each fetch of bodies search made, in order; the previews of what answers are the last."""
    fetched: list[list[str]] = []
    inner = search_module.content_for_entries

    async def spied(session: Any, tables: Any, profile: Any, budget: int, ids: Sequence[str]) -> Any:
        fetched.append(list(ids))
        return await inner(session, tables, profile, budget, ids)

    monkeypatch.setattr(search_module, "content_for_entries", spied)
    return fetched


@pytest.fixture
def grammars(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The bodies each grammar pool was asked to parse. None is sent: some of the bodies here would end a worker."""
    asked: list[int] = []

    def refused(_pool: GrammarPool, requests: Sequence[object], **_bounds: object) -> list[NoWorker]:
        asked.append(len(requests))
        return [NoWorker("the test starts no worker")] * len(requests)

    monkeypatch.setattr(GrammarPool, "ask", refused)
    return asked


@pytest.fixture
def splits(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """The text and the thread of every split a search makes."""
    seen: list[tuple[str, int]] = []

    def spied(text: str) -> Any:
        seen.append((text, threading.get_ident()))
        return split_with_line_ranges(text)

    monkeypatch.setattr(search_module, "chunk_pieces", spied)
    return seen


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
        assert await _worded(storage) == {"/a.md": _counts("third words\nand a tail\n")}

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


class TestATextIsJudgedByItselfAndNotByItsHash:
    @pytest.mark.parametrize("altered", ["a", "b"])
    async def test_a_copy_beside_a_twin_altered_behind_the_store_keeps_its_own_row(
        self, storage: DatabaseStorage, altered: str
    ) -> None:
        """Guards: values shared by the recorded hash, which two bodies share when one is not the text it names."""
        await _write(storage, {"/d/a.md": "zebracorn words\n", "/d/b.md": "zebracorn words\n"})
        await plant_rewrite(storage, f"/d/{altered}.md", "quaggaling words\n")
        assert (await storage.copy(operations=[_pair("/d", "/e")], authority=SYSTEM)).success is True
        sound = {"a": "/e/b.md", "b": "/e/a.md"}[altered]
        assert await _grep(storage, "zebracorn", globs=("/e/**",)) == [sound]
        rows = await _worded(storage)
        assert rows[sound] == _counts("zebracorn words\n")
        assert rows[f"/e/{altered}.md"] == _counts("quaggaling words\n")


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

        def made(texts: Any, *, words: bool) -> Any:
            steps.append("made")
            return inner(texts, words=words)

        monkeypatch.setattr(fresh_module, "fresh_values", made)

        @event.listens_for(storage._host.engine.sync_engine, "begin")
        def begun(_conn: Any) -> None:
            steps.append("begun")

        await _write(storage, {"/a.md": "plain words\n"})
        assert steps[0] == "made" and steps.count("made") == 1 and "begun" in steps
        steps.clear()
        await _write(storage, {path: text + "again\n" for path, text in PLAIN.items()})
        assert steps[0] == "made" and steps.count("made") == 1 and "begun" in steps

    async def test_a_rendering_an_accepted_body_and_a_tools_entry_are_derived_before_anything_is_written(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a site that hands its transaction no values, so they are made while it holds its locks."""
        await _indexed(storage)
        await _write(storage, {"/a.md": "plain words\n"})
        await _write_bytes(storage, {"/b.pdf": pdf_bytes(["zebracorn in a pdf"])})
        await plant_rewrite(storage, "/a.md", "quaggaling\n")
        writing: set[Any] = set()
        engine = storage._host.engine.sync_engine
        for ended in ("commit", "rollback"):
            event.listen(engine, ended, lambda conn: writing.discard(conn.connection.dbapi_connection))

        @event.listens_for(engine, "before_cursor_execute")
        def written(conn: Any, _cursor: Any, sql: str, _parameters: Any, _context: Any, _many: bool) -> None:
            if re.match(r"\s*(INSERT|UPDATE|DELETE)\b", sql):
                writing.add(conn.connection.dbapi_connection)

        during: list[int] = []
        inner = fresh_module.fresh_values

        def made(texts: Any, *, words: bool) -> Any:
            during.append(len(writing))
            return inner(texts, words=words)

        monkeypatch.setattr(fresh_module, "fresh_values", made)
        assert (await storage.accept_body(path=Path("/a.md"), authority=SYSTEM)).success is True
        assert during == [0]
        storage.keep_tools()
        assert (await storage.write_tools([ToolText("/bin/t", "t: a tool\n")])).success is True
        assert during == [0, 0]
        assert (await storage.refresh()).success is True
        assert during == [0, 0, 0]

    @on_one_engine
    async def test_the_values_of_a_large_text_are_made_off_the_event_loop(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: every other call of the process stopped while one call's texts are read."""
        threads: list[int] = []
        inner = fresh_module.fresh_values

        def made(texts: Any, *, words: bool) -> Any:
            threads.append(threading.get_ident())
            return inner(texts, words=words)

        monkeypatch.setattr(fresh_module, "fresh_values", made)
        await _write(storage, {"/a.md": "plain " + "words " * (DERIVE_OFFLOAD_BYTES // 6)})
        edit = [EditOperation(old="plain", new="other")]
        assert (await storage.edit(edits=edit, path=Path("/a.md"), authority=SYSTEM)).success is True
        assert (await storage.copy(operations=[_pair("/a.md", "/b.md")], authority=SYSTEM)).success is True
        assert len(threads) == 3 and threading.get_ident() not in threads

    @pytest.mark.parametrize(
        ("texts", "hops"),
        [
            (["x" * (DERIVE_OFFLOAD_BYTES - 1)], 0),
            (["x" * DERIVE_OFFLOAD_BYTES], 1),
            (["x" * (DERIVE_OFFLOAD_BYTES // 2 - 1), "y" * (DERIVE_OFFLOAD_BYTES // 2)], 0),
            (["x" * (DERIVE_OFFLOAD_BYTES // 2)] * 2, 1),
            ([f"{n:03}" for n in range(MEASURE_OFFLOAD_ITEMS - 1)], 0),
            ([f"{n:03}" for n in range(MEASURE_OFFLOAD_ITEMS)], 1),
        ],
        ids=["under", "at", "two-under", "two-at", "few", "many"],
    )
    async def test_a_small_calls_values_take_no_hop_and_a_large_ones_take_one(
        self, monkeypatch: pytest.MonkeyPatch, texts: list[str], hops: int
    ) -> None:
        """Guards: a thread hop on every ordinary write, whose turn would then wait on a thread."""
        taken: list[int] = []
        inner = fresh_module.call_offloaded

        async def hopped(executor: Any, work: Any) -> Any:
            taken.append(1)
            return await inner(executor, work)

        monkeypatch.setattr(fresh_module, "call_offloaded", hopped)
        made = await fresh_module.derive(SQLITE, [FreshText("a" * 64, None, text) for text in texts])
        assert len(taken) == hops and set(made) == set(texts)

    async def test_the_rows_of_an_upsert_go_in_the_order_of_their_entries(self, storage: DatabaseStorage) -> None:
        """Guards: two batches that take the same rows' locks in two orders, and wait for each other."""
        for n in reversed(range(6)):
            await _write(storage, {f"/{n}.md": f"plain words number {n}\n"})
        order = [row["entry_id"] for row in sorted(await _rows(storage), key=lambda row: row["path"])]
        assert order != sorted(order)
        sent: list[Any] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def keys(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, executemany: bool) -> None:
            if "vfs_fresh" in sql and sql.startswith("INSERT"):
                assert executemany
                sent.extend(row[0] if isinstance(row[0], uuid.UUID) else bytes(row[0]) for row in parameters)

        await _write(storage, {f"/{n}.md": f"other words number {n}\n" for n in range(6)})
        assert len(sent) == 6 and sent == sorted(sent)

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


class TestWhichWritesCountWords:
    async def test_every_change_of_text_counts_the_text_it_leaves(self, storage: DatabaseStorage) -> None:
        """Guards: words of the text before the change, or words that a name changes."""
        await _write(storage, {"/d/a.py": CODE, "/x.md": "other words\n"})
        code = _counts(CODE)
        assert await _worded(storage) == {"/d/a.py": code, "/x.md": _counts("other words\n")}
        assert (await storage.copy(operations=[_pair("/d", "/e")], authority=SYSTEM)).success is True
        replacing = await storage.copy(operations=[_pair("/d/a.py", "/x.md")], replace=True, authority=SYSTEM)
        assert replacing.success is True
        assert await _worded(storage) == {"/d/a.py": code, "/e/a.py": code, "/x.md": code}
        edited = await storage.edit(
            edits=[EditOperation(old="handler_7(", new="zebracorn(")], path=Path("/e/a.py"), authority=SYSTEM
        )
        assert edited.success is True
        assert (await _worded(storage))["/e/a.py"] == _counts(CODE.replace("handler_7(", "zebracorn("))

    @on_one_engine
    async def test_no_write_runs_a_grammar(self, storage: DatabaseStorage, grammars: list[int]) -> None:
        """Guards: a grammar's time, memory or abort reached by one caller's write, a copy or an edit."""
        code = CODE[:4_000]
        names = [f"/d/a.{ext}" for ext in (*chunking.EXTENSION_TO_GRAMMAR, "ipynb", "txt")]
        await _write(storage, dict.fromkeys(names, code) | {"/d/none": code})
        assert (await storage.copy(operations=[_pair("/d", "/e")], authority=SYSTEM)).success is True
        edit = [EditOperation(old="handler_7(", new="zebracorn(")]
        assert (await storage.edit(edits=edit, path=Path("/d/a.py"), authority=SYSTEM)).success is True
        assert grammars == []
        assert len(await _worded(storage)) == 2 * len(names) + 2

    @on_one_engine
    @pytest.mark.parametrize(
        ("name", "body", "worded"),
        [
            ("/a.yaml", "- " * 1_100, True),
            ("/a.lua", "It is plain prose, which isn't code; nobody's grammar expects it.\n" * 3_900, True),
            # One run with no space or line end: it is cut at a fixed length, so it is counted from its body.
            ("/a.cs", "a<" * 16_384, False),
            ("/a.html", "<div>" * 50_000, False),
        ],
        ids=["yaml", "lua", "cs", "html"],
    )
    async def test_a_body_that_breaks_its_grammar_is_written_and_found(
        self,
        storage: DatabaseStorage,
        grammars: list[int],
        searched_bodies: list[list[str]],
        name: str,
        body: str,
        worded: bool,
    ) -> None:
        """Guards: a small write that aborts the process, or runs for seconds, in the grammar its name picks."""
        text = f"{body}\nzebracorn\n"
        await _write(storage, {name: text})
        assert grammars == [] and await _worded(storage) == ({name: _counts(text)} if worded else {})
        assert await _searched(storage, "zebracorn") == [name]
        assert [len(ids) for ids in searched_bodies] == ([1] if worded else [1, 1])

    @pytest.mark.parametrize(
        ("files", "worded"),
        [
            ({f"/n{n}.md": "plain words\n" for n in range(100)}, True),
            ({f"/n{n}.md": "plain words\n" for n in range(101)}, False),
            ({"/big.txt": "é " * 87_381, "/small.md": "plain words\n"}, True),
            ({"/big.txt": "é " * 87_381 + "\n", "/small.md": "plain words\n"}, True),
            ({"/big.txt": "é " * 87_381 + "\nx", "/small.md": "plain words\n"}, False),
            ({f"/n{n}.txt": "plain word\n" * 11_915 + "\n" * 7 for n in range(8)}, True),
            ({**{f"/n{n}.txt": "plain word\n" * 11_915 + "\n" * 7 for n in range(8)}, "/small.md": "abc"}, False),
        ],
        ids=["100", "101", "under-256k", "at-256k", "over-256k", "at-1m", "over-1m"],
    )
    async def test_a_call_past_a_limit_counts_no_words_for_any_file(
        self, storage: DatabaseStorage, files: dict[str, str], worded: bool
    ) -> None:
        await _write(storage, files)
        assert await _valid(storage) == set(files)
        assert set(await _worded(storage)) == (set(files) if worded else set())

    @on_one_engine
    async def test_a_copy_counts_the_files_of_one_operation(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a folder's limit judged a page of bodies at a time, or a call's over all its operations."""
        for folder, files in (("/a", 60), ("/b", 60), ("/c", 101)):
            await _write(storage, {f"{folder}/{n}.md": "plain words\n" for n in range(files)})
        two = await storage.copy(operations=[_pair("/a", "/a2"), _pair("/b", "/b2")], authority=SYSTEM)
        assert two.success is True
        assert (await storage.copy(operations=[_pair("/c", "/c2")], authority=SYSTEM)).success is True
        worded = Counter(path.split("/")[1] for path in await _worded(storage))
        assert worded == {"a": 60, "b": 60, "a2": 60, "b2": 60}
        monkeypatch.setattr(topology_module, "BLOB_PAGE_BYTES", 100)
        assert (await storage.copy(operations=[_pair("/a", "/a3")], authority=SYSTEM)).success is True
        assert not any(path.startswith("/a3") for path in await _worded(storage))
        assert {path for path in await _valid(storage) if path.startswith("/a3")} == {f"/a3/{n}.md" for n in range(60)}

    @on_one_engine
    async def test_an_edit_counts_its_calls_files(self, storage: DatabaseStorage) -> None:
        files = {f"/a/{n}.md": f"plain words number {n}\n" for n in range(101)}
        await _write(storage, files)
        edit = [EditOperation(old="plain", new="other")]
        assert await _worded(storage) == {}
        assert (await storage.edit(edits=edit, paths=[Path(path) for path in files], authority=SYSTEM)).success
        assert await _worded(storage) == {}
        edit = [EditOperation(old="other", new="third")]
        assert (await storage.edit(edits=edit, paths=[Path("/a/1.md")], authority=SYSTEM)).success is True
        assert set(await _worded(storage)) == {"/a/1.md"}

    async def test_a_landed_rendering_has_no_words(self, storage: DatabaseStorage) -> None:
        await _indexed(storage)
        await _write_bytes(storage, {"/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
        seen: list[Any] = []

        async def look() -> None:
            seen.extend([await _valid(storage), await _worded(storage), await _searched(storage, "zebracorn")])

        with installed("refresh:before-publish", look):
            assert (await storage.refresh()).success is True
        assert seen == [{"/a.pdf"}, {}, ["/a.pdf"]]

    async def test_a_body_that_is_not_utf8_has_a_signature_and_no_words(self, tmp_path: Any) -> None:
        """Only SQLite can hold such a text: a copy reads it as it stands."""
        storage = SQLiteStorage(path=tmp_path / "vfs.db")
        await _write(storage, {"/a.md": "plain\n"})
        content = storage._host.tables.content
        torn = update(content).values(content=cast(literal(b"zebracorn \xff\xfe\n"), Text))
        async with storage._host.engine.begin() as conn:
            await conn.execute(torn)
        assert (await storage.copy(operations=[_pair("/a.md", "/b.md")], authority=SYSTEM)).success is True
        assert await _admitted(storage, "zebracorn") == {"/b.md"}
        assert set(await _worded(storage)) == {"/a.md"}
        await storage.close()

    async def test_the_words_count_toward_the_bytes_of_an_execution(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a byte budget that meters the signatures alone, a third of what a row then carries."""
        executions: list[int] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def count(_conn: Any, _cursor: Any, sql: str, parameters: Any, _context: Any, executemany: bool) -> None:
            if "vfs_fresh" in sql and sql.startswith("INSERT"):
                executions.append(len(parameters) if executemany else 1)

        files = {f"/{n}.md": f"plain words number {n}\n" for n in range(4)}
        await _write(storage, files)
        (blobs,) = {len(row["bits"]) + len(row["chunk_lengths"]) + len(row["words"]) for row in await _rows(storage)}
        monkeypatch.setattr(fresh_module, "FRESH_BATCH_BYTES", 2 * blobs)
        executions.clear()
        await _write(storage, {path: text.replace("plain", "other") for path, text in files.items()})
        assert executions == [2, 2]


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


class TestGrepReadsOnlyWhatASignatureAdmits:
    @pytest.mark.parametrize("storage", LEGS[1:2], indirect=True)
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
        assert await _grep(storage, "quaggaboson") == [] and bodies == []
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
        assert len([error for error in found.errors if WALL_TIME_CAUSE in (error.message or "")]) == 1

    async def test_a_limit_met_by_one_page_reads_no_other(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(scope_module, "SCAN_PAGE_ROWS", 7)
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 3)
        await _write(storage, PLAIN)
        statements = recorded(storage)
        found = await storage.grep(pattern="plain words", authority=SYSTEM)
        assert len(found.rows) == 3 and len(_pages(statements)) == 1

    async def test_a_page_sorts_nothing_but_its_own_run(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a second sort of the rows a page admits, which an engine blind to the page's order pays for."""
        monkeypatch.setattr(scope_module, "SCAN_PAGE_ROWS", 7)
        await _write(storage, PLAIN)
        statements = recorded(storage)
        assert await _grep(storage, "plain words") == sorted(PLAIN)
        assert [sql.count("ORDER BY") for sql in _pages(statements)] == [1, 1, 1]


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


class TestSearchCountsAPendingFileFromItsWords:
    async def test_no_pending_body_is_read_before_the_previews(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]]
    ) -> None:
        """Guards: a body read for a file whose words are held, and a second read of the fresh rows a batch."""
        await _write(storage, PLAIN | {"/z.md": "zebracorn\n"})
        statements = recorded(storage)
        assert await _searched(storage, "zebracorn") == ["/z.md"]
        assert [len(ids) for ids in searched_bodies] == [1]
        assert len([sql for sql in statements if "vfs_fresh" in sql]) == 1
        searched_bodies.clear()
        assert await _searched(storage, "quaggaling") == [] and searched_bodies == []

    @on_one_engine
    async def test_a_long_file_ranks_by_the_chunk_that_holds_the_phrase(self, storage: DatabaseStorage) -> None:
        """Guards: a file scored as one document, marked down for its length until a pass splits it.

        The mutant is a deleted fresh row: the short file then ranks first.
        """
        indexed = {f"/i/{n}.md": "\n".join(_filler(n * 10 + part) for part in range(8)) for n in range(30)}
        await _indexed(storage, indexed)
        phrase = f"{_filler(100)}\n\n## The part\n\nThe zebracorn quaggaling handshake is described here.\n\n"
        long = "".join(f"## Part {n}\n\n{_filler(n)}\n\n" for n in range(60)) + phrase
        short = {"/short.md": f"A zebracorn. {_filler(200)}\n", "/other.md": f"{_filler(300)}\n"}
        await _write(storage, {"/long.md": long, **short})
        pending = await _searched(storage, "zebracorn quaggaling handshake")
        assert pending[:2] == ["/long.md", "/short.md"]
        async with storage._host.engine.connect() as conn:
            kept = (await conn.execute(storage._host.tables.fresh.select())).mappings().all()
        async with storage._host.engine.begin() as conn:
            await conn.execute(storage._host.tables.fresh.delete())
        assert (await _searched(storage, "zebracorn quaggaling"))[:2] == ["/short.md", "/long.md"]
        async with storage._host.engine.begin() as conn:
            await conn.execute(storage._host.tables.fresh.insert(), [dict(row) for row in kept])
        assert (await _searched(storage, "zebracorn quaggaling"))[:2] == ["/long.md", "/short.md"]
        assert (await storage.refresh()).success is True
        assert await _pending(storage) == set()
        assert await _searched(storage, "zebracorn quaggaling handshake") == pending

    @pytest.mark.parametrize(
        "absent", ["no-row", "hash", "generation", "signature-tag", "no-bits", "words-tag", "no-words", "torn"]
    )
    async def test_a_file_whose_words_do_not_speak_for_it_is_counted_from_its_body(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]], absent: str
    ) -> None:
        """Guards: words of another text or another splitter scored, or a damaged row failing it."""
        await _write(storage, {"/a.txt": "zebracorn words\n", "/b.txt": "plain words\n"})
        fresh = storage._host.tables.fresh
        ((lengths, words),) = extension().chunk_words([["quaggaling"]])
        wrong = {"chunk_lengths": lengths, "words": words}
        stmt = {
            "no-row": fresh.delete(),
            "hash": update(fresh).values(body_hash="0" * 64, **wrong),
            "generation": update(fresh).values(render_generation="another", **wrong),
            "signature-tag": update(fresh).values(sig_tag=signature_tag() + 1, **wrong),
            "no-bits": update(fresh).values(bits=b"", **wrong),
            "words-tag": update(fresh).values(words_tag=words_tag() + 1, **wrong),
            "no-words": update(fresh).values(words_tag=None, chunk_lengths=None, words=None),
            "torn": update(fresh).values(words=words[:-1]),
        }[absent]
        async with storage._host.engine.begin() as conn:
            await conn.execute(stmt)
        assert await _searched(storage, "quaggaling") == []
        assert await _searched(storage, "zebracorn") == ["/a.txt"]
        assert [len(ids) for ids in searched_bodies] == [2, 2, 1]

    async def test_a_move_to_another_extension_keeps_the_words(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]]
    ) -> None:
        """Guards: words read as absent for a name they do not depend on, a body read for each file moved."""
        await _write(storage, {"/a.txt": "zebracorn words\n"})
        held = (await _worded(storage))["/a.txt"]
        assert (await storage.move(operations=[_pair("/a.txt", "/a.py")], authority=SYSTEM)).success is True
        assert await _worded(storage) == {"/a.py": held}
        assert await _searched(storage, "quaggaling") == [] and searched_bodies == []
        assert await _searched(storage, "zebracorn") == ["/a.py"] and [len(ids) for ids in searched_bodies] == [1]

    @on_one_engine
    async def test_files_past_a_limit_are_counted_from_their_bodies(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]]
    ) -> None:
        calls = {
            "/one.txt": {"/one.txt": "zebracorn " + "x " * 131_072},
            "/many/7.md": {f"/many/{n}.md": f"{'zebracorn' if n == 7 else 'plain'} words {n}\n" for n in range(101)},
            "/heavy/3.txt": {
                f"/heavy/{n}.txt": f"{'zebracorn ' if n == 3 else ''}{'word ' * 45_000}\n" for n in range(5)
            },
        }
        for files in calls.values():
            await _write(storage, files)
        assert await _worded(storage) == {}
        assert set(await _searched(storage, "zebracorn")) == set(calls)
        assert [len(ids) for ids in searched_bodies] == [1 + 101 + 5, 3]

    @on_one_engine
    async def test_a_word_a_fixed_cut_would_split_is_found_from_the_body(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]]
    ) -> None:
        """Guards: a pending file lost to `search` because its only match straddles a cut of a line with no space."""
        # No space and no line end: the splitter cuts at 2,048 characters, which falls inside the one "zebracorn".
        minified = ("ab," * 700)[:2_043] + ",zebracorn," + "cd," * 1_000
        await _write(storage, {"/min.json": minified, "/plain.md": "plain words\n"})
        assert set(await _worded(storage)) == {"/plain.md"}
        assert await _searched(storage, "zebracorn") == ["/min.json"]
        assert [len(ids) for ids in searched_bodies] == [1, 1]

    @on_one_engine
    async def test_files_with_words_and_files_without_are_scored_once_each_on_one_scale(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: two documents under one id, whose scores the scorer would add; a file scored by its last chunk.

        Each file's score is worked out here from its own chunks, or its body whole, and nothing else.
        """
        texts = {
            "/a.md": "".join(f"## Part {n}\n\n{_filler(n)} zebracorn{' zebracorn' * (n % 3)}\n\n" for n in range(40)),
            "/b.md": f"quaggaling zebracorn {_filler(1)}\n",
            "/c.md": "".join(f"## Part {n}\n\n{_filler(n + 50)} quaggaling\n\n" for n in range(40)),
            "/d.md": f"zebracorn {_filler(2)}\n",
            "/e.md": "nothing of either\n",
        }
        bare = {"/b.md", "/c.md"}
        await _write(storage, texts)
        entry, fresh = storage._host.tables.entry, storage._host.tables.fresh
        async with storage._host.engine.begin() as conn:
            named = select(entry.c.entry_id).where(entry.c.path.in_(bare))
            await conn.execute(fresh.delete().where(fresh.c.entry_id.in_(named)))
        hits: dict[str, float] = {}
        inner = search_module._overlay

        async def seen(*args: Any) -> Any:
            found, completed = await inner(*args)
            paths = {row["entry_id"]: row["path"] for row in args[5]}
            hits.update({paths[entry_id]: hit.score for entry_id, hit in found.items()})
            return found, completed

        monkeypatch.setattr(search_module, "_overlay", seen)
        terms = ["zebracorn", "quaggaling"]
        assert set(await _searched(storage, " ".join(terms))) == set(texts) - {"/e.md"}
        documents = {path: [text] if path in bare else _chunks(text) for path, text in texts.items()}
        assert len(documents["/a.md"]) > 3
        counted = {path: [Counter(tokenize(text)) for text in held] for path, held in documents.items()}
        every = [count for held in counted.values() for count in held]
        mean = sum(sum(count.values()) for count in every) / len(every)
        rarity = {term: idf(sum(term in count for count in every), len(every)) for term in terms}

        def scored(count: Counter[str]) -> float:
            length = sum(count.values())
            return sum(term_weight(count[term], length, mean, rarity[term]) for term in terms if term in count)

        best = {path: max(map(scored, held)) for path, held in counted.items() if path != "/e.md"}
        assert hits == pytest.approx(best)

    @on_one_engine
    async def test_more_matching_chunks_than_the_scan_budget_leave_no_file_out(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the scorer asked for the budget's count of documents, which one long file's chunks can fill."""
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 3)
        long = "".join(f"## Part {n}\n\nzebracorn zebracorn zebracorn {_filler(n)}\n\n" for n in range(60))
        await _write(
            storage, {"/a.md": long, "/b.md": f"zebracorn {_filler(1)}\n", "/c.md": f"zebracorn {_filler(2)}\n"}
        )
        assert len(_chunks(long)) > 3
        found = await storage.search(query="zebracorn", authority=SYSTEM)
        assert {str(row.path) for row in found.rows} == {"/a.md", "/b.md", "/c.md"}

    @on_one_engine
    async def test_a_term_the_index_never_saw_takes_its_rarity_from_the_pending_chunks(
        self, storage: DatabaseStorage
    ) -> None:
        await _indexed(storage, {f"/i/{n}.md": f"words {_filler(n)}\n" for n in range(5)})
        await _write(storage, {"/a.md": f"zebracorn words {_filler(8)}\n", "/b.md": f"words {_filler(9)}\n"})
        ranked = await _searched(storage, "zebracorn words")
        assert ranked[0] == "/a.md" and len(ranked) == 7

    @on_one_engine
    async def test_the_documents_are_scored_off_the_event_loop(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: every other call stopped while the chunks of every pending file are ranked."""
        threads: list[int] = []
        inner = search_module.score_blocks

        def scored(*args: Any) -> Any:
            threads.append(threading.get_ident())
            return inner(*args)

        monkeypatch.setattr(search_module, "score_blocks", scored)
        await _write(storage, {"/a.md": "zebracorn words\n"})
        assert await _searched(storage, "zebracorn") == ["/a.md"]
        assert len(threads) == 1 and threads[0] != threading.get_ident()

    @on_one_engine
    async def test_a_pending_file_answers_with_the_chunks_that_ranked(self, storage: DatabaseStorage) -> None:
        """Guards: a pending file shown as one region of its whole body, or a region beside the lines it names."""
        text = "".join(f"## Part {n}\n\n{_filler(n)}{' zebracorn' if n % 20 == 7 else ''}\n\n" for n in range(60))
        await _write(storage, {"/a.md": text})
        lines, cut = text.splitlines(keepends=True), split_with_line_ranges(text)
        matching = {(piece, start, end) for piece, start, end in cut if "zebracorn" in piece}
        assert 1 < len(matching) < len(cut)
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert {(region.content, region.start, region.end) for region in row.regions} == matching
        assert row.region_count == len(row.regions) == len(matching)
        for region in row.regions:
            held = "".join(lines[region.start - 1 : region.end])
            assert region.content is not None and region.content.strip() in held
            assert region.preview is not None and "**zebracorn**" in region.preview

    @on_one_engine
    async def test_a_pending_file_without_words_answers_as_one_whole_document(self, storage: DatabaseStorage) -> None:
        text = "".join(f"## Part {n}\n\n{_filler(n)}\n\n" for n in range(40)) + "the zebracorn line\n"
        await _write(storage, {"/a.md": text})
        await _forget_words(storage)
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert _whole(row, text)
        assert "the **zebracorn** line" in (row.regions[0].preview or "")

    @on_one_engine
    async def test_a_body_altered_behind_the_store_answers_whole(self, storage: DatabaseStorage) -> None:
        """Guards: a region at lines of a text its score was not earned on."""
        text = "".join(f"zebracorn part {n} {_filler(n)}\n\n" for n in range(40))
        await _write(storage, {"/a.md": text})
        await plant_rewrite(storage, "/a.md", text.replace("zebracorn", "quaggaling"))
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert _whole(row, text)

    @on_one_engine
    async def test_a_chunk_the_body_does_not_have_answers_whole(self, storage: DatabaseStorage) -> None:
        """Guards: a call that fails, or a file with no region, where stored words count more chunks than the text."""
        await _write(storage, {"/a.md": "zebracorn words\n"})
        ((lengths, words),) = extension().chunk_words([["plain", "plain", "zebracorn"]])
        async with storage._host.engine.begin() as conn:
            await conn.execute(update(storage._host.tables.fresh).values(chunk_lengths=lengths, words=words))
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert _whole(row, "zebracorn words\n")

    @pytest.mark.parametrize("worded", [True, False], ids=["words", "no-words"])
    async def test_a_body_that_is_not_utf8_answers_whole(self, tmp_path: Any, worded: bool) -> None:
        """Guards: one damaged body that ends every search which reaches it. Only SQLite can hold such a text."""
        storage = SQLiteStorage(path=tmp_path / "vfs.db")
        await _write(storage, {"/a.md": "zebracorn words\n"})
        if not worded:
            await _forget_words(storage)
        content = storage._host.tables.content
        async with storage._host.engine.begin() as conn:
            await conn.execute(update(content).values(content=cast(literal(b"zebracorn \xff\xfe\n"), Text)))
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert _whole(row, "one line\n")
        assert row.regions[0].preview == "**zebracorn** \ufffd\ufffd"
        await storage.close()

    async def test_a_body_that_is_not_utf8_answers_whole_when_its_chunk_is_gone(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = SQLiteStorage(path=tmp_path / "vfs.db")
        await _indexed(storage, {"/a.md": "zebracorn words\n"})
        tables = storage._host.tables
        async with storage._host.engine.begin() as conn:
            await conn.execute(tables.chunks.delete())
            await conn.execute(update(tables.content).values(content=cast(literal(b"zebracorn \xff\n"), Text)))
        [row] = (await storage.search(query="zebracorn", authority=SYSTEM)).rows
        assert _whole(row, "one line\n") and row.regions[0].preview == "**zebracorn** \ufffd"
        await storage.close()

    async def test_a_copied_file_of_extracted_text_answers_whole(self, storage: DatabaseStorage) -> None:
        """Guards: the hash of a file's bytes taken for the hash of the text extracted from them."""
        await _indexed(storage)
        await _write_bytes(storage, {"/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
        assert (await storage.refresh()).success is True
        assert (await storage.copy(operations=[_pair("/a.pdf", "/b.pdf")], authority=SYSTEM)).success is True
        assert await _pending(storage) == {"/b.pdf"} and "/b.pdf" in await _worded(storage)
        found = {str(row.path): row for row in (await storage.search(query="zebracorn", authority=SYSTEM)).rows}
        [region] = found["/b.pdf"].regions
        assert (region.start, region.content, found["/b.pdf"].region_count) == (1, None, 1)
        assert found["/a.pdf"].regions[0].content is not None

    @on_one_engine
    async def test_the_pending_split_leaves_the_event_loop(
        self, storage: DatabaseStorage, splits: list[tuple[str, int]]
    ) -> None:
        """Guards: every other call stopped while the bodies of an answer are hashed and split."""
        await _write(storage, {"/a.md": "zebracorn words\n"})
        splits.clear()
        assert await _searched(storage, "zebracorn") == ["/a.md"]
        [(text, thread)] = splits
        assert text == "zebracorn words\n" and thread != threading.get_ident()

    @on_one_engine
    async def test_only_the_files_that_answer_are_split(
        self, storage: DatabaseStorage, splits: list[tuple[str, int]]
    ) -> None:
        """Guards: a split paid for every pending file that matches, or a second one for a file already split."""
        await _write(storage, {f"/{n}.md": f"{'zebracorn ' * (n + 1)}{_filler(n)}\n" for n in range(8)})
        await _write(storage, {"/plain.md": "plain words\n"})
        splits.clear()
        found = await storage.search(query="zebracorn", limit=2, authority=SYSTEM)
        assert len(found.rows) == 2 and len(splits) == 2

    @on_one_engine
    async def test_a_spent_deadline_splits_no_body(
        self, storage: DatabaseStorage, splits: list[tuple[str, int]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a call past its wall that goes on to split every body of the answer, and says nothing."""
        await _write(storage, {"/a.md": "zebracorn words\n", "/b.md": "zebracorn words\n"})
        monkeypatch.setattr(storage, "_search_wall_seconds", 1_000.0)
        late, clock, inner = [0.0], deadline_module.monotonic, search_module._overlay_bodies
        monkeypatch.setattr(deadline_module, "monotonic", lambda: clock() + late[0])

        async def passing(*args: Any) -> Any:
            late[0] = 1e6
            return await inner(*args)

        monkeypatch.setattr(search_module, "_overlay_bodies", passing)
        splits.clear()
        found = await storage.search(query="zebracorn", authority=SYSTEM)
        assert [str(row.path) for row in found.rows] == ["/a.md", "/b.md"] and splits == []
        assert all(_whole(row, "zebracorn words\n") for row in found.rows)
        assert len([error for error in found.errors if WALL_TIME_CAUSE in (error.message or "")]) == 1

    @on_one_engine
    async def test_pending_and_indexed_chunks_share_one_total(self, storage: DatabaseStorage) -> None:
        """Guards: a total for each state, and a pending chunk or an indexed one always cut before the other."""
        await _indexed(storage, {"/i.md": lantern_body(40_500, seed=1).replace("lantern", "zebracorn")})
        await _write(storage, {"/p.md": lantern_body(40_500, seed=2).replace("lantern", "zebracorn")})
        assert await _pending(storage) == {"/p.md"}
        rows = (await storage.search(query="zebracorn", limit=2, authority=SYSTEM)).rows
        assert {str(row.path): row.region_count for row in rows} == {"/i.md": 20, "/p.md": 20}
        assert sum(len(row.regions) for row in rows) == 12
        assert all("zebracorn" in (region.content or "") for row in rows for region in row.regions)

    async def test_a_body_altered_behind_the_store_is_ranked_by_the_text_its_entry_names(
        self, storage: DatabaseStorage
    ) -> None:
        await _write(storage, {"/a.md": "zebracorn words\n"})
        await plant_rewrite(storage, "/a.md", "quaggaling words\n")
        assert await _searched(storage, "quaggaling") == []
        assert await _searched(storage, "zebracorn") == ["/a.md"]

    @on_one_engine
    async def test_the_wall_is_read_between_the_words_and_the_bodies(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: bodies fetched past the wall, or what the words had counted dropped with them."""
        await _write(storage, {"/a.md": "zebracorn words\n"})
        await _write(storage, {f"/b/{n}.md": "zebracorn words\n" for n in range(101)})
        monkeypatch.setattr(storage, "_search_wall_seconds", 1_000.0)
        late, clock, inner = [0.0], deadline_module.monotonic, search_module.overlay_words
        monkeypatch.setattr(deadline_module, "monotonic", lambda: clock() + late[0])

        def passing(*args: Any, **kwargs: Any) -> Any:
            late[0] = 1e6
            return inner(*args, **kwargs)

        monkeypatch.setattr(search_module, "overlay_words", passing)
        found = await storage.search(query="zebracorn", authority=SYSTEM)
        assert [str(row.path) for row in found.rows] == ["/a.md"] and [len(ids) for ids in searched_bodies] == [1]
        assert len([error for error in found.errors if WALL_TIME_CAUSE in (error.message or "")]) == 1

    @on_one_engine
    async def test_a_count_of_words_the_wall_stops_ends_the_overlay(
        self, storage: DatabaseStorage, searched_bodies: list[list[str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the kernel's own stop ignored: the files it left uncounted would be missing with no record."""
        await _write(storage, {"/a.md": "zebracorn words\n", "/b.md": "zebracorn words\n"})
        inner = search_module.overlay_words

        def stopping(rows: Any, terms: Any, *, budget: float | None) -> Any:
            assert budget is not None and budget > 0
            return inner(rows[:1], terms, budget=budget)._replace(completed=False)

        monkeypatch.setattr(search_module, "overlay_words", stopping)
        found = await storage.search(query="zebracorn", authority=SYSTEM)
        assert len(found.rows) == 1 and [len(ids) for ids in searched_bodies] == [1]
        assert len([error for error in found.errors if WALL_TIME_CAUSE in (error.message or "")]) == 1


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

    @pytest.mark.parametrize("env_var", ENGINE_LEGS)
    async def test_a_row_made_valid_after_the_slice_was_read_survives_its_delete(
        self, env_var: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the walk's delete by key alone, which takes the row a write brought to its text meanwhile."""
        async with server_storage(env_var) as storage:
            await _write(storage, {"/a.md": "zebracorn\n", "/b.md": "plain words\n"})
            tables, profile = storage._host.tables, storage._host.profile
            (sound,) = [row for row in await _rows(storage) if row["path"] == "/a.md"]
            async with storage._host.engine.begin() as conn:
                await conn.execute(update(tables.fresh).values(body_hash="0" * 64))
            async with storage._host.session_factory() as session:
                inner, sent = session.execute, []

                async def rivalled(*args: Any) -> Any:
                    found = await inner(*args)
                    sent.append(args)
                    if len(sent) == 1:
                        mine = tables.fresh.c.entry_id == sound["entry_id"]
                        async with storage._host.engine.begin() as rival:
                            await rival.execute(update(tables.fresh).where(mine).values(body_hash=sound["body_hash"]))
                    return found

                monkeypatch.setattr(session, "execute", rivalled)
                await fresh_module.walk_fresh(session, tables, profile, None)
                await session.commit()
            assert len(sent) == 3 and [row["path"] for row in await _rows(storage)] == ["/a.md"]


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
    assert await _searched(storage, "zebracorn") == ["/z.md"]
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


async def _indexed(storage: DatabaseStorage, files: Mapping[str, str] | None = None) -> None:
    """An index that holds *files*, or one text, which a refresh needs to add to."""
    await _write(storage, files or {"/first.md": "the first\n"})
    assert (await storage.rebuild()).success is True


async def _write_bytes(storage: DatabaseStorage, files: Mapping[str, bytes]) -> None:
    entries = [Entry(path=Path(path), data=body) for path, body in files.items()]
    written = await storage.write(entries=entries, parents=True, authority=SYSTEM)
    assert written.success is True, written.errors


async def _grep(storage: DatabaseStorage, pattern: str, **options: Any) -> list[str]:
    found = await storage.grep(pattern=pattern, authority=SYSTEM, **options)
    assert found.success is True, found.errors
    return [str(row.path) for row in found.rows]


async def _searched(storage: DatabaseStorage, query: str) -> list[str]:
    found = await storage.search(query=query, limit=50, authority=SYSTEM)
    assert found.success is True, found.errors
    return [str(row.path) for row in found.rows]


async def _forget_words(storage: DatabaseStorage) -> None:
    """Take the words from every fresh row and leave the rest, as a write past the words' limits does."""
    bare = update(storage._host.tables.fresh).values(words_tag=None, chunk_lengths=None, words=None)
    async with storage._host.engine.begin() as conn:
        await conn.execute(bare)


def _whole(row: SearchHit, text: str) -> bool:
    """Whether *row* answers as one region over every line of *text*, at the row's own score."""
    [region] = row.regions
    whole = (region.start, region.end, region.content, region.score) == (1, text.count("\n"), None, row.score)
    return whole and row.region_count == 1


def _filler(seed: int) -> str:
    """Thirty words of a vocabulary no query here asks for."""
    rng = random.Random(seed)
    return " ".join(rng.choices(["stone", "river", "cloud", "field", "copper", "lantern", "harbour", "meadow"], k=30))


def _chunks(text: str) -> list[str]:
    return [chunk for chunk, _start, _end in split_with_line_ranges(text)]


def _counts(text: str) -> tuple[bytes, bytes]:
    """What a row holds of a text's chunks, as the plain splitter cuts it."""
    return pure_chunk_words(_chunks(text))


async def _worded(storage: DatabaseStorage) -> dict[str, tuple[bytes, bytes]]:
    """The lengths and the words of every row that holds them, by path."""
    held = [row for row in await _rows(storage) if row["words"] is not None]
    assert {row["words_tag"] for row in held} <= {words_tag()}
    return {row["path"]: (row["chunk_lengths"], row["words"]) for row in held}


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
