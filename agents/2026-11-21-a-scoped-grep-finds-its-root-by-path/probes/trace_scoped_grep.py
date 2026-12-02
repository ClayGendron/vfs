"""Trace one scoped grep from the shell line down to the SQL that builds its allow-list.

A small tree shaped like the Linux example: /drivers/atm holds 3 files and
its parent /drivers holds 43 entries. Prints the call chain, the patterns
that reach the allow-list, what each one turns into, and the SQL issued.

    python trace_scoped_grep.py [PATH] [--fix]

PATH is the scope, /drivers/atm when left out. /drivers/atm/deep/nested/dir/like/this
adds a deep folder, and /src adds a top-level src beside a src in each of 20 packages.
--fix swaps in the path lookup for a plain path, and counts a plain path as bounded
even at the top level, which is the variant the spec decides against.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import traceback

from sqlalchemy import event, select

import vfs
import vfs.storage.backends.database.grep as dbgrep
import vfs.storage.backends.database.pathterms as pt
from vfs import AsyncVirtualFileSystem, SQLiteStorage

FIX = "--fix" in sys.argv
ARGS = [arg for arg in sys.argv[1:] if arg != "--fix"]
TARGET = ARGS[0] if ARGS else "/drivers/atm"
DEEP = TARGET.startswith("/drivers/atm/deep")
REPO = os.path.dirname(os.path.abspath(vfs.__file__)) + os.sep
STATE = {"inside": False, "stack_shown": False}


def tree() -> dict[str, str]:
    files = {f"/drivers/atm/{name}.c": "int f(void) { return 0; }\n" for name in ("he", "fore200e", "lanai")}
    files |= {f"/drivers/net/n{i:02d}.c": "int g(void) { return 0; }\n" for i in range(25)}
    files |= {f"/drivers/usb/u{i:02d}.c": "int h(void) { return 0; }\n" for i in range(12)}
    files |= {"/kernel/sched.c": "int s(void) { return 0; }\n", "/Makefile": "all:\n"}
    if TARGET == "/src":
        # A monorepo shape: one top-level /src, and a src folder inside each of 20 packages.
        files |= {f"/src/{name}.c": "int m(void) { return 0; }\n" for name in ("main", "util")}
        files |= {f"/packages/p{i:02d}/src/lib.c": "int p(void) { return 0; }\n" for i in range(20)}
    if DEEP:
        like = "/drivers/atm/deep/nested/dir/like"
        files |= {f"{like}/this/{name}.c": "int d(void) { return 0; }\n" for name in ("a", "b")}
        files |= {f"{like}/that/{name}.c": "int e(void) { return 0; }\n" for name in ("c", "d", "e")}
    return files


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        storage = SQLiteStorage(path=os.path.join(directory, "trace.db"))
        fs = AsyncVirtualFileSystem(storage=storage)
        for path, content in tree().items():
            assert (await fs.write(path=path, content=content, parents=True)).success

        real_allow, real_arm = dbgrep.allow_list_ids, pt._arm_ids

        async def arm_ids(session, tables, arm, counts):
            plain_path = "/" in arm.pattern and not (set(arm.pattern) & set("*?["))
            if FIX and plain_path:
                # The proposed fix, as throwaway code: a plain path is found by its path.
                found = await session.execute(select(tables.entry.c.id).where(tables.entry.c.path == arm.pattern))
                ids = {row.id for row in found}
                print(f"   pattern {arm.pattern!r:22} -> looked up by exact path -> {len(ids)} rows")
                return ids
            ids = await real_arm(session, tables, arm, counts)
            print(f"   pattern {arm.pattern!r:22} -> index terms {sorted(arm.segments)!s:22} -> {len(ids)} rows")
            return ids

        real_storage_grep = storage.grep

        async def storage_grep(**kwargs):
            print("\n2. THE CALL CHAIN DOWN TO THE STORAGE (outermost first)")
            for frame in traceback.extract_stack()[:-1]:
                if frame.filename.startswith(REPO):
                    print(f"   {frame.filename.removeprefix(REPO)}:{frame.lineno}  {frame.name}")
            print("   storage/backends/database/backend.py:490  grep   <- the storage receives:")
            print(f"      pattern={kwargs['pattern']!r}")
            print(f"      globs={kwargs.get('globs')!r}")
            print(f"      scope={kwargs.get('scope')!r}")
            return await real_storage_grep(**kwargs)

        storage.grep = storage_grep

        async def allow(session, tables, profile, budget, channel, **kwargs):
            if not STATE["stack_shown"]:
                STATE["stack_shown"] = True
                print("\n   ...and inside the storage:")
                for frame in traceback.extract_stack()[:-1]:
                    if frame.filename.startswith(REPO):
                        print(f"   {frame.filename.removeprefix(REPO)}:{frame.lineno}  {frame.name}")
                print("   storage/backends/database/pathterms.py:155  allow_list_ids")
            print("\n3. THE PATTERNS THAT REACH THE ALLOW-LIST, AND WHAT EACH BECOMES")
            STATE["inside"] = True
            try:
                ids = await real_allow(session, tables, profile, budget, channel, **kwargs)
            finally:
                STATE["inside"] = False
            print(f"\n5. THE ALLOW-LIST: {None if ids is None else len(ids)} rows")
            return ids

        @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
        def show(conn, cursor, statement, parameters, context, executemany):
            if STATE["inside"]:
                print("\n4. THE SQL ISSUED FOR IT")
                print("   " + " ".join(statement.split()))
                print(f"   binds: {parameters}")

        dbgrep.allow_list_ids, pt._arm_ids = allow, arm_ids
        if FIX:
            # With the fix a plain path counts as bounded even with no folder above it.
            pt.ArmTerms.segment_bounded = property(
                lambda arm: bool(arm.segments) or ("/" in arm.pattern and not (set(arm.pattern) & set("*?[")))
            )

        listed = await fs.glob("/drivers/**")
        print(f"The tree: /drivers holds {len(listed.observations)} entries.")
        print("\n1. THE LINE THE AGENT TYPES")
        line = f"grep -rn 'return 0;' {TARGET}"
        print(f"   {line}")
        result = await fs.cli(line)
        print("\n6. WHAT THE AGENT GETS BACK")
        print("   " + result.stdout.strip().replace("\n", "\n   "))
        await fs.close()


asyncio.run(main())
