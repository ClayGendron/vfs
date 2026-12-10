"""``cp`` and ``mv`` onto an occupied target, through the vfs host.

The shell's own checks speak first, in GNU's words. A file copied or moved onto a file replaces it,
as bash does: the ``copy`` and ``move`` verbs never replace, so the host reads the source and writes
its body over the target as the caller, and for ``mv`` then deletes the source. Every other
occupied target keeps its bytes.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Literal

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

REPLACED = {"/w/b": "new\n"}
MOVED = {"/w/b": "new\n", "/w/a": None}

LINES = [
    pytest.param("cp a b", b"", "st=0\n", "", REPLACED, id="cp-file"),
    pytest.param("mv a b", b"", "st=0\n", "", MOVED, id="mv-file"),
    pytest.param("cp -n a b", b"", "st=0\n", "", {}, id="cp-n"),
    pytest.param("mv -n a b", b"", "st=0\n", "", {}, id="mv-n"),
    pytest.param("cp -i a b", b"y\n", "st=0\n", "cp: overwrite 'b'? ", REPLACED, id="cp-i-yes"),
    pytest.param("mv -i a b", b"y\n", "st=0\n", "mv: overwrite 'b'? ", MOVED, id="mv-i-yes"),
    pytest.param("cp -i a b", b"", "st=1\n", "cp: overwrite 'b'? ", {}, id="cp-i-no-answer"),
    pytest.param("mv d e", b"", "st=1\n", "mv: cannot overwrite 'e/d': Directory not empty\n", {}, id="mv-dir-full"),
    pytest.param("cp -r d e", b"", "st=1\n", "cp: cannot create regular file 'e/d': File exists\n", {}, id="cp-r-dir"),
    pytest.param("cp -ri d e", b"", "st=1\n", "cp: overwrite 'e/d/f'? ", {}, id="cp-ri-no-answer"),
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


async def _bytes(fs: AsyncVirtualFileSystem, path: str) -> bytes | None:
    read = await fs.read(path, columns=frozenset({"content", "data"}), authority=SYSTEM)
    if not read.success:
        return None
    row = read.rows[0]
    return row.data if row.data is not None else (row.content or "").encode()


async def _is_bytes(fs: AsyncVirtualFileSystem, path: str) -> bool:
    read = await fs.read(path, columns=frozenset({"content", "data"}), authority=SYSTEM)
    return read.rows[0].data is not None


async def _executable(fs: AsyncVirtualFileSystem, path: str) -> bool:
    return (await fs.stat(path, authority=SYSTEM)).rows[0].executable is True


def _counted(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Count each call of the verbs a replacement may make."""
    counts: dict[str, int] = {}
    for name in ("copy", "move", "read", "write", "delete", "chmod"):
        real = getattr(fs, name)

        def spy(*args: Any, _name: str = name, _real: Any = real, **kwargs: Any) -> Any:
            counts[_name] = counts.get(_name, 0) + 1
            return _real(*args, **kwargs)

        monkeypatch.setattr(fs, name, spy)
    return counts


# ---------------------------------------------------------------------------
# What the caller sees, and what each file holds after
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(("line", "stdin", "stdout", "stderr", "changed"), LINES)
async def test_an_occupied_target_is_replaced_or_kept_as_bash_does(
    engine: str, line: str, stdin: bytes, stdout: str, stderr: str, changed: dict[str, str | None], tmp_path: Path
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        result = await fs.cli(f"{line}; echo st=$?", stdin=stdin, cwd="/w", authority=ADA)
        assert (result.stdout, result.stderr) == (stdout, stderr)
        for path, body in {**TREE, **changed}.items():
            assert await _bytes(fs, path) == (None if body is None else body.encode()), path


@pytest.mark.parametrize("engine", ENGINES)
async def test_cp_onto_a_file_writes_a_new_version_of_it(engine: str, tmp_path: Path) -> None:
    async with _seeded(engine, tmp_path) as fs:
        before = (await fs.stat("/w/b", authority=SYSTEM)).rows[0].version
        assert (await fs.cli("cp a b", cwd="/w", authority=ADA)).exit_code == 0
        after = (await fs.stat("/w/b", authority=SYSTEM)).rows[0].version
        assert before is not None
        assert after == before + 1


BODIES = [
    pytest.param(bytes(range(256)) * 4, id="every-byte"),
    pytest.param(b"a\x00b", id="nul"),
    pytest.param(b"abc\n", id="utf8-bytes"),
]


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("verb", ["cp", "mv"])
@pytest.mark.parametrize("body", BODIES)
async def test_a_bytes_row_lands_byte_for_byte_and_stays_bytes(
    engine: str, verb: str, body: bytes, tmp_path: Path
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        assert (await fs.write(path="/w/bin", data=body, authority=SYSTEM)).success
        result = await fs.cli(f"{verb} bin b; echo st=$?", cwd="/w", authority=ADA)
        assert (result.stdout, result.stderr) == ("st=0\n", "")
        assert await _bytes(fs, "/w/b") == body
        assert await _bytes(fs, "/w/bin") == (body if verb == "cp" else None)
        assert await _is_bytes(fs, "/w/b")


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("verb", ["cp", "mv"])
async def test_a_text_row_stays_text(engine: str, verb: str, tmp_path: Path) -> None:
    async with _seeded(engine, tmp_path) as fs:
        assert (await fs.cli(f"{verb} a b", cwd="/w", authority=ADA)).exit_code == 0
        assert not await _is_bytes(fs, "/w/b")


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("verb", "source_bit", "target_bit", "after"),
    [
        ("cp", False, True, True),
        ("cp", True, False, False),
        ("mv", True, False, True),
        ("mv", False, True, False),
    ],
)
async def test_cp_keeps_the_targets_bit_and_mv_carries_the_sources(
    engine: str, verb: str, source_bit: bool, target_bit: bool, after: bool, tmp_path: Path
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        assert (await fs.chmod("/w/a", executable=source_bit, authority=SYSTEM)).success
        assert (await fs.chmod("/w/b", executable=target_bit, authority=SYSTEM)).success
        assert (await fs.cli(f"{verb} a b", cwd="/w", authority=ADA)).exit_code == 0
        assert await _executable(fs, "/w/b") is after
        assert await _bytes(fs, "/w/b") == b"new\n"


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("verb", "calls"),
    [("cp", {"copy": 1, "read": 1, "write": 1}), ("mv", {"move": 1, "read": 1, "write": 1, "delete": 1})],
)
async def test_a_replacement_costs_one_call_of_each_verb_it_needs(
    engine: str, verb: str, calls: dict[str, int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        counts = _counted(fs, monkeypatch)
        assert (await fs.cli(f"{verb} a b", cwd="/w", authority=ADA)).exit_code == 0
        assert counts == calls


# ---------------------------------------------------------------------------
# A replacement is judged against the caller's rights and never half done
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _guarded(engine: str, tmp_path: Path) -> AsyncIterator[AsyncVirtualFileSystem]:
    """``/rw`` the caller may write, ``/ro`` only read; each holds an ``a`` and a ``b``."""
    async with _seeded(engine, tmp_path) as fs:
        for path, body in {"/rw/a": "rw-a\n", "/rw/b": "rw-b\n", "/ro/a": "ro-a\n", "/ro/b": "ro-b\n"}.items():
            assert (await fs.write(path=path, content=body, parents=True, authority=SYSTEM)).success
        assert (await fs.revoke("/", "ada", authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/rw", "ada", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/ro", "ada", "read", authority=SYSTEM)).success
        yield fs


GUARDED = {"/rw/a": b"rw-a\n", "/rw/b": b"rw-b\n", "/ro/a": b"ro-a\n", "/ro/b": b"ro-b\n"}


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("line", ["cp /rw/a /ro/b", "mv /rw/a /ro/b", "mv /ro/a /rw/b"])
async def test_a_replacement_the_caller_may_not_make_leaves_both_files(engine: str, line: str, tmp_path: Path) -> None:
    async with _guarded(engine, tmp_path) as fs:
        result = await fs.cli(f"{line}; echo st=$?", authority=ADA)
        assert result.stdout == "st=1\n"
        assert result.stderr.startswith(f"{line.split()[0]}: cannot ")
        for path, body in GUARDED.items():
            assert await _bytes(fs, path) == body, path


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("verb", "refused", "words", "target"),
    [
        ("cp", "read", "cp: cannot create regular file 'b': No such file or directory\n", b"old\n"),
        ("cp", "write", "cp: cannot create regular file 'b': No such file or directory\n", b"old\n"),
        ("mv", "delete", "mv: cannot move 'a' to 'b': No such file or directory\n", b"new\n"),
    ],
)
async def test_a_refused_step_of_a_replacement_is_reported_and_leaves_both_files(
    engine: str,
    verb: str,
    refused: str,
    words: str,
    target: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        real = getattr(fs, refused)

        async def refusing(*args: Any, **kwargs: Any) -> Any:
            kwargs["authority"] = SYSTEM
            if refused == "write":
                return await real(path="/nowhere/x", content="", authority=SYSTEM)
            return await real("/nowhere/x", authority=SYSTEM)

        monkeypatch.setattr(fs, refused, refusing)
        result = await fs.cli(f"{verb} a b; echo st=$?", cwd="/w", authority=ADA)
        monkeypatch.undo()
        assert (result.stdout, result.stderr) == ("st=1\n", words)
        assert await _bytes(fs, "/w/a") == b"new\n"
        assert await _bytes(fs, "/w/b") == target


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("line", "source_right", "words"),
    [
        ("cp /src/a /dst/b", "read", "cp: cannot create regular file '/dst/b': Permission denied\n"),
        ("mv /src/a /dst/b", "read_write", "mv: cannot move '/src/a' to '/dst/b': Permission denied\n"),
    ],
)
async def test_a_replacement_is_judged_as_the_caller_where_the_transfer_reaches_the_target(
    engine: str, line: str, source_right: Literal["read", "read_write"], words: str, tmp_path: Path
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        assert (await fs.write(path="/src/a", content="src-a\n", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/dst/b", content="dst-b\n", parents=True, authority=SYSTEM)).success
        assert (await fs.revoke("/", "ada", authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/src", "ada", source_right, authority=SYSTEM)).success
        assert (await fs.grant("/dst", "ada", "add", authority=SYSTEM)).success
        result = await fs.cli(f"{line}; echo st=$?", authority=ADA)
        assert (result.stdout, result.stderr) == ("st=1\n", words)
        assert await _bytes(fs, "/src/a") == b"src-a\n"
        assert await _bytes(fs, "/dst/b") == b"dst-b\n"


# ---------------------------------------------------------------------------
# A target that appears after the machine looked is kept: only a marked transfer replaces
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("line", "stdin", "words"),
    [
        pytest.param("cp -n a c", b"", "cp: cannot create regular file 'c': File exists\n", id="cp-n"),
        pytest.param("mv -n a c", b"", "mv: cannot move 'a' to 'c': File exists\n", id="mv-n"),
        pytest.param("cp -i a c", b"n\n", "cp: cannot create regular file 'c': File exists\n", id="cp-i-no"),
        pytest.param("cp a c", b"", "cp: cannot create regular file 'c': File exists\n", id="cp"),
        pytest.param("mv a c", b"", "mv: cannot move 'a' to 'c': File exists\n", id="mv"),
    ],
)
async def test_a_target_that_appears_after_the_look_is_kept(
    engine: str, line: str, stdin: bytes, words: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _seeded(engine, tmp_path) as fs:
        for name in ("copy", "move"):
            real = getattr(fs, name)

            async def appearing(*args: Any, _real: Any = real, **kwargs: Any) -> Any:
                assert (await fs.write(path="/w/c", content="appeared\n", authority=SYSTEM)).success
                return await _real(*args, **kwargs)

            monkeypatch.setattr(fs, name, appearing)
        result = await fs.cli(f"{line}; echo st=$?", stdin=stdin, cwd="/w", authority=ADA)
        monkeypatch.undo()
        assert (result.stdout, result.stderr) == ("st=1\n", words)
        assert await _bytes(fs, "/w/c") == b"appeared\n"
        assert await _bytes(fs, "/w/a") == b"new\n"
