"""What the tree answers for each case this part changes: `cli`'s arguments, sequences, keywords, a count, bytes.

Run: ``timeout 120 uv run python <this file>``. In-memory SQLite only. A second tree is probed by ``PYTHONPATH``.
"""

from __future__ import annotations

import asyncio
import sys
from collections import UserList, deque

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal
from vfs.call_log import _summarize_paths
from vfs.models import Change, Edge, EntryRow, GrepHit, GrepLine, SearchHit, SearchRegion
from vfs.results import ANSWERS, Rows, Run
from vfs.results.execution import SavedStream
from vfs.storage.backends.database.replays import decode_answer, encode_answer

SYSTEM = Authority.system()
WHO = Authority.of(Principal("ada"))


def said(answer: object) -> str:
    errors = getattr(answer, "errors", None)
    if errors:
        return f"{errors[0].kind}: {errors[0].message}"
    return f"success, rows={len(getattr(answer, 'rows', ()))}"


async def asked(label: str, call: object) -> None:
    try:
        print(f"- {label}: {said(await call)}")
    except Exception as exc:  # the probe reports what was raised
        print(f"- {label}: RAISED {type(exc).__name__}: {str(exc).splitlines()[0]}")


def built(label: str, make: object) -> None:
    try:
        made = make()
        print(f"- {label}: built, extras={made.model_extra}")
    except Exception as exc:  # the probe reports what was raised
        print(f"- {label}: RAISED {type(exc).__name__}: {' / '.join(str(exc).splitlines()[1:3])}")


async def lines(fs: AsyncVirtualFileSystem) -> None:
    print("\n## cli\n")
    s = await fs.session(authority=WHO)
    for face, cli, who in (("fs", fs.cli, {"authority": WHO}), ("session", s.cli, {})):
        await asked(f"{face} line=3", cli(3, **who))
        await asked(f"{face} line=None", cli(None, **who))
        await asked(f"{face} cwd=3", cli("true", cwd=3, **who))
        await asked(f"{face} cwd=None", cli("true", cwd=None, **who))
        await asked(f"{face} stdin='x'", cli("true", stdin="x", **who))
        await asked(f"{face} stdin=bytearray", cli("true", stdin=bytearray(b"x"), **who))
        await asked(f"{face} limits=3", cli("true", limits=3, **who))
        await asked(f"{face} limits={{'verb_calls': 'x'}}", cli("true", limits={"verb_calls": "x"}, **who))
    await asked("fs authority='ada'", fs.cli("true", authority="ada"))
    await asked("fs line=3 as SYSTEM", fs.cli(3, authority=SYSTEM))


async def sequences(fs: AsyncVirtualFileSystem) -> None:
    print("\n## sequences\n")
    pair = ["/a.md", "/b.md"]
    forms = (
        ("list", list(pair)),
        ("deque", deque(pair)),
        ("UserList", UserList(pair)),
        ("dict.keys()", dict.fromkeys(pair).keys()),
        ("set", set(pair)),
        ("generator", (p for p in pair)),
        ("str", "/a.md"),
        ("bytes", b"/a.md"),
        ("deque with an int", deque([3])),
        ("range", range(2)),
        ("empty deque", deque()),
    )
    for label, value in forms:
        await asked(f"stat paths={label}", fs.stat(paths=value, authority=SYSTEM))
    await asked("grep ext=deque(['md'])", fs.grep("ship", ext=deque(["md"]), authority=SYSTEM))
    await asked("glob ext and ext_not share a deque item", fs.glob("*", ext=deque(["md"]), ext_not=deque(["md"]), authority=SYSTEM))
    await asked("exec args=deque", fs.exec("/bin/echo", deque(["hi"]), authority=WHO))
    for label, value in (("list", list(pair)), ("deque", deque(pair)), ("UserList", UserList(pair))):
        print(f"- the call log's (path, target, count, paths) of a stat of a {label}: {_summarize_paths('stat', {'paths': value})}")


def keywords() -> None:
    print("\n## keywords built in code\n")
    cases = {
        "EntryRow(flavour=)": lambda: EntryRow(path="/a", flavour=1),
        "Change(flavour=)": lambda: Change(path="/a", flavour=1),
        "GrepHit(flavour=)": lambda: GrepHit(path="/a", flavour=1),
        "GrepLine(flavour=)": lambda: GrepLine(number=1, start=1, end=1, content="x", flavour=1),
        "SearchHit(flavour=)": lambda: SearchHit(path="/a", flavour=1),
        "SavedStream(flavour=)": lambda: SavedStream(stream="stdout", path="/a", size_bytes=1, flavour=1),
        "Entry(entry_id=)": lambda: Entry(path="/a", entry_id="x"),
        "Entry(content= and flavour=)": lambda: Entry(path="/a", content="x", flavour=1),
        "Entry(parent_dir=)": lambda: Entry(path="/a", parent_dir="/"),
        "Entry from its own dump": lambda: Entry.model_validate(Entry(path="/a", content="x").model_dump()),
        "Edge(flavour=)": lambda: Edge(source="/a", type="cites", target="/b", flavour=1),
        "Run(flavour=)": lambda: Run(flavour=1),
        "Rows(row=)": lambda: Rows[EntryRow](row=[]),
        "Rows(success=False)": lambda: Rows[EntryRow](success=False),
    }
    for label, make in cases.items():
        built(label, make)
    built("Rows holding a mapping with flavour", lambda: Rows[EntryRow](rows=[{"path": "/a", "flavour": 1}]))
    print("\n## keywords read from a payload\n")
    payload = {"ops": ["read"], "rows": [{"path": "/a", "flavour": 1}], "vfs.new": 2, "success": True}
    for strict in (False, True):
        back = Rows[EntryRow].from_payload(payload, strict=strict)
        print(f"- strict={strict}: rows={len(back.rows)} extras={back.model_extra} errors={len(back.errors)}")


    kept = Rows[Change].from_payload({"ops": ["write"], "rows": [], "vfs.new": 2})
    back = decode_answer("write", [(0, encode_answer(kept))])
    print(f"- an answer kept for a request key, read back: extras={back.model_extra}")


async def count(fs: AsyncVirtualFileSystem) -> None:
    print("\n## a count\n")
    many = await fs.grep("ship", output_mode="count", authority=SYSTEM)
    one = await fs.grep("ship", paths=["/a.md"], output_mode="count", authority=SYSTEM)
    files = await fs.grep("ship", output_mode="files", authority=SYSTEM)
    print("```text")
    for label, text in (
        ("count, every file", str(many)),
        ("count, one file", str(one)),
        ("count, projection=('path',)", many.to_str(projection=("path",))),
        ("count, projection=('lines',)", many.to_str(projection=("lines",))),
        ("count, projection=('path', 'count')", many.to_str(projection=("path", "count"))),
        ("files", str(files)),
    ):
        print(f"[{label}]\n{text}")
    print("```")


async def bodies(fs: AsyncVirtualFileSystem) -> None:
    print("\n## a read of bytes\n")
    for label, asked_for in (
        ("no columns", {}),
        ("columns={'data'}", {"columns": {"data"}}),
        ("range, no columns", {"range": (0, 2)}),
        ("version=1", {"version": 1}),
    ):
        for path in ("/raw.bin", "/a.md"):
            answer = await fs.read(path, authority=SYSTEM, **asked_for)
            [row] = answer.rows or [EntryRow(path="/none")]
            print(
                f"- {path}, {label}: data={row.data!r} content={row.content!r} 'data' in populated="
                f"{'data' in row.populated} text={answer.to_str().splitlines()[:1]} errors={[str(e.kind) for e in answer.errors]}"
            )
    batch = await fs.read(paths=["/raw.bin", "/a.md"], authority=SYSTEM)
    print(f"- batch: {[(str(r.path), r.data, r.content) for r in batch.rows]}")
    print(f"- the payload's rows hold data: {['data' in r for r in batch.to_payload()['rows']]}")


async def main() -> None:
    print(f"answers known: {len(ANSWERS)}", file=sys.stderr)
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write(path="/a.md", content="ship it\nship again\n", authority=SYSTEM)
    await fs.write(path="/b.md", content="ship\n", authority=SYSTEM)
    await fs.write(path="/raw.bin", data=b"\x80\x81", authority=SYSTEM)
    await lines(fs)
    await sequences(fs)
    keywords()
    await count(fs)
    await bodies(fs)
    await fs.close()


asyncio.run(main())
