"""An index pass over files their grammars cannot parse: it finishes, finds every file, and says what it met.

Each test runs a whole rebuild or refresh. The pool the pass makes is caught
as it is made, so a test reads what was sent and started from its counts. A
pass over bodies that would end a host runs in a child process.
"""

from __future__ import annotations

import asyncio
import errno
import json
import subprocess
import sys
from functools import partial
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import func, select, update

from tests.support.database_helpers import _url
from tests.support.hostile_bodies import ABORTS, FILLS_THE_HEAP, LINKS_FILL_THE_HEAP, OVERFLOWS, READS_ON
from tests.support.statements import recorded
from tests.test_grammar import NEVER_ANSWERS, stand_in
from vfs import deadline as deadline_module
from vfs.grammar import Bounds, GrammarPool
from vfs.models import Entry
from vfs.models.chunking import chunk_generation, plain_chunk_generation, split_with_line_ranges
from vfs.models.links import link_generation, plain_link_generation
from vfs.paths import Path
from vfs.results import ErrorKind, Maintenance, Severity
from vfs.storage.backends.database import DatabaseStorage, indexing
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database.seams import installed
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    import pathlib

ORDINARY: Final = {
    "/plain.py": "def f(x):\n    return x + 1\n\n\n" * 100 + "plainword = 1\n",
    "/plain.md": "# Title\n\nSee [the code](plain.py) here.\n\n" * 60 + "proseword\n",
    "/plain.txt": "only a line, textword\n",
}


def _notebook(kernel: str, *cells: str) -> str:
    code = [{"cell_type": "code", "source": cell} for cell in cells]
    return json.dumps({"metadata": {"kernelspec": {"language": kernel}}, "cells": code})


HOSTILE: Final = {
    "/abort.yaml": f"{ABORTS.text}\nabortword\n",
    "/overflow.ml": f"{OVERFLOWS.text[: 1 << 20]}\noverflowword\n",
    "/memory.java": f"{FILLS_THE_HEAP.text}\nmemoryword\n",
    "/reads.lua": f"{READS_ON.text}\nreadsword\n",
    "/links.md": f"{LINKS_FILL_THE_HEAP}\n\nlinksword\n",
    "/book.ipynb": _notebook("yaml", ABORTS.text, "cellword: 1\n"),
}
WORDS: Final = {
    "abortword": "/abort.yaml",
    "overflowword": "/overflow.ml",
    "memoryword": "/memory.java",
    "readsword": "/reads.lua",
    "linksword": "/links.md",
    "cellword": "/book.ipynb",
    "plainword": "/plain.py",
    "proseword": "/plain.md",
    "textword": "/plain.txt",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def pools(monkeypatch: pytest.MonkeyPatch) -> list[GrammarPool]:
    """Every pool a pass makes from here on, one lane each, in order."""
    return _caught(monkeypatch)


def _caught(monkeypatch: pytest.MonkeyPatch, **options: Any) -> list[GrammarPool]:
    made: list[GrammarPool] = []

    def make() -> GrammarPool:
        made.append(pool := GrammarPool(lanes=1, **options))
        return pool

    monkeypatch.setattr(maintenance_module, "GrammarPool", make)
    return made


async def _store(tmp_path: pathlib.Path, files: dict[str, str]) -> DatabaseStorage:
    tmp_path.mkdir(parents=True, exist_ok=True)
    storage = DatabaseStorage(url=_url(tmp_path))
    await _write(storage, files)
    return storage


async def _write(storage: DatabaseStorage, files: dict[str, str]) -> None:
    written = await storage.write(entries=[Entry(path=Path(path), content=body) for path, body in files.items()])
    assert written.success is True, written.errors


async def _found(storage: DatabaseStorage, word: str) -> tuple[list[str], list[str]]:
    """The paths a grep and a search for *word* find."""
    grepped, searched = await storage.grep(pattern=word), await storage.search(query=word)
    assert grepped.success is True and searched.success is True, (grepped.errors, searched.errors)
    return [str(row.path) for row in grepped.rows], [str(row.path) for row in searched.rows]


def _grammar_records(result: Maintenance) -> list[Any]:
    return [error for error in result.errors if error.data and error.data.get("leg") == "grammar"]


async def _stamps(storage: DatabaseStorage) -> dict[str, tuple[bool, str | None, str | None]]:
    """Each file's ``chunked`` flag and its two generation stamps."""
    entry = storage._host.tables.entry
    columns = (entry.c.path, entry.c.chunked, entry.c.chunk_generation, entry.c.link_generation)
    async with storage._host.engine.connect() as conn:
        rows = await conn.execute(select(*columns).where(entry.c.kind == "file").order_by(entry.c.id))
        return {row[0]: (row[1], row[2], row[3]) for row in rows}


async def _pieces(storage: DatabaseStorage, path: str) -> list[tuple[int, int, str]]:
    """The stored chunks of *path*, in order."""
    entry, chunks = storage._host.tables.entry, storage._host.tables.chunks
    stmt = select(chunks.c.line_start, chunks.c.line_end, chunks.c.content)
    stmt = stmt.join(entry, entry.c.entry_id == chunks.c.entry_id).where(entry.c.path == path)
    async with storage._host.engine.connect() as conn:
        return [row._tuple() for row in await conn.execute(stmt.order_by(chunks.c.chunk_index))]


async def _edges(storage: DatabaseStorage) -> set[tuple[str, str, float]]:
    """Every extracted reference as its source's path, its target's path and its weight."""
    entry, edges = storage._host.tables.entry, storage._host.tables.edges
    source, target = entry.alias("source"), entry.alias("target")
    stmt = select(source.c.path, target.c.path, edges.c.weight).where(edges.c.edge_type == "links")
    stmt = stmt.join(source, source.c.entry_id == edges.c.source_id).join(
        target, target.c.entry_id == edges.c.target_id
    )
    async with storage._host.engine.connect() as conn:
        return {row._tuple() for row in await conn.execute(stmt)}


async def _lease_holder(storage: DatabaseStorage) -> str | None:
    state = storage._host.tables.index_state
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(select(state.c.lease_holder))).scalar_one()


def _big(word: str) -> str:
    """A Python file of more than one chunk that holds *word*."""
    return "def f(x):\n    return x + 1\n\n\n" * 100 + f"{word} = 1\n"


# ---------------------------------------------------------------------------
# Hostile files
# ---------------------------------------------------------------------------


async def hostile_pass(verb: str, directory: pathlib.Path) -> dict[str, Any]:
    """Run *verb* over the hostile files and the ordinary ones; what it answered and what each word finds."""
    maintenance_module.GrammarPool = partial(GrammarPool, bounds=Bounds(reads=2_000))  # ty: ignore[invalid-assignment]
    storage = await _store(directory, {"/base.txt": "a base to refresh on\n"})
    if verb == "refresh":
        assert (await storage.rebuild()).success is True
    await _write(storage, {**HOSTILE, **ORDINARY})
    result = await getattr(storage, verb)()
    found = {word: await _found(storage, word) for word in WORDS}
    records = [(str(e.kind), str(e.severity), e.message, e.data) for e in _grammar_records(result)]
    await storage.close()
    return {"success": result.success, "records": records, "found": found}


@pytest.mark.parametrize("verb", ["rebuild", "refresh"])
def test_a_pass_over_hostile_files_finishes(tmp_path, verb: str) -> None:
    """Guards a file whose grammar faults ending the host, and with it the index of every other file."""
    code = (
        "import asyncio, json, pathlib, sys\n"
        "from tests.storage.database.test_grammar_pass import hostile_pass\n"
        "print(json.dumps(asyncio.run(hostile_pass(sys.argv[1], pathlib.Path(sys.argv[2])))))\n"
    )
    command = [sys.executable, "-W", "ignore", "-c", code, verb, str(tmp_path / "store")]
    ran = subprocess.run(command, capture_output=True, text=True, check=False)
    assert ran.returncode == 0, ran.stderr
    answer = json.loads(ran.stdout)
    assert answer["success"] is True
    assert answer["found"] == {word: [[path], [path]] for word, path in WORDS.items()}
    [[kind, severity, message, data]] = answer["records"]
    assert (kind, severity) == (str(ErrorKind.budget_exhausted), str(Severity.info))
    assert "6 parses failed" in message and "/" not in message
    by = {"yaml:died": 1, "ocaml:died": 1, "java:memory": 1, "lua:reads": 1, "links:memory": 1, "notebook:died": 1}
    assert data == {"leg": "grammar", "failed": 6, "by": by}


async def test_a_faulted_file_is_not_parsed_again(tmp_path, pools) -> None:
    """Guards a hostile file that costs a worker at every pass."""
    storage = await _store(tmp_path, {"/abort.yaml": HOSTILE["/abort.yaml"], **ORDINARY})
    first = await storage.rebuild()
    assert [record.data["by"] for record in _grammar_records(first)] == [{"yaml:died": 1}]
    assert (await _stamps(storage))["/abort.yaml"] == (True, chunk_generation(), link_generation())
    second = await storage.rebuild()
    assert second.success is True and _grammar_records(second) == []
    assert (pools[1].counts.round_trips, pools[1].counts.started) == (0, 0)


async def test_a_faulted_notebook_keeps_its_cells(tmp_path, pools) -> None:
    """Every cell is split plainly as its own cell, so the line numbers after the fault still hold."""
    storage = await _store(tmp_path, {"/book.ipynb": _notebook("yaml", "first: 1", ABORTS.text, "last: 1")})
    assert (await storage.rebuild()).success is True
    pieces = await _pieces(storage, "/book.ipynb")
    assert pieces[0] == (1, 1, "first: 1") and pieces[-1] == (3, 3, "last: 1")
    assert "".join(text for _start, _end, text in pieces[1:-1]) == ABORTS.text
    assert pools[0].counts.round_trips == 1


async def test_a_pass_with_nothing_to_parse_starts_no_worker(tmp_path, pools) -> None:
    storage = await _store(tmp_path, {"/small.py": "x = 1\n", "/a.txt": "words\n" * 1_000, "/b.csv": "a,b\n" * 1_000})
    assert (await storage.rebuild()).success is True
    assert [pool.counts.started for pool in pools] == [0]


# ---------------------------------------------------------------------------
# Every loop, every face, and a pass that is cancelled
# ---------------------------------------------------------------------------


def test_a_pass_runs_under_the_selector_loop(tmp_path, pools) -> None:
    """The one loop on Windows that starts no subprocess of its own."""

    async def run() -> Maintenance:
        storage = await _store(tmp_path, ORDINARY)
        result = await storage.rebuild()
        await storage.close()
        return result

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        assert runner.run(run()).success is True
    assert (pools[0].counts.round_trips, pools[0].counts.started) == (3, 1)


def test_the_synchronous_face_runs_a_pass(tmp_path, pools) -> None:
    """Its loop runs on a thread that is not the main one, where a loop's own subprocesses would need a watcher."""
    storage = DatabaseStorage(url=_url(tmp_path))
    with VirtualFileSystem(storage=storage) as files:
        assert files.write(path="/plain.py", content=ORDINARY["/plain.py"]).success is True
        assert asyncio.run_coroutine_threadsafe(storage.rebuild(), files._loop).result().success is True
    assert (pools[0].counts.round_trips, pools[0].counts.started) == (1, 1)


async def test_a_cancelled_pass_ends_its_workers(tmp_path, monkeypatch) -> None:
    storage = await _store(tmp_path, ORDINARY)
    with monkeypatch.context() as patch:
        pools = _caught(patch, command=stand_in(NEVER_ANSWERS))
        running = asyncio.ensure_future(storage.rebuild())
        while not pools or not pools[0].counts.round_trips:
            await asyncio.sleep(0)
        children = [lane.child for lane in pools[0]._lanes]
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
    assert [child is not None and child.returncode is not None for child in children] == [True]
    assert await _lease_holder(storage) is None
    assert (await storage.rebuild()).success is True
    assert await _found(storage, "plainword") == (["/plain.py"], ["/plain.py"])


# ---------------------------------------------------------------------------
# A slice's second
# ---------------------------------------------------------------------------


def _turns(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Every wait of ``WRITER_TURN`` the pass makes, which here is a number no other sleep has."""
    turn = 0.000123
    waited: list[float] = []
    sleep = asyncio.sleep

    async def counted(seconds: float, *args: Any) -> Any:
        if seconds == turn:
            waited.append(seconds)
        return await sleep(seconds, *args)

    monkeypatch.setattr(maintenance_module, "WRITER_TURN", turn)
    monkeypatch.setattr(asyncio, "sleep", counted)
    return waited


def _clock_by_bodies(monkeypatch: pytest.MonkeyPatch, pools: list[GrammarPool], every: int) -> None:
    """A clock that moves ten seconds at every *every* bodies sent, and a slice's second as shipped."""
    monkeypatch.setattr(indexing, "SLICE_SECONDS", 1.0)
    sent = lambda: sum(pool.counts.round_trips for pool in pools)  # noqa: E731 - read at each tick of the clock
    monkeypatch.setattr(deadline_module, "monotonic", lambda: 10.0 * (sent() // every))


# In the order of their paths, which is the order of the pass.
SLOW: Final = {
    **{f"/f{at}.py": _big(f"word{at}") for at in range(3)},
    "/f2a.md": ORDINARY["/plain.md"].replace("plain.py", "f1.py"),
    **{f"/f{at}.py": _big(f"word{at}") for at in range(3, 6)},
}


async def test_a_slow_slice_is_cut_and_its_rest_carried(tmp_path, monkeypatch, pools) -> None:
    """Two bodies a slice. The Markdown file is cut between its two, so its chunks are parsed twice."""
    whole = await _store(tmp_path / "whole", SLOW)
    assert (await whole.rebuild()).success is True
    storage = await _store(tmp_path / "cut", SLOW)
    pools.clear()
    _clock_by_bodies(monkeypatch, pools, every=2)
    waited = _turns(monkeypatch)
    slices: list[list[str]] = []
    adopt = indexing.ChunkCursor.adopt

    def counted(self: indexing.ChunkCursor) -> None:
        slices.append(list(self.next_resplit))
        adopt(self)

    monkeypatch.setattr(indexing.ChunkCursor, "adopt", counted)
    assert (await storage.rebuild()).success is True
    assert [len(entries) for entries in slices] == [2, 1, 1, 2, 1]
    assert len(waited) == 4
    assert pools[0].counts.round_trips == len(SLOW) + 1 + 1
    for path in SLOW:
        assert await _pieces(storage, path) == await _pieces(whole, path), path
    assert await _edges(storage) == await _edges(whole) == {("/f2a.md", "/f1.py", 60.0)}


async def test_an_empty_slice_never_happens(tmp_path, monkeypatch, pools) -> None:
    storage = await _store(tmp_path, SLOW)
    _clock_by_bodies(monkeypatch, pools, every=1)
    waited = _turns(monkeypatch)
    assert (await storage.rebuild()).success is True
    assert len(waited) == len(SLOW)
    assert pools[0].counts.round_trips == len(SLOW) + 1
    assert all(chunked for chunked, _chunks, _links in (await _stamps(storage)).values())


async def test_an_ordinary_slice_gives_no_turn(tmp_path, monkeypatch, pools) -> None:
    """Guards a wait after every slice, which over a whole corpus is hours."""
    storage = await _store(tmp_path, SLOW)
    monkeypatch.setattr(indexing, "CHUNK_SLICE_ENTRIES", 2)
    waited = _turns(monkeypatch)
    assert (await storage.rebuild()).success is True
    assert waited == [] and pools[0].counts.round_trips == len(SLOW) + 1


async def test_a_shortage_fails_the_pass_and_keeps_what_was_done(tmp_path, monkeypatch, pools) -> None:
    files = {"/a.py": _big("alpha"), "/b.yaml": HOSTILE["/abort.yaml"], "/c.py": _big("charlie"), "/d.txt": "delta\n"}
    storage = await _store(tmp_path, files)
    monkeypatch.setattr(indexing, "CHUNK_SLICE_ENTRIES", 2)
    popen = subprocess.Popen

    def short(*args: Any, **options: Any) -> Any:
        if pools and pools[-1].counts.started:
            raise OSError(errno.EAGAIN, "no more processes")
        return popen(*args, **options)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "Popen", short)
        result = await storage.rebuild()
    assert result.success is False
    failure = result.errors[-1]
    assert (failure.kind, failure.retryable) == (ErrorKind.unavailable, True)
    ordinary = (chunk_generation(), link_generation())
    stamps = await _stamps(storage)
    assert (stamps["/a.py"], stamps["/b.yaml"]) == ((True, *ordinary), (True, *ordinary))
    assert (stamps["/c.py"][0], stamps["/d.txt"][0]) == (False, False)
    assert (await storage.rebuild()).success is True
    assert await _found(storage, "charlie") == (["/c.py"], ["/c.py"])


# ---------------------------------------------------------------------------
# A host that can start no worker
# ---------------------------------------------------------------------------

ORDINARY_STAMPS: Final = (True, chunk_generation(), link_generation())
PLAIN_STAMPS: Final = (True, plain_chunk_generation(), plain_link_generation())

# Two files with a parse to ask for, and three with none: one of one chunk, one of no grammar, one blank.
MIXED: Final = {
    "/code.py": _big("codeword"),
    "/notes.md": "# Title\n\nSee [the code](code.py) here.\n\n" * 60 + "noteword\n",
    "/small.py": "smallword = 1\n",
    "/words.txt": "textword\n" * 400,
    "/blank.md": "\n",
}
# The statements of a rebuild that finds nothing to do, the read of the mark left out.
STEADY_STATEMENTS: Final = 40

PARSED: Final = {"/code.py", "/notes.md"}


def _no_worker(patch: pytest.MonkeyPatch) -> None:
    """The system refuses every process from here on."""

    def refused(*_args: Any, **_options: Any) -> Any:
        raise OSError(errno.EAGAIN, "no more processes")

    patch.setattr(subprocess, "Popen", refused)


async def _split_by(storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch, verb: str = "rebuild") -> set[str]:
    """The files that *verb* split, by path."""
    split: list[str] = []
    adopt = indexing.ChunkCursor.adopt

    def counted(self: indexing.ChunkCursor) -> None:
        split.extend(self.next_resplit)
        adopt(self)

    with monkeypatch.context() as patch:
        patch.setattr(indexing.ChunkCursor, "adopt", counted)
        result = await getattr(storage, verb)()
    assert result.success is True, result.errors
    entry = storage._host.tables.entry
    async with storage._host.engine.connect() as conn:
        return set((await conn.execute(select(entry.c.path).where(entry.c.entry_id.in_(split)))).scalars())


async def _unsettled(storage: DatabaseStorage) -> tuple[int, int]:
    """How many files the scan side holds, and how many the index holds under no epoch."""
    entry = storage._host.tables.entry
    files = select(func.count()).where(entry.c.kind == "file", entry.c.indexable)
    async with storage._host.engine.connect() as conn:
        scanned = (await conn.execute(files.where(~entry.c.encoded))).scalar_one()
        return scanned, (await conn.execute(files.where(entry.c.indexed_epoch.is_(None)))).scalar_one()


async def _dead_chunks(storage: DatabaseStorage) -> tuple[int, int]:
    """How many chunks the published index names, and how many of them no longer stand."""
    tables = storage._host.tables
    docs, live = tables.lex_docs, select(tables.chunks.c.id)
    current = select(tables.index_state.c.current_gram_epoch).scalar_subquery()
    named = select(func.count()).select_from(docs).where(docs.c.epoch == current)
    async with storage._host.engine.connect() as conn:
        return (await conn.execute(named)).scalar_one(), (
            await conn.execute(named.where(docs.c.chunk_id.not_in(live)))
        ).scalar_one()


async def test_a_pass_with_no_worker_splits_plainly_and_says_so(tmp_path, monkeypatch, pools, caplog) -> None:
    storage = await _store(tmp_path, MIXED)
    with monkeypatch.context() as patch:
        _no_worker(patch)
        first = await storage.rebuild()
        await _write(storage, {"/more.py": _big("moreword")})
        second = await storage.refresh()
    assert first.success is True and second.success is True, (first.errors, second.errors)
    for path in PARSED:
        stored = [(text, start, end) for start, end, text in await _pieces(storage, path)]
        assert stored == split_with_line_ranges(MIXED[path]), path
    assert await _edges(storage) == set()
    expected = {
        path: PLAIN_STAMPS if path in {*PARSED, "/more.py"} else ORDINARY_STAMPS for path in (*MIXED, "/more.py")
    }
    assert await _stamps(storage) == expected
    for word, path in {"codeword": "/code.py", "noteword": "/notes.md", "moreword": "/more.py"}.items():
        assert await _found(storage, word) == ([path], [path])
    reason = pools[0].refusal
    for result, unparsed in ((first, 2), (second, 1)):
        [record] = _grammar_records(result)
        assert (record.kind, record.severity) == (ErrorKind.unavailable, Severity.warning)
        assert record.data == {"leg": "grammar", "unparsed": unparsed, "reason": reason}
        assert reason in record.message
    assert reason and "/" not in reason
    warnings = [logged for logged in caplog.records if "grammar worker" in logged.getMessage()]
    assert [(logged.name, logged.levelname) for logged in warnings] == [
        ("vfs.storage.backends.database.engine", "WARNING")
    ]
    assert reason in warnings[0].getMessage() and "rebuild" in warnings[0].getMessage()


async def test_an_able_host_repairs_plain_chunks_once(tmp_path, monkeypatch, pools) -> None:
    """Guards a repair no index is built for, which leaves the index naming rows that are gone."""
    storage = await _store(tmp_path, MIXED)
    with monkeypatch.context() as patch:
        _no_worker(patch)
        assert await _split_by(storage, monkeypatch) == set(MIXED)
        assert await _split_by(storage, monkeypatch) == set()
    before: list[tuple[int, int]] = []

    async def observe() -> None:
        before.append(await _unsettled(storage))
        assert await _found(storage, "codeword") == (["/code.py"], ["/code.py"])

    with installed("rebuild:before-publish", observe):
        assert await _split_by(storage, monkeypatch) == PARSED
    assert before == [(0, len(PARSED))]
    assert await _unsettled(storage) == (0, 0)
    named, dead = await _dead_chunks(storage)
    assert named and dead == 0
    assert set((await _stamps(storage)).values()) == {ORDINARY_STAMPS}
    assert await _edges(storage) == {("/notes.md", "/code.py", 60.0)}
    assert await _split_by(storage, monkeypatch) == set()
    with monkeypatch.context() as patch:
        _no_worker(patch)
        assert await _split_by(storage, monkeypatch) == set()


async def test_a_repair_that_dies_before_its_publish_is_finished_by_the_next(tmp_path, monkeypatch, pools) -> None:
    storage = await _store(tmp_path, MIXED)
    with monkeypatch.context() as patch:
        _no_worker(patch)
        assert (await storage.rebuild()).success is True

    async def dies() -> None:
        raise RuntimeError("the host went away")

    with installed("rebuild:before-publish", dies), pytest.raises(RuntimeError, match="went away"):
        await storage.rebuild()
    assert await _unsettled(storage) == (0, len(PARSED))
    assert await _split_by(storage, monkeypatch) == set()
    assert await _unsettled(storage) == (0, 0)
    named, dead = await _dead_chunks(storage)
    assert named and dead == 0
    assert await _found(storage, "codeword") == (["/code.py"], ["/code.py"])


@pytest.mark.parametrize("able", [True, False])
async def test_a_file_that_waits_again_is_read_by_its_plain_stamp(tmp_path, monkeypatch, pools, able: bool) -> None:
    """A row put back to wait, its text unchanged: an able host parses it, and a host with no worker leaves it plain.

    A refresh looks for no stale stamp in the store, so its slice alone meets the plain one.
    """
    storage = await _store(tmp_path, MIXED)
    entry = storage._host.tables.entry
    with monkeypatch.context() as patch:
        _no_worker(patch)
        assert (await storage.rebuild()).success is True
    waits = update(entry).where(entry.c.path.in_(PARSED)).values(chunked=False, encoded=False, indexable=False)
    async with storage._host.engine.begin() as conn:
        await conn.execute(waits)
    with monkeypatch.context() as patch:
        if not able:
            _no_worker(patch)
        split = await _split_by(storage, monkeypatch, "refresh")
    stamps = await _stamps(storage)
    assert split == (PARSED if able else set())
    assert {stamps[path] for path in PARSED} == {ORDINARY_STAMPS if able else PLAIN_STAMPS}
    assert stamps["/small.py"] == ORDINARY_STAMPS


async def test_references_left_unread_keep_an_entry_plain(tmp_path, monkeypatch, pools) -> None:
    """Guards a short Markdown file whose chunks need no parse, stamped as if its references had been read."""
    storage = await _store(tmp_path, {"/code.py": "x = 1\n", "/short.md": "[code](code.py)\n"})
    entry = storage._host.tables.entry
    with monkeypatch.context() as patch:
        _no_worker(patch)
        assert (await storage.rebuild()).success is True
        assert (await _stamps(storage))["/short.md"] == PLAIN_STAMPS
        due = update(entry).where(entry.c.path == "/short.md").values(chunk_generation=None)
        async with storage._host.engine.begin() as conn:
            await conn.execute(due)
        assert await _split_by(storage, monkeypatch) == {"/short.md"}
        assert (await _stamps(storage))["/short.md"] == PLAIN_STAMPS
    assert (await storage.rebuild()).success is True
    assert await _edges(storage) == {("/short.md", "/code.py", 1.0)}


async def test_a_steady_rebuild_does_not_ask_for_a_worker(tmp_path, pools) -> None:
    """It starts no process, and sends the statements it sent before plain stamps existed and one read of the mark."""
    storage = await _store(tmp_path, MIXED)
    assert (await storage.rebuild()).success is True
    statements = recorded(storage)
    assert (await storage.rebuild()).success is True
    sent = statements.verbs()
    assert pools[1].counts.started == 0
    marks = [sql for sql in statements if "indexed_epoch IS NULL" in sql]
    assert len(marks) == 1 and len(sent) == STEADY_STATEMENTS + 1


# ---------------------------------------------------------------------------
# The generation
# ---------------------------------------------------------------------------


async def test_a_file_of_generation_2_is_split_again_and_holds_all_its_text(tmp_path, monkeypatch, pools) -> None:
    """Guards the stamp left at 2: the YAML file keeps the two bytes the older splitter stored of it."""
    template = "{{- if .x }}\n" + "key: value\n" * 280 + "tail: lanternword\n"
    storage = await _store(tmp_path, {"/t.yaml": template, "/p.py": _big("pythonword")})
    with monkeypatch.context() as patch:
        patch.setattr(indexing, "chunk_generation", lambda: "rust:2")
        real = indexing._assess_and_split

        def as_shipped(*args: Any) -> Any:
            work = real(*args)
            owner = {row.entry_id: row.path for row in args[0]}
            first = next(row for row in work.chunk_rows if owner[row["entry_id"]] == "/t.yaml")
            rows = [row for row in work.chunk_rows if owner[row["entry_id"]] != "/t.yaml"]
            digest = Entry(path=Path("/x"), content="{{").content_hash
            stub = {**first, "line_start": 1, "line_end": 1, "content": "{{", "content_hash": digest}
            work.chunk_rows = [*rows, stub]
            return work

        patch.setattr(indexing, "_assess_and_split", as_shipped)
        assert (await storage.rebuild()).success is True
    assert not (await storage.search(query="lanternword")).rows
    assert [text for _start, _end, text in await _pieces(storage, "/t.yaml")] == ["{{"]
    python = await _pieces(storage, "/p.py")
    assert (await storage.rebuild()).success is True
    assert "".join(text for _start, _end, text in await _pieces(storage, "/t.yaml")) == template
    assert await _found(storage, "lanternword") == (["/t.yaml"], ["/t.yaml"])
    assert await _pieces(storage, "/p.py") == python
    assert {stamp[1] for stamp in (await _stamps(storage)).values()} == {chunk_generation()} == {"rust:3"}
    sent = [pool.counts.round_trips for pool in pools]
    assert (await storage.rebuild()).success is True
    assert sent == [2, 2] and pools[2].counts.round_trips == 0
