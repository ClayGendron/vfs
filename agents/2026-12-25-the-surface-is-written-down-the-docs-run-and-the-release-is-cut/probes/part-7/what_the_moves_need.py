"""Do the blocks this part writes run as written, and do the sessions page's signatures match the code?

One, a generator of entries written as the system keeps each entry's owner. Two, each signature the sessions page
shows is compared with the method it names. Three, how many step classes there are, and which names of the planned policies page are built.
Run from the repository root: ``timeout 120 uv run python <this file>``.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import sqlite3
import tempfile
from pathlib import Path

import vfs
from vfs import Authority, Entry, SQLiteStorage

SHOWN = {
    "AsyncVirtualFileSystem.session": "(id=None, *, authority=None, principal=None, audience=None, actor=None, write_guard=True)",
    "AsyncVirtualFileSystem.sessions": "(*, owner=None, subject=None, after=None, limit=None, authority=None)",
    "AsyncVirtualFileSystem.remove_session": "(owner, id, *, authority=None)",
    "AsyncSession.start_turn": "(id)",
    "AsyncSession.turns": "(*, after=None, limit=None)",
    "AsyncSession.rewind": "(*, before_turn, files=False, preview=False)",
    "AsyncSession.fork": "(id=None, *, before_turn=None, authority=None, principal=None, audience=None, actor=None)",
}


def shape(parameters: list[inspect.Parameter]) -> list[tuple[str, str, str]]:
    return [(p.name, p.kind.name, repr(p.default)) for p in parameters if p.name != "self"]


async def main() -> None:
    folder = tempfile.TemporaryDirectory()
    database = Path(folder.name) / "vfs.db"
    storage = SQLiteStorage(path=str(database))
    fs = vfs.AsyncVirtualFileSystem(storage=storage)
    rows = (Entry(path=f"/import/row-{n}.md", content="...", owner_id="ada") for n in range(3))
    answer = await fs.write(rows, parents=True, authority=Authority.system())
    await fs.close()
    with sqlite3.connect(database) as conn:
        found = conn.execute("SELECT DISTINCT owner_id FROM vfs_entries WHERE path LIKE '/import/%'").fetchall()
    print(f"- a generator of three entries as the system: success={answer.success}, owners {found}")

    for name, shown in SHOWN.items():
        owner, method = name.split(".")
        scope: dict[str, object] = {}
        exec(compile(ast.parse(f"async def made{shown}: ..."), "<page>", "exec"), scope)
        page = shape(list(inspect.signature(scope["made"]).parameters.values()))
        code = shape(list(inspect.signature(getattr(getattr(vfs, owner), method)).parameters.values()))
        print(f"- `{name}`: the page's names, kinds and defaults are the code's: {page == code}")

    verbs = [cls for cls in vars(vfs).values() if inspect.isclass(cls) and issubclass(cls, vfs.Step)]
    leaves = [cls for cls in verbs if cls not in (vfs.Step, vfs.Mutation)]
    print(f"- step classes, but for the two bases: {len(leaves)}; under Mutation: {sum(issubclass(c, vfs.Mutation) for c in leaves)}")
    print(f"- under neither: {sorted(c.__name__ for c in leaves if not issubclass(c, vfs.Mutation))}")
    print(f"- a session takes policies: {'policies' in inspect.signature(vfs.AsyncVirtualFileSystem.session).parameters}")
    print(f"- built: parameters {hasattr(vfs.Step, 'parameters')}, to_payload {hasattr(vfs.Step, 'to_payload')}, policies.review {hasattr(vfs, 'policies')}")


if __name__ == "__main__":
    asyncio.run(main())
