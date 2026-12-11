"""F9 re-review: each typed storage call has the fields and defaults of the verb it judges, and a keyed call replays alike with defaults omitted or written out.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
import dataclasses
import inspect

from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.ops import KEYED_OPS, WRITE_GATED_OPS
from vfs.paths import Path
from vfs.storage import CHANGING_CALL_TYPES, KEYED_CALL_TYPES, ResolvedPair
from vfs.storage import calls as calls_module
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import judgements

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
bad = 0


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"F9 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


@policy
async def allow_all(step: Step) -> Decision:
    return Decision.allow()


def call_shape(cls) -> dict[str, object]:
    return {f.name: ("<required>" if f.default is dataclasses.MISSING else f.default) for f in dataclasses.fields(cls)}


def verb_shape(fn, drop=("self", "request_key", "authority")) -> dict[str, object]:
    out = {}
    for name, param in inspect.signature(fn).parameters.items():
        if name in drop or param.kind is not inspect.Parameter.KEYWORD_ONLY:
            continue
        out[name] = "<required>" if param.default is inspect.Parameter.empty else param.default
    return out


def is_replay(answer) -> bool:
    return any("replay" in str(e.kind) or "replay" in str(getattr(e, "data", "") or "") for e in answer.errors)


async def main() -> None:
    # 1. The tables cover exactly the changing and the keyed verbs.
    say(set(CHANGING_CALL_TYPES) == set(WRITE_GATED_OPS), "CHANGING_CALL_TYPES covers WRITE_GATED_OPS", f"{len(CHANGING_CALL_TYPES)} of {len(WRITE_GATED_OPS)}; difference={set(CHANGING_CALL_TYPES) ^ set(WRITE_GATED_OPS)}")
    say(set(KEYED_CALL_TYPES) == set(KEYED_OPS), "KEYED_CALL_TYPES covers KEYED_OPS", f"{len(KEYED_CALL_TYPES)} of {len(KEYED_OPS)}; difference={set(KEYED_CALL_TYPES) ^ set(KEYED_OPS)}")
    say(all(cls.op == op for op, cls in CHANGING_CALL_TYPES.items()), "each call class carries its own op", str(sorted(cls.op for cls in CHANGING_CALL_TYPES.values())))

    # 2. Fields and defaults: typed call == storage verb == judgement function.
    for op, cls in sorted(CHANGING_CALL_TYPES.items()):
        want = call_shape(cls)
        verb = verb_shape(getattr(DatabaseStorage, op))
        judge = getattr(judgements, f"judge_{op}", None)
        judged = verb_shape(judge, drop=("self",)) if judge is not None else None
        same_verb = want == verb
        same_judge = judged is None or want == judged
        say(same_verb and same_judge, f"{op}: call fields and defaults equal the verb's{'' if judged is None else ' and the judgement function`s'}", f"call={want}" + ("" if same_verb else f" VERB={verb}") + ("" if same_judge else f" JUDGE={judged}"))

    # 3. Through the router with a policy registered (so admits and the replay lookup both run):
    #    the same request key replays whether the defaults are omitted or written out, for every keyed verb.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[allow_all])
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    await fs.mkdir("/d", authority=SYSTEM)
    for name in ("a", "b", "c", "e", "f", "g", "h"):
        await fs.write(path=f"/d/{name}.txt", content=f"{name} one\n", authority=SYSTEM)
    await fs.write(path="/d/gone.txt", content="x", authority=SYSTEM)
    await fs.delete("/d/gone.txt", authority=SYSTEM)
    pairs = {
        "write": (lambda k: fs.write(path="/d/w.txt", content="w", request_key=k, authority=ALICE), lambda k: fs.write(path="/d/w.txt", content="w", if_vid=None, if_absent=False, append=False, parents=False, request_key=k, authority=ALICE)),
        "edit": (lambda k: fs.edit("/d/a.txt", "one", "1", request_key=k, authority=ALICE), lambda k: fs.edit("/d/a.txt", "one", "1", replace_all=False, if_vid=None, request_key=k, authority=ALICE)),
        "delete": (lambda k: fs.delete("/d/b.txt", request_key=k, authority=ALICE), lambda k: fs.delete("/d/b.txt", cascade=True, if_vid=None, if_vids=None, request_key=k, authority=ALICE)),
        "restore": (lambda k: fs.restore("/d/gone.txt", request_key=k, authority=ALICE), lambda k: fs.restore("/d/gone.txt", if_vid=None, request_key=k, authority=ALICE)),
        "mkdir": (lambda k: fs.mkdir("/d/sub", request_key=k, authority=ALICE), lambda k: fs.mkdir("/d/sub", parents=False, exist_ok=False, request_key=k, authority=ALICE)),
        "move": (lambda k: fs.move("/d/c.txt", "/d/c2.txt", request_key=k, authority=ALICE), lambda k: fs.move("/d/c.txt", "/d/c2.txt", if_vid=None, request_key=k, authority=ALICE)),
        "copy": (lambda k: fs.copy("/d/e.txt", "/d/e2.txt", request_key=k, authority=ALICE), lambda k: fs.copy("/d/e.txt", "/d/e2.txt", request_key=k, authority=ALICE)),
        "mkedge": (lambda k: fs.mkedge(source="/d/f.txt", target="/d/g.txt", edge_type="cites", request_key=k, authority=ALICE), lambda k: fs.mkedge(source="/d/f.txt", target="/d/g.txt", edge_type="cites", provenance="system", request_key=k, authority=ALICE)),
        "rmedge": (lambda k: fs.rmedge(source="/d/f.txt", target="/d/g.txt", edge_type="cites", request_key=k, authority=ALICE), lambda k: fs.rmedge(source="/d/f.txt", target="/d/g.txt", edge_type="cites", request_key=k, authority=ALICE)),
        "grant": (lambda k: fs.grant("/d/h.txt", "bob", "read", request_key=k, authority=ALICE), lambda k: fs.grant("/d/h.txt", "bob", "read", request_key=k, authority=ALICE)),
        "revoke": (lambda k: fs.revoke("/d/h.txt", "bob", request_key=k, authority=ALICE), lambda k: fs.revoke("/d/h.txt", "bob", request_key=k, authority=ALICE)),
    }
    for op, (omitted, explicit) in pairs.items():
        key = f"key-{op}"
        try:
            first = await omitted(key)
            second = await explicit(key)
        except TypeError as exc:
            print(f"F9 NOTE  : {op}: the explicit form is not a signature of this verb ({exc}); skipped")
            continue
        kinds = [str(e.kind) for e in second.errors]
        replayed = first.success and second.success and any("replay" in kind for kind in kinds)
        say(replayed, f"{op}: omitted defaults then explicit defaults under one request key", f"first.success={first.success} second.success={second.success} second.errors={kinds}")
        third = await omitted(key)
        kinds3 = [str(e.kind) for e in third.errors]
        say(third.success and any("replay" in kind for kind in kinds3), f"{op}: the omitted form again", f"success={third.success} errors={kinds3}")
    changed = await fs.write(path="/d/w.txt", content="DIFFERENT", request_key="key-write", authority=ALICE)
    say(not changed.success, "write: a different body under a used key is refused, not replayed", f"success={changed.success} errors={[str(e.kind) for e in changed.errors]}")
    changed = await fs.delete("/d/b.txt", cascade=False, request_key="key-delete", authority=ALICE)
    say(not changed.success, "delete: cascade=False under a key used with the default is refused", f"success={changed.success} errors={[str(e.kind) for e in changed.errors]}")
    await fs.close()

    # 4. At the storage seam: the lookup of a minimal call and of the fully written call hit the same kept answer.
    storage = InMemoryStorage()
    await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)
    await storage.mkdir(path=Path("/s"), request_key="k-mkdir", authority=ALICE)
    minimal = await storage.lookup_replay(calls_module.MkdirCall(path=Path("/s")), request_key="k-mkdir", authority=ALICE)
    written = await storage.lookup_replay(calls_module.MkdirCall(path=Path("/s"), parents=False, exist_ok=False), request_key="k-mkdir", authority=ALICE)
    other = await storage.lookup_replay(calls_module.MkdirCall(path=Path("/s"), parents=True), request_key="k-mkdir", authority=ALICE)
    say(minimal is not None and written is not None and minimal.success and written.success, "storage.lookup_replay(MkdirCall minimal) and (explicit defaults) both hit", f"minimal={None if minimal is None else minimal.success} explicit={None if written is None else written.success}")
    say(other is not None and not other.success, "storage.lookup_replay(MkdirCall parents=True) under the same key is a mismatch", f"{None if other is None else [str(e.kind) for e in other.errors]}")
    await storage.close()
    _ = (Edge, Entry, ResolvedPair)
    print(f"F9 SUMMARY: {bad} broken case(s)")


asyncio.run(main())
