"""What two directories of skills answer on `dev`, and what a page of their merged names costs.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_14_what_two_skill_containers_answer_and_what_a_page_of_their_names_costs.py

Written for part 14. Nothing on `dev` serves `/.vfs/skills`, so the probe shows what the public verbs
answer for the rows a view would read, and counts the calls and the statements of a sketch of one page.
The sketch is not the implementation: it uses `ls` and `stat` as a caller would.
"""

from __future__ import annotations

import asyncio
import heapq
import inspect

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models import Entry
from vfs.paths import resolve_path
from vfs.skills import Skill
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MEMORY = "sqlite+aiosqlite:///:memory:"
CONTAINERS = ("/skills", "/team/skills")
MANIFEST = "SKILL.md"
COLUMNS = frozenset({"path", "kind", "can_read"})
VIEW = "/.vfs/skills"
ROOT_UNITS = ("a", "a-z", "a.", "pdf", "hidden", "listonly")
TEAM_UNITS = ("pdf", "hidden", "zed")


def manifest(name: str, where: str) -> str:
    return f"---\nname: {name}\ndescription: the {name} skill of {where}\n---\n\nneedle in {where}\n"


async def built() -> tuple[AsyncVirtualFileSystem, list[str]]:
    """A root storage with `/skills`, a second storage mounted at `/team` with `/team/skills`."""
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=MEMORY))
    team = DatabaseStorage(url=MEMORY)
    await fs.add_mount(team, "/team", authority=SYSTEM)
    entries = [
        Entry(path=f"/skills/{name}/{MANIFEST}", kind="file", content=manifest(name, "root")) for name in ROOT_UNITS
    ]
    entries += [
        Entry(path="/skills/pdf/scripts/x.py", kind="file", content="print('root')\n"),
        Entry(path="/skills/notaskill/readme.txt", kind="file", content="no manifest\n"),
        Entry(path="/skills/loose.md", kind="file", content="a file in the container\n"),
        Entry(path=f"/skills/dirshaped/{MANIFEST}/inner.txt", kind="file", content="the manifest is a directory\n"),
    ]
    entries += [
        Entry(path=f"/team/skills/{name}/{MANIFEST}", kind="file", content=manifest(name, "team"))
        for name in TEAM_UNITS
    ]
    entries += [Entry(path="/team/skills/pdf/only-team.txt", kind="file", content="needle in the losing copy\n")]
    wrote = await fs.write(entries=entries, parents=True, authority=SYSTEM)
    assert wrote.success, wrote.errors
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.set_posture("/team", "read", authority=SYSTEM)
    await fs.set_posture("/skills/hidden", "none", authority=SYSTEM)
    await fs.set_posture("/skills/listonly", "list", authority=SYSTEM)
    seen: list[str] = []

    def note(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ANN202
        seen.append(statement.split()[0])

    for mount in fs.mounts():
        event.listen(mount.storage.engine.sync_engine, "before_cursor_execute", note)
    return fs, seen


def shown(answer) -> str:  # noqa: ANN001
    rows = [
        f"{row.path}({row.kind}{'' if row.can_read is None else ',r' if row.can_read else ',-'})" for row in answer.rows
    ]
    errors = [f"{error.kind.value}@{error.path}" for error in answer.errors]
    return f"rows {rows} errors {errors} next_after {answer.next_after}"


# ---------------------------------------------------------------------------
# A sketch of one page of the merged names
# ---------------------------------------------------------------------------


class Stream:
    """The names of one container that hold a manifest file the caller is shown, in name order."""

    def __init__(
        self, fs: AsyncVirtualFileSystem, container: str, after: str | None, slice_: int, tally: dict[str, int]
    ) -> None:
        self.fs, self.container, self.slice, self.tally = fs, container, slice_, tally
        self.key: str | None = None if after is None else f"{container}/{after}"
        self.names: list[str] = []
        self.done = False

    async def head(self) -> str | None:
        while not self.names and not self.done:
            self.tally["ls"] += 1
            page = await self.fs.ls(self.container, after=self.key, limit=self.slice, columns=COLUMNS, authority=ANN)
            self.key = page.next_after
            self.done = self.key is None
            units = [str(row.path) for row in page.rows if row.kind == "directory"]
            if units:
                self.tally["stat"] += 1
                found = await self.fs.stat(
                    paths=[f"{unit}/{MANIFEST}" for unit in units], columns=COLUMNS, authority=ANN
                )
                files = {str(row.path) for row in found.rows if row.kind == "file"}
                self.names = [unit.rsplit("/", 1)[1] for unit in units if f"{unit}/{MANIFEST}" in files]
        return self.names[0] if self.names else None


async def page_of_names(
    fs: AsyncVirtualFileSystem, after: str | None, limit: int | None, slice_: int, tally: dict[str, int]
) -> tuple[list[tuple[str, str]], str | None]:
    """One page of `(name, winning container)`, and the key of the next page."""
    streams = [Stream(fs, container, after, slice_, tally) for container in CONTAINERS]
    page: list[tuple[str, str]] = []
    while limit is None or len(page) <= limit:
        heads = [(name, index) for index, stream in enumerate(streams) if (name := await stream.head()) is not None]
        if not heads:
            return page, None
        name, winner = heapq.nsmallest(1, heads)[0]
        for head, index in heads:
            if head == name:
                streams[index].names.pop(0)
        page.append((name, CONTAINERS[winner]))
    return page[:limit], page[limit - 1][0]


# ---------------------------------------------------------------------------
# The sections
# ---------------------------------------------------------------------------


async def the_names_absent() -> None:
    print("the names this part adds, on dev:")
    print(
        f"  skill_paths in the constructor: {'skill_paths' in inspect.signature(AsyncVirtualFileSystem.__init__).parameters}"
    )
    print(f"  Skill.to_entries parameters: {list(inspect.signature(Skill.to_entries).parameters)}")
    unit = Skill(name="pdf", description="Fill forms.", instructions="Steps.").to_entries()
    print(f"  Skill(...).to_entries() paths: {[str(entry.path) for entry in unit]}")
    fs = AsyncVirtualFileSystem()
    for verb in ("stat", "ls"):
        answer = await getattr(fs, verb)(VIEW, authority=SYSTEM)
        print(f"  {verb} {VIEW}: {shown(answer)}")
    granted = await fs.grant(f"{VIEW}/pdf", "bob", "read", authority=SYSTEM)
    print(f"  grant at {VIEW}/pdf: success {granted.success}, errors {[e.kind.value for e in granted.errors]}")
    listed = await fs.grants(f"{VIEW}/pdf", authority=SYSTEM)
    print(f"  grants at {VIEW}/pdf: {[(g.principal_id, g.path_prefix, g.level) for g in listed.grants or ()]}")
    wrote = await fs.write(path=f"{VIEW}/pdf/{MANIFEST}", content="x", parents=True, authority=SYSTEM)
    print(f"  write beneath {VIEW}: {[(e.kind.value, e.message) for e in wrote.errors]}")
    copied = await fs.copy(f"{VIEW}/pdf/{MANIFEST}", "/copy.md", authority=SYSTEM)
    print(f"  copy from beneath {VIEW}: {[(e.kind.value, e.message) for e in copied.errors]}")
    print(f"  locate {VIEW}/pdf, exists asked: {await fs.locate(f'{VIEW}/pdf', exists=True, authority=SYSTEM)}")
    for text in ("", "skills", "/skills/", "/a/.vfs/b"):
        print(f"  resolve_path({text!r}): {resolve_path(text).path}")
    await fs.close()


async def the_source_rows(fs: AsyncVirtualFileSystem, seen: list[str]) -> None:
    print(
        "\nthe source rows, as a named caller who holds read at / and /team, none at /skills/hidden, list at /skills/listonly:"
    )
    for path in CONTAINERS:
        print(f"  ls {path}: {shown(await fs.ls(path, columns=COLUMNS, authority=ANN))}")
    print(
        f"  tree /skills, paths in order: {[str(row.path) for row in (await fs.tree('/skills', authority=ANN)).rows]}"
    )
    candidates = [f"/skills/{name}/{MANIFEST}" for name in (*ROOT_UNITS, "notaskill", "dirshaped", "missing")]
    candidates += [f"/team/skills/{name}/{MANIFEST}" for name in TEAM_UNITS]
    seen.clear()
    answer = await fs.stat(paths=candidates, columns=COLUMNS, authority=ANN)
    print(f"  one stat of {len(candidates)} manifests in two mounts: statements {len(seen)}")
    print(f"    {shown(answer)}")
    for path in (
        f"/skills/hidden/{MANIFEST}",
        f"/skills/listonly/{MANIFEST}",
        f"/skills/dirshaped/{MANIFEST}",
        "/skills/pdf/scripts/missing.py",
    ):
        print(f"  read {path}: {shown(await fs.read(path, authority=ANN))}")
    seen.clear()
    hits = await fs.grep("needle", paths=("/skills/pdf", "/team/skills/zed", "/team/skills/hidden"), authority=ANN)
    print(
        f"  one grep scoped to three units in two mounts: statements {len(seen)}, paths {[str(row.path) for row in hits.rows]}, errors {[e.kind.value for e in hits.errors]}"
    )
    globbed = await fs.glob("**/*.py", paths=("/skills/pdf",), authority=ANN)
    print(f"  glob **/*.py scoped to /skills/pdf: {[str(row.path) for row in globbed.rows]}")


async def the_page(fs: AsyncVirtualFileSystem, seen: list[str]) -> None:
    print("\na page of the merged names, by the sketch:")
    whole, key = await page_of_names(fs, None, None, 1_000, {"ls": 0, "stat": 0})
    print(f"  whole: {whole}, key {key}")
    names = [name for name, _ in whole]
    print(
        f"  in order of the view path: {[f'{VIEW}/{name}' for name in names] == sorted(f'{VIEW}/{name}' for name in names)}"
    )
    for limit in (1, 2, 3):
        for slice_ in (1, 2, 1_000):
            paged: list[tuple[str, str]] = []
            after: str | None = None
            calls = 0
            while True:
                tally = {"ls": 0, "stat": 0}
                page, after = await page_of_names(fs, after, limit, slice_, tally)
                paged += page
                calls = max(calls, tally["ls"] + tally["stat"])
                if after is None:
                    break
            print(
                f"  limit {limit}, slice {slice_}: equal to the whole {paged == whole}, most calls for one page {calls}"
            )


async def a_large_container() -> None:
    print("\na container of 2,000 units, a page of 50:")
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=MEMORY))
    entries = [
        Entry(path=f"/skills/s{index:04d}/{MANIFEST}", kind="file", content=manifest(f"s{index:04d}", "root"))
        for index in range(2_000)
    ]
    assert (await fs.write(entries=entries, parents=True, authority=SYSTEM)).success
    await fs.set_posture("/", "read", authority=SYSTEM)
    seen: list[str] = []

    def note(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ANN202
        seen.append(statement.split()[0])

    event.listen(fs.mounts()[0].storage.engine.sync_engine, "before_cursor_execute", note)
    counts = []
    for after in (None, "/skills/s0999", None):
        seen.clear()
        page = await fs.ls("/skills", after=after, limit=50, columns=COLUMNS, authority=ANN)
        listed = len(seen)
        found = await fs.stat(paths=[f"{row.path}/{MANIFEST}" for row in page.rows], columns=COLUMNS, authority=ANN)
        counts.append((len(page.rows), listed, len(found.rows), len(seen) - listed))
    for (rows, listed, files, statted), where in zip(
        counts, ("from the start", "from the middle", "from the start again"), strict=True
    ):
        print(
            f"  {where}: ls answered {rows} rows in {listed} statements, stat answered {files} manifests in {statted} statements"
        )
    await fs.close()


async def a_scope_and_a_caller_with_no_name(fs: AsyncVirtualFileSystem) -> None:
    print("\na pattern beneath one unit, a key from elsewhere, an error's fields, and a caller with no name:")
    for pattern in ("scripts/*.py", "*.py", "/skills/pdf/scripts/*.py"):
        globbed = await fs.glob(pattern, paths=("/skills/pdf",), authority=ANN)
        print(f"  glob {pattern!r} scoped to /skills/pdf: {[str(row.path) for row in globbed.rows]}")
    hits = await fs.grep("needle", paths=("/skills/pdf",), globs=("scripts/*.py", "SKILL.md"), authority=ANN)
    print(f"  grep with globs scripts/*.py and SKILL.md, scoped to /skills/pdf: {[str(row.path) for row in hits.rows]}")
    page = await fs.tree("/skills/pdf", after=f"/skills/pdf/{MANIFEST}", limit=1, authority=ANN)
    print(
        f"  tree /skills/pdf after its manifest, limit 1: {[str(row.path) for row in page.rows]}, next_after {page.next_after}"
    )
    foreign = await fs.tree("/skills/pdf", after="/elsewhere/x", limit=1, authority=ANN)
    print(f"  tree /skills/pdf after /elsewhere/x: {[(error.kind.value, error.message) for error in foreign.errors]}")
    for path in (f"/skills/hidden/{MANIFEST}", f"/team/skills/pdf/{MANIFEST}/x"):
        for error in (await fs.read(path, authority=ANN)).errors:
            print(f"  read {path}: {error.kind.value}, path {error.path}, source {error.source}, data {error.data}")
    row = (await fs.stat(f"/skills/pdf/{MANIFEST}", authority=ANN)).rows[0]
    print(f"  the columns of a default stat row: {sorted(row.populated)}")
    nameless = Authority.anonymous()
    await fs.set_posture("/", "none", authority=SYSTEM)
    for label, call in (
        ("ls /skills", fs.ls("/skills", authority=nameless)),
        (
            "stat of two manifests",
            fs.stat(paths=(f"/skills/pdf/{MANIFEST}", f"/skills/zz/{MANIFEST}"), authority=nameless),
        ),
        ("ls /team/skills", fs.ls("/team/skills", authority=nameless)),
    ):
        print(f"  no name, {label}: {shown(await call)}")


async def main() -> None:
    await the_names_absent()
    fs, seen = await built()
    await the_source_rows(fs, seen)
    await the_page(fs, seen)
    await a_scope_and_a_caller_with_no_name(fs)
    await fs.close()
    await a_large_container()


asyncio.run(main())
