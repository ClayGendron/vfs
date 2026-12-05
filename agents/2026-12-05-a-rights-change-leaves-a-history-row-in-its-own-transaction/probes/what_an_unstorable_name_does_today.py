"""What a SQLite mount answers today for an authority built in process with a name a Postgres column cannot hold.

Run from the repository with the built environment:
    uv run --project <checkout> --no-sync python <this file> <scratch directory>

It builds principals and authorities whose sub, kind or source identity holds a NUL, an unpaired
surrogate or more characters than the column, then has each make a grant, a posture change, a create
and an overwrite on a SQLite file mount, and prints each call's answer and what the mount stored.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
from pathlib import Path as FilePath
from typing import Any, cast

from sqlalchemy import event as sqlalchemy_event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
NUL = "nul\x00name"
SURROGATE = "lone\ud800name"
LONG = "a" * 300
WIDE_KIND = cast("Any", "k" * 25)


def rows(db: FilePath, sql: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(db) as connection:
        connection.text_factory = lambda raw: raw.decode("utf-8", "backslashreplace")
        return connection.execute(sql).fetchall()


def built(label: str, make: Any) -> Authority | None:
    try:
        authority = make()
    except Exception as exc:  # noqa: BLE001
        print(f"build {label}: refused, {type(exc).__name__}: {exc}")
        return None
    print(f"build {label}: built")
    return authority


async def answered(label: str, call: Any) -> None:
    try:
        result = await call
    except Exception as exc:  # noqa: BLE001
        print(f"{label}: RAISED {type(exc).__name__}: {str(exc)[:160]}")
        return
    errors = [(str(e.kind), e.retryable, e.message[:120]) for e in result.errors]
    print(f"{label}: success={result.success} errors={errors}")


async def main(scratch: FilePath) -> None:
    print("-- 1. which in-process doors build such an authority")
    doors = {
        "Authority.of(Principal(sub with NUL))": lambda: Authority.of(Principal(NUL)),
        "Authority.of(Principal(sub with unpaired surrogate))": lambda: Authority.of(Principal(SURROGATE)),
        "Authority.of(Principal(sub of 300 characters))": lambda: Authority.of(Principal(LONG)),
        "Authority.of(Principal(kind of 25 characters))": lambda: Authority.of(Principal("kinder", kind=WIDE_KIND)),
        "Authority.of(source_identity with NUL)": lambda: Authority.of(Principal("si-nul"), source_identity=NUL),
        "Authority.of(source_identity with surrogate)": lambda: Authority.of(
            Principal("si-sur"), source_identity=SURROGATE
        ),
        "Authority.of(source_identity of 300)": lambda: Authority.of(Principal("si-long"), source_identity=LONG),
        "on_behalf_of(subject with NUL)": lambda: Authority.on_behalf_of(
            {Principal("plain"), Principal(NUL)}, actor=Principal("bot", kind="service")
        ),
        "on_behalf_of(subject with surrogate)": lambda: Authority.on_behalf_of(
            {Principal("plain"), Principal(SURROGATE)}, actor=Principal("bot", kind="service")
        ),
        "on_behalf_of(subject of 300)": lambda: Authority.on_behalf_of(
            {Principal("plain"), Principal(LONG)}, actor=Principal("bot", kind="service")
        ),
    }
    authorities = {label: built(label, make) for label, make in doors.items()}

    db = scratch / "unstorable.sqlite"
    db.unlink(missing_ok=True)
    storage = SQLiteStorage(path=db)
    assert (await storage.first_touch()).success
    print("posture at /:", rows(db, "SELECT principal_id, path_prefix, level FROM vfs_grants"))
    for directory in ("/g", "/w"):
        assert (await storage.mkdir(path=Path(directory), authority=SYSTEM)).success

    print("\n-- 2. a grant by each, under the open posture every caller holds read_write by")
    for number, (label, authority) in enumerate(authorities.items()):
        if authority is not None:
            await answered(f"grant by {label}", storage.grant(
                path=Path("/g"), principal=f"grantee-{number}", level="read", authority=authority))
    stored = rows(db, "SELECT principal_id, length(granted_by), granted_by FROM vfs_grants WHERE path_prefix = '/g'")
    print("grant rows on /g (grantee, length of granted_by, granted_by):")
    for row in stored:
        print("   ", row)

    print("\n-- 3. a grant to a grantee whose own name is unstorable, by the system actor")
    for label, name in (("NUL", NUL), ("surrogate", SURROGATE)):
        await answered(f"grant to a grantee with {label}", storage.grant(
            path=Path("/g"), principal=name, level="read", authority=SYSTEM))

    print("\n-- 4. a posture change by each")
    for label in ("Authority.of(Principal(sub with NUL))", "Authority.of(Principal(sub with unpaired surrogate))"):
        authority = authorities[label]
        assert authority is not None
        await answered(f"set_posture by {label}", storage.set_posture(
            path=Path("/g"), posture="read_write", authority=authority))

    print("\n-- 5. a create, then an overwrite that mints a version, by each")
    for number, (label, authority) in enumerate(authorities.items()):
        if authority is None:
            continue
        target = Path(f"/w/f{number}.md")
        await answered(f"create by {label}", storage.write(
            entries=[Entry(path=target, content="one")], authority=authority))
        await answered(f"overwrite by {label}", storage.write(
            entries=[Entry(path=target, content="two")], authority=authority))
    print("version rows (actor length, source_identity length):",
          rows(db, "SELECT length(actor), length(source_identity) FROM vfs_versions"))
    print("version subjects (length):", rows(db, "SELECT length(principal_id) FROM vfs_version_subjects"))
    print("owner_id lengths:", rows(db, "SELECT length(owner_id) FROM vfs_entries WHERE owner_id IS NOT NULL"))

    print("\n-- 6. which statements of a grant and a revoke carry the caller's names as binds")
    marked = Authority.on_behalf_of(
        {Principal("subject-marker")}, actor=Principal("actor-marker", kind="service"), source_identity="source-marker"
    )
    carried: list[str] = []

    def sent(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
        values = parameters.values() if isinstance(parameters, dict) else (parameters or ())
        texts = [str(value) for value in values]
        markers = ("subject-marker", "actor-marker", "source-marker")
        names = sorted({m for m in markers if any(m in text for text in texts)})
        if names:
            carried.append(f"{' '.join(statement.split()[:3])} ... carries {names}")

    sync = storage._host.engine.sync_engine
    sqlalchemy_event.listen(sync, "before_cursor_execute", sent)
    await answered("grant by the marked authority", storage.grant(
        path=Path("/g"), principal="marked-grantee", level="read", authority=marked))
    await answered("revoke by the marked authority", storage.revoke(
        path=Path("/g"), principal="marked-grantee", authority=marked))
    sqlalchemy_event.remove(sync, "before_cursor_execute", sent)
    for line in carried:
        print("   ", line)
    await storage.close()

    print("\n-- 7. what the decided subjects encoding makes of each name")
    for label, name in (("NUL", NUL), ("surrogate", SURROGATE)):
        encoded = json.dumps([name], ensure_ascii=False, separators=(",", ":"))
        try:
            encoded.encode("utf-8")
            storable = "encodes as UTF-8"
        except UnicodeEncodeError:
            storable = "does not encode as UTF-8"
        print(f"   {label}: {encoded!r}, NUL character present={chr(0) in encoded}, {storable}")


if __name__ == "__main__":
    asyncio.run(main(FilePath(sys.argv[1])))
