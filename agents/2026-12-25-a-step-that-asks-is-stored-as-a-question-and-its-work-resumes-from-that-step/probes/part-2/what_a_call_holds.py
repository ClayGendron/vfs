"""What the mapping `_admit` holds for each verb: names no parameter row knows, and the exact types of the values.

Run with: uv run python <this file>. In-memory SQLite; prints names, types and states, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Edge, Entry, Principal, policy, tool
from vfs.decisions import Decision
from vfs.ops import TwoPathOperation
from vfs.params import PARAMS
from vfs.paths import resolve_path
from vfs.steps import STEPS, Step
from vfs.storage.replace import EditOperation

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))


@policy
async def watch(step: Step) -> Decision:
    return Decision.allow()


def shape(value: object) -> str:
    """The type of a value, and of what it holds."""
    name = type(value).__name__
    if isinstance(value, dict):
        kinds = sorted({f"{type(k).__name__}:{type(v).__name__}" for k, v in value.items()})
        return f"{name}[{', '.join(kinds)}]"
    if isinstance(value, (list, tuple, frozenset, set)) and not hasattr(value, "_fields"):
        return f"{name}[{', '.join(sorted({type(item).__name__ for item in value}))}]"
    return name


async def main() -> None:
    held: dict[str, list[dict[str, object]]] = {}
    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=Authority.system())
    real = fs._admit

    async def spy(op, answer, call, **kw):
        held.setdefault(op, []).append(dict(call))
        return await real(op, answer, call, **kw)

    fs._admit = spy
    a = ANN
    s = Authority.system()
    seed = await fs.write(entries=(Entry(path=f"w/{n}.txt", content="one two") for n in "abcdef"), parents=True, authority=a)
    vid = seed[0].vid
    calls = [
        ("mkdir", fs.mkdir("/w/sub/", authority=a)),
        ("write", fs.write(path="w//a.txt", content="one two", if_vid=vid, authority=a)),
        ("write", fs.write(path="/w/raw.bin", data=b"\x00\x01", authority=a)),
        ("edit", fs.edit("/w/a.txt", "one", "1", authority=a)),
        ("edit", fs.edit("/w/b.txt", edits=[EditOperation("one", "1")], authority=a)),
        ("read", fs.read("/w/a.txt", range=(0, 3), columns=["content"], authority=a)),
        ("read", fs.read(paths=["/w/a.txt", "/w/b.txt/"], authority=a)),
        ("stat", fs.stat("/w/a.txt", authority=a)),
        ("ls", fs.ls("/w", authority=a)),
        ("tree", fs.tree("/w", authority=a)),
        ("glob", fs.glob("**/*.txt", authority=a)),
        ("grep", fs.grep("two", authority=a)),
        ("search", fs.search("two", authority=a)),
        ("versions", fs.versions("/w/a.txt", authority=a)),
        ("traverse", fs.traverse("outbound", "/w/a.txt", authority=a)),
        ("chmod", fs.chmod("/w/a.txt", executable=True, authority=a)),
        ("copy", fs.copy("/w/a.txt", "/w/x.txt", authority=a)),
        ("copy", fs.copy(copies=[TwoPathOperation("w/a.txt", "/w/y.txt")], authority=a)),
        ("move", fs.move("/w/x.txt", "/w/z.txt", authority=a)),
        ("mkedge", fs.mkedge([Edge(source="/w/a.txt", target="/w/b.txt", edge_type="cites", weight=0.1)], authority=a)),
        ("rmedge", fs.rmedge(source="/w/a.txt", target="/w/b.txt", edge_type="cites", authority=a)),
        ("delete", fs.delete("/w/z.txt", authority=a)),
        ("restore", fs.restore("/w/z.txt", authority=a)),
        ("grant", fs.grant("/w", "bob", "read", authority=a)),
        ("grants", fs.grants("/w", authority=a)),
        ("revoke", fs.revoke("/w", "bob", authority=a)),
        ("set_posture", fs.set_posture("/w", "read_write", authority=a)),
        ("destroy", fs.destroy("/trash/w/z.txt", authority=a)),
        ("exec", fs.exec("/bin/true", ["x"], env={"A": "1"}, authority=a)),
        ("accept_body", fs.accept_body("/w/a.txt", authority=s)),
        ("add_member", fs.add_member("group:g", "bob", authority=s)),
        ("remove_member", fs.remove_member("group:g", "bob", authority=s)),
    ]
    told: dict[str, list[str]] = {}
    for op, coroutine in calls:
        got = await coroutine
        told.setdefault(op, []).append("ok" if got.success else str(got.failures[0].message))
    for op in STEPS:
        rows = {spec.name: spec.kind for spec in PARAMS[op]}
        seen = held.get(op, [])
        unknown = sorted({name for call in seen for name in call} - set(rows))
        absent = sorted(set(rows) - {name for call in seen for name in call}) if seen else "never admitted"
        print(f"{op}: {', '.join(told.get(op, ['not called']))}; no row for {unknown}; rows not held {absent}")
        shapes: dict[str, set[str]] = {}
        for call in seen:
            for name, value in call.items():
                if value is not None and name != "authority":
                    shapes.setdefault(f"{name} ({rows.get(name)})", set()).add(shape(value))
        print("    " + "; ".join(f"{name}: {' or '.join(sorted(kinds))}" for name, kinds in shapes.items()))

    @tool
    async def count(words: list[str]) -> str:
        """Count the words given."""
        return str(len(words))

    fs.add_tool(count)
    print("== an exec whose arguments hold a tuple")
    before = len(held.get("exec", []))
    got = await fs.exec("/bin/count", arguments={"words": ("a", "b")}, authority=a)
    print([error.message for error in got.errors], "| reached _admit:", len(held.get("exec", [])) > before)
    print("== paths that hold a character that hides text")
    for path in ("/a\nb", "/a\x1bb", "/a\u202eb", "/a\u2028b"):
        print(ascii(path), resolve_path(path).error)
    await fs.close()


asyncio.run(main())
