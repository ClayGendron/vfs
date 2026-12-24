"""What the tests of a stored SQLite database share: the pragmas the page asks for, and a save that comes first.

A program saves the whole database as it closes it. :func:`saved_first` puts another caller's save in front of that
one, so the program's own is refused:

    async with saved_first(fs, "/work/t.db", monkeypatch) as theirs:
        lost = await _python(fs, "-c", INSERTS)
    assert await body_of(fs, "/work/t.db") == theirs
"""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager, closing
from typing import TYPE_CHECKING, Any, Final

from tests.support.caller_files import CAROL, body_of

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    import pytest

    from vfs import AsyncVirtualFileSystem

PRAGMAS: Final = ("pragma journal_mode=memory", "pragma cache_spill=off")
"""What the page asks a program to run first, one statement to a call."""


def database_of(*statements: str, base: bytes | None = None) -> bytes:
    """The bytes of a database after *statements*, begun from the one in *base* or from none."""
    with closing(sqlite3.connect(":memory:")) as made:
        if base is not None:
            made.deserialize(base)
        for statement in statements:
            made.execute(statement)
        made.commit()
        return made.serialize()


@asynccontextmanager
async def saved_first(fs: AsyncVirtualFileSystem, path: str, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[bytes]:
    """In the block, carol saves the database at *path* with the row 100 added to ``t`` in front of any other write.

    Gives the bytes of her save. She must hold ``read_write`` at *path*.
    """
    stored = await body_of(fs, path)
    assert isinstance(stored, bytes)
    theirs = database_of("insert into t values (100)", base=stored)
    write = fs.write

    async def carol_first(**asked: Any) -> Any:
        if str(asked["path"]) == path:
            assert (await write(path=path, data=theirs, authority=CAROL)).success
        return await write(**asked)

    with monkeypatch.context() as raced:
        raced.setattr(fs, "write", carol_first)
        yield theirs
