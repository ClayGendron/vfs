"""The record of what a session changed, on the database storage.

Each test hands the storage a filing, the life and the turn a change is
recorded under and a confirm the test controls, and reads the rows the
change left in ``vfs_session_changes``. Statements are counted by a
listener on the engine and rows are read from the table; nothing reads a
clock.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.dialects import postgresql
from ulid import ULID

from tests.support.commit_worlds import ALICE
from tests.support.database_helpers import _url
from tests.support.integrity_contract import plant_rewrite
from tests.support.kernel_store import Gate
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded as statements_of
from vfs.authority import Authority, Principal
from vfs.call_ids import Call, call_scope
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, classified
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import authorized as authorized_module
from vfs.storage.backends.database import bulk as bulk_module
from vfs.storage.backends.database import session_changes as changes_module
from vfs.storage.backends.database.core import advisory_key
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE, StaleSnapshot, rows_per_statement
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.database.session_changes import ending_statement, page_statement
from vfs.storage.backends.database.trash import subtree_members_statement
from vfs.storage.replace import EditOperation
from vfs.storage.session_changes import (
    CHANGES_PAGE_MAX,
    LIFE_POINT,
    REWIND_UNDOES,
    Beneath,
    ChangeCursor,
    ChangePage,
    EntryNow,
    Filing,
    PathNow,
    rewind_undoes,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

# Lives of this process alone: a life's point is one advisory key for the whole server, which the legs share.
LIFE, OTHER, THIRD = (str(ULID()).lower() for _ in range(3))
MIME = "text/x-test"
TRASH = "/.vfs/trash"

SQLITE_ONLY = pytest.param(None, id="sqlite")
BOTH = [SQLITE_ONLY, *ENGINE_LEGS]


class Confirm:
    """A filing's confirm the test controls: its answers in turn, the last one repeated, and a count of awaits."""

    def __init__(self, *answers: ResultError | None, log: list[str] | None = None) -> None:
        self.answers = list(answers) or [None]
        self.calls = 0
        self.log = log

    async def __call__(self) -> ResultError | None:
        self.calls += 1
        if self.log is not None:
            self.log.append("CONFIRM")
        return self.answers[min(self.calls, len(self.answers)) - 1]


def filed(turn: int = 3, *, life: str = LIFE, confirm: Confirm | None = None) -> Filing:
    return Filing(life, turn, confirm or Confirm())


def file(path: str, body: str = "one\n", **fields: Any) -> Entry:
    return Entry(path=Path(path), content=body, **fields)


def pair(src: str, dest: str) -> list[ResolvedPair]:
    return [ResolvedPair(src=Path(src), dest=Path(dest))]


@pytest.fixture(params=BOTH)
async def storage(request: pytest.FixtureRequest, tmp_path: pathlib.Path) -> AsyncIterator[DatabaseStorage]:
    """A storage on a SQLite file, and on the server of each engine leg whose URL is set."""
    if request.param is None:
        made = DatabaseStorage(url=_url(tmp_path))
        try:
            yield made
        finally:
            await made.close()
        return
    async with server_storage(request.param) as served:
        yield served


async def record(storage: DatabaseStorage, *, life: str | None = None) -> list[RowMapping]:
    """Every row of the record, or of one *life*, in the order it was written."""
    table = storage._host.tables.session_changes
    statement = select(table).order_by(table.c.id)
    if life is not None:
        statement = statement.where(table.c.life == life)
    async with storage._host.session_factory() as session:
        return list((await session.execute(statement)).mappings())


async def read_page(storage: DatabaseStorage, **asked: Any) -> ChangePage:
    """One page of a life's record, read from a mount that answers."""
    answer = await storage.session_changes(**asked)
    assert isinstance(answer, ChangePage), answer
    return answer


def told(rows: list[RowMapping]) -> list[tuple[str, str, str, int | None, int | None]]:
    """What each row says was done: the word, the kind, the path and the two versions."""
    return [(r["what"], r["kind"], r["path"], r["version_before"], r["version_after"]) for r in rows]


async def entry_at(storage: DatabaseStorage, path: str) -> RowMapping:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        return (await session.execute(select(entry).where(entry.c.path == path))).mappings().one()


async def count(storage: DatabaseStorage, table: str = "session_changes") -> int:
    target = getattr(storage._host.tables, table)
    async with storage._host.session_factory() as session:
        return (await session.execute(select(func.count()).select_from(target))).scalar_one()


def _reads_members(sql: str) -> bool:
    """Whether *sql* reads the rows of a trash set by its root, as the read for a restore's notes does."""
    unqualified = re.sub(r"vfs_t_\w+\.", "", sql)
    return "vfs_entries.kind, vfs_entries.entry_id, vfs_entries.path, vfs_entries.version" in unqualified


def touching(statements: list[str]) -> list[str]:
    """The statements that name the record's table."""
    return [sql for sql in statements if "vfs_session_changes" in sql]


# ---------------------------------------------------------------------------
# What each verb records
# ---------------------------------------------------------------------------


async def test_a_first_write_is_one_made_row_at_version_one(storage: DatabaseStorage) -> None:
    confirm = Confirm()
    assert (await storage.write(entries=[file("/a.md")], filing=filed(confirm=confirm))).success
    (row,) = await record(storage)
    assert told([row]) == [("made", "file", "/a.md", None, 1)]
    assert row["entry_id"] == (await entry_at(storage, "/a.md"))["entry_id"]
    assert (row["life"], row["turn_number"]) == (LIFE, 3)
    assert confirm.calls == 1


async def test_a_write_with_parents_records_each_directory_it_made(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/e/a.md")], parents=True, filing=filed())).success
    assert told(await record(storage)) == [
        ("made", "directory", "/d", None, 1),
        ("made", "directory", "/d/e", None, 1),
        ("made", "file", "/d/e/a.md", None, 1),
    ]


async def test_a_write_at_a_path_a_delete_left_is_made_and_not_written(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md")])).success
    assert (await storage.delete(path=Path("/a.md"))).success
    assert (await storage.write(entries=[file("/a.md", "two\n")], filing=filed())).success
    assert told(await record(storage)) == [("made", "file", "/a.md", None, 1)]


async def test_a_write_over_an_edit_and_an_append_are_each_written_with_the_version_type_and_bit_before(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.sh", "echo one\n", executable=True, mime_type=MIME)])).success
    before = await entry_at(storage, "/a.sh")
    assert before["mime_type"] == MIME
    assert (await storage.write(entries=[file("/a.sh", "echo two\n")], filing=filed(1))).success
    edit = EditOperation(old="two", new="three")
    assert (await storage.edit(edits=[edit], path=Path("/a.sh"), filing=filed(2))).success
    assert (await storage.write(entries=[file("/a.sh", "tail\n")], append=True, filing=filed(3))).success
    rows = await record(storage)
    assert told(rows) == [
        ("written", "file", "/a.sh", 1, 2),
        ("written", "file", "/a.sh", 2, 3),
        ("written", "file", "/a.sh", 3, 4),
    ]
    assert [row["turn_number"] for row in rows] == [1, 2, 3]
    # A write that names no type leaves none, so only the first row had one before it.
    assert [row["mime_before"] for row in rows] == [MIME, None, None]
    assert {row["executable_before"] for row in rows} == {True}
    assert {row["entry_id"] for row in rows} == {before["entry_id"]}


async def test_the_version_row_at_or_below_version_before_holds_the_body_before(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md", "one\n")])).success
    assert (await storage.write(entries=[file("/a.md", "two\n")], filing=filed())).success
    (row,) = await record(storage)
    versions = storage._host.tables.versions
    held = (
        select(versions.c.content)
        .where(versions.c.entry_id == row["entry_id"], versions.c.version_number <= row["version_before"])
        .order_by(versions.c.version_number.desc())
        .limit(1)
    )
    async with storage._host.session_factory() as session:
        assert (await session.execute(held)).scalar_one() == "one\n"


async def test_a_write_of_the_same_body_and_a_chmod_to_the_same_bit_record_nothing_after_one_confirm(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.md")])).success
    same, bit = Confirm(), Confirm()
    assert (await storage.write(entries=[file("/a.md")], filing=filed(confirm=same))).success
    assert (await storage.chmod(executable=False, path=Path("/a.md"), filing=filed(confirm=bit))).success
    assert (same.calls, bit.calls) == (1, 1)
    assert await record(storage) == []


async def test_a_chmod_records_each_file_whose_bit_changed_with_the_bit_before(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.sh"), file("/b.sh", executable=True), file("/c.sh")])).success
    paths = [Path("/a.sh"), Path("/b.sh"), Path("/c.sh")]
    assert (await storage.chmod(executable=True, paths=paths, filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [("mode", "file", "/a.sh", 1, 2), ("mode", "file", "/c.sh", 1, 2)]
    assert [row["executable_before"] for row in rows] == [False, False]


async def test_a_mkdir_records_the_directory_and_each_parent_it_made(storage: DatabaseStorage) -> None:
    assert (await storage.mkdir(path=Path("/d"))).success
    assert (await storage.mkdir(path=Path("/d/e/f"), parents=True, filing=filed())).success
    assert told(await record(storage)) == [
        ("made", "directory", "/d/e", None, 1),
        ("made", "directory", "/d/e/f", None, 1),
    ]


async def test_every_row_names_the_life_and_the_turn_of_its_filing(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md")], filing=filed(4))).success
    assert (await storage.write(entries=[file("/b.md")], filing=filed(7, life=OTHER))).success
    assert (await storage.write(entries=[file("/c.md")], filing=filed(0))).success
    rows = await record(storage)
    assert [(row["life"], row["turn_number"], row["path"]) for row in rows] == [
        (LIFE, 4, "/a.md"),
        (OTHER, 7, "/b.md"),
        (LIFE, 0, "/c.md"),
    ]
    # No kernel call is running here, so no row names one.
    assert {row["call_id"] for row in rows} == {None}
    assert {column for column in rows[0] if "owner" in column or "session" in column} == set()


async def test_a_row_written_inside_a_kernel_call_names_that_call(storage: DatabaseStorage) -> None:
    call = Call(call_id=str(ULID()), parent_call_id=None, kernel=object())
    with call_scope(call):
        assert (await storage.write(entries=[file("/a.md")], filing=filed())).success
    assert (await storage.write(entries=[file("/b.md")], filing=filed())).success
    assert [(row["path"], row["call_id"]) for row in await record(storage)] == [
        ("/a.md", call.call_id),
        ("/b.md", None),
    ]


async def test_accept_body_records_the_body_it_replaced_as_written(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/note.sh", "v1\n", executable=True, mime_type=MIME)])).success
    before = await entry_at(storage, "/note.sh")
    assert before["mime_type"] == MIME
    await plant_rewrite(storage, "/note.sh", "accepted-body\n")
    confirm = Confirm()
    accepted = await storage.accept_body(
        path=Path("/note.sh"), authority=Authority.system(), filing=filed(confirm=confirm)
    )
    assert accepted.success and accepted.rows[0].version == 2
    (row,) = await record(storage)
    assert told([row]) == [("written", "file", "/note.sh", 1, 2)]
    assert (row["mime_before"], row["executable_before"]) == (before["mime_type"], True)
    assert confirm.calls == 1


async def test_a_move_records_its_root_with_the_path_before_and_nothing_beneath_it(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    root = await entry_at(storage, "/d")
    assert (await storage.move(operations=pair("/d", "/m"), filing=filed())).success
    (row,) = await record(storage)
    assert told([row]) == [("moved", "directory", "/m", root["version"], root["version"] + 1)]
    assert (row["path_before"], row["entry_id"]) == ("/d", root["entry_id"])
    assert (await entry_at(storage, "/m"))["version"] == row["version_after"]


async def test_a_move_over_a_file_records_the_file_it_replaced_as_deleted(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md", "a\n"), file("/b.md", "b\n")])).success
    replaced = await entry_at(storage, "/b.md")
    assert (await storage.move(operations=pair("/a.md", "/b.md"), replace=True, filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [("deleted", "file", "/b.md", 1, 2), ("moved", "file", "/b.md", 1, 2)]
    assert [row["path_before"] for row in rows] == [None, "/a.md"]
    assert rows[0]["entry_id"] == replaced["entry_id"]


async def test_a_copy_records_every_entry_it_made(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    assert (await storage.copy(operations=pair("/d", "/c"), filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [
        ("made", "directory", "/c", None, 1),
        ("made", "file", "/c/a.md", None, 1),
        ("made", "directory", "/c/e", None, 1),
        ("made", "file", "/c/e/b.md", None, 1),
    ]
    for row in rows:
        assert row["entry_id"] == (await entry_at(storage, row["path"]))["entry_id"]


async def test_a_copy_over_a_file_records_it_as_written(storage: DatabaseStorage) -> None:
    theirs = file("/b.sh", "b\n", executable=True, mime_type=MIME)
    assert (await storage.write(entries=[file("/a.md", "a\n"), theirs])).success
    over = await entry_at(storage, "/b.sh")
    assert over["mime_type"] == MIME
    same = Confirm()
    assert (await storage.copy(operations=pair("/a.md", "/b.sh"), replace=True, filing=filed())).success
    assert (await storage.copy(operations=pair("/a.md", "/b.sh"), replace=True, filing=filed(confirm=same))).success
    (row,) = await record(storage)
    assert told([row]) == [("written", "file", "/b.sh", 1, 2)]
    assert (row["entry_id"], row["mime_before"], row["executable_before"]) == (
        over["entry_id"],
        over["mime_type"],
        True,
    )
    # The second copy found the body it would write and changed nothing, after its one confirm.
    assert same.calls == 1


async def test_a_delete_records_its_root_alone(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md"), file("/x.md")], parents=True)).success
    root = await entry_at(storage, "/d")
    assert (await storage.delete(paths=[Path("/d"), Path("/x.md")], filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [
        ("deleted", "directory", "/d", root["version"], root["version"] + 1),
        ("deleted", "file", "/x.md", 1, 2),
    ]


async def test_a_restore_of_a_directory_in_place_records_its_root_and_each_member_as_restored_with(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    assert (await storage.write(entries=[file("/d/a.md", "two\n")])).success
    assert (await storage.delete(path=Path("/d"))).success
    deleted = await entry_at(storage, "/d")
    assert (await storage.restore(path=Path("/d"), filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [
        ("restored", "directory", "/d", deleted["version"], deleted["version"] + 1),
        ("restored_with", "file", "/d/a.md", 2, 2),
        ("restored_with", "directory", "/d/e", 1, 1),
        ("restored_with", "file", "/d/e/b.md", 1, 1),
    ]
    assert [row["path_before"] for row in rows] == [None] * 4
    assert [row["what"] for row in rows if row["entry_id"] == deleted["entry_id"]] == ["restored"]


async def test_a_restore_of_a_member_directory_records_only_the_entries_it_brought_back(
    storage: DatabaseStorage,
) -> None:
    made = [file("/d/a.md"), file("/d/e/b.md"), file("/d/e/f/c.md"), file("/d/e2/x.md")]
    assert (await storage.write(entries=made, parents=True)).success
    assert (await storage.delete(path=Path("/d"))).success
    assert (await storage.mkdir(path=Path("/d"))).success
    assert (await storage.restore(path=Path("/d/e"), filing=filed())).success
    rows = await record(storage)
    assert [(row["what"], row["path"]) for row in rows] == [
        ("restored", "/d/e"),
        ("restored_with", "/d/e/b.md"),
        ("restored_with", "/d/e/f"),
        ("restored_with", "/d/e/f/c.md"),
    ]
    assert {(row["version_before"], row["version_after"]) for row in rows[1:]} == {(1, 1)}
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        live = select(entry.c.path).where(entry.c.deleted_at.is_(None), entry.c.path.like("/d/%"))
        assert sorted((await session.execute(live)).scalars()) == [row["path"] for row in rows]


async def test_a_restore_with_to_records_the_path_before_and_each_entry_it_moved_as_restored_with(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    assert (await storage.delete(path=Path("/d"))).success
    deleted = await entry_at(storage, "/d")
    assert (await storage.restore(path=Path("/d"), to=Path("/back"), filing=filed())).success
    rows = await record(storage)
    assert told(rows) == [
        ("restored", "directory", "/back", deleted["version"], deleted["version"] + 1),
        ("restored_with", "file", "/back/a.md", 1, 1),
        ("restored_with", "directory", "/back/e", 1, 1),
        ("restored_with", "file", "/back/e/b.md", 1, 1),
    ]
    assert [row["path_before"] for row in rows] == ["/d", None, None, None]


async def test_a_restore_with_parents_records_each_directory_it_made(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/e/b.md")], parents=True)).success
    assert (await storage.delete(path=Path("/d/e/b.md"))).success
    assert (await storage.delete(path=Path("/d"))).success
    assert (await storage.restore(path=Path("/d/e/b.md"), parents=True, filing=filed())).success
    assert told(await record(storage)) == [
        ("made", "directory", "/d", None, 1),
        ("made", "directory", "/d/e", None, 1),
        ("restored", "file", "/d/e/b.md", 2, 3),
    ]


async def test_a_restore_of_many_sets_in_place_reads_their_members_once_a_chunk_of_roots(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = [file(f"/d{n}/a.md") for n in range(5)]
    assert (await storage.write(entries=made, parents=True)).success
    roots = [Path(f"/d{n}") for n in range(5)]
    assert (await storage.delete(paths=roots)).success
    monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 2))
    sent = statements_of(storage)
    assert (await storage.restore(paths=roots, filing=filed())).success
    reads = [sql for sql in sent if sql.startswith("SELECT") and _reads_members(sql)]
    assert len(reads) == 3
    assert [row["what"] for row in await record(storage)] == ["restored"] * 5 + ["restored_with"] * 5


async def test_a_restore_of_a_directory_with_no_filing_reads_no_member(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    assert (await storage.delete(path=Path("/d"))).success
    assert (await storage.mkdir(path=Path("/d"))).success
    sent = statements_of(storage)
    assert (await storage.restore(path=Path("/d/e"))).success
    assert (await storage.delete(path=Path("/d"))).success
    assert (await storage.restore(path=Path("/d"))).success
    assert [sql for sql in sent if sql.startswith(("SELECT", "WITH")) and _reads_members(sql)] == []


async def test_a_restore_of_many_member_directories_reads_their_notes_in_one_statement_a_chunk(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = [file(f"/{top}/e{n:02}/f.md") for top in ("d", "g") for n in range(10)]
    assert (await storage.write(entries=made, parents=True)).success
    assert (await storage.delete(paths=[Path("/d"), Path("/g")])).success
    assert (await storage.mkdir(path=Path("/d"))).success
    assert (await storage.mkdir(path=Path("/g"))).success
    members = [Path(f"/{top}/e{n:02}") for top in ("d", "g") for n in range(10)]
    # Three binds a directory: a budget of 56 cuts the twenty directories of the two sets into reads of 18 and 2.
    monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
    sent = statements_of(storage)
    assert (await storage.restore(paths=members, filing=filed())).success
    reads = [sql for sql in sent if "restored" in sql and sql.startswith("WITH")]
    assert len(reads) == 2
    rows = await record(storage)
    assert [row["path"] for row in rows if row["what"] == "restored"] == [str(member) for member in members]
    assert sorted(row["path"] for row in rows if row["what"] == "restored_with") == [
        f"/{top}/e{n:02}/f.md" for top in ("d", "g") for n in range(10)
    ]
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        live = select(entry.c.path).where(entry.c.deleted_at.is_(None), entry.c.kind == "file")
        assert sorted((await session.execute(live)).scalars()) == sorted(
            row["path"] for row in rows if row["what"] == "restored_with"
        )


async def test_a_destroy_at_a_trash_path_records_every_entry_it_removed(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/e/b.md")], parents=True)).success
    assert (await storage.delete(path=Path("/d"))).success
    deleted = await entry_at(storage, "/d")
    assert (await storage.destroy(path=Path(TRASH + "/d"), filing=filed())).success
    assert told(await record(storage)) == [
        ("destroyed", "directory", "/d", deleted["version"], None),
        ("destroyed", "file", "/d/a.md", 1, None),
        ("destroyed", "directory", "/d/e", 1, None),
        ("destroyed", "file", "/d/e/b.md", 1, None),
    ]
    assert await count(storage, "entry") == 1


async def test_the_retention_pass_records_nothing(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md")])).success
    assert (await storage.delete(path=Path("/a.md"))).success
    assert (await storage.set_trash_days(0)).success
    confirm = Confirm()
    assert (await storage.destroy(path=Path(TRASH), filing=filed(confirm=confirm))).success
    assert await count(storage, "entry") == 1
    assert await record(storage) == []
    assert confirm.calls == 0


async def test_an_edge_made_changed_and_removed_each_record_the_triple_and_the_measures_before(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")])).success
    source, target = await entry_at(storage, "/a.md"), await entry_at(storage, "/b.md")
    first = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", weight=1.0, distance=2.0)
    again = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", weight=3.0, distance=4.0)
    assert (await storage.mkedge(edges=[first], provenance="system", filing=filed(1))).success
    assert (await storage.mkedge(edges=[again], provenance="agent", filing=filed(2))).success
    assert (await storage.rmedge(edges=[again], filing=filed(3))).success
    rows = await record(storage)
    assert [row["what"] for row in rows] == ["edge_made", "edge_changed", "edge_removed"]
    for row in rows:
        assert (row["entry_id"], row["target_id"], row["edge_type"]) == (source["entry_id"], target["entry_id"], "ref")
        assert (row["kind"], row["path"], row["version_before"], row["version_after"]) == ("file", "/a.md", None, None)
    before = [(r["weight_before"], r["distance_before"], r["provenance_before"], r["context_before"]) for r in rows]
    assert before == [(None, None, None, None), (1.0, 2.0, "system", None), (3.0, 4.0, "agent", None)]
    assert (await entry_at(storage, "/a.md"))["version"] == 1


async def test_an_rmedge_naming_one_edge_twice_records_one_row(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")])).success
    edge = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref")
    assert (await storage.mkedge(edges=[edge], provenance="system")).success
    assert (await storage.rmedge(edges=[edge, edge], filing=filed())).success
    assert [row["what"] for row in await record(storage)] == ["edge_removed"]


async def test_an_rmedge_of_an_extracted_edge_records_its_context_and_provenance_before(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")])).success
    source, target = await entry_at(storage, "/a.md"), await entry_at(storage, "/b.md")
    edges = storage._host.tables.edges
    extracted = {"source_id": source["entry_id"], "target_id": target["entry_id"], "edge_type": "links"}
    async with storage._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(edges.insert().values(**extracted, provenance="extracted", context="see [b](b.md)"))
        await session.commit()
    link = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="links")
    assert (await storage.rmedge(edges=[link], filing=filed())).success
    (row,) = await record(storage)
    assert (row["what"], row["provenance_before"], row["context_before"]) == (
        "edge_removed",
        "extracted",
        "see [b](b.md)",
    )


async def test_the_edge_probe_sends_no_more_statements_than_today(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")])).success
    edge = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref")
    sent = statements_of(storage)

    def of_edges() -> list[str]:
        """The first word of each statement sent since the last call that names the edge table."""
        words = [sql.split()[0] for sql in sent if "vfs_edges" in sql]
        del sent[:]
        return words

    assert (await storage.mkedge(edges=[edge])).success
    made = of_edges()
    assert (await storage.rmedge(edges=[edge])).success
    removed = of_edges()
    assert (await storage.mkedge(edges=[edge], filing=filed())).success
    assert of_edges() == made
    assert (await storage.mkedge(edges=[edge], filing=filed())).success
    assert of_edges().count("SELECT") == made.count("SELECT")
    assert (await storage.rmedge(edges=[edge], filing=filed())).success
    assert of_edges() == removed
    assert [row["what"] for row in await record(storage)] == ["edge_made", "edge_changed", "edge_removed"]


async def test_the_notes_of_one_call_are_in_the_order_its_changes_take_effect(storage: DatabaseStorage) -> None:
    async def order(turn: int) -> list[tuple[str, str]]:
        return [(r["what"], r["path"]) for r in await record(storage) if r["turn_number"] == turn]

    assert (await storage.write(entries=[file("/w/x/y/a.md"), file("/w/b.md")], parents=True, filing=filed(1))).success
    assert await order(1) == [
        ("made", "/w"),
        ("made", "/w/b.md"),
        ("made", "/w/x"),
        ("made", "/w/x/y"),
        ("made", "/w/x/y/a.md"),
    ]
    assert (await storage.copy(operations=pair("/w", "/c"), filing=filed(2))).success
    assert await order(2) == [
        ("made", "/c"),
        ("made", "/c/b.md"),
        ("made", "/c/x"),
        ("made", "/c/x/y"),
        ("made", "/c/x/y/a.md"),
    ]
    assert (await storage.delete(path=Path("/w/x"))).success
    assert (await storage.delete(path=Path("/w"))).success
    assert (await storage.restore(path=Path("/w/x"), parents=True, filing=filed(3))).success
    assert await order(3) == [
        ("made", "/w"),
        ("restored", "/w/x"),
        ("restored_with", "/w/x/y"),
        ("restored_with", "/w/x/y/a.md"),
    ]
    assert (await storage.write(entries=[file("/p.md", "p\n"), file("/q.md", "q\n"), file("/r.md", "r\n")])).success
    assert (await storage.move(operations=pair("/p.md", "/q.md"), replace=True, filing=filed(4))).success
    assert await order(4) == [("deleted", "/q.md"), ("moved", "/q.md")]
    assert (await storage.copy(operations=pair("/r.md", "/q.md"), replace=True, filing=filed(5))).success
    assert await order(5) == [("written", "/q.md")]


async def test_the_point_and_the_confirm_come_before_the_body_and_the_rows_before_the_kept_answer_and_the_fence(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = Authority.system()
    assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=system)).success
    assert (await storage.write(entries=[file("/a.md")], authority=ALICE)).success
    sent = statements_of(storage)
    insert_rows = bulk_module.bulk_insert

    async def marking(session: Any, table: Any, rows: Any) -> None:
        # The rows go by COPY on asyncpg, which the statement listener does not see.
        sent.append("ROWS")
        await insert_rows(session, table, rows)

    monkeypatch.setattr(changes_module, "bulk_insert", marking)
    confirm = Confirm(log=sent)
    moved = await storage.move(
        operations=pair("/a.md", "/b.md"), request_key="job-7/step-1", authority=ALICE, filing=filed(confirm=confirm)
    )
    assert moved.success, moved.errors

    def first(*needles: str) -> int:
        return next(n for n, sql in enumerate(sent) if all(needle in sql for needle in needles))

    def last(*needles: str) -> int:
        return max(n for n, sql in enumerate(sent) if all(needle in sql for needle in needles))

    claim = first("INSERT", "vfs_replays ")
    awaited = first("CONFIRM")
    lock_row = first("SELECT", "vfs_lock")
    body = first("UPDATE", "vfs_entries")
    rows = first("ROWS")
    kept = first("INSERT", "vfs_replay_pages")
    fence = last("SELECT", "vfs_principal_revisions")
    assert claim < awaited < lock_row < body < rows < kept < fence
    if storage._host.profile.name == "postgresql":
        assert claim < first("pg_try_advisory_xact_lock_shared") < awaited
    assert confirm.calls == 1


# ---------------------------------------------------------------------------
# No filing, the confirm, and an attempt's notes
# ---------------------------------------------------------------------------


async def test_no_filing_writes_no_row_and_sends_no_statement_to_the_table(storage: DatabaseStorage) -> None:
    assert (await storage.first_touch()).success
    sent = statements_of(storage)
    assert (await storage.write(entries=[file("/d/a.md"), file("/d/b.md")], parents=True)).success
    assert (await storage.write(entries=[file("/d/a.md", "two\n")])).success
    assert (await storage.edit(edits=[EditOperation(old="two", new="2")], path=Path("/d/a.md"))).success
    assert (await storage.chmod(executable=True, path=Path("/d/a.md"))).success
    assert (await storage.mkdir(path=Path("/e"))).success
    assert (await storage.move(operations=pair("/d/a.md", "/e/a.md"))).success
    assert (await storage.copy(operations=pair("/d", "/c"))).success
    edge = Edge(source=Path("/e/a.md"), target=Path("/d/b.md"), edge_type="ref")
    assert (await storage.mkedge(edges=[edge])).success
    assert (await storage.rmedge(edges=[edge])).success
    assert (await storage.delete(path=Path("/d"))).success
    assert (await storage.restore(path=Path("/d"))).success
    assert (await storage.delete(path=Path("/c"))).success
    assert (await storage.destroy(path=Path(TRASH + "/c"))).success
    assert touching(sent) == []
    assert [sql for sql in sent if "advisory_xact_lock_shared" in sql] == []
    assert await record(storage) == []


async def test_a_change_whose_confirm_answers_not_found_leaves_no_row_and_no_change_and_answers_not_found(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.md")])).success
    gone = classified(ErrorKind.not_found, detail="the session is not stored")
    result = await storage.write(entries=[file("/a.md", "two\n")], filing=filed(confirm=Confirm(gone)))
    assert not result.success
    assert [error.kind for error in result.errors] == [ErrorKind.not_found]
    assert (await entry_at(storage, "/a.md"))["version"] == 1
    assert await record(storage) == []


async def test_a_change_whose_confirm_answers_unavailable_leaves_no_row_and_no_change(
    storage: DatabaseStorage,
) -> None:
    away = classified(ErrorKind.unavailable, detail="the kernel store did not answer", retryable=True)
    result = await storage.mkdir(path=Path("/d"), filing=filed(confirm=Confirm(away)))
    assert [(error.kind, error.retryable) for error in result.errors] == [(ErrorKind.unavailable, True)]
    assert await count(storage, "entry") == 1
    assert await record(storage) == []


async def test_a_change_whose_try_is_refused_waits_at_the_point_and_confirms_a_second_time(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the order after a refused try: the wait for the point, then a second confirm, then the body."""
    log: list[str] = []

    async def refused_try(_self: EngineHost, _connection: object, _key: int) -> bool:
        log.append("TRY")
        return False

    async def waited(_self: EngineHost, _connection: object, _key: int) -> None:
        log.append("WAIT")

    monkeypatch.setattr(EngineHost, "try_shared_point", refused_try)
    monkeypatch.setattr(EngineHost, "shared_point", waited)
    confirm = Confirm(log=log)
    assert (await storage.write(entries=[file("/a.md")], filing=filed(confirm=confirm))).success
    assert log == ["TRY", "CONFIRM", "WAIT", "CONFIRM"]
    assert [(row["what"], row["path"]) for row in await record(storage)] == [("made", "/a.md")]

    log.clear()
    gone = classified(ErrorKind.not_found, detail="the session is not stored")
    ended = await storage.write(entries=[file("/b.md")], filing=filed(confirm=Confirm(None, gone, log=log)))
    assert [error.kind for error in ended.errors] == [ErrorKind.not_found]
    assert log == ["TRY", "CONFIRM", "WAIT", "CONFIRM"]
    assert [row["path"] for row in await record(storage)] == ["/a.md"]


async def test_a_change_refused_by_its_confirm_sends_no_statement_of_its_body(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")])).success
    gone = classified(ErrorKind.not_found, detail="the session is not stored")
    sent = statements_of(storage)
    refused = await storage.move(operations=pair("/a.md", "/c.md"), filing=filed(confirm=Confirm(gone)))
    assert not refused.success
    point = ["SELECT"] if storage._host.profile.name == "postgresql" else []
    assert sent.verbs() == point
    assert [sql for sql in sent if "vfs_lock" in sql or "vfs_entries" in sql] == []


async def test_a_change_that_fails_after_its_notes_leaves_no_row_and_no_change(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await storage.write(entries=[file("/a.md")])).success

    async def fall(*args: object, **kwargs: object) -> None:
        raise OSError("the connection fell after the rows were written")

    inserted: list[int] = []
    insert_rows = bulk_module.bulk_insert

    async def counting(session: Any, table: Any, rows: Any) -> None:
        if table.name == "vfs_session_changes":
            inserted.append(len(rows))
        await insert_rows(session, table, rows)

    monkeypatch.setattr(changes_module, "bulk_insert", counting)
    monkeypatch.setattr(authorized_module, "hold_postures", fall)
    result = await storage.write(entries=[file("/a.md", "two\n")], filing=filed())
    assert not result.success
    assert inserted == [1]
    assert (await entry_at(storage, "/a.md"))["version"] == 1
    assert await record(storage) == []


async def test_an_attempt_that_is_retried_confirms_again_and_writes_its_rows_once(storage: DatabaseStorage) -> None:
    confirm = Confirm()
    tries: list[int] = []

    async def rival() -> None:
        tries.append(1)
        if len(tries) == 1:
            raise StaleSnapshot("a rival committed inside the window")

    with installed("write:before-apply", rival):
        assert (await storage.write(entries=[file("/a.md")], filing=filed(confirm=confirm))).success
    assert (len(tries), confirm.calls) == (2, 2)
    assert told(await record(storage)) == [("made", "file", "/a.md", None, 1)]


async def test_a_keyed_call_sent_again_writes_no_second_row(storage: DatabaseStorage) -> None:
    confirm = Confirm()

    def send() -> Any:
        return storage.write(
            entries=[file("/a.md")], request_key="job-7/step-1", authority=ALICE, filing=filed(confirm=confirm)
        )

    system = Authority.system()
    assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=system)).success
    first = await send()
    again = await send()
    assert first.success and again.success
    assert told(await record(storage)) == [("made", "file", "/a.md", None, 1)]
    # The resend is answered from the kept answer before its body, so it takes no point and sends no confirm.
    assert confirm.calls == 1


@pytest.mark.slow
async def test_ten_thousand_files_are_recorded_in_the_pages_the_budget_cuts_with_one_point_and_one_confirm(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages: list[int] = []
    insert_rows = bulk_module.bulk_insert

    async def counting(session: Any, table: Any, rows: Any) -> None:
        pages.append(len(rows))
        await insert_rows(session, table, rows)

    monkeypatch.setattr(changes_module, "bulk_insert", counting)
    assert (await storage.first_touch()).success
    confirm = Confirm()
    sent = statements_of(storage)
    entries = [file(f"/f{i:05}.md", f"{i}\n") for i in range(10_000)]
    assert (await storage.write(entries=entries, filing=filed(confirm=confirm))).success
    assert (pages, confirm.calls) == ([10_000], 1)
    assert await count(storage) == 10_000
    points = [sql for sql in sent if "advisory_xact_lock_shared" in sql]
    assert len(points) == (1 if storage._host.profile.name == "postgresql" else 0)
    dialect = storage._host.engine.dialect
    per_page = rows_per_statement(dialect.insertmanyvalues_max_parameters, [dict.fromkeys(map(str, range(19)))])
    assert per_page == 1_721
    inserts = [sql for sql in touching(sent) if sql.startswith("INSERT")]
    if dialect.name == "sqlite":
        # One 19-bind statement, handed to the driver's executemany a page at a time.
        assert len(inserts) == 6
        assert {sql.count("?") for sql in inserts} == {19}
    else:
        # The rows go by binary COPY on asyncpg, which sends no INSERT.
        assert inserts == []


# ---------------------------------------------------------------------------
# The read
# ---------------------------------------------------------------------------


async def fill(storage: DatabaseStorage, rows: list[tuple[str, int]]) -> None:
    """Write one ``made`` row for each ``(life, turn)`` of *rows*, in order, straight into the table."""
    table = storage._host.tables.session_changes
    assert (await storage.first_touch()).success
    made = [
        {"life": life, "turn_number": turn, "what": "made", "kind": "file", "entry_id": "0" * 26, "path": f"/f{n}"}
        for n, (life, turn) in enumerate(rows)
    ]
    async with storage._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        for start in range(0, len(made), 1_000):
            await session.execute(table.insert(), made[start : start + 1_000])
        await session.commit()


async def test_a_page_is_newest_first_by_turn_and_then_by_id_and_the_cursor_takes_up_where_it_ended(
    storage: DatabaseStorage,
) -> None:
    await fill(storage, [(LIFE, 1), (LIFE, 2), (LIFE, 1), (LIFE, 2), (LIFE, 3)])
    first = await read_page(storage, life=LIFE, from_turn=0, limit=2)
    assert [(row.turn_number, row.path) for row in first.rows] == [(3, "/f4"), (2, "/f3")]
    assert first.cursor == ChangeCursor(2, first.rows[-1].id)
    second = await read_page(storage, life=LIFE, from_turn=0, after=first.cursor, limit=2)
    assert [(row.turn_number, row.path) for row in second.rows] == [(2, "/f1"), (1, "/f2")]
    last = await read_page(storage, life=LIFE, from_turn=0, after=second.cursor, limit=2)
    assert [(row.turn_number, row.path) for row in last.rows] == [(1, "/f0")]
    assert last.cursor is None
    whole = await read_page(storage, life=LIFE, from_turn=0, limit=5)
    assert (len(whole.rows), whole.cursor) == (5, None)
    assert whole.rows[0]._fields[0] == "id"
    assert "life" not in whole.rows[0]._fields


async def test_a_read_from_turn_n_holds_no_row_of_an_older_turn(storage: DatabaseStorage) -> None:
    await fill(storage, [(LIFE, 1), (LIFE, 2), (LIFE, 3), (LIFE, 2)])
    page = await read_page(storage, life=LIFE, from_turn=2)
    assert [row.turn_number for row in page.rows] == [3, 2, 2]
    assert (await read_page(storage, life=LIFE, from_turn=4)).rows == ()


@pytest.mark.parametrize("env_var", [SQLITE_ONLY])
async def test_a_bad_limit_and_a_negative_turn_raise(env_var: None, tmp_path: pathlib.Path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        for limit in (0, -1, CHANGES_PAGE_MAX + 1):
            with pytest.raises(ValueError, match="limit"):
                await read_page(storage, life=LIFE, from_turn=0, limit=limit)
        with pytest.raises(ValueError, match="from_turn"):
            await read_page(storage, life=LIFE, from_turn=-1)
        assert (await read_page(storage, life=LIFE, from_turn=0, limit=CHANGES_PAGE_MAX)).rows == ()
    finally:
        await storage.close()


async def test_a_read_returns_no_row_of_another_life(storage: DatabaseStorage) -> None:
    # Two lives of one name, the old and the new: the record never names the name, so neither reads the other's.
    assert (await storage.write(entries=[file("/old.md")], filing=filed(1, life=LIFE))).success
    assert (await storage.write(entries=[file("/new.md")], filing=filed(1, life=OTHER))).success
    old = await read_page(storage, life=LIFE, from_turn=0)
    new = await read_page(storage, life=OTHER, from_turn=0)
    assert [row.path for row in old.rows] == ["/old.md"]
    assert [row.path for row in new.rows] == ["/new.md"]
    assert (await read_page(storage, life=THIRD, from_turn=0)).rows == ()


@pytest.mark.slow
async def test_the_read_is_one_statement_whatever_the_life_holds(storage: DatabaseStorage) -> None:
    await fill(storage, [(LIFE, n // 100) for n in range(500)] + [(OTHER, n // 100) for n in range(50_000)])
    sent = statements_of(storage)
    small = await read_page(storage, life=LIFE, from_turn=0, limit=100)
    large = await read_page(storage, life=OTHER, from_turn=0, limit=100)
    assert (len(small.rows), len(large.rows)) == (100, 100)
    assert sent.verbs() == ["SELECT", "SELECT"]
    assert len(touching(sent)) == 2


async def test_the_page_read_plans_no_temporary_b_tree(tmp_path: pathlib.Path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await fill(storage, [(LIFE, n // 10) for n in range(300)] + [(OTHER, n // 10) for n in range(300)])
        table = storage._host.tables.session_changes
        for after in (None, ChangeCursor(20, 150)):
            statement = page_statement(table, SQLITE, life=LIFE, from_turn=3, after=after, limit=50)
            compiled = str(statement.compile(storage._host.engine.sync_engine, compile_kwargs={"literal_binds": True}))
            async with storage._host.session_factory() as session:
                plan = [row[3] for row in await session.execute(text("EXPLAIN QUERY PLAN " + compiled))]
            assert len(plan) == 1, plan
            assert "USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>?" in plan[0], plan
            assert not [step for step in plan if "TEMP B-TREE" in step]
    finally:
        await storage.close()


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_the_page_read_walks_the_life_index_backward(env_var: str) -> None:
    async with server_storage(env_var) as storage:
        await fill(storage, [(LIFE, n // 10) for n in range(3_000)] + [(OTHER, n // 10) for n in range(3_000)])
        table = storage._host.tables.session_changes
        statement = page_statement(table, POSTGRESQL, life=LIFE, from_turn=3, after=ChangeCursor(200, 150), limit=50)
        compiled = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
        async with storage._host.session_factory() as session:
            await session.execute(text(f"ANALYZE {table.fullname}"))
            plan = "\n".join(row[0] for row in await session.execute(text("EXPLAIN " + compiled)))
        assert "Index Scan Backward using ix_vfs_session_changes_life" in plan, plan
        assert "ROW(turn_number, id) < ROW(200, 150)" in plan, plan
        assert "Sort" not in plan and "Filter" not in plan, plan


# ---------------------------------------------------------------------------
# The ending
# ---------------------------------------------------------------------------


async def test_an_ending_removes_each_life_in_chunks_and_leaves_every_other_life(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(changes_module, "END_CHUNK", 100)
    third = THIRD
    await fill(storage, [(LIFE, n // 10) for n in range(250)] + [(OTHER, 1)] * 100 + [(third, 2)] * 7)
    sent = statements_of(storage)
    assert await storage.end_session_changes([LIFE, OTHER]) == {}
    # 250 rows are three chunks; 100 rows are a full chunk and then an empty one.
    assert len([sql for sql in sent if sql.startswith("DELETE")]) == 3 + 2
    assert [row["life"] for row in await record(storage)] == [third] * 7


async def test_an_ending_of_a_life_with_no_row_is_one_transaction_of_two_statements(
    storage: DatabaseStorage,
) -> None:
    await fill(storage, [(OTHER, 1)])
    sent = statements_of(storage)
    assert await storage.end_session_changes([LIFE]) == {}
    point = ["SELECT"] if storage._host.profile.name == "postgresql" else []
    assert sent.verbs() == [*point, "DELETE"]
    if point:
        assert "pg_advisory_xact_lock(" in sent[[sql.startswith("SELECT") for sql in sent].index(True)]
    assert len([sql for sql in sent if sql.startswith("COMMIT")]) <= 1
    assert await count(storage) == 1


async def test_an_ending_answers_the_lives_whose_transaction_failed(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await fill(storage, [(LIFE, 1), (OTHER, 1)])
    build = changes_module.ending_statement

    def failing(table: Any, life: str, chunk: int) -> Any:
        if life == OTHER:
            raise OSError("the connection fell")
        return build(table, life, chunk)

    monkeypatch.setattr(changes_module, "ending_statement", failing)
    left = await storage.end_session_changes([OTHER, LIFE])
    assert {life: error.kind for life, error in left.items()} == {OTHER: ErrorKind.unavailable}
    assert [row["life"] for row in await record(storage)] == [OTHER]


async def test_an_ending_on_a_mount_that_is_not_ready_answers_every_life_after_one_first_touch(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    fact = classified(ErrorKind.schema_mismatch, detail="the mount is of another format")
    touches: list[int] = []

    async def unready() -> ResultError:
        touches.append(1)
        return fact

    monkeypatch.setattr(storage._host, "ensure_ready", unready)
    assert await storage.end_session_changes([LIFE, OTHER, THIRD, LIFE]) == dict.fromkeys([LIFE, OTHER, THIRD], fact)
    assert len(touches) == 1


async def test_a_mount_that_cannot_be_read_answers_its_fact_in_place_of_a_page(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await fill(storage, [(LIFE, 1)])

    def failing(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("the connection fell")

    with monkeypatch.context() as patched:
        patched.setattr(DatabaseStorage, "_rows", failing)
        fell = await storage.session_changes(life=LIFE, from_turn=0)
    assert isinstance(fell, ResultError) and fell.kind is ErrorKind.unavailable

    async def unready(_self: EngineHost) -> ResultError:
        return classified(ErrorKind.unavailable, detail="the stored format is not this build's")

    monkeypatch.setattr(EngineHost, "ensure_ready", unready)
    refused = await storage.session_changes(life=LIFE, from_turn=0)
    assert isinstance(refused, ResultError) and "the stored format is not this build's" in refused.message


async def test_an_ending_chunk_runs_with_the_topology_options_and_never_the_op_pin(
    storage: DatabaseStorage,
) -> None:
    await fill(storage, [(LIFE, 1)])
    levels: list[object] = []
    sync_engine = storage._host.engine.sync_engine

    def read(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if statement.startswith("DELETE"):
            levels.append(conn.get_execution_options().get("isolation_level"))

    event.listen(sync_engine, "before_cursor_execute", read)
    try:
        assert await storage.end_session_changes([LIFE]) == {}
    finally:
        event.remove(sync_engine, "before_cursor_execute", read)
    expected = "READ COMMITTED" if storage._host.profile.name == "postgresql" else None
    assert levels == [expected]


async def test_an_ending_stops_on_the_rowcount_where_it_is_sane_and_on_a_probe_for_a_row_elsewhere(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(changes_module, "END_CHUNK", 100)
    await fill(storage, [(LIFE, 1)] * 150 + [(OTHER, 1)] * 150)
    sent = statements_of(storage)
    assert await storage.end_session_changes([LIFE]) == {}
    sane = list(sent)
    assert len([sql for sql in sane if sql.startswith("DELETE")]) == 2
    assert [sql for sql in sane if sql.startswith("SELECT") and "vfs_session_changes" in sql] == []
    del sent[:]
    monkeypatch.setattr(storage._host.engine.dialect, "supports_sane_rowcount", False)
    assert await storage.end_session_changes([OTHER]) == {}
    assert len([sql for sql in sent if sql.startswith("DELETE")]) == 2
    probes = [sql for sql in sent if sql.startswith("SELECT") and "vfs_session_changes" in sql]
    assert len(probes) == 2
    assert await count(storage) == 0


async def test_a_destroyed_entry_keeps_its_rows_until_its_life_is_ended(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/a.md")], filing=filed(1))).success
    assert (await storage.delete(path=Path("/a.md"), filing=filed(2))).success
    assert (await storage.destroy(path=Path(TRASH + "/a.md"))).success
    assert await count(storage, "entry") == 1
    assert [row["what"] for row in await record(storage)] == ["made", "deleted"]
    assert await storage.end_session_changes([LIFE]) == {}
    assert await record(storage) == []


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_the_ending_reads_the_life_index_under_its_limit(env_var: str) -> None:
    async with server_storage(env_var) as storage:
        await fill(storage, [(LIFE, n // 10) for n in range(3_000)] + [(OTHER, n // 10) for n in range(3_000)])
        table = storage._host.tables.session_changes
        statement = ending_statement(table, LIFE, 100)
        compiled = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
        async with storage._host.session_factory() as session:
            await session.execute(text(f"ANALYZE {table.fullname}"))
            plan = "\n".join(row[0] for row in await session.execute(text("EXPLAIN " + compiled)))
        # The chunk's own read is the life's index under the limit, with no sort; the delete then goes by id.
        limited = plan[plan.index("Limit") :]
        assert "Index Only Scan using ix_vfs_session_changes_life" in limited, plan
        assert "Sort" not in plan and "Seq Scan" not in limited, plan


async def test_an_ending_after_a_confirmed_change_removes_its_rows_and_a_change_after_the_ending_is_refused(
    storage: DatabaseStorage,
) -> None:
    """The session's row is closed between the two, so the confirm of the later change reads no life."""
    life = str(ULID()).lower()
    closed = Confirm()
    assert (await storage.write(entries=[file("/a.md")], filing=filed(life=life, confirm=closed))).success
    assert len(await record(storage, life=life)) == 1

    closed.answers = [classified(ErrorKind.not_found, detail="the session is not stored")]
    assert await storage.end_session_changes([life]) == {}
    late = await storage.write(entries=[file("/b.md")], filing=filed(life=life, confirm=closed))

    assert [error.kind for error in late.errors] == [ErrorKind.not_found]
    assert await record(storage, life=life) == []
    assert not (await storage.stat(paths=[Path("/b.md")])).success


# ---------------------------------------------------------------------------
# The life's point, on the engine that has one
# ---------------------------------------------------------------------------

WAITERS = text(
    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
    " AND ((classid::bigint << 32) | objid::bigint) = :key"
)


async def waiters(storage: DatabaseStorage, life: str) -> int:
    """How many transactions wait for *life*'s point now, read from ``pg_locks``."""
    key = advisory_key(LIFE_POINT + life)
    async with storage._host.engine.connect() as connection:
        return (await connection.execute(WAITERS, {"key": key})).scalar_one()


async def waiting(storage: DatabaseStorage, life: str, many: int = 1) -> None:
    """Return once *many* transactions wait for *life*'s point; the turns are a hang guard and no measure."""
    for _ in range(600):
        if await waiters(storage, life) >= many:
            return
        await asyncio.sleep(0.05)
    pytest.fail(f"{many} waiters for the life's point were never seen")


class _Held(NamedTuple):
    change: asyncio.Task[Any]
    ending: asyncio.Task[Any]
    gate: Gate


@contextlib.asynccontextmanager
async def an_ending_behind_a_change(storage: DatabaseStorage, life: str) -> AsyncGenerator[_Held]:
    """A change of *life* held in its body after its confirm, and an ending of *life* waiting for its point."""
    gate = Gate()
    with installed("write:before-apply", gate):
        change = asyncio.create_task(storage.write(entries=[file("/held.md")], filing=filed(life=life)))
        ending: asyncio.Task[Any] | None = None
        try:
            await asyncio.wait_for(gate.reached.wait(), timeout=30)
            ending = asyncio.create_task(storage.end_session_changes([life]))
            await waiting(storage, life)
            yield _Held(change, ending, gate)
        finally:
            gate.open()
            await asyncio.wait_for(asyncio.gather(change, *([ending] if ending else [])), timeout=60)


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_an_ending_waits_for_a_change_that_holds_the_lifes_point_and_then_removes_its_rows(
    env_var: str,
) -> None:
    """Guards an ending at the op pin, whose snapshot is taken before its wait and misses the change's rows."""
    life = str(ULID()).lower()
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        async with an_ending_behind_a_change(storage, life) as held:
            assert not held.ending.done() and not held.change.done()
            held.gate.open()
            assert (await held.change).success
            assert await held.ending == {}
        assert await record(storage, life=life) == []
        assert (await storage.stat(paths=[Path("/held.md")])).success


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_change_of_a_life_being_ended_is_refused_at_once_by_its_try_and_never_waits(env_var: str) -> None:
    life = str(ULID()).lower()
    gone = Confirm(classified(ErrorKind.not_found, detail="the session is not stored"))
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        async with an_ending_behind_a_change(storage, life) as held:
            sent = statements_of(storage)
            refused = await storage.write(entries=[file("/late.md")], filing=filed(life=life, confirm=gone))

            assert [error.kind for error in refused.errors] == [ErrorKind.not_found]
            assert gone.calls == 1 and not held.ending.done()
            assert [sql for sql in sent if "pg_advisory_xact_lock_shared" in sql] == []
            assert len([sql for sql in sent if "pg_try_advisory_xact_lock_shared" in sql]) == 1
            assert await waiters(storage, life) == 1
        assert await record(storage, life=life) == []
        assert not (await storage.stat(paths=[Path("/late.md")])).success


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_change_whose_try_is_refused_and_whose_life_stands_waits_for_the_point_and_confirms_again(
    env_var: str,
) -> None:
    """Two lives whose keys meet: the second's confirm reads its life, so it waits and is not refused."""
    life = str(ULID()).lower()
    stands = Confirm()
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        async with an_ending_behind_a_change(storage, life) as held:
            second = asyncio.create_task(
                storage.write(entries=[file("/second.md")], filing=filed(7, life=life, confirm=stands))
            )
            await waiting(storage, life, many=2)
            assert stands.calls == 1 and not second.done() and not held.ending.done()
            held.gate.open()
            assert (await asyncio.wait_for(second, timeout=60)).success
        assert stands.calls == 2
        assert [(row["turn_number"], row["path"]) for row in await record(storage, life=life)] == [(7, "/second.md")]


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_change_of_another_life_does_not_wait_on_an_ending(env_var: str) -> None:
    life, other = (str(ULID()).lower() for _ in range(2))
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        async with an_ending_behind_a_change(storage, life) as held:
            written = await storage.write(entries=[file("/other.md")], filing=filed(life=other))

            assert written.success and not held.ending.done()
            assert [row["path"] for row in await record(storage, life=other)] == ["/other.md"]


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_change_waiting_for_its_lifes_point_holds_no_lock_row(env_var: str) -> None:
    """Guards the point asked after the body's lock row, which would stall every serialized verb on the mount."""
    life = str(ULID()).lower()
    stands = Confirm()
    async with server_storage(env_var) as storage:
        assert (await storage.write(entries=[file("/a.md"), file("/c.md")])).success
        async with storage._host.engine.connect() as holder:
            await holder.execute(select(func.pg_advisory_xact_lock(advisory_key(LIFE_POINT + life))))
            change = asyncio.create_task(
                storage.move(operations=pair("/a.md", "/b.md"), filing=filed(life=life, confirm=stands))
            )
            try:
                await waiting(storage, life)
                others = await storage.move(operations=pair("/c.md", "/d.md"))
                assert others.success and not change.done() and stands.calls == 1
            finally:
                await holder.rollback()
                moved = await asyncio.wait_for(change, timeout=60)
        assert moved.success and stands.calls == 2


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_read_of_a_page_waits_on_no_change_and_no_ending(env_var: str) -> None:
    life = str(ULID()).lower()
    async with server_storage(env_var) as storage:
        assert (await storage.write(entries=[file("/a.md")], filing=filed(life=life))).success
        async with an_ending_behind_a_change(storage, life) as held:
            page = await read_page(storage, life=life, from_turn=0, after=None, limit=10)

            assert [row.path for row in page.rows] == ["/a.md"]
            assert not held.ending.done() and not held.change.done()


@pytest.mark.slow
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_ten_thousand_rows_go_by_copy_and_no_insert(env_var: str) -> None:
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        sent = statements_of(storage)
        entries = [file(f"/f{i:05}.md", f"{i}\n") for i in range(10_000)]

        assert (await storage.write(entries=entries, filing=filed())).success

        assert [sql for sql in touching(sent) if sql.startswith("INSERT")] == []
        assert await count(storage) == 10_000


# ---------------------------------------------------------------------------
# A member directory's read, on the index of a set's rows by path
# ---------------------------------------------------------------------------


async def planted_sets(storage: DatabaseStorage) -> list[RowMapping]:
    """One deleted set of 2,000 files in 200 member directories beside 200 small sets; the big set's directories.

    The table is analyzed, so a plan read from it is the one a mount with statistics is served.
    """
    big = [file(f"/big/d{d:03}/f{n}.md") for d in range(200) for n in range(10)]
    small = [file(f"/s{d:03}/f{n}.md") for d in range(200) for n in range(4)]
    assert (await storage.write(entries=big + small, parents=True)).success
    assert (await storage.delete(paths=[Path("/big"), *(Path(f"/s{d:03}") for d in range(200))])).success
    entry = storage._host.tables.entry
    members = select(entry.c.trash_root_id, entry.c.path).where(
        entry.c.kind == "directory", entry.c.path.like("/big/d%"), entry.c.deleted_at.is_not(None)
    )
    async with storage._host.session_factory() as session:
        await session.execute(text(f"ANALYZE {entry.fullname}"))
        await session.commit()
        dirs = list((await session.execute(members.order_by(entry.c.path))).mappings())
    assert len(dirs) == 200 and len({row["trash_root_id"] for row in dirs}) == 1
    return dirs


async def plan_as_sent(storage: DatabaseStorage, send: Callable[[AsyncSession], Awaitable[object]]) -> list[str]:
    """The engine's plan for the one statement of ``vfs_entries`` that *send* sends, with the binds it was sent.

    The statement is explained inside the transaction that sent it, which is then rolled back.
    """
    seen: list[tuple[str, Any]] = []

    def record(_conn: Any, _cursor: Any, statement: str, parameters: Any, _context: Any, executemany: bool) -> None:
        if "vfs_entries" in statement:
            seen.append((statement, parameters[0] if executemany else parameters))

    engine = storage._host.engine.sync_engine
    explain = "EXPLAIN QUERY PLAN " if engine.dialect.name == "sqlite" else "EXPLAIN "
    async with storage._host.session_factory() as session:
        event.listen(engine, "before_cursor_execute", record)
        try:
            await send(session)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        [(statement, binds)] = seen
        connection = await session.connection()
        steps = [str(row[-1]) for row in await connection.exec_driver_sql(explain + statement, binds)]
        await session.rollback()
    return steps


async def test_a_member_directorys_read_is_a_range_of_the_trash_root_path_index(tmp_path: pathlib.Path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        dirs = await planted_sets(storage)
        statement = subtree_members_statement(storage._host.tables.entry, SQLITE, dirs[:3])
        members: list[Any] = []

        async def read(session: AsyncSession) -> None:
            members.extend(await session.execute(statement))

        plan = await plan_as_sent(storage, read)
        ranged = "USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)"
        assert [step for step in plan if "vfs_entries" in step] == ["SEARCH vfs_entries " + ranged], plan
        assert len(members) == 30
    finally:
        await storage.close()


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_member_directorys_read_is_an_index_scan_of_the_trash_root_path_index(env_var: str) -> None:
    async with server_storage(env_var) as storage:
        dirs = await planted_sets(storage)
        statement = subtree_members_statement(storage._host.tables.entry, POSTGRESQL, dirs[:3])
        members: list[Any] = []

        async def read(session: AsyncSession) -> None:
            members.extend(await session.execute(statement))

        plan = "\n".join(await plan_as_sent(storage, read))
        scan = plan[plan.index("Index Scan using ix_vfs_entries_trash_root_path") :]
        assert "Nested Loop" in plan and "trash_root_id" in scan and "path" in scan, plan
        assert "Seq Scan" not in plan and "BitmapAnd" not in plan, plan
        assert len(members) == 30


async def asked_of_a_planted_set(storage: DatabaseStorage) -> tuple[list[tuple[str, int]], list[tuple[str, str]]]:
    """Three deleted files of the big planted set, and three of its members named by the set and a path."""
    dirs = await planted_sets(storage)
    entry = storage._host.tables.entry
    files = select(entry.c.entry_id).where(entry.c.path.like("/big/d000/%"), entry.c.kind == "file").limit(3)
    async with storage._host.session_factory() as session:
        ids = list((await session.execute(files)).scalars())
    return [(each, 1) for each in ids], [(row["trash_root_id"], row["path"]) for row in dirs[:3]]


async def test_the_row_in_front_is_a_seek_of_the_trashed_path_index_and_a_member_one_of_the_set_index(
    tmp_path: pathlib.Path,
) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries, members = await asked_of_a_planted_set(storage)
        host = storage._host
        plan = await plan_as_sent(storage, lambda session: changes_module.find_rows(session, host, None, entries, []))
        front = "USING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at>?)"
        assert [step for step in plan if "front" in step] == ["SEARCH front " + front], plan
        assert not [step for step in plan if step.startswith("SCAN") and "vfs_entries" in step], plan
        plan = await plan_as_sent(storage, lambda session: changes_module.set_members(session, host, None, members))
        keyed = "USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path=?)"
        assert [step for step in plan if "vfs_entries" in step] == ["SEARCH vfs_entries " + keyed], plan
    finally:
        await storage.close()


async def test_a_member_read_is_a_fenced_lateral_seek_a_pair_where_the_profile_asks_one(
    tmp_path: pathlib.Path,
) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entry = storage._host.tables.entry
        pairs = [("root", "/d/a.md"), ("root", "/d/b.md")]
        fenced = str(changes_module.members_statement(entry, POSTGRESQL, pairs).compile(dialect=postgresql.dialect()))
        assert "JOIN LATERAL" in fenced and "OFFSET" in fenced, fenced
        plain = str(changes_module.members_statement(entry, SQLITE, pairs).compile(dialect=postgresql.dialect()))
        assert "LATERAL" not in plain and "OFFSET" not in plain, plain
    finally:
        await storage.close()


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_the_row_in_front_and_a_member_are_index_scans_on_a_server(env_var: str) -> None:
    async with server_storage(env_var) as storage:
        entries, members = await asked_of_a_planted_set(storage)
        host = storage._host
        found = await plan_as_sent(storage, lambda session: changes_module.find_rows(session, host, None, entries, []))
        plan = "\n".join(found)
        assert "ix_vfs_entries_trashed_path" in plan and "Seq Scan" not in plan, plan
        found = await plan_as_sent(storage, lambda session: changes_module.set_members(session, host, None, members))
        plan = "\n".join(found)
        assert "ix_vfs_entries_trash_root_path" in plan and "Seq Scan" not in plan, plan


# ---------------------------------------------------------------------------
# What a rewind marks and reads
# ---------------------------------------------------------------------------


async def found(
    storage: DatabaseStorage, entries: list[tuple[str, int]], paths: list[str], authority: Authority | None = None
) -> tuple[dict[str, EntryNow], dict[str, PathNow]]:
    """What ``find_entries`` answers on a mount that can be read."""
    answer = await storage.find_entries(entries=entries, paths=paths, authority=authority)
    assert isinstance(answer, tuple), answer
    return answer[0], answer[1]


async def members_of(
    storage: DatabaseStorage, members: list[tuple[str, str]], authority: Authority | None = None
) -> dict[tuple[str, str], str]:
    """The member ``find_entries`` answers for each trash set and path asked."""
    answer = await storage.find_entries(entries=[], paths=[], members=members, authority=authority)
    assert isinstance(answer, tuple), answer
    return dict(answer[2])


async def id_at(storage: DatabaseStorage, path: str) -> str:
    return (await entry_at(storage, path))["entry_id"]


async def live_id_at(storage: DatabaseStorage, path: str) -> str:
    """The id of the live entry at *path*, where deleted rows may stand at it too."""
    entry = storage._host.tables.entry
    live = select(entry.c.entry_id).where(entry.c.path == path, entry.c.deleted_at.is_(None))
    async with storage._host.session_factory() as session:
        return (await session.execute(live)).scalar_one()


async def beneath(storage: DatabaseStorage, entry_id: str, **asked: Any) -> tuple[tuple[Beneath, ...], str | None]:
    """One page of ``entries_beneath`` on a mount that can be read."""
    answer = await storage.entries_beneath(entry_id=entry_id, **asked)
    assert isinstance(answer, tuple), answer
    return answer


async def closed_to_all_but(storage: DatabaseStorage, *grants: tuple[str, str]) -> None:
    """Close the mount to everyone, then grant each named principal ``read_write`` at its path."""
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=None)).success
    for path in sorted({path for path, _ in grants}):
        assert (await storage.mkdir(path=Path(path))).success
    for path, principal in grants:
        assert (await storage.grant(path=Path(path), principal=principal, level="read_write", authority=None)).success


async def test_a_row_written_under_rewind_undoes_carries_its_mark_and_others_carry_null(
    storage: DatabaseStorage,
) -> None:
    assert (await storage.write(entries=[file("/a.md"), file("/b.md")], filing=filed())).success
    marks = MappingProxyType({await id_at(storage, "/a.md"): 1})
    again = [file("/a.md", "two\n"), file("/b.md", "two\n")]
    assert (await storage.write(entries=again, filing=Filing(LIFE, 3, Confirm(), marks))).success
    assert [(row["path"], row["what"], row["undoes"]) for row in await record(storage)] == [
        ("/a.md", "made", None),
        ("/b.md", "made", None),
        ("/a.md", "written", 1),
        ("/b.md", "written", None),
    ]
    page = await read_page(storage, life=LIFE, from_turn=0)
    assert [(row.path, row.undoes) for row in page.rows] == [
        ("/b.md", None),
        ("/a.md", 1),
        ("/b.md", None),
        ("/a.md", None),
    ]
    assert filed().undoes == {}


def test_rewind_undoes_is_reset_after_a_batch_call_that_raises() -> None:
    """Guards a mark that outlives its batch: a later change of the same entry would close a row it did not undo."""
    assert REWIND_UNDOES.get() == {}
    with pytest.raises(RuntimeError), rewind_undoes({"e": 7}):
        assert REWIND_UNDOES.get() == {"e": 7}
        raise RuntimeError
    assert REWIND_UNDOES.get() == {}
    with rewind_undoes({"e": 7}):
        pass
    assert REWIND_UNDOES.get() == {}


async def test_find_entries_answers_a_live_and_a_deleted_entry_with_its_vid_now_and_its_vid_at_the_version_asked(
    storage: DatabaseStorage,
) -> None:
    first = await storage.write(entries=[file("/a.md"), file("/b.md")])
    second = await storage.write(entries=[file("/a.md", "two\n")])
    a, b = await id_at(storage, "/a.md"), await id_at(storage, "/b.md")
    assert (await storage.delete(paths=[Path("/b.md")])).success
    in_trash = (await storage.stat(path=Path(f"{TRASH}/b.md"))).rows[0]
    entries, paths = await found(storage, [(a, 1), (b, 1), ("0" * 26, 1)], [])
    assert set(entries) == {a, b} and paths == {}
    live, deleted = entries[a], entries[b]
    assert (live.entry_id, live.path, live.kind, live.version, live.deleted) == (a, "/a.md", "file", 2, False)
    assert (live.vid, live.before_vid) == (second.rows[0].vid, first.rows[0].vid)
    assert (live.buried_by, live.set_root, live.live_children) == (None, None, 0)
    assert (deleted.path, deleted.kind, deleted.version, deleted.deleted) == ("/b.md", "file", 2, True)
    assert (deleted.vid, deleted.before_vid) == (in_trash.vid, first.rows[1].vid)


async def test_find_entries_names_the_deleted_row_in_front_of_one_at_its_path_counting_rows_the_caller_may_not_list(
    storage: DatabaseStorage,
) -> None:
    ann, bob = Authority.of(Principal("ann")), Authority.of(Principal("bob"))
    await closed_to_all_but(storage, ("/x", "ann"), ("/x", "bob"))
    assert (await storage.write(entries=[file("/x/a.md")], authority=ann)).success
    older = await id_at(storage, "/x/a.md")
    assert (await storage.delete(paths=[Path("/x/a.md")], authority=ann)).success
    entries, _ = await found(storage, [(older, 1)], [], ann)
    assert entries[older].buried_by is None

    assert (await storage.write(entries=[file("/x/a.md")], authority=bob)).success
    newer = await live_id_at(storage, "/x/a.md")
    assert (await storage.delete(paths=[Path("/x/a.md")], authority=bob)).success
    assert (await storage.revoke(path=Path("/x"), principal="ann", authority=None)).success
    entries, _ = await found(storage, [(older, 1), (newer, 1)], [], ann)
    assert set(entries) == {older}
    assert entries[older].buried_by == newer
    entries, _ = await found(storage, [(older, 1), (newer, 1)], [])
    assert (entries[older].buried_by, entries[newer].buried_by) == (newer, None)


async def test_find_entries_names_the_next_deleted_row_in_front_and_not_the_newest(storage: DatabaseStorage) -> None:
    ids: list[str] = []
    for body in ("one\n", "two\n", "three\n"):
        assert (await storage.write(entries=[file("/a.md", body)])).success
        ids.append(await live_id_at(storage, "/a.md"))
        assert (await storage.delete(paths=[Path("/a.md")])).success
    assert (await storage.write(entries=[file("/a.md", "live\n")])).success
    live = await live_id_at(storage, "/a.md")
    entries, _ = await found(storage, [(each, 1) for each in (*ids, live)], [])
    assert [entries[each].buried_by for each in (*ids, live)] == [ids[1], ids[2], None, None]


async def test_find_entries_answers_the_member_of_a_trash_set_at_a_path(storage: DatabaseStorage) -> None:
    ann = Authority.of(Principal("ann"))
    assert (await storage.write(entries=[file("/d/s/c.md"), file("/d/f.md"), file("/e/f.md")], parents=True)).success
    d, s, c, e = [await id_at(storage, path) for path in ("/d", "/d/s", "/d/s/c.md", "/e")]
    assert (await storage.delete(paths=[Path("/d/s/c.md")])).success
    assert (await storage.delete(paths=[Path("/d"), Path("/e")], cascade=True)).success
    assert (await storage.write(entries=[file("/d/s/live.md")], parents=True)).success
    asked = [(d, "/d/s"), (d, "/d/s/c.md"), (d, "/d/s/live.md"), (d, "/e/f.md"), (c, "/d/s/c.md"), ("0" * 26, "/d")]
    assert await members_of(storage, asked) == {(d, "/d/s"): s, (c, "/d/s/c.md"): c}
    assert await members_of(storage, []) == {}
    # A member the caller may not list is answered as absent.
    await closed_to_all_but(storage, ("/e", "ann"))
    assert await members_of(storage, [(d, "/d/s"), (e, "/e/f.md")], ann) == {
        (e, "/e/f.md"): await id_in(storage, e, "/e/f.md")
    }


async def id_in(storage: DatabaseStorage, root: str, path: str) -> str:
    """The id of the row of the trash set *root* at *path*."""
    entry = storage._host.tables.entry
    member = select(entry.c.entry_id).where(entry.c.trash_root_id == root, entry.c.path == path)
    async with storage._host.session_factory() as session:
        return (await session.execute(member)).scalar_one()


async def test_find_entries_answers_a_deleted_rows_set_root(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[file("/d/e/a.md"), file("/lone.md")], parents=True)).success
    d, e, a, lone = [await id_at(storage, path) for path in ("/d", "/d/e", "/d/e/a.md", "/lone.md")]
    assert (await storage.delete(paths=[Path("/d"), Path("/lone.md")], cascade=True)).success
    entries, _ = await found(storage, [(d, 1), (e, 1), (a, 1), (lone, 1)], [])
    assert [entries[key].set_root for key in (d, e, a, lone)] == [d, d, d, lone]
    assert all(entries[key].deleted for key in (d, e, a, lone))


async def test_find_entries_counts_a_directorys_live_children_and_answers_a_path_with_its_live_entry(
    storage: DatabaseStorage,
) -> None:
    made = await storage.write(entries=[file("/d/a.md"), file("/d/b.md"), file("/d/e/c.md")], parents=True)
    assert made.success
    d, e, a = [await id_at(storage, path) for path in ("/d", "/d/e", "/d/a.md")]
    assert (await storage.delete(paths=[Path("/d/b.md")])).success
    entries, paths = await found(storage, [(d, 1), (e, 1), (a, 1)], ["/d/a.md", "/d/b.md", "/d", "/none"])
    assert [entries[key].live_children for key in (d, e, a)] == [2, 1, 0]
    assert set(paths) == {"/d/a.md", "/d/b.md", "/d", "/none"}
    assert (paths["/d/a.md"].entry_id, paths["/d/a.md"].vid) == (a, entries[a].vid)
    assert (paths["/d"].entry_id, paths["/d"].vid) == (d, entries[d].vid)
    assert paths["/d/b.md"] == PathNow("/d/b.md", None, None) and paths["/none"] == PathNow("/none", None, None)


@pytest.mark.slow
async def test_find_entries_sends_four_statements_for_10000_entries_and_as_many_members(
    storage: DatabaseStorage,
) -> None:
    files = [file(f"/big/d{n % 100:02d}/f{n:05d}.md") for n in range(10_000)]
    assert (await storage.write(entries=files, parents=True)).success
    gone = [Path(f"/big/d{n % 100:02d}/f{n:05d}.md") for n in range(0, 10_000, 2)]
    assert (await storage.delete(paths=gone)).success
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(entry.c.entry_id, entry.c.path).where(entry.c.path.like("/big/%")))).all()
    asked = [(row.entry_id, 1) for row in rows]
    assert len(asked) == 10_100
    sent = statements_of(storage)
    entries, paths = await found(storage, asked, [str(path) for path in gone])
    assert len(entries) == 10_100 and len(paths) == 5_000
    assert len([sql for sql in sent if "vfs_entries" in sql]) == 3
    sent.clear()
    by_path = {row.path: row.entry_id for row in rows}
    members = await members_of(storage, [(by_path[str(path)], str(path)) for path in gone])
    assert len(members) == 5_000
    assert len([sql for sql in sent if "vfs_entries" in sql]) == 1
    assert sum(entries[row.entry_id].live_children for row in rows) == 5_000


async def test_find_entries_answers_an_entry_the_caller_may_not_list_as_absent(storage: DatabaseStorage) -> None:
    ann, bob = Authority.of(Principal("ann")), Authority.of(Principal("bob"))
    await closed_to_all_but(storage, ("/ann", "ann"), ("/bob", "bob"))
    assert (await storage.write(entries=[file("/ann/a.md")], authority=ann)).success
    assert (await storage.write(entries=[file("/bob/b.md"), file("/bob/gone.md")], authority=bob)).success
    mine, theirs, gone = [await id_at(storage, path) for path in ("/ann/a.md", "/bob/b.md", "/bob/gone.md")]
    assert (await storage.delete(paths=[Path("/bob/gone.md")], authority=bob)).success
    entries, paths = await found(storage, [(mine, 1), (theirs, 1), (gone, 1)], ["/ann/a.md", "/bob/b.md"], ann)
    assert set(entries) == {mine}
    assert (paths["/ann/a.md"].entry_id, paths["/bob/b.md"].entry_id) == (mine, None)
    entries, paths = await found(storage, [(mine, 1), (theirs, 1), (gone, 1)], ["/bob/b.md"], bob)
    assert set(entries) == {theirs, gone} and paths["/bob/b.md"].entry_id == theirs


async def test_find_entries_answers_the_fact_of_rights_that_cannot_be_resolved(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    fact = classified(ErrorKind.unavailable, detail="the rights could not be read")

    async def unresolved(*_args: Any, **_kwargs: Any) -> ResultError:
        return fact

    monkeypatch.setattr(storage, "_resolution", unresolved)
    ann = Authority.of(Principal("ann"))
    assert await storage.find_entries(entries=[("0" * 26, 1)], paths=(), authority=ann) == fact


async def test_entries_beneath_answers_a_live_directorys_subtree_and_a_deleted_ones_set_one_statement_a_page(
    storage: DatabaseStorage,
) -> None:
    bob = Authority.of(Principal("bob"))
    await closed_to_all_but(storage, ("/d", "bob"))
    inside = [file("/d/a.md"), file("/d/e/b.md"), file("/d/e/f/c.md"), file("/d0.md"), file("/dz/x.md")]
    assert (await storage.write(entries=inside, parents=True, authority=None)).success
    assert (await storage.write(entries=[file("/d/a.md", "two\n")], authority=bob)).success
    d = await id_at(storage, "/d")
    expected = ["/d/a.md", "/d/e", "/d/e/b.md", "/d/e/f", "/d/e/f/c.md"]
    stats = {str(row.path): row.vid for row in (await storage.stat(paths=[Path(path) for path in expected])).rows}

    sent = statements_of(storage)
    first, cursor = await beneath(storage, d, limit=2)
    assert len([sql for sql in sent if "vfs_entries" in sql]) == 2
    second, cursor_two = await beneath(storage, d, after=cursor, limit=2)
    third, end = await beneath(storage, d, after=cursor_two, limit=2)
    assert (cursor, cursor_two, end) == ("/d/e", "/d/e/f", None)
    listed = [*first, *second, *third]
    assert [row.path for row in listed] == expected
    assert [row.kind for row in listed] == ["file", "directory", "file", "directory", "file"]
    assert listed[0].version == 2
    assert {row.path: row.vid for row in listed} == stats
    assert [row.entry_id for row in listed] == [await id_at(storage, path) for path in expected]

    assert (await storage.delete(paths=[Path("/d")], cascade=True)).success
    assert (await storage.write(entries=[file("/d/a.md", "other\n")], parents=True)).success
    in_set, end = await beneath(storage, d)
    assert [row.path for row in in_set] == expected and end is None
    assert [row.entry_id for row in in_set] == [row.entry_id for row in listed]
    assert await beneath(storage, "0" * 26) == ((), None)
