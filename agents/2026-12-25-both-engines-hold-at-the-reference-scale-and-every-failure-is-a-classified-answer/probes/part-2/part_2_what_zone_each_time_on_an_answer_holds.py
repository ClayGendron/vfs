"""What zone each time on an answer holds, on each engine, today and with one column type that puts it on.

    timeout 300 uv run python part_2_what_zone_each_time_on_an_answer_holds.py

``today`` runs the tree as it is. ``typed`` swaps ``_timestamp`` for a type that answers UTC, and tells the one
place that tests a column for ``DateTime`` about it. The Postgres sessions run in the zone Asia/Kolkata, so a zone
that is not UTC shows. Prints forms and counts, never seconds. Makes one schema a run and drops it.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import DateTime, TypeDecorator, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateTable

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.models import Entry, rows
from vfs.storage.backends.database import writes
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SERVER = "localhost:15416/vfs"
URLS = {
    "sqlite": None,
    "asyncpg": f"postgresql+asyncpg://vfs:vfs@{SERVER}",
    "psycopg": f"postgresql+psycopg://vfs:vfs@{SERVER}?options=-ctimezone%3DAsia/Kolkata",
}


class UTCDateTime(TypeDecorator[datetime]):
    impl = DateTime(timezone=True)
    cache_ok = True

    @staticmethod
    def _utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        return self._utc(value)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        return self._utc(value)


def form(moment: datetime) -> str:
    return "no zone" if moment.tzinfo is None else "UTC" if moment.utcoffset() == UTC.utcoffset(None) else str(moment.tzinfo)


def times(value: Any, name: str = "") -> list[tuple[str, str]]:
    if isinstance(value, datetime):
        return [(name, form(value))]
    if isinstance(value, BaseModel):
        value = {key: getattr(value, key) for key in (*type(value).model_fields, *(value.model_extra or {}))}
    if isinstance(value, dict):
        found = [pair for key, held in value.items() for pair in times(held, str(key))]
        hint = value.get("vfs.deleted_at")
        return found + ([("vfs.deleted_at", form(datetime.fromisoformat(hint)))] if isinstance(hint, str) else [])
    if isinstance(value, (list, tuple)):
        return [pair for held in value for pair in times(held, name)]
    return []


async def drive(leg: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    url = URLS[leg]
    storage: Any = InMemoryStorage() if url is None else PostgresStorage(url=url, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=Authority.system())
    logging.disable(logging.WARNING)
    forms: dict[tuple[str, str], set[str]] = defaultdict(set)
    refused: list[str] = []

    async def call(name: str, awaited: Any) -> Any:
        answer = await awaited
        for field, held in times(answer):
            forms[name, field].add(held)
        if not answer.success and name != "read of a deleted path":
            refused.append(f"{name}: {[e.message for e in answer.errors]}")
        return answer

    try:
        every = frozenset({"path", "kind", "created_at", "updated_at"})
        await call("write", fs.write(path="/d/a.txt", content="alpha\n", parents=True))
        many = [Entry(path=f"/d/m{n:04d}.txt", content=f"m {n}\n") for n in range(300)]
        await call("write", fs.write(many))
        await call("write", fs.write([Entry(path=e.path, content="again\n") for e in many]))
        await call("edit", fs.edit("/d/a.txt", old="alpha", new="beta"))
        for name in ("stat", "read"):
            await call(name, getattr(fs, name)("/d/a.txt", columns=every))
        for name in ("ls", "tree"):
            await call(name, getattr(fs, name)("/d", columns=every))
        await call("glob", fs.glob("/d/*.txt", columns=every))
        await call("versions", fs.versions("/d/a.txt"))
        await call("chmod", fs.chmod("/d/a.txt", executable=True))
        await call("copy", fs.copy("/d/a.txt", "/d/b.txt"))
        await call("move", fs.move("/d/b.txt", "/d/c.txt"))
        granted = await call("grant", fs.grant("/d", "ann", "read"))
        listed = await call("grants", fs.grants("/d"))
        await call("add_member", fs.add_member("group:team", "ann"))
        await fs.grant("/d", "bob", "read", request_key="k1")
        await call("a keyed grant sent again", fs.grant("/d", "bob", "read", request_key="k1"))
        await call("delete", fs.delete("/d/c.txt"))
        await call("read of a deleted path", fs.read("/d/c.txt"))
        await call("ls of the trash", fs.ls("/trash/d", columns=every))
        await call("restore", fs.restore("/d/c.txt"))
        one = granted.grants[0].granted_at
        other = next(g for g in listed.grants if g.principal_id == "ann").granted_at
        print(f"{leg}: one grant's time, as grant and as grants answer it, equal: {one == other}")
        print(f"{leg}: the grants table ends its first row with {listed.to_str().splitlines()[2].split('|')[-2].strip()[-6:]!r}")
    finally:
        await fs.close()
        if url is not None:
            engine = create_async_engine(URLS["asyncpg"], isolation_level="AUTOCOMMIT")
            async with engine.connect() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await engine.dispose()
    by_form: dict[str, list[str]] = defaultdict(list)
    for (name, field), held in sorted(forms.items()):
        by_form[" and ".join(sorted(held))].append(f"{name}.{field}")
    for held, names in sorted(by_form.items()):
        print(f"{leg}: {held}: {', '.join(names)}")
    for line in refused:
        print(f"{leg}: refused: {line[:200]}")


def ddl() -> str:
    tables = rows.build_vfs_tables()
    made = [str(CreateTable(t).compile(dialect=d)) for d in (sqlite.dialect(), postgresql.dialect()) for t in tables.metadata.sorted_tables]
    return "".join(made)


def main() -> None:
    if len(sys.argv) == 1:
        for mode in ("today", "typed"):
            print(f"## {mode}", flush=True)
            for leg in URLS:
                subprocess.run([sys.executable, __file__, mode, leg], check=False, timeout=100)
        print("## typed, and the writer's cast of an empty column not told of the type", flush=True)
        subprocess.run([sys.executable, __file__, "untold", "asyncpg"], check=False, timeout=100)
        before = ddl()
        plain = with_no_conversion()
        rows.build_vfs_tables.cache_clear()
        type_the_columns()
        after = ddl()
        print("## the tables")
        print(f"the CREATE TABLE statements of both engines are the same: {before == after} ({len(before)} characters)")
        print(f"tables with a time that Postgres takes with no conversion in Python: {plain} today, {with_no_conversion()} typed")
        return
    mode, leg = sys.argv[1:]
    if mode != "today":
        type_the_columns(told=mode == "typed")
    asyncio.run(drive(leg))


def with_no_conversion() -> list[str]:
    """The tables that hold a time and none of whose columns runs a function on a bound value under asyncpg."""
    speaks = postgresql.asyncpg.dialect()
    held = []
    for table in rows.build_vfs_tables().metadata.sorted_tables:
        kinds = [c.type for c in table.columns]
        timed = any(isinstance(kind, (DateTime, UTCDateTime)) for kind in kinds)
        if timed and all(kind.dialect_impl(speaks).bind_processor(speaks) is None for kind in kinds):
            held.append(table.name)
    return held


def type_the_columns(*, told: bool = True) -> None:
    rows._timestamp = UTCDateTime  # ty: ignore[invalid-assignment]
    if told:
        writes.DateTime = UTCDateTime  # ty: ignore[invalid-assignment]


if __name__ == "__main__":
    main()
