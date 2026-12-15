"""An owner id written as one path segment, a dotted name as a directory, and what an index pass does beneath ``/tmp``.

Run from the repository root:

    uv run --no-sync python <this file>

Three questions, each printed under its own heading. Nothing is asserted: the output is the finding.

1. Does one rule write every owner id (a principal's id of up to 255 characters, ``audience:<n>``
   or ``system``) as one segment a vfs path keeps exactly, so that two ids never give one segment?
2. Is a directory whose name holds a dot, as ``ada@example.com`` does, a directory to every verb?
3. On ``dev``, is a file beneath ``/tmp`` indexed by a rebuild and returned by a search?
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import unicodedata
from urllib.parse import unquote_to_bytes

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vfs import AsyncVirtualFileSystem, Authority
from vfs.authority import principal_id
from vfs.paths import MAX_PATH_LENGTH, MAX_SEGMENT_LENGTH, Path, normalize_path, parse_kind, validate_path
from vfs.session_ids import check_session_id
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
KEPT_ASCII = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._@:+")
DIGEST_LEAD = "="


# ---------------------------------------------------------------------------
# 1. The owner's segment
# ---------------------------------------------------------------------------


def kept_exactly(segment: str) -> bool:
    """Whether a vfs path keeps *segment* as one segment, byte for byte."""
    if not segment or "/" in segment or segment in {".", ".."}:
        return False
    if len(segment.encode("utf-8", "surrogatepass")) > MAX_SEGMENT_LENGTH:
        return False
    return normalize_path("/" + segment) == "/" + segment and validate_path("/" + segment)[0]


def escaped(owner_id: str, *, readable: bool) -> str:
    """*owner_id* with each character outside the kept set written as the ``%XX`` of its UTF-8 bytes.

    The kept set is :data:`KEPT_ASCII` less a leading dot. With *readable*, a character above ASCII is kept too.
    """
    out: list[str] = []
    for index, char in enumerate(owner_id):
        if (char in KEPT_ASCII and not (char == "." and index == 0)) or (readable and ord(char) > 127):
            out.append(char)
        else:
            out.extend(f"%{byte:02X}" for byte in char.encode("utf-8"))
    return "".join(out)


def owner_segment(owner_id: str) -> str:
    """The readable form where a path keeps it exactly, else the plain form, else ``=`` and a digest."""
    for readable in (True, False):
        made = escaped(owner_id, readable=readable)
        if kept_exactly(made):
            return made
    return DIGEST_LEAD + hashlib.sha256(owner_id.encode("utf-8")).hexdigest()


def read_back(segment: str) -> str | None:
    """The owner id a segment was written from, or ``None`` for a digest."""
    return None if segment.startswith(DIGEST_LEAD) else unquote_to_bytes(segment).decode("utf-8")


def show(what: str, owner_id: str) -> None:
    made = owner_segment(owner_id)
    lawful = "a lawful segment" if kept_exactly(made) else "NOT A LAWFUL SEGMENT"
    try:
        check_session_id(made)
    except Exception as refusal:
        lawful = f"REFUSED by the rule for one segment: {refusal}"
    back = read_back(made)
    round_trip = "a digest" if back is None else ("reads back" if back == owner_id else "DOES NOT READ BACK")
    given = repr(owner_id) if len(repr(owner_id)) <= 44 else f"{len(owner_id)} characters, {owner_id[:6]!r}..."
    shown = made if len(made) <= 44 else made[:41] + "..."
    print(f"- **{what}:** {given} gives `{shown}`, {len(made.encode())} bytes, {lawful}, {round_trip}")


def segments() -> None:
    print("## 1 an owner id as one segment\n")
    for what, owner_id in (
        ("a short id", "ann"),
        ("an audience", "audience:42"),
        ("the system", "system"),
        ("an e-mail address", "ada@example.com"),
        ("a plus address", "ann+work@example.com"),
        ("a slash", "auth0/ada"),
        ("a pipe, as some identity providers send", "auth0|5f7c8ec7"),
        ("a percent", "ann%2Fbob"),
        ("the escape of another id", "auth0%2Fada"),
        ("an equals sign first", "=abc"),
        ("a space inside and at the end", "ada lovelace "),
        ("a reserved segment", ".vfs"),
        ("two dots", ".."),
        ("a name in NFC", unicodedata.normalize("NFC", "josé")),
        ("the same name in NFD", unicodedata.normalize("NFD", "josé")),
        ("a right-to-left override", "ada‮gnp.exe"),
        ("a control character", "ada\x07"),
        ("a combining dot after a character that escapes to D", "x­̇"),
        ("255 kept characters", "a" * 255),
        ("255 slashes", "/" * 255),
        ("85 characters of three bytes", "中" * 85),
        ("255 characters of four bytes", "\U0001f600" * 255),
    ):
        assert principal_id(owner_id) is not None or owner_id in {"system"} or owner_id.startswith("audience:"), owner_id
        show(what, owner_id)

    # No two different ids give one segment: every pair drawn from hostile pieces, and each escape read back.
    pieces = ["a", "A", "/", "%", "%2F", "2F", "=", "+", ".", " ", "é", "é", "­", "̇", "D", ":"]
    seen: dict[str, str] = {}
    clashes = unreadable = unlawful = 0
    count = 0
    for size in (1, 2, 3, 4):
        for chosen in itertools.product(pieces, repeat=size):
            owner_id = "".join(chosen)
            if principal_id(owner_id) is None:
                continue
            count += 1
            made = owner_segment(owner_id)
            clashes += made in seen and seen[made] != owner_id
            seen[made] = owner_id
            unreadable += read_back(made) not in (None, owner_id)
            unlawful += not kept_exactly(made)
    digests = sum(1 for made in seen if made.startswith(DIGEST_LEAD))
    print(
        f"- **{count} ids of one to four hostile pieces:** {len(seen)} segments, {clashes} clashes, "
        f"{unlawful} not lawful, {unreadable} that read back as another id, {digests} digests"
    )
    longest = f"/tmp/{'a' * 255}/{'b' * 255}"
    print(
        f"- **the longest folder path:** {len(longest.encode())} bytes of the {MAX_PATH_LENGTH} a path may hold, "
        f"which leaves {MAX_PATH_LENGTH - len(longest.encode())} beneath it; a lawful path: {validate_path(longest)[0]}"
    )
    print(f"- **the folder of a digest and a made id:** {len('/tmp/=' + 'f' * 64 + '/ses_' + 'a' * 26)} bytes\n")


# ---------------------------------------------------------------------------
# 2 and 3. The live file system
# ---------------------------------------------------------------------------


def told(outcome: object) -> str:
    if getattr(outcome, "success", False):
        rows = getattr(outcome, "rows", None)
        return "ok" if rows is None else f"ok, {len(rows)} rows"
    return ", ".join(sorted({str(getattr(e.kind, "value", e.kind)) for e in outcome.errors}))  # type: ignore[attr-defined]


def engine_of(storage: object) -> AsyncEngine | None:
    """The storage's engine, found by its type among the attributes of the storage and its host."""
    for holder in (storage, getattr(storage, "_host", None)):
        for value in vars(holder).values() if holder is not None and hasattr(holder, "__dict__") else ():
            if isinstance(value, AsyncEngine):
                return value
    return None


async def counts(storage: object, path: str) -> str:
    engine = engine_of(storage)
    if engine is None:
        return "the engine was not found"
    async with engine.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT entry_id, chunked, indexable, encoded FROM vfs_entries WHERE path = :p"), {"p": path}
            )
        ).one()
        chunks = (
            await connection.execute(text("SELECT count(*) FROM vfs_chunks WHERE entry_id = :e"), {"e": row.entry_id})
        ).scalar_one()
    return f"chunked={bool(row.chunked)} indexable={bool(row.indexable)} encoded={bool(row.encoded)} chunk rows={chunks}"


async def live() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        print("## 2 a dotted name as a directory\n")
        folder = "/tmp/ada@example.com/thread-7.2"
        print(f"- the path's name alone reads `{folder}` as a {parse_kind(Path(folder))}")
        made = await fs.mkdir(folder, parents=True, authority=SYSTEM)
        print(f"- mkdir with parents -> {told(made)}: " + ", ".join(f"{row.path} is a {row.kind}" for row in made.rows))
        wrote = await fs.write(path=f"{folder}/out.txt", content="zebrafish lines of cut output\n", authority=SYSTEM)
        listed = await fs.ls(folder, authority=SYSTEM)
        stat = await fs.stat(folder, authority=SYSTEM)
        print(f"- write a file in it -> {told(wrote)}; ls -> {told(listed)}; stat says {stat.rows[0].kind}")
        deep = await fs.write(path="/tmp/b.c/d.e/f.txt", content="x\n", parents=True, authority=SYSTEM)
        kinds = await fs.stat(paths=["/tmp/b.c", "/tmp/b.c/d.e"], authority=SYSTEM)
        print(f"- write with parents beneath two dotted names -> {told(deep)}: " + ", ".join(f"{r.path} is a {r.kind}" for r in kinds.rows))
        as_file = await fs.write(path="/tmp/ada@example.com/thread-7.2", content="x\n", authority=SYSTEM)
        print(f"- a write of content at the folder's own path -> {told(as_file)}")

        print("\n## 3 an index pass beneath /tmp, on dev\n")
        await fs.write(path="/docs/a.md", content="zebrafish in a public page\n", parents=True, authority=SYSTEM)
        before = await fs.search("zebrafish", authority=SYSTEM)
        print(f"- before any rebuild: {await counts(storage, f'{folder}/out.txt')}")
        print(f"- search before any rebuild -> {told(before)}: {[str(row.path) for row in before.rows]}")
        rebuilt = await storage.rebuild()
        print(f"- rebuild -> {told(rebuilt)}")
        after = await fs.search("zebrafish", authority=SYSTEM)
        print(f"- after the rebuild: {await counts(storage, f'{folder}/out.txt')}")
        print(f"- search after the rebuild -> {told(after)}: {[str(row.path) for row in after.rows]}")
        grep = await fs.grep("zebrafish", paths=[folder], authority=SYSTEM)
        print(f"- grep under the folder after the rebuild -> {told(grep)}")
    finally:
        await fs.close()


segments()
asyncio.run(live())
