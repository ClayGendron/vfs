"""A prototype of the saved call: every verb's call written as bytes, read back, digested, and made again.

It is self-contained: the codec below is the shape the spec decides, and nothing of it is in the tree.
Run with: uv run python <this file>. In-memory SQLite; prints counts, sizes and states, never a time.
"""

import asyncio
import enum
import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from vfs import AsyncVirtualFileSystem, Authority, Edge, Entry, Principal, policy, tool
from vfs.decisions import Decision
from vfs.ops import ByteRange, TwoPathOperation
from vfs.params import PARAMS, param_violation, require_all_param_kinds
from vfs.paths import Path, resolve_path
from vfs.steps import STEPS, Step
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import digest

MAGIC = b"vfs.call.1\n"
STAMPED = {"created_at", "updated_at", "deleted_at", "lines", "size_bytes", "content", "data"}


class SavedCallError(ValueError):
    pass


class UnsavableCallError(ValueError):
    pass


@dataclass(frozen=True)
class SavedCall:
    op: str
    arguments: dict


def text(v):
    return str.__str__(v)


def path(v):
    if type(v) is Path:
        return v
    got = resolve_path(text(v)).path
    if got is None:
        raise UnsavableCallError("a path that is not valid")
    return got


def free(v, place=()):
    if v is None or type(v) is bool:
        return v
    if isinstance(v, str):
        return text(v)
    if isinstance(v, int):
        return int.__index__(v)
    if isinstance(v, float):
        return float.__float__(v)
    if type(v) is list:
        return [free(x, (*place, i)) for i, x in enumerate(v)]
    if isinstance(v, dict):
        for k in v:
            if not isinstance(k, str):
                raise UnsavableCallError(f"a dict key of type {type(k).__name__} at {list(place)}")
        return {text(k): free(x, (*place, text(k))) for k, x in v.items()}
    raise UnsavableCallError(f"{type(v).__name__} at {list(place)}")


def entry(v):
    fields = {n: getattr(v, n) for n in Entry.model_fields}
    fields = {n: x for n, x in fields.items() if x is not None and n not in {"lines", "size_bytes", "content_hash", "ext"}}
    if v.source == "bytes" and v.data is None:
        raise UnsavableCallError("an entry of bytes that holds no bytes")
    if v.data is not None:
        fields.pop("content", None)
    return Entry.model_validate(fields)


EXACT = {
    "path": path,
    "str": text,
    "bytes": lambda v: bytes(memoryview(v)),
    "int": int.__index__,
    "bool": bool,
    "dict": free,
    "vid": text,
    "vids": lambda v: {path(k): text(x) for k, x in v.items()},
    "str_seq": lambda v: tuple(map(text, v)),
    "str_set": lambda v: frozenset(map(text, v)),
    "str_map": lambda v: {text(k): text(x) for k, x in v.items()},
    "path_seq": lambda v: tuple(map(path, v)),
    "entries": lambda v: tuple(map(entry, v)),
    "edits": lambda v: tuple(EditOperation(text(e.old), text(e.new), bool(e.replace_all)) for e in v),
    "pairs": lambda v: tuple(TwoPathOperation(str(path(p.src)), str(path(p.dest))) for p in v),
    "edges": lambda v: tuple(
        Edge(source=e.source, target=e.target, edge_type=text(e.edge_type), weight=e.weight, distance=e.distance) for e in v
    ),
    "authority": None,
    "range": lambda v: ByteRange(int.__index__(v[0]), int.__index__(v[1])),
    "request_key": text,
    "version_key": text,
}
require_all_param_kinds("EXACT", EXACT)


def save(op, call):
    rows = {s.name: s.kind for s in PARAMS[op]}
    return SavedCall(op, {n: None if v is None else EXACT[rows[n]](v) for n, v in call.items() if rows[n] != "authority"})


def encode(call):
    bodies = []

    def body(raw):
        bodies.append(raw)
        return len(bodies) - 1

    def put(kind, name, v):
        if v is None:
            return None
        if kind == "bytes":
            return body(v)
        if kind == "str" and name == "content":
            return body(v.encode("utf-8", "surrogatepass"))
        if kind == "str_set":
            return sorted(v)
        if kind == "entries":
            out = []
            for e in v:
                held = e.model_dump(mode="json", exclude={"content", "data", "parent_dir"}, exclude_none=True)
                if e.data is not None:
                    held["data"] = body(e.data)
                elif e.content is not None and e.kind != "directory":
                    held["content"] = body(e.content.encode())
                out.append(held)
            return out
        if kind == "edits":
            return [[e.old, e.new, e.replace_all] for e in v]
        if kind == "edges":
            return [[e.source, e.target, e.edge_type, e.weight, e.distance] for e in v]
        return v

    rows = {s.name: s.kind for s in PARAMS[call.op]}
    arguments = {n: put(rows[n], n, v) for n, v in call.arguments.items()}
    try:
        head = json.dumps({"op": call.op, "arguments": arguments, "bodies": [len(b) for b in bodies]}, separators=(",", ":"))
    except RecursionError:
        raise UnsavableCallError("arguments nested too deeply") from None
    head = head.encode("ascii")
    return b"".join([MAGIC, len(head).to_bytes(8, "big"), head, *bodies])


def decode(data):
    try:
        if data[: len(MAGIC)] != MAGIC:
            raise ValueError("format")
        at = len(MAGIC) + 8
        size = int.from_bytes(data[len(MAGIC) : at], "big")
        head = json.loads(data[at : at + size])
        at += size
        bodies = []
        for length in head["bodies"]:
            bodies.append(data[at : at + length])
            at += length
        if at != len(data):
            raise ValueError("length")
        rows = {s.name: s.kind for s in PARAMS[head["op"]]}

        def take(kind, name, v):
            if v is None:
                return None
            if kind == "authority":
                raise ValueError("an authority")
            if kind == "bytes":
                return bodies[v]
            if kind == "str" and name == "content":
                return bodies[v].decode("utf-8", "surrogatepass")
            if kind == "str_seq":
                return tuple(v)
            if kind == "path":
                return Path(v)
            if kind == "path_seq":
                return tuple(map(Path, v))
            if kind == "str_set":
                return frozenset(v)
            if kind == "vids":
                return {Path(k): x for k, x in v.items()}
            if kind == "range":
                return ByteRange(*v)
            if kind == "pairs":
                return tuple(TwoPathOperation(*p) for p in v)
            if kind == "edits":
                return tuple(EditOperation(*e) for e in v)
            if kind == "edges":
                return tuple(Edge(source=s, target=t, edge_type=k, weight=w, distance=d) for s, t, k, w, d in v)
            if kind == "entries":
                out = []
                for held in v:
                    if "data" in held:
                        held["data"] = bodies[held["data"]]
                    if "content" in held:
                        held["content"] = bodies[held["content"]].decode()
                    out.append(Entry.model_validate(held))
                return tuple(out)
            return v

        arguments = {n: take(rows[n], n, v) for n, v in head["arguments"].items()}
        if (wrong := param_violation(head["op"], arguments)) is not None:
            raise ValueError(wrong)
        return SavedCall(head["op"], arguments)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, ValidationError) as error:
        raise SavedCallError(type(error).__name__) from None


def canonical(v, body=False):
    if body:
        raw = v if isinstance(v, bytes) else v.encode("utf-8", "surrogatepass")
        return ["bytes" if isinstance(v, bytes) else "text", hashlib.sha256(raw).hexdigest()]
    if isinstance(v, float) and not math.isfinite(v):
        return ["float", v.hex()]
    if isinstance(v, bytes):
        return canonical(v, body=True)
    if isinstance(v, Entry):
        return {n: canonical(getattr(v, n)) for n in Entry.model_fields if n not in STAMPED}
    if isinstance(v, Edge):
        return [canonical(getattr(v, n)) for n in ("source", "target", "edge_type", "weight", "distance")]
    if isinstance(v, EditOperation):
        return [v.old, v.new, v.replace_all]
    if isinstance(v, frozenset):
        return sorted(v)
    if isinstance(v, Mapping):
        return {k: canonical(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [canonical(x) for x in v]
    return v


def call_digest(call):
    arguments = {n: canonical(v, body=n == "content" and v is not None) for n, v in call.arguments.items()}
    return digest(["vfs.call.1", call.op, arguments])


# --- the probe -------------------------------------------------------------------------------------------------


@policy
async def watch(step: Step) -> Decision:
    return Decision.allow()


@tool
async def count(n: float = 0, words: list[str] | None = None) -> str:
    """Count the words given."""
    return f"{n} {len(words or [])}"


class Loud(str):
    def __str__(self) -> str:
        return "/other"


class Level(enum.IntEnum):
    two = 2


ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYSTEM = Authority.system()


def script(fs, vid):
    a = ANN
    return [
        ("mkdir", lambda: fs.mkdir("/w/sub/", authority=a)),
        ("write", lambda: fs.write(path="w//a.txt", content="one two\n", if_vid=vid(), authority=a)),
        ("write", lambda: fs.write(path="/w/raw.bin", data=b"\x89PNG\r\n\x1a\n\x00", request_key="k1", authority=a)),
        ("write", lambda: fs.write([Entry(path="w/n1.py", content="é☃\n", owner_id="ann"), Entry(path="/w/n2", kind="directory"),
                                    Entry(path="/w/n3", data=b"\x00\xff", executable=True)], authority=a)),
        ("edit", lambda: fs.edit("/w/a.txt", "one", "1", authority=a)),
        ("edit", lambda: fs.edit("/w/b.txt", edits=[EditOperation("one", "\ud800")], authority=a)),
        ("read", lambda: fs.read("/w/a.txt", range=(0, 3), columns=["content"], authority=a)),
        ("read", lambda: fs.read(paths=["/w/a.txt", "/w/b.txt/"], authority=a)),
        ("stat", lambda: fs.stat(Loud("/w/a.txt"), authority=a)),
        ("ls", lambda: fs.ls("/w", limit=Level.two, authority=a)),
        ("tree", lambda: fs.tree("/w", authority=a)),
        ("glob", lambda: fs.glob("**/*.txt", authority=a)),
        ("grep", lambda: fs.grep("two", ext=["txt"], authority=a)),
        ("search", lambda: fs.search("two", authority=a)),
        ("versions", lambda: fs.versions("/w/a.txt", authority=a)),
        ("traverse", lambda: fs.traverse("outbound", "/w/a.txt", authority=a)),
        ("chmod", lambda: fs.chmod("/w/a.txt", executable=True, authority=a)),
        ("copy", lambda: fs.copy("/w/a.txt", "/w/x.txt", authority=a)),
        ("copy", lambda: fs.copy(copies=[TwoPathOperation("w/a.txt", "/w/y.txt")], authority=a)),
        ("move", lambda: fs.move("/w/x.txt", "/w/z.txt", authority=a)),
        ("mkedge", lambda: fs.mkedge([Edge(source="w/a.txt", target="/w/b.txt", edge_type="cites", weight=0.1)], authority=a)),
        ("rmedge", lambda: fs.rmedge(source="/w/a.txt", target="/w/b.txt", edge_type="cites", authority=a)),
        ("delete", lambda: fs.delete("/w/z.txt", authority=a)),
        ("restore", lambda: fs.restore("/w/z.txt", authority=a)),
        ("grant", lambda: fs.grant("/w", "bob", "read", authority=a)),
        ("grants", lambda: fs.grants("/w", authority=a)),
        ("revoke", lambda: fs.revoke("/w", "bob", authority=a)),
        ("set_posture", lambda: fs.set_posture("/w", "read_write", authority=a)),
        ("destroy", lambda: fs.destroy("/trash/w/z.txt", authority=a)),
        ("exec", lambda: fs.exec("/bin/count", ["--n", "2"], cwd="w", env={"A": "1"}, authority=a)),
        ("exec", lambda: fs.exec("/bin/count", arguments={"n": 1.5, "words": ["a", "b"]}, authority=a)),
        ("accept_body", lambda: fs.accept_body("/w/a.txt", authority=SYSTEM)),
        ("add_member", lambda: fs.add_member("group:g", "bob", authority=SYSTEM)),
        ("remove_member", lambda: fs.remove_member("group:g", "bob", authority=SYSTEM)),
    ]


def told(got):
    rows = [(r.path, getattr(r, "status", None)) for r in got.rows] if hasattr(got, "rows") and got.op != "versions" else None
    return got.success, got.op, [(str(e.kind), e.message) for e in got.errors], rows


async def seeded():
    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=SYSTEM)
    fs.add_tool(count)
    await fs.mkdir("/w", authority=ANN)
    seed = await fs.write([Entry(path=f"/w/{n}.txt", content="one two") for n in "abcdef"], authority=ANN)
    return fs, seed[0].vid


async def main() -> None:
    first, first_vid = await seeded()
    second, second_vid = await seeded()
    held = []
    real = first._admit

    async def spy(op, answer, call, **kw):
        held.append((op, dict(call)))
        return await real(op, answer, call, **kw)

    first._admit = spy
    equal = same_digest = same_answer = made = 0
    verbs = set()
    for op, run in script(first, lambda: first_vid):
        held.clear()
        answer = await run()
        if not held:
            print("not admitted:", op, told(answer)[2])
            continue
        name, call = next(item for item in held if item[0] == op)
        saved = save(name, call)
        back = decode(encode(saved))
        equal += back == saved
        same_digest += call_digest(back) == call_digest(saved)
        arguments = dict(back.arguments)
        if arguments.get("if_vid") == first_vid:
            arguments["if_vid"] = second_vid
        again = await getattr(second, op)(**arguments, authority=call["authority"])
        if told(again) == told(answer):
            same_answer += 1
        else:
            print("differs:", op, told(answer)[:3], told(again)[:3])
        made += 1
        verbs.add(op)
    print(f"calls {made} over {len(verbs)} verbs of {len(STEPS)}: read back equal {equal}, same digest {same_digest}, "
          f"made again on a second file system with the same answer {same_answer}")

    def one(**call):
        return save("write", {"path": None, "content": None, "entries": None, **call})

    def d(call):
        return call_digest(call)[:12]

    batch = lambda: [Entry(path=f"/b/{i}.txt", content=f"line {i}\n" * 512) for i in range(3)]
    print("== the digest")
    print("a batch built twice, other stamps:", d(one(entries=batch())) == d(one(entries=batch())))
    print("one body changed:", d(one(entries=batch())) == d(one(entries=[*batch()[:2], Entry(path="/b/2.txt", content="x")])))
    print("/a and a/ :", d(one(path="/a", content="x")) == d(one(path="a/", content="x")))
    print("text and the same bytes:", d(one(path="/a", content="x")) == d(one(path="/a", content=None, data=b"x")))
    print("another request_key:", d(one(path="/a", content="x", request_key="1")) == d(one(path="/a", content="x", request_key="2")))
    print("1 and 1.0 in arguments:", call_digest(save("exec", {"arguments": {"n": 1}})) == call_digest(save("exec", {"arguments": {"n": 1.0}})))

    print("== exact types")
    exact = save("ls", {"path": Loud("/w"), "limit": Level.two}).arguments
    print({n: (type(v).__name__, v) for n, v in exact.items()})

    print("== what cannot be saved")
    deep: dict = {}
    for _ in range(100_000):
        deep = {"d": deep}
    for label, value in (("a set", {"s": {1}}), ("a tuple", {"t": (1,)}), ("a key", {"k": {1: 2}}), ("nesting", deep)):
        try:
            encode(save("exec", {"arguments": value}))
            print(label, "saved")
        except (UnsavableCallError, RecursionError) as error:
            print(label, type(error).__name__, error)

    print("== damage")
    whole = encode(one(path="/a", content="hello"))
    spoiled = {
        "empty": b"", "cut": whole[:-1], "longer": whole + b"x", "another format": whole.replace(b"call.1", b"call.2"),
        "another verb": whole.replace(b'"op":"write"', b'"op":"wrote"'), "a bad path": whole.replace(b'"/a"', b'"/\x01"'),
        "a wrong type": whole.replace(b'"path":"/a"', b'"path":17  '), "a changed body": whole.replace(b"hello", b"hellO"),
    }
    for label, data in spoiled.items():
        try:
            back = decode(data)
            print(label, "read; same digest", call_digest(back) == call_digest(one(path="/a", content="hello")))
        except SavedCallError as error:
            print(label, "refused by", error)

    print("== a write of 10,000 files of 4 KiB")
    many = one(entries=[Entry(path=f"/b/{i}.txt", content="x" * 4096) for i in range(10_000)])
    data = encode(many)
    print("bytes", len(data), "of which bodies", 4096 * 10_000, "head for each file", (len(data) - 4096 * 10_000) // 10_000)
    print("read back equal", decode(data) == many)
    await first.close()
    await second.close()


asyncio.run(main())
