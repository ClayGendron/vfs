"""What each rights change leaves in a SQLite mount today, and what it erases.

Run from the repository root:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_3_what_a_rights_change_leaves_today.py``

After each call the probe prints the mount's grant revision, the grant row of ``bob`` on ``/eng`` and the
membership rows, read with ``sqlite3``. It shows that a grant made again overwrites who granted before, that a
revoke and a removal leave no row, which calls advance the revision with no row changed, and what a keyed
grant sent twice does.
"""

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path as FilePath

sys.path.insert(0, ".")

from tests.support.database_helpers import _url
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))


def state(database: sqlite3.Connection) -> str:
    revision = database.execute("SELECT grant_revision FROM vfs_meta").fetchone()[0]
    bob = database.execute(
        "SELECT level, granted_by, revision FROM vfs_grants WHERE principal_id = 'bob' AND path_prefix = '/eng'"
    ).fetchall()
    members = database.execute("SELECT principal_id, group_id, granted_by FROM vfs_memberships").fetchall()
    return f"revision={revision} bob={bob!r} members={members!r}"


async def main() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        url = _url(FilePath(scratch))
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
        assert (await fs.write(path="/eng/seed.md", content="seed", parents=True, authority=SYSTEM)).success
        database = sqlite3.connect(url.split("///", 1)[1])
        first = database.execute("SELECT principal_id, path_prefix, level, granted_by, revision FROM vfs_grants")
        print(f"after first touch: grants={first.fetchall()!r}")
        print(f"   {state(database)}")

        async def step(label: str, call: object) -> None:
            answer = await call  # type: ignore[misc]
            kinds = [f"{error.kind.value}/{error.severity.value}" for error in answer.errors]
            print(f"{label}: success={answer.success} errors={kinds}")
            print(f"   {state(database)}")

        await step("alice is given read_write on /eng", fs.grant("/eng", "alice", "read_write", authority=SYSTEM))
        await step("the system grants bob read", fs.grant("/eng", "bob", "read", authority=SYSTEM))
        await step("alice grants bob contribute", fs.grant("/eng", "bob", "contribute", authority=ALICE))
        await step("alice grants bob contribute again", fs.grant("/eng", "bob", "contribute", authority=ALICE))
        await step("alice revokes bob", fs.revoke("/eng", "bob", authority=ALICE))
        await step("alice revokes bob again", fs.revoke("/eng", "bob", authority=ALICE))
        keyed = {"request_key": "key-1", "authority": ALICE}
        await step("a keyed grant", fs.grant("/eng", "bob", "read", **keyed))
        await step("the same keyed grant sent again", fs.grant("/eng", "bob", "read", **keyed))
        await step("a member is added", fs.add_member("group:eng", "bob", authority=SYSTEM))
        await step("the same member is added again", fs.add_member("group:eng", "bob", authority=SYSTEM))
        await step("alice may not add a member", fs.add_member("group:eng", "carol", authority=ALICE))
        await step("the member is removed", fs.remove_member("group:eng", "bob", authority=SYSTEM))
        await step("the member is removed again", fs.remove_member("group:eng", "bob", authority=SYSTEM))
        await step("the posture of /eng is set to read", fs.set_posture("/eng", "read", authority=SYSTEM))
        await step("the posture of /eng is set to read again", fs.set_posture("/eng", "read", authority=SYSTEM))
        bob = Authority.of(Principal("bob"))
        await step("bob, who holds read alone, may not grant", fs.grant("/eng", "carol", "read", authority=bob))
        everyone = database.execute(
            "SELECT path_prefix, level, granted_by, revision FROM vfs_grants WHERE principal_id = '*' ORDER BY 1"
        )
        print(f"the everyone rows: {everyone.fetchall()!r}")
        database.close()
        await fs.close()


asyncio.run(main())
