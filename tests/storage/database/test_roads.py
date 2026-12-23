"""The listing statement that settles its own roads, read off its text, and the listing's use of its verdicts.

A server runs the statement and judges its answers in ``test_grants_read.py``. These tests need none: they
hold the shape the answers and the plans rest on, and what a listing does with each verdict a statement
gives it, on every leg, the ones with no server included.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import case, event, literal, null, select
from sqlalchemy.dialects import postgresql
from ulid import ULID

from vfs.authority import Authority, Principal
from vfs.deadline import row_ceiling
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.paths import Path
from vfs.storage.backends.database import listings
from vfs.storage.backends.database.ranges import GrantsRead
from vfs.storage.backends.database.rights import Visibility
from vfs.storage.backends.database.roads import ROAD, Inside, children_with_roads
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GRANTABLE_LEVELS, LEVEL_RANK, GrantLevel

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from sqlalchemy import ColumnElement, Select, Table

    from vfs.storage.backends.database import DatabaseStorage

TABLES = build_vfs_tables()
ENTRY = TABLES.entry
SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
READ = GrantsRead(TABLES.grants, TABLES.principal_closure, "ann", GRANTABLE_LEVELS)

# ---------------------------------------------------------------------------
# What the statement reads
# ---------------------------------------------------------------------------


def test_the_statement_reads_the_children_once_and_the_callers_grants_once() -> None:
    """Guards a second read of the directory or of the grants, which a listing pays on every child."""
    text, _ = _statement()
    assert text.count("vfs_entries.parent_id = ") == 1
    assert text.count("FROM vfs_grants") == 1 and text.count("FROM vfs_principal_closure") == 1
    assert "vfs_grants.path_prefix > " in text and "vfs_grants.path_prefix < " in text
    assert text.rstrip().endswith("ORDER BY kids.road_name") and f"AS {ROAD}" in text


def test_the_statement_returns_the_columns_asked_and_the_verdict_and_binds_no_closed_vocabulary() -> None:
    """Guards bytes a listing pays on every row and every read: a column nobody asked for, a value that never varies.

    A row carries the columns asked and its verdict. The parent is the same on every row, so it comes
    back only when it is asked. A whole listing is sent the directory's two bounds and where a name
    starts in it, the parent's id, and the caller once where the rows it owns are walked and twice
    where its grants are read. The kind and the lowest level are spelled in the text.
    """
    parent = str(ULID())
    stmt = children_with_roads(ENTRY, READ, parent, "/users", [ENTRY.c.path, ENTRY.c.kind], [])
    assert list(stmt.selected_columns.keys()) == ["path", "kind", ROAD]
    compiled = stmt.compile(dialect=postgresql.dialect())
    sent = sorted(map(str, compiled.params.values()))
    assert sent == sorted(["/users/", "/users0", "8", parent, "ann", "ann", "ann"])
    assert "vfs_entries.kind = 'directory' AND vfs_entries.everyone_level < 1" in str(compiled)


@pytest.mark.parametrize("page", [{}, {"after": "u0100", "limit": 101}], ids=["whole", "page"])
def test_every_other_read_of_the_entries_is_a_first_key_or_the_live_row_at_one_path(page: dict[str, Any]) -> None:
    """Guards a read the planner can turn: a liveness term beside a path, or a range with a filter.

    Beside the children, the entries are read under two aliases. One is the first key at or after a point in
    the order of the index its lead names, with nothing else to filter it. The other is the live row at one
    path, through the unique key of the path and the generation. No term asks for a row with no deletion
    time but the one that reads the children. A page of the children reads the entries no other way.
    """
    text, _ = _statement(**page)
    aliases = re.findall(r"FROM vfs_entries AS (\w+)", text)
    assert set(aliases) == {"o", "r"}
    first_keys = re.findall(r"WHERE \(o\.(\w+), o\.path\) >= \(.+\) ORDER BY o\.(\w+), o\.path \n LIMIT 1\)", text)
    assert len(first_keys) == aliases.count("o") and all(lead == ordered for lead, ordered in first_keys)
    assert {lead for lead, _ in first_keys} == {"owner_id", "everyone_level"}
    live_rows = re.findall(r"WHERE r\.path = [\w.]+ AND r\.name_generation = 0\)", text)
    assert len(live_rows) == aliases.count("r")
    assert text.count("deleted_at IS NULL") == 1 and " = ANY" not in text
    assert re.findall(r"(\S+) IN \(", text) == ["vfs_grants.level"]


# ---------------------------------------------------------------------------
# The levels and the bounds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("levels", [GRANTABLE_LEVELS, ("read", "read_write"), ("contribute",)])
def test_the_levels_walked_are_the_ranks_of_the_levels_read(levels: tuple[GrantLevel, ...]) -> None:
    """Guards a level written into the statement: the walks and the hidden test follow the level table."""
    text, values = _statement(levels=levels)
    ranks = sorted(LEVEL_RANK[level] for level in levels)
    assert f"(VALUES {', '.join(f'({rank})' for rank in ranks)}) AS levels (lead)" in text
    assert f"vfs_entries.everyone_level < {ranks[0]} " in text and ranks[0] not in values.values()


@pytest.mark.parametrize(
    ("directory", "bounds"),
    [("/users", ("/users/", "/users0", 8)), ("/", ("/", "0", 2)), ("/a/b0", ("/a/b0/", "/a/b00", 7))],
)
def test_a_directory_is_bound_by_its_slash_and_the_byte_after_it(directory: str, bounds: tuple[str, str, int]) -> None:
    """Guards the bounds of what lies inside a directory, and the root's, which has no stem."""
    inside = Inside.of(directory, ENTRY.c.path.type)
    assert (inside.lo.value, inside.hi.value, inside.start.value) == bounds
    _, values = _statement(directory=directory)
    assert set(bounds) <= set(values.values())


def test_a_page_reads_the_children_after_a_name_and_nothing_past_the_last_child_it_read() -> None:
    """Guards a page that costs the directory: grants read and indexes walked to the directory's end.

    The children are those after the name, the first so many, inside the read that the rest of the
    statement takes them from. The grants and the walks start at the path of the child the page follows
    and stop at the greatest bound among the children read. That is not the last child's: everything
    beneath ``a`` sorts after ``a!`` and all beneath it. A whole listing keeps the directory's bounds.
    The page is sent the name once: the path it starts at is spelled from the directory and that name.
    """
    text, values = _statement(after="u0100", limit=101)
    kids = text[: text.index("granted AS MATERIALIZED")]
    ordered = r"ORDER BY vfs_entries\.parent_id, vfs_entries\.name \n LIMIT"
    (name,) = re.findall(rf"vfs_entries\.name > %\((\w+)\)s {ordered}", kids)
    assert values[name] == "u0100" and list(values.values()).count("u0100") == 1
    assert {"/users/", 101} <= set(values.values()) and not {"/users0", "/users/u0100"} & set(values.values())
    (lo,) = (key for key, value in values.items() if value == "/users/")
    start = f"%({lo})s || %({name})s"
    assert text.count(f"vfs_grants.path_prefix > ({start})") == 1 and text.count(f", {start})") == 2
    last = "(SELECT max(kids.road_path || '0') AS max_1 \nFROM kids)"
    assert text.count(f"vfs_grants.path_prefix < {last}") == 1 and text.count(f"f.path < {last}") == 4
    whole, bounds = _statement()
    assert "max(kids.road_path" not in whole and "vfs_entries.name > " not in whole and "/users0" in bounds.values()
    assert whole.count(" LIMIT ") == text.count(" LIMIT ") - 1


# ---------------------------------------------------------------------------
# What a listing does with the verdicts
# ---------------------------------------------------------------------------


async def test_a_listing_takes_each_verdict_its_statement_gave_and_asks_the_road_check_for_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards the listing's use of a verdict: one ignored, one trusted where the rows do not decide, one asked twice.

    A stand-in gives the verdicts on SQLite, the reverse of the truth where it gives one, so each name
    shown or dropped says who decided it. ``road`` holds a row of ann's and is given false: dropped.
    ``dead`` holds nothing of hers and is given true: shown. ``later`` is given none, so the road check
    is asked for it alone, in the statements after the children, and with every verdict given none
    follows. ``/tmp`` is sealed with a row of ann's inside: given true, it is still left to the road
    check, which knows the seal, because there the rows do not say what the rights are.
    """
    storage = InMemoryStorage()
    try:
        storage.keep_session_folders()
        await _seed(storage)
        with _stand_in(monkeypatch, {"road": False, "dead": True, "tmp": True}) as asked, _sent(storage) as sent:
            listed = await storage.ls(path=Path("/d"), authority=ANN)
        assert [row.path.name for row in listed.rows] == ["dead", "later", "shown"] and asked == [("/d", None, None)]
        assert _after_the_children(sent) > 0
        with _stand_in(monkeypatch, {"road": True, "dead": False, "later": True}), _sent(storage) as sent:
            listed = await storage.ls(path=Path("/d"), authority=ANN)
        assert [row.path.name for row in listed.rows] == ["later", "road", "shown"]
        assert _after_the_children(sent) == 0
        with _stand_in(monkeypatch, {"d": True, "tmp": True}), _sent(storage) as sent:
            listed = await storage.ls(path=Path("/"), authority=ANN)
        assert [row.path.name for row in listed.rows] == ["d"] and _after_the_children(sent) > 0
    finally:
        await storage.close()


async def test_a_page_and_a_capped_listing_take_the_verdicts_of_the_rows_each_read_gave(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards a page or a listing under a row ceiling that asks the road check for what its read settled.

    The stand-in's verdicts are the reverse of the truth, so the names say who decided. Each read of the
    children is asked for the rows after the last name read and for no more than the batch, and a later
    read's verdicts are used as the first's are.
    """
    storage = InMemoryStorage()
    try:
        await _seed(storage)
        with _stand_in(monkeypatch, {"road": False, "dead": True, "later": False}) as asked:
            first = await storage.ls(path=Path("/d"), limit=1, authority=ANN)
            assert [row.path.name for row in first.rows] == ["dead"] and first.next_after is not None
            # One row shown of the two read, so the page reads on from the last name for twice as many.
            assert asked == [("/d", None, 2), ("/d", "later", 4)]
            rest = await storage.ls(path=Path("/d"), after=Path(first.next_after), limit=5, authority=ANN)
            assert [row.path.name for row in rest.rows] == ["shown"] and rest.next_after is None
            assert asked[2:] == [("/d", "dead", 6)]
            del asked[:]
            with row_ceiling(1):
                capped = await storage.ls(path=Path("/d"), authority=ANN)
            assert [row.path.name for row in capped.rows] == ["dead"] and asked == [("/d", None, 64)]
    finally:
        await storage.close()


async def test_several_directories_the_trash_a_tree_and_a_glob_keep_the_road_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards the statement's reach: it is built for one live directory read alone, and for nothing else.

    Several directories share one read, the trash is read by path, whole or a page of it, and a tree and
    a glob read more than one directory's children. Each is answered as it is with no statement to settle roads.
    """
    storage = InMemoryStorage()
    try:
        await _seed(storage)
        assert (await storage.delete(path=Path("/d/road/old"), authority=SYSTEM)).success is True
        calls = {
            "several": lambda: storage.ls(paths=[Path("/d"), Path("/d/shown")], authority=ANN),
            "trash": lambda: storage.ls(path=Path("/.vfs/trash/d/road/old"), authority=ANN),
            "trash page": lambda: storage.ls(path=Path("/.vfs/trash/d/road/old"), limit=5, authority=ANN),
            "tree": lambda: storage.tree(path=Path("/d"), authority=ANN),
            "glob": lambda: storage.glob(patterns=("/d/*",), authority=ANN),
        }
        plain = {name: [str(row.path) for row in (await call()).rows] for name, call in calls.items()}
        assert all(plain.values()), plain
        with _stand_in(monkeypatch, {"road": False, "later": False, "gone.txt": False}) as asked:
            for name, call in calls.items():
                assert [str(row.path) for row in (await call()).rows] == plain[name], name
            assert asked == []
            assert [row.path.name for row in (await storage.ls(path=Path("/d"), authority=ANN)).rows] == ["shown"]
            assert asked == [("/d", None, None)]
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _seed(storage: DatabaseStorage) -> None:
    """``/d`` lists for everyone; of its children ``shown`` is read by everyone and the rest are hidden.

    ann owns a row beneath ``road`` and beneath ``later``, one in a directory beneath ``road`` that a test
    trashes, and one inside ``/tmp``; ``dead`` holds a row of nobody's.
    """
    hers = ["/d/road/in/mine.txt", "/d/road/old/gone.txt", "/d/later/in/mine.txt", "/tmp/bob/s9/hers.txt"]
    entries = [Entry(path=Path(path), content="x", owner_id="ann") for path in hers]
    entries += [Entry(path=Path(path), content="x") for path in ("/d/dead/f.txt", "/d/shown/f.txt")]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    postures: list[tuple[str, GrantLevel]] = [("/", "none"), ("/d", "list"), ("/d/shown", "read")]
    postures += [("/d/road", "none"), ("/d/dead", "none"), ("/d/later", "none")]
    for path, level in postures:
        assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True


@contextmanager
def _stand_in(
    monkeypatch: pytest.MonkeyPatch, verdicts: dict[str, bool]
) -> Generator[list[tuple[str, str | None, int | None]]]:
    """Every listing is given a read, and a statement that names *verdicts* by child name and none for the rest.

    Yields each statement built: its directory, the name it reads after and its limit.
    """
    asked: list[tuple[str, str | None, int | None]] = []

    def statement(
        entry: Table,
        read: GrantsRead,
        parent_id: str,
        directory: str,
        columns: Sequence[ColumnElement[Any]],
        sided: Sequence[ColumnElement[bool]],
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Select[Any]:
        assert read is READ
        asked.append((directory, after, limit))
        verdict = case(*((entry.c.name == name, literal(said)) for name, said in verdicts.items()), else_=null())
        children = select(*columns, verdict.label(ROAD)).where(entry.c.parent_id == parent_id, *sided)
        children = children if after is None else children.where(entry.c.name > after)
        return children.order_by(entry.c.name).limit(limit)

    with monkeypatch.context() as patched:
        patched.setattr(Visibility, "listing_read", lambda self, directory: READ)
        patched.setattr(listings, "children_with_roads", statement)
        yield asked


@contextmanager
def _sent(storage: DatabaseStorage) -> Generator[list[str]]:
    """A list that fills with each statement *storage* sends while the block runs."""
    statements: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        statements.append(statement)

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _after_the_children(sent: Sequence[str]) -> int:
    """How many statements follow the last read of a directory's children: the road checks of a listing."""
    reads = [number for number, statement in enumerate(sent) if "parent_id" in statement]
    return len(sent) - 1 - reads[-1]


def _statement(
    levels: tuple[GrantLevel, ...] = GRANTABLE_LEVELS,
    directory: str = "/users",
    after: str | None = None,
    limit: int | None = None,
) -> tuple[str, dict[str, object]]:
    """The statement for ann's listing of *directory* as a server is sent it, and the values bound to it."""
    read = GrantsRead(TABLES.grants, TABLES.principal_closure, "ann", levels)
    columns, sided = [ENTRY.c.path, ENTRY.c.kind, ENTRY.c.parent_id], [ENTRY.c.deleted_at.is_(None)]
    stmt = children_with_roads(ENTRY, read, str(ULID()), directory, columns, sided, after=after, limit=limit)
    compiled = stmt.compile(dialect=postgresql.dialect())
    return str(compiled), dict(compiled.params)
