"""Whether part 4's amended rule loses an update: the review's lost-update cases, re-run against a prototype.

Run from the repository root:

    timeout 120 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-4/part_4_whether_the_amended_guard_loses_an_update.py

It runs no program. Each step is the verb call the amended decisions say the provider makes, in their order: an open to
write is one `stat` (no stamp), the run's record is keyed by `normalize_path`, an append leaves the record, and every
commit carries the record's vid. `ProtoGuard` is a throwaway sketch, in this probe, of the amended `SessionGuard.write`,
`delete` and `move`: a given vid is sent; with `write_guard` on, a stamp holding another vid refuses first. It is not vfs
code. It counts and prints; it times nothing.
"""

import asyncio
import unicodedata

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.paths import normalize_path
from vfs.session_guard import SessionGuard, _Held, _worded  # noqa: PLC2701

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
COLS = frozenset({"content", "source", "size_bytes", "version", "content_hash"})
STAT = frozenset({"kind", "size_bytes", "version", "content_hash", "source"})


class ProtoGuard(SessionGuard):
    """The amended guard, sketched for this probe only."""

    async def write(self, entries=None, *, path=None, if_vid=None, **kw):  # noqa: ANN001, ANN003, ANN201
        if if_vid is None:
            return await super().write(entries, path=path, **kw)
        held = await self._held("write", [normalize_path(path)], None, kw.get("authority"))
        stamp = held.vids.get(normalize_path(path)) if isinstance(held, _Held) else None
        if if_vid != "absent" and stamp is not None and stamp != if_vid:
            return "REFUSED vfs.conflict.changed (stamp differs; nothing dispatched)"
        result = await self._fs.write(path=path, if_vid=if_vid, **kw)
        return await self._left(_worded(result, {normalize_path(path)}), None, {normalize_path(path): if_vid}, appended=bool(kw.get("append")))

    async def delete(self, path=None, paths=None, *, if_vid=None, **kw):  # noqa: ANN001, ANN003, ANN201
        held = await self._held("delete", [normalize_path(path)], None, kw.get("authority"))
        stamp = held.vids.get(normalize_path(path)) if isinstance(held, _Held) else None
        if if_vid is not None and stamp is not None and stamp != if_vid:
            return "REFUSED vfs.conflict.changed (stamp differs; nothing dispatched)"
        result = await self._fs.delete(path, if_vid=if_vid if if_vid is not None else stamp, **kw)
        return await self._left(_worded(result, {normalize_path(path)}), None)

    async def move(self, src=None, dest=None, moves=None, *, if_vid=None, if_dest_vid=None, replace=False, **kw):  # noqa: ANN001, ANN003, ANN201
        held = await self._held("move", [normalize_path(src), normalize_path(dest)], None, kw.get("authority"))
        vids = held.vids if isinstance(held, _Held) else {}
        for name, given in ((src, if_vid), (dest, if_dest_vid)):
            stamp = vids.get(normalize_path(name))
            if given is not None and given != "absent" and stamp is not None and stamp != given:
                return "REFUSED vfs.conflict.changed (stamp differs; nothing dispatched)"
        result = await self._fs.move(src, dest, replace=replace, if_vid=if_vid, if_dest_vid=if_dest_vid, **kw)
        return _worded(result, {normalize_path(src), normalize_path(dest)})


class Run:
    """The provider's record and its verb calls, as the amended decisions make them."""

    def __init__(self, router):  # noqa: ANN001
        self.router, self.seen = router, {}

    async def read(self, path):  # noqa: ANN001, ANN201
        r = await self.router.read(path, columns=COLS, authority=ANN)
        self.seen[normalize_path(path)] = r.rows[0].vid if r.rows else "absent"
        return r

    async def open_to_write(self, path):  # noqa: ANN001, ANN201
        key = normalize_path(path)
        r = await self.router.stat(path, columns=STAT, authority=ANN)
        vid = r.rows[0].vid if r.rows else "absent"
        if key in self.seen and self.seen[key] != vid:
            return "ESTALE at the open"
        self.seen[key] = vid
        return "opened"

    async def commit(self, path, body, *, append=False):  # noqa: ANN001, ANN201
        key = normalize_path(path)
        if append:
            r = await self.router.write(path=path, content=body, append=True, authority=ANN)
            return ans(r)
        guard = self.seen.get(key)
        kw = {"if_absent": True} if guard == "absent" else {"if_vid": guard}
        r = await self.router.write(path=path, content=body, authority=ANN, **kw)
        if not isinstance(r, str) and r.rows:
            self.seen[key] = r.rows[0].vid
        return ans(r)


def ans(r) -> str:  # noqa: ANN001
    if isinstance(r, str):
        return r
    if r.failures:
        return f"REFUSED {r.failures[0].kind}"
    return f"written v{r.rows[0].version}"


async def body(fs, path):  # noqa: ANN001, ANN201
    r = await fs.read(path, columns=frozenset({"content"}), authority=SYSTEM)
    return repr(r.rows[0].content) if r.rows else "absent"


async def guard_of(fs, name, *, write_guard=True):  # noqa: ANN001, ANN201
    sess = await fs.session(name, principal="ann", write_guard=write_guard)
    await sess.start_turn("t1")
    return ProtoGuard(fs, fs._kernel_store, sess._ref, fs._stamp_meter, write_guard=write_guard,  # noqa: SLF001
                      turn_number=sess.turn.number)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/seed.txt", content="s", parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success

    print("== A. the session was shown v1, another caller wrote v2, the program opens to write blind")
    g = await guard_of(fs, "a")
    await fs.write(path="/work/a.txt", content="v1\n", authority=SYSTEM)
    await g.read("/work/a.txt", columns=COLS, authority=ANN)
    await fs.write(path="/work/a.txt", content="v2 by another\n", authority=SYSTEM)
    run = Run(g)
    print("open:", await run.open_to_write("/work/a.txt"), "| commit:", await run.commit("/work/a.txt", "program\n"))
    print("store:", await body(fs, "/work/a.txt"))

    print("\n== B. the program read v1, another wrote v2, another call of the same session read v2")
    g = await guard_of(fs, "b")
    await fs.write(path="/work/b.txt", content="v1\n", authority=SYSTEM)
    run = Run(g)
    await run.read("/work/b.txt")
    await fs.write(path="/work/b.txt", content="v2 by another\n", authority=SYSTEM)
    await g.read("/work/b.txt", columns=COLS, authority=ANN)
    print("commit of the v1-based body:", await run.commit("/work/b.txt", "V1 UPPER\n"))
    print("store:", await body(fs, "/work/b.txt"))

    print("\n== B2. as B, but another call of the same session writes v2 itself")
    g = await guard_of(fs, "b2")
    await fs.write(path="/work/b2.txt", content="v1\n", authority=SYSTEM)
    run = Run(g)
    await run.read("/work/b2.txt")
    await g.write(path="/work/b2.txt", content="v2 by a line of the session\n", authority=ANN)
    print("commit of the v1-based body:", await run.commit("/work/b2.txt", "V1 UPPER\n"))
    print("store:", await body(fs, "/work/b2.txt"))

    print("\n== C. the program read v1, another appended, the program appended, then rewrites")
    run = Run(fs)
    await fs.write(path="/work/log.txt", content="line1\n", authority=SYSTEM)
    await run.read("/work/log.txt")
    await fs.write(path="/work/log.txt", content="other's line\n", append=True, authority=SYSTEM)
    print("append:", await run.commit("/work/log.txt", "program's line\n", append=True))
    print("open to rewrite:", await run.open_to_write("/work/log.txt"))
    print("commit regardless, with the record:", await run.commit("/work/log.txt", "line1\nprogram's line\nsummary\n"))
    print("store:", await body(fs, "/work/log.txt"))

    print("\n== C2. the same through a session")
    g = await guard_of(fs, "c")
    run = Run(g)
    await fs.write(path="/work/log2.txt", content="line1\n", authority=SYSTEM)
    await run.read("/work/log2.txt")
    await fs.write(path="/work/log2.txt", content="other's\n", append=True, authority=SYSTEM)
    print("append:", await run.commit("/work/log2.txt", "p\n", append=True), "| open:", await run.open_to_write("/work/log2.txt"),
          "| commit:", await run.commit("/work/log2.txt", "rewritten\n"))
    print("store:", await body(fs, "/work/log2.txt"))

    print("\n== D. write_guard off: the program read v1, opened, another wrote v2 before the close")
    g = await guard_of(fs, "d", write_guard=False)
    run = Run(g)
    await fs.write(path="/work/d.txt", content="v1\n", authority=SYSTEM)
    await run.read("/work/d.txt")
    print("open:", await run.open_to_write("/work/d.txt"))
    await fs.write(path="/work/d.txt", content="v2 by another\n", authority=SYSTEM)
    print("commit:", await run.commit("/work/d.txt", "program\n"))
    print("store:", await body(fs, "/work/d.txt"))

    print("\n== E. two spellings of one path: read in NFD, another writes, open to write in NFC")
    run = Run(fs)
    nfc, nfd = "/work/café.txt", unicodedata.normalize("NFD", "/work/café.txt")
    await fs.write(path=nfc, content="v1\n", authority=SYSTEM)
    await run.read(nfd)
    await fs.write(path=nfc, content="v2 by another\n", authority=SYSTEM)
    print("keys:", list(run.seen), "| open:", await run.open_to_write(nfc))

    print("\n== F. a never-read file: another writes between the program's open and its close")
    run = Run(fs)
    await fs.write(path="/work/f.txt", content="v1\n", authority=SYSTEM)
    print("open:", await run.open_to_write("/work/f.txt"))
    await fs.write(path="/work/f.txt", content="v2 by another\n", authority=SYSTEM)
    print("commit:", await run.commit("/work/f.txt", "program\n"), "| store:", await body(fs, "/work/f.txt"))

    print("\n== G. a created file: another creates it between the program's open and its close")
    run = Run(fs)
    print("open:", await run.open_to_write("/work/g.txt"))
    await fs.write(path="/work/g.txt", content="made by another\n", authority=SYSTEM)
    print("commit:", await run.commit("/work/g.txt", "program\n"), "| store:", await body(fs, "/work/g.txt"))

    print("\n== H. unlink and rename over a file the run read, after another changed it, through a session")
    g = await guard_of(fs, "h")
    run = Run(g)
    await fs.write(path="/work/h.txt", content="v1\n", authority=SYSTEM)
    await fs.write(path="/work/tmp.txt", content="tmp\n", authority=SYSTEM)
    await run.read("/work/h.txt")
    await fs.write(path="/work/h.txt", content="v2 by another\n", authority=SYSTEM)
    print("rename tmp over h:", ans(await g.move("/work/tmp.txt", "/work/h.txt", replace=True,
                                                 if_dest_vid=run.seen["/work/h.txt"], authority=ANN)))
    print("unlink h:", ans(await g.delete("/work/h.txt", cascade=False, if_vid=run.seen["/work/h.txt"], authority=ANN)))
    print("store:", await body(fs, "/work/h.txt"))


asyncio.run(main())
