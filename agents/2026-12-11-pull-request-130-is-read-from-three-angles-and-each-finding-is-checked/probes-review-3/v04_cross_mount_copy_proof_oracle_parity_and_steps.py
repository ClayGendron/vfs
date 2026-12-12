"""G2 and H4: the cross-mount copy's rights proof, as a caller with partial rights meets it.

Mounts `/`, `/m2` and `/m3`, each posture `none`. Callers: bob reads `/` and may only read `/m2/d/seen` (no right to
see the rest of `/m2`); carol reads `/` and writes `/m2`; eve has nothing; anonymous. Questions, each HOLDS or BROKEN:
  1. Existence: does a copy into `/m2` answer the same kinds whether or not a file exists at a destination the caller
     may not see, with a deny-all policy, an allow-all policy and none?
  2. Parity: for every caller and call, do the answer kinds and the final state equal the no-policy run under an
     allow-all policy, and are the answers of a deny-all run either equal or the policy's own refusal?
  3. What a policy is shown: no path the no-policy run refuses for rights (not_found, unauthenticated,
     permission_denied; a precondition such as `exists` is the policy's to see) appears in any step.
  4. Scale: the least of three counts of the statements an allow-all policy adds is equal at 30 and at 9,999 pairs
     over three cross-mount groups (all six counts are printed).

Run from the pull request worktree: uv run --no-sync python <this file>      (about two minutes)
"""

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.getcwd())

from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, DatabaseStorage, Decision, Entry, InMemoryStorage, Mutation, policy
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
CALLERS = {
    "bob": Authority.of(Principal("bob")),
    "carol": Authority.of(Principal("carol")),
    "eve": Authority.of(Principal("eve")),
    "anon": Authority.anonymous(),
}
POLICY = "vfs.permission_denied.policy"
bad = 0


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail[:240]}")


def make_policies(mode: str, seen: list):
    if mode == "none":
        return []

    @policy
    async def judge(step: Mutation) -> Decision:
        seen.append(step)
        return Decision.deny("closed") if mode == "deny" else Decision.allow()

    return [judge]


async def router(mode: str, seen: list, *, dest_exists: bool, storages=None) -> AsyncVirtualFileSystem:
    root, m2, m3 = storages or (InMemoryStorage(), InMemoryStorage(), InMemoryStorage())
    fs = AsyncVirtualFileSystem(storage=root, policies=make_policies(mode, seen))
    await fs.add_mount(m2, "/m2", authority=SYSTEM)
    await fs.add_mount(m3, "/m3", authority=SYSTEM)
    for mount in ("/", "/m2", "/m3"):
        assert (await fs.set_posture(mount, "none", authority=SYSTEM)).success
    for name in ("a", "b"):
        assert (await fs.write(path=f"/d/{name}.txt", content=name, parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/m3/d/c.txt", content="c", parents=True, authority=SYSTEM)).success
    assert (await fs.mkdir("/m2/d/seen", parents=True, authority=SYSTEM)).success
    if dest_exists:
        assert (await fs.write(path="/m2/d/hidden.txt", content="H", authority=SYSTEM)).success
    assert (await fs.grant("/", "bob", "read", authority=SYSTEM)).success
    assert (await fs.grant("/m2/d/seen", "bob", "read", authority=SYSTEM)).success
    assert (await fs.grant("/", "carol", "read", authority=SYSTEM)).success
    assert (await fs.grant("/m2", "carol", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/m3", "carol", "read", authority=SYSTEM)).success
    return fs


CALLS = {
    "single to hidden": lambda fs, who: fs.copy("/d/a.txt", "/m2/d/hidden.txt", authority=who),
    "single to hidden, replace": lambda fs, who: fs.copy("/d/a.txt", "/m2/d/hidden.txt", replace=True, authority=who),
    "batch to hidden": lambda fs, who: fs.copy(copies=[("/d/a.txt", "/m2/d/hidden.txt"), ("/d/b.txt", "/m2/d/new.txt")], authority=who),
    "batch to hidden, absent vid": lambda fs, who: fs.copy(
        copies=[("/d/a.txt", "/m2/d/hidden.txt")], replace=True, if_dest_vids={"/m2/d/hidden.txt": "absent"}, authority=who
    ),
    "four parts": lambda fs, who: fs.copy(
        copies=[("/d/a.txt", "/d/a2.txt"), ("/m3/d/c.txt", "/m3/d/c2.txt"), ("/d/b.txt", "/m2/d/b.txt"), ("/m3/d/c.txt", "/d/c.txt")],
        authority=who,
    ),
    "two groups": lambda fs, who: fs.copy(copies=[("/d/a.txt", "/m2/d/x.txt"), ("/m3/d/c.txt", "/m2/d/y.txt"), ("/d/b.txt", "/m3/d/z.txt")], authority=who),
}


async def state(fs) -> list:
    out = []
    for root in ("/", "/m2", "/m3"):
        tree = await fs.tree(root, authority=SYSTEM)
        out += sorted(str(r.path) for r in tree.rows)
    return out


async def run(mode: str, caller: str, call: str, dest_exists: bool):
    seen: list = []
    fs = await router(mode, seen, dest_exists=dest_exists)
    result = await CALLS[call](fs, CALLERS[caller])
    kinds = sorted((str(e.kind), str(e.path)) for e in result.errors)
    final = await state(fs)
    await fs.close()
    return kinds, final, seen


async def statements(count: int, with_policy: bool) -> int:
    with tempfile.TemporaryDirectory() as home:
        storages = tuple(DatabaseStorage(url=f"sqlite+aiosqlite:///{home}/{n}.sqlite") for n in ("r", "m2", "m3"))
        fs = await router("allow" if with_policy else "none", [], dest_exists=False, storages=storages)
        third = count // 3
        for root in ("/", "/m2", "/m3"):
            entries = [Entry(path=f"{root.rstrip('/')}/s/f{i}.txt", content="x") for i in range(third)]
            assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
        for mount in ("/", "/m2", "/m3"):
            assert (await fs.mkdir(f"{mount.rstrip('/')}/t", authority=SYSTEM)).success
            assert (await fs.grant(mount, "carol", "read_write", authority=SYSTEM)).success
        logs = [recorded(s) for s in storages]
        pairs = [(f"{a.rstrip('/')}/s/f{i}.txt", f"{b}/t/f{i}.txt") for a, b in (("/", "/m2"), ("/m2", "/m3"), ("/m3", "")) for i in range(third)]
        copied = await fs.copy(copies=pairs, authority=CALLERS["carol"])
        assert copied.success, copied.errors[:3]
        total = sum(len(log.verbs()) for log in logs)
        await fs.close()
        return total


async def main() -> None:
    # 1 and 2: existence and parity
    for caller in CALLERS:
        for call in CALLS:
            outcomes = {}
            for exists in (False, True):
                for mode in ("none", "allow", "deny"):
                    outcomes[(exists, mode)] = await run(mode, caller, call, exists)
            for exists in (False, True):
                none_k, none_s, _ = outcomes[(exists, "none")]
                allow_k, allow_s, _ = outcomes[(exists, "allow")]
                deny_k, deny_s, deny_seen = outcomes[(exists, "deny")]
                report(f"parity allow, {caller}, {call}, dest exists={exists}", (none_k, none_s) == (allow_k, allow_s), f"none={none_k} allow={allow_k}")
                deny_ok = deny_k == none_k or any(k == POLICY for k, _ in deny_k)
                report(f"parity deny, {caller}, {call}, dest exists={exists}", deny_ok, f"none={none_k} deny={deny_k}")
                if caller == "bob":
                    hidden_paths = [p for _, p in deny_k if "hidden" in p]
                    report(f"no hidden path in a refusal to bob, {call}, exists={exists}, deny", not hidden_paths or deny_k == none_k, f"{deny_k}")
            if caller == "bob":
                for mode in ("none", "allow", "deny"):
                    a = [k for k, _ in outcomes[(False, mode)][0]]
                    b = [k for k, _ in outcomes[(True, mode)][0]]
                    report(f"existence oracle, bob, {call}, {mode}", a == b, f"absent={a} present={b}")
            # 3: what the policy is shown
            for exists in (False, True):
                none_k = outcomes[(exists, "none")][0]
                rights = ("vfs.not_found", "vfs.unauthenticated", "vfs.permission_denied")
                refused_paths = {p for k, p in none_k if k in rights}
                for step in outcomes[(exists, "allow")][2]:
                    shown = {str(p) for p in step.paths}
                    leak = shown & refused_paths
                    report(f"step shows no refused path, {caller}, {call}, exists={exists}", not leak, f"shown={sorted(shown)} refused={sorted(refused_paths)}")
    # 4: scale
    # The three proofs run at once; a run now and then adds a few SELECTs, so the least of three runs is compared.
    small = [await statements(30, True) - await statements(30, False) for _ in range(3)]
    large = [await statements(9_999, True) - await statements(9_999, False) for _ in range(3)]
    report("statements an allow-all policy adds, 30 against 9,999 pairs over three groups", min(small) == min(large), f"{small} and {large}")
    print(f"total: {bad} broken")


asyncio.run(main())
