"""What the verbs a door would offer answer a named caller, as JSON, and what a refusal tells of other files.

Asks, of vfs on this branch (no program runs; wasiverse is not installed here):
A. the JSON shape (`to_payload`) and size of `search`, `glob`, `grep`, `read`, `stat`, `ls`, `write`,
   `edit`, `delete` answers for a caller granted `read` at two files of /work and `read_write` at /work/out;
B. a batch read and a batch write mixing allowed, hidden and absent paths: whether one refusal
   tells of another file, and whether the batch is all-or-nothing;
C. whether an error's text or data carries a path or a count the caller could not learn;
D. what `search`, `glob` and `grep` return for a caller who holds nothing beneath a hidden file;
F. whether a refusal under a hidden directory names it differently from one under an absent directory;\nE. how many statements a read of 10,000 paths and a glob over 10,000 files issue, and the size of
   the read's JSON answer.

Run from the repository root:

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13/part_13_what_each_verb_answers_a_door_caller.py

It counts and prints; it times nothing.
"""

import asyncio
import json

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


def j(res, *, include_bytes=True, max_errors=None):
    return res.to_payload(include_bytes=include_bytes, max_errors=max_errors)


def show(label, res, limit=700):
    p = j(res)
    text = json.dumps(p)
    print(f"--- {label}: success={res.success} rows={len(getattr(res, 'rows', []) or [])} json_bytes={len(text)} keys={sorted(p)}")
    print("   ", text[:limit])


async def main():
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/notes.md", content="the budget for the quarter is set\nalpha beta\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/plan.md", content="a plan names the budget once\n", authority=SYSTEM)
    await fs.write(path="/work/out/keep.txt", content="keep\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/secret/budget.md", content="the secret budget is 9 million\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/budget.md", content="private budget figures\n", parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for d in ("/work/notes.md", "/work/plan.md", "/work/many"):
        pass
    assert (await fs.grant("/work/notes.md", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/work/plan.md", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/work/out", "ann", "read_write", authority=SYSTEM)).success
    g = await fs.grants("/work/secret/budget.md", authority=SYSTEM)
    print("grants at the hidden file:", j(g)["success"], [ (r.get("principal_id"), r.get("level")) for r in j(g).get("rows", [])][:4])
    print("ann's stat of the hidden file:", j(await fs.stat("/work/secret/budget.md", authority=ANN)).get("errors"))

    print("\n== A and D. each verb as ann")
    try:
        show("search 'budget'", await fs.search("budget", authority=ANN))
    except Exception as e:  # noqa: BLE001
        print("search raised", type(e).__name__, str(e)[:200])
    show("glob '**/*.md'", await fs.glob("**/*.md", authority=ANN))
    show("grep 'budget'", await fs.grep("budget", authority=ANN))
    show("grep 'budget' paths=/work/secret", await fs.grep("budget", paths=["/work/secret"], authority=ANN))
    show("stat /work/notes.md", await fs.stat("/work/notes.md", authority=ANN))
    show("ls /work", await fs.ls("/work", authority=ANN))
    r = await fs.read("/work/notes.md", authority=ANN)
    show("read one", r)
    vid = r.rows[0].vid if r.rows and hasattr(r.rows[0], "vid") else None
    print("    vid read:", vid)

    print("\n== B and C. batches that mix allowed, hidden and absent paths")
    show("read paths=[notes, secret, private, absent]", await fs.read(paths=["/work/notes.md", "/work/secret/budget.md", "/private/budget.md", "/work/none.md"], authority=ANN), 1500)
    show(
        "write batch [out/a ok, notes refused, secret refused, private refused]",
        await fs.write(
            [Entry(path="/work/out/a.txt", content="a\n"), Entry(path="/work/notes.md", content="x\n"),
             Entry(path="/work/secret/budget.md", content="x\n"), Entry(path="/private/budget.md", content="x\n")],
            authority=ANN,
        ),
        1500,
    )
    print("    /work/out/a.txt after the mixed batch:", j(await fs.stat("/work/out/a.txt", authority=SYSTEM)).get("success"))
    show("edit out/keep.txt guarded by a stale vid", await fs.edit("/work/out/keep.txt", old="keep", new="kept", if_vid="0" * 20, authority=ANN), 900)
    kv = (await fs.read("/work/out/keep.txt", authority=ANN)).rows[0].vid
    show("edit out/keep.txt guarded by its vid", await fs.edit("/work/out/keep.txt", old="keep", new="kept", if_vid=kv, authority=ANN), 900)
    show("delete secret (hidden) and private", await fs.delete(paths=["/work/secret/budget.md", "/private/budget.md"], authority=ANN), 900)
    show("write with if_vid to a hidden file", await fs.write(path="/work/secret/budget.md", content="x", if_vid="0" * 20, authority=ANN), 900)

    print("\n== F. a hidden directory against an absent one: what the refusal names")
    for target in ("/work/secret/budget.md", "/work/nodir/x.md", "/work/secret/none.md", "/nowhere/x.md"):
        e = j(await fs.read(target, authority=ANN))["errors"]
        print(f"    {target}: {[(x['kind'], x.get('path'), x.get('data')) for x in e]}")

    print("\n== E. 10,000 paths")
    many = [Entry(path=f"/work/many/f{i:05d}.txt", content="x" * 4000) for i in range(10_000)]
    w = await fs.write(many, parents=True, authority=SYSTEM)
    print("10,000-file batch written:", w.success, len(w.rows))
    assert (await fs.grant("/work/many", "ann", "read", authority=SYSTEM)).success
    engine = fs.mounts()[0].storage.engine.sync_engine
    count = {"n": 0}

    def note(*_a, **_k):
        count["n"] += 1

    for label, call in (
        ("read paths= 10,000", lambda: fs.read(paths=[e.path for e in many], authority=ANN)),
        ("glob /work/many/*.txt", lambda: fs.glob("/work/many/*.txt", authority=ANN)),
        ("stat paths= 10,000", lambda: fs.stat(paths=[e.path for e in many], authority=ANN)),
    ):
        count["n"] = 0
        event.listen(engine, "before_cursor_execute", note)
        try:
            res = await call()
        finally:
            event.remove(engine, "before_cursor_execute", note)
        text = json.dumps(j(res))
        print(f"{label}: success={res.success} rows={len(res.rows)} statements={count['n']} json_bytes={len(text)}")


asyncio.run(main())
