"""Part 5's facts about ``dev``: which rows carry a vid, what a stale precondition answers, and what the buffer holds.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_5_what_a_read_and_a_change_report_on_dev.py

It builds a file system in memory, calls its public verbs as the system
authority, runs shell lines through a router that notes each verb it is
asked, and puts rows behind on a kernel store in memory. It is not a
test: it asserts only its own set-up and is in no gate.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, RecordPlace
from vfs.kernel_store import BehindKind, KernelStore
from vfs.kernel_store.behind import BEHIND_CAPACITY, FLUSH_ROWS
from vfs.shell.host import run_line
from vfs.shell.invocation import host_error_code

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


def say(what: str, value: object) -> None:
    print(f"- **{what}:** {value}")


def told(outcome: Any) -> str:
    """An outcome in a few words: ``ok``, or each error's kind, whether it may be retried, and its data keys."""
    if outcome.success:
        return "ok"
    parts = []
    for error in outcome.errors:
        keys = sorted(error.data) if error.data else []
        parts.append(f"{error.kind.value} at {error.path} (retryable={error.retryable}, data keys={keys})")
    return "; ".join(parts)


class Noting:
    """A router that notes the name and the precondition of each verb a line asks, then asks the file system."""

    def __init__(self, fs: AsyncVirtualFileSystem) -> None:
        self._fs = fs
        self.asked: list[str] = []

    def __getattr__(self, name: str) -> Any:
        verb = getattr(self._fs, name)

        async def noted(*args: Any, **kwargs: Any) -> Any:
            marks = [key for key in ("append", "if_absent") if kwargs.get(key)]
            self.asked.append(name if not marks else f"{name}({', '.join(marks)})")
            return await verb(*args, **kwargs)

        return noted


class Holding(Noting):
    """A router that holds each change of one path to a vid, as a session's guard would."""

    def __init__(self, fs: AsyncVirtualFileSystem, path: str, vid: str) -> None:
        super().__init__(fs)
        self._path = path
        self._vid = vid

    def __getattr__(self, name: str) -> Any:
        verb = super().__getattr__(name)
        if name not in ("write", "edit", "delete", "move"):
            return verb

        async def held(*args: Any, **kwargs: Any) -> Any:
            named = args[0] if args else kwargs.get("path")
            if named == self._path and not kwargs.get("append"):
                kwargs["if_vid"] = self._vid
            return await verb(*args, **kwargs)

        return held


async def rows_and_vids(fs: AsyncVirtualFileSystem) -> None:
    print("\n## Which rows carry a vid\n")
    assert (await fs.write(path="/notes/plan.md", content="one\ntwo\nthree\n", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/notes/other.md", content="alpha\n", authority=SYSTEM)).success
    whole = (await fs.read("/notes/plan.md", authority=SYSTEM)).rows[0]
    say("a whole read's row", f"kind={whole.kind} version={whole.version} vid is 20 characters: {len(whole.vid or '') == 20}")
    narrowed = (await fs.read("/notes/plan.md", columns=frozenset({"content"}), authority=SYSTEM)).rows[0]
    say("a read with columns={'content'}", f"kind={narrowed.kind} version={narrowed.version} same vid: {narrowed.vid == whole.vid}")
    ranged = (await fs.read("/notes/plan.md", columns=frozenset({"content"}), range=(0, 3), authority=SYSTEM)).rows[0]
    say("a read with range=(0, 3)", f"version={ranged.version} same vid: {ranged.vid == whole.vid}")
    assert (await fs.write(path="/notes/plan.md", content="one\ntwo\nthree\nfour\n", authority=SYSTEM)).success
    now = (await fs.read("/notes/plan.md", authority=SYSTEM)).rows[0]
    old = (await fs.read("/notes/plan.md", version=1, authority=SYSTEM)).rows[0]
    say("a read with version=1 after a second write", f"version={old.version}, the live version is {now.version}, same vid as the live row: {old.vid == now.vid}")
    for name, call in (
        ("stat", fs.stat("/notes/plan.md", authority=SYSTEM)),
        ("ls", fs.ls("/notes", authority=SYSTEM)),
        ("tree", fs.tree("/notes", authority=SYSTEM)),
        ("glob", fs.glob("/notes/*.md", authority=SYSTEM)),
        ("grep", fs.grep("three", paths=["/notes"], allow_scan=True, authority=SYSTEM)),
    ):
        got = await call
        say(f"{name}", f"{len(got.rows)} rows, with a vid: {sum(1 for row in got.rows if row.vid)}" if got.success else told(got))
    missing = await fs.read("/notes/nothing.md", authority=SYSTEM)
    say("a read of a path that holds nothing", told(missing))
    beneath = await fs.read("/absent/dir/file.md", authority=SYSTEM)
    say("a read of a file beneath a directory that is not there", told(beneath))
    directory = await fs.read("/notes", authority=SYSTEM)
    say("a read of a directory", told(directory))
    both = await fs.read(paths=["/notes/plan.md", "/notes/nothing.md"], authority=SYSTEM)
    say("a read of two paths, one of which holds nothing", f"{len(both.rows)} row, and {told(both)}")


async def stale_preconditions(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What a precondition that is stale answers\n")
    assert (await fs.write(path="/w/a.md", content="a1\n", parents=True, authority=SYSTEM)).success
    seen = (await fs.read("/w/a.md", authority=SYSTEM)).rows[0].vid
    changed = await fs.write(path="/w/a.md", content="a2\n", authority=ANN)
    say("a rival's write as ann, with no precondition", f"{told(changed)}, status {changed.rows[0].status}")
    say("write with the vid shown before the rival's write", told(await fs.write(path="/w/a.md", content="mine\n", if_vid=seen, authority=SYSTEM)))
    say("edit with it", told(await fs.edit("/w/a.md", "a2", "mine", if_vid=seen, authority=SYSTEM)))
    say("delete with it", told(await fs.delete("/w/a.md", if_vid=seen, authority=SYSTEM)))
    say("move with it", told(await fs.move("/w/a.md", "/w/b.md", if_vid=seen, authority=SYSTEM)))
    say("the rival's body afterwards", repr((await fs.read("/w/a.md", authority=SYSTEM)).rows[0].content))
    assert (await fs.write(path="/w/dest.md", content="d1\n", authority=SYSTEM)).success
    dest = (await fs.read("/w/dest.md", authority=SYSTEM)).rows[0].vid
    assert (await fs.write(path="/w/dest.md", content="d2\n", authority=ANN)).success
    assert (await fs.write(path="/w/src.md", content="s\n", authority=SYSTEM)).success
    moved = await fs.move("/w/src.md", "/w/dest.md", replace=True, if_dest_vid=dest, authority=SYSTEM)
    say("move with replace=True and the vid the destination had before a rival's write", told(moved))
    copied = await fs.copy("/w/src.md", "/w/dest.md", replace=True, if_dest_vid=dest, authority=SYSTEM)
    say("copy with replace=True and the same stale vid", told(copied))
    assert (await fs.delete("/w/a.md", authority=ANN)).success
    say("write with the vid of a file a rival has deleted", told(await fs.write(path="/w/a.md", content="x\n", if_vid=seen, authority=SYSTEM)))
    say("edit with the vid of a file a rival has deleted", told(await fs.edit("/w/a.md", "a2", "x", if_vid=seen, authority=SYSTEM)))
    assert (await fs.write(path="/w/a.md", content="another file\n", authority=ANN)).success
    say("write with that vid after another file was made at the path", told(await fs.write(path="/w/a.md", content="x\n", if_vid=seen, authority=SYSTEM)))
    assert (await fs.write(path="/w/one.md", content="1\n", authority=SYSTEM)).success
    assert (await fs.write(path="/w/two.md", content="2\n", authority=SYSTEM)).success
    one = (await fs.read("/w/one.md", authority=SYSTEM)).rows[0].vid
    two = (await fs.read("/w/two.md", authority=SYSTEM)).rows[0].vid
    assert (await fs.write(path="/w/two.md", content="2 again\n", authority=ANN)).success
    batch = await fs.write(
        [Entry(path="/w/one.md", content="1 mine\n"), Entry(path="/w/two.md", content="2 mine\n"), Entry(path="/w/three.md", content="3\n")],
        if_vids={"/w/one.md": one, "/w/two.md": two},
        authority=SYSTEM,
    )
    say("a batch write of three entries with if_vids for two, one stale", f"{told(batch)}; rows written: {sum(1 for row in batch.rows if row.status in ('created', 'updated'))}")
    say("/w/one.md afterwards", repr((await fs.read("/w/one.md", authority=SYSTEM)).rows[0].content))
    say("/w/three.md afterwards", told(await fs.read("/w/three.md", authority=SYSTEM)))


async def own_changes(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What a change reports, and what moves a version\n")
    made = await fs.write(path="/c/log.md", content="first\n", parents=True, authority=SYSTEM)
    row = made.rows[0]
    say("a write that makes a file", f"status={row.status} kind={row.kind} version={row.version} has a vid: {bool(row.vid)}")
    shown = (await fs.read("/c/log.md", authority=SYSTEM)).rows[0]
    say("the vid a write reports is the vid a read then shows", row.vid == shown.vid)
    added = (await fs.write(path="/c/log.md", content="second\n", append=True, authority=SYSTEM)).rows[0]
    say("an append to it", f"status={added.status} version={added.version} a new vid: {added.vid != shown.vid}")
    stale = await fs.write(path="/c/log.md", content="third\n", append=True, if_vid=shown.vid, authority=SYSTEM)
    say("an append held to the vid from before the first append", told(stale))
    fresh = (await fs.write(path="/c/new.md", content="x\n", append=True, authority=SYSTEM)).rows[0]
    say("an append to a path that holds nothing", f"status={fresh.status} version={fresh.version}")
    same = (await fs.write(path="/c/new.md", content="x\n", authority=SYSTEM)).rows[0]
    say("a write of the body the file holds", f"status={same.status} same vid: {same.vid == fresh.vid}")
    bit = (await fs.chmod("/c/new.md", executable=True, authority=SYSTEM)).rows[0]
    say("chmod that sets the bit", f"status={bit.status} version={bit.version} a new vid: {bit.vid != fresh.vid}")
    edited = (await fs.edit("/c/new.md", "x", "y", authority=SYSTEM)).rows[0]
    say("an edit", f"status={edited.status} version={edited.version} has a vid: {bool(edited.vid)}")
    before = (await fs.stat("/c", authority=SYSTEM)).rows[0]
    assert (await fs.write(path="/c/child.md", content="c\n", authority=SYSTEM)).success
    after_child = (await fs.stat("/c", authority=SYSTEM)).rows[0]
    assert (await fs.edit("/c/child.md", "c", "d", authority=SYSTEM)).success
    after_edit = (await fs.stat("/c", authority=SYSTEM)).rows[0]
    say("a directory's version before a child is made, after, and after the child is edited", f"{before.version}, {after_child.version}, {after_edit.version}; the vid moved with the child made: {before.vid != after_child.vid}")
    moved = (await fs.move("/c/new.md", "/c/moved.md", authority=SYSTEM)).rows
    say("a move of a file returns", [(str(r.path), r.status, r.version, r.vid == edited.vid) for r in moved])
    gone = (await fs.delete("/c/moved.md", authority=SYSTEM)).rows
    say("a delete of a file returns", [(str(r.path), r.status) for r in gone])
    assert (await fs.write(path="/c/sub/deep.md", content="z\n", parents=True, authority=SYSTEM)).success
    deep = (await fs.read("/c/sub/deep.md", authority=SYSTEM)).rows[0]
    renamed = (await fs.move("/c/sub", "/c/sub2", authority=SYSTEM)).rows
    say("a move of a directory returns", [(str(r.path), r.kind, r.status) for r in renamed])
    there = (await fs.read("/c/sub2/deep.md", authority=SYSTEM)).rows[0]
    say("a file beneath a moved directory keeps its vid at its new path", there.vid == deep.vid)
    removed = (await fs.delete("/c/sub2", authority=SYSTEM)).rows
    say("a delete of a directory returns", [(str(r.path), r.kind, r.status) for r in removed])


async def ten_thousand(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A read of 10,000 paths, and 10,000 rows put behind\n")
    paths = [f"/big/f{number:05d}.md" for number in range(10_000)]
    assert (await fs.mkdir("/big", authority=SYSTEM)).success
    wrote = await fs.write([Entry(path=path, content="x\n") for path in paths], authority=SYSTEM)
    assert wrote.success, told(wrote)
    got = await fs.read(paths=paths, columns=frozenset({"content"}), authority=SYSTEM)
    say("a read of 10,000 paths returns", f"{len(got.rows)} rows, {sum(1 for row in got.rows if row.vid)} with a vid, {len({row.vid for row in got.rows})} distinct vids")

    written: Counter[str] = Counter()

    async def write(_store: KernelStore, _transaction: Any, rows: Any) -> None:
        written["flushes"] += 1
        written["rows"] += len(rows)
        written["largest"] = max(written["largest"], len(rows))

    store = KernelStore(RecordPlace.in_memory())
    kind = BehindKind("probe_stamps", write, key=("owner_id", "id", "path"))
    store.register_behind(kind)
    scope = ("ann", "thread-7")
    rows = [{"owner_id": "ann", "id": "thread-7", "path": str(row.path), "turn_number": 0, "vid": row.vid} for row in got.rows]
    say("the buffer's bound and the rows of one flush", f"{BEHIND_CAPACITY} and {FLUSH_ROWS}")
    store.put_behind(kind, rows, scope=scope)
    waiting = store.waiting_behind(kind, scope=scope)
    say("after one put of 10,000 rows, with no await", f"{len(waiting)} wait, {store.dropped} dropped")
    by_key = store.waiting_behind(kind, keys=[("ann", "thread-7", paths[0]), ("ann", "thread-7", "/big/none")])
    say("waiting_behind by two keys, one of them put", f"{len(by_key)} row")
    store.put_behind(kind, [{**rows[0], "vid": "f" * 20}], scope=scope)
    again = store.waiting_behind(kind, keys=[("ann", "thread-7", paths[0])])
    say("a second put of one key", f"{len(store.waiting_behind(kind, scope=scope))} wait, and the key's row holds the later vid: {again[0]['vid'] == 'f' * 20}")
    say("discard_behind of that key takes out", f"{store.discard_behind(kind, keys=[('ann', 'thread-7', paths[0])])} row")
    await store.drain(scope)
    say("after drain", f"{written['rows']} rows written in {written['flushes']} flushes, the largest of {written['largest']} rows, {store.dropped} dropped")
    other = [{**row, "id": "thread-8"} for row in rows]
    store.put_behind(kind, rows, scope=scope)
    store.put_behind(kind, other, scope=("ann", "thread-8"))
    say("two puts of 10,000 rows of two sessions with no await between", f"{len(store.waiting_behind(kind, scope=scope))} of the first wait, {len(store.waiting_behind(kind, scope=('ann', 'thread-8')))} of the second, {store.dropped} dropped")
    await store.drain()
    await store.close()


async def lines(fs: AsyncVirtualFileSystem) -> None:
    print("\n## The verbs a line asks of the router it is handed\n")
    assert (await fs.write(path="/sh/f.txt", content="a\nb\n", parents=True, authority=ANN)).success
    for line in (
        "cat /sh/f.txt",
        "sed -i s/a/z/ /sh/f.txt",
        "echo one > /sh/g.txt; echo two >> /sh/g.txt; echo three > /sh/g.txt",
        "[ -f /sh/f.txt ] && rm /sh/f.txt",
        "cp /sh/g.txt /sh/h.txt; mv /sh/h.txt /sh/i.txt",
        "ls /sh",
        "grep -r three /sh",
    ):
        router = Noting(fs)
        run = await run_line(router, line, ANN)  # type: ignore[arg-type]
        say(f"`{line}`", f"exit {run.exit_code}; asked {', '.join(router.asked)}")
    assert (await fs.write(path="/sh/k.txt", content="a\n", authority=ANN)).success
    shown = (await fs.read("/sh/k.txt", authority=ANN)).rows[0].vid
    assert (await fs.write(path="/sh/k.txt", content="rival\n", authority=ANN)).success
    for line in ("echo mine > /sh/k.txt", "sed -i s/rival/mine/ /sh/k.txt", "mv /sh/k.txt /sh/l.txt", "rm /sh/k.txt"):
        run = await run_line(Holding(fs, "/sh/k.txt", str(shown)), line, ANN)  # type: ignore[arg-type]
        kept = [(error.kind.value, error.severity.value, str(error.path)) for error in run.errors]
        say(f"`{line}` held to a vid the file has moved on from", f"exit {run.exit_code}; success {run.success}; stderr {run.stderr!r}; errors kept {kept}")
    say("the file afterwards", repr((await fs.read("/sh/k.txt", authority=ANN)).rows[0].content))
    say("the host error a line is handed for vfs.conflict, and for a child of it", f"{host_error_code('vfs.conflict')} and {host_error_code('vfs.conflict.changed')}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    print("# Part 5: what a read and a change report on `dev`")
    await rows_and_vids(fs)
    await stale_preconditions(fs)
    await own_changes(fs)
    await ten_thousand(fs)
    await lines(fs)
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
