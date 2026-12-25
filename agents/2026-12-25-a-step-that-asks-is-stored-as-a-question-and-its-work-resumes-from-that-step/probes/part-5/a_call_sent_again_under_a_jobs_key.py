"""What a call made again under a key made from its job's id meets, with and without the vids it saw.

Run with: uv run python <this file>. In-memory SQLite. Prints answers and states, never a time.
"""

import asyncio
import inspect

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy
from vfs.decisions import Decision
from vfs.ops import ALL_OPS, KEYED_OPS, WRITE_GATED_OPS
from vfs.steps import Mutation
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.request_keys import digest, request_key_violation

ANN = Authority.of(Principal("ann"))


def said(got) -> str:
    return f"{got.success} {[str(e.kind) + ': ' + e.message for e in got.errors]}"


@policy
async def allows(step: Mutation) -> Decision:
    return Decision.allow()


async def main() -> None:
    key = digest(["vfs.resume.1", "0" * 32])
    print("a key made from a job's id:", len(key), "characters, violation:", request_key_violation(key))
    print("changing verbs that take no key:", sorted(WRITE_GATED_OPS - KEYED_OPS))
    takes = {op for op in ALL_OPS if "request_key" in inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters}
    print("the verbs with the parameter are KEYED_OPS:", takes == KEYED_OPS)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=ANN)
    await fs.add_mount(InMemoryStorage(), "/other")
    await fs.add_mount(InMemoryStorage(replay_hours=0), "/none")
    await fs.write(path="/a.md", content="one\n")
    vid = (await fs.stat("/a.md")).rows[0].vid

    print("== the caller keyed the call, and the resume adds a vid as if_vid")
    print("  carried out:", said(await fs.write(path="/a.md", content="two\n", if_vid=vid, request_key="mine")))
    print("  the caller's own resend:", said(await fs.write(path="/a.md", content="two\n", request_key="mine")))

    print("== an append, sent twice under the job's key")
    for turn in ("first", "second"):
        print(f"  {turn}:", said(await fs.write(path="/a.md", content="+\n", append=True, request_key=key)))
    print("  body:", (await fs.read("/a.md")).one().content.splitlines())
    ways = {
        "as ann through a service": Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service")),
        "as bob": Authority.of(Principal("bob")),
    }
    for title, who in ways.items():
        got = await fs.write(path="/a.md", content="+\n", append=True, request_key=key, authority=who)
        print(f"  the same key {title}:", "replayed" if any("replayed" in str(e.kind) for e in got.errors) else "ran")

    print("== the same with a policy, which looks the key up before it asks")
    fs.add_policy(allows)
    print("  an append under it again:", said(await fs.write(path="/a.md", content="+\n", append=True, request_key=key)))
    fs.remove_policy(allows)

    print("== a refused call keeps nothing")
    print("  edit that finds no text:", said(await fs.edit("/a.md", "gone", "x", request_key="job-2")))
    await fs.write(path="/a.md", content="gone\n")
    print("  the same edit under the same key:", said(await fs.edit("/a.md", "gone", "x", request_key="job-2")))

    print("== where a key cannot be sent")
    print("  a mount that keeps none:", said(await fs.write(path="/none/b.md", content="x", request_key="job-3")))
    print("  a copy across mounts:", said(await fs.copy("/a.md", "/other/a.md", request_key="job-4")))
    await fs.close()


asyncio.run(main())
