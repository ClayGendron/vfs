"""How a principal id the token door admits as signed is printed in a listing, a shell line, an error and a log.

Run from the repository root: ``uv run python agents/2026-12-04-a-principal-id-is-printed-as-signed-control-characters-included/probe-01-how-an-odd-subject-is-printed.py``.

1. The door admits, as ordinary user principals, a subject holding a newline, a subject that is one zero-width
   space, and look-alikes of reserved names.
2. On one SQLite ``DatabaseStorage`` behind an ``AsyncVirtualFileSystem``, an admitted odd subject writes a file,
   overwrites it and grants a right; the probe reads back the stored owner and version actor, and renders the
   grant listing, the shell ``grants`` line, a revoke warning and a refused grant as they are printed.
"""

import asyncio
import logging
import sqlite3
import sys
import tempfile
from pathlib import Path as FilePath

sys.path.insert(0, ".")

from tests.support.database_helpers import _url
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, authority_from_token
from vfs.paths import Path
from vfs.result_errors import ResultError
from vfs.shell import run_line
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
NEWLINE = "eve\n/w\tmallory"
INVISIBLE = "​"
LOOKALIKES = ("SYSTEM", "ѕystem", "GROUP:x", " group:x", "a\nb", "a\rb", "a\x1b[2Jb")


def admitted(subject: str) -> Authority:
    made = authority_from_token({"iss": "https://issuer.test", "sub": subject})
    assert not isinstance(made, ResultError), (subject, made)
    return made


async def main() -> None:
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append  # type: ignore[method-assign]
    logging.getLogger("vfs").addHandler(handler)
    logging.getLogger("vfs").setLevel(logging.DEBUG)

    print("1. the door")
    for subject in (NEWLINE, INVISIBLE, *LOOKALIKES):
        made = admitted(subject)
        print(f"   admitted {subject!r}: kind={made.actor.kind} subjects={made.subject_names!r}")

    with tempfile.TemporaryDirectory() as scratch:
        url = _url(FilePath(scratch))
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
        newline, invisible = admitted(NEWLINE), admitted(INVISIBLE)
        assert (await fs.write(path="/w/seed.md", content="seed", parents=True, authority=SYSTEM)).success
        for who in (NEWLINE, INVISIBLE):
            granted = await fs.grant("/w", who, "read_write", authority=SYSTEM)
            assert granted.success, str(granted)
        for name, who in (("newline", newline), ("invisible", invisible)):
            written = await fs.write(path=f"/w/{name}.md", content="one", authority=who)
            again = await fs.write(path=f"/w/{name}.md", content="two", authority=who)
            print(f"   {name}: write {written.success}, overwrite {again.success}")
        print("   invisible grants read on /w to worker:", (await fs.grant("/w", "worker", "read", authority=invisible)).success)

        print("2. stored, read back with sqlite3 (no verb returns these columns)")
        database = sqlite3.connect(url.split("///", 1)[1])
        for table, column in (("vfs_entries", "owner_id"), ("vfs_versions", "actor"), ("vfs_grants", "granted_by")):
            try:
                rows = database.execute(f"SELECT DISTINCT {column} FROM {table}").fetchall()  # noqa: S608
            except sqlite3.OperationalError as missing:
                rows = [f"<{missing}>"]
            print(f"   {table}.{column}: {rows!r}")
        database.close()

        print("3. the grant listing as the renderer draws it, str(result)")
        listing = await fs.grants("/w", authority=SYSTEM)
        print("   ---8<---")
        print(str(listing))
        print("   --->8---")

        print("4. the shell `grants /w` run by the invisible-only subject, one PATH PRINCIPAL LEVEL line a grant")
        line = await run_line(fs, "grants /w", invisible)
        print("   ---8<---")
        print(line.stdout, end="")
        print("   --->8---")
        print(f"   lines printed: {len(line.stdout.splitlines())}, exit {line.exit_code}, stderr {line.stderr!r}")

        print("5. error details naming an id")
        missing = await fs.revoke("/w", "a\nb", authority=SYSTEM)
        print(f"   revoke of an ungranted id, message: {missing.errors[0].message!r}")
        print("   ---8<---")
        print(str(missing))
        print("   --->8---")
        refused = await fs.grant("/w", "*", "read", authority=SYSTEM)
        print(f"   refused grant, message: {refused.errors[0].message!r}")
        await fs.close()

    print("6. log records from vfs naming either id:")
    named = [r.getMessage() for r in records if NEWLINE in r.getMessage() or INVISIBLE in r.getMessage()]
    print(f"   {len(named)} of {len(records)} records: {named!r}")


asyncio.run(main())
