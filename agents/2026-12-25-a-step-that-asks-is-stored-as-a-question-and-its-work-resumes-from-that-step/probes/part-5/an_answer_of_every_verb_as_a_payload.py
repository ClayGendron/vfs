"""Whether an answer written as its payload and read back by its verb's type is equal, for answers and refusals.

Run with: uv run python <this file>. In-memory SQLite. Prints verbs and states, never a time.
"""

import asyncio
import json

from vfs import AsyncVirtualFileSystem, Authority, Edge, Principal
from vfs.ops import ALL_OPS
from vfs.results import ANSWERS, Ranking, Run
from vfs.storage.backends.database.replays import UnkeptAnswerError, encode_answer
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
    await fs.mkdir("/w")
    await fs.write(path="/w/a.md", content="a lantern\n[b](b.md)\n")
    await fs.write(path="/w/b.bin", data=b"\x00\xff\x01")
    await fs.write(path="/w/s.sh", content="echo hi; printf '\\377' ; cat /w/nothing", executable=True)
    calls = [
        ("read", fs.read("/w/a.md")), ("read", fs.read("/w/b.bin")), ("stat", fs.stat("/w/a.md")),
        ("versions", fs.versions("/w/a.md")), ("ls", fs.ls("/w")), ("tree", fs.tree("/")), ("glob", fs.glob("/w/*")),
        ("grep", fs.grep("lantern")), ("search", fs.search("lantern")), ("traverse", fs.traverse("outbound", "/w/a.md")),
        ("edit", fs.edit("/w/a.md", "lantern", "lamp")), ("chmod", fs.chmod("/w/a.md", executable=True)),
        ("write", fs.write(path="/w/c.md", content="c")), ("mkdir", fs.mkdir("/w/d")),
        ("mkedge", fs.mkedge(edges=[Edge(source="/w/a.md", target="/w/c.md", edge_type="cites")])),
        ("rmedge", fs.rmedge(edges=[Edge(source="/w/a.md", target="/w/c.md", edge_type="cites")])),
        ("copy", fs.copy("/w/c.md", "/w/e.md")), ("move", fs.move("/w/e.md", "/w/f.md")),
        ("delete", fs.delete("/w/f.md")), ("restore", fs.restore("/w/f.md")),
        ("delete", fs.delete("/w/f.md")), ("destroy", fs.destroy("/trash/w/f.md")),
        ("accept_body", fs.accept_body("/w/a.md")),
        ("grant", fs.grant("/w", "ann", "read")), ("grants", fs.grants("/w")), ("revoke", fs.revoke("/w", "ann")),
        ("set_posture", fs.set_posture("/w", "read")), ("add_member", fs.add_member("group:g", "ann")),
        ("remove_member", fs.remove_member("group:g", "ann")), ("exec", fs.exec("/w/s.sh")), ("cli", fs.cli("ls /w; nope")),
        ("write", fs.write(path="/w/c.md", content="c", if_vid="0" * 20)), ("edit", fs.edit("/w/none", "a", "b")),
        ("delete", fs.delete("/w/none")), ("read", fs.read(paths=["/w/a.md", "/w/none"])), ("exec", fs.exec("/w/none")),
    ]
    same, other, unkept, verbs = 0, [], set(), set()
    for op, call in calls:
        got = await call
        verbs.add(op)
        data = json.dumps(got.to_payload(include_bytes=True)).encode()
        back = ANSWERS[op].from_payload(json.loads(data), strict=True)
        if back == got and type(back) is type(got):
            same += 1
        else:
            left, right = got.model_dump(), back.model_dump()
            other.append((op, got.success, [n for n in left if left[n] != right.get(n)], back.model_dump() == left))
        try:
            encode_answer(got)
        except UnkeptAnswerError as error:
            unkept.add((op, str(error)))
    print("answers written as a payload and read back equal:", same, "of", len(calls), "over", len(verbs), "verbs")
    print("the others, as (verb, success, fields that differ, equal as dumps):", other)
    print("routed verbs not made here:", sorted(ALL_OPS - verbs))
    print("what the replay codec refuses to write:", sorted(unkept))
    ranked = await fs.search("lamp")
    assert isinstance(ranked, Ranking)
    ran = await fs.exec("/w/s.sh")
    assert isinstance(ran, Run)
    print("an exec's output:", repr(ran.stdout)[:60], "status", ran.exit_status if hasattr(ran, "exit_status") else ran.model_dump().keys())
    await fs.close()


asyncio.run(main())
