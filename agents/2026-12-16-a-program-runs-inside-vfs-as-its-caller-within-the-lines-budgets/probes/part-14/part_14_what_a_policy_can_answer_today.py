"""What a policy can answer on this branch, and what a step that would ask meets today.

Asks: whether a policy has any answer but allow or deny; whether the file system has
`resume`, `jobs` or an interrupt kind; what a policy that waits for a person meets (its own
timeout, or the caller's deadline); what a stop raised as a `BaseException` does to the verb;
which status a kind the tree does not name gets; whether `exec` takes a request key; whether
the system authority's step reaches a policy; and which callers name a person.

Run from /home/user/vfs:
    timeout 60 uv run --no-sync python \
      agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_a_policy_can_answer_today.py
"""

from __future__ import annotations

import asyncio
import dataclasses

import vfs
from vfs import AsyncVirtualFileSystem, Authority, Decision, ErrorKind, Principal, WriteStep, policy
from vfs.ops import KEYED_OPS
from vfs.results.execution import exit_status
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))


class Asked(BaseException):
    """A stand-in for a stop a policy might raise."""


async def make(*policies):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=list(policies))
    await fs.add_mount(InMemoryStorage(), "/w", authority=SYSTEM)
    return fs


async def main() -> None:
    print("== A. what a Decision holds and what the file system offers")
    print("Decision fields:", [f.name for f in dataclasses.fields(Decision)])
    try:
        Decision(allowed=None)  # type: ignore[arg-type]
    except TypeError as exc:
        print("Decision(allowed=None):", type(exc).__name__, exc)
    names = sorted(n for n in dir(vfs) if any(w in n.lower() for w in ("interrupt", "approval", "resume", "job")))
    print("public names with interrupt/approval/resume/job:", names)
    fs = await make()
    print("fs has resume:", hasattr(fs, "resume"), " jobs:", hasattr(fs, "jobs"))
    print("ErrorKind members naming interrupt:", [k.value for k in ErrorKind if "interrupt" in k.value])
    print("'exec' in KEYED_OPS:", "exec" in KEYED_OPS)

    print("== B. a policy that waits for a person, under its default and a short timeout")
    never = asyncio.Event()

    @policy(name="waits", timeout=0.2)
    async def waits(step: WriteStep) -> Decision:
        await never.wait()
        return Decision.allow()

    print("default policy timeout:", vfs.decisions.POLICY_TIMEOUT_SECONDS)
    fs = await make(waits)
    out = await fs.write(path="/w/a.txt", content="x", authority=ALICE)
    err = out.errors[0]
    print("write under a waiting policy: success", out.success, "kind", err.kind, "| detail:", err.message)

    print("== C. a policy with a long timeout holds the verb until the caller's own deadline cancels it")

    @policy(name="waits_long", timeout=3600.0)
    async def waits_long(step: WriteStep) -> Decision:
        await never.wait()
        return Decision.allow()

    fs = await make(waits_long)
    try:
        await asyncio.wait_for(fs.write(path="/w/b.txt", content="x", authority=ALICE), 0.3)
    except TimeoutError:
        print("the caller's deadline ended the call: TimeoutError")
    st = await fs.stat(path="/w/b.txt", authority=SYSTEM)
    print("b.txt stored afterwards:", st.success)

    print("== D. a stop raised as a BaseException inside a policy")

    @policy(name="stops")
    async def stops(step: WriteStep) -> Decision:
        raise Asked("needs a person")

    fs = await make(stops)
    try:
        out = await fs.write(path="/w/c.txt", content="x", authority=ALICE)
        print("returned:", out.success, [e.kind for e in out.errors])
    except Asked as exc:
        print("escaped the verb as", type(exc).__name__, exc)
    st = await fs.stat(path="/w/c.txt", authority=SYSTEM)
    print("c.txt stored afterwards:", st.success)

    print("== E. the system authority's step reaches no policy")
    seen: list[str] = []

    @policy(name="counts")
    async def counts(step: WriteStep) -> Decision:
        seen.append(step.verb)
        return Decision.allow()

    fs = await make(counts)
    await fs.write(path="/w/d.txt", content="x", authority=SYSTEM)
    await fs.write(path="/w/e.txt", content="x", authority=ALICE)
    print("policy calls: system 0 expected, alice 1 expected ->", len(seen))

    print("== F. the status of kinds the tree does not name")
    for kind in ("vfs.interrupted", "vfs.interrupt.denied", "vfs.interrupt.cancelled", "vfs.cancelled", "vfs.permission_denied.policy"):
        print(f"exit_status({kind!r}) = {exit_status(kind)}")

    print("== G. who names a person: the kind of each subject")
    print("Principal('alice').kind:", Principal("alice").kind)
    print("service subject kind:", Principal("etl", kind="service").kind)
    anon = Authority.anonymous() if hasattr(Authority, "anonymous") else None
    print("anonymous authority subjects:", None if anon is None else [p.kind for p in anon.subjects])


asyncio.run(main())
