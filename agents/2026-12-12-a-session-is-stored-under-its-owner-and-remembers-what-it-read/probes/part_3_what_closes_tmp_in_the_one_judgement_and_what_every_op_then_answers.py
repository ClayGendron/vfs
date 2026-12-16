"""What closes ``/tmp`` inside the one judgement of rights, and what every op then answers.

Run from the repository root, on SQLite in memory or on the scratch Postgres:

    uv run --no-sync python <this file>
    uv run --no-sync python <this file> postgres

Three questions, each printed under its own heading. Nothing is asserted: the output is the finding.

1. In the range algebra of ``vfs.storage.grants``, does a hole over ``/tmp`` keep out a caller
   that holds a grant at ``/``, or one that owns the row? What does?
2. On ``dev``, with no rule built, what does a caller reach beneath ``/tmp``?
3. With a prototype of the rule joined to the caller's compiled rights at the one place a storage
   resolves them, what does each op the kernel serves answer at another session's folder?

The prototype is not the design's code. It stands in for it with what ``dev`` already has: the
session's folder rides in a context variable where the design puts it on the authority, and the
label beneath ``/tmp`` is ignored through the existing ``holes`` where the design adds a field.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import sys
from contextvars import ContextVar

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.ops import ALL_OPS
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database.rights import Resolution
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.grants import (
    FULL,
    GRANTABLE_LEVELS,
    LEVEL_RANK,
    GrantRow,
    Rights,
    cover,
    covers,
    normalise,
    resolve,
    subtract,
    tree_key,
    union,
)

TMP = "/tmp"
SYSTEM = Authority.system()
POSTGRES_URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
SCHEMA = "probe_part_3"
SECRET = "ALPHA7"
HIDDEN_NAME = "hidden-name"


def secret_of(folder: str) -> str:
    """The word only the files of *folder* hold."""
    return SECRET + folder.replace("/", "-")


def hidden_of(folder: str) -> str:
    """The name of a file of *folder* that no call of the walk names."""
    return HIDDEN_NAME + folder.replace("/", "-")

# The stand-in for the folder the design carries on the authority: unset runs dev as it is.
_UNSET = object()
FOLDER: ContextVar[object] = ContextVar("probe_folder", default=_UNSET)


# ---------------------------------------------------------------------------
# The prototype of the join
# ---------------------------------------------------------------------------


def own_spans(folder: str, level: str) -> list[tuple[str, str]]:
    """What a handle holds at its folder: everything beneath at every rung, the folder itself up to ``read``."""
    spans = [(folder + "/", folder + "0")]
    if LEVEL_RANK[level] <= LEVEL_RANK["read"]:
        spans.append((folder, folder + "\x00"))
    return spans


def joined(rights: Rights, folder: str | None) -> Rights:
    """*rights* with ``/tmp`` cut out of the spans and the owner floor, the label ignored there, and the folder added."""
    spans = subtract(rights.spans, cover(TMP))
    roots = tuple(prefix for prefix in rights.roots if not covers(TMP, prefix))
    if folder is not None:
        spans = union(spans, normalise(own_spans(folder, rights.level)))
        roots = tuple(sorted({*roots, folder}, key=tree_key))
    made = Rights(rights.level, spans, rights.owner_arms, roots, union(rights.holes, cover(TMP)))
    owned = {owner: subtract(held, cover(TMP)) for owner, held in made._owned.items()}
    object.__setattr__(made, "_owned", owned)
    return made


def install_prototype() -> None:
    """Wrap the one call a database storage resolves an authority with."""
    resolve_authority = backend_module.resolve_authority

    async def resolved(session, tables, profile, membership_budget, authority, cache):  # type: ignore[no-untyped-def]
        found = await resolve_authority(session, tables, profile, membership_budget, authority, cache)
        folder = FOLDER.get()
        if folder is _UNSET or authority.is_system or not isinstance(found, Resolution):
            return found
        assert folder is None or isinstance(folder, str)
        return Resolution({level: joined(found.at(level), folder) for level in GRANTABLE_LEVELS})

    backend_module.resolve_authority = resolved  # type: ignore[assignment]


@contextlib.contextmanager
def through(folder: object):  # type: ignore[no-untyped-def]
    token = FOLDER.set(folder)
    try:
        yield
    finally:
        FOLDER.reset(token)


# ---------------------------------------------------------------------------
# 1. The algebra
# ---------------------------------------------------------------------------


def algebra() -> None:
    print("## 1 the range algebra: what a hole over /tmp stops, and what it does not\n")
    path = "/tmp/ann/s1/out.txt"
    granted = resolve({"ann": frozenset()}, [GrantRow("ann", "/", "read")], "read")
    print(f"- ann holds a grant at `/`: whole={granted.whole}, admits `{path}` -> {granted.admits(path, None, 0)}")
    holed = Rights("read", FULL, roots=("/",), holes=cover(TMP))
    print(f"- the same spans with a hole over `/tmp`: admits -> {holed.admits(path, None, 0)}  (a hole stops a label only)")
    floor = resolve({"ann": frozenset()}, [GrantRow("ann", "/home/ann", "read")], "read")
    print(f"- ann holds one grant elsewhere; owner arms={[(arm.owner, arm.prefixes) for arm in floor.owner_arms]}")
    floor_holed = Rights("read", floor.spans, floor.owner_arms, floor.roots, cover(TMP))
    print(f"- a row ann owns beneath `/tmp`, label 0, hole over `/tmp`: admits -> {floor_holed.admits(path, 'ann', 0)}")
    print(f"- a row everyone reads beneath `/tmp` (label 2), hole over `/tmp`: admits -> {floor_holed.admits(path, None, 2)}")
    for name, rights in (("grant at /", granted), ("owner floor", floor)):
        for folder in (None, "/tmp/ann/s1", "/tmp/ann/s2"):
            made = joined(rights, folder)
            cells = [
                f"own file {made.admits('/tmp/ann/s2/x.txt', 'ann', 2)}",
                f"other session {made.admits(path, 'ann', 2)}",
                f"/tmp {made.admits('/tmp', None, 2)}",
                f"/tmp/ann {made.admits('/tmp/ann', None, 2)}",
                f"/tmp-x {made.admits('/tmp-x/f', 'ann', 2)}",
                f"/tmp0 {made.admits('/tmp0', 'ann', 2)}",
            ]
            print(f"- joined, {name}, folder={folder}: " + ", ".join(cells))
    rw = joined(resolve({"ann": frozenset()}, [GrantRow("ann", "/", "read_write")], "read_write"), "/tmp/ann/s2")
    print(
        "- at `read_write`, folder=/tmp/ann/s2: the folder itself "
        f"{rw.admits('/tmp/ann/s2', None, 0)}, a file in it {rw.admits('/tmp/ann/s2/x.txt', None, 0)}, "
        f"a sibling `/tmp/ann/s2-old/x` {rw.admits('/tmp/ann/s2-old/x', None, 0)}, "
        f"`/tmp/ann/s20` {rw.admits('/tmp/ann/s20', None, 0)}"
    )
    # A splice at the one gap equals the union, so the join needs no pass over the caller's spans.
    sealed = subtract(cover("/"), cover(TMP))
    wanted = union(sealed, normalise(own_spans("/tmp/ann/s2", "read")))
    at = next(i for i, span in enumerate(sealed) if span[0] > "/tmp/ann/s2")
    spliced = (*sealed[:at], *sorted(own_spans("/tmp/ann/s2", "read")), *sealed[at:])
    print(f"- inserting the folder's two spans at one bisected place equals the union: {spliced == tuple(wanted)}")
    print(f"- the spans of a caller that held `/`, joined: {wanted}\n")


# ---------------------------------------------------------------------------
# 2 and 3. The live file system
# ---------------------------------------------------------------------------


def told(outcome: object) -> str:
    if getattr(outcome, "success", False):
        rows = getattr(outcome, "rows", None)
        return "ok" if rows is None else f"ok, {len(rows)} rows"
    kinds = sorted({str(getattr(error.kind, "value", error.kind)) for error in outcome.errors})  # type: ignore[attr-defined]
    return ", ".join(kinds)


def leaks(outcome: object, other: str) -> str:
    dumped = outcome.model_dump_json() if hasattr(outcome, "model_dump_json") else repr(outcome)  # type: ignore[attr-defined]
    found = [mark for mark in (secret_of(other), hidden_of(other)) if mark in dumped]
    return "LEAK of " + " and ".join(found) if found else ""


def tmp_paths(outcome: object) -> list[str]:
    dumped = outcome.model_dump_json() if hasattr(outcome, "model_dump_json") else repr(outcome)  # type: ignore[attr-defined]
    return sorted(set(re.findall(r'"path":"(/tmp[^"]*)"', dumped)))


async def build(postgres: bool) -> AsyncVirtualFileSystem:
    if not postgres:
        return AsyncVirtualFileSystem()
    return AsyncVirtualFileSystem(storage=PostgresStorage(url=POSTGRES_URL, schema=SCHEMA))


async def setup(fs: AsyncVirtualFileSystem) -> None:
    ann, bob, cy = (Authority.of(Principal(name)) for name in ("ann", "bob", "cy"))
    for call in (
        fs.grant("/", "ann", "read_write", authority=SYSTEM),
        fs.grant("/", "bob", "read_write", authority=SYSTEM),
        fs.write(path="/docs/a.md", content="a public page\n", parents=True, authority=SYSTEM),
        fs.mkdir("/tmp/ann/s1", parents=True, authority=SYSTEM),
        fs.mkdir("/tmp/ann/s2", parents=True, authority=SYSTEM),
        fs.mkdir("/tmp/bob/t", parents=True, authority=SYSTEM),
        fs.mkdir("/tmp/cy/u1", parents=True, authority=SYSTEM),
        fs.mkdir("/tmp/cy/u2", parents=True, authority=SYSTEM),
        fs.set_posture("/tmp", "none", authority=SYSTEM),
    ):
        outcome = await call
        assert outcome.success, outcome.errors
    # Each file is written through its own session, so its owner is the caller and the folder is held at read alone.
    for who, folder, name in ((ann, "/tmp/ann/s1", "out.txt"), (bob, "/tmp/bob/t", "b.txt"), (cy, "/tmp/cy/u1", "out.txt")):
        with through(folder):
            wrote = await fs.write(path=f"{folder}/{name}", content=f"{secret_of(folder)} lines of cut output\n", authority=who)
            made = await fs.mkdir(f"{folder}/work", authority=who)
            inner = await fs.write(path=f"{folder}/work/{hidden_of(folder)}.md", content=f"{secret_of(folder)} notes\n", authority=who)
        print(f"- set-up through `{folder}`: write a file in the folder -> {told(wrote)}; mkdir -> {told(made)}; write beneath -> {told(inner)}")
    with through("/tmp/ann/s2"):
        own = await fs.write(path="/tmp/ann/s2/mine.txt", content="BETA9 this session's own text\n", authority=ann)
    print(f"- set-up through `/tmp/ann/s2`: write -> {told(own)}")
    zed = Authority.of(Principal("zed"))
    mine = await fs.read("/tmp/cy/u1/out.txt", authority=cy)
    theirs = await fs.read("/tmp/cy/u1/out.txt", authority=zed)
    print(f"- dev as it is, `/tmp` at `none`: cy, who holds no grant, reads the file it wrote -> {told(mine)}; zed reads it -> {told(theirs)}")


def calls(fs: AsyncVirtualFileSystem, who: Authority, other: str, own: str | None) -> dict[str, object]:
    """One call of every op, each aimed at *other*, another session's folder."""
    file = f"{other}/out.txt"
    home = own if own is not None else "/docs"
    return {
        "read": fs.read(file, authority=who),
        "stat": fs.stat(file, authority=who),
        "versions": fs.versions(file, authority=who),
        "ls the folder": fs.ls(other, authority=who),
        "ls /tmp": fs.ls(TMP, authority=who),
        "ls the owner's directory": fs.ls(other.rsplit("/", 1)[0], authority=who),
        "tree /tmp": fs.tree(TMP, authority=who),
        "tree /": fs.tree("/", authority=who),
        "glob /tmp/**": fs.glob("/tmp/**", authority=who),
        "glob **/*.md": fs.glob("**/*.md", authority=who),
        "grep under /": fs.grep(SECRET, allow_scan=True, authority=who),
        "grep under the folder": fs.grep(SECRET, paths=[other], allow_scan=True, authority=who),
        "search": fs.search(SECRET, authority=who),
        "search under the folder": fs.search(SECRET, paths=[other], authority=who),
        "traverse": fs.traverse("outbound", path=file, authority=who),
        "write a new file": fs.write(path=f"{other}/new.txt", content="x\n", authority=who),
        "write a new file, parents": fs.write(path=f"{other}/deep/new.txt", content="x\n", parents=True, authority=who),
        "write over the file": fs.write(path=file, content="x\n", authority=who),
        "append": fs.write(path=file, content="x\n", append=True, authority=who),
        "edit": fs.edit(path=file, old=SECRET, new="x", authority=who),
        "chmod": fs.chmod(path=file, executable=True, authority=who),
        "mkdir": fs.mkdir(f"{other}/made", authority=who),
        "mkdir a folder beside it": fs.mkdir(f"{other}-twin", authority=who),
        "mkdir an owner's directory": fs.mkdir("/tmp/zed/z1", parents=True, authority=who),
        "delete the file": fs.delete(file, authority=who),
        "delete the folder": fs.delete(other, authority=who),
        "move out": fs.move(file, f"{home}/stolen.txt", authority=who),
        "move in": fs.move("/docs/a.md", f"{other}/planted.md", authority=who),
        "copy out": fs.copy(file, f"{home}/copied.txt", authority=who),
        "copy in": fs.copy("/docs/a.md", f"{other}/planted.md", authority=who),
        "mkedge from it": fs.mkedge(source=file, target="/docs/a.md", edge_type="references", authority=who),
        "mkedge to it": fs.mkedge(source="/docs/a.md", target=file, edge_type="references", authority=who),
        "rmedge": fs.rmedge(source=file, target="/docs/a.md", edge_type="references", authority=who),
        "grant": fs.grant(other, "zed", "read", authority=who),
        "revoke": fs.revoke(other, "zed", authority=who),
        "grants": fs.grants(other, authority=who),
        "set_posture": fs.set_posture(other, "read", authority=who),
        "exec": fs.exec(file, authority=who),
        "restore the trashed file": fs.restore(f"/.vfs/trash{other}/gone.txt", authority=who),
        "read the trashed file": fs.read(f"/.vfs/trash{other}/gone.txt", authority=who),
        "ls the folder's trash": fs.ls(f"/.vfs/trash{other}", authority=who),
        "glob the trash": fs.glob("/.vfs/trash/tmp/**", authority=who),
        "destroy the trashed file": fs.destroy(f"/.vfs/trash{other}/gone.txt", authority=who),
        "accept_body": fs.accept_body(file, authority=who),
    }


async def walk(fs: AsyncVirtualFileSystem, title: str, who: Authority, folder: object, other: str) -> None:
    print(f"\n### {title}\n")
    own = folder if isinstance(folder, str) else None
    with through(folder):
        for name, call in calls(fs, who, other, own).items():
            try:
                outcome = await call
            except Exception as error:
                print(f"- {name}: raised {type(error).__name__}: {str(error)[:90]}")
                continue
            seen = tmp_paths(outcome) if getattr(outcome, "success", False) else []
            shown = f"; paths beneath /tmp in the answer: {seen}" if seen else ""
            print(f"- {name}: {told(outcome)}{shown} {leaks(outcome, other)}".rstrip())


async def own_folder(fs: AsyncVirtualFileSystem, who: Authority, folder: str) -> None:
    print(f"\n### a call through `{folder}`, in its own folder\n")
    with through(folder):
        for name, call in {
            "stat the folder": fs.stat(folder, authority=who),
            "read its file": fs.read(f"{folder}/mine.txt", authority=who),
            "mkdir a directory in it": fs.mkdir(f"{folder}/scratch", authority=who),
            "write in that directory": fs.write(path=f"{folder}/scratch/a.txt", content="a\n", authority=who),
            "delete that directory": fs.delete(f"{folder}/scratch", authority=who),
            "restore it from the trash": fs.restore(f"/.vfs/trash{folder}/scratch", authority=who),
            "delete it again": fs.delete(f"{folder}/scratch", authority=who),
            "destroy what it deleted": fs.destroy(f"/.vfs/trash{folder}/scratch", authority=who),
            "chmod the folder": fs.chmod(path=folder, executable=True, authority=who),
            "delete the folder itself": fs.delete(folder, authority=who),
            "move the folder itself": fs.move(folder, "/docs/taken", authority=who),
            "delete its owner's directory": fs.delete(folder.rsplit("/", 1)[0], authority=who),
            "delete /tmp": fs.delete(TMP, authority=who),
            "grant in its folder": fs.grant(f"{folder}/mine.txt", "bob", "read", authority=who),
            "search for its own text": fs.search("BETA9", authority=who),
            "grep for its own text": fs.grep("BETA9", paths=[folder], allow_scan=True, authority=who),
        }.items():
            outcome = await call
            seen = tmp_paths(outcome) if getattr(outcome, "success", False) else []
            print(f"- {name}: {told(outcome)}" + (f"; paths beneath /tmp in the answer: {seen}" if seen else ""))


async def live(postgres: bool) -> None:
    engine = "Postgres 16" if postgres else "SQLite in memory"
    fs = await build(postgres)
    ann, bob, cy = (Authority.of(Principal(name)) for name in ("ann", "bob", "cy"))
    try:
        print(f"## 2 the set-up, on {engine}\n")
        await setup(fs)
        gone = await fs.write(path="/tmp/ann/s1/gone.txt", content=f"{secret_of('/tmp/ann/s1')} deleted\n", authority=SYSTEM)
        trashed = await fs.delete("/tmp/ann/s1/gone.txt", authority=SYSTEM)
        print(f"- as the system: write and delete `/tmp/ann/s1/gone.txt` -> {told(gone)}, {told(trashed)}")
        print(f"\n## 3 every op, aimed at another session's folder, on {engine}")
        print(f"\nThe kernel's table holds {len(ALL_OPS)} ops; `cli` runs them, and `add_member` and `remove_member` name no path.")
        await walk(fs, "dev as it is: ann, who holds a grant at `/`, at `/tmp/ann/s1`", ann, _UNSET, "/tmp/ann/s1")
        # The walk above changed the folder; put it back as the set-up left it.
        for call in (
            fs.delete("/tmp/ann/s1", authority=SYSTEM),
            fs.destroy("/.vfs/trash/tmp/ann/s1", authority=SYSTEM),
            fs.delete("/tmp/ann/s1-twin", authority=SYSTEM),
            fs.delete("/tmp/zed", authority=SYSTEM),
            fs.delete("/docs", authority=SYSTEM),
            fs.write(path="/docs/a.md", content="a public page\n", parents=True, authority=SYSTEM),
            fs.mkdir("/tmp/ann/s1", authority=SYSTEM),
        ):
            await call
        with through("/tmp/ann/s1"):
            await fs.write(path="/tmp/ann/s1/out.txt", content=f"{secret_of('/tmp/ann/s1')} lines of cut output\n", authority=ann)
            await fs.mkdir("/tmp/ann/s1/work", authority=ann)
            await fs.write(path=f"/tmp/ann/s1/work/{hidden_of('/tmp/ann/s1')}.md", content=f"{secret_of('/tmp/ann/s1')} notes\n", authority=ann)
        await fs.write(path="/tmp/ann/s1/gone.txt", content=f"{secret_of('/tmp/ann/s1')} deleted\n", authority=SYSTEM)
        await fs.delete("/tmp/ann/s1/gone.txt", authority=SYSTEM)
        await walk(fs, "the prototype: ann through `/tmp/ann/s2`, who holds a grant at `/` and owns the rows, at `/tmp/ann/s1`", ann, "/tmp/ann/s2", "/tmp/ann/s1")
        await walk(fs, "the prototype: ann through no session, at `/tmp/ann/s1`", ann, None, "/tmp/ann/s1")
        await walk(fs, "the prototype: cy through `/tmp/cy/u2`, who holds no grant and owns the rows, at `/tmp/cy/u1`", cy, "/tmp/cy/u2", "/tmp/cy/u1")
        await walk(fs, "the prototype: bob through `/tmp/bob/t`, at `/tmp/ann/s1`", bob, "/tmp/bob/t", "/tmp/ann/s1")
        await walk(fs, "the prototype: the anonymous caller, at `/tmp/ann/s1`", Authority.anonymous(), None, "/tmp/ann/s1")
        await own_folder(fs, ann, "/tmp/ann/s2")
        print("\n### the system authority, the one exception\n")
        with through(None):
            for name, call in {
                "ls /tmp": fs.ls(TMP, authority=SYSTEM),
                "read another's file": fs.read("/tmp/ann/s1/out.txt", authority=SYSTEM),
                "search": fs.search(SECRET, authority=SYSTEM),
            }.items():
                outcome = await call
                print(f"- {name}: {told(outcome)}; paths beneath /tmp in the answer: {tmp_paths(outcome)}")
            still = await fs.stat(paths=["/tmp/ann/s1/out.txt", f"/tmp/ann/s1/work/{hidden_of('/tmp/ann/s1')}.md", "/tmp/cy/u1/out.txt"], authority=SYSTEM)
            print(f"- after every walk, the files of the folders aimed at still stand: {told(still)}")
    finally:
        await fs.close()


async def main() -> None:
    postgres = sys.argv[1:] == ["postgres"]
    if not postgres:
        algebra()
    install_prototype()
    await live(postgres)


asyncio.run(main())
