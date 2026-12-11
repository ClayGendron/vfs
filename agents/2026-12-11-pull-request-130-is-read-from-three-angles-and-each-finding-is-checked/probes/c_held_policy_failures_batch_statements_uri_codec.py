"""Held battery: (1) a policy that raises, returns a non-Decision, or is cancelled refuses the step and writes nothing;
(2) a 10,000-entry write, its keyed resend and a 10,000-path delete issue a bounded number of statements with and
without a policy (71 against 78, 11 against 11, 15 against 20 observed); (3) 200,000 fuzzed vfs:/// URIs decode to a
canonical path or raise ValueError, and every accepted one round-trips; (4) a keyed write resent by another caller,
by anonymous, or by a room is refused, and the answers are the same with and without a policy.

Run from the pull request worktree: uv run --no-sync python <this file>   (about 40 seconds)
"""
import asyncio, time, sys, os
from vfs import AsyncVirtualFileSystem, InMemoryStorage, Entry, policy, Decision, Step, Mutation, WriteStep, ReadStep
from vfs.authority import Authority, Principal
from sqlalchemy import event
SYSTEM = Authority.system(); ALICE = Authority.of(Principal("alice"))
calls = []
@policy
async def allow_all(step: Step) -> Decision:
    calls.append((step.verb, len(step.paths)))
    return Decision.allow()
@policy
async def boom(step: WriteStep) -> Decision:
    raise RuntimeError("policy bug with secret=hunter2")
@policy
async def wrong(step: WriteStep) -> Decision:
    return True  # type: ignore
@policy
async def none(step: WriteStep) -> Decision:
    return None  # type: ignore
@policy
async def slow(step: WriteStep) -> Decision:
    await asyncio.sleep(30); return Decision.allow()
@policy
async def reenter(step: WriteStep) -> Decision:
    r = await FS.read("/x.txt", authority=SYSTEM)
    return Decision.allow()
@policy
async def mutate(step: WriteStep) -> Decision:
    try:
        step.entries[0].content = "EVIL"  # type: ignore
        print("  mutated entry content in place")
    except Exception as e: print("  mutate refused:", type(e).__name__)
    try: object.__setattr__(step, "authority", SYSTEM); print("  authority swapped on step")
    except Exception as e: print("  setattr refused", type(e).__name__)
    return Decision.allow()
FS = None
def show(tag, r): print(tag, "success=", r.success, [f"{e.kind}:{e.message[:120]}" for e in r.errors][:3])
async def one(tag, pol, **kw):
    global FS
    fs = FS = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[pol])
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    try:
        r = await asyncio.wait_for(fs.write(path="/x.txt", content="hello", authority=ALICE), 3)
        show(tag, r)
    except BaseException as e:
        print(tag, "RAISED", type(e).__name__, str(e)[:100])
    r = await fs.read("/x.txt", authority=SYSTEM); print("   after:", r.success, [x.content for x in r.rows])
    await fs.close()
async def big(policies):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    eng = fs.mounts()[0].storage.engine if hasattr(fs.mounts()[0].storage, "engine") else None
    st = fs.mounts()[0].storage
    eng = getattr(st, "engine", None) or getattr(st, "_engine", None)
    n = [0]; biggest = [0]
    def before(conn, cursor, statement, parameters, context, executemany):
        n[0] += 1
        plen = len(parameters) if not executemany else max((len(p) for p in parameters), default=0)
        biggest[0] = max(biggest[0], plen)
    event.listen(eng.sync_engine, "before_cursor_execute", before)
    ents = [Entry(path=f"/b/d{i%100}/f{i}.txt", content=f"c{i}") for i in range(10000)]
    t = time.time(); r = await fs.write(ents, parents=True, authority=ALICE, request_key="k1"); w = time.time() - t
    s1 = n[0]
    t = time.time(); r2 = await fs.write(ents, parents=True, authority=ALICE, request_key="k1"); w2 = time.time() - t
    s2 = n[0] - s1
    n[0] = 0
    r3 = await fs.delete(paths=[e.path for e in ents], authority=ALICE)
    s3 = n[0]
    print(f"policies={len(policies)} write10k ok={r.success} rows={len(r.rows)} stmts={s1} max_params={biggest[0]} {w:.1f}s | resend ok={r2.success} stmts={s2} {w2:.1f}s | delete10k ok={r3.success} stmts={s3}")
    await fs.close()
async def main():
    for tag, pol in [("raise", boom), ("returns True", wrong), ("returns None", none), ("slow+cancel", slow), ("reenter", reenter), ("mutate", mutate)]:
        await one(tag, pol)
    await big([]); await big([allow_all]); print("policy calls:", calls[:6])
asyncio.run(main())
print('--- URI codec fuzz')

import random
from vfs.mcp.uri import vfs_uri, path_from_vfs_uri
from vfs.paths import Path, validate_path, resolve_path
random.seed(7)
ALPH = list("abAZ09-._~!$&'()*+,;=:@/% ") + ["%2F", "%2f", "%00", "%0A", "%20", "%E2%80%AE", "%C3%A9", "e%CC%81", "%FF", "%C0%AF", "%5C", "%2E", "%2e%2e", "..", ".", "//", "?", "#", "\\", "é", "\x00", "\n", "%", "%G1", "%1", ".vfs", "trash", "%7F", "%25", "%EF%BB%BF", "%E3%80%80"]
bad = 0; acc = 0; alias = 0
for i in range(200000):
    u = "vfs:///" + "".join(random.choice(ALPH) for _ in range(random.randint(0, 12)))
    try:
        p = path_from_vfs_uri(u)
    except ValueError:
        continue
    except BaseException as e:
        bad += 1; print("NON-VALUEERROR", repr(u), type(e).__name__, e); continue
    acc += 1
    s = str(p)
    ok, err = validate_path(s)
    r = resolve_path(s)
    if not ok or r.path is None or str(r.path) != s:
        alias += 1; print("ALIAS/INVALID accepted", repr(u), repr(s), ok, err, r)
    back = vfs_uri(s)
    if path_from_vfs_uri(back) != p:
        alias += 1; print("ROUNDTRIP", repr(u), repr(s), back)
    if any(ord(c) < 32 or ord(c) == 127 for c in s) and alias < 20:
        print("control char accepted:", repr(u), repr(s))
for u in ["vfs:///a%00b", "vfs:///a%0Ab", "vfs:///%E2%80%AEevil", "vfs:///e%CC%81", "vfs:///%C3%A9", "vfs:///a%5Cb", "vfs:///a%5C..%5Cb", "VFS:///a", "vfs://host/a", "vfs:/a", "vfs:////a", "vfs:///a/", "vfs:///%2e%2e/a", "vfs:///.vfs/trash/x", "vfs:///.vfs", "vfs:///a" + "/b" * 600, "vfs:///" + "%41" * 1100, "vfs:///a\u0000", "vfs:///\ud800"]:
    try: print("  ", repr(u[:50]), "->", repr(str(path_from_vfs_uri(u)))[:60])
    except Exception as e: print("  ", repr(u[:50]), "refused:", type(e).__name__, str(e)[:70])
print("accepted", acc, "non-ValueError", bad, "alias", alias)
print('--- keyed resend across callers')
from vfs import Mutation
SYSTEM = Authority.system(); BOB = Authority.of(Principal("bob"))
SVC_A = Authority.on_behalf_of({Principal("alice")}, actor=Principal("bot", kind="service"))
ROOM = Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("bot", kind="service"))
deny = [False]
@policy
async def gate(step: Mutation) -> Decision:
    return Decision.deny("frozen") if deny[0] else Decision.allow()
def show_keyed(tag, r): print(f"{tag:52s} success={r.success} rows={[(x.path, getattr(x,'vid',None) and 'vid') for x in r.rows]} errors={[str(e.kind) for e in r.errors]}")
async def run_keyed(policies):
    print("--- policies:", len(policies)); deny[0] = False
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    a = await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=ALICE, request_key="k1"); show_keyed("alice first", a)
    show_keyed("alice resend", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=ALICE, request_key="k1"))
    show_keyed("bob resend same key+args", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=BOB, request_key="k1"))
    show_keyed("anon resend same key+args", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=Authority.anonymous(), request_key="k1"))
    show_keyed("bot-for-alice resend", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=SVC_A, request_key="k1"))
    show_keyed("room(alice,bob) resend", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=ROOM, request_key="k1"))
    show_keyed("alice same key, other args", await fs.write(path="/priv/other.txt", content="B", parents=True, authority=ALICE, request_key="k1"))
    await fs.revoke("/", "alice", authority=SYSTEM)
    show_keyed("alice resend after revoke", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=ALICE, request_key="k1"))
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    deny[0] = True
    show_keyed("alice resend under deny policy", await fs.write(path="/priv/secret-name-7.txt", content="A", parents=True, authority=ALICE, request_key="k1"))
    show_keyed("alice fresh key under deny policy", await fs.write(path="/priv/secret-name-7.txt", content="A2", authority=ALICE, request_key="k2"))
    await fs.close()
asyncio.run(run_keyed([])); asyncio.run(run_keyed([gate]))
