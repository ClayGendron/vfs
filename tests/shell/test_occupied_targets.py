"""``cp`` and ``mv`` onto an occupied target, through the vfs host: the target's bytes survive.

The shell's own checks speak first, in GNU's words; a replacement they let through is asked of
the ``copy`` or ``move`` verb, which refuses an occupied destination with ``File exists``.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import pytest

from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.authority import Authority, Principal

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))

TREE = {
    "/w/a": "new\n",
    "/w/b": "old\n",
    "/w/d/f": "d-f\n",
    "/w/e/d/f": "e-d-f\n",
    "/w/e/d/g": "e-d-g\n",
}
"""Every file the lines start from, and what each holds."""

ENGINES = [pytest.param("memory", id="memory"), pytest.param("sqlite", id="sqlite")]

LINES = [
    pytest.param("cp a b", b"", "st=1\n", "cp: cannot create regular file 'b': File exists\n", id="cp-file"),
    pytest.param("mv a b", b"", "st=1\n", "mv: cannot move 'a' to 'b': File exists\n", id="mv-file"),
    pytest.param("cp -n a b", b"", "st=0\n", "", id="cp-n"),
    pytest.param("mv -n a b", b"", "st=0\n", "", id="mv-n"),
    pytest.param(
        "cp -i a b",
        b"y\n",
        "st=1\n",
        "cp: overwrite 'b'? cp: cannot create regular file 'b': File exists\n",
        id="cp-i-yes",
    ),
    pytest.param(
        "mv -i a b", b"y\n", "st=1\n", "mv: overwrite 'b'? mv: cannot move 'a' to 'b': File exists\n", id="mv-i-yes"
    ),
    pytest.param("cp -i a b", b"", "st=1\n", "cp: overwrite 'b'? ", id="cp-i-no-answer"),
    pytest.param("mv d e", b"", "st=1\n", "mv: cannot overwrite 'e/d': Directory not empty\n", id="mv-dir-full"),
    pytest.param("cp -r d e", b"", "st=1\n", "cp: cannot create regular file 'e/d': File exists\n", id="cp-r-dir"),
    pytest.param("cp -ri d e", b"", "st=1\n", "cp: overwrite 'e/d/f'? ", id="cp-ri-no-answer"),
]


@asynccontextmanager
async def _seeded(engine: str, tmp_path: Path) -> AsyncIterator[AsyncVirtualFileSystem]:
    storage = SQLiteStorage(path=tmp_path / "shell.db") if engine == "sqlite" else None
    fs = AsyncVirtualFileSystem(storage=storage) if storage is not None else AsyncVirtualFileSystem()
    try:
        for path, body in TREE.items():
            assert (await fs.write(path=path, content=body, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
        yield fs
    finally:
        await fs.close()


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(("line", "stdin", "stdout", "stderr"), LINES)
async def test_an_occupied_target_keeps_its_bytes(
    engine: str, line: str, stdin: bytes, stdout: str, stderr: str, tmp_path: Path
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        result = await fs.cli(f"{line}; echo st=$?", stdin=stdin, cwd="/w", authority=ADA)
        assert (result.stdout, result.stderr) == (stdout, stderr)
        for path, body in TREE.items():
            read = await fs.read(path, authority=SYSTEM)
            assert read.success, path
            assert read.rows[0].content == body, path
