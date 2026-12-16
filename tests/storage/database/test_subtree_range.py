"""The subtree predicate: a bytewise key range on the tuned engines, the escaped ``LIKE`` on the floor.

Both forms admit the same rows, so the verbs answer the same on either;
the range is the form a generic plan on Postgres can still seek, so each
subtree statement a verb sends there is read for its index condition.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import _url
from tests.support.server_schemas import server_storage
from vfs.models import Entry
from vfs.paths import Path
from vfs.pattern_matching import ScopeChannel
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import core as core_module
from vfs.storage.backends.database.descent import (
    bound_descendants,
    descendant_binds,
    descendant_filter,
    descendants,
    subtree_filter,
)
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from vfs.storage.backends.database.dialects import DialectProfile

# Each root's own name beside its neighbours that sort just below and above ``root/``.
FILES = (
    "/a/x.txt",
    "/a/b/y.txt",
    "/a/100%_off.txt",
    "/a/back\\slash.txt",
    "/a/café/z.txt",
    "/a-b/z.txt",
    "/a.b/w.txt",
    "/a0/v.txt",
    "/ab/u.txt",
    "/a_/t.txt",
    "/%/s.txt",
    "/café/r.txt",
)
ROOTS = ("/", "/a", "/a/b", "/a-b", "/a_", "/%", "/café", "/a/café", "/missing")
FLOOR = replace(SQLITE, bytewise_keys=False)
GROWN_FILES = 10_000

# A subtree as a range on a path key, or as the floor's pattern, in any dialect's spelling.
_RANGE = re.compile(r"(NOT \()?\S*\.path(?:_prefix)? > \S+ AND \S*\.path(?:_prefix)? < ")
_LIKE = re.compile(r"\.path(?:_prefix)? LIKE ")
_TIME = re.compile(r"\d{4}-\d\d-\d\d[ T][\d:.+]+")


def _sql(predicate: ColumnElement[bool], dialect: Any) -> str:
    return str(predicate.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


async def _stored(storage: DatabaseStorage) -> DatabaseStorage:
    entries = [Entry(path=Path(path), content="x\n") for path in FILES]
    assert (await storage.write(entries=entries, parents=True)).success is True
    return storage


async def _admitted(storage: DatabaseStorage, predicate: ColumnElement[bool], **binds: str) -> list[str]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = await session.execute(select(entry.c.path).where(predicate).order_by(entry.c.path), binds)
        return [row.path for row in rows]


class TestSubtreePredicate:
    @pytest.mark.parametrize("profile", [SQLITE, POSTGRESQL], ids=["sqlite", "postgresql"])
    def test_a_tuned_engine_reads_a_subtree_as_its_key_range(self, profile: DialectProfile) -> None:
        storage = DatabaseStorage(url="sqlite+aiosqlite://")
        entry = storage._host.tables.entry
        sql = _sql(descendant_filter(entry, "/a/b", profile), postgresql.dialect())
        assert sql == "vfs_entries.path > '/a/b/' AND vfs_entries.path < '/a/b0'"

    def test_the_generic_floor_keeps_the_escaped_like(self) -> None:
        entry = DatabaseStorage(url="sqlite+aiosqlite://")._host.tables.entry
        sql = _sql(descendant_filter(entry, "/a_b", GENERIC), sqlite.dialect())
        assert sql == "vfs_entries.path LIKE '/a\\_b/%' ESCAPE '\\'"

    @pytest.mark.parametrize("profile", [SQLITE, GENERIC], ids=["range", "like"])
    def test_the_root_is_every_row_but_itself(self, profile: DialectProfile) -> None:
        entry = DatabaseStorage(url="sqlite+aiosqlite://")._host.tables.entry
        assert _sql(descendant_filter(entry, "/", profile), sqlite.dialect()) == "vfs_entries.path != '/'"

    async def test_the_range_and_the_like_admit_the_same_rows(self, tmp_path: Any) -> None:
        storage = await _stored(DatabaseStorage(url=_url(tmp_path)))
        entry = storage._host.tables.entry
        for root in ROOTS:
            ranged = await _admitted(storage, descendants(entry.c.path, root, SQLITE))
            liked = await _admitted(storage, descendants(entry.c.path, root, GENERIC))
            assert ranged == liked, root
            assert all(path.startswith(root.rstrip("/") + "/") for path in ranged), root
            whole = await _admitted(storage, subtree_filter(entry, root, SQLITE))
            assert whole == sorted([*ranged, root] if root != "/missing" else ranged), root
        assert await _admitted(storage, descendants(entry.c.path, "/a", SQLITE)) == [
            "/a/100%_off.txt",
            "/a/b",
            "/a/b/y.txt",
            "/a/back\\slash.txt",
            "/a/café",
            "/a/café/z.txt",
            "/a/x.txt",
        ]
        await storage.close()

    async def test_a_bound_subtree_takes_two_values_per_root(self, tmp_path: Any) -> None:
        storage = await _stored(DatabaseStorage(url=_url(tmp_path)))
        entry = storage._host.tables.entry
        assert descendant_binds("/a/b", SQLITE) == {"b_lo": "/a/b/", "b_hi": "/a/b0"}
        assert descendant_binds("/a_", GENERIC) == {"b_pattern": "/a\\_/%"}
        for root in ROOTS[1:]:
            expected = await _admitted(storage, descendants(entry.c.path, root, SQLITE))
            for profile in (SQLITE, GENERIC):
                bound = await _admitted(
                    storage, bound_descendants(entry.c.path, profile), **descendant_binds(root, profile)
                )
                assert bound == expected, (root, profile.name)
        await storage.close()


async def _story(storage: DatabaseStorage) -> list[object]:
    """Every verb that reads a subtree, once, each answer in a comparable shape."""

    def paths(result: Any) -> list[str]:
        assert result.success, result.error_message
        return sorted(str(o.path) for o in result.rows)

    await _stored(storage)
    told = [paths(await storage.tree(path=Path("/a")))]
    told.append(paths(await storage.glob(patterns=(), scope=ScopeChannel(roots=(Path("/a"),), arms=("*.txt",)))))
    for path, posture in (("/a/b", "none"), ("/a", "read")):
        set_to = await storage.set_posture(path=Path(path), posture=posture)
        assert set_to.success, set_to.error_message
        told.append(_TIME.sub("", str(set_to)))
    told.append(paths(await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/m"))])))
    told.append(paths(await storage.tree(path=Path("/"))))
    told.append(paths(await storage.delete(path=Path("/m"))))
    told.append(paths(await storage.tree(path=Path("/"))))
    told.append(paths(await storage.restore(path=Path("/m"))))
    told.append(paths(await storage.tree(path=Path("/m"))))
    told.append(paths(await storage.delete(path=Path("/m"))))
    told.append(paths(await storage.destroy(path=Path("/.vfs/trash/m"))))
    told.append(paths(await storage.tree(path=Path("/"))))
    return told


def _recorded(storage: DatabaseStorage) -> list[tuple[str, Any]]:
    """Every statement *storage* sends from here on, with the parameters of its first execution."""
    sent: list[tuple[str, Any]] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        nested = (
            executemany
            and isinstance(parameters, (list, tuple))
            and bool(parameters)
            and isinstance(parameters[0], (list, tuple, dict))
        )
        sent.append((statement, parameters[0] if nested else parameters))

    return sent


def _subtree_patterns(sent: list[tuple[str, Any]]) -> list[str]:
    """The bound subtree patterns sent, ``<root>/%``; a glob's prefilter binds a pattern arm or the bare ``/%``."""
    patterns = (value for _, bound in sent for value in bound or () if isinstance(value, str))
    return [value for value in patterns if value.endswith("/%") and value != "/%"]


class TestSubtreeVerbs:
    async def test_the_verbs_answer_the_same_on_the_floors_like(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("ranged", "liked"):
            (tmp_path / name).mkdir()
        ranged = DatabaseStorage(url=_url(tmp_path / "ranged"))
        ranged_sent = _recorded(ranged)
        answers = await _story(ranged)
        monkeypatch.setattr(core_module, "profile_for", lambda _name: FLOOR)
        liked = DatabaseStorage(url=_url(tmp_path / "liked"))
        liked_sent = _recorded(liked)
        assert await _story(liked) == answers
        assert _subtree_patterns(ranged_sent) == []
        assert len(_subtree_patterns(liked_sent)) >= 6
        await ranged.close()
        await liked.close()


def _literal(value: object) -> str:
    """*value* spelled as a SQL literal, for an ``EXECUTE`` of a statement prepared by hand."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, bytes):
        return f"'\\x{value.hex()}'"
    text = value.isoformat() if isinstance(value, datetime) else str(value)
    return "'" + text.replace("'", "''") + "'"


def _subtree_statements(sent: list[tuple[str, Any]], spelling: re.Pattern[str]) -> list[tuple[str, Any]]:
    """The sent statements that read a subtree in *spelling*, a negated range (the meta exclusion) aside."""
    reads = []
    for statement, parameters in sent:
        found = [match for match in spelling.finditer(statement) if not match.group(0).startswith("NOT (")]
        if found and not statement.startswith(("EXPLAIN", "PREPARE")):
            reads.append((statement, parameters))
    return reads


async def _grown(storage: DatabaseStorage) -> None:
    """Ten thousand files beside the story's, analyzed, so a plan weighs the range against a store of size."""
    entries = [Entry(path=Path(f"/bulk/d{i % 100:02}/f{i:05}.txt"), content="x\n") for i in range(GROWN_FILES)]
    assert (await storage.write(entries=entries, parents=True)).success is True
    tables = storage._host.tables
    async with storage._host.engine.connect() as conn:
        await conn.exec_driver_sql(f"ANALYZE {tables.entry.fullname}, {tables.grants.fullname}")


async def _generic_conditions(storage: DatabaseStorage, reads: list[tuple[str, Any]]) -> list[list[str]]:
    """Each statement's index conditions under a generic plan, with sequential scans priced out."""
    seen: list[list[str]] = []
    async with storage._host.engine.connect() as conn:
        driver = (await conn.get_raw_connection()).driver_connection
        assert driver is not None
        await driver.execute("SET plan_cache_mode = force_generic_plan; SET enable_seqscan = off")
        for number, (statement, parameters) in enumerate(reads):
            await driver.execute(f"PREPARE subtree_{number} AS {statement}")
            values = ", ".join(_literal(value) for value in parameters)
            plan = await driver.fetch(f"EXPLAIN EXECUTE subtree_{number}({values})")
            seen.append([line for (line,) in plan if "Index Cond:" in line])
            await driver.execute(f"DEALLOCATE subtree_{number}")
    return seen


def _seeks_its_range(conditions: list[str]) -> bool:
    return any(re.search(r"path(?:_prefix)?\)?(?:::text)? > .*path(?:_prefix)?\)?(?:::text)? <", c) for c in conditions)


@pytest.mark.slow
@pytest.mark.postgres
class TestPostgresPlan:
    async def test_each_subtree_statement_seeks_the_path_range_under_a_generic_plan(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            sent = _recorded(storage)
            await _story(storage)
            reads = _subtree_statements(sent, _RANGE)
            assert len(reads) >= 6
            assert _subtree_patterns(sent) == []
            await _grown(storage)
            conditions = await _generic_conditions(storage, reads)
            assert [found for found in conditions if not _seeks_its_range(found)] == []
        monkeypatch.setattr(core_module, "profile_for", lambda _name: replace(POSTGRESQL, bytewise_keys=False))
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            sent = _recorded(storage)
            await _story(storage)
            reads = _subtree_statements(sent, _LIKE)
            assert len(reads) >= 6
            assert len(_subtree_patterns(sent)) >= 6
            await _grown(storage)
            conditions = await _generic_conditions(storage, reads)
            assert [found for found in conditions if _seeks_its_range(found)] == []
