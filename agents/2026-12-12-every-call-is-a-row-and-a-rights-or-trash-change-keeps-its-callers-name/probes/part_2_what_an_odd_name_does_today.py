"""What a principal name that is hard to store or to print does today, at each gate and in each listing.

Run from the repository root:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_2_what_an_odd_name_does_today.py``

1. Which of the three gates admits each name: the ``Principal`` constructor, the token door and the grant gate.
2. On one SQLite mount, what a grant to each name stores, and what the shell's ``grants`` and the rendered
   listing print for it.
3. What a write by an authority built in process under each name does.
4. Whether a kind outside the four, or a source identity no column can hold, is refused when an authority is built.
"""

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path as FilePath

sys.path.insert(0, ".")

from tests.support.database_helpers import _url
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal, principal_id
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights import _lawful_principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
NAMES = {
    "a NUL": "a\x00b",
    "an unpaired surrogate": "a\ud800b",
    "a newline and a tab": "eve\n/w\tmallory",
    "a zero-width space alone": "​",
    "a zero-width space inside": "ali​ce",
    "a trailing space": "alice ",
    "a no-break space": "ali ce",
    "a right-to-left override": "a‮b",
    "a pipe": "a|b",
    "300 characters": "x" * 300,
}


def built(name: str) -> str:
    try:
        Principal(name)
    except ValueError as refused:
        return f"refuses ({refused})"
    return "admits"


async def main() -> None:
    print("1. the gates")
    for label, name in NAMES.items():
        door = "admits" if principal_id(name) is not None else "refuses"
        gate = "admits" if _lawful_principal(name) else "refuses"
        print(f"   {label}: constructor {built(name)}, token door {door}, grant gate {gate}")

    with tempfile.TemporaryDirectory() as scratch:
        url = _url(FilePath(scratch))
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
        assert (await fs.write(path="/w/seed.md", content="seed", parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/w", "alice", "read_write", authority=SYSTEM)).success

        print("2. a grant to each name, by the system actor")
        granted = 1
        for label, name in NAMES.items():
            try:
                answer = await fs.grant("/w", name, "read_write", authority=SYSTEM)
            except Exception as raised:  # noqa: BLE001 - the probe reports whatever is raised
                print(f"   {label}: raised {type(raised).__name__}")
                continue
            granted += answer.success
            kinds = [error.kind for error in answer.errors]
            print(f"   {label}: success={answer.success} errors={kinds}")
        database = sqlite3.connect(url.split("///", 1)[1])
        stored = database.execute("SELECT principal_id FROM vfs_grants ORDER BY principal_id").fetchall()
        database.close()
        print(f"   stored principal_id values: {[row[0] for row in stored]!r}")

        line = await fs.cli("grants /w", authority=ALICE)
        assert line.exit_code == 0, str(line)
        lines = line.stdout.split("\n")[:-1]
        print(f"   the shell's grants printed {len(lines)} lines for {granted} grants on /w:")
        for printed in lines:
            print(f"      {printed!r}")
        print("   the rendered listing, str(answer):")
        for printed in str(await fs.grants("/w", authority=SYSTEM)).splitlines():
            print(f"      {printed!r}")

        print("3. a write by an authority built in process")
        for label, name in NAMES.items():
            try:
                who = Authority.of(Principal(name))
                answer = await fs.write(path=f"/w/{abs(hash(label))}.md", content="one", authority=who)
            except Exception as raised:  # noqa: BLE001 - the probe reports whatever is raised
                print(f"   {label}: raised {type(raised).__name__}")
                continue
            print(f"   {label}: success={answer.success} errors={[error.kind for error in answer.errors]}")
        await fs.close()

    print("4. what else an authority built in process may hold")
    try:
        odd = Principal("carol", kind="robot")  # type: ignore[arg-type]
        print(f"   a kind outside the four: admitted, kind={odd.kind!r}")
    except (ValueError, TypeError) as refused:
        print(f"   a kind outside the four: refused ({refused})")
    try:
        Authority.of(Principal("carol"), source_identity="a\x00b" + "x" * 300)
        print("   a source identity with a NUL and 300 characters: admitted")
    except (ValueError, TypeError) as refused:
        print(f"   a source identity with a NUL and 300 characters: refused ({refused})")


asyncio.run(main())
