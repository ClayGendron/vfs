"""The decided field, name rule and sentence, patched into a copy of the package, and what the copy answers and stores.

Run from the root of the repository. The script copies `src/vfs` to a temporary directory, patches the copy and runs
itself again on it; the checkout is never written. It answers four things: what each way of counting bytes does with a
lone surrogate, from a signed token on; what is kept of a name given as a subclass of `str`; what a keyed `revoke` sent
again under another name returns, on SQLite and on Postgres; and which tables the calls of the no-column test fill.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path as FsPath
from typing import Any

ROOT = FsPath.cwd()
POSTGRES = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"

RULE = """
def _name_refusal(value):
    if not isinstance(value, str):
        return "is not a str"
    text = str.__str__(value)
    if not text:
        return "is empty"
    if len(text) > MAX_SEGMENT_LENGTH or len(text.encode("utf-8", "surrogatepass")) > MAX_SEGMENT_LENGTH:
        return f"is longer than {MAX_SEGMENT_LENGTH} bytes in UTF-8"
    if " " in text:
        return "holds a space"
    whole = "/" + text
    if not lawful_name(text) or "/" in text or not validate_path(whole)[0] or normalize_path(whole) != whole:
        return "is not one segment of a path, written as a path keeps it"
    folded = text.casefold()
    if folded in _RESERVED_NAMES or folded == EVERYONE_NAME or folded.startswith(_RESERVED_PREFIXES):
        return "is reserved"
    return None


def printed_name(principal, among):
    among = tuple(among)
    sub = str.__str__(principal if isinstance(principal, str) else principal.sub)
    own = None if isinstance(principal, str) else principal.name
    held = {own} if own is not None else {p.name for p in among if p.sub == sub and p.name is not None}
    if len(held) != 1 or held == {sub}:
        return sub
    (name,) = held
    folded = name.casefold()
    shared = any(folded in (p.sub.casefold(), (p.name or "").casefold()) for p in among if p.sub != sub)
    return f"{name} ({sub})" if shared else name


"""
CHECK = """        if self.name is not None:
            if kind in ("system", "anonymous"):
                raise ValueError("the system and the anonymous principal take no name")
            why = _name_refusal(self.name)
            if why is not None:
                raise ValueError(f"a principal name {describe_name(self.name)} {why}")
            object.__setattr__(self, "name", str.__str__(self.name))
"""


def swap(file: FsPath, *pairs: tuple[str, str]) -> None:
    text = file.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, (file, old, text.count(old))
        text = text.replace(old, new)
    file.write_text(text)


def patch(vfs: FsPath) -> None:
    scopes = "    scopes: frozenset[str] = field(default_factory=frozenset)\n"
    last = 'are reserved for their own principal kinds, which take no other"\n            raise ValueError(msg)\n'
    banner = "# ---------------------------------------------------------------------------\n# The principal\n"
    swap(
        vfs / "authority.py",
        ("from vfs.paths import TMP_ROOT", "from vfs.paths import MAX_SEGMENT_LENGTH, TMP_ROOT"),
        (scopes, scopes + "    name: str | None = field(default=None, compare=False)\n"),
        (last, last + CHECK),
        (banner, RULE + banner),
    )
    rights = vfs / "storage/backends/database/rights.py"
    swap(
        rights,
        ("from vfs.authority import (\n", "from vfs.authority import (\n    printed_name,\n"),
        (
            'f"no grant held by {principal}"',
            'f"no grant held by {printed_name(principal, (*authority.subjects, authority.actor))}"',
        ),
    )


async def surrogate() -> None:
    from tests.support.tokens import lawful_claims, sign, verifier
    from vfs.authority import Principal
    from vfs.paths import byte_length

    claims: Any = await verifier().verify_token(sign(lawful_claims(preferred_username="a\ud800b")))
    value = claims["preferred_username"]
    print("## A lone surrogate\n")
    print(f"- the claim as the bundled verifier returns it: `{value!r}`")
    try:
        print(f"- `byte_length`: {byte_length(value)}")
    except UnicodeEncodeError as raised:
        print(f"- `byte_length` raises: {type(raised).__name__}; a `ValueError`: {isinstance(raised, ValueError)}")
    print(f"- counted with `surrogatepass`: {len(value.encode('utf-8', 'surrogatepass'))}")
    try:
        Principal("u-1", name=value)
    except ValueError as raised:
        print(f"- `Principal` raises {type(raised).__name__}: `{raised}`")

    class Lying(str):
        def __format__(self, spec: str) -> str:
            return "system"

        def __str__(self) -> str:
            return "system"

    name = Principal("u-1", name=Lying("ada")).name
    print("\n## A subclass of `str`\n")
    print(f"- given: prints `{Lying('ada')}`; kept: type `{type(name).__name__}`, prints `{name}`")


async def keyed(engine: str, storage: Any) -> None:
    from vfs.authority import Authority, Principal
    from vfs.paths import Path

    def said(answer: Any) -> str:
        return "; ".join(f"{e.kind.value} `{e.message}` {(e.data or {}).get('principal_id')}" for e in answer.errors)

    print(f"\n## A keyed `revoke` of no grant, on {engine}\n")
    first = Authority.of(Principal("u-4821", name="ada.lovelace"))
    renamed = Authority.of(Principal("u-4821", name="ada.king"))
    assert (await storage.first_touch()).success
    await storage.set_posture(path=Path("/"), posture="read_write", authority=Authority.system())
    asked: dict[str, Any] = {"path": Path("/"), "principal": "u-4821"}
    one = await storage.revoke(**asked, request_key="k", authority=first)
    two = await storage.revoke(**asked, request_key="k", authority=renamed)
    three = await storage.revoke(**asked, request_key="k-2", authority=renamed)
    print(f"- `ada.lovelace`, key `k`: {said(one)}")
    print(f"- `ada.king`, key `k`: {said(two)}")
    print(f"- `ada.king`, key `k-2`: {said(three)}")
    print(
        f"- the second answer is the first: {two == one}; and without its last record: {two.errors[:-1] == one.errors}"
    )


def holders(file: FsPath, words: tuple[str, ...]) -> dict[str, dict[str, int]]:
    """Per table that holds a row: its rows, and how many cells hold each word, as text or as bytes."""
    found: dict[str, dict[str, int]] = {}
    with sqlite3.connect(file) as opened:
        names = [n for (n,) in opened.execute("select name from sqlite_master where type='table' and name like 'vfs%'")]
        for table in sorted(names):
            rows = opened.execute(f'select * from "{table}"').fetchall()
            if rows:
                cells = [c if isinstance(c, bytes) else str(c).encode() for row in rows for c in row if c is not None]
                found[table] = {"rows": len(rows)} | {w: sum(w.encode() in c for c in cells) for w in words}
    return found


async def tables(directory: FsPath) -> None:
    from vfs import AsyncVirtualFileSystem, Authority, Principal, SQLiteStorage

    file = directory / "all.sqlite"
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(file)))
    ada, bea = Principal("u-4821", name="ada.lovelace"), Principal("u-9000", name="bea.king")
    helper = Principal("svc-77", kind="service", name="helper.bot")
    who = Authority.on_behalf_of({ada}, actor=helper)
    room = Authority.on_behalf_of({ada, bea}, actor=helper)
    await fs.set_posture("/", "read_write", authority=Authority.system())
    done = [
        await fs.mkdir("/p", authority=who),
        await fs.write(path="/p/a.txt", content="one", authority=who),
        await fs.edit("/p/a.txt", old="one", new="two", authority=who),
        await fs.grant("/p", "u-9000", "read", authority=who),
        await fs.write(path="/p/b.txt", content="gone", authority=who),
        await fs.delete("/p/b.txt", authority=who),
    ]
    assert all(answer.success for answer in done), done
    missing = await fs.revoke("/p", "u-4821", authority=Authority.of(ada))
    line = await fs.cli("revoke /p u-4821; echo status $?", authority=Authority.of(ada))
    session = await fs.session("t-1", authority=room)
    await session.start_turn("m-1")
    await session.cli("export said=$(echo kept-words); cd /p")
    await session.start_turn("m-2")
    await fs.close()
    words = ("u-4821", "svc-77", "ada.lovelace", "bea.king", "helper.bot", "kept-words", "no grant held by")
    print("\n## What the calls of the no-column test store, on a SQLite file\n")
    print(f"- the unkeyed `revoke` of no grant answers `{missing.errors[0].message}`")
    print(f"- the same as a line: stdout `{line.stdout!r}`, stderr `{line.stderr!r}`, errors {[e.message for e in line.errors]}\n")
    print(
        "| Table with a row | Rows | " + " | ".join(f"`{w}`" for w in words) + " |\n" + "|---" * (len(words) + 2) + "|"
    )
    found = holders(file, words)
    for table, held in found.items():
        print(f"| `{table}` | " + " | ".join(str(held[k]) for k in ("rows", *words)) + " |")
    print(
        f"\n- of the tables that name a principal, empty: "
        f"{[t for t in ('vfs_memberships', 'vfs_call_claims', 'vfs_audience_members', 'vfs_principal_closure') if t not in found]}"
    )


async def on_the_copy(directory: FsPath) -> None:
    import vfs
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from vfs import PostgresStorage, SQLiteStorage

    assert FsPath(str(vfs.__file__)).is_relative_to(directory), vfs.__file__
    await surrogate()
    lite = SQLiteStorage(path=str(directory / "keyed.sqlite"))
    await keyed("SQLite", lite)
    await lite.close()
    found = holders(directory / "keyed.sqlite", ("ada.lovelace", "ada.king"))
    print(
        f"- tables whose cells hold a name as plain bytes after it (a kept answer is compressed): { {t: h for t, h in found.items() if h['ada.lovelace'] or h['ada.king']} }"
    )
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine(POSTGRES)
    try:
        async with engine.begin() as made:
            await made.execute(text(f'create schema "{schema}"'))
        served = PostgresStorage(url=POSTGRES, schema=schema)
        await keyed("Postgres 16", served)
        await served.close()
    finally:
        async with engine.begin() as made:
            await made.execute(text(f'drop schema if exists "{schema}" cascade'))
        await engine.dispose()
    await tables(directory)


if len(sys.argv) > 1:
    sys.path[:0] = [sys.argv[1], str(ROOT)]
    asyncio.run(on_the_copy(FsPath(sys.argv[1]).resolve()))
else:
    with tempfile.TemporaryDirectory() as made_at:
        shutil.copytree(ROOT / "src/vfs", FsPath(made_at) / "vfs", ignore=shutil.ignore_patterns("__pycache__"))
        patch(FsPath(made_at) / "vfs")
        here = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        sys.exit(subprocess.run([sys.executable, __file__, made_at], env=here, timeout=500, check=False).returncode)
