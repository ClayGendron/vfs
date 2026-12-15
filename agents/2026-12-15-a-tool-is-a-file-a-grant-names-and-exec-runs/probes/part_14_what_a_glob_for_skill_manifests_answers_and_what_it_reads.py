"""What `glob SKILL.md` answers a caller on `dev`, and what the storage reads to answer it.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_14_what_a_glob_for_skill_manifests_answers_and_what_it_reads.py

Written for part 14 as it stands after the ruling of 2026-12-15: no view is served, a skill is a
directory that holds a well-formed `SKILL.md`, and a builtin of the shell lists the skills a caller
may read. Nothing on `dev` is that builtin, so the probe runs the two public verbs it would call,
`glob` and `read`, and a sketch of the listing. The sketch is not the implementation.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path

import yaml
from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models import Entry
from vfs.skills import NAME_MAX, NAME_PATTERN
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MEMORY = "sqlite+aiosqlite:///:memory:"
MANIFEST = "SKILL.md"
HEAD_BYTES = 8_192
COLUMNS = frozenset({"path", "kind", "can_read"})
NAME_BY_LIKE = "vfs_entries.name LIKE ? ESCAPE '\\'"


def manifest(name: str, description: str = "") -> str:
    return f"---\nname: {name}\ndescription: {description or f'the {name} skill'}\n---\n\n# {name}\n\nneedle\n"


def shown(answer) -> str:  # noqa: ANN001
    rows = [
        f"{row.path}({row.kind}{'' if row.can_read is None else ',r' if row.can_read else ',-'})" for row in answer.rows
    ]
    errors = [f"{error.kind.value}@{error.path}" for error in answer.errors]
    return f"rows {rows} errors {errors} next_after {answer.next_after}"


def watch(fs: AsyncVirtualFileSystem) -> list[tuple[str, object]]:
    seen: list[tuple[str, object]] = []

    def note(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ANN202
        seen.append((statement, parameters))

    for mount in fs.mounts():
        event.listen(mount.storage.engine.sync_engine, "before_cursor_execute", note)
    return seen


def parsed(text: str, directory: str) -> tuple[str, str] | str:
    """The name and description of a manifest's text, or the reason it is no skill. A sketch."""
    if not text.startswith("---\n"):
        return "no frontmatter"
    end = text.find("\n---", 4)
    if end < 0:
        return "frontmatter not closed in what was read"
    try:
        front = yaml.safe_load(text[4:end])
    except yaml.YAMLError:
        return "frontmatter is not YAML"
    if not isinstance(front, dict):
        return "frontmatter is no mapping"
    name, description = front.get("name"), front.get("description")
    if not isinstance(name, str) or not NAME_PATTERN.match(name) or len(name) > NAME_MAX:
        return "no lawful name"
    if not isinstance(description, str) or not description.strip():
        return "no description"
    if name != directory:
        return f"name {name!r} is not the directory's"
    return name, " ".join(description.split())


# ---------------------------------------------------------------------------
# What the verbs answer
# ---------------------------------------------------------------------------


async def built() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=MEMORY))
    await fs.add_mount(DatabaseStorage(url=MEMORY), "/team", authority=SYSTEM)
    entries = [
        Entry(path=f"/skills/pdf/{MANIFEST}", kind="file", content=manifest("pdf", "Fill forms.\n  Use for PDFs.")),
        Entry(path="/skills/pdf/scripts/x.py", kind="file", content="print('x')\n"),
        Entry(path=f"/home/ann/notes/deep/er/review/{MANIFEST}", kind="file", content=manifest("review")),
        Entry(path=f"/team/tools/zed/{MANIFEST}", kind="file", content=manifest("zed")),
        Entry(path=f"/skills/hidden/{MANIFEST}", kind="file", content=manifest("hidden")),
        Entry(path=f"/skills/listonly/{MANIFEST}", kind="file", content=manifest("listonly")),
        Entry(path=f"/skills/plain/{MANIFEST}", kind="file", content="# No frontmatter\n\nneedle\n"),
        Entry(path=f"/skills/renamed/{MANIFEST}", kind="file", content=manifest("another-name")),
        Entry(path=f"/skills/gone/{MANIFEST}", kind="file", content=manifest("gone")),
        Entry(path=f"/skills/dirshaped/{MANIFEST}/inner.txt", kind="file", content="the manifest is a directory\n"),
        Entry(path="/skills/lower/skill.md", kind="file", content=manifest("lower")),
        Entry(path="/docs/readme.md", kind="file", content="not a skill\n"),
        Entry(path=f"/skills/wide/{MANIFEST}", kind="file", content=manifest("wide", "é" * 5_000)),
    ]
    wrote = await fs.write(entries=entries, parents=True, authority=SYSTEM)
    assert wrote.success, wrote.errors
    deleted = await fs.delete(f"/skills/gone/{MANIFEST}", authority=SYSTEM)
    assert deleted.success, deleted.errors
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.set_posture("/team", "read", authority=SYSTEM)
    await fs.set_posture("/skills/hidden", "none", authority=SYSTEM)
    await fs.set_posture("/skills/listonly", "list", authority=SYSTEM)
    return fs


async def the_verbs() -> None:
    print("## What `glob` and `read` answer\n")
    fs = await built()
    seen = watch(fs)
    for who, authority in (("the system", SYSTEM), ("ann", ANN)):
        for pattern in (MANIFEST, f"**/{MANIFEST}"):
            seen.clear()
            answer = await fs.glob(pattern, kind="file", columns=COLUMNS, authority=authority)
            print(f"- glob {pattern!r} kind=file as {who}: {len(seen)} statements; {shown(answer)}")
    scoped = await fs.glob(MANIFEST, paths=("/team",), kind="file", columns=COLUMNS, authority=ANN)
    print(f"- glob scoped to /team as ann: {shown(scoped)}")
    folded = await fs.glob("skill.md", kind="file", columns=COLUMNS, authority=ANN)
    print(f"- glob 'skill.md' as ann: {shown(folded)}")

    whole = [str(row.path) for row in (await fs.glob(MANIFEST, kind="file", authority=ANN)).rows]
    drained: list[str] = []
    after: str | None = None
    pages = 0
    while True:
        page = await fs.glob(MANIFEST, kind="file", limit=2, after=after, columns=COLUMNS, authority=ANN)
        pages += 1
        drained += [str(row.path) for row in page.rows]
        after = None if page.next_after is None else str(page.next_after)
        if after is None:
            break
    print(f"- glob paged at limit=2 as ann: {pages} pages; equal to the sorted whole: {drained == sorted(whole)}")

    seen.clear()
    heads = await fs.read(paths=sorted(whole), range=(0, HEAD_BYTES), authority=ANN)
    print(f"- read of the {len(whole)} manifests, range=(0, {HEAD_BYTES}), as ann: {len(seen)} statements")
    for row in heads.rows:
        text = row.content
        kind = type(text).__name__
        size = len(text.encode()) if isinstance(text, str) else len(text or b"")
        print(f"  - row {row.path}: content is {kind}, {size} bytes")
    for error in heads.errors:
        print(f"  - error {error.kind.value}@{error.path}")

    odd = await fs.read("/skills/wide/SKILL.md", range=(0, 29), authority=ANN)
    cut = odd.rows[0].content
    assert isinstance(cut, str)
    print(
        f"- read of /skills/wide/SKILL.md, range=(0, 29), which ends inside a character: {len(cut.encode())} bytes of str"
    )

    print("\n## A sketch of the listing, as ann\n")
    for row in heads.rows:
        directory = str(row.path).rsplit("/", 2)[-2]
        text = row.content if isinstance(row.content, str) else (row.content or b"").decode("utf-8", "replace")
        outcome = parsed(text, directory)
        where = str(row.path).rsplit("/", 1)[0]
        if isinstance(outcome, tuple):
            print(f"- {where}\\t{outcome[1][:60]}")
        else:
            print(f"- not listed, {where}: {outcome}")

    print("\n## A line today\n")
    for line in ("glob -t f SKILL.md", "type glob", "skills"):
        run = await fs.cli(line, authority=ANN)
        print(f"- `{line}`: status {run.exit_code}; stdout {run.stdout!r}; stderr {run.stderr!r}")
    await fs.close()


# ---------------------------------------------------------------------------
# What the storage reads
# ---------------------------------------------------------------------------


async def the_plan() -> None:
    print("\n## What SQLite reads for `glob SKILL.md`, by the size of the corpus\n")
    with tempfile.TemporaryDirectory() as scratch:
        for files in (2_000, 20_000):
            where = Path(scratch) / f"probe-{files}.db"
            fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{where}"))
            entries = [
                Entry(path=f"/docs/d{index // 100}/f{index}.md", kind="file", content="noise\n")
                for index in range(files)
            ]
            entries += [
                Entry(path=f"/docs/d{index}/s{index}/{MANIFEST}", kind="file", content=manifest(f"s{index}"))
                for index in range(10)
            ]
            for start in range(0, len(entries), 5_000):
                wrote = await fs.write(entries=entries[start : start + 5_000], parents=True, authority=SYSTEM)
                assert wrote.success, wrote.errors
            seen = watch(fs)
            answer = await fs.glob(MANIFEST, kind="file", limit=5, authority=SYSTEM)
            assert len(answer.rows) == 5, shown(answer)
            selects = [(sql, params) for sql, params in seen if sql.lstrip().upper().startswith("SELECT")]
            await fs.close()
            print(f"- {files:,} other `.md` files and 10 manifests; a page of 5 was {len(seen)} statements.")
            plain = sqlite3.connect(where)
            fetch = max(selects, key=lambda pair: len(pair[0]))
            assert fetch[0].count(NAME_BY_LIKE) == 1, fetch[0]
            by_equality = fetch[0].replace(NAME_BY_LIKE, "vfs_entries.name = ?")
            for label, ddl in (
                ("as `dev` builds the table", None),
                (
                    "with an index on (name, path) of the live rows",
                    "CREATE INDEX probe_name_path ON vfs_entries (name, path) WHERE deleted_at IS NULL",
                ),
                (
                    "with an index on (path) of the live rows named SKILL.md",
                    "CREATE INDEX probe_manifests ON vfs_entries (path) WHERE name = 'SKILL.md' AND deleted_at IS NULL",
                ),
            ):
                if ddl is not None:
                    plain.execute("DROP INDEX IF EXISTS probe_name_path")
                    plain.execute(ddl)
                    plain.execute("ANALYZE")
                for form, statement in (("as issued, the name by LIKE", fetch[0]), ("the name by =", by_equality)):
                    steps = [row[3] for row in plain.execute("EXPLAIN QUERY PLAN " + statement, fetch[1])]
                    print(f"  - {label}; {form}: {'; '.join(steps)}")
            if files == 2_000:
                print(f"  - the statement explained, its binds {fetch[1]!r}:")
                print("    " + " ".join(fetch[0].split())[:900])
            plain.close()


if __name__ == "__main__":
    asyncio.run(the_verbs())
    asyncio.run(the_plan())
