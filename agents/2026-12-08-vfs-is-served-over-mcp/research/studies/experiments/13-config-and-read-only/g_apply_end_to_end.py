"""Probe G: the whole apply as the spec decides it, as a sketch over SQLiteStorage.

It holds the grammar check, the difference, the split into the part written before a pass and the
part written after, and the two storage operations (a read of the everyone rows a page at a time, and
the one transaction of probe E). It runs the tutorial's step 6 through the shell, counts the statements
of each apply, and tries every broken file for a change.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import re
import sqlite3
import sys
import tempfile
import tomllib
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import NamedTuple

from sqlalchemy import delete, insert, select

sys.path.insert(0, ".")

from tests.support.statements import recorded  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import EVERYONE_NAME, Principal  # noqa: E402
from vfs.paths import METADATA_ROOT, normalize_path, validate_path  # noqa: E402
from vfs.results import Grant, Grants  # noqa: E402
from vfs.storage.backends.database.dialects import chunked, rows_per_statement  # noqa: E402
from vfs.storage.backends.database.membership import membership  # noqa: E402
from vfs.storage.backends.database.revision import stamp_principals  # noqa: E402
from vfs.storage.grants import GRANT_LEVELS, LEVEL_RANK, level_at  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))
ADA = Authority.of(Principal("ada", kind="user"))

CONFIG_MAX_BYTES = 65_536
POSTURE_PAGE = 1_000
PATTERN_CHARACTERS = frozenset("*?[]{}")
POSITION = re.compile(r"\(at line (\d+), column (\d+)\)\s*$")


# ---------------------------------------------------------------------------
# The grammar
# ---------------------------------------------------------------------------


class ConfigError(ValueError):
    def __init__(self, defect: str, *, table: str | None = None, entry: int | None = None,
                 line: int | None = None, column: int | None = None) -> None:
        self.defect, self.table, self.entry, self.line, self.column = defect, table, entry, line, column
        where = f" entry {entry} of [{table}]" if entry is not None else f" [{table}]" if table else ""
        at = f" at line {line}, column {column}" if line is not None else ""
        super().__init__(f"{defect}{where}{at}")


class Settings(NamedTuple):
    postures: dict[str, str]
    exclude: tuple[str, ...]
    from_file: bool


DEFAULT = Settings({"/": "read_write"}, (), False)


def posture_path(key: str) -> str | None:
    """The canonical path a posture key names, or None when it is no path."""
    folded = unicodedata.normalize("NFC", key)
    if len(folded) > 1 and folded.endswith("/"):
        folded = folded[:-1]
    if not folded.startswith("/") or folded != normalize_path(folded) or not validate_path(folded)[0]:
        return None
    return folded


def parse_settings(data: bytes) -> Settings:
    if len(data) > CONFIG_MAX_BYTES:
        raise ConfigError("too_large")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigError("not_utf8") from None
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        line, column = getattr(error, "lineno", None), getattr(error, "colno", None)
        if line is None and (found := POSITION.search(str(error))) is not None:
            line, column = int(found[1]), int(found[2])
        raise ConfigError("not_toml", line=line, column=column) from None
    for index, key in enumerate(document, start=1):
        if key not in ("posture", "files"):
            raise ConfigError("unknown_key", table="", entry=index)
    posture = document.get("posture", {})
    files = document.get("files", {})
    if not isinstance(posture, dict):
        raise ConfigError("wrong_type", table="posture")
    if not isinstance(files, dict):
        raise ConfigError("wrong_type", table="files")
    postures: dict[str, str] = {}
    for index, (key, value) in enumerate(posture.items(), start=1):
        if PATTERN_CHARACTERS & set(key):
            raise ConfigError("pattern_in_path", table="posture", entry=index)
        path = posture_path(key)
        if path is None:
            raise ConfigError("not_a_path", table="posture", entry=index)
        if path == METADATA_ROOT or path.startswith(METADATA_ROOT + "/"):
            raise ConfigError("reserved_path", table="posture", entry=index)
        if path in postures:
            raise ConfigError("duplicate_path", table="posture", entry=index)
        if not isinstance(value, str):
            raise ConfigError("wrong_type", table="posture", entry=index)
        if value not in GRANT_LEVELS:
            raise ConfigError("unknown_level", table="posture", entry=index)
        postures[path] = value
    postures.setdefault("/", "read_write")
    for index, key in enumerate(files, start=1):
        if key != "exclude":
            raise ConfigError("unknown_key", table="files", entry=index)
    lines = files.get("exclude", [])
    if not isinstance(lines, list):
        raise ConfigError("wrong_type", table="files", entry=1)
    for index, line in enumerate(lines, start=1):
        if not isinstance(line, str) or "\n" in line or "\r" in line:
            raise ConfigError("wrong_type", table="files.exclude", entry=index)
    return Settings(postures, tuple(lines), True)


# ---------------------------------------------------------------------------
# The difference
# ---------------------------------------------------------------------------


class Difference(NamedTuple):
    narrowing: dict[str, str]
    widening: dict[str, str]


def difference(stored: Mapping[str, str], named: Mapping[str, str]) -> Difference:
    """The rows to write so that every stored row and every named path holds what the file gives it."""
    narrowing: dict[str, str] = {}
    widening: dict[str, str] = {}
    for path in sorted({*stored, *named}):
        want = level_at(named, path)
        if stored.get(path) == want:
            continue
        held = level_at(stored, path)
        (widening if LEVEL_RANK[want] > LEVEL_RANK[held] else narrowing)[path] = want
    return Difference(narrowing, widening)


# ---------------------------------------------------------------------------
# The two storage operations, as sketches
# ---------------------------------------------------------------------------


class Sketch(SQLiteStorage):
    async def postures(self) -> dict[str, str]:
        grants = self._host.tables.grants

        async def pages(session) -> dict[str, str]:
            found: dict[str, str] = {}
            after = ""
            while True:
                stmt = (
                    select(grants.c.path_prefix, grants.c.level)
                    .where(grants.c.principal_id == EVERYONE_NAME, grants.c.path_prefix > after)
                    .order_by(grants.c.path_prefix)
                    .limit(POSTURE_PAGE)
                )
                page = (await session.execute(stmt)).all()
                found.update({row.path_prefix: row.level for row in page})
                if len(page) < POSTURE_PAGE:
                    return found
                after = page[-1].path_prefix

        return await self._rows("postures", pages)

    async def set_postures(self, postures: Mapping[str, str]) -> Grants:
        host = self._host
        tables, profile = host.tables, host.profile
        wanted = dict(sorted(postures.items()))

        async def body(session, gate, who, revision) -> Grants:
            del gate
            paths = list(wanted)
            await stamp_principals(session, tables, [EVERYONE_NAME], revision)
            now = datetime.now(UTC)
            marks = [{"path_prefix": path, "revision": revision, "cursor": None} for path in paths]
            rows = [
                {"principal_id": EVERYONE_NAME, "path_prefix": path, "level": level, "granted_by": who.actor.sub,
                 "granted_at": now, "revision": revision}
                for path, level in wanted.items()
            ]
            for chunk in chunked(paths, host.membership_budget):
                await session.execute(delete(tables.relabels).where(membership(tables.relabels.c.path_prefix, chunk, profile)))
                await session.execute(
                    delete(tables.grants).where(
                        tables.grants.c.principal_id == EVERYONE_NAME, membership(tables.grants.c.path_prefix, chunk, profile)
                    )
                )
            for chunk in chunked(marks, rows_per_statement(host.parameter_budget, marks)):
                await session.execute(insert(tables.relabels), list(chunk))
            for chunk in chunked(rows, rows_per_statement(host.parameter_budget, rows)):
                await session.execute(insert(tables.grants), list(chunk))
            return Grants(ops=("set_posture",), grants=tuple(Grant.model_validate(row) for row in rows))

        landed = await self._grant_write("set_posture", SYSTEM, body)
        return landed if not landed.success else await self._settled(landed)


async def apply(storage: Sketch, settings: Settings) -> tuple[int, int]:
    """Bring the stored postures to the settings; the rows written before a pass and after one."""
    found = difference(await storage.postures(), settings.postures)
    both = {**found.narrowing, **found.widening}
    if both:
        await storage.set_postures(both)
    return len(found.narrowing), len(found.widening)


def rows(database: str, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def grant_rows(database: str) -> list[tuple]:
    return rows(database, "SELECT principal_id, path_prefix, level FROM vfs_grants ORDER BY path_prefix, principal_id")


def labels_agree(database: str) -> bool:
    postures = dict(rows(database, "SELECT path_prefix, level FROM vfs_grants WHERE principal_id = '*'"))
    return all(label == LEVEL_RANK[level_at(postures, path)] for path, label in rows(database, "SELECT path, everyone_level FROM vfs_entries"))


def counted(seen) -> str:
    begins = sum(1 for s in seen if s.startswith("BEGIN"))
    return f"{len(seen)} statements, {len(seen.mutations())} of them writes, {begins} transactions"


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-g-")
    database = os.path.join(folder, "storage.db")
    storage = Sketch(path=database)
    await storage.write(
        entries=[
            Entry(path="/policies/mfa.md", content="All logins require MFA.\n", kind="file"),
            Entry(path="/policies/passwords.md", content="Passwords rotate every 90 days.\n", kind="file"),
            Entry(path="/runbooks/reset-mfa.md", content="To reset MFA, open a ticket.\n", kind="file"),
        ],
        parents=True,
        authority=SYSTEM,
    )
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.grant("/policies", "ada", "read_write", authority=SYSTEM)
    seen = recorded(storage)

    print("1. No file: the default against a fresh database")
    seen.clear()
    print("  written (before, after):", await apply(storage, DEFAULT), "|", counted(seen), "|", [s.split()[0] for s in seen])

    print("\n2. The tutorial's step 6")
    step6 = b'[posture]\n"/" = "read"\n"/runbooks" = "read_write"\n'
    settings = parse_settings(step6)
    print("  settings:", settings)
    print("  difference:", difference(await storage.postures(), settings.postures))
    seen.clear()
    print("  written (before, after):", await apply(storage, settings), "|", counted(seen))
    print("  rows:", grant_rows(database), " labels agree:", labels_agree(database))
    ran = await fs.cli("echo 'Passphrases are allowed.' >> /policies/passwords.md", authority=LOCAL)
    print("  the tutorial's line as local_mcp:")
    print(f"    stdout={ran.stdout!r}\n    stderr={ran.stderr!r}\n    exit code={ran.exit_code} success={ran.success}")
    body = (await fs.read("/policies/passwords.md", authority=LOCAL)).rows
    print("    the file is as it was:", "Passphrases" not in str(body))
    ran = await fs.cli("echo 'Tickets are tracked in the help portal.' >> /runbooks/reset-mfa.md", authority=LOCAL)
    print(f"  the runbook line: exit code={ran.exit_code} stderr={ran.stderr!r}")
    print("  ada, who holds a grant at /policies, writes there:", (await fs.write(path="/policies/passwords.md", content="ada\n", authority=ADA)).success)

    print("\n3. The same file applied again")
    seen.clear()
    print("  written (before, after):", await apply(storage, settings), "|", counted(seen), "|", [s.split()[0] for s in seen])

    print("\n4. The /runbooks entry is taken out of the file")
    smaller = parse_settings(b'[posture]\n"/" = "read"\n')
    print("  difference:", difference(await storage.postures(), smaller.postures))
    seen.clear()
    print("  written (before, after):", await apply(storage, smaller), "|", counted(seen))
    print("  rows:", grant_rows(database), " labels agree:", labels_agree(database))
    ran = await fs.cli("echo x >> /runbooks/reset-mfa.md", authority=LOCAL)
    print(f"  a write under /runbooks as local_mcp: exit code={ran.exit_code} stderr={ran.stderr!r}")

    print("\n5. A host sets a posture of its own, and the file is applied again")
    await storage.set_posture(path="/policies", posture="none", authority=SYSTEM)  # type: ignore[arg-type]
    print("  difference:", difference(await storage.postures(), smaller.postures))
    await apply(storage, smaller)
    print("  rows:", grant_rows(database))

    print("\n6. Every broken file: the defect, and whether anything was read or written")
    broken: dict[str, bytes] = {
        "over the size": b"# " + b"x" * CONFIG_MAX_BYTES,
        "not UTF-8": b'[posture]\n"/a\xff" = "read"\n',
        "an unclosed string": b'[posture]\n"/" = "read_write\n',
        "the same key twice": b'[posture]\n"/a" = "read"\n"/a" = "none"\n',
        "a table declared twice under a quoted key": b'[posture."/hr/layoffs-2027"]\nx = 1\n[posture."/hr/layoffs-2027"]\n',
        "an unknown table": b'[posture]\n"/" = "read_write"\n[server]\nport = 1\n',
        "a misspelt table": b'[postures]\n"/" = "none"\n',
        "an unknown key in files": b'[files]\ninclude = ["a"]\n',
        "a top-level key": b"version = 1\n",
        "posture is a string": b'posture = "read"\n',
        "posture is an array of tables": b'[[posture]]\n"/" = "read"\n',
        "a level that does not exist": b'[posture]\n"/" = "read"\n"/runbooks" = "write"\n',
        "a level in capitals": b'[posture]\n"/" = "Read"\n',
        "a level that is a number": b'[posture]\n"/" = 2\n',
        "a level that is a table": b'[posture]\n"/a" = { level = "read" }\n',
        "a bare key": b'[posture]\nrunbooks = "read"\n',
        "a dotted bare key": b'[posture]\na.b = "read"\n',
        "a relative key": b'[posture]\n"runbooks" = "read"\n',
        "a key with ..": b'[posture]\n"/a/../b" = "read"\n',
        "a key with an empty segment": b'[posture]\n"/a//b" = "read"\n',
        "a key with white space at an edge": b'[posture]\n"/a /b" = "read"\n',
        "an empty key": b'[posture]\n"" = "read"\n',
        "a key with a line break": b'[posture]\n"/a\\n/b" = "read"\n',
        "a key that is a pattern": b'[posture]\n"/secrets/*" = "none"\n',
        "a key under the state directory": b'[posture]\n"/.vfs/trash" = "none"\n',
        "two keys that are one path": b'[posture]\n"/a" = "read"\n"/a/" = "none"\n',
        "two keys that fold to one": '[posture]\n"/café" = "read"\n"/café" = "none"\n'.encode(),
        "a key longer than a path": b'[posture]\n"/' + b"a/" * 600 + b'b" = "read"\n',
        "exclude is a string": b'[files]\nexclude = "*.log"\n',
        "exclude holds a number": b'[files]\nexclude = ["*.log", 3]\n',
        "exclude holds a line break": b'[files]\nexclude = ["a\\nb"]\n',
    }
    before = grant_rows(database)
    seen.clear()
    for name, data in broken.items():
        try:
            parsed = parse_settings(data)
            print(f"  {name}: ACCEPTED {parsed}")
        except ConfigError as error:
            print(f"  {name}: {error}")
    print("  statements issued while checking:", len(seen), " rows unchanged:", grant_rows(database) == before)

    print("\n7. Files that are accepted")
    fine: dict[str, bytes] = {
        "empty": b"",
        "comments alone": b"# nothing\n",
        "an empty posture table": b"[posture]\n",
        "a byte-order mark": "﻿[posture]\n\"/\" = \"read\"\n".encode(),
        "carriage returns": b'[posture]\r\n"/" = "read"\r\n',
        "a trailing slash": b'[posture]\n"/runbooks/" = "read"\n',
        "a literal-quoted key": b"[posture]\n'/runbooks' = 'read'\n",
        "a decomposed name": '[posture]\n"/café" = "read"\n'.encode(),
        "a path to a file": b'[posture]\n"/policies/mfa.md" = "none"\n',
        "a path that does not exist": b'[posture]\n"/not/yet" = "list"\n',
        "the page's example": b'[posture]\n"/" = "read"\n"/runbooks" = "read_write"\n"/policies/private" = "none"\n\n[files]\nexclude = ["*.log", "build/"]\n',
        "inline tables": b'posture = { "/" = "read" }\nfiles = { exclude = [] }\n',
    }
    for name, data in fine.items():
        print(f"  {name}: {parse_settings(data)}")

    print("\n8. The file is deleted: back to the default")
    seen.clear()
    print("  difference:", difference(await storage.postures(), DEFAULT.postures))
    print("  written (before, after):", await apply(storage, DEFAULT), "|", counted(seen))
    print("  rows:", grant_rows(database), " labels agree:", labels_agree(database))
    print("  ada's grant is a row still:", ("ada", "/policies", "read_write") in grant_rows(database))

    print("\n9. The split: what is written before a pass and what after")
    cases = {
        "a posture of none replaced by an exclude line (old /secrets none, new no entry)": ({"/": "read", "/secrets": "none"}, {"/": "read"}),
        "an exclude line replaced by a posture of none (new /secrets none)": ({"/": "read"}, {"/": "read", "/secrets": "none"}),
        "the tutorial (/ narrows, /runbooks restates what it held)": ({"/": "read_write"}, {"/": "read", "/runbooks": "read_write"}),
        "a swap": ({"/": "read", "/a": "read_write", "/b": "none"}, {"/": "read", "/a": "none", "/b": "read_write"}),
        "a new deeper entry that widens under a root that narrows": ({"/": "read"}, {"/": "list", "/open": "read_write"}),
    }
    for name, (old, new) in cases.items():
        print(f"  {name}:\n    {difference(old, new)}")

    print("\n10. 2,500 stored postures are read in pages")
    many = {f"/bulk/p{i:05d}": "read" for i in range(2_500)}
    await storage.set_postures(many)
    seen.clear()
    held = await storage.postures()
    print("  rows read:", len(held), "|", counted(seen))
    await fs.close()


asyncio.run(main())
